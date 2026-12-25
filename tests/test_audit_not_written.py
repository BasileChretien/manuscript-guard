"""An audit asked for a file it cannot write is run all the same: its findings are given, and
the file that is missing is named with the reason, in `--json` and on stderr, exit 2. An app
that asked for the report as a PDF, into a folder that is gone, showed no finding."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from test_audit_claims import PAPER
from test_audit_commented import docx
from test_audit_package import small_package
from test_audit_withholds_keys import IN_A_NAME

from manuscript_guard import cli_checking
from manuscript_guard.auditing import NOTICE
from manuscript_guard.cli import main

#: Each option that names a file the audit writes, with a name the option takes.
FILES = {"--cited": "cited.md", "--commented": "commented.docx", "--tracked": "tracked.docx",
         "--pdf": "report.pdf", "--report-draft": "draft.md", "--letter": "letter.md"}  # fmt: skip


def audited(capsys, *argv: str) -> tuple[int, dict, str]:
    code = main(["audit", *argv, "--json"])
    out, err = capsys.readouterr()
    return code, json.loads(out), err


def _without(report: dict, *keys: str) -> dict:
    """The report but for what tells of the file, the note that counts what is in it, and each
    finding's route, which an option for a referee withholds."""
    left = {key: value for key, value in report.items() if key not in ("not_written", *keys)}
    left["findings"] = [{key: value for key, value in one.items() if key != "route"}
                        for one in report["findings"] if one["code"] != "cited-written"]
    return left


@pytest.mark.parametrize("case", ["no folder", "there already", "another kind"])
@pytest.mark.parametrize("option", FILES)
def test_the_findings_are_given_where_a_file_cannot_be_written(
    tmp_path: Path, capsys, option: str, case: str
) -> None:
    paper = docx(tmp_path / "paper.docx")
    target = {"no folder": tmp_path / "missing" / FILES[option],
              "there already": tmp_path / FILES[option],
              "another kind": tmp_path / "file.txt"}[case]  # fmt: skip
    if case == "there already":
        target.write_bytes(b"theirs")
    _code, plain, _err = audited(capsys, str(paper))
    code, report, err = audited(capsys, str(paper), option, str(target))
    assert code == 2
    (missing,) = report["not_written"]
    assert missing["option"] == option and missing["path"] == target.as_posix()
    said = {"no folder": "its folder does not exist", "there already": "there already",
            "another kind": f"{option} writes "}[case]  # fmt: skip
    assert said in missing["why"] and missing["why"] in err
    # The report of a paper read in confidence is given, so its notice is too, and none of its
    # findings sends an agent to the paper.
    in_confidence = option in ("--cited", "--report-draft", "--letter")
    assert (NOTICE in err) == in_confidence
    assert any(one["route"] for one in report["findings"]) == (not in_confidence)
    assert plain["findings"] and _without(report, "counts") == _without(plain, "counts")
    assert target.read_bytes() == b"theirs" if case == "there already" else not target.exists()


def test_each_file_that_is_missing_is_named_and_the_others_are_written(
    tmp_path: Path, capsys
) -> None:
    docx(tmp_path / "paper.docx")
    code, report, err = audited(
        capsys, str(tmp_path / "paper.docx"), "--pdf", str(tmp_path / "gone" / "report.pdf"),
        "--commented", str(tmp_path / "commented.docx"), "--cited", str(tmp_path / "cited.txt"),
    )  # fmt: skip
    assert code == 2
    assert [one["option"] for one in report["not_written"]] == ["--cited", "--pdf"]
    assert (tmp_path / "commented.docx").is_file()
    last = err.strip().splitlines()[-1]
    assert "not written: --cited " in last and " and --pdf " in last


