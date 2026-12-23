---
id: QD-DEC-0005
title: Execution verifies the broker account at start and sends nothing until it does
status: ACCEPTED
date: "2026-12-19"
explained_refusals:
- code: NOT_ARMED
  why: "the owner has not armed, or has disarmed, and only outside a paper arming the journal holds"
- code: ARM_NOT_STARTED
  why: "before the window of the owner's arming opens"
- code: ARM_EXPIRED
  why: "after the window of the owner's arming ends"
- code: KILL_2
  why: "the owner's kill, state 2 (only the owner's kill files)"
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
- code: OUTSIDE_ENTRY_WINDOW
  why: "after the flat-before-close cut (QD-DEC-0001 `flat_deadline`)"
- code: EXPIRY_NO_OPENINGS
  why: "no opening on an expiring contract late in its day (QD-DEC-0001 `expiry_cutoff`)"
- code: QUOTE_CROSSED_OR_LOCKED
  why: "a crossed or locked quote (QD-DEC-0001 `blocking_quote_check`)"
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
`explained_refusals`, matched by its exact upper-case name.

**The principle (one rule for every code).** A refusal is explained only when it comes from a limit or rule the
owner set, or registered, that the paper desk lacks by design: his arming and disarming, his kill, his size and
position limits, the loss latches, and the rules QD-DEC-0001 registers. A refusal caused by a fault in QuantDesk or in
anything it depends on (the pager, a lost page, market-data's entitlement, the broker's clock, the exchange calendar,
a journal, a reconcile, an account check) is **unexplained** and fails the session, whatever its cause, because the
paper sessions treat paper as live and exist to find exactly those faults. A page lost or a pager down on paper is
therefore a failed session even though QD-DEC-0004 makes entries stop correctly; the stop is right, and the fault
behind it is what the session reports. The owner reviews this list at acceptance.

**Latches.** A loss latch whose file cannot be read must not pass for a real one. Execution refuses an unreadable
latch with its own code `LATCH_UNREADABLE` (quantdesk-execution #48), and every later refusal while it stands
carries both `DISARMED_LATCH` and `LATCH_UNREADABLE` until the owner re-arms (the disarm record's reason stays
`LATCH`). `LATCH_UNREADABLE` is not in the list, so the all-codes rule fails those sessions with no special case.
Before #48 an unreadable latch file is journaled as `LATCH_<its name>` (`risk/latches.py:89`, `risk/guard.py:130`)
and cannot be told from a real one: `LATCH_*` and `DISARMED_LATCH` are explained only when the session's staged
execution version is a build that includes #48 (the scorer's list of such builds is empty until #48's merge commit
is known).

**Emission sites.** A code is explained only if **every** place execution can emit it is an owner-set limit or rule;
one emission site that is a fault makes the code unexplained. Every code below was checked against every site in
quantdesk-execution `origin/integration` 52d178e and its branches `fix/core-0.3.1-roles` 8a4bb87,
`fix/position-intent` 11f7eda, `fix/calendar-stale-arming` c98e1d6 and `fix/latch-unreadable` 2db3b95 (the guard,
quote, kill and margin code is the same on all five except `risk/guard.py:130`, which #48 replaces at lines 130 to
135), and against core's `safety.arming_violations` (`safety.py:233`, quantdesk-core `origin/integration` 3285dcd).
Lines are integration's. The sites found and why each code is or is not explained:

| Code | Emission sites | Why it is explained |
|---|---|---|
| `NOT_ARMED` | core `safety.py:238` (no arming record), reached from `risk/guard.py:123`; after a restart a restore refused at `gateway.py:849` to 861 (`fix/latch-unreadable` `gateway.py:925` to 940) leaves no arming while the journal's arm still covers the window | the owner has not armed, or has disarmed. Inside a paper arming the journal holds it is a refused restore, a fault: unexplained there (QD-EXP-0004's scorer reads it so) |
| `ARM_NOT_STARTED` | core `safety.py:244` | before the window of the owner's arming opens |
| `ARM_EXPIRED` | core `safety.py:246` | after the window of the owner's arming ends |
| `KILL_2` | `risk/guard.py:129` from the kill files (`kill/controller.py:58` to 63), which only the owner writes (api `control.py:406`, infra `bin/qd-kill`); the gateway's own floor is state 1 only | the owner's kill, state 2 |
| `KILL_3` | `risk/guard.py:129`, as `KILL_2` | the owner's kill, state 3 |
| `SIZE_ZERO` | `risk/guard.py:188`; `gateway.py:1974` when a decision is refused with no code; the inputs are the owner's arming and the broker's fresh account (an unreadable account is `ACCOUNT_UNREADABLE`, `risk/guard.py:120` to 121) | the owner's budget, per-trade loss or gross limit, the 0.25 x equity cap or buying power leaves no contract (`risk/sizing.py`) |
| `MAX_POSITIONS` | `risk/guard.py:166` | the owner's `max_positions` is reached |
| `CONCENTRATION` | `risk/guard.py:186` | one symbol would exceed its share of the owner's `max_gross_usd` |
| `MARGIN_DEFICIT` | `risk/margin.py:54`, from `risk/guard.py:190` | the broker's buying power does not cover it (QD-DEC-0001 `buying_power_sizing`) |
| `ALREADY_HELD` | `risk/guard.py:139` | QuantDesk never adds to a symbol it holds |
| `LATCH_DAY` | `risk/guard.py:130` from `risk/latches.py:78` to 99; before #48 also an unreadable `day` file (`risk/latches.py:89`) | the day-loss latch, on a build with #48 only |
| `LATCH_WEEK` | `risk/guard.py:130` from `risk/latches.py:78` to 99, an unreadable file included before #48 | the week-loss latch, on a build with #48 only |
| `LATCH_CORRELATED` | `risk/guard.py:130` from `risk/latches.py:78` to 99, an unreadable file included before #48 | the correlated-loss latch, on a build with #48 only |
| `LATCH_STOP_SLIPPAGE` | `risk/guard.py:130` from `risk/latches.py:78` to 99, an unreadable file included before #48 (tripped at `gateway.py:1517`) | the stop-slippage latch, on a build with #48 only |
| `LATCH_ENGINE` | `risk/guard.py:130` from `risk/latches.py:78` to 99, an unreadable file included before #48 | the engine's own latch, on a build with #48 only |
| `DISARMED_LATCH` | `risk/guard.py:127` from `gateway.py:1432` and `1454` (a latch tripped); on #48 also `fix/latch-unreadable` `gateway.py:750` to 752 (unreadable latches), always beside `LATCH_UNREADABLE` | a loss latch disarmed trading, on a build with #48 only |
| `OUTSIDE_ENTRY_WINDOW` | `risk/guard.py:156` | after the flat-before-close cut (QD-DEC-0001 `flat_deadline`) |
| `EXPIRY_NO_OPENINGS` | `risk/guard.py:158` | no opening on an expiring contract late in its day (QD-DEC-0001 `expiry_cutoff`) |
| `QUOTE_CROSSED_OR_LOCKED` | `risk/guard.py:107` | a crossed or locked quote (QD-DEC-0001 `blocking_quote_check`) |
| `SPREAD_TOO_WIDE` | `risk/guard.py:111` | the spread is over the limit (QD-DEC-0001 `blocking_quote_check`) |
| `PRICE_COLLAR` | `risk/guard.py:113` | the limit is outside the collar (QD-DEC-0001 `blocking_quote_check`) |

