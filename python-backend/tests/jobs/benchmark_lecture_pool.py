"""Drive simultaneous lectures through Rin's API, MinIO, PostgreSQL and Vosk workers."""

import argparse
import hashlib
import json
import math
import multiprocessing
import os
import signal
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from functools import partial
from pathlib import Path
from threading import Event
from uuid import uuid4

import httpx
from fastapi import Header, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import insert, select, update

import main as api
import settings
from services.ai import gemini
from services.ai.notes import LectureNotes
from services.auth.student import CurrentStudent, current_student
from services.db.engine import connection
from services.db.models import Job, Student
from services.jobs.update import requeue_stale
from tests.testdb import test_db
from tests.teststorage import test_bucket
from workers import __main__ as worker
from workers.paper import PaperExtraction, PaperQuestion

UNIT = "POOL 101"
GEMINI_SECONDS = 0.25
POLL_SECONDS = 0.25
ROLES = {
    "mixed": ("mixed", "mixed"),
    "split": ("audio", "non-audio"),
    "priority-borrow": ("audio", "priority-borrow"),
    "dedicated": ("audio", "audio", "non-audio"),
}
PAPER_TARGET_SECONDS = 2.0
BORROW_GRACE_SECONDS = 2.0


def now() -> datetime:
    return datetime.now(timezone.utc)


def stub_generate(_prompt, schema, *, notes_seconds=GEMINI_SECONDS, **_kwargs):
    time.sleep(notes_seconds if schema is LectureNotes else GEMINI_SECONDS)
    if schema is PaperExtraction:
        return PaperExtraction(questions=[PaperQuestion(number="1", marks=5, question_type="essay",
            content="Describe a tree.", topic="Trees")])
    if schema is LectureNotes:
        return LectureNotes(title="Trees", summary="Tree lecture", notes_markdown="# Trees", hints=[], chunk_topics=[])
    raise ValueError(f"Unexpected generation schema: {schema}")


def stub_embed(texts, **_kwargs):
    time.sleep(GEMINI_SECONDS)
    return [[1.0] + [0.0] * (settings.EMBED_DIM - 1) for _ in texts]


def priority_handler():
    idle_since = time.monotonic()

    def process_next() -> bool:
        nonlocal idle_since
        if worker.paper.process_next() or worker.text.process_next():
            idle_since = time.monotonic()
            return True
        if time.monotonic() - idle_since < BORROW_GRACE_SECONDS:
            return False
        if not worker.audio.process_next():
            return False
        idle_since = time.monotonic()
        return True

    return process_next


def run_worker(bucket, role, ready, paused, borrowed, notes_seconds):
    os.setsid()
    settings.S3_BUCKET = bucket
    gemini.generate = partial(stub_generate, notes_seconds=notes_seconds)
    gemini.embed = stub_embed
    worker.check_gemini = lambda: None
    original_open = worker.open_db

    def open_and_signal():
        original_open()
        ready.set()

    worker.open_db = open_and_signal
    if role == "priority-borrow":
        claim_audio = worker.audio.claim_job

        def record_borrowed_claim(kind):
            job = claim_audio(kind)
            if job is not None:
                borrowed.value += 1
            return job

        worker.audio.claim_job = record_borrowed_claim

        def open_and_enable_borrowing():
            worker.HANDLERS = [priority_handler()]
            open_and_signal()

        worker.open_db = open_and_enable_borrowing
    if role == "audio":
        worker.HANDLERS = [worker.audio.process_next]
    if role == "non-audio":
        worker.HANDLERS = [worker.paper.process_next, worker.text.process_next]
        worker.check_model = lambda: None
    if paused is not None:
        claim = worker.audio.claim_job

        def pause_after_claim(kind):
            job = claim(kind)
            if job is not None:
                paused.send(job["id"])
                signal.pause()  # Kill deterministically after PostgreSQL commits the claim.
            return job

        worker.audio.claim_job = pause_after_claim
    worker.run_worker()


