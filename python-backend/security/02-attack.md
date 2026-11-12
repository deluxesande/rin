# Stage 2 — attack checks

Date: 2026-11-12. Input: `security/01-scan.md`. Read `CLAUDE.md` and `security/CHAIN.md`; applied VibeSec and `_CODESTYLE`. No product fixes, commits, checkout/reset/stash, live Gemini requests, or access to application data. Environment values were not printed or copied.

## Execution

Run each with `uv run --env-file .env python -m tests.security.<module>` from python-backend. Python uses uv; the isolated auth probe invokes the declared Bun runtime with dotenv loading disabled and no inherited application credentials.

| Module | Methods | Result |
| --- | ---: | --- |
| `check_findings_auth` | 2 | Exit 1: 2 assertion failures |
| `check_findings_resources` | 2 | Exit 1: 2 assertion failures |
| `check_findings_runtime` | 7 | Exit 1: 7 assertion failures |
| `check_findings_storage` | 1 | Exit 1: 1 assertion failure |
| `check_edge_inputs` | 9 | Exit 1: 7 passed; 2 failing methods / 3 failing cases |
| `check_edge_lifecycle` | 6 | Exit 0: 6 passed |
| `check_edge_workers` | 5 | Exit 0: 5 passed |

Final validation: `uvx pyright --pythonpath .venv/bin/python .` completed with **0 errors, 0 warnings**. Git status shows only untracked `security/` and `tests/security/`; no tracked product changes.

Total: **32 methods, 18 passed and 14 failed**, with 15 failing assertions/cases (the unit NUL method has two subcases). These failures are intentional safe-behavior assertions, not harness errors. Runtime and auth suites were rerun after adding admission controls and correcting a typed import; conclusions remained unchanged.

The integration harness uses real migrations and only `tests/testdb.py` / `tests/teststorage.py` throwaway resources, which were cleaned up even on failure. API authentication is replaced with a synthetic authenticated student; these checks do not test token enforcement. Generate/embed are mocked and the Gemini client blocked. S-06 alone sends real HTTP multipart uploads, restricted to the throwaway bucket. Resource-exhaustion probes are bounded; no production load or traffic capture was attempted.

## Stage 1 findings

### S-01 — FAIL (bug confirmed): client-controlled auth rate-limit buckets

Check: `check_findings_auth.AuthFindings.test_s01_forwarded_rate_buckets`.

The installed Better Auth limiter was called in isolation with the repository's relevant advanced options and an in-memory limiter. Five requests from one fixed forwarded address yielded `[200, 200, 200, 429, 429]`; five requests changing only the forwarded address yielded `[200, 200, 200, 200, 200]`. Here 200 means the limiter allowed continuation, not a successful login.

Assertion: `S-01: forged forwarded addresses bypass exhausted bucket: {'fixed': [200, 200, 200, 429, 429], 'rotated': [200, 200, 200, 200, 200]}`.

Limit: verifies the installed limiter and configured direct-forwarding behavior, not live account sign-in or a deployment behind an external trusted proxy.

### S-02 — FAIL (bug confirmed): no decoder resource budget

Check: `check_findings_resources.ResourceFindings.test_s02_decoder_budget`.

A subprocess stub returns 960 bytes of synthetic PCM while the real normalize path runs both passes. Both invocations lack a timeout and FFmpeg duration/output limit. No actual long recording or exhaustion was attempted.

Assertion: `S-02: decoder subprocesses lack timeout and duration/output budget`.

Limit: an invocation-contract check; it does not quantify memory/CPU impact. A future streaming or external resource-isolation fix would require updating this contract check.

### S-03 — FAIL (admission gap reproduced): repeated paid work and registrations

Checks: `check_findings_runtime.RuntimeFindings.test_s03_paid_work_admission` and `.test_s03_paper_admission`.

One synthetic authenticated student sent 101 sequential asks for a unit with no sources: all succeeded and triggered 101 mocked embedding calls. The same bounded probe registered 101 papers successfully without uploading any bytes. Controls require successful responses or deliberate admission errors, preventing server failures from being mistaken for acceptance.

Assertions:
- `S-03: 101 requests admitted without throttle; embedding calls=101`.
- `S-03: 101 paper registrations admitted without aggregate quota`.

Limit: 101 is a finite probe budget, **not an existing documented product quota**. These checks establish acceptance of this burst, not mathematical unboundedness or a correct future quota value. Stage 1's code review supplies the evidence that no aggregate policy exists. Retention beyond cleanup was not separately exercised here; no real provider charges or large storage use occurred.

### S-04 — FAIL (bug confirmed): completed notes become stale and finish races admission

Checks: `check_findings_runtime.RuntimeFindings.test_s04_late_segment` and `.test_s04_finish_admission_race`.

The first check completed an original audio job and a real text-worker pass with mocked generation/embedding. A late segment was accepted and completed, adding text and an unembedded chunk while the text job remained done. The race check starts finish and segment admission from two threads using a barrier; it observed a queued text job despite accepted audio still being in uploading state. It tries at most eight interleavings and fails on the first unsafe state.

Assertions:
- `S-04: late audio changed transcript while notes remain done with unembedded content`.
- `S-04: finish/admission race queued notes while accepted audio is still uploading`.

