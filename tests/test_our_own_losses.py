"""QD-DEC-0009 point 7, by the word `lost` the evening command stages on the last closing fill of each trade of ours.

The word may only make an answer harder: an ask the record would call `unknown` goes back to `unexplained` when our own
losses surely called for a pause. It never makes one milder. Every trade here is made up.
"""

from __future__ import annotations

import datetime as dt
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

from quantdesk_research.rehearsal import lab_own_trades
from tests import test_armed_job as T
from tests.test_lab_own_trades import (
    ALL_SEVEN,
    BROKEN,
    FAIL,
    STILL_USED,
    UNKNOWN,
    WIDE,
    Night,
    ask,
    bars_of,
    builds,
    intent_of,
    lab_plan,
    lab_trade,
    ny,
    only_first_trade,
    our_plan,
    score,
    the_night,
    wait_of_one_name,
)
from tests.test_later_capped_night import NIGHT, evidence
from tests.test_rehearsal import lab_entry

__all__ = ["builds"]  # the autouse fixture of the made-up night
ANY = [f for f, _ in (*BROKEN.values(), *WIDE.values(), *STILL_USED.values())]


def say(night: Night, intent: str, word: Any, **kw: Any) -> None:
    """The word on the closing fill of one trade of ours; every other row carries the key with null, as staged."""
    for r in night["orders"]:
        r.setdefault("lost", None)
        if r["intent_id"] == intent and r["event"] == "fill" and str(r["client_order_id"]).endswith("-x1"):
            r.update(lost=word, **kw)


def two_of_ours(first: Any = None, second: Any = None, ours: str = "CCC", block: str = "loss-pause") -> Night:
    """Two trades both desks made (ours sold 10:02:10 and 10:30:10), one the paper desk made alone and sold at 10:34, and
    an ask of ours at 10:40 that the paper desk refused itself."""
    night, other = only_first_trade(), intent_of(20)

    def moved(v: Any) -> Any:
        return str(v).replace("T15:04", "T15:01").replace("T15:30", "T15:02") if v else None

    for row in T.protected_day():
        cid = str(row["client_order_id"]).replace(T.I1, other) if row["client_order_id"] else None
        own = {"intent_id": other, "client_order_id": cid, "seq": row["seq"] - 20}
        night["orders"].append(
            {**row, **own, "ts": moved(row["ts"]), "broker_filled_at": moved(row["broker_filled_at"])}
        )
    night["lab"].append(lab_entry("10:00", root="FFF"))
    night["lplans"].append(lab_plan(20, "FFF", "10:00", "10:01:30", "10:02:20"))
    done = {"state": "closed", "filled": True, "filled_at": ny("10:01:30"), "exit_reason": "time"}
    night["cplans"].append(our_plan(20, "FFF", "10:00", **done, exit_at=ny("10:02:12")))
    lab_trade(night, 21, "BBB" if ours == "CCC" else ours, "10:32", "10:33:00", "10:34:00", "MAX_POSITIONS")
    ask(night, 22, ours, "10:40", block, codes=["MAX_POSITIONS"])
    if first is not None:
        say(night, other, first)
    if second is not None:
        say(night, T.I1, second)
    return night


def judge(tmp: Path, night: Night) -> tuple[tuple[int, str], dict[str, Any]]:
    """Scored as a night without the limit of one entry, so two trades of ours are no fault of their own."""
    return score(tmp, night, evidence=evidence({**NIGHT, "capped": False}))


def used(doc: dict[str, Any]) -> list[str]:
    return [u["bar"] for u in doc["lab_own_trades"]["uses"]]


# ---- the whole scorer ------------------------------------------------------------------------------------------------------


def test_two_losses_of_our_own_and_an_ask_in_the_pause_fail_the_night(tmp_path: Path) -> None:
    """Wanted: this very night is `insufficient` without the word, and only names the pause."""
    got, doc = judge(tmp_path / "without", two_of_ours())
    assert got == UNKNOWN and used(doc) == ["10:40"]
    assert doc["lab_own_trades"]["uses"][0]["our_own_blocks_possible"] == ["loss-pause"]
    got, doc = judge(tmp_path / "with", two_of_ours("yes", "yes"))
    assert got == FAIL and used(doc) == [] and bars_of(doc, "unexplained") == ["10:40"]


