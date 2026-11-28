"""Command line of the registry: validate, next, shingles."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from quantdesk_research.registry.forbidden import shingle_hashes
from quantdesk_research.registry.model import RecordKind
from quantdesk_research.registry.validate import next_id, validate_repo


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="registry")
    ap.add_argument("--root", type=Path, default=Path.cwd())
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("validate")
    nx = sub.add_parser("next")
    nx.add_argument("kind", choices=[k.value for k in RecordKind])
    sh = sub.add_parser("shingles")
    sh.add_argument("file", type=Path)
    a = ap.parse_args(argv)
    if a.cmd == "validate":
        issues = validate_repo(a.root)
        for i in issues:
            print(i)
        print(f"registry: {len(issues)} issue(s)")
        return 1 if issues else 0
    if a.cmd == "next":
        print(next_id(a.root, RecordKind(a.kind)))
        return 0
    for h in sorted(set(shingle_hashes(a.file.read_text(encoding="utf-8")))):
        print(f"sha256:{h}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
