from __future__ import annotations

import datetime as dt
import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from quantdesk_research.tca import EventError, OrderEvent, analyse, order_cost, parse_event, read_events
from quantdesk_research.tca.metrics import half_spread_bps, mid, percentile, slippage_bps, vwap, weighted_mean

D = Decimal
T = dt.datetime(2026, 11, 20, 14, 31, tzinfo=dt.UTC)  # 09:31 New York


def ev(
    kind: str,
    order: str = "o1",
    secs: int = 0,
    side: str = "buy",
    qty: str = "100",
    price: str | None = None,
    decision: str | None = None,
    bid: str | None = None,
    ask: str | None = None,
    fee: str = "0",
    engine: str = "gap_hunter",
) -> OrderEvent:
    return OrderEvent(
        f"{order}-{kind}-{secs}",
        order,
        engine,
        kind,
        T + dt.timedelta(seconds=secs),
        "XXX",
        side,
        D(qty),
        None if price is None else D(price),
        None if decision is None else D(decision),
        None if bid is None else D(bid),
        None if ask is None else D(ask),
        D(fee),
    )


def test_buy_filled_above_decision_costs_and_a_sell_filled_below_costs() -> None:
    buy = order_cost([ev("submitted", decision="10", bid="9.99", ask="10.01"), ev("fill", secs=2, price="10.10")])
    sell = order_cost(
        [
            ev("submitted", side="sell", decision="10", bid="9.99", ask="10.01"),
            ev("fill", side="sell", secs=2, price="9.90"),
        ]
    )
    assert buy is not None and sell is not None
    assert buy.slippage_decision_bps == D(100) and sell.slippage_decision_bps == D(100)


def test_a_fill_inside_the_spread_the_three_numbers_differ() -> None:
    """Decided at 10.00; at arrival the market is 9.98 / 10.04 (mid 10.01); a buy fills at 10.02, inside the spread."""
    o = order_cost([ev("submitted", decision="10.00", bid="9.98", ask="10.04"), ev("fill", secs=1, price="10.02")])
    assert o is not None
    assert o.slippage_decision_bps == D("20")  # (10.02 - 10.00) / 10.00
    assert round(o.slippage_arrival_bps or D(0), 4) == round(D("0.01") / D("10.01") * 10000, 4)
    assert round(o.spread_paid_bps or D(0), 4) == round(D("0.03") / D("10.01") * 10000, 4)
    assert len({o.slippage_decision_bps, o.slippage_arrival_bps, o.spread_paid_bps}) == 3


def test_partial_then_full_fill_uses_the_weighted_price_and_times() -> None:
    o = order_cost(
        [
            ev("submitted", decision="10"),
            ev("partial_fill", secs=3, qty="40", price="10.00"),
            ev("fill", secs=9, qty="60", price="10.05"),
        ]
    )
    assert o is not None
    assert o.avg_fill == D("10.03") and o.filled_qty == D(100)
    assert o.seconds_to_first_fill == D(3) and o.seconds_to_full_fill == D(9)


def test_zero_fill_order_has_no_cost_numbers_not_zero() -> None:
    o = order_cost([ev("submitted", decision="10", bid="9.99", ask="10.01"), ev("canceled", secs=30)])
    assert o is not None
    assert o.avg_fill is None and o.slippage_decision_bps is None and o.spread_paid_bps is None
    assert o.seconds_to_first_fill is None and o.terminal == "canceled"


def test_missing_decision_price_and_crossed_quote_are_none() -> None:
    o = order_cost([ev("submitted", bid="10.05", ask="10.01"), ev("fill", secs=1, price="10.02")])
    assert o is not None and o.slippage_decision_bps is None and o.slippage_arrival_bps is None
    assert o.spread_paid_bps is None
    locked = order_cost([ev("submitted", bid="10.00", ask="10.00"), ev("fill", secs=1, price="10.00")])
    assert locked is not None and locked.slippage_arrival_bps == D(0) and locked.spread_paid_bps == D(0)


def test_orders_without_a_submit_event_are_counted_not_analysed() -> None:
    days = analyse([ev("fill", order="orphan", price="10")])
    assert len(days) == 1 and days[0].orders == 0 and days[0].skipped_events == 1


def test_day_aggregate_per_engine_and_day() -> None:
    events = [
        ev("submitted", "a", decision="10"),
        ev("fill", "a", 2, price="10.10"),
        ev("submitted", "b", decision="20", qty="50"),
        ev("canceled", "b", 60, qty="50"),
        ev("submitted", "c", engine="options_clone", decision="1"),
        ev("fill", "c", 5, price="1.02", engine="options_clone"),
        ev("submitted", "d", decision="10", qty="100"),
        ev("partial_fill", "d", 4, qty="50", price="10"),
        ev("expired", "d", 60, qty="100"),
    ]
    days = {d.engine: d for d in analyse(events)}
    g = days["gap_hunter"]
    assert (g.orders, g.orders_with_fill, g.orders_fully_filled, g.orders_canceled, g.orders_expired) == (
        3,
        2,
        1,
        1,
        1,
    )
    assert g.fill_rate_qty == D(150) / D(250) and g.fill_rate_orders == D(2) / D(3)
    assert g.slippage_decision_bps.n == 2 and g.slippage_decision_bps.missing == 1
    assert g.seconds_to_first_fill_p95.value == D(4)
    assert days["options_clone"].orders == 1


