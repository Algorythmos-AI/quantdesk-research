"""Drive an engine's decision function over recorded sessions and compare it with the reference traces."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from quantdesk_research.replay.loader import list_sessions, load_reference, load_session
from quantdesk_research.replay.parity import MIN_SESSIONS, ParityReport, SessionParity, TraceError, compare
from quantdesk_research.replay.protocol import SessionDecider, SessionInputs, freeze

REQUIRED_SESSIONS = MIN_SESSIONS  # one number: the pre-registered floor


class EngineError(Exception):
    """The engine broke the protocol: another engine or session in its trace, or two different traces for one input."""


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


__all__ = ["REQUIRED_SESSIONS", "EngineError", "TraceError", "replay_engine", "run_session"]
