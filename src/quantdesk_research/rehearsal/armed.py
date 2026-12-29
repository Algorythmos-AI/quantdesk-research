"""QD-EXP-0004 and QD-EXP-0005, the armed paper sessions of the Options Clone: the rules of the records as pure
functions over staged facts. Which record scores a day (`record_of`; `amended` below: QD-EXP-0005 does), the gate (its
records ACCEPTED, the figures' hash written), the arming that counts (env paper, covering
the clone's entry window), R6 from the staged hash and booleans (never a figure), gateway refusals against
QD-DEC-0005's table, the exit bar and the exit table, the cascade, and the one verdict list."""

from __future__ import annotations

import datetime as dt
import itertools
import math
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any
from zoneinfo import ZoneInfo

from quantdesk_research.registry.validate import CUT_OVER

NY = ZoneInfo("America/New_York")

# The session's span (QD-EXP-0004 rule 2): from the previous session's close (exclusive) to this session's close
# (inclusive), in New York time, by the staged calendar. Arms, disarms and their pages are all read over it, so an
# evening, a weekend or a holiday before the session is the session's; one after its close is the next session's.
Span = tuple[dt.datetime, dt.datetime]


def in_span(t: dt.datetime, span: Span) -> bool:
    return span[0] < t <= span[1]


EXPERIMENT = "QD-EXP-0004"
SUCCESSOR = "QD-EXP-0005"  # scores every session from its own first_session on (`record_of`)
REQUIRED = (EXPERIMENT, "QD-DEC-0004", "QD-DEC-0005")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
FIGURE_FIELDS = (
    "budgets",
    "per_trade_max_loss_usd",
    "per_day_max_loss_usd",
    "per_week_max_loss_usd",
    "max_positions",
    "max_gross_usd",
)
BAR = dt.timedelta(minutes=2)
# The paper desk's poll: `feeds.poll_s` = 10 s (trading-lab-research@96b66c09 config/options_clone.yaml line 44;
# src/wt/live/runner_o.py lines 1499 and 1506). Its exit time is the poll that saw the fill, at most one poll late, so
# the window is max(1, ceil(poll / bar)) bars.
PAPER_POLL_S = 10
WINDOW_BARS = max(1, math.ceil(PAPER_POLL_S / BAR.total_seconds()))
BROKER_STOP = "broker-stop"
RESTING_STOP_PAIRS = frozenset({"premium", "breakeven", BROKER_STOP})
# The rules of the clone's `decide.exit_reason`, as the record lists them: the only words of a plan a note repeats.
EXIT_RULES = frozenset(
    {
        "flatten",
        "day-loss",
        "blind",
        "stock-feed-stalled",
        "chart",
        "breakeven",
        "premium",
        "time",
        "next-level",
        "target",
    }
)
VERDICTS = ("pass", "fail", "insufficient", "not_armed")
CHECKS = ("R1", "R2", "R3", "R4", "R5", "R6")


class ArmedError(ValueError):
    """The scorer refuses: a record is not accepted, the figures are not named, or an input cannot be read."""


def named_day(v: Any) -> dt.date | None:
    """The calendar date a record's front matter names, or None for anything that is not one (a time included)."""
    if isinstance(v, dt.date):
        return None if isinstance(v, dt.datetime) else v
    try:
        return dt.date.fromisoformat(v) if isinstance(v, str) else None
    except ValueError:
        return None


def record_of(records: Iterable[Any], day: dt.date) -> str:
    """The one record that scores `day`: QD-EXP-0005 from the first session its own front matter names, QD-EXP-0004
    before it. Which record counts is never guessed, so it refuses when QD-EXP-0005 is not there, names no such date or
    is not linked to QD-EXP-0004; when it names a first session later than `CUT_OVER`, which would hand sessions back
    to QD-EXP-0004; and when QD-EXP-0005 is due and not ACCEPTED it refuses too, and never falls back."""
    rec = next((r for r in records if r.id == SUCCESSOR), None)
    if rec is None:
        raise ArmedError(f"{SUCCESSOR} cannot be read: which record scores {day.isoformat()} is unknown")
    first = named_day(rec.meta.get("first_session"))
    if first is None or rec.meta.get("supersedes") != EXPERIMENT:
        raise ArmedError(f"{SUCCESSOR} does not say from which day it supersedes {EXPERIMENT}")
    if first > CUT_OVER:  # the registry check says so too; here it holds even when nobody ran that
        raise ArmedError(
            f"{SUCCESSOR} names {first.isoformat()} as its first session, later than {CUT_OVER.isoformat()}: nothing "
            f"is scored, and no session goes back to {EXPERIMENT}"
        )
    if day < first:
        return EXPERIMENT
    if rec.status != "ACCEPTED":
        raise ArmedError(
            f"{SUCCESSOR} is not ACCEPTED, and it scores every session from {first.isoformat()} on: nothing is "
            f"written, and {EXPERIMENT} does not score this day"
        )
    return SUCCESSOR


def gate(records: Iterable[Any], experiment: str = EXPERIMENT) -> str:
    """The scorer runs only when the scoring record, QD-EXP-0004 (whose rules QD-EXP-0005 uses), QD-DEC-0004 and
    QD-DEC-0005 are ACCEPTED and the scoring record names the owner's figures by their sha256. Returns that hash."""
    by_id = {r.id: r for r in records}
    for rid in dict.fromkeys((experiment, *REQUIRED)):
        r = by_id.get(rid)
        if r is None or r.status != "ACCEPTED":
            raise ArmedError(f"{rid} is not ACCEPTED: nothing is scored under {experiment}")
    return figures_of(by_id[experiment])


def figures_of(rec: Any) -> str:
    """The sha256 by which `rec` names the owner's figures file."""
    sha = rec.meta.get("paper_figures_sha256")
    if not (isinstance(sha, str) and SHA256_RE.match(sha)):
        raise ArmedError(f"{rec.id}'s paper_figures_sha256 is not written: the owner's figures are not named")
    return sha


@dataclass(frozen=True)
class OwnerValues:
    """The values of the owner's a session is scored with. `late`: his own came too late for it, and
    these are QD-EXP-0004's."""

    figures: str
    ceiling: Any
    stop_fill_decides: bool
    stale_refusals: bool
    late: bool


def accepted_in_time(rec: Any, day: dt.date) -> bool:
    """Whether `rec`'s own `accepted_at` lies before the session of `day` opened, 09:30 New York. Missing, unreadable
    or with no zone: no."""
    at = _utc(rec.meta.get("accepted_at"))
    return at is not None and at < dt.datetime.combine(day, dt.time(9, 30), NY)


def owner_values(rec: Any, old: Any, day: dt.date) -> OwnerValues:
    """The owner's values for `day`. Under QD-EXP-0005 his own count only when he fixed them (`accepted_at`) before that
    session opened, 09:30 New York; a session already open or held then, or a time that cannot be read, takes
    QD-EXP-0004's: its figures file and ceiling, and no to both questions, so that nothing is chosen after the fact.
    Under QD-EXP-0004 its file and ceiling, as ever. Refuses when the record it reads names no figures file."""
    figures, ceiling = figures_of(rec), rec.meta.get("r1_protect_ceiling_s")
    if rec.id != SUCCESSOR:
        return OwnerValues(figures, ceiling, False, False, False)
    if not accepted_in_time(rec, day):
        return OwnerValues(figures_of(old), old.meta.get("r1_protect_ceiling_s"), False, False, True)
    stop, stale = rec.meta.get("stop_fill_decides_exit"), rec.meta.get("stale_refusal_is_quote_age")
    return OwnerValues(figures, ceiling, stop is True, stale is True, False)


def _utc(v: Any) -> dt.datetime | None:
    try:
        t = dt.datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo is not None else None


def _spans(records: Sequence[Any]) -> list[list[dt.datetime]]:
    """The merged spans armed under `env: paper`, each cut at the first disarm after its arm."""
    arms: list[tuple[dt.datetime, dt.datetime, Any]] = []
    disarms: list[dt.datetime] = []
    for r in records:
        if not isinstance(r, Mapping) or r.get("type") not in ("arm", "disarm"):
            raise ArmedError("execution's control records cannot be read")
        if r["type"] == "arm":
            a, b = _utc(r.get("issued_at")), _utc(r.get("expires_at"))
            if a is None or b is None:
                raise ArmedError("execution's control records cannot be read")
            arms.append((a, b, r.get("env")))
        else:
            t = _utc(r.get("ts"))
            if t is None:
                raise ArmedError("execution's control records cannot be read")
            disarms.append(t)
    spans = sorted((a, min([b, *(t for t in disarms if t >= a)])) for a, b, env in arms if env == "paper")
    merged: list[list[dt.datetime]] = []
    for a, b in spans:
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        elif b > a:
            merged.append([a, b])
    return merged


