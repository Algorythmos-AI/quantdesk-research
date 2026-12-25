"""QD-EXP-0005's scorer: the stop resting at the broker fills just as the bot asks to sell.

The bot keeps its own reason, only the protect leg has a fill. The rows have the shape and the order the order service
journals such a night in; every id, time and plan is made up for the test (a placeholder on 23 December 2026): no
recorded session is read.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from quantdesk_research.rehearsal import armed, armed_job
from tests import test_armed_job as T
from tests import test_auto_arm_scoring as A
from tests.test_automatic_from import DAY, OWNER_ARM, dated
from tests.test_rehearsal import lab_entry, line, qd_signal, tail

SALE = "qd-options_clone-20261223-00000000000000aa"  # the bot's own intent to sell
STOP = "qd-options_clone-20261223-00000000000000bb"  # the bot's own intent to protect
FILLED_AT = "2026-12-23T10:29:58-05:00"  # the stop's fill at the broker: the bar that ends at 10:30
BOOKED = "2026-12-23T15:30:01Z"  # when the order service journaled it: already the next bar
READ = "2026-12-23T10:30:11-05:00"  # when the bot saw the position gone


def answered(leg: str, seq: int, ts: str) -> list[Any]:
    """An order's answer and its resolving, as the order service journals both: nothing filled yet."""
    kw: dict[str, Any] = {"qty_filled": 0, "broker_status": "new"}
    return [
        T.ev("broker_response", seq, leg, ts, **kw),
        T.ev("resolved", seq + 1, leg, ts, reason_code="FOUND_ACK", **kw),
    ]


def filled(leg: str, seq: int, ts: str, at: str | None, n: Any = 1, event: str = "fill") -> dict[str, Any]:
    status = "filled" if event == "fill" else "partially_filled"
    return T.ev(event, seq, leg, ts, at, qty_filled=n, broker_status=status)


def bought(n: int = 1) -> list[Any]:
    """The entry bought and its stop seen resting."""
    return [
        T.ev("intent_received", 3, None, "2026-12-23T15:04:20Z"),
        T.ev("sent", 4, "e0", "2026-12-23T15:04:21Z", order_type="limit", qty=n),
        *answered("e0", 5, "2026-12-23T15:04:21.2Z"),
        filled("e0", 7, "2026-12-23T15:04:22Z", "2026-12-23T10:04:21.5-05:00", n),
        T.ev("sent", 8, "p0", "2026-12-23T15:04:23Z", order_type="stop"),
        *answered("p0", 9, "2026-12-23T15:04:23.2Z"),
        T.ev("protected", 11, "p0", "2026-12-23T15:04:26Z", qty_filled=0, broker_status="new"),
    ]


def asked(seq: int, ts: str, intent: str = SALE) -> dict[str, Any]:
    return {**T.ev("intent_received", seq, None, ts), "intent_id": intent}


def no_trade(seq: int, ts: str, intent: str = SALE) -> dict[str, Any]:
    row = T.ev("rejected", seq, None, ts, reason_code="NO_TRADE", reason_codes=["NO_TRADE"])
    return {**row, "intent_id": intent}


def stop(n: Any = 1, at: str | None = FILLED_AT, seq: int = 16) -> dict[str, Any]:
    return filled("p0", seq, BOOKED, at, n)


def sale(n: Any = 1, leg: str = "x0") -> list[Any]:
    """Our own order to sell, sent and filled."""
    return [
        T.ev("sent", 20, leg, "2026-12-23T15:30:02Z", order_type="limit"),
        *answered(leg, 21, "2026-12-23T15:30:02.2Z"),
        filled(leg, 23, "2026-12-23T15:30:03Z", "2026-12-23T10:30:02.5-05:00", n),
    ]


