# Pending security checks

Checks for confirmed findings that are not fixed yet (see `security/03-triage.md`). They fail on purpose, so they live
here, outside the `tests/*/check_*.py` glob that `tests/run_all.sh` and CI run. Fixing a finding: make its check pass,
then move the file (or the test) back to `tests/security/`.

- `check_findings_runtime.py`: S-03 paid-work and paper admission limits, S-04 segments after finish, S-05 stale-worker fencing, S-07 body size and `/units` paging
- `check_findings_storage.py`: S-06 uploaded bytes still replaceable after confirm
- `check_findings_deploy.py`: S-09 plaintext LAN topology (conditional, deploy-time)

Run one: `uv run --env-file .env python -m tests.security.pending.check_findings_runtime`
