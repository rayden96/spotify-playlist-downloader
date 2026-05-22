# Spotify Playlist Downloader

A small **local web app** that turns your Spotify playlists into folders of WAV
files, detects each track's **BPM and musical key** (Camelot), and lets you
preview tracks and assemble them into **set folders** for DJing.

Spotify only gives out track *metadata*, so each track is matched and pulled
from YouTube, then saved as WAV. Everything runs locally on your machine.

---

## Features

- **Pick a playlist** — log in with Spotify and choose from all your playlists.
- **Live progress** — a per-track progress bar while downloading, then a stats panel (downloaded / failed / skipped, with reasons).
- **BPM + key detection** — every track is analyzed and shown with its tempo and Camelot key.
- **Build sets** — browse your whole downloaded library, filter/sort by BPM, key, or playlist, search, **preview tracks with a built-in player**, and copy a selection into a named folder anywhere on your computer.
- **One-click launch** — double-click `run.bat`; no command line needed.

---

## Installation

You only need **Python**. ffmpeg and all Python packages are installed
automatically; the web interface ships pre-built, so **Node.js is not required**
to run it.

### 1. Install Python
Install **Python 3.10 or newer** from [python.org](https://python.org).
On Windows, tick **“Add Python to PATH”** during setup.

### 2. Create your own Spotify app (one time)
This app reads playlists through the Spotify API, which requires your **own**
free Spotify app credentials.
1. Go to the [Spotify Developer Dashboard](https://developer.spotify.com/dashboard) and click **Create app** (any name/description).
2. Under “Which API/SDKs are you planning to use?”, tick **Web API**.
3. In **Settings → Redirect URIs**, add exactly:
   ```
   http://127.0.0.1:8000/callback
   ```
4. Copy your **Client ID** and **Client Secret**.

### 3. Launch
Double-click **`run.bat`**. The first run installs everything (a few minutes)
and opens your browser at **http://127.0.0.1:8000**. Later runs start almost
instantly. Close the window to stop the app.

### 4. Connect Spotify
On first launch the **Spotify** panel asks for your Client ID and Client Secret
(from step 2) — paste them in and click **Save**. Then click **Connect Spotify**
and approve access. That's it.

> The account you log in with must be allowed on your app. The account that
> created the app is allowed automatically; to let anyone else in, add their
> Spotify email under **Dashboard → your app → User Management**.

---

## How to use the app

The two tabs live in the header:

### Download
1. Click a playlist's **Download** button.
2. Watch the progress bar. When downloads finish, the app analyzes **BPM and key**.
3. You get a results table; each playlist is saved to `downloads/<playlist name>/`.

### Build
1. Open the **Build** tab to see every downloaded track in one place.
2. **Search**, **filter** by playlist / Camelot key / BPM range, and **sort** by any column.
3. Hit **▶** on a row to **preview** it in the bottom player (with a scrubber).
4. Tick the tracks you want, set the **destination folder** on your computer, name the set, and click **Build set** — the selected tracks are copied into `your-folder/<set name>/`. Set folders live wherever you choose and stay separate from the downloads library.

---

## How it works (backend)

```
engine.py     Core logic. Fetches track lists from the Spotify API, finds audio
              with yt-dlp (YouTube search), and converts to WAV with ffmpeg.

analysis.py   BPM via librosa beat tracking; musical key via Krumhansl-Schmuckler
              chroma correlation, mapped to the Camelot wheel.

appconfig.py  Local settings (.settings.json): YouTube cookie browser, default
              sets destination.

server/       FastAPI backend.
  main.py          HTTP routes + serves the built web UI.
  spotify_auth.py  Spotify OAuth login; your app credentials and token are
                   stored locally on your machine.
  jobs.py          Runs each download in a background thread. Progress events
                   are streamed to the browser with Server-Sent Events; then the
                   tracks are analyzed and a sidecar `_analysis.json` is written.

web/          React + Vite user interface (built into web/dist, which FastAPI
              serves). Talks to the backend via fetch + EventSource.

run.bat       Creates a local Python virtual environment, installs
              requirements.txt (reinstalling only when it changes), builds the
              UI if it's missing, and starts the server on localhost:8000.
```

**Flow:** `run.bat` → FastAPI serves the React app → you connect Spotify and pick
a playlist → backend starts a job thread → yt-dlp downloads + ffmpeg makes WAVs →
librosa analyzes BPM/key → progress streams live to the UI → you assemble sets in
the Build tab.

---

## Audio quality

Spotify tracks are matched on YouTube (which is already lossy), then saved as
WAV. Saving as WAV avoids a second lossy conversion step, but the quality
ceiling is the YouTube source — it is not true CD quality.

### Age-restricted tracks
Some YouTube videos require a sign-in. If a track fails with “Sign in to confirm
your age”, set **YouTube login** on the Download tab to a browser you're signed
into YouTube on, then download the playlist again.

---

## Sharing with friends

Zip the project folder (you can leave out `.venv` and `web/node_modules`) and
send it — they just need Python, then double-click `run.bat`. **Each person uses
their own Spotify app:** they create one (steps above) and enter their own Client
ID/Secret in the app's Spotify panel. No credentials are bundled with the
project.

---

## Command-line version

A terminal version is also available:
```
python downloader.py
```

---

## Developing the UI

The shipped `web/dist` is what the app serves. If you change anything under
`web/src`, rebuild it (requires [Node.js](https://nodejs.org)):
```
cd web
npm install      # first time only
npm run build
```
For live-reload while developing: `npm run dev` (serves on :5173 and proxies the
API to :8000). Set `FRONTEND_URL=http://127.0.0.1:5173/` in `.env` so Spotify
login returns you to the dev server.

---

## Troubleshooting

- **“Spotify isn't configured.”** — Enter your Client ID and Client Secret in the Spotify panel (or set them in `.env`).
- **Login fails / “redirect URI mismatch.”** — Make sure `http://127.0.0.1:8000/callback` is listed in your Spotify app's Redirect URIs.
- **`server_error` when connecting.** — Your Spotify account must be allowed on the app (add it under **User Management**), and **Web API** must be enabled in the app settings.
- **A track failed with “Sign in to confirm your age.”** — Set **YouTube login** on the Download tab to a browser you're signed into, then download again.
- **Analysis seems slow on the first track.** — librosa has a one-time warm-up (~30s); after that it's a few seconds per track.
- **No UI appears (just text/JSON).** — `web/dist` is missing. Install Node.js and run again (it builds automatically), or rebuild with `cd web && npm run build`.
- **Re-run setup from scratch.** — Delete the `.venv` folder and run `run.bat` again.

---

## Why no standalone `.exe`?

The audio-analysis libraries (librosa / numba / scipy) make a packaged
executable very large (300 MB+) and fragile to build. The `run.bat` + local
virtual-environment approach is smaller, more reliable, and trivial to update —
while still being a one-double-click experience.

Done by Rayden :))
