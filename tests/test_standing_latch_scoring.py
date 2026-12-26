"""QD-EXP-0004's scorer read against the order service's standing latches: the six new kinds, and a latch code the
scorer has never heard of. A standing latch is a fault of the order service itself, never the owner's loss limit. And
its page that a held position has no stop while an order's outcome is unknown.

Every staged row here is made up for the test (placeholders on 23 December 2026): no recorded session is read.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from quantdesk_research.rehearsal import armed, armed_job
from tests import test_armed_job as T
from tests.test_automatic_from import dated

R = Path(T.__file__).resolve().parents[1]
CLEAN = T.EVIDENCE_CLEAN
CLEAN_EV: dict[str, Any] = {"latch_unprotected": None, "pages": [], "deliveries": {"serve": [], "job": None}}

# The order service's six new standing latches, as it refuses and pages them ("LATCH_" + the latch's kind).
NEW = [
    "LATCH_ENGINE_SILENT",
    "LATCH_EXIT_NOT_FLAT",
    "LATCH_SELL_REFUSED",
    "LATCH_HELD_PAST_CLOSE",
    "LATCH_BLIND_EXITS",
    "LATCH_DATABASE_LOST",
]
UNHEARD_OF = "LATCH_SOMETHING_NEW"  # a made-up kind: a latch the scorer does not know
STANDING = [*NEW, UNHEARD_OF]
LOSS = ["LATCH_DAY", "LATCH_WEEK", "LATCH_ENGINE", "LATCH_CORRELATED"]

LOSS_REFUSAL = T.ev(
    "rejected",
    20,
    None,
    "2026-12-23T19:59:00Z",
    reason_code="LATCH_DAY",
    reason_codes=["LATCH_DAY"],
    intent_id="qd-options_clone-20261223-1111111111111111",
)
LATCH_DISARM = {"type": "disarm", "ts": "2026-12-23T20:00:00Z", "reason_code": "LATCH"}  # 15:00 New York
DISARM_PAGE = {
    "code": "DISARMED_LATCH",
    "channel": "telegram",
    "accepted": True,
    "ts": "2026-12-23T20:00:01Z",
    "date": "2026-12-23",
}
IN_SPAN = "2026-12-23T20:20:01+00:00"  # 15:20 New York
BEFORE_SPAN = "2026-12-22T20:20:01+00:00"  # 15:20 New York the day before: the previous session's


def sent(code: str, ts: str = IN_SPAN) -> dict[str, Any]:
    """One per-channel delivery latch of the page `code`, as the evening command stages it."""
    return {"code": code, "channel": "telegram", "accepted": True, "ts": ts, "date": ts[:10]}


def paged(code: str, where: str, *, ts: str = IN_SPAN, also: tuple[Any, ...] = ()) -> dict[str, Any]:
    """The staged evidence that holds the page `code`: a line of the page ledger, or a delivery latch in the gateway's
    folder (`serve`) or the jobs' folder (`job`). `also`: the gateway's other delivery latches."""
    serve = [*also, *([sent(code, ts)] if where == "serve" else [])]
    out: dict[str, Any] = {"deliveries": {"serve": serve, "job": [sent(code, ts)] if where == "job" else None}}
    if where == "ledger":
        line = {"ts": ts, "proc": "serve", "event": "page", "code": code, "priority": 5, "channel": None}
        out["pages"] = [{**line, "outcome": "sent"}]
    return out


def night(tmp: Path, mp: pytest.MonkeyPatch, **kw: Any) -> tuple[int, dict[str, Any]]:
    """One staged day scored with R1 to R5 read from the staged evidence: the good day unless `kw` says otherwise."""
    mp.setattr(armed_job, "EVIDENCE_BUILDS", frozenset({T.D48}))
    mp.setattr(armed_job, "LATCH_BUILDS", frozenset({T.D48}))
    T.stage(tmp / "in", **{"orders": T.protected_day(), "evidence": CLEAN, **kw})
    code = T.go(tmp, dated(T.registry(tmp, R)))
    return code, T.result(tmp)


def loss_night(tmp: Path, mp: pytest.MonkeyPatch, **evidence: Any) -> tuple[int, dict[str, Any]]:
    """The good day's trade, then the owner's day-loss limit at 15:00 New York: a refusal that names the loss latch,
    the LATCH disarm and its page. `evidence` adds what else the staged evidence holds."""
    ev = {**CLEAN, "deliveries": {"serve": [DISARM_PAGE], "job": None}, **evidence}
    return night(tmp, mp, control=[T.ARM, LATCH_DISARM], orders=[*T.protected_day(), LOSS_REFUSAL], evidence=ev)


# ---- the rule itself ------------------------------------------------------------------------------------------------


def test_the_new_standing_latches_are_listed_by_name_among_the_fault_latches() -> None:
    """Wanted: the six are in the scorer's own fault set by their names, beside the three already there, and no
    fault latch is also a loss latch."""
    assert set(NEW) <= armed.FAULT_LATCHES
    assert {"LATCH_UNPROTECTED", "LATCH_STOP_SLIPPAGE", "LATCH_UNREADABLE"} <= armed.FAULT_LATCHES
    assert not armed.FAULT_LATCHES & armed.LOSS_LATCHES
    assert set(LOSS) == armed.LOSS_LATCHES


@pytest.mark.parametrize("code", LOSS)
def test_the_owners_loss_latches_stay_a_loss(code: str) -> None:
    """The control: `LATCH_ENGINE` is the engine's own loss latch; a longer name that starts like it is another."""
    assert armed.latch_loss({code}, CLEAN_EV, build_ok=True, amended=True) is True


