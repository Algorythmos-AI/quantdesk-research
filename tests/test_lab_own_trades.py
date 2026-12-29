"""QD-DEC-0009: the paper desk is silent through its own trades, and we were refused them. Such an ask is `unknown`.

The night here is made up (placeholders on 23 December 2026). Its shape: one trade both desks made, two the paper desk made
alone because we were refused, and seven asks of ours after them that the paper desk refused itself. Every other test
changes one thing of it, and each of those must give what the scorer gave before the record: `fail`.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from quantdesk_research.registry import load_records
from quantdesk_research.rehearsal import armed_job, lab_own_trades
from tests import test_armed_job as T
from tests import test_auto_arm_scoring as A
from tests.test_later_capped_night import IN_TIME, NIGHT, evidence
from tests.test_later_capped_night import registry as with_0008
from tests.test_rehearsal import lab_entry, lab_signal, line, qd_signal
from tests.test_scoring_record import AUTOMATIC, one_contract, write

RECORD = "QD-DEC-0009"
FAIL, UNKNOWN, PASS = (1, "fail"), (3, "insufficient"), (0, "pass")
Night = dict[str, list[Any]]
Change = Callable[[Night], None]


@pytest.fixture(autouse=True)
def builds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(armed_job, "EVIDENCE_BUILDS", frozenset({T.D48}))
    monkeypatch.setattr(armed_job, "LATCH_BUILDS", frozenset({T.D48}))


def registry(tmp: Path, at: str = IN_TIME, status: str = "ACCEPTED") -> Path:
    return write(with_0008(tmp), RECORD, status=status, accepted_at=at)


# ---- the made-up night -------------------------------------------------------------------------------------------------------


def ny(hhmmss: str) -> str:
    return f"2026-12-23T{hhmmss}-05:00"


def intent_of(n: int) -> str:
    return f"qd-options_clone-20261223-{n:016x}"


def silent(bar: str, root: str, *failed: str, codes: list[str] | None = None, setup: str = "s1") -> dict[str, Any]:
    """The paper desk's line of a signal it refused itself."""
    why = {"codes": ["losses"] if codes is None else codes} if "off" in failed else {}
    return line(bar, [lab_signal(setup, reason=failed[0] if failed else None, failed=list(failed), why=why)], root)


def lab_plan(n: int, root: str, bar: str, filled: str, closed: str) -> dict[str, Any]:
    return {
        "trade_id": f"2026-12-23-O-{n}",
        "root": root,
        "signal_bar": bar,
        "setup": "s1",
        "side": "call",
        "state": "closed",
        "filled": True,
        "filled_at": ny(filled),
        "exit_reason": "time",
        "exit_at": ny(closed),
        "broker_stop": "",
    }


def our_plan(n: int, root: str, bar: str, **kw: Any) -> dict[str, Any]:
    key = {"root": root, "signal_bar": bar, "setup": "s1", "side": "call"}
    return {**T.REFUSED_PLAN, **key, "trade_id": f"2026-12-23-O-{n}", "entry_id": intent_of(n), "filled_at": None, **kw}


