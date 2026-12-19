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
has lines (AGENTS.md rule 10). No dollar figure and no account number is written in this repository: the arming
figures and the paper balance are in the owner's private file **`paper-figures.json`** (on the host at
`/srv/quantdesk/policy/paper-figures.json`, root-owned, written by the owner alone, never in a repository), and this
record names it by its sha256, which the owner writes below when he accepts. The record cannot be accepted while the
hash is not written.

| Figure | Value | Source |
|---|---|---|
| First armed paper session | 2026-12-23 | D-032 item 10, Q10 |
| Last session | the session before the swap to live (D-032 item 8, design section 13) | D-032 |
| Engine armed | `options_clone` (the only engine with a paper-desk comparison) | the owner confirms |
| Arming figures (every field of the arm form that holds a figure: `budgets[].usd` per engine, `per_trade_max_loss_usd`, `per_day_max_loss_usd`, `per_week_max_loss_usd`, `max_positions`, `max_gross_usd`) | the figures he would use live, in `paper-figures.json` under `arm` | D-032 item 9 |
| Paper account balance | the planned live funding, in `paper-figures.json` under `paper_balance_usd` | D-032 item 9, Q2 |
| sha256 of `paper-figures.json` | written by the owner at acceptance (64 hex digits) | the owner |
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
`FAIL`). A missing or unreadable input is `UNKNOWN`, never `PASS`. For R6 the owner's evening command (root)
alone reads `paper-figures.json`: it stages its sha256 and one boolean per field and arming (equal to the file or
not), never a figure, and research never sees the file. A file that is missing or unreadable is `UNKNOWN`; a staged
hash that differs from the one written above is `FAIL` (the figures changed); a field that differs is `FAIL`. The
report names the field, never a figure.

**B. Entries compared in both directions**, with the key, the bar rule and the multi-signal rule of QD-EXP-0003. A
QuantDesk entry is a clone decision line with `action` `entered` whose entered signal is the line's chosen one, and
an execution `entry` intent for it. Each of these is a difference:

- a paper-desk entry with no QuantDesk entry at its key;
- a QuantDesk entry with no paper-desk entry at its key (QuantDesk only);
- a QuantDesk entry the gateway refused or did not fill (an execution `refused` answer, or an entry with no `fill` or
  `partial_fill` by its own deadline) where the paper desk's entry at the key filled, and the reverse.