@pytest.mark.parametrize(
    ("first", "second", "named"),
    [
        ("unknown", "yes", ["loss-pause"]),
        ("yes", "unknown", ["loss-pause"]),
        ("YES", True, ["loss-pause"]),  # no word of the three is no word
        (["yes"], {"yes": 1}, ["loss-pause"]),
        ("no", "yes", []),
        ("yes", "no", []),
        ("no", "no", []),
    ],
)
def test_a_pause_not_surely_due_leaves_it_unknown(tmp_path: Path, first: Any, second: Any, named: list[str]) -> None:
    got, doc = judge(tmp_path, two_of_ours(first, second))
    assert got == UNKNOWN and used(doc) == ["10:40"]
    (use,) = doc["lab_own_trades"]["uses"]
    assert use["our_own_blocks_possible"] == named
    assert all(t["lost"] in ("yes", "no", "unknown") for t in use["our_trades"])  # nothing else is written on


def test_an_ask_in_the_name_that_just_lost_fails_the_night(tmp_path: Path) -> None:
    got, doc = judge(tmp_path / "yes", two_of_ours("no", "yes", ours="AAA", block="cooldown"))
    assert got == FAIL and "10:40" in bars_of(doc, "unexplained") and used(doc) == []
    got, doc = judge(tmp_path / "no", two_of_ours("yes", "no", ours="AAA", block="cooldown"))
    assert got == UNKNOWN and used(doc) == ["10:40"]


# our own records show no whole sale before the ask: we may still have held the trade
STILL_HELD: dict[str, dict[str, Any]] = {
    "the order service learned of the sale after the ask": {"seq": 500},
    "no number on the row": {"seq": None},
    "on the purchase's own leg": {"client_order_id": f"{T.I1}-e1"},
}


@pytest.mark.parametrize("name", STILL_HELD)
def test_an_ask_before_our_records_show_the_sale_stays_unexplained(tmp_path: Path, name: str) -> None:
    night = two_of_ours("yes", "yes")
    say(night, T.I1, "yes", **STILL_HELD[name])
    got, doc = judge(tmp_path, night)
    assert got == FAIL and "10:40" not in used(doc) and "10:40" in bars_of(doc, "unexplained")


UNREADABLE: dict[str, dict[str, Any]] = {
    "no fill time on the row": {"broker_filled_at": None},
    "a fill time that is none": {"broker_filled_at": "soon"},
}


@pytest.mark.parametrize("name", UNREADABLE)
def test_a_word_the_bot_could_not_know_or_nobody_can_place_is_no_word(tmp_path: Path, name: str) -> None:
    night = two_of_ours("yes", "yes")
    say(night, T.I1, "yes", **UNREADABLE[name])
    doc = judge(tmp_path, night)[1]
    assert "10:40" in used(doc) and doc["lab_own_trades"]["uses"][0]["our_own_blocks_possible"] == ["loss-pause"]


def test_two_words_on_one_trade_are_no_word(tmp_path: Path) -> None:
    night = two_of_ours("yes", "yes")
    (closing,) = [r for r in night["orders"] if r["intent_id"] == T.I1 and r["lost"] == "yes"]
    night["orders"].append({**closing, "seq": 12})
    assert used(judge(tmp_path, night)[1]) == ["10:40"]


def test_an_ask_the_order_service_shows_no_arrival_of_stays_unexplained(tmp_path: Path) -> None:
    """Nobody can say what came before it."""
    night = two_of_ours("no", "no")
    night["orders"] = [r for r in night["orders"] if (r["intent_id"], r["event"]) != (intent_of(22), "intent_received")]
    assert used(judge(tmp_path, night)[1]) == []


def test_each_use_lists_our_own_trades_with_their_word(tmp_path: Path) -> None:
    (use,) = judge(tmp_path, two_of_ours("yes", "unknown"))[1]["lab_own_trades"]["uses"]
    assert [(t["bar"], t["lost"]) for t in use["our_trades"]] == [("10:00", "yes"), ("10:04", "unknown")]
    assert all(set(t) == {"chain", "bar", "lost"} for t in use["our_trades"])


