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


# ---- two automatic arms, and another account ---------------------------------------------------------------------------


@pytest.mark.parametrize("journaled", [True, False])
def test_two_automatic_arms_in_one_night_leave_it_unjudged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, journaled: bool
) -> None:
    """Wanted: the api arms a night once. Two rows, both under the yes and both taken, are not a night it can make."""
    first = {**ARM, "seq": 55, "ts": "2026-12-23T13:30:00.5Z", "issued_at": "2026-12-23T13:30:00Z"}
    control = [{**T.ARM, "issued_at": "2026-12-23T13:30:00Z"}, T.ARM] if journaled else [T.ARM]
    code, doc = A.night(tmp_path, monkeypatch, audit=[GRANT, first, ARM], control=control)
    assert doc["unjudged"] == ["two_automatic_arms"]
    # one of them not in the journal is an arming the order service did not take: known, so a fail
    assert (code, doc["verdict"]) == ((3, "insufficient") if journaled else (1, "fail"))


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
