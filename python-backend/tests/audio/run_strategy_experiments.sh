#!/bin/sh
# Run from python-backend inside a two-CPU / 4-GiB cgroup, not alongside other benchmarks.
set -eu
out=.benchmark-data/strategy
mkdir -p "$out"
uv run --offline python - <<'PY'
import hashlib
import json
import os
import platform
import subprocess
from datetime import datetime, timezone
from pathlib import Path

folder = Path('.benchmark-data')
cases = json.loads((folder / 'cases.json').read_text())
screening = [case for case in cases if case['audio'] in {'quiet-10m.m4a', 'noisy-10m.m4a'}]
if len(screening) != 2:
    raise ValueError('Prepare both 10-minute fixtures first')
(folder / 'screening-cases.json').write_text(json.dumps(screening))
root = Path('/sys/fs/cgroup') / Path('/proc/self/cgroup').read_text().strip().split(':')[-1].lstrip('/')
assets = [folder / 'whisper/v1.9.6.tar.gz', folder / 'whisper/build/bin/whisper-cli',
    folder / 'whisper/ggml-tiny.en-q5_1.bin', folder / 'whisper/ggml-base.en-q5_1.bin']
metadata = {'started_at': datetime.now(timezone.utc).isoformat(), 'cpu_affinity': sorted(os.sched_getaffinity(0)),
    'memory_max': (root / 'memory.max').read_text().strip(),
    'swap_max': (root / 'memory.swap.max').read_text().strip(),
    'revision': subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip(),
    'working_tree_dirty': bool(subprocess.check_output(['git', 'status', '--porcelain'], text=True)),
    'python': platform.python_version(), 'whisper_version': '1.9.6',
    'whisper_build_flags': ['Release', 'GGML_NATIVE=OFF', 'GGML_OPENMP=OFF', 'CPU only'],
    'assets_sha256': {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in assets},
    'fixture_sha256': {case['audio']: hashlib.sha256((folder / case['audio']).read_bytes()).hexdigest() for case in screening}}
(folder / 'strategy/environment.json').write_text(json.dumps(metadata, indent=2) + '\n')
PY

# Single-run screening first; repeat and validate long cases only for surviving candidates.
for spec in 'whole30 0 30' 'whole120 0 120' 'upload120 120 30'; do
    set -- $spec
    uv run --offline python -m tests.audio.benchmark_strategy --backend vosk \
        --manifest .benchmark-data/screening-cases.json --upload-seconds "$2" --recognition-seconds "$3" \
        --output "$out/vosk-$1.json"
done
for model in tiny.en base.en; do
    for window in 30 120; do
        uv run --offline python -m tests.audio.benchmark_strategy --backend whisper \
            --manifest .benchmark-data/screening-cases.json --recognition-seconds "$window" \
            --binary .benchmark-data/whisper/build/bin/whisper-cli \
            --model ".benchmark-data/whisper/ggml-${model}-q5_1.bin" --threads 2 \
            --output "$out/whisper-${model}-${window}.json"
    done
done

uv run --offline python - <<'PY'
import json
from pathlib import Path
root = Path('/sys/fs/cgroup') / Path('/proc/self/cgroup').read_text().strip().split(':')[-1].lstrip('/')
report = {'peak_bytes': int((root / 'memory.peak').read_text()),
    'memory_events': dict(line.split() for line in (root / 'memory.events').read_text().splitlines())}
Path('.benchmark-data/strategy/resources.json').write_text(json.dumps(report, indent=2) + '\n')
PY
