"""QD-EXP-0004's scorer read against a night the system arms by itself under the owner's standing grant.

Each test names what the scorer should say about such a night. The ones that describe a wanted behaviour the scorer
does not have yet fail today and are left failing; the ones beside them pin what must keep holding once it does.
Every staged row here is made up for the test (placeholders on 23 December 2026): no recorded session is read.
A field, value or code that does not exist yet is marked PROPOSED NAME where it is first written.
"""

from __future__ import annotations

import datetime as dt
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from quantdesk_research.rehearsal import armed, armed_job
from quantdesk_research.rehearsal.session import explanation
from tests import test_armed_job as T
from tests.test_automatic_from import accept_0007, dated
from tests.test_rehearsal import gates, lab_entry, line, qd_signal, tail

R = Path(T.__file__).resolve().parents[1]
# The good evidence, with the order service's own mark that the first automatic night was passed the evening before.
CLEAN = {**T.EVIDENCE_CLEAN, "auto_first_night": {"state": "passed", "ts": "2026-12-22T21:45:02+00:00"}}
STAGED_CHECKS = armed_job.robustness_staged  # R1 to R5 as the scorer itself reads them from the staged evidence


def night(
    tmp: Path, mp: pytest.MonkeyPatch, *, owner: dict[str, str] | None = None, **kw: Any
) -> tuple[int, dict[str, Any]]:
    """One staged day scored with R1 to R5 read from the staged evidence (no check is replaced): the good day of
    `test_armed_probes` unless `kw` says otherwise, on the first session of
    QD-EXP-0005. `owner`: values he writes in that record beyond the tests' own. Returns the command's
    exit code and the result it wrote."""
    mp.setattr(armed_job, "EVIDENCE_BUILDS", frozenset({T.D48}))
    mp.setattr(armed_job, "LATCH_BUILDS", frozenset({T.D48}))
    T.stage(tmp / "in", **{"orders": T.protected_day(), "evidence": CLEAN, **kw})
    code = T.go(tmp, dated(T.registry(tmp, R), **(owner or {})))
    return code, T.result(tmp)


def restage(base: Path, name: str, rows: list[Any]) -> None:
    """Rewrite one staged file and its count in the manifest, as the host script would have staged it."""
    (base / name).write_text(T.jl(rows))
    m = json.loads((base / "manifest.json").read_text())
    m["counts"][name] = len(rows)
    (base / "manifest.json").write_text(json.dumps(m) + "\n")


def staged(base: Path, name: str) -> list[Any]:
    return [json.loads(x) for x in (base / name).read_text().splitlines() if x.strip()]


# ---- 1. an arming the machine job made under the owner's standing grant ---------------------------------------------

GRANT_SEQ = 41
# The owner's standing yes as the api's audit log holds it (given once, days before the span the rows are staged for).
GRANT: dict[str, Any] = {
    "action": "standing_grant",  # PROPOSED NAME: the host script stages only `arm` and `disarm` rows today
    "ts": "2026-12-21T22:15:03.120000Z",
    "actor_kind": "owner",
    "reason": None,
    "env": "paper",
    "seq": GRANT_SEQ,  # PROPOSED NAME: the audit row's own number, so an arm row can name it
}
# The arm the machine job made on the night: the same record execution journaled (T.ARM), by another actor.
AUTO_ARM: dict[str, Any] = {
    "action": "arm",
    "ts": "2026-12-23T14:00:00.734512Z",
    "actor_kind": "auto",  # PROPOSED NAME: the host script stages this actor as `unknown` today
    "reason": None,
    "issued_at": "2026-12-23T14:00:00Z",
    "env": "paper",
    "grant_seq": GRANT_SEQ,  # PROPOSED NAME: the grant row this arming was made under
}
REVOKE: dict[str, Any] = {
    "action": "standing_revoke",  # PROPOSED NAME (staged): the owner took the grant back
    "ts": "2026-12-22T23:40:10.500000Z",
    "actor_kind": "owner",
    "reason": None,
    "env": "paper",
    "grant_seq": GRANT_SEQ,
}


def test_the_same_night_armed_by_the_owner_by_hand_passes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The control for the tests below: nothing differs from them but the api's audit rows."""
    code, doc = night(tmp_path, monkeypatch)
    assert (code, doc["verdict"], doc.get("disarm")) == (0, "pass", None)
    assert set(doc["checks"].values()) == {"PASS"}


