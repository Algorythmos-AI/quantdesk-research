"""QD-EXP-0004's `armed` command end to end: a staged folder as qd-rehearsal writes it (infra #141) to the result file,
for pass, fail, insufficient and not_armed, and the refusals before any result. Names and times are placeholders."""

from __future__ import annotations

import datetime as dt
import json
import re
import shutil
from pathlib import Path
from typing import Any

import pytest

from quantdesk_research.jobs.cli import main as job_main
from quantdesk_research.rehearsal import armed, armed_job
from tests.test_rehearsal import calendar_doc, journal, lab_entry, line, qd_signal, tail

D = dt.date(2026, 12, 23)
NOW = dt.datetime(2026, 12, 23, 23, 30, tzinfo=dt.UTC)
SHA = "d" * 64
EQ = dict.fromkeys(
    (
        "budgets",
        "per_trade_max_loss_usd",
        "per_day_max_loss_usd",
        "per_week_max_loss_usd",
        "max_positions",
        "max_gross_usd",
    ),
    True,
)
ARM = {"type": "arm", "env": "paper", "issued_at": "2026-12-23T14:00:00Z", "expires_at": "2026-12-23T21:30:00Z"}
KEY = {"root": "AAA", "signal_bar": "10:04", "setup": "s1", "side": "call"}
# An intent id as core's ids.py makes it (INTENT_ID_RE); every leg of the trade is journaled under it and named by
# client_order_id(intent, kind, seq) = f"{intent}-{LEGS[kind]}{seq}".
I1 = "qd-options_clone-20261223-0123456789abcdef"
# execution's version as infra #141 stages it: the running container's image digest
D48 = "sha256:" + "4" * 64  # a build carrying execution #48 (455a27b)
D_OLD = "sha256:" + "0" * 64  # a build without it


def ev(event: str, seq: int, leg: str | None, ts: str, filled_at: str | None = None, **kw: Any) -> dict[str, Any]:
    """One order_event@1 row as qd-rehearsal stages it (event, seq, intent_id, engine, client_order_id, qty_filled,
    reason_code, reason_codes, ts, broker_filled_at), its fields as execution's outbox/journal.py order_event writes
    them; a guard refusal (gateway, before any leg) has no client_order_id."""
    row: dict[str, Any] = {
        "event": event,
        "seq": seq,
        "intent_id": I1,
        "engine": "options_clone",
        "client_order_id": f"{I1}-{leg}" if leg else None,
        "qty_filled": 1 if event in ("fill", "partial_fill") else None,
        "reason_code": None,
        "reason_codes": None,
        "ts": ts,
        "broker_filled_at": filled_at,
    }
    return {**row, **kw}


def traded(exit_leg: str = "x1", exit_filled_at: str | None = "2026-12-23T15:30:10Z") -> list[Any]:
    return [
        ev("intent_received", 2, None, "2026-12-23T15:04:20Z"),
        ev("sent", 3, "e1", "2026-12-23T15:04:21Z"),
        ev("fill", 4, "e1", "2026-12-23T15:04:31Z", "2026-12-23T15:04:30Z"),
        ev("sent", 5, "p1", "2026-12-23T15:04:32Z"),
        ev("sent", 8, exit_leg, "2026-12-23T15:30:05Z"),
        ev("fill", 9, exit_leg, "2026-12-23T15:30:11Z", exit_filled_at),
    ]


def protected_day() -> list[Any]:
    """`traded()` as execution #47 journals it whole: every send answered, the stop seen resting (`protected`, with the
    stop's client_order_id) and cancelled once the exit filled, each send's order type staged (R1 to R4 read these)."""
    return [
        ev("intent_received", 2, None, "2026-12-23T15:04:20Z"),
        ev("sent", 3, "e1", "2026-12-23T15:04:21Z", order_type="limit"),
        ev("broker_response", 4, "e1", "2026-12-23T15:04:21.5Z", broker_status="accepted"),
        ev("fill", 5, "e1", "2026-12-23T15:04:31Z", "2026-12-23T15:04:30Z", broker_status="filled"),
        ev("sent", 6, "p1", "2026-12-23T15:04:32Z", order_type="stop"),
        ev("broker_response", 7, "p1", "2026-12-23T15:04:33Z", broker_status="new"),
        ev("protected", 8, "p1", "2026-12-23T15:04:36Z", broker_status="new"),
        ev("sent", 9, "x1", "2026-12-23T15:30:05Z", order_type="limit"),
        ev("broker_response", 10, "x1", "2026-12-23T15:30:05.4Z", broker_status="accepted"),
        ev("fill", 11, "x1", "2026-12-23T15:30:11Z", "2026-12-23T15:30:10Z", broker_status="filled"),
        ev("cancel_requested", 12, "p1", "2026-12-23T15:30:12Z"),
        ev("cancel_confirmed", 13, "p1", "2026-12-23T15:30:13Z", broker_status="canceled"),
    ]


OWNER_FIELDS = (
    "paper_figures_sha256",
    "live_from",
    "r1_protect_ceiling_s",
    "stop_fill_decides_exit",
    "stale_refusal_is_quote_age",
    "accepted_at",
)


def not_accepted_yet(root: Path) -> Path:
    """The copy's QD-EXP-0005 and QD-DEC-0007 to QD-DEC-0009 as they were written: PROPOSED, every value of the owner's
    null. A test that needs them accepted says so itself, so each holds whether or not he has accepted the real ones."""
    records = root / "registry" / "records"
    for rel, fields in (
        ("experiments/QD-EXP-0005.md", OWNER_FIELDS),
        ("decisions/QD-DEC-0007.md", ("accepted_at",)),
        ("decisions/QD-DEC-0008.md", ("accepted_at",)),
        ("decisions/QD-DEC-0009.md", ("accepted_at",)),
    ):
        text = re.sub(r"(?m)^status: \w+$", "status: PROPOSED", (records / rel).read_text(), count=1)
        for key in fields:
            text, n = re.subn(rf"(?m)^{key}: .*$", f"{key}: null", text, count=1)
            assert n == 1, key
        (records / rel).write_text(text)
    return root


def registry(tmp_path: Path, repo_root: Path, sha: str | None = SHA) -> Path:
    """A copy of the registry with QD-EXP-0004, QD-DEC-0004 and QD-DEC-0005 accepted, the figures named by the tests'
    own hash and ceiling, QD-EXP-0003 not superseded, and QD-EXP-0005 and QD-DEC-0007 not accepted yet, whatever the
    real records say (they are never edited here)."""
    root = tmp_path / "root"
    shutil.copytree(repo_root / "registry", root / "registry")
    old = root / "registry" / "records" / "experiments" / "QD-EXP-0003.md"
    old.write_text(re.sub(r"(?m)^(superseded_by|superseded_from): .*$", r"\1: null", old.read_text(), count=2))
    for rel in (
        "experiments/QD-EXP-0004.md",
        "decisions/QD-DEC-0004.md",
        "decisions/QD-DEC-0005.md",
    ):
        p = root / "registry" / "records" / rel
        text = re.sub(r"(?m)^status: PROPOSED$", "status: ACCEPTED", p.read_text(), count=1)
        named = "null" if sha is None else f"'{sha}'"
        text = re.sub(r"(?m)^paper_figures_sha256: .*$", f"paper_figures_sha256: {named}", text, count=1)
        # a test value only: the real ceiling is the owner's, null in the record until he accepts it
        text = re.sub(r"(?m)^r1_protect_ceiling_s: .*$", "r1_protect_ceiling_s: 30", text, count=1)
        p.write_text(text)
    return not_accepted_yet(root)


