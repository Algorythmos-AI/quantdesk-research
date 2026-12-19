"""QD-EXP-0003, the disarmed rehearsal: the converter of both desks' decision lines, the session verdict, the streak and
the `rehearsal` command. The QuantDesk lines below have the shape the clone's own `decide_bar` and `Runner.blocks`
(at 9dd5ab9) write for a gateway that is not armed; names, setups and levels are placeholders."""

from __future__ import annotations

import datetime as dt
import json
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest

from quantdesk_research.jobs.cli import main as job_main
from quantdesk_research.rehearsal import (
    Insufficient,
    clone_keys,
    disarmed_breach,
    execution_armed,
    explanation,
    full_sessions,
    is_quantdesk_entry,
    key_explanation,
    lab_entries,
    score_session,
    session_facts,
    streak,
    would_be,
)

NOW = dt.datetime(2026, 12, 21, 23, 30, tzinfo=dt.UTC)
DAY = dt.date(2026, 12, 21)
CHANGES = {
    "halt_pause": "x",
    "shock_pause": "x",
    "expiry_cutoff": "x",
    "macro_row_fail_closed": "x",
    "quote_max_age": "x",
    "skew_enforced": "x",
    "calendar_mismatch_off": "x",
    "journal_fail_closed": "x",
    "levels_bars_quality": "x",
}


# ---------------------------------------------------------------- builders
def gates(**over: Any) -> dict[str, Any]:
    g: dict[str, Any] = {
        "trend": {"ok": True, "value": {"name_vs_vwap": 1.0, "spy_vs_vwap": 1.0}},
        "extension": {"ok": True, "value": 0.2},
        "room": {"ok": True, "value": {"multiple": 2.5, "next": "L2"}},
        "reach": {"ok": True, "value": 2.77},
        "shock": {"ok": True, "value": "trend-up"},
        "off": {"ok": False, "value": "gateway not armed"},
        "contract": {"ok": True, "value": {}},
    }
    g.update(over)
    return g


def qd_signal(setup: str = "s1", side: str = "call", **over: Any) -> dict[str, Any]:
    """A signal as the clone logs it when the only gate that refused is `off` for `not-armed`."""
    s: dict[str, Any] = {
        "setup": setup,
        "side": side,
        "level": "L1",
        "entry": 100.0,
        "gates": gates(),
        "contract": {"expiry": "2026-12-21", "modelled": False, "delta": 0.5},
        "reason": "entries-off",
        "failed": ["off"],
        "why": {"codes": ["not-armed"]},
    }
    s.update(over)
    return s


def line(bar: str, signals: list[dict[str, Any]], root: str = "AAA", action: str | None = None) -> dict[str, Any]:
    act = action or ("signal-refused" if signals else "no-setup")
    return {"bar": bar, "root": root, "word": "trend-up", "signals": signals, "action": act}


def lab_signal(setup: str = "s1", side: str = "call", **over: Any) -> dict[str, Any]:
    s: dict[str, Any] = {"setup": setup, "side": side, "level": "L1", "entry": 100.0, "gates": {}, "reason": None}
    s.update(over)
    return s


def lab_entry(bar: str, setup: str = "s1", side: str = "call", root: str = "AAA") -> dict[str, Any]:
    return line(bar, [lab_signal(setup, side)], root, "entered")


def tail() -> dict[str, Any]:
    """A late line: the paper desk's entry window ran into the afternoon."""
    return line("14:28", [], "AAA")


def journal(
    day: dt.date = DAY, *, half_day: bool = False, armed: bool | None = False, end: bool = True, **extra: Any
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = [
        {
            "ts": f"{day}T14:25:00+00:00",
            "event": "armed",
            "session": day.isoformat(),
            "names": ["AAA"],
            "armed": armed,
            "half_day": half_day,
        },
    ]
    for ev, fields in extra.items():
        rows.append({"ts": f"{day}T14:26:00+00:00", "event": ev, **fields})
    if end:
        rows.append({"ts": f"{day}T20:20:00+00:00", "event": "session_end", "trades": 0, "day": 0, "open": []})
    return rows


ARM = {"type": "arm", "issued_at": "2026-12-23T14:00:00Z", "expires_at": "2026-12-23T21:00:00Z"}
DISARM = {"type": "disarm", "ts": "2026-12-23T15:00:00Z"}


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))