def arming(records: Sequence[Any], day: dt.date, first_entry: dt.time, last_entry: dt.time) -> str:
    """`armed` when armings under `env: paper` cover the entry window (issued at or before `first_entry`, lasting past
    `last_entry`, no disarm between), `partial` when they cover part of it, `none` otherwise. An arm with no `env` (an
    older core) or another `env` is not an arming here. A record that cannot be read refuses."""
    a0 = dt.datetime.combine(day, first_entry, NY)
    b0 = dt.datetime.combine(day, last_entry, NY)
    merged = _spans(records)
    if any(a <= a0 and b > b0 for a, b in merged):
        return "armed"
    if any(a <= b0 and b > a0 for a, b in merged):
        return "partial"
    return "none"


def r6(figures: Any, sha256: str, *, snapshots: Sequence[Any] | None) -> tuple[str, list[str]]:
    """R6: the owner's figures (`_r6_figures`) and the session's snapshots (`_r6_snapshots`). A FAIL in either is
    FAIL, naming every field; otherwise an UNKNOWN in either is UNKNOWN; PASS only when both pass."""
    (a, fa), (b, fb) = _r6_figures(figures, sha256), _r6_snapshots(snapshots)
    if "FAIL" in (a, b):
        return "FAIL", sorted({*fa, *fb})
    return ("UNKNOWN", []) if "UNKNOWN" in (a, b) else ("PASS", [])


def _r6_snapshots(rows: Sequence[Any] | None) -> tuple[str, list[str]]:
    """The api's snapshots of the session's New York day, staged as `{env, n}` counts. PASS only when at least one
    snapshot is staged and every one says `paper`; any other `env` (`live`) is FAIL (`snapshot_env`); none staged, not
    read (None), a malformed row or a snapshot with no `env` (an @1 snapshot) is UNKNOWN, never PASS."""
    if rows is None:
        return "UNKNOWN", []
    envs: set[Any] = set()
    total = 0
    for r in rows:
        n = r.get("n") if isinstance(r, Mapping) else None
        if not isinstance(n, int) or isinstance(n, bool) or n < 1 or "env" not in r:
            return "UNKNOWN", []
        envs.add(r["env"])
        total += n
    if any(e is not None and e != "paper" for e in envs):
        return "FAIL", ["snapshot_env"]
    return ("PASS", []) if total >= 1 and envs == {"paper"} else ("UNKNOWN", [])


def _r6_figures(figures: Any, sha256: str) -> tuple[str, list[str]]:
    """R6 from the manifest's `figures`: the staged hash must be the record's, and every figure field of every arming
    equal to the owner's file. Missing, unreadable or incomplete is UNKNOWN; a differing hash or field is FAIL, named
    by field, never by figure."""
    if not isinstance(figures, Mapping) or "sha256" not in figures:
        return "UNKNOWN", []
    if figures["sha256"] != sha256:
        return "FAIL", ["sha256"]
    armings = figures.get("armings")
    if not isinstance(armings, list) or not armings:
        return "UNKNOWN", []
    bad: set[str] = set()
    for a in armings:
        equal = a.get("equal") if isinstance(a, Mapping) else None
        if not isinstance(equal, Mapping) or any(not isinstance(equal.get(f), bool) for f in FIGURE_FIELDS):
            return "UNKNOWN", []
        bad |= {f for f in FIGURE_FIELDS if equal[f] is False}
    return ("FAIL", sorted(bad)) if bad else ("PASS", [])


def armed_at(records: Sequence[Any], t: dt.datetime) -> bool:
    """Whether the journal's armings under `env: paper` cover the instant `t`."""
    return any(a <= t < b for a, b in _spans(records))


# Execution's disarm reason (core's DisarmReason) that can be the owner's own loss limit; every other one is a fault.
LOSS_LATCH = "LATCH"


# The time as execution's `init` writes it (core clock.to_utc_iso): UTC with an explicit +00:00 offset.
INIT_TS = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{6})?\+00:00")


def after_first_line(records: Sequence[Any], evidence: Mapping[str, Any] | None) -> list[Any]:
    """Execution's staged control records without the line that started its journal (QD-EXP-0004 rule 2). `init`
    starts every journal with a disarm, reason OWNER, so that a new journal is never armed (execution
    outbox/journal.py `create`, the one writer of a first line); it is no act of the gateway's, sends no page and is
    not sent to the api. Only the first record is taken out, and only when it is what the evening command stages of
    that line, field for field, and the journal's hash chain verified (`journal_chain_ok`: the chain starts at the
    journal's start and no line before the last was edited). Anything else is left in, and read as every disarm is."""
    rows = list(records)
    if not rows or not isinstance(evidence, Mapping) or evidence.get("journal_chain_ok") is not True:
        return rows
    first = rows[0]
    if not isinstance(first, Mapping) or set(first) != {"type", "ts", "reason_code"}:
        return rows
    ts = first["ts"]
    if first["type"] != "disarm" or first["reason_code"] != "OWNER":
        return rows
    if not isinstance(ts, str) or INIT_TS.fullmatch(ts) is None or _utc(ts) is None:
        return rows
    return rows[1:]


def disarms(records: Sequence[Any], span: Span, *, latch_loss: bool) -> str:
    """`fault` when execution disarmed itself at any time of the session's span (the previous session's close to this
    session's close, so the evening, weekend or holiday before it is read, as its arms are) for anything but a loss
    latch (`latch_loss`), `none` otherwise. Every disarm in execution's journal is execution's own (gateway.disarm,
    actor execution; a code it does not know is written as OWNER): the owner's disarm through the api is never there.
    A disarm with no reason_code is a fault. The line that started the journal is taken out before this
    (`after_first_line`)."""
    for r in records:
        if not isinstance(r, Mapping) or r.get("type") != "disarm":
            continue
        t = _utc(r.get("ts"))
        if t is None:
            raise ArmedError("execution's control records cannot be read")
        if not in_span(t, span):
            continue
        if not (r.get("reason_code") == LOSS_LATCH and latch_loss):
            return "fault"
    return "none"


# The latch names execution journals, as refusal codes (risk/guard.py: "LATCH_" + the latch's kind): the owner's loss
# limits, and the standing latches (faults of execution itself) with an unreadable latch. The standing latches hold
# the two execution has had from the start (`FIRST_FAULT_LATCHES`, with the unreadable one: the only ones read under
# QD-EXP-0004) and its six stops of an armed night: a silent engine, an exit that did
# not end flat, a sell the broker refused three times, a position held past the close, two blind exits in a day, a
# lost database.
LOSS_LATCHES: frozenset[str] = frozenset({"LATCH_DAY", "LATCH_WEEK", "LATCH_ENGINE", "LATCH_CORRELATED"})
FIRST_FAULT_LATCHES: frozenset[str] = frozenset({"LATCH_UNPROTECTED", "LATCH_STOP_SLIPPAGE", "LATCH_UNREADABLE"})
FAULT_LATCHES: frozenset[str] = frozenset(
    {
        *FIRST_FAULT_LATCHES,
        "LATCH_ENGINE_SILENT",
        "LATCH_EXIT_NOT_FLAT",
        "LATCH_SELL_REFUSED",
        "LATCH_HELD_PAST_CLOSE",
        "LATCH_BLIND_EXITS",
        "LATCH_DATABASE_LOST",
    }
)


def fault_latch(code: Any) -> bool:
    """Whether a refusal or page code names a latch that is not one of the owner's loss limits: a standing or
    unreadable latch by its name (`FAULT_LATCHES`), and any other `LATCH_` code, so a kind the scorer has never heard
    of is a fault until it is listed. A loss latch is one only by its exact name: `LATCH_ENGINE` is the engine's own
    loss latch, `LATCH_ENGINE_SILENT` is not."""
    return isinstance(code, str) and (code in FAULT_LATCHES or (code.startswith("LATCH_") and code not in LOSS_LATCHES))


