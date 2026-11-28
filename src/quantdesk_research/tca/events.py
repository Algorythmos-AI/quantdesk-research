"""Order events as transaction-cost analysis reads them.

The authoritative schema is `order_event.schema.json` in quantdesk-core. Until its first release is pinned, this
module reads the minimal shape below. `ADAPTER_FIELDS` maps this module's field names to the names in the source
document; pointing it at core's names is a change to that one mapping, and nothing else reads a raw event.

  event_id      unique per event                      event_type   one of EVENT_TYPES
  order_id      the broker order                      ts           ISO-8601 with an offset
  engine        gap_hunter | options_clone            symbol, side ("buy" | "sell")
  qty           order quantity on `submitted`; the quantity of that fill on `partial_fill` and `fill`
  price         limit price on `submitted` (optional); fill price on a fill
  decision_price, arrival_bid, arrival_ask   on `submitted`: the engine's price at decision, and the quote at arrival
  fee           fees charged by this event (default 0)
"""

from __future__ import annotations

import datetime as dt
import json
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

EVENT_TYPES = ("submitted", "accepted", "partial_fill", "fill", "canceled", "rejected", "expired")
FILL_TYPES = ("partial_fill", "fill")
SIDES = ("buy", "sell")
ENGINES = ("gap_hunter", "options_clone")

ADAPTER_FIELDS: Mapping[str, str] = {
    "event_id": "event_id",
    "order_id": "order_id",
    "engine": "engine",
    "event_type": "event_type",
    "ts": "ts",
    "symbol": "symbol",
    "side": "side",
    "qty": "qty",
    "price": "price",
    "decision_price": "decision_price",
    "arrival_bid": "arrival_bid",
    "arrival_ask": "arrival_ask",
    "fee": "fee",
}


class EventError(ValueError):
    """An event that cannot be read. The text is a code and a field name, never a value."""


@dataclass(frozen=True)
class OrderEvent:
    event_id: str
    order_id: str
    engine: str
    event_type: str
    ts: dt.datetime
    symbol: str
    side: str
    qty: Decimal
    price: Decimal | None = None
    decision_price: Decimal | None = None
    arrival_bid: Decimal | None = None
    arrival_ask: Decimal | None = None
    fee: Decimal = Decimal(0)


def _dec(raw: Mapping[str, Any], name: str, required: bool) -> Decimal | None:
    v = raw.get(ADAPTER_FIELDS[name])
    if v is None:
        if required:
            raise EventError(f"missing:{name}")
        return None
    if isinstance(v, bool) or not isinstance(v, (str, int, float, Decimal)):
        raise EventError(f"number:{name}")
    try:
        d = Decimal(str(v))
    except InvalidOperation as e:
        raise EventError(f"number:{name}") from e
    if not d.is_finite():
        raise EventError(f"number:{name}")
    return d


def _str(raw: Mapping[str, Any], name: str) -> str:
    v = raw.get(ADAPTER_FIELDS[name])
    if not isinstance(v, str) or not v:
        raise EventError(f"missing:{name}")
    return v


def parse_event(raw: Mapping[str, Any]) -> OrderEvent:
    event_type = _str(raw, "event_type")
    if event_type not in EVENT_TYPES:
        raise EventError("event_type")
    side = _str(raw, "side")
    if side not in SIDES:
        raise EventError("side")
    engine = _str(raw, "engine")
    if engine not in ENGINES:
        raise EventError("engine")
    try:
        ts = dt.datetime.fromisoformat(_str(raw, "ts"))
    except ValueError as e:
        raise EventError("ts") from e
    if ts.tzinfo is None or ts.utcoffset() is None:
        raise EventError("ts:naive")
    qty = _dec(raw, "qty", True)
    assert qty is not None
    if qty < 0 or (event_type in FILL_TYPES and qty == 0):
        raise EventError("qty")
    price = _dec(raw, "price", event_type in FILL_TYPES)
    if event_type in FILL_TYPES and (price is None or price <= 0):
        raise EventError("price")
    fee = _dec(raw, "fee", False) or Decimal(0)
    return OrderEvent(
        _str(raw, "event_id"),
        _str(raw, "order_id"),
        engine,
        event_type,
        ts.astimezone(dt.UTC),
        _str(raw, "symbol"),
        side,
        qty,
        price,
        _dec(raw, "decision_price", False),
        _dec(raw, "arrival_bid", False),
        _dec(raw, "arrival_ask", False),
        fee,
    )


def read_events(path: Path) -> Iterator[OrderEvent]:
    """Events from a JSON-lines file. A row that cannot be read raises EventError with its line number."""
    with path.open(encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise EventError("row")
                yield parse_event(row)
            except (ValueError, TypeError) as e:
                raise EventError(f"line {n}: {e.args[0] if e.args else 'row'}") from e
