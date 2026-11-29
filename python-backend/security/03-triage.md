# Stage 3 — triage

Date: 2026-11-12. Read `CLAUDE.md`, `security/CHAIN.md`, both stage reports (including `02-attack-edge.md`), all seven security check modules and their harness; applied VibeSec. Re-verified every Stage 2 FAIL against the implementation and relevant installed authentication libraries. This stage is source verification, not a fresh execution of Stage 2. No product/test changes, commits, Compose operations, application-data access, `.env` reads or Gemini calls.

## Disposition

All 14 failing methods / 15 failing cases have an underlying implementation or deployment gap. None warrants claiming proven account takeover, resource exhaustion or production interception. S-03/S-07 assertions encode proposed policies, S-09 is conditional deployment hardening, and several tests need adaptation to validate the recommended fixes. The three NUL cases are one low-severity validation issue, T-01. S-10 remains a low-severity static hardening observation, outside Stage 2's mandatory reproduction scope.

**Handoff correction:** `tests/run_all.sh:5` uses `tests/*/check_*.py`; it already discovers every security module. The earlier reports' claim that these checks are separate from the full runner is false. With these files present, the full runner encounters intentionally failing tests and exits early. No runner change was made here.

## Confirmed issues and smallest complete fixes

### S-01 — high — spoofable authentication throttling

**Root cause/evidence:** `auth-service/index.ts:13` forwards the raw request; `auth-service/auth.ts:20` supplies no authoritative client address. Installed `@better-auth/core/dist/utils/ip.mjs` accepts a single client-supplied forwarded address, and the limiter keys by that address plus path. Compose directly exposes port 3000. The fixed-address control establishes that throttling works; rotating the header bypasses it. This proves throttle evasion, not successful login or password compromise.

**Smallest fix:** In `auth-service/index.ts`, replace incoming forwarded-IP headers with the Bun server's actual socket peer before calling Hono/Better Auth; configure `auth.ts` to consume only that authoritative header. Alternatively, require an exclusive proxy that replaces it and remove direct exposure in `compose.yaml`.

**Check:** `check_findings_auth.AuthFindings.test_s01_forwarded_rate_buckets`; adapt it to traverse the real sanitizing entrypoint with a fixed peer and changing headers. Its hard-coded context currently bypasses any application fix and will otherwise remain red. Test distinct legitimate peers separately; disabling IP tracking or sharing one bucket is not a complete fix.

### S-02 — high — unbounded decoded audio and execution

**Root cause/evidence:** `services/audio/chunking.py:48` captures complete PCM stdout without timeout or output budget; `normalize_audio` retains it across two passes. `services/audio/encoding.py:20` also lacks timeout. The worker processes user uploads; compressed file size does not bound decoded duration. The stub accurately proves missing invocation limits, though it does not measure an actual OOM.

**Smallest fix:** Bound decoded duration/bytes and subprocess time in `services/audio/chunking.py`, rejecting overlong audio rather than silently truncating it; use a bounded sentinel beyond the supported duration to detect overflow. Add an encoding timeout in `services/audio/encoding.py` and a shared supported-duration setting in `settings.py`.

**Check:** `check_findings_resources.ResourceFindings.test_s02_decoder_budget` turns green for explicit invocation budgets. Extend coverage to overflow rejection, timeout containment and encoding; the current flag-presence check alone cannot establish safe placement or prevent silent truncation. Document the limit in `API.md` and preserve existing audio calibration.

### S-03 — medium — missing aggregate admission and retention limits

**Root cause/evidence:** `api/ask/add.py` immediately calls `ask_notes`, which embeds before checking sources (`services/notes/ask.py:21`). `services/papers/add.py` creates fresh rows on every call; `services/jobs/delete.py` excludes all paper jobs from expiry. No aggregate admission policy appears in these paths or `main.py`. The 101-request tests prove that burst is admitted, not that 101 is an agreed limit.

**Smallest fix:** Add atomic per-student admission before paid calls/registrations, backed by shared persistence so concurrent API processes cannot evade it; reserve bounded pending/storage capacity when creating paper jobs. Expire abandoned paper uploads and release reservations through maintenance while preserving the intentional retained-record policy for processed papers.

**Checks:** `RuntimeFindings.test_s03_paid_work_admission` and `test_s03_paper_admission` in `check_findings_runtime`; derive their request counts from the chosen limits and assert no provider call/row insertion after rejection. Add concurrent admission and reservation-release checks. An empty-source shortcut saves money but does not fix repeated sourced asks or storage growth. Update `API.md`; persistence changes require Alembic and corresponding fixtures.

### S-04 — medium — segment admission does not close at finish

**Root cause/evidence:** `api/transcripts/add.py` checks ownership, then `services/jobs/add.py:add_segment` inserts without locking/checking the transcript's finish state. `services/notes/finish.py` locks that row only on finish/queue paths, and only failed text jobs are requeued. The sequential test shortcuts audio decoding, but its calls reproduce the real completion writes: text changes after notes are done. The race is also feasible because admission ignores that lock.

