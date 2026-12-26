---
id: QD-EXP-0005
title: Paper sessions of the Options Clone that the system may arm by itself, against the paper desk
status: ACCEPTED
date: "2026-12-26"
decision: QD-DEC-0001
hypotheses: []
engine: options_clone
first_session: "2026-12-28"
supersedes: QD-EXP-0004
superseded_by: null
superseded_from: null
paper_figures_sha256: "0940776922f1e2a4472a3b87a082e75a47eb329830eb1fcd7fdb7b6ef6dd0ce3"
live_from: null
r1_protect_ceiling_s: 10
stop_fill_decides_exit: false
stale_refusal_is_quote_age: false
accepted_at: "2026-12-26T15:58:18+11:00"
---

## What this record is

QD-EXP-0004 scores the armed paper sessions. It counts only an arming the owner makes by hand. From Monday
2026-12-28 the system may arm itself on paper under one standing yes of the owner (infra decision record D-035). This
record says how such sessions are scored.

**It supersedes QD-EXP-0004 from 2026-12-28.** QD-EXP-0004 is not edited: the link is written here only. Every full
session from `first_session` on is scored under this record, armed by the system, by hand or not at all. Every earlier
session is scored exactly as it was before this record, and results already written are not changed.

- While this record is not ACCEPTED, a session from `first_session` on is **refused**. No result file is written, and
  the session is never scored under QD-EXP-0004 instead. Accepted after that session opened, it can be
  scored, but with QD-EXP-0004's values, not with the owner's own (see below).
- QD-EXP-0004's rule 5 asks for one closing report. None is written: its place would be the result file of 28 December,
  and a result is written once. This section stands in its place.

## Figures for the owner

**The owner fixes every value below before the first session opens: Monday 28 December 2026, 09:30 New York.** He writes
the time in `accepted_at`, with its zone. What checks it is the time GitHub shows for the merge of the accepting pull
request, not the date of a commit, which its author can set. None is changed after that. No dollar figure and no
account number is written here.

**If he accepts later, every session already open or held by then is scored with QD-EXP-0004's values**, so that
nothing is chosen after a session was held. They are never milder than QD-EXP-0004, but not always harder than his own
would have been: he may have set a ceiling under 10 seconds, and rule 14 set to true in time is harder against some
exits. His own values count from the next session on. A time that is missing or cannot be read is late. Every result
says which values were used, whose they are, and the `accepted_at` it read in this record and in QD-DEC-0007.

| Figure | Front matter | Value now | QD-EXP-0004's value |
|---|---|---|---|
| When he fixed these values | `accepted_at` | 2026-12-26 15:58:18 Sydney | none: missing is late |
| The most seconds from a fill to its stop resting at the broker (R1) | `r1_protect_ceiling_s` | 10 | 10 |
| Whether a stop that sold decides the exit, whatever the bot wrote (rule 14) | `stop_fill_decides_exit` | false | false |
| Whether a quote refused as not usable, for its age alone, counts as the age limit (rule 15) | `stale_refusal_is_quote_age` | false | false |
| sha256 of his private `paper-figures.json` (with its `nonce`) | `paper_figures_sha256` | the same hash: the file is unchanged | QD-EXP-0004's hash |
| First live session, at the swap | `live_from` | null until the swap | null |

**What a late hash costs.** For a session already open or held, R6 compares the staged file with QD-EXP-0004's hash, never
with the new one. So if he uses another figures file and names it here too late, R6 is `FAIL` and that session fails,
even when he armed by the new file. A new file counts from the first session that opens after `accepted_at`.

The scorer takes these values from this record. It reads QD-EXP-0004's ceiling and hash only for a late acceptance, never
in place of one missing here: with no ceiling, set in time, R1 is `UNKNOWN`; with no hash here nothing is scored at all.
With no answer to rule 14 or 15 it is no.

## What had been seen when this was written

Written on 2026-12-26.

