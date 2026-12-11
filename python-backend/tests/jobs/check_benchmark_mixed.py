from threading import Event
from unittest.mock import patch

from tests.jobs import benchmark_mixed as benchmark
from workers import __main__ as worker

for kind, handlers in [
    ("mixed", [worker.audio.process_next, worker.paper.process_next, worker.text.process_next]),
    ("audio", [worker.audio.process_next]),
    ("non-audio", [worker.paper.process_next, worker.text.process_next]),
]:
    ready = Event()

    def check_worker():
        assert worker.HANDLERS == handlers
        worker.check_gemini()
        assert ready.is_set()
        if kind == "non-audio":
            worker.check_model()

    with patch.object(worker, "HANDLERS", worker.HANDLERS.copy()), \
        patch.object(worker, "check_model"), patch.object(worker, "check_gemini"), \
        patch.object(worker, "run_worker", check_worker), \
        patch.object(benchmark.settings, "S3_BUCKET", "test"), \
        patch.object(benchmark.gemini, "generate"), patch.object(benchmark.gemini, "embed"):
        benchmark.run_worker("temporary-test-bucket", ready, kind)

print("ok")