CANCEL = T.ev("cancel_requested", 15, "p0", "2026-12-23T15:29:58Z")
CANCELLED = T.ev("cancel_confirmed", 17, "p0", "2026-12-23T15:30:01Z", qty_filled=0, broker_status="canceled")
ASKED = asked(14, "2026-12-23T15:29:57Z")
# the three orders in which the order service journals the race
RACES = {
    "asked to sell, then the fill is booked": [*bought(), ASKED, stop()],
    "the stop fills while its cancel is pending": [*bought(), ASKED, CANCEL, stop()],
    "the fill is booked, then asked to sell": [*bought(), stop(), asked(18, "2026-12-23T15:30:01.5Z")],
}
RACE = RACES["asked to sell, then the fill is booked"]
# The owner's yes on QD-EXP-0005 rule 14; without it the race is read as QD-EXP-0004 reads it (test_scoring_record).
DECIDES = {"stop_fill_decides_exit": "true"}
RACED = pytest.mark.parametrize("orders", RACES.values(), ids=RACES.keys())
LAB_AT = "2026-12-23T10:30:05-05:00"  # the paper desk's poll that saw its own exit: the bar after the fill's


def plans(bot: Any, lab: Any, lab_at: str = LAB_AT, **kw: Any) -> dict[str, Any]:
    """Both desks' plans of the one trade, closed with these reasons."""
    both = {**T.KEY, "trade_id": "2026-12-23-O-1", "state": "closed", "filled": True}
    own = {"exit_reason": bot, "exit_at": READ, "entry_id": T.I1, "exit_ids": [SALE], "protect_id": None}
    return {
        "cplan": {**both, "filled_at": "2026-12-23T10:04:31-05:00", **own, **kw},
        "lplan": {
            **both,
            "filled_at": "2026-12-23T10:04:40-05:00",
            "exit_reason": lab,
            "exit_at": lab_at,
            "broker_stop": None,
        },
    }


def scored(tmp: Path, mp: pytest.MonkeyPatch, orders: list[Any], bot: Any, lab: Any, **kw: Any) -> tuple[Any, ...]:
    """The exit code, the status of each difference and the notes that say a reason was read from the leg."""
    code, doc = A.night(tmp, mp, owner=DECIDES, orders=orders, **plans(bot, lab, **kw))
    assert doc["verdict"] == {0: "pass", 1: "fail", 3: "insufficient"}[code]
    return code, [r["status"] for r in doc.get("runs", [])], from_the_leg(doc)


def from_the_leg(doc: dict[str, Any]) -> list[str]:
    return [n for n in doc.get("notes", []) if "from the leg" in n]


def note(reason: str) -> str:
    return (
        "10:04: the stop resting at the broker sold all of QuantDesk's position: its exit is read from the leg that "
        f"filled, as broker-stop (the bot wrote: {reason})"
    )


# ---- the race ---------------------------------------------------------------------------------------------------------


@RACED
@pytest.mark.parametrize("lab", ["premium", "breakeven", "broker-stop"])
@pytest.mark.parametrize("bot", ["premium", "breakeven"])
def test_a_stop_that_fills_as_the_bot_asks_to_sell_is_read_as_the_stops_exit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, orders: list[Any], bot: str, lab: str
) -> None:
    """Wanted: only the stop sold, so the exit is `broker-stop` at the broker's time, whatever the bot wrote. Until
    now no exit leg with a time is found and the night is `insufficient`, or fails where the two words differ."""
    status = [] if lab == "broker-stop" else ["explained"]
    assert scored(tmp_path, monkeypatch, orders, bot, lab) == (0, status, [note(bot)])


@pytest.mark.parametrize("audit", [[A.GRANT, A.SEQ_ARM, A.TAKEN], [OWNER_ARM]], ids=["automatic", "by hand"])
def test_it_is_read_so_however_the_night_was_armed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, audit: list[Any]
) -> None:
    code, _ = A.night(tmp_path, monkeypatch, owner=DECIDES, orders=RACE, audit=audit, **plans("premium", "premium"))
    assert code == 0


