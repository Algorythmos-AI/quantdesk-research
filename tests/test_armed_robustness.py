"""R1 to R5 of QD-EXP-0004 (infra design section 19.2) from execution #47's evidence, as qd-rehearsal stages it."""

from __future__ import annotations

import datetime as dt
from typing import Any

import pytest

from quantdesk_research.rehearsal.armed import robustness_checks

D = dt.date(2026, 12, 23)
I1 = "qd-options_clone-20261223-0123456789abcdef"


def row(event: str, seq: int, leg: str | None, ts: str, **kw: Any) -> dict[str, Any]:
    r: dict[str, Any] = {
        "event": event,
        "seq": seq,
        "intent_id": I1,
        "engine": "options_clone",
        "client_order_id": f"{I1}-{leg}" if leg else None,
        "qty_filled": None,
        "reason_code": None,
        "reason_codes": None,
        "ts": ts,
        "broker_status": None,
        "order_type": None,
        "broker_filled_at": None,
    }
    return {**r, **kw}


def day_orders(exit_type: str | None = "limit", protected: bool = True) -> list[dict[str, Any]]:
    rows = [
        row("intent_received", 1, None, "2026-12-23T15:04:20Z"),
        row("sent", 2, "e1", "2026-12-23T15:04:21Z", order_type="limit"),
        row("broker_response", 3, "e1", "2026-12-23T15:04:21.5Z", broker_status="accepted"),
        row("fill", 4, "e1", "2026-12-23T15:04:31Z", broker_status="filled", broker_filled_at="2026-12-23T15:04:30Z"),
        row("sent", 5, "p1", "2026-12-23T15:04:32Z", order_type="stop"),
        row("broker_response", 6, "p1", "2026-12-23T15:04:33Z", broker_status="new"),
    ]
    if protected:
        rows.append(row("protected", 7, None, "2026-12-23T15:04:36Z"))
    rows += [
        row("sent", 8, "x1", "2026-12-23T15:30:05Z", order_type=exit_type),
        row("broker_response", 9, "x1", "2026-12-23T15:30:05.4Z", broker_status="accepted"),
        row("fill", 10, "x1", "2026-12-23T15:30:11Z", broker_status="filled"),
        row("cancel_requested", 11, "p1", "2026-12-23T15:30:12Z"),
        row("cancel_confirmed", 12, "p1", "2026-12-23T15:30:13Z", broker_status="canceled"),
    ]
    return rows


EOD = {
    "date": "2026-12-23",
    "ran_at": "2026-12-23T21:45:02Z",
    "compared": 4,
    "mismatches": 0,
    "orphans": 0,
    "code": "OK",
}
PAGER = {"ny_date": "2026-12-23", "channels": {"telegram": "accepted", "pushover": "accepted"}}


def evidence(**kw: Any) -> dict[str, Any]:
    e: dict[str, Any] = {
        "eod": EOD,
        "reconcile_block": False,
        "latch_unprotected": None,
        "pager_check": PAGER,
        "pages": [],
    }
    return {**e, **kw}


def checks(orders: Any = None, ev: Any = "default", control: Any = (), build: bool = True) -> dict[str, str]:
    return robustness_checks(
        day_orders() if orders is None else orders,
        evidence() if ev == "default" else ev,
        list(control),
        D,
        evidence_build=build,
    )[0]


def test_a_clean_day_passes_r1_to_r4_and_r5_stays_unknown_while_no_channel_is_recorded() -> None:
    assert checks() == {"R1": "PASS", "R2": "PASS", "R3": "PASS", "R4": "PASS", "R5": "UNKNOWN"}


def test_r1_reports_the_seconds_from_fill_to_resting_stop() -> None:
    assert robustness_checks(day_orders(), evidence(), [], D, evidence_build=True)[1]["r1_seconds"] == [6]


@pytest.mark.parametrize(
    ("orders", "ev", "want"),
    [
        (None, evidence(latch_unprotected={"code": "UNPROTECTED", "at": "2026-12-23T15:10:00+00:00"}), "FAIL"),
        (None, evidence(latch_unprotected="unreadable"), "UNKNOWN"),
        (day_orders(protected=False), evidence(), "UNKNOWN"),  # no protected row: never passed on a guess
        ([*day_orders(), row("protect_missing", 20, None, "2026-12-23T15:20:00Z")], evidence(), "FAIL"),
        (
            [
                *day_orders(),
                row("protect_missing", 20, None, "2026-12-23T15:20:00Z"),
                row("rerested", 21, None, "2026-12-23T15:20:05Z"),
            ],
            evidence(),
            "PASS",
        ),
        (None, None, "UNKNOWN"),  # the evidence not staged
    ],
)
def test_r1(orders: Any, ev: Any, want: str) -> None:
    assert checks(orders, ev)["R1"] == want


