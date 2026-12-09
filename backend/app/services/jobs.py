"""Local job system: persistent JSON job records + two worker lanes.

* ``heavy`` lane: one worker, so at most one inference job runs at a time (protects RAM/VRAM).
* ``io`` lane: one worker for model downloads, which must not be blocked behind a long generation.

Cancellation is cooperative: handlers call ``ctx.check_cancel()`` at safe boundaries (between
text segments, between download chunks). The model is never killed mid-step.
"""

from __future__ import annotations

import queue
import threading
import time
import traceback
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..core import jsonio
from ..core.errors import AppError, Cancelled, Conflict, NotFound
from ..core.safe import new_id, utcnow_iso
from ..schemas import JobKind, JobRecord, JobStatus

TERMINAL: set[str] = {"completed", "failed", "cancelled", "interrupted"}
MAX_LOG_LINES = 300
KEEP_FINISHED = 200


class JobContext:
    def __init__(self, manager: JobManager, job_id: str) -> None:
        self._m = manager
        self.job_id = job_id
        self._gen_seconds = 0.0

    # -- state updates ---------------------------------------------------------------------
    def stage(self, status: JobStatus, label: str, progress: float | None = None) -> None:
        self._m._update(self.job_id, status=status, stage_label=label, progress=progress,
                        determinate=progress is not None, force_persist=True)

    def progress(self, value: float | None, label: str | None = None) -> None:
        fields: dict[str, Any] = {"progress": None if value is None else max(0.0, min(1.0, value)),
                                  "determinate": value is not None}
        if label is not None:
            fields["stage_label"] = label
        self._m._update(self.job_id, **fields)

    def log(self, message: str) -> None:
        self._m._append_log(self.job_id, message)

    def set_result(self, **kwargs: Any) -> None:
        self._m._update_result(self.job_id, kwargs)

    def set_runtime(self, info: dict[str, Any]) -> None:
        self._m._update(self.job_id, runtime=info, force_persist=True)

    def set_metrics(self, *, audio_duration_s: float, generation_s: float) -> None:
        rtf = generation_s / audio_duration_s if audio_duration_s > 0 else None
        self._m._update(self.job_id, audio_duration_s=round(audio_duration_s, 3),
                        realtime_factor=None if rtf is None else round(rtf, 3), force_persist=True)

    # -- cancellation ------------------------------------------------------------------------
    def cancel_requested(self) -> bool:
        return self._m._cancel_flag(self.job_id).is_set()

    def check_cancel(self) -> None:
        if self.cancel_requested():
            raise Cancelled()


Handler = Callable[[JobContext, dict[str, Any]], None]


class _Lane:
    def __init__(self, name: str, manager: JobManager) -> None:
        self.name = name
        self.q: queue.Queue[str | None] = queue.Queue()
        self.thread = threading.Thread(target=manager._worker, args=(self,), daemon=True, name=f"vcs-{name}-worker")
        self.thread.start()


