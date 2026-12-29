"""QD-DEC-0009: an entry of ours that was refused, at a key where the paper desk has none because its own trades, which
we were refused, had stopped it. Such an entry is `unknown`, never explained. Everything here answers one question, yes
or no, and says no to whatever is missing, unreadable or in doubt: then the scorer goes on as it did before the record.

Keys hold a name and stay in this module's memory; what the scorer writes of them is a bar and a chain number.
"""

from __future__ import annotations

import datetime as dt
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from itertools import permutations
from typing import Any

from quantdesk_research.rehearsal.session import LAB_ENTRY_ACTIONS

# The numbers of our own bot stand here and nowhere else: tests/test_our_own_losses.py compares each with its released
# config. The first four are the paper desk's too, by its own block names.
RECORD = "QD-DEC-0009"
Key = tuple[str, str, str, str]  # root, signal bar, setup, side
LOSS_PAUSE, DONE, COOLDOWN, HELD = "loss-pause", "off", "cooldown", "open-position"
BLOCKS = frozenset({LOSS_PAUSE, DONE, COOLDOWN, HELD})
DONE_CODES = ["losses"]  # `off` has other codes, and none of them is a loss of the paper desk's own
PAUSE_AFTER, DONE_AFTER = 2, 3  # losses in a row
NAME_WAIT, PAUSE = dt.timedelta(minutes=20), dt.timedelta(minutes=30)
BAR = dt.timedelta(minutes=2)
PER_NAME, PER_DAY = 2, 5  # filled entries our own bot may have in one name and in one day
CLOCKS = dt.timedelta(seconds=2)  # a sale has the broker's time, an ask the order service's
FILLED, REFUSED = "filled", "refused"
LOST, WON, UNKNOWN = "yes", "no", "unknown"  # what the evening command says of a trade of ours, by the fills alone
FEE, LEAST_GAIN = 0.03, 0.01  # per contract each way; and per share, the least the evening command calls no loss


@dataclass(frozen=True)
class Trade:
    """One filled and closed trade of the paper desk, and what became of ours at its key: FILLED or REFUSED."""

    key: Key
    filled: dt.datetime
    closed: dt.datetime
    ours: str


@dataclass(frozen=True)
class Use:
    """One entry of ours the record speaks of: the paper desk's blocks, the trades of its own they look at, and the
    blocks our own trades can have called for: had those with no word lost."""

    blocks: list[str]
    trades: list[Trade]
    ours_possible: list[str]


@dataclass(frozen=True)
class Own:
    """One filled trade of ours. `closed`: None unless the bot's plan says closed, with a time that can be read.
    `lost` and `sold`: the word and the broker's time of its closing fill, from a row that stood before the ask."""

    key: Key
    filled: dt.datetime | None
    closed: dt.datetime | None
    lost: str = UNKNOWN
    sold: dt.datetime | None = None


def _last(trades: Sequence[Trade], n: int, end: dt.datetime) -> tuple[list[Trade], list[Trade], int]:
    """The last `n` trades closed by `end`: those surely among them, those that closed at one same time and share the
    places left, and how many places those are. Nothing with fewer than `n`: no such row of losses was possible."""
    done = sorted((t for t in trades if t.closed <= end), key=lambda t: t.closed)
    if len(done) < n:
        return [], [], 0
    edge = done[-n].closed
    sure = [t for t in done if t.closed > edge]
    return sure, [t for t in done if t.closed == edge], n - len(sure)


def _held(trades: Sequence[Trade], end: dt.datetime) -> list[Trade]:
    return [t for t in trades if t.filled <= end and t.closed > end + BAR]


def _waits(trades: Sequence[Trade], root: str, end: dt.datetime) -> list[Trade]:
    return [t for t in trades if t.key[0] == root and t.closed <= end and end - t.closed <= NAME_WAIT]


def _refused_among_last(trades: Sequence[Trade], n: int, end: dt.datetime) -> bool:
    """Whether one of the last `n` closed trades is one we were refused, in whatever order equal times are read."""
    sure, tied, places = _last(trades, n, end)
    return any(t.ours == REFUSED for t in sure) or places > sum(t.ours != REFUSED for t in tied)


def caused(failed: Sequence[str], trades: Sequence[Trade], root: str, end: dt.datetime) -> bool:
    """Whether every block of `failed` has a trade we were refused that can have caused it (point 6), and the trades the
    paper desk held fit its list."""
    held = _held(trades, end)
    if bool(held) != (HELD in failed) or any(t.ours != REFUSED for t in held):
        return False
    if HELD in failed and any(t.ours != REFUSED for t in trades if t.filled <= end < t.closed):
        return False  # it held a trade we made too, sold within the next bar
    can = {
        LOSS_PAUSE: _refused_among_last(trades, PAUSE_AFTER, end)
        and any(t.closed <= end and end - t.closed <= PAUSE for t in trades),
        DONE: _refused_among_last(trades, DONE_AFTER, end),
        COOLDOWN: any(t.ours == REFUSED for t in _waits(trades, root, end)),
        HELD: bool(held),
    }
    return bool(failed) and all(can.get(b, False) for b in failed)


