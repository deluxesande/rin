#!/bin/sh
# Run inside one 2-CPU/4-GiB systemd unit, after the standalone baseline and mixed test.
set -eu

uv run --offline python - <<'PY'
import hashlib
import json
import os
import platform
import subprocess
from datetime import datetime, timezone
from pathlib import Path
import settings

cgroup = Path('/sys/fs/cgroup') / Path('/proc/self/cgroup').read_text().strip().split(':')[-1].lstrip('/')
model = settings.MODEL_DIR / settings.VOSK_MODEL / 'conf/model.conf'
metadata = {
    'started_at': datetime.now(timezone.utc).isoformat(),
    'revision': subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip(),
    'working_tree_dirty': bool(subprocess.check_output(['git', 'status', '--porcelain'], text=True).strip()),
    'python': platform.python_version(), 'cpu_affinity': sorted(os.sched_getaffinity(0)),
    'memory_max': (cgroup / 'memory.max').read_text().strip(),
    'swap_max': (cgroup / 'memory.swap.max').read_text().strip(),
    'model': settings.VOSK_MODEL, 'model_config_sha256': hashlib.sha256(model.read_bytes()).hexdigest(),
    'ffmpeg': subprocess.check_output(['ffmpeg', '-version'], text=True).splitlines()[0],
    'fixture_sha256': {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in Path('.benchmark-data').glob('*10m.m4a')},
}
Path('.benchmark-data/experiment-environment.json').write_text(json.dumps(metadata, indent=2) + '\n')
cases = json.loads(Path('.benchmark-data/cases.json').read_text())
screening = [case for case in cases if case['audio'] in {'quiet-10m.m4a', 'noisy-10m.m4a'}]
if len(screening) != 2:
    raise ValueError('Prepare both 10-minute AMI fixtures before screening')
Path('.benchmark-data/screening-cases.json').write_text(json.dumps(screening, indent=2) + '\n')
PY

uv run --offline --env-file .env python -m tests.jobs.benchmark_mixed \
    --mode split --audio .benchmark-data/quiet-10m.m4a --output .benchmark-data/split-queue.json

# Paired control: same recordings, hardware and current benchmark implementation.
uv run --offline python -m tests.audio.benchmark \
    --manifest .benchmark-data/screening-cases.json --runs 3 --output .benchmark-data/decoder-control.json
uv run --offline python -m tests.audio.benchmark_decoder \
    --beam 8 --max-active 2000 --manifest .benchmark-data/screening-cases.json \
    --runs 3 --output .benchmark-data/decoder-beam8.json
uv run --offline python -m tests.audio.benchmark_decoder \
    --beam 6 --max-active 1000 --manifest .benchmark-data/screening-cases.json \
    --runs 3 --output .benchmark-data/decoder-beam6.json

uv run --offline python -m tests.audio.summarize_experiments
