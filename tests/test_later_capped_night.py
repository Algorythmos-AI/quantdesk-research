"""QD-DEC-0008: an automatic night after the first one that the order service still held to one entry and one contract.

What says so is the order service's own record of that night, staged as `auto_night`. Every staged row here is made up for the
test (placeholders on 23 December 2026): no recorded session is read. The first night's own cap (QD-DEC-0007) is held by
`test_scoring_record.py`.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from quantdesk_research.registry import load_records
from quantdesk_research.rehearsal import armed_job
from tests import test_armed_job as T
from tests import test_auto_arm_scoring as A
from tests.test_automatic_from import OWNER_ARM, accept_0005, accept_0007
from tests.test_scoring_record import AUTOMATIC, FIRST, no_entry, one_contract, write

LATER = "QD-DEC-0008"
IN_TIME = '"2026-12-20T12:00:00-05:00"'
ISSUED = A.AUTO_ARM["issued_at"]
NIGHT: dict[str, Any] = {"ny_date": "2026-12-23", "status": "taken", "issued_at": ISSUED, "capped": True}
OLD_STAGING = object()  # a folder staged before the evening command knew the record: no such key
Got = tuple[int, str, set[str]]
EXPLAINED: Got = (0, "pass", {"explained"})
UNKNOWN: Got = (3, "insufficient", {"unknown"})
FAULT: Got = (1, "fail", {"unexplained"})


@pytest.fixture(autouse=True)
def builds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(armed_job, "EVIDENCE_BUILDS", frozenset({T.D48}))
    monkeypatch.setattr(armed_job, "LATCH_BUILDS", frozenset({T.D48}))


def registry(tmp: Path, at: str = IN_TIME, status: str = "ACCEPTED") -> Path:
    root = accept_0007(accept_0005(T.registry(tmp, A.R), first='"2026-12-23"'))
    return write(root, LATER, status=status, accepted_at=at)


def evidence(record: Any, base: dict[str, Any] = A.CLEAN) -> dict[str, Any]:
    """The good evidence of a night after the first one, with the order service's record of the night."""
    return dict(base) if record is OLD_STAGING else {**base, "auto_night": record}


def refused(tmp: Path, mp: pytest.MonkeyPatch, record: Any, **kw: Any) -> tuple[Got, dict[str, Any]]:
    """One trade, then two signals refused for the cap."""
    root = kw.pop("root", None) or registry(tmp)
    staging = {"edit": one_contract, "audit": AUTOMATIC, "evidence": evidence(record), **kw}
    code, doc = A.capped_night(tmp, mp, A.CAP, root=root, **staging)
    return (code, doc["verdict"], {r["status"] for r in doc["refusals"]}), doc


def quiet(tmp: Path, record: Any, **kw: Any) -> tuple[int, dict[str, Any]]:
    """The good day's one trade of one contract, and no refusal."""
    root = kw.pop("root", None) or registry(tmp)
    orders = one_contract(T.protected_day())
    T.stage(tmp / "in", **{"orders": orders, "audit": AUTOMATIC, "evidence": evidence(record), **kw})
    return T.go(tmp, root), T.result(tmp)


# ---- 1. a record that does not say it was capped is no proof ---------------------------------------------------------------


NOT_SAID = {
    "missing": A.without(NIGHT, "capped"),
    "null": {**NIGHT, "capped": None},
    "the text true": {**NIGHT, "capped": "true"},
    "one": {**NIGHT, "capped": 1},
    "a list": {**NIGHT, "capped": [True]},
}


