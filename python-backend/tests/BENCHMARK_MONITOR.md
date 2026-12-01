# Rin benchmark monitor

From `python-backend/` on the Linux host running the benchmark, open a second terminal:

```sh
uv run --offline python -m tests.benchmark_monitor watch
```

Leave it open. It follows the latest run, including runs started after `watch`. Starting or stopping the watcher does not affect the benchmark.

In the first terminal, prefix the benchmark command with `run --`:

```sh
uv run --offline python -m tests.benchmark_monitor run -- \
  uv run --offline python -m tests.audio.benchmark \
  --manifest .benchmark-data/cases.json --runs 1 --output .benchmark-data/observed.json
```

This also works with `tests.audio.benchmark_decoder`, `tests.audio.benchmark_strategy`, `tests.jobs.benchmark_mixed`, and the sequential experiment scripts. Keep `.env` and other arguments on the inner command as usual. When using `taskset` or `systemd-run`, put them **outside** the monitor so it can see the launch limits and keep the benchmark inside its scope. For example:

```sh
systemd-run --user --wait --pipe --working-directory="$PWD" \
  -p MemoryMax=4G -p MemorySwapMax=0 \
  taskset -c 0,2 uv run --offline python -m tests.benchmark_monitor run -- \
  sh tests/audio/run_strategy_experiments.sh
```

Pick two distinct physical cores on your machine. The model and audio fixtures are still required; see [audio benchmark setup](audio/BENCHMARK.md) and [strategy setup](audio/STRATEGY.md).

## Reading the dashboard

- **Processes:** PIDs, parent PIDs, state, thread count, interval CPU usage (in cores), and RSS for the launched Linux process session. Sampled peaks can miss short-lived FFmpeg children; summed RSS can double-count shared pages. Separately started Docker services are not included.
- **Limits:** launch affinity plus the lowest ancestor cgroup v2 CPU and memory limits. Usage, throttled periods, and OOM deltas refer to the launch cgroup and can include unrelated workloads if it is shared. `–` means no available reading, not zero. A near-limit CPU indication is a clue, not proof of a bottleneck.
- **Stages:** elapsed time for the current stage plus measured, completed stage totals across the invocation, slowest first. Arbitrary wrapped commands have process metrics but no stage breakdown. Use benchmark reports for formal comparisons; keep monitor settings consistent, or run final acceptance measurements unmonitored to avoid sampling overhead.
- **Queue test:** live elapsed time and queue wait for audio, paper, and notes jobs. A queued job's wait grows until claimed; then it shows the measured wait before claim. Gemini is stubbed. The strategy benchmark's upload replay is simulated, not a live queue test.

The default snapshot and raw command output are `.benchmark-data/live.json` and `.benchmark-data/live.json.log`. Each run replaces the previous snapshot and log; benchmark-specific `--output` files are unchanged. Snapshots omit command arguments, fixture names, and transcript text; check raw logs before sharing them. Use `--status .benchmark-data/other.json` on both commands to choose a different snapshot. `--json` streams JSON Lines, and `--interval 0.25` samples more often on `run` at the cost of extra overhead. Ctrl-C in the run terminal cancels the benchmark; Ctrl-C in the watch terminal only closes the viewer.
