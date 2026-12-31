"""QD-EXP-0004, the armed paper sessions: the gates, the arming that counts, R6, gateway refusals, exits, the cascade
and the verdict. Pure functions over staged facts; times are placeholders, and no figure, symbol or price appears."""

from __future__ import annotations

import datetime as dt
import re
from pathlib import Path
from typing import Any

import pytest

from quantdesk_research.registry import load_records
from quantdesk_research.rehearsal import armed as armed_mod
from quantdesk_research.rehearsal.armed import (
    CHECKS,
    WINDOW_BARS,
    ArmedError,
    Diff,
    armed_at,
    arming,
    cascade,
    disarms,
    exit_bar,
    exit_status,
    explained_at,
    gate,
    latch_loss,
    owner_disarmed_before,
    r6,
    refusal_status,
    same_exit_bar,
    verdict,
)

DAY = dt.date(2026, 12, 23)
# the session's span: the previous session's close (16:00 New York on 22 Dec) to its own close
SPAN = (
    dt.datetime(2026, 12, 22, 16, 0, tzinfo=armed_mod.NY),
    dt.datetime(2026, 12, 23, 16, 0, tzinfo=armed_mod.NY),
)
SHA = "b" * 64
FIRST, LAST = dt.time(10, 0), dt.time(14, 30)


def ny(hhmm: str, day: dt.date = DAY) -> dt.datetime:
    h, m = hhmm.split(":")
    return dt.datetime(day.year, day.month, day.day, int(h), int(m), tzinfo=dt.timezone(dt.timedelta(hours=-5)))


