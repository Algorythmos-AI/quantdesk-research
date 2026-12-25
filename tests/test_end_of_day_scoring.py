"""QD-EXP-0004's scorer read against the code of the order service's end-of-day result (`eod.code` of the staged
execution-evidence.json): only `OK` is a clean end of the day.

Every staged row here is made up for the test (placeholders on 23 December 2026): no recorded session is read.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import pytest

from quantdesk_research.rehearsal import armed, armed_job
from tests import test_armed_job as T
from tests.test_automatic_from import dated

R = Path(T.__file__).resolve().parents[1]
CLEAN = T.EVIDENCE_CLEAN
OK: dict[str, Any] = CLEAN["eod"]
NO_FIGURES: dict[str, Any] = {"compared": None, "mismatches": None, "orphans": None}
AFTER_CLOSE = "2026-12-23T21:00:05+00:00"  # 16:00:05 New York: five seconds after the session's close
HELD_PAGE = {
    "code": "LATCH_HELD_PAST_CLOSE",
    "channel": "telegram",
    "accepted": True,
    "ts": AFTER_CLOSE,
    "date": "2026-12-23",
}


def night(tmp: Path, mp: pytest.MonkeyPatch, **evidence: Any) -> tuple[int, str, str]:
    """The good day with `evidence` changed, on a build that writes the end-of-day result every run: the command's exit
    code, the verdict and R4."""
    mp.setattr(armed_job, "EVIDENCE_BUILDS", frozenset({T.D48}))
    mp.setattr(armed_job, "LATCH_BUILDS", frozenset({T.D48}))
    T.stage(tmp / "in", orders=T.protected_day(), evidence={**CLEAN, **evidence})
    code = T.go(tmp, dated(T.registry(tmp, R)))
    doc = T.result(tmp)
    return code, str(doc["verdict"]), str(doc["checks"]["R4"])


def test_an_end_of_day_result_that_is_ok_passes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The control for the tests below."""
    assert night(tmp_path, monkeypatch) == (0, "pass", "PASS")


@pytest.mark.parametrize("block", [False, True])
@pytest.mark.parametrize("code", ["EOD_NOT_FLAT", "RECONCILE_MISMATCH", "EOD_SOMETHING_NEW"])
def test_an_end_of_day_code_that_names_a_fault_fails_the_night(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: str, block: bool
) -> None:
    """Wanted: the code decides, whether or not the reconcile block is still there in the evening (the owner may have
    removed it) and whatever the figures say. A code the scorer has never heard of is a fault until it is listed.
    Today nothing reads the code: with no block and no mismatch the night passes."""
    got = night(tmp_path, monkeypatch, eod={**OK, "code": code}, reconcile_block=block)
    assert got == (1, "fail", "FAIL")


@pytest.mark.parametrize(
    "eod",
    [
        pytest.param({**OK, "code": "EOD_POSITIONS_UNREADABLE"}, id="the positions could not be read (no block)"),
        pytest.param({**OK, "code": "EOD_RECONCILE_FAILED"}, id="the run broke after it had compared the fills"),
        pytest.param({**OK, "code": "EOD_RECONCILE_BROKER_UNREADABLE"}, id="the broker could not be read"),
        pytest.param({**OK, **NO_FIGURES, "code": "EOD_RECONCILE_BROKER_UNREADABLE"}, id="the same, no figures"),
        pytest.param({**OK, "code": None}, id="no code"),
        pytest.param({**OK, "code": 0}, id="a code that is not a word"),
        pytest.param({k: v for k, v in OK.items() if k != "code"}, id="the code is not there"),
        pytest.param("unreadable", id="the result could not be read"),
    ],
)
def test_an_end_of_day_that_could_not_be_read_is_never_a_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, eod: Any
) -> None:
    """Wanted: a run that could not read what it judges says nothing of the night: R4 is UNKNOWN, as a figure it could
    not read is, and the night is at best `insufficient`. Today the code is not read: with
    clean figures beside it the night passes."""
    assert night(tmp_path, monkeypatch, eod=eod) == (3, "insufficient", "UNKNOWN")


def test_an_end_of_day_that_could_not_be_read_still_fails_on_the_block(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Passes today and must keep passing: what is known to be wrong is never softened to UNKNOWN."""
    got = night(tmp_path, monkeypatch, eod={**OK, "code": "EOD_POSITIONS_UNREADABLE"}, reconcile_block=True)
    assert got == (1, "fail", "FAIL")


def test_no_end_of_day_result_fails_the_night(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Passes today and must keep passing: this build writes the result every run, so none means the job did not run."""
    assert night(tmp_path, monkeypatch, eod=None) == (1, "fail", "FAIL")


# ---- a position held past the close: its latch trips after the span has ended ------------------------------------------


def test_a_position_held_past_the_close_fails_the_night_by_its_end_of_day_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Wanted: beside the latch's page, the end-of-day result itself fails R4."""
    got = night(
        tmp_path,
        monkeypatch,
        eod={**OK, "code": "EOD_NOT_FLAT"},
        deliveries={"serve": [HELD_PAGE], "job": None},
    )
    assert got == (1, "fail", "FAIL")


def test_the_page_of_a_position_held_past_the_close_is_this_nights_and_the_next_sessions_too() -> None:
    """Wanted: it was sent before this night's end-of-day run, so this night fails on it. Monday 28 December is the
    next full session and its span starts at this close, so the page still counts there too: the staged rows do not
    say when an earlier night's run was, and a page is never left out of both."""
    ev = {**CLEAN, "deliveries": {"serve": [HELD_PAGE], "job": None}}
    before = dt.datetime(2026, 12, 22, 16, 0, tzinfo=armed.NY)
    close = dt.datetime(2026, 12, 23, 16, 0, tzinfo=armed.NY)
    after = dt.datetime(2026, 12, 28, 16, 0, tzinfo=armed.NY)
    assert armed.standing_latch_paged(ev, (before, close)) is True
    assert armed.standing_latch_paged(ev, (close, after)) is True
