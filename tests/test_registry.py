from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from quantdesk_research.registry import (
    RecordKind,
    execution_differences,
    explained_refusals,
    load_records,
    next_id,
    refusal_explained,
    validate_repo,
)
from quantdesk_research.registry.cli import main as registry_main
from quantdesk_research.registry.forbidden import shingle_hashes

DEC = "---\nid: {id}\ntitle: t\nstatus: {status}\ndate: '2026-11-29'\n{extra}---\n\n## Body\n\n{body}\n"
EXP = "---\nid: {id}\ntitle: t\nstatus: PROPOSED\ndate: '2026-11-29'\n{extra}---\n\n## Body\n\nbody\n"


def make_repo(tmp_path: Path, patterns: str = "") -> Path:
    for k in ("decisions", "experiments", "hypotheses"):
        (tmp_path / "registry/records" / k).mkdir(parents=True)
    (tmp_path / "registry/forbidden_patterns.txt").write_text(patterns)
    return tmp_path


def put(root: Path, folder: str, rid: str, text: str) -> None:
    (root / "registry/records" / folder / f"{rid}.md").write_text(text)


def codes(root: Path) -> list[str]:
    return [i.code for i in validate_repo(root)]


def test_the_real_registry_is_valid(repo_root: Path) -> None:
    assert validate_repo(repo_root) == []
    recs, _ = load_records(repo_root)
    assert {r.id for r in recs} == {
        "QD-DEC-0001",
        "QD-DEC-0002",
        "QD-DEC-0003",
        "QD-DEC-0004",
        "QD-DEC-0005",
        "QD-DEC-0006",
        "QD-DEC-0007",
        "QD-DEC-0008",
        "QD-DEC-0009",
        "QD-EXP-0001",
        "QD-EXP-0002",
        "QD-EXP-0003",
        "QD-EXP-0004",
        "QD-EXP-0005",
    }
    # These four wait for the owner's word: PROPOSED until he gives it, ACCEPTED after, nothing else.
    waiting = {"QD-DEC-0007", "QD-DEC-0008", "QD-DEC-0009", "QD-EXP-0005"}
    assert {r.status for r in recs if r.id in waiting} <= {"PROPOSED", "ACCEPTED"}
    # The owner accepted QD-DEC-0001, QD-DEC-0003 and QD-EXP-0002 in writing on 2026-12-17, and QD-DEC-0004 and
    # QD-EXP-0003 on 2026-12-20; any other change of status must change this line too.
    assert {r.id: r.status for r in recs if r.id not in waiting} == {
        "QD-DEC-0001": "ACCEPTED",
        "QD-DEC-0002": "PROPOSED",
        "QD-DEC-0003": "ACCEPTED",
        "QD-DEC-0004": "ACCEPTED",
        "QD-DEC-0005": "ACCEPTED",
        "QD-DEC-0006": "PROPOSED",
        "QD-EXP-0001": "PROPOSED",
        "QD-EXP-0002": "ACCEPTED",
        "QD-EXP-0003": "ACCEPTED",
        "QD-EXP-0004": "ACCEPTED",
    }


def test_real_experiments_name_a_decision(repo_root: Path) -> None:
    recs, _ = load_records(repo_root)
    for r in recs:
        if r.kind is RecordKind.EXPERIMENT:
            assert r.meta["decision"] == "QD-DEC-0001"


