"""A clone signal refused as `quote-not-usable`, read by the scorer with what the clone now logs beside the reason.

`tests/test_auto_arm_scoring.py` (section 3) names the rule: explained as `quote_max_age` only when the refusal carries
market-data's stale code alone and an age of over 5 and at most 60 seconds. This file pins the sides of that rule it
leaves open, on rows made up for the test: the halt the clone writes apart from the codes at its last look, the lower edge of the
age (QD-DEC-0001's change is a quote "older than 5 seconds", so an age of 5 s or less is not that change), ages that
are not a real age, code lists that only look like the stale code alone, and the two shapes the clone writes as the
host stages them (the nearest contract at the chain, and the chosen contract refused at the last look before the
entry).
"""

from __future__ import annotations

import math
from functools import partial
from pathlib import Path
from typing import Any

import pytest

from quantdesk_research.rehearsal import armed_job
from quantdesk_research.rehearsal.session import explanation as as_registered
from quantdesk_research.rehearsal.session import key_explanation
from tests import test_armed_job as T
from tests import test_auto_arm_scoring as A
from tests.test_automatic_from import dated
from tests.test_rehearsal import lab_entry, line, tail

CHANGES = A.CHANGES
STALE = A.STALE
BAR2 = A.BAR2
# These rules are read only where the owner said yes to QD-EXP-0005 rule 15.
explanation = partial(as_registered, stale_refusals=True)
YES = {"stale_refusal_is_quote_age": "true"}
BOTH = pytest.mark.parametrize("armed_night", [True, False])


def refused(armed_night: bool, **fields: Any) -> list[str] | None:
    return explanation(A.miss(armed_night, "quote-not-usable", **fields), CHANGES)


# ---- the halt, written apart from the codes ---------------------------------------------------------------------------


@BOTH
def test_a_stale_refusal_that_says_the_name_was_not_halted_is_explained(armed_night: bool) -> None:
    """The last look writes `halted: false` when market-data said the name was trading with no market-wide halt."""
    assert refused(armed_night, codes=[STALE], age_s=45.0, halted=False) == ["quote_max_age"]
    assert refused(armed_night, codes=[STALE], age_s=60, halted=False) == ["quote_max_age"]


@BOTH
@pytest.mark.parametrize(
    "halted",
    [
        pytest.param(True, id="halted"),
        pytest.param(None, id="not told"),
        pytest.param("false", id="the text false"),
        pytest.param(0, id="zero"),
        pytest.param("other", id="the host's marker for a value it would not stage"),
        pytest.param([], id="a list"),
        pytest.param({}, id="an object"),
    ],
)
def test_a_stale_refusal_not_said_to_be_on_a_trading_name_is_not_explained(armed_night: bool, halted: Any) -> None:
    """A quote goes stale while its name is halted: the stale code and a small age beside a halt, or beside a halt
    field that is anything but the boolean false, is not a refusal for the quote's age alone."""
    assert refused(armed_night, codes=[STALE], age_s=45.0, halted=halted) is None


@BOTH
def test_a_halted_name_with_no_code_or_another_code_is_not_explained_whatever_the_halt_field(armed_night: bool) -> None:
    for halted in (True, False, None):
        assert refused(armed_night, codes=[], age_s=7.5, halted=halted) is None
        assert refused(armed_night, codes=["QUOTE_LOCKED"], age_s=7.5, halted=halted) is None
        assert refused(armed_night, codes=None, age_s=None, halted=halted) is None  # market-data could not be read


# ---- an age that is not a real age --------------------------------------------------------------------------------------


@BOTH
@pytest.mark.parametrize("age", [5.001, 5.3, 6, 45.0, 59.999, 60, 60.0])
def test_a_stale_refusal_older_than_5_seconds_and_at_most_60_is_explained(armed_night: bool, age: float) -> None:
    """QD-DEC-0001: "An option quote older than 5 seconds is not an entry candidate; this replaces the 60-second
    stale-flat limit". The change explains a quote the paper desk would have taken (at most 60 s) and the clone must
    not (older than 5 s)."""
    assert refused(armed_night, codes=[STALE], age_s=age) == ["quote_max_age"]
    assert refused(armed_night, codes=[STALE], age_s=age, halted=False) == ["quote_max_age"]


@BOTH
@pytest.mark.parametrize(
    "age",
    [
        pytest.param(0, id="no age at all"),
        pytest.param(0.0, id="zero"),
        pytest.param(0.4, id="well under 5 s"),
        pytest.param(4.999, id="just under 5 s"),
        pytest.param(5, id="5 s, a whole number"),
        pytest.param(5.0, id="exactly 5 s"),
        pytest.param(60.001, id="just over 60 s"),
        pytest.param(61, id="61 s"),
    ],
)
def test_a_stale_refusal_outside_over_5_and_at_most_60_seconds_is_not_explained(armed_night: bool, age: float) -> None:
    """A quote of exactly 5 s is not "older than 5 seconds": the record's change does not reach it, and market-data
    calls a quote stale only past its limit. Under that, the stale code beside the age is not the record's change."""
    assert refused(armed_night, codes=[STALE], age_s=age) is None
    assert refused(armed_night, codes=[STALE], age_s=age, halted=False) is None


