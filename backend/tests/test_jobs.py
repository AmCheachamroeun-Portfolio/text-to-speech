"""Job system: lifecycle, cooperative cancel, retry, crash recovery."""

from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest

from app.core import jsonio
from app.core.errors import AppError, Conflict, NotFound, ValidationFailed
from app.schemas import JobRecord
from app.services.jobs import JobContext, JobManager


def wait_for(jm: JobManager, job_id: str, statuses: tuple[str, ...], timeout: float = 5.0) -> JobRecord:
    end = time.time() + timeout
    while time.time() < end:
        rec = jm.get(job_id)
        if rec.status in statuses:
            return rec
        time.sleep(0.01)
    raise AssertionError(f"timeout waiting for {statuses}; status={jm.get(job_id).status}")


@pytest.fixture()
def jm(tmp_path: Path):
    manager = JobManager(tmp_path / "jobs")
    yield manager
    manager.shutdown()


def test_successful_job(jm: JobManager):
    def handler(ctx: JobContext, req: dict) -> None:
        ctx.stage("generating", "Working", 0.1)
        ctx.progress(0.5, "Half")
        ctx.set_result(value=req["x"] * 2)

    jm.register("tts", handler)
    rec = jm.submit("tts", "t", {"x": 21})
    done = wait_for(jm, rec.id, ("completed", "failed"))
    assert done.status == "completed" and done.progress == 1.0
    assert done.result["value"] == 42
    assert done.started_at and done.finished_at
    assert (jm.dir / f"{rec.id}.json").exists()


def test_failed_job_records_message_and_hint(jm: JobManager):
    def handler(ctx: JobContext, req: dict) -> None:
        raise ValidationFailed("Bad input.", hint="Fix it.")

    jm.register("tts", handler)
    done = wait_for(jm, jm.submit("tts", "t", {}).id, ("failed",))
    assert done.error == "Bad input." and done.error_hint == "Fix it."


def test_unexpected_exception_is_surfaced_not_swallowed(jm: JobManager):
    def handler(ctx: JobContext, req: dict) -> None:
        raise RuntimeError("kaput")

    jm.register("tts", handler)
    done = wait_for(jm, jm.submit("tts", "t", {}).id, ("failed",))
    assert "kaput" in (done.error or "")
    assert any("Unexpected error" in line for line in done.logs)


def test_cancel_running_job_is_cooperative(jm: JobManager):
    started = threading.Event()

    def handler(ctx: JobContext, req: dict) -> None:
        started.set()
        for _ in range(500):
            ctx.check_cancel()
            time.sleep(0.01)

    jm.register("tts", handler)
    rec = jm.submit("tts", "t", {})
    assert started.wait(3)
    assert jm.cancel(rec.id).cancel_requested
    assert wait_for(jm, rec.id, ("cancelled",)).status == "cancelled"
    with pytest.raises(Conflict):
        jm.cancel(rec.id)               # already finished


def test_cancel_queued_job_never_runs(jm: JobManager):
    gate = threading.Event()
    ran: list[str] = []

    def handler(ctx: JobContext, req: dict) -> None:
        ran.append(req["n"])
        gate.wait(3)

    jm.register("tts", handler)
    first = jm.submit("tts", "first", {"n": "first"})
    second = jm.submit("tts", "second", {"n": "second"})
    wait_for(jm, first.id, ("preparing", "generating"))
    assert jm.cancel(second.id).status == "cancelled"
    gate.set()
    wait_for(jm, first.id, ("completed",))
    time.sleep(0.1)
    assert ran == ["first"]


def test_heavy_lane_runs_one_job_at_a_time(jm: JobManager):
    active = 0
    peak = 0
    lock = threading.Lock()

    def handler(ctx: JobContext, req: dict) -> None:
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        time.sleep(0.05)
        with lock:
            active -= 1

    jm.register("tts", handler)
    ids = [jm.submit("tts", f"t{i}", {}).id for i in range(4)]
    for i in ids:
        wait_for(jm, i, ("completed",))
    assert peak == 1


def test_retry_only_for_unsuccessful_jobs(jm: JobManager):
    calls = {"n": 0}

    def handler(ctx: JobContext, req: dict) -> None:
        calls["n"] += 1
        if calls["n"] == 1:
            raise ValidationFailed("first time fails")

    jm.register("tts", handler)
    rec = jm.submit("tts", "t", {"a": 1})
    wait_for(jm, rec.id, ("failed",))
    again = jm.retry(rec.id)
    assert again.id != rec.id and again.request == {"a": 1}
    wait_for(jm, again.id, ("completed",))
    with pytest.raises(Conflict):
        jm.retry(again.id)


def test_unknown_job_and_unregistered_kind(jm: JobManager):
    with pytest.raises(NotFound):
        jm.get("job-doesnotexist")
    with pytest.raises(AppError):
        jm.submit("tts", "t", {})        # no handler registered


def test_interrupted_jobs_are_recovered_after_restart(tmp_path: Path):
    jobs_dir = tmp_path / "jobs"
    jobs_dir.mkdir()
    running = JobRecord(id="job-aaaaaaaaaaaa", kind="tts", title="was running", status="generating",
                        stage_label="Generating", created_at="2026-01-01T00:00:00+00:00", request={"x": 1})
    done = JobRecord(id="job-bbbbbbbbbbbb", kind="tts", title="done", status="completed", stage_label="Completed",
                     created_at="2026-01-01T00:00:00+00:00", request={})
    jsonio.write_json_atomic(jobs_dir / f"{running.id}.json", running)
    jsonio.write_json_atomic(jobs_dir / f"{done.id}.json", done)
    (jobs_dir / "job-cccccccccccc.json").write_text("{ broken", encoding="utf-8")   # damaged record is skipped

    jm = JobManager(jobs_dir)
    try:
        assert jm.recovered_job_ids() == [running.id]
        rec = jm.get(running.id)
        assert rec.status == "interrupted" and "closed" in (rec.error or "")
        assert rec.error_hint and "Retry" in rec.error_hint
        assert jm.get(done.id).status == "completed"
        assert not jm.has_active()
        # persisted: a second restart does not re-recover it
        assert jsonio.read_json(jobs_dir / f"{running.id}.json")["status"] == "interrupted"
    finally:
        jm.shutdown()
    jm2 = JobManager(jobs_dir)
    try:
        assert jm2.recovered_job_ids() == []
    finally:
        jm2.shutdown()


def test_tts_job_cancelled_between_segments_keeps_no_partial_audio(client, engine, ctx):
    """Through the real GenerationService with the test-only engine: cancel stops at a segment boundary."""
    from .conftest import wait_job

    engine.delay_s = 0.25
    text = " ".join(f"This is sentence number {i} of the test script." for i in range(12))
    r = client.post("/api/tts", json={"text": text, "params": {"pause_sentence_ms": 10}})
    job_id = r.json()["job"]["id"]
    gen_id = r.json()["generation"]["id"]
    assert engine.started.wait(5)
    assert client.post(f"/api/jobs/{job_id}/cancel").status_code == 200
    job = wait_job(client, job_id)
    assert job["status"] == "cancelled"
    gen = client.get(f"/api/generations/{gen_id}").json()
    assert gen["status"] == "cancelled"
    assert gen["audio_available"] is False
