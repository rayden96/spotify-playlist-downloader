"""Server-side Spotify OAuth (Authorization Code flow).

The token is cached to a file on disk, so "logged in" is a single global state
(fine for a personal localhost tool). The browser is sent to Spotify by
``/login`` and returns to ``/callback``; from then on a spotipy client is built
straight from the cached token and refreshed automatically.
"""

import json
import os

import spotipy
from spotipy.oauth2 import SpotifyOAuth, CacheFileHandler

import engine

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_CACHE_PATH = os.path.join(_ROOT, ".spotify_cache")
# Credentials entered through the UI are stored here (gitignored).
_APP_PATH = os.path.join(_ROOT, ".spotify_app.json")


def _load_stored_app() -> dict:
    try:
        with open(_APP_PATH, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_app(client_id: str, client_secret: str) -> None:
    with open(_APP_PATH, "w", encoding="utf-8") as fh:
        json.dump({"client_id": client_id, "client_secret": client_secret}, fh)


def clear_app() -> None:
    try:
        os.remove(_APP_PATH)
    except FileNotFoundError:
        pass


def credentials_source() -> str | None:
    """Where the active credentials come from: 'stored' (UI), 'env', or None."""
    app = _load_stored_app()
    if app.get("client_id") and app.get("client_secret"):
        return "stored"
    cid = os.getenv("CLIENT_ID") or os.getenv("SPOTIPY_CLIENT_ID")
    secret = os.getenv("CLIENT_SECRET") or os.getenv("SPOTIPY_CLIENT_SECRET")
    return "env" if (cid and secret) else None


def get_redirect_uri() -> str:
    return os.getenv("WEB_REDIRECT_URI", "http://127.0.0.1:8000/callback")


def get_credentials():
    # UI-entered credentials take precedence over .env so each user can point
    # the app at their own Spotify app.
    app = _load_stored_app()
    if app.get("client_id") and app.get("client_secret"):
        return app["client_id"], app["client_secret"]
    cid = os.getenv("CLIENT_ID") or os.getenv("SPOTIPY_CLIENT_ID")
    secret = os.getenv("CLIENT_SECRET") or os.getenv("SPOTIPY_CLIENT_SECRET")
    return cid, secret


def has_credentials() -> bool:
    cid, secret = get_credentials()
    return bool(cid and secret)


def make_auth() -> SpotifyOAuth | None:
    cid, secret = get_credentials()
    if not (cid and secret):
        return None
    return SpotifyOAuth(
        client_id=cid,
        client_secret=secret,
        redirect_uri=get_redirect_uri(),
        scope=engine.SPOTIFY_SCOPE,
        cache_handler=CacheFileHandler(cache_path=_CACHE_PATH),
        open_browser=False,
    )


def authorize_url() -> str | None:
    auth = make_auth()
    return auth.get_authorize_url() if auth else None


def handle_callback(code: str) -> None:
    auth = make_auth()
    if not auth:
        raise RuntimeError("Spotify credentials are not configured.")
    # Exchanges the code for a token and writes it to the cache.
    auth.get_access_token(code, as_dict=False, check_cache=False)


def get_client() -> spotipy.Spotify | None:
    """Authenticated client if a cached token exists, else None."""
    auth = make_auth()
    if not auth:
        return None
    if not auth.cache_handler.get_cached_token():
        return None
    return spotipy.Spotify(auth_manager=auth)


def is_authenticated() -> bool:
    auth = make_auth()
    return bool(auth and auth.cache_handler.get_cached_token())


def logout() -> None:
    try:
        os.remove(_CACHE_PATH)
    except FileNotFoundError:
        pass
