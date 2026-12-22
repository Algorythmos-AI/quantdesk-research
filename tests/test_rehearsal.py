"""QD-EXP-0003, the disarmed rehearsal: the converter of both desks' decision lines, the session verdict, the streak and
the `rehearsal` command. The QuantDesk lines below have the shape the clone's own `decide_bar` and `Runner.blocks`
(at 9dd5ab9) write for a gateway that is not armed; names, setups and levels are placeholders."""

from __future__ import annotations

import dataclasses
import datetime as dt
import json
import re
import shutil
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest

from quantdesk_research.jobs.cli import main as job_main
from quantdesk_research.rehearsal import (
    CalendarError,
    CalendarGap,
    Figures,
    Insufficient,
    RecordError,
    clone_keys,
    disarmed_breach,
    execution_armed,
    explanation,
    figures,
    is_quantdesk_entry,
    key_explanation,
    lab_entries,
    read_calendar,
    score_session,
    session_facts,
    streak,
    union,
    would_be,
    write_rehearsal,
)

NOW = dt.datetime(2026, 12, 21, 23, 30, tzinfo=dt.UTC)
DAY = dt.date(2026, 12, 21)
FIRST = dt.date(2026, 12, 21)
FIG = Figures(FIRST, 5, 5, 3, 20, True, None, None)
CLOSED_DAYS = {dt.date(2026, 12, 25), dt.date(2027, 1, 1)}
HALF_DAYS = {dt.date(2026, 12, 24)}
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


def calendar_doc(end: dt.date, start: dt.date = FIRST, **over: Any) -> dict[str, Any]:
    """market-data's /calendar body for [start, end] (calendar_source.py view(), service.py calendar_view())."""
    rows: list[dict[str, Any]] = []
    d = start
    while d <= end:
        if d.weekday() < 5 and d not in CLOSED_DAYS:
            close = "13:00" if d in HALF_DAYS else "16:00"
            rows.append(
                {
                    "date": d.isoformat(),
                    "open": f"{d}T09:30:00-05:00",
                    "close": f"{d}T{close}:00-05:00",
                    "half_day": d in HALF_DAYS,
                }
            )
        d += dt.timedelta(days=1)
    doc: dict[str, Any] = {
        "covers": {"start": "2026-01-02", "end": "2027-12-31"},
        "fetched_at": "2026-12-21T21:00:00+00:00",
        "sessions": rows,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "age_s": 3.0,
        "quality": {"ok": True, "codes": []},
    }
    doc.update(over)
    return doc


def nonblank(path: Path) -> int:
    return sum(1 for ln in path.read_text().splitlines() if ln.strip())


def put(
    data: Path,
    day: dt.date,
    lab: list[Any] | None,
    clone: list[Any] | None,
    jrows: list[Any] | None,
    control: list[Any] | None = None,
    *,
    calendar: dict[str, Any] | None = None,
    lab_name: str | None = None,
    no_paper: bool = False,
    manifest: dict[str, Any] | None = None,
) -> Path:
    """The staging qd-rehearsal does on the host: the inputs, the calendar, and the manifest with their counts."""
    base = data / "rehearsal" / "options_clone" / day.isoformat()
    base.mkdir(parents=True, exist_ok=True)
    if lab is not None:
        write_jsonl(base / "lab.jsonl", lab)
    if clone is not None:
        write_jsonl(base / "clone-decisions.jsonl", clone)
    if jrows is not None:
        write_jsonl(base / "clone-journal.jsonl", jrows)
    write_jsonl(base / "execution-control.jsonl", control or [])
    # each evening stages only the window market-data holds: ten days back to a week ahead
    cal = calendar if calendar is not None else calendar_doc(day + dt.timedelta(days=7), day - dt.timedelta(days=10))
    (base / "calendar.json").write_text(json.dumps(cal) + "\n")
    counts = {p.name: nonblank(p) for p in sorted(base.iterdir()) if p.name != "manifest.json"}
    doc: dict[str, Any] = {"day": day.isoformat(), "counts": counts}
    if no_paper:
        doc["lab"] = {"missing": True, "by": "owner", "at": "2026-12-21T23:00:00Z"}
    elif lab is not None:
        doc["lab"] = {"name": lab_name or f"{day.isoformat()}.jsonl"}
    doc.update(manifest or {})
    (base / "manifest.json").write_text(json.dumps(doc) + "\n")
    return base


def accepted(tmp_path: Path, repo_root: Path, status: str = "ACCEPTED", **front: str) -> Path:
    """A copy of the registry with QD-EXP-0003 accepted by the owner and not superseded, whatever the real record says
    (the real record is never edited here)."""
    root = tmp_path / "root"
    if not root.exists():
        shutil.copytree(repo_root / "registry", root / "registry")
        front = {"superseded_by": "null", "superseded_from": "null", **front}
    p = root / "registry" / "records" / "experiments" / "QD-EXP-0003.md"
    text = re.sub(r"^status: \w+$", f"status: {status}", p.read_text(), count=1, flags=re.M)
    for k, v in front.items():
        text, n = re.subn(rf"^{k}: .*$", f"{k}: {v}", text, count=1, flags=re.M)
        assert n == 1, k
    p.write_text(text)
    return root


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
    # an empty bar: the clone's decide_bar writes "" only with no bars, and its runner never decides a name with no
    # bars (runner.py, the loop of `decide`), so such a line is not written; were one there, it is refused, not skipped
    for bad in ([{"bar": "10:04"}], [line("10:04", [qd_signal()]) | {"bar": None}], [7], [line("", [])]):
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


# ---------------------------------------------------------------- the staged calendar
def test_the_calendar_decides_full_sessions_half_days_and_closed_days() -> None:
    cal = read_calendar(calendar_doc(dt.date(2027, 1, 12)), dt.date(2027, 1, 5))
    assert cal.full_sessions(FIRST, dt.date(2026, 12, 31)) == [
        dt.date(2026, 12, d) for d in (21, 22, 23, 28, 29, 30, 31)
    ]
    assert (cal.kind(dt.date(2026, 12, 24)), cal.kind(dt.date(2026, 12, 25)), cal.kind(DAY)) == (
        "half",
        "closed",
        "full",
    )
    assert cal.kind(dt.date(2026, 12, 26)) == "closed"  # a weekend day has no row


@pytest.mark.parametrize(
    "bad",
    [
        calendar_doc(dt.date(2027, 1, 5)),  # no row after the scored day: a calendar cut short is not read
        calendar_doc(dt.date(2027, 1, 12), quality={"ok": False, "codes": ["CALENDAR_STALE"]}),
        calendar_doc(dt.date(2027, 1, 12), covers={"start": "2026-12-22", "end": "2027-12-31"}),
        calendar_doc(dt.date(2027, 1, 12), covers={"start": "2026-01-02", "end": "2027-01-04"}),
        calendar_doc(dt.date(2027, 1, 12)) | {"start": "2027-01-06"},  # starts after the scored day
        calendar_doc(dt.date(2027, 1, 12), sessions=[{"date": "2026-12-21", "half_day": "no"}]),
        calendar_doc(dt.date(2027, 1, 12), sessions=[{"date": "21-12-2026", "half_day": False}]),
        calendar_doc(dt.date(2027, 1, 12), sessions="x"),
        [],
    ],
)
def test_a_calendar_that_cannot_be_trusted_is_refused(bad: Any) -> None:
    with pytest.raises(CalendarError):
        read_calendar(bad, dt.date(2027, 1, 5))


def window(day: dt.date) -> Any:
    return read_calendar(calendar_doc(day + dt.timedelta(days=7), day - dt.timedelta(days=10)), day)


