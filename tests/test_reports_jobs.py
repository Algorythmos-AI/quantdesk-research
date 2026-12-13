from __future__ import annotations

import datetime as dt
import json
import re
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from quantdesk_research.attribution import RoundTrip, attribute
from quantdesk_research.drift import DriftDecision, compare_decisions
from quantdesk_research.jobs.cli import main as job_main
from quantdesk_research.replay import replay_engine
from quantdesk_research.reports import (
    ReportError,
    attribution_report,
    drift_report,
    dump,
    parity_report,
    schema,
    tca_report,
    validate,
    write_report,
)
from quantdesk_research.tca import analyse
from tests.builders import DAY, ReferenceEngine, core_event, core_intent, write_session
from tests.test_tca import D, ev

NOW = dt.datetime(2026, 11, 20, 22, 30, 12, 999, tzinfo=dt.UTC)
REGISTERED = {"oto_stop_leg": "x"}


def sample_tca() -> dict[str, Any]:
    events = [
        ev("submitted", decision="10", bid="9.99", ask="10.01"),
        ev("fill", secs=2, price="10.02"),
        ev("submitted", "o2"),
        ev("canceled", "o2", 5),
    ]
    return tca_report("gap_hunter", analyse(events), NOW)


def test_the_schema_itself_is_a_valid_schema_and_closed() -> None:
    Draft202012Validator.check_schema(schema())
    assert schema()["additionalProperties"] is False
    for name, d in schema()["$defs"].items():
        assert d["additionalProperties"] is False, name


def test_all_four_kinds_render_and_validate(tmp_path: Path) -> None:
    trips = [RoundTrip("t", "gap_hunter", DAY, "long", D(10), D(10), D(10), D(11), D(11))]
    live = [DriftDecision("gap_hunter", DAY, "k", "enter")]
    write_session(tmp_path)
    parity = replay_engine(tmp_path, "gap_hunter", ReferenceEngine(), REGISTERED, 1)
    docs = [
        sample_tca(),
        attribution_report("gap_hunter", attribute(trips), NOW),
        drift_report("gap_hunter", compare_decisions(live, live, REGISTERED), NOW),
        parity_report(parity, NOW),
    ]
    assert [d["kind"] for d in docs] == ["tca", "attribution", "drift", "replay_parity"]
    for d in docs:
        validate(d)
        assert json.loads(dump(d)) == d
    assert docs[3]["replay"]["verdict"] == "insufficient"  # one session is below the pre-registered 20
    assert parity.required_sessions == 20  # the report states the floor it applied, not the 1 asked for
    assert docs[0]["generated_at"] == "2026-11-20T22:30:12Z"


def test_undefined_metrics_are_null_with_a_count_never_zero() -> None:
    day = sample_tca()["days"][0]
    assert day["orders"] == 2 and day["slippage_decision_bps"] == {"n": 1, "missing": 1, "value": 20.0}
    only_cancel = tca_report("gap_hunter", analyse([ev("submitted", decision="10"), ev("canceled", secs=3)]), NOW)
    s = only_cancel["days"][0]["slippage_decision_bps"]
    assert s == {"n": 0, "missing": 1, "value": None}
    assert only_cancel["days"][0]["fill_rate_qty"] == 0.0


def test_the_schema_refuses_anything_that_is_not_a_number_or_a_code() -> None:
    base = sample_tca()
    bad: list[dict[str, Any]] = []
    d = deepcopy(base)
    d["days"][0]["symbol"] = "AAPL"
    bad.append(d)
    d = deepcopy(base)
    d["engine"] = "AAPL"
    bad.append(d)
    d = deepcopy(base)
    d["days"][0]["orders"] = -1
    bad.append(d)
    d = deepcopy(base)
    d["days"][0]["fill_rate_qty"] = 1.5
    bad.append(d)
    d = deepcopy(base)
    d["days"][0]["slippage_decision_bps"]["value"] = "NaN"
    bad.append(d)
    d = deepcopy(base)
    d["extra"] = 1
    bad.append(d)
    d = deepcopy(base)
    d["generated_at"] = "2026-11-20 22:30"
    bad.append(d)
    d = deepcopy(base)
    del d["producer"]
    bad.append(d)
    for doc in bad:
        with pytest.raises(ReportError):
            validate(doc)