- **No automatic arming had been seen, and no data of Monday's session:** it had not been held yet.
- **Part of the time Monday is judged over had already passed.** Monday's span starts at Wednesday 23 December 16:00
  New York (QD-EXP-0004 rule 1) and holds the half day of 24 December. Of that day this was already public (infra
  `docs/handover/state-2026-12-25.md`): the desk did not arm and no order was sent; the clone ran on the host, logged 225
  decisions, made no trade and ended flat; the end-of-day reconcile gave the code `OK`, no mismatches and no unknown
  orders, and compared no fills.
- **Further operating records of that span had been read by the owner's side** before this was written. They are not
  listed here.
- The services' code, the project's records and design notes, and made-up nights had been read. The rules below were
  shaped by them.
- Rules 1 to 14 were drafted earlier, in the scorer's own change. This record takes them over. Rule 15, and
  the use of QD-EXP-0004's values after a late acceptance, were added on 2026-12-26, after an independent review. The sealed sessions of
  19 November to 18 December were not used for this text.

**Not checked for this text:** the scorer's results of 21, 22 and 23 December, which operating records of the span had
been read and by whom, and what the host recorded after them.

## Rules

QD-EXP-0004's question, session selection, inputs, checks R1 to R6, comparison of entries and exits, cascade, verdicts
and stop rule hold here, word for word, with "this record" read as this one. So does QD-EXP-0003's table of
explained entries, which QD-EXP-0004 uses. Rules 1 to 15 below are the only changes. A session needs this record,
QD-EXP-0004 (whose rules it uses), QD-DEC-0004 and QD-DEC-0005 to be ACCEPTED.

"Automatic night" means a session with an arming of its own day that the api made by itself.

1. **Never a pass unjudged.** Anything unknown, missing or null that a rule needs leaves the night at best
   `insufficient`. What is known to be wrong still fails it. On every night, armed by hand too, this holds for an order
   row that cannot be read as ours: its order id is not one of ours for its intent; it names no intent; it does not say
   what happened in a word the order service writes; it is a sent order, or an answer to one, with no order id; or it has
   no order id and shows a fill. One answer has no order id by design and is passed over: a signal refused before any
   order, when it holds nothing of an order.
2. **Automatic arming.** An arming the api makes under the owner's standing yes counts as his own when all of these
   hold: it is for paper and names the yes by its row number; exactly one staged row has that number; that row is the
   owner's, for paper, and earlier; no newer yes, revoke, disarm, kill or cleared kill lies between them; the order
   service took it; and the api did not take it back. Any other automatic arming of the night fails it, save one with
   nothing wrong but its times (rule 4). A night the system tried and did not arm is `not_armed`. An arming by hand is
   read as in QD-EXP-0004. The row of an automatic attempt on a night with no automatic arming is read more mildly than
   there, where its actor is one nobody knows and the night at best `insufficient`; the evening command stages no such
   row on such a night.
3. **Known actions and actors.** Every staged audit row must carry one of the api's 15 actions: `arm`, `arm_refused`,
   `arm_taken`, `auto_attempt`, `auto_refused`, `auto_withdrawn`, `close_delivery`, `disarm`, `grant_refused`, `kill`,
   `kill_clear`, `standing_grant`, `standing_revoke`, `step_up_failed`, `step_up_used`. Any other action, or none: at
   best `insufficient`. The automatic actor writes only `arm`, `auto_attempt`, `auto_refused` and `auto_withdrawn`. Its
   name on any other row, or an actor nobody knows: at best `insufficient`. On a night armed by hand only arm and disarm
   rows are staged, so another action is not seen there.
4. **The arming's times.** An automatic arming's `issued_at` and its row's time must agree within 5 seconds, and both
   must lie after the yes. Missing or contradictory: at best `insufficient`. A yes at or after the later of the two is no
   yes for that arming, and the night fails.
