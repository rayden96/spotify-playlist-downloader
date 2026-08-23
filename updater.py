"""Self-update from GitHub Releases.

The app is distributed as a zip (no Git, no installer), so updating means:
fetch the newest release from the GitHub API, download its zip, and unpack it
over the installation. Everything the user made - downloaded music, built sets,
credentials, settings, the virtualenv - is on a protected list and is never
touched, so an update can only replace program files.

Nothing is ever deleted: files are overwritten or added. That keeps a failed or
half-finished update from leaving a broken install, and previous copies of any
overwritten file are kept in .update-backup/<timestamp>/ for rollback.
"""

import io
import json
import os
import re
import shutil
import time
import urllib.error
import urllib.request
import zipfile

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
VERSION_FILE = os.path.join(PROJECT_ROOT, "VERSION")

# Overridable so a fork can point the updater at its own repo.
REPO = os.getenv("UPDATE_REPO", "rayden96/spotify-playlist-downloader")
API_LATEST = "https://api.github.com/repos/{repo}/releases/latest"
_UA = "playlist-downloader-updater"

# Never overwritten by an update: user data, secrets, local state, the venv.
_PROTECTED_DIRS = {
    "downloads", "sets", ".venv", ".git", "__pycache__", "node_modules",
    ".update-backup", ".claude",
}
_PROTECTED_FILES = {
    ".env", ".settings.json", ".spotify_app.json", ".spotify_cache", ".cache",
    ".installed",
}
_PROTECTED_PATTERNS = (
    re.compile(r"\.wav$", re.I),
    re.compile(r"cookies.*\.txt$", re.I),
    re.compile(r"\.pyc$", re.I),
)


class UpdateError(Exception):
    """A problem worth showing the user verbatim."""


def current_version() -> str:
    try:
        with open(VERSION_FILE, encoding="utf-8") as fh:
            value = fh.read().strip()
        return value or "0.0.0"
    except OSError:
        return "0.0.0"


def parse_version(tag: str) -> tuple:
    """v1.2.3 -> (1, 2, 3). Non-numeric junk sorts lowest."""
    numbers = re.findall(r"\d+", tag or "")
    return tuple(int(n) for n in numbers[:4]) or (0,)


def is_newer(candidate: str, baseline: str) -> bool:
    return parse_version(candidate) > parse_version(baseline)


