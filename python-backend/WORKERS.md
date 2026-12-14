# Worker allocation

Workers default to **mixed** handlers (audio, then paper, then notes), with at most **two processes** by default. Previously the launcher used every host CPU, even inside a CPU-limited container. The default cap bounds model copies and CPU contention; it is not a hard per-worker memory guarantee.

Configure the worker service through its environment (`.env` in local Compose):

```ini
WORKER_MODE=mixed
WORKER_PROCESSES=2
```

- `WORKER_PROCESSES`: positive integer, no greater than the effective available CPUs. Defaults to `min(2, available CPUs)`.
- Available CPUs are the minimum of process affinity and Linux cgroup v2 CPU quotas, including ancestor quotas. Fractional quotas round down, with a minimum of one worker. On systems without cgroup v2, affinity/host CPU count is the fallback.
- `WORKER_MODE=split`: reserve one process for paper/notes and use the others for audio. Requires at least two available CPUs and two processes. There is no automatic oversubscription to enable split on a single CPU.
- `WORKER_MODE=mixed`: every process handles all job kinds, preserving the existing scheduling policy.

Use `WORKER_MODE=split` when non-audio responsiveness matters more than audio backlog throughput. In the two-core experiment, paper/notes waits dropped from ~151 seconds to <1 second, while both audio jobs finished in 253 seconds instead of 154 seconds. This is **not** a 2× audio speedup. See `tests/audio/results/VERDICT.md`.

Audio-only workers do not require a Gemini API key. Non-audio workers do not load the Vosk model. All roles require storage/database configuration. Maintenance still runs with each worker; shared database transitions remain the synchronization boundary.

The launcher validates counts before spawning, uses fresh child processes, and stops the entire pool if any child exits so its deployment supervisor can restart it. SIGTERM and Ctrl+C stop the pool; Linux worker process groups include FFmpeg children, which are also terminated. Interrupted jobs remain subject to the existing stale-job retry mechanism, not graceful job completion.

Set CPU and memory limits in the deployment as well. Worker counts do not isolate other host services, reserve RAM, or impose a hard 1-GiB child limit. For the agreed two-core/4-GiB acceptance test, use the benchmark cgroup limits and verify peak memory rather than inferring it from the count.

After changing `.env`, recreate the Compose workers so the new environment is applied:

```sh
docker compose --env-file .env up -d --force-recreate workers
```

## How the paper worker reads a PDF

The worker picks the input per upload (plan: [paper extraction routing](../docs/paper-extraction-routing.md)). `services/papers/detect.py` reads the PDF text layer with pypdf: a paper with text on at least `TEXT_PAGE_SHARE` (0.8) of its pages, at least `TEXT_MIN_CHARS` (200) characters per page and no more than `TEXT_MAX_PAGES` (30) pages is *digital*; anything else is treated as a scan.

| Detected | Sent to Gemini |
| --- | --- |
| Digital, `PAPER_TEXT_ENABLED=true` | The text layer |
| Scan, or the text path off (default) | The PDF inline |

The route taken, the detected route and the marks check (`passed`, `failed` or `unavailable`) are stored on the paper. The marks check compares the extracted marks with the totals printed in the PDF text and fires on any difference, higher or lower. It is `unavailable`, never a pass, when no total can be read (including scans, which have no layer). On a failed check the worker retries the same input once at temperature 0, then re-runs once on the PDF, and keeps and flags the result if it still fails. Roll out with `PAPER_TEXT_ENABLED` off first and compare the stored routes with real uploads.

### Local OCR, last resort

The OCR tier is off by default (`PAPER_OCR_ENABLED=false`). When it is on and Gemini errors on the chosen input, the worker parses the PDF locally with LiteParse (OCRia-nano 1.5, CPU only) once and sends that text. If OCR times out after 60 seconds, fails, or returns empty or oversized text, or Gemini fails again, the job fails. OCR is not tried first because on a photographed paper its reading order can shift marks (`2 + 3` became `5 + 5` in the pilot, see [paper-ocr-pilot.md](../docs/paper-ocr-pilot.md)). [Model card](https://huggingface.co/llamaindex/OCRia-nano)

From `python-backend/`, build the worker image and install the weights and ONNX Runtime into the Compose model volume. The download includes the model license. [Model license](https://huggingface.co/llamaindex/OCRia-nano/blob/main/LICENSE)

```sh
docker compose --env-file .env build workers
docker compose --env-file .env run --rm --no-deps workers lit models pull ocria-nano@1.5.0
```

To enable the tier, set `PAPER_OCR_ENABLED=true` in `.env`, then run `docker compose --env-file .env up -d --force-recreate workers`. The setting defaults to `false`.
