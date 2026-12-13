# Rin benchmark monitor

From `python-backend/` on the Linux host running the benchmark, open a second terminal:

```sh
uv run --offline python -m tests.benchmark_monitor watch
```

Leave it open. It follows the latest run, including runs started after `watch`. Starting or stopping the watcher does not affect the benchmark.

In the first terminal, prefix your usual benchmark command with `run --`. To try the dashboard without needing any audio fixtures or services:

```sh
uv run --offline python -m tests.benchmark_monitor run -- python -c 'import time; time.sleep(5)'
```

For a real run, replace the command after `--` with your benchmark command, including its usual environment and arguments. If you use `taskset` or `systemd-run`, put them **outside** the monitor so it can see the launch limits and keep the benchmark inside its scope. From the repository root, add `--directory python-backend` after `uv run` for either command.

## Reading the dashboard

- **Status:** see whether the run is still going, completed, or failed, plus elapsed time and the active stage when the benchmark reports one. The final view shows where to find the command log.
- **CPU and memory:** cyan and purple charts show up to 40 recent samples, oldest on the left. Each chart scales to its own sampled run peak, not the machine's capacity. A dot (`?` in plain text) means no reading, not zero. Peaks may miss short-lived processes, memory can double-count shared pages, and Docker services started separately aren't included.
- **Stages:** bars compare total time spent in completed stages, longest first. Arbitrary wrapped commands have resource metrics but no stage breakdown. Use benchmark reports for formal comparisons; keep monitor settings consistent, or run final acceptance measurements unmonitored to avoid sampling overhead.
- **Launch limits and shared usage:** CPU availability and quota are listed separately. Group memory, throttling, and out-of-memory kills can include other workloads. A near-limit CPU warning is a clue, not proof of a bottleneck.
- **Queue activity:** shown when the benchmark publishes job progress. A queued job's wait grows until it is picked up; after that, the dashboard shows how long it waited before work started.

Colors are enabled in interactive terminals. Set `NO_COLOR=1` to turn them off, or redirect output for an ASCII report. Resize a short terminal to see more live details. The snapshot stores the recent samples so a watcher opened after the run can still show the charts.

The default snapshot and raw command output are `.benchmark-data/live.json` and `.benchmark-data/live.json.log`. Each run replaces the previous snapshot and log; benchmark-specific `--output` files are unchanged. Snapshots omit command arguments, fixture names, and transcript text; check raw logs before sharing them. Use `--status .benchmark-data/other.json` on both commands to choose a different snapshot. `--json` streams JSON Lines, and `--interval 0.25` samples more often on `run` at the cost of extra overhead. Ctrl-C in the run terminal cancels the benchmark; Ctrl-C in the watch terminal only closes the viewer.
