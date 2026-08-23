"""Importable download engine for the Spotify / YouTube / SoundCloud -> WAV tool.

This module contains no ``input()`` prompts and never calls ``os.chdir`` so it
can be driven by both the CLI (downloader.py) and the web backend. The download
routines accept an explicit ``output_dir`` and an optional ``on_event``
callback used to stream progress to the caller.

Tracks are downloaded in parallel (a thread pool sized by
``appconfig.get_concurrency()``); every event carries the track ``index`` so a
listener can reassemble the ordering.

Event dicts passed to ``on_event``:
  {"type": "track_start", "index": int, "total": int, "label": str,
   "source": str, "note": str}
  {"type": "track_note", "index": int, "note": str}
  {"type": "progress", "index": int, "stage": "downloading"|"converting",
   "fraction": float|None}
  {"type": "track_done", "index": int, "label": str, "source": str,
   "status": "ok"|"failed"|"skipped", "reason": str, "filepath": str|None}
"""

import os
import re
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import yt_dlp

try:
    from yt_dlp.utils import DownloadCancelled
except ImportError:  # pragma: no cover - very old yt-dlp
    class DownloadCancelled(Exception):
        pass

import appconfig

SPOTIFY_SCOPE = "playlist-read-private playlist-read-collaborative"

SOURCES = ("youtube", "soundcloud")

_ILLEGAL_FS_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def sanitize_filename(name: str) -> str:
    """Strip characters that are illegal in Windows filenames."""
    cleaned = _ILLEGAL_FS_CHARS.sub("_", name).strip().strip(".")
    return cleaned or "track"


def parse_playlist_id(raw: str) -> str:
    raw = raw.strip()
    if raw.startswith("spotify:playlist:"):
        return raw.rsplit(":", 1)[-1]
    match = re.search(r"open\.spotify\.com/playlist/([a-zA-Z0-9]+)", raw)
    if match:
        return match.group(1)
    if re.fullmatch(r"[a-zA-Z0-9]{10,}", raw):
        return raw
    raise ValueError(
        "Invalid playlist URI. Use spotify:playlist:ID, "
        "https://open.spotify.com/playlist/ID, or just the ID."
    )


# --------------------------------------------------------------------------- #
# Spotify metadata helpers
# --------------------------------------------------------------------------- #
def _playlist_track_total(pl: dict) -> int:
    """Track count for a simplified playlist object. Spotify normally puts the
    {href, total} reference under "tracks", but some responses use "items"."""
    for key in ("tracks", "items"):
        ref = pl.get(key)
        if isinstance(ref, dict) and "total" in ref:
            return ref["total"]
    return 0


def list_user_playlists(spotify) -> list:
    """Return every playlist the authenticated user owns or follows."""
    playlists = []
    results = spotify.current_user_playlists(limit=50)
    while True:
        for pl in results["items"]:
            if not pl:
                continue
            images = pl.get("images") or []
            playlists.append({
                "id": pl["id"],
                "name": pl["name"],
                "owner": (pl.get("owner") or {}).get("display_name", ""),
                "tracks_total": _playlist_track_total(pl),
                "image": images[0]["url"] if images else None,
            })
        if results.get("next"):
            results = spotify.next(results)
        else:
            break
    return playlists


def get_playlist_name(spotify, playlist_id: str) -> str:
    return spotify.playlist(playlist_id, fields="name")["name"]


def get_spotify_tracks(spotify, playlist_id: str) -> list:
    """Return [{'name','artist','url'}] for every playable track in a playlist."""
    tracks = []
    results = spotify.playlist_items(playlist_id, additional_types=("track",))
    while True:
        for item in results["items"]:
            track = item.get("track") or item.get("item")
            if not track or track.get("type") == "episode":
                continue
            try:
                tracks.append({
                    "name": track["name"],
                    "artist": track["artists"][0]["name"],
                    "url": track["external_urls"]["spotify"],
                })
            except (KeyError, IndexError, TypeError):
                continue
        if results.get("next"):
            results = spotify.next(results)
        else:
            break
    return tracks


