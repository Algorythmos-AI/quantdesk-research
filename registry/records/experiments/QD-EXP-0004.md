---
id: QD-EXP-0004
title: Armed paper sessions of the Options Clone on the owner's own Alpaca paper account, against the paper desk
status: ACCEPTED
date: "2026-12-19"
decision: QD-DEC-0001
hypotheses: []
engine: options_clone
first_session: "2026-12-23"
superseded_by: null
superseded_from: null
paper_figures_sha256: "0940776922f1e2a4472a3b87a082e75a47eb329830eb1fcd7fdb7b6ef6dd0ce3"
live_from: null
r1_protect_ceiling_s: 10
---

## Figures for the owner

Every figure here is the owner's, fixed when he accepts this record and never changed once the first armed session
has lines (AGENTS.md rule 10). No dollar figure and no account number is written in this repository: the arming
figures and the paper balance are in the owner's private file **`paper-figures.json`** (on the host at
`/srv/quantdesk/policy/paper-figures.json`, root-owned, 0600, written by the owner alone, never in a repository), and
this record names it by its sha256 in the front matter's `paper_figures_sha256`, which the owner writes when he
accepts. The file also holds `nonce`, 32 random bytes as 64 hex digits (`openssl rand -hex 32`), so the public hash
cannot be found by trying round dollar figures. The scorer refuses to run while `paper_figures_sha256` is `null`, and
the registry refuses this record ACCEPTED with it `null`.

| Figure | Value | Source |
|---|---|---|
| First armed paper session | 2026-12-24 (a half day, not scored) if the safety gates pass before it; first scored session 2026-12-28 | D-032 item 10, Q10; the owner, 2026-12-24 |
| Last session | the session before the swap to live (D-032 item 8, design section 13) | D-032 |
| Engine armed | `options_clone` (the only engine with a paper-desk comparison) | the owner confirms |
| Arming figures (every field of the arm form that holds a figure: `budgets[].usd` per engine, `per_trade_max_loss_usd`, `per_day_max_loss_usd`, `per_week_max_loss_usd`, `max_positions`, `max_gross_usd`) | the figures he would use live, in `paper-figures.json` under `arm` | D-032 item 9 |
| Paper account balance | the paper account's existing balance, left at about its size and **not** reset to the planned live funding (the arming figures above do the limiting); the figure is in `paper-figures.json` under `paper_balance_usd` | the owner, 2026-12-23, in place of D-032 item 9's balance and Q2 |
| sha256 of `paper-figures.json` (with its `nonce`) | `paper_figures_sha256` in the front matter, written by the owner at acceptance (64 hex digits) | the owner |
| Options level | exactly 2, on paper and live | QD-DEC-0005 item 6; the owner, 2026-12-19 |
| R1 ceiling: the most seconds from a fill to its stop resting at the broker | `r1_protect_ceiling_s` in the front matter, written by the owner at acceptance (`null` until then; R1 is `UNKNOWN` while it is) | the owner |

## Records it rests on

QD-DEC-0001 (the registered differences every comparison here is explained against), QD-DEC-0004 (a lost critical
page stops entries) and QD-DEC-0005 (execution verifies the broker account before it sends anything; the options
level is exactly 2). D-032 (infra `docs/decisions/D-032-paper-account.md`) is the owner's decision to trade the paper
account.

**It supersedes QD-EXP-0003 from 2026-12-24.** An armed session is not a disarmed rehearsal: from the first armed
session QD-EXP-0003 scores nothing more. When the owner accepts this record, QD-EXP-0003's front matter is set to
`superseded_by: QD-EXP-0004` and `superseded_from: "2026-12-24"` in the same commit, so QD-EXP-0003 writes its
closing report on 2026-12-28, the first full session from that date, instead of scoring armed days as `insufficient`.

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
   not scored. No session is chosen by its outcome. A half day, armed or not, gets no result and no verdict: the
   scorer logs it as `not_scored: half_day` and it never holds a later session back (rule 3). If the owner arms on a
   half day, that arming is not scored under this record (this rule: only full sessions are). A day that is not
   scored never ends a span: the next full session's span starts at the close of the previous full session, so the
   whole half day and the evenings around it (for 28 Dec 2026: from 23 Dec 16:00 New York) are that session's, and
   every disarm, arm, latch and page in them (rule 2) is scored there.