def jl(rows: list[Any]) -> str:
    return "".join(json.dumps(r) + "\n" for r in rows)


def stage(
    data: Path,
    *,
    control: list[Any] | None = None,
    orders: list[Any] | None = None,
    cplan: dict[str, Any] | None = None,
    lplan: dict[str, Any] | None = None,
    lab_plans: bool = True,
    figures: dict[str, Any] | None = None,
    execution_version: str | None = D48,
    audit: list[Any] | str | None = "owner-arm",
    lab: bool = True,
    snapshots: list[Any] | str | None = "paper",
    evidence: Any = None,
) -> Path:
    base = data / "rehearsal" / "options_clone" / D.isoformat()
    base.mkdir(parents=True)
    entered = line("10:04", [qd_signal(gates={}, reason=None, failed=[], why=None)], action="entered")
    files = {
        "lab.jsonl": jl([lab_entry("10:04"), tail()]),
        "clone-decisions.jsonl": jl([entered]),
        "clone-journal.jsonl": jl(journal(D, armed=True)),
        "execution-control.jsonl": jl(control if control is not None else [ARM]),
        "execution-orders.jsonl": jl(orders if orders is not None else traded()),
        "execution-intents.jsonl": "",
        "clone-plans.jsonl": jl(
            [
                cplan
                or {
                    **KEY,
                    "trade_id": "2026-12-23-O-1",
                    "state": "closed",
                    "filled": True,
                    "exit_reason": "time",
                    "exit_at": "2026-12-23T10:30:12-05:00",
                    "entry_id": I1,
                    "exit_ids": [],
                    "protect_id": "",
                }
            ]
        ),
        "calendar.json": json.dumps(calendar_doc(D + dt.timedelta(days=7), D - dt.timedelta(days=10))) + "\n",
    }
    if audit == "owner-arm":  # the api's audit row of the owner's arm that ARM (execution's journal) took
        audit = [
            {
                "action": "arm",
                "ts": "2026-12-23T14:00:00.734512Z",
                "actor_kind": "owner",
                "reason": None,
                "issued_at": "2026-12-23T14:00:00Z",
                "env": "paper",
            }
        ]
    if isinstance(audit, list):
        files["api-audit.jsonl"] = jl(audit)
    if snapshots == "paper":  # the api's snapshots of the day, as a count per env (infra stages nothing else)
        snapshots = [{"env": "paper", "n": 412}]
    if isinstance(snapshots, list):
        files["api-snapshots.jsonl"] = jl(snapshots)
    if evidence is not None:  # execution's R1-R5 evidence (infra #141): one JSON line, or anything else as given
        files["execution-evidence.json"] = (evidence if isinstance(evidence, str) else json.dumps(evidence)) + "\n"
    if not lab:
        del files["lab.jsonl"]
    if lab_plans:
        files["lab-plans.jsonl"] = jl(
            [
                lplan
                or {
                    **KEY,
                    "trade_id": "2026-12-23-O-1",
                    "state": "closed",
                    "filled": True,
                    "filled_at": "2026-12-23T10:04:40-05:00",
                    "exit_reason": "time",
                    "exit_at": "2026-12-23T10:31:00-05:00",
                    "broker_stop": "",
                }
            ]
        )
    for n, t in files.items():
        (base / n).write_text(t)
    counts = {n: sum(1 for x in t.splitlines() if x.strip()) for n, t in files.items()}
    manifest: dict[str, Any] = {
        "day": D.isoformat(),
        "counts": counts,
        "lab": {"name": f"{D.isoformat()}.jsonl"}
        if lab
        else {"missing": True, "by": "owner", "at": "2026-12-23T22:00:00Z"},
        "figures": figures if figures is not None else {"sha256": SHA, "armings": [{"issued_at": "x", "equal": EQ}]},
        "sources": [],
        "execution_version": execution_version,
    }
    (base / "manifest.json").write_text(json.dumps(manifest) + "\n")
    return base


def all_pass(base: Path, **_: Any) -> dict[str, str]:
    """R1 to R5 as they will read once execution PR 7b's inputs are staged: here, every one PASS."""
    return dict.fromkeys(("R1", "R2", "R3", "R4", "R5"), "PASS")


def go(tmp_path: Path, root: Path, robust: Any = all_pass, monkeypatch: pytest.MonkeyPatch | None = None) -> int:
    if monkeypatch is not None:
        monkeypatch.setattr(armed_job, "robustness_staged", robust)
    args = ["--data", str(tmp_path / "in"), "--out", str(tmp_path / "out"), "--root", str(root)]
    return job_main([*args, "armed", "--date", D.isoformat()], now=NOW)


def result(tmp_path: Path) -> dict[str, Any]:
    doc = json.loads((tmp_path / "out" / "armed" / "options_clone" / f"{D.isoformat()}.json").read_text())
    assert isinstance(doc, dict)
    return doc