# --------------------------------------------------------------------------- #
# yt-dlp option builders
# --------------------------------------------------------------------------- #
def _ffmpeg_location():
    """Where yt-dlp should find ffmpeg: an explicit override, else the system
    ffmpeg on PATH, else the pip-installed bundled binary (imageio-ffmpeg) so
    users don't have to install ffmpeg by hand. None == let yt-dlp use PATH."""
    override = os.getenv("FFMPEG_LOCATION")
    if override:
        return override
    if shutil.which("ffmpeg"):
        return None
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


class _QuietLogger:
    """Swallow yt-dlp's own console output: failures are reported per track in
    the UI, and the raw retry chatter (one line per fallback attempt) only makes
    the server log look broken."""

    def debug(self, msg): pass

    def info(self, msg): pass

    def warning(self, msg): pass

    def error(self, msg): pass


QUIET_LOGGER = _QuietLogger()


def _apply_ffmpeg(opts: dict) -> dict:
    location = _ffmpeg_location()
    if location:
        opts["ffmpeg_location"] = location
    return opts


def auth_opts() -> dict:
    """Cookie options for yt-dlp.

    A cookies.txt export wins over browser cookies: reading them straight out of
    the browser fails whenever the browser has the database open (Chrome) and is
    blocked outright by Chrome's app-bound encryption on recent versions.
    """
    path = appconfig.get_cookies_file()
    if path and os.path.isfile(path):
        return {"cookiefile": path}
    browser = appconfig.get_cookies_browser()
    if browser:
        return {"cookiesfrombrowser": (browser,)}
    return {}


def auth_summary() -> dict:
    """What the downloader will use to authenticate, for display in the UI."""
    path = appconfig.get_cookies_file()
    browser = appconfig.get_cookies_browser()
    return {
        "cookies_file": path,
        "cookies_file_ok": bool(path and os.path.isfile(path)),
        "cookies_browser": browser,
        "mode": ("file" if path and os.path.isfile(path)
                 else "browser" if browser else "none"),
    }


def build_media_opts(output_dir: str, progress_hooks=None, source: str = "youtube") -> dict:
    """Base yt-dlp options: best available audio, decoded straight to WAV.

    Spotify matches come from YouTube (already lossy), so decoding directly to
    WAV avoids a second lossy generation from an intermediate MP3.
    """
    opts = {
        "format": "bestaudio/best",
        "noplaylist": True,
        "outtmpl": os.path.join(output_dir, "%(title)s.%(ext)s"),
        "postprocessors": [{"key": "FFmpegExtractAudio", "preferredcodec": "wav"}],
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "logger": QUIET_LOGGER,
        "retries": 5,
        "fragment_retries": 5,
        "extractor_retries": 3,
        "socket_timeout": 30,
    }
    opts.update(auth_opts())
    if progress_hooks:
        opts["progress_hooks"] = progress_hooks
    return _apply_ffmpeg(opts)


# Alternate YouTube player clients tried after the default. Measured against real
# tracks: the default (web) client and these two ANDROID clients are the ones
# that actually return downloadable audio; tv/ios/web_safari/mweb almost always
# fail ("DRM protected" / "Requested format is not available") and only add
# request volume, which makes YouTube rate-limit sooner. Keep this list short.
_YT_CLIENT_FALLBACKS = ("android_vr", "android")

# Errors where another attempt cannot possibly help.
_FATAL = re.compile(
    r"video unavailable|private video|removed by the uploader|does not exist"
    r"|account associated with this video has been terminated"
    r"|this video is not available|copyright",
    re.I,
)


def _strip_cookies(opts: dict) -> dict:
    return {k: v for k, v in opts.items() if k not in ("cookiefile", "cookiesfrombrowser")}


def _with_client(opts: dict, client: str) -> dict:
    variant = dict(opts)
    variant["extractor_args"] = {"youtube": {"player_client": [client]}}
    return variant


