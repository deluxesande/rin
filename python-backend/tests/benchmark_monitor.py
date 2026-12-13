"""Run and watch Rin benchmarks on Linux."""

import argparse
import fcntl
import json
import math
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from tests.benchmark_events import EVENT_FILE, Progress
from tests.benchmark_processes import cgroup_path, get_limits, get_processes, group_metrics, process_metrics, sample_group

DEFAULT_STATUS = Path(".benchmark-data/live.json")


def mib(value: int | None) -> str:
    return "–" if value is None else f"{value / 1024**2:.1f} MiB"


def draw(frame: dict, as_json: bool) -> None:
    if as_json:
        print(json.dumps(frame), flush=True)
        return
    group = frame["cgroup"]
    quota = group["cpu_quota_cores"]
    cpu = frame["cpu_cores"]
    cpu_text = "–" if cpu is None else f"{cpu:.2f} cores"
    rss = mib(frame["rss_bytes"] if frame["state"] == "running" else None)
    lines = [f"RIN BENCHMARK  ·  {frame['state'].upper()}  ·  {frame['elapsed_seconds']:.1f}s",
        f"Benchmark processes: {cpu_text}  |  sampled peak {frame['peak_cpu_cores']:.2f} cores  |"
        f"  summed RSS {rss} (peak {mib(frame['peak_rss_bytes'])})",
        f"Launch limits: {group['affinity_cpus']} affinity CPUs  |  quota {quota if quota is not None else '–'} cores",
        f"Launch cgroup (may be shared): memory {mib(group['memory_bytes'])} / {mib(group['memory_limit_bytes'])}  |"
        f"  throttled periods +{display(group['throttled_periods'])}  |  OOM kills +{display(group['oom_kills'])}"]
    if frame["state"] == "running" and time.time() - frame["sampled_at"] > 3 * frame["interval_seconds"] + 1:
        lines.append("No recent samples; the sampler may have stopped.")
    if frame["exit_code"] is not None:
        lines.append(f"Exit code: {frame['exit_code']}")
    capacity = min(group["affinity_cpus"], quota) if quota is not None else group["affinity_cpus"]
    if cpu is not None and cpu >= 0.9 * capacity:
        lines.append("CPU: near the launch CPU limit in this sample.")
    progress = frame.get("progress", {})
    if label := progress.get("label"):
        lines.append(f"\n{label}")
    if active := progress.get("active"):
        lines.append(f"Current: {active['name']}  ·  {active['seconds']:.1f}s")
    if totals := progress.get("phase_totals_seconds"):
        ranked = sorted(totals.items(), key=lambda entry: entry[1], reverse=True)
        lines.append("Completed stages (run totals, slowest first): " +
            "  |  ".join(f"{name} {seconds:.2f}s" for name, seconds in ranked))
    for row in progress.get("jobs", []):
        wait, elapsed = row["queue_seconds"], row["elapsed_seconds"]
        wait_text = "–" if wait is None else f"{wait:.2f}s"
        kind = "notes" if row["kind"] == "text" else row["kind"]
        lines.append(f"  {kind:>5} {row['status']:<10} queued for {wait_text:<8}  elapsed {elapsed:.2f}s")
    if frame["processes"]:
        lines.extend(["", "    PID    PPID   STATE  THREADS    CORES         RSS  PROCESS"])
    for row in frame["processes"][:15]:
        cores = "–" if row["cpu_cores"] is None else f"{row['cpu_cores']:.2f}"
        name = "".join(char if char.isprintable() else "?" for char in row["name"])
        lines.append(f"{row['pid']:7} {row['parent']:7} {row['state']:>7} {row['threads']:8}"
            f" {cores:>8} {mib(row['rss_bytes']):>11}  {name}")
    if len(frame["processes"]) > 15:
        lines.append(f"  … {len(frame['processes']) - 15} more (use --json for all)")
    if sys.stdout.isatty() and os.environ.get("TERM") != "dumb":
        print("\033[H\033[J", end="")
    print("\n".join(lines), flush=True)


def display(value: int | None) -> str:
    return "–" if value is None else str(value)


def publish(status: Path, frame: dict) -> None:
    with tempfile.NamedTemporaryFile(mode="w", dir=status.parent, delete=False) as tmp:
        path = Path(tmp.name)
        try:
            json.dump(frame, tmp)
            tmp.close()
            path.replace(status)
        finally:
            path.unlink(missing_ok=True)


def stop(process: subprocess.Popen, sig: int) -> int:
    steps = [(signal.SIGTERM, 3), (signal.SIGKILL, 0)]
    if sig == signal.SIGINT:
        steps.insert(0, (signal.SIGINT, 5))
    for signum, grace in steps:
        try:
            os.killpg(process.pid, signum)
        except ProcessLookupError:
            break
        deadline = time.monotonic() + grace
        while time.monotonic() < deadline:
            if process.poll() is not None and not any(proc.state != "Z" for proc in get_processes(process.pid)):
                return 128 + sig
            time.sleep(0.05)
    process.wait()
    return 128 + sig