@pytest.mark.parametrize("word", ["yes", "no", "unknown"])
@pytest.mark.parametrize("change", ANY, ids=lambda f: f.__name__)
def test_the_word_never_makes_an_answer_milder(tmp_path: Path, change: Any, word: str) -> None:
    """Every changed night of the record's tests, scored without a word and with each of the three."""
    before, after = the_night(), the_night()
    change(before)
    change(after)
    say(after, T.I1, word)
    old, new = score(tmp_path / "without", before), score(tmp_path / "with", after)
    assert set(used(new[1])) <= set(used(old[1]))
    assert set(bars_of(old[1], "unexplained")) <= set(bars_of(new[1], "unexplained"))
    assert not (old[0] == FAIL and new[0] != FAIL)


def an_ask_early(n: Night) -> None:
    """Wanted: the order service got it before the bar had ended."""
    for r in n["orders"]:
        if r["intent_id"] == intent_of(22):
            r["ts"] = "2026-12-23T15:39:50Z"


def test_an_ask_stamped_before_its_bar_ended_stays_unexplained(tmp_path: Path) -> None:
    night = two_of_ours()
    an_ask_early(night)
    assert used(judge(tmp_path, night)[1]) == []


def nothing(n: Night) -> None:
    pass


def an_ask_after_the_pause(n: Night) -> None:
    ask(n, 23, "DDD", "11:04", "off", codes=["MAX_POSITIONS"])


def our_later_sale_unreadable(n: Night) -> None:
    for r in n["orders"]:
        if r["intent_id"] == T.I1 and str(r["client_order_id"]).endswith("-x1"):
            r["broker_filled_at"] = None


def our_sales_the_other_way_round(n: Night) -> None:
    for r in n["orders"]:
        if r["intent_id"] == intent_of(20) and str(r["client_order_id"]).endswith("-x1") and r["broker_filled_at"]:
            r["broker_filled_at"] = "2026-12-23T15:31:10Z"


def the_later_plan_still_open(n: Night) -> None:
    next(p for p in n["cplans"] if p["entry_id"] == T.I1)["exit_at"] = None


TWO = (nothing, an_ask_early, an_ask_after_the_pause, our_later_sale_unreadable, our_sales_the_other_way_round)
SHAPES = [("CCC", "loss-pause"), ("AAA", "cooldown"), ("CCC", "off"), ("CCC", "open-position")]


@pytest.mark.parametrize(("ours", "block"), SHAPES)
@pytest.mark.parametrize("change", [*TWO, the_later_plan_still_open], ids=lambda f: f.__name__)
def test_with_two_trades_of_ours_no_pair_of_words_makes_an_answer_milder(
    tmp_path: Path, change: Any, ours: str, block: str
) -> None:
    """24 nights, each scored without a word and with all nine pairs."""
    plain = two_of_ours(ours=ours, block=block)
    change(plain)
    got, old = judge(tmp_path / "without", plain)
    for first in ("yes", "no", "unknown"):
        for second in ("yes", "no", "unknown"):
            night = two_of_ours(first, second, ours=ours, block=block)
            change(night)
            now, doc = judge(tmp_path / f"{first}-{second}", night)
            assert set(used(doc)) <= set(used(old))
            assert set(bars_of(old, "unexplained")) <= set(bars_of(doc, "unexplained"))
            assert now in (got, FAIL)
            if "yes" not in (first, second):
                assert now == got  # only a loss that is known changes anything