def utc(hhmm: str) -> str:
    return ny(hhmm).astimezone(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---- gates -------------------------------------------------------------------------------------------------------


def _records(repo_root: Path, status: dict[str, str], sha: Any = SHA) -> list[Any]:
    recs, _ = load_records(repo_root)
    out = []
    for r in recs:
        if r.id in status:
            r = r.__class__(**{**r.__dict__, "status": status[r.id]})
        if r.id == "QD-EXP-0004":
            r.meta["paper_figures_sha256"] = sha
        out.append(r)
    return out


ALL = {"QD-EXP-0004": "ACCEPTED", "QD-DEC-0004": "ACCEPTED", "QD-DEC-0005": "ACCEPTED"}


def test_the_gate_opens_only_with_all_three_records_accepted_and_the_hash_written(repo_root: Path) -> None:
    assert gate(_records(repo_root, ALL)) == SHA
    for rid in ALL:
        with pytest.raises(ArmedError, match=rid):
            gate(_records(repo_root, {**ALL, rid: "PROPOSED"}))
    for bad in (None, "abc", SHA.upper()):
        with pytest.raises(ArmedError, match="paper_figures_sha256"):
            gate(_records(repo_root, ALL, bad))


def test_the_real_registry_opens_the_gate_only_as_the_owner_accepted_it(repo_root: Path) -> None:
    recs, _ = load_records(repo_root)
    by_id = {r.id: r for r in recs}
    if all(by_id[rid].status == "ACCEPTED" for rid in ALL):
        assert gate(recs) == by_id["QD-EXP-0004"].meta["paper_figures_sha256"]  # the owner's own hash
    else:
        with pytest.raises(ArmedError):
            gate(recs)


# ---- the arming that counts ----------------------------------------------------------------------------------------


def arm(issued: str, expires: str, env: str | None = "paper") -> dict[str, Any]:
    d: dict[str, Any] = {"type": "arm", "issued_at": utc(issued), "expires_at": utc(expires)}
    if env is not None:
        d["env"] = env
    return d


def disarm(at: str) -> dict[str, Any]:
    return {"type": "disarm", "ts": utc(at)}


@pytest.mark.parametrize(
    ("rows", "want"),
    [
        ([arm("09:00", "16:30")], "armed"),
        ([arm("10:00", "14:31")], "armed"),
        ([arm("10:01", "16:30")], "partial"),  # issued after first_entry
        ([arm("09:00", "14:30")], "partial"),  # expires at last_entry, not after
        ([arm("09:00", "16:30"), disarm("12:00")], "partial"),
        ([arm("09:00", "16:30", env="live")], "none"),
        ([arm("09:00", "16:30", env=None)], "none"),  # an older core's arm, no env
        ([arm("15:00", "16:30")], "none"),
        ([], "none"),
        ([arm("09:00", "11:00"), arm("10:59", "16:30")], "armed"),  # two armings that join cover the window
    ],
)
def test_an_arming_counts_only_under_env_paper_and_must_cover_the_entry_window(
    rows: list[dict[str, Any]], want: str
) -> None:
    assert arming(rows, DAY, FIRST, LAST) == want


def test_an_unreadable_control_record_is_refused() -> None:
    with pytest.raises(ArmedError):
        arming([{"type": "arm", "env": "paper"}], DAY, FIRST, LAST)


# ---- R6 ------------------------------------------------------------------------------------------------------------


def eq(**over: bool) -> dict[str, bool]:
    fields = (
        "budgets",
        "per_trade_max_loss_usd",
        "per_day_max_loss_usd",
        "per_week_max_loss_usd",
        "max_positions",
        "max_gross_usd",
    )
    return {f: over.get(f, True) for f in fields}


@pytest.mark.parametrize(
    ("figures", "want"),
    [
        ({"sha256": SHA, "armings": [{"issued_at": "x", "equal": eq()}]}, ("PASS", [])),
        (
            {"sha256": SHA, "armings": [{"issued_at": "x", "equal": eq(max_positions=False)}]},
            ("FAIL", ["max_positions"]),
        ),
        ({"sha256": "c" * 64, "armings": [{"issued_at": "x", "equal": eq()}]}, ("FAIL", ["sha256"])),
        ({"missing": True}, ("UNKNOWN", [])),
        ({"unreadable": True}, ("UNKNOWN", [])),
        (None, ("UNKNOWN", [])),
        ({"sha256": SHA, "armings": []}, ("UNKNOWN", [])),  # nothing to compare
        (
            {"sha256": SHA, "armings": [{"issued_at": "x", "equal": {"budgets": True}}]},
            ("UNKNOWN", []),
        ),  # a field short
    ],
)
def test_r6_compares_the_staged_hash_and_booleans_never_a_figure(figures: Any, want: tuple[str, list[str]]) -> None:
    assert r6(figures, SHA, snapshots=PAPER_SNAPSHOTS) == want


PAPER_SNAPSHOTS = [{"env": "paper", "n": 412}]
FIG_OK = {"sha256": SHA, "armings": [{"issued_at": "x", "equal": eq()}]}


@pytest.mark.parametrize(
    ("snapshots", "want"),
    [
        (PAPER_SNAPSHOTS, ("PASS", [])),
        ([{"env": "paper", "n": 1}, {"env": "live", "n": 2}], ("FAIL", ["snapshot_env"])),  # any live snapshot
        ([{"env": "paper", "n": 5}, {"env": None, "n": 1}], ("UNKNOWN", [])),  # an @1 snapshot: env unknown
        ([], ("UNKNOWN", [])),  # none staged for the day
        (None, ("UNKNOWN", [])),  # postgres not read
        ([{"env": "paper", "n": 0}], ("UNKNOWN", [])),  # a count that proves nothing
        ([{"env": "paper"}], ("UNKNOWN", [])),
        ([{"env": "paper", "n": True}], ("UNKNOWN", [])),
        (["paper"], ("UNKNOWN", [])),
        ([{"env": "demo", "n": 3}], ("FAIL", ["snapshot_env"])),
    ],
)
def test_r6_passes_only_when_every_staged_snapshot_of_the_day_says_paper(
    snapshots: Any, want: tuple[str, list[str]]
) -> None:
    assert r6(FIG_OK, SHA, snapshots=snapshots) == want


def test_r6_a_live_snapshot_fails_beside_a_differing_figure_and_unknown_figures_never_hide_it() -> None:
    bad = {"sha256": SHA, "armings": [{"issued_at": "x", "equal": eq(max_positions=False)}]}
    live = [{"env": "live", "n": 1}]
    assert r6(bad, SHA, snapshots=live) == ("FAIL", ["max_positions", "snapshot_env"])
    assert r6(None, SHA, snapshots=live) == ("FAIL", ["snapshot_env"])
    assert r6(bad, SHA, snapshots=None) == ("FAIL", ["max_positions"])


# ---- gateway refusals -----------------------------------------------------------------------------------------------

EXPLAINED = frozenset({"NOT_ARMED", "MAX_POSITIONS", "LATCH_DAY"})


@pytest.mark.parametrize(
    ("codes", "complete", "want"),
    [
        (["MAX_POSITIONS"], True, "explained"),
        (["MAX_POSITIONS", "LATCH_DAY"], True, "explained"),
        (["MAX_POSITIONS", "BROKER_VIEW_STALE"], True, "unexplained"),
        (["LATCH_UNPROTECTED"], True, "unexplained"),
        (["max_positions"], True, "unexplained"),  # exact upper-case name only
        ([], True, "unexplained"),  # no code: a fill that never came is unexplained
        (["MAX_POSITIONS"], False, "unknown"),  # only the first code is journaled: the rest may be defects
        (["BROKER_VIEW_STALE"], False, "unexplained"),  # one defect code is enough
        (["DISARMED_LATCH", "LATCH_UNREADABLE"], True, "unexplained"),  # an unreadable latch is never a real one
        (["PAGE_LOST"], True, "unexplained"),  # a fault of QuantDesk or its dependencies
    ],
)
def test_a_refusal_is_explained_only_when_every_code_is_in_the_table(
    codes: list[str], complete: bool, want: str
) -> None:
    assert refusal_status(codes, EXPLAINED, complete=complete) == want


# ---- exits ---------------------------------------------------------------------------------------------------------


def test_the_exit_bar_holds_its_start_and_is_named_by_its_end() -> None:
    assert exit_bar(ny("10:04")) == ny("10:06")
    assert exit_bar(ny("10:05") + dt.timedelta(seconds=59)) == ny("10:06")
    assert exit_bar(ny("10:06")) == ny("10:08")


@pytest.mark.parametrize("reason", ["time", "target", "broker-stop"])
@pytest.mark.parametrize(
    ("qd", "lab", "same"),
    [
        ("10:06", "10:06", True),
        ("10:06", "10:08", True),  # the paper desk's poll saw it one bar later: N = 1
        ("10:06", "10:10", False),  # two bars later
        ("10:06", "10:04", False),  # the paper desk's time is never before the fill
    ],
)
def test_exits_are_in_one_asymmetric_window_for_every_reason(reason: str, qd: str, lab: str, same: bool) -> None:
    assert same_exit_bar(reason, ny(qd), ny(lab)) is same


def test_the_window_is_one_bar_from_the_paper_desks_poll() -> None:
    assert WINDOW_BARS == 1


@pytest.mark.parametrize(
    ("qd", "lab", "codes", "want"),
    [
        (("time", "10:06"), ("time", "10:08"), set(), ("same", None)),
        (("time", "10:06"), ("target", "10:06"), set(), ("unexplained", None)),
        (("broker-stop", "10:06"), ("premium", "10:08"), {"option_resting_stop"}, ("explained", "option_resting_stop")),
        (
            ("broker-stop", "10:06"),
            ("premium", "11:00"),
            {"option_resting_stop"},
            ("unexplained", None),
        ),  # out of window
        (("broker-stop", "10:06"), ("premium", "10:08"), set(), ("unexplained", None)),  # the code not accepted
        (("broker-stop", "10:06"), ("target", "10:06"), {"option_resting_stop"}, ("unexplained", None)),
        (("flatten", "10:06"), ("time", "10:20"), {"flat_deadline"}, ("explained", "flat_deadline")),
        (("flatten", "10:06"), (None, None), {"flat_deadline"}, ("explained", "flat_deadline")),
        (
            ("flatten", "10:20"),
            ("time", "10:06"),
            {"flat_deadline"},
            ("unexplained", None),
        ),  # not before the paper exit
        ((None, None), ("time", "10:06"), {"collared_exit"}, ("unexplained", None)),  # no journal proof
        # no broker fill time (execution journals it only from #47): the reasons are still compared
        (("time", None), ("target", "10:06"), set(), ("unexplained", None)),  # a reason mismatch fails with no time
        (("time", None), ("time", "10:06"), set(), ("unknown", None)),  # same reason: only the bar needs the time
        (("broker-stop", None), ("premium", "10:08"), {"option_resting_stop"}, ("unknown", None)),  # needs the bar
        (("flatten", None), ("time", "10:20"), {"flat_deadline"}, ("unknown", None)),  # needs the bar
        (("flatten", None), (None, None), {"flat_deadline"}, ("explained", "flat_deadline")),  # no bar to compare
        (("time", None), (None, None), set(), ("unexplained", None)),
    ],
)
def test_the_exit_table(qd: tuple[Any, Any], lab: tuple[Any, Any], codes: set[str], want: tuple[str, Any]) -> None:
    q = (qd[0], ny(qd[1]) if qd[1] else None)
    p = (lab[0], ny(lab[1]) if lab[1] else None)
    assert exit_status(q, p, frozenset(codes)) == want


def test_an_unfilled_collared_exit_is_explained_only_with_journal_proof() -> None:
    got = exit_status((None, None), ("time", ny("10:06")), frozenset({"collared_exit"}), collared_unfilled=True)
    assert got == ("explained", "collared_exit")


def test_flatten_on_expiry_day_is_explained_by_expiry_cutoff() -> None:
    got = exit_status(("flatten", ny("10:06")), (None, None), frozenset({"expiry_cutoff"}), expires_today=True)
    assert got == ("explained", "expiry_cutoff")


# ---- cascade -------------------------------------------------------------------------------------------------------


def d(
    root: str,
    t: str,
    kind: str,
    status: str,
    key: str,
    coded: bool = False,
    seq: int | None = None,
    one_sided: bool = False,
) -> Diff:
    return Diff(root, ny(t), kind, status, ny(key), coded=coded, seq=seq, one_sided=one_sided)


def test_the_cascade_folds_only_one_sided_explained_differences_until_an_entry_decision_intervenes() -> None:
    d1 = d("A", "10:04", "entry", "explained", "10:04", coded=True)
    d2 = d("A", "10:40", "entry", "explained", "10:40", one_sided=True)  # a later key, no entry between: folded
    d3 = d("A", "11:30", "entry", "explained", "11:30", one_sided=True)  # an entry decision at 11:00 between
    d4 = d("B", "10:30", "entry", "explained", "10:30", one_sided=True)  # another root: its own
    runs = cascade([d1, d2, d3, d4], entry_decisions={"A": [ny("10:04"), ny("10:40"), ny("11:00")], "B": []})
    assert [(r.first, len(r.attributed), r.status) for r in runs] == [
        (d1, 1, "explained"),
        (d3, 0, "explained"),
        (d4, 0, "explained"),
    ]


def test_the_auditors_case_explained_then_unexplained_then_unknown_exits_are_three_runs() -> None:
    """An explained exit, an unexplained exit, an unknown exit on one root: never one explained run (it would pass)."""
    d1 = d("A", "10:20", "exit", "explained", "10:04")
    d2 = d("A", "10:40", "exit", "unexplained", "10:30")
    d3 = d("A", "11:00", "exit", "unknown", "10:50")
    runs = cascade([d1, d2, d3], entry_decisions={"A": []})
    assert [(r.status, len(r.attributed)) for r in runs] == [("explained", 0), ("unexplained", 0), ("unknown", 0)]
    assert (
        verdict(
            "armed", dict.fromkeys(CHECKS, "PASS"), [r.status for r in runs], inputs_missing=False, fault_disarm=False
        )
        == "fail"
    )


@pytest.mark.parametrize(
    ("kind", "status", "one_sided"),
    [
        ("entry", "unexplained", True),  # an unexplained difference keeps its own status
        ("entry", "unknown", True),  # so does an unknown one
        ("fill", "explained", False),  # a fill difference at the next key is never folded
        ("exit", "explained", False),  # an exit both desks made is not one-sided
    ],
)
def test_only_a_one_sided_explained_difference_is_folded(kind: str, status: str, one_sided: bool) -> None:
    d1 = d("A", "10:04", "entry", "explained", "10:04", coded=True)
    d2 = d("A", "10:20", kind, status, "10:10", one_sided=one_sided)
    runs = cascade([d1, d2], entry_decisions={"A": []})
    assert [(r.status, len(r.attributed)) for r in runs] == [("explained", 0), (status, 0)]


def test_rule_b_wins_a_coded_difference_is_never_attributed() -> None:
    """An explained refusal first, then a refusal with a defect code: the defect stands on its own and fails."""
    d1 = d("A", "10:04", "entry", "explained", "10:04", coded=True)
    d2 = d("A", "10:06", "entry", "unexplained", "10:06", coded=True)
    runs = cascade([d1, d2], entry_decisions={"A": []})
    assert [r.status for r in runs] == ["explained", "unexplained"]


def test_never_attributed_to_an_earlier_key() -> None:
    d1 = d("A", "10:20", "entry", "explained", "10:10", coded=True)
    d2 = d("A", "10:22", "entry", "explained", "10:04", one_sided=True)  # its key is earlier than D1's
    assert [len(r.attributed) for r in cascade([d1, d2], entry_decisions={"A": []})] == [0, 0]


def test_a_different_setup_or_side_at_the_same_bar_is_never_attributed() -> None:
    """The auditor's case: a derived difference at the same signal bar, another setup, is its own run."""
    d1 = Diff("A", ny("10:04"), "entry", "explained", ny("10:04"), coded=True, key=("s1", "call"))
    d2 = Diff("A", ny("10:04"), "entry", "explained", ny("10:04"), key=("s2", "call"), one_sided=True)
    d3 = Diff("A", ny("10:04"), "entry", "explained", ny("10:04"), key=("s1", "put"), one_sided=True)
    runs = cascade([d1, d2, d3], entry_decisions={"A": []})
    assert [len(r.attributed) for r in runs] == [0, 0, 0]


def test_the_same_key_is_attributed() -> None:
    d1 = Diff("A", ny("10:04"), "entry", "unexplained", ny("10:04"), coded=True, key=("s1", "call"))
    d2 = Diff("A", ny("10:20"), "entry", "explained", ny("10:04"), key=("s1", "call"), one_sided=True)
    assert [(r.status, len(r.attributed)) for r in cascade([d1, d2], entry_decisions={"A": []})] == [("unexplained", 1)]


def test_ties_order_by_seq_then_key() -> None:
    a = d("A", "10:04", "entry", "unexplained", "10:04", coded=True, seq=9)
    b = d("A", "10:04", "entry", "explained", "10:04", coded=True, seq=3)
    runs = cascade([a, b], entry_decisions={"A": []})
    assert [r.first for r in runs] == [b, a]


# ---- verdict -------------------------------------------------------------------------------------------------------


OK = {f"R{i}": "PASS" for i in range(1, 7)}


@pytest.mark.parametrize(
    ("armed", "checks", "runs", "missing", "want"),
    [
        ("none", {}, [], False, "not_armed"),
        ("armed", OK, ["explained"], False, "pass"),
        ("armed", {"R6": "PASS"}, ["explained"], False, "insufficient"),  # R1 to R5 missing: never a pass
        ("armed", {**OK, "R3": "pass"}, [], False, "insufficient"),  # not exactly PASS
        ("armed", {**OK, "R3": "ok"}, [], False, "insufficient"),
        ("armed", {**OK, "R7": "FAIL"}, [], False, "pass"),  # only R1 to R6 are the checks
        ("armed", {**OK, "R6": "FAIL"}, [], False, "fail"),
        ("armed", {**OK, "R2": "REVIEW"}, [], False, "fail"),  # the record reads REVIEW as FAIL
        ("armed", OK, ["unexplained"], False, "fail"),
        ("armed", {**OK, "R1": "UNKNOWN"}, ["explained"], False, "insufficient"),
        ("armed", OK, ["unknown"], False, "insufficient"),
        ("armed", OK, ["maybe"], False, "insufficient"),  # a run status not in the list
        ("armed", OK, [], True, "insufficient"),
        ("partial", OK, [], False, "insufficient"),
        ("partial", {**OK, "R6": "FAIL"}, [], False, "fail"),
        ("covered", OK, [], False, "insufficient"),  # an arming value not in the list
    ],
)
def test_one_verdict_list(armed: str, checks: dict[str, str], runs: list[str], missing: bool, want: str) -> None:
    assert verdict(armed, checks, runs, inputs_missing=missing, fault_disarm=False) == want


@pytest.mark.parametrize("armed", ["none", "partial", "armed"])
def test_a_fault_disarm_fails_and_is_never_not_armed(armed: str) -> None:
    """A disarm cuts the journal's arming, so a fault disarm in the window would otherwise read as not_armed."""
    assert verdict(armed, OK, ["explained"], inputs_missing=False, fault_disarm=True) == "fail"


# ---- explained for one refusal ---------------------------------------------------------------------------------------

LATCHY = frozenset({"MAX_POSITIONS", "NOT_ARMED", "DISARMED_LATCH", "LATCH_DAY"})


def test_not_armed_is_explained_only_after_an_owner_disarm() -> None:
    """A restore refused after a restart leaves a bare NOT_ARMED with no owner disarm: unexplained. After the owner's
    own disarm (the api's audit log) it is his decision: explained."""
    recs = [arm("09:55", "15:00")]
    assert armed_at(recs, ny("11:00")) and not armed_at(recs, ny("15:30"))
    audit = [audit_row("arm", "09:55"), audit_row("disarm", "11:00", reason="OWNER")]
    assert owner_disarmed_before(audit, ny("11:30")) and not owner_disarmed_before(audit, ny("10:30"))
    assert not owner_disarmed_before(None, ny("11:30"))  # the audit rows not staged: not explained
    assert not owner_disarmed_before([audit_row("disarm", "11:00", actor="execution", reason="LATCH")], ny("11:30"))
    rearmed = [*audit, audit_row("arm", "11:10")]
    assert not owner_disarmed_before(rearmed, ny("11:30"))
    after = explained_at(LATCHY, owner_disarmed=True, execution_version="v1", latch_builds=frozenset({"v1"}))
    none = explained_at(LATCHY, owner_disarmed=False, execution_version="v1", latch_builds=frozenset({"v1"}))
    assert refusal_status(["NOT_ARMED"], after, complete=True) == "explained"
    assert refusal_status(["NOT_ARMED"], none, complete=True) == "unexplained"


def test_a_disarm_ends_the_arming_for_not_armed() -> None:
    recs = [arm("09:55", "15:00"), {"type": "disarm", "ts": ny("11:00").isoformat()}]
    assert armed_at(recs, ny("10:30")) and not armed_at(recs, ny("11:30"))


@pytest.mark.parametrize(
    ("version", "builds", "want"),
    [
        ("abc", frozenset({"abc"}), "explained"),  # a build with #48
        ("old", frozenset({"abc"}), "unexplained"),  # a build without it
        (None, frozenset({"abc"}), "unexplained"),  # execution's version not staged
        ("abc", frozenset(), "unexplained"),  # #48's merge commit not yet known
    ],
)
def test_latch_codes_are_explained_only_on_a_build_with_48(
    version: str | None, builds: frozenset[str], want: str
) -> None:
    ex = explained_at(LATCHY, owner_disarmed=True, execution_version=version, latch_builds=builds)
    assert refusal_status(["DISARMED_LATCH", "LATCH_DAY"], ex, complete=True) == want
    assert refusal_status(["MAX_POSITIONS"], ex, complete=True) == "explained"


def test_both_known_build_sets_name_the_same_execution_image() -> None:
    from quantdesk_research.rehearsal.armed import EVIDENCE_BUILDS, LATCH_BUILDS

    assert LATCH_BUILDS == EVIDENCE_BUILDS


# Every execution image the scorer knows, oldest first. A new release adds one line here and one in LATCH_BUILDS.
KNOWN_IMAGES = (
    "sha256:4c3ef265c7fb5b0f6c3f1a74a97cb1f3c8076ead884068a186515ffcbad47d07",  # 06194b5
    "sha256:3020a711ed037d0002763c4d8b24857fdaee01783840d1c2b1ddcfbffded9c95",  # 30b4d4c4
    "sha256:d4e0bce896d1b149faa241b065a39dc0295255d1f65725733a99c27f0d88c47a",  # a7a76338
)


def test_a_new_execution_image_stands_beside_the_earlier_ones() -> None:
    """QD-EXP-0005 rule 13: a new release's digest is added beside the old ones, never in their place, so that a night
    held on an old image is still scored as it was."""
    from quantdesk_research.rehearsal.armed import EVIDENCE_BUILDS, LATCH_BUILDS

    for builds in (LATCH_BUILDS, EVIDENCE_BUILDS):
        assert builds == set(KNOWN_IMAGES)
    assert all(re.fullmatch(r"sha256:[0-9a-f]{64}", d) for d in KNOWN_IMAGES)


# ---- disarms ---------------------------------------------------------------------------------------------------------


def audit_row(action: str, at: str, actor: str = "owner", reason: str | None = None) -> dict[str, Any]:
    """The api's audit row as qd-rehearsal stages it: action, ts, actor kind and a disarm's reason only."""
    return {"action": action, "ts": utc(at), "actor_kind": actor, "reason": reason if action == "disarm" else None}


def jdisarm(at: str, reason: str) -> dict[str, Any]:
    """Execution's own disarm as staged (gateway.disarm: control@1 type, ts, reason_code; actor always execution, an
    unknown code written as OWNER). The owner's disarm through the api is never in execution's journal: execution only
    sees the arming gone (gateway._read_arm), so it lives in the api's audit rows."""
    return {"type": "disarm", "ts": utc(at), "reason_code": reason}


@pytest.mark.parametrize(
    ("rows", "latch_loss", "want"),
    [
        ([], False, "none"),
        ([jdisarm("11:00", "LATCH")], True, "none"),  # a loss latch, told apart from an unreadable one
        ([jdisarm("11:00", "LATCH")], False, "fault"),  # a latch that could be an unreadable file
        ([jdisarm("11:00", "OWNER")], True, "fault"),  # execution's fallback for a code it does not know
        ([{"type": "disarm", "ts": utc("11:00")}], True, "fault"),  # no reason_code
        ([jdisarm("11:00", "JOURNAL_FAILURE")], True, "fault"),
        ([jdisarm("09:20", "RECONCILE_MISMATCH")], True, "fault"),  # before the window: it holds until cleared
        ([jdisarm("14:45", "CLOCK_SKEW")], True, "fault"),  # after the window: a fault that session day still fails
        ([jdisarm("16:00", "CLOCK_SKEW")], True, "fault"),  # at the close: still the session's
        # after the close (the 16:50 end-of-day reconcile included): the next session's span; R4 reads this day's
        ([jdisarm("16:50", "RECONCILE_MISMATCH")], True, "none"),
        # before the previous session's close: the previous session's
        ([{"type": "disarm", "ts": "2026-12-22T15:00:00Z", "reason_code": "CLOCK_SKEW"}], True, "none"),
        ([{"type": "disarm", "ts": "2026-12-22T21:00:00Z", "reason_code": "CLOCK_SKEW"}], True, "none"),  # at 16:00
        # the evening before (20:30 New York on 22 Dec), inside an arming taken that evening: this session's
        ([{"type": "disarm", "ts": "2026-12-23T01:30:00Z", "reason_code": "JOURNAL_FAILURE"}], True, "fault"),
        ([{"type": "disarm", "ts": "2026-12-22T21:00:01Z", "reason_code": "CLOCK_SKEW"}], True, "fault"),
        # 20:30 New York on the session day itself: after its close, the next session's
        ([{"type": "disarm", "ts": "2026-12-24T01:30:00Z", "reason_code": "CLOCK_SKEW"}], True, "none"),
        ([jdisarm("11:00", "CONTRACT_MISMATCH"), jdisarm("11:01", "LATCH")], True, "fault"),
    ],
)
def test_a_fault_disarm_at_any_time_of_the_session_s_span_fails(rows: list[Any], latch_loss: bool, want: str) -> None:
    recs = [arm("09:00", "16:30"), *rows]
    assert disarms(recs, SPAN, latch_loss=latch_loss) == want


CLEAN_EV: dict[str, Any] = {"latch_unprotected": None, "pages": [], "deliveries": {"serve": [], "job": None}}


@pytest.mark.parametrize(
    ("codes", "ev", "build", "want"),
    [
        ({"LATCH_DAY"}, CLEAN_EV, True, True),  # a loss latch execution named, nothing standing
        ({"LATCH_WEEK"}, CLEAN_EV, True, True),
        ({"LATCH_ENGINE"}, CLEAN_EV, True, True),
        ({"LATCH_CORRELATED"}, CLEAN_EV, True, True),
        ({"LATCH_DAY"}, CLEAN_EV, False, False),  # a build that cannot tell an unreadable latch apart
        (set(), CLEAN_EV, True, False),  # no latch named: never assumed a loss
        ({"LATCH_UNPROTECTED"}, CLEAN_EV, True, False),  # a standing latch is a fault
        ({"LATCH_STOP_SLIPPAGE"}, CLEAN_EV, True, False),
        ({"LATCH_DAY", "LATCH_UNREADABLE"}, CLEAN_EV, True, False),
        ({"LATCH_DAY"}, {**CLEAN_EV, "latch_unprotected": {"code": "UNPROTECTED", "at": "x"}}, True, False),
        ({"LATCH_DAY"}, {**CLEAN_EV, "latch_unprotected": "unreadable"}, True, False),
        (
            {"LATCH_DAY"},
            {
                **CLEAN_EV,
                "pages": [{"event": "page", "code": "LATCH_STOP_SLIPPAGE", "ts": "2026-12-23T15:00:00+00:00"}],
            },
            True,
            False,
        ),
        ({"LATCH_DAY"}, {**CLEAN_EV, "pages": "unreadable"}, True, False),
        ({"LATCH_DAY"}, None, True, False),  # no evidence staged
        ({"LATCH_DAY"}, {**CLEAN_EV, "deliveries": None}, True, False),  # the delivery latches not staged
        ({"LATCH_DAY"}, {**CLEAN_EV, "deliveries": {"serve": None, "job": None}}, True, False),  # gateway's absent
    ],
)
def test_a_latch_disarm_is_a_loss_only_when_execution_named_a_loss_latch_and_nothing_standing(
    codes: set[str], ev: Any, build: bool, want: bool
) -> None:
    assert latch_loss(codes, ev, build_ok=build) is want
