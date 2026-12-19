"""The exchange calendar the owner's evening command staged (market-data's `/calendar` body, unmodified): which days
are full sessions, half days or closed. Only a calendar that covers the range, says it is sound and reaches past the
scored day is read; anything else is an error, never a guess."""

from __future__ import annotations

import datetime as dt
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


class CalendarError(ValueError):
    """The staged calendar cannot be trusted for the range asked."""


def _iso(v: Any) -> dt.date | None:
    if not isinstance(v, str):
        return None
    try:
        d = dt.date.fromisoformat(v)
    except ValueError:
        return None
    return d if d.isoformat() == v else None


@dataclass(frozen=True)
class Calendar:
    start: dt.date
    end: dt.date
    full: frozenset[dt.date]
    half: frozenset[dt.date]

    def kind(self, day: dt.date) -> str:
        if not self.start <= day <= self.end:
            raise CalendarError("outside the staged range")
        return "full" if day in self.full else "half" if day in self.half else "closed"

    def full_sessions(self, start: dt.date, end: dt.date) -> list[dt.date]:
        if start < self.start or end > self.end:
            raise CalendarError("outside the staged range")
        return sorted(d for d in self.full if start <= d <= end)


def read_calendar(doc: Any, first: dt.date, day: dt.date) -> Calendar:
    """`doc` must ask for [first, a later end], cover it, report quality ok, and hold a session row after `day`."""
    if not isinstance(doc, Mapping):
        raise CalendarError("not an object")
    start, end = _iso(doc.get("start")), _iso(doc.get("end"))
    covers = doc.get("covers")
    c0 = _iso(covers.get("start")) if isinstance(covers, Mapping) else None
    c1 = _iso(covers.get("end")) if isinstance(covers, Mapping) else None
    if start != first or end is None or end <= day or c0 is None or c1 is None or c0 > start or c1 < end:
        raise CalendarError("range")
    quality = doc.get("quality")
    if not (isinstance(quality, Mapping) and quality.get("ok") is True):
        raise CalendarError("quality")
    rows = doc.get("sessions")
    if not isinstance(rows, list):
        raise CalendarError("sessions")
    full: set[dt.date] = set()
    half: set[dt.date] = set()
    for r in rows:
        d = _iso(r.get("date")) if isinstance(r, Mapping) else None
        if d is None or not isinstance(r.get("half_day"), bool) or not start <= d <= end:
            raise CalendarError("row")
        (half if r["half_day"] else full).add(d)
    if not any(d > day for d in full | half):
        raise CalendarError("no session after the scored day: a calendar cut short is not read")
    return Calendar(start, end, frozenset(full), frozenset(half))
