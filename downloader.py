"""Command-line entry point for the Spotify -> WAV downloader.

All real work lives in engine.py; this file only handles the interactive
prompts and Spotify login, then hands off to the engine. The web app
(server/) calls the same engine functions directly.
"""

import os

import spotipy
from spotipy.oauth2 import SpotifyOAuth
from dotenv import load_dotenv

import engine

load_dotenv()

SPOTIFY_REDIRECT_URI = os.getenv("SPOTIPY_REDIRECT_URI", "http://127.0.0.1:8888/callback")


def get_spotify_credentials():
    client_id = os.getenv("CLIENT_ID") or os.getenv("SPOTIPY_CLIENT_ID")
    client_secret = os.getenv("CLIENT_SECRET") or os.getenv("SPOTIPY_CLIENT_SECRET")
    if not client_id:
        client_id = input("client id: ")
    if not client_secret:
        client_secret = input("client secret: ")
    return client_id, client_secret


def get_playlist_uri() -> str:
    default = os.getenv("SPOTIFY_PLAYLIST_URI") or os.getenv("PLAYLIST_URI")
    if default:
        prompt = f"\nPlaylist URI [{default}] (press Enter to use, or type 'help'): "
    else:
        prompt = "\nPlaylist URI (type 'help' for instructions): "
    start = input(prompt).strip()
    if not start and default:
        return engine.parse_playlist_id(default)
    if start == "help":
        print("\nGo to the playlist -> ... -> Share -> Hold Ctrl -> Copy URI\n")
        start = input("Paste the URI here: ").strip()
    try:
        return engine.parse_playlist_id(start)
    except ValueError as exc:
        print(exc)
        raise SystemExit(1)


def cli_event_printer(event: dict) -> None:
    """Render engine progress events as simple console output."""
    etype = event.get("type")
    if etype == "track_start":
        note = f" ({event['note']})" if event.get("note") else ""
        print(f"[{event['index'] + 1}/{event['total']}] {event['label']}{note}")
    elif etype == "track_done":
        if event["status"] == "ok":
            print(f"    done -> {os.path.basename(event['filepath'])}")
        else:
            print(f"    {event['status']}: {event['reason']}")


def main():
    client_id, client_secret = get_spotify_credentials()
    playlist_id = get_playlist_uri()
    print("\nA browser window will open for Spotify login.")
    print("Add this Redirect URI in your Spotify app settings if you haven't already:")
    print(f"  {SPOTIFY_REDIRECT_URI}\n")
    auth_manager = SpotifyOAuth(
        client_id=client_id,
        client_secret=client_secret,
        redirect_uri=SPOTIFY_REDIRECT_URI,
        scope=engine.SPOTIFY_SCOPE,
        open_browser=True,
    )
    spotify = spotipy.Spotify(auth_manager=auth_manager)
    playlist_name = engine.get_playlist_name(spotify, playlist_id)
    output_dir = engine.sanitize_filename(playlist_name)
    results = engine.download_spotify_playlist(
        spotify, playlist_id, output_dir, on_event=cli_event_printer
    )

    stats = engine.summarize(results)
    print(
        f"\nWAV playlist created in '{output_dir}/'. "
        f"{stats['downloaded']}/{stats['total']} downloaded, "
        f"{stats['failed']} failed, {stats['skipped']} skipped."
    )
    for failure in stats["failures"]:
        print(f"  - {failure['label']}: {failure['reason']}")
    print("Operation Complete!")


if __name__ == "__main__":
    main()
