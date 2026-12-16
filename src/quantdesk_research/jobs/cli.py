"""Command line of the batch jobs.

Input layout (all under --data, read only):

  events/<engine>/<YYYY-MM-DD>.jsonl                core order_event documents                (tca)
  intents/<engine>/<YYYY-MM-DD>.jsonl               core intent documents, joined by intent_id (tca)
  arrivals/<engine>/<YYYY-MM-DD>.jsonl              optional {"intent_id","bid","ask"} at arrival (tca)
  decisions/live/<engine>/<YYYY-MM-DD>.jsonl        live decisions                            (drift)
  decisions/paper/<engine>/<YYYY-MM-DD>.jsonl       the paper production's decisions          (drift)
  trades/<engine>/<YYYY-MM-DD>.jsonl                closed round trips                        (attribution)

Output under --out (under /data in the container): <kind>/<engine>/<YYYY-MM-DD>.json, numbers and codes only.

Exit codes tell the truth: 0 every engine produced its report; 3 an input is missing; 4 an input (or the registry's
QD-DEC-0001) cannot be read;
5 a report did not match the schema; 2 a command line error, or a replay refused before it ran (its sessions do
not match the pre-registration, or its report already exists). A missing input is never a quiet success: on a market
holiday the scheduler's calendar gate (infra) is what skips the job.
"""

from __future__ import annotations

import argparse
import datetime as dt
import importlib
import json
import sys
from collections.abc import Callable, Sequence
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from quantdesk_research.attribution import RoundTrip, attribute
from quantdesk_research.attribution.pnl import AttributionError
from quantdesk_research.drift import DriftDecision, DriftError, compare_decisions
from quantdesk_research.registry import decision_changes, execution_differences, load_records
from quantdesk_research.replay import EngineError, ReplayInputError, RunRefused, TraceError, check_run, replay_engine
from quantdesk_research.replay.harness import REQUIRED_SESSIONS
from quantdesk_research.reports import (
    ReportError,
    attribution_report,
    drift_report,
    parity_report,
    tca_report,
    write_report,
)
from quantdesk_research.tca import EventError, analyse, normalise, read_jsonl

ENGINES = ("gap_hunter", "options_clone")
NY = ZoneInfo("America/New_York")
EXIT_OK, EXIT_USAGE, EXIT_MISSING, EXIT_UNREADABLE, EXIT_REPORT = 0, 2, 3, 4, 5


class MissingInput(Exception):
    pass


def log(event: str, **fields: Any) -> None:
    """One JSON line on stdout: an event name, codes and counts. Never a symbol, a price or an input's text."""
    sys.stdout.write(json.dumps({"event": event, **fields}, sort_keys=True) + "\n")
    sys.stdout.flush()


