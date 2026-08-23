"""FastAPI backend for the Spotify/SoundCloud -> WAV web app."""

import asyncio
import json
import os
import shutil
import subprocess
import sys

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    RedirectResponse,
    StreamingResponse,
)
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import appconfig
import applemusic
import engine
import updater
from server import jobs, spotify_auth

load_dotenv()

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOWNLOADS_ROOT = os.path.abspath(
    os.getenv("DOWNLOADS_DIR", os.path.join(PROJECT_ROOT, "downloads"))
)
DIST_DIR = os.path.join(PROJECT_ROOT, "web", "dist")
# Where to send the browser after the OAuth callback completes.
FRONTEND_URL = os.getenv("FRONTEND_URL", "/")

app = FastAPI(title="Playlist to WAV")

# Allow the Vite dev server (npm run dev) to call the API during development.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def no_cache_html(request, call_next):
    """Never let the browser reuse a cached index.html. The JS/CSS filenames are
    content-hashed so they can cache forever, but a stale shell keeps pointing at
    the previous build's assets — which looks exactly like "the update didn't
    install"."""
    response = await call_next(request)
    if response.headers.get("content-type", "").startswith("text/html"):
        response.headers["Cache-Control"] = "no-cache, must-revalidate"
    return response


class DownloadRequest(BaseModel):
    playlist_id: str
    name: str | None = None
    analyze: bool | None = None
    concurrency: int | None = None


class ApplePlaylistRequest(BaseModel):
    url: str
    name: str | None = None
    analyze: bool | None = None
    concurrency: int | None = None


class SearchItem(BaseModel):
    url: str
    title: str | None = None
    label: str | None = None
    source: str = "youtube"


class SelectionDownloadRequest(BaseModel):
    items: list[SearchItem]
    folder: str | None = None  # subfolder of downloads/ (defaults to "Singles")
    analyze: bool | None = None
    concurrency: int | None = None


class SpotifyAppRequest(BaseModel):
    client_id: str
    client_secret: str


class SettingsRequest(BaseModel):
    """Partial update: only the fields actually present in the request body are
    written, so the UI can save one setting without clearing the others."""
    cookies_browser: str | None = None
    cookies_file: str | None = None
    concurrency: int | None = None
    analyze: bool | None = None
    music_service: str | None = None


class BuildRequest(BaseModel):
    folder: str  # name of the set folder to create
    files: list[str]  # paths relative to the downloads directory
    dest: str | None = None  # base directory to create the set folder in
    mode: str = "copy"  # "copy" (keep library intact) | "move"


class BpmRequest(BaseModel):
    rel_path: str
    bpm: int


class DeleteRequest(BaseModel):
    files: list[str]  # paths relative to the downloads directory


# --------------------------------------------------------------------------- #
# Config / auth
# --------------------------------------------------------------------------- #
@app.get("/api/config")
def get_config():
    auth = engine.auth_summary()
    return {
        "has_credentials": spotify_auth.has_credentials(),
        "credentials_source": spotify_auth.credentials_source(),
        "authenticated": spotify_auth.is_authenticated(),
        "redirect_uri": spotify_auth.get_redirect_uri(),
        "cookies_browser": appconfig.get_stored_cookies_browser(),
        "cookies_file": auth["cookies_file"],
        "cookies_file_ok": auth["cookies_file_ok"],
        "cookies_mode": auth["mode"],
        "concurrency": appconfig.get_concurrency(),
        "max_concurrency": appconfig.MAX_CONCURRENCY,
        "analyze": appconfig.get_analyze(),
        "music_service": appconfig.get_music_service(),
        "ytdlp_version": _ytdlp_version(),
        "app_version": updater.current_version(),
        "downloads_dir": DOWNLOADS_ROOT,
        "sets_dir": appconfig.get_sets_dir(),
    }


def _ytdlp_version() -> str:
    try:
        import yt_dlp
        return yt_dlp.version.__version__
    except Exception:  # noqa: BLE001
        return "unknown"


