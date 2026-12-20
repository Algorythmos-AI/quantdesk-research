"""Repository rules from the brief, held as tests: no attribution, no test doubles in src, no network, no secrets."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from scripts.check_contracts import check

SKIP_DIRS = {
    ".git",
    ".venv",
    ".mypy_cache",
    ".ruff_cache",
    ".pytest_cache",
    ".hypothesis",
    "__pycache__",
    "dist",
    "build",
}

# Written with bracketed letters so this file does not contain the words it forbids.
ATTRIBUTION = re.compile(
    r"(?i)co-?author[e]d-?by|generated [w]ith|\b[c]laude\b|\b[a]nthropic\b|\bcopilot\b|\bchat[g]pt\b"
)
DOUBLES = re.compile(r"(?i)fake|stub|shadow|sim")
FORBIDDEN_SOURCE = re.compile(
    r"(?i)dry[_-]?run|fixture|simulat|paper[_-]?(mode|profile)|load_dotenv|dotenv|os\.environ|getenv|APCA_|/run/secrets"
)
NETWORK = re.compile(
    r"^\s*(import|from)\s+(socket|requests|urllib|http|httpx|aiohttp|websockets?|ssl|ftplib|smtplib)\b", re.M
)


def files(root: Path) -> list[Path]:
    # schemas/core is vendored byte for byte from quantdesk-core and held by contracts.lock.json, so it is not scanned.
    return [
        p
        for p in root.rglob("*")
        if p.is_file() and not (SKIP_DIRS & set(p.relative_to(root).parts)) and "schemas/core" not in p.as_posix()
    ]


def test_d016_no_attribution_or_ai_tool_mention_in_any_file(repo_root: Path) -> None:
    bad = []
    for p in files(repo_root):
        try:
            text = p.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        if ATTRIBUTION.search(text):
            bad.append(str(p.relative_to(repo_root)))
    assert bad == []


def test_d016_no_attribution_in_commit_messages(repo_root: Path) -> None:
    out = subprocess.run(
        ["git", "log", "--format=%B%an <%ae>", "origin/integration..HEAD"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    if out.returncode != 0:
        return  # no remote ref in this checkout
    assert ATTRIBUTION.search(out.stdout) is None


def test_no_module_in_src_is_named_like_a_test_double(repo_root: Path) -> None:
    names = [p.name for p in (repo_root / "src").rglob("*") if p.suffix in ("", ".py") and DOUBLES.search(p.stem)]
    assert names == []


def test_src_has_no_dry_run_flag_fixture_switch_env_loading_or_credential_name(repo_root: Path) -> None:
    bad = []
    for p in (repo_root / "src").rglob("*.py"):
        if FORBIDDEN_SOURCE.search(p.read_text(encoding="utf-8")):
            bad.append(p.name)
    assert bad == []


def test_src_imports_no_network_library(repo_root: Path) -> None:
    bad = [p.name for p in (repo_root / "src").rglob("*.py") if NETWORK.search(p.read_text(encoding="utf-8"))]
    assert bad == []


def test_contracts_match_the_lock(repo_root: Path) -> None:
    assert check(repo_root) == []


def test_every_vendored_core_file_is_held_by_the_root_lock(repo_root: Path) -> None:
    """The root contracts.lock.json is the only lock: a file under schemas/core it does not list (an old copy, a
    second lock) could drift from core_sha unseen."""
    lock = json.loads((repo_root / "contracts.lock.json").read_text(encoding="utf-8"))
    core = repo_root / "src" / "quantdesk_research" / "schemas" / "core"
    on_disk = {p.relative_to(repo_root).as_posix() for p in core.rglob("*") if p.is_file()}
    assert on_disk == set(lock["vendored"])
