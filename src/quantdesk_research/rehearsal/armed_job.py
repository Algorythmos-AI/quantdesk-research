"""The `armed` command of QD-EXP-0004 and, from its own first session on, QD-EXP-0005: one armed paper session of the
Options Clone, scored from the folder qd-rehearsal stages (infra #141) with the rules of `rehearsal.armed`, its
result written once.

Inputs (under <data>/rehearsal/options_clone/<day>/, as the staging manifest counts them): lab.jsonl (the paper desk's
decision lines), clone-decisions.jsonl, clone-journal.jsonl, execution-control.jsonl (arm and disarm records with
`env`), execution-orders.jsonl (order events with `reason_codes` and `broker_filled_at`), clone-plans.jsonl,
lab-plans.jsonl (absent when the paper desk's plans were not copied), api-audit.jsonl and api-snapshots.jsonl (the
api's arm and disarm rows, and its snapshots of the day as a count per `env`, for R6; absent when postgres was not
read), calendar.json and manifest.json (its `figures` for R6 and `sources` for the files read). For an arming the api
made by itself, api-audit.jsonl must also hold the owner's standing grant the arm names (`seq` on the grant row,
`grant_seq` on the arm row, the grant's `env`), every later row that ends a grant, and the rows that take an arming
back (`arm_seq` against the arm row's `seq`): without them such an arming is not the owner's.

Output: <out>/armed/options_clone/<day>.json, written once. It names differences by chain number, bar and status, and
refusals by their codes: never a symbol, price, figure or account.

Exit: 0 pass, 1 fail, 3 insufficient, 8 not_armed (each writes the result); 7 closed: the first full session from
`superseded_from` on, while the record `superseded_by` names is ACCEPTED, writes the closing report with no verdict; 6
not a full session (nothing written); 2 refused (a record not ACCEPTED: from QD-EXP-0005's first session on that
record, never QD-EXP-0004 in its place; the figures' hash not written, before the first session, already scored, a
later day scored, or the experiment already closed); 4 an input missing or unreadable, or an earlier day with no result
(sessions are scored in order: an earlier day staged with a paper arming must have its result first, and from
QD-EXP-0003's superseded_from on so must the full session before the day)."""

from __future__ import annotations

import datetime as dt
import json
import math
import os
import re
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from quantdesk_research.registry import decision_changes, execution_differences, explained_refusals
from quantdesk_research.rehearsal import lab_own_trades
from quantdesk_research.rehearsal.armed import (
    BROKER_STOP,
    EVIDENCE_BUILDS,
    EXIT_RULES,
    EXPERIMENT,
    FIRST_NIGHT_CAP,
    FIRST_NIGHT_RECORD,
    LATCH_BUILDS,
    LATER_NIGHT_RECORD,
    NY,
    SUCCESSOR,
    ArmedError,
    Diff,
    Span,
    accepted_in_time,
    after_first_line,
    arming,
    cascade,
    closed_by_the_stop,
    disarms,
    entry_before,
    exit_bar,
    exit_status,
    explained_at,
    first_night,
    first_night_capped,
    gate,
    in_span,
    is_automatic,
    known_actor,
    latch_loss,
    later_night,
    named_day,
    of_day,
    order_not_ours,
    over_one_contract,
    owner_disarmed_before,
    owner_values,
    r6,
    record_of,
    refusal_status,
    robustness_checks,
    standing_latch_paged,
    taken_back,
    under_grant,
    unjudged,
    unread_page,
    verdict,
)
from quantdesk_research.rehearsal.calendar import Calendar, CalendarError, read_calendar
from quantdesk_research.rehearsal.session import (
    LAB_ENTRY_ACTIONS,
    Insufficient,
    clone_keys,
    key_explanation,
    lab_entries,
    session_facts,
)

ENGINE = "options_clone"
# The clone's entry window, `day.first_entry` and `day.last_entry` of config/options_clone.yaml at the clone commit
# research pins (4f2ccbf): read from that pin, never chosen here.
FIRST_ENTRY, LAST_ENTRY = dt.time(10, 0), dt.time(14, 30)
A_PASS, A_FAIL, A_REFUSED, A_INSUFFICIENT, A_ERROR, A_NOT_A_SESSION, A_CLOSED, A_NOT_ARMED = 0, 1, 2, 3, 4, 6, 7, 8
EXIT_OF = {
    "pass": A_PASS,
    "fail": A_FAIL,
    "insufficient": A_INSUFFICIENT,
    "not_armed": A_NOT_ARMED,
    "closed": A_CLOSED,
}
REQUIRED = (
    "manifest.json",
    "calendar.json",
    "clone-journal.jsonl",
    "execution-control.jsonl",
    "execution-orders.jsonl",
    "clone-plans.jsonl",
)
# Every leg of a trade is journaled under the entry's intent id; core's client_order_id(intent, kind, seq) names the
# leg by its suffix (core ids.py LEGS), as the console's legOf reads it. A guard refusal has no client_order_id.
LEG = re.compile(r"^(?P<intent>.+)-(?P<leg>[epxf])\d+$")
IMAGE_DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
WORST = ("explained", "unknown", "unexplained")
FAULT_CODE = "page_lost_fail_closed"  # QD-DEC-0004's code explains nothing on armed paper (QD-DEC-0005's principle)
# What QD-EXP-0005 names and no staged input shows: every result lists it, so that no `pass` is read as covering it.
NOT_JUDGED = ("held_exit_time",)
Robustness = Callable[..., dict[str, str]]  # (base, *, span, r1_ceiling_s, amended)


class JobRefused(Exception):
    def __init__(self, code: int, why: str) -> None:
        super().__init__(why)
        self.code, self.why = code, why


def api_execution_disarms(audit: Sequence[Any] | None, control: Sequence[Any], span: Span) -> list[dict[str, Any]]:
    """The disarms execution sent the api by its own key (the audit rows with actor_kind `execution`) as control
    records, each timed by its record's own `ts` (staged as the row's issued_at), less those its journal already
    holds (the same code at the same time): every disarm the scorer counts, read once. A row is staged in the session
    whose span holds the row's own ts, so it is always counted there: when its record's time is missing or outside
    that span (an old record sent late), it is timed by the row's ts, never dropped."""
    have = {
        (r.get("reason_code"), _ts(r.get("ts")))
        for r in control
        if isinstance(r, Mapping) and r.get("type") == "disarm" and _ts(r.get("ts")) is not None
    }
    out: list[dict[str, Any]] = []
    for r in audit or []:
        if isinstance(r, Mapping) and r.get("action") == "disarm" and r.get("actor_kind") == "execution":
            rec_t = _ts(r.get("issued_at"))
            t = r.get("issued_at") if rec_t is not None and in_span(rec_t, span) else r.get("ts")
            if (r.get("reason"), _ts(t)) not in have:  # an untimed one is never matched: it is kept
                out.append({"type": "disarm", "ts": t, "reason_code": r.get("reason")})
                have.add((r.get("reason"), _ts(t)))
    return out