# ---- an earlier order of ours, still working -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("ended", "seq", "want"),
    [
        (None, 0, False),
        ("cancel_confirmed", 300, False),  # after the ask
        ("cancel_requested", 95, False),  # asked for, not done
        ("partial_fill", 95, False),
        ("cancel_confirmed", 95, True),
        ("rejected", 95, True),
        ("resolved", 95, False),  # found at the broker
        ("ABSENT_AFTER_WINDOW", 95, False),  # our bot reads that as unknown, and asks for nothing more
        ("cancel_confirmed", None, False),
    ],
)
def test_an_ask_while_an_order_of_ours_works_stays_unexplained(
    tmp_path: Path, ended: str | None, seq: int | None, want: bool
) -> None:
    night, who = the_night(), intent_of(30)
    leg: dict[str, Any] = {"intent_id": who, "client_order_id": f"{who}-e1"}
    night["cplans"].append(our_plan(30, "EEE", "11:14", state="cancelled"))
    night["orders"].append({**T.ev("sent", 94, None, "2026-12-23T16:14:21Z", order_type="limit"), **leg, "qty": 1})
    if ended:
        code = ended if ended.isupper() else None
        ended = "resolved" if code else ended
        leg["reason_code"] = code
        night["orders"].append({**T.ev(ended, 0, None, "2026-12-23T16:15:00Z"), **leg, "seq": seq, "qty_filled": 0})
    assert ("11:16" in used(score(tmp_path, night)[1])) is want


@pytest.mark.parametrize(("engine", "want"), [("options_clone", False), (None, False), ("gap_hunter", True)])
def test_only_an_order_of_our_own_bot_counts_as_working(tmp_path: Path, engine: str | None, want: bool) -> None:
    night, who = the_night(), intent_of(30)
    row = T.ev("sent", 94, None, "2026-12-23T16:14:21Z", order_type="limit", engine=engine)
    night["orders"].append({**row, "intent_id": who, "client_order_id": f"{who}-e1", "qty": 1})
    assert ("11:16" in used(score(tmp_path, night)[1])) is want


def test_an_order_sent_again_after_its_refusal_works_again(tmp_path: Path) -> None:
    night, who = the_night(), intent_of(30)
    leg = {"intent_id": who, "client_order_id": f"{who}-e1"}
    night["cplans"].append(our_plan(30, "EEE", "11:14", state="cancelled"))
    for n, event in ((93, "sent"), (94, "rejected"), (95, "sent")):
        night["orders"].append({**T.ev(event, n, None, "2026-12-23T16:14:21Z"), **leg, "qty": 1})
    assert "11:16" not in used(score(tmp_path, night)[1])


def test_an_ask_just_after_another_entry_of_ours_was_bought_stays_unexplained(tmp_path: Path) -> None:
    """Wanted: bought after the bar's end, so the bot's plan says nothing of it at that time, and not sold when we asked."""
    for sold, want in ((300, False), (96, True)):
        night, who = the_night(), intent_of(30)
        done = {"state": "closed", "filled": True, "filled_at": ny("11:16:05"), "exit_at": ny("11:16:15")}
        night["cplans"].append(our_plan(30, "EEE", "11:14", **done))
        for n, event, leg in ((93, "sent", "e1"), (94, "fill", "e1"), (sold, "fill", "x1")):
            row = T.ev(event, n, None, "2026-12-23T16:16:05Z", "2026-12-23T16:16:05Z")
            night["orders"].append({**row, "intent_id": who, "client_order_id": f"{who}-{leg}", "qty": 1})
        assert ("11:16" in used(score(tmp_path / str(sold), night)[1])) is want


def test_the_ask_is_timed_by_its_arrival_not_by_its_refusal(tmp_path: Path) -> None:
    """Our later loss was sold at 10:30:10: the ask came in 29:55 after it, and was refused 6 seconds later."""
    night = two_of_ours("yes", "yes")
    night["lab"] = [r for r in night["lab"] if r["bar"] != "10:40"]
    night["cplans"] = [p for p in night["cplans"] if p["entry_id"] != intent_of(22)]
    night["orders"] = [r for r in night["orders"] if r["intent_id"] != intent_of(22)]
    ask(night, 22, "CCC", "11:00", "loss-pause", codes=["MAX_POSITIONS"])
    for r in night["orders"]:
        if r["intent_id"] == intent_of(22):
            r["ts"] = "2026-12-23T16:00:05Z" if r["event"] == "intent_received" else "2026-12-23T16:00:11Z"
    assert used(judge(tmp_path, night)[1]) == []


