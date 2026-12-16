from __future__ import annotations

import datetime as dt
import json
from decimal import Decimal
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from quantdesk_research.registry import execution_differences, load_records
from quantdesk_research.replay import (
    EngineError,
    ReplayInputError,
    TraceError,
    compare,
    load_session,
    replay_engine,
    run_session,
)
from quantdesk_research.replay.loader import load_reference
from quantdesk_research.replay.protocol import (
    Candidate,
    EntryDecision,
    ExecutionNote,
    Signal,
    TraceData,
)
from tests.builders import DAY, T0, ReferenceEngine, trace, write_session, write_sessions

REGISTERED = {"oto_stop_leg": "OTO entries with a stop leg", "collared_exit": "Collared exits"}


def test_identical_traces_pass() -> None:
    p = compare(trace(), trace(), REGISTERED)
    assert p.identical and p.passed
    assert all(c.identical for c in p.categories.values())


def test_registered_execution_difference_is_counted_and_never_a_failure() -> None:
    cand = trace(notes=(ExecutionNote("k1", "oto_stop_leg"), ExecutionNote("k2", "oto_stop_leg")))
    p = compare(trace(), cand, REGISTERED)
    assert p.passed and p.execution_counts == {"oto_stop_leg": 2} and not p.unregistered_counts


def test_unregistered_execution_code_is_a_failure() -> None:
    p = compare(trace(), trace(notes=(ExecutionNote("k1", "made_up_code"),)), REGISTERED)
    assert p.identical and not p.passed and p.unregistered_counts == {"made_up_code": 1}


def test_a_code_never_excuses_a_decision_field() -> None:
    cand = TraceData(
        "gap_hunter",
        DAY,
        trace().candidates,
        trace().signals,
        (EntryDecision("k1", T0, False, "blocked"), trace().entries[1]),
        (ExecutionNote("k1", "oto_stop_leg"),),
    )
    p = compare(trace(), cand, REGISTERED)
    assert not p.passed and p.categories["entry_decisions"].changed == 1 and p.execution_counts == {"oto_stop_leg": 1}


def test_stop_level_difference_is_a_failure_in_levels_only() -> None:
    t = trace()
    e = t.entries[0]
    moved = EntryDecision(e.key, e.at, e.enter, e.reason, e.side, e.entry_level, Decimal("10.19"), e.target_level)
    p = compare(t, TraceData(t.engine, t.session, t.candidates, t.signals, (moved, t.entries[1])), REGISTERED)
    assert not p.passed and p.level_changes == {"entry": 0, "stop": 1, "target": 0}
    assert p.categories["levels"].changed == 1 and p.categories["entry_decisions"].identical


def test_candidate_rank_change_missing_and_extra() -> None:
    t = trace()
    reranked = TraceData(t.engine, t.session, (Candidate("k1", 2), Candidate("k2", 1)), t.signals, t.entries)
    assert compare(t, reranked, REGISTERED).categories["candidates"].changed == 2
    fewer = TraceData(t.engine, t.session, t.candidates[:1], t.signals, t.entries)
    c = compare(t, fewer, REGISTERED).categories["candidates"]
    assert (c.missing, c.extra) == (1, 0)
    more = TraceData(t.engine, t.session, (*t.candidates, Candidate("k3", 3)), t.signals, t.entries)
    assert compare(t, more, REGISTERED).categories["candidates"].extra == 1


def test_a_name_may_have_two_signals_and_two_entry_decisions_in_one_session() -> None:
    later = T0 + dt.timedelta(minutes=5)
    t = trace()
    two = TraceData(
        t.engine,
        t.session,
        t.candidates,
        (*t.signals, Signal("k1", "gap_up", later)),
        (*t.entries, EntryDecision("k1", later, False, "refused")),
    )
    assert compare(two, two, REGISTERED).passed
    p = compare(two, t, REGISTERED)
    assert p.categories["signals"].missing == 1 and p.categories["entry_decisions"].missing == 1
    dup = TraceData(t.engine, t.session, t.candidates, t.signals, (*t.entries, t.entries[0]))
    with pytest.raises(TraceError):
        compare(t, dup, REGISTERED)


def test_signal_time_change_is_a_difference() -> None:
    t = trace()
    later = TraceData(
        t.engine, t.session, t.candidates, (Signal("k1", "gap_up", T0 + dt.timedelta(minutes=1)),), t.entries
    )
    c = compare(t, later, REGISTERED).categories["signals"]
    assert (c.missing, c.extra) == (1, 1)


