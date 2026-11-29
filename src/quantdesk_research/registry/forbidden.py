"""The forbidden-phrase check: patterns and hashes, never the phrases themselves.

`registry/forbidden_patterns.txt` holds two kinds of line, so the repository never carries restricted text:

  re:<regex>       a regular expression a record must not match;
  sha256:<hex>     the hash of one window of WINDOW normalised words (lowercase alphanumerics) taken from text that
                   must never be copied. A record fails when any window of its own text hashes to a listed value.
                   `scripts/registry.py shingles <file>` prints the lines for a source file the owner holds.

A finding names the pattern's line number, never the text that matched.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

WINDOW = 8
_WORD = re.compile(r"[a-z0-9]+")


class PatternsError(Exception):
    """The patterns file cannot be read or has a line that is neither re: nor sha256:."""


@dataclass(frozen=True)
class Patterns:
    regexes: tuple[tuple[int, re.Pattern[str]], ...]
    hashes: frozenset[str]


def words(text: str) -> list[str]:
    return _WORD.findall(text.lower())


def shingle_hashes(text: str, window: int = WINDOW) -> list[str]:
    toks = words(text)
    return [
        hashlib.sha256(" ".join(toks[i : i + window]).encode()).hexdigest()
        for i in range(max(0, len(toks) - window + 1))
    ]


def load_patterns(path: Path) -> Patterns:
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as e:
        raise PatternsError(e.__class__.__name__) from e
    regexes: list[tuple[int, re.Pattern[str]]] = []
    hashes: set[str] = set()
    for n, line in enumerate(raw.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("re:"):
            try:
                regexes.append((n, re.compile(line[3:])))
            except re.error as e:
                raise PatternsError(f"line {n}: bad regex") from e
        elif line.startswith("sha256:") and re.fullmatch(r"[0-9a-f]{64}", line[7:]):
            hashes.add(line[7:])
        else:
            raise PatternsError(f"line {n}: not re: or sha256:")
    return Patterns(tuple(regexes), frozenset(hashes))


def scan(text: str, patterns: Patterns) -> list[str]:
    """Findings for one text: `regex@<line>` or `window@<word offset>`; never the matched text."""
    found = [f"regex@{n}" for n, rx in patterns.regexes if rx.search(text)]
    if patterns.hashes:
        for i, h in enumerate(shingle_hashes(text)):
            if h in patterns.hashes:
                found.append(f"window@{i}")
                break
    return found