def put(
    data: Path,
    day: dt.date,
    lab: list[Any] | None,
    clone: list[Any] | None,
    jrows: list[Any] | None,
    control: list[Any] | None = None,
) -> Path:
    base = data / "rehearsal" / "options_clone" / day.isoformat()
    base.mkdir(parents=True, exist_ok=True)
    if lab is not None:
        write_jsonl(base / "lab.jsonl", lab)
    if clone is not None:
        write_jsonl(base / "clone-decisions.jsonl", clone)
    if jrows is not None:
        write_jsonl(base / "clone-journal.jsonl", jrows)
    write_jsonl(base / "execution-control.jsonl", control or [])
    return base


# ---------------------------------------------------------------- definitions
def test_the_clone_line_for_a_gateway_that_is_not_armed_is_a_would_be_entry() -> None:
    assert would_be(qd_signal())
    # any other refusal is not: another gate, another off code, the entries-off file, a missing `why`
    assert not would_be(qd_signal(failed=["off", "halt"]))
    assert not would_be(qd_signal(why={"codes": ["clock-skew", "not-armed"]}))
    assert not would_be(qd_signal(failed=["entries-off-file", "off"], reason="entries-off-file", why={}))
    assert not would_be(qd_signal(why={}))
    assert not would_be(qd_signal(reason="trend", failed=["trend"], why={}))
    assert not would_be(qd_signal(already=True))


def test_lab_entries_are_the_last_live_signal_of_an_entered_or_entry_refused_line() -> None:
    lines = [
        line("10:02", [lab_signal("s1", "put", reason="trend")], action="signal-refused"),
        line("10:04", [lab_signal("s1", "put", reason="room"), lab_signal("s2", "call")], action="entered"),
        line("10:06", [lab_signal("s2", "put")], root="BBB", action="entry-refused"),
        # a restart writes the bar again with the acted signal marked `already`: one entry, not two
        line("10:04", [lab_signal("s2", "call", already=True)], action="signal-refused"),
        line("10:04", [lab_signal("s1", "put", reason="room"), lab_signal("s2", "call")], action="entered"),
        tail(),
    ]
    assert lab_entries(lines) == {("AAA", "10:04", "s2", "call"), ("BBB", "10:06", "s2", "put")}


@pytest.mark.parametrize(
    ("lines", "code"),
    [
        ([line("10:04", [])], "lab_short"),  # nothing after 14:00: the desk did not run its window
        ([], "lab_short"),
        ([{"bar": "10:04", "root": "AAA"}, tail()], "lab_shape"),  # no action
        ([{"bar": "1004", "root": "AAA", "action": "no-setup"}, tail()], "lab_shape"),
        ([{"bar": "10:04", "root": "", "action": "no-setup"}, tail()], "lab_shape"),
        ([line("10:04", [lab_signal()], action="entered") | {"signals": "x"}, tail()], "lab_shape"),
        ([line("10:04", ["x"], action="entered"), tail()], "lab_shape"),  # type: ignore[list-item]
        ([line("10:04", [], action="entered"), tail()], "lab_shape"),  # an entry without its signal
        ([["not", "a", "mapping"], tail()], "lab_shape"),
    ],
)
def test_a_lab_file_outside_the_shape_or_short_of_the_afternoon_is_insufficient(lines: list[Any], code: str) -> None:
    with pytest.raises(Insufficient) as e:
        lab_entries(lines)
    assert e.value.code == code


def test_clone_keys_collapse_several_signals_at_one_key_and_skip_already() -> None:
    lines = [
        line("10:04", [qd_signal(), qd_signal(level="L2", reason="trend", failed=["off", "trend"])]),
        line("10:04", [qd_signal(reason="trend", failed=["off", "trend"])]),  # the bar decided again after a restart
        line("10:06", [qd_signal("s1", "put", already=True)]),
        line("10:08", []),
    ]
    keys = clone_keys(lines)
    assert set(keys) == {("AAA", "10:04", "s1", "call")}
    assert len(keys[("AAA", "10:04", "s1", "call")]) == 3


