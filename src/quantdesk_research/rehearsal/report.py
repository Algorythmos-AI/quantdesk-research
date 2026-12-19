"""The session result of QD-EXP-0003: counts and codes only, checked against its own closed schema, written once."""

from __future__ import annotations

import datetime as dt
import json
import os
from importlib import resources
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from quantdesk_research import __version__
from quantdesk_research.rehearsal.session import ENGINE, EXPERIMENT, SessionResult, Streak


class RehearsalError(ValueError):
    """A session result that does not match its schema."""


def _schema() -> dict[str, Any]:
    text = resources.files("quantdesk_research").joinpath("schemas/rehearsal.schema.json").read_text(encoding="utf-8")
    doc = json.loads(text)
    assert isinstance(doc, dict)
    return doc


def rehearsal_doc(r: SessionResult, st: Streak, now: dt.datetime) -> dict[str, Any]:
    doc: dict[str, Any] = {
        "schema": "quantdesk/rehearsal-session",
        "schema_version": 1,
        "experiment": EXPERIMENT,
        "engine": ENGINE,
        "day": r.day.isoformat(),
        "generated_at": now.astimezone(dt.UTC).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "producer": {"name": "quantdesk-research", "version": __version__},
        "verdict": r.verdict,
        "insufficient": r.insufficient,
        "paper_entries": r.paper_entries,
        "matched": r.matched,
        "explained": r.explained,
        "explained_by": dict(r.explained_by),
        "unexplained": r.unexplained,
        "quantdesk_only": r.quantdesk_only,
        "whole_day_codes": list(r.whole_day_codes),
        "streak": {"sessions": st.sessions, "matched_entries": st.matched},
        "failed_sessions": st.failed_sessions,
        "full_sessions": st.full_sessions,
        "experiment_state": st.state,
    }
    errors = list(Draft202012Validator(_schema()).iter_errors(doc))
    if errors:
        raise RehearsalError(f"{errors[0].validator} at {'/'.join(str(p) for p in errors[0].absolute_path)}")
    return doc


def write_rehearsal(path: Path, doc: dict[str, Any]) -> None:
    """Written once (AGENTS.md rule 10), whole: to a temporary file, fsynced, then linked into place, which fails if a
    result is already there (FileExistsError), so an existing result is never replaced and a crash leaves none half
    written. The folder is fsynced after."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with tmp.open("x", encoding="utf-8") as fh:
            fh.write(json.dumps(doc, indent=2, sort_keys=True, allow_nan=False) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.link(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
