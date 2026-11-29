from __future__ import annotations

import datetime as dt
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from quantdesk_research.attribution import RoundTrip, attribute, split
from quantdesk_research.attribution.pnl import AttributionError
from quantdesk_research.drift import DriftDecision, DriftError, compare_decisions

D = Decimal
DAY = dt.date(2026, 11, 20)


def trip(**kw: object) -> RoundTrip:
    base: dict[str, object] = dict(
        trade_id="t1",
        engine="gap_hunter",
        day=DAY,
        side="long",
        qty=D(100),
        entry_decision=D("10.00"),
        entry_fill=D("10.02"),
        exit_decision=D("10.50"),
        exit_fill=D("10.47"),
        fees=D("1.00"),
    )
    base.update(kw)
    return RoundTrip(**base)  # type: ignore[arg-type]


def test_long_round_trip_splits_into_its_four_parts() -> None:
    a = split(trip(reference_price=D("10.20")))
    assert a.entry == D("20.00")  # (10.20 - 10.00) * 100
    assert a.exit == D("30.00")  # (10.50 - 10.20) * 100
    assert a.slippage == D("-5.00")  # entry paid 0.02 more, exit got 0.03 less
    assert a.fees == D("-1.00")
    assert a.net == D("44.00") == (D("10.47") - D("10.02")) * 100 - D(1)


def test_short_round_trip_gains_when_price_falls() -> None:
    a = split(trip(side="short", entry_fill=D("10.00"), exit_decision=D("9.50"), exit_fill=D("9.52")))
    assert a.net == (D("10.00") - D("9.52")) * 100 - D(1)


def test_without_a_reference_all_gross_pnl_sits_in_exit() -> None:
    a = split(trip())
    assert a.entry == 0 and a.exit == D("50.00")


def test_option_multiplier_scales_everything() -> None:
    a = split(
        trip(
            multiplier=D(100),
            qty=D(1),
            entry_decision=D("1.00"),
            entry_fill=D("1.00"),
            exit_decision=D("1.50"),
            exit_fill=D("1.50"),
            fees=D("0.65"),
        )
    )
    assert a.net == D("50.00") - D("0.65")


@pytest.mark.parametrize("patch", [{"side": "flat"}, {"qty": D(0)}, {"fees": D(-1)}, {"exit_fill": D(0)}])
def test_bad_round_trips_are_refused(patch: dict[str, object]) -> None:
    with pytest.raises(AttributionError):
        split(trip(**patch))


def test_a_trade_is_attributed_once_and_days_are_summed() -> None:
    days = attribute(
        [
            trip(trade_id="a"),
            trip(trade_id="b", exit_fill=D("9.00")),
            trip(trade_id="c", day=DAY + dt.timedelta(days=1)),
        ]
    )
    assert [(d.day, d.trades, d.winners) for d in days] == [(DAY, 2, 1), (DAY + dt.timedelta(days=1), 1, 1)]
    with pytest.raises(AttributionError):
        attribute([trip(), trip()])


px = st.decimals(min_value=D("0.01"), max_value=D("2000"), places=4)


@given(
    st.sampled_from(["long", "short"]),
    st.decimals(min_value=D("0.001"), max_value=D("5000"), places=3),
    px,
    px,
    px,
    px,
    st.one_of(st.none(), px),
    st.decimals(min_value=D(0), max_value=D("500"), places=2),
    st.sampled_from([D(1), D(100)]),
)
def test_the_four_parts_always_sum_to_the_realised_pnl(
    side: str,
    qty: Decimal,
    ed: Decimal,
    ef: Decimal,
    xd: Decimal,
    xf: Decimal,
    ref: Decimal | None,
    fees: Decimal,
    mult: Decimal,
) -> None:
    t = trip(
        side=side,
        qty=qty,
        entry_decision=ed,
        entry_fill=ef,
        exit_decision=xd,
        exit_fill=xf,
        fees=fees,
        reference_price=ref,
        multiplier=mult,
    )
    a = split(t)
    direction = D(1) if side == "long" else D(-1)
    assert a.entry + a.exit + a.slippage + a.fees == a.net
    assert a.net == (xf - ef) * direction * qty * mult - fees


# ---------------------------------------------------------------- drift
def dd(
    key: str, decision: str, code: str | None = None, day: dt.date = DAY, engine: str = "gap_hunter"
) -> DriftDecision:
    return DriftDecision(engine, day, key, decision, code)


REGISTERED = {"blocking_quote_check": "Blocking quote checks"}


def test_drift_counts_identical_explained_unexplained_and_one_sided() -> None:
    live = [dd("a", "enter"), dd("b", "skip", "blocking_quote_check"), dd("c", "skip"), dd("d", "enter")]
    paper = [dd("a", "enter"), dd("b", "enter"), dd("c", "enter"), dd("e", "enter")]
    d = compare_decisions(live, paper, REGISTERED)[0]
    assert (d.live, d.paper, d.identical, d.explained, d.unexplained, d.live_only, d.paper_only) == (
        4,
        4,
        1,
        1,
        1,
        1,
        1,
    )
    assert d.transitions == {"enter_to_skip": 2} and d.explained_by == {"blocking_quote_check": 1}
    assert d.agreement_rate == D(1) / D(5)


def test_an_unregistered_code_does_not_explain_a_difference() -> None:
    d = compare_decisions([dd("a", "skip", "made_up")], [dd("a", "enter")], REGISTERED)[0]
    assert d.explained == 0 and d.unexplained == 1


def test_drift_is_per_engine_and_day_and_refuses_duplicate_keys() -> None:
    days = compare_decisions(
        [
            dd("a", "enter"),
            dd("a", "enter", engine="options_clone"),
            dd("a", "enter", day=DAY + dt.timedelta(days=1)),
        ],
        [dd("a", "enter")],
        REGISTERED,
    )
    assert len(days) == 3
    with pytest.raises(DriftError):
        compare_decisions([dd("a", "x"), dd("a", "y")], [], REGISTERED)


def test_empty_day_has_no_agreement_rate() -> None:
    assert compare_decisions([], [], REGISTERED) == []


@given(
    st.lists(
        st.tuples(st.text("abcdefgh", min_size=1, max_size=3), st.sampled_from(["enter", "skip", "wait"])),
        unique_by=lambda t: t[0],
        max_size=10,
    )
)
def test_identical_sides_agree_completely(rows: list[tuple[str, str]]) -> None:
    side = [dd(k, v) for k, v in rows]
    days = compare_decisions(side, side, REGISTERED)
    for d in days:
        assert d.identical == d.live == d.paper and d.unexplained == 0 and d.agreement_rate == D(1)
