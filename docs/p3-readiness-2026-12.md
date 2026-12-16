# P3 readiness: QD-EXP-0002, the options clone's golden replay (state on 2026-12-16)

This note says what is ready, what is missing, and what waits on the owner before the clone's first replay. It reads no
session's decisions, trades or results: QD-EXP-0002, QD-DEC-0003 and QD-DEC-0001 are PROPOSED, and until the owner
accepts them nothing of a session is opened, listed, counted or summarised. It edits no record. The state it starts
from is `quantdesk-infra` `docs/handover/p3-result.md` (2026-12-05); the procedure is `docs/replay-extraction.md`.

Gap Hunter (QD-EXP-0001) is out of scope: it waits for the next phase, after the clone's result is recorded.

## 1. p3-result.md's owner steps

| Step | State | Evidence |
|---|---|---|
| 1. Merge research#2, options-clone#2, gap-hunter#2 | done | research#2 merged 2026-12-04 (converter, procedure, QD-DEC-0003); options-clone#2 merged 2026-12-04 (`plan.state_blocks`, `kill` first in REASON_ORDER, levels only when entered); gap-hunter#2 merged 2026-12-04 (Decimal plan) |
| 1. Accept or amend QD-DEC-0001, QD-EXP-0001/0002, QD-DEC-0003 | **not done** | all four are `status: PROPOSED` on `integration` |
| 2. Wait for 20 comparable sessions | decided 2026-12-05 | QD-DEC-0003 rule 7 |
| 3. Tokens, restore, edition copies, SIP fetch, tape, revoke | **not done** | owner-only; Phase B |
| 4. Marks helper `scripts/replay_marks.py` | done | options-clone#4 merged 2026-12-04 |
| 4. `factory()` for the harness command line | done | options-clone#4: `quantdesk_options_clone.replay:factory` |
| 5. Convert, replay, write QD-EXP-0002's Results once | **not done** | Phase B, after acceptance and after 2026-12-18 is sealed |

Merged since p3-result.md, on the same path: research#3 (registers `levels_bars_quality`), research#9 (a decision-change
code labels a difference and never excuses it), research#10 and #12 (the harness and its command line refuse fewer
than 20 sessions); options-clone#7 and #8 (bars quality), options-clone#15 (entry limit on the gateway's grid, and no
entry without a grid tick for its stop).

## 2. The calendar (A2)

Regular full sessions from 2026-11-19, by the exchange table carried in the engine (`levels.HOLIDAYS` and
`levels.HALF_DAYS`, `quantdesk-options-clone`, covered through 2029-12-31). This reads no data:

| # | Sessions |
|---|---|
| 1–5 | 2026-11-19, 11-20, 11-23, 11-24, 11-25 |
| 6–10 | 2026-11-30, 12-01, 12-02, 12-03, 12-04 |
| 11–15 | 2026-12-07, 12-08, 12-09, 12-10, 12-11 |
| 16–20 | 2026-12-14, 12-15, 12-16, 12-17, **12-18** |

Not full sessions in the window: 2026-11-26 (holiday), 2026-11-27 (half day). The next ones after it: 2026-12-24 (half
day), 2026-12-25 (holiday). The 20th comparable full session closes on **2026-12-18**, as p3-result.md says.

Two consequences of the selection rule, which takes "the 20 most recent regular full sessions before the cut date":

- **The cut date fixes the sample.** A cut date of 2026-12-19, 12-20 or 12-21 selects exactly 11-19 to 12-18; a later
  one drops 11-19 and takes 12-21 onwards. The cut date is the owner's to set, and is written before any replay runs.
- **There is no slack.** The window cannot start before 2026-11-19 (QD-DEC-0003 rule 3), so if any one of the 20
  sessions lacks an input, fewer than 20 qualify and the run is `insufficient`.

## 3. Code (A3)

- **Open bug, fixed in research#13.** The converter read the `premarket` row's `high_low` as `[low, high]`; production
  writes `[high, low]`. On real journals every `edition` name would have had PMKH and PMKL swapped silently, and every
  helper-marked session would have been refused (`marks_disagree_with_premarket_row`). The fixture carried the same
  reversed order, so the tests passed. It was first reported in options-clone#4's description and was still open.
- **Added in research#14:** `scripts/replay_fetch_list.py`, the owner's per-session list of names to fetch (the bars,
  and the daily bars for the marks helper), from the restored journal. It prints counts only.
