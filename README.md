# Playlist Downloader

A small **local web app** that turns your **Spotify** or **Apple Music**
playlists — or anything you can find on YouTube and SoundCloud — into folders of
WAV files, detects each track's **BPM and musical key** (Camelot), and lets you
preview tracks and assemble them into **set folders** for DJing.

Streaming services only hand out track *metadata*, so each track is matched and
pulled from YouTube, then saved as WAV. Everything runs locally on your machine.

---

## Features

- **Pick a playlist** — log in with Spotify and choose from all your playlists, or switch the Playlists tab to **Apple Music** and paste a playlist link (no Apple ID, no Apple Developer account).
- **Search YouTube & SoundCloud** — search by name (or paste a link, including playlist links), tick the versions you want, and download them straight to WAV.
- **Parallel downloads** — several tracks at once (1–8, your choice), so a big playlist finishes in a fraction of the time.
- **Live progress** — a per-track progress bar while downloading, then a stats panel (downloaded / failed / skipped, with reasons).
- **BPM + key detection** — every track is analyzed and shown with its tempo and Camelot key. Can be switched off for download-only speed.
- **Build sets** — browse your whole downloaded library, filter/sort by BPM, key, or playlist, search, **preview tracks with a built-in player**, and copy a selection into a named folder anywhere on your computer.
- **One-click launch** — double-click `run.bat`; no command line needed.
- **Updates itself** — **Check for updates** pulls the newest release from GitHub and installs it, leaving your music and settings alone.

---

## Installation

You only need **Python**. ffmpeg and all Python packages are installed
automatically; the web interface ships pre-built, so **Node.js is not required**
to run it.

