"""Which execution and api rows may count as live evidence (D-032, infra docs/design/paper-account.md sections 4, 14).

Paper sessions are rehearsal evidence: they never count toward P5 or any `QD-` evidence gate (the owner's Q7). The
paper period runs under its own `account_ref` (`paper-main`, Q1) and the live account under `live-main`. An order
event carries `account_ref` and no `env`, so a row is told apart by its ref: a row is live only when its
`account_ref` is listed here, and when it carries an `env`, that `env` is `live`. Anything else (`paper-main`, a ref
not listed, no ref) is not live, so an unknown or renamed ref can never slip into a live gate. A new live ref is a
deliberate edit of this list.
"""

from __future__ import annotations

from collections.abc import Mapping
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
