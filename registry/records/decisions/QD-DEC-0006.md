---
id: QD-DEC-0006
title: The options clone's own loss stops are the paper desk's, scaled to the owner's contract size
status: PROPOSED
date: "2026-12-23"
decision_changes:
- code: loss_stops_scaled
  heading: The clone's loss stops trip before the paper desk's
  definition: "The options clone's three loss stops (`O.day_loss_latch`, `O.week_loss_latch` and `O.drawdown_latch` of its `config/risk.yaml`) are the paper desk's three, each in the proportion of the owner's per-contract figure to the paper desk's. The rules are the paper desk's and only the figures are smaller, so the clone closes its open trade (`day-loss`) and stops entering at a loss the paper desk trades on past."
  reference: "quantdesk-options-clone #43 (merged to its integration branch as 382a28f): `config/risk.yaml` section O, and `docs/differences.md`, which lists the three figures as unregistered. The paper desk's figures are the ones ported from `config/risk.yaml` section O at 96b66c09."
---

## Context

The owner decided on 2026-12-23 that the options clone follows the paper desk's loss stops scaled to his contract
size: he arms with a smaller figure for one contract than the paper desk allows, and the clone's day, week and
drawdown stops keep the paper desk's proportions to that figure (quantdesk-options-clone #43). The stop has to be the
engine's own: core refuses an arming whose per-day limit is below its per-trade limit, so the arming's day limit
cannot be the smaller stop; it stays the backstop above it.

No dollar figure is written here (QD-EXP-0004 keeps them out of this repository). The owner's per-contract figure is
`<owner-set>`, one of his arming figures; the three stops are the values of the keys named above in the clone's
shipped `config/risk.yaml`.

No accepted record names this difference. QD-DEC-0001 registers no loss-stop code, QD-EXP-0004's table of clone
fields has no code for the clone's `latch` gate, and its exit table has no row for a `day-loss` exit. QD-DEC-0005's
`LATCH_DAY`, `LATCH_WEEK` and `LATCH_ENGINE` are the gateway's refusals under the owner's arming; the clone's own stop
sends no intent, so no gateway refusal is made and that list is not reached.

## Decision

`loss_stops_scaled` is registered as a decision change: deliberate, the owner's, and kept. It changes no rule of the
strategy: what counts toward the day (the open trade's mark included), when a stop resets, and what each stop turns
off are the paper desk's.

- **Day stop.** At or below it the clone closes the open trade with exit reason `day-loss` and makes no entry until
  the next session.
- **Week stop.** At or below it the clone makes no entry until the next week.
- **Drawdown stop,** from the engine's own high-water mark. No entry until the owner clears it.

**Registering the code does not make the scorer read it.** QD-EXP-0004's tables are fixed in that record, and the
armed scorer reads the decision changes of QD-DEC-0001 only. Whether a day on which a stop trips is scored as
explained is the owner's to decide: `<owner-set>`. Until he decides it, and QD-EXP-0004's tables and the scorer are
changed to match before the sessions they would score, such a day is scored as the next section says.

## The clone's loss stops trip before the paper desk's

What QD-EXP-0004's scorer sees on a session in which the clone's day stop trips and the paper desk's does not:

1. **The exit, when a trade is open as the stop trips.** At that trade's key QuantDesk's exit is `day-loss`. The
   paper desk's exit at that key has another reason or a later bar, or its position is still open at the session's
   end. No row of the exit table pairs `day-loss` with anything, so the difference is `unexplained`. The day's loss
   counts closed trades too, so the stop can trip with no trade open; then there is no exit difference.
2. **Every later entry of the paper desk that session.** QuantDesk has no entry at the key. The clone's signal there
   is blocked by its latch (the `latch` gate, or an `off` code the table does not hold), which has no code, so each
   is a one-sided entry difference and `unexplained`.
3. **No refusal.** The clone sent nothing, so the session's refusal list holds nothing for these keys.
4. **The verdict is `fail`.** An unexplained difference is never attributed to an earlier one (cascade rule 3), so
   the report lists each of them as a run of its own. As the scorer stands, the session counts toward the three
   `fail` sessions in a row that the report puts to the owner.

A week or drawdown stop closes no trade. From the bar it trips, and in every later session it covers, each entry of
the paper desk is unexplained under 2, with no exit difference of its own.

A session of QD-EXP-0003 is not changed: a disarmed run never fills, so no stop of the clone's can trip. The replay
records (QD-EXP-0001, QD-EXP-0002) are unchanged: the code is not added to their registered sets, and whether the
shipped stops reach a replay was not established for this record.

## How such a day is read

A `fail` is this difference, and only this, when every one of these holds in the session's report and inputs:

- every check of R1 to R6 is `PASS`, and no refusal is unexplained or unknown;
- every entry and exit before the stop is the same on both desks, or explained;
- the clone's own records show the stop tripped (which stop, and when), and QuantDesk's first difference of the
  session is the `day-loss` exit, or, where no trade was open as the stop tripped or a week or drawdown stop is the
  one in force, the paper desk's first entry after the stop;
- every later difference is an entry of the paper desk alone at a key where the clone's signal failed `latch`.

Then the session shows the owner's stop working as set, not a fault of the desk. Anything else in the same report (a
difference before the stop, a QuantDesk-only entry, a check not `PASS`) is read on its own and is not covered here.
The verdict stays `fail` as written: a result is written once and this record changes none.

Whether such a session counts toward the stop rule's three `fail` sessions in a row is the owner's: `<owner-set>`.

## Consequences

- While this record is PROPOSED, and after it is ACCEPTED with nothing else changed, a session in which a stop of the
  clone's trips before the paper desk's fails under QD-EXP-0004.
- Accepting it gives the difference a code and a reading. Making the scorer count it as explained is a further
  change, to QD-EXP-0004's tables and to research's scorer together, made before the sessions it applies to.
- P&L stays descriptive (QD-EXP-0004): on such a day the two desks' P&L differ by design, and that is never a
  criterion.
- No trading number is set here. The three stops are the clone's shipped configuration; a change to them is a change
  to the clone, and this record's proportion then no longer describes them unless they are changed together.