def test_duplicate_key_and_wrong_session_are_refused() -> None:
    t = trace()
    dup = TraceData(t.engine, t.session, (Candidate("k1", 1), Candidate("k1", 2)), t.signals, t.entries)
    with pytest.raises(TraceError):
        compare(t, dup, REGISTERED)
    with pytest.raises(TraceError):
        compare(t, trace(DAY + dt.timedelta(days=1)), REGISTERED)


@given(st.lists(st.text(alphabet="abcdef", min_size=1, max_size=4), unique=True, max_size=8), st.data())
def test_a_trace_always_matches_itself_and_losing_a_candidate_fails(keys: list[str], data: st.DataObject) -> None:
    t = TraceData("gap_hunter", DAY, tuple(Candidate(k, i) for i, k in enumerate(keys)))
    assert compare(t, t, REGISTERED).passed
    if keys:
        drop = data.draw(st.integers(0, len(keys) - 1))
        cut = TraceData("gap_hunter", DAY, tuple(c for i, c in enumerate(t.candidates) if i != drop))
        assert not compare(t, cut, REGISTERED).passed


# ---------------------------------------------------------------- loader
def test_loader_reads_a_session(tmp_path: Path) -> None:
    d = write_session(tmp_path)
    s = load_session(d)
    assert s.engine == "gap_hunter" and s.session == DAY and s.feeds == {"stocks": "sip"}
    assert s.bars["K1"][0].c == Decimal("10.55") and s.quotes["K1"][0].ask == Decimal("10.51")
    assert load_reference(d) == trace()


@pytest.mark.parametrize("feed", ["iex", "indicative", "delayed_sip", "SIP "])
def test_pr718_pr720_feed_other_than_sip_is_refused_with_no_fallback(tmp_path: Path, feed: str) -> None:
    d = write_session(tmp_path, feeds={"stocks": feed})
    with pytest.raises(ReplayInputError) as e:
        load_session(d)
    assert e.value.code == "feed_not_allowed"


def test_options_engine_needs_opra(tmp_path: Path) -> None:
    d = write_session(tmp_path, engine="options_clone", feeds={"stocks": "sip"})
    with pytest.raises(ReplayInputError) as e:
        load_session(d)
    assert e.value.code == "feed_not_allowed"
    d2 = write_session(tmp_path / "ok", engine="options_clone", feeds={"stocks": "sip", "options": "opra"})
    assert load_session(d2).feeds["options"] == "opra"


def test_trace_fields_are_typed_strictly(tmp_path: Path) -> None:
    d = write_session(tmp_path)
    doc = json.loads((d / "reference_trace.json").read_text())
    from quantdesk_research.replay.loader import parse_trace

    for patch in ({"enter": "false"}, {"side": "buy"}, {"at": "2026-11-20T14:31:00"}):
        bad = json.loads(json.dumps(doc))
        bad["entries"][0].update(patch)
        with pytest.raises(ReplayInputError):
            parse_trace(bad)
    assert parse_trace(doc) == trace()


def test_edited_file_fails_its_hash(tmp_path: Path) -> None:
    d = write_session(tmp_path)
    (d / "plan.json").write_text('{"names": []}')
    with pytest.raises(ReplayInputError) as e:
        load_session(d)
    assert e.value.code == "file_hash_mismatch"


def test_unlisted_file_is_refused(tmp_path: Path) -> None:
    d = write_session(tmp_path)
    (d / "bars" / "EXTRA.jsonl").write_text("")
    with pytest.raises(ReplayInputError) as e:
        load_session(d)
    assert e.value.code == "unlisted_file"


def test_pr725_a_quote_dated_outside_its_session_fails_closed(tmp_path: Path) -> None:
    d = write_session(tmp_path, bar_time="2026-11-21T14:31:00+00:00")
    with pytest.raises(ReplayInputError) as e:
        load_session(d)
    assert e.value.code == "outside_session"


def test_naive_timestamp_is_refused(tmp_path: Path) -> None:
    d = write_session(tmp_path, bar_time="2026-11-20T14:31:00")
    with pytest.raises(ReplayInputError) as e:
        load_session(d)
    assert e.value.code == "naive_timestamp"


def test_manifest_must_name_its_own_directory(tmp_path: Path) -> None:
    d = write_session(tmp_path)
    m = json.loads((d / "manifest.json").read_text())
    m["session"] = "2026-11-19"
    (d / "manifest.json").write_text(json.dumps(m))
    with pytest.raises(ReplayInputError) as e:
        load_session(d)
    assert e.value.code == "session_mismatch"