def _page_rows(evidence: Mapping[str, Any] | None, span: Span) -> list[Any]:
    """Every staged row of a page in `span`: the lines of the page ledger, and the delivery latches of both pager
    folders. The delivery latches are staged by date, the previous session's afternoon among them: a page timed
    outside the span is another session's, as a disarm is; one whose time cannot be read counts here, and so does a
    row that is no object. Evidence not staged or not read shows nothing (its checks are UNKNOWN already)."""
    if not isinstance(evidence, Mapping):
        return []
    pages = evidence.get("pages")
    rows = list(pages) if isinstance(pages, list) else []
    d = evidence.get("deliveries")
    for folder in d.values() if isinstance(d, Mapping) else ():
        rows += folder if isinstance(folder, list) else []
    times = [(r, _utc(r.get("ts")) if isinstance(r, Mapping) else None) for r in rows]
    return [r for r, t in times if t is None or in_span(t, span)]


def paged_in(evidence: Mapping[str, Any] | None, span: Span) -> list[Any]:
    """The code of every page the staged evidence shows sent in `span` (`_page_rows`)."""
    return [r.get("code") for r in _page_rows(evidence, span) if isinstance(r, Mapping)]


def _to_the_run(evidence: Mapping[str, Any] | None, span: Span) -> Span:
    """The session's span and what follows its close up to its own end-of-day run (`eod.ran_at`; with no such time on
    the session's New York day after the close, up to that day's end)."""
    start, close = span
    midnight = dt.datetime.combine(close.astimezone(NY).date() + dt.timedelta(days=1), dt.time(0), NY)
    eod = evidence.get("eod") if isinstance(evidence, Mapping) else None
    ran = _utc(eod.get("ran_at")) if isinstance(eod, Mapping) else None
    return start, ran if ran is not None and close <= ran < midnight else midnight


def standing_latch_paged(evidence: Mapping[str, Any] | None, span: Span) -> bool:
    """Whether a page of a standing latch (`fault_latch`) was sent in the session's span, or after its close up to its
    own end-of-day run (`_to_the_run`). The latch tripped then, whatever the journal holds, so the session is a fault
    with no disarm row too. Such a page counts for the next session as well, whose span starts at this close: the
    disarm that comes with it already counts there (rule 2), and the page must not be lost for its own night."""
    return any(fault_latch(c) for c in paged_in(evidence, _to_the_run(evidence, span)))


def unread_page(evidence: Mapping[str, Any] | None, span: Span) -> bool:
    """Whether a page of the same stretch cannot be read: a row that is no object, or one with no code. It may be a
    standing latch's. The order service's `lost` line has none by design, and R5 fails on it whatever this says."""
    rows = _page_rows(evidence, _to_the_run(evidence, span))
    return not all(isinstance(r, Mapping) and isinstance(r.get("code"), str) and r["code"] for r in rows)


# Execution's page that a held position has no stop while an order's outcome is unknown (oms/manager.py), once a trade
# under the trade's number of the day: a whole code, never a prefix.
NO_STOP_PAGE = re.compile(r"NO_STOP_ORDER_UNKNOWN(_T\d+)?")


def latch_loss(
    refusal_codes: Iterable[str], evidence: Mapping[str, Any] | None, *, build_ok: bool, amended: bool = False
) -> bool:
    """Whether the day's LATCH disarm can be the owner's loss limit. Execution's disarm record does not name the latch;
    its refusals do. So only when: the build tells an unreadable latch apart (`build_ok`, LATCH_BUILDS); a refusal of
    the day names a loss latch; none names a standing or unreadable latch, or a latch the scorer does not know
    (`fault_latch`); and the staged evidence was read and shows no standing latch (no `unprotected` latch file, no
    page of such a latch in the ledger or the delivery latches). Anything else, a missing or unreadable input
    included, is a fault. Under QD-EXP-0004 (`amended` False) only `FIRST_FAULT_LATCHES` are read as standing."""

    def standing(c: str) -> bool:
        return fault_latch(c) if amended else c in FIRST_FAULT_LATCHES

    codes = set(refusal_codes)
    if not build_ok or not codes & LOSS_LATCHES or any(standing(c) for c in codes):
        return False
    if not isinstance(evidence, Mapping) or evidence.get("latch_unprotected") is not None:
        return False
    pages = evidence.get("pages")
    if not isinstance(pages, list):
        return False
    paged = {str(p.get("code")) for p in pages if isinstance(p, Mapping)}
    d = evidence.get("deliveries")
    if not isinstance(d, Mapping) or not isinstance(d.get("serve"), list):
        return False  # the gateway's delivery latches not read: no standing latch can be ruled out
    for rows in d.values():
        if isinstance(rows, str):
            return False
        if isinstance(rows, list):
            paged |= {str(r.get("code")) for r in rows if isinstance(r, Mapping)}
    return not any(standing(c) for c in paged)


# ---- an arming the api made by itself under the owner's standing grant (the api's audit rows) ------------------------

# The actor kind the evening command stages for the api's own automatic actor: never the owner, never a machine key.
AUTO_ACTOR = "auto"
GRANT, REVOKE = "standing_grant", "standing_revoke"
# What ends a standing grant, as the api reads it: a newer word on the grant itself, and any disarm, kill or cleared
# kill after it.
GRANT_ENDS: frozenset[str] = frozenset({GRANT, REVOKE, "disarm", "kill", "kill_clear"})
# The rows the automatic actor writes besides its arm: the night's one attempt, a request turned away, an arming
# taken back.
AUTO_ROWS: frozenset[str] = frozenset({"auto_attempt", "auto_refused", "auto_withdrawn"})
# Every action of the grant and of the automatic arming that is neither an arm nor a disarm.
GRANT_ROWS: frozenset[str] = frozenset({GRANT, REVOKE, "grant_refused", "arm_taken", *AUTO_ROWS})
# The owner's kill and its clearing: they end a standing grant, and are neither an arm nor a disarm either.
KILL_ROWS: frozenset[str] = frozenset({"kill", "kill_clear"})
# The rows the api writes with no account: a kill, its clearing, the owner's step-up for one, and the closing of a
# delivery.
NO_ACCOUNT_ROWS: frozenset[str] = frozenset({*KILL_ROWS, "step_up_used", "step_up_failed", "close_delivery"})
# Every action the api writes to its audit log (quantdesk-api at 1d3f31d, each call of its `audit.append`). A row with
# any other action, or none, may be anything, an end of the grant included: the night is not judged.
KNOWN_ACTIONS: frozenset[str] = frozenset(
    {"arm", "disarm", "arm_refused", "step_up_failed", "step_up_used", "close_delivery", *GRANT_ROWS, *KILL_ROWS}
)


def _number(v: Any) -> int | None:
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def _action(row: Any) -> str | None:
    """The row's action when it is one the scorer knows (`KNOWN_ACTIONS`), else None."""
    a = row.get("action") if isinstance(row, Mapping) else None
    return a if isinstance(a, str) and a in KNOWN_ACTIONS else None


def is_automatic(row: Any) -> bool:
    """Whether an audit row is an arm made by the api's automatic actor."""
    return isinstance(row, Mapping) and row.get("action") == "arm" and row.get("actor_kind") == AUTO_ACTOR


def known_actor(row: Any) -> bool:
    """Whether an audit row's staged actor is one the scorer knows for that row: the owner, execution's key, or the
    automatic actor on its own kinds of row (its arm, read by `under_grant`, and `AUTO_ROWS`). The automatic actor on
    any other action (a disarm, a grant, a revoke, an action not listed) is not known."""
    if not isinstance(row, Mapping):
        return False
    kind = row.get("actor_kind")
    return kind in ("owner", "execution") or (kind == AUTO_ACTOR and _action(row) in {"arm", *AUTO_ROWS})


# The api writes an automatic arm's `issued_at` as its row's own time cut to the second: further apart than this, the
# two do not speak of one moment.
TIMES_AGREE = dt.timedelta(seconds=5)


