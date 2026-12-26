# quantdesk-research

The research and evidence repository of QuantDesk. It holds the `QD-` record registry, the golden-replay harness,
transaction-cost analysis (TCA), P&L attribution, and the live-versus-paper drift report. It reads recorded data and
writes reports. **It places no orders, holds no credential, and imports no network library.**

Data class: RESTRICTED. Nothing from the paper-trading monolith's research records, specs or knowledge is copied here.

## What is in it

| Path | What |
|---|---|
| `registry/records/{decisions,experiments,hypotheses}` | The `QD-` records: `QD-DEC-0001` (execution differences from the paper desks), `QD-DEC-0002` (the evidence gate), `QD-DEC-0003` (what a golden replay reads when the backups hold less than the layout assumes), `QD-EXP-0001` and `QD-EXP-0002` (golden replay parity), `QD-EXP-0003` (the disarmed rehearsal of the Options Clone against the paper desk's entries). The owner accepts: `QD-DEC-0001`, `QD-DEC-0003` and `QD-EXP-0002` were accepted on 2026-12-17, `QD-DEC-0004` and `QD-EXP-0003` on 2026-12-20; `QD-DEC-0002` and `QD-EXP-0001` are PROPOSED. |
| `registry/templates` | Templates for a decision, an experiment, a hypothesis and a gate. |
| `registry/forbidden_patterns.txt` | Regexes and hashed word-windows a record must not match. No forbidden text is stored. |
| `scripts/registry.py` | `validate`, `next <DEC\|EXP\|HYP>`, `shingles <file>`. |
| `scripts/extract_replay_inputs.py` | The P3 converter: turns the owner's restored copy of production's records into the replay layout. Owner-run; its output stays outside the repository. Procedure: `docs/replay-extraction.md`. |
| `src/quantdesk_research/replay` | The replay harness and the `DecisionTrace` protocol the engine repositories implement. Layout: `docs/replay-inputs.md`. |
| `src/quantdesk_research/tca` | Slippage vs decision, vs arrival, spread paid, fill rate, time to fill: per engine, per day. |
| `src/quantdesk_research/attribution` | Net P&L into entry, exit, slippage and fees. |
| `src/quantdesk_research/drift` | Live decisions against the same engine's paper production decisions: counts and codes. |
| `src/quantdesk_research/rehearsal` | QD-EXP-0003, the disarmed rehearsal: the paper desk's and the clone's decision lines of one session into drift's two inputs, the session verdict (`pass`, `fail`, `insufficient`) and the streak. Run by `qd-research rehearsal --date <day>`, which the owner's evening command in quantdesk-infra starts once the inputs, the exchange calendar and a manifest of their counts are staged under `--data/rehearsal/options_clone/<day>/`. It runs only while QD-EXP-0003 is ACCEPTED, with the figures of its front matter, and scores sessions in order, once each. |
| `src/quantdesk_research/reports` and `schemas/report.schema.json` | Report documents (numbers and codes only), validated before they are written. `quantdesk-api` ingests them. |
| `jobs.yaml` | The nightly `tca` and `drift` jobs at 17:30 New York. |

## Run

```
make install     # into the shared ../.venv (hash-locked)
make ci          # ruff, mypy --strict, pytest (network blocked), registry validate, contract-hash check
make image-check # docker build, then the check that the image holds no test double
```

Jobs: `docker run <image> --data /data/research/in --out /data/research/reports tca --date 2026-11-20` (also `drift`, `attribution`, and
`replay --engine options_clone --decider module:factory --cut-date YYYY-MM-DD`). Exit codes: 0 done, 1 replay verdict `fail`, 2 usage or a
replay refused before it ran (sessions not exactly the registered 20, a manifest with another cut date, a report
already written), 3 an input is missing, 4 an input
cannot be read, 5 a report did not match the schema. A missing input is never a quiet success.

## How it is deployed

Not deployed (P5-gated): `quantdesk-infra` holds the jobs under `jobs/parked/research.yaml` and nothing runs on the
host. This is how it will run: a batch image, `ghcr.io/algorythmos-ai/quantdesk-research`, built by CI and pinned by
digest in the job summary; `quantdesk-infra` renders `jobs.yaml` into systemd timers. There is no service and no
listening port. The image holds the source and `registry/`; the data directories are mounted read-only.

## Branches and releases

`integration` is the default branch: branch from `origin/integration`, open the PR into `integration`, let the `ci`
checks (`test` and `image`) pass, squash-merge. `main` is the release branch: it takes only a release PR from
`integration`, merged by the owner with a merge commit, never squashed. The first release PR (#6, 2026-12-06) was merged
as `f2ba1b6`. Nothing from this repository runs on the host yet (see above), so `main` does not change what runs;
quantdesk-infra's `qd-deploy-notify` compares the host against the `:main` tag once an app is deployed.

## What it never does

- Place, cancel or modify an order, or reach a broker or any network host.
- Read, write, print or store a key. It reads no environment file.
- Print a symbol, a price level or an account number in a report or a log line. Reports hold counts, rates, basis
  points and lowercase codes; the schema is closed and refuses anything else.
- Count an execution difference as a failure unless its code is missing from QD-DEC-0001, or count a decision-field
  difference as an execution difference.
- Ship a shadow mode, a paper profile, a simulator, a dry-run flag or a fixture switch. Test data lives under `tests/`
  and CI proves the image has none.

## Status

Built: the replay CLI and harness, TCA, attribution, drift, the `QD-` registry, and the P3 extraction converter
(`scripts/extract_replay_inputs.py`, procedure in `docs/replay-extraction.md`). Nothing has been replayed yet. The
Options Clone goes first: its first replay is due when it reaches 20 full sessions, on 2026-12-18. Gap Hunter is parked
and cannot reach 20 comparable sessions under the ported rules.

`quantdesk-core` is pinned at the sha in `contracts.lock.json` (`core_sha`); its contracts are vendored under
`src/quantdesk_research/schemas/core/`, and TCA reads core's `order_event` and `intent` through `tca/events.py`. An
order event carries cumulative fills and no symbol or decision price, so the adapter joins the intent by `intent_id`; the
quote at arrival comes from an optional `arrivals` file, and without it the arrival metrics are null and counted. TCA
reads only the live account's rows (`accounts.py`, D-032): paper rows (`paper-main`) are rehearsal evidence and never
feed a live evidence gate; a day of them writes no report. TCA, drift and attribution read no day of the paper
window [`paper_from`, `live_from`) as live evidence, whatever its rows say (QD-EXP-0004 rule 4); `live_from` is
QD-EXP-0005's once the owner has accepted that record. `qd-research armed` scores a session under QD-EXP-0004 before
QD-EXP-0005's first session and under QD-EXP-0005 from it on; while that one is not ACCEPTED it refuses.
