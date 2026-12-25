"""What answers a finding of a paper that is in no project. `audit` shares codes with `check`,
whose skills and commands act on a project, so that a front end that took the code's own route
offered `bind` for a Word file. And a paper that came to its editor or a referee in confidence is
for no agent to work on: an audit with one of their options, and a comparison, name nobody."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from test_audit_package import small_package
from test_audit_readers import authors_file, profile

from manuscript_guard.auditing import NOTICE, READER_FLAGS
from manuscript_guard.cli import main

#: Its Abstract differs from its Results, its Table 2 is cited before its Table 1, its flow
#: does not add up, a short form is not defined, and one asks the author a question.
PAPER = """# A paper

## Abstract

The odds ratio was 1.52 (95% CI 1.10 to 2.10). Dark urine was seen in 37 patients.

## Methods

Patients are described in Table 2, then in Table 1. Each had an MRCP.

## Results

The odds ratio was 1.62 (95% CI 1.10 to 2.10).

Table 1. Baseline.

Table 2. Outcomes.

Patient flow:

- Assessed (n = 100)
    - Excluded (n = 10)
- Randomised (n = 80)

## Discussion

Dark urine was seen in 37 patients.
"""

AUDITS = {"skill": "paper-audit", "command": None, "who": "agent"}


@pytest.fixture
def paper(tmp_path: Path) -> Path:
    path = tmp_path / "paper.md"
    path.write_text(PAPER, encoding="utf-8")
    return path


def routes(capsys, *argv: str) -> tuple[dict[str, dict | None], str]:
    """The route of each code the command prints, and its stderr."""
    capsys.readouterr()
    main([*argv, "--json"])
    captured = capsys.readouterr()
    return {one["code"]: one["route"] for one in json.loads(captured.out)["findings"]}, captured.err


def test_an_audited_paper_is_sent_to_the_audit_s_skill_with_no_command(paper: Path, capsys) -> None:
    said, err = routes(capsys, "audit", str(paper))
    assert NOTICE not in err
    # Two the audit says itself, one it says in the code of a project's results, and two of
    # the gates `check` runs.
    for code in ("abstract-conflict", "flow-broken", "cited-out-of-order"):
        assert said[code] == AUDITS, (code, said)
    assert {code for code in said if code.startswith("question-")}, said
    for code, route in said.items():
        who = "author" if code.startswith("question-") else None
        assert route is None or (route["skill"], route["command"]) == ("paper-audit", None), code
        assert who is None or route == {**AUDITS, "who": who}, code


@pytest.mark.parametrize("option", READER_FLAGS)
def test_a_paper_read_in_confidence_is_nobody_s_to_work_on(
    paper: Path, tmp_path: Path, capsys, option: str
) -> None:
    given = {
        "--journal": lambda: ["--journal", str(profile(tmp_path))],
        "--authors": lambda: ["--journal", str(profile(tmp_path)), "--authors",
                              str(authors_file(tmp_path))],
        "--design": lambda: ["--design", "trial"],
        "--cited": lambda: ["--cited", str(tmp_path / "cited.md")],
        "--package": lambda: ["--package", str(small_package(tmp_path))],
        "--report-draft": lambda: ["--report-draft", str(tmp_path / "draft.md")],
        "--editor": lambda: ["--editor"],
        "--letter": lambda: ["--letter", str(tmp_path / "letter.md")],
    }[option]()  # fmt: skip
    said, err = routes(capsys, "audit", str(paper), *given)
    assert NOTICE in err and "abstract-conflict" in said
    assert {code for code, route in said.items() if route is not None} == set()


def test_a_package_read_alone_is_nobody_s_to_work_on(tmp_path: Path, capsys) -> None:
    root = small_package(tmp_path)
    (root / "results" / "count.json").unlink()
    said, _err = routes(capsys, "audit", "--package", str(root))
    assert said["package-file-missing"] is None and set(said.values()) == {None}


def test_a_comparison_names_nobody_for_the_audit_it_holds(
    paper: Path, tmp_path: Path, capsys
) -> None:
    """It prints the later version's audit, whose findings keep their own gates."""
    before = tmp_path / "v1.md"
    before.write_text(PAPER.replace("37", "36"), encoding="utf-8")
    said, _err = routes(capsys, "compare", str(before), str(paper))
    assert {"abstract-conflict", "cited-out-of-order", "flow-broken"} <= set(said)
    assert set(said.values()) == {None}
