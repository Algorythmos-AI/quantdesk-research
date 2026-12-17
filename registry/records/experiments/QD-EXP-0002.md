---
id: QD-EXP-0002
title: Golden replay parity of Options Clone decisions on 20 historical sessions
status: ACCEPTED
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

### Secondary result (fixed before any result is viewed; amendment of 2026-12-16)

The verdict above is unchanged and is the only verdict: 20 of 20 identical sessions, or not a pass. A secondary
result is recorded with it, once, from the same run's parity report, and decides nothing about the verdict.

- Every difference in a decision field (missing, extra or changed, in candidates, signals, entry decisions or levels,
  over all sessions of the run) is either **labelled** or **unlabelled**.
  - **Labelled** means its key (the name) carries, in that session's candidate trace, a decision-change code
    registered in QD-DEC-0001; the parity report counts it as `excused`. The code names the deliberate change it
    may come from. It never excuses the difference: the session still fails.
  - **Unlabelled** means every other difference: the report's `missing`, `extra` and `changed` counts.
- The secondary result is written as one of two sentences:
  - "All N differences carry a registered QD-DEC-0001 code", when the unlabelled count is 0; or
  - "N differences have no code", with N the unlabelled count, and per category.
- An unlabelled difference is treated as a port bug. It becomes an engine fix pull request, or a new decision record
  accepted before any re-run, and a re-run gets a new experiment id. A replay limit (`docs/replay-extraction.md` §5:
  quote timing, volume at decision time, tape coverage) is not a code and labels nothing.
- An execution note with a code registered in neither list of QD-DEC-0001 fails its session, as above, and is
  reported apart from both counts.
- A label is per name and session, as the engine emits it. A labelled count therefore says that a registered change
  was in play on that name that day, not that it caused each difference.
- The secondary result needs an engine that emits the registered decision-change codes. The Results section names
  the engine release the run used and whether it emits them. If it emits none, the secondary result is written as
  "not available: the engine emits no decision-change codes", with the difference counts per category, and no
  difference is called a port bug on that run.

## Run record

Append-only: a re-run gets a new experiment id, and a result is written here once.