def test_pr637_no_symbol_or_free_text_can_enter_a_drift_or_parity_report() -> None:
    live = [DriftDecision("gap_hunter", DAY, "k", "enter")]
    paper = [DriftDecision("gap_hunter", DAY, "k", "SKIP_AAPL")]
    with pytest.raises(ReportError):  # an uppercase decision code is not a code
        drift_report("gap_hunter", compare_decisions(live, paper, REGISTERED), NOW)
    doc = drift_report("gap_hunter", compare_decisions(live, live, REGISTERED), NOW)
    doc["days"][0]["transitions"] = {"AAPL": 1}
    with pytest.raises(ReportError):
        validate(doc)


def test_nan_cannot_be_written(tmp_path: Path) -> None:
    doc = sample_tca()
    doc["days"][0]["fees"] = float("nan")
    with pytest.raises(ReportError):
        write_report(tmp_path / "x.json", doc)
    assert not list(tmp_path.iterdir())


def test_a_report_is_written_atomically_and_validated(tmp_path: Path) -> None:
    out = tmp_path / "a" / "b.json"
    write_report(out, sample_tca())
    assert json.loads(out.read_text())["kind"] == "tca" and not list(out.parent.glob("*.tmp"))


# ---------------------------------------------------------------- jobs
def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))


def event_rows(n: int = 1, engine: str = "gap_hunter") -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    it = core_intent(n, engine)
    evs = [core_event(it, 1, "sent"), core_event(it, 2, "fill", 2, qty=10, avg=10.02)]
    return evs, [it]


def put_tca(data: Path, engine: str, n: int = 1) -> None:
    evs, its = event_rows(n, engine)
    write_jsonl(data / f"events/{engine}/2026-11-20.jsonl", evs)
    write_jsonl(data / f"intents/{engine}/2026-11-20.jsonl", its)


