"""A Word file with a damaged part is refused by `import` as a file that cannot be read,
whatever made it: the paper, a round's suggested edits, or the reference proposals. It was
said to be an error in manuscript-guard itself, and a crash report was filed; and with the
part that lists the suggestions cut short, an edit nobody had decided was one to merge.

The suite runs with MANUSCRIPT_GUARD_DEBUG set, under which such an error is raised here.
"""

from __future__ import annotations

import shutil
import zipfile
from pathlib import Path

import currency_records
import pytest
from suggesting import offered_round, run
from word_edits import AUTHOR, decide, reply_to

from manuscript_guard.roundtrip import RoundTripError, stamp_of

pytestmark = pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not installed")

DOCUMENT, PROPERTIES = "word/document.xml", "docProps/custom.xml"
COMMENTS, REPLIES = "word/comments.xml", "word/commentsExtended.xml"
#: What happened to the part: the rest of it lost, a byte of no text put in it, or a type
#: declaration, which no Office program writes.
DAMAGED = {
    "cut": lambda data: data[: len(data) // 2],
    "byte": lambda data: data[: len(data) // 2] + b"\xff" + data[len(data) // 2 :],
    "declared": lambda data: data.replace(b"?>", b'?><!DOCTYPE a [<!ENTITY b "c">]>', 1),
}


def _damaged(document: Path, target: Path, part: str, how: str) -> Path:
    with zipfile.ZipFile(document) as archive:
        parts = {name: archive.read(name) for name in archive.namelist()}
    bad = DAMAGED[how](parts[part])
    assert bad != parts[part]
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, held in {**parts, part: bad}.items():
            archive.writestr(name, held)
    return target


def _paper(project: Path, tmp_path: Path) -> Path:
    assert run("build", str(project), "--offline")[0] == 0
    return project / "build" / "manuscript.docx"


def _undecided(project: Path, tmp_path: Path) -> Path:
    return offered_round(project)


def _decided(project: Path, tmp_path: Path) -> Path:
    return decide(offered_round(project), tmp_path / "decided.docx",
                  {1: "accept", 2: "reject", 3: "reject"}, replies={3: "It is mine."})  # fmt: skip


def _proposals(project: Path, tmp_path: Path) -> Path:
    currency_records.case(project)
    assert run("references", str(project), "--comments")[0] == 0
    return reply_to(project / "build" / "currency" / "suggestions.docx",
                    tmp_path / "answered.docx", "manuscript-guard (references)", "It is mine.",
                    by=AUTHOR)  # fmt: skip


@pytest.mark.parametrize(
    ("made", "parts"),
    [
        (_paper, (DOCUMENT, PROPERTIES)),
        (_undecided, (DOCUMENT, PROPERTIES)),
        (_decided, (DOCUMENT, PROPERTIES, COMMENTS, REPLIES)),
        (_proposals, (DOCUMENT, PROPERTIES, COMMENTS, REPLIES)),
    ],
    ids=["paper", "undecided", "decided", "proposals"],
)
def test_a_word_file_with_a_damaged_part_is_refused_as_one_that_cannot_be_read(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], made, parts
) -> None:
    document = made(project, tmp_path)
    before = {path: path.read_bytes() for path in (project / "manuscript").rglob("*.md")}
    capsys.readouterr()
    for part in parts:
        for how in DAMAGED:
            bad = _damaged(document, tmp_path / "back.docx", part, how)
            code, said = run("import", str(bad), str(project), "--apply")
            why = capsys.readouterr().err
            assert code == 2, (part, how, code, said, why)
            assert "back.docx is not a readable .docx: " in why and part in why, (part, how, why)
            assert "would merge" not in said and "merged" not in said, (part, how, said)
    assert before == {path: path.read_bytes() for path in before}


def test_a_build_keeps_a_word_file_whose_properties_are_damaged_and_goes_on(
    project: Path, tmp_path: Path
) -> None:
    """The copy was made, then reading what built it stopped the build."""
    document = _paper(project, tmp_path)
    _damaged(document, tmp_path / "back.docx", PROPERTIES, "byte")
    shutil.copy(tmp_path / "back.docx", document)
    holds = document.read_bytes()
    code, said = run("build", str(project), "--offline")
    assert code == 0 and "`import` does not read this one" in said, (code, said)
    (copy,) = (project / "build").glob("manuscript.edited-*.docx")
    assert copy.read_bytes() == holds


def test_properties_in_another_encoding_are_not_a_record_that_can_be_read(tmp_path: Path) -> None:
    """They parse, and are no text this reads: Word and the build write UTF-8."""
    with zipfile.ZipFile(tmp_path / "back.docx", "w") as archive:
        archive.writestr(PROPERTIES, "<?xml version='1.0' encoding='iso-8859-1'?><a>\xe9</a>"
                         .encode("latin-1"))  # fmt: skip
    with pytest.raises(RoundTripError, match=r"back\.docx is not a readable .*is not in UTF-8"):
        stamp_of(tmp_path / "back.docx")
