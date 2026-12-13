import os
from pathlib import Path


def cpu_limit() -> int:
    # Linux affinity and ancestor cgroup v2 quotas both constrain the process.
    available = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else (os.cpu_count() or 1)
    root = Path("/sys/fs/cgroup")
    try:
        line = next(line for line in Path("/proc/self/cgroup").read_text().splitlines() if line.startswith("0::"))
        group = root / line.split("::", 1)[1].lstrip("/")
        while group.is_relative_to(root):
            quota_file = group / "cpu.max"
            if quota_file.is_file():
                quota, period = quota_file.read_text().split()
                if quota != "max":
                    available = min(available, max(1, int(quota) // int(period)))
            if group == root:
                break
            group = group.parent
    except (OSError, StopIteration):
        pass  # Non-Linux / cgroup v1: affinity remains the fallback.
    return max(1, available)


def worker_roles() -> list[str]:
    mode = os.environ.get("WORKER_MODE", "mixed")
    if mode not in {"mixed", "split"}:
        raise ValueError("WORKER_MODE must be mixed or split")
    limit = cpu_limit()
    count = int(os.environ.get("WORKER_PROCESSES", str(min(2, limit))))
    if not 1 <= count <= limit:
        raise ValueError(f"WORKER_PROCESSES must be between 1 and the available CPU count ({limit})")
    if mode == "mixed":
        return ["mixed"] * count
    if count < 2:
        raise ValueError("WORKER_MODE=split requires at least two available CPUs and worker processes")
    return ["audio"] * (count - 1) + ["non-audio"]
