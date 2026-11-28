"""Turn analysis results into schema-valid report documents, ready for quantdesk-api ingest."""

from __future__ import annotations

import datetime as dt
import json
import math
import os
from collections.abc import Mapping, Sequence
from decimal import Decimal
from functools import cache
from importlib import resources
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from quantdesk_research import __version__
from quantdesk_research.attribution import AttributionDay
from quantdesk_research.drift import DriftDay
from quantdesk_research.replay.parity import ParityReport
from quantdesk_research.tca.metrics import Stat, TcaDay


class ReportError(ValueError):
    """A report that does not match the schema. The text names the path in the document, never a value."""


@cache
def schema() -> dict[str, Any]:
    text = resources.files("quantdesk_research").joinpath("schemas/report.schema.json").read_text(encoding="utf-8")
    doc = json.loads(text)
    assert isinstance(doc, dict)
    return doc


def _num(d: Decimal | None) -> float | None:
    return None if d is None else round(float(d), 6)


def _stat(s: Stat) -> dict[str, Any]:
    return {"n": s.n, "missing": s.missing, "value": _num(s.value)}


def _envelope(kind: str, engine: str, now: dt.datetime, days: list[dict[str, Any]]) -> dict[str, Any]:
    stamp = now.astimezone(dt.UTC).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "schema": "quantdesk/research-report",
        "schema_version": 1,
        "kind": kind,
        "engine": engine,
        "generated_at": stamp,
        "producer": {"name": "quantdesk-research", "version": __version__},
        "days": days,
    }


def tca_report(engine: str, days: Sequence[TcaDay], now: dt.datetime) -> dict[str, Any]:
    rows = [
        {
            "day": d.day.isoformat(),
            "orders": d.orders,
            "orders_with_fill": d.orders_with_fill,
            "orders_fully_filled": d.orders_fully_filled,
            "orders_canceled": d.orders_canceled,
            "orders_rejected": d.orders_rejected,
            "orders_expired": d.orders_expired,
            "overfilled_orders": d.overfilled_orders,
            "ordered_qty": _num(d.ordered_qty),
            "filled_qty": _num(d.filled_qty),
            "fill_rate_qty": _num(d.fill_rate_qty),
            "fill_rate_orders": _num(d.fill_rate_orders),
            "slippage_decision_bps": _stat(d.slippage_decision_bps),
            "slippage_arrival_bps": _stat(d.slippage_arrival_bps),
            "spread_paid_bps": _stat(d.spread_paid_bps),
            "seconds_to_first_fill_mean": _stat(d.seconds_to_first_fill_mean),
            "seconds_to_first_fill_p95": _stat(d.seconds_to_first_fill_p95),
            "seconds_to_full_fill_mean": _stat(d.seconds_to_full_fill_mean),
            "fees": _num(d.fees),
            "skipped_events": d.skipped_events,
        }
        for d in days
        if d.engine == engine
    ]
    return _checked(_envelope("tca", engine, now, rows))


def attribution_report(engine: str, days: Sequence[AttributionDay], now: dt.datetime) -> dict[str, Any]:
    rows = [
        {
            "day": d.day.isoformat(),
            "trades": d.trades,
            "winners": d.winners,
            "entry": _num(d.total.entry),
            "exit": _num(d.total.exit),
            "slippage": _num(d.total.slippage),
            "fees": _num(d.total.fees),
            "net": _num(d.total.net),
        }
        for d in days
        if d.engine == engine
    ]
    return _checked(_envelope("attribution", engine, now, rows))


def drift_report(engine: str, days: Sequence[DriftDay], now: dt.datetime) -> dict[str, Any]:
    rows = [
        {
            "day": d.day.isoformat(),
            "live": d.live,
            "paper": d.paper,
            "identical": d.identical,
            "explained": d.explained,
            "unexplained": d.unexplained,
            "live_only": d.live_only,
            "paper_only": d.paper_only,
            "agreement_rate": _num(d.agreement_rate),
            "transitions": dict(d.transitions),
            "explained_by": dict(d.explained_by),
        }
        for d in days
        if d.engine == engine
    ]
    return _checked(_envelope("drift", engine, now, rows))


def parity_report(report: ParityReport, now: dt.datetime) -> dict[str, Any]:
    rows = [
        {
            "day": s.session,
            "identical": s.identical,
            "passed": s.passed,
            "categories": {
                name: {
                    "reference": c.reference,
                    "candidate": c.candidate,
                    "matched": c.matched,
                    "missing": c.missing,
                    "extra": c.extra,
                    "changed": c.changed,
                    "excused": c.excused,
                }
                for name, c in s.categories.items()
            },
            "level_changes": dict(s.level_changes),
            "execution_counts": dict(s.execution_counts),
            "unregistered_counts": dict(s.unregistered_counts),
            "decision_change_counts": dict(s.decision_change_counts),
        }
        for s in report.sessions
    ]
    doc = _envelope("replay_parity", report.engine, now, rows)
    doc["replay"] = {
        "verdict": report.verdict,
        "required_sessions": report.required_sessions,
        "sessions_total": len(report.sessions),
        "sessions_identical": sum(s.identical for s in report.sessions),
        "sessions_passed": sum(s.passed for s in report.sessions),
        "registered_codes": list(report.registered_codes),
        "registered_decision_changes": list(report.registered_decision_changes),
    }
    return _checked(doc)


def _non_finite(v: Any) -> bool:
    if isinstance(v, float):
        return not math.isfinite(v)
    if isinstance(v, Mapping):
        return any(_non_finite(x) for x in v.values())
    if isinstance(v, list):
        return any(_non_finite(x) for x in v)
    return False


def validate(doc: Mapping[str, Any]) -> None:
    if _non_finite(doc):
        raise ReportError("non_finite_number")
    errors = sorted(Draft202012Validator(schema()).iter_errors(doc), key=lambda e: list(e.absolute_path))
    if errors:
        e = errors[0]
        path = "/".join(str(p) for p in e.absolute_path) or "(root)"
        raise ReportError(f"{e.validator} at {path}")


def _checked(doc: dict[str, Any]) -> dict[str, Any]:
    validate(doc)
    return doc


def dump(doc: Mapping[str, Any]) -> str:
    validate(doc)
    return json.dumps(doc, indent=2, sort_keys=True, allow_nan=False) + "\n"


def write_report(path: Path, doc: Mapping[str, Any]) -> None:
    """Write atomically: a reader sees the old file or the whole new one."""
    text = dump(doc)
    tmp = path.with_name(path.name + ".tmp")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)
