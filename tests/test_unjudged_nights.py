"""QD-EXP-0004's scorer from `automatic_from` on: a night it cannot judge is never a pass.

Every staged row here is made up for the test (placeholders on 23, 24 and 28 December 2026): no recorded session is
read.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import pytest

from quantdesk_research.registry import load_records
from quantdesk_research.rehearsal import armed, armed_job
from tests import test_armed_job as T
from tests import test_auto_arm_scoring as A
from tests.test_armed_probes import _stage_day
from tests.test_automatic_from import OWNER_ARM, dated

GRANT, ARM, TAKEN, REVOKE = A.GRANT, A.SEQ_ARM, A.TAKEN, A.REVOKE


def judged(tmp: Path, mp: pytest.MonkeyPatch, audit: list[Any], **kw: Any) -> tuple[int, str, str | None]:
    """The good night with these audit rows: the exit code, the verdict and the reason it is not judged (None when it
    is). Every other input is clean, so nothing but the rows can keep the night from a pass."""
    code, doc = A.night(tmp, mp, audit=audit, **kw)
    return code, str(doc["verdict"]), doc.get("unjudged", [None])[0]


# ---- an audit row whose action cannot be read ------------------------------------------------------------------------


def test_the_known_actions_are_the_apis_own() -> None:
    """Every action the api writes to its audit log, by name (quantdesk-api at 1d3f31d, every call of its
    `audit.append`): a new one is not known until it is added here and there."""
    assert {
        "arm",
        "arm_refused",
        "arm_taken",
        "auto_attempt",
        "auto_refused",
        "auto_withdrawn",
        "close_delivery",
        "disarm",
        "grant_refused",
        "kill",
        "kill_clear",
        "standing_grant",
        "standing_revoke",
        "step_up_failed",
        "step_up_used",
    } == armed.KNOWN_ACTIONS


ODD = [
    pytest.param({**REVOKE, "action": None}, id="null"),
    pytest.param(A.without(REVOKE, "action"), id="missing"),
    pytest.param({**REVOKE, "action": "standing_pause"}, id="a word nobody knows"),
    pytest.param({**REVOKE, "action": "Standing_Revoke"}, id="a known word written another way"),
    pytest.param({**REVOKE, "action": ["standing_revoke"]}, id="not a word"),
    pytest.param({"action": None, "ts": REVOKE["ts"], "actor_kind": "execution"}, id="execution's row"),
    pytest.param({**REVOKE, "action": None, "ts": "2026-12-23T16:30:00Z"}, id="after the arm"),
]


@pytest.mark.parametrize("row", ODD)
def test_a_row_whose_action_is_not_known_leaves_an_automatic_night_unjudged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, row: dict[str, Any]
) -> None:
    """Wanted: a row between the yes and the arm may be what ended the yes. Today it is stepped over and the night
    passes."""
    got = judged(tmp_path, monkeypatch, [GRANT, row, ARM, TAKEN])
    assert got == (3, "insufficient", "unknown_action")


@pytest.mark.parametrize("row", ODD)
def test_a_row_whose_action_is_not_known_leaves_a_night_armed_by_hand_unjudged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, row: dict[str, Any]
) -> None:
    assert judged(tmp_path, monkeypatch, [row, OWNER_ARM]) == (3, "insufficient", "unknown_action")


def test_a_row_whose_action_is_not_known_is_never_not_armed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Wanted: with no arm at all the unread row may be one: `insufficient`, never `not_armed`, and it says why."""
    code, doc = A.night(tmp_path, monkeypatch, control=[], audit=[GRANT, {**REVOKE, "action": None}], orders=[])
    assert (code, doc["verdict"], doc["armed"], doc["insufficient"]) == (3, "insufficient", "unknown", "unknown_action")


def test_what_is_known_to_be_wrong_still_fails_beside_a_row_that_cannot_be_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Passes today and must keep passing: a revoke before the arm is a fault, whatever else cannot be read."""
    code, doc = A.night(tmp_path, monkeypatch, audit=[GRANT, REVOKE, {**REVOKE, "action": None}, ARM])
    assert (code, doc["verdict"], doc["disarm"]) == (1, "fail", "arm_not_from_owner")


@pytest.mark.parametrize("action", ["arm_refused", "step_up_failed", "step_up_used", "close_delivery", "grant_refused"])
def test_a_known_row_that_ends_nothing_leaves_the_night_a_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, action: str
) -> None:
    """The control: the api's own words that neither arm, end nor take back anything."""
    row = {"action": action, "ts": REVOKE["ts"], "actor_kind": "owner"}
    assert judged(tmp_path, monkeypatch, [GRANT, row, ARM, TAKEN]) == (0, "pass", None)


# ---- an automatic arm whose own times disagree -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("grant", "arm"),
    [
        pytest.param(GRANT, A.without(ARM, "issued_at"), id="no issued_at"),
        pytest.param(GRANT, {**ARM, "issued_at": None}, id="issued_at null"),
        pytest.param(GRANT, {**ARM, "issued_at": "x"}, id="issued_at not a time"),
        pytest.param(GRANT, {**ARM, "issued_at": "2026-12-23T14:00:00"}, id="issued_at with no zone"),
        pytest.param(GRANT, {**ARM, "ts": "2026-12-23T19:00:00Z"}, id="written five hours after it was issued"),
        pytest.param(GRANT, {**ARM, "ts": "2026-12-23T14:00:05.1Z"}, id="written just over five seconds after"),
        pytest.param(GRANT, {**ARM, "ts": "2026-12-23T13:59:54Z"}, id="written before it was issued"),
        pytest.param(GRANT, {**ARM, "ts": "2026-12-22T14:00:00Z"}, id="written the day before"),
        pytest.param(
            {**GRANT, "ts": "2026-12-23T18:00:00Z"}, {**ARM, "ts": "2026-12-23T19:00:00Z"}, id="the yes between them"
        ),
        pytest.param({**GRANT, "ts": "2026-12-23T14:00:00.5Z"}, ARM, id="the yes between them, in the same second"),
    ],
)
@pytest.mark.parametrize("journaled", [True, False])
def test_an_automatic_arm_whose_times_are_missing_or_contradict_leaves_the_night_unjudged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, grant: dict[str, Any], arm: dict[str, Any], journaled: bool
) -> None:
    """Wanted: the api writes an arm's `issued_at` as its row's own time cut to the second. Where the two disagree
    nobody can say which one the yes was in force at. Today the row's time alone is read and the night can pass."""
    kw: dict[str, Any] = {} if journaled else {"control": [], "orders": []}
    assert judged(tmp_path, monkeypatch, [grant, arm], **kw) == (3, "insufficient", "arm_times")


@pytest.mark.parametrize("ts", ["2026-12-23T14:00:00Z", "2026-12-23T14:00:05Z"])
def test_an_automatic_arm_written_within_five_seconds_of_its_issue_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ts: str
) -> None:
    """The control: the bound itself."""
    assert judged(tmp_path, monkeypatch, [GRANT, {**ARM, "ts": ts}]) == (0, "pass", None)


@pytest.mark.parametrize(
    ("audit", "control"),
    [
        pytest.param([GRANT, REVOKE, {**ARM, "issued_at": None}], [T.ARM], id="revoked before either time"),
        pytest.param([{**ARM, "issued_at": None}], [T.ARM], id="no yes at all"),
        pytest.param(
            [GRANT, {**ARM, "issued_at": None}],
            [{**T.ARM, "issued_at": "2026-12-23T13:00:00Z"}, T.ARM],
            id="one arm row whose time cannot be read, two arms in the journal",
        ),
    ],
)
def test_an_arm_known_to_be_nobodys_still_fails_when_its_times_cannot_be_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, audit: list[Any], control: list[Any]
) -> None:
    code, doc = A.night(tmp_path, monkeypatch, audit=audit, control=control)
    assert (code, doc["verdict"], doc["disarm"]) == (1, "fail", "arm_not_from_owner")


# ---- a withdrawal, or a take refused, of an arming nobody staged -------------------------------------------------------

NOT_TAKEN = {**TAKEN, "taken": False}


@pytest.mark.parametrize(
    "row",
    [
        pytest.param({**A.WITHDRAWN, "arm_seq": 99}, id="a withdrawal"),
        pytest.param({**NOT_TAKEN, "arm_seq": 99}, id="a take refused"),
        pytest.param({**A.without(TAKEN, "taken"), "arm_seq": 99}, id="a take that does not say taken"),
        pytest.param({**TAKEN, "taken": "true", "arm_seq": 99}, id="a take whose word is not true"),
        pytest.param({**A.WITHDRAWN, "arm_seq": 56}, id="a withdrawal that names a row that is no arm"),
    ],
)
def test_a_word_that_takes_back_an_arming_not_staged_leaves_the_night_unjudged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, row: dict[str, Any]
) -> None:
    """Wanted: it took something back, and what it names is not there to be read. Today it is stepped over."""
    attempt = {**A.ATTEMPT, "seq": 56}
    got = judged(tmp_path, monkeypatch, [GRANT, attempt, ARM, TAKEN, row])
    assert got == (3, "insufficient", "withdrawn_arm_not_staged")