@pytest.mark.parametrize("name", NOT_SAID)
def test_a_missing_capped_is_never_read_as_true(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    """Wanted: the order service holds the cap when the field is missing; the scorer does not take that for proof."""
    got, doc = refused(tmp_path, monkeypatch, NOT_SAID[name])
    assert got == UNKNOWN and doc["unjudged"] == ["auto_night"]
    assert doc["later_night"] == {"record": LATER, "accepted_at": IN_TIME.strip('"'), "limit": "unknown"}


def test_a_later_night_its_own_record_calls_capped_explains_the_refusals(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    got, doc = refused(tmp_path, monkeypatch, NIGHT)
    assert got == EXPLAINED and "unjudged" not in doc
    assert doc["later_night"] == {"record": LATER, "accepted_at": IN_TIME.strip('"'), "limit": "held"}


# ---- 2. only a night in force ------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "want"),
    [
        ("taken", EXPLAINED),
        ("ended", EXPLAINED),
        *[(x, UNKNOWN) for x in ("judging", "refused", "dropped", "TAKEN", None, True, ["taken"])],
    ],
)
def test_only_a_night_that_was_taken_or_has_ended_counts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, status: Any, want: Got
) -> None:
    """Wanted: `judging` says capped by default, before anything was asked."""
    assert refused(tmp_path, monkeypatch, {**NIGHT, "status": status})[0] == want


# ---- 3. this session's own arming ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("change", "want"),
    [
        pytest.param(
            {"issued_at": "2026-12-23T09:00:00-05:00"}, EXPLAINED, id="the same time, written in another zone"
        ),
        pytest.param({"ny_date": "2026-12-22"}, UNKNOWN, id="the day before"),
        pytest.param({"ny_date": None}, UNKNOWN, id="no day"),
        pytest.param({"issued_at": "2026-12-23T14:00:01Z"}, UNKNOWN, id="another arming of the day"),
        pytest.param({"issued_at": None}, UNKNOWN, id="no arming"),
        pytest.param({"issued_at": "2026-12-23T14:00:00"}, UNKNOWN, id="a time of no zone"),
    ],
)
def test_the_record_must_be_of_this_sessions_day_and_arming(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: dict[str, Any], want: Got
) -> None:
    assert refused(tmp_path, monkeypatch, {**NIGHT, **change})[0] == want


# ---- 4. read too late, or not there: never a pass, never a fail for that alone --------------------------------------------------


UNREAD = {
    "a folder staged the old way": OLD_STAGING,
    "no record": None,
    "a record that cannot be read": "unreadable",
    "a list": [NIGHT],
    "the next night's": {**NIGHT, "ny_date": "2026-12-24", "issued_at": "2026-12-24T14:00:00Z"},
}


@pytest.mark.parametrize("name", UNREAD)
def test_a_night_nobody_can_place_is_insufficient(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    got, doc = refused(tmp_path / "refused", monkeypatch, UNREAD[name])
    assert got == UNKNOWN and doc["unjudged"] == ["auto_night"]
    code, doc = quiet(tmp_path / "quiet", UNREAD[name])
    assert (code, doc["verdict"], doc["unjudged"]) == (3, "insufficient", ["auto_night"])


@pytest.mark.parametrize("record", [OLD_STAGING, NIGHT], ids=["not known", "capped"])
def test_what_is_wrong_for_another_reason_still_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, record: Any
) -> None:
    """Wanted: the order service sends the code for a fault too, so an earlier entry must be there; and every other code of the
    refusal must be explained."""

    def with_a_fault(rows: list[Any]) -> list[Any]:
        many = [A.CAP, "NOT_ARMED"]
        return [{**r, "reason_codes": many} if r["event"] == "rejected" else r for r in one_contract(rows)]

    got = refused(tmp_path / "none", monkeypatch, record, edit=no_entry)[0]
    assert got[:2] == (1, "fail") and "unexplained" in got[2]
    assert refused(tmp_path / "fault", monkeypatch, record, edit=with_a_fault)[0] == FAULT


# ---- 5. the owner's file taken away during a night ------------------------------------------------------------------------------