def test_the_union_of_the_evenings_windows_decides_the_span() -> None:
    cals = [window(dt.date(2026, 12, 21)), window(dt.date(2026, 12, 31)), window(dt.date(2027, 1, 8))]
    u = union(cals, FIRST, dt.date(2027, 1, 8))
    assert u.full_sessions(FIRST, dt.date(2027, 1, 8))[:7] == [
        dt.date(2026, 12, d) for d in (21, 22, 23, 28, 29, 30, 31)
    ]
    assert u.kind(dt.date(2027, 1, 1)) == "closed" and u.kind(dt.date(2026, 12, 24)) == "half"
    with pytest.raises(CalendarGap) as e:  # nothing covers 29 December to 1 January
        union([window(dt.date(2026, 12, 21)), window(dt.date(2027, 1, 12))], FIRST, dt.date(2027, 1, 12))
    assert e.value.day == dt.date(2026, 12, 29)
    other = calendar_doc(dt.date(2027, 1, 7), dt.date(2026, 12, 21))
    other["sessions"] = [r for r in other["sessions"] if r["date"] != "2026-12-30"]  # calls 30 December closed
    with pytest.raises(CalendarError) as c:
        union(
            [window(dt.date(2026, 12, 31)), read_calendar(other, dt.date(2026, 12, 31))], FIRST, dt.date(2026, 12, 31)
        )
    assert not isinstance(c.value, CalendarGap)


def test_a_result_is_written_whole_once_and_never_replaced(tmp_path: Path) -> None:
    p = tmp_path / "r" / "2026-12-21.json"
    write_rehearsal(p, {"a": 1})
    with pytest.raises(FileExistsError):
        write_rehearsal(p, {"a": 2})
    assert json.loads(p.read_text()) == {"a": 1}
    assert sorted(x.name for x in p.parent.iterdir()) == ["2026-12-21.json"]  # no temporary file left


# ---------------------------------------------------------------- the record's figures
def meta(**over: Any) -> dict[str, Any]:
    m: dict[str, Any] = {
        "first_session": "2026-12-21",
        "consecutive_sessions": 5,
        "min_matched_entries": 5,
        "fail_after_failed_sessions": 3,
        "fail_after_full_sessions": 20,
        "explain_with_decision_changes": True,
        "superseded_by": None,
        "superseded_from": None,
    }
    m.update(over)
    return m


def test_the_figures_are_the_record_s_and_only_an_accepted_record_runs() -> None:
    assert figures(meta(), "ACCEPTED") == FIG
    got = figures(meta(superseded_by="QD-EXP-0009", superseded_from=dt.date(2026, 12, 23)), "ACCEPTED")
    assert (got.superseded_by, got.superseded_from) == ("QD-EXP-0009", dt.date(2026, 12, 23))
    for status in ("PROPOSED", "CLOSED"):
        with pytest.raises(RecordError) as e:
            figures(meta(), status)
        assert e.value.code == "not_accepted"


@pytest.mark.parametrize(
    "over",
    [
        {"consecutive_sessions": "5"},
        {"min_matched_entries": True},
        {"fail_after_failed_sessions": 0},
        {"fail_after_full_sessions": None},
        {"explain_with_decision_changes": "yes"},
        {"first_session": "21-12-2026"},
        {"superseded_by": "QD-EXP-0009"},  # one without the other
        {"superseded_from": "2026-12-23"},
        {"superseded_by": "paper", "superseded_from": "2026-12-23"},
    ],
)
def test_figures_that_are_missing_or_mistyped_refuse(over: dict[str, Any]) -> None:
    with pytest.raises(RecordError) as e:
        figures(meta(**over), "ACCEPTED")
    assert e.value.code == "figures"
    with pytest.raises(RecordError):
        figures({k: v for k, v in meta().items() if k != "min_matched_entries"}, "ACCEPTED")


def test_the_real_record_carries_the_figures_the_scorer_is_tested_with(repo_root: Path) -> None:
    from quantdesk_research.registry import load_records

    records, _ = load_records(repo_root)
    rec = next(r for r in records if r.id == "QD-EXP-0003")
    # the owner's figures as accepted; the superseding record and its first session are his to write, with QD-EXP-0004
    got = figures(rec.meta, "ACCEPTED")
    assert (got.superseded_by, got.superseded_from) in ((None, None), ("QD-EXP-0004", dt.date(2026, 12, 23)))
    assert dataclasses.replace(got, superseded_by=None, superseded_from=None) == FIG


