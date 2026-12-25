"""QD-EXP-0005 against QD-EXP-0004: which record scores a session, and what the new one says that the old one does not.

The cut-over is the first session QD-EXP-0005 names, never a field of QD-EXP-0004. Every staged row is made up for the
test (placeholders on 23, 28 and 29 December 2026): no recorded session is read. The rules of the automatic nights
themselves are held by `test_auto_arm_scoring.py` and `test_unjudged_nights.py`.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from quantdesk_research.registry import load_records
from quantdesk_research.rehearsal import armed_job
from tests import test_armed_job as T
from tests import test_auto_arm_scoring as A
from tests import test_quote_refusal_scoring as Q
from tests import test_stop_race as S
from tests.test_armed_probes import _stage_day
from tests.test_automatic_from import OWNER_ARM, accept_0005, accept_0007

WEDNESDAY, MONDAY, TUESDAY = dt.date(2026, 12, 23), dt.date(2026, 12, 28), dt.date(2026, 12, 29)
OLD, NEW = "QD-EXP-0004", "QD-EXP-0005"
AUTOMATIC = [A.GRANT, A.SEQ_ARM, A.TAKEN]
Edit = Callable[[Path], Path]


@pytest.fixture(autouse=True)
def builds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(armed_job, "EVIDENCE_BUILDS", frozenset({T.D48}))
    monkeypatch.setattr(armed_job, "LATCH_BUILDS", frozenset({T.D48}))


def file_of(root: Path, rid: str) -> Path:
    folder = "decisions" if "DEC" in rid else "experiments"
    return root / "registry" / "records" / folder / f"{rid}.md"


def write(root: Path, rid: str, **fields: str) -> Path:
    p = file_of(root, rid)
    text = p.read_text()
    for key, value in fields.items():
        text, n = re.subn(rf"(?m)^{key}: .*$", f"{key}: {value}", text, count=1)
        assert n == 1, key
    p.write_text(text)
    return root


def closed_in_0004(root: Path) -> Path:
    """QD-EXP-0004 closed the way QD-EXP-0003 was: the way that wrote a `closed` file at Monday's own path."""
    return write(root, OLD, superseded_by=NEW, superseded_from='"2026-12-28"')


def score(
    tmp: Path, mp: pytest.MonkeyPatch, day: dt.date, root: Path, **staging: Any
) -> tuple[int, str, dict[str, Any] | None]:
    """`day` staged as the good night unless `staging` says otherwise, and scored: the exit code, the line for the
    owner, and the result as written (None: no file)."""
    kw: dict[str, Any] = {"orders": T.protected_day(), "evidence": A.CLEAN, "audit": [OWNER_ARM], **staging}
    _stage_day(tmp, mp, day, **kw)
    code, line = armed_job.run(tmp / "in", tmp / "out", day, load_records(root)[0])
    p = tmp / "out" / "armed" / "options_clone" / f"{day}.json"
    return code, line, json.loads(p.read_text()) if p.exists() else None


def written(tmp: Path) -> list[Path]:
    return [p for p in (tmp / "out").rglob("*") if p.is_file()]


# ---- the cut-over -------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("older", [Path, closed_in_0004], ids=["0004 as it is", "0004 closed in its front matter"])
@pytest.mark.parametrize("audit", [AUTOMATIC, [OWNER_ARM]], ids=["armed by the system", "armed by hand"])
def test_monday_is_scored_under_the_new_record_and_never_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, audit: list[Any], older: Edit
) -> None:
    root = accept_0005(older(T.registry(tmp_path, A.R)))
    code, _, doc = score(tmp_path, monkeypatch, MONDAY, root, audit=audit)
    assert doc is not None
    assert (code, doc["verdict"], doc["experiment"], doc["day"]) == (0, "pass", NEW, "2026-12-28")
    assert "experiment_state" not in doc and len(written(tmp_path)) == 1


