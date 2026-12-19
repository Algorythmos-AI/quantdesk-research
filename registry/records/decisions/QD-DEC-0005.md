---
id: QD-DEC-0005
title: Execution verifies the broker account at start and sends nothing until it does
status: PROPOSED
date: "2026-12-19"
explained_refusals:
- code: NOT_ARMED
  why: "the owner has not armed, or has disarmed: arming is his alone (core `safety.arming_violations`)"
- code: ARM_NOT_STARTED
  why: "before the window of the owner's arming opens"
- code: ARM_EXPIRED
  why: "after the window of the owner's arming ends"
- code: DISARMED_OWNER
  why: "the owner disarmed (`risk/guard.py` `DISARMED_` + the disarm reason)"
- code: KILL_1
  why: "the owner's kill, state 1 (`risk/guard.py`)"
- code: KILL_2
  why: "the owner's kill, state 2"
- code: KILL_3
  why: "the owner's kill, state 3"
- code: SIZE_ZERO
  why: "the owner's budget, per-trade loss or gross limit, the 0.25 x equity cap or buying power leaves no contract (`risk/guard.py`, `risk/sizing.py`)"
- code: MAX_POSITIONS
  why: "the owner's `max_positions` is reached"
- code: CONCENTRATION
  why: "one symbol would exceed its share of the owner's `max_gross_usd`"
- code: MARGIN_DEFICIT
  why: "the broker's buying power does not cover it (QD-DEC-0001 `buying_power_sizing`; `risk/margin.py`)"
- code: ORDER_RATE
  why: "the orders-per-minute limit"
- code: ALREADY_HELD
  why: "QuantDesk never adds to a symbol it holds"
- code: LATCH_DAY
  why: "the day-loss latch (`risk/latches.py`)"
- code: LATCH_WEEK
  why: "the week-loss latch"
- code: LATCH_CORRELATED
  why: "the correlated-loss latch"
- code: LATCH_STOP_SLIPPAGE
  why: "the stop-slippage latch"
- code: LATCH_ENGINE
  why: "the engine's own latch"
- code: DISARMED_LATCH
  why: "a loss latch disarmed trading (`gateway.py`, `DisarmReason.LATCH`)"
- code: PAGE_LOST
  why: "a priority-5 page could be neither sent nor spooled: entries off (QD-DEC-0004; `gateway.py` `entries_off`)"
- code: PAGER_UNAVAILABLE
  why: "the pager cannot be reached: entries off until it answers"
- code: PREDECESSOR_PAGE_UNCLAIMED
  why: "a priority-5 page an earlier instance raised is not yet claimed: entries off (execution #43, #44, #45)"
- code: ENTITLEMENT_LOST
  why: "the market-data entitlement is lost: entries off"
- code: DISARMED_ENTITLEMENT_LOST
  why: "the same, as a disarm"
- code: BROKER_CLOCK_STALE
  why: "the broker's clock is not being read: entries off"
- code: CALENDAR_STALE
  why: "the exchange calendar was not fetched today: arming refused (execution #45)"
- code: CALENDAR_NOT_COVERED
  why: "the exchange calendar does not cover the session (`risk/guard.py`)"
- code: OUTSIDE_ENTRY_WINDOW
  why: "after the flat-before-close cut (QD-DEC-0001 `flat_deadline`)"
- code: EXPIRY_NO_OPENINGS
  why: "no opening on an expiring contract late in its day (QD-DEC-0001 `expiry_cutoff`)"
- code: MARKET_WIDE_HALT
  why: "a market-wide halt (QD-DEC-0001 `halt_pause`)"
- code: HALTED
  why: "the name is halted (QD-DEC-0001 `halt_pause`)"
- code: QUOTE_MISSING
  why: "no usable quote (QD-DEC-0001 `blocking_quote_check`)"
- code: QUOTE_STALE
  why: "the quote is too old (QD-DEC-0001 `quote_max_age`)"
- code: QUOTE_NOT_USABLE
  why: "the quote cannot be used (QD-DEC-0001 `blocking_quote_check`)"
- code: QUOTE_CROSSED_OR_LOCKED
  why: "a crossed or locked quote (QD-DEC-0001 `blocking_quote_check`)"
- code: QUOTE_BEFORE_OPEN
  why: "the quote predates the session (QD-DEC-0001 `blocking_quote_check`)"
- code: QUOTE_FUTURE_DATED
  why: "a future-dated quote is never fresh (QD-DEC-0001 `future_dated_quote`)"
