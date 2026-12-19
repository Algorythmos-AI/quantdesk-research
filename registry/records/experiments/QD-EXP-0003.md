---
id: QD-EXP-0003
title: Disarmed rehearsal of the Options Clone against the paper desk's entries, session by session
status: PROPOSED
date: "2026-12-19"
decision: QD-DEC-0001
hypotheses: []
engine: options_clone
consecutive_sessions: 5
min_compared_entries: 5
first_session: "2026-12-21"
---

## Question

Running live on QuantDesk with execution not armed, does the Options Clone reach a would-be entry on every entry the
paper desk takes in the same session, session after session?

Nothing is filled, priced or simulated on the QuantDesk side. The clone's session job runs as it will run live; the
gateway is not armed, so every signal that passes the clone's own gates is refused only because entries are off, and
the clone's decision line records it.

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
2. **The calendar** is the clone's own for the day: market-data's calendar as the clone's session job reads it and
   checks against the broker's. The clone's `armed` journal row records `half_day`; on a closed day the session job
   writes `no_session` and no `armed` row.
3. **Half days and closed days neither count nor break the streak.** A half day (for example Thursday 2026-12-24,
   close 13:00) and a closed day (for example Friday 2026-12-25 and Friday 2027-01-01) are skipped: they are not
   sessions of this experiment, and the sessions either side of them are consecutive.
4. Every full session from the first one is in the sample. A session is never dropped, replaced or kept for what
   either desk did on it. A full session is scored `pass`, `fail` or `insufficient` (below).

## Inputs per session

- **QuantDesk side:** the clone's decision file `state/decisions/<session>.jsonl` (one JSON line per name per finished
  bar inside the entry window) and its journal `journal/options_clone.jsonl` (rows `armed`, `names`, `session_end`
  of the session), as the session job wrote them on the host.
- **Paper-desk side:** the paper desk's decision file of the same session (`var/options/decisions/<session>.jsonl`,
  the shape in `docs/replay-extraction.md` §1.1), brought in by the owner the same evening with one documented
  command. The file is read as written; nothing in it is edited.

## Definitions (fixed before any result is viewed)

- **Bars align exactly.** Both desks decide on clock-aligned 2-minute bars counted from 09:30 New York. A decision
  line's `bar` field is the end of its bar as `HH:MM` in New York time (the bar 09:30 to 09:32 is `"09:32"`). Two
  lines are at the same bar only when their `bar` strings are equal: there is no neighbouring-bar tolerance; a signal
  one bar later is at a different key.
- **Key:** (`root`, `bar`, `setup`, `side`) with `root` and `bar` from the decision line and `setup` and `side` from the
  signal, each exactly as written. The level is not part of the key. Signals marked `already: true` are not read.
- **Paper-desk entry:** a decision line whose `action` is `entered` or `entry-refused` (the desk decided to enter; in
  the second case its order was then refused after the decision, as QD-DEC-0003 rule 5 reads it). The entry is the
  line's last signal that is not `already`, as the replay converter reads it (`clone_reference`). Two entry lines at
  one key (a restart) are one entry.
- **QuantDesk would-be entry:** a signal, not `already`, in a clone decision line whose `action` is `signal-refused`,
  whose `failed` list is exactly `["off"]`, whose `reason` is `entries-off`, and whose `why` is exactly
  `{"codes": ["not-armed"]}`. That is: every gate of the clone's own (the strategy's gates, the contract) passed, and
  the only thing that closed the entry was that execution is not armed. A would-be entry is the verdict of the
  clone's decision function only: the send-time `usable` check and the gateway never run on it, so it is the
  permissive side of an armed entry.
- **Several signals at one key** (one bar with two marks for the same setup and side, or a bar decided again after a
  restart, since with no fills nothing is marked `already`): the key is a would-be entry when at least one of them is.
- **The entries-off file** is not part of the rehearsal. A signal whose `failed` list holds `entries-off-file` is not
  a would-be entry, and no code explains it.

## Explained differences (fixed before any result is viewed)

A paper-desk entry whose key is not a QuantDesk would-be entry is **explained** only when the clone has a signal at
that key and every gate in that signal's `failed` list, other than `off` for `not-armed` alone, maps to a code
registered in QD-DEC-0001 by this table; or when its root is one the clone took out of the day under
`levels_bars_quality`. Every other unmatched paper-desk entry is **unexplained**.

