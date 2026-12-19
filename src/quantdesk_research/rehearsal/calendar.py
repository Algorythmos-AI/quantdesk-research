"""The exchange calendar the owner's evening command staged (market-data's `/calendar` body, unmodified): which days
are full sessions, half days or closed. market-data holds only ten days back, so each evening stages its own window
(ten days before to a week after the scored day) and research keeps every window in an append-only archive; the span
from the first session to the scored day is read from the union of the archive. Only a window that covers its range,
says it is sound and reaches past its day is read; a day no window covers is a gap, and two windows that disagree on
a day are an error: never a guess."""

from __future__ import annotations

import datetime as dt
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any


class CalendarError(ValueError):
    """The staged calendar cannot be trusted for the range asked, or two archived windows disagree on a day."""


class CalendarGap(CalendarError):
    """No archived window covers `day`."""

    def __init__(self, day: dt.date) -> None:
        super().__init__(f"no staged calendar covers {day.isoformat()}")
        self.day = day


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


def read_calendar(doc: Any, day: dt.date) -> Calendar:
    """`doc` must ask for a range that ends after `day`, cover that range, report quality ok, and hold a session row
    after `day` (a calendar cut short is not read). Its start may be after `day`: an evening run more than nine days
    late can only get a window from nine days before its own date (market-data holds ten), and the union of the
    archive then decides `day`."""
    if not isinstance(doc, Mapping):
        raise CalendarError("not an object")
    start, end = _iso(doc.get("start")), _iso(doc.get("end"))
    covers = doc.get("covers")
    c0 = _iso(covers.get("start")) if isinstance(covers, Mapping) else None
    c1 = _iso(covers.get("end")) if isinstance(covers, Mapping) else None
    if (
        start is None
        or end is None
        or start > end
        or not day < end
        or c0 is None
        or c1 is None
        or c0 > start
        or c1 < end
    ):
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


def union(
    calendars: Sequence[Calendar], start: dt.date, end: dt.date, unavailable: frozenset[dt.date] = frozenset()
) -> Calendar:
    """One calendar for [start, end] from the archived windows. A day a window covers takes its kind, and every window
    that covers a day must say the same of it. A day no window covers is: a full session when the owner recorded that
    its calendar is unavailable (`unavailable`; scored `insufficient`, never a pass); closed when it is a Saturday or
    a Sunday (no US exchange session falls on one); otherwise a gap (CalendarGap names the first). An owner's
    unavailable record on a day a window covers is a contradiction, an error."""
    full: set[dt.date] = set()
    half: set[dt.date] = set()
    d = start
    while d <= end:
        kinds = {c.kind(d) for c in calendars if c.start <= d <= c.end}
        if kinds and d in unavailable:
            raise CalendarError(f"{d.isoformat()} is recorded unavailable, yet a staged calendar covers it")
        if not kinds:
            if d in unavailable:
                kinds = {"full"}
            elif d.weekday() >= 5:
                kinds = {"closed"}
            else:
                raise CalendarGap(d)
        if len(kinds) > 1:
            raise CalendarError(f"the staged calendars disagree on {d.isoformat()}")
        kind = kinds.pop()
        if kind == "full":
            full.add(d)
        elif kind == "half":
            half.add(d)
        d += dt.timedelta(days=1)
    return Calendar(start, end, frozenset(full), frozenset(half))
