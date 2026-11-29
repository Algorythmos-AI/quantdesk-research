"""Read a recorded session from the directory layout in docs/replay-inputs.md.

The inputs are copies of production's backups, read-only. The loader trusts nothing in them: every file is listed in
the manifest with its sha256, nothing unlisted is read, the feed must be SIP for stocks and OPRA for options (no
fallback, no other feed), every timestamp carries an offset and falls inside its New York session, and a number is
an exact decimal. A failure is an `ReplayInputError` with a code; its text never carries file content.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
from collections.abc import Mapping
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from quantdesk_research.replay.protocol import (
    ALLOWED_FEEDS,
    Bar,
    Candidate,
    EntryDecision,
    ExecutionNote,
    Quote,
    SessionInputs,
    Signal,
    TraceData,
)

NY = ZoneInfo("America/New_York")
MANIFEST = "manifest.json"
MANIFEST_SCHEMA = "quantdesk/replay-session"
TRACE_SCHEMA = "quantdesk/decision-trace"
SESSION_OPEN = dt.time(4, 0)
SESSION_END = dt.time(20, 0)
_SESSION_DIR = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_SYMBOL = re.compile(r"^[A-Z0-9][A-Z0-9._-]{0,20}$")
_CODE = re.compile(r"^[a-z][a-z0-9_]{1,40}$")
ENGINES = ("gap_hunter", "options_clone")


class ReplayInputError(Exception):
    """An input that cannot be trusted. `code` is a short lowercase code; the text holds no input content."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _read_json(path: Path, code: str) -> Any:
    def refuse(token: str) -> Any:
        raise ReplayInputError("bad_number")

    try:
        return json.loads(path.read_text(encoding="utf-8"), parse_float=Decimal, parse_constant=refuse)
    except OSError as e:
        raise ReplayInputError(code) from e
    except ValueError as e:
        if isinstance(e, ReplayInputError):
            raise
        raise ReplayInputError(code) from e


def _dec(v: Any) -> Decimal:
    if isinstance(v, bool) or not isinstance(v, (str, int, Decimal)):
        raise ReplayInputError("bad_number")
    try:
        d = Decimal(v)
    except InvalidOperation as e:
        raise ReplayInputError("bad_number") from e
    if not d.is_finite():
        raise ReplayInputError("bad_number")
    return d


def _opt_dec(v: Any) -> Decimal | None:
    return None if v is None else _dec(v)


def _int(v: Any) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or v < 0:
        raise ReplayInputError("bad_number")
    return int(v)


def _bool(v: Any) -> bool:
    if not isinstance(v, bool):
        raise ReplayInputError("bad_trace")
    return v


def _side(v: Any) -> str | None:
    if v is not None and v not in ("long", "short"):
        raise ReplayInputError("bad_trace")
    return v if v is None else str(v)


def _ts(v: Any) -> dt.datetime:
    if not isinstance(v, str):
        raise ReplayInputError("bad_timestamp")
    try:
        t = dt.datetime.fromisoformat(v)
    except ValueError as e:
        raise ReplayInputError("bad_timestamp") from e
    if t.tzinfo is None or t.utcoffset() is None:
        raise ReplayInputError("naive_timestamp")
    return t.astimezone(dt.UTC)


def _code(v: Any) -> str:
    if not isinstance(v, str) or not _CODE.match(v):
        raise ReplayInputError("bad_trace")
    return v


def list_sessions(root: Path, engine: str) -> list[Path]:
    base = root / engine
    if engine not in ENGINES or not base.is_dir():
        raise ReplayInputError("engine_unknown")
    return sorted(p for p in base.iterdir() if p.is_dir() and _SESSION_DIR.match(p.name))


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_manifest(day_dir: Path) -> dict[str, Any]:
    """The manifest of one session, with every listed file's hash verified and no unlisted input present."""
    m = _read_json(day_dir / MANIFEST, "manifest_missing")
    if not isinstance(m, dict) or m.get("schema") != MANIFEST_SCHEMA or m.get("schema_version") != 1:
        raise ReplayInputError("manifest_invalid")
    if m.get("engine") != day_dir.parent.name:
        raise ReplayInputError("engine_mismatch")
    if m.get("session") != day_dir.name:
        raise ReplayInputError("session_mismatch")
    feeds = m.get("feeds")
    if not isinstance(feeds, dict) or "stocks" not in feeds:
        raise ReplayInputError("manifest_invalid")
    for cls, feed in feeds.items():
        if cls not in ALLOWED_FEEDS or feed != ALLOWED_FEEDS[cls]:
            raise ReplayInputError("feed_not_allowed")
    if m["engine"] == "options_clone" and feeds.get("options") != ALLOWED_FEEDS["options"]:
        raise ReplayInputError("feed_not_allowed")
    files = m.get("files")
    if not isinstance(files, dict) or "plan.json" not in files or "reference_trace.json" not in files:
        raise ReplayInputError("manifest_invalid")
    listed: set[str] = set()
    for rel, digest in files.items():
        p = (day_dir / rel).resolve()
        if not isinstance(rel, str) or day_dir.resolve() not in p.parents or not p.is_file():
            raise ReplayInputError("bad_path")
        if _sha256(p) != digest:
            raise ReplayInputError("file_hash_mismatch")
        listed.add(Path(rel).as_posix())
    present = {p.relative_to(day_dir).as_posix() for p in day_dir.rglob("*") if p.is_file() and p.name != MANIFEST}
    if present != listed:
        raise ReplayInputError("unlisted_file")
    return m


