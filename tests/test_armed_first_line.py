"""The first line of execution's journal is a disarm that `init` writes so that a new journal is never armed
(execution outbox/journal.py `create`). The scorer reads past that one line and past no other disarm."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from quantdesk_research.rehearsal import armed, armed_job
from tests import test_armed_job as T
from tests.test_armed_probes import OWNER_ARM, SPAN, evb, run

CLEAN = T.EVIDENCE_CLEAN
# `init` at 22:10 New York on 22 Dec, inside the span of the 23 Dec session, as qd-rehearsal stages it: of the line's
# fields it keeps type, ts and reason_code. `ts` is core's to_utc_iso, microseconds and +00:00.
FIRST: dict[str, Any] = {"type": "disarm", "ts": "2026-12-23T03:10:00.123456+00:00", "reason_code": "OWNER"}
PAGE = {"code": "DISARMED_OWNER", "channel": "telegram", "accepted": True, "ts": "x", "date": "2026-12-23"}


def score(tmp: Path, control: list[Any], evidence: Any = CLEAN, **kw: Any) -> dict[str, Any]:
    return run(tmp, control=control, orders=T.protected_day(), evidence=evidence, **kw)


def test_a_good_armed_day_after_init_passes_with_every_check_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R5 asks no DISARMED_OWNER page for the first line (`init` sends none), and R4 reads no fault in it."""
    evb(monkeypatch)
    doc = score(tmp_path, [FIRST, T.ARM])
    assert doc["verdict"] == "pass" and "disarm" not in doc
    assert set(doc["checks"].values()) == {"PASS"}


def test_a_day_nobody_armed_after_init_is_not_armed(tmp_path: Path) -> None:
    doc = run(tmp_path, control=[FIRST], audit=[], orders=[], evidence=CLEAN)
    assert doc["verdict"] == "not_armed" and "disarm" not in doc


@pytest.mark.parametrize(
    "ts",
    ["2026-12-23T03:11:00.5+00:00", "2026-12-23T14:30:00+00:00", "2026-12-23T20:30:00+00:00", FIRST["ts"]],
)
@pytest.mark.parametrize("paged", [False, True])
def test_a_later_owner_disarm_is_still_a_fault(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ts: str, paged: bool
) -> None:
    """Whether before or after the arm, paged or not, and even as an exact copy of the first line."""
    evb(monkeypatch)
    later = {**FIRST, "ts": ts}
    control = [FIRST, later, T.ARM] if ts < "2026-12-23T14:00" else [FIRST, T.ARM, later]
    ev = {**CLEAN, "deliveries": {"serve": [PAGE] if paged else [], "job": None}}
    doc = score(tmp_path, control, ev)
    assert (doc["verdict"], doc["disarm"]) == ("fail", "fault")


def test_the_same_row_after_the_arm_and_not_first_is_a_fault(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    evb(monkeypatch)
    doc = score(tmp_path, [T.ARM, FIRST])
    assert (doc["verdict"], doc["disarm"]) == ("fail", "fault")
    assert doc["checks"]["R5"] == "FAIL"  # its page is asked for as any disarm's is


@pytest.mark.parametrize(
    "row",
    [
        {**FIRST, "reason_code": "JOURNAL_FAILURE"},
        {**FIRST, "reason_code": "LATCH"},
        {**FIRST, "reason_code": "owner"},
        {k: v for k, v in FIRST.items() if k != "reason_code"},
        {**FIRST, "env": "paper"},  # a field init does not write
        {**FIRST, "issued_at": FIRST["ts"]},
        {**FIRST, "ts": "2026-12-23T03:10:00Z"},  # not the form init writes
        {**FIRST, "ts": "2026-12-22T22:10:00-05:00"},
    ],
)
def test_a_first_row_that_differs_in_any_way_is_a_fault(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, row: dict[str, Any]
) -> None:
    evb(monkeypatch)
    doc = score(tmp_path, [row, T.ARM])
    assert (doc["verdict"], doc["disarm"]) == ("fail", "fault")


@pytest.mark.parametrize(
    "evidence",
    [None, "not json", {**CLEAN, "journal_chain_ok": False}, {**CLEAN, "journal_chain_ok": "true"}],
)
def test_without_a_verified_chain_the_first_row_is_not_read_past(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, evidence: Any
) -> None:
    """The chain is what says the journal starts where it was started and that its first line was not edited."""
    evb(monkeypatch)
    doc = score(tmp_path, [FIRST, T.ARM], evidence)
    assert (doc["verdict"], doc["disarm"]) == ("fail", "fault")


def test_a_disarm_execution_sent_the_api_is_never_the_first_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`init` sends the api nothing: the same code at the same time in the api's rows is a gateway's own disarm."""
    evb(monkeypatch)
    row = {
        "action": "disarm",
        "ts": "2026-12-23T03:10:00.4Z",
        "actor_kind": "execution",
        "reason": "OWNER",
        "issued_at": FIRST["ts"],
        "env": None,
    }
    doc = score(tmp_path, [FIRST, T.ARM], audit=[row, OWNER_ARM])
    assert (doc["verdict"], doc["disarm"]) == ("fail", "fault")
    assert doc["checks"]["R5"] == "FAIL"


def test_only_the_first_record_is_taken_out_and_the_input_is_left_as_it_was() -> None:
    rows = [FIRST, dict(FIRST), T.ARM]
    assert armed.after_first_line(rows, CLEAN) == [FIRST, T.ARM]
    assert len(rows) == 3
    assert armed.after_first_line([], CLEAN) == []
    assert armed.after_first_line(["x"], CLEAN) == ["x"]
    assert armed.disarms([FIRST], SPAN, latch_loss=False) == "fault"  # the rule itself is unchanged


def test_the_robustness_checks_read_past_the_first_line_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    evb(monkeypatch)
    base = T.stage(tmp_path / "in", control=[FIRST, T.ARM], orders=T.protected_day(), evidence=CLEAN)
    assert set(armed_job.robustness_staged(base, span=SPAN, r1_ceiling_s=30).values()) == {"PASS"}