### 1. Download the app
1. Go to the [**Releases** page](https://github.com/rayden96/spotify-playlist-downloader/releases).
2. Under the newest release, download the **`.zip`** (under *Assets* — either
   the attached zip or *Source code (zip)*).
3. **Unzip it to a real folder** you'll keep, e.g. `C:\PlaylistDownloader`.
   Windows lets you peek inside a zip without extracting it — running the app
   from in there won't work, so extract it first.

> Keep this folder. Your music, sets and settings live inside it, and the
> built-in updater replaces the program files in place.

### 2. Install Python
Install **Python 3.10 or newer** from [python.org](https://python.org).
On Windows, tick **“Add Python to PATH”** during setup.

### 3. Create your own Spotify app (one time — skip if you only use Apple Music)
This app reads playlists through the Spotify API, which requires your **own**
free Spotify app credentials.
1. Go to the [Spotify Developer Dashboard](https://developer.spotify.com/dashboard) and click **Create app** (any name/description).
2. Under “Which API/SDKs are you planning to use?”, tick **Web API**.
3. In **Settings → Redirect URIs**, add exactly:
   ```
   http://127.0.0.1:8000/callback
   ```
4. Copy your **Client ID** and **Client Secret**.

### 4. Launch
Double-click **`run.bat`**. The first run installs everything (a few minutes)
and opens your browser at **http://127.0.0.1:8000**. Later runs start almost
instantly. Close the window to stop the app.

### 5. Connect Spotify
On first launch the **Spotify** panel asks for your Client ID and Client Secret
(from step 3) — paste them in and click **Save**. Then click **Connect Spotify**
and approve access. That's it.

> The account you log in with must be allowed on your app. The account that
> created the app is allowed automatically; to let anyone else in, add their
> Spotify email under **Dashboard → your app → User Management**.

---

## How to use the app

The three tabs live in the header:

### Playlists

A switch at the top of this tab picks your source: **Spotify** or **Apple Music**.
Whichever you choose is remembered for next time.

**Spotify** (needs the one-time app setup above)
1. Click a playlist's **Download** button.
2. Watch the progress bar. When downloads finish, the app analyzes **BPM and key**.
3. You get a results table; each playlist is saved to `downloads/<playlist name>/`.

**Apple Music** (no login, no Apple Developer account, nothing to set up)
1. Copy a link to an Apple Music playlist or album.
   - Your own playlists must be **shared** first: open the playlist in Apple
     Music → the **“…”** menu → **Share Playlist** → copy the link. A playlist
     that isn't shared is private, and the app will tell you so.
   - Apple's own curated playlists and any album page work as-is.
2. Paste it and click **Load playlist** — you get the artwork, the track count
   and the first few tracks so you can check it's the right one.
3. Click **Download** and it behaves exactly like a Spotify playlist from there:
   same progress view, same BPM/key analysis, saved to
   `downloads/<playlist name>/`.

> **Why no Apple login?** Apple's official API (MusicKit) requires a paid Apple
> Developer membership (~$99/year) plus a browser-issued user token. A public
> Apple Music page already lists the whole tracklist, so the app just reads that
> — free, and nothing to register. Only track names are read; the audio comes
> from the same free sources as everything else.

**Download options** (same panel on the Playlists and Search tabs):
- **Parallel downloads** — how many tracks run at once (default 4). Higher is
  faster, but very high can make YouTube throttle you.
- **BPM & key analysis** — turn off to skip the slow librosa pass and just get
  the audio. You can still set a BPM by hand in the Build tab later.

### Search
1. Pick **YouTube** or **SoundCloud**, type a track name, and hit **Search**.
   Pasting a link works too — a playlist/album link expands into its tracks.
2. Tick the results you want (duration and uploader are shown, so you can avoid
   30-second SoundCloud previews), or hit **Download** on a single row.
3. Choose the folder name they save into (`downloads/<name>/`, default
   `Singles`) and click **Download selected**. Same progress view, same BPM/key
   analysis, and they show up in the Build tab like everything else.

### Build
1. Open the **Build** tab to see every downloaded track in one place.
2. **Search**, **filter** by playlist / Camelot key / BPM range, and **sort** by any column.
3. Hit **▶** on a row to **preview** it in the bottom player (with a scrubber).
4. Tick the tracks you want, set the **destination folder** on your computer, name the set, and click **Build set** — the selected tracks are copied into `your-folder/<set name>/`. Set folders live wherever you choose and stay separate from the downloads library.

---

## How it works (backend)

```
engine.py     Core logic. Fetches track lists from the Spotify API, searches
              YouTube/SoundCloud, downloads with yt-dlp (a thread pool for
              parallel tracks, plus a cookie/player-client fallback ladder per
              track), and converts to WAV with ffmpeg.

applemusic.py Reads public Apple Music playlist/album pages (the tracklist is
              server-rendered into the page as JSON) into track names — no API
              key, no Apple Developer account, no subscription.

updater.py    Self-update: reads the newest GitHub release, downloads its zip
              and unpacks it over the install. User data, secrets and the venv
              are on a protected list and are never overwritten; replaced files
              are backed up to .update-backup/.

analysis.py   BPM via librosa beat tracking; musical key via Krumhansl-Schmuckler
              chroma correlation, mapped to the Camelot wheel.

appconfig.py  Local settings (.settings.json): YouTube cookies (browser or
              cookies.txt), parallel-download count, analysis on/off, default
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

### YouTube login, 403 errors and age-restricted tracks

YouTube blocks some downloads unless the request looks like a signed-in, normal
player. The **YouTube login** panel handles all of it:

- **cookies.txt (recommended)** — install a “Get cookies.txt” extension in a
  browser where you're signed in to YouTube, export the file, and pick it with
  **Choose file…**. This keeps working with the browser open.
- **Browser cookies** — pick a browser and yt-dlp reads its cookie database
  directly. Chrome must be **fully closed**, and recent Chrome versions encrypt
  cookies so this can fail anyway (`Could not copy Chrome cookie database`) —
  Firefox is the most reliable here, but the cookies.txt route beats both.
- **Test** — checks that the configured login actually reaches YouTube.
- **Update yt-dlp** — a stale yt-dlp is the most common cause of
  `HTTP Error 403: Forbidden`. Update it, then restart the app.

A failing cookie source never blocks a download on its own: each track is
retried signed-out, then on a series of alternate YouTube player clients
(`android_vr`, `tv`, `web_safari`, `ios`, `mweb`), which clears most 403s. Only
tracks that genuinely need an account fail, and the results table says so.

---

## Updating

The app updates itself from GitHub Releases — no Git, no reinstalling.

1. Open the **Playlists** tab and scroll to **App version**.
2. Click **Check for updates**. If a newer release exists you'll see its version
   and release notes.
3. Click **Download & install**. The release zip is downloaded and unpacked over
   your installation.
4. **Close the `run.bat` window and start it again.** The running app keeps using
   the old code until it restarts.

**What an update never touches** — only program files are replaced:

| Kept | What it is |
|---|---|
| `downloads/` | your WAVs and their BPM/key sidecars |
| `sets/` (and any set folder you chose) | your built sets |
| `.settings.json` | cookies, parallel count, analysis toggle, chosen service |
| `.env`, `.spotify_app.json`, `.spotify_cache` | your Spotify app + login |
| `.venv/` | the Python environment |
| any `.wav` or `cookies*.txt` | your audio and YouTube login |

Nothing is deleted — files are only overwritten or added — and the previous copy
of every replaced file is saved in `.update-backup/<date-time>/`, so you can put
an older file back by hand if an update ever misbehaves.

If `requirements.txt` changed in the update, the next `run.bat` reinstalls
dependencies automatically (it tracks that file's hash) — that run takes a few
minutes longer.

### Updating by hand

You can always skip the button: download the newest zip from
[Releases](https://github.com/rayden96/spotify-playlist-downloader/releases),
unzip it, and copy its contents over your folder, replacing files when asked.
Your `downloads/`, `sets/`, `.settings.json` and `.env` aren't in the zip, so
they survive.

---

## Publishing a release (maintainer)

The updater compares the release **tag** against the `VERSION` file, so bump both
together:

1. Rebuild the UI if anything under `web/src` changed: `cd web && npm run build`
   (the built `web/dist` is committed so users need no Node.js).
2. Put the new number in **`VERSION`** (e.g. `1.1.0`).
3. Commit, then tag and push:
   ```
   git tag v1.1.0
   git push origin main --tags
   ```
4. On GitHub: **Releases → Draft a new release →** pick the tag, write notes,
   publish. *Source code (zip)* is attached automatically — that's enough for the
   updater; attach your own zip only if you want a tidier download.

Existing installs see it the next time they click **Check for updates**.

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
- **Apple Music: “couldn't open that playlist”.** The playlist is private. In Apple Music open it → **“…”** → **Share Playlist**, then use that link. Artist pages and radio stations aren't playlists and won't work.
- **A track failed with “Sign in to confirm your age.”** — Add a cookies.txt export under **YouTube login**, then download again.
- **`HTTP Error 403: Forbidden`.** — Click **Update yt-dlp** in the YouTube login panel and restart the app; if it persists for specific tracks, add a cookies.txt export.
- **`Could not copy Chrome cookie database`.** — Chrome is open (or encrypts its cookies). Close Chrome fully, switch to Firefox, or use cookies.txt. Downloads continue signed-out either way.
- **Analysis seems slow on the first track.** — librosa has a one-time warm-up (~30s); after that it's a few seconds per track. Turn analysis off in **Download options** if you only want audio.
- **No UI appears (just text/JSON).** — `web/dist` is missing. Install Node.js and run again (it builds automatically), or rebuild with `cd web && npm run build`.
- **An update broke something.** Every replaced file is backed up in `.update-backup/<date-time>/` — copy the old one back, or re-download the previous release from GitHub.
- **“No releases have been published…”** — nothing has been tagged on GitHub yet; there's simply nothing newer to install.
- **Re-run setup from scratch.** — Delete the `.venv` folder and run `run.bat` again.

---

## Why no standalone `.exe`?

The audio-analysis libraries (librosa / numba / scipy) make a packaged
executable very large (300 MB+) and fragile to build. The `run.bat` + local
virtual-environment approach is smaller, more reliable, and trivial to update —
while still being a one-double-click experience.

Done by Rayden :))