def we_should_have_paused(
    failed: Sequence[str], trades: Sequence[Trade], exits: Mapping[Key, dt.datetime], end: dt.datetime
) -> bool:
    """Whether the paper desk's three losses hold two of our own, so that our own pause was due (point 7). `exits`: when
    our trade at a key closed. One that is missing, or an order of equal times nobody can tell, is read against us."""
    if DONE not in failed:
        return False
    sure, tied, places = _last(trades, DONE_AFTER, end)
    ours = [t for t in sure if t.ours == FILLED]
    shared = [t for t in tied if t.ours == FILLED]
    if len(ours) + min(places, len(shared)) < PAUSE_AFTER:
        return False
    closed = [exits.get(t.key) for t in [*ours, *shared]]
    return any(at is None or end - at < PAUSE for at in closed)


def own_blocks(sig: Mapping[str, Any]) -> list[str] | None:
    """The blocks of one signal the paper desk refused, when they are its own trades alone (point 3); else None."""
    failed = sig.get("failed")
    if not isinstance(failed, list) or not failed or not all(isinstance(b, str) and b in BLOCKS for b in failed):
        return None
    if DONE in failed:
        why = sig.get("why")
        if failed[0] != DONE or not isinstance(why, Mapping) or why.get("codes") != DONE_CODES:
            return None
    return list(failed)


def lab_blocks(lab: Sequence[Mapping[str, Any]], k: Key) -> list[list[str]] | None:
    """The paper desk's blocks at `k`, one list per live signal there, when every line it has for that name and bar
    refused this signal for its own trades alone and would have taken it first of all (points 2 to 4); else None."""
    lines = [r for r in lab if (r.get("root"), r.get("bar")) == k[:2]]
    out: list[list[str]] = []
    for r in lines:
        live = [s for s in r.get("signals", []) if not s.get("already")]
        at_key = [s for s in live if (s["setup"], s["side"]) == k[2:]]
        blocks = [own_blocks(s) for s in at_key]
        first = next((s for s in live if own_blocks(s) is not None), None)
        if r.get("action") != "signal-refused" or not blocks or None in blocks or not any(s is first for s in at_key):
            return None
        out += [b for b in blocks if b is not None]
    return out or None


def entry_lines(lab: Sequence[Mapping[str, Any]]) -> Counter[Key]:
    """How many decision lines of the paper desk entered at each key (a line enters its last live signal)."""
    out: Counter[Key] = Counter()
    for r in lab:
        live = [s for s in r.get("signals", []) if not s.get("already")]
        if r.get("action") in LAB_ENTRY_ACTIONS and live:
            out[(str(r["root"]), str(r["bar"]), str(live[-1]["setup"]), str(live[-1]["side"]))] += 1
    return out


def our_blocks_possible(own: Sequence[Own], root: str, end: dt.datetime) -> list[str]:
    """The blocks our own trades can have called for, by their number, their times and their words."""
    done = sorted((t.closed, t.lost != WON, t.key[0]) for t in own if t.closed is not None and t.closed <= end)

    def all_lost(n: int, by: dt.datetime) -> bool:
        """Whether the last `n` closed by then can all have lost, in whatever order equal times are read."""
        so_far = [(at, may) for at, may, _ in done if at <= by]
        if len(so_far) < n:
            return False
        edge = so_far[-n][0]
        after = [may for at, may in so_far if at > edge]
        return all(after) and sum(may for at, may in so_far if at == edge) >= n - len(after)

    # three in a row end the day, whatever came after them
    out = [DONE] if any(all_lost(DONE_AFTER, at) for at, _, _ in done) else []
    if done and all_lost(PAUSE_AFTER, end) and end - done[-1][0] <= PAUSE:
        out.append(LOSS_PAUSE)
    if any(may and name == root and end - at <= NAME_WAIT for at, may, name in done):
        out.append(COOLDOWN)
    return out


def _orders(own: Sequence[Own]) -> list[list[bool]]:
    """Whether each trade surely lost, first sale first, in every order the known sale times allow. `use_of` lets at
    most four trades through, so there are at most 24."""
    out = []
    for one in permutations(own):
        times = [t.sold for t in one if t.sold is not None]
        if times == sorted(times):
            out.append([t.lost == LOST for t in one])
    return out


