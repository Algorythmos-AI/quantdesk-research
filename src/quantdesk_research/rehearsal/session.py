"""QD-EXP-0003, the disarmed rehearsal of the Options Clone: both desks' decision lines of one session, the verdict.

The paper desk's entries (its `entered` and `entry-refused` lines) are matched, key by key, against the clone's
would-be entries: signals the clone refused only because execution is not armed. The key is (root, bar, setup, side)
exactly as both desks write them; `bar` is the HH:MM New York end of the 2-minute bar. A paper-desk entry with no
would-be entry at its key is explained only by the record's fixed table of clone fields to QD-DEC-0001 codes; every
other one is unexplained. QuantDesk-only would-be entries are counted, never scored.

Keys embed a name and never leave this module except in the drift input files; the verdict carries counts and codes.
"""

from __future__ import annotations

import datetime as dt
import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any
from zoneinfo import ZoneInfo

from quantdesk_research.rehearsal.record import Figures

NY = ZoneInfo("America/New_York")
ENGINE = "options_clone"
EXPERIMENT = "QD-EXP-0003"
PAPER_QUOTE_MAX_AGE_S = 60.0  # the paper desk's quote-age limit that QD-DEC-0001's quote_max_age replaced
STALE_CODE = "QUOTE_STALE"  # market-data's quality code for a quote older than its limit (5 s for an option)
CLONE_QUOTE_MAX_AGE_S = 5.0  # QD-DEC-0001 `quote_max_age`: a quote "older than 5 seconds" is not an entry candidate
OPEN, CLOSE = dt.time(9, 30), dt.time(16, 0)
AFTERNOON = "14:00"  # a paper-desk file with no bar at or after this did not run its entry window
LAB_ENTRY_ACTIONS = ("entered", "entry-refused")
BAR = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
NOT_ARMED = "not-armed"
BARS_QUALITY = "levels_bars_quality"

# The record's table, fixed before any result was viewed: a failed gate -> its QD-DEC-0001 decision-change code.
OFF_CODES = {
    "clock-skew": "skew_enforced",
    "calendar": "calendar_mismatch_off",
    "events": "macro_row_fail_closed",
    "journal": "journal_fail_closed",
    # QD-DEC-0004's safety difference: a priority-5 page lost turns entries off for the day; it explains a signal only
    # while that record is ACCEPTED (the command passes its code in only then)
    "pages-lost": "page_lost_fail_closed",
}
SAFETY_RECORD = "QD-DEC-0004"
PAGE_LOST_CODE = "page_lost_fail_closed"

Key = tuple[str, str, str, str]


class Insufficient(Exception):
    """The session cannot be scored; `code` says why (a lowercase code, never input text)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _code(text: Any) -> str:
    c = re.sub(r"[^a-z0-9_]+", "_", str(text).lower()).strip("_")
    return c if c and c[0].isalpha() else "refused"


def _shaped(rec: Any, code: str) -> tuple[str, str, str, list[Mapping[str, Any]]]:
    """(root, bar, action, signals) of one decision line, or Insufficient(code)."""
    if not isinstance(rec, Mapping):
        raise Insufficient(code)
    root, bar, action, sigs = rec.get("root"), rec.get("bar"), rec.get("action"), rec.get("signals", [])
    if not (isinstance(root, str) and root and isinstance(bar, str) and BAR.match(bar) and isinstance(action, str)):
        raise Insufficient(code)
    if not isinstance(sigs, list) or not all(isinstance(s, Mapping) for s in sigs):
        raise Insufficient(code)
    for s in sigs:
        if not (isinstance(s.get("setup"), str) and isinstance(s.get("side"), str)):
            raise Insufficient(code)
    return root, bar, action, sigs


def _live(sigs: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    return [s for s in sigs if not s.get("already")]


def _key(root: str, bar: str, s: Mapping[str, Any]) -> Key:
    return (root, bar, str(s["setup"]), str(s["side"]))


def lab_entries(lines: Sequence[Any]) -> set[Key]:
    """The paper desk's entries: per `entered` or `entry-refused` line, its last signal that is not `already`."""
    out: set[Key] = set()
    late = False
    for rec in lines:
        root, bar, action, sigs = _shaped(rec, "lab_shape")
        late = late or bar >= AFTERNOON
        if action in LAB_ENTRY_ACTIONS:
            live = _live(sigs)
            if not live:
                raise Insufficient("lab_shape")  # a decision to enter names the signal it entered
            out.add(_key(root, bar, live[-1]))
    if not late:
        raise Insufficient("lab_short")
    return out


@dataclass(frozen=True)
class Seen:
    """One clone signal as its decision line holds it: the line's action, and whether it is the line's last live signal
    (the one an `entered` line entered)."""

    action: str
    chosen: bool
    sig: Mapping[str, Any]