def under_grant(audit: Sequence[Any], arm: Mapping[str, Any]) -> str:
    """Whether the automatic arm row `arm` was made under the owner's standing grant in force at that time: `yes`,
    `no`, or `unclear`. `yes` needs all of: the arm is for paper and names a grant by its row number (`grant_seq`);
    exactly one staged row carries that number (`seq`), and it is a `standing_grant` the owner's route wrote, for
    paper; the arm's two times (`issued_at` and the row's own `ts`) agree within `TIMES_AGREE` and both lie after the
    grant; and from that grant to the arm no other row ends it (`GRANT_ENDS`: a newer grant, a revoke, a disarm, a
    kill or a cleared kill, whatever its actor; one whose time cannot be read counts against the arm). `unclear` only
    when nothing but the arm's own times is in doubt: `issued_at` missing or not a time, the two apart, or the grant
    between them. A grant that both times lie before, or one ended before both, is `no`."""
    at, named = _utc(arm.get("ts")), _number(arm.get("grant_seq"))
    if at is None or named is None or arm.get("env") != "paper":
        return "no"
    rows = [r for r in audit if isinstance(r, Mapping)]
    grants = [r for r in rows if _number(r.get("seq")) == named]
    if len(grants) != 1:
        return "no"
    g = grants[0]
    since = _utc(g.get("ts"))
    if g.get("action") != GRANT or g.get("actor_kind") != "owner" or g.get("env") != "paper" or since is None:
        return "no"
    issued = _utc(arm.get("issued_at"))
    first, last = (at, at) if issued is None else (min(at, issued), max(at, issued))
    if last <= since:
        return "no"
    clear = issued is not None and last - first <= TIMES_AGREE and since < first
    until = at if clear else first
    for r in rows:
        if r is g or _action(r) not in GRANT_ENDS:
            continue
        t = _utc(r.get("ts"))
        if t is None or since <= t <= until:
            return "no"
    return "yes" if clear else "unclear"


def of_day(row: Mapping[str, Any], day: dt.date) -> bool:
    """Whether a row of the automatic arming is of the session's own New York day, by its time or, for an arm, by its
    `issued_at` (an arm that names two days is judged on both). Only such rows are judged; the grant may be older."""
    times = (_utc(row.get("ts")), _utc(row.get("issued_at")) if row.get("action") == "arm" else None)
    return any(t is not None and t.astimezone(NY).date() == day for t in times)


def _takes_back(row: Any) -> bool:
    """Whether an audit row takes an automatic arming back: the api's withdrawal, or the order service's report of its
    take (`arm_taken`) that does not say `taken: true`."""
    a = _action(row)
    return a == "auto_withdrawn" or (a == "arm_taken" and row.get("taken") is not True)


def taken_back(audit: Sequence[Any], arm: Mapping[str, Any], day: dt.date) -> bool:
    """Whether the api took the automatic arm row `arm` of `day` back: a row that takes one back (`_takes_back`) names
    it by the arm row's number (`arm_seq` against the arm's `seq`). Where either number is not staged the row cannot be
    told from one about this arming, and one of the same day counts against it."""
    own = _number(arm.get("seq"))
    for r in audit:
        if _takes_back(r):
            named = _number(r.get("arm_seq"))
            if named == own if own is not None and named is not None else of_day(r, day):
                return True
    return False


def unjudged(audit: Sequence[Any], day: dt.date) -> list[str]:
    """Why a night of QD-EXP-0005 cannot be judged from its audit rows, whoever armed it: it is then at best
    `insufficient`, never `pass` and never `not_armed`; what is known to be wrong still fails it.
    `unknown_action`: a row whose action is missing or not one the api writes (`KNOWN_ACTIONS`).
    `arm_times`: an automatic arm of the day whose own two times are missing or contradict (`under_grant`).
    `withdrawn_arm_not_staged`: a row of the day that takes back an arming that no staged automatic arm is known to
    be, by its number.
    `other_account`: the rows that say whose they are do not all say the same, or some that should say do not."""
    out = []
    if any(_action(r) is None for r in audit):
        out.append("unknown_action")
    if any(is_automatic(r) and of_day(r, day) and under_grant(audit, r) == "unclear" for r in audit):
        out.append("arm_times")
    arms = {_number(r.get("seq")) for r in audit if is_automatic(r)} - {None}
    if any(_takes_back(r) and of_day(r, day) and _number(r.get("arm_seq")) not in arms for r in audit):
        out.append("withdrawn_arm_not_staged")
    whose = [r.get("account_ref") for r in audit if isinstance(r, Mapping) and not _names_no_account(r)]
    if any(a != whose[0] for a in whose):
        out.append("other_account")
    return out


def _names_no_account(row: Mapping[str, Any]) -> bool:
    """Whether the row names no account and is one the api writes so (`NO_ACCOUNT_ROWS`)."""
    return row.get("account_ref") is None and _action(row) in NO_ACCOUNT_ROWS


# The order service's refusal of a further entry on the first automatic night (execution auto_arm/chain.py ONE_ENTRY),
# and the record that says when it is explained.
FIRST_NIGHT_RECORD = "QD-DEC-0007"
FIRST_NIGHT_CAP = "AUTO_FIRST_NIGHT_ONE_ENTRY"
LATER_NIGHT_RECORD = "QD-DEC-0008"  # the same code on a later automatic night


def first_night(evidence: Mapping[str, Any] | None, close: dt.datetime) -> str:
    """What the order service's own mark of the first automatic night (`auto_first_night`: its `state` and `ts`) says
    of a session that closed at `close`: `first` (state `pending`; staged as null, the order service has no such file
    yet; or `passed` only after this close, which this session's own end-of-day run writes), `passed` (before it),
    `unreadable` (staged, and none of these) or `missing` (not staged)."""
    if not isinstance(evidence, Mapping) or "auto_first_night" not in evidence:
        return "missing"
    mark = evidence["auto_first_night"]
    if mark is None or (isinstance(mark, Mapping) and mark.get("state") == "pending"):
        return "first"
    passed = _utc(mark.get("ts")) if isinstance(mark, Mapping) and mark.get("state") == "passed" else None
    if passed is None:
        return "unreadable"
    return "first" if passed > close else "passed"


def later_night(evidence: Mapping[str, Any] | None, day: dt.date, arms: Sequence[Mapping[str, Any]]) -> str:
    """Whether the order service held an automatic night after the first one to one entry and one contract, by its own
    record of that night (`auto_night`, QD-DEC-0008): `held`, `not_held` or `unknown`. The record speaks only when it is
    of `day` and of the session's one automatic arming (`arms`, the api's rows), and the arming was in force (`taken` or
    `ended`: while it still says `judging`, `capped` is true by default). Only a literal true or false is an answer. The
    order service reads a missing `capped` as true, the safe side for an order; here it is no proof. `unknown` too:
    nothing staged, and the record of another night, which the next automatic arming writes over this one."""
    night = evidence.get("auto_night") if isinstance(evidence, Mapping) else None
    if not isinstance(night, Mapping) or len(arms) != 1:
        return "unknown"
    issued = _utc(night.get("issued_at"))
    if issued is None or issued != _utc(arms[0].get("issued_at")) or night.get("ny_date") != day.isoformat():
        return "unknown"
    if night.get("status") not in ("taken", "ended"):
        return "unknown"
    capped = night.get("capped")
    return "held" if capped is True else "not_held" if capped is False else "unknown"


def first_night_capped(orders: Sequence[Mapping[str, Any]]) -> bool:
    """Whether an entry was refused that day under `FIRST_NIGHT_CAP`: the order service held it to the first night's
    limit, whatever its mark says."""
    return any(o.get("event") == "rejected" and FIRST_NIGHT_CAP in _codes_of(o) for o in orders)


def entry_before(orders: Sequence[Mapping[str, Any]], refusal: Mapping[str, Any]) -> bool:
    """Whether the order service's journal holds an entry sent before `refusal` on its New York day (QD-DEC-0007): a
    `sent` row of an entry leg that is ours to read (`order_not_ours`), of another intent, of an engine that is named
    and is not the order service itself, earlier both in the journal (`seq`) and by its time. Without one the limit
    cannot be told from the order service's fault under the same code. Whatever cannot be read is no proof."""
    at, place = _utc(refusal.get("ts")), _number(refusal.get("seq"))
    if at is None or place is None:
        return False
    for o in orders:
        if o.get("event") != "sent" or _leg_of(o) != "e" or order_not_ours(o):
            continue
        if o.get("intent_id") == refusal.get("intent_id") or o.get("engine") in (None, "", "execution"):
            continue
        t, n = _utc(o.get("ts")), _number(o.get("seq"))
        if t is None or n is None or t > at or n >= place:
            continue
        if t.astimezone(NY).date() == at.astimezone(NY).date():
            return True
    return False


