"""What `manuscript-guard proof --json` prints, held to `proof.schema.json`: the comparison, with
what the screen and the list for the production office say, or why there is none. Every report the
rest of the suite writes is held to the schema as well (tests/held_json.py)."""

from __future__ import annotations

import re
import zipfile
from pathlib import Path

import pytest
from held_json import held, validator

from manuscript_guard.cli import main
from manuscript_guard.confidential import MARK
from manuscript_guard.contracts._schema import load_schema
from manuscript_guard.proof import report as told
from manuscript_guard.proof.compare import ADDED, COPY_EDIT, CORRECTION, MOVED
from manuscript_guard.proof.tokens import TYPOGRAPHY
from manuscript_guard.serve import capabilities

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
SENT = (
    "The database contained 4000 reports, of which 426 named the drug of the study.",
    "The reporting odds ratio was 3.84, with a confidence interval of 2.89 to 5.12 in all.",
    "Hepatic injury was reported in 77 of these, as earlier work had found in one cohort.",
    "The mean change in weight was \N{MINUS SIGN}0.51 mg over the twelve weeks of the study.",
    "Several limitations follow from the design, and the denominator is not known to us.",
    "This work received no funding from any agency, and the authors have nothing to declare.",
)


def word(path: Path, paragraphs: tuple[str, ...]) -> Path:
    body = "".join(f"<w:p><w:r><w:t>{one}</w:t></w:r></w:p>" for one in paragraphs)
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("[Content_Types].xml", (
            '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/'
            'package/2006/content-types"><Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-'
            'officedocument.wordprocessingml.document.main+xml"/></Types>'))  # fmt: skip
        archive.writestr("word/document.xml", (
            f'<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="{W}"><w:body>{body}'
            "</w:body></w:document>"))  # fmt: skip
    return path


@pytest.fixture
def sent(project: Path) -> Path:
    return word(project / "sent.docx", SENT)


def printed_as(project: Path, *edits: tuple[str, str]) -> Path:
    """The proof, three paragraphs to a page under a running head, with these changed."""
    text = "\n".join(SENT)
    for old, new in edits:
        assert old in text, old
        text = text.replace(old, new, 1)
    lines = text.split("\n")
    pages = ["\n".join(["Journal of Invented Medicine 2027", *lines[at : at + 2]])
             for at in range(0, len(lines), 2)]  # fmt: skip
    proof = project / "proof.txt"
    proof.write_text("\f".join(pages), encoding="utf-8")
    return proof


def asked(capsys: pytest.CaptureFixture[str], proof: Path, project: Path, *more: object
          ) -> tuple[int, dict, str]:  # fmt: skip
    capsys.readouterr()
    code = main(["proof", str(proof), str(project), *map(str, more), "--json"])
    printed = capsys.readouterr()
    return code, held("proof", printed.out), printed.err


def test_the_command_names_its_schema() -> None:
    assert capabilities.OUTPUTS["proof"] == ("proof",)
    assert load_schema("proof")["$id"].endswith("/proof/1")


def test_a_comparison_is_told_with_all_that_the_screen_says(
    project: Path, sent: Path, capsys
) -> None:
    proof = printed_as(project, ("3.84", "3.48"), ("4000", "4,000"), ("one cohort", "a cohort"))
    code, said, _err = asked(capsys, proof, project, "--against", sent)
    assert code == 1 and said["ok"] and said["written"] is None
    assert (said["proof"], said["document"]) == (str(proof), str(sent))
    assert said["pages"] == 3 and not said["numbered"]
    assert said["taken_out"] == ["Journal of Invented Medicine 2027"]
    of = {kind: [one for one in said["changes"] if one["kind"] == kind]
          for kind in (CORRECTION, COPY_EDIT, TYPOGRAPHY, MOVED, ADDED)}  # fmt: skip
    assert said["corrections"] == len(of[CORRECTION]) and of[COPY_EDIT] and of[TYPOGRAPHY]
    changed = next(one for one in of[CORRECTION] if "3.48" in one["printed"])
    assert changed["page"] == 1 and changed["line"] is None
    assert main(["proof", str(proof), str(project), "--against", str(sent)]) == 1
    screen = capsys.readouterr().out
    for line in (*said["provenance"], *said["not_compared"], *said["never_compared"],
                 *said["taken_out"]):  # fmt: skip
        assert line in screen, line
    assert f"Corrections to ask for ({said['corrections']})" in screen