def test_an_automatic_arm_under_the_owners_staged_grant_is_a_legitimate_arming(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Wanted: the grant row is staged, the arm row names it, execution took that arm on paper: the night is scored as
    an armed session like any other (here every check passes and both desks match, so `pass`), with no disarm fault."""
    code, doc = night(tmp_path, monkeypatch, audit=[GRANT, AUTO_ARM])
    assert doc.get("disarm") is None
    assert doc.get("armed") == "armed"
    assert (code, doc["verdict"]) == (0, "pass")


@pytest.mark.parametrize(
    "audit",
    [
        pytest.param([{**AUTO_ARM, "actor_kind": "unknown"}], id="as the host script stages the row today"),
        pytest.param([AUTO_ARM], id="no grant row staged"),
        pytest.param([GRANT, {**AUTO_ARM, "grant_seq": GRANT_SEQ - 1}], id="the arm names a row that is not staged"),
        pytest.param([GRANT, {k: v for k, v in AUTO_ARM.items() if k != "grant_seq"}], id="the arm names no grant"),
        pytest.param([{**GRANT, "actor_kind": "unknown"}, AUTO_ARM], id="the grant is not the owner's"),
        pytest.param([{**GRANT, "actor_kind": "auto"}, AUTO_ARM], id="the machine granted itself"),
        pytest.param([{**GRANT, "env": "live"}, AUTO_ARM], id="the grant is for another env"),
        pytest.param([GRANT, REVOKE, AUTO_ARM], id="the owner revoked the grant before the arm"),
    ],
)
def test_an_automatic_arm_without_a_valid_grant_reference_still_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, audit: list[Any]
) -> None:
    """Passes today and must keep passing: an arm that is not the owner's and names no valid grant of his is a fault.
    (The env and the revoke cases are this file's own reading of "valid"; the brief names only the reference.)"""
    code, doc = night(tmp_path, monkeypatch, audit=audit)
    assert (code, doc["verdict"]) == (1, "fail")


# ---- 2. more than one accepted execution build -------------------------------------------------------------------------

D_NEW = "sha256:" + "5" * 64  # a later execution image, added beside the one the source lists
D_UNLISTED = "sha256:" + "6" * 64


def on_build(tmp: Path, mp: pytest.MonkeyPatch, version: str, builds: frozenset[str]) -> tuple[str, str, str]:
    """A good day (R5 is read only on a known build) and a latch refusal (explained only on a known build), both on
    `version` with `builds` as both known-build sets: (the good day's verdict, its R5, the refusal's status)."""
    mp.setattr(armed_job, "EVIDENCE_BUILDS", builds)
    mp.setattr(armed_job, "LATCH_BUILDS", builds)
    T.stage(tmp / "good" / "in", orders=T.protected_day(), evidence=CLEAN, execution_version=version)
    T.go(tmp / "good", T.registry(tmp / "good", R), STAGED_CHECKS, mp)
    good = T.result(tmp / "good")
    T.stage(
        tmp / "latch" / "in",
        orders=T.refused(["DISARMED_LATCH", "LATCH_DAY"]),
        cplan=T.REFUSED_PLAN,
        execution_version=version,
    )
    T.go(tmp / "latch", T.registry(tmp / "latch", R), T.all_pass, mp)
    (refusal,) = T.result(tmp / "latch")["refusals"]
    return str(good["verdict"]), str(good["checks"]["R5"]), str(refusal["status"])


def test_a_second_execution_build_is_added_without_removing_the_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The mechanism as found: each known-build list is a set, so a build is added beside the ones already there.
    With the shipped digests plus one more, a session on any of them is honoured; one on a build not listed is not."""
    assert isinstance(armed.LATCH_BUILDS, frozenset) and isinstance(armed.EVIDENCE_BUILDS, frozenset)
    shipped = sorted(armed.LATCH_BUILDS | armed.EVIDENCE_BUILDS)
    both = frozenset({*shipped, D_NEW})
    assert len(both) == len(shipped) + 1
    for n, version in enumerate([*shipped, D_NEW]):
        assert on_build(tmp_path / f"listed{n}", monkeypatch, version, both) == ("pass", "PASS", "explained")
    assert on_build(tmp_path / "unlisted", monkeypatch, D_UNLISTED, both) == ("insufficient", "UNKNOWN", "unexplained")


# ---- 3. a signal the clone refused for a quote too old ----------------------------------------------------------------

CHANGES = {"quote_max_age": "x"}
STALE = "QUOTE_STALE"  # market-data's quality code for a quote older than its limit (quality.py)


def miss(armed_night: bool, reason: str, **fields: Any) -> dict[str, Any]:
    """A signal whose nearest contract was refused for `reason`, as the clone logs it: armed (only `contract` failed)
    or not armed (`off` for not-armed first, as QD-EXP-0003's days were)."""
    if armed_night:
        return qd_signal(
            failed=["contract"],
            why=None,
            reason="no-contract",
            gates=gates(off={"ok": True, "value": None}),
            contract_miss={"reason": reason, **fields},
        )
    return qd_signal(failed=["off", "contract"], gates=gates(), contract_miss={"reason": reason, **fields})


@pytest.mark.parametrize("armed_night", [True, False])
def test_todays_stale_quote_reason_is_explained_up_to_60_seconds(armed_night: bool) -> None:
    """The control: the reason the scorer knows, in both shapes, at the paper desk's limit and just over it."""
    assert explanation(miss(armed_night, "stale-quote", age_s=45.0), CHANGES) == ["quote_max_age"]
    assert explanation(miss(armed_night, "stale-quote", age_s=60), CHANGES) == ["quote_max_age"]
    assert explanation(miss(armed_night, "stale-quote", age_s=60.5), CHANGES) is None


def test_what_the_clone_writes_today_for_an_old_quote_is_not_explained() -> None:
    """`quote-not-usable` with no code and no age (the clone's line today) says nothing of why: never explained."""
    assert explanation(miss(True, "quote-not-usable"), CHANGES, stale_refusals=True) is None


@pytest.mark.parametrize("armed_night", [True, False])
# the youngest age is just over the 5 s the bot allows (QD-DEC-0001: "older than 5 seconds"): a younger "stale" quote
# cannot be the record's change and is pinned as unexplained in test_quote_refusal_scoring.py
@pytest.mark.parametrize("age", [5.01, 45.0, 60, 60.0])
def test_a_refusal_carrying_the_stale_code_and_an_age_of_at_most_60_seconds_is_explained(
    armed_night: bool, age: float
) -> None:
    """Wanted: the refusal names market-data's stale code and the quote's age; over 5 and at most 60 seconds is
    `quote_max_age`."""
    sig = miss(
        armed_night,
        "quote-not-usable",
        codes=[STALE],  # PROPOSED NAME: `contract_miss.codes`, market-data's quality codes of the refused quote
        age_s=age,  # PROPOSED NAME on this reason: today only `stale-quote` carries an age
    )
    assert explanation(sig, CHANGES, stale_refusals=True) == ["quote_max_age"]


@pytest.mark.parametrize(
    "fields",
    [
        pytest.param({"codes": [STALE], "age_s": 60.01}, id="just over 60 s"),
        pytest.param({"codes": [STALE], "age_s": 61.0}, id="61 s"),
        pytest.param({"codes": [STALE], "age_s": 3600}, id="an hour old"),
        pytest.param({"codes": ["QUOTE_CROSSED"], "age_s": 2.0}, id="crossed"),
        pytest.param({"codes": ["QUOTE_LOCKED"], "age_s": 2.0}, id="locked"),
        pytest.param({"codes": [], "age_s": 2.0}, id="halted: no quality code at all"),
        pytest.param({"age_s": 2.0}, id="no codes"),
        pytest.param({"codes": STALE, "age_s": 2.0}, id="codes not a list"),
        pytest.param({"codes": ["QUOTE_NO_TIME"], "age_s": 2.0}, id="another quality code"),
        pytest.param({"codes": [STALE]}, id="stale with no age"),
        pytest.param({"codes": [STALE], "age_s": None}, id="stale with a null age"),
        pytest.param({"codes": [STALE], "age_s": True}, id="stale with a boolean age"),
        pytest.param({"codes": [STALE], "age_s": "45"}, id="stale with a text age"),
        # this file's own choice, not the brief's: stale and something else is not the paper desk's limit alone
        pytest.param({"codes": [STALE, "QUOTE_CROSSED"], "age_s": 45.0}, id="stale and crossed"),
        pytest.param({"codes": [STALE, "QUOTE_LOCKED"], "age_s": 45.0}, id="stale and locked"),
    ],
)
@pytest.mark.parametrize("armed_night", [True, False])
def test_a_quote_refusal_that_is_not_a_stale_quote_of_at_most_60_seconds_is_not_explained(
    armed_night: bool, fields: dict[str, Any]
) -> None:
    """Passes today and must keep passing: the one word covers halted, crossed and locked quotes too."""
    assert explanation(miss(armed_night, "quote-not-usable", **fields), CHANGES, stale_refusals=True) is None


BAR2 = "11:10"


def untaken_night(tmp: Path, mp: pytest.MonkeyPatch, reason: str, **fields: Any) -> tuple[int, dict[str, Any]]:
    """The good day plus a second key the paper desk entered and the armed clone refused for its contract's quote,
    with the owner's yes on QD-EXP-0005 rule 15."""
    mp.setattr(armed_job, "EVIDENCE_BUILDS", frozenset({T.D48}))
    base = T.stage(tmp / "in", orders=T.protected_day(), evidence=CLEAN)
    restage(base, "lab.jsonl", [lab_entry("10:04"), lab_entry(BAR2), tail()])
    first = staged(base, "clone-decisions.jsonl")
    restage(base, "clone-decisions.jsonl", [*first, line(BAR2, [miss(True, reason, **fields)])])
    code = T.go(tmp, dated(T.registry(tmp, R), stale_refusal_is_quote_age="true"))
    return code, T.result(tmp)


def test_a_night_with_an_untaken_signal_for_todays_stale_quote_reason_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The control, end to end: the paper desk entered, the clone refused a 45 s old quote, the difference is listed
    as explained and the night passes."""
    code, doc = untaken_night(tmp_path, monkeypatch, "stale-quote", age_s=45.0)
    assert [(r["kind"], r["bar"], r["status"]) for r in doc["runs"]] == [("entry", BAR2, "explained")]
    assert (code, doc["verdict"]) == (0, "pass")


def test_a_night_with_an_untaken_signal_for_a_stale_code_of_45_seconds_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Wanted, end to end: the same night with the refusal written as the clone will write it."""
    code, doc = untaken_night(tmp_path, monkeypatch, "quote-not-usable", codes=[STALE], age_s=45.0)
    assert [(r["kind"], r["bar"], r["status"]) for r in doc["runs"]] == [("entry", BAR2, "explained")]
    assert (code, doc["verdict"]) == (0, "pass")


@pytest.mark.parametrize(
    "fields",
    [
        pytest.param({}, id="as the clone writes it today"),
        pytest.param({"codes": [STALE], "age_s": 60.01}, id="just over 60 s"),
        pytest.param({"codes": ["QUOTE_CROSSED"], "age_s": 2.0}, id="crossed"),
        pytest.param({"codes": ["QUOTE_LOCKED"], "age_s": 2.0}, id="locked"),
        pytest.param({"codes": [], "age_s": 2.0}, id="halted: no quality code at all"),
    ],
)
def test_a_night_with_an_untaken_signal_for_any_other_quote_refusal_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fields: dict[str, Any]
) -> None:
    code, doc = untaken_night(tmp_path, monkeypatch, "quote-not-usable", **fields)
    assert [(r["kind"], r["bar"], r["status"]) for r in doc["runs"]] == [("entry", BAR2, "unexplained")]
    assert (code, doc["verdict"]) == (1, "fail")


# ---- 4. a night the system decided not to arm --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "audit",
    [
        pytest.param([GRANT], id="the grant stands, no arm was made"),
        pytest.param([GRANT, REVOKE], id="the grant was revoked, no arm was made"),
    ],
)
def test_a_night_under_a_standing_grant_with_no_arm_is_not_armed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, audit: list[Any]
) -> None:
    """Passes today: the owner's grant row alone arms nothing, so the night is `not_armed` (exit 8), neither a fail
    nor a pass, and carries no disarm fault."""
    code, doc = night(tmp_path, monkeypatch, control=[], audit=audit, orders=[])
    assert (code, doc["verdict"], doc["armed"], doc.get("disarm")) == (8, "not_armed", "none", None)


