"""App-wide settings stored locally (gitignored .settings.json).

- cookies_browser: the browser yt-dlp borrows cookies from, used to download
  age-restricted YouTube videos. Falls back to the YOUTUBE_COOKIES_BROWSER env var.
- sets_dir: default folder where the Build tab saves curated set folders (kept
  separate from the downloads library).
"""

import json
import os

_ROOT = os.path.dirname(os.path.abspath(__file__))
_SETTINGS_PATH = os.path.join(_ROOT, ".settings.json")
_DEFAULT_SETS_DIR = os.path.join(_ROOT, "sets")


def _load() -> dict:
    try:
        with open(_SETTINGS_PATH, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(data: dict) -> None:
    with open(_SETTINGS_PATH, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)


def get_stored_cookies_browser() -> str | None:
    """The browser chosen in the UI, or None."""
    value = _load().get("cookies_browser")
    return value.strip().lower() if isinstance(value, str) and value.strip() else None


def get_cookies_browser() -> str | None:
    """Browser to read cookies from: the UI setting, else YOUTUBE_COOKIES_BROWSER."""
    stored = get_stored_cookies_browser()
    if stored:
        return stored
    env = os.getenv("YOUTUBE_COOKIES_BROWSER")
    return env.strip().lower() if env and env.strip() else None


def set_cookies_browser(browser: str | None) -> None:
    data = _load()
    if browser and browser.strip():
        data["cookies_browser"] = browser.strip().lower()
    else:
        data.pop("cookies_browser", None)
    _save(data)


def get_sets_dir() -> str:
    """Default destination for Build-tab set folders (absolute path)."""
    value = _load().get("sets_dir")
    return value if isinstance(value, str) and value.strip() else _DEFAULT_SETS_DIR


def set_sets_dir(path: str) -> None:
    data = _load()
    if path and path.strip():
        data["sets_dir"] = path.strip()
    _save(data)
