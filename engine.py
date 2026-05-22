"""Importable download engine for the Spotify -> WAV tool.

This module contains no ``input()`` prompts and never calls ``os.chdir`` so it
can be driven by both the CLI (downloader.py) and the web backend. The download
routine accepts an explicit ``output_dir`` and an optional ``on_event``
callback used to stream progress to the caller.

Event dicts passed to ``on_event``:
  {"type": "track_start", "index": int, "total": int, "label": str,
   "source": "spotify", "note": str}
  {"type": "progress", "index": int, "stage": "downloading"|"converting",
   "fraction": float|None}
  {"type": "track_done", "index": int, "label": str, "source": str,
   "status": "ok"|"failed"|"skipped", "reason": str, "filepath": str|None}
"""

import os
import re
import shutil

import yt_dlp
from youtube_search import YoutubeSearch

try:
    from yt_dlp.utils import DownloadCancelled
except ImportError:  # pragma: no cover - very old yt-dlp
    class DownloadCancelled(Exception):
        pass

import appconfig

SPOTIFY_SCOPE = "playlist-read-private playlist-read-collaborative"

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


def _apply_ffmpeg(opts: dict) -> dict:
    location = _ffmpeg_location()
    if location:
        opts["ffmpeg_location"] = location
    return opts


def build_youtube_opts(output_dir: str, progress_hooks=None) -> dict:
    # Spotify tracks have no free lossless source, so they're matched on YouTube
    # (already lossy). Decode straight to WAV instead of transcoding through MP3
    # first, which avoids a second lossy generation.
    opts = {
        "format": "bestaudio/best",
        "noplaylist": True,
        "outtmpl": os.path.join(output_dir, "%(title)s.%(ext)s"),
        "postprocessors": [{"key": "FFmpegExtractAudio", "preferredcodec": "wav"}],
        "quiet": True,
        "no_warnings": True,
    }
    # Borrow browser cookies (if configured) to download age-restricted videos.
    browser = appconfig.get_cookies_browser()
    if browser:
        opts["cookiesfrombrowser"] = (browser,)
    if progress_hooks:
        opts["progress_hooks"] = progress_hooks
    return _apply_ffmpeg(opts)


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


def _youtube_search_url(query: str, attempts: int = 5):
    for _ in range(attempts):
        try:
            results = YoutubeSearch(query, max_results=1).to_dict()
            if results:
                return "https://www.youtube.com/watch?v={}".format(results[0]["id"])
        except Exception:
            continue
    return None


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


def _download_one(url, output_dir, out_base, index, on_event, opts_builder,
                  should_cancel=None) -> dict:
    """Download a single URL to ``out_base``.wav. Returns a result dict."""
    opts = opts_builder(output_dir, progress_hooks=_make_hooks(index, on_event, should_cancel))
    opts["outtmpl"] = os.path.join(output_dir, out_base + ".%(ext)s")
    fallback = os.path.join(output_dir, out_base + ".wav")

    def attempt(o):
        with yt_dlp.YoutubeDL(o) as ydl:
            return ydl.extract_info(url, download=True)

    try:
        try:
            info = attempt(opts)
        except DownloadCancelled:
            return {"index": index, "status": "skipped", "reason": "cancelled",
                    "filepath": None}
        except Exception as exc:
            # If the browser cookie database couldn't be read (e.g. Chrome is
            # open and locks it), retry without cookies so non-restricted tracks
            # still download. Age-restricted ones then fail with a clear reason.
            if "cookiesfrombrowser" in opts and _is_cookie_error(exc):
                no_cookies = {k: v for k, v in opts.items() if k != "cookiesfrombrowser"}
                info = attempt(no_cookies)
            else:
                raise
        path = _final_path(info, fallback)
        if not os.path.exists(path) and os.path.exists(fallback):
            path = fallback
        if not os.path.exists(path):
            return {"index": index, "status": "failed",
                    "reason": "download finished but no WAV was produced",
                    "filepath": None}
        return {"index": index, "status": "ok", "reason": "", "filepath": path}
    except Exception as exc:
        return {"index": index, "status": "failed", "reason": str(exc), "filepath": None}


# --------------------------------------------------------------------------- #
# Playlist download routines
# --------------------------------------------------------------------------- #
def download_spotify_playlist(spotify, playlist_id, output_dir, on_event=None,
                              should_cancel=None) -> list:
    os.makedirs(output_dir, exist_ok=True)
    raw_tracks = get_spotify_tracks(spotify, playlist_id)
    total = len(raw_tracks)
    results = []
    for i, t in enumerate(raw_tracks):
        if should_cancel and should_cancel():
            break
        label = f"{t['artist']} - {t['name']}"
        _emit(on_event, {"type": "track_start", "index": i, "total": total,
                         "label": label, "source": "spotify", "note": ""})
        url = _youtube_search_url(label)
        if not url:
            res = {"index": i, "status": "failed",
                   "reason": "no YouTube match found", "filepath": None}
        else:
            res = _download_one(url, output_dir, sanitize_filename(label), i,
                                on_event, build_youtube_opts, should_cancel)
        res.update({"label": label, "source": "spotify"})
        results.append(res)
        _emit(on_event, {"type": "track_done", **res})
        if should_cancel and should_cancel():
            break
    return results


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