@app.post("/api/settings")
def set_settings(req: SettingsRequest):
    provided = req.model_fields_set
    if "cookies_browser" in provided:
        appconfig.set_cookies_browser(req.cookies_browser)
    if "cookies_file" in provided:
        path = (req.cookies_file or "").strip()
        if path and not os.path.isfile(path):
            raise HTTPException(400, f"No such file: {path}")
        appconfig.set_cookies_file(path or None)
    if "concurrency" in provided and req.concurrency is not None:
        appconfig.set_concurrency(req.concurrency)
    if "analyze" in provided and req.analyze is not None:
        appconfig.set_analyze(req.analyze)
    if "music_service" in provided and req.music_service is not None:
        appconfig.set_music_service(req.music_service)
    return {"ok": True, **get_config()}


@app.post("/api/spotify-app")
def set_spotify_app(req: SpotifyAppRequest):
    cid = req.client_id.strip()
    secret = req.client_secret.strip()
    if not cid or not secret:
        raise HTTPException(400, "Both Client ID and Client Secret are required.")
    spotify_auth.save_app(cid, secret)
    spotify_auth.logout()  # any existing token belonged to the previous app
    return {"ok": True}


@app.delete("/api/spotify-app")
def clear_spotify_app():
    spotify_auth.clear_app()
    spotify_auth.logout()
    return {"ok": True}


@app.get("/login")
def login():
    url = spotify_auth.authorize_url()
    if not url:
        raise HTTPException(400, "Spotify credentials are not configured (.env).")
    return RedirectResponse(url)


@app.get("/callback")
def callback(code: str | None = None, error: str | None = None):
    if error:
        return HTMLResponse(_auth_error_page(error), status_code=400)
    if not code:
        return HTMLResponse(_auth_error_page("missing_code"), status_code=400)
    try:
        spotify_auth.handle_callback(code)
    except Exception as exc:  # noqa: BLE001 - token exchange failure
        return HTMLResponse(_auth_error_page(str(exc)), status_code=400)
    return RedirectResponse(FRONTEND_URL)


def _auth_error_page(reason: str) -> str:
    """A friendly page explaining the usual causes of a Spotify auth failure."""
    return f"""<!doctype html>
<html><head><meta charset="utf-8"><title>Spotify login failed</title>
<style>
  body {{ font-family: system-ui, sans-serif; background:#0e1014; color:#e7e9ee;
         max-width:680px; margin:48px auto; padding:0 20px; line-height:1.5; }}
  code {{ background:#1f232c; padding:1px 6px; border-radius:5px; }}
  li {{ margin:8px 0; }} a {{ color:#1db954; }}
  .err {{ color:#ff9b9e; }}
</style></head><body>
<h1>Spotify login failed</h1>
<p>Spotify returned: <span class="err"><code>{reason}</code></span></p>
<p>The app's request was valid, so this is almost always a setting on your
<a href="https://developer.spotify.com/dashboard" target="_blank">Spotify app</a>.
Check, in order:</p>
<ol>
  <li><b>User not on the allowlist (most common).</b> New apps are in
      <i>Development Mode</i>, where only allowlisted accounts can log in.
      Open your app → <b>User Management</b> and add the name + email of the
      Spotify account you're logging in with. (The account that created the app
      is already allowed — so add any <i>other</i> account, including friends.)</li>
  <li><b>Web API not enabled.</b> In <b>Edit Settings</b>, make sure
      <b>Web API</b> is selected under "Which API/SDKs are you planning to use?"</li>
  <li><b>Wrong app / redirect URI.</b> Confirm the <code>CLIENT_ID</code> in your
      <code>.env</code> belongs to the same app that lists
      <code>http://127.0.0.1:8000/callback</code> under Redirect URIs (and that
      you saved it).</li>
</ol>
<p>Then <a href="/login">try connecting again</a>.</p>
</body></html>"""


@app.post("/api/logout")
def logout():
    spotify_auth.logout()
    return {"ok": True}


@app.get("/api/me")
def me():
    client = spotify_auth.get_client()
    if not client:
        raise HTTPException(401, "Not logged in.")
    try:
        profile = client.current_user()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(401, f"Spotify session invalid: {exc}")
    return {
        "id": profile.get("id"),
        "display_name": profile.get("display_name"),
        "image": (profile.get("images") or [{}])[0].get("url"),
    }