def _codes_of(o: Mapping[str, Any]) -> list[Any]:
    many = o.get("reason_codes")
    return [o.get("reason_code"), *(many if isinstance(many, list) else [])]


# What an order row can say happened (contracts order_event@1), beside `sent` and its answers.
OTHER_EVENTS: frozenset[str] = frozenset(
    {
        "intent_received",
        "cancel_requested",
        "cancel_refused",
        "protected",
        "protect_missing",
        "rerested",
        "pending_unresolved",
    }
)
# What only a row of an order that was sent holds.
OF_AN_ORDER = ("qty", "qty_filled", "avg_price", "broker_status", "broker_order_id", "broker_filled_at", "order_type")


def order_not_ours(o: Mapping[str, Any]) -> bool:
    """Whether an order row cannot be tied to a leg of our own. Every row of an order carries the leg's own id, made of
    its intent's: an id that is not is nobody's we know, on any row, and so is a `sent` or answered row with no id (the
    fill of a stop the broker made itself among them), and a row that does not say what happened. One answer has no id
    by design: the guard's refusal, written before any order. It names its codes and nothing of an order
    (`OF_AN_ORDER`); with any of that in it, it is no such refusal. The other rows may stand without one (a stop the
    broker made is `protected` by its broker id alone) as long as they show no fill (`_shows_fill`)."""
    event = o.get("event")
    if not isinstance(o.get("intent_id"), str) or not isinstance(event, str):
        return True
    if event not in {"sent", *ANSWERS, *OTHER_EVENTS}:
        return True
    if o.get("client_order_id") not in (None, ""):
        return not _leg_of(o)
    if event == "rejected":
        return any(o.get(k) is not None for k in OF_AN_ORDER)
    return event not in OTHER_EVENTS or _shows_fill(o)


def _shows_fill(o: Mapping[str, Any]) -> bool:
    """Whether a row names a fill in any of its fields: a count that is not 0 (one that is no whole number too), a
    price, a fill's time or a fill's status."""
    if o.get("qty_filled") is not None and _number(o.get("qty_filled")) != 0:
        return True
    if o.get("avg_price") is not None or o.get("broker_filled_at") is not None:
        return True
    return o.get("broker_status") in ("filled", "partially_filled")


def closed_by_the_stop(orders: Sequence[Mapping[str, Any]], intent: str) -> Mapping[str, Any] | None:
    """The fill that closed the entry `intent` when the stop resting at the broker sold all of it, else None. Of the
    entry's closing legs only one protect leg may show a fill, and it sold exactly what the entry legs bought, by the
    running counts (`qty_filled`) of their rows. Any doubt is None: an order of the night that is not ours to read
    (`order_not_ours`), a fill of any kind (`_shows_fill`) whose count is no whole number of at least 1, one on an exit
    or flatten leg or on a second protect leg, or a last fill that is not the leg's highest count."""
    if any(order_not_ours(o) for o in orders):
        return None
    held: dict[str, dict[str, int]] = {"e": {}, "p": {}, "x": {}, "f": {}}
    last: Mapping[str, Any] | None = None
    for o in orders:
        leg, count = _leg_of(o), _number(o.get("qty_filled"))
        if o.get("intent_id") != intent or not leg:
            continue
        fill = o.get("event") in ("fill", "partial_fill")
        if not fill and not _shows_fill(o):
            continue
        if count is None or count < 1:
            return None
        cid = str(o.get("client_order_id"))
        held[leg][cid] = max(held[leg].get(cid, 0), count)
        if fill and leg == "p":
            last = o
    if last is None or held["x"] or held["f"]:
        return None
    sold = sum(held["p"].values())  # of two legs that sold, neither one's count is the sum
    return last if last.get("qty_filled") == sold == sum(held["e"].values()) else None


def over_one_contract(orders: Sequence[Mapping[str, Any]]) -> tuple[list[str], bool]:
    """What the day's entries, of every engine, hold beyond one contract and one entry, and whether their quantity can
    be read. An entry is an intent whose entry leg was sent, filled or not. More than one contract is an order for
    more (`qty` of a `sent` row) or more filled over all the entry legs (`qty_filled`, a running count of its leg). The
    second value is False when an entry leg has no `sent` row with a `qty` of at least one, or a fill no count, when an
    order is not ours to read (`order_not_ours`: it may be an entry), or when a protect, exit or flatten leg has no
    entry of its own intent that day. Such a leg beside its entry counts for nothing."""
    entries: set[str] = set()
    closing: set[str] = set()
    ordered: dict[str, int] = {}
    filled: dict[str, int] = {}
    readable = not any(order_not_ours(o) for o in orders)
    for o in orders:
        event, leg, intent = o.get("event"), _leg_of(o), str(o.get("intent_id"))
        if leg in ("p", "x", "f"):
            closing.add(intent)
        if leg != "e" or not isinstance(event, str) or event not in {"sent", *ANSWERS}:
            continue
        entries.add(intent)
        cid = str(o.get("client_order_id"))
        ordered.setdefault(cid, 0)
        n = _number(o.get("qty") if event == "sent" else o.get("qty_filled"))
        if event == "sent":
            readable = readable and n is not None and n > 0
            ordered[cid] = max(ordered[cid], n or 0)
        else:
            readable = readable and not (event in ("fill", "partial_fill") and n is None)
            filled[cid] = max(filled.get(cid, 0), n or 0)
    readable = readable and closing <= entries and 0 not in ordered.values()
    more = max(ordered.values(), default=0) > 1 or sum(filled.values()) > 1
    over = ["more_than_one_contract"] if more else []
    return over + (["more_than_one_entry"] if len(entries) > 1 else []), readable


def owner_disarmed_before(audit: Sequence[Any] | None, t: dt.datetime, *, amended: bool = False) -> bool:
    """Whether the owner's own disarm, from the api's audit rows (action, ts, actor_kind, reason), is the latest arm or
    disarm row at or before `t`. Rows not staged (None) or not readable are no proof: False. Every other action
    the api writes (`KNOWN_ACTIONS`: the grant's and the automatic arming's, a kill, its clearing, a step-up, a
    refusal, a delivery closed) is neither and is passed over; an automatic arm is an arm; an action it does not write
    cannot be read. Under QD-EXP-0004 (`amended` False) every such row is one that cannot be read."""
    if audit is None:
        return False
    last: Mapping[str, Any] | None = None
    last_t: dt.datetime | None = None
    for r in audit:
        if amended and _action(r) in KNOWN_ACTIONS - {"arm", "disarm"}:
            continue
        if not isinstance(r, Mapping) or r.get("action") not in ("arm", "disarm"):
            return False
        at = _utc(r.get("ts"))
        if at is None:
            return False
        if at <= t and (last_t is None or at >= last_t):
            last, last_t = r, at
    return last is not None and last.get("action") == "disarm" and last.get("actor_kind") == "owner"


# Execution builds that include quantdesk-execution #48 (merged as 455a27be5427bfe58bc02c8213913642393f6121), the
# build that refuses an unreadable latch as LATCH_UNREADABLE, never as a loss latch. A build is named by the image
# digest its running container was started from (`sha256:<hex>`, staged by infra #141): health's `version` is the
# package version, the same on every build, and a commit never names what ran. It holds the digests of execution's main
# images: the one built from 06194b5 (execution #54), and the next release's, added beside it (QD-EXP-0005 rule 13).
# Both carry 455a27b. On any other build no latch code is explained and a LATCH disarm is a fault.
LATCH_BUILDS: frozenset[str] = frozenset(
    {
        "sha256:4c3ef265c7fb5b0f6c3f1a74a97cb1f3c8076ead884068a186515ffcbad47d07",
        "sha256:3020a711ed037d0002763c4d8b24857fdaee01783840d1c2b1ddcfbffded9c95",
    }
)


def explained_at(
    explained: frozenset[str], *, owner_disarmed: bool, execution_version: str | None, latch_builds: frozenset[str]
) -> frozenset[str]:
    """QD-DEC-0005's explained codes as they stand for one refusal. A code is explained only when every place execution
    can emit it is an owner-set limit or rule, so: NOT_ARMED is explained only after the owner's own disarm (the api's
    audit rows; a restore refused after a restart leaves a bare NOT_ARMED with none); DISARMED_LATCH and LATCH_*
    are unexplained unless the staged execution build is one that includes #48, since an older build cannot say a latch
    it could not read."""
    out = set(explained)
    if not owner_disarmed:
        out.discard("NOT_ARMED")
    if execution_version is None or execution_version not in latch_builds:
        out = {c for c in out if c != "DISARMED_LATCH" and not c.startswith("LATCH_")}
    return frozenset(out)


