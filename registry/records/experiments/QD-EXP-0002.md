---
id: QD-EXP-0002
title: Golden replay parity of Options Clone decisions on 20 historical sessions
status: PROPOSED
date: "2026-11-29"
decision: QD-DEC-0001
hypotheses: []
engine: options_clone
sessions: 20
---

## Question

Does the Options Clone decision function in the live repository make the same decisions as the paper desk it was
ported from, on the same recorded inputs, session by session?

## Session or sample selection (fixed before any result is viewed)

1. The cut date is written into the replay manifests before any replay runs.
2. The sessions are the 20 most recent regular full sessions before the cut date for which production's backups hold
   every input the layout in `docs/replay-inputs.md` requires, with the feed named `opra` for option quotes and `sip`
   for the underlying in each manifest.
3. Sessions are chosen by calendar and completeness only. Days on which the clone took no trade stay in the sample;
   a day is never kept or dropped for what the engine did. A session is not dropped, replaced, or added after any
   replay result is viewed.
4. If fewer than 20 qualify, the run is reported as insufficient and is not a pass.

## Measure and pass criterion (fixed before any result is viewed)

- Primary measure: the number of sessions whose four decision fields (candidates, signals, entry decisions, stop and
  target levels) are identical to the reference trace.
- Pass: 20 of 20 sessions identical.
- Every execution difference is counted under a code registered in QD-DEC-0001. A code not registered there makes the
  session a failure.
- A decision-field difference is a failure whatever its code.

## Run record

Append-only: a re-run gets a new experiment id, and a result is written here once.