@pytest.mark.parametrize("code", STANDING)
def test_a_refusal_that_names_a_standing_latch_makes_the_latch_disarm_a_fault(code: str) -> None:
    """Wanted: beside a loss latch or alone, a new standing latch (or one nobody knows) is never the owner's limit."""
    assert armed.latch_loss({code}, CLEAN_EV, build_ok=True, amended=True) is False
    assert armed.latch_loss({"LATCH_DAY", code}, CLEAN_EV, build_ok=True, amended=True) is False
    assert armed.latch_loss({"LATCH_ENGINE", code}, CLEAN_EV, build_ok=True, amended=True) is False


@pytest.mark.parametrize("code", STANDING)
@pytest.mark.parametrize("where", ["ledger", "serve", "job"])
def test_a_page_of_a_standing_latch_makes_the_latch_disarm_a_fault(code: str, where: str) -> None:
    """Wanted: the loss latch was named, and the page ledger or a delivery latch holds a standing latch's page."""
    ev = {**CLEAN_EV, **paged(code, where)}
    assert armed.latch_loss({"LATCH_DAY"}, ev, build_ok=True, amended=True) is False


# ---- a whole night --------------------------------------------------------------------------------------------------


def test_a_night_stopped_by_the_owners_loss_limit_alone_still_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The control for the tests below: the loss latch after the entry window, its page sent, nothing standing."""
    code, doc = loss_night(tmp_path, monkeypatch)
    assert (code, doc["verdict"], doc.get("disarm")) == (0, "pass", None)
    assert [r["status"] for r in doc["refusals"]] == ["explained"]


@pytest.mark.parametrize("code", STANDING)
@pytest.mark.parametrize("where", ["ledger", "serve", "job"])
def test_a_loss_limit_night_on_which_a_standing_latch_also_paged_is_a_fault_night(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: str, where: str
) -> None:
    """Wanted: a loss latch earlier in the day, then a standing latch with no refusal after it. Today the night is
    scored as the loss limit alone and passes."""
    exit_code, doc = loss_night(tmp_path, monkeypatch, **paged(code, where, also=(DISARM_PAGE,)))
    assert (exit_code, doc["verdict"], doc.get("disarm")) == (1, "fail", "fault")


@pytest.mark.parametrize("code", STANDING)
def test_a_latch_disarm_with_a_standing_latch_page_and_no_refusal_is_a_fault_night(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: str
) -> None:
    """Passes today and must keep passing: no loss latch was named, so the LATCH disarm is never assumed a loss."""
    ev = {**CLEAN, **paged(code, "ledger", also=(DISARM_PAGE, sent(code)))}
    exit_code, doc = night(tmp_path, monkeypatch, control=[T.ARM, LATCH_DISARM], evidence=ev)
    assert (exit_code, doc["verdict"], doc.get("disarm")) == (1, "fail", "fault")


@pytest.mark.parametrize("code", STANDING)
@pytest.mark.parametrize("where", ["ledger", "serve", "job"])
def test_a_standing_latch_page_with_no_disarm_row_is_still_a_fault_night(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: str, where: str
) -> None:
    """Wanted: the page says the latch tripped in the session's span; a journal that holds no disarm for it does not
    make the night clean. Today nothing reads the page and the night passes."""
    exit_code, doc = night(tmp_path, monkeypatch, evidence={**CLEAN, **paged(code, where)})
    assert (exit_code, doc["verdict"], doc.get("disarm")) == (1, "fail", "standing_latch")


@pytest.mark.parametrize("code", STANDING)
def test_a_standing_latch_page_with_no_arming_at_all_is_never_not_armed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: str
) -> None:
    """Wanted: as a fault disarm on a day nobody armed is `fail`, never `not_armed`."""
    ev = {**CLEAN, **paged(code, "ledger")}
    exit_code, doc = night(tmp_path, monkeypatch, control=[], audit=[], orders=[], evidence=ev)
    assert (exit_code, doc["verdict"], doc.get("disarm")) == (1, "fail", "standing_latch")


@pytest.mark.parametrize("code", STANDING)
def test_a_delivery_latch_of_the_previous_session_is_not_this_nights_standing_latch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: str
) -> None:
    """The delivery latches are staged by date, so the previous session's afternoon is among them: a page sent before
    the span began (the previous close) is that session's, as its disarm is, and this night stays a pass."""
    exit_code, doc = night(tmp_path, monkeypatch, evidence={**CLEAN, **paged(code, "serve", ts=BEFORE_SPAN)})
    assert (exit_code, doc["verdict"], doc.get("disarm")) == (0, "pass", None)