@pytest.mark.parametrize("lab", ["time", "target", "next-level", "chart", "flatten", "day-loss"])
@pytest.mark.parametrize("bot", ["premium", "time", "flatten"])
def test_against_any_other_reason_of_the_paper_desk_it_stays_a_difference(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bot: str, lab: str
) -> None:
    """The table is not touched: a stop's exit pairs with `premium`, `breakeven` and `broker-stop` alone. Where the
    bot wrote the paper desk's own word (`time` and `time`), the stop still sold, not the rule."""
    assert scored(tmp_path, monkeypatch, RACE, bot, lab) == (1, ["unexplained"], [note(bot)])


def test_a_flatten_whose_stop_sold_is_the_stops_exit_too(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert scored(tmp_path, monkeypatch, RACE, "flatten", "premium") == (0, ["explained"], [note("flatten")])


@pytest.mark.parametrize("lab", ["premium", "broker-stop"])
def test_a_stop_of_two_contracts_filled_in_two_parts_is_one_exit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, lab: str
) -> None:
    """The count is a running one, and the position is closed at the time of the last part."""
    first = filled("p0", 13, "2026-12-23T15:20:01Z", "2026-12-23T10:20:00-05:00", 1, "partial_fill")
    code, _, notes = scored(tmp_path, monkeypatch, [*bought(2), first, ASKED, stop(2)], "premium", lab)
    assert (code, notes) == (0, [note("premium")])


@pytest.mark.parametrize("lab", ["premium", "broker-stop"])
def test_a_stop_that_replaced_the_first_one_is_the_stops_exit_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, lab: str
) -> None:
    """A stop moved to a new level is a second protect leg: the first was cancelled unfilled, the second sold all."""
    moved = [
        {**CANCEL, "ts": "2026-12-23T15:20:00Z"},
        {**CANCELLED, "ts": "2026-12-23T15:20:01Z"},
        T.ev("sent", 18, "p1", "2026-12-23T15:20:02Z", order_type="stop"),
        *answered("p1", 19, "2026-12-23T15:20:02.2Z"),
        T.ev("protected", 21, "p1", "2026-12-23T15:20:05Z", qty_filled=0, broker_status="new"),
        ASKED,
        filled("p1", 23, BOOKED, FILLED_AT),
    ]
    code, _, notes = scored(tmp_path, monkeypatch, [*bought(), *moved], "premium", lab)
    assert (code, notes) == (0, [note("premium")])


# ---- the time is the broker's -----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("lab_at", "code"),
    [
        pytest.param("2026-12-23T10:29:59-05:00", 0, id="the fill's own bar, before the row was written"),
        pytest.param("2026-12-23T10:31:59-05:00", 0, id="the end of the bar after the fill's"),
        pytest.param("2026-12-23T10:32:05-05:00", 1, id="two bars after the fill, one after the row and the bot"),
        pytest.param("2026-12-23T10:27:59-05:00", 1, id="the bar before the fill's"),
    ],
)
@pytest.mark.parametrize("lab", ["premium", "breakeven", "broker-stop"])
def test_the_window_is_counted_from_the_brokers_fill_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, lab: str, lab_at: str, code: int
) -> None:
    assert scored(tmp_path, monkeypatch, RACE, "premium", lab, lab_at=lab_at)[0] == code


@pytest.mark.parametrize("at", [None, "x", "2026-12-23T10:29:58"], ids=["none", "not a time", "no zone"])
@pytest.mark.parametrize("lab", ["premium", "breakeven", "broker-stop"])
def test_a_stop_with_no_time_of_the_broker_is_never_a_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, lab: str, at: str | None
) -> None:
    """The record's own words: with no broker fill time journaled the exit time is unknown, never the bot's."""
    orders = [*bought(), ASKED, stop(at=at)]
    assert scored(tmp_path, monkeypatch, orders, "premium", lab)[:2] == (3, ["unknown"])