def run(args: argparse.Namespace) -> int:
    status = args.status.resolve()
    status.parent.mkdir(parents=True, exist_ok=True)
    with status.with_suffix(status.suffix + ".lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("A benchmark is using this status file; choose another with --status") from None
        with tempfile.NamedTemporaryFile(dir=status.parent, delete=False) as log:
            log_path = status.with_suffix(status.suffix + ".log")
            os.replace(log.name, log_path)
            print(f"Benchmark output: {log_path}", file=sys.stderr)
            with tempfile.NamedTemporaryFile(mode="r", encoding="utf-8", dir=status.parent) as events:
                return monitor(args, status, log, events)


def monitor(args: argparse.Namespace, status: Path, log, events) -> int:
    group = cgroup_path()
    limits = get_limits(group)
    baseline = sample_group(group)
    progress = Progress()
    started = previous_at = time.monotonic()
    previous = []
    peak_cpu, peak_rss = 0.0, 0
    interrupted = 0

    def request_stop(signum, _frame):
        nonlocal interrupted
        interrupted = signum

    signals = (signal.SIGINT, signal.SIGTERM)
    handlers = {sig: signal.signal(sig, request_stop) for sig in signals}
    try:
        with subprocess.Popen(args.command, stdin=subprocess.DEVNULL, stdout=log,
            stderr=subprocess.STDOUT, start_new_session=True,
            env={**os.environ, EVENT_FILE: events.name}) as process:
            try:
                while True:
                    code = stop(process, interrupted) if interrupted else process.poll()
                    current = get_processes(process.pid) if code is None else []
                    now = time.monotonic()
                    rows = process_metrics(current, previous, now - previous_at)
                    cores = [row["cpu_cores"] for row in rows if row["cpu_cores"] is not None]
                    cpu = sum(cores) if cores else None
                    rss = sum(row["rss_bytes"] for row in rows)
                    peak_cpu = max(peak_cpu, cpu or 0)
                    peak_rss = max(peak_rss, rss)
                    exit_code = 128 - code if code is not None and code < 0 else code
                    progress.read(events)
                    frame = {"state": "running" if code is None else "finished", "exit_code": exit_code,
                        "sampled_at": time.time(), "elapsed_seconds": now - started,
                        "interval_seconds": args.interval, "cpu_cores": cpu, "rss_bytes": rss,
                        "peak_cpu_cores": peak_cpu, "peak_rss_bytes": peak_rss, "processes": rows,
                        "cgroup": group_metrics(sample_group(group), baseline, limits),
                        "progress": progress.snapshot(now, running=code is None)}
                    publish(status, frame)
                    if args.json or sys.stdout.isatty() or exit_code is not None:
                        draw(frame, args.json)
                    if exit_code is not None:
                        return exit_code
                    previous, previous_at = current, now
                    try:
                        process.wait(timeout=args.interval)
                    except subprocess.TimeoutExpired:
                        pass
            finally:
                if process.poll() is None:
                    stop(process, signal.SIGTERM)
    finally:
        for sig, handler in handlers.items():
            signal.signal(sig, handler)


def watch(args: argparse.Namespace) -> int:
    previous = None
    print(f"Watching {args.status}; start a benchmark with `benchmark_monitor run`.", file=sys.stderr)
    while True:
        try:
            snapshot = args.status.read_text()
        except FileNotFoundError:
            snapshot = None
        if snapshot is not None and (snapshot != previous or sys.stdout.isatty() and not args.json):
            draw(json.loads(snapshot), args.json)
        previous = snapshot
        time.sleep(args.interval)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    runner = commands.add_parser("run", help="launch a benchmark and publish samples")
    runner.add_argument("command", nargs=argparse.REMAINDER, help="benchmark command after --")
    watcher = commands.add_parser("watch", help="follow samples from a second terminal")
    for command in (runner, watcher):
        command.add_argument("--status", type=Path, default=DEFAULT_STATUS, help=f"snapshot file (default: {DEFAULT_STATUS})")
        command.add_argument("--interval", type=float, default=1, help="seconds between updates (default: 1)")
        command.add_argument("--json", action="store_true", help="emit one JSON object per sample")
    args = parser.parse_args()
    if not math.isfinite(args.interval) or not 0.1 <= args.interval <= 5:
        parser.error("--interval must be between 0.1 and 5 seconds")
    if args.action == "run":
        if args.command[:1] == ["--"]:
            args.command.pop(0)
        if not args.command:
            parser.error("run requires a command after --")
    try:
        if args.action == "watch":
            return watch(args)
        if not sys.platform.startswith("linux"):
            parser.error("run requires Linux /proc")
        return run(args)
    except KeyboardInterrupt:
        return 130
    except (OSError, ValueError) as error:
        print(f"Benchmark monitor: {error}", file=sys.stderr)
        return 127 if isinstance(error, FileNotFoundError) else 1


if __name__ == "__main__":
    raise SystemExit(main())