# ---------------------------------------------------------------- harness
def test_harness_passes_an_engine_that_matches_and_counts_sessions(tmp_path: Path) -> None:
    for n in range(20, 22):
        write_session(tmp_path, dt.date(2026, 11, n))
    r = replay_engine(tmp_path, "gap_hunter", ReferenceEngine(), REGISTERED, required_sessions=2)
    # every session passes, but two are not the pre-registered 20: never a pass, whatever the caller asks for
    assert all(s.passed for s in r.sessions) and len(r.sessions) == 2 and r.verdict == "insufficient"


def test_fewer_sessions_than_required_is_insufficient_not_a_pass(tmp_path: Path) -> None:
    write_session(tmp_path)
    r = replay_engine(tmp_path, "gap_hunter", ReferenceEngine(), REGISTERED)
    assert r.verdict == "insufficient"


def test_harness_fails_on_a_stop_level_change_and_on_an_unregistered_code(tmp_path: Path) -> None:
    write_sessions(tmp_path)
    assert replay_engine(tmp_path, "gap_hunter", ReferenceEngine("stop"), REGISTERED).verdict == "fail"
    assert replay_engine(tmp_path, "gap_hunter", ReferenceEngine("unregistered"), REGISTERED).verdict == "fail"
    noted = replay_engine(tmp_path, "gap_hunter", ReferenceEngine("note"), REGISTERED)
    assert all(s.passed for s in noted.sessions) and noted.verdict == "pass"  # 20 of 20, a registered note only


def test_fewer_sessions_than_required_is_insufficient_even_when_a_session_failed(tmp_path: Path) -> None:
    """QD-EXP-0002 rule 4: fewer than 20 sessions is reported as insufficient, whatever any of them showed."""
    write_session(tmp_path)
    r = replay_engine(tmp_path, "gap_hunter", ReferenceEngine("stop"), REGISTERED)
    assert not r.sessions[0].passed and r.verdict == "insufficient"


def test_a_decision_function_that_is_not_pure_is_refused(tmp_path: Path) -> None:
    d = write_session(tmp_path)
    with pytest.raises(EngineError):
        run_session(ReferenceEngine(flip=True), load_session(d), REGISTERED, d)


def test_a_trace_for_another_session_is_refused(tmp_path: Path) -> None:
    class Wrong:
        def decide(self, inputs: object) -> TraceData:
            return trace(DAY + dt.timedelta(days=1))

    d = write_session(tmp_path)
    with pytest.raises(EngineError):
        run_session(Wrong(), load_session(d), REGISTERED, d)


def test_registered_codes_come_from_the_decision_record(repo_root: Path) -> None:
    codes = execution_differences(load_records(repo_root)[0])
    assert {"oto_stop_leg", "collared_exit", "blocking_quote_check", "standalone_stop_after_partial"} <= set(codes)


CHANGES = {"quote_max_age": "Quote age blocks an entry"}


def test_a_decision_change_code_labels_only_its_own_key_and_never_makes_a_session_pass() -> None:
    # QD-EXP-0001/0002: "A decision-field difference is a failure whatever its code." The candidate writes its own
    # notes, so a code it attaches can label a difference, never excuse it
    t = trace()
    flipped = TraceData(
        t.engine,
        t.session,
        t.candidates,
        t.signals,
        (EntryDecision("k1", T0, False, "stale_quote"), t.entries[1]),
        (ExecutionNote("k1", "quote_max_age"),),
    )
    p = compare(t, flipped, REGISTERED, CHANGES)
    assert not p.passed and not p.identical
    assert p.categories["entry_decisions"].excused == 1 and p.categories["entry_decisions"].changed == 0
    assert p.decision_change_counts == {"quote_max_age": 1} and not p.unregistered_counts
    # without the registered change the same trace fails, and the note on another key excuses nothing
    assert not compare(t, flipped, REGISTERED).passed
    other = TraceData(
        t.engine, t.session, t.candidates, t.signals, flipped.entries, (ExecutionNote("k2", "quote_max_age"),)
    )
    assert not compare(t, other, REGISTERED, CHANGES).passed


def test_a_labelled_level_difference_is_counted_apart_and_still_fails() -> None:
    t = trace()
    e = t.entries[0]
    moved = EntryDecision(e.key, e.at, e.enter, e.reason, e.side, e.entry_level, Decimal("9.00"), e.target_level)
    c = TraceData(
        t.engine, t.session, t.candidates, t.signals, (moved, t.entries[1]), (ExecutionNote("k1", "quote_max_age"),)
    )
    p = compare(t, c, REGISTERED, CHANGES)
    assert not p.passed and p.categories["levels"].excused == 1 and p.level_changes["stop"] == 0