def _attempt_plan(opts: dict, source: str) -> list:
    """Ordered yt-dlp option sets to try for one track.

    The important, non-obvious lesson (measured, not guessed): a signed-in cookie
    session makes YouTube hand most player clients "SABR-only" responses with no
    downloadable format URLs — surfacing as "Requested format is not available".
    So cookies BREAK normal videos and only HELP the age-restricted minority.

    The plan therefore tries the combos that actually work first, with the
    fewest requests (every wasted attempt pushes YouTube closer to rate-limiting,
    which matters a lot when downloads run in parallel):

    1. no cookies + default client — downloads the large majority in one request,
    2. no cookies + android clients — clears most 403 / format blocks,
    3. only if cookies are configured, retry WITH them (age-restricted videos).

    A locked/undecryptable cookie DB is handled separately by ``cookies_broken``
    in the caller, so it never wedges the whole ladder.
    """
    has_cookies = "cookiefile" in opts or "cookiesfrombrowser" in opts
    bare = _strip_cookies(opts)
    if source != "youtube":
        return [opts, bare] if has_cookies else [opts]

    plan = [bare]  # no cookies + default: the common case, a single request
    plan.extend(_with_client(bare, client) for client in _YT_CLIENT_FALLBACKS)
    if has_cookies:
        plan.append(opts)  # cookies + default: age-restricted tracks
        plan.append(_with_client(opts, _YT_CLIENT_FALLBACKS[0]))
    return plan


def friendly_reason(message: str) -> str:
    """Turn a raw yt-dlp error into something the user can act on."""
    msg = (message or "").strip()
    low = msg.lower()
    if "could not copy" in low and "cookie" in low:
        return ("Couldn't read the browser's cookie database (the browser has it "
                "locked, or Chrome's app-bound encryption blocks it). Close that "
                "browser completely, or export a cookies.txt and select it under "
                "YouTube login.")
    if "403" in low or "forbidden" in low or "unable to download video data" in low:
        return ("YouTube refused the download (HTTP 403) on every player client. "
                "Update yt-dlp from the YouTube login panel, and/or sign in with a "
                "cookies.txt export.")
    if "sign in to confirm" in low or ("age" in low and "restrict" in low):
        return ("YouTube wants a signed-in account for this track (age-restricted "
                "or bot check). Add a cookies.txt export under YouTube login.")
    if "requested format is not available" in low or "drm protected" in low:
        return ("YouTube didn't return a downloadable audio stream for this track "
                "on any player client (often a temporary block or a DRM/region-"
                "locked upload). Try again in a bit, or pick another version.")
    return msg


# --------------------------------------------------------------------------- #
# Download primitives
# --------------------------------------------------------------------------- #
def _emit(on_event, event: dict) -> None:
    if on_event is None:
        return
    try:
        on_event(event)
    except Exception:  # never let a misbehaving listener break a download
        pass


def _make_hooks(index: int, on_event, should_cancel=None):
    def hook(d):
        if should_cancel and should_cancel():
            raise DownloadCancelled()
        status = d.get("status")
        if status == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            downloaded = d.get("downloaded_bytes", 0)
            fraction = (downloaded / total) if total else None
            _emit(on_event, {"type": "progress", "index": index,
                             "stage": "downloading", "fraction": fraction})
        elif status == "finished":
            # Download done; FFmpeg WAV conversion happens next.
            _emit(on_event, {"type": "progress", "index": index,
                             "stage": "converting", "fraction": 1.0})
    return [hook]


def _final_path(info: dict, fallback: str) -> str:
    """The post-processed file path yt-dlp actually wrote, if it reports one."""
    try:
        downloads = info.get("requested_downloads") or []
        if downloads and downloads[0].get("filepath"):
            return downloads[0]["filepath"]
    except Exception:
        pass
    return fallback


def _is_cookie_error(exc) -> bool:
    msg = str(exc).lower()
    return "cookie" in msg or "could not copy" in msg


