---
id: QD-EXP-0003
title: Disarmed rehearsal of the Options Clone against the paper desk's entries, session by session
status: ACCEPTED
date: "2026-12-19"
decision: QD-DEC-0001
hypotheses: []
engine: options_clone
first_session: "2026-12-21"
consecutive_sessions: 5
min_matched_entries: 5
fail_after_failed_sessions: 3
fail_after_full_sessions: 20
explain_with_decision_changes: true
superseded_by: QD-EXP-0004
superseded_from: "2026-12-24"
---

## Figures for the owner

Every figure below is the owner's, fixed by accepting this record and never changed after the first session's lines
exist (AGENTS.md rule 10). They are in the front matter as well, and the scorer reads them from there; it refuses to
score while this record's status is not `ACCEPTED`.

| Figure | Value | Source |
|---|---|---|
| Consecutive passing full sessions | 5 | the owner's brief, 2026-12-19 |
| Matched paper-desk entries the streak must hold | 5 | the owner's decision, 2026-12-19 |
| Failed sessions that end the experiment as `fail` | 3 | proposed by the audit of 2026-12-19; the owner confirms |
| Full sessions after which, with no pass, it ends as `fail` | 20 | proposed by the audit of 2026-12-19; the owner confirms |
| The departure from QD-DEC-0001 rule 2 (`explain_with_decision_changes`) | `true` | proposed; the owner strikes it by setting `false` |
| The superseding record and its first session (`superseded_by`, `superseded_from`) | `null` | filled by the owner only (below) |

## Question

Running live on QuantDesk with execution not armed, does the Options Clone reach a would-be entry on every entry the
paper desk takes in the same session, session after session?

Nothing is filled, priced or simulated on the QuantDesk side. The clone's session job runs as it will run live; the
gateway is not armed, so every signal that passes the clone's own gates is refused only because entries are off, and
the clone's decision line records it.

**What a pass means.** This is a smoke test of entry parity on live data, not statistical evidence of parity. With 5
matched entries, a clone that misses 10 % of the paper desk's entries at random still passes about 59 % of the time
(0.9^5); with 20 % misses about 33 %. A pass says the live wiring reaches the paper desk's entries on the sessions
run; the golden replay (QD-EXP-0002) remains the parity evidence.

## Why only one direction is scored

A disarmed run never fills. It therefore never has an open position, a cooldown after an exit, a loss pause or a loss
latch, and it keeps weighing signals that an armed run (and the paper desk, which does fill) would skip while it holds
a position. The paper desk's entries are a subset of what the disarmed clone may reach, never the reverse. So:

- **Scored:** every paper-desk entry must have a matching QuantDesk would-be entry, or a difference explained by a code
  in the table below.
- **Reported, not scored:** QuantDesk would-be entries with no paper-desk entry at their key. They are expected (no
  fills, no blocks) and are counted in the session report; they decide nothing.

## Session or sample selection (fixed before any result is viewed)

1. **Unit:** one full New York regular session (09:30 to 16:00 America/New_York), from Monday 2026-12-21 on.
2. **The calendar** is the exchange calendar market-data serves at `/calendar` (the one the host's
   `qd-session-today` reads). market-data holds coverage only from ten days before the UTC date of its last refresh
   (every six hours) and answers 503 (`CALENDAR_NOT_COVERED`) for a range that starts earlier. So each evening's command asks for the window
   from the later of ten days before the scored session and nine days before the UTC date of the evening, to seven
   days after the later of the scored session and that start, and stages it unmodified with the other inputs. A
   window is read only when it ends after the scored session, is covered by market-data's calendar, reports
   `quality.ok` true and has a row after the scored session (a calendar cut short is not read); otherwise nothing is
   scored. Research keeps the window of every evening that succeeded (once its result is written, or the day is not
   a session) in an append-only archive, one per evening, never replaced; an evening that fails archives nothing. Which days from
   2026-12-21 to the scored session are full sessions, half days and closed days is read from the union of the
   archive and the evening's window: a weekday with no row is closed, a row with `half_day` true is a half day. A
   session that already has a result is settled: it needs no window and is never judged again (a window that says
   otherwise of it is logged, and changes nothing).
   - What this catches up, and what it does not: an evening run on a UTC date at most nine days after the session's
     date still gets a window that holds its own session. Later than that, its session is decided only if the archive already covers it, which holds
     when an earlier evening ran within the seven days before it (each window reaches seven days past its own
     session). A Saturday or a Sunday that no window covers is closed (no US exchange session falls on one).
   - A weekday that no archived window covers refuses the scoring and is named. Its calendar cannot be had any more,
     so it is never guessed: the owner records it with an explicit command (`--calendar-unavailable <day>`), allowed
     only when market-data answers 503 `CALENDAR_NOT_COVERED` for that day alone and serves the evening's window,
     which starts after it (any other 503 is passing and refused), and no archived window covers it, logged with the
     host user and
     the UTC time. Research then counts it as a full session scored `insufficient` (`calendar_unavailable`): the
     streak starts again, and it counts toward the 20-session limit even if it was in fact a holiday (the
     fail-closed side), and strict order moves on to the next day.
   - Windows that disagree on a day with no result, or an archived window that cannot be read, stop the scoring as
     an error on every later day, naming the day. This is how a later change of the calendar (an unscheduled
     closure) shows. The owner's explicit command (`--calendar-conflict <day>`, logged the same way, for the day
     named) stages that evening's fresh window alone. Research moves to a quarantine folder, never deleting it, every
     archived window that cannot be read or disagrees with the fresh one on a day with no result. When the fresh
     window no longer covers the day and the readable windows disagree on it (or none is left to cover it, a weekday
     whose windows were all set aside included, even with nothing left to move), no side can be chosen: nothing more
     is moved (those windows still hold the other days of their span), and the day's result settles it. The archive
     changes only after the result: the change is written as one pending record, then the result, then the change
     is applied; a run cut short is finished by the next run when the result exists and dropped when it does not. Research archives the fresh window and records the day `insufficient`
     (`calendar_conflict`), or not a session if the fresh window says so. Results already written are never
     changed. The command is refused when nothing conflicts.
   - The clone's own journal is a cross-check only: when its `armed` row's `half_day`, or a `no_session` row,
     disagrees with the calendar for a full session, that session is `insufficient`, never skipped.