def test_what_to_ask_is_the_list_that_out_writes(project: Path, sent: Path, capsys) -> None:
    proof = printed_as(project, ("3.84", "3.48"), (" as earlier work had found in one cohort", ""),
                       ("\N{MINUS SIGN}0.51", "0.51"))  # fmt: skip
    reply = project / "reply.md"
    code, said, _err = asked(capsys, proof, project, "--against", sent, "--out", reply)
    assert code == 1 and said["written"] == str(reply)
    listed = re.findall(r"^\d+\. (.*)$", reply.read_text(encoding="utf-8"), re.MULTILINE)
    assert listed == [one["ask"] for one in said["changes"] if one["kind"] == CORRECTION]
    assert len(listed) == said["corrections"] >= 3
    assert any('replace "3.48" with "3.84"' in one for one in listed)


def test_a_proof_that_needs_nothing_says_what_was_not_looked_at(
    project: Path, sent: Path, capsys
) -> None:
    code, said, _err = asked(capsys, printed_as(project), project, "--against", sent)
    title_page = [one for one in said["changes"] if one["part"] == "the title page"]
    assert said["changes"] == title_page  # the invented document has no title page
    assert code == (1 if title_page else 0)
    assert said["found"] == said["total"] and len(said["never_compared"]) == 4
    assert any("footnotes and endnotes" in one for one in said["never_compared"])


@pytest.mark.parametrize("code", ["no-proof", "unreadable", "not-sent", "another-document",
                                  "no-project", "not-written", "latex",
                                  "in-confidence"])  # fmt: skip
def test_where_there_is_no_report_it_says_why(
    project: Path, sent: Path, tmp_path: Path, code: str, capsys
) -> None:
    proof, root, more = printed_as(project), project, ["--against", sent]
    if code == "no-proof":
        proof = project / "gone.pdf"
    elif code == "unreadable":
        proof = project / "proof.odt"
        proof.write_bytes(b"x")
    elif code == "not-sent":
        more = ["--against", project / "gone.docx"]
    elif code == "another-document":
        proof.write_text("Of quite another matter.\n" * 9, encoding="utf-8")
    elif code == "no-project":
        root = tmp_path / "elsewhere"
        root.mkdir()
    elif code == "latex":
        main_text = (project / "manuscript" / "main.md").rename(project / "manuscript" / "main.tex")
        main_text.write_text("\\documentclass{article}", encoding="utf-8")
    elif code == "in-confidence":
        (project / MARK).write_bytes(b"")
    else:
        more += ["--out", project / "no such folder" / "reply.md"]
    status, said, err = asked(capsys, proof, root, *more)
    assert status == 2 and said["code"] == code and said["error"] in err
    assert main(["proof", str(proof), str(root), *map(str, more)]) == 2
    assert said["error"] in capsys.readouterr().err


def test_every_reason_the_code_gives_is_one_of_the_schema() -> None:
    listed = load_schema("proof")["$defs"]["refused"]["properties"]["code"]["enum"]
    assert set(listed) == {told.NO_PROOF, told.UNREADABLE, told.NOT_SENT, told.ANOTHER_DOCUMENT,
                           told.NO_PROJECT, told.NOT_WRITTEN, told.IN_CONFIDENCE,
                           told.LATEX}  # fmt: skip
    kinds = load_schema("proof")["$defs"]["change"]["properties"]["kind"]["enum"]
    assert kinds == [kind for kind, _heading in told._HEADINGS]


def test_the_schema_sees_a_correction_with_nothing_to_ask(
    project: Path, sent: Path, capsys
) -> None:
    said = asked(capsys, printed_as(project, ("3.84", "3.48")), project, "--against", sent)[1]
    one = next(one for one in said["changes"] if one["kind"] == CORRECTION)
    for change in ({"ask": None}, {"kind": COPY_EDIT}, {"kind": "other"}, {"more": 1}):
        wrong = {**said, "changes": [{**one, **change}]}
        assert list(validator("proof").iter_errors(wrong)), change