Codes taken off the list because one of their sites is a fault:

- `MARKET_WIDE_HALT` (`risk/guard.py:137`): `quotes.py:62` to 66 answers "halted" when market-data cannot be read.
  A real market-wide halt stops the paper desk too, so it makes no difference to score.
- `KILL_1` (`risk/guard.py:129`): `kill/controller.py:61` floors the kill at state 1 on that same market-halt
  answer and when the engine's heartbeat is lost.
- `HALTED` (`risk/guard.py:103`): `quotes.py:51` reads every halt state but `trading`, `unknown` included, as halted.
- `QUOTE_MISSING` (`risk/guard.py:91`): `quotes.py:59` returns no quote on any read or parse error.
- `QUOTE_STALE` (`risk/guard.py:99`): a feed that stops delivering.
- `QUOTE_NOT_USABLE` (`risk/guard.py:105`): market-data's `usable` is false on its own quality codes, a stream gap
  included (market-data `service.py:400` to 405).
- `QUOTE_BEFORE_OPEN` (`risk/guard.py:101`): after the open, a quote from before it is a feed that has not delivered.
- `QUOTE_FUTURE_DATED` (`risk/guard.py:97`): a clock or feed fault.
- `DISARMED_OWNER` (`risk/guard.py:127`): `OWNER` is also execution's fallback for a disarm code it does not know
  (`gateway.py:638`) and the genesis disarm of a new journal (`outbox/journal.py:124`), while the owner's own disarm
  through the api never reaches execution's journal (`gateway.py` `_read_arm` only drops the arming). The owner's
  disarm is read from the api's audit rows instead (QD-EXP-0004 rule 2).
- `ORDER_RATE` (`risk/guard.py:160`): not an owner-set limit. `max_orders_per_minute` is execution's own constant
  (`risk/limits.py:30`), and a loop that sends too often reaches it.

Every other code is a defect and stays **unexplained** (the session fails), among them `INTENT_INVALID`,
`ENGINE_NOT_AUTHENTICATED`, `ENGINE_UNKNOWN`, `INTENT_NOT_TODAY`, `DUPLICATE_TERMS_DIFFER`, every `ACCOUNT_*` code
(including this record's `ACCOUNT_UNVERIFIED`), `ENV_MISMATCH`, `CLOCK_NAIVE`, `JOURNAL_FAILURE`,
`DISARMED_JOURNAL_FAILURE`, `DISARMED_RECONCILE_MISMATCH`, `DISARMED_CLOCK_SKEW`, `DISARMED_CONTRACT_MISMATCH`,
`DISARMED_ARM_SOURCE_UNREACHABLE`, `KILL_UNREADABLE`, `LEASE_NOT_HELD`, `RECONCILE_UNCLEAN`, `BROKER_VIEW_STALE`,
`ENGINE_HEARTBEAT_LOST`, `OUTCOME_UNKNOWN`, `MARKET_CLOSED`, the `ENTRY_*` shape codes, `MARGIN_UNREADABLE`,
`LATCH_UNPROTECTED`, `LATCH_UNREADABLE`, `QUOTE_FEED_NOT_ALLOWED`, the ten codes above, `SEND_FAILED`, the faults of QuantDesk's
dependencies `PAGE_LOST`, `PAGER_UNAVAILABLE`, `PREDECESSOR_PAGE_UNCLAIMED`, `ENTITLEMENT_LOST`,
`DISARMED_ENTITLEMENT_LOST`, `BROKER_CLOCK_STALE`, `CALENDAR_STALE` and `CALENDAR_NOT_COVERED`, a broker's 4xx refusal,
and any code not listed.