@pytest.mark.parametrize("older", [Path, closed_in_0004], ids=["0004 as it is", "0004 closed in its front matter"])
@pytest.mark.parametrize("status", ["PROPOSED", "ACCEPTED"])
def test_the_session_before_stays_the_old_records(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, status: str, older: Edit
) -> None:
    """Whatever becomes of the new record: an automatic arm is still no owner's arm there."""
    root = accept_0005(older(T.registry(tmp_path, A.R)), status=status)
    code, _, doc = score(tmp_path / "hand", monkeypatch, WEDNESDAY, root)
    assert doc is not None and (code, doc["verdict"], doc["experiment"]) == (0, "pass", OLD)
    assert "not_judged" not in doc
    code, _, doc = score(tmp_path / "auto", monkeypatch, WEDNESDAY, root, audit=AUTOMATIC)
    assert doc is not None and (code, doc["disarm"], doc["experiment"]) == (1, "arm_not_from_owner", OLD)


def test_tuesday_follows_monday_under_the_new_record(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = accept_0005(closed_in_0004(T.registry(tmp_path, A.R)))
    T.superseded_0003(root, dt.date(2026, 12, 24))
    code, line, doc = score(tmp_path, monkeypatch, TUESDAY, root)
    assert (code, doc) == (4, None) and "2026-12-28" in line  # Monday has no result yet
    assert score(tmp_path, monkeypatch, MONDAY, root)[0] == 0
    code, _ = armed_job.run(tmp_path / "in", tmp_path / "out", TUESDAY, load_records(root)[0])
    assert code == 0 and len(written(tmp_path)) == 2


def test_a_closing_report_of_the_old_record_does_not_stop_the_new_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = accept_0005(T.registry(tmp_path, A.R))
    folder = tmp_path / "out" / "armed" / "options_clone"
    folder.mkdir(parents=True)
    old = folder / "2026-12-23.json"
    for doc, want in (({"experiment": OLD}, 0), ({"experiment": NEW}, 2), ({}, 2)):
        old.write_text(json.dumps({**doc, "experiment_state": "closed", "verdict": "closed"}) + "\n")
        (folder / "2026-12-28.json").unlink(missing_ok=True)
        if not (tmp_path / "in").exists():
            assert score(tmp_path, monkeypatch, MONDAY, root)[0] == want
        else:
            assert armed_job.run(tmp_path / "in", tmp_path / "out", MONDAY, load_records(root)[0])[0] == want


# ---- the new record is due and cannot score: refused, nothing written ------------------------------------------------------


def without_0005(root: Path) -> Path:
    file_of(root, NEW).unlink()
    return root


NOT_READY: dict[str, Edit] = {
    "proposed, no value written": lambda r: r,
    "proposed, every value written": lambda r: accept_0005(r, status="PROPOSED"),
    "closed": lambda r: accept_0005(r, status="CLOSED"),
    "accepted, no hash": lambda r: accept_0005(r, paper_figures_sha256="null"),
    "accepted, its first session missing": lambda r: accept_0005(r, first="null"),
    "accepted, its first session no date": lambda r: accept_0005(r, first='"soon"'),
    "accepted, its first session a time": lambda r: accept_0005(r, first="2026-12-28 09:00:00"),
    "accepted, linked to no record": lambda r: accept_0005(r, supersedes="null"),
    "accepted, linked to another record": lambda r: accept_0005(r, supersedes="QD-EXP-0003"),
    "not in the registry": without_0005,
    "accepted, the old record not": lambda r: write(accept_0005(r), OLD, status="PROPOSED"),
}


@pytest.mark.parametrize("older", [Path, closed_in_0004], ids=["0004 as it is", "0004 closed in its front matter"])
@pytest.mark.parametrize("name", NOT_READY)
def test_a_session_of_a_record_that_is_not_ready_is_refused_and_nothing_is_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str, older: Edit
) -> None:
    """Wanted: never a fall-back to QD-EXP-0004, whose own acceptance, hash and ceiling are all there."""
    root = NOT_READY[name](older(T.registry(tmp_path, A.R)))
    code, line, doc = score(tmp_path, monkeypatch, MONDAY, root)
    assert (code, doc, written(tmp_path)) == (2, None, [])
    assert ("hash" in line or "sha256" in line) if name == "accepted, no hash" else (NEW in line or OLD in line)


