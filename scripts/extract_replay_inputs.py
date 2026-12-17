"""Turn restored production files into the replay layout of docs/replay-inputs.md, one session directory at a time.

    python scripts/extract_replay_inputs.py gap_hunter    --raw <restored> --out <replay-inputs> --cut-date YYYY-MM-DD \
        --calendar market-calendar.json --trial <journal trial id>=rotation [--trial ...] --funnel funnel.yaml \
        --bars-feed sip --session YYYY-MM-DD [--session ...]
    python scripts/extract_replay_inputs.py options_clone --raw <restored> --out <replay-inputs> --cut-date YYYY-MM-DD \
        --calendar market-calendar.json --bars-feed sip --session YYYY-MM-DD [--session ...]

What it reads (all read-only, under --raw; docs/replay-extraction.md says where each comes from):

  gap_hunter      data/live/smallcap_journal.jsonl            the stock desk's journal (one file, every session)
                  data/candidates_live/<date>.parquet         the 09:25 pool
                  data/pm_bars_live/<date>.parquet            the pool names' pre-market bars
                  fetched/<date>/bars/<SYMBOL>.json|.jsonl    1-minute SIP bars the owner fetched
                  fetched/<date>/quotes/<SYMBOL>.json|.jsonl  SIP quotes the owner fetched (else the journal's nbbo)
  options_clone   data/live/options_journal.jsonl             the clone's journal
                  var/options/decisions/<date>.jsonl          one decision line per name per finished bar
                  var/options/plans/plan_<date>-O-<n>.json    the entered trades (their stop and target levels)
                  fetched/<date>/bars/<ROOT>.json|.jsonl      1-minute SIP bars of the names and SPY
                  tape/<date>/option-*.parquet                the lab tape's option quotes (OPRA)
                  tape/<date>/open_interest-*.parquet         the lab tape's open interest
                  editions/<date>.json                        the dashboard's options edition copies for the session
                                                              (the levels production read at arm time)
                  marks/<date>.json                           {root: [{name, price, strong}]} from the engine's helper,
                                                              for names whose levels came from daily bars
                  events/<date>/macro_events.csv, earnings.csv  the event files at the release the session ran

It writes <out>/<engine>/<date>/{manifest.json, plan.json, bars/, quotes/, reference_trace.json} and a counts-only
summary at <out>/<engine>/extraction/<date>.json. A session that cannot be converted is skipped with a code, never
half-written. No credential is read here; the owner fetches with their own tools (the document gives the commands).
Nothing here prints a symbol, a price or a row of a journal.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
from collections.abc import Iterable, Mapping, Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
MANIFEST_SCHEMA = "quantdesk/replay-session"
TRACE_SCHEMA = "quantdesk/decision-trace"
ENGINES = ("gap_hunter", "options_clone")
SESSION_OPEN, SESSION_END = dt.time(4, 0), dt.time(20, 0)
GAP_CODES = ("e1", "e2", "e3", "e4")  # the gap entry rules; the later momentum rules (m1, m2) are not ported
GAP_EVENTS = ("signal_blocked", "entry_placed", "entry_not_placed")
# the clone's state blocks: production's runner holds them and names them in each decision line's gates
STATE_BLOCKS = ("kill", "latch", "off", "open-position", "loss-pause", "cooldown", "stalled")
_CODE = re.compile(r"[^a-z0-9]+")
_SYMBOL = re.compile(r"^[A-Z0-9][A-Z0-9._-]{0,20}$")
_OCC = re.compile(r"^(?P<root>[A-Z]{1,6})(?P<yy>\d{2})(?P<mm>\d{2})(?P<dd>\d{2})(?P<cp>[CP])(?P<k>\d{8})$")


class Skip(Exception):
    """The session cannot be converted. `code` is short and lowercase; the text carries no symbol or price."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(code if not detail else f"{code}: {detail}")
        self.code = code


# ---- small helpers ---------------------------------------------------------------------------------------------------
def code(text: Any, fallback: str = "unknown") -> str:
    """The harness's code form (lowercase snake), as quantdesk_gap_hunter.decider._code builds it."""
    c = _CODE.sub("_", str(text).lower()).strip("_")[:41].rstrip("_")
    if len(c) < 2 or not c[0].isalpha():
        return fallback
    return c


def when(v: Any) -> dt.datetime | None:
    """An aware datetime from an ISO string (a `T` or a space, `Z` or an offset), in UTC; None otherwise."""
    if isinstance(v, dt.datetime):
        return v.astimezone(dt.UTC) if v.tzinfo else None
    if not isinstance(v, str) or len(v) < 16:
        return None
    s = v.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        t = dt.datetime.fromisoformat(s)
    except ValueError:
        return None
    return t.astimezone(dt.UTC) if t.tzinfo else None


def num(v: Any) -> float | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float, Decimal)):
        f = float(v)
        return f if math.isfinite(f) else None
    if isinstance(v, str):
        try:
            f = float(v)
        except ValueError:
            return None
        return f if math.isfinite(f) else None
    return None


def dec(v: Any) -> str | None:
    """A price as the trace carries it: a decimal string with the digits the source had, or None."""
    f = num(v)
    return None if f is None else repr(round(f, 6))


def inside(t: dt.datetime, session: dt.date) -> bool:
    local = t.astimezone(NY)
    return local.date() == session and SESSION_OPEN <= local.time() <= SESSION_END


