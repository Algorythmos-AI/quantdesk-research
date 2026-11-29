"""Round-trip P&L attribution. See the package docstring for the definitions."""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal


class AttributionError(ValueError):
    """A round trip that cannot be attributed (a code, never a value)."""


@dataclass(frozen=True)
class RoundTrip:
    trade_id: str  # may embed a symbol: never printed
    engine: str
    day: dt.date
    side: str  # "long" | "short"
    qty: Decimal
    entry_decision: Decimal
    entry_fill: Decimal
    exit_decision: Decimal
    exit_fill: Decimal
    fees: Decimal = Decimal(0)
    reference_price: Decimal | None = None
    multiplier: Decimal = Decimal(1)


@dataclass(frozen=True)
class Attribution:
    entry: Decimal
    exit: Decimal
    slippage: Decimal
    fees: Decimal  # a negative number: a cost
    net: Decimal


@dataclass(frozen=True)
class AttributionDay:
    engine: str
    day: dt.date
    trades: int
    winners: int
    total: Attribution


def split(t: RoundTrip) -> Attribution:
    if t.side not in ("long", "short"):
        raise AttributionError("side")
    if t.qty <= 0 or t.multiplier <= 0 or t.fees < 0:
        raise AttributionError("quantity_or_fees")
    if min(t.entry_decision, t.entry_fill, t.exit_decision, t.exit_fill) <= 0:
        raise AttributionError("price")
    scale = (Decimal(1) if t.side == "long" else Decimal(-1)) * t.qty * t.multiplier
    ref = t.entry_decision if t.reference_price is None else t.reference_price
    entry = (ref - t.entry_decision) * scale
    exit_ = (t.exit_decision - ref) * scale
    slip = ((t.entry_decision - t.entry_fill) + (t.exit_fill - t.exit_decision)) * scale
    fees = -t.fees
    return Attribution(entry, exit_, slip, fees, entry + exit_ + slip + fees)


def _add(a: Attribution, b: Attribution) -> Attribution:
    return Attribution(a.entry + b.entry, a.exit + b.exit, a.slippage + b.slippage, a.fees + b.fees, a.net + b.net)


def attribute(trips: Iterable[RoundTrip]) -> list[AttributionDay]:
    """Sums per (engine, day). A trade id seen twice is an error: a trade is attributed once."""
    zero = Attribution(*(Decimal(0),) * 5)
    seen: set[str] = set()
    sums: dict[tuple[str, dt.date], Attribution] = defaultdict(lambda: zero)
    counts: dict[tuple[str, dt.date], list[int]] = defaultdict(lambda: [0, 0])
    for t in trips:
        if t.trade_id in seen:
            raise AttributionError("duplicate_trade")
        seen.add(t.trade_id)
        a = split(t)
        key = (t.engine, t.day)
        sums[key] = _add(sums[key], a)
        counts[key][0] += 1
        counts[key][1] += a.net > 0
    return [AttributionDay(k[0], k[1], counts[k][0], counts[k][1], sums[k]) for k in sorted(sums)]