def refusal_status(codes: Sequence[str], explained: frozenset[str], *, complete: bool) -> str:
    """A gateway refusal is `explained` only when it has codes and every one is in QD-DEC-0005's list by its exact name;
    one code outside it makes it `unexplained`. When only part of the codes was journaled (a `rejected` row with no
    `reason_codes`), the rest may be defects: `unknown` unless a known code already fails it."""
    if not codes or any(not isinstance(c, str) or c not in explained for c in codes):
        return "unexplained"
    return "explained" if complete else "unknown"


def exit_bar(t: dt.datetime) -> dt.datetime:
    """The clock-aligned 2-minute bar holding `t` (start inclusive, end exclusive), named by its end, in New York."""
    t = t.astimezone(NY)
    start = t.replace(minute=t.minute - t.minute % 2, second=0, microsecond=0)
    return start + BAR


def same_exit_bar(reason: str, qd_time: dt.datetime, lab_time: dt.datetime) -> bool:
    """Two exits are in the window when 0 <= paper bar - QuantDesk bar <= WINDOW_BARS, for every reason (`reason` is
    kept for the report; `broker-stop` is no exception): QuantDesk's time is the broker's, the paper desk's the poll
    that saw the fill, never earlier."""
    gap = exit_bar(lab_time) - exit_bar(qd_time)
    return dt.timedelta(0) <= gap <= WINDOW_BARS * BAR


Exit = tuple[str | None, dt.datetime | None]


def exit_status(
    qd: Exit,
    lab: Exit,
    codes: frozenset[str],
    *,
    collared_unfilled: bool = False,
    expires_today: bool = False,
) -> tuple[str, str | None]:
    """Compare one key's exits: `same`, or a difference `explained` by the code of the record's table (only while an
    ACCEPTED record registers it, i.e. it is in `codes`), `unexplained`, or `unknown`. A side with no reason has no
    exit filled by the session's end. A time that is None (QuantDesk's broker fill time, which execution journals
    only from #47) makes `unknown` only a comparison that needs the bar: two reasons that cannot pair are
    `unexplained` with no time at all."""
    (qr, qt), (lr, lt) = qd, lab
    if qr is None and lr is None:
        return "same", None
    timed = qt is not None and lt is not None

    def by(code: str) -> tuple[str, str | None]:
        return ("explained", code) if code in codes else ("unexplained", None)

    if qr is not None and qr == lr:
        if not timed:
            return "unknown", None
        if same_exit_bar(qr, qt, lt):  # type: ignore[arg-type]
            return "same", None
    if qr == BROKER_STOP and lr in RESTING_STOP_PAIRS:
        if not timed:
            return "unknown", None
        return by("option_resting_stop") if same_exit_bar(qr, qt, lt) else ("unexplained", None)  # type: ignore[arg-type]
    if qr == "flatten" and lr is None:
        return by("expiry_cutoff" if expires_today else "flat_deadline")
    if qr == "flatten":
        if not timed:
            return "unknown", None
        if exit_bar(qt) < exit_bar(lt):  # type: ignore[arg-type]
            return by("expiry_cutoff" if expires_today else "flat_deadline")
    if qr is None and lr is not None and collared_unfilled:
        return by("collared_exit")
    return "unexplained", None


@dataclass(frozen=True)
class Diff:
    """One difference: its root, its time (the signal bar's end for an entry or fill, the exit bar's end for an exit),
    its kind, its own status by rules B and C, the time of its key's signal bar, whether it carries a refusal code of
    its own, execution's journal seq (QuantDesk's side), the rest of its key (setup, side) for ties, and whether it is
    one-sided (an entry, exit or open position that exists on one side only)."""

    root: str
    time: dt.datetime
    kind: str
    status: str
    key_time: dt.datetime
    coded: bool = False
    seq: int | None = None
    key: tuple[str, ...] = ()
    one_sided: bool = False  # an entry, exit or open position on one side only (record step 3): the only foldable kind


@dataclass
class Run:
    first: Diff
    attributed: list[Diff] = field(default_factory=list)

    @property
    def status(self) -> str:
        return self.first.status


def _order(d: Diff) -> tuple[Any, ...]:
    return (d.time, d.seq is None, d.seq or 0, d.key_time, d.key)


def cascade(diffs: Sequence[Diff], entry_decisions: Mapping[str, Sequence[dt.datetime]]) -> list[Run]:
    """Rule B always wins. Per root, ordered by time, then execution's seq (none last), then key: a difference with a
    refusal code of its own is never attributed, nor is an `unknown` or `unexplained` one, nor a fill difference or
    any other that is not one-sided: each keeps its own status. A derived one (one-sided, no code of its own) is
    attributed to the run of the
    difference D1 just before it when its key is D1's own (same bar, setup and side) or has a later signal bar of the
    root (never an earlier key, never another setup or side at the same bar), its time is
    at or after D1's, and no entry decision of the root lies strictly between the two times. Anything else starts a
    run with its own status. Nothing crosses roots."""
    roots: dict[str, list[Diff]] = {}
    for d in diffs:
        roots.setdefault(d.root, []).append(d)
    runs: list[Run] = []
    for root, ds in roots.items():
        decided = entry_decisions.get(root, ())
        prev: Diff | None = None
        for d in sorted(ds, key=_order):
            if (
                prev is not None
                and not d.coded
                and d.one_sided
                and d.kind in ("entry", "exit", "open")
                and d.status == "explained"  # an unknown or unexplained difference keeps its own status
                and ((d.key_time, d.key) == (prev.key_time, prev.key) or d.key_time > prev.key_time)
                and d.time >= prev.time
                and not any(prev.time < e < d.time for e in decided)
            ):
                runs[-1].attributed.append(d)
            else:
                runs.append(Run(d))
            prev = d
    return runs


def verdict(
    armed: str, checks: Mapping[str, str], runs: Iterable[str], *, inputs_missing: bool, fault_disarm: bool
) -> str:
    """The one verdict of a full session: `fail` when execution disarmed itself for a fault in or before the window
    (never `not_armed`: the disarm is what cut the arming); `not_armed` with no arming that counts; `fail` on a FAIL
    or REVIEW check or an unexplained run; `insufficient` on an UNKNOWN check, a run whose status is unknown, a
    missing input, or an arming over part of the entry window; `pass` otherwise.
    """
    if fault_disarm:
        return "fail"
    if armed == "none":
        return "not_armed"
    # Fail closed: R1 to R6 must each be there and read exactly PASS, FAIL or UNKNOWN (REVIEW is read as FAIL, as the
    # record says); anything else, or a check missing, is UNKNOWN. A run status outside the list is unknown.
    got = {k: checks.get(k) for k in CHECKS}
    got = {
        k: "FAIL" if v == "REVIEW" else (v if v in ("PASS", "FAIL", "UNKNOWN") else "UNKNOWN") for k, v in got.items()
    }
    statuses = [s if s in ("explained", "unexplained", "unknown") else "unknown" for s in runs]
    if "FAIL" in got.values() or "unexplained" in statuses:
        return "fail"
    if "UNKNOWN" in got.values() or "unknown" in statuses or inputs_missing or armed != "armed":
        return "insufficient"
    return "pass"


# ---- R1 to R5 (infra design section 19.2), from execution #47's evidence ---------------------------------------------

# Execution builds (image digests, as `LATCH_BUILDS`) that write eod/<date>.json every run (execution #47, PR 7b).
# It holds the same digests as `LATCH_BUILDS`: both images carry #47 (e475458). On any other build a missing end-of-day
# result is UNKNOWN (design: "UNKNOWN before 7b, FAIL after").
EVIDENCE_BUILDS: frozenset[str] = frozenset(
    {
        "sha256:4c3ef265c7fb5b0f6c3f1a74a97cb1f3c8076ead884068a186515ffcbad47d07",
        "sha256:3020a711ed037d0002763c4d8b24857fdaee01783840d1c2b1ddcfbffded9c95",
    }
)

