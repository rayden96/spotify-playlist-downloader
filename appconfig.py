"""App-wide settings stored locally (gitignored .settings.json).

- cookies_browser: the browser yt-dlp borrows cookies from, used to download
  age-restricted YouTube videos. Falls back to the YOUTUBE_COOKIES_BROWSER env var.
- cookies_file: a Netscape cookies.txt exported from the browser. Preferred over
  cookies_browser because it keeps working while the browser is open (Chrome
  locks its cookie database) and survives Chrome's app-bound encryption.
- concurrency: how many tracks download at the same time.
- analyze: whether to run BPM/key detection after downloading.
- music_service: which playlist source the first tab is switched to
  ("spotify" or "applemusic").
- sets_dir: default folder where the Build tab saves curated set folders (kept
  separate from the downloads library).
"""

import json
import os

_ROOT = os.path.dirname(os.path.abspath(__file__))
_SETTINGS_PATH = os.path.join(_ROOT, ".settings.json")
_DEFAULT_SETS_DIR = os.path.join(_ROOT, "sets")

DEFAULT_CONCURRENCY = 4
MAX_CONCURRENCY = 8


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


def get_cookies_file() -> str | None:
    """Path to a cookies.txt export, from the UI setting or YOUTUBE_COOKIES_FILE."""
    value = _load().get("cookies_file")
    if isinstance(value, str) and value.strip():
        return value.strip()
    env = os.getenv("YOUTUBE_COOKIES_FILE")
    return env.strip() if env and env.strip() else None


def set_cookies_file(path: str | None) -> None:
    data = _load()
    if path and path.strip():
        data["cookies_file"] = path.strip()
    else:
        data.pop("cookies_file", None)
    _save(data)


def get_concurrency() -> int:
    """How many tracks to download in parallel (1..MAX_CONCURRENCY)."""
    value = _load().get("concurrency")
    try:
        n = int(value)
    except (TypeError, ValueError):
        n = DEFAULT_CONCURRENCY
    return max(1, min(n, MAX_CONCURRENCY))


def set_concurrency(value: int | None) -> None:
    data = _load()
    if value is None:
        data.pop("concurrency", None)
    else:
        data["concurrency"] = max(1, min(int(value), MAX_CONCURRENCY))
    _save(data)


def get_analyze() -> bool:
    """Whether new jobs run BPM/key analysis (defaults to on)."""
    value = _load().get("analyze")
    return True if value is None else bool(value)


def set_analyze(value: bool | None) -> None:
    data = _load()
    if value is None:
        data.pop("analyze", None)
    else:
        data["analyze"] = bool(value)
    _save(data)


def get_music_service() -> str:
    """Which playlist source the first tab shows: "spotify" or "applemusic"."""
    value = _load().get("music_service")
    return value if value in ("spotify", "applemusic") else "spotify"


def set_music_service(service: str | None) -> None:
    data = _load()
    if service in ("spotify", "applemusic"):
        data["music_service"] = service
    else:
        data.pop("music_service", None)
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