def refusal(n: int, bar: str, codes: list[str] | None = None) -> list[Any]:
    """The order service's two rows of an ask it refused, 20 seconds after the bar's end."""
    at = (dt.datetime.fromisoformat(ny(f"{bar}:20"))).astimezone(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    many = codes or [A.CAP]
    rows = [
        T.ev("intent_received", 100 + 2 * n, None, at),
        T.ev("rejected", 101 + 2 * n, None, at, reason_code=many[0], reason_codes=many),
    ]
    return [{**r, "intent_id": intent_of(n)} for r in rows]


ASKS = [  # number, name, bar, the paper desk's blocks
    (4, "CCC", "11:16", ("loss-pause",)),
    (5, "CCC", "11:18", ("loss-pause",)),
    (6, "CCC", "11:26", ("loss-pause",)),
    (7, "CCC", "11:28", ("loss-pause",)),
    (8, "CCC", "13:12", ("off", "loss-pause", "cooldown")),
    (9, "DDD", "13:56", ("off",)),
    (10, "CCC", "14:26", ("off",)),
]


def ask(night: Night, n: int, root: str, bar: str, *failed: str, codes: list[str] | None = None) -> None:
    """One more ask of ours that we were refused, beside the paper desk's own refusal."""
    night["lab"].append(silent(bar, root, *failed))
    night["cplans"].append(our_plan(n, root, bar))
    night["orders"] += refusal(n, bar, codes)


def lab_trade(night: Night, n: int, root: str, bar: str, filled: str, closed: str, code: str = A.CAP) -> dict[str, Any]:
    """One trade the paper desk made, and we were refused."""
    night["lab"].append(lab_entry(bar, root=root))
    plan = lab_plan(n, root, bar, filled, closed)
    night["lplans"].append(plan)
    night["cplans"].append(our_plan(n, root, bar))
    night["orders"] += refusal(n, bar, [code])
    return plan


def the_night() -> Night:
    """Trade 1 both desks (closed 10:30), trades 2 and 3 the paper desk alone, then the seven asks."""
    first = lab_plan(1, "AAA", "10:04", "10:04:40", "10:31:00")
    ours = our_plan(1, "AAA", "10:04", state="closed", filled=True, filled_at=ny("10:04:30"), exit_reason="time")
    ours |= {"exit_at": ny("10:30:12"), "entry_id": T.I1}
    night: Night = {"lab": [lab_entry("10:04")], "lplans": [first], "cplans": [ours], "orders": T.protected_day()}
    lab_trade(night, 2, "BBB", "11:10", "11:12:15", "11:12:55")
    lab_trade(night, 3, "CCC", "12:52", "12:54:15", "12:59:25")
    for n, root, bar, failed in ASKS:
        ask(night, n, root, bar, *failed)
    return night


def only_first_trade() -> Night:
    night = the_night()
    keep = {"2026-12-23-O-1"}
    night["lplans"] = [p for p in night["lplans"] if p["trade_id"] in keep]
    night["cplans"] = [p for p in night["cplans"] if p["trade_id"] in keep]
    night["lab"], night["orders"] = night["lab"][:1], T.protected_day()
    return night


def score(tmp: Path, night: Night, root: Path | None = None, **staging: Any) -> tuple[tuple[int, str], dict[str, Any]]:
    root = root or registry(tmp)
    kw = {"audit": AUTOMATIC, "evidence": evidence(NIGHT), **staging}
    base = T.stage(tmp / "in", orders=one_contract(night["orders"]), **kw)
    late = line("14:30", [], "AAA")
    A.restage(base, "lab.jsonl", [*sorted(night["lab"], key=lambda r: str(r["bar"])), late])
    A.restage(base, "clone-plans.jsonl", night["cplans"])
    if "lab_plans" not in staging:
        A.restage(base, "lab-plans.jsonl", night["lplans"])
    entered = line("10:04", [qd_signal(gates={}, reason=None, failed=[], why=None)], action="entered")
    refused = [
        {**entered, "bar": p["signal_bar"], "root": p["root"], "action": "entry-refused"} for p in night["cplans"][1:]
    ]
    A.restage(base, "clone-decisions.jsonl", [entered, *night.get("clone", []), *refused])
    code = T.go(tmp, root)
    doc = T.result(tmp)
    return (code, doc["verdict"]), doc


def bars_of(doc: dict[str, Any], status: str) -> list[str]:
    return sorted(r["bar"] for r in doc["runs"] if r["status"] == status)


def lab_line(night: Night, bar: str) -> dict[str, Any]:
    (one,) = [r for r in night["lab"] if r["bar"] == bar]
    assert isinstance(one, dict)
    return one


def plan(night: Night, side: str, n: int) -> dict[str, Any]:
    (one,) = [p for p in night[side] if p["trade_id"] == f"2026-12-23-O-{n}"]
    assert isinstance(one, dict)
    return one


ALL_SEVEN = sorted(bar for _, _, bar, _ in ASKS)


# ---- 1, 12: the night itself, and one with nothing of the kind -----------------------------------------------------------------


def test_the_seven_asks_are_unknown_and_each_is_listed(tmp_path: Path) -> None:
    night = (
        the_night()
    )  # at 11:26 the paper desk's line holds another signal too, at a key of its own, stopped by `room` as well
    lab_line(night, "11:26")["signals"].append(
        lab_signal("s2", reason="loss-pause", failed=["loss-pause", "room"], why={})
    )
    got, doc = score(tmp_path, night)
    assert got == UNKNOWN
    assert bars_of(doc, "unknown") == ALL_SEVEN and bars_of(doc, "unexplained") == []
    told = doc["lab_own_trades"]
    assert told["record"] == RECORD and told["accepted_at"] == IN_TIME.strip('"')
    assert [u["bar"] for u in told["uses"]] == ALL_SEVEN
    fifth = told["uses"][4]
    assert fifth["blocks"] == ["off", "loss-pause", "cooldown"] and fifth["codes"] == [A.CAP]
    assert [(t["bar"], t["ours"], t.get("contract")) for t in fifth["trades"]] == [
        ("10:04", "filled", None),
        ("11:10", "refused", "not compared"),
        ("12:52", "refused", "not compared"),
    ]
    assert fifth["our_own_blocks_possible"] == []  # one trade of our own: no pause of ours was possible
    third = told["uses"][0]
    assert [t["bar"] for t in third["trades"]] == ["10:04", "11:10"]
    text = json.dumps(doc)
    assert not any(name in text for name in ("AAA", "BBB", "CCC", "DDD"))  # no symbol in a result (rule 9)


def test_the_owners_line_gives_the_number_of_uses(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    score(tmp_path, the_night())
    assert "QD-DEC-0009 used 7 times: read the session by hand" in capsys.readouterr().err


def test_a_night_with_no_such_ask_is_scored_the_same(tmp_path: Path) -> None:
    got, doc = score(tmp_path / "with", only_first_trade())
    before, old = score(tmp_path / "without", only_first_trade(), root=with_0008(tmp_path / "without"))
    assert got == before == PASS and doc.pop("lab_own_trades")["uses"] == []
    assert doc == old


# ---- without the owner's acceptance in time nothing changes ---------------------------------------------------------------------


NOT_IN_FORCE: dict[str, tuple[str, str]] = {
    "proposed": ("null", "PROPOSED"),
    "proposed, with a time": (IN_TIME, "PROPOSED"),
    "accepted at the open": ('"2026-12-23T09:30:00-05:00"', "ACCEPTED"),
    "accepted a minute after the open": ('"2026-12-23T09:31:00-05:00"', "ACCEPTED"),
    "accepted, no time": ("null", "ACCEPTED"),
    "accepted, a time of no zone": ('"2026-12-22T18:00:00"', "ACCEPTED"),
}


@pytest.mark.parametrize("name", NOT_IN_FORCE)
def test_without_an_acceptance_in_time_no_byte_changes(tmp_path: Path, name: str) -> None:
    got, doc = score(tmp_path / "a", the_night(), root=registry(tmp_path / "a", *NOT_IN_FORCE[name]))
    old = score(tmp_path / "b", the_night(), root=with_0008(tmp_path / "b"))[1]
    assert got == FAIL and "lab_own_trades" not in doc and json.dumps(doc) == json.dumps(old)
    assert bars_of(doc, "unexplained") == ALL_SEVEN


def test_a_session_of_the_older_record_is_not_read_by_it(tmp_path: Path) -> None:
    """Wanted: scored under QD-EXP-0004 (QD-EXP-0005's first session comes later), it changes nothing."""
    root = write(registry(tmp_path), "QD-EXP-0005", first_session='"2026-12-28"')
    got, doc = score(tmp_path, the_night(), root=root, audit="owner-arm")
    assert got == FAIL and doc["experiment"] == "QD-EXP-0004" and "lab_own_trades" not in doc


# ---- one thing changed: the ask stays unexplained, and the session fails ----------------------------------------------------------


def signal(night: Night, bar: str) -> dict[str, Any]:
    sig = lab_line(night, bar)["signals"][0]
    assert isinstance(sig, dict)
    return sig


def another_block(n: Night) -> None:
    signal(n, "11:16")["failed"].append("room")


def empty_list(n: Night) -> None:
    signal(n, "11:16")["failed"] = []


def no_list(n: Night) -> None:
    del signal(n, "11:16")["failed"]


def a_text_for_the_list(n: Night) -> None:
    signal(n, "11:16")["failed"] = "loss-pause"


def off_for_another_code_too(n: Night) -> None:
    signal(n, "13:56")["why"] = {"codes": ["losses", "kill"]}


def off_with_no_code(n: Night) -> None:
    signal(n, "13:56")["why"] = {}


def off_not_first(n: Night) -> None:
    signal(n, "13:12")["failed"] = ["loss-pause", "off", "cooldown"]


def sent_beside_its_refusal(n: Night) -> None:
    """The ask was refused once, sent all the same, and cancelled with nothing bought."""
    who = intent_of(4)
    leg = {"intent_id": who, "client_order_id": f"{who}-e1"}
    n["orders"] += [
        {**T.ev("sent", 300, None, "2026-12-23T16:16:21Z", order_type="limit"), **leg, "qty": 1},
        {**T.ev("cancel_confirmed", 301, None, "2026-12-23T16:16:40Z", broker_status="canceled"), **leg},
    ]


def ask_refused_with_codes_not_known(n: Night) -> None:
    for r in n["orders"]:
        if r["intent_id"] == intent_of(4) and r["event"] == "rejected":
            r["reason_codes"] = None


def trade_refused_with_codes_not_known(n: Night) -> None:
    for r in n["orders"]:
        if r["intent_id"] == intent_of(3) and r["event"] == "rejected":
            r["reason_codes"] = None


def a_second_plan_at_the_key(n: Night) -> None:
    n["cplans"].append(our_plan(40, "CCC", "11:16"))
    n["orders"] += refusal(40, "11:16")


def a_second_plan_the_guard_refused(n: Night) -> None:
    n["cplans"].append(our_plan(40, "CCC", "11:16", entry_id=""))


def an_earlier_signal_only_its_losses_stopped(n: Night) -> None:
    lab_line(n, "11:16")["signals"].insert(0, lab_signal("s0", reason="loss-pause", failed=["loss-pause"], why={}))


def the_signal_was_marked_already(n: Night) -> None:
    signal(n, "11:16")["already"] = True


def no_such_signal_at_the_paper_desk(n: Night) -> None:
    lab_line(n, "11:16")["signals"][0]["setup"] = "s2"


def no_line_at_the_paper_desk(n: Night) -> None:
    n["lab"].remove(lab_line(n, "11:16"))


def another_action(n: Night) -> None:
    lab_line(n, "11:16")["action"] = "no-setup"


def a_second_line_that_does_not_fit(n: Night) -> None:
    n["lab"].append(silent("11:16", "CCC", "loss-pause", "room"))


def a_lab_trade_we_never_asked_for(n: Night) -> None:
    """Our bot passed on it for a stale quote, which the scorer explains."""
    n["lab"].append(lab_entry("10:40", root="EEE"))
    n["lplans"].append(lab_plan(20, "EEE", "10:40", "10:40:30", "10:50:00"))
    miss = {"reason": "stale-quote", "age_s": 20.0}
    sig = qd_signal(gates={}, reason="contract", failed=["contract"], why=None, contract_miss=miss)
    n["clone"] = [line("10:40", [sig], "EEE")]


def a_lab_entry_with_no_plan(n: Night) -> None:
    """We were refused it too, so only the missing plan is wrong."""
    lab_trade(n, 20, "EEE", "10:40", "10:40:30", "10:50:00")
    n["lplans"].remove(plan(n, "lplans", 20))


def a_lab_trade_with_no_fill_time(n: Night) -> None:
    lab_trade(n, 20, "EEE", "10:40", "10:40:30", "10:50:00")["filled_at"] = None


def a_lab_trade_that_never_closed(n: Night) -> None:
    lab_trade(n, 20, "EEE", "10:40", "10:40:30", "10:50:00")
    plan(n, "lplans", 20).update(state="unresolved", exit_at=None)


def the_lab_held_a_trade_and_does_not_say_so(n: Night) -> None:
    lab_trade(n, 20, "EEE", "10:40", "10:40:30", "15:10:00")


def our_own_trade_was_still_open(n: Night) -> None:
    """Our exit in the bot's file: none. The order rows close it, so nothing else of the night changes."""
    plan(n, "cplans", 1)["exit_at"] = None


BROKEN: dict[str, tuple[Change, str]] = {
    f.__name__: (f, bar)
    for f, bar in (
        (another_block, "11:16"),
        (empty_list, "11:16"),
        (no_list, "11:16"),
        (a_text_for_the_list, "11:16"),
        (off_for_another_code_too, "13:56"),
        (off_with_no_code, "13:56"),
        (off_not_first, "13:12"),
        (a_second_plan_at_the_key, "11:16"),
        (a_second_plan_the_guard_refused, "11:16"),
        (an_earlier_signal_only_its_losses_stopped, "11:16"),
        (the_signal_was_marked_already, "11:16"),
        (no_such_signal_at_the_paper_desk, "11:16"),
        (no_line_at_the_paper_desk, "11:16"),
        (another_action, "11:16"),
        (a_second_line_that_does_not_fit, "11:16"),
        (sent_beside_its_refusal, "11:16"),
        (ask_refused_with_codes_not_known, "11:16"),
    )
}


@pytest.mark.parametrize("name", BROKEN)
def test_one_thing_wrong_at_one_ask_leaves_that_ask_unexplained(tmp_path: Path, name: str) -> None:
    change, bar = BROKEN[name]
    night = the_night()
    change(night)
    got, doc = score(tmp_path, night)
    assert got == FAIL and bar in bars_of(doc, "unexplained")
    assert [u["bar"] for u in doc["lab_own_trades"]["uses"]] == [b for b in ALL_SEVEN if b != bar]


AFTER_THE_FIRST = ["13:12", "13:56", "14:26"]
WIDE: dict[str, tuple[Change, list[str]]] = {
    f.__name__: (f, bars)
    for f, bars in (
        (a_lab_trade_we_never_asked_for, ALL_SEVEN),
        (a_lab_entry_with_no_plan, ALL_SEVEN),
        (a_lab_trade_with_no_fill_time, ALL_SEVEN),
        (a_lab_trade_that_never_closed, ALL_SEVEN),
        (the_lab_held_a_trade_and_does_not_say_so, ALL_SEVEN),
        (our_own_trade_was_still_open, ALL_SEVEN),
        (trade_refused_with_codes_not_known, AFTER_THE_FIRST),
    )
}


@pytest.mark.parametrize("name", WIDE)
def test_a_trade_that_cannot_be_traced_leaves_every_later_ask_unexplained(tmp_path: Path, name: str) -> None:
    change, bars = WIDE[name]
    night = the_night()
    change(night)
    got, doc = score(tmp_path, night)
    assert got == FAIL and set(bars) <= set(bars_of(doc, "unexplained"))
    assert [u["bar"] for u in doc["lab_own_trades"]["uses"]] == [b for b in ALL_SEVEN if b not in bars]


def test_with_the_paper_desks_plans_not_staged_every_ask_stays_unexplained(tmp_path: Path) -> None:
    got, doc = score(tmp_path, the_night(), lab_plans=False)
    assert got == FAIL and bars_of(doc, "unexplained") == ALL_SEVEN and doc["lab_own_trades"]["uses"] == []


# ---- the same, one doubt each: which asks are still used -------------------------------------------------------------------------


def lab_alone_in_the_next_bar(n: Night) -> None:
    """A trade we never asked for, filled after the 11:16 bar ended and before the next one did."""
    n["lab"].append(lab_entry("11:16", root="EEE"))
    n["lplans"].append(lab_plan(20, "EEE", "11:16", "11:17:30", "11:17:50"))


def lab_sold_before_it_bought(n: Night) -> None:
    lab_trade(n, 20, "EEE", "10:40", "10:40:30", "10:40:10")


def lab_state_not_closed(n: Night) -> None:
    lab_trade(n, 20, "EEE", "10:40", "10:40:30", "10:50:00")["state"] = "unresolved"


def lab_two_plans_at_one_key(n: Night) -> None:
    n["lplans"].append(lab_plan(20, "BBB", "11:10", "11:13:15", "11:13:55"))


def our_trade_with_no_times(n: Night) -> None:
    plan(n, "cplans", 1).update(filled_at=None, exit_at=None)


def our_plan_does_not_know_it_filled(n: Night) -> None:
    plan(n, "cplans", 1).update(filled=False, exit_at=None)


def our_plan_says_filled_and_no_order_does(n: Night) -> None:
    plan(n, "cplans", 4).update(filled=True)


def the_bot_says_it_had_the_refused_trade(n: Night) -> None:
    plan(n, "cplans", 3).update(filled=True, filled_at=ny("12:54:15"), exit_at=ny("12:59:25"))


def one_entry_named_by_two_plans(n: Night) -> None:
    plan(n, "cplans", 5)["entry_id"] = intent_of(4)


def an_answer_to_an_order_nobody_sent(n: Night) -> None:
    who = intent_of(4)
    row = T.ev("broker_response", 300, None, "2026-12-23T16:16:21Z", broker_status="accepted")
    n["orders"].append({**row, "intent_id": who, "client_order_id": f"{who}-e1"})


def the_signal_twice_and_once_for_another_block(n: Night) -> None:
    lab_line(n, "11:16")["signals"].append(lab_signal("s1", reason="room", failed=["room"], why={}))


def a_plan_of_ours_with_no_setup(n: Night) -> None:
    n["cplans"].append({"entry_id": "", "filled": True, "state": "open", "root": "ZZZ", "signal_bar": "10:00"})


def lab_entered_twice_with_one_plan(n: Night) -> None:
    n["lab"].append(lab_entry("11:10", root="BBB"))


def lab_entry_of_the_same_bar_with_no_plan(n: Night) -> None:
    n["lab"].append(lab_entry("11:16", root="EEE"))


def lab_plan_that_does_not_say_whether_it_filled(n: Night) -> None:
    lab_trade(n, 20, "EEE", "10:40", "10:40:30", "10:50:00").update(filled=None, filled_at=None)


def our_trade_still_selling(n: Night) -> None:
    plan(n, "cplans", 1)["state"] = "exiting"


def a_fill_that_names_no_order(n: Night) -> None:
    n["orders"].append({**T.ev("fill", 300, None, "2026-12-23T16:16:21Z"), "intent_id": intent_of(4)})


def the_ask_was_bought(n: Night) -> None:
    """Wanted: our bot really bought at 11:16 while the paper desk was in its pause."""
    who = intent_of(4)
    leg = {"intent_id": who, "client_order_id": f"{who}-e1"}
    n["orders"] = [o for o in n["orders"] if o["intent_id"] != who]
    n["orders"] += [
        {**T.ev("sent", 300, None, "2026-12-23T16:16:21Z", order_type="limit"), **leg, "qty": 1},
        {**T.ev("fill", 301, None, "2026-12-23T16:16:22Z", "2026-12-23T16:16:22Z"), **leg},
    ]
    plan(n, "cplans", 4).update(state="closed", filled=True, filled_at=ny("11:16:22"), exit_at=ny("11:17:00"))


def asked_hours_later(n: Night) -> None:
    for o in n["orders"]:
        if o["intent_id"] == intent_of(4):
            o["ts"] = "2026-12-23T18:30:00Z"


def our_own_line_says_we_paused(n: Night) -> None:
    n["clone"] = [
        line("11:16", [qd_signal(reason="loss-pause", failed=["loss-pause"], why={})], "CCC", "signal-refused")
    ]


def our_own_line_entered_another_signal(n: Night) -> None:
    signals = [qd_signal(gates={}, reason=None, failed=[], why=None, setup=s) for s in ("s1", "s2")]
    n["clone"] = [line("11:16", signals, "CCC", "entered")]


def lab_waiting_order_never_filled(n: Night) -> None:
    lab_trade(n, 20, "EEE", "10:40", "10:40:30", "10:50:00")
    plan(n, "lplans", 20).update(state="cancelled", filled=False, filled_at=None, exit_at=None)


def lab_entry_after_all_of_them_with_no_plan(n: Night) -> None:
    n["lab"].append(lab_entry("14:28", root="EEE"))


def an_earlier_signal_stopped_by_another_block_too(n: Night) -> None:
    lab_line(n, "11:16")["signals"].insert(0, lab_signal("s0", reason="room", failed=["loss-pause", "room"], why={}))


STILL_USED: dict[str, tuple[Change, list[str]]] = {
    f.__name__: (f, bars)
    for f, bars in (
        (lab_alone_in_the_next_bar, []),
        (lab_sold_before_it_bought, []),
        (lab_state_not_closed, []),
        (lab_two_plans_at_one_key, []),
        (our_trade_with_no_times, []),
        (our_plan_does_not_know_it_filled, []),
        (our_plan_says_filled_and_no_order_does, []),
        (the_bot_says_it_had_the_refused_trade, [b for b in ALL_SEVEN if b not in AFTER_THE_FIRST]),
        (one_entry_named_by_two_plans, [b for b in ALL_SEVEN if b not in ("11:16", "11:18")]),
        (an_answer_to_an_order_nobody_sent, [b for b in ALL_SEVEN if b != "11:16"]),
        (the_signal_twice_and_once_for_another_block, [b for b in ALL_SEVEN if b != "11:16"]),
        (a_plan_of_ours_with_no_setup, []),
        (lab_entered_twice_with_one_plan, []),
        (lab_entry_of_the_same_bar_with_no_plan, []),
        (lab_plan_that_does_not_say_whether_it_filled, []),
        (our_trade_still_selling, []),
        (a_fill_that_names_no_order, [b for b in ALL_SEVEN if b != "11:16"]),
        (the_ask_was_bought, [b for b in ALL_SEVEN if b != "11:16"]),
        (asked_hours_later, [b for b in ALL_SEVEN if b != "11:16"]),
        (our_own_line_says_we_paused, [b for b in ALL_SEVEN if b != "11:16"]),
        (our_own_line_entered_another_signal, [b for b in ALL_SEVEN if b != "11:16"]),
        # and three that say nothing against any ask
        (lab_waiting_order_never_filled, ALL_SEVEN),
        (lab_entry_after_all_of_them_with_no_plan, ALL_SEVEN),
        (an_earlier_signal_stopped_by_another_block_too, ALL_SEVEN),
    )
}


@pytest.mark.parametrize("name", STILL_USED)
def test_which_asks_a_doubt_reaches(tmp_path: Path, name: str) -> None:
    change, used = STILL_USED[name]
    night = the_night()
    change(night)
    got, doc = score(tmp_path, night)
    assert [u["bar"] for u in doc["lab_own_trades"]["uses"]] == used
    own_difference = name == "lab_entry_after_all_of_them_with_no_plan"  # an entry of the paper desk alone, as ever
    assert got == (UNKNOWN if used == ALL_SEVEN and not own_difference else FAIL)


# ---- our own trades beside the ask --------------------------------------------------------------------------------------------------


def wait_of_one_name(lab_closed: str, bar: str) -> Night:
    """Trade 1 of both, one the paper desk made alone just before it in the same name, and one ask of ours in that name."""
    night = only_first_trade()
    plan(night, "lplans", 1)["exit_at"] = ny(lab_closed)
    # the limit of one entry explains nothing before the night's first entry: the owner's other limit does
    lab_trade(night, 2, "AAA", "10:00", "10:00:10", "10:01:00", "MAX_POSITIONS")
    ask(night, 3, "AAA", bar, "cooldown", codes=["MAX_POSITIONS"])
    return night


def test_a_trade_of_ours_that_came_later_says_nothing(tmp_path: Path) -> None:
    got, doc = score(tmp_path, wait_of_one_name("10:31:00", "10:02"))
    assert got == UNKNOWN and [u["bar"] for u in doc["lab_own_trades"]["uses"]] == ["10:02"]


def test_an_ask_while_we_held_a_trade_of_our_own_stays_unexplained(tmp_path: Path) -> None:
    """Wanted: the paper desk had sold it at 10:15, we had not until 10:30."""
    got, doc = score(tmp_path, wait_of_one_name("10:15:00", "10:20"))
    assert got == FAIL and doc["lab_own_trades"]["uses"] == [] and "10:20" in bars_of(doc, "unexplained")


@pytest.mark.parametrize(("bar", "used"), [("10:58", []), ("11:02", ["11:02"])])
def test_the_scorer_asks_whether_our_own_pause_was_due(tmp_path: Path, bar: str, used: list[str]) -> None:
    """Two trades of both desks and one the paper desk made alone: our later one closed at 10:30:12."""
    night = only_first_trade()
    second = intent_of(20)
    for row in T.protected_day():
        ts = str(row["ts"]).replace("T15:04", "T15:01").replace("T15:30", "T15:02")
        cid = str(row["client_order_id"]).replace(T.I1, second) if row["client_order_id"] else None
        at = str(row["broker_filled_at"]).replace("T15:04", "T15:01").replace("T15:30", "T15:02")
        filled = at if row["broker_filled_at"] else None
        night["orders"].append(
            {**row, "intent_id": second, "client_order_id": cid, "ts": ts, "broker_filled_at": filled}
        )
    night["lab"].append(lab_entry("10:00", root="FFF"))
    night["lplans"].append(lab_plan(20, "FFF", "10:00", "10:01:30", "10:02:20"))
    ours = {"state": "closed", "filled": True, "filled_at": ny("10:01:30"), "exit_reason": "time"}
    night["cplans"].append(our_plan(20, "FFF", "10:00", **ours, exit_at=ny("10:02:10")))
    lab_trade(night, 21, "BBB", "10:04", "10:05:00", "10:20:00")
    ask(night, 22, "CCC", bar, "off")
    assert [u["bar"] for u in score(tmp_path, night)[1]["lab_own_trades"]["uses"]] == used


# ---- the cause of each block, at the scorer's own function: the times are the point -------------------------------------------------


def trade(n: int, closed: str, ours: str = "refused", root: str = "CCC", filled: str = "10:00:00") -> Any:
    at = [dt.datetime.fromisoformat(ny(x)) for x in (filled, closed)]
    return lab_own_trades.Trade((root, f"b{n}", "s1", "call"), at[0], at[1], ours)


def fits(failed: list[str], trades: list[Any], root: str = "CCC") -> bool:
    return lab_own_trades.caused(failed, trades, root, dt.datetime.fromisoformat(ny("13:00:00")))


both = "filled"
CAUSES: dict[str, tuple[list[str], list[Any], bool]] = {
    "the pause: the last but one": (["loss-pause"], [trade(1, "12:40:00"), trade(2, "12:50:00", both)], True),
    "the pause: only the third last": (
        ["loss-pause"],
        [trade(1, "12:30:00"), trade(2, "12:40:00", both), trade(3, "12:50:00", both)],
        False,
    ),
    "the pause: one trade is no two losses": (["loss-pause"], [trade(1, "12:50:00")], False),
    "the pause: closed as the bar ended": (["loss-pause"], [trade(1, "12:40:00", both), trade(2, "13:00:00")], True),
    "the pause: closed a second later": (["loss-pause"], [trade(1, "12:40:00", both), trade(2, "13:00:01")], False),
    "the pause: a tie that decides": (
        ["loss-pause"],
        [trade(1, "12:40:00"), trade(2, "12:40:00", both), trade(3, "12:50:00", both)],
        False,
    ),
    "the pause: a tie that decides nothing": (["loss-pause"], [trade(1, "12:40:00"), trade(2, "12:40:00")], True),
    "the pause: 30 minutes": (["loss-pause"], [trade(1, "12:20:00", both), trade(2, "12:30:00")], True),
    "the pause: a second more": (["loss-pause"], [trade(1, "12:20:00", both), trade(2, "12:29:59")], False),
    "off: the third last": (
        ["off"],
        [trade(1, "10:20:00"), trade(2, "10:30:00", both), trade(3, "10:40:00", both)],
        True,
    ),
    "off: only the fourth last": (
        ["off"],
        [trade(1, "10:10:00"), *[trade(n, f"10:{n}0:00", both) for n in (2, 3, 4)]],
        False,
    ),
    "off: two trades are no three losses": (["off"], [trade(1, "10:20:00"), trade(2, "10:30:00")], False),
    "the name's wait: 20 minutes": (["cooldown"], [trade(1, "12:40:00")], True),
    "the name's wait: a second more": (["cooldown"], [trade(1, "12:39:59")], False),
    "the name's wait: another name": (["cooldown"], [trade(1, "12:50:00", root="BBB")], False),
    "the name's wait: a trade we made too": (["cooldown"], [trade(1, "12:50:00", both)], False),
    "held": (["open-position"], [trade(1, "13:02:01")], True),
    "held: sold as the next bar ended": (["open-position"], [trade(1, "13:02:00")], False),
    "held: filled as the bar ended": (["open-position"], [trade(1, "13:10:00", filled="13:00:00")], True),
    "held: filled a second later": (["open-position"], [trade(1, "13:10:00", filled="13:00:01")], False),
    "held: one we made too": (["open-position"], [trade(1, "13:10:00", both)], False),
    "held: two, one of them ours": (["open-position"], [trade(1, "13:10:00"), trade(2, "13:10:00", both)], False),
    "held: one of ours too, sold within the next bar": (
        ["open-position"],
        [trade(1, "13:10:00"), trade(2, "13:01:00", both)],
        False,
    ),
    "held: one of ours too, sold before": (["open-position"], [trade(1, "13:10:00"), trade(2, "12:59:00", both)], True),
    "held, and nothing says so": (["cooldown"], [trade(1, "12:50:00"), trade(2, "13:10:00")], False),
    "every block needs its own cause": (
        ["open-position", "cooldown"],
        [trade(1, "13:10:00", root="BBB"), trade(2, "12:50:00", both)],
        False,
    ),
    "each block has one": (
        ["cooldown", "open-position"],
        [trade(1, "13:10:00", root="BBB"), trade(2, "12:50:00")],
        True,
    ),
    "a block of no rule": (["room"], [trade(1, "12:50:00")], False),
}


@pytest.mark.parametrize("name", CAUSES)
def test_each_block_needs_a_refused_trade_that_can_have_caused_it(name: str) -> None:
    failed, trades, want = CAUSES[name]
    assert fits(failed, trades) is want
    assert fits(failed, trades[::-1]) is want  # the order they are staged in says nothing


# ---- 16 to 20, 25, 26: the paper desk still holds a trade ----------------------------------------------------------------------------


def held(closed: str = "11:44:00", filled: str = "11:36:30", *blocks: str) -> Night:
    """The day's one trade of both, then one the paper desk made alone and holds while we ask at 11:40."""
    night = only_first_trade()
    lab_trade(night, 2, "BBB", "11:36", filled, closed)
    ask(night, 3, "CCC", "11:40", *(blocks or ("open-position",)))
    return night


def test_an_ask_while_the_paper_desk_holds_a_trade_we_were_refused_is_unknown(tmp_path: Path) -> None:
    got, doc = score(tmp_path, held())
    (use,) = doc["lab_own_trades"]["uses"]
    assert got == UNKNOWN and use["blocks"] == ["open-position"]


HELD: dict[str, Callable[[], Night]] = {
    "one block more": lambda: held("11:44:00", "11:36:30", "open-position", "room"),
    "sold within the next bar": lambda: held("11:41:50"),
    "filled after the bar's end": lambda: held("11:50:00", "11:40:10"),
}


@pytest.mark.parametrize("name", HELD)
def test_a_held_trade_that_does_not_fit_leaves_the_ask_unexplained(tmp_path: Path, name: str) -> None:
    got, doc = score(tmp_path, HELD[name]())
    assert got == FAIL and doc["lab_own_trades"]["uses"] == [] and bars_of(doc, "unexplained") == ["11:40"]


def test_a_waiting_order_of_the_paper_desk_is_no_held_trade(tmp_path: Path) -> None:
    night = held()
    plan(night, "lplans", 2).update(state="cancelled", filled=False, filled_at=None, exit_at=None, exit_reason=None)
    got, doc = score(tmp_path, night)
    assert got == FAIL and doc["lab_own_trades"]["uses"] == []


def test_a_held_trade_whose_fill_time_cannot_be_read_is_no_proof(tmp_path: Path) -> None:
    night = held()
    plan(night, "lplans", 2)["filled_at"] = "soon"
    got, doc = score(tmp_path, night)
    assert got == FAIL and doc["lab_own_trades"]["uses"] == []


# ---- 27: our own losses should have stopped us too --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("ours", "closed", "want"),
    [
        (2, "12:30:01", True),
        (2, "12:30:00", False),  # 30 minutes are over: our own pause has ended
        (1, "12:50:00", False),
    ],
)
def test_two_of_our_own_among_the_last_three_should_have_paused_us(ours: int, closed: str, want: bool) -> None:
    trades = [
        trade(1, "10:20:00", both),
        trade(2, "10:30:00"),
        trade(3, "12:31:00", both if ours == 2 else "refused"),
    ]
    end = dt.datetime.fromisoformat(ny("13:00:00"))
    exits = {trades[0].key: trades[0].closed, trades[2].key: dt.datetime.fromisoformat(ny(closed))}
    assert lab_own_trades.we_should_have_paused(["off"], trades, exits, end) is want
    assert lab_own_trades.we_should_have_paused(["loss-pause"], trades, exits, end) is False


def test_our_own_exit_that_cannot_be_read_is_read_against_us() -> None:
    trades = [trade(1, "10:20:00", both), trade(2, "10:30:00"), trade(3, "12:31:00", both)]
    assert lab_own_trades.we_should_have_paused(["off"], trades, {}, dt.datetime.fromisoformat(ny("13:00:00")))


def test_two_of_ours_that_share_one_place_among_the_three_are_one() -> None:
    trades = [trade(1, "10:20:00", both), trade(2, "10:20:00", both), trade(3, "10:30:00"), trade(4, "12:31:00")]
    assert not lab_own_trades.we_should_have_paused(["off"], trades, {}, dt.datetime.fromisoformat(ny("13:00:00")))


def own(closed: str, root: str = "CCC", bar: str = "b") -> Any:
    at = [dt.datetime.fromisoformat(ny(x)) for x in ("10:00:00", closed)]
    return lab_own_trades.Own((root, f"{bar}{closed}", "s1", "call"), at[0], at[1])


@pytest.mark.parametrize(
    ("ours", "want"),
    [
        ([], []),
        ([own("12:40:00", "BBB")], []),
        ([own("12:40:00")], ["cooldown"]),
        ([own("12:39:59")], []),
        ([own("11:00:00", "BBB"), own("12:30:00", "BBB")], ["loss-pause"]),
        ([own("11:00:00", "BBB"), own("12:29:59", "BBB")], []),
        ([own("10:10:00", "BBB"), own("10:20:00", "BBB"), own("10:30:00", "BBB")], ["off"]),
    ],
)
def test_each_use_names_the_pauses_our_own_trades_could_have_called_for(ours: list[Any], want: list[str]) -> None:
    assert lab_own_trades.our_blocks_possible(ours, "CCC", dt.datetime.fromisoformat(ny("13:00:00"))) == want


def desks(ours: list[Any], closed: str = "12:50:00") -> Any:
    """One ask of ours in CCC at 13:00 after one trade of the paper desk alone in that name, and `ours` of our own."""
    key = ("CCC", "12:40", "s1", "call")
    lab = [lab_entry("12:40", root="CCC"), silent("13:00", "CCC", "cooldown")]
    plans = {key: [lab_plan(1, "CCC", "12:40", "12:41:00", closed)]}
    return lab_own_trades.Desks(lab, plans, lambda k: "refused", ours, armed_job._ts)


@pytest.mark.parametrize(
    ("ours", "want"),
    [
        ([own("10:10:00")], True),
        ([own("10:10:00"), own("10:20:00")], False),  # 2 in one name is all our bot may do
        ([own(f"10:{n}0:00", "BBB") for n in range(1, 5)], True),
        ([own(f"10:{n}0:00", "BBB") for n in range(1, 6)], False),  # and 5 in a day
        ([own("13:00:00", "BBB")], True),  # closed as the bar ended
        ([own("13:00:01", "BBB")], False),
    ],
)
def test_an_ask_our_own_limits_forbid_stays_unexplained(ours: list[Any], want: bool) -> None:
    end = dt.datetime.fromisoformat(ny("13:00:00"))
    assert (lab_own_trades.use_of(("CCC", "13:00", "s1", "call"), end, desks(ours)) is not None) is want


def test_the_trades_a_wait_or_a_held_trade_looks_at_are_listed(tmp_path: Path) -> None:
    (held_use,) = score(tmp_path / "held", held())[1]["lab_own_trades"]["uses"]
    assert [t["bar"] for t in held_use["trades"]] == ["11:36"]
    (wait_use,) = score(tmp_path / "wait", wait_of_one_name("10:31:00", "10:02"))[1]["lab_own_trades"]["uses"]
    assert [t["bar"] for t in wait_use["trades"]] == ["10:00"]


def test_a_list_of_blocks_that_is_no_list_is_a_no() -> None:
    for failed in (True, 7, None, "off", {"off": 1}, [], [["off"]], [None]):
        assert lab_own_trades.own_blocks({"failed": failed, "why": {"codes": ["losses"]}}) is None


# ---- the record itself ---------------------------------------------------------------------------------------------------------------------


def test_the_real_record_waits_for_the_owner_and_names_what_the_code_reads(repo_root: Path) -> None:
    rec = next(r for r in load_records(repo_root)[0] if r.id == RECORD)
    assert rec.status in ("PROPOSED", "ACCEPTED")
    assert (rec.meta["accepted_at"] is None) == (rec.status == "PROPOSED")
    rows = re.findall(r"(?m)^\| `([a-z-]+)`", rec.body)
    assert set(rows) == lab_own_trades.BLOCKS and len(rows) == 4
    table = dict(re.findall(r"(?m)^\| `([a-z-]+)`[^|]*\| (.*) \|$", rec.body))
    pause, wait = lab_own_trades.PAUSE.seconds // 60, lab_own_trades.NAME_WAIT.seconds // 60
    assert f"last {lab_own_trades.PAUSE_AFTER} closed" in table["loss-pause"]
    assert f"at most {pause} minutes" in table["loss-pause"]
    assert f"last {lab_own_trades.DONE_AFTER} closed" in table["off"]
    assert f"at most {wait} minutes" in table["cooldown"]
    assert f"filled {lab_own_trades.PER_NAME} entries in that name, or {lab_own_trades.PER_DAY} that day" in rec.body
    assert (lab_own_trades.PAUSE_AFTER, lab_own_trades.DONE_AFTER) == (2, 3)
    assert (dt.timedelta(minutes=20), dt.timedelta(minutes=30)) == (lab_own_trades.NAME_WAIT, lab_own_trades.PAUSE)
