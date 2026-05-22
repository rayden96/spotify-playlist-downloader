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
import engine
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


class DownloadRequest(BaseModel):
    playlist_id: str
    name: str | None = None


class SpotifyAppRequest(BaseModel):
    client_id: str
    client_secret: str


class SettingsRequest(BaseModel):
    cookies_browser: str | None = None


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
    return {
        "has_credentials": spotify_auth.has_credentials(),
        "credentials_source": spotify_auth.credentials_source(),
        "authenticated": spotify_auth.is_authenticated(),
        "redirect_uri": spotify_auth.get_redirect_uri(),
        "cookies_browser": appconfig.get_stored_cookies_browser(),
        "downloads_dir": DOWNLOADS_ROOT,
        "sets_dir": appconfig.get_sets_dir(),
    }


@app.post("/api/settings")
def set_settings(req: SettingsRequest):
    appconfig.set_cookies_browser(req.cookies_browser)
    return {"ok": True, "cookies_browser": appconfig.get_stored_cookies_browser()}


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
@app.post("/api/download")
def start_download(req: DownloadRequest):
    client = spotify_auth.get_client()
    if not client:
        raise HTTPException(401, "Not logged in to Spotify.")
    if not req.playlist_id:
        raise HTTPException(400, "playlist_id is required.")
    name = req.name or engine.get_playlist_name(client, req.playlist_id)
    # Each playlist saves into its own folder under downloads/.
    output_dir = os.path.join(DOWNLOADS_ROOT, engine.sanitize_filename(name))
    job = jobs.create("spotify", name, output_dir)

    def runner(emit, should_cancel, _client=client, _pid=req.playlist_id, _out=output_dir):
        return engine.download_spotify_playlist(
            _client, _pid, _out, on_event=emit, should_cancel=should_cancel
        )

    jobs.start(job, runner)
    return {"job_id": job.id, "name": name}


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
