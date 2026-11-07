import multiprocessing
import os
import time

from services.ai.transcription import check_config
from services.db.engine import open_db
from workers import audio
from workers.maintenance import maintain

MAINTENANCE_SECONDS = 60
# Shortcut: polling. Fine for a handful of workers; switch to LISTEN/NOTIFY or a real queue at high volume.
POLL_SECONDS = 1.0
# One handler per job kind (audio now; paper and text jobs get their own file in workers/)
HANDLERS = [audio.process_next]


def run_worker() -> None:
    check_config()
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
    processes = [multiprocessing.Process(target=run_worker) for _ in range(os.cpu_count() or 1)]
    for p in processes:
        p.start()
    for p in processes:
        p.join()
