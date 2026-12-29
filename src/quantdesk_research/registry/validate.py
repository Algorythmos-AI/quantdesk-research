"""Validate the QD- registry: ids unique and sequential, statuses closed, experiments name a decision,
execution differences listed under their headings, and no forbidden phrase in any record."""

from __future__ import annotations

import datetime as dt
import math
import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import yaml

from quantdesk_research.registry.forbidden import PatternsError, load_patterns, scan
from quantdesk_research.registry.model import (
    CODE_RE,
    ID_RE,
    Issue,
    Record,
    RecordKind,
    Status,
)

RECORDS = Path("registry/records")
PATTERNS = Path("registry/forbidden_patterns.txt")
STATUSES = tuple(s.value for s in Status)
REQUIRED = ("id", "title", "status", "date")


def _split(text: str) -> tuple[dict[str, Any], str]:
    if not text.startswith("---\n"):
        raise ValueError("no front matter")
    end = text.find("\n---\n", 4)
    if end < 0:
        raise ValueError("front matter not closed")
    meta = yaml.safe_load(text[4:end])
    if not isinstance(meta, dict):
        raise ValueError("front matter is not a mapping")
    return meta, text[end + 5 :]


def _iso(v: Any) -> str | None:
    if isinstance(v, dt.date):
        return v.isoformat()
    if isinstance(v, str):
        try:
            return dt.date.fromisoformat(v).isoformat()
        except ValueError:
            return None
    return None


def load_records(root: Path) -> tuple[list[Record], list[Issue]]:
    """Read every record under `root/registry/records`. Unreadable files become issues, not exceptions."""
    records: list[Record] = []
    issues: list[Issue] = []
    base = root / RECORDS
    for kind in RecordKind:
        folder = base / kind.folder
        if not folder.is_dir():
            issues.append(Issue("unexpected-file", kind.folder, "folder missing"))
            continue
        for p in sorted(folder.iterdir()):
            if p.name == ".gitkeep":
                continue
            if p.suffix != ".md" or not p.is_file():
                issues.append(Issue("unexpected-file", p.name))
                continue
            m = ID_RE.match(p.stem)
            if not m or m.group(1) != kind.value:
                issues.append(Issue("bad-id", p.name, "file name"))
                continue
            try:
                meta, body = _split(p.read_text(encoding="utf-8"))
            except (OSError, ValueError, yaml.YAMLError) as e:
                issues.append(Issue("front-matter-error", p.stem, e.__class__.__name__))
                continue
            missing = [k for k in REQUIRED if k not in meta]
            if missing:
                issues.append(Issue("missing-field", p.stem, ",".join(missing)))
                continue
            rid = str(meta["id"])
            if rid != p.stem:
                issues.append(Issue("id-file-mismatch", p.stem))
                continue
            date = _iso(meta["date"])
            if date is None:
                issues.append(Issue("bad-date", rid))
                continue
            records.append(
                Record(
                    rid,
                    kind,
                    int(m.group(2)),
                    str(meta["title"]),
                    str(meta["status"]),
                    date,
                    str(p.relative_to(root)),
                    body,
                    meta,
                )
            )
    return records, issues


def _sequence(records: Iterable[Record]) -> list[Issue]:
    issues: list[Issue] = []
    for kind in RecordKind:
        nums = sorted(r.number for r in records if r.kind is kind)
        seen: set[int] = set()
        for n in nums:
            if n in seen:
                issues.append(Issue("duplicate-id", f"QD-{kind.value}-{n:04d}"))
            seen.add(n)
        expected = 1
        for n in sorted(seen):
            if n != expected:
                issues.append(Issue("gap-in-sequence", f"QD-{kind.value}-{expected:04d}"))
                break
            expected += 1
    return issues


LISTS = ("execution_differences", "decision_changes")


