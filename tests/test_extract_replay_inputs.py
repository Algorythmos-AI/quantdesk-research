"""The converter turns production-shaped files into sessions the harness loader accepts, and refuses what it cannot
map. Every row here is synthetic; the shapes follow the production writers the extraction document describes."""

from __future__ import annotations

import datetime as dt
import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from scripts import extract_replay_inputs as x

from quantdesk_research.replay import load_session
from quantdesk_research.replay.loader import load_reference

DAY = dt.date(2026, 11, 25)
NEXT = dt.date(2026, 11, 27)
TRIAL = "T-ROT"  # the journal's trial id, mapped on the command line; never a production id in this repo


def ny(day: dt.date, hhmm: str) -> str:
    h, m = (int(v) for v in hhmm.split(":"))
    return dt.datetime.combine(day, dt.time(h, m), x.NY).astimezone(dt.UTC).isoformat()


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, default=str) + "\n" for r in rows), encoding="utf-8")


def calendar(tmp_path: Path) -> Path:
    doc = {
        "sessions": ["2026-11-24", "2026-11-25", "2026-11-27", "2026-11-28", "2026-12-01", "2026-12-05"],
        "half_days": [{"date": "2026-11-28", "close_et": "13:00"}],
    }
    p = tmp_path / "market-calendar.json"
    p.write_text(json.dumps(doc), encoding="utf-8")
    return p


def alpaca_bars(path: Path, symbol: str, day: dt.date, times: list[str]) -> None:
    rows = [{"t": ny(day, t), "o": 10.0, "h": 10.5, "l": 9.9, "c": 10.2, "v": 1000, "n": 5, "vw": 10.1} for t in times]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"bars": {symbol: rows}, "next_page_token": None}), encoding="utf-8")


# ---- Gap Hunter --------------------------------------------------------------------------------------------------
def gap_raw(tmp_path: Path, day: dt.date = DAY, *, pool: bool = True, quotes: bool = True) -> Path:
    raw = tmp_path / "raw"
    other_day = "2026-11-24"
    journal: list[dict[str, Any]] = [
        {
            "ts": ny(day, "09:20"),
            "event": "armed",
            "day": day.isoformat(),
            "trial": TRIAL,
            "stock_feed": "sip",
            "virtual": {"equity": 2000.0, "cash": 2000.0},
            "flatten": "15:50",
        },
        {
            "ts": ny(day, "09:30"),
            "event": "gap_names",
            "day": day.isoformat(),
            "trial": TRIAL,
            "names": [[1, "AAA"], [2, "BBB"]],
            "no_context": [],
        },
        {
            "ts": ny(day, "09:36"),
            "event": "signal_blocked",
            "day": day.isoformat(),
            "symbol": "AAA",
            "trial": TRIAL,
            "code": "e1",
            "rank": 1,
            "signal_t": f"{day.isoformat()} 14:35:00+00:00",
            "nbbo": [10.1, 10.2],
            "quote_age_s": 0.4,
            "trigger": 10.25,
            "stop": 9.9,
            "blockers": ["spread:wide", "age"],
            "detail": ["x"],
        },
        {
            "ts": ny(day, "09:36"),
            "event": "signal_blocked",
            "day": day.isoformat(),
            "symbol": "AAA",
            "trial": TRIAL,
            "code": "e1",
            "rank": 1,
            "signal_t": f"{day.isoformat()} 14:35:00+00:00",
            "nbbo": [10.1, 10.2],
            "quote_age_s": 0.4,
            "trigger": 10.25,
            "stop": 9.9,
            "blockers": ["spread:wide"],
            "detail": ["again"],
        },
        {
            "ts": ny(day, "09:41"),
            "event": "entry_placed",
            "day": day.isoformat(),
            "symbol": "BBB",
            "trial": TRIAL,
            "code": "e2",
            "rank": 2,
            "signal_t": f"{day.isoformat()} 14:40:00+00:00",
            "nbbo": [20.0, 20.05],
            "quote_age_s": 0.2,
            "trigger": 20.1,
            "stop": 19.5,
            "blockers": [],
            "detail": ["placed"],
            "limit": 20.12,
        },
        {
            "ts": ny(day, "09:45"),
            "event": "entry_not_placed",
            "day": day.isoformat(),
            "symbol": "AAA",
            "trial": "T-OTHER",
            "code": "e1",
            "signal_t": f"{day.isoformat()} 14:44:00+00:00",
            "nbbo": None,
            "quote_age_s": None,
            "trigger": 10.3,
            "stop": 9.9,
            "blockers": [],
            "detail": ["other trial"],
        },
        {
            "ts": ny(day, "10:02"),
            "event": "entry_not_placed",
            "day": day.isoformat(),
            "symbol": "CCC",
            "trial": TRIAL,
            "code": "m1",
            "signal_t": f"{day.isoformat()} 15:01:00+00:00",
            "last": 5.0,
            "detail": ["momentum rule"],
        },
        {"ts": ny(day, "16:00"), "event": "gap_day_done", "day": day.isoformat(), "trial": TRIAL},
        {"ts": f"{other_day}T14:20:00+00:00", "event": "armed", "day": other_day, "trial": TRIAL, "stock_feed": "sip"},
    ]
    write_jsonl(raw / "data" / "live" / "smallcap_journal.jsonl", journal)
    if pool:
        table = pa.table(
            {
                "date": [day, day],
                "symbol": ["AAA", "BBB"],
                "price_0925": [10.0, 20.0],
                "gap_pct": [0.31, float("nan")],
                "pm_volume": [120000, 90000],
                "catalyst_kind": ["news", None],
            }
        )
        (raw / "data" / "candidates_live").mkdir(parents=True)
        pq.write_table(table, raw / "data" / "candidates_live" / f"{day.isoformat()}.parquet")
        t0 = dt.datetime.combine(day, dt.time(9, 0), x.NY).astimezone(dt.UTC)
        bars = pa.table(
            {
                "symbol": ["AAA", "AAA"],
                "t": [t0, t0 + dt.timedelta(minutes=1)],
                "o": [9.8, 9.9],
                "h": [9.9, 10.0],
                "l": [9.7, 9.8],
                "c": [9.9, 10.0],
                "v": [500, 600],
            }
        )
        (raw / "data" / "pm_bars_live").mkdir(parents=True)
        pq.write_table(bars, raw / "data" / "pm_bars_live" / f"{day.isoformat()}.parquet")
    for sym in ("AAA", "BBB"):
        alpaca_bars(raw / "fetched" / day.isoformat() / "bars" / f"{sym}.json", sym, day, ["09:30", "09:31", "09:32"])
    if quotes:
        qrows = [
            {"t": ny(day, "09:34"), "bp": 10.1, "ap": 10.2, "bs": 3, "as": 2, "c": ["R"], "z": "A"},
            {"t": ny(day, "09:33"), "bp": 10.0, "ap": 10.1, "bs": 1, "as": 1},
            {"t": "2026-11-26T02:00:00+00:00", "bp": 1.0, "ap": 1.1, "bs": 1, "as": 1},  # 21:00 NY: after the window
        ]
        qpath = raw / "fetched" / day.isoformat() / "quotes" / "AAA.json"
        qpath.parent.mkdir(parents=True)
        qpath.write_text(json.dumps({"quotes": {"AAA": qrows}}), encoding="utf-8")
    return raw


