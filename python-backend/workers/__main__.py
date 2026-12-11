import multiprocessing
import os
import signal
import time

from services.ai.transcription import check_config as check_model
from services.db.engine import close_db, open_db
from services.storage.s3 import check_config as check_storage
from services.ai.gemini import check_config as check_gemini
from workers import audio, paper, text
from workers.maintenance import maintain
from workers.config import worker_roles

MAINTENANCE_SECONDS = 60
# Shortcut: polling. Fine for a handful of workers; switch to LISTEN/NOTIFY or a real queue at high volume.
POLL_SECONDS = 1.0
# One handler per job kind: audio (segments), paper (past papers), text (lecture notes)
HANDLERS = [audio.process_next, paper.process_next, text.process_next]


def run_worker(role: str = "mixed") -> None:
    if role not in {"mixed", "audio", "non-audio"}:
        raise ValueError("Unknown worker role")
    # Load only the resources this role uses.
    if role != "non-audio":
        check_model()
    check_storage()
    if role != "audio":
        check_gemini()
    handlers = HANDLERS if role == "mixed" else (
        [audio.process_next] if role == "audio" else [paper.process_next, text.process_next])
    open_db()
    last_maintenance = 0.0
    try:
        while True:
            if time.monotonic() - last_maintenance >= MAINTENANCE_SECONDS:
                maintain()
                last_maintenance = time.monotonic()
            # Every handler gets a turn; sleep only when none of them found work.
            if not any([handle() for handle in handlers]):
                time.sleep(POLL_SECONDS)
    finally:
        close_db()


def start_worker(role: str) -> None:
    if hasattr(os, "setsid"):
        os.setsid()  # FFmpeg children share this worker's process group.
    run_worker(role)


def signal_worker(process, signum) -> None:
    if hasattr(os, "killpg") and isinstance(process.pid, int):
        try:
            os.killpg(process.pid, signum)
            return
        except ProcessLookupError:
            pass  # The child may not have reached setsid yet, or already exited.
    if process.is_alive():
        if signum == signal.SIGTERM:
            process.terminate()
        else:
            process.kill()


def stop_workers(processes) -> None:
    for process in processes:
        signal_worker(process, signal.SIGTERM)
    for process in processes:
        process.join(timeout=5)
        signal_worker(process, signal.SIGKILL)  # Also clear any surviving FFmpeg descendants.
        if process.is_alive():
            process.join()


def main() -> None:
    roles = worker_roles()  # Validate before starting any processes.
    context = multiprocessing.get_context("spawn")
    processes = []

    def stop(signum, frame):
        raise SystemExit(0)

    previous = signal.signal(signal.SIGTERM, stop)
    try:
        for role in roles:
            process = context.Process(target=start_worker, args=(role,), daemon=True)
            process.start()
            processes.append(process)
        while True:
            if any(not process.is_alive() for process in processes):
                raise RuntimeError("A worker exited; stopping the pool so the supervisor can restart it")
            time.sleep(0.2)
    finally:
        stop_workers(processes)
        signal.signal(signal.SIGTERM, previous)


if __name__ == "__main__":
    main()