def robustness_staged(base: Path, *, span: Span, r1_ceiling_s: Any, amended: bool = False) -> dict[str, str]:
    """R1 to R5 of infra design section 19.2, from execution's evidence as qd-rehearsal stages it
    (execution-evidence.json: the end-of-day result, the reconcile block's presence, the unprotected latch, the 09:05
    pager check and the day's page ledger, execution #47) with the day's order events and control rows. A file that is
    missing or unreadable leaves its checks UNKNOWN, never PASS (armed.robustness_checks); R5 passes only on a build
    in EVIDENCE_BUILDS."""
    try:
        manifest = json.loads((base / "manifest.json").read_text(encoding="utf-8"))
        day = dt.date.fromisoformat(str(manifest["day"]))
        orders = _lines(base / "execution-orders.jsonl")
    except (OSError, ValueError, KeyError, TypeError):
        return dict.fromkeys(("R1", "R2", "R3", "R4", "R5"), "UNKNOWN")
    try:
        control = _lines(base / "execution-control.jsonl")
    except (OSError, ValueError):
        control = []
    try:  # R4 and R5 read every disarm the scorer counts: execution's sent by its key to the api too
        audit = _lines(base / "api-audit.jsonl") if (base / "api-audit.jsonl").is_file() else None
    except (OSError, ValueError):
        audit = None
    ev = _evidence(base)
    control = after_first_line(control, ev)
    control = [*control, *api_execution_disarms(audit, control, span)]
    version = manifest.get("execution_version") if isinstance(manifest, dict) else None
    checks, _ = robustness_checks(
        [o for o in orders if isinstance(o, dict)],
        ev,
        control,
        day,
        span=span,
        evidence_build=version is not None and version in EVIDENCE_BUILDS,
        r1_ceiling_s=r1_ceiling_s,
        amended=amended,
    )
    return checks