def our_pause_was_due(own: Sequence[Own], root: str, asked: dt.datetime | None) -> bool:
    """Whether losses of our own surely called for a pause when we asked (point 7), in every reading of what is not
    known. The bot counts a pause from when it noticed the sale, never before the sale itself."""
    if asked is None:
        return False
    known = [t.sold for t in own if t.sold is not None]
    # the last sale of all, in any order, was not before the last one with a known time
    in_time = bool(known) and asked < max(known) + PAUSE - CLOCKS

    def due(lost: list[bool]) -> bool:
        done = any(all(lost[n : n + DONE_AFTER]) for n in range(len(lost) - DONE_AFTER + 1))
        return done or (in_time and len(lost) >= PAUSE_AFTER and all(lost[-PAUSE_AFTER:]))

    wait = NAME_WAIT - CLOCKS
    return all(due(lost) for lost in _orders(own)) or any(
        t.key[0] == root and t.lost == LOST and t.sold is not None and asked < t.sold + wait for t in own
    )


def lab_trades(
    plans: Mapping[Key, Sequence[Mapping[str, Any]]],
    entries: Mapping[Key, int],
    ours_at: Callable[[Key], str | None],
    read: Callable[[Any], dt.datetime | None],
    k: Key,
    end: dt.datetime,
) -> list[Trade] | None:
    """The paper desk's trades that filled by the end of the bar after `k`'s, each traced to one of ours; None when one
    of them, or an entry of its own with no plan, is not (point 5)."""
    if any(n > len(plans.get(e, ())) for e, n in entries.items() if e[1] <= k[1]):
        return None
    out: list[Trade] = []
    for key, at_key in plans.items():
        for p in at_key:
            if p.get("filled") is False:
                continue
            filled, closed, ours = read(p.get("filled_at")), read(p.get("exit_at")), ours_at(key)
            if filled is not None and filled > end + BAR:
                continue
            if filled is None or closed is None or closed < filled or p.get("state") != "closed":
                return None
            if ours is None or len(at_key) != 1:
                return None
            out.append(Trade(key, filled, closed, ours))
    return out


def looked_at(failed: Sequence[str], trades: Sequence[Trade], root: str, end: dt.datetime) -> list[Trade]:
    """The trades of the paper desk the blocks look at, for the person who reads the session."""
    found: list[Trade] = []
    for block, n in ((LOSS_PAUSE, PAUSE_AFTER), (DONE, DONE_AFTER)):
        if block in failed:
            sure, tied, _ = _last(trades, n, end)
            found += [*sure, *tied]
    found += _waits(trades, root, end) if COOLDOWN in failed else []
    found += _held(trades, end) if HELD in failed else []
    return sorted({t.key: t for t in found}.values(), key=lambda t: (t.closed, t.key))


@dataclass(frozen=True)
class Desks:
    """What the scorer has read of the session. `ours_at`: FILLED, REFUSED or None (neither, or not surely one of them)
    for our entry at a key. `read`: a time with its zone, else None. `asked`: when the order service got the ask."""

    lab: Sequence[Mapping[str, Any]]
    lab_plans: Mapping[Key, Sequence[Mapping[str, Any]]]
    ours_at: Callable[[Key], str | None]
    our_trades: Sequence[Own]
    read: Callable[[Any], dt.datetime | None]
    asked: dt.datetime | None = None


def use_of(k: Key, end: dt.datetime, desks: Desks) -> Use | None:
    """The record's answer for our entry at `k`, whose bar ends at `end`: a use of it, or None (still unexplained)."""
    if desks.ours_at(k) != REFUSED:
        return None
    lists = lab_blocks(desks.lab, k)
    trades = lab_trades(desks.lab_plans, entry_lines(desks.lab), desks.ours_at, desks.read, k, end)
    if lists is None or trades is None:
        return None
    own = [t for t in desks.our_trades if t.filled is None or t.filled <= end]
    if any(t.closed is None or t.closed > end for t in own):
        return None  # we asked while we held a trade of our own
    if len(own) >= PER_DAY or sum(t.key[0] == k[0] for t in own) >= PER_NAME:
        return None  # one more entry than our own bot may have
    if our_pause_was_due(own, k[0], desks.asked):
        return None  # our own losses called for a pause, and we asked
    exits = {t.key: t.closed for t in own if t.closed is not None}
    for failed in lists:
        if not caused(failed, trades, k[0], end) or we_should_have_paused(failed, trades, exits, end):
            return None
    blocks = list(dict.fromkeys(b for failed in lists for b in failed))
    return Use(blocks, looked_at(blocks, trades, k[0], end), our_blocks_possible(own, k[0], end))