def _download_one(url, output_dir, out_base, index, on_event, source="youtube",
                  should_cancel=None) -> dict:
    """Download a single URL to ``out_base``.wav, walking the fallback ladder
    until one attempt succeeds. Returns a result dict."""
    base = build_media_opts(output_dir, _make_hooks(index, on_event, should_cancel), source)
    base["outtmpl"] = os.path.join(output_dir, out_base + ".%(ext)s")
    fallback = os.path.join(output_dir, out_base + ".wav")

    def attempt(o):
        with yt_dlp.YoutubeDL(o) as ydl:
            return ydl.extract_info(url, download=True)

    first_error = ""  # the most representative failure, before client juggling
    last_error = ""
    cookies_broken = False
    for opts in _attempt_plan(base, source):
        if should_cancel and should_cancel():
            return {"index": index, "status": "skipped", "reason": "cancelled",
                    "filepath": None}
        if cookies_broken:
            # The cookie source is unusable (locked DB, encrypted store): don't
            # burn the remaining attempts on the same failure.
            opts = _strip_cookies(opts)
        try:
            info = attempt(opts)
        except DownloadCancelled:
            return {"index": index, "status": "skipped", "reason": "cancelled",
                    "filepath": None}
        except Exception as exc:  # noqa: BLE001 - every failure feeds the ladder
            last_error = str(exc)
            if _is_cookie_error(exc):
                cookies_broken = True
                continue
            first_error = first_error or last_error
            if _FATAL.search(last_error):
                break
            continue  # anything else: keep walking the ladder

        path = _final_path(info, fallback)
        if not os.path.exists(path) and os.path.exists(fallback):
            path = fallback
        if not os.path.exists(path):
            last_error = "download finished but no WAV was produced"
            first_error = first_error or last_error
            continue
        return {"index": index, "status": "ok", "reason": "", "filepath": path}

    # Report the first real failure: later ladder entries fail in client-specific
    # ways ("DRM protected", "requested format is not available") that say
    # nothing about why the track actually didn't download.
    reason = friendly_reason(first_error or last_error) or "download failed"
    if cookies_broken and "cookie" not in reason.lower():
        reason += " (browser cookies were unreadable, so this ran signed out)"
    return {"index": index, "status": "failed", "reason": reason, "filepath": None}


# --------------------------------------------------------------------------- #
# Search (YouTube / SoundCloud)
# --------------------------------------------------------------------------- #
_SEARCH_PREFIX = {"youtube": "ytsearch", "soundcloud": "scsearch"}


def _extract(url: str, opts: dict, process: bool = True):
    """extract_info with the same cookie fallback the downloader uses."""
    def run(o):
        with yt_dlp.YoutubeDL(o) as ydl:
            return ydl.extract_info(url, download=False, process=process)

    try:
        return run(opts)
    except Exception as exc:  # noqa: BLE001
        if _is_cookie_error(exc) and ("cookiefile" in opts or "cookiesfrombrowser" in opts):
            return run(_strip_cookies(opts))
        raise


def _thumbnail(entry: dict) -> str | None:
    thumbs = entry.get("thumbnails") or []
    if thumbs:
        best = thumbs[-1]
        if isinstance(best, dict) and best.get("url"):
            return best["url"]
    return entry.get("thumbnail")


def _entry_url(entry: dict, source: str) -> str | None:
    url = entry.get("webpage_url") or entry.get("url")
    if url and url.startswith("http"):
        return url
    vid = entry.get("id")
    if vid and source == "youtube":
        return f"https://www.youtube.com/watch?v={vid}"
    return url


def _public_entry(entry: dict, source: str) -> dict:
    title = entry.get("title") or entry.get("fulltitle") or "(untitled)"
    uploader = (entry.get("uploader") or entry.get("channel")
                or entry.get("uploader_id") or "")
    return {
        "id": entry.get("id") or _entry_url(entry, source),
        "url": _entry_url(entry, source),
        "title": title,
        "uploader": uploader,
        "duration": entry.get("duration"),
        "thumbnail": _thumbnail(entry),
        "source": source,
        "label": f"{uploader} - {title}" if uploader else title,
    }


def _looks_like_url(text: str) -> bool:
    return bool(re.match(r"https?://", text.strip(), re.I))


def search(query: str, source: str = "youtube", limit: int = 15) -> list:
    """Search YouTube or SoundCloud, or resolve a pasted URL (a link to a
    playlist/album expands into its tracks)."""
    query = (query or "").strip()
    if not query:
        return []
    if source not in _SEARCH_PREFIX:
        raise ValueError(f"Unknown source: {source}")

    opts = {
        "quiet": True,
        "no_warnings": True,
        "logger": QUIET_LOGGER,
        "extract_flat": "in_playlist",
        "skip_download": True,
        "noplaylist": False,
        **auth_opts(),
    }

    if _looks_like_url(query):
        info = _extract(query, opts)
        found = "soundcloud" if "soundcloud.com" in query.lower() else "youtube"
        entries = info.get("entries")
        if entries is not None:
            return [_public_entry(e, found) for e in entries if e][:200]
        return [_public_entry(info, found)]

    limit = max(1, min(int(limit or 15), 50))
    target = f"{_SEARCH_PREFIX[source]}{limit}:{query}"
    info = _extract(target, opts)
    return [_public_entry(e, source) for e in (info.get("entries") or []) if e]