def test_the_reader_judges_nothing_and_the_entry_predicate_is_the_one_switch() -> None:
    entered = qd_signal(reason=None, failed=[], why={})
    keys = clone_keys(
        [line("10:04", [qd_signal("s0", "put"), entered], action="entered"), line("10:06", [qd_signal()])]
    )
    seen = keys[("AAA", "10:04", "s1", "call")][0]
    assert (seen.action, seen.chosen) == ("entered", True)
    assert not keys[("AAA", "10:04", "s0", "put")][0].chosen
    # QD-EXP-0003 counts would-be entries only: an actual entry is not one, and it breaches the disarmed rule
    assert not is_quantdesk_entry(seen)
    assert is_quantdesk_entry(keys[("AAA", "10:06", "s1", "call")][0])
    facts = session_facts(journal(), DAY)
    assert disarmed_breach(facts, keys)
    assert not disarmed_breach(facts, clone_keys([line("10:06", [qd_signal()])]))
    assert disarmed_breach(session_facts(journal(armed=True), DAY), {})


def test_an_entered_clone_line_makes_the_session_insufficient() -> None:
    r = score([tail()], [line("10:04", [qd_signal(reason=None, failed=[], why={})], action="entered")])
    assert (r.verdict, r.insufficient) == ("insufficient", "armed_disagrees")


def test_a_clone_line_outside_the_shape_is_insufficient() -> None:
    for bad in ([{"bar": "10:04"}], [line("10:04", [qd_signal()]) | {"bar": None}], [7]):
        with pytest.raises(Insufficient) as e:
            clone_keys(bad)
        assert e.value.code == "clone_shape"


# ---------------------------------------------------------------- explanation table
def refused(
    failed: list[str], why: dict[str, Any] | None = None, contract_miss: Any = None, **g: Any
) -> dict[str, Any]:
    s = qd_signal(failed=failed, why=why if why is not None else {"codes": ["not-armed"]}, gates=gates(**g))
    if contract_miss is not None:
        s["contract_miss"] = contract_miss  # a field of the signal, as the clone writes it
    return s


@pytest.mark.parametrize(
    ("sig", "codes"),
    [
        (refused(["off", "halt"], halt={"ok": False, "value": "halted"}), ["halt_pause"]),
        (
            refused(["off", "shock"], shock={"ok": False, "value": {"word": "x", "paused_until": "10:40"}}),
            ["shock_pause"],
        ),
        (refused(["off", "expiry-day"]), ["expiry_cutoff"]),
        (refused(["off", "event"], event={"ok": False, "value": "macro-malformed:3"}), ["macro_row_fail_closed"]),
        (refused(["off", "event"], event={"ok": False, "value": "earnings-malformed"}), ["macro_row_fail_closed"]),
        (refused(["off", "contract"], contract_miss={"reason": "stale-quote", "age_s": 45.0}), ["quote_max_age"]),
        (refused(["off", "contract"], contract_miss={"reason": "stale-quote", "age_s": 60}), ["quote_max_age"]),
        (refused(["off"], {"codes": ["clock-skew", "not-armed"]}), ["skew_enforced"]),
        (refused(["off"], {"codes": ["calendar", "not-armed"]}), ["calendar_mismatch_off"]),
        (refused(["off"], {"codes": ["events", "not-armed"]}), ["macro_row_fail_closed"]),
        (refused(["off"], {"codes": ["journal", "not-armed"]}), ["journal_fail_closed"]),
        (
            refused(
                ["off", "halt", "expiry-day"], {"codes": ["clock-skew", "not-armed"]}, halt={"ok": False, "value": 1}
            ),
            ["expiry_cutoff", "halt_pause", "skew_enforced"],
        ),
        # whatever else failed, one gate without a code leaves it unexplained
        (refused(["off", "halt", "trend"]), None),
        (refused(["off", "shock"], shock={"ok": False, "value": "shock"}), None),  # a shock bar is the desk's own gate
        (refused(["off", "event"], event={"ok": False, "value": "fomc"}), None),
        # the aggregate count over all candidates is never read: only the nearest contract's own miss
        (refused(["off", "contract"], contract={"ok": False, "value": {"stale-quote": 2}}), None),
        (refused(["off", "contract"], contract_miss={"reason": "spread-too-wide", "age_s": 1.0}), None),
        (refused(["off", "contract"], contract_miss={"reason": "stale-quote", "age_s": 61.0}), None),
        (refused(["off", "contract"], contract_miss={"reason": "stale-quote", "age_s": None}), None),
        (refused(["off", "contract"], contract_miss={"reason": "stale-quote", "age_s": True}), None),
        (refused(["off"], {"codes": ["kill", "not-armed"]}), None),
        (refused(["off"], {}), None),
        (refused(["off", "stalled"]), None),
        (refused(["latch", "off"], {}), None),
        (refused(["entries-off-file", "off", "halt"], {}), None),
        (refused(["off"]), None),  # a would-be entry is a match, not an explained difference
        (qd_signal(failed="off"), None),
        (qd_signal(failed=[], reason="log_fault", why={}), None),  # no failed gate: unexplained
        ({k: v for k, v in qd_signal().items() if k != "failed"}, None),
    ],
)
def test_the_pre_registered_table_maps_clone_fields_to_codes(sig: dict[str, Any], codes: list[str] | None) -> None:
    assert explanation(sig, CHANGES) == codes


