"""A Word file with a part that `import` needs damaged is refused as a file that cannot be
read, whatever made it: the paper, a round's suggested edits, or the reference proposals. It
was said to be an error in manuscript-guard itself, and a crash report was filed; and with the
part that lists the suggestions cut short, an edit nobody had decided was one to merge. The
paper's own comments are not such a part: its edits are imported, and the comments are said not
to be filed.

The suite runs with MANUSCRIPT_GUARD_DEBUG set, under which such an error is raised here.
"""

from __future__ import annotations

import re
import shutil
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import currency_records
import pytest
from suggesting import offered_round, run
from word_edits import AUTHOR, decide, reply_to

from manuscript_guard.markedup import MARKED_UP_PROPERTY, marked_up_of
from manuscript_guard.roundtrip import (
    _CUSTOM_PROPERTY,
    _CUSTOM_XML,
    RoundTripError,
    stamp_of,
)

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


def _prefixed(properties: bytes) -> bytes:
    """The same properties, each element of theirs with a prefix, as a program may write them."""
    held = re.sub(rb"<(/?)([Pp]ropert)", rb"<\1op:\2", properties)
    held = held.replace(b" xmlns=", b" xmlns:op=")
    ET.fromstring(held)
    return held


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


@pytest.mark.parametrize("made", [_undecided, _proposals], ids=["undecided", "proposals"])
def test_the_lists_are_read_from_a_file_whose_program_gives_the_properties_a_prefix(
    project: Path, tmp_path: Path, made
) -> None:
    """The same part, sound, written with a prefix on its elements, gave the stamp and not the
    list: the edits nobody had decided were merged, and the tool's comments were a co-author's."""
    document = made(project, tmp_path)
    with zipfile.ZipFile(document) as archive:
        parts = {name: archive.read(name) for name in archive.namelist()}
    held = _prefixed(parts[PROPERTIES])
    with zipfile.ZipFile(tmp_path / "back.docx", "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in {**parts, PROPERTIES: held}.items():
            archive.writestr(name, data)
    text = (project / "manuscript" / "main.md").read_bytes()
    code, said = run("import", str(tmp_path / "back.docx"), str(project), "--apply")
    if made is _undecided:
        assert code == 1 and "still holds 6 tracked change(s)" in said, (code, said)
    else:
        assert "reference proposals in back.docx: 1, replies: 1" in said, (code, said)
    assert (project / "manuscript" / "main.md").read_bytes() == text


def test_a_marked_up_copy_is_known_by_properties_with_a_prefix(tmp_path: Path) -> None:
    """Not known as one, a highlighted copy passed for the document that was sent."""
    held = _CUSTOM_XML.format(
        properties=_CUSTOM_PROPERTY.format(name=MARKED_UP_PROPERTY, value='{"form":"highlighted"}')
    )
    for name, data in (("built.docx", held.encode()), ("saved.docx", _prefixed(held.encode()))):
        with zipfile.ZipFile(tmp_path / name, "w") as archive:
            archive.writestr(PROPERTIES, data)
        assert marked_up_of(tmp_path / name) == {"form": "highlighted"}, name


def test_a_proof_is_compared_with_a_document_sent_whose_record_is_damaged(
    project: Path, tmp_path: Path
) -> None:
    """Its words are what the comparison needs; only no approval can be matched to it."""
    from manuscript_guard.proof.sent import read_sent

    document = _paper(project, tmp_path)
    whole = read_sent(document)
    for how in DAMAGED:
        sent = read_sent(_damaged(document, tmp_path / "back.docx", PROPERTIES, how))
        assert sent.parts == whole.parts and sent.stamp is None and whole.stamp, how


def test_properties_in_another_encoding_are_not_a_record_that_can_be_read(tmp_path: Path) -> None:
    """They parse, and are no text this reads: Word and the build write UTF-8."""
    with zipfile.ZipFile(tmp_path / "back.docx", "w") as archive:
        archive.writestr(PROPERTIES, "<?xml version='1.0' encoding='iso-8859-1'?><a>\xe9</a>"
                         .encode("latin-1"))  # fmt: skip
    with pytest.raises(RoundTripError, match=r"back\.docx is not a readable .*is not in UTF-8"):
        stamp_of(tmp_path / "back.docx")