def test_a_delivery_latch_with_no_readable_time_counts_against_the_night(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Wanted: a standing latch's page whose time cannot be read is never taken for another session's."""
    row = {**sent(NEW[0]), "ts": "x"}
    exit_code, doc = night(tmp_path, monkeypatch, evidence={**CLEAN, "deliveries": {"serve": [row], "job": None}})
    assert (exit_code, doc["verdict"], doc.get("disarm")) == (1, "fail", "standing_latch")


@pytest.mark.parametrize("code", LOSS)
def test_a_loss_latch_page_with_no_disarm_row_is_not_a_standing_latch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: str
) -> None:
    """The control: the owner's loss limits are not standing latches, by their exact names."""
    exit_code, doc = night(tmp_path, monkeypatch, evidence={**CLEAN, **paged(code, "ledger")})
    assert (exit_code, doc["verdict"], doc.get("disarm")) == (0, "pass", None)


@pytest.mark.parametrize("code", STANDING)
def test_an_entry_refused_for_a_standing_latch_fails_the_night(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: str
) -> None:
    """Passes today and must keep passing: none of these codes is in QD-DEC-0005's list, so the refusal is
    `unexplained` and the night is `fail`."""
    refusal = {**LOSS_REFUSAL, "reason_code": code, "reason_codes": [code]}
    exit_code, doc = night(tmp_path, monkeypatch, orders=[*T.protected_day(), refusal])
    assert [(r["codes"], r["status"]) for r in doc["refusals"]] == [([code], "unexplained")]
    assert (exit_code, doc["verdict"]) == (1, "fail")


# ---- the page of a held position with no stop -------------------------------------------------------------------------

# The order service pages it once a trade, under the trade's number of the day (its `_T<n>`, as PROTECT_MISSING_T<n>).
NO_STOP = "NO_STOP_ORDER_UNKNOWN"


@pytest.mark.parametrize("code", [f"{NO_STOP}_T1", f"{NO_STOP}_T12", NO_STOP])
@pytest.mark.parametrize("where", ["ledger", "serve", "job"])
def test_a_page_of_a_held_position_with_no_stop_fails_r1_and_the_night(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: str, where: str
) -> None:
    """Wanted: R1 asks that every fill had its stop resting; this page says a held one had none and an order's outcome
    was unknown. Today nothing reads it and the night passes. It is a page, not a latch: no disarm is claimed."""
    exit_code, doc = night(tmp_path, monkeypatch, evidence={**CLEAN, **paged(code, where)})
    assert doc["checks"]["R1"] == "FAIL"
    assert (exit_code, doc["verdict"], doc.get("disarm")) == (1, "fail", None)


def test_a_no_stop_page_with_no_readable_time_counts_against_the_night(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Wanted: as a standing latch's page whose time cannot be read."""
    row = {**sent(f"{NO_STOP}_T1"), "ts": None}
    exit_code, doc = night(tmp_path, monkeypatch, evidence={**CLEAN, "deliveries": {"serve": [row], "job": None}})
    assert (exit_code, doc["verdict"], doc["checks"]["R1"]) == (1, "fail", "FAIL")


@pytest.mark.parametrize(
    ("code", "ts"),
    [
        pytest.param(f"{NO_STOP}_T1", BEFORE_SPAN, id="the previous session's page"),
        pytest.param("NO_STOP_ORDER_UNKNOWN_SETTLED", IN_SPAN, id="another code that starts like it"),
    ],
)
def test_a_page_that_is_not_this_nights_no_stop_page_leaves_the_night_a_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: str, ts: str
) -> None:
    """The control: the span decides whose page it is, and the code is read whole."""
    exit_code, doc = night(tmp_path, monkeypatch, evidence={**CLEAN, **paged(code, "serve", ts=ts)})
    assert (exit_code, doc["verdict"], doc["checks"]["R1"]) == (0, "pass", "PASS")