@app.get("/api/playlists")
def playlists():
    client = spotify_auth.get_client()
    if not client:
        raise HTTPException(401, "Not logged in.")
    return {"playlists": engine.list_user_playlists(client)}


# --------------------------------------------------------------------------- #
# Downloads
# --------------------------------------------------------------------------- #
def _job_options(analyze: bool | None, concurrency: int | None) -> tuple[bool, int]:
    """Per-request overrides, falling back to the saved settings."""
    resolved_analyze = appconfig.get_analyze() if analyze is None else bool(analyze)
    resolved_workers = concurrency or appconfig.get_concurrency()
    resolved_workers = max(1, min(int(resolved_workers), appconfig.MAX_CONCURRENCY))
    return resolved_analyze, resolved_workers


@app.post("/api/download")
def start_download(req: DownloadRequest):
    client = spotify_auth.get_client()
    if not client:
        raise HTTPException(401, "Not logged in to Spotify.")
    if not req.playlist_id:
        raise HTTPException(400, "playlist_id is required.")
    name = req.name or engine.get_playlist_name(client, req.playlist_id)
    analyze, workers = _job_options(req.analyze, req.concurrency)
    # Each playlist saves into its own folder under downloads/.
    output_dir = os.path.join(DOWNLOADS_ROOT, engine.sanitize_filename(name))
    job = jobs.create("spotify", name, output_dir, analyze, workers)

    def runner(emit, should_cancel, _client=client, _pid=req.playlist_id,
               _out=output_dir, _workers=workers):
        return engine.download_spotify_playlist(
            _client, _pid, _out, on_event=emit, should_cancel=should_cancel,
            concurrency=_workers,
        )

    jobs.start(job, runner)
    return {"job_id": job.id, "name": name}


# --------------------------------------------------------------------------- #
# App updates (download the latest release zip from GitHub and unpack it)
# --------------------------------------------------------------------------- #
@app.get("/api/update/check")
def update_check():
    try:
        return updater.check_for_update()
    except updater.UpdateError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/update/apply")
def update_apply():
    """Install the newest release. User data (downloads, sets, settings,
    credentials, the virtualenv) is on a protected list and never touched."""
    try:
        return updater.perform_update()
    except updater.UpdateError as exc:
        raise HTTPException(400, str(exc))
    except Exception as exc:  # noqa: BLE001 - disk/permission failure
        raise HTTPException(500, f"The update couldn't be installed: {exc}")


# --------------------------------------------------------------------------- #
# Apple Music (public playlist/album links — no Apple Developer account needed)
# --------------------------------------------------------------------------- #
@app.get("/api/apple/playlist")
def apple_playlist(url: str):
    """Preview a public Apple Music playlist or album before downloading it."""
    try:
        info = applemusic.fetch_collection(url)
    except applemusic.AppleMusicError as exc:
        raise HTTPException(400, str(exc))
    except Exception as exc:  # noqa: BLE001 - unexpected parse/network failure
        raise HTTPException(502, f"Couldn't read that Apple Music page: {exc}")
    return {
        "name": info["name"],
        "kind": info["kind"],
        "url": info["url"],
        "image": info["image"],
        "tracks_total": len(info["tracks"]),
        "reported_total": info["reported_total"],
        "truncated": info["truncated"],
        # A short preview so the user can confirm it's the right playlist.
        "preview": [
            {"name": t["name"], "artist": t["artist"]} for t in info["tracks"][:8]
        ],
    }


@app.post("/api/apple/download")
def start_apple_download(req: ApplePlaylistRequest):
    try:
        info = applemusic.fetch_collection(req.url)
    except applemusic.AppleMusicError as exc:
        raise HTTPException(400, str(exc))
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, f"Couldn't read that Apple Music page: {exc}")

    name = req.name or info["name"]
    analyze, workers = _job_options(req.analyze, req.concurrency)
    output_dir = os.path.join(DOWNLOADS_ROOT, engine.sanitize_filename(name))
    items = applemusic.to_items(info["tracks"])
    job = jobs.create("applemusic", name, output_dir, analyze, workers)

    def runner(emit, should_cancel, _items=items, _out=output_dir, _workers=workers):
        return engine.download_items(
            _items, _out, on_event=emit, should_cancel=should_cancel,
            concurrency=_workers,
        )

    jobs.start(job, runner)
    return {"job_id": job.id, "name": name, "tracks_total": len(items)}


