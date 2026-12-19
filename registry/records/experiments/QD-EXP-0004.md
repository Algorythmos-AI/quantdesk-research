---
id: QD-EXP-0004
title: Armed paper sessions of the Options Clone on the owner's own Alpaca paper account, against the paper desk
status: PROPOSED
date: "2026-12-19"
decision: QD-DEC-0001
hypotheses: []
engine: options_clone
first_session: "2026-12-23"
superseded_by: null
superseded_from: null
---

## Figures for the owner

Every figure here is the owner's, fixed when he accepts this record and never changed once the first armed session
has lines (AGENTS.md rule 10). The record cannot be accepted while any `<owner-set>` remains.

| Figure | Value | Source |
|---|---|---|
| First armed paper session | 2026-12-23 | D-032 item 10, Q10 |
| Last session | the session before the swap to live (D-032 item 8, design section 13) | D-032 |
| Engine armed | `options_clone` (the only engine with a paper-desk comparison) | the owner confirms |
| Arming figures (every dollar figure of the arm form) | `<owner-set>`: the figures he would use live | D-032 item 9 |
| Paper account balance | `<owner-set>`: the planned live funding | D-032 item 9, Q2 |
| Options level | exactly 2, on paper and live | QD-DEC-0005 item 6; the owner, 2026-12-19 |

## Records it rests on

QD-DEC-0001 (the registered differences every comparison here is explained against), QD-DEC-0004 (a lost critical
page stops entries) and QD-DEC-0005 (execution verifies the broker account before it sends anything; the options
level is exactly 2). D-032 (infra `docs/decisions/D-032-paper-account.md`) is the owner's decision to trade the paper
account.

**It supersedes QD-EXP-0003 from 2026-12-23.** An armed session is not a disarmed rehearsal: from the first armed
session QD-EXP-0003 scores nothing more. When the owner accepts this record, QD-EXP-0003's front matter is set to
`superseded_by: QD-EXP-0004` and `superseded_from: "2026-12-23"` in the same commit, so QD-EXP-0003 writes its
closing report on 2026-12-23 instead of scoring armed days as `insufficient`.

## Question

On the owner's own paper account, with execution armed and every order sent to the broker, does the desk run each
session as it must run live: every fill protected at the broker in time, every exit a collared limit, no orphan or
duplicate order, a clean end-of-day reconcile, the expected pages delivered, on paper and armed as the owner set it,
and do its entries and exits differ from the paper desk's only where an accepted `QD-DEC` code says they may?

