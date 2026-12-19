"""D-032: paper rows never feed a live evidence gate, and the vendored v0.4.0 schemas read paper documents."""

from __future__ import annotations

import json
from importlib import resources
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from quantdesk_research.accounts import LIVE_ACCOUNT_REFS, NotLiveEvidence, is_live
from quantdesk_research.jobs.cli import main as job_main
from quantdesk_research.tca import EventError, normalise
from tests.builders import core_event, core_intent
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
