---
id: QD-DEC-0003
title: What a golden replay reads when the backups hold less than the layout assumes
status: PROPOSED
date: "2026-12-05"
---

## Context

QD-EXP-0001 and QD-EXP-0002 select "the 20 most recent regular full sessions before the cut date for which
production's backups hold every input". `docs/replay-extraction.md` §1 shows that production never persisted
four of the inputs the layout needs: 1-minute bars (both engines), the stock quote stream (both), the option chain
and its quotes (clone), and the clone's marks. Read literally, the selection rule picks no session and both
experiments are `insufficient` for ever. The choice of substitutes is a decision about what the replay proves,
so it is registered here before any session is converted or viewed.

## Decision

1. **Substitute sources, declared in the manifest.** A session's inputs may come from these sources and no other,
   and `manifest.extraction.sources` names which was used for each:
   - stock bars: the vendor's SIP 1-minute history, fetched by the owner (`sip_fetched`);
   - stock quotes: the vendor's SIP quote history (`sip_fetched`); for Gap Hunter only, when none was fetched, the
     journal's `nbbo` at `ts − quote_age_s` (`journal_nbbo`), which is the quote production acted on and nothing
     between decisions;
   - option quotes: the lab tape's option parts (`lab_tape_opra`), filtered to the session's names and expiries;
   - contract volume and open interest: the tape's maxima for the day;
   - marks: for a name whose `names` row says `edition`, the dashboard's stored copy of the session's options
     edition, the latest received at or before the arm, read with the engine's level names and strong set exactly
     as production read it, plus the recorded pre-market high and low (`edition_copy`); for a `tape` name, the
     engine repository's marks helper, accepted only when its PMKH and PMKL equal the recorded pre-market high and
     low (tolerance 1e-4); otherwise the session is refused, never patched;
   - calendar: production's dashboard `market-calendar.json`; events: the event files at the release that ran.
2. **Execution state is a plan input.** `plan.state_blocks` carries, per name and bar end, the block gates the
   runner held (`kill`, `latch`, `off`, `open-position`, `loss-pause`, `cooldown`, `stalled`) as its decision
   lines recorded them. The clone decider refuses those bars with production's reason. A replay without them would
   fail on every bar production refused for a reason no decider can derive from market data.
3. **Session window = the production logic the port matches.** A session counts only if production's decision
   rules on that day are the ported ones: for Gap Hunter the gap and rotation rules (from their arming dates to
   the day before production's momentum rules began); for the clone from the first SIP-only session with finished
   2-minute bars. The trial ids are passed to the converter on the command line and are not written in this
   repository.
4. **Levels only for orders production sent.** The reference `stop_level` and `target_level` exist only for an
   entered signal (from the plan file). A refused signal's levels are `None` in the reference, and the clone
   decider emits them only when it enters (its replay PR); parity compares the levels of every matched entry
   decision, so a refused one matches on its entry level alone.
5. **Broker refusals are entries.** A decision line with `action: entry-refused` records a decision to enter that
   the order route refused. It counts as `enter: true` in the reference and is counted separately
   (`broker_refused`) in the manifest.
6. **One converter commit per session.** `manifest.extraction.converter` records the converter's commit; a
   session converted again gets a new directory (the converter refuses to overwrite one).
7. **The verdict rule is unchanged.** 20-of-20 stands. With the comparable windows at most 6 (Gap Hunter) and 10
   (clone) full sessions on 2026-12-05, a run today records `insufficient` for both; it is not a pass and not a
   fail. Owner decision (2026-12-05): **wait**. The clone's first replay runs once 20 comparable full sessions
   exist (2026-12-18 at the earliest; the owner's extraction may begin before then). No early read of the counts
   is taken, so no `insufficient` verdict is recorded for QD-EXP-0002.

## Consequences

- Order: the options clone goes live first (owner decision, 2026-12-05), so QD-EXP-0002's inputs and verdict come
  first; QD-EXP-0001 follows once that result is recorded and may stay unrun in this phase.

- `scripts/extract_replay_inputs.py` implements 1–6; `docs/replay-extraction.md` gives the owner's commands.
- The engines take two behaviour-identical fixes found by a synthetic end-to-end run (converter → loader →
  decider): the clone reads `plan.state_blocks` and orders `kill` first; Gap Hunter turns the plan's Decimal
  numbers into floats at `Pool.from_plan`, where they had made every selection fail silently.
- What is not changed: QD-DEC-0001's codes, the experiments' selection text and pass rule, production, its host,
  its backups. A difference a replay then shows is still an engine fix PR or a new registered decision change.
- What a replay still cannot show is listed in `docs/replay-extraction.md` §5: quote visibility timing, volume at
  decision time, tape coverage, and rules production adopted after the port.