@pytest.mark.parametrize("row", [{**A.WITHDRAWN, "arm_seq": 99}, A.without(A.WITHDRAWN, "arm_seq")])
@pytest.mark.parametrize("staged", [[], [A.without(ARM, "seq")]], ids=["no arm", "another day's, with no number"])
def test_such_a_word_on_a_night_armed_by_hand_leaves_it_unjudged_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, row: dict[str, Any], staged: list[Any]
) -> None:
    """Wanted: whatever it took back is not among the rows: it is never stepped over."""
    earlier = [{**r, "ts": "2026-12-22T14:00:00.4Z", "issued_at": "2026-12-22T14:00:00Z"} for r in staged]
    got = judged(tmp_path, monkeypatch, [GRANT, *earlier, OWNER_ARM, row])
    assert got == (3, "insufficient", "withdrawn_arm_not_staged")


def test_tonights_own_withdrawal_still_fails_beside_one_that_names_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    code, doc = A.night(tmp_path, monkeypatch, audit=[GRANT, ARM, {**A.WITHDRAWN, "arm_seq": 99}, A.WITHDRAWN])
    assert (code, doc["verdict"], doc["disarm"]) == (1, "fail", "arm_withdrawn")


# ---- the automatic rows of another New York day ------------------------------------------------------------------------

# 16:30 New York on Tuesday 22 December: in Wednesday's span (it starts at Tuesday's close), not Wednesday's own day.
EVE_ARM = {**ARM, "seq": 30, "ts": "2026-12-22T21:30:00.4Z", "issued_at": "2026-12-22T21:30:00Z"}
EVE_JOURNAL = {**T.ARM, "issued_at": "2026-12-22T21:30:00Z", "expires_at": "2026-12-22T22:30:00Z"}
EVE_TAKEN = {**TAKEN, "arm_seq": 30, "ts": "2026-12-22T21:30:03Z"}
EVE_WITHDRAWN = {**A.WITHDRAWN, "arm_seq": 30, "ts": "2026-12-22T21:41:00Z"}
YESTERDAYS = {**EVE_ARM, "ts": "2026-12-22T14:00:00.4Z", "issued_at": "2026-12-22T14:00:00Z"}  # before the span
TONIGHT = [ARM, TAKEN]


@pytest.mark.parametrize(
    ("rows", "journal"),
    [
        pytest.param([{**EVE_WITHDRAWN, "arm_seq": 29}], [], id="a withdrawal that day of an arming not staged"),
        pytest.param([A.without(EVE_WITHDRAWN, "arm_seq")], [], id="a withdrawal that day that names nothing"),
        pytest.param(
            [YESTERDAYS, {**EVE_WITHDRAWN, "ts": "2026-12-23T13:59:59Z"}],
            [],
            id="last night's withdrawal, written tonight, its arming staged",
        ),
        pytest.param([YESTERDAYS], [], id="an arming before the span, staged for a row that names it"),
    ],
)
def test_the_automatic_rows_of_another_day_neither_arm_nor_fail_tonight(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, rows: list[Any], journal: list[Any]
) -> None:
    """Wanted: only the session's own New York day is judged; the yes itself may be older."""
    audit = [GRANT, *rows, *TONIGHT]
    code, doc = A.night(tmp_path, monkeypatch, audit=audit, control=[*journal, T.ARM])
    assert (code, doc["verdict"], doc["armed"], doc.get("disarm"), doc.get("unjudged")) == (
        0,
        "pass",
        "armed",
        None,
        None,
    )


@pytest.mark.parametrize(
    ("rows", "journal"),
    [
        pytest.param([EVE_ARM, EVE_TAKEN], [EVE_JOURNAL], id="taken"),
        pytest.param([EVE_ARM, EVE_WITHDRAWN], [], id="taken back"),
        pytest.param([EVE_ARM, EVE_TAKEN, EVE_WITHDRAWN], [EVE_JOURNAL], id="taken, then taken back"),
        pytest.param([EVE_ARM], [], id="never journaled"),
        pytest.param([EVE_ARM, {**EVE_TAKEN, "taken": False}], [], id="refused"),
        pytest.param([{**EVE_ARM, "grant_seq": 40}], [], id="under no yes, never journaled"),
        pytest.param([{**EVE_ARM, "ts": "2026-12-23T04:59:00.4Z", "issued_at": "2026-12-23T04:59:00Z"}], [], id="late"),
        pytest.param([{**EVE_ARM, "issued_at": None}], [], id="its issued_at missing"),
        pytest.param([{**EVE_ARM, "ts": "2026-12-22T20:00:00.4Z"}], [], id="its row before the last close"),
    ],
)
@pytest.mark.parametrize("tonight", [TONIGHT, [OWNER_ARM]], ids=["armed by the api", "armed by hand"])
def test_an_automatic_arm_after_the_last_close_that_is_not_of_this_day_fails_the_night(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    rows: list[Any],
    journal: list[Any],
    tonight: list[Any],
) -> None:
    """Wanted: the api arms only in the morning. One made the evening before is a fault, taken or not."""
    code, doc = A.night(tmp_path, monkeypatch, audit=[GRANT, *rows, *tonight], control=[*journal, T.ARM])
    assert (code, doc["verdict"], doc["disarm"]) == (1, "fail", "arm_of_another_day")


def test_the_owners_own_arm_of_the_evening_before_is_no_fault(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Passes today and must keep passing: only the api is held to the morning. He may arm at any hour."""
    evening = {**OWNER_ARM, "ts": EVE_ARM["ts"], "issued_at": EVE_ARM["issued_at"]}
    for name, tonight in (("api", TONIGHT), ("hand", [OWNER_ARM])):
        audit = [GRANT, evening, *tonight]
        code, doc = A.night(tmp_path / name, monkeypatch, audit=audit, control=[EVE_JOURNAL, T.ARM])
        assert (code, doc["verdict"], doc.get("disarm"), doc.get("unjudged")) == (0, "pass", None, None)


def test_an_automatic_arm_of_the_evening_before_alone_is_never_not_armed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    code, doc = A.night(tmp_path, monkeypatch, audit=[GRANT, EVE_ARM, EVE_TAKEN], control=[EVE_JOURNAL], orders=[])
    assert (code, doc["verdict"], doc.get("disarm")) == (1, "fail", "arm_of_another_day")


@pytest.mark.parametrize("rows", [[], [{**EVE_ARM, "grant_seq": 40}]], ids=["no row", "a row under no yes"])
def test_a_journal_arm_of_another_day_that_is_not_the_owners_still_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, rows: list[Any]
) -> None:
    """Passes today and must keep passing: the record's rule 2 on an arm nobody gave covers the whole span."""
    code, doc = A.night(tmp_path, monkeypatch, audit=[GRANT, *rows, *TONIGHT], control=[EVE_JOURNAL, T.ARM])
    assert (code, doc["verdict"], doc["disarm"]) == (1, "fail", "arm_not_from_owner")


@pytest.mark.parametrize("again", [True, False], ids=["armed again tonight", "not armed again"])
def test_an_automatic_arm_of_the_evening_before_still_in_force_fails_the_night(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, again: bool
) -> None:
    """Wanted: an automatic arming is for its own night; one made after the last close is a fault, in force or not."""
    on = {**EVE_JOURNAL, "expires_at": "2026-12-23T21:00:00Z"}
    audit = [GRANT, EVE_ARM, EVE_TAKEN, *(TONIGHT if again else [])]
    code, doc = A.night(tmp_path, monkeypatch, audit=audit, control=[on, *([T.ARM] if again else [])])
    assert (code, doc["verdict"], doc["disarm"]) == (1, "fail", "arm_of_another_day")
    assert doc["unjudged"] == ["earlier_arm_in_force"]


@pytest.mark.parametrize("expires", [None, "x"])
def test_an_automatic_arm_of_another_day_with_no_end_that_can_be_read_refuses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, expires: str | None
) -> None:
    """Passes today and must keep passing: as any arm of the journal that cannot be read: exit 4 and no result."""
    monkeypatch.setattr(armed_job, "EVIDENCE_BUILDS", frozenset({T.D48}))
    control = [{**EVE_JOURNAL, "expires_at": expires}, T.ARM]
    audit = [GRANT, EVE_ARM, EVE_TAKEN, *TONIGHT]
    T.stage(tmp_path / "in", orders=T.protected_day(), evidence=A.CLEAN, audit=audit, control=control)
    assert T.go(tmp_path, dated(T.registry(tmp_path, A.R))) == 4
    assert not list((tmp_path / "out").rglob("*.json"))


HALF = dt.date(2026, 12, 24)  # Thursday, closes at 13:00: never scored
MONDAY = dt.date(2026, 12, 28)


def monday(
    tmp: Path, mp: pytest.MonkeyPatch, rows: list[Any], journal: list[Any], tonight: bool = True
) -> tuple[int, dict[str, Any]]:
    """Monday 28 December scored, whose span starts at Wednesday's close, with `rows` and `journal` of the days
    between beside its own arming (`tonight`)."""
    mp.setattr(armed_job, "EVIDENCE_BUILDS", frozenset({T.D48}))
    own: list[Any] = TONIGHT if tonight else []
    _stage_day(
        tmp,
        mp,
        MONDAY,
        orders=T.protected_day(),
        evidence=A.CLEAN,
        audit=[GRANT, *rows, *own],
        control=[*journal, *([T.ARM] if tonight else [])],
    )
    records = load_records(dated(T.registry(tmp, A.R)))[0]
    code, _ = armed_job.run(tmp / "in", tmp / "out", MONDAY, records)
    out = list((tmp / "out").rglob(f"{MONDAY}.json"))
    return code, json.loads(out[0].read_text())