def test_day_is_the_new_york_session_date() -> None:
    late = dt.datetime(2026, 11, 21, 1, 30, tzinfo=dt.UTC)  # 20:30 New York on the 20th
    e = OrderEvent("e", "o", "gap_hunter", "submitted", late, "X", "buy", D(1))
    assert analyse([e])[0].day == dt.date(2026, 11, 20)


def test_adapter_rejects_what_it_cannot_read(tmp_path: Path) -> None:
    good: dict[str, Any] = {
        "event_id": "e1",
        "order_id": "o1",
        "engine": "gap_hunter",
        "event_type": "fill",
        "ts": "2026-11-20T14:32:00+00:00",
        "symbol": "X",
        "side": "buy",
        "qty": "10",
        "price": "5.5",
    }
    assert parse_event(good).price == D("5.5")
    patches: list[dict[str, Any]] = [
        {"ts": "2026-11-20T14:32:00"},
        {"side": "short"},
        {"engine": "x"},
        {"event_type": "weird"},
        {"price": None},
        {"qty": "0"},
        {"qty": "nan"},
        {"price": "-1"},
    ]
    for patch in patches:
        with pytest.raises(EventError):
            parse_event({**good, **patch})
    p = tmp_path / "e.jsonl"
    p.write_text(json.dumps(good) + "\n\n" + json.dumps({**good, "event_id": "e2"}) + "\n")
    assert [e.event_id for e in read_events(p)] == ["e1", "e2"]
    p.write_text(json.dumps(good) + "\n[1]\n")
    with pytest.raises(EventError, match="line 2"):
        list(read_events(p))


# ---------------------------------------------------------------- the arithmetic, by property
prices = st.decimals(min_value=D("0.01"), max_value=D("5000"), places=4)
qtys = st.decimals(min_value=D("0.0001"), max_value=D("100000"), places=4)
sides = st.sampled_from(["buy", "sell"])


@given(sides, prices, prices)
def test_slippage_is_zero_at_the_reference_and_the_two_sides_mirror(side: str, fill: Decimal, ref: Decimal) -> None:
    assert slippage_bps(side, ref, ref) == 0
    a, b = slippage_bps("buy", fill, ref), slippage_bps("sell", fill, ref)
    assert a is not None and b is not None and a == -b


@given(sides, prices, prices, st.decimals(min_value=D("0.5"), max_value=D("50"), places=3))
def test_slippage_does_not_change_when_every_price_is_scaled(
    side: str, fill: Decimal, ref: Decimal, k: Decimal
) -> None:
    a, b = slippage_bps(side, fill, ref), slippage_bps(side, fill * k, ref * k)
    assert a is not None and b is not None and abs(a - b) < D("0.000001")


@given(sides, prices, prices)
def test_a_worse_fill_never_costs_less(side: str, ref: Decimal, delta: Decimal) -> None:
    worse = ref + delta if side == "buy" else max(ref - delta, D("0.0001"))
    better = ref - delta if side == "buy" else ref + delta
    w, b = slippage_bps(side, worse, ref), slippage_bps(side, max(better, D("0.0001")), ref)
    assert w is not None and b is not None and w >= b


@given(st.lists(st.tuples(qtys, prices), min_size=1, max_size=8))
def test_vwap_lies_between_the_lowest_and_highest_fill(fills: list[tuple[Decimal, Decimal]]) -> None:
    v = vwap(fills)
    assert v is not None
    lo, hi = min(p for _, p in fills), max(p for _, p in fills)
    assert lo - D("0.0000001") <= v <= hi + D("0.0000001")


@given(prices, st.decimals(min_value=D("0"), max_value=D("10"), places=4))
def test_half_spread_matches_its_definition(bid: Decimal, width: Decimal) -> None:
    ask = bid + width
    m = mid(bid, ask)
    h = half_spread_bps(bid, ask)
    assert m is not None and h is not None
    assert abs(h - width / 2 / m * 10000) < D("0.000001") and h >= 0


@given(st.lists(st.tuples(prices, qtys), min_size=1, max_size=6))
def test_weighted_mean_is_bounded(pairs: list[tuple[Decimal, Decimal]]) -> None:
    m = weighted_mean(pairs)
    assert m is not None
    assert min(v for v, _ in pairs) - D("0.0000001") <= m <= max(v for v, _ in pairs) + D("0.0000001")


@given(qtys, st.lists(qtys, min_size=1, max_size=5), prices)
def test_fill_rate_is_between_zero_and_one(ordered: Decimal, parts: list[Decimal], price: Decimal) -> None:
    events = [ev("submitted", qty=str(ordered), decision=str(price))]
    events += [ev("partial_fill", secs=i + 1, qty=str(q), price=str(price)) for i, q in enumerate(parts)]
    day = analyse(events)[0]
    assert day.fill_rate_qty is not None and D(0) <= day.fill_rate_qty <= D(1)


@given(st.lists(st.integers(0, 10_000), min_size=1, max_size=30), st.integers(1, 100))
def test_percentile_is_a_member_and_monotone(vals: list[int], pct: int) -> None:
    ds = [D(v) for v in vals]
    p = percentile(ds, pct)
    assert p in ds
    lower = percentile(ds, max(1, pct - 1))
    assert lower is not None and p is not None and lower <= p
