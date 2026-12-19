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

NY = ZoneInfo("America/New_York")
ENGINE = "options_clone"
EXPERIMENT = "QD-EXP-0003"
FIRST_SESSION = dt.date(2026, 12, 21)
CONSECUTIVE_SESSIONS = 5  # the owner's figure (QD-EXP-0003 front matter)
MIN_COMPARED_ENTRIES = 5  # the owner's figure (QD-EXP-0003 front matter)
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
}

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
    """Execution was armed at some moment: the `armed` row says so, or the clone entered."""
    return facts.gateway_armed or any(x.action == "entered" for xs in keys.values() for x in xs)


def _gate_value(s: Mapping[str, Any], name: str) -> Any:
    g = s.get("gates")
    one = g.get(name) if isinstance(g, Mapping) else None
    return one.get("value") if isinstance(one, Mapping) else None


def _gate_code(s: Mapping[str, Any], gate: str) -> str | None:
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
        stale = value.get("stale-quote") if isinstance(value, Mapping) else None
        return "quote_max_age" if isinstance(stale, int | float) and stale > 0 else None
    return None


def explanation(s: Mapping[str, Any], changes: Mapping[str, str]) -> list[str] | None:
    """The QD-DEC-0001 codes that explain why this signal is not a would-be entry, sorted; None when any failed gate
    has no code in the record's table, or a code is not registered in the decision record."""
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
        code = _gate_code(s, str(gate))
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
    gateway_armed: bool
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
    armed_row = ended = no_session = half = gw = False
    names: set[str] = set()
    dropped: set[str] = set()
    for r in rows:
        if not isinstance(r, Mapping) or _row_day(r) != day:
            continue
        ev = r.get("event")
        if ev == "armed":
            armed_row = True
            half = half or r.get("half_day") is True
            gw = gw or r.get("armed") is True
            names |= {str(n) for n in r.get("names") or [] if isinstance(n, str)}
        elif ev == "session_end":
            ended = True
        elif ev == "no_session":
            no_session = True
        elif ev == "names" and isinstance(r.get("dropped"), Mapping):
            dropped |= {str(k) for k, v in r["dropped"].items() if v == BARS_QUALITY}
        elif ev == "premarket" and isinstance(r.get(BARS_QUALITY), Mapping):
            dropped |= {str(k) for k in r[BARS_QUALITY]}
    return SessionFacts(armed_row, ended, no_session, half, gw, tuple(sorted(names)), frozenset(dropped))


def full_sessions(rows: Sequence[Any], start: dt.date, end: dt.date) -> list[dt.date]:
    """The weekdays from `start` to `end` that the clone's journal does not mark closed (`no_session`) or a half day.
    A weekday the journal says nothing about is a full session: a day the clone did not run breaks the streak."""
    out: list[dt.date] = []
    d = start
    while d <= end:
        if d.weekday() < 5:
            f = session_facts(rows, d)
            if not (f.no_session or f.half_day):
                out.append(d)
        d += dt.timedelta(days=1)
    return out


# ---------------------------------------------------------------- the verdict
@dataclass
class SessionResult:
    day: dt.date
    verdict: str  # pass | fail | insufficient
    insufficient: str | None = None
    paper_entries: int = 0
    matched: int = 0
    explained: int = 0
    unexplained: int = 0
    quantdesk_only: int = 0
    explained_by: dict[str, int] = field(default_factory=dict)
    paper_rows: list[dict[str, Any]] = field(default_factory=list)  # drift's input: key, decision
    live_rows: list[dict[str, Any]] = field(default_factory=list)

    @property
    def compared(self) -> int:
        return self.matched + self.explained


def score_session(
    day: dt.date,
    lab: Sequence[Any],
    clone: Sequence[Any] | None,
    journal: Sequence[Any],
    changes: Mapping[str, str],
) -> SessionResult:
    """One full session's verdict under QD-EXP-0003. `clone` is None when the clone wrote no decision file."""
    f = session_facts(journal, day)
    try:
        if not f.armed_row:
            raise Insufficient("clone_not_armed")
        if not f.ended:
            raise Insufficient("clone_not_ended")
        entries = lab_entries(lab)
        if clone is None and f.names:
            raise Insufficient("clone_decisions_missing")
        keys = clone_keys(clone or [])
        if disarmed_breach(f, keys):
            raise Insufficient("armed")
    except Insufficient as e:
        return SessionResult(day, "insufficient", e.code)
    r = SessionResult(day, "pass", paper_entries=len(entries))
    by: Counter[str] = Counter()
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
        codes = next((c for c in (explanation(s, changes) for s in sigs) if c), None)
        if codes is None and not sigs and k[0] in f.dropped_bars_quality and BARS_QUALITY in changes:
            codes = [BARS_QUALITY]
        if codes is None:
            r.unexplained += 1
        else:
            r.explained += 1
            by.update(codes)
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
    r.verdict = "fail" if r.unexplained else "pass"
    return r


def streak(days: Sequence[dt.date], results: Mapping[dt.date, tuple[str, int]]) -> tuple[int, int, bool]:
    """(sessions, compared entries, passed) of the run of `pass` sessions ending at the last of `days`, the full
    sessions in order. A `fail`, an `insufficient` session or a session with no result sets it back to zero. `passed`
    is true once, at any session so far, the run held both owner figures."""
    sessions = compared = 0
    passed = False
    for d in days:
        got = results.get(d)
        if got is None or got[0] != "pass":
            sessions = compared = 0
            continue
        sessions += 1
        compared += got[1]
        passed = passed or (sessions >= CONSECUTIVE_SESSIONS and compared >= MIN_COMPARED_ENTRIES)
    return sessions, compared, passed