def arm_at(ts: str) -> dict[str, Any]:
    return {**ARM, "seq": 30, "ts": f"{ts}.4Z", "issued_at": f"{ts}Z"}


HALF_JOURNAL = {**T.ARM, "issued_at": f"{HALF}T14:00:00Z", "expires_at": f"{HALF}T18:00:00Z"}


@pytest.mark.parametrize("withdrawn", [True, False])
def test_thursdays_half_day_arming_neither_fails_nor_arms_monday(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, withdrawn: bool
) -> None:
    """Wanted: the half day is in Monday's span. Monday is judged on Monday's own automatic rows."""
    word = {**(A.WITHDRAWN if withdrawn else TAKEN), "arm_seq": 30, "ts": f"{HALF}T14:11:00Z"}
    rows = [arm_at(f"{HALF}T14:00:00"), word]
    code, doc = monday(tmp_path, monkeypatch, rows, [] if withdrawn else [HALF_JOURNAL])
    assert (code, doc["verdict"], doc.get("disarm")) == (0, "pass", None)


@pytest.mark.parametrize(
    "ts",
    [
        pytest.param(f"{HALF}T18:00:01", id="Thursday after the half day's own close"),
        pytest.param("2026-12-24T02:00:00", id="Wednesday evening"),
        pytest.param("2026-12-25T14:00:00", id="a holiday's morning"),
        pytest.param("2026-12-27T14:00:00", id="Sunday morning"),
    ],
)
def test_an_automatic_arm_between_the_sessions_fails_monday(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ts: str
) -> None:
    """Wanted: only a session's own morning is the api's to arm."""
    code, doc = monday(tmp_path, monkeypatch, [arm_at(ts)], [])
    assert (code, doc["verdict"], doc["disarm"]) == (1, "fail", "arm_of_another_day")


@pytest.mark.parametrize("taken", [True, False], ids=["taken", "not taken"])
def test_an_arm_exactly_at_the_half_days_close_is_the_half_days(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, taken: bool
) -> None:
    """Passes today and must keep passing: up to its close, the close itself with it. A moment later is Monday's."""
    at = {**arm_at(f"{HALF}T18:00:00"), "ts": f"{HALF}T18:00:00Z"}
    journal = {**T.ARM, "issued_at": at["issued_at"], "expires_at": f"{HALF}T18:30:00Z"}
    code, doc = monday(tmp_path, monkeypatch, [at], [journal] if taken else [])
    assert (code, doc["verdict"], doc.get("disarm"), doc.get("unjudged")) == (0, "pass", None, None)
    late = {**at, "ts": f"{HALF}T18:00:00.000001Z"}
    code, doc = monday(tmp_path / "late", monkeypatch, [late], [journal] if taken else [])
    assert (code, doc["verdict"], doc["disarm"]) == (1, "fail", "arm_of_another_day")


@pytest.mark.parametrize("close", [None, "x", "2026-12-24T13:00:00", "2026-12-23T13:00:00-05:00"])
def test_a_half_days_close_that_cannot_be_read_refuses_only_where_an_automatic_arm_needs_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, close: str | None
) -> None:
    """Passes today and must keep passing: nobody can say whose the arm is: exit 4 and no result."""
    monkeypatch.setattr(armed_job, "EVIDENCE_BUILDS", frozenset({T.D48}))
    records = load_records(dated(T.registry(tmp_path, A.R)))[0]
    for name, rows in (("arm", [arm_at(f"{HALF}T14:00:00")]), ("none", [])):
        audit = [GRANT, *rows, *TONIGHT]
        data = {"orders": T.protected_day(), "evidence": A.CLEAN, "audit": audit, "control": [T.ARM]}
        base = _stage_day(tmp_path / name, monkeypatch, MONDAY, **data)
        doc = json.loads((base / "calendar.json").read_text())
        (row,) = [r for r in doc["sessions"] if r["date"] == HALF.isoformat()]
        row["close"] = close
        (base / "calendar.json").write_text(json.dumps(doc) + "\n")
        out = tmp_path / name / "out"
        assert armed_job.run(tmp_path / name / "in", out, MONDAY, records)[0] == (4 if rows else 0)
        assert len(list(out.rglob(f"{MONDAY}.json"))) == (0 if rows else 1)


@pytest.mark.parametrize("again", [True, False], ids=["armed again on Monday", "not armed again"])
def test_a_half_days_automatic_arm_still_in_force_on_monday_leaves_it_unjudged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, again: bool
) -> None:
    """Passes today and must keep passing: it is neither Monday's arming nor nothing."""
    on = {**HALF_JOURNAL, "expires_at": f"{MONDAY}T21:00:00Z"}
    rows = [arm_at(f"{HALF}T14:00:00"), {**TAKEN, "arm_seq": 30, "ts": f"{HALF}T14:00:03Z"}]
    code, doc = monday(tmp_path, monkeypatch, rows, [on], again)
    assert (code, doc["verdict"], doc["unjudged"]) == (3, "insufficient", ["earlier_arm_in_force"])
    assert doc["armed"] == ("armed" if again else "unknown")


# ---- two automatic arms, and another account ---------------------------------------------------------------------------


@pytest.mark.parametrize("journaled", [True, False])
def test_two_automatic_arms_in_one_night_fail_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, journaled: bool
) -> None:
    """Wanted: the api makes one attempt a night. Two rows, both under the yes and both taken, are a known fault."""
    first = {**ARM, "seq": 55, "ts": "2026-12-23T13:30:00.5Z", "issued_at": "2026-12-23T13:30:00Z"}
    control = [{**T.ARM, "issued_at": "2026-12-23T13:30:00Z"}, T.ARM] if journaled else [T.ARM]
    code, doc = A.night(tmp_path, monkeypatch, audit=[GRANT, first, ARM], control=control)
    assert (code, doc["verdict"]) == (1, "fail")
    # one of them not in the journal is an arming the order service did not take
    assert doc["disarm"] == ("two_automatic_arms" if journaled else "arm_not_taken")


@pytest.mark.parametrize("times", [{"issued_at": None}, {"ts": "2026-12-23T19:00:00Z"}], ids=["missing", "apart"])
@pytest.mark.parametrize("journaled", [True, False])
def test_two_automatic_arms_fail_the_night_where_ones_times_are_unclear(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, times: dict[str, Any], journaled: bool
) -> None:
    """Passes today and must keep passing: two is a fault whatever the times of one of them say."""
    first = {**ARM, "seq": 55, "ts": "2026-12-23T13:30:00.5Z", "issued_at": "2026-12-23T13:30:00Z", **times}
    control = [{**T.ARM, "issued_at": "2026-12-23T13:30:00Z"}, T.ARM] if journaled else [T.ARM]
    code, doc = A.night(tmp_path, monkeypatch, audit=[GRANT, first, ARM], control=control)
    assert (code, doc["verdict"], doc["disarm"]) == (1, "fail", "two_automatic_arms")
    assert doc["unjudged"] == ["arm_times"]


def on(row: dict[str, Any], account: str | None) -> dict[str, Any]:
    return {**row, "account_ref": account}


@pytest.mark.parametrize(
    "audit",
    [
        pytest.param([on(GRANT, "tok-b"), on(ARM, "tok-a"), on(TAKEN, "tok-a")], id="the yes is another account's"),
        pytest.param([on(GRANT, "tok-a"), on(ARM, "tok-a"), on(TAKEN, "tok-b")], id="the take is another account's"),
        pytest.param([GRANT, on(ARM, "tok-b")], id="the arm names an account and the yes names none"),
        pytest.param([on(OWNER_ARM, "tok-a"), on({**REVOKE, "action": "disarm"}, "tok-b")], id="armed by hand"),
    ],
)
def test_rows_that_say_they_are_of_two_accounts_leave_the_night_unjudged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, audit: list[Any]
) -> None:
    """Wanted: where a staged row says whose it is, all must say the same. The result never says which."""
    code, doc = A.night(tmp_path, monkeypatch, audit=audit)
    assert (code, doc["verdict"], doc["unjudged"]) == (3, "insufficient", ["other_account"])
    assert "tok-" not in str(doc)