# --------------------------------------------------------------------------- #
# Search (YouTube / SoundCloud) + download of hand-picked tracks
# --------------------------------------------------------------------------- #
@app.get("/api/search")
def search(q: str, source: str = "youtube", limit: int = 15):
    query = (q or "").strip()
    if not query:
        raise HTTPException(400, "A search query is required.")
    if source not in engine.SOURCES:
        raise HTTPException(400, f"Unknown source: {source}")
    try:
        results = engine.search(query, source, limit)
    except Exception as exc:  # noqa: BLE001 - extractor/network failure
        raise HTTPException(502, engine.friendly_reason(str(exc)))
    return {"results": results, "source": source, "query": query}


@app.post("/api/download/selection")
def start_selection_download(req: SelectionDownloadRequest):
    if not req.items:
        raise HTTPException(400, "No tracks selected.")
    folder = engine.sanitize_filename(req.folder or "Singles")
    analyze, workers = _job_options(req.analyze, req.concurrency)
    output_dir = os.path.join(DOWNLOADS_ROOT, folder)
    selection = [
        {"url": it.url, "label": it.label or it.title, "source": it.source}
        for it in req.items
    ]
    sources = {it.source for it in req.items}
    job = jobs.create("+".join(sorted(sources)) or "search", folder, output_dir,
                      analyze, workers)

    def runner(emit, should_cancel, _sel=selection, _out=output_dir, _workers=workers):
        return engine.download_selection(
            _sel, _out, on_event=emit, should_cancel=should_cancel,
            concurrency=_workers,
        )

    jobs.start(job, runner)
    return {"job_id": job.id, "name": folder}


# --------------------------------------------------------------------------- #
# YouTube / SoundCloud login helpers
# --------------------------------------------------------------------------- #
@app.post("/api/youtube/test")
def youtube_test():
    """Check that the configured cookies actually let us reach YouTube."""
    return engine.probe_auth()


@app.post("/api/youtube/update-ytdlp")
def update_ytdlp():
    """Upgrade yt-dlp in the running virtualenv. YouTube changes break older
    releases regularly, and a stale yt-dlp is the usual cause of HTTP 403."""
    before = _ytdlp_version()
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "pip", "install", "--upgrade",
             "--disable-pip-version-check", "yt-dlp"],
            capture_output=True, text=True, timeout=300,
        )
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(500, f"Could not run pip: {exc}")
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-3:]
        raise HTTPException(500, "pip failed: " + " ".join(tail))
    return {
        "ok": True,
        "before": before,
        # The upgraded module only loads on the next server start.
        "restart_required": True,
        "output": (proc.stdout or "").strip().splitlines()[-1:],
    }


@app.post("/api/jobs/{job_id}/cancel")
def cancel_job(job_id: str):
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(404, "Unknown job.")
    job.cancel.set()
    return {"ok": True}


@app.get("/api/jobs/{job_id}")
def job_snapshot(job_id: str):
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(404, "Unknown job.")
    return job.snapshot()


@app.get("/api/jobs/{job_id}/events")
async def job_events(job_id: str):
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(404, "Unknown job.")

    async def gen():
        sent = 0
        while True:
            while sent < len(job.events):
                yield f"data: {json.dumps(job.events[sent])}\n\n"
                sent += 1
            if job.status in ("done", "error"):
                while sent < len(job.events):  # flush any final stragglers
                    yield f"data: {json.dumps(job.events[sent])}\n\n"
                    sent += 1
                break
            await asyncio.sleep(0.2)

    return StreamingResponse(gen(), media_type="text/event-stream")