def _differences(rec: Record) -> list[Issue]:
    issues: list[Issue] = []
    codes: set[str] = set()
    for field in LISTS:
        raw = rec.meta.get(field)
        if raw is None:
            continue
        if not isinstance(raw, list):
            issues.append(Issue("bad-execution-difference", rec.id, "not a list"))
            continue
        for item in raw:
            ok = isinstance(item, dict)
            code = item.get("code") if ok else None
            heading = item.get("heading") if ok else None
            if (
                not isinstance(code, str)
                or not CODE_RE.match(code)
                or not isinstance(heading, str)
                or code in codes
                or (field == "decision_changes" and not (item.get("definition") and item.get("reference")))
            ):
                issues.append(Issue("bad-execution-difference", rec.id, "entry"))
                continue
            codes.add(code)
            if f"\n## {heading}\n" not in "\n" + rec.body:
                issues.append(Issue("bad-execution-difference", rec.id, f"no heading for {code}"))
    return issues


REFUSAL_CODE_RE = re.compile(r"^[A-Z][A-Z0-9_]{2,31}$")  # execution's reason codes, exact and upper-case
REFUSALS_RECORD = "QD-DEC-0005"


def _refusals(rec: Record) -> list[Issue]:
    """`explained_refusals`: a list of {code, why}, each code an upper-case execution reason code, once."""
    raw = rec.meta.get("explained_refusals")
    if raw is None:
        return []
    if not isinstance(raw, list) or not raw:
        return [Issue("bad-explained-refusal", rec.id, "not a list")]
    issues: list[Issue] = []
    seen: set[str] = set()
    for item in raw:
        code = item.get("code") if isinstance(item, dict) else None
        why = item.get("why") if isinstance(item, dict) else None
        if (
            not isinstance(code, str)
            or not REFUSAL_CODE_RE.match(code)
            or code in seen
            or not (isinstance(why, str) and why.strip())
        ):
            issues.append(Issue("bad-explained-refusal", rec.id, "entry"))
            continue
        seen.add(code)
        if f"| `{code}` |" not in rec.body:
            issues.append(Issue("bad-explained-refusal", rec.id, f"no table row for {code}"))
    return issues


SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
WINDOW_RECORD = "QD-EXP-0004"  # its first_session opens the paper period (D-032)
SUCCESSOR = "QD-EXP-0005"  # supersedes it from its own first_session on
SCORING = frozenset({WINDOW_RECORD, SUCCESSOR})  # each names the owner's values for its own sessions, and live_from
CUT_OVER = dt.date(2026, 12, 28)  # the one day QD-EXP-0005 may name: which record scores a session never moves
OWNER_ANSWERS = ("stop_fill_decides_exit", "stale_refusal_is_quote_age")  # QD-EXP-0005 rules 14 and 15
# Each counts only for sessions that open after its `accepted_at`.
TIMED = frozenset({SUCCESSOR, "QD-DEC-0007", "QD-DEC-0008", "QD-DEC-0009"})
FIGURES_REQUIRED = SCORING  # records that name the owner's private figures file


def _figures_hash(rec: Record) -> list[Issue]:
    """`paper_figures_sha256` names the owner's private figures file: null until he writes it, 64 lower-case hex
    digits after, and never null on an ACCEPTED record."""
    if "paper_figures_sha256" not in rec.meta:
        if rec.id in FIGURES_REQUIRED:
            return [Issue("bad-paper-figures-sha256", rec.id, "the key is required")]
        return []
    v = rec.meta["paper_figures_sha256"]
    if v is None:
        if rec.status == Status.ACCEPTED.value:
            return [Issue("bad-paper-figures-sha256", rec.id, "accepted with no hash")]
        return []
    if not (isinstance(v, str) and SHA256_RE.match(v)):
        return [Issue("bad-paper-figures-sha256", rec.id, "not 64 lower-case hex digits")]
    return []


def _date_of(v: object) -> dt.date | None:
    if isinstance(v, dt.date):
        return v
    if isinstance(v, str):
        try:
            return dt.date.fromisoformat(v)
        except ValueError:
            return None
    return None