# ---------------------------------------------------------------- the session verdict
def score(
    lab: list[Any] | None, clone: list[Any] | None, jrows: list[Any] | None = None, control: list[Any] | None = None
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
        (None, [], None, "lab_missing"),  # the owner recorded that the paper desk's file does not exist
        ([tail()], [], journal(half_day=True), "calendar_disagrees"),  # the calendar says a full session
        (
            [tail()],
            [],
            [{"ts": f"{DAY}T14:00:00+00:00", "event": "no_session", "session": "2026-12-21"}],
            "calendar_disagrees",
        ),
    ],
)
def test_insufficient_sessions_name_why(
    lab: list[Any] | None, clone: list[Any] | None, jrows: list[Any] | None, code: str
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
    got = streak(days, results, FIG)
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
    days = read_calendar(calendar_doc(dt.date(2027, 2, 9)), dt.date(2027, 2, 1)).full_sessions(
        FIRST, dt.date(2027, 2, 1)
    )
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


def test_struck_figures_change_the_rule_not_the_count() -> None:
    days = [dt.date(2026, 12, d) for d in (21, 22, 23, 28, 29)]
    other = Figures(FIRST, 2, 1, 1, 3, True, None, None)
    assert streak(days[:2], dict.fromkeys(days[:2], ("pass", 1)), other).state == "passed"
    assert streak(days[:1], {days[0]: ("fail", 0)}, other).state == "failed"


# ---------------------------------------------------------------- the command
def argv(data: Path, out: Path, root: Path, day: dt.date = DAY) -> list[str]:
    return ["--data", str(data), "--out", str(out), "--root", str(root), "rehearsal", "--date", day.isoformat()]


def result(out: Path, day: dt.date) -> dict[str, Any]:
    doc = json.loads((out / "rehearsal" / "options_clone" / f"{day.isoformat()}.json").read_text())
    assert isinstance(doc, dict)
    return doc


def test_the_command_writes_drift_inputs_the_drift_report_and_the_session_result(
    tmp_path: Path, repo_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, data, out = accepted(tmp_path, repo_root), tmp_path / "in", tmp_path / "out"
    put(data, DAY, [lab_entry("10:04"), tail()], [line("10:04", [qd_signal()])], journal())
    assert job_main(argv(data, out, root), now=NOW) == 0
    live = data / "decisions" / "live" / "options_clone" / "2026-12-21.jsonl"
    paper = data / "decisions" / "paper" / "options_clone" / "2026-12-21.jsonl"
    assert live.is_file() and paper.is_file()
    drift = json.loads((out / "drift" / "options_clone" / "2026-12-21.json").read_text())
    assert drift["days"][0]["identical"] == 1 and drift["days"][0]["unexplained"] == 0
    doc = result(out, DAY)
    assert doc["verdict"] == "pass" and doc["experiment"] == "QD-EXP-0003"
    assert doc["streak"] == {"sessions": 1, "matched_entries": 1} and doc["experiment_state"] == "running"
    assert (doc["failed_sessions"], doc["full_sessions"], doc["whole_day_codes"]) == (0, 1, [])
    text = json.dumps(doc) + (out / "drift" / "options_clone" / "2026-12-21.json").read_text() + capsys.readouterr().out
    assert "AAA" not in text and "s1" not in text and "100.0" not in text  # counts and codes only
    # a result is written once
    assert job_main(argv(data, out, root), now=NOW) == 2


def test_the_command_refuses_unless_the_owner_accepted_the_record(
    tmp_path: Path, repo_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data, out = tmp_path / "in", tmp_path / "out"
    put(data, DAY, [lab_entry("10:04"), tail()], [line("10:04", [qd_signal()])], journal())
    assert job_main(argv(data, out, accepted(tmp_path, repo_root, "PROPOSED")), now=NOW) == 2
    assert "ACCEPTED" in capsys.readouterr().err
    assert job_main(argv(data, out, accepted(tmp_path, repo_root, "CLOSED")), now=NOW) == 2
    assert job_main(argv(data, out, accepted(tmp_path, repo_root, min_matched_entries="five")), now=NOW) == 2
    assert not (out / "rehearsal").exists()
    assert job_main(argv(data, out, repo_root), now=NOW) == 0  # the real record: the owner accepted it on 2026-12-20
    assert (out / "rehearsal").exists()


def test_a_struck_departure_explains_nothing(tmp_path: Path, repo_root: Path) -> None:
    root = accepted(tmp_path, repo_root, explain_with_decision_changes="false")
    data, out = tmp_path / "in", tmp_path / "out"
    put(data, DAY, [lab_entry("10:04"), tail()], [line("10:04", [refused(["off", "expiry-day"])])], journal())
    assert job_main(argv(data, out, root), now=NOW) == 1
    doc = result(out, DAY)
    assert (doc["explained"], doc["unexplained"]) == (0, 1)
    drift = json.loads((out / "drift" / "options_clone" / "2026-12-21.json").read_text())
    assert drift["days"][0]["unexplained"] == 1


PAGE_LOST_RECORD = """---
id: QD-DEC-0004
title: A lost critical page turns the options clone's entries off for the day
status: {status}
date: '2026-12-19'
decision_changes:
- code: page_lost_fail_closed
  heading: A lost critical page stops entries
  definition: Entries off for the day after a priority-5 page is lost; exits go on.
  reference: QD-DEC-0001 registers no page code.
---

## A lost critical page stops entries

Text.
"""


def with_page_lost(root: Path, status: str) -> Path:
    """The registry copy with QD-DEC-0004 at `status` (the real record when the copy holds it)."""
    p = root / "registry" / "records" / "decisions" / "QD-DEC-0004.md"
    text = p.read_text() if p.exists() else PAGE_LOST_RECORD
    p.write_text(re.sub(r"^status: \S+$", f"status: {status}", text, count=1, flags=re.M))
    return root


def page_lost_signal() -> dict[str, Any]:
    return refused(["off"], why={"codes": ["not-armed", "pages-lost"]})


def test_a_lost_page_is_explained_only_by_its_registered_code() -> None:
    assert explanation(page_lost_signal(), {"page_lost_fail_closed": "h"}) == ["page_lost_fail_closed"]
    assert explanation(page_lost_signal(), {"journal_fail_closed": "h"}) is None
    both = refused(["off"], why={"codes": ["journal", "pages-lost"]})
    assert explanation(both, {"page_lost_fail_closed": "h"}) is None  # every code must be registered


@pytest.mark.parametrize(
    ("status", "switch", "code", "explained"),
    [("PROPOSED", "true", 1, 0), ("ACCEPTED", "true", 0, 1), ("ACCEPTED", "false", 0, 1)],
)
def test_a_skipped_entry_on_a_lost_page_counts_only_once_qd_dec_0004_is_accepted(
    tmp_path: Path, repo_root: Path, status: str, switch: str, code: int, explained: int
) -> None:
    root = with_page_lost(accepted(tmp_path, repo_root, explain_with_decision_changes=switch), status)
    data, out = tmp_path / "in", tmp_path / "out"
    put(data, DAY, [lab_entry("10:04"), tail()], [line("10:04", [page_lost_signal()])], journal())
    assert job_main(argv(data, out, root), now=NOW) == code
    doc = result(out, DAY)
    assert (doc["explained"], doc["unexplained"]) == (explained, 1 - explained)


def test_only_qd_dec_0004_s_own_list_can_explain_a_lost_page(tmp_path: Path, repo_root: Path) -> None:
    """Accepting QD-DEC-0004 without the code explains nothing, and another record listing the code explains nothing."""
    root = with_page_lost(accepted(tmp_path, repo_root), "ACCEPTED")
    p = root / "registry" / "records" / "decisions" / "QD-DEC-0004.md"
    p.write_text(p.read_text().replace("code: page_lost_fail_closed", "code: page_lost_other"))
    dec1 = root / "registry" / "records" / "decisions" / "QD-DEC-0001.md"
    text = dec1.read_text()
    dec1.write_text(
        text.replace(
            "decision_changes:\n",
            "decision_changes:\n- code: page_lost_fail_closed\n  heading: A lost critical page stops entries\n"
            "  definition: x\n  reference: x\n",
            1,
        ).replace("## Decision changes\n", "## Decision changes\n\n## A lost critical page stops entries\n", 1)
    )
    data, out = tmp_path / "in", tmp_path / "out"
    put(data, DAY, [lab_entry("10:04"), tail()], [line("10:04", [page_lost_signal()])], journal())
    assert job_main(argv(data, out, root), now=NOW) == 1
    assert (result(out, DAY)["explained"], result(out, DAY)["unexplained"]) == (0, 1)


# ---------------------------------------------------------------- late evenings and the owner's calendar records
def md_window(day: dt.date, run: dt.date) -> dict[str, Any]:
    """What qd-rehearsal asks market-data for on the evening of `run`: from max(day - 10, run - 9) to day + 7 (UTC
    today - 9 always lies inside market-data's coverage, which starts at the UTC date of its last refresh - 10), to a
    week after the later of the two."""
    start = max(day - dt.timedelta(days=10), run - dt.timedelta(days=9))
    return calendar_doc(max(day, start) + dt.timedelta(days=7), start)


def put_owner(data: Path, day: dt.date, mode: str, calendar: dict[str, Any] | None = None) -> Path:
    """The staging of `qd-rehearsal --calendar-<mode> <day>`: the manifest, and for a conflict the fresh calendar."""
    base = data / "rehearsal" / "options_clone" / day.isoformat()
    if base.exists():
        shutil.rmtree(base)
    base.mkdir(parents=True)
    counts: dict[str, int] = {}
    if calendar is not None:
        (base / "calendar.json").write_text(json.dumps(calendar) + "\n")
        counts["calendar.json"] = 1
    doc = {
        "day": day.isoformat(),
        "counts": counts,
        "calendar": {mode: True, "by": "owner", "at": "2027-01-02T23:00:00Z"},
    }
    (base / "manifest.json").write_text(json.dumps(doc) + "\n")
    return base


def matched_day(data: Path, d: dt.date, calendar: dict[str, Any]) -> None:
    put(data, d, [lab_entry("10:04"), tail()], [line("10:04", [qd_signal()])], journal(d), calendar=calendar)


@pytest.mark.parametrize("late", [0, 1, 6, 12])
def test_an_evening_run_late_is_scored_from_the_archive(tmp_path: Path, repo_root: Path, late: int) -> None:
    """21 and 22 December on time; 23 December run `late` days late, with market-data's real range rule. Up to nine
    days late its own window still holds it; twelve days late it does not, and 22 December's window (to 29 December)
    covers it."""
    root, data, out = accepted(tmp_path, repo_root), tmp_path / "in", tmp_path / "out"
    for d in (dt.date(2026, 12, 21), dt.date(2026, 12, 22)):
        matched_day(data, d, md_window(d, d))
        assert job_main(argv(data, out, root, d), now=NOW) == 0
    d = dt.date(2026, 12, 23)
    cal = md_window(d, d + dt.timedelta(days=late))
    assert (dt.date.fromisoformat(cal["start"]) > d) == (late == 12)
    matched_day(data, d, cal)
    assert job_main(argv(data, out, root, d), now=NOW) == 0
    assert result(out, d)["streak"]["sessions"] == 3


def test_a_day_no_window_covers_is_recorded_unavailable_by_the_owner_and_the_experiment_moves_on(
    tmp_path: Path, repo_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """21 December on time (its window reaches 28 December); nothing else run until 12 January, when market-data
    holds only from 3 January: 22, 23 and 28 December are covered by 21 December's window and scored; 29 December is
    covered by none, refused and named; the owner records it unavailable; the next refusal names 30 December."""
    root, data, out = accepted(tmp_path, repo_root), tmp_path / "in", tmp_path / "out"
    matched_day(data, DAY, md_window(DAY, DAY))
    assert job_main(argv(data, out, root), now=NOW) == 0
    run = dt.date(2027, 1, 12)
    for d in (dt.date(2026, 12, 22), dt.date(2026, 12, 23), dt.date(2026, 12, 28)):
        matched_day(data, d, md_window(d, run))
        assert job_main(argv(data, out, root, d), now=NOW) == 0, d
    gap = dt.date(2026, 12, 29)
    matched_day(data, gap, md_window(gap, run))
    capsys.readouterr()
    assert job_main(argv(data, out, root, gap), now=NOW) == 2
    assert "2026-12-29" in capsys.readouterr().err
    put_owner(data, gap, "unavailable")
    assert job_main(argv(data, out, root, gap), now=NOW) == 3
    doc = result(out, gap)
    assert (doc["verdict"], doc["insufficient"], doc["streak"]["sessions"]) == (
        "insufficient",
        "calendar_unavailable",
        0,
    )
    marker = out / "rehearsal" / "options_clone" / "calendars" / "unavailable" / "2026-12-29.json"
    assert json.loads(marker.read_text())["by"] == "owner"
    nxt = dt.date(2026, 12, 30)
    matched_day(data, nxt, md_window(nxt, run))
    capsys.readouterr()
    assert job_main(argv(data, out, root, nxt), now=NOW) == 2
    assert "2026-12-30" in capsys.readouterr().err


def test_the_owner_s_unavailable_record_is_refused_when_a_window_covers_the_day_or_it_is_a_weekend(
    tmp_path: Path, repo_root: Path
) -> None:
    root, data, out = accepted(tmp_path, repo_root), tmp_path / "in", tmp_path / "out"
    matched_day(data, DAY, md_window(DAY, DAY))
    assert job_main(argv(data, out, root), now=NOW) == 0
    d = dt.date(2026, 12, 22)  # 21 December's window reaches 28 December
    put_owner(data, d, "unavailable")
    assert job_main(argv(data, out, root, d), now=NOW) == 2
    sat = dt.date(2027, 1, 9)
    put_owner(data, sat, "unavailable")
    assert job_main(argv(data, out, root, sat), now=NOW) == 2
    assert not (out / "rehearsal" / "options_clone" / "calendars" / "unavailable").exists()


def test_a_closure_on_22_december_with_the_owner_back_on_5_january_does_not_stall(
    tmp_path: Path, repo_root: Path
) -> None:
    """21 December scored; an unscheduled closure on 22 December is announced afterwards; nothing more is run until 5
    January, when market-data holds only from 27 December. The archive still calls 22 December a full session: it is
    staged though the clone never ended it, scored insufficient (the clone's journal disagrees), and 23 December
    scores."""
    root, data, out = accepted(tmp_path, repo_root), tmp_path / "in", tmp_path / "out"
    matched_day(data, DAY, md_window(DAY, DAY))
    assert job_main(argv(data, out, root), now=NOW) == 0
    run = dt.date(2027, 1, 5)
    d23 = dt.date(2026, 12, 23)
    matched_day(data, d23, md_window(d23, run))
    assert job_main(argv(data, out, root, d23), now=NOW) == 4  # 22 December first
    d22 = dt.date(2026, 12, 22)
    put(data, d22, [tail()], None, journal(d22, end=False, no_session={}), calendar=md_window(d22, run))
    assert job_main(argv(data, out, root, d22), now=NOW) == 3
    assert result(out, d22)["insufficient"] in ("calendar_disagrees", "clone_not_ended")
    assert job_main(argv(data, out, root, d23), now=NOW) == 0


def test_a_dispute_inside_the_archive_is_set_aside_by_the_owner_and_the_experiment_moves_on(
    tmp_path: Path, repo_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """21 December's window calls 24 December a half day; 22 and 23 December's windows, fetched after a change, call
    it closed; each evening succeeded (24 December was not yet in its span). On 5 January (market-data from 27
    December) 28 December is refused: the archive disagrees on 24 December. No fresh window covers it, so no side can
    be chosen: the owner's conflict record moves nothing (the windows still hold 25 December, closed) and records 24
    December insufficient, which settles it; 28 December then scores."""
    root, data, out = accepted(tmp_path, repo_root), tmp_path / "in", tmp_path / "out"
    matched_day(data, DAY, md_window(DAY, DAY))
    assert job_main(argv(data, out, root), now=NOW) == 0

    def closed_24(c: dict[str, Any]) -> dict[str, Any]:
        c["sessions"] = [r for r in c["sessions"] if r["date"] != "2026-12-24"]
        return c

    for d in (dt.date(2026, 12, 22), dt.date(2026, 12, 23)):
        matched_day(data, d, closed_24(md_window(d, d)))
        assert job_main(argv(data, out, root, d), now=NOW) == 0
    run = dt.date(2027, 1, 5)
    d28 = dt.date(2026, 12, 28)
    matched_day(data, d28, md_window(d28, run))
    capsys.readouterr()
    assert job_main(argv(data, out, root, d28), now=NOW) == 4
    assert "2026-12-24" in capsys.readouterr().err
    d24 = dt.date(2026, 12, 24)
    put_owner(data, d24, "conflict", md_window(d24, run))
    assert job_main(argv(data, out, root, d24), now=NOW) == 3
    assert result(out, d24)["insufficient"] == "calendar_conflict"
    arch = out / "rehearsal" / "options_clone" / "calendars"
    assert not (arch / "quarantine").exists() or not any((arch / "quarantine").iterdir())
    matched_day(data, d28, md_window(d28, run))
    assert job_main(argv(data, out, root, d28), now=NOW) == 0
    assert result(out, d28)["full_sessions"] == 5  # 21 to 24 December (24 settled) and 28; 25 December closed


def test_two_archived_windows_disputing_22_december_with_the_owner_back_on_5_january(
    tmp_path: Path, repo_root: Path
) -> None:
    """The lead's case: the archive itself disagrees on 22 December (one window calls it closed), nothing fresh covers
    it on 5 January. The conflict record moves nothing, records 22 December insufficient, and 23 December scores."""
    root, data, out = accepted(tmp_path, repo_root), tmp_path / "in", tmp_path / "out"
    matched_day(data, DAY, md_window(DAY, DAY))
    assert job_main(argv(data, out, root), now=NOW) == 0
    arch = out / "rehearsal" / "options_clone" / "calendars"
    other = md_window(dt.date(2026, 12, 19), dt.date(2026, 12, 19))
    other["sessions"] = [r for r in other["sessions"] if r["date"] != "2026-12-22"]
    (arch / "2026-12-19.json").write_text(json.dumps(other))
    run = dt.date(2027, 1, 5)
    d22, d23 = dt.date(2026, 12, 22), dt.date(2026, 12, 23)
    matched_day(data, d22, md_window(d22, run))
    assert job_main(argv(data, out, root, d22), now=NOW) == 4
    before = sorted(p.name for p in arch.glob("*.json"))
    put_owner(data, d22, "conflict", md_window(d22, run))
    assert job_main(argv(data, out, root, d22), now=NOW) == 3
    assert result(out, d22)["insufficient"] == "calendar_conflict"
    assert sorted(p.name for p in arch.glob("*.json")) == sorted([*before, "2026-12-22.json"])
    matched_day(data, d23, md_window(d23, run))
    assert job_main(argv(data, out, root, d23), now=NOW) == 0


def test_an_unreadable_window_with_the_owner_late_does_not_stall(
    tmp_path: Path, repo_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """21 December's window is damaged and the owner is back on 5 January: the conflict record for 22 December sets it
    aside and, nothing readable covering 22 December, records it insufficient; the next uncovered weekday is then named
    and can be recorded unavailable."""
    root, data, out = accepted(tmp_path, repo_root), tmp_path / "in", tmp_path / "out"
    matched_day(data, DAY, md_window(DAY, DAY))
    assert job_main(argv(data, out, root), now=NOW) == 0
    arch = out / "rehearsal" / "options_clone" / "calendars"
    (arch / "2026-12-21.json").write_text("{not json")
    run = dt.date(2027, 1, 5)
    d22, d23 = dt.date(2026, 12, 22), dt.date(2026, 12, 23)
    put_owner(data, d23, "unavailable")
    assert job_main(argv(data, out, root, d23), now=NOW) == 4  # the archive cannot be read: conflict first
    put_owner(data, d22, "conflict", md_window(d22, run))
    assert job_main(argv(data, out, root, d22), now=NOW) == 3
    assert [p.name.split(".json")[0] for p in (arch / "quarantine").iterdir()] == ["2026-12-21"]
    matched_day(data, dt.date(2026, 12, 28), md_window(dt.date(2026, 12, 28), run))
    capsys.readouterr()
    assert job_main(argv(data, out, root, dt.date(2026, 12, 28)), now=NOW) == 2
    assert "2026-12-23" in capsys.readouterr().err
    put_owner(data, d23, "unavailable")
    assert job_main(argv(data, out, root, d23), now=NOW) == 3


def test_an_evening_whose_inputs_fail_archives_nothing(tmp_path: Path, repo_root: Path) -> None:
    root, data, out = accepted(tmp_path, repo_root), tmp_path / "in", tmp_path / "out"
    matched_day(data, DAY, md_window(DAY, DAY))
    out.mkdir(parents=True)
    (out / "drift").write_text("in the way\n")  # the drift report cannot be written: an error after scoring began
    assert job_main(argv(data, out, root), now=NOW) == 4
    arch = out / "rehearsal" / "options_clone" / "calendars"
    assert not list(arch.glob("*.json"))  # nothing archived; the pending change waits for a result that never came
    (out / "drift").unlink()
    assert job_main(argv(data, out, root), now=NOW) == 0  # the next run drops it, scores, and archives once
    assert [p.name for p in arch.glob("*.json")] == [f"{DAY}.json"]
    assert not (arch / "pending-change").exists()


def test_a_conflict_cut_short_after_its_result_is_finished_by_the_next_run(
    tmp_path: Path, repo_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The conflict record writes its archive change as one pending record, then the result, then applies the change.
    Cut short after the result, the next run applies it; nothing is moved before the result exists."""
    import quantdesk_research.jobs.cli as cli

    root, data, out = accepted(tmp_path, repo_root), tmp_path / "in", tmp_path / "out"
    matched_day(data, DAY, md_window(DAY, DAY))
    assert job_main(argv(data, out, root), now=NOW) == 0
    arch = out / "rehearsal" / "options_clone" / "calendars"
    (arch / "2026-12-21.json").write_text("{not json")
    d2 = dt.date(2026, 12, 22)
    put_owner(data, d2, "conflict", md_window(d2, d2))
    real = cli._settle_pending
    calls: list[int] = []

    def cut(folder: Path, archive: Path) -> None:
        calls.append(1)
        if len(calls) == 2:  # the call after the result: the run dies here
            assert (folder / f"{d2}.json").is_file()
            assert (archive / "2026-12-21.json").exists() and (archive / "pending-change").exists()
            raise SystemExit(9)
        real(folder, archive)

    monkeypatch.setattr(cli, "_settle_pending", cut)
    with pytest.raises(SystemExit):
        job_main(argv(data, out, root, d2), now=NOW)
    monkeypatch.setattr(cli, "_settle_pending", real)
    assert result(out, d2)["insufficient"] == "calendar_conflict"
    d3 = dt.date(2026, 12, 23)
    matched_day(data, d3, md_window(d3, d3))
    assert job_main(argv(data, out, root, d3), now=NOW) == 0
    assert not (arch / "pending-change").exists()
    assert [p.name.split(".json")[0] for p in (arch / "quarantine").iterdir()] == ["2026-12-21"]
    assert (arch / f"{d2}.json").exists()


def test_a_weekday_that_exited_6_with_no_readable_window_is_settled_by_the_conflict_record(
    tmp_path: Path, repo_root: Path
) -> None:
    """24 December (a half day) exited 6 and its window was archived; later every window covering it was set aside.
    On 8 January nothing readable covers it and the fresh window starts after it: the conflict record settles it, with
    nothing to move, where it used to be refused (and the day named as a gap on every evening)."""
    root, data, out = accepted(tmp_path, repo_root), tmp_path / "in", tmp_path / "out"
    for d in (DAY, dt.date(2026, 12, 22), dt.date(2026, 12, 23)):
        matched_day(data, d, md_window(d, d))
        assert job_main(argv(data, out, root, d), now=NOW) == 0
    d24 = dt.date(2026, 12, 24)
    matched_day(data, d24, md_window(d24, d24))
    assert job_main(argv(data, out, root, d24), now=NOW) == 6
    arch = out / "rehearsal" / "options_clone" / "calendars"
    q = arch / "quarantine"
    q.mkdir()
    for p in list(arch.glob("*.json")):
        p.rename(q / f"{p.name}.20270101T000000Z")  # set aside by earlier conflict records
    run = dt.date(2027, 1, 8)
    put_owner(data, d24, "conflict", md_window(d24, run))
    assert job_main(argv(data, out, root, d24), now=NOW) == 3
    assert result(out, d24)["insufficient"] == "calendar_conflict"


def test_a_fresh_window_that_covers_the_disputed_day_decides_it(tmp_path: Path, repo_root: Path) -> None:
    """An unscheduled closure on 22 December: 23 December's evening is refused (the archive calls 22 December full);
    the owner's conflict record for 22 December with a fresh window that covers it keeps the fresh window, sets 21
    December's aside, and 22 December is not a session (exit 6); 23 December then scores."""
    root, data, out = accepted(tmp_path, repo_root), tmp_path / "in", tmp_path / "out"
    matched_day(data, DAY, md_window(DAY, DAY))
    assert job_main(argv(data, out, root), now=NOW) == 0

    def closed_22(c: dict[str, Any]) -> dict[str, Any]:
        c["sessions"] = [r for r in c["sessions"] if r["date"] != "2026-12-22"]
        return c

    d23 = dt.date(2026, 12, 23)
    matched_day(data, d23, closed_22(md_window(d23, d23)))
    assert job_main(argv(data, out, root, d23), now=NOW) == 4
    d22 = dt.date(2026, 12, 22)
    put_owner(data, d22, "conflict", closed_22(md_window(d22, d23)))
    assert job_main(argv(data, out, root, d22), now=NOW) == 6
    arch = out / "rehearsal" / "options_clone" / "calendars"
    assert [p.name.split(".json")[0] for p in (arch / "quarantine").iterdir()] == ["2026-12-21"]
    matched_day(data, d23, closed_22(md_window(d23, d23)))
    assert job_main(argv(data, out, root, d23), now=NOW) == 0


def test_a_corrupt_archived_window_is_set_aside_by_the_owner_s_conflict_record(tmp_path: Path, repo_root: Path) -> None:
    root, data, out = accepted(tmp_path, repo_root), tmp_path / "in", tmp_path / "out"
    matched_day(data, DAY, md_window(DAY, DAY))
    assert job_main(argv(data, out, root), now=NOW) == 0
    arch = out / "rehearsal" / "options_clone" / "calendars"
    (arch / "2026-12-21.json").write_text("{not json")
    d2 = dt.date(2026, 12, 22)
    matched_day(data, d2, md_window(d2, d2))
    assert job_main(argv(data, out, root, d2), now=NOW) == 4
    put_owner(data, d2, "conflict", md_window(d2, d2))
    assert job_main(argv(data, out, root, d2), now=NOW) == 3
    assert len(list((arch / "quarantine").iterdir())) == 1


def test_the_owner_s_conflict_record_is_refused_when_nothing_conflicts(tmp_path: Path, repo_root: Path) -> None:
    root, data, out = accepted(tmp_path, repo_root), tmp_path / "in", tmp_path / "out"
    matched_day(data, DAY, md_window(DAY, DAY))
    assert job_main(argv(data, out, root), now=NOW) == 0
    d2 = dt.date(2026, 12, 22)
    put_owner(data, d2, "conflict", md_window(d2, d2))
    assert job_main(argv(data, out, root, d2), now=NOW) == 2
    assert not (out / "rehearsal" / "options_clone" / f"{d2}.json").exists()
    assert not (out / "rehearsal" / "options_clone" / "calendars" / "quarantine").exists()


def superseding(root: Path, status: str) -> Path:
    p = root / "registry" / "records" / "experiments" / "QD-EXP-0004.md"
    if not p.exists():
        p.write_text(
            "---\nid: QD-EXP-0004\ntitle: Armed paper\nstatus: PROPOSED\ndate: '2026-12-19'\ndecision: QD-DEC-0001\n"
            "hypotheses: []\n---\n\n## Question\n\nq\n\n## Session or sample selection (fixed before any result is "
            "viewed)\n\ns\n\n## Measure and pass criterion (fixed before any result is viewed)\n\nm\n\n## Run record\n\nr\n"
        )
    p.write_text(re.sub(r"^status: \S+$", f"status: {status}", p.read_text(), count=1, flags=re.M))
    return root


@pytest.mark.parametrize(("status", "code"), [(None, 2), ("PROPOSED", 2), ("ACCEPTED", 7)])
def test_supersession_needs_the_superseding_record_accepted(
    tmp_path: Path, repo_root: Path, status: str | None, code: int
) -> None:
    root = accepted(tmp_path, repo_root, superseded_by="QD-EXP-0004", superseded_from='"2026-12-22"')
    if status is None:  # the record QD-EXP-0003 names is not in the registry
        (root / "registry" / "records" / "experiments" / "QD-EXP-0004.md").unlink()
    else:
        superseding(root, status)
    data, out = tmp_path / "in", tmp_path / "out"
    for d in (DAY, dt.date(2026, 12, 22)):
        matched_day(data, d, md_window(d, d))
    assert job_main(argv(data, out, root), now=NOW) == 0
    assert job_main(argv(data, out, root, dt.date(2026, 12, 22)), now=NOW) == code


def test_the_command_fails_loudly_on_missing_inputs_and_writes_nothing(
    tmp_path: Path, repo_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, data, out = accepted(tmp_path, repo_root), tmp_path / "in", tmp_path / "out"
    base = put(data, DAY, [tail()], [], journal())
    for name in ("lab.jsonl", "clone-journal.jsonl", "execution-control.jsonl", "calendar.json", "manifest.json"):
        kept = (base / name).read_bytes()
        (base / name).unlink()
        assert job_main(argv(data, out, root), now=NOW) == 4, name
        assert name in capsys.readouterr().err
        (base / name).write_bytes(kept)
    assert not (out / "rehearsal").exists()


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"counts": {"lab.jsonl": 1}}, "count"),  # a staged file the manifest does not count
        ({"day": "2026-12-22"}, "day"),
        ({"lab": {"name": "2026-12-22.jsonl"}}, "name"),  # the paper desk's file of another day
        ({"lab": {"missing": True, "by": "", "at": "2026-12-21T23:00:00Z"}}, "lab"),
    ],
)
def test_a_manifest_that_does_not_match_the_staged_inputs_is_an_error(
    tmp_path: Path, repo_root: Path, change: dict[str, Any], why: str
) -> None:
    root, data, out = accepted(tmp_path, repo_root), tmp_path / "in", tmp_path / "out"
    put(data, DAY, [lab_entry("10:04"), tail()], [line("10:04", [qd_signal()])], journal(), manifest=change)
    assert job_main(argv(data, out, root), now=NOW) == 4, why
    assert not (out / "rehearsal").exists()


def test_a_count_that_differs_and_an_empty_arm_file_without_its_zero_are_errors(
    tmp_path: Path, repo_root: Path
) -> None:
    root, data, out = accepted(tmp_path, repo_root), tmp_path / "in", tmp_path / "out"
    base = put(data, DAY, [lab_entry("10:04"), tail()], [line("10:04", [qd_signal()])], journal())
    with (base / "lab.jsonl").open("a") as f:
        f.write(json.dumps(tail()) + "\n")
    assert job_main(argv(data, out, root), now=NOW) == 4
    base = put(data, DAY, [lab_entry("10:04"), tail()], [line("10:04", [qd_signal()])], journal())
    m = json.loads((base / "manifest.json").read_text())
    del m["counts"]["execution-control.jsonl"]
    (base / "manifest.json").write_text(json.dumps(m))
    assert job_main(argv(data, out, root), now=NOW) == 4
    put(data, DAY, [lab_entry("10:04"), tail()], [line("10:04", [qd_signal()])], journal())  # counted 0: read
    assert job_main(argv(data, out, root), now=NOW) == 0


def test_an_untrusted_calendar_is_an_error_and_a_day_it_calls_closed_is_not_a_session(
    tmp_path: Path, repo_root: Path
) -> None:
    root, data, out = accepted(tmp_path, repo_root), tmp_path / "in", tmp_path / "out"
    put(data, DAY, [tail()], [], journal(), calendar=calendar_doc(DAY))  # no row after the day
    assert job_main(argv(data, out, root), now=NOW) == 4
    for d in (dt.date(2026, 12, 24), dt.date(2026, 12, 25)):
        put(data, d, [tail()], [], journal(d, half_day=d in HALF_DAYS))
        assert job_main(argv(data, out, root, d), now=NOW) == 6
        assert not (out / "rehearsal" / "options_clone" / f"{d}.json").exists()


def test_one_day_journals_across_the_holidays_still_reach_passed(tmp_path: Path, repo_root: Path) -> None:
    """The audit's case: each evening stages only that day's clone journal; 24 and 25 December are not sessions,
    by the staged calendar, so they neither count toward the 20 nor break the streak."""
    root, data, out = accepted(tmp_path, repo_root), tmp_path / "in", tmp_path / "out"
    days = [dt.date(2026, 12, d) for d in (21, 22, 23, 28, 29)]
    codes = []
    for d in days:
        put(data, d, [lab_entry("10:04"), tail()], [line("10:04", [qd_signal()])], journal(d))
        codes.append(job_main(argv(data, out, root, d), now=NOW))
    assert codes == [0, 0, 0, 0, 0]
    doc = result(out, days[-1])
    assert doc["streak"] == {"sessions": 5, "matched_entries": 5} and doc["experiment_state"] == "passed"
    assert doc["full_sessions"] == 5


def test_results_are_append_only_and_in_order(
    tmp_path: Path, repo_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, data, out = accepted(tmp_path, repo_root), tmp_path / "in", tmp_path / "out"
    d1, d2, d3 = dt.date(2026, 12, 21), dt.date(2026, 12, 22), dt.date(2026, 12, 23)
    for d in (d1, d2, d3):
        put(data, d, [lab_entry("10:04"), tail()], [line("10:04", [qd_signal()])], journal(d))
    assert job_main(argv(data, out, root, d2), now=NOW) == 4  # a gap: 21 December has no result
    assert "2026-12-21" in capsys.readouterr().err
    assert job_main(argv(data, out, root, d1), now=NOW) == 0
    assert job_main(argv(data, out, root, d3), now=NOW) == 4  # 22 December first
    assert job_main(argv(data, out, root, d2), now=NOW) == 0
    assert job_main(argv(data, out, root, d3), now=NOW) == 0
    # an earlier day after a later result: refused, nothing written
    (out / "rehearsal" / "options_clone" / f"{d2}.json").unlink()
    assert job_main(argv(data, out, root, d2), now=NOW) == 2
    # an earlier result that cannot be read is an error, not `insufficient`
    (out / "rehearsal" / "options_clone" / f"{d2}.json").write_text("{not json")
    d4 = dt.date(2026, 12, 28)
    put(data, d4, [lab_entry("10:04"), tail()], [line("10:04", [qd_signal()])], journal(d4))
    assert job_main(argv(data, out, root, d4), now=NOW) == 4


def test_the_exit_code_follows_the_verdict(tmp_path: Path, repo_root: Path) -> None:
    root, data, out = accepted(tmp_path, repo_root), tmp_path / "in", tmp_path / "out"
    days = [dt.date(2026, 12, d) for d in (21, 22, 23)]
    put(data, days[0], [lab_entry("10:04"), tail()], [line("10:04", [qd_signal()])], journal(days[0]))
    put(data, days[1], [lab_entry("10:04"), tail()], [line("10:04", [refused(["off", "trend"])])], journal(days[1]))
    put(data, days[2], [line("10:04", [])], [], journal(days[2]))
    assert [job_main(argv(data, out, root, d), now=NOW) for d in days] == [0, 1, 3]
    assert result(out, days[2])["insufficient"] == "lab_short"
    assert result(out, days[1])["failed_sessions"] == 1


def test_the_owner_s_no_paper_file_record_scores_insufficient(tmp_path: Path, repo_root: Path) -> None:
    root, data, out = accepted(tmp_path, repo_root), tmp_path / "in", tmp_path / "out"
    put(data, DAY, None, [line("10:04", [qd_signal()])], journal(), no_paper=True)
    assert job_main(argv(data, out, root), now=NOW) == 3
    assert result(out, DAY)["insufficient"] == "lab_missing"
    d2 = dt.date(2026, 12, 22)  # a paper-desk file staged as well: the manifest contradicts the inputs
    put(data, d2, [tail()], [], journal(d2), no_paper=True)
    assert job_main(argv(data, out, root, d2), now=NOW) == 4


def test_the_command_scores_nothing_after_the_experiment_ended(tmp_path: Path, repo_root: Path) -> None:
    root, data, out = accepted(tmp_path, repo_root), tmp_path / "in", tmp_path / "out"
    days = [dt.date(2026, 12, d) for d in (21, 22, 23, 28)]
    for d in days:
        put(data, d, [lab_entry("10:04"), tail()], [line("10:04", [refused(["off", "trend"])])], journal(d))
    assert [job_main(argv(data, out, root, d), now=NOW) for d in days[:3]] == [1, 1, 1]
    assert result(out, days[2])["experiment_state"] == "failed"
    assert job_main(argv(data, out, root, days[3]), now=NOW) == 2
    assert not (out / "rehearsal" / "options_clone" / f"{days[3]}.json").exists()


def test_a_superseded_experiment_scores_nothing_from_the_superseding_session(tmp_path: Path, repo_root: Path) -> None:
    root = superseding(
        accepted(tmp_path, repo_root, superseded_by="QD-EXP-0004", superseded_from='"2026-12-23"'), "ACCEPTED"
    )
    data, out = tmp_path / "in", tmp_path / "out"
    for d in (dt.date(2026, 12, 21), dt.date(2026, 12, 22), dt.date(2026, 12, 23)):
        put(data, d, [lab_entry("10:04"), tail()], [line("10:04", [qd_signal()])], journal(d))
    assert job_main(argv(data, out, root, dt.date(2026, 12, 21)), now=NOW) == 0
    assert job_main(argv(data, out, root, dt.date(2026, 12, 22)), now=NOW) == 0
    assert result(out, dt.date(2026, 12, 22))["experiment_state"] == "running"
    assert job_main(argv(data, out, root, dt.date(2026, 12, 23)), now=NOW) == 7  # the closing report, no verdict
    doc = result(out, dt.date(2026, 12, 23))
    assert (doc["verdict"], doc["experiment_state"], doc["full_sessions"]) == ("closed", "closed", 2)
    assert doc["streak"] == {"sessions": 2, "matched_entries": 2}
    d = dt.date(2026, 12, 28)
    put(data, d, [lab_entry("10:04"), tail()], [line("10:04", [qd_signal()])], journal(d))
    assert job_main(argv(data, out, root, d), now=NOW) == 2
    assert not (out / "rehearsal" / "options_clone" / f"{d}.json").exists()


def test_close_only_writes_the_closing_report_and_nothing_else(tmp_path: Path, repo_root: Path) -> None:
    """qd-rehearsal's call on a paper-armed day: `--close-only` writes QD-EXP-0003's closing report on a day from
    `superseded_from` on, and refuses (exit 2, nothing written, nothing archived) on any day before it."""
    root = superseding(
        accepted(tmp_path, repo_root, superseded_by="QD-EXP-0004", superseded_from='"2026-12-23"'), "ACCEPTED"
    )
    data, out = tmp_path / "in", tmp_path / "out"
    for d in (dt.date(2026, 12, 21), dt.date(2026, 12, 22), dt.date(2026, 12, 23)):
        put(data, d, [lab_entry("10:04"), tail()], [line("10:04", [qd_signal()])], journal(d))
    assert job_main(argv(data, out, root, dt.date(2026, 12, 21)), now=NOW) == 0
    early = dt.date(2026, 12, 22)
    assert job_main([*argv(data, out, root, early), "--close-only"], now=NOW) == 2
    assert not (out / "rehearsal" / "options_clone" / f"{early}.json").exists()
    assert not (out / "rehearsal" / "options_clone" / "calendars" / f"{early}.json").exists()
    assert job_main(argv(data, out, root, early), now=NOW) == 0
    d = dt.date(2026, 12, 23)
    assert job_main([*argv(data, out, root, d), "--close-only"], now=NOW) == 7
    assert result(out, d)["experiment_state"] == "closed"
    assert job_main([*argv(data, out, root, d), "--close-only"], now=NOW) == 2  # written once


def test_the_command_refuses_a_day_before_the_first_session(tmp_path: Path, repo_root: Path) -> None:
    root, data, out = accepted(tmp_path, repo_root), tmp_path / "in", tmp_path / "out"
    early = dt.date(2026, 12, 18)
    put(data, early, [tail()], [], journal(early))
    assert job_main(argv(data, out, root, early), now=NOW) == 2


def test_twenty_evenings_each_with_its_own_window_reach_a_decision(tmp_path: Path, repo_root: Path) -> None:
    """The audit's case: market-data holds ten days back, so each evening stages only its own window; the archive
    of those windows decides the full sessions from 21 December, and the 20th full session without a pass ends it."""
    root, data, out = accepted(tmp_path, repo_root), tmp_path / "in", tmp_path / "out"
    days = read_calendar(calendar_doc(dt.date(2027, 2, 9)), dt.date(2027, 2, 1)).full_sessions(
        FIRST, dt.date(2027, 1, 20)
    )
    assert len(days) == 20 and days[-1] == dt.date(2027, 1, 20)
    codes = []
    for d in days:
        put(data, d, [line("10:04", []), tail()], [line("10:04", [qd_signal()])], journal(d))  # no paper entry
        codes.append(job_main(argv(data, out, root, d), now=NOW))
    assert codes == [0] * 20
    assert [result(out, d)["experiment_state"] for d in days[-2:]] == ["running", "failed"]
    assert result(out, days[-1])["full_sessions"] == 20
    archive = out / "rehearsal" / "options_clone" / "calendars"
    assert sorted(p.name for p in archive.iterdir()) == [f"{d}.json" for d in days]


def test_the_calendar_archive_is_append_only_and_a_disagreement_is_an_error(tmp_path: Path, repo_root: Path) -> None:
    """A window that disagrees with the archive on a day with no result yet is an error, and a failing run archives
    nothing: the archive holds only windows of evenings that succeeded."""
    root, data, out = accepted(tmp_path, repo_root), tmp_path / "in", tmp_path / "out"
    put(data, DAY, [lab_entry("10:04"), tail()], [line("10:04", [qd_signal()])], journal())
    assert job_main(argv(data, out, root), now=NOW) == 0
    arch = out / "rehearsal" / "options_clone" / "calendars"
    kept = (arch / f"{DAY}.json").read_bytes()
    d2 = dt.date(2026, 12, 22)
    bad = calendar_doc(d2 + dt.timedelta(days=7), d2 - dt.timedelta(days=9))
    for r in bad["sessions"]:
        if r["date"] == "2026-12-22":
            r["half_day"] = True  # 22 December, not yet scored, a half day here and a full session in the archive
    put(data, d2, [lab_entry("10:04"), tail()], [line("10:04", [qd_signal()])], journal(d2), calendar=bad)
    assert job_main(argv(data, out, root, d2), now=NOW) == 4
    assert not (out / "rehearsal" / "options_clone" / f"{d2}.json").exists()
    assert (arch / f"{DAY}.json").read_bytes() == kept
    assert sorted(p.name for p in arch.glob("*.json")) == [f"{DAY}.json"]  # nothing archived by the failing run


def test_a_refused_evening_archives_nothing(tmp_path: Path, repo_root: Path) -> None:
    root, data, out = accepted(tmp_path, repo_root), tmp_path / "in", tmp_path / "out"
    d2 = dt.date(2026, 12, 22)
    matched_day(data, d2, md_window(d2, d2))
    assert job_main(argv(data, out, root, d2), now=NOW) == 4  # 21 December has no result
    assert not (out / "rehearsal" / "options_clone" / "calendars").exists()


def test_a_scored_day_is_never_judged_again(
    tmp_path: Path, repo_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A later window that says something else of a day that already has a result does not stop later evenings; the
    difference is logged."""
    root, data, out = accepted(tmp_path, repo_root), tmp_path / "in", tmp_path / "out"
    for d in (DAY, dt.date(2026, 12, 22)):
        matched_day(data, d, md_window(d, d))
        assert job_main(argv(data, out, root, d), now=NOW) == 0
    d3 = dt.date(2026, 12, 23)
    c3 = md_window(d3, d3)
    c3["sessions"] = [r for r in c3["sessions"] if r["date"] != "2026-12-22"]
    matched_day(data, d3, c3)
    capsys.readouterr()
    assert job_main(argv(data, out, root, d3), now=NOW) == 0
    assert result(out, d3)["full_sessions"] == 3
    assert "calendar_settled_day_differs" in capsys.readouterr().out


def test_a_day_no_archived_calendar_covers_is_refused_and_named(
    tmp_path: Path, repo_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root, data, out = accepted(tmp_path, repo_root), tmp_path / "in", tmp_path / "out"
    put(data, DAY, [lab_entry("10:04"), tail()], [line("10:04", [qd_signal()])], journal())
    assert job_main(argv(data, out, root), now=NOW) == 0
    late = dt.date(2027, 1, 12)  # its window starts 2 January: 29 December to 1 January was never staged
    put(data, late, [lab_entry("10:04"), tail()], [line("10:04", [qd_signal()])], journal(late))
    capsys.readouterr()
    assert job_main(argv(data, out, root, late), now=NOW) == 2
    assert "2026-12-29" in capsys.readouterr().err


def test_an_unreadable_lab_line_is_insufficient_not_a_crash(tmp_path: Path, repo_root: Path) -> None:
    root, data, out = accepted(tmp_path, repo_root), tmp_path / "in", tmp_path / "out"
    base = put(data, DAY, [tail(), tail()], [], journal())
    (base / "lab.jsonl").write_text("{not json\n" + json.dumps(tail()) + "\n")
    assert job_main(argv(data, out, root), now=NOW) == 3
    assert result(out, DAY)["insufficient"] == "lab_shape"


def test_inputs_are_never_edited(tmp_path: Path, repo_root: Path) -> None:
    root, data, out = accepted(tmp_path, repo_root), tmp_path / "in", tmp_path / "out"
    lab = [lab_entry("10:04"), tail()]
    base = put(data, DAY, deepcopy(lab), [line("10:04", [qd_signal()])], journal())
    before = {p.name: p.read_bytes() for p in base.iterdir()}
    job_main(argv(data, out, root), now=NOW)
    assert {p.name: p.read_bytes() for p in base.iterdir()} == before


def test_the_staging_qd_rehearsal_now_writes_is_read(tmp_path: Path, repo_root: Path) -> None:
    """infra #136's staging: the manifest's `figures` field (QD-EXP-0004 R6), `env` on execution's arm records, and,
    run ten days late, a window market-data still holds that starts at the day itself. QD-EXP-0003 reads it unchanged."""
    root, data, out = accepted(tmp_path, repo_root), tmp_path / "in", tmp_path / "out"
    d = DAY
    arm = {"type": "arm", "env": "paper", "issued_at": "2026-12-18T14:00:00Z", "expires_at": "2026-12-18T21:00:00Z"}
    figures = {"sha256": "a" * 64, "armings": [{"issued_at": arm["issued_at"], "equal": {"max_positions": True}}]}
    put(
        data,
        d,
        [lab_entry("10:04"), tail()],
        [line("10:04", [qd_signal()])],
        journal(d),
        [arm, {"type": "disarm", "ts": "2026-12-18T15:00:00Z"}],
        calendar=calendar_doc(d + dt.timedelta(days=17), d),
        manifest={"figures": figures},
    )
    assert job_main(argv(data, out, root, d), now=NOW) == 0
    assert result(out, d)["verdict"] == "pass"


def test_an_apply_cut_after_its_moves_is_finished_by_the_next_run(
    tmp_path: Path, repo_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The apply is idempotent: cut after the windows are moved and the fresh one archived, before the pending record
    is removed, the next evening applies it again without error and scores."""
    root, data, out = accepted(tmp_path, repo_root), tmp_path / "in", tmp_path / "out"
    matched_day(data, DAY, md_window(DAY, DAY))
    assert job_main(argv(data, out, root), now=NOW) == 0
    arch = out / "rehearsal" / "options_clone" / "calendars"
    (arch / "2026-12-21.json").write_text("{not json")
    d2 = dt.date(2026, 12, 22)
    put_owner(data, d2, "conflict", md_window(d2, d2))
    real_unlink = Path.unlink

    def no_unlink(self: Path, missing_ok: bool = False) -> None:
        if self.name == "pending-change":
            raise SystemExit(9)
        real_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", no_unlink)
    with pytest.raises(SystemExit):
        job_main(argv(data, out, root, d2), now=NOW)
    monkeypatch.setattr(Path, "unlink", real_unlink)
    assert (arch / "pending-change").exists() and (arch / f"{d2}.json").exists()
    d3 = dt.date(2026, 12, 23)
    matched_day(data, d3, md_window(d3, d3))
    assert job_main(argv(data, out, root, d3), now=NOW) == 0
    assert not (arch / "pending-change").exists()
    assert len(list((arch / "quarantine").iterdir())) == 1
