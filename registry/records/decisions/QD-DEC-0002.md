---
id: QD-DEC-0002
title: Evidence gate before any budget increase
status: PROPOSED
date: "2026-11-29"
gate_fields:
  - step
  - metric
  - estimator
  - sample_size
  - threshold
  - direction
  - evaluated_on
---

## Context

The desk starts at the smallest size under limits the owner sets. Size and budgets are raised only in steps, and a
step needs evidence. Evidence chosen after the numbers are seen is not evidence. This record fixes how a step is
justified before any step is considered.

## Decision

No budget, size, or limit is raised unless a gate record for that step was ACCEPTED before the first session it
counts was viewed. A gate is a decision record built from `registry/templates/gate.md` with these seven fields
filled and none left empty:

| Field | What it holds |
|---|---|
| step | The one change being justified (for example, one engine, one size step). |
| metric | A metric that exists in `report.schema.json`, named exactly. |
| estimator | How the metric is computed from the reports: the aggregation, and the unit of resampling. |
| sample_size | The number of sessions that must be counted, set by the owner. |
| threshold | The value the metric must reach, set by the owner. |
| direction | `at_least` or `at_most`. |
| evaluated_on | The date after which the result is read, once. |

Rules that apply to every gate:

1. The sample is the first `sample_size` sessions after the gate is accepted, in calendar order. A session is not
   dropped or replaced after it is viewed.
2. A gate is read once. If it is missed it stays missed; a new attempt is a new gate record with a new sample.
3. A gate that reads fewer sessions than `sample_size` is reported as insufficient, never as passed.
4. Every gate also needs these to hold: no unexplained reconcile mismatch in the sample, every position protected at
   the broker, and no latch breach. They are conditions, not scores.
5. Values for `sample_size` and `threshold` are the owner's. This record sets none, and an agent never fills them.
6. Lowering a limit or disarming needs no gate.

## Consequences

- Transaction-cost, attribution and drift reports are the inputs to gates; a gate cannot name a metric they do not
  produce.
- Raising a budget is a written change reviewed against a gate that already exists, never a click.
