"""A short form with a digit defined and not used again, as the audit asks of it.

G14 asks of one whether it is a name given once, as a gene's symbol is (Basile, 2026-11-29,
"Report as a question"). The audit counts it with the questions and never with the findings,
and the author's list of known short forms answers it (round 1 of #877).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from manuscript_guard.audit import AuditReport
from manuscript_guard.auditing.gates import run_gates
from manuscript_guard.cli import main

TEXT = "# Methods\n\nThe cannabinoid receptor 1 (CNR1) was read.\n"
PLAIN = TEXT.replace("receptor 1 (CNR1)", "receptor (CNR)")
ASKED = ("CNR1 is defined and not used again in the main text as G14 reads it. Is it a name given "
         "once, as a gene's symbol is, to list among the abbreviations your readers know, or a "
         "short form to drop?")  # fmt: skip


def paper(folder: Path, text: str = TEXT) -> Path:
    path = folder / "paper.md"
    path.write_text(text, encoding="utf-8")
    return path


def test_the_summary_counts_it_as_a_question_and_no_finding(tmp_path: Path, capsys) -> None:
    from manuscript_guard.auditing.report import QUESTIONS

    main(["audit", str(paper(tmp_path))])
    out = capsys.readouterr().out
    assert out.index(QUESTIONS) < out.index("CNR1 is defined") < out.index("What was checked:")
    said = " ".join(out.split())
    assert "1 question for the author on short forms defined (not counted by --strict)" in said
    assert "finding to look at" not in said and "never defined" not in said
    assert ASKED in said


def test_the_summary_says_both_kinds_of_question_beside_a_warning(tmp_path: Path, capsys) -> None:
    text = TEXT + ("\nThe quiet dune level (QDL) was read. The fen receptor 2 (FER2) was read. "
                   "The QZX rose.\n")  # fmt: skip
    main(["audit", str(paper(tmp_path, text))])
    said = " ".join(capsys.readouterr().out.split())
    assert ("1 finding to look at, in 1 kind (not counted by --strict); 1 question for the author "
            "on the short forms never defined and 2 questions for the author on short forms "
            "defined (not counted by --strict)") in said  # fmt: skip
    main(["audit", str(paper(tmp_path, text)), "--details"])
    assert "1 from G14, and its questions for the author" in capsys.readouterr().out


def test_its_check_stands_asked_where_nothing_else_is_to_say(tmp_path: Path) -> None:
    from manuscript_guard.auditing import summary

    run = run_gates(paper(tmp_path))
    report = AuditReport(gates=[run])
    assert (summary.counted(run.language), summary.kinds_of(run.language)) == (0, {})
    assert summary.words_asked(report) == 1
    assert summary.standings(report)["Writing and language"] == summary.ASKED
    # A warning beside it is something to look at.
    beside = run_gates(paper(tmp_path, TEXT + "\nThe quiet dune level (QDL) was read.\n"))
    assert (summary.standings(AuditReport(gates=[beside]))["Writing and language"]
            == summary.LOOK)  # fmt: skip


@pytest.mark.parametrize("known", [["CNR1"], ["HR", "CNR1"]])
def test_listing_it_as_known_answers_it(tmp_path: Path, capsys, known: list[str]) -> None:
    main(["audit", str(paper(tmp_path)), "--known", *known])
    assert "CNR1 is defined" not in capsys.readouterr().out


def test_no_other_answer_ends_it_and_the_list_ends_no_warning(tmp_path: Path, capsys) -> None:
    main(["audit", str(paper(tmp_path)), "--known", "HR"])
    assert "CNR1 is defined" in capsys.readouterr().out
    found = [f.severity for f in run_gates(paper(tmp_path, PLAIN), known=("CNR",)).language]
    assert found == ["warn"], "a form with no digit is warned of as before"
    # A form the toolkit's own list knows is asked of all the same: nobody answered.
    shipped = "# Methods\n\nThe human immunodeficiency virus 1 (HIV-1) was read.\n"
    (asked,) = run_gates(paper(tmp_path, shipped)).language
    assert asked.question and asked.message.startswith("HIV-1 is defined")


def test_json_marks_it_a_question_never_counted(tmp_path: Path, capsys) -> None:
    main(["audit", str(paper(tmp_path)), "--json"])
    report = json.loads(capsys.readouterr().out)
    (found,) = [f for f in report["findings"] if f["code"] == "abbreviation-unused"]
    assert (found["message"], found["question"], found["severity"], found["counted"]) == (
        ASKED, True, "info", False)  # fmt: skip


def test_the_editor_s_report_lists_it_as_a_kind_of_its_own(tmp_path: Path) -> None:
    """The record of "defined and not used again" judged warnings, so it rates none of these."""
    from manuscript_guard.auditing.editor import kind_of

    (asked,) = run_gates(paper(tmp_path)).language
    (warned,) = run_gates(paper(tmp_path, PLAIN)).language
    assert (kind_of(asked, None).name, kind_of(asked, None).record) == ("abbreviation-name", None)
    assert kind_of(warned, None).name == "abbreviation-unused"
    assert kind_of(warned, None).record is not None