def _rows(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        raise MissingInput
    out: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError("row")
                out.append(row)
    return out


def _dec(v: Any) -> Decimal:
    try:
        return Decimal(str(v))
    except InvalidOperation as e:
        raise ValueError("number") from e


def _decisions(path: Path, engine: str) -> list[DriftDecision]:
    return [
        DriftDecision(
            engine,
            dt.date.fromisoformat(r["day"]),
            str(r["key"]),
            str(r["decision"]),
            r.get("execution_code"),
        )
        for r in _rows(path)
    ]


def _trips(path: Path, engine: str) -> list[RoundTrip]:
    return [
        RoundTrip(
            str(r["trade_id"]),
            engine,
            dt.date.fromisoformat(r["day"]),
            str(r["side"]),
            _dec(r["qty"]),
            _dec(r["entry_decision"]),
            _dec(r["entry_fill"]),
            _dec(r["exit_decision"]),
            _dec(r["exit_fill"]),
            _dec(r.get("fees", 0)),
            None if r.get("reference_price") is None else _dec(r["reference_price"]),
            _dec(r.get("multiplier", 1)),
        )
        for r in _rows(path)
    ]


def _job(
    kind: str,
    data: Path,
    out: Path,
    day: dt.date,
    now: dt.datetime,
    registered: dict[str, str],
) -> int:
    worst = EXIT_OK
    for engine in ENGINES:
        name = f"{day.isoformat()}"
        try:
            if kind == "tca":
                ev_path = data / "events" / engine / f"{name}.jsonl"
                in_path = data / "intents" / engine / f"{name}.jsonl"
                if not ev_path.is_file() or not in_path.is_file():
                    raise MissingInput
                ar_path = data / "arrivals" / engine / f"{name}.jsonl"
                arrivals = list(read_jsonl(ar_path)) if ar_path.is_file() else []
                events, _unjoined = normalise(read_jsonl(ev_path), read_jsonl(in_path), arrivals)
                days = [d for d in analyse(events) if d.engine == engine and d.day == day]
                doc = tca_report(engine, days, now)
                counts = {"orders": sum(d.orders for d in days)}
            elif kind == "drift":
                live = _decisions(data / "decisions" / "live" / engine / f"{name}.jsonl", engine)
                paper = _decisions(data / "decisions" / "paper" / engine / f"{name}.jsonl", engine)
                ddays = [d for d in compare_decisions(live, paper, registered) if d.day == day]
                doc = drift_report(engine, ddays, now)
                counts = {"live": len(live), "paper": len(paper)}
            else:
                adays = [
                    d for d in attribute(_trips(data / "trades" / engine / f"{name}.jsonl", engine)) if d.day == day
                ]
                doc = attribution_report(engine, adays, now)
                counts = {"trades": sum(d.trades for d in adays)}
            write_report(out / kind / engine / f"{name}.json", doc)
            log("report_written", kind=kind, engine=engine, day=name, **counts)
        except MissingInput:
            log("input_missing", kind=kind, engine=engine, day=name)
            worst = max(worst, EXIT_MISSING)
        except (EventError, DriftError, AttributionError, ValueError, KeyError, TypeError, OSError) as e:
            log("input_unreadable", kind=kind, engine=engine, day=name, error=e.__class__.__name__)
            worst = max(worst, EXIT_UNREADABLE)
        except ReportError:
            log("report_invalid", kind=kind, engine=engine, day=name)
            worst = max(worst, EXIT_REPORT)
    return worst


def _factory(spec: str) -> Callable[[], Any]:
    mod, _, attr = spec.partition(":")
    if not mod or not attr:
        raise ValueError("decider")
    fn = getattr(importlib.import_module(mod), attr)
    if not callable(fn):
        raise ValueError("decider")
    return fn  # type: ignore[no-any-return]


def _replay(args: argparse.Namespace, now: dt.datetime, registered: dict[str, str], changes: dict[str, str]) -> int:
    if args.required_sessions < REQUIRED_SESSIONS:
        # QD-EXP-0001/0002 fix the number of sessions in advance; a run may not lower it after seeing results
        log("required_sessions_below_floor", engine=args.engine, floor=REQUIRED_SESSIONS)
        return EXIT_USAGE
    if args.required_sessions > REQUIRED_SESSIONS:
        # nor raise it: the registered sample is exactly 20, so a larger requirement is a different experiment
        log("required_sessions_not_registered", engine=args.engine, registered=REQUIRED_SESSIONS)
        return EXIT_USAGE
    target = args.out / "replay_parity" / args.engine / f"{now.date().isoformat()}.json"
    if target.exists():
        # a result is written once (AGENTS.md rule 10): a second run of the day is refused, never written over the first
        log("report_exists", kind="replay_parity", engine=args.engine)
        return EXIT_USAGE
    try:
        days = check_run(args.data, args.engine, args.cut_date, args.required_sessions)
    except RunRefused as e:
        log("replay_refused", engine=args.engine, code=e.code, cut_date=args.cut_date.isoformat())
        return EXIT_USAGE
    except ReplayInputError as e:
        log("replay_failed", engine=args.engine, code=e.code)
        return EXIT_UNREADABLE
    try:
        decider = _factory(args.decider)()
    except (ImportError, AttributeError, ValueError, TypeError):
        log("decider_unusable", engine=args.engine)
        return EXIT_USAGE
    try:
        result = replay_engine(args.data, args.engine, decider, registered, args.required_sessions, changes)
        write_report(target, parity_report(result, now))
    except (ReplayInputError, EngineError, TraceError) as e:
        log("replay_failed", engine=args.engine, code=getattr(e, "code", e.__class__.__name__))
        return EXIT_UNREADABLE
    except ReportError:
        log("report_invalid", kind="replay_parity", engine=args.engine)
        return EXIT_REPORT
    # the report's schema is a published contract (quantdesk-api vendors it): the cut date and the session list go here
    log(
        "replay_done",
        engine=args.engine,
        verdict=result.verdict,
        sessions=len(result.sessions),
        cut_date=args.cut_date.isoformat(),
        session_dates=[d.isoformat() for d in days],
    )
    return EXIT_OK if result.verdict == "pass" else 1


def _cut_date(text: str) -> dt.date:
    """Only the canonical YYYY-MM-DD: `date.fromisoformat` also reads `20261219`, which no manifest carries."""
    day = dt.date.fromisoformat(text)
    if day.isoformat() != text:
        raise ValueError("cut_date")
    return day


def main(argv: Sequence[str] | None = None, now: dt.datetime | None = None) -> int:
    ap = argparse.ArgumentParser(prog="qd-research")
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--root", type=Path, default=Path.cwd(), help="repository root holding registry/")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("tca", "drift", "attribution"):
        p = sub.add_parser(name)
        p.add_argument("--date", type=dt.date.fromisoformat, help="session date (default: today, New York)")
    rp = sub.add_parser("replay")
    rp.add_argument("--engine", choices=ENGINES, required=True)
    rp.add_argument("--decider", required=True, help="module:factory returning a SessionDecider")
    rp.add_argument("--required-sessions", type=int, default=REQUIRED_SESSIONS, help="at least the pre-registered 20")
    rp.add_argument(
        "--cut-date",
        type=_cut_date,
        required=True,
        help="YYYY-MM-DD: the cut every manifest carries; sessions are before it, exactly --required-sessions of them",
    )
    try:
        args = ap.parse_args(argv)
    except SystemExit as e:
        return EXIT_USAGE if e.code else EXIT_OK
    stamp = now or dt.datetime.now(dt.UTC)
    records, record_issues = load_records(args.root)
    registered = execution_differences(records)
    if record_issues or not registered:
        # Without the registered codes every difference would read as unexplained: refuse rather than report on it.
        log("registry_unreadable", issues=len(record_issues), registered=len(registered))
        return EXIT_UNREADABLE
    if args.cmd == "replay":
        return _replay(args, stamp, registered, decision_changes(records))
    day = args.date or stamp.astimezone(NY).date()
    return _job(args.cmd, args.data, args.out, day, stamp, registered)