3. **Half days and closed days neither count nor break the streak.** A half day (for example Thursday 2026-12-24,
   close 13:00) and a closed day (for example Friday 2026-12-25 and Friday 2027-01-01) are skipped: they are not
   sessions of this experiment, and the sessions either side of them are consecutive.
4. Every full session from the first one is in the sample, scored in order. A session is never dropped, replaced or
   kept for what either desk did on it. A full session is scored `pass`, `fail` or `insufficient` (below). Results
   are append-only: a session is not scored while an earlier full session has no result (the command names the
   session to score first), nor once a later session has a result; an earlier result that cannot be read stops the
   scoring as an error. A full session whose paper-desk file does not exist is recorded by an explicit owner action
   of the evening command (`--no-paper-file`, logged with the host user and the UTC time in the staging manifest)
   as `insufficient` (`lab_missing`); it is refused for a day that is not a full session by the staged calendar, or
   when a paper-desk file for that day is staged. The command refuses a session before it is over: on the session's
   own day, before 16:30 New York or while the clone's journal has no `session_end` row for it. A past session with
   no `session_end` row (the session job died, the host was down) is staged all the same and scored `insufficient`
   (`clone_not_ended`, below), so it cannot stall the sessions after it.

## Inputs per session

- **QuantDesk side:** the clone's decision file `state/decisions/<session>.jsonl` (one JSON line per name per finished
  bar inside the entry window) and its journal `journal/options_clone.jsonl` (rows `armed`, `names`, `premarket`,
  `session_end` of the session), as the session job wrote them on the host.
- **Arming authority:** execution's journal records of type `arm` and `disarm` (schema `quantdesk/control@1`), the
  records behind the console's control audit; the evening command stages only their `type`, `issued_at`,
  `expires_at` and `ts`.
- **Paper-desk side:** the paper desk's decision file of the same session (`var/options/decisions/<session>.jsonl`,
  the shape in `docs/replay-extraction.md` §1.1), brought in by the owner the same evening with one documented
  command. The file is read as written; nothing in it is edited. The paper desk's lines carry no date: the command
  takes the file only when its name is `<session>.jsonl`, and records that name in the staging manifest.
- **Staging manifest:** the evening command writes, with the inputs, the count of non-blank lines of each input it
  staged; the scorer refuses inputs whose counts differ. An empty arm-and-disarm file is read only when the manifest
  says 0.

## Definitions (fixed before any result is viewed)

- **Bars align exactly.** Both desks decide on clock-aligned 2-minute bars counted from 09:30 New York. A decision
  line's `bar` field is the end of its bar as `HH:MM` in New York time (the bar 09:30 to 09:32 is `"09:32"`). Two
  lines are at the same bar only when their `bar` strings are equal: there is no neighbouring-bar tolerance; a signal
  one bar later is at a different key.
- **A line with an empty `bar`.** The clone's decision function writes `"bar": ""` only for a name with no bars,
  and its runner never decides a name with no bars, so such a line is not written to the session file. Were one
  there, the clone's file is outside its shape and the session is `insufficient`; no line is ever skipped.
- **Line fields and signal fields.** `root`, `bar` and `action` are fields of a decision line. `setup`, `side`,
  `failed`, `reason`, `why`, `gates`, `contract_miss` and `already` are fields of one item of the line's `signals`
  list; every rule below that names them reads them per signal.
