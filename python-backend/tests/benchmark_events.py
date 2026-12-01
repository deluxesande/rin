"""Opt-in progress for benchmark runners; keep inputs and transcript text out of events."""

import json
import os
import time
from contextlib import contextmanager
from pathlib import Path
from typing import TextIO

EVENT_FILE = "RIN_BENCHMARK_EVENTS"


def emit(kind: str, **fields) -> None:
    path = os.environ.get(EVENT_FILE)
    if not path:
        return
    try:
        with Path(path).open("a") as stream:
            stream.write(json.dumps({"type": kind, **fields}) + "\n")
    except OSError:
        pass  # Missing telemetry must not stop or change benchmark results.


@contextmanager
def phase(name: str):
    started = time.monotonic()
    emit("start", name=name, at=started)
    try:
        yield
    finally:
        emit("finish", name=name, seconds=time.monotonic() - started)


class Progress:
    def __init__(self):
        self.label: str | None = None
        self.active: tuple[str, float] | None = None
        self.totals: dict[str, float] = {}
        self.jobs: list[dict] = []

    def read(self, stream: TextIO) -> None:
        while True:
            offset = stream.tell()
            line = stream.readline()
            if not line.endswith("\n"):
                stream.seek(offset)  # Retry an incomplete event on the next sample.
                return
            event = json.loads(line)
            match event["type"]:
                case "progress":
                    self.label = event["label"]
                    self.jobs = []
                case "start":
                    self.active = (event["name"], event["at"])
                case "finish":
                    self.active = None
                    name = event["name"]
                    self.totals[name] = self.totals.get(name, 0) + event["seconds"]
                case "jobs":
                    self.jobs = event["rows"]

    def snapshot(self, now: float, running: bool) -> dict:
        active = None
        if self.active and running:
            name, started = self.active
            active = {"name": name, "seconds": max(0, now - started)}
        return {"label": self.label, "active": active, "phase_totals_seconds": self.totals,
            "jobs": self.jobs}