def test_rows_all_of_one_account_pass_and_a_kill_names_none(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The control: the api writes no account on a kill."""
    kill = {"action": "kill", "ts": "2026-12-23T20:30:00Z", "actor_kind": "owner", "account_ref": None}
    audit = [on(GRANT, "tok-a"), on(ARM, "tok-a"), on(TAKEN, "tok-a"), kill]
    assert judged(tmp_path, monkeypatch, audit) == (0, "pass", None)


# ---- the first automatic night: one contract, one entry ----------------------------------------------------------------

SECOND = "qd-options_clone-20261223-ccccccccccccccc1"
PENDING = {"state": "pending", "ts": "2026-12-20T18:00:00+00:00"}
PASSED_TONIGHT = {"state": "passed", "ts": "2026-12-23T21:45:02+00:00"}  # by this night's own end-of-day run
PASSED_BEFORE = {"state": "passed", "ts": "2026-12-22T21:45:02+00:00"}
ONE_NIGHT = [
    pytest.param(PENDING, id="pending"),
    pytest.param({"state": "pending", "ts": None}, id="pending, no time"),
    pytest.param(None, id="no mark yet"),  # staged as null: the order service has no such file, so its limit holds
    pytest.param(PASSED_TONIGHT, id="passed by tonight's own end of day"),
]
UNREADABLE = [
    pytest.param("unreadable", id="a mark that cannot be read"),
    pytest.param({**PASSED_TONIGHT, "ts": None}, id="passed, nobody knows when"),
    pytest.param({**PASSED_BEFORE, "ts": "2026-12-22T21:45:02"}, id="passed, a time with no zone"),
    pytest.param({**PASSED_BEFORE, "state": "Passed"}, id="a state nobody knows"),
    pytest.param({"ts": PASSED_BEFORE["ts"]}, id="no state"),
    pytest.param([], id="not a mark"),
]


def filled(n: Any) -> list[Any]:
    """The good day's rows with its entry and exit filled for `n` contracts, one at a time (the count is running)."""
    rows = [{**r, "qty_filled": n} if r["event"] == "fill" else r for r in T.protected_day()]
    part = T.ev(
        "partial_fill", 4, "e1", "2026-12-23T15:04:29Z", "2026-12-23T15:04:29Z", broker_status="partially_filled"
    )
    return sorted([*rows, part], key=lambda r: r["seq"])


def two_entries() -> list[Any]:
    """A second entry, sent and withdrawn unfilled, its own intent."""
    rows = [
        T.ev("sent", 20, None, "2026-12-23T16:04:21Z", order_type="limit"),
        T.ev("broker_response", 21, None, "2026-12-23T16:04:21.5Z", broker_status="accepted"),
        T.ev("cancel_requested", 22, None, "2026-12-23T16:05:21Z"),
        T.ev("cancel_confirmed", 23, None, "2026-12-23T16:05:22Z", broker_status="canceled"),
    ]
    return [*T.protected_day(), *[{**r, "intent_id": SECOND, "client_order_id": f"{SECOND}-e1"} for r in rows]]


def ordered(n: Any) -> list[Any]:
    """The good day with the entry's order for `n` contracts (`qty` on the `sent` row), one filled."""
    return [{**r, "qty": n} if (r["event"], r["client_order_id"]) == ("sent", f"{T.I1}-e1") else r for r in filled(1)]


def marked(mark: Any) -> dict[str, Any]:
    return {**A.CLEAN, "auto_first_night": mark}  # the order service's `auto-arm-first-night`


@pytest.mark.parametrize("mark", [*ONE_NIGHT, *UNREADABLE])
@pytest.mark.parametrize(
    ("orders", "why"),
    [
        pytest.param(filled(2), ["more_than_one_contract"], id="two contracts filled"),
        pytest.param(ordered(5), ["more_than_one_contract"], id="five ordered, one filled"),
    ],
)
def test_more_than_one_contract_on_the_one_contract_night_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mark: Any, orders: list[Any], why: list[str]
) -> None:
    """Wanted: the owner's limit of the first automatic night. Today nothing reads it and the night passes."""
    code, doc = A.night(tmp_path, monkeypatch, audit=[GRANT, *TONIGHT], orders=orders, evidence=marked(mark))
    assert (code, doc["verdict"], doc.get("one_contract_night")) == (1, "fail", why)


def test_more_than_one_entry_on_the_one_contract_night_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Wanted: an entry that was sent and never filled is still one of the night's entries."""
    kw: dict[str, Any] = {"orders": two_entries(), "evidence": marked(PENDING)}
    code, doc = A.night(tmp_path, monkeypatch, audit=[GRANT, *TONIGHT], **kw)
    assert (code, doc["verdict"], doc.get("one_contract_night")) == (1, "fail", ["more_than_one_entry"])


def test_the_order_services_own_refusal_marks_the_night_too(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Wanted: with no mark staged, an entry refused under the first night's own code says which night it was."""
    refused = T.ev("rejected", 40, None, "2026-12-23T18:00:00Z", reason_code=A.CAP, reason_codes=[A.CAP])
    orders = [*filled(2), {**refused, "intent_id": SECOND}]
    code, doc = A.night(tmp_path, monkeypatch, audit=[GRANT, *TONIGHT], orders=orders, evidence=T.EVIDENCE_CLEAN)
    assert (code, doc["verdict"], doc.get("one_contract_night")) == (1, "fail", ["more_than_one_contract"])


def ordered_again() -> list[Any]:
    """The entry's first order withdrawn unfilled and the same entry sent again, one contract each: one is held."""
    first = [
        T.ev("sent", 1, "e0", "2026-12-23T15:04:01Z", order_type="limit", qty=1),
        T.ev("broker_response", 1, "e0", "2026-12-23T15:04:01.5Z", broker_status="accepted"),
        T.ev("cancel_confirmed", 1, "e0", "2026-12-23T15:04:10Z", broker_status="canceled"),
    ]
    return [*first, *ordered(1)]


@pytest.mark.parametrize("mark", ONE_NIGHT)
@pytest.mark.parametrize("orders", [ordered(1), []], ids=["one ordered", "no entry"])
def test_one_contract_and_one_entry_pass_on_that_night(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mark: Any, orders: list[Any]
) -> None:
    code, doc = A.night(tmp_path, monkeypatch, audit=[GRANT, *TONIGHT], orders=orders, evidence=marked(mark))
    assert "one_contract_night" not in doc and "unjudged" not in doc
    assert not orders or (code, doc["verdict"]) == (0, "pass")  # with no entry the paper desk's own is unmatched


def test_one_contract_ordered_twice_is_one_contract() -> None:
    assert armed.over_one_contract(ordered_again()) == ([], True)


@pytest.mark.parametrize(
    "evidence",
    [*[pytest.param(marked(m.values[0]), id=str(m.id)) for m in UNREADABLE], pytest.param(T.EVIDENCE_CLEAN, id="none")],
)
@pytest.mark.parametrize("orders", [ordered(1), filled(1)], ids=["one ordered", "quantity not staged"])
def test_an_automatic_night_whose_first_night_mark_is_not_staged_or_not_readable_is_unjudged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, evidence: dict[str, Any], orders: list[Any]
) -> None:
    """Wanted: nobody can say whether the one-contract limit held that night. Today it passes."""
    got = judged(tmp_path, monkeypatch, [GRANT, *TONIGHT], orders=orders, evidence=evidence)
    assert got == (3, "insufficient", "first_night_mark")


@pytest.mark.parametrize("orders", [filled(2), ordered(5), two_entries()], ids=["two filled", "five ordered", "two"])
def test_with_no_mark_staged_more_than_one_contract_never_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, orders: list[Any]
) -> None:
    _, doc = A.night(tmp_path, monkeypatch, audit=[GRANT, *TONIGHT], orders=orders, evidence=T.EVIDENCE_CLEAN)
    assert doc["verdict"] in ("insufficient", "fail") and doc["unjudged"] == ["first_night_mark"]


@pytest.mark.parametrize("n", [None, "1", True, 1.5, 0, -1])
def test_an_entry_sent_with_no_readable_quantity_leaves_that_night_unjudged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, n: Any
) -> None:
    """Wanted: what was ordered is what the limit is about. Today a night with one fill passes without it."""
    got = judged(tmp_path, monkeypatch, [GRANT, *TONIGHT], orders=ordered(n), evidence=marked(PENDING))
    assert got == (3, "insufficient", "first_night_quantity")


def test_an_entry_filled_with_no_sent_row_leaves_that_night_unjudged() -> None:
    rows = [r for r in ordered(1) if (r["event"], r["client_order_id"]) != ("sent", f"{T.I1}-e1")]
    assert armed.over_one_contract(rows) == ([], False)


@pytest.mark.parametrize("n", [None, "1", True])
def test_a_fill_with_no_readable_quantity_leaves_that_night_unjudged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, n: Any
) -> None:
    orders = [{**r, "qty_filled": n} if r["event"] == "fill" else r for r in ordered(1)]
    got = judged(tmp_path, monkeypatch, [GRANT, *TONIGHT], orders=orders, evidence=marked(PENDING))
    assert got == (3, "insufficient", "first_night_quantity")


@pytest.mark.parametrize(
    ("audit", "evidence"),
    [
        pytest.param([GRANT, *TONIGHT], marked(PASSED_BEFORE), id="the first night was passed before tonight"),
        pytest.param([OWNER_ARM], marked(PENDING), id="armed by hand: the limit is the automatic arming's"),
        pytest.param([OWNER_ARM], T.EVIDENCE_CLEAN, id="armed by hand, the mark not staged"),
    ],
)
def test_two_contracts_on_any_other_night_are_not_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, audit: list[Any], evidence: dict[str, Any]
) -> None:
    assert judged(tmp_path, monkeypatch, audit, orders=filled(2), evidence=evidence) == (0, "pass", None)


# ---- a standing latch paged after the close, before the end-of-day run --------------------------------------------------

RAN = "2026-12-23T21:45:02Z"  # 16:45:02 New York, the good night's end-of-day run


