"""QD-EXP-0003's figures, read from its own front matter: the scorer runs only on what the owner accepted."""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

RECORD_ID = re.compile(r"^QD-EXP-\d{4}$")
COUNTS = ("consecutive_sessions", "min_matched_entries", "fail_after_failed_sessions", "fail_after_full_sessions")


class RecordError(ValueError):
    """`not_accepted`: the record's status is not ACCEPTED. `figures`: a figure is missing or not of its type."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code} {detail}".strip())
        self.code = code
        self.detail = detail


@dataclass(frozen=True)
class Figures:
    first_session: dt.date
    consecutive_sessions: int
    min_matched_entries: int
    fail_after_failed_sessions: int
    fail_after_full_sessions: int
    explain_with_decision_changes: bool  # the record's departure from QD-DEC-0001 rule 2; false strikes it
    superseded_by: str | None
    superseded_from: dt.date | None


def _date(v: Any, field: str) -> dt.date:
    if isinstance(v, dt.date) and not isinstance(v, dt.datetime):
        return v
    if isinstance(v, str):
        try:
            d = dt.date.fromisoformat(v)
        except ValueError:
            raise RecordError("figures", field) from None
        if d.isoformat() == v:
            return d
    raise RecordError("figures", field)


def figures(meta: Mapping[str, Any], status: str) -> Figures:
    """Every figure is required and strictly typed; there is no default to fall back on."""
    if status != "ACCEPTED":
        raise RecordError("not_accepted", status)
    for k in (*COUNTS, "first_session", "explain_with_decision_changes", "superseded_by", "superseded_from"):
        if k not in meta:
            raise RecordError("figures", k)
    counts = []
    for k in COUNTS:
        v = meta[k]
        if not isinstance(v, int) or isinstance(v, bool) or v < 1:
            raise RecordError("figures", k)
        counts.append(v)
    explain = meta["explain_with_decision_changes"]
    if not isinstance(explain, bool):
        raise RecordError("figures", "explain_with_decision_changes")
    by, since = meta["superseded_by"], meta["superseded_from"]
    if (by is None) != (since is None):
        raise RecordError("figures", "superseded_by and superseded_from go together")
    if by is not None and not (isinstance(by, str) and RECORD_ID.match(by)):
        raise RecordError("figures", "superseded_by")
    consecutive, matched, failed, full = counts
    return Figures(
        _date(meta["first_session"], "first_session"),
        consecutive,
        matched,
        failed,
        full,
        explain,
        by,
        None if since is None else _date(since, "superseded_from"),
    )