def _youtube_search_url(query: str, attempts: int = 2):
    """Best YouTube match for a Spotify track. Returns (url, title)."""
    for _ in range(attempts):
        try:
            results = search(query, "youtube", limit=1)
            if results and results[0].get("url"):
                return results[0]["url"], results[0].get("title") or ""
        except Exception:
            continue
    # Fall back to the lightweight scraper if yt-dlp's search is blocked.
    try:
        from youtube_search import YoutubeSearch
        results = YoutubeSearch(query, max_results=1).to_dict()
        if results:
            return ("https://www.youtube.com/watch?v={}".format(results[0]["id"]),
                    results[0].get("title") or "")
    except Exception:
        pass
    return None, ""


def probe_auth(url: str = "https://www.youtube.com/watch?v=jNQXAC9IVRw") -> dict:
    """Check the configured cookies actually reach YouTube. Returns {'ok',
    'detail', ...}.

    Metadata only (``process=False``): the point is to confirm the request is
    accepted and the cookies parse, NOT to pick a downloadable format. Doing
    format selection here would surface "Requested format is not available" on
    videos whose default-client formats need the download ladder — a red herring
    that has nothing to do with whether login worked.
    """
    info_opts = {"quiet": True, "no_warnings": True, "logger": QUIET_LOGGER,
                 "skip_download": True, **auth_opts()}
    summary = auth_summary()
    try:
        with yt_dlp.YoutubeDL(info_opts) as ydl:
            info = ydl.extract_info(url, download=False, process=False)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "detail": friendly_reason(str(exc)), **summary}
    title = info.get("title") or "a video"
    if summary["mode"] == "none":
        detail = f"Reached YouTube and read “{title}” (no login configured)."
    else:
        detail = f"Signed in — reached YouTube and read “{title}”."
    return {"ok": True, "detail": detail, **summary}


# --------------------------------------------------------------------------- #
# Parallel download of a list of items
# --------------------------------------------------------------------------- #
class _NameReserver:
    """Hands out unique output basenames within a single run so parallel
    downloads of identically-titled tracks can't overwrite each other."""

    def __init__(self):
        self._lock = threading.Lock()
        self._taken = set()

    def reserve(self, base: str) -> str:
        with self._lock:
            candidate, n = base, 1
            while candidate.lower() in self._taken:
                n += 1
                candidate = f"{base} ({n})"
            self._taken.add(candidate.lower())
            return candidate


# Failures worth retrying once, single-threaded. Running many downloads at once
# makes YouTube 403 / withhold formats on a few tracks purely from the request
# burst; the same track downloads fine on its own moments later. Genuine dead
# tracks (private/unavailable/no match) are NOT retried.
_TRANSIENT_FAIL = re.compile(
    r"403|forbidden|unable to download video data|requested format is not available"
    r"|drm protect|didn't return a downloadable|temporarily|timed out|timeout"
    r"|http error 5\d\d|throttl|too many requests",
    re.I,
)


def _is_transient_failure(result: dict) -> bool:
    return (result.get("status") == "failed"
            and bool(_TRANSIENT_FAIL.search(result.get("reason") or "")))


def _run_item(index, item, total, output_dir, on_event, should_cancel,
              out_base) -> dict:
    label = item.get("label") or "track"
    source = item.get("source") or "youtube"
    if should_cancel and should_cancel():
        res = {"index": index, "status": "skipped", "reason": "cancelled",
               "filepath": None, "label": label, "source": source}
        _emit(on_event, {"type": "track_done", **res})
        return res

    _emit(on_event, {"type": "track_start", "index": index, "total": total,
                     "label": label, "source": source, "note": item.get("note", "")})

    url = item.get("url")
    if not url:
        url, matched = _youtube_search_url(item.get("query") or label)
        if not url:
            res = {"index": index, "status": "failed",
                   "reason": "no YouTube match found", "filepath": None,
                   "label": label, "source": source}
            _emit(on_event, {"type": "track_done", **res})
            return res
        if matched:
            _emit(on_event, {"type": "track_note", "index": index, "note": matched})

    res = _download_one(url, output_dir, out_base, index, on_event, source, should_cancel)
    res.update({"label": label, "source": source})
    _emit(on_event, {"type": "track_done", **res})
    return res