This record is **rehearsal evidence only**. Paper sessions do not count toward P5's clean sessions or any `QD-`
evidence gate (D-032 item 10, Q7), and nothing in its results is evidence that the desk may go live. Infra
`docs/design/paper-account.md` section 14 lists what paper does not prove (fills, stop triggers, do-not-exercise, the
live account's rules); none of it is claimed here.

## Session selection (fixed before any result is viewed)

1. Every regular full session from 2026-12-23 to the last session above, in calendar order, by the exchange calendar
   staged each evening exactly as QD-EXP-0003 rule 2 reads it (each evening's own window, an append-only archive,
   the union over the span; a day no archived window covers is refused and named). Half days and closed days are
   not scored. No session is chosen by its outcome.
2. A session counts only when execution was armed by the owner for it, under `env: paper`, by execution's own
   `control@1` arm and disarm records (the authority). A full session with no arming is `not_armed`: recorded, not
   scored, and not a pass.
3. Sessions are scored in order, once each; a result is written once and never replaced; a later session is refused
   while an earlier full session has no result, as in QD-EXP-0003 rule 4.
4. From the swap to live (or a later ACCEPTED record named in `superseded_by`, from `superseded_from`), this record
   is `closed`: one closing report, no verdict, and nothing after it is scored under this id.

## Inputs per session (copies, staged by the owner's evening command; research never opens a live file)

- The paper robustness report's inputs (infra design section 19.1): execution's hash-chained journal (a broken chain
  makes every check `UNKNOWN`), its trade store, latches, `reconcile_block.json`, `pager-check.json`, the end-of-day
  result file and the page ledger (section 19.0, execution PR 7b), and the api's snapshots, audit rows and relay
  records.
- The clone's decision file and journal, as in QD-EXP-0003.
- The paper desk's decision file and its trade records of the same session, read as written; their file names are
  checked against the session as in QD-EXP-0003.
- A staging manifest with each staged file's non-blank line count; the scorer refuses inputs whose counts differ.

## Measure and pass criterion (fixed before any result is viewed)

Each scored session gets one verdict: `pass`, `fail` or `insufficient`.

**A. The robustness checks R1 to R6** of infra design section 19.2, each answering `PASS`, `FAIL`, `UNKNOWN` (or
`REVIEW` for R2's listed stock exception, which an options engine never produces; any `REVIEW` here is read as
`FAIL`). A missing or unreadable input is `UNKNOWN`, never `PASS`.

**B. Entries compared in both directions**, with the key, the bar rule and the multi-signal rule of QD-EXP-0003:

- a paper-desk entry with no QuantDesk entry at its key, and
- a QuantDesk entry (a clone decision line with `action` `entered` whose entered signal is the line's chosen one, and
  an execution `entry` intent for it) with no paper-desk entry at its key,

are each **explained** only by codes of a `QD-DEC` record that is ACCEPTED when the session is scored (QD-DEC-0001's
execution differences and decision changes, QD-DEC-0004's `page_lost_fail_closed`, and any later accepted record),
through a fixed table of clone fields to codes, as in QD-EXP-0003. Every other difference is **unexplained**. There is
no switch that widens or narrows this: the departure QD-EXP-0003 makes from QD-DEC-0001 rule 2 is this record's rule
too, because an armed desk is compared on what it did.

**C. Exits compared in both directions.** For every key where both desks entered and both entries filled, the two
exits are compared by exit reason and exit bar. An exit present on one side and missing on the other at the
session's end (one desk still holds the position, the other is flat), or a different reason, or a different bar, is
a difference, explained only as in B.

- QuantDesk's exit reason is the plan's `exit_reason`, as the clone's `decide.exit_reason` returns it in its
  registered order: `flatten`, `day-loss`, `blind`, `stock-feed-stalled`, `chart`, `breakeven`, `premium`, `time`,
  `next-level`, `target`. A stop that rested at the broker and filled is read from execution's journal, from the
  protect leg's fill.
- **Not yet fixed: the paper desk's side.** Research holds no shape for the paper desk's exit records: its decision
  file carries entries only. Before this record can be accepted, two things must be written into it: the paper desk's
  exit fields and reasons, read from its trade records at `trading-lab-research@96b66c09` by name and line, as
  QD-DEC-0001's references are; and the table of reason pairs to `QD-DEC` codes (for example `flat_deadline`,
  `eod_flatten_bid_minus_2c`, `collared_exit`, `option_resting_stop`, `expiry_cutoff`). Until both are written, this
  record cannot be accepted, and no exit is scored.

**Verdict.**

- `fail`: any check of R1 to R6 is `FAIL` (or `REVIEW`), or any entry or exit difference is unexplained.
- `insufficient`: no `FAIL` and no unexplained difference, but a check is `UNKNOWN` (for example R1, R3, R4 or R5
  before execution PR 7b, which the owner allows on Wed 23), an input is missing, or the session was not armed for
  its whole entry window.
- `pass`: every check `PASS` and every difference explained.

**Stop rule.** A `FAIL` on R1 or R3 means the owner disarms before the next session until the cause is known (design
section 19.3); the following sessions are `not_armed` until he arms again. Three `fail` sessions in a row are put to
the owner in the report's first line.

**Reported, never a criterion.** Fills on both sides, slippage in basis points, stops hit, exits by reason, and P&L
per trade and per session for both desks, marked "paper, rehearsal evidence only". No price, symbol or account
number appears (AGENTS.md rule 9). A P&L difference is never a
difference under B or C and never changes a verdict.

**Power.** No pass threshold is set for the record as a whole; it is not a test of an edge. Each session's verdict
says whether that session ran as live must; the count of `pass`, `fail` and `insufficient` sessions is reported to
the owner, who decides what it means for the swap.

## Run record

Append-only: a re-run gets a new experiment id.
