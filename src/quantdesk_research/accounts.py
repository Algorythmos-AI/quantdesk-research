"""Which execution and api rows may count as live evidence (D-032, infra docs/design/paper-account.md sections 4, 14).

Paper sessions are rehearsal evidence: they never count toward P5 or any `QD-` evidence gate (the owner's Q7). The
paper period runs under its own `account_ref` (`paper-main`, Q1) and the live account under `live-main`. An order
event carries `account_ref` and no `env`, so a row is told apart by its ref: a row is live only when its
`account_ref` is listed here, and when it carries an `env`, that `env` is `live`. Anything else (`paper-main`, a ref
not listed, no ref) is not live, so an unknown or renamed ref can never slip into a live gate. A new live ref is a
deliberate edit of this list.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable, Mapping, Sequence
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


# Where the paper period starts in the registry: QD-EXP-0003 is superseded from the first armed paper session, and
# QD-EXP-0004's first session is that session. The earliest date either names is the start.
PAPER_PERIOD_STARTS = (("QD-EXP-0003", "superseded_from"), ("QD-EXP-0004", "first_session"))


def paper_from(records: Iterable[Any]) -> dt.date | None:
    """The first day of the paper period from the registry, or None when no record names one."""
    days: list[dt.date] = []
    for r in records:
        for rid, field in PAPER_PERIOD_STARTS:
            v = r.meta.get(field) if r.id == rid else None
            if isinstance(v, dt.date):
                days.append(v)
            elif isinstance(v, str):
                try:
                    days.append(dt.date.fromisoformat(v))
                except ValueError:
                    continue
    return min(days, default=None)


def require_live_decisions(rows: Sequence[Mapping[str, Any]], day: dt.date, start: dt.date | None) -> None:
    """`decisions/live` as live evidence. From the paper period's start (or on any day when the registry names no
    start) the clone trades on the paper account, so its decisions are rehearsal evidence: the day is refused
    (`NotLiveEvidence`) unless it has rows and every row carries `env: live`. Before it, rows are read as written."""
    if start is not None and day < start:
        return
    if not rows or any(r.get("env") != "live" for r in rows):
        raise NotLiveEvidence("decisions/live: not the live account's")
