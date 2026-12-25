from __future__ import annotations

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
        "QD-EXP-0001",
        "QD-EXP-0002",
        "QD-EXP-0003",
        "QD-EXP-0004",
        "QD-EXP-0005",
    }
    # The owner accepted QD-DEC-0001, QD-DEC-0003 and QD-EXP-0002 in writing on 2026-12-17, and QD-DEC-0004 and
    # QD-EXP-0003 on 2026-12-20; any other change of status must change this line too.
    assert {r.id: r.status for r in recs} == {
        "QD-DEC-0001": "ACCEPTED",
        "QD-DEC-0002": "PROPOSED",
        "QD-DEC-0003": "ACCEPTED",
        "QD-DEC-0004": "ACCEPTED",
        "QD-DEC-0005": "ACCEPTED",
        "QD-DEC-0006": "PROPOSED",
        "QD-DEC-0007": "PROPOSED",
        "QD-EXP-0001": "PROPOSED",
        "QD-EXP-0002": "ACCEPTED",
        "QD-EXP-0003": "ACCEPTED",
        "QD-EXP-0004": "ACCEPTED",
        "QD-EXP-0005": "PROPOSED",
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
    assert next_id(repo_root, RecordKind.DECISION) == "QD-DEC-0007"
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


@pytest.mark.parametrize(
    ("line", "bad"),
    [
        ("", False),  # not written yet: as null
        ("automatic_from: null\n", False),  # the owner has not merged the amendment
        ('automatic_from: "2026-12-28"\n', False),
        ('automatic_from: "2026-12-23"\n', False),  # the first session itself
        ('automatic_from: "2026-12-22"\n', True),  # before the first paper session
        ('automatic_from: "soon"\n', True),
        ("automatic_from: 12\n", True),
        ("automatic_from: true\n", True),
        ("automatic_from: 2026-12-28 09:00:00\n", True),  # a time, not a day
    ],
)
def test_qd_exp_0004_automatic_from_is_null_or_a_session_date_from_the_first_session_on(
    tmp_path: Path, line: str, bad: bool
) -> None:
    root = make_repo(tmp_path)
    put(root, "decisions", "QD-DEC-0001", EXP.format(id="QD-DEC-0001", extra=""))
    for n in range(1, 4):
        put(root, "experiments", f"QD-EXP-000{n}", EXP.format(id=f"QD-EXP-000{n}", extra="decision: QD-DEC-0001\n"))
    extra = f'decision: QD-DEC-0001\npaper_figures_sha256: null\nfirst_session: "2026-12-23"\nlive_from: null\n{line}'
    put(root, "experiments", "QD-EXP-0004", EXP.format(id="QD-EXP-0004", extra=extra))
    assert ("bad-automatic-from" in codes(root)) is bad