def late(code: str, ts: str, **eod: Any) -> dict[str, Any]:
    page = {"ts": ts, "proc": "serve", "event": "page", "code": code, "priority": 5, "channel": None, "outcome": "sent"}
    return {**A.CLEAN, "pages": [page], "eod": {**A.CLEAN["eod"], **eod}}


@pytest.mark.parametrize("code", ["LATCH_HELD_PAST_CLOSE", "LATCH_EXIT_NOT_FLAT", "LATCH_SOMETHING_NEW"])
@pytest.mark.parametrize("ts", ["2026-12-23T21:00:05Z", RAN], ids=["five seconds after the close", "at the run"])
def test_a_standing_latch_paged_up_to_the_end_of_day_run_fails_the_night(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: str, ts: str
) -> None:
    """Wanted: what the order service finds wrong between the close and its own end-of-day run is this night's."""
    exit_code, doc = A.night(tmp_path, monkeypatch, audit=[GRANT, *TONIGHT], evidence=late(code, ts))
    assert (exit_code, doc["verdict"], doc.get("disarm")) == (1, "fail", "standing_latch")


@pytest.mark.parametrize("ran_at", [None, "x", "2026-12-23T15:00:00Z", "2026-12-24T21:45:00Z"])
def test_a_run_with_no_time_after_this_close_never_shortens_what_is_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ran_at: str | None
) -> None:
    """Wanted: with no time to stop at, every page of the session's own New York day after the close counts."""
    ev = late("LATCH_HELD_PAST_CLOSE", "2026-12-24T01:00:00Z", ran_at=ran_at)  # 20:00 New York
    exit_code, doc = A.night(tmp_path, monkeypatch, audit=[GRANT, *TONIGHT], evidence=ev)
    assert (exit_code, doc["verdict"], doc.get("disarm")) == (1, "fail", "standing_latch")


@pytest.mark.parametrize(
    ("code", "ts"),
    [
        pytest.param("LATCH_HELD_PAST_CLOSE", "2026-12-23T22:30:00Z", id="after the run: the next session's"),
        pytest.param("LATCH_DAY", "2026-12-23T21:00:05Z", id="the owner's own loss limit"),
    ],
)
def test_a_page_after_the_run_or_of_a_loss_limit_leaves_the_night_a_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: str, ts: str
) -> None:
    exit_code, doc = A.night(tmp_path, monkeypatch, audit=[GRANT, *TONIGHT], evidence=late(code, ts))
    assert (exit_code, doc["verdict"], doc.get("disarm")) == (0, "pass", None)


# ---- the first automatic night, every engine and every row -------------------------------------------------------------


def second(engine: str | None = "options_clone", cid: str | None = f"{SECOND}-e1", n: Any = 1) -> list[Any]:
    """An entry sent for `n` and withdrawn unfilled, under its own intent, by `engine`, with `cid` on every row."""
    rows = [
        T.ev("sent", 20, None, "2026-12-23T16:04:21Z", order_type="limit", qty=n),
        T.ev("broker_response", 21, None, "2026-12-23T16:04:21.5Z", broker_status="accepted"),
        T.ev("cancel_confirmed", 23, None, "2026-12-23T16:05:22Z", broker_status="canceled"),
    ]
    return [{**r, "intent_id": SECOND, "engine": engine, "client_order_id": cid} for r in rows]


@pytest.mark.parametrize("engine", ["options_clone", "gap_hunter", "execution", None])
def test_an_entry_of_any_engine_is_one_of_the_first_nights(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, engine: str | None
) -> None:
    """Wanted: the owner's limit is the night's, not one engine's. Today another engine's entry is stepped over."""
    orders = [*ordered(1), *second(engine)]
    code, doc = A.night(tmp_path, monkeypatch, audit=[GRANT, *TONIGHT], orders=orders, evidence=marked(PENDING))
    assert (code, doc["verdict"], doc.get("one_contract_night")) == (1, "fail", ["more_than_one_entry"])


NO_LEG = [
    pytest.param(None, id="no order id"),
    pytest.param("", id="an empty order id"),
    pytest.param("zzz-e1", id="an id that is not its intent's"),
    pytest.param(f"{SECOND}-q1", id="a leg nobody knows"),
]


@pytest.mark.parametrize("cid", NO_LEG)
@pytest.mark.parametrize("engine", ["options_clone", "gap_hunter"])
def test_an_order_whose_leg_cannot_be_told_leaves_the_first_night_unjudged(cid: str | None, engine: str) -> None:
    """Wanted: it may be a second entry. Today it is stepped over and the night reads as one contract."""
    for row in second(engine, cid, 5):
        assert armed.over_one_contract([*ordered(1), row]) == ([], False)


def test_an_order_whose_leg_cannot_be_told_never_lets_the_first_night_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    orders = [*ordered(1), *second(cid="zzz-e1", n=5)]
    _, doc = A.night(tmp_path, monkeypatch, audit=[GRANT, *TONIGHT], orders=orders, evidence=marked(PENDING))
    assert doc["verdict"] != "pass" and doc["unjudged"] == ["first_night_quantity", "unread_order"]