def _live_from(rec: Record) -> list[Issue]:
    """`live_from` is the first live session after the owner's swap: null while the paper period lasts (open-ended),
    then a date after the record's first session. Paper rows can never be read as live evidence inside the window."""
    if rec.id not in SCORING:
        return []
    if "live_from" not in rec.meta:
        return [Issue("bad-live-from", rec.id, "the key is required")]
    v = rec.meta["live_from"]
    if v is None:
        return []
    day, first = _date_of(v), _date_of(rec.meta.get("first_session"))
    if isinstance(v, bool) or day is None or first is None or day <= first:
        return [Issue("bad-live-from", rec.id, "not a date after first_session")]
    return []


def _time(v: object) -> dt.datetime:
    return dt.datetime.fromisoformat(str(v).replace("Z", "+00:00"))


def _aware(v: object) -> bool:
    try:
        return _time(v).tzinfo is not None
    except ValueError:
        return False


def _accepted_at(rec: Record) -> list[Issue]:
    """`accepted_at` is the time the owner accepted a record that counts only for sessions that open after it: null
    until then, a time with its zone after, and never null on an ACCEPTED record."""
    if rec.id not in TIMED:
        return []
    at = rec.meta.get("accepted_at")
    if "accepted_at" not in rec.meta or not (at is None or _aware(at)):
        return [Issue("bad-accepted-at", rec.id, "not null or a time with its zone")]
    if at is None and rec.status == Status.ACCEPTED.value:
        return [Issue("bad-accepted-at", rec.id, "accepted with no time")]
    written = _date_of(rec.meta.get("date"))
    if at is not None and written is not None and _time(at).date() < written:  # both in the zone he wrote the time in
        return [Issue("bad-accepted-at", rec.id, "before the record's own date")]
    return []


def _successor(rec: Record, records: Iterable[Record]) -> list[Issue]:
    """QD-EXP-0005 says itself which record it supersedes and from which session on, since QD-EXP-0004 is not edited:
    the scorer reads the cut-over there and refuses without it. Should QD-EXP-0004 ever name it as its successor, both
    must say the same day. Each of `OWNER_ANSWERS` is the owner's yes or no: null only until the record is ACCEPTED."""
    if rec.id != SUCCESSOR:
        return []
    issues: list[Issue] = []
    old = next((r for r in records if r.id == WINDOW_RECORD), None)
    v = rec.meta.get("first_session")
    first = None if isinstance(v, dt.datetime) else _date_of(v)
    if first != CUT_OVER:
        issues.append(Issue("bad-first-session", rec.id, f"not {CUT_OVER.isoformat()}"))
    if old is None or rec.meta.get("supersedes") != WINDOW_RECORD:
        issues.append(Issue("bad-supersedes", rec.id, f"does not name {WINDOW_RECORD}"))
    elif old.meta.get("superseded_by") == rec.id and _date_of(old.meta.get("superseded_from")) != first:
        issues.append(Issue("bad-supersedes", rec.id, f"{WINDOW_RECORD} names another day"))
    for key in OWNER_ANSWERS:
        answer, code = rec.meta.get(key), "bad-" + key.replace("_", "-")
        if key not in rec.meta or not (answer is None or isinstance(answer, bool)):
            issues.append(Issue(code, rec.id, "not null, true or false"))
        elif answer is None and rec.status == Status.ACCEPTED.value:
            issues.append(Issue(code, rec.id, "accepted with no answer"))
    return issues