@pytest.mark.parametrize("status", ["PROPOSED", "ACCEPTED"])
@pytest.mark.parametrize("day", [WEDNESDAY, MONDAY, TUESDAY], ids=str)
@pytest.mark.parametrize("first", ['"2026-12-29"', "2026-12-29", '"2027-01-04"'])
def test_a_first_session_later_than_the_agreed_one_is_refused_and_never_the_old_records(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, first: str, day: dt.date, status: str
) -> None:
    """Wanted: a changed date never hands Monday back to QD-EXP-0004, whatever the registry check said."""
    code, line, doc = score(tmp_path, monkeypatch, day, accept_0005(T.registry(tmp_path, A.R), first, status))
    assert (code, doc, written(tmp_path)) == (2, None, []) and NEW in line and "2026-12-28" in line


def test_once_the_owner_accepts_the_refused_session_can_be_scored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = T.registry(tmp_path, A.R)
    code, line, doc = score(tmp_path, monkeypatch, MONDAY, root)
    assert (code, doc) == (2, None) and f"{NEW}" in line and "not ACCEPTED" in line
    records = load_records(accept_0005(root))[0]
    assert armed_job.run(tmp_path / "in", tmp_path / "out", MONDAY, records)[0] == 0


# ---- the owner's values are the new record's alone -------------------------------------------------------------------------


def test_no_value_of_the_old_record_stands_in_for_a_missing_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = accept_0005(T.registry(tmp_path, A.R), r1_protect_ceiling_s="null")  # the old record's is 30 in the copy
    code, _, doc = score(tmp_path, monkeypatch, MONDAY, root)
    assert doc is not None and (code, doc["verdict"], doc["checks"]["R1"]) == (3, "insufficient", "UNKNOWN")


def test_the_figures_are_compared_with_the_new_records_hash(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = accept_0005(T.registry(tmp_path, A.R), paper_figures_sha256=f"'{'e' * 64}'")
    code, _, doc = score(tmp_path, monkeypatch, MONDAY, root)
    assert doc is not None and (code, doc["checks"]["R6"], doc["r6_fields"]) == (1, "FAIL", ["sha256"])


@pytest.mark.parametrize("rid", [OLD, NEW])
def test_a_day_from_live_from_on_is_never_scored(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, rid: str) -> None:
    root = write(accept_0005(T.registry(tmp_path, A.R)), rid, live_from='"2026-12-28"')
    assert score(tmp_path, monkeypatch, MONDAY, root)[::2] == (2, None)


# ---- how long an exit was held -----------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "staging",
    [{}, {"audit": AUTOMATIC}, {"audit": [], "control": [], "orders": []}, {"audit": None}, {"lab": False}],
    ids=["by hand", "by the system", "not armed", "the audit rows not staged", "no paper-desk file"],
)
def test_every_result_says_that_held_time_was_not_judged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, staging: dict[str, Any]
) -> None:
    """The evening command does not stage it: it is listed as not judged, never among the checks that passed."""
    _, line, doc = score(tmp_path, monkeypatch, MONDAY, accept_0005(T.registry(tmp_path, A.R)), **staging)
    assert doc is not None and doc["not_judged"] == ["held_exit_time"]
    assert "held" not in json.dumps(doc.get("checks", {})) and "not judged: held_exit_time" in line


# ---- the first night's one entry (QD-DEC-0007) -------------------------------------------------------------------------------


FIRST = {**T.EVIDENCE_CLEAN, "auto_first_night": {"state": "pending", "ts": "2026-12-22T21:45:02+00:00"}}
OTHER = "qd-gap_hunter-20261223-00000000000000ff"


def one_contract(rows: list[Any]) -> list[Any]:
    return [{**r, "qty": 1} if r["event"] == "sent" and str(r["client_order_id"]).endswith("-e1") else r for r in rows]


def capped(tmp: Path, mp: pytest.MonkeyPatch, code: str = A.CAP, **kw: Any) -> tuple[int, str, set[str]]:
    """The first automatic night: one trade, then two signals refused with `code`. The exit code, the verdict and what
    the refusals are read as."""
    root = kw.pop("root", None) or accept_0007(accept_0005(T.registry(tmp, A.R), first='"2026-12-23"'))
    staging = {"edit": one_contract, "audit": AUTOMATIC, "evidence": FIRST, **kw}
    code_, doc = A.capped_night(tmp, mp, code, root=root, **staging)
    assert doc["experiment"] == NEW
    return code_, doc["verdict"], {r["status"] for r in doc["refusals"]}