@pytest.mark.parametrize("words", [(), ("yes", "yes"), ("no", "no")])
@pytest.mark.parametrize("chain", [False, None, "true", "no key"])
def test_a_journal_whose_chain_is_not_verified_excuses_nothing(tmp_path: Path, chain: Any, words: Any) -> None:
    """The refusal, the end of an order and a sale are all read from that journal: such a night fails, as before."""
    ev = {**evidence({**NIGHT, "capped": False}), "journal_chain_ok": chain}
    if chain == "no key":
        del ev["journal_chain_ok"]
    got, doc = score(tmp_path, two_of_ours(*words), evidence=ev)
    assert got == FAIL and used(doc) == [] and "10:40" in bars_of(doc, "unexplained")


def test_a_trade_of_ours_nobody_can_place_is_a_no_and_no_crash(tmp_path: Path) -> None:
    """A plan with no entry id, bought and sold, in a name found nowhere else that night."""
    night = the_night()
    done = {"state": "closed", "filled": True, "filled_at": ny("10:10:00"), "exit_at": ny("10:20:00")}
    night["cplans"].append({**our_plan(40, "ZZZ", "10:08", **done), "entry_id": ""})
    got, doc = score(tmp_path, night)
    assert got == FAIL and used(doc) == []


def test_a_trade_we_made_after_the_ask_is_not_listed_with_it(tmp_path: Path) -> None:
    (use,) = score(tmp_path, wait_of_one_name("10:31:00", "10:02"))[1]["lab_own_trades"]["uses"]
    assert use["our_trades"] == []


# ---- when our own pause was surely due, at the scorer's own function ----------------------------------------------------------------


def at(hhmmss: str) -> dt.datetime:
    return dt.datetime.fromisoformat(ny(hhmmss))


def own(sold: str | None, lost: str = "yes", root: str = "BBB", n: int = 0) -> Any:
    when = at(sold) if sold else None
    return lab_own_trades.Own((root, f"b{n}", "s1", "call"), at("10:00:00"), when or at("10:30:00"), lost, when)


DUE: dict[str, tuple[list[Any], bool]] = {
    "nothing": ([], False),
    "one loss in another name": ([own("12:59:00")], False),
    "two, the later 29:57 before": ([own("12:00:00"), own("12:30:03")], True),
    "two, the later 29:58 before: too near to say": ([own("12:00:00"), own("12:30:02")], False),
    "two, over": ([own("12:00:00"), own("12:29:00")], False),
    "a win between": ([own("12:00:00"), own("12:20:00", "no"), own("12:50:00")], False),
    "a win before": ([own("12:00:00", "no"), own("12:20:00"), own("12:50:00")], True),
    "a win after": ([own("12:00:00"), own("12:20:00"), own("12:50:00", "no")], False),
    "one not known among the two": ([own("12:20:00", "unknown"), own("12:50:00")], False),
    "one not known before the two": ([own("12:00:00", "unknown"), own("12:20:00"), own("12:50:00")], True),
    "three, hours before": ([own("10:10:00"), own("10:20:00"), own("10:30:00")], True),
    "three, and one with no time": ([own("10:10:00"), own(None), own("10:30:00")], True),
    "two, one with no time: the later was not before 12:50": ([own("12:50:00"), own(None)], True),
    "two, neither with a time": ([own(None), own(None)], False),
    "two, over, one with no time": ([own("12:20:00"), own(None)], False),
    "three, and a win since": ([own("10:10:00"), own("10:20:00"), own("10:30:00"), own("10:40:00", "no")], True),
    "two, a win, and one": (
        [own("10:10:00"), own("10:20:00"), own("10:30:00", "no"), own("10:40:00")],
        False,
    ),
    "a win first, then two at one time": ([own("10:00:00", "no"), own("12:50:00"), own("12:50:00")], True),
    "two at one time": ([own("12:50:00"), own("12:50:00")], True),
    "a win and a loss at one time": ([own("12:20:00"), own("12:50:00", "no"), own("12:50:00")], False),
    "two losses and a win at one time": ([own("12:50:00"), own("12:50:00", "no"), own("12:50:00")], False),
    "a win at no known time": ([own("12:20:00"), own("12:50:00"), own(None, "no")], False),
    "this name, 19:57 before": ([own("12:40:03", root="CCC")], True),
    "this name, 19:58 before": ([own("12:40:02", root="CCC")], False),
    "this name, a win": ([own("12:50:00", "no", root="CCC")], False),
    "this name, not known": ([own("12:50:00", "unknown", root="CCC")], False),
    "this name, no time": ([own(None, root="CCC")], False),
    "this name lost, another won since": ([own("12:45:00", root="CCC"), own("12:50:00", "no")], True),
}