@pytest.mark.parametrize("option", FILES)
def test_a_file_that_fails_as_it_is_written_costs_no_finding(
    tmp_path: Path, capsys, option: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The folder may go, or the file come, between the audit's start and its end: `args` pass
    the check that is made first."""
    docx(tmp_path / "paper.docx")
    monkeypatch.setattr(cli_checking, "_unwritable", lambda args: [])
    target = tmp_path / "gone" / FILES[option]
    code, report, err = audited(capsys, str(tmp_path / "paper.docx"), option, str(target))
    (missing,) = report["not_written"]
    assert code == 2 and missing["option"] == option and missing["why"] in err
    assert report["findings"] and not target.exists()


def test_of_two_options_that_name_one_file_the_first_has_it(tmp_path: Path, capsys) -> None:
    docx(tmp_path / "paper.docx")
    target = tmp_path / "both.md"
    code, report, _err = audited(capsys, str(tmp_path / "paper.docx"), "--report-draft",
                                 str(target), "--cited", str(target))  # fmt: skip
    (missing,) = report["not_written"]
    assert code == 2 and missing["option"] == "--report-draft"
    assert missing["why"] == f"--report-draft {target}: that is the file --cited writes"
    assert "manuscript-guard audit --cited" in target.read_text(encoding="utf-8")


def test_the_report_draft_lists_an_option_whose_file_is_missing(tmp_path: Path, capsys) -> None:
    """The draft holds what the option added to the report, so it names the option."""
    docx(tmp_path / "paper.docx")
    draft = tmp_path / "draft.md"
    code, _report, _err = audited(
        capsys, str(tmp_path / "paper.docx"), "--report-draft", str(draft),
        "--cited", str(tmp_path / "gone" / "cited.md"),
    )  # fmt: skip
    (given,) = [line for line in draft.read_text(encoding="utf-8").splitlines()
                if line.startswith("- options given: ")]  # fmt: skip
    assert code == 2 and "--cited" in given


@pytest.mark.parametrize("folder", ["", "gone"])
def test_a_dry_run_lists_what_would_be_asked_whatever_becomes_of_the_table(
    tmp_path: Path, capsys, folder: str
) -> None:
    """Once the table's name is put right, Europe PMC is asked: a dry run that left it out
    showed less than would be sent."""
    paper = tmp_path / "paper.md"
    paper.write_text(PAPER, encoding="utf-8")
    code, report, _err = audited(capsys, str(paper), "--cited", str(tmp_path / folder / "c.md"),
                                 "--lookup", "--dry-run")  # fmt: skip
    assert code == (2 if folder else 0)
    asked = [one["message"] for one in report["findings"]
             if one["code"] == "would-ask" and one["section"] == "Cited sentences"]  # fmt: skip
    assert any("Europe PMC" in said for said in asked), report["findings"]


def test_without_json_the_report_is_printed_and_the_reason_said_last(
    tmp_path: Path, capsys
) -> None:
    docx(tmp_path / "paper.docx")
    paper, target = str(tmp_path / "paper.docx"), tmp_path / "gone" / "report.pdf"
    assert main(["audit", paper]) == 0
    plain = capsys.readouterr().out
    assert main(["audit", paper, "--strict", "--pdf", str(target)]) == 2
    out, err = capsys.readouterr()
    assert out == plain
    assert f"not written: --pdf {target}; the report is given" in err.strip().splitlines()[-1]


def test_every_file_written_is_said_by_no_field(tmp_path: Path, capsys) -> None:
    docx(tmp_path / "paper.docx")
    code, report, err = audited(capsys, str(tmp_path / "paper.docx"), "--pdf",
                                str(tmp_path / "report.pdf"))  # fmt: skip
    assert code == 0 and "not_written" not in report and "not written" not in err


def test_a_package_alone_is_held_to_its_manifest_where_the_draft_cannot_be_written(
    tmp_path: Path, capsys
) -> None:
    root = small_package(tmp_path)
    (root / "analysis" / "count.py").write_text("print(413)\n", encoding="utf-8")
    _code, plain, _err = audited(capsys, "--package", str(root))
    target = tmp_path / "gone" / "draft.md"
    code, report, _err = audited(capsys, "--package", str(root), "--report-draft", str(target))
    assert code == 2 and [one["option"] for one in report["not_written"]] == ["--report-draft"]
    assert plain["findings"] and _without(report) == _without(plain)
    assert report["ok"] is False and plain["ok"] is False


def test_a_paper_that_is_not_there_is_refused_as_before(tmp_path: Path, capsys) -> None:
    code, report, err = audited(capsys, str(tmp_path / "paper.docx"), "--pdf",
                                str(tmp_path / "gone" / "report.pdf"))  # fmt: skip
    assert code == 2 and set(report) == {"ok", "error", "details"}
    assert "paper.docx does not exist" in report["error"] and "--pdf" in err


def test_a_key_in_a_file_s_name_is_withheld(tmp_path: Path, capsys) -> None:
    docx(tmp_path / "paper.docx")
    name = IN_A_NAME
    code, report, err = audited(capsys, str(tmp_path / "paper.docx"), "--pdf",
                                str(tmp_path / name / "report.pdf"))  # fmt: skip
    assert code == 2 and name not in json.dumps(report) and name not in err