def test_an_empty_hypotheses_folder_validates(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    put(root, "decisions", "QD-DEC-0001", DEC.format(id="QD-DEC-0001", status="PROPOSED", extra="", body="x"))
    assert codes(root) == []


def test_gap_and_duplicate_in_the_sequence(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    put(root, "decisions", "QD-DEC-0001", DEC.format(id="QD-DEC-0001", status="PROPOSED", extra="", body="x"))
    put(root, "decisions", "QD-DEC-0003", DEC.format(id="QD-DEC-0003", status="PROPOSED", extra="", body="x"))
    assert codes(root) == ["gap-in-sequence"]


def test_id_must_match_file_name(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    put(root, "decisions", "QD-DEC-0001", DEC.format(id="QD-DEC-0002", status="PROPOSED", extra="", body="x"))
    assert "id-file-mismatch" in codes(root)


def test_a_file_named_with_a_bad_id_or_wrong_folder_is_refused(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    put(root, "decisions", "QD-EXP-0001", EXP.format(id="QD-EXP-0001", extra=""))
    put(root, "experiments", "DEC-0001", EXP.format(id="DEC-0001", extra=""))
    assert codes(root).count("bad-id") == 2


@pytest.mark.parametrize("status", ["DRAFT", "accepted", "SUPERSEDED", ""])
def test_status_is_one_of_three(tmp_path: Path, status: str) -> None:
    root = make_repo(tmp_path)
    put(
        root,
        "decisions",
        "QD-DEC-0001",
        DEC.format(id="QD-DEC-0001", status=f"'{status}'", extra="", body="x"),
    )
    assert "bad-status" in codes(root)


def test_experiment_must_name_an_existing_decision(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    put(root, "decisions", "QD-DEC-0001", DEC.format(id="QD-DEC-0001", status="PROPOSED", extra="", body="x"))
    put(root, "experiments", "QD-EXP-0001", EXP.format(id="QD-EXP-0001", extra=""))
    put(root, "experiments", "QD-EXP-0002", EXP.format(id="QD-EXP-0002", extra="decision: QD-DEC-0009\n"))
    put(
        root,
        "experiments",
        "QD-EXP-0003",
        EXP.format(id="QD-EXP-0003", extra="decision: QD-DEC-0001\nhypotheses: [QD-HYP-0001]\n"),
    )
    assert codes(root) == ["experiment-without-decision", "unknown-decision", "unknown-hypothesis"]


def test_missing_field_and_broken_front_matter(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    put(root, "decisions", "QD-DEC-0001", "---\nid: QD-DEC-0001\n---\nbody\n")
    put(root, "decisions", "QD-DEC-0002", "no front matter\n")
    assert codes(root) == ["missing-field", "front-matter-error"]


def test_forbidden_regex_hits_without_returning_the_text(tmp_path: Path) -> None:
    root = make_repo(tmp_path, "re:(?i)banana split\n")
    put(
        root,
        "decisions",
        "QD-DEC-0001",
        DEC.format(id="QD-DEC-0001", status="PROPOSED", extra="", body="A Banana Split."),
    )
    issues = validate_repo(root)
    assert [i.code for i in issues] == ["forbidden-phrase"]
    assert "anana" not in str(issues[0])


def test_forbidden_hashed_window_catches_verbatim_copy_and_not_a_paraphrase(tmp_path: Path) -> None:
    source = "the quick brown fox jumps over the lazy dog near the old river bank today"
    patterns = "\n".join(f"sha256:{h}" for h in shingle_hashes(source)) + "\n"
    root = make_repo(tmp_path, patterns)
    put(
        root,
        "decisions",
        "QD-DEC-0001",
        DEC.format(
            id="QD-DEC-0001",
            status="PROPOSED",
            extra="",
            body="Intro. The Quick brown FOX jumps over the lazy dog near the old river.",
        ),
    )
    assert codes(root) == ["forbidden-phrase"]
    put(
        root,
        "decisions",
        "QD-DEC-0001",
        DEC.format(
            id="QD-DEC-0001",
            status="PROPOSED",
            extra="",
            body="A fast fox leapt a sleepy hound by the water.",
        ),
    )
    assert codes(root) == []


def test_production_ids_and_credentials_are_forbidden_in_records(repo_root: Path, tmp_path: Path) -> None:
    root = make_repo(tmp_path, (repo_root / "registry/forbidden_patterns.txt").read_text())
    for n, body in enumerate(["see DEC-0054 for why", "uses APCA_API_KEY_ID", "api_key: abc", "research/specs/x"], 1):
        put(
            root,
            "decisions",
            f"QD-DEC-{n:04d}",
            DEC.format(id=f"QD-DEC-{n:04d}", status="PROPOSED", extra="", body=body),
        )
    assert codes(root) == ["forbidden-phrase"] * 4
    put(
        root,
        "decisions",
        "QD-DEC-0001",
        DEC.format(id="QD-DEC-0001", status="PROPOSED", extra="", body="refers to QD-DEC-0002"),
    )
    assert codes(root).count("forbidden-phrase") == 3


def test_execution_difference_needs_its_heading(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    extra = "execution_differences:\n  - code: collared_exit\n    heading: Collared exits\n"
    put(
        root,
        "decisions",
        "QD-DEC-0001",
        DEC.format(id="QD-DEC-0001", status="PROPOSED", extra=extra, body="x"),
    )
    assert codes(root) == ["bad-execution-difference"]
    text = DEC.format(id="QD-DEC-0001", status="PROPOSED", extra=extra, body="x\n\n## Collared exits\n\ny")
    put(root, "decisions", "QD-DEC-0001", text)
    assert codes(root) == []


def test_next_id_and_cli(repo_root: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert next_id(repo_root, RecordKind.DECISION) == "QD-DEC-0010"
    assert next_id(repo_root, RecordKind.HYPOTHESIS) == "QD-HYP-0001"
    assert registry_main(["--root", str(repo_root), "validate"]) == 0
    root = make_repo(tmp_path)
    put(root, "decisions", "QD-DEC-0002", DEC.format(id="QD-DEC-0002", status="PROPOSED", extra="", body="x"))
    assert registry_main(["--root", str(root), "validate"]) == 1
    assert "gap-in-sequence" in capsys.readouterr().out
    f = tmp_path / "src.txt"
    f.write_text("one two three four five six seven eight nine")
    assert registry_main(["shingles", str(f)]) == 0
    assert capsys.readouterr().out.count("sha256:") == 2


def test_dec_0001_registers_the_four_plan_items_and_dec_0002_the_gate_fields(repo_root: Path) -> None:
    recs, _ = load_records(repo_root)
    by = {r.id: r for r in recs}
    heads = {d["heading"] for d in by["QD-DEC-0001"].meta["execution_differences"]}
    assert {
        "OTO entries with a stop leg",
        "Collared exits",
        "Blocking quote checks",
        "Standalone stop after a partial fill",
    } <= heads
    assert {"metric", "sample_size", "threshold"} <= set(by["QD-DEC-0002"].meta["gate_fields"])


def test_dec_0001_registers_the_decision_changes_with_definition_and_reference(repo_root: Path) -> None:
    from quantdesk_research.registry import decision_changes

    recs, _ = load_records(repo_root)
    codes = decision_changes(recs)
    assert {
        "shock_pause",
        "halt_pause",
        "expiry_cutoff",
        "quote_max_age",
        "usable_flag",
        "skew_enforced",
        "macro_row_fail_closed",
        "journal_fail_closed",
    } <= set(codes)
    dec = next(r for r in recs if r.id == "QD-DEC-0001")
    assert all(i["definition"] and "96b66c09" in i["reference"] for i in dec.meta["decision_changes"])
    assert not set(codes) & set(execution_differences(recs))


def _refusal_repo(tmp_path: Path, status: str, extra: str, body: str) -> Path:
    root = make_repo(tmp_path)
    for n in range(1, 5):
        rid = f"QD-DEC-{n:04d}"
        put(root, "decisions", rid, DEC.format(id=rid, status="PROPOSED", extra="", body="x"))
    put(root, "decisions", "QD-DEC-0005", DEC.format(id="QD-DEC-0005", status=status, extra=extra, body=body))
    return root


REFUSALS = (
    "explained_refusals:\n  - code: MAX_POSITIONS\n    why: the owner's limit\n  - code: LATCH_DAY\n    why: a latch\n"
)
REFUSAL_ROWS = "| `MAX_POSITIONS` | the owner's limit |\n| `LATCH_DAY` | a latch |"


def test_an_owner_limit_refusal_is_explained_and_a_defect_is_not(tmp_path: Path) -> None:
    root = _refusal_repo(tmp_path, "ACCEPTED", REFUSALS, REFUSAL_ROWS)
    assert codes(root) == []
    records, _ = load_records(root)
    table = explained_refusals(records)
    assert table == {"MAX_POSITIONS", "LATCH_DAY"}
    assert refusal_explained(["MAX_POSITIONS"], table)
    assert refusal_explained(["LATCH_DAY", "MAX_POSITIONS"], table)
    for defect in (["INTENT_INVALID"], ["MAX_POSITIONS", "ENV_MISMATCH"], ["max_positions"], ["UNKNOWN_CODE"], []):
        assert not refusal_explained(defect, table), defect


def test_refusals_explain_nothing_until_the_record_is_accepted(tmp_path: Path) -> None:
    root = _refusal_repo(tmp_path, "PROPOSED", REFUSALS, REFUSAL_ROWS)
    records, _ = load_records(root)
    assert explained_refusals(records) == frozenset()
    assert not refusal_explained(["MAX_POSITIONS"], explained_refusals(records))


@pytest.mark.parametrize(
    ("extra", "body"),
    [
        ("explained_refusals:\n  - code: max_positions\n    why: lower case\n", "| `max_positions` | x |"),
        ("explained_refusals:\n  - code: MAX_POSITIONS\n    why: ''\n", "| `MAX_POSITIONS` | x |"),
        (REFUSALS, "| `MAX_POSITIONS` | the owner's limit |"),  # LATCH_DAY has no row
        ("explained_refusals: []\n", "x"),
    ],
)
def test_a_bad_explained_refusal_entry_is_refused(tmp_path: Path, extra: str, body: str) -> None:
    root = _refusal_repo(tmp_path, "ACCEPTED", extra, body)
    assert "bad-explained-refusal" in codes(root)


def test_dec_0005_lists_owner_limits_as_explained_and_no_defect_code(repo_root: Path) -> None:
    records, _ = load_records(repo_root)
    dec = next(r for r in records if r.id == "QD-DEC-0005")
    listed = {i["code"] for i in dec.meta["explained_refusals"]}
    assert {
        "NOT_ARMED",
        "ARM_EXPIRED",
        "MAX_POSITIONS",
        "SIZE_ZERO",
        "LATCH_DAY",
        "DISARMED_LATCH",
        "OUTSIDE_ENTRY_WINDOW",
    } <= listed
    # one principle: a fault of QuantDesk or of anything it depends on is never explained, paper being treated as live
    defects = {
        "PAGE_LOST",
        "PAGER_UNAVAILABLE",
        "PREDECESSOR_PAGE_UNCLAIMED",
        "ENTITLEMENT_LOST",
        "DISARMED_ENTITLEMENT_LOST",
        "BROKER_CLOCK_STALE",
        "CALENDAR_STALE",
        "CALENDAR_NOT_COVERED",
        "LATCH_UNREADABLE",
        "INTENT_INVALID",
        "ENV_MISMATCH",
        "ACCOUNT_MISMATCH",
        "ACCOUNT_UNVERIFIED",
        "JOURNAL_FAILURE",
        "JOURNAL_ACCOUNT_MISMATCH",
        "RECONCILE_UNCLEAN",
        "LATCH_UNPROTECTED",
        "SEND_FAILED",
        "KILL_UNREADABLE",
        # a code with any emission site that is a fault is unexplained (2026-12-19 audit): market-data's errors and
        # data faults reach these
        "MARKET_WIDE_HALT",
        "KILL_1",
        "HALTED",
        "QUOTE_MISSING",
        "QUOTE_STALE",
        "QUOTE_NOT_USABLE",
        "QUOTE_BEFORE_OPEN",
        "QUOTE_FUTURE_DATED",
        # not owner-set: execution's own orders-per-minute constant (risk/limits.py), reached by a send loop too
        "ORDER_RATE",
        # OWNER is execution's fallback for a code it does not know (gateway.py:638, outbox/journal.py:124), and the
        # owner's api disarm never reaches execution's journal: the owner's disarm is read from the api's audit rows
        "DISARMED_OWNER",
    }
    assert not listed & defects
    # every explained code names its emission sites in the record's table
    for code in listed:
        row = next(line for line in dec.body.splitlines() if line.startswith(f"| `{code}` |"))
        assert ".py:" in row, code


SHA = "a" * 64


@pytest.mark.parametrize(
    ("status", "value", "bad"),
    [
        ("PROPOSED", "null", False),
        ("ACCEPTED", f"'{SHA}'", False),
        ("ACCEPTED", "null", True),  # accepted with no hash: the figures are not named
        ("PROPOSED", "'abc'", True),
        ("PROPOSED", f"'{SHA.upper()}'", True),
        ("PROPOSED", "12", True),
    ],
)
def test_paper_figures_sha256_is_a_hash_and_set_before_acceptance(
    tmp_path: Path, status: str, value: str, bad: bool
) -> None:
    root = make_repo(tmp_path)
    put(root, "decisions", "QD-DEC-0001", EXP.format(id="QD-DEC-0001", extra=""))
    put(
        root,
        "experiments",
        "QD-EXP-0001",
        EXP.format(id="QD-EXP-0001", extra=f"decision: QD-DEC-0001\npaper_figures_sha256: {value}\n").replace(
            "status: PROPOSED", f"status: {status}"
        ),
    )
    assert ("bad-paper-figures-sha256" in codes(root)) is bad


def test_qd_exp_0004_names_its_figures_only_by_a_hash_unset_while_proposed(repo_root: Path) -> None:
    records, _ = load_records(repo_root)
    rec = next(r for r in records if r.id == "QD-EXP-0004")
    assert "paper_figures_sha256" in rec.meta
    assert (rec.meta["paper_figures_sha256"] is None) == (rec.status == "PROPOSED")  # the owner writes it on accepting
    assert "nonce" in rec.body


def test_qd_exp_0004_without_paper_figures_sha256_is_refused(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    put(root, "decisions", "QD-DEC-0001", EXP.format(id="QD-DEC-0001", extra=""))
    for n in range(1, 5):  # ids in sequence up to QD-EXP-0004
        put(root, "experiments", f"QD-EXP-000{n}", EXP.format(id=f"QD-EXP-000{n}", extra="decision: QD-DEC-0001\n"))
    assert "bad-paper-figures-sha256" in codes(root)


@pytest.mark.parametrize(
    ("line", "bad"),
    [
        ("live_from: null\n", False),  # open-ended until the owner's swap
        ('live_from: "2027-01-11"\n', False),
        ("", True),  # the key is required
        ('live_from: "2026-12-22"\n', True),  # before the first paper session
        ('live_from: "soon"\n', True),
        ("live_from: 12\n", True),
    ],
)
def test_qd_exp_0004_live_from_closes_the_paper_window_only_with_a_date_after_its_first_session(
    tmp_path: Path, line: str, bad: bool
) -> None:
    root = make_repo(tmp_path)
    put(root, "decisions", "QD-DEC-0001", EXP.format(id="QD-DEC-0001", extra=""))
    for n in range(1, 4):
        put(root, "experiments", f"QD-EXP-000{n}", EXP.format(id=f"QD-EXP-000{n}", extra="decision: QD-DEC-0001\n"))
    extra = f'decision: QD-DEC-0001\npaper_figures_sha256: null\nfirst_session: "2026-12-23"\n{line}'
    put(root, "experiments", "QD-EXP-0004", EXP.format(id="QD-EXP-0004", extra=extra))
    assert ("bad-live-from" in codes(root)) is bad


def test_qd_exp_0004_carries_live_from_null_until_the_swap(repo_root: Path) -> None:
    records, _ = load_records(repo_root)
    rec = next(r for r in records if r.id == "QD-EXP-0004")
    assert "live_from" in rec.meta and rec.meta["live_from"] is None


@pytest.mark.parametrize(
    ("line", "status", "bad"),
    [
        ("r1_protect_ceiling_s: null\n", "PROPOSED", False),  # the owner's, null until he accepts
        ("r1_protect_ceiling_s: null\n", "ACCEPTED", True),
        ("r1_protect_ceiling_s: 45\n", "PROPOSED", False),
        ("r1_protect_ceiling_s: 7.5\n", "PROPOSED", False),
        ("", "PROPOSED", True),  # the key is required
        ("r1_protect_ceiling_s: 0\n", "PROPOSED", True),
        ("r1_protect_ceiling_s: -3\n", "PROPOSED", True),
        ("r1_protect_ceiling_s: true\n", "PROPOSED", True),
        ('r1_protect_ceiling_s: "45"\n', "PROPOSED", True),
    ],
)
def test_qd_exp_0004_r1_protect_ceiling_s_is_the_owner_s_positive_number_set_at_acceptance(
    tmp_path: Path, line: str, status: str, bad: bool
) -> None:
    root = make_repo(tmp_path)
    put(root, "decisions", "QD-DEC-0001", EXP.format(id="QD-DEC-0001", extra=""))
    for n in range(1, 4):
        put(root, "experiments", f"QD-EXP-000{n}", EXP.format(id=f"QD-EXP-000{n}", extra="decision: QD-DEC-0001\n"))
    extra = f'decision: QD-DEC-0001\npaper_figures_sha256: null\nfirst_session: "2026-12-23"\nlive_from: null\n{line}'
    doc = EXP.format(id="QD-EXP-0004", extra=extra).replace("status: PROPOSED", f"status: {status}")
    put(root, "experiments", "QD-EXP-0004", doc)
    assert ("bad-r1-ceiling" in codes(root)) is bad


def test_qd_exp_0004_carries_r1_protect_ceiling_s_null_until_the_owner_sets_it(repo_root: Path) -> None:
    records, _ = load_records(repo_root)
    rec = next(r for r in records if r.id == "QD-EXP-0004")
    assert "r1_protect_ceiling_s" in rec.meta
    assert (rec.meta["r1_protect_ceiling_s"] is None) == (rec.status == "PROPOSED")  # the owner writes it on accepting


# ---- QD-EXP-0005, which supersedes QD-EXP-0004 from its own first session ---------------------------------------------


FIFTH = {
    "decision": "QD-DEC-0001",
    "first_session": '"2026-12-28"',
    "supersedes": "QD-EXP-0004",
    "live_from": "null",
    "paper_figures_sha256": "null",
    "r1_protect_ceiling_s": "null",
    "stop_fill_decides_exit": "null",
    "stale_refusal_is_quote_age": "null",
    "accepted_at": "null",
}
SET: dict[str, str | None] = {
    "paper_figures_sha256": f"'{'a' * 64}'",
    "r1_protect_ceiling_s": "10",
    "stop_fill_decides_exit": "false",
    "stale_refusal_is_quote_age": "false",
    "accepted_at": '"2026-12-27T18:00:00-05:00"',
}


def with_fifth(
    tmp_path: Path, status: str = "PROPOSED", older: str = "", over: dict[str, str | None] | None = None
) -> list[str]:
    """The issues of a registry whose QD-EXP-0005 has these front matter lines (None: the key is not there)."""
    root = make_repo(tmp_path)
    put(root, "decisions", "QD-DEC-0001", EXP.format(id="QD-DEC-0001", extra=""))
    for n in range(1, 4):
        put(root, "experiments", f"QD-EXP-000{n}", EXP.format(id=f"QD-EXP-000{n}", extra="decision: QD-DEC-0001\n"))
    fourth = (
        'decision: QD-DEC-0001\npaper_figures_sha256: null\nfirst_session: "2026-12-23"\nlive_from: null\n'
        f"r1_protect_ceiling_s: null\n{older}"
    )
    put(root, "experiments", "QD-EXP-0004", EXP.format(id="QD-EXP-0004", extra=fourth))
    extra = "".join(f"{k}: {v}\n" for k, v in {**FIFTH, **(over or {})}.items() if v is not None)
    doc = EXP.format(id="QD-EXP-0005", extra=extra).replace("status: PROPOSED", f"status: {status}")
    put(root, "experiments", "QD-EXP-0005", doc)
    return codes(root)


def test_qd_exp_0005_is_valid_with_its_owner_values_null_only_while_proposed(tmp_path: Path) -> None:
    assert with_fifth(tmp_path / "proposed") == []
    assert with_fifth(tmp_path / "accepted", "ACCEPTED", over=SET) == []
    assert sorted(with_fifth(tmp_path / "early", "ACCEPTED")) == [
        "bad-accepted-at",
        "bad-paper-figures-sha256",
        "bad-r1-ceiling",
        "bad-stale-refusal-is-quote-age",
        "bad-stop-fill-decides-exit",
    ]


@pytest.mark.parametrize(
    ("over", "issue"),
    [
        ({"first_session": None}, "bad-first-session"),
        ({"first_session": "null"}, "bad-first-session"),
        ({"first_session": '"soon"'}, "bad-first-session"),
        ({"first_session": "12"}, "bad-first-session"),
        ({"first_session": "true"}, "bad-first-session"),
        ({"first_session": "2026-12-28 09:00:00"}, "bad-first-session"),  # a time, not a day
        ({"first_session": '"2026-12-23"'}, "bad-first-session"),  # QD-EXP-0004's own first session
        ({"first_session": '"2026-12-24"'}, "bad-first-session"),
        ({"first_session": '"2026-12-29"'}, "bad-first-session"),  # Monday would go back to QD-EXP-0004
        ({"first_session": '"2027-12-28"'}, "bad-first-session"),
        ({"first_session": '"2026-12-22"'}, "bad-first-session"),  # before the record it supersedes began
        ({"supersedes": None}, "bad-supersedes"),
        ({"supersedes": "null"}, "bad-supersedes"),
        ({"supersedes": "QD-EXP-0003"}, "bad-supersedes"),
        ({"supersedes": "QD-EXP-0099"}, "bad-supersedes"),
        ({"live_from": None}, "bad-live-from"),
        ({"live_from": '"2026-12-28"'}, "bad-live-from"),  # not after its first session
        ({"live_from": '"soon"'}, "bad-live-from"),
        ({"paper_figures_sha256": None}, "bad-paper-figures-sha256"),
        ({"paper_figures_sha256": "abc"}, "bad-paper-figures-sha256"),
        ({"r1_protect_ceiling_s": None}, "bad-r1-ceiling"),
        ({"r1_protect_ceiling_s": "0"}, "bad-r1-ceiling"),
        ({"stop_fill_decides_exit": None}, "bad-stop-fill-decides-exit"),
        ({"stop_fill_decides_exit": "1"}, "bad-stop-fill-decides-exit"),
        ({"stop_fill_decides_exit": '"true"'}, "bad-stop-fill-decides-exit"),
        ({"accepted_at": None}, "bad-accepted-at"),
        ({"accepted_at": '"2026-12-27"'}, "bad-accepted-at"),  # a day, not a time
        ({"accepted_at": '"2026-12-27T18:00:00"'}, "bad-accepted-at"),  # of no zone
        ({"accepted_at": "true"}, "bad-accepted-at"),
        ({"accepted_at": '"2020-01-01T00:00:00Z"'}, "bad-accepted-at"),  # before the record was written
        ({"stale_refusal_is_quote_age": None}, "bad-stale-refusal-is-quote-age"),
        ({"stale_refusal_is_quote_age": "1"}, "bad-stale-refusal-is-quote-age"),
        ({"stale_refusal_is_quote_age": '"true"'}, "bad-stale-refusal-is-quote-age"),
    ],
)
def test_qd_exp_0005_s_link_dates_and_owner_values_are_checked(
    tmp_path: Path, over: dict[str, str | None], issue: str
) -> None:
    assert issue in with_fifth(tmp_path, over=over)


@pytest.mark.parametrize(
    ("older", "bad"),
    [
        ("superseded_by: null\nsuperseded_from: null\n", False),  # as the owner left it
        ('superseded_by: QD-EXP-0005\nsuperseded_from: "2026-12-28"\n', False),
        ('superseded_by: QD-EXP-0005\nsuperseded_from: "2026-12-24"\n', True),  # two days for one cut-over
        ("superseded_by: QD-EXP-0005\nsuperseded_from: null\n", True),
    ],
)
def test_a_closing_written_in_qd_exp_0004_must_say_the_same_day(tmp_path: Path, older: str, bad: bool) -> None:
    assert ("bad-supersedes" in with_fifth(tmp_path, older=older)) is bad


def test_the_real_qd_exp_0005_leaves_every_owner_value_unset_while_proposed(repo_root: Path) -> None:
    records, _ = load_records(repo_root)
    rec = next(r for r in records if r.id == "QD-EXP-0005")
    assert (rec.meta["first_session"], rec.meta["supersedes"]) == ("2026-12-28", "QD-EXP-0004")
    assert rec.meta["live_from"] is None and rec.meta["superseded_by"] is None and rec.meta["superseded_from"] is None
    for key in (
        "paper_figures_sha256",
        "r1_protect_ceiling_s",
        "stop_fill_decides_exit",
        "stale_refusal_is_quote_age",
        "accepted_at",
    ):
        assert (rec.meta[key] is None) == (rec.status == "PROPOSED")  # the owner writes it on accepting


def test_the_records_the_owner_accepted_are_not_touched(repo_root: Path) -> None:
    """The owner's decision: QD-EXP-0004, QD-DEC-0005 and QD-EXP-0003 keep every character they had."""
    folder = repo_root / "registry" / "records"
    assert {
        name: hashlib.sha256((folder / name).read_bytes()).hexdigest()[:32]
        for name in ("experiments/QD-EXP-0004.md", "experiments/QD-EXP-0003.md", "decisions/QD-DEC-0005.md")
    } == {
        "experiments/QD-EXP-0004.md": "2cd61632dd8324e7bbc6b21bd5aa0bfc",
        "experiments/QD-EXP-0003.md": "b9e8a8623b3946b2b2c45cbae1279379",
        "decisions/QD-DEC-0005.md": "02460bae39d0c3868933c2266449f1bb",
    }


def test_the_real_qd_exp_0005_counts_its_milder_places_right(repo_root: Path) -> None:
    body = next(r for r in load_records(repo_root)[0] if r.id == "QD-EXP-0005").body
    head, _, rest = body.partition(" things are known that can give a better verdict here than under QD-EXP-0004.\n\n")
    places = [x for x in rest.split("\n\n")[0].splitlines() if x.startswith("- ")]
    assert head.endswith({5: "Five", 6: "Six", 7: "Seven"}[len(places)])
    assert "name one entry" in rest and "for its age alone" in rest


@pytest.mark.parametrize(
    ("status", "at", "bad"),
    [
        ("PROPOSED", "accepted_at: null\n", False),
        ("ACCEPTED", 'accepted_at: "2026-12-27T18:00:00-05:00"\n', False),
        ("ACCEPTED", "accepted_at: 2026-12-27T18:00:00-05:00\n", False),
        ("ACCEPTED", "accepted_at: null\n", True),
        ("PROPOSED", "", True),
        ("ACCEPTED", "", True),
        ("ACCEPTED", 'accepted_at: "2026-12-27"\n', True),
        ("ACCEPTED", "accepted_at: 2026-12-27 18:00:00\n", True),  # of no zone
        ("ACCEPTED", "accepted_at: soon\n", True),
        ("ACCEPTED", 'accepted_at: "2020-01-01T00:00:00Z"\n', True),  # before the record was written
    ],
)
@pytest.mark.parametrize("number", [7, 8, 9])
def test_a_record_of_the_one_entry_names_the_time_it_was_accepted(
    tmp_path: Path, number: int, status: str, at: str, bad: bool
) -> None:
    root = make_repo(tmp_path)
    for n in range(1, number):
        timed = "accepted_at: null\n" if n >= 7 else ""
        put(root, "decisions", f"QD-DEC-000{n}", EXP.format(id=f"QD-DEC-000{n}", extra=timed))
    doc = EXP.format(id=f"QD-DEC-000{number}", extra=at).replace("status: PROPOSED", f"status: {status}")
    put(root, "decisions", f"QD-DEC-000{number}", doc)
    assert ("bad-accepted-at" in codes(root)) is bad


def test_the_real_qd_dec_0007_has_no_time_while_proposed(repo_root: Path) -> None:
    rec = next(r for r in load_records(repo_root)[0] if r.id == "QD-DEC-0007")
    assert (rec.meta["accepted_at"] is None) == (rec.status == "PROPOSED")
