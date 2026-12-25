"""QD-EXP-0004's scorer from `automatic_from` on: a night it cannot judge is never a pass.

Every staged row here is made up for the test (placeholders on 23, 24 and 28 December 2026): no recorded session is
read.
"""

from __future__ import annotations

import datetime as dt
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
        pytest.param([EVE_ARM, EVE_TAKEN], [EVE_JOURNAL], id="taken"),
        pytest.param([EVE_ARM, EVE_WITHDRAWN], [], id="taken back"),
        pytest.param([EVE_ARM, EVE_TAKEN, EVE_WITHDRAWN], [EVE_JOURNAL], id="taken, then taken back"),
        pytest.param([EVE_ARM], [], id="never journaled"),
        pytest.param([EVE_ARM, {**EVE_TAKEN, "taken": False}], [], id="refused"),
        pytest.param([{**EVE_ARM, "grant_seq": 40}], [], id="under no yes, never journaled"),
        pytest.param([{**EVE_WITHDRAWN, "arm_seq": 29}], [], id="a withdrawal that day of an arming not staged"),
        pytest.param([A.without(EVE_WITHDRAWN, "arm_seq")], [], id="a withdrawal that day that names nothing"),
        pytest.param(
            [YESTERDAYS, {**EVE_WITHDRAWN, "ts": "2026-12-23T13:59:59Z"}],
            [],
            id="last night's withdrawal, written tonight, its arming staged",
        ),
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


def test_an_automatic_arm_of_another_day_alone_arms_nothing_tonight(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    code, doc = A.night(tmp_path, monkeypatch, audit=[GRANT, EVE_ARM, EVE_TAKEN], control=[EVE_JOURNAL], orders=[])
    assert (code, doc["verdict"], doc.get("disarm")) == (8, "not_armed", None)


@pytest.mark.parametrize("rows", [[], [{**EVE_ARM, "grant_seq": 40}]], ids=["no row", "a row under no yes"])
def test_a_journal_arm_of_another_day_that_is_not_the_owners_still_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, rows: list[Any]
) -> None:
    """Passes today and must keep passing: the record's rule 2 on an arm nobody gave covers the whole span."""
    code, doc = A.night(tmp_path, monkeypatch, audit=[GRANT, *rows, *TONIGHT], control=[EVE_JOURNAL, T.ARM])
    assert (code, doc["verdict"], doc["disarm"]) == (1, "fail", "arm_not_from_owner")


@pytest.mark.parametrize("again", [True, False], ids=["armed again tonight", "not armed again"])
def test_an_automatic_arm_of_another_day_still_in_force_leaves_the_night_unjudged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, again: bool
) -> None:
    """Wanted: an automatic arming is for its own night; one still in force at the first entry is neither tonight's
    arming nor nothing."""
    on = {**EVE_JOURNAL, "expires_at": "2026-12-23T21:00:00Z"}
    audit = [GRANT, EVE_ARM, EVE_TAKEN, *(TONIGHT if again else [])]
    got = judged(tmp_path, monkeypatch, audit, control=[on, *([T.ARM] if again else [])])
    assert got == (3, "insufficient", "earlier_arm_in_force")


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


@pytest.mark.parametrize("withdrawn", [True, False])
def test_thursdays_half_day_arming_neither_fails_nor_arms_monday(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, withdrawn: bool
) -> None:
    """Wanted: the half day is in Monday's span. Monday is judged on Monday's own automatic rows."""
    monkeypatch.setattr(armed_job, "EVIDENCE_BUILDS", frozenset({T.D48}))
    arm = {**ARM, "seq": 30, "ts": f"{HALF}T14:00:00.4Z", "issued_at": f"{HALF}T14:00:00Z"}
    word = {**(A.WITHDRAWN if withdrawn else TAKEN), "arm_seq": 30, "ts": f"{HALF}T14:11:00Z"}
    journal = {**T.ARM, "issued_at": f"{HALF}T14:00:00Z", "expires_at": f"{HALF}T18:00:00Z"}
    _stage_day(
        tmp_path,
        monkeypatch,
        MONDAY,
        orders=T.protected_day(),
        evidence=A.CLEAN,
        audit=[GRANT, arm, word, *TONIGHT],
        control=[*([] if withdrawn else [journal]), T.ARM],
    )
    records = load_records(dated(T.registry(tmp_path, A.R)))[0]
    code, line = armed_job.run(tmp_path / "in", tmp_path / "out", MONDAY, records)
    assert code == 0, line
