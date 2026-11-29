"""Live decisions against the paper production's decisions for the same engine, matched by decision key.

Counts and codes only: a key may embed a symbol and never leaves this module. A difference whose live side carries a
code registered in QD-DEC-0001 is `explained`; any other difference is `unexplained`.
"""

from __future__ import annotations

import datetime as dt
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal


class DriftError(ValueError):
    """Decisions that cannot be matched (a key used twice on one side)."""


@dataclass(frozen=True)
class DriftDecision:
    engine: str
    day: dt.date
    key: str  # opaque; may embed a symbol
    decision: str  # a lowercase snake code, e.g. an entry or a skip reason
    execution_code: str | None = None  # a QD-DEC-0001 code, on the live side only


@dataclass(frozen=True)
class DriftDay:
    engine: str
    day: dt.date
    live: int
    paper: int
    identical: int
    explained: int
    unexplained: int
    live_only: int
    paper_only: int
    agreement_rate: Decimal | None  # identical / (every key on either side); None for a day with no decisions
    transitions: Mapping[str, int]  # "<paper code>_to_<live code>" for each differing pair
    explained_by: Mapping[str, int]  # registered code -> count


def _index(items: Sequence[DriftDecision]) -> dict[str, DriftDecision]:
    out = {d.key: d for d in items}
    if len(out) != len(items):
        raise DriftError("duplicate_key")
    return out


def compare_decisions(
    live: Iterable[DriftDecision], paper: Iterable[DriftDecision], registered: Mapping[str, str]
) -> list[DriftDay]:
    """One DriftDay per (engine, day) present on either side."""
    lv: dict[tuple[str, dt.date], list[DriftDecision]] = defaultdict(list)
    pp: dict[tuple[str, dt.date], list[DriftDecision]] = defaultdict(list)
    for d in live:
        lv[(d.engine, d.day)].append(d)
    for d in paper:
        pp[(d.engine, d.day)].append(d)
    days: list[DriftDay] = []
    for k in sorted(set(lv) | set(pp)):
        a, b = _index(lv.get(k, [])), _index(pp.get(k, []))
        both = a.keys() & b.keys()
        same = sum(1 for x in both if a[x].decision == b[x].decision)
        trans: Counter[str] = Counter()
        by: Counter[str] = Counter()
        explained = 0
        for x in sorted(both):
            if a[x].decision == b[x].decision:
                continue
            trans[f"{b[x].decision}_to_{a[x].decision}"] += 1
            code = a[x].execution_code
            if code is not None and code in registered:
                explained += 1
                by[code] += 1
        union = len(a.keys() | b.keys())
        days.append(
            DriftDay(
                k[0],
                k[1],
                len(a),
                len(b),
                same,
                explained,
                len(both) - same - explained,
                len(a.keys() - b.keys()),
                len(b.keys() - a.keys()),
                None if union == 0 else Decimal(same) / Decimal(union),
                dict(sorted(trans.items())),
                dict(sorted(by.items())),
            )
        )
    return days
