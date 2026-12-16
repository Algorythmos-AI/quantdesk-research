"""Drive an engine's decision function over recorded sessions and compare it with the reference traces."""

from __future__ import annotations

import datetime as dt
from collections.abc import Mapping
from pathlib import Path

from quantdesk_research.replay.loader import (
    ReplayInputError,
    list_sessions,
    load_reference,
    load_session,
    read_manifest,
)
from quantdesk_research.replay.parity import MIN_SESSIONS, ParityReport, SessionParity, TraceError, compare
from quantdesk_research.replay.protocol import SessionDecider, SessionInputs, freeze

REQUIRED_SESSIONS = MIN_SESSIONS  # one number: the pre-registered floor


class EngineError(Exception):
    """The engine broke the protocol: another engine or session in its trace, or two different traces for one input."""


class RunRefused(Exception):
    """The run does not match its pre-registration (QD-EXP-0002 selection rules); nothing is replayed or written."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def check_run(root: Path, engine: str, cut_date: dt.date, required_sessions: int) -> list[dt.date]:
    """The session dates of a run, read from every manifest before anything is replayed.

    QD-EXP-0002: the cut date is written into the manifests before any replay runs, the sessions are the ones before
    it, and their number is fixed in advance. A manifest whose `cut_date` is not the run's, a session on or after the
    cut, or more sessions than the required 20 refuses the run: a session is never dropped or added to make it fit.
    Fewer sessions are replayed and reported, and the verdict is `insufficient` (QD-EXP-0002 rule 4).
    An unreadable manifest raises the loader's `ReplayInputError`.
    """
    days: list[dt.date] = []
    for day_dir in list_sessions(root, engine):
        m = read_manifest(day_dir)
        if m.get("cut_date") != cut_date.isoformat():
            raise RunRefused("manifest_cut_date_differs")
        try:
            day = dt.date.fromisoformat(day_dir.name)
        except ValueError as e:
            raise ReplayInputError("session_mismatch") from e
        if day >= cut_date:
            raise RunRefused("session_not_before_cut_date")
        days.append(day)
    if len(days) > min(required_sessions, REQUIRED_SESSIONS):
        # QD-EXP-0002 fixes 20: a larger sample is not the registered one, whatever the command line asks for. A smaller
        # one is still run and reported: rule 4 says it is reported as insufficient.
        raise RunRefused("sessions_more_than_required")
    return days


def run_session(
    decider: SessionDecider,
    inputs: SessionInputs,
    registered: Mapping[str, str],
    reference_dir: Path,
    decision_changes: Mapping[str, str] | None = None,
) -> SessionParity:
    first = freeze(decider.decide(inputs))
    second = freeze(decider.decide(inputs))
    if first != second:
        raise EngineError("nondeterministic")
    if (first.engine, first.session) != (inputs.engine, inputs.session):
        raise EngineError("wrong_engine_or_session")
    return compare(load_reference(reference_dir), first, registered, decision_changes)


def replay_engine(
    root: Path,
    engine: str,
    decider: SessionDecider,
    registered: Mapping[str, str],
    required_sessions: int = REQUIRED_SESSIONS,
    decision_changes: Mapping[str, str] | None = None,
) -> ParityReport:
    """Replay every session directory under `root/<engine>/` in date order."""
    results: list[SessionParity] = []
    for day_dir in list_sessions(root, engine):
        inputs = load_session(day_dir)
        results.append(run_session(decider, inputs, registered, day_dir, decision_changes))
    return ParityReport(
        engine, tuple(results), required_sessions, tuple(sorted(registered)), tuple(sorted(decision_changes or {}))
    )


__all__ = ["REQUIRED_SESSIONS", "EngineError", "RunRefused", "TraceError", "check_run", "replay_engine", "run_session"]