# --------------------------------------------------------------------------- #
# Library (the Build tab): browse everything already downloaded
# --------------------------------------------------------------------------- #
def _load_analysis_index(root: str) -> dict:
    """Merge every _analysis.json under root into a {filename: info} map, so a
    track's BPM/key is found even after it's been moved into another folder."""
    index = {}
    for dirpath, _dirs, files in os.walk(root):
        if "_analysis.json" in files:
            try:
                with open(os.path.join(dirpath, "_analysis.json"), encoding="utf-8") as fh:
                    data = json.load(fh)
                if isinstance(data, dict):
                    index.update(data)
            except (OSError, ValueError):
                pass
    return index


@app.get("/api/library")
def library():
    root = os.path.abspath(DOWNLOADS_ROOT)
    if not os.path.isdir(root):
        return {"tracks": [], "playlists": []}
    analysis = _load_analysis_index(root)
    tracks, playlists = [], set()
    for dirpath, _dirs, files in os.walk(root):
        for fn in files:
            if not fn.lower().endswith(".wav"):
                continue
            rel = os.path.relpath(os.path.join(dirpath, fn), root)
            parts = rel.split(os.sep)
            playlist = parts[0] if len(parts) > 1 else "(loose files)"
            subfolder = os.sep.join(parts[1:-1])
            info = analysis.get(fn, {})
            playlists.add(playlist)
            tracks.append({
                "rel_path": rel.replace(os.sep, "/"),
                "filename": fn,
                "playlist": playlist,
                "subfolder": subfolder,
                "label": info.get("label") or os.path.splitext(fn)[0],
                "bpm": info.get("bpm"),
                "key": info.get("key"),
                "camelot": info.get("camelot"),
            })
    return {"tracks": tracks, "playlists": sorted(playlists)}


@app.get("/api/audio")
def audio(path: str):
    """Stream a downloaded WAV for in-browser preview (supports range/seek)."""
    root = os.path.abspath(DOWNLOADS_ROOT)
    src = os.path.abspath(os.path.join(root, path.replace("/", os.sep)))
    try:
        inside = os.path.commonpath([src, root]) == root
    except ValueError:
        inside = False
    if not inside or not os.path.isfile(src):
        raise HTTPException(404, "Not found.")
    return FileResponse(src, media_type="audio/wav")


@app.post("/api/library/build")
def library_build(req: BuildRequest):
    """Assemble a set: copy (or move) selected library tracks into a named
    folder inside a chosen destination, kept OUTSIDE the downloads library so it
    doesn't show up as a playlist."""
    folder = engine.sanitize_filename(req.folder)
    if not folder:
        raise HTTPException(400, "A folder name is required.")
    if not req.files:
        raise HTTPException(400, "No tracks selected.")

    base = (req.dest or "").strip() or appconfig.get_sets_dir()
    base = os.path.abspath(os.path.expanduser(base))
    downloads = os.path.abspath(DOWNLOADS_ROOT)
    # Keep sets out of the downloads library (else they reappear as playlists).
    try:
        if os.path.commonpath([base, downloads]) == downloads:
            raise HTTPException(400, "Choose a destination outside the downloads folder.")
    except ValueError:
        pass  # different drive — definitely outside downloads

    dest_dir = os.path.join(base, folder)
    try:
        os.makedirs(dest_dir, exist_ok=True)
    except OSError as exc:
        raise HTTPException(400, f"Could not create folder: {exc}")

    # Remember the chosen base for next time.
    appconfig.set_sets_dir(base)

    added, errors = [], []
    for rel in req.files:
        src = os.path.abspath(os.path.join(downloads, rel.replace("/", os.sep)))
        try:
            inside = os.path.commonpath([src, downloads]) == downloads
        except ValueError:
            inside = False
        if not inside or not os.path.isfile(src):
            errors.append({"file": rel, "reason": "file not found"})
            continue
        dst = os.path.join(dest_dir, os.path.basename(src))
        try:
            if req.mode == "move":
                shutil.move(src, dst)
            else:
                shutil.copy2(src, dst)
            added.append(os.path.basename(src))
        except OSError as exc:
            errors.append({"file": rel, "reason": str(exc)})

    return {"folder": folder, "dest": dest_dir, "added": added, "errors": errors}