@BOTH
@pytest.mark.parametrize(
    "age",
    [
        pytest.param(-0.001, id="just under zero"),
        pytest.param(-45.0, id="negative"),
        pytest.param(-math.inf, id="minus infinity"),
        pytest.param(math.inf, id="infinity"),
        pytest.param(math.nan, id="not a number"),
        pytest.param(False, id="the boolean false"),
        pytest.param([45.0], id="a list"),
        pytest.param({"s": 45.0}, id="an object"),
        pytest.param("", id="empty text"),
        pytest.param("45", id="a number as text"),
        pytest.param("other", id="the host's marker for an age it would not stage"),
    ],
)
def test_a_stale_refusal_whose_age_is_not_a_real_age_is_not_explained(armed_night: bool, age: Any) -> None:
    """A quote stamped ahead of the clock has a negative age: it says nothing of the paper desk's 60-second limit."""
    assert refused(armed_night, codes=[STALE], age_s=age) is None


# ---- a code list that is not the stale code alone -------------------------------------------------------------------


@BOTH
@pytest.mark.parametrize(
    "codes",
    [
        pytest.param([STALE, STALE], id="the stale code twice"),
        pytest.param([STALE, "STREAM_GAP"], id="stale and a stream gap"),
        pytest.param([STALE, "QUOTE_NO_SIZE"], id="stale and no size"),
        pytest.param([], id="no code at all"),
        pytest.param(["QUOTE_CROSSED"], id="crossed"),
        pytest.param(["QUOTE_LOCKED"], id="locked"),
        pytest.param(["QUOTE_FUTURE"], id="future-dated"),
        pytest.param(["QUOTE_NOT_TWO_SIDED"], id="not two-sided"),
        pytest.param([STALE, "other"], id="stale beside the host's marker for a code it would not stage"),
        pytest.param(["other"], id="the host's marker alone"),
        pytest.param("other", id="the host's marker for a list it would not stage"),
        pytest.param([STALE, None], id="stale and a null"),
        pytest.param([[STALE]], id="a list in a list"),
        pytest.param(["quote_stale"], id="lower case"),
        pytest.param([" QUOTE_STALE"], id="padded"),
        pytest.param({"0": STALE}, id="an object"),
        pytest.param(None, id="null"),
        pytest.param(True, id="a boolean"),
    ],
)
def test_a_code_list_that_is_not_exactly_the_stale_code_alone_is_not_explained(armed_night: bool, codes: Any) -> None:
    """At an age the rule would explain (over 5 s, at most 60 s), so that the code list alone decides."""
    assert refused(armed_night, codes=codes, age_s=45.0) is None
    assert refused(armed_night, codes=codes, age_s=45.0, halted=False) is None


@BOTH
def test_the_stale_code_does_not_widen_any_other_reason(armed_night: bool) -> None:
    """The codes are read on `quote-not-usable` only: another reason carrying them is as unexplained as before, and
    `stale-quote` is read by its age alone, as it was."""
    for reason in ("spread-too-wide", "no-two-sided-quote", "future-quote", "delta-below-floor", "", None):
        sig = A.miss(armed_night, str(reason), codes=[STALE], age_s=45.0, halted=False)
        sig["contract_miss"]["reason"] = reason
        assert explanation(sig, CHANGES) is None
    assert explanation(A.miss(armed_night, "stale-quote", age_s=61.0, codes=[STALE]), CHANGES) is None
    assert explanation(A.miss(armed_night, "stale-quote", age_s=45.0, codes=["QUOTE_LOCKED"]), CHANGES) == [
        "quote_max_age"
    ]


def test_a_stale_refusal_is_explained_only_while_the_change_is_registered() -> None:
    sig = A.miss(True, "quote-not-usable", codes=[STALE], age_s=45.0)
    assert explanation(sig, {"halt_pause": "x"}) is None and explanation(sig, {}) is None


# ---- the two shapes the clone writes, as the host stages them --------------------------------------------------------


def staged_chain_miss(codes: Any, age_s: Any) -> dict[str, Any]:
    """The nearest contract refused at the chain on an armed night, cut to what the host stages: the clone writes the
    codes in `contract_miss` only (its `why.codes` is the `off` gate's list), and the host keeps nothing else of
    `why`."""
    return {
        "setup": "s1",
        "side": "call",
        "gates": {},
        "contract_miss": {"reason": "quote-not-usable", "codes": codes, "age_s": age_s},
        "reason": "quote-not-usable",
        "failed": ["contract"],
        "why": {},
    }