def test_a_code_the_decision_record_does_not_register_explains_nothing() -> None:
    sig = refused(["off", "halt"], halt={"ok": False, "value": 1})
    assert explanation(sig, {k: v for k, v in CHANGES.items() if k != "halt_pause"}) is None


def test_several_signals_at_one_key_are_explained_only_when_every_one_is() -> None:
    halted = refused(["off", "halt"], halt={"ok": False, "value": 1})
    expiry = refused(["off", "expiry-day"])
    assert key_explanation([halted, expiry], CHANGES) == ["expiry_cutoff", "halt_pause"]
    assert key_explanation([halted, refused(["off", "trend"])], CHANGES) is None
    assert key_explanation([], CHANGES) is None


# ---------------------------------------------------------------- execution's own arm records
@pytest.mark.parametrize(
    ("records", "armed"),
    [
        ([], False),
        ([ARM], True),
        ([ARM, DISARM], True),  # armed 09:00-10:00 New York: the session's first half hour
        # armed overnight and disarmed before the open
        ([ARM | {"issued_at": "2026-12-23T03:00:00Z"}, DISARM | {"ts": "2026-12-23T14:29:00Z"}], False),
        ([ARM | {"issued_at": "2026-12-22T14:00:00Z", "expires_at": "2026-12-22T21:00:00Z"}], False),  # the day before
        ([ARM | {"expires_at": "2026-12-23T14:30:00Z"}], False),  # expired at the open
        ([ARM | {"issued_at": "2026-12-23T20:59:00Z"}], True),  # one minute before the close
        ([ARM | {"issued_at": "2026-12-23T21:00:00Z"}], False),  # at the close
    ],
)
def test_execution_was_armed_when_an_arm_span_overlaps_the_session(records: list[Any], armed: bool) -> None:
    assert execution_armed(records, dt.date(2026, 12, 23)) is armed


@pytest.mark.parametrize(
    "bad", [[{"type": "kill"}], [ARM | {"expires_at": None}], [{"type": "disarm", "ts": "later"}], [7], [None]]
)
def test_execution_records_that_cannot_be_read_refuse_the_session(bad: list[Any]) -> None:
    with pytest.raises(Insufficient) as e:
        execution_armed(bad, DAY)
    assert e.value.code == "execution_records_shape"


# ---------------------------------------------------------------- the journal
def test_session_facts_read_the_day_s_rows_only() -> None:
    rows = [
        *journal(DAY - dt.timedelta(days=3)),
        *journal(
            DAY,
            names={"dropped": {"BBB": "levels_bars_quality", "CCC": "daily bars"}},
            premarket={"levels_bars_quality": {"DDD": ["BARS_GAP"]}},
        ),
    ]
    f = session_facts(rows, DAY)
    assert f.armed_row and f.ended and not f.half_day and not f.gateway_armed and not f.no_session
    assert f.names == ("AAA",)
    assert f.dropped_bars_quality == frozenset({"BBB", "DDD"})
    assert not session_facts(rows, DAY + dt.timedelta(days=1)).armed_row


def test_session_facts_see_a_closed_day_a_half_day_and_an_armed_gateway() -> None:
    closed = [{"ts": "2026-12-25T14:00:00+00:00", "event": "no_session", "session": "2026-12-25"}]
    assert session_facts(closed, dt.date(2026, 12, 25)).no_session
    assert session_facts(journal(dt.date(2026, 12, 24), half_day=True), dt.date(2026, 12, 24)).half_day
    assert session_facts(journal(armed=True), DAY).gateway_armed is True
    assert session_facts(journal(armed=None), DAY).gateway_armed is None
    no_field = [{k: v for k, v in r.items() if k != "armed"} for r in journal()]
    assert session_facts(no_field, DAY).gateway_armed is None
    # a row whose time reads on another New York day is not the session's (06:00 UTC on the 22nd is 01:00 New York on the 22nd)
    assert not session_facts([{"ts": "2026-12-22T06:00:00+00:00", "event": "session_end"}], DAY).ended