def clone_keys(lines: Sequence[Any]) -> dict[Key, list[Seen]]:
    """Every signal of the clone that is not `already`, by key, as read. It judges nothing: what counts as a QuantDesk
    entry is `is_quantdesk_entry`, and what makes a session not a disarmed one is `disarmed_breach`."""
    out: dict[Key, list[Seen]] = {}
    for rec in lines:
        root, bar, action, sigs = _shaped(rec, "clone_shape")
        live = _live(sigs)
        for i, s in enumerate(live):
            out.setdefault(_key(root, bar, s), []).append(Seen(action, i == len(live) - 1, s))
    return out


def would_be(s: Mapping[str, Any]) -> bool:
    """Refused only because execution is not armed: every other gate of the clone passed."""
    return (
        not s.get("already")
        and s.get("failed") == ["off"]
        and s.get("reason") == "entries-off"
        and s.get("why") == {"codes": [NOT_ARMED]}
    )


def is_quantdesk_entry(seen: Seen) -> bool:
    """QD-EXP-0003's QuantDesk entry: a would-be entry (not armed, nothing else refused). The one place this is
    decided; an armed run would read `seen.action == "entered" and seen.chosen` here instead."""
    return would_be(seen.sig)


def disarmed_breach(facts: SessionFacts, keys: Mapping[Key, Sequence[Seen]]) -> bool:
    """The clone's side says execution was armed, or cannot say: its `armed` row is not `false`, or it entered."""
    return facts.gateway_armed is not False or any(x.action == "entered" for xs in keys.values() for x in xs)


def _utc(v: Any) -> dt.datetime | None:
    try:
        t = dt.datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo is not None else None


def execution_armed(records: Sequence[Any], day: dt.date) -> bool:
    """Execution's own records say it was armed at some moment of the session: an `arm` record is armed from its
    `issued_at` until the earlier of its `expires_at` and the first `disarm` after it, and that span overlaps the
    session's 09:30 to 16:00 New York. A record that cannot be read refuses the session (Insufficient)."""
    open_at = dt.datetime.combine(day, OPEN, NY)
    close_at = dt.datetime.combine(day, CLOSE, NY)
    arms: list[tuple[dt.datetime, dt.datetime]] = []
    disarms: list[dt.datetime] = []
    for r in records:
        if not isinstance(r, Mapping) or r.get("type") not in ("arm", "disarm"):
            raise Insufficient("execution_records_shape")
        if r["type"] == "arm":
            a, b = _utc(r.get("issued_at")), _utc(r.get("expires_at"))
            if a is None or b is None:
                raise Insufficient("execution_records_shape")
            arms.append((a, b))
        else:
            t = _utc(r.get("ts"))
            if t is None:
                raise Insufficient("execution_records_shape")
            disarms.append(t)
    for a, b in arms:
        end = min([b, *(t for t in disarms if t >= a)])
        if a < close_at and end > open_at:
            return True
    return False


def _gate_value(s: Mapping[str, Any], name: str) -> Any:
    g = s.get("gates")
    one = g.get(name) if isinstance(g, Mapping) else None
    return one.get("value") if isinstance(one, Mapping) else None


def _gate_code(s: Mapping[str, Any], gate: str, *, stale_refusals: bool) -> str | None:
    value = _gate_value(s, gate)
    if gate == "halt":
        return "halt_pause"
    if gate == "expiry-day":
        return "expiry_cutoff"
    if gate == "shock":
        return "shock_pause" if isinstance(value, Mapping) and "paused_until" in value else None
    if gate == "event":
        v = str(value)
        return "macro_row_fail_closed" if v.startswith("macro-malformed") or v == "earnings-malformed" else None
    if gate == "contract":
        miss = s.get("contract_miss")
        age = miss.get("age_s") if isinstance(miss, Mapping) else None
        stale = isinstance(miss, Mapping) and miss.get("reason") == "stale-quote"
        ok = stale and isinstance(age, int | float) and not isinstance(age, bool) and age <= PAPER_QUOTE_MAX_AGE_S
        return "quote_max_age" if ok or (stale_refusals and _stale_only(miss)) else None
    return None