def start_worker(context, role, paused=None, borrowed=None, notes_seconds=GEMINI_SECONDS):
    ready = context.Event()
    process = context.Process(target=run_worker, args=(settings.S3_BUCKET, role, ready, paused, borrowed, notes_seconds))
    process.start()
    if not ready.wait(20):
        stop_worker(process)
        raise RuntimeError(f"{role} worker failed to start")
    return process


def stop_worker(process, sig=signal.SIGTERM):
    try:
        os.killpg(process.pid, sig)
    except ProcessLookupError:
        if process.is_alive():
            process.kill()
    process.join(5)
    if process.is_alive():
        os.killpg(process.pid, signal.SIGKILL)
        process.join(5)


def recover_worker(process, job_id):
    stop_worker(process, signal.SIGKILL)
    if process.exitcode != -signal.SIGKILL:
        raise RuntimeError("Fault injection did not kill the selected worker")
    # Make this one claim stale without waiting the production fifteen minutes.
    with connection() as db:
        row = db.execute(update(Job).where(Job.id == job_id, Job.status == "processing")
            .values(claimed_at=now() - timedelta(seconds=901)).returning(Job.id)).scalar_one()
        assert row == job_id
    if requeue_stale(900) != 1:
        raise RuntimeError("Expected exactly one stale claim to be recovered")


def request(client: TestClient, student: str, path: str, body: dict | None = None) -> dict:
    response = client.post(path, headers={"X-Benchmark-Student": student}, json=body)
    if not response.is_success:
        raise RuntimeError(f"API call failed with HTTP {response.status_code}")
    return response.json()


def upload(client: TestClient, student: str, job: dict, filename: str, source, content_type: str) -> tuple[str, datetime]:
    form = job["upload"]
    response = httpx.post(form["url"], data=form["fields"], files={"file": (filename, source, content_type)}, timeout=30)
    response.raise_for_status()
    job_id = job["job_id"]
    submitted = now()
    result = request(client, student, f"/jobs/{job_id}/uploaded")
    if result["status"] not in {"queued", "processing", "done"}:
        raise RuntimeError("Storage upload was not accepted into the queue")
    return job_id, submitted


def upload_segment(client: TestClient, owner_lecture: tuple[str, str], seq: int, fixture: Path) -> tuple[str, datetime]:
    student, lecture = owner_lecture
    job = request(client, student, f"/transcripts/{lecture}/segments", {"seq": seq, "filename": f"fixture{fixture.suffix}"})
    with fixture.open("rb") as source:
        return upload(client, student, job, f"fixture{fixture.suffix}", source, "application/octet-stream")


def upload_paper(client: TestClient, student: str) -> tuple[str, datetime]:
    paper = request(client, student, "/papers", {"unit_id": UNIT, "year": 2025, "filename": "fixture.pdf"})
    return upload(client, student, paper, "fixture.pdf", b"%PDF-1.7\nfixture for a stubbed extractor", "application/pdf")


def wait_for_claims(ids: list[str], target: int, deadline: float, workers) -> None:
    while time.monotonic() < deadline:
        require_workers(workers)
        with connection() as db:
            active = db.execute(select(Job.status).where(Job.id.in_(ids))).scalars().all()
        if active.count("processing") >= target:
            return
        if "failed" in active or "done" in active:
            raise RuntimeError("Initial jobs did not saturate the pool; use a longer audio fixture")
        time.sleep(POLL_SECONDS)
    raise TimeoutError("Workers did not claim the first uploads")


def require_workers(workers):
    if any(not process.is_alive() for process in workers):
        raise RuntimeError("A benchmark worker exited")


def observe_completions(stop: Event, completed: dict[str, datetime]) -> None:
    while not stop.is_set():
        with connection() as db:
            rows = db.scalars(select(Job.id).where(Job.status == "done")).all()
        observed = now()
        for job_id in rows:
            completed.setdefault(job_id, observed)
        stop.wait(POLL_SECONDS)


