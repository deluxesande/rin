# Stage 1 — static security and edge-case scan

Date: 2026-11-12. Scope: Python API/services/workers, auth-service, Compose, Dockerfiles, and `../.github/workflows/backend.yml` (the workflow lives at the Git root, outside python-backend).

Read `CLAUDE.md`, `security/CHAIN.md`, and the VibeSec skill. No product code changes, commits, checkout/reset/stash, running Compose access, or Gemini calls. No `.env` values were read or copied. Findings below are static conclusions or explicitly conditional risks, not Stage 2 exploit confirmations.

## Tool results

- Package managers: Python uses `uv.lock`, documented uv commands and frozen CI installs; auth-service explicitly declares `bun@1.4.4` and has `bun.lock`.
- `uvx bandit -r . -x ./.venv,./tests -f json -o /tmp/rin-bandit.json`: completed, exit 1 for findings; 1,916 lines scanned, no scan errors. Four low/high-confidence warnings: B404 at `services/audio/chunking.py:3` and `services/audio/encoding.py:1`; B603 at `services/audio/chunking.py:52` and `services/audio/encoding.py:20`. These are subprocess review flags, not demonstrated shell injection: both calls use argument arrays, no shell, and generated file paths. Decoder resource limits remain a separate finding below.
- Dependency advisory results: see [00-deps.md](00-deps.md), supplied by the orchestrator: frozen-export pip-audit and auth-service bun audit report no known vulnerabilities. Independent runs had already completed before the orchestrator's instruction arrived and agreed; no further retries were made. Local pip-audit JSON covered 87 packages, zero vulnerabilities/skips; Bun reported 143 packages. No lockfiles were changed.
- Advisory scans do not establish safety of the application, container OS packages, or FFmpeg builds. No live penetration tests or full test suite were run at this stage.

## Findings

### S-01 — high — Auth rate-limit buckets are controlled by direct clients

**Locations:** `auth-service/auth.ts:20`, `auth-service/index.ts:13`, `compose.yaml:105`; installed implementation `auth-service/node_modules/@better-auth/core/dist/utils/ip.mjs:175` and `auth-service/node_modules/better-auth/dist/api/rate-limiter/index.mjs:237`.

**Attacker action:** Send repeated sign-in/sign-up requests directly to exposed port 3000, changing a single valid `X-Forwarded-For` address each time. This bypasses the intended per-IP throttle and permits password guessing/account-creation abuse.

**Evidence:** Rate limiting is enabled, but no trusted client-address adapter or header replacement is configured. Hono forwards the raw Request to Better Auth. The installed IP resolver accepts a single forwarded address with no trusted-proxy configuration; rate-limit keys are resolved IP plus path. Compose exposes auth directly, so there is no repository-configured proxy removing attacker headers. Requests without an IP share a fallback bucket, which also permits nuisance lockout of other headerless clients.

**Stage 2:** Exercise the real installed limiter in isolation with fixed versus changing forwarded addresses; assert that forged headers cannot obtain fresh buckets. Use disposable auth data if exercising complete sign-in endpoints.

### S-02 — high — Audio decoding has no duration, decoded-size, or execution-time bound

**Locations:** `services/audio/chunking.py:48`, `services/audio/chunking.py:63`, `services/audio/encoding.py:20`, `workers/audio.py:28`, `workers/__main__.py:38`.

**Attacker action:** Upload a highly compressed, very long recording under the 50 MiB upload cap, or media that takes excessive decoder time. Multiple such jobs can exhaust memory/CPU or occupy every worker.

**Evidence:** FFmpeg captures the entire decoded PCM in memory, with no timeout or duration/output cap. Noise measurement sorts per-frame values; further passes and chunk lists retain more audio. The byte cap bounds compressed input only. Workers run one process per CPU and Compose defines no resource bounds. Stale-job recovery changes database state; it does not interrupt the original subprocess. Python exception handling does not recover a process killed by OOM, and the parent joins children without replacing them.

**Stage 2:** Assert decoder invocation enforces a time/output or duration budget using a subprocess stub; use a small synthetic long-duration fixture, not a real exhaustion attack.

### S-03 — medium — Authenticated users can generate unbounded paid work and retained storage

**Locations:** `api/ask/add.py:29`, `services/notes/ask.py:19`, `api/papers/add.py:26`, `services/papers/add.py:12`, `services/jobs/delete.py:15`, `main.py:30`.

**Attacker action:** Repeatedly call `/ask`, or register/upload new papers, with one valid account. Consume provider quota, worker capacity, and disk/database space.

**Evidence:** No API request-rate, per-student job, storage, or provider-spend quota is present. Even an ask with no available sources embeds the question before checking sources. Each paper registration creates a fresh paper/job; abandoned and failed paper jobs are deliberately exempt from cleanup. Per-file size and per-transcript segment caps do not bound aggregate consumption. Better Auth throttling applies to the auth service, not FastAPI.