def test_pass_a_matched_entry_and_exit_every_check_passing(
    tmp_path: Path, repo_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = registry(tmp_path, repo_root)
    stage(tmp_path / "in")
    assert go(tmp_path, root, all_pass, monkeypatch) == 0
    doc = result(tmp_path)
    assert doc["verdict"] == "pass" and doc["runs"] == [] and doc["checks"]["R6"] == "PASS"
    assert "AAA" not in json.dumps(doc)  # no symbol in a result (rule 9)


@pytest.mark.parametrize(
    ("snapshots", "code", "verdict", "r6"),
    [
        (None, 3, "insufficient", "UNKNOWN"),  # not staged (postgres not read)
        ([], 3, "insufficient", "UNKNOWN"),  # no snapshot that day
        ([{"env": "paper", "n": 400}, {"env": None, "n": 2}], 3, "insufficient", "UNKNOWN"),  # an @1 snapshot
        ([{"env": "paper", "n": 400}, {"env": "live", "n": 1}], 1, "fail", "FAIL"),  # the desk was not on paper
    ],
)
def test_r6_reads_the_staged_snapshots_env_and_passes_only_when_every_one_is_paper(
    tmp_path: Path,
    repo_root: Path,
    monkeypatch: pytest.MonkeyPatch,
    snapshots: list[Any] | None,
    code: int,
    verdict: str,
    r6: str,
) -> None:
    root = registry(tmp_path, repo_root)
    stage(tmp_path / "in", snapshots=snapshots)
    assert go(tmp_path, root, all_pass, monkeypatch) == code
    doc = result(tmp_path)
    assert doc["checks"]["R6"] == r6 and doc["verdict"] == verdict


def test_insufficient_while_r1_to_r5_inputs_are_not_staged(tmp_path: Path, repo_root: Path) -> None:
    root = registry(tmp_path, repo_root)
    stage(tmp_path / "in")
    assert go(tmp_path, root) == 3
    assert result(tmp_path)["checks"]["R1"] == "UNKNOWN" and result(tmp_path)["verdict"] == "insufficient"


EVIDENCE_CLEAN: dict[str, Any] = {
    "eod": {
        "date": "2026-12-23",
        "ran_at": "2026-12-23T21:45:02Z",
        "compared": 2,
        "mismatches": 0,
        "orphans": 0,
        "code": "OK",
    },
    "reconcile_block": False,
    "latch_unprotected": None,
    "pager_check": {"ny_date": "2026-12-23", "channels": {"telegram": "accepted", "pushover": "accepted"}},
    "pages": [],
    "deliveries": {"serve": [], "job": None},
    "journal_chain_ok": True,
}


@pytest.mark.parametrize(
    ("evidence", "check", "want", "code"),
    [
        (
            {**EVIDENCE_CLEAN, "latch_unprotected": {"code": "UNPROTECTED", "at": "2026-12-23T15:10:00Z"}},
            "R1",
            "FAIL",
            1,
        ),
        ({**EVIDENCE_CLEAN, "reconcile_block": True}, "R4", "FAIL", 1),
        ({**EVIDENCE_CLEAN, "eod": {**EVIDENCE_CLEAN["eod"], "orphans": 2}}, "R3", "FAIL", 1),
        (
            {**EVIDENCE_CLEAN, "pager_check": {"ny_date": "2026-12-23", "channels": {"telegram": "refused"}}},
            "R5",
            "FAIL",
            1,
        ),
        (EVIDENCE_CLEAN, "R5", "UNKNOWN", 3),  # a build not in EVIDENCE_BUILDS: R5 never passes on it
        (EVIDENCE_CLEAN, "R4", "PASS", 3),
        (EVIDENCE_CLEAN, "R1", "PASS", 3),
        (EVIDENCE_CLEAN, "R2", "PASS", 3),
        (EVIDENCE_CLEAN, "R3", "PASS", 3),
        ("not json", "R1", "UNKNOWN", 3),
    ],
)
def test_r1_to_r5_are_read_from_the_staged_evidence(
    tmp_path: Path, repo_root: Path, evidence: Any, check: str, want: str, code: int
) -> None:
    root = registry(tmp_path, repo_root)
    stage(tmp_path / "in", orders=protected_day(), evidence=evidence)
    assert go(tmp_path, root) == code
    assert result(tmp_path)["checks"][check] == want


def test_an_ordinary_good_day_on_an_evidence_build_passes_with_r5_pass(
    tmp_path: Path, repo_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The pager check passed on both channels, nothing had to page, no page was lost, the arm was paper."""
    monkeypatch.setattr(armed_job, "EVIDENCE_BUILDS", frozenset({D48}))
    root = registry(tmp_path, repo_root)
    stage(tmp_path / "in", orders=protected_day(), evidence=EVIDENCE_CLEAN)
    assert go(tmp_path, root) == 0
    doc = result(tmp_path)
    assert doc["verdict"] == "pass" and set(doc["checks"].values()) == {"PASS"}


def test_a_disarm_whose_page_no_channel_sent_fails_r5(
    tmp_path: Path, repo_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(armed_job, "EVIDENCE_BUILDS", frozenset({D48}))
    root = registry(tmp_path, repo_root)
    disarm = {"type": "disarm", "ts": "2026-12-23T20:30:00Z", "reason_code": "EXPIRED"}
    spooled = {"code": "DISARMED_EXPIRED", "channel": "telegram", "accepted": False, "ts": "2026-12-23T20:30:01+00:00"}
    stage(
        tmp_path / "in",
        control=[ARM, disarm],
        orders=protected_day(),
        evidence={**EVIDENCE_CLEAN, "deliveries": {"serve": [spooled], "job": None}},
    )
    go(tmp_path, root)
    assert result(tmp_path)["checks"]["R5"] == "FAIL"


def test_r4_without_the_end_of_day_result_is_unknown_before_execution_47_and_fail_on_a_build_that_writes_it(
    tmp_path: Path, repo_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = registry(tmp_path, repo_root)
    stage(tmp_path / "in", orders=protected_day(), evidence={**EVIDENCE_CLEAN, "eod": None})
    assert go(tmp_path, root) == 3 and result(tmp_path)["checks"]["R4"] == "UNKNOWN"
    monkeypatch.setattr(armed_job, "EVIDENCE_BUILDS", frozenset({D48}))
    shutil.rmtree(tmp_path / "out")
    assert go(tmp_path, root) == 1 and result(tmp_path)["checks"]["R4"] == "FAIL"


def test_fail_an_exit_with_another_reason(tmp_path: Path, repo_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = registry(tmp_path, repo_root)
    lab = {**KEY, "state": "closed", "filled": True, "exit_reason": "target", "exit_at": "2026-12-23T10:31:00-05:00"}
    stage(tmp_path / "in", lplan=lab)
    assert go(tmp_path, root, all_pass, monkeypatch) == 1
    doc = result(tmp_path)
    assert doc["verdict"] == "fail" and [r["kind"] for r in doc["runs"]] == ["exit"]


def test_fail_an_exit_two_bars_after(tmp_path: Path, repo_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = registry(tmp_path, repo_root)
    lab = {**KEY, "state": "closed", "filled": True, "exit_reason": "time", "exit_at": "2026-12-23T10:35:00-05:00"}
    stage(tmp_path / "in", lplan=lab)
    assert go(tmp_path, root, all_pass, monkeypatch) == 1


def test_fail_r6_a_figure_differs(tmp_path: Path, repo_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = registry(tmp_path, repo_root)
    stage(
        tmp_path / "in",
        figures={"sha256": SHA, "armings": [{"issued_at": "x", "equal": {**EQ, "max_positions": False}}]},
    )
    assert go(tmp_path, root, all_pass, monkeypatch) == 1
    assert result(tmp_path)["r6_fields"] == ["max_positions"]


def refused(codes: list[str] | None, ts: str = "2026-12-23T15:04:20Z") -> list[Any]:
    """The gateway's refusal (gateway.py: order_event("rejected", client_order_id=None, reason_code=codes[0]))."""
    row = ev("rejected", 3, None, ts, reason_code="MAX_POSITIONS")
    if codes is not None:
        row["reason_code"], row["reason_codes"] = codes[0], codes
    return [ev("intent_received", 2, None, ts), row]


REFUSED_PLAN = {**KEY, "state": "rejected", "filled": False, "exit_reason": "", "exit_at": "", "entry_id": I1}


@pytest.mark.parametrize(
    ("codes", "code", "verdict"),
    [
        (["MAX_POSITIONS"], 0, "pass"),  # the owner's limit: explained
        (["MAX_POSITIONS", "LATCH_DAY"], 0, "pass"),  # on a build with execution #48 (below)
        (["NOT_ARMED"], 1, "fail"),  # bare NOT_ARMED with no owner disarm: a refused restore
        (["DISARMED_LATCH", "LATCH_UNREADABLE"], 1, "fail"),  # an unreadable latch
        (["PAGE_LOST"], 1, "fail"),  # a fault of QuantDesk or its dependencies
        (None, 3, "insufficient"),  # no reason_codes: only the first (explained) code is known, the rest may be defects
    ],
)
def test_a_refused_entry_the_paper_desk_filled(
    tmp_path: Path,
    repo_root: Path,
    monkeypatch: pytest.MonkeyPatch,
    codes: list[str] | None,
    code: int,
    verdict: str,
) -> None:
    root = registry(tmp_path, repo_root)
    monkeypatch.setattr(armed_job, "LATCH_BUILDS", frozenset({D48}))
    stage(tmp_path / "in", orders=refused(codes), cplan=REFUSED_PLAN)
    assert go(tmp_path, root, all_pass, monkeypatch) == code
    doc = result(tmp_path)
    assert doc["verdict"] == verdict
    assert len(doc["refusals"]) == 1  # every refusal is listed by its codes, explained or not


def test_an_unknown_refusal_where_the_paper_desk_did_not_fill_counts_as_unknown(
    tmp_path: Path, repo_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Neither desk filled, but the refusal's codes are incomplete: it may be a defect, so it is never dropped."""
    root = registry(tmp_path, repo_root)
    lplan = {
        **KEY,
        "trade_id": "2026-12-23-O-1",
        "state": "cancelled",
        "filled": False,
        "filled_at": "",
        "exit_reason": "",
        "exit_at": "",
        "broker_stop": "",
    }
    stage(tmp_path / "in", orders=refused(None), cplan=REFUSED_PLAN, lplan=lplan)
    assert go(tmp_path, root, all_pass, monkeypatch) == 3
    doc = result(tmp_path)
    assert doc["verdict"] == "insufficient" and [r["status"] for r in doc["runs"]] == ["unknown"]
    stage_again = tmp_path / "again"
    stage(stage_again / "in", orders=refused(["MAX_POSITIONS"]), cplan=REFUSED_PLAN, lplan=lplan)
    assert go(stage_again, registry(stage_again, repo_root), all_pass, monkeypatch) == 0  # explained, neither filled


I9 = "qd-options_clone-20261223-fedcba9876543210"


@pytest.mark.parametrize("event", ["sent", "fill"])
def test_an_entry_execution_sent_with_no_clone_plan_line_fails(
    tmp_path: Path, repo_root: Path, monkeypatch: pytest.MonkeyPatch, event: str
) -> None:
    """Every entry leg execution sent that day must be a clone plan's entry_id: an order with no plan is unexplained."""
    root = registry(tmp_path, repo_root)
    stray = [
        {**ev("sent", 20, None, "2026-12-23T16:00:01Z"), "intent_id": I9, "client_order_id": f"{I9}-e1"},
        {**ev(event, 21, None, "2026-12-23T16:00:02Z"), "intent_id": I9, "client_order_id": f"{I9}-e1"},
    ]
    stage(tmp_path / "in", orders=traded() + stray)
    assert go(tmp_path, root, all_pass, monkeypatch) == 1
    doc = result(tmp_path)
    assert doc["verdict"] == "fail" and doc["unplanned_entries"] == 1


def test_an_unplanned_entry_on_a_day_not_armed_is_never_not_armed(
    tmp_path: Path, repo_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = registry(tmp_path, repo_root)
    stray = [{**ev("sent", 20, None, "2026-12-23T16:00:01Z"), "intent_id": I9, "client_order_id": f"{I9}-e1"}]
    stage(tmp_path / "in", control=[{**ARM, "env": "live"}], audit=[], orders=stray)
    assert go(tmp_path, root, all_pass, monkeypatch) == 1
    assert result(tmp_path)["verdict"] == "fail"


def test_another_engines_entry_is_not_the_clones(
    tmp_path: Path, repo_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = registry(tmp_path, repo_root)
    other = [
        {
            **ev("sent", 20, None, "2026-12-23T16:00:01Z"),
            "intent_id": "qd-gap_hunter-20261223-0000000000000001",
            "engine": "gap_hunter",
            "client_order_id": "qd-gap_hunter-20261223-0000000000000001-e1",
        }
    ]
    stage(tmp_path / "in", orders=traded() + other)
    assert go(tmp_path, root, all_pass, monkeypatch) == 0


def test_not_armed_under_env_live(tmp_path: Path, repo_root: Path) -> None:
    root = registry(tmp_path, repo_root)
    stage(tmp_path / "in", control=[{**ARM, "env": "live"}], audit=[])
    assert go(tmp_path, root) == 8
    assert result(tmp_path) == {
        "experiment": "QD-EXP-0004",
        "day": D.isoformat(),
        "armed": "none",
        "verdict": "not_armed",
    }


def test_insufficient_without_the_paper_desks_plans(
    tmp_path: Path, repo_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = registry(tmp_path, repo_root)
    stage(tmp_path / "in", lab_plans=False)
    assert go(tmp_path, root, all_pass, monkeypatch) == 3


def test_refused_until_the_records_are_accepted_and_the_hash_written(tmp_path: Path, repo_root: Path) -> None:
    stage(tmp_path / "in")
    proposed = registry(tmp_path / "proposed", repo_root)
    p = proposed / "registry" / "records" / "experiments" / "QD-EXP-0004.md"
    p.write_text(re.sub(r"(?m)^status: \w+$", "status: PROPOSED", p.read_text(), count=1))
    assert go(tmp_path, proposed) == 2  # QD-EXP-0004 PROPOSED, its hash written
    assert go(tmp_path, registry(tmp_path, repo_root, sha=None)) == 2
    assert not (tmp_path / "out" / "armed").exists()


def test_a_result_is_written_once(tmp_path: Path, repo_root: Path) -> None:
    root = registry(tmp_path, repo_root)
    stage(tmp_path / "in")
    assert go(tmp_path, root) == 3
    assert go(tmp_path, root) == 2


@pytest.mark.parametrize(
    ("version", "builds", "code"),
    [
        (D48, frozenset({D48}), 0),  # a build with #48: a latch is the owner's rule
        ("0.1.0", frozenset({"0.1.0"}), 1),  # health's package version: the same on every build, never a build
        ("455a27be5427bfe58bc02c8213913642393f6121", frozenset({"455a27be5427bfe58bc02c8213913642393f6121"}), 1),
        (D_OLD, frozenset({D48}), 1),  # a build without it: an unreadable latch looks the same
        (None, frozenset({D48}), 1),  # execution's version not staged
        (D48, frozenset(), 1),  # #48's merge commit not yet known (today)
    ],
)
def test_a_latch_refusal_is_explained_only_on_a_build_with_execution_48(
    tmp_path: Path,
    repo_root: Path,
    monkeypatch: pytest.MonkeyPatch,
    version: str | None,
    builds: frozenset[str],
    code: int,
) -> None:
    root = registry(tmp_path, repo_root)
    monkeypatch.setattr(armed_job, "LATCH_BUILDS", builds)
    stage(
        tmp_path / "in", orders=refused(["DISARMED_LATCH", "LATCH_DAY"]), cplan=REFUSED_PLAN, execution_version=version
    )
    assert go(tmp_path, root, all_pass, monkeypatch) == code


def test_a_missing_broker_fill_time_is_unknown_never_the_clones_exit_at(
    tmp_path: Path, repo_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = registry(tmp_path, repo_root)
    stage(tmp_path / "in", orders=traded(exit_filled_at=None))  # no broker time; the plan's exit_at would match
    assert go(tmp_path, root, all_pass, monkeypatch) == 3
    assert [r["status"] for r in result(tmp_path)["runs"]] == ["unknown"]


def test_a_reason_mismatch_fails_with_no_broker_fill_time(
    tmp_path: Path, repo_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = registry(tmp_path, repo_root)
    lab = {**KEY, "state": "closed", "filled": True, "exit_reason": "target", "exit_at": "2026-12-23T10:31:00-05:00"}
    stage(tmp_path / "in", orders=traded(exit_filled_at=None), lplan=lab)
    assert go(tmp_path, root, all_pass, monkeypatch) == 1
    assert [r["status"] for r in result(tmp_path)["runs"]] == ["unexplained"]


def test_legs_are_told_by_client_order_id_not_by_intent(
    tmp_path: Path, repo_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The protect leg's fill is not the exit's, and a broker rejection of the exit leg is not an entry refusal."""
    root = registry(tmp_path, repo_root)
    rows = [
        *traded()[:4],
        ev("rejected", 6, "x1", "2026-12-23T15:29:00Z", reason_code="BROKER_REJECTED"),
        ev("fill", 7, "p1", "2026-12-23T15:20:01Z", "2026-12-23T15:20:00Z"),
    ]
    stage(tmp_path / "in", orders=rows)  # QuantDesk's plan says `time`; only the stop filled, at another bar
    assert go(tmp_path, root, all_pass, monkeypatch) == 1  # the exit leg's broker rejection is scanned: unexplained
    doc = result(tmp_path)
    assert doc["refusals"] == [
        {"chain": "chain 1", "bar": "10:29", "codes": ["BROKER_REJECTED"], "status": "unexplained"}
    ]
    assert [r["status"] for r in doc["runs"]] == ["unknown"]  # no fill on -x or -f: the time is unknown, same reason


FLATTEN = {
    **KEY,
    "trade_id": "2026-12-23-O-1",
    "state": "closed",
    "filled": True,
    "exit_reason": "flatten",
    "exit_at": "2026-12-23T14:45:05-05:00",
    "entry_id": I1,
    "exit_ids": [],
    "protect_id": "",
}
FLAT_ORDERS = traded("f1", "2026-12-23T19:45:05Z")


@pytest.mark.parametrize(
    ("expiry", "code"),
    [
        ("2026-12-23", 1),  # expires today: expiry_cutoff, not registered here, so unexplained
        ("2027-01-15", 0),  # a later expiry: flat_deadline, registered
        (None, 3),  # expiry not staged and the two readings differ: unknown
    ],
)
def test_a_flatten_reads_the_contracts_expiry_date(
    tmp_path: Path, repo_root: Path, monkeypatch: pytest.MonkeyPatch, expiry: str | None, code: int
) -> None:
    root = registry(tmp_path, repo_root)
    monkeypatch.setattr(armed_job, "decision_changes", lambda records: {})  # expiry_cutoff not registered
    late = {
        **KEY,
        "trade_id": "2026-12-23-O-1",
        "state": "closed",
        "filled": True,
        "filled_at": "2026-12-23T10:04:40-05:00",
        "exit_reason": "time",
        "exit_at": "2026-12-23T15:55:00-05:00",
        "broker_stop": "",
    }
    stage(tmp_path / "in", orders=FLAT_ORDERS, cplan={**FLATTEN, "expiry": expiry}, lplan=late)
    assert go(tmp_path, root, all_pass, monkeypatch) == code


def earlier(data: Path, day: dt.date, env: str = "paper") -> None:
    base = data / "rehearsal" / "options_clone" / day.isoformat()
    base.mkdir(parents=True)
    arm = {**ARM, "env": env, "issued_at": f"{day}T14:00:00Z", "expires_at": f"{day}T21:30:00Z"}
    (base / "execution-control.jsonl").write_text(json.dumps(arm) + "\n")
    cal = calendar_doc(day + dt.timedelta(days=7), day - dt.timedelta(days=10))
    (base / "calendar.json").write_text(json.dumps(cal) + "\n")


def first_session(root: Path, day: dt.date) -> None:
    p = root / "registry" / "records" / "experiments" / "QD-EXP-0004.md"
    p.write_text(p.read_text().replace('first_session: "2026-12-23"', f'first_session: "{day.isoformat()}"'))


def test_strict_order_an_earlier_armed_day_without_a_result_refuses(
    tmp_path: Path, repo_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = registry(tmp_path, repo_root)
    first_session(root, D - dt.timedelta(days=2))
    stage(tmp_path / "in")
    earlier(tmp_path / "in", D - dt.timedelta(days=1))
    assert go(tmp_path, root, all_pass, monkeypatch) == 4
    assert not (tmp_path / "out" / "armed" / "options_clone" / f"{D.isoformat()}.json").exists()
    prior = tmp_path / "out" / "armed" / "options_clone" / f"{(D - dt.timedelta(days=1)).isoformat()}.json"
    prior.parent.mkdir(parents=True, exist_ok=True)
    prior.write_text(json.dumps({"verdict": "pass"}) + "\n")
    assert go(tmp_path, root, all_pass, monkeypatch) == 0


def test_strict_order_ignores_an_earlier_day_not_armed_on_paper_or_before_the_first_session(
    tmp_path: Path, repo_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = registry(tmp_path, repo_root)
    first_session(root, D - dt.timedelta(days=1))
    stage(tmp_path / "in")
    earlier(tmp_path / "in", D - dt.timedelta(days=1), env="live")  # QD-EXP-0003's day, not this one's
    earlier(tmp_path / "in", D - dt.timedelta(days=2))  # before the first session
    assert go(tmp_path, root, all_pass, monkeypatch) == 0


def test_superseded_writes_one_closing_report_with_no_verdict(
    tmp_path: Path, repo_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = registry(tmp_path, repo_root)
    p = root / "registry" / "records" / "experiments" / "QD-EXP-0004.md"
    p.write_text(
        p.read_text()
        .replace("superseded_by: null", "superseded_by: QD-DEC-0001")  # any ACCEPTED record will do here
        .replace("superseded_from: null", f'superseded_from: "{D.isoformat()}"')
    )
    stage(tmp_path / "in")
    assert go(tmp_path, root, all_pass, monkeypatch) == 7
    doc = result(tmp_path)
    assert doc["experiment_state"] == "closed" and doc["verdict"] == "closed" and "runs" not in doc
    nxt = D + dt.timedelta(days=1)
    args = ["--data", str(tmp_path / "in"), "--out", str(tmp_path / "out"), "--root", str(root)]
    assert job_main([*args, "armed", "--date", nxt.isoformat()], now=NOW + dt.timedelta(days=1)) == 2


def test_superseded_by_a_record_not_accepted_does_not_close(
    tmp_path: Path, repo_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = registry(tmp_path, repo_root)
    p = root / "registry" / "records" / "experiments" / "QD-EXP-0004.md"
    p.write_text(
        p.read_text()
        .replace("superseded_by: null", "superseded_by: QD-EXP-0099")
        .replace("superseded_from: null", f'superseded_from: "{D.isoformat()}"')
    )
    stage(tmp_path / "in")
    assert go(tmp_path, root, all_pass, monkeypatch) == 2


def superseded_0003(root: Path, day: dt.date) -> None:
    p = root / "registry" / "records" / "experiments" / "QD-EXP-0003.md"
    p.write_text(p.read_text().replace("superseded_from: null", f'superseded_from: "{day.isoformat()}"', 1))


def test_strict_order_after_qd_exp_0003_closes_every_full_session_needs_its_result(
    tmp_path: Path, repo_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """From QD-EXP-0003's superseded_from on, the full session before the day (by the staged calendar) must have a
    result here, armed on paper or not, staged or not."""
    root = registry(tmp_path, repo_root)
    first_session(root, D - dt.timedelta(days=3))
    superseded_0003(root, D - dt.timedelta(days=2))  # Mon 21: Tue 22 is a full session after it
    stage(tmp_path / "in")
    assert go(tmp_path, root, all_pass, monkeypatch) == 4
    prior = tmp_path / "out" / "armed" / "options_clone" / f"{(D - dt.timedelta(days=1)).isoformat()}.json"
    prior.parent.mkdir(parents=True, exist_ok=True)
    prior.write_text(json.dumps({"verdict": "not_armed"}) + "\n")
    assert go(tmp_path, root, all_pass, monkeypatch) == 0


def test_strict_order_the_session_before_qd_exp_0003_closes_is_not_this_records(
    tmp_path: Path, repo_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = registry(tmp_path, repo_root)
    first_session(root, D - dt.timedelta(days=3))
    superseded_0003(root, D)  # Tue 22 was QD-EXP-0003's
    stage(tmp_path / "in")
    assert go(tmp_path, root, all_pass, monkeypatch) == 0


def jdisarm(at_utc: str, reason: str) -> dict[str, Any]:
    """Execution's own disarm as staged from gateway.disarm's control@1 record (type, ts, reason_code)."""
    return {"type": "disarm", "ts": at_utc, "reason_code": reason}


@pytest.mark.parametrize(
    ("reason", "builds", "named", "code", "verdict"),
    [
        ("JOURNAL_FAILURE", frozenset({D48}), "LATCH_DAY", 1, "fail"),
        ("RECONCILE_MISMATCH", frozenset({D48}), "LATCH_DAY", 1, "fail"),
        ("LATCH", frozenset(), "LATCH_DAY", 1, "fail"),  # a build that cannot tell an unreadable latch apart
        ("LATCH", frozenset({D48}), "LATCH_DAY", 8, "not_armed"),  # a loss latch execution named: the owner's limit
        ("LATCH", frozenset({D48}), "LATCH_UNPROTECTED", 1, "fail"),  # a standing latch: a fault, never a loss
        ("LATCH", frozenset({D48}), "LATCH_STOP_SLIPPAGE", 1, "fail"),
        ("LATCH", frozenset({D48}), None, 1, "fail"),  # no latch named that day: never assumed a loss
    ],
)
def test_a_fault_disarm_in_the_window_fails_never_not_armed(
    tmp_path: Path,
    repo_root: Path,
    monkeypatch: pytest.MonkeyPatch,
    reason: str,
    builds: frozenset[str],
    named: str | None,
    code: int,
    verdict: str,
) -> None:
    root = registry(tmp_path, repo_root)
    monkeypatch.setattr(armed_job, "LATCH_BUILDS", builds)
    orders = [{**refused([named])[1], "intent_id": "qd-options_clone-20261223-00000000000000ff"}] if named else []
    stage(
        tmp_path / "in",
        control=[ARM, jdisarm("2026-12-23T14:30:00Z", reason)],  # 09:30 New York, before 10:00
        orders=orders,
        evidence=EVIDENCE_CLEAN,
    )
    assert go(tmp_path, root, all_pass, monkeypatch) == code
    assert result(tmp_path)["verdict"] == verdict


def test_a_fault_disarm_after_the_entry_window_still_fails(
    tmp_path: Path, repo_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = registry(tmp_path, repo_root)
    stage(tmp_path / "in", control=[ARM, jdisarm("2026-12-23T20:50:00Z", "CLOCK_SKEW")])  # 15:50 New York
    assert go(tmp_path, root, all_pass, monkeypatch) == 1
    assert result(tmp_path)["disarm"] == "fault"


def test_a_disarm_after_the_session_s_close_is_the_next_session_s(
    tmp_path: Path, repo_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The 16:50 end-of-day reconcile's disarm falls in the next session's span (R4 reads this day's reconcile)."""
    root = registry(tmp_path, repo_root)
    stage(tmp_path / "in", control=[ARM, jdisarm("2026-12-23T21:50:00Z", "RECONCILE_MISMATCH")])  # 16:50 New York
    assert go(tmp_path, root, all_pass, monkeypatch) == 0
    assert "disarm" not in result(tmp_path)


def test_the_owner_s_disarm_through_the_api_cuts_the_arming_so_the_day_is_partial(
    tmp_path: Path, repo_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = registry(tmp_path, repo_root)
    rows = [
        audit_row("arm", "2026-12-23T14:00:00.734512Z"),
        audit_row("disarm", "2026-12-23T17:00:00.100000Z", reason="owner"),  # 12:00 New York, inside the window
    ]
    stage(tmp_path / "in", audit=rows)
    assert go(tmp_path, root, all_pass, monkeypatch) == 3
    assert result(tmp_path)["armed"] == "partial"


def test_an_unknown_refusal_of_no_planned_key_makes_the_session_insufficient(
    tmp_path: Path, repo_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A refusal whose codes were not all journaled (reason_code only) is unknown, wherever it sits: never dropped."""
    root = registry(tmp_path, repo_root)
    orders = traded()
    orders.append({**refused(None)[1], "intent_id": "qd-options_clone-20261223-00000000000000ff"})
    stage(tmp_path / "in", orders=orders)
    assert go(tmp_path, root, all_pass, monkeypatch) == 3
    assert result(tmp_path)["verdict"] == "insufficient"


def test_a_latch_disarm_with_an_unreadable_latch_refusal_is_a_fault(
    tmp_path: Path, repo_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = registry(tmp_path, repo_root)
    monkeypatch.setattr(armed_job, "LATCH_BUILDS", frozenset({D48}))
    orders = traded()
    orders.append(
        {
            **refused(["DISARMED_LATCH", "LATCH_UNREADABLE"])[1],
            "intent_id": "qd-options_clone-20261223-00000000000000ff",
        }
    )
    stage(tmp_path / "in", control=[ARM, jdisarm("2026-12-23T16:00:00Z", "LATCH")], orders=orders)
    assert go(tmp_path, root, all_pass, monkeypatch) == 1


NO = object()


def audit_row(
    action: str, ts: str, actor: str = "owner", reason: str | None = None, issued_at: Any = None, env: Any = "paper"
) -> dict[str, Any]:
    """The api's audit row as qd-rehearsal stages it: action, ts (the api's iso_utc, with microseconds), actor_kind,
    reason, and an arm's record issued_at (the api's now to the second: by default `ts` cut to the second) and env.
    `issued_at=NO` stages a row without the field (the fallback)."""
    row: dict[str, Any] = {"action": action, "ts": ts, "actor_kind": actor, "reason": reason}
    if action == "arm":
        if issued_at is not NO:
            row["issued_at"] = issued_at if issued_at is not None else ts[:19] + "Z"
        row["env"] = env
    else:
        row["issued_at"], row["env"] = None, None
    return row


@pytest.mark.parametrize(
    ("audit", "code"),
    [
        # the owner's disarm at 10:00 New York ends the arming at the window's start: not armed, the refusal explained
        ([audit_row("arm", "2026-12-23T14:00:00Z"), audit_row("disarm", "2026-12-23T15:00:00Z", reason="OWNER")], 8),
        ([audit_row("arm", "2026-12-23T14:00:00Z")], 1),  # no owner disarm: a refused restore
        (None, 1),  # the audit rows not staged
        (
            [
                audit_row("arm", "2026-12-23T14:00:00Z"),
                audit_row("disarm", "2026-12-23T15:00:00Z", "execution", "LATCH"),
            ],
            1,
        ),  # not the owner's
    ],
)
def test_not_armed_is_explained_only_after_the_owners_own_disarm(
    tmp_path: Path, repo_root: Path, monkeypatch: pytest.MonkeyPatch, audit: list[Any] | None, code: int
) -> None:
    root = registry(tmp_path, repo_root)
    stage(tmp_path / "in", orders=refused(["NOT_ARMED"]), cplan=REFUSED_PLAN, audit=audit)  # refused 10:04
    assert go(tmp_path, root, all_pass, monkeypatch) == code
    if code == 8:
        assert result(tmp_path)["armed"] == "none"


def test_an_early_insufficient_still_lists_and_fails_on_its_refusals(
    tmp_path: Path, repo_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = registry(tmp_path, repo_root)
    stage(tmp_path / "in", orders=refused(["PAGE_LOST"]), cplan=REFUSED_PLAN, lab=False)
    assert go(tmp_path, root, all_pass, monkeypatch) == 1
    doc = result(tmp_path)
    assert doc["insufficient"] == "lab_missing" and doc["verdict"] == "fail"
    assert doc["refusals"] == [{"chain": "chain 1", "bar": "10:04", "codes": ["PAGE_LOST"], "status": "unexplained"}]
    root2 = registry(tmp_path / "b", repo_root)
    stage(tmp_path / "b" / "in", orders=refused(["MAX_POSITIONS"]), cplan=REFUSED_PLAN, lab=False)
    args = ["--data", str(tmp_path / "b" / "in"), "--out", str(tmp_path / "b" / "out"), "--root", str(root2)]
    monkeypatch.setattr(armed_job, "robustness_staged", all_pass)
    assert job_main([*args, "armed", "--date", D.isoformat()], now=NOW) == 3


def test_the_worst_refusal_of_a_key_counts(tmp_path: Path, repo_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Two refusals of one key: an unexplained one first, an explained one after. The unexplained one fails."""
    root = registry(tmp_path, repo_root)
    first = refused(["ORDER_RATE"], "2026-12-23T15:04:20Z")
    second = [{**r, "seq": r["seq"] + 2} for r in refused(["MAX_POSITIONS"], "2026-12-23T15:04:40Z")]
    stage(tmp_path / "in", orders=[*first, *second], cplan=REFUSED_PLAN)
    assert go(tmp_path, root, all_pass, monkeypatch) == 1
    assert [r["status"] for r in result(tmp_path)["refusals"]] == ["unexplained", "explained"]


def test_the_worst_refusal_of_a_key_counts_in_an_early_out(
    tmp_path: Path, repo_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = registry(tmp_path, repo_root)
    first = refused(["ORDER_RATE"], "2026-12-23T15:04:20Z")
    second = [{**r, "seq": r["seq"] + 2} for r in refused(["MAX_POSITIONS"], "2026-12-23T15:04:40Z")]
    stage(tmp_path / "in", orders=[*first, *second], cplan=REFUSED_PLAN, lab=False)
    assert go(tmp_path, root, all_pass, monkeypatch) == 1


def test_an_unexplained_refusal_fails_even_where_the_paper_desk_did_not_fill(
    tmp_path: Path, repo_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = registry(tmp_path, repo_root)
    lab = {**KEY, "state": "rejected", "filled": False, "exit_reason": "", "exit_at": ""}
    stage(tmp_path / "in", orders=refused(["PAGE_LOST"]), cplan=REFUSED_PLAN, lplan=lab)
    assert go(tmp_path, root, all_pass, monkeypatch) == 1


def test_a_paper_entry_with_no_plan_line_is_unknown_not_unfilled(
    tmp_path: Path, repo_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The paper desk entered on the key but its plan line was not copied: whether it filled is unknown."""
    root = registry(tmp_path, repo_root)
    other = {**KEY, "signal_bar": "11:20", "state": "rejected", "filled": False, "exit_reason": "", "exit_at": ""}
    stage(tmp_path / "in", orders=refused(["MAX_POSITIONS"]), cplan=REFUSED_PLAN, lplan=other)
    assert go(tmp_path, root, all_pass, monkeypatch) == 3


def test_a_paper_exit_with_no_time_is_unknown_never_an_explained_flatten(
    tmp_path: Path, repo_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = registry(tmp_path, repo_root)
    lab = {**KEY, "state": "closed", "filled": True, "exit_reason": "time", "exit_at": ""}
    stage(tmp_path / "in", orders=FLAT_ORDERS, cplan={**FLATTEN, "expiry": "2027-01-15"}, lplan=lab)
    assert go(tmp_path, root, all_pass, monkeypatch) == 3
    assert [r["status"] for r in result(tmp_path)["runs"]] == ["unknown"]


def test_an_owners_arm_execution_did_not_take_fails(
    tmp_path: Path, repo_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The api recorded the owner's arm for the day; execution's journal holds no arm of the day (it refused it)."""
    root = registry(tmp_path, repo_root)
    stage(tmp_path / "in", control=[], audit=[audit_row("arm", "2026-12-23T14:00:00Z")])
    assert go(tmp_path, root, all_pass, monkeypatch) == 1
    assert result(tmp_path)["verdict"] == "fail"


def test_no_arm_anywhere_is_not_armed(tmp_path: Path, repo_root: Path) -> None:
    root = registry(tmp_path, repo_root)
    stage(tmp_path / "in", control=[], audit=[])
    assert go(tmp_path, root) == 8


def test_an_owners_arm_taken_under_env_live_is_not_matched_and_fails(tmp_path: Path, repo_root: Path) -> None:
    root = registry(tmp_path, repo_root)
    stage(tmp_path / "in", control=[{**ARM, "env": "live"}], audit=[audit_row("arm", "2026-12-23T14:00:00Z")])
    assert go(tmp_path, root) == 1


def test_a_fill_after_an_explained_refusal_is_still_compared(
    tmp_path: Path, repo_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """MAX_POSITIONS refused the first try, a later try filled: the fill and exit are compared (here they differ)."""
    root = registry(tmp_path, repo_root)
    lab = {**KEY, "state": "closed", "filled": True, "exit_reason": "target", "exit_at": "2026-12-23T10:31:00-05:00"}
    rows = [*refused(["MAX_POSITIONS"], "2026-12-23T15:04:10Z"), *[{**r, "seq": r["seq"] + 10} for r in traded()]]
    stage(tmp_path / "in", orders=rows, lplan=lab)
    assert go(tmp_path, root, all_pass, monkeypatch) == 1
    doc = result(tmp_path)
    assert [r["kind"] for r in doc["runs"]] == ["exit"] and doc["refusals"][0]["status"] == "explained"


def test_a_refusal_of_an_intent_with_no_plan_line_is_scanned(
    tmp_path: Path, repo_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = registry(tmp_path, repo_root)
    other = "qd-options_clone-20261223-00000000000000aa"
    rows = [*traded(), *[{**r, "intent_id": other, "seq": r["seq"] + 30} for r in refused(["PAGE_LOST"])]]
    stage(tmp_path / "in", orders=rows)
    assert go(tmp_path, root, all_pass, monkeypatch) == 1
    assert result(tmp_path)["refusals"] == [
        {"chain": "no plan", "bar": "10:04", "codes": ["PAGE_LOST"], "status": "unexplained"}
    ]


@pytest.mark.parametrize(
    ("cplan_over", "lplan_over"),
    [
        ({}, {"state": None, "exit_reason": None, "exit_at": None}),  # a paper plan with nothing: never "no exit"
        ({"state": "unresolved", "exit_reason": ""}, {"state": "open", "exit_reason": "", "exit_at": ""}),
        ({"state": "exiting"}, {}),  # QuantDesk not closed: unknown even with a reason
        ({}, {"state": "open"}),  # the paper desk not closed: unknown even with a reason
    ],
)
def test_only_a_closed_plan_with_a_reason_is_a_known_exit(
    tmp_path: Path,
    repo_root: Path,
    monkeypatch: pytest.MonkeyPatch,
    cplan_over: dict[str, Any],
    lplan_over: dict[str, Any],
) -> None:
    root = registry(tmp_path, repo_root)
    cplan = {
        **KEY,
        "trade_id": "2026-12-23-O-1",
        "state": "closed",
        "filled": True,
        "exit_reason": "time",
        "exit_at": "2026-12-23T10:30:12-05:00",
        "entry_id": I1,
        "exit_ids": [],
        "protect_id": "",
        **cplan_over,
    }
    lab = {**KEY, "state": "closed", "filled": True, "exit_reason": "time", "exit_at": "2026-12-23T10:31:00-05:00"}
    stage(tmp_path / "in", cplan=cplan, lplan={**lab, **lplan_over})
    assert go(tmp_path, root, all_pass, monkeypatch) == 3
    assert [r["status"] for r in result(tmp_path)["runs"]] == ["unknown"]


def paper_arm(issued: str, expires: str) -> dict[str, Any]:
    return {**ARM, "issued_at": issued, "expires_at": expires}


MORNING = "2026-12-23T14:00:00Z"  # 09:00 New York, to the second, as the api writes an arm's issued_at


@pytest.mark.parametrize(
    ("control", "audit", "code"),
    [
        # the audit's probe: the row's time has microseconds, the arm's issued_at is the second: matched, a pass
        ([paper_arm(MORNING, "2026-12-23T21:30:00Z")], [audit_row("arm", "2026-12-23T14:00:00.734512Z")], 0),
        # a row staged without issued_at: matched on its time cut to the second
        (
            [paper_arm(MORNING, "2026-12-23T21:30:00Z")],
            [audit_row("arm", "2026-12-23T14:00:00.734512Z", issued_at=NO)],
            0,
        ),
        # the morning arm refused, a later one taken at 15:00 New York: the refused one fails the session
        (
            [paper_arm("2026-12-23T20:00:00Z", "2026-12-23T21:30:00Z")],
            [audit_row("arm", "2026-12-23T14:00:00.734512Z"), audit_row("arm", "2026-12-23T20:00:00.002211Z")],
            1,
        ),
        # a short arm before 10:00 that expires, its re-arm refused: fails
        (
            [paper_arm(MORNING, "2026-12-23T14:50:00Z")],
            [audit_row("arm", "2026-12-23T14:00:00.734512Z"), audit_row("arm", "2026-12-23T14:55:00.410000Z")],
            1,
        ),
        # a journal arm whose issued_at is not the row's: not the owner's arm, unmatched
        (
            [paper_arm("2026-12-23T14:00:01Z", "2026-12-23T21:30:00Z")],
            [audit_row("arm", "2026-12-23T14:00:00.734512Z")],
            1,
        ),
        # the row's own record says env live: never matched by a paper arm
        (
            [paper_arm(MORNING, "2026-12-23T21:30:00Z")],
            [audit_row("arm", "2026-12-23T14:00:00.734512Z", env="live")],
            1,
        ),
        # one journal arm cannot take two owner rows
        (
            [paper_arm(MORNING, "2026-12-23T21:30:00Z")],
            [audit_row("arm", "2026-12-23T14:00:00.100000Z"), audit_row("arm", "2026-12-23T14:00:00.900000Z")],
            1,
        ),
        # a paper arm in the journal with no owner arm in the api's rows (staged, empty): an arm not from the owner
        ([paper_arm(MORNING, "2026-12-23T21:30:00Z")], [], 1),
        # one issued before the previous session's close is the previous session's: not counted, not_armed
        ([paper_arm("2026-12-22T20:59:00Z", "2026-12-22T21:00:00Z")], [], 8),
        # the owner armed the evening before (19:30 New York, staged from the previous close): taken, a pass
        (
            [paper_arm("2026-12-23T00:30:00Z", "2026-12-23T21:30:00Z")],
            [audit_row("arm", "2026-12-23T00:30:00.412000Z")],
            0,
        ),
        # the evening-before arm refused (execution took none): it fails the session like a morning one
        (
            [paper_arm(MORNING, "2026-12-23T21:30:00Z")],
            [audit_row("arm", "2026-12-23T00:30:00.412000Z"), audit_row("arm", "2026-12-23T14:00:00.734512Z")],
            1,
        ),
    ],
)
def test_every_owner_arm_before_the_last_entry_must_be_taken_on_paper(
    tmp_path: Path,
    repo_root: Path,
    monkeypatch: pytest.MonkeyPatch,
    control: list[Any],
    audit: list[Any],
    code: int,
) -> None:
    root = registry(tmp_path, repo_root)
    stage(tmp_path / "in", control=control, audit=audit)
    assert go(tmp_path, root, all_pass, monkeypatch) == code


def test_without_the_api_audit_rows_no_session_passes(
    tmp_path: Path, repo_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = registry(tmp_path, repo_root)
    stage(tmp_path / "in", audit=None)
    assert go(tmp_path, root, all_pass, monkeypatch) == 3


@pytest.mark.parametrize("leg", ["p1", "x1", "f1"])
def test_a_rejection_of_a_protect_exit_or_flatten_leg_is_unexplained_whatever_its_codes(
    tmp_path: Path, repo_root: Path, monkeypatch: pytest.MonkeyPatch, leg: str
) -> None:
    """No owner limit may block an exit: an explained code on a closing leg's rejection explains nothing."""
    root = registry(tmp_path, repo_root)
    rows = [
        *traded(),
        ev("rejected", 20, leg, "2026-12-23T15:29:00Z", reason_code="MAX_POSITIONS", reason_codes=["MAX_POSITIONS"]),
    ]
    stage(tmp_path / "in", orders=rows)
    assert go(tmp_path, root, all_pass, monkeypatch) == 1
    assert [r["status"] for r in result(tmp_path)["refusals"]] == ["unexplained"]


@pytest.mark.parametrize("name", ["LATCH_BUILDS", "EVIDENCE_BUILDS"])
def test_known_builds_hold_only_image_digests(name: str) -> None:
    """Each holds the digest of execution's main image of the release that carries #47 and #48; a commit or a package
    version never names the running build, so it is never a known build."""
    builds = getattr(armed, name)
    assert builds
    assert all(re.fullmatch(r"sha256:[0-9a-f]{64}", b) for b in builds)
