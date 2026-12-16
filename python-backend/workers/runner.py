import os


def start_worker(role: str) -> None:
    # Imported here so spawn children can unpickle this target: a function in
    # __main__ cannot be pickled when the parent is launched with `python -m`.
    from workers.__main__ import run_worker

    if hasattr(os, "setsid"):
        os.setsid()  # FFmpeg children share this worker's process group.
    run_worker(role)
