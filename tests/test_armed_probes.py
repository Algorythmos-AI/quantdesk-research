"""The third audit's probes of the QD-EXP-0004 scorer (2026-12-19), kept as tests with the outcome the record now
requires: each was a hole that let a session read better than it was."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import pytest

from quantdesk_research.registry import load_records
from quantdesk_research.rehearsal import armed, armed_job
from quantdesk_research.rehearsal.calendar import read_calendar
from tests import test_armed_job as T
from tests.test_automatic_from import accept_0005
from tests.test_rehearsal import calendar_doc

R = Path(T.__file__).resolve().parents[1]
CLEAN = T.EVIDENCE_CLEAN
OWNER_ARM = {
    "action": "arm",
    "ts": "2026-12-23T14:00:00.734512Z",
    "actor_kind": "owner",
    "reason": None,
    "issued_at": "2026-12-23T14:00:00Z",
    "env": "paper",
}
SPAN = (dt.datetime(2026, 12, 22, 16, 0, tzinfo=armed.NY), dt.datetime(2026, 12, 23, 16, 0, tzinfo=armed.NY))
OUT = Path("out") / "armed" / "options_clone" / "2026-12-23.json"


def evb(mp: pytest.MonkeyPatch) -> None:
    mp.setattr(armed_job, "EVIDENCE_BUILDS", frozenset({T.D48}))


def run(tmp: Path, **kw: Any) -> dict[str, Any]:
    root = T.registry(tmp, R)
    T.stage(tmp / "in", **kw)
    T.go(tmp, root)
    p = tmp / OUT
    doc = json.loads(p.read_text()) if p.exists() else {"verdict": None}
    assert isinstance(doc, dict)
    return doc


def test_the_good_day_passes_on_an_evidence_build(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    evb(monkeypatch)
    assert run(tmp_path, orders=T.protected_day(), evidence=CLEAN)["verdict"] == "pass"


def test_02_a_fault_disarm_the_evening_before_inside_the_arming_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Owner arms 19:30 New York on 22 Dec; execution disarms itself for a fault at 20:30; the owner re-arms at 09:00."""
    evb(monkeypatch)
    eve = {"type": "arm", "env": "paper", "issued_at": "2026-12-23T00:30:00Z", "expires_at": "2026-12-23T21:30:00Z"}
    fault = {"type": "disarm", "ts": "2026-12-23T01:30:00Z", "reason_code": "JOURNAL_FAILURE"}
    audit = [{**OWNER_ARM, "ts": "2026-12-23T00:30:00.1Z", "issued_at": "2026-12-23T00:30:00Z"}, OWNER_ARM]
    page = {
        "code": "DISARMED_JOURNAL_FAILURE",
        "channel": "telegram",
        "accepted": True,
        "ts": "x",
        "date": "2026-12-22",
    }
    ev = {**CLEAN, "deliveries": {"serve": [page], "job": None}}
    doc = run(tmp_path, control=[eve, fault, T.ARM], audit=audit, orders=T.protected_day(), evidence=ev)
    assert (doc["verdict"], doc.get("disarm")) == ("fail", "fault")


def test_03_a_journal_arm_with_no_owner_row_in_a_staged_empty_audit_file_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    evb(monkeypatch)
    doc = run(tmp_path, audit=[], orders=T.protected_day(), evidence=CLEAN)
    assert (doc["verdict"], doc.get("disarm")) == ("fail", "arm_not_from_owner")


@pytest.mark.parametrize("audit", [None, "unreadable"])
def test_03_audit_rows_absent_or_unreadable_are_insufficient_never_not_armed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, audit: Any
) -> None:
    evb(monkeypatch)
    root = T.registry(tmp_path, R)
    base = T.stage(tmp_path / "in", audit=None, control=[], orders=[], evidence=CLEAN)
    if audit == "unreadable":
        (base / "api-audit.jsonl").write_text("{not json\n")
        m = json.loads((base / "manifest.json").read_text())
        m["counts"]["api-audit.jsonl"] = 1
        (base / "manifest.json").write_text(json.dumps(m))
    assert T.go(tmp_path, root) == 3
    doc = json.loads((tmp_path / OUT).read_text())
    assert (doc["verdict"], doc["armed"]) == ("insufficient", "unknown")