- code: SPREAD_TOO_WIDE
  why: "the spread is over the limit (QD-DEC-0001 `blocking_quote_check`)"
- code: PRICE_COLLAR
  why: "the limit is outside the collar (QD-DEC-0001 `blocking_quote_check`)"
---

## Context

D-032 lets QuantDesk trade the owner's own paper account before the live key. The environment now comes from the
owner's account policy, so a wrong key, a wrong host or a wrong account is possible in a way it was not when only one
environment existed. Execution checks the account at arming, at 09:20 and before every entry, but never at start, and
exits, stops and flattens are sent without any account check.

The owner's answers of 2026-12-19 (D-032, infra `docs/decisions/D-032-paper-account.md`) that this record builds on:
the options level is exactly 2 on both the paper and the live account; the egress proxy drops the paper trading host
at the swap to live; D-032's reworded items 3, 6, 9 and 11 are accepted. Infra `docs/design/paper-account.md`
section 20 drafted this record as QD-DEC-0004; the id went to the lost-page record (QD-DEC-0004), so it is
QD-DEC-0005.

## Decision

1. At start, before the lease and the trade stream, execution reads the broker account with the policy's key on the
   policy's host (at most 3 tries in about 30 s).
2. A read whose account number violates the policy (`ACCOUNT_MISMATCH`, `ACCOUNT_DENYLISTED`, `ACCOUNT_IS_PAPER`,
   `ACCOUNT_NOT_PAPER`, `ACCOUNT_REF_NOT_ALLOWED`) refuses to start, pages URGENT with the codes, and sends nothing.
3. Until **the process that sends** has verified the account, the broker adapter refuses **every** send: entries,
   exits, stops, cancels, flattens and **do-not-exercise instructions**, from `serve` or from any job
   (`ACCOUNT_UNVERIFIED`). A serve that cannot read the account at start stays up unverified (entries off, arming
   refused) until a poll's own read passes; a job that sends (the expiry sweep) verifies first and exits refused if it
   cannot. A failing read refuses as in 2.
4. Under `env: paper` an account number without the paper prefix is `ACCOUNT_NOT_PAPER`, refused at arming, at 09:20,
   before every entry and at start.
5. The journal header's `account_ref` must equal the policy's (`JOURNAL_ACCOUNT_MISMATCH`, no start).
6. F5 requires both of the account's options levels to **equal** execution's `Limits.account_options_level` (2)
   (today: at least 2) on the paper and on the live account alike, so an account with a higher level than planned
   refuses arming and entries (`ACCOUNT_FACTS_MISMATCH`).
7. No trading number, dollar limit, sizing rule, stop rule or exit rule changes.

## Consequences

- While the broker cannot be read after a restart, nothing is sent; the broker-resting stops keep protecting open
  positions, as they do in any broker outage. Once the broker answers, the check rides the poll's existing read and
  adds no delay to exits.
- A key that opens another account can never send an order, an exit included.
- Measured by the daily paper robustness report (infra `docs/design/paper-account.md` section 19) and by named
  red/green tests in core and execution.

## Gateway refusals counted as explained

Armed on paper (QD-EXP-0004), the gateway may refuse an entry the paper desk took. A refusal is an **explained**
difference only while this record is ACCEPTED and **every** code of the refusal is in the front matter's
`explained_refusals`, matched by its exact upper-case name. These are the owner's safety limits and pauses, and the
rules QD-DEC-0001 registers, which the paper desk does not have. Codes are taken from execution at
`origin/integration` (`gateway.py`, `risk/guard.py`, `risk/latches.py`, `risk/margin.py`, core `safety.py` at
02c738d) and execution #43, #44 and #45.