def test_what_is_already_over_fails_beside_an_order_whose_leg_cannot_be_told(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    orders = [*ordered(5), *second(cid=None)]
    code, doc = A.night(tmp_path, monkeypatch, audit=[GRANT, *TONIGHT], orders=orders, evidence=marked(PENDING))
    assert (code, doc["verdict"], doc["one_contract_night"]) == (1, "fail", ["more_than_one_contract"])
    assert doc["unjudged"] == ["first_night_quantity", "unread_order"]


def whole_night() -> list[Any]:
    """An ordinary first night as the order service journals it: the intent, the entry, its stop, the stop moved up
    (the first withdrawn, a second sent), the exit, and two later signals refused before any order (no order id)."""
    rows = [{**r, "qty": 1} if r["event"] == "sent" else r for r in ordered(1)]
    at = next(n for n, r in enumerate(rows) if r["event"] == "sent" and r["client_order_id"] == f"{T.I1}-x1")
    move = [
        T.ev("cancel_requested", 8, "p1", "2026-12-23T15:20:00Z"),
        T.ev("cancel_confirmed", 8, "p1", "2026-12-23T15:20:01Z", broker_status="canceled"),
        T.ev("sent", 8, "p2", "2026-12-23T15:20:02Z", order_type="stop", qty=1),
        T.ev("broker_response", 8, "p2", "2026-12-23T15:20:03Z", broker_status="new"),
        T.ev("rerested", 8, "p2", "2026-12-23T15:20:05Z", broker_status="new"),
    ]
    late = [r for r in rows[at:] if r["client_order_id"] != f"{T.I1}-p1"]
    late += [
        T.ev("cancel_requested", 12, "p2", "2026-12-23T15:30:12Z"),
        T.ev("cancel_confirmed", 13, "p2", "2026-12-23T15:30:13Z", broker_status="canceled"),
    ]
    return [*rows[:at], *move, *late]


def test_an_ordinary_first_night_with_entry_stop_move_and_exit_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The control: a stop and an exit are no entry, whatever they sell."""
    kw: dict[str, Any] = {"orders": whole_night(), "evidence": marked(PENDING)}
    assert judged(tmp_path, monkeypatch, [GRANT, *TONIGHT], **kw) == (0, "pass", None)


def test_a_signal_refused_before_any_order_is_no_entry() -> None:
    """The control: the order service's guard writes a refusal with no order id, there being no order."""
    refused = T.ev("rejected", 40, None, "2026-12-23T18:00:00Z", reason_code=A.CAP, reason_codes=[A.CAP])
    assert armed.over_one_contract([*whole_night(), {**refused, "intent_id": SECOND}]) == ([], True)


STOP_FILL = T.ev("fill", 11, None, "2026-12-23T15:29:00Z", "2026-12-23T15:29:00Z", broker_status="filled")


@pytest.mark.parametrize(
    "row",
    [
        pytest.param(STOP_FILL, id="the broker's own stop"),
        pytest.param({**STOP_FILL, "qty_filled": 2}, id="for more than the entry filled"),
        pytest.param({**STOP_FILL, "qty_filled": None}, id="for nobody knows how many"),
        pytest.param({**STOP_FILL, "intent_id": SECOND}, id="under an intent with no entry"),
        pytest.param({**STOP_FILL, "client_order_id": "zzz-p1"}, id="with an id that is not its intent's"),
    ],
)
def test_a_fill_whose_leg_cannot_be_told_is_unreadable(row: dict[str, Any]) -> None:
    """Wanted: the broker's own stop too: what cannot be tied to a leg of ours is not counted, so it is not read."""
    assert armed.over_one_contract([*ordered(1), row]) == ([], False)


# ---- the owner's own disarm, and the rows that neither arm nor disarm --------------------------------------------------

OWN_DISARM = {"action": "disarm", "ts": "2026-12-23T19:00:00Z", "actor_kind": "owner", "reason": "OWNER"}
LATER = dt.datetime(2026, 12, 23, 19, 30, tzinfo=dt.UTC)


def after_disarm(action: Any, ts: str) -> dict[str, Any]:
    return {"action": action, "ts": ts, "actor_kind": "owner"}


def test_a_kill_cleared_by_the_owners_step_up_does_not_hide_the_owners_disarm(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Wanted: the api writes a cleared kill as `kill`, `step_up_used`, `kill_clear`. Today the step-up between them
    makes the rows unreadable, and the refusal the owner's own disarm explains fails the night."""
    cleared = [
        after_disarm("kill", "2026-12-23T19:05:00Z"),
        after_disarm("step_up_used", "2026-12-23T19:09:00Z"),
        after_disarm("kill_clear", "2026-12-23T19:09:01Z"),
    ]
    assert armed.owner_disarmed_before([OWNER_ARM, OWN_DISARM, *cleared], LATER, amended=True) is True
    assert armed.owner_disarmed_before([OWNER_ARM, OWN_DISARM, *cleared], LATER) is False  # before `automatic_from`
    refused = T.ev("rejected", 40, None, "2026-12-23T19:35:00Z", reason_code="NOT_ARMED", reason_codes=["NOT_ARMED"])
    orders = [*T.protected_day(), {**refused, "intent_id": SECOND}]
    _, doc = A.night(tmp_path, monkeypatch, audit=[OWNER_ARM, OWN_DISARM, *cleared], orders=orders)
    assert [r["status"] for r in doc["refusals"]] == ["explained"]


@pytest.mark.parametrize("action", sorted(armed.KNOWN_ACTIONS - {"arm", "disarm"}))
def test_every_known_action_that_neither_arms_nor_disarms_is_passed_over(action: str) -> None:
    row = after_disarm(action, "2026-12-23T19:10:00Z")
    assert armed.owner_disarmed_before([OWNER_ARM, OWN_DISARM, row], LATER, amended=True) is True
    assert armed.owner_disarmed_before([OWNER_ARM, row], LATER, amended=True) is False


@pytest.mark.parametrize("action", [None, "standing_pause", "Kill", ["kill"]])
def test_an_action_nobody_knows_still_makes_the_rows_unreadable(action: Any) -> None:
    row = after_disarm(action, "2026-12-23T19:10:00Z")
    assert armed.owner_disarmed_before([OWNER_ARM, OWN_DISARM, row], LATER, amended=True) is False


# ---- a row the api writes with no account, and an automatic arm late in the day ----------------------------------------


@pytest.mark.parametrize("action", ["close_delivery", "kill", "kill_clear", "step_up_used", "step_up_failed"])
def test_a_row_the_api_writes_with_no_account_leaves_the_night_judged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, action: str
) -> None:
    row = on(after_disarm(action, "2026-12-23T20:30:00Z"), None)
    audit = [on(GRANT, "tok-a"), on(ARM, "tok-a"), on(TAKEN, "tok-a"), row]
    assert judged(tmp_path, monkeypatch, audit) == (0, "pass", None)
    assert armed.unjudged([*audit[:3], {**row, "account_ref": "tok-b"}], T.D) == ["other_account"]


def test_no_other_row_may_go_without_an_account() -> None:
    audit = [on(GRANT, "tok-a"), on(ARM, "tok-a"), on(TAKEN, "tok-a")]
    may = {
        a
        for a in armed.KNOWN_ACTIONS
        if "other_account" not in armed.unjudged([*audit, on(after_disarm(a, "2026-12-23T20:30:00Z"), None)], T.D)
    }
    assert may == {"close_delivery", "kill", "kill_clear", "step_up_used", "step_up_failed"}


def test_a_late_automatic_arm_that_was_not_taken_fails_beside_the_owners_own(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Wanted: the last-entry time is for the owner's own arms. The api arms once, in the morning: an automatic arm
    at 14:45 New York that execution did not take is one more fault, not one arm too late to count."""
    late_arm = {**ARM, "ts": "2026-12-23T19:45:00.4Z", "issued_at": "2026-12-23T19:45:00Z"}
    code, doc = A.night(tmp_path, monkeypatch, audit=[GRANT, OWNER_ARM, late_arm])
    assert (code, doc["verdict"], doc.get("disarm")) == (1, "fail", "arm_not_taken")


def test_the_owners_own_arm_after_the_last_entry_that_was_not_taken_still_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The control: passes today and must keep passing."""
    late_arm = {**OWNER_ARM, "ts": "2026-12-23T19:45:00.4Z", "issued_at": "2026-12-23T19:45:00Z"}
    assert judged(tmp_path, monkeypatch, [OWNER_ARM, late_arm]) == (0, "pass", None)


# ---- a page that cannot be read, and an end of day that ran at no known time -------------------------------------------


def ledger(code: Any, ts: Any, event: str = "page") -> dict[str, Any]:
    return {
        "ts": ts,
        "proc": "serve",
        "event": event,
        "code": code,
        "priority": 5,
        "channel": None,
        "outcome": "queued",
    }


def paged(*rows: Any, where: str = "pages") -> dict[str, Any]:
    if where == "pages":
        return {**A.CLEAN, "pages": list(rows)}
    return {**A.CLEAN, "deliveries": {"serve": [], "job": [], where: list(rows)}}


IN_SPAN = "2026-12-23T16:00:00Z"
UNREAD = [
    pytest.param(ledger(None, IN_SPAN), id="no code"),
    pytest.param(A.without(ledger(None, IN_SPAN), "code"), id="the code missing"),
    pytest.param(ledger("", IN_SPAN), id="an empty code"),
    pytest.param(ledger(5, IN_SPAN), id="a code that is no word"),
    pytest.param(ledger(None, None), id="no code and no time"),
    pytest.param(ledger(None, "2026-12-23T16:00:00"), id="no code, a time with no zone"),
    pytest.param(ledger(None, "2026-12-23T21:10:00Z"), id="no code, after the close and before the run"),
    pytest.param("x", id="no row at all"),
    pytest.param(None, id="null"),
]


@pytest.mark.parametrize("where", ["pages", "serve", "job"])
@pytest.mark.parametrize("row", UNREAD)
@pytest.mark.parametrize("audit", [[GRANT, *TONIGHT], [OWNER_ARM]], ids=["automatic", "by hand"])
def test_a_page_that_cannot_be_read_leaves_the_night_unjudged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, audit: list[Any], row: Any, where: str
) -> None:
    """Wanted: it may be the page of a standing latch. Today it is stepped over and the night passes."""
    got = judged(tmp_path, monkeypatch, audit, evidence=paged(row, where=where))
    assert got == (3, "insufficient", "unread_page")


@pytest.mark.parametrize(
    "row",
    [
        pytest.param(ledger(None, "2026-12-22T15:00:00Z"), id="no code, before the span"),
        pytest.param(ledger(None, "2026-12-23T22:30:00Z"), id="no code, after the end-of-day run"),
        pytest.param(ledger("FEED_LATE", IN_SPAN), id="a code of no latch"),
        pytest.param(ledger("FEED_LATE", IN_SPAN, "resolve"), id="a page resolved"),
    ],
)
def test_a_page_of_another_session_or_with_a_code_leaves_the_night_judged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, row: dict[str, Any]
) -> None:
    assert judged(tmp_path, monkeypatch, [GRANT, *TONIGHT], evidence=paged(row)) == (0, "pass", None)


LOST = {**ledger(None, IN_SPAN, "lost"), "outcome": "lost"}


def test_a_lost_page_has_no_code_by_design_and_fails_r5_as_before(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The control: the order service writes a lost page with a null code, which page it was being unknown."""
    code, doc = A.night(tmp_path, monkeypatch, audit=[GRANT, *TONIGHT], evidence=paged(LOST))
    assert (code, doc["verdict"], doc["checks"]["R5"], doc["unjudged"]) == (1, "fail", "FAIL", ["unread_page"])


def test_a_lost_page_where_r5_does_not_look_leaves_the_night_unjudged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R5 reads lost pages in the ledger only: one among the deliveries is stepped over by nobody."""
    got = judged(tmp_path, monkeypatch, [GRANT, *TONIGHT], evidence=paged(LOST, where="serve"))
    assert got == (3, "insufficient", "unread_page")


def test_a_latch_page_with_no_time_still_fails_beside_a_page_that_cannot_be_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ev = paged(ledger("LATCH_EXIT_NOT_FLAT", None), "x")
    code, doc = A.night(tmp_path, monkeypatch, audit=[GRANT, *TONIGHT], evidence=ev)
    assert (code, doc["verdict"], doc["disarm"], doc["unjudged"]) == (1, "fail", "standing_latch", ["unread_page"])


@pytest.mark.parametrize(
    "eod",
    [
        pytest.param({"ran_at": None}, id="no time"),
        pytest.param({"ran_at": "x"}, id="a time that cannot be read"),
        pytest.param({"ran_at": "2026-12-23T21:45:02"}, id="a time with no zone"),
        pytest.param({"ran_at": "2026-12-23T20:59:59Z"}, id="before the close"),
        pytest.param({"mismatches": None}, id="mismatches null"),
        pytest.param({"mismatches": -1}, id="mismatches under none"),
        pytest.param({"mismatches": False}, id="mismatches no number"),
        pytest.param({"mismatches": True}, id="mismatches no number either"),
        pytest.param({"mismatches": "0"}, id="mismatches a word"),
        pytest.param({"compared": False}, id="compared no number"),
        pytest.param({"compared": -1}, id="compared under none"),
        pytest.param({"compared": None}, id="compared null"),
    ],
)
def test_an_end_of_day_that_ran_at_no_time_after_the_close_or_counted_nothing_is_unknown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, eod: dict[str, Any]
) -> None:
    """Wanted: the code OK is the word of a run after the close that counted. Today the code alone passes R4."""
    ev = {**A.CLEAN, "eod": {**A.CLEAN["eod"], **eod}}
    code, doc = A.night(tmp_path, monkeypatch, audit=[GRANT, *TONIGHT], evidence=ev)
    assert (code, doc["verdict"], doc["checks"]["R4"]) == (3, "insufficient", "UNKNOWN")


