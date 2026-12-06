"""Golden replay: drive an engine's decision function over recorded sessions and compare with a reference trace."""

from quantdesk_research.replay.harness import REQUIRED_SESSIONS, EngineError, replay_engine, run_session
from quantdesk_research.replay.loader import ReplayInputError, load_session
from quantdesk_research.replay.parity import ParityReport, SessionParity, TraceError, compare
from quantdesk_research.replay.protocol import DecisionTrace, SessionDecider, SessionInputs, TraceData

__all__ = [
    "REQUIRED_SESSIONS",
    "DecisionTrace",
    "EngineError",
    "ParityReport",
    "ReplayInputError",
    "SessionDecider",
    "SessionInputs",
    "SessionParity",
    "TraceData",
    "TraceError",
    "compare",
    "load_session",
    "replay_engine",
    "run_session",
]