def test_full_sessions_skip_weekends_closed_days_and_half_days() -> None:
    rows = [
        {"ts": "2026-12-25T14:00:00+00:00", "event": "no_session", "session": "2026-12-25"},
        *journal(dt.date(2026, 12, 24), half_day=True),
    ]
    got = full_sessions(rows, dt.date(2026, 12, 21), dt.date(2026, 12, 29))
    assert got == [dt.date(2026, 12, d) for d in (21, 22, 23, 28, 29)]


# ---------------------------------------------------------------- the session verdict
def score(
    lab: list[Any], clone: list[Any] | None, jrows: list[Any] | None = None, control: list[Any] | None = None
) -> Any:
    return score_session(DAY, lab, clone, journal() if jrows is None else jrows, control or [], CHANGES)


def test_every_lab_entry_matched_passes_and_quantdesk_extras_are_reported_not_scored() -> None:
    lab = [lab_entry("10:04"), tail()]
    clone = [line("10:04", [qd_signal()]), line("10:30", [qd_signal("s2", "put")]), line("10:32", [])]
    r = score(lab, clone)
    assert (r.verdict, r.paper_entries, r.matched, r.explained, r.unexplained, r.quantdesk_only) == (
        "pass",
        1,
        1,
        0,
        0,
        1,
    )
    assert r.whole_day_codes == []


def test_a_lab_entry_with_no_would_be_entry_fails_unless_a_registered_change_explains_it() -> None:
    lab = [lab_entry("10:04"), lab_entry("10:06", root="BBB"), tail()]
    halted = refused(["off", "halt"], halt={"ok": False, "value": 1})
    trend = refused(["off", "trend"])
    r = score(lab, [line("10:04", [halted]), line("10:06", [trend], root="BBB")])
    assert (r.verdict, r.matched, r.explained, r.unexplained, r.explained_by) == ("fail", 0, 1, 1, {"halt_pause": 1})
    r = score(lab[:1] + lab[2:], [line("10:04", [halted])])
    assert (r.verdict, r.matched, r.explained) == ("pass", 0, 1)
    assert r.whole_day_codes == ["halt_pause"]  # it explained every paper entry, none matched: reported apart


def test_whole_day_codes_are_only_those_on_every_entry_and_none_when_one_matched() -> None:
    lab = [lab_entry("10:04"), lab_entry("10:06"), lab_entry("10:08"), tail()]
    halted = refused(["off", "halt"], halt={"ok": False, "value": 1})
    both = refused(["off", "halt", "expiry-day"], halt={"ok": False, "value": 1})
    r = score(lab[:2] + lab[3:], [line("10:04", [halted]), line("10:06", [both])])
    assert (r.verdict, r.whole_day_codes) == ("pass", ["halt_pause"])
    r = score(lab, [line("10:04", [halted]), line("10:06", [both]), line("10:08", [qd_signal()])])
    assert (r.verdict, r.matched, r.whole_day_codes) == ("pass", 1, [])


def test_one_unexplained_signal_at_a_key_leaves_the_entry_unexplained() -> None:
    halted = refused(["off", "halt"], halt={"ok": False, "value": 1})
    r = score([lab_entry("10:04"), tail()], [line("10:04", [halted, refused(["off", "trend"])])])
    assert (r.verdict, r.unexplained) == ("fail", 1)
    r = score([lab_entry("10:04"), tail()], [line("10:04", [refused(["off", "trend"]), qd_signal()])])
    assert (r.verdict, r.matched) == ("pass", 1)  # any would-be entry at the key matches it


def test_one_bar_late_is_a_different_key_and_fails() -> None:
    r = score([lab_entry("10:04"), tail()], [line("10:06", [qd_signal()])])
    assert (r.verdict, r.unexplained, r.quantdesk_only) == ("fail", 1, 1)