# ---- 5. the first automatic night's one-trade cap ----------------------------------------------------------------------

# PROPOSED NAME: execution's refusal of every entry after the first on the first automatic night
CAP = "AUTO_FIRST_NIGHT_ONE_ENTRY"
LATER = [("11:10", "2026-12-23T16:10:20Z", "aaaaaaaaaaaaaaa1"), ("12:20", "2026-12-23T17:20:20Z", "aaaaaaaaaaaaaaa2")]


def register(root: Path, code: str) -> Path:
    """`code` added to the copy's QD-DEC-0005 the way the record lists a code: front matter and a table row."""
    p = root / "registry" / "records" / "decisions" / "QD-DEC-0005.md"
    text = p.read_text()
    entry = f'- code: {code}\n  why: "a test value"\n- code: MAX_POSITIONS\n'
    row = f"| `{code}` | `a test value` | a test value |\n| `MAX_POSITIONS` |"
    assert text.count("- code: MAX_POSITIONS\n") == 1 and text.count("| `MAX_POSITIONS` |") == 1
    p.write_text(text.replace("- code: MAX_POSITIONS\n", entry).replace("| `MAX_POSITIONS` |", row))
    return root


def capped_night(
    tmp: Path,
    mp: pytest.MonkeyPatch,
    code: str,
    registered: str | None = None,
    *,
    root: Path | None = None,
    edit: Callable[[list[Any]], list[Any]] = list,
    **staging: Any,
) -> tuple[int, Any]:
    """The good day's one trade, taken and matched, then two later signals both desks saw: the paper desk entered
    them, QuantDesk posted them and execution refused each with `code` before any leg. `root`: the registry to read
    (the tests' copy without it); `edit` changes the order rows, `staging` any other staged input."""
    mp.setattr(armed_job, "EVIDENCE_BUILDS", frozenset({T.D48}))
    orders = T.protected_day()
    for n, (_, ts, tail_hex) in enumerate(LATER):
        intent = f"qd-options_clone-20261223-{tail_hex}"
        row = T.ev("rejected", 31 + 2 * n, None, ts, reason_code=code, reason_codes=[code])
        orders += [{**T.ev("intent_received", 30 + 2 * n, None, ts), "intent_id": intent}, {**row, "intent_id": intent}]
    base = T.stage(tmp / "in", **{"orders": edit(orders), "evidence": CLEAN, **staging})
    entered = staged(base, "clone-decisions.jsonl")[0]
    (cplan,), (lplan,) = staged(base, "clone-plans.jsonl"), staged(base, "lab-plans.jsonl")
    bars = [bar for bar, _, _ in LATER]
    restage(base, "lab.jsonl", [lab_entry("10:04"), *[lab_entry(b) for b in bars], tail()])
    restage(base, "clone-decisions.jsonl", [entered, *[{**entered, "bar": b} for b in bars]])
    restage(
        base,
        "clone-plans.jsonl",
        [
            cplan,
            *[
                {**T.REFUSED_PLAN, "signal_bar": bar, "entry_id": f"qd-options_clone-20261223-{tail_hex}"}
                for bar, _, tail_hex in LATER
            ],
        ],
    )
    restage(
        base,
        "lab-plans.jsonl",
        [lplan, *[{**lplan, "signal_bar": b, "trade_id": f"2026-12-23-O-{n + 2}"} for n, b in enumerate(bars)]],
    )
    root = T.registry(tmp, R) if root is None else root
    if registered is not None:
        register(root, registered)
    code_ = T.go(tmp, root)
    return code_, T.result(tmp)


