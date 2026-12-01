"""Linux process and cgroup sampling for the benchmark dashboard."""

import os
from dataclasses import asdict, dataclass
from pathlib import Path

PROC = Path("/proc")
CGROUP = Path("/sys/fs/cgroup")


@dataclass(frozen=True)
class Process:
    pid: int
    parent: int
    session: int
    name: str
    state: str
    start_ticks: int
    cpu_ticks: int
    threads: int
    rss_pages: int

    @property
    def identity(self) -> tuple[int, int]:
        return self.pid, self.start_ticks


def parse_stat(line: str) -> Process:
    pid, _, rest = line.partition(" (")
    name, _, tail = rest.rpartition(") ")
    fields = tail.split()
    return Process(int(pid), int(fields[1]), int(fields[3]), name, fields[0], int(fields[19]),
        int(fields[11]) + int(fields[12]), int(fields[17]), max(0, int(fields[21])))


def get_processes(session: int) -> list[Process]:
    processes = []
    for entry in PROC.iterdir():
        if not entry.name.isdecimal():
            continue
        try:
            process = parse_stat((entry / "stat").read_text(errors="replace"))
        except (OSError, ValueError, IndexError):
            continue  # Short-lived children can disappear between listing and reading.
        if process.session == session:
            processes.append(process)
    return processes


def process_metrics(current: list[Process], previous: list[Process], elapsed: float) -> list[dict]:
    before = {proc.identity: proc.cpu_ticks for proc in previous}
    ticks = os.sysconf("SC_CLK_TCK")
    page_size = os.sysconf("SC_PAGE_SIZE")
    rows = []
    for proc in current:
        old_ticks = before.get(proc.identity)
        cores = (proc.cpu_ticks - old_ticks) / ticks / elapsed if old_ticks is not None and elapsed > 0 else None
        rows.append({"pid": proc.pid, "parent": proc.parent, "name": proc.name, "state": proc.state,
            "threads": proc.threads, "rss_bytes": proc.rss_pages * page_size, "cpu_cores": cores})
    return sorted(rows, key=lambda row: (-(row["cpu_cores"] or 0), row["pid"]))


def read_value(path: Path) -> str | None:
    try:
        return path.read_text().strip()
    except OSError:
        return None


def read_counter(path: Path, key: str) -> int | None:
    data = read_value(path)
    if data is not None:
        return next((int(value) for name, value in map(str.split, data.splitlines()) if name == key), None)
    return None


def cgroup_path() -> Path | None:
    data = read_value(PROC / "self/cgroup") or ""
    return next((CGROUP / line[3:].lstrip("/") for line in data.splitlines() if line.startswith("0::")), None)


@dataclass(frozen=True)
class Limits:
    affinity_cpus: int
    cpu_quota_cores: float | None
    memory_limit_bytes: int | None


def get_limits(group: Path | None) -> Limits:
    affinity = len(os.sched_getaffinity(0))
    quotas = []
    memory_limits = []
    while group is not None and group.is_relative_to(CGROUP):
        cpu = read_value(group / "cpu.max")
        if cpu:
            quota, period = cpu.split()
            if quota != "max":
                quotas.append(int(quota) / int(period))
        memory = read_value(group / "memory.max")
        if memory and memory != "max":
            memory_limits.append(int(memory))
        group = group.parent
    return Limits(affinity, min(quotas, default=None), min(memory_limits, default=None))


@dataclass(frozen=True)
class GroupSample:
    memory_bytes: int | None = None
    throttled_periods: int | None = None
    oom_kills: int | None = None


def sample_group(group: Path | None) -> GroupSample:
    if group is None:
        return GroupSample()
    memory = read_value(group / "memory.current")
    return GroupSample(int(memory) if memory else None, read_counter(group / "cpu.stat", "nr_throttled"),
        read_counter(group / "memory.events", "oom_kill"))


def group_metrics(current: GroupSample, start: GroupSample, limits: Limits) -> dict:
    def difference(value: int | None, baseline: int | None) -> int | None:
        return max(0, value - baseline) if value is not None and baseline is not None else None

    return {**asdict(limits), "memory_bytes": current.memory_bytes,
        "throttled_periods": difference(current.throttled_periods, start.throttled_periods),
        "oom_kills": difference(current.oom_kills, start.oom_kills)}