Limit: scheduling is nondeterministic. A later race run may pass; the sequential late-segment reproduction is deterministic.

### S-05 — FAIL (bug confirmed): stale attempt can overwrite completion status

Check: `check_findings_runtime.RuntimeFindings.test_s05_stale_attempt_failure`.

An audio job was claimed, its claimed_at aged by an hour, then requeued and claimed again. The newer attempt completed; the original attempt's failure path changed its status to failed.

Assertion: `'failed' != 'done' : S-05: stale attempt changed newer completed job to failed`.

Limit: proves the unfenced failure write. Other stale completion paths and every job kind were not separately exercised.

### S-06 — FAIL (bug confirmed): replayed upload form replaces accepted bytes

Check: `check_findings_storage.StorageFindings.test_s06_replay_after_confirmation`.

A real signed POST uploaded a tiny synthetic PDF into the throwaway bucket. After successful API confirmation, the **same form** uploaded different bytes to the same key. MinIO returned 204 and reading the object returned the replacement. This is a genuine policy replay, not an administrative SDK overwrite. The multipart policy was sent to the host-accessible S3 endpoint because POST policies do not bind the host.

Assertion: `b'%PDF-1.7\nreplacement' != b'%PDF-1.7\noriginal' : S-06: accepted bytes overwritten by replayed form (HTTP 204)`.

Limit: demonstrates uploader-controlled integrity loss after confirmation, not cross-user access. Did not race an active decoder or replay after final extraction.

### S-07 — FAIL (bug confirmed): body and unit-list resource bounds absent

Checks: `check_findings_runtime.RuntimeFindings.test_s07_oversized_unknown_field` and `.test_s07_units_pagination`.

A valid transcript request containing a one-million-character unknown JSON field returned 201. After adding 150 small unit rows, `/units?limit=10&offset=0` returned 157 rows (including seven setup units).

Assertions:
- `201 not found in (400, 413, 422) : S-07: one-megabyte unknown field accepted with HTTP 201`.
- `157 not less than or equal to 10 : S-07: units ignores requested page size and returns entire collection`.

Limit: the one-megabyte rejection threshold and pagination query are desired safety contracts, not documented current limits. These probes establish behavior; no OOM or latency threshold was measured. Part 1's huge-field rejections do not disprove this finding: rejecting after parsing and ignoring huge extra fields are separate paths.

### S-08 — FAIL (bug confirmed, key-compromise prerequisite): removed JWT key stays trusted

Check: `check_findings_auth.AuthFindings.test_s08_removed_signing_key`.

Locally generated Ed25519 keys and an in-memory JWKS transport exercise the real configured PyJWKClient and verify_token. A control token validated with key A. The supplied JWKS was replaced with key B, the set cache cleared, and the replacement set explicitly refreshed. A fresh A-signed token was still accepted.

Assertion: `S-08: freshly minted token accepted after old key removed and JWKS refreshed` (actual result was a non-None synthetic claims dictionary).

Limit: requires possession of the old private key and a process that cached it. No production key material or network JWKS calls were used. Explicit refresh is stronger than merely waiting for the set-cache lifetime.

### S-09 — FAIL (deployment condition confirmed): checked-in direct LAN transport

Check: `check_findings_resources.ResourceFindings.test_s09_direct_lan_transport`.

The check reads only checked-in Compose and auth entrypoint text. Auth/API/storage ports are publicly bound in the LAN topology; API/auth listeners have no configured TLS termination there.

Assertion: `S-09: checked-in LAN topology publishes plaintext auth/API/storage ports; external protection unverified`.

This is a **configuration contract failure**, not evidence of intercepted traffic or an exposed production deployment. An external TLS proxy, VPN, or firewall could change deployment impact; none was inspected. No `.env` values were read for this check.

## Independent edges and additional failures

See [02-attack-edge.md](02-attack-edge.md) for every independent edge case, check name, assertion, and PASS/FAIL result. Coverage includes malformed/huge IDs and bodies, Unicode/NUL, negative/huge seq and year, duplicate/thread races, confirmation before upload, finish twice, ask without embeddings, malformed/empty Gemini output, zero/500 questions, and deleted unit/topic during paper processing.

Additional bugs reproduced independently of Stage 1:

| Case | Check | Result and assertion |
| --- | --- | --- |
| NUL unit code | `check_edge_inputs.Inputs.test_nul_in_unit (field=id)` | FAIL: `500 not found in (400, 422) : NUL unit input must be rejected, got 500` |
| NUL unit name | Same method, `field=name` | FAIL: same assertion |
| NUL transcript unit lookup | `check_edge_inputs.Inputs.test_nul_in_transcript_unit` | FAIL: `500 not found in (400, 404, 422) : NUL unit lookup must not produce 500` |

## Handoff

Stage 3 should re-read these failing paths, evaluate S-03/S-07 policy thresholds and S-09 deployment conditions, and assign final severity. S-01 through S-09 each have a runnable check; S-10 is low and outside the mandatory medium-or-higher reproduction scope. Tests remain separate from `tests/run_all.sh` so intentionally red security assertions do not silently change CI behavior.

Skipped: fixes, full regression suite, live model behavior, actual exhaustion, production authentication/network probes, and low-severity S-10 reproduction. Risk: confirmed integrity and validation failures remain unfixed; finite probes and source-contract checks have the limits stated above.
