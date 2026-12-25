"""QD-EXP-0004's scorer from `automatic_from` on: a night it cannot judge is never a pass.

Every staged row here is made up for the test (placeholders on 23, 24 and 28 December 2026): no recorded session is
read.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from quantdesk_research.rehearsal import armed
from tests import test_auto_arm_scoring as A
from tests.test_automatic_from import OWNER_ARM

GRANT, ARM, TAKEN, REVOKE = A.GRANT, A.SEQ_ARM, A.TAKEN, A.REVOKE


def judged(tmp: Path, mp: pytest.MonkeyPatch, audit: list[Any], **kw: Any) -> tuple[int, str, str | None]:
    """The good night with these audit rows: the exit code, the verdict and the reason it is not judged (None when it
    is). Every other input is clean, so nothing but the rows can keep the night from a pass."""
    code, doc = A.night(tmp, mp, audit=audit, **kw)
    return code, str(doc["verdict"]), doc.get("unjudged", [None])[0]


# ---- an audit row whose action cannot be read ------------------------------------------------------------------------


def test_the_known_actions_are_the_apis_own() -> None:
    """Every action the api writes to its audit log, by name (quantdesk-api at 1d3f31d, every call of its
    `audit.append`): a new one is not known until it is added here and there."""
    assert armed.KNOWN_ACTIONS == {
        "arm",
        "arm_refused",
        "arm_taken",
        "auto_attempt",
        "auto_refused",
        "auto_withdrawn",
        "close_delivery",
        "disarm",
        "grant_refused",
        "kill",
        "kill_clear",
        "standing_grant",
        "standing_revoke",
        "step_up_failed",
        "step_up_used",
    }


ODD = [
    pytest.param({**REVOKE, "action": None}, id="null"),
    pytest.param(A.without(REVOKE, "action"), id="missing"),
    pytest.param({**REVOKE, "action": "standing_pause"}, id="a word nobody knows"),
    pytest.param({**REVOKE, "action": "Standing_Revoke"}, id="a known word written another way"),
    pytest.param({**REVOKE, "action": ["standing_revoke"]}, id="not a word"),
    pytest.param({"action": None, "ts": REVOKE["ts"], "actor_kind": "execution"}, id="execution's row"),
    pytest.param({**REVOKE, "action": None, "ts": "2026-12-23T16:30:00Z"}, id="after the arm"),
]


@pytest.mark.parametrize("row", ODD)
def test_a_row_whose_action_is_not_known_leaves_an_automatic_night_unjudged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, row: dict[str, Any]
) -> None:
    """Wanted: a row between the yes and the arm may be what ended the yes. Today it is stepped over and the night
    passes."""
    got = judged(tmp_path, monkeypatch, [GRANT, row, ARM, TAKEN])
    assert got == (3, "insufficient", "unknown_action")


@pytest.mark.parametrize("row", ODD)
def test_a_row_whose_action_is_not_known_leaves_a_night_armed_by_hand_unjudged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, row: dict[str, Any]
) -> None:
    assert judged(tmp_path, monkeypatch, [row, OWNER_ARM]) == (3, "insufficient", "unknown_action")


def test_a_row_whose_action_is_not_known_is_never_not_armed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Wanted: with no arm at all the unread row may be one: `insufficient`, never `not_armed`, and it says why."""
    code, doc = A.night(tmp_path, monkeypatch, control=[], audit=[GRANT, {**REVOKE, "action": None}], orders=[])
    assert (code, doc["verdict"], doc["armed"], doc["insufficient"]) == (3, "insufficient", "unknown", "unknown_action")


def test_what_is_known_to_be_wrong_still_fails_beside_a_row_that_cannot_be_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Passes today and must keep passing: a revoke before the arm is a fault, whatever else cannot be read."""
    code, doc = A.night(tmp_path, monkeypatch, audit=[GRANT, REVOKE, {**REVOKE, "action": None}, ARM])
    assert (code, doc["verdict"], doc["disarm"]) == (1, "fail", "arm_not_from_owner")


@pytest.mark.parametrize("action", ["arm_refused", "step_up_failed", "step_up_used", "close_delivery", "grant_refused"])
def test_a_known_row_that_ends_nothing_leaves_the_night_a_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, action: str
) -> None:
    """The control: the api's own words that neither arm, end nor take back anything."""
    row = {"action": action, "ts": REVOKE["ts"], "actor_kind": "owner"}
    assert judged(tmp_path, monkeypatch, [GRANT, row, ARM, TAKEN]) == (0, "pass", None)
