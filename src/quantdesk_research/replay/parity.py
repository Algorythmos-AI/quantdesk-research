"""Compare a candidate trace with a reference trace.

Classification is by field, never by a tag the engine supplies. Candidates, signals, entry decisions and the
entry, stop and target levels must be identical; a difference in any of them is a failure. Execution notes are
counted under the codes of the QD-DEC-0001 record; a code that is not registered there is a failure.
"""

from __future__ import annotations

import datetime as dt
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal

from quantdesk_research.replay.protocol import Candidate, DecisionTrace, EntryDecision, freeze

DECISION_FIELDS = ("candidates", "signals", "entry_decisions", "levels")
LEVELS = ("entry", "stop", "target")
Verdict = Literal["pass", "fail", "insufficient"]


class TraceError(ValueError):
    """A trace that cannot be compared (a key used twice, a session or engine that does not match)."""


MIN_SESSIONS = 20  # pre-registered in QD-EXP-0001/0002; the floor of every verdict


@dataclass(frozen=True)
class CategoryParity:
    reference: int
    candidate: int
    matched: int
    missing: int  # in the reference, not in the candidate
    extra: int  # in the candidate, not in the reference
    changed: int  # same key, different content
    excused: int = 0  # differences on keys carrying a registered decision-change code; counted apart, still failures

    @property
    def identical(self) -> bool:
        # QD-EXP-0001/0002: a decision-field difference is a failure whatever its code. The codes come from the
        # candidate's own notes, so they label a difference for the report; they never excuse it
        return self.missing == 0 and self.extra == 0 and self.changed == 0 and self.excused == 0


@dataclass(frozen=True)
class SessionParity:
    engine: str
    session: str  # ISO date
    categories: Mapping[str, CategoryParity]
    level_changes: Mapping[str, int]  # {"entry": n, "stop": n, "target": n}
    execution_counts: Mapping[str, int]  # registered codes only
    unregistered_counts: Mapping[str, int]
    decision_change_counts: Mapping[str, int]

    @property
    def identical(self) -> bool:
        return all(c.identical for c in self.categories.values())

    @property
    def passed(self) -> bool:
        return self.identical and not self.unregistered_counts


@dataclass(frozen=True)
class ParityReport:
    engine: str
    sessions: tuple[SessionParity, ...]
    required_sessions: int
    registered_codes: tuple[str, ...]
    registered_decision_changes: tuple[str, ...] = ()
    notes: Mapping[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        # the gate this report applies, and the one it states: never below the pre-registered floor
        object.__setattr__(self, "required_sessions", max(self.required_sessions, MIN_SESSIONS))

    @property
    def verdict(self) -> Verdict:
        # QD-EXP-0002 rule 4: with fewer sessions than the pre-registered 20 the run is insufficient, whatever any of
        # them showed; QD-EXP-0001/0002 fix the number in advance, so no caller may ask for fewer and get a pass
        if len(self.sessions) < self.required_sessions:
            return "insufficient"
        if any(not s.passed for s in self.sessions):
            return "fail"
        return "pass"


def _candidates(items: Sequence[Candidate]) -> dict[str, int]:
    out = {c.key: c.rank for c in items}
    if len(out) != len(items):
        raise TraceError("duplicate_key")
    return out


def _stamp(t: dt.datetime) -> str:
    return t.astimezone(dt.UTC).isoformat()


def _entries(items: Sequence[EntryDecision]) -> dict[str, EntryDecision]:
    out = {f"{e.key}|{_stamp(e.at)}": e for e in items}
    if len(out) != len(items):
        raise TraceError("duplicate_key")
    return out


def _base(k: str) -> str:
    return k.split("|", 1)[0]


def _cat(
    ref: Mapping[str, object], cand: Mapping[str, object], excused: frozenset[str] = frozenset()
) -> CategoryParity:
    both = ref.keys() & cand.keys()
    diff = {k for k in both if ref[k] != cand[k]}
    missing, extra = ref.keys() - cand.keys(), cand.keys() - ref.keys()
    skipped = sum(1 for k in (*missing, *extra, *diff) if _base(k) in excused)
    return CategoryParity(
        len(ref),
        len(cand),
        len(both) - len(diff),
        sum(1 for k in missing if _base(k) not in excused),
        sum(1 for k in extra if _base(k) not in excused),
        sum(1 for k in diff if _base(k) not in excused),
        skipped,
    )


def _levels(
    ref: Mapping[str, EntryDecision], cand: Mapping[str, EntryDecision], excused: frozenset[str]
) -> tuple[CategoryParity, dict[str, int]]:
    by = dict.fromkeys(LEVELS, 0)
    changed = skipped = 0
    both = ref.keys() & cand.keys()
    for k in both:
        a, b = ref[k], cand[k]
        diffs = (a.entry_level != b.entry_level, a.stop_level != b.stop_level, a.target_level != b.target_level)
        if not any(diffs):
            continue
        if _base(k) in excused:
            skipped += 1
            continue
        for name, d in zip(LEVELS, diffs, strict=True):
            by[name] += d
        changed += 1
    return CategoryParity(len(both), len(both), len(both) - changed - skipped, 0, 0, changed, skipped), by


def compare(
    reference: DecisionTrace,
    candidate: DecisionTrace,
    registered: Mapping[str, str],
    decision_changes: Mapping[str, str] | None = None,
) -> SessionParity:
    """Parity of one session.

    `registered` maps each QD-DEC-0001 execution-difference code to its heading. `decision_changes` maps each
    pre-registered decision-change code the same way: a note with such a code on a key excuses the differences of that
    key in the decision fields as `excused`, counted apart but still a failure (QD-EXP-0001/0002); it labels nothing for
    other keys.
    """
    changes = decision_changes or {}
    ref, cand = freeze(reference), freeze(candidate)
    if (ref.engine, ref.session) != (cand.engine, cand.session):
        raise TraceError("engine_or_session_mismatch")

    sigs_r = {f"{s.key}|{s.code}|{_stamp(s.at)}": s.code for s in ref.signals}
    sigs_c = {f"{s.key}|{s.code}|{_stamp(s.at)}": s.code for s in cand.signals}
    if len(sigs_r) != len(ref.signals) or len(sigs_c) != len(cand.signals):
        raise TraceError("duplicate_key")
    ents_r, ents_c = _entries(ref.entries), _entries(cand.entries)
    counts = Counter(n.code for n in cand.execution_notes)
    excused = frozenset(n.key for n in cand.execution_notes if n.code in changes)
    cat_levels, level_changes = _levels(ents_r, ents_c, excused)

    return SessionParity(
        cand.engine,
        cand.session.isoformat(),
        {
            "candidates": _cat(_candidates(ref.candidates), _candidates(cand.candidates), excused),
            "signals": _cat(sigs_r, sigs_c, excused),
            "entry_decisions": _cat(
                {k: (e.enter, e.side, e.reason) for k, e in ents_r.items()},
                {k: (e.enter, e.side, e.reason) for k, e in ents_c.items()},
                excused,
            ),
            "levels": cat_levels,
        },
        level_changes,
        {c: n for c, n in sorted(counts.items()) if c in registered},
        {c: n for c, n in sorted(counts.items()) if c not in registered and c not in changes},
        {c: n for c, n in sorted(counts.items()) if c in changes},
    )