**Stage 2:** Mock Gemini and use throwaway persistence; submit repeated requests and assert a bounded admission policy. Do not incur provider charges or fill real storage.

### S-04 — medium — Late segments invalidate the meaning of completed notes

**Locations:** `api/transcripts/add.py:46`, `services/jobs/add.py:11`, `services/notes/finish.py:15`, `services/notes/finish.py:22`.

**Attacker/client action:** Finish a lecture, allow its notes job to complete, then register and complete another segment. A buggy or malicious client leaves notes inconsistent with transcript content while status still reports done.

**Evidence:** Segment admission verifies ownership but never checks `finished_at` or locks against finish. Notes admission explicitly assumes all segments were registered beforehand. Its conflict update only requeues a failed text job, so a completed notes job is never refreshed when late audio changes full_text and adds unembedded chunks. The same gap exists when finish and segment registration race.

**Stage 2:** Complete notes with a mocked model, submit a late segment, and assert rejection or consistent regenerated notes. Also race finish and admission in throwaway DBs.

### S-05 — medium — Stale workers can overwrite a newer attempt's result

**Locations:** `services/jobs/update.py:34`, `services/jobs/update.py:50`, `services/jobs/update.py:61`, `services/jobs/update.py:66`, `workers/audio.py:49`, `workers/text.py:22`, `services/papers/update.py:37`.

**Attacker/client action:** Submit slow work that lasts beyond the 15-minute stale interval. A second worker reclaims it while the first is still running; their completion/failure writes race.

**Evidence:** Claims increment attempts, but handlers receive no lease/attempt token. Completion and failure updates filter only by job ID. Requeue has no heartbeat or cancellation. Audio chunks have a `(job_id, idx)` primary key; the losing duplicate completion can fail insertion and subsequently set an already completed job to failed. Paper and text attempts can also overwrite derived data or status. The three-attempt ceiling does not fence an old worker.

**Stage 2:** Simulate two claims by aging claimed_at in a throwaway DB; finish the newer attempt and invoke the old failure/completion path. Assert completed data and status remain unchanged.

### S-06 — medium — Presigned uploads can overwrite an accepted object

**Locations:** `services/storage/s3.py:43`, `api/jobs/update.py:21`, `workers/paper.py:49`, `workers/audio.py:28`, `settings.py:42`.

**Attacker action:** Retain the original POST form, confirm the upload, and replay that form with different bytes before expiry. For papers, replace the retained original after extraction; for audio, race the worker's read or recreate an original after deletion.

**Evidence:** The policy binds bucket/key and size for 30 minutes, but it is reusable. Confirmation checks existence then queues the same mutable key. Workers read that key without an immutable version/hash binding. Revoking issuance of fresh forms after confirmation does not revoke an already issued form. A retained PDF can therefore cease to match its extracted questions. This is uploader-controlled integrity/storage abuse, not cross-user access to private audio.

**Stage 2:** In the throwaway bucket, replay a valid form after confirmation and verify whether accepted bytes remain immutable. Do not infer one-use semantics from the job status.

### S-07 — medium — FastAPI request bodies and the shared unit collection lack resource bounds

**Locations:** `main.py:30`, `api/transcripts/add.py:19`, `api/transcripts/add.py:23`, `api/units/add.py:15`, `services/units/get.py:9`.

**Attacker action:** Send oversized JSON fields/bodies or create many small shared units, then repeatedly fetch `/units`.

**Evidence:** FastAPI has no configured body-size middleware or repository proxy limit. Several request strings have no schema limit; unit lengths are checked only after body parsing and normalization. Unknown JSON fields also consume parsing memory before validation. `/units` fetches and serializes the entire shared table, while every authenticated user may add entries. Other list routes do bound page size. Auth-service's 64 KiB body limit does not apply to FastAPI.

**Stage 2:** Use moderate oversized inputs and a small populated throwaway DB; assert controlled rejection and bounded pagination without attempting real memory exhaustion.

### S-08 — medium — Cached JWT signing keys outlive removal from JWKS

**Locations:** `services/auth/verify.py:19`; installed `.venv/lib/python3.13/site-packages/jwt/jwks_client.py:141`.

**Attacker action:** With a compromised old signing key, continue minting fresh tokens using its cached kid after the auth service removes that key.

**Evidence:** `cache_keys=True` wraps signing-key lookup in an LRU with no time expiration. The 3,600-second lifespan applies to the JWKS set, not cached individual keys. A cached kid bypasses refetch indefinitely until eviction/restart. Issuer/audience/expiration are checked, but possession of the compromised key allows choosing fresh valid claims. This requires key compromise/removal; normal rotation alone is not an exploit.

**Stage 2:** Use locally generated keys and an in-memory JWKS transport. Cache key A, remove it from the supplied JWKS and expire the set cache, then assert a fresh A-signed token is refused. No network or production signing material is necessary.

### S-09 — medium — Direct LAN deployment exposes credentials/content without transport protection

**Locations:** `compose.yaml:75`, `compose.yaml:105`, `compose.yaml:112`, `settings.py:41`, `auth-service/index.ts:18`.