2. A session counts only when execution was armed by the owner for it, under `env: paper`, by execution's own
   `control@1` arm and disarm records (the authority). Preconditions, checked from those records: execution runs
   core v0.4.0 or later, whose `control@1` arm carries `env`, and the arm record says `"env": "paper"`. An arm record
   with no `env` (an older core) or with `"env": "live"` is not an arming under this record. The session's **entry
   window** is the clone's own, from `config/options_clone.yaml` `day.first_entry` to `day.last_entry` at the clone
   commit research pins (10:00 to 14:30 New York at `4f2ccbf`; a later pin's values are read from that pin, never
   typed here). Armed means an arming that counts covers that window: issued at or before `first_entry`, expiring
   after `last_entry`, with no disarm between. A full session with no arming that counts at any moment of the window
   is `not_armed`: recorded, not scored, and not a pass.
   **Owner's arms.** An arming counts only when it is the owner's. Each owner arm row of the api's audit log from the
   previous full session's close to this session's close, by the staged calendar in New York time (so an arm issued the
   evening before is read; staged each evening with action, time, actor kind, reason, and an arm record's `issued_at` and `env` only)
   must be matched by an arm in execution's journal under `env: paper` with the identical `issued_at`: the api writes
   the arm's `issued_at` to the second and execution journals the record unchanged, while the row's own time carries
   microseconds. A row staged without `issued_at` is matched on its own time cut to the second; a row whose staged
   `env` is not paper is never matched. Each journal arm matches at most one row. Only matched arms, with execution's disarms, can make the session
   armed: a paper arm in the journal that no owner row matches does not count. An owner arm row of that span
   at or before `last_entry` with no match (execution refused it, or took it under another `env`) makes the session
   `fail`, never `not_armed`. When the audit rows were staged (an empty file included), a paper arm in execution's
   journal issued in that span that no owner row matches is an arm not from the owner: the session is `fail`
   (`arm_not_from_owner`), never `not_armed`. A row is the owner's only when the api's owner route wrote it (signed
   in through Cloudflare Access, `via: access`; the console forwards the owner's Access token and holds no key that
   can arm). The evening command stages the actor of any other row (neither that route nor execution's gateway key)
   as `unknown`, and such a row never matches. A paper arm issued before the span (its row is outside the staged
   rows) that is still in force over the entry window cannot be matched either way: the session is at best
   `insufficient`, never `not_armed`. When the audit rows were not staged, or cannot be
   read, the session is at best `insufficient` (an input is missing), never `not_armed`.
   **Disarms.** Every disarm in execution's journal but its first line (below) is execution's own, with its
   `reason_code` (core's
   `DisarmReason`; a code it does not know is written as `OWNER`). Disarms are read over the same span as arms:
   from the previous full session's close to this session's close, in New York time, by the staged calendar (so the
   evening, weekend, holiday or half-day afternoon before the session is the session's; one after its close, the
   16:50 end-of-day reconcile's included, is the next session's, so no disarm counts for two sessions; R4 still
   reads that reconcile on its own day). One in that span for anything but a loss `LATCH` makes the session `fail`,
   never `not_armed`. A `LATCH` disarm is a loss only when
   all of these hold:
   - the execution build tells an unreadable latch apart (execution #48, merged as `455a27b`);
   - a refusal of the day names a loss latch (`LATCH_DAY`, `LATCH_WEEK`, `LATCH_ENGINE` or `LATCH_CORRELATED`);
   - no refusal names a standing or unreadable latch (`LATCH_UNPROTECTED`, `LATCH_STOP_SLIPPAGE`,
     `LATCH_UNREADABLE`);
   - the staged evidence was read and shows no standing latch: no `unprotected` latch file, and no
     `LATCH_UNPROTECTED` or `LATCH_STOP_SLIPPAGE` page in the ledger or the delivery latches.

   Otherwise it is a fault. The disarm record itself does not name the latch. The owner's own disarm through the
   api (from the audit rows below) is never a fault. It ends the arming, so a day the owner disarmed inside the
   entry window reads `partial`. Every disarm row of the api's audit log ends the arming in the same way, whatever
   its actor. One written by execution's key is execution's own disarm, read as one in its journal is (a fault unless
   a loss latch, and R4 and R5 read it, its page required; one in both places, the same code at its record's own
   time, is one disarm; a row of the span whose record is older than the span, an old record sent late, is still
   this session's, timed by the row); a row of the span whose actor the evening command staged as `unknown` (arm or disarm) makes the
   session at best `insufficient`. A build
   is named by the image digest (`sha256:...`) its running container was started from, as staged each evening, never
   by health's `version` (the package version, the same on every build) nor by a commit. The builds that count are
   research's `LATCH_BUILDS`, empty until **the owner, at acceptance, adds the digest of execution's main image of the
   release that carries `455a27b`** (execution #49); until then no latch code (`DISARMED_LATCH`, `LATCH_*`) is explained
   and every `LATCH` disarm is a fault. Beside it, research's `EVIDENCE_BUILDS` names the builds that write the
   end-of-day result every run and the page ledger (execution #47). It stays empty until **the owner, at acceptance,
   adds the digest of execution's main image of the release that carries #47**. Until then a missing end-of-day
   result is `UNKNOWN`, not `FAIL`, and R5 is never `PASS`. The owner's own disarm
   through the api never reaches execution's journal (execution only sees the arming gone), so it is read from the
   api's audit rows of the span, staged each evening as above. A `NOT_ARMED`
   refusal is explained only when the owner's own disarm is the latest arm or disarm row before it; with none
   (a restore refused after a restart, or the rows not staged) it is unexplained. `DISARMED_OWNER` is never
   explained (QD-DEC-0005): `OWNER` is execution's fallback for a code it does not know.
   **The journal's first line is not a disarm of the session.** Execution's `init` starts every new journal with one
   line, a disarm with reason `OWNER`, so that a new journal is never armed. It is no act of the gateway's: nothing
   was armed, `init` sends no page, and the api is not told. That one line is left out of every rule of this record
   that reads a disarm (this rule, R4 and R5, so no `DISARMED_OWNER` page is asked for it). It is left out only when
   all of these hold; otherwise it is read as any other disarm:
   - it is the first record of execution's staged arm and disarm records, which are staged whole and in the
     journal's order;
   - it holds exactly what the evening command stages of the line `init` writes: type `disarm`, reason `OWNER`, and
     a time in UTC written with `+00:00`, and no other field;
   - the staged evidence says the journal's hash chain verified from its first line. The line's account and actor are
     not staged, so they are not compared; the chain is what shows the line was not edited once another followed it.

   Nothing else is left out. Every other disarm stays a fault as written above: a later one with reason `OWNER`, a
   copy of the first line anywhere after it, a first record that differs in any way, and one the api's audit rows
   show execution sent.
3. Sessions are scored in order, once each; a result is written once and never replaced; a later session is refused
   while an earlier full session has no result, as in QD-EXP-0003 rule 4. A half day or a closed day is not a full
   session: it is never waited for. From QD-EXP-0003's `superseded_from` on,
   every full session gets a result under this record (`not_armed` included), and a session is refused while the
   full session before it, by the staged calendar, has none.
4. **The paper window.** Every day from the earlier of QD-EXP-0003's `superseded_from` and this record's
   `first_session`, up to the day before `live_from`, is the paper period: research reads no execution or decision row
   of those days as live evidence (TCA, drift, attribution and every other reader), whatever the rows' labels say.
   `live_from` stays `null` (the window open-ended) until the owner writes the first live session's date at the swap.
   The scorer refuses to score any day on or after `live_from` (only the closing report of rule 5 is written there).
5. From the swap to live (or a later ACCEPTED record named in `superseded_by`, from `superseded_from`), this record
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

Each full session gets exactly one verdict from the list under **Verdict** below.

**A. The robustness checks R1 to R6** of infra design section 19.2, each answering `PASS`, `FAIL`, `UNKNOWN` (or
`REVIEW` for R2's listed stock exception, which an options engine never produces; any `REVIEW` here is read as
`FAIL`). A missing or unreadable input is `UNKNOWN`, never `PASS`. For R6 the owner's evening command (root)
alone reads `paper-figures.json`: it stages its sha256 and one boolean per field and arming (equal to the file or
not), never a figure, and research never sees the file. A file that is missing or unreadable is `UNKNOWN`; a staged
hash that differs from the one written above is `FAIL` (the figures changed); a field that differs is `FAIL`. The
report names the field, never a figure. R6 also reads the session's snapshots: the evening command stages, from the
api's `snapshots` table, only a count of the New York day's snapshots per `env` value. R6 passes only when at least
one snapshot is staged and every staged `env` is `paper`; an `env` of `live` is `FAIL`; no snapshot staged, none
readable, or one with no `env` (an `@1` snapshot) is `UNKNOWN`, so the session is at best `insufficient`.

R1 to R5 are read only when execution's journal hash chain is verified on the staged copy (core's `verify_chain`).
The evening command stages that as `journal_chain_ok`. If the chain is broken or not verified, every one of
R1 to R5 is `UNKNOWN`.

R1 compares every fill with the owner's ceiling `r1_protect_ceiling_s` (front matter; the gateway's own bound,
`unprotected_polls_latch`, is counted in polls, not seconds). For each filled entry, execution #47 measures two
times: the **fill time**, the broker's `broker_filled_at` on the entry leg's `fill` or `partial_fill` event (the
event's own time where the broker gave none), and the **protected time**, the time of the trade's `protected` order
event, written when a poll first sees its stop resting at the broker. A fill whose protected time minus its fill
time is over the ceiling makes R1 `FAIL`. While the ceiling is `null`, R1 is `UNKNOWN` (never `PASS`). R1 `PASS`
needs every fill at or under the ceiling and all of these:
- the `unprotected` latch is not in force;
- that latch was not paged that day, in the ledger or the delivery latches, so a latch file removed before the
  evening cannot hide a trip;
- every `protect_missing` was re-rested;
- every filled entry has its `protected` row;
- every entry fill, `protected` and `rerested` event has a readable time with its zone (one that does not is never
  dropped: R1 is `UNKNOWN`; a `protect_missing` with no time is still a missing stop);
- the page ledger was read.

Otherwise R1 is `UNKNOWN`, or `FAIL` when the latch tripped.

R5 ("expected pages were received") is read from evidence that exists. Execution sends its pages itself through
core's pager, not through the api's relay, so the record of which channel took a page is core's per-channel delivery
latch in execution's own pager folders (`alerts` and `alerts-jobs`). The evening command stages, for the New York
dates from the previous full session's close to the session, only each latch's page code, channel, whether that channel
sent it, when, and the date of its key; never a page's text. Core keeps a latch about two days, so a page of a long
weekend's first evening can be gone by the session's evening: R5 then reads that disarm's page as not sent.
R5 is `FAIL` when any of these holds:
- the day's 09:05 pager check did not pass on every channel;
- a disarm in execution's journal in the session's disarm span (rule 2; a kill or a latch disarms too) has no
  `DISARMED_<code>` page sent by a channel under its own New York date (core's page key is `<code>:<date>`);
- the `unprotected` latch tripped in that span and has no `LATCH_UNPROTECTED` page sent;
- the day's trades with a `protect_missing` event outnumber its `PROTECT_MISSING_T<n>` pages sent;
- the page ledger has a `lost` line in that span;
- an arm execution took in that span is not `env: paper`. Execution takes an arm only in its policy's env and starts
  every page of a non-live env with that env's word, so this is how the `PAPER` word is read; no record holds the
  text.

R5 is `PASS` only when every one of its inputs was read and none of these holds, on an execution build in
research's `EVIDENCE_BUILDS`. Its inputs are the pager check, the gateway's delivery latches, the page ledger and
the span's arms. Any input that is absent or unreadable makes R5 `UNKNOWN`, even with nothing to page. Only arms
whose own span meets the session's span are read. Whether the phone rang stays the owner's note in the report; it is
not scored.

**B. Entries compared in both directions**, with the key, the bar rule and the multi-signal rule of QD-EXP-0003. A
QuantDesk entry is a clone decision line with `action` `entered` whose entered signal is the line's chosen one, and
an execution `entry` intent for it. Each of these is a difference:

- a paper-desk entry with no QuantDesk entry at its key;
- a QuantDesk entry with no paper-desk entry at its key (QuantDesk only);
- an entry leg execution sent for the clone that day (a `-e` leg event other than `rejected`) whose intent is no clone
  plan line's `entry_id`: an order the clone never planned is unexplained and fails the session, armed or not;
- a QuantDesk entry the gateway refused or did not fill (an execution `refused` answer, or an entry with no `fill` or
  `partial_fill` by its own deadline) where the paper desk's entry at the key filled, and the reverse;
- **several entries at one key.** A key may hold more than one plan or entry leg on either desk (QuantDesk's clone
  plan lines and their entry intents; the paper desk's plan files). Each is compared, in trade id order, with the
  other desk's entry of the same rank at that key. When both desks hold entries at a key and their counts differ,
  or more entry legs were sent than the key has plans, that is an unexplained difference and fails the session.
  When one desk alone holds entries at a key, each of them is a one-sided difference as above. Two entries are never
  read as one.

A paper-desk entry **filled** when its plan file has `fill` not `null` and `filled_at` not empty (`src/wt/oms/options.py`
lines 54 to 57 and 203 to 208); a plan whose `state` is `cancelled` or `rejected`, or whose `fill` is `null`, did not
fill. A QuantDesk entry filled when execution's journal holds a `fill` or `partial_fill` for its intent.

Each is **explained** only by codes of a `QD-DEC` record that is ACCEPTED when the session is scored (QD-DEC-0001's
execution differences and decision changes, and any later accepted record), through a fixed table of clone fields to
codes, as in QD-EXP-0003. QD-DEC-0004's `page_lost_fail_closed` explains nothing here: a lost page is a fault of
QuantDesk or its pager, and by QD-DEC-0005's principle a fault fails an armed paper session even when entries stop
as they must.

A **gateway refusal** is explained only by QD-DEC-0005's table "Gateway refusals counted as explained", read from
its front matter `explained_refusals`, only while QD-DEC-0005 is ACCEPTED, and only when every reason code of the
refusal is in that list by its exact upper-case name (one code outside it leaves the whole refusal unexplained).
The codes are read from execution's `order_event@1` `rejected` row, its `reason_codes` list (core v0.4.0); a
`rejected` row without `reason_codes` holds only the first code, so the refusal is `unknown` (the session is at best
`insufficient`) unless that code alone already fails it. Every code not in the list is a defect, the codes
QD-DEC-0005 names as defects included (`BROKER_VIEW_STALE`, `LATCH_UNPROTECTED`, `LATCH_UNREADABLE`, the faults of
QuantDesk's dependencies), and fails the session. An entry that did not fill with no refusal code is unexplained too.
Every `rejected` row of the day is read, of any intent (with a clone plan line or not) and any leg: a broker
rejection (by the broker or the gateway) of a protect, exit or flatten leg is unexplained whatever its codes, since no
owner limit may block an exit, and fails the session,
as does any unexplained refusal, whatever the paper desk did. A refusal of an entry (no `client_order_id`, or the
`-e` leg) of a planned key is that key's refusal; a key refused more than once counts its worst (unexplained, then
unknown, then explained). An `unknown` refusal is counted as `unknown` even where the paper desk did not fill either: only an explained
refusal agrees with a paper desk that did not fill. An explained refusal explains only a missing entry: when QuantDesk filled the key after
it, the fill and the exit are compared as for any other key. Every refusal, explained or not, is listed in the
session report by its codes (a row with no plan line as `no plan`, at its New York time), so the owner sees each one.
Every other difference is **unexplained**. There is no switch that widens or narrows
this: the departure QD-EXP-0003 makes from QD-DEC-0001 rule 2 is this record's rule too, because an armed desk is
compared on what it did.

**C. Exits compared in both directions.** For every key where both desks entered and both entries filled, the two
exits are compared by exit reason and exit bar. An exit present on one side and missing on the other at the
session's end (one desk still holds the position, the other is flat), a different reason, or a different bar is a
difference, explained only by the table below. Every filled exit leg is matched: a trade on QuantDesk with more than
one filled closing leg (`-p`, `-x` or `-f`; the paper desk's plan holds one exit) has an exit with no counterpart,
an unexplained difference that fails the session.

- **QuantDesk's exit** is the clone's plan for the key (its `signal_bar`, `root`, `setup` and `side` give the key):
  `exit_reason` and `exit_at`. `exit_reason` is the first rule of the clone's `decide.exit_reason` that applied, in
  its registered order (`flatten`, `day-loss`, `blind`, `stock-feed-stalled`, `chart`, `breakeven`, `premium`,
  `time`, `next-level`, `target`), or `broker-stop` when the stop resting at the broker filled. Its **exit time** is
  the broker's fill time of the order that closed the position (the exit leg, or the protect leg for `broker-stop`),
  as execution's journal records it from the broker's fill. Every leg of a trade is journaled under the entry's
  intent id; a leg is told by its `client_order_id` suffix (`-e`, `-p`, `-x`, `-f` and a number: entry, protect,
  exit, flatten), as core's `client_order_id` writes it. Where the journal holds no broker fill time for it, the
  exit time is **unknown** (never the clone's `exit_at`, which is the clone's own clock) and the report says so; only
  a comparison that needs the exit bar is then `unknown`: two exit reasons that cannot pair are unexplained with no
  time at all.
- **A known exit**, on either side, is a plan in state `closed` with an `exit_reason`. Any other plan (no state,
  `open`, `exiting`, QuantDesk's `unresolved`, or `closed` with no reason) makes that key's exit check `unknown`,
  never "no exit" and never `same`, so the session is at best `insufficient`.
- **The paper desk's exit**, by field name only, from `trading-lab-research@96b66c09`: its plan file
  `var/options/plans/plan_<trade_id>.json` (`src/wt/oms/options.py` lines 86 to 100, the `OptionPlan` fields at
  lines 35 to 69) gives `signal_bar`, `root`, `setup`, `side` (the key), `state`, `exit_reason` and `exit_at`; its
  journal row `trade_closed` (`src/wt/oms/options.py` lines 390 to 407) gives `trade_id`, `state`, `exit_reason`
  and `broker_stop`, and holds no exit time. Its `exit_reason` is the first rule of `exit_reason` in
  `src/wt/live/runner_o.py` lines 823 to 852 (the same ten names in the same order), or, when a sell resting at the
  broker filled, `target` (a resting target) or `broker-stop` (a resting stop) (`src/wt/oms/options.py` lines 293
  and 317); a later reason never replaces the first (line 300). The paper desk carries **no broker fill time**: its
  `Order` (`src/wt/core/types.py` lines 22 to 33) has no fill timestamp, `trade_closed` has no time, and both
  `filled_at` (line 206) and `exit_at` (line 299) are the time its poll saw the fill. Its exit time is therefore
  `exit_at`, a poll time, by this stated fallback.
- **The exit bar** is the clock-aligned 2-minute bar of QD-EXP-0003 that contains the exit time (a bar holds the
  times from its start, inclusive, to its end, exclusive, and is named by its end). A broker stop filled mid-bar is
  in the bar that contains its fill time. QuantDesk's time is the broker's; the paper desk's is the poll that saw the
  fill, never earlier than the fill and at most one poll later. So two exits are **in the window** when
  `0 <= paper bar - QuantDesk bar <= N` bars, for every reason, `broker-stop` included, where
  `N = max(1, ceil(poll interval / 2 minutes))`. The paper desk polls every `feeds.poll_s` = 10 seconds
  (`config/options_clone.yaml` line 44 at `96b66c09`; `src/wt/live/runner_o.py` lines 1499 and 1506 sleep the rest
  of each poll), so N = 1. A paper bar before QuantDesk's, or more than N after it, is a difference.
- **The table** (fixed now; a pair not in it is unexplained, and a code explains only while an ACCEPTED record
  registers it):

| QuantDesk | Paper desk | Explained by |
|---|---|---|
| `broker-stop` | `premium`, `breakeven` or `broker-stop`, in the window | `option_resting_stop` |
| `flatten`, at a bar before the paper desk's exit | any reason, or still open at the session's end | `flat_deadline`, or `expiry_cutoff` when the contract expires that day |
| any reason, exit not filled by the session's end | flat | `collared_exit` only when execution's journal shows the collared limit sent and unfilled; otherwise unexplained |

**Cascade (rule B always wins).** Every difference first gets its own status by B and C. Then, in each root's chain:

1. **Order.** A root's differences are ordered by time (an entry or fill difference: the end of its key's signal
   bar; an exit difference: its exit bar's end, QuantDesk's when both desks have one), ties by execution's journal
   `seq` (QuantDesk's side; a difference with none comes after those with one), then by key (signal bar, setup,
   side).
2. **Coded differences are never attributed.** A difference that carries a refusal code of its own (a gateway
   refusal of that key's intent) keeps the status B gives it: any code outside QD-DEC-0005's list fails the
   session, whatever came before it.
3. **Derived differences.** A difference with no refusal code of its own (an entry, exit or open position that
   exists on one side only) is **attributed** to the difference D1 just before it in the same chain when all hold:
   its key is D1's own key or a key of the same root whose signal bar is later than D1's key's (never an earlier
   key); its time is at or after D1's; and no **entry decision** (a key of that root at which either desk has an
   entry) lies strictly between D1's time and its own; and its own status is `explained`. An `unknown` or
   `unexplained` difference, a fill difference, and an exit both desks made are never attributed: each keeps its
   own status. An attributed difference takes the status of its run's first difference and
   is not counted again.
4. **Runs.** A difference not attributed starts a new run, with the status B or C gave it. Nothing is attributed
   across roots.

The report lists each run's first difference and the count attributed to it.

**Verdict.** Every full session gets exactly one of these four, written once; there is no other verdict (the one
closing report of selection rule 5 has none).

- `not_armed`: execution was not armed under `env: paper` at any moment of the session's entry window, by its own
  records, did not disarm itself for a fault, refused no owner's arm the api recorded for the window, took no arm
  that was not the owner's, and the api's audit rows were staged and read. Recorded, never scored, never a pass; no check is run.
- `fail`: execution disarmed itself for a fault, did not take the owner's arm, or took an arm not from the owner (rule 2), any check of R1 to R6 is `FAIL` (or `REVIEW`), or any
  entry or exit difference is unexplained. The owner
  decided this on 2026-12-19: an unexplained entry or exit difference fails the session.
- `insufficient`: no `FAIL` and no unexplained difference, but a check is `UNKNOWN` (for example R1, R3, R4 or R5
  before execution PR 7b, which the owner allows on Wed 23), any refusal or difference is `unknown` (wherever it
  sits, a refusal of no planned key included), an input is missing, or an arming that counts covered part of the
  entry window only.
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
