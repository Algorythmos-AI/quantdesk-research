# AGENTS.md: rules for automated contributors in quantdesk-research

This repository belongs to QuantDesk, a live-money trading platform. It places no orders. Read the org rules and the
approved plan first; where they conflict with this file, the org rules win.

## Hard rules

1. **No dummies in anything that ships.** No shadow mode, paper profile, simulator, fixture switch or dry-run flag in
   `src/`. Test doubles and synthetic data live only under `tests/`. CI asserts the image has no `tests/` and no file
   named `*fake*`, `*stub*`, `*shadow*` or `*sim*` in our code. No module under `src/` may be named like that.
2. **Keys and arming are the owner's.** No agent, script or test reads, writes, prints or hard-codes a credential.
   This repository needs none. No `.env` loading at import time; no environment reads for secrets.
3. **Copy, never import, from `trading-lab-research`.** Source is read only through git at the pinned commit
   `96b66c09`. Every copied file carries `# Ported from trading-lab-research@96b66c09 <path>; changes: <one line>`.
   Nothing from its `research/specs/**`, `knowledge/**`, hypothesis or decision prose, setup names or headlines may be
   copied (RESTRICTED). Config values (thresholds, numbers) are fine. `registry/forbidden_patterns.txt` enforces it
   for records; add hashes with `scripts/registry.py shingles <file>`, never the text.
4. **D-016.** No co-author trailer, no generated-with line, and no mention of an AI tool anywhere: commits, pull requests, code, docs.
   Author and committer `skalaliya <skalaliya@gmail.com>`.
5. **Python 3.12, `mypy --strict`, ruff, pytest, hypothesis.** Requirements are hash-locked with
   `uv pip compile --generate-hashes`. Tests run with the network blocked.
6. **Branches and releases.** Work on a branch from `origin/integration`; open the PR into `integration` only when
   `make ci` passes, let the `ci` checks (`test` and `image`) pass, squash-merge. The owner merges. `main` is the
   release branch: it takes only a release PR from `integration`, merged by the owner with a merge commit, never
   squashed. No release has been cut yet; the first waits on the `qd-deploy-notify` decision in quantdesk-infra.
7. **One shared venv:** `../.venv`. Never create a venv per repository. Use `uv pip install`, never `uv pip sync`.
8. **Times.** Market logic in `America/New_York` via `zoneinfo`; storage in UTC ISO-8601 with an offset; never naive.
9. **No symbol, price level or account number in a report, a page or a log line.** Logs are one JSON event per line.
10. **Records are the owner's to accept.** Agents write PROPOSED records. Owner-set values (sample sizes, thresholds,
    limits) are left as `<owner-set>`. A result is written once; a re-run gets a new id. Never edit a record after the
    data it pre-registers has been viewed.

## Owner-only (D-030)

The owner alone opens and funds the account, holds and enters keys, sets dollar limits, and arms sessions. Agents
never see a key, reach the host or the cloud project, arm trading, or place an order.

## Layout

```
registry/        records, templates, forbidden patterns
scripts/         registry.py, check_contracts.py, check_image.sh, extract_replay_inputs.py
src/quantdesk_research/{registry,replay,tca,attribution,drift,reports,jobs,schemas}
tests/           synthetic data and test doubles live here only
docs/            replay-inputs.md, replay-extraction.md
```