def collect(lectures: list[str], submitted: dict[str, datetime], completed: dict[str, datetime],
            recovery_job: str | None, workers, deadline: float) -> tuple[dict, dict, datetime]:
    done = {}
    durations = {}
    while time.monotonic() < deadline:
        require_workers(workers)
        with connection() as db:
            rows = db.execute(select(Job.id, Job.kind, Job.transcript_id, Job.status, Job.claimed_at,
                Job.created_at, Job.attempts, Job.duration_ms, Job.chunks).where(
                ((Job.kind == "text") & Job.transcript_id.in_(lectures)) | Job.id.in_(submitted),
                Job.id.not_in(done))).all()
        observed = now()
        for row in rows:
            if row.status == "failed" or row.attempts > (2 if row.id == recovery_job else 1):
                raise RuntimeError(f"Unexpected {row.kind} failure or retry")
            if row.status != "done":
                continue
            if row.kind == "audio" and not row.chunks:
                raise RuntimeError("Audio fixture produced no speech chunks; use a speech recording")
            queued = submitted.get(row.id, row.created_at)
            done[row.id] = {"kind": row.kind, "lecture": row.transcript_id, "attempts": row.attempts,
                "queue_seconds": (row.claimed_at - queued).total_seconds(), "claimed": row.claimed_at,
                "observed": completed.get(row.id, observed)}
            if row.duration_ms:
                durations[row.id] = row.duration_ms
        if len(done) == len(submitted) + len(lectures):
            return done, durations, observed
        time.sleep(POLL_SECONDS)
    raise TimeoutError("The lecture workload did not drain")


def distribution(values: list[float]) -> dict:
    ordered = sorted(values)
    return {"samples_seconds": [round(x, 3) for x in values], "p50": round(ordered[math.ceil(len(values) * .5) - 1], 3),
        "p95": round(ordered[math.ceil(len(values) * .95) - 1], 3)}


def summarize(done: dict, audio_ms: dict, recording_ended: datetime, last_upload: datetime, drained: datetime,
              recovery_job: str | None) -> dict:
    notes = [job for job in done.values() if job["kind"] == "text"]
    lecture_ready = {}
    for job in done.values():
        if job["kind"] == "audio":
            lecture = job["lecture"]
            lecture_ready[lecture] = max(lecture_ready.get(lecture, recording_ended), job["observed"])
    return {"transcript_ready_after_recording": distribution([
            (ready - recording_ended).total_seconds() for ready in lecture_ready.values()]),
        "notes_ready_after_recording": distribution([(job["observed"] - recording_ended).total_seconds() for job in notes]),
        "notes_queue_wait": distribution([job["queue_seconds"] for job in notes]),
        "audio_minutes": round(sum(audio_ms.values()) / 60_000, 3),
        "backlog_drain_after_last_upload_seconds": round((drained - last_upload).total_seconds(), 3),
        "recovered_audio_attempts": done[recovery_job]["attempts"] if recovery_job else None}


def paper_probes(client, student, offsets: list[float], origin: float) -> list[tuple[str, datetime]]:
    submitted = []
    for offset in offsets:
        time.sleep(max(0, origin + offset - time.monotonic()))
        submitted.append(upload_paper(client, student))
    return submitted


def probe_during_notes(client, lectures, workers, deadline):
    lecture_ids = [lecture for _, lecture in lectures]
    while time.monotonic() < deadline:
        require_workers(workers)
        with connection() as db:
            note = db.execute(select(Job.id, Job.claimed_at).where(
                Job.kind == "text", Job.status == "processing", Job.transcript_id.in_(lecture_ids)
            ).order_by(Job.claimed_at).limit(1)).first()
        if note is not None:
            paper = upload_paper(client, lectures[0][0])
            with connection() as db:
                status = db.scalar(select(Job.status).where(Job.id == note.id))
            return paper, {
                "note_status_after_paper_confirmation": status,
                "note_age_at_paper_submission_seconds": round((paper[1] - note.claimed_at).total_seconds(), 3),
            }
        time.sleep(0.05)
    raise TimeoutError("No active notes job found for the contention probe")