def test_the_cap_is_explained_after_the_nights_one_entry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert capped(tmp_path, monkeypatch) == (0, "pass", {"explained"})


def test_the_cap_is_not_explained_until_the_owner_accepts_its_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = accept_0005(T.registry(tmp_path, A.R), first='"2026-12-23"')
    assert capped(tmp_path, monkeypatch, root=root) == (1, "fail", {"unexplained"})


@pytest.mark.parametrize(
    ("at", "want"),
    [
        ('"2026-12-23T09:29:59-05:00"', (0, "pass", {"explained"})),
        ("2026-12-23T14:29:59Z", (0, "pass", {"explained"})),
        *[
            (x, (1, "fail", {"unexplained"}))
            for x in (
                '"2026-12-23T09:30:00-05:00"',
                "2026-12-23T09:30:00-05:00",
                '"2026-12-24T08:00:00-05:00"',
                "2026-12-22 18:00:00",
                "null",
                '"soon"',
                '"2026-12-22"',
                '"2026-12-22T18:00:00"',
                "true",
            )
        ],
    ],
)
def test_the_cap_is_explained_only_when_its_record_was_accepted_before_the_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, at: str, want: tuple[Any, ...]
) -> None:
    """Wanted: QD-DEC-0007 has its own time; QD-EXP-0005's, in time here, does not stand in for it."""
    root = accept_0007(accept_0005(T.registry(tmp_path, A.R), first='"2026-12-23"'), at)
    assert capped(tmp_path, monkeypatch, root=root) == want


