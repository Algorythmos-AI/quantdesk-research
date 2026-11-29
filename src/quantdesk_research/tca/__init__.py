"""Transaction-cost analysis: slippage, fill rate, time to fill and spread paid, per engine per day."""

from quantdesk_research.tca.events import EventError, OrderEvent, normalise, read_jsonl
from quantdesk_research.tca.metrics import OrderCost, Stat, TcaDay, analyse, order_cost

__all__ = [
    "EventError",
    "OrderCost",
    "OrderEvent",
    "Stat",
    "TcaDay",
    "analyse",
    "normalise",
    "order_cost",
    "read_jsonl",
]
