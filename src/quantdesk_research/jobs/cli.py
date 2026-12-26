"""Command line of the batch jobs.

Input layout (all under --data, read only):

  events/<engine>/<YYYY-MM-DD>.jsonl                core order_event documents                (tca)
  intents/<engine>/<YYYY-MM-DD>.jsonl               core intent documents, joined by intent_id (tca)
  arrivals/<engine>/<YYYY-MM-DD>.jsonl              optional {"intent_id","bid","ask"} at arrival (tca)
  decisions/live/<engine>/<YYYY-MM-DD>.jsonl        live decisions                            (drift)
  decisions/paper/<engine>/<YYYY-MM-DD>.jsonl       the paper production's decisions          (drift)
  trades/<engine>/<YYYY-MM-DD>.jsonl                closed round trips                        (attribution)
  rehearsal/options_clone/<YYYY-MM-DD>/             QD-EXP-0003, put there by the owner's evening command:
      lab.jsonl                                     the paper desk's decision lines of the session
      clone-decisions.jsonl                         the clone's decision lines (absent when it wrote none)
      clone-journal.jsonl                           the clone's journal
      execution-control.jsonl                       execution's arm and disarm records: type, issued_at,
                                                    expires_at, ts only
      calendar.json                                 market-data's /calendar body, from the first session to
                                                    past the day
      manifest.json                                 {day, counts: {file: non-blank lines}, lab: {name} or
                                                    {missing, by, at}}                        (rehearsal)

`rehearsal` runs only while QD-EXP-0003 is ACCEPTED, with the figures of its front matter. It writes drift's two
inputs for options_clone (decisions/live, decisions/paper) under --data, then the drift report and the session result
(rehearsal/options_clone/<YYYY-MM-DD>.json, written once, in order) under --out. Its exit codes are its own:
0 pass, 1 fail, 3 insufficient (a result is written for each of the three); 7 closed: the first full session from
the superseding record's `superseded_from` writes the closing report, with no verdict; 6 not a full session by the
calendar (nothing scored); 2 refused (the record is not ACCEPTED or its figures cannot be read, a day before the
first, a result already written for this day or a later one, the experiment already ended or closed, a day in the
span that no archived calendar covers: the message names it); 4 an error (an input missing or unreadable, a manifest
that does not match the inputs, a staged calendar that cannot be trusted or archived calendars that disagree, an
earlier full session with no readable result: the message names it); 5 the result did not match its schema and was
not written. No result is written on 2, 4, 5 or 6. The staged calendar window (nine days before the evening's UTC
date to a week after) is archived once under --out/rehearsal/options_clone/calendars/<day>.json only when the evening
succeeds (a result is written, or exit 6): a failing evening archives nothing. The span from the first session to the
day is read from the union of the archive and the staged window. A day with a written result is settled: it needs no
window and is never judged again (a window that says otherwise of it is logged). Any other day takes the kind of the
windows that cover it, which must agree; with none it is closed on a weekend, a full session the owner recorded
unavailable, and otherwise a gap that refuses (named).

Two owner records arrive through the staging manifest's `calendar` field (qd-rehearsal writes them, with who and
when): `{"unavailable": true}` (nothing else staged) records a weekday no archived window covers, refused if one
does, as `insufficient` (`calendar_unavailable`) under calendars/unavailable/<day>.json; `{"conflict": true}` (the
fresh calendar staged alone) moves to calendars/quarantine/ (never deleted) every archived window that cannot be
read or disagrees with the fresh one on a day with no result. When the fresh one does not cover the day and the
readable windows disagree on it (or none is left to cover it, a weekday whose windows were all set aside included),
no side can be chosen: nothing more is moved, and the result settles the day. It archives the fresh window and records
the day `insufficient` (`calendar_conflict`), or exits 6 when the fresh calendar says it is not a full session. An
ordinary evening archives its window only after its result (or closing report) is written. Every archive change is
written first as one pending record (calendars/pending-change), then the result, then the change is applied; the
next run finishes a change whose result exists and drops one whose result does not. Both owner records are refused
when the day fails any other check, before anything is moved or written.

Output under --out (under /data in the container): <kind>/<engine>/<YYYY-MM-DD>.json, numbers and codes only.

tca reads only the live account's rows (quantdesk_research.accounts, D-032): a day of paper rows writes no report and
logs `not_live_evidence` (exit 3, no live input); a day mixing accounts cannot be read (4).
tca, drift and attribution treat every day of the paper window [paper_from, live_from) as not live evidence,
whatever its rows' labels say (QD-EXP-0004 rule 4): no report, `not_live_evidence`, exit 3. paper_from is the earlier
of QD-EXP-0003's superseded_from and QD-EXP-0004's first_session; live_from is null (open-ended) until the swap,
and is QD-EXP-0005's once that record is ACCEPTED. A
registry that does not say the window readably refuses (4).

Exit codes tell the truth: 0 every engine produced its report; 3 an input is missing; 4 an input (or the registry's
QD-DEC-0001) cannot be read;
5 a report did not match the schema; 2 a command line error, or a replay refused before it ran (its sessions do
not match the pre-registration, or its report already exists). A missing input is never a quiet success: on a market
holiday the scheduler's calendar gate (infra) is what skips the job.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import importlib
import json
import os
import sys
from collections.abc import Callable, Sequence
from dataclasses import replace
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from quantdesk_research.accounts import NotLiveEvidence, PaperWindow, paper_window, require_not_paper_day
from quantdesk_research.attribution import RoundTrip, attribute
from quantdesk_research.attribution.pnl import AttributionError
from quantdesk_research.drift import DriftDecision, DriftError, compare_decisions
from quantdesk_research.registry import decision_changes, execution_differences, load_records
from quantdesk_research.rehearsal import (
    ENGINE as REHEARSAL_ENGINE,
)
from quantdesk_research.rehearsal import (
    EXPERIMENT,
    PAGE_LOST_CODE,
    SAFETY_RECORD,
    Calendar,
    CalendarError,
    CalendarGap,
    RecordError,
    RehearsalError,
    SessionResult,
    Streak,
    figures,
    read_calendar,
    rehearsal_doc,
    score_session,
    streak,
    union,
    write_rehearsal,
)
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
    window: PaperWindow,
) -> int:
    worst = EXIT_OK
    for engine in ENGINES:
        name = f"{day.isoformat()}"
        try:
            require_not_paper_day(
                day, window
            )  # D-032: a paper-window day is never live evidence, whatever its rows say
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
        except NotLiveEvidence:
            # D-032: a day of paper rows has no live input. No report is written, so it never reads as a quiet live
            # day, and the ref is never logged.
            log("not_live_evidence", kind=kind, engine=engine, day=name)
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


def _say(text: str) -> None:
    """A plain sentence on stderr for the owner who ran the command: no input text, no symbol."""
    sys.stderr.write(f"qd-research rehearsal: {text}\n")
    sys.stderr.flush()


def _lines(path: Path) -> list[Any]:
    """Every line of a JSON-lines file; a line that does not parse is kept as None, so the shape check refuses it."""
    out: list[Any] = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                try:
                    out.append(json.loads(line))
                except ValueError:
                    out.append(None)
    return out


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows), encoding="utf-8")
    tmp.replace(path)


# QD-EXP-0003's own exit codes (module docstring)
R_PASS, R_FAIL, R_REFUSED, R_INSUFFICIENT, R_ERROR, R_REPORT, R_NOT_A_SESSION, R_CLOSED = 0, 1, 2, 3, 4, 5, 6, 7
REQUIRED_INPUTS = ("clone-journal.jsonl", "execution-control.jsonl", "calendar.json", "manifest.json")


class _Refused(Exception):
    def __init__(self, code: int, event: str, text: str) -> None:
        super().__init__(event)
        self.code, self.event, self.text = code, event, text


def _nonblank(path: Path) -> int:
    with path.open(encoding="utf-8") as f:
        return sum(1 for line in f if line.strip())


def _check_manifest(base: Path, day: dt.date) -> bool:
    """The staging manifest matches the staged inputs: its day, a count per staged file equal to its non-blank lines
    and no other, and the paper desk's file named for the day or the owner's record that it does not exist. Returns
    whether the paper desk's file is staged."""
    doc = json.loads((base / "manifest.json").read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or doc.get("day") != day.isoformat():
        raise _Refused(R_ERROR, "manifest_day", "the staging manifest is for another day.")
    counts = doc.get("counts")
    staged = {p.name for p in base.iterdir() if p.is_file() and p.name != "manifest.json"}
    if not isinstance(counts, dict) or set(counts) != staged:
        odd = sorted(set(counts) ^ staged) if isinstance(counts, dict) else sorted(staged)
        raise _Refused(
            R_ERROR, "manifest_counts", f"the staging manifest and the staged files differ: {', '.join(odd)}."
        )
    for name, n in counts.items():
        if not isinstance(n, int) or isinstance(n, bool) or _nonblank(base / name) != n:
            raise _Refused(R_ERROR, "manifest_counts", f"{name} does not hold the lines the staging manifest counts.")
    lab = doc.get("lab")
    has_lab = "lab.jsonl" in staged
    if isinstance(lab, dict) and lab.get("missing") is True:
        by, at = lab.get("by"), lab.get("at")
        if has_lab or not (isinstance(by, str) and by) or not isinstance(at, str) or not at.endswith("Z"):
            raise _Refused(R_ERROR, "manifest_lab", "the owner's no-paper-file record is incomplete or contradicted.")
        return False
    if not (isinstance(lab, dict) and lab.get("name") == f"{day.isoformat()}.jsonl" and has_lab):
        raise _Refused(R_ERROR, "manifest_lab", f"the paper desk's file is not the one of {day.isoformat()}.")
    return True


def _owner_mode(base: Path, day: dt.date) -> tuple[str, dict[str, str]]:
    """The manifest's calendar record: ("normal", {}) for an ordinary evening, or the owner's explicit
    `--calendar-unavailable` ("unavailable": nothing else staged) or `--calendar-conflict` ("conflict": only the fresh
    calendar staged) with who and when. Anything else is an error."""
    path = base / "manifest.json"
    if not path.is_file():
        raise _Refused(R_ERROR, "input_missing", f"input missing: {path.parent.name}/manifest.json.")
    doc = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or doc.get("day") != day.isoformat():
        raise _Refused(R_ERROR, "manifest_day", "the staging manifest is for another day.")
    cal = doc.get("calendar")
    if cal is None:
        return "normal", {}
    mode = next((m for m in ("unavailable", "conflict") if isinstance(cal, dict) and cal.get(m) is True), None)
    by, at = (cal.get("by"), cal.get("at")) if isinstance(cal, dict) else (None, None)
    if mode is None or not (isinstance(by, str) and by) or not (isinstance(at, str) and at.endswith("Z")):
        raise _Refused(R_ERROR, "manifest_calendar", "the owner's calendar record in the manifest is incomplete.")
    want = set() if mode == "unavailable" else {"calendar.json"}
    staged = {p.name for p in base.iterdir() if p.is_file() and p.name != "manifest.json"}
    counts = doc.get("counts")
    if staged != want or not isinstance(counts, dict) or set(counts) != want:
        raise _Refused(R_ERROR, "manifest_counts", f"the owner's calendar-{mode} record stages {sorted(want)} only.")
    for name, n in counts.items():
        if not isinstance(n, int) or isinstance(n, bool) or _nonblank(base / name) != n:
            raise _Refused(R_ERROR, "manifest_counts", f"{name} does not hold the lines the staging manifest counts.")
    return mode, {"by": by, "at": at}


def _unavailable_days(archive: Path) -> frozenset[dt.date]:
    """The days the owner recorded with `--calendar-unavailable` (calendars/unavailable/<day>.json)."""
    folder = archive / "unavailable"
    out = set()
    for p in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        try:
            out.add(dt.date.fromisoformat(p.stem))
        except ValueError:
            raise _Refused(
                R_ERROR, "calendar_archive", f"the owner's record {p.name} is not named for a day."
            ) from None
    return frozenset(out)


def _write_once(path: Path, raw: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with tmp.open("xb") as fh:
            fh.write(raw)
            fh.flush()
            os.fsync(fh.fileno())
        os.link(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _archive(folder: Path, day: dt.date, raw: bytes) -> None:
    """The staged calendar window of `day`, kept once: an archived window is never replaced (a second staging of the
    same day leaves the first; the union check then compares them)."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{day.isoformat()}.json"
    if path.exists():
        return
    tmp = folder / f".{path.name}.{os.getpid()}.tmp"
    try:
        with tmp.open("xb") as fh:
            fh.write(raw)
            fh.flush()
            os.fsync(fh.fileno())
        with contextlib.suppress(FileExistsError):
            os.link(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


PENDING = "pending-change"  # not *.json: never read as a window


def _pend(archive: Path, day: dt.date, raw: bytes, moves: list[str], stamp: str, result: str | None) -> None:
    """Write the archive change of this evening as one pending record, atomically: the fresh window, the windows to
    set aside, and the result it waits for (None: apply at once)."""
    doc = {"day": day.isoformat(), "fresh": raw.decode("utf-8"), "moves": moves, "stamp": stamp, "result": result}
    archive.mkdir(parents=True, exist_ok=True)
    tmp = archive / f".pending-change.{os.getpid()}.tmp"
    try:
        with tmp.open("w", encoding="utf-8") as fh:
            fh.write(json.dumps(doc, sort_keys=True))
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, archive / PENDING)
    except OSError as e:
        raise _Refused(
            R_ERROR, "calendar_archive", f"the archive change could not be written ({type(e).__name__})."
        ) from None
    finally:
        tmp.unlink(missing_ok=True)


def _settle_pending(folder: Path, archive: Path) -> None:
    """Finish or drop a pending archive change: applied when its result is written (or it waits for none), dropped
    when the result is not there (the run that wrote it failed before its result)."""
    path = archive / PENDING
    if not path.exists():
        return
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        day = dt.date.fromisoformat(doc["day"])
        raw = str(doc["fresh"]).encode("utf-8")
        moves = [str(m) for m in doc["moves"]]
        stamp, result = str(doc["stamp"]), doc["result"]
        if any("/" in m or m.startswith(".") for m in moves) or (result is not None and "/" in str(result)):
            raise ValueError("a name with a path")
    except (OSError, ValueError, KeyError, TypeError):
        raise _Refused(R_ERROR, "calendar_archive", "the pending archive change cannot be read.") from None
    if result is not None and not (folder / str(result)).is_file():
        path.unlink()
        log("calendar_change_dropped", day=day.isoformat())
        return
    try:
        qdir = archive / "quarantine"
        for m in moves:
            if (archive / m).exists():
                qdir.mkdir(parents=True, exist_ok=True)
                os.replace(archive / m, qdir / f"{m}.{stamp}")  # moved aside, never deleted
        _archive(archive, day, raw)
        if moves:
            log("calendar_quarantined", day=day.isoformat(), windows=moves)
        path.unlink()
    except OSError as e:
        raise _Refused(
            R_ERROR, "calendar_archive", f"the archive change could not be applied ({type(e).__name__})."
        ) from None


def _keep(archive: Path, day: dt.date, raw: bytes) -> None:
    try:
        _archive(archive, day, raw)
    except OSError as e:
        raise _Refused(
            R_ERROR, "calendar_archive", f"the calendar could not be archived ({type(e).__name__})."
        ) from None


def _days(a: dt.date, b: dt.date) -> list[dt.date]:
    return [a + dt.timedelta(days=i) for i in range((b - a).days + 1)] if a <= b else []


def _archived(folder: Path) -> list[Calendar]:
    out = []
    for p in sorted(folder.glob("*.json")):
        try:
            out.append(read_calendar(json.loads(p.read_text(encoding="utf-8")), dt.date.fromisoformat(p.stem)))
        except (OSError, ValueError) as e:
            raise _Refused(
                R_ERROR, "calendar_archive", f"the archived calendar {p.name} cannot be read ({e})."
            ) from None
    return out


def _settled(folder: Path, day: dt.date) -> frozenset[dt.date]:
    """The days before `day` with a written result: settled, never judged again."""
    out = set()
    for p in folder.glob("*.json") if folder.is_dir() else []:
        with contextlib.suppress(ValueError):
            d = dt.date.fromisoformat(p.stem)
            if d < day:
                out.add(d)
    return frozenset(out)


def _closed_report(out_target: Path, day: dt.date, before: Streak, now: dt.datetime) -> int:
    write_rehearsal(out_target, rehearsal_doc(SessionResult(day, "closed"), replace(before, state="closed"), now))
    log("rehearsal_closed", day=day.isoformat(), streak_sessions=before.sessions, full_sessions=before.full_sessions)
    _say(f"{day.isoformat()}: {EXPERIMENT} is closed (superseded); the closing report is written, with no verdict.")
    return R_CLOSED


def _earlier(out: Path, day: dt.date) -> tuple[str, int]:
    p = out / "rehearsal" / REHEARSAL_ENGINE / f"{day.isoformat()}.json"
    if not p.is_file():
        raise _Refused(R_ERROR, "earlier_missing", f"{day.isoformat()} has no result: score it first.")
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
        return str(doc["verdict"]), int(doc["matched"])
    except (OSError, ValueError, KeyError, TypeError):
        raise _Refused(R_ERROR, "earlier_unreadable", f"the result of {day.isoformat()} cannot be read.") from None


def _rehearsal(
    args: argparse.Namespace, now: dt.datetime, registered: dict[str, str], changes: dict[str, str], records: list[Any]
) -> int:
    day: dt.date = args.date or now.astimezone(NY).date()
    try:
        return _rehearse(args, now, day, registered, changes, records)
    except _Refused as e:
        log(e.event, kind="rehearsal", engine=REHEARSAL_ENGINE, day=day.isoformat(), exit=e.code)
        _say(f"{e.text} Nothing was scored or written.")
        return e.code


def _rehearse(
    args: argparse.Namespace,
    now: dt.datetime,
    day: dt.date,
    registered: dict[str, str],
    changes: dict[str, str],
    records: list[Any],
) -> int:
    rec = next((r for r in records if r.id == EXPERIMENT), None)
    if rec is None:
        raise _Refused(R_REFUSED, "record_missing", f"{EXPERIMENT} is not in the registry.")
    try:
        fig = figures(rec.meta, rec.status)
    except RecordError as e:
        why = (
            f"is {rec.status}, not ACCEPTED"
            if e.code == "not_accepted"
            else f"has a figure that cannot be read ({e.detail})"
        )
        raise _Refused(R_REFUSED, f"record_{e.code}", f"{EXPERIMENT} {why}.") from None
    if day < fig.first_session:
        raise _Refused(R_REFUSED, "before_first_session", f"{day.isoformat()} is before the first session.")
    if fig.superseded_from is not None and day >= fig.superseded_from:
        successor = next((r for r in records if r.id == fig.superseded_by), None)
        if successor is None or successor.status != "ACCEPTED":
            state = "is not in the registry" if successor is None else f"is {successor.status}, not ACCEPTED"
            raise _Refused(
                R_REFUSED,
                "successor_not_accepted",
                f"{EXPERIMENT} names {fig.superseded_by} as its successor, which {state}: {EXPERIMENT} does not close.",
            )
    if getattr(args, "close_only", False) and (fig.superseded_from is None or day < fig.superseded_from):
        # qd-rehearsal's call on a paper-armed day: only the closing report, never a scored session
        raise _Refused(R_REFUSED, "not_closing", f"{EXPERIMENT} does not close on {day.isoformat()}: nothing written.")
    rel = Path("rehearsal") / REHEARSAL_ENGINE / day.isoformat()
    base = args.data / rel
    try:
        mode, owner = _owner_mode(base, day)
    except (OSError, ValueError):
        raise _Refused(R_ERROR, "input_unreadable", "the staging manifest cannot be read.") from None
    folder = args.out / "rehearsal" / REHEARSAL_ENGINE
    archive = folder / "calendars"
    has_lab = False
    raw = b""
    staged: Calendar | None = None
    if mode != "unavailable":
        names = REQUIRED_INPUTS if mode == "normal" else ("calendar.json",)
        missing = [n for n in names if not (base / n).is_file()]
        if missing:
            raise _Refused(R_ERROR, "input_missing", "input missing: " + ", ".join(str(rel / n) for n in missing) + ".")
        try:
            if mode == "normal":
                has_lab = _check_manifest(base, day)
            raw = (base / "calendar.json").read_bytes()
            staged = read_calendar(json.loads(raw.decode("utf-8")), day)
        except (OSError, ValueError) as e:
            if isinstance(e, CalendarError):
                raise _Refused(R_ERROR, "calendar_untrusted", f"the staged calendar cannot be trusted ({e}).") from None
            raise _Refused(
                R_ERROR, "input_unreadable", f"the staged inputs cannot be read ({type(e).__name__})."
            ) from None
    _settle_pending(folder, archive)
    marks = _unavailable_days(archive)
    settled = _settled(folder, day)
    quarantine: list[Path] = []
    disputed = False
    if mode == "normal":
        assert staged is not None
        windows = [*_archived(archive), staged]
    else:
        kept: list[tuple[Path, Calendar]] = []
        for p in sorted(archive.glob("*.json")) if archive.is_dir() else []:
            try:
                c = read_calendar(json.loads(p.read_text(encoding="utf-8")), dt.date.fromisoformat(p.stem))
            except (OSError, ValueError):
                if mode == "unavailable":
                    raise _Refused(
                        R_ERROR,
                        "calendar_archive",
                        f"the archived calendar {p.name} cannot be read: record --calendar-conflict first.",
                    ) from None
                quarantine.append(p)  # unreadable: set aside by the owner's conflict record
                continue
            kept.append((p, c))
        if mode == "conflict":
            assert staged is not None
            # A window that cannot be read, or that disagrees with today's fresh window on a day with no result, is set
            # aside. When the fresh window does not cover `day` and the readable windows left disagree on it (or, one
            # having been unreadable, none is left to cover it), `day` cannot be decided: nothing more is moved (the
            # windows still hold the other days of their span) and `day` is recorded insufficient, which settles it.
            # A weekday no readable window covers is settled the same way, even with nothing to move (a day that once
            # exited 6 and whose windows were set aside would otherwise be named as a gap on every evening).
            for p, c in kept:
                if any(
                    c.kind(d) != staged.kind(d)
                    for d in _days(max(c.start, staged.start), min(c.end, staged.end))
                    if d not in settled
                ):
                    quarantine.append(p)
            day_kinds = {c.kind(day) for p, c in kept if p not in quarantine and c.start <= day <= c.end}
            disputed = (
                day not in settled
                and not staged.start <= day <= staged.end
                and (len(day_kinds) > 1 or (not day_kinds and (bool(quarantine) or day.weekday() < 5)))
            )
        if mode == "unavailable":
            if day.weekday() >= 5:
                raise _Refused(R_REFUSED, "calendar_unavailable_weekend", f"{day.isoformat()} is a weekend day.")
            covering = [c for _, c in kept if c.start <= day <= c.end]
            if covering:
                raise _Refused(
                    R_REFUSED,
                    "calendar_covered",
                    f"an archived calendar covers {day.isoformat()}: it is scored by an ordinary evening, not recorded"
                    " unavailable.",
                )
            marks = marks | {day}
            windows = [c for _, c in kept]
        else:
            if not quarantine and not disputed:
                raise _Refused(
                    R_REFUSED,
                    "calendar_no_conflict",
                    "no archived calendar is unreadable, disputed on this day, or disagrees with today's.",
                )
            assert staged is not None
            windows = [*(c for p, c in kept if p not in quarantine), staged]
    for d in sorted(settled):
        kinds = sorted({c.kind(d) for c in windows if c.start <= d <= c.end} - {"full"})
        if kinds:
            log("calendar_settled_day_differs", day=d.isoformat(), kinds=kinds)  # logged, never judged again
    try:
        cal = union(windows, fig.first_session, day, marks, settled | ({day} if disputed else set()))
    except CalendarGap as e:
        raise _Refused(
            R_REFUSED, "calendar_gap", f"no staged calendar covers {e.day.isoformat()}; the span cannot be read."
        ) from None
    except CalendarError as e:
        raise _Refused(R_ERROR, "calendar_disagrees", f"the archived calendars disagree ({e}).") from None
    kind = cal.kind(day)
    if kind != "full" and mode == "unavailable":
        raise _Refused(R_NOT_A_SESSION, "not_a_full_session", f"{day.isoformat()} is not a full session ({kind}).")
    if kind != "full" and mode == "normal":
        # The calendar read cleanly and agrees with the archive: it is kept, so the next evenings have it.
        _keep(archive, day, raw)
        log("not_a_full_session", kind="rehearsal", engine=REHEARSAL_ENGINE, day=day.isoformat(), exit=R_NOT_A_SESSION)
        _say(f"{day.isoformat()} is not a full session ({kind}); its calendar is archived. Nothing was scored.")
        return R_NOT_A_SESSION
    target = folder / f"{day.isoformat()}.json"
    if target.exists():
        raise _Refused(R_REFUSED, "report_exists", f"the result of {day.isoformat()} is already written, once.")
    later = sorted(p.name for p in folder.glob("*.json") if p.name > target.name) if folder.is_dir() else []
    if later:
        raise _Refused(R_REFUSED, "later_result", f"a later session ({later[-1][:10]}) is already scored.")
    for p in sorted(folder.glob("*.json")):
        with contextlib.suppress(OSError, ValueError, AttributeError):
            if json.loads(p.read_text(encoding="utf-8")).get("experiment_state") == "closed":
                raise _Refused(R_REFUSED, "experiment_ended", f"{EXPERIMENT} is closed ({p.stem}).")
    days = cal.full_sessions(fig.first_session, day)
    if kind != "full":
        days = [*days, day]  # checked as the last day only; nothing is scored for it below
    closing = fig.superseded_from is not None and day >= fig.superseded_from
    if closing:
        assert fig.superseded_from is not None
        days = [d for d in days if d < fig.superseded_from] + [day]
    results = {d: _earlier(args.out, d) for d in days[:-1]}
    before = streak(days[:-1], results, fig)
    if before.state != "running":
        raise _Refused(R_REFUSED, "experiment_ended", f"{EXPERIMENT} already {before.state}.")
    # Every check has passed: only now does an owner's record change the archive. An ordinary evening archives its
    # window only once its result is written (an evening that fails archives nothing).
    stamp = now.astimezone(dt.UTC).strftime("%Y%m%dT%H%M%SZ")
    if mode == "unavailable":
        _write_once(
            archive / "unavailable" / f"{day.isoformat()}.json",
            (json.dumps({"day": day.isoformat(), **owner}, sort_keys=True) + "\n").encode(),
        )
    elif mode == "conflict":
        log("calendar_conflict_recorded", day=day.isoformat(), undecided=disputed, **owner)
        if kind != "full":  # no result to wait for: the archive changes now
            _pend(archive, day, raw, [p.name for p in quarantine], stamp, None)
            _settle_pending(folder, archive)
            _say(f"{day.isoformat()}: the conflicting calendars are set aside; the day is not a full session ({kind}).")
            return R_NOT_A_SESSION
    # The archive changes only after the result: the change is written as one pending record first (atomically), the
    # result next, and the change is applied last. A run cut short in between is finished by the next run (the result
    # is there) or dropped (it is not), so the archive never changes without its result.
    if mode != "unavailable":
        _pend(archive, day, raw, [p.name for p in quarantine], stamp, target.name)
    if closing:
        try:
            closed_code = _closed_report(target, day, before, now)
        except RehearsalError:
            log("report_invalid", kind="rehearsal", engine=REHEARSAL_ENGINE, day=day.isoformat())
            _settle_pending(folder, archive)
            return R_REPORT
        _settle_pending(folder, archive)
        return closed_code
    if mode != "normal":
        code = f"calendar_{mode}"
        r0 = SessionResult(day, "insufficient", insufficient=code)
        results[day] = ("insufficient", 0)
        st0 = streak(days, results, fig)
        try:
            write_rehearsal(target, rehearsal_doc(r0, st0, now))
        except RehearsalError:
            log("report_invalid", kind="rehearsal", engine=REHEARSAL_ENGINE, day=day.isoformat())
            _settle_pending(folder, archive)
            return R_REPORT
        _settle_pending(folder, archive)
        log("rehearsal_scored", day=day.isoformat(), verdict="insufficient", insufficient=code, **owner)
        _say(f"{day.isoformat()}: insufficient ({code}), recorded by the owner; the streak starts again.")
        return R_INSUFFICIENT
    # QD-EXP-0003's switch strikes only its departure from QD-DEC-0001 rule 2. page_lost_fail_closed is QD-DEC-0004's
    # own safety difference: it explains only when QD-DEC-0004 is ACCEPTED and lists it in its own decision_changes,
    # and no other record's list can supply it
    own = {k: v for k, v in changes.items() if k != PAGE_LOST_CODE}
    safety_list = decision_changes(records, SAFETY_RECORD)
    accepted_safety = any(r.id == SAFETY_RECORD and r.status == "ACCEPTED" for r in records)
    safety = {PAGE_LOST_CODE: safety_list[PAGE_LOST_CODE]} if accepted_safety and PAGE_LOST_CODE in safety_list else {}
    explain = {**(own if fig.explain_with_decision_changes else {}), **safety}
    try:
        journal = _lines(base / "clone-journal.jsonl")
        lab = _lines(base / "lab.jsonl") if has_lab else None
        clone_path = base / "clone-decisions.jsonl"
        clone = _lines(clone_path) if clone_path.is_file() else None
        execution = _lines(base / "execution-control.jsonl")
        r = score_session(day, lab, clone, journal, execution, explain)
        if r.verdict != "insufficient":
            live_path = args.data / "decisions" / "live" / REHEARSAL_ENGINE / f"{day.isoformat()}.jsonl"
            paper_path = args.data / "decisions" / "paper" / REHEARSAL_ENGINE / f"{day.isoformat()}.jsonl"
            _write_jsonl(live_path, r.live_rows)
            _write_jsonl(paper_path, r.paper_rows)
            # QD-EXP-0003: a registered decision change explains a difference here (the record's departure from rule
            # 2), unless the owner struck it: then drift registers execution's codes only
            ddays = compare_decisions(
                _decisions(live_path, REHEARSAL_ENGINE),
                _decisions(paper_path, REHEARSAL_ENGINE),
                {**{k: v for k, v in registered.items() if k != PAGE_LOST_CODE}, **explain},
            )
            write_report(
                args.out / "drift" / REHEARSAL_ENGINE / f"{day.isoformat()}.json",
                drift_report(REHEARSAL_ENGINE, [d for d in ddays if d.day == day], now),
            )
        results[day] = (r.verdict, r.matched)
        st = streak(days, results, fig)
        write_rehearsal(target, rehearsal_doc(r, st, now))
        _settle_pending(folder, archive)
    except RehearsalError:
        log("report_invalid", kind="rehearsal", engine=REHEARSAL_ENGINE, day=day.isoformat())
        return R_REPORT
    except ReportError:
        log("report_invalid", kind="drift", engine=REHEARSAL_ENGINE, day=day.isoformat())
        return R_REPORT
    except (OSError, DriftError, ValueError) as e:
        raise _Refused(R_ERROR, "input_unreadable", f"an input or an output failed ({type(e).__name__}).") from None
    log(
        "rehearsal_scored",
        day=day.isoformat(),
        verdict=r.verdict,
        insufficient=r.insufficient,
        paper_entries=r.paper_entries,
        matched=r.matched,
        explained=r.explained,
        explained_by=r.explained_by,
        whole_day_codes=r.whole_day_codes,
        unexplained=r.unexplained,
        quantdesk_only=r.quantdesk_only,
        streak_sessions=st.sessions,
        streak_matched_entries=st.matched,
        failed_sessions=st.failed_sessions,
        experiment_state=st.state,
    )
    why = f" ({r.insufficient})" if r.insufficient else ""
    _say(
        f"{day.isoformat()}: {r.verdict}{why}; paper-desk entries {r.paper_entries}, matched {r.matched}, explained "
        f"{r.explained}, unexplained {r.unexplained}, QuantDesk only {r.quantdesk_only}"
        f"{'; whole-day codes ' + ','.join(r.whole_day_codes) if r.whole_day_codes else ''}; streak {st.sessions} "
        f"sessions, {st.matched} matched entries; failed sessions {st.failed_sessions}; experiment {st.state}."
    )
    return {"pass": R_PASS, "fail": R_FAIL}.get(r.verdict, R_INSUFFICIENT)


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
    hp = sub.add_parser("rehearsal", help="QD-EXP-0003: score one session of the disarmed rehearsal")
    hp.add_argument("--date", type=dt.date.fromisoformat, help="session date (default: today, New York)")
    hp.add_argument(
        "--close-only",
        action="store_true",
        help="write QD-EXP-0003's closing report on a day from superseded_from on; refuse (2) any other day",
    )
    ap4 = sub.add_parser(
        "armed", help="QD-EXP-0004 and QD-EXP-0005: score one armed paper session of the Options Clone"
    )
    ap4.add_argument("--date", type=dt.date.fromisoformat, help="session date (default: today, New York)")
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
    if args.cmd == "rehearsal":
        return _rehearsal(args, stamp, registered, decision_changes(records), records)
    if args.cmd == "armed":
        from quantdesk_research.rehearsal.armed_job import run as armed_run

        code, line = armed_run(args.data, args.out, args.date or stamp.astimezone(NY).date(), records)
        log("armed_scored", day=(args.date or stamp.astimezone(NY).date()).isoformat(), exit=code)
        _say(line)
        return code
    if args.cmd == "replay":
        return _replay(args, stamp, registered, decision_changes(records))
    day = args.date or stamp.astimezone(NY).date()
    window = paper_window(records)
    if window is None:  # the paper window cannot be read: no day can be told live
        log("registry_unreadable", issues=0, registered=len(registered), window="unreadable")
        return EXIT_UNREADABLE
    return _job(args.cmd, args.data, args.out, day, stamp, registered, window)
