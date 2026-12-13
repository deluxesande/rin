import json
import os
import select
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from tests.benchmark_dashboard import render_dashboard, trend
from tests.benchmark_processes import parse_stat, process_metrics


def check_process_stats():
    fields = ["0"] * 22
    fields[0], fields[1], fields[3], fields[11], fields[12], fields[17], fields[19], fields[21] = (
        "R", "10", "20", "30", "20", "4", "90", "2")
    raw = "25 (name) with spaces) " + " ".join(fields)
    process = parse_stat(raw)
    assert (process.name, process.session, process.cpu_ticks, process.threads) == ("name) with spaces", 20, 50, 4)
    assert process_metrics([process], [], 1)[0]["cpu_cores"] is None
    fields[11] = str(30 + os.sysconf("SC_CLK_TCK"))
    updated = parse_stat("25 (name) with spaces) " + " ".join(fields))
    assert process_metrics([updated], [process], 1)[0]["cpu_cores"] == 1
    fields[19] = "91"  # Same PID, different process lifetime.
    reused = parse_stat("25 (other) " + " ".join(fields))
    assert process_metrics([reused], [process], 1)[0]["cpu_cores"] is None


def check_dashboard():
    frame = {"state": "finished", "exit_code": 0, "elapsed_seconds": 2.1,
        "cpu_cores": None, "peak_cpu_cores": 0.01, "peak_rss_bytes": 123498496, "processes": [],
        "resource_history": [[None, 50000000], [0, 80000000], [0.01, 123498496]],
        "progress": {"phase_totals_seconds": {"Setup": 0.1, "Transcribe": 2}},
        "cgroup": {"affinity_cpus": 8, "cpu_quota_cores": None, "memory_limit_bytes": None,
            "memory_bytes": 712142848, "throttled_periods": None, "oom_kills": 0}}
    log = Path("live.json.log")
    report = render_dashboard(frame, log, width=80, color=True, unicode=True)
    assert "Completed successfully" in report and "2.1s elapsed" in report
    assert "<1% of available CPU" in report and "117.8 MiB" in report
    assert "·▁█" in report and " may include other workloads" in report
    assert "\033[" in report and report.index("Transcribe") < report.index("Setup")
    assert "Benchmark log: live.json.log" in report

    frame["exit_code"] = 7
    plain = render_dashboard(frame, log, width=32, color=False, unicode=False)
    assert "Failed (exit code 7)" in plain and plain.isascii() and "\033[" not in plain
    assert max(map(len, plain.splitlines())) <= 32
    assert trend([None, 0, 0.5, 1], 1, 2, False) == "~#"

    # Old snapshot, or a run that exited before sampling CPU.
    frame.pop("resource_history")
    frame["peak_cpu_cores"] = 0
    plain = render_dashboard(frame, log, width=80, color=False, unicode=False)
    assert "CPU     Peak not measured" in plain and "scaled to each run peak" not in plain


def check_live():
    monitor = [sys.executable, "-m", "tests.benchmark_monitor"]
    with tempfile.TemporaryDirectory() as tmp:
        status = Path(tmp) / "live.json"
        child = """
import subprocess
import sys
from tests.benchmark_events import emit, phase
emit("progress", label="Test benchmark")
with phase("Setup"):
    pass
emit("jobs", rows=[{"kind": "audio", "status": "queued", "queue_seconds": 2, "elapsed_seconds": 2}])
with phase("Waiting"):
    subprocess.run([sys.executable, '-c', 'import time; time.sleep(60)'])
"""
        command = [*monitor, "run", "--status", str(status), "--interval", "0.1", "--json",
            "--", sys.executable, "-c", child]
        with subprocess.Popen(command, stdout=subprocess.PIPE, text=True) as runner:
            try:
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline:
                    if status.exists():
                        frame = json.loads(status.read_text())
                        if len(frame["processes"]) >= 2 and frame["cpu_cores"] is not None and frame["progress"]["active"]:
                            break
                    time.sleep(0.05)
                else:
                    raise AssertionError("No live sample with nested processes")
                progress = frame["progress"]
                assert progress["label"] == "Test benchmark"
                assert progress["active"]["name"] == "Waiting" and progress["active"]["seconds"] > 0
                assert progress["phase_totals_seconds"]["Setup"] > 0
                assert progress["jobs"][0]["queue_seconds"] == 2
                pids = {row["pid"] for row in frame["processes"]}
                assert runner.pid not in pids
                assert any(row["parent"] in pids for row in frame["processes"])
                locked = subprocess.run(command, capture_output=True, text=True, timeout=5)
                assert locked.returncode == 1 and "using this status file" in locked.stderr
                with subprocess.Popen([*monitor, "watch", "--status", str(status), "--json"],
                        stdout=subprocess.PIPE, text=True) as watcher:
                    try:
                        assert watcher.stdout is not None
                        assert select.select([watcher.stdout], [], [], 5)[0]
                        watched = json.loads(watcher.stdout.readline())
                        assert watched["state"] == "running" and "resource_history" not in watched
                    finally:
                        watcher.terminate()
            finally:
                runner.terminate()
                output, _ = runner.communicate(timeout=10)
            assert runner.returncode == 143
            final = json.loads(output.splitlines()[-1])
            assert final["exit_code"] == 143 and "resource_history" not in final
            history = json.loads(status.read_text())["resource_history"]
            assert len(history) >= 2 and history[-1][1] > 0

        failed = subprocess.run([*monitor, "run", "--status", str(status), "--", sys.executable,
            "-c", "print('child output'); raise SystemExit(7)"], capture_output=True, text=True, timeout=5)
        assert failed.returncode == 7 and json.loads(status.read_text())["exit_code"] == 7
        assert "Failed (exit code 7)" in failed.stdout and "\033[" not in failed.stdout
        assert status.with_suffix(".json.log").read_text() == "child output\n"


if __name__ == "__main__":
    check_dashboard()
    if sys.platform.startswith("linux"):
        check_process_stats()
        check_live()
    print("ok")