class JobManager:
    def __init__(self, jobs_dir: Path) -> None:
        self.dir = jobs_dir
        self.dir.mkdir(parents=True, exist_ok=True)
        self._jobs: dict[str, JobRecord] = {}
        self._flags: dict[str, threading.Event] = {}
        self._handlers: dict[str, tuple[Handler, str]] = {}
        self._lock = threading.RLock()
        self._cond = threading.Condition()
        self._version = 0
        self._last_persist: dict[str, float] = {}
        self._lanes: dict[str, _Lane] = {}
        self._recovered: list[str] = []
        self._load_existing()
        for lane in ("heavy", "io"):
            self._lanes[lane] = _Lane(lane, self)

    # -- registration -----------------------------------------------------------------------
    def register(self, kind: JobKind, handler: Handler, lane: str = "heavy") -> None:
        self._handlers[kind] = (handler, lane)

    # -- persistence -----------------------------------------------------------------------
    def _path(self, job_id: str) -> Path:
        return self.dir / f"{job_id}.json"

    def _load_existing(self) -> None:
        for f in sorted(self.dir.glob("*.json")):
            try:
                rec = jsonio.read_model(f, JobRecord)
            except (jsonio.CorruptMetadata, FileNotFoundError):
                continue  # a damaged job record must not stop the app; it is simply not listed
            if rec.status not in TERMINAL:
                rec.status = "interrupted"
                rec.error = "The app was closed while this job was running."
                rec.error_hint = "Use Retry to run it again."
                rec.finished_at = utcnow_iso()
                rec.logs.append("Recovered after restart: job marked as interrupted.")
                jsonio.write_json_atomic(f, rec)
                self._recovered.append(rec.id)
            self._jobs[rec.id] = rec

    def recovered_job_ids(self) -> list[str]:
        return list(self._recovered)

    def _persist(self, rec: JobRecord) -> None:
        try:
            jsonio.write_json_atomic(self._path(rec.id), rec)
        except OSError:
            pass  # job metadata is best-effort; the in-memory state still drives the UI

    def _notify(self) -> None:
        with self._cond:
            self._version += 1
            self._cond.notify_all()

    @property
    def version(self) -> int:
        return self._version

    def wait_for_change(self, since: int, timeout: float = 15.0) -> int:
        with self._cond:
            if self._version == since:
                self._cond.wait(timeout)
            return self._version

    # -- mutation helpers ------------------------------------------------------------------
    def _cancel_flag(self, job_id: str) -> threading.Event:
        with self._lock:
            return self._flags.setdefault(job_id, threading.Event())

    def _update(self, job_id: str, force_persist: bool = False, **fields: Any) -> None:
        with self._lock:
            rec = self._jobs.get(job_id)
            if rec is None:
                return
            for k, v in fields.items():
                setattr(rec, k, v)
            if rec.started_at and rec.status not in TERMINAL:
                rec.elapsed_s = round(time.time() - _ts(rec.started_at), 2)
            now = time.monotonic()
            if force_persist or now - self._last_persist.get(job_id, 0) > 1.0:
                self._last_persist[job_id] = now
                self._persist(rec)
        self._notify()

    def _update_result(self, job_id: str, result: dict[str, Any]) -> None:
        with self._lock:
            rec = self._jobs.get(job_id)
            if rec:
                rec.result.update(result)
                self._persist(rec)
        self._notify()

    def _append_log(self, job_id: str, message: str) -> None:
        with self._lock:
            rec = self._jobs.get(job_id)
            if rec is None:
                return
            stamp = datetime.now(timezone.utc).strftime("%H:%M:%S")
            rec.logs.append(f"[{stamp}] {message}")
            if len(rec.logs) > MAX_LOG_LINES:
                del rec.logs[: len(rec.logs) - MAX_LOG_LINES]
        self._notify()

    # -- public API ----------------------------------------------------------------------------
    def submit(self, kind: JobKind, title: str, request: dict[str, Any]) -> JobRecord:
        if kind not in self._handlers:
            raise AppError(f"No handler registered for job kind '{kind}'.")
        _, lane = self._handlers[kind]
        rec = JobRecord(id=new_id("job"), kind=kind, title=title, status="queued", stage_label="Queued",
                        created_at=utcnow_iso(), request=request)
        with self._lock:
            self._jobs[rec.id] = rec
            self._persist(rec)
            self._prune()
        self._lanes[lane].q.put(rec.id)
        self._notify()
        return rec.model_copy(deep=True)

    def get(self, job_id: str) -> JobRecord:
        with self._lock:
            rec = self._jobs.get(job_id)
            if rec is None:
                raise NotFound("Job not found.")
            return rec.model_copy(deep=True)

    def list(self, *, active_only: bool = False, limit: int = 100) -> list[JobRecord]:
        with self._lock:
            recs = sorted(self._jobs.values(), key=lambda r: r.created_at, reverse=True)
            if active_only:
                recs = [r for r in recs if r.status not in TERMINAL]
            return [r.model_copy(deep=True) for r in recs[:limit]]

    def has_active(self, kind: JobKind | None = None) -> bool:
        with self._lock:
            return any(r.status not in TERMINAL and (kind is None or r.kind == kind) for r in self._jobs.values())

    def cancel(self, job_id: str) -> JobRecord:
        with self._lock:
            rec = self._jobs.get(job_id)
            if rec is None:
                raise NotFound("Job not found.")
            if rec.status in TERMINAL:
                raise Conflict("This job has already finished.")
            self._cancel_flag(job_id).set()
            rec.cancel_requested = True
            if rec.status == "queued":
                rec.status = "cancelled"
                rec.stage_label = "Cancelled before it started"
                rec.finished_at = utcnow_iso()
            else:
                rec.stage_label = "Cancelling at the next safe point…"
            self._persist(rec)
            out = rec.model_copy(deep=True)
        self._notify()
        return out

    def retry(self, job_id: str) -> JobRecord:
        old = self.get(job_id)
        if old.status not in ("failed", "cancelled", "interrupted"):
            raise Conflict("Only failed, cancelled or interrupted jobs can be retried.")
        return self.submit(old.kind, old.title, old.request)

    def delete_finished(self, job_id: str) -> None:
        with self._lock:
            rec = self._jobs.get(job_id)
            if rec is None:
                raise NotFound("Job not found.")
            if rec.status not in TERMINAL:
                raise Conflict("Cancel the job before removing it.")
            self._jobs.pop(job_id, None)
            self._flags.pop(job_id, None)
        self._path(job_id).unlink(missing_ok=True)
        self._notify()

    def _prune(self) -> None:
        finished = sorted((r for r in self._jobs.values() if r.status in TERMINAL), key=lambda r: r.created_at)
        for rec in finished[: max(0, len(finished) - KEEP_FINISHED)]:
            self._jobs.pop(rec.id, None)
            self._flags.pop(rec.id, None)
            self._path(rec.id).unlink(missing_ok=True)

    # -- worker -------------------------------------------------------------------------------
    def _worker(self, lane: _Lane) -> None:
        while True:
            job_id = lane.q.get()
            if job_id is None:
                return
            with self._lock:
                rec = self._jobs.get(job_id)
                if rec is None or rec.status != "queued":
                    continue
                rec.status = "preparing"
                rec.stage_label = "Preparing"
                rec.started_at = utcnow_iso()
                self._persist(rec)
                kind, request = rec.kind, dict(rec.request)
            self._notify()
            handler, _ = self._handlers[kind]
            ctx = JobContext(self, job_id)
            started = time.monotonic()
            try:
                handler(ctx, request)
                self._finish(job_id, "completed", "Completed", started)
            except Cancelled:
                self._finish(job_id, "cancelled", "Cancelled", started)
            except AppError as exc:
                ctx.log(f"Error: {exc.message}")
                self._finish(job_id, "failed", "Failed", started, error=exc.message, hint=exc.hint)
            except Exception as exc:  # noqa: BLE001 - last line of defence; the error is surfaced, never swallowed
                ctx.log("Unexpected error:\n" + traceback.format_exc(limit=6))
                self._finish(job_id, "failed", "Failed", started, error=f"{type(exc).__name__}: {exc}",
                             hint="See the job log for details.")

    def _finish(self, job_id: str, status: JobStatus, label: str, started: float,
                error: str | None = None, hint: str | None = None) -> None:
        with self._lock:
            rec = self._jobs.get(job_id)
            if rec is None:
                return
            rec.status = status
            rec.stage_label = label
            rec.finished_at = utcnow_iso()
            rec.elapsed_s = round(time.monotonic() - started, 2)
            rec.error, rec.error_hint = error, hint
            if status == "completed":
                rec.progress, rec.determinate = 1.0, True
            self._persist(rec)
        self._notify()

    def shutdown(self) -> None:
        for lane in self._lanes.values():
            lane.q.put(None)


def _ts(iso: str) -> float:
    return datetime.fromisoformat(iso).timestamp()
