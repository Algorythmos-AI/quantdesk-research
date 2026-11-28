"""Fail when a contract file differs from `contracts.lock.json`.

The lock has two groups of files, each with a sha256:
  vendored   files copied from quantdesk-core's `contracts/` at `core_sha` (empty until core's first release is pinned)
  own        contracts this repository publishes for its consumers (quantdesk-api vendors the report schema)

`python scripts/check_contracts.py --update` rewrites the hashes of the files already listed; adding a file to the
lock is a deliberate edit of `contracts.lock.json`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check(root: Path, update: bool = False) -> list[str]:
    lock_path = root / "contracts.lock.json"
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    problems: list[str] = []
    for group in ("vendored", "own"):
        for rel, want in sorted(lock[group].items()):
            p = root / rel
            if not p.is_file():
                problems.append(f"{group}: {rel}: missing")
                continue
            got = digest(p)
            if got != want:
                if update:
                    lock[group][rel] = got
                else:
                    problems.append(f"{group}: {rel}: hash differs from the lock")
    if update and not problems:
        lock_path.write_text(json.dumps(lock, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    ap.add_argument("--update", action="store_true")
    a = ap.parse_args(argv)
    problems = check(a.root, a.update)
    for p in problems:
        print(p)
    print(f"contracts: {len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