def funnel(tmp_path: Path) -> Path:
    p = tmp_path / "funnel.yaml"
    p.write_text("floors:\n  gap_pct: 0.2\nweights:\n  rvol: 1\n", encoding="utf-8")
    return p


def run(args: list[str]) -> int:
    return x.main(args)


def test_gap_hunter_session_loads_through_the_harness(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    raw = gap_raw(tmp_path)
    out = tmp_path / "inputs"
    rc = run(
        [
            "gap_hunter",
            "--raw",
            str(raw),
            "--out",
            str(out),
            "--cut-date",
            "2026-12-05",
            "--calendar",
            str(calendar(tmp_path)),
            "--bars-feed",
            "sip",
            "--session",
            DAY.isoformat(),
            "--trial",
            f"{TRIAL}=rotation",
            "--funnel",
            str(funnel(tmp_path)),
        ]
    )
    assert rc == 0
    day_dir = out / "gap_hunter" / DAY.isoformat()
    inputs = load_session(day_dir)
    ref = load_reference(day_dir)

    assert inputs.plan["calendar"] == {"open": "09:30", "close": "16:00", "next_session": NEXT.isoformat()}
    assert inputs.plan["switched_on"] == ["rotation"]
    assert inputs.plan["budget_usd"] == Decimal("2000.0")
    assert inputs.plan["funnel"] == {"floors": {"gap_pct": Decimal("0.2")}, "weights": {"rvol": 1}}
    rows = inputs.plan["pool"]["rows"]
    assert [r["symbol"] for r in rows] == ["AAA", "BBB"]
    assert rows[1]["gap_pct"] is None and rows[1]["catalyst_kind"] is None  # NaN and missing become null
    assert rows[0]["date"] == DAY.isoformat()
    assert len(inputs.plan["pool"]["pm_bars"]["AAA"]) == 2
    assert set(inputs.bars) == {"AAA", "BBB"} and len(inputs.bars["AAA"]) == 3
    assert [q.bid for q in inputs.quotes["AAA"]] == [Decimal("10.0"), Decimal("10.1")]  # sorted, window kept

    assert [(c.key, c.rank) for c in ref.candidates] == [("AAA", 1), ("BBB", 2)]
    assert sorted((s.key, s.code) for s in ref.signals) == [("AAA", "e1"), ("BBB", "e2")]
    by_key = {e.key: e for e in ref.entries}
    assert by_key["AAA"].enter is False and by_key["AAA"].reason == "spread"  # the first blocker, first row wins
    assert by_key["AAA"].entry_level == Decimal("10.25") and by_key["AAA"].stop_level == Decimal("9.9")
    assert by_key["BBB"].enter is True and by_key["BBB"].reason == "placed"
    assert by_key["BBB"].at == dt.datetime(2026, 11, 25, 14, 40, tzinfo=dt.UTC)
    assert "CCC" not in by_key  # the momentum rule is not ported

    manifest = json.loads((day_dir / "manifest.json").read_text())
    assert manifest["cut_date"] == "2026-12-05" and manifest["feeds"] == {"stocks": "sip"}
    counts = manifest["extraction"]["counts"]
    assert counts["gap_rows"] == 3 and counts["repeat_rows"] == 1 and counts["rows_other_trial"] == 1
    assert counts["momentum_rows"] == 1 and counts["rows_outside_session"] == 1
    assert manifest["extraction"]["sources"]["quotes"] == "sip_fetched"
    summary = json.loads((out / "gap_hunter" / "extraction" / f"{DAY.isoformat()}.json").read_text())
    assert summary["counts"] == counts
    printed = capsys.readouterr().out
    assert "AAA" not in printed and "10.25" not in printed  # counts only


def test_gap_hunter_falls_back_to_journal_quotes_and_marks_the_source(tmp_path: Path) -> None:
    raw = gap_raw(tmp_path, quotes=False)
    out = tmp_path / "inputs"
    rc = run(
        [
            "gap_hunter",
            "--raw",
            str(raw),
            "--out",
            str(out),
            "--cut-date",
            "2026-12-05",
            "--calendar",
            str(calendar(tmp_path)),
            "--bars-feed",
            "sip",
            "--session",
            DAY.isoformat(),
            "--trial",
            f"{TRIAL}=rotation",
        ]
    )
    assert rc == 0
    day_dir = out / "gap_hunter" / DAY.isoformat()
    inputs = load_session(day_dir)
    assert set(inputs.quotes) == {"AAA", "BBB"}
    q = inputs.quotes["AAA"][0]
    assert (q.bid, q.ask, q.bid_size, q.ask_size) == (Decimal("10.1"), Decimal("10.2"), 0, 0)
    manifest = json.loads((day_dir / "manifest.json").read_text())
    assert manifest["extraction"]["sources"]["quotes"] == "journal_nbbo"
    assert manifest["extraction"]["sources"]["pool"] == "backup"
    assert "funnel" not in inputs.plan


@pytest.mark.parametrize(
    ("session", "args", "code"),
    [
        ("2026-11-26", [], "not_a_session"),
        ("2026-12-05", [], "after_cut_date"),
        ("2026-11-28", [], "half_day"),  # a half day is not a regular full session (QD-EXP-0001/0002)
        ("2026-11-24", [], "no_bars"),  # armed row only, nothing fetched
        (DAY.isoformat(), ["--trial", "T-OTHER=gap"], "trial_not_ported"),
    ],
)
def test_gap_hunter_skips_sessions_it_cannot_convert(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], session: str, args: list[str], code: str
) -> None:
    raw = gap_raw(tmp_path)
    out = tmp_path / "inputs"
    trial = args or ["--trial", f"{TRIAL}=rotation"]
    rc = run(
        [
            "gap_hunter",
            "--raw",
            str(raw),
            "--out",
            str(out),
            "--cut-date",
            "2026-12-05",
            "--calendar",
            str(calendar(tmp_path)),
            "--bars-feed",
            "sip",
            "--session",
            session,
            *trial,
        ]
    )
    assert rc == 1
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])["code"] == code
    assert not (out / "gap_hunter" / session).exists()
    assert not list((out / "gap_hunter").glob(".*")) if (out / "gap_hunter").exists() else True


