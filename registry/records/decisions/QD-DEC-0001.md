---
id: QD-DEC-0001
title: Execution differences from the paper desks, pre-registered
status: ACCEPTED
date: '2026-11-29'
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
- code: gateway_state_source
  heading: Fills and positions come from the gateway
- code: eod_flatten_bid_minus_2c
  heading: End-of-day flatten at the bid minus 2 cents
- code: collar_fallback_last_close
  heading: Collar priced on the last close
decision_changes:
- code: shock_pause
  heading: Shock pause
  definition: No entry in a name for the configured minutes after a bar whose range exceeds the shock multiple of ATR (`shock_pause_min` now enforced).
  reference: 'config/options_clone.yaml gates.shock_pause_min (line 80): configured and never read; src/wt/live/runner_o.py reads only gates.shock_bar_atr (lines 735, 1259) at 96b66c09.'
- code: halt_pause
  heading: Halt pause
  definition: No entry in a halted name, a name whose halt state cannot be read, or one that resumed less than the configured minutes ago (`halt_pause_min` now enforced).
  reference: 'config/options_clone.yaml gates.halt_pause_min (line 81): configured and never read at 96b66c09.'
- code: expiry_cutoff
  heading: Expiry-day entry cutoff
  definition: On an expiring contract no opening after 14:30 New York time, flat by 14:45, and the do-not-exercise sweep at 14:55 (on an early close at 13:00 these are 11:30, 11:45 and 11:55, that is 90, 75 and 65 minutes before the close), ahead of Alpaca's rule that a do-not-exercise request must be in before 15:00.
  reference: src/wt/options/session.py and src/wt/live/runner_o.py at 96b66c09 have no expiry-day cutoff (plan audit item H8).
- code: quote_max_age
  heading: Quote age blocks an entry
  definition: An option quote older than 5 seconds is not an entry candidate; this replaces the 60-second stale-flat limit.
  reference: 'config/options_clone.yaml feeds.quote_stale_flat_s: 60 (line 45), used at src/wt/live/runner_o.py lines 814 and 1369 and src/wt/options/chain.py line 166 at 96b66c09.'
- code: future_dated_quote
  heading: Future-dated quote is never fresh
  definition: A quote stamped more than 2 seconds ahead of the clock is never fresh.
  reference: src/wt/live/runner_o.py line 814 at 96b66c09 compares `age <= limit`, so a negative age counts as fresh.
- code: usable_flag
  heading: Usable flag required to enter
  definition: 'An entry needs market-data''s `usable: true` on the option quote; absent or false refuses it.'
  reference: No such flag is read at 96b66c09; the entry gate in src/wt/live/runner_o.py (line 814) reads only the quote's age.
- code: skew_enforced
  heading: Clock skew turns entries off
  definition: Over the configured skew, or with it unreadable, entries are off until the clock is back inside (transient, never a latch).
  reference: 'config/options_clone.yaml feeds.max_skew_s: 2 (line 50): configured and never read at 96b66c09.'
- code: macro_row_fail_closed
  heading: Malformed event row fails closed
  definition: A malformed macro or earnings row refuses the whole file and keeps entries off for the day or the name.
  reference: src/wt/options/session.py (event_block, called from src/wt/live/runner_o.py around line 988) at 96b66c09 does not refuse a file for one bad row; this is the fail-closed rule of the plan's rule list (PR 725).
- code: journal_fail_closed
  heading: Journal write failure stops entries
  definition: A failed journal write stops entries; exits go on.
  reference: 'src/wt/live/runner_o.py lines 84 to 98 at 96b66c09: the journal ''never raises'' and the runner goes on (plan audit item H4).'
- code: entry_stop_level
  heading: Entry stop level from the limit
  definition: The intent's stop level is 25% under the entry limit, because the fill is not known when the intent is sent.
  reference: 'config/options_clone.yaml premium_stop_pct: 25 (line 106) and broker_stop: try (line 111) at 96b66c09: the paper stop is 25% under the fill.'
