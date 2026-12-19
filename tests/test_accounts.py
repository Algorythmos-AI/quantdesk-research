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


def put_drift(data: Path, day: str, env: str | None) -> None:
    for eng in ("gap_hunter", "options_clone"):
        row: dict[str, Any] = {"day": day, "key": "k1", "decision": "skip", "execution_code": "blocking_quote_check"}
        if env is not None:
            row["env"] = env
        write_jsonl(data / f"decisions/live/{eng}/{day}.jsonl", [row])
        write_jsonl(data / f"decisions/paper/{eng}/{day}.jsonl", [{"day": day, "key": "k1", "decision": "enter"}])


def drift(data: Path, out: Path, root: Path, day: str) -> int:
    return job_main(["--data", str(data), "--out", str(out), "--root", str(root), "drift", "--date", day], now=NOW)


@pytest.mark.parametrize("env", [None, "paper"])
def test_drift_refuses_decisions_live_of_the_paper_period_unless_each_row_says_env_live(
    tmp_path: Path, repo_root: Path, capsys: pytest.CaptureFixture[str], env: str | None
) -> None:
    """From QD-EXP-0004's first session (2026-12-23; QD-EXP-0003's superseded_from when earlier) the clone trades on
    the paper account: its decisions are rehearsal evidence, so `decisions/live` rows without `env: live` are refused."""
    data, out = tmp_path / "data", tmp_path / "out"
    put_drift(data, "2026-12-23", env)
    assert drift(data, out, repo_root, "2026-12-23") == 3
    assert not (out / "drift").exists()
    assert {json.loads(x)["event"] for x in capsys.readouterr().out.splitlines()} == {"not_live_evidence"}


def test_drift_reads_decisions_live_of_the_paper_period_only_when_every_row_says_env_live(
    tmp_path: Path, repo_root: Path
) -> None:
    data, out = tmp_path / "data", tmp_path / "out"
    put_drift(data, "2026-12-24", "live")
    assert drift(data, out, repo_root, "2026-12-24") == 0
    put_drift(data, "2026-12-22", None)  # before the paper period: the rows as QD-EXP-0003 wrote them
    assert drift(data, out, repo_root, "2026-12-22") == 0
    mixed = data / "decisions/live/gap_hunter/2026-12-24.jsonl"
    mixed.write_text(mixed.read_text() + json.dumps({"day": "2026-12-24", "key": "k2", "decision": "skip"}) + "\n")
    assert drift(data, out, repo_root, "2026-12-24") == 3


def test_the_paper_period_starts_at_the_earliest_of_the_records_dates_and_with_none_every_day_is_refused() -> None:
    from types import SimpleNamespace

    from quantdesk_research.accounts import paper_from

    r3 = SimpleNamespace(id="QD-EXP-0003", meta={"superseded_from": "2026-12-22"})
    r4 = SimpleNamespace(id="QD-EXP-0004", meta={"first_session": "2026-12-23"})
    assert str(paper_from([r3, r4])) == "2026-12-22"
    assert str(paper_from([SimpleNamespace(id="QD-EXP-0003", meta={"superseded_from": None}), r4])) == "2026-12-23"
    assert paper_from([]) is None