def download_items(items, output_dir, on_event=None, should_cancel=None,
                   concurrency=None) -> list:
    """Download every item in parallel into ``output_dir``.

    Each item is {'label', 'source', and either 'url' or 'query'}. Results come
    back in the original order, each carrying its ``index``. A short sequential
    retry pass then mops up any track that failed for a transient/rate-limit
    reason during the parallel burst.
    """
    os.makedirs(output_dir, exist_ok=True)
    total = len(items)
    if total == 0:
        return []
    workers = concurrency or appconfig.get_concurrency()
    workers = max(1, min(int(workers), appconfig.MAX_CONCURRENCY, total))

    # Reserve every output name up front so the parallel workers (and any later
    # retry of the same track) always write to the same, unique file.
    reserver = _NameReserver()
    bases = [reserver.reserve(sanitize_filename(it.get("filename") or it.get("label") or "track"))
             for it in items]

    results: list = [None] * total
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="dl") as pool:
        futures = {
            pool.submit(_run_item, i, item, total, output_dir, on_event,
                        should_cancel, bases[i]): i
            for i, item in enumerate(items)
        }
        for future, i in futures.items():
            try:
                results[i] = future.result()
            except Exception as exc:  # noqa: BLE001 - a worker blew up
                item = items[i]
                results[i] = {"index": i, "status": "failed",
                              "reason": friendly_reason(str(exc)), "filepath": None,
                              "label": item.get("label"), "source": item.get("source")}

    # Sequential mop-up: retry rate-limited failures one at a time (only worth it
    # when we actually ran in parallel). A short cooldown first, and spacing
    # between retries, lets YouTube's burst throttle subside — that's what makes
    # the single-threaded retry succeed where the parallel attempt 403'd.
    if workers > 1 and not (should_cancel and should_cancel()):
        retry = [i for i, r in enumerate(results) if _is_transient_failure(r)]
        if retry:
            _emit(on_event, {"type": "retry_start", "count": len(retry)})
            _interruptible_sleep(RETRY_COOLDOWN, should_cancel)
            for pos, i in enumerate(retry):
                if should_cancel and should_cancel():
                    break
                if pos:
                    _interruptible_sleep(RETRY_SPACING, should_cancel)
                again = _run_item(i, items[i], total, output_dir, on_event,
                                  should_cancel, bases[i])
                # Keep the retry outcome (success, or a fresh failure reason).
                results[i] = again
    return results


RETRY_COOLDOWN = 5.0   # seconds to wait before the first retry
RETRY_SPACING = 2.5    # seconds between retries


def _interruptible_sleep(seconds: float, should_cancel=None) -> None:
    """Sleep in short slices so a cancel is still responsive during a cooldown."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if should_cancel and should_cancel():
            return
        time.sleep(0.2)


# --------------------------------------------------------------------------- #
# Playlist / selection download routines
# --------------------------------------------------------------------------- #
def download_spotify_playlist(spotify, playlist_id, output_dir, on_event=None,
                              should_cancel=None, concurrency=None) -> list:
    raw_tracks = get_spotify_tracks(spotify, playlist_id)
    items = [
        {"label": f"{t['artist']} - {t['name']}",
         "query": f"{t['artist']} - {t['name']}",
         "source": "spotify"}
        for t in raw_tracks
    ]
    return download_items(items, output_dir, on_event, should_cancel, concurrency)


def download_selection(selection, output_dir, on_event=None, should_cancel=None,
                       concurrency=None) -> list:
    """Download hand-picked YouTube/SoundCloud results (from the Search tab)."""
    items = []
    for entry in selection:
        label = entry.get("label") or entry.get("title") or "track"
        items.append({
            "label": label,
            "url": entry.get("url"),
            "source": entry.get("source") or "youtube",
        })
    return download_items(items, output_dir, on_event, should_cancel, concurrency)


def summarize(results: list) -> dict:
    """Aggregate per-track results into headline stats."""
    ok = [r for r in results if r["status"] == "ok"]
    failed = [r for r in results if r["status"] == "failed"]
    skipped = [r for r in results if r["status"] == "skipped"]
    return {
        "total": len(results),
        "downloaded": len(ok),
        "failed": len(failed),
        "skipped": len(skipped),
        "failures": [{"label": r["label"], "reason": r["reason"]} for r in failed + skipped],
    }