def two_entries(tmp: Path, lab_two: bool) -> int:
    i2 = "qd-options_clone-20261223-fedcba9876543210"
    second = [
        {
            **o,
            "intent_id": i2,
            "client_order_id": (o["client_order_id"] or "").replace(T.I1, i2) or None,
            "seq": o["seq"] + 100,
        }
        for o in T.protected_day()
    ]
    p1 = {
        **T.KEY,
        "trade_id": "2026-12-23-O-1",
        "state": "closed",
        "filled": True,
        "exit_reason": "time",
        "exit_at": "2026-12-23T10:30:12-05:00",
        "entry_id": T.I1,
        "exit_ids": [],
        "protect_id": "",
    }
    l1 = {
        **T.KEY,
        "trade_id": "2026-12-23-O-1",
        "state": "closed",
        "filled": True,
        "filled_at": "2026-12-23T10:04:40-05:00",
        "exit_reason": "time",
        "exit_at": "2026-12-23T10:31:00-05:00",
        "broker_stop": "",
    }
    base = T.stage(tmp / "in", orders=T.protected_day() + second, evidence=CLEAN)
    m = json.loads((base / "manifest.json").read_text())
    (base / "clone-plans.jsonl").write_text(T.jl([p1, {**p1, "trade_id": "2026-12-23-O-2", "entry_id": i2}]))
    m["counts"]["clone-plans.jsonl"] = 2
    if lab_two:
        (base / "lab-plans.jsonl").write_text(T.jl([l1, {**l1, "trade_id": "2026-12-23-O-2"}]))
        m["counts"]["lab-plans.jsonl"] = 2
    (base / "manifest.json").write_text(json.dumps(m))
    return T.go(tmp, T.registry(tmp, R))


def test_04_two_quantdesk_entries_at_one_key_against_one_paper_desk_entry_fail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    evb(monkeypatch)
    assert two_entries(tmp_path, lab_two=False) == 1
    assert json.loads((tmp_path / OUT).read_text())["verdict"] == "fail"