# ---- what stays as it was -----------------------------------------------------------------------------------------------


PART = filled("p0", 16, BOOKED, FILLED_AT, 1, "partial_fill")
SECOND_STOP = [
    T.ev("sent", 24, "p1", "2026-12-23T15:30:04Z", order_type="stop"),
    *answered("p1", 25, "2026-12-23T15:30:04.2Z"),
    T.ev("protected", 27, "p1", "2026-12-23T15:30:05Z", qty_filled=0, broker_status="new"),
    filled("p1", 28, "2026-12-23T15:30:07Z", "2026-12-23T10:30:06-05:00", 1),
]


@pytest.mark.parametrize("lab", ["premium", "broker-stop"])
@pytest.mark.parametrize(
    ("orders", "premium"),
    [
        pytest.param([*bought(2), ASKED, stop()], (3, ["unknown"]), id="one of two sold"),
        pytest.param([*bought(2), ASKED, PART], (3, ["unknown"]), id="one of two sold, in part"),
        pytest.param([*bought(1), ASKED, stop(2)], (3, ["unknown"]), id="more sold than bought"),
        pytest.param([*bought(2), ASKED, PART, *sale()], (1, ["unexplained"]), id="one by the stop, one by our sale"),
        pytest.param([*bought(2), ASKED, PART, *sale(leg="f0")], (1, ["unexplained"]), id="one by the stop, one flat"),
        pytest.param([*bought(2), PART, *SECOND_STOP], (1, ["unexplained"]), id="one by each of two stops"),
        pytest.param([*RACE, *sale()], (1, ["unexplained"]), id="all by the stop and one more by our sale"),
        pytest.param([*bought(), ASKED, stop(None)], (3, ["unknown"]), id="no count on the stop's fill"),
        pytest.param([*bought(), ASKED, stop("1")], (3, ["unknown"]), id="a count that is a word"),
        pytest.param([*bought(), ASKED, stop(True)], (3, ["unknown"]), id="a count that is no number"),
        pytest.param([*bought(), ASKED, stop(0)], (3, ["unknown"]), id="a fill of none"),
    ],
)
def test_any_other_way_the_position_was_closed_is_read_as_before(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, orders: list[Any], premium: tuple[Any, ...], lab: str
) -> None:
    """Passes today and must keep passing: today's rule, so the paper desk's other word is a difference."""
    want = premium if lab == "premium" else (1, ["unexplained"])
    assert scored(tmp_path, monkeypatch, orders, "premium", lab) == (*want, [])


@pytest.mark.parametrize(
    ("lab", "want"),
    [("premium", (3, ["unknown"])), ("breakeven", (1, ["unexplained"])), ("broker-stop", (1, ["unexplained"]))],
)
@pytest.mark.parametrize(
    "row",
    [
        pytest.param({**sale()[3], "client_order_id": "zzz-x0"}, id="an id that is not its intent's"),
        pytest.param({**sale()[3], "client_order_id": None}, id="a fill with no id"),
        pytest.param({**sale()[3], "intent_id": SALE}, id="our sale's fill under another intent"),
        pytest.param({**sale()[3], "intent_id": None}, id="our sale's fill under no intent"),
    ],
)
def test_a_fill_whose_order_cannot_be_read_leaves_the_exit_as_it_was(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, row: dict[str, Any], lab: str, want: tuple[Any, ...]
) -> None:
    """Passes today and must keep passing: with one such row on the night nobody can say that the stop alone sold."""
    assert scored(tmp_path, monkeypatch, [*RACE, row], "premium", lab) == (*want, [])


