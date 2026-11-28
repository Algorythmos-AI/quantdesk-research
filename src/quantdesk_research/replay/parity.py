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


@dataclass(frozen=True)
class CategoryParity:
    reference: int
    candidate: int
    matched: int
    missing: int  # in the reference, not in the candidate
    extra: int  # in the candidate, not in the reference
    changed: int  # same key, different content

    @property
    def identical(self) -> bool:
        return self.missing == 0 and self.extra == 0 and self.changed == 0


@dataclass(frozen=True)
class SessionParity:
    engine: str
    session: str  # ISO date
    categories: Mapping[str, CategoryParity]
    level_changes: Mapping[str, int]  # {"entry": n, "stop": n, "target": n}
    execution_counts: Mapping[str, int]  # registered codes only
    unregistered_counts: Mapping[str, int]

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
    notes: Mapping[str, int] = field(default_factory=dict)

    @property
    def verdict(self) -> Verdict:
        if any(not s.passed for s in self.sessions):
            return "fail"
        if len(self.sessions) < self.required_sessions:
            return "insufficient"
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


def _cat(ref: Mapping[str, object], cand: Mapping[str, object]) -> CategoryParity:
    both = ref.keys() & cand.keys()
    changed = sum(1 for k in both if ref[k] != cand[k])
    return CategoryParity(
        len(ref),
        len(cand),
        len(both) - changed,
        len(ref.keys() - cand.keys()),
        len(cand.keys() - ref.keys()),
        changed,
    )


def _levels(
    ref: Mapping[str, EntryDecision], cand: Mapping[str, EntryDecision]
) -> tuple[CategoryParity, dict[str, int]]:
    by = dict.fromkeys(LEVELS, 0)
    changed = 0
    both = ref.keys() & cand.keys()
    for k in both:
        a, b = ref[k], cand[k]
        diffs = (
            a.entry_level != b.entry_level,
            a.stop_level != b.stop_level,
            a.target_level != b.target_level,
        )
        for name, d in zip(LEVELS, diffs, strict=True):
            by[name] += d
        changed += any(diffs)
    return CategoryParity(len(both), len(both), len(both) - changed, 0, 0, changed), by


def compare(reference: DecisionTrace, candidate: DecisionTrace, registered: Mapping[str, str]) -> SessionParity:
    """Parity of one session. `registered` maps each QD-DEC-0001 code to its heading."""
    ref, cand = freeze(reference), freeze(candidate)
    if (ref.engine, ref.session) != (cand.engine, cand.session):
        raise TraceError("engine_or_session_mismatch")

    sigs_r = {f"{s.key}|{s.code}|{_stamp(s.at)}": s.code for s in ref.signals}
    sigs_c = {f"{s.key}|{s.code}|{_stamp(s.at)}": s.code for s in cand.signals}
    if len(sigs_r) != len(ref.signals) or len(sigs_c) != len(cand.signals):
        raise TraceError("duplicate_key")
    ents_r, ents_c = _entries(ref.entries), _entries(cand.entries)
    cat_levels, level_changes = _levels(ents_r, ents_c)

    counts = Counter(n.code for n in cand.execution_notes)
    return SessionParity(
        cand.engine,
        cand.session.isoformat(),
        {
            "candidates": _cat(_candidates(ref.candidates), _candidates(cand.candidates)),
            "signals": _cat(sigs_r, sigs_c),
            "entry_decisions": _cat(
                {k: (e.enter, e.side, e.reason) for k, e in ents_r.items()},
                {k: (e.enter, e.side, e.reason) for k, e in ents_c.items()},
            ),
            "levels": cat_levels,
        },
        level_changes,
        {c: n for c, n in sorted(counts.items()) if c in registered},
        {c: n for c, n in sorted(counts.items()) if c not in registered},
    )