def staged_last_look(codes: Any, age_s: Any, halted: Any) -> dict[str, Any]:
    """The chosen contract refused at the last look before the entry (the line's action is `entry-refused`), cut to
    what the host stages."""
    return {
        "setup": "s1",
        "side": "call",
        "gates": {},
        "contract_miss": {"reason": "quote-not-usable", "codes": codes, "age_s": age_s, "halted": halted},
        "reason": "quote-not-usable",
        "failed": ["contract"],
        "why": {},
    }


def test_both_staged_shapes_are_explained_for_a_stale_quote_of_at_most_60_seconds() -> None:
    assert explanation(staged_chain_miss([STALE], 7.5), CHANGES) == ["quote_max_age"]
    assert explanation(staged_last_look([STALE], 5.3, False), CHANGES) == ["quote_max_age"]


def test_the_codes_are_read_from_the_miss_and_never_from_why() -> None:
    """`why.codes` is the `off` gate's list: the stale code there, with none in the miss, explains nothing."""
    sig = {**staged_chain_miss(None, 7.5), "why": {"codes": [STALE]}}
    assert explanation(sig, CHANGES) is None
    del sig["contract_miss"]["codes"]
    assert explanation(sig, CHANGES) is None


def test_a_halt_at_the_chain_is_its_own_gate_and_is_never_carried_by_the_quote_code() -> None:
    """The chain's codes never hold a halt and the chain shape has no `halted`: there the clone's own `halt` gate says
    it. That gate has its own row in the record's table, so the stale quote's code alone does not explain the signal."""
    sig = {**staged_chain_miss([STALE], 7.5), "failed": ["halt", "contract"]}
    assert explanation(sig, CHANGES) is None
    assert explanation(sig, {**CHANGES, "halt_pause": "x"}) == ["halt_pause", "quote_max_age"]


@pytest.mark.parametrize(
    "sig",
    [
        pytest.param(staged_chain_miss(["QUOTE_LOCKED"], 7.5), id="chain: locked"),
        pytest.param(staged_chain_miss([STALE, "QUOTE_LOCKED"], 7.5), id="chain: stale and locked"),
        pytest.param(staged_chain_miss([STALE], 60.04), id="chain: over 60 s"),
        pytest.param(staged_chain_miss(None, 7.5), id="chain: no codes received"),
        pytest.param(staged_chain_miss([STALE], 4.2), id="chain: stale, written under 5 s on the poll's clock"),
        pytest.param(staged_chain_miss([STALE], 5.0), id="chain: stale, exactly 5 s"),
        pytest.param(staged_chain_miss([STALE], "other"), id="chain: the host's marker for the age"),
        pytest.param(staged_chain_miss(["other"], 7.5), id="chain: the host's marker for the only code"),
        pytest.param(staged_chain_miss(["other", STALE], 7.5), id="chain: the host's marker before the stale code"),
        pytest.param(staged_chain_miss("other", 7.5), id="chain: the host's marker for the code list"),
        pytest.param(staged_last_look([STALE], 5.0, False), id="last look: stale, exactly 5 s"),
        pytest.param(staged_last_look([STALE], "other", False), id="last look: the host's marker for the age"),
        pytest.param(staged_last_look([STALE], 45.0, "other"), id="last look: the host's marker for the halt"),
        pytest.param(staged_last_look([STALE], 45.0, True), id="last look: stale on a halted name"),
        pytest.param(staged_last_look([STALE], 45.0, None), id="last look: stale, the halt not told"),
        pytest.param(staged_last_look([], 7.5, True), id="last look: halted, a clean quote"),
        pytest.param(staged_last_look([], 7.5, False), id="last look: no code at all, not halted"),
        pytest.param(staged_last_look([STALE, "STREAM_GAP"], 45.0, False), id="last look: stale and a stream gap"),
        pytest.param(staged_last_look(None, None, None), id="last look: market-data could not be read"),
    ],
)
def test_neither_staged_shape_is_explained_for_anything_else(sig: dict[str, Any]) -> None:
    assert explanation(sig, CHANGES) is None


def refused_night(
    tmp: Path, mp: pytest.MonkeyPatch, sig: dict[str, Any], action: str, day: str | None = '"2026-12-23"', **owner: str
) -> tuple[int, dict[str, Any]]:
    """The good armed day plus a second key the paper desk entered and the clone refused with `sig` on a line whose
    action is `action`: no plan and no order of the clone's at that key. Scored under QD-EXP-0005 from `day` on
    (None: under QD-EXP-0004), with the owner's yes on rule 15 unless `owner` says otherwise."""
    mp.setattr(armed_job, "EVIDENCE_BUILDS", frozenset({T.D48}))
    base = T.stage(tmp / "in", orders=T.protected_day(), evidence=T.EVIDENCE_CLEAN)
    A.restage(base, "lab.jsonl", [lab_entry("10:04"), lab_entry(BAR2), tail()])
    first = A.staged(base, "clone-decisions.jsonl")
    A.restage(base, "clone-decisions.jsonl", [*first, line(BAR2, [sig], action=action)])
    code = T.go(tmp, dated(T.registry(tmp, Path(T.__file__).resolve().parents[1]), day, **{**YES, **owner}))
    return code, T.result(tmp)