def test_later_signals_refused_for_a_limit_the_record_already_lists_do_not_fail_the_night(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The control: one taken trade, then two entries refused for the owner's `max_positions` (in QD-DEC-0005)."""
    code, doc = capped_night(tmp_path, monkeypatch, "MAX_POSITIONS")
    assert [r["status"] for r in doc["refusals"]] == ["explained", "explained"]
    assert (code, doc["verdict"]) == (0, "pass")


def test_later_signals_refused_for_the_first_night_cap_do_not_fail_the_night(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Wanted: the same night, armed by the system for the first time and with one contract, with the first night's cap
    as the refusal code, read against the registry as it is (only its statuses flipped, and QD-EXP-0005's first
    session, by the tests' copy): the cap is the owner's rule, so neither refusal fails it."""
    code, doc = capped_night(
        tmp_path,
        monkeypatch,
        CAP,
        root=accept_0007(dated(T.registry(tmp_path, R))),
        edit=lambda rows: [{**r, "qty": 1} if r["event"] == "sent" else r for r in rows],
        audit=[GRANT, SEQ_ARM, TAKEN],
        evidence={**T.EVIDENCE_CLEAN, "auto_first_night": {"state": "pending", "ts": "2026-12-22T21:45:02+00:00"}},
    )
    assert [r["codes"] for r in doc["refusals"]] == [[CAP], [CAP]]
    assert [r["status"] for r in doc["refusals"]] == ["explained", "explained"]
    assert doc["verdict"] != "fail"
    assert (code, doc["verdict"]) == (0, "pass")


def test_once_the_cap_is_a_registered_refusal_the_night_passes_and_an_unregistered_one_still_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The scorer needs no new rule for the cap: listing the code in QD-DEC-0005 (here, in a copy) is the whole of it.
    A code the record does not list still fails the night, whatever else is listed."""
    code, doc = capped_night(tmp_path / "listed", monkeypatch, CAP, registered=CAP)
    assert [r["status"] for r in doc["refusals"]] == ["explained", "explained"]
    assert (code, doc["verdict"]) == (0, "pass")
    code, doc = capped_night(tmp_path / "other", monkeypatch, "FIRST_NIGHT_OTHER", registered=CAP)
    assert [r["status"] for r in doc["refusals"]] == ["unexplained", "unexplained"]
    assert (code, doc["verdict"]) == (1, "fail")


# ---- an exit held back once and then sold: what the scorer says today --------------------------------------------------

EXIT_INTENT = "qd-options_clone-20261223-bbbbbbbbbbbbbbb1"


def held_exit_night(tmp: Path, mp: pytest.MonkeyPatch, codes: list[str] | None) -> tuple[int, dict[str, Any]]:
    """The good day with the clone's exit intent journaled as execution journals it (`intent_received` under the exit
    intent's own id, the legs under the entry's). With `codes`, the first post of that exit was refused once (a
    `rejected` row with no client_order_id and those codes, gateway.py `_manage`); the re-post then went out and
    filled, exactly as on the good day."""
    day = T.protected_day()
    rows = [{**r, "seq": r["seq"] + (2 if r["seq"] >= 9 else 0)} for r in day]
    received = {**T.ev("intent_received", 9, None, "2026-12-23T15:30:01Z"), "intent_id": EXIT_INTENT}
    extra = [received]
    if codes is not None:
        held = T.ev("rejected", 10, None, "2026-12-23T15:30:01.2Z", reason_code=codes[0], reason_codes=codes)
        extra.append({**held, "intent_id": EXIT_INTENT})
    orders = sorted([*rows, *extra], key=lambda r: r["seq"])
    cplan = {
        **T.KEY,
        "trade_id": "2026-12-23-O-1",
        "state": "closed",
        "filled": True,
        "exit_reason": "time",
        "exit_at": "2026-12-23T10:30:12-05:00",
        "entry_id": T.I1,
        "exit_ids": [EXIT_INTENT],
        "protect_id": "",
    }
    return night(tmp, mp, orders=orders, cplan=cplan)


def test_an_exit_posted_once_and_filled_leaves_the_night_a_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The control for the test below: the same rows without the refusal."""
    code, doc = held_exit_night(tmp_path, monkeypatch, None)
    assert (code, doc["verdict"], doc["refusals"], doc["runs"]) == (0, "pass", [], [])
    assert set(doc["checks"].values()) == {"PASS"}


@pytest.mark.parametrize(
    "codes",
    [
        ["BROKER_UNREADABLE"],  # the broker view was unreadable or too slow when the exit was posted
        ["EXIT_FAILED"],  # the exit could not run (any failure without a code of its own)
        ["LEASE_STORE_UNREACHABLE"],  # the lease store could not be read: no writer's right, no sell
        ["LEASE_MISSING"],  # the lease row was not there
    ],
)
def test_today_an_exit_held_back_once_and_then_sold_fails_an_otherwise_clean_night(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, codes: list[str]
) -> None:
    """What the scorer does today (it is not changed here): none of these codes is in QD-DEC-0005's
    `explained_refusals`, so the one refusal is listed as `unexplained` under no plan and the verdict is `fail`
    (exit 1), although the exit then filled, both desks match and R1 to R6 all pass."""
    code, doc = held_exit_night(tmp_path, monkeypatch, codes)
    assert doc["refusals"] == [{"chain": "no plan", "bar": "10:30", "codes": codes, "status": "unexplained"}]
    assert doc["runs"] == [] and set(doc["checks"].values()) == {"PASS"}
    assert doc.get("disarm") is None and doc["armed"] == "armed"
    assert (code, doc["verdict"]) == (1, "fail")


# ---- 6. the grant in force at the arm, the take, and an arming the api took back --------------------------------------

ARM_SEQ = 57
SEQ_ARM: dict[str, Any] = {**AUTO_ARM, "seq": ARM_SEQ}  # PROPOSED NAME (staged): the arm row's own number
# The owner's second standing yes, given after his revoke (REVOKE) and before the night's arm.
GRANT2: dict[str, Any] = {**GRANT, "ts": "2026-12-23T01:10:00.000000Z", "seq": 44}
# The api's row for an automatic arming it took back (refused by the order service, or not reported taken in time).
WITHDRAWN: dict[str, Any] = {
    "action": "auto_withdrawn",  # PROPOSED NAME (staged): the api's own action word
    "ts": "2026-12-23T14:11:00.210000Z",
    "actor_kind": "auto",
    "reason": None,
    "arm_seq": ARM_SEQ,  # PROPOSED NAME (staged): the arm row it takes back, as the api names it
}
# The order service's report of its take, as the api's audit log holds it.
TAKEN: dict[str, Any] = {
    "action": "arm_taken",  # PROPOSED NAME (staged): the api's own action word
    "ts": "2026-12-23T14:00:03.100000Z",
    "actor_kind": "execution",
    "reason": None,
    "arm_seq": ARM_SEQ,
    "taken": True,  # PROPOSED NAME (staged)
}
ATTEMPT: dict[str, Any] = {"action": "auto_attempt", "ts": "2026-12-23T14:00:00.700000Z", "actor_kind": "auto"}
REFUSED: dict[str, Any] = {"action": "auto_refused", "ts": "2026-12-23T14:00:00.700000Z", "actor_kind": "auto"}
OWNER_STOP: dict[str, Any] = {"ts": "2026-12-22T23:05:00.000000Z", "actor_kind": "owner", "reason": None}


def without(row: dict[str, Any], *names: str) -> dict[str, Any]:
    return {k: v for k, v in row.items() if k not in names}


@pytest.mark.parametrize(
    "audit",
    [
        pytest.param([GRANT, REVOKE, GRANT2, {**AUTO_ARM, "grant_seq": 44}], id="a new grant after the revoke"),
        pytest.param([GRANT, AUTO_ARM, {**REVOKE, "ts": "2026-12-23T16:30:00Z"}], id="revoked later that day"),
        pytest.param([GRANT, ATTEMPT, SEQ_ARM, TAKEN], id="every row of a taken night"),
        pytest.param(
            [
                GRANT,
                {**SEQ_ARM, "seq": 30, "ts": "2026-12-22T14:00:00.4Z", "issued_at": "2026-12-22T14:00:00Z"},
                {**WITHDRAWN, "arm_seq": 30, "ts": "2026-12-23T13:59:59Z"},
                SEQ_ARM,
            ],
            id="a withdrawal that names an earlier night's arming, staged",
        ),
    ],
)
def test_an_automatic_arm_under_the_grant_in_force_at_that_time_passes_like_the_owners_own(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, audit: list[Any]
) -> None:
    """Wanted: the grant counts at the moment of the arm. A revoke before a new grant, a revoke after the arm, the
    order service's "taken" report and a withdrawal of another arming change nothing."""
    code, doc = night(tmp_path, monkeypatch, audit=audit)
    assert (code, doc["verdict"], doc["armed"], doc.get("disarm")) == (0, "pass", "armed", None)
    assert doc["notes"] == []


@pytest.mark.parametrize(
    "audit",
    [
        pytest.param([{**GRANT, "ts": "2026-12-23T14:00:01Z"}, AUTO_ARM], id="the grant is later than the arm"),
        pytest.param([GRANT, GRANT2, AUTO_ARM], id="a newer grant stands and the arm names the older one"),
        pytest.param([GRANT, {**OWNER_STOP, "action": "disarm"}, AUTO_ARM], id="a disarm after the grant ended it"),
        pytest.param([GRANT, {**OWNER_STOP, "action": "kill"}, AUTO_ARM], id="a kill after the grant ended it"),
        pytest.param([GRANT, {**OWNER_STOP, "action": "kill_clear"}, AUTO_ARM], id="a kill cleared after the grant"),
        pytest.param([GRANT, {**GRANT}, AUTO_ARM], id="two rows carry the grant's number"),
        pytest.param([{**ATTEMPT, "seq": GRANT_SEQ}, GRANT, AUTO_ARM], id="another row carries the grant's number"),
        pytest.param([{**GRANT, "seq": True}, {**AUTO_ARM, "grant_seq": True}], id="the number is not a number"),
        pytest.param([GRANT, without(AUTO_ARM, "env")], id="the arm row names no env"),
        pytest.param([without(GRANT, "env"), AUTO_ARM], id="the grant names no env"),
        pytest.param([{**GRANT, "action": "grant_refused"}, AUTO_ARM], id="the row named is a refused grant"),
    ],
)
def test_an_automatic_arm_whose_grant_was_not_in_force_at_that_time_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, audit: list[Any]
) -> None:
    """Fails today for another reason (no automatic arm counts) and must keep failing: the grant must be the owner's,
    for paper, given before the arm, the newest word on it, and not ended by a revoke, a disarm or a kill."""
    code, doc = night(tmp_path, monkeypatch, audit=audit)
    assert (code, doc["verdict"], doc.get("disarm")) == (1, "fail", "arm_not_from_owner")


@pytest.mark.parametrize(
    "rows",
    [
        pytest.param([SEQ_ARM, WITHDRAWN], id="the api took the arming back"),
        pytest.param([AUTO_ARM, WITHDRAWN], id="a withdrawal, and the arm row carries no number"),
        pytest.param([SEQ_ARM, without(WITHDRAWN, "arm_seq")], id="a withdrawal that names no arming"),
        pytest.param([SEQ_ARM, {**WITHDRAWN, "actor_kind": "unknown"}], id="a withdrawal by an actor not known"),
        pytest.param([SEQ_ARM, {**TAKEN, "taken": False}], id="the order service refused the take"),
        pytest.param([SEQ_ARM, without(TAKEN, "taken")], id="a take report that does not say taken"),
        pytest.param([SEQ_ARM, TAKEN, WITHDRAWN], id="taken, then taken back"),
    ],
)
@pytest.mark.parametrize("journaled", [True, False])
def test_an_automatic_arming_the_api_took_back_fails_the_night(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, rows: list[Any], journaled: bool
) -> None:
    """Wanted: a withdrawn automatic arming is no arming, whether or not the order service journaled it; the night is
    `fail` and says why, never `pass`, `not_armed` or `insufficient`."""
    kw: dict[str, Any] = {} if journaled else {"control": [], "orders": []}
    code, doc = night(tmp_path, monkeypatch, audit=[GRANT, *rows], **kw)
    assert (code, doc["verdict"], doc.get("disarm")) == (1, "fail", "arm_withdrawn")


def test_an_automatic_arm_under_the_grant_that_the_order_service_did_not_take_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Wanted: exactly as an owner's arm the order service did not take (`arm_not_taken`), never `not_armed`."""
    code, doc = night(tmp_path, monkeypatch, control=[], orders=[], audit=[GRANT, AUTO_ARM])
    assert (code, doc["verdict"], doc.get("disarm")) == (1, "fail", "arm_not_taken")


@pytest.mark.parametrize(
    "rows",
    [
        pytest.param([ATTEMPT], id="the one attempt of the night, refused"),
        pytest.param([ATTEMPT, REFUSED], id="the attempt and a request turned away"),
        pytest.param([{**GRANT, "action": "grant_refused", "seq": 40}], id="a grant the api refused"),
    ],
)
def test_a_night_the_system_tried_and_did_not_arm_is_not_armed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, rows: list[Any]
) -> None:
    """Wanted: the api's rows of a refused attempt arm nothing and are not an actor nobody knows: `not_armed`."""
    code, doc = night(tmp_path, monkeypatch, control=[], audit=[GRANT, *rows], orders=[])
    assert (code, doc["verdict"], doc["armed"], doc.get("disarm")) == (8, "not_armed", "none", None)


@pytest.mark.parametrize(
    "row",
    [
        pytest.param({**ATTEMPT, "action": "disarm", "reason": None}, id="a disarm by the automatic actor"),
        pytest.param({**ATTEMPT, "action": "standing_revoke"}, id="a revoke by the automatic actor"),
        pytest.param({**ATTEMPT, "action": "some_new_action"}, id="an action nobody knows"),
        pytest.param({**ATTEMPT, "actor_kind": "unknown"}, id="an attempt by an actor not known"),
    ],
)
def test_a_row_the_automatic_actor_has_no_business_writing_is_never_not_armed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, row: dict[str, Any]
) -> None:
    """Passes today and must keep passing: only the automatic actor's own kinds of row are known."""
    code, doc = night(tmp_path, monkeypatch, control=[], audit=[GRANT, row], orders=[])
    assert (code, doc["verdict"], doc.get("insufficient")) == (3, "insufficient", "unknown_actor")