Each is **explained** only by codes of a `QD-DEC` record that is ACCEPTED when the session is scored (QD-DEC-0001's
execution differences and decision changes, QD-DEC-0004's `page_lost_fail_closed`, and any later accepted record),
through a fixed table of clone fields to codes, as in QD-EXP-0003. A gateway refusal is explained only by QD-DEC-0005's
`explained_refusals` (the owner's arming, kill, dollar limits and sizing caps, loss latches, entries-off pauses and
the rules QD-DEC-0001 registers), read from that record only while it is ACCEPTED, and only when every reason code of
the refusal is in it by its exact upper-case name. Any other code (a defect: an invalid intent, an account,
environment, journal or reconcile mismatch, a broker refusal, an unknown code) leaves the refusal unexplained, and
the session fails. An entry that did not fill with no refusal code is unexplained too. Every other difference is **unexplained**. There is no switch that widens or narrows
this: the departure QD-EXP-0003 makes from QD-DEC-0001 rule 2 is this record's rule too, because an armed desk is
compared on what it did.

**C. Exits compared in both directions.** For every key where both desks entered and both entries filled, the two
exits are compared by exit reason and exit bar. An exit present on one side and missing on the other at the
session's end (one desk still holds the position, the other is flat), a different reason, or a different bar is a
difference, explained only by the table below.

- **QuantDesk's exit** is the clone's plan for the key (its `signal_bar`, `root`, `setup` and `side` give the key):
  `exit_reason` and `exit_at`. `exit_reason` is the first rule of the clone's `decide.exit_reason` that applied, in
  its registered order (`flatten`, `day-loss`, `blind`, `stock-feed-stalled`, `chart`, `breakeven`, `premium`,
  `time`, `next-level`, `target`), or `broker-stop` when the stop resting at the broker filled; `exit_at` is then the
  broker's fill time of the protect leg, as execution's journal records it.
- **The paper desk's exit**, by field name only, from `trading-lab-research@96b66c09`: its plan file
  `var/options/plans/plan_<trade_id>.json` (`src/wt/oms/options.py` lines 86 to 100, the `OptionPlan` fields at
  lines 35 to 69) gives `signal_bar`, `root`, `setup`, `side` (the key), `state`, `exit_reason` and `exit_at`; its
  journal row `trade_closed` (`src/wt/oms/options.py` lines 390 to 407) gives `trade_id`, `state`, `exit_reason`
  and `broker_stop`, and holds no exit time. Its `exit_reason` is the first rule of `exit_reason` in
  `src/wt/live/runner_o.py` lines 823 to 852 (the same ten names in the same order), or, when a sell resting at the
  broker filled, `target` (a resting target) or `broker-stop` (a resting stop) (`src/wt/oms/options.py` lines 293
  and 317); a later reason never replaces the first (line 300). `exit_at` is the time its poll saw the exit filled
  (line 299), not the broker's fill time.
- **The exit bar** is the clock-aligned 2-minute bar of QD-EXP-0003 that contains the exit time (a bar holds the
  times from its start, inclusive, to its end, exclusive, and is named by its end). A broker stop filled mid-bar is
  in the bar that contains its fill timestamp. No neighbouring-bar tolerance is added, the paper desk's poll delay
  included: a difference it causes is a difference, explained only by a code a later accepted record registers.
- **The table** (fixed now; a pair not in it is unexplained, and a code explains only while an ACCEPTED record
  registers it):

| QuantDesk | Paper desk | Explained by |
|---|---|---|
| `broker-stop` | `premium`, `breakeven` or `broker-stop`, at any bar | `option_resting_stop` |
| `flatten`, at a bar before the paper desk's exit | any reason, or still open at the session's end | `flat_deadline`, or `expiry_cutoff` when the contract expires that day |
| any reason, exit not filled by the session's end | flat | `collared_exit` only when execution's journal shows the collared limit sent and unfilled; otherwise unexplained |

**Cascade.** A session's positions are grouped in chains: the trades of one root in the session, in time order.
After the first difference in a chain (in an entry, a fill or an exit), every later divergence in the same chain
that follows from it (the exit of an entry that differed; a later entry one desk could not take, or could, because
it held a position the other did not) is attributed to that first difference and takes its status, explained or
unexplained; it is not counted again. A divergence in another chain is counted on its own. The report gives each
chain's first difference and the count of attributed ones.

**Verdict.** One of `pass`, `fail`, `insufficient` or `not_armed`, written once per full session.

- `not_armed`: execution was not armed under `env: paper` at any moment of the session's entry window, by its own
  records. Recorded, never scored, never a pass; no check is run.
- `fail`: any check of R1 to R6 is `FAIL` (or `REVIEW`), or any entry or exit difference is unexplained. The owner
  decided this on 2026-12-19: an unexplained entry or exit difference fails the session.
- `insufficient`: no `FAIL` and no unexplained difference, but a check is `UNKNOWN` (for example R1, R3, R4 or R5
  before execution PR 7b, which the owner allows on Wed 23), an input is missing, or the session was armed for part
  of its entry window only.
- `pass`: every check `PASS` and every difference explained.

**Stop rule.** A `FAIL` on R1 or R3 means the owner disarms before the next session until the cause is known (design
section 19.3); the following sessions are `not_armed` until he arms again. Three `fail` sessions in a row are put to
the owner in the report's first line.

**Reported, never a criterion.** Fills on both sides, slippage in basis points, stops hit, exits by reason, and P&L
per trade and per session for both desks, marked "paper, rehearsal evidence only". No price, symbol or account
number appears (AGENTS.md rule 9). P&L stays descriptive (the owner, 2026-12-19): a P&L difference is never a
difference under B or C and never changes a verdict.

**Power.** No pass threshold is set for the record as a whole; it is not a test of an edge. Each session's verdict
says whether that session ran as live must; the count of `pass`, `fail` and `insufficient` sessions is reported to
the owner, who decides what it means for the swap.

## Run record

Append-only: a re-run gets a new experiment id.
