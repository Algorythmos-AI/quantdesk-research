"""QD-EXP-0005's `first_session`: the first session scored by the rules of the automatic nights. Every session before it
is QD-EXP-0004's, scored exactly as before those rules were written, byte for byte, accepted or not.

Every staged row here is made up for the test (placeholders on 23 December 2026): no recorded session is read.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

import pytest

from quantdesk_research.rehearsal import armed_job
from tests import test_armed_job as T
from tests.test_rehearsal import lab_entry, line

R = Path(T.__file__).resolve().parents[1]
CLEAN = T.EVIDENCE_CLEAN
DAY = T.D.isoformat()


def accept_0005(root: Path, first: str = '"2026-12-28"', status: str = "ACCEPTED", **fields: str) -> Path:
    """The tests' copy of the registry with QD-EXP-0005 as the owner would write it on accepting: his values (the
    tests' own) and `first` as its first session (the YAML text). `fields` replaces any other line. The real record is
    never edited here, and QD-DEC-0007 is accepted only where a test says so (`accept_0007`)."""
    p = root / "registry" / "records" / "experiments" / "QD-EXP-0005.md"
    text = p.read_text()
    values = {
        "status": status,
        "first_session": first,
        "paper_figures_sha256": f"'{T.SHA}'",
        "r1_protect_ceiling_s": "30",
        "accepted_at": '"2026-12-20T12:00:00-05:00"',  # before any session scored in these tests
        **fields,
    }
    for key, value in values.items():
        text, n = re.subn(rf"(?m)^{key}: .*$", f"{key}: {value}", text, count=1)
        assert n == 1, key
    p.write_text(text)
    return root


def dated(root: Path, day: str | None = f'"{DAY}"', **fields: str) -> Path:
    """The tests' copy of the registry with QD-EXP-0005 ACCEPTED and `day` its first session (the YAML text). None: that
    record PROPOSED, from 28 December on."""
    return root if day is None else accept_0005(root, day, **fields)


def accept_0007(root: Path, accepted_at: str = '"2026-12-20T12:00:00-05:00"') -> Path:
    """QD-DEC-0007 as the owner would accept it, before any session scored in these tests unless a test says else."""
    p = root / "registry" / "records" / "decisions" / "QD-DEC-0007.md"
    text, n = re.subn(r"(?m)^status: \w+$", "status: ACCEPTED", p.read_text(), count=1)
    assert n == 1
    text, n = re.subn(r"(?m)^accepted_at: .*$", f"accepted_at: {accepted_at}", text, count=1)
    assert n == 1
    p.write_text(text)
    return root


OWNER_ARM: dict[str, Any] = {
    "action": "arm",
    "ts": "2026-12-23T14:00:00.734512Z",
    "actor_kind": "owner",
    "reason": None,
    "issued_at": "2026-12-23T14:00:00Z",
    "env": "paper",
}
GRANT = {**OWNER_ARM, "action": "standing_grant", "ts": "2026-12-21T22:15:03.120000Z", "issued_at": None, "seq": 41}
AUTO_ARM = {**OWNER_ARM, "actor_kind": "auto", "grant_seq": 41, "seq": 57}
WITHDRAWN = {"action": "auto_withdrawn", "ts": "2026-12-23T14:11:00.210000Z", "actor_kind": "auto", "arm_seq": 57}
DISARM = {"action": "disarm", "ts": "2026-12-23T20:00:00.500000Z", "actor_kind": "owner", "reason": "OWNER"}
KILL = {"action": "kill", "ts": "2026-12-23T20:10:00.500000Z", "actor_kind": "owner", "reason": None}
LATCH = {"type": "disarm", "ts": "2026-12-23T20:00:00Z", "reason_code": "LATCH"}


def refusal(code: str, ts: str) -> list[Any]:
    row = T.ev("rejected", 40, None, ts, reason_code=code, reason_codes=[code])
    return [*T.protected_day(), {**row, "intent_id": "qd-options_clone-20261223-1111111111111111"}]


def pages(*codes: str, ts: str = "2026-12-23T20:00:01Z") -> dict[str, Any]:
    rows = [{"code": c, "channel": "telegram", "accepted": True, "ts": ts, "date": ts[:10]} for c in codes]
    return {**CLEAN, "deliveries": {"serve": rows, "job": None}}


def eod(**over: Any) -> dict[str, Any]:
    return {**CLEAN, "eod": {**CLEAN["eod"], **over}}


BAR2 = "11:10"


def quote(reason: str, **fields: Any) -> dict[str, Any]:
    """A second key the paper desk entered and the clone refused at the chain for its contract's quote, as staged."""
    miss = {"reason": reason, **fields}
    sig = {"setup": "s1", "side": "call", "gates": {}, "failed": ["contract"], "why": {}, "reason": reason}
    return {"refused": {**sig, "contract_miss": miss}}


