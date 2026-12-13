"""Human-readable terminal view for Rin benchmarks."""

import os
import shutil
import sys
import textwrap
import time
from pathlib import Path

HISTORY_SIZE = 40
MIB = 1024**2
COLORS = {"title": "1;96", "success": "1;92", "warning": "1;93", "error": "1;91",
    "cpu": "96", "memory": "95", "stage": "94"}


def mib(value: int | None) -> str:
    return "Not measured" if value is None else f"{value / MIB:,.1f} MiB"


def clean(value: str) -> str:
    return "".join(char if char.isprintable() else "?" for char in value)


def trend(values: list[float | int | None], peak: float, width: int, unicode: bool) -> str:
    levels = "▁▂▃▄▅▆▇█" if unicode else "_.,-~=+#"
    return "".join(
        ("·" if unicode else "?") if value is None else levels[min(7, max(0, int(8 * value / peak)))]
        for value in values[-width:]
    )


def render_dashboard(frame: dict, log_path: Path, *, width: int, color: bool, unicode: bool) -> str:
    lines: list[str] = []
    width = max(20, width)
    indent = "  "

    def line(text: str = "", tone: str | None = None, inset: str = "") -> None:
        folded = textwrap.wrap(clean(text), width=width, initial_indent=inset, subsequent_indent=inset)
        if color and tone:
            folded = [f"\033[{COLORS[tone]}m{row}\033[0m" for row in folded]
        lines.extend(folded or [""])

    def heading(text: str) -> None:
        line()
        line(text, "title")

    running = frame["state"] == "running"
    code = frame["exit_code"]
    elapsed = frame["elapsed_seconds"]
    if running:
        state, tone = "Running", "title"
    elif code == 0:
        state, tone = "Completed successfully", "success"
    else:
        state, tone = f"Failed (exit code {code})", "error"
    line("RIN / Benchmark", "title")
    line(f"{state}  |  {elapsed:.1f}s elapsed", tone)
    if running and time.time() - frame["sampled_at"] > 3 * frame["interval_seconds"] + 1:
        line("No recent updates. The monitor may have stopped.", "warning")

    progress = frame.get("progress", {})
    if label := progress.get("label"):
        line(label)
    if active := progress.get("active"):
        line(f"Now: {active['name']} ({active['seconds']:.1f}s)")

    heading("Benchmark CPU and memory")
    rows = frame["processes"]
    group = frame["cgroup"]
    affinity, quota = group["affinity_cpus"], group["cpu_quota_cores"]
    capacity = min(affinity, quota) if quota is not None else affinity
    cpu, peak_cpu = frame["cpu_cores"], frame["peak_cpu_cores"]
    peak_rss = frame["peak_rss_bytes"]
    history = frame.get("resource_history", [])
    has_cpu = cpu is not None or peak_cpu > 0 or any(sample[0] is not None for sample in history)
    cpu_peak = f"{peak_cpu:.2f} cores" if has_cpu else "not measured"
    if has_cpu and capacity:
        share = peak_cpu / capacity
        percent = "<1%" if 0 < share < 0.01 else f"{share:.0%}"
        cpu_peak += f" ({percent} of available CPU)"
    cpu_now = "waiting for a reading" if cpu is None else f"{cpu:.2f} cores"
    ram_now = mib(frame["rss_bytes"] if rows else None)
    line(f"CPU     {cpu_now} now / peak {cpu_peak}" if running else f"CPU     Peak {cpu_peak}", "cpu", indent)
    if running and cpu is not None and capacity and cpu >= 0.9 * capacity:
        line("CPU is near its limit in this sample.", "warning", indent)
    line(f"Memory  {ram_now} now / peak {mib(peak_rss or None)}" if running else
        f"Memory  Peak {mib(peak_rss or None)}", "memory", indent)

    if len(history) >= 2 and any(value is not None for sample in history for value in sample):
        chart_width = min(HISTORY_SIZE, width - len(indent) - 8, len(history))
        line(f"Last {chart_width} samples: older to newer, scaled to each run peak", inset=indent)
        if has_cpu:
            line("CPU     " + trend([sample[0] for sample in history], peak_cpu or 1, chart_width, unicode), "cpu", indent)
        if peak_rss:
            line("Memory  " + trend([sample[1] for sample in history], peak_rss, chart_width, unicode), "memory", indent)
        if any(None in sample for sample in history[-chart_width:]):
            gap = "·" if unicode else "?"
            line(f"{gap} = no reading", inset=indent)
    elif not has_cpu and not peak_rss and not running:
        line("This run ended before resource use could be sampled.", inset=indent)

    if totals := progress.get("phase_totals_seconds"):
        heading("Completed stages (longest first)")
        ranked = sorted(totals.items(), key=lambda item: item[1], reverse=True)
        longest = ranked[0][1]
        bar_width = min(20, width - 12)
        filled, empty = ("█", "░") if unicode else ("#", ".")
        for name, seconds in ranked:
            count = min(bar_width, max(1, round(bar_width * seconds / longest))) if seconds > 0 and longest > 0 else 0
            line(f"{name}  {seconds:.2f}s", inset=indent)
            line(filled * count + empty * (bar_width - count), "stage", indent)

    if jobs := progress.get("jobs"):
        heading("Queue activity")
        for job in jobs:
            kind = "Notes" if job["kind"] == "text" else job["kind"].capitalize()
            wait = job["queue_seconds"]
            wait_text = "not measured" if wait is None else f"{wait:.2f}s"
            job_tone = {"queued": "warning", "done": "success", "failed": "error"}.get(job["status"])
            line(f"{kind}: {job['status']}  |  Wait: {wait_text}  |  Elapsed: {job['elapsed_seconds']:.2f}s",
                job_tone, indent)

    if rows:
        heading(f"Active processes ({len(rows)}, highest CPU first)")
        for row in rows[:15]:
            cores = row["cpu_cores"]
            usage = "CPU pending" if cores is None else f"{cores:.2f} cores"
            line(f"{row['name']} ({row['pid']})  |  {usage}  |  {mib(row['rss_bytes'])}", inset=indent)
        if len(rows) > 15:
            line(f"{len(rows) - 15} more (use --json to see all)", inset=indent)

    heading("Launch limits and shared usage")
    quota_text = "No CPU quota detected" if quota is None else f"CPU quota: {quota:g} cores"
    line(f"CPUs available to the process: {affinity}  |  {quota_text}", inset=indent)
    limit = group["memory_limit_bytes"]
    limit_text = "no limit detected" if limit is None else f"limit {mib(limit)}"
    line(f"Group memory: {mib(group['memory_bytes'])} ({limit_text}; may include other workloads)", inset=indent)
    throttled, kills = group["throttled_periods"], group["oom_kills"]
    throttled_text = "not measured" if throttled is None else str(throttled)
    kills_text = "not measured" if kills is None else str(kills)
    line(f"CPU throttling periods: {throttled_text}  |  Out-of-memory kills: {kills_text}",
        "error" if kills else "warning" if throttled else None, indent)
    if not running:
        line()
        line(f"Benchmark log: {log_path}")
    return "\n".join(lines)


def draw_dashboard(frame: dict, status: Path) -> None:
    interactive = sys.stdout.isatty() and os.environ.get("TERM") != "dumb"
    color = interactive and not os.environ.get("NO_COLOR")
    unicode = interactive and (sys.stdout.encoding or "").lower() in {"utf-8", "utf8"}
    size = shutil.get_terminal_size((88, 24))
    dashboard = render_dashboard(frame, status.with_suffix(status.suffix + ".log"),
        width=size.columns, color=color, unicode=unicode)
    # Keep the live header visible in short terminals; leave the final report scrollable.
    lines = dashboard.splitlines()
    if interactive and frame["state"] == "running" and 4 <= size.lines <= len(lines):
        dashboard = "\n".join([*lines[:size.lines - 2], "Resize for more details"[:size.columns]])
    if interactive:
        # Clear each row so shorter text does not leave pieces of the shell prompt behind.
        dashboard = "\033[H" + "\033[K\n".join(dashboard.split("\n")) + "\033[J"
    print(dashboard, flush=True)