**Smallest fix:** In `services/jobs/add.py`, acquire the same transcript row lock and reject new sequence numbers after `finished_at` is set, in the insertion transaction; preserve idempotent access to already registered sequences. Map closure to 409 in `api/transcripts/add.py` and document it in `API.md`.

**Checks:** `RuntimeFindings.test_s04_late_segment` and `test_s04_finish_admission_race` turn green; preserve `Lifecycle.test_duplicate_and_racing_segments` and `test_finish_twice_and_racing`. Replace probabilistic race coverage with controlled transaction ordering for a durable regression check. A route-only finish check leaves the race open.

### S-05 — medium — stale workers have no attempt fencing

**Root cause/evidence:** `services/jobs/update.py:claim_job` increments attempts but omits them from its return value; completion and `fail_job` filter only by ID. Requeue does not stop the original worker. Stage 2 correctly models an old exception arriving after a newer completion. The same omission reaches `workers/text.py`, `services/notes/update.py`, `services/papers/update.py` and audio object publication.

**Smallest fix:** Return the existing attempt counter from `claim_job` and pass it through all three worker handlers; lock/check `(id, attempts, status=processing)` before every derived-data/status mutation in the same transaction. Publish audio objects under attempt-specific keys and expose only the winning attempt; stale attempts must not overwrite winner objects or delete its inputs.

**Check:** `RuntimeFindings.test_s05_stale_attempt_failure`, adapted to pass each returned attempt, turns green. Extend to stale completion for audio/text/papers and object writes/deletion; update existing callers and fixtures for the required token. Merely refusing to fail a done job fixes this assertion but leaves stale writes during a newer processing attempt. Heartbeats alone are not fencing.

### S-06 — medium — accepted bytes remain mutable

**Root cause/evidence:** `services/storage/s3.py:presign_upload` grants a reusable exact-key POST. `api/jobs/update.py` checks only existence and queues that key. Workers later read the same key; papers retain it as the record. The real multipart replay establishes replacement after confirmation. This is uploader-controlled integrity loss, with shared paper records affected; it is not an arbitrary-key or private-data access bug.

**Smallest fix:** At confirmation, serialize the transition and copy the uploaded object to a fresh server-only accepted key before publishing that key in the job; workers and retained paper references must use the accepted key. Keep upload staging keys separate and expire them after policy expiry so replay cannot leave permanent orphan objects (`services/storage/{s3,keys}.py`, `services/jobs/update.py`, `api/jobs/update.py`, paper metadata/cleanup).

**Check:** Adapt `StorageFindings.test_s06_replay_after_confirmation` to read the accepted job object and verify workers/retained records use it. The current test reads the original form key, which may legitimately remain writable as staging after this fix. Check racing confirms preserve one accepted snapshot. Shortening URL lifetime alone cannot make the form one-use; accepting an atomic copy snapshot avoids a separate stat/read race defining the accepted bytes.

### S-07 — medium — request parsing and shared lists lack bounds

**Root cause/evidence:** `main.py` has no body-size guard; request models allow ignored extra fields, so the million-character extra field is parsed and accepted. `api/units/get.py` declares no pagination and `services/units/get.py` fetches all rows. The tests correctly report current behavior, but neither the 1 MB threshold nor `limit=10` is an existing documented contract.

**Smallest fix:** Enforce a request-byte limit before JSON parsing in `main.py`, counting received chunks as well as checking Content-Length; bound unit creation strings. Add bounded default/max `limit` and `offset` through `api/units/get.py` to SQL in `services/units/get.py`; document body limits and pagination in `API.md` and update clients/fixtures expecting the whole collection.

**Checks:** `RuntimeFindings.test_s07_oversized_unknown_field` and `test_s07_units_pagination` turn green once thresholds are aligned with the declared policy. Add missing/lying Content-Length and default/max page cases. Forbidding extras or rejecting long fields after parsing alone does not establish a memory bound; unit creation also needs the aggregate controls in S-03.

### S-08 — medium — removed signing keys cached indefinitely

**Root cause/evidence:** `services/auth/verify.py:19` enables `cache_keys=True`. Installed PyJWT wraps `get_signing_key` in an LRU without TTL; the one-hour lifetime only covers the JWKS set. The test refreshes that set with a different key yet successfully verifies a fresh old-key token. It faithfully exercises the configured verifier, with no real key or network involved. Exploitation requires a compromised removed private key and a process that previously cached its public key.

**Smallest fix:** Remove `cache_keys=True` in `services/auth/verify.py`, retaining the bounded JWKS-set cache. Establish the acceptable key-removal delay through its lifespan; restart/clear caches when responding to a key compromise if immediate revocation is needed.

**Check:** `AuthFindings.test_s08_removed_signing_key` turns green unchanged. Add a cache-expiry case if changing the lifespan. The one-line fix bounds trust duration; it does not promise instantaneous revocation before a set refresh.

### S-09 — medium, conditional — plaintext direct LAN deployment