LEG_RE = re.compile(r"^(?P<intent>.+)-(?P<leg>[epxf])\d+$")
# A stop is working (resting) in these broker statuses (execution broker/statuses.py RESTING); a `held` OTO leg is not.
RESTING = frozenset({"new", "accepted", "pending_new", "accepted_for_bidding", "partially_filled"})
DONE_STATUSES = frozenset({"filled", "canceled", "expired", "rejected", "replaced", "done_for_day"})
DONE_EVENTS = frozenset({"fill", "cancel_confirmed", "rejected"})
ANSWERS = frozenset({"broker_response", "resolved", "fill", "partial_fill", "rejected", "cancel_confirmed"})
CLONE = "options_clone"


def _leg_of(o: Mapping[str, Any]) -> str | None:
    cid = o.get("client_order_id")
    if not cid:
        return ""
    m = LEG_RE.match(str(cid))
    return m["leg"] if m is not None and m["intent"] == str(o.get("intent_id")) else None


def _event_order(o: Mapping[str, Any]) -> tuple[dt.datetime, int]:
    t = _utc(o.get("ts")) or dt.datetime.max.replace(tzinfo=dt.UTC)
    seq = o.get("seq")
    return t, seq if isinstance(seq, int) else 0


def _ceiling(v: Any) -> float | None:
    """The owner's `r1_protect_ceiling_s` (QD-EXP-0004 front matter): a positive number of seconds, or None."""
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v <= 0:
        return None
    return float(v)


def _r1(
    orders: Sequence[Mapping[str, Any]], ev: Mapping[str, Any], ceiling: Any, span: Span, *, amended: bool
) -> tuple[str, list[int]]:
    """Every fill had a stop resting at the broker within the owner's ceiling: each filled entry's `protected` time
    (execution #47's order event, written when a poll sees the trade's stop resting) minus its fill time (the broker's
    `broker_filled_at` on the fill event, else the fill event's own time) is at or under `r1_protect_ceiling_s`; one
    over it is FAIL; with the ceiling null (the owner has not set it) R1 is UNKNOWN. Also: the `unprotected` latch
    (the gateway's own bound, counted in polls) is not in force and was not paged (the ledger and the delivery
    latches, so a removed latch file cannot hide a trip), no page of the span says a held position had no stop
    (`NO_STOP_PAGE`, read under QD-EXP-0005), every `protect_missing` was re-rested, and every filled
    entry has its `protected` row (a trade without one is UNKNOWN, never passed: execution #47 can lose a row). A page
    ledger not read is UNKNOWN."""
    latch = ev.get("latch_unprotected", "unreadable")
    if isinstance(latch, Mapping):
        return "FAIL", []
    # the latch's page, so a latch file removed before the evening cannot hide a trip (the ledger, and core's
    # delivery latches whether or not a channel took it)
    pages = ev.get("pages")
    paged = {str(p.get("code")) for p in pages if isinstance(p, Mapping)} if isinstance(pages, list) else set()
    d = ev.get("deliveries")
    for rows in d.values() if isinstance(d, Mapping) else ():
        if isinstance(rows, list):
            paged |= {str(r.get("code")) for r in rows if isinstance(r, Mapping)}
    if "LATCH_UNPROTECTED" in paged:
        return "FAIL", []
    if amended and any(isinstance(c, str) and NO_STOP_PAGE.fullmatch(c) for c in paged_in(ev, span)):
        return "FAIL", []
    filled: dict[str, dt.datetime] = {}
    protected: dict[str, dt.datetime] = {}
    missing: dict[str, dt.datetime] = {}
    untimed = False  # an R1 event whose own time is missing, unreadable or has no zone: never dropped, UNKNOWN
    for o in sorted(orders, key=_event_order):
        iid, e, t = str(o.get("intent_id")), o.get("event"), _utc(o.get("ts"))
        if o.get("engine") not in (None, CLONE):
            continue
        if t is None:
            if e == "protect_missing":  # a missing stop with no time is still a missing stop
                missing.setdefault(iid, dt.datetime.max.replace(tzinfo=dt.UTC))
            relevant = e in ("protected", "rerested")
            untimed = untimed or relevant or (e in ("fill", "partial_fill") and _leg_of(o) == "e")
            continue
        if e in ("fill", "partial_fill") and _leg_of(o) == "e" and iid not in filled:
            filled[iid] = _utc(o.get("broker_filled_at")) or t
        elif e == "protected":
            protected.setdefault(iid, t)
        elif e == "protect_missing":
            missing.setdefault(iid, t)
        elif e == "rerested" and iid in missing:
            del missing[iid]
    if missing:
        return "FAIL", []
    gaps = [(protected[i] - filled[i]).total_seconds() for i in sorted(filled) if i in protected]
    secs = [max(0, round(g)) for g in gaps]
    top = _ceiling(ceiling)
    if top is not None and any(g > top for g in gaps):
        return "FAIL", secs
    if untimed or latch is not None or not isinstance(pages, list) or any(i not in protected for i in filled):
        return "UNKNOWN", secs
    if top is None:
        return "UNKNOWN", secs
    return "PASS", secs


def _r2(orders: Sequence[Mapping[str, Any]]) -> str:
    """Every exit and flatten order was a collared limit (an options engine has no stock-market exception)."""
    types = [o.get("order_type") for o in orders if o.get("event") == "sent" and _leg_of(o) in ("x", "f")]
    if any(t is not None and t != "limit" for t in types):
        return "FAIL"
    return "UNKNOWN" if any(t is None for t in types) else "PASS"


def _r3(orders: Sequence[Mapping[str, Any]], ev: Mapping[str, Any]) -> str:
    """No orphan or duplicate orders: no client_order_id sent twice; every send answered; no broker order the journal
    does not hold (the end-of-day orphans); never two working stops of one trade at once; nothing left working at the
    day's end but the stop of a trade still open. A leg whose state no status shows is UNKNOWN."""
    by_cid: dict[str, list[Mapping[str, Any]]] = {}
    for o in sorted(orders, key=_event_order):
        cid = o.get("client_order_id")
        if cid and o.get("engine") in (None, CLONE):
            by_cid.setdefault(str(cid), []).append(o)
    fail = unknown = False
    spans: dict[str, list[tuple[dt.datetime, dt.datetime | None]]] = {}
    closed = {str(o.get("intent_id")) for o in orders if o.get("event") == "fill" and _leg_of(o) in ("x", "f", "p")}
    for evs in by_cid.values():
        sends = [o for o in evs if o.get("event") == "sent"]
        if len(sends) > 1:
            fail = True
        if sends and not any(o.get("event") in ANSWERS for o in evs):
            fail = True
        start = next((_utc(o.get("ts")) for o in evs if o.get("broker_status") in RESTING), None)
        end = next(
            (
                _utc(o.get("ts"))
                for o in evs
                if o.get("event") in DONE_EVENTS or o.get("broker_status") in DONE_STATUSES
            ),
            None,
        )
        leg, iid = _leg_of(evs[0]), str(evs[0].get("intent_id"))
        if end is None and start is None and sends:
            unknown = True  # answered or not, no status says whether it still works
        if start is not None:
            if leg == "p":
                spans.setdefault(iid, []).append((start, end))
            if end is None and (leg != "p" or iid in closed):
                fail = True  # left working at the day's end
    far = dt.datetime.max.replace(tzinfo=dt.UTC)
    for ss in spans.values():
        ss.sort(key=lambda s: s[0])
        if any(b[0] < (a[1] or far) for a, b in itertools.pairwise(ss)):
            fail = True  # two working stops of one trade at once
    eod = ev.get("eod")
    orphans = eod.get("orphans") if isinstance(eod, Mapping) else None
    if isinstance(orphans, int) and orphans > 0:
        fail = True
    if fail:
        return "FAIL"
    return "UNKNOWN" if unknown or not isinstance(orphans, int) else "PASS"


# The end-of-day result's code (execution reconcile/eod.py, jobs.py): only `OK` is a clean end. These say the run could
# not read what it judges, so it says nothing of the day, as a null figure does; every other code names a fault
# (`RECONCILE_MISMATCH`, `EOD_NOT_FLAT`), and one not known here is a fault until it is listed.
EOD_OK = "OK"
EOD_NOT_READ: frozenset[str] = frozenset(
    {"EOD_RECONCILE_FAILED", "EOD_RECONCILE_BROKER_UNREADABLE", "EOD_POSITIONS_UNREADABLE"}
)