- **Key:** (`root`, `bar`, `setup`, `side`), each exactly as written. The level is not part of the key. Signals
  marked `already: true` are not read.
- **Paper-desk entry:** a decision line whose `action` is `entered` or `entry-refused` (the desk decided to enter; in
  the second case its order was then refused after the decision, as QD-DEC-0003 rule 5 reads it). The entry is the
  line's last signal that is not `already`, as the replay converter reads it (`clone_reference`). Two entry lines at
  one key (a restart) are one entry.
- **QuantDesk would-be entry:** a signal, not `already`, whose `failed` list is exactly `["off"]`, whose `reason` is
  `entries-off`, and whose `why` is exactly `{"codes": ["not-armed"]}`. That is: every gate of the clone's own (the
  strategy's gates, the contract) passed, and the only thing that closed the entry was that execution is not armed.
  A would-be entry is the verdict of the clone's decision function only: the send-time `usable` check and the gateway
  never run on it, so it is the permissive side of an armed entry.
- **Several signals at one key** (one bar with two marks for the same setup and side, or a bar decided again after a
  restart, since with no fills nothing is marked `already`): the key is **matched** when at least one of them is a
  would-be entry. Otherwise it is **explained** only when every one of them is explained by the table below (the
  stricter reading), with the codes of all of them; one unexplained signal makes the key unexplained.
- **The entries-off file** is not part of the rehearsal. A signal whose `failed` list holds `entries-off-file` is not
  a would-be entry, and no code explains it.

## Explained differences (fixed before any result is viewed)

A paper-desk entry whose key is not matched is **explained** only when the clone has a signal at that key and every
gate in that signal's `failed` list, other than `off` for `not-armed` alone, maps to a code registered in
QD-DEC-0001 by this table (for several signals, every one of them, as above); or when the clone has no signal at the
key and its root is one the clone took out of the day under `levels_bars_quality`. Every other unmatched paper-desk
entry is **unexplained**. A signal with no `failed` list, or an empty one (a logging fault, `log_fault`), is
unexplained.

| Clone signal field, as written | QD-DEC-0001 code |
|---|---|
| gate `halt` in `failed` | `halt_pause` |
| gate `shock` in `failed`, its value in `gates.shock.value` holding `paused_until` | `shock_pause` |
| gate `expiry-day` in `failed` | `expiry_cutoff` |
| gate `event` in `failed`, `gates.event.value` starting `macro-malformed` or equal to `earnings-malformed` | `macro_row_fail_closed` |
| gate `contract` in `failed`, the signal's `contract_miss.reason` equal to `stale-quote` and its `contract_miss.age_s` a number of at most 60 (the paper desk's 60-second limit that QD-DEC-0001 replaced) | `quote_max_age` |
| code `clock-skew` in the `off` gate's codes | `skew_enforced` |
| code `calendar` in the `off` gate's codes | `calendar_mismatch_off` |
| code `events` in the `off` gate's codes | `macro_row_fail_closed` |
| code `journal` in the `off` gate's codes | `journal_fail_closed` |
| code `pages-lost` in the `off` gate's codes | `page_lost_fail_closed`, registered by QD-DEC-0004 and read only while that record is ACCEPTED |
| no signal at the key, and the root is in the session's `names` journal row's `dropped` with the value `levels_bars_quality`, or in its `premarket` journal row's `levels_bars_quality` map | `levels_bars_quality` |

`contract_miss` is what the clone writes for the contract nearest the stock when no contract passed: its `reason` is
the first check that contract failed. It is read, never the count of stale quotes over all candidates in
`gates.contract.value`. It says only that the nearest contract was refused for its quote age and would have passed
the paper desk's limit; the gates after the age check in the clone's contract order are not known for it, which is
the permissive side, and the code is counted so the owner sees how often it is used.

A gate before `off` in the clone's order (`kill`, `entries-off-file`, `latch`) has no code here, so when one of them
failed the difference is unexplained. Otherwise `off` is the first failed gate and its codes are the signal's
`why.codes`. Each `off` code is mapped on its own: `not-armed` needs none, a code mapped in the table needs its code
registered, and any other code makes the difference unexplained. `page_lost_fail_closed` is QD-DEC-0004's own
safety difference, so `explain_with_decision_changes: false` does not strike it; until QD-DEC-0004 is ACCEPTED a
`pages-lost` difference is unexplained.

Any other failed gate (a strategy gate, a contract refusal with another reason, `stalled`, `latch`, an `off` code
not in the table) makes the difference unexplained, whatever else failed with it.