@pytest.mark.parametrize(("exit_type", "want"), [("limit", "PASS"), ("market", "FAIL"), (None, "UNKNOWN")])
def test_r2_every_exit_is_a_limit(exit_type: str | None, want: str) -> None:
    assert checks(day_orders(exit_type=exit_type))["R2"] == want


@pytest.mark.parametrize(
    ("extra", "ev", "want"),
    [
        ([row("sent", 30, "x1", "2026-12-23T15:31:00Z", order_type="limit")], evidence(), "FAIL"),  # sent twice
        ([row("sent", 30, "x2", "2026-12-23T15:31:00Z", order_type="limit")], evidence(), "FAIL"),  # never answered
        ([], evidence(eod={**EOD, "orphans": 1}), "FAIL"),
        ([], evidence(eod={**EOD, "orphans": None}), "UNKNOWN"),
        (
            [  # a second stop rests while the first still works
                row("sent", 30, "p2", "2026-12-23T15:10:00Z", order_type="stop"),
                row("broker_response", 31, "p2", "2026-12-23T15:10:01Z", broker_status="new"),
                row("cancel_requested", 32, "p2", "2026-12-23T15:30:12Z"),
                row("cancel_confirmed", 33, "p2", "2026-12-23T15:30:13Z", broker_status="canceled"),
            ],
            evidence(),
            "FAIL",
        ),
        (
            [  # an entry left working at the day's end
                row("sent", 30, "e2", "2026-12-23T15:40:00Z", order_type="limit"),
                row("broker_response", 31, "e2", "2026-12-23T15:40:01Z", broker_status="accepted"),
            ],
            evidence(),
            "FAIL",
        ),
        (
            [
                row("sent", 30, "e2", "2026-12-23T15:40:00Z", order_type="limit"),
                row("broker_response", 31, "e2", "2026-12-23T15:40:01Z"),
            ],
            evidence(),
            "UNKNOWN",  # answered, but no status says whether it still works
        ),
    ],
)
def test_r3(extra: list[Any], ev: Any, want: str) -> None:
    assert checks(day_orders() + extra, ev)["R3"] == want


@pytest.mark.parametrize(
    ("ev", "control", "build", "want"),
    [
        (evidence(eod={**EOD, "mismatches": 2}), (), True, "FAIL"),
        (evidence(reconcile_block=True), (), True, "FAIL"),
        (
            evidence(),
            ({"type": "disarm", "ts": "2026-12-23T21:46:00Z", "reason_code": "RECONCILE_MISMATCH"},),
            True,
            "FAIL",
        ),
        (evidence(eod=None), (), True, "FAIL"),  # the job did not run, on a build that writes the file
        (evidence(eod=None), (), False, "UNKNOWN"),  # a build before execution #47
        (evidence(eod={**EOD, "mismatches": None}), (), True, "UNKNOWN"),
        (evidence(eod={**EOD, "date": "2026-12-22"}), (), True, "UNKNOWN"),
        (evidence(eod="unreadable"), (), True, "UNKNOWN"),
    ],
)
def test_r4(ev: Any, control: Any, build: bool, want: str) -> None:
    assert checks(ev=ev, control=control, build=build)["R4"] == want


@pytest.mark.parametrize(
    ("pager", "want"),
    [
        ({"ny_date": "2026-12-23", "channels": {"telegram": "accepted", "pushover": "refused"}}, "FAIL"),
        ({"ny_date": "2026-12-22", "channels": {"telegram": "accepted", "pushover": "accepted"}}, "FAIL"),  # stale
        (None, "UNKNOWN"),
        ("unreadable", "UNKNOWN"),
        (PAGER, "UNKNOWN"),  # passed, but no page's channel is recorded (execution #47: channel null)
    ],
)
def test_r5(pager: Any, want: str) -> None:
    assert checks(ev=evidence(pager_check=pager))["R5"] == want
