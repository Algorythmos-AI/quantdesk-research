"""D-032: paper rows never feed a live evidence gate, and the vendored v0.4.0 schemas read paper documents."""

from __future__ import annotations

import json
import re
import shutil
from importlib import resources
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from quantdesk_research.accounts import LIVE_ACCOUNT_REFS, NotLiveEvidence, is_live
from quantdesk_research.jobs.cli import main as job_main
from quantdesk_research.tca import EventError, normalise
from tests.builders import core_event, core_intent
from tests.test_armed_job import not_accepted_yet
from tests.test_reports_jobs import NOW, write_jsonl


def _schema(name: str) -> Draft202012Validator:
    text = resources.files("quantdesk_research").joinpath(f"schemas/core/{name}.schema.json").read_text("utf-8")
    return Draft202012Validator(json.loads(text))


def rows(ref: str, n: int = 1) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    it = {**core_intent(n), "account_ref": ref}
    evs = [
        {**core_event(it, 1, "sent"), "account_ref": ref},
        {**core_event(it, 2, "fill", 2, qty=10, avg=10.02), "account_ref": ref},
    ]
    return evs, [it]


def test_only_a_listed_live_ref_with_no_other_env_is_live() -> None:
    assert frozenset({"live-main"}) == LIVE_ACCOUNT_REFS
    assert is_live({"account_ref": "live-main"}) and is_live({"account_ref": "live-main", "env": "live"})
    assert not is_live({"account_ref": "paper-main"})
    assert not is_live({"account_ref": "live-main", "env": "paper"})
    assert not is_live({"account_ref": "acct-x"}) and not is_live({}) and not is_live({"account_ref": None})


def test_tca_refuses_paper_rows_valid_as_they_are() -> None:
    evs, its = rows("paper-main")
    assert _schema("order_event").is_valid(evs[0]) and _schema("intent").is_valid(its[0])
    with pytest.raises(NotLiveEvidence):
        normalise(evs, its)
    live_evs, live_its = rows("live-main")
    assert len(normalise(live_evs, live_its)[0]) == 2


def test_tca_refuses_a_day_that_mixes_accounts_or_an_event_and_intent_that_disagree() -> None:
    live_evs, live_its = rows("live-main", 1)
    paper_evs, paper_its = rows("paper-main", 2)
    with pytest.raises(EventError, match="account_ref"):
        normalise(live_evs + paper_evs, live_its + paper_its)
    with pytest.raises(EventError, match="account_ref"):
        normalise([{**e, "account_ref": "paper-main"} for e in live_evs], live_its)