@pytest.mark.parametrize("lab", ["premium", "breakeven", "broker-stop"])
def test_a_stop_written_by_the_bot_while_our_sale_filled_stays_as_it_was(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, lab: str
) -> None:
    """Passes today and must keep passing: the other way round is not read from the leg."""
    orders = [*bought(), ASKED, CANCEL, CANCELLED, *sale()]
    assert scored(tmp_path, monkeypatch, orders, "broker-stop", lab) == (3, ["unknown"], [])


@pytest.mark.parametrize(("lab", "want"), [("premium", (0, [])), ("broker-stop", (1, ["unexplained"]))])
def test_a_night_our_own_sale_closed_stays_as_it_was(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, lab: str, want: tuple[Any, ...]
) -> None:
    """Passes today and must keep passing: the table has no line for our `premium` against the paper desk's stop."""
    orders = [*bought(), ASKED, CANCEL, CANCELLED, *sale()]
    assert scored(tmp_path, monkeypatch, orders, "premium", lab) == (*want, [])


@pytest.mark.parametrize("lab", ["premium", "broker-stop"])
def test_a_plain_stop_out_stays_a_pass(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, lab: str) -> None:
    """Passes today and must keep passing: the bot wrote `broker-stop` itself, so nothing was read for it."""
    code, _, notes = scored(tmp_path, monkeypatch, [*bought(), stop()], "broker-stop", lab)
    assert (code, notes) == (0, [])


@pytest.mark.parametrize("lab", ["premium", "broker-stop"])
@pytest.mark.parametrize(
    "refused",
    [
        pytest.param([ASKED, no_trade(19, "2026-12-23T15:30:02Z")], id="the sale"),
        pytest.param(
            [
                asked(17, "2026-12-23T15:30:01.5Z", STOP),
                no_trade(18, "2026-12-23T15:30:01.5Z", STOP),
                asked(19, "2026-12-23T15:30:02Z"),
                no_trade(20, "2026-12-23T15:30:02Z"),
            ],
            id="a stop and the sale",
        ),
    ],
)
def test_a_sale_refused_because_nothing_is_left_to_sell_still_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, refused: list[Any], lab: str
) -> None:
    """`NO_TRADE` is not in QD-DEC-0005's list: the exit is explained, the refusal is not."""
    assert scored(tmp_path, monkeypatch, [*bought(), stop(), *refused], "premium", lab)[0] == 1


@pytest.mark.parametrize("lab", ["premium", "broker-stop"])
@pytest.mark.parametrize(
    "plan",
    [
        pytest.param({"state": "open"}, id="open"),
        pytest.param({"state": "exiting"}, id="exiting"),
        pytest.param({"state": "unresolved"}, id="unresolved"),
        pytest.param({"state": None}, id="no state"),
        pytest.param({"exit_reason": None}, id="no reason"),
        pytest.param({"exit_reason": ""}, id="an empty reason"),
    ],
)
def test_a_plan_that_is_not_closed_with_a_reason_stays_unknown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, plan: dict[str, Any], lab: str
) -> None:
    """Passes today and must keep passing."""
    assert scored(tmp_path, monkeypatch, RACE, "premium", lab, **plan) == (3, ["unknown"], [])


@pytest.mark.parametrize("reason", [["premium"], 7, True, " "], ids=["a list", "a number", "a yes", "a blank"])
@pytest.mark.parametrize("lab", ["premium", "broker-stop"])
def test_a_reason_that_is_no_word_is_never_a_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reason: Any, lab: str
) -> None:
    code, _, notes = scored(tmp_path, monkeypatch, RACE, reason, lab)
    assert code != 0 and notes == []


def test_the_words_a_note_repeats_are_the_records_own_ten(repo_root: Path) -> None:
    """The rules of the clone's `decide.exit_reason`, in the record's list of them."""
    names = [
        "flatten",
        "day-loss",
        "blind",
        "stock-feed-stalled",
        "chart",
        "breakeven",
        "premium",
        "time",
        "next-level",
        "target",
    ]
    assert set(names) == armed.EXIT_RULES
    text = " ".join((repo_root / "registry/records/experiments/QD-EXP-0004.md").read_text().split())
    assert "in its registered order (" + ", ".join(f"`{n}`" for n in names) + ")" in text