def _stale_only(miss: Any) -> bool:
    """A `quote-not-usable` refusal that was for the quote's age alone, at an age QD-DEC-0001's change covers.
    QD-EXP-0003's table does not name this reason: it is read so only under QD-EXP-0005 rule 15, on the owner's yes
    (`stale_refusals`), and by nobody else. The clone
    writes that one reason for every quote market-data does not call usable (stale, crossed, locked, no size,
    future-dated, a halted name), so the reason says nothing by itself. It is the record's change only when all of
    these hold: `codes`, market-data's quality codes for that quote as the clone received them, is a list holding the
    stale code and nothing else; `age_s` is a real number over 5 and at most 60 (QD-DEC-0001: a quote "older than 5
    seconds" is not a candidate, where the paper desk took one of at most 60 s; exactly 5 s is not older than 5 s);
    and `halted`, which the clone writes at its last look, where market-data's word covers the halt state too, is
    absent or exactly false. Anything else, a missing field included, is not."""
    if not isinstance(miss, Mapping) or miss.get("reason") != "quote-not-usable":
        return False
    codes, age = miss.get("codes"), miss.get("age_s")
    if not isinstance(codes, list) or codes != [STALE_CODE] or miss.get("halted", False) is not False:
        return False
    if not isinstance(age, int | float) or isinstance(age, bool):
        return False
    return CLONE_QUOTE_MAX_AGE_S < age <= PAPER_QUOTE_MAX_AGE_S


def explanation(s: Mapping[str, Any], changes: Mapping[str, str], *, stale_refusals: bool = False) -> list[str] | None:
    """The QD-DEC-0001 codes that explain why this signal is not a would-be entry, sorted; None when any failed gate
    has no code in the record's table, or a code is not registered in the decision record. `stale_refusals`: see
    `_stale_only`."""
    failed = s.get("failed")
    if not isinstance(failed, list) or not failed or would_be(s):
        return None
    codes: set[str] = set()
    for i, gate in enumerate(failed):
        if gate == "off":
            why = s.get("why")
            off = why.get("codes") if isinstance(why, Mapping) and i == 0 else None
            if not isinstance(off, list) or not off:
                return None  # `off` after an earlier gate (kill, the entries-off file, a latch): no code
            for c in off:
                if c == NOT_ARMED:
                    continue
                mapped = OFF_CODES.get(str(c))
                if mapped is None:
                    return None
                codes.add(mapped)
            continue
        code = _gate_code(s, str(gate), stale_refusals=stale_refusals)
        if code is None:
            return None
        codes.add(code)
    if not codes or not codes <= set(changes):
        return None
    return sorted(codes)


# ---------------------------------------------------------------- the clone's journal
@dataclass(frozen=True)
class SessionFacts:
    armed_row: bool
    ended: bool
    no_session: bool
    half_day: bool
    gateway_armed: bool | None  # the `armed` row's field: None when missing, null, or not a boolean
    names: tuple[str, ...]
    dropped_bars_quality: frozenset[str]


def _row_day(r: Mapping[str, Any]) -> dt.date | None:
    s = r.get("session")
    if isinstance(s, str):
        try:
            return dt.date.fromisoformat(s[:10])
        except ValueError:
            return None
    try:
        t = dt.datetime.fromisoformat(str(r.get("ts")))
    except ValueError:
        return None
    return t.astimezone(NY).date() if t.tzinfo is not None else None


def session_facts(rows: Iterable[Any], day: dt.date) -> SessionFacts:
    armed_row = ended = no_session = half = False
    gw: bool | None = False
    seen_gw = False
    names: set[str] = set()
    dropped: set[str] = set()
    for r in rows:
        if not isinstance(r, Mapping) or _row_day(r) != day:
            continue
        ev = r.get("event")
        if ev == "armed":
            armed_row = True
            half = half or r.get("half_day") is True
            v = r.get("armed")
            if not isinstance(v, bool):
                gw = None
            elif gw is not None:
                gw = gw or v
            seen_gw = True
            names |= {str(n) for n in r.get("names") or [] if isinstance(n, str)}
        elif ev == "session_end":
            ended = True
        elif ev == "no_session":
            no_session = True
        elif ev == "names" and isinstance(r.get("dropped"), Mapping):
            dropped |= {str(k) for k, v in r["dropped"].items() if v == BARS_QUALITY}
        elif ev == "premarket" and isinstance(r.get(BARS_QUALITY), Mapping):
            dropped |= {str(k) for k in r[BARS_QUALITY]}
    gw = gw if seen_gw else None
    return SessionFacts(armed_row, ended, no_session, half, gw, tuple(sorted(names)), frozenset(dropped))


# ---------------------------------------------------------------- the verdict
@dataclass
class SessionResult:
    day: dt.date
    verdict: str  # pass | fail | insufficient | closed (the closing report of a superseded experiment)
    insufficient: str | None = None
    paper_entries: int = 0
    matched: int = 0
    explained: int = 0
    unexplained: int = 0
    quantdesk_only: int = 0
    explained_by: dict[str, int] = field(default_factory=dict)
    whole_day_codes: list[str] = field(default_factory=list)  # a code on every paper-desk entry, none matched
    paper_rows: list[dict[str, Any]] = field(default_factory=list)  # drift's input: key, decision
    live_rows: list[dict[str, Any]] = field(default_factory=list)