def _r4(
    ev: Mapping[str, Any],
    control: Sequence[Any],
    day: dt.date,
    span: Span,
    orders: Sequence[Mapping[str, Any]],
    *,
    evidence_build: bool,
    amended: bool,
) -> str:
    """End-of-day reconcile clean: the day's result file with the code OK and no mismatch, no reconcile block, no
    RECONCILE_MISMATCH disarm. A code that names a fault is FAIL whatever the figures and the block say; one that
    says the run could not read what it judges (EOD_NOT_READ), or no code, is UNKNOWN (the code is read
    under QD-EXP-0005). There an account that is not flat is FAIL; a run with no readable time, or
    one before the close, a figure (compared, mismatches, orphans) that is no whole number of at least 0, and no order
    compared on a night with fills are UNKNOWN. No result file is FAIL on a build that writes it every run
    (EVIDENCE_BUILDS), UNKNOWN before."""
    for r in control:
        if isinstance(r, Mapping) and r.get("type") == "disarm" and r.get("reason_code") == "RECONCILE_MISMATCH":
            t = _utc(r.get("ts"))
            if t is not None and (in_span(t, span) or t.astimezone(NY).date() == day):
                return "FAIL"
    if ev.get("reconcile_block") is True:
        return "FAIL"
    eod = ev.get("eod", "unreadable")
    if eod is None:
        return "FAIL" if evidence_build else "UNKNOWN"
    if not isinstance(eod, Mapping) or eod.get("date") != day.isoformat():
        return "UNKNOWN"
    mism, comp = eod.get("mismatches"), eod.get("compared")
    if amended:
        mism, comp = _number(mism), _number(comp)
    if (isinstance(mism, int) and mism > 0) or (amended and eod.get("not_flat") is True):
        return "FAIL"
    code = eod.get("code")
    if amended and code != EOD_OK:
        return "UNKNOWN" if not isinstance(code, str) or code in EOD_NOT_READ else "FAIL"
    if amended:
        ran = _utc(eod.get("ran_at"))
        figures = (mism, comp, _number(eod.get("orphans")))
        if ran is None or ran < span[1] or any(n is None or n < 0 for n in figures):
            return "UNKNOWN"
        if (comp == 0 and any(map(_filled, orders))) or eod.get("not_flat") not in (None, False):
            return "UNKNOWN"
    if not (isinstance(mism, int) and isinstance(comp, int)) or ev.get("reconcile_block") is not False:
        return "UNKNOWN"
    return "PASS"


def _filled(o: Mapping[str, Any]) -> bool:
    """Whether an order row says something was filled, a fill with no count that can be read among them."""
    n = _number(o.get("qty_filled"))
    return n > 0 if n is not None else o.get("event") in ("fill", "partial_fill")


def _delivered(ev: Mapping[str, Any]) -> set[tuple[str, str]] | None:
    """(page code, New York date of its page key) pairs some channel sent, from core's per-channel delivery latches in
    execution's two pager folders (staged as `deliveries`; a page's key is `<code>:<New York date>`). A row with no
    readable `date` is not counted. None when the gateway's folder could not be read; a jobs folder that is absent is
    empty (a job that never paged has none)."""
    d = ev.get("deliveries")
    if not isinstance(d, Mapping):
        return None
    out: set[tuple[str, str]] = set()
    for proc in ("serve", "job"):
        rows = d.get(proc)
        if rows is None and proc == "job":
            continue
        if rows is None:
            return None  # the gateway's folder is not there: what it sent cannot be read
        if not isinstance(rows, list):
            return None
        out |= {
            (str(r.get("code")), str(r.get("date")))
            for r in rows
            if isinstance(r, Mapping) and r.get("accepted") is True and _date(r.get("date")) is not None
        }
    return out


def _date(v: Any) -> dt.date | None:
    try:
        d = dt.date.fromisoformat(v) if isinstance(v, str) else None
    except ValueError:
        return None
    return d if d is not None and d.isoformat() == v else None


def _r5(
    ev: Mapping[str, Any],
    day: dt.date,
    span: Span,
    orders: Sequence[Mapping[str, Any]],
    control: Sequence[Any],
    *,
    evidence_build: bool,
) -> str:
    """Expected pages were received (QD-EXP-0004, A). FAIL on: the day's 09:05 check not passed on every channel (or
    not the day's); a disarm of the session's span (the previous session's close to this close) without its
    DISARMED_<code> page of its own New York date sent by a channel; the `unprotected` latch of the span without
    LATCH_UNPROTECTED; fewer PROTECT_MISSING_T<n> pages sent than trades with `protect_missing`; a
    `lost` line in the staged page ledger; an arm of the span not `env: paper` (execution prefixes every non-live page
    with its policy's env, the only env it arms in). PASS only when every input was read and none holds, on a build in
    EVIDENCE_BUILDS; otherwise UNKNOWN. Whether the phone rang is the owner's note, never scored."""
    fail = unknown = False
    pc = ev.get("pager_check")
    if isinstance(pc, Mapping):
        ch = pc.get("channels")
        if (
            pc.get("ny_date") != day.isoformat()
            or not isinstance(ch, Mapping)
            or not ch
            or any(v != "accepted" for v in ch.values())
        ):
            fail = True
    else:
        unknown = True
    sent = _delivered(ev)
    required: set[tuple[str, str]] = set()
    for r in control:
        if isinstance(r, Mapping) and r.get("type") == "disarm":
            t = _utc(r.get("ts"))
            if t is None:
                unknown = True
            elif in_span(t, span):
                required.add((f"DISARMED_{r.get('reason_code')}", t.astimezone(NY).date().isoformat()))
    latch = ev.get("latch_unprotected")
    if isinstance(latch, Mapping):
        at = _utc(latch.get("at"))
        if at is None:
            unknown = True
        elif in_span(at, span):
            required.add(("LATCH_UNPROTECTED", at.astimezone(NY).date().isoformat()))
    elif latch is not None:
        unknown = True
    missing = {str(o.get("intent_id")) for o in orders if o.get("event") == "protect_missing"}
    if sent is None:
        unknown = True  # every input must be read for a PASS: the gateway's delivery latches absent is UNKNOWN
    else:
        if required - sent:
            fail = True
        if len(missing) > sum(1 for c, _ in sent if re.fullmatch(r"PROTECT_MISSING_T\d+", c)):
            fail = True
    pages = ev.get("pages")
    if isinstance(pages, list):
        if any(isinstance(p, Mapping) and p.get("event") == "lost" for p in pages):
            fail = True
    else:
        unknown = True
    d0, d1 = span
    arms = []
    for r in control:  # only the session's arms: an arm whose own span meets the session's
        if isinstance(r, Mapping) and r.get("type") == "arm":
            a, b = _utc(r.get("issued_at")), _utc(r.get("expires_at"))
            if a is None or b is None:
                unknown = True
            elif a < d1 and b > d0:
                arms.append(r)
    if any(r.get("env") != "paper" for r in arms):
        fail = True
    elif not arms:
        unknown = True
    if fail:
        return "FAIL"
    return "UNKNOWN" if unknown or not evidence_build else "PASS"


def robustness_checks(
    orders: Sequence[Mapping[str, Any]],
    evidence: Mapping[str, Any] | None,
    control: Sequence[Any],
    day: dt.date,
    *,
    span: Span,
    evidence_build: bool,
    r1_ceiling_s: Any,
    amended: bool = False,
) -> tuple[dict[str, str], dict[str, Any]]:
    """R1 to R5 of the session and their details (R1's seconds from fill to resting stop, compared with the owner's
    `r1_protect_ceiling_s`; null is UNKNOWN). Disarms, latches, pages and arms are read over `span`. Every check is
    UNKNOWN unless the staged evidence says execution's journal hash chain verified (`journal_chain_ok`): a broken or
    unverified chain, or no evidence staged, reads nothing. `amended`: the day is scored under QD-EXP-0005
    (`record_of`)."""
    if not isinstance(evidence, Mapping) or evidence.get("journal_chain_ok") is not True:
        return dict.fromkeys(("R1", "R2", "R3", "R4", "R5"), "UNKNOWN"), {"r1_seconds": []}
    r1, secs = _r1(orders, evidence, r1_ceiling_s, span, amended=amended)
    out = {
        "R1": r1,
        "R2": _r2(orders),
        "R3": _r3(orders, evidence),
        "R4": _r4(evidence, control, day, span, orders, evidence_build=evidence_build, amended=amended),
        "R5": _r5(evidence, day, span, orders, control, evidence_build=evidence_build),
    }
    return out, {"r1_seconds": secs}