- **Synthetic round trip at the floor of 20.** Twenty synthetic sessions dated on the calendar above were decided by
  the real `quantdesk_options_clone.replay:factory`. The trace was written back in production's decision-line shape,
  turned into the reference by the converter's own `clone_reference`, and written with its `SessionWriter`; the plan,
  bars and quotes were written directly, not through `extract_replay_inputs.py`. Results:
  - the mapping was identical on 20 of 20 sessions (526 signals and 502 entry decisions, 3 sessions with none);
  - `qd-research … replay --engine options_clone --decider quantdesk_options_clone.replay:factory` at the default
    floor printed `verdict: pass` and exited 0.

  Controls: the same run with 19 sessions gave `insufficient` (exit 1); one changed reason gave `fail` (exit 1);
  `--required-sessions 1` was refused (exit 2).

  What it covers: the decision-line mapping of candidates, signals and refused entry decisions, the harness command
  line with the real factory, and the floor. What it does not cover: the converter command itself (journal to plan,
  tape parquet, edition and helper marks, state blocks), which the converter's unit tests cover one session at a time;
  and an entered signal's stop and target, since no synthetic decision entered. It proves nothing about production
  parity.
- The clone decider and today's harness agree on the trace protocol (the run above used research `src` first on the path;
  options-clone pins an older research commit for its own tests only).
- `docs/replay-extraction.md` is corrected here: the cut date and session list in §3.6, the factory in §3.7, and the
  round trip's floor.

## 4. Missing, in order

1. The owner's written acceptance or amendment of QD-EXP-0002, QD-DEC-0003 and QD-DEC-0001. Before that, the owner
   decides items 2 and 3, because they change what the records would pre-register.
2. **Production's options logic over the window.** QD-DEC-0003 rule 3 counts a session only if production's decision
   rules that day are the ported ones (the port is pinned at 2026-11-28). That the clone's sessions from 2026-11-19 to
   2026-12-18 all ran logic the port matches was not checked in p3-result.md (2026-12-05). At the owner's request it
   was checked on 2026-12-16, read-only, and the result is kept privately: no production change in the window alters
   the four decision fields as the replay compares them. Two assumptions remain, and both are checkable: each session
   ran production's `integration` head (the `armed` row's `release_commit`), and 2026-11-19 ran the SIP feed (the
   converter refuses a session whose `armed` row lacks it). Which sessions count stays the owner's decision, taken
   before the records are accepted.
3. **Decision changes fail by design.** QD-DEC-0001 registers deliberate decision changes the live clone makes and the
   paper desk did not: shock pause, halt pause, expiry-day cutoff, 5-second quote age, the `usable` flag, malformed
   event rows. options-clone's `docs/differences.md` (items 1–4) says a golden replay reports them as failures, because
   the paper reference was recorded without them. Since research#9 a code labels such a difference and never excuses
   it, so any session on which one of them bites is not identical, and QD-EXP-0002's 20-of-20 rule makes the run a
   `fail`. The decider does not yet emit these codes, so such differences would also be unlabelled. Emitting them
   touches the decision module of the live path, so it is not done here.
4. Whether a session with `edition` names and no edition copy may fall back to the marks helper (§5); today it is
   refused.
5. The cut date (owner-set; see §2).
6. Merge research#13 and research#14.
7. After 2026-12-18 is sealed: the owner's command sheet (restore, edition copies, fetch list, SIP bars, daily bars
   for `tape` names, tape parts, event files, sha256 manifest, revoke).
8. Check the fetched folder against the manifest and QD-DEC-0003's sources; convert; replay once; write QD-EXP-0002's
   Results section once.

## 5. Where this differs from p3-result.md

- The marks helper and the clone's `factory()` are not follow-ups: both merged in options-clone#4 on 2026-12-04.
- "Both engines' fixtures … `pass` through the harness command line": that run used `--required-sessions 1`, which the
  command line has refused since research#10 and #12. The clone's round trip has been redone at 20 sessions (§3).
- The converter's pre-market order was wrong (§3); p3-result.md's "21 tests load its output" did not catch it.
- `docs/replay-extraction.md` §3.3 says a session with no edition copy falls back to the marks helper for every name.
  The converter does not: an `edition` name without a copy refuses the session (`edition_missing`), as QD-DEC-0003
  rule 1 declares no fallback. With no slack (§2), one such session makes the run `insufficient`. research#14 flags it
  per session before anything is fetched; whether to declare a fallback is the owner's decision.
- "Comparable from 2026-11-19" with no end assumes production's options logic did not change after the port; see §4
  item 2.