@app.post("/api/library/bpm")
def set_bpm(req: BpmRequest):
    """Manually correct a track's BPM (e.g. a half/double-time misdetection).
    Updates the analysis sidecar in the track's playlist folder."""
    if req.bpm < 20 or req.bpm > 400:
        raise HTTPException(400, "BPM must be between 20 and 400.")
    root = os.path.abspath(DOWNLOADS_ROOT)
    src = os.path.abspath(os.path.join(root, req.rel_path.replace("/", os.sep)))
    try:
        inside = os.path.commonpath([src, root]) == root
    except ValueError:
        inside = False
    if not inside:
        raise HTTPException(400, "Invalid path.")

    filename = os.path.basename(src)
    parts = os.path.relpath(src, root).split(os.sep)
    playlist_dir = os.path.join(root, parts[0]) if len(parts) > 1 else root
    sidecar = os.path.join(playlist_dir, "_analysis.json")

    data = {}
    if os.path.isfile(sidecar):
        try:
            with open(sidecar, encoding="utf-8") as fh:
                loaded = json.load(fh)
            if isinstance(loaded, dict):
                data = loaded
        except (OSError, ValueError):
            data = {}
    entry = data.get(filename) or {}
    entry["bpm"] = int(req.bpm)
    entry.setdefault("label", os.path.splitext(filename)[0])
    data[filename] = entry
    try:
        os.makedirs(playlist_dir, exist_ok=True)
        with open(sidecar, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)
    except OSError as exc:
        raise HTTPException(400, f"Could not save BPM: {exc}")
    return {"ok": True, "bpm": int(req.bpm)}


@app.post("/api/library/delete")
def library_delete(req: DeleteRequest):
    """Permanently delete selected WAVs from the downloads library."""
    if not req.files:
        raise HTTPException(400, "No tracks selected.")
    root = os.path.abspath(DOWNLOADS_ROOT)
    deleted, errors = [], []
    for rel in req.files:
        src = os.path.abspath(os.path.join(root, rel.replace("/", os.sep)))
        try:
            inside = os.path.commonpath([src, root]) == root
        except ValueError:
            inside = False
        if not inside or not os.path.isfile(src):
            errors.append({"file": rel, "reason": "file not found"})
            continue
        try:
            os.remove(src)
            deleted.append(rel)
        except OSError as exc:
            errors.append({"file": rel, "reason": str(exc)})
    return {"deleted": deleted, "errors": errors}


@app.post("/api/pick-folder")
def pick_folder():
    """Open a native folder-chooser on the user's desktop and return the path.
    Works because the app runs locally. Returns an empty path if cancelled."""
    script = (
        "import tkinter as tk\n"
        "from tkinter import filedialog\n"
        "r = tk.Tk(); r.withdraw(); r.attributes('-topmost', True)\n"
        "p = filedialog.askdirectory(title='Choose where to save sets')\n"
        "print(p or '')\n"
    )
    try:
        out = subprocess.run([sys.executable, "-c", script],
                             capture_output=True, text=True, timeout=180)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(500, f"Could not open the folder picker: {exc}")
    return {"path": out.stdout.strip()}


@app.post("/api/pick-file")
def pick_file():
    """Native file-chooser for a cookies.txt export. Empty path == cancelled."""
    script = (
        "import tkinter as tk\n"
        "from tkinter import filedialog\n"
        "r = tk.Tk(); r.withdraw(); r.attributes('-topmost', True)\n"
        "p = filedialog.askopenfilename(title='Choose your cookies.txt',\n"
        "    filetypes=[('Cookie files', '*.txt'), ('All files', '*.*')])\n"
        "print(p or '')\n"
    )
    try:
        out = subprocess.run([sys.executable, "-c", script],
                             capture_output=True, text=True, timeout=180)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(500, f"Could not open the file picker: {exc}")
    return {"path": out.stdout.strip()}


# --------------------------------------------------------------------------- #
# Static frontend (built bundle). Mounted last so /api/* and auth routes win.
# --------------------------------------------------------------------------- #
if os.path.isdir(DIST_DIR):
    app.mount("/", StaticFiles(directory=DIST_DIR, html=True), name="static")
else:
    @app.get("/")
    def dev_placeholder():
        return {
            "message": "Frontend not built yet. Run the Vite dev server "
                       "(cd web && npm install && npm run dev) or build it "
                       "(npm run build), then reload."
        }