def test_a_root_dropped_for_bars_quality_explains_its_entries() -> None:
    rows = journal(names={"dropped": {"AAA": "levels_bars_quality"}})
    r = score([lab_entry("10:04"), tail()], [], rows)
    assert (r.verdict, r.explained_by) == ("pass", {"levels_bars_quality": 1})
    r = score([lab_entry("10:04"), tail()], [], journal(names={"dropped": {"AAA": "daily bars"}}))
    assert r.verdict == "fail"


def test_a_session_where_the_lab_took_no_entry_passes_with_nothing_compared() -> None:
    r = score([line("10:04", []), tail()], [line("10:04", [qd_signal()])])
    assert (r.verdict, r.paper_entries, r.matched, r.quantdesk_only) == ("pass", 0, 0, 1)


@pytest.mark.parametrize(
    ("lab", "clone", "jrows", "code"),
    [
        ([line("10:04", [])], [], None, "lab_short"),
        ([tail()], [], journal(end=False), "clone_not_ended"),
        ([tail()], [], [r for r in journal() if r["event"] != "armed"], "clone_not_armed"),
        ([tail()], [], journal(armed=True), "armed_disagrees"),  # the clone says armed, execution's records do not
        ([tail()], [], journal(armed=None), "armed_unknown"),
        ([tail()], None, None, "clone_decisions_missing"),  # the armed row lists names, so lines were due
    ],
)
def test_insufficient_sessions_name_why(
    lab: list[Any], clone: list[Any] | None, jrows: list[Any] | None, code: str
) -> None:
    r = score(lab, clone, jrows)
    assert (r.verdict, r.insufficient) == ("insufficient", code)


def test_execution_armed_during_the_session_is_insufficient_whatever_the_clone_says() -> None:
    arm = {"type": "arm", "issued_at": "2026-12-21T14:00:00Z", "expires_at": "2026-12-21T21:00:00Z"}
    r = score([lab_entry("10:04"), tail()], [line("10:04", [qd_signal()])], control=[arm])
    assert (r.verdict, r.insufficient) == ("insufficient", "armed")
    r = score([lab_entry("10:04"), tail()], [line("10:04", [qd_signal()])], control=[{"type": "arm"}])
    assert (r.verdict, r.insufficient) == ("insufficient", "execution_records_shape")


def test_the_drift_rows_carry_the_key_once_per_side_and_the_code_on_the_live_side() -> None:
    lab = [lab_entry("10:04"), lab_entry("10:06"), tail()]
    clone = [line("10:04", [qd_signal(), qd_signal()]), line("10:06", [refused(["off", "expiry-day"])])]
    r = score(lab, clone)
    paper = sorted((d["key"], d["decision"]) for d in r.paper_rows)
    live = sorted((d["key"], d["decision"], d.get("execution_code")) for d in r.live_rows)
    assert paper == [("AAA|10:04|s1|call", "enter"), ("AAA|10:06|s1|call", "enter")]
    assert live == [("AAA|10:04|s1|call", "enter", None), ("AAA|10:06|s1|call", "entries_off", "expiry_cutoff")]
    assert all(d["day"] == DAY.isoformat() for d in [*r.paper_rows, *r.live_rows])


# ---------------------------------------------------------------- the streak
def st(days: list[dt.date], results: dict[dt.date, tuple[str, int]]) -> tuple[int, int, int, str]:
    got = streak(days, results)
    assert got.full_sessions == len(days)
    return got.sessions, got.matched, got.failed_sessions, got.state


def test_the_streak_passes_at_5_sessions_and_5_matched_entries_and_resets_on_anything_else() -> None:
    days = [dt.date(2026, 12, d) for d in (21, 22, 23, 28, 29, 30, 31)]
    assert st(days[:5], dict.fromkeys(days[:5], ("pass", 1))) == (5, 5, 0, "passed")
    # zero-entry sessions keep the streak but the pass waits for 5 matched entries
    assert st(days[:5], {d: ("pass", 0 if d < days[4] else 1) for d in days[:5]}) == (5, 1, 0, "running")
    got = {**dict.fromkeys(days[:5], ("pass", 0)), days[5]: ("pass", 3), days[6]: ("pass", 2)}
    assert st(days, got) == (7, 5, 0, "passed")
    # a fail, an insufficient session or a session with no result sets it back to zero
    assert st(days[:5], {**dict.fromkeys(days[:5], ("pass", 2)), days[2]: ("fail", 0)}) == (2, 4, 1, "running")
    assert st(days[:5], {**dict.fromkeys(days[:5], ("pass", 2)), days[3]: ("insufficient", 0)}) == (1, 2, 0, "running")
    assert st(days[:5], {d: ("pass", 2) for d in days[:5] if d != days[1]}) == (3, 6, 0, "running")


