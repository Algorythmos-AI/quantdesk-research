"""Transaction-cost metrics per order, and per engine per New York session day.

Three cost numbers, defined so that none can be computed from the others:

  slippage vs decision   the fill against the price the engine decided at
  slippage vs arrival    the fill against the mid of the quote when the order arrived
  spread paid            the quoted half-spread at arrival: what crossing the book costs before any impact

Sign: positive is a cost, for a buy and for a sell alike. A buy filled above its reference and a sell filled below
it are positive. All arithmetic is Decimal. A number that cannot be computed is None, never zero, and the day
report counts how many orders lacked it.
"""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from zoneinfo import ZoneInfo

from quantdesk_research.tca.events import FILL_TYPES, OrderEvent

NY = ZoneInfo("America/New_York")
BPS = Decimal(10_000)
TWO = Decimal(2)
TERMINAL = ("canceled", "rejected", "expired")


def sign(side: str) -> Decimal:
    return Decimal(1) if side == "buy" else Decimal(-1)


def slippage_bps(side: str, fill: Decimal, reference: Decimal) -> Decimal | None:
    """Cost of `fill` against `reference` in basis points of the reference; None for a reference at or under 0."""
    if reference <= 0:
        return None
    return sign(side) * (fill - reference) / reference * BPS


def mid(bid: Decimal | None, ask: Decimal | None) -> Decimal | None:
    """The mid of a usable quote: positive sides, not crossed (a locked quote is usable)."""
    if bid is None or ask is None or bid <= 0 or ask <= 0 or ask < bid:
        return None
    return (bid + ask) / TWO


def half_spread_bps(bid: Decimal | None, ask: Decimal | None) -> Decimal | None:
    m = mid(bid, ask)
    if m is None or bid is None or ask is None:
        return None
    return (ask - bid) / TWO / m * BPS


def vwap(fills: Sequence[tuple[Decimal, Decimal]]) -> Decimal | None:
    """Quantity-weighted mean price of (qty, price) pairs; None when nothing filled."""
    q = sum((f[0] for f in fills), Decimal(0))
    if q == 0:
        return None
    return sum((f[0] * f[1] for f in fills), Decimal(0)) / q


@dataclass(frozen=True)
class OrderCost:
    order_id: str
    engine: str
    day: dt.date
    side: str
    ordered_qty: Decimal
    filled_qty: Decimal
    avg_fill: Decimal | None
    slippage_decision_bps: Decimal | None
    slippage_arrival_bps: Decimal | None
    spread_paid_bps: Decimal | None
    seconds_to_first_fill: Decimal | None
    seconds_to_full_fill: Decimal | None
    terminal: str | None
    fees: Decimal
    weight: Decimal  # filled notional at the fill prices: the weight of this order in a day's mean
    overfilled: bool


def session_day(ts: dt.datetime) -> dt.date:
    return ts.astimezone(NY).date()


def order_cost(events: Sequence[OrderEvent]) -> OrderCost | None:
    """Cost of one order from its events, or None when it has no `submitted` event."""
    ev = sorted(events, key=lambda e: (e.ts, e.event_id))
    sub = next((e for e in ev if e.event_type == "submitted"), None)
    if sub is None:
        return None
    fills = [e for e in ev if e.event_type in FILL_TYPES and e.price is not None]
    filled = sum((e.qty for e in fills), Decimal(0))
    avg = vwap([(e.qty, e.price) for e in fills if e.price is not None])
    first = (fills[0].ts - sub.ts).total_seconds() if fills else None
    full = (fills[-1].ts - sub.ts).total_seconds() if fills and filled >= sub.qty and sub.qty > 0 else None
    terminal = next((e.event_type for e in reversed(ev) if e.event_type in TERMINAL), None)
    m = mid(sub.arrival_bid, sub.arrival_ask)
    return OrderCost(
        sub.order_id,
        sub.engine,
        session_day(sub.ts),
        sub.side,
        sub.qty,
        filled,
        avg,
        None if avg is None or sub.decision_price is None else slippage_bps(sub.side, avg, sub.decision_price),
        None if avg is None or m is None else slippage_bps(sub.side, avg, m),
        None if avg is None else half_spread_bps(sub.arrival_bid, sub.arrival_ask),
        None if first is None else Decimal(str(first)),
        None if full is None else Decimal(str(full)),
        terminal,
        sum((e.fee for e in ev), Decimal(0)),
        sum((e.qty * e.price for e in fills if e.price is not None), Decimal(0)),
        filled > sub.qty,
    )


