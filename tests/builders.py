"""Synthetic data for the tests. Test doubles live here and nowhere else (they are not in the image)."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from decimal import Decimal
from pathlib import Path
from typing import Any

from quantdesk_research.replay.protocol import (
    Candidate,
    EntryDecision,
    ExecutionNote,
    SessionInputs,
    Signal,
    TraceData,
)

DAY = dt.date(2026, 11, 20)
T0 = dt.datetime(2026, 11, 20, 14, 31, tzinfo=dt.UTC)  # 09:31 New York


def trace(day: dt.date = DAY, engine: str = "gap_hunter", notes: tuple[ExecutionNote, ...] = ()) -> TraceData:
    return TraceData(
        engine,
        day,
        (Candidate("k1", 1), Candidate("k2", 2)),
        (Signal("k1", "gap_up", T0),),
        (
            EntryDecision("k1", T0, True, "signal", "long", Decimal("10.50"), Decimal("10.20"), Decimal("11.10")),
            EntryDecision("k2", T0, False, "no_signal"),
        ),
        notes,
    )


def trace_doc(t: TraceData) -> dict[str, Any]:
    return {
        "schema": "quantdesk/decision-trace",
        "schema_version": 1,
        "engine": t.engine,
        "session": t.session.isoformat(),
        "candidates": [{"key": c.key, "rank": c.rank} for c in t.candidates],
        "signals": [{"key": s.key, "code": s.code, "at": s.at.isoformat()} for s in t.signals],
        "entries": [
            {
                "key": e.key,
                "at": e.at.isoformat(),
                "enter": e.enter,
                "reason": e.reason,
                "side": e.side,
                "entry_level": None if e.entry_level is None else str(e.entry_level),
                "stop_level": None if e.stop_level is None else str(e.stop_level),
                "target_level": None if e.target_level is None else str(e.target_level),
            }
            for e in t.entries
        ],
        "execution_notes": [{"key": n.key, "code": n.code} for n in t.execution_notes],
    }


def write_session(
    root: Path,
    day: dt.date = DAY,
    engine: str = "gap_hunter",
    feeds: dict[str, str] | None = None,
    reference: TraceData | None = None,
    bar_time: str | None = None,
    cut_date: str = "2026-11-27",
) -> Path:
    bar_time = bar_time or f"{day.isoformat()}T14:31:00+00:00"
    d = root / engine / day.isoformat()
    (d / "bars").mkdir(parents=True)
    (d / "quotes").mkdir()
    files: dict[str, bytes] = {
        "plan.json": json.dumps({"names": ["k1", "k2"]}).encode(),
        "bars/K1.jsonl": (
            json.dumps({"t": bar_time, "o": "10.40", "h": "10.60", "l": "10.30", "c": "10.55", "v": 1200}) + "\n"
        ).encode(),
        "quotes/K1.jsonl": (
            json.dumps({"t": bar_time, "bp": "10.49", "ap": "10.51", "bs": 3, "as": 4}) + "\n"
        ).encode(),
        "reference_trace.json": json.dumps(trace_doc(reference or trace(day, engine))).encode(),
    }
    for rel, data in files.items():
        (d / rel).write_bytes(data)
    manifest = {
        "schema": "quantdesk/replay-session",
        "schema_version": 1,
        "engine": engine,
        "session": day.isoformat(),
        "cut_date": cut_date,
        "feeds": feeds or {"stocks": "sip"},
        "files": {rel: hashlib.sha256(data).hexdigest() for rel, data in files.items()},
    }
    (d / "manifest.json").write_text(json.dumps(manifest))
    return d


CUT = "2026-12-19"


def write_sessions(root: Path, n: int = 20, engine: str = "gap_hunter", cut_date: str = CUT) -> list[dt.date]:
    """`n` recorded sessions on consecutive days before the cut, each manifest carrying `cut_date`."""
    days = [dt.date(2026, 11, 1) + dt.timedelta(days=i) for i in range(n)]
    for day in days:
        write_session(root, day, engine, cut_date=cut_date)
    return days


def failing_engine() -> ReferenceEngine:
    """A decider factory for the command line: every session's stop level moves, so every session fails."""
    return ReferenceEngine("stop")


class ReferenceEngine:
    """A toy engine for the harness tests: returns the same trace as the reference, optionally altered."""

    def __init__(self, change: str = "none", flip: bool = False) -> None:
        self.change = change
        self.calls = 0
        self.flip = flip

    def decide(self, inputs: SessionInputs) -> TraceData:
        self.calls += 1
        t = trace(inputs.session, inputs.engine)
        if self.flip and self.calls % 2 == 0:
            return trace(inputs.session, inputs.engine, (ExecutionNote("k1", "collared_exit"),))
        if self.change == "note":
            return trace(inputs.session, inputs.engine, (ExecutionNote("k1", "oto_stop_leg"),))
        if self.change == "unregistered":
            return trace(inputs.session, inputs.engine, (ExecutionNote("k1", "made_up_code"),))
        if self.change == "stop":
            e = t.entries[0]
            moved = EntryDecision(
                e.key, e.at, e.enter, e.reason, e.side, e.entry_level, Decimal("10.19"), e.target_level
            )
            return TraceData(t.engine, t.session, t.candidates, t.signals, (moved, t.entries[1]), t.execution_notes)
        return t


def core_intent(
    n: int = 1,
    engine: str = "gap_hunter",
    side: str = "buy",
    qty: int = 10,
    kind: str = "entry",
    decision: float = 10.0,
) -> dict[str, Any]:
    return {
        "schema": "quantdesk/intent@1",
        "intent_id": f"qd-{engine}-20261120-{n:016x}",
        "engine": engine,
        "account_ref": "live-main",
        "asset_class": "stock",
        "symbol": "XXX",
        "occ": None,
        "side": side,
        "kind": kind,
        "order": {"type": "limit", "limit_price": 10.05, "stop_price": None, "tif": "day", "ttl_s": 30},
        "qty": qty,
        "protection": {"stop_price": 9.8, "stop_limit_price": None},
        "risk": {"max_loss_usd": 5, "decision_price": decision, "decision_ts": "2026-11-20T14:30:59Z"},
        "reason_code": "SIGNAL",
        "created_at": "2026-11-20T14:31:00Z",
    }


def core_event(
    intent: dict[str, Any],
    seq: int,
    event: str,
    secs: int = 0,
    qty: float | None = None,
    avg: float | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    iid = intent["intent_id"]
    return {
        "schema": "quantdesk/order_event@1",
        "event": event,
        "seq": seq,
        "intent_id": iid,
        "engine": intent["engine"],
        "account_ref": "live-main",
        "client_order_id": f"{iid}-e1",
        "broker_order_id": None,
        "broker_status": status,
        "qty_filled": qty,
        "avg_price": avg,
        "reason_code": "BROKER_REJECT" if event == "rejected" else None,
        "raw": None,
        "ts": f"2026-11-20T14:31:{secs:02d}Z",
    }