def test_the_experiment_fails_at_the_third_failed_session_or_the_twentieth_without_a_pass() -> None:
    days = full_sessions([], dt.date(2026, 12, 21), dt.date(2027, 2, 1))
    fails = {days[0]: ("fail", 0), days[3]: ("fail", 0), days[9]: ("fail", 0)}
    assert st(days[:9], fails) == (0, 0, 2, "running")  # days with no result count as insufficient
    assert st(days[:10], fails) == (0, 0, 3, "failed")
    allpass0 = dict.fromkeys(days, ("pass", 0))
    assert st(days[:19], allpass0)[3] == "running"
    assert st(days[:20], allpass0)[3] == "failed"  # 20 full sessions, never 5 matched entries
    # once decided, the state stays
    won = {**dict.fromkeys(days[:5], ("pass", 1)), days[5]: ("fail", 0), days[6]: ("fail", 0), days[7]: ("fail", 0)}
    assert st(days[:8], won) == (0, 0, 3, "passed")
    assert st(days[:25], {**fails, **dict.fromkeys(days[10:], ("pass", 0))})[3] == "failed"


# ---------------------------------------------------------------- the command
def argv(data: Path, out: Path, repo_root: Path, day: dt.date = DAY) -> list[str]:
    return ["--data", str(data), "--out", str(out), "--root", str(repo_root), "rehearsal", "--date", day.isoformat()]