def test_tca_job_writes_one_report_per_engine_and_exits_3_when_an_input_is_missing(
    tmp_path: Path, repo_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data, out = tmp_path / "data", tmp_path / "out"
    put_tca(data, "gap_hunter")
    argv = ["--data", str(data), "--out", str(out), "--root", str(repo_root), "tca", "--date", "2026-11-20"]
    assert job_main(argv, now=NOW) == 3  # options_clone has no file: a missing input is never a quiet success
    doc = json.loads((out / "tca/gap_hunter/2026-11-20.json").read_text())
    assert doc["days"][0]["orders"] == 1
    assert not (out / "tca/options_clone").exists()
    lines = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert {x["event"] for x in lines} == {"report_written", "input_missing"}
    assert "XXX" not in json.dumps(lines)
    put_tca(data, "options_clone", 2)
    assert job_main(argv, now=NOW) == 0


def test_pr724_an_unreadable_input_exits_4_and_a_bad_command_exits_2(tmp_path: Path, repo_root: Path) -> None:
    data, out = tmp_path / "data", tmp_path / "out"
    for eng in ("gap_hunter", "options_clone"):
        (data / "events" / eng).mkdir(parents=True)
        (data / "intents" / eng).mkdir(parents=True)
        (data / "intents" / eng / "2026-11-20.jsonl").write_text("{}\n")
        (data / "events" / eng / "2026-11-20.jsonl").write_text("{not json\n")
    base = ["--data", str(data), "--out", str(out), "--root", str(repo_root)]
    assert job_main([*base, "tca", "--date", "2026-11-20"], now=NOW) == 4
    assert job_main([*base, "nonsense"], now=NOW) == 2
    assert job_main([*base, "tca", "--date", "yesterday"], now=NOW) == 2


def test_pr724_a_missing_or_broken_decision_record_stops_the_job(tmp_path: Path, repo_root: Path) -> None:
    empty = tmp_path / "root"
    (empty / "registry/records/decisions").mkdir(parents=True)
    argv = [
        "--data",
        str(tmp_path),
        "--out",
        str(tmp_path / "o"),
        "--root",
        str(empty),
        "drift",
        "--date",
        "2026-11-20",
    ]
    assert job_main(argv, now=NOW) == 4


def test_drift_job_uses_the_registered_codes_of_the_decision_record(tmp_path: Path, repo_root: Path) -> None:
    data, out = tmp_path / "data", tmp_path / "out"
    for eng in ("gap_hunter", "options_clone"):
        write_jsonl(
            data / f"decisions/live/{eng}/2026-11-20.jsonl",
            [
                {
                    "day": "2026-11-20",
                    "key": "k1",
                    "decision": "skip",
                    "execution_code": "blocking_quote_check",
                },
                {"day": "2026-11-20", "key": "k2", "decision": "skip", "execution_code": "invented"},
            ],
        )
        write_jsonl(
            data / f"decisions/paper/{eng}/2026-11-20.jsonl",
            [
                {"day": "2026-11-20", "key": "k1", "decision": "enter"},
                {"day": "2026-11-20", "key": "k2", "decision": "enter"},
            ],
        )
    assert (
        job_main(
            [
                "--data",
                str(data),
                "--out",
                str(out),
                "--root",
                str(repo_root),
                "drift",
                "--date",
                "2026-11-20",
            ],
            now=NOW,
        )
        == 0
    )
    d = json.loads((out / "drift/gap_hunter/2026-11-20.json").read_text())["days"][0]
    assert (d["explained"], d["unexplained"]) == (1, 1) and d["explained_by"] == {"blocking_quote_check": 1}


def test_attribution_job(tmp_path: Path, repo_root: Path) -> None:
    data, out = tmp_path / "data", tmp_path / "out"
    row = {
        "trade_id": "t1",
        "day": "2026-11-20",
        "side": "long",
        "qty": "10",
        "entry_decision": "10",
        "entry_fill": "10",
        "exit_decision": "11",
        "exit_fill": "11",
        "fees": "1",
    }
    for eng in ("gap_hunter", "options_clone"):
        write_jsonl(data / f"trades/{eng}/2026-11-20.jsonl", [row])
    assert (
        job_main(
            [
                "--data",
                str(data),
                "--out",
                str(out),
                "--root",
                str(repo_root),
                "attribution",
                "--date",
                "2026-11-20",
            ],
            now=NOW,
        )
        == 0
    )
    assert json.loads((out / "attribution/gap_hunter/2026-11-20.json").read_text())["days"][0]["net"] == 9.0


def test_replay_job_exit_code_follows_the_verdict(tmp_path: Path, repo_root: Path) -> None:
    root = tmp_path / "replays"
    write_session(root)
    out = tmp_path / "out"
    base = [
        "--data",
        str(root),
        "--out",
        str(out),
        "--root",
        str(repo_root),
        "replay",
        "--engine",
        "gap_hunter",
    ]
    # one recorded session against the pre-registered 20: run and reported, never a pass
    assert job_main([*base, "--decider", "tests.builders:ReferenceEngine"], now=NOW) == 1
    assert re.search(r"replay_parity", str(next(out.rglob("*.json"))))
    # QD-EXP-0001/0002 fix 20 sessions in advance: a smaller requirement is refused, not run
    assert job_main([*base, "--decider", "tests.builders:ReferenceEngine", "--required-sessions", "1"], now=NOW) == 2
    assert job_main([*base, "--decider", "tests.builders:ReferenceEngine", "--required-sessions", "21"], now=NOW) == 1
    assert job_main([*base, "--decider", "nope.nothing:Thing"], now=NOW) == 2
