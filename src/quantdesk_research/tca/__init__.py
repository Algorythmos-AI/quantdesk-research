"""Transaction-cost analysis: slippage, fill rate, time to fill and spread paid, per engine per day."""

from quantdesk_research.tca.events import EventError, OrderEvent, parse_event, read_events
from quantdesk_research.tca.metrics import OrderCost, Stat, TcaDay, analyse, order_cost

__all__ = [
    "EventError",
    "OrderCost",
    "OrderEvent",
    "Stat",
    "TcaDay",
    "analyse",
    "order_cost",
    "parse_event",
    "read_events",
]