| Clone field, as written | QD-DEC-0001 code |
|---|---|
| gate `halt` failed | `halt_pause` |
| gate `shock` failed with a value holding `paused_until` | `shock_pause` |
| gate `expiry-day` failed | `expiry_cutoff` |
| gate `event` failed with a value starting `macro-malformed` or equal to `earnings-malformed` | `macro_row_fail_closed` |
| gate `contract` failed with a value counting `stale-quote` | `quote_max_age` |
| code `clock-skew` in the `off` gate's codes | `skew_enforced` |
| code `calendar` in the `off` gate's codes | `calendar_mismatch_off` |
| code `events` in the `off` gate's codes | `macro_row_fail_closed` |
| code `journal` in the `off` gate's codes | `journal_fail_closed` |
| the root is in the session's `names` journal row's `dropped` with the value `levels_bars_quality`, or in its `premarket` journal row's `levels_bars_quality` map | `levels_bars_quality` |

A gate before `off` in the clone's order (`kill`, `entries-off-file`, `latch`) has no code here, so when one of them
failed the difference is unexplained. Otherwise `off` is the first failed gate and its codes are the line's
`why.codes`. Each `off` code is mapped on its own: `not-armed` needs none, and any other code makes the difference
unexplained.

Any other failed gate (a strategy gate, a contract refusal with another reason, `stalled`, `latch`, an `off` code
not in the table) makes the difference unexplained, whatever else failed with it. A key the clone has no signal at
(and no `levels_bars_quality` drop for its root) is unexplained.

**This departs from QD-DEC-0001 rule 2 on purpose, and only here.** Rule 2 governs a golden replay: there a
decision-change code labels a decision-field difference and never excuses it. This experiment is not a replay. Its
question is whether the live clone reaches the paper desk's entries except where QuantDesk decides differently on
purpose, and the decision changes registered in QD-DEC-0001 are exactly those purposes. A difference explained here
is still counted per code in every session report. The owner accepts or strikes this departure with this record; if
it is struck, the table above is void and every unmatched paper-desk entry is unexplained.

## Measure and pass criterion (fixed before any result is viewed)

Per full session:

- **pass:** the inputs are complete (below) and every paper-desk entry has a matching QuantDesk would-be entry or an
  explained difference. A session in which the paper desk took no entry passes when its inputs are complete.
- **fail:** the inputs are complete and at least one paper-desk entry is unexplained.
- **insufficient:** any of
  - the paper-desk decision file is missing, unreadable, or holds a line outside the shape of §1.1, or has no line
    with a `bar` at or after 14:00 New York (its entry window did not run to the afternoon);
  - the clone's journal has no `armed` row or no `session_end` row for the session (the session job did not run to
    its end), or its decision file is missing or unreadable while the `armed` row lists names;
  - execution was armed at any moment of the session: the `armed` row records `armed: true`, or a clone decision line
    has `action` `entered`. Such a session is not a disarmed rehearsal.

The **streak** is the run of consecutive full sessions scored `pass` ending at the latest scored session (sessions as
counted in rule 3 of the selection). A `fail` or an `insufficient` session sets it back to zero sessions and zero
entries; the experiment goes on from the next full session. A **compared entry** is a paper-desk entry that is matched
or explained; the streak's compared entries are summed over its sessions. A session in which the paper desk took no
entry scores `pass` and keeps the streak, but adds no compared entry.

The experiment **passes** at the first session at which the streak holds at least 5 sessions **and** at least 5
compared entries. While the streak stays unbroken past 5 sessions with fewer than 5 compared entries, the count goes
on, session by session, until both hold or the streak breaks. The earliest possible pass is the close of Tuesday
2026-12-29 (21, 22, 23, 28 and 29 December), and only if those sessions hold at least 5 compared entries between
them; otherwise it is later.

Both figures are the owner's: 5 sessions from the brief of 2026-12-19, and 5 compared entries from the owner's
decision of the same day (front matter `consecutive_sessions` and `min_compared_entries`). The owner confirms them by
accepting this record.

Each session report gives, in counts and codes only (no symbol, no price): paper-desk entries, matched, explained per
code, unexplained, QuantDesk-only would-be entries, the verdict, and the streak after it (its sessions and its compared
entries).

## Run record

Append-only: a result is written here once, per session, after the session report exists. A re-run of a session's
scoring with a changed converter gets a new experiment id.