def test_the_cap_is_not_explained_when_its_record_has_no_such_field(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = accept_0007(accept_0005(T.registry(tmp_path, A.R), first='"2026-12-23"'))
    p = file_of(root, "QD-DEC-0007")
    p.write_text(re.sub(r"(?m)^accepted_at: .*\n", "", p.read_text(), count=1))
    assert capped(tmp_path, monkeypatch, root=root) == (1, "fail", {"unexplained"})


def test_a_late_scoring_record_does_not_make_the_cap_record_late(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = accept_0007(accept_0005(T.registry(tmp_path, A.R), first='"2026-12-23"', accepted_at="null"))
    assert capped(tmp_path, monkeypatch, root=root)[2] == {"explained"}


def entry(change: dict[str, Any]) -> Callable[[list[Any]], list[Any]]:
    """The night's rows with the `sent` row of its one entry changed."""
    return lambda rows: [
        {**r, **change} if r["event"] == "sent" and r["client_order_id"] == f"{T.I1}-e1" else r
        for r in one_contract(rows)
    ]


def no_entry(rows: list[Any]) -> list[Any]:
    return [r for r in rows if r["intent_id"] != T.I1]


def only_refused(rows: list[Any]) -> list[Any]:
    """The one entry was itself refused before any order: the limit was not used."""
    own = T.ev("rejected", 3, None, "2026-12-23T15:04:21Z", reason_code="MAX_POSITIONS", reason_codes=["MAX_POSITIONS"])
    return [own, *no_entry(rows)]


def refused_first(rows: list[Any]) -> list[Any]:
    """The refusals came before the entry was sent."""
    early = {"seq": 1, "ts": "2026-12-23T15:01:00Z"}
    return [{**r, **early} if r["event"] == "rejected" else r for r in one_contract(rows)]


@pytest.mark.parametrize(
    "edit",
    [
        pytest.param(no_entry, id="no entry at all"),
        pytest.param(only_refused, id="the only other intent was refused before any order"),
        pytest.param(refused_first, id="the entry came after the refusals"),
        pytest.param(entry({"client_order_id": "zzz-e1"}), id="an entry that is not ours to read"),
        pytest.param(entry({"client_order_id": f"{T.I1}-p1"}), id="a stop, not an entry"),
        pytest.param(entry({"engine": "execution"}), id="the order service's own order"),
        pytest.param(entry({"engine": None}), id="an entry of no engine"),
        pytest.param(entry({"ts": None}), id="an entry with no time"),
        pytest.param(entry({"ts": "2026-12-23T19:00:00Z"}), id="an entry whose time is after the refusals"),
        pytest.param(entry({"seq": None}), id="an entry with no place in the journal"),
        pytest.param(entry({"seq": True}), id="an entry whose place is no number"),
    ],
)
def test_without_an_earlier_entry_in_the_journal_the_cap_fails_the_night(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, edit: Callable[[list[Any]], list[Any]]
) -> None:
    """Wanted: the order service sends the same code when its folder of trades cannot be listed, which is a fault."""
    code, verdict, statuses = capped(tmp_path, monkeypatch, edit=edit)
    assert (code, verdict) == (1, "fail") and "unexplained" in statuses


def test_an_entry_of_another_engine_uses_the_nights_one_entry_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def others(rows: list[Any]) -> list[Any]:
        sent = T.ev("sent", 3, None, "2026-12-23T15:04:21Z", qty=1)
        return [
            {**sent, "intent_id": OTHER, "engine": "gap_hunter", "client_order_id": f"{OTHER}-e1"},
            *no_entry(rows),
        ]

    assert capped(tmp_path, monkeypatch, edit=others)[2] == {"explained"}


def test_the_refused_intents_own_order_is_no_earlier_entry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def own(rows: list[Any]) -> list[Any]:
        intent = f"qd-options_clone-20261223-{A.LATER[0][2]}"
        sent = T.ev("sent", 3, None, "2026-12-23T15:04:21Z", qty=1)
        return [{**sent, "intent_id": intent, "client_order_id": f"{intent}-e1"}, *no_entry(rows)]

    code, verdict, statuses = capped(tmp_path, monkeypatch, edit=own)
    assert (code, verdict, statuses) == (1, "fail", {"explained", "unexplained"})  # it counts for the other one only


@pytest.mark.parametrize(
    "staging",
    [
        pytest.param({"audit": [OWNER_ARM]}, id="armed by hand"),
        pytest.param({"evidence": A.CLEAN}, id="the first night had passed the evening before"),
    ],
)
def test_the_cap_is_a_fault_on_a_night_it_does_not_belong_to(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, staging: dict[str, Any]
) -> None:
    assert capped(tmp_path, monkeypatch, **staging) == (1, "fail", {"unexplained"})


def test_a_second_code_beside_the_cap_must_be_explained_too(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name, codes, want in (("limit", ["MAX_POSITIONS"], "explained"), ("fault", ["NOT_ARMED"], "unexplained")):

        def both(rows: list[Any], codes: list[str] = codes) -> list[Any]:
            many = [A.CAP, *codes]
            return [{**r, "reason_codes": many} if r["event"] == "rejected" else r for r in one_contract(rows)]

        assert capped(tmp_path / name, monkeypatch, edit=both)[2] == {want}


def test_the_new_records_list_is_not_read_for_the_old_records_days(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = accept_0007(accept_0005(T.registry(tmp_path, A.R)))  # from 28 December
    code, doc = A.capped_night(tmp_path, monkeypatch, A.CAP, root=root)
    assert (code, doc["experiment"], {r["status"] for r in doc["refusals"]}) == (1, OLD, {"unexplained"})


# ---- a night of the new record armed by hand, and rows nobody can read ---------------------------------------------------------


def test_a_night_the_owner_armed_by_hand_is_not_held_to_one_contract(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    two = [{**r, "qty": 2} if r["event"] == "sent" else r for r in T.protected_day()]
    two = [{**r, "qty_filled": 2} if r["event"] == "fill" else r for r in two]
    root = accept_0005(T.registry(tmp_path, A.R))
    code, _, doc = score(tmp_path / "hand", monkeypatch, MONDAY, root, orders=two, evidence=T.EVIDENCE_CLEAN)
    assert doc is not None and (code, doc["verdict"], "one_contract_night" in doc) == (0, "pass", False)
    code, _, doc = score(tmp_path / "auto", monkeypatch, MONDAY, root, orders=two, evidence=FIRST, audit=AUTOMATIC)
    assert doc is not None and (code, doc["one_contract_night"]) == (1, ["more_than_one_contract"])


HAND, SYSTEM = [OWNER_ARM], AUTOMATIC
OWN = {"ts": "2026-12-23T16:00:00.500000Z", "reason": None}


@pytest.mark.parametrize("armed_by", [HAND, SYSTEM], ids=["armed by hand", "armed by the system"])
@pytest.mark.parametrize(
    "row",
    [
        pytest.param({**OWN, "action": "kill", "actor_kind": "unknown"}, id="an actor nobody knows"),
        pytest.param({**OWN, "action": "kill", "actor_kind": None}, id="an actor that is null"),
        pytest.param({**OWN, "action": "kill"}, id="no actor"),
        pytest.param({**OWN, "action": "kill", "actor_kind": "auto"}, id="the automatic actor out of place"),
        pytest.param({**OWN, "action": "something_new", "actor_kind": "owner"}, id="an action nobody knows"),
        pytest.param({**OWN, "action": "something_new", "actor_kind": "execution"}, id="one by the order service"),
        pytest.param({**OWN, "action": None, "actor_kind": "owner"}, id="an action that is null"),
        pytest.param({**OWN, "actor_kind": "owner"}, id="no action"),
    ],
)
def test_a_row_nobody_can_read_never_leaves_monday_clean(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, armed_by: list[Any], row: dict[str, Any]
) -> None:
    root = accept_0005(T.registry(tmp_path, A.R))
    code, _, doc = score(tmp_path, monkeypatch, MONDAY, root, audit=[*armed_by, row])
    assert doc is not None and (code, doc["verdict"]) == (3, "insufficient")


FIELDS = [
    *[(0, k) for k in ("action", "ts", "actor_kind", "env", "seq")],
    *[(1, k) for k in ("action", "ts", "actor_kind", "env", "grant_seq", "issued_at")],
    *[(2, k) for k in ("action", "actor_kind", "taken")],
]


@pytest.mark.parametrize("how", ["missing", "null"])
@pytest.mark.parametrize(("n", "key"), FIELDS, ids=[f"{('grant', 'arm', 'take')[n]} {k}" for n, k in FIELDS])
def test_a_field_the_evening_command_did_not_stage_never_leaves_monday_clean(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, n: int, key: str, how: str
) -> None:
    rows = [dict(r) for r in AUTOMATIC]
    if how == "null":
        rows[n][key] = None
    else:
        del rows[n][key]
    code, _, doc = score(tmp_path, monkeypatch, MONDAY, accept_0005(T.registry(tmp_path, A.R)), audit=rows)
    assert code in (1, 3, 4) and (doc is None) == (code == 4)


@pytest.mark.parametrize("key", ["auto_first_night", "eod", "pages", "deliveries", "pager_check", "journal_chain_ok"])
def test_evidence_that_was_not_staged_never_leaves_an_automatic_monday_clean(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, key: str
) -> None:
    evidence = {k: v for k, v in A.CLEAN.items() if k != key}
    root = accept_0005(T.registry(tmp_path, A.R))
    code, _, _ = score(tmp_path, monkeypatch, MONDAY, root, audit=AUTOMATIC, evidence=evidence)
    assert code in (1, 3)


# ---- a stop that sold as the bot asked to sell: milder only if the owner says so ------------------------------------------------


@pytest.mark.parametrize("answer", ["null", "false", '"true"', "1"])
@pytest.mark.parametrize(
    ("lab", "want"),
    [("premium", (3, ["unknown"])), ("breakeven", (1, ["unexplained"])), ("broker-stop", (1, ["unexplained"]))],
)
def test_unless_the_owner_says_true_the_stops_sale_is_read_as_the_old_record_reads_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, lab: str, want: tuple[Any, ...], answer: str
) -> None:
    """No criterion is made milder by itself: these are the outcomes QD-EXP-0004 gives the same rows."""
    root = accept_0005(T.registry(tmp_path, A.R), first='"2026-12-23"', stop_fill_decides_exit=answer)
    T.stage(tmp_path / "in", orders=S.RACE, evidence=A.CLEAN, audit=[OWNER_ARM], **S.plans("premium", lab))
    code = T.go(tmp_path, root)
    assert (code, [r["status"] for r in T.result(tmp_path)["runs"]]) == want
    assert S.from_the_leg(T.result(tmp_path)) == [] and T.result(tmp_path)["experiment"] == NEW


def test_when_the_owner_says_true_the_order_that_filled_decides(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = accept_0005(T.registry(tmp_path, A.R), first='"2026-12-23"', stop_fill_decides_exit="true")
    T.stage(tmp_path / "in", orders=S.RACE, evidence=A.CLEAN, audit=[OWNER_ARM], **S.plans("premium", "premium"))
    assert T.go(tmp_path, root) == 0
    assert S.from_the_leg(T.result(tmp_path)) == [S.note("premium")]


# ---- the owner's values count only when he fixed them before the session opened -------------------------------------------------


IN_TIME, LATE = '"2026-12-28T09:29:59-05:00"', '"2026-12-28T09:30:00-05:00"'
NO_TIME = ["2026-12-27 18:00:00", "null", '"soon"', '"2026-12-27"', '"2026-12-27T18:00:00"', "true"]


def race_on_monday(tmp: Path, mp: pytest.MonkeyPatch, at: str, day: dt.date = MONDAY) -> tuple[int, dict[str, Any]]:
    """A night only the owner's `true` on rule 14 lets pass, accepted `at`."""
    root = accept_0005(T.registry(tmp, A.R), accepted_at=at, stop_fill_decides_exit="true")
    code, _, doc = score(tmp, mp, day, root, orders=S.RACE, **S.plans("premium", "premium"))
    assert doc is not None
    return code, doc


@pytest.mark.parametrize("at", [IN_TIME, IN_TIME.strip('"')], ids=["quoted", "bare"])
def test_values_fixed_before_the_open_count(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, at: str) -> None:
    code, doc = race_on_monday(tmp_path, monkeypatch, at)
    assert (code, doc["verdict"], doc["owner_values"]["from"]) == (0, "pass", NEW)


@pytest.mark.parametrize("at", [LATE, LATE.strip('"'), '"2027-01-04T08:00:00-05:00"', *NO_TIME])
def test_a_session_already_held_when_he_accepts_is_scored_with_the_old_records_values(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, at: str
) -> None:
    """Wanted: nobody chooses a milder reading after a session was held. A time that cannot be read is late."""
    code, doc = race_on_monday(tmp_path, monkeypatch, at)
    assert (code, doc["verdict"], doc["owner_values"]["from"]) == (3, "insufficient", OLD)


def test_a_later_session_is_scored_with_his_values_again(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    code, doc = race_on_monday(tmp_path, monkeypatch, '"2026-12-28T20:00:00-05:00"', TUESDAY)
    assert (code, doc["verdict"], doc["owner_values"]["from"]) == (0, "pass", NEW)


def test_a_late_yes_on_the_quote_is_read_as_no(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sig = Q.staged_chain_miss([A.STALE], 45.0)
    late = {"day": '"2026-12-23"', "accepted_at": '"2026-12-23T09:30:00-05:00"'}
    code, doc = Q.refused_night(tmp_path, monkeypatch, sig, "signal-refused", **late)
    assert (code, doc["verdict"], doc["owner_values"]["from"]) == (1, "fail", OLD)


@pytest.mark.parametrize(("at", "want"), [(IN_TIME, "PASS"), (LATE, "FAIL")])
def test_a_late_ceiling_is_the_old_records(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, at: str, want: str) -> None:
    """The copy's QD-EXP-0004 holds 1 second here, less than the good night needs, and the new record 30."""
    root = write(accept_0005(T.registry(tmp_path, A.R), accepted_at=at), OLD, r1_protect_ceiling_s="1")
    _, _, doc = score(tmp_path, monkeypatch, MONDAY, root)
    assert doc is not None and doc["checks"]["R1"] == want


NEW_FILE = {"sha256": "e" * 64, "armings": [{"issued_at": "x", "equal": T.EQ}]}


@pytest.mark.parametrize(
    ("at", "want"),
    [(IN_TIME, (0, "pass", "PASS")), *[(x, (1, "fail", "FAIL")) for x in (LATE, *NO_TIME)]],
)
def test_a_figures_file_named_after_the_open_does_not_count(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, at: str, want: tuple[Any, ...]
) -> None:
    """The staged file is not the one QD-EXP-0004 names; the new record names it, in time or not."""
    root = accept_0005(T.registry(tmp_path, A.R), accepted_at=at, paper_figures_sha256=f"'{'e' * 64}'")
    code, _, doc = score(tmp_path, monkeypatch, MONDAY, root, figures=NEW_FILE)
    assert doc is not None and (code, doc["verdict"], doc["checks"]["R6"]) == want


@pytest.mark.parametrize("sha", ["null", "abc"])
def test_a_late_acceptance_with_no_hash_in_the_old_record_scores_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, sha: str
) -> None:
    root = write(accept_0005(T.registry(tmp_path, A.R), accepted_at=LATE), OLD, paper_figures_sha256=sha)
    code, line, doc = score(tmp_path, monkeypatch, MONDAY, root)
    assert (code, doc) == (2, None) and OLD in line and "sha256" in line


def test_the_old_records_sessions_do_not_know_the_time_of_acceptance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = accept_0005(T.registry(tmp_path, A.R), accepted_at=LATE)
    code, _, doc = score(tmp_path, monkeypatch, WEDNESDAY, root)
    assert doc is not None and (code, "owner_values" in doc, "accepted_at" in doc) == (0, False, False)


@pytest.mark.parametrize(
    ("at", "read"),
    [(IN_TIME, IN_TIME.strip('"')), (LATE.strip('"'), LATE.strip('"')), ("null", None), ('"soon"', "soon")],
)
@pytest.mark.parametrize("staging", [{}, {"audit": [], "control": [], "orders": []}], ids=["armed", "not armed"])
def test_the_result_says_when_he_accepted_and_which_values_were_used(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, staging: dict[str, Any], at: str, read: str | None
) -> None:
    root = accept_0005(
        T.registry(tmp_path, A.R),
        accepted_at=at,
        r1_protect_ceiling_s="20",
        stop_fill_decides_exit="true",
        stale_refusal_is_quote_age="true",
    )
    write(accept_0007(root, "2026-12-27T17:00:00-05:00"), OLD, paper_figures_sha256=f"'{'d' * 64}'")
    _, _, doc = score(tmp_path, monkeypatch, MONDAY, root, **staging)
    assert doc is not None
    assert doc["accepted_at"] == {NEW: read, "QD-DEC-0007": "2026-12-27T17:00:00-05:00"}
    his = at == IN_TIME
    assert doc["owner_values"] == {
        "from": NEW if his else OLD,
        "paper_figures_sha256": T.SHA if his else "d" * 64,
        "r1_protect_ceiling_s": 20 if his else 30,
        "stop_fill_decides_exit": his,
        "stale_refusal_is_quote_age": his,
    }


@pytest.mark.parametrize("at", [LATE, *NO_TIME])
def test_the_line_for_the_owner_prints_the_time_that_was_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, at: str
) -> None:
    """Wanted: a time that cannot be read is not called one after the open."""
    root = accept_0005(T.registry(tmp_path, A.R), accepted_at=at)
    _, line, doc = score(tmp_path, monkeypatch, MONDAY, root)
    assert doc is not None
    assert f"{NEW}'s accepted_at reads {doc['accepted_at'][NEW]}, no time before the open" in line
    assert f"{OLD}'s values are used" in line and "after the open" not in line


@pytest.mark.parametrize("ceiling", ["null", ".nan", ".inf", '"soon"', "2026-12-27", "true"])
def test_a_ceiling_that_is_no_number_is_written_as_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ceiling: str
) -> None:
    root = accept_0005(T.registry(tmp_path, A.R), r1_protect_ceiling_s=ceiling)
    _, _, doc = score(tmp_path, monkeypatch, MONDAY, root)
    assert doc is not None and doc["checks"]["R1"] == "UNKNOWN"
    assert doc["owner_values"]["r1_protect_ceiling_s"] is None