5. **Taken back.** A withdrawal, or a take report that does not say `taken: true`, whose arming is not among the staged
   rows: at best `insufficient`. One of the same day that names no arming takes back that day's, and the night fails.
6. **The night's own rows.** Only automatic armings and withdrawals of the session's own New York day are judged; the
   yes may be older. An automatic arming made after the last full session's close and not on this session's day fails the
   session, taken or not. One of a half day, made up to that day's close, is the half day's. It neither arms nor fails
   this session, but one still in force at the first entry leaves it at best `insufficient`. An arming in the order
   service's journal that nobody gave still fails, over the whole span. Rules 3 and 7 read every staged row.
7. **One arming, one account.** Two automatic armings on one day fail the night. Rows that name different accounts, or
   leave out the account where the api writes one: at best `insufficient`. Only `kill`, `kill_clear`, `step_up_used`,
   `step_up_failed` and `close_delivery` may name none.
8. **The first automatic night: one contract, one entry.** Counted over every engine's orders. An entry sent and never
   filled counts, and so does an order for more than one contract that filled one. More of either fails the night. Stops,
   exits and flattens beside their entry do not count; one whose intent has no entry that night: at best `insufficient`.
   - It binds automatic nights only, not a night armed by hand.
   - Every automatic night needs the order service's own first-night mark. Not staged or not readable: at best
     `insufficient`.
   - The night is the first one when the mark is `pending`, when there is no mark yet, or when it became `passed` only
     after that session's close. A mark that cannot be read, or an entry refused under `AUTO_FIRST_NIGHT_ONE_ENTRY`,
     holds the night to the same limit.
   - On such a night an entry whose sent row has no readable quantity, or a fill with no readable count: at best
     `insufficient`.
   - The refusal of a further entry under `AUTO_FIRST_NIGHT_ONE_ENTRY` is explained only by QD-DEC-0007, only as it
     says, and only when it was accepted before that session opened, by its own `accepted_at`. Otherwise such a
     refusal fails the night, and that result stays.
   - A first night with no entry is scored like any other. Whether the next night is still held to one contract is the
     order service's to say, by its mark.
9. **Standing latches.** Added to QD-EXP-0004's three: `LATCH_ENGINE_SILENT`, `LATCH_EXIT_NOT_FLAT`,
   `LATCH_SELL_REFUSED`, `LATCH_HELD_PAST_CLOSE`, `LATCH_BLIND_EXITS`, `LATCH_DATABASE_LOST`, and any `LATCH_` code no
   record names. A page of any of them fails the session, with or without a disarm row, from the span's start to the
   session's own end-of-day run (to the end of the day when that run's time cannot be read). A page with no readable time
   counts. A page row that cannot be read, or has no code: at best `insufficient`. A page after the close counts for its
   own night and for the next session.
10. **R1** is also `FAIL` on a `NO_STOP_ORDER_UNKNOWN` page of the span (with or without `_T<n>`), or on one with no
    readable time.
11. **R4** passes only with the end-of-day code `OK`. `EOD_RECONCILE_FAILED`, `EOD_RECONCILE_BROKER_UNREADABLE`,
    `EOD_POSITIONS_UNREADABLE` or no code is `UNKNOWN`; any other code is `FAIL`. An account the run says is not flat is
    `FAIL`. With the code `OK` it is still `UNKNOWN` when the run's time is missing, unreadable or before the close; when
    a count (compared, mismatches, orphans) is not a whole number of at least 0; when no order was compared on a night
    with fills; or when the run says something unreadable about being flat.
12. **After the owner's own disarm** a known action that neither arms nor disarms does not hide it. On an automatic
    night the evening command stages such rows (a kill, for one), which it does not on a night armed by hand. A
    `NOT_ARMED` refusal after his disarm is read the same on both.
13. **Builds.** A build counts only when its image digest is in the scorer's two lists. The digest of a new execution
    release is added beside the old one, never in its place, before a session on it is scored. Without it a good night is
    `insufficient`, or `fail` if a loss latch refused a signal.