def test_a_word_the_record_does_not_name_is_not_repeated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The report prints a reason of the record's list by name, any other as one that is not in it."""
    got = scored(tmp_path, monkeypatch, RACE, "zzz 123", "premium")
    assert got == (0, ["explained"], [note("a reason the record does not name")])


# ---- the leg that closed it, alone --------------------------------------------------------------------------------------


def test_the_fill_that_closed_the_position_is_the_stops_last_one() -> None:
    part = filled("p0", 13, "2026-12-23T15:20:01Z", "2026-12-23T10:20:00-05:00", 1, "partial_fill")
    whole = {**stop(), "event": "partial_fill", "broker_status": "partially_filled"}  # its count says all was sold
    for rows, want in (
        (RACE, RACE[-1]),
        ([*bought(2), part, ASKED, stop(2)], stop(2)),
        ([*bought(), stop()], stop()),
        ([*bought(), whole], whole),
    ):
        assert armed.closed_by_the_stop(rows, T.I1) == want


def test_another_trades_orders_are_not_this_ones() -> None:
    """A second trade of the night, sold by our own order, takes nothing from the first one's stop."""
    other = [{**r, "intent_id": STOP, "client_order_id": f"{STOP}-{leg}"} for r, leg in ((bought()[4], "e0"),)]
    other += [{**r, "intent_id": STOP, "client_order_id": f"{STOP}-x0"} for r in sale()]
    assert armed.closed_by_the_stop([*RACE, *other], T.I1) == RACE[-1]
    assert armed.closed_by_the_stop([*RACE, *other], STOP) is None


@pytest.mark.parametrize(
    "rows",
    [
        pytest.param([], id="nothing"),
        pytest.param(bought(), id="nothing sold"),
        pytest.param([stop()], id="nothing bought"),
        pytest.param([*bought(), {**CANCELLED, "qty_filled": 1}], id="a count and no fill row"),
        pytest.param([*bought(), stop(), {**sale()[1], "qty_filled": 1}], id="our sale answered with a count"),
        pytest.param([*bought(), stop(), {**sale()[1], "broker_status": "filled"}], id="our sale answered as filled"),
        pytest.param([*bought(), stop(), {**sale(leg="f0")[1], "qty_filled": 1}], id="a flatten answered with a count"),
        pytest.param([*bought(), stop(), {**sale()[1], "qty_filled": "0"}], id="our sale answered with a word"),
        pytest.param([*bought(), stop(), {**CANCELLED, "client_order_id": f"{T.I1}-p1", "qty_filled": 1}], id="two"),
        pytest.param([*bought(), stop(), {**CANCELLED, "qty_filled": -1}], id="a count under none"),
        pytest.param([*bought(), stop(), {**CANCELLED, "qty_filled": 2}], id="a later count that is higher"),
        pytest.param([*bought(2), stop(2), filled("p0", 17, BOOKED, FILLED_AT, 1)], id="a last count that is lower"),
        pytest.param([*bought(), {**bought()[2], "qty_filled": 2}, stop()], id="more bought than the fill says"),
        pytest.param([*bought(), {**bought()[4], "client_order_id": f"{T.I1}-e1"}, stop()], id="bought twice"),
        pytest.param([*bought(2), bought()[4], stop()], id="a later count of the entry that is lower"),
        pytest.param([*bought(), {**bought()[4], "qty_filled": None}, stop()], id="no count on a fill of the entry"),
        pytest.param([*bought(), stop(), {**CANCELLED, "client_order_id": "zzz-x0"}], id="an id that is not ours"),
        pytest.param([*bought(), stop(), {**CANCELLED, "event": ["fill"]}], id="a row that says nothing readable"),
    ],
)
def test_rows_that_leave_a_doubt_are_not_the_stops_exit(rows: list[Any]) -> None:
    assert armed.closed_by_the_stop(rows, T.I1) is None


