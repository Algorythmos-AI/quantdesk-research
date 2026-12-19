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
from quantdesk_research.rehearsal import armed_job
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


def registry(tmp_path: Path, repo_root: Path, sha: str | None = SHA) -> Path:
    """A copy of the registry with QD-EXP-0004, QD-DEC-0004 and QD-DEC-0005 accepted and the figures named (the real
    records are never edited here)."""
    root = tmp_path / "root"
    shutil.copytree(repo_root / "registry", root / "registry")
    for rel in (
        "experiments/QD-EXP-0004.md",
        "decisions/QD-DEC-0004.md",
        "decisions/QD-DEC-0005.md",
    ):
        p = root / "registry" / "records" / rel
        text = re.sub(r"(?m)^status: PROPOSED$", "status: ACCEPTED", p.read_text(), count=1)
        if sha is not None:
            text = text.replace("paper_figures_sha256: null", f"paper_figures_sha256: '{sha}'")
        p.write_text(text)
    return root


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
    execution_version: str | None = "exec-48",
) -> Path:
    base = data / "rehearsal" / "options_clone" / D.isoformat()
    base.mkdir(parents=True)
    entered = line("10:04", [qd_signal(gates={}, reason=None, failed=[], why=None)], action="entered")
    files = {
        "lab.jsonl": jl([lab_entry("10:04"), tail()]),
        "clone-decisions.jsonl": jl([entered]),
        "clone-journal.jsonl": jl(journal(D, armed=True)),
        "execution-control.jsonl": jl(control if control is not None else [ARM]),
        "execution-orders.jsonl": jl(
            orders
            if orders is not None
            else [
                {"event": "fill", "seq": 3, "intent_id": "i1", "broker_filled_at": "2026-12-23T15:04:30Z"},
                {"event": "fill", "seq": 9, "intent_id": "i2", "broker_filled_at": "2026-12-23T15:30:10Z"},
            ]
        ),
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
                    "entry_id": "i1",
                    "exit_ids": ["i2"],
                    "protect_id": "",
                }
            ]
        ),
        "calendar.json": json.dumps(calendar_doc(D + dt.timedelta(days=7), D - dt.timedelta(days=10))) + "\n",
    }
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
        "lab": {"name": f"{D.isoformat()}.jsonl"},
        "figures": figures if figures is not None else {"sha256": SHA, "armings": [{"issued_at": "x", "equal": EQ}]},
        "sources": [],
        "execution_version": execution_version,
    }
    (base / "manifest.json").write_text(json.dumps(manifest) + "\n")
    return base


def all_pass(base: Path) -> dict[str, str]:
    """R1 to R5 as they will read once execution PR 7b's inputs are staged: here, every one PASS."""
    return dict.fromkeys(("R1", "R2", "R3", "R4", "R5"), "PASS")


def go(tmp_path: Path, root: Path, robust: Any = all_pass, monkeypatch: pytest.MonkeyPatch | None = None) -> int:
    if monkeypatch is not None:
        monkeypatch.setattr(armed_job, "robustness_unstaged", robust)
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


def test_insufficient_while_r1_to_r5_inputs_are_not_staged(tmp_path: Path, repo_root: Path) -> None:
    root = registry(tmp_path, repo_root)
    stage(tmp_path / "in")
    assert go(tmp_path, root) == 3
    assert result(tmp_path)["checks"]["R1"] == "UNKNOWN" and result(tmp_path)["verdict"] == "insufficient"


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


def refused(codes: list[str] | None) -> list[Any]:
    row: dict[str, Any] = {
        "event": "rejected",
        "seq": 3,
        "intent_id": "i1",
        "reason_code": "MAX_POSITIONS",
        "broker_filled_at": None,
        "ts": "2026-12-23T15:04:20Z",
    }
    if codes is not None:
        row["reason_code"], row["reason_codes"] = codes[0], codes
    return [row]


REFUSED_PLAN = {**KEY, "state": "rejected", "filled": False, "exit_reason": "", "exit_at": "", "entry_id": "i1"}


@pytest.mark.parametrize(
    ("codes", "code", "verdict"),
    [
        (["MAX_POSITIONS"], 0, "pass"),  # the owner's limit: explained
        (["MAX_POSITIONS", "LATCH_DAY"], 0, "pass"),  # on a build with execution #48 (below)
        (["NOT_ARMED"], 1, "fail"),  # bare NOT_ARMED inside the journal's paper arming: a refused restore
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
    monkeypatch.setattr(armed_job, "LATCH_BUILDS", frozenset({"exec-48"}))
    stage(tmp_path / "in", orders=refused(codes), cplan=REFUSED_PLAN)
    assert go(tmp_path, root, all_pass, monkeypatch) == code
    doc = result(tmp_path)
    assert doc["verdict"] == verdict
    assert len(doc["refusals"]) == 1  # every refusal is listed by its codes, explained or not


def test_not_armed_under_env_live(tmp_path: Path, repo_root: Path) -> None:
    root = registry(tmp_path, repo_root)
    stage(tmp_path / "in", control=[{**ARM, "env": "live"}])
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
    assert go(tmp_path, repo_root) == 2  # the real registry: QD-EXP-0004 PROPOSED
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
        ("exec-48", frozenset({"exec-48"}), 0),  # a build with #48: a latch is the owner's rule
        ("exec-old", frozenset({"exec-48"}), 1),  # a build without it: an unreadable latch looks the same
        (None, frozenset({"exec-48"}), 1),  # execution's version not staged
        ("exec-48", frozenset(), 1),  # #48's merge commit not yet known (today)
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
    orders = [{"event": "fill", "seq": 3, "intent_id": "i1", "broker_filled_at": "2026-12-23T15:04:30Z"}]
    stage(tmp_path / "in", orders=orders)  # the exit leg i2 has no fill journaled; the plan's exit_at would match
    assert go(tmp_path, root, all_pass, monkeypatch) == 3
    assert [r["status"] for r in result(tmp_path)["runs"]] == ["unknown"]


FLATTEN = {
    **KEY,
    "trade_id": "2026-12-23-O-1",
    "state": "closed",
    "filled": True,
    "exit_reason": "flatten",
    "exit_at": "2026-12-23T14:45:05-05:00",
    "entry_id": "i1",
    "exit_ids": ["i2"],
    "protect_id": "",
}
FLAT_ORDERS = [
    {"event": "fill", "seq": 3, "intent_id": "i1", "broker_filled_at": "2026-12-23T15:04:30Z"},
    {"event": "fill", "seq": 9, "intent_id": "i2", "broker_filled_at": "2026-12-23T19:45:05Z"},
]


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