def test_gap_hunter_refuses_to_overwrite_an_extracted_session(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    raw = gap_raw(tmp_path)
    out = tmp_path / "inputs"
    args = [
        "gap_hunter",
        "--raw",
        str(raw),
        "--out",
        str(out),
        "--cut-date",
        "2026-12-05",
        "--calendar",
        str(calendar(tmp_path)),
        "--bars-feed",
        "sip",
        "--session",
        DAY.isoformat(),
        "--trial",
        f"{TRIAL}=rotation",
    ]
    assert run(args) == 0
    before = (out / "gap_hunter" / DAY.isoformat() / "manifest.json").read_bytes()
    assert run(args) == 1
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])["code"] == "already_extracted"
    assert (out / "gap_hunter" / DAY.isoformat() / "manifest.json").read_bytes() == before


# ---- Options clone -----------------------------------------------------------------------------------------------
def occ(root: str, exp: dt.date, cp: str, strike: float) -> str:
    return f"{root}{exp:%y%m%d}{cp}{round(strike * 1000):08d}"


def clone_raw(
    tmp_path: Path, day: dt.date = DAY, *, marks: bool = True, tape: bool = True, edition: bool = False
) -> Path:
    raw = tmp_path / "raw"
    exp = dt.date(2026, 11, 27)
    c_call = occ("XYZ", exp, "C", 100)
    c_put = occ("XYZ", exp, "P", 95)
    far = occ("XYZ", dt.date(2026, 12, 4), "C", 100)
    journal: list[dict[str, Any]] = [
        {
            "ts": ny(day, "09:00"),
            "event": "armed",
            "session": day.isoformat(),
            "names": ["XYZ", "QRS"],
            "off": False,
            "feed": "opra",
            "stock_feed": "sip",
        },
        {
            "ts": ny(day, "09:05"),
            "event": "names",
            "session": day.isoformat(),
            "names": ["XYZ", "QRS"],
            "expiries": {"XYZ": exp.isoformat(), "QRS": day.isoformat()},
            "level_source": {"XYZ": "edition" if edition else "tape", "QRS": "tape"},
        },
        {
            "ts": ny(day, "09:30"),
            "event": "premarket",
            "session": day.isoformat(),
            "window": "04:00-09:30",
            "high_low": {"XYZ": [101.25, 98.5], "QRS": [50.5, 49.0]},  # [high, low], as production writes it
            "minutes": 330,
        },
        {"ts": ny(day, "10:02"), "event": "entry_sent", "session": day.isoformat(), "trade_id": "t1", "symbol": c_call},
    ]
    write_jsonl(raw / "data" / "live" / "options_journal.jsonl", journal)
    gates_ok = {"off": {"ok": True, "value": False}, "trend": {"ok": True, "value": 1.2}}
    decisions: list[dict[str, Any]] = [
        {"bar": "09:58", "root": "XYZ", "word": "wait", "action": "no-setup", "signals": []},
        {
            "bar": "10:00",
            "root": "XYZ",
            "word": "enter",
            "action": "entered",
            "signals": [
                {
                    "setup": "bounce",
                    "side": "call",
                    "level": "PMKL",
                    "entry": 99.0,
                    "gates": gates_ok,
                    "contract": c_call,
                    "reason": None,
                    "failed": None,
                }
            ],
        },
        {
            "bar": "10:00",
            "root": "XYZ",
            "word": "enter",
            "action": "entered",
            "signals": [  # the line again after a restart
                {
                    "setup": "bounce",
                    "side": "call",
                    "level": "PMKL",
                    "entry": 99.0,
                    "gates": gates_ok,
                    "contract": c_call,
                    "reason": None,
                    "failed": None,
                    "already": True,
                }
            ],
        },
        {
            "bar": "10:02",
            "root": "QRS",
            "word": "wait",
            "action": "signal-refused",
            "signals": [
                {
                    "setup": "break-out",
                    "side": "put",
                    "level": "PDL",
                    "entry": 49.5,
                    "gates": {"open-position": {"ok": False, "value": "XYZ"}, "room": {"ok": True, "value": 2.0}},
                    "contract": None,
                    "reason": "open-position",
                    "failed": "open-position",
                },
                {
                    "setup": "bounce",
                    "side": "call",
                    "level": "PMKH",
                    "entry": 50.6,
                    "gates": {"open-position": {"ok": False, "value": "XYZ"}},
                    "contract": None,
                    "reason": "open-position",
                    "failed": "open-position",
                },
            ],
        },
        {
            "bar": "10:04",
            "root": "QRS",
            "word": "wait",
            "action": "entry-refused",
            "signals": [
                {
                    "setup": "bounce",
                    "side": "call",
                    "level": "PMKH",
                    "entry": 50.6,
                    "gates": gates_ok,
                    "contract": c_put,
                    "reason": None,
                    "failed": None,
                }
            ],
        },
    ]
    write_jsonl(raw / "var" / "options" / "decisions" / f"{day.isoformat()}.jsonl", decisions)
    plans = raw / "var" / "options" / "plans"
    plans.mkdir(parents=True)
    (plans / f"plan_{day.isoformat()}-O-1.json").write_text(
        json.dumps(
            {
                "root": "XYZ",
                "symbol": c_call,
                "side": "call",
                "setup": "bounce",
                "level": "PMKL",
                "level_price": 98.5,
                "invalidation": 98.0,
                "next_level": 101.25,
                "limit": 1.35,
                "signal_bar": "10:00",
            }
        ),
        encoding="utf-8",
    )
    # the 10:04 entry was refused by the order route after its plan was written (the guard or gateway path)
    (plans / f"plan_{day.isoformat()}-O-2.json").write_text(
        json.dumps(
            {
                "root": "QRS",
                "symbol": c_put,
                "side": "call",
                "setup": "bounce",
                "level": "PMKH",
                "level_price": 50.4,
                "invalidation": 50.1,
                "next_level": 51.0,
                "limit": 0.8,
                "signal_bar": "10:04",
            }
        ),
        encoding="utf-8",
    )
    if marks:
        (raw / "marks").mkdir()
        (raw / "marks" / f"{day.isoformat()}.json").write_text(
            json.dumps(
                {
                    "XYZ": [
                        {"name": "PMKH", "price": 101.25, "strong": True},
                        {"name": "PMKL", "price": 98.5, "strong": True},
                        {"name": "PDH", "price": 102.0, "strong": False},
                    ],
                    "QRS": [
                        {"name": "PMKH", "price": 50.5, "strong": True},
                        {"name": "PMKL", "price": 49.0, "strong": True},
                    ],
                }
            ),
            encoding="utf-8",
        )
    if edition:
        (raw / "editions").mkdir()
        ticker = {
            "symbol": "XYZ",
            "levels": [
                {"name": "PDH", "price": 102.0, "tf": "D", "weight": 1},
                {"name": "PWH", "price": 104.0, "tf": "W", "weight": 2},
                {"name": "MA20", "price": 97.0, "tf": "D", "weight": 1},
                {"name": "VWAP", "price": 100.3, "tf": "D", "weight": 1},  # not a wanted name
            ],
            "zones": [{"members": ["MA20"], "big": True, "lo": 96.9, "hi": 97.1}],
        }
        early = {
            "schema": "stocksdelta/edition-copy",
            "version": 1,
            "received_at": f"{day.isoformat()}T13:40:00.000Z",
            "session": day.isoformat(),
            "run_id": "r1",
            "edition": {"session": day.isoformat(), "tickers": [ticker]},
        }
        late_ticker = {**ticker, "levels": [{"name": "PDH", "price": 150.0}]}
        late = {
            **early,
            "received_at": f"{day.isoformat()}T15:00:00.000Z",
            "run_id": "r2",
            "edition": {"session": day.isoformat(), "tickers": [late_ticker]},
        }
        (raw / "editions" / f"{day.isoformat()}.json").write_text(json.dumps([late, early]), encoding="utf-8")
    events = raw / "events" / day.isoformat()
    events.mkdir(parents=True)
    (events / "macro_events.csv").write_text(
        "# comment line\ndate,time_et,name\n2026-11-26,08:30,release\n", encoding="utf-8"
    )
    (events / "earnings.csv").write_text("symbol,date,when\nXYZ,2026-12-10,amc\n", encoding="utf-8")
    for sym in ("XYZ", "QRS", "SPY"):
        alpaca_bars(raw / "fetched" / day.isoformat() / "bars" / f"{sym}.json", sym, day, ["09:30", "09:31"])
    if tape:
        t0 = dt.datetime.combine(day, dt.time(9, 59, 50), x.NY).astimezone(dt.UTC)
        rows = {
            "recv_ns": [1, 2, 3, 4],
            "tick": [1, 2, 3, 4],
            "tier": [1, 1, 1, 2],
            "symbol": [c_call, c_call, far, c_put],
            "bid": [1.20, 1.25, 0.5, 0.80],
            "ask": [1.30, 1.35, 0.6, 0.90],
            "bid_size": [10, 12, 1, None],
            "ask_size": [8, 9, 1, 4],
            "quote_ts": [t0, t0 + dt.timedelta(seconds=5), t0, t0 + dt.timedelta(minutes=4)],
            "volume": [120, 150, 10, 700],
            "delta": [0.4, 0.41, 0.3, -0.35],
        }
        tdir = raw / "tape" / day.isoformat()
        tdir.mkdir(parents=True)
        pq.write_table(pa.table(rows), tdir / "option-0000.parquet")
        pq.write_table(
            pa.table({"symbol": [c_call, far], "open_interest": [2500, 10]}), tdir / "open_interest-0000.parquet"
        )
        # a later, lower reading: QD-DEC-0003 takes the day's maximum, not the last row
        pq.write_table(pa.table({"symbol": [c_call], "open_interest": [900]}), tdir / "open_interest-0001.parquet")
    return raw


