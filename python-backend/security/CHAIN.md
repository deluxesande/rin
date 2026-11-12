# Security + edge-case chain (2026-11-12)

Three agents run in order; each reads the previous report and writes its own. Read `CLAUDE.md` first.
Scope: everything under `python-backend/` (FastAPI API, workers, `auth-service/`, `compose.yaml`, `.github/workflows/backend.yml`).
Rules for every stage: no commits, no git checkout/reset/stash, never print or copy values from `.env`, never touch the
running Compose data (tests use `tests/testdb.py` / `tests/teststorage.py` throwaway DBs and buckets), no network calls to Gemini
(monkeypatch `services.ai.gemini.generate` / `embed`, like `tests/papers/check_papers.py`).

## Stage 1: scan (agent `scan`) -> `security/01-scan.md`
Static review plus tools: `uvx bandit -r . -x ./.venv,./tests`, `uvx pip-audit` (from `uv export --frozen`), `bun audit` in
`auth-service/`, and a manual pass. Look hardest at: authz on every route (IDOR: can student B read/modify A's transcript,
job, chunk, notes, /ask sources?), the `Dev` header bypass, JWT checks (alg, iss, aud, exp, kid refetch abuse), Better Auth
config (rate limits, trusted origins, cookie flags, password policy), presigned upload policy (size, key, content type),
PDF/Gemini prompt injection (can a paper or lecture steer output or leak other data?), SQL built with `text()`,
unbounded inputs/lists/pagination, worker poison jobs, secrets in compose/CI, container users, exposed ports.
Each finding: id (S-01...), severity (critical/high/medium/low/info), file:line, what an attacker does, evidence. No fixes.

## Stage 2: attack (agent `attack`) -> `tests/security/check_*.py` + `security/02-attack.md`
For every Stage 1 finding rated medium or above, write a runnable check that PROVES or DISPROVES it (assert the safe
behaviour, so a real bug makes the check fail). Then add edge cases Stage 1 missed: malformed/huge ids and bodies,
unicode/NUL bytes, negative/huge seq and year, duplicate and racing requests (threads), confirm-before-upload, finish
twice, ask with no embeddings, empty/garbage Gemini output, paper with 0 or 500 questions, deleted unit/topic mid-job.
Run them: `uv run --env-file .env python -m tests.security.check_<name>`. Report each: finding id or edge case,
check name, PASS (safe) / FAIL (bug confirmed) with the assertion message. Don't fix product code.

## Stage 3: triage (agent `triage`) -> `security/03-triage.md`
Re-verify every FAIL from Stage 2 by reading the code path (rule out a wrong test). Drop false positives with a reason.
For each confirmed issue: final severity, root cause, the smallest fix (file and change in 1-3 lines), and which check
will turn green. End with a ranked fix list (fix-first at the top) and a list of checks that should join `tests/run_all.sh`.
Don't change product code.