def _r1_ceiling(rec: Record) -> list[Issue]:
    """`r1_protect_ceiling_s` is the owner's ceiling on a fill's seconds from its fill to its stop resting at the
    broker (R1): null until he sets it at acceptance, then a positive number, and never null on an ACCEPTED record.
    Research never picks it."""
    if rec.id not in SCORING:
        return []
    if "r1_protect_ceiling_s" not in rec.meta:
        return [Issue("bad-r1-ceiling", rec.id, "the key is required")]
    v = rec.meta["r1_protect_ceiling_s"]
    if v is None:
        if rec.status == Status.ACCEPTED.value:
            return [Issue("bad-r1-ceiling", rec.id, "accepted with no ceiling")]
        return []
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v <= 0:
        return [Issue("bad-r1-ceiling", rec.id, "not a positive number of seconds")]
    return []


def explained_refusals(records: Iterable[Record], decision_id: str = REFUSALS_RECORD) -> frozenset[str]:
    """The execution reason codes that make a gateway refusal an explained difference: only from the decision record
    when it is ACCEPTED (none otherwise), matched by exact upper-case name."""
    for r in records:
        if r.id == decision_id:
            if r.status != Status.ACCEPTED.value:
                return frozenset()
            raw = r.meta.get("explained_refusals") or []
            return frozenset(
                str(i["code"])
                for i in raw
                if isinstance(i, dict) and isinstance(i.get("code"), str) and REFUSAL_CODE_RE.match(i["code"])
            )
    return frozenset()


def refusal_explained(codes: Iterable[str], explained: frozenset[str]) -> bool:
    """A refusal is explained only when it carries at least one code and every one is in `explained`, exactly."""
    got = list(codes)
    return bool(got) and all(isinstance(c, str) and c in explained for c in got)


def _listed(records: Iterable[Record], decision_id: str, field: str) -> dict[str, str]:
    for r in records:
        if r.id == decision_id:
            raw = r.meta.get(field) or []
            return {str(i["code"]): str(i["heading"]) for i in raw if isinstance(i, dict)}
    return {}


def execution_differences(records: Iterable[Record], decision_id: str = "QD-DEC-0001") -> dict[str, str]:
    """{code: heading} of the execution differences a decision record registers (QD-DEC-0001 by default)."""
    return _listed(records, decision_id, "execution_differences")


def decision_changes(records: Iterable[Record], decision_id: str = "QD-DEC-0001") -> dict[str, str]:
    """{code: heading} of the pre-registered decision changes: deliberate differences in a decision field."""
    return _listed(records, decision_id, "decision_changes")


def validate_repo(root: Path) -> list[Issue]:
    records, issues = load_records(root)
    issues += _sequence(records)
    decisions = {r.id for r in records if r.kind is RecordKind.DECISION}
    hypotheses = {r.id for r in records if r.kind is RecordKind.HYPOTHESIS}
    try:
        patterns = load_patterns(root / PATTERNS)
    except PatternsError as e:
        issues.append(Issue("patterns-unreadable", str(PATTERNS), str(e)))
        patterns = None
    for r in records:
        if r.status not in STATUSES:
            issues.append(Issue("bad-status", r.id))
        if r.kind is RecordKind.EXPERIMENT:
            dec = r.meta.get("decision")
            if not dec:
                issues.append(Issue("experiment-without-decision", r.id))
            elif str(dec) not in decisions:
                issues.append(Issue("unknown-decision", r.id))
            for h in r.meta.get("hypotheses") or []:
                if str(h) not in hypotheses:
                    issues.append(Issue("unknown-hypothesis", r.id))
        issues += _differences(r)
        issues += _refusals(r)
        issues += _figures_hash(r)
        issues += _live_from(r)
        issues += _r1_ceiling(r)
        issues += _successor(r, records)
        issues += _accepted_at(r)
        if patterns is not None:
            text = yaml.safe_dump(r.meta, allow_unicode=True) + "\n" + r.body
            issues += [Issue("forbidden-phrase", r.id, hit) for hit in scan(text, patterns)]
    return issues


def next_id(root: Path, kind: RecordKind) -> str:
    records, _ = load_records(root)
    n = max((r.number for r in records if r.kind is kind), default=0) + 1
    return f"QD-{kind.value}-{n:04d}"
