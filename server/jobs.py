"""In-memory background download jobs.

A single-user localhost tool, so jobs live in a process-global dict. Each job
runs the engine in a daemon thread; progress events are appended to
``job.events`` (CPython list.append is atomic under the GIL), and the SSE
endpoint streams that list by index. The worker always appends the terminal
event (job_done / job_error) BEFORE flipping ``job.status`` so a streamer that
observes a terminal status is guaranteed to still find the final event.
"""

import json
import os
import threading
import uuid

import analysis
import engine


class Job:
    def __init__(self, source: str, name: str, output_dir: str,
                 analyze: bool = True, concurrency: int | None = None):
        self.id = uuid.uuid4().hex[:12]
        self.source = source
        self.name = name
        self.output_dir = output_dir
        self.analyze = analyze
        self.concurrency = concurrency
        self.status = "pending"  # pending | running | done | error
        self.events: list = []
        self.results: list | None = None
        self.stats: dict | None = None
        self.error: str | None = None
        self.cancel = threading.Event()

    def emit(self, event: dict) -> None:
        self.events.append(event)

    def snapshot(self) -> dict:
        return {
            "id": self.id,
            "source": self.source,
            "name": self.name,
            "status": self.status,
            "analyze": self.analyze,
            "stats": self.stats,
            "error": self.error,
            "cancelled": self.cancel.is_set(),
            "tracks": public_tracks(self.results) if self.results is not None else None,
        }


_JOBS: dict[str, Job] = {}


def get(job_id: str) -> Job | None:
    return _JOBS.get(job_id)


def create(source: str, name: str, output_dir: str, analyze: bool = True,
           concurrency: int | None = None) -> Job:
    job = Job(source, name, output_dir, analyze, concurrency)
    _JOBS[job.id] = job
    return job


def start(job: Job, runner) -> None:
    """Run ``runner(emit, should_cancel)`` in a daemon thread. ``runner`` calls
    the engine download function with those wired up."""
    threading.Thread(target=_run, args=(job, runner), daemon=True).start()


def _run(job: Job, runner) -> None:
    job.status = "running"
    job.emit({"type": "job_status", "status": "running"})
    try:
        results = runner(job.emit, job.cancel.is_set)
        # Second stage: BPM + key analysis of the downloaded WAVs (still done for
        # whatever was fetched before a cancel, so those tracks are usable).
        # Skipped entirely when the job asked for downloads only.
        if job.analyze:
            downloaded = sum(1 for r in results if r.get("status") == "ok")
            job.emit({"type": "analysis_start", "total": downloaded})
            analysis.analyze_tracks(results, on_event=job.emit,
                                    workers=job.concurrency or 1)
        else:
            job.emit({"type": "analysis_skipped"})
        _write_sidecar(job.output_dir, results)

        job.results = results
        job.stats = engine.summarize(results)
        job.emit({"type": "job_done", "stats": job.stats,
                  "cancelled": job.cancel.is_set(),
                  "tracks": public_tracks(results)})
        job.status = "done"
    except Exception as exc:  # noqa: BLE001 - surface any failure to the UI
        job.error = str(exc)
        job.emit({"type": "job_error", "error": str(exc)})
        job.status = "error"


def _write_sidecar(output_dir: str, results: list) -> None:
    """Persist analysis next to the audio so it survives a restart.

    Merged into any existing sidecar: a job that skipped BPM/key analysis must
    not wipe values an earlier job already worked out for the same folder.
    """
    data = {}
    existing = os.path.join(output_dir, "_analysis.json")
    if os.path.isfile(existing):
        try:
            with open(existing, encoding="utf-8") as fh:
                loaded = json.load(fh)
            if isinstance(loaded, dict):
                data = loaded
        except (OSError, ValueError):
            data = {}

    for r in results:
        fp = r.get("filepath")
        if r.get("status") != "ok" or not fp:
            continue
        name = os.path.basename(fp)
        entry = data.get(name) or {}
        entry["label"] = r.get("label") or entry.get("label")
        for field in ("bpm", "key", "camelot"):
            value = r.get(field)
            if value is not None or field not in entry:
                entry[field] = value
        data[name] = entry
    try:
        os.makedirs(output_dir, exist_ok=True)
        with open(os.path.join(output_dir, "_analysis.json"), "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)
    except OSError:
        pass


def public_tracks(results: list) -> list:
    """Frontend-facing view of per-track results (no absolute paths)."""
    out = []
    for r in results:
        fp = r.get("filepath")
        out.append({
            "label": r.get("label"),
            "status": r.get("status"),
            "reason": r.get("reason", ""),
            "source": r.get("source"),
            "filename": os.path.basename(fp) if fp else None,
            "bpm": r.get("bpm"),
            "key": r.get("key"),
            "camelot": r.get("camelot"),
        })
    return out