14. **A stop that sold while the bot asked to sell.** The stop resting at the broker can fill just as the bot asks to
    sell. The bot then keeps its own reason although the stop sold.
    - **`stop_fill_decides_exit` null or false:** QD-EXP-0004's reading. The bot's reason is compared, and since our own
      sale has no fill, such a night is `insufficient` or `fail`.
    - **`stop_fill_decides_exit: true`:** the order that filled decides. The exit is `broker-stop` at the broker's fill
      time when the bot's plan is `closed` with a reason, one protect leg is the only closing leg with a fill, and it
      sold everything the entry bought. In every other case the exit is read as before. The table of explained exits
      does not change. The report names the reason the bot wrote.
    - **True is milder than QD-EXP-0004** where the paper desk's reason is `premium`, `breakeven` or `broker-stop` in
      the window: such a night can pass. It is stricter against any other reason. So it is the owner's to choose, and
      nothing chooses it for him.
    - Whatever he chooses: when two or more of the bot's plans name the same entry, the exit of each is unknown and the
      night is at best `insufficient`. This is **milder than QD-EXP-0004** where the exits compared there would have been
      unexplained: that night was a `fail` and is `insufficient` here. It is never a `pass`.
15. **A quote refused as not usable, for its age alone.** QD-EXP-0003's table explains a contract the clone refused for
    its quote's age only under the reason `stale-quote`. The clone now also writes `quote-not-usable`.
    - **`stale_refusal_is_quote_age` null or false:** the table as it is. `quote-not-usable` is unexplained, so an entry
      only the paper desk made fails the night.
    - **`stale_refusal_is_quote_age: true`:** that reason too is `quote_max_age`, only when market-data's code list holds
      `QUOTE_STALE` and nothing else, the quote's age is over 5 and at most 60 seconds, and the name is not marked
      halted.
    - **True is milder than QD-EXP-0004**, so it is the owner's to choose. It is read for no session before
      `first_session`, and never by QD-EXP-0003.

## An exit that was held

The order service can hold an exit: it accepts it, sends nothing yet, and sends it when it can. The bot posts it again
until it is sold.

**How long an exit was held is not judged under this record.** The order service writes a held exit down in its own
trade file, and the evening command does not stage that. So the scorer cannot see it. Every result lists
`held_exit_time` under `not_judged`. That means not judged. It does not mean passed, and no reader may take a `pass`
as saying that no exit was held.

What the scorer does see is judged as before: an exit refused with a `rejected` row is unexplained and fails the night,
a missing stop is R1's, and an exit at another bar than the paper desk's is a difference.

To judge the time, three things are needed first: the evening command stages it, the owner sets the longest time he
accepts, and a later record says so before the sessions it scores. No limit is written here, because nothing could
apply it.

## Verdict, stop rule and power

As in QD-EXP-0004. This is **rehearsal evidence only**: no session here counts toward a live evidence gate.

Six things are known that can give a better verdict here than under QD-EXP-0004.

- An automatic arming under the owner's yes counts as his (rule 2), one of a half day in the span too (rule 6),
  and the row of an automatic attempt is a known one (rule 2).
- The refusal of a second entry on the first automatic night is explained, when QD-DEC-0007 was accepted before that
  session opened (rule 8).
- A kill or another known row after the owner's own disarm does not hide that disarm (rule 12).
- A stop that sold decides the exit, only if the owner sets it so (rule 14).
- Two or more of the bot's plans that name one entry can turn a `fail` into `insufficient`, whatever the owner sets
  (rule 14, last point).
- A quote refused as not usable for its age alone is explained, only if the owner sets it so (rule 15).

The paper window of QD-EXP-0004 rule 4 stays open and still starts where it did. From this record's acceptance its end
is this record's `live_from`. While this record is not accepted, nothing in it can end the window.

## Run record

Append-only: a re-run gets a new experiment id.
