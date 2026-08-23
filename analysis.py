"""BPM and musical-key detection for downloaded WAVs.

librosa is imported lazily so importing this module (and the CLI) stays cheap
and the app still starts if the analysis extras are missing. Key detection uses
the Krumhansl-Schmuckler profiles correlated against the average chroma vector,
then maps to the Camelot wheel that DJ software uses for harmonic mixing.
"""

import threading
from concurrent.futures import ThreadPoolExecutor

import numpy as np

# Krumhansl-Schmuckler key profiles (index 0 == tonic).
_KS_MAJOR = np.array(
    [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]
)
_KS_MINOR = np.array(
    [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]
)
_PITCHES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

# Camelot wheel: major keys are the "B" ring, minor keys the "A" ring.
_CAMELOT_MAJOR = {
    "C": "8B", "C#": "3B", "D": "10B", "D#": "5B", "E": "12B", "F": "7B",
    "F#": "2B", "G": "9B", "G#": "4B", "A": "11B", "A#": "6B", "B": "1B",
}
_CAMELOT_MINOR = {
    "C": "5A", "C#": "12A", "D": "7A", "D#": "2A", "E": "9A", "F": "4A",
    "F#": "11A", "G": "6A", "G#": "1A", "A": "8A", "A#": "3A", "B": "10A",
}


def _correlate(x, profile):
    a = x - x.mean()
    b = profile - profile.mean()
    denom = np.linalg.norm(a) * np.linalg.norm(b)
    return float(np.dot(a, b) / denom) if denom else 0.0


def _key_from_chroma(chroma_mean):
    best_corr, best_key, best_mode = -2.0, "C", "major"
    for i in range(12):
        cmaj = _correlate(chroma_mean, np.roll(_KS_MAJOR, i))
        cmin = _correlate(chroma_mean, np.roll(_KS_MINOR, i))
        if cmaj > best_corr:
            best_corr, best_key, best_mode = cmaj, _PITCHES[i], "major"
        if cmin > best_corr:
            best_corr, best_key, best_mode = cmin, _PITCHES[i], "minor"
    return best_key, best_mode


def _to_camelot(key, mode):
    table = _CAMELOT_MAJOR if mode == "major" else _CAMELOT_MINOR
    return table.get(key, "")


def analyze_file(path, sr=22050):
    """Return {'bpm', 'key', 'camelot'} for one audio file."""
    import librosa

    y, sr = librosa.load(path, sr=sr, mono=True)
    tempo, _ = librosa.beat.beat_track(y=y, sr=sr)
    bpm = round(float(np.atleast_1d(tempo)[0]))

    chroma = librosa.feature.chroma_cqt(y=y, sr=sr)
    key, mode = _key_from_chroma(chroma.mean(axis=1))
    return {
        "bpm": bpm,
        "key": f"{key} {'maj' if mode == 'major' else 'min'}",
        "camelot": _to_camelot(key, mode),
    }


def _emit(on_event, event):
    if on_event is None:
        return
    try:
        on_event(event)
    except Exception:
        pass


def analyze_tracks(results, on_event=None, workers=1):
    """Analyze every successfully-downloaded track in place, attaching
    'bpm'/'key'/'camelot' to each result dict. Failures degrade to None.

    librosa spends most of its time inside NumPy/FFT code that releases the GIL,
    so a small thread pool does speed this up on multi-core machines.
    """
    targets = [r for r in results if r.get("status") == "ok" and r.get("filepath")]
    total = len(targets)
    if total == 0:
        return results

    try:
        import librosa  # noqa: F401 - probe availability before the loop
    except Exception as exc:  # analysis extras not installed
        _emit(on_event, {"type": "analysis_unavailable", "error": str(exc)})
        for r in targets:
            r.update({"bpm": None, "key": None, "camelot": None})
        return results

    lock = threading.Lock()
    state = {"done": 0}

    def run(r):
        with lock:
            _emit(on_event, {"type": "analysis_progress", "index": r["index"],
                             "done": state["done"], "total": total,
                             "label": r.get("label")})
        try:
            info = analyze_file(r["filepath"])
            r.update(info)
            event = {"type": "analysis_done", "index": r["index"], **info}
        except Exception as exc:  # noqa: BLE001
            r.update({"bpm": None, "key": None, "camelot": None})
            event = {"type": "analysis_done", "index": r["index"], "bpm": None,
                     "key": None, "camelot": None, "error": str(exc)}
        with lock:
            state["done"] += 1
            _emit(on_event, event)

    workers = max(1, min(int(workers or 1), 4, total))
    if workers == 1:
        for r in targets:
            run(r)
    else:
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="an") as pool:
            list(pool.map(run, targets))
    return results
