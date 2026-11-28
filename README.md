# quantdesk-research

The research and evidence repository of QuantDesk. It holds the `QD-` record registry, the golden-replay harness,
transaction-cost analysis (TCA), P&L attribution, and the live-versus-paper drift report. It reads recorded data and
writes reports. **It places no orders, holds no credential, and imports no network library.**

Data class: RESTRICTED. Nothing from the paper-trading monolith's research records, specs or knowledge is copied here.

## What is in it

| Path | What |
|---|---|
| `registry/records/{decisions,experiments,hypotheses}` | The `QD-` records: `QD-DEC-0001` (execution differences from the paper desks), `QD-DEC-0002` (the evidence gate), `QD-EXP-0001` and `QD-EXP-0002` (golden replay parity). All PROPOSED: the owner accepts. |
| `registry/templates` | Templates for a decision, an experiment, a hypothesis and a gate. |
| `registry/forbidden_patterns.txt` | Regexes and hashed word-windows a record must not match. No forbidden text is stored. |
| `scripts/registry.py` | `validate`, `next <DEC\|EXP\|HYP>`, `shingles <file>`. |
| `src/quantdesk_research/replay` | The replay harness and the `DecisionTrace` protocol the engine repositories implement. Layout: `docs/replay-inputs.md`. |
| `src/quantdesk_research/tca` | Slippage vs decision, vs arrival, spread paid, fill rate, time to fill: per engine, per day. |
| `src/quantdesk_research/attribution` | Net P&L into entry, exit, slippage and fees. |
| `src/quantdesk_research/drift` | Live decisions against the same engine's paper production decisions: counts and codes. |
| `src/quantdesk_research/reports` and `schemas/report.schema.json` | Report documents (numbers and codes only), validated before they are written. `quantdesk-api` ingests them. |
| `jobs.yaml` | The nightly `tca` and `drift` jobs at 17:30 New York. |

## Run

```
make install     # into the shared ../.venv (hash-locked)
make ci          # ruff, mypy --strict, pytest (network blocked), registry validate, contract-hash check
make image-check # docker build, then the check that the image holds no test double
```

Jobs: `docker run <image> --data /data --out /out tca --date 2026-11-20` (also `drift`, `attribution`, and
`replay --engine gap_hunter --decider module:factory`). Exit codes: 0 done, 2 usage, 3 an input is missing, 4 an input
cannot be read, 5 a report did not match the schema. A missing input is never a quiet success.

## How it is deployed

A batch image, `ghcr.io/algorythmos-ai/quantdesk-research`, built by CI and pinned by digest in the job summary.
`quantdesk-infra` renders `jobs.yaml` into systemd timers. There is no service and no listening port. The image holds
the source and `registry/`; the data directories are mounted read-only.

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

Foundation. The TCA event reader uses a minimal shape; `ADAPTER_FIELDS` in `tca/events.py` is the one place to change.
No `CORE_SHA` is published yet, so nothing is vendored from `quantdesk-core` (`contracts.lock.json` has `core_sha: null`).
The draft `order_event` in core's working tree carries cumulative fills and no symbol, side, ordered quantity, decision
price or arrival quote; TCA needs those, so it will have to join events with the intent and the quote at arrival.