@pytest.mark.parametrize("name", DUE)
def test_when_our_own_pause_was_surely_due(name: str) -> None:
    trades, want = DUE[name]
    for order in (trades, trades[::-1]):
        assert lab_own_trades.our_pause_was_due(order, "CCC", at("13:00:00")) is want
        assert lab_own_trades.our_pause_was_due(order, "CCC", None) is False


def test_the_list_of_possible_pauses_leaves_out_what_a_win_rules_out() -> None:
    def possible(*trades: Any) -> list[str]:
        return lab_own_trades.our_blocks_possible(trades, "CCC", at("13:00:00"))

    lost = [own("12:35:00"), own("12:40:00"), own("12:45:00", root="CCC")]
    assert possible(*lost) == ["off", "loss-pause", "cooldown"]
    assert possible(*lost, own("12:50:00", "no")) == ["off", "cooldown"]  # three in a row had ended the day
    assert possible(*lost[1:], own("12:50:00", "no")) == ["cooldown"]
    assert possible(own("12:30:00", "no"), *lost[1:]) == ["loss-pause", "cooldown"]
    assert possible(own("12:45:00"), own("12:45:00", "no"), own("12:45:00")) == ["loss-pause"]  # nobody can tell which
    assert possible(own("12:45:00", "no", root="CCC")) == []


# ---- the numbers are the bot's own ---------------------------------------------------------------------------------------------------


def released(repo_root: Path, name: str) -> Any:
    """A config file of the bot as released (its repository's main): from the folder CI downloads it to, else from the
    clone beside this one. On a machine with neither the test is skipped; in CI that is a failure."""
    folder = os.environ.get("QD_OPTIONS_CLONE_CONFIG")
    if folder:
        return yaml.safe_load((Path(folder) / name).read_text(encoding="utf-8"))
    for beside in (repo_root.parent, repo_root.parent.parent):
        clone = beside / "quantdesk-options-clone"
        if (clone / ".git").exists():
            got = subprocess.run(
                ["git", "-C", str(clone), "show", f"origin/main:config/{name}"],
                capture_output=True,
                text=True,
                check=True,
            )
            return yaml.safe_load(got.stdout)
    if os.environ.get("CI"):
        pytest.fail("QD_OPTIONS_CLONE_CONFIG is not set: the bot's numbers were not compared")
    pytest.skip("no clone of quantdesk-options-clone beside this one")


def test_the_numbers_are_those_of_the_released_bot(repo_root: Path) -> None:
    cfg, risk = released(repo_root, "options_clone.yaml"), released(repo_root, "risk.yaml")
    day, limits, L = cfg["day"], risk["O"], lab_own_trades
    assert (day["loss_pause_after"], day["done_after_losses"]) == (L.PAUSE_AFTER, L.DONE_AFTER)
    assert dt.timedelta(minutes=day["loss_pause_min"]) == L.PAUSE
    assert dt.timedelta(minutes=day["name_cooldown_after_loss_min"]) == L.NAME_WAIT
    assert (limits["max_attempts_per_name"], limits["max_entries_per_day"]) == (L.PER_NAME, L.PER_DAY)
    assert limits["max_open_positions"] == 1
    # the evening command says "yes" at the same price and "no" from one cent a share: true while the fee, both ways on
    # one share, is above nothing and under that cent
    assert cfg["costs"]["fee_per_contract_each_way"] == L.FEE and 0 < 2 * L.FEE / 100 < L.LEAST_GAIN == 0.01


def test_the_night_is_unknown_for_all_seven_with_every_word(tmp_path: Path) -> None:
    for word in ("yes", "no", "unknown"):
        night = the_night()
        say(night, T.I1, word)
        got, doc = score(tmp_path / word, night)
        assert got == UNKNOWN and used(doc) == ALL_SEVEN