def exercise(client, fixtures, lectures, workers, completed, context, roles, fault_pipe, delay, timeout, offsets,
             segment_interval, note_probe):
    deadline = time.monotonic() + timeout
    started = now()
    first_wave = time.monotonic()
    waves = []
    print(f"Submitting first segments for {len(lectures)} concurrent lectures", file=sys.stderr)
    with ThreadPoolExecutor(max_workers=len(lectures) + 1) as senders:
        def upload_wave(seq):
            jobs = dict(senders.map(lambda lecture: upload_segment(client, lecture, seq, fixtures[seq]), lectures))
            waves.append([round((at - started).total_seconds(), 3) for at in jobs.values()])
            return jobs

        submitted = upload_wave(0)
        wait_for_claims(list(submitted), sum(role in {"mixed", "audio"} for role in roles), deadline, workers)
        print("Audio pool busy; queueing paper probes", file=sys.stderr)
        probe_origin = time.monotonic()
        first_paper = upload_paper(client, lectures[0][0])
        more_papers = senders.submit(paper_probes, client, lectures[0][0], offsets, probe_origin)
        for seq in range(1, len(fixtures) - 1):
            time.sleep(max(0, first_wave + seq * segment_interval - time.monotonic()))
            submitted.update(upload_wave(seq))
        if segment_interval:
            time.sleep(max(0, first_wave + (len(fixtures) - 1) * segment_interval - time.monotonic()))
        recording_ended = now()
        for student, lecture in lectures:
            result = request(client, student, f"/transcripts/{lecture}/finish", {"expected_segments": len(fixtures)})
            if result["status"] != "none":
                raise RuntimeError("Notes were admitted before the delayed tail")
        recovery_job = None
        if fault_pipe is not None:
            if not fault_pipe.poll(5):
                raise RuntimeError("Selected worker did not acquire a claim")
            recovery_job = fault_pipe.recv()
            print("Killing one claimed worker and simulating the stale-claim deadline", file=sys.stderr)
            recover_worker(workers[0], recovery_job)
            workers[0] = start_worker(context, roles[0])
        time.sleep(delay)
        print("Submitting delayed tails", file=sys.stderr)
        submitted.update(upload_wave(len(fixtures) - 1))
        contention_paper = contention = None
        if note_probe:
            print("Waiting for an active notes claim before submitting the contention probe", file=sys.stderr)
            contention_paper, contention = probe_during_notes(client, lectures, workers, deadline)
        papers = [first_paper, *more_papers.result()]
        if contention_paper:
            papers = sorted([*papers, contention_paper], key=lambda entry: entry[1])
        submitted.update(papers)
    last_upload = max(submitted.values())
    print("Waiting for audio, paper, and notes to drain", file=sys.stderr)
    done, durations, drained = collect([lecture for _, lecture in lectures], submitted, completed,
        recovery_job, workers, deadline)
    for student, lecture in lectures:
        headers = {"X-Benchmark-Student": student}
        transcript = client.get(f"/transcripts/{lecture}", headers=headers)
        notes = client.get(f"/transcripts/{lecture}/notes", headers=headers)
        transcript.raise_for_status()
        notes.raise_for_status()
        if transcript.json()["segments_done"] != len(fixtures) or notes.json()["status"] != "done":
            raise RuntimeError("The API did not publish a complete lecture and notes")
    metrics = summarize(done, durations, recording_ended, last_upload, drained, recovery_job)
    waits = [done[job_id]["queue_seconds"] for job_id in submitted if done[job_id]["kind"] == "paper"]
    metrics["paper_queue_wait"] = distribution(waits)
    metrics["papers_over_target"] = sum(wait > PAPER_TARGET_SECONDS for wait in waits)
    if contention_paper and contention:
        wait = done[contention_paper[0]]["queue_seconds"]
        metrics["paper_during_notes"] = {**contention, "queue_seconds": round(wait, 3),
            "over_target": wait > PAPER_TARGET_SECONDS}
    metrics["paper_submitted_after_start_seconds"] = [round((at - started).total_seconds(), 3) for _, at in papers]
    metrics["audio_submitted_after_start_seconds"] = waves
    metrics["papers_submitted_during_observed_notes_work"] = sum(
        any(job["claimed"] <= at < job["observed"] for job in done.values() if job["kind"] == "text")
        for _, at in papers)
    metrics["jobs_completed"] = {kind: sum(job["kind"] == kind for job in done.values())
        for kind in ("audio", "paper", "text")}
    metrics["retries"] = sum(job["attempts"] - 1 for job in done.values())
    last_audio = max(job["observed"] for job in done.values() if job["kind"] == "audio")
    metrics["burst_audio_hours_per_wall_hour"] = round(sum(durations.values()) / 1000 / (last_audio - started).total_seconds(), 3)
    if segment_interval:
        recording_seconds = (recording_ended - started).total_seconds()
        completed_ms = sum(ms for job_id, ms in durations.items() if done[job_id]["observed"] <= recording_ended)
        metrics["paced_audio_hours_per_wall_hour"] = round(completed_ms / 1000 / recording_seconds, 3)
        metrics["paced_window_seconds"] = round(recording_seconds, 3)
    if recovery_job and done[recovery_job]["attempts"] != 2:
        raise RuntimeError("The killed worker's job was not processed on its second claim")
    return metrics