def _check_window(t: dt.datetime, session: dt.date) -> None:
    local = t.astimezone(NY)
    if local.date() != session or not (SESSION_OPEN <= local.time() <= SESSION_END):
        raise ReplayInputError("outside_session")


def _series(path: Path, session: dt.date, build: Any) -> tuple[Any, ...]:
    out: list[Any] = []
    last: dt.datetime | None = None
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as e:
        raise ReplayInputError("bad_path") from e
    for line in lines:
        if not line.strip():
            continue
        try:
            row = json.loads(line, parse_float=Decimal)
        except ValueError as e:
            raise ReplayInputError("bad_row") from e
        item = build(row)
        _check_window(item.t, session)
        if last is not None and item.t < last:
            raise ReplayInputError("out_of_order")
        last = item.t
        out.append(item)
    return tuple(out)


def _bar(row: Any) -> Bar:
    if not isinstance(row, dict):
        raise ReplayInputError("bad_row")
    return Bar(
        _ts(row.get("t")),
        _dec(row.get("o")),
        _dec(row.get("h")),
        _dec(row.get("l")),
        _dec(row.get("c")),
        _int(row.get("v")),
    )


def _quote(row: Any) -> Quote:
    if not isinstance(row, dict):
        raise ReplayInputError("bad_row")
    return Quote(_ts(row.get("t")), _dec(row.get("bp")), _dec(row.get("ap")), _int(row.get("bs")), _int(row.get("as")))


def _symbols(day_dir: Path, folder: str, session: dt.date, build: Any) -> dict[str, tuple[Any, ...]]:
    base = day_dir / folder
    out: dict[str, tuple[Any, ...]] = {}
    if not base.is_dir():
        return out
    for p in sorted(base.glob("*.jsonl")):
        if not _SYMBOL.match(p.stem):
            raise ReplayInputError("bad_symbol")
        out[p.stem] = _series(p, session, build)
    return out


def load_session(day_dir: Path) -> SessionInputs:
    m = read_manifest(day_dir)
    session = dt.date.fromisoformat(day_dir.name)
    plan = _read_json(day_dir / "plan.json", "bad_path")
    if not isinstance(plan, dict):
        raise ReplayInputError("manifest_invalid")
    return SessionInputs(
        engine=str(m["engine"]),
        session=session,
        feeds=dict(m["feeds"]),
        bars=_symbols(day_dir, "bars", session, _bar),
        quotes=_symbols(day_dir, "quotes", session, _quote),
        plan=plan,
    )


def parse_trace(doc: Mapping[str, Any]) -> TraceData:
    if doc.get("schema") != TRACE_SCHEMA or doc.get("schema_version") != 1:
        raise ReplayInputError("bad_trace")
    try:
        session = dt.date.fromisoformat(str(doc["session"]))
        cands = tuple(Candidate(str(c["key"]), _int(c["rank"])) for c in doc["candidates"])
        sigs = tuple(Signal(str(s["key"]), _code(s["code"]), _ts(s["at"])) for s in doc["signals"])
        ents = tuple(
            EntryDecision(
                str(e["key"]),
                _ts(e["at"]),
                _bool(e["enter"]),
                _code(e["reason"]),
                _side(e.get("side")),
                _opt_dec(e.get("entry_level")),
                _opt_dec(e.get("stop_level")),
                _opt_dec(e.get("target_level")),
            )
            for e in doc["entries"]
        )
        notes = tuple(ExecutionNote(str(n["key"]), _code(n["code"])) for n in doc.get("execution_notes", []))
        return TraceData(str(doc["engine"]), session, cands, sigs, ents, notes)
    except (KeyError, TypeError, ValueError) as e:
        if isinstance(e, ReplayInputError):
            raise
        raise ReplayInputError("bad_trace") from e


def load_reference(day_dir: Path) -> TraceData:
    read_manifest(day_dir)
    doc = _read_json(day_dir / "reference_trace.json", "bad_trace")
    if not isinstance(doc, dict):
        raise ReplayInputError("bad_trace")
    return parse_trace(doc)