LOSS: dict[str, Any] = {"control": [T.ARM, LATCH], "orders": refusal("LATCH_DAY", "2026-12-23T19:59:00Z")}
NIGHTS: dict[str, dict[str, Any]] = {
    "armed by hand": {},
    "not armed": {"control": [], "audit": [], "orders": []},
    "the audit rows not staged": {"audit": None},
    "the owner's loss limit": {**LOSS, "evidence": pages("DISARMED_LATCH")},
    "the loss limit and a new standing latch": {**LOSS, "evidence": pages("DISARMED_LATCH", "LATCH_EXIT_NOT_FLAT")},
    "a standing latch paged, no disarm": {"evidence": pages("LATCH_ENGINE_SILENT")},
    "a held position paged with no stop": {"evidence": pages("NO_STOP_ORDER_UNKNOWN_T1")},
    "held past the close": {"evidence": pages("LATCH_HELD_PAST_CLOSE", ts="2026-12-23T21:00:05Z")},
    "an end of day not flat": {"evidence": eod(code="EOD_NOT_FLAT")},
    "an end of day that could not be read": {"evidence": eod(code="EOD_POSITIONS_UNREADABLE")},
    "refused after the owner's disarm": {
        "audit": [OWNER_ARM, DISARM],
        "orders": refusal("NOT_ARMED", "2026-12-23T20:30:00Z"),
    },
    "refused after the owner's disarm and a kill": {
        "audit": [OWNER_ARM, DISARM, KILL],
        "orders": refusal("NOT_ARMED", "2026-12-23T20:30:00Z"),
    },
    "a row by hand with no action": {"audit": [OWNER_ARM, {**DISARM, "action": None}]},
    "armed by the system under the grant": {
        "audit": [GRANT, AUTO_ARM],
        "evidence": {**CLEAN, "auto_first_night": {"state": "passed", "ts": "2026-12-22T21:45:02+00:00"}},
    },
    "armed by the system, no first-night mark": {"audit": [GRANT, AUTO_ARM]},
    "armed by the system with no grant": {"audit": [AUTO_ARM]},
    "armed by the system and taken back": {"audit": [GRANT, AUTO_ARM, WITHDRAWN]},
    "armed by the system, never journaled": {"audit": [GRANT, AUTO_ARM], "control": [], "orders": []},
    "a stale quote, refused as stale": quote("stale-quote", codes=["QUOTE_STALE"], age_s=45.0),
    "a stale quote, refused as not usable": quote("quote-not-usable", codes=["QUOTE_STALE"], age_s=45.0),
    "a stale quote at the last look, refused as not usable": quote(
        "quote-not-usable", codes=["QUOTE_STALE"], age_s=5.3, halted=False
    ),
    "a stale and locked quote": quote("quote-not-usable", codes=["QUOTE_STALE", "QUOTE_LOCKED"], age_s=45.0),
    "a quote refused with no code": quote("quote-not-usable"),
}
# The first 32 digits of the sha256 of the result file each night had before the rules of the automatic nights existed (commit df59030): written
# by that commit's own code from these same rows, never by the code under test.
BEFORE: dict[str, str] = {
    "armed by hand": "b5682ac20dd7b84e6698dae418ac8c76",
    "not armed": "a29e1a6f7d0e814963c033aec4fe9f36",
    "the audit rows not staged": "f55e5e8d615f771a026a74d36b6a3b20",
    "the owner's loss limit": "77b71e1b34de7403cc97f42aa3f03f63",
    "the loss limit and a new standing latch": "77b71e1b34de7403cc97f42aa3f03f63",
    "a standing latch paged, no disarm": "b5682ac20dd7b84e6698dae418ac8c76",
    "a held position paged with no stop": "b5682ac20dd7b84e6698dae418ac8c76",
    "held past the close": "b5682ac20dd7b84e6698dae418ac8c76",
    "an end of day not flat": "b5682ac20dd7b84e6698dae418ac8c76",
    "an end of day that could not be read": "b5682ac20dd7b84e6698dae418ac8c76",
    "refused after the owner's disarm": "71f7cd8281594438922fa43eace5f177",
    "refused after the owner's disarm and a kill": "7b3e1b7d02b889acd450d09803aa24a7",
    "a row by hand with no action": "b5682ac20dd7b84e6698dae418ac8c76",
    "armed by the system under the grant": "d550b2a119ffa3cc06b3e042ce10eb59",
    "armed by the system, no first-night mark": "d550b2a119ffa3cc06b3e042ce10eb59",
    "armed by the system with no grant": "d550b2a119ffa3cc06b3e042ce10eb59",
    "armed by the system and taken back": "d550b2a119ffa3cc06b3e042ce10eb59",
    "armed by the system, never journaled": "eb3c08eb4017bd0877f09d7e1b23db5a",
    # these five by the code of `integration` at d4b54a5, which gives every digest above too: df59030 already read a stale
    # `quote-not-usable` more mildly
    "a stale quote, refused as stale": "d61de1625e3845bb40c6070f14d98c93",
    "a stale quote, refused as not usable": "7ed5dfd0350c1bafca2232b70e5dd5f4",
    "a stale quote at the last look, refused as not usable": "7ed5dfd0350c1bafca2232b70e5dd5f4",
    "a stale and locked quote": "7ed5dfd0350c1bafca2232b70e5dd5f4",
    "a quote refused with no code": "7ed5dfd0350c1bafca2232b70e5dd5f4",
}


