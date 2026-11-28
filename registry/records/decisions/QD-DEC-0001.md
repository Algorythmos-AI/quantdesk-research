---
id: QD-DEC-0001
title: Execution differences from the paper desks, pre-registered
status: PROPOSED
date: "2026-11-29"
execution_differences:
  - code: oto_stop_leg
    heading: OTO entries with a stop leg
  - code: standalone_stop_after_partial
    heading: Standalone stop after a partial fill
  - code: collared_exit
    heading: Collared exits
  - code: blocking_quote_check
    heading: Blocking quote checks
  - code: option_resting_stop
    heading: Resting stop on an option position
  - code: buying_power_sizing
    heading: Size from the broker's buying power
  - code: flat_deadline
    heading: Flat before the close
  - code: unknown_position_refusal
    heading: Unknown positions are never adopted
---

## Context

The live desk (the QuantDesk engines behind one order gateway) is built to make the same trading decisions as the
paper desks it was ported from, and to execute them differently where live money needs protection. The behaviours
below are those of the live gateway in the approved plan; what the paper desks lack is taken from the plan's audit of
them (items C2 to C6, H1, H7 and H8), not from a new reading of their code. A golden replay compares the two. Without a list fixed in advance, any difference found afterwards could
be explained away as "execution". This record fixes the list before the first replay is run.

## Decision

Eight execution differences are registered below, each under its own heading and its own code. They are the only
differences a golden replay may report as execution differences.

The rule that applies them:

1. A replay compares four things between a reference trace and a candidate trace: the candidates, the signals, the
   entry decisions, and the stop and target levels. They must be identical. They are decision fields.
2. A difference in a decision field is a failure, whatever code an engine attaches to it. A code never excuses a
   decision field.
3. Everything else is an execution field: order structure, order timing, order quantity, and what the gateway
   refuses to send. A difference there is counted under the code of the heading below that explains it, and is not a
   failure.
4. A difference with a code that is not in this record is a failure. Adding a code needs a new decision record,
   accepted before the replay that uses it.
5. Quantity is an execution field; the decision to enter, the side, the entry level, the stop level and the target
   level are decision fields.

## OTO entries with a stop leg

Stock entries are sent as one order that triggers a protective stop leg, so a full fill is protected at once (audit
item C3: a paper entry has no stop attached at the broker). The decision (enter, side, entry level, stop level) is the
same; the order structure differs, and the stop leg is live only once the entry is completely filled. Code:
`oto_stop_leg`.

## Standalone stop after a partial fill

When an entry fills in part, the stop leg is not yet active. The gateway cancels the remainder, waits for the cancel
to be confirmed, then rests a standalone stop for the filled quantity within a bounded time, and closes at a
collared limit if that time runs out (audit item H1). The paper desks have no such step. Code:
`standalone_stop_after_partial`.

## Collared exits

Exits that are forced (a flatten, a stop that fails to rest, a timeout) are marketable limits with a collar around
the national best quote, and are never sent into a halt (audit item C4: a paper kill never flattens). The exit
decision is the same; its price and timing differ. Code: `collared_exit`.

## Blocking quote checks

Quote age, spread and a price collar block the send of an order. In the paper desks the quote checks do not block
(audit item H7). An order the gateway refuses on these grounds is a difference in what was sent, not in what the
engine decided. Code: `blocking_quote_check`.

## Resting stop on an option position

After an option entry fills, a single-leg stop rests at the broker and is replaced when a software target or time
exit changes it. In the paper desks option exits exist only inside the process (audit item C2). Code:
`option_resting_stop`.

## Size from the broker's buying power

Order quantity is the smallest of the engine's budget, a fraction of equity, and the relevant buying power, read
fresh each time, and a per-trade maximum dollar loss assumes the stop gaps through. The paper desks size from a
virtual book and never read buying power (audit item C6). Quantity differs; the decision to enter does not. Code:
`buying_power_sizing`.

## Flat before the close

Intraday positions are closed by ten minutes before the close, earlier on a half day; on an option expiry day no
opening is sent after 15:00 New York time and the book is flat by 15:10 (audit item H8: the paper desks have no
expiry-day handling). Code: `flat_deadline`.

## Unknown positions are never adopted

A position or fill the engine did not open is never adopted, sold, or managed; entries go off and the owner is
paged. The stock paper desk sells any long it did not open (audit item C5). Code: `unknown_position_refusal`.

## Consequences

- The parity report lists each code with a count per session. A session passes when its four decision fields are
  identical and every execution count sits under a code above.
- A new execution difference found during a replay is not added to this record afterwards; the replay is recorded
  as failed and a new decision is proposed.
- This record does not say any strategy is profitable, and it changes no engine rule.