# ---- two plans that name one entry -----------------------------------------------------------------------------------


OTHER = "qd-options_clone-20261223-00000000000000cc"  # a second entry of the bot, with an id of its own
LATER = "10:26"  # the bar of its signal


def of_the_other(rows: list[Any]) -> list[Any]:
    """The same trade once more, under the second entry's id."""
    own = [r for r in rows if r["intent_id"] == T.I1]
    cid = [r["client_order_id"] for r in own]
    return [
        {**r, "intent_id": OTHER, "client_order_id": c and c.replace(T.I1, OTHER), "seq": r["seq"] + 40}
        for r, c in zip(own, cid, strict=True)
    ]


def two_plans(
    tmp: Path,
    mp: pytest.MonkeyPatch,
    orders: list[Any],
    bots: tuple[str, str],
    *,
    entry: str = T.I1,
    bar: str = LATER,
    lab: str = "premium",
    filled: bool = True,
    day: str | None = f'"{DAY}"',
) -> tuple[Any, ...]:
    """A night on which each desk holds two plans, the bot's second one naming `entry`: the exit code, the status of
    each difference and the notes on a shared entry."""
    mp.setattr(armed_job, "EVIDENCE_BUILDS", frozenset({T.D48}))
    mp.setattr(armed_job, "LATCH_BUILDS", frozenset({T.D48}))
    base = T.stage(tmp / "in", orders=orders, evidence=A.CLEAN, audit=[OWNER_ARM])
    both = [plans(bot, lab) for bot in bots]
    second = {"trade_id": "2026-12-23-O-2", "signal_bar": bar}
    if not filled:
        for p in both:
            p["cplan"].update(state="rejected", filled=False, exit_reason=None, exit_at=None)
            p["lplan"].update(state="rejected", filled=False, exit_reason=None, exit_at=None)
    A.restage(base, "clone-plans.jsonl", [both[0]["cplan"], {**both[1]["cplan"], **second, "entry_id": entry}])
    A.restage(base, "lab-plans.jsonl", [both[0]["lplan"], {**both[1]["lplan"], **second}])
    if bar != T.KEY["signal_bar"]:
        entered = line(bar, [qd_signal(gates={}, reason=None, failed=[], why=None)], action="entered")
        A.restage(base, "lab.jsonl", [lab_entry("10:04"), lab_entry(bar), tail()])
        A.restage(base, "clone-decisions.jsonl", [*A.staged(base, "clone-decisions.jsonl"), entered])
    code = T.go(tmp, dated(T.registry(tmp, A.R), day, **DECIDES))
    doc = T.result(tmp)
    return code, [r["status"] for r in doc["runs"]], [n for n in doc["notes"] if "one entry" in n]


def shared(bar: str) -> str:
    return f"{bar}: more than one of the bot's plans names this one entry: whose exit its fills are is unknown"


ONE_BAR = T.KEY["signal_bar"]
WHERE = pytest.mark.parametrize("bar", [LATER, ONE_BAR], ids=["at two signals", "at one signal"])


@WHERE
@pytest.mark.parametrize("lab", ["premium", "broker-stop"])
@pytest.mark.parametrize(
    "bots",
    [("premium", "premium"), ("premium", "broker-stop"), ("broker-stop", "broker-stop"), ("broker-stop", "time")],
)
def test_one_stop_is_never_the_exit_of_two_plans(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bots: tuple[str, str], lab: str, bar: str
) -> None:
    """Wanted: two plans that name one entry have one stop between them, so neither exit can be read, whatever the
    bot wrote. Until now the stop counted for both, and the night could pass."""
    got = two_plans(tmp_path, monkeypatch, RACE, bots, bar=bar, lab=lab)
    assert got == (3, ["unknown", "unknown"], [shared(ONE_BAR), shared(bar)])