def test_the_tca_job_writes_no_live_report_from_a_paper_day(
    tmp_path: Path, repo_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data, out = tmp_path / "data", tmp_path / "out"
    for eng in ("gap_hunter", "options_clone"):
        it = {**core_intent(1, eng), "account_ref": "paper-main"}
        evs = [{**core_event(it, 1, "sent"), "account_ref": "paper-main"}]
        write_jsonl(data / f"events/{eng}/2026-11-20.jsonl", evs)
        write_jsonl(data / f"intents/{eng}/2026-11-20.jsonl", [it])
    argv = ["--data", str(data), "--out", str(out), "--root", str(repo_root), "tca", "--date", "2026-11-20"]
    assert job_main(argv, now=NOW) == 3  # no live input: never a quiet live day with no orders
    assert not (out / "tca").exists()
    lines = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert {x["event"] for x in lines} == {"not_live_evidence"}
    assert "paper-main" not in json.dumps(lines)


def test_the_vendored_v040_schemas_take_a_paper_arm_and_a_snapshot_at_2_only_with_env() -> None:
    arm = {
        "schema": "quantdesk/control@1",
        "type": "arm",
        "account_ref": "paper-main",
        "env": "paper",
        "budgets": [{"engine": "options_clone", "usd": 1}],
        "per_trade_max_loss_usd": 1,
        "per_day_max_loss_usd": 1,
        "per_week_max_loss_usd": 1,
        "max_positions": 1,
        "max_gross_usd": 1,
        "issued_at": "2026-12-23T14:00:00Z",
        "expires_at": "2026-12-23T21:30:00Z",
        "actor": "owner",
    }
    control = _schema("control")
    assert control.is_valid(arm) and control.is_valid({**arm, "env": "live"})
    assert not control.is_valid({**arm, "env": "demo"}) and not control.is_valid(
        {k: v for k, v in arm.items() if k != "env"}
    )
    v2: Any = _schema("snapshot").schema
    v1: Any = _schema("snapshot_v1").schema
    assert v2["properties"]["schema"] == {"const": "quantdesk/snapshot@2"}
    assert "env" in v2["required"] and v2["properties"]["env"] == {"enum": ["live", "paper"]}
    assert v1["properties"]["schema"] == {"const": "quantdesk/snapshot@1"} and "env" not in v1["properties"]


def put_drift(data: Path, day: str, env: str | None) -> None:
    for eng in ("gap_hunter", "options_clone"):
        row: dict[str, Any] = {"day": day, "key": "k1", "decision": "skip", "execution_code": "blocking_quote_check"}
        if env is not None:
            row["env"] = env
        write_jsonl(data / f"decisions/live/{eng}/{day}.jsonl", [row])
        write_jsonl(data / f"decisions/paper/{eng}/{day}.jsonl", [{"day": day, "key": "k1", "decision": "enter"}])


def put_tca_day(data: Path, day: str, ref: str) -> None:
    for eng in ("gap_hunter", "options_clone"):
        it = {**core_intent(1, eng), "account_ref": ref}
        write_jsonl(data / f"events/{eng}/{day}.jsonl", [{**core_event(it, 1, "sent"), "account_ref": ref}])
        write_jsonl(data / f"intents/{eng}/{day}.jsonl", [it])


def put_trades(data: Path, day: str) -> None:
    row = {
        "trade_id": "t1",
        "day": day,
        "side": "long",
        "qty": "1",
        "entry_decision": "10",
        "entry_fill": "10",
        "exit_decision": "11",
        "exit_fill": "11",
        "fees": "0",
    }
    for eng in ("gap_hunter", "options_clone"):
        write_jsonl(data / f"trades/{eng}/{day}.jsonl", [row])


def job(data: Path, out: Path, root: Path, kind: str, day: str) -> int:
    return job_main(["--data", str(data), "--out", str(out), "--root", str(root), kind, "--date", day], now=NOW)


def with_live_from(tmp_path: Path, repo_root: Path, value: str) -> Path:
    root = tmp_path / "root"
    shutil.copytree(repo_root / "registry", root / "registry")
    p = root / "registry" / "records" / "experiments" / "QD-EXP-0004.md"
    p.write_text(p.read_text().replace("live_from: null", f"live_from: {value}", 1))
    return not_accepted_yet(root)  # QD-EXP-0004 ends the window until QD-EXP-0005 is accepted


@pytest.mark.parametrize("kind", ["tca", "drift", "attribution"])
def test_a_day_in_the_paper_window_is_never_live_evidence_whatever_its_labels(
    tmp_path: Path, repo_root: Path, capsys: pytest.CaptureFixture[str], kind: str
) -> None:
    """The paper account could be named live-main and a row could say env live: from QD-EXP-0004's first session
    (2026-12-23) until live_from, a day is rehearsal evidence by its date alone."""
    data, out = tmp_path / "data", tmp_path / "out"
    day = "2026-12-23"
    put_tca_day(data, day, "live-main")
    put_drift(data, day, "live")
    put_trades(data, day)
    assert job(data, out, repo_root, kind, day) == 3
    assert not (out / kind).exists()
    assert {json.loads(x)["event"] for x in capsys.readouterr().out.splitlines()} == {"not_live_evidence"}
    assert job(data, out, repo_root, kind, "2027-03-01") == 3  # live_from null: the window is open-ended


@pytest.mark.parametrize("kind", ["tca", "drift", "attribution"])
def test_days_before_the_window_and_from_live_from_are_read(tmp_path: Path, repo_root: Path, kind: str) -> None:
    data, out = tmp_path / "data", tmp_path / "out"
    root = with_live_from(tmp_path, repo_root, '"2027-01-11"')
    for day in ("2026-12-22", "2027-01-11"):
        put_tca_day(data, day, "live-main")
        put_drift(data, day, None)  # nothing writes env on decision rows: a live day is read without it
        put_trades(data, day)
        assert job(data, out, root, kind, day) == 0
    put_tca_day(data, "2027-01-08", "live-main")
    put_drift(data, "2027-01-08", None)
    put_trades(data, "2027-01-08")
    assert job(data, out, root, kind, "2027-01-08") == 3  # the day before live_from is still paper


def test_tca_keeps_the_account_ref_guard_outside_the_window(tmp_path: Path, repo_root: Path) -> None:
    data, out = tmp_path / "data", tmp_path / "out"
    put_tca_day(data, "2026-12-22", "paper-main")
    assert job(data, out, repo_root, "tca", "2026-12-22") == 3


def test_a_registry_with_no_readable_window_refuses(tmp_path: Path, repo_root: Path) -> None:
    data, out = tmp_path / "data", tmp_path / "out"
    put_tca_day(data, "2026-12-22", "live-main")
    root = tmp_path / "root"
    shutil.copytree(repo_root / "registry", root / "registry")
    p = root / "registry" / "records" / "experiments" / "QD-EXP-0004.md"
    p.write_text(p.read_text().replace('first_session: "2026-12-23"', 'first_session: "someday"', 1))
    old = root / "registry" / "records" / "experiments" / "QD-EXP-0003.md"  # neither record names a start
    old.write_text(re.sub(r"(?m)^superseded_from: .*$", "superseded_from: null", old.read_text(), count=1))
    assert job(data, out, root, "tca", "2026-12-22") == 4


@pytest.mark.parametrize("value", ['"2026-12-23"', '"2026-12-01"'])
@pytest.mark.parametrize("kind", ["tca", "drift", "attribution"])
def test_a_live_from_on_or_before_the_first_session_refuses_every_job(
    tmp_path: Path, repo_root: Path, value: str, kind: str
) -> None:
    """A live_from that would shut or invert the window is refused at load (exit 4), never read as a window."""
    data, out = tmp_path / "data", tmp_path / "out"
    put_tca_day(data, "2026-12-22", "live-main")
    root = with_live_from(tmp_path, repo_root, value)
    assert job(data, out, root, kind, "2026-12-22") == 4


def test_the_paper_window_from_the_records() -> None:
    from types import SimpleNamespace

    from quantdesk_research.accounts import paper_window

    r3 = SimpleNamespace(id="QD-EXP-0003", meta={"superseded_from": "2026-12-22"})
    r4 = SimpleNamespace(id="QD-EXP-0004", meta={"first_session": "2026-12-23", "live_from": None})
    w = paper_window([r3, r4])
    assert w is not None and str(w.start) == "2026-12-22" and w.end is None
    r4b = SimpleNamespace(id="QD-EXP-0004", meta={"first_session": "2026-12-23", "live_from": "2027-01-11"})
    w2 = paper_window([SimpleNamespace(id="QD-EXP-0003", meta={"superseded_from": None}), r4b])
    assert w2 is not None and (str(w2.start), str(w2.end)) == ("2026-12-23", "2027-01-11")
    assert paper_window([]) is None  # no start: unreadable
    assert paper_window([r3, SimpleNamespace(id="QD-EXP-0004", meta={"first_session": "2026-12-23"})]) is None
    assert paper_window([r3, SimpleNamespace(id="QD-EXP-0004", meta={**r4.meta, "live_from": "soon"})]) is None


# ---- QD-EXP-0005, once accepted, says when the window ends --------------------------------------------------------------


def window_of(status: str, live_from: object = None, older: object = None, **drop: bool) -> object:
    from types import SimpleNamespace

    from quantdesk_research.accounts import paper_window

    meta = {} if drop.get("no_key") else {"live_from": live_from}
    records = [
        SimpleNamespace(id="QD-EXP-0003", meta={"superseded_from": "2026-12-24"}),
        SimpleNamespace(id="QD-EXP-0004", meta={"first_session": "2026-12-23", "live_from": older}),
        SimpleNamespace(id="QD-EXP-0005", status=status, meta={"first_session": "2026-12-28", **meta}),
    ]
    w = paper_window(records)
    return None if w is None else (str(w.start), None if w.end is None else str(w.end))


def test_an_accepted_qd_exp_0005_ends_the_paper_window_and_never_moves_its_start() -> None:
    assert window_of("ACCEPTED") == ("2026-12-23", None)
    assert window_of("ACCEPTED", "2027-01-11") == ("2026-12-23", "2027-01-11")


def test_a_proposed_qd_exp_0005_never_ends_or_shortens_the_paper_window() -> None:
    """What only the owner may accept changes nothing before he has."""
    assert window_of("PROPOSED", "2027-01-11") == ("2026-12-23", None)
    assert window_of("PROPOSED", "soon") == ("2026-12-23", None)
    assert window_of("PROPOSED", older="2027-02-01") == ("2026-12-23", "2027-02-01")


def test_an_end_that_cannot_be_read_or_is_told_twice_is_no_window() -> None:
    assert window_of("ACCEPTED", "soon") is None
    assert window_of("ACCEPTED", "2026-12-28") is None  # on its own first session
    assert window_of("ACCEPTED", no_key=True) is None
    assert window_of("ACCEPTED", None, "2027-01-11") is None  # the older record alone cannot end it any more
    assert window_of("ACCEPTED", "2027-01-18", "2027-01-11") is None
    assert window_of("ACCEPTED", "2027-01-11", "2027-01-11") == ("2026-12-23", "2027-01-11")