def jsonable(v: Any) -> Any:
    """Plain JSON from what parquet and pandas give back: dates as ISO strings, NaN as null, arrays as lists."""
    if v is None or isinstance(v, (bool, int, str)):
        return v
    if isinstance(v, float):
        return v if math.isfinite(v) else None
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, dt.datetime):
        return v.isoformat()
    if isinstance(v, dt.date):
        return v.isoformat()
    if isinstance(v, Mapping):
        return {str(k): jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [jsonable(x) for x in v]
    if hasattr(v, "tolist"):
        return jsonable(v.tolist())
    if hasattr(v, "item"):
        return jsonable(v.item())
    return str(v)


def read_jsonl_counted(path: Path) -> tuple[list[dict[str, Any]], int]:
    """(rows, torn lines): a line that is not a JSON object (a torn write) is read past and counted, never silently."""
    out: list[dict[str, Any]] = []
    torn = 0
    try:
        with path.open(encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except ValueError:
                    torn += 1  # a torn line: the hash chain reports it, the extraction reads past it and counts it
                    continue
                if isinstance(row, dict):
                    out.append(row)
                else:
                    torn += 1
    except OSError as e:
        raise Skip("unreadable", path.name) from e
    return out, torn


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return read_jsonl_counted(path)[0]


def read_parquet_rows(path: Path) -> list[dict[str, Any]]:
    try:
        import pyarrow.parquet as pq
    except ImportError as e:  # pragma: no cover - the dev requirements install it
        raise Skip("pyarrow_missing") from e
    try:
        rows: list[dict[str, Any]] = pq.read_table(path).to_pylist()
    except (OSError, ValueError) as e:
        raise Skip("unreadable", path.name) from e
    return rows


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def converter_commit(root: Path) -> str:
    """The commit of this repository the manifest records, or `unknown` (a copy outside git)."""
    try:
        out = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True, timeout=10, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    sha = out.stdout.strip()
    return sha if out.returncode == 0 and len(sha) == 40 else "unknown"


# ---- the market calendar -------------------------------------------------------------------------------------------
class Calendar:
    """The dashboard's market-calendar.json of production: regular sessions and the half days' closes."""

    def __init__(self, path: Path) -> None:
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise Skip("calendar_unreadable") from e
        sessions = doc.get("sessions") if isinstance(doc, dict) else None
        if not isinstance(sessions, list) or not sessions:
            raise Skip("calendar_unreadable")
        self.sessions = sorted(str(s) for s in sessions)
        self.closes: dict[str, str] = {}
        for h in doc.get("half_days") or []:
            if isinstance(h, dict) and isinstance(h.get("close_et"), str):
                self.closes[str(h.get("date"))] = h["close_et"]

    def is_session(self, day: dt.date) -> bool:
        return day.isoformat() in self.sessions

    def close(self, day: dt.date) -> str:
        return self.closes.get(day.isoformat(), "16:00")

    def half_day(self, day: dt.date) -> bool:
        return day.isoformat() in self.closes

    def next_session(self, day: dt.date) -> dt.date:
        for s in self.sessions:
            if s > day.isoformat():
                return dt.date.fromisoformat(s)
        raise Skip("calendar_ends", day.isoformat())


# ---- bars and quotes the owner fetched -----------------------------------------------------------------------------
def _alpaca_rows(doc: Any, key: str, symbol: str) -> list[dict[str, Any]]:
    """The rows of one symbol from an Alpaca data answer, whichever shape the endpoint used."""
    if isinstance(doc, list):
        return [r for r in doc if isinstance(r, dict)]
    if not isinstance(doc, dict):
        return []
    body = doc.get(key)
    if isinstance(body, list):
        return [r for r in body if isinstance(r, dict)]
    if isinstance(body, dict):
        rows = body.get(symbol)
        return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
    return []


def fetched(raw: Path, session: dt.date, kind: str) -> dict[str, list[dict[str, Any]]]:
    """{symbol: rows} from fetched/<date>/<kind>/<SYMBOL>.json (Alpaca pages, possibly several concatenated as a
    JSON list) or .jsonl (already one row a line). Rows are returned as read; the caller shapes them."""
    folder = raw / "fetched" / session.isoformat() / kind
    out: dict[str, list[dict[str, Any]]] = {}
    if not folder.is_dir():
        return out
    for p in sorted(folder.iterdir()):
        if p.suffix not in (".json", ".jsonl") or not _SYMBOL.match(p.stem):
            continue
        rows: list[dict[str, Any]] = []
        if p.suffix == ".jsonl":
            rows = read_jsonl(p)
        else:
            try:
                doc = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError) as e:
                raise Skip("unreadable", p.name) from e
            pages = (
                doc if isinstance(doc, list) and doc and all(isinstance(x, dict) and kind in x for x in doc) else [doc]
            )
            for page in pages:
                rows += _alpaca_rows(page, kind, p.stem)
        out[p.stem] = out.get(p.stem, []) + rows
    return out


def bar_lines(rows: Iterable[Mapping[str, Any]], session: dt.date) -> tuple[list[str], int]:
    """Harness bar lines from Alpaca bar rows (t, o, h, l, c, v), sorted; the count of rows left out."""
    kept: list[tuple[dt.datetime, str]] = []
    dropped = 0
    for r in rows:
        t = when(r.get("t"))
        o, h, lo, c = (num(r.get(k)) for k in ("o", "h", "l", "c"))
        v = r.get("v")
        if t is None or not inside(t, session) or None in (o, h, lo, c) or not isinstance(v, (int, float)):
            dropped += 1
            continue
        line = json.dumps({"t": t.isoformat(), "o": repr(o), "h": repr(h), "l": repr(lo), "c": repr(c), "v": int(v)})
        kept.append((t, line))
    kept.sort(key=lambda x: x[0])
    return [line for _, line in kept], dropped


def quote_lines(rows: Iterable[Mapping[str, Any]], session: dt.date) -> tuple[list[str], int]:
    """Harness quote lines from Alpaca quote rows (t, bp, ap, bs, as) or harness rows, sorted."""
    kept: list[tuple[dt.datetime, str]] = []
    dropped = 0
    for r in rows:
        t = when(r.get("t"))
        bp, ap = num(r.get("bp")), num(r.get("ap"))
        if t is None or not inside(t, session) or bp is None or ap is None:
            dropped += 1
            continue
        bs, as_ = r.get("bs"), r.get("as")
        line = json.dumps(
            {
                "t": t.isoformat(),
                "bp": repr(bp),
                "ap": repr(ap),
                "bs": int(bs) if isinstance(bs, (int, float)) and bs >= 0 else 0,
                "as": int(as_) if isinstance(as_, (int, float)) and as_ >= 0 else 0,
            }
        )
        kept.append((t, line))
    kept.sort(key=lambda x: x[0])
    return [line for _, line in kept], dropped


# ---- writing one session -------------------------------------------------------------------------------------------
class SessionWriter:
    """Builds a session directory in a staging folder and moves it into place whole, with its manifest last."""

    def __init__(self, out: Path, engine: str, session: dt.date) -> None:
        self.final = out / engine / session.isoformat()
        self.stage = out / engine / f".{session.isoformat()}.staging"
        self.engine, self.session = engine, session
        if self.stage.exists():
            shutil.rmtree(self.stage)
        self.stage.mkdir(parents=True)

    def write_text(self, rel: str, text: str) -> None:
        p = self.stage / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def write_json(self, rel: str, doc: Any) -> None:
        self.write_text(rel, json.dumps(doc, indent=1, sort_keys=True) + "\n")

    def finish(self, cut_date: str, feeds: Mapping[str, str], extraction: Mapping[str, Any]) -> None:
        files = {
            p.relative_to(self.stage).as_posix(): sha256_file(p)
            for p in sorted(self.stage.rglob("*"))
            if p.is_file() and p.name != "manifest.json"
        }
        manifest = {
            "schema": MANIFEST_SCHEMA,
            "schema_version": 1,
            "engine": self.engine,
            "session": self.session.isoformat(),
            "cut_date": cut_date,
            "feeds": dict(feeds),
            "files": files,
            "extraction": dict(extraction),
        }
        self.write_json("manifest.json", manifest)
        if self.final.exists():
            raise Skip("already_extracted")
        self.stage.rename(self.final)

    def abandon(self) -> None:
        if self.stage.exists():
            shutil.rmtree(self.stage)


def trace_doc(
    engine: str,
    session: dt.date,
    candidates: Sequence[tuple[str, int]],
    signals: Sequence[tuple[str, str, dt.datetime]],
    entries: Sequence[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "schema": TRACE_SCHEMA,
        "schema_version": 1,
        "engine": engine,
        "session": session.isoformat(),
        "candidates": [{"key": k, "rank": r} for k, r in candidates],
        "signals": [{"key": k, "code": c, "at": t.isoformat()} for k, c, t in signals],
        "entries": list(entries),
        "execution_notes": [],
    }


# ---- Gap Hunter ----------------------------------------------------------------------------------------------------
def gap_session_rows(journal: Sequence[Mapping[str, Any]], session: dt.date) -> list[Mapping[str, Any]]:
    return [r for r in journal if str(r.get("day", ""))[:10] == session.isoformat()]


def gap_plan(
    rows: Sequence[Mapping[str, Any]],
    session: dt.date,
    cal: Calendar,
    trial_map: Mapping[str, str],
    pool: Sequence[Mapping[str, Any]] | None,
    pm_bars: Sequence[Mapping[str, Any]] | None,
    funnel: Mapping[str, Any] | None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """(plan.json, counts) for the stock engine, from the `armed` row, the calendar and the morning pool."""
    armed = [r for r in rows if r.get("event") == "armed"]
    if not armed:
        raise Skip("no_armed_row")
    a = armed[0]
    if a.get("stock_feed") != "sip":
        raise Skip("feed_not_allowed")
    trial = str(a.get("trial", ""))
    if trial not in trial_map:
        raise Skip("trial_not_ported")
    plan: dict[str, Any] = {
        "calendar": {
            "open": "09:30",
            "close": cal.close(session),
            "next_session": cal.next_session(session).isoformat(),
        },
        "switched_on": [trial_map[trial]],
    }
    counts: dict[str, Any] = {"armed_rows": len(armed), "pool_rows": 0, "pm_bar_rows": 0}
    virtual = a.get("virtual")
    if isinstance(virtual, Mapping) and num(virtual.get("equity")) is not None:
        plan["budget_usd"] = num(virtual.get("equity"))
    if pool is not None:
        clean = [{str(k): jsonable(v) for k, v in r.items()} for r in pool]
        by_symbol: dict[str, list[dict[str, Any]]] = {}
        for b in pm_bars or []:
            sym = str(b.get("symbol", ""))
            t = when(b.get("t"))
            if not sym or t is None:
                continue
            by_symbol.setdefault(sym, []).append(
                {"t": t.isoformat(), **{k: jsonable(b.get(k)) for k in ("o", "h", "l", "c", "v")}}
            )
        for v in by_symbol.values():
            v.sort(key=lambda x: str(x["t"]))
        plan["pool"] = {"day": session.isoformat(), "rows": clean, "pm_bars": by_symbol}
        counts["pool_rows"], counts["pm_bar_rows"] = len(clean), sum(len(v) for v in by_symbol.values())
    if funnel is not None:
        plan["funnel"] = dict(funnel)
    return plan, counts


def gap_reference(
    rows: Sequence[Mapping[str, Any]], session: dt.date, trial_map: Mapping[str, str]
) -> tuple[dict[str, Any], dict[str, Any]]:
    """The reference trace of the stock engine from its journal rows, and counts.

    Candidates: the `gap_names` row (the rotation rule) or the `gap_primary` row (the gap rule). Signals and entry
    decisions: the gap rows (`code` e1 to e4) of the ported trials, first row per (name, signal bar) as the engine
    keeps them; `entry_placed` enters, anything else does not, with the first blocker's code as the reason."""
    names: list[tuple[str, int]] = []
    primary = next((r for r in rows if r.get("event") == "gap_primary"), None)
    gap_names = next((r for r in rows if r.get("event") == "gap_names"), None)
    if gap_names is not None and isinstance(gap_names.get("names"), list):
        names = [(str(s), int(k)) for k, s in gap_names["names"]]
    elif primary is not None and primary.get("symbol"):
        names = [(str(primary["symbol"]), 1)]
    signals: dict[tuple[str, str, dt.datetime], tuple[str, str, dt.datetime]] = {}
    entries: dict[tuple[str, dt.datetime], dict[str, Any]] = {}
    counts = {"gap_rows": 0, "rows_other_trial": 0, "rows_bad_time": 0, "repeat_rows": 0, "momentum_rows": 0}
    for r in rows:
        if r.get("event") not in GAP_EVENTS:
            continue
        if str(r.get("code", "")) not in GAP_CODES:
            counts["momentum_rows"] += 1
            continue
        if str(r.get("trial", "")) not in trial_map:
            counts["rows_other_trial"] += 1
            continue
        at = when(r.get("signal_t"))
        if at is None or not inside(at, session) or not r.get("symbol"):
            counts["rows_bad_time"] += 1
            continue
        counts["gap_rows"] += 1
        key, c = str(r["symbol"]), code(r.get("code"), "gap")
        signals.setdefault((key, c, at), (key, c, at))
        if (key, at) in entries:
            counts["repeat_rows"] += 1
            continue
        enter = r.get("event") == "entry_placed"
        blockers = r.get("blockers") or []
        if enter:
            reason = "placed"
        elif isinstance(blockers, list) and blockers:
            reason = code(str(blockers[0]).split(":")[0])
        else:
            reason = code(r.get("detail", "not_placed"), "not_placed")
        entries[(key, at)] = {
            "key": key,
            "at": at.isoformat(),
            "enter": enter,
            "reason": reason,
            "side": "long",
            "entry_level": dec(r.get("trigger")),
            "stop_level": dec(r.get("stop")),
            "target_level": None,
        }
    doc = trace_doc("gap_hunter", session, names, list(signals.values()), list(entries.values()))
    counts |= {"candidates": len(names), "signals": len(signals), "entries": len(entries)}
    return doc, counts


def gap_journal_quotes(rows: Sequence[Mapping[str, Any]], session: dt.date) -> dict[str, list[dict[str, Any]]]:
    """Quotes the journal recorded with its gap rows: `nbbo` at the row's time less `quote_age_s` (the quote's own
    time). Used only when no fetched quotes exist for the name; the manifest says so."""
    out: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        if r.get("event") not in GAP_EVENTS or str(r.get("code", "")) not in GAP_CODES:
            continue
        q, ts, age = r.get("nbbo"), when(r.get("ts")), num(r.get("quote_age_s"))
        if not isinstance(q, list) or len(q) != 2 or ts is None or not r.get("symbol"):
            continue
        t = ts - dt.timedelta(seconds=age or 0.0)
        out.setdefault(str(r["symbol"]), []).append({"t": t.isoformat(), "bp": q[0], "ap": q[1], "bs": 0, "as": 0})
    return out


def extract_gap(args: argparse.Namespace, session: dt.date, cal: Calendar, commit: str) -> dict[str, Any]:
    raw: Path = args.raw
    journal, journal_torn = read_jsonl_counted(raw / "data" / "live" / "smallcap_journal.jsonl")
    rows = gap_session_rows(journal, session)
    if not rows:
        raise Skip("no_journal_rows")
    trial_map: dict[str, str] = dict(args.trial or [])
    pool_path = raw / "data" / "candidates_live" / f"{session.isoformat()}.parquet"
    pm_path = raw / "data" / "pm_bars_live" / f"{session.isoformat()}.parquet"
    pool = read_parquet_rows(pool_path) if pool_path.is_file() else None
    pm = read_parquet_rows(pm_path) if pm_path.is_file() else None
    funnel = None
    if args.funnel is not None:
        import yaml

        loaded = yaml.safe_load(Path(args.funnel).read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            raise Skip("funnel_unreadable")
        funnel = loaded
    plan, counts = gap_plan(rows, session, cal, trial_map, pool, pm, funnel)
    reference, rcounts = gap_reference(rows, session, trial_map)
    bars = fetched(raw, session, "bars")
    quotes = fetched(raw, session, "quotes")
    if not bars:
        raise Skip("no_bars")
    w = SessionWriter(args.out, "gap_hunter", session)
    try:
        w.write_json("plan.json", plan)
        w.write_json("reference_trace.json", reference)
        bcount = qcount = dropped = 0
        for sym, brows in bars.items():
            lines, d = bar_lines(brows, session)
            dropped += d
            if lines:
                w.write_text(f"bars/{sym}.jsonl", "\n".join(lines) + "\n")
                bcount += len(lines)
        source = "sip_fetched" if quotes else "journal_nbbo"
        if not quotes:
            quotes = gap_journal_quotes(rows, session)
        for sym, qrows in quotes.items():
            lines, d = quote_lines(qrows, session)
            dropped += d
            if lines:
                w.write_text(f"quotes/{sym}.jsonl", "\n".join(lines) + "\n")
                qcount += len(lines)
        extraction = {
            "converter": commit,
            "sources": {
                "bars": f"{args.bars_feed}_fetched",
                "quotes": source,
                "pool": "backup" if pool is not None else "absent",
                "pm_bars": "backup" if pm is not None else "absent",
                "funnel": "engine_config" if funnel is not None else "engine_default",
            },
            "counts": {
                **counts,
                **rcounts,
                "bar_rows": bcount,
                "quote_rows": qcount,
                "rows_outside_session": dropped,
                "journal_torn_lines": journal_torn,
            },
        }
        w.finish(args.cut_date, {"stocks": "sip"}, extraction)
    except BaseException:
        w.abandon()
        raise
    return extraction


# ---- Options clone -------------------------------------------------------------------------------------------------
def clone_session_rows(journal: Sequence[Mapping[str, Any]], session: dt.date) -> list[Mapping[str, Any]]:
    day = session.isoformat()
    return [r for r in journal if str(r.get("session", r.get("day", "")))[:10] == day or _row_day(r) == day]


def _row_day(r: Mapping[str, Any]) -> str:
    t = when(r.get("ts"))
    return t.astimezone(NY).date().isoformat() if t else ""


def bar_end(session: dt.date, hhmm: str) -> dt.datetime | None:
    try:
        h, m = (int(x) for x in str(hhmm).split(":"))
        return dt.datetime.combine(session, dt.time(h, m), NY).astimezone(dt.UTC)
    except ValueError:
        return None


def read_events(folder: Path | None) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The macro and earnings rows of production's event files (comment lines skipped), as the engine reads them."""

    def rows(name: str) -> list[dict[str, Any]]:
        if folder is None:
            return []
        p = folder / name
        if not p.is_file():
            raise Skip("events_missing", name)
        with p.open(encoding="utf-8", newline="") as fh:
            lines = [ln for ln in fh if not ln.lstrip().startswith("#")]
        return [dict(r) for r in csv.DictReader(lines)]

    return rows("macro_events.csv"), rows("earnings.csv")


def tape_quotes(
    raw: Path, session: dt.date, wanted: Mapping[str, dt.date]
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, dict[str, Any]], int]:
    """({OCC: quote rows}, {OCC: {volume, open_interest}}, rows left out) from the lab tape's parts for the names'
    expiries. A row is a change of quote; the engine takes the latest at or before its decision time."""
    folder = raw / "tape" / session.isoformat()
    quotes: dict[str, list[dict[str, Any]]] = {}
    info: dict[str, dict[str, Any]] = {}
    dropped = 0
    if not folder.is_dir():
        return quotes, info, dropped

    def wanted_contract(sym: Any) -> bool:
        m = _OCC.match(str(sym))
        if m is None or m["root"] not in wanted:
            return False
        try:
            exp = dt.date(2000 + int(m["yy"]), int(m["mm"]), int(m["dd"]))
        except ValueError:
            return False
        return exp == wanted[m["root"]]

    for p in sorted(folder.glob("option-*.parquet")):
        for r in read_parquet_rows(p):
            sym = r.get("symbol")
            if not wanted_contract(sym):
                continue
            t = when(r.get("quote_ts"))
            bid, ask = num(r.get("bid")), num(r.get("ask"))
            if t is None or not inside(t, session):
                dropped += 1
                continue
            quotes.setdefault(str(sym), []).append(
                {
                    "t": t.isoformat(),
                    "bp": bid or 0.0,
                    "ap": ask or 0.0,
                    "bs": r.get("bid_size"),
                    "as": r.get("ask_size"),
                }
            )
            vol = num(r.get("volume"))
            if vol is not None:
                ci = info.setdefault(str(sym), {"volume": 0, "open_interest": 0})
                ci["volume"] = max(int(ci["volume"]), int(vol))
    for p in sorted(folder.glob("open_interest-*.parquet")):
        for r in read_parquet_rows(p):
            sym = r.get("symbol")
            oi = num(r.get("open_interest"))
            if wanted_contract(sym) and oi is not None:
                ci = info.setdefault(str(sym), {"volume": 0, "open_interest": 0})
                ci["open_interest"] = max(int(ci["open_interest"]), int(oi))  # QD-DEC-0003: the day maximum
    return quotes, info, dropped


def edition_marks(ticker: Mapping[str, Any], levels_cfg: Mapping[str, Any]) -> list[tuple[str, float, bool]]:
    """The marks production took from one edition ticker: the wanted named levels, strong when named so in the
    engine's config or a member of a big zone. The same reading production applied to the edition it fetched."""
    wanted = [str(n) for n in levels_cfg.get("names", [])]
    strong = {str(n) for n in levels_cfg.get("strong", [])}
    zones = [z for z in ticker.get("zones") or [] if isinstance(z, Mapping)]
    big = {str(m) for z in zones if z.get("big") for m in (z.get("members") or [])}
    out: list[tuple[str, float, bool]] = []
    for x in ticker.get("levels") or []:
        if not isinstance(x, Mapping):
            continue
        name, px = str(x.get("name")), num(x.get("price"))
        if px is None or px <= 0:
            raise Skip("edition_malformed")
        if name in wanted:
            out.append((name, px, name in strong or name in big))
    if not out:
        raise Skip("edition_malformed")
    return out


def read_edition(
    path: Path, arm_ts: dt.datetime | None, session: dt.date
) -> tuple[dict[str, Mapping[str, Any]], dict[str, Any]]:
    """({root: ticker}, counts) from the session's edition file: one edition copy document (`stocksdelta/edition-copy`)
    or a list of them. QD-DEC-0003: the edition production read is "the latest received at or before the arm", and
    nothing else. A copy without a readable `received_at` (or a bare edition) is unstamped and never chosen; with no
    stamped copy at or before the arm the session is refused (`edition_after_arm`), never read from a later copy. The
    chosen edition must be the session's own, as the live runner requires (`ed["session"] == session`)."""
    if arm_ts is None:
        raise Skip("arm_missing")
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise Skip("edition_unreadable") from e
    copies = doc if isinstance(doc, list) else [doc]
    stamped: list[tuple[dt.datetime, Mapping[str, Any]]] = []
    unstamped = 0
    for c in copies:
        if not isinstance(c, Mapping):
            continue
        if isinstance(c.get("edition"), Mapping):
            t = when(c.get("received_at"))
            if t is None:
                unstamped += 1
            else:
                stamped.append((t, c["edition"]))
        elif "tickers" in c:
            unstamped += 1  # a bare edition carries no receipt time: what the arm read cannot be shown from it
    if not stamped:
        raise Skip("edition_unstamped" if unstamped else "edition_unreadable")
    before = [x for x in stamped if x[0] <= arm_ts]
    if not before:
        raise Skip("edition_after_arm")
    _, ed = max(before, key=lambda x: x[0])
    if "session" in ed and str(ed.get("session")) != session.isoformat():
        raise Skip("edition_wrong_session")
    counts: dict[str, Any] = {
        "edition_copies": len(stamped) + unstamped,
        "edition_copies_unstamped": unstamped,
        "edition_copies_after_arm": len(stamped) - len(before),
    }
    tickers = {str(t.get("symbol")): t for t in (ed.get("tickers") or []) if isinstance(t, Mapping) and t.get("symbol")}
    return tickers, counts


def clone_plan(
    rows: Sequence[Mapping[str, Any]],
    session: dt.date,
    cal: Calendar,
    marks: Mapping[str, Any] | None,
    events: tuple[list[dict[str, Any]], list[dict[str, Any]]],
    decisions: Sequence[Mapping[str, Any]],
    contracts: Mapping[str, Mapping[str, Any]],
    edition: Mapping[str, Mapping[str, Any]] | None = None,
    levels_cfg: Mapping[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """(plan.json, counts): the names and their expiries from the `names` row; the marks as production took them,
    per name from the `names` row's `level_source`: the session's edition copy (`edition`) with the recorded
    pre-market high and low, or the owner's helper (`tape`, checked against that row); the event rows; the half-day
    flag; and production's state blocks per name and bar lifted from the decision lines (an open position, a pause,
    a latch: execution state the engine must be told, since a replay has no fills)."""
    armed = next((r for r in rows if r.get("event") == "armed"), None)
    if armed is None:
        raise Skip("no_armed_row")
    if armed.get("feed") != "opra" or armed.get("stock_feed") != "sip":
        raise Skip("feed_not_allowed")
    names_row = next((r for r in rows if r.get("event") == "names"), None)
    if names_row is None or not isinstance(names_row.get("names"), list):
        raise Skip("no_names_row")
    names = sorted(str(n) for n in names_row["names"])
    expiries = {str(k): str(v) for k, v in (names_row.get("expiries") or {}).items() if str(k) in names}
    if set(expiries) != set(names):
        raise Skip("expiries_missing")
    plan: dict[str, Any] = {
        "names": names,
        "expiry": expiries,
        "expiry_days": [r for r in names if expiries[r] == session.isoformat()],
        "half_day": cal.half_day(session),
        "macro": events[0],
        "earnings": events[1],
        "contracts": {k: dict(v) for k, v in contracts.items()},
        "marks": {},
        "state_blocks": {},
    }
    counts: dict[str, Any] = {
        "names": len(names),
        "marks_from_edition": 0,
        "marks_from_helper": 0,
        "marks_checked": 0,
        "state_block_bars": 0,
    }
    source = {str(k): str(v) for k, v in (names_row.get("level_source") or {}).items()}
    pm = next((r for r in rows if r.get("event") == "premarket"), None)
    high_low = pm.get("high_low") if isinstance(pm, Mapping) and isinstance(pm.get("high_low"), Mapping) else {}
    for root in names:
        hl = high_low.get(root) if isinstance(high_low, Mapping) else None
        # production's `premarket` row writes `[high, low]` per root (`[round(pm[0], 4), round(pm[1], 4)]` with
        # `pm = (max(hs), min(ls))`), so the first number is PMKH and the second PMKL
        pre = (num(hl[0]), num(hl[1])) if isinstance(hl, list) and len(hl) == 2 else (None, None)
        if pre[0] is not None and pre[1] is not None and pre[0] < pre[1]:
            raise Skip("premarket_inverted")
        kind = source.get(root)
        if kind not in ("edition", "tape"):
            raise Skip("unknown_level_source")  # the runner writes only these two; anything else is not read as either
        if kind == "edition":
            if edition is None or levels_cfg is None:
                raise Skip("edition_missing")
            ticker = edition.get(root)
            if ticker is None:
                raise Skip("edition_missing")
            if pre[0] is None or pre[1] is None:
                raise Skip("premarket_missing")
            clean = [*edition_marks(ticker, levels_cfg), ("PMKH", pre[0], False), ("PMKL", pre[1], False)]
            counts["marks_from_edition"] += 1
        else:
            ms = marks.get(root) if marks is not None else None
            if not isinstance(ms, list):
                raise Skip("marks_missing")
            clean = []
            for m in ms:
                px = num(m.get("price")) if isinstance(m, Mapping) else None
                if px is None or not isinstance(m.get("name"), str):
                    raise Skip("marks_malformed")
                clean.append((str(m["name"]), px, bool(m.get("strong", False))))
            # QD-DEC-0003: a helper's marks are accepted only when its PMKH and PMKL equal the recorded pre-market
            # high and low (1e-4); without the recorded pair there is nothing to accept them by, so the session is
            # refused, never patched
            if pre[0] is None or pre[1] is None:
                raise Skip("premarket_missing")
            mine: dict[str, list[float]] = {}
            for name, px, _ in clean:
                mine.setdefault(name, []).append(px)
            for name, want in (("PMKH", pre[0]), ("PMKL", pre[1])):
                counts["marks_checked"] += 1
                got = mine.get(name, [])
                if len(got) != 1 or abs(got[0] - want) > 1e-4:
                    raise Skip("marks_mismatch")
            counts["marks_from_helper"] += 1
        plan["marks"][root] = [
            {"name": name, "price": px, "strong": strong} for name, px, strong in sorted(clean, key=lambda x: x[1])
        ]
    for rec in decisions:
        root, bar = str(rec.get("root", "")), str(rec.get("bar", ""))
        sigs = rec.get("signals")
        if root not in names or not isinstance(sigs, list) or not sigs:
            continue
        gates = next(
            (s.get("gates") for s in sigs if isinstance(s, Mapping) and isinstance(s.get("gates"), Mapping)), None
        )
        if gates is None:
            continue
        blocks = {k: str(v.get("value")) for k, v in gates.items() if k in STATE_BLOCKS and v.get("ok") is False}
        if blocks:
            plan["state_blocks"].setdefault(root, {})[bar] = blocks
            counts["state_block_bars"] += 1
    return plan, counts


def clone_reference(
    decisions: Sequence[Mapping[str, Any]],
    plans: Sequence[Mapping[str, Any]],
    names: Sequence[str],
    session: dt.date,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """The reference trace of the clone from its decision lines.

    Candidates: the session's names in the engine's order. Signals: every setup a line lists (a line written again
    after a restart marks its signals `already` and is not read twice). Entry decision per line with signals: the
    entered signal (action `entered`, or `entry-refused` when the broker or the guard refused the order after the
    decision to enter was taken) or the first signal's refusal reason; stop and target levels from the trade's plan
    file when entered, none otherwise (production records them only for an order it sent).

    An entered decision (`entered` or `entry-refused`, QD-DEC-0003 rule 5) whose plan file is missing, or whose plan
    carries no stop (`invalidation`), refuses the session (`plan_unmatched`, `plan_incomplete`): parity compares the
    levels of every matched entry decision (rule 4), so a reference without them would fail the engine over a missing
    input. The runner can refuse an entry before any plan exists (an unusable quote): such a session is not converted.
    """
    cands = [(r, i + 1) for i, r in enumerate(names)]
    signals: dict[tuple[str, str, dt.datetime], tuple[str, str, dt.datetime]] = {}
    entries: dict[tuple[str, dt.datetime], dict[str, Any]] = {}
    counts = {
        "decision_lines": len(decisions),
        "bars_with_signals": 0,
        "already_signals": 0,
        "broker_refused": 0,
        "repeat_bars": 0,
    }
    by_signal = {
        (str(p.get("root")), str(p.get("signal_bar")), str(p.get("setup")), str(p.get("side"))): p for p in plans
    }
    for rec in decisions:
        root, bar = str(rec.get("root", "")), str(rec.get("bar", ""))
        at = bar_end(session, bar)
        sigs = [s for s in rec.get("signals") or [] if isinstance(s, Mapping)]
        live = [s for s in sigs if not s.get("already")]
        counts["already_signals"] += len(sigs) - len(live)
        if root not in names or at is None or not live:
            continue
        counts["bars_with_signals"] += 1
        for s in live:
            c = code(f"{s.get('setup')}_{s.get('side')}_{s.get('level')}")
            signals.setdefault((root, c, at), (root, c, at))
        if (root, at) in entries:
            counts["repeat_bars"] += 1
            continue
        action = str(rec.get("action", ""))
        entered = action in ("entered", "entry-refused")
        if action == "entry-refused":
            counts["broker_refused"] += 1
        chosen = live[-1] if entered else live[0]
        reason = "entered" if entered else code(chosen.get("reason") or "refused", "refused")
        stop = target = None
        if entered:
            p = by_signal.get((root, bar, str(chosen.get("setup")), str(chosen.get("side"))))
            if p is None:
                raise Skip("plan_unmatched")  # rule 4: no recorded levels for a decision to enter
            stop, target = dec(p.get("invalidation")), dec(p.get("next_level"))
            if stop is None:
                raise Skip("plan_incomplete")  # a plan with no stop: the reference level is not recorded
        entries[(root, at)] = {
            "key": root,
            "at": at.isoformat(),
            "enter": entered,
            "reason": reason,
            "side": "long" if str(chosen.get("side")) == "call" else "short",
            "entry_level": dec(chosen.get("entry")),
            "stop_level": stop,
            "target_level": target,
        }
    doc = trace_doc("options_clone", session, cands, list(signals.values()), list(entries.values()))
    counts |= {"candidates": len(cands), "signals": len(signals), "entries": len(entries)}
    return doc, counts


def extract_clone(args: argparse.Namespace, session: dt.date, cal: Calendar, commit: str) -> dict[str, Any]:
    raw: Path = args.raw
    day = session.isoformat()
    journal, journal_torn = read_jsonl_counted(raw / "data" / "live" / "options_journal.jsonl")
    rows = clone_session_rows(journal, session)
    if not rows:
        raise Skip("no_journal_rows")
    dpath = raw / "var" / "options" / "decisions" / f"{day}.jsonl"
    if not dpath.is_file():
        raise Skip("no_decision_lines")
    decisions, decisions_torn = read_jsonl_counted(dpath)
    plans = (
        [
            json.loads(p.read_text(encoding="utf-8"))
            for p in sorted((raw / "var" / "options" / "plans").glob(f"plan_{day}-O-*.json"))
        ]
        if (raw / "var" / "options" / "plans").is_dir()
        else []
    )
    marks_path = raw / "marks" / f"{day}.json"
    marks = json.loads(marks_path.read_text(encoding="utf-8")) if marks_path.is_file() else None
    names_row = next((r for r in rows if r.get("event") == "names"), None)
    if names_row is None:
        raise Skip("no_names_row")
    edition_path = raw / "editions" / f"{day}.json"
    level_source = names_row.get("level_source")
    edition_names = [k for k, v in level_source.items() if v == "edition"] if isinstance(level_source, Mapping) else []
    edition: dict[str, Mapping[str, Any]] | None = None
    ecounts: dict[str, Any] = {}
    if edition_names and edition_path.is_file():
        # the arm read its edition at the `names` row; only a copy received by then is what production read
        edition, ecounts = read_edition(edition_path, when(names_row.get("ts")), session)
    levels_cfg = None
    if args.engine_config is not None:
        import yaml

        loaded = yaml.safe_load(Path(args.engine_config).read_text(encoding="utf-8"))
        if not isinstance(loaded, dict) or not isinstance(loaded.get("levels"), dict):
            raise Skip("engine_config_unreadable")
        levels_cfg = loaded["levels"]
    events_dir = raw / "events" / day
    events = read_events(events_dir if events_dir.is_dir() else None)
    wanted = {str(k): dt.date.fromisoformat(str(v)) for k, v in (names_row.get("expiries") or {}).items()}
    quotes, contracts, dropped = tape_quotes(raw, session, wanted)
    source = "lab_tape_opra"  # QD-DEC-0003: option quotes come from the lab tape and from nothing else
    if not quotes:
        raise Skip("no_option_quotes")
    plan, counts = clone_plan(rows, session, cal, marks, events, decisions, contracts, edition, levels_cfg)
    counts |= ecounts | {"journal_torn_lines": journal_torn, "decision_torn_lines": decisions_torn}
    reference, rcounts = clone_reference(decisions, plans, list(plan["names"]), session)
    bars = fetched(raw, session, "bars")
    if not bars or "SPY" not in bars or any(r not in bars for r in plan["names"]):
        raise Skip("no_bars")
    w = SessionWriter(args.out, "options_clone", session)
    try:
        w.write_json("plan.json", plan)
        w.write_json("reference_trace.json", reference)
        bcount = qcount = 0
        for sym, brows in bars.items():
            lines, d = bar_lines(brows, session)
            dropped += d
            if lines:
                w.write_text(f"bars/{sym}.jsonl", "\n".join(lines) + "\n")
                bcount += len(lines)
        for sym, qrows in quotes.items():
            if not _SYMBOL.match(sym):
                continue
            lines, d = quote_lines(qrows, session)
            dropped += d
            if lines:
                w.write_text(f"quotes/{sym}.jsonl", "\n".join(lines) + "\n")
                qcount += len(lines)
        extraction = {
            "converter": commit,
            "sources": {
                "bars": f"{args.bars_feed}_fetched",
                "quotes": source,
                "marks": "+".join(
                    k
                    for k, n in (
                        ("edition_copy", counts["marks_from_edition"]),
                        ("engine_helper", counts["marks_from_helper"]),
                    )
                    if n
                ),
                "events": "release_config" if events_dir.is_dir() else "none",
            },
            "counts": {
                **counts,
                **rcounts,
                "bar_rows": bcount,
                "quote_rows": qcount,
                "contracts": len(contracts),
                "rows_outside_session": dropped,
            },
        }
        w.finish(args.cut_date, {"stocks": "sip", "options": "opra"}, extraction)
    except BaseException:
        w.abandon()
        raise
    return extraction


# ---- command line --------------------------------------------------------------------------------------------------
def _pair(text: str) -> tuple[str, str]:
    k, sep, v = text.partition("=")
    if not sep or not k or v not in ("gap", "rotation", "reversal"):
        raise argparse.ArgumentTypeError("expected <journal trial id>=gap|rotation|reversal")
    return k, v


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="extract_replay_inputs", description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("engine", choices=ENGINES)
    ap.add_argument("--raw", type=Path, required=True, help="the restored and fetched files (read only)")
    ap.add_argument("--out", type=Path, required=True, help="the replay-inputs root the harness reads")
    ap.add_argument("--cut-date", required=True, help="the date the session list was fixed (manifest cut_date)")
    ap.add_argument("--calendar", type=Path, required=True, help="production's dashboard market-calendar.json")
    ap.add_argument("--bars-feed", choices=("sip",), required=True, help="the feed the owner fetched the bars from")
    ap.add_argument("--session", action="append", required=True, type=dt.date.fromisoformat)
    ap.add_argument("--trial", action="append", type=_pair, help="gap_hunter: <journal trial id>=gap|rotation")
    ap.add_argument("--funnel", type=Path, help="gap_hunter: the engine's config/funnel.yaml")
    ap.add_argument(
        "--engine-config",
        type=Path,
        help="options_clone: the engine's config/options_clone.yaml (levels.names, strong)",
    )
    args = ap.parse_args(argv)
    if args.engine == "gap_hunter" and not args.trial:
        ap.error("gap_hunter needs at least one --trial <journal trial id>=gap|rotation")
    try:
        cut = dt.date.fromisoformat(args.cut_date)
    except ValueError:
        cut = None
    if cut is None or cut.isoformat() != args.cut_date:
        # only the canonical form: Python also reads `20261219`, which the manifest must never carry
        ap.error("--cut-date must be YYYY-MM-DD")
    try:
        cal = Calendar(args.calendar)
    except Skip as e:
        print(json.dumps({"event": "calendar_unreadable", "code": e.code}))
        return 4
    commit = converter_commit(Path(__file__).resolve().parents[1])
    worst = 0
    for session in sorted(set(args.session)):
        summary_dir = args.out / args.engine / "extraction"
        try:
            if not cal.is_session(session):
                raise Skip("not_a_session")
            if cal.half_day(session):
                raise Skip("half_day")  # QD-EXP-0001/0002 select regular full sessions only
            if session >= cut:
                raise Skip("after_cut_date")
            extraction = (
                extract_gap(args, session, cal, commit)
                if args.engine == "gap_hunter"
                else extract_clone(args, session, cal, commit)
            )
        except Skip as e:
            print(
                json.dumps(
                    {"event": "session_skipped", "engine": args.engine, "session": session.isoformat(), "code": e.code}
                )
            )
            worst = max(worst, 1)
            continue
        summary_dir.mkdir(parents=True, exist_ok=True)
        (summary_dir / f"{session.isoformat()}.json").write_text(
            json.dumps(extraction, indent=1, sort_keys=True) + "\n"
        )
        print(
            json.dumps(
                {
                    "event": "session_extracted",
                    "engine": args.engine,
                    "session": session.isoformat(),
                    "counts": extraction["counts"],
                },
                sort_keys=True,
            )
        )
    return worst


if __name__ == "__main__":
    sys.exit(main())