def test_the_command_writes_drift_inputs_the_drift_report_and_the_session_result(
    tmp_path: Path, repo_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data, out = tmp_path / "in", tmp_path / "out"
    put(data, DAY, [lab_entry("10:04"), tail()], [line("10:04", [qd_signal()])], journal())
    assert job_main(argv(data, out, repo_root), now=NOW) == 0
    live = data / "decisions" / "live" / "options_clone" / "2026-12-21.jsonl"
    paper = data / "decisions" / "paper" / "options_clone" / "2026-12-21.jsonl"
    assert live.is_file() and paper.is_file()
    drift = json.loads((out / "drift" / "options_clone" / "2026-12-21.json").read_text())
    assert drift["days"][0]["identical"] == 1 and drift["days"][0]["unexplained"] == 0
    doc = json.loads((out / "rehearsal" / "options_clone" / "2026-12-21.json").read_text())
    assert doc["verdict"] == "pass" and doc["experiment"] == "QD-EXP-0003"
    assert doc["streak"] == {"sessions": 1, "matched_entries": 1} and doc["experiment_state"] == "running"
    assert (doc["failed_sessions"], doc["full_sessions"], doc["whole_day_codes"]) == (0, 1, [])
    text = json.dumps(doc) + (out / "drift" / "options_clone" / "2026-12-21.json").read_text() + capsys.readouterr().out
    assert "AAA" not in text and "s1" not in text and "100.0" not in text  # counts and codes only
    # a result is written once
    assert job_main(argv(data, out, repo_root), now=NOW) == 2


def test_the_command_fails_loudly_on_missing_inputs_and_writes_nothing(
    tmp_path: Path, repo_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data, out = tmp_path / "in", tmp_path / "out"
    put(data, DAY, None, [], journal())
    assert job_main(argv(data, out, repo_root), now=NOW) == 3
    err = capsys.readouterr().err
    assert "lab.jsonl" in err and "missing" in err
    assert not (out / "rehearsal").exists()
    put(data, DAY, [tail()], [], None)
    (data / "rehearsal" / "options_clone" / "2026-12-21" / "clone-journal.jsonl").unlink(missing_ok=True)
    assert job_main(argv(data, out, repo_root), now=NOW) == 3
    assert not (out / "rehearsal").exists()
    put(data, DAY, [tail()], [], journal())
    (data / "rehearsal" / "options_clone" / "2026-12-21" / "execution-control.jsonl").unlink()
    assert job_main(argv(data, out, repo_root), now=NOW) == 3
    assert "execution-control.jsonl" in capsys.readouterr().err
    assert not (out / "rehearsal").exists()


def test_the_command_scores_nothing_after_the_experiment_ended(tmp_path: Path, repo_root: Path) -> None:
    data, out = tmp_path / "in", tmp_path / "out"
    days = full_sessions([], dt.date(2026, 12, 21), dt.date(2026, 12, 31))[:4]
    rows: list[dict[str, Any]] = []
    for d in days:
        rows += journal(d)
    for d in days:
        put(data, d, [lab_entry("10:04"), tail()], [line("10:04", [refused(["off", "trend"])])], rows)
    assert [job_main(argv(data, out, repo_root, d), now=NOW) for d in days[:3]] == [1, 1, 1]
    doc = json.loads((out / "rehearsal" / "options_clone" / f"{days[2]}.json").read_text())
    assert doc["experiment_state"] == "failed"
    assert job_main(argv(data, out, repo_root, days[3]), now=NOW) == 2
    assert not (out / "rehearsal" / "options_clone" / f"{days[3]}.json").exists()


def test_the_command_exit_code_follows_the_verdict_and_the_streak_reads_earlier_results(
    tmp_path: Path, repo_root: Path
) -> None:
    data, out = tmp_path / "in", tmp_path / "out"
    days = [dt.date(2026, 12, d) for d in (21, 22, 23)]
    rows: list[dict[str, Any]] = []
    for d in days:
        rows += journal(d)
    put(data, days[0], [lab_entry("10:04"), tail()], [line("10:04", [qd_signal()])], rows)
    put(data, days[1], [lab_entry("10:04"), tail()], [line("10:04", [refused(["off", "trend"])])], rows)
    put(data, days[2], [lab_entry("10:04"), tail()], [line("10:04", [qd_signal()])], rows)
    assert job_main(argv(data, out, repo_root, days[0]), now=NOW) == 0
    assert job_main(argv(data, out, repo_root, days[1]), now=NOW) == 1
    assert job_main(argv(data, out, repo_root, days[2]), now=NOW) == 0
    doc = json.loads((out / "rehearsal" / "options_clone" / "2026-12-23.json").read_text())
    assert doc["streak"] == {"sessions": 1, "matched_entries": 1} and doc["failed_sessions"] == 1


def test_the_command_scores_an_insufficient_session_and_skips_a_half_day(tmp_path: Path, repo_root: Path) -> None:
    data, out = tmp_path / "in", tmp_path / "out"
    put(data, DAY, [line("10:04", [])], [], journal())
    assert job_main(argv(data, out, repo_root), now=NOW) == 3
    doc = json.loads((out / "rehearsal" / "options_clone" / "2026-12-21.json").read_text())
    assert (doc["verdict"], doc["insufficient"]) == ("insufficient", "lab_short")
    half = dt.date(2026, 12, 24)
    put(data, half, [tail()], [], journal(half, half_day=True))
    assert job_main(argv(data, out, repo_root, half), now=NOW) == 0
    assert not (out / "rehearsal" / "options_clone" / "2026-12-24.json").exists()


def test_the_command_refuses_a_day_before_the_first_session(tmp_path: Path, repo_root: Path) -> None:
    data, out = tmp_path / "in", tmp_path / "out"
    early = dt.date(2026, 12, 18)
    put(data, early, [tail()], [], journal(early))
    assert job_main(argv(data, out, repo_root, early), now=NOW) == 2


def test_an_unreadable_lab_line_is_insufficient_not_a_crash(tmp_path: Path, repo_root: Path) -> None:
    data, out = tmp_path / "in", tmp_path / "out"
    base = put(data, DAY, [tail()], [], journal())
    (base / "lab.jsonl").write_text("{not json\n" + json.dumps(tail()) + "\n")
    assert job_main(argv(data, out, repo_root), now=NOW) == 3
    doc = json.loads((out / "rehearsal" / "options_clone" / "2026-12-21.json").read_text())
    assert doc["insufficient"] == "lab_shape"


def test_inputs_are_never_edited(tmp_path: Path, repo_root: Path) -> None:
    data, out = tmp_path / "in", tmp_path / "out"
    lab = [lab_entry("10:04"), tail()]
    base = put(data, DAY, deepcopy(lab), [line("10:04", [qd_signal()])], journal())
    before = {p.name: p.read_bytes() for p in base.iterdir()}
    job_main(argv(data, out, repo_root), now=NOW)
    assert {p.name: p.read_bytes() for p in base.iterdir()} == before