- code: calendar_mismatch_off
  heading: Calendar disagreement turns entries off
  definition: A disagreement between the engine's session table and the broker's calendar turns entries off.
  reference: The paper desk trusts its own session table (src/wt/live/runner_o.py at 96b66c09); no broker check.
- code: entry_ttl_withdrawal
  heading: Entry lives its TTL and is withdrawn
  definition: A resting entry lives `ttl_s` (about 60 seconds) and a withdrawn entry is not re-sent; this replaces the explicit cancel until the `cancel` intent kind exists.
  reference: src/wt/live/runner_s.py at 96b66c09 cancels its resting entry itself (the plan's order lifecycle gives the gateway the cancel); no TTL withdrawal exists there.
- code: order_budget_counts_intent_chain
  heading: Order budget counts an intent chain once
  definition: An unchanged order carried by successive short intents counts once toward the 40-order budget.
  reference: 'src/wt/live/runner_s.py line 148 (GAP_ENTRY_ORDERS_MAX = 40) and config/risk.yaml S.max_orders_per_day: 60 (line 28) at 96b66c09 count each order sent.'
- code: no_reversal_rule
  heading: Reversal rule not ported
  definition: The reversal loop is not ported; it refuses with a journaled reason.
  reference: 'src/wt/live/runner_s.py docstring (line 6) at 96b66c09: the reversal rule runs on the paper desk when no gap trial is switched on.'
- code: decision_record_required
  heading: No entry until the owner sets the decision record
  definition: No entry is placed until the owner sets `decision_record`.
  reference: src/wt/live/runner_s.py lines 216 and 743 at 96b66c09 gate entries on the paper record's status line reading ACCEPTED, read from a file in the paper repository.
- code: quote_age_10s_plus_usable
  heading: Own 10 s quote age plus the usable flag
  definition: 'The engine''s own 10-second quote-age gate holds, and market-data''s `usable: true` is also required to enter.'
  reference: 'config/risk.yaml S.max_quote_age_s: 10 (line 31) and src/wt/live/runner_s.py line 1383 at 96b66c09 give the 10-second age gate; no `usable` flag is read.'
- code: entry_tif_day_ttl
  heading: Entries are day orders with a short TTL
  definition: Entries are day orders carrying a time to live of 1 to 600 seconds; a resting entry is withdrawn when it expires.
  reference: config/risk.yaml and src/wt/live/runner_s.py at 96b66c09 set no time to live on an entry order; the paper entry rests until it fills, is cancelled, or the session ends.
- code: levels_bars_quality
  heading: Levels need clean bars
  definition: A root whose pre-market minutes or daily bars carry any `BARS_GAP`, `BARS_GAP_UNCHECKED` or `SPLIT_SUSPECT` code is excluded from the day's candidates and its levels are not computed.
  reference: src/wt/live/runner_o.py and src/wt/options/levels.py at 96b66c09 compute levels from whatever bars return, with no quality check.
---

## Context

The live desk (the QuantDesk engines behind one order gateway) is built to make the same trading decisions as the
paper desks it was ported from, and to execute them differently where live money needs protection. The behaviours
below are those of the live gateway in the approved plan; what the paper desks lack is taken from the plan's audit of
them (items C2 to C6, H1, H7 and H8), not from a new reading of their code. A golden replay compares the two. Without a list fixed in advance, any difference found afterwards could
be explained away as "execution". This record fixes the list before the first replay is run.

## Decision

Eleven execution differences and eighteen decision changes are registered below, each under its own heading and its own code. They are the only
differences a golden replay may report as execution differences.

The rule that applies them:

1. A replay compares four things between a reference trace and a candidate trace: the candidates, the signals, the
   entry decisions, and the stop and target levels. They must be identical. They are decision fields.
2. A difference in a decision field is a failure, whatever code an engine attaches to it. A code from the execution
   list never excuses a decision field, and neither does a code from the decision-change list below: such a code
   only labels the differences on the key it is attached to. The replay counts them apart as `excused`, session by
   session, so the owner sees how many decisions were changed on purpose, and the session still fails
   (QD-EXP-0001/0002; the candidate writes its own notes, so it cannot excuse itself).
3. Everything else is an execution field: order structure, order timing, order quantity, and what the gateway
   refuses to send. A difference there is counted under the code of the heading below that explains it, and is not a
   failure.
4. A difference with a code that is in neither list of this record is a failure. Adding a code needs a new decision record,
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

Intraday positions are closed by ten minutes before the close, earlier on a half day. The expiry-day times are a
decision change (`expiry_cutoff`, below), not part of this one (audit item H8: the paper desks have no expiry-day
handling). Code: `flat_deadline`.

## Unknown positions are never adopted

A position or fill the engine did not open is never adopted, sold, or managed; entries go off and the owner is
paged. The stock paper desk sells any long it did not open (audit item C5). Code: `unknown_position_refusal`.

## Fills and positions come from the gateway

Fills and positions are read from the gateway, not from the broker. Code: `gateway_state_source`. Paper desk: src/wt/live/runner_s.py at 96b66c09 reads orders and positions from the broker directly.

## End-of-day flatten at the bid minus 2 cents

The end-of-day flatten is a limit at the bid minus 2 cents (kept from the paper desk). Code: `eod_flatten_bid_minus_2c`. Paper desk: src/wt/live/runner_s.py line 822 at 96b66c09 sets its flatten, market and verify times to 10, 5 and 2 minutes before the close.

## Collar priced on the last close

With no usable quote the last closed bar's close prices the collar. Code: `collar_fallback_last_close`. Paper desk: The paper desk has no collar (plan audit item C4).

## Decision changes

These codes name deliberate differences in a decision field: the live engine decides differently from the paper desk on purpose. Each heading below gives a one-line definition, its code, and the paper-desk reference at `96b66c09`.

## Shock pause

No entry in a name for the configured minutes after a bar whose range exceeds the shock multiple of ATR (`shock_pause_min` now enforced). Code: `shock_pause`. Paper desk: config/options_clone.yaml gates.shock_pause_min (line 80): configured and never read; src/wt/live/runner_o.py reads only gates.shock_bar_atr (lines 735, 1259) at 96b66c09.

## Halt pause

No entry in a halted name, a name whose halt state cannot be read, or one that resumed less than the configured minutes ago (`halt_pause_min` now enforced). Code: `halt_pause`. Paper desk: config/options_clone.yaml gates.halt_pause_min (line 81): configured and never read at 96b66c09.

## Expiry-day entry cutoff

On an expiring contract no opening after 14:30 New York time, flat by 14:45, and the do-not-exercise sweep at 14:55 (on an early close at 13:00 these are 11:30, 11:45 and 11:55, that is 90, 75 and 65 minutes before the close), ahead of Alpaca's rule that a do-not-exercise request must be in before 15:00. Code: `expiry_cutoff`. Paper desk: src/wt/options/session.py and src/wt/live/runner_o.py at 96b66c09 have no expiry-day cutoff (plan audit item H8).

## Quote age blocks an entry

An option quote older than 5 seconds is not an entry candidate; this replaces the 60-second stale-flat limit. Code: `quote_max_age`. Paper desk: config/options_clone.yaml feeds.quote_stale_flat_s: 60 (line 45), used at src/wt/live/runner_o.py lines 814 and 1369 and src/wt/options/chain.py line 166 at 96b66c09.

## Future-dated quote is never fresh

A quote stamped more than 2 seconds ahead of the clock is never fresh. Code: `future_dated_quote`. Paper desk: src/wt/live/runner_o.py line 814 at 96b66c09 compares `age <= limit`, so a negative age counts as fresh.

## Usable flag required to enter

An entry needs market-data's `usable: true` on the option quote; absent or false refuses it. Code: `usable_flag`. Paper desk: No such flag is read at 96b66c09; the entry gate in src/wt/live/runner_o.py (line 814) reads only the quote's age.

## Clock skew turns entries off

Over the configured skew, or with it unreadable, entries are off until the clock is back inside (transient, never a latch). Code: `skew_enforced`. Paper desk: config/options_clone.yaml feeds.max_skew_s: 2 (line 50): configured and never read at 96b66c09.

## Malformed event row fails closed

A malformed macro or earnings row refuses the whole file and keeps entries off for the day or the name. Code: `macro_row_fail_closed`. Paper desk: src/wt/options/session.py (event_block, called from src/wt/live/runner_o.py around line 988) at 96b66c09 does not refuse a file for one bad row; this is the fail-closed rule of the plan's rule list (PR 725).

## Journal write failure stops entries

A failed journal write stops entries; exits go on. Code: `journal_fail_closed`. Paper desk: src/wt/live/runner_o.py lines 84 to 98 at 96b66c09: the journal 'never raises' and the runner goes on (plan audit item H4).

## Entry stop level from the limit

The intent's stop level is 25% under the entry limit, because the fill is not known when the intent is sent. Code: `entry_stop_level`. Paper desk: config/options_clone.yaml premium_stop_pct: 25 (line 106) and broker_stop: try (line 111) at 96b66c09: the paper stop is 25% under the fill.

## Calendar disagreement turns entries off

A disagreement between the engine's session table and the broker's calendar turns entries off. Code: `calendar_mismatch_off`. Paper desk: The paper desk trusts its own session table (src/wt/live/runner_o.py at 96b66c09); no broker check.

## Entry lives its TTL and is withdrawn

A resting entry lives `ttl_s` (about 60 seconds) and a withdrawn entry is not re-sent; this replaces the explicit cancel until the `cancel` intent kind exists. Code: `entry_ttl_withdrawal`. Paper desk: src/wt/live/runner_s.py at 96b66c09 cancels its resting entry itself (the plan's order lifecycle gives the gateway the cancel); no TTL withdrawal exists there.

## Order budget counts an intent chain once

An unchanged order carried by successive short intents counts once toward the 40-order budget. Code: `order_budget_counts_intent_chain`. Paper desk: src/wt/live/runner_s.py line 148 (GAP_ENTRY_ORDERS_MAX = 40) and config/risk.yaml S.max_orders_per_day: 60 (line 28) at 96b66c09 count each order sent.

## Reversal rule not ported

The reversal loop is not ported; it refuses with a journaled reason. Code: `no_reversal_rule`. Paper desk: src/wt/live/runner_s.py docstring (line 6) at 96b66c09: the reversal rule runs on the paper desk when no gap trial is switched on.

## No entry until the owner sets the decision record

No entry is placed until the owner sets `decision_record`. Code: `decision_record_required`. Paper desk: src/wt/live/runner_s.py lines 216 and 743 at 96b66c09 gate entries on the paper record's status line reading ACCEPTED, read from a file in the paper repository.

## Own 10 s quote age plus the usable flag

The engine's own 10-second quote-age gate holds, and market-data's `usable: true` is also required to enter. Code: `quote_age_10s_plus_usable`. Paper desk: config/risk.yaml S.max_quote_age_s: 10 (line 31) and src/wt/live/runner_s.py line 1383 at 96b66c09 give the 10-second age gate; no `usable` flag is read.

## Entries are day orders with a short TTL

Entries are day orders carrying a time to live of 1 to 600 seconds; a resting entry is withdrawn when it expires. Code: `entry_tif_day_ttl`. Paper desk: config/risk.yaml and src/wt/live/runner_s.py at 96b66c09 set no time to live on an entry order; the paper entry rests until it fills, is cancelled, or the session ends.

## Levels need clean bars

A root whose pre-market minutes or daily bars carry any `BARS_GAP`, `BARS_GAP_UNCHECKED` or `SPLIT_SUSPECT` code is excluded from the day's candidates and its levels are not computed. Code: `levels_bars_quality`. Paper desk: src/wt/live/runner_o.py and src/wt/options/levels.py at 96b66c09 compute levels from whatever bars return, with no quality check.

## Consequences

- The parity report lists each code with a count per session. A session passes when its four decision fields are
  identical and every execution count sits under a code above.
- A new execution difference found during a replay is not added to this record afterwards; the replay is recorded
  as failed and a new decision is proposed.
- This record does not say any strategy is profitable, and it changes no engine rule.
