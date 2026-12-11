# Rin repository workflow

- Start from the latest `origin/main` on a topic branch. For work already under review, continue on its existing PR branch.
- At each coherent milestone, run the relevant checks and review the staged diff. Commit the milestone separately with a message that explains what changed. Keep secrets, raw recordings, reference transcripts, model files, and generated graph output out of Git.
- Push each milestone to `origin` before moving on. Open a PR against `main` for the first milestone, or update the existing PR by pushing. Use a draft PR for work not ready for review. An issue update tracks progress; it does not replace a pushed commit and PR.
- Before handing off, verify the commits are on `origin` and the PR contains the work. Report the PR link, milestone commit IDs, and checks run. If a push or PR is blocked, report what remains local and why. Leave merging to the maintainer unless asked to merge.