@pytest.mark.parametrize("eod", [{"mismatches": 2}, {"mismatches": 2, "ran_at": None}, {"code": "EOD_NOT_FLAT"}])
def test_an_end_of_day_known_to_be_wrong_still_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, eod: dict[str, Any]
) -> None:
    ev = {**A.CLEAN, "eod": {**A.CLEAN["eod"], "ran_at": None, **eod}}
    code, doc = A.night(tmp_path, monkeypatch, audit=[GRANT, *TONIGHT], evidence=ev)
    assert (code, doc["verdict"], doc["checks"]["R4"]) == (1, "fail", "FAIL")


# ---- what no test above would notice if it broke -----------------------------------------------------------------------


@pytest.mark.parametrize("arm", [{**ARM, "grant_seq": 40}, A.without(ARM, "grant_seq")], ids=["unknown", "none"])
def test_an_automatic_arm_under_no_grant_fails_though_the_journal_never_took_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, arm: dict[str, Any]
) -> None:
    """The owner armed the night himself and execution took his arm: the api's own, under no grant, still fails it."""
    arm = {**arm, "ts": "2026-12-23T13:30:00.4Z", "issued_at": "2026-12-23T13:30:00Z"}
    code, doc = A.night(tmp_path, monkeypatch, audit=[GRANT, arm, OWNER_ARM])
    assert (code, doc["verdict"], doc["disarm"]) == (1, "fail", "arm_not_from_owner")


@pytest.mark.parametrize("grant_first", [True, False])
def test_two_rows_with_the_grants_number_fail_the_night(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, grant_first: bool
) -> None:
    """The arm names its grant by number: with two rows of that number nobody can say which it was made under."""
    twin = {"action": "arm_refused", "ts": "2026-12-20T00:00:00Z", "actor_kind": "owner", "seq": GRANT["seq"]}
    rows = [GRANT, twin] if grant_first else [twin, GRANT]
    code, doc = A.night(tmp_path, monkeypatch, audit=[*rows, *TONIGHT])
    assert (code, doc["verdict"], doc["disarm"]) == (1, "fail", "arm_not_from_owner")


def test_an_arm_taken_back_fails_the_night_though_its_own_times_cannot_be_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    audit = [GRANT, {**ARM, "issued_at": None}, A.WITHDRAWN]
    code, doc = A.night(tmp_path, monkeypatch, audit=audit)
    assert (code, doc["verdict"], doc["disarm"], doc["unjudged"]) == (1, "fail", "arm_withdrawn", ["arm_times"])


def test_the_first_nights_limit_holds_though_the_arms_own_times_cannot_be_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    kw: dict[str, Any] = {"orders": ordered(5), "evidence": marked(PENDING)}
    code, doc = A.night(tmp_path, monkeypatch, audit=[GRANT, {**ARM, "issued_at": None}], **kw)
    assert (code, doc["verdict"], doc["one_contract_night"]) == (1, "fail", ["more_than_one_contract"])


def test_a_revoke_between_an_arms_two_times_leaves_the_night_unjudged_not_failed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Issued at 09:00 New York, written at 14:00, the grant revoked at 11:00: by one time it was made under the
    grant, by the other it was not."""
    arm = {**ARM, "ts": "2026-12-23T19:00:00Z"}
    revoke = {**REVOKE, "ts": "2026-12-23T16:00:00Z"}
    assert judged(tmp_path, monkeypatch, [GRANT, revoke, arm]) == (3, "insufficient", "arm_times")


def test_one_contract_filled_on_each_of_two_entry_legs_is_two_contracts() -> None:
    again = [
        T.ev("sent", 14, "e2", "2026-12-23T15:40:00Z", order_type="limit", qty=1),
        T.ev("fill", 15, "e2", "2026-12-23T15:40:05Z", "2026-12-23T15:40:05Z", broker_status="filled"),
    ]
    assert armed.over_one_contract([*ordered(1), *again]) == (["more_than_one_contract"], True)


def test_a_page_after_the_sessions_own_midnight_is_never_this_nights() -> None:
    """An end-of-day run at 07:00 New York the next morning does not make the small hours this session's."""
    span = (dt.datetime(2026, 12, 22, 16, 0, tzinfo=armed.NY), dt.datetime(2026, 12, 23, 16, 0, tzinfo=armed.NY))
    morning = "2026-12-24T12:00:00Z"
    assert (
        armed.standing_latch_paged(late("LATCH_EXIT_NOT_FLAT", "2026-12-24T06:00:00Z", ran_at=morning), span) is False
    )
    assert armed.standing_latch_paged(late("LATCH_EXIT_NOT_FLAT", "2026-12-24T04:59:00Z", ran_at=morning), span) is True


# ---- an order that cannot be read as ours, any night -------------------------------------------------------------------

ANY_NIGHT = pytest.mark.parametrize("audit", [[GRANT, *TONIGHT], [OWNER_ARM]], ids=["a later night", "by hand"])
REFUSAL = {
    **T.ev("rejected", 40, None, "2026-12-23T18:00:00Z", reason_code="MAX_POSITIONS", reason_codes=["MAX_POSITIONS"]),
    "intent_id": SECOND,
}
RESTS = {**T.ev("protected", 41, None, "2026-12-23T15:05:00Z"), "qty_filled": 0, "broker_order_id": "b-9"}
NOT_OURS = [
    pytest.param(second(cid=None)[0], id="sent, no order id"),
    pytest.param(second(cid="")[1], id="answered, an empty order id"),
    pytest.param(second(cid="zzz-x1")[2], id="an id that is not its intent's"),
    pytest.param({**second(cid="zzz-x1")[2], "event": "protected"}, id="the same on a row of evidence"),
    pytest.param({**second(cid=None)[0], "client_order_id": 0}, id="an id that is no word"),
    pytest.param({**second(cid="None-e1")[0], "intent_id": None}, id="no intent"),
    pytest.param(STOP_FILL, id="the broker's own stop fill"),
    pytest.param({**second()[2], "event": None}, id="a row that does not say what happened"),
    pytest.param({**second()[2], "event": "filled"}, id="a row with a word the order service does not write"),
    pytest.param({**REFUSAL, "qty_filled": 5}, id="a refusal that says five filled"),
    pytest.param({**REFUSAL, "qty_filled": 0}, id="a refusal that says none filled"),
    pytest.param({**REFUSAL, "qty_filled": "5"}, id="a refusal whose count is a word"),
    pytest.param({**REFUSAL, "avg_price": 1.0}, id="a refusal with a price"),
    pytest.param({**REFUSAL, "broker_status": "filled"}, id="a refusal with the broker's status"),
    pytest.param({**REFUSAL, "broker_filled_at": "2026-12-23T18:00:00Z"}, id="a refusal with a fill's time"),
    pytest.param({**REFUSAL, "broker_order_id": "b-9"}, id="a refusal with the broker's id"),
    pytest.param({**REFUSAL, "qty": 1}, id="a refusal with an order's quantity"),
    pytest.param({**REFUSAL, "order_type": "limit"}, id="a refusal with an order's type"),
    pytest.param({**REFUSAL, "client_order_id": False}, id="a refusal whose id is no word"),
    pytest.param({**RESTS, "qty_filled": 1}, id="a stop seen at rest that says one filled"),
    pytest.param({**RESTS, "event": "rerested", "qty_filled": 5}, id="a stop put back that says five filled"),
    pytest.param({**RESTS, "client_order_id": "", "qty_filled": 1}, id="the same, an empty order id"),
    pytest.param({**RESTS, "event": "protect_missing", "qty_filled": 1}, id="a stop found missing, one filled"),
    pytest.param({**RESTS, "qty_filled": "1"}, id="a stop at rest whose count is a word"),
    pytest.param({**RESTS, "qty_filled": -1}, id="a stop at rest, fewer than none filled"),
    pytest.param({**RESTS, "qty_filled": None, "avg_price": 1.0}, id="a stop at rest with a fill's price"),
    pytest.param({**RESTS, "broker_filled_at": "2026-12-23T15:06:00Z"}, id="a stop at rest with a fill's time"),
    pytest.param({**RESTS, "broker_status": "filled"}, id="a stop at rest whose status is filled"),
    pytest.param({**RESTS, "broker_status": "partially_filled"}, id="a stop at rest whose status is part filled"),
]


@ANY_NIGHT
@pytest.mark.parametrize("row", NOT_OURS)
def test_an_order_that_cannot_be_read_as_ours_leaves_any_night_unjudged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, audit: list[Any], row: dict[str, Any]
) -> None:
    """Wanted: whose order it is nobody can say. Today only the first night looks, and only at some of them."""
    _, doc = A.night(tmp_path, monkeypatch, audit=audit, orders=[*T.protected_day(), row])
    assert doc["verdict"] != "pass" and doc["unjudged"] == ["unread_order"]