**Attacker action:** A network observer/interceptor on the deployment path captures HTTP login credentials, bearer tokens or signed object links and replays them.

**Evidence:** The checked-in development topology publishes auth/API/object ports on all interfaces and provides no TLS termination. Storage defaults to HTTP; auth's Bun listener has no TLS configuration. Better Auth chooses Secure cookies from the configured base URL, so HTTP URLs also omit Secure. This is conditional on using the documented direct LAN HTTP topology, not a claim about unseen `.env`, firewalls, VPNs or external proxies. The DB and MinIO console are correctly bound to loopback.

**Stage 2:** Inspect the configured transport contract or test with isolated configuration; do not sniff traffic or read secrets. Record as a deployment condition if production is externally protected.

### S-10 — low — Backend process privileges amplify a future compromise

**Locations:** `docker/Dockerfile:3`, `docker/Dockerfile:15`, `compose.yaml:7`, `compose.yaml:17`, `compose.yaml:70`.

**Attacker action:** After a separate API/decoder code-execution flaw, modify the host-mounted project and read backend environment secrets; use the storage credentials with their broad scope.

**Evidence:** The Python image has no USER drop, Compose supplies a writable project bind mount and the whole env file, and the same S3 credentials configure MinIO root and backend clients. This is defense-in-depth exposure, not evidence of an existing RCE. The auth image does drop to USER bun. Docker build ignores exclude `.env`; no embedded secret was established.

## Reviewed controls and ruled-out suspicions

- **Ownership:** All API groups require current_student. Transcript, audio-job, chunk, finish and notes paths supply student IDs to ownership checks. `/ask` restricts private chunks by student and parent transcript before ranking. No static private-transcript IDOR was found. Lower-level optional-owner helpers are called without ownership only by internal code after route checks or by workers.
- **Shared resources:** `API.md:28` and `API.md:242` explicitly share papers, paper jobs, topics and units. Paper-job access/confirmation by another signed-in student is therefore not reported as IDOR. Topic hint aggregates are also documented shared output; raw private quotes are not returned by topic routes.
- **Dev bypass:** Default false in settings; Compose explicitly overrides it false for backend services. When deliberately enabled, any UUID can be impersonated. No claim is made that the deployed switch is enabled; host-side tests intentionally use it.
- **JWT:** Algorithm allowlist, issuer, audience and required sub/exp are present. Installed PyJWT has a 30-second unknown-kid refresh cooldown and lock, so random-kid per-request network amplification was not established. Its configured JWKS URL is server-owned; token jku cannot choose a destination. See S-08 for the separate successful-key cache issue.
- **Better Auth:** Enabled rate limits, fixed baseURL, default trusted origin derived from that URL, HttpOnly/SameSite=Lax cookies, and password lengths 8–128 were verified in installed code. Missing explicit cookie/password settings alone are not findings. Secure depends on HTTPS (S-09). The separate auth body limit is 64 KiB.
- **SQL:** Reviewed application SQL uses SQLAlchemy expressions or bound `:unit_id` in `services/topics/update.py`. Raw schema/migration statements and index expressions are static. No attacker-controlled SQL concatenation was found.
- **Uploads:** Server-generated keys and exact-key/size POST conditions prevent arbitrary key selection and oversize objects through that policy. No Content-Type condition is set; PDF workers additionally check size and `%PDF-`, while audio type relies on decoding. This is not proof of executable upload or shell injection; decoder/replay risks are S-02/S-06.
- **Prompt injection:** PDF, lecture and answer prompts explicitly mark sources untrusted. Paper output has bounded validated fields and 1–500 questions; hint quotes must occur in the referenced lecture chunk; topic assignments are resolved to existing IDs. Model output has no tools or unrestricted DB access, and private retrieval is filtered before generation. Semantic poisoning of shared paper content remains possible, but a successful instruction override or cross-student data leak was not proven. No live Gemini probes were performed. Markdown/answer strings remain untrusted downstream; no frontend renderer is in scope.
- **CI/secrets:** Workflow uses random ephemeral test credentials and a placeholder Gemini key; publication is main-push-only with package-write permission scoped to that job. No `pull_request_target` execution path was found. Docker ignores exclude `.env`. Floating action/image tags and OS-package vulnerabilities were not independently audited.

## Handoff

Stage 2 should prove or disprove S-01 through S-09 with safe isolated checks, treating S-08's compromise prerequisite and S-09's deployment condition explicitly. S-10 is a low-severity hardening observation. Use only the throwaway DB/bucket helpers and mock Gemini. Include the chain's malformed inputs, race cases, invalid/empty model output and deletion cases even when no Stage 1 finding covers them. Do not turn a mocked assertion into a claim of real-model prompt-injection success.

Skipped: fixes, full regression tests, live exploitation, frontend rendering review and container/OS scans. Remaining risk: static findings need Stage 2 validation; clean dependency advisories do not clear the application-level findings.