def engine_config(tmp_path: Path) -> Path:
    p = tmp_path / "options_clone.yaml"
    p.write_text(
        "levels:\n  names: [PDH, PDL, PWH, PWL, PMH, PML, MA20, MA50]\n  strong: [PWH, PWL, PMH, PML]\n",
        encoding="utf-8",
    )
    return p


def clone_args(raw: Path, out: Path, cal: Path, session: dt.date = DAY) -> list[str]:
    return [
        "options_clone",
        "--raw",
        str(raw),
        "--out",
        str(out),
        "--cut-date",
        "2026-12-05",
        "--calendar",
        str(cal),
        "--bars-feed",
        "sip",
        "--session",
        session.isoformat(),
    ]


def test_options_clone_session_loads_through_the_harness(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    raw = clone_raw(tmp_path)
    out = tmp_path / "inputs"
    assert run(clone_args(raw, out, calendar(tmp_path))) == 0
    day_dir = out / "options_clone" / DAY.isoformat()
    inputs = load_session(day_dir)
    ref = load_reference(day_dir)
    plan = inputs.plan
    exp = "2026-11-27"
    c_call = occ("XYZ", dt.date(2026, 11, 27), "C", 100)
    c_put = occ("XYZ", dt.date(2026, 11, 27), "P", 95)

    assert plan["names"] == ["QRS", "XYZ"] and plan["expiry"] == {"XYZ": exp, "QRS": DAY.isoformat()}
    assert plan["expiry_days"] == ["QRS"] and plan["half_day"] is False
    assert plan["macro"] == [{"date": "2026-11-26", "time_et": "08:30", "name": "release"}]
    assert plan["earnings"][0]["symbol"] == "XYZ"
    assert [m["name"] for m in plan["marks"]["XYZ"]] == ["PMKL", "PMKH", "PDH"]  # sorted by price
    assert plan["contracts"][c_call] == {"volume": 150, "open_interest": 2500}
    assert plan["contracts"][c_put] == {"volume": 700, "open_interest": 0}
    assert plan["state_blocks"] == {"QRS": {"10:02": {"open-position": "XYZ"}}}
    assert set(inputs.quotes) == {c_call, c_put}  # the other expiry is left out
    assert [q.bid for q in inputs.quotes[c_call]] == [Decimal("1.2"), Decimal("1.25")]
    assert inputs.quotes[c_put][0].bid_size == 0  # a missing size reads as zero
    assert set(inputs.bars) == {"XYZ", "QRS", "SPY"}

    assert [(c.key, c.rank) for c in ref.candidates] == [("QRS", 1), ("XYZ", 2)]
    assert sorted((s.key, s.code) for s in ref.signals) == [
        ("QRS", "bounce_call_pmkh"),  # at 10:02 and again at 10:04: one signal per bar
        ("QRS", "bounce_call_pmkh"),
        ("QRS", "break_out_put_pdl"),
        ("XYZ", "bounce_call_pmkl"),
    ]
    ents = {(e.key, e.at.astimezone(x.NY).strftime("%H:%M")): e for e in ref.entries}
    e_xyz = ents[("XYZ", "10:00")]
    assert e_xyz.enter and e_xyz.reason == "entered" and e_xyz.side == "long"
    assert (e_xyz.entry_level, e_xyz.stop_level, e_xyz.target_level) == (
        Decimal("99.0"),
        Decimal("98.0"),
        Decimal("101.25"),
    )
    e_q1 = ents[("QRS", "10:02")]
    assert not e_q1.enter and e_q1.reason == "open_position" and e_q1.side == "short" and e_q1.stop_level is None
    e_q2 = ents[("QRS", "10:04")]
    assert e_q2.enter and e_q2.reason == "entered"  # the order route refused: still an entry (rule 5)
    assert (e_q2.stop_level, e_q2.target_level) == (Decimal("50.1"), Decimal("51.0"))

    manifest = json.loads((day_dir / "manifest.json").read_text())
    assert manifest["feeds"] == {"stocks": "sip", "options": "opra"}
    counts = manifest["extraction"]["counts"]
    assert counts["already_signals"] == 1 and counts["broker_refused"] == 1 and "plan_unmatched" not in counts
    assert counts["marks_checked"] == 4 and counts["state_block_bars"] == 1
    assert counts["decision_torn_lines"] == 0 and counts["journal_torn_lines"] == 0
    assert manifest["extraction"]["sources"]["quotes"] == "lab_tape_opra"
    printed = capsys.readouterr().out
    assert "XYZ" not in printed and c_call not in printed


def test_options_clone_refuses_marks_that_disagree_with_the_premarket_row(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    raw = clone_raw(tmp_path)
    mpath = raw / "marks" / f"{DAY.isoformat()}.json"
    doc = json.loads(mpath.read_text())
    doc["XYZ"][0]["price"] = 101.5
    mpath.write_text(json.dumps(doc), encoding="utf-8")
    out = tmp_path / "inputs"
    assert run(clone_args(raw, out, calendar(tmp_path))) == 1
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])["code"] == "marks_mismatch"
    assert not (out / "options_clone" / DAY.isoformat()).exists()