def test_a_refusal_on_a_night_whose_record_says_not_capped_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Wanted: the field stays false when the owner takes his file away in the night, though the cap then holds. The record
    says so: he changes the file only outside a session."""
    got, doc = refused(tmp_path / "refused", monkeypatch, {**NIGHT, "capped": False})
    assert got == FAULT and doc["later_night"]["limit"] == "not_held" and "unjudged" not in doc
    code, doc = quiet(tmp_path / "quiet", {**NIGHT, "capped": False})
    assert (code, doc["verdict"], doc["later_night"]["limit"]) == (0, "pass", "not_held")


# ---- a capped night is one contract and one entry --------------------------------------------------------------------------------


def two_contracts(rows: list[Any]) -> list[Any]:
    rows = [{**r, "qty": 2} if r["event"] == "sent" else r for r in rows]
    return [{**r, "qty_filled": 2} if r["event"] == "fill" else r for r in rows]


@pytest.mark.parametrize(
    ("record", "want"),
    [
        (NIGHT, (1, "fail", ["more_than_one_contract"])),
        ({**NIGHT, "capped": False}, (0, "pass", None)),
        (OLD_STAGING, (3, "insufficient", None)),
    ],
    ids=["capped", "not capped", "not known"],
)
def test_two_contracts_fail_only_a_night_that_was_held_to_one(
    tmp_path: Path, record: Any, want: tuple[int, str, list[str] | None]
) -> None:
    code, doc = quiet(tmp_path, record, orders=two_contracts(T.protected_day()))
    assert (code, doc["verdict"], doc.get("one_contract_night")) == want


def test_a_capped_night_whose_quantity_cannot_be_read_is_insufficient(tmp_path: Path) -> None:
    code, doc = quiet(tmp_path, NIGHT, orders=T.protected_day())  # its sent row has no quantity
    assert (code, doc["verdict"], doc["unjudged"]) == (3, "insufficient", ["first_night_quantity"])


# ---- without the owner's acceptance in time nothing changes -----------------------------------------------------------------------


NOT_IN_FORCE: dict[str, Callable[[Path], Path]] = {
    "proposed": lambda p: registry(p, "null", "PROPOSED"),
    "proposed, with a time": lambda p: registry(p, status="PROPOSED"),
    "accepted at the open": lambda p: registry(p, '"2026-12-23T09:30:00-05:00"'),
    "accepted, no time": lambda p: registry(p, "null"),
    "accepted, a time of no zone": lambda p: registry(p, '"2026-12-22T18:00:00"'),
}


@pytest.mark.parametrize("name", NOT_IN_FORCE)
def test_without_an_acceptance_in_time_the_staged_record_changes_no_byte(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    """Wanted: old staging and new, a capped night, a free one or one nobody can place: one and the same result."""
    records: list[Any] = [OLD_STAGING, NIGHT, {**NIGHT, "capped": False}, "unreadable", None]
    docs = []
    for n, record in enumerate(records):
        sub = tmp_path / str(n)
        got, doc = refused(sub / "refused", monkeypatch, record, root=NOT_IN_FORCE[name](sub / "refused"))
        assert got == FAULT
        code, still = quiet(sub / "quiet", record, root=NOT_IN_FORCE[name](sub / "quiet"))
        assert (code, still["verdict"]) == (0, "pass")
        assert "later_night" not in doc and "later_night" not in still
        docs.append(json.dumps([doc, still]))
    assert len(set(docs)) == 1


# ---- the nights it does not speak of ------------------------------------------------------------------------------------------------


def test_the_first_night_is_still_qd_dec_0007s_alone(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    got, doc = refused(tmp_path / "both", monkeypatch, None, evidence=evidence(OLD_STAGING, FIRST))
    assert got == EXPLAINED and "later_night" not in doc
    root = write(registry(tmp_path / "later only"), "QD-DEC-0007", status="PROPOSED", accepted_at="null")
    staged = evidence(NIGHT, FIRST)
    assert refused(tmp_path / "later only", monkeypatch, None, root=root, evidence=staged)[0] == FAULT


def test_a_night_armed_by_hand_is_not_read_by_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    got, doc = refused(tmp_path / "refused", monkeypatch, NIGHT, audit=[OWNER_ARM])
    assert got == FAULT and "later_night" not in doc
    two = two_contracts(T.protected_day())
    code, doc = quiet(tmp_path / "quiet", OLD_STAGING, audit=[OWNER_ARM], orders=two)
    assert (code, doc["verdict"]) == (0, "pass")


# ---- the record itself ---------------------------------------------------------------------------------------------------------------


def test_the_real_record_waits_for_the_owner(repo_root: Path) -> None:
    """PROPOSED with no time until he gives his word, ACCEPTED with one after."""
    rec = next(r for r in load_records(repo_root)[0] if r.id == LATER)
    assert rec.status in ("PROPOSED", "ACCEPTED")
    assert (rec.meta["accepted_at"] is None) == (rec.status == "PROPOSED")