def _api_get(url: str, timeout: int = 15) -> dict:
    req = urllib.request.Request(url, headers={
        "User-Agent": _UA,
        "Accept": "application/vnd.github+json",
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise UpdateError(
                "No releases have been published on " + REPO + " yet, so "
                "there is nothing to update to."
            ) from exc
        if exc.code == 403:
            raise UpdateError(
                "GitHub is rate-limiting update checks from this network. "
                "Try again in a few minutes."
            ) from exc
        raise UpdateError("GitHub returned HTTP %d." % exc.code) from exc
    except Exception as exc:  # noqa: BLE001 - offline/DNS/timeout
        raise UpdateError("Could not reach GitHub: %s" % exc) from exc


def _release_zip_url(release: dict) -> tuple:
    """Prefer a zip attached to the release; fall back to the source zip."""
    for asset in release.get("assets") or []:
        name = asset.get("name") or ""
        if name.lower().endswith(".zip") and asset.get("browser_download_url"):
            return asset["browser_download_url"], name
    zipball = release.get("zipball_url")
    if not zipball:
        raise UpdateError("That release has no downloadable zip.")
    return zipball, "%s.zip" % (release.get("tag_name") or "release")


def check_for_update(timeout: int = 15) -> dict:
    """What is the newest release, and is it newer than what is installed?"""
    release = _api_get(API_LATEST.format(repo=REPO), timeout)
    tag = (release.get("tag_name") or "").strip()
    url, asset = _release_zip_url(release)
    installed = current_version()
    return {
        "repo": REPO,
        "current": installed,
        "latest": tag or "unknown",
        "update_available": bool(tag) and is_newer(tag, installed),
        "notes": (release.get("body") or "").strip()[:1200],
        "published_at": release.get("published_at"),
        "release_url": release.get("html_url"),
        "zip_url": url,
        "asset": asset,
    }


def _is_protected(rel_path: str) -> bool:
    parts = [p for p in rel_path.replace("\\", "/").split("/") if p]
    if not parts:
        return True
    for part in parts[:-1]:
        if part.lower() in _PROTECTED_DIRS:
            return True
    leaf = parts[-1]
    if leaf.lower() in _PROTECTED_DIRS or leaf.lower() in _PROTECTED_FILES:
        return True
    return any(pattern.search(leaf) for pattern in _PROTECTED_PATTERNS)


def _safe_members(zf: zipfile.ZipFile) -> list:
    """(member, destination) pairs, with the archive's top-level folder stripped
    and anything unsafe or protected dropped."""
    names = [n for n in zf.namelist() if not n.endswith("/")]
    if not names:
        raise UpdateError("The downloaded update was empty.")

    # GitHub source zips wrap everything in "<owner>-<repo>-<sha>/".
    tops = {n.split("/", 1)[0] for n in names if "/" in n}
    strip = ""
    if len(tops) == 1 and all("/" in n for n in names):
        strip = tops.pop() + "/"

    out = []
    for name in names:
        rel = name[len(strip):] if strip and name.startswith(strip) else name
        rel = rel.replace("\\", "/").lstrip("/")
        if not rel or ".." in rel.split("/"):
            continue  # path traversal
        if os.path.isabs(rel) or (len(rel) > 1 and rel[1] == ":"):
            continue
        if _is_protected(rel):
            continue
        out.append((name, rel))
    if not out:
        raise UpdateError("The downloaded update contained no installable files.")
    return out


def download_zip(url: str, timeout: int = 180) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": _UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except Exception as exc:  # noqa: BLE001
        raise UpdateError("Could not download the update: %s" % exc) from exc


def apply_zip(data: bytes, root: str = None) -> dict:
    """Unpack an update zip over root. Returns a summary of what changed."""
    root = os.path.abspath(root or PROJECT_ROOT)
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise UpdateError("The downloaded update was not a valid zip file.") from exc

    with zf:
        members = _safe_members(zf)
        backup_dir = os.path.join(root, ".update-backup", time.strftime("%Y%m%d-%H%M%S"))
        updated, added, backed_up = [], [], 0

        for name, rel in members:
            dest = os.path.join(root, rel.replace("/", os.sep))
            # Final guard: the destination must stay inside the install.
            if os.path.commonpath([os.path.abspath(dest), root]) != root:
                continue
            os.makedirs(os.path.dirname(dest), exist_ok=True)

            payload = zf.read(name)
            if os.path.exists(dest):
                with open(dest, "rb") as fh:
                    if fh.read() == payload:
                        continue  # unchanged - leave it alone
                backup_path = os.path.join(backup_dir, rel.replace("/", os.sep))
                os.makedirs(os.path.dirname(backup_path), exist_ok=True)
                shutil.copy2(dest, backup_path)
                backed_up += 1
                updated.append(rel)
            else:
                added.append(rel)

            with open(dest, "wb") as fh:
                fh.write(payload)

    return {
        "updated": sorted(updated),
        "added": sorted(added),
        "backup_dir": backup_dir if backed_up else None,
        "version": current_version(),
    }


def perform_update(timeout: int = 180) -> dict:
    """Check, download and install the newest release."""
    info = check_for_update()
    if not info["update_available"]:
        raise UpdateError(
            "You are already on the latest version (%s)." % info["current"]
        )
    before = info["current"]
    result = apply_zip(download_zip(info["zip_url"], timeout))
    result.update({
        "from": before,
        "to": info["latest"],
        "release_url": info["release_url"],
        "restart_required": True,
    })
    return result