**This departs from QD-DEC-0001 rule 2 on purpose, and only here.** Rule 2 governs a golden replay: there a
decision-change code labels a decision-field difference and never excuses it. This experiment is not a replay. Its
question is whether the live clone reaches the paper desk's entries except where QuantDesk decides differently on
purpose, and the decision changes registered in QD-DEC-0001 are exactly those purposes. A difference explained here
is still counted per code in every session report, and explained entries never count toward the pass (below). The
owner accepts or strikes this departure with this record, by the front-matter field `explain_with_decision_changes`
(`true` accepts it, `false` strikes it); if it is struck, the table above is void, every unmatched paper-desk entry
is unexplained, and drift's report registers execution's codes only.

## Measure and pass criterion (fixed before any result is viewed)

Per full session:

- **pass:** the inputs are complete (below) and every paper-desk entry is matched or explained. A session in which
  the paper desk took no entry passes when its inputs are complete.
- **fail:** the inputs are complete and at least one paper-desk entry is unexplained.
- **insufficient:** any of
  - the paper-desk decision file is missing, unreadable, or holds a line outside the shape of §1.1, or has no line
    with a `bar` at or after 14:00 New York (its entry window did not run to the afternoon);
  - the clone's journal has no `armed` row or no `session_end` row for the session (the session job did not run to
    its end), or its decision file is missing or unreadable while the `armed` row lists names;
  - execution's arm and disarm records are missing or unreadable;
  - execution was armed at any moment of the session, by its own records: an `arm` record is armed from its
    `issued_at` until the earlier of its `expires_at` and the first `disarm` record after it, and that span
    overlaps 09:30 to 16:00 New York of the session. Such a session is not a disarmed rehearsal;
  - the clone's `armed` row disagrees with them, or cannot be read on it: its `armed` field is `null` or missing, or
    `true`, or a clone decision line has `action` `entered`;
  - the clone's journal disagrees with the staged calendar about the session (rule 2 of the selection);
  - the owner recorded that the paper-desk file does not exist (`lab_missing`, rule 4 of the selection).
  - the owner recorded that the session's calendar cannot be had (`calendar_unavailable`), or that the archived
    calendars conflicted on that evening (`calendar_conflict`) (rule 2 of the selection).

**The streak** is the run of consecutive full sessions scored `pass` ending at the latest full session (sessions as
counted in rule 3 of the selection). A `fail` or an `insufficient` session sets it back to zero sessions and zero
entries. The streak's **matched entries** are the paper-desk entries matched by a would-be entry, summed over its
sessions; explained entries are not counted. A session in which the paper desk took no entry scores `pass` and keeps
the streak, but adds nothing.

**The experiment passes** at the first full session at which the streak holds at least 5 sessions **and** at least
5 matched entries. While the streak stays unbroken past 5 sessions with fewer than 5 matched entries, the count goes
on, session by session, until both hold or the streak breaks. The earliest possible pass is the close of Tuesday
2026-12-29 (21, 22, 23, 28 and 29 December), and only if those sessions hold at least 5 matched entries between
them; otherwise it is later.

**The experiment fails**, and ends, at the first full session at which either holds, unless it passed earlier:

- it is the 3rd session scored `fail` since the first session (not necessarily consecutive); or
- it is the 20th full session since the first session (any verdicts) and the experiment has not passed.

After it passes or fails, no further session is scored under this id; a new run is a new record.

**Superseded (`closed`).** When the owner accepts a later record that arms the gateway on the owner's paper account
(the armed paper-account record that supersedes this one), the owner writes its id and its first session into this
record's `superseded_by` and `superseded_from`, before that session. The closing applies only while the record
`superseded_by` names exists in the registry and is ACCEPTED; otherwise a session from `superseded_from` on is
refused, and nothing is scored or written. From that session on, this experiment is
`closed`: no verdict, neither pass nor fail. The first full session from `superseded_from` on writes one closing
report (verdict and state `closed`, with the streak and the counts of the sessions before it) and no other result;
sessions after it are not scored under this id at all (not `insufficient`), and the 20-session limit counts only
sessions before `superseded_from`. A pass or a fail reached before
`superseded_from` stands. While both fields are `null` nothing changes. There is one gateway and one account at a
time; no second gateway is run for this experiment.

**Each session report** gives, in counts and codes only (no symbol, no price): paper-desk entries, matched,
explained per code, unexplained, QuantDesk-only would-be entries, the **whole-day codes** (a code that explains
every paper-desk entry of a session with at least one entry and none matched: a day-long block such as a stopped
halt feed, a skewed clock or refused event files, reported apart so it is never read as agreement), the verdict, the
streak after it (its sessions and matched entries), the number of failed sessions so far, and the experiment's state
(`running`, `passed`, `failed` or `closed`). Every failed session is reported with its unexplained count.

## Run record

Append-only: a result is written here once, per session, after the session report exists. A re-run of a session's
scoring with a changed converter gets a new experiment id.