def key_explanation(
    sigs: Sequence[Mapping[str, Any]], changes: Mapping[str, str], *, stale_refusals: bool = False
) -> list[str] | None:
    """The stricter rule for several signals at one key: explained only when every one of them is, with all their
    codes; one unexplained signal (or none at all) leaves the key unexplained."""
    if not sigs:
        return None
    codes: set[str] = set()
    for one in sigs:
        c = explanation(one, changes, stale_refusals=stale_refusals)
        if c is None:
            return None
        codes |= set(c)
    return sorted(codes)


def score_session(
    day: dt.date,
    lab: Sequence[Any] | None,
    clone: Sequence[Any] | None,
    journal: Sequence[Any],
    execution: Sequence[Any],
    changes: Mapping[str, str],
) -> SessionResult:
    """One full session's verdict under QD-EXP-0003; the staged calendar says `day` is a full session. `lab` is None
    when the owner recorded that the paper desk's file does not exist; `clone` is None when the clone wrote no
    decision file; `execution` is execution's arm and disarm records (type, issued_at, expires_at, ts). `changes` are
    the decision changes that may explain a difference: empty when the owner struck the record's departure."""
    f = session_facts(journal, day)
    try:
        if lab is None:
            raise Insufficient("lab_missing")
        if f.no_session or f.half_day:
            raise Insufficient("calendar_disagrees")  # the clone's journal against the staged exchange calendar
        if not f.armed_row:
            raise Insufficient("clone_not_armed")
        if not f.ended:
            raise Insufficient("clone_not_ended")
        if execution_armed(execution, day):
            raise Insufficient("armed")
        entries = lab_entries(lab)
        if clone is None and f.names:
            raise Insufficient("clone_decisions_missing")
        keys = clone_keys(clone or [])
        if disarmed_breach(f, keys):
            raise Insufficient("armed_unknown" if f.gateway_armed is None else "armed_disagrees")
    except Insufficient as e:
        return SessionResult(day, "insufficient", e.code)
    r = SessionResult(day, "pass", paper_entries=len(entries))
    by: Counter[str] = Counter()
    per_entry: list[set[str]] = []
    iso = day.isoformat()
    wb = {k for k, seen in keys.items() if any(is_quantdesk_entry(x) for x in seen)}
    for k in sorted(wb):
        r.live_rows.append({"day": iso, "key": "|".join(k), "decision": "enter"})
    for k in sorted(entries):
        r.paper_rows.append({"day": iso, "key": "|".join(k), "decision": "enter"})
        if k in wb:
            r.matched += 1
            continue
        sigs = [x.sig for x in keys.get(k, [])]
        codes = key_explanation(sigs, changes)
        if codes is None and not sigs and k[0] in f.dropped_bars_quality and BARS_QUALITY in changes:
            codes = [BARS_QUALITY]
        if codes is None:
            r.unexplained += 1
        else:
            r.explained += 1
            by.update(codes)
            per_entry.append(set(codes))
        if sigs or codes:
            row: dict[str, Any] = {
                "day": iso,
                "key": "|".join(k),
                "decision": _code(sigs[0].get("reason") or "refused") if sigs else "dropped",
            }
            if codes:
                row["execution_code"] = codes[0]
            r.live_rows.append(row)
    r.quantdesk_only = len(wb - entries)
    r.explained_by = dict(sorted(by.items()))
    if entries and r.explained == len(entries):
        r.whole_day_codes = sorted(set.intersection(*per_entry))
    r.verdict = "fail" if r.unexplained else "pass"
    return r


@dataclass(frozen=True)
class Streak:
    sessions: int
    matched: int
    failed_sessions: int
    full_sessions: int
    state: str  # running | passed | failed | closed


def streak(days: Sequence[dt.date], results: Mapping[dt.date, tuple[str, int]], fig: Figures) -> Streak:
    """The streak and the experiment's state after the last of `days` (the full sessions from the first, in order,
    all before any `superseded_from`); `results` maps a scored session to (verdict, matched entries). A `fail` or an
    `insufficient` session sets the streak back to zero. The experiment passes at the first session where the
    streak holds the record's two figures, and fails at its failed-session figure or its full-session figure without
    a pass, whichever comes first; once it has passed or failed its state stays."""
    sessions = matched = failed = 0
    state = "running"
    for n, d in enumerate(days, start=1):
        verdict, m = results.get(d, ("insufficient", 0))
        if verdict == "pass":
            sessions += 1
            matched += m
        else:
            sessions = matched = 0
            failed += verdict == "fail"
        if state != "running":
            continue
        if sessions >= fig.consecutive_sessions and matched >= fig.min_matched_entries:
            state = "passed"
        elif failed >= fig.fail_after_failed_sessions or n >= fig.fail_after_full_sessions:
            state = "failed"
    return Streak(sessions, matched, failed, len(days), state)