def weighted_mean(pairs: Iterable[tuple[Decimal, Decimal]]) -> Decimal | None:
    """Mean of (value, weight) pairs; None when the weights sum to zero."""
    ps = list(pairs)
    w = sum((p[1] for p in ps), Decimal(0))
    if w == 0:
        return None
    return sum((v * x for v, x in ps), Decimal(0)) / w


def percentile(values: Sequence[Decimal], pct: int) -> Decimal | None:
    """Nearest-rank percentile; None for no values."""
    if not values:
        return None
    s = sorted(values)
    k = max(1, -(-len(s) * pct // 100))
    return s[k - 1]


@dataclass(frozen=True)
class Stat:
    n: int  # orders that contributed
    missing: int  # orders that could not contribute
    value: Decimal | None


@dataclass(frozen=True)
class TcaDay:
    engine: str
    day: dt.date
    orders: int
    orders_with_fill: int
    orders_fully_filled: int
    orders_canceled: int
    orders_rejected: int
    orders_expired: int
    overfilled_orders: int
    ordered_qty: Decimal
    filled_qty: Decimal
    fill_rate_qty: Decimal | None
    fill_rate_orders: Decimal | None
    slippage_decision_bps: Stat
    slippage_arrival_bps: Stat
    spread_paid_bps: Stat
    seconds_to_first_fill_mean: Stat
    seconds_to_first_fill_p95: Stat
    seconds_to_full_fill_mean: Stat
    fees: Decimal
    skipped_events: int = field(default=0)


def _stat(orders: Sequence[OrderCost], pick: str) -> Stat:
    pairs = [(getattr(o, pick), o.weight) for o in orders if getattr(o, pick) is not None and o.weight > 0]
    return Stat(len(pairs), len(orders) - len(pairs), weighted_mean(pairs))


def _time_stat(orders: Sequence[OrderCost], pick: str, how: str) -> Stat:
    vals = [getattr(o, pick) for o in orders if getattr(o, pick) is not None]
    if how == "p95":
        v = percentile(vals, 95)
    else:
        v = sum(vals, Decimal(0)) / len(vals) if vals else None
    return Stat(len(vals), len(orders) - len(vals), v)


def summarise(engine: str, day: dt.date, orders: Sequence[OrderCost], skipped_events: int = 0) -> TcaDay:
    ordered = sum((o.ordered_qty for o in orders), Decimal(0))
    filled = sum((o.filled_qty for o in orders), Decimal(0))
    with_fill = sum(1 for o in orders if o.filled_qty > 0)
    return TcaDay(
        engine,
        day,
        len(orders),
        with_fill,
        sum(1 for o in orders if o.seconds_to_full_fill is not None),
        sum(1 for o in orders if o.terminal == "canceled"),
        sum(1 for o in orders if o.terminal == "rejected"),
        sum(1 for o in orders if o.terminal == "expired"),
        sum(1 for o in orders if o.overfilled),
        ordered,
        filled,
        None if ordered == 0 else min(filled / ordered, Decimal(1)),
        None if not orders else Decimal(with_fill) / Decimal(len(orders)),
        _stat(orders, "slippage_decision_bps"),
        _stat(orders, "slippage_arrival_bps"),
        _stat(orders, "spread_paid_bps"),
        _time_stat(orders, "seconds_to_first_fill", "mean"),
        _time_stat(orders, "seconds_to_first_fill", "p95"),
        _time_stat(orders, "seconds_to_full_fill", "mean"),
        sum((o.fees for o in orders), Decimal(0)),
        skipped_events,
    )


def analyse(events: Iterable[OrderEvent]) -> list[TcaDay]:
    """One TcaDay per (engine, day), by the day each order was submitted. Orders without `submitted` are counted
    in `skipped_events` of the day of their first event."""
    by_order: dict[str, list[OrderEvent]] = defaultdict(list)
    for e in events:
        by_order[e.order_id].append(e)
    grouped: dict[tuple[str, dt.date], list[OrderCost]] = defaultdict(list)
    skipped: dict[tuple[str, dt.date], int] = defaultdict(int)
    for evs in by_order.values():
        oc = order_cost(evs)
        if oc is None:
            first = min(evs, key=lambda e: e.ts)
            skipped[(first.engine, session_day(first.ts))] += len(evs)
        else:
            grouped[(oc.engine, oc.day)].append(oc)
    keys = sorted(set(grouped) | set(skipped))
    return [summarise(k[0], k[1], grouped.get(k, []), skipped.get(k, 0)) for k in keys]