@WHERE
def test_our_own_sale_is_never_the_exit_of_two_plans(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bar: str) -> None:
    orders = [*bought(), ASKED, CANCEL, CANCELLED, *sale()]
    got = two_plans(tmp_path, monkeypatch, orders, ("premium", "premium"), bar=bar)
    assert got == (3, ["unknown", "unknown"], [shared(ONE_BAR), shared(bar)])


@WHERE
def test_two_plans_of_one_entry_that_never_filled_are_not_a_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bar: str
) -> None:
    """The bot sent one order where the paper desk sent two, and neither was filled."""
    orders = [*bought()[:4], T.ev("cancel_confirmed", 7, "e0", "2026-12-23T15:06:00Z", broker_status="canceled")]
    got = two_plans(tmp_path, monkeypatch, orders, ("premium", "premium"), bar=bar, filled=False)
    assert got == (3, ["unknown", "unknown"], [shared(ONE_BAR), shared(bar)])


def test_what_is_known_to_be_wrong_still_fails_beside_a_shared_entry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Passes today and must keep passing: a second closing leg with a fill has no counterpart, whoever's it is."""
    assert two_plans(tmp_path, monkeypatch, [*RACE, *sale()], ("premium", "premium"))[0] == 1


@WHERE
@pytest.mark.parametrize("bots", [("premium", "premium"), ("broker-stop", "premium")])
def test_two_plans_with_an_entry_each_are_read_one_by_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bots: tuple[str, str], bar: str
) -> None:
    """The control: a good night of two trades, each with its own entry and its own stop."""
    got = two_plans(tmp_path, monkeypatch, [*RACE, *of_the_other(RACE)], bots, entry=OTHER, bar=bar)
    assert got == (0, ["explained", "explained"], [])


@pytest.mark.parametrize("day", [None, '"2026-12-28"'], ids=["not accepted", "accepted from a later date"])
@pytest.mark.parametrize(
    ("bots", "want"),
    [
        (("broker-stop", "broker-stop"), (0, ["explained", "explained"])),
        (("premium", "broker-stop"), (3, ["explained", "unknown"])),
    ],
)
def test_before_the_date_two_plans_of_one_entry_are_scored_as_they_were(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    bots: tuple[str, str],
    want: tuple[Any, ...],
    day: str | None,
) -> None:
    """Passes today and must keep passing: nothing already scoreable changes before the record's own date."""
    assert two_plans(tmp_path, monkeypatch, RACE, bots, day=day) == (*want, [])


# ---- before QD-EXP-0005's first session --------------------------------------------------------------------------------------------


@pytest.mark.parametrize("day", [None, '"2026-12-28"'], ids=["not accepted", "accepted from a later date"])
@pytest.mark.parametrize(
    ("lab", "want"),
    [("premium", (3, ["unknown"])), ("breakeven", (1, ["unexplained"])), ("broker-stop", (1, ["unexplained"]))],
)
@RACED
def test_before_the_date_the_race_is_scored_as_it_was(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    orders: list[Any],
    lab: str,
    want: tuple[Any, ...],
    day: str | None,
) -> None:
    """Passes today and must keep passing: nothing already scoreable changes before the record's own date."""
    monkeypatch.setattr(armed_job, "EVIDENCE_BUILDS", frozenset({T.D48}))
    monkeypatch.setattr(armed_job, "LATCH_BUILDS", frozenset({T.D48}))
    T.stage(tmp_path / "in", orders=orders, evidence=A.CLEAN, audit=[OWNER_ARM], **plans("premium", lab))
    code = T.go(tmp_path, dated(T.registry(tmp_path, A.R), day, **DECIDES))
    doc = T.result(tmp_path)
    assert (code, [r["status"] for r in doc["runs"]], from_the_leg(doc)) == (*want, [])
