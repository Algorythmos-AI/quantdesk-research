"""Record types of the QD- registry. Issues carry a code and an id, never record text."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class RecordKind(StrEnum):
    DECISION = "DEC"
    EXPERIMENT = "EXP"
    HYPOTHESIS = "HYP"

    @property
    def folder(self) -> str:
        return {"DEC": "decisions", "EXP": "experiments", "HYP": "hypotheses"}[self.value]


class Status(StrEnum):
    PROPOSED = "PROPOSED"
    ACCEPTED = "ACCEPTED"
    CLOSED = "CLOSED"


ID_RE = re.compile(r"^QD-(DEC|EXP|HYP)-(\d{4})$")
CODE_RE = re.compile(r"^[a-z][a-z0-9_]{1,40}$")


@dataclass(frozen=True)
class Issue:
    """A validation finding. `code` is from ISSUE_CODES; `record` is an id or a file name; no record text."""

    code: str
    record: str
    detail: str = ""

    def __str__(self) -> str:
        return f"{self.code} {self.record}" + (f" ({self.detail})" if self.detail else "")


ISSUE_CODES = (
    "bad-id",
    "id-file-mismatch",
    "duplicate-id",
    "gap-in-sequence",
    "bad-status",
    "missing-field",
    "front-matter-error",
    "bad-date",
    "experiment-without-decision",
    "unknown-decision",
    "unknown-hypothesis",
    "forbidden-phrase",
    "bad-execution-difference",
    "unexpected-file",
    "patterns-unreadable",
)


@dataclass
class Record:
    id: str
    kind: RecordKind
    number: int
    title: str
    status: str
    date: str
    path: str
    body: str
    meta: dict[str, Any] = field(default_factory=dict)