def test_the_grants_rows_do_not_hide_the_owners_own_disarm() -> None:
    """Wanted: `NOT_ARMED` is explained after the owner's own disarm on an automatic night too. Today any staged row
    that is neither an arm nor a disarm makes the answer False."""
    own = {"action": "disarm", "ts": "2026-12-23T16:00:00.500000Z", "actor_kind": "owner", "reason": "OWNER"}
    t = dt.datetime(2026, 12, 23, 17, 0, tzinfo=dt.UTC)
    assert armed.owner_disarmed_before([GRANT, ATTEMPT, SEQ_ARM, TAKEN, own], t, amended=True) is True
    assert (
        armed.owner_disarmed_before([GRANT, ATTEMPT, SEQ_ARM, TAKEN], t, amended=True) is False
    )  # the arm is the latest word
    assert armed.owner_disarmed_before([GRANT, own, {**ATTEMPT, "action": "some_new_action"}], t, amended=True) is False


@pytest.mark.parametrize("action", ["kill", "kill_clear"])
def test_a_kill_row_does_not_hide_the_owners_own_disarm(action: str) -> None:
    """Wanted: a kill ends a standing grant, so the host script must stage its rows; it is neither an arm nor a disarm
    (the api's own armed state reads those two alone), so the latest of those still decides. Today any staged kill row
    makes the answer False, and an ordinary refusal after the owner's own disarm fails the night."""
    own = {"action": "disarm", "ts": "2026-12-23T16:00:00.500000Z", "actor_kind": "owner", "reason": "OWNER"}
    kill = {"action": action, "ts": "2026-12-23T16:30:00.500000Z", "actor_kind": "owner", "reason": None}
    t = dt.datetime(2026, 12, 23, 17, 0, tzinfo=dt.UTC)
    assert armed.owner_disarmed_before([SEQ_ARM, own, kill], t, amended=True) is True
    assert (
        armed.owner_disarmed_before([SEQ_ARM, kill], t, amended=True) is False
    )  # a kill is no disarm: the arm is the latest word


def test_a_taken_night_staged_with_every_field_on_every_row_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Passes today and must keep passing: a query writes every field on every row, null where the row has none. None
    of those nulls may be read as a missing number, a refused take or another env."""
    fields = ("action", "ts", "actor_kind", "reason", "issued_at", "env", "seq", "grant_seq", "arm_seq", "taken")
    rows = [{f: r.get(f) for f in fields} for r in (GRANT, {**ATTEMPT, "seq": ARM_SEQ - 1}, SEQ_ARM, TAKEN)]
    code, doc = night(tmp_path, monkeypatch, audit=rows)
    assert (code, doc["verdict"], doc["armed"], doc.get("disarm"), doc["notes"]) == (0, "pass", "armed", None, [])
