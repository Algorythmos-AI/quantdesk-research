"""R1 to R5 of QD-EXP-0004 (infra design section 19.2) from execution #47's evidence, as qd-rehearsal stages it."""

from __future__ import annotations

import datetime as dt
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from quantdesk_research.rehearsal.armed import robustness_checks

D = dt.date(2026, 12, 23)
NY = ZoneInfo("America/New_York")
# the previous session's close to the session's close
SPAN = (dt.datetime(2026, 12, 22, 16, 0, tzinfo=NY), dt.datetime(2026, 12, 23, 16, 0, tzinfo=NY))
CEIL = 30  # a test value only: the real ceiling is the owner's, null in the record until he accepts it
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
        "deliveries": {"serve": [], "job": None},
        "journal_chain_ok": True,
    }
    return {**e, **kw}


ARM = {"type": "arm", "env": "paper", "issued_at": "2026-12-23T14:00:00Z", "expires_at": "2026-12-23T21:00:00Z"}


def checks(orders: Any = None, ev: Any = "default", control: Any = (ARM,), build: bool = True) -> dict[str, str]:
    return robustness_checks(
        day_orders() if orders is None else orders,
        evidence() if ev == "default" else ev,
        list(control),
        D,
        span=SPAN,
        evidence_build=build,
        r1_ceiling_s=CEIL,
    )[0]


def test_a_clean_day_passes_every_check() -> None:
    assert checks() == {"R1": "PASS", "R2": "PASS", "R3": "PASS", "R4": "PASS", "R5": "PASS"}


def test_r1_reports_the_seconds_from_fill_to_resting_stop() -> None:
    got = robustness_checks(day_orders(), evidence(), [], D, span=SPAN, evidence_build=True, r1_ceiling_s=CEIL)
    assert got[1]["r1_seconds"] == [6]


def r1(orders: Any, ceiling: Any) -> str:
    return robustness_checks(orders, evidence(), [ARM], D, span=SPAN, evidence_build=True, r1_ceiling_s=ceiling)[0][
        "R1"
    ]


def late_stop(at: str) -> list[dict[str, Any]]:
    return [{**o, "ts": at} if o["event"] == "protected" else o for o in day_orders()]


@pytest.mark.parametrize(
    ("orders", "ceiling", "want"),
    [
        (day_orders(), None, "UNKNOWN"),  # the owner has not set the ceiling: never passed
        (day_orders(), 6, "PASS"),  # at the ceiling
        (day_orders(), 5, "FAIL"),  # one second over
        (late_stop("2026-12-23T15:44:30Z"), 30, "FAIL"),  # a stop rested 40 minutes after the fill
        (late_stop("2026-12-23T15:44:30Z"), None, "UNKNOWN"),
        (day_orders(), True, "UNKNOWN"),  # not a number of seconds
        (day_orders(), 0, "UNKNOWN"),
        (day_orders(), "30", "UNKNOWN"),
    ],
)
def test_r1_compares_every_fill_s_protected_time_with_the_owner_s_ceiling(orders: Any, ceiling: Any, want: str) -> None:
    assert r1(orders, ceiling) == want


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


def sent(code: str, ch: str = "pushover", ok: bool = True, date: str = "2026-12-23") -> dict[str, Any]:
    return {"code": code, "channel": ch, "accepted": ok, "ts": "2026-12-23T15:10:02+00:00", "date": date}


DISARM = {"type": "disarm", "ts": "2026-12-23T15:10:00Z", "reason_code": "LATCH"}
EVE_DISARM = {"type": "disarm", "ts": "2026-12-23T01:30:00Z", "reason_code": "JOURNAL_FAILURE"}
LATCHED = {"code": "UNPROTECTED", "at": "2026-12-23T15:10:00+00:00"}
PM = row("protect_missing", 20, "p1", "2026-12-23T15:20:00Z")