def test_04_two_entries_at_one_key_on_both_desks_are_each_compared(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    evb(monkeypatch)
    assert two_entries(tmp_path, lab_two=True) == 0


def test_04_a_second_entry_leg_of_one_plan_is_a_second_entry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    evb(monkeypatch)
    extra = T.ev("sent", 90, "e2", "2026-12-23T15:05:00Z")
    doc = run(tmp_path, orders=[*T.protected_day(), extra], evidence=CLEAN)
    assert doc["verdict"] == "fail"


@pytest.mark.parametrize(("ceiling", "want"), [(None, "UNKNOWN"), (30, "FAIL"), (3600, "PASS")])
def test_05_r1_compares_a_stop_rested_40_minutes_after_the_fill_with_the_owner_s_ceiling(
    ceiling: Any, want: str
) -> None:
    orders = [{**o, "ts": "2026-12-23T15:44:30Z"} if o["event"] == "protected" else o for o in T.protected_day()]
    checks, _ = armed.robustness_checks(
        orders, CLEAN, [T.ARM], T.D, span=SPAN, evidence_build=True, r1_ceiling_s=ceiling
    )
    assert checks["R1"] == want


def test_05_the_record_s_null_ceiling_never_passes_r1(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    evb(monkeypatch)
    root = T.registry(tmp_path, R)
    p = root / "registry" / "records" / "experiments" / "QD-EXP-0004.md"
    p.write_text(p.read_text().replace("r1_protect_ceiling_s: 30", "r1_protect_ceiling_s: null"))
    T.stage(tmp_path / "in", orders=T.protected_day(), evidence=CLEAN)
    assert T.go(tmp_path, root) == 3
    assert json.loads((tmp_path / OUT).read_text())["checks"]["R1"] == "UNKNOWN"


def test_06_the_owner_s_disarm_mid_window_is_partial(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    evb(monkeypatch)
    od = {"action": "disarm", "ts": "2026-12-23T16:00:00.5Z", "actor_kind": "owner", "reason": "OWNER"}
    assert run(tmp_path, audit=[OWNER_ARM, od], orders=T.protected_day(), evidence=CLEAN)["verdict"] == "insufficient"


def test_08_a_latch_disarm_with_no_latch_build_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    evb(monkeypatch)
    d = {"type": "disarm", "ts": "2026-12-23T20:00:00Z", "reason_code": "LATCH"}
    rej = T.ev(
        "rejected",
        20,
        None,
        "2026-12-23T19:00:00Z",
        reason_code="LATCH_DAY",
        reason_codes=["LATCH_DAY"],
        intent_id="qd-options_clone-20261223-1111111111111111",
    )
    assert run(tmp_path, control=[T.ARM, d], orders=[*T.protected_day(), rej], evidence=CLEAN)["verdict"] == "fail"


@pytest.mark.parametrize(
    "drop",
    [
        "evidence",
        "snapshots",
        "audit",
        "lab_plans",
        "figures",
        "serve",
        "pages",
        "pager_check",
        "eod",
        "latch",
        "chain",
    ],
)
def test_09_a_missing_input_never_passes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, drop: str) -> None:
    evb(monkeypatch)
    ev: Any = dict(CLEAN)
    kw: dict[str, Any] = {"orders": T.protected_day()}
    if drop == "evidence":
        ev = None
    elif drop in ("snapshots", "audit"):
        kw[drop] = None
    elif drop == "lab_plans":
        kw["lab_plans"] = False
    elif drop == "figures":
        kw["figures"] = {"missing": True}
    elif drop == "serve":
        ev["deliveries"] = {"serve": None, "job": None}
    elif drop == "latch":
        ev["latch_unprotected"] = "unreadable"
    elif drop == "chain":
        ev["journal_chain_ok"] = False
    else:
        ev[drop] = None
    assert run(tmp_path, evidence=ev, **kw)["verdict"] != "pass", drop


def test_10_an_unknown_refusal_never_passes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    evb(monkeypatch)
    rej = T.ev(
        "rejected",
        20,
        None,
        "2026-12-23T19:00:00Z",
        reason_code="MAX_POSITIONS",
        reason_codes=None,
        intent_id="qd-options_clone-20261223-2222222222222222",
    )
    assert run(tmp_path, orders=[*T.protected_day(), rej], evidence=CLEAN)["verdict"] != "pass"


def test_11_the_cascade_never_folds_an_unexplained_difference() -> None:
    def t(h: int, m: int) -> dt.datetime:
        return dt.datetime(2026, 12, 23, h, m, tzinfo=armed.NY)

    d1 = armed.Diff("r", t(10, 4), "entry", "explained", t(10, 4), one_sided=True, key=("s1", "call"))
    d2 = armed.Diff("r", t(10, 6), "entry", "unexplained", t(10, 6), one_sided=True, key=("s1", "call"))
    d3 = armed.Diff("r", t(10, 8), "exit", "unknown", t(10, 6), one_sided=True, key=("s1", "call"))
    runs = armed.cascade([d1, d2, d3], {"r": [t(10, 4), t(10, 6)]})
    assert "unexplained" in [r.status for r in runs]


@pytest.mark.parametrize(
    ("ts", "want"),
    [
        ("2026-12-24T01:30:00Z", "none"),  # 20:30 New York on the session day: after its close, the next session's
        ("2026-12-23T01:30:00Z", "fault"),  # 20:30 New York the evening before: after the previous close
        ("2026-12-22T20:00:00Z", "none"),  # 15:00 New York on 22 Dec: the previous session's
    ],
)
def test_12_disarms_are_read_over_the_session_s_span(ts: str, want: str) -> None:
    assert armed.disarms([{"type": "disarm", "ts": ts, "reason_code": "CLOCK_SKEW"}], SPAN, latch_loss=False) == want


def test_13_a_half_day_is_not_scored_and_never_holds_the_next_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Armed on paper on Thu 24 Dec (a half day): it is logged not_scored and Mon 28 Dec is scored after 23 Dec."""
    root = accept_0005(T.registry(tmp_path, R))  # 28 Dec is that record's first session
    records = load_records(root)[0]
    got: dict[dt.date, tuple[int, str]] = {}
    for day in (dt.date(2026, 12, 23), dt.date(2026, 12, 24), dt.date(2026, 12, 28)):
        monkeypatch.setattr(T, "D", day)
        arm = {**T.ARM, "issued_at": f"{day}T14:00:00Z", "expires_at": f"{day}T21:30:00Z"}
        base = T.stage(tmp_path / "in", audit=None, control=[arm])
        cal = calendar_doc(day + dt.timedelta(days=7), day - dt.timedelta(days=10))
        (base / "calendar.json").write_text(json.dumps(cal) + "\n")
        got[day] = armed_job.run(tmp_path / "in", tmp_path / "out", day, records)
    assert got[dt.date(2026, 12, 24)] == (6, "2026-12-24: not_scored: half_day (2026-12-24 is not a full session)")
    assert got[dt.date(2026, 12, 23)][0] == 3
    assert got[dt.date(2026, 12, 28)][0] != 4, got[dt.date(2026, 12, 28)]
    assert not (tmp_path / "out" / "armed" / "options_clone" / "2026-12-24.json").exists()


def test_live_from_refuses_a_day_on_or_after_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    evb(monkeypatch)
    root = T.registry(tmp_path, R)
    p = root / "registry" / "records" / "experiments" / "QD-EXP-0004.md"
    p.write_text(p.read_text().replace("live_from: null", 'live_from: "2026-12-23"'))
    T.stage(tmp_path / "in", orders=T.protected_day(), evidence=CLEAN)
    assert T.go(tmp_path, root) == 2
    assert not (tmp_path / OUT).exists()


def test_07_the_owner_s_disarm_then_re_arm_in_the_window_is_partial(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    evb(monkeypatch)
    od = {"action": "disarm", "ts": "2026-12-23T16:00:00.5Z", "actor_kind": "owner", "reason": "OWNER"}
    re_arm = {**OWNER_ARM, "ts": "2026-12-23T16:00:01.2Z", "issued_at": "2026-12-23T16:00:01Z"}
    j2 = {**T.ARM, "issued_at": "2026-12-23T16:00:01Z"}
    doc = run(tmp_path, control=[T.ARM, j2], audit=[OWNER_ARM, od, re_arm], orders=T.protected_day(), evidence=CLEAN)
    assert (doc["verdict"], doc["armed"]) == ("insufficient", "partial")


@pytest.mark.parametrize(
    ("disarm_at", "deliv", "want"),
    [
        ("2026-12-23T17:00:00Z", True, "insufficient"),  # a loss latch after 12:00: the arming is cut, partial
        ("2026-12-23T20:00:00Z", True, "pass"),  # a loss latch at 15:00, after last_entry: still armed over the window
        ("2026-12-23T20:00:00Z", False, "fail"),  # no delivery latches read: the latch is not shown a loss, a fault
    ],
)
def test_14_a_latch_disarm_on_a_latch_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, disarm_at: str, deliv: bool, want: str
) -> None:
    evb(monkeypatch)
    monkeypatch.setattr(armed_job, "LATCH_BUILDS", frozenset({T.D48}))
    d = {"type": "disarm", "ts": disarm_at, "reason_code": "LATCH"}
    rej = T.ev(
        "rejected",
        20,
        None,
        "2026-12-23T16:59:00Z",
        reason_code="LATCH_DAY",
        reason_codes=["LATCH_DAY"],
        intent_id="qd-options_clone-20261223-1111111111111111",
    )
    page = [{"code": "DISARMED_LATCH", "channel": "telegram", "accepted": True, "ts": disarm_at, "date": "2026-12-23"}]
    ev = {**CLEAN, "deliveries": {"serve": page, "job": None} if deliv else None}
    assert run(tmp_path, control=[T.ARM, d], orders=[*T.protected_day(), rej], evidence=ev)["verdict"] == want


def test_an_arm_row_infra_staged_as_unknown_is_never_the_owner_s(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    evb(monkeypatch)
    doc = run(tmp_path, audit=[{**OWNER_ARM, "actor_kind": "unknown"}], orders=T.protected_day(), evidence=CLEAN)
    assert (doc["verdict"], doc.get("disarm")) == ("fail", "arm_not_from_owner")


def test_an_arm_issued_before_the_span_still_in_force_is_insufficient_never_not_armed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Issued at 15:30 New York on 22 Dec (before the previous close), in force to 15:00 on 23 Dec: its owner row is
    the previous session's, outside the staged rows, so it can be matched neither way."""
    evb(monkeypatch)
    old = {**T.ARM, "issued_at": "2026-12-22T20:30:00Z", "expires_at": "2026-12-23T20:00:00Z"}
    doc = run(tmp_path, control=[old], audit=[], orders=T.protected_day(), evidence=CLEAN)
    assert (doc["verdict"], doc["armed"], doc.get("insufficient")) == ("insufficient", "unknown", "arm_before_span")


def test_two_paper_desk_entries_at_a_key_quantdesk_none_are_each_one_sided(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    evb(monkeypatch)
    l1 = {
        **T.KEY,
        "trade_id": "2026-12-23-O-1",
        "state": "closed",
        "filled": True,
        "filled_at": "2026-12-23T10:04:40-05:00",
        "exit_reason": "time",
        "exit_at": "2026-12-23T10:31:00-05:00",
        "broker_stop": "",
    }
    base = T.stage(tmp_path / "in", orders=[], evidence=CLEAN, cplan={**T.KEY, "trade_id": "x", "entry_id": ""})
    (base / "lab-plans.jsonl").write_text(T.jl([l1, {**l1, "trade_id": "2026-12-23-O-2"}]))
    m = json.loads((base / "manifest.json").read_text())
    m["counts"]["lab-plans.jsonl"] = 2
    (base / "manifest.json").write_text(json.dumps(m))
    T.go(tmp_path, T.registry(tmp_path, R))
    doc = json.loads((tmp_path / OUT).read_text())
    assert doc["verdict"] == "fail"
    assert sum(r["attributed"] + 1 for r in doc["runs"]) == 2  # two differences, never one


@pytest.mark.parametrize("close", [None, "2026-12-22T16:00:00", "soon"])
def test_the_span_reads_each_close_from_the_staged_calendar_and_refuses_without_it(tmp_path: Path, close: Any) -> None:
    base = T.stage(tmp_path / "in", orders=T.protected_day(), evidence=CLEAN)
    cal = json.loads((base / "calendar.json").read_text())
    for r in cal["sessions"]:
        if r["date"] == "2026-12-22":
            r["close"] = close
    (base / "calendar.json").write_text(json.dumps(cal) + "\n")
    assert T.go(tmp_path, T.registry(tmp_path, R)) == 4
    assert not (tmp_path / OUT).exists()


def test_the_span_starts_at_the_last_full_session_s_close_never_a_half_day_s() -> None:
    cal_doc = calendar_doc(dt.date(2027, 1, 4), dt.date(2026, 12, 18))
    cal = read_calendar(cal_doc, dt.date(2026, 12, 28))
    got = armed_job.session_span(cal_doc, cal, dt.date(2026, 12, 28))
    assert got == (
        dt.datetime(2026, 12, 23, 16, 0, tzinfo=armed.NY),  # fourth audit: a half day never ends a span
        dt.datetime(2026, 12, 28, 16, 0, tzinfo=armed.NY),
    )


# ---- the fourth audit's probes (2026-12-20) -------------------------------------------------------------------------


def _cal(day: dt.date) -> dict[str, Any]:
    return calendar_doc(day + dt.timedelta(days=7), day - dt.timedelta(days=10))


def test_a_half_day_never_ends_a_span_so_the_next_full_session_s_starts_at_the_last_full_close() -> None:
    d28 = dt.date(2026, 12, 28)
    s28 = armed_job.session_span(_cal(d28), read_calendar(_cal(d28), d28), d28)
    assert s28[0] == dt.datetime(2026, 12, 23, 16, 0, tzinfo=armed.NY)
    for t in ("2026-12-23T21:50:00Z", "2026-12-23T22:00:00Z", "2026-12-24T15:00:00Z", "2026-12-24T19:00:00Z"):
        dis = [{"type": "disarm", "ts": t, "reason_code": "JOURNAL_FAILURE"}]
        assert armed.disarms(dis, s28, latch_loss=False) == "fault", t


def _stage_day(tmp: Path, mp: pytest.MonkeyPatch, day: dt.date, **kw: Any) -> Path:
    mp.setattr(T, "D", day)
    base = T.stage(tmp / "in", **kw)
    for f in base.iterdir():
        f.write_text(f.read_text().replace("2026-12-23", day.isoformat()).replace("20261223", day.strftime("%Y%m%d")))
    (base / "calendar.json").write_text(json.dumps(_cal(day)) + "\n")
    return base


def _control(base: Path, rows: list[Any]) -> None:
    (base / "execution-control.jsonl").write_text(T.jl(rows))
    m = json.loads((base / "manifest.json").read_text())
    m["counts"]["execution-control.jsonl"] = len(rows)
    (base / "manifest.json").write_text(json.dumps(m))


@pytest.mark.parametrize("what", ["fault_after_23_close", "rogue_arm_on_24"])
def test_what_happens_on_the_half_day_s_span_counts_against_28_dec(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, what: str
) -> None:
    evb(monkeypatch)
    root = accept_0005(T.registry(tmp_path, R))  # 28 Dec is that record's first session
    recs = load_records(root)[0]
    fault = {"type": "disarm", "ts": "2026-12-23T22:00:00Z", "reason_code": "JOURNAL_FAILURE"}  # 17:00 New York
    rogue = {"type": "arm", "env": "paper", "issued_at": "2026-12-24T15:00:00Z", "expires_at": "2026-12-24T18:00:00Z"}
    extra = fault if what == "fault_after_23_close" else rogue
    b23 = _stage_day(tmp_path, monkeypatch, dt.date(2026, 12, 23), orders=T.protected_day(), evidence=CLEAN)
    _control(b23, [T.ARM, extra])
    assert armed_job.run(tmp_path / "in", tmp_path / "out", dt.date(2026, 12, 23), recs)[0] == 0  # after its close
    _stage_day(tmp_path, monkeypatch, dt.date(2026, 12, 24), orders=T.protected_day(), evidence=CLEAN)
    assert armed_job.run(tmp_path / "in", tmp_path / "out", dt.date(2026, 12, 24), recs)[0] == 6
    b28 = _stage_day(tmp_path, monkeypatch, dt.date(2026, 12, 28), orders=T.protected_day(), evidence=CLEAN)
    arm28 = json.loads((b28 / "execution-control.jsonl").read_text().splitlines()[0])
    _control(b28, [extra, arm28])
    code, line = armed_job.run(tmp_path / "in", tmp_path / "out", dt.date(2026, 12, 28), recs)
    assert code == 1, line
    doc = json.loads((tmp_path / "out" / "armed" / "options_clone" / "2026-12-28.json").read_text())
    assert doc["disarm"] == ("fault" if what == "fault_after_23_close" else "arm_not_from_owner")


@pytest.mark.parametrize("kind", ["unknown", "execution"])
def test_an_api_disarm_row_of_any_actor_cuts_the_arming(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    evb(monkeypatch)
    dis = {
        "action": "disarm",
        "ts": "2026-12-23T16:00:00.5Z",
        "actor_kind": kind,
        "reason": "JOURNAL_FAILURE",
        "issued_at": None,
        "env": None,
    }
    doc = run(tmp_path, audit=[OWNER_ARM, dis], orders=T.protected_day(), evidence=CLEAN)
    assert doc["armed"] == "partial"
    # execution's own JOURNAL_FAILURE disarm is a fault; one by a key no one knows is at best insufficient
    assert doc["verdict"] == ("fail" if kind == "execution" else "insufficient")


def test_an_api_row_of_an_unknown_actor_after_the_window_still_makes_the_day_insufficient(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    evb(monkeypatch)
    dis = {"action": "disarm", "ts": "2026-12-23T20:30:00Z", "actor_kind": "unknown", "reason": None}
    doc = run(
        tmp_path, audit=[OWNER_ARM, {**dis, "issued_at": None, "env": None}], orders=T.protected_day(), evidence=CLEAN
    )
    assert (doc["verdict"], doc["armed"]) == ("insufficient", "armed")


def test_a_second_filled_exit_leg_is_an_exit_with_no_counterpart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    evb(monkeypatch)
    o = [
        *T.protected_day(),
        T.ev("sent", 20, "x2", "2026-12-23T15:31:05Z", order_type="limit"),
        T.ev("broker_response", 21, "x2", "2026-12-23T15:31:05.4Z", broker_status="accepted"),
        T.ev("fill", 22, "x2", "2026-12-23T15:31:11Z", "2026-12-23T15:31:10Z", broker_status="filled"),
    ]
    doc = run(tmp_path, orders=o, evidence=CLEAN)
    assert doc["verdict"] == "fail"
    assert [r["kind"] for r in doc["runs"]] == ["exit"]


# ---- the verification audit's probe (2026-12-20): R5 reads execution's api disarms too ------------------------------

SPAN23 = (dt.datetime(2026, 12, 22, 16, 0, tzinfo=armed.NY), dt.datetime(2026, 12, 23, 16, 0, tzinfo=armed.NY))
LATCH_REJ = T.ev(
    "rejected",
    20,
    None,
    "2026-12-23T19:59:00Z",
    reason_code="LATCH_DAY",
    reason_codes=["LATCH_DAY"],
    intent_id="qd-options_clone-20261223-1111111111111111",
)
LATCH_PAGE = [
    {
        "code": "DISARMED_LATCH",
        "channel": "telegram",
        "accepted": True,
        "ts": "2026-12-23T20:00:01Z",
        "date": "2026-12-23",
    }
]


def _api_latch(issued_at: Any = "2026-12-23T20:00:00Z") -> dict[str, Any]:
    return {
        "action": "disarm",
        "ts": "2026-12-23T20:00:00.5Z",
        "actor_kind": "execution",
        "reason": "LATCH",
        "issued_at": issued_at,
        "env": None,
    }


@pytest.mark.parametrize("issued_at", ["2026-12-23T20:00:00Z", None])
def test_a_latch_disarm_only_in_the_api_rows_still_needs_its_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, issued_at: Any
) -> None:
    evb(monkeypatch)
    monkeypatch.setattr(armed_job, "LATCH_BUILDS", frozenset({T.D48}))
    audit = [OWNER_ARM, _api_latch(issued_at)]
    doc = run(tmp_path, audit=audit, orders=[*T.protected_day(), LATCH_REJ], evidence=CLEAN)
    assert doc["checks"]["R5"] == "FAIL"
    assert doc["verdict"] == "fail"


def test_a_latch_disarm_in_both_the_journal_and_the_api_rows_is_one_disarm(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    evb(monkeypatch)
    monkeypatch.setattr(armed_job, "LATCH_BUILDS", frozenset({T.D48}))
    jd = {"type": "disarm", "ts": "2026-12-23T20:00:00Z", "reason_code": "LATCH"}
    ev = {**CLEAN, "deliveries": {"serve": LATCH_PAGE, "job": None}}
    doc = run(
        tmp_path,
        control=[T.ARM, jd],
        audit=[OWNER_ARM, _api_latch()],
        orders=[*T.protected_day(), LATCH_REJ],
        evidence=ev,
    )
    assert doc["checks"]["R5"] == "PASS"
    assert doc.get("disarm") is None  # the owner's loss latch, read once: never a fault
    got = armed_job.api_execution_disarms([_api_latch()], [jd], SPAN23)
    assert got == []


# ---- the re-check's probe (2026-12-20): an old record sent late is counted in the row's session ---------------------


@pytest.mark.parametrize("issued_at", ["2026-12-22T15:00:00Z", "garbage", None])
def test_an_api_disarm_row_whose_record_is_older_than_the_span_is_still_this_session_s_fault(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, issued_at: Any
) -> None:
    evb(monkeypatch)
    row = {
        "action": "disarm",
        "ts": "2026-12-23T20:00:00.4Z",  # 15:00 New York today
        "actor_kind": "execution",
        "reason": "JOURNAL_FAILURE",
        "issued_at": issued_at,  # the record: yesterday 10:00 New York
        "env": None,
    }
    doc = run(tmp_path, audit=[OWNER_ARM, row], orders=T.protected_day(), evidence=CLEAN)
    assert (doc["verdict"], doc.get("disarm")) == ("fail", "fault")
    assert doc["checks"]["R5"] == "FAIL"  # its DISARMED_JOURNAL_FAILURE page is required as usual
    got = armed_job.api_execution_disarms([row], [], SPAN23)
    assert got == [{"type": "disarm", "ts": "2026-12-23T20:00:00.4Z", "reason_code": "JOURNAL_FAILURE"}]