@pytest.mark.parametrize(
    ("marks", "tape", "code"),
    [(False, True, "marks_missing"), (True, False, "no_option_quotes")],
)
def test_options_clone_skips_without_marks_or_option_quotes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], marks: bool, tape: bool, code: str
) -> None:
    raw = clone_raw(tmp_path, marks=marks, tape=tape)
    out = tmp_path / "inputs"
    assert run(clone_args(raw, out, calendar(tmp_path))) == 1
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])["code"] == code


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ("remove", "plan_unmatched"),  # refused before any plan existed, or the plan is not in the backup
        ("no_stop", "plan_incomplete"),
    ],
)
def test_options_clone_refuses_an_entry_without_its_recorded_levels(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], change: str, code: str
) -> None:
    """QD-DEC-0003 rules 4 and 5: an entry's levels come from its plan file and parity compares them, so an entry
    with no plan, or a plan with no stop, refuses the session (insufficient), never a reference that fails the engine."""
    raw = clone_raw(tmp_path)
    plan = raw / "var" / "options" / "plans" / f"plan_{DAY.isoformat()}-O-2.json"
    if change == "remove":
        plan.unlink()
    else:
        p = json.loads(plan.read_text())
        p["invalidation"] = None
        plan.write_text(json.dumps(p), encoding="utf-8")
    out = tmp_path / "inputs"
    assert run(clone_args(raw, out, calendar(tmp_path))) == 1
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])["code"] == code
    assert not (out / "options_clone" / DAY.isoformat()).exists()