@pytest.mark.parametrize(
    ("orders", "ev", "control", "build", "want"),
    [
        (None, evidence(), (ARM,), True, "PASS"),
        (None, evidence(), (ARM,), False, "UNKNOWN"),  # a build before execution #47
        (
            None,
            evidence(pager_check={"ny_date": "2026-12-23", "channels": {"telegram": "refused"}}),
            (ARM,),
            True,
            "FAIL",
        ),
        (None, evidence(pager_check={**PAGER, "ny_date": "2026-12-22"}), (ARM,), True, "FAIL"),  # stale
        (None, evidence(pager_check=None), (ARM,), True, "UNKNOWN"),
        (None, evidence(pager_check="unreadable"), (ARM,), True, "UNKNOWN"),
        # a disarm needs its DISARMED_<code> page sent by some channel; a spooled copy is not a delivery
        (None, evidence(), (ARM, DISARM), True, "FAIL"),
        (
            None,
            evidence(deliveries={"serve": [sent("DISARMED_LATCH", ok=False)], "job": None}),
            (ARM, DISARM),
            True,
            "FAIL",
        ),
        (
            None,
            evidence(deliveries={"serve": [sent("DISARMED_LATCH", "telegram")], "job": None}),
            (ARM, DISARM),
            True,
            "PASS",
        ),
        (None, evidence(deliveries={"serve": None, "job": None}), (ARM, DISARM), True, "UNKNOWN"),
        # the evening before (20:30 New York on 22 Dec) is the session's: its page has that date's key
        (None, evidence(), (ARM, EVE_DISARM), True, "FAIL"),
        (
            None,
            evidence(deliveries={"serve": [sent("DISARMED_JOURNAL_FAILURE", date="2026-12-23")], "job": None}),
            (ARM, EVE_DISARM),
            True,
            "FAIL",
        ),  # a page of another date is not this disarm's
        (
            None,
            evidence(deliveries={"serve": [sent("DISARMED_JOURNAL_FAILURE", date="2026-12-22")], "job": None}),
            (ARM, EVE_DISARM),
            True,
            "PASS",
        ),
        (
            None,
            evidence(deliveries={"serve": [{**sent("DISARMED_LATCH"), "date": None}], "job": None}),
            (ARM, DISARM),
            True,
            "FAIL",
        ),  # a delivery with no date is not counted
        # before the previous session's close: the previous session's, not this one's
        (None, evidence(), (ARM, {**DISARM, "ts": "2026-12-22T20:59:59Z"}), True, "PASS"),
        (None, evidence(deliveries={"serve": "unreadable", "job": None}), (ARM,), True, "UNKNOWN"),
        (
            None,
            evidence(deliveries={"serve": None, "job": None}),
            (ARM,),
            True,
            "UNKNOWN",
        ),  # every input read for a PASS
        # only the session day's arms: an older live arm, long expired, is not this session's
        (
            None,
            evidence(),
            ({**ARM, "env": "live", "issued_at": "2026-12-15T14:00:00Z", "expires_at": "2026-12-15T21:00:00Z"}, ARM),
            True,
            "PASS",
        ),
        (
            None,
            evidence(),
            ({**ARM, "issued_at": "2026-12-15T14:00:00Z", "expires_at": "2026-12-15T21:00:00Z"},),
            True,
            "UNKNOWN",
        ),
        # the unprotected latch needs LATCH_UNPROTECTED
        (None, evidence(latch_unprotected=LATCHED), (ARM,), True, "FAIL"),
        (
            None,
            evidence(latch_unprotected=LATCHED, deliveries={"serve": [sent("LATCH_UNPROTECTED")], "job": None}),
            (ARM,),
            True,
            "PASS",
        ),
        # each trade with protect_missing needs a PROTECT_MISSING_T<n> page
        ([*day_orders(), PM], evidence(), (ARM,), True, "FAIL"),
        (
            [*day_orders(), PM],
            evidence(deliveries={"serve": [sent("PROTECT_MISSING_T1")], "job": None}),
            (ARM,),
            True,
            "PASS",
        ),
        # a page ledger `lost` line: a page no channel took
        (
            None,
            evidence(
                pages=[
                    {
                        "ts": "2026-12-23T15:00:00+00:00",
                        "proc": "serve",
                        "event": "lost",
                        "code": None,
                        "priority": None,
                        "channel": None,
                        "outcome": "lost",
                    }
                ]
            ),
            (ARM,),
            True,
            "FAIL",
        ),
        (None, evidence(pages="unreadable"), (ARM,), True, "UNKNOWN"),
        # the PAPER word: every arm taken that day is env paper
        (None, evidence(), ({**ARM, "env": "live"},), True, "FAIL"),
        (None, evidence(), (), True, "UNKNOWN"),
    ],
)
def test_r5(orders: Any, ev: Any, control: Any, build: bool, want: str) -> None:
    assert checks(orders, ev, control, build)["R5"] == want


@pytest.mark.parametrize("chain", [False, None, "unreadable"])
def test_r1_to_r5_are_unknown_unless_execution_s_journal_chain_verified(chain: Any) -> None:
    ev = evidence(journal_chain_ok=chain, reconcile_block=True)  # even an R4 FAIL is not read from a broken chain
    assert set(checks(ev=ev).values()) == {"UNKNOWN"}


@pytest.mark.parametrize(
    ("ev", "want"),
    [
        (evidence(pages=[{"event": "page", "code": "LATCH_UNPROTECTED", "ts": "2026-12-23T15:10:01+00:00"}]), "FAIL"),
        (
            evidence(
                deliveries={
                    "serve": [{"code": "LATCH_UNPROTECTED", "channel": "telegram", "accepted": False, "ts": "x"}],
                    "job": None,
                }
            ),
            "FAIL",
        ),
        (evidence(pages="unreadable"), "UNKNOWN"),
        (evidence(pages=None), "UNKNOWN"),
    ],
)
def test_r1_reads_the_unprotected_latch_s_page_so_a_removed_latch_file_cannot_hide_a_trip(ev: Any, want: str) -> None:
    assert checks(ev=ev)["R1"] == want


def with_ts(event: str, leg: str | None, ts: Any, **kw: Any) -> list[dict[str, Any]]:
    out = []
    for o in day_orders():
        if o["event"] == event and (leg is None or str(o["client_order_id"]).endswith(f"-{leg}")):
            o = {**o, "ts": ts, **kw}
        out.append(o)
    return out


@pytest.mark.parametrize(
    ("orders", "want"),
    [
        # a fill whose own time is missing, unreadable or has no zone is never dropped: UNKNOWN (fourth audit)
        (with_ts("fill", "e1", None), "UNKNOWN"),
        (with_ts("fill", "e1", "garbage", broker_filled_at=None), "UNKNOWN"),
        (with_ts("fill", "e1", "2026-12-23T15:04:31", broker_filled_at=None), "UNKNOWN"),
        (with_ts("protected", None, None), "UNKNOWN"),
        # a protect_missing with no time is still a missing stop
        ([*day_orders(), row("protect_missing", 20, None, None)], "FAIL"),  # type: ignore[arg-type]
    ],
)
def test_r1_never_drops_an_event_with_a_bad_time(orders: Any, want: str) -> None:
    assert checks(orders)["R1"] == want