def test_a_night_whose_entry_the_last_look_refused_for_a_stale_quote_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    code, doc = refused_night(tmp_path, monkeypatch, staged_last_look([STALE], 5.3, False), "entry-refused")
    assert [(r["kind"], r["bar"], r["status"]) for r in doc["runs"]] == [("entry", BAR2, "explained")]
    assert (code, doc["verdict"]) == (0, "pass")


def test_a_night_whose_signal_the_chain_refused_for_a_stale_quote_passes_as_staged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    code, doc = refused_night(tmp_path, monkeypatch, staged_chain_miss([STALE], 7.5), "signal-refused")
    assert [(r["kind"], r["bar"], r["status"]) for r in doc["runs"]] == [("entry", BAR2, "explained")]
    assert (code, doc["verdict"]) == (0, "pass")


@pytest.mark.parametrize(
    ("sig", "action"),
    [
        pytest.param(staged_last_look([STALE], 45.0, True), "entry-refused", id="last look: stale on a halted name"),
        pytest.param(staged_last_look([STALE], 45.0, None), "entry-refused", id="last look: the halt not told"),
        pytest.param(staged_last_look([], 7.5, True), "entry-refused", id="last look: halted, a clean quote"),
        pytest.param(staged_last_look(None, None, None), "entry-refused", id="last look: market-data unread"),
        pytest.param(staged_last_look([STALE], -0.4, False), "entry-refused", id="last look: a negative age"),
        pytest.param(staged_chain_miss([STALE, "QUOTE_LOCKED"], 7.5), "signal-refused", id="chain: stale and locked"),
        pytest.param(staged_chain_miss([STALE], 60.04), "signal-refused", id="chain: over 60 s"),
        pytest.param(staged_chain_miss([STALE], 5.0), "signal-refused", id="chain: exactly 5 s"),
        pytest.param(staged_chain_miss([STALE], 0.4), "signal-refused", id="chain: under 5 s"),
        pytest.param(staged_chain_miss([STALE], "other"), "signal-refused", id="chain: the host's marker for the age"),
    ],
)
def test_a_night_whose_refusal_is_anything_else_still_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, sig: dict[str, Any], action: str
) -> None:
    code, doc = refused_night(tmp_path, monkeypatch, sig, action)
    assert [(r["kind"], r["bar"], r["status"]) for r in doc["runs"]] == [("entry", BAR2, "unexplained")]
    assert (code, doc["verdict"]) == (1, "fail")


# ---- milder than QD-EXP-0003's table, so only on the owner's own yes and never before QD-EXP-0005 --------------------------


REFUSALS = [
    pytest.param(staged_last_look([STALE], 5.3, False), "entry-refused", id="last look"),
    pytest.param(staged_chain_miss([STALE], 45.0), "signal-refused", id="chain"),
]


@pytest.mark.parametrize(("sig", "action"), REFUSALS)
@pytest.mark.parametrize("answer", ["null", "false", '"true"', "1"])
def test_unless_the_owner_says_true_such_a_night_still_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, sig: dict[str, Any], action: str, answer: str
) -> None:
    code, doc = refused_night(tmp_path, monkeypatch, sig, action, stale_refusal_is_quote_age=answer)
    assert (code, doc["verdict"], doc["experiment"]) == (1, "fail", "QD-EXP-0005")


@pytest.mark.parametrize(("sig", "action"), REFUSALS)
@pytest.mark.parametrize("day", [None, '"2026-12-24"'], ids=["not accepted", "accepted from the next day"])
def test_no_session_before_the_new_record_is_read_so_whatever_the_owner_says(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, sig: dict[str, Any], action: str, day: str | None
) -> None:
    """QD-EXP-0003's table names the reason `stale-quote` alone."""
    code, doc = refused_night(tmp_path, monkeypatch, sig, action, day=day)
    assert (code, doc["verdict"], doc["experiment"]) == (1, "fail", "QD-EXP-0004")


def test_qd_exp_0003_and_every_other_reader_keep_the_table_as_registered() -> None:
    for sig in (staged_last_look([STALE], 5.3, False), staged_chain_miss([STALE], 45.0)):
        assert as_registered(sig, CHANGES) is None and key_explanation([sig], CHANGES) is None
        assert key_explanation([sig], CHANGES, stale_refusals=True) == ["quote_max_age"]
