"""Read public Apple Music playlists and albums — no Apple Developer account.

Apple's official Web API (MusicKit) needs a paid Apple Developer membership
(~$99/year) plus a browser-issued user token, which is far too much to ask of
someone who just wants their playlist as WAVs. The public music.apple.com page
for a shared playlist or album already server-renders its entire track list into
a JSON blob, so we read that instead: no key, no login, no cost.

Only the track *metadata* is read here (exactly like the Spotify side); the audio
still comes from the normal YouTube/SoundCloud pipeline in engine.py.

A private playlist returns 404 until the owner turns on sharing, which is why
``AppleMusicError`` spells that out.
"""

import json
import re
import urllib.error
import urllib.request

_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0 Safari/537.36"

# https://music.apple.com/<storefront>/<playlist|album>/<slug>/<id>
_URL_RE = re.compile(
    r"music\.apple\.com/(?:([a-z]{2})/)?(playlist|album)/[^/]+/([A-Za-z0-9._-]+)", re.I
)
_BARE_ID_RE = re.compile(r"^pl\.[A-Za-z0-9._-]+$")
_TRACK_COUNT_RE = re.compile(r'"trackCount"\s*:\s*(\d+)')

DEFAULT_STOREFRONT = "us"


class AppleMusicError(Exception):
    """A problem the user can act on (bad link, private playlist, page change)."""


def parse_url(raw: str) -> tuple[str, str, str]:
    """Return (kind, id, storefront) for an Apple Music link or bare playlist id."""
    raw = (raw or "").strip()
    if not raw:
        raise AppleMusicError("Paste an Apple Music playlist link.")
    if _BARE_ID_RE.match(raw):
        return "playlist", raw, DEFAULT_STOREFRONT
    match = _URL_RE.search(raw)
    if not match:
        raise AppleMusicError(
            "That doesn't look like an Apple Music link. It should look like "
            "https://music.apple.com/us/playlist/<name>/pl.xxxxxxxx"
        )
    storefront, kind, ident = match.group(1), match.group(2).lower(), match.group(3)
    return kind, ident, (storefront or DEFAULT_STOREFRONT).lower()


def canonical_url(kind: str, ident: str, storefront: str) -> str:
    return f"https://music.apple.com/{storefront}/{kind}/x/{ident}"


def _fetch_html(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": _UA,
                                               "Accept-Language": "en-US,en;q=0.9"})
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            return resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        if exc.code in (403, 404):
            raise AppleMusicError(
                "Apple Music couldn't open that playlist. If it's one of your own, "
                "it has to be shared first: in Apple Music open the playlist → the "
                "“…” menu → Share Playlist (or Make Public), then copy that link."
            ) from exc
        raise AppleMusicError(f"Apple Music returned HTTP {exc.code}.") from exc
    except Exception as exc:  # noqa: BLE001 - network/DNS/timeout
        raise AppleMusicError(f"Couldn't reach Apple Music: {exc}") from exc


def _server_data(html: str) -> dict:
    match = re.search(
        r'<script[^>]*id="serialized-server-data"[^>]*>(.*?)</script>', html, re.S
    )
    if not match:
        raise AppleMusicError(
            "Apple Music's page didn't contain a track list. The playlist may be "
            "region-locked, or Apple changed their page layout."
        )
    try:
        return json.loads(match.group(1))
    except ValueError as exc:
        raise AppleMusicError("Apple Music returned a track list we couldn't read.") from exc


def _sections(data: dict) -> list:
    try:
        return data["data"][0]["data"]["sections"]
    except (KeyError, IndexError, TypeError) as exc:
        raise AppleMusicError(
            "Apple Music changed their page layout — the track list couldn't be read."
        ) from exc


def _artwork(header_item: dict) -> str | None:
    art = header_item.get("artwork") or {}
    template = art.get("template") if isinstance(art, dict) else None
    if isinstance(art, dict) and not template:
        template = (art.get("dictionary") or {}).get("url")
    if not isinstance(template, str):
        return None
    return template.replace("{w}", "300").replace("{h}", "300").replace("{f}", "jpg") \
                   .replace("{c}", "bb")


def _track_from_item(item: dict) -> dict | None:
    title = item.get("title")
    if not title:
        return None
    artist = item.get("artistName")
    if not artist:
        links = item.get("subtitleLinks") or []
        if links and isinstance(links[0], dict):
            artist = links[0].get("title")
    return {
        "name": title,
        "artist": artist or "",
        "duration": item.get("duration"),
    }


def fetch_collection(raw_url: str) -> dict:
    """Read a public Apple Music playlist/album into
    {name, kind, url, image, tracks:[{name, artist, duration}], reported_total,
     truncated}."""
    kind, ident, storefront = parse_url(raw_url)
    url = raw_url.strip() if raw_url.strip().lower().startswith("http") \
        else canonical_url(kind, ident, storefront)

    html = _fetch_html(url)
    sections = _sections(_server_data(html))

    name, image = "", None
    for section in sections:
        if section.get("itemKind") == "containerDetailHeaderLockup":
            items = section.get("items") or []
            if items:
                name = items[0].get("title") or ""
                image = _artwork(items[0])
            break

    tracks = []
    for section in sections:
        if section.get("itemKind") != "trackLockup":
            continue
        for item in section.get("items") or []:
            track = _track_from_item(item)
            if track:
                tracks.append(track)

    if not tracks:
        raise AppleMusicError(
            "No tracks were found on that page. Make sure the link points at a "
            "playlist or album (not an artist or radio station)."
        )

    # Apple server-renders the whole list in practice, but say so if it ever
    # ships fewer rows than it claims rather than silently downloading a subset.
    reported = None
    counts = _TRACK_COUNT_RE.findall(html)
    if counts:
        # The page's own collection is rendered first; later counts belong to
        # "you might also like" sections and must not be mistaken for ours.
        reported = int(counts[0])

    return {
        "name": name or "Apple Music playlist",
        "kind": kind,
        "url": url,
        "image": image,
        "tracks": tracks,
        "reported_total": reported,
        "truncated": bool(reported and len(tracks) < reported),
    }


def to_items(tracks: list) -> list:
    """Engine download items: match each Apple track on YouTube by name."""
    items = []
    for track in tracks:
        label = f"{track['artist']} - {track['name']}" if track.get("artist") else track["name"]
        items.append({"label": label, "query": label, "source": "applemusic"})
    return items
