"""Which execution and api rows may count as live evidence (D-032, infra docs/design/paper-account.md sections 4, 14).

Paper sessions are rehearsal evidence: they never count toward P5 or any `QD-` evidence gate (the owner's Q7). The
first guard is the date: every day of the paper window in the registry (`paper_window`) is not live evidence,
whatever its rows say, since a label is the owner's to choose and an order event has no `env`. The second guard is
the label: outside the window a row is live only when its `account_ref` is listed here (`live-main`, Q1) and any
`env` it carries is `live`; `paper-main`, a ref not listed or no ref is not live. A new live ref is a deliberate edit.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from quantdesk_research.tca.events import EventError

LIVE_ACCOUNT_REFS: frozenset[str] = frozenset({"live-main"})


class NotLiveEvidence(EventError):
    """Rows that are not the live account's: they feed no live evidence gate. The text never names the ref."""


def is_live(row: Mapping[str, Any]) -> bool:
    if row.get("account_ref") not in LIVE_ACCOUNT_REFS:
        return False
    return "env" not in row or row.get("env") == "live"


def require_live(rows: list[Mapping[str, Any]]) -> None:
    """Refuse a set of rows that mixes accounts (`EventError`) or is not the live account's (`NotLiveEvidence`).
    No rows is not a refusal: the caller decides what an empty input means."""
    refs = {(r.get("account_ref"), r.get("env", "live")) for r in rows}
    if len(refs) > 1:
        raise EventError("account_ref: rows of more than one account")
    if rows and not is_live(rows[0]):
        raise NotLiveEvidence("account_ref: not the live account")


# The paper window [paper_from, live_from) from the registry (QD-EXP-0004 rule 4): paper_from is the earlier of
# QD-EXP-0003's superseded_from and QD-EXP-0004's first_session; live_from (QD-EXP-0004) is null until the owner's
# swap, and the window stays open-ended while it is.
PAPER_PERIOD_STARTS = (("QD-EXP-0003", "superseded_from"), ("QD-EXP-0004", "first_session"))
WINDOW_RECORD = "QD-EXP-0004"


def _day(v: Any) -> dt.date | None:
    if isinstance(v, dt.date):
        return v
    if isinstance(v, str):
        try:
            return dt.date.fromisoformat(v)
        except ValueError:
            return None
    return None


@dataclass(frozen=True)
class PaperWindow:
    start: dt.date
    end: dt.date | None  # live_from, exclusive; None: open-ended

    def holds(self, day: dt.date) -> bool:
        return self.start <= day and (self.end is None or day < self.end)


def paper_window(records: Iterable[Any]) -> PaperWindow | None:
    """The paper window, or None when the registry does not say it readably (no start, or QD-EXP-0004 without a
    `live_from` key, one that is neither null nor a date, or one on or before its `first_session`): the caller
    refuses."""
    starts: list[dt.date] = []
    end: dt.date | None = None
    end_read = False
    for r in records:
        for rid, field in PAPER_PERIOD_STARTS:
            if r.id == rid and (d := _day(r.meta.get(field))) is not None:
                starts.append(d)
        if r.id == WINDOW_RECORD:
            if "live_from" not in r.meta:
                return None
            v = r.meta["live_from"]
            end = _day(v)
            if v is not None and end is None:
                return None
            first = _day(r.meta.get("first_session"))
            if end is not None and (first is None or end <= first):
                return None  # a live_from on or before the first session would shut or invert the window
            end_read = True
    if not starts or not end_read:
        return None
    return PaperWindow(min(starts), end)


def require_not_paper_day(day: dt.date, window: PaperWindow) -> None:
    """A day in the paper window is rehearsal evidence by its date, whatever its rows' labels say."""
    if window.holds(day):
        raise NotLiveEvidence("the paper window")