| Code | Why it is explained |
|---|---|
| `NOT_ARMED` | the owner has not armed, or has disarmed: arming is his alone (core `safety.arming_violations`) |
| `ARM_NOT_STARTED` | before the window of the owner's arming opens |
| `ARM_EXPIRED` | after the window of the owner's arming ends |
| `DISARMED_OWNER` | the owner disarmed (`risk/guard.py` `DISARMED_` + the disarm reason) |
| `KILL_1` | the owner's kill, state 1 (`risk/guard.py`) |
| `KILL_2` | the owner's kill, state 2 |
| `KILL_3` | the owner's kill, state 3 |
| `SIZE_ZERO` | the owner's budget, per-trade loss or gross limit, the 0.25 x equity cap or buying power leaves no contract (`risk/guard.py`, `risk/sizing.py`) |
| `MAX_POSITIONS` | the owner's `max_positions` is reached |
| `CONCENTRATION` | one symbol would exceed its share of the owner's `max_gross_usd` |
| `MARGIN_DEFICIT` | the broker's buying power does not cover it (QD-DEC-0001 `buying_power_sizing`; `risk/margin.py`) |
| `ORDER_RATE` | the orders-per-minute limit |
| `ALREADY_HELD` | QuantDesk never adds to a symbol it holds |
| `LATCH_DAY` | the day-loss latch (`risk/latches.py`) |
| `LATCH_WEEK` | the week-loss latch |
| `LATCH_CORRELATED` | the correlated-loss latch |
| `LATCH_STOP_SLIPPAGE` | the stop-slippage latch |
| `LATCH_ENGINE` | the engine's own latch |
| `DISARMED_LATCH` | a loss latch disarmed trading (`gateway.py`, `DisarmReason.LATCH`) |
| `PAGE_LOST` | a priority-5 page could be neither sent nor spooled: entries off (QD-DEC-0004; `gateway.py` `entries_off`) |
| `PAGER_UNAVAILABLE` | the pager cannot be reached: entries off until it answers |
| `PREDECESSOR_PAGE_UNCLAIMED` | a priority-5 page an earlier instance raised is not yet claimed: entries off (execution #43, #44, #45) |
| `ENTITLEMENT_LOST` | the market-data entitlement is lost: entries off |
| `DISARMED_ENTITLEMENT_LOST` | the same, as a disarm |
| `BROKER_CLOCK_STALE` | the broker's clock is not being read: entries off |
| `CALENDAR_STALE` | the exchange calendar was not fetched today: arming refused (execution #45) |
| `CALENDAR_NOT_COVERED` | the exchange calendar does not cover the session (`risk/guard.py`) |
| `OUTSIDE_ENTRY_WINDOW` | after the flat-before-close cut (QD-DEC-0001 `flat_deadline`) |
| `EXPIRY_NO_OPENINGS` | no opening on an expiring contract late in its day (QD-DEC-0001 `expiry_cutoff`) |
| `MARKET_WIDE_HALT` | a market-wide halt (QD-DEC-0001 `halt_pause`) |
| `HALTED` | the name is halted (QD-DEC-0001 `halt_pause`) |
| `QUOTE_MISSING` | no usable quote (QD-DEC-0001 `blocking_quote_check`) |
| `QUOTE_STALE` | the quote is too old (QD-DEC-0001 `quote_max_age`) |
| `QUOTE_NOT_USABLE` | the quote cannot be used (QD-DEC-0001 `blocking_quote_check`) |
| `QUOTE_CROSSED_OR_LOCKED` | a crossed or locked quote (QD-DEC-0001 `blocking_quote_check`) |
| `QUOTE_BEFORE_OPEN` | the quote predates the session (QD-DEC-0001 `blocking_quote_check`) |
| `QUOTE_FUTURE_DATED` | a future-dated quote is never fresh (QD-DEC-0001 `future_dated_quote`) |
| `SPREAD_TOO_WIDE` | the spread is over the limit (QD-DEC-0001 `blocking_quote_check`) |
| `PRICE_COLLAR` | the limit is outside the collar (QD-DEC-0001 `blocking_quote_check`) |

Every other code is a defect and stays **unexplained** (the session fails), among them `INTENT_INVALID`,
`ENGINE_NOT_AUTHENTICATED`, `ENGINE_UNKNOWN`, `INTENT_NOT_TODAY`, `DUPLICATE_TERMS_DIFFER`, every `ACCOUNT_*` code
(including this record's `ACCOUNT_UNVERIFIED`), `ENV_MISMATCH`, `CLOCK_NAIVE`, `JOURNAL_FAILURE`,
`DISARMED_JOURNAL_FAILURE`, `DISARMED_RECONCILE_MISMATCH`, `DISARMED_CLOCK_SKEW`, `DISARMED_CONTRACT_MISMATCH`,
`DISARMED_ARM_SOURCE_UNREACHABLE`, `KILL_UNREADABLE`, `LEASE_NOT_HELD`, `RECONCILE_UNCLEAN`, `BROKER_VIEW_STALE`,
`ENGINE_HEARTBEAT_LOST`, `OUTCOME_UNKNOWN`, `MARKET_CLOSED`, the `ENTRY_*` shape codes, `MARGIN_UNREADABLE`,
`LATCH_UNPROTECTED`, `QUOTE_FEED_NOT_ALLOWED`, `SEND_FAILED`, a broker's 4xx refusal, and any code not listed.