def _evidence(base: Path) -> dict[str, Any] | None:
    """execution-evidence.json as staged (infra #141), or None when it is missing or not a JSON object."""
    try:
        ev = json.loads((base / "execution-evidence.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return ev if isinstance(ev, dict) else None


def _lines(path: Path) -> list[Any]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def _bar_time(day: dt.date, hhmm: str) -> dt.datetime:
    return dt.datetime.combine(day, dt.time.fromisoformat(hhmm), NY)


def _ts(v: Any) -> dt.datetime | None:
    try:
        t = dt.datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo is not None else None


def _leg(o: Mapping[str, Any]) -> str | None:
    """The leg letter of one order event (e, p, x or f), "" for one with no client_order_id (a guard refusal), None
    for a client_order_id that is not the event's intent's."""
    cid = o.get("client_order_id")
    if cid is None or cid == "":
        return ""
    m = LEG.match(str(cid))
    return m["leg"] if m is not None and m["intent"] == str(o.get("intent_id")) else None


def _codes(o: Mapping[str, Any]) -> tuple[list[str], bool]:
    full = o.get("reason_codes")
    return ([str(c) for c in full], True) if isinstance(full, list) else ([str(o.get("reason_code"))], False)


def _named(rec: Any, field: str) -> dt.date | None:
    """The date a record's front matter names in `field`, None for null or no such key. Anything else refuses."""
    v = rec.meta.get(field)
    day = named_day(v)
    if v is not None and day is None:
        raise JobRefused(A_REFUSED, f"{rec.id}'s {field} is not a date")
    return day


def _key(p: Mapping[str, Any]) -> tuple[str, str, str, str]:
    return (str(p["root"]), str(p["signal_bar"]), str(p["setup"]), str(p["side"]))


def _rank(p: Mapping[str, Any]) -> tuple[int, str]:
    """A desk's plans at one key in entry order: by the trade id's running number (`<date>-O-<n>`), then the id."""
    tid = str(p.get("trade_id") or "")
    m = re.search(r"(\d+)$", tid)
    return (int(m.group(1)) if m else 0, tid)


def session_span(doc: Any, cal: Calendar, day: dt.date) -> Span:
    """The session's span (QD-EXP-0004 rules 1, 2): from the previous full session's close (a half day is not scored,
    so it never ends a span: 28 Dec 2026's span starts at 23 Dec 16:00) to this session's close, each read
    from its own row of the staged calendar (`close`, a New York time with its offset; a half day's is its own).
    Arms, disarms, latches and pages are all read over it, so an evening, weekend, holiday or half-day afternoon
    before the session is the session's and one after its close is the next session's. A close that is missing or
    not an aware time is a CalendarError, never a guess."""
    d = day - dt.timedelta(days=1)
    while cal.kind(d) != "full":  # a day not scored (half or closed) never ends a span
        d -= dt.timedelta(days=1)

    return close_of(doc, d), close_of(doc, day)


def close_of(doc: Any, x: dt.date) -> dt.datetime:
    """The close of session `x`, a half day's its own, from its one row of the staged calendar."""
    rows = [r for r in doc.get("sessions", []) if isinstance(r, Mapping) and r.get("date") == x.isoformat()]
    raw = rows[0].get("close") if len(rows) == 1 else None
    try:
        t = dt.datetime.fromisoformat(raw) if isinstance(raw, str) else None
    except ValueError:
        t = None
    if t is None or t.tzinfo is None or t.astimezone(NY).date() != x:
        raise CalendarError(f"no close of {x.isoformat()}")
    return t


def as_read(v: Any) -> str | None:
    """A front matter value as text for the result: a time in ISO form, None when it is not there."""
    return None if v is None else v.isoformat() if isinstance(v, dt.date) else str(v)


def is_number(v: Any) -> bool:
    return isinstance(v, int | float) and not isinstance(v, bool) and math.isfinite(v)


def arm_between_sessions(row: Any, doc: Any, cal: Calendar, day: dt.date, span: Span) -> bool:
    """Whether an audit row is an automatic arm of `span` that is of no session's day: the api arms a session on its own
    New York day, in the morning. One of this session's day is judged there (`of_day`); one of a half day, whose
    morning lies in the next full session's span, is the half day's up to its own close; one before the span is staged
    only for a row that names it, and is an earlier night's."""
    if not is_automatic(row) or of_day(row, day):
        return False
    for t in (_ts(row.get("ts")), _ts(row.get("issued_at"))):
        if t is not None and in_span(t, span):
            on = t.astimezone(NY).date()
            if cal.kind(on) != "half" or t > close_of(doc, on):
                return True
    return False


def score(
    day: dt.date,
    records: Sequence[Any],
    base: Path,
    robustness: Robustness = robustness_staged,
) -> dict[str, Any]:
    """The session's result document. Raises JobRefused for what is refused before any result."""
    try:
        experiment = record_of(records, day)
        gate(records, experiment)
        rec = next(r for r in records if r.id == experiment)
        owner = owner_values(rec, next(r for r in records if r.id == EXPERIMENT), day)
    except ArmedError as e:
        raise JobRefused(A_REFUSED, str(e)) from None
    amended = experiment == SUCCESSOR  # which rules this session is scored by, once, for every rule below
    first = _named(rec, "first_session")
    if first is None or day < first:
        raise JobRefused(A_REFUSED, f"{day.isoformat()} is before the first armed session")
    # Only the scoring record's own closing counts: QD-EXP-0004's, once filled in, names QD-EXP-0005's first session,
    # which that record scores. A `closed` file there would take the place of its one result.
    since = _named(rec, "superseded_from")
    closing = since is not None and day >= since
    if closing:
        successor = next((r for r in records if r.id == rec.meta.get("superseded_by")), None)
        if successor is None or successor.status != "ACCEPTED":
            raise JobRefused(
                A_REFUSED,
                f"{experiment} names {rec.meta.get('superseded_by')} as its successor, not ACCEPTED: no close",
            )
    for r in records:  # an end of the paper period that either record names holds for a session of the later one
        live_from = _named(r, "live_from") if r.id in (experiment, EXPERIMENT) else None
        if not closing and live_from is not None and day >= live_from:
            raise JobRefused(
                A_REFUSED, f"{day.isoformat()} is on or after live_from ({live_from}): not a paper session"
            )
    missing = [n for n in REQUIRED if not (base / n).is_file()]
    if missing:
        raise JobRefused(A_ERROR, "input missing: " + ", ".join(missing))
    from quantdesk_research.jobs.cli import _check_manifest, _Refused  # the staging contract QD-EXP-0003 checks

    try:
        has_lab = _check_manifest(base, day)
        manifest = json.loads((base / "manifest.json").read_text(encoding="utf-8"))
        cal_doc = json.loads((base / "calendar.json").read_text(encoding="utf-8"))
        cal = read_calendar(cal_doc, day)
        control = after_first_line(_lines(base / "execution-control.jsonl"), _evidence(base))
        orders = _lines(base / "execution-orders.jsonl")
        cplans = _lines(base / "clone-plans.jsonl")
        lplans = _lines(base / "lab-plans.jsonl") if (base / "lab-plans.jsonl").is_file() else None
        journal = _lines(base / "clone-journal.jsonl")
        clone = _lines(base / "clone-decisions.jsonl") if (base / "clone-decisions.jsonl").is_file() else []
        lab = _lines(base / "lab.jsonl") if has_lab else None
    except _Refused as e:
        raise JobRefused(A_ERROR, e.text) from None
    except (OSError, ValueError) as e:
        if isinstance(e, CalendarError):
            raise JobRefused(A_ERROR, f"the staged calendar cannot be trusted ({e})") from None
        raise JobRefused(A_ERROR, f"the staged inputs cannot be read ({type(e).__name__})") from None
    if cal.kind(day) != "full":
        raise JobRefused(A_NOT_A_SESSION, f"not_scored: {cal.kind(day)}_day ({day.isoformat()} is not a full session)")
    if closing:
        return {"experiment": experiment, "day": day.isoformat(), "experiment_state": "closed", "verdict": "closed"}
    try:
        span = session_span(cal_doc, cal, day)
    except CalendarError as e:
        raise JobRefused(
            A_ERROR, f"the previous session's close cannot be read from the staged calendar ({e})"
        ) from None
    # The api's audit rows: absent or unreadable, the day is at best insufficient, never not_armed (rule 2).
    try:
        audit = _lines(base / "api-audit.jsonl") if (base / "api-audit.jsonl").is_file() else None
        audit_unreadable = False
    except (OSError, ValueError):
        audit, audit_unreadable = None, True
    # execution's build as infra #141 stages it: its running container's image digest. Anything else (a package
    # version, a commit) never names the build that ran, so it is unknown and no latch code is explained.
    version = manifest.get("execution_version")
    version = version if isinstance(version, str) and IMAGE_DIGEST.fullmatch(version) else None
    explained = explained_refusals(records) - ({FIRST_NIGHT_CAP} if amended else set())
    automatic = [
        (r, under_grant(audit or [], r)) for r in audit or [] if amended and is_automatic(r) and of_day(r, day)
    ]
    # The first automatic night's one-entry refusal is explained by QD-DEC-0007 alone, on such a night, and for each
    # refusal only after an entry of that night (`entry_before`): the order service sends the code for a fault too. The
    # record counts only when it was accepted before the session opened, by its own `accepted_at`.
    under_yes = any(granted != "no" for _, granted in automatic)
    passed = first_night(_evidence(base), span[1]) == "passed"

    def explains_the_cap(rid: str) -> bool:
        return FIRST_NIGHT_CAP in explained_refusals(records, rid) and any(
            r.id == rid and accepted_in_time(r, day) for r in records
        )

    capped = under_yes and not passed and explains_the_cap(FIRST_NIGHT_RECORD)
    # On an automatic night after the first one the order service's own record of the night says whether the limit still
    # held (QD-DEC-0008). None: that record does not speak of this session, and nothing below differs from before it.
    later: str | None = None
    if under_yes and passed and explains_the_cap(LATER_NIGHT_RECORD):
        later = later_night(_evidence(base), day, [r for r, _ in automatic])
    by_intent: dict[str, list[Mapping[str, Any]]] = {}
    for o in orders:
        by_intent.setdefault(str(o.get("intent_id")), []).append(o)
    # Several plans at one key are each a QuantDesk entry (QD-EXP-0004 B): listed per key, in trade id order.
    cplans_at: dict[tuple[str, str, str, str], list[Mapping[str, Any]]] = {}
    for p in sorted((p for p in cplans if p.get("entry_id")), key=_rank):
        cplans_at.setdefault(_key(p), []).append(p)
    qd_sent = set(cplans_at)
    key_of = {str(p["entry_id"]): k for k, ps in cplans_at.items() for p in ps}
    # An entry that more than one plan names has one set of fills between them: no such plan's exit can be read.
    named = [str(p["entry_id"]) for ps in cplans_at.values() for p in ps]
    shared = {e for e in named if named.count(e) > 1} if amended else set()

    def entry_rows_of(p: Mapping[str, Any]) -> list[Mapping[str, Any]]:
        return [o for o in by_intent.get(str(p["entry_id"]), []) if _leg(o) in ("", "e")]

    # Every refusal of the day, listed by its codes and read against QD-DEC-0005 as it stood when it was made: the
    # scan runs before anything can stop the scoring, so an early `insufficient` still lists (and fails on) them.
    unreadable_latch = any("LATCH_UNREADABLE" in _codes(o)[0] for o in orders if o.get("event") == "rejected")
    refusals: list[dict[str, Any]] = []
    refusal_of: dict[tuple[str, ...], str] = {}
    roots_seen = sorted({k[0] for k in qd_sent})
    refused_runs: list[str] = []
    # Every `rejected` row of the day, any intent and any leg, with a clone plan line or not; only a refusal of the
    # entry (no client_order_id, or the -e leg) of a planned key is that key's refusal.
    rejected_rows = (o for o in orders if o.get("event") == "rejected")
    for o in sorted(rejected_rows, key=lambda o: (str(o.get("ts")), o.get("seq") or 0)):
        k = key_of.get(str(o.get("intent_id")))
        got, complete = _codes(o)
        at = _ts(o.get("ts"))
        limit = FIRST_NIGHT_CAP in got and (capped or later in ("held", "unknown")) and entry_before(orders, o)
        here = explained_at(
            explained | {FIRST_NIGHT_CAP} if limit else explained,
            owner_disarmed=at is not None and owner_disarmed_before(audit, at, amended=amended),
            execution_version=version,
            latch_builds=LATCH_BUILDS,
        )
        # the night's record not known: the limit cannot be told from a fault; `unknown`, unless another code fails it
        st = refusal_status(got, here, complete=complete and not (limit and later == "unknown"))
        if _leg(o) not in ("", "e"):
            st = "unexplained"  # a protect, exit or flatten leg refused: no owner limit may block an exit
        refused_runs.append(st)  # every refusal counts: unexplained fails, unknown is at best insufficient
        if k is not None and _leg(o) in ("", "e"):
            refusal_of[k] = max(refusal_of.get(k, st), st, key=WORST.index)  # the worst refusal of the key counts
            where = {"chain": f"chain {roots_seen.index(k[0]) + 1}", "bar": k[1]}
        else:
            where = {"chain": "no plan" if k is None else f"chain {roots_seen.index(k[0]) + 1}", "bar": _ny_hhmm(o)}
        refusals.append({**where, "codes": got, "status": st})
    # Every entry leg execution sent for the clone that day must be a clone plan's entry: one whose intent no plan
    # line names (an order the clone never planned) is an unexplained difference, whatever the paper desk did.
    planned = {str(p.get("entry_id")) for p in cplans if p.get("entry_id")}
    unplanned = {
        str(o.get("intent_id"))
        for o in orders
        if o.get("event") != "rejected"
        and _leg(o) == "e"
        and o.get("engine") in (None, "options_clone")
        and str(o.get("intent_id")) not in planned
    }
    if unplanned:
        refused_runs.append("unexplained")
    # An arming counts only when it is the owner's: every owner arm row of the api's audit log before `last_entry`
    # must be taken by execution under `env: paper` (an arm with the identical issued_at), and only those taken arms
    # (with execution's disarms) can make the session armed. Without the audit rows the session is at best
    # insufficient. An arm the api made by itself counts exactly as the owner's own when it was made under his
    # standing grant in force at that time (`under_grant`) and the api did not take it back (`taken_back`); one made
    # without that grant, or taken back, is no arming and fails the session, journaled or not. Under QD-EXP-0004
    # an automatic arm is no owner's arm and its actor is one nobody knows. Only the automatic rows of the session's own
    # New York day are judged (`of_day`): the span can hold another day's, a half day's among them.
    matched, unmatched, not_owner, before, earlier = _arms_taken(audit, control, day, span, amended=amended)
    no_grant = any(granted == "no" for _, granted in automatic)
    two = len(automatic) > 1  # the api makes one attempt a night: two is a known fault, both taken or not
    try:
        between = amended and any(arm_between_sessions(r, cal_doc, cal, day, span) for r in audit or [])
    except CalendarError as e:
        raise JobRefused(A_ERROR, f"a half day's close cannot be read from the staged calendar ({e})") from None
    withdrawn = any(granted != "no" and taken_back(audit or [], r, day) for r, granted in automatic)
    # The owner's own disarm through the api never reaches execution's journal: it cuts the arming here, from the
    # api's audit rows, so a day the owner disarmed inside the window reads `partial` (it is never a fault).
    # Every api disarm row cuts the arming, whatever its actor (rule 2). One by execution's key is execution's own
    # disarm, read as one in its journal is (a fault unless a loss latch); a row whose actor infra staged as unknown
    # (arm or disarm) makes the session at best insufficient, and so does a row of the automatic actor that is not one
    # of its own kinds (`known_actor`).
    owner_disarms = [
        {"type": "disarm", "ts": r.get("ts"), "reason_code": "OWNER_API"}
        for r in audit or []
        if isinstance(r, Mapping) and r.get("action") == "disarm"
    ]
    exec_disarms = api_execution_disarms(audit, control, span)
    unknown_actor = any(
        isinstance(r, Mapping) and not (known_actor(r) if amended else r.get("actor_kind") in ("owner", "execution"))
        for r in audit or []
    )
    refusal_codes = {c for o in orders if o.get("event") == "rejected" for c in _codes(o)[0]}
    try:
        armed = arming(
            [r for r in control if not (isinstance(r, Mapping) and r.get("type") == "arm")] + matched + owner_disarms,
            day,
            FIRST_ENTRY,
            LAST_ENTRY,
        )
        fault = disarms(
            [*control, *exec_disarms],
            span,
            latch_loss=latch_loss(
                refusal_codes,
                _evidence(base),
                build_ok=version is not None and version in LATCH_BUILDS and not unreadable_latch,
                amended=amended,
            ),
        )
    except ArmedError as e:
        raise JobRefused(A_ERROR, str(e)) from None
    doubts = unjudged(audit, day) if amended and audit is not None else []  # each: at best insufficient
    if earlier:
        doubts.append("earlier_arm_in_force")
    if amended and unread_page(_evidence(base), span):
        doubts.append("unread_page")
    # The first automatic night is one contract and one entry (the owner's limit): more of either fails the session.
    # So is a later one that the order service's record of the night says was held to the limit (QD-DEC-0008).
    # An automatic night that nothing readable places before or after the first one is not judged. Where the mark is
    # staged but not readable the limit is read as in force, as the order service itself reads such a mark.
    over: list[str] = []
    if under_yes:
        mark = first_night(_evidence(base), span[1])
        if mark in ("missing", "unreadable"):
            doubts.append("first_night_mark")
        if later == "unknown":
            doubts.append("auto_night")
        if mark in ("first", "unreadable") or later == "held" or first_night_capped(orders):
            over, readable = over_one_contract(orders)
            if not readable:
                doubts.append("first_night_quantity")
    if amended and any(order_not_ours(o) for o in orders):
        doubts.append("unread_order")
    if armed == "none" and (audit is None or before or unknown_actor or doubts):
        armed = "unknown"  # no owner's arm can be read (or one before the span): never not_armed, at best insufficient
    doc: dict[str, Any] = {"experiment": experiment, "day": day.isoformat(), "armed": armed}
    if amended:
        doc["not_judged"] = list(NOT_JUDGED)
        doc["accepted_at"] = {
            r.id: as_read(r.meta.get("accepted_at")) for r in records if r.id in (SUCCESSOR, FIRST_NIGHT_RECORD)
        }
        doc["owner_values"] = {
            "from": EXPERIMENT if owner.late else SUCCESSOR,
            "paper_figures_sha256": owner.figures,
            "r1_protect_ceiling_s": owner.ceiling if is_number(owner.ceiling) else None,
            "stop_fill_decides_exit": owner.stop_fill_decides,
            "stale_refusal_is_quote_age": owner.stale_refusals,
        }
    if later is not None:
        read = next(r.meta.get("accepted_at") for r in records if r.id == LATER_NIGHT_RECORD)
        doc["later_night"] = {"record": LATER_NIGHT_RECORD, "accepted_at": as_read(read), "limit": later}
    # An entry of ours the paper desk could not make because of trades of its own that we were refused (QD-DEC-0009)
    silent = next((r for r in records if r.id == lab_own_trades.RECORD and r.status == "ACCEPTED"), None)
    uses: list[dict[str, Any]] | None = [] if amended and silent and accepted_in_time(silent, day) else None
    if silent is not None and uses is not None:
        when = as_read(silent.meta.get("accepted_at"))
        doc["lab_own_trades"] = {"record": silent.id, "accepted_at": when, "uses": uses}
    if doubts:
        doc["unjudged"] = doubts
    if unplanned:
        doc["unplanned_entries"] = len(unplanned)
    if over:
        doc["one_contract_night"] = over
    broken = bool(unplanned) or bool(over)  # fails the session as a fault disarm does
    if fault == "fault":
        doc["disarm"] = "fault"
    elif amended and standing_latch_paged(_evidence(base), span):
        # a standing latch paged in the span with no disarm row counted above: execution latched itself all the same
        fault = "fault"
        doc["disarm"] = "standing_latch"
    elif withdrawn:
        fault = "fault"
        doc["disarm"] = "arm_withdrawn"
    elif unmatched:
        fault = "fault"
        doc["disarm"] = "arm_not_taken"
    elif not_owner or no_grant:
        fault = "fault"
        doc["disarm"] = "arm_not_from_owner"
    elif two:
        fault = "fault"
        doc["disarm"] = "two_automatic_arms"
    elif between:
        fault = "fault"
        doc["disarm"] = "arm_of_another_day"
    if armed == "none" and fault != "fault" and not broken:  # an entry sent unarmed is never `not_armed`
        return {**doc, "verdict": "not_armed"}
    checks = dict(robustness(base, span=span, r1_ceiling_s=owner.ceiling, amended=amended))
    try:
        snapshots = _lines(base / "api-snapshots.jsonl") if (base / "api-snapshots.jsonl").is_file() else None
    except (OSError, ValueError):
        snapshots = None  # unreadable: R6 is UNKNOWN, never PASS
    checks["R6"], r6_fields = r6(manifest.get("figures"), owner.figures, snapshots=snapshots)
    notes: list[str] = []
    if audit is None:
        notes.append(
            f"the api's audit rows were {'unreadable' if audit_unreadable else 'not staged'}: no owner's arm is "
            "read and no NOT_ARMED refusal is explained"
        )
    if armed == "unknown":  # whether the owner armed cannot be read: no entry can be judged
        fd = fault == "fault" or broken
        v = verdict("partial", checks, refused_runs, inputs_missing=True, fault_disarm=fd)
        why = "arm_before_span" if before else ("unknown_actor" if unknown_actor or not doubts else doubts[0])
        return {
            **doc,
            "verdict": v,
            "insufficient": "audit_missing" if audit is None else why,
            "checks": checks,
            "r6_fields": r6_fields,
            "refusals": refusals,
            "notes": notes,
        }
    accepted = {r.id for r in records if r.status == "ACCEPTED"}
    codes = {**execution_differences(records), **decision_changes(records)} if "QD-DEC-0001" in accepted else {}
    codes = {k: v for k, v in codes.items() if k != FAULT_CODE}
    diffs: list[Diff] = []
    missing_input = lplans is None or audit is None or unknown_actor or bool(doubts)
    if unknown_actor:
        notes.append(
            "an api audit row of the span has an actor neither the owner's nor execution's: at best insufficient"
        )
    if lplans is None:
        notes.append("the paper desk's plans were not staged: its fills and exits are unknown")
    facts = session_facts(journal, day)
    try:
        if lab is None:
            raise Insufficient("lab_missing")
        if not facts.ended:
            raise Insufficient("clone_not_ended")
        lab_keys = lab_entries(lab)
        seen = clone_keys(clone)
    except Insufficient as e:
        # an entry the clone never planned fails like a fault disarm (it is never `not_armed`)
        v = verdict(armed, checks, refused_runs, inputs_missing=True, fault_disarm=fault == "fault" or broken)
        return {
            **doc,
            "verdict": v,
            "insufficient": e.code,
            "checks": checks,
            "r6_fields": r6_fields,
            "refusals": refusals,
            "notes": notes,
        }
    lplans_at: dict[tuple[str, str, str, str], list[Mapping[str, Any]]] = {}
    for p in sorted(lplans or [], key=_rank):
        lplans_at.setdefault(_key(p), []).append(p)
    roots = sorted({k[0] for k in lab_keys | qd_sent})
    chain = {r: f"chain {i + 1}" for i, r in enumerate(roots)}
    for r in refusals:  # renumbered over both desks' roots
        if r["chain"].startswith("chain "):
            r["chain"] = chain[roots_seen[int(r["chain"].split()[1]) - 1]]
    decisions: dict[str, list[dt.datetime]] = {}
    for k in lab_keys | qd_sent:
        decisions.setdefault(k[0], []).append(_bar_time(day, k[1]))

    def add(
        k: tuple[str, ...],
        kind: str,
        status: str,
        coded: bool = False,
        seq: int | None = None,
        at: Any = None,
        one_sided: bool = False,
    ) -> None:
        t = at or _bar_time(day, k[1])
        key_t = _bar_time(day, k[1])
        diffs.append(Diff(k[0], t, kind, status, key_t, coded=coded, seq=seq, key=(k[2], k[3]), one_sided=one_sided))

    def bought(p: Mapping[str, Any]) -> bool:
        return any(o.get("event") in ("fill", "partial_fill") and _leg(o) == "e" for o in entry_rows_of(p))

    def ours_at(k: tuple[str, str, str, str]) -> str | None:
        """What became of our entry at `k`, where the bot has exactly one plan and its entry is no other plan's."""
        at_key = [p for p in cplans if (p.get("root"), p.get("signal_bar"), p.get("setup"), p.get("side")) == k]
        if len(at_key) != 1 or not at_key[0].get("entry_id") or str(at_key[0]["entry_id"]) in shared:
            return None
        (p,) = at_key
        if bought(p):
            return lab_own_trades.FILLED
        rows = by_intent.get(str(p["entry_id"]), [])
        sent = any(o.get("event") in ("sent", "fill", "partial_fill") or _leg(o) != "" for o in rows)
        return lab_own_trades.REFUSED if refusal_of.get(k) == "explained" and not sent and not p.get("filled") else None

    def the_word(p: Mapping[str, Any], before: Any) -> tuple[str, dt.datetime | None]:
        """Whether a trade of ours lost, and when it was sold, by the one word staged on its closing fill, if that row
        stood in the order service's journal before the row `before`: later, the bot could not know it. A journal whose
        chain is not whole says nothing."""
        if (_evidence(base) or {}).get("journal_chain_ok") is not True:
            return lab_own_trades.UNKNOWN, None
        rows = [o for o in by_intent.get(str(p.get("entry_id")), []) if o.get("lost") is not None]
        if len(rows) != 1 or str(p.get("entry_id")) in shared:
            return lab_own_trades.UNKNOWN, None
        (o,) = rows
        known = o["lost"] in (lab_own_trades.LOST, lab_own_trades.WON) and _leg(o) in ("p", "x", "f")
        if not known or not is_number(o.get("seq")) or not is_number(before) or o["seq"] >= before:
            return lab_own_trades.UNKNOWN, None
        return str(o["lost"]), _ts(o.get("broker_filled_at"))

    def we_held_a_trade(before: Any) -> bool:
        """Whether an entry of ours bought before the row `before`, and nothing of it had been sold whole by then."""
        early = [o for o in orders if o.get("engine") in (None, "options_clone") and is_number(o.get("seq"))]
        fills = [o for o in early if o.get("event") in ("fill", "partial_fill") and o["seq"] < before]
        sold = {str(o.get("intent_id")) for o in fills if o["event"] == "fill" and _leg(o) != "e"}
        return any(_leg(o) == "e" and str(o.get("intent_id")) not in sold for o in fills)

    def an_order_of_ours_worked(before: Any) -> bool:
        """Whether an entry order of ours, sent before the row `before`, had not ended there; true if nobody can say.
        One the broker was found not to have (`ABSENT_AFTER_WINDOW`) has not ended: the bot reads it as unknown and asks
        for nothing more. One sent again after its end works again."""
        over = ("fill", "cancel_confirmed", "rejected")
        ours = [o for o in orders if _leg(o) == "e" and o.get("engine") in (None, "options_clone")]
        if not is_number(before) or not all(is_number(o.get("seq")) for o in ours):
            return True
        early = [o for o in ours if o["seq"] < before]
        ended = [(str(o["client_order_id"]), o["seq"]) for o in early if o.get("event") in over]
        sent = [(str(o["client_order_id"]), o["seq"]) for o in early if o.get("event") == "sent"]
        return any(not any(e == cid and after > seq for e, after in ended) for cid, seq in sent)

    def by_its_own_trades(k: tuple[str, str, str, str]) -> bool:
        """Whether QD-DEC-0009 speaks of our entry at `k`; each time it does, the use is listed in the result."""
        if uses is None or lab is None or lplans is None:
            return False
        rows = entry_rows_of(cplans_at[k][0])
        received = next((o for o in rows if o.get("event") == "intent_received"), {})
        first = received.get("seq")
        desks = lab_own_trades.Desks(
            lab=lab,
            lab_plans=lplans_at,
            ours_at=ours_at,
            our_trades=[
                lab_own_trades.Own(
                    (str(p.get("root")), str(p.get("signal_bar")), str(p.get("setup")), str(p.get("side"))),
                    _ts(p.get("filled_at")),
                    _ts(p.get("exit_at")) if p.get("state") == "closed" else None,
                    *the_word(p, first),
                )
                for p in cplans
                if p.get("filled") or (p.get("entry_id") and bought(p))
            ],
            read=_ts,
            asked=_ts(received.get("ts")),
        )
        end = _bar_time(day, k[1])
        use = lab_own_trades.use_of(k, end, desks)
        # our own decision line must say that the bot asked there, and the order service that it asked at that time
        said = seen.get(k, [])
        asked = bool(said) and all(x.chosen and x.action in LAB_ENTRY_ACTIONS for x in said)
        times = [_ts(o.get("ts")) for o in rows]
        in_time = all(t is not None and end <= t <= end + lab_own_trades.BAR for t in times)
        ours = [t for t in desks.our_trades if t.filled is None or t.filled <= end]
        placed = all(t.key[0] in chain for t in ours)
        if (
            use is None
            or not asked
            or not in_time
            or not placed
            or an_order_of_ours_worked(first)
            or we_held_a_trade(first)
        ):
            return False
        uses.append(
            {
                "chain": chain[k[0]],
                "bar": k[1],
                "blocks": use.blocks,
                "codes": sorted({c for o in rows if o.get("event") == "rejected" for c in _codes(o)[0]}),
                "trades": [
                    {"chain": chain[t.key[0]], "bar": t.key[1], "ours": t.ours}
                    | ({"contract": "not compared"} if t.ours == lab_own_trades.REFUSED else {})
                    for t in use.trades
                ],
                "our_own_blocks_possible": use.ours_possible,
                "our_trades": [
                    {"chain": chain[t.key[0]], "bar": t.key[1], "lost": t.lost}
                    for t in sorted(ours, key=lambda t: t.key[1])
                ],
            }
        )
        uses.sort(key=lambda u: (u["bar"], u["chain"]))
        return True

    def compare(k: tuple[str, str, str, str], qp: Mapping[str, Any] | None, lp: Mapping[str, Any] | None) -> None:
        """One QuantDesk entry at `k` (its plan `qp`) against the paper desk's entry of the same rank (`lp`)."""
        ev = entry_rows_of(qp) if qp is not None else []
        if qp is not None and str(qp["entry_id"]) in shared:
            notes.append(
                f"{k[1]}: more than one of the bot's plans names this one entry: whose exit its fills are is unknown"
            )
            add(k, "exit", "unknown")
        rejected = [o for o in ev if o.get("event") == "rejected"]
        qd_filled = any(o.get("event") in ("fill", "partial_fill") and _leg(o) == "e" for o in ev)
        # a key the paper desk entered with no plan line copied: whether it filled is unknown, never False
        lab_filled: bool | None = (
            bool(lp.get("filled")) if lp is not None else (None if lplans is None or k in lab_keys else False)
        )
        if qp is not None:  # every filled exit leg is matched: the paper desk's plan holds one exit
            closing = {
                str(o.get("client_order_id"))
                for o in by_intent.get(str(qp["entry_id"]), [])
                if o.get("event") in ("fill", "partial_fill") and _leg(o) in ("p", "x", "f")
            }
            if len(closing) > 1:
                add(k, "exit", "unexplained")  # a filled exit with no counterpart
                return
        if k in lab_keys and qp is None:
            sigs = [x.sig for x in seen.get(k, [])]
            # milder than QD-EXP-0003's table, so only on the owner's own word (QD-EXP-0005 rule 15)
            told = key_explanation(sigs, codes, stale_refusals=owner.stale_refusals) is not None
            st = "explained" if told else "unexplained"
            add(k, "entry", st, one_sided=True)  # the paper desk's entry alone
            return
        if qp is not None and k not in lab_keys:
            add(k, "entry", "unknown" if by_its_own_trades(k) else "unexplained", one_sided=True)  # QuantDesk only
            return
        if rejected and not qd_filled:  # an explained refusal explains only a missing entry
            st = refusal_of[k]
            if lab_filled is None:
                st = "unexplained" if st == "unexplained" else "unknown"
            if lab_filled is not False or st != "explained":  # an unknown refusal is never dropped
                add(k, "entry", st, coded=True, seq=rejected[-1].get("seq"))
            return
        if lab_filled is None:
            add(k, "fill", "unknown")
            return
        if qd_filled != lab_filled:
            add(k, "fill", "unexplained")
            return
        if qd_filled and qp is not None and lp is not None and str(qp["entry_id"]) not in shared:
            # milder than QD-EXP-0004 for some nights, so only on the owner's own word (QD-EXP-0005 rule 14)
            by_stop = owner.stop_fill_decides and closed_by_the_stop(orders, str(qp["entry_id"])) is not None
            st, at = _exit(day, k, qp, lp, by_intent, frozenset(codes), notes, by_stop=by_stop)
            if st != "same":
                add(k, "exit", st, at=at)

    for k in sorted(lab_keys | qd_sent):
        qs, ls = cplans_at.get(k, []), lplans_at.get(k, [])
        # Each entry at a key is compared with the other desk's entry of the same rank; a different count at the key
        # (plans, or entry legs sent beyond its plans) is an unexplained difference: two entries are never one.
        legs = {str(o.get("client_order_id")) for p in qs for o in entry_rows_of(p) if o.get("event") == "sent"}
        n_lab = max(len(ls), 1) if k in lab_keys else 0
        if qs and (len(legs) > len(qs) or (n_lab and n_lab != len(qs))):
            add(k, "entry", "unexplained")
            continue
        for i in range(max(len(qs), n_lab, 1)):  # one desk alone at the key: each of its entries is one-sided
            compare(k, qs[i] if i < len(qs) else None, ls[i] if i < len(ls) else None)
    runs = cascade(diffs, decisions)
    statuses = [r.status for r in runs] + refused_runs  # any unexplained refusal fails, whatever the paper desk did
    v = verdict(armed, checks, statuses, inputs_missing=missing_input, fault_disarm=fault == "fault" or broken)
    return {
        **doc,
        "verdict": v,
        "checks": checks,
        "r6_fields": r6_fields,
        "runs": [
            {
                "chain": chain[r.first.root],
                "kind": r.first.kind,
                "bar": r.first.key_time.astimezone(NY).strftime("%H:%M"),
                "status": r.status,
                "attributed": len(r.attributed),
            }
            for r in runs
        ],
        "refusals": refusals,
        "notes": notes,
    }


def _exit(
    day: dt.date,
    k: tuple[str, ...],
    qd: Mapping[str, Any],
    lab: Mapping[str, Any],
    by_intent: Mapping[str, list[Mapping[str, Any]]],
    codes: frozenset[str],
    notes: list[str],
    *,
    by_stop: bool,
) -> tuple[str, dt.datetime | None]:
    """One key's exits. QuantDesk's time is the broker's fill time of the leg that closed the position, found under
    the entry's intent id by its client_order_id suffix: the protect leg (`-p`) for `broker-stop`, else the exit and
    flatten legs (`-x`, `-f`). Where none is journaled the time is None (never the plan's `exit_at`), so only a
    comparison that needs the bar is `unknown`. The paper desk's time is its poll's. A `flatten` reads the contract's
    expiry date from the plan: expiring that day it is `expiry_cutoff`, else `flat_deadline`; with no expiry staged,
    both readings must agree or the comparison is `unknown`. With `by_stop` (`closed_by_the_stop`, where
    QD-EXP-0005's `stop_fill_decides_exit` is true) a plan closed with any other reason is read as `broker-stop`: the
    bot keeps its own word when the stop fills just as it asks to sell."""
    qr = str(qd.get("exit_reason") or "") or None
    wrote = qd.get("exit_reason")
    if by_stop and qd.get("state") == "closed" and isinstance(wrote, str) and wrote.strip() and wrote != BROKER_STOP:
        word = wrote if wrote in EXIT_RULES else "a reason the record does not name"
        notes.append(
            f"{k[1]}: the stop resting at the broker sold all of QuantDesk's position: its exit is read from the leg "
            f"that filled, as {BROKER_STOP} (the bot wrote: {word})"
        )
        qr = BROKER_STOP
    legs = ("p",) if qr == BROKER_STOP else ("x", "f")
    rows = [o for o in by_intent.get(str(qd.get("entry_id")), []) if _leg(o) in legs]
    fills = [o for o in rows if o.get("event") in ("fill", "partial_fill")]
    qt = _ts(fills[-1].get("broker_filled_at")) if fills else None
    if qr is not None and qt is None:
        notes.append(f"{k[1]}: no broker fill time journaled for QuantDesk's exit: only its reason is compared")
    sent = any(o.get("event") == "sent" for o in rows) and not fills
    # Whether a desk exited is its plan's state and reason, never whether a time is there. Only `closed` with a reason
    # is a known exit; any other state (no state, `open`, `exiting`, QuantDesk's `unresolved`) or no reason is
    # unknown on that side, and so is the exit check.
    lr = str(lab.get("exit_reason") or "") or None
    lt = _ts(lab.get("exit_at"))
    for side, plan, reason in (("QuantDesk's", qd, qr), ("the paper desk's", lab, lr)):
        if plan.get("state") != "closed" or reason is None:
            notes.append(f"{k[1]}: {side} plan is not closed with an exit reason ({plan.get('state')}): unknown")
            return "unknown", exit_bar(qt) if qt else (exit_bar(lt) if lt else None)
    expiry = qd.get("expiry")
    q, lab_exit = (qr, qt), (lr, lt)
    if isinstance(expiry, str) and expiry:
        st, _ = exit_status(q, lab_exit, codes, collared_unfilled=sent, expires_today=expiry == day.isoformat())
    else:
        readings = {exit_status(q, lab_exit, codes, collared_unfilled=sent, expires_today=e)[0] for e in (True, False)}
        st = readings.pop() if len(readings) == 1 else "unknown"
    at = exit_bar(qt) if qt else (exit_bar(lt) if lt else None)
    return st, at


def _ny_hhmm(o: Mapping[str, Any]) -> str:
    t = _ts(o.get("ts"))
    return t.astimezone(NY).strftime("%H:%M") if t is not None else "unknown"


def _arms_taken(
    audit: Sequence[Any] | None, control: Sequence[Any], day: dt.date, span: Span, *, amended: bool
) -> tuple[list[Any], bool, bool, bool, bool]:
    """The journal's paper arms that are the owner's, and whether an owner arm went untaken. The api writes an arm's
    `issued_at` as its now to the second (api control.py) and execution journals the record unchanged (gateway), while
    the audit row's own time has microseconds: so each owner arm row is matched by a journal arm under `env: paper`
    whose `issued_at` is identical to the row's staged record `issued_at` (a row staged without it: its time cut to
    the second), and whose row env, when staged, is paper. Each journal arm matches at most one row (by index). A row
    at or before `last_entry` (infra stages them from the previous session's close) with no match is untaken
    (execution refused it, or took it under another env);
    a journal arm no row matches is not counted, and one issued in `span` (the previous session's close to this
    close, the span the rows are staged for) makes the third value True: an arm not from the owner (a row whose actor
    infra staged as `unknown` is never the owner's). With no audit rows staged every paper arm is read, and the caller
    makes the session at best `insufficient` (an input is missing), never `not_armed`. The fourth value: a paper arm
    issued at or before the span's start (its owner row, if any, is outside the staged rows) still in force at
    `first_entry`: it can be matched neither way, so the caller makes the session at best `insufficient`.
    Under QD-EXP-0005 (`amended`) an arm row of the api's automatic actor is read as an owner arm row is, in
    every sentence above, when it was made under the owner's standing grant in force at that time and the api did not
    take it back, and it is untaken whenever it was made (`last_entry` is for the owner's own arms); any other one is
    no owner's row. Two exceptions, neither of which can arm a night by itself:
    - one whose own times are missing or contradict (`under_grant` is `unclear`): it is never untaken, and where no
      journal arm has its `issued_at` it accounts for one journal arm of the span no row matches (the caller makes the
      session at best `insufficient`);
    - one of another New York day than the session's: its journal arm is set aside. The fifth value: such an arm is
      still in force at `first_entry`, so the caller makes the session at best `insufficient`."""
    if audit is None:
        return [r for r in control if isinstance(r, Mapping) and r.get("type") == "arm"], False, False, False, False
    cutoff = dt.datetime.combine(day, LAST_ENTRY, NY)
    arms: list[tuple[dt.datetime, Any]] = []
    for r in control:
        if isinstance(r, Mapping) and r.get("type") == "arm" and r.get("env") == "paper":
            t = _ts(r.get("issued_at"))
            if t is not None:
                arms.append((t, r))
    taken: set[int] = set()
    aside: set[int] = set()  # the journal arms of another day's automatic arms
    loose = 0  # automatic arms whose times are in doubt and that no journal arm matches
    unmatched = False
    for r in audit:
        t = _ts(r.get("ts")) if isinstance(r, Mapping) else None
        if t is None:
            raise JobRefused(A_ERROR, "the api's audit rows cannot be read")
        if r.get("action") != "arm":
            continue
        granted = under_grant(audit, r) if amended and is_automatic(r) else "no"
        other_day = granted != "no" and not of_day(r, day)
        if r.get("actor_kind") != "owner" and (granted == "no" or (not other_day and taken_back(audit, r, day))):
            continue
        if granted == "unclear" and _ts(r.get("issued_at")) is None:
            loose += 1
            continue
        if "issued_at" in r:
            issued = _ts(r.get("issued_at"))
            if issued is None:
                raise JobRefused(A_ERROR, "an owner arm row's issued_at cannot be read")
        else:
            issued = t.replace(microsecond=0)
        paper = r.get("env", "paper") == "paper"
        i = next((n for n, (at, _) in enumerate(arms) if paper and n not in taken and at == issued), None)
        if i is not None:
            taken.add(i)
            if other_day:
                aside.add(i)
        elif granted == "unclear":
            loose += 1
        elif not other_day and (granted == "yes" or t <= cutoff):
            # staged from the previous session's close: an arm the evening before counts too. The cutoff is for the
            # owner's own arms only: an automatic one that was not taken counts whenever it was made
            unmatched = True
    not_owner = sum(n not in taken and in_span(at, span) for n, (at, _) in enumerate(arms)) > loose
    start = dt.datetime.combine(day, FIRST_ENTRY, NY)
    ends = [_ts(arms[n][1].get("expires_at")) for n in aside]
    if None in ends:
        raise JobRefused(A_ERROR, "execution's control records cannot be read")
    earlier = any(end is not None and end > start for end in ends)
    before = any(
        n not in taken and at <= span[0] and (_ts(r.get("expires_at")) or at) > start for n, (at, r) in enumerate(arms)
    )
    return [arms[n][1] for n in sorted(taken - aside)], unmatched, not_owner, before, earlier


def _in_order(staged: Path, results: Path, day: dt.date, records: Sequence[Any]) -> None:
    """Sessions are scored in order (QD-EXP-0004 rule 3, as QD-EXP-0003 rule 4): every earlier day, from the first
    session, staged with an arming under `env: paper` that touches it must have a readable result before `day` is
    scored. A day QD-EXP-0003 scored (no paper arming) is not this experiment's. The order runs on over QD-EXP-0005's
    first session: the two records' days are one row of sessions."""
    rec = next((r for r in records if getattr(r, "id", None) == EXPERIMENT), None)
    try:
        first = dt.date.fromisoformat(str(rec.meta["first_session"])) if rec is not None else None
    except (KeyError, ValueError):
        first = None
    if first is None or not staged.is_dir():
        return  # the gate refuses these
    for d_dir in sorted(staged.iterdir()):
        try:
            d = dt.date.fromisoformat(d_dir.name)
        except ValueError:
            continue
        if not (first <= d < day) or not d_dir.is_dir():
            continue
        try:
            control = _lines(d_dir / "execution-control.jsonl")
            touched = arming(control, d, dt.time(0, 0), dt.time(23, 59)) != "none"
        except (OSError, ValueError, ArmedError):
            raise JobRefused(A_ERROR, f"the staged arming of {d.isoformat()} cannot be read: score it first") from None
        if not touched:
            continue
        try:  # a half day (or a closed day) is never scored, so it never holds a later session back (rules 1, 3)
            own = read_calendar(json.loads((d_dir / "calendar.json").read_text(encoding="utf-8")), d)
            if own.kind(d) != "full":
                continue
        except (OSError, ValueError):
            raise JobRefused(
                A_ERROR, f"the staged calendar of {d.isoformat()} cannot be read: score it first"
            ) from None
        p = results / f"{d.isoformat()}.json"
        try:
            ok = isinstance(json.loads(p.read_text(encoding="utf-8")).get("verdict"), str)
        except (OSError, ValueError, AttributeError):
            ok = False
        if not ok:
            raise JobRefused(A_ERROR, f"{d.isoformat()} was armed on paper and has no readable result: score it first")
    # From QD-EXP-0003's superseded_from on, every full session is this record's (not_armed included): the full
    # session before `day`, by the day's staged calendar, must have its result here.
    old = next((r for r in records if getattr(r, "id", None) == "QD-EXP-0003"), None)
    since_raw = old.meta.get("superseded_from") if old is not None else None
    if since_raw is None:
        return
    try:
        since = dt.date.fromisoformat(str(since_raw))
        cal = read_calendar(json.loads((staged / day.isoformat() / "calendar.json").read_text(encoding="utf-8")), day)
        before = cal.full_sessions(cal.start, day - dt.timedelta(days=1))
    except (OSError, ValueError, CalendarError):
        raise JobRefused(A_ERROR, "the staged calendar cannot name the session before this one") from None
    if not before:
        raise JobRefused(A_ERROR, "the staged calendar holds no full session before this one")
    prev = before[-1]
    if prev < since or prev < first:
        return
    p = results / f"{prev.isoformat()}.json"
    try:
        ok = isinstance(json.loads(p.read_text(encoding="utf-8")).get("verdict"), str)
    except (OSError, ValueError, AttributeError):
        ok = False
    if not ok:
        raise JobRefused(A_ERROR, f"the full session of {prev.isoformat()} has no readable result: score it first")


def write_once(path: Path, doc: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.{os.getpid()}.tmp"
    try:
        tmp.write_text(json.dumps(doc, sort_keys=True, indent=1) + "\n", encoding="utf-8")
        os.link(tmp, path)  # never replaces a written result
    finally:
        tmp.unlink(missing_ok=True)


def _uses_line(doc: Mapping[str, Any]) -> str:
    """How often QD-DEC-0009 was used, on a session where it counts; "" on any other."""
    if "lab_own_trades" not in doc:
        return ""
    n = len(doc["lab_own_trades"]["uses"])
    said = f"; {lab_own_trades.RECORD} used {n} time{'' if n == 1 else 's'}"
    return said + (": read the session by hand" if n else "")


def run(
    data: Path,
    out: Path,
    day: dt.date,
    records: Sequence[Any],
    robustness: Robustness | None = None,
) -> tuple[int, str]:
    """Score `day` and write its result once. Returns the exit code and one line for the owner."""
    folder = out / "armed" / ENGINE
    target = folder / f"{day.isoformat()}.json"
    try:
        try:  # before anything else: with no record that can score the day, nothing is read or written
            experiment = record_of(records, day)
        except ArmedError as e:
            raise JobRefused(A_REFUSED, str(e)) from None
        if target.exists():
            raise JobRefused(A_REFUSED, f"the result of {day.isoformat()} is already written, once")
        later = sorted(p.name for p in folder.glob("*.json") if p.name > target.name) if folder.is_dir() else []
        if later:
            raise JobRefused(A_REFUSED, f"a later session ({later[-1][:10]}) is already scored")
        for p in sorted(folder.glob("*.json")) if folder.is_dir() else []:
            try:
                written = json.loads(p.read_text(encoding="utf-8"))
                state, whose = written.get("experiment_state"), written.get("experiment")
            except (OSError, ValueError, AttributeError):
                state = whose = None
            # QD-EXP-0004's close does not end QD-EXP-0005, which supersedes it; any other close ends the scoring
            if state == "closed" and not (experiment == SUCCESSOR and whose == EXPERIMENT):
                raise JobRefused(A_REFUSED, f"{whose or experiment} is closed ({p.stem})")
        _in_order(data / "rehearsal" / ENGINE, folder, day, records)
        rb = robustness if robustness is not None else robustness_staged  # looked up at call time
        doc = score(day, records, data / "rehearsal" / ENGINE / day.isoformat(), rb)
        write_once(target, doc)
    except JobRefused as e:
        if e.code == A_NOT_A_SESSION:  # a half day or a closed day: logged, no result, never holds a later day
            return e.code, f"{day.isoformat()}: {e.why}"
        return e.code, f"{day.isoformat()}: refused ({e.why})"
    except FileExistsError:
        return A_REFUSED, f"{day.isoformat()}: refused (the result is already written, once)"
    v = str(doc["verdict"])
    unexplained = sum(1 for r in doc.get("runs", []) if r["status"] == "unexplained")
    return EXIT_OF[v], (
        f"{day.isoformat()}: {v}; checks {doc.get('checks', {})}; unexplained runs {unexplained}; "
        f"refusals {len(doc.get('refusals', []))}"
        + (f"; not judged: {', '.join(doc['not_judged'])}" if "not_judged" in doc else "")
        + (
            f"; {SUCCESSOR}'s accepted_at reads {doc['accepted_at'][SUCCESSOR]}, no time before the open: "
            f"{EXPERIMENT}'s values are used"
            if doc.get("owner_values", {}).get("from") == EXPERIMENT
            else ""
        )
        + _uses_line(doc)
    )