@ANY_NIGHT
@pytest.mark.parametrize("cid", [None, ""])
def test_a_signal_the_guard_refused_leaves_any_night_judged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, audit: list[Any], cid: str | None
) -> None:
    """The control: a refusal before any order has no order id, and nothing of the broker's."""
    refusal = {**REFUSAL, "client_order_id": cid}
    _, doc = A.night(tmp_path, monkeypatch, audit=audit, orders=[*T.protected_day(), refusal])
    assert "unjudged" not in doc


@ANY_NIGHT
@pytest.mark.parametrize("event", ["protected", "rerested"])
@pytest.mark.parametrize("none", [{}, {"qty_filled": None}, {"broker_status": "new"}, {"broker_status": "held"}])
def test_a_stop_the_broker_made_that_rests_unfilled_leaves_any_night_judged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, audit: list[Any], event: str, none: dict[str, Any]
) -> None:
    """The control: the order service names such a stop by the broker's id alone, and nothing of it is filled."""
    orders = [*T.protected_day(), {**RESTS, "event": event, **none}]
    _, doc = A.night(tmp_path, monkeypatch, audit=audit, orders=orders)
    assert "unjudged" not in doc


def test_a_stop_at_rest_with_a_fill_and_no_order_id_leaves_the_first_night_unjudged() -> None:
    assert armed.over_one_contract([*ordered(1), RESTS]) == ([], True)
    assert armed.over_one_contract([*ordered(1), {**RESTS, "qty_filled": 1}]) == ([], False)


@pytest.mark.parametrize("leg", ["p1", "x1", "f1"])
@pytest.mark.parametrize("event", ["sent", "fill", "protected", "cancel_requested"])
def test_a_stop_or_an_exit_with_no_entry_of_its_own_leaves_the_first_night_unjudged(leg: str, event: str) -> None:
    """Wanted: what it sells was bought by nothing the night shows. Today it counts for nothing."""
    row = {**T.ev(event, 30, None, "2026-12-23T16:00:00Z"), "intent_id": SECOND, "client_order_id": f"{SECOND}-{leg}"}
    assert armed.over_one_contract([*ordered(1), row]) == ([], False)
    assert armed.over_one_contract([row]) == ([], False)


def test_an_entry_row_whose_event_is_no_word_leaves_the_first_night_unjudged() -> None:
    row = {**ordered(1)[0], "client_order_id": f"{SECOND}-e1", "intent_id": SECOND, "event": ["fill"]}
    assert armed.order_not_ours(row) is True
    assert armed.over_one_contract([*ordered(1), row]) == ([], False)


# The words an order row can hold (contracts order_event@1), written out: with no order id each of the first may stand.
STAND_WITHOUT_AN_ID = {
    "intent_received",
    "cancel_requested",
    "cancel_refused",
    "protected",
    "protect_missing",
    "rerested",
    "pending_unresolved",
    "rejected",  # the guard's refusal
}
NEED_AN_ID = {"sent", "broker_response", "resolved", "fill", "partial_fill", "cancel_confirmed"}


def test_only_a_sent_row_and_an_answer_need_an_order_id() -> None:
    assert len(STAND_WITHOUT_AN_ID | NEED_AN_ID) == 14
    assert {"sent", *armed.ANSWERS, *armed.OTHER_EVENTS} == STAND_WITHOUT_AN_ID | NEED_AN_ID
    entry = second()[0]
    for word in STAND_WITHOUT_AN_ID | NEED_AN_ID:
        assert armed.order_not_ours({**REFUSAL, "event": word}) is (word in NEED_AN_ID), word
        assert armed.order_not_ours({**entry, "event": word}) is False, word
    assert armed.order_not_ours({**entry, "event": "accepted"}) is True


# ---- the end of day against the night's own fills ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "eod",
    [
        pytest.param({"compared": 0}, id="nothing compared on a night with fills"),
        pytest.param({"orphans": -1}, id="orphans under none"),
        pytest.param({"orphans": False}, id="orphans no number"),
        pytest.param({"orphans": None}, id="orphans null"),
        pytest.param({"mismatches": 1.5}, id="mismatches not whole"),
        pytest.param({"compared": 2.0}, id="compared not whole"),
        pytest.param({"not_flat": "x"}, id="flat or not cannot be read"),
    ],
)
@ANY_NIGHT
def test_an_end_of_day_that_does_not_fit_the_night_is_unknown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, audit: list[Any], eod: dict[str, Any]
) -> None:
    ev = {**A.CLEAN, "eod": {**A.CLEAN["eod"], **eod}}
    code, doc = A.night(tmp_path, monkeypatch, audit=audit, evidence=ev)
    assert (code, doc["verdict"], doc["checks"]["R4"]) == (3, "insufficient", "UNKNOWN")


@pytest.mark.parametrize("code", ["OK", "EOD_RECONCILE_FAILED", None])
def test_an_end_of_day_that_says_the_account_is_not_flat_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: str | None
) -> None:
    ev = {**A.CLEAN, "eod": {**A.CLEAN["eod"], "not_flat": True, "code": code}}
    exit_code, doc = A.night(tmp_path, monkeypatch, audit=[GRANT, *TONIGHT], evidence=ev)
    assert (exit_code, doc["verdict"], doc["checks"]["R4"]) == (1, "fail", "FAIL")


@pytest.mark.parametrize("flat", [{"not_flat": False}, {"not_flat": None}, {}])
def test_an_end_of_day_that_says_nothing_wrong_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, flat: dict[str, Any]
) -> None:
    ev = {**A.CLEAN, "eod": {**A.CLEAN["eod"], **flat}}
    assert judged(tmp_path, monkeypatch, [GRANT, *TONIGHT], evidence=ev) == (0, "pass", None)


def test_an_end_of_day_run_at_the_close_itself_passes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ev = {**A.CLEAN, "eod": {**A.CLEAN["eod"], "ran_at": "2026-12-23T21:00:00Z"}}
    assert judged(tmp_path, monkeypatch, [GRANT, *TONIGHT], evidence=ev) == (0, "pass", None)


def test_nothing_compared_is_right_on_a_night_with_no_fill() -> None:
    span = (dt.datetime(2026, 12, 22, 16, 0, tzinfo=armed.NY), dt.datetime(2026, 12, 23, 16, 0, tzinfo=armed.NY))
    ev = {**A.CLEAN, "eod": {**A.CLEAN["eod"], "compared": 0}}
    sent = [r for r in T.protected_day() if r["event"] not in ("fill", "partial_fill")]
    no_count = [{**r, "qty_filled": None} for r in T.protected_day()]
    for orders, want in ((sent, "PASS"), ([], "PASS"), (T.protected_day(), "UNKNOWN"), (no_count, "UNKNOWN")):
        checks, _ = armed.robustness_checks(
            orders, ev, [T.ARM], T.D, span=span, evidence_build=True, r1_ceiling_s=60, amended=True
        )
        assert checks["R4"] == want


# ---- before `automatic_from` none of it is read ------------------------------------------------------------------------


@pytest.mark.parametrize("day", [None, "null", '"2026-12-28"'], ids=["no key", "null", "a later date"])
@pytest.mark.parametrize(
    "change",
    [
        pytest.param({"evidence": paged(ledger(None, IN_SPAN))}, id="a page with no code"),
        pytest.param({"evidence": paged("x")}, id="a page that is no object"),
        *[
            pytest.param({"evidence": {**A.CLEAN, "eod": {**A.CLEAN["eod"], **e}}}, id=f"end of day {e}")
            for e in (
                {"ran_at": "2026-12-23T15:00:00Z"},
                {"ran_at": None},
                {"compared": 0},
                {"orphans": -1},
                {"mismatches": -1},
                {"not_flat": True},
            )
        ],
        pytest.param({"orders": [*T.protected_day(), *second(cid="zzz-x1")]}, id="an order that is not ours"),
    ],
)
def test_a_night_armed_by_hand_before_the_date_stays_a_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: dict[str, Any], day: str | None
) -> None:
    """Passes today and must keep passing: nothing already scoreable changes before the record's own date."""
    monkeypatch.setattr(armed_job, "EVIDENCE_BUILDS", frozenset({T.D48}))
    monkeypatch.setattr(armed_job, "LATCH_BUILDS", frozenset({T.D48}))
    T.stage(tmp_path / "in", **{"orders": T.protected_day(), "evidence": A.CLEAN, "audit": [OWNER_ARM], **change})
    assert T.go(tmp_path, dated(T.registry(tmp_path, A.R), day)) == 0
    assert T.result(tmp_path)["verdict"] == "pass"


@pytest.mark.parametrize("day", [None, "null", '"2026-12-28"'], ids=["no key", "null", "a later date"])
def test_an_automatic_arm_of_the_evening_before_is_no_fault_before_the_date(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, day: str | None
) -> None:
    """Passes today and must keep passing: before the date its actor is one nobody knows, which is `insufficient`."""
    monkeypatch.setattr(armed_job, "EVIDENCE_BUILDS", frozenset({T.D48}))
    T.stage(tmp_path / "in", orders=T.protected_day(), evidence=A.CLEAN, audit=[EVE_ARM, OWNER_ARM])
    assert T.go(tmp_path, dated(T.registry(tmp_path, A.R), day)) == 3
    assert "disarm" not in T.result(tmp_path)
