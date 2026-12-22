"""Order events as transaction-cost analysis reads them: an adapter over quantdesk-core's contracts.

Inputs (documents validated against the vendored core schemas, pinned by `core_sha` in contracts.lock.json):

  order_event   `quantdesk/order_event@1`, from the gateway's journal. It carries cumulative `qty_filled` and
                `avg_price`, a `seq`, and the broker's answer as a JSON string in `raw` (never read here).
  intent        `quantdesk/intent@1`: symbol, side, quantity, and `risk.decision_price` and `risk.decision_ts`.
  Only the live account's rows are read (quantdesk_research.accounts, D-032): paper rows are refused, never analysed.
  arrival       `{"intent_id", "bid", "ask"}`: the quote when the order arrived, from market-data's recorder. It is
                optional; without it the arrival metrics are null and counted as missing.

`normalise` joins them by `intent_id` into `OrderEvent`s, the analysis shape the metrics read: a `submitted` event at
the first `sent`, one fill event per increase of the cumulative quantity (the increment's price is recovered from the
cumulative average), and the terminal event. An intent is one order for TCA (its legs share the intent id).
"""

from __future__ import annotations

import datetime as dt
import json
from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from functools import cache
from importlib import resources
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

EVENT_TYPES = ("submitted", "accepted", "partial_fill", "fill", "canceled", "rejected", "expired")
FILL_TYPES = ("partial_fill", "fill")
SIDES = ("buy", "sell")
ENGINES = ("gap_hunter", "options_clone")
KINDS_ANALYSED = ("entry", "exit", "flatten")


class EventError(ValueError):
    """A document that cannot be read. The text is a code and a field name, never a value."""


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


@cache
def _validator(name: str) -> Draft202012Validator:
    text = resources.files("quantdesk_research").joinpath(f"schemas/core/{name}.schema.json").read_text("utf-8")
    return Draft202012Validator(json.loads(text))


def _check(name: str, doc: Mapping[str, Any]) -> None:
    errors = sorted(_validator(name).iter_errors(doc), key=lambda e: list(e.absolute_path))
    if errors:
        path = "/".join(str(p) for p in errors[0].absolute_path) or "(root)"
        raise EventError(f"{name}: {errors[0].validator} at {path}")


def _dec(v: Any) -> Decimal | None:
    if v is None:
        return None
    try:
        return Decimal(str(v))
    except InvalidOperation as e:
        raise EventError("number") from e


def _ts(v: str) -> dt.datetime:
    t = dt.datetime.fromisoformat(v.replace("Z", "+00:00"))
    return t.astimezone(dt.UTC)


def normalise(
    events: Iterable[Mapping[str, Any]],
    intents: Iterable[Mapping[str, Any]],
    arrivals: Iterable[Mapping[str, Any]] = (),
) -> tuple[list[OrderEvent], int]:
    """(analysis events, count of order events whose intent is unknown or not an analysed kind)."""
    from quantdesk_research.accounts import require_live  # here: accounts imports EventError from this module

    intents, events = list(intents), list(events)
    for doc in intents:
        _check("intent", doc)
    for doc in events:
        _check("order_event", doc)
    # D-032: only the live account's rows are live evidence. A day of paper rows is refused whole (NotLiveEvidence),
    # and a day that mixes accounts, or an event whose intent is another account's, cannot be read.
    require_live([*events, *intents])
    by_intent: dict[str, Mapping[str, Any]] = {}
    for i in intents:
        by_intent[i["intent_id"]] = i
    quotes: dict[str, tuple[Decimal | None, Decimal | None]] = {}
    for a in arrivals:
        quotes[str(a["intent_id"])] = (_dec(a.get("bid")), _dec(a.get("ask")))
    groups: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for e in events:
        groups[e["intent_id"]].append(e)

    out: list[OrderEvent] = []
    skipped = 0
    for iid, evs in groups.items():
        intent = by_intent.get(iid)
        if intent is None or intent["kind"] not in KINDS_ANALYSED or intent["engine"] not in ENGINES:
            skipped += len(evs)
            continue
        evs = sorted(evs, key=lambda e: e["seq"])
        sent = next((e for e in evs if e["event"] == "sent"), None)
        if sent is None:
            skipped += len(evs)
            continue
        bid, ask = quotes.get(iid, (None, None))
        order = intent["order"]
        common: dict[str, Any] = {
            "order_id": iid,
            "engine": intent["engine"],
            "symbol": intent["occ"] or intent["symbol"],
            "side": intent["side"],
        }
        qty = Decimal(intent["qty"])
        out.append(
            OrderEvent(
                f"{iid}:{sent['seq']}",
                event_type="submitted",
                ts=_ts(sent["ts"]),
                qty=qty,
                price=_dec(order["limit_price"]),
                decision_price=_dec(intent["risk"]["decision_price"]),
                arrival_bid=bid,
                arrival_ask=ask,
                **common,
            )
        )
        prev_q, prev_avg = Decimal(0), Decimal(0)
        for e in evs:
            ev = e["event"]
            cum, avg = _dec(e["qty_filled"]), _dec(e["avg_price"])
            if ev in FILL_TYPES and cum is not None and avg is not None and cum > prev_q:
                inc = cum - prev_q
                price = (cum * avg - prev_q * prev_avg) / inc
                if price <= 0:
                    raise EventError("fill_price")
                kind = "fill" if cum >= qty else "partial_fill"
                out.append(
                    OrderEvent(f"{iid}:{e['seq']}", event_type=kind, ts=_ts(e["ts"]), qty=inc, price=price, **common)
                )
                prev_q, prev_avg = cum, avg
            elif ev == "rejected":
                out.append(OrderEvent(f"{iid}:{e['seq']}", event_type="rejected", ts=_ts(e["ts"]), qty=qty, **common))
            elif ev == "cancel_confirmed":
                status = e["broker_status"]
                kind = "expired" if status == "expired" else "canceled"
                out.append(OrderEvent(f"{iid}:{e['seq']}", event_type=kind, ts=_ts(e["ts"]), qty=qty, **common))
    return out, skipped


def read_jsonl(path: Path) -> Iterator[dict[str, Any]]:
    """Rows of a JSON-lines file; a row that is not an object raises EventError with its line number."""
    with path.open(encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError as e:
                raise EventError(f"line {n}: json") from e
            if not isinstance(row, dict):
                raise EventError(f"line {n}: row")
            yield row
