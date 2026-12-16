"""The owner's fetch list for the options clone's replay sessions, from production-shaped journal rows."""

from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from scripts import replay_fetch_list as f

ROOT = Path(__file__).resolve().parents[1]
NY_OFFSET = "-05:00"


def journal(raw: Path, rows: list[dict[str, Any]]) -> None:
    p = raw / "data" / "live" / "options_journal.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def names_row(day: str, names: list[str], source: dict[str, str]) -> dict[str, Any]:
    return {
        "ts": f"{day} 09:05:00{NY_OFFSET}",  # production's pandas-style stamp, with a space
        "event": "names",
        "session": day,
        "names": names,
        "expiries": dict.fromkeys(names, day),
        "level_source": source,
    }


def raw_with_two_sessions(tmp_path: Path, *, edition_on_first: bool = True) -> Path:
    raw = tmp_path / "raw"
    journal(
        raw,
        [
            {"ts": f"2026-11-19 09:00:00{NY_OFFSET}", "event": "armed", "session": "2026-11-19"},
            names_row("2026-11-19", ["QRS", "XYZ", "SPY"], {"XYZ": "edition", "QRS": "tape", "SPY": "edition"}),
            {"ts": f"2026-11-20 09:00:00{NY_OFFSET}", "event": "armed", "session": "2026-11-20"},
            names_row("2026-11-20", ["XYZ"], {"XYZ": "tape"}),
        ],
    )
    if edition_on_first:
        (raw / "editions").mkdir(parents=True)
        (raw / "editions" / "2026-11-19.json").write_text("[]", encoding="utf-8")
    return raw


def test_lists_bars_for_every_name_plus_spy_and_daily_for_tape_names(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    raw = raw_with_two_sessions(tmp_path)
    assert f.main(["--raw", str(raw), "--session", "2026-11-19", "--session", "2026-11-20"]) == 0
    doc = json.loads((raw / "fetch-list.json").read_text())["sessions"]
    first = doc["2026-11-19"]
    assert first["bars"] == ["QRS", "XYZ", "SPY"]  # SPY once, last, even when it is a name
    assert first["daily"] == ["QRS"]  # only the name production built from its own daily bars
    assert first["edition_copy"] is True
    assert (first["daily_start"], first["daily_end"]) == (
        "2025-09-25",
        "2026-11-18",
    )  # 420 days back, to the day before
    second = doc["2026-11-20"]
    assert second["bars"] == ["XYZ", "SPY"]
    assert second["daily"] == ["XYZ"]  # a `tape` name: the helper marks it, with or without an edition copy
    assert second["edition_copy"] is False
    printed = capsys.readouterr().out
    assert "XYZ" not in printed and "QRS" not in printed and "SPY" not in printed
    lines = [json.loads(line) for line in printed.splitlines()]
    assert [(r["event"], r["bars"], r["daily"]) for r in lines] == [("session_listed", 3, 1), ("session_listed", 2, 1)]


def test_a_session_without_rows_or_names_is_reported_and_fails_the_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    raw = tmp_path / "raw"
    journal(raw, [{"ts": f"2026-11-23 09:00:00{NY_OFFSET}", "event": "armed", "session": "2026-11-23"}])
    out = tmp_path / "list.json"
    args = ["--raw", str(raw), "--session", "2026-11-23", "--session", "2026-11-24", "--out", str(out)]
    assert f.main(args) == 1
    codes = [json.loads(line)["code"] for line in capsys.readouterr().out.splitlines()]
    assert codes == ["no_names_row", "no_journal_rows"]
    assert json.loads(out.read_text()) == {"sessions": {}}


def test_usage_errors_exit_2(tmp_path: Path) -> None:
    assert f.main(["--raw", str(tmp_path)]) == 2
    assert f.main(["--raw", str(tmp_path), "--session", "not-a-date"]) == 2


def test_runs_as_a_script_with_an_isolated_interpreter_and_a_bare_environment(tmp_path: Path) -> None:
    raw = raw_with_two_sessions(tmp_path, edition_on_first=False)
    done = subprocess.run(
        [
            sys.executable,
            "-I",
            str(ROOT / "scripts" / "replay_fetch_list.py"),
            "--raw",
            str(raw),
            "--session",
            "2026-11-19",
        ],
        capture_output=True,
        text=True,
        env={"PATH": os.environ.get("PATH", "")},
        check=False,
        cwd=tmp_path,
    )
    # two `edition` names and no copy: the converter would refuse the session (edition_missing), so it is flagged now
    assert done.returncode == 1, done.stderr
    lines = [json.loads(line) for line in done.stdout.splitlines()]
    assert lines[0] == {
        "event": "session_unlisted",
        "session": "2026-11-19",
        "code": "edition_names_without_copy",
        "edition_names": 2,
    }
    assert "XYZ" not in done.stdout and "SPY" not in done.stdout
    doc = json.loads((raw / "fetch-list.json").read_text())["sessions"]["2026-11-19"]
    assert doc["daily"] == ["QRS", "SPY", "XYZ"]  # every name, so the bars are at hand if the record is amended
    assert dt.date.fromisoformat(doc["daily_start"]) == dt.date(2026, 11, 19) - dt.timedelta(days=420)