def test_options_clone_skips_a_half_day(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """QD-EXP-0002 selects regular full sessions: the calendar's half day is refused, not converted."""
    half = dt.date(2026, 11, 28)
    raw = clone_raw(tmp_path, day=half)
    out = tmp_path / "inputs"
    assert run(clone_args(raw, out, calendar(tmp_path), session=half)) == 1
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])["code"] == "half_day"
    assert not (out / "options_clone" / half.isoformat()).exists()


def test_options_clone_takes_option_quotes_from_the_lab_tape_only(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """QD-DEC-0003 lists the lab tape as the only source of option quotes: fetched quotes are no fallback."""
    raw = clone_raw(tmp_path, tape=False)
    sym = occ("XYZ", dt.date(2026, 11, 27), "C", 100)
    qpath = raw / "fetched" / DAY.isoformat() / "quotes" / f"{sym}.json"
    qpath.parent.mkdir(parents=True, exist_ok=True)
    qrow = {"t": ny(DAY, "10:00"), "bp": 1.2, "ap": 1.3, "bs": 1, "as": 1}
    qpath.write_text(json.dumps({"quotes": {sym: [qrow]}}), encoding="utf-8")
    out = tmp_path / "inputs"
    assert run(clone_args(raw, out, calendar(tmp_path))) == 1
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])["code"] == "no_option_quotes"
    assert not (out / "options_clone" / DAY.isoformat()).exists()