def benchmark(fixtures, count, mode, inject_restart, delay, timeout, offsets, segment_interval,
              note_probe, notes_seconds):
    context = multiprocessing.get_context("spawn")
    roles = ROLES[mode]
    with test_db(), test_bucket():
        students = [str(uuid4()) for _ in range(count)]
        # Use the real API and ownership queries; only the in-process client's auth is synthetic.
        def authenticate(x_benchmark_student: str = Header()) -> CurrentStudent:
            if x_benchmark_student not in students:
                raise HTTPException(401, "Unknown benchmark student")
            return CurrentStudent(x_benchmark_student, "Benchmark")

        api.app.dependency_overrides[current_student] = authenticate
        original_gemini = api.check_gemini
        api.check_gemini = lambda: None
        original_auth = settings.AUTH_ALLOW_INSECURE_DEV
        settings.AUTH_ALLOW_INSECURE_DEV = True
        workers = []
        borrowed = context.Value("i", 0)
        receiver, sender = context.Pipe(duplex=False)
        try:
            with TestClient(api.app) as client:
                with connection() as db:
                    db.execute(insert(Student), [{"id": student, "name": "Benchmark"} for student in students])
                request(client, students[0], "/units", {"id": UNIT, "name": "Lecture pool benchmark"})
                lectures = [(student, request(client, student, "/transcripts", {"unit_id": UNIT})["id"]) for student in students]
                for i, role in enumerate(roles):
                    workers.append(start_worker(context, role, sender if inject_restart and i == 0 else None,
                        borrowed, notes_seconds))
                stop = Event()
                completed: dict[str, datetime] = {}
                with ThreadPoolExecutor(max_workers=1) as observer:
                    observation = observer.submit(observe_completions, stop, completed)
                    try:
                        metrics = exercise(client, fixtures, lectures, workers, completed, context, roles,
                            receiver if inject_restart else None, delay, timeout, offsets, segment_interval, note_probe)
                        metrics["borrowed_audio_jobs"] = borrowed.value
                        return metrics
                    finally:
                        stop.set()
                        observation.result()
        finally:
            for process in workers:
                stop_worker(process)
            receiver.close()
            sender.close()
            settings.AUTH_ALLOW_INSECURE_DEV = original_auth
            api.check_gemini = original_gemini
            api.app.dependency_overrides.pop(current_student, None)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--segments", type=Path, nargs="+", required=True, metavar="AUDIO")
    parser.add_argument("--lectures", type=int, default=3)
    parser.add_argument("--mode", choices=ROLES, required=True)
    parser.add_argument("--segment-interval", type=float, default=0, metavar="SECONDS",
        help="pace upload waves from the first; delay the last wave until after recording ends")
    parser.add_argument("--paper-offsets", type=float, nargs="*", default=[], metavar="SECONDS",
        help="additional paper probes at these offsets after the initial saturation probe")
    parser.add_argument("--note-probe", action="store_true", help="submit a paper when dedicated notes work starts")
    parser.add_argument("--notes-stub-seconds", type=float, default=GEMINI_SECONDS, metavar="SECONDS",
        help="generation delay for notes only, with --note-probe; other Gemini calls stay at 250 ms")
    parser.add_argument("--tail-delay", type=float, default=2)
    parser.add_argument("--timeout", type=float, default=300)
    parser.add_argument("--restart", action="store_true", help="kill one worker after a committed claim and recover it")
    args = parser.parse_args()
    if not 2 <= args.lectures <= 12 or not 0 <= args.tail_delay <= 60 or not 15 <= args.timeout <= 1800:
        parser.error("Use 2–12 lectures, 0–60s tail delay and 15–1800s timeout")
    if (len(args.paper_offsets) > 8 or any(not 0 < offset <= min(60, args.timeout / 2) for offset in args.paper_offsets)
            or args.paper_offsets != sorted(set(args.paper_offsets))):
        parser.error("Provide up to eight unique, increasing paper offsets within 60s and half the timeout")
    if not 2 <= len(args.segments) <= 12 or any(
            not path.is_file() or path.suffix not in settings.ALLOWED_SUFFIXES for path in args.segments):
        parser.error("Provide 2–12 existing speech fixtures with supported audio suffixes")
    if not 0 <= args.segment_interval <= 120 or (
            (len(args.segments) - 1) * args.segment_interval + args.tail_delay >= args.timeout):
        parser.error("Use a 0–120s segment interval and leave time to drain after the final upload")
    if (len(args.segments) > 2 and not args.segment_interval) or (args.restart and args.segment_interval):
        parser.error("More than two segments require pacing; test restart only with unpaced uploads")
    if (args.note_probe and (args.mode != "dedicated" or args.restart)) or (
            not args.note_probe and args.notes_stub_seconds != GEMINI_SECONDS):
        parser.error("Note probes require dedicated mode without restart; notes delays require --note-probe")
    if not 0 <= args.notes_stub_seconds <= 30:
        parser.error("Use a notes generation delay between 0 and 30 seconds")
    fixture_hashes = []
    for path in args.segments:
        with path.open("rb") as source:
            fixture_hashes.append(hashlib.file_digest(source, "sha256").hexdigest())
    report = {"mode": args.mode, "workers": len(ROLES[args.mode]), "worker_roles": ROLES[args.mode],
        "lectures": args.lectures, "fixture_sha256": fixture_hashes, "segment_interval_seconds": args.segment_interval,
        "tail_delay_seconds": args.tail_delay, "fault_injection": args.restart,
        "gemini_stub_seconds_per_call": GEMINI_SECONDS, "notes_generation_stub_seconds": args.notes_stub_seconds,
        "observation_poll_seconds": POLL_SECONDS, "note_probe": args.note_probe,
        "cpu_affinity_count": len(os.sched_getaffinity(0)), "cpu_affinity": sorted(os.sched_getaffinity(0)),
        "paper_offsets_seconds": [0, *args.paper_offsets], "paper_wait_target_seconds": PAPER_TARGET_SECONDS,
        "borrow_grace_seconds": BORROW_GRACE_SECONDS,
        "metrics": benchmark(args.segments, args.lectures, args.mode, args.restart, args.tail_delay,
            args.timeout, args.paper_offsets, args.segment_interval, args.note_probe, args.notes_stub_seconds)}
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
