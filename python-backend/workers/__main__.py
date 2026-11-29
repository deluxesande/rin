import multiprocessing
import os
import time

from services.ai.transcription import check_config as check_model
from services.db.engine import open_db
from services.storage.s3 import check_config as check_storage
from services.ai.gemini import check_config as check_gemini
from workers import audio, paper, text
from workers.maintenance import maintain

MAINTENANCE_SECONDS = 60
# Shortcut: polling. Fine for a handful of workers; switch to LISTEN/NOTIFY or a real queue at high volume.
POLL_SECONDS = 1.0
# One handler per job kind: audio (segments), paper (past papers), text (lecture notes)
HANDLERS = [audio.process_next, paper.process_next, text.process_next]


def run_worker() -> None:
    # Refuse to start without the Vosk model or storage settings
    check_model()
    check_storage()
    check_gemini()
    open_db()
    last_maintenance = 0.0
    while True:
        if time.monotonic() - last_maintenance >= MAINTENANCE_SECONDS:
            maintain()
            last_maintenance = time.monotonic()
        # Every handler gets a turn; sleep only when none of them found work
        if not any([handle() for handle in HANDLERS]):
            time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    # One process per core: audio decoding and VAD are CPU-bound
    # daemon: when the parent stops (Ctrl+C, or watchfiles restarting it on a code change) the workers stop with it
    processes = [multiprocessing.Process(target=run_worker, daemon=True) for _ in range(os.cpu_count() or 1)]
    for p in processes:
        p.start()
    for p in processes:
        p.join()