def test_options_clone_counts_torn_decision_lines(tmp_path: Path) -> None:
    raw = clone_raw(tmp_path)
    dpath = raw / "var" / "options" / "decisions" / f"{DAY.isoformat()}.jsonl"
    dpath.write_text(dpath.read_text(encoding="utf-8") + '{"bar": "10:0\n', encoding="utf-8")
    out = tmp_path / "inputs"
    assert run(clone_args(raw, out, calendar(tmp_path))) == 0
    manifest = json.loads((out / "options_clone" / DAY.isoformat() / "manifest.json").read_text())
    assert manifest["extraction"]["counts"]["decision_torn_lines"] == 1


@pytest.mark.parametrize("cut", ["20261205", "2026-12-5", "2026-12-05T00:00"])
def test_cut_date_must_be_canonical(tmp_path: Path, cut: str) -> None:
    """The manifest's cut date is compared as written; `date.fromisoformat` also reads `20261205`, which is refused."""
    raw = clone_raw(tmp_path)
    out = tmp_path / "inputs"
    args = clone_args(raw, out, calendar(tmp_path))
    args[args.index("2026-12-05")] = cut
    with pytest.raises(SystemExit) as e:
        run(args)
    assert e.value.code == 2
    assert not out.exists()


def _set_names_row(raw: Path, **fields: Any) -> None:
    path = raw / "data" / "live" / "options_journal.jsonl"
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    for r in rows:
        if r.get("event") == "names":
            r.update(fields)
            for k, v in list(r.items()):
                if v is None:
                    del r[k]
    write_jsonl(path, rows)


def _edition_copies(raw: Path) -> list[dict[str, Any]]:
    loaded: list[dict[str, Any]] = json.loads((raw / "editions" / f"{DAY.isoformat()}.json").read_text())
    return loaded


def _write_copies(raw: Path, copies: list[dict[str, Any]]) -> None:
    (raw / "editions" / f"{DAY.isoformat()}.json").write_text(json.dumps(copies), encoding="utf-8")


def _edition_late_only(raw: Path) -> None:
    _write_copies(raw, [c for c in _edition_copies(raw) if c["run_id"] == "r2"])


def _edition_unstamped_only(raw: Path) -> None:
    _write_copies(raw, [{k: v for k, v in c.items() if k != "received_at"} for c in _edition_copies(raw)])


def _edition_bare(raw: Path) -> None:
    early = next(c for c in _edition_copies(raw) if c["run_id"] == "r1")
    (raw / "editions" / f"{DAY.isoformat()}.json").write_text(json.dumps(early["edition"]), encoding="utf-8")


def _edition_other_session(raw: Path) -> None:
    copies = _edition_copies(raw)
    for c in copies:
        c["edition"]["session"] = "2026-11-24"
    _write_copies(raw, copies)


def _arm_unknown(raw: Path) -> None:
    _set_names_row(raw, ts=None)


def _unknown_level_source(raw: Path) -> None:
    _set_names_row(raw, level_source={"XYZ": "edition", "QRS": "daily"})


def _tape_name_without_premarket(raw: Path) -> None:
    _set_premarket(raw, {"XYZ": [101.25, 98.5]})


def _helper_without_pmkl(raw: Path) -> None:
    mpath = raw / "marks" / f"{DAY.isoformat()}.json"
    doc = json.loads(mpath.read_text())
    doc["QRS"] = [m for m in doc["QRS"] if m["name"] != "PMKL"]
    mpath.write_text(json.dumps(doc), encoding="utf-8")


@pytest.mark.parametrize(
    ("change", "code"),
    [
        (_edition_late_only, "edition_after_arm"),
        (_edition_unstamped_only, "edition_unstamped"),
        (_edition_bare, "edition_unstamped"),
        (_edition_other_session, "edition_wrong_session"),
        (_arm_unknown, "arm_missing"),
        (_unknown_level_source, "unknown_level_source"),
        (_tape_name_without_premarket, "premarket_missing"),
        (_helper_without_pmkl, "marks_mismatch"),
    ],
)
def test_options_clone_reads_the_marks_qd_dec_0003_allows_and_nothing_else(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], change: Any, code: str
) -> None:
    """QD-DEC-0003 rule 1: the edition is the latest copy received at or before the arm, of the session itself; a
    `tape` name's helper marks are accepted only when PMKH and PMKL equal the recorded pre-market high and low.
    Anything else refuses the session; nothing is patched or read from a later copy."""
    raw = clone_raw(tmp_path, edition=True)
    change(raw)
    out = tmp_path / "inputs"
    assert run([*clone_args(raw, out, calendar(tmp_path)), "--engine-config", str(engine_config(tmp_path))]) == 1
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])["code"] == code
    assert not (out / "options_clone" / DAY.isoformat()).exists()


# ---- pieces ------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("spread:wide", "spread_wide"),
        ("Open-Position", "open_position"),
        ("", "fallback"),
        ("9", "fallback"),
        ("a" * 60, "a" * 41),
    ],
)
def test_code_normalisation(text: str, want: str) -> None:
    assert x.code(text, "fallback") == want