**Root cause/evidence:** Checked-in `compose.yaml` publishes auth/API/object ports on all interfaces; the API/auth listeners are plaintext. This is explicitly a LAN development topology. The regex assertion establishes that source configuration, not the absence of an external VPN, TLS gateway or firewall, and not intercepted credentials.

**Smallest fix:** For deployments carrying real credentials/content, put auth, API and object access behind TLS, bind backend listeners to the private proxy path, and configure public URLs/secure storage transport consistently. Keep any deliberate HTTP development configuration explicitly separate from the deployment being checked.

**Check:** Replace `ResourceFindings.test_s09_direct_lan_transport` with validation of the supported protected deployment contract, including external object URLs and cookie behavior. A regex no longer matching a port string is not sufficient evidence. Drop the unconditional claim that this proves a production vulnerability; retain the conditional deployment risk.

### T-01 — low — NUL-containing unit text produces server errors

**Root cause/evidence:** `services/units/add.py:normalize_code` preserves NUL; `api/units/add.py` checks only lengths. Unit inserts and `services/transcripts/add.py` → `get_unit` pass NUL text to PostgreSQL, which cannot represent it in text fields. There is no controlled validation-error mapping. This explains all three Stage 2 failures without treating them as SQL injection or demonstrated broad denial of service.

**Smallest fix:** Reject NUL in unit codes/names and unit-filter inputs before database calls, using consistent validation across units, transcripts, papers, topics and ask; return controlled 400/422 errors without stripping NUL into a different identifier. Reuse the existing normalization path for code validation, with explicit error mapping at its callers.

**Checks:** `Inputs.test_nul_in_unit` (both subcases) and `test_nul_in_transcript_unit` turn green. Extend to paper creation/list, topic list and ask unit filters; these also pass text to DB predicates. Update API validation documentation and retain the Unicode round-trip check.

## False positives and evidence limits

- No underlying FAIL was discarded wholesale. Dropped interpretations: a fixed 101-request quota or 1 MB ceiling already exists; units currently promises pagination; S-09 proves production interception. These assertions are proposed acceptance contracts, not existing API compatibility tests.
- S-01's isolated limiter context and S-06's original-key assertion must change with the fixes above; otherwise a correct fix can still leave them red. S-02's invocation contract and S-09's source regex can also reject valid alternative protection or pass superficial changes.
- The stale-worker test proves status corruption only; broader stale data/object corruption follows from inspected unfenced paths and needs additional regression coverage. The finite race checks do not prove all interleavings safe.
- Preserve Stage 1's exclusions: shared papers/units/topics are intentional; no private IDOR, SQL injection, live prompt-injection exfiltration or enabled Dev bypass was demonstrated. S-10 remains low: use a non-root backend, restrict mounts and storage credentials in deployment, but no separate RCE was established.

## Ranked fix list

1. **S-01 (high):** establish authoritative peer identity for authentication throttling.
2. **S-02 (high):** cap decoded audio and processing time; reject overflow safely.
3. **S-08 (medium):** remove indefinite signing-key caching; small, independent fix with a deterministic check.
4. **S-05 (medium):** fence all stale-attempt writes, including object publication.
5. **S-06 (medium):** freeze accepted upload bytes and clean replayable staging objects.
6. **S-03 (medium):** establish atomic paid-work, pending-job and retained-storage admission limits.
7. **S-07 (medium):** bound parsing and paginate the shared unit collection.
8. **S-04 (medium):** serialize segment admission with transcript closure.
9. **S-09 (conditional medium):** protect real deployments with TLS/private backend paths; move to first priority if real credentials currently cross an untrusted plaintext network.
10. **T-01 (low):** reject NUL before database operations.
11. **S-10 (low, static):** reduce backend/container/storage privileges.

## Checks that should join `tests/run_all.sh`

They are **already discovered** by its glob; no explicit module additions are needed. Do not describe the current full runner as green or isolated from these findings.

- Retain `check_edge_lifecycle` (six reported passing methods) and `check_edge_workers` (five); retain all `check_edge_inputs` checks, fixing its two failing methods first.
- Retain `check_findings_auth` after S-01 entrypoint coverage is corrected and S-08 is fixed.
- Retain `check_findings_resources.test_s02_decoder_budget` with overflow/timeout checks. Move/replace its S-09 method as a deployment-specific contract, rather than failing intentional HTTP development configurations indiscriminately.
- Retain all seven `check_findings_runtime` methods after policy thresholds, lease-token calls and deterministic race coverage are aligned with the fixes.
- Retain `check_findings_storage` after its assertion follows accepted storage rather than mutable staging.
- Run each with the established `uv run --env-file .env python -m tests.security.<module>` workflow, then the full runner after fixes. The auth probe uses the repository-declared Bun runtime. Preserve throwaway DB/bucket helpers and Gemini mocks; add meaningful parallel-admission, stale-write and byte-limit regressions alongside the fixes.

Skipped: fresh test runs, product fixes, live exploitation and external deployment verification. Remaining risk: confirmed gaps are unfixed, and the full test runner already includes intentionally failing security checks.