def digest(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()[:32]


def as_0004(b: bytes) -> bytes:
    """A result of QD-EXP-0005 with what every one of them says beside its judgement taken back: the record's own id,
    what it lists as not judged, when both records were accepted and which values were used. Each must be exactly what
    these nights give. Whatever else differs stays."""
    doc = json.loads(b)
    assert (doc["experiment"], doc.pop("not_judged")) == ("QD-EXP-0005", ["held_exit_time"])
    assert doc.pop("accepted_at") == {"QD-EXP-0005": "2026-12-20T12:00:00-05:00", "QD-DEC-0007": None}
    assert doc.pop("owner_values") == {
        "from": "QD-EXP-0005",
        "paper_figures_sha256": T.SHA,
        "r1_protect_ceiling_s": 30,
        "stop_fill_decides_exit": False,
        "stale_refusal_is_quote_age": False,
    }
    return (json.dumps({**doc, "experiment": "QD-EXP-0004"}, sort_keys=True, indent=1) + "\n").encode()


def written(tmp: Path, mp: pytest.MonkeyPatch, name: str, day: str | None) -> bytes:
    mp.setattr(armed_job, "EVIDENCE_BUILDS", frozenset({T.D48}))
    mp.setattr(armed_job, "LATCH_BUILDS", frozenset({T.D48}))
    night = {"orders": T.protected_day(), "evidence": CLEAN, **NIGHTS[name]}
    sig = night.pop("refused", None)
    base = T.stage(tmp / "in", **night)
    if sig is not None:
        more = {"lab.jsonl": lab_entry(BAR2), "clone-decisions.jsonl": line(BAR2, [sig], action="signal-refused")}
        manifest = json.loads((base / "manifest.json").read_text())
        for file, row in more.items():
            with (base / file).open("a") as f:
                f.write(json.dumps(row) + "\n")
            manifest["counts"][file] += 1
        (base / "manifest.json").write_text(json.dumps(manifest) + "\n")
    T.go(tmp, dated(T.registry(tmp, R), day))
    return (tmp / "out" / "armed" / "options_clone" / f"{DAY}.json").read_bytes()


@pytest.mark.parametrize("day", [None, '"2026-12-24"', "2026-12-28"])
@pytest.mark.parametrize("name", NIGHTS)
def test_before_the_date_every_night_is_scored_as_it_was_byte_for_byte(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str, day: str | None
) -> None:
    """Wanted: for every session before the date, the new rules do not exist: an
    automatic arm is no owner's arm, the end-of-day code, the latch pages, the no-stop page and a kill row are read as
    they were."""
    assert digest(written(tmp_path, monkeypatch, name, day)) == BEFORE[name]


# What each night reads from the date on. A night whose bytes change is one of these rules' own, named beside it.
AFTER: dict[str, tuple[str, str | None]] = {
    "the loss limit and a new standing latch": ("fail", "fault"),
    "a standing latch paged, no disarm": ("fail", "standing_latch"),
    "a held position paged with no stop": ("fail", None),
    "held past the close": ("fail", "standing_latch"),
    "an end of day not flat": ("fail", None),
    "an end of day that could not be read": ("insufficient", None),
    "refused after the owner's disarm and a kill": ("pass", None),
    "a row by hand with no action": ("insufficient", None),
    "armed by the system under the grant": ("pass", None),
    "armed by the system, no first-night mark": ("insufficient", None),
    "armed by the system and taken back": ("fail", "arm_withdrawn"),
    "armed by the system, never journaled": ("fail", "arm_not_taken"),
}


@pytest.mark.parametrize("day", [f'"{DAY}"', DAY, '"2026-12-22"'])
@pytest.mark.parametrize("name", NIGHTS)
def test_from_the_date_on_only_the_named_nights_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str, day: str
) -> None:
    """Wanted: the session of the date itself is the first one scored by the new rules; a night they do not name
    keeps every byte but the record's id and its list of what is not judged."""
    got = written(tmp_path, monkeypatch, name, day)
    if name in AFTER:
        doc = json.loads(got)
        assert (doc["verdict"], doc.get("disarm")) == AFTER[name]
    elif name != "armed by the system with no grant":  # still a fail; it is told as the arm it is, see below
        assert digest(as_0004(got)) == BEFORE[name]
    else:
        assert (json.loads(got)["verdict"], json.loads(got)["disarm"]) == ("fail", "arm_not_from_owner")


@pytest.mark.parametrize(
    "day", ["null", '"soon"', "12", "true", '""', '"2026-12-23T00:00:00"', "2026-12-23 09:00:00", "[]"]
)
def test_a_date_that_cannot_be_read_refuses_before_any_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, day: str
) -> None:
    """Wanted: which rules count is never guessed: the command refuses (exit 2) and writes nothing."""
    T.stage(tmp_path / "in", orders=T.protected_day(), evidence=CLEAN)
    assert T.go(tmp_path, dated(T.registry(tmp_path, R), day)) == 2
    assert not (tmp_path / "out" / "armed" / "options_clone" / f"{DAY}.json").exists()