def test_jsonable_turns_pandas_shapes_into_json() -> None:
    doc = x.jsonable({"d": dt.date(2026, 1, 2), "f": float("nan"), "dec": Decimal("1.5"), "l": (1, 2)})
    assert doc == {"d": "2026-01-02", "f": None, "dec": 1.5, "l": [1, 2]}
    json.dumps(doc)


def test_when_reads_both_journal_timestamp_shapes() -> None:
    a = x.when("2026-11-25 14:35:00+00:00")
    b = x.when("2026-11-25T14:35:00Z")
    assert a == b == dt.datetime(2026, 11, 25, 14, 35, tzinfo=dt.UTC)
    assert x.when("2026-11-25T14:35:00") is None  # naive stamps are refused


def test_options_clone_marks_come_from_the_edition_copy_production_read(tmp_path: Path) -> None:
    """A name whose `level_source` is `edition` takes its marks from the session's edition copy: the wanted names,
    strong by config or by a big zone, plus the recorded pre-market high and low; the copy received after the arm is
    not the one production read. The helper file is still required for a `tape` name."""
    raw = clone_raw(tmp_path, edition=True)
    out = tmp_path / "inputs"
    assert run([*clone_args(raw, out, calendar(tmp_path)), "--engine-config", str(engine_config(tmp_path))]) == 0
    day_dir = out / "options_clone" / DAY.isoformat()
    plan = load_session(day_dir).plan
    xyz = {m["name"]: m for m in plan["marks"]["XYZ"]}
    assert set(xyz) == {"PDH", "PWH", "MA20", "PMKH", "PMKL"}  # VWAP is not a wanted name
    assert xyz["PDH"]["price"] == Decimal("102.0")  # the early copy, not the one received after the arm
    assert xyz["PWH"]["strong"] is True and xyz["MA20"]["strong"] is True and xyz["PDH"]["strong"] is False
    assert (xyz["PMKH"]["price"], xyz["PMKL"]["price"]) == (Decimal("101.25"), Decimal("98.5"))
    assert [m["name"] for m in plan["marks"]["QRS"]] == ["PMKL", "PMKH"]  # the helper's, checked against the row
    manifest = json.loads((day_dir / "manifest.json").read_text())
    counts = manifest["extraction"]["counts"]
    assert counts["marks_from_edition"] == 1 and counts["marks_from_helper"] == 1 and counts["edition_copies"] == 2
    assert counts["edition_copies_after_arm"] == 1 and counts["edition_copies_unstamped"] == 0
    assert counts["marks_checked"] == 2
    assert manifest["extraction"]["sources"]["marks"] == "edition_copy+engine_helper"


def test_options_clone_refuses_an_edition_name_without_the_edition_or_the_config(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    raw = clone_raw(tmp_path, edition=True)
    out = tmp_path / "inputs"
    assert run(clone_args(raw, out, calendar(tmp_path))) == 1  # no --engine-config
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])["code"] == "edition_missing"
    (raw / "editions" / f"{DAY.isoformat()}.json").unlink()
    assert run([*clone_args(raw, out, calendar(tmp_path)), "--engine-config", str(engine_config(tmp_path))]) == 1
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])["code"] == "edition_missing"


def _set_premarket(raw: Path, high_low: dict[str, list[float]]) -> None:
    path = raw / "data" / "live" / "options_journal.jsonl"
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    for r in rows:
        if r.get("event") == "premarket":
            r["high_low"] = high_low
    write_jsonl(path, rows)


def test_options_clone_reads_the_premarket_row_as_high_then_low(tmp_path: Path) -> None:
    """Production's `premarket` row is `[high, low]` per root (runner_o `found[root] = [round(pm[0], 4), ...]` with
    `pm = (max(hs), min(ls))`): the first number is PMKH on the edition path, and the helper's PMKH is checked against
    it, so a helper file that agrees with production is accepted, not refused."""
    raw = clone_raw(tmp_path, edition=True)
    out = tmp_path / "inputs"
    assert run([*clone_args(raw, out, calendar(tmp_path)), "--engine-config", str(engine_config(tmp_path))]) == 0
    plan = load_session(out / "options_clone" / DAY.isoformat()).plan
    xyz = {m["name"]: m["price"] for m in plan["marks"]["XYZ"]}
    qrs = {m["name"]: m["price"] for m in plan["marks"]["QRS"]}
    assert xyz["PMKH"] > xyz["PMKL"] and (xyz["PMKH"], xyz["PMKL"]) == (Decimal("101.25"), Decimal("98.5"))
    assert qrs["PMKH"] > qrs["PMKL"] and (qrs["PMKH"], qrs["PMKL"]) == (Decimal("50.5"), Decimal("49.0"))


def test_options_clone_refuses_a_premarket_row_whose_high_is_below_its_low(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A row that reads `[low, high]` is not what production writes; the session is refused, never swapped back."""
    raw = clone_raw(tmp_path, edition=True)
    _set_premarket(raw, {"XYZ": [98.5, 101.25], "QRS": [50.5, 49.0]})
    out = tmp_path / "inputs"
    assert run([*clone_args(raw, out, calendar(tmp_path)), "--engine-config", str(engine_config(tmp_path))]) == 1
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])["code"] == "premarket_inverted"
    assert not (out / "options_clone" / DAY.isoformat()).exists()
