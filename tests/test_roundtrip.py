"""Bringing a co-author's Word edits back without losing the bindings.

The document is a build artefact and never edited - which is right, and on its own unusable,
because co-authors edit in Word. What the round trip is allowed to carry is the whole
question, and these tests are about what it refuses.
"""

from __future__ import annotations

import re
import shutil
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

import pytest
from conftest import before_the_example_cited_a_doi, cited_from_zotero_alone

from manuscript_guard.docxtext import Block
from manuscript_guard.roundtrip import (
    comments_in,
    segments,
    stamp_into,
    stamp_of,
    tag,
)

PANDOC = shutil.which("pandoc") is not None
needs_pandoc = pytest.mark.skipif(not PANDOC, reason="pandoc is not installed")


def guessed(source: str, rendered: str) -> list[tuple[int, int]] | None:
    """Token extents found the way import once guessed them: each stretch of prose located in
    the rendered text, the tokens being what lies between.

    A test fixture, for the plain strings these unit tests use, where the guess is right.
    Import itself reads the extents from a build with every token bookmarked, because the
    guess is wrong in general - "(Smith et al. 2020)." ending a paragraph was cut at "al.".
    Pandoc's no-break space after "e.g." reads as the source's space, one for one, so the
    spans found are spans of `rendered` itself.
    """
    from manuscript_guard.roundtrip import _read

    rendered = rendered.replace("\u00a0", " ")
    flat = [shown.strip().replace("\u00a0", " ") for shown in _read(source).shown]
    spans: list[tuple[int, int]] = []
    cursor = 0
    if flat[0]:
        at = rendered.find(flat[0])
        if at < 0:
            return None
        cursor = at + len(flat[0])
    for index in range(1, len(flat)):
        piece = flat[index]
        if piece:
            at = rendered.find(piece, cursor)
            if at < 0:
                return None
            start, end, cursor = cursor, at, at + len(piece)
        elif index == len(flat) - 1:
            start, end, cursor = cursor, len(rendered), len(rendered)
        else:
            return None
        while start < end and rendered[start].isspace():
            start += 1
        while end > start and rendered[end - 1].isspace():
            end -= 1
        if start == end:
            return None
        spans.append((start, end))
    return spans


def align(source: str, rendered: str, returned: str, tokens=None, abbreviations=frozenset()):
    """`roundtrip.align`, with the token extents guessed when a test gives none."""
    from manuscript_guard.roundtrip import align as real

    extents = guessed(source, rendered) if tokens is None else tokens
    return real(source, rendered, returned, extents, abbreviations)


def realign(
    source: str, rendered: str, returned: str, tokens=None, abbreviations=frozenset()
) -> str | None:
    return align(source, rendered, returned, tokens, abbreviations).rebuilt


#: Abbreviations from pandoc 3.9's default list, which is what `import` passes when nobody
#: has a list of their own: the no-break space pandoc puts after one is written back as the
#: space it makes one of again.
ABBREVIATIONS = frozenset({"e.g.", "i.e.", "al.", "p.", "pp.", "vs.", "No.", "cf.", "fig."})


def edit_docx(source: Path, target: Path, replacements: dict[str, str]) -> Path:
    """A co-author, simulated: text changed in the .docx itself."""
    shutil.copy(source, target)
    scratch = target.with_suffix(".t.docx")
    with zipfile.ZipFile(target) as zin, zipfile.ZipFile(scratch, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "word/document.xml":
                xml = data.decode("utf-8")
                for was, now in replacements.items():
                    xml = xml.replace(was, now)
                data = xml.encode("utf-8")
            zout.writestr(item, data)
    scratch.replace(target)
    return target


EMOJI = chr(0x1F642)


def word_emoji() -> str:
    """A run holding an emoji as Word can write one it inserts (pandoc issue 11113): a
    `w16se:symEx` in an AlternateContent choice, the character as text only in the fallback."""
    mc = 'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'
    se = 'xmlns:w16se="http://schemas.microsoft.com/office/word/2015/wordml/symex"'
    return (
        f'<w:r><mc:AlternateContent {mc} {se}><mc:Choice Requires="w16se">'
        '<w16se:symEx w16se:font="Segoe UI Emoji" w16se:char="1F642"/></mc:Choice>'
        f"<mc:Fallback><w:t>{EMOJI}</w:t></mc:Fallback></mc:AlternateContent></w:r>"
    )


@needs_pandoc
def test_a_built_document_carries_its_source_digest(project: Path) -> None:
    """A sidecar cannot survive being emailed, and the returned document is exactly the case
    where the question matters."""
    from manuscript_guard.cli import main
    from manuscript_guard.contracts import load_project
    from manuscript_guard.gates.review import document_digest

    assert main(["build", str(project), "--offline"]) == 0
    projekt, _ = load_project(project)
    assert stamp_of(project / "build" / "manuscript.docx") == document_digest(projekt)


def test_a_stamp_survives_a_rewrite(tmp_path: Path, project: Path) -> None:
    from manuscript_guard.cli import main

    if not PANDOC:
        pytest.skip("pandoc is not installed")
    assert main(["build", str(project), "--offline"]) == 0
    document = project / "build" / "manuscript.docx"
    stamp_into(document, "b" * 64)
    assert stamp_of(document) == "b" * 64
    with zipfile.ZipFile(document) as archive:
        assert "word/document.xml" in archive.namelist(), "still a valid docx"


@needs_pandoc
def test_an_edited_number_is_refused_and_named(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The failure this command exists to prevent. A co-author who 'corrects' a number in
    Word would, on a naive import, replace the binding with their literal - a checked
    manuscript quietly becoming an unchecked one that still passes.

    And named: the design and the module docstring both promise "'3.84' comes from
    results.ror.point", and for a long time this test checked only the exit code while the
    command printed a generic sentence that named neither.
    """
    from manuscript_guard.cli import main

    assert main(["build", str(project), "--offline"]) == 0
    returned = edit_docx(
        project / "build" / "manuscript.docx", tmp_path / "back.docx", {}
    )
    scratch = returned.with_suffix(".t.docx")
    with zipfile.ZipFile(returned) as zin, zipfile.ZipFile(scratch, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "word/document.xml":
                xml = re.sub(
                    r"(<w:t[^>]*>[^<]*?)3\.84", r"\g<1>4.02", data.decode("utf-8"), count=1
                )
                data = xml.encode("utf-8")
            zout.writestr(item, data)
    scratch.replace(returned)

    capsys.readouterr()
    assert main(["import", str(returned), str(project)]) == 1
    assert "{{results.ror.point}}" in (project / "manuscript" / "main.md").read_text(
        encoding="utf-8"
    ), "the binding must survive an import that saw the number edited"
    out = capsys.readouterr().out
    assert "'3.84' comes from results.ror.point" in out, out


def _shown_under(out: str, heading: str) -> list[str]:
    """The `-` and `+` lines the dry run prints under the first line opening `heading`."""
    lines = out.splitlines()
    at = next(n for n, line in enumerate(lines) if line.startswith(heading))
    shown = []
    for line in lines[at + 1 :]:
        if not line.startswith(("    - ", "    + ")):
            break
        shown.append(line)
    return shown


@needs_pandoc
def test_the_dry_run_shows_the_words_an_edit_changed_wherever_they_stand(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Each paragraph to be merged was printed cut to its first 150 characters, so an edit
    past them was never seen before `--apply`, and the cut could fall inside a binding. Two
    edits far into a long paragraph: each is shown, the words removed and the words added,
    with a few words either side, and every binding shown is shown whole."""
    from manuscript_guard.cli import main

    assert main(["build", str(project), "--offline"]) == 0
    returned = edit_docx(
        project / "build" / "manuscript.docx",
        tmp_path / "back.docx",
        {
            "characteristics independently of the drug.": (
                "characteristics independently of the medicine."
            ),
            "given to three decimal places": "reported to three decimal places",
        },
    )
    capsys.readouterr()
    assert main(["import", str(returned), str(project)]) == 1
    out = capsys.readouterr().out
    shown = _shown_under(out, "would merge into manuscript/main.md")
    assert len(shown) == 4, out
    assert shown[0].startswith("    - ... "), out
    assert "{{results.ror_adjusted.ci_high}}), given to three" in shown[0], out
    assert shown[1].startswith("    + ... "), out
    assert "{{results.ror_adjusted.ci_high}}), reported to three" in shown[1], out
    assert shown[2].endswith(" independently of the drug."), out
    assert shown[3].endswith(" independently of the medicine."), out
    for line in shown:
        assert line.count("{{") == line.count("}}"), out
        assert len(line) < 250, out


@needs_pandoc
def test_the_dry_run_shows_the_number_a_refusal_is_for(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A refused paragraph was printed cut to its first 150 characters, and a number typed
    over past them was named in the reason but never seen in its sentence. The part that
    changed is shown, as the document was sent and as it came back."""
    from manuscript_guard.cli import main

    assert main(["build", str(project), "--offline"]) == 0
    returned = edit_docx(
        project / "build" / "manuscript.docx", tmp_path / "back.docx", {"5.123)": "5.124)"}
    )
    capsys.readouterr()
    assert main(["import", str(returned), str(project)]) == 1
    out = capsys.readouterr().out
    shown = _shown_under(out, "NOT merged into manuscript/main.md")
    assert len(shown) == 2, out
    assert shown[0].startswith("    - ... ") and "5.123)," in shown[0], out
    assert shown[1].startswith("    + ... ") and "5.124)," in shown[1], out
    assert "Reporting of hepatic injury" not in "".join(shown), out


@needs_pandoc
def test_a_refusal_is_shown_against_the_build_s_record_or_else_the_fresh_build(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A known gap (DESIGN.md, Known gaps, "The dry run of `import` shows each change by its
    words"): a refused paragraph is shown against what it printed when the document was
    built, from the build's record; without the record, against the fresh build, so in a
    forced import a value re-run since shows as changed beside the co-author's edit."""
    from manuscript_guard.cli import main

    document = built(project)
    returned = edit_docx(document, tmp_path / "back.docx", {">426 named": ">427 named"})
    _reprinted(project, 4100)

    def shown() -> list[str]:
        """The `-` and `+` lines of the refusal of the paragraph the co-author edited."""
        lines = capsys.readouterr().out.splitlines()
        marks = ("    - ", "    + ")
        return [line for line in lines if line.startswith(marks) and "of which" in line]

    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--force"]) == 1
    recorded = shown()
    assert len(recorded) == 2, recorded
    assert "contained 4000 reports, of which 426 named" in recorded[0], recorded
    assert "contained 4000 reports, of which 427 named" in recorded[1], recorded
    for record in (project / "build" / "records").glob("*.json"):
        record.unlink()
    assert main(["import", str(returned), str(project), "--force"]) == 1
    fresh = shown()
    assert len(fresh) == 2, fresh
    assert "contained 4100 reports, of which 426 named" in fresh[0], fresh
    assert "contained 4000 reports, of which 427 named" in fresh[1], fresh


def _dry_run_of_a_planted_paragraph(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], paragraph: str,
    replacements: dict[str, str],
) -> list[str]:  # fmt: skip
    """The `-` and `+` lines the dry run prints for `paragraph`, written into the example
    after its Results paragraph and edited in the built document by `replacements`."""
    from manuscript_guard.cli import main

    path = project / "manuscript" / "main.md"
    anchor = "independently of the drug.\n"
    text = path.read_text(encoding="utf-8")
    assert text.count(anchor) == 1
    path.write_text(text.replace(anchor, f"{anchor}\n{paragraph}\n", 1), encoding="utf-8")
    assert main(["build", str(project), "--offline"]) == 0
    returned = edit_docx(
        project / "build" / "manuscript.docx", tmp_path / "back.docx", replacements
    )
    capsys.readouterr()
    assert main(["import", str(returned), str(project)]) == 1
    return _shown_under(capsys.readouterr().out, "would merge into manuscript/main.md")


@needs_pandoc
def test_a_spacing_change_inside_a_parenthesis_prints_two_equal_lines(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Known gaps (round 1 of #515): a parenthesis is one word, compared as it is written, so
    a no-break space typed in Word for a space inside one is a changed stretch; it is printed
    with its spaces run together, and its `-` and `+` lines read the same."""
    shown = _dry_run_of_a_planted_paragraph(
        project, tmp_path, capsys,
        "The second register agreed (as its own coders read the reports) with the first.",
        {"(as its own coders read": "(as its own\N{NO-BREAK SPACE}coders read"},
    )  # fmt: skip
    assert len(shown) == 2, shown
    assert shown[0][len("    - "):] == shown[1][len("    + "):], shown
    assert "(as its own coders read the reports)" in shown[0], shown


@needs_pandoc
def test_a_bracket_is_printed_whole_however_long(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Known gaps (round 1 of #515): a bracket is one word at any length and is never cut,
    so one word changed inside a long one prints all of it on each line."""
    # Eighty words, none of them a number: "note", then the letters a to j for its digits.
    words = " ".join("note" + "".join(chr(ord("a") + int(d)) for d in f"{at:02d}")
                     for at in range(80))  # fmt: skip
    shown = _dry_run_of_a_planted_paragraph(
        project, tmp_path, capsys,
        f"The second register agreed [{words}] with the first.",
        {"noteea ": "remark "},
    )  # fmt: skip
    assert len(shown) == 2, shown
    for line in shown:
        assert "[noteaa " in line and " notehj]" in line and len(line) > 500, shown


@needs_pandoc
def test_a_nested_parenthesis_is_cut_and_a_line_opens_inside_it(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Known gaps (round 1 of #515): a parenthesis with another inside it is cut between its
    words like a long one, so a changed stretch just after it opens inside it, its closing
    bracket shown and its opening one not."""
    shown = _dry_run_of_a_planted_paragraph(
        project, tmp_path, capsys,
        "The signal (seen by an earlier study (in its first form) in one cohort and two "
        "more) was confirmed in this sample of the reports.",
        {"was confirmed in this sample": "was refuted in this sample"},
    )  # fmt: skip
    assert len(shown) == 2, shown
    for line in shown:
        assert line.count(")") > line.count("("), shown
        assert " cohort and two more) was " in line, shown


def _with_refs(project: Path) -> Path:
    """The example citing its contingency table by its key, once in a paragraph and once as
    a paragraph of its own."""
    path = project / "manuscript" / "main.md"
    text = path.read_text(encoding="utf-8")
    text = text.replace("in Table 2, so", "in {{ref.table.two_by_two}}, so", 1)
    text = text.replace("{{table.two_by_two}}", "{{ref.table.two_by_two}}\n\n{{table.two_by_two}}")
    path.write_text(text, encoding="utf-8")
    return path


def _word_edited(document: Path, target: Path, pattern: str, now: str) -> Path:
    """`document` with the first run text matching `pattern` changed, as Word writes it."""
    with zipfile.ZipFile(document) as zin, zipfile.ZipFile(target, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "word/document.xml":
                xml, count = re.subn(pattern, now, data.decode("utf-8"), count=1)
                assert count == 1, pattern
                data = xml.encode("utf-8")
            zout.writestr(item, data)
    return target


@needs_pandoc
@pytest.mark.parametrize(
    ("pattern", "now"),
    [
        # in a paragraph
        (r"(<w:t[^>]*>[^<]*?)Table 2(, so)", r"\g<1>Table 3\g<2>"),
        # a paragraph of its own
        (r"(<w:t[^>]*>)Table 2(</w:t>)", r"\g<1>Table 3\g<2>"),
    ],
)
def test_an_edited_ref_is_refused_and_named(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], pattern: str, now: str
) -> None:
    """"Table 2" printed by `{{ref.table.two_by_two}}` and changed to "Table 3" in Word is
    an edit to a binding, refused as one: the source keeps the ref, and the refusal says the
    number is the build's."""
    from manuscript_guard.cli import main

    path = _with_refs(project)
    assert main(["build", str(project), "--offline"]) == 0
    returned = _word_edited(project / "build" / "manuscript.docx", tmp_path / "back.docx",
                            pattern, now)  # fmt: skip
    before = path.read_text(encoding="utf-8")
    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    assert path.read_text(encoding="utf-8") == before
    out = capsys.readouterr().out
    assert "'Table 2' comes from ref.table.two_by_two, numbered where the build places it" in out


@needs_pandoc
def test_a_prose_edit_beside_a_ref_merges_and_keeps_it(project: Path, tmp_path: Path) -> None:
    from manuscript_guard.cli import main

    path = _with_refs(project)
    assert main(["build", str(project), "--offline"]) == 0
    returned = _word_edited(
        project / "build" / "manuscript.docx",
        tmp_path / "back.docx",
        r"the counts it was computed from in ",
        "the counts it was drawn from in ",
    )
    assert main(["import", str(returned), str(project), "--apply"]) == 0
    text = path.read_text(encoding="utf-8")
    assert "it was drawn from in {{ref.table.two_by_two}}, so" in text, text


@needs_pandoc
def test_a_prose_edit_merges(project: Path, tmp_path: Path) -> None:
    from manuscript_guard.cli import main

    assert main(["build", str(project), "--offline"]) == 0
    returned = edit_docx(
        project / "build" / "manuscript.docx",
        tmp_path / "back.docx",
        {"This work received no funding.": "This work received no external funding."},
    )
    assert main(["import", str(returned), str(project), "--apply"]) == 0
    assert "no external funding" in (project / "manuscript" / "main.md").read_text(
        encoding="utf-8"
    )


@needs_pandoc
def test_a_picture_s_description_changed_in_word_is_not_brought_back(
    project: Path, tmp_path: Path
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A figure's alternative text is checked for being
    there, not for being right"): a co-author who rewrites the figure's alternative text in
    Word, beside an edit of the prose, gets the prose back and not the text: the figure's
    guard file is as it was."""
    from manuscript_guard.cli import main

    sidecar = project / "figures" / "forest.guard.yaml"
    before = sidecar.read_bytes()
    assert main(["build", str(project), "--offline"]) == 0
    document = project / "build" / "manuscript.docx"
    with zipfile.ZipFile(document) as archive:
        written = set(re.findall(r'descr="([^"]+)"', archive.read("word/document.xml").decode()))
    [shown] = [said for said in written if said.startswith("Forest plot of")]
    described = "A picture its co-author described again."
    returned = edit_docx(document, tmp_path / "back.docx", {
        f'descr="{shown}"': f'descr="{described}"',
        "This work received no funding.": "This work received no external funding.",
    })  # fmt: skip
    assert main(["import", str(returned), str(project), "--apply"]) == 0
    assert "no external funding" in (project / "manuscript" / "main.md").read_text(
        encoding="utf-8"
    )
    assert sidecar.read_bytes() == before
    assert described not in sidecar.read_text(encoding="utf-8")


# What `import` does today with a document whose citations were not made by the offline
# build in the default style. Pinned here, and named in the word-roundtrip skill and Known
# gaps, before `import` is taught to follow how a document was built.

#: A citation of the example as the offline build in the default style prints it.
CITED = '<w:r><w:t xml:space="preserve">(Fictional and Fictional 2021)</w:t></w:r>'
#: A Zotero field code, read across two `instrText` runs as Word may split it.
ZOTERO_CODE = (
    ' ADDIN ZOTERO_ITEM CSL_CITATION {"citationID":"a1","citationItems":[{"id":1,'
    '"uris":["http://zotero.org/users/1/items/ABCD1234"],"itemData":{"id":1,'
    '"type":"article-journal","title":"Hepatic injury"}}],"schema":"x"} '
)


def zotero_field(shown: str) -> str:
    """The citation as a live Zotero field that shows `shown`."""
    half = len(ZOTERO_CODE) // 2
    return (
        '<w:r><w:fldChar w:fldCharType="begin"/></w:r>'
        f'<w:r><w:instrText xml:space="preserve">{ZOTERO_CODE[:half]}</w:instrText></w:r>'
        f'<w:r><w:instrText xml:space="preserve">{ZOTERO_CODE[half:]}</w:instrText></w:r>'
        '<w:r><w:fldChar w:fldCharType="separate"/></w:r>'
        f'<w:r><w:t xml:space="preserve">{shown}</w:t></w:r>'
        '<w:r><w:fldChar w:fldCharType="end"/></w:r>'
    )


@needs_pandoc
@pytest.mark.parametrize(
    ("shown", "changed"),
    [("(Fictional and Fictional 2021)", False), ("[1]", True)],
    ids=["the default style's words", "another style's words"],
)
def test_a_zotero_field_in_a_document_built_offline_is_named(
    project: Path, tmp_path: Path, shown: str, changed: bool, capsys
) -> None:
    """A document built offline has no field of its own, so a Zotero field in it is a
    citation a co-author inserted (item 30): its paragraph is refused and the work named,
    whatever the words it shows. Pinned by #281 before that, the field was read by its words,
    and one that showed what the offline build prints passed unread."""
    from manuscript_guard.cli import main

    assert main(["build", str(project), "--offline"]) == 0
    capsys.readouterr()
    returned = edit_docx(
        project / "build" / "manuscript.docx", tmp_path / "back.docx", {CITED: zotero_field(shown)}
    )
    assert main(["import", str(returned), str(project)]) == 1
    out = " ".join(capsys.readouterr().out.split())
    assert '"Hepatic injury" was cited in Word with a reference manager' in out, out
    named = "'(Fictional and Fictional 2021)' is the citation [@fictionalHepaticCohort2021]"
    assert (named in out) is changed, out


#: Zotero's run properties on a field's runs, as Word keeps them.
_FIELD_RPR = '<w:rPr><w:rFonts w:ascii="Calibri"/><w:noProof/></w:rPr>'
#: The field's code with the properties Zotero records, the citation as it last formatted it.
_FORMATTED_CODE = ZOTERO_CODE.replace(
    '"schema":"x"',
    '"properties":{"formattedCitation":"(Fictional and Fictional 2021)",'
    '"plainCitation":"(Fictional and Fictional 2021)","noteIndex":0},"schema":"x"',
)


def _complex_field(code: str, shown: list[str], rpr: str = "") -> str:
    """A field of `begin`, its code in one `instrText`, `separate`, a run for each part of
    `shown` and `end`, every run under `rpr`."""
    return (
        f'<w:r>{rpr}<w:fldChar w:fldCharType="begin"/></w:r>'
        f'<w:r>{rpr}<w:instrText xml:space="preserve">{escape(code)}</w:instrText></w:r>'
        f'<w:r>{rpr}<w:fldChar w:fldCharType="separate"/></w:r>'
        + "".join(f'<w:r>{rpr}<w:t xml:space="preserve">{part}</w:t></w:r>' for part in shown)
        + f'<w:r>{rpr}<w:fldChar w:fldCharType="end"/></w:r>'
    )


@needs_pandoc
@pytest.mark.parametrize(
    "field",
    [
        _complex_field(ZOTERO_CODE, ["(Fictional and Fictional 2021)"], _FIELD_RPR),
        _complex_field(ZOTERO_CODE, ["(Fictional", " and Fictional ", "2021)"]),
        _complex_field(ZOTERO_CODE, ["(Fictional and ", "Fictional 2021)"], _FIELD_RPR),
        _complex_field(_FORMATTED_CODE, ["(Fictional and Fictional 2021)"]),
        f'<w:fldSimple w:instr="{escape(ZOTERO_CODE, {chr(34): "&quot;"})}">'
        '<w:r><w:t xml:space="preserve">(Fictional and Fictional 2021)</w:t></w:r>'
        "</w:fldSimple>",
    ],
    ids=["run properties", "result over several runs", "both", "formattedCitation",
         "fldSimple"],  # fmt: skip
)
def test_a_zotero_field_in_any_shape_word_saves_is_named(
    project: Path, tmp_path: Path, field: str, capsys
) -> None:
    """Round 1 of #281 drew the field in one shape, its runs bare and its result in one run
    (Known gaps F04). Zotero's fields carry run properties, a result Word split over several
    runs, a `formattedCitation` in their code, or come as a `w:fldSimple`: each is a citation
    a co-author inserted, named and its paragraph refused, though its words are the offline
    build's."""
    from manuscript_guard.cli import main

    assert main(["build", str(project), "--offline"]) == 0
    capsys.readouterr()
    returned = edit_docx(
        project / "build" / "manuscript.docx", tmp_path / "back.docx", {CITED: field}
    )
    assert main(["import", str(returned), str(project)]) == 1
    out = " ".join(capsys.readouterr().out.split())
    assert '"Hepatic injury" was cited in Word with a reference manager' in out, out
    assert "is the citation [@fictionalHepaticCohort2021]" not in out, out


#: A citation style of the fewest lines, numeric, written here: no style of the official
#: repository is committed to this one.
MINIMAL_CSL = """<?xml version="1.0" encoding="utf-8"?>
<style xmlns="http://purl.org/net/xbiblio/csl" class="in-text" version="1.0">
  <info><title>Minimal numeric</title><id>minimal-numeric</id>
  <updated>2026-01-01T00:00:00+00:00</updated></info>
  <citation><layout prefix="[" suffix="]" delimiter=","><text variable="citation-number"/>
  </layout></citation>
  <bibliography><layout><text variable="citation-number" suffix=". "/>
  <text variable="title"/></layout></bibliography>
</style>
"""


#: Prose of a paragraph that cites, as the example's offline build prints it.
PROSE_CITED = "drug class as a whole"


def _built_in(project: Path, style: Path, capsys) -> Path:
    from manuscript_guard.cli import main

    style.write_text(MINIMAL_CSL, encoding="utf-8", newline="\n")
    assert main(["build", str(project), "--offline", "--csl", str(style)]) == 0
    capsys.readouterr()
    return project / "build" / "manuscript.docx"


@needs_pandoc
def test_a_document_built_in_a_journal_style_comes_back_as_it_was_sent(
    project: Path, tmp_path: Path, capsys
) -> None:
    """Item 27: the document carries its style's digest and the record where the style was,
    and the comparison is built with it. Compared with the default style's build, every
    paragraph that cites was refused, its citations read as changed."""
    from manuscript_guard.cli import main

    built = _built_in(project, tmp_path / "minimal.csl", capsys)
    returned = edit_docx(built, tmp_path / "back.docx", {PROSE_CITED: "whole drug class"})
    assert main(["import", str(returned), str(project), "--apply"]) == 0
    out = capsys.readouterr().out
    assert "NOT merged" not in out and "is the citation" not in out, out
    text = " ".join((project / "manuscript" / "main.md").read_text(encoding="utf-8").split())
    merged = "the whole drug class (ROR {{lit.background.class_ror}}) [@fictionalClassSignal2019]"
    assert merged in text, text


@needs_pandoc
def test_a_style_moved_since_the_build_is_asked_for(
    project: Path, tmp_path: Path, capsys
) -> None:
    """Where the style is not where the build found it, the import says so and compares with
    the default style, as before; `--csl` names it, and a style that is not the one the
    document was built with is refused rather than used."""
    from manuscript_guard.cli import main

    style = tmp_path / "minimal.csl"
    built = _built_in(project, style, capsys)
    returned = tmp_path / "back.docx"
    returned.write_bytes(built.read_bytes())
    moved = tmp_path / "moved" / "minimal.csl"
    moved.parent.mkdir()
    style.replace(moved)
    assert main(["import", str(returned), str(project)]) == 1
    out = capsys.readouterr().out
    assert "was built with a citation style" in out and "--csl FILE" in out, out
    assert "is the citation [@fictionalHepaticCohort2021]" in out
    # Line endings changed by a checkout are not a change of style.
    moved.write_bytes(moved.read_bytes().replace(b"\n", b"\r\n"))
    assert main(["import", str(returned), str(project), "--csl", str(moved)]) == 0
    assert "NOT merged" not in capsys.readouterr().out
    other = tmp_path / "other.csl"
    other.write_text(MINIMAL_CSL.replace("Minimal numeric", "Another"), encoding="utf-8")
    assert main(["import", str(returned), str(project), "--csl", str(other)]) == 2
    assert "is not the citation style" in capsys.readouterr().err


@needs_pandoc
def test_a_style_edited_where_the_build_found_it_is_a_change_and_its_line_endings_are_not(
    project: Path, tmp_path: Path, capsys
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A document built with `--csl` is compared in the
    style its digest names"): a style changed where the build found it is said to be so, and
    each paragraph that cites is refused, compared in the default style; the same file with
    only its line endings changed is the style it was built with."""
    from manuscript_guard.cli import main

    style = tmp_path / "minimal.csl"
    built = _built_in(project, style, capsys)
    returned = tmp_path / "back.docx"
    returned.write_bytes(built.read_bytes())
    style.write_bytes(style.read_bytes().replace(b"\n", b"\r\n"))
    assert main(["import", str(returned), str(project)]) == 0
    out = capsys.readouterr().out
    assert "was built with a citation style" not in out and "NOT merged" not in out, out
    style.write_text(MINIMAL_CSL.replace("Minimal numeric", "Edited"), encoding="utf-8")
    assert main(["import", str(returned), str(project)]) == 1
    out = capsys.readouterr().out
    assert "that is not there now, or has changed since" in " ".join(out.split()), out
    assert "is the citation [@fictionalHepaticCohort2021]" in out, out


#: Better BibTeX's zotero.lua as far as `import` reads what it writes: each citation a
#: Zotero field whose code names each work by a URI and holds the citation as the source
#: writes it, and shows "<Do Zotero Refresh: ...>" until Zotero formats it. A narrative
#: citation is the author's name in a run of its own, then a field that leaves it out.
FAKE_ZOTERO_LUA = """
local function xml(text)
  return (text:gsub('&', '&amp;'):gsub('<', '&lt;'):gsub('>', '&gt;'):gsub('"', '&quot;'))
end

function Cite(cite)
  local content = pandoc.utils.stringify(cite.content)
  local items = {}
  local lead = ''
  for _, citation in ipairs(cite.citations) do
    local key = (citation.id:gsub('[^%w]', '')):upper():sub(-8)
    local item = {id = 1, uris = {'http://zotero.org/users/1/items/' .. key}}
    if citation.mode == 'AuthorInText' then
      item['suppress-author'] = true
      lead = '<w:r><w:t xml:space="preserve">Fictional and Fictional </w:t></w:r>'
    end
    table.insert(items, item)
  end
  local code = {
    citationID = 'x', properties = {formattedCitation = content, noteIndex = 0},
    citationItems = items,
  }
  return pandoc.RawInline('openxml', lead .. table.concat({
    '<w:r><w:fldChar w:fldCharType="begin"/></w:r>',
    '<w:r><w:instrText xml:space="preserve"> ADDIN ZOTERO_ITEM CSL_CITATION ',
    xml(pandoc.json.encode(code)), ' </w:instrText></w:r>',
    '<w:r><w:fldChar w:fldCharType="separate"/></w:r>',
    '<w:r><w:t xml:space="preserve">', xml('<Do Zotero Refresh: ' .. content .. '>'),
    '</w:t></w:r>',
    '<w:r><w:fldChar w:fldCharType="end"/></w:r>',
  }))
end
"""

#: The field of `[@fictionalClassSignal2019]` as the live build writes it, and its words.
CLASS_URI = "http://zotero.org/users/1/items/GNAL2019"
CLASS_SHOWN = "&lt;Do Zotero Refresh: [@fictionalClassSignal2019]&gt;"
CLASS_FORMATTED = "&quot;formattedCitation&quot;:&quot;[@fictionalClassSignal2019]&quot;"


def _built_live(project: Path, tmp_path: Path, monkeypatch, capsys,
                name: str = "Fictional and Fictional ") -> Path:  # fmt: skip
    """The example built live, its citations Zotero fields, with no Zotero: the filter
    above in place of Better BibTeX's, printing `name` before a narrative citation. Its
    citation by DOI is taken out first, which would have it built by citeproc."""
    from manuscript_guard.build import document
    from manuscript_guard.cli import main
    from manuscript_guard.zotero import READY, Readiness, client

    cited_from_zotero_alone(project)

    lua = tmp_path / "zotero.lua"
    lua.write_text(FAKE_ZOTERO_LUA.replace("Fictional and Fictional ", name), encoding="utf-8")
    monkeypatch.setattr(document, "ensure_zotero_lua", lambda _cache: lua)
    monkeypatch.setattr(document, "_zotero_version", lambda: None)
    # And a Zotero that holds every cited key, which the build asks before it runs.
    monkeypatch.setattr(client, "readiness", lambda keys, timeout=5: Readiness(READY))
    assert main(["build", str(project)]) == 0
    capsys.readouterr()
    built = project / "build" / "manuscript.docx"
    with zipfile.ZipFile(built) as archive:
        xml = archive.read("word/document.xml").decode("utf-8")
    assert CLASS_SHOWN in xml and CLASS_FORMATTED in xml, "the build wrote no live fields"
    return built


def _refreshed(xml_from: dict[str, str]) -> dict[str, str]:
    """What Word's Zotero plugin does on Refresh: new words, in the field and in its code."""
    return {
        CLASS_SHOWN: "[2]",
        CLASS_FORMATTED: "&quot;formattedCitation&quot;:&quot;[2]&quot;",
        **xml_from,
    }


@needs_pandoc
def test_a_live_document_refreshed_by_zotero_comes_back_as_it_was_sent(
    project: Path, tmp_path: Path, monkeypatch, capsys
) -> None:
    """Item 27: each field is read by what its code cites, as the build recorded it, and the
    comparison is built with each citation as the source writes it. Read by its words, a
    field Zotero had refreshed was a changed citation and its paragraph was refused."""
    from manuscript_guard.cli import main

    built = _built_live(project, tmp_path, monkeypatch, capsys)
    replacements = _refreshed({PROSE_CITED: "whole drug class"})
    returned = edit_docx(built, tmp_path / "back.docx", replacements)
    assert main(["import", str(returned), str(project), "--apply"]) == 0
    out = capsys.readouterr().out
    assert "NOT merged" not in out and "is the citation" not in out, out
    text = " ".join((project / "manuscript" / "main.md").read_text(encoding="utf-8").split())
    merged = "the whole drug class (ROR {{lit.background.class_ror}}) [@fictionalClassSignal2019]"
    assert merged in text, text


#: A narrative citation of the example's, and its field's words once Zotero formats it.
NARRATIVE = "reported previously by @fictionalClassSignal2019"
NARRATIVE_SHOWN = "&lt;Do Zotero Refresh: @fictionalClassSignal2019&gt;"


@needs_pandoc
@pytest.mark.parametrize(
    ("edited", "merged", "written"),
    [
        ({}, True, NARRATIVE),
        ({"reported previously by": "reported earlier by"}, True,
         "reported earlier by @fictionalClassSignal2019"),
        ({"Fictional and Fictional </w:t>": "Fictional et al. </w:t>"}, False, NARRATIVE),
        # Round 3: one citation, narrative for its first work and not for its second.
        ({}, True, NARRATIVE + " [p. 3; see also @fictionalHepaticCohort2021]"),
    ],
    ids=["refreshed only", "the prose before it reworded", "the printed name edited",
         "a second work in brackets"],
)  # fmt: skip
def test_a_live_narrative_citation_is_read_with_the_name_before_it(
    project: Path, tmp_path: Path, monkeypatch, capsys, edited: dict, merged: bool, written: str
) -> None:
    """Round 1 of #296: Better BibTeX prints a narrative citation's author as text before its
    field, and the comparison, printing `@key`, had no name there. A document sent back
    refreshed and nothing else read as reworded by "Fictional and Fictional ", and the name
    was the import's to write into the source. The name is read as part of the citation on
    both sides, and one edited in Word is a citation changed."""
    from manuscript_guard.cli import main

    main_md = project / "manuscript" / "main.md"
    text = main_md.read_text(encoding="utf-8")
    narrative = written if written.startswith(NARRATIVE) and written != NARRATIVE else NARRATIVE
    main_md.write_text(
        text.replace("reported previously [@fictionalClassSignal2019]", narrative, 1),
        encoding="utf-8",
    )
    built = _built_live(project, tmp_path, monkeypatch, capsys)
    before = main_md.read_text(encoding="utf-8")
    replacements = {NARRATIVE_SHOWN: "(2019)", **edited}
    returned = edit_docx(built, tmp_path / "back.docx", replacements)
    assert main(["import", str(returned), str(project), "--apply"]) == (0 if merged else 1)
    out = capsys.readouterr().out
    assert ("NOT merged" in out) is not merged, out
    after = main_md.read_text(encoding="utf-8")
    assert "Fictional and Fictional @" not in after
    assert written in " ".join(after.split())
    if written.startswith(NARRATIVE):
        assert after == before


@needs_pandoc
@pytest.mark.parametrize(
    "name",
    ["山田と鈴木 ", "Παπαδάκης και Иванов ", "Müller and Łódź ", "\U00020b9f山 and Smith "],
    ids=["Japanese", "Greek and Cyrillic", "Latin with accents", "beyond the BMP"],
)  # fmt: skip
def test_a_live_narrative_citation_s_name_outside_ascii_is_read_as_printed(
    project: Path, tmp_path: Path, monkeypatch, capsys, name: str
) -> None:
    """Round 3 of #296 hands the names printed before narrative citations to pandoc in
    hexadecimal on the command line, so that it carries them whatever they hold, and tested
    that with Latin names alone (Known gaps F04). A name in Japanese, in Greek and
    Cyrillic, with accents, or with a letter beyond the Basic Multilingual Plane is decoded
    as printed: a document sent back refreshed and nothing else merges with the source left
    as it was, and no name is written into it."""
    from manuscript_guard.cli import main

    main_md = project / "manuscript" / "main.md"
    text = main_md.read_text(encoding="utf-8")
    main_md.write_text(
        text.replace("reported previously [@fictionalClassSignal2019]", NARRATIVE, 1),
        encoding="utf-8",
    )
    built = _built_live(project, tmp_path, monkeypatch, capsys, name)
    before = main_md.read_text(encoding="utf-8")
    returned = edit_docx(built, tmp_path / "back.docx", {NARRATIVE_SHOWN: "(2019)"})
    assert main(["import", str(returned), str(project), "--apply"]) == 0
    out = capsys.readouterr().out
    assert "NOT merged" not in out, out
    assert main_md.read_text(encoding="utf-8") == before
    assert name.strip() not in before


@needs_pandoc
def test_a_live_citation_changed_in_word_is_refused(
    project: Path, tmp_path: Path, monkeypatch, capsys
) -> None:
    """A field that now cites something else, an item added with Zotero's dialog, matches
    nothing the build recorded: it is read by its words, and its paragraph is refused."""
    from manuscript_guard.cli import main

    built = _built_live(project, tmp_path, monkeypatch, capsys)
    another = f"&quot;{CLASS_URI}&quot;,&quot;http://zotero.org/users/1/items/ZZZZ9999&quot;"
    replacements = _refreshed({f"&quot;{CLASS_URI}&quot;": another})
    returned = edit_docx(built, tmp_path / "back.docx", replacements)
    assert main(["import", str(returned), str(project)]) == 1
    out = capsys.readouterr().out
    assert "is the citation [@fictionalClassSignal2019]" in out and "NOT merged" in out, out


@needs_pandoc
def test_a_live_document_without_its_record_says_so(
    project: Path, tmp_path: Path, monkeypatch, capsys
) -> None:
    from manuscript_guard.cli import main

    built = _built_live(project, tmp_path, monkeypatch, capsys)
    returned = edit_docx(built, tmp_path / "back.docx", _refreshed({}))
    shutil.rmtree(project / "build" / "records")
    assert main(["import", str(returned), str(project)]) == 1
    out = capsys.readouterr().out
    assert "the record of what each one cites is not here" in out, out
    assert "is the citation [@fictionalClassSignal2019]" in out


# Item 30: a citation a co-author inserted with their own reference manager. Its words came
# back as prose, merged into the source as text, and G2 then caught the year as a number
# nobody bound.

#: The CSL data of a work, as a reference manager's citation field carries it.
CLASS_ITEM = {"itemData": {"title": "A disproportionality signal for a fictional drug class",
                           "author": [{"family": "Fictional", "given": "Claire"}],
                           "issued": {"date-parts": [[2019]]}}}  # fmt: skip
UNKNOWN_ITEM = {"itemData": {"title": "A study that is not in the library",
                             "author": [{"family": "Other", "given": "Ola"}],
                             "issued": {"date-parts": [[2020]]}}}  # fmt: skip


def _field_runs(code: str, shown: str) -> str:
    from xml.sax.saxutils import escape

    return (
        '<w:r><w:fldChar w:fldCharType="begin"/></w:r>'
        f'<w:r><w:instrText xml:space="preserve">{escape(code)}</w:instrText></w:r>'
        '<w:r><w:fldChar w:fldCharType="separate"/></w:r>'
        f'<w:r><w:t xml:space="preserve">{shown}</w:t></w:r>'
        '<w:r><w:fldChar w:fldCharType="end"/></w:r>'
    )


def _csl_code(item: dict, *, zotero: bool = True) -> str:
    import json

    name = "ZOTERO_ITEM CSL_CITATION" if zotero else "CSL_CITATION"
    citation = {"citationID": "q", "citationItems": [{"id": 9, **item}]}
    return f" ADDIN {name} {json.dumps(citation)} "


def _mendeley_control(item: dict, shown: str) -> str:
    import base64
    import json

    data = base64.b64encode(json.dumps({"citationItems": [item]}).encode()).decode()
    return (
        f'<w:sdt><w:sdtPr><w:tag w:val="MENDELEY_CITATION_v3_{data}"/></w:sdtPr>'
        f'<w:sdtContent><w:r><w:t xml:space="preserve">{shown}</w:t></w:r></w:sdtContent></w:sdt>'
    )


ENDNOTE_CODE = (
    " ADDIN EN.CITE <EndNote><Cite><Author>Other, Ola</Author><Year>2020</Year><RecNum>4"
    "</RecNum><record><titles><title>A study that is not in the library</title></titles>"
    "</record></Cite></EndNote>"
)


def _inserted_after_prose(inserted: str) -> dict[str, str]:
    """A citation put in Word straight after the prose of a cited paragraph."""
    return {PROSE_CITED: f'{PROSE_CITED}</w:t></w:r>{inserted}<w:r><w:t xml:space="preserve">'}


@needs_pandoc
@pytest.mark.parametrize(
    ("inserted", "said"),
    [
        (_field_runs(_csl_code(CLASS_ITEM), " (Fictional and Fictional 2019)"),
         'Fictional 2019, "A disproportionality signal for a fictional drug class" was cited in '
         "Word with a reference manager, whose field the build does not read: cite it in the .md "
         "as [@fictionalClassSignal2019]"),
        (_field_runs(_csl_code(UNKNOWN_ITEM, zotero=False), " [3]"),
         'Other 2020, "A study that is not in the library" was cited in Word with a reference '
         "manager, whose field the build does not read, and is not in references.bib"),
        (_field_runs(ENDNOTE_CODE, " (Other 2020)"),
         'Other 2020, "A study that is not in the library" was cited in Word'),
        (_mendeley_control(CLASS_ITEM, " (Fictional and Fictional 2019)"),
         "as [@fictionalClassSignal2019]"),
        (_field_runs(" ADDIN EN.CITE.DATA ", " (Other 2020)"),
         "a work it does not name was cited in Word"),
    ],
    ids=["zotero", "another manager's CSL field", "en.cite", "a tagged control", "unreadable"],
)  # fmt: skip
def test_a_citation_a_co_author_inserted_is_named_not_merged_as_prose(
    project: Path, tmp_path: Path, capsys, inserted: str, said: str
) -> None:
    from manuscript_guard.cli import main

    assert main(["build", str(project), "--offline"]) == 0
    capsys.readouterr()
    before = (project / "manuscript" / "main.md").read_text(encoding="utf-8")
    returned = edit_docx(
        project / "build" / "manuscript.docx", tmp_path / "back.docx",
        _inserted_after_prose(inserted),
    )  # fmt: skip
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    out = capsys.readouterr().out
    assert said in " ".join(out.split()), out
    assert (project / "manuscript" / "main.md").read_text(encoding="utf-8") == before


@needs_pandoc
@pytest.mark.parametrize(
    ("where", "listed"),
    [
        (">Funding</w:t></w:r>", "+ Funding (Fictional and Fictional 2019)"),
        ("unless stated.</w:t></w:r>", "unless stated. (Fictional and Fictional 2019)"),
        (">426</w:t></w:r>", None),
    ],
    ids=["heading", "caption", "table-cell"],
)
def test_a_citation_inserted_where_nothing_is_compared_is_not_named(
    project: Path, tmp_path: Path, capsys, where: str, listed: str | None
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A citation a co-author inserts with a reference
    manager is named as far as its code names it"): one inserted in a paragraph without an
    identifier, a heading, a caption or a table cell, is not reported as a citation; the
    heading and the caption are listed as changed, and the cell not at all. The other side,
    the same field in a paragraph that carries one, is named (the test above)."""
    from manuscript_guard.cli import main

    assert main(["build", str(project), "--offline"]) == 0
    capsys.readouterr()
    before = (project / "manuscript" / "main.md").read_text(encoding="utf-8")
    field = _field_runs(_csl_code(CLASS_ITEM), " (Fictional and Fictional 2019)")
    returned = edit_docx(
        project / "build" / "manuscript.docx", tmp_path / "back.docx", {where: where + field}
    )
    assert where + field in _docx_part(returned, "word/document.xml"), "the field was not inserted"
    code = main(["import", str(returned), str(project), "--apply"])
    out = capsys.readouterr().out
    assert "was cited in Word" not in out and "fictionalClassSignal2019" not in out, out
    if listed is None:
        assert code == 0 and "nothing came back" in out, out
    else:
        assert code == 1 and listed in out, out
    assert (project / "manuscript" / "main.md").read_text(encoding="utf-8") == before


@needs_pandoc
def test_a_citation_inserted_in_a_paragraph_not_compared_stops_nothing(
    project: Path, tmp_path: Path, capsys
) -> None:
    """Round 1 of #298: a paragraph changed in the source since the build is not compared,
    and a citation inserted in it was refused under a name with no file, a traceback."""
    from manuscript_guard.cli import main

    assert main(["build", str(project), "--offline"]) == 0
    capsys.readouterr()
    main_md = project / "manuscript" / "main.md"
    main_md.write_text(
        main_md.read_text(encoding="utf-8").replace("drug class as a whole", "class as a whole"),
        encoding="utf-8",
    )
    inserted = _field_runs(_csl_code(UNKNOWN_ITEM), " (Other 2020)")
    returned = edit_docx(
        project / "build" / "manuscript.docx", tmp_path / "back.docx",
        _inserted_after_prose(inserted),
    )  # fmt: skip
    assert main(["import", str(returned), str(project), "--force"]) in (0, 1)
    assert "Traceback" not in capsys.readouterr().err


@needs_pandoc
def test_a_citation_inserted_in_a_paragraph_whose_identifier_moved_on_is_named(
    project: Path, tmp_path: Path, capsys
) -> None:
    """Round 2 of #298: a paragraph added above since the build moves each identifier below
    it on, and the import follows them; read under its name twice over, a citation inserted
    in a followed paragraph was not named, and the rewording merged its words as prose."""
    from manuscript_guard.cli import main

    assert main(["build", str(project), "--offline"]) == 0
    capsys.readouterr()
    main_md = project / "manuscript" / "main.md"
    text = main_md.read_text(encoding="utf-8")
    heading = text.index("\n# ") + 1
    added = text[:heading] + "A paragraph added since the build.\n\n" + text[heading:]
    main_md.write_text(added, encoding="utf-8")
    inserted = _field_runs(_csl_code(UNKNOWN_ITEM), " (Other 2020)")
    returned = edit_docx(
        project / "build" / "manuscript.docx", tmp_path / "back.docx",
        _inserted_after_prose(inserted),
    )  # fmt: skip
    code = main(["import", str(returned), str(project), "--force", "--apply"])
    out = " ".join(capsys.readouterr().out.split())
    assert "(Other 2020)" not in main_md.read_text(encoding="utf-8"), out
    assert code == 1 and 'Other 2020, "A study that is not in the library"' in out, out


@needs_pandoc
def test_a_new_citation_in_a_live_document_is_named_not_merged(
    project: Path, tmp_path: Path, monkeypatch, capsys
) -> None:
    """Beside the build's own fields, which the record knows, one the co-author added with
    Zotero is a citation the source does not have."""
    from manuscript_guard.cli import main

    built = _built_live(project, tmp_path, monkeypatch, capsys)
    before = (project / "manuscript" / "main.md").read_text(encoding="utf-8")
    inserted = _field_runs(_csl_code(UNKNOWN_ITEM), " (Other 2020)")
    returned = edit_docx(built, tmp_path / "back.docx", _inserted_after_prose(inserted))
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    said = capsys.readouterr().out
    out = " ".join(said.split())
    assert 'Other 2020, "A study that is not in the library" was cited in Word' in out, out
    # The reason names the work inserted, not the citation the paragraph already had, which
    # the lines above it show, as sent and as returned, beside the change.
    (reason,) = [line for line in said.splitlines() if "was cited in Word" in line]
    assert "[@fictionalClassSignal2019]" not in reason, said
    assert (project / "manuscript" / "main.md").read_text(encoding="utf-8") == before


@needs_pandoc
def test_an_emoji_inserted_in_word_merges(project: Path, tmp_path: Path) -> None:
    """Written as text only in the fallback, which is not read, the emoji was nothing:
    "nothing came back", and the co-author's edit was dropped without a word."""
    from manuscript_guard.cli import main

    assert main(["build", str(project), "--offline"]) == 0
    returned = edit_docx(
        project / "build" / "manuscript.docx",
        tmp_path / "back.docx",
        {"no funding.</w:t>": f"no funding</w:t></w:r>{word_emoji()}<w:r><w:t>.</w:t>"},
    )
    assert main(["import", str(returned), str(project), "--apply"]) == 0
    text = (project / "manuscript" / "main.md").read_text(encoding="utf-8")
    assert f"This work received no funding{EMOJI}." in text


@needs_pandoc
def test_an_emoji_word_saves_as_a_choice_is_no_edit(project: Path, tmp_path: Path) -> None:
    """An emoji in the source that came back in Word's own form read as deleted, and
    `--apply` took it out of the source, reporting a reworded paragraph."""
    from manuscript_guard.cli import main

    main_md = project / "manuscript" / "main.md"
    source = main_md.read_text(encoding="utf-8").replace("no funding.", f"no funding{EMOJI}.")
    main_md.write_text(source, encoding="utf-8")
    assert main(["build", str(project), "--offline"]) == 0
    returned = edit_docx(
        project / "build" / "manuscript.docx",
        tmp_path / "back.docx",
        {f"no funding{EMOJI}.</w:t>": f"no funding</w:t></w:r>{word_emoji()}<w:r><w:t>.</w:t>"},
    )
    with zipfile.ZipFile(returned) as archive:
        # Unchanged source is also what an edit that never landed leaves.
        assert "symEx" in archive.read("word/document.xml").decode("utf-8")
    assert main(["import", str(returned), str(project), "--apply"]) == 0
    assert main_md.read_text(encoding="utf-8") == source


def _behind_a_choice(choice: str, fallback: str) -> str:
    """A run of AlternateContent: `choice` under a choice requiring `w99`, `fallback` under
    its fallback."""
    mc = 'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'
    return (
        f'<w:r><mc:AlternateContent {mc}><mc:Choice Requires="w99">{choice}</mc:Choice>'
        f"<mc:Fallback>{fallback}</mc:Fallback></mc:AlternateContent></w:r>"
    )


@needs_pandoc
def test_source_text_word_writes_only_in_a_fallback_is_deleted_by_apply(
    project: Path, tmp_path: Path
) -> None:
    """A known gap (DESIGN.md, Known gaps, "The audit and the import read every `mc:Choice`
    and no `mc:Fallback`"): a word of the source that comes back only in a fallback, behind
    a choice the readers do not know, goes unread, and `--apply` deletes it from the source.
    Behind a choice they know, the emoji's, nothing is lost (the test above)."""
    from manuscript_guard.cli import main

    main_md = project / "manuscript" / "main.md"
    assert main(["build", str(project), "--offline"]) == 0
    unknown = _behind_a_choice('<w99:mark xmlns:w99="urn:example"/>', "<w:t>funding</w:t>")
    returned = edit_docx(
        project / "build" / "manuscript.docx",
        tmp_path / "back.docx",
        {"no funding.</w:t>": f"no </w:t></w:r>{unknown}<w:r><w:t>.</w:t>"},
    )
    source = main_md.read_text(encoding="utf-8")
    assert main(["import", str(returned), str(project), "--apply"]) == 0
    assert main_md.read_text(encoding="utf-8") == source.replace(
        "This work received no funding.", "This work received no ."
    )


def _funding(inserted: str) -> dict[str, str]:
    """"no funding." with `inserted` runs typed before the full stop."""
    return {"no funding.</w:t>": f"no funding </w:t></w:r>{inserted}<w:r><w:t>.</w:t>"}


@needs_pandoc
@pytest.mark.parametrize(
    ("inserted", "merged"),
    [
        (
            '<w:r><w:sym w:font="Symbol" w:char="F0B1"/></w:r>',
            f"This work received no funding {chr(0xB1)}.",
        ),
        (
            '<w:r><w:rPr><w:rFonts w:ascii="Symbol" w:hAnsi="Symbol"/></w:rPr><w:t>m</w:t></w:r>'
            "<w:r><w:t>g</w:t></w:r>",
            f"This work received no funding {chr(0x03BC)}g.",
        ),
    ],
    ids=["symbol-plus-minus", "typed-mu"],
)
def test_a_symbol_font_character_inserted_in_word_merges_as_what_word_shows(
    project: Path, tmp_path: Path, inserted: str, merged: str
) -> None:
    """Read as nothing, an inserted ± was dropped and the rest of the edit merged without
    it, and a μ typed in the Symbol font read as the `m` it is stored as: "5 μg" merged into
    the source as "5 mg"."""
    from manuscript_guard.cli import main

    assert main(["build", str(project), "--offline"]) == 0
    returned = edit_docx(
        project / "build" / "manuscript.docx", tmp_path / "back.docx", _funding(inserted)
    )
    assert main(["import", str(returned), str(project), "--apply"]) == 0
    assert merged in (project / "manuscript" / "main.md").read_text(encoding="utf-8")


@needs_pandoc
def test_a_second_private_use_character_of_a_code_in_the_source_is_refused(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Counted once for each kind, a second U+F06D beside one the source held matched the
    document as sent, and `--apply` wrote it into the source."""
    from manuscript_guard.cli import main

    main_md = project / "manuscript" / "main.md"
    pua = chr(0xF06D)
    source = main_md.read_text(encoding="utf-8").replace("no funding.", f"no funding ({pua}).")
    main_md.write_text(source, encoding="utf-8")
    assert main(["build", str(project), "--offline"]) == 0
    # In the body font, so the second is the same kind as the first, only more of it.
    added = f" and </w:t></w:r>{in_font(pua, 'Times New Roman')}<w:r><w:t>."
    returned = _edit_part(
        project / "build" / "manuscript.docx",
        tmp_path / "back.docx",
        "word/document.xml",
        f"no funding ({pua}).",
        f"no funding ({pua}){added}",
    )
    capsys.readouterr()
    main(["import", str(returned), str(project), "--apply"])
    assert main_md.read_text(encoding="utf-8") == source
    assert "private-use character F06D" in capsys.readouterr().out


@needs_pandoc
@pytest.mark.parametrize("edit", ["elsewhere", "font-only"])
def test_a_private_use_character_in_the_source_is_kept(
    project: Path, tmp_path: Path, edit: str
) -> None:
    """Text pasted from an old document can hold a symbol font's private-use character.
    Dropped from both copies, it put every paragraph holding one beyond merging - "could not
    be lined up with its own source" - and named after the font it resolved to, a co-author
    who only changed the body font had it refused as their own insertion."""
    from manuscript_guard.cli import main

    main_md = project / "manuscript" / "main.md"
    source = main_md.read_text(encoding="utf-8")
    source = source.replace("no funding.", f"no funding ({chr(0xF06D)}).")
    main_md.write_text(source, encoding="utf-8")
    assert main(["build", str(project), "--offline"]) == 0
    built = project / "build" / "manuscript.docx"
    if edit == "elsewhere":
        was, now = "received no funding", "received no external funding"
        returned = _edit_part(built, tmp_path / "back.docx", "word/document.xml", was, now)
        expected = source.replace(was, now)
    else:
        normal = '<w:name w:val="Normal" />'
        times = '<w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman"/>'
        now = f"{normal}<w:rPr>{times}</w:rPr>"
        returned = _edit_part(built, tmp_path / "back.docx", "word/styles.xml", normal, now)
        expected = source
    assert main(["import", str(returned), str(project), "--apply"]) == 0
    assert main_md.read_text(encoding="utf-8") == expected


def _edit_part(document: Path, target: Path, part: str, was: str, now: str) -> Path:
    """A copy of `document` with `was` replaced once in `part`, which must hold it."""
    with zipfile.ZipFile(document) as zin, zipfile.ZipFile(target, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == part:
                text = data.decode("utf-8")
                assert was in text, (part, was)
                data = text.replace(was, now, 1).encode("utf-8")
            zout.writestr(item, data)
    return target


@needs_pandoc
def test_a_symbol_font_minus_before_a_number_is_refused_and_named(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A Symbol-font minus read as nothing left the bound estimate as it was: "nothing came
    back", and a sign the co-author put on it was dropped without a word."""
    from manuscript_guard.cli import main

    assert main(["build", str(project), "--offline"]) == 0
    minus = '<w:r><w:sym w:font="Symbol" w:char="F02D"/></w:r>'
    returned = edit_docx(
        project / "build" / "manuscript.docx",
        tmp_path / "back.docx",
        {"ratio was 3.84</w:t>": f"ratio was </w:t></w:r>{minus}<w:r><w:t>3.84</w:t>"},
    )
    source = (project / "manuscript" / "main.md").read_text(encoding="utf-8")
    capsys.readouterr()
    main(["import", str(returned), str(project), "--apply"])
    assert (project / "manuscript" / "main.md").read_text(encoding="utf-8") == source
    out = capsys.readouterr().out
    assert "'3.84' comes from results.ror.point" in out, out


@needs_pandoc
@pytest.mark.parametrize(
    "smiley",
    [
        '<w:r><w:sym w:font="Wingdings" w:char="F04A"/></w:r>',
        '<w:r><w:rPr><w:rFonts w:ascii="Wingdings" w:hAnsi="Wingdings"/></w:rPr><w:t>J</w:t></w:r>',
    ],
    ids=["inserted", "typed"],
)
def test_a_symbol_with_no_text_is_refused_and_named(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], smiley: str
) -> None:
    """A Wingdings glyph read as nothing merged the rest of the edit without it: "no
    funding ." went into the source. Typed in Wingdings, it is the letter J, which Word
    draws as the smiley: read as written, "no funding J." went in."""
    from manuscript_guard.cli import main

    assert main(["build", str(project), "--offline"]) == 0
    returned = edit_docx(
        project / "build" / "manuscript.docx", tmp_path / "back.docx", _funding(smiley)
    )
    source = (project / "manuscript" / "main.md").read_text(encoding="utf-8")
    capsys.readouterr()
    main(["import", str(returned), str(project), "--apply"])
    assert (project / "manuscript" / "main.md").read_text(encoding="utf-8") == source
    out = capsys.readouterr().out
    assert "Wingdings character F04A" in out, out


@needs_pandoc
def test_a_symbol_typed_into_a_heading_is_still_reported(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A heading has no identifier, so a change to it is only listed. Read as no text, a
    smiley typed in Wingdings left the heading reading as it was sent, and import said the
    document matched the manuscript, where main had listed "Funding J"."""
    from manuscript_guard.cli import main

    assert main(["build", str(project), "--offline"]) == 0
    heading = '<w:t xml:space="preserve">Funding</w:t></w:r>'
    fonts = '<w:rFonts w:ascii="Wingdings" w:hAnsi="Wingdings"/>'
    typed = f"<w:r><w:rPr>{fonts}</w:rPr><w:t>J</w:t></w:r>"
    returned = _edit_part(
        project / "build" / "manuscript.docx",
        tmp_path / "back.docx",
        "word/document.xml",
        heading,
        f'<w:t xml:space="preserve">Funding </w:t></w:r>{typed}',
    )
    capsys.readouterr()
    assert main(["import", str(returned), str(project)]) == 1
    out = capsys.readouterr().out
    assert "Funding [Wingdings character F04A]" in out, out


@needs_pandoc
def test_a_document_built_from_older_source_is_refused(project: Path, tmp_path: Path) -> None:
    """Merging edits made against text that has since changed is how a correction lands on
    the wrong sentence."""
    from manuscript_guard.cli import main

    assert main(["build", str(project), "--offline"]) == 0
    returned = shutil.copy(project / "build" / "manuscript.docx", tmp_path / "old.docx")

    path = project / "manuscript" / "main.md"
    path.write_text(path.read_text(encoding="utf-8") + "\n\nA later paragraph.\n", encoding="utf-8")

    assert main(["import", str(returned), str(project)]) == 1


def test_an_unstamped_document_is_refused(project: Path, tmp_path: Path) -> None:
    """Only a document this tool built can be imported: nothing else records which text the
    edits were made against."""
    from manuscript_guard.cli import main

    plain = tmp_path / "stranger.docx"
    with zipfile.ZipFile(plain, "w") as archive:
        archive.writestr("word/document.xml", "<w:document/>")
    assert main(["import", str(plain), str(project)]) == 1


# ---------------------------------------------------------------- what an identifier named


def with_record(document: Path, change) -> Path:
    """The document with its record of paragraphs rewritten: `change` takes the property
    elements holding it, as one string, and returns their replacement."""
    scratch = document.with_suffix(".p.docx")
    with zipfile.ZipFile(document) as zin, zipfile.ZipFile(scratch, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "docProps/custom.xml":
                xml = data.decode("utf-8")
                ours = re.compile(
                    r'<property\b[^>]*name="manuscript-guard-paragraphs-\d+"[^>]*>.*?</property>',
                    re.DOTALL,
                )
                found = "".join(ours.findall(xml))
                xml = ours.sub("", xml)
                xml = xml.replace("</Properties>", change(found) + "</Properties>")
                data = xml.encode("utf-8")
            zout.writestr(item, data)
    scratch.replace(document)
    return document


def unrecorded(document: Path) -> Path:
    """The document as a release from before paragraphs were recorded built it."""
    return with_record(document, lambda found: "")


FUNDING = {"This work received no funding.": "This work received no external funding."}


@needs_pandoc
def test_a_built_document_records_what_each_identifier_names(project: Path) -> None:
    """Its own paragraphs, in its order, and not the supplement's; split over properties
    short enough that Word does not cut them when it saves."""
    import hashlib

    from manuscript_guard.cli import main
    from manuscript_guard.contracts import load_project
    from manuscript_guard.roundtrip import paragraph_order, paragraphs_of, tagged_paragraphs

    assert main(["build", str(project), "--offline"]) == 0
    document = project / "build" / "manuscript.docx"
    known = tagged_paragraphs(load_project(project)[0])
    recorded = paragraphs_of(document)
    assert list(recorded) == [name for name in paragraph_order(document) if name in known]
    assert len(recorded) < len(known), "the supplement's paragraphs are in its own document"
    assert all(
        value.partition(".")[0] == hashlib.sha256(known[name][1].encode()).hexdigest()[:8]
        for name, value in recorded.items()
    )
    xml = zipfile.ZipFile(document).read("docProps/custom.xml").decode("utf-8")
    values = re.findall(r'name="manuscript-guard-paragraphs-\d+"[^>]*><vt:lpwstr>([^<]*)<', xml)
    assert len(values) > 1 and all(len(value) < 255 for value in values)


def test_a_record_holds_the_blocks_beside_each_paragraph() -> None:
    """The third hash holds the blocks without an identifier around a paragraph, up to the
    paragraphs on either side: a heading written straight above it, which shares its block,
    one past a comment Word does not show, and one opening the next file of the document. A
    change to any of them shows; a paragraph reworded beside it does not, as no heading can
    have stood there."""
    from manuscript_guard.roundtrip import _beside_changed, _beside_of, _recorded_as, _walk

    def record(main: str, results: str) -> dict[str, str]:
        sources = [(Path("main.md"), "main.md", main), (Path("r.md"), "results.md", results)]
        around = _beside_of(sources)
        return {
            name: _recorded_as(text, before, around[name])
            for _path, relative, raw in sources
            for name, text, _start, before in _walk(raw, relative)
        }

    main = "# Intro\n\nAlpha.\n\n## Methods\nPapa.\n\n<!-- note -->\n\n## Data\n\nRomeo.\n"
    results = "# Results\n\nBravo.\n"
    then = record(main, results)
    named = {text: name for name, text, _start, _before in _walk(main, "main.md")}
    papa, romeo = named["Papa."], named["Romeo."]
    assert all(value.count(".") == 2 for value in then.values())
    for changed, name in (
        ((main.replace("## Methods\n", ""), results), papa),
        ((main.replace("## Methods", "## Study design"), results), papa),
        ((main.replace("## Data", "## Sources"), results), papa),
        ((main, results.replace("# Results\n\n", "")), romeo),
    ):
        now = record(*changed)
        assert now[name].partition(".")[0] == then[name].partition(".")[0], changed
        assert name in _beside_changed(then, now, frozenset({name})), changed
    for changed in (
        (main.replace("Alpha.", "Alpha, reworded."), results),
        (main.replace("Romeo.", "Romeo, reworded."), results),
    ):
        assert not _beside_changed(then, record(*changed), frozenset({papa})), changed


def test_a_record_without_the_blocks_beside_is_still_read(tmp_path: Path) -> None:
    """Documents built before the record held the blocks beside each paragraph are read as
    they were: trusted by text and block before, and nothing is said of what is beside."""
    from manuscript_guard.roundtrip import _beside_changed, _trusted, paragraphs_of

    document = tmp_path / "d.docx"
    with zipfile.ZipFile(document, "w") as archive:
        archive.writestr("word/document.xml", "<w:document/>")
        archive.writestr("[Content_Types].xml", "<Types></Types>")
        archive.writestr("_rels/.rels", "<Relationships></Relationships>")
    stamp_into(document, "a" * 64, {"mg-p-main-2": "0123abcd.456789"})
    recorded = paragraphs_of(document)
    assert recorded == {"mg-p-main-2": "0123abcd.456789"}
    now = {"mg-p-main-2": "0123abcd.456789.fedcba"}
    trusted = _trusted(recorded, now)
    assert trusted == {"mg-p-main-2"}
    assert not _beside_changed(recorded, now, trusted)


def test_a_restamp_replaces_the_record_rather_than_adding_to_it(tmp_path: Path) -> None:
    from manuscript_guard.roundtrip import paragraphs_of

    document = tmp_path / "d.docx"
    with zipfile.ZipFile(document, "w") as archive:
        archive.writestr("word/document.xml", "<w:document/>")
        archive.writestr("[Content_Types].xml", "<Types></Types>")
        archive.writestr("_rels/.rels", "<Relationships></Relationships>")
    many = {f"mg-p-main-{2 * i}": f"{i:08x}.abcdef" for i in range(60)}
    stamp_into(document, "a" * 64, many)
    stamp_into(document, "b" * 64, {"mg-p-main-2": "0123abcd.456789"})
    assert set(paragraphs_of(document)) == {"mg-p-main-2"}
    assert stamp_of(document) == "b" * 64


@needs_pandoc
def test_an_edit_is_not_merged_where_the_identifier_now_names_other_text(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Whatever made an identifier name other text, a source edited since the build or a
    release that numbers paragraphs by other rules, the edit made under it belongs to a
    paragraph that is not there now. It is named and left, even with --force."""
    from manuscript_guard.cli import main

    assert main(["build", str(project), "--offline"]) == 0
    returned = edit_docx(project / "build" / "manuscript.docx", tmp_path / "back.docx", FUNDING)
    funding = next(n for n, text in _texts(project).items() if text.startswith("This work"))
    index = funding.rpartition("-")[2]
    ours, _, before = _recorded(returned)[funding].partition(".")
    # The record says the funding identifier named some other text at the build.
    with_record(
        returned,
        lambda found: re.sub(
            rf"(?<=[:,]){index}\.{ours}\.{before}(?=[,<])", f"{index}.00000000.{before}", found
        ),
    )
    source = (project / "manuscript" / "main.md").read_text(encoding="utf-8")

    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply", "--force"]) == 1
    assert (project / "manuscript" / "main.md").read_text(encoding="utf-8") == source
    assert "were not compared" in capsys.readouterr().out


def _recorded(document: Path) -> dict[str, str]:
    from manuscript_guard.roundtrip import paragraphs_of

    return paragraphs_of(document) or {}


def _texts(project: Path) -> dict[str, str]:
    from manuscript_guard.contracts import load_project
    from manuscript_guard.roundtrip import tagged_paragraphs

    known = tagged_paragraphs(load_project(project)[0])
    return {name: text for name, (_path, text, _start) in known.items()}


@needs_pandoc
def test_a_paragraph_tagged_now_and_not_at_the_build_is_not_reported_deleted(
    project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A release that tags more kinds of block gives the source identifiers the document
    never carried. Walked as the manuscript's paragraphs, each read as deleted in Word, and
    the author was told to delete it from the source."""
    from manuscript_guard import roundtrip
    from manuscript_guard.cli import main

    assert main(["build", str(project), "--offline"]) == 0
    returned = project / "build" / "manuscript.docx"
    # From now on a paragraph that is only a table or a figure is tagged; at the build it
    # was not.
    was = roundtrip._untagged
    monkeypatch.setattr(
        roundtrip,
        "_untagged",
        lambda text: was(text) and not re.fullmatch(r"\{\{(?:table|figure)\.[^}]*\}\}", text),
    )
    capsys.readouterr()
    main(["import", str(returned), str(project)])
    assert "deleted in Word" not in capsys.readouterr().out


@needs_pandoc
def test_an_unrecorded_document_whose_numbering_did_not_change_still_imports(
    project: Path, tmp_path: Path
) -> None:
    """A document built before paragraphs were recorded carries no record. Its source
    reading the same under the old rules as the new is the ordinary case, and it merges as
    it did."""
    from manuscript_guard.cli import main

    assert main(["build", str(project), "--offline"]) == 0
    returned = edit_docx(project / "build" / "manuscript.docx", tmp_path / "back.docx", FUNDING)
    unrecorded(returned)
    assert main(["import", str(returned), str(project), "--apply"]) == 0
    assert "no external funding" in (project / "manuscript" / "main.md").read_text(
        encoding="utf-8"
    )


@needs_pandoc
def test_an_unrecorded_document_built_from_other_text_is_refused_even_with_force(
    project: Path, tmp_path: Path
) -> None:
    """Whether an unrecorded document was numbered as its source is now can only be asked
    of the text it was built from. Asked of the source as edited since, a forced import
    wrote four paragraphs' text over their neighbours; the plan shows what an edit becomes
    and not what it replaces, so checking every hunk could not have caught it."""
    from manuscript_guard.cli import main

    assert main(["build", str(project), "--offline"]) == 0
    returned = edit_docx(project / "build" / "manuscript.docx", tmp_path / "back.docx", FUNDING)
    unrecorded(returned)
    path = project / "manuscript" / "main.md"
    path.write_text(path.read_text(encoding="utf-8") + "\n\nA later paragraph.\n", "utf-8")
    source = path.read_text(encoding="utf-8")

    assert main(["import", str(returned), str(project), "--apply", "--force"]) == 1
    assert path.read_text(encoding="utf-8") == source
    assert main(["respond", str(project), "--open", "--from", str(returned), "--force"]) == 1


@needs_pandoc
def test_a_paragraph_whose_identifier_the_manuscript_no_longer_gives_is_named(
    project: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A release that tags fewer kinds of block leaves the document carrying an identifier
    the manuscript no longer gives. The import walks the manuscript's identifiers, so one
    of these was skipped without a word: an edit in it went nowhere, the import said nothing
    came back, and it exited 0."""
    from manuscript_guard import roundtrip
    from manuscript_guard.cli import main

    assert main(["build", str(project), "--offline"]) == 0
    returned = edit_docx(project / "build" / "manuscript.docx", tmp_path / "back.docx", FUNDING)
    was = roundtrip._untagged
    monkeypatch.setattr(
        roundtrip, "_untagged", lambda text: was(text) or text.startswith("This work received")
    )
    capsys.readouterr()
    assert main(["import", str(returned), str(project)]) == 1
    out = capsys.readouterr().out
    assert "were not compared" in out
    assert "nothing came back" not in out


@needs_pandoc
def test_an_unrecorded_document_is_judged_by_the_files_it_carries(
    project: Path, tmp_path: Path
) -> None:
    """An identifier names its file. A supplement whose front matter is read differently now
    says nothing about the numbering of the main text's document, and refusing it for that
    blocked every unrecorded main document in a project with such a supplement."""
    from manuscript_guard.cli import main

    supplement = project / "manuscript" / "supplementary" / "S1_code_lists.md"
    supplement.write_text(
        "---\ntitle: S1\n...\n\n" + supplement.read_text(encoding="utf-8"), "utf-8"
    )
    assert main(["build", str(project), "--offline"]) == 0
    returned = edit_docx(project / "build" / "manuscript.docx", tmp_path / "back.docx", FUNDING)
    unrecorded(returned)
    assert main(["import", str(returned), str(project), "--apply"]) == 0
    assert "no external funding" in (project / "manuscript" / "main.md").read_text(
        encoding="utf-8"
    )


@needs_pandoc
def test_a_comment_on_a_paragraph_whose_identifier_moved_opens_no_anchor(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Anchored to whatever paragraph sits there now, the point's revision was checked
    against the wrong one, and a paragraph nobody revised could pass."""
    import yaml
    from test_seed_revision import commented

    from manuscript_guard.cli import main

    assert main(["build", str(project), "--offline"]) == 0
    returned = commented(
        project / "build" / "manuscript.docx", tmp_path / "back.docx", [("Reviewer 2", "Why?")]
    )
    # Every identifier the record covers now names other text.
    with_record(returned, lambda found: re.sub(r"\.[0-9a-f]{8}", ".00000000", found))
    capsys.readouterr()
    assert main(["respond", str(project), "--open", "--from", str(returned)]) == 0
    document = yaml.safe_load((project / "revision" / "round-1.yaml").read_text(encoding="utf-8"))
    assert not any(p.get("where") for r in document["reviewers"] for p in r["points"])
    assert "recorded without one" in capsys.readouterr().out


def _without_paragraph(document: Path, target: Path, identifier: str) -> Path:
    """The document with the Word paragraph carrying `identifier` deleted outright."""
    with zipfile.ZipFile(document) as zin, zipfile.ZipFile(target, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "word/document.xml":
                xml = data.decode("utf-8")
                gone = next(
                    p
                    for p in re.findall(r"<w:p\b.*?</w:p>", xml, re.DOTALL)
                    if f'w:name="{identifier}"' in p
                )
                data = xml.replace(gone, "", 1).encode("utf-8")
            zout.writestr(item, data)
    return target


@needs_pandoc
def test_a_paragraph_the_source_changed_and_word_deleted_is_named(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Only the identifiers that came back were asked about, so a paragraph whose identifier
    was no longer trusted, deleted in Word, left no trace: `import --force` said nothing came
    back and exited 0. Main reports the deletion."""
    from manuscript_guard.cli import main

    assert main(["build", str(project), "--offline"]) == 0
    whether = next(n for n, text in _texts(project).items() if text.startswith("This analysis"))
    returned = _without_paragraph(
        project / "build" / "manuscript.docx", tmp_path / "back.docx", whether
    )
    path = project / "manuscript" / "main.md"
    path.write_text(
        path.read_text(encoding="utf-8").replace("asks whether", "asks again whether", 1),
        encoding="utf-8",
    )

    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply", "--force"]) == 1
    out = capsys.readouterr().out
    assert whether in out
    assert "nothing came back" not in out


@needs_pandoc
def test_an_empty_paragraph_under_an_identifier_no_longer_given_is_not_reported(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Releases before 0.2.45 put an identifier in front of an HTML comment standing alone,
    and the document carried an empty paragraph under it. Returned untouched, such a document
    had it named as not compared, and the import exited 1."""
    from manuscript_guard.cli import main

    assert main(["build", str(project), "--offline"]) == 0
    slug = next(iter(_texts(project))).removeprefix("mg-p-").rpartition("-")[0]
    empty = (
        f'<w:p><w:bookmarkStart w:id="990" w:name="mg-p-{slug}-999"/>'
        f'<w:bookmarkEnd w:id="990"/></w:p>'
    )
    returned = tmp_path / "back.docx"
    with zipfile.ZipFile(project / "build" / "manuscript.docx") as zin, zipfile.ZipFile(
        returned, "w"
    ) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "word/document.xml":
                xml = data.decode("utf-8")
                at = xml.index("</w:p>") + len("</w:p>")
                data = (xml[:at] + empty + xml[at:]).encode("utf-8")
            zout.writestr(item, data)
    unrecorded(returned)

    capsys.readouterr()
    assert main(["import", str(returned), str(project)]) == 0
    assert "nothing came back" in capsys.readouterr().out


#: A paragraph that is only a value, which releases before 0.2.49 gave no identifier.
LONE_VALUE = "{{results.ror.point}}"


def _with_lone_value(project: Path) -> None:
    path = project / "manuscript" / "main.md"
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            "# Methods\n", f"{LONE_VALUE}\n\n# Methods\n", 1
        ),
        encoding="utf-8",
    )


@needs_pandoc
def test_a_value_paragraph_an_unrecorded_document_never_carried_is_not_reported_deleted(
    project: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """0.2.49 gave a paragraph that is only a value an identifier. A document built before
    then never carried it, and returned untouched had it reported deleted in Word."""
    from manuscript_guard import roundtrip
    from manuscript_guard.cli import main

    _with_lone_value(project)
    was = roundtrip._untagged
    with monkeypatch.context() as patched:
        patched.setattr(
            roundtrip,
            "_untagged",
            lambda block: was(block) or re.fullmatch(r"\{\{[^}]*\}\}", block.strip()) is not None,
        )
        assert main(["build", str(project), "--offline"]) == 0
    returned = unrecorded(project / "build" / "manuscript.docx")

    capsys.readouterr()
    main(["import", str(returned), str(project)])
    assert "deleted in Word" not in capsys.readouterr().out


@needs_pandoc
def test_a_value_paragraph_deleted_in_an_unrecorded_document_is_still_named(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Built by 0.2.49, an unrecorded document did carry it, and a co-author could delete
    it. Not knowing which release built it, the import cannot drop the report."""
    from manuscript_guard.cli import main

    _with_lone_value(project)
    assert main(["build", str(project), "--offline"]) == 0
    value = next(n for n, text in _texts(project).items() if text == LONE_VALUE)
    returned = _without_paragraph(
        project / "build" / "manuscript.docx", tmp_path / "back.docx", value
    )
    unrecorded(returned)

    capsys.readouterr()
    assert main(["import", str(returned), str(project)]) == 1
    assert "nothing came back" not in capsys.readouterr().out


@needs_pandoc
def test_an_old_supplement_does_not_lack_the_papers_value_paragraph(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The supplement is imported on its own, and a value paragraph of the paper was never
    meant to be in it: asked about everywhere, an untouched supplement from before the
    record named the paper's value paragraph as not in it, and the import exited 1."""
    from manuscript_guard.cli import main

    _with_lone_value(project)
    assert main(["build", str(project), "--offline"]) == 0
    returned = tmp_path / "supplementary.docx"
    shutil.copy(project / "build" / "supplementary.docx", returned)
    unrecorded(returned)

    capsys.readouterr()
    assert main(["import", str(returned), str(project)]) == 0
    assert "only a value" not in capsys.readouterr().out


@needs_pandoc
def test_a_comment_on_a_value_paragraph_an_unrecorded_document_carries_keeps_its_anchor(
    project: Path, tmp_path: Path
) -> None:
    """`import` compares a paragraph that is only a value when the document carries it;
    `respond --open` dropped the anchor of a comment on one, saying its identifier no longer
    named the text commented on."""
    import yaml
    from test_seed_revision import commented

    from manuscript_guard.cli import main

    path = project / "manuscript" / "main.md"
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            "# Abstract\n\n", f"# Abstract\n\n{LONE_VALUE}\n\n", 1
        ),
        encoding="utf-8",
    )
    assert main(["build", str(project), "--offline"]) == 0
    value = next(n for n, text in _texts(project).items() if text == LONE_VALUE)
    returned = commented(
        project / "build" / "manuscript.docx", tmp_path / "back.docx", [("Reviewer 2", "Why?")]
    )
    unrecorded(returned)

    assert main(["respond", str(project), "--open", "--from", str(returned)]) == 0
    document = yaml.safe_load((project / "revision" / "round-1.yaml").read_text(encoding="utf-8"))
    assert [p.get("where") for r in document["reviewers"] for p in r["points"]] == [value]


# ------------------------------------------------ a paragraph whose identifier shifted


def _follow(
    then: str | dict[str, str],
    now: str | dict[str, str],
    *,
    beside: bool = True,
    supplement: bool = False,
) -> tuple[dict[str, str], dict[str, str]]:
    """Which identifier each paragraph of the document built from `then` is followed to in
    the source `now`, and each one's text at the build. A source is one file of the main
    text, or several as {path: text}. Without `beside`, the record is as releases before the
    blocks beside each paragraph were hashed wrote it. The document is the main text's, or
    with `supplement` the supplement's."""
    from manuscript_guard.roundtrip import (
        _beside_of,
        _followed,
        _printed,
        _recorded_as,
        _trusted,
        _walk,
    )

    def read(files: str | dict[str, str], beside: bool = True):
        files = files if isinstance(files, dict) else {"main.md": files}
        sources = [(Path(relative), relative, raw) for relative, raw in files.items()]
        around = _beside_of(sources)
        record, texts = {}, {}
        for _path, relative, raw in sources:
            for name, text, _start, before in _walk(raw, relative):
                record[name] = _recorded_as(text, before, around[name] if beside else None)
                texts[name] = text
        return record, texts, [names for names, _runs in _printed(sources)]

    record, texts, printed = read(then, beside)
    # The document records its own paragraphs, in the order it prints them.
    recorded = {name: record[name] for name in printed[1 if supplement else 0]}
    current, now_texts, now_printed = read(now)
    followed = _followed(recorded, current, now_printed, _trusted(recorded, current))
    for old, new in followed.items():
        assert old != new and texts[old] == now_texts[new], (old, new)
    return followed, texts


def _followed_texts(then: str | dict[str, str], now: str | dict[str, str]) -> list[str]:
    followed, texts = _follow(then, now)
    return sorted(texts[old] for old in followed)


_FOUR = "# Intro\n\nAlpha one.\n\nBravo two.\n\nCharlie three.\n\nDelta four.\n"
_ZERO = ("# Intro\n\n", "# Intro\n\nZero, added since the build.\n\n")


def test_a_paragraph_below_one_added_since_the_build_is_followed() -> None:
    """Identifiers are positional: a paragraph added moves every one below it by a block,
    each then names its neighbour, and every co-author edit below it had to be carried over
    by hand. One that stands among the same blocks, between the same paragraphs, as at the
    build is followed to where it stands now. The one directly below the addition is not:
    the paragraph before it is another."""
    now = _FOUR.replace(*_ZERO)
    assert _followed_texts(_FOUR, now) == ["Bravo two.", "Charlie three.", "Delta four."]


def test_a_paragraph_below_one_removed_since_the_build_is_followed() -> None:
    now = _FOUR.replace("Alpha one.\n\n", "")
    assert _followed_texts(_FOUR, now) == ["Charlie three.", "Delta four."]


def test_a_paragraph_with_another_paragraph_after_it_now_is_not_followed() -> None:
    """The record hashes the blocks without an identifier beside a paragraph, not the
    paragraphs beside it, and `import` weighs a join in Word against the paragraph after it
    in the source. With one added there since the build, the join was weighed against text
    the co-author never had."""
    now = _FOUR.replace(*_ZERO).replace("Bravo two.\n\n", "Bravo two.\n\nNovel, added.\n\n")
    assert _followed_texts(_FOUR, now) == ["Delta four."]


_BESIDE = (
    "# Intro\n\nAlpha.\n\nBravo.\n\n## Methods\nCharlie.\n\n<!-- a note -->\n\n## Data\n\n"
    "Delta.\n\nEcho.\n\nFoxtrot.\n"
)


@pytest.mark.parametrize(
    ("was", "now", "followed"),
    [
        ("", "", ["Bravo.", "Charlie.", "Delta.", "Echo.", "Foxtrot."]),
        ("## Methods\n", "## Design\n", ["Delta.", "Echo.", "Foxtrot."]),
        ("## Methods\n", "", ["Delta.", "Echo.", "Foxtrot."]),
        ("Bravo.\n\n", "Bravo.\n\n## Added\n", ["Delta.", "Echo.", "Foxtrot."]),
        ("## Data", "## Sources", ["Bravo.", "Echo.", "Foxtrot."]),
        ("<!-- a note -->", "<!-- another -->", ["Bravo.", "Echo.", "Foxtrot."]),
        ("Echo.\n\n", "Echo.\n\n## Added\n\n", ["Bravo.", "Charlie.", "Delta."]),
    ],
    ids=[
        "nothing else",
        "glued heading renamed",
        "glued heading removed",
        "glued heading added",
        "heading past a comment renamed",
        "comment changed",
        "heading added between",
    ],
)
def test_a_paragraph_beside_a_changed_block_is_not_followed(
    was: str, now: str, followed: list[str]
) -> None:
    """A heading run into a paragraph in Word is looked for beside it in the source as it is
    now. Changed since the build, it was not the heading the co-author ran in, and the run-in
    merged: past a paragraph, a list, a sub-heading, a table, and a heading written straight
    above the paragraph with no blank line, which the text hash does not cover, each found
    in a round of review of #84. A paragraph is followed only where the blocks without an
    identifier around it, up to the paragraphs on either side, read as at the build."""
    source = _BESIDE.replace(*_ZERO)
    assert _followed_texts(_BESIDE, source.replace(was, now, 1)) == followed


def test_a_record_without_the_blocks_beside_follows_nothing() -> None:
    """A document built before the record hashed the blocks beside each paragraph cannot say
    that a heading beside one is still the heading the co-author had."""
    followed, _texts_then = _follow(_FOUR, _FOUR.replace(*_ZERO), beside=False)
    assert followed == {}


def test_repeated_text_is_followed_by_what_stands_around_it() -> None:
    """"Not applicable." under one declaration after another: the heading above each and the
    paragraphs either side tell them apart. With another added above both since the build,
    the one under "Consent" is followed, and the one under "Ethics", below the addition, is
    not."""
    then = "# Ethics\n\nNot applicable.\n\n# Consent\n\nNot applicable.\n\n# Funding\n\nNone.\n"
    now = "# Participation\n\nNot applicable.\n\n" + then
    followed, texts = _follow(then, now)
    assert sorted(texts[old] for old in followed) == ["None.", "Not applicable."]
    consent = [name for name, text in texts.items() if text == "Not applicable."][1]
    assert consent in followed


def test_paragraphs_that_stand_alike_are_not_followed() -> None:
    """Two paragraphs with the same text, under the same headings and between paragraphs
    that read the same, cannot be told apart once they move: followed, an edit to one could
    land in the other."""
    declared = "# D\n\nNone.\n\n" * 4
    then = f"# A\n\nFirst.\n\n{declared}# B\n\nLast.\n"
    followed, texts = _follow(then, then.replace("# A\n\n", "# A\n\nZero.\n\n"))
    nones = [name for name, text in texts.items() if text == "None."]
    assert set(followed) == {nones[0], nones[3], *(n for n, t in texts.items() if t == "Last.")}


def test_paragraphs_the_author_reordered_are_not_followed_out_of_order() -> None:
    """Followed to where the author moved it, a paragraph comes back from Word in its old
    place, which `import` reads as the co-author moving it back, and `--apply` would undo the
    author's move. Of two runs swapped since the build, the middle of each stands among the
    same paragraphs, and only one of them is followed: the paragraphs compared keep their
    order."""
    runs = {"c": "C one.\n\nC two.\n\nC three.\n\n", "f": "F one.\n\nF two.\n\nF three.\n\n"}
    then = f"# A\n\nAlpha.\n\n{runs['c']}{runs['f']}Omega.\n"
    now = f"# A\n\nAlpha.\n\n{runs['f']}{runs['c']}Omega.\n"
    followed, texts = _follow(then, now)
    assert len(followed) == 1
    assert {texts[old] for old in followed} <= {"C two.", "F two."}


def test_the_last_paragraph_of_a_file_is_followed_only_where_the_next_file_opens_as_it_did(
) -> None:
    """The main text's files are one document: the heading opening the next file stands
    directly under the last paragraph of this one in Word."""
    main_then = "# A\n\nAlpha.\n\nBravo.\n\nCharlie.\n"
    results = "# Results\n\nRomeo.\n"
    main_now = main_then.replace("# A\n\n", "# A\n\nZero.\n\n")
    then = {"main.md": main_then, "results.md": results}
    assert _followed_texts(then, {"main.md": main_now, "results.md": results}) == [
        "Bravo.",
        "Charlie.",
    ]
    renamed = {"main.md": main_now, "results.md": results.replace("Results", "Findings")}
    assert _followed_texts(then, renamed) == ["Bravo."]


def test_a_supplement_is_followed_within_itself() -> None:
    """The supplement is a document of its own: its first paragraph stands under nothing of
    the main text's, and the main text's last above nothing of the supplement's."""
    main = "# A\n\nAlpha.\n"
    then = {"main.md": main, "supplementary/S1.md": _FOUR}
    now = {"main.md": main + "\nOmega, added.\n", "supplementary/S1.md": _FOUR.replace(*_ZERO)}
    followed, texts = _follow(then, now, supplement=True)
    assert sorted(texts[old] for old in followed) == ["Bravo two.", "Charlie three.", "Delta four."]
    assert _follow(then, now)[0] == {}


# The same, end to end: a document built, edited as Word edits it, and imported with --force
# after the source changed above the paragraph edited.

_ADDED = "A paragraph added since the build."


def _imported(
    project: Path,
    tmp_path: Path,
    built: tuple[str, ...],
    now: tuple[str, ...],
    change,
    *,
    reprinted: int | None = None,
) -> tuple[str, str]:
    """The source of `project` after `built` was built, `change` made to the document in Word,
    the main text rewritten as `now`, and the document imported with --force; and the source
    as it stood before the import. With `reprinted`, the analysis was re-run since the build
    and prints that many reports."""
    from test_corruption import _UNCHECKED, _paper, _sent_back

    from manuscript_guard.cli import main

    path = _paper(project, *built)
    assert main(["build", str(project), "--offline", "--skip-checks"]) == 0
    returned = _sent_back(project, tmp_path, change, document=_UNCHECKED)
    _paper(project, *now)
    if reprinted is not None:
        _reprinted(project, reprinted)
    before = path.read_text(encoding="utf-8")
    main(["import", str(returned), str(project), "--apply", "--force"])
    return path.read_text(encoding="utf-8"), before


def _reworded(was: str, now: str):
    return lambda xml: xml.replace(was, now, 1)


@needs_pandoc
def test_a_rewording_below_a_paragraph_added_since_the_build_is_merged(
    project: Path, tmp_path: Path
) -> None:
    """Refused, every edit below the addition had to be carried over by hand; followed, the
    edit lands in its own paragraph."""
    from test_corruption import _ALPHA, _BRAVO, _PAPA, _ROMEO

    blocks = ("# Intro", _ALPHA, _PAPA, _ROMEO, _BRAVO)
    after, before = _imported(
        project,
        tmp_path,
        blocks,
        ("# Intro", _ADDED, *blocks[1:]),
        _reworded("were excluded for missing dates", "were dropped for missing dates"),
    )
    assert after == before.replace("were excluded for", "were dropped for", 1)


@needs_pandoc
def test_an_edit_under_the_identifier_a_followed_paragraph_has_now_stays_out_of_it(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """With a paragraph removed since the build, the one below it is not followed, the
    block before it being another, and the one below that is followed to the identifier the
    first carried. The document still carries that identifier on the first: read under it,
    with the second deleted in Word, the co-author's rewording of the first would be merged
    into the second."""
    from test_corruption import _ALPHA, _BRAVO, _PAPA, _ROMEO, _word_paragraph

    from manuscript_guard.roundtrip import AS_SENT

    def edited(xml: str) -> str:
        xml = xml.replace(_word_paragraph(xml, "Romeo paragraph"), "", 1)
        return xml.replace("Papa paragraph reports", "Papa paragraph, reworded, reports", 1)

    blocks = ("# Intro", _ALPHA, _ADDED, _PAPA, _ROMEO, _BRAVO)
    capsys.readouterr()
    after, before = _imported(
        project, tmp_path, blocks, tuple(block for block in blocks if block != _ADDED), edited
    )
    assert after == before, "an edit went into the paragraph after it"
    out = capsys.readouterr().out
    assert "were not compared" in out
    assert AS_SENT not in out


@needs_pandoc
def test_a_heading_run_into_a_followed_paragraph_beside_it_as_built_is_refused(
    project: Path, tmp_path: Path
) -> None:
    """The heading beside a followed paragraph is the one the co-author had, so a run-in is
    seen as it is beside a paragraph trusted in place."""
    from test_corruption import _ALPHA, _BRAVO, _PAPA, _ROMEO, _run_into_papa

    blocks = ("# Intro", _ALPHA, "## Methods", _PAPA, _ROMEO, _BRAVO)
    after, before = _imported(
        project,
        tmp_path,
        blocks,
        ("# Intro", _ADDED, *blocks[1:]),
        _run_into_papa("Methods", below=False),
    )
    assert after == before, "a run-in heading was merged"


def _round_four():
    from test_corruption import _ALPHA as A
    from test_corruption import _BRAVO as B
    from test_corruption import _PAPA as P
    from test_corruption import _ROMEO as R

    return [
        (
            ("# Intro", A, P, "## Results\n" + R, B),
            ("# Intro", _ADDED, A, P, "## Findings\n" + R, B),
            "Results",
            True,
        ),
        (
            ("# Intro", A, "## Methods\n" + P, "## Data", R, B),
            ("# Intro", _ADDED, A, P, "## Data", R, B),
            "Methods",
            False,
        ),
        (
            ("# Intro", A, "## Methods\n" + P, "## Data", R, B),
            ("# Intro", _ADDED, A, "## Study design\n" + P, "## Data", R, B),
            "Methods",
            False,
        ),
        (
            ("# Intro", A, "## Methods", P, "## Data", R, B),
            ("# Intro", _ADDED, A, "## Methods", "## Sub\n" + P, "## Data", R, B),
            "Methods",
            False,
        ),
    ]


@needs_pandoc
@pytest.mark.parametrize(
    "case",
    range(4),
    ids=["glued below renamed", "glued above removed", "glued above renamed", "glued above added"],
)
def test_a_heading_glued_beside_a_shifted_paragraph_is_not_merged_when_run_in(
    project: Path, tmp_path: Path, case: int
) -> None:
    """#84's fourth review: a heading written straight above a paragraph, with no blank line,
    shares its block and is outside the paragraph's text hash. Renamed, removed or added
    beside a paragraph followed below an addition, the heading looked at was not the one
    the co-author ran in, and "MethodsPapa..." or "...dates.Results" merged."""
    from test_corruption import _run_into_papa

    built, now, heading, below = _round_four()[case]
    after, before = _imported(
        project, tmp_path, built, now, _run_into_papa(heading, below=below)
    )
    assert after == before, "a run-in heading was merged"


@needs_pandoc
def test_a_heading_beside_a_shifted_paragraph_that_prints_otherwise_is_not_merged_when_run_in(
    project: Path, tmp_path: Path
) -> None:
    """#84's fourth review: every hash is of source, and a heading holding a binding prints
    otherwise once its value changes. The co-author ran in "Results in 4000 reports", the
    fresh build printed 4100, the run-in went unseen, and 4000 was typed into the paragraph."""
    from test_corruption import _ALPHA, _BRAVO, _PAPA, _ROMEO, _run_into_papa

    heading = "## Results in {{results.cohort.n_reports}} reports"
    built = ("# Intro", _ALPHA, _PAPA, heading, _ROMEO, _BRAVO)
    after, before = _imported(
        project,
        tmp_path,
        built,
        ("# Intro", _ADDED, *built[1:]),
        _run_into_papa("Results in 4000 reports", below=True),
        reprinted=4100,
    )
    assert after == before, "a run-in heading was merged"


def _reprinted(project: Path, reports: int) -> None:
    """The analysis re-run since the build, counting `reports` reports."""
    import json

    from manuscript_guard.digests import write_digest

    fragment = project / "results" / "01_disproportionality.json"
    document = json.loads(fragment.read_text(encoding="utf-8"))
    document["values"]["cohort.n_reports"].update(value=reports, display=str(reports))
    fragment.write_text(json.dumps(document, indent=2), encoding="utf-8")
    write_digest(fragment)


_BETWEEN = [
    "Novel paragraph inserted by the author after the build.",
    "- A list item added since the build.",
    "> A quotation added since the build.",
    "## Data sources",
    "$$y = x$$",
    "| a | b |\n|---|---|\n| 1 | 2 |",
]


@needs_pandoc
@pytest.mark.parametrize(
    "between", _BETWEEN, ids=["paragraph", "list", "quotation", "sub-heading", "equation", "table"]
)
@pytest.mark.parametrize("below", [False, True], ids=["heading above", "heading below"])
def test_a_heading_run_into_a_shifted_paragraph_past_an_added_block_is_not_merged(
    project: Path, tmp_path: Path, below: bool, between: str
) -> None:
    """#84's first three reviews: a block added since the build between a heading and the
    paragraph beside it hid the heading from the run-in check, which looks beside the
    paragraph in the source as it is now, and "MethodsPapa..." merged under the `# Methods`
    still in the file. Looking past each kind of block the co-author never had opened the
    next hole; a paragraph with a block added beside it is not followed."""
    from test_corruption import _ALPHA, _PAPA, _ROMEO, _run_into_papa

    if below:
        built = ("# Intro", _ALPHA, _PAPA, "# Methods", _ROMEO)
        second = between.replace("Novel", "Second")
        now = ("# Intro", _ADDED, _ALPHA, _PAPA, second, "# Methods", _ROMEO)
    else:
        built = ("# Intro", _ALPHA, "# Methods", _PAPA, _ROMEO)
        now = ("# Intro", _ALPHA, "# Methods", between, _PAPA, _ROMEO)
    after, before = _imported(
        project, tmp_path, built, now, _run_into_papa("Methods", below=below)
    )
    assert after == before, "a run-in heading was merged"


def _body_runs(paragraph: str) -> str:
    """A Word paragraph's runs, without its properties or bookmarks."""
    body = re.sub(r"^<w:p\b[^>]*>\s*(?:<w:pPr>.*?</w:pPr>)?", "", paragraph, flags=re.DOTALL)
    return re.sub(r"<w:bookmark(?:Start|End)[^>]*/>", "", body[: -len("</w:p>")])


def _joined(first_words: str, second_words: str, *, space: str = " "):
    """Two paragraphs joined in Word by retyping across the break: the second's bookmark goes
    with the selection."""
    from test_corruption import _word_paragraph

    def change(xml: str) -> str:
        first = _word_paragraph(xml, first_words)
        second = _word_paragraph(xml, second_words)
        gap = f'<w:r><w:t xml:space="preserve">{space}</w:t></w:r>'
        return xml.replace(second, "", 1).replace(
            first, first[: -len("</w:p>")] + gap + _body_runs(second) + "</w:p>", 1
        )

    return change


@needs_pandoc
@pytest.mark.parametrize("moved", [False, True], ids=["added between", "moved between"])
def test_a_join_across_a_paragraph_the_source_put_between_is_not_merged(
    project: Path, tmp_path: Path, moved: bool
) -> None:
    """#84's first review: two paragraphs joined in Word, with a paragraph the author put
    between them since the build, were compared as neighbours the co-author never had. The
    join merged as a rewording of the first, and the second's text was in the source twice."""
    from test_corruption import _ALPHA, _BRAVO, _PAPA, _ROMEO

    now = (
        ("# Methods", _ALPHA, _PAPA, _BRAVO, _ROMEO)
        if moved
        else ("# Methods", _ALPHA, _PAPA, _ADDED, _ROMEO, _BRAVO)
    )
    after, before = _imported(
        project,
        tmp_path,
        ("# Methods", _ALPHA, _PAPA, _ROMEO, _BRAVO),
        now,
        _joined("Papa paragraph", "Romeo paragraph"),
    )
    assert after == before, "a join was merged as a rewording"


@needs_pandoc
@pytest.mark.parametrize(
    ("second", "retyped"),
    [
        ("Unfunded.", "None.Unfunded."),
        ("Unfunded.", "Nil.Unfunded."),
        ("Unfunded.", "NoneUnfunded."),
        ("Unfunded.", "None; unfunded."),
        ("{{results.cohort.n_reports}}", "None.{value}"),
        ("{{results.cohort.n_reports}}", "None:{value}"),
    ],
    ids=["no space", "first word retyped", "stop taken", "lower case", "value", "value, colon"],
)
def test_one_word_paragraphs_joined_below_a_paragraph_added_since_the_build_are_not_merged(
    project: Path, tmp_path: Path, second: str, retyped: str
) -> None:
    """#84's first and third reviews: joined with no space, or retyped across the break, two
    one-word paragraphs read as one word sharing none with either, and a narrower join check
    merged them as a rewording, a value typed as a number above the binding that prints it.
    Followed below an addition, they are weighed as they are in place."""
    from test_corruption import _ALPHA, _BRAVO

    def joined(xml: str) -> str:
        paragraphs = re.findall(r"<w:p\b.*?</w:p>", xml, re.DOTALL)
        first = next(p for p in paragraphs if ">None.<" in p)
        after = paragraphs[paragraphs.index(first) + 1]
        value = "".join(re.findall(r"<w:t(?:\s[^>]*)?>(.*?)</w:t>", after, re.DOTALL))
        text = retyped.format(value=value)
        return xml.replace(after, "", 1).replace(first, first.replace(">None.<", f">{text}<", 1))

    blocks = ("# Notes", _ALPHA, "None.", second, _BRAVO)
    after, before = _imported(
        project, tmp_path, blocks, ("# Notes", _ADDED, *blocks[1:]), joined
    )
    assert after == before, "a join was merged as a rewording"


@needs_pandoc
def test_a_value_paragraph_joined_to_a_shifted_one_is_not_merged_once_it_prints_otherwise(
    project: Path, tmp_path: Path
) -> None:
    """The join check weighs the returned paragraph against the paragraph after it as the
    fresh build prints it. Re-run since the build, a value there printed 4100, the co-author
    had joined "None." with 4000, the two did not read alike, and "None. 4000" merged: a
    number typed into prose beside the binding that prints it. What a followed paragraph's
    neighbour printed at the build is not known, so one that did not come back refuses it."""
    from test_corruption import _ALPHA, _BRAVO

    blocks = ("# Notes", _ALPHA, "None.", "{{results.cohort.n_reports}}", _BRAVO)
    after, before = _imported(
        project,
        tmp_path,
        blocks,
        ("# Notes", _ADDED, *blocks[1:]),
        _joined("None.", ">4000<"),
        reprinted=4100,
    )
    assert after == before, "a number was typed into the source"


def _pasted_in(words: str, into: str, *, start: bool = False, left: str | None = None):
    """The paragraph holding `words` cut in Word and pasted into the one holding `into`, at
    its end or its `start`, as a paste without Track Changes leaves it: the runs, and a
    space, and no bookmark.

    Word 16 does not delete the cut paragraph's identifier: `left` puts it where Word leaves
    it, in front of the next paragraph's own ("next", `_word_delete`) or on the line the cut
    emptied ("emptied"). Left out, the paragraph and its identifier go together, which Word
    does only with Track Changes on."""
    from test_corruption import _word_paragraph

    def change(xml: str) -> str:
        pasted = _word_paragraph(xml, words)
        runs = _body_runs(pasted)
        if left == "next":
            xml = _word_delete(xml, pasted)
        elif left == "emptied":
            _props, mark, _runs = _parts(pasted)
            xml = xml.replace(pasted, pasted[: pasted.index(mark) + len(mark)] + "</w:p>", 1)
        else:
            xml = xml.replace(pasted, "", 1)
        target = _word_paragraph(xml, into)
        space = '<w:r><w:t xml:space="preserve"> </w:t></w:r>'
        if start:
            opening = re.match(r"^<w:p\b[^>]*>\s*(?:<w:pPr>.*?</w:pPr>)?", target, re.DOTALL)
            grown = opening.group(0) + runs + space + target[opening.end() :]
        else:
            grown = target[: -len("</w:p>")] + space + runs + "</w:p>"
        return xml.replace(target, grown, 1)

    return change


def _review_one(left: str | None = None):
    """The shapes #114's first review wrote into the source, each as (built, now, change,
    the analysis re-run to this many reports or None), with the cut paragraph's identifier
    `left` where Word leaves it (see `_pasted_in`)."""
    from test_corruption import _ALPHA as A
    from test_corruption import _BRAVO as B
    from test_corruption import _PAPA as P
    from test_corruption import _ROMEO as R

    value = "{{results.cohort.n_reports}}"
    return {
        "B1 pasted at the end": (
            ("# Intro", A, P, R, B),
            ("# Intro", _ADDED, A, P, R, B),
            _pasted_in("Alpha paragraph", "Romeo paragraph", left=left),
            None,
        ),
        "B1 below one removed": (
            ("# Intro", _ADDED, A, P, R, B),
            ("# Intro", A, P, R, B),
            _pasted_in("Alpha paragraph", "Bravo paragraph", left=left),
            None,
        ),
        "B1 pasted at the start": (
            ("# Intro", A, P, R, B),
            ("# Intro", _ADDED, A, P, R, B),
            _pasted_in("Alpha paragraph", "Romeo paragraph", start=True, left=left),
            None,
        ),
        "B1 pasted past a heading": (
            ("# Intro", A, P, "# Methods", R, B),
            ("# Intro", _ADDED, A, P, "# Methods", R, B),
            _pasted_in("Alpha paragraph", "Bravo paragraph", left=left),
            None,
        ),
        "B1 a value below the change": (
            ("# Intro", value, P, R, B),
            ("# Intro", _ADDED, value, P, R, B),
            _pasted_in(">4000<", "Romeo paragraph", left=left),
            None,
        ),
        "B2 a value re-run": (
            ("# Intro", A, P, R, value, B),
            ("# Intro", _ADDED, A, P, R, value, B),
            _pasted_in(">4000<", "Papa paragraph", left=left),
            4100,
        ),
    }


@needs_pandoc
@pytest.mark.parametrize(
    "left", [None, "next", "emptied"], ids=["gone", "left on the next", "left on the emptied line"]
)
@pytest.mark.parametrize("shape", list(_review_one()))
def test_a_paragraph_pasted_into_a_followed_one_is_not_merged(
    project: Path, tmp_path: Path, shape: str, left: str | None
) -> None:
    """#114's first review. B1: the paragraph directly below the change is never followed,
    and the paste checks looked only at the paragraphs compared, so pasted into a followed
    one it merged there and its words were in the source twice, or a value typed as a
    number beside the binding that prints it. B2: a value re-run since the build, pasted
    into a followed paragraph, was weighed as it prints now and merged as "...dates. 4000".
    Each paragraph that did not come back is weighed as it printed at the build, or, where
    that is not known, the rewording is refused.

    Its fix-only review: Word 16 leaves a cut paragraph's identifier in front of the next
    paragraph's own or on the emptied line, and the paragraph then counted as having come
    back and was never looked for. It counts as gone where the text its identifier is on is
    not its own."""
    built, now, change, reports = _review_one(left)[shape]
    after, before = _imported(project, tmp_path, built, now, change, reprinted=reports)
    assert after == before, "a pasted paragraph was merged"


@needs_pandoc
def test_a_followed_value_whose_identifier_slid_onto_one_not_compared_is_not_merged(
    project: Path, tmp_path: Path
) -> None:
    """#114's fix-only review: the value is followed below the paragraph added and Romeo,
    past it, is not, its heading below renamed. Cut into Papa in Word, with its identifier
    left in front of Romeo's and the analysis re-run, the value's block read as a join with
    Romeo, the value as not gone, and "...dates. 4000" merged. In a join whose text does not
    hold its paragraph's whole, an identifier did not come back."""
    from test_corruption import _ALPHA, _BRAVO, _PAPA, _ROMEO

    value = "{{results.cohort.n_reports}}"
    built = ("# Intro", _ALPHA, _PAPA, value, _ROMEO, "# Methods", _BRAVO)
    now = ("# Intro", _ADDED, _ALPHA, _PAPA, value, _ROMEO, "# Design", _BRAVO)
    after, before = _imported(
        project,
        tmp_path,
        built,
        now,
        _pasted_in(">4000<", "Papa paragraph", left="next"),
        reprinted=4100,
    )
    assert after == before, "a stale number was typed into the source"


@needs_pandoc
@pytest.mark.parametrize("shape", ["deleted", "joined"])
def test_an_edit_merges_beside_a_change_in_word_below_paragraphs_added(
    project: Path, tmp_path: Path, shape: str
) -> None:
    """#119's first review, with identifiers followed: two paragraphs added at the top since
    the build, so that Alpha, followed, has Romeo's old identifier now; Romeo reworded; and
    Papa deleted or joined with Romeo in Word. The returned document is read under the
    identifiers its paragraphs have now, Romeo's under a name no paragraph has, while where
    each bookmark sits was still read under the old ones: the block holding Papa's and
    Romeo's could not say which text either held, Romeo counted as gone, and a clause added
    to Charlie, followed, was refused."""
    from test_corruption import _ALPHA, _BRAVO, _PAPA, _ROMEO, _reworded, _word_joined

    charlie = "Charlie paragraph notes the reporting period of the database."
    delta = "Delta paragraph closes the section on the sources used."
    built = ("# Intro", "Zero paragraph opens the section.", _ALPHA, _PAPA, _ROMEO, _BRAVO)
    built += (charlie, delta)
    added = ("# Intro", _ADDED, "Another paragraph added since the build.")
    now = (*added, *built[1:4], _reworded(_ROMEO), *built[5:])
    grown = charlie[:-1] + ", which ran from the first to the last dose."

    def change(xml: str) -> str:
        from test_corruption import _word_paragraph

        if shape == "deleted":
            xml = _word_delete(xml, _word_paragraph(xml, "Papa paragraph"))
        else:
            xml = _word_joined("Papa paragraph", "Romeo paragraph")(xml)
        return xml.replace(charlie, grown, 1)

    after, before = _imported(project, tmp_path, built, now, change)
    assert after == before.replace(charlie, grown, 1)


@needs_pandoc
def test_a_discussion_paragraph_cut_below_one_added_is_not_merged_into_another(
    project: Path, tmp_path: Path
) -> None:
    """#114's fix-only review, on the example as it is: a paragraph added at the top of the
    Discussion, then, in Word, the Discussion's first paragraph cut, its identifier left in
    front of the next one's, and pasted onto the end of the third. It merged, writing a
    literal "2.6" and the citation as it prints into the source."""
    from manuscript_guard.cli import main

    path = project / "manuscript" / "main.md"
    returned = rewrite(
        built(project),
        tmp_path / "back.docx",
        _pasted_in("exceeds the class-level estimate", "Several limitations follow", left="next"),
    )
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            "# Discussion\n\n", f"# Discussion\n\n{_ADDED}\n\n", 1
        ),
        encoding="utf-8",
    )
    before = path.read_text(encoding="utf-8")
    main(["import", str(returned), str(project), "--apply", "--force"])
    assert path.read_text(encoding="utf-8") == before, "a pasted paragraph was merged"


@needs_pandoc
@pytest.mark.parametrize("added_between", [False, True], ids=["added above", "added between"])
def test_a_followed_paragraph_moved_up_past_one_not_followed_is_not_applied(
    project: Path, tmp_path: Path, added_between: bool
) -> None:
    """#114's first review, B3: in Word Bravo was moved above Alpha, which stands directly
    below the paragraph added and is not followed. Moves are filled into slots among the
    paragraphs compared, where Bravo had passed only Papa and Romeo, and it was written below
    Alpha, where nobody put it. With the paragraph added between Alpha and Papa instead, and
    Bravo moved above Papa, it was written below Papa. A move past a paragraph not compared
    is withheld."""
    from test_corruption import _ALPHA, _BRAVO, _PAPA, _ROMEO, _word_paragraph

    above = "Papa paragraph" if added_between else "Alpha paragraph"

    def moved(xml: str) -> str:
        bravo = _word_paragraph(xml, "Bravo paragraph")
        target = _word_paragraph(xml, above)
        return xml.replace(bravo, "", 1).replace(target, bravo + target, 1)

    blocks = ("# Intro", _ALPHA, _PAPA, _ROMEO, _BRAVO)
    now = (
        ("# Intro", _ALPHA, _ADDED, _PAPA, _ROMEO, _BRAVO)
        if added_between
        else ("# Intro", _ADDED, *blocks[1:])
    )
    after, before = _imported(project, tmp_path, blocks, now, moved)
    assert after == before, "a move was written where nobody put it"


@pytest.mark.parametrize(
    ("sent", "returned", "follow"),
    [
        (
            [("", "Results in 4100 reports"), ("p", "None."), ("q", "Bravo.")],
            [("p", "Nothing to declare."), ("q", "Bravo.")],
            "p",
        ),
        (
            [("p", "None."), ("q", "4100"), ("r", "Bravo.")],
            [("p", "None. 4000"), ("r", "Bravo.")],
            "p",
        ),
        (
            [("p", "None."), ("q", "4100"), ("r", "Bravo.")],
            [("p", "None. 4000"), ("r", "Bravo.")],
            "q",
        ),
    ],
    ids=[
        "a heading beside it missing",
        "the paragraph after it missing",
        "the followed paragraph after one trusted missing",
    ],
)
def test_what_a_followed_paragraph_stood_beside_is_not_taken_to_print_as_it_did(
    tmp_path: Path, sent: list[tuple[str, str]], returned: list[tuple[str, str]], follow: str
) -> None:
    """A followed paragraph's record says the source around it reads as the co-author had it,
    not that it prints so: a heading holding a value re-run since the build, or a paragraph
    that is one, printed otherwise then. Beside a heading missing from the returned document,
    or beside a paragraph after it that did not come back, a rewording of it is refused,
    whether or not the document was built from other inputs. So is one of the paragraph
    before a followed one that did not come back: on main that one was not compared, and
    `_beside_lost` refused the rewording. The same paragraphs trusted where they stand, in a
    document built from these inputs, are merged, as on main: "None. 4000" is a rewording
    beside a paragraph printing 4100 then too."""
    from manuscript_guard.merge import plan_import

    path = tmp_path / "main.md"
    paragraphs = [(name, text) for name, text in sent if name]
    path.write_text("\n\n".join(text for _name, text in paragraphs) + "\n", encoding="utf-8")
    raw, every = path.read_text(encoding="utf-8"), {}
    for name, text in paragraphs:
        every[name] = (path, text, raw.index(text))

    def blocks(pairs: list[tuple[str, str]]) -> list[Block]:
        return [Block((name,) if name else (), text) for name, text in pairs]

    def plan(followed: frozenset[str]):
        return plan_import(
            every, blocks(sent), blocks(returned), built=tuple(every), followed=followed
        )

    assert "p" in plan(frozenset()).merged
    followed = plan(frozenset({follow}))
    assert "p" not in followed.merged
    assert [refusal.name for refusal in followed.refused] == ["p"]


@needs_pandoc
def test_repeated_declarations_take_an_edit_only_in_their_own_place(
    project: Path, tmp_path: Path
) -> None:
    """Two "None." under two "Declarations" headings. Followed below an addition, the edit to
    the first lands in the first or nowhere, never in the second."""
    from test_corruption import _ALPHA, _BRAVO

    blocks = ("# Intro", _ALPHA, "# Declarations", "None.", "# Declarations", "None.", _BRAVO)

    def edited(xml: str) -> str:
        paragraphs = re.findall(r"<w:p\b.*?</w:p>", xml, re.DOTALL)
        first = next(p for p in paragraphs if ">None.<" in p)
        return xml.replace(first, first.replace(">None.<", ">None whatsoever.<", 1), 1)

    after, before = _imported(
        project, tmp_path, blocks, ("# Intro", _ADDED, *blocks[1:]), edited
    )
    assert after in {before, before.replace("None.", "None whatsoever.", 1)}


@needs_pandoc
@pytest.mark.parametrize("which", [0, 1], ids=["first reworded", "second reworded"])
def test_paragraphs_the_author_swapped_take_an_edit_only_in_themselves(
    project: Path, tmp_path: Path, which: int
) -> None:
    """The author swapped two paragraphs since the build, and the co-author reworded one:
    the edit lands in that paragraph or nowhere."""
    from test_corruption import _ALPHA, _BRAVO, _PAPA, _ROMEO

    words = ("twelve reports", "duplicates were removed")[which]
    after, before = _imported(
        project,
        tmp_path,
        ("# Intro", _ALPHA, _PAPA, _ROMEO, _BRAVO),
        ("# Intro", _ALPHA, _ROMEO, _PAPA, _BRAVO),
        _reworded(words, words.upper()),
    )
    assert after in {before, before.replace(words, words.upper(), 1)}


@needs_pandoc
def test_a_move_in_word_below_a_paragraph_added_since_the_build_is_applied(
    project: Path, tmp_path: Path
) -> None:
    """Followed, the paragraphs below an addition are compared as any others: a co-author's
    move among them is applied where they now stand."""
    from test_corruption import _ALPHA, _BRAVO, _PAPA, _ROMEO, _word_paragraph

    def swapped(xml: str) -> str:
        papa = _word_paragraph(xml, "Papa paragraph")
        romeo = _word_paragraph(xml, "Romeo paragraph")
        return xml.replace(papa, "", 1).replace(romeo, romeo + papa, 1)

    blocks = ("# Intro", _ALPHA, _PAPA, _ROMEO, _BRAVO)
    after, before = _imported(
        project, tmp_path, blocks, ("# Intro", _ADDED, *blocks[1:]), swapped
    )
    assert after == before.replace(f"{_PAPA}\n\n{_ROMEO}", f"{_ROMEO}\n\n{_PAPA}", 1)


@needs_pandoc
def test_a_heading_the_author_moved_past_a_followed_paragraph_is_named_as_a_change_in_the_md(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The author moved a heading up past three paragraphs since the build. The middle one
    stands between the same paragraphs as before and is followed, and in the document the
    co-author returned untouched it is still above the heading: it reads as moved into
    another section in Word. Nothing is moved, and the report says the .md changed there."""
    from test_corruption import _ALPHA, _BRAVO, _PAPA, _ROMEO

    runs = ("Charlie paragraph opens it.", _PAPA, "Echo paragraph closes it.")
    capsys.readouterr()
    after, before = _imported(
        project,
        tmp_path,
        ("# One", _ALPHA, _BRAVO, *runs, "# Two", _ROMEO),
        ("# One", _ALPHA, _BRAVO, "# Two", *runs, _ROMEO),
        lambda xml: xml,
    )
    assert after == before
    moved = [line for line in capsys.readouterr().out.splitlines() if "Papa paragraph" in line]
    assert moved and all("the .md changed above it since the build" in line for line in moved)


@needs_pandoc
def test_a_comment_below_a_paragraph_added_since_the_build_keeps_its_anchor(
    project: Path, tmp_path: Path
) -> None:
    """The anchor names the paragraph where it now stands, which is what G13 looks up. The
    paragraph directly below the addition is not followed, and its comment has no anchor."""
    import yaml
    from test_seed_revision import commented

    from manuscript_guard.cli import main

    assert main(["build", str(project), "--offline"]) == 0
    texts = [t for n, t in _texts(project).items() if n.startswith("mg-p-main")][:3]
    notes = [("Reviewer 2", "Why?"), ("Reviewer 2", "How?"), ("Reviewer 2", "Where?")]
    returned = commented(project / "build" / "manuscript.docx", tmp_path / "back.docx", notes)
    path = project / "manuscript" / "main.md"
    path.write_text(
        path.read_text(encoding="utf-8").replace("# Abstract\n\n", f"# Abstract\n\n{_ADDED}\n\n"),
        encoding="utf-8",
    )
    now = {text: name for name, text in _texts(project).items()}

    assert main(["respond", str(project), "--open", "--from", str(returned), "--force"]) == 0
    document = yaml.safe_load((project / "revision" / "round-1.yaml").read_text(encoding="utf-8"))
    where = [p.get("where") for r in document["reviewers"] for p in r["points"]]
    assert where == [None, now[texts[1]], now[texts[2]]]


def test_a_paragraph_in_parts_is_refused_beside_one_not_compared(tmp_path: Path) -> None:
    """Whether a paragraph reached Word in parts was judged by the section of the identified
    paragraph after it, and one left out of the comparison had none: the rewording of the
    first part merged, and the rest of the paragraph would have been deleted."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import plan_import

    path = tmp_path / "main.md"
    path.write_text("Alpha text here.\n\nBeta.\n", encoding="utf-8")
    every = {"a": (path, "Alpha text here.", 0), "b": (path, "Beta.", 18)}
    sent = [Block(("a",), "Alpha text here."), Block((), "y = z"), Block(("b",), "Beta.")]
    returned = [Block(("a",), "Alpha text here, reworded."), sent[1], sent[2]]

    plan = plan_import({"a": every["a"]}, sent, returned, every=every)
    assert not plan.merged
    assert [refusal.name for refusal in plan.refused] == ["a"]


def test_a_document_with_no_comments_reports_none(project: Path) -> None:
    from manuscript_guard.cli import main

    if not PANDOC:
        pytest.skip("pandoc is not installed")
    assert main(["build", str(project), "--offline"]) == 0
    assert comments_in(project / "build" / "manuscript.docx") == []


def test_moves_reports_only_what_actually_moved() -> None:
    """One paragraph moved shifts every paragraph after it. Reporting all of them is true
    and useless to a reader trying to see what their co-author did."""
    from manuscript_guard.roundtrip import moves

    before = ["a", "b", "c", "d", "e"]
    after = ["d", "a", "b", "c", "e"]
    moved = moves(before, after)
    assert [name for name, _w, _n in moved] == ["d"]


def test_moves_is_silent_when_the_order_is_unchanged() -> None:
    from manuscript_guard.roundtrip import moves

    assert moves(["a", "b", "c"], ["a", "b", "c"]) == []


def test_every_ordinary_paragraph_is_tagged_and_headings_are_not() -> None:
    """`[]{#id}# Methods` is not a heading, and a table placeholder alone becomes a table."""
    tagged = tag("# Methods\n\nSome prose here.\n\n{{table.baseline}}\n", "main")
    assert tagged.startswith("# Methods")
    assert "[]{#mg-p-" in tagged
    assert tagged.count("[]{#mg-p-") == 1, "only the prose paragraph"
    assert "}{{table.baseline}}" not in tagged


REGISTRY = "https://example.org/registry"

#: (paragraph, its definitions, what the paragraph prints as)
REFERENCE_LINKS = [
    pytest.param(
        "See [the registry][reg] for details.",
        f"[reg]: {REGISTRY}",
        "See the registry for details.",
        id="full",
    ),
    pytest.param(
        "See [reg][] for details.", f"[reg]: {REGISTRY}", "See reg for details.", id="collapsed"
    ),
    pytest.param(
        "See [reg] for details.", f"[reg]: {REGISTRY}", "See reg for details.", id="shortcut"
    ),
    pytest.param(
        "See [reg] for details.",
        f"   [reg]: <{REGISTRY}> 'The registry'",
        "See reg for details.",
        id="indented-with-title",
    ),
    pytest.param(
        "See [reg] and [other] for details.",
        f"[other]: https://example.org/other\n[reg]: {REGISTRY} \"The registry\"",
        "See reg and other for details.",
        id="several-definitions",
    ),
    # A binding beside the link, so the marked build is not the plain one again.
    pytest.param(
        "See [the registry][reg] for {{results.ror.point}} details.",
        f"[reg]: {REGISTRY}",
        "See the registry for {{results.ror.point}} details.",
        id="beside-a-binding",
    ),
]


def _docx_part(document: Path, part: str) -> str:
    return zipfile.ZipFile(document).read(part).decode("utf-8")


#: The plain build, and the marked one `import` compares with: both go through `_untagged`.
BUILDS = pytest.mark.parametrize("mark", [False, True], ids=["plain", "marked"])


@needs_pandoc
@BUILDS
@pytest.mark.parametrize(("paragraph", "definition", "printed"), REFERENCE_LINKS)
def test_a_link_definition_is_left_for_pandoc_to_read(
    paragraph: str, definition: str, printed: str, mark: bool, tmp_path: Path
) -> None:
    """`[reg]: https://...` standing as its own block defines a reference-style link. With an
    identifier in front of it, pandoc read it as a paragraph instead: every `[text][reg]` in
    the manuscript printed with its brackets, linked to nothing, and the definition itself
    printed as a line of text. On every build, not only in `import`."""
    import subprocess

    from manuscript_guard.roundtrip import paragraph_text, tag

    source = tmp_path / "a.md"
    text = f"{paragraph}\n\n{definition}\n"
    source.write_text(tag(text, "main.md", mark=mark), encoding="utf-8")
    document = tmp_path / "a.docx"
    subprocess.run(["pandoc", str(source), "-o", str(document)], check=True)

    assert f'Target="{REGISTRY}"' in _docx_part(document, "word/_rels/document.xml.rels")
    assert "<w:hyperlink" in _docx_part(document, "word/document.xml")
    # The paragraph keeps its identifier and reads as the link's words; the definition
    # reaches the document as nothing at all.
    assert list(paragraph_text(document).values()) == [printed]
    if mark and "{{" in paragraph:
        from manuscript_guard.docxtext import TOKEN

        assert f'w:name="{TOKEN}' in _docx_part(document, "word/document.xml")


@needs_pandoc
@BUILDS
def test_a_footnote_definition_is_left_for_pandoc_to_read(mark: bool, tmp_path: Path) -> None:
    """The same syntax defines a footnote, and failed the same way: `[^cap]` printed in the
    paragraph, and the note's text printed as a paragraph of its own."""
    import subprocess

    from manuscript_guard.roundtrip import paragraph_text, tag

    source = tmp_path / "a.md"
    text = "Doses were capped.[^cap]\n\n[^cap]: Capped at 40 mg.\n"
    source.write_text(tag(text, "main.md", mark=mark), encoding="utf-8")
    document = tmp_path / "a.docx"
    subprocess.run(["pandoc", str(source), "-o", str(document)], check=True)

    assert "Capped at 40 mg." in _docx_part(document, "word/footnotes.xml")
    assert list(paragraph_text(document).values()) == ["Doses were capped."]


@needs_pandoc
@BUILDS
@pytest.mark.parametrize(
    "wrap",
    [
        pytest.param("\nevery participant.", id="plain"),
        pytest.param("\n    every participant.", id="indented"),
        pytest.param("\nin the first cohort,\nand in every participant.", id="three-lines"),
    ],
)
def test_a_wrapped_footnote_is_left_for_pandoc_to_read(
    mark: bool, wrap: str, tmp_path: Path
) -> None:
    """Round ten: a footnote hard-wrapped over its lines works on main, where #25 leaves any
    block opening `[label]:` alone, and this rule marked it for its second line, so it
    printed as text, and `[^cap]` with it, on every build. Pandoc takes the lines under a
    footnote's label into the note, and so does the rule now."""
    import subprocess

    from manuscript_guard.roundtrip import paragraph_text, tag

    source = tmp_path / "a.md"
    text = f"Doses were capped.[^cap]\n\n[^cap]: Capped at 40 mg in{wrap}\n\nAfter.\n"
    source.write_text(tag(text, "main.md", mark=mark), encoding="utf-8")
    document = tmp_path / "a.docx"
    subprocess.run(["pandoc", str(source), "-o", str(document)], check=True)

    assert "every participant." in _docx_part(document, "word/footnotes.xml")
    assert list(paragraph_text(document).values()) == ["Doses were capped.", "After."]


@needs_pandoc
def test_a_comment_opened_in_a_note_hides_nothing_after_it() -> None:
    """Round ten, on main too: `_blocks` followed a `<!--` in a footnote's text to the next
    `-->`, and left every paragraph in between unmarked, while pandoc reads a note's text by
    itself and printed them all. A strict definition is not read for raw content now."""
    import json
    import subprocess

    from manuscript_guard.roundtrip import tag

    text = (
        "Doses were capped.[^cap]\n\n[^cap]: Capped per protocol <!-- check the dose\n\n"
        "The first result paragraph.\n\nA later one, with a comment <!-- ok --> in it.\n"
    )
    read = subprocess.run(
        ["pandoc", "-f", "markdown", "-t", "json"],
        input=tag(text, "main.md"),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    paragraphs = [json.dumps(b) for b in json.loads(read.stdout)["blocks"] if b["t"] == "Para"]
    assert len(paragraphs) == 3
    assert all("mg-p-" in paragraph for paragraph in paragraphs)


@needs_pandoc
@pytest.mark.parametrize(
    "note",
    [
        pytest.param("[^cap]: Capped at 40 mg.\n[^b c] was a draft label.", id="spaced-label"),
        pytest.param("[^cap]: Capped at 40 mg.\n[^ b]: was a draft label.", id="spaced-caret"),
        pytest.param("[^cap]: Capped at 40 mg.\n\t[^b]: after a tab.", id="tab"),
        pytest.param("[^cap]: Capped at 40 mg.\n    [^b]: indented four.", id="indented"),
        pytest.param("[^cap]: Capped at 40 mg.\n[^] with no label.", id="empty-label"),
        pytest.param("[^cap]: Capped at 40 mg.\n[^b[c] with a bracket.", id="bracket"),
        pytest.param("[^cap]: Capped at 40 mg.\n[^^] with a caret.", id="caret"),
        pytest.param("[^cap]: Capped at 40 mg in\nrenal impairment,\n~ 0.3 mg/kg.", id="tilde"),
        pytest.param("[^cap]: Capped at 40 mg in\nrenal impairment,\n: 0.3 mg/kg.", id="colon"),
    ],
)
def test_a_note_takes_in_every_line_pandoc_takes_in(note: str, tmp_path: Path) -> None:
    """Round eleven: pandoc ends a note only at a line opening a note's marker - `[^`, then
    no space, tab, caret or bracket, then `]` - and a definition list's `:` or `~` changes a
    note only directly under its label. The rule refused more, so each of these notes was
    marked, and printed as text with `[^cap]`, where it works on main."""
    import subprocess

    from manuscript_guard.roundtrip import paragraph_text, tag

    source = tmp_path / "a.md"
    text = f"Doses were capped.[^cap]\n\n{note}\n\nAfter.\n"
    source.write_text(tag(text, "main.md"), encoding="utf-8")
    document = tmp_path / "a.docx"
    subprocess.run(["pandoc", str(source), "-o", str(document)], check=True)

    assert "Capped at 40 mg" in _docx_part(document, "word/footnotes.xml")
    assert list(paragraph_text(document).values()) == ["Doses were capped.", "After."]


@needs_pandoc
@pytest.mark.parametrize(
    "line",
    [
        pytest.param("[^b] was typed after it.", id="marker"),
        pytest.param("   [^b] was typed after it.", id="indented-three"),
        pytest.param("[^b`c] was typed after it.", id="backtick"),
        pytest.param("[^b]\twas typed after it.", id="tab-after"),
        pytest.param(f"[^b{chr(0xA0)}c] was typed after it.", id="no-break-space"),
    ],
)
def test_a_line_that_ends_a_note_is_not_taken_into_it(line: str) -> None:
    """Pandoc ends a note at a line opening a note's marker, with a colon or without, and
    prints that line in the body. It must reach the document with an identifier."""
    import json
    import subprocess

    from manuscript_guard.roundtrip import tag

    text = f"Doses were capped.[^cap]\n\n[^cap]: Capped at 40 mg.\n{line}\n\nAfter.\n"
    read = subprocess.run(
        ["pandoc", "-f", "markdown", "-t", "json"],
        input=tag(text, "main.md"),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    paragraphs = [json.dumps(b) for b in json.loads(read.stdout)["blocks"] if b["t"] == "Para"]
    assert any('"typed"' in paragraph for paragraph in paragraphs)
    assert all("mg-p-" in paragraph for paragraph in paragraphs)


@needs_pandoc
@pytest.mark.parametrize(
    "note",
    [
        pytest.param("[^cap]: Capped per protocol <!-- check the dose\n:::", id="div-fence-last"),
        pytest.param("[^cap]: Capped per protocol\n:::\n<!-- check the dose", id="div-fence"),
        pytest.param("[^cap]: Capped per protocol <!-- check the dose\n:", id="bare-colon"),
        pytest.param("[^cap]: Capped per protocol\n~\n<pre>", id="bare-tilde"),
        pytest.param("[^cap]: Capped per protocol <!-- check the dose\n: as agreed", id="term"),
        pytest.param("[^cap]: Capped <!-- check the dose\n:\tas agreed", id="term-tab"),
        pytest.param("[^cap]: Capped per protocol <!-- check the dose\n: ", id="term-empty"),
        pytest.param("[^cap]: Capped <!-- check the dose\n   : as agreed", id="term-indented"),
        pytest.param("[^cap]: Capped <!-- check the dose\n~ as agreed", id="term-tilde"),
    ],
)
def test_a_note_over_a_line_it_may_end_at_hides_nothing_after_it(note: str) -> None:
    """Round eleven, found refusing these lines: a `:::` line is more of a note outside a
    fenced div, and a bare `:` or `~` under the label makes it a term. Either way pandoc
    reads a `<!--` or a `<pre>` there by itself. Refused, the block was read for raw content,
    and the opener hid the paragraphs below, which pandoc prints.

    The round-4 review of #72 found the same with a definition's text under the label, `: `
    or `~ ` and more: a term and its definition, each read by itself, and two of the four
    paragraphs below went without an identifier."""
    import json
    import subprocess

    from manuscript_guard.roundtrip import tag

    text = (
        f"Doses were capped.[^cap]\n\n{note}\n\n"
        "The first result paragraph.\n\nA later one, closing --> it.\n\nThe last.\n"
    )
    read = subprocess.run(
        ["pandoc", "-f", "markdown", "-t", "json"],
        input=tag(text, "main.md"),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    paragraphs = [json.dumps(b) for b in json.loads(read.stdout)["blocks"] if b["t"] == "Para"]
    assert len(paragraphs) == 4
    assert all("mg-p-" in paragraph for paragraph in paragraphs)


def _read_tagged(text: str) -> tuple[str, list[str]]:
    """`text` as `tag` marks it, and each block pandoc reads it into, as JSON."""
    import json
    import subprocess

    from manuscript_guard.roundtrip import tag

    tagged = tag(text, "main.md")
    read = subprocess.run(
        ["pandoc", "-f", "markdown", "-t", "json"],
        input=tagged,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return tagged, [json.dumps(block) for block in json.loads(read.stdout)["blocks"]]


#: The paragraphs after a note in the next tests: a comment opened in the note, if it is
#: followed, runs to the second one.
_AFTER_A_NOTE = "\n\nThe first result paragraph.\n\nA later one, closing {close} it.\n\nThe last.\n"

_STILL_FOLLOWED = {
    "a longer block": ("[^cap]: Capped <!-- check\n: as agreed\nand a third line", "-->"),
    "a term that is no note's label": ("Capped <!-- check\n: as agreed", "-->"),
    "a label with nothing after it": ("[^cap]:\n: as agreed <!-- check", "-->"),
    "a definition after a blank line": ("[^cap]: Capped\n\n: as agreed <!-- check", "-->"),
    "a label on the block's second line": (
        "A line first.\n[^cap]: Capped <!-- check\n: as agreed", "-->",
    ),
    "a definition's indented continuation": (
        "[^cap]: Capped <!-- check\n: as agreed\n    and more", "-->",
    ),
    **{
        f"a note {shape}, {name}": (note.format(opener=opener), close)
        for shape, note in (
            ("running on", "[^cap]: Capped {opener}\n\n    more of the note."),
            ("over an underline", "[^cap]: Capped {opener}\n==="),
            ("over a table's rule", "[^cap]: Capped {opener}\nand more\n|---|---|"),
        )
        for name, opener, close in (
            ("a comment", "<!-- check", "-->"),
            ("a pre", "<pre>", "</pre>"),
            ("an environment", "\\begin{x}", "\\end{x}"),
        )
    },
}  # fmt: skip


@needs_pandoc
@pytest.mark.parametrize("shape", list(_STILL_FOLLOWED))
def test_raw_content_followed_out_of_a_note_leaves_paragraphs_pandoc_prints_unmarked(
    shape: str,
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A link or footnote definition carries no
    identifier.", "Only a note left alone, or a label made a term, is read by itself."):
    what is still followed, as on `main` - a longer block, a term that is no note's label,
    a label with nothing after `]:`, a definition after a blank line, a label on the
    block's second line, a definition's indented continuation - and a note that runs on
    into the block below, or is marked for an underline or a table's rule, with a `<!--`,
    `<pre>` or `\\begin{...}` in it. The paragraphs after it, up to the close, carry no
    identifier, and pandoc prints them."""
    note, close = _STILL_FOLLOWED[shape]
    text = f"Doses were capped.[^cap]\n\n{note}" + _AFTER_A_NOTE.format(close=close)
    _tagged, read = _read_tagged(text)
    paragraphs = [block for block in read if '"t": "Para"' in block]
    printed = [p for p in paragraphs if '"result"' in p or '"later"' in p or '"it."' in p]
    assert printed and not any("mg-p-" in p for p in printed), paragraphs
    assert "mg-p-" in paragraphs[-1] and '"last."' in paragraphs[-1]


@needs_pandoc
def test_a_comment_after_a_div_closing_in_a_note_left_alone_is_not_followed(
    tmp_path: Path,
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A link or footnote definition carries no
    identifier.", "Only a note left alone, or a label made a term, is read by itself."): a
    note left alone takes a `:::` in, which ends it inside a fenced div, and a comment opened
    after that line is not followed. `::: box` over `[^cap]: Capped`, `:::` and a `<!--` has
    the paragraphs after it, up to the one holding the `-->`, marked inside the comment,
    which pandoc does not print. Such a paragraph is never compared (`_never_compared`)."""
    note = "::: box\n\n[^cap]: Capped\n:::\n<!-- check"
    text = f"Doses were capped.[^cap]\n\n{note}" + _AFTER_A_NOTE.format(close="-->")
    _tagged, read = _read_tagged(text)
    (comment,) = [block for block in read if '"RawBlock"' in block]
    assert "The first result paragraph." in comment and comment.count("mg-p-") == 2, comment
    _never_compared(tmp_path, text, "The first result paragraph.")


def _never_compared(tmp_path: Path, text: str, words: str) -> None:
    """The paragraph opening `words` has an identifier in the source, `identified`'s, and
    none in Word, where pandoc reads it inside raw content: the import never compares it.
    A known gap (DESIGN.md, Known gaps, "`import` refuses a write the next build would not
    find again, by `tag`'s reading.", "A paragraph that never reached the document is not
    checked.")."""
    from manuscript_guard.merge import plan_import
    from manuscript_guard.roundtrip import identified

    path = tmp_path / "main.md"
    path.write_text(text, encoding="utf-8")
    known = {name: (path, w, start) for name, w, start in identified(text, "main.md")}
    (hidden,) = [name for name, (_p, w, _s) in known.items() if w.startswith(words)]
    shown = [Block((name,), w) for name, (_p, w, _s) in known.items() if name != hidden]
    plan = plan_import(known, shown, shown)
    assert hidden not in plan.reached and plan.empty, plan


@needs_pandoc
@pytest.mark.parametrize("note", ["left alone", "running on", "over a code block"])
def test_a_code_fence_wrapped_onto_a_notes_second_line_is_paired_with_the_next(
    tmp_path: Path, note: str
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A link or footnote definition carries no
    identifier.", "Only a note left alone, or a label made a term, is read by itself."), its
    last sentence: a fence wrapped onto a note's second line, which pandoc reads as text of
    the note, is paired with the next fence below, left alone or not. What lies between
    goes unmarked though pandoc prints it; or, with the next fence opening a real code
    block, a paragraph of that block is marked, the marker lands inside the code, and the
    paragraph is never compared (`_never_compared`)."""
    lines = {
        "left alone": "[^cap]: Capped\n```\n\nThe middle.\n\n```\ncode\n```",
        "running on": (
            "[^cap]: Capped\n```\n\n    more of the note.\n\nThe middle.\n\n```\ncode\n```"
        ),
        "over a code block": "[^cap]: Capped\n```\n\n```\nfirst\n\nmiddle part\n\nlast\n```",
    }[note]
    text = f"Doses were capped.[^cap]\n\n{lines}\n\nThe last.\n"
    _tagged, read = _read_tagged(text)
    if note == "over a code block":
        (code,) = [block for block in read if '"CodeBlock"' in block]
        assert "mg-p-" in code and "middle part" in code, code
        _never_compared(tmp_path, text, "middle part")
    else:
        (middle,) = [block for block in read if '"middle."' in block]
        assert '"t": "Para"' in middle and "mg-p-" not in middle, middle


@needs_pandoc
@pytest.mark.parametrize("opens", ["# Notes", "```\ncode\n```", "::: box\nInside.\n:::"])
def test_a_note_straight_under_a_heading_or_a_fence_is_never_asked_whether_it_runs_on(
    opens: str,
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A link or footnote definition carries no
    identifier.", "A note straight under a heading or a fence is not checked."): the block
    opening with a heading, a code fence or a div's is left unmarked whole, so a note on the
    line under it is never asked whether it runs on: over a blank line and an indented one it
    is not marked, where after an empty line it is. Under a line holding only a no-break
    space, the paragraph below goes into the footnote, and carries no identifier."""
    runs_on = "[^cap]: The note text.\n\n    Indented continuation."
    for gap, marked in (("\n", False), ("\n\n", True)):
        tagged, _read = _read_tagged(f"Alpha before.[^cap]\n\n{opens}{gap}{runs_on}\n\nOmega.\n")
        assert ("}[^cap]: The note text." in tagged) is marked, tagged
    spaced = f"{opens}\n[^cap]: The note text.\n{chr(0xA0)}\nParagraph below the note."
    tagged, read = _read_tagged(f"Alpha before.[^cap]\n\n{spaced}\n\nOmega.\n")
    assert "}Paragraph below" not in tagged, tagged
    (note,) = [block for block in read if '"Note"' in block]
    assert '"below"' in note, note


@needs_pandoc
def test_a_comment_opened_in_a_link_title_hides_nothing_after_it() -> None:
    """Round eleven's gap: a strict link's title is read by itself too. A `<!--` in it opens
    nothing beyond the definition."""
    import json
    import subprocess

    from manuscript_guard.roundtrip import tag

    text = (
        f"See [the registry][reg].\n\n[reg]: {REGISTRY} \"Registry <!-- draft\"\n\n"
        "The first result paragraph.\n\nA later one, with a comment <!-- ok --> in it.\n"
    )
    read = subprocess.run(
        ["pandoc", "-f", "markdown", "-t", "json"],
        input=tag(text, "main.md"),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    paragraphs = [json.dumps(b) for b in json.loads(read.stdout)["blocks"] if b["t"] == "Para"]
    assert len(paragraphs) == 3
    assert all("mg-p-" in paragraph for paragraph in paragraphs)


#: How pandoc 3.9 reads a block, and what `tag` does with it: a definition in a shape pandoc
#: can read no other way is left alone; prose is marked; and a definition written any other
#: way is marked on purpose, so it prints as text - visibly, where leaving a block unmarked
#: that pandoc prints would lose a co-author's edit to it without a word.
DEFINITION, PROSE, MARKED = "definition", "prose", "marked"

BLOCKS = [
    pytest.param(f"[reg]: {REGISTRY}", DEFINITION, id="link"),
    pytest.param(f"[reg]: {REGISTRY} \"The registry\"", DEFINITION, id="title"),
    pytest.param(f"   [reg]: <{REGISTRY}> (The registry)", DEFINITION, id="angled-title"),
    pytest.param("[^cap]: Capped at 40 mg.", DEFINITION, id="footnote"),
    pytest.param(f"[a]: {REGISTRY}\n[b]: {REGISTRY}/b", DEFINITION, id="several"),
    pytest.param(f"[a]: {REGISTRY}\n[^1]: A note.\n[^2]: Another.", DEFINITION, id="links-notes"),
    pytest.param(f"[]: {REGISTRY}", DEFINITION, id="empty-label"),
    pytest.param("[^@cap]: A note <!-- with `code` $x$", DEFINITION, id="note-with-markup"),
    pytest.param("[^or]: Adjusted, {{results.ror.point}}.", DEFINITION, id="note-with-binding"),
    # An address of several words, run together: pandoc prints nothing of these.
    pytest.param("[Methods]: patients were enrolled.", MARKED, id="prose-shaped"),
    pytest.param("[1]: Smith J, Doe A. A cohort study. Lancet. 2020;395:1.", MARKED, id="refs"),
    # A footnote's label decides it: pandoc takes the lines under it into the note.
    pytest.param("[^cap]: Capped at 40 mg,\nor 20 mg.", DEFINITION, id="note-lines"),
    pytest.param("[^cap]: Capped at 40 mg,\n    or 20 mg.", DEFINITION, id="note-indented-lines"),
    pytest.param("[^cap]: Capped at 40 mg:\n- or 20 mg.", DEFINITION, id="note-with-a-dash-line"),
    # Definitions in a shape pandoc could read another way.
    pytest.param(f"[^1]: A note.\n[a]: {REGISTRY}", MARKED, id="link-under-a-note"),
    pytest.param(f"[a [b] c]: {REGISTRY}", MARKED, id="nested-label"),
    pytest.param(f"[mail@example.org]: {REGISTRY}", MARKED, id="at-in-label"),
    pytest.param(f"[Food and Drug\nAdministration]: {REGISTRY}", MARKED, id="wrapped-label"),
    pytest.param(f"[reg]: {REGISTRY} (The registry) {{.external}}", MARKED, id="attributes"),
    pytest.param(f"[reg]: {REGISTRY}\n  'Registry'", MARKED, id="title-below"),
    pytest.param(f"[a\\]b]: {REGISTRY}", MARKED, id="escaped-bracket"),
    # Filled in after `tag` has read the line, a binding's value could make it prose.
    pytest.param(f"[reg]: {REGISTRY}/{{{{lit.agency.url}}}}", MARKED, id="binding-in-link"),
    # Prose: a line pandoc gives up on as a definition, or a line after it that it does not.
    pytest.param(f"[reg]: {REGISTRY}{chr(0xA0)}", PROSE, id="no-break-space-after"),
    pytest.param(f"{chr(0x3000)}[reg]: {REGISTRY}", PROSE, id="wide-space-before"),
    pytest.param(f'[reg]: {REGISTRY} "Registry" {{#NCT01/2020}}', PROSE, id="bad-attributes"),
    pytest.param(
        "[^1]: Adjusted for age.\n[^2]: Adjusted for sex.\n[^3] Adjusted for renal function.",
        PROSE,
        id="note-without-colon",
    ),
    pytest.param("[<!--x]: u\n[^y]: -->", PROSE, id="comment-in-label"),
    pytest.param("[a $x]: u '$'", PROSE, id="maths-in-label"),
    pytest.param("[@*key]: u", PROSE, id="wildcard-citation"),
    # Words after what pandoc takes for a title, or a bracket in the address, make it prose.
    pytest.param("[Methods]: patients (n = 200) were enrolled.", PROSE, id="words-after-title"),
    pytest.param('[Box 1]: Patients described as "frail" were excluded.', PROSE, id="quoted"),
    pytest.param('[Note]: answers were coded "yes", "(blank)"', PROSE, id="two-quotes"),
    pytest.param("[Methods]: see [reg] for the protocol.", PROSE, id="bracket-in-address"),
    pytest.param("[Note]: [see Figure 2] for this.", PROSE, id="address-is-bracketed"),
    pytest.param(f"[reg]: <{REGISTRY}> and more words", PROSE, id="words-after-address"),
    pytest.param(f"[reg]: {REGISTRY}\n(which is public) and more.", PROSE, id="title-then-words"),
    # A first line pandoc swallows, and the paragraph it reads under it.
    pytest.param(
        "[Box 1]: Definitions. Injury was an ALT above three times\nthe upper limit of normal.",
        PROSE,
        id="wrapped-prose",
    ),
    pytest.param("See [Methods] here.", PROSE, id="bracket-inside"),
    pytest.param("[Methods] describes the cohort.", PROSE, id="no-colon"),
    pytest.param(f"[reg] : {REGISTRY}", PROSE, id="space-before-colon"),
    # A definition cannot interrupt a paragraph.
    pytest.param(f"See [reg] for details.\n[reg]: {REGISTRY}", PROSE, id="second-line"),
    pytest.param("[@fictionalClassSignal2019]: a cohort of 1,200.", PROSE, id="citation"),
    pytest.param("[see @fictionalClassSignal2019]: a cohort.", PROSE, id="prefixed-citation"),
    pytest.param("[see\n@fictionalClassSignal2019]: a cohort.", PROSE, id="wrapped-citation"),
]


@BUILDS
@pytest.mark.parametrize(("block", "reads"), BLOCKS)
def test_only_a_block_of_definitions_is_left_without_an_identifier(
    block: str, reads: str, mark: bool
) -> None:
    """A paragraph keeps its identifier however it opens: with a bracket, with a citation and
    a colon, or with a line pandoc would swallow as a definition."""
    from manuscript_guard.roundtrip import tag

    tagged = tag(block, "main.md", mark=mark)
    assert (tagged == block) is (reads == DEFINITION), tagged
    assert tagged.lstrip().startswith("[]{#mg-p-") is (reads != DEFINITION), tagged


def _renders_nothing(text: str) -> bool:
    import json
    import subprocess

    read = subprocess.run(
        ["pandoc", "-f", "markdown", "-t", "json"],
        input=text,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return json.loads(read.stdout)["blocks"] == []


@needs_pandoc
@pytest.mark.parametrize(("block", "reads"), BLOCKS)
def test_what_is_left_unmarked_renders_nothing(block: str, reads: str) -> None:
    """The readings above are pandoc's, and the property that matters is checked on the
    artefact. A block left without an identifier renders nothing, so no paragraph goes
    without one; a marked block renders something, so its identifier reaches Word."""
    from manuscript_guard.roundtrip import tag

    tagged = tag(block, "main.md")
    assert tagged != block or _renders_nothing(block), "a paragraph went without an identifier"
    assert _renders_nothing(block) is (reads != PROSE)
    assert _renders_nothing(tagged) is (reads == DEFINITION)


@pytest.mark.parametrize(
    "space",
    [chr(0xA0), chr(0x3000), chr(12), chr(0x2028)],
    ids=["no-break", "full-width", "form-feed", "line-separator"],
)
def test_a_definition_under_a_line_pandoc_does_not_take_for_blank_is_no_definition(
    space: str,
) -> None:
    """A line holding only a no-break or full-width space, or a form feed, separates blocks
    in `tag` and not to pandoc, which reads it and the definition under it as a paragraph.
    `_blocks` leaves both sides of such a line unmarked on its own account; the definition
    rule must not be what does it, or it would still do it if that rule were relaxed."""
    from manuscript_guard.roundtrip import _definitions

    assert not _definitions(f"[reg]: {REGISTRY}", f"\n\n{space}\n", "\n\nIt")
    assert _definitions(f"[reg]: {REGISTRY}", "\n\n", "\n\nIt")


@needs_pandoc
@pytest.mark.parametrize(
    "space", [chr(0xA0), chr(0x3000), chr(12)], ids=["no-break", "full-width", "form-feed"]
)
def test_a_definition_under_an_empty_line_below_a_line_of_spaces_is_left_alone(
    space: str, tmp_path: Path
) -> None:
    """Only the line directly above counts. With such a line and then an empty one, the
    definition starts a block to pandoc; judged by the whole run, it was marked, printed as
    text, and its link resolved nowhere."""
    import subprocess

    from manuscript_guard.roundtrip import tag

    text = f"See [reg] for details.\n\n{space}\n\n[reg]: {REGISTRY}\n"
    tagged = tag(text, "main.md")
    assert tagged.endswith(f"\n\n[reg]: {REGISTRY}\n"), tagged
    source = tmp_path / "a.md"
    source.write_text(tagged, encoding="utf-8")
    subprocess.run(["pandoc", str(source), "-o", str(tmp_path / "a.docx")], check=True)
    rels = _docx_part(tmp_path / "a.docx", "word/_rels/document.xml.rels")
    assert f'Target="{REGISTRY}"' in rels


@needs_pandoc
@pytest.mark.parametrize(
    ("between", "runs_on"),
    [
        pytest.param(f"\n{chr(0xA0)}\n", True, id="no-break"),
        pytest.param(f"\n{chr(0x3000)}\n", True, id="full-width"),
        pytest.param(f"\n{chr(12)}\n", True, id="form-feed"),
        pytest.param(f"\n\n    {chr(0xA0)}\n", True, id="indented-no-break"),
        pytest.param(f"\n\n\t{chr(0x3000)}\n", True, id="tab-full-width"),
        pytest.param(f"\n\n{chr(0xA0)}\n", False, id="blank-then-no-break"),
        pytest.param(f"\n\n   {chr(0xA0)}\n", False, id="blank-then-three-spaces"),
        pytest.param(f"\n\n    {chr(0xA0)}\n\n", False, id="indented-no-break-between-blanks"),
    ],
)
def test_no_identifier_goes_into_a_note_over_a_line_pandoc_does_not_take_for_blank(
    between: str, runs_on: bool
) -> None:
    """A note runs on through every line pandoc does not take for blank, and past a blank
    line into an indented one. Under a line holding only a no-break or full-width space -
    directly, or indented after a blank line - the next paragraph went into the footnote,
    and its identifier with it, where `import` never looks. `_blocks` leaves both sides of
    such a line unmarked; the note rule declines such a note on its own account too."""
    import json
    import subprocess

    from manuscript_guard.roundtrip import _around, _definitions, tag

    text = f"Doses were capped.[^cap]\n\n[^cap]: Capped at 40 mg.{between}It was rare.\n"
    pieces = re.split(r"(\n\s*\n)", text)
    note = next(i for i, piece in enumerate(pieces) if piece.startswith("[^cap]"))
    assert _definitions(pieces[note], *_around(pieces, note)) is not runs_on
    read = subprocess.run(
        ["pandoc", "-f", "markdown", "-t", "json"],
        input=tag(text, "main.md"),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    blocks = json.loads(read.stdout)["blocks"]
    notes: list[dict] = []

    def gather(node: object) -> None:
        if isinstance(node, dict):
            if node.get("t") == "Note":
                notes.append(node)
            for value in node.values():
                gather(value)
        elif isinstance(node, list):
            for value in node:
                gather(value)

    gather(blocks)
    assert not any("mg-p-" in json.dumps(note) for note in notes), "an identifier went in"
    # Where the rule says the note ends, pandoc must agree: the paragraph stays in the body.
    assert runs_on or not any("rare" in json.dumps(note) for note in notes)


@needs_pandoc
@pytest.mark.parametrize(
    "indented",
    [
        pytest.param(f"    {chr(0x200B)}", id="zero-width-space"),
        pytest.param(f"\t{chr(0x2060)}", id="tab-word-joiner"),
        pytest.param(f"  \t{chr(0xFEFF)}", id="spaces-tab-byte-order-mark"),
        pytest.param(f"    {chr(0xAD)}", id="soft-hyphen"),
        pytest.param("    More about it.\n", id="second-paragraph"),
    ],
)
def test_a_note_over_an_indented_block_prints_as_text(indented: str) -> None:
    """After a blank line, a line indented four columns is the note's next paragraph, and
    the unindented lines under it are more of it. A zero-width character is no whitespace
    to Python, so a line holding only one, indented, opened the next block; the note went
    unmarked, and the paragraph under that line left the body for the footnote with nothing
    to show. The note is now marked, and prints as text. Visible, not mended: pandoc sets
    the indented line apart as code, and a paragraph straight under it has no identifier.
    A note of several paragraphs is marked the same way."""
    import json
    import subprocess

    from manuscript_guard.roundtrip import tag

    text = f"Doses were capped.[^cap]\n\n[^cap]: Capped at 40 mg.\n\n{indented}\nIt was rare.\n"
    tagged = tag(text, "main.md")
    assert re.search(r"\[\]\{#mg-p-[^}]+\}\[\^cap\]:", tagged)
    read = subprocess.run(
        ["pandoc", "-f", "markdown", "-t", "json"],
        input=tagged,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    shown = read.stdout
    assert '"t":"Note"' not in shown.replace(" ", "")
    paragraphs = [json.dumps(b) for b in json.loads(shown)["blocks"] if b["t"] == "Para"]
    assert any("Capped" in paragraph and "mg-p-" in paragraph for paragraph in paragraphs)
    assert any("rare" in paragraph for paragraph in paragraphs)


@needs_pandoc
@pytest.mark.parametrize(
    "between",
    [
        pytest.param("\n\n", id="empty-line"),
        pytest.param("\n\n   ", id="next-indented-three"),
        pytest.param("\n  \n\n", id="spaces-then-empty"),
        pytest.param("\n\n\t\n", id="tab-only-line"),
    ],
)
def test_a_note_a_blank_line_ends_is_left_alone(between: str) -> None:
    """The direction whose failure is silent, judged by pandoc: a note left unmarked must be
    a note, and what follows it must stay in the body with its identifier. A blank line ends
    a note unless the line after it is indented four columns."""
    import json
    import subprocess

    from manuscript_guard.roundtrip import tag

    text = f"Doses were capped.[^cap]\n\n[^cap]: Capped at 40 mg.{between}It was rare.\n"
    tagged = tag(text, "main.md")
    assert "\n\n[^cap]: Capped at 40 mg." in tagged
    read = subprocess.run(
        ["pandoc", "-f", "markdown", "-t", "json"],
        input=tagged,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    blocks = json.loads(read.stdout)["blocks"]
    notes: list[str] = []

    def gather(node: object) -> None:
        if isinstance(node, dict):
            if node.get("t") == "Note":
                notes.append(json.dumps(node))
            for value in node.values():
                gather(value)
        elif isinstance(node, list):
            for value in node:
                gather(value)

    gather(blocks)
    assert any("Capped" in note for note in notes)
    assert not any("rare" in note for note in notes)
    paragraphs = [json.dumps(b) for b in blocks if b["t"] == "Para"]
    assert any("rare" in paragraph and "mg-p-" in paragraph for paragraph in paragraphs)


@needs_pandoc
@pytest.mark.parametrize("lead", ["\t", "    "], ids=["tab", "four-spaces"])
def test_a_note_ending_a_file_does_not_take_in_the_next_file(project: Path, lead: str) -> None:
    """Review of #64: `tag` judges a note by the end of its own file, where nothing follows,
    and the build joined the files with blank lines alone. A note ending one file then took
    in the next file's first paragraph when that opened indented, and a co-author's edit to
    it was dropped with nothing said. An empty div between files ends it; the paragraph is
    code to pandoc then, as any block opening indented is."""
    main_md = project / "manuscript" / "main.md"
    text = main_md.read_text(encoding="utf-8").replace("None declared.", "None declared.[^end]")
    main_md.write_text(f"{text.rstrip()}\n\n[^end]: A closing note.\n", encoding="utf-8")
    (project / "manuscript" / "zz_extra.md").write_text(
        f"{lead}Extra paragraph from the next file.\n", encoding="utf-8"
    )

    document = built(project)
    notes = _docx_part(document, "word/footnotes.xml")
    assert "A closing note." in notes
    assert "Extra paragraph" not in notes
    assert "Extra paragraph" in _docx_part(document, "word/document.xml")


@needs_pandoc
def test_a_comment_left_open_hides_nothing_past_its_file(project: Path) -> None:
    """Round nine: the files were first joined with a comment, and its `-->` closed a `<!--`
    left open earlier in the file, so every paragraph after it in that file vanished from
    the document, with nothing reported. Joined by an empty div, they print, the stray
    `<!--` with them, as they did before."""
    main_md = project / "manuscript" / "main.md"
    text = main_md.read_text(encoding="utf-8").rstrip()
    main_md.write_text(
        f"{text}\n\nPara two <!-- to check later\n\nPara three stays.\n", encoding="utf-8"
    )
    (project / "manuscript" / "zz_extra.md").write_text("Next file.\n", encoding="utf-8")

    body = _docx_part(built(project), "word/document.xml")
    assert "Para three stays." in body
    assert "Next file." in body


def test_tag_and_tagged_paragraphs_name_the_same_blocks(project: Path) -> None:
    """`tag` marks the document and `tagged_paragraphs` names what `import` looks up. Read
    from the stripped block in one and the raw block in the other, a definition ending in a
    no-break space was marked in the document and unknown on disk; so it would be if one
    of them stopped asking what stands above a definition."""
    from manuscript_guard.contracts import load_project
    from manuscript_guard.roundtrip import tag, tagged_paragraphs

    text = "\n\n".join(param.values[0] for param in BLOCKS)
    text += f"\n\n{chr(0x3000)}\n\n[later]: {REGISTRY}"
    text += f"\n\n{chr(0x3000)}\n[late]: {REGISTRY}"
    text += f"\n\n[^runs]: A note.\n{chr(0xA0)}\nIt runs on.\n"
    text += f"\n\n[^deep]: A note.\n\n    {chr(0xA0)}\nIt runs on."
    text += f"\n\n[^zero]: A note.\n\n    {chr(0x200B)}\nIt runs on."
    text += f"\n\n[^ends]: A note.\n\n{chr(0xA0)}\nIt starts afresh.\n"
    (project / "manuscript" / "definitions.md").write_text(text, encoding="utf-8")
    loaded, _report = load_project(project)
    known = {
        name
        for name, (path, _text, _start) in tagged_paragraphs(loaded).items()
        if path.name == "definitions.md"
    }
    tagged = tag(text, "definitions.md")
    marked = set(re.findall(r"\[\]\{#(mg-p-[^}]+)\}", tagged))
    assert marked == known
    # Every block of `BLOCKS` is marked as it is on its own - a `<!--` in one note's text hid
    # sixteen blocks after it - but the last, beside the full-width space that follows it;
    # and of the notes after, only the one over an indented zero-width space.
    alone = sum(reads != DEFINITION for _block, reads in (p.values for p in BLOCKS))
    last = BLOCKS[-1].values[0]
    assert len(marked) == alone - (tag(last, "definitions.md") != last) + 1
    # Beside a line pandoc does not take for blank nothing is marked, the definitions and
    # notes there included; the note over a blank line and an indented zero-width space runs
    # on into it, and is marked.
    for untouched in ("[later]", "[late]", "[^runs]", "[^deep]", "[^ends]"):
        assert f"}}{untouched}" not in tagged, untouched
    assert re.search(r"\[\]\{#mg-p-[^}]+\}\[\^zero\]", tagged)


FENCE = "`" * 3

#: Blocks a marker would rewrite, or would sit in only part of. The reasons, and pandoc's own
#: verdict on each, are in `tests/test_pandoc_agreement.py`; this copy runs without pandoc.
NOT_PARAGRAPHS = {
    "bullet list": "- item one\n- item two",
    "numbered list": "1. first\n2. second",
    "numbered list in parentheses": "(1) first",
    "capital letters with two spaces": "A.  first",
    "capital roman numerals": "II. first",
    "example list": "(@) first",
    "block quote": "> quoted",
    "line block": "| line one\n| line two",
    "pipe table": "| a | b |\n|---|---|\n| 1 | 2 |",
    "pipe table without edges": "a | b\n--|--\n1 | 2",
    "grid table": "+---+---+\n| a | b |\n+===+===+",
    "table caption": "Table: Cap",
    "definition list": "Term\n: definition",
    "definition": ":   definition",
    "setext heading": "Title\n=====",
    "thematic break": "***",
    "footnote definition": "[^1]: A footnote.",
    "figure": "![A figure](fig.png){width=50%}",
    "indented code": "    code line",
    "html block": "<div>\nhello\n</div>",
    "html comment": "<!-- a note -->",
    "paragraph interrupted by a fence": f"text\n{FENCE}\ncode\n{FENCE}",
    "paragraph interrupted by an html block": "text\n<table>\n</table>",
    "paragraph closing a fenced div": "Inner paragraph here.\n:::",
    "continuation followed by a nested list": "  Matched on:\n  - age\n- Drugs were mapped.",
    "continuation followed by the next item": "   cont\n3. three",
    "figure with brackets two deep": "![Caption^[Source: [@k].]](f.png)",
    "figure with a parenthesis in its path": "![A](fig(1).png)",
    "page break": "\\newpage",
    "latex environment after a paragraph's first line": "text\n\\begin{x}\nrow\n\\end{x}",
    "latex environment opened mid-line": "text \\begin{x}\nrow\n\\end{x} more",
    "latex environment written with a space": "text\n\\begin {table}\nrow\n\\end{table}",
    "display math inside a paragraph": "The model is\n$$\ny = a + bx\n$$\nwhere b is the slope.",
    "a block html tag mid-line": "In women. <div>See the note.</div> Weaker in men.",
    "html block inside a list item's continuation": "  para\n    <div>\n    x\n    </div>",
    "a raw tex argument left open": "The signal \\footnote{In the sensitivity analysis.",
    "a raw tex argument closed": "And in the restricted cohort.} in both periods.",
    "a definition inside a list item's continuation": "  para\n    : def",
    "example list without parentheses": "@good. second",
    "a capital and a period alone": "A.",
    "a valid roman numeral": "mix. up",
}

#: Prose that opens like a block and is not one, to pandoc.
PARAGRAPHS = {
    "an initial": "C. difficile was isolated.",
    "a decimal": "1.5 mg was given.",
    "a negative number": "-5 is below zero.",
    "a plus-minus": "+/- two units.",
    "emphasis": "*Emphasis* opens this.",
    "inline html": "<span>x</span> text.",
    "an autolink": "<https://example.org> is a link.",
    "a dash on a later line": "text\n- not a list",
    "a word made of roman letters": "dim. lights were used.",
    "a less-than before a word": "Values <LOQ were imputed as half the limit.",
    "an inline tag mid-line": "The <em>adjusted</em> estimate was lower.",
    "balanced braces": "The set {a, b} and a binding {{results.ror.point}} were used.",
}


RULED = {
    "three rows": (
        "---------- ----------\n Drug      Signal\n---------- ----------\nWarfarin   Bleeding\n\n"
        "Apixaban   Bleeding\n\nHeparin    HIT\n---------- ----------"
    ),
    "caption straight under": (
        "---------- ----------\n Drug      Signal\n---------- ----------\nWarfarin   Bleeding\n\n"
        "Apixaban   Bleeding\n\nHeparin    HIT\n---------- ----------\nTable: Caption."
    ),
    "colon caption straight under": (
        "---------- ----------\n Drug      Signal\n---------- ----------\nWarfarin   Bleeding\n\n"
        "Apixaban   Bleeding\n\nHeparin    HIT\n---------- ----------\n: Caption."
    ),
    "first column two dashes wide": (
        "-- ---------- ----------\n#  Drug       Signal\n-- ---------- ----------\n"
        "1  Warfarin   Bleeding\n\n2  Apixaban   Bleeding\n\n3  Heparin    HIT\n"
        "-- ---------- ----------"
    ),
    "yaml closed by dots": "---\ntitle: x\nabstract: |\n  a\n\n  b\n...",
    "yaml whose first key is table": "---\ntable: x\nabstract: |\n  a\n\n  b\n...",
    "yaml opening on a comment": "---\n# a comment\nkey: value\n\nother: value\n...",
    "yaml opening on a quoted key": '---\n"key": value\n\nother: value\n...',
    "yaml closing in the middle of a block": (
        "---\ntitle: x\n\nsubtitle: y\n\nabstract: z\n---\nPara A right after."
    ),
    "yaml closing on dots in the middle of a block": (
        "---\ntitle: x\n\nsubtitle: y\n\nabstract: z\n...\nPara A right after."
    ),
    "yaml that is not a mapping, which pandoc reads as prose": (
        "---\n# Afterword\n\nThe signal was strong.\n\nIt held, and then\n..."
    ),
    "yaml with an impossible date": "---\ndate: 2026-02-30\n\nnote: revised\n...",
    "yaml example inside a comment before real yaml": (
        "<!--\n---\nk: v\n\nj: w\n-->\n\n---\ntitle: x\n\nsubtitle: y\n..."
    ),
    "yaml pandoc gives up on, stopping on a later yaml opener": (
        "---\nText under.\n\n------\n\nMore.\n\n---\ntitle: x\n\nsubtitle: y\n..."
    ),
    "yaml given up on whose stop of dots opens a block": (
        "---\n- item\n\n...\nMore.\n\nAfter the list.\n\n---\ntitle: x\n..."
    ),
    "a rule over text, then a headed table's underline with rows under it": (
        "---\nText under.\n\nPara A.\n\n  Drug     Signal\n--------  --------\n"
        "Warfarin  Bleeding\n\nAfter the table.\n\nMethods\n-------"
    ),
    "yaml given up on, stopping on a yaml opener, then a later rule": (
        "---\nText under.\n\nPara A.\n\n---\ntitle: x\n...\n\nPara C.\n\n-----"
    ),
    "a rule over text, then a line of two dashes": "---\nText under.\n\nPara A.\n\n--",
    "a one-block headless table with its caption straight under, then a setext heading": (
        "----------  ----------\nWarfarin    Bleeding\nApixaban    Bleeding\n"
        "----------  ----------\nTable: Signals.\n\nWe found two.\n\nBoth bleed.\n\n"
        "Discussion\n----------"
    ),
    "first column one dash wide": (
        "- ---------- ----------\n#  Drug       Signal\n- ---------- ----------\n"
        "1  Warfarin   Bleeding\n\n2  Apixaban   Bleeding\n\n3  Heparin    HIT\n"
        "- ---------- ----------"
    ),
    "headless, first column one dash wide": (
        "-   ----------  ----------\na   Warfarin    Bleeding\n\nb   Apixaban    Bleeding\n\n"
        "c   Heparin     HIT\n-   ----------  ----------"
    ),
    "a table opened by two dashes, then a setext heading": (
        "--\nA note.\n\nPara A.\n\nMethods\n-------"
    ),
    "a multiline table with a paragraph straight under its closing rule": (
        "---------- ----------\n Drug      Signal\n---------- ----------\nWarfarin   Bleeding\n\n"
        "Apixaban   Bleeding\n\nHeparin    HIT\n---------- ----------\nListed above."
    ),
    "yaml longer than four thousand characters": (
        "---\ntitle: x\nabstract: |\n  " + "\n\n  ".join(["word " * 300] * 4) + "\n..."
    ),
    "yaml example inside a code fence before real yaml": (
        f"{FENCE}\n\n---\nk: v\n\nj: w\n{FENCE}\n\n---\ntitle: x\n\nsubtitle: y\n..."
    ),
    "a table whose header has a colon, with a row of dots": (
        "---\nRatio (a:b)    Value\n-------------- -----\nFirst          1.2\n\n"
        "Second         2.3\n...\n\nThird          3.4\n\nFourth         4.5\n"
        "--------------------"
    ),
    "a table whose header starts with a hash, with a row of dots": (
        "---\n# of reports   Value\n-------------- -----\nFirst          1.2\n\n"
        "Second         2.3\n...\n\nThird          3.4\n\nFourth         4.5\n"
        "--------------------"
    ),
    "a row reading dots": (
        "---------- ----------\n Drug      Signal\n---------- ----------\nWarfarin   Bleeding\n"
        "            ...\n\nApixaban   Bleeding\n\nHeparin    HIT\n---------- ----------"
    ),
    "a top rule over a line holding only a no-break space": (
        "----------  ----------\n\N{NO-BREAK SPACE}\n----------  ----------\n"
        "Warfarin    Bleeding\n\nApixaban    Bleeding\n\nHeparin     HIT\n"
        "----------  ----------"
    ),
    "a table, a line of dashes that opens nothing, then text": (
        "----------  ----------\nWarfarin    Bleeding\n\nApixaban    Bleeding\n\n"
        "Heparin     HIT\n----------  ----------\n----------\nText after."
    ),
    **{
        f"a table straight under {name}": (
            f"{above}\n----------  ----------\nWarfarin    Bleeding\n\nApixaban    Bleeding\n\n"
            f"Heparin     HIT\n----------  ----------{closer}"
        )
        for name, above, closer in (
            ("a div fence", "::: {#tbl-a}", "\n:::"),
            ("an ATX heading", "## Table 1", ""),
            ("an HTML comment", "<!-- the signals -->", ""),
            ("a div tag", '<div class="x">', "\n</div>"),
            ("a setext heading", "Table 1\n=======", ""),
            ("a setext heading underlined with dashes", "Table 1\n-------", ""),
            ("a code block", f"{FENCE}\ncode\n{FENCE}", ""),
            ("a yaml block", "---\ntitle: x\n---", ""),
            ("a pipe table", "| a | b |\n|---|---|\n| 1 | 2 |", ""),
            ("a yaml block closed by dots", "---\ntitle: x\n...", ""),
            ("a comment's closing line", "<!-- a\nnote -->", ""),
            ("the end of an environment", "\\begin{landscape}\n\\end{landscape}", ""),
            ("a grid table", "+---+---+\n| a | b |\n+---+---+", ""),
            ("a pipe table without outer pipes", "a | b\n--|--\n1 | 2", ""),
            ("a heading of seven hashes", "####### x", ""),
        )
    },
    # A single run of dashes opens a table here too, where under a heading it is a setext
    # underline.
    **{
        f"a one-column table straight under {name}": (
            f"{above}\n----------\nWarfarin\n\nApixaban\n\nHeparin\n----------{closer}"
        )
        for name, above, closer in (
            ("a div tag", '<div class="x">', "\n</div>"),
            ("a comment's closing line", "<!-- a\nnote -->", ""),
            ("the end of an environment", "\\begin{landscape}\n\\end{landscape}", ""),
            ("a pipe table without outer pipes", "a | b\n--|--\n1 | 2", ""),
            ("a code block", f"{FENCE}\ncode\n{FENCE}", ""),
        )
    },
    "a table opening in the block where another ends, under a heading": (
        "---------- ----------\n Drug      Signal\n---------- ----------\nWarfarin   Bleeding\n\n"
        "Apixaban   Bleeding\n---------- ----------\n## Table 2\n----------  ----------\n"
        "Rivaroxaban Bleeding\n\nEdoxaban    Bleeding\n\nDabigatran  Bleeding\n"
        "----------  ----------"
    ),
    "two table divs back to back": (
        "::: {#tbl-a}\n----------  ----------\nWarfarin    Bleeding\n\nApixaban    Bleeding\n"
        "----------  ----------\n:::\n::: {#tbl-b}\n----------  ----------\nHeparin     HIT\n\n"
        "Edoxaban    Bleeding\n\nDabigatran  Bleeding\n----------  ----------\n:::"
    ),
    "a table opening in the block where another ends, under a comment": (
        "---------- ----------\n Drug      Signal\n---------- ----------\nWarfarin   Bleeding\n\n"
        "Apixaban   Bleeding\n---------- ----------\n<!-- next -->\n----------  ----------\n"
        "Heparin     HIT\n\nEdoxaban    Bleeding\n\nDabigatran  Bleeding\n"
        "----------  ----------"
    ),
    "a table straight under yaml that holds a blank line": (
        "---\ntitle: x\n\nsubtitle: y\n---\n----------  ----------\nWarfarin    Bleeding\n\n"
        "Apixaban    Bleeding\n\nHeparin     HIT\n----------  ----------"
    ),
    "caption with no space after the colon": (
        "---------- ----------\n Drug      Signal\n---------- ----------\nWarfarin   Bleeding\n\n"
        "Apixaban   Bleeding\n\nHeparin    HIT\n---------- ----------\n:Caption."
    ),
}


@pytest.mark.parametrize("name", sorted(RULED))
def test_no_marker_inside_a_table_or_yaml_across_blank_lines(name: str) -> None:
    """A multiline table's rows are separated by blank lines, so its middle rows look like
    paragraphs. Marked, the identifier printed into a cell, or became a bookmark on one cell
    that `import` spliced over the whole row."""
    from manuscript_guard.roundtrip import tag

    tagged = tag(f"Before.\n\n{RULED[name]}\n\nAfter.\n", "main.md")
    assert re.findall(r"\[\]\{#mg-p-[^}]+\}(\S*)", tagged) == ["Before.", "After."], tagged


def test_yaml_closed_in_its_own_block_hides_nothing_after_it() -> None:
    """A YAML block that ends in the block it opened has nothing after it to hide. Read as
    left open, it fell back to the next line of dashes, and the paragraphs up to a setext
    heading lost their identifiers."""
    from manuscript_guard.roundtrip import tag

    text = "Intro.\n\n---\ntitle: x\n...\n\nPara one.\n\nPara two.\n\nMethods\n-------\n\nP3.\n"
    marked = re.findall(r"\[\]\{#mg-p-[^}]+\}(\S*)", tag(text, "main.md"))
    assert marked == ["Intro.", "Para", "Para", "P3."]
    # Nothing but a comment, or a null, is empty metadata to pandoc, not something it gives
    # up on.
    for body in ("# a private note", "null", "~"):
        note = f"Intro.\n\n---\n{body}\n...\n\nPara one.\n\nPara two.\n\nResults\n-------\n"
        marked = re.findall(r"\[\]\{#mg-p-[^}]+\}(\S*)", tag(note + "\nAfter.\n", "main.md"))
        assert marked == ["Intro.", "Para", "Para", "After."], body


def test_a_no_break_space_line_away_from_a_rule_does_not_stretch_a_table() -> None:
    """Only a no-break-space line straight under a block's last line is text after it. One
    further down counted too, and a paragraph pandoc reads as a paragraph lost its
    identifier to a table that had already ended."""
    from manuscript_guard.roundtrip import tag

    text = (
        "Intro.\n\n----------  ----------\nWarfarin    Bleeding\n----------  ----------\n\n"
        " \nPara A.\n\nPara B.\n\nHead\n----\n\nEnd.\n"
    )
    marked = re.findall(r"\[\]\{#mg-p-[^}]+\}(\S*)", tag(text, "main.md"))
    assert "Para" in marked and "End." in marked, marked


def test_a_line_of_dashes_under_prose_or_a_list_item_opens_no_table() -> None:
    """Mid-block, pandoc opens a table straight under a heading or a fence, but not under
    prose, a list item, a quote, a definition, a caption, a TeX command, an image or a
    one-line reference definition, and not under a heading or a one-line comment when the
    dashes are a single run: that is a setext underline. The rows after such a line are
    paragraphs to pandoc, and keep their identifiers."""
    from manuscript_guard.roundtrip import tag

    two_runs, one_run = "----------  ----------", "----------"
    for above, rule in (
        ("Some text.", two_runs),
        ("P(A|B) was high.", two_runs),
        ("- item", two_runs),
        ("> quoted", two_runs),
        ("Term\n:   definition", two_runs),
        ("Table: Signals.", two_runs),
        ("\\newpage", two_runs),
        ("![Figure](f.png)", two_runs),
        ("[a]: https://example.org", two_runs),
        ("## Title", one_run),
        ("<!-- a note -->", one_run),
    ):
        text = (
            f"Intro.\n\n{above}\n{rule}\nWarfarin    Bleeding\n\n"
            f"Apixaban    Bleeding\n\nHeparin     HIT\n{rule}\n\nAfter.\n"
        )
        marked = re.findall(r"\[\]\{#mg-p-[^}]+\}(\S*)", tag(text, "main.md"))
        assert "Apixaban" in marked, (above, marked)


@pytest.mark.parametrize("dashes", ["---", "--"])
def test_a_block_opening_on_dashes_hides_paragraphs_pandoc_reads_as_paragraphs(
    dashes: str,
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A block that opens on a line of dashes is taken
    for a table whatever surrounds it"): with text straight under it, the line opens a table
    to `tag` down to the next line of dashes, inside a list item, inside a fenced div after
    a blank line and after a no-break-space line inside a paragraph, where pandoc reads the
    paragraphs between as paragraphs; they go unmarked. `check` and the build refuse the
    line, `rule-opens-a-block`. With a blank line under it, the line is a rule and hides
    nothing."""
    from manuscript_guard.build.assemble import rule_findings
    from manuscript_guard.roundtrip import tag

    rows = f"{dashes}\nText under.\n\nPara A.\n\nPara B.\n\n{dashes}"
    for text in (
        f"Intro.\n\n- item one\n\n  {rows}\n\nAfter.\n",
        f"Intro.\n\n::: note\n\n{rows}\n\n:::\n\nAfter.\n",
        f"Intro.\n\nSome text\n\N{NO-BREAK SPACE}\n{rows}\n\nAfter.\n",
    ):
        marked = re.findall(r"\[\]\{#mg-p-[^}]+\}(\S*)", tag(text, "main.md"))
        assert marked == ["Intro.", "After."], (text, marked)
        assert [f.line for f in rule_findings(Path("main.md"), text)] == [5], text
    ruled = f"Intro.\n\n{dashes}\n\nText under.\n\nPara A.\n\nPara B.\n\n{dashes}\n\nAfter.\n"
    marked = re.findall(r"\[\]\{#mg-p-[^}]+\}(\S*)", tag(ruled, "main.md"))
    assert marked == ["Intro.", "Text", "Para", "Para", "After."]


#: YAML pandoc tries and gives up on quietly, a blank line inside it.
_GIVEN_UP = "---\ntitle: x\n\nNote, the value: held.\n..."


@pytest.mark.parametrize(
    "layout",
    [f"{FENCE}\ncode\n{FENCE}\n{_GIVEN_UP}",
     f"----------  ----------\nWarfarin    Bleeding\n----------  ----------\n{_GIVEN_UP}",
     f"::: note\n{_GIVEN_UP}\n:::"],
    ids=["after-a-fence", "under-a-table-s-closing-rule", "inside-a-div"],
)  # fmt: skip
def test_yaml_opened_mid_block_is_not_followed_and_its_marker_fails_the_build(
    layout: str,
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A YAML block in the body is followed only where a
    block starts with it"): a `---` straight after a code fence, under a table's closing
    rule or inside a fenced div with no blank line before it is not followed, so `tag` marks
    a line inside the YAML pandoc tries, and pandoc then fails on the text it read before.
    The other side: the same YAML opening a block is followed, and nothing in it is marked."""
    from manuscript_guard.roundtrip import tag

    text = f"Intro.\n\n{layout}\n\nAfter.\n"
    tagged = tag(text, "main.md")
    opener = tagged.rindex("---\n", 0, tagged.index("title: x"))
    inside = tagged[opener : tagged.index("...", opener)]
    assert "[]{#mg-p-" in inside, tagged
    if PANDOC:
        import subprocess

        def reads(markdown: str) -> int:
            return subprocess.run(
                ["pandoc", "-f", "markdown", "-t", "native"], input=markdown.encode("utf-8"),
                capture_output=True, timeout=60,
            ).returncode  # fmt: skip

        assert reads(text) == 0 and reads(tagged) != 0
    alone = tag(f"Intro.\n\n{_GIVEN_UP}\n\nAfter.\n", "main.md")
    assert re.findall(r"\[\]\{#mg-p-[^}]+\}(\S*)", alone) == ["Intro.", "After."]


@needs_pandoc
def test_yaml_opened_in_one_file_and_stopped_in_the_next_is_tagged_apart_and_refused(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A YAML block in the body is followed only where a
    block starts with it"): each file is tagged on its own, so an attempt opening at the end
    of `main.md` hides nothing of the next file, whose paragraph is marked; the build
    refuses the line that opens it, `rule-opens-a-block`."""
    from manuscript_guard.cli import main
    from manuscript_guard.roundtrip import tag

    opening, next_file = "---\nA note opens here.\n", "The next file opens with this.\n\n---\n"
    assert not re.search(r"\[\]\{#mg-p-", tag(f"Intro.\n\n{opening}", "main.md").split("---")[1])
    assert tag(next_file, "2_more.md").startswith("[]{#mg-p-")
    source = project / "manuscript" / "main.md"
    source.write_text(source.read_text(encoding="utf-8") + f"\n{opening}", encoding="utf-8")
    source.with_name("2_more.md").write_text(f"{next_file}\nAnd closes.\n", encoding="utf-8")
    capsys.readouterr()
    assert main(["build", str(project), "--offline", "--skip-checks"]) == 1
    out = capsys.readouterr().out
    assert "a line of dashes with a line directly above or under it" in out, out
    assert "> A note opens here." in out, out


def test_a_span_ending_in_a_table_s_first_block_still_hides_its_rows() -> None:
    """A line taken for a table's opener that pandoc does not read as one starts a span
    pandoc does not have. Run on to the next table, it ended on that table's header
    underline, and the block it ended in was read only for tables opening further down it,
    not on its own first line: the real table went unfollowed and its rows were marked.
    The block a span ends in is now read as any block is, below its first line when it
    starts inside code. DESIGN.md lists the layouts this still misses."""
    from manuscript_guard.roundtrip import tag

    headed = (
        "---------- ----------\n Drug      Signal\n---------- ----------\nWarfarin   Bleeding\n\n"
        "Apixaban   Bleeding\n\nHeparin    HIT\n---------- ----------"
    )
    for before in (
        "|x| was large.\n----------  ----------\nText.",
        "Text\n...\n----------  ----------\nMore.",
        "Results <!-- to check -->\n-----------------------------\nWe found three signals.",
        "The flow was A -->\n----------  ----------\nx  y",
        "Text\n++\n----------\nMore.",
    ):
        # The table under a caption, or straight under the close of code with a blank
        # line in it, where the block the span ends in starts inside the code.
        for between in ("Table: Signals.\n\n", f"{FENCE}r\nx <- 1\n\ny <- 2\n{FENCE}\n"):
            text = f"Intro.\n\n{before}\n\n{between}{headed}\n\nAfter.\n"
            marked = re.findall(r"\[\]\{#mg-p-[^}]+\}(\S*)", tag(text, "main.md"))
            assert "Apixaban" not in marked and "Heparin" not in marked, (before, marked)


def test_code_that_looks_like_an_opener_hides_nothing_after_its_close() -> None:
    """A block that starts inside code is read for tables opening below its first line,
    not on it: that line is code, and read as an opener it hid the paragraphs after the
    code down to the next line of dashes. A code line further down that looks like one
    still counts, which only hides more."""
    from manuscript_guard.roundtrip import tag

    text = (
        f"Intro.\n\n{FENCE}yaml\n\n---\n- a\n{FENCE}\nNote under the code.\n\nPara A.\n\n"
        "Para B.\n\n----------  ----------\nrow a  row b\n----------  ----------\n\nAfter.\n"
    )
    marked = re.findall(r"\[\]\{#mg-p-[^}]+\}(\S*)", tag(text, "main.md"))
    assert marked.count("Para") == 2, marked


def test_a_rule_with_a_blank_line_under_it_opens_nothing() -> None:
    """A table and a YAML block both need text straight under their first line, so a line
    of dashes with a blank line under it is a rule to pandoc. Taken for an opener, a lone
    `---` hid every paragraph up to the next line of dashes, and put a marker into the rows
    of a table after it; straight under a table, it chained into the next table."""
    from manuscript_guard.roundtrip import tag

    table = (
        "---------- ----------\n Drug      Signal\n---------- ----------\nWarfarin   Bleeding\n\n"
        "Apixaban   Bleeding\n\nHeparin    HIT\n---------- ----------"
    )
    for rule in ("---", "----------", "- - -"):
        for after in ("Methods\n-------", table):
            text = f"Intro.\n\n{rule}\n\nPara A.\n\nPara B.\n\n{after}\n\nEnd.\n"
            marked = re.findall(r"\[\]\{#mg-p-[^}]+\}(\S*)", tag(text, "main.md"))
            assert marked == ["Intro.", "Para", "Para", "End."], (rule, after, marked)
    text = (
        "Intro.\n\n----------  ----------\nWarfarin    Bleeding\n----------  ----------\n"
        f"----------\n\nPara A.\n\n{table}\n\nEnd.\n"
    )
    marked = re.findall(r"\[\]\{#mg-p-[^}]+\}(\S*)", tag(text, "main.md"))
    assert marked == ["Intro.", "Para", "End."], marked


def test_yaml_after_a_blank_first_line_is_recognised() -> None:
    """Pandoc skips blank lines before a file's first block; the check read the blank line
    as the block's first line, never saw the `---`, and marked a paragraph of the YAML."""
    from manuscript_guard.roundtrip import tag

    tagged = tag("\n---\ntitle: x\n\nabstract: y\n...\n\nIntro.\n", "main.md")
    assert re.findall(r"\[\]\{#mg-p-[^}]+\}(\S*)", tagged) == ["Intro."], tagged


def test_deeply_nested_yaml_does_not_crash_the_tagger() -> None:
    """With nothing capping how much YAML is read, the C loader overflowed the stack on
    thousands of nesting levels and took the interpreter down with no message."""
    from manuscript_guard.roundtrip import tag

    for body in ("note: " + "[" * 6000, "- " * 20000):
        tagged = tag(f"Intro.\n\n---\n{body}\n...\n\nAfter.\n", "main.md")
        assert tagged.count("[]{#mg-p-") == 2


def test_a_table_closed_by_its_caption_does_not_hide_what_follows() -> None:
    """A one-row table with its caption straight under it ends at the caption. Read as
    left open, it paired with the next line of dashes - a setext heading - and every
    paragraph in between lost its identifier."""
    from manuscript_guard.roundtrip import tag

    text = (
        "---------- ----------\n Drug      Signal\n---------- ----------\nWarfarin   Bleeding\n"
        "---------- ----------\nTable: One row.\n\nP1.\n\nP2.\n\nMethods\n-------\n\nP3.\n"
    )
    marked = re.findall(r"\[\]\{#mg-p-[^}]+\}(\S*)", tag(text, "main.md"))
    assert marked == ["P1.", "P2.", "P3."]


def _docx_with_body(path: Path, body: str) -> Path:
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="http://schemas.'
        f'openxmlformats.org/wordprocessingml/2006/main"><w:body>{body}</w:body></w:document>'
    )
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("word/document.xml", xml)
    return path


def _para(name: str, text: str) -> str:
    return (
        f'<w:p><w:bookmarkStart w:id="0" w:name="{name}"/><w:r><w:t>{text}</w:t></w:r>'
        '<w:bookmarkEnd w:id="0"/></w:p>'
    )


def test_a_bookmark_in_a_table_cell_is_not_an_identity(tmp_path: Path) -> None:
    """A cell's bookmark names a cell, and `import` splices over the whole block its
    identifier names: an edit to one cell deleted the rest of the row from the source. Every
    build before identifiers moved off tables put one in each pipe table's first cell, so
    documents already out with co-authors carry them."""
    from manuscript_guard.roundtrip import paragraph_order, paragraph_text

    cell = f"<w:tc>{_para('mg-p-a-1', 'Apixaban')}</w:tc>"
    nested = f"<w:tc><w:tbl><w:tr><w:tc>{_para('mg-p-a-2', 'inner')}</w:tc></w:tr></w:tbl></w:tc>"
    document = _docx_with_body(
        tmp_path / "returned.docx",
        f"<w:tbl><w:tblPr/><w:tr>{cell}{nested}</w:tr></w:tbl>{_para('mg-p-a-3', 'Prose.')}",
    )
    assert paragraph_text(document) == {"mg-p-a-3": "Prose."}
    assert paragraph_order(document) == ["mg-p-a-3"]


def test_a_comment_in_a_table_cell_is_not_anchored_to_the_cell(tmp_path: Path) -> None:
    """A reviewer's point anchored to a cell's bookmark would name a block the cell is
    never the whole of; it stays unanchored, like any other comment on a table."""
    from manuscript_guard.docxtext import comment_anchors

    def commented(name: str, text: str, ident: str) -> str:
        return _para(name, text).replace(
            "<w:r>", f'<w:commentRangeStart w:id="{ident}"/><w:r>', 1
        )

    cell = f"<w:tc>{commented('mg-p-a-1', 'Apixaban', '7')}</w:tc>"
    document = _docx_with_body(
        tmp_path / "returned.docx",
        f"<w:tbl><w:tr>{cell}</w:tr></w:tbl>{commented('mg-p-a-3', 'Prose.', '8')}",
    )
    assert comment_anchors(document) == {"8": "mg-p-a-3"}


def test_a_comment_on_text_pasted_at_a_paragraphs_start_is_that_paragraphs(tmp_path: Path) -> None:
    """A known gap (DESIGN.md, Known gaps, "A move is applied only when Word recorded it.",
    "A comment's anchor is read from the markup only."): Alpha cut and pasted at the start of
    Gamma without Track Changes, as Word writes it - Alpha's bookmark left in front of
    Beta's, the paste behind Gamma's bookmark. A comment on the pasted text is attached to
    Gamma, the paragraph it landed in front of; one on Gamma's own text, now on a line with
    no bookmark, to none."""
    from manuscript_guard.docxtext import comment_anchors

    def mark(at: int, name: str) -> str:
        return f'<w:bookmarkStart w:id="{at}" w:name="{name}"/><w:bookmarkEnd w:id="{at}"/>'

    def commented(ident: str, text: str) -> str:
        return (
            f'<w:commentRangeStart w:id="{ident}"/><w:r><w:t>{text}</w:t></w:r>'
            f'<w:commentRangeEnd w:id="{ident}"/>'
        )

    body = (
        f"<w:p>{mark(1, 'mg-p-a-1')}{mark(2, 'mg-p-a-2')}<w:r><w:t>Beta.</w:t></w:r></w:p>"
        f"<w:p>{mark(3, 'mg-p-a-3')}{commented('5', 'Alpha, pasted.')}</w:p>"
        f"<w:p>{commented('6', 'Gamma.')}</w:p>"
    )
    document = _docx_with_body(tmp_path / "pasted.docx", body)
    assert comment_anchors(document) == {"5": "mg-p-a-3"}


def test_paragraphs_joined_by_a_line_pandoc_does_not_call_blank_are_not_marked() -> None:
    """A non-breaking space alone on a line split the text into two blocks, both marked,
    where pandoc reads one paragraph; `import --apply` then wrote the second half twice.
    The halves go unmarked, and nothing after them is renumbered."""
    from manuscript_guard.roundtrip import paragraph_slug, tag

    third = f"mg-p-{paragraph_slug('main.md')}-4"
    for space in (" ", "　", " ", "\f"):
        tagged = tag(f"Para one.\n{space}\nPara two.\n\nPara three.\n", "main.md")
        assert re.findall(r"\[\]\{#(mg-p-[^}]+)\}", tagged) == [third], f"{space!r}: {tagged!r}"
        assert f"[]{{#{third}}}Para three." in tagged


@pytest.mark.parametrize("name", sorted(NOT_PARAGRAPHS))
def test_a_block_that_is_not_a_paragraph_carries_no_marker(name: str) -> None:
    """In front of a list, the marker made it a paragraph: the document printed every list
    as one run-on line with its dashes in it."""
    from manuscript_guard.roundtrip import tag

    text = f"Prose before.\n\n{NOT_PARAGRAPHS[name]}\n\nProse after.\n"
    tagged = tag(text, "main.md")
    assert tagged.count("[]{#mg-p-") == 2, f"{name}: only the prose around it: {tagged!r}"
    assert NOT_PARAGRAPHS[name] in tagged, f"{name} was rewritten"


@pytest.mark.parametrize("name", sorted(PARAGRAPHS))
def test_prose_that_only_looks_like_a_block_keeps_its_marker(name: str) -> None:
    """Leaving a paragraph unmarked is safe and not free: its edits are never compared."""
    from manuscript_guard.roundtrip import tag

    assert tag(PARAGRAPHS[name], "main.md").startswith("[]{#mg-p-"), name


def test_nothing_inside_a_code_block_or_a_comment_is_marked() -> None:
    """A blank line inside either one splits it into blocks that look like paragraphs. The
    marker printed inside the code, or named a paragraph that reaches no document."""
    from manuscript_guard.roundtrip import tag

    text = (
        f"{FENCE}r\nx <- 1\n\ny <- 2\n{FENCE}\n\n"
        "<!--\nA note.\n\nMore of the note.\n-->\n\n"
        "Some prose <!-- opened here\n\nand closed -->\n\n"
        "<!-- one\n\nmore --> text <!-- two, opened where one closed\n\ninside two\n\n-->\n\n"
        "\\begin{figure}\nx\n\nmiddle\n\n\\end{figure}\n\n"
        "Shown below.\n\\begin{table}\nrow\n\nrow\n\\end{table}\n\n"
        "\\begin{itemize}\n\\begin{itemize}\na\n\\end{itemize}\n\nb\n\n\\end{itemize}\n\n"
        "<pre>\ncode\n\nmore\n</pre>\n\n"
        "text\n<pre>\ncode\n\nmore\n</pre>\n\n"
        "---------- ----------\n Drug      Signal\n---------- ----------\nWarfarin   Bleeding\n\n"
        "Apixaban   Bleeding\n\nHeparin    Thrombocytopenia\n---------- ----------\n\n"
        "---------- ----------\n Drug      Signal\n---------- ----------\nWarfarin   Bleeding\n\n"
        "Apixaban   Bleeding\n\nHeparin    HIT\n---------- ----------\nTable: Caption.\n\n"
        "-- ---------- ----------\n#  Drug       Signal\n-- ---------- ----------\n"
        "1  Warfarin   Bleeding\n\n2  Apixaban   Bleeding\n\n3  Heparin    HIT\n"
        "-- ---------- ----------\n\n"
        "---\ntitle: x\nabstract: |\n  a\n\n  b\n...\n\n"
        "After.\n"
    )
    tagged = tag(text, "main.md")
    assert tagged.count("[]{#mg-p-") == 1, tagged
    assert re.search(r"\[\]\{#mg-p-[^}]+\}After\.", tagged), "the prose after them keeps its"


def test_a_paragraph_inside_a_comment_has_no_identifier_in_the_source() -> None:
    """A known gap (DESIGN.md, Known gaps, "`import` refuses a write the next build would not
    find again, by `tag`'s reading.", "A paragraph that never reached the document is not
    checked."), its plain side: the source's own list of identified paragraphs, which import
    compares and writes by, names none inside a plain comment. Only where `tag`'s reading
    and pandoc's differ does such a paragraph carry an identifier (`_never_compared`)."""
    from manuscript_guard.roundtrip import identified

    text = "Alpha.\n\n<!--\n\nInside the comment.\n\n-->\n\nOmega.\n"
    found = identified(text, "main.md")
    assert [words for _name, words, _start in found] == ["Alpha.", "Omega."], found
    assert [text[start : start + len(words)] for _name, words, start in found] == [
        "Alpha.", "Omega."
    ]


def _identified(text: str) -> dict[str, bool]:
    """For each of the words Alpha to Omega that pandoc prints in the body of `tag(text)`,
    whether the paragraph holding it carries an identifier. A word inside raw content, which
    prints nothing, is left out."""
    import json
    import subprocess

    from manuscript_guard.roundtrip import tag

    read = subprocess.run(
        ["pandoc", "-f", "markdown", "-t", "json"],
        input=tag(text, "main.md"),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    found: dict[str, bool] = {}
    for block in json.loads(read.stdout)["blocks"]:
        if block["t"] not in ("Para", "Plain"):
            continue
        printed = json.dumps([i for i in block["c"] if i["t"] != "RawInline"])
        for word in ("Alpha", "Beta", "Gamma", "Omega"):
            if word in printed:
                found[word] = "mg-p-" in json.dumps(block)
    return found


BACKSLASH = chr(92)
RAW_OPENERS = [
    pytest.param("<!--", "-->", id="comment"),
    pytest.param(BACKSLASH + "begin{x}", BACKSLASH + "end{x}", id="tex"),
    pytest.param("<pre>", "</pre>", id="pre"),
]


@needs_pandoc
@pytest.mark.parametrize("escapes", [1, 3])
@pytest.mark.parametrize(("opener", "closer"), RAW_OPENERS)
def test_an_escaped_raw_opener_opens_nothing(opener: str, closer: str, escapes: int) -> None:
    """After an odd number of backslashes, `<!--`, `\\begin{x}` or `<pre>` is text to pandoc,
    which prints it; `import` writes a `<!--` typed in Word so. `_blocks` took it for an
    opener all the same, and its paragraph and every one up to the closer went without an
    identifier, so a co-author's edit to them was not compared. On main too."""
    text = (
        f"Alpha {BACKSLASH * escapes}{opener} opens.\n\nBeta in between.\n\n"
        f"Gamma follows.\n\n{closer}\n\nOmega.\n"
    )
    assert _identified(text) == dict.fromkeys(("Alpha", "Beta", "Gamma", "Omega"), True)


@needs_pandoc
@pytest.mark.parametrize("escapes", [0, 2])
@pytest.mark.parametrize(("opener", "closer"), RAW_OPENERS)
def test_a_raw_opener_after_escaped_backslashes_still_opens(
    opener: str, closer: str, escapes: int
) -> None:
    """After an even number, the backslashes escape each other and the opener opens: what
    pandoc hides is not marked, and what follows the closer is."""
    text = (
        f"Alpha {BACKSLASH * escapes}{opener} opens.\n\nBeta in between.\n\n"
        f"Gamma follows.\n\n{closer}\n\nOmega.\n"
    )
    found = _identified(text)
    assert "Beta" not in found and found["Omega"]


@needs_pandoc
def test_an_escaped_tex_closer_closes_nothing() -> None:
    """`\\\\end{x}` is a line break and the word "end" to LaTeX, so it closes no environment,
    and pandoc reads the `\\begin{x}` above it as text. `_blocks` paired the two, and the
    paragraphs between went without an identifier."""
    text = (
        f"Alpha {BACKSLASH}begin{{x}} opens.\n\nBeta in between.\n\n"
        f"Gamma {BACKSLASH * 2}end{{x}} here.\n\nOmega.\n"
    )
    found = _identified(text)
    assert found["Beta"] and found["Gamma"] and found["Omega"]


@needs_pandoc
@pytest.mark.parametrize("escapes", [0, 1, 2])
def test_an_escaped_comment_closer_still_closes(escapes: int) -> None:
    """Inside a comment pandoc reads no escapes: `\\-->` closes it, whatever stands before."""
    text = (
        f"Alpha <!-- opens.\n\nBeta in between.\n\n"
        f"Gamma {BACKSLASH * escapes}--> here.\n\nOmega.\n"
    )
    found = _identified(text)
    assert "Beta" not in found and found["Omega"]


@needs_pandoc
@pytest.mark.parametrize("escapes", [1, 3])
@pytest.mark.parametrize(
    "markup",
    ["<div>", '<div class="x">', "</div>", "<table>", BACKSLASH + "begin{x}"],
    ids=["div", "div-with-class", "div-closer", "table", "tex"],
)
def test_an_escaped_block_tag_leaves_its_paragraph_one(markup: str, escapes: int) -> None:
    """Mid-line, a block-level tag or a LaTeX environment ends a paragraph, so a paragraph
    holding one is left unmarked. Escaped, it is text, and the paragraph is one: `import`
    writes a `<div>` typed in Word so, and the paragraph lost its identifier."""
    text = f"Alpha {BACKSLASH * escapes}{markup} mid-line.\n\nOmega.\n"
    assert _identified(text) == {"Alpha": True, "Omega": True}


def test_tagged_paragraphs_names_what_tag_marks_at_the_right_offsets(project: Path) -> None:
    """`tag` writes the identifiers and `import` splices at the offsets `tagged_paragraphs`
    gives them. Sharing `_blocks` keeps the two lists the same; this pins that down, and
    checks each offset against the file on disk, front matter included, with every kind of
    block in it."""
    from manuscript_guard.build.assemble import strip_front_matter
    from manuscript_guard.contracts import load_project
    from manuscript_guard.roundtrip import tag, tagged_paragraphs

    source = project / "manuscript" / "main.md"
    blocks = "\n\n".join(NOT_PARAGRAPHS.values()) + "\n\n" + "\n\n".join(PARAGRAPHS.values())
    source.write_text(source.read_text(encoding="utf-8") + "\n" + blocks + "\n", "utf-8")

    body, _title = strip_front_matter(source.read_text(encoding="utf-8"))
    written = re.findall(r"\[\]\{#(mg-p-[^}]+)\}", tag(body, "main.md"))
    known = {
        name: entry
        for name, entry in tagged_paragraphs(load_project(project)[0]).items()
        if entry[0] == source
    }
    assert written == sorted(known, key=lambda name: known[name][2])
    raw = source.read_text(encoding="utf-8")
    for _path, text, start in known.values():
        assert raw[start : start + len(text)] == text, "an offset names the wrong text"


@pytest.mark.parametrize("opening", ["(", '"', "'"])
def test_a_rewording_opening_like_a_link_title_under_its_definition_is_refused(
    tmp_path: Path, opening: str
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A paragraph under a heading or a link's
    definition carries the identifier.", "A reworded paragraph can take the link above it
    along."): a paragraph written straight under a link's definition, reworded in Word to
    open with `(`, `"` or `'`, could be that definition's title. Written so, the next build
    would mark the whole block, the definition with it, and print the definition as text,
    so `import` refuses the rewording. Reworded without that opening, it merges."""
    from manuscript_guard.merge import plan_import
    from manuscript_guard.roundtrip import identified, tag

    link = "[reg]: https://example.org/registry"
    paragraph = "The trial was registered before it began."
    text = f"Alpha.\n\n{link}\n{paragraph}\n\nOmega.\n"
    reworded = f"{opening}The trial was registered before it started."
    assert f"}}{link}" in tag(f"Alpha.\n\n{link}\n{reworded}\n\nOmega.\n", "main.md")
    assert f"}}{paragraph}" in tag(text, "main.md")
    path = tmp_path / "main.md"
    path.write_text(text, encoding="utf-8")
    known = {name: (path, words, start) for name, words, start in identified(text, "main.md")}
    first, under, last = known
    sent = [Block((first,), "Alpha."), Block((under,), paragraph), Block((last,), "Omega.")]
    plan = plan_import(known, sent, [sent[0], Block((under,), reworded), sent[2]])
    assert [refusal.name for refusal in plan.refused] == [under] and not plan.merged, plan
    assert "the next build would give it no identifier" in plan.refused[0].why[0]
    plain = reworded[len(opening) :]
    plan = plan_import(known, sent, [sent[0], Block((under,), plain), sent[2]])
    assert plan.merged == {under: plain} and not plan.refused, plan


def test_a_setext_heading_is_not_tagged() -> None:
    """Only a paragraph starting with `#` counted as a heading. `[]{#id}Methods` over an
    underline is still a heading to pandoc, with the paragraph's identifier inside it."""
    from manuscript_guard.roundtrip import tag

    tagged = tag("Methods\n-------\n\nSome prose here.\n", "main")
    assert tagged.startswith("Methods\n-------")
    assert tagged.count("[]{#mg-p-") == 1, "only the prose paragraph"


#: A bullet marker alone on its line over an underline, at each indent a list item may have:
#: an empty list item to pandoc 3.9, and the underline and what follows are its text. Taken
#: for a setext title since #62, the block was passed over, and the marker printed inside
#: the list.
LONE_MARKERS = [
    pytest.param(f"{' ' * indent}{marker}\n{rule}\nAlpha.", id=f"lone-{name}-{indent}-{kind}")
    for marker, name in (("-", "dash"), ("+", "plus"), ("*", "star"))
    for indent in range(4)
    for rule, kind in (("===", "equals"), ("---", "dashes"))
]

#: (block, the paragraph under its headings that carries the identifier, or None) - read off
#: pandoc 3.9. Pandoc needs no blank line after a heading, and the paragraph is always last.
HEADED = [
    *(pytest.param(case.values[0], None, id=case.id) for case in LONE_MARKERS),
    # An ordered marker alone over an underline is a title to pandoc, not a list item.
    pytest.param("1.\n===\nAlpha.", "Alpha.", id="lone-ordered-marker"),
    pytest.param("a.\n---\nAlpha.", "Alpha.", id="lone-letter-marker"),
    pytest.param("# Methods\nPatients were enrolled.", "Patients were enrolled.", id="atx"),
    pytest.param("## Methods ##\nPatients.", "Patients.", id="atx-closed"),
    pytest.param("#\tMethods {#sec-methods}\nPatients.", "Patients.", id="atx-attributes"),
    pytest.param("#\nPatients.", "Patients.", id="atx-empty"),
    pytest.param("Methods\n=======\nPatients.", "Patients.", id="setext"),
    pytest.param("Methods\n-\nPatients.", "Patients.", id="setext-one-dash"),
    pytest.param("    Methods\n=======\nPatients.", "Patients.", id="setext-indented"),
    pytest.param("# Results\n## Methods\nPatients.", "Patients.", id="two-headings"),
    pytest.param("# Results\nMethods\n=======\nPatients.", "Patients.", id="atx-then-setext"),
    pytest.param("# Methods\nText one.\nText two.", "Text one.\nText two.", id="two-lines"),
    pytest.param("# Methods\nText.\n1. Not a list here.", "Text.\n1. Not a list here.", id="later"),
    pytest.param(
        "# Methods\n[@fictionalClassSignal2019] found it.",
        "[@fictionalClassSignal2019] found it.",
        id="citation-first",
    ),
    pytest.param(
        "# Methods\n{{results.ror.point}} was the ratio.",
        "{{results.ror.point}} was the ratio.",
        id="binding-first",
    ),
    pytest.param("# Methods\n*Emphasis* first.", "*Emphasis* first.", id="emphasis-first"),
    # A heading alone, and what a marker would break: these stay unmarked, as before.
    pytest.param("# Methods", None, id="heading-alone"),
    pytest.param("Methods\n=======", None, id="setext-alone"),
    pytest.param("# Methods\nText.\n---", None, id="underlined-into-a-heading"),
    pytest.param("# Methods\n- first item", None, id="bullets"),
    pytest.param("# Methods\na) first item", None, id="letters"),
    pytest.param("# Methods\n12. Twelve were chosen.", None, id="numbers"),
    pytest.param("# Methods\n    indented code", None, id="code"),
    pytest.param("# Methods\nText.\n```\ncode\n```", None, id="fence-below"),
    pytest.param("# Methods\nTerm\n: definition", None, id="definition-list"),
    pytest.param("# Methods\n<div>x</div>", None, id="html"),
    pytest.param("# Methods\n{{table.baseline}}", None, id="placeholder"),
    pytest.param(f"# References\n[reg]: {REGISTRY}", None, id="link-definition"),
    pytest.param("# Methods\n***", None, id="rule"),
    pytest.param("# Methods\nII. Aims", None, id="numeral-list"),
    pytest.param("#. First\nSecond", None, id="hash-list"),
    pytest.param("# Tables\nTable: Baseline characteristics.", None, id="caption"),
    # A definition in a shape the strict rule does not take, under a heading: a marker in
    # front of it would print it and break its links, where main left the block alone.
    pytest.param(f"# References\n[reg]: {REGISTRY}\n    \"The registry\"", None, id="title-below"),
    pytest.param(f"# References\n[reg]: {REGISTRY} {{.external}}", None, id="attributes"),
    pytest.param("# References\n[Note]: see the registry", None, id="words-address"),
    # A link's definition is passed over like a heading, when nothing on the next line could
    # be its title or attributes.
    pytest.param(f"[reg]: {REGISTRY}\nIt is public.", "It is public.", id="definition-first"),
    pytest.param(
        f"[reg]: {REGISTRY} \"The registry\"\n## Results\nPatients.",
        "Patients.",
        id="definition-then-heading",
    ),
    pytest.param(f"# Methods\n[reg]: {REGISTRY}\nPatients.", "Patients.", id="heading-then-link"),
    pytest.param(f"[reg]: {REGISTRY}\n## Results", None, id="definition-over-heading"),
    # Under a definition, what `_untagged` finds one paragraph is marked, whatever it opens
    # with; it was marked with the whole block, which printed the definition.
    *(
        pytest.param(f"[reg]: {REGISTRY}\n{line}", line.lstrip(" "), id=name)
        for name, line in [
            ("definition-over-code-span", "`glm()` was used."),
            ("definition-over-dash", chr(0x2014) + "and so it was."),
            ("definition-over-ellipsis", chr(0x2026) + "and more."),
            ("definition-over-indent", "  Indented two spaces."),
            ("definition-over-html", "<b>Bold</b> first."),
            ("definition-over-decimal", ".5 of them."),
        ]
    ),
    # What `_untagged` does not find one paragraph goes unmarked with the definition, as it
    # would on its own: a TeX command, a line opening like a fence, indented code.
    *(
        pytest.param(f"[reg]: {REGISTRY}\n{line}", None, id=name)
        for name, line in [
            ("definition-over-tex", "\\emph{Stress} first."),
            ("definition-over-inline-fence", "```glm()``` was used."),
            ("definition-over-unclosed-tildes", "~~~ text that runs on."),
            ("definition-over-indented-comment", "    # comment\nThe model was fitted."),
            ("definition-over-r-chunk", "```{r}\nx <- 1\n```"),
        ]
    ),
    # What under a definition prints no prose is left unmarked with it.
    pytest.param(f"[reg]: {REGISTRY}\n```r\nx <- 1\n```", None, id="definition-over-fence"),
    pytest.param(f"[reg]: {REGISTRY}\n    x <- 1\n    y <- 2", None, id="definition-over-code"),
    pytest.param(f"[reg]: {REGISTRY}\n#. First", None, id="definition-over-hash-list"),
    # A link that opens a sentence is no definition, though a label follows it later.
    pytest.param(
        "# Results\n[Table 1](#t) shows [95% CI]: 1.2.",
        "[Table 1](#t) shows [95% CI]: 1.2.",
        id="link-then-label",
    ),
    # Prose that the first version left unmarked.
    pytest.param("# Methods\nE. coli was isolated.", "E. coli was isolated.", id="initial"),
    pytest.param("# Methods\nI. Aims were set.", "I. Aims were set.", id="single-capital"),
    pytest.param(
        "# Methods\nThe threshold was\n< 0.05 in all.",
        "The threshold was\n< 0.05 in all.",
        id="wrapped-comparison",
    ),
    pytest.param("  \n# Methods\nPatients.", "Patients.", id="blank-first-line"),
    # `#` that opens no heading: a paragraph to pandoc, marked like one.
    pytest.param("#Methods\nPatients.", "#Methods\nPatients.", id="hash-no-space"),
    # Indented, `#` opens a paragraph at the top level and a heading inside a list item, which
    # a marker would print; and moved to the first column by `import`, it became a heading.
    # Left alone, as on main (round four).
    pytest.param(" # Methods\nPatients.", None, id="hash-indented"),
    pytest.param("   ## Methods\nPatients.", None, id="hash-indented-three"),
    # A heading whose code span or comment runs onto the next line: pandoc reads the two
    # lines into one ATX heading, or a setext title and all under it into one paragraph,
    # and a marker would print inside it (round four). A TeX
    # environment opened in the line and closed on the next makes no heading at all: pandoc
    # reads text, then a raw block, then the paragraph.
    pytest.param("# The `lm function\nWe used `glm()` here.", None, id="heading-open-code"),
    pytest.param("The `lm\n===\nWe used `glm()` here.", None, id="setext-open-code"),
    pytest.param("# Notes <!-- a draft\nnote --> Patients.", None, id="heading-open-comment"),
    pytest.param("# Notes \\begin{x}\ny \\end{x} Patients.", None, id="heading-open-tex"),
    # Only a heading of plain text is passed over (round six): code, even closed, keeps the
    # block as it was.
    pytest.param("# The `lm` function\nWe used it.", None, id="heading-closed-code"),
    # Round five: a citation's locator, a citation group, maths, and a code span opened
    # after an escaped backtick all run onto the next line too. The locator was the
    # paragraph's to `import`, and an edit in Word wrote it into the source cut off from
    # its citation.
    pytest.param(
        "# Zeta as in @smith2020\n[p. 33]\nAlpha paragraph.", None, id="heading-citation-locator"
    ),
    pytest.param(
        "# Compared [@smith2020;\n@jones2021]\nText.", None, id="heading-citation-group"
    ),
    pytest.param(
        "## Costs ($US)\nCosts were converted to US$ at 2020 rates.", None, id="heading-maths"
    ),
    pytest.param("# Quote \\` and `x\nMore` text.", None, id="heading-escaped-backtick"),
    # Round six: a link's destination or title, an HTML tag's attributes, and a code span
    # whose backslash is only text all run onto the next line as well. A heading is passed
    # over only when its line is plain text now. Emphasis runs on to no later line, and is
    # kept out all the same: the allowlist takes no exceptions.
    pytest.param('# See [x](http://x.org\n"Title") here.\nAlpha.', None, id="heading-link"),
    pytest.param('# Zeta <a\nhref="x">link</a> more\nAlpha.', None, id="heading-html-tag"),
    pytest.param(
        "# Paths `C:\\` and `D:\nmore` text.\nAlpha.", None, id="heading-code-backslash"
    ),
    pytest.param("# A *wrapped\nemphasis* here\nAlpha.", None, id="heading-emphasis"),
    pytest.param("# Results: the 2020 cohort (n = 12)\nAlpha.", "Alpha.", id="heading-plain"),
    # Under a link and a heading, a definition the strict rule does not take is left alone,
    # as under a heading alone: #54 left the block alone for its underline (round four).
    pytest.param(
        f"[reg]: {REGISTRY}\nResults\n-------\n[Note]: see the registry",
        None,
        id="definition-heading-loose-definition",
    ),
]


@BUILDS
@pytest.mark.parametrize(("block", "paragraph"), HEADED)
def test_the_paragraph_under_a_heading_carries_the_identifier(
    block: str, paragraph: str | None, mark: bool
) -> None:
    """In front of the paragraph, never in front of the heading: `[]{#id}# Methods` is not
    a heading. Only a plain paragraph is marked; a list or code under a heading would be
    broken by a marker, and is left alone as the whole block always was."""
    from manuscript_guard.roundtrip import paragraph_slug, tag

    tagged = tag(block, "main.md", mark=mark)
    if paragraph is None:
        assert tagged == block
        return
    headings = block[: len(block) - len(paragraph)]
    assert tagged.startswith(f"{headings}[]{{#mg-p-{paragraph_slug('main.md')}-0}}")
    if not mark:
        assert tagged == f"{headings}[]{{#mg-p-{paragraph_slug('main.md')}-0}}{paragraph}"


@needs_pandoc
@pytest.mark.parametrize(
    "text",
    [
        pytest.param("- Item one.\n\n  # Heading\n\n  Para text.\n", id="bullet"),
        pytest.param("1. Item one.\n\n   ## Heading\n   Para text.\n", id="numbered-joined"),
    ],
)
def test_a_heading_inside_a_list_item_stays_a_heading(text: str) -> None:
    """Round four: indented one to three spaces, `#` was taken for a paragraph, which it is
    only at the top level. Inside a list item it opens a heading, and the marker in front of
    it printed "# Heading" as text."""
    import json
    import subprocess

    from manuscript_guard.roundtrip import tag

    read = subprocess.run(
        ["pandoc", "-f", "markdown", "-t", "json"],
        input=tag(text, "main.md"),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    assert '"Header"' in json.dumps(json.loads(read.stdout)["blocks"])
    # A `#` printed as text is a Str that opens with it.
    assert '"c":"#' not in read.stdout.replace(" ", "")


@needs_pandoc
@pytest.mark.parametrize(("block", "paragraph"), HEADED)
def test_pandoc_reads_the_headings_and_the_paragraph_under_them(
    block: str, paragraph: str | None
) -> None:
    """The artefact: the headings stay headings without an identifier in them, a definition
    renders nothing, and the one paragraph after them carries it."""
    import json
    import subprocess

    from manuscript_guard.roundtrip import tag

    read = subprocess.run(
        ["pandoc", "-f", "markdown", "-t", "json"],
        input=tag(block, "main.md"),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    blocks = json.loads(read.stdout)["blocks"]
    assert all("mg-p-" not in json.dumps(b) for b in blocks if b["t"] == "Header")
    if paragraph is not None:
        assert blocks[-1]["t"] == "Para"
        assert "mg-p-" in json.dumps(blocks[-1])
        assert sum(b["t"] == "Para" for b in blocks) == 1


@pytest.mark.parametrize("marker", ["-", "+", "*"])
@pytest.mark.parametrize("indent", ["", "   ", "    ", "\t"])
@pytest.mark.parametrize("rule", ["===", "---"])
def test_a_lone_bullet_marker_is_no_setext_title(marker: str, indent: str, rule: str) -> None:
    """Asked of `_SETEXT` itself, since `_PLAIN_LINE` keeps `*` out as well and the heading
    tests could not tell which of the two did. At any indent: indented four, the line is a
    title at the top level and a list item under a list, and the block cannot tell which."""
    from manuscript_guard.roundtrip import _SETEXT

    assert _SETEXT.match(f"{indent}{marker}\n{rule}\nAlpha.") is None


@needs_pandoc
@pytest.mark.parametrize("block", LONE_MARKERS)
def test_a_lone_bullet_marker_over_an_underline_is_a_list_left_unmarked(block: str) -> None:
    """Pandoc reads a bullet marker alone on its line as an empty list item, and the
    underline under it as the item's text, not as a setext heading. `_SETEXT` excluded a
    marker only with a space or a tab after it, so the block was passed over as a title
    and the paragraph marked, and the marker printed inside the list."""
    import json
    import subprocess

    from manuscript_guard.roundtrip import tag

    def blocks(text: str) -> list:
        read = subprocess.run(
            ["pandoc", "-f", "markdown", "-t", "json"],
            input=text,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
        return json.loads(read.stdout)["blocks"]

    assert [b["t"] for b in blocks(block)] == ["BulletList"]
    assert "mg-p-" not in json.dumps(blocks(tag(block, "main.md")))


@BUILDS
def test_a_comment_in_fenced_code_is_not_read_as_a_heading(mark: bool) -> None:
    """Fenced code may hold blank lines, and the piece after one - `# Fit the model` and a
    line of code - read as a heading and a paragraph, so a marker was printed inside the
    listing. No piece that starts inside a fence is marked."""
    from manuscript_guard.roundtrip import tag

    code = (
        "```r\nlibrary(stats)\n\n# Load the data\nd <- read.csv('x.csv')\n\n"
        "# Fit the model\nm <- lm(y ~ x, data = d)\n```"
    )
    tagged = tag(f"Before.\n\n{code}\n\nAfter.\n", "main.md", mark=mark)
    assert f"\n\n{code}\n\n" in tagged
    assert tagged.count("[]{#mg-p-") == 2


@needs_pandoc
@pytest.mark.parametrize(
    "block", ["<div>\n---\n`glm()` was used.", "<div>\n---\nPlain text."], ids=["code", "plain"]
)
def test_what_follows_a_div_over_an_underline_is_left_alone(block: str) -> None:
    """A `<div>` line over `---` looks like a setext heading, and pandoc reads a div around
    what follows instead. Only a heading of plain text is passed over, so the block is left
    alone, as on main: no marker lands inside the div."""
    import subprocess

    from manuscript_guard.roundtrip import tag

    read = subprocess.run(
        ["pandoc", "-f", "markdown", "-t", "json"],
        input=tag(block, "main.md"),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    assert "mg-p-" not in read.stdout


def test_a_run_of_spaces_is_read_in_linear_time(assert_linear) -> None:
    """A pattern that split a run of spaces between two quantifiers took 1.4 s for a block
    opening with 20,000 spaces, and every block pays whatever the heading test costs. Put
    back in front of `_INDENTED`, that split fails here in five seconds, at 71 times; it was
    a budget of 1 s on 40,000 spaces."""
    from manuscript_guard.roundtrip import tag

    def opening_with_spaces(spaces: int) -> str:
        return " " * spaces + "x\n"

    def read(text: str) -> None:
        tag(text, "main.md")

    assert_linear(opening_with_spaces, read, 2000, "tagging a block opening with spaces")


@needs_pandoc
@pytest.mark.parametrize(
    ("above", "code"),
    [
        pytest.param("\n\n", "    # random intercept per centre\n    m <- lmer(y)", id="spaces"),
        pytest.param("\n\n", "\t# drop duplicates\n\td <- unique(d)", id="tab"),
        pytest.param("\n\n", "  \t# two spaces and a tab\n  \tx <- 1", id="spaces-and-tab"),
    ],
)
def test_indented_code_opening_with_a_comment_is_not_marked(above: str, code: str) -> None:
    """Code indented four spaces or a tab, opening with a `# comment`: `#` opens a heading
    now only in the first column, and code must not be taken for prose because of that.
    Marked after its indent, the identifier would print as text inside the code in Word."""
    import json
    import subprocess

    from manuscript_guard.roundtrip import tag

    read = subprocess.run(
        ["pandoc", "-f", "markdown", "-t", "json"],
        input=tag(f"Intro.{above}{code}\n\nAfter.\n", "main.md"),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    blocks = json.loads(read.stdout)["blocks"]
    assert all("mg-p-" not in json.dumps(b) for b in blocks if b["t"] == "CodeBlock")
    assert all("mg-p-" in json.dumps(b) for b in blocks if b["t"] == "Para")


def test_tagged_paragraphs_splices_only_the_paragraph_under_a_heading(project: Path) -> None:
    """`import` splices a merged paragraph at the offset `tagged_paragraphs` gives, over
    exactly the text it gives. Under a heading, that is the paragraph alone: the heading
    stays where it is, and `tag` marks the same paragraph."""
    from manuscript_guard.contracts import load_project
    from manuscript_guard.roundtrip import tag, tagged_paragraphs

    blocks = [param.values for param in HEADED]
    text = "\n\n".join(block for block, _paragraph in blocks) + "\n"
    source = project / "manuscript" / "headed.md"
    source.write_text(text, encoding="utf-8")
    loaded, _report = load_project(project)
    known = {
        name: (found, start)
        for name, (path, found, start) in tagged_paragraphs(loaded).items()
        if path.name == "headed.md"
    }
    marked = re.findall(r"\[\]\{#(mg-p-[^}]+)\}", tag(text, "headed.md"))
    assert set(marked) == set(known)
    raw = source.read_text(encoding="utf-8")
    expected = [paragraph for _block, paragraph in blocks if paragraph is not None]
    assert [found for found, _start in known.values()] == expected
    assert all(raw[start : start + len(found)] == found for found, start in known.values())


@needs_pandoc
def test_a_moved_paragraph_is_reordered_in_the_source(project: Path, tmp_path: Path) -> None:
    """A move needs no content from Word - the text is already on disk - so it is safe for
    exactly the paragraphs the content merge has to refuse."""
    from manuscript_guard.cli import main

    assert main(["build", str(project), "--offline"]) == 0
    source = project / "manuscript" / "main.md"
    before = source.read_text(encoding="utf-8")

    document = project / "build" / "manuscript.docx"
    xml = zipfile.ZipFile(document).read("word/document.xml").decode("utf-8")
    tagged = [p for p in re.findall(r"<w:p\b.*?</w:p>", xml, re.DOTALL) if "mg-p-" in p]
    assert len(tagged) > 5, "the example must have several tagged paragraphs"
    # Within the Discussion: its last paragraph to its first. Found by their text, not by
    # position: which blocks carry an identifier is a rule that changes, and a position
    # then names a different paragraph.
    last = next(p for p in tagged if "Several limitations" in p)
    first = next(p for p in tagged if "exceeds the class-level" in p)
    moved_xml = xml.replace(last, "", 1).replace(first, last + first, 1)

    returned = tmp_path / "moved.docx"
    with zipfile.ZipFile(document) as zin, zipfile.ZipFile(returned, "w") as zout:
        for item in zin.infolist():
            data = (
                moved_xml.encode("utf-8")
                if item.filename == "word/document.xml"
                else zin.read(item.filename)
            )
            zout.writestr(item, data)

    assert main(["import", str(returned), str(project), "--apply"]) == 0
    after = source.read_text(encoding="utf-8")
    # Section by section, not `sorted(...)`: a sorted comparison passed while a move shifted
    # a paragraph out of every section between its old place and its new one.
    expected = by_heading(before)
    discussion = expected["# Discussion"]
    moved = next(p for p in discussion if p.startswith("Several limitations"))
    expected["# Discussion"] = [moved] + [p for p in discussion if p is not moved]
    assert by_heading(after) == expected
    assert before.count("{{") == after.count("{{"), "every binding survives a move"


def by_heading(text: str) -> dict[str, list[str]]:
    """Each heading's paragraphs, in order, with their line wrapping ignored."""
    out: dict[str, list[str]] = {}
    current = ""
    for block in blocks(text):
        if block.startswith("#"):
            current = block
            out.setdefault(current, [])
        else:
            out.setdefault(current, []).append(block)
    return out


# ------------------------------------------- alignment inside a paragraph with bindings


def unmark(marked: str) -> tuple[str, list[tuple[int, int]]]:
    """A rendering with each token ⟦marked⟧, as the comparison build reports it: the plain
    text, and where each token sits in it."""
    plain: list[str] = []
    spans: list[tuple[int, int]] = []
    at = 0
    for part in re.split(r"(⟦[^⟧]*⟧)", marked):
        if part.startswith("⟦"):
            spans.append((at, at + len(part) - 2))
            part = part[1:-1]
        plain.append(part)
        at += len(part)
    return "".join(plain), spans


def merged(source: str, marked: str, returned: str) -> str | None:
    return merged_alignment(source, marked, returned).rebuilt


def merged_alignment(source: str, marked: str, returned: str):
    """`align`, given a rendering with each token ⟦marked⟧."""
    plain, spans = unmark(marked)
    return align(source, plain, returned, spans)


def test_a_rewording_keeps_every_binding() -> None:
    """The move the paragraph-level merge could not make.

    Splicing returned text into a paragraph carrying a binding would replace it with the
    literal it rendered to. Aligning on the rendered forms rebuilds the paragraph from the
    source's tokens and the co-author's words instead.
    """
    source = "The ratio was {{results.ror.point}} overall [@smith2020]."
    rendered = "The ratio was ⟦3.84⟧ overall ⟦(Smith 2020)⟧."
    out = merged(source, rendered, "The ratio was notably 3.84 overall (Smith 2020).")
    assert out == "The ratio was notably {{results.ror.point}} overall [@smith2020]."


def test_an_edited_number_refuses_the_whole_paragraph() -> None:
    source = "The ratio was {{results.ror.point}} overall."
    assert merged(source, "The ratio was ⟦3.84⟧ overall.", "The ratio was 4.02 overall.") is None


def test_a_removed_citation_refuses_the_paragraph() -> None:
    source = "The ratio was high [@smith2020]."
    assert merged(source, "The ratio was high ⟦(Smith 2020)⟧.", "The ratio was high.") is None


def test_transposed_bounds_are_refused() -> None:
    """Alignment is in order, so bounds that come back swapped cannot both be placed."""
    source = "({{results.ror.ci_low}} to {{results.ror.ci_high}})"
    assert merged(source, "(⟦2.10⟧ to ⟦7.02⟧)", "(7.02 to 2.10)") is None


def test_two_bindings_that_render_the_same_are_paired_in_order() -> None:
    """The collision case again: alignment pairs them up in order rather than matching
    both to the first occurrence."""
    source = "{{results.a}} and {{results.b}}"
    out = merged(source, "⟦1⟧ and ⟦1⟧", "1 and, notably, 1")
    assert out == "{{results.a}} and, notably, {{results.b}}"


def test_unchanged_prose_keeps_its_own_markdown() -> None:
    """Word text loses inline formatting, so only an edited segment is taken from it."""
    source = "The **striking** ratio was {{results.ror.point}} here."
    out = merged(
        source, "The striking ratio was ⟦3.84⟧ here.", "The striking ratio was 3.84 there."
    )
    assert out is not None
    assert "**striking**" in out, "the untouched segment keeps its emphasis"
    assert "there" in out


@pytest.mark.parametrize(
    ("source", "marked", "returned", "expected"),
    [
        pytest.param(
            "**Background.** Fictional described two indicators. This review extends those "
            "indicators from {{results.a}} to {{results.b}}.",
            "Background. Fictional described two indicators. This review extends those "
            "indicators from ⟦12⟧ to ⟦15⟧.",
            "Background. Fictional described two indicators. This review brings forward those "
            "indicators from 12 to 15.",
            "**Background.** Fictional described two indicators. This review brings forward "
            "those indicators from {{results.a}} to {{results.b}}.",
            id="bold-lead-in",
        ),
        pytest.param(
            "**Figure 6.** Main drug among patients with {{results.c}} to {{results.d}} "
            "[@fictional2021]",
            "Figure 6. Main drug among patients with ⟦3⟧ to ⟦9⟧ ⟦(Fictional 2021)⟧",
            "Figure 6. Main drug of patients with 3 to 9 (Fictional 2021)",
            "**Figure 6.** Main drug of patients with {{results.c}} to {{results.d}} "
            "[@fictional2021]",
            id="bold-caption",
        ),
        pytest.param(
            "The agency's report said the board's view was {{results.x}}.",
            "The agency’s report said the board’s view was ⟦3.84⟧.",
            "The agency’s report stated the board’s view was 3.84.",
            "The agency's report stated the board's view was {{results.x}}.",
            id="straight-apostrophes",
        ),
        pytest.param(
            "**Background.** The agency's view, e.g. here, was clear.",
            "Background. The agency’s view, e.g. here, was clear.",
            "Background. The agency’s view, e.g. here, was plain.",
            "**Background.** The agency's view, e.g. here, was plain.",
            id="no-binding",
        ),
        pytest.param(
            "The *very large* ratio was {{results.x}} in `lme4`.",
            "The very large ratio was ⟦3.84⟧ in lme4.",
            "The rather large ratio was 3.84 in lme4.",
            "The *rather large* ratio was {{results.x}} in `lme4`.",
            id="inside-emphasis",
        ),
        pytest.param(
            "The ratio was {{results.x}} in **all** cases, &lt;5 in `lme4` here.",
            "The ratio was ⟦3.84⟧ in all cases, <5 in lme4 here.",
            "The ratio was 3.84 in all cases, <5 in lme4 here (CYP2D6*4).",
            "The ratio was {{results.x}} in **all** cases, &lt;5 in `lme4` here (CYP2D6\\*4).",
            id="new-words-escaped",
        ),
        pytest.param(
            "The ratio was {{results.x}} in *all*.",
            "The ratio was ⟦3.84⟧ in all.",
            "1. ratio was 3.84 in all.",
            "1\\. ratio was {{results.x}} in *all*.",
            id="opens-a-list",
        ),
    ],
)
def test_only_the_words_that_changed_are_written(
    source: str, marked: str, returned: str, expected: str
) -> None:
    """A stretch between two bindings or citations, from the paragraph's first word, was
    written whole from Word's text: one word changed after a bold lead-in lost the bold,
    and every straight apostrophe in the stretch came back curly, so a diff showed changes
    nobody made. Only the changed words are written now, each where the source has it: the
    source's emphasis, code, quotes, entities and spaces around them are kept, an edit
    inside emphasis stays inside it, and what is written is Word's text, escaped."""
    aligned = merged_alignment(source, marked, returned)
    assert aligned.rebuilt == expected
    assert aligned.flattened == ()


@pytest.mark.parametrize(
    ("source", "marked", "returned", "expected", "flattened"),
    [
        pytest.param(
            "The **very** large and **mostly** stable ratio was {{results.x}}.",
            "The very large and mostly stable ratio was ⟦3.84⟧.",
            "The big and mostly stable ratio was 3.84.",
            "The big and **mostly** stable ratio was {{results.x}}.",
            ("big",),
            id="across-one-end",
        ),
        pytest.param(
            "Seen in *all* cases at {{results.x}}.",
            "Seen in all cases at ⟦3.84⟧.",
            "Seen in all, cases at 3.84.",
            "Seen in all, cases at {{results.x}}.",
            ("all,",),
            id="typed-where-it-closes",
        ),
        pytest.param(
            "Fitted with `lme4` and *glm* at {{results.x}}.",
            "Fitted with lme4 and glm at ⟦3.84⟧.",
            "Fitted with nlme and glm at 3.84.",
            "Fitted with nlme and *glm* at {{results.x}}.",
            ("nlme",),
            id="inside-code",
        ),
    ],
)
def test_an_edit_that_meets_markup_writes_that_span_plain_and_says_so(
    source: str, marked: str, returned: str, expected: str, flattened: tuple[str, ...]
) -> None:
    """Word's text does not say whether words typed where a span opens or closes, or run
    across one end of it, are inside it. That span alone is written from Word's text, with
    the edit; the rest of the stretch keeps its markup, and the merge names what lost it."""
    aligned = merged_alignment(source, marked, returned)
    assert aligned.rebuilt == expected
    assert aligned.flattened == flattened


def test_a_quote_that_could_pair_otherwise_writes_the_stretch_from_word() -> None:
    """A straight quote of the source beside a changed word could open or close otherwise
    once the word is changed, so the stretch is written from Word's text whole, as before,
    and the merge says so."""
    source = "They called it 'the big one' at {{results.x}} in *all*."
    aligned = merged_alignment(
        source, "They called it ‘the big one’ at ⟦3.84⟧ in all.",
        "They called it ‘the biggest’ at 3.84 in all.",
    )  # fmt: skip
    assert aligned.rebuilt == "They called it ‘the biggest’ at {{results.x}} in *all*."
    assert aligned.flattened == ("They called it ‘the biggest’ at",)


def test_a_run_of_chinese_or_japanese_is_one_word_and_loses_its_emphasis_when_edited() -> None:
    """A known gap (DESIGN.md, Known gaps, "A merged edit can lose the inline formatting it
    meets", a run of Chinese or Japanese): any edit inside a run with no space writes the
    whole run from Word's text, its bold lost, and the loss is listed; an edit outside the
    run keeps the bold inside it."""
    run, marked = "患者は**重い**副作用を報告した", "患者は重い副作用を報告した"
    aligned = merged_alignment(
        f"{run} in all at {{{{results.x}}}}.", f"{marked} in all at ⟦3.84⟧.",
        "患者は軽い副作用を報告した in all at 3.84.",
    )  # fmt: skip
    assert aligned.rebuilt == "患者は軽い副作用を報告した in all at {{results.x}}."
    assert aligned.flattened == ("患者は軽い副作用を報告した",)
    aligned = merged_alignment(
        f"{run} in all at {{{{results.x}}}}.", f"{marked} in all at ⟦3.84⟧.",
        f"{marked} in most at 3.84.",
    )  # fmt: skip
    assert aligned.rebuilt == f"{run} in most at {{{{results.x}}}}."
    assert aligned.flattened == ()


#: Each edit beside which what is kept could read otherwise: the stretch, opening with
#: "*Seen*", is written whole from Word's text, and the emphasis is lost.
_READ_OTHERWISE = {
    "deleted-after-(": ("(big a)", "(big a)", "(a)"),
    "deleted-before-)": ("(a big)", "(a big)", "(a)"),
    "deleted-before-]": (r"\[a big\]", "[a big]", "[a]"),
    "deleted-after-{": (r"\{big a\}", "{big a}", "{a}"),
    "deleted-after-<": ("<big a", "<big a", "<a"),
    "deleted-before-&": ("a big& b", "a big& b", "a& b"),
    "deleted-after-backtick": ("a\\`big b", "a`big b", "a`b"),
    "deleted-after-$": (r"\$big 5", "$big 5", "$5"),
    "deleted-after-~": (r"\~big 5", "~big 5", "~5"),
    "typed-after-<": ("<5 a", "<5 a", "<LOD a"),
    "typed-after-&": ("R&5 a", "R&5 a", "R&D a"),
    "after-a-tag-opening-<-with-a-bare->": (
        "<LOD (in mg) were high, not >0.5,", "<LOD (in mg) were high, not >0.5,",
        "<LOD (in mg) were low, not >0.5,",
    ),
}
#: The other side of each: the same edits where nothing kept beside them can read
#: otherwise, written word by word with the emphasis kept.
_READ_THE_SAME = {
    "deleted-beside-a-letter": ("x big y", "x big y", "x y"),
    "deleted-beside-emphasis": ("*a* big b", "a big b", "a b"),
    "deleted-beside-code": ("`a` big b", "a big b", "a b"),
    "digits-typed-after-<": ("<5 a", "<5 a", "<7 a"),
    "digits-typed-after-&": ("R&5 a", "R&5 a", "R&7 a"),
    "after-a-<-opening-no-tag": ("<5 (in mg) were high, not >0.5,",
                                 "<5 (in mg) were high, not >0.5,",
                                 "<5 (in mg) were low, not >0.5,"),
    "after-a-tag-opening-<-with-no->": ("<LOD (in mg) were high", "<LOD (in mg) were high",
                                        "<LOD (in mg) were low"),
}  # fmt: skip


@pytest.mark.parametrize("case", sorted(_READ_OTHERWISE) + sorted(_READ_THE_SAME))
def test_an_edit_beside_what_could_read_otherwise_writes_its_whole_stretch_plain(
    case: str,
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A merged edit can lose the inline formatting it
    meets", some edits write their whole stretch plain): words deleted next to a character
    Markdown reads as markup, words typed straight after a kept `<` or `&` that can open a
    tag or an entity, and an edit after a `<` that can open a tag with a bare `>` after it
    write the stretch from Word's text, losing its emphasis, and the dry run lists it."""
    source, printed, returned = {**_READ_OTHERWISE, **_READ_THE_SAME}[case]
    aligned = merged_alignment(
        f"*Seen* in {source} x at {{{{results.x}}}}.", f"Seen in {printed} x at ⟦3.84⟧.",
        f"Seen in {returned} x at 3.84.",
    )  # fmt: skip
    if case in _READ_OTHERWISE:
        assert aligned.rebuilt is not None and aligned.rebuilt.startswith("Seen in ")
        assert aligned.flattened == (f"Seen in {returned} x at",)
    else:
        assert aligned.rebuilt is not None and aligned.rebuilt.startswith("*Seen* in ")
        assert aligned.flattened == ()


def test_a_stretch_after_a_quote_left_open_or_beside_a_bare_brace_is_written_plain() -> None:
    """A known gap (DESIGN.md, Known gaps, "A merged edit can lose the inline formatting it
    meets", some edits write their whole stretch plain): a stretch while a straight quote
    opened before it is still open, and any stretch of a paragraph whose prose has a bare
    brace, are written from Word's text, their emphasis lost; with the quote closed, or no
    brace, the emphasis is kept."""
    opened = merged_alignment(
        "He said 'big {{results.x}} and *all* grew' then.",
        "He said ‘big ⟦3.84⟧ and all grew’ then.", "He said ‘big 3.84 and all rose’ then.",
    )  # fmt: skip
    assert opened.rebuilt == "He said 'big {{results.x}} and all rose' then."
    assert opened.flattened == ("and all rose’ then.",)
    closed = merged_alignment(
        "He said 'big' {{results.x}} and *all* grew then.",
        "He said ‘big’ ⟦3.84⟧ and all grew then.", "He said ‘big’ 3.84 and all rose then.",
    )  # fmt: skip
    assert closed.rebuilt == "He said 'big' {{results.x}} and *all* rose then."
    for brace, kept in (("The set {a, b} at", "with all rose."), ("The set at", "")):
        aligned = merged_alignment(
            f"{brace} {{{{results.x}}}} with *all* grew.",
            f"{brace} ⟦3.84⟧ with all grew.", f"{brace} 3.84 with all rose.",
        )  # fmt: skip
        assert aligned.flattened == ((kept,) if kept else ()), brace


def test_a_merge_that_does_not_read_back_as_word_s_text_writes_its_stretch_plain() -> None:
    """A known gap (DESIGN.md, Known gaps, "A merged edit can lose the inline formatting it
    meets", some edits write their whole stretch plain): the space before an italic `_b_`
    deleted in Word, written word by word, makes `a\\__b_`, which does not read back as
    Word's "a_b"; the stretch is written from Word's text, and the emphasis of `*d*` is lost
    with it. An edit that reads back keeps both."""
    source = "of a _b_ c and *d* at {{results.x}} now."
    printed = "of a b c and d at ⟦3.84⟧ now."
    joined = merged_alignment(source, printed, "of a_b c and d at 3.84 now.")
    assert joined.rebuilt == "of a_b c and d at {{results.x}} now."
    assert joined.flattened == ("of a_b c and d at",)
    edited = merged_alignment(source, printed, "of a b c and e at 3.84 now.")
    assert edited.rebuilt == "of a _b_ c and *e* at {{results.x}} now."
    assert edited.flattened == ()


#: A citation style whose citations are notes, which pandoc writes as footnotes.
NOTE_CSL = MINIMAL_CSL.replace('class="in-text"', 'class="note"').replace(
    "Minimal numeric", "Minimal note"
)


@needs_pandoc
def test_a_citation_in_a_note_style_is_refused_before_a_stretch_is_written(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A merged edit can lose the inline formatting it
    meets", some edits write their whole stretch plain): in a note style pandoc drops the
    space before the note, so the source's "word " is printed "word"; a word edited beside it
    in Word refuses the paragraph, as one whose numbers, citations and markup could not be
    told apart from its prose, and `--apply` writes nothing."""
    from manuscript_guard.cli import main

    style = tmp_path / "note.csl"
    style.write_text(NOTE_CSL, encoding="utf-8", newline="\n")
    with_paragraphs(project, "A *big* word [@fictionalClassSignal2019] and more of it here.")
    assert main(["build", str(project), "--offline", "--csl", str(style)]) == 0
    built = project / "build" / "manuscript.docx"
    xml = _docx_part(built, "word/document.xml")
    assert re.search(r">word</w:t></w:r><w:r><w:rPr><w:rStyle w:val=\"FootnoteReference\"", xml)
    returned = edit_docx(built, tmp_path / "back.docx", {">word</w:t>": ">term</w:t>"})
    assert ">term</w:t>" in _docx_part(returned, "word/document.xml")
    source = project / "manuscript" / "main.md"
    before = source.read_text(encoding="utf-8")
    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--csl", str(style), "--apply"]) == 1
    out = capsys.readouterr().out
    refused = next(b for b in out.split("\n\n") if "+ A big term and more of it here." in b)
    said = " ".join(refused.split())
    assert said.startswith("NOT merged into"), out
    assert "citations and markup could not be told apart from its prose" in said, out
    assert source.read_text(encoding="utf-8") == before


def test_of_two_equal_words_the_comparison_chooses_which_was_typed() -> None:
    """A known gap (DESIGN.md, Known gaps, "A merged edit can lose the inline formatting it
    meets", which of two equal words was edited): "very" typed before a bold "very" is
    lined up as the first, and the bold stays on the second."""
    aligned = merged_alignment(
        "It was **very** large at {{results.x}}.", "It was very large at ⟦3.84⟧.",
        "It was very very large at 3.84.",
    )  # fmt: skip
    assert aligned.rebuilt == "It was very **very** large at {{results.x}}."


@pytest.mark.parametrize(
    ("source", "rendered", "returned", "refused"),
    [
        pytest.param("As [1][2] shown, high in all.", "As [1][2] shown, high in all.",
                     "As [1][2] shown, high in most.", "markup", id="undefined-reference-link"),
        pytest.param("See [reg] for it, high in all.", "See reg for it, high in all.",
                     "See reg for it, high in most.", "unaligned", id="defined-shortcut-link"),
    ],
)  # fmt: skip
def test_a_link_read_otherwise_than_pandoc_reads_it_refuses_the_edit(
    source: str, rendered: str, returned: str, refused: str
) -> None:
    """A known gap (DESIGN.md, Known gaps, "Merging a reworded paragraph refuses, rather than
    drops", the reading is pandoc's, closely enough): `[1][2]`, text to pandoc with no
    reference definition, is a link here, and an edit far from it is refused by name;
    `[reg]`, a link to pandoc with a definition, is text here, and a paragraph holding it
    cannot be lined up, whatever the edit."""
    aligned = merged_alignment(source, rendered, returned)
    assert aligned.rebuilt is None
    if refused == "markup":
        assert aligned.markup == ("a link",)
    else:
        assert aligned.unaligned


@pytest.mark.parametrize(
    ("written", "printed", "plain", "kept"),
    [
        ("&lt;LOD", "<LOD", "\\<LOD", "&lt;LOD"),
        ("5&nbsp;mg", "5\N{NO-BREAK SPACE}mg", "5\N{NO-BREAK SPACE}mg", "5&nbsp;mg"),
        ("5\\ mg", "5\N{NO-BREAK SPACE}mg", "5\N{NO-BREAK SPACE}mg", "5\\ mg"),
        ('a \\"b\\"', 'a "b"', 'a "b"', 'a \\"b\\"'),
    ],
    ids=["entity-lt", "entity-nbsp", "escaped-space", "escaped-quote"],
)
def test_text_written_from_word_loses_the_source_s_way_of_writing_a_character(
    written: str, printed: str, plain: str, kept: str
) -> None:
    """A known gap (DESIGN.md, Known gaps, "Merging a reworded paragraph refuses, rather than
    drops", what is written from Word's text): a stretch written from Word's text writes
    `&lt;` as `\\<`, `&nbsp;` and `\\ ` as the no-break space itself, and `\\"` bare. Written
    word by word, the source's own way of writing each is kept."""
    plain_stretch = merged_alignment(
        f"*Seen* in {written} (big a) x at {{{{results.x}}}}.",
        f"Seen in {printed} (big a) x at ⟦3.84⟧.", f"Seen in {printed} (a) x at 3.84.",
    )  # fmt: skip
    assert plain_stretch.rebuilt == f"Seen in {plain} (a) x at {{{{results.x}}}}."
    word_by_word = merged_alignment(
        f"*Seen* in {written} big x at {{{{results.x}}}}.",
        f"Seen in {printed} big x at ⟦3.84⟧.", f"Seen in {printed} x at 3.84.",
    )  # fmt: skip
    assert word_by_word.rebuilt == f"*Seen* in {kept} x at {{{{results.x}}}}."


def _pandoc_prints(markdown: str) -> str:
    import subprocess

    return subprocess.run(
        ["pandoc", "-f", "markdown", "-t", "plain", "--wrap=none"],
        input=markdown.encode("utf-8"), capture_output=True, check=True, timeout=60,
    ).stdout.decode("utf-8").strip()  # fmt: skip


def test_a_straight_quote_opens_by_rule_and_its_curly_close_is_written_straight() -> None:
    """A known gap (DESIGN.md, Known gaps, "Where a straight quote opens is read by a rule,
    not by pandoc"): where the build printed a ‘ in the stretch, the first ’ of the edited
    stretch that closes it is written straight, a space typed before it kept; pandoc trims
    that space, and "3.84 ’" prints as "3.84’". Where the build printed none, as for the `'`
    of `'Tis`, a ’ typed in the edited stretch stays curly."""
    closing = merged_alignment(
        "They said 'it was {{results.x}}' in all.", "They said ‘it was ⟦3.84⟧’ in all.",
        "They said ‘it was 3.84 ’ in most.",
    )  # fmt: skip
    assert closing.rebuilt == "They said 'it was {{results.x}} ' in most."
    if PANDOC:
        printed = _pandoc_prints(closing.rebuilt.replace("{{results.x}}", "3.84"))
        assert printed == "They said ‘it was 3.84’ in most."
    tis = merged_alignment(
        "'Tis {{results.x}} and high’ in all.", "’Tis ⟦3.84⟧ and high’ in all.",
        "’Tis 3.84 and very high’ in all.",
    )  # fmt: skip
    assert tis.rebuilt == "'Tis {{results.x}} and very high’ in all."


#: Where a straight `'` opens a quotation around a binding, each placement the quote rule was
#: tried in against pandoc; `{X}` stands for the binding.
_QUOTE_PLACEMENTS = [
    "They said 'it was {X}' in all.",
    "They said ('it was {X}') in all.",
    "They said -'it was {X}' in all.",
    "They said—'it was {X}' in all.",
    "They said:'it was {X}' in all.",
    "They said ['it was {X}'] in all.",
    "They said '{X} was it' in all.",
    "They said '*it* was {X}' in all.",
    "They said '90s {X}' in all.",
    "They said 'it was {X}'s' in all.",
    "It was 'a' {X} and 'b' in all.",
    "They said 'tis {X}' in all.",
]


@needs_pandoc
@pytest.mark.parametrize("placement", _QUOTE_PLACEMENTS)
def test_a_quote_the_rule_opens_prints_as_word_s_text_read(placement: str) -> None:
    """A known gap (DESIGN.md, Known gaps, "Where a straight quote opens is read by a rule,
    not by pandoc"): in each placement tried, the stretch after the binding edited in Word
    and the paragraph rebuilt, pandoc prints it exactly as Word's text read, every quote the
    right way round."""
    printed = _pandoc_prints(placement.replace("{X}", "QQQ"))
    assert "QQQ" in printed, printed
    returned = printed.replace("QQQ", "3.84").replace("in all", "in most")
    aligned = merged_alignment(
        placement.replace("{X}", "{{results.x}}"), printed.replace("QQQ", "⟦3.84⟧"),
        returned,
    )  # fmt: skip
    assert aligned.rebuilt is not None, placement
    assert _pandoc_prints(aligned.rebuilt.replace("{{results.x}}", "3.84")) == returned


def test_a_straight_quote_from_word_is_written_as_typed_and_may_pair_across_a_token() -> None:
    """A known gap (DESIGN.md, Known gaps, "A straight quote from Word is typeset like one in
    the source"): curly quotes turned straight in Word rebuild the source as it was, so the
    change is lost; a straight quote typed before a value pairs with the source's straight
    one after it, and `'high' at "{{x}} and "low"` prints “3.84 and”low”. A quoted value the
    source opened after a `<` of its own keeps its straight closing quote when its stretch is
    edited, and an edit beside that quote is refused."""
    signal = 'They called it "a signal" at {{results.x}} in all.'
    straightened = merged_alignment(
        signal, "They called it “a signal” at ⟦3.84⟧ in all.",
        'They called it "a signal" at 3.84 in all.',
    )  # fmt: skip
    assert straightened.rebuilt == signal
    paired = merged_alignment(
        "'high' at {{results.x}} and \"low\"", "‘high’ at ⟦3.84⟧ and “low”",
        "‘high’ at \"3.84 and “low”",
    )  # fmt: skip
    assert paired.rebuilt == "'high' at \"{{results.x}} and \"low\""
    if PANDOC:
        printed = _pandoc_prints(paired.rebuilt.replace("{{results.x}}", "3.84"))
        assert printed == "‘high’ at “3.84 and”low”"
    coded = 'Values <LOD in {{results.u}} were coded="HR {{results.x}} or LOD" in all.'
    printed_coded = "Values <LOD in ⟦mg⟧ were coded=“HR ⟦3.84⟧ or LOD” in all."
    edited = merged_alignment(
        coded, printed_coded, "Values <LOD in mg were coded=“HR 3.84 or LOD” in most."
    )
    assert edited.rebuilt == coded.replace("in all.", "in most.")
    beside = merged_alignment(
        coded, printed_coded, "Values <LOD in mg were coded=“HR 3.84 or LLOD” in all."
    )
    assert beside.rebuilt is None


#: Documents Word itself saved, for what Word does to a document that no test can say for it.
WORD_SAVED = Path(__file__).parent / "data" / "word"


def _restamped(word_saved: Path, build: Path, target: Path) -> Path:
    """A document Word saved, carrying the properties of `build`: its source stamp and its
    record of paragraphs, which say which build it is."""
    with zipfile.ZipFile(build) as fresh:
        custom = fresh.read("docProps/custom.xml")
    with zipfile.ZipFile(word_saved) as zin, zipfile.ZipFile(target, "w") as zout:
        for item in zin.infolist():
            data = custom if item.filename == "docProps/custom.xml" else zin.read(item.filename)
            zout.writestr(item, data)
    return target


@needs_pandoc
def test_a_word_changed_in_word_keeps_the_bold_and_straight_quotes_beside_it(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """`reworded-in-word.docx` is the example's `build/manuscript.docx` (`build --offline`),
    opened in Word 16 over COM on 2026-11-05 and edited by finding text: with Track Changes
    off, "common" in "is a common reason" replaced by "frequent"; then, with Track Changes
    on, "repeated" in "reports repeated another's" replaced by "duplicated", the revision
    left as Word recorded it; saved as .docx. The person who saved it is renamed `Ana
    Author` and Word's account record of them removed; nothing else was changed, but for
    the example's sentence that is no longer a claim of absence, whose words were changed
    in document.xml on 2026-11-08 to match the example (item 4). The
    abstract is one paragraph, and its first stretch, up to its first value, holds the bold
    "Background." and "Methods."; the Methods stretch holds "another's", which the build
    printed curly.
    Each stretch used to be written whole from Word's text: both bolds were lost, and the
    apostrophe came back curly. Only the two words are written now.
    The fixture is the example as it was built that day: a change to the example's
    manuscript, or to what the build prints of it, makes the count of merges fail, and
    the document is then saved again in Word as above. The paragraph that cites a work by
    its DOI, added since with what it brings (A1), is taken out instead."""
    from manuscript_guard.cli import main

    before_the_example_cited_a_doi(project)
    path = project / "manuscript" / "main.md"
    before = path.read_text(encoding="utf-8")
    assert main(["build", str(project), "--offline"]) == 0
    build = project / "build" / "manuscript.docx"
    returned = _restamped(WORD_SAVED / "reworded-in-word.docx", build, tmp_path / "back.docx")
    capsys.readouterr()
    assert main(["import", str(returned), str(project)]) == 1
    said = capsys.readouterr().out
    assert said.count("would merge into") == 2, said
    assert "written as Word's plain text" not in said, said
    assert path.read_text(encoding="utf-8") == before, "a dry run wrote"
    code = main(["import", str(returned), str(project), "--apply"])
    applied = capsys.readouterr().out
    # The build Word's copy was saved from printed that machine's Python and statsmodels; a
    # build elsewhere prints its own, which import refuses as a changed number. Only that may
    # be left over (CI's Ubuntu job, round 2 of #516).
    refused = [block for block in applied.split("\n\n") if "NOT merged into" in block]
    for block in refused:
        keys = re.findall(r"comes from (\S+?)\. ", block)
        assert keys and all(k.startswith("results.software.") for k in keys), applied
    assert code == (1 if refused else 0), applied
    expected = before.replace("is a common reason", "is a frequent reason", 1).replace(
        "reports repeated another's", "reports duplicated another's", 1
    )
    assert expected != before
    assert path.read_text(encoding="utf-8") == expected


def test_segments_splits_prose_from_what_the_author_does_not_own() -> None:
    prose, protected = segments("a {{results.x}} b [@key] c @other d")
    assert protected == ["{{results.x}}", "[@key]", "@other"]
    assert len(prose) == len(protected) + 1


def test_a_number_that_grew_a_digit_is_refused() -> None:
    """Substring search found '3.84' inside '13.84' and merged `1{{results.ror.point}}`.

    And a sign or a comparison glued in front changes the value too - including the en and
    em dashes Word's AutoCorrect makes of a hyphen, which merged as `–{{results.ror.point}}`
    and turned a ratio negative in the next build."""
    source = "The ratio was {{results.ror.point}} overall."
    for edited in (
        "13.84", "3.845", "-3.84", "3.84.1",
        "–3.84", "—3.84", "−3.84", "<3.84", "≤3.84", "~3.84", "≈3.84",
    ):
        returned = f"The ratio was {edited} overall."
        assert merged(source, "The ratio was ⟦3.84⟧ overall.", returned) is None, edited


@pytest.mark.parametrize(
    ("source", "marked", "returned", "named"),
    [
        pytest.param(*(("The ratio was {{results.x}} overall.", "The ratio was ⟦3.84⟧ overall.")),
                     f"The ratio was {sign} 3.84 overall.", f"'{sign} 3.84'", id=name)
        for name, sign in (("en-dash", "–"), ("hyphen", "-"), ("minus", "−"),
                           ("less-than", "<"), ("plus-minus", "±"), ("tilde", "~"))
    ] + [
        pytest.param("The ratio was {{results.x}} overall.", "The ratio was ⟦3.84⟧ overall.",
                     f"The ratio was 3.84{unit} overall.", f"'3.84{unit}'", id=name)
        for name, unit in (("percent", "%"), ("spaced-percent", " %"), ("per-mille", "‰"),
                           ("unit", " mg"), ("no-break-unit", " mg/L"))
    ] + [
        pytest.param("The dose was {{results.x}} mg overall.", "The dose was ⟦3.84⟧ mg overall.",
                     "The dose was 3.84 µg overall.", "'3.84 µg'", id="unit-changed"),
        pytest.param("The dose was {{results.x}} mg overall.", "The dose was ⟦3.84⟧ mg overall.",
                     "The dose was 3.84 overall.", "'3.84'", id="unit-taken-out"),
        pytest.param("The share was {{results.x}}% overall.", "The share was ⟦3.84⟧% overall.",
                     "The share was 3.84 overall.", "'3.84'", id="percent-taken-out"),
        # Known gaps: a spaced en dash that opens an aside is read as a sign all the same.
        pytest.param("The ratio was {{results.x}} high.", "The ratio was ⟦3.84⟧ high.",
                     "The ratio – 3.84 – was high.", "'– 3.84'", id="an-aside"),
    ],
)  # fmt: skip
def test_a_sign_or_unit_set_beside_a_value_in_word_is_refused_and_named(
    source: str, marked: str, returned: str, named: str
) -> None:
    """Only a sign glued to a value was a change to it. "– 3.84", with a space, read as
    punctuation and merged, and so did a percent sign or a unit added after a value, or one
    changed or taken out: each changes what the sentence claims, and `check` saw the binding
    intact. The refusal says what Word shows, where the value comes from, and what to do."""
    from manuscript_guard.merge import why

    aligned = merged_alignment(source, marked, returned)
    assert aligned.rebuilt is None, returned
    said = " ".join(why(aligned))
    assert named in said and "results.x" in said, said
    assert "in the .md" in said and "analysis" in said, said


@pytest.mark.parametrize(
    ("source", "marked", "returned", "expected"),
    [
        pytest.param(
            "Ranged from {{results.lo}} to {{results.hi}} here.",
            "Ranged from ⟦2⟧ to ⟦3.84⟧ here.",
            "Ranged from 2 – 3.84 here.",
            "Ranged from {{results.lo}} – {{results.hi}} here.",
            id="a-range-dash",
        ),
        pytest.param(
            "The ratio was {{results.x}} at last.",
            "The ratio was ⟦3.84⟧ at last.",
            "The ratio was — 3.84 — at last.",
            "The ratio was — {{results.x}} — at last.",
            id="an-em-dash",
        ),
        pytest.param(
            "The OR was {{results.x}} overall.",
            "The OR was ⟦3.84⟧ overall.",
            "The OR = 3.84 overall.",
            "The OR = {{results.x}} overall.",
            id="an-equals-sign",
        ),
        pytest.param(
            "Shares went from {{results.lo}}% to {{results.hi}}% here.",
            "Shares went from ⟦12⟧% to ⟦15⟧% here.",
            "Shares went from 12% – 15% here.",
            "Shares went from {{results.lo}}% – {{results.hi}}% here.",
            id="a-range-in-percent",
        ),
        pytest.param(
            "Levels went from {{results.lo}} mg/L to {{results.hi}} mg/L here.",
            "Levels went from ⟦12⟧ mg/L to ⟦15⟧ mg/L here.",
            "Levels went from 12 mg/L – 15 mg/L here.",
            "Levels went from {{results.lo}} mg/L – {{results.hi}} mg/L here.",
            id="a-range-in-milligrams-per-litre",
        ),
        pytest.param(
            "Fever ran from {{results.lo}} °C to {{results.hi}} °C here.",
            "Fever ran from ⟦36⟧ °C to ⟦38⟧ °C here.",
            "Fever ran from 36 °C – 38 °C here.",
            "Fever ran from {{results.lo}} °C – {{results.hi}} °C here.",
            id="a-range-in-degrees",
        ),
        pytest.param(
            "Copies went from 10³ to {{results.hi}} here.",
            "Copies went from 10³ to ⟦3840⟧ here.",
            "Copies went from 10³ – 3840 here.",
            "Copies went from 10³ – {{results.hi}} here.",
            id="a-range-from-a-power",
        ),
        pytest.param(
            "The dose was {{results.x}} mg overall.",
            "The dose was ⟦3.84⟧ mg overall.",
            "The dose was 3.84 mg in all.",
            "The dose was {{results.x}} mg in all.",
            id="the-unit-kept",
        ),
        pytest.param(
            "The share was {{results.x}}% here, – it seems.",
            "The share was ⟦3.84⟧% here, – it seems.",
            "The share was 3.84% there, – it seems.",
            "The share was {{results.x}}% there, – it seems.",
            id="the-percent-and-a-dash-kept",
        ),
        pytest.param(
            "Seen in {{results.drug}} users overall.",
            "Seen in ⟦aspirin⟧ users overall.",
            "Seen in – aspirin users % overall.",
            "Seen in – {{results.drug}} users % overall.",
            id="beside-a-word-value",
        ),
        pytest.param(
            "As reported [@smith2020] in all.",
            "As reported ⟦[1]⟧ in all.",
            "As reported – [1] % in all.",
            "As reported – [@smith2020] % in all.",
            id="beside-a-citation",
        ),
    ],
)
def test_a_sign_or_unit_that_changes_no_value_still_merges(
    source: str, marked: str, returned: str, expected: str
) -> None:
    """The refusal above is of a value's own sign and unit. A dash between two numbers is a
    range, a percent sign or unit after the first number included, an em dash is punctuation,
    never a minus, and an equals sign says the value is what it was; a unit or a dash the
    source already had is kept; a value that is a word, and a citation, have no sign or unit
    to change."""
    assert merged(source, marked, returned) == expected


@pytest.mark.parametrize(
    "typed",
    [" years", "-fold", " patients", "×"],
    ids=["a-word", "a-hyphened-word", "a-count", "a-times-sign"],
)
def test_a_word_after_a_value_that_is_no_unit_still_merges(typed: str) -> None:
    """Known gaps: only what G2 reads as a unit after a binding (`bound_units.unit_at`), or a
    percent sign, is a change to a value's unit. "3.84 years", "3.84-fold" or "3.84×",
    typed in Word, changes what the sentence claims as "3.84 mg" does, and merges."""
    source = "The ratio was {{results.x}} overall."
    out = merged(source, "The ratio was ⟦3.84⟧ overall.", f"The ratio was 3.84{typed} overall.")
    assert out is not None and "{{results.x}}" in out, out


@needs_pandoc
def test_a_tag_left_open_by_the_paragraph_before_is_not_seen(tmp_path: Path) -> None:
    """Known gaps: the merge reads each paragraph for the tags pandoc would read in it, and
    not the paragraph before. One that ends after an `=` of a would-be tag carries the tag
    on into the next, whose identifier is then the value, and "(see Table 2)" there kept it
    from closing at the next `>`. Deleted in Word, the next paragraph merges, and pandoc
    prints the two as the words after that `>`."""
    import subprocess

    from manuscript_guard.roundtrip import _pandoc_tags, paragraph_text

    before = "Values <LOD in mg/L were set to x="
    assert _pandoc_tags(before)[-1].endswith("...")
    rebuilt = realign(
        "Then (see Table 2) all were kept >ULOQ in the end.",
        "Then (see Table 2) all were kept >ULOQ in the end.",
        "Then all were kept >ULOQ in the end.",
    )
    assert rebuilt == "Then all were kept >ULOQ in the end."
    path = tmp_path / "a.md"
    path.write_text(f"[]{{#mg-p-x-0}}{before}\n\n[]{{#mg-p-x-1}}{rebuilt}\n", encoding="utf-8")
    subprocess.run(["pandoc", str(path), "-o", str(tmp_path / "a.docx")], check=True)
    printed = paragraph_text(tmp_path / "a.docx")
    assert "Then" not in " ".join(printed.values()), printed


@pytest.mark.parametrize(
    ("source", "named"),
    [
        ("See the [agency report](https://example.org/r) for details.", "a link"),
        ("See the agency report.^[Withdrawn in 2019.] It has details.", "a footnote"),
        ("See the agency report, $n = 3$, for details.", "an equation"),
    ],
    ids=["link", "footnote", "math"],
)
def test_a_paragraph_whose_markup_word_cannot_carry_is_refused(source: str, named: str) -> None:
    """Word's plain text has the link's words but not its address, a footnote's
    reference mark but not its text, and none of an equation. Merging it over the source
    deleted them."""
    from manuscript_guard.merge import why

    rendered = "See the agency report for details."
    aligned = align(source, rendered, "See the agency report for more details.", [])
    assert aligned.rebuilt is None
    assert named in why(aligned)[0]


@pytest.mark.parametrize(
    ("source", "rendered", "returned", "expected"),
    [
        pytest.param(
            "The drug's ratio was {{results.x}} here.",
            "The drug’s ratio was ⟦3.84⟧ here.",
            "The drug’s ratio was 3.84 there.",
            "The drug's ratio was {{results.x}} there.",
            id="apostrophe",
        ),
        pytest.param(
            'The so-called "signal" was {{results.x}} here.',
            "The so-called “signal” was ⟦3.84⟧ here.",
            "The so-called “signal” was 3.84 there.",
            'The so-called "signal" was {{results.x}} there.',
            id="double-quotes",
        ),
        pytest.param(
            "Rates -- and odds --- were {{results.x}} here.",
            "Rates – and odds — were ⟦3.84⟧ here.",
            "Rates – and odds — were 3.84 there.",
            "Rates -- and odds --- were {{results.x}} there.",
            id="dashes",
        ),
        pytest.param(
            "Odds... were {{results.x}} here.",
            "Odds… were ⟦3.84⟧ here.",
            "Odds… were 3.84 there.",
            "Odds... were {{results.x}} there.",
            id="ellipsis",
        ),
        pytest.param(
            "Run with `--offline_mode`, the ratio was {{results.x}} here.",
            "Run with --offline_mode, the ratio was ⟦3.84⟧ here.",
            "Run with --offline_mode, the ratio was 3.84 there.",
            "Run with `--offline_mode`, the ratio was {{results.x}} there.",
            id="code",
        ),
        pytest.param(
            "Per m^2^ and H~2~O, the \\*raw\\* ratio was {{results.x}} here.",
            "Per m2 and H2O, the *raw* ratio was ⟦3.84⟧ here.",
            "Per m2 and H2O, the *raw* ratio was 3.84 there.",
            "Per m^2^ and H~2~O, the \\*raw\\* ratio was {{results.x}} there.",
            id="other-markup",
        ),
        pytest.param(
            "The drug's ratio was {{results.x}} here.",
            "The drug’s ratio was ⟦3.84⟧ here.",
            "The drug's ratio was 3.84 there.",
            "The drug's ratio was {{results.x}} there.",
            id="a-quote-retyped-straight-is-not-an-edit",
        ),
    ],
)
def test_how_pandoc_renders_prose_does_not_stop_a_rewording(
    source: str, rendered: str, returned: str, expected: str
) -> None:
    """Pandoc typesets prose - `drug's` reaches Word as `drug’s`, `--` as an en dash - and
    renders its markup. The source's prose was looked for verbatim in the rendered text, so a
    paragraph with a binding and an apostrophe was refused as "could not be lined up". With
    the tokens' extents known, prose is only ever compared with rendered prose."""
    assert merged(source, rendered, returned) == expected


def test_a_value_is_found_in_its_own_place_not_in_the_prose_before_it() -> None:
    """'Table 1 shows 1 events' - the first '1' is prose. Searching for the rendered value
    from the start of the paragraph moved the binding onto the table number and left the
    value behind as a literal."""
    source = "Table 1 shows {{results.x}} events."
    out = merged(source, "Table 1 shows ⟦1⟧ events.", "Table 1 now shows 1 events.")
    assert out == "Table 1 now shows {{results.x}} events."


def test_a_citation_ending_a_paragraph_keeps_its_own_full_stop() -> None:
    """'(Smith et al. 2020).' - the source's last prose piece is '.', and searching for it
    found the one after 'al', so the rest of the citation became prose and merged as
    `[@smith2020]. 2020).`"""
    source = "Earlier work agreed on this point [@smith2020]."
    out = merged(
        source,
        "Earlier work agreed on this point ⟦(Smith et al. 2020)⟧.",
        "Earlier studies agreed on this point (Smith et al. 2020).",
    )
    assert out == "Earlier studies agreed on this point [@smith2020]."


def test_a_value_ending_a_sentence_is_not_cut_at_its_decimal_point() -> None:
    """The same search found the final '.' inside '3.84' and refused the paragraph as
    "'3' comes from results.ror.point" - a value that had not changed, cut in half."""
    source = "The reporting odds ratio was {{results.ror.point}}."
    out = merged(
        source, "The reporting odds ratio was ⟦3.84⟧.", "The odds ratio was 3.84."
    )
    assert out == "The odds ratio was {{results.ror.point}}."


def test_an_edit_inside_a_citation_is_refused_not_merged_as_prose() -> None:
    """'Both (Smith and Jones 2020) and (Lee 2021)': the prose ' and ' was found inside the
    first citation, so a co-author's 'and' -> '&' in the citation merged as prose, between
    the two citations."""
    from manuscript_guard.merge import why

    source = "Both [@a] and [@b] agree."
    plain, spans = unmark("Both ⟦(Smith and Jones 2020)⟧ and ⟦(Lee 2021)⟧ agree.")
    aligned = align(source, plain, "Both (Smith & Jones 2020) and (Lee 2021) agree.", spans)
    assert aligned.rebuilt is None
    assert "[@a]" in " ".join(why(aligned))


def test_a_narrative_citation_is_protected_like_any_other() -> None:
    """`@smith2020` without brackets was not protected at all: in a paragraph with no other
    binding, a rewording merged it back as the plain text "Smith (2020)"."""
    source = "As @smith2020 found, this holds."
    rendered = "As ⟦Smith (2020)⟧ found, this holds."
    assert merged(source, rendered, "As Smith (2020) found, this clearly holds.") == (
        "As @smith2020 found, this clearly holds."
    )
    assert merged(source, rendered, "As Smith (2021) found, this holds.") is None


def test_two_tokens_with_nothing_between_them_are_refused_as_unaligned() -> None:
    """Their extents are known in the build, but Word's text has no seam between '1' and
    '2'. Refused, and not as "'1' comes from results.a", which would say a value that had
    not changed was changed."""

    aligned = align("Values {{results.a}}{{results.b}} here.", "Values 12 here.",
                    "Values 12 there.", [(7, 8), (8, 9)])
    assert aligned.rebuilt is None
    assert aligned.unaligned and not aligned.changed


def test_a_citation_is_its_own_brackets_and_no_more() -> None:
    """The citation pattern started at the first `[` with an `@` before the next `]`, so the
    prose "[low, high) were rescaled as in" became part of a citation token."""
    assert segments("Scores in [low, high) were rescaled as in [@key].")[1] == ["[@key]"]
    assert segments("Nested [see [@smith2020]] here.")[1] == ["[@smith2020]"]


def test_a_citation_keeps_the_brackets_inside_it() -> None:
    """The narrowed pattern could not contain `[`, so `[@key, p. 3 [emphasis added]]`
    matched nothing and an edit merged the citation back as plain text."""
    assert segments("Quoted [@key, p. 3 [emphasis added]] as {{results.a}}.")[1] == [
        "[@key, p. 3 [emphasis added]]",
        "{{results.a}}",
    ]
    assert segments("Per [@who2021, Annex \\[2\\]] here.")[1] == ["[@who2021, Annex \\[2\\]]"]
    assert segments("As @key [p. 33] says, it was {{results.a}}.")[1] == [
        "@key [p. 33]",
        "{{results.a}}",
    ]


@pytest.mark.parametrize(
    "citation",
    [
        "[@2019who]",
        "[@_underkey]",
        "[@Élodie2020]",
        "[@{10.1000/xyz}]",
        "[see @{https://ex.org/a?b=c&d=e}, p. 4]",
        "@2019who",
        "@Élodie2020",
        "@{10.1000/xyz}",
    ],
)
def test_a_key_pandoc_reads_is_a_citation_here_too(citation: str) -> None:
    """Keys were read as starting with an ASCII letter, and pandoc also reads a digit, an
    underscore, any letter and a key in braces. `[@2019who]` stayed in the prose, and a
    rewording beside it merged the citation back as its rendered text."""
    assert segments(f"Rates rose {citation} in all.")[1] == [citation]


@pytest.mark.parametrize(
    ("paragraph", "expected"),
    [
        pytest.param(
            "As shown [@key, table {{results.t}}], it was {{results.x}} here.",
            ["[@key, table {{results.t}}]", "{{results.x}}"],
            id="binding-inside-a-citation",
        ),
        pytest.param(
            "As @key [table {{results.t}}] shows, it was {{results.x}} here.",
            ["@key [table {{results.t}}]", "{{results.x}}"],
            id="binding-in-a-locator",
        ),
        pytest.param(
            "As @key\n[p. 33] says, it was {{results.x}} here.",
            ["@key\n[p. 33]", "{{results.x}}"],
            id="locator-on-the-next-line",
        ),
        pytest.param(
            "As @a [@b] and @c [see @d, p. 4] say, it was {{results.x}}.",
            ["@a [@b]", "@c [see @d, p. 4]", "{{results.x}}"],
            id="narrative-and-bracketed-read-as-one",
        ),
        pytest.param(
            "Run `fit(@cohort)` or <https://www.npmjs.com/package/@zfish/ror> on {{results.x}}.",
            ["{{results.x}}"],
            id="code-and-autolink",
        ),
        pytest.param(
            "Version `v{{results.version}}` was used.",
            ["{{results.version}}"],
            id="binding-in-code",
        ),
    ],
)
def test_tokens_are_what_pandoc_reads_as_one(paragraph: str, expected: list[str]) -> None:
    """A binding inside a citation dropped the citation, which then stayed in the prose and
    refused every edit; `@a [@b]` is one citation to pandoc and was two tokens here, and a
    key in code or an autolink was a token that marking broke. Each refused its paragraph
    for good."""
    assert segments(paragraph)[1] == expected


def test_a_citation_holding_a_binding_takes_a_rewording() -> None:
    source = "As shown [@key, table {{results.t}}], it was {{results.x}} in zebrafish."
    out = merged(
        source,
        "As shown ⟦(Key 2019, table 10)⟧, it was ⟦3.84⟧ in zebrafish.",
        "As shown (Key 2019, table 10), it was 3.84 in all zebrafish.",
    )
    assert out == source.replace("in zebrafish", "in all zebrafish")


@pytest.mark.parametrize(
    ("source", "rendered", "returned"),
    [
        pytest.param(
            "As detailed in [Methods], the ratio was {{results.x}} in zebrafish.",
            "As detailed in Methods, the ratio was ⟦3.84⟧ in zebrafish.",
            "As described in Methods, the ratio was 3.84 in zebrafish.",
            id="header-reference",
        ),
        pytest.param(
            "Values <LLOQ in mg/L and >ULOQ (n = {{results.n}}) were redone.",
            "Values ULOQ (n = ⟦56⟧) were redone.",
            "Values ULOQ only (n = 56) were redone.",
            id="tag-to-pandoc",
        ),
        pytest.param(
            "As per @@key, the ratio was {{results.x}} here.",
            "As per @Key (2019), the ratio was ⟦3.84⟧ here.",
            "As in @Key (2019), the ratio was 3.84 here.",
            id="citation-after-an-at",
        ),
        pytest.param(
            "As per a_@key, the ratio was {{results.x}} here.",
            "As per a_Key (2019), the ratio was ⟦3.84⟧ here.",
            "As in a_Key (2019), the ratio was 3.84 here.",
            id="citation-after-an-underscore",
        ),
    ],
)
def test_an_edited_stretch_the_build_printed_differently_is_refused(
    source: str, rendered: str, returned: str
) -> None:
    """Rebuilt from Word's text, these deleted the link to the heading, the text pandoc read
    as a tag, or the citation. A paragraph with no token was already checked this way; one
    with a token was not, once its extents stopped being found by looking for its prose."""
    assert merged(source, rendered, returned) is None


@pytest.mark.parametrize(
    ("source", "rendered", "returned"),
    [
        pytest.param(
            "It was clear in this cohort. @key reported {{results.x}} here.",
            "It was clear in this cohort. ⟦Key (2019)⟧ reported ⟦3.84⟧ here.",
            "It was clear in the whole cohort.Key (2019) reported 3.84 here.",
            id="full-stop-before-a-key",
        ),
        pytest.param(
            "Both [@a] [@b] found {{results.x}} here.",
            "Both ⟦(A 2019)⟧ ⟦(B 2021)⟧ found ⟦3.84⟧ here.",
            "Both (A 2019)(B 2021) found 3.84 here.",
            id="citations-left-touching",
        ),
        pytest.param(
            "As @a and [@b] found, it was {{results.x}} here.",
            "As ⟦A (2019)⟧ and ⟦(B 2021)⟧ found, it was ⟦3.84⟧ here.",
            "As A (2019) (B 2021) found, it was 3.84 here.",
            id="key-then-bracket-read-as-one",
        ),
        pytest.param(
            "As @a: {{results.x}} was the ratio.",
            "As ⟦A (2019)⟧: ⟦3.84⟧ was the ratio.",
            "As A (2019):3.84 was the ratio.",
            id="key-running-into-a-number",
        ),
        pytest.param(
            "As @a found, it was {{results.x}} here.",
            "As ⟦A (2019)⟧ found, it was ⟦3.84⟧ here.",
            "As A (2019)s found, it was 3.84 here.",
            id="key-running-into-a-word",
        ),
        pytest.param(
            "As @a reported, it was {{results.x}} here.",
            "As ⟦A (2019)⟧ reported, it was ⟦3.84⟧ here.",
            "As A (2019)// reported, it was 3.84 here.",
            id="key-running-into-slashes",
        ),
        pytest.param(
            "As @a reported, it was {{results.x}} here.",
            "As ⟦A (2019)⟧ reported, it was ⟦3.84⟧ here.",
            "As A (2019):/ reported, it was 3.84 here.",
            id="key-running-into-a-colon-and-slash",
        ),
        pytest.param(
            "As @a reported, it was {{results.x}} overall.",
            "As ⟦A (2019)⟧ reported, it was ⟦[pooled]⟧ overall.",
            "As A (2019) [pooled] overall.",
            id="value-read-as-a-locator",
        ),
        pytest.param(
            "As @{10.1000/xyz} reported, it was {{results.x}} overall.",
            "As ⟦X (2019)⟧ reported, it was ⟦[pooled]⟧ overall.",
            "As X (2019) [pooled] overall.",
            id="value-read-as-a-braced-key's-locator",
        ),
        pytest.param(
            "As @a reported, it was {{results.x}} overall.",
            "As ⟦A (2019)⟧ reported, it was ⟦[pooled]⟧ overall.",
            "As A (2019)\t[pooled] overall.",
            id="value-read-as-a-locator-after-a-tab",
        ),
    ],
)
def test_an_edit_that_makes_pandoc_read_a_token_differently_is_refused(
    source: str, rendered: str, returned: str
) -> None:
    """Pandoc reads no citation in `.@key`, reads `[@a][@b]` as a link, `@a [@b]` as one
    citation and `@a:3.84` as the key `a:3.84`. Each edit merged, because the read-back found
    as many tokens as before, and the next build printed a raw key or a garbled citation."""
    assert merged(source, rendered, returned) is None


@pytest.mark.parametrize(
    ("source", "rendered", "returned", "expected"),
    [
        pytest.param(
            "As @a [p. 3] reported, it was {{results.x}} overall.",
            "As ⟦A (2019, 3)⟧ reported, it was ⟦moderate⟧ overall.",
            "As A (2019, 3):moderate overall.",
            "As @a [p. 3]:{{results.x}} overall.",
            id="colon-after-a-key-with-its-locator",
        ),
        pytest.param(
            "As @a [p. 3] reported, it was {{results.x}} overall.",
            "As ⟦A (2019, 3)⟧ reported, it was ⟦[pooled]⟧ overall.",
            "As A (2019, 3) [pooled] overall.",
            "As @a [p. 3] {{results.x}} overall.",
            id="bracketed-value-after-a-key-with-its-locator",
        ),
        pytest.param(
            "As @a reported, it was {{results.x}} overall.",
            "As ⟦A (2019)⟧ reported, it was ⟦[pooled]⟧ overall.",
            "As A (2019)\u00a0[pooled] overall.",
            "As @a\u00a0{{results.x}} overall.",
            id="bracketed-value-after-a-no-break-space",
        ),
    ],
)
def test_an_edit_pandoc_reads_as_word_shows_it_merges(
    source: str, rendered: str, returned: str, expected: str
) -> None:
    """The checks above were broader than pandoc, and refused these. A key that has its
    locator ends at the `]`, so nothing after it reads on into the key, and a second bracket
    is no locator: pandoc takes one. Nor is a bracket after a no-break space: pandoc reads a
    locator only after spaces, a tab or one line break."""
    assert merged(source, rendered, returned) == expected


def test_part_of_a_citation_ending_a_paragraph_deleted_is_a_changed_citation() -> None:
    """Cut at "al." by the guessed extents, the citation lost " 2020)" and the rebuild equalled
    the source, so import reported nothing at all."""
    source = "Prior work agreed [@smith2020]."
    plain, spans = unmark("Prior work agreed ⟦(Smith et al. 2020)⟧.")
    aligned = align(source, plain, "Prior work agreed (Smith et al..", spans)
    assert aligned.rebuilt is None
    assert aligned.changed == (("(Smith et al. 2020)", "[@smith2020]"),)


#: Prose that is also inside a token beside it. The extents were once guessed by looking for
#: each stretch of the source's prose, stripped, in the rendered text, where it was first
#: found: the "-" of " - " as the first date's own hyphen, "." as the one after "al", "and"
#: as the one inside the citation. Every edit here was refused on that guess, and each one
#: merges. Pandoc's citeproc prints a plain space after "al."; the U+00A0 case stands for a
#: citation style that prints a no-break space there, which Word's text keeps.
INSIDE_A_TOKEN = [
    pytest.param(
        "The study ran {{results.start}} - {{results.end}} in total.",
        "The study ran ⟦2015-01-01⟧ - ⟦2024-12-31⟧ in total.",
        "The study covered 2015-01-01 - 2024-12-31 in total.",
        "The study covered {{results.start}} - {{results.end}} in total.",
        id="hyphen-in-a-date",
    ),
    pytest.param(
        "The study ran {{results.start}} - {{results.end}} in total.",
        "The study ran ⟦2015-01-01⟧ - ⟦2024-12-31⟧ in total.",
        "The study ran 2015-01-01 to 2024-12-31 in total.",
        "The study ran {{results.start}} to {{results.end}} in total.",
        id="the-hyphen-between-them-edited",
    ),
    pytest.param(
        "Rates of {{results.ci}} - {{results.n}} overall.",
        "Rates of ⟦(1.2-3.4)⟧ - ⟦3.84⟧ overall.",
        "Rates of (1.2-3.4) - 3.84 overall today.",
        "Rates of {{results.ci}} - {{results.n}} overall today.",
        id="hyphen-in-an-interval",
    ),
    pytest.param(
        "Risk rose, as reported [@smith2020].",
        "Risk rose, as reported ⟦(Smith et al. 2020)⟧.",
        "Risk increased, as reported (Smith et al. 2020).",
        "Risk increased, as reported [@smith2020].",
        id="full-stop-in-a-citation",
    ),
    pytest.param(
        "Risk rose, as reported [@smith2020].",
        "Risk rose, as reported ⟦(Smith et al.\u00a02020)⟧.",
        "Risk increased, as reported (Smith et al.\u00a02020).",
        "Risk increased, as reported [@smith2020].",
        id="full-stop-in-a-citation-no-break-space",
    ),
    pytest.param(
        "Risk rose in two cohorts [@lee2021] and {{results.x}} overall.",
        "Risk rose in two cohorts ⟦(Lee, Park, and Kim 2021)⟧ and ⟦3.84⟧ overall.",
        "Risk rose in two cohorts (Lee, Park, and Kim 2021) & 3.84 overall.",
        "Risk rose in two cohorts [@lee2021] & {{results.x}} overall.",
        id="and-beside-a-citation-edited",
    ),
]

#: Edits to a token whose guessed edges were wrong, each named whole.
INSIDE_CHANGED = [
    pytest.param(
        "Risk rose in two cohorts [@lee2021] and {{results.x}} overall.",
        "Risk rose in two cohorts ⟦(Lee, Park, and Kim 2021)⟧ and ⟦3.84⟧ overall.",
        "Risk rose in two cohorts (Lee, Park, & Kim 2021) and 3.84 overall.",
        (("(Lee, Park, and Kim 2021)", "[@lee2021]"),),
        id="and-in-a-citation-edited",
    ),
    pytest.param(
        "The study ran {{results.start}} - {{results.end}} in total.",
        "The study ran ⟦2015-01-01⟧ - ⟦2024-12-31⟧ in total.",
        "The study ran 2015-01-01 - 2024-12-30 in total.",
        (("2024-12-31", "{{results.end}}"),),
        id="a-date-changed",
    ),
]

#: What the build fills each binding in with.
INSIDE_VALUES = {
    "results.start": "2015-01-01",
    "results.end": "2024-12-31",
    "results.ci": "(1.2-3.4)",
    "results.n": "3.84",
    "results.x": "3.84",
}


@pytest.mark.parametrize(("source", "marked", "returned", "expected"), INSIDE_A_TOKEN)
def test_prose_found_inside_a_token_leaves_its_edges_alone(
    source: str, marked: str, returned: str, expected: str
) -> None:
    """Guessed, the first date ended at "2015" and the second began at "01-01", the interval
    ended at "(1.2", the citation at "al", and "(Lee, Park," was the whole citation. Each
    edit was refused, as a value that changed or a rebuild that did not read as typed."""
    assert merged(source, marked, returned) == expected


@pytest.mark.parametrize(("source", "marked", "returned", "changed"), INSIDE_CHANGED)
def test_a_changed_token_is_named_whole(
    source: str, marked: str, returned: str, changed: tuple
) -> None:
    """Guessed, the citation ended at "Park," and the "&" typed inside it merged as prose:
    `[@lee2021] & {{results.x}}`, which drops the co-author's edit to the citation and prints
    an "&" where they left "and". A changed date was named by what lay between the guessed
    edges: "'01-01 - 2024-12-31' comes from results.end"."""
    plain, spans = unmark(marked)
    aligned = align(source, plain, returned, spans)
    assert aligned.rebuilt is None
    assert aligned.changed == changed


#: Just enough of a citation style to print the citations above as they are shown. The
#: Chicago style pandoc 3.9 ships puts "et al." after the first of three authors, so "and"
#: is not in it.
INSIDE_CSL = """<?xml version="1.0" encoding="utf-8"?>
<style xmlns="http://purl.org/net/xbiblio/csl" class="in-text" version="1.0">
  <info><title>Test</title><id>test</id><updated>2026-01-01T00:00:00+00:00</updated></info>
  <citation et-al-min="4" et-al-use-first="1">
    <layout prefix="(" suffix=")" delimiter="; ">
      <group delimiter=" ">
        <names variable="author">
          <name form="short" and="text" delimiter=", " delimiter-precedes-last="always"/>
        </names>
        <date variable="issued"><date-part name="year"/></date>
      </group>
    </layout>
  </citation>
</style>
"""
INSIDE_REFERENCES = [
    {
        "id": "smith2020",
        "type": "article-journal",
        "author": [{"family": name} for name in ("Smith", "Brown", "Green", "White")],
        "issued": {"date-parts": [[2020]]},
    },
    {
        "id": "lee2021",
        "type": "article-journal",
        "author": [{"family": name} for name in ("Lee", "Park", "Kim")],
        "issued": {"date-parts": [[2021]]},
    },
]


def cited_build(markdown: str, folder: Path) -> list:
    """`markdown` built with its citations rendered, and read back as import reads Word."""
    import json
    import subprocess

    from manuscript_guard.roundtrip import read_blocks

    folder.mkdir(parents=True, exist_ok=True)
    style, references = folder / "style.csl", folder / "references.json"
    style.write_text(INSIDE_CSL, encoding="utf-8")
    references.write_text(json.dumps(INSIDE_REFERENCES), encoding="utf-8")
    path, document = folder / "a.md", folder / "a.docx"
    path.write_text(markdown, encoding="utf-8")
    subprocess.run(
        ["pandoc", str(path), "--citeproc", f"--bibliography={references}", f"--csl={style}",
         "-o", str(document)],
        check=True,
    )
    return [block for block in read_blocks(document) if block.names]


@pytest.fixture(scope="module")
def inside_built(tmp_path_factory: pytest.TempPathFactory) -> dict:
    """Each source above built as import builds it, once plain and once with every token
    bookmarked, and the paragraph as the marked build reads it. Marking must change nothing
    a co-author sees, or the extents describe text that was never sent."""
    from manuscript_guard.roundtrip import tag
    from manuscript_guard.text.placeholders import substitute

    cases = INSIDE_A_TOKEN + INSIDE_CHANGED
    sources = list(dict.fromkeys(case.values[0] for case in cases))
    text = "\n\n".join(sources) + "\n"
    folder = tmp_path_factory.mktemp("inside")
    plain = cited_build(substitute(tag(text, "main.md"), INSIDE_VALUES), folder / "plain")
    marked = cited_build(
        substitute(tag(text, "main.md", mark=True), INSIDE_VALUES), folder / "marked"
    )
    assert len(plain) == len(marked) == len(sources)
    for sent, block in zip(plain, marked, strict=True):
        assert sent.names == block.names
        assert sent.text == block.text, "marking changed the text"
    return dict(zip(sources, marked, strict=True))


@needs_pandoc
@pytest.mark.parametrize(
    ("source", "marked", "returned", "expected"),
    [case for case in INSIDE_A_TOKEN if "no-break" not in case.id],
)
def test_prose_found_inside_a_token_merges_from_a_marked_build(
    source: str,
    marked: str,
    returned: str,
    expected: str,
    inside_built: dict,
    tmp_path: Path,
) -> None:
    """End to end: the extents are the marked build's, not written out by hand, and the
    merge, built again, prints what the co-author typed. The no-break-space case is not
    here: citeproc prints a plain space after "al." in a citation."""
    from manuscript_guard.text.placeholders import substitute

    block = inside_built[source]
    assert (block.text, list(block.tokens)) == unmark(marked)
    out = realign(source, block.text, returned, block.tokens)
    assert out == expected
    rebuilt = cited_build(f"[]{{#mg-p-x-0}}{substitute(out, INSIDE_VALUES)}\n", tmp_path)
    assert [paragraph.text for paragraph in rebuilt] == [returned]


@needs_pandoc
@pytest.mark.parametrize(("source", "marked", "returned", "changed"), INSIDE_CHANGED)
def test_a_changed_token_is_named_whole_from_a_marked_build(
    source: str, marked: str, returned: str, changed: tuple, inside_built: dict
) -> None:
    block = inside_built[source]
    assert (block.text, list(block.tokens)) == unmark(marked)
    aligned = align(source, block.text, returned, block.tokens)
    assert aligned.rebuilt is None
    assert aligned.changed == changed


@pytest.mark.parametrize(
    ("paragraph", "expected"),
    [
        pytest.param(
            "As @key[p. 3] found, it was {{results.x}}.",
            ["@key[p. 3]", "{{results.x}}"],
            id="locator-without-a-space",
        ),
        pytest.param(
            "As @key [the protocol](https://example.org) says, it was {{results.x}}.",
            ["@key", "{{results.x}}"],
            id="link-after-a-key",
        ),
        pytest.param(
            "See [@key](https://example.org) and [@key]{.smallcaps}: {{results.x}}.",
            ["{{results.x}}"],
            id="link-and-span-around-a-key",
        ),
        pytest.param(
            "See [the thread](https://mastodon.social/@someone); it was {{results.x}}.",
            ["{{results.x}}"],
            id="at-sign-in-a-link-address",
        ),
        pytest.param(
            "As @key::a found, it was {{results.x}}.",
            ["@key", "{{results.x}}"],
            id="doubled-punctuation-ends-a-key",
        ),
    ],
)
def test_links_and_keys_are_read_as_pandoc_reads_them(
    paragraph: str, expected: list[str]
) -> None:
    """Each was a token pandoc did not read as one, or not all of one, so marking changed
    the build and the paragraph could never take a rewording."""
    assert segments(paragraph)[1] == expected


def test_a_rewording_beside_code_holding_an_at_sign_merges() -> None:
    source = "Run `fit(@cohort)` first; the ratio was {{results.x}} in zebrafish."
    out = merged(
        source,
        "Run fit(@cohort) first; the ratio was ⟦3.84⟧ in zebrafish.",
        "Run fit(@cohort) first; the ratio was 3.84 in all zebrafish.",
    )
    assert out == source.replace("in zebrafish", "in all zebrafish")


def test_a_citation_with_a_key_starting_with_a_digit_survives_a_rewording() -> None:
    source = "Rates rose [@2019who] in all regions."
    out = merged(source, "Rates rose ⟦(WHO 2019)⟧ in all regions.",
                 "Rates climbed (WHO 2019) in all regions.")
    assert out == "Rates climbed [@2019who] in all regions."


def test_a_citation_nothing_protected_refuses_the_paragraph() -> None:
    """Whatever the token patterns miss, a key left in the prose must not be merged over:
    Word's text has the citation's rendering, not the key."""

    aligned = align(
        "Quoted [@key, p. 3 and more.",
        "Quoted [Key (2019), p. 3 and more.",
        "Quoted [Key (2019), p. 3 and then more.",
        [],
    )
    assert aligned.rebuilt is None


def test_tokens_are_marked_without_adding_brackets() -> None:
    """Wrapped in `[...]{#id}`, a token next to an unbalanced bracket let pandoc pair the
    brackets differently: the text read the same, the extent lost its first character, and
    a rewording wrote the `[` twice."""
    from manuscript_guard.roundtrip import tag

    marked = tag("Scores in [low, high) and {{results.a}} [@key].\n", "main.md", mark=True)
    assert "[[" not in marked and "]{#mg-t-" not in marked
    assert marked.count("{=openxml}") == 4, "a start and an end for each of two tokens"


@pytest.mark.parametrize(
    ("source", "rendered", "returned"),
    [
        ("The value [{{results.x}}]{.smallcaps} here.", "The value ⟦3⟧ here.",
         "The new value 3 here."),
        ("It was ~~{{results.x}}~~ gone.", "It was ⟦3⟧ gone.", "It was 3 now gone."),
        ("Per m^{{results.x}}^ units.", "Per m⟦3⟧ units.", "Per m3 square units."),
        ("Per m<sup>{{results.x}}</sup> units.", "Per m⟦3⟧ units.", "Per m3 square units."),
        ("It was **{{results.x}}** high.", "It was ⟦3⟧ high.", "It was 3 very high."),
    ],
    ids=["span", "strikeout", "superscript", "html", "strong"],
)
def test_formatting_that_wraps_a_token_is_not_left_half_open(
    source: str, rendered: str, returned: str
) -> None:
    """An edited segment is taken from Word without its markdown, and the untouched segment
    on the other side of the token kept its delimiter: `The new value {{x}}]{.smallcaps}`."""
    from manuscript_guard.merge import why

    plain, spans = unmark(rendered)
    aligned = align(source, plain, returned, spans)
    assert aligned.rebuilt is None
    assert aligned.markup or aligned.misread, why(aligned)


@pytest.mark.parametrize(
    ("source", "rendered", "returned"),
    [
        (
            "Significant values are marked * in Table 2; the ratio was *{{results.x}}* overall.",
            "Significant values are marked * in Table 2; the ratio was ⟦3⟧ overall.",
            "Significant results are marked * in Table 2; the ratio was 3 overall.",
        ),
        (
            "Of 2 * 3 cells, *{{results.x}}* were empty.",
            "Of 2 * 3 cells, ⟦3⟧ were empty.",
            "Of the 2 * 3 cells, 3 were empty.",
        ),
    ],
    ids=["marked-with-a-star", "times"],
)
def test_a_literal_marker_does_not_shift_the_pairs_after_it(
    source: str, rendered: str, returned: str
) -> None:
    """Markers were paired in order, so a literal `*` earlier in the paragraph paired with
    the italics' opening one, and `*{{x}}*` merged as `{{x}}* overall`."""
    assert merged(source, rendered, returned) is None


# ------------------------------------------ what Word's text cannot carry back to the source


def test_an_inline_comment_and_footnote_are_not_merged_away() -> None:
    """The reported case. Neither reaches the paragraph's `w:t` text, so rebuilding the
    paragraph from what came back deleted the comment, and nothing said so."""
    from manuscript_guard.merge import why

    source = "Text <!-- keep me --> with a note^[the footnote] here."
    aligned = align(source, "Text with a note here.", "Text with a note there.")
    assert aligned.rebuilt is None
    assert aligned.markup == ("an HTML comment", "a footnote")
    assert "an HTML comment and a footnote" in why(aligned)[0]
    assert "lose them" in why(aligned)[0]


# (source, what its paragraph shows in Word) - each rendered form was read off pandoc's
# output for that source, not assumed.
UNCARRIED = [
    pytest.param("Text <!-- keep me --> here.", "Text here.", "an HTML comment", id="comment"),
    pytest.param("Text with a ref[^1] here.", "Text with a ref here.", "a footnote", id="note-ref"),
    # Known gaps, "Import calls a tracer's bracket a footnote."
    pytest.param("All had [^18^F]FDG here.", "All had [18F]FDG here.", "a footnote", id="tracer"),
    pytest.param(
        'Text <span class="x">inside</span> here.', "Text inside here.", "inline HTML", id="html"
    ),
    pytest.param(r"Raw \ref{fig} here.", "Raw here.", "raw TeX", id="raw-tex"),
    pytest.param("Raw `<b>x</b>`{=html} here.", "Raw here.", "a raw inline", id="raw-attribute"),
    pytest.param(
        "Text [small]{.smallcaps} here.", "Text small here.", "a span with attributes", id="span"
    ),
    pytest.param("See <https://x.org> here.", "See https://x.org here.", "a link", id="autolink"),
    pytest.param("Math $x^2$ here.", "Math here.", "an equation", id="math"),
    pytest.param("Units of 10^9^/L here.", "Units of 109/L here.", "a superscript", id="sup"),
    pytest.param("Water is H~2~O here.", "Water is H2O here.", "a subscript", id="sub"),
    pytest.param("An ![a plot](plot.png) here.", "An here.", "an image", id="image"),
    pytest.param("Text ~~gone~~ here.", "Text gone here.", "struck-through text", id="struck"),
]


@pytest.mark.parametrize(("source", "rendered", "named"), UNCARRIED)
def test_markup_word_text_cannot_carry_refuses_a_rewording(
    source: str, rendered: str, named: str
) -> None:
    """Each reaches Word as something other than its source: nothing at all, or its words
    without the address, the attributes, or the raised 9 that makes 10^9 not 109."""

    aligned = align(source, rendered, rendered.replace("here", "there"))
    assert aligned.rebuilt is None
    assert aligned.markup == (named,)


TYPESET_IN_CODE = "code with `--`, `...` or a quote in it"


@pytest.mark.parametrize(
    ("source", "rendered", "returned"),
    [
        pytest.param(
            "Run it with `--offline` and the ratio was {{results.x}} overall.",
            "Run it with --offline and the ratio was ⟦3.84⟧ overall.",
            "Start it with --offline and the ratio was 3.84 overall.",
            id="dashes-beside-a-binding",
        ),
        pytest.param(
            "A comment is opened with `<!--` in the source files.",
            "A comment is opened with <!-- in the source files.",
            "A comment is started with <!-- in the source files.",
            id="comment-marker",
        ),
        pytest.param(
            'Quote it as `"exact"` in the query.',
            'Quote it as "exact" in the query.',
            'Write it as "exact" in the query.',
            id="quotes",
        ),
        pytest.param(
            "Then `wait...` returns {{results.x}} values.",
            "Then wait... returns ⟦3.84⟧ values.",
            "Then wait... gives 3.84 values.",
            id="dots",
        ),
        pytest.param(
            "The flag ``it's`` is {{results.x}} long.",
            "The flag it's is ⟦3.84⟧ long.",
            "A flag it's is 3.84 long.",
            id="apostrophe-in-double-ticks",
        ),
    ],
)
def test_code_pandoc_would_typeset_as_prose_refuses_a_rewording(
    source: str, rendered: str, returned: str
) -> None:
    """Rebuilt from Word's text, code comes back as prose, and pandoc typesets what code
    kept literal: `--offline` printed as "–offline", `<!--` as "<!–", `"exact"` with curly
    quotes. The rewording is refused and the code named, as other markup Word's text cannot
    carry is."""
    aligned = merged_alignment(source, rendered, returned)
    assert aligned.rebuilt is None
    assert aligned.markup == (TYPESET_IN_CODE,)


def test_code_nothing_would_typeset_still_merges_as_text() -> None:
    """Code an edit changes is written as Word's text, which prints the same without its
    formatting; code beside an edit is kept."""
    source = "Fitted with `lme4` in R, the ratio was {{results.x}} overall."
    rendered = "Fitted with lme4 in R, the ratio was ⟦3.84⟧ overall."
    out = merged(source, rendered, "Fitted using lme4 in R, the ratio was 3.84 overall.")
    assert out == "Fitted using `lme4` in R, the ratio was {{results.x}} overall."
    out = merged(source, rendered, "Fitted with nlme in R, the ratio was 3.84 overall.")
    assert out == "Fitted with nlme in R, the ratio was {{results.x}} overall."


@pytest.mark.parametrize(
    ("source", "rendered", "returned", "expected"),
    [
        pytest.param(
            "Run it with `--offline` and the ratio was {{results.x}} overall.",
            "Run it with --offline and the ratio was ⟦3.84⟧ overall.",
            "Run it and the ratio was 3.84 overall.",
            "Run it and the ratio was {{results.x}} overall.",
            id="beside-a-binding",
        ),
        pytest.param(
            "A comment is opened with `<!--` in the source files.",
            "A comment is opened with <!-- in the source files.",
            "A comment is opened in the source files.",
            "A comment is opened in the source files.",
            id="plain-paragraph",
        ),
    ],
)
def test_code_the_edit_deleted_does_not_refuse_it(
    source: str, rendered: str, returned: str, expected: str
) -> None:
    """With the code gone from Word's text, nothing is left for pandoc to typeset, and the
    refusal named code that Word no longer showed."""
    assert merged(source, rendered, returned) == expected


def test_code_in_a_stretch_left_alone_is_kept() -> None:
    source = "Run it with `--offline`: the ratio was {{results.x}} overall."
    out = merged(
        source,
        "Run it with --offline: the ratio was ⟦3.84⟧ overall.",
        "Run it with --offline: the ratio was 3.84 in all.",
    )
    assert out == "Run it with `--offline`: the ratio was {{results.x}} in all."


@pytest.mark.parametrize(("source", "rendered", "named"), UNCARRIED)
def test_markup_in_an_unedited_paragraph_is_left_alone(
    source: str, rendered: str, named: str
) -> None:
    assert realign(source, rendered, rendered) == source


def test_markup_in_an_untouched_stretch_survives_the_merge() -> None:
    """The refusal is per stretch of prose, not per paragraph: a footnote before a binding
    stays where it was when the co-author reworded only the text after it."""
    source = "Readers^[an aside] saw {{results.x}} and more words."
    rendered = "Readers saw 3.84 and more words."
    out = realign(source, rendered, "Readers saw 3.84 and many more words.")
    assert out == "Readers^[an aside] saw {{results.x}} and many more words."


def test_markup_in_the_edited_stretch_refuses_the_merge() -> None:

    source = "Readers^[an aside] saw {{results.x}} and more words."
    rendered = "Readers saw 3.84 and more words."
    aligned = align(source, rendered, "Most readers saw 3.84 and more words.")
    assert aligned.rebuilt is None
    assert aligned.markup == ("a footnote",)


def test_a_binding_inside_a_footnote_belongs_to_the_footnote() -> None:
    """It renders into footnotes.xml, not into the paragraph, so it cannot be aligned as one
    of the paragraph's own tokens - and a comment's binding is never rendered at all."""
    prose, protected = segments("a^[n = {{results.n}}] b {{results.x}} c <!-- {{results.y}} -->")
    assert protected == ["{{results.x}}"]
    assert prose[0] == "a^[n = {{results.n}}] b "


def test_a_binding_inside_inline_code_is_still_a_binding() -> None:
    """Code shows its text, so a binding in it renders into the paragraph like any other."""
    _prose, protected = segments("Run with version `{{results.version}}` today.")
    assert protected == ["{{results.version}}"]


@pytest.mark.parametrize(
    ("source", "rendered", "returned"),
    [
        pytest.param(
            "The **ratio {{results.x}} was** high.",
            "The ratio 3.84 was high.",
            "The ratio 3.84 was very high.",
            id="bold",
        ),
        pytest.param(
            "Run with version `{{results.v}}` today.",
            "Run with version 4.4.1 today.",
            "Run with version 4.4.1 again today.",
            id="code",
        ),
    ],
)
def test_formatting_around_a_binding_is_not_cut_in_half(
    source: str, rendered: str, returned: str
) -> None:
    """The prose either side of a binding each holds one delimiter. Rebuilding the edited
    side from Word's text dropped its delimiter and kept the other: `**ratio {{results.x}}
    was very high.`, and the document printed the asterisks."""

    aligned = align(source, rendered, returned)
    assert aligned.rebuilt is None
    assert aligned.markup == ("one end of an emphasis or code span",)


def test_bold_around_two_bindings_is_not_stretched_over_the_words_between() -> None:
    """The stretch between holds a closing and an opening delimiter, so counting them found
    an even number and let it merge: `**{{results.x}} versus {{results.y}}**`, the co-author's
    word now bold and the author's two bold values one span."""

    source = "The **{{results.x}}** and **{{results.y}}** values differ."
    aligned = align(
        source, "The 3.84 and 7.02 values differ.", "The 3.84 versus 7.02 values differ."
    )
    assert aligned.rebuilt is None
    assert aligned.markup == ("one end of an emphasis or code span",)


@pytest.mark.parametrize(
    ("source", "rendered", "returned", "expected"),
    [
        (
            "The effect was 95% CI [{{results.a}}, {{results.b}}], a strong signal.",
            "The effect was 95% CI [⟦1⟧, ⟦2⟧], a strong signal.",
            "The effect was 95% CI [1, 2], a very strong signal.",
            "The effect was 95% CI [{{results.a}}, {{results.b}}], a very strong signal.",
        ),
        (
            "About ~{{results.a}} reports and ~200 controls.",
            "About ~⟦3⟧ reports and ~200 controls.",
            "About ~3 reports and ~200 matched controls.",
            "About ~{{results.a}} reports and ~200 matched controls.",
        ),
    ],
    ids=["interval", "approximately"],
)
def test_literal_brackets_and_tildes_are_not_formatting(
    source: str, rendered: str, returned: str, expected: str
) -> None:
    """An APA interval and an approximate value were refused as formatting that wraps a
    number. Brackets are markup only when a span or a link follows them."""
    assert merged(source, rendered, returned) == expected


def test_quotes_from_word_are_straightened_for_pandoc_to_curl() -> None:
    """Word's closing `’` beside the source's opening `'` made pandoc read the opening one
    as an apostrophe: `’a ratio of 3.84’`."""
    source = "The agency called it 'a ratio of {{results.x}}' in its review."
    out = merged(
        source,
        "The agency called it ‘a ratio of ⟦3⟧’ in its review.",
        "The agency called it ‘a ratio of 3’ in its last review.",
    )
    assert out == "The agency called it 'a ratio of {{results.x}}' in its last review."


def test_an_elision_opens_no_quotation() -> None:
    """Pandoc printed `'Tis` as ’Tis, so nothing was open; straightening the co-author's
    "keepers’" made pandoc pair the two, and print ‘Tis."""
    source = "'Tis true that {{results.x}} keepers agreed."
    out = merged(
        source,
        "’Tis true that ⟦3⟧ keepers agreed.",
        "’Tis true that 3 keepers’ union agreed.",
    )
    assert out == "'Tis true that {{results.x}} keepers’ union agreed."


def test_a_quote_opened_right_before_a_token_is_closed_straight_too() -> None:
    source = "The agency called it '{{results.x}} to one' in its review."
    out = merged(
        source,
        "The agency called it ‘⟦3⟧ to one’ in its review.",
        "The agency called it ‘3 to one’ in its last review.",
    )
    assert out == "The agency called it '{{results.x}} to one' in its last review."


@pytest.mark.parametrize(
    ("source", "rendered", "returned"),
    [
        pytest.param(
            "Das Amt nannte es „ein Signal“ in {{results.n}} Fällen.",
            "Das Amt nannte es „ein Signal“ in ⟦12⟧ Fällen.",
            "Das Amt nannte es „ein klares Signal“ in 12 Fällen.",
            id="german",
        ),
        pytest.param(
            "Rates of {{results.x}} rose in the 1990s.",
            "Rates of ⟦3⟧ rose in the 1990s.",
            "Rates of 3 rose in the ’90s, rock ’n’ roll aside.",
            id="apostrophes",
        ),
        pytest.param(
            "Das Amt nannte es ein Signal.",
            "Das Amt nannte es ein Signal.",
            "Das Amt nannte es „ein Signal“ im ’90er-Stil.",
            id="german-plain",
        ),
    ],
)
def test_quotes_from_word_are_kept_as_word_shows_them(
    source: str, rendered: str, returned: str
) -> None:
    """Straightening every quote from Word, for pandoc to curl again, turned „ein Signal“
    into “ein Signal” and the ’90s into ‘90s: pandoc curls a straight quote the English
    way, and reads one before a word as opening a quotation."""
    plain = returned.replace("12", "{{results.n}}").replace("3 rose", "{{results.x}} rose")
    assert merged(source, rendered, returned) == plain


@pytest.mark.parametrize(
    ("source", "rendered", "returned", "expected"),
    [
        pytest.param(
            "Rates of {{results.x}} rose among 'em, as the agency's 'review' said.",
            "Rates of ⟦3.84⟧ rose among ‘em, as the agency’s ’review’ said.",
            "Rates of 3.84 rose among ’em, as the agency’s ‘review’ said.",
            "Rates of {{results.x}} rose among ’em, as the agency’s ‘review’ said.",
            id="turned-the-right-way-round",
        ),
    ],
)
def test_a_correction_to_quotes_alone_is_an_edit(
    source: str, rendered: str, returned: str, expected: str
) -> None:
    """Stretches compared quotes as quotes, so a co-author turning ‘em the right way round
    left a stretch that read as untouched: the source was kept, and import said nothing had
    come back. Word does not change a character nobody typed, so any difference is an edit."""
    assert merged(source, rendered, returned) == expected


def test_only_the_quote_closing_a_kept_straight_one_is_straightened() -> None:
    """The apostrophe of "patients'" opens nothing, so the ’90s after it stays as typed."""
    source = "The patients' {{results.n}} visits rose."
    out = merged(
        source,
        "The patients’ ⟦12⟧ visits rose.",
        "The patients’ 12 visits rose, the ’90s aside.",
    )
    assert out == "The patients' {{results.n}} visits rose, the ’90s aside."


def test_formatting_that_wraps_a_token_is_kept_when_that_side_is_untouched() -> None:
    source = "It was **{{results.x}}** high, and {{results.y}} was low."
    out = merged(
        source, "It was ⟦3⟧ high, and ⟦4⟧ was low.", "It was 3 high, and 4 was very low."
    )
    assert out == "It was **{{results.x}}** high, and {{results.y}} was very low."


@needs_pandoc
def test_prose_before_a_stray_bracket_and_a_citation_merges_once(
    project: Path, tmp_path: Path
) -> None:
    """End to end, as the review ran it: the edit before "[low, high)" merged as
    `All scores in [[low, high) ...`."""
    from manuscript_guard.cli import main

    source = project / "manuscript" / "main.md"
    added = (
        "Scores in [low, high) were rescaled as in [@fictionalClassSignal2019], giving "
        "{{results.ror.point}}."
    )
    source.write_text(
        source.read_text(encoding="utf-8") + "\n\n# Scales\n\n" + added + "\n", encoding="utf-8"
    )
    document = built(project)
    returned = rewrite(
        document,
        tmp_path / "bracket.docx",
        lambda xml: xml.replace("Scores in [low", "All scores in [low", 1),
    )
    assert main(["import", str(returned), str(project), "--apply"]) == 0
    after = source.read_text(encoding="utf-8")
    printed = after.replace("\\[", "[")  # Word's text is written back escaped
    assert printed.count("All scores in [low, high) were rescaled") == 1
    assert "[[" not in printed and closed(after)


def test_inline_maths_wrapped_across_a_line_is_refused() -> None:
    """pandoc reads `$p <\\n0.05$` as one equation, which Word holds as OMML, not text."""

    aligned = align("We required $p <\n0.05$ throughout.", "We required throughout.",
                    "We always required throughout.", [])
    assert aligned.rebuilt is None and aligned.markup


def test_a_private_use_character_survives_being_read(tmp_path: Path) -> None:
    """The token markers were U+E000 and U+E001 inside the text, so a genuine one - pasted
    from a PDF, say - vanished from every document read."""
    from manuscript_guard.docxtext import blocks as read

    document = tmp_path / "glyph.docx"
    body = (
        '<w:p><w:bookmarkStart w:id="1" w:name="mg-p-main-1"/><w:bookmarkEnd w:id="1"/>'
        "<w:r><w:t>Glyph x here.</w:t></w:r></w:p>"
    )
    with zipfile.ZipFile(document, "w") as archive:
        archive.writestr(
            "word/document.xml",
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/'
            f'main"><w:body>{body}</w:body></w:document>',
        )
    assert read(document)[0].text == "Glyph x here."


def test_an_email_address_is_not_a_citation() -> None:
    prose, protected = segments("Write to data@example.org for access.")
    assert protected == []


@pytest.mark.parametrize(
    ("source", "rendered", "returned", "expected"),
    [
        pytest.param(
            r"Values \<LLOQ and \>ULOQ (n = {{results.n}}) were excluded.",
            "Values <LLOQ and >ULOQ (n = 56) were excluded.",
            "Concentrations <LLOQ and >ULOQ (n = 56) were excluded.",
            r"Concentrations \<LLOQ and \>ULOQ (n = {{results.n}}) were excluded.",
            id="escape",
        ),
        pytest.param(
            "Values &lt;LLOQ and &gt;ULOQ (n = {{results.n}}) were excluded.",
            "Values <LLOQ and >ULOQ (n = 56) were excluded.",
            "Concentrations <LLOQ and >ULOQ (n = 56) were excluded.",
            # Words the co-author left alone keep the source's way of writing them.
            "Concentrations &lt;LLOQ and &gt;ULOQ (n = {{results.n}}) were excluded.",
            id="entity",
        ),
        pytest.param(
            r"Carriers of CYP2D6\*4 and CYP2D6\*10 were poor metabolisers.",
            "Carriers of CYP2D6*4 and CYP2D6*10 were poor metabolisers.",
            "Carriers of CYP2D6*4 and CYP2D6*10 were slow metabolisers.",
            r"Carriers of CYP2D6\*4 and CYP2D6\*10 were slow metabolisers.",
            id="genotype",
        ),
        pytest.param(
            r"The adjusted HR\* {{results.x}} was lower.",
            "The adjusted HR* 3.84 was lower.",
            "An adjusted HR* 3.84 was lower.",
            r"An adjusted HR\* {{results.x}} was lower.",
            id="escape-beside-a-binding",
        ),
        pytest.param(
            "The HR {{results.x}}* was lower.",
            "The HR 3.84* was lower.",
            "The HR 3.84* was higher.",
            "The HR {{results.x}}* was higher.",
            id="asterisk-after-a-binding",
        ),
        pytest.param(
            r"The \"real-world\" data (95% CI \[1.2-3.4\]; p\<0.05) cost US\$5.",
            "The “real-world” data (95% CI [1.2-3.4]; p<0.05) cost US$5.",
            "The “real-world” data (95% CI [1.2-3.4]; p<0.05) cost only US$5.",
            r"The \"real-world\" data (95% CI \[1.2-3.4\]; p\<0.05) cost only US\$5.",
            id="converted-from-word",
        ),
    ],
)
def test_what_word_shows_unescaped_goes_back_reading_the_same(
    source: str, rendered: str, returned: str, expected: str
) -> None:
    """Word shows `\\<LLOQ` as "<LLOQ", and written back bare that is an HTML tag: the
    document printed "Concentrations ULOQ". `CYP2D6\\*4` came back as the start of italics.
    Refusing every escape instead refused most of a paper converted from Word by pandoc,
    which escapes as a habit. So Word's text is escaped where Markdown would read it as
    markup, and only there."""
    assert realign(source, rendered, returned) == expected


def test_a_line_break_word_reads_back_as_a_space_is_refused() -> None:
    """A line break reaches Word's text as a space, so nothing in it says a line was broken."""
    aligned = align(
        "Line one  \nline two here.", "Line one line two here.", "Line one line two there."
    )
    assert aligned.rebuilt is None
    assert aligned.markup == ("a line break",)


NO_BREAK = [
    pytest.param(
        "The dose was 5\u00a0mg/kg in all.",
        "The dose was 5\u00a0mg/kg in all.",
        "The dose was 5\u00a0mg/kg in most.",
        "The dose was 5\u00a0mg/kg in most.",
        id="no-break-space",
    ),
    pytest.param(
        "Le seuil\u202f: 5\u202fmg, «\u00a0au plus\u00a0».",
        "Le seuil\u202f: 5\u202fmg, «\u00a0au plus\u00a0».",
        "Le seuil\u202f: 5\u202fmg, «\u00a0au maximum\u00a0».",
        "Le seuil\u202f: 5\u202fmg, «\u00a0au maximum\u00a0».",
        id="french",
    ),
    pytest.param(
        "The ratio was {{results.x}}\u00a0% in all.",
        "The ratio was 3.84\u00a0% in all.",
        "The ratio was 3.84\u00a0% in most.",
        "The ratio was {{results.x}}\u00a0% in most.",
        id="after-a-binding",
    ),
    pytest.param(
        "At p\u00a0=\u00a0{{results.x}} it held.",
        "At p\u00a0=\u00a03.84 it held.",
        "Where p\u00a0=\u00a03.84 it held.",
        "Where p\u00a0=\u00a0{{results.x}} it held.",
        id="before-a-binding",
    ),
    pytest.param(
        r"The dose was 5\ mg in all.",
        "The dose was 5\u00a0mg in all.",
        "The dose was 5\u00a0mg in most.",
        # Away from the edit, the source's own way of writing it is kept.
        r"The dose was 5\ mg in most.",
        id="escaped-space",
    ),
    pytest.param(
        "The dose was 5&nbsp;mg in all.",
        "The dose was 5\u00a0mg in all.",
        "The dose was 5\u00a0mg in most.",
        "The dose was 5&nbsp;mg in most.",
        id="entity",
    ),
    pytest.param(
        "Le mot : clair.", "Le mot : clair.", "Le mot\u00a0: clair.", "Le mot\u00a0: clair.",
        id="typed-in-word",
    ),
    pytest.param(
        "Le mot : {{results.x}} ici.",
        "Le mot : 3.84 ici.",
        "Le mot\u00a0: 3.84 ici.",
        "Le mot\u00a0: {{results.x}} ici.",
        id="typed-in-word-beside-a-binding",
    ),
    pytest.param(
        "As Smith et al. 2020 showed, e.g. {{results.x}} was high.",
        "As Smith et al.\u00a02020 showed, e.g.\u00a03.84 was high.",
        "As Smith et al.\u00a02020 showed, e.g.\u00a03.84 was very high.",
        "As Smith et al. 2020 showed, e.g. {{results.x}} was very high.",
        id="pandoc-abbreviation",
    ),
    pytest.param(
        "Smith et al. 2020 found it.",
        "Smith et al.\u00a02020 found it.",
        "Smith et al.\u00a02020 found this.",
        "Smith et al. 2020 found this.",
        id="pandoc-abbreviation-edited",
    ),
    pytest.param(
        "The *mot\u00a0* here gave {{results.x}} in all cases.",
        "The mot\u00a0 here gave 3.84 in all cases.",
        "The mot\u00a0 here gave 3.84 in most cases.",
        "The *mot\u00a0* here gave {{results.x}} in most cases.",
        id="emphasis-beside-it",
    ),
]


@pytest.mark.parametrize(("source", "rendered", "returned", "expected"), NO_BREAK)
def test_a_no_break_space_merges_as_typed(
    source: str, rendered: str, returned: str, expected: str
) -> None:
    """Word's text was read with every space made plain, so a no-break space could not come
    back and a stretch holding one was refused. Word's French AutoCorrect puts one before `:`
    and inside « », and authors put one in "5 mg", so a French manuscript refused almost every
    edit. The character comes back now, however the source wrote it: `\\ ` and `&nbsp;` return
    as the character itself, which prints the same.

    Pandoc adds one of its own after an abbreviation it knows ("et al.", "e.g.", "p."), where
    the source has a plain space. That is typesetting, not an edit: a stretch left alone keeps
    the source's space, and an edited one writes pandoc's back as a space, which pandoc makes
    one of again."""
    assert realign(source, rendered, returned, abbreviations=ABBREVIATIONS) == expected


ABBREVIATED = [
    pytest.param(
        "It was high, e.g. {{results.x}} in all.",
        "It was high, e.g.\u00a03.84 in all.",
        "It was very high, e.g.\u00a03.84 in all.",
        "It was very high, e.g. {{results.x}} in all.",
        id="before-a-binding",
    ),
    pytest.param(
        "Some cohorts (e.g. adults) were small.",
        "Some cohorts (e.g.\u00a0adults) were small.",
        "Some cohorts (e.g.\u00a0older adults) were small.",
        "Some cohorts (e.g. older adults) were small.",
        id="after-a-parenthesis",
    ),
    pytest.param(
        "The ratio was {{results.x}} vs. none in all cases.",
        "The ratio was 3.84 vs.\u00a0none in all cases.",
        "The ratio was 3.84 vs.\u00a0none in most cases.",
        "The ratio was {{results.x}} vs. none in most cases.",
        id="after-a-binding",
    ),
    pytest.param(
        "As shown, e.g. [@smith2020] here.",
        "As shown, e.g. (Smith 2020) here.",
        "As seen, e.g.\u00a0(Smith 2020) here.",
        "As seen, e.g.\u00a0[@smith2020] here.",
        id="before-a-citation",
    ),
    pytest.param(
        "See Fig. 1 for the rest.",
        "See Fig. 1 for the rest.",
        "See Fig.\u00a01 for the others.",
        "See Fig.\u00a01 for the others.",
        id="not-an-abbreviation",
    ),
    pytest.param(
        "A xe.g. word here.",
        "A xe.g. word here.",
        "A xe.g.\u00a0word there.",
        "A xe.g.\u00a0word there.",
        id="inside-a-word",
    ),
    pytest.param(
        # Typed where the paragraph opens: an untouched "p. 4" is kept as the source has it.
        "Page 4 shows it.",
        "Page 4 shows it.",
        "p.\u00a04 shows this.",
        "p\\.\u00a04 shows this.",
        id="escaped-at-the-opening",
    ),
    pytest.param(
        "Values {{results.x}}vs. none here.",
        "Values 3.84vs. none here.",
        "Values 3.84vs.\u00a0none there.",
        "Values {{results.x}}vs.\u00a0none there.",
        id="glued-to-a-binding",
    ),
    pytest.param(
        "Some cohorts (e.g. adults) were small.",
        "Some cohorts (e.g.\u00a0adults) were small.",
        "Some cohorts (e.g.\u00a0 older adults) were small.",
        "Some cohorts (e.g.\u00a0 older adults) were small.",
        id="followed-by-a-space",
    ),
    pytest.param(
        "Mail it to desk@p. 4 of the form.",
        "Mail it to desk@p. 4 of the form.",
        "Send it to desk@p.\u00a04 of the form.",
        "Send it to desk@p.\u00a04 of the form.",
        id="after-an-at-sign",
    ),
    pytest.param(
        "See \\@p. 4 here.",
        "See @p.\u00a04 here.",
        "See @p.\u00a04 there.",
        "See \\@p. 4 there.",
        id="after-an-escaped-at-sign",
    ),
    pytest.param(
        "Mail it to desk@lab-p. 4 of the form.",
        "Mail it to desk@lab-p. 4 of the form.",
        "Send it to desk@lab-p.\u00a04 of the form.",
        "Send it to desk@lab-p.\u00a04 of the form.",
        id="after-an-example-label",
    ),
    pytest.param(
        "Write to {{results.c}}-p. 4 please.",
        "Write to desk@lab-p. 4 please.",
        "Write to desk@lab-p.\u00a04 thanks.",
        "Write to {{results.c}}-p.\u00a04 thanks.",
        id="run-on-from-a-binding",
    ),
]


@pytest.mark.parametrize(("source", "rendered", "returned", "expected"), ABBREVIATED)
def test_pandocs_own_no_break_space_is_written_back_as_a_space(
    source: str, rendered: str, returned: str, expected: str
) -> None:
    """An edited stretch is Word's text, and pandoc's no-break space after "e.g." went into the
    .md as a character nobody can see: a diff showed the line changed there, and a search for
    "et al. 2020" missed it. It is written back as a space where pandoc makes one of it again:
    after a whole word on pandoc's list, with something other than a citation after it. It is
    kept where pandoc would not: before a citation, after a word not on the list, or where
    escaping the opening's full stop splits the word."""
    assert realign(source, rendered, returned, abbreviations=ABBREVIATIONS) == expected


@needs_pandoc
@pytest.mark.parametrize(("source", "rendered", "returned", "expected"), ABBREVIATED)
def test_pandocs_own_no_break_space_written_back_prints_the_same(
    source: str, rendered: str, returned: str, expected: str, tmp_path: Path
) -> None:
    """The artefact: the source as it was prints as what the test says Word was sent, and the
    merged source prints exactly what came back, no-break spaces included."""
    import subprocess

    from manuscript_guard.roundtrip import paragraph_text

    def printed(markdown: str, name: str) -> str:
        # The citation stays one for pandoc, which puts no no-break space before it; without
        # citeproc it prints as its key, read here as the test's rendering of it.
        path = tmp_path / f"{name}.md"
        filled = markdown.replace("{{results.x}}", "3.84").replace("{{results.c}}", "desk@lab")
        path.write_text(f"[]{{#mg-p-x-0}}{filled}\n", encoding="utf-8")
        subprocess.run(["pandoc", str(path), "-o", str(tmp_path / f"{name}.docx")], check=True)
        text = paragraph_text(tmp_path / f"{name}.docx")["mg-p-x-0"]
        return text.replace("[@smith2020]", "(Smith 2020)")

    assert printed(source, "sent") == rendered
    assert printed(expected, "merged") == returned


def test_writing_back_a_no_break_space_is_linear_in_a_long_word(assert_linear) -> None:
    """Looking for a bare `@` in the word before the abbreviation searched the text before it
    with `\\S*\\Z`, which rescans a long run from every place in it: with a URL of 8,000
    characters ahead of a few "e.g.", `align` took 16 seconds. Timed as the URL grows, from
    1,600 characters: the linear scan is quick enough that CI runners found 51,200 (a start
    of 50 at the check's largest growth, when that was 1024) too little to time. A rescan
    put back fails from 1,600 at the same size as from 50, in 14 to 20 s, and the largest
    size is now 6.6 million characters."""
    from manuscript_guard.roundtrip import _respaced

    def with_url(length: int) -> str:
        return f"See https://example.org/{'a' * length} and e.g.\u00a0this."

    def respace(text: str) -> None:
        _respaced(text, ABBREVIATIONS, lead=True, binding_next=False)

    assert_linear(with_url, respace, 1600, "writing back a no-break space, by URL length")


@needs_pandoc
def test_import_reads_the_abbreviations_pandoc_itself_uses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The user's own list when pandoc's data directory has one, which pandoc reads instead of
    its default, and read as pandoc reads it. Taken from the default, or with each line
    stripped, a no-break space the co-author typed after a word the user's pandoc does not
    treat as an abbreviation - `e.g. ` with a stray space is not `e.g.` to pandoc - came back
    as a plain space, and the next build printed it so. Read as text, a lone carriage return
    ended a line, where pandoc drops it and joins `vs.` and `q.v.` into one."""
    import subprocess

    from manuscript_guard.build import document

    (tmp_path / "pandoc").mkdir()
    listed = "\ufeffcf.\r\ne.g. \r\nvs.\rq.v.\n\n"
    (tmp_path / "pandoc" / "abbreviations").write_bytes(listed.encode("utf-8"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))

    native = subprocess.run(
        ["pandoc", "-t", "native"],
        input="See cf. this, e.g. that, vs. them, q.v. it.",
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    ).stdout
    assert "cf.\\160this" in native, native
    assert all(f'"{word}"' in native for word in ("e.g.", "vs.", "q.v.")), native
    assert document.abbreviations() == {"cf.", "e.g. ", "vs.q.v."}


@needs_pandoc
def test_pandocs_default_abbreviations_are_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without a list of the user's own, pandoc's default. Isolated from the machine's own
    data directory, which may hold a list."""
    from manuscript_guard.build import document

    (tmp_path / "pandoc").mkdir()
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    assert document.abbreviations() >= ABBREVIATIONS


@pytest.mark.parametrize(
    ("source", "rendered"),
    [
        pytest.param(
            "Expression of *BRCA1* in tumours, e.g. breast, was {{results.x}} overall.",
            "Expression of BRCA1 in tumours, e.g.\u00a0breast, was 3.84 overall.",
            id="beside-a-binding",
        ),
        pytest.param(
            "Expression of *BRCA1* in tumours, e.g. breast.",
            "Expression of BRCA1 in tumours, e.g.\u00a0breast.",
            id="plain",
        ),
    ],
)
def test_pandocs_no_break_space_taken_out_in_word_is_no_edit(source: str, rendered: str) -> None:
    """Compared only with what was sent, a stretch whose no-break space after "e.g." came back
    plain read as edited, was rebuilt from Word's text, and lost its italics - for a change
    the next build undoes. It came back as the source reads, so the source is kept."""
    assert realign(source, rendered, rendered.replace("\u00a0", " ")) == source


@needs_pandoc
@pytest.mark.parametrize(("source", "rendered", "returned", "expected"), NO_BREAK)
def test_a_no_break_space_prints_as_it_came_back(
    source: str, rendered: str, returned: str, expected: str, tmp_path: Path
) -> None:
    """The artefact: pandoc prints the source as it was as what the test says Word was sent,
    and the merged source as what came back."""
    import subprocess

    from manuscript_guard.roundtrip import paragraph_text

    def printed(markdown: str, name: str) -> str:
        path = tmp_path / f"{name}.md"
        path.write_text(
            f"[]{{#mg-p-x-0}}{markdown.replace('{{results.x}}', '3.84')}\n", encoding="utf-8"
        )
        subprocess.run(["pandoc", str(path), "-o", str(tmp_path / f"{name}.docx")], check=True)
        return paragraph_text(tmp_path / f"{name}.docx")["mg-p-x-0"]

    assert printed(source, "sent") == rendered
    merged = realign(source, rendered, returned, abbreviations=ABBREVIATIONS)
    assert merged == expected
    assert printed(merged, "merged") == returned


@pytest.mark.parametrize(
    ("source", "rendered", "returned"),
    [
        pytest.param(
            "The ratio was *{{results.x}}* in all cases.",
            "The ratio was 3.84 in all cases.",
            "The ratio was 3.84 in most cases.",
            id="italic-after",
        ),
        pytest.param(
            "The ratio was *{{results.x}}* in all cases.",
            "The ratio was 3.84 in all cases.",
            "The odds ratio was 3.84 in all cases.",
            id="italic-before",
        ),
        pytest.param(
            "Run `{{results.v}}` and `{{results.x}}` today.",
            "Run 4.4.1 and 3.84 today.",
            "Run 4.4.1 or 3.84 today.",
            id="code-around-two",
        ),
        pytest.param(
            "Ratio *{{results.x}}* vs *{{results.y}}* here.",
            "Ratio 3.84 vs 7.02 here.",
            "Ratio 3.84 versus 7.02 here.",
            id="italic-around-two",
        ),
    ],
)
def test_a_span_around_a_binding_is_seen_whatever_its_delimiter(
    source: str, rendered: str, returned: str
) -> None:
    """Read one stretch at a time, a lone `*` beside a binding looked like a character, and
    the stretch between two code spans looked like a code span of its own. Read with the
    bindings in place, each is one end of a span around one."""

    aligned = align(source, rendered, returned)
    assert aligned.rebuilt is None
    assert aligned.markup == ("one end of an emphasis or code span",)


@pytest.mark.parametrize(
    ("source", "rendered", "returned", "expected"),
    [
        pytest.param(
            "Costs ranged from US$5–US${{results.hi}} per patient.",
            "Costs ranged from US$5–US$6.3 per patient.",
            "Costs varied from US$5–US$6.3 per patient.",
            "Costs varied from US$5–US${{results.hi}} per patient.",
            id="one-price-bound",
        ),
        pytest.param(
            "The *main **adjusted** ratio* was {{results.x}} in cases.",
            "The main adjusted ratio was 3.84 in cases.",
            "The main fully adjusted ratio was 3.84 in cases.",
            # Typed with a space between it and the bold, so outside it, inside the italics.
            "The *main fully **adjusted** ratio* was {{results.x}} in cases.",
            id="bold-inside-italics",
        ),
        pytest.param(
            "Alpha `a*b` and `c*d` beta gamma.",
            "Alpha a*b and c*d beta gamma.",
            "Alpha a*b and c*e beta gamma.",
            r"Alpha `a*b` and c\*e beta gamma.",
            id="code-comes-back-as-text",
        ),
    ],
)
def test_a_stretch_is_read_with_its_neighbours(
    source: str, rendered: str, returned: str, expected: str
) -> None:
    assert realign(source, rendered, returned) == expected


@pytest.mark.parametrize(
    ("returned", "expected"),
    [
        pytest.param("It was 3.84 % in all.", "It was {{results.x}} % in all.", id="space"),
        pytest.param("It was 3.84%* in all.", r"It was {{results.x}}%\* in all.", id="asterisk"),
    ],
)
def test_an_edit_to_spacing_or_an_asterisk_alone_is_merged(returned: str, expected: str) -> None:
    """Each stretch used to be stripped, and its asterisks dropped, before it was compared, so
    these were judged unchanged: the source was kept and the paragraph reported as merged."""
    assert realign("It was {{results.x}}% in all.", "It was 3.84% in all.", returned) == expected


TYPED_IN_WORD = [
    pytest.param("Costs were $x$ low.", r"Costs were \$x\$ low.", id="math"),
    pytest.param("Ask @admin for it.", r"Ask \@admin for it.", id="citation"),
    pytest.param("Its \u2018real\u2019 cost, they\u2019re sure.",
                 "Its \u2018real\u2019 cost, they\u2019re sure.", id="quotes"),
    pytest.param("Im \u201aSinne\u2018 des \u201eGesetzes\u201c, seit den \u201990ern.",
                 "Im \u201aSinne\u2018 des \u201eGesetzes\u201c, seit den \u201990ern.",
                 id="german-quotes"),
    pytest.param("Use {{results.x}} here.", r"Use \{\{results.x\}\} here.", id="binding"),
    pytest.param("1990. The year was bad.", r"1990\. The year was bad.", id="list"),
    pytest.param("A *real* change.", r"A \*real\* change.", id="emphasis"),
    pytest.param(
        "Samples <LLOQ in mg/L and >ULOQ were redone.",
        r"Samples \<LLOQ in mg/L and \>ULOQ were redone.",
        id="tag-to-pandoc",
    ),
    pytest.param("Age > 65 and p > 0.05.", "Age > 65 and p > 0.05.", id="nothing-to-close"),
    pytest.param(
        "Set at p < 0.05, <18 years and ROR > 2.",
        "Set at p < 0.05, <18 years and ROR > 2.",
        id="nothing-a-tag-opens-with",
    ),
    pytest.param("Values <µg/L and >ULOQ.", r"Values \<µg/L and \>ULOQ.", id="tag-in-any-script"),
    pytest.param(
        "Values <LOD were imputed => no change.",
        r"Values \<LOD were imputed =&gt; no change.",
        id="equals-inside-a-would-be-tag",
    ),
    pytest.param("Ask @2020 or @_user.", r"Ask \@2020 or \@\_user.", id="odd-citation"),
    pytest.param("See [Methods] here.", r"See \[Methods] here.", id="header-reference"),
    pytest.param("Samples ~~5 and $$x$$.", r"Samples \~\~5 and \$\$x\$\$.", id="doubled"),
    pytest.param("``` not a fence", r"\`\`\` not a fence", id="code-fence"),
    pytest.param("::: not a div", r"\::: not a div", id="div-fence"),
    pytest.param(r"Files in C:\temp\new.", r"Files in C:\\temp\\new.", id="backslash"),
    pytest.param(
        "R&D in data@example.org, p < 0.05.", "R&D in data@example.org, p < 0.05.", id="as-is"
    ),
]


@needs_pandoc
@pytest.mark.parametrize(("returned", "expected"), TYPED_IN_WORD)
def test_what_word_typed_prints_as_typed(returned: str, expected: str, tmp_path: Path) -> None:
    """The artefact, not the escaper's opinion of it. The first escaper asked this module's
    reading of Markdown what needed a backslash, and that reading is not pandoc's: typed
    `<LLOQ in mg/L and >` passed its own read-back and was deleted by pandoc."""
    import subprocess

    from manuscript_guard.roundtrip import paragraph_text

    merged = realign("Costs were low.", "Costs were low.", returned)
    source = tmp_path / "a.md"
    source.write_text(f"# Methods\n\n[]{{#mg-p-x-0}}{merged}\n", encoding="utf-8")
    subprocess.run(["pandoc", str(source), "-o", str(tmp_path / "a.docx")], check=True)
    printed = paragraph_text(tmp_path / "a.docx")["mg-p-x-0"]
    # Pandoc still typesets a typed `--` as a dash; a hyphen is never escaped.
    assert printed.replace("\u2013", "--") == " ".join(returned.split())


BESIDE_A_TOKEN = [
    pytest.param(
        "Alpha beta [@jones2019] gamma delta.",
        "Alpha beta (Jones 2019) gamma delta.",
        "Alpha beta (Jones 2019)(see Table 2) gamma delta.",
        r"Alpha beta [@jones2019]\(see Table 2) gamma delta.",
        id="parenthesis-after-a-citation",
    ),
    pytest.param(
        "Patients took {{results.drug}} daily with water.",
        "Patients took aspirin daily with water.",
        "Patients took <aspirin daily and >placebo.",
        r"Patients took \<{{results.drug}} daily and \>placebo.",
        id="angle-before-a-binding",
    ),
    pytest.param(
        "Samples <LLOQ in {{results.unit}} and ULOQ were redone.",
        "Samples <LLOQ in mg/L and ULOQ were redone.",
        "Samples <LLOQ in mg/L and >ULOQ were redone.",
        r"Samples <LLOQ in {{results.unit}} and \>ULOQ were redone.",
        id="angle-kept-and-a-word-for-a-value",
    ),
    pytest.param(
        "Levels {{results.cut}} were imputed and excluded.",
        "Levels <LOD were imputed and excluded.",
        "Levels <LOD were imputed and >ULOQ excluded.",
        r"Levels {{results.cut}} were imputed and \>ULOQ excluded.",
        id="angle-from-a-value",
    ),
    pytest.param(
        "Values {{results.drug}} ok and >ULOQ excluded.",
        "Values aspirin ok and >ULOQ excluded.",
        "Values <µg aspirin ok and >ULOQ excluded.",
        r"Values \<µg {{results.drug}} ok and >ULOQ excluded.",
        id="angle-before-a-letter-of-any-script",
    ),
    pytest.param(
        "At p < 0.05, {{results.x}} signals had ROR > 2 overall.",
        "At p < 0.05, 3.84 signals had ROR > 2 overall.",
        "At p < 0.05, 3.84 signals had ROR > 2 in all.",
        "At p < 0.05, {{results.x}} signals had ROR > 2 in all.",
        id="comparison-that-opens-nothing",
    ),
    pytest.param(
        "Values <LOD in {{results.unit}} were imputed.",
        "Values <LOD in mg/L were imputed.",
        "Values <LOD in mg/L were imputed => no change.",
        "Values <LOD in {{results.unit}} were imputed =&gt; no change.",
        id="equals-before-the-angle",
    ),
    pytest.param(
        "Levels {{results.cut}} were imputed.",
        "Levels <LOD were imputed.",
        "Levels <LOD were imputed => no change.",
        "Levels {{results.cut}} were imputed =&gt; no change.",
        id="equals-after-an-angle-from-a-value",
    ),
    pytest.param(
        "Values <LOD in {{results.unit}} and HR={{results.hr}} were redone.",
        "Values <LOD in mg/L and HR=2.1 were redone.",
        "Values <LOD in mg/L and HR=2.1>1 were redone.",
        "Values <LOD in {{results.unit}} and HR={{results.hr}}&gt;1 were redone.",
        id="equals-kept-before-a-value",
    ),
    pytest.param(
        "Values <LOD in {{results.unit}} were imputed.",
        "Values <LOD in mg/L were imputed.",
        "Values <LOD in mg/L were imputed at dose=5\u00a0mg>1 only.",
        "Values <LOD in {{results.unit}} were imputed at dose=5\u00a0mg&gt;1 only.",
        id="equals-then-a-no-break-space",
    ),
    pytest.param(
        "Values <LOD in {{results.unit}} had HR=[@smith2019] here.",
        "Values <LOD in mg/L had HR=(Smith 2019) here.",
        "Values <LOD in mg/L had HR=(Smith 2019)>1 here.",
        "Values <LOD in {{results.unit}} had HR=[@smith2019]&gt;1 here.",
        id="equals-then-a-citation",
    ),
    pytest.param(
        "Alpha beta {{results.drug}} gamma delta.",
        "Alpha beta aspirin gamma delta.",
        "Alpha beta {aspirin gamma delta.",
        "Alpha beta &lbrace;{{results.drug}} gamma delta.",
        id="brace-before-a-binding",
    ),
    pytest.param(
        "Alpha beta {{results.drug}} gamma delta.",
        "Alpha beta aspirin gamma delta.",
        "Alpha beta {{aspirin gamma delta.",
        r"Alpha beta \{&lbrace;{{results.drug}} gamma delta.",
        id="two-braces-before-a-binding",
    ),
    pytest.param(
        "Alpha [@jones2019] and {{results.drug}} gamma.",
        "Alpha (Jones 2019) and aspirin gamma.",
        "Alpha (Jones 2019) {aspirin gamma.",
        "Alpha [@jones2019] &lbrace;{{results.drug}} gamma.",
        id="brace-between-a-citation-and-a-binding",
    ),
    pytest.param(
        "HR [{{results.x}}, {{results.y}}] (p=0.01) overall.",
        "HR [3.84, 7.02] (p=0.01) overall.",
        "HR [3.84, 7.02](p=0.01) overall.",
        r"HR [{{results.x}}, {{results.y}}]\(p=0.01) overall.",
        id="parenthesis-after-a-bracket-inside-an-edit",
    ),
    pytest.param(
        "HR [{{results.x}}] {{results.ci}} overall.",
        "HR [3.84] (1.2-3.4) overall.",
        "HR [3.84](1.2-3.4) overall.",
        r"HR [{{results.x}}\]{{results.ci}} overall.",
        id="bracket-before-a-value-that-opens-a-parenthesis",
    ),
]

#: What the build fills each binding in with, and what Word showed for each citation.
BESIDE_VALUES = {
    "results.drug": "aspirin",
    "results.unit": "mg/L",
    "results.cut": "<LOD",
    "results.hr": "2.1",
    "results.x": "3.84",
    "results.y": "7.02",
    "results.ci": "(1.2-3.4)",
}
BESIDE_CITED = {"(Jones 2019)": "[@jones2019]", "(Smith 2019)": "[@smith2019]"}


@pytest.mark.parametrize(("source", "rendered", "returned", "expected"), BESIDE_A_TOKEN)
def test_text_beside_a_token_is_escaped_for_its_neighbour(
    source: str, rendered: str, returned: str, expected: str
) -> None:
    """Each stretch was escaped as if it stood alone. `(see Table 2)` typed straight after a
    citation's `]` made a link of it, and the parenthesis became the link's address; a `<`
    before a binding whose value is a word became the start of a tag. A `]` before a value
    that opens with `(` made a link of the value, which `_reads_as` cannot see: it reads a
    binding as digits.

    Two were refused where they could merge. `\\{` before a binding's own `{{` reads as the
    binding `{{{results.drug}}`, which `check` refuses as malformed; and a `](` formed inside
    an edited stretch, its `[` in the stretch before, was a link.

    A `>` was never escaped. After a `<` the source kept bare, or one a binding's value
    brought, a `>` typed in Word closed a tag around a value that is a word, and pandoc
    deleted everything in between. `_reads_as` saw text, because it fills a binding with
    digits and a digit is not an attribute name. Escaped after any `<`, the `>` of `ROR > 2`
    became `\\>` after `p < 0.05`, and G2 no longer read the threshold; only a `<` a tag can
    open with counts, and that is any letter: `<µg` was left bare, and opened one."""
    assert realign(source, rendered, returned) == expected


@needs_pandoc
@pytest.mark.parametrize(("source", "rendered", "returned", "expected"), BESIDE_A_TOKEN)
def test_text_beside_a_token_prints_as_typed(
    source: str, rendered: str, returned: str, expected: str, tmp_path: Path
) -> None:
    import subprocess

    from manuscript_guard.roundtrip import paragraph_text
    from manuscript_guard.text.placeholders import substitute

    # Each binding filled in as the build fills it; the citation left for pandoc to read,
    # which without a bibliography prints it as it is written.
    merged = realign(source, rendered, returned)
    assert merged is not None, "refused"
    merged = substitute(merged, BESIDE_VALUES)
    path = tmp_path / "a.md"
    path.write_text(f"[]{{#mg-p-x-0}}{merged}\n", encoding="utf-8")
    subprocess.run(["pandoc", str(path), "-o", str(tmp_path / "a.docx")], check=True)
    printed = paragraph_text(tmp_path / "a.docx")["mg-p-x-0"]
    typed = returned
    for shown, cited in BESIDE_CITED.items():
        typed = typed.replace(shown, cited)
    assert printed == typed


#: Paragraphs in which an edit takes out what kept a `<` and a `>` of the source from being a
#: tag to pandoc, the values beside them in: (source, Word's rendering with each token
#: ⟦marked⟧, what came back, the values, whether pandoc would read a tag once it merged).
TAG_MADE = [
    pytest.param(
        "Samples <LLOQ in {{results.unit}} (see Table 2) at {{results.site}} and >ULOQ were "
        "redone.",
        "Samples <LLOQ in ⟦plasma⟧ (see Table 2) at ⟦Caen⟧ and >ULOQ were redone.",
        "Samples <LLOQ in plasma at Caen and >ULOQ were redone.",
        {"results.unit": "plasma", "results.site": "Caen"},
        True,
        id="values-that-are-words",
    ),
    pytest.param(
        "Samples <LLOQ in {{results.unit}} (see Table 2) at {{results.site}} and >ULOQ were "
        "redone.",
        "Samples <LLOQ in ⟦mg/L⟧ (see Table 2) at ⟦Caen⟧ and >ULOQ were redone.",
        "Samples <LLOQ in mg/L at Caen and >ULOQ were redone.",
        {"results.unit": "mg/L", "results.site": "Caen"},
        True,
        id="a-value-with-a-slash",
    ),
    pytest.param(
        "Samples <LLOQ in {{results.unit}} (see Table 2) at {{results.site}} and >ULOQ were "
        "redone.",
        "Samples <LLOQ in ⟦3.84⟧ (see Table 2) at ⟦5⟧ and >ULOQ were redone.",
        "Samples <LLOQ in 3.84 at 5 and >ULOQ were redone.",
        {"results.unit": "3.84", "results.site": "5"},
        False,
        id="values-that-are-numbers",
    ),
    pytest.param(
        "Samples <LLOQ in mg/L (see Table 2) and >ULOQ were redone.",
        "Samples <LLOQ in mg/L (see Table 2) and >ULOQ were redone.",
        "Samples <LLOQ in mg/L and >ULOQ were redone.",
        {},
        False,
        id="no-value-at-all",
    ),
    # A tag still open at the paragraph's end after an `=` runs on into the next paragraph,
    # whose identifier is then its value, and closes at a `>` there.
    pytest.param(
        "Values <LOD in {{results.unit}} were set to low.",
        "Values <LOD in ⟦mg/L⟧ were set to low.",
        "Values <LOD in mg/L were set to low x=",
        {"results.unit": "mg/L"},
        True,
        id="an-equals-ending-the-paragraph",
    ),
    pytest.param(
        "Values <LOD in {{results.unit}} were set to {{results.level}}.",
        "Values <LOD in ⟦mg/L⟧ were set to ⟦'low⟧.",
        "Values <LOD in mg/L were set to label='low.",
        {"results.unit": "mg/L", "results.level": "'low"},
        True,
        id="a-value-opening-a-quote-after-a-typed-equals",
    ),
]


@needs_pandoc
@pytest.mark.parametrize(("source", "marked", "returned", "values", "tagged"), TAG_MADE)
def test_an_edit_that_makes_a_tag_of_the_source_s_angles_is_refused_or_prints_as_typed(
    source: str, marked: str, returned: str, values: dict, tagged: bool, tmp_path: Path
) -> None:
    """The read-back read a binding as digits. Pandoc read `<LLOQ ... (see Table 2) ... >ULOQ`
    as text only because "(see" is no attribute's name; with "(see Table 2)" deleted in Word
    the merge read back as text, and pandoc printed "Samples ULOQ were redone." The source's
    `<` and `>` are not Word's to escape, so the merge is refused, naming the tag and saying
    how to write it in the .md. Where the values are numbers no tag is made, and where the
    paragraph has no value the whole of it is written from Word's text, escaped; both print
    every word. Each merge is printed by pandoc with its values in.

    So is one that leaves a tag open at the paragraph's end after an `=`, or in a quoted
    value: the next paragraph opens with its identifier, which is then the value, and the
    tag closed at a `>` there; both paragraphs printed as the words after it."""
    import subprocess

    from manuscript_guard.merge import why
    from manuscript_guard.roundtrip import paragraph_text
    from manuscript_guard.text.placeholders import substitute

    aligned = merged_alignment(source, marked, returned)
    if tagged:
        assert aligned.rebuilt is None, aligned
        said = " ".join(why(aligned))
        assert source[source.index("<") :][:4] in said and "HTML tag" in said, said
        assert "\\<" in said and "in the .md" in said, said
        return
    assert aligned.rebuilt is not None, why(aligned)
    path = tmp_path / "a.md"
    path.write_text(
        f"[]{{#mg-p-x-0}}{substitute(aligned.rebuilt, values)}\n", encoding="utf-8"
    )
    subprocess.run(["pandoc", str(path), "-o", str(tmp_path / "a.docx")], check=True)
    assert paragraph_text(tmp_path / "a.docx")["mg-p-x-0"] == returned


@needs_pandoc
def test_a_quote_after_an_equals_keeps_the_next_paragraph(tmp_path: Path) -> None:
    """A straight quote after an `=` opens a quoted attribute value, which runs on past the
    paragraph's end and its neighbour's identifier: the tag opened by `<LOD` closed at the
    `>` of the next paragraph, and "Values 0.5 in all." was all that printed of the two."""
    import subprocess

    from manuscript_guard.roundtrip import paragraph_text

    returned = "Values <LOD in mg/L were set to label='low."
    merged = realign(
        "Values <LOD in {{results.unit}} were set to low.",
        "Values <LOD in mg/L were set to low.",
        returned,
    )
    assert merged == r"Values <LOD in {{results.unit}} were set to label=\'low."
    path = tmp_path / "a.md"
    body = merged.replace("{{results.unit}}", "mg/L")
    path.write_text(
        f"[]{{#mg-p-x-0}}{body}\n\n[]{{#mg-p-x-2}}Cohen's d was >0.5 in all.\n", encoding="utf-8"
    )
    subprocess.run(["pandoc", str(path), "-o", str(tmp_path / "a.docx")], check=True)
    printed = paragraph_text(tmp_path / "a.docx")
    assert printed["mg-p-x-0"] == returned
    assert printed["mg-p-x-2"] == "Cohen’s d was >0.5 in all."


@pytest.mark.parametrize(
    ("source", "rendered", "returned", "expected"),
    [
        pytest.param(
            "Costs were low.",
            "Costs were low.",
            "Models were fitted with <LOD handled by family='binomial' as usual.",
            r"Models were fitted with \<LOD handled by family='binomial' as usual.",
            id="whole-paragraph",
        ),
        pytest.param(
            "Models of {{results.x}} were fitted.",
            "Models of 3.84 were fitted.",
            "Models of 3.84 were fitted with <LOD handled by family='binomial'.",
            r"Models of {{results.x}} were fitted with \<LOD handled by family='binomial'.",
            id="beside-a-binding",
        ),
    ],
)
def test_a_quote_after_an_equals_is_left_alone_after_words_own_angle(
    source: str, rendered: str, returned: str, expected: str
) -> None:
    """Word's own `<` is escaped and opens no tag, so a quote after an `=` beside it needs no
    backslash. Escaped for it all the same, the quote printed straight where pandoc curled
    its partner: `family='binomial’`, where `‘binomial’` had printed before."""
    assert realign(source, rendered, returned) == expected


@needs_pandoc
@pytest.mark.parametrize(
    ("source", "expected"),
    [
        pytest.param(
            "Values <LOD in {{results.unit}} were coded='HR {{results.x}} or LOD' in all.",
            r"Values <LOD in {{results.unit}} were coded='HR {{results.x}} or LOD=\' in all.",
            id="the-sources-quote-opens-a-value",
        ),
        pytest.param(
            "Values 'HR <LOD in {{results.unit}} or {{results.x}} LOD' in all.",
            r"Values 'HR <LOD in {{results.unit}} or {{results.x}} LOD=\' in all.",
            id="the-sources-quote-stands-before-the-angle",
        ),
    ],
)
def test_a_closing_quote_after_an_equals_keeps_every_word(
    source: str, expected: str, tmp_path: Path
) -> None:
    """A `’` that closes a quotation opened by a straight `'` kept from the source is written
    straight, so that pandoc pairs the two. Straight after an `=`, after a `<` of the source's,
    it could open an attribute's value; left curly, it closed nothing, and a value the
    source's own `='` had opened ran on into the next paragraph: "Values 0.5 in all." was all
    that printed of the two. Written straight and escaped, it does neither."""
    import subprocess

    from manuscript_guard.roundtrip import paragraph_text

    values = {"results.unit": "mg/L", "results.x": "3.84"}
    rendered = source.replace("'", "‘", 1).replace("'", "’")
    for key, value in values.items():
        rendered = rendered.replace("{{" + key + "}}", value)
    returned = rendered.replace("LOD’", "LOD=’")
    # Where each token's rendering sits, as the bookmarked build gives it to `import`.
    extents = [(rendered.index(shown), rendered.index(shown) + 4) for shown in ("mg/L", "3.84")]
    merged = realign(source, rendered, returned, extents)
    assert merged == expected
    body = merged
    for key, value in values.items():
        body = body.replace("{{" + key + "}}", value)
    path = tmp_path / "a.md"
    path.write_text(
        f"[]{{#mg-p-x-0}}{body}\n\n[]{{#mg-p-x-2}}Cohen's d was >0.5 in all.\n", encoding="utf-8"
    )
    subprocess.run(["pandoc", str(path), "-o", str(tmp_path / "a.docx")], check=True)
    printed = paragraph_text(tmp_path / "a.docx")
    # Every word, whichever way its quotes turned.
    straight = str.maketrans({"‘": "'", "’": "'"})
    assert printed["mg-p-x-0"].translate(straight) == returned.translate(straight)
    assert printed["mg-p-x-2"] == "Cohen’s d was >0.5 in all."


@needs_pandoc
def test_pandocs_space_after_an_abbreviation_keeps_the_tag_shut(tmp_path: Path) -> None:
    """The `>` is decided on Word's text, where pandoc's space after "e.g." is a no-break one
    and part of the value; it is then written back as a plain space, which ends the value
    sooner. So the decision can only have been more careful than it needed to be."""
    import subprocess

    from manuscript_guard.roundtrip import paragraph_text

    returned = "Values <LOD in mg/L were imputed at dose=e.g.\N{NO-BREAK SPACE}5>1 only."
    merged = realign(
        "Values <LOD in {{results.unit}} were imputed.",
        "Values <LOD in mg/L were imputed.",
        returned,
        abbreviations=frozenset({"e.g."}),
    )
    assert merged == "Values <LOD in {{results.unit}} were imputed at dose=e.g. 5&gt;1 only."
    path = tmp_path / "a.md"
    body = merged.replace("{{results.unit}}", "mg/L")
    path.write_text(f"[]{{#mg-p-x-0}}{body}\n", encoding="utf-8")
    subprocess.run(["pandoc", str(path), "-o", str(tmp_path / "a.docx")], check=True)
    assert paragraph_text(tmp_path / "a.docx")["mg-p-x-0"] == returned


@pytest.mark.parametrize(
    "returned", ["Alpha beta {aspirin gamma delta.", "Alpha beta {{aspirin gamma delta."]
)
def test_a_brace_before_a_binding_leaves_check_nothing_to_refuse(returned: str) -> None:
    """The brace must stay out of the binding and put no number into the prose. `\\{` joined
    the binding's braces, and G2 refused `{{{results.drug}}` as malformed; `&#123;` keeps them
    apart, and G2 refused its 123 as a number bound to no source."""
    from manuscript_guard.text.masking import mask
    from manuscript_guard.text.placeholders import parse
    from manuscript_guard.text.tokens import find_atoms

    source = "Alpha beta {{results.drug}} gamma delta."
    merged = realign(source, "Alpha beta aspirin gamma delta.", returned)
    assert merged is not None, "refused"
    placeholders, malformed = parse(merged)
    assert [p.raw for p in placeholders] == ["{{results.drug}}"]
    assert malformed == []
    assert find_atoms(merged, mask(merged)) == []


@pytest.mark.parametrize(
    ("source", "rendered", "returned"),
    [
        pytest.param(
            "See [@jones2019], {{results.ci}} here.",
            "See (Jones 2019), (1.2-3.4) here.",
            "See (Jones 2019)(1.2-3.4) here.",
            id="citation-then-value",
        ),
        pytest.param(
            "CI {{results.br}} is {{results.ci}} here.",
            "CI [1.2; 3.4] is (1.2-3.4) here.",
            "CI [1.2; 3.4](1.2-3.4) here.",
            id="value-then-value",
        ),
    ],
)
def test_text_deleted_from_between_two_tokens_is_refused(
    source: str, rendered: str, returned: str
) -> None:
    """Everything between two tokens deleted in Word left nothing to escape, and they merged
    touching: `[@jones2019]{{results.ci}}` printed "See @jones2019 here.", the interval a
    link's address. And two tokens with nothing between them cannot be lined up, so every
    later edit to the paragraph was refused."""
    from manuscript_guard.merge import why

    aligned = align(source, rendered, returned)
    assert aligned.rebuilt is None
    assert aligned.touching
    assert "would touch" in why(aligned)[0]


@pytest.mark.parametrize(
    ("source", "named"),
    [
        ("See [@jones2019], as noted^[A note.] {{results.ci}} here.", "a footnote"),
        ("See [@jones2019], as noted <!-- aside --> {{results.ci}} here.", "an HTML comment"),
    ],
    ids=["footnote", "comment"],
)
def test_markup_deleted_from_between_two_tokens_is_named(source: str, named: str) -> None:
    """The deleted stretch held a footnote, and the refusal said only that the tokens would
    touch: an author who kept a space, as it advised, was refused again for the footnote."""
    from manuscript_guard.merge import why

    rendered = "See (Jones 2019), as noted (1.2-3.4) here."
    aligned = align(source, rendered, "See (Jones 2019)(1.2-3.4) here.")
    assert aligned.rebuilt is None
    assert aligned.markup == (named,)
    assert named in why(aligned)[0]


def test_a_space_left_between_two_tokens_still_merges() -> None:
    """A space keeps them apart for pandoc, so this is a clean edit and merges. The paragraph
    cannot be lined up after it, which DESIGN.md records."""
    out = realign(
        "See [@jones2019], {{results.ci}} here.",
        "See (Jones 2019), (1.2-3.4) here.",
        "See (Jones 2019) (1.2-3.4) here.",
    )
    assert out == "See [@jones2019] {{results.ci}} here."


@pytest.mark.parametrize(("returned", "expected"), TYPED_IN_WORD)
def test_markdown_typed_in_word_goes_back_as_text(returned: str, expected: str) -> None:
    """A co-author types text, not Markdown. Put into the source as it was, `@admin` became a
    citation and `{{results.x}}` a binding - a number the co-author typed, entering the
    manuscript as though the analysis had produced it."""
    source = "Costs were low."
    assert realign(source, source, returned) == expected


def test_an_escape_in_a_stretch_left_alone_is_kept() -> None:
    source = r"The adjusted HR\* {{results.x}} was lower."
    rendered = "The adjusted HR* 3.84 was lower."
    out = realign(source, rendered, "The adjusted HR* 3.84 was much lower.")
    assert out == r"The adjusted HR\* {{results.x}} was much lower."


@pytest.mark.parametrize(
    ("source", "rendered", "returned", "expected"),
    [
        pytest.param(
            "Levels <LOD were imputed as LOD/2 and >ULOQ excluded.",
            "Levels <LOD were imputed as LOD/2 and >ULOQ excluded.",
            "Levels <LOD were imputed as LOD/2 and >ULOQ dropped.",
            # Only "dropped" is written; the source's own `<` and `>` are kept as they were.
            "Levels <LOD were imputed as LOD/2 and >ULOQ dropped.",
            id="angle-brackets",
        ),
        pytest.param(
            "Levels <LOD (n = {{results.n}}) were imputed as LOD/2 and >ULOQ excluded.",
            "Levels <LOD (n = 56) were imputed as LOD/2 and >ULOQ excluded.",
            "Levels <LOD (n = 56) were imputed as LOD/2 and >ULOQ dropped.",
            "Levels <LOD (n = {{results.n}}) were imputed as LOD/2 and >ULOQ dropped.",
            id="angle-brackets-and-a-binding",
        ),
        pytest.param(
            "Costs ranged from US${{results.lo}} to US${{results.hi}} per patient.",
            "Costs ranged from US$2.1 to US$6.3 per patient.",
            "Costs varied from US$2.1 to US$6.3 per patient.",
            "Costs varied from US${{results.lo}} to US${{results.hi}} per patient.",
            id="dollars-and-bindings",
        ),
    ],
)
def test_prose_that_only_looks_like_markup_still_merges(
    source: str, rendered: str, returned: str, expected: str
) -> None:
    """Pandoc prints these as text - `<LOD ... LOD/2 and >` is not a tag, and a dollar before
    a number does not close an equation - so reading them as markup refused a clean edit."""
    assert realign(source, rendered, returned) == expected


def test_emphasis_inside_one_stretch_is_only_formatting() -> None:
    """Bold an edit runs into where it closes is written plain with the edit, the known cost
    of Word's text, which does not say whether the new words are bold - both delimiters go,
    so nothing is left unpaired."""
    source = "The ratio {{results.x}} was **very** high."
    out = realign(
        source, "The ratio 3.84 was very high.", "The ratio 3.84 was very, if not wholly, high."
    )
    assert out == "The ratio {{results.x}} was very, if not wholly, high."


@pytest.mark.parametrize(
    ("source", "rendered"),
    [
        ("As @smith2020 showed, rates rose.", "As ⟦Smith (2020)⟧ showed, rates rose."),
        # Its extent is given, not guessed: guessing found the final "." inside "p. 4".
        ("Rates rose [see @smith2020, p. 4].", "Rates rose ⟦(see Smith (2020), p. 4)⟧."),
    ],
    ids=["narrative", "prefixed"],
)
def test_a_narrative_or_prefixed_citation_is_protected_not_flattened(
    source: str, rendered: str
) -> None:
    """These read in Word as "Smith (2020)". When only `[@key]` was a token, rebuilding from
    Word's text turned the citation into that text and the reference left the bibliography;
    that was then refused. Both are tokens now, and a rewording keeps the key."""
    returned = unmark(rendered)[0].replace("rose", "climbed")
    assert merged(source, rendered, returned) == source.replace("rose", "climbed")


def test_an_email_address_is_prose() -> None:
    source = "Write to data@example.org for access."
    out = realign(source, source, "Write to data@example.org for the data.")
    assert out == "Write to data@example.org for the data."


def test_prices_in_dollars_are_prose() -> None:
    """Pandoc's dollar rule, not any pair of dollars: "US$ 5" and "$5 and $10" are text, so
    the source is not refused as an equation. The dollars the co-author left alone are
    kept as the source has them, and only "abroad" is written."""
    source = "It cost US$ 5, or $5 and $10 elsewhere."
    out = realign(source, source, "It cost US$ 5, or $5 and $10 abroad.")
    assert out == "It cost US$ 5, or $5 and $10 abroad."


def test_smart_punctuation_alone_does_not_refuse_a_plain_paragraph() -> None:
    """Pandoc curls quotes and turns `--` into a dash. That is typesetting, not something
    lost, and refusing on it would refuse most paragraphs. Only the word that changed is
    written, and the source's own quotes, dashes and full stops are kept."""
    source = "It's \"fine\" -- here..."
    rendered = "It’s “fine” – here…"
    returned = "It’s “fine” – there…"
    assert realign(source, rendered, returned) == source.replace("here", "there")


def test_a_paragraph_whose_text_word_does_not_show_is_refused() -> None:
    """The backstop for whatever `_INLINE` does not name. If the source does not read as
    what Word shows, something in it did not reach Word as text, and rebuilding the
    paragraph from Word's text would lose it."""

    aligned = align("Alpha beta gamma.", "Alpha gamma.", "Alpha gamma delta.")
    assert aligned.rebuilt is None
    assert aligned.unaligned


# ------------------------------------------- a paragraph that is only its binding keeps its name


def test_a_paragraph_that_is_only_a_value_is_tagged() -> None:
    """`tag` took every placeholder standing alone for a table or a figure and gave it no
    identifier. A value alone is a paragraph that prints a number, and a Word edit to it was
    never compared: nothing named it, so nothing could come back."""
    lone = ["{{results.ror.point}}", "{{lit.agency.withdrawn}}", "{{table.cases}}", "{{figure.a}}"]
    tagged = tag("\n\n".join(lone), "main.md").split("\n\n")
    assert [p.startswith("[]{#mg-p-") for p in tagged] == [True, True, False, False]


@pytest.mark.parametrize(
    ("source", "rendered", "returned", "expected"),
    [
        pytest.param(
            "The final ratio was {{results.ror.point}} overall.",
            "The final ratio was 3.84 overall.",
            "3.84",
            "{{results.ror.point}}",
            id="value",
        ),
        pytest.param(
            "As shown [@jones2019] before.",
            "As shown (Jones 2019) before.",
            "(Jones 2019)",
            "[@jones2019]",
            id="citation",
        ),
    ],
)
def test_a_paragraph_cut_down_to_its_token_keeps_its_identifier(
    source: str, rendered: str, returned: str, expected: str
) -> None:
    """A co-author deleted everything but the number. It merged as `{{results.ror.point}}`
    alone and `check` passed, but the next build gave the paragraph no identifier, so its
    next edit in Word was skipped with "nothing came back"."""
    merged = realign(source, rendered, returned)
    assert merged == expected
    assert tag(merged, "main.md").startswith("[]{#mg-p-"), "the next build names it"


def test_a_rewording_that_leaves_only_a_misspelt_placeholder_is_refused_and_named() -> None:
    """`tag` gives no identifier to a misspelt placeholder standing alone, and one reaches
    Word as its own text in a document built with `--skip-checks`. Cut down to it, the
    paragraph would build with no identifier, and no later edit to it could come back. The
    refusal said it would build as a table or a figure, which it would not."""
    from manuscript_guard.merge import why

    source = "Value {{result.ror.point}} here."
    aligned = align(source, source, "{{result.ror.point}}")
    assert aligned.rebuilt is None
    assert aligned.alone == "{{result.ror.point}}"
    reason = why(aligned)[0]
    assert "{{result.ror.point}}" in reason
    assert "misspelt placeholder" in reason


def test_a_heading_typed_at_the_start_of_a_paragraph_with_a_binding_is_text() -> None:
    """The first stretch was escaped before the paragraph was stripped, so a `#` behind a
    space was not at the start of anything, stayed bare, and opened the merged paragraph as
    a heading."""
    merged = realign("Ratio {{results.x}} here.", "Ratio 3.84 here.", " # x 3.84")
    assert merged == r"\# x {{results.x}}"
    assert tag(merged, "main.md").startswith("[]{#mg-p-")


@pytest.mark.parametrize(
    "returned",
    ["{{results.x}}", "{{table.cases}}", "# Results", "::: note", "``` code", "~~~"],
    ids=["value", "table", "heading", "div-fence", "code-fence", "tilde-fence"],
)
def test_a_plain_paragraph_retyped_in_word_keeps_its_identifier(returned: str) -> None:
    """A paragraph without bindings is replaced whole by Word's text, and `tag` gives no
    identifier to a heading, a fence, or a table or figure standing alone. Each, typed in
    Word, is escaped into text, so the paragraph still has one at the next build."""
    merged = realign("Costs were low.", "Costs were low.", returned)
    assert merged is not None
    assert tag(merged, "main.md").startswith("[]{#mg-p-"), merged


# ------------------------------------------------ what an import must not do to the source


def built(project: Path) -> Path:
    from manuscript_guard.cli import main

    assert main(["build", str(project), "--offline"]) == 0
    return project / "build" / "manuscript.docx"


def rewrite(document: Path, target: Path, change) -> Path:
    """A co-author, simulated: `word/document.xml` passed through `change`, all else kept."""
    with zipfile.ZipFile(document) as zin, zipfile.ZipFile(
        target, "w", zipfile.ZIP_DEFLATED
    ) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "word/document.xml":
                data = change(data.decode("utf-8")).encode("utf-8")
            zout.writestr(item, data)
    return target


def tagged_xml(xml: str) -> list[str]:
    """The `<w:p>` elements that carry a paragraph identifier, in document order."""
    return [p for p in re.findall(r"<w:p\b.*?</w:p>", xml, re.DOTALL) if "mg-p-" in p]


@needs_pandoc
def test_an_edit_to_a_paragraph_without_an_identifier_is_not_called_a_match(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A quotation or a list carries no identifier, and a section is bounded by whatever
    does not. A co-author reworded a quotation and moved the paragraph above it to below it:
    the moved paragraph read as in order once the quotation's text no longer matched, the
    quotation was never compared, and import said "the document matches the manuscript on
    disk" and exited 0 with both edits lost."""
    from manuscript_guard.cli import main

    source = project / "manuscript" / "main.md"
    block = (
        "The analysis rests on three steps.\n\n"
        "> Disproportionality is a signal, not a measure of risk.\n\n"
        "A closing paragraph after the quote.\n\n"
    )
    source.write_text(
        source.read_text(encoding="utf-8").replace("# Funding", block + "# Funding", 1),
        encoding="utf-8",
    )
    document = built(project)
    before = source.read_text(encoding="utf-8")

    def edit(xml: str) -> str:
        tagged = tagged_xml(xml)
        moved = next(p for p in tagged if "three steps" in p)
        closing = next(p for p in tagged if "closing paragraph" in p)
        xml = xml.replace(moved, "", 1).replace(closing, moved + closing, 1)
        return xml.replace("not a measure of risk", "never a measure of risk", 1)

    returned = rewrite(document, tmp_path / "quote.docx", edit)
    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    out = capsys.readouterr().out
    assert "matches the manuscript" not in out, out
    assert "never a measure of risk" in out, "the changed quotation is named"
    assert source.read_text(encoding="utf-8") == before, "nothing it cannot place is applied"


@needs_pandoc
def test_reordered_list_items_are_not_called_a_match(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Counted as a bag of texts, list items swapped in Word were all still there, and
    import said the document matched while the reorder went nowhere."""
    from manuscript_guard.cli import main

    source = project / "manuscript" / "main.md"
    block = "- First, the reports.\n- Second, the drugs.\n- Third, the events.\n\n"
    source.write_text(
        source.read_text(encoding="utf-8").replace("# Funding", block + "# Funding", 1),
        encoding="utf-8",
    )
    document = built(project)
    before = source.read_text(encoding="utf-8")

    def edit(xml: str) -> str:
        items = [
            p for p in re.findall(r"<w:p\b.*?</w:p>", xml, re.DOTALL)
            if "First, the reports." in p or "Third, the events." in p
        ]
        first, third = items
        return xml.replace(first, "\0", 1).replace(third, first, 1).replace("\0", third, 1)

    returned = rewrite(document, tmp_path / "swapped.docx", edit)
    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    out = capsys.readouterr().out
    assert "matches the manuscript" not in out, out
    assert "order" in out, out
    named = "~ First, the reports." in out or "~ Third, the events." in out
    assert named, "the reordered items are named, not only counted"
    assert "somewhere else" not in out, "the swap is reported once, not also as a heading"
    assert source.read_text(encoding="utf-8") == before


def test_text_that_came_back_out_of_order_is_reported_once(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A swap of list items was reported twice: as headings that came back somewhere else,
    and as text that came back in a different order, each naming its own share of the items.
    Once the untagged texts came back reordered, each out of place is named with them."""
    from manuscript_guard.cli_review import _report_plan
    from manuscript_guard.merge import Plan

    plan = Plan(
        reached=frozenset(),
        order=(),
        strayed=(("text", "First, the reports."), ("table", "")),
        reordered=("Third, the events.",),
    )
    _report_plan(None, {}, plan, applying=False)
    out = capsys.readouterr().out
    elsewhere, _, in_order = out.partition("different order")
    assert "a table" in elsewhere and "First, the reports." not in elsewhere, out
    assert "~ First, the reports." in in_order and "~ Third, the events." in in_order, out

    alone = Plan(reached=frozenset(), order=(), strayed=(("text", "Results"),))
    _report_plan(None, {}, alone, applying=False)
    assert "'Results'" in capsys.readouterr().out, "with nothing reordered it is still named"


def test_a_heading_out_of_place_beside_a_long_reorder_is_still_named(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Named with the texts that came back in a different order, a heading out of place was
    added after them, and that list prints its first twelve: beside a reversed list of
    thirteen items, the heading dragged past a table was named nowhere. The report named it
    before the two were put together."""
    from manuscript_guard.cli_review import _report_plan
    from manuscript_guard.merge import Plan

    items = tuple(f"Item {n:02d} of the list." for n in range(13, 0, -1))
    plan = Plan(
        reached=frozenset(), order=(), strayed=(("text", "Limitations"),), reordered=items
    )
    _report_plan(None, {}, plan, applying=False)
    out = capsys.readouterr().out
    assert "~ Limitations" in out, out
    assert "and 1 more" in out, "a list cut short says so"


def test_a_text_kept_in_order_is_not_cut_by_the_folded_ones(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Twelve lines were shared between the texts out of place and the rest, so with twelve
    or more out of place a heading the ordering kept was cut, where it had been named."""
    from manuscript_guard.cli_review import _report_plan
    from manuscript_guard.merge import Plan

    items = tuple(f"Term {chr(ord('M') - n)} is listed." for n in range(13))
    plan = Plan(
        reached=frozenset(),
        order=(),
        strayed=tuple(("text", t) for t in items),
        reordered=("Methods", *items[:-1]),
    )
    _report_plan(None, {}, plan, applying=False)
    assert "~ Methods" in capsys.readouterr().out


@needs_pandoc
def test_a_heading_dragged_above_a_reversed_list_is_still_named(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """End to end: a list of thirteen reversed in Word, and the heading after it dragged
    above it. The ordering keeps the heading and puts all thirteen items out of place, and
    the heading was named nowhere."""
    from manuscript_guard.cli import main

    source = project / "manuscript" / "main.md"
    items = [f"Term {chr(ord('A') + n)} is listed." for n in range(13)]
    block = "".join(f"- {t}\n" for t in items) + "\n"
    source.write_text(
        source.read_text(encoding="utf-8").replace("# Methods", block + "# Methods", 1),
        encoding="utf-8",
    )
    document = built(project)
    before = source.read_text(encoding="utf-8")

    def text(p: str) -> str:
        return "".join(re.findall(r"<w:t(?:\s[^>]*)?>([^<]*)</w:t>", p))

    def edit(xml: str) -> str:
        paragraphs = re.findall(r"<w:p\b.*?</w:p>", xml, re.DOTALL)
        found = [next(p for p in paragraphs if text(p) == t) for t in items]
        for n, p in enumerate(found):
            xml = xml.replace(p, f"\0{n}\0", 1)
        for n, p in enumerate(reversed(found)):
            xml = xml.replace(f"\0{n}\0", p, 1)
        heading = next(p for p in paragraphs if "Heading" in p and text(p) == "Methods")
        xml = xml.replace(heading, "", 1)
        return xml.replace(found[-1], heading + found[-1], 1)

    returned = rewrite(document, tmp_path / "methods.docx", edit)
    capsys.readouterr()
    assert main(["import", str(returned), str(project)]) == 1
    out = capsys.readouterr().out
    assert re.search(r"^    (~ Methods|'Methods')$", out, re.M), out
    assert source.read_text(encoding="utf-8") == before


@needs_pandoc
def test_a_deleted_figure_is_not_followed_by_none_changed(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """After a deleted figure the closing note said "None outside a table changed" beside the
    report that the figure could not be found: it only looked at paragraphs without an
    identifier."""
    from manuscript_guard.cli import main

    document = built(project)

    def edit(xml: str) -> str:
        figure = re.search(r"<w:p>(?:(?!<w:p>).)*?<w:drawing>.*?</w:p>", xml, re.DOTALL)
        assert figure, "the example has a figure"
        return xml.replace(figure.group(0), "", 1)

    returned = rewrite(document, tmp_path / "no-figure.docx", edit)
    capsys.readouterr()
    assert main(["import", str(returned), str(project)]) == 1
    out = capsys.readouterr().out
    assert "could not be found" in out, out
    assert "None outside a table changed" not in out, out


@needs_pandoc
def test_a_deleted_paragraph_without_an_identifier_is_named(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Counted but not named, a deleted heading printed a heading with nothing under it."""
    from manuscript_guard.cli import main

    document = built(project)

    def edit(xml: str) -> str:
        heading = next(
            p for p in re.findall(r"<w:p\b.*?</w:p>", xml, re.DOTALL) if ">Funding<" in p
        )
        return xml.replace(heading, "", 1)

    returned = rewrite(document, tmp_path / "no-heading.docx", edit)
    capsys.readouterr()
    assert main(["import", str(returned), str(project)]) == 1
    assert "- Funding" in capsys.readouterr().out


@needs_pandoc
def test_a_number_corrected_in_a_table_is_only_counted_and_a_heading_reworded_is_listed(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A known gap (DESIGN.md, Known gaps, "`import` compares only paragraphs that carry an
    identifier"): a number corrected in a table cell is neither merged nor refused nor
    listed, only counted among what went unexamined, and import exits 0; a heading reworded,
    outside a table, is listed and import exits 1. Neither is applied. And the term of a
    loose definition list is one paragraph, and keeps its identifier."""
    from manuscript_guard.cli import main
    from manuscript_guard.roundtrip import tag

    tagged = tag("Prose.\n\nTerm\n\n:   A definition.\n\nAfter.\n", "main.md")
    assert re.findall(r"\[\]\{#mg-p-[^}]+\}(\S*)", tagged) == ["Prose.", "Term", "After."]
    document = built(project)
    source = project / "manuscript" / "main.md"
    before = source.read_text(encoding="utf-8")
    cell = rewrite(
        document, tmp_path / "cell.docx", lambda x: x.replace(">426</w:t>", ">427</w:t>", 1)
    )
    assert ">427</w:t>" in _docx_part(cell, "word/document.xml"), "the cell was not edited"
    capsys.readouterr()
    assert main(["import", str(cell), str(project), "--apply"]) == 0
    out = capsys.readouterr().out
    assert "nothing came back" in out and "427" not in out, out
    assert "None outside a table changed; an edit inside a table is not reported at all" in out
    heading = edit_docx(document, tmp_path / "heading.docx", {">Discussion<": ">Discussion of it<"})
    assert ">Discussion of it<" in _docx_part(heading, "word/document.xml")
    assert main(["import", str(heading), str(project), "--apply"]) == 1
    out = capsys.readouterr().out
    assert "    - Discussion\n    + Discussion of it\n" in out, out
    assert "Those outside tables that changed are listed above" in out, out
    assert source.read_text(encoding="utf-8") == before


@needs_pandoc
def test_a_document_that_ran_a_list_into_a_paragraph_comes_back_listing_it_untouched(
    project: Path, tmp_path: Path, monkeypatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A known gap (DESIGN.md, Known gaps, "`import` compares only paragraphs that carry an
    identifier"): a document built before identifiers moved off lists ran a list into one
    paragraph carrying an identifier. Returned untouched, it lists the list's items as
    changed and names that paragraph as not compared, applies nothing and exits 1; a
    current build sent out comes back with nothing to report."""
    from manuscript_guard import roundtrip
    from manuscript_guard.cli import main

    with_paragraphs(project, "- Alpha item of the list.\n- Bravo item of the list.")
    was = roundtrip._untagged
    with monkeypatch.context() as patched:
        patched.setattr(
            roundtrip, "_untagged", lambda block: not block.startswith("- Alpha") and was(block)
        )
        old = shutil.copy(built(project), tmp_path / "old.docx")
    with zipfile.ZipFile(old) as archive:
        xml = archive.read("word/document.xml").decode("utf-8")
    assert "- Alpha item of the list.</w:t>" in xml, "the list ran into a paragraph"
    source = project / "manuscript" / "main.md"
    before = source.read_text(encoding="utf-8")
    capsys.readouterr()
    assert main(["import", str(old), str(project), "--apply"]) == 1
    out = capsys.readouterr().out
    assert "    - Alpha item of the list.\n    - Bravo item of the list.\n" in out, out
    assert "were not compared, because their identifier no longer names" in out, out
    assert source.read_text(encoding="utf-8") == before
    current = shutil.copy(built(project), tmp_path / "current.docx")
    assert main(["import", str(current), str(project), "--apply"]) == 0
    assert "nothing came back" in capsys.readouterr().out


def blocks(text: str) -> list[str]:
    """Paragraphs, with their line wrapping ignored: a reworded segment comes back unwrapped."""
    return [" ".join(p.split()) for p in text.split("\n\n") if p.strip()]


def closed(text: str) -> bool:
    """Every `{{` in the text opens a binding that is also closed."""
    return text.count("{{") == len(re.findall(r"\{\{[a-z]+\.[a-z0-9_.]+\}\}", text))


@needs_pandoc
def test_a_move_and_a_rewording_in_one_import_both_land(project: Path, tmp_path: Path) -> None:
    """The reorder rewrote the file, then the rewordings were spliced at offsets taken before
    it. What came out was `{{lit.agency.withdrawnWhether the signal extends...`: a binding
    cut in half, a sentence gone, the co-author's edit lost - and `check` passed it."""
    from manuscript_guard.cli import main

    document = built(project)
    source = project / "manuscript" / "main.md"
    before = source.read_text(encoding="utf-8")
    rewordings = {
        "We analysed a synthetic": "We examined a synthetic",
        "the single event term": "the only event term",
        "The reporting odds ratio was computed": "The reporting odds ratio was then computed",
    }

    def edit(xml: str) -> str:
        tagged = tagged_xml(xml)
        moved = tagged[5]
        assert "was computed from a 2 x 2 table" in moved and "We analysed" in tagged[3]
        # Within the Methods: its third paragraph to its first. Reworded: the paragraph the
        # move lands on, one inside the span it shifts, and the moved paragraph itself - one
        # of them carrying bindings.
        xml = xml.replace(moved, "", 1).replace(tagged[3], moved + tagged[3], 1)
        for was, now in rewordings.items():
            xml = xml.replace(was, now, 1)
        return xml

    returned = rewrite(document, tmp_path / "moved.docx", edit)
    assert main(["import", str(returned), str(project), "--apply"]) == 0
    after = source.read_text(encoding="utf-8")

    reworded = before
    for was, now in rewordings.items():
        reworded = reworded.replace(was, now)
    expected = by_heading(reworded)
    methods = expected["# Methods"]
    moved = next(p for p in methods if p.startswith("The reporting odds ratio was then"))
    expected["# Methods"] = [moved] + [p for p in methods if p is not moved]
    assert by_heading(after) == expected, "every paragraph, edited, once, in its section"
    assert sorted(re.findall(r"\{\{[^}]*\}\}", after)) == sorted(
        re.findall(r"\{\{[^}]*\}\}", before)
    ), "every binding survives, whole"
    assert closed(after)


@needs_pandoc
def test_a_move_into_another_section_is_reported_not_applied(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Paragraph slots were filled per file in the order Word returned them, and headings are
    not slots. A Discussion paragraph moved to the top of the Introduction shifted every
    section in between by one: each lost its last paragraph to the next, "Whether the signal
    extends..." landed under Methods, and the command said "reordered 1 paragraph(s)". A
    section's paragraph count is not the import's to change, so the move is refused - and the
    rewording elsewhere in the same document still lands."""
    from manuscript_guard.cli import main

    document = built(project)
    source = project / "manuscript" / "main.md"
    before = source.read_text(encoding="utf-8")

    def edit(xml: str) -> str:
        tagged = tagged_xml(xml)
        # By its text: which blocks carry an identifier is a rule that changes, and a
        # position then names a different paragraph.
        moved = next(p for p in tagged if "Several limitations" in p)
        xml = xml.replace(moved, "", 1).replace(tagged[1], moved + tagged[1], 1)
        return xml.replace("asks whether", "asks again whether", 1)

    returned = rewrite(document, tmp_path / "across.docx", edit)
    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    after = source.read_text(encoding="utf-8")
    expected = before.replace("asks whether", "asks again whether")
    assert by_heading(after) == by_heading(expected), "every paragraph stays in its section"
    assert "different section" in capsys.readouterr().out


@needs_pandoc
def test_an_untouched_document_with_a_one_paragraph_file_is_unchanged(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A paragraph was "moved into a different file" when neither neighbour came from its own
    file - always true of a file holding one paragraph. An untouched document exited 1."""
    from manuscript_guard.cli import main

    (project / "manuscript" / "notes.md").write_text(
        "# Notes\n\nThe notes hold one paragraph only.\n", encoding="utf-8"
    )
    document = built(project)
    capsys.readouterr()
    assert main(["import", str(document), str(project)]) == 0
    assert "nothing came back" in capsys.readouterr().out


def test_a_paragraph_moved_into_another_file_is_not_applied(tmp_path: Path) -> None:
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import apply_plan, plan_import

    main_md, notes = tmp_path / "main.md", tmp_path / "notes.md"
    main_md.write_text("Main one.\n\nMain two.\n", encoding="utf-8")
    notes.write_text("Notes one.\n\nNotes two.\n", encoding="utf-8")
    known = {
        "m1": (main_md, "Main one.", 0),
        "m2": (main_md, "Main two.", 11),
        "n1": (notes, "Notes one.", 0),
        "n2": (notes, "Notes two.", 12),
    }
    sent = [Block((n,), known[n][1]) for n in known]
    returned = [sent[0], sent[2], sent[1], sent[3]]  # "Notes one." pasted into main's run

    plan = plan_import(known, sent, returned)
    assert plan.misplaced and set(plan.misplaced) <= {"n1", "m2"}
    apply_plan(known, plan)
    assert main_md.read_text(encoding="utf-8") == "Main one.\n\nMain two.\n"
    assert notes.read_text(encoding="utf-8") == "Notes one.\n\nNotes two.\n"


def test_a_deletion_beside_a_move_keeps_every_paragraph_in_its_section(tmp_path: Path) -> None:
    """A paragraph left in place travelled with the paragraph before it in the file - which,
    for the first paragraph of a section, is the last of the section before. Moved, that
    paragraph took it across the heading."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import apply_plan, plan_import

    path = tmp_path / "main.md"
    text = "# A\n\nA one.\n\nA two.\n\n# B\n\nB one.\n\nB two.\n"
    path.write_text(text, encoding="utf-8")
    known = {
        name: (path, words, text.index(words))
        for name, words in (("a1", "A one."), ("a2", "A two."), ("b1", "B one."), ("b2", "B two."))
    }
    heading_a, heading_b = Block((), "A"), Block((), "B")
    sent = [heading_a, Block(("a1",), "A one."), Block(("a2",), "A two."), heading_b,
            Block(("b1",), "B one."), Block(("b2",), "B two.")]
    # A's two paragraphs swapped; B's first deleted.
    returned = [heading_a, sent[2], sent[1], heading_b, sent[5]]

    plan = plan_import(known, sent, returned)
    assert plan.gone == ("b1",)
    apply_plan(known, plan)
    expected = "# A\n\nA two.\n\nA one.\n\n# B\n\nB one.\n\nB two.\n"
    assert path.read_text(encoding="utf-8") == expected


def _two_sections(tmp_path: Path):
    """One file: '# Intro' with two paragraphs, then '# Methods' with two."""
    from manuscript_guard.docxtext import Block

    path = tmp_path / "main.md"
    text = "# Intro\n\nIntro one.\n\nIntro two.\n\n# Methods\n\nMethods one.\n\nMethods two.\n"
    path.write_text(text, encoding="utf-8")
    words = {"i1": "Intro one.", "i2": "Intro two.", "m1": "Methods one.", "m2": "Methods two."}
    known = {name: (path, w, text.index(w)) for name, w in words.items()}
    blocks_ = {name: Block((name,), w) for name, w in words.items()}
    return path, text, known, blocks_, Block((), "Intro"), Block((), "Methods")


@pytest.mark.parametrize("landing", ["below-the-heading", "after-its-first-paragraph"])
def test_a_move_past_a_heading_is_reported_even_when_the_order_is_unchanged(
    tmp_path: Path, landing: str
) -> None:
    """Dragged from the end of the Introduction to just below the Methods heading, a
    paragraph keeps its place among the tagged paragraphs, so the order diff saw no move and
    the import said "nothing came back". Dragged one further, the diff broke its tie by
    calling the Methods paragraph the moved one, and the report blamed that."""
    from manuscript_guard.merge import apply_plan, plan_import

    path, text, known, b, intro, methods = _two_sections(tmp_path)
    sent = [intro, b["i1"], b["i2"], methods, b["m1"], b["m2"]]
    if landing == "below-the-heading":
        returned = [intro, b["i1"], methods, b["i2"], b["m1"], b["m2"]]
    else:
        returned = [intro, b["i1"], methods, b["m1"], b["i2"], b["m2"]]

    plan = plan_import(known, sent, returned)
    assert plan.misplaced == ("i2",)
    assert not plan.empty
    apply_plan(known, plan)
    assert path.read_text(encoding="utf-8") == text


#: What stands between two sections in the next tests, as sent: a block without an
#: identifier of each kind, or a paragraph held in place, or the end of a file.
_BOUNDING = {
    "heading": Block((), "Middle", role="heading", style="heading 1"),
    "table": Block(kind="table", key="the table"),
    "figure": Block(kind="figure", key="the figure"),
    "list item": Block((), "an item of a list", role="list", style="compact+item"),
    "quotation": Block((), "A quotation from the guideline.", role="quote", style="block text"),
    "anything else": Block((), "Lima, a line block.", style="line block"),
    "a held paragraph": Block(("h",), chr(0xA0)),
    "another file": None,
}


@pytest.mark.parametrize("between", list(_BOUNDING))
def test_a_move_past_what_bounds_a_section_is_reported_and_left_where_it_was(
    tmp_path: Path, between: str
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A move is applied only within its section."),
    its first sentence: Charlie dragged up past Bravo and past a heading, a table, a figure,
    a list item, a quotation, another block without an identifier, a paragraph held in
    place (a spacer written `&nbsp;`), or into another file, is reported as moved out of its
    section and left where it was."""
    from manuscript_guard.merge import apply_plan, plan_import

    words = {"a": "Alpha opens it.", "b": "Bravo follows.", "c": "Charlie sits here.",
             "d": "Delta closes it."}  # fmt: skip
    first, second = tmp_path / "main.md", tmp_path / "second.md"
    block = _BOUNDING[between]
    if between == "another file":
        first.write_text(f"{words['a']}\n\n{words['b']}\n", encoding="utf-8")
        second.write_text(f"{words['c']}\n\n{words['d']}\n", encoding="utf-8")
        place = {"a": first, "b": first, "c": second, "d": second}
        middle = []
    else:
        shown = {"heading": "# Middle", "table": "{{table.t}}", "figure": "{{figure.f}}",
                 "a held paragraph": "&nbsp;"}.get(between, block.text)  # fmt: skip
        first.write_text(
            f"{words['a']}\n\n{words['b']}\n\n{shown}\n\n{words['c']}\n\n{words['d']}\n",
            encoding="utf-8",
        )
        place = dict.fromkeys(words, first)
        middle = [block]
        if between == "a held paragraph":
            words["h"], place["h"] = "&nbsp;", first
    known = {
        n: (place[n], w, place[n].read_text(encoding="utf-8").index(w)) for n, w in words.items()
    }
    texts = {name: path.read_text(encoding="utf-8") for name, path in place.items()}
    b = {name: Block((name,), w) for name, w in words.items() if name != "h"}
    sent = [b["a"], b["b"], *middle, b["c"], b["d"]]
    plan = plan_import(known, sent, [b["a"], b["c"], b["b"], *middle, b["d"]])
    assert plan.misplaced == ("c",) and not plan.moved, plan
    apply_plan(known, plan)
    assert {name: path.read_text(encoding="utf-8") for name, path in place.items()} == texts


@pytest.mark.parametrize("change", ["edited", "deleted"])
def test_a_move_past_a_block_that_came_back_changed_is_not_seen_to_leave_its_section(
    tmp_path: Path, change: str
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A move is applied only within its section."): a
    quotation that came back edited or deleted is not among the blocks a move is read
    against, so a paragraph that crossed only it is not seen to leave its section. With the
    order of the paragraphs unchanged the move is not reported at all, and the quotation is
    listed. With it changed, past the deleted quotation the paragraph goes to the edge of its
    own section in the .md; past the edited one, new text in its section, it is held where it
    was. A table that cannot be found is no such block either: it is reported, and a move past
    it is not, where past the table as sent the same move is."""
    from dataclasses import replace

    from manuscript_guard.merge import apply_plan, plan_import

    words = {"a": "Alpha opens it.", "b": "Bravo follows.", "c": "Charlie sits here.",
             "d": "Delta closes it.", "e": "Echo is last."}  # fmt: skip
    quote = Block((), "A quotation.", role="quote", style="block text")
    path = tmp_path / "main.md"
    text = "# One\n\n" + "\n\n".join([words["a"], words["b"], "> A quotation.", words["c"],
                                      words["d"], words["e"]]) + "\n"  # fmt: skip
    path.write_text(text, encoding="utf-8")
    known = {name: (path, w, text.index(w)) for name, w in words.items()}
    b = {name: Block((name,), w) for name, w in words.items()}
    sent = [_heading("One"), b["a"], b["b"], quote, b["c"], b["d"], b["e"]]
    back = [replace(quote, text="A quotation, edited.")] if change == "edited" else []
    # Charlie dragged above the quotation: the order of the paragraphs is unchanged.
    plan = plan_import(known, sent, [*sent[:3], b["c"], *back, b["d"], b["e"]])
    assert not plan.misplaced and not plan.moved and not plan.withheld, plan
    assert plan.vanished == (quote.text,)
    assert plan.unidentified == (("A quotation, edited.",) if change == "edited" else ())
    # Echo dragged above it: the order changed.
    plan = plan_import(known, sent, [*sent[:3], b["e"], *back, b["c"], b["d"]])
    assert not plan.misplaced, plan
    if change == "deleted":
        assert [name for name, _was, _now in plan.moved] == ["e"] and not plan.withheld
        apply_plan(known, plan)
        assert path.read_text(encoding="utf-8") == text.replace(
            f"{words['c']}\n\n{words['d']}\n\n{words['e']}", f"{words['e']}\n\n{words['c']}\n\n"
            f"{words['d']}"
        )
    else:
        assert plan.withheld == ("e",) and not plan.moved

    table = Block(kind="table", key="the table")
    sent = [_heading("One"), b["a"], b["b"], table, b["c"], b["d"]]
    others = [Block(kind="table", key="a cell corrected"), Block(kind="table", key="pasted")]
    plan = plan_import(known, sent, [*sent[:3], b["c"], *others, b["d"]])
    assert plan.lost == ("table",) and not plan.misplaced and not plan.moved, plan
    plan = plan_import(known, sent, [*sent[:3], b["c"], table, b["d"]])
    assert plan.misplaced == ("c",)


def test_text_pandoc_renders_between_two_paragraphs_of_a_section_is_no_boundary(
    tmp_path: Path,
) -> None:
    """Only a heading, table or figure between two sections marks where one ends. An untagged
    paragraph inside a section - display maths, say - must not make an untouched document
    look moved."""
    from manuscript_guard.merge import plan_import

    _path, _text, known, b, intro, methods = _two_sections(tmp_path)
    from manuscript_guard.docxtext import Block

    sent = [intro, b["i1"], Block((), "x = 1"), b["i2"], methods, b["m1"], b["m2"]]
    assert plan_import(known, sent, list(sent)).empty


def test_a_figure_reads_as_a_block_of_its_own(tmp_path: Path) -> None:
    """A figure reaches Word as a paragraph holding a picture and no text. Read as an empty
    paragraph, it was no boundary at all, and a move past it went unseen."""
    from manuscript_guard.docxtext import blocks as read

    body = (
        '<w:p><w:bookmarkStart w:id="1" w:name="mg-p-main-1"/><w:bookmarkEnd w:id="1"/>'
        "<w:r><w:t>Alpha.</w:t></w:r></w:p>"
        "<w:p><w:r><w:drawing/></w:r></w:p>"
    )
    document = tmp_path / "figure.docx"
    with zipfile.ZipFile(document, "w") as archive:
        archive.writestr(
            "word/document.xml",
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/'
            f'main"><w:body>{body}</w:body></w:document>',
        )
    found = read(document)
    assert [(b.names, b.table) for b in found] == [(("mg-p-main-1",), False), ((), True)]


@pytest.mark.parametrize("dragged", ["beta", "alpha"])
def test_a_move_past_a_figure_is_reported_not_applied(tmp_path: Path, dragged: str) -> None:
    """Dragged below the figure, Beta was dropped with "nothing came back"; Alpha was
    applied as "Beta / Alpha / figure", neither the original order nor the co-author's."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import apply_plan, plan_import

    path = tmp_path / "main.md"
    text = "Alpha.\n\nBeta.\n\n{{figure.forest}}\n\nGamma.\n"
    path.write_text(text, encoding="utf-8")
    known = {n: (path, w, text.index(w)) for n, w in (("alpha", "Alpha."), ("beta", "Beta."),
                                                      ("gamma", "Gamma."))}
    b = {n: Block((n,), known[n][1]) for n in known}
    figure = Block(kind="figure")
    sent = [b["alpha"], b["beta"], figure, b["gamma"]]
    others = [b[n] for n in ("alpha", "beta") if n != dragged]
    returned = [*others, figure, b[dragged], b["gamma"]]

    plan = plan_import(known, sent, returned)
    assert plan.misplaced == (dragged,)
    apply_plan(known, plan)
    assert path.read_text(encoding="utf-8") == text


def test_a_paragraph_that_reaches_word_in_parts_is_not_reworded(tmp_path: Path) -> None:
    """Display maths splits a paragraph: pandoc renders "Before $$y = z$$ after." as three
    Word paragraphs, and only the first carries the identifier. Its rewording was merged over
    the whole source paragraph, deleting the equation and everything after it."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import plan_import

    path = tmp_path / "main.md"
    text = "Alpha text here.\n\nBeta text here.\n"
    path.write_text(text, encoding="utf-8")
    known = {"a": (path, "Alpha text here.", 0), "b": (path, "Beta text here.", 18)}
    tail = Block((), "and the rest of it.")
    sent = [Block(("a",), "Alpha text"), tail, Block(("b",), "Beta text here.")]
    returned = [Block(("a",), "Alpha text, reworded"), tail, sent[2]]
    plan = plan_import(known, sent, returned)
    assert not plan.merged
    assert [refusal.name for refusal in plan.refused] == ["a"]


def test_text_typed_where_a_paragraph_renders_nothing_is_not_merged(tmp_path: Path) -> None:
    """An HTML comment is tagged and reaches Word as an empty line. Text typed on it replaced
    the comment's first half, `<!--` included, and the second half built into the Methods."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import apply_plan, plan_import

    path = tmp_path / "main.md"
    comment = "<!--\nA note to self.\n"
    text = f"Before.\n\n{comment}\nStill hidden.\n-->\n"
    path.write_text(text, encoding="utf-8")
    known = {"p": (path, "Before.", 0), "c": (path, comment.strip(), text.index("<!--"))}
    sent = [Block(("p",), "Before."), Block(("c",), "")]
    plan = plan_import(known, sent, [sent[0], Block(("c",), "We also checked it.")])
    assert not plan.merged and [r.name for r in plan.refused] == ["c"]
    apply_plan(known, plan)
    assert path.read_text(encoding="utf-8") == text


# ------------------------------------------------- what no move may carry anything across


@pytest.mark.parametrize("dragged", ["into-it", "out-past-it"])
def test_a_move_beside_a_comment_across_a_blank_line_leaves_the_comment_whole(
    tmp_path: Path, dragged: str
) -> None:
    """An HTML comment with a blank line in it is two paragraphs of source. The first is
    tagged and reaches Word as an empty line; the second never reaches Word at all. The first
    was a slot like any other, so a move around it moved half a comment: a paragraph dragged
    below the empty line landed inside the comment and vanished from the build, and one
    dragged above it put the comment's halves the wrong way round and printed them."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import apply_plan, plan_import

    paragraphs = {
        "a": "Alpha comes first.",
        "b": "Beta comes second.",
        "c1": "<!--\nA note to self,",
        "c2": "carried on past a blank line.\n-->",
        "d": "Delta comes last.",
    }
    path, known = source_of(tmp_path, paragraphs)
    before = path.read_text(encoding="utf-8")
    b = {name: Block((name,), paragraphs[name]) for name in ("a", "b", "d")}
    empty = Block(("c1",), "")
    sent = [b["a"], b["b"], empty, b["d"]]
    if dragged == "into-it":
        returned, crossed = [b["a"], empty, b["b"], b["d"]], "b"
    else:
        returned, crossed = [b["a"], b["b"], b["d"], empty], "d"

    plan = plan_import(known, sent, returned)
    assert plan.misplaced == (crossed,)
    apply_plan(known, plan)
    assert path.read_text(encoding="utf-8") == before


def test_a_paragraph_a_comment_runs_on_from_is_neither_moved_nor_merged(tmp_path: Path) -> None:
    """A comment opened inside a paragraph and closed past a blank line takes the next
    paragraph of source into itself. Moved, the opening travelled and the closing stayed, so
    whatever landed in its slot was swallowed by the comment."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import apply_plan, plan_import

    paragraphs = {
        "a": "Alpha comes first.",
        "b": "Beta opens a note <!-- that runs on",
        "c": "past a blank line --> and Beta ends.",
        "d": "Delta comes last.",
    }
    path, known = source_of(tmp_path, paragraphs)
    before = path.read_text(encoding="utf-8")
    alpha, delta = Block(("a",), paragraphs["a"]), Block(("d",), paragraphs["d"])
    beta = Block(("b",), "Beta opens a note and Beta ends.")
    sent = [alpha, beta, delta]

    moved = plan_import(known, sent, [beta, alpha, delta])
    assert moved.misplaced == ("a",)
    apply_plan(known, moved)
    assert path.read_text(encoding="utf-8") == before

    reworded = plan_import(known, sent, [alpha, Block(("b",), "Beta now ends."), delta])
    assert not reworded.merged and [r.name for r in reworded.refused] == ["b"]


def _fenced(tmp_path: Path):
    """A div whose last paragraph runs straight on into the closing fence."""
    from manuscript_guard.docxtext import Block

    paragraphs = {
        "open": "::: {.note}\nAlpha, first inside the div.",
        "z": "Zeta, last inside the div.\n:::",
        "o": "Omega, after the div.",
    }
    path, known = source_of(tmp_path, paragraphs)
    del known["open"]  # it opens with a fence, so it carries no identifier
    sent = [
        Block((), "Alpha, first inside the div."),
        Block(("z",), "Zeta, last inside the div."),
        Block(("o",), "Omega, after the div."),
    ]
    return path, known, sent


def test_the_last_paragraph_of_a_div_is_not_reworded_over_its_closing_fence(
    tmp_path: Path,
) -> None:
    """With no blank line before it, the `:::` closing a div is part of the div's last
    paragraph of source, and Word shows only the paragraph. A rewording was written over both,
    and on the next build the div ran to the end of the document."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import apply_plan, plan_import

    path, known, sent = _fenced(tmp_path)
    before = path.read_text(encoding="utf-8")
    returned = [sent[0], Block(("z",), "Zeta, now the last one inside the div."), sent[2]]

    plan = plan_import(known, sent, returned)
    assert not plan.merged
    assert [r.name for r in plan.refused] == ["z"]
    assert any("fence" in line for line in plan.refused[0].why)
    apply_plan(known, plan)
    assert path.read_text(encoding="utf-8") == before


def test_no_move_carries_a_fence_line_with_it(tmp_path: Path) -> None:
    """The closing fence travelled with the paragraph it is glued to, so a paragraph moved
    across it changed which paragraphs the div holds."""
    from manuscript_guard.merge import apply_plan, plan_import

    path, known, sent = _fenced(tmp_path)
    before = path.read_text(encoding="utf-8")

    plan = plan_import(known, sent, [sent[0], sent[2], sent[1]])
    assert plan.misplaced == ("o",)
    apply_plan(known, plan)
    assert path.read_text(encoding="utf-8") == before


def _held_between_headings(tmp_path: Path):
    """'# A' holding a div whose last paragraph runs into its fence, then a comment across a
    blank line; '# B' holding two paragraphs."""
    from manuscript_guard.docxtext import Block

    path = tmp_path / "main.md"
    text = (
        "# A\n\n::: {.note}\nAlpha, inside the div.\n\nZeta, last inside the div.\n:::\n\n"
        "<!--\nA note,\n\ncarried on.\n-->\n\n# B\n\nBeta one.\n\nBeta two.\n"
    )
    path.write_text(text, encoding="utf-8")
    words = {
        "z": "Zeta, last inside the div.\n:::",
        "c1": "<!--\nA note,",
        "c2": "carried on.\n-->",
        "b1": "Beta one.",
        "b2": "Beta two.",
    }
    known = {name: (path, w, text.index(w)) for name, w in words.items()}
    b = {
        "z": Block(("z",), "Zeta, last inside the div."),
        "c1": Block(("c1",), ""),
        "b1": Block(("b1",), "Beta one."),
        "b2": Block(("b2",), "Beta two."),
    }
    heading_a, heading_b = Block((), "A"), Block((), "B")
    alpha = Block((), "Alpha, inside the div.")
    sent = [heading_a, alpha, b["z"], b["c1"], heading_b, b["b1"], b["b2"]]
    return path, text, known, b, heading_a, alpha, heading_b, sent


@pytest.mark.parametrize(
    "dragged", ["fenced-below-the-next-heading", "fenced-to-the-end", "empty-line-elsewhere"]
)
def test_a_paragraph_held_in_place_that_was_dragged_is_reported(
    tmp_path: Path, dragged: str
) -> None:
    """A paragraph held in place took part in the ordering as an anonymous anchor, and was
    dropped from the moves as well. Dragged past a heading, it was dropped without a word:
    "nothing came back", exit 0. Dragged to the end of the next section, the paragraph it
    passed was reported as reordered, and nothing was written."""
    from manuscript_guard.merge import apply_plan, plan_import

    path, text, known, b, heading_a, alpha, heading_b, sent = _held_between_headings(tmp_path)
    if dragged == "fenced-below-the-next-heading":
        returned, crossed = [heading_a, alpha, b["c1"], heading_b, b["z"], b["b1"], b["b2"]], "z"
    elif dragged == "fenced-to-the-end":
        returned, crossed = [heading_a, alpha, b["c1"], heading_b, b["b1"], b["b2"], b["z"]], "z"
    else:
        returned, crossed = [heading_a, alpha, b["z"], heading_b, b["b1"], b["c1"], b["b2"]], "c1"

    plan = plan_import(known, sent, returned)
    assert plan.misplaced == (crossed,)
    assert not plan.moved, "nothing is reported as reordered that will not be"
    apply_plan(known, plan)
    assert path.read_text(encoding="utf-8") == text


def test_a_split_beside_a_paragraph_held_in_place_is_still_refused(tmp_path: Path) -> None:
    """A paragraph that reaches Word in parts was recognised by untagged text between it and
    the next paragraph of its section. A paragraph held in place is a section of its own, so a
    one-line comment after it hid the split, and a rewording of the first part deleted the
    rest: a definition, or a box written as an HTML div."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import apply_plan, plan_import

    paragraphs = {"a": "Alpha text here and the rest of it.", "c": "<!-- a note -->"}
    path, known = source_of(tmp_path, paragraphs)
    before = path.read_text(encoding="utf-8")
    sent = [Block(("a",), "Alpha text here"), Block((), "and the rest of it."), Block(("c",), "")]
    returned = [Block(("a",), "Alpha text here, reworded"), sent[1], sent[2]]

    plan = plan_import(known, sent, returned)
    assert not plan.merged and [r.name for r in plan.refused] == ["a"]
    apply_plan(known, plan)
    assert path.read_text(encoding="utf-8") == before


def test_a_comment_whose_continuation_opens_with_a_heading_is_not_split_by_a_move(
    tmp_path: Path,
) -> None:
    """A paragraph opening a comment was held only when the part of the comment after the
    blank line was the very next paragraph of source. A heading inside the comment came
    between them, and swapping the paragraph with the one before it wrote that one inside the
    comment, exit 0."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import apply_plan, plan_import

    path = tmp_path / "main.md"
    text = (
        "# Intro\n\nFirst paragraph.\n\nSecond paragraph. <!-- an earlier draft:\n\n"
        "## Earlier background\n\nIt read differently.\n-->\n\n# Methods\n\nMethods one.\n"
    )
    path.write_text(text, encoding="utf-8")
    words = {
        "p1": "First paragraph.",
        "p2": "Second paragraph. <!-- an earlier draft:",
        "hidden": "It read differently.\n-->",
        "m1": "Methods one.",
    }
    known = {name: (path, w, text.index(w)) for name, w in words.items()}
    intro, methods = Block((), "Intro"), Block((), "Methods")
    p1, p2 = Block(("p1",), "First paragraph."), Block(("p2",), "Second paragraph.")
    m1 = Block(("m1",), "Methods one.")

    plan = plan_import(known, [intro, p1, p2, methods, m1], [intro, p2, p1, methods, m1])
    assert plan.misplaced == ("p1",)
    apply_plan(known, plan)
    assert path.read_text(encoding="utf-8") == text


@pytest.mark.parametrize(
    "glued",
    [
        "Zeta, last inside the box.\n</div>",
        "Zeta, last inside the minipage.\n\\end{minipage}",
        "Odds ratio\n:   The odds of the event among the exposed.",
        "A heading written underlined\n============================",
    ],
    ids=["html-block", "latex-environment", "definition", "setext-heading"],
)
def test_a_line_that_opens_or_closes_a_block_is_never_merged_or_moved_away(
    tmp_path: Path, glued: str
) -> None:
    """Only `:::` and code fences were recognised. A `</div>` written directly under a
    box's last paragraph was deleted with a rewording of it, and the box ran to the end of the
    document, exit 0; so would a LaTeX environment's end, a definition, or a heading's
    underline, all of which Word shows apart from the paragraph."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import apply_plan, plan_import

    path, known = source_of(tmp_path, {"z": glued, "o": "Omega, after it."})
    before = path.read_text(encoding="utf-8")
    first = glued.split("\n")[0]
    sent = [Block(("z",), first), Block(("o",), "Omega, after it.")]

    reworded = plan_import(known, sent, [Block(("z",), first + " Indeed."), sent[1]])
    assert not reworded.merged and [r.name for r in reworded.refused] == ["z"]
    moved = plan_import(known, sent, [sent[1], sent[0]])
    assert moved.misplaced == ("o",)
    apply_plan(known, moved)
    assert path.read_text(encoding="utf-8") == before


#: Blocks the tagging rules give no identifier, which an edit in Word is only listed for.
_HELD_UNTAGGED = {
    "a comment": "<!-- a comment -->",
    "a page break": "\\newpage",
    "a comment closing past it": "Text with <!-- an opened comment\n\nthat closes here -->",
    "display maths": "The model is $$y = a$$ here.",
    "a fence under it": "Text over a fence.\n```\ncode\n```",
    "a closing div under it": "Text over a close.\n</div>",
    "a definition under it": "Text over a definition.\n: a definition",
}

#: Paragraphs still tagged and held in place: their source, what Word shows, a rewording,
#: and what the refusal of it says.
_HELD_TAGGED = {
    "a spacer written &nbsp;": ("&nbsp;", " ", "Text typed.", "renders nothing"),
    "a spacer written as an escaped space": ("\\ ", " ", "Text typed.", "renders nothing"),
    "an unmatched end of a table": (
        "Gamma paragraph here.\n\\end{table}", "Gamma paragraph here. \\end{table}",
        "Gamma paragraph is here. \\end{table}", "a line directly under it",
    ),
    "a line opening ': ' below the second": (
        "Gamma paragraph here.\nand a second line.\n: not a definition",
        "Gamma paragraph here. and a second line. : not a definition",
        "Gamma paragraph is here. and a second line. : not a definition",
        "a line directly under it",
    ),
    "a fence indented four spaces": (
        "Gamma paragraph here.\n    :::", "Gamma paragraph here. :::",
        "Gamma paragraph is here. :::", "a line directly under it",
    ),
    "a comment that never closes": (
        "Gamma has <!-- an open comment", "Gamma has", "Gamma had", "that nothing in the .md",
    ),
}  # fmt: skip


@pytest.mark.parametrize("held", [*_HELD_UNTAGGED, *_HELD_TAGGED])
def test_a_paragraph_held_by_its_source_is_left_untagged_or_neither_reworded_nor_moved(
    tmp_path: Path, held: str
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A paragraph is held in place by its source, not
    by what the co-author meant."), what is held. A comment, a `\\newpage`, a paragraph
    holding a comment that closes past it or display maths, and one with a fence, `</div>`
    or a definition directly under it carry no identifier, and an edit to one is listed
    with the paragraphs without one. A spacer written `&nbsp;` or
    `\\ `, a paragraph over an unmatched `\\end{table}`, a line opening `: ` below its
    second line or a `:::` indented four spaces, and one with a `<!--` that never closes are
    tagged and held: a rewording is refused, and a swap with the paragraph after it is
    reported, not applied."""
    from manuscript_guard.merge import apply_plan, plan_import
    from manuscript_guard.roundtrip import tag

    alpha, omega = "Alpha before.", "Omega after."
    if held in _HELD_UNTAGGED:
        tagged = tag(f"{alpha}\n\n{_HELD_UNTAGGED[held]}\n\n{omega}\n", "main.md")
        assert tagged.count("[]{#mg-p-") == 2, tagged
        if held == "a fence under it":
            # An edit to it is listed with the paragraphs without an identifier.
            path, known = source_of(tmp_path, {"a": alpha, "o": omega})
            prose = Block((), "Text over a fence.")
            sent = [Block(("a",), alpha), prose, Block(("o",), omega)]
            edited = Block((), "Text over a fence, edited in Word.")
            plan = plan_import(known, sent, [sent[0], edited, sent[2]])
            assert edited.text in plan.unidentified and prose.text in plan.vanished, plan
            assert not plan.merged and not plan.refused
        return
    source, shown, reworded, why = _HELD_TAGGED[held]
    tagged = tag(f"{alpha}\n\n{source}\n\n{omega}\n", "main.md")
    assert tagged.count("[]{#mg-p-") == 3, tagged
    path, known = source_of(tmp_path, {"a": alpha, "h": source, "o": omega})
    before = path.read_text(encoding="utf-8")
    sent = [Block(("a",), alpha), Block(("h",), shown), Block(("o",), omega)]
    plan = plan_import(known, sent, [sent[0], Block(("h",), reworded), sent[2]])
    assert [refusal.name for refusal in plan.refused] == ["h"] and not plan.merged, plan
    assert why in plan.refused[0].why[0]
    plan = plan_import(known, sent, [sent[0], sent[2], sent[1]])
    assert plan.misplaced == ("o",) and not plan.moved, plan
    apply_plan(known, plan)
    assert path.read_text(encoding="utf-8") == before


@pytest.mark.parametrize("between", ["<!-- a note -->", "\\newpage", "nothing"])
def test_a_comment_or_a_page_break_still_ends_a_section(tmp_path: Path, between: str) -> None:
    """A known gap (DESIGN.md, Known gaps, "A paragraph is held in place by its source, not
    by what the co-author meant."): a comment or a `\\newpage` ends a section though Word
    shows nothing there, so a swap of the two paragraphs around one is reported, not
    applied. With nothing between them, the swap is applied."""
    from manuscript_guard.merge import plan_import

    words = ["Alpha.", "Bravo.", "Charlie.", "Delta."]
    path = tmp_path / "main.md"
    text = "\n\n".join(words[:2] + ([] if between == "nothing" else [between]) + words[2:]) + "\n"
    path.write_text(text, encoding="utf-8")
    known = {name: (path, w, text.index(w)) for name, w in zip("abcd", words, strict=True)}
    sent = [Block((name,), w) for name, w in zip("abcd", words, strict=True)]
    plan = plan_import(known, sent, [sent[0], sent[2], sent[1], sent[3]])
    if between == "nothing":
        assert [name for name, _was, _now in plan.moved] == ["c"] and not plan.misplaced, plan
    else:
        assert plan.misplaced == ("c",) and not plan.moved, plan


@pytest.mark.parametrize("dragged", ["past one", "past two", "past a heading"])
def test_a_held_paragraph_dragged_past_one_names_that_one(tmp_path: Path, dragged: str) -> None:
    """A known gap (DESIGN.md, Known gaps, "A paragraph is held in place by its source, not
    by what the co-author meant."): a co-author who drags a held paragraph - a spacer - past
    the one paragraph beside it sees that paragraph reported as moved; dragged past two, or
    past a heading, the held paragraph itself is reported."""
    from manuscript_guard.merge import plan_import

    one, two = _heading("One"), _heading("Two")
    words = {"a": "Alpha.", "h": "&nbsp;", "b": "Bravo.", "c": "Charlie.", "d": "Delta."}
    b = {n: Block((n,), " " if n == "h" else w) for n, w in words.items()}
    # The spacer stands after Alpha, or, to be dragged past the heading, just before it.
    order = ["a", "b", "c", "h", "d"] if dragged == "past a heading" else ["a", "h", "b", "c", "d"]
    parts = [words[n] for n in order]
    path = tmp_path / "main.md"
    text = "# One\n\n" + "\n\n".join([*parts[:4], "# Two", parts[4]]) + "\n"
    path.write_text(text, encoding="utf-8")
    known = {name: (path, w, text.index(w)) for name, w in words.items()}
    sent = [one, *(b[n] for n in order[:4]), two, b[order[4]]]
    back = {
        "past one": [one, b["a"], b["b"], b["h"], b["c"], two, b["d"]],
        "past two": [one, b["a"], b["b"], b["c"], b["h"], two, b["d"]],
        "past a heading": [one, b["a"], b["b"], b["c"], two, b["h"], b["d"]],
    }[dragged]
    plan = plan_import(known, sent, back)
    assert plan.misplaced == (("b",) if dragged == "past one" else ("h",)), plan
    assert not plan.moved


@pytest.mark.parametrize(
    "written",
    [
        "See [the file](http://e.org/a`b) <!-- open, then `x` here",
        "See <http://e.org/a`b> <!-- open, then `x` here",
        "Let $a`b$ hold <!-- open, then `x` here",
        'See <span title="a`b">it</span> <!-- open, then `x` here',
    ],
    ids=["a-link-s-address", "an-autolink", "inline-maths", "an-html-attribute"],
)
def test_a_backtick_where_pandoc_reads_none_can_hide_a_comment_from_bare(
    tmp_path: Path, written: str
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A paragraph is held in place by its source, not
    by what the co-author meant."), its last sentence: `_bare` sets code spans aside, and a
    backtick in a link's address, an autolink, inline maths or an HTML attribute is taken
    for one that opens a span closed further on, so a `<!--` opened after it is not seen
    and the paragraph is not held as one that opens a comment. Without that backtick it is."""
    from manuscript_guard.merge import _bare, _held_in_place

    path = tmp_path / "main.md"
    for text, seen in ((written, False), (written.replace("a`b", "ab"), True)):
        path.write_text(text + "\n", encoding="utf-8")
        assert ("<!--" in _bare(text)[0]) is seen, text
        held = _held_in_place({"p": (path, text, 0)}, {"p": "See it, then x here."})
        assert (held.get("p") == "runs-on") is seen, (text, held)


WORDML = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
RELS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
DRAWINGML = "http://schemas.openxmlformats.org/drawingml/2006/main"
OMML = "http://schemas.openxmlformats.org/officeDocument/2006/math"


def word_document(path: Path, body: str, pictures: dict[str, bytes] | None = None) -> Path:
    """A minimal .docx: `body`, and each picture stored under its relationship id."""
    pictures = pictures or {}
    rels = "".join(
        f'<Relationship Id="{rid}" Type="{RELS}/image" Target="media/{rid}.png"/>'
        for rid in pictures
    )
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            "word/document.xml",
            f'<w:document xmlns:w="{WORDML}" xmlns:r="{RELS}" xmlns:a="{DRAWINGML}" '
            f'xmlns:m="{OMML}">'
            f"<w:body>{body}</w:body></w:document>",
        )
        archive.writestr(
            "word/_rels/document.xml.rels",
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/'
            f'relationships">{rels}</Relationships>',
        )
        for rid, data in pictures.items():
            archive.writestr(f"word/media/{rid}.png", data)
    return path


def _picture(rid: str) -> str:
    return f'<w:p><w:r><w:drawing><a:blip r:embed="{rid}"/></w:drawing></w:r></w:p>'


def test_a_figure_is_known_by_its_picture_and_a_table_by_what_it_holds(tmp_path: Path) -> None:
    """Tables and figures were one kind, told apart by position alone and only while their
    total was unchanged. A figure is known by the picture it shows, which survives Word
    renaming the file inside the package; a picture pasted in is a different one."""
    from manuscript_guard.docxtext import blocks as read

    table = "<w:tbl><w:tr><w:tc><w:p><w:r><w:t>426</w:t></w:r></w:p></w:tc></w:tr></w:tbl>"
    sent = read(
        word_document(tmp_path / "sent.docx", _picture("rId7") + table, {"rId7": b"forest"})
    )
    # Saved by Word, which renumbers and renames what the package holds; a picture pasted in.
    back = read(
        word_document(
            tmp_path / "back.docx",
            _picture("rId3") + _picture("rId4") + table,
            {"rId3": b"a pasted photograph", "rId4": b"forest"},
        )
    )

    assert [b.kind for b in sent] == ["figure", "table"]
    assert [b.kind for b in back] == ["figure", "figure", "table"]
    assert all(b.table for b in back), "neither is prose"
    assert back[1].key == sent[0].key != back[0].key
    assert back[2].key == sent[1].key


def _figure_and_table(tmp_path: Path):
    """'Alpha.', a table, 'Beta.' and 'Gamma.', a figure, 'Delta.': three sections."""
    from manuscript_guard.docxtext import Block

    path = tmp_path / "main.md"
    text = "Alpha.\n\n{{table.t}}\n\nBeta.\n\nGamma.\n\n{{figure.f}}\n\nDelta.\n"
    path.write_text(text, encoding="utf-8")
    words = {"alpha": "Alpha.", "beta": "Beta.", "gamma": "Gamma.", "delta": "Delta."}
    known = {name: (path, w, text.index(w)) for name, w in words.items()}
    b = {name: Block((name,), w) for name, w in words.items()}
    return path, text, known, b, Block(kind="table", key="t"), Block(kind="figure", key="f")


@pytest.mark.parametrize("change", ["a-table-deleted", "a-picture-pasted"])
def test_a_move_past_a_figure_is_seen_when_the_tables_and_figures_changed(
    tmp_path: Path, change: str
) -> None:
    """Tables and figures were matched by position only while their total was unchanged. A
    co-author who deleted a table or pasted in any picture turned every one of them off, and a
    paragraph dragged below a figure, which keeps its place among the paragraphs, came back
    as "nothing came back"."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import apply_plan, plan_import

    path, text, known, b, table, figure = _figure_and_table(tmp_path)
    sent = [b["alpha"], table, b["beta"], b["gamma"], figure, b["delta"]]
    dragged = [b["beta"], figure, b["gamma"], b["delta"]]  # Gamma below the figure
    if change == "a-table-deleted":
        returned = [b["alpha"], *dragged]
    else:
        returned = [b["alpha"], Block(kind="figure", key="pasted"), table, *dragged]

    plan = plan_import(known, sent, returned)
    assert plan.misplaced == ("gamma",)
    assert plan.lost == (("table",) if change == "a-table-deleted" else ())
    apply_plan(known, plan)
    assert path.read_text(encoding="utf-8") == text


def test_a_figure_word_stored_differently_is_still_that_figure(tmp_path: Path) -> None:
    """A picture Word re-encoded no longer matches by what it holds. With as many figures back
    as were sent, it is still that figure, by its place among them."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import plan_import

    _path, _text, known, b, table, _figure = _figure_and_table(tmp_path)
    figure, stored = Block(kind="figure", key="f"), Block(kind="figure", key="re-encoded")
    sent = [b["alpha"], table, b["beta"], b["gamma"], figure, b["delta"]]
    untouched = [b["alpha"], table, b["beta"], b["gamma"], stored, b["delta"]]
    assert plan_import(known, sent, untouched).empty

    dragged = [b["alpha"], table, b["beta"], stored, b["gamma"], b["delta"]]
    assert plan_import(known, sent, dragged).misplaced == ("gamma",)


def test_a_table_or_figure_that_did_not_come_back_is_reported(tmp_path: Path) -> None:
    """A deleted table is an edit the import does not apply, and every move past it goes
    unseen. It said "nothing came back"."""
    from manuscript_guard.merge import plan_import

    _path, _text, known, b, table, figure = _figure_and_table(tmp_path)
    sent = [b["alpha"], table, b["beta"], b["gamma"], figure, b["delta"]]
    plan = plan_import(known, sent, [b["alpha"], b["beta"], b["gamma"], figure, b["delta"]])
    assert plan.lost == ("table",)
    assert not plan.empty


def _two_headed_sections(tmp_path: Path):
    """'# Results': 'Alpha.', a captioned table, 'Beta.' and a figure; '# Funding': 'Gamma.'."""
    from manuscript_guard.docxtext import Block

    path = tmp_path / "main.md"
    text = (
        "# Results\n\nAlpha.\n\n{{table.t}}\n\nBeta.\n\n{{figure.f}}\n\n"
        "# Funding\n\nGamma.\n"
    )
    path.write_text(text, encoding="utf-8")
    words = {"alpha": "Alpha.", "beta": "Beta.", "gamma": "Gamma."}
    known = {name: (path, w, text.index(w)) for name, w in words.items()}
    b = {name: Block((name,), w) for name, w in words.items()}
    b.update(
        results=Block((), "Results"),
        caption=Block((), "Table 1: counts."),
        table=Block(kind="table", key="t"),
        figure=Block(kind="figure", key="f"),
        funding=Block((), "Funding"),
    )
    order = ["results", "alpha", "caption", "table", "beta", "figure", "funding", "gamma"]
    return path, text, known, b, [b[n] for n in order]


@pytest.mark.parametrize("deleted", ["table", "figure"])
def test_a_deletion_is_reported_when_another_of_its_kind_is_pasted_elsewhere(
    tmp_path: Path, deleted: str
) -> None:
    """With as many of a kind back as were sent, the unmatched were paired by their place
    among that kind, wherever they were. A table deleted from the Results and another pasted
    into the Funding were taken for one table, and the deletion said "nothing came back"."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import plan_import

    _path, _text, known, b, sent = _two_headed_sections(tmp_path)
    pasted = Block(kind=deleted, key="pasted from elsewhere")
    returned = [block for block in sent if block is not b[deleted]] + [pasted]
    plan = plan_import(known, sent, returned)
    assert plan.lost == (deleted,)


@pytest.mark.parametrize("kind", ["table", "figure", "equation"])
def test_a_table_figure_or_equation_is_paired_by_its_place_within_its_stretch(
    tmp_path: Path, kind: str
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A table, figure or equation is recognised by what
    it holds, and failing that by its place."): with as many of its kind in the stretch
    between two headings, one edited in place, or one deleted while another is pasted into
    the same stretch, is taken for it, and nothing is reported lost. With one more of its kind
    in the stretch it is not found. A copy pasted a second time into its own stretch matches
    neither copy and is reported not found; one pasted into another section is new content,
    and nothing at all is reported."""
    from manuscript_guard.merge import plan_import

    _path, _text, known, b, sent = _two_headed_sections(tmp_path)
    if kind == "equation":
        equation = Block(kind="equation", key="e")
        sent = [equation if block is b["figure"] else block for block in sent]
        b["equation"] = sent[5]
    own = b[kind]
    other = Block(kind=kind, key="another")

    def returned(*inserted: Block, at: int = 5, without: bool = True) -> list[Block]:
        kept = [block for block in sent if not (without and block is own)]
        return kept[:at] + list(inserted) + kept[at:]

    head = 4 if kind == "table" else 5
    assert not plan_import(known, sent, returned(other, at=head - 1)).lost
    assert not plan_import(known, sent, returned(other, at=head)).lost
    assert plan_import(known, sent, returned(other, other, at=head)).lost == (kind,)
    twice = returned(own, at=head, without=False)
    assert plan_import(known, sent, twice).lost == (kind,)
    elsewhere = [*sent, own]
    assert plan_import(known, sent, elsewhere).empty


def test_a_figure_stored_anew_is_found_in_its_place_when_a_photograph_is_pasted_elsewhere(
    tmp_path: Path,
) -> None:
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import plan_import

    _path, _text, known, b, sent = _two_headed_sections(tmp_path)
    stored = Block(kind="figure", key="re-encoded")
    photo = Block(kind="figure", key="photo")
    head = [b["results"], b["alpha"], b["caption"], b["table"]]
    tail = [b["funding"], photo, b["gamma"]]
    assert not plan_import(known, sent, [*head, b["beta"], stored, *tail]).lost

    # Beta dragged below the figure, which only its place identifies.
    dragged = [*head, stored, b["beta"], *tail]
    assert plan_import(known, sent, dragged).misplaced == ("beta",)


@pytest.mark.parametrize("moved", ["table", "figure", "heading"])
def test_a_heading_table_or_figure_moved_in_word_is_reported(tmp_path: Path, moved: str) -> None:
    """A table or figure dragged elsewhere, or a heading dragged past another, was the anchor
    the ordering dropped, and it named nobody: "nothing came back", exit 0. None of them moves
    in the .md."""
    from manuscript_guard.merge import plan_import

    _path, _text, known, b, sent = _two_headed_sections(tmp_path)
    name = {"table": "table", "figure": "figure", "heading": "results"}[moved]
    returned = [block for block in sent if block is not b[name]] + [b[name]]

    plan = plan_import(known, sent, returned)
    expected = {"table": ("table", ""), "figure": ("figure", ""), "heading": ("text", "Results")}
    assert plan.strayed == (expected[moved],)
    assert not plan.misplaced and not plan.empty


def test_a_duplicated_heading_is_paired_only_where_that_is_unambiguous(tmp_path: Path) -> None:
    """A known gap (DESIGN.md, Known gaps, "A duplicated heading is matched with the one it
    copies only when that is unambiguous."). A pasted copy of a heading still in place is
    paired with nothing, and only listed as new text. A heading dragged elsewhere while a
    copy of it was pasted is paired with nothing either: the drag is not named, nor a move
    of the paragraphs past it, though the copy is listed; dragged alone, it is named. A
    heading renamed while a new heading with its old text is pasted elsewhere reads as that
    heading dragged there, and the paragraph it now stands below is reported moved."""
    from manuscript_guard.merge import plan_import

    words = {"a": "Alpha opens it.", "b": "Bravo follows.", "c": "Charlie sits here.",
             "d": "Delta closes it.", "e": "Echo is last."}  # fmt: skip
    path = tmp_path / "main.md"
    text = (
        f"# One\n\n{words['a']}\n\n{words['b']}\n\n# Two\n\n{words['c']}\n\n{words['d']}\n\n"
        f"# Three\n\n{words['e']}\n"
    )
    path.write_text(text, encoding="utf-8")
    known = {name: (path, w, text.index(w)) for name, w in words.items()}
    a, b, c, d, e = (Block((name,), w) for name, w in words.items())
    one, two, three = _heading("One"), _heading("Two"), _heading("Three")
    sent = [one, a, b, two, c, d, three, e]

    plan = plan_import(known, sent, [one, a, b, two, c, _heading("One"), d, three, e])
    assert plan.unidentified == ("One",) and not plan.strayed and not plan.misplaced, plan
    assert not plan.moved and not plan.reordered
    # Three dragged in between Alpha and Bravo, which are swapped across it.
    dragged = [one, b, three, a, two, c, d]
    plan = plan_import(known, sent, [*dragged, three, e])
    assert plan.unidentified == ("Three",) and not plan.strayed and not plan.misplaced, plan
    plan = plan_import(known, sent, [*dragged, e])
    assert plan.strayed == (("text", "Three"),) and not plan.unidentified, plan
    plan = plan_import(known, sent, [one, a, b, _heading("Second"), c, two, d, three, e])
    assert plan.misplaced == ("c",) and plan.unidentified == ("Second",), plan
    assert not plan.vanished and not plan.strayed


@pytest.mark.parametrize("method", [98, 14], ids=["unsupported", "corrupt-lzma"])
def test_a_picture_that_cannot_be_read_leaves_its_figure_unkeyed(
    tmp_path: Path, method: int
) -> None:
    """Reading pictures to know figures apart crashed the import with a traceback on a part
    stored with a compression Python cannot read, where the import had never read one; then,
    once that was caught, on an LZMA part whose data is corrupt."""
    import struct

    from manuscript_guard.docxtext import blocks as read

    # An LZMA header zipfile accepts, then data the decompressor rejects as corrupt.
    picture = b"\x09\x04\x05\x00\x5d\x00\x00\x10\x00" + b"\xff" * 32
    document = word_document(tmp_path / "odd.docx", _picture("rId7"), {"rId7": picture})
    data = bytearray(document.read_bytes())
    name = b"word/media/rId7.png"
    local = data.find(b"PK\x03\x04")
    while data[local + 30 : local + 30 + len(name)] != name:
        local = data.find(b"PK\x03\x04", local + 1)
    central = data.find(b"PK\x01\x02")
    while data[central + 46 : central + 46 + len(name)] != name:
        central = data.find(b"PK\x01\x02", central + 1)
    # 98 is PPMd, which zipfile cannot read; 14 is LZMA, which the stored bytes are not.
    data[local + 8 : local + 10] = struct.pack("<H", method)
    data[central + 10 : central + 12] = struct.pack("<H", method)
    document.write_bytes(bytes(data))

    assert [(b.kind, b.key) for b in read(document)] == [("figure", "")]


def _two_outcomes(tmp_path: Path):
    """Methods and Results, each with an '## Outcome' subsection."""
    from manuscript_guard.docxtext import Block

    path = tmp_path / "main.md"
    text = (
        "# Methods\n\nMethods one.\n\n## Outcome\n\nMethods two.\n\n"
        "# Results\n\nResults one.\n\n## Outcome\n\nResults two.\n"
    )
    path.write_text(text, encoding="utf-8")
    words = {"m1": "Methods one.", "m2": "Methods two.", "r1": "Results one.", "r2": "Results two."}
    known = {name: (path, w, text.index(w)) for name, w in words.items()}
    b = {name: Block((name,), w) for name, w in words.items()}
    for heading in ("Methods", "Results"):
        b[heading] = Block((), heading)
    b["o1"], b["o2"] = Block((), "Outcome"), Block((), "Outcome")
    sent = [b[n] for n in ("Methods", "m1", "o1", "m2", "Results", "r1", "o2", "r2")]
    return path, text, known, b, sent


@pytest.mark.parametrize("change", ["renamed", "deleted", "renamed-and-a-drag", "pasted-copy"])
def test_two_headings_with_the_same_text_are_each_matched_with_their_own(
    tmp_path: Path, change: str
) -> None:
    """Headings were matched by their text, first come first served. With two "Outcome"
    subheadings, renaming or deleting the first made the second stand in for it, and the
    second was reported as having moved; a real move in the same document went unnamed."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import plan_import

    _path, _text, known, b, sent = _two_outcomes(tmp_path)
    renamed = [block if block is not b["o1"] else Block((), "Outcomes") for block in sent]
    if change == "renamed":
        returned, misplaced = renamed, ()
    elif change == "deleted":
        returned, misplaced = [block for block in sent if block is not b["o1"]], ()
    elif change == "renamed-and-a-drag":
        at = renamed.index(b["o2"])
        returned = renamed[:at] + [b["r2"], b["o2"]]  # Results two above its own subheading
        misplaced = ("r2",)
    else:
        returned, misplaced = [*sent[:2], Block((), "Results"), *sent[2:]], ()

    plan = plan_import(known, sent, returned)
    assert plan.strayed == ()
    assert plan.misplaced == misplaced


def test_a_paragraph_with_display_maths_is_held_where_it_ends_its_section(
    tmp_path: Path,
) -> None:
    """Display maths splits a paragraph in Word, and only its first part carries the
    identifier. Ending its section, it was not recognised: its first part dragged to the top
    was applied, moving the equation and the rest of the paragraph that Word had left behind."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import apply_plan, plan_import

    path = tmp_path / "main.md"
    text = (
        "# Intro\n\nFirst paragraph.\n\nSecond, using\n$$x = y$$\nas the measure.\n\n"
        "# Methods\n\nMethods one.\n"
    )
    path.write_text(text, encoding="utf-8")
    words = {
        "p1": "First paragraph.",
        "p2": "Second, using\n$$x = y$$\nas the measure.",
        "m1": "Methods one.",
    }
    known = {name: (path, w, text.index(w)) for name, w in words.items()}
    intro, methods = Block((), "Intro"), Block((), "Methods")
    p1, p2 = Block(("p1",), "First paragraph."), Block(("p2",), "Second, using")
    # The equation is a paragraph of its own in Word, with no text a reader of `w:t` sees.
    parts = [Block(kind="equation", key="x=y"), Block((), "as the measure.")]
    m1 = Block(("m1",), "Methods one.")
    sent = [intro, p1, p2, *parts, methods, m1]

    plan = plan_import(known, sent, [intro, p2, p1, *parts, methods, m1])
    assert plan.misplaced and not plan.moved
    apply_plan(known, plan)
    assert path.read_text(encoding="utf-8") == text


def test_a_display_equation_is_a_block_of_its_own(tmp_path: Path) -> None:
    """Word keeps display maths as OMML, which has no `w:t`, so the equation's paragraph was
    read as an empty untagged block: neither a boundary nor anything a report could name."""
    from manuscript_guard.docxtext import blocks as read

    equation = (
        "<w:p><m:oMathPara><m:oMath><m:r><m:t>x</m:t></m:r><m:r><m:t>=y</m:t></m:r>"
        "</m:oMath></m:oMathPara></w:p>"
    )
    other = equation.replace("=y", "=z")
    found = read(word_document(tmp_path / "maths.docx", equation + equation + other))
    assert [b.kind for b in found] == ["equation"] * 3
    assert found[0].key == found[1].key != found[2].key


@pytest.mark.parametrize("kind", ["figure", "equation"])
def test_an_identifier_word_left_on_a_figure_or_an_equation_is_not_the_block(
    tmp_path: Path, kind: str
) -> None:
    """Cut or deleted with Track Changes off, a paragraph leaves its bookmark behind, and
    Word puts it on the next paragraph. On a figure's, which holds a picture and no text, the
    figure was read as an empty paragraph carrying that identifier: the figure went missing,
    and import said it was deleted and to take its placeholder out of the .md. Now both are
    there: the identifier, holding no text, and the figure."""
    from manuscript_guard.docxtext import blocks as read

    inner = (
        "<w:r><w:drawing/></w:r>"
        if kind == "figure"
        else "<m:oMathPara><m:oMath><m:r><m:t>x=y</m:t></m:r></m:oMath></m:oMathPara>"
    )
    body = (
        '<w:p><w:bookmarkStart w:id="1" w:name="mg-p-main-2"/><w:bookmarkEnd w:id="1"/>'
        f"{inner}</w:p>"
    )
    found = read(word_document(tmp_path / "left-on.docx", body))
    assert [(b.names, b.text, b.kind, b.stranded) for b in found] == [
        (("mg-p-main-2",), "", "", kind),
        ((), "", kind, ""),
    ]


def test_two_identifiers_word_left_on_one_figure_are_one_block(tmp_path: Path) -> None:
    """Known gaps (round 1 of #514): two paragraphs cut with Track Changes off from directly
    above a figure leave both their bookmarks on the figure's paragraph. They are read as one
    block of no text carrying both identifiers, stranded on the figure, then the figure. A
    report that the two were joined says nothing of where their identifiers went."""
    from manuscript_guard.docxtext import blocks as read

    body = (
        '<w:p><w:bookmarkStart w:id="1" w:name="mg-p-main-2"/><w:bookmarkEnd w:id="1"/>'
        '<w:bookmarkStart w:id="2" w:name="mg-p-main-3"/><w:bookmarkEnd w:id="2"/>'
        '<w:r><w:drawing><a:blip r:embed="rId7"/></w:drawing></w:r></w:p>'
    )
    found = read(word_document(tmp_path / "two-left.docx", body, {"rId7": b"forest"}))
    assert [(b.names, b.text, b.kind, b.stranded) for b in found] == [
        (("mg-p-main-2", "mg-p-main-3"), "", "", "figure"),
        ((), "", "figure", ""),
    ]


def test_a_paragraph_left_with_only_its_own_picture_is_read_as_stranded(tmp_path: Path) -> None:
    """Known gaps (round 1 of #514): a paragraph showing a picture and no text is read as a
    figure whatever identifier is on it, so one whose words a co-author deleted around its own
    inline picture is read as a figure with an identifier Word left on it: an empty block,
    stranded on the figure, then the figure. The identifier did not move, and import says it
    came back on the figure that stood after it."""
    from manuscript_guard.docxtext import blocks as read

    drawing = '<w:r><w:drawing><a:blip r:embed="rId7"/></w:drawing></w:r>'
    words = '<w:del w:id="91" w:author="A"><w:r><w:delText>{}</w:delText></w:r></w:del>'
    body = (
        '<w:p><w:bookmarkStart w:id="1" w:name="mg-p-main-2"/><w:bookmarkEnd w:id="1"/>'
        f"{words.format('The icon ')}{drawing}{words.format(' marks a signal.')}</w:p>"
    )
    found = read(word_document(tmp_path / "own-picture.docx", body, {"rId7": b"icon"}))
    assert [(b.names, b.text, b.kind, b.stranded) for b in found] == [
        (("mg-p-main-2",), "", "", "figure"),
        ((), "", "figure", ""),
    ]


#: Saved by Word 16 (see `test_a_paragraph_cut_from_above_a_figure_leaves_the_figure_found`).
CUT_BEFORE_FIGURE = Path(__file__).parent / "data" / "word" / "cut-before-figure.docx"


def cut_before_figure(project: Path, tmp_path: Path, change=None) -> tuple[Path, Path]:
    """The example's Results given two paragraphs above its figure and one under it, built,
    and the copy Word saved after the second was cut and pasted above the first, carrying
    this build's properties and picture, then passed through `change`. Word saved it from a
    build on another machine, where the analysis may draw the figure otherwise; Word keeps a
    picture's bytes, under a new name, so this build's picture is put where Word put it. On
    2026-11-08 the example's sentence that is no longer a claim of absence had its words
    changed to match in the copy's document.xml (item 4); nothing else of Word's changed."""
    source = project / "manuscript" / "main.md"
    text = source.read_text(encoding="utf-8")
    old = "{{table.two_by_two}}\n\n{{figure.forest}}\n"
    assert old in text
    source.write_bytes(
        text.replace(
            old,
            "{{table.two_by_two}}\n\n"
            "The figure below shows the made-up estimate on a log scale.\n\n"
            "Its whiskers mark the interval, and the vertical line marks no difference.\n\n"
            "{{figure.forest}}\n\n"
            "The figure is drawn from the same counts as the table above.\n",
        ).encode("utf-8")
    )
    document = built(project)
    with zipfile.ZipFile(document) as fresh:
        custom = fresh.read("docProps/custom.xml")
        (picture,) = [fresh.read(n) for n in fresh.namelist() if n.startswith("word/media/")]
    returned = tmp_path / "returned.docx"
    with zipfile.ZipFile(CUT_BEFORE_FIGURE) as zin, zipfile.ZipFile(
        returned, "w", zipfile.ZIP_DEFLATED
    ) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "docProps/custom.xml":
                data = custom
            elif item.filename.startswith("word/media/"):
                data = picture
            elif item.filename == "word/document.xml" and change is not None:
                data = change(data.decode("utf-8")).encode("utf-8")
            zout.writestr(item, data)
    return source, returned


@needs_pandoc
def test_a_paragraph_cut_from_above_a_figure_leaves_the_figure_found(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Made in Word 16 over COM, Track Changes off, on a build of the source
    `cut_before_figure` writes: the paragraph "Its whiskers mark ..." selected whole, mark
    included (`Paragraphs(1).Range`), cut, and pasted at the start of the paragraph "The
    figure below ...", then saved. Word left the cut paragraph's bookmark behind, on the
    figure's paragraph, and gave the pasted copy the bookmark of the paragraph it was pasted
    in front of.

    Read as a paragraph with that identifier, the figure went missing: "1 figure(s) of the
    document as sent could not be found", with advice to take its placeholder out of the
    .md, which deletes the figure from the manuscript. The figure is found by its picture,
    and the paragraph whose identifier was left on it is reported as moved without a record,
    saying where its identifier went."""
    from manuscript_guard.cli import main

    source, returned = cut_before_figure(project, tmp_path)
    before = source.read_bytes()
    capsys.readouterr()
    assert main(["import", str(returned), str(project)]) == 1
    out = capsys.readouterr().out
    assert "could not be found" not in out, out
    assert "remove the placeholder" not in out, out
    assert "moved in Word, left in place here: Its whiskers mark the interval" in out, out
    assert "came back on the figure that stood after it" in out, out
    assert "with its identifier on other text" in out, out
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    assert source.read_bytes() == before


@needs_pandoc
def test_a_paragraph_whose_own_picture_or_maths_is_all_it_shows_reads_as_stranded(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Known gaps (round 1 of #514): a paragraph showing a picture or maths and no text is
    read as a figure or an equation with an identifier Word left on it, even where the
    picture or maths is the paragraph's own. The build gives a paragraph of inline maths alone
    an identifier, and the document as sent already reads it as an empty block stranded on an
    equation, then the equation. A paragraph whose words a co-author deleted around its own
    inline picture reads as an empty block stranded on a figure, then the figure, and import
    reports the paragraph deleted and says its identifier came back on the figure that stood
    after it, which it did not."""
    from manuscript_guard.cli import main
    from manuscript_guard.docxtext import blocks as read

    source = project / "manuscript" / "main.md"
    text = source.read_text(encoding="utf-8")
    anchor = "# Data availability"
    added = (
        "Omega one opens.\n\n$x = y$\n\n"
        "The icon ![](figures/forest.png) marks a signal.\n\nClosing words.\n\n"
    )
    source.write_text(text.replace(anchor, added + anchor, 1), encoding="utf-8")
    document = built(project)

    def paragraphs(xml: str) -> list[str]:
        return re.findall(r"<w:p\b(?:(?!<w:p\b).)*?</w:p>", xml, re.DOTALL)

    with zipfile.ZipFile(document) as archive:
        xml = archive.read("word/document.xml").decode("utf-8")
    maths = next(p for p in paragraphs(xml) if "<m:oMath>" in p and "oMathPara" not in p)
    [name] = re.findall(r'w:name="(mg-p-[^"]+)"', maths)
    found = read(document)
    at = next(i for i, b in enumerate(found) if name in b.names)
    assert [(b.names, b.text, b.kind, b.stranded) for b in found[at : at + 2]] == [
        ((name,), "", "", "equation"),
        ((), "", "equation", ""),
    ]

    def words_deleted(xml: str) -> str:
        icon = next(p for p in paragraphs(xml) if "The icon" in p)
        bare = re.sub(r"<w:r>(?:(?!</w:r>).)*?<w:t[^>]*>[^<]*</w:t></w:r>", "", icon)
        return xml.replace(icon, bare, 1)

    returned = rewrite(document, tmp_path / "words-deleted.docx", words_deleted)
    found = read(returned)
    at = next(i for i, b in enumerate(found) if b.stranded == "figure")
    assert [(b.text, b.kind, b.stranded) for b in found[at : at + 2]] == [
        ("", "", "figure"),
        ("", "figure", ""),
    ]
    capsys.readouterr()
    assert main(["import", str(returned), str(project)]) == 1
    out = capsys.readouterr().out
    assert "deleted in Word, left in place here: The icon" in out, out
    assert "Its identifier came back on the figure that stood after it" in out, out


def _deleted(inner: str) -> str:
    """A paragraph whose content and mark were deleted with Track Changes on."""
    mark = '<w:pPr><w:rPr><w:del w:id="91" w:author="A"/></w:rPr></w:pPr>'
    return f'<w:p>{mark}<w:del w:id="92" w:author="A">{inner}</w:del></w:p>'


@pytest.mark.parametrize("what", ["figure", "equation", "equation-run-by-run", "table"])
def test_a_table_figure_or_equation_deleted_with_track_changes_is_gone(
    tmp_path: Path, what: str
) -> None:
    """Deleted with Track Changes on, a figure still counted as a picture, an equation's text
    was read from inside `w:del`, and a table's deleted rows were still read, so each came
    back as if untouched and the deletion said "nothing came back"."""
    from manuscript_guard.docxtext import blocks as read

    before = (
        '<w:p><w:bookmarkStart w:id="1" w:name="mg-p-main-1"/><w:r><w:t>Before.</w:t></w:r></w:p>'
    )
    drawing = '<w:r><w:drawing><a:blip r:embed="rId7"/></w:drawing></w:r>'
    maths = "<m:oMathPara><m:oMath><m:r><m:t>x=y</m:t></m:r></m:oMath></m:oMathPara>"
    deleted_row = (
        '<w:tr><w:trPr><w:del w:id="93" w:author="A"/></w:trPr>'
        '<w:tc><w:p><w:r><w:delText>426</w:delText></w:r></w:p></w:tc></w:tr>'
    )
    # Word itself deletes an equation run by run, inside an `m:oMath` it leaves in place.
    by_run = maths.replace("<m:r>", '<w:del w:id="97" w:author="A"><m:r>').replace(
        "</m:r>", "</m:r></w:del>"
    )
    body = {
        "figure": _deleted(drawing),
        "equation": _deleted(maths),
        "equation-run-by-run": f"<w:p>{by_run}</w:p>",
        "table": f"<w:tbl>{deleted_row}</w:tbl>",
    }[what]
    found = read(word_document(tmp_path / "tracked.docx", before + body, {"rId7": b"forest"}))
    assert not [b for b in found if b.table], found


@pytest.mark.parametrize("table", ["kept", "deleted whole"])
def test_a_join_into_a_table_is_neither_applied_nor_reported(tmp_path: Path, table: str) -> None:
    """A known gap (DESIGN.md, Known gaps, "A join into a table is neither applied nor
    reported."): Alpha's paragraph mark deleted just before a table, with Track Changes on,
    which Word shows run on into the table's first cell. No paragraph is folded into the
    next across a table, so Alpha reads as it was, and the join is lost without a word.
    Past a table deleted whole, whose rows are not read, Alpha and Bravo are adjacent, and
    the join is refused as any other."""
    from manuscript_guard.docxtext import blocks as read
    from manuscript_guard.merge import plan_import

    alpha, bravo = "Alpha runs on into the table.", "Bravo follows the table."

    def paragraph(at: int, text: str, mark: str = "") -> str:
        props = f'<w:pPr><w:rPr><w:del w:id="9{at}" w:author="A"/></w:rPr></w:pPr>' if mark else ""
        return (
            f'<w:p>{props}<w:bookmarkStart w:id="{at}" w:name="mg-p-main-{at}"/>'
            f'<w:bookmarkEnd w:id="{at}"/><w:r><w:t>{text}</w:t></w:r></w:p>'
        )

    cell = "<w:tc><w:p><w:r><w:t>426</w:t></w:r></w:p></w:tc>"
    rows = {
        "kept": f"<w:tr>{cell}</w:tr>",
        "deleted whole": '<w:tr><w:trPr><w:del w:id="93" w:author="A"/></w:trPr>'
        "<w:tc><w:p><w:r><w:delText>426</w:delText></w:r></w:p></w:tc></w:tr>",
    }
    as_sent = f"{paragraph(1, alpha)}<w:tbl>{rows['kept']}</w:tbl>{paragraph(2, bravo)}"
    joined = f"{paragraph(1, alpha, 'del')}<w:tbl>{rows[table]}</w:tbl>{paragraph(2, bravo)}"
    sent = read(word_document(tmp_path / "sent.docx", as_sent))
    back = read(word_document(tmp_path / "back.docx", joined))
    _path, known = source_of(tmp_path, {"mg-p-main-1": alpha, "mg-p-main-2": bravo})
    plan = plan_import(known, sent, back)
    if table == "kept":
        assert [b.names for b in back] == [("mg-p-main-1",), (), ("mg-p-main-2",)], back
        assert plan.empty, plan
    else:
        assert [b.names for b in back] == [("mg-p-main-1", "mg-p-main-2")], back
        assert plan.joined == (("mg-p-main-1", "mg-p-main-2"),) and not plan.merged, plan


def test_a_figure_moved_with_track_changes_is_where_it_was_moved_to(tmp_path: Path) -> None:
    """A tracked move leaves the picture at its old place inside `w:moveFrom` and puts it at
    the new one inside `w:moveTo`. Both were read as figures, and the move was not seen."""
    from manuscript_guard.docxtext import blocks as read

    text = '<w:p><w:bookmarkStart w:id="1" w:name="mg-p-main-1"/><w:r><w:t>Text.</w:t></w:r></w:p>'
    drawing = '<w:r><w:drawing><a:blip r:embed="rId7"/></w:drawing></w:r>'
    away = (
        '<w:p><w:pPr><w:rPr><w:moveFrom w:id="94" w:author="A"/></w:rPr></w:pPr>'
        f'<w:moveFrom w:id="95" w:author="A">{drawing}</w:moveFrom></w:p>'
    )
    arrived = f'<w:p><w:moveTo w:id="96" w:author="A">{drawing}</w:moveTo></w:p>'
    found = read(word_document(tmp_path / "moved.docx", away + text + arrived, {"rId7": b"forest"}))
    assert [b.kind or b.text for b in found] == ["Text.", "figure"]


def _display_maths(tmp_path: Path):
    """'# A': 'Alpha.', a paragraph with display maths in it, 'Omega.'; '# B': 'Beta.'."""
    from manuscript_guard.docxtext import Block

    path = tmp_path / "main.md"
    text = (
        "# A\n\nAlpha.\n\nThe ratio is\n$$x = y$$\nwhere x counts.\n\nOmega.\n\n"
        "# B\n\nBeta.\n"
    )
    path.write_text(text, encoding="utf-8")
    words = {
        "alpha": "Alpha.",
        "p": "The ratio is\n$$x = y$$\nwhere x counts.",
        "omega": "Omega.",
        "beta": "Beta.",
    }
    known = {name: (path, w, text.index(w)) for name, w in words.items()}
    b = {name: Block((name,), w) for name, w in words.items()}
    b["p"] = Block(("p",), "The ratio is")
    b.update(
        a=Block((), "A"),
        equation=Block(kind="equation", key="x=y"),
        tail=Block((), "where x counts."),
        B=Block((), "B"),
    )
    order = ["a", "alpha", "p", "equation", "tail", "omega", "B", "beta"]
    return path, text, known, b, [b[n] for n in order]


@pytest.mark.parametrize("change", ["equation-dragged", "equation-deleted", "part-below-it"])
def test_a_display_equation_moved_or_deleted_in_word_is_reported(
    tmp_path: Path, change: str
) -> None:
    """Dragged into another section or deleted, the equation came back as "nothing came
    back", exit 0; so did the first part of its paragraph dragged below it."""
    from manuscript_guard.merge import apply_plan, plan_import

    path, text, known, b, sent = _display_maths(tmp_path)
    if change == "equation-dragged":
        returned = [block for block in sent if block is not b["equation"]] + [b["equation"]]
    elif change == "equation-deleted":
        returned = [block for block in sent if block is not b["equation"]]
    else:
        at = sent.index(b["p"])
        returned = [*sent[:at], b["equation"], b["p"], *sent[at + 2 :]]

    plan = plan_import(known, sent, returned)
    assert not plan.empty
    if change == "equation-dragged":
        assert plan.strayed == (("equation", ""),)
    elif change == "equation-deleted":
        assert plan.lost == ("equation",)
    else:
        assert plan.misplaced == ("p",)
    apply_plan(known, plan)
    assert path.read_text(encoding="utf-8") == text


@needs_pandoc
def test_a_display_equation_dragged_elsewhere_in_a_real_build_is_reported(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """End to end, because the unit tests gave the equation block text a real build does not
    have: dragged alone into the Introduction, the equation came back as "nothing came
    back", exit 0."""
    from manuscript_guard.cli import main

    source = project / "manuscript" / "main.md"
    maths = (
        "The ratio itself is\n$$\\mathrm{ROR} = \\frac{a d}{b c}$$\n"
        "where a to d are counts.\n\n"
    )
    text = source.read_text(encoding="utf-8")
    anchor = "Reporting follows the checklist"
    source.write_text(text.replace(anchor, maths + anchor, 1), encoding="utf-8")
    before = source.read_text(encoding="utf-8")
    document = built(project)

    def edit(xml: str) -> str:
        equation = re.search(r"<w:p>(?:(?!<w:p>).)*?<m:oMathPara>.*?</w:p>", xml, re.DOTALL)
        assert equation, "display maths reaches Word as a paragraph of its own"
        tagged = tagged_xml(xml)
        xml = xml.replace(equation.group(0), "", 1)
        return xml.replace(tagged[1], tagged[1] + equation.group(0), 1)

    returned = rewrite(document, tmp_path / "equation.docx", edit)
    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    assert source.read_text(encoding="utf-8") == before
    assert "an equation" in capsys.readouterr().out


def test_a_value_that_prints_display_maths_stops_check_and_build(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """End to end, the review of #81's case. A value printing `$$y = 2.1 x$$` in the sentence
    that ends the Introduction reached Word as three paragraphs, and only the first carried
    the identifier: a co-author who swapped that part with the paragraph above had the whole
    sentence moved in the .md, equation and all, exit 0. `check` passed it, with a digit in
    the display not even the prose warning, and the build made the document."""
    import json

    from manuscript_guard.cli import main
    from manuscript_guard.digests import write_digest

    fragment = next((project / "results").glob("*.json"))
    document = json.loads(fragment.read_text(encoding="utf-8"))
    formula = "$$y = 2.1 x$$"
    document["values"]["model.formula"] = {"value": formula, "display": formula, "quoted": True}
    fragment.write_text(json.dumps(document, indent=2), encoding="utf-8")
    write_digest(fragment)
    source = project / "manuscript" / "main.md"
    sentence = "The model {{results.model.formula}} was fitted to every report.\n\n"
    text = source.read_text(encoding="utf-8")
    source.write_text(text.replace("# Methods", sentence + "# Methods", 1), encoding="utf-8")
    stale = project / "build" / "manuscript.docx"
    stale.unlink(missing_ok=True)

    capsys.readouterr()
    assert main(["check", str(project)]) == 1
    out = capsys.readouterr().out
    assert "[FAIL] G2" in out and "{{results.model.formula}} prints display maths" in out, out
    assert main(["build", str(project), "--offline"]) == 1
    assert "not building" in capsys.readouterr().out
    assert not stale.exists()


@needs_pandoc
@pytest.mark.parametrize(
    "below",
    ["$$x = y$$", "- $y = a x$", "> $e = m c$"],
    ids=["display-maths", "a-list-item-of-maths", "a-quotation-of-maths"],
)
def test_a_paragraph_above_an_equation_in_a_real_build_is_reworded_and_moved(
    project: Path, tmp_path: Path, below: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """End to end, because what Word shows as an equation block is pandoc's to decide: each
    of these reaches Word as one, directly under the paragraph above it, and that paragraph
    was held. Its rewording was refused with the display-maths reason, and a swap with the
    paragraph before it was reported as a move into another section, exit 1 both times."""
    from manuscript_guard.cli import main

    source = project / "manuscript" / "main.md"
    anchor = "# Data availability"
    added = f"Omega one opens.\n\nAbove the equation.\n\n{below}\n\n"
    text = source.read_text(encoding="utf-8")
    source.write_text(text.replace(anchor, added + anchor, 1), encoding="utf-8")
    before = source.read_text(encoding="utf-8")
    document = built(project)

    def paragraphs(xml: str) -> list[str]:
        return re.findall(r"<w:p\b(?:(?!<w:p\b).)*?</w:p>", xml, re.DOTALL)

    def reword(xml: str) -> str:
        found = paragraphs(xml)
        above = next(p for p in found if "Above the equation." in p)
        assert "<m:oMath" in found[found.index(above) + 1], "an equation block follows it"
        return xml.replace("Above the equation.", "Directly above the equation.", 1)

    def swap(xml: str) -> str:
        found = paragraphs(xml)
        first = next(p for p in found if "Omega one opens." in p)
        second = next(p for p in found if "Above the equation." in p)
        return xml.replace(first, "\0", 1).replace(second, first, 1).replace("\0", second, 1)

    returned = rewrite(document, tmp_path / "reworded.docx", reword)
    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 0, capsys.readouterr().out
    assert source.read_text(encoding="utf-8") == before.replace(
        "Above the equation.", "Directly above the equation.", 1
    )

    source.write_text(before, encoding="utf-8")
    returned = rewrite(document, tmp_path / "swapped.docx", swap)
    assert main(["import", str(returned), str(project), "--apply"]) == 0, capsys.readouterr().out
    assert source.read_text(encoding="utf-8") == before.replace(
        "Omega one opens.\n\nAbove the equation.", "Above the equation.\n\nOmega one opens.", 1
    )


def test_a_dragged_heading_that_shares_its_text_is_still_reported(tmp_path: Path) -> None:
    """Paired as a sequence, a dragged heading drops out of the sequence; paired afterwards
    only when its text was unique, a dragged "Outcome" with another "Outcome" in the paper
    was paired with nothing, and the drag came back as "nothing came back"."""
    from manuscript_guard.merge import plan_import

    _path, _text, known, b, sent = _two_outcomes(tmp_path)
    returned = [b["o1"], *[block for block in sent if block is not b["o1"]]]
    plan = plan_import(known, sent, returned)
    assert plan.strayed == (("text", "Outcome"),)
    assert not plan.misplaced


def test_dollars_or_a_comment_opener_inside_code_hold_nothing(tmp_path: Path) -> None:
    """The source was searched for `$$` and `<!--` as written, so a paragraph explaining them
    in inline code was held in place: its rewording refused as display maths or as an open
    comment, and a move past it refused.

    Whether the rewording merges is the rewording's own business, and not asserted here: a
    code span holding `--` comes back from Word as plain text, which the next build
    typesets as a dash."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import _IN_PARTS, _RUNS_ON, plan_import

    paragraphs = {
        "maths": "Display maths goes between `$$` signs.",
        "comment": "An HTML comment opens with `<!--` and a note.",
        "plain": "A plain paragraph after them.",
    }
    _path, known = source_of(tmp_path, paragraphs)
    shown = {name: text.replace("`", "") for name, text in paragraphs.items()}
    sent = [Block((name,), shown[name]) for name in paragraphs]

    reworded = [Block(b.names, b.text.replace(".", ", as ever.")) for b in sent]
    plan = plan_import(known, sent, reworded)
    assert not [r for r in plan.refused if {_IN_PARTS, _RUNS_ON} & set(r.why)]

    moved = plan_import(known, sent, [sent[2], sent[0], sent[1]])
    assert not moved.misplaced and moved.moved


@pytest.mark.parametrize(
    "para",
    [
        "Models were fitted with `glmer` from\n$$y = X b$$\nusing the `nlme`{.r} package.",
        "Units ~~ $$x = y$$ ~~ after.",
        "See `a` here <!-- a note `b`{.x}",
        "Commands are quoted in backticks (\\`); the estimate is $$x = u / w$$ as in `metafor`.",
        "Commands are quoted in backticks (\\`). <!-- an earlier draft, which quoted `grep`:",
        "Files were written under C:\\\\`data` here. <!-- an earlier draft, which quoted `grep`:",
        "Each field had a backtick before it, as in \\``onset`.\n"
        "<!-- an earlier draft, which quoted `grep`:",
        "A so-called ``crude'' ratio came from `ror.\n<!-- an earlier draft, which quoted `grep`:",
    ],
    ids=[
        "maths-after-a-code-span",
        "maths-inside-strikeout",
        "comment-after-code-spans",
        "maths-after-an-escaped-backtick",
        "comment-after-an-escaped-backtick",
        "comment-after-an-escaped-backslash",
        "comment-after-a-code-span-behind-an-escaped-backtick",
        "comment-after-a-double-backtick-that-never-closes",
    ],
)
def test_display_maths_or_an_open_comment_is_found_past_code_and_strikeout(
    tmp_path: Path, para: str
) -> None:
    """Read with the rewording's scan, `$$` or `<!--` could be swallowed by what it took for
    one long code span with attributes, or for struck-through text, and the paragraph was
    not held: its first part dragged up was applied, carrying the equation along."""
    from manuscript_guard.merge import _held_in_place

    _path, known = source_of(tmp_path, {"p": para})
    assert _held_in_place(known, {"p": para.split("\n")[0]}).get("p") in ("in-parts", "runs-on")


@pytest.mark.parametrize(
    "para",
    [
        "Commands are quoted in backticks (\\`); the estimate is $$x = u / w$$ as in `metafor`.",
        "Models were fitted with `glmer` from\n$$y = X b$$\nusing the `nlme`{.r} package.",
        "Units ~~ $$x = y$$ ~~ after.",
        "Display maths goes between `$$` signs.",
        "The ratio is $$x = y$$",
    ],
    ids=[
        "after-an-escaped-backtick",
        "after-a-code-span",
        "inside-strikeout",
        "inside-code",
        "at-the-end",
    ],
)
def test_no_paragraph_with_dollars_in_it_carries_an_identifier(para: str) -> None:
    """What let the rule that an equation directly after a paragraph belongs to it go. The
    rule was for a paragraph whose `$$` a reading of its source missed, as one after an
    escaped backtick; no such paragraph is tagged any more, wherever its `$$` stands."""
    tagged = tag(f"Before.\n\n{para}\n\nAfter.\n", "main.md")
    assert tagged.count("{#mg-p-") == 2 and para in tagged


@pytest.mark.parametrize(
    "below",
    ["$$x = y$$", "- $y = a x$", "> $e = m c$"],
    ids=["display-maths", "a-list-item-of-maths", "a-quotation-of-maths"],
)
def test_a_paragraph_above_an_equation_is_reworded_and_moved_like_any_other(
    tmp_path: Path, below: str
) -> None:
    """Word shows display maths standing on its own, and a list item or quotation holding only
    maths, as an equation block. One directly after a paragraph was taken for part of it, so
    the paragraph was held although no paragraph with `$$` in it carries an identifier: its
    rewording was refused, and a swap with the paragraph before it was reported as a move
    into another section."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import apply_plan, plan_import

    path = tmp_path / "main.md"
    text = f"# A\n\nFirst paragraph.\n\nSecond paragraph.\n\n{below}\n\n# B\n\nBeta.\n"
    path.write_text(text, encoding="utf-8")
    words = {"p1": "First paragraph.", "p2": "Second paragraph.", "b": "Beta."}
    known = {name: (path, w, text.index(w)) for name, w in words.items()}
    heading_a, heading_b = Block((), "A"), Block((), "B")
    p1, p2, beta = (Block((name,), w) for name, w in words.items())
    equation = Block(kind="equation", key="x=y")
    sent = [heading_a, p1, p2, equation, heading_b, beta]

    reworded = Block(("p2",), "Second paragraph, reworded.")
    plan = plan_import(known, sent, [heading_a, p1, reworded, equation, heading_b, beta])
    assert plan.merged == {"p2": "Second paragraph, reworded."} and not plan.refused

    plan = plan_import(known, sent, [heading_a, p2, p1, equation, heading_b, beta])
    assert plan.moved and not plan.misplaced
    apply_plan(known, plan)
    swapped = text.replace(
        "First paragraph.\n\nSecond paragraph.", "Second paragraph.\n\nFirst paragraph."
    )
    assert path.read_text(encoding="utf-8") == swapped


def test_pandocs_no_break_space_taken_out_of_a_held_paragraph_is_no_edit(tmp_path: Path) -> None:
    """Pandoc puts a no-break space after "e.g.", and Word's text shows it. Taken out again,
    the next build puts it back, so an ordinary paragraph merges as nothing; a paragraph held
    for the fence under it was refused instead, exit 1."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import plan_import

    nbsp = chr(0xA0)
    paragraphs = {"z": "Zeta, e.g. this one, last inside the div.\n:::", "o": "Omega."}
    _path, known = source_of(tmp_path, paragraphs)
    was = f"Zeta, e.g.{nbsp}this one, last inside the div."
    sent = [Block(("z",), was), Block(("o",), "Omega.")]
    returned = [Block(("z",), was.replace(nbsp, " ")), sent[1]]
    plan = plan_import(known, sent, returned)
    assert plan.empty, plan.refused


@pytest.mark.parametrize("held", [True, False], ids=["held", "ordinary"])
def test_a_no_break_space_the_author_wrote_is_an_edit_when_taken_out(
    tmp_path: Path, held: bool
) -> None:
    """Every no-break space turned into a plain space was taken for pandoc's own and dropped,
    exit 0 and "nothing came back", including one the author had written (`\\ `, a literal
    one or `&nbsp;`): the next build put it back, and the co-author's change was lost. Only
    a source with no no-break space of its own can have had one put in by pandoc."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import plan_import

    nbsp = chr(0xA0)
    text = "Zeta cites Hy's\\ law for the liver, last inside the div."
    paragraphs = {"z": text + ("\n:::" if held else ""), "o": "Omega."}
    _path, known = source_of(tmp_path, paragraphs)
    was = "Zeta cites Hy's" + nbsp + "law for the liver, last inside the div."
    sent = [Block(("z",), was), Block(("o",), "Omega.")]
    plan = plan_import(known, sent, [Block(("z",), was.replace(nbsp, " ")), sent[1]])
    assert not plan.empty
    assert ("z" in plan.merged) != held


@pytest.mark.parametrize("written", ["&NonBreakingSpace;", "&#0160;"], ids=["named", "padded"])
def test_every_spelling_of_a_no_break_space_the_author_wrote_is_theirs(
    tmp_path: Path, written: str
) -> None:
    """Pandoc reads `&NonBreakingSpace;` and `&#0160;` as no-break spaces too, and neither was
    on the list of ones an author can write: replaced with a plain space in a held paragraph,
    the change was taken for pandoc's own and dropped, exit 0 and "nothing came back"."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import plan_import

    nbsp = chr(0xA0)
    text = f"Zeta cites Hy's{written}law for the liver, last inside the div."
    _path, known = source_of(tmp_path, {"z": text + "\n:::", "o": "Omega."})
    was = "Zeta cites Hy's" + nbsp + "law for the liver, last inside the div."
    sent = [Block(("z",), was), Block(("o",), "Omega.")]
    plan = plan_import(known, sent, [Block(("z",), was.replace(nbsp, " ")), sent[1]])
    assert not plan.empty
    assert "z" not in plan.merged


def test_an_edit_after_the_equation_is_not_dropped_with_an_undone_no_break_space(
    tmp_path: Path,
) -> None:
    """A paragraph with display maths reaches Word in parts and is held. The co-author took out
    the no-break space pandoc put after "e.g." in the first part, and reworded the part after
    the equation. The first part was judged pandoc's typesetting undone and skipped, and
    the rewording after the equation was dropped: exit 0, "nothing came back"."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import plan_import

    nbsp = chr(0xA0)
    source = (
        "The ratio, e.g. for the class, is\n$$\\mathrm{ROR} = \\frac{a d}{b c}$$\n"
        "where the cells are counts of reports."
    )
    _path, known = source_of(tmp_path, {"p": source, "o": "Omega."})
    first = f"The ratio, e.g.{nbsp}for the class, is"
    equation = Block(kind="equation", key="ROR=ad/bc")
    tail = "where the cells are counts of reports."
    sent = [Block(("p",), first), equation, Block((), tail), Block(("o",), "Omega.")]
    returned = [
        Block(("p",), first.replace(nbsp, " ")),
        equation,
        Block((), tail.replace("counts of", "counts of case")),
        Block(("o",), "Omega."),
    ]
    plan = plan_import(known, sent, returned)
    assert not plan.empty
    assert "p" in [r.name for r in plan.refused]


def test_a_split_around_an_equation_moved_between_its_halves_is_refused(
    tmp_path: Path,
) -> None:
    """An equation from further down, cut and pasted between the halves of a paragraph split
    in Word, still matches itself, and the search for new text beside the paragraph stopped
    there: the paragraph was merged as its first half, the rest gone from the source."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import plan_import

    paragraphs = {
        "p": "First half here. Second half here.",
        "q": "Another paragraph.",
        "r": "A last one.",
    }
    _path, known = source_of(tmp_path, paragraphs)
    b = {name: Block((name,), text) for name, text in paragraphs.items()}
    equation = Block(kind="equation", key="x=y")
    sent = [b["p"], b["q"], equation, b["r"]]
    returned = [
        Block(("p",), "First half here."),
        equation,
        Block((), "Second half here."),
        b["q"],
        b["r"],
    ]
    plan = plan_import(known, sent, returned)
    assert "p" not in plan.merged
    assert "p" in [r.name for r in plan.refused]


@pytest.mark.parametrize("inserted", ["equation", "figure"])
def test_a_split_around_an_inserted_equation_or_picture_is_refused(
    tmp_path: Path, inserted: str
) -> None:
    """A paragraph split in two with a new equation or a pasted picture between its halves
    was merged as its first half: the split was recognised by new text beside the paragraph,
    and the search for it stopped at the first block that was not prose."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import plan_import

    paragraphs = {"p": "First half here. Second half here.", "q": "Another paragraph."}
    _path, known = source_of(tmp_path, paragraphs)
    sent = [Block((name,), text) for name, text in paragraphs.items()]
    returned = [
        Block(("p",), "First half here."),
        Block(kind=inserted, key="new"),
        Block((), "Second half here."),
        sent[1],
    ]
    plan = plan_import(known, sent, returned)
    assert not plan.merged
    assert [r.name for r in plan.refused] == ["p"]


def test_a_held_paragraph_dragged_past_two_that_were_swapped_is_the_one_named(
    tmp_path: Path,
) -> None:
    """A held paragraph weighed exactly as much as the two it passed when the diff called one
    of them moved, and the tie named the two."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import plan_import

    path = tmp_path / "main.md"
    text = "# A\n\nA one.\n\nA two.\n\n<!-- a note -->\n\n# B\n\nB one.\n"
    path.write_text(text, encoding="utf-8")
    words = {"a1": "A one.", "a2": "A two.", "c": "<!-- a note -->", "b1": "B one."}
    known = {name: (path, w, text.index(w)) for name, w in words.items()}
    b = {name: Block((name,), "" if name == "c" else w) for name, w in words.items()}
    heading_a, heading_b = Block((), "A"), Block((), "B")
    sent = [heading_a, b["a1"], b["a2"], b["c"], heading_b, b["b1"]]
    returned = [heading_a, b["c"], b["a2"], b["a1"], heading_b, b["b1"]]

    plan = plan_import(known, sent, returned)
    assert plan.misplaced == ("c",)


def test_a_held_paragraph_dragged_below_two_the_diff_calls_moved_is_the_one_named(
    tmp_path: Path,
) -> None:
    """The mirror of the case above: dragged down past two paragraphs that were also
    swapped, the held paragraph (5) outweighed the two the diff called moved (2 + 2)."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import plan_import

    paragraphs = {
        "z": "Zeta, last inside the div.\n:::",
        "a": "Alpha after the div.",
        "b": "Beta after the div.",
    }
    _path, known = source_of(tmp_path, paragraphs)
    b = {
        "z": Block(("z",), "Zeta, last inside the div."),
        "a": Block(("a",), paragraphs["a"]),
        "b": Block(("b",), paragraphs["b"]),
    }
    plan = plan_import(known, [b["z"], b["a"], b["b"]], [b["b"], b["a"], b["z"]])
    assert plan.misplaced == ("z",)


def test_a_held_paragraph_dragged_past_several_is_the_one_named(tmp_path: Path) -> None:
    """A held paragraph outweighed every other paragraph together, so the Methods' empty
    comment line dragged to the top of the Methods reported the four paragraphs it passed."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import apply_plan, plan_import

    path = tmp_path / "main.md"
    text = "# A\n\nA one.\n\nA two.\n\nA three.\n\n<!-- a note -->\n\n# B\n\nB one.\n"
    path.write_text(text, encoding="utf-8")
    words = {"a1": "A one.", "a2": "A two.", "a3": "A three.", "c": "<!-- a note -->",
             "b1": "B one."}
    known = {name: (path, w, text.index(w)) for name, w in words.items()}
    b = {name: Block((name,), "" if name == "c" else w) for name, w in words.items()}
    heading_a, heading_b = Block((), "A"), Block((), "B")
    sent = [heading_a, b["a1"], b["a2"], b["a3"], b["c"], heading_b, b["b1"]]
    returned = [heading_a, b["c"], b["a1"], b["a2"], b["a3"], heading_b, b["b1"]]

    plan = plan_import(known, sent, returned)
    assert plan.misplaced == ("c",)
    apply_plan(known, plan)
    assert path.read_text(encoding="utf-8") == text


@needs_pandoc
def test_a_move_to_the_end_of_the_methods_does_not_land_inside_its_comment(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """End to end on the example, whose Methods end with a comment that spans a blank line.
    Dragged below the comment's empty line, "The reporting odds ratio was computed..." was
    written inside the comment and the rebuilt document no longer contained it, exit 0.

    Held in place at first, the comment's first line was a section of its own and the move
    was refused. The comment now carries no identifier at all, so it is not a slot, and the
    move is applied within the Methods, above the comment, as Word shows it."""
    from manuscript_guard.cli import main

    document = built(project)
    source = project / "manuscript" / "main.md"
    before = source.read_text(encoding="utf-8")

    def edit(xml: str) -> str:
        moved = tagged_xml(xml)[5]
        assert "was computed from a 2 x 2 table" in moved
        results = re.search(r"<w:p>(?:(?!<w:p>).)*?>Results</w:t></w:r></w:p>", xml, re.DOTALL)
        assert results, "the Results heading"
        # The last thing in the Methods, just above the next heading: below the empty line.
        return xml.replace(moved, "", 1).replace(results.group(0), moved + results.group(0), 1)

    returned = rewrite(document, tmp_path / "comment.docx", edit)
    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 0
    after = source.read_text(encoding="utf-8")
    comment = re.search(r"<!--.*?-->", before, re.DOTALL).group(0)
    assert comment in after, "the comment is whole"
    outside = re.sub(r"<!--.*?-->", "", after, flags=re.DOTALL)
    assert "was computed" in outside, "the moved paragraph is outside the comment"
    # Last in the Methods, as Word has it: after the paragraph it passed, before the comment.
    methods = after[after.index("# Methods") : after.index("# Results")]
    assert methods.index("Reporting follows") < methods.index("was computed from a 2 x 2")
    assert methods.index("was computed from a 2 x 2") < methods.index("<!--")
    assert "reordered 1 paragraph" in capsys.readouterr().out


@needs_pandoc
def test_a_rewording_of_a_div_s_last_paragraph_keeps_the_div_closed(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """End to end: the closing `:::` glued to the div's last paragraph was deleted with the
    rewording, and the div ran to the end of the document on the next build, exit 0.

    Held in place at first, and its rewording refused naming the fence. That paragraph now
    carries no identifier at all, so the rewording is listed with the other paragraphs
    without one, not applied, and the div stays closed."""
    from manuscript_guard.cli import main

    source = project / "manuscript" / "main.md"
    div = "::: {.note}\nAlpha one inside the div.\n\nZeta two inside the div, last.\n:::\n\n"
    heading = "# Data availability"
    source.write_text(
        source.read_text(encoding="utf-8").replace(heading, div + heading, 1), encoding="utf-8"
    )
    before = source.read_text(encoding="utf-8")
    document = built(project)
    returned = rewrite(
        document,
        tmp_path / "div.docx",
        lambda xml: xml.replace("Zeta two inside the div, last.", "Zeta two, reworded, last.", 1),
    )
    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    assert source.read_text(encoding="utf-8") == before
    out = capsys.readouterr().out
    assert "without an identifier" in out and "+ Zeta two, reworded, last." in out


def repackage(document: Path, target: Path, changes: dict, added: dict[str, bytes]) -> Path:
    """A co-author, simulated at the package level: each named part passed through its change,
    and new parts added, as Word does when a picture is pasted in."""
    with zipfile.ZipFile(document) as zin, zipfile.ZipFile(
        target, "w", zipfile.ZIP_DEFLATED
    ) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename in changes:
                data = changes[item.filename](data.decode("utf-8")).encode("utf-8")
            zout.writestr(item, data)
        for name, data in added.items():
            zout.writestr(name, data)
    return target


@needs_pandoc
def test_a_move_past_a_figure_is_reported_after_a_picture_is_pasted_in(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """End to end: with a picture pasted into the Introduction, a Discussion paragraph dragged
    below the figure beside it came back as "nothing came back", exit 0."""
    from manuscript_guard.cli import main

    source = project / "manuscript" / "main.md"
    text = source.read_text(encoding="utf-8").replace("\n\n{{figure.forest}}", "", 1)
    first = "reporting period.\n"
    source.write_text(text.replace(first, first + "\n{{figure.forest}}\n", 1), encoding="utf-8")
    before = source.read_text(encoding="utf-8")
    document = built(project)

    def edit(xml: str) -> str:
        tagged = tagged_xml(xml)
        moved = next(p for p in tagged if "exceeds the class-level estimate" in p)
        figure = re.search(r"<w:p>(?:(?!<w:p>).)*?<w:drawing>.*?</w:p>", xml, re.DOTALL).group(0)
        assert xml.index(moved) < xml.index(figure) < xml.index(tagged[tagged.index(moved) + 1])
        pasted = re.sub(r'r:embed="[^"]*"', 'r:embed="rIdPasted"', figure)
        xml = xml.replace(moved, "", 1).replace(figure, figure + moved, 1)
        return xml.replace(tagged[1], tagged[1] + pasted, 1)

    def rels(xml: str) -> str:
        return xml.replace(
            "</Relationships>",
            f'<Relationship Id="rIdPasted" Type="{RELS}/image" Target="media/pasted.png" />'
            "</Relationships>",
        )

    returned = repackage(
        document,
        tmp_path / "pasted.docx",
        {"word/document.xml": edit, "word/_rels/document.xml.rels": rels},
        {"word/media/pasted.png": b"\x89PNG\r\n\x1a\n a photograph of the ward"},
    )
    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    assert source.read_text(encoding="utf-8") == before
    assert "different section" in capsys.readouterr().out


@pytest.mark.parametrize(
    "source",
    ["Before $$y = z$$ and after.", "Before <!-- a note --> and after."],
    ids=["display-maths", "html-comment"],
)
def test_markup_that_word_text_cannot_carry_is_refused(source: str) -> None:

    aligned = align(source, "Before and after.", "Before and just after.", [])
    assert aligned.rebuilt is None and aligned.markup


def test_a_heading_its_paragraph_already_names_is_still_seen_joined(tmp_path: Path) -> None:
    """"Statistical analysis" above "Statistical analysis used...": joined, the heading's
    text was already in the paragraph, so it was not seen as taken in, and the source read
    "Statistical analysisStatistical analysis used..."."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import plan_import

    path = tmp_path / "main.md"
    body = "Statistical analysis used the reporting odds ratio."
    path.write_text(f"## Statistical analysis\n\n{body}\n", encoding="utf-8")
    known = {"p": (path, body, path.read_text(encoding="utf-8").index(body))}
    heading = Block((), "Statistical analysis")
    sent = [heading, Block(("p",), body)]
    plan = plan_import(known, sent, [Block(("p",), "Statistical analysis" + body)])
    assert not plan.merged
    assert [refusal.name for refusal in plan.refused] == ["p"]


@needs_pandoc
@pytest.mark.parametrize(
    ("heading_text", "opening", "edited"),
    [
        ("Methods", "We analysed", ""),
        ("Competing interests", "None declared.", ""),
        ("Competing interests", "None declared.", ": none declared."),
        ("Competing interests", "None declared.", "The authors declare no competing interests."),
    ],
    ids=["long-paragraph", "short-paragraph", "made-run-in", "reworded"],
)
def test_a_heading_joined_into_its_paragraph_is_not_duplicated(
    project: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    heading_text: str,
    opening: str,
    edited: str,
) -> None:
    """Delete at the end of a heading makes a run-in heading: one paragraph reading
    "MethodsWe analysed...", carrying the paragraph's identifier. It merged as prose, and
    `# Methods` stayed in the file above it. Word keeps the heading's style on the joined
    paragraph, so a paragraph short beside its heading - "None declared." - read as an
    identifier slid onto a heading, and was reported deleted: the advice was to delete it
    and retype Word's copy into the heading. Its text still whole in the block did not say
    it was a join either: edited in the same round - made a run-in heading's text, or
    reworded - it was reported deleted again."""
    from manuscript_guard.cli import main

    document = built(project)
    source = project / "manuscript" / "main.md"
    before = source.read_text(encoding="utf-8")

    returned = rewrite(
        document, tmp_path / "runin.docx", _heading_joined(heading_text, opening, edited)
    )
    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    assert source.read_text(encoding="utf-8") == before
    out = capsys.readouterr().out
    assert "joined with the heading" in out, out
    assert "deleted in Word" not in out, out


def _heading_joined(heading_text: str, opening: str, edited: str = ""):
    """Delete at the end of a heading, as Word makes it: the heading's `w:p`, style and all,
    takes the paragraph's bookmark and runs. `edited` replaces the paragraph's text."""

    def join(xml: str) -> str:
        (paragraph,) = [p for p in tagged_xml(xml) if f">{opening}" in p]
        heading = re.search(
            rf"<w:p>(?:(?!<w:p>).)*?>{heading_text}</w:t></w:r></w:p>\s*"
            + re.escape(paragraph),
            xml,
            re.DOTALL,
        )
        assert heading, "the heading sits directly before its first paragraph"
        inner = re.sub(r"^<w:p\b[^>]*>\s*(?:<w:pPr>.*?</w:pPr>)?", "", paragraph, flags=re.DOTALL)
        heading_xml = heading.group(0)[: heading.group(0).index(paragraph)].rstrip()
        joined = heading_xml[: -len("</w:p>")] + inner
        if edited:
            assert f">{opening}</w:t>" in joined, "the paragraph's text is one run"
            joined = joined.replace(f">{opening}</w:t>", f">{edited}</w:t>", 1)
        return xml.replace(heading.group(0), joined, 1)

    return join


@needs_pandoc
@pytest.mark.parametrize(
    ("after_build", "edited"),
    [("retitled", ""), ("retitled", ": none declared."), ("value-changed", "")],
    ids=["retitled-in-the-md", "retitled-and-made-run-in", "its-value-changed"],
)
def test_a_heading_joined_beside_a_changed_heading_is_refused_not_reported_deleted(
    project: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    after_build: str,
    edited: str,
) -> None:
    """A heading joined into the short paragraph under it, where the heading is no longer
    the one the document was sent with: retitled in the .md since the build, or printing
    another value now. The join is looked for under the heading's text as it prints now, so
    it was not seen, the identifier came off by the heading's style, and the paragraph was
    reported deleted before the refusal for a changed block beside it was reached. That
    report, beside Word's heading listed as changed, is advice to delete the paragraph and
    retype Word's copy. Refused, as main refuses it."""
    import json

    from manuscript_guard.cli import main
    from manuscript_guard.digests import write_digest

    source = project / "manuscript" / "main.md"
    heading_text = "Competing interests"
    if after_build == "value-changed":
        source.write_text(
            source.read_text(encoding="utf-8").replace(
                "# Competing interests",
                "# Competing interests in {{results.cohort.n_reports}} reports",
                1,
            ),
            encoding="utf-8",
        )
        heading_text = "Competing interests in 4000 reports"
    document = built(project)
    returned = rewrite(
        document,
        tmp_path / "runin.docx",
        _heading_joined(heading_text, "None declared.", edited),
    )
    if after_build == "retitled":
        source.write_text(
            source.read_text(encoding="utf-8").replace(
                "# Competing interests", "# Conflicts of interest", 1
            ),
            encoding="utf-8",
        )
    else:
        fragment = project / "results" / "01_disproportionality.json"
        data = json.loads(fragment.read_text(encoding="utf-8"))
        data["values"]["cohort.n_reports"].update(value=4100, display="4100")
        fragment.write_text(json.dumps(data, indent=2), encoding="utf-8")
        write_digest(fragment)
    before = source.read_text(encoding="utf-8")
    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply", "--force"]) == 1
    assert source.read_text(encoding="utf-8") == before
    out = capsys.readouterr().out
    assert "deleted in Word" not in out, out
    assert "not the one the document was sent with" in out, out


def _appended(xml: str, opening: str, text: str) -> str:
    """`text` pasted onto the end of the tagged paragraph opening `opening`."""
    (paragraph,) = [p for p in tagged_xml(xml) if f">{opening}" in p]
    run = f'<w:r><w:t xml:space="preserve">{text}</w:t></w:r>'
    return xml.replace(paragraph, paragraph[: -len("</w:p>")] + run + "</w:p>", 1)


@needs_pandoc
@pytest.mark.parametrize("paste", [False, True], ids=["cut", "cut-and-pasted"])
@pytest.mark.parametrize("changed", ["heading-retitled-in-the-md", "result-changed"])
def test_a_paragraph_cut_beside_a_changed_heading_is_not_written_twice(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], paste: bool, changed: str
) -> None:
    """A paragraph cut in Word without Track Changes leaves its identifier on the heading
    after it, and that heading is not the one the document was sent with: retitled in the
    .md since the build, or the document forced in after a result changed. Kept on the
    heading for the refusal of a changed heading, the identifier gave the cut paragraph text
    again, so it was no longer missing, and the paragraph it was pasted onto merged holding
    its words: the sentence was in the source twice. Refused, and written once."""
    import json

    from manuscript_guard.cli import main
    from manuscript_guard.digests import write_digest

    document = built(project)
    source = project / "manuscript" / "main.md"
    if changed == "heading-retitled-in-the-md":
        cut, words = "This analysis asks", "whether the signal extends"
        onto = "Drug-induced hepatic injury remains"
        pasted = (
            " Moreover, this analysis asks whether the signal extends to example-drug "
            "specifically."
        )
    else:
        cut, words = "The synthetic dataset", "the code that generates it"
        onto = "Hepatic injury is the single event term"
        pasted = (
            " Likewise, the synthetic dataset, the code that generates it and the analysis that "
            "reads it are all in this repository. No real patient data were used, and no ethical "
            "approval was required."
        )

    def edit(xml: str) -> str:
        (paragraph,) = [p for p in tagged_xml(xml) if f">{cut}" in p]
        xml = _word_delete(xml, paragraph)
        if changed == "result-changed":
            xml = xml.replace(">Data availability</w:t>", ">Availability of data</w:t>", 1)
            xml = xml.replace(">Funding</w:t>", ">Grants</w:t>", 1)
        return _appended(xml, onto, pasted) if paste else xml

    returned = rewrite(document, tmp_path / "slid.docx", edit)
    if changed == "heading-retitled-in-the-md":
        source.write_text(
            source.read_text(encoding="utf-8").replace("# Methods", "# Materials and methods", 1),
            encoding="utf-8",
        )
    else:
        fragment = project / "results" / "01_disproportionality.json"
        data = json.loads(fragment.read_text(encoding="utf-8"))
        data["values"]["cohort.n_reports"].update(value=4100, display="4100")
        fragment.write_text(json.dumps(data, indent=2), encoding="utf-8")
        write_digest(fragment)
    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply", "--force"]) == 1
    out = capsys.readouterr().out
    assert source.read_text(encoding="utf-8").lower().count(words) == 1, out


_DATA_REWORDED = (
    "All of the synthetic dataset, the code that generates it and the analysis that reads it "
    "are in this repository. No real patient data were used, so no ethical approval was "
    "required."
)
_DATA_APPENDED = (
    " Likewise, the synthetic dataset, the code that generates it and the analysis that reads "
    "it are all in this repository. No real patient data were used, and no ethical approval "
    "was required."
)


@needs_pandoc
@pytest.mark.parametrize(
    ("changed", "what"),
    [
        (changed, what)
        for changed in ("heading-before-retitled", "comment-added-after", "result-changed")
        for what in ("deleted", "moved-reworded", "appended")
        if (changed, what) != ("result-changed", "appended")
    ],
)
def test_a_paragraph_cut_onto_an_unchanged_heading_is_still_reported_deleted_or_moved(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], changed: str, what: str
) -> None:
    """A paragraph cut without Track Changes leaves its identifier on the heading after it,
    and that heading is unchanged: what changed since the build is on the paragraph's other
    side - the heading before it retitled in the .md, a comment added after it, or the
    heading before it retitled in a document forced in after a result changed. The refusal
    for a changed heading beside it is for an identifier taken off by the heading's style;
    one taken off by its exact text sits on a heading as it was sent, where no join can be.
    Refused for it, the paragraph lost its report of being deleted or moved in Word, and
    with it the warning not to retype Word's copy."""
    from manuscript_guard.cli import main

    document = built(project)
    source = project / "manuscript" / "main.md"
    if changed == "result-changed":
        cut, words = "This work received no funding.", "received no funding"
        reworded = "This work received no funding at all."
    else:
        cut, words = "The synthetic dataset", "the code that generates it"
        reworded = _DATA_REWORDED

    def edit(xml: str) -> str:
        (paragraph,) = [p for p in tagged_xml(xml) if f">{cut}" in p]
        xml = _word_delete(xml, paragraph)
        if changed == "result-changed":
            xml = xml.replace(">Funding</w:t>", ">Funding sources</w:t>", 1)
        if what == "moved-reworded":
            (after,) = [p for p in tagged_xml(xml) if ">Disproportionality is not incidence" in p]
            new = f'<w:p><w:r><w:t xml:space="preserve">{reworded}</w:t></w:r></w:p>'
            xml = xml.replace(after, after + new, 1)
        elif what == "appended":
            xml = _appended(xml, "Hepatic injury is the single event term", _DATA_APPENDED)
        return xml

    returned = rewrite(document, tmp_path / "slid.docx", edit)
    if changed == "result-changed":
        import json

        from manuscript_guard.digests import write_digest

        fragment = project / "results" / "01_disproportionality.json"
        data = json.loads(fragment.read_text(encoding="utf-8"))
        data["values"]["cohort.n_reports"].update(value=4100, display="4100")
        fragment.write_text(json.dumps(data, indent=2), encoding="utf-8")
        write_digest(fragment)
    else:
        text = source.read_text(encoding="utf-8")
        if changed == "heading-before-retitled":
            text = text.replace("# Data availability", "# Data and code availability", 1)
        else:
            text = text.replace("\n# Funding", "\n<!-- check the licence -->\n\n# Funding", 1)
        source.write_text(text, encoding="utf-8")
    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply", "--force"]) == 1
    out = capsys.readouterr().out
    assert source.read_text(encoding="utf-8").count(words) == 1, out
    assert re.search(rf"(deleted|moved) in Word, left in place here: {re.escape(cut)}", out), out


@needs_pandoc
@pytest.mark.parametrize("reworded", [False, True], ids=["joined", "joined-and-reworded"])
def test_a_heading_joined_with_track_changes_on_is_not_reported_deleted(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], reworded: bool
) -> None:
    """The same join made with Track Changes on: the heading's paragraph mark tracked as
    deleted, so the heading runs on into the paragraph under it and opens the block, whose
    role is then the heading's. "Not applicable." under a long heading was reported deleted,
    and so it was again once reworded, tracked, in the same round."""
    from manuscript_guard.cli import main

    source = project / "manuscript" / "main.md"
    source.write_text(
        source.read_text(encoding="utf-8").replace(
            "# Competing interests",
            "# Ethics approval and consent to participate\n\nNot applicable.\n\n"
            "# Competing interests",
            1,
        ),
        encoding="utf-8",
    )
    document = built(project)
    before = source.read_text(encoding="utf-8")

    def join(xml: str) -> str:
        heading = re.search(
            r"<w:p>(<w:pPr>(?:(?!<w:p>).)*?</w:pPr>)(?:(?!<w:p>).)*?"
            r">Ethics approval and consent to participate</w:t>",
            xml,
            re.DOTALL,
        )
        assert heading, "the heading is in the document"
        props = heading.group(1)
        at = heading.start(1)
        xml = xml[:at] + _tracked_mark(props, "del") + xml[at + len(props) :]
        if reworded:
            run = re.search(r"<w:r>(?:(?!<w:r>).)*?>Not applicable\.</w:t></w:r>", xml, re.DOTALL)
            assert run, "the paragraph's text is one run"
            new = run.group(0).replace("Not applicable.", "Not applicable; no human participants.")
            tracked = _tracked_runs(run.group(0), "del") + _tracked_runs(new, "ins")
            xml = xml.replace(run.group(0), tracked, 1)
        return xml

    returned = rewrite(document, tmp_path / "tracked-runin.docx", join)
    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    assert source.read_text(encoding="utf-8") == before
    out = capsys.readouterr().out
    assert "joined with the heading" in out, out
    assert "deleted in Word" not in out, out


@needs_pandoc
def test_a_paragraph_sent_with_a_captions_style_keeps_its_identifier(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A paragraph the source styles as a caption itself - a table note in a custom-style
    div - carries an identifier with that role. Only an identifier that slid onto a caption
    has no place there: reworded in Word, the note was reported deleted, where it merged."""
    from manuscript_guard.cli import main

    note = "Counts are of reports, not of patients."
    reworded = "Each report is counted once, whatever the number of patients it describes."
    source = project / "manuscript" / "main.md"
    source.write_text(
        source.read_text(encoding="utf-8").replace(
            "# Discussion",
            f'::: {{custom-style="Caption"}}\n\n{note}\n\n:::\n\n# Discussion',
            1,
        ),
        encoding="utf-8",
    )
    document = built(project)

    def reword(xml: str) -> str:
        (paragraph,) = [p for p in tagged_xml(xml) if note in p]
        assert "Caption" in paragraph, "pandoc styled the note as a caption"
        return xml.replace(paragraph, paragraph.replace(note, reworded), 1)

    returned = rewrite(document, tmp_path / "note.docx", reword)
    capsys.readouterr()
    code = main(["import", str(returned), str(project), "--apply"])
    out = capsys.readouterr().out
    assert "deleted in Word" not in out, out
    assert code == 0, out
    assert reworded in source.read_text(encoding="utf-8")


@needs_pandoc
def test_a_rewording_merges_in_a_paragraph_pandoc_typeset(project: Path, tmp_path: Path) -> None:
    """End to end, through pandoc's own smart punctuation rather than a guess at it."""
    from manuscript_guard.cli import main

    source = project / "manuscript" / "main.md"
    typeset = "restriction on age or sex -- the generator's only rule."
    source.write_text(
        source.read_text(encoding="utf-8").replace(
            "restriction on age or sex.", typeset, 1
        ),
        encoding="utf-8",
    )
    document = built(project)
    returned = rewrite(
        document,
        tmp_path / "typeset.docx",
        lambda xml: xml.replace("Reports were included", "Reports were all included", 1),
    )
    assert main(["import", str(returned), str(project), "--apply"]) == 0
    after = source.read_text(encoding="utf-8")
    assert "Reports were all included" in after
    assert "{{results.cohort.n_years}}" in after
    assert closed(after)


MARKUP = {
    "apostrophe": "The drug's ratio was {{results.ror.point}} overall.",
    "quotes": 'The so-called "signal" was {{results.ror.point}}.',
    "dashes": "Rates -- and odds --- were {{results.ror.point}} here.",
    "ellipsis": "Odds... were {{results.ror.point}} here.",
    "emphasis": "The *striking* and **strong** ratio was {{results.ror.point}}.",
    "code": "Run with `--offline_mode`, the ratio was {{results.ror.point}}.",
    # A token against the code's closing backtick. The bookmark's own backtick joined it, and
    # pandoc wrote the code into the document as raw XML: with `<` or `&` in it, the marked
    # build was not a readable .docx, and import stopped for the whole manuscript.
    "after-code": "Filtered on `age<limit`{{results.ror.point}} as planned.",
    "citation-after-code": "As in `x&y`[@fictionalClassSignal2019] it was {{results.ror.point}}.",
    "code-opening-the-paragraph": "`age<limit`{{results.ror.point}} was the cut-off ratio.",
    "after-double-backtick-code": "Filtered on ``a`b<c``{{results.ror.point}} as planned.",
    "escape": "The ratio \\*was\\* {{results.ror.point}} here.",
    "super-and-subscript": "Per m^2^ of H~2~O, the ratio was {{results.ror.point}}.",
    "intraword-underscore": "The file_name ratio was {{results.ror.point}}.",
    "abbreviations": "As Dr. Smith noted, e.g. here, the ratio was {{results.ror.point}}.",
    "narrative-citation": "As @fictionalClassSignal2019 found, it was {{results.ror.point}}.",
    "prefixed-citation": "It was {{results.ror.point}} [see @fictionalClassSignal2019, p. 3].",
    "span": "The [ratio]{.smallcaps} was {{results.ror.point}}.",
    "strikeout": "The ~~old~~ ratio was {{results.ror.point}}.",
    "citations-in-a-row": "Both [@fictionalClassSignal2019], [@fictionalHepaticCohort2021] "
    "agree on {{results.ror.point}}.",
    "value-ends-it": "The reporting odds ratio was {{results.ror.point}}.",
    "bracket-inside-citation": "Quoted [@fictionalClassSignal2019, p. 3 [emphasis added]] as "
    "{{results.ror.point}}.",
    "narrative-with-locator": "As @fictionalClassSignal2019 [p. 3] found, it was "
    "{{results.ror.point}}.",
    "interval": "The interval was [{{results.ror.ci_low}}, {{results.ror.ci_high}}] here.",
    "binding-inside-citation": "As shown [@fictionalClassSignal2019, table "
    "{{results.cohort.n_years}}], it was {{results.ror.point}}.",
    "narrative-then-bracketed": "As @fictionalClassSignal2019 [@fictionalHepaticCohort2021] "
    "found, it was {{results.ror.point}}.",
    "locator-on-the-next-line": "As @fictionalClassSignal2019\n[p. 3] found, it was "
    "{{results.ror.point}}.",
    "at-sign-in-code": "Run `fit(@cohort)` and the ratio was {{results.ror.point}}.",
    "narrative-then-suppressed": "As @fictionalClassSignal2019 [-@fictionalHepaticCohort2021] "
    "found, it was {{results.ror.point}}.",
    "locator-without-a-space": "As @fictionalClassSignal2019[p. 3] found, it was "
    "{{results.ror.point}}.",
    "link-after-a-key": "As @fictionalClassSignal2019 [the protocol](https://example.org) "
    "says, it was {{results.ror.point}}.",
    "at-sign-in-a-link-address": "See [the thread](https://mastodon.social/@someone); it was "
    "{{results.ror.point}}.",
}


@needs_pandoc
def test_every_way_pandoc_renders_prose_still_takes_a_rewording(project: Path) -> None:
    """Asserted on pandoc's own output rather than on a guess at it.

    The token extents come from a second build with every binding and citation bookmarked,
    so two things must hold for each paragraph: marking changed nothing a co-author sees,
    and a rewording merges with every token back in the source.
    """
    from manuscript_guard.build import OFFLINE, assemble, build_document
    from manuscript_guard.contracts import load_namespace, load_project
    from manuscript_guard.roundtrip import align, read_blocks, tagged_paragraphs

    main_md = project / "manuscript" / "main.md"
    main_md.write_text(
        main_md.read_text(encoding="utf-8") + "\n\n# More\n\n" + "\n\n".join(MARKUP.values()),
        encoding="utf-8",
    )
    projekt, _ = load_project(project)
    namespace, results, _lit, _r = load_namespace(projekt)
    plain = project / "build" / "plain.docx"
    marked = project / "build" / "marked.docx"
    build_document(projekt, assemble(projekt, namespace, results)[0], mode=OFFLINE, output=plain)
    build_document(
        projekt, assemble(projekt, namespace, results, mark=True)[0], mode=OFFLINE, output=marked
    )
    sent = {b.names[0]: b for b in read_blocks(plain) if b.names}
    extents = {b.names[0]: b for b in read_blocks(marked) if b.names}
    assert sent.keys() == extents.keys()

    by_source = {entry[1]: name for name, entry in tagged_paragraphs(projekt).items()}
    for label, source in MARKUP.items():
        name = by_source[source]
        assert extents[name].text == sent[name].text, f"{label}: marking changed the text"
        rendered = sent[name].text
        aligned = align(source, rendered, rendered + " Indeed.", extents[name].tokens)
        assert aligned.rebuilt is not None, f"{label}: {aligned}"
        assert aligned.rebuilt.startswith(source[:-1]), f"{label}: {aligned.rebuilt}"
        # An edit at the start, where the markup is: what the build printed of that stretch
        # is checked against the source, and typesetting alone must not fail that check.
        opened = align(source, rendered, "Indeed. " + rendered, extents[name].tokens)
        assert not opened.unaligned, f"{label}: an edit at the start was refused as unread"
    for name, block in sent.items():
        assert extents[name].text == block.text, f"marking changed {block.text[:60]!r}"


@needs_pandoc
def test_a_value_ending_a_sentence_takes_a_rewording_end_to_end(
    project: Path, tmp_path: Path
) -> None:
    """Guessing the extents, the final "." was found inside "3.84" and the paragraph was
    refused as "'3' comes from results.ror.point" - a value nobody had changed."""
    from manuscript_guard.cli import main

    source = project / "manuscript" / "main.md"
    sentence = "The odds ratio for bleeding was {{results.ror.point}}."
    source.write_text(
        source.read_text(encoding="utf-8") + "\n\n# Bleeding\n\n" + sentence + "\n",
        encoding="utf-8",
    )
    returned = rewrite(
        built(project),
        tmp_path / "bleeding.docx",
        lambda xml: xml.replace("for bleeding was", "for major bleeding was", 1),
    )
    assert main(["import", str(returned), str(project), "--apply"]) == 0
    after = source.read_text(encoding="utf-8")
    assert "The odds ratio for major bleeding was {{results.ror.point}}." in after


@needs_pandoc
def test_a_token_straight_after_inline_code_leaves_import_working(
    project: Path, tmp_path: Path
) -> None:
    """The bookmark's backtick joined the code's closing one, pandoc wrote `age<65` into the
    marked build as raw XML, and that build was not a readable .docx: `import` exited 2 over
    an internal file the author had never seen, for every paragraph of the manuscript."""
    from manuscript_guard.cli import main

    source = project / "manuscript" / "main.md"
    sentence = "Cases were filtered on `dose<limit`{{results.ror.point}} as the protocol planned."
    source.write_text(
        source.read_text(encoding="utf-8") + "\n\n# Filters\n\n" + sentence + "\n",
        encoding="utf-8",
    )
    document = built(project)
    assert main(["import", str(document), str(project)]) == 0
    returned = rewrite(
        document,
        tmp_path / "filters.docx",
        lambda xml: xml.replace("the protocol planned", "the protocol first planned", 1),
    )
    assert main(["import", str(returned), str(project), "--apply"]) == 0
    after = source.read_text(encoding="utf-8")
    assert "`dose<limit`{{results.ror.point}} as the protocol first planned." in after


@needs_pandoc
def test_a_binding_inside_inline_code_is_left_unmarked(project: Path) -> None:
    """Pandoc reads no bookmark inside code: marked there, the raw spans broke the code open
    and printed their own syntax. The binding is left unmarked, so a rewording of its
    paragraph is refused, as one whose extents cannot be read is."""
    from manuscript_guard.build import OFFLINE, assemble, build_document
    from manuscript_guard.contracts import load_namespace, load_project
    from manuscript_guard.roundtrip import align, read_blocks, tag, tagged_paragraphs

    sentence = "Coded as `n < {{results.ror.point}}` in the script."
    assert "{=openxml}" not in tag(sentence + "\n", "main.md", mark=True)
    main_md = project / "manuscript" / "main.md"
    main_md.write_text(
        main_md.read_text(encoding="utf-8") + "\n\n# Code\n\n" + sentence + "\n",
        encoding="utf-8",
    )
    projekt, _ = load_project(project)
    namespace, results, _lit, _r = load_namespace(projekt)
    plain = project / "build" / "plain.docx"
    marked = project / "build" / "marked.docx"
    build_document(projekt, assemble(projekt, namespace, results)[0], mode=OFFLINE, output=plain)
    build_document(
        projekt, assemble(projekt, namespace, results, mark=True)[0], mode=OFFLINE, output=marked
    )
    name = {entry[1]: n for n, entry in tagged_paragraphs(projekt).items()}[sentence]
    sent = {b.names[0]: b for b in read_blocks(plain) if b.names}[name]
    extents = {b.names[0]: b for b in read_blocks(marked) if b.names}[name]
    assert extents.text == sent.text and extents.tokens == ()
    assert align(sentence, sent.text, sent.text + " Indeed.", extents.tokens).rebuilt is None


@needs_pandoc
def test_an_unreadable_marked_build_refuses_rather_than_stopping(
    project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    """Whatever else can make pandoc write a marked build that will not open, it is the
    build import reads token positions from, not the document the co-author returned. Now
    the run carries on without the positions: a reworded paragraph holding a binding or a
    citation is refused, one without is merged, and the report says why."""
    from manuscript_guard import roundtrip
    from manuscript_guard.cli import main

    reader = roundtrip.read_blocks

    def unreadable(document: Path):
        if document.name == "reference-tokens.docx":
            raise roundtrip.RoundTripError(f"{document.name} is not a readable .docx: broken")
        return reader(document)

    source = project / "manuscript" / "main.md"
    with_token = "The odds ratio for bleeding was {{results.ror.point}} in the end."
    without = "Bleeding was the event that mattered most here."
    source.write_text(
        source.read_text(encoding="utf-8") + f"\n\n# Bleeding\n\n{with_token}\n\n{without}\n",
        encoding="utf-8",
    )
    returned = rewrite(
        built(project),
        tmp_path / "bleeding.docx",
        lambda xml: xml.replace("in the end", "at the end", 1).replace(
            "mattered most here", "mattered most of all here", 1
        ),
    )
    monkeypatch.setattr(roundtrip, "read_blocks", unreadable)
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    report = capsys.readouterr()
    assert "binding or citation" in report.err + report.out
    after = source.read_text(encoding="utf-8")
    assert with_token in after, "a paragraph with a token was merged without its extents"
    assert "Bleeding was the event that mattered most of all here." in after


@needs_pandoc
def test_a_link_to_a_heading_beside_a_binding_is_not_deleted_end_to_end(
    project: Path, tmp_path: Path
) -> None:
    """`[Bleeding]` is a link to the heading, and Word's text holds only its words: an edit
    beside it wrote the paragraph back without the link, with exit 0."""
    from manuscript_guard.cli import main

    source = project / "manuscript" / "main.md"
    sentence = "As detailed in [Bleeding], the ratio was {{results.ror.point}} overall."
    source.write_text(
        source.read_text(encoding="utf-8") + "\n\n# Bleeding\n\n" + sentence + "\n",
        encoding="utf-8",
    )
    returned = rewrite(
        built(project),
        tmp_path / "bleeding.docx",
        lambda xml: xml.replace("As detailed in", "As described in", 1),
    )
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    assert sentence in source.read_text(encoding="utf-8")


@needs_pandoc
def test_a_full_stop_typed_against_a_citation_does_not_print_its_key_end_to_end(
    project: Path, tmp_path: Path
) -> None:
    """With the space after a full stop deleted in Word, the citation merged as
    `cohort.@fictionalClassSignal2019`, which pandoc prints as the key, and `check` passed."""
    from manuscript_guard.cli import main
    from manuscript_guard.roundtrip import paragraph_text

    source = project / "manuscript" / "main.md"
    sentence = (
        "The signal was clear in this cohort. @fictionalClassSignal2019 reported a ratio of "
        "{{results.ror.point}}."
    )
    source.write_text(
        source.read_text(encoding="utf-8") + "\n\n# Bleeding\n\n" + sentence + "\n",
        encoding="utf-8",
    )
    returned = rewrite(
        built(project),
        tmp_path / "bleeding.docx",
        # The space after the full stop is a run of its own.
        lambda xml: xml.replace(
            'clear in this cohort.</w:t></w:r><w:r><w:t xml:space="preserve"> </w:t>',
            'clear in the whole cohort.</w:t></w:r><w:r><w:t xml:space="preserve"></w:t>',
            1,
        ),
    )
    assert "whole cohort." in "".join(paragraph_text(returned).values())
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    assert sentence in source.read_text(encoding="utf-8")


@needs_pandoc
def test_a_citation_after_et_al_takes_a_rewording_end_to_end(
    project: Path, tmp_path: Path
) -> None:
    """Marked, the citation after "et al." got pandoc's no-break space where the plain build
    has a plain one, so the extents were distrusted and every edit to the paragraph was
    refused as "could not be told apart from its prose"."""
    from manuscript_guard.cli import main

    source = project / "manuscript" / "main.md"
    sentence = "Smith et al. [@fictionalHepaticCohort2021] found a ratio of {{results.ror.point}}."
    source.write_text(
        source.read_text(encoding="utf-8") + "\n\n# Bleeding\n\n" + sentence + "\n",
        encoding="utf-8",
    )
    returned = rewrite(
        built(project),
        tmp_path / "bleeding.docx",
        lambda xml: xml.replace("found a ratio of", "reported a ratio of", 1),
    )
    assert main(["import", str(returned), str(project), "--apply"]) == 0
    assert sentence.replace("found", "reported") in source.read_text(encoding="utf-8")


@needs_pandoc
@pytest.mark.parametrize(
    ("paragraph", "was", "now", "code"),
    [
        pytest.param(
            "Run the tool with `--offline` and the ratio was {{results.ror.point}} overall.",
            "Run the tool",
            "Start the tool",
            "--offline",
            id="dashes-beside-a-binding",
        ),
        pytest.param(
            "A comment is opened with `<!--` in the source files.",
            "is opened",
            "is started",
            "<!--",
            id="comment-marker",
        ),
        pytest.param(
            'Quote it as `"exact"` or `...` in the query string.',
            "Quote it",
            "Write it",
            '"exact"',
            id="quotes-and-dots",
        ),
    ],
)
def test_code_beside_an_edit_is_never_typeset(
    project: Path, tmp_path: Path, paragraph: str, was: str, now: str, code: str
) -> None:
    """Rebuilt from Word's text, the code span came back as prose, and pandoc typeset it:
    `--offline` printed as "–offline" and `<!--` as "<!–", and import exited 0. Whatever
    import does with the edit, the next build prints the code as it was written."""
    from manuscript_guard.cli import main
    from manuscript_guard.roundtrip import paragraph_text

    source = project / "manuscript" / "main.md"
    source.write_text(
        source.read_text(encoding="utf-8") + "\n\n# Tools\n\n" + paragraph + "\n",
        encoding="utf-8",
    )
    returned = rewrite(
        built(project), tmp_path / "tools.docx", lambda xml: xml.replace(was, now, 1)
    )
    assert now in "".join(paragraph_text(returned).values()), "the edit reached the document"
    main(["import", str(returned), str(project), "--apply"])
    printed = "".join(paragraph_text(built(project)).values())
    assert code in printed, printed[-300:]


@needs_pandoc
def test_a_paragraph_split_in_word_is_not_truncated(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The first half keeps the identifier, so the merge replaced the whole source paragraph
    with its first sentence and the rest of it was gone."""
    from manuscript_guard.cli import main

    document = built(project)
    source = project / "manuscript" / "main.md"
    before = source.read_text(encoding="utf-8")

    split = (
        'data generator.</w:t></w:r></w:p><w:p><w:pPr><w:pStyle w:val="BodyText" /></w:pPr>'
        '<w:r><w:t xml:space="preserve">Real work'
    )
    returned = rewrite(
        document,
        tmp_path / "split.docx",
        lambda xml: xml.replace("data generator. Real work", split, 1),
    )
    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    assert source.read_text(encoding="utf-8") == before
    assert "split" in capsys.readouterr().out


def _refusal_of(printed: str, shown: str) -> str:
    """The refusal `import` printed for the paragraph whose changed stretch, as the dry run
    shows it, holds `shown`: from its line to the next blank line."""
    at = printed.index(shown)
    start = printed.rfind("\n\n", 0, at) + 2
    end = printed.find("\n\n", at)
    return " ".join(printed[start : end if end != -1 else None].split())


@needs_pandoc
def test_the_paragraph_after_a_split_is_told_it_is_its_neighbour(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A paragraph split in Word, and one word of the next one reworded. Both are refused,
    and the next one was refused with the split's own message, "split in two in Word": the
    author read a wrong diagnosis, and missed that the rewording was theirs to carry over.
    The split keeps its message; the paragraph after it is told the new paragraph is before
    it, which one that is, and that its own edit is made in the .md."""
    from manuscript_guard.cli import main

    document = built(project)
    source = project / "manuscript" / "main.md"
    before = source.read_text(encoding="utf-8")
    split = (
        'data generator.</w:t></w:r></w:p><w:p><w:pPr><w:pStyle w:val="BodyText" /></w:pPr>'
        '<w:r><w:t xml:space="preserve">Real work'
    )
    returned = rewrite(
        document,
        tmp_path / "split.docx",
        lambda xml: xml.replace("data generator. Real work", split, 1).replace(
            "The reporting odds ratio was computed", "The reporting odds ratio was calculated", 1
        ),
    )
    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    assert source.read_text(encoding="utf-8") == before
    printed = capsys.readouterr().out
    # Each found by the stretch the dry run shows of it: the split one by what is left of it,
    # the one after by its rewording.
    split_said = _refusal_of(printed, "+ ... used by the data generator.\n")
    assert "split in two in Word" in split_said, split_said
    after = _refusal_of(printed, "+ The reporting odds ratio was calculated")
    assert "split in two in Word, new text written next to it" not in after, after
    assert "after a new paragraph, 'Real work would need a case definition" in after, after
    assert "was not split itself" in after and "own edit in the .md" in after, after


#: A document Word 16 saved itself: see the test that reads it.
SPLIT_IN_WORD = Path(__file__).parent / "data" / "word" / "split-beside-reworded.docx"


@needs_pandoc
def test_word_s_own_split_and_the_reworded_paragraph_after_it_are_told_apart(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Word 16 saved this document itself (2026-11-05, over COM, Track Changes off), from a
    build of the example: the space after "data generator." replaced by a paragraph mark
    (`Range.InsertParagraph`), and "computed" typed over with "calculated" in the next
    paragraph. Word left the identifier's bookmark on the first half, gave the second half
    none and the first half's style, wrote its own style ids (`a0` for Body Text, as its
    Japanese interface names it) and a `lastRenderedPageBreak`. The person who saved it is
    renamed `Ana Author` in `docProps/core.xml`; nothing else was changed, but for the
    example's sentence that is no longer a claim of absence, whose words were changed in
    document.xml on 2026-11-08 to match the example (item 4).
    It carries this build's properties, its source stamp and its record of paragraphs, as
    the fixtures of `tests/test_filed_comments.py` do, since the build it was saved from
    may print its results otherwise. Both paragraphs are refused, each with its own reason."""
    from manuscript_guard.cli import main

    with zipfile.ZipFile(built(project)) as fresh:
        custom = fresh.read("docProps/custom.xml")
    returned = tmp_path / "split.docx"
    with zipfile.ZipFile(SPLIT_IN_WORD) as zin, zipfile.ZipFile(returned, "w") as zout:
        for item in zin.infolist():
            zout.writestr(item, custom if item.filename == "docProps/custom.xml"
                          else zin.read(item.filename))  # fmt: skip
    source = project / "manuscript" / "main.md"
    before = source.read_text(encoding="utf-8")
    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    assert source.read_text(encoding="utf-8") == before
    printed = capsys.readouterr().out
    # Each refusal is found by its own reason, not by what the dry run shows of its paragraph,
    # and there are exactly two: one with the split's message (in which "split in two in
    # Word" alone would also match the neighbour's "another paragraph split in two in Word"),
    # one with the neighbour's, naming the new paragraph (review of #518).
    refused = [block for block in printed.split("\n\n") if "NOT merged into" in block]
    # The build Word's copy was saved from printed that machine's Python and statsmodels; a
    # build elsewhere prints its own, and that paragraph is refused as a changed number. It
    # is set aside here, and nothing else may be (CI's Ubuntu job on #518).
    refused = [
        block for block in refused
        if not (keys := re.findall(r"comes from (\S+?)\. ", block))
        or not all(key.startswith("results.software.") for key in keys)
    ]
    assert len(refused) == 2, printed
    split_said = [b for b in refused if "split in two in Word, new text written next to it" in b]
    after = [b for b in refused if "after a new paragraph, 'Real work would need a case" in b]
    assert len(split_said) == 1 and len(after) == 1, printed
    assert "after a new paragraph" not in split_said[0], split_said[0]
    assert "own edit in the .md" in after[0], after[0]


def _unexplained(printed: str) -> list[str]:
    """What `import` refused, but for a paragraph refused only for a software version the
    machine Word's copy was built on printed otherwise (CI's Ubuntu job on #518)."""
    refused = [block for block in printed.split("\n\n") if "NOT merged into" in block]
    return [
        block for block in refused
        if not (keys := re.findall(r"comes from (\S+?)\. ", block))
        or not all(key.startswith("results.software.") for key in keys)
    ]  # fmt: skip


#: A live build of the example, its reference list still Zotero's placeholder, with its last
#: paragraph deleted in Word 16: see the test that reads it.
LIVE_LAST_DELETED = WORD_SAVED / "live-last-paragraph-deleted.docx"


@needs_pandoc
@pytest.mark.parametrize("inside", [False, True], ids=["as-word-left-it", "on-the-placeholder"])
def test_a_paragraph_deleted_before_the_live_reference_list_is_not_written_over(
    project: Path, tmp_path: Path, monkeypatch, capsys: pytest.CaptureFixture[str], inside: bool
) -> None:
    """Word 16 saved this document itself (2026-11-09, over COM, Track Changes off), from a
    live build of the example (`_built_live`): "None declared.", the last paragraph, deleted
    with `Range.Delete`. The paragraph after it is the reference list as the build leaves it
    until Zotero refreshes it: one paragraph with no style, holding the `ADDIN ZOTERO_BIBL`
    field and its placeholder, "{Bibliography: in Word, open the Zotero tab and click
    Refresh}". Its creator is renamed `Ana Author`.

    Word left the deleted paragraph's bookmark between the two paragraphs, where it names
    none. DESIGN.md had it on the placeholder, as Word leaves one in front of the next
    paragraph's text elsewhere, and its text written over "None declared."; that shape is
    made here by moving the bookmark inside. Either way the paragraph is reported deleted and
    left in place in the source: an identifier on a block of a kind the build gives none of
    its own is taken off it (#120), and the comparison build has the placeholder too."""
    from manuscript_guard.cli import main
    from manuscript_guard.roundtrip import read_blocks

    built = _built_live(project, tmp_path, monkeypatch, capsys)
    returned = _restamped(LIVE_LAST_DELETED, built, tmp_path / "back.docx")
    if inside:
        mark = '<w:bookmarkStart w:id="25" w:name="mg-p-maincbb16c-60"/><w:bookmarkEnd w:id="25"/>'

        def onto_the_placeholder(xml: str) -> str:
            assert xml.count(mark) == 1
            at = xml.index(mark) + len(mark)
            opened = xml.index(">", xml.index("<w:p ", at)) + 1
            return xml[: xml.index(mark)] + xml[at:opened] + mark + xml[opened:]

        returned = rewrite(returned, tmp_path / "inside.docx", onto_the_placeholder)
        assert [b.names for b in read_blocks(returned) if "Bibliography:" in b.text] == [
            ("mg-p-maincbb16c-60",)
        ]
    source = project / "manuscript" / "main.md"
    before = source.read_text(encoding="utf-8")
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    printed = capsys.readouterr().out
    assert source.read_text(encoding="utf-8") == before, printed
    assert "deleted in Word, left in place here: None declared." in printed, printed
    assert not _unexplained(printed), printed


#: What the example's last paragraph says in the build Word saved the documents below from:
#: a footnote, a link and an equation, each of which Word keeps outside the paragraph's text.
NOTED = (
    "None declared.^[Checked against the register by hand.] The form is at "
    "[the register](https://example.org/register) and the rule is $a + b = c$ for all."
)


def _built_noted(project: Path) -> Path:
    """The example built with its last paragraph as `NOTED`, as it stood when Word saved the
    documents read against it: before it cited a work by its DOI."""
    from manuscript_guard.cli import main

    before_the_example_cited_a_doi(project)
    source = project / "manuscript" / "main.md"
    text = source.read_text(encoding="utf-8")
    assert "None declared." in text
    source.write_text(text.replace("None declared.", NOTED, 1), encoding="utf-8", newline="\n")
    assert main(["build", str(project), "--offline"]) == 0
    return project / "build" / "manuscript.docx"


@needs_pandoc
@pytest.mark.parametrize(
    ("saved", "named"),
    [
        pytest.param("footnote-edited.docx", "a footnote", id="footnote-edited"),
        pytest.param("footnote-edited-tracked.docx", "a footnote", id="footnote-edited-tracked"),
        pytest.param("footnote-deleted.docx", "a footnote", id="footnote-deleted"),
        pytest.param("equation-edited.docx", "an equation", id="equation-edited"),
        pytest.param("link-address-changed.docx", "a link's address", id="link-address"),
    ],
)
def test_what_word_keeps_outside_a_paragraph_s_text_is_compared_and_refused(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], saved: str, named: str
) -> None:
    """Word 16 saved each of these documents itself (2026-11-09, over COM), from a build of
    the example whose last paragraph is `NOTED`: the footnote's "by hand" typed over with
    "twice" (`Range.Find.Execute`), with Track Changes off and on, the footnote deleted
    (`Footnotes(1).Delete`), the equation's last letter typed over with "d", and the link's
    address set to another (`Hyperlinks(1).Address`). Word renumbered the footnote and the
    link's relationship. Their creator is renamed `Ana Author`, and so is the reviewer of the
    tracked change.

    Word keeps a footnote's text in `footnotes.xml`, an equation in `m:t` runs and a link's
    address in the relationships, and `import` read none of them: each edit left the
    paragraph's text as it was, nothing was merged, and the import said nothing had come
    back. Now each is compared with the document as sent, and the paragraph is refused,
    naming what changed and saying where to make the edit."""
    from manuscript_guard.cli import main

    built = _built_noted(project)
    returned = _restamped(WORD_SAVED / saved, built, tmp_path / "back.docx")
    source = project / "manuscript" / "main.md"
    before = source.read_text(encoding="utf-8")
    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    printed = capsys.readouterr().out
    assert source.read_text(encoding="utf-8") == before, printed
    assert "nothing came back" not in printed, printed
    refused = _unexplained(printed)
    assert len(refused) == 1, printed
    said = " ".join(refused[0].split())
    assert "None declared." in said and named in said and "in the .md" in said, said


@needs_pandoc
def test_a_document_word_saved_with_a_footnote_link_and_equation_reads_as_sent(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The same build, opened and saved in Word 16 with nothing changed: Word renumbers the
    footnote and the link's relationship and keeps the equation's runs, none of which is an
    edit, so nothing is refused."""
    from manuscript_guard.cli import main

    built = _built_noted(project)
    returned = _restamped(WORD_SAVED / "notes-links-maths-saved.docx", built, tmp_path / "b.docx")
    capsys.readouterr()
    code = main(["import", str(returned), str(project)])
    printed = capsys.readouterr().out
    assert not _unexplained(printed), printed
    assert code == (1 if "NOT merged" in printed else 0), printed


def test_a_new_paragraph_of_only_a_symbol_is_named_by_no_words(tmp_path: Path) -> None:
    """Known gaps (round 1 of #512): a new paragraph holding only a symbol with no text, a
    check box typed in Wingdings, is new text, and the reworded paragraph after it is refused
    as one after a new paragraph. That paragraph is named by its text, and it has none: the
    refusal reads "it came back after a new paragraph, ''", and the symbol is not named."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import plan_import

    _path, known = source_of(tmp_path, {"a": "The task is done."})
    sent = [Block(("a",), "The task is done.")]
    box = Block((), "", unread=("Wingdings character F0FE",))
    plan = plan_import(known, sent, [box, Block(("a",), "The task is now done.")])
    assert not plan.merged
    [refusal] = plan.refused
    assert refusal.name == "a"
    [why] = refusal.why
    assert why.startswith("it came back after a new paragraph, '': "), why
    assert "Wingdings" not in why, why


@pytest.mark.parametrize(
    ("back", "said"),
    [
        pytest.param((("footnote", "A note."),), "", id="as-sent"),
        pytest.param((("footnote", "A note, edited."),), "a footnote's text was changed",
                     id="note-edited"),
        pytest.param((), "a footnote was deleted", id="note-deleted"),
        pytest.param((("footnote", "A note."), ("link", "https://e.org/")), "a link was added",
                     id="link-added"),
        pytest.param((("link", "https://e.org/"),), "a footnote was deleted and a link was added",
                     id="two-kinds"),
        pytest.param((("footnote", "A note."), ("autolink", "https://e.org/")), "",
                     id="an-address-typed"),
    ],
)  # fmt: skip
@pytest.mark.parametrize("stale", [False, True])
def test_a_paragraph_is_refused_for_what_word_keeps_outside_its_text(
    tmp_path: Path, back: tuple, said: str, stale: bool
) -> None:
    """Its text came back as it was sent, and so the comparison of its text said nothing had:
    a footnote, an equation or a link's address edited, added or deleted is now compared, by
    what it holds, and the paragraph is refused for it, rewording and all. A document built
    from other inputs is compared with the source as it is now, so the refusal says the
    change may have been made in the .md since."""
    from manuscript_guard.merge import plan_import

    _path, known = source_of(tmp_path, {"a": "The task is done.^[A note.]"})
    sent = [Block(("a",), "The task is done.", beyond=(("footnote", "A note."),))]
    returned = [Block(("a",), "The task is done.", beyond=back)]
    plan = plan_import(known, sent, returned, stale=stale)
    if not said:
        assert plan.empty, plan
        return
    [refusal] = plan.refused
    [why] = refusal.why
    assert why.startswith(said), why
    assert ("in the .md since the build" in why) is stale, why
    assert why.endswith("Make the edit in the .md."), why


def test_an_autolink_whose_address_changed_is_said_to_have_changed() -> None:
    """A link whose words are its address is the paragraph's text and no link of its own; one
    whose address alone was changed in Word is a link now, and was said to be one added
    (round 2 of #597)."""
    from manuscript_guard.merge import _beyond_changed

    why = _beyond_changed((("autolink", "https://osf.io/abc"),), (("link", "https://osf.io/xyz"),))
    assert why.startswith("a link's address was changed"), why
    # One autolink gone and two links come: one more than an address changed.
    two = (("link", "https://b.org"), ("link", "https://c.org"))
    why = _beyond_changed((("autolink", "https://a.org"),), two)
    assert why.startswith("a link was added"), why


def test_a_split_that_took_the_footnote_is_refused_as_a_split(tmp_path: Path) -> None:
    """A paragraph split in Word with its footnote in the second half was refused as one
    whose footnote was deleted in Word, which is not what happened (round 1 of #597). What
    refuses a split or a join by its own reason comes first."""
    from manuscript_guard.merge import plan_import

    _path, known = source_of(tmp_path, {"a": "First half here. Second half.^[A note.]"})
    note = (("footnote", "A note."),)
    sent = [Block(("a",), "First half here. Second half.", beyond=note)]
    returned = [Block(("a",), "First half here."), Block((), "Second half.", beyond=note)]
    plan = plan_import(known, sent, returned)
    [refusal] = plan.refused
    [why] = refusal.why
    assert "footnote" not in why and "split" in why, why


def test_a_link_inside_a_field_is_the_field_s_and_not_compared() -> None:
    """Zotero's plugin, refreshing a live build, can link each citation it formats to the
    reference list: a link inside the citation's field, which the build never wrote. Read
    as the paragraph's, every cited paragraph of a refreshed document would be refused as
    one a link was added to. A field is read by its code, so a link in its result, or in a
    simple field, is left out; one outside a field is read."""
    from xml.etree import ElementTree as ET

    from manuscript_guard.docxtext import _beyond, _visible

    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    r = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    paragraph = ET.fromstring(
        f'<w:p xmlns:w="{w}" xmlns:r="{r}">'
        '<w:r><w:fldChar w:fldCharType="begin"/></w:r>'
        '<w:r><w:instrText> ADDIN ZOTERO_ITEM CSL_CITATION {} </w:instrText></w:r>'
        '<w:r><w:fldChar w:fldCharType="separate"/></w:r>'
        '<w:hyperlink w:anchor="ZOTERO_BREF_1"><w:r><w:t>[1]</w:t></w:r></w:hyperlink>'
        '<w:r><w:fldChar w:fldCharType="end"/></w:r>'
        '<w:fldSimple w:instr=" REF x "><w:hyperlink w:anchor="x"><w:r><w:t>2</w:t></w:r>'
        "</w:hyperlink></w:fldSimple>"
        '<w:hyperlink r:id="rId9"><w:r><w:t>the register</w:t></w:r></w:hyperlink>'
        "</w:p>"
    )
    assert list(_beyond(list(_visible(paragraph)))) == [("link", "rId9\x00\x00the register")]


_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def _one_paragraph(
    path: Path, runs: str, target: str = "", notes: str = ""
) -> Path:
    """A document of one identified paragraph holding `runs`, a link relationship `rId7` to
    `target`, and the footnotes `notes`."""
    rels = "http://schemas.openxmlformats.org/package/2006/relationships"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            "word/document.xml",
            f'<w:document xmlns:w="{_W}" xmlns:r="{_R}"><w:body><w:p>'
            '<w:bookmarkStart w:id="1" w:name="mg-p-x-0"/><w:bookmarkEnd w:id="1"/>'
            f"{runs}</w:p></w:body></w:document>",
        )
        archive.writestr(
            "word/_rels/document.xml.rels",
            f'<Relationships xmlns="{rels}"><Relationship Id="rId7" Type="hyperlink" '
            f'Target="{target}" TargetMode="External"/></Relationships>',
        )
        if notes:
            archive.writestr(
                "word/footnotes.xml", f'<w:footnotes xmlns:w="{_W}">{notes}</w:footnotes>'
            )
    return path


def test_a_link_s_address_is_compared_with_its_escapes_decoded_and_its_bookmark(
    tmp_path: Path,
) -> None:
    """A program saving the document may write a link's `(` as `%28`, and may keep the part
    after `#` apart as the link's bookmark; the address is the same, and read as another
    the paragraph was refused as one whose link was changed (round 1 of #597)."""
    from manuscript_guard.docxtext import blocks

    link = '<w:hyperlink r:id="rId7"{anchor}><w:r><w:t>the paper</w:t></w:r></w:hyperlink>'
    runs = '<w:r><w:t xml:space="preserve">See </w:t></w:r>' + link
    doi = "https://doi.org/10.1002/(SICI)1097-0258"
    [plain] = blocks(_one_paragraph(tmp_path / "a.docx", runs.format(anchor=""), doi))
    [escaped] = blocks(
        _one_paragraph(tmp_path / "b.docx", runs.format(anchor=""), doi.replace("(", "%28"))
    )
    assert plain.beyond == escaped.beyond == (("link", doi),)
    [whole] = blocks(_one_paragraph(tmp_path / "c.docx", runs.format(anchor=""), doi + "#s2"))
    [apart] = blocks(
        _one_paragraph(tmp_path / "d.docx", runs.format(anchor=' w:anchor="s2"'), doi)
    )
    assert whole.beyond == apart.beyond == (("link", doi + "#s2"),)


@pytest.mark.parametrize(
    ("shown", "target"),
    [
        ("https://osf.io/abc", "https://osf.io/abc"),
        ("www.osf.io/abc", "http://www.osf.io/abc"),
        ("data@example.org", "mailto:data@example.org"),
        ("https://e.org/a%20b", "https://e.org/a%20b"),
        ("https://e.org/a%2520b", "https://e.org/a%2520b"),
        ("https://OSF.io/abc", "https://osf.io/abc"),
    ],
    ids=["url", "www", "e-mail", "escaped", "an-escaped-percent", "host-cased"],
)
def test_a_link_whose_words_are_its_address_is_the_paragraph_s_text(
    tmp_path: Path, shown: str, target: str
) -> None:
    """Word's AutoFormat makes a link of an address typed in a paragraph, and it is on by
    default: read as a link added, a co-author's "Data are at https://osf.io/abc" was refused
    where it merged as text (round 1 of #597). A link whose words are its address, escapes
    decoded on both and the host in any case (round 2), is the paragraph's text, compared
    there, and no link added; an autolink of the source's is one too."""
    from manuscript_guard.docxtext import blocks
    from manuscript_guard.merge import _beyond_changed

    runs = (
        '<w:r><w:t xml:space="preserve">Data are at </w:t></w:r>'
        f'<w:hyperlink r:id="rId7"><w:r><w:t>{shown}</w:t></w:r></w:hyperlink>'
    )
    [block] = blocks(_one_paragraph(tmp_path / "a.docx", runs, target))
    assert [kind for kind, _held in block.beyond] == ["autolink"]
    assert _beyond_changed((), block.beyond) == ""


def test_a_path_changed_only_in_case_is_a_link_of_its_own(tmp_path: Path) -> None:
    """The host of an address is in any case, and the rest of it is as written: a link whose
    words keep a path the address no longer has is a link, not the paragraph's text."""
    from manuscript_guard.docxtext import blocks

    runs = '<w:hyperlink r:id="rId7"><w:r><w:t>https://osf.io/ABC</w:t></w:r></w:hyperlink>'
    [block] = blocks(_one_paragraph(tmp_path / "a.docx", runs, "https://osf.io/abc"))
    assert block.beyond == (("link", "https://osf.io/abc"),)


def test_a_link_and_an_equation_in_a_footnote_are_the_footnote_s(tmp_path: Path) -> None:
    """A footnote was compared by its words alone, so a link's address changed inside one, or
    an equation edited there, was still lost without a word (round 2 of #597). They are read
    with the footnote's text, the link by the footnotes' own relationships."""
    from manuscript_guard.docxtext import blocks

    m = "http://schemas.openxmlformats.org/officeDocument/2006/math"
    notes = (
        f'<w:footnote w:id="1" xmlns:r="{_R}" xmlns:m="{m}"><w:p>'
        '<w:r><w:t xml:space="preserve">See </w:t></w:r>'
        '<w:hyperlink r:id="rId3"><w:r><w:t>the report</w:t></w:r></w:hyperlink>'
        "<m:oMath><m:r><m:t>a=b</m:t></m:r></m:oMath></w:p></w:footnote>"
    )
    runs = '<w:r><w:t>Text.</w:t></w:r><w:r><w:footnoteReference w:id="1"/></w:r>'

    def noted(path: Path, target: str) -> Path:
        _one_paragraph(path, runs, notes=notes)
        rels = "http://schemas.openxmlformats.org/package/2006/relationships"
        with zipfile.ZipFile(path, "a") as archive:
            archive.writestr(
                "word/_rels/footnotes.xml.rels",
                f'<Relationships xmlns="{rels}"><Relationship Id="rId3" Type="hyperlink" '
                f'Target="{target}" TargetMode="External"/></Relationships>',
            )
        return path

    [was] = blocks(noted(tmp_path / "a.docx", "https://a.org"))
    [now] = blocks(noted(tmp_path / "b.docx", "https://b.org"))
    [(kind, held)] = was.beyond
    assert kind == "footnote" and "See the report" in held, held
    assert "https://a.org" in held and "a=b" in held, held
    assert was.beyond != now.beyond


def test_a_citation_in_a_footnote_of_a_live_build_is_read_by_its_code(tmp_path: Path) -> None:
    """A citation in a footnote of a live build is a Zotero field, and once Zotero refreshes
    it the footnote shows "(Smith 2020)" where the comparison build prints it as the source
    writes it. Read by its words, a paragraph nobody touched was refused as one whose
    footnote was changed in Word (round 1 of #597). The note's fields are read as the
    paragraph's are."""
    from manuscript_guard.docxtext import blocks

    field = (
        '<w:r><w:fldChar w:fldCharType="begin"/></w:r>'
        "<w:r><w:instrText> ADDIN ZOTERO_ITEM CSL_CITATION {} </w:instrText></w:r>"
        '<w:r><w:fldChar w:fldCharType="separate"/></w:r>'
        "<w:r><w:t>(Smith 2020)</w:t></w:r>"
        '<w:r><w:fldChar w:fldCharType="end"/></w:r>'
    )
    notes = (
        f'<w:footnote w:id="1"><w:p><w:r><w:t xml:space="preserve">See </w:t></w:r>{field}'
        "<w:r><w:t>.</w:t></w:r></w:p></w:footnote>"
    )
    runs = '<w:r><w:t>Text.</w:t></w:r><w:r><w:footnoteReference w:id="1"/></w:r>'
    document = _one_paragraph(tmp_path / "a.docx", runs, notes=notes)
    [block] = blocks(document, fields=lambda code: "[@smith2020]" if "ZOTERO" in code else None)
    assert block.beyond == (("footnote", "See [@smith2020]."),)


def test_a_footnote_citation_the_record_does_not_know_is_not_compared(tmp_path: Path) -> None:
    """The build's record names each citation it made, and a record an earlier release wrote
    names none in a footnote: read by its words, a refreshed footnote of a document built then
    was a footnote changed in Word, and an untouched paragraph was refused (round 2 of #597).
    A note holding a citation the record does not know cannot be told, and is not compared,
    as no note was before."""
    from manuscript_guard.docxtext import blocks
    from manuscript_guard.merge import _beyond_changed

    code = (
        "ADDIN ZOTERO_ITEM CSL_CITATION {&quot;citationItems&quot;:[{&quot;uris&quot;:"
        "[&quot;http://zotero.org/users/1/items/AAAA1111&quot;]}],&quot;properties&quot;:"
        "{&quot;formattedCitation&quot;:&quot;(Smith 2020)&quot;}}"
    )
    notes = (
        '<w:footnote w:id="1"><w:p><w:r><w:t xml:space="preserve">See </w:t></w:r>'
        '<w:r><w:fldChar w:fldCharType="begin"/></w:r>'
        f"<w:r><w:instrText> {code} </w:instrText></w:r>"
        '<w:r><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:t>(Smith 2020)</w:t></w:r>'
        '<w:r><w:fldChar w:fldCharType="end"/></w:r></w:p></w:footnote>'
    )
    runs = '<w:r><w:t>Text.</w:t></w:r><w:r><w:footnoteReference w:id="1"/></w:r>'
    [block] = blocks(_one_paragraph(tmp_path / "a.docx", runs, notes=notes), fields=lambda c: None)
    assert block.beyond == (("footnote", None),)
    assert _beyond_changed((("footnote", "See [@smith2020]."),), block.beyond) == ""
    assert _beyond_changed((), block.beyond).startswith("a footnote was added")


def test_both_refusals_beside_new_text_speak_of_one_text_shown() -> None:
    """Known gaps (round 1 of #512): the refusal after a new paragraph shows that paragraph's
    opening words beside the paragraph's own text, and both it and the split's refusal end on
    "the text shown", which does not say which of the two it means."""
    from manuscript_guard.merge import _AFTER_NEW, _SPLIT

    for message in (_SPLIT, _AFTER_NEW):
        assert "If the text shown is a paragraph moved from elsewhere" in message, message
    assert "'{opening}'" in _AFTER_NEW


@needs_pandoc
@pytest.mark.parametrize("bookmark", ["kept", "lost"])
def test_two_paragraphs_joined_in_word_are_not_duplicated(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], bookmark: str
) -> None:
    """Joined, the first paragraph absorbed the second and was merged with both texts - while
    the second, whose identifier no longer started a paragraph, was reported deleted and left
    in place. The second paragraph's text was in the source twice.

    Word keeps the second paragraph's bookmark when the paragraph mark between them is
    deleted, but not when the join is made by selecting across the boundary and retyping.
    """
    from manuscript_guard.cli import main

    document = built(project)
    source = project / "manuscript" / "main.md"
    before = source.read_text(encoding="utf-8")

    def join(xml: str) -> str:
        tagged = tagged_xml(xml)
        first, second = tagged[3], tagged[4]
        inner = re.sub(r"^<w:p\b[^>]*>\s*(?:<w:pPr>.*?</w:pPr>)?", "", second, flags=re.DOTALL)
        if bookmark == "lost":
            inner = re.sub(r"<w:bookmark(?:Start|End)\b[^>]*/>", "", inner)
        return xml.replace(second, "", 1).replace(first, first[: -len("</w:p>")] + inner, 1)

    returned = rewrite(document, tmp_path / "joined.docx", join)
    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    assert source.read_text(encoding="utf-8") == before
    out = capsys.readouterr().out
    assert "joined" in out
    assert "deleted in Word" not in out


@needs_pandoc
@pytest.mark.parametrize("markup", ["tab-in-a-run", "tab-stops", "text-alignment"])
def test_word_layout_markup_never_reaches_the_source(
    project: Path, tmp_path: Path, markup: str
) -> None:
    """`<w:t[^>]*>` also matches `<w:tab/>`, `<w:tabs>` and `<w:textAlignment .../>`, and
    the lazy match then ran to the next `</w:t>` - so a paragraph with a tab in it merged
    `</w:r><w:r><w:t xml:space="preserve">` into the manuscript source."""
    from manuscript_guard.cli import main

    document = built(project)
    source = project / "manuscript" / "main.md"

    def edit(xml: str) -> str:
        paragraph = tagged_xml(xml)[2]
        if markup == "tab-in-a-run":
            changed = paragraph.replace(
                '<w:t xml:space="preserve">This', '<w:tab /><w:t xml:space="preserve">This'
            )
        elif markup == "tab-stops":
            changed = paragraph.replace(
                "</w:pPr>", '<w:tabs><w:tab w:val="left" w:pos="720" /></w:tabs></w:pPr>', 1
            )
        else:
            changed = paragraph.replace("</w:pPr>", '<w:textAlignment w:val="auto" /></w:pPr>', 1)
        assert changed != paragraph
        changed = changed.replace("asks whether", "asks again whether")
        return xml.replace(paragraph, changed, 1)

    returned = rewrite(document, tmp_path / "tabbed.docx", edit)
    assert main(["import", str(returned), str(project), "--apply"]) == 0
    text = source.read_text(encoding="utf-8")
    assert "<w:" not in text and "</w:" not in text
    assert (
        "This analysis asks again whether the signal extends to example-drug specifically."
        in text
    )


@needs_pandoc
def test_a_number_grown_by_a_digit_in_word_is_refused(project: Path, tmp_path: Path) -> None:
    """3.84 -> 13.84 merged as `1{{results.ror.point}}`. G2 would have caught the stray 1,
    but the merge should never have written it."""
    from manuscript_guard.cli import main

    document = built(project)
    source = project / "manuscript" / "main.md"
    before = source.read_text(encoding="utf-8")
    returned = rewrite(
        document,
        tmp_path / "grown.docx",
        lambda xml: re.sub(r"(<w:t[^>]*>[^<]*?)(?<![\d.])3\.84", r"\g<1>13.84", xml, count=1),
    )
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    assert source.read_text(encoding="utf-8") == before


def _tracked_deletion(paragraph: str) -> str:
    """The paragraph as Word writes it after deleting it with Track Changes on."""
    counter = iter(range(900, 999))
    stamp = 'w:author="A Co-Author" w:date="2026-09-01T00:00:00Z"'

    def deleted(match: re.Match[str]) -> str:
        run = match.group(0).replace("<w:t ", "<w:delText ").replace("</w:t>", "</w:delText>")
        return f'<w:del w:id="{next(counter)}" {stamp}>{run}</w:del>'

    out = re.sub(r"<w:r>.*?</w:r>", deleted, paragraph, flags=re.DOTALL)
    mark = f'<w:rPr><w:del w:id="{next(counter)}" {stamp} /></w:rPr></w:pPr>'
    return out.replace("</w:pPr>", mark, 1)


@needs_pandoc
def test_a_paragraph_deleted_as_a_tracked_change_is_reported_as_deleted(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """It came back as an empty paragraph and was refused as 'a number or a citation in this
    paragraph changed' - true of nothing in it, and pointing the author at the analysis."""
    from manuscript_guard.cli import main

    document = built(project)
    source = project / "manuscript" / "main.md"
    before = source.read_text(encoding="utf-8")

    def delete(xml: str) -> str:
        paragraph = tagged_xml(xml)[3]
        return xml.replace(paragraph, _tracked_deletion(paragraph), 1)

    returned = rewrite(document, tmp_path / "deleted.docx", delete)
    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    assert source.read_text(encoding="utf-8") == before
    out = capsys.readouterr().out
    assert "deleted in Word" in out and "We analysed a synthetic" in out
    assert "number or a citation" not in out


@needs_pandoc
def test_an_edited_citation_is_refused_and_named(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from manuscript_guard.cli import main

    document = built(project)
    returned = rewrite(
        document,
        tmp_path / "cited.docx",
        lambda xml: xml.replace("(Fictional and Fictional 2021)", "(Fictional 2021)", 1),
    )
    capsys.readouterr()
    assert main(["import", str(returned), str(project)]) == 1
    out = capsys.readouterr().out
    assert "[@fictionalHepaticCohort2021]" in out, out


# ------------------------------------------------------ a move, the way Word writes one
#
# Each helper writes what Word 365 wrote when driven over COM on the example's own build
# (2026-09-24). A paragraph's identifier is an empty bookmark at its very start, and Word
# does not carry an empty bookmark with the text it cuts: the bookmark stays where the
# paragraph was, and the paste goes in behind the bookmark of the paragraph it lands in
# front of. Every move test before these moved the whole `<w:p>`, bookmark and all, which
# Word never does.

_WORD_IDS = iter(range(900, 9999))
_BY = 'w:author="A Co-Author" w:date="2026-09-01T00:00:00Z"'
_OPENING = re.compile(
    r"<w:p>(?P<props><w:pPr>.*?</w:pPr>)?(?P<mark>(?:<w:bookmark(?:Start|End)\b[^>]*/>)*)",
    re.DOTALL,
)


def _parts(paragraph: str) -> tuple[str, str, str]:
    """A built paragraph's properties, its identifier's bookmark and its runs."""
    opening = _OPENING.match(paragraph)
    assert opening, paragraph[:80]
    return opening["props"] or "", opening["mark"], paragraph[opening.end() : -len("</w:p>")]


def _tracked_mark(props: str, change: str) -> str:
    """Paragraph properties whose paragraph mark was tracked as `change`."""
    mark = f'<w:rPr><w:{change} w:id="{next(_WORD_IDS)}" {_BY}/></w:rPr>'
    return props.replace("</w:pPr>", mark + "</w:pPr>") if props else f"<w:pPr>{mark}</w:pPr>"


def _tracked_runs(runs: str, change: str) -> str:
    if change == "del":
        runs = re.sub(r"<w:t(?=[ >])", "<w:delText", runs).replace("</w:t>", "</w:delText>")
    return f'<w:{change} w:id="{next(_WORD_IDS)}" {_BY}>{runs}</w:{change}>'


def _range(kind: str, name: str) -> tuple[str, str]:
    at = next(_WORD_IDS)
    start = f'<w:{kind}RangeStart w:id="{at}" {_BY} w:name="{name}"/>'
    return start, f'<w:{kind}RangeEnd w:id="{at}"/>'


def _word_paste(
    xml: str, moved: list[str], landing: str, how: str, edit=lambda runs: runs
) -> str:
    """`moved` cut and pasted at the start of `landing`, as Word writes it, the pasted copy
    then passed through `edit`.

    `how` is "tracked-move" (Track Changes on, and Word recording moves), "tracked" (Track
    Changes on, and a move recorded as a deletion and an insertion, which is what Word did
    with every document built before the build let it record moves) or "untracked".
    """
    removal, arrival = {"tracked-move": ("moveFrom", "moveTo"), "tracked": ("del", "ins")}.get(
        how, ("", "")
    )
    name = f"move{next(_WORD_IDS)}"
    from_start, from_end = _range("moveFrom", name) if how == "tracked-move" else ("", "")
    to_start, to_end = _range("moveTo", name) if how == "tracked-move" else ("", "")
    left_behind, end = "", 0
    for index, paragraph in enumerate(moved):
        props, mark, runs = _parts(paragraph)
        stays = ""
        if removal:
            opening = from_start if index == 0 else ""
            stays = f"<w:p>{_tracked_mark(props, removal)}{mark}{opening}"
            stays += f"{_tracked_runs(runs, removal)}</w:p>"
        else:
            left_behind += mark
        at = xml.index(paragraph)
        xml, end = xml[:at] + stays + xml[at + len(paragraph) :], at + len(stays)
    # Inside the paragraph that follows, Word closes the move's range after that paragraph's
    # own bookmark, and puts the bookmarks it did not cut in front of it.
    following = _OPENING.match(xml, xml.index("<w:p>", end))
    assert following
    at = following.end("mark") if removal else following.start("mark")
    xml = xml[:at] + (from_end if removal else left_behind) + xml[at:]

    props, mark, runs = _parts(landing)
    pasted = ""
    for index, paragraph in enumerate(moved):
        moved_props, _mark, moved_runs = _parts(paragraph)
        carried, moved_runs = (mark if index == 0 else ""), edit(moved_runs)
        if arrival:
            opening = to_start if index == 0 else ""
            pasted += f"<w:p>{_tracked_mark(moved_props, arrival)}{carried}{opening}"
            pasted += f"{_tracked_runs(moved_runs, arrival)}</w:p>"
        else:
            pasted += f"<w:p>{moved_props}{carried}{moved_runs}</w:p>"
    assert landing in xml, "the landing paragraph is not the one just after the cut"
    return xml.replace(landing, pasted + to_end + f"<w:p>{props}{runs}</w:p>", 1)


def _moved_first(text: str, heading: str, *openings: str) -> dict[str, list[str]]:
    """The manuscript by heading, with the paragraphs opening so moved to the section's top."""
    expected = by_heading(text)
    section = expected[heading]
    moved = [p for opening in openings for p in section if p.startswith(opening)]
    expected[heading] = moved + [p for p in section if p not in moved]
    return expected


@needs_pandoc
def test_a_paragraph_moved_with_track_changes_on_is_moved(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """With Track Changes on, the paragraph was reported "deleted in Word, left in place here"
    and the pasted copy refused as a split, which told the author to delete a paragraph of
    bindings in the .md and type Word's copy, numbers and all, in its place. Word leaves the
    identifier in the moved-from copy, and names the move on both sides: the identifier goes
    where the name says, and the move is applied from the text on disk."""
    from manuscript_guard.cli import main

    document = built(project)
    source = project / "manuscript" / "main.md"
    before = source.read_text(encoding="utf-8")

    def move(xml: str) -> str:
        tagged = tagged_xml(xml)
        assert "was computed" in tagged[5] and "We analysed" in tagged[3]
        return _word_paste(xml, [tagged[5]], tagged[3], "tracked-move")

    returned = rewrite(document, tmp_path / "moved.docx", move)
    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 0
    out = capsys.readouterr().out
    assert "deleted in Word" not in out and "NOT merged" not in out, out
    after = source.read_text(encoding="utf-8")
    assert by_heading(after) == _moved_first(before, "# Methods", "The reporting odds ratio")
    assert sorted(re.findall(r"\{\{[^}]*\}\}", after)) == sorted(
        re.findall(r"\{\{[^}]*\}\}", before)
    )


@needs_pandoc
def test_two_paragraphs_moved_together_with_track_changes_on_are_not_a_join(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Two paragraphs moved as one were reported "2 paragraphs came back joined into one",
    and the second as deleted: the paragraph landed on took the first one's place."""
    from manuscript_guard.cli import main

    document = built(project)
    source = project / "manuscript" / "main.md"
    before = source.read_text(encoding="utf-8")

    def move(xml: str) -> str:
        tagged = tagged_xml(xml)
        return _word_paste(xml, [tagged[4], tagged[5]], tagged[3], "tracked-move")

    returned = rewrite(document, tmp_path / "two.docx", move)
    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 0
    out = capsys.readouterr().out
    assert "joined" not in out and "deleted in Word" not in out, out
    expected = _moved_first(before, "# Methods", "Hepatic injury is", "The reporting odds ratio")
    assert by_heading(source.read_text(encoding="utf-8")) == expected


@needs_pandoc
def test_a_tracked_move_then_reworded_lands_moved_and_reworded(
    project: Path, tmp_path: Path
) -> None:
    """Word's move markup pairs the two places by name, so a moved paragraph edited after the
    move is still that paragraph: moved on disk, and its rewording merged around its
    bindings."""
    from manuscript_guard.cli import main

    document = built(project)
    source = project / "manuscript" / "main.md"
    before = source.read_text(encoding="utf-8")

    def move(xml: str) -> str:
        tagged = tagged_xml(xml)
        xml = _word_paste(xml, [tagged[5]], tagged[3], "tracked-move")
        # Word's edit inside moved text: the deletion nested in the move, the insertion
        # between two pieces of it.
        arrived = xml.index("<w:moveTo ", xml.index("w:moveToRangeStart"))
        at = xml.index("was computed", arrived)
        edit = (
            f'</w:t></w:r><w:del w:id="{next(_WORD_IDS)}" {_BY}><w:r><w:delText>was computed'
            f'</w:delText></w:r></w:del></w:moveTo><w:ins w:id="{next(_WORD_IDS)}" {_BY}>'
            f'<w:r><w:t>was then computed</w:t></w:r></w:ins><w:moveTo w:id="'
            f'{next(_WORD_IDS)}" {_BY}><w:r><w:t xml:space="preserve">'
        )
        return xml[:at] + edit + xml[at + len("was computed") :]

    returned = rewrite(document, tmp_path / "edited.docx", move)
    assert main(["import", str(returned), str(project), "--apply"]) == 0
    reworded = before.replace("was computed", "was then computed", 1)
    expected = _moved_first(reworded, "# Methods", "The reporting odds ratio")
    assert by_heading(source.read_text(encoding="utf-8")) == expected


@needs_pandoc
def test_a_sentence_moved_with_track_changes_arrives_as_typed_text(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A move is applied only when Word recorded it.",
    "Tracked moves are paired only when they took whole paragraphs"): the Results' first
    sentence, with its values, moved with Track Changes on to the end of a Methods
    paragraph. The paragraph it left is refused, its bindings having gone with it; the one it
    arrived in merges it as typed text, numbers and all, so the sentence is in the source
    twice, and `check` then reports each typed number as unbound."""
    from manuscript_guard.cli import main

    document = built(project)
    source = project / "manuscript" / "main.md"
    before = source.read_text(encoding="utf-8")
    sentence = ""

    def move(xml: str) -> str:
        nonlocal sentence
        (left,) = [p for p in tagged_xml(xml) if ">The database contained" in p]
        (landing,) = [p for p in tagged_xml(xml) if ">Reporting follows the checklist" in p]
        shown = "".join(re.findall(r"<w:t(?:\s[^>]*)?>(.*?)</w:t>", left, re.DOTALL))
        cut = shown.index("example-drug. ") + len("example-drug.")
        sentence, rest = shown[:cut], shown[cut + 1 :]
        name = f"move{next(_WORD_IDS)}"
        from_start, from_end = _range("moveFrom", name)
        to_start, to_end = _range("moveTo", name)
        props, mark, _runs = _parts(left)
        gone = _tracked_runs(f'<w:r><w:t xml:space="preserve">{sentence} </w:t></w:r>', "moveFrom")
        kept = f'<w:r><w:t xml:space="preserve">{rest}</w:t></w:r>'
        xml = xml.replace(left, f"<w:p>{props}{mark}{from_start}{gone}{from_end}{kept}</w:p>", 1)
        arrived = _tracked_runs(f'<w:r><w:t xml:space="preserve"> {sentence}</w:t></w:r>', "moveTo")
        return xml.replace(landing, landing[: -len("</w:p>")] + to_start + arrived + to_end
                           + "</w:p>", 1)  # fmt: skip

    returned = rewrite(document, tmp_path / "sentence.docx", move)
    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    out = capsys.readouterr().out
    assert "NOT merged" in out, out
    refusal = out.split("NOT merged into", 1)[1].split("\n\n", 1)[0]
    assert "The database contained" in refusal, out
    after = source.read_text(encoding="utf-8")
    assert "The database contained {{results.cohort.n_reports}} reports" in after
    assert f"declared in `paper.yaml`. {sentence}" in after, after
    landed = f"declared in `paper.yaml`. {sentence}"
    assert after == before.replace("declared in `paper.yaml`.", landed)
    typed = re.findall(r"\d+", sentence)
    assert typed, sentence
    capsys.readouterr()
    main(["check", str(project)])
    out = capsys.readouterr().out
    for number in typed:
        assert f"'{number}' is not bound to any source" in out, (number, out)


def _empty_line_docx(target: Path, change) -> Path:
    """A document of five identified paragraphs, the second of which renders nothing - as a
    paragraph of only a comment or raw markup does - with `change` applied to its XML."""
    w = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    texts = ["Alpha opens it.", "", "Gamma follows.", "Beta moves up.", "Delta closes it."]
    body = ""
    for index, text in enumerate(texts, start=1):
        run = f'<w:r><w:t xml:space="preserve">{text}</w:t></w:r>' if text else ""
        body += (
            f'<w:p><w:pPr><w:pStyle w:val="BodyText" /></w:pPr>'
            f'<w:bookmarkStart w:id="{index}" w:name="mg-p-x-{index}" />'
            f'<w:bookmarkEnd w:id="{index}" />{run}</w:p>'
        )
    document = f"<w:document {w}><w:body>{change(body)}</w:body></w:document>"
    with zipfile.ZipFile(target, "w") as archive:
        archive.writestr("word/document.xml", document)
    return target


def test_a_move_onto_a_line_that_renders_nothing_leaves_the_line_its_identifier(
    tmp_path: Path,
) -> None:
    """A paragraph moved in front of a line that renders nothing takes that line's identifier,
    as it would any landing's. A recorded move gives it back even to a line with no text: the
    line is still the paragraph that renders nothing, and the moved one is itself."""
    from manuscript_guard.docxtext import blocks as read

    def move(body: str) -> str:
        tagged = tagged_xml(body)
        assert "<w:t" not in _parts(tagged[1])[2]
        return _word_paste(body, [tagged[3]], tagged[1], "tracked-move")

    document = _empty_line_docx(tmp_path / "moved.docx", move)
    named = [(block.names, block.text) for block in read(document) if block.names]
    assert named[:3] == [
        (("mg-p-x-1",), "Alpha opens it."),
        (("mg-p-x-4",), "Beta moves up."),
        (("mg-p-x-2",), ""),
    ], named


def test_text_typed_on_a_line_that_renders_nothing_keeps_the_lines_identifier(
    tmp_path: Path,
) -> None:
    """Text typed on a line that renders nothing, with Track Changes on, and Enter, reads as a
    paragraph that arrived in front of it. Its identifier stays on the typed text, so the
    import refuses it as text typed where the paragraph renders nothing, instead of handing it
    to the empty line and reporting that nothing came back."""
    from manuscript_guard.docxtext import blocks as read

    def typed(body: str) -> str:
        empty = tagged_xml(body)[1]
        props, mark, _runs = _parts(empty)
        text = _tracked_runs("<w:r><w:t>A sentence typed on the empty line.</w:t></w:r>", "ins")
        return body.replace(
            empty, f"<w:p>{_tracked_mark(props, 'ins')}{mark}{text}</w:p><w:p>{props}</w:p>", 1
        )

    document = _empty_line_docx(tmp_path / "typed.docx", typed)
    named = [(block.names, block.text) for block in read(document) if block.names]
    assert (("mg-p-x-2",), "A sentence typed on the empty line.") in named, named


@needs_pandoc
@pytest.mark.parametrize("how", ["tracked", "untracked"])
@pytest.mark.parametrize("reworded", [False, True])
def test_a_move_word_did_not_record_is_refused_as_a_move(
    project: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    how: str,
    reworded: bool,
) -> None:
    """Without Word's move markup - Track Changes off, or a document built before moves were
    recorded - nothing says which paragraph the pasted text is. It is not reported as deleted
    with the advice to delete it in the .md: the only copy of it Word sent back has numbers
    where the source has bindings, and retyping that one is how a checked paragraph becomes
    an unchecked one. Matching it by its text was tried, and beaten in review three times."""
    from manuscript_guard.cli import main

    document = built(project)
    source = project / "manuscript" / "main.md"
    before = source.read_text(encoding="utf-8")

    def move(xml: str) -> str:
        tagged = tagged_xml(xml)

        def edit(runs: str) -> str:
            return runs.replace("was computed", "was then computed", 1) if reworded else runs

        return _word_paste(xml, [tagged[5]], tagged[3], how, edit)

    returned = rewrite(document, tmp_path / "unrecorded.docx", move)
    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    assert source.read_text(encoding="utf-8") == before
    out = capsys.readouterr().out
    assert "moved in Word" in out and "The reporting odds ratio was computed" in out, out
    assert "delete it in the .md yourself" not in out
    assert "retype" in out


@needs_pandoc
@pytest.mark.parametrize("track", [True, False])
@pytest.mark.parametrize("typed", ["", "A new opening paragraph."])
def test_a_paragraph_started_in_front_of_another_leaves_it_its_identifier(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], track: bool, typed: str
) -> None:
    """Enter pressed at the start of a paragraph put its identifier on the empty line Word
    made, and the paragraph was reported "deleted in Word": followed, that advice deletes a
    paragraph nobody deleted. Text typed there was refused as a split of it, which with Track
    Changes on it now is not: the markup says the new paragraph is new. Without it, a new
    paragraph typed in front of this one reads like this one rewritten with a copy of it
    pasted after, so it is still refused, and the refusal shows the new text."""
    from manuscript_guard.cli import main

    document = built(project)
    source = project / "manuscript" / "main.md"
    before = source.read_text(encoding="utf-8")

    def enter(xml: str) -> str:
        paragraph = tagged_xml(xml)[4]
        props, mark, runs = _parts(paragraph)
        new = f'<w:r><w:t xml:space="preserve">{typed}</w:t></w:r>' if typed else ""
        if track:
            new = _tracked_runs(new, "ins") if new else ""
            props_new = _tracked_mark(props, "ins")
        else:
            props_new = props
        return xml.replace(
            paragraph, f"<w:p>{props_new}{mark}{new}</w:p><w:p>{props}{runs}</w:p>", 1
        )

    returned = rewrite(document, tmp_path / "enter.docx", enter)
    capsys.readouterr()
    refused = bool(typed) and not track
    # New text is listed among the paragraphs without an identifier, which exits 1.
    assert main(["import", str(returned), str(project), "--apply"]) == (1 if typed else 0)
    out = capsys.readouterr().out
    assert "deleted in Word" not in out, out
    assert ("NOT merged" in out and typed in out) if refused else "NOT merged" not in out, out
    if typed:
        assert f"+ {typed}" in out, out
    assert source.read_text(encoding="utf-8") == before


def _word_delete(xml: str, paragraph: str) -> str:
    """`paragraph` deleted with Track Changes off: its bookmark, which Word does not delete
    with the text, goes in front of the next paragraph's own."""
    _props, mark, _runs = _parts(paragraph)
    at = xml.index(paragraph)
    xml = xml[:at] + xml[at + len(paragraph) :]
    following = _OPENING.match(xml, xml.index("<w:p>", at))
    assert following
    return xml[: following.start("mark")] + mark + xml[following.start("mark") :]


def _methods(text: str) -> list[str]:
    return [p[:24] for p in by_heading(text)["# Methods"]]


@needs_pandoc
@pytest.mark.parametrize(
    "shape", ["over-a-deletion", "two-together", "reworded", "with-a-heading", "copied"]
)
def test_what_a_paste_without_track_changes_leaves_unclear_is_not_written(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], shape: str
) -> None:
    """Pastes made with Track Changes off, which a recovery by text got wrong in review: a
    paste carrying a deleted paragraph's identifier as well as its landing's, two paragraphs
    pasted together, a paste reworded after it, one carrying a heading, a copy rather than a
    cut. Each wrote a wrong paragraph into the source, twice under "bindings intact", or
    went silent. None of it may be written."""
    from manuscript_guard.cli import main

    document = built(project)
    source = project / "manuscript" / "main.md"
    before = source.read_text(encoding="utf-8")

    def edit(xml: str) -> str:
        tagged = tagged_xml(xml)
        if shape == "over-a-deletion":
            xml = _word_delete(xml, tagged[5])
            tagged = tagged_xml(xml)
            return _word_paste(xml, [tagged[3]], tagged[5], "untracked")
        if shape == "two-together":
            return _word_paste(xml, [tagged[3], tagged[4]], tagged[6], "untracked")
        if shape == "reworded":
            reworded = lambda runs: runs.replace("We analysed", "We then analysed", 1)  # noqa: E731
            return _word_paste(xml, [tagged[3], tagged[4]], tagged[6], "untracked", reworded)
        if shape == "with-a-heading":
            paragraphs = re.findall(r"<w:p\b.*?</w:p>", xml, re.DOTALL)
            heading = next(p for p in paragraphs if ">Discussion<" in p)
            return _word_paste(xml, [heading, tagged[9]], tagged[6], "untracked")
        props, mark, runs = _parts(tagged[6])
        _p, _m, copied = _parts(tagged[4])
        return xml.replace(tagged[6], f"<w:p>{props}{mark}{copied}</w:p><w:p>{props}{runs}</w:p>")

    returned = rewrite(document, tmp_path / f"{shape}.docx", edit)
    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    assert source.read_text(encoding="utf-8") == before
    out = capsys.readouterr().out
    assert "nothing came back" not in out and "merging" not in out, out


@needs_pandoc
def test_a_paragraph_retyped_whole_and_ended_with_enter_keeps_its_identifier(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Enter at the end of a paragraph gives it an inserted paragraph mark, and with every word
    retyped all its text is inserted too, so it read as a paragraph pasted in front of the
    empty one after it: its identifier went there, and it was reported deleted. What tells
    them apart is the text it deleted, which a pasted paragraph does not have."""
    from manuscript_guard.cli import main

    document = built(project)
    source = project / "manuscript" / "main.md"
    before = source.read_text(encoding="utf-8")
    retyped = "Every word of this paragraph was retyped here."

    def edit(xml: str) -> str:
        paragraph = next(p for p in tagged_xml(xml) if "Reporting follows the checklist" in p)
        props, mark, runs = _parts(paragraph)
        new = _tracked_runs(f"<w:r><w:t>{retyped}</w:t></w:r>", "ins")
        rewritten = f"<w:p>{_tracked_mark(props, 'ins')}{mark}{_tracked_runs(runs, 'del')}{new}"
        return xml.replace(paragraph, f"{rewritten}</w:p><w:p>{props}</w:p>", 1)

    returned = rewrite(document, tmp_path / "retyped.docx", edit)
    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 0
    out = capsys.readouterr().out
    assert "deleted in Word" not in out, out
    assert source.read_text(encoding="utf-8") == before.replace(
        "Reporting follows the checklist declared in `paper.yaml`.", retyped
    )


def _split(
    xml: str, paragraph: str, tracked: bool, second: str = "Confidence"
) -> tuple[str, str]:
    """`paragraph` split in Word before its sentence opening `second`."""
    cut = f'<w:r><w:t xml:space="preserve">database. {second}'
    at = paragraph.index(cut)
    props, _mark, _runs = _parts(paragraph)
    first = paragraph[:at] + '<w:r><w:t xml:space="preserve">database.</w:t></w:r></w:p>'
    if tracked:
        first_props, first_mark, first_runs = _parts(first)
        first = f"<w:p>{_tracked_mark(first_props, 'ins')}{first_mark}{first_runs}</w:p>"
    rest = f'<w:p>{props}<w:r><w:t xml:space="preserve">{second}' + paragraph[at + len(cut) :]
    return xml.replace(paragraph, first + rest, 1), rest


@needs_pandoc
@pytest.mark.parametrize("how", ["untracked", "tracked-move"])
@pytest.mark.parametrize("second_half", ["as-it-was", "reworded"])
def test_a_paragraph_split_around_a_moved_one_is_not_truncated(
    project: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    how: str,
    second_half: str,
) -> None:
    """A split is recognised by the second half standing beside the first. A paragraph moved
    in between, carrying its identifier, stood there instead, and the paragraph merged as its
    first sentence with the rest gone, exit 0. A paragraph that arrived with Track Changes on
    vouches for nothing beside it, and the move is not applied either: the place it was put,
    between the halves, is one the source does not have."""
    from manuscript_guard.cli import main

    document = built(project)
    source = project / "manuscript" / "main.md"
    before = source.read_text(encoding="utf-8")

    def edit(xml: str) -> str:
        tagged = tagged_xml(xml)
        xml, rest = _split(xml, tagged[5], tracked=how != "untracked")
        if second_half == "reworded":
            xml = xml.replace(rest, rest.replace("Confidence intervals were", "We derived", 1))
            rest = rest.replace("Confidence intervals were", "We derived", 1)
        return _word_paste(xml, [tagged[3]], rest, how)

    returned = rewrite(document, tmp_path / "split.docx", edit)
    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    assert "split" in capsys.readouterr().out
    assert source.read_text(encoding="utf-8") == before


@pytest.mark.parametrize("how", ["deleted", "moved"])
def test_an_identifier_that_slid_onto_a_heading_is_not_merged_as_its_text(
    tmp_path: Path, how: str
) -> None:
    """The last paragraph of a section, deleted or cut without Track Changes, leaves its
    identifier on the heading after it. Read as the paragraph's text, the heading was merged
    into it whenever the paragraph named the heading: "Methods", bindings intact."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import apply_plan, plan_import

    last = "Whether the signal holds is examined in the Methods below."
    path = tmp_path / "main.md"
    text = f"# Introduction\n\nAlpha opens it.\n\n{last}\n\n# Methods\n\nWe analysed it.\n"
    path.write_text(text, encoding="utf-8")
    known = {
        "a": (path, "Alpha opens it.", text.index("Alpha")),
        "w": (path, last, text.index(last)),
        "m": (path, "We analysed it.", text.index("We analysed")),
    }
    sent = [Block((), "Introduction"), Block(("a",), "Alpha opens it."), Block(("w",), last),
            Block((), "Methods"), Block(("m",), "We analysed it.")]
    if how == "deleted":
        returned = [sent[0], sent[1], Block(("w",), "Methods"), sent[4]]
    else:
        returned = [sent[0], Block((), last), sent[1], Block(("w",), "Methods"), sent[4]]
    plan = plan_import(known, sent, returned)
    assert not plan.merged, plan.merged
    if how == "deleted":
        assert plan.gone == ("w",)
    else:
        assert [name for name, _text in plan.displaced] == ["w"]
    apply_plan(known, plan)
    assert path.read_text(encoding="utf-8") == text


def _planned(tmp_path: Path, sent: list, returned: list, *, recorded: bool = False):
    """`plan_import` of `returned` against a one-file source of `sent`'s blocks, a heading
    written as one, without the document's record of what it printed unless `recorded`
    (then saying it printed `sent`). Returns the plan, `known`, the file and its text."""
    from manuscript_guard.merge import plan_import

    path = tmp_path / "main.md"
    text = "".join(
        ("# " if block.role == "heading" else "") + block.text + "\n\n"
        for block in sent
        if not block.table
    )
    path.write_text(text, encoding="utf-8")
    known = {b.names[0]: (path, b.text, text.index(b.text)) for b in sent if b.names}
    plan = plan_import(known, sent, returned, printed=sent if recorded else None)
    return plan, known, path, text


def _heading(text: str) -> Block:
    return Block((), text, role="heading", style="heading 1")


#: The blocks around the paragraphs of the tests below.
_ALPHA_BLOCK = Block(("a",), "Alpha opens the results here.")
_ZULU_BLOCK = Block(("z",), "Zulu closes the results here.")


@pytest.mark.parametrize("made", ["by hand", "with a heading style"])
def test_a_heading_made_by_hand_and_retitled_is_the_deleted_paragraphs_wording(
    tmp_path: Path, made: str
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A move is applied only when Word recorded it.",
    "A heading is what its style says it is."): a heading made by hand, with no heading
    style or outline level, is no heading to `import`. The paragraph before it deleted
    without Track Changes, its identifier on that heading, and the heading retitled in the
    same round, the new title merges as the deleted paragraph's new wording. A heading
    with a heading style is one, and the paragraph is reported deleted."""
    alpha, zulu = _ALPHA_BLOCK, _ZULU_BLOCK
    role, style = ("heading", "heading 1") if made == "with a heading style" else ("", "")
    methods = Block((), "Methods", role=role, style=style)
    paragraph = Block(("p",), "Whether the signal holds is examined in the Methods below.")
    retitled = Block(("p",), "Study design", role=role, style=style)
    plan, _known, _path, _text = _planned(
        tmp_path, [alpha, paragraph, methods, zulu], [alpha, retitled, zulu]
    )
    if made == "by hand":
        assert plan.merged == {"p": "Study design"} and not plan.gone, plan
    else:
        assert plan.gone == ("p",) and not plan.merged, plan


@pytest.mark.parametrize("role", ["heading", "caption", "reference"])
def test_a_title_edited_into_mostly_a_deleted_lead_ins_words_merges_into_its_slot(
    tmp_path: Path, role: str
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A move is applied only when Word recorded it.",
    "A heading is what its style says it is."): a heading, a caption or a reference entry
    carrying the identifier of the paragraph deleted before it, whose new text shares most
    of that paragraph's words in order, is read as the paragraph restyled. A short caption
    edited into mostly a deleted lead-in's words merges into the lead-in's slot, and the
    caption in the source stays as it was."""
    from manuscript_guard.merge import apply_plan

    style = {"heading": "heading 1", "caption": "caption", "reference": "bibliography"}[role]
    alpha, zulu = _ALPHA_BLOCK, _ZULU_BLOCK
    lead = Block(("p",), "Table one gives the reports by drug group.")
    title = Block((), "Reports by drug group.", role=role, style=style)
    edited = Block(("p",), "Table one gives reports by drug group.", role=role, style=style)
    plan, known, path, text = _planned(tmp_path, [alpha, lead, title, zulu], [alpha, edited, zulu])
    assert plan.merged == {"p": edited.text} and not plan.gone and not plan.refused, plan
    apply_plan(known, plan)
    assert path.read_text(encoding="utf-8") == text.replace(lead.text, edited.text, 1)


@pytest.mark.parametrize(
    ("title", "paragraph", "retitled"),
    [
        ("Ethics approval and consent to participate", "Ethics approval was not required.",
         "Ethics approval"),
        ("Competing interests", "None declared.", "Conflicts of interest"),
    ],
    ids=["sharing-most-words", "sharing-few"],
)  # fmt: skip
def test_a_heading_joined_into_its_paragraph_and_retitled_is_no_join_without_the_record(
    tmp_path: Path, title: str, paragraph: str, retitled: str
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A move is applied only when Word recorded it.",
    "A heading joined into a short paragraph under it and retitled in the same round"):
    without the record, the join is no longer known once the old title is gone from the
    block. Where the new title and the paragraph share most of their words, the block merges
    into the paragraph's slot, title and all, and the heading stays in the source; otherwise
    the paragraph is reported deleted, and Word's joined text is listed among the text without
    an identifier, the old title among what vanished. With the record, the paragraph's
    identifier is behind the title's text, the paragraph is refused, and nothing is
    written."""
    from manuscript_guard.merge import apply_plan

    alpha, zulu = _ALPHA_BLOCK, _ZULU_BLOCK
    heading = _heading(title)
    sent = [alpha, heading, Block(("p",), paragraph), zulu]
    joined = Block(("p",), retitled + paragraph, role="heading", style="heading 1",
                   at=(("p", len(retitled)),))  # fmt: skip
    plan, known, path, text = _planned(tmp_path, sent, [alpha, joined, zulu])
    if retitled == "Ethics approval":
        assert plan.merged == {"p": joined.text} and not plan.gone, plan
        apply_plan(known, plan)
        assert path.read_text(encoding="utf-8") == text.replace(paragraph, joined.text, 1)
        assert f"# {title}\n" in path.read_text(encoding="utf-8")
    else:
        assert plan.gone == ("p",) and not plan.merged, plan
        assert plan.unidentified == ("Conflicts of interestNone declared.",)
        assert plan.vanished == (title,)
    plan, _known, _path, _text = _planned(tmp_path, sent, [alpha, joined, zulu], recorded=True)
    assert [refusal.name for refusal in plan.refused] == ["p"] and not plan.merged, plan
    assert "came back inside another block" in plan.refused[0].why[0]


@pytest.mark.parametrize("copy", ["typed elsewhere", "none"])
def test_a_copy_of_a_joined_headings_title_hides_the_join(tmp_path: Path, copy: str) -> None:
    """A known gap (DESIGN.md, Known gaps, "A move is applied only when Word recorded it.",
    "A heading joined into a short paragraph under it and retitled in the same round"), its
    last sentence: a join is known by the heading's title going missing, so a copy of the
    old title typed as a heading of its own elsewhere hides the join, not retitled, as a
    retitle does: the paragraph is reported deleted, and the joined text listed. With no
    copy, the join is refused as one."""
    alpha, zulu = _ALPHA_BLOCK, _ZULU_BLOCK
    heading = _heading("Competing interests")
    sent = [alpha, heading, Block(("p",), "None declared."), zulu]
    joined = Block(("p",), "Competing interestsNone declared.", role="heading",
                   style="heading 1", at=(("p", len(heading.text)),))  # fmt: skip
    elsewhere = [heading] if copy == "typed elsewhere" else []
    plan, _known, _path, _text = _planned(tmp_path, sent, [alpha, joined, zulu, *elsewhere])
    if copy == "typed elsewhere":
        assert plan.gone == ("p",) and not plan.merged and not plan.refused, plan
        assert plan.unidentified == ("Competing interestsNone declared.",)
    else:
        assert [refusal.name for refusal in plan.refused] == ["p"] and not plan.gone, plan
        assert "it came back joined with the heading" in plan.refused[0].why[0]


@pytest.mark.parametrize("recorded", [False, True])
def test_a_section_deleted_with_the_next_heading_retitled_around_it_is_refused_as_a_join(
    tmp_path: Path, recorded: bool
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A move is applied only when Word recorded it.",
    "A section deleted whole, with the heading after it retitled around the deleted
    title"): the Funding heading and its paragraph deleted without Track Changes, the
    paragraph's identifier on the next heading, retitled "Funding and competing interests".
    The deleted title turned up beside the identifier reads as a join with it: the paragraph
    is refused as joined, with the advice to undo a join that was not made, not reported
    deleted, and nothing is written."""
    funding = Block(("f",), "This work received no funding.")
    declared = Block(("c",), "None declared.")
    sent = [_ALPHA_BLOCK, _heading("Funding"), funding, _heading("Competing interests"), declared]
    retitled = Block(("f",), "Funding and competing interests", role="heading",
                     style="heading 1", at=(("f", 0),))  # fmt: skip
    plan, _known, _path, _text = _planned(
        tmp_path, sent, [_ALPHA_BLOCK, retitled, declared], recorded=recorded
    )
    assert [refusal.name for refusal in plan.refused] == ["f"], plan
    why = plan.refused[0].why[0]
    assert "it came back joined with the heading or caption beside it ('Funding')" in why
    assert "Undo the join" in why
    assert not plan.gone and not plan.merged


def test_a_heading_run_into_a_paragraph_opening_with_its_words_merges_without_the_record(
    tmp_path: Path,
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A move is applied only when Word recorded it.",
    "A heading run into a paragraph that opens with the heading's own words"): "Statistical
    analysis" over "Statistical analysis used...", joined and edited into "Statistical
    analysis: we used...". The title appears once before and once after, so no join is
    seen: the block merges, heading text and all, and the heading stays in the source. With
    the record, the identifier is behind the heading's text, and the paragraph is refused."""
    from manuscript_guard.merge import apply_plan

    heading = _heading("Statistical analysis")
    body = Block(("p",), "Statistical analysis used the reporting odds ratio.")
    sent = [_ALPHA_BLOCK, heading, body, _ZULU_BLOCK]
    edited = "Statistical analysis: we used the reporting odds ratio."
    joined = Block(("p",), edited, role="heading", style="heading 1", at=(("p", 20),))
    returned = [_ALPHA_BLOCK, joined, _ZULU_BLOCK]
    plan, known, path, text = _planned(tmp_path, sent, returned)
    assert plan.merged == {"p": edited} and not plan.refused, plan
    apply_plan(known, plan)
    assert path.read_text(encoding="utf-8") == text.replace(body.text, edited, 1)
    plan, _known, _path, _text = _planned(tmp_path, sent, returned, recorded=True)
    assert [refusal.name for refusal in plan.refused] == ["p"] and not plan.merged, plan
    assert "came back inside another block" in plan.refused[0].why[0]


@pytest.mark.parametrize("recorded", [False, True])
def test_a_heading_with_a_slid_identifier_joined_into_its_paragraph_is_the_wrong_join(
    tmp_path: Path, recorded: bool
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A move is applied only when Word recorded it.",
    "A heading carrying a slid identifier, then joined into its paragraph"): the paragraph
    before the heading deleted without Track Changes, then Delete pressed at the end of the
    heading. One block with both identifiers comes back, and is reported as the two
    paragraphs joined; the deletion is not reported, and nothing is written."""
    deleted = Block(("q",), "Quebec was deleted above the heading.")
    analysed = Block(("m",), "We analysed it.")
    sent = [_ALPHA_BLOCK, deleted, _heading("Methods"), analysed]
    both = Block(("q", "m"), "MethodsWe analysed it.", role="heading", style="heading 1",
                 at=(("q", 0), ("m", 7)))  # fmt: skip
    plan, _known, _path, _text = _planned(tmp_path, sent, [_ALPHA_BLOCK, both], recorded=recorded)
    assert plan.joined == (("q", "m"),), plan
    assert not plan.gone and not plan.merged and not plan.displaced


@pytest.mark.parametrize("recorded", [False, True])
def test_a_note_in_a_captions_style_deleted_above_an_edited_caption_takes_its_text(
    tmp_path: Path, recorded: bool
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A move is applied only when Word recorded it.",
    "A paragraph sent with a caption's style"): a note in a custom-style div keeps its
    identifier on a caption of that same style. Deleted without Track Changes just above a
    table whose caption was edited, in a document without its record of what it printed,
    it has the caption's new text merged over it. With the record, the caption is read as
    the block that stood under the note, the note is reported deleted, and the caption's new
    text is listed."""
    note = Block(("n",), "Counts are of reports, not of patients.", role="caption",
                 style="caption")  # fmt: skip
    caption = Block((), "Table 1. Reports by drug group.", role="caption", style="caption")
    table = Block(kind="table", key="the table")
    sent = [_ALPHA_BLOCK, note, caption, table, _ZULU_BLOCK]
    edited = Block(("n",), "Table 1. Reports of each drug group.", role="caption",
                   style="caption")  # fmt: skip
    plan, _known, _path, _text = _planned(
        tmp_path, sent, [_ALPHA_BLOCK, edited, table, _ZULU_BLOCK], recorded=recorded
    )
    if recorded:
        assert plan.gone == ("n",) and not plan.merged, plan
        assert plan.unidentified == (edited.text,)
    else:
        assert plan.merged == {"n": edited.text} and not plan.gone, plan


@pytest.mark.parametrize("recorded", [False, True])
@pytest.mark.parametrize(
    ("role", "style"),
    [("heading", "heading 2"), ("list", "compact+item"), ("quote", "block text"),
     ("", "line block"), ("", "a style the build uses nowhere")],
    ids=["heading", "list-item", "quotation", "another-unidentified-kind", "unused-style"],
)  # fmt: skip
def test_a_paragraph_restyled_and_reworded_past_most_words_is_reported_deleted(
    tmp_path: Path, role: str, style: str, recorded: bool
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A move is applied only when Word recorded it.",
    "A paragraph restyled as a heading, a list item or a quotation"): given the style of a
    block the build leaves without an identifier and reworded past most of its words, a
    paragraph is reported deleted and the restyled block listed as new text, with the
    record as without it. Restyled keeping most of its words, its rewording merges and the
    style change is dropped without a word; given a style the build uses nowhere, it merges
    however far it was reworded."""
    paragraph = Block(("p",), "The ratio was computed from a table of counts for each drug.")
    others = [
        Block((), "A quotation from the guideline.", role="quote", style="block text"),
        Block((), "an item of a list", role="list", style="compact+item"),
        Block((), "Lima, a line block.", style="line block"),
    ]
    sent = [_heading("Methods"), _ALPHA_BLOCK, paragraph, *others, _ZULU_BLOCK]
    for words in (
        "We derived the estimate by logistic modelling instead.",
        "The ratio was computed from a two by two table of counts for each drug.",
    ):
        restyled = Block(("p",), words, role=role, style=style)
        returned = [sent[0], _ALPHA_BLOCK, restyled, *others, _ZULU_BLOCK]
        plan, _known, _path, _text = _planned(tmp_path, sent, returned, recorded=recorded)
        if words.startswith("We derived") and style != "a style the build uses nowhere":
            assert plan.gone == ("p",) and not plan.merged, plan
            assert plan.unidentified == (words,)
        else:
            assert plan.merged == {"p": words} and not plan.gone, plan
            assert not plan.unidentified and not plan.refused


@pytest.mark.parametrize("typed", ["a subheading", "nothing"])
def test_a_subheading_typed_above_a_paragraph_reports_it_moved(tmp_path: Path, typed: str) -> None:
    """A known gap (DESIGN.md, Known gaps, "A move is applied only when Word recorded it.",
    "A subheading typed above a paragraph without Track Changes"): the subheading takes the
    paragraph's identifier, as text typed at its start does, and the paragraph, back without
    one, is reported as moved in Word, though it never moved; nothing is written. Only an
    empty line, Enter pressed there and nothing typed, gives the identifier back."""
    paragraph = Block(("p",), "The ratio was computed from a table of counts for each drug.")
    sent = [_ALPHA_BLOCK, paragraph, _ZULU_BLOCK]
    line = (
        Block(("p",), "A new subheading", role="heading", style="heading 2")
        if typed == "a subheading"
        else Block(("p",), "")
    )
    returned = [_ALPHA_BLOCK, line, Block((), paragraph.text), _ZULU_BLOCK]
    plan, _known, _path, _text = _planned(tmp_path, sent, returned)
    assert not plan.merged and not plan.gone and not plan.refused, plan
    if typed == "a subheading":
        assert plan.displaced == (("p", paragraph.text),)
    else:
        assert plan.empty, plan


def test_a_rewording_holding_the_whole_of_another_paragraph_is_not_merged(
    tmp_path: Path,
) -> None:
    """A paragraph pasted in front of another took its identifier, and the other's text was
    then joined onto a third paragraph with no bookmark to say so. The third merged holding
    the other's whole text, which was then in the source twice."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import apply_plan, plan_import

    paragraphs = {
        "h": "Hepatic injury is the single event term used here.",
        "m": "The reporting odds ratio was computed from a table.",
        "r": "Reporting follows the declared checklist.",
        "z": "Zulu closes the section.",
    }
    path, known = source_of(tmp_path, paragraphs)
    before = path.read_text(encoding="utf-8")
    sent = [Block((name,), words) for name, words in paragraphs.items()]
    returned = [
        Block(("h",), paragraphs["r"]),
        Block(("m",), paragraphs["h"] + " " + paragraphs["m"]),
        Block(("r", "z"), paragraphs["z"]),
    ]
    plan = plan_import(known, sent, returned)
    assert {refusal.name for refusal in plan.refused} >= {"h", "m"}
    assert not plan.merged and not plan.moved
    apply_plan(known, plan)
    assert path.read_text(encoding="utf-8") == before


def test_a_paragraph_typed_in_front_of_another_refuses_that_one_only(tmp_path: Path) -> None:
    """Track Changes off, a new paragraph typed at the start of another: that one is refused
    beside the new text, and a rewording elsewhere in the document still merges."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import plan_import

    paragraphs = {
        "y": "The cohort included adult patients only.",
        "m": "Middle paragraph left alone.",
        "z": "Patients with prior liver disease were excluded.",
    }
    _path, known = source_of(tmp_path, paragraphs)
    sent = [Block((name,), words) for name, words in paragraphs.items()]
    edited = "Patients with prior liver disease were left out."
    returned = [
        Block(("y",), "A new paragraph typed here."),
        Block((), paragraphs["y"]),
        sent[1],
        Block(("z",), edited),
    ]
    plan = plan_import(known, sent, returned)
    assert [refusal.name for refusal in plan.refused] == ["y"]
    assert plan.merged == {"z": edited}


def test_a_sentence_deleted_while_a_paragraph_is_added_elsewhere_is_merged(
    tmp_path: Path,
) -> None:
    """A sentence of three words deleted while a paragraph of the same words is added
    elsewhere merges: three words are too few to tell a sentence moved from a coincidence,
    and a check by words that fired on them refused this ordinary pair of edits as a split.
    From four words on the pair is refused (the next test)."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import plan_import

    paragraphs = {
        "a": "Confidence intervals were derived from the standard error. They are two-sided.",
        "b": "Beta sits between them.",
        "c": "Gamma closes the section.",
    }
    _path, known = source_of(tmp_path, paragraphs)
    sent = [Block((name,), words) for name, words in paragraphs.items()]
    shorter = "Confidence intervals were derived from the standard error."
    returned = [Block(("a",), shorter), sent[1], sent[2], Block((), "They are two-sided.")]
    plan = plan_import(known, sent, returned)
    assert plan.merged == {"a": shorter}


def test_a_sentence_of_four_words_moved_into_a_paragraph_of_its_own_is_refused(
    tmp_path: Path,
) -> None:
    """From four words on, a sentence deleted from a paragraph while a paragraph of the same
    words is added elsewhere is refused. Merged, the sentence left the source, and the
    paragraph now holding it was only listed. It is also the shape of a split whose second
    half nothing beside it shows - a paragraph or an equation cut in between without Track
    Changes - and the words are all that tell the two apart. `main` merged it before #103;
    the maintainer chose refusing (2026-09-30)."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import plan_import

    paragraphs = {
        "a": "Confidence intervals were derived from the standard error. Both are two-sided tests.",
        "b": "Beta sits between them.",
        "c": "Gamma closes the section.",
    }
    _path, known = source_of(tmp_path, paragraphs)
    sent = [Block((name,), words) for name, words in paragraphs.items()]
    shorter = "Confidence intervals were derived from the standard error."
    returned = [Block(("a",), shorter), sent[1], sent[2], Block((), "Both are two-sided tests.")]
    plan = plan_import(known, sent, returned)
    assert [refusal.name for refusal in plan.refused] == ["a"], plan
    assert not plan.merged


@needs_pandoc
def test_a_paragraph_deleted_after_a_move_landed_in_front_of_it_is_reported_deleted(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A paragraph moved to the start of the last one of a section, that one then deleted,
    and the heading after it retitled, all with Track Changes on. The identifier was carried
    past the deleted paragraph onto the heading, and the heading's new title merged as the
    paragraph's text. (The move crosses a heading, so it is reported and not applied.)"""
    from manuscript_guard.cli import main

    document = built(project)
    source = project / "manuscript" / "main.md"
    before = source.read_text(encoding="utf-8")

    def edit(xml: str) -> str:
        tagged = tagged_xml(xml)
        assert "This analysis asks whether" in tagged[2]
        xml = _word_paste(xml, [tagged[3]], tagged[2], "tracked-move")
        landing = next(
            p
            for p in re.findall(r"<w:p>.*?</w:p>", xml, re.DOTALL)
            if "This analysis asks whether" in p
        )
        xml = xml.replace(landing, _tracked_deletion(landing), 1)
        assert ">Methods</w:t>" in xml
        return xml.replace(">Methods</w:t>", ">Study design</w:t>", 1)

    returned = rewrite(document, tmp_path / "retitled.docx", edit)
    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    out = capsys.readouterr().out
    assert "merging" not in out and "deleted in Word" in out, out
    assert source.read_text(encoding="utf-8") == before


@needs_pandoc
def test_a_paragraph_typed_in_front_of_one_then_deleted_is_not_a_join(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Track Changes on: a paragraph typed at the start of another, that other deleted, the
    next one reworded. The deleted paragraph's identifier was carried past it, and the three
    were reported as a join, with the deletion unreported."""
    from manuscript_guard.cli import main

    document = built(project)
    source = project / "manuscript" / "main.md"
    before = source.read_text(encoding="utf-8")

    def edit(xml: str) -> str:
        tagged = tagged_xml(xml)
        props, mark, runs = _parts(tagged[4])
        typed = _tracked_runs("<w:r><w:t>A new paragraph typed here.</w:t></w:r>", "ins")
        deleted = _tracked_deletion(f"<w:p>{props}{runs}</w:p>")
        return xml.replace(
            tagged[4], f"<w:p>{_tracked_mark(props, 'ins')}{mark}{typed}</w:p>{deleted}", 1
        ).replace("was computed", "was then computed", 1)

    returned = rewrite(document, tmp_path / "typed.docx", edit)
    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    out = capsys.readouterr().out
    assert "joined" not in out and "deleted in Word" in out, out
    assert "Hepatic injury is the single" in out
    assert source.read_text(encoding="utf-8") == before


@needs_pandoc
def test_a_paragraph_another_reviewer_deleted_does_not_take_an_identifier(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Two paragraphs typed in front of one with Track Changes on, the second deleted by
    another reviewer, and the paragraph reworded: the identifier went to the deleted one and
    vanished with it, and the paragraph it names was reported "moved in Word". It is refused
    as it was before, beside the new paragraph."""
    from manuscript_guard.cli import main

    document = built(project)
    source = project / "manuscript" / "main.md"
    before = source.read_text(encoding="utf-8")

    def edit(xml: str) -> str:
        paragraph = tagged_xml(xml)[5]
        props, mark, runs = _parts(paragraph)
        first = _tracked_runs("<w:r><w:t>A first new paragraph.</w:t></w:r>", "ins")
        gone = _tracked_runs(_tracked_runs("<w:r><w:t>A second one.</w:t></w:r>", "del"), "ins")
        deleted = f'<w:del w:id="{next(_WORD_IDS)}" {_BY}/></w:rPr>'
        both = _tracked_mark(props, "ins").replace("</w:rPr>", deleted, 1)
        typed = f"<w:p>{_tracked_mark(props, 'ins')}{mark}{first}</w:p>"
        typed += f"<w:p>{both}{gone}</w:p>"
        edited = runs.replace(
            "was computed",
            f'</w:t></w:r>{_tracked_runs("<w:r><w:t>was computed</w:t></w:r>", "del")}'
            f'{_tracked_runs("<w:r><w:t>was then computed</w:t></w:r>", "ins")}'
            '<w:r><w:t xml:space="preserve">',
            1,
        )
        assert edited != runs
        return xml.replace(paragraph, typed + f"<w:p>{props}{edited}</w:p>", 1)

    returned = rewrite(document, tmp_path / "second.docx", edit)
    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    out = capsys.readouterr().out
    assert "moved in Word" not in out and "deleted in Word" not in out, out
    assert "NOT merged" in out and "was then computed" in out, out
    assert source.read_text(encoding="utf-8") == before


@pytest.mark.parametrize("boundary", ["heading", "comment"])
def test_a_move_beside_a_split_is_held_whatever_stands_next_to_the_new_text(
    tmp_path: Path, boundary: str
) -> None:
    """A section that gained text keeps its order. The section was found from the paragraphs
    either side of the new text, and a paragraph moved in from another section standing
    beside it hid the one it was in: a paragraph moved between the halves of a split was
    reordered to after the whole of it. Walking past paragraphs named misplaced was not
    enough: across an HTML comment, which ends a section in the source and shows nothing in
    Word, the one moved in is not named misplaced, and it hid the section all the same."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import apply_plan, plan_import

    path = tmp_path / "main.md"
    words = {
        "x": "Xray opens section one.",
        "y": "Yankee closes section one. It has a second sentence.",
        "f": "Foxtrot opens section two.",
        "g": "Golf closes section two.",
    }
    between = "# Two" if boundary == "heading" else "<!-- a note -->"
    text = f"# One\n\n{words['x']}\n\n{words['y']}\n\n{between}\n\n{words['f']}\n\n{words['g']}\n"
    path.write_text(text, encoding="utf-8")
    known = {name: (path, w, text.index(w)) for name, w in words.items()}
    shown = [Block((), "Two")] if boundary == "heading" else []
    sent = [Block((), "One"), Block(("x",), words["x"]), Block(("y",), words["y"]),
            *shown, Block(("f",), words["f"]), Block(("g",), words["g"])]
    returned = [
        sent[0],
        Block(("y",), "Yankee closes section one."),
        Block(("x",), words["x"], arrived=True),
        Block(("f",), words["f"], arrived=True),
        Block((), "It has a second sentence."),
        *shown,
        sent[-1],
    ]
    plan = plan_import(known, sent, returned)
    assert not plan.moved and not plan.merged
    apply_plan(known, plan)
    assert path.read_text(encoding="utf-8") == text


@pytest.mark.parametrize("how", ["cut", "copied"])
def test_a_move_beside_a_split_is_held_past_a_quotation_pasted_without_track_changes(
    tmp_path: Path, how: str
) -> None:
    """B1's route across an HTML comment, with a quotation cut or copied without Track
    Changes and pasted beside the paragraph moved in. A walk that stopped at any untagged
    block reading as sent stopped at the quotation, never reached the split's own section,
    and a move between the halves was written after the whole paragraph."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import apply_plan, plan_import

    path = tmp_path / "main.md"
    words = {
        "x": "Xray opens section one.",
        "y": "Yankee closes section one. It has a second sentence.",
        "f": "Foxtrot opens section two.",
        "g": "Golf closes section two.",
        "h": "Hotel follows the quotation.",
    }
    quote = "A quotation of the guideline."
    text = (
        f"# One\n\n{words['x']}\n\n{words['y']}\n\n<!-- a note -->\n\n{words['f']}\n\n"
        f"{words['g']}\n\n> {quote}\n\n{words['h']}\n"
    )
    path.write_text(text, encoding="utf-8")
    known = {name: (path, w, text.index(w)) for name, w in words.items()}
    sent = [Block((), "One"), Block(("x",), words["x"]), Block(("y",), words["y"]),
            Block(("f",), words["f"]), Block(("g",), words["g"]), Block((), quote),
            Block(("h",), words["h"])]
    returned = [
        sent[0],
        Block(("y",), "Yankee closes section one."),
        Block(("x",), words["x"], arrived=True),
        Block((), quote),
        Block(("f",), words["f"], arrived=True),
        Block((), "It has a second sentence."),
        sent[4],
        *([Block((), quote)] if how == "copied" else []),
        sent[6],
    ]
    plan = plan_import(known, sent, returned)
    assert not plan.moved and not plan.merged, plan
    apply_plan(known, plan)
    assert path.read_text(encoding="utf-8") == text


def _sections_of(tmp_path: Path, sections: dict[str, dict[str, str]]):
    """A source of headed sections, and each paragraph's identifier, `known` and sent block."""
    from manuscript_guard.docxtext import Block

    path = tmp_path / "main.md"
    text = "".join(
        f"# {title}\n\n" + "".join(f"{w}\n\n" for w in words.values())
        for title, words in sections.items()
    )
    path.write_text(text, encoding="utf-8")
    words = {name: w for paragraphs in sections.values() for name, w in paragraphs.items()}
    known = {name: (path, w, text.index(w)) for name, w in words.items()}
    block = {name: Block((name,), w) for name, w in words.items()}
    heading = {title: Block((), title) for title in sections}
    sent = [
        b
        for title, paragraphs in sections.items()
        for b in (heading[title], *(block[name] for name in paragraphs))
    ]
    return known, sent, block, heading, words


def test_a_withheld_move_quotes_only_the_new_text_in_its_own_section(tmp_path: Path) -> None:
    """A move withheld for new text in its section is reported with that text, to show the
    author what made its place uncertain. New text anywhere in the document was quoted: a
    paragraph typed in the Introduction headed the list for a move withheld in Methods."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import plan_import

    known, sent, block, heading, words = _sections_of(
        tmp_path,
        {
            "Introduction": {
                "i1": "India one opens the introduction.",
                "i2": "India two closes the introduction.",
            },
            "Methods": {
                "a1": "Alpha one opens the methods.",
                "a2": "Alpha two stands in the middle of them.",
                "a3": "Alpha three closes the methods.",
            },
        },
    )
    elsewhere = Block((), "A paragraph typed into the introduction.")
    here = Block((), "A paragraph typed into the methods.")
    returned = [
        heading["Introduction"], block["i1"], elsewhere, block["i2"],
        heading["Methods"], Block(("a3",), words["a3"], arrived=True),
        block["a1"], here, block["a2"],
    ]
    plan = plan_import(known, sent, returned)
    assert plan.withheld == ("a3",), plan
    assert plan.held_by == (here.text,), plan


def test_a_rewording_that_took_in_a_vanished_paragraph_is_not_merged(tmp_path: Path) -> None:
    """A paragraph cut and pasted onto the end of one elsewhere, with a word typed to join
    them: the one it joined merged holding it, and the report told the author to move the
    vanished paragraph in the .md rather than delete it - so its text was in the source
    twice."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import apply_plan, plan_import

    paragraphs = {
        "x": "Patients with prior liver disease were excluded from every analysis we ran.",
        "m": "Middle paragraph left alone.",
        "y": "The cohort included adult patients only.",
        "z": "Zulu closes it.",
    }
    path, known = source_of(tmp_path, paragraphs)
    before = path.read_text(encoding="utf-8")
    sent = [Block((name,), words) for name, words in paragraphs.items()]
    joined = paragraphs["y"] + " Moreover, " + paragraphs["x"][0].lower() + paragraphs["x"][1:]
    returned = [Block(("x", "m"), paragraphs["m"]), Block(("y",), joined), sent[3]]
    plan = plan_import(known, sent, returned)
    assert "y" in [refusal.name for refusal in plan.refused] and not plan.merged
    apply_plan(known, plan)
    assert path.read_text(encoding="utf-8") == before


def test_a_rewording_that_gained_most_of_a_deleted_paragraphs_words_is_refused(
    tmp_path: Path,
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A move is applied only when Word recorded it.",
    "A rewording that gained most of a vanished paragraph's words is refused."): a paragraph
    deleted in one place and paraphrased into another in the same round has the rewording
    refused, and the deleted one is reported as moved, its words being back elsewhere. A
    rewording that gained fewer of its words merges, and the paragraph is reported
    deleted: the other side of "most of its words"."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import plan_import

    paragraphs = {
        "x": "Patients with prior liver disease were excluded from every analysis we ran.",
        "m": "Middle paragraph left alone.",
        "y": "The cohort included adult patients only.",
        "z": "Zulu closes it.",
    }
    _path, known = source_of(tmp_path, paragraphs)
    sent = [Block((name,), words) for name, words in paragraphs.items()]
    paraphrased = (
        "The cohort included adult patients only, and patients with prior liver disease "
        "were excluded from each analysis we ran."
    )
    plan = plan_import(known, sent, [sent[1], Block(("y",), paraphrased), sent[3]])
    assert [refusal.name for refusal in plan.refused] == ["y"] and not plan.merged, plan
    assert "it came back holding another paragraph" in plan.refused[0].why[0]
    assert plan.displaced == (("x", paraphrased),) and not plan.gone
    fewer = (
        "The cohort included adult patients only, and patients with liver disease were left out."
    )
    plan = plan_import(known, sent, [sent[1], Block(("y",), fewer), sent[3]])
    assert plan.merged == {"y": fewer} and plan.gone == ("x",) and not plan.refused, plan


def test_a_paragraph_moved_beside_a_reworded_one_refuses_the_rewording(tmp_path: Path) -> None:
    """A known gap (DESIGN.md, Known gaps, "A move is applied only when Word recorded it.",
    "A paragraph moved beside a reworded one refuses the rewording"): a paragraph moved
    with Track Changes on, landing directly under one reworded in the same round, refuses
    that rewording as split, as new text there would. Moved elsewhere - to the top of the
    section, which changes the order, or to its end - or not moved, the rewording merges."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import plan_import

    paragraphs = {
        "a": "Alpha opens the section here.",
        "b": "Bravo is reworded in Word by the co-author.",
        "c": "Charlie stands in the middle of it.",
        "d": "Delta closes the section here.",
    }
    _path, known = source_of(tmp_path, paragraphs)
    sent = [Block((name,), words) for name, words in paragraphs.items()]
    reworded = Block(("b",), "Bravo is reworded in Word by a co-author.")
    delta = Block(("d",), paragraphs["d"], arrived=True)
    plan = plan_import(known, sent, [sent[0], reworded, delta, sent[2]])
    assert [refusal.name for refusal in plan.refused] == ["b"] and not plan.merged, plan
    assert "it came back with a new paragraph beside it" in plan.refused[0].why[0]
    for returned in (
        [delta, sent[0], reworded, sent[2]],
        [sent[0], reworded, sent[2], delta],
        [sent[0], reworded, *sent[2:]],
    ):
        plan = plan_import(known, sent, returned)
        assert plan.merged == {"b": reworded.text} and not plan.refused, plan


def test_an_empty_line_gives_back_only_the_identifier_that_matched(tmp_path: Path) -> None:
    """A paragraph cut without Track Changes left its identifier on the empty line a spacer
    renders as, and was pasted just below it. Both identifiers went to the pasted text, and
    the spacer was reported "deleted in Word" - an invitation to delete the author's spacer."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import plan_import

    path = tmp_path / "main.md"
    text = "Sierra is a paragraph.\n\n&nbsp;\n\nTango follows.\n"
    path.write_text(text, encoding="utf-8")
    known = {
        "s": (path, "Sierra is a paragraph.", 0),
        "h": (path, "&nbsp;", text.index("&nbsp;")),
        "t": (path, "Tango follows.", text.index("Tango")),
    }
    sent = [Block(("s",), "Sierra is a paragraph."), Block(("h",), ""),
            Block(("t",), "Tango follows.")]
    returned = [Block(("s", "h"), ""), Block((), "Sierra is a paragraph."), sent[2]]
    plan = plan_import(known, sent, returned)
    assert "h" not in plan.gone and "h" not in [name for name, _t in plan.displaced]


@needs_pandoc
def test_a_recorded_move_ended_with_enter_is_still_a_move(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Enter at the end of the moved copy marks its paragraph mark inserted rather than moved,
    and the pairing asked for a moved mark: the move was reported as one Word did not
    record."""
    from manuscript_guard.cli import main

    document = built(project)
    source = project / "manuscript" / "main.md"
    before = source.read_text(encoding="utf-8")

    def move(xml: str) -> str:
        tagged = tagged_xml(xml)
        xml = _word_paste(xml, [tagged[5]], tagged[3], "tracked-move")
        arrived = xml.index("w:moveToRangeStart")
        mark = xml.rindex("<w:moveTo ", 0, arrived)
        xml = xml[:mark] + "<w:ins " + xml[mark + len("<w:moveTo ") :]
        end = xml.index("</w:p>", arrived) + len("</w:p>")
        # The new empty line ends with the copy's own mark, still a moved one.
        empty = f"<w:p>{_tracked_mark('', 'moveTo')}</w:p>"
        return xml[:end] + empty + xml[end:]

    returned = rewrite(document, tmp_path / "enter.docx", move)
    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 0
    out = capsys.readouterr().out
    assert "moved in Word" not in out, out
    after = source.read_text(encoding="utf-8")
    assert by_heading(after) == _moved_first(before, "# Methods", "The reporting odds ratio")


@needs_pandoc
def test_a_move_held_back_says_what_held_it(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A heading retitled with Track Changes on is text the document as sent did not have, and
    it holds the moves beside it. The report said "a paragraph split, or a new one (below)",
    and nothing was below."""
    from manuscript_guard.cli import main

    document = built(project)
    source = project / "manuscript" / "main.md"
    before = source.read_text(encoding="utf-8")

    def move(xml: str) -> str:
        tagged = tagged_xml(xml)
        xml = _word_paste(xml, [tagged[5]], tagged[3], "tracked-move")
        return xml.replace(">Methods</w:t>", ">Study design</w:t>", 1)

    returned = rewrite(document, tmp_path / "retitled.docx", move)
    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    out = capsys.readouterr().out
    assert "not applied" in out and "Study design" in out, out
    assert source.read_text(encoding="utf-8") == before


@needs_pandoc
def test_a_document_built_before_moves_were_recorded_is_named(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A document built before the build let Word record moves brings every move back as a
    deletion and new text. The advice named a version the command line cannot show; the
    document itself says which kind it is."""
    from manuscript_guard.cli import main

    document = built(project)

    def move(xml: str) -> str:
        tagged = tagged_xml(xml)
        return _word_paste(xml, [tagged[5]], tagged[3], "tracked")

    returned = rewrite(document, tmp_path / "old.docx", move)
    scratch = tmp_path / "old-settings.docx"
    with zipfile.ZipFile(returned) as zin, zipfile.ZipFile(scratch, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "word/settings.xml":
                data = data.replace(b"<w:zoom ", b"<w:doNotTrackMoves /><w:zoom ", 1)
                assert b"doNotTrackMoves" in data
            zout.writestr(item, data)
    capsys.readouterr()
    assert main(["import", str(scratch), str(project)]) == 1
    out = capsys.readouterr().out
    assert "record moves" in out and "rebuild" in out.lower(), out


@needs_pandoc
def test_a_built_document_lets_word_record_a_move_as_a_move(project: Path) -> None:
    """Pandoc's reference document carries `w:doNotTrackMoves`, so with Track Changes on Word
    wrote a cut and paste as a deletion and an unrelated insertion, and dropped the one piece
    of markup that says which paragraph arrived where."""
    with zipfile.ZipFile(built(project)) as archive:
        settings = archive.read("word/settings.xml").decode("utf-8")
    assert "<w:settings" in settings and "doNotTrackMoves" not in settings


def source_of(tmp_path: Path, paragraphs: dict[str, str]) -> tuple[Path, dict]:
    """A one-file manuscript and the identifier table `tagged_paragraphs` would give it."""
    path = tmp_path / "main.md"
    path.write_text("\n\n".join(paragraphs.values()) + "\n", encoding="utf-8")
    known, at = {}, 0
    for name, text in paragraphs.items():
        known[name] = (path, text, at)
        at += len(text) + 2
    return path, known


def test_a_join_that_lost_its_bookmark_and_an_edit_is_still_a_join(tmp_path: Path) -> None:
    """Selecting across the boundary and retyping deletes the second bookmark. Recognised by
    one unbroken run of the second paragraph's words, a single edited word in the middle of
    it split the run, the join went unseen, and the text was in the source twice."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import apply_plan, plan_import

    paragraphs = {
        "a": "Alpha comes first here.",
        "b": "The cohort included adult patients only.",
        "c": "Patients with prior liver disease were excluded from all analyses.",
    }
    path, known = source_of(tmp_path, paragraphs)
    before = path.read_text(encoding="utf-8")
    sent = [Block((name,), text) for name, text in paragraphs.items()]
    joined = paragraphs["b"] + " " + paragraphs["c"].replace("disease", "condition")
    returned = [sent[0], Block(("b",), joined)]

    plan = plan_import(known, sent, returned)
    assert plan.joined == (("b", "c"),)
    assert not plan.merged and not plan.gone
    apply_plan(known, plan)
    assert path.read_text(encoding="utf-8") == before


def test_a_join_is_seen_when_the_first_paragraph_was_reworded_too(tmp_path: Path) -> None:
    """Retyping across the boundary rewords the transition as well. Counting only the words
    the first paragraph gained against its old text let the diff hand the absorbed
    paragraph's common words ("the", "patients", "study") to the old text, and the join
    went unseen."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import plan_import

    paragraphs = {
        "b": "The patients in the study were included for the analysis form.",
        "c": "The patients in the study were also excluded from the cohort for the consent form.",
    }
    _path, known = source_of(tmp_path, paragraphs)
    sent = [Block((name,), text) for name, text in paragraphs.items()]
    joined = (
        "In the study, the patients were included for the analysis form, and the patients "
        "in the study were also excluded from the cohort for the consent form."
    )
    plan = plan_import(known, sent, [Block(("b",), joined)])
    assert plan.joined == (("b", "c"),)
    assert not plan.merged


def test_a_deletion_beside_a_small_rewording_is_not_a_join(tmp_path: Path) -> None:
    """The other side of the same judgement: deleting a paragraph and fixing a word in the
    one before it must still merge the fix."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import plan_import

    paragraphs = {
        "b": "The cohort included adult patients only, recruited over ten years.",
        "c": "Patients with prior liver disease were excluded from all analyses.",
    }
    _path, known = source_of(tmp_path, paragraphs)
    sent = [Block((name,), text) for name, text in paragraphs.items()]
    edited = "The cohort included adult patients only, recruited over a decade."
    plan = plan_import(known, sent, [Block(("b",), edited)])
    assert plan.gone == ("c",) and not plan.joined
    assert plan.merged == {"b": edited}


@pytest.mark.parametrize("kept", [0, 2, 3, 10])
def test_a_join_that_rewrote_the_second_paragraph_past_the_ratio_merges_as_a_rewording(
    tmp_path: Path, kept: int
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A join that lost its bookmark is recognised by
    resemblance, which is a judgement."): joined across the boundary, the second paragraph's
    bookmark lost, and the second paragraph rewritten keeping its first `kept` words of ten.
    `_absorbed` compares the ratio of the returned words against the first paragraph alone
    and against the two together. With two kept, the first is the higher: the first is
    merged with the combined text, and the second is reported deleted and left in place.
    With three kept, together is the higher (by 18/33 to 12/23 in the review's count), and
    the block is a join, as with all ten: nothing is merged."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import _absorbed, apply_plan, plan_import

    paragraphs = {
        "a": "Alpha comes first here.",
        "b": "The cohort included adult patients only.",
        "c": "Patients with prior liver disease were excluded from all analyses.",
    }
    path, known = source_of(tmp_path, paragraphs)
    sent = [Block((name,), text) for name, text in paragraphs.items()]
    second = paragraphs["c"].split()
    new = ["Anyone", "whose", "hepatic", "history", "was", "known", "stayed", "out", "of",
           "each", "model."]  # fmt: skip
    returned = f"{paragraphs['b']} {' '.join(second[:kept] + new[kept:])}"
    plan = plan_import(known, sent, [sent[0], Block(("b",), returned)])
    joined = _absorbed(returned, paragraphs["c"], paragraphs["b"])
    assert joined is (kept >= 3), (kept, returned)
    if kept >= 3:
        assert plan.joined == (("b", "c"),) and not plan.merged and not plan.gone, plan
    else:
        assert plan.merged == {"b": returned} and plan.gone == ("c",), plan
        assert not plan.joined and not plan.refused
        apply_plan(known, plan)
        assert blocks(path.read_text(encoding="utf-8")) == [
            "Alpha comes first here.", returned, paragraphs["c"]
        ]


def test_a_no_break_space_typed_in_word_is_an_edit(tmp_path: Path) -> None:
    """Compared with its spaces made plain, a paragraph whose only change was a no-break space
    read as untouched, and the co-author's typography was dropped with nothing reported."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import plan_import

    _path, known = source_of(tmp_path, {"a": "Le mot : clair."})
    sent, returned = [Block(("a",), "Le mot : clair.")], [Block(("a",), "Le mot\u00a0: clair.")]
    plan = plan_import(known, sent, returned)
    assert plan.merged == {"a": "Le mot\u00a0: clair."}


@needs_pandoc
def test_a_no_break_space_added_at_either_end_of_a_paragraph_is_dropped(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A known gap (DESIGN.md, Known gaps, "Merging a reworded paragraph refuses, rather than
    drops", a space at either end of a paragraph): a no-break space the co-author added at
    the start or the end of a paragraph is dropped, silently where it is the only change,
    and left out of the paragraph merged where there is another. Inside a paragraph it is an
    edit (the test above)."""
    from manuscript_guard.cli import main

    document = built(project)
    source = project / "manuscript" / "main.md"
    before = source.read_text(encoding="utf-8")
    funding = "This work received no funding."
    for name, now in (("end", f"{funding}\u00a0"), ("start", f"\u00a0{funding}")):
        returned = edit_docx(document, tmp_path / f"{name}.docx", {funding: now})
        capsys.readouterr()
        assert main(["import", str(returned), str(project), "--apply"]) == 0, name
        assert "nothing came back" in capsys.readouterr().out, name
        assert source.read_text(encoding="utf-8") == before, name
    now = "This work received no external funding.\u00a0"
    edited = edit_docx(document, tmp_path / "edited.docx", {funding: now})
    assert main(["import", str(edited), str(project), "--apply"]) == 0
    assert source.read_text(encoding="utf-8") == before.replace(
        funding, "This work received no external funding."
    )


@needs_pandoc
def test_curly_quotes_turned_straight_in_word_come_back_as_nothing(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A straight quote from Word is typeset like one in
    the source"): “a signal” turned into "a signal" rebuilds the paragraph as the
    source has it, so the change is lost and nothing is reported."""
    from manuscript_guard.cli import main

    with_paragraphs(project, 'They called it "a signal" in the cohort.')
    returned = edit_docx(
        built(project), tmp_path / "back.docx", {"\u201ca signal\u201d": "&quot;a signal&quot;"}
    )
    assert "&quot;a signal&quot;" in _docx_part(returned, "word/document.xml")
    source = project / "manuscript" / "main.md"
    before = source.read_text(encoding="utf-8")
    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 0
    assert "nothing came back" in capsys.readouterr().out
    assert source.read_text(encoding="utf-8") == before


@pytest.mark.parametrize(
    ("source", "rendered", "returned", "named"),
    [
        pytest.param(
            "See the note[^missing] for how the cohort was defined.",
            "See the note[^missing] for how the cohort was defined.",
            "See the note for how the cohort was defined.",
            ("a footnote",),
            id="footnote-without-a-definition",
        ),
        pytest.param(
            "See ![Forest plot](nowhere.png) for the estimates.",
            "See Forest plot for the estimates.",
            "See for the estimates.",
            ("an image",),
            id="image-without-a-file",
        ),
        pytest.param(
            "The ratio was {{results.x}} in all adults.[^missing]",
            "The ratio was 3.84 in all adults.[^missing]",
            "The ratio was 3.84 in all adults.",
            ("a footnote",),
            id="after-a-binding",
        ),
        pytest.param(
            "[^missing] The ratio was {{results.x}} in all adults.",
            "[^missing] The ratio was 3.84 in all adults.",
            "The ratio was 3.84 in all adults.",
            ("a footnote",),
            id="before-a-binding",
        ),
    ],
)
def test_an_edit_that_matches_a_wrong_reading_of_the_source_is_refused(
    source: str, rendered: str, returned: str, named: tuple[str, ...]
) -> None:
    """Keeping the source whenever Word's text read as the source does was meant for pandoc's
    no-break space taken out again. But the reading is wrong where pandoc prints as text what
    it takes for markup - a footnote reference with no note, an image with no file - and a
    co-author deleting that text matched the reading: the source was kept, the edit dropped,
    and import said "nothing came back". The reading counts only where it agrees with what
    was sent."""
    aligned = align(source, rendered, returned)
    assert aligned.rebuilt is None
    assert aligned.markup == named


def test_pandocs_no_break_space_taken_out_in_word_is_not_reported(tmp_path: Path) -> None:
    """A paragraph whose only change undoes pandoc's typesetting has nothing to merge, and
    reporting it as merged made a dry run exit 1 asking for an `--apply` that did nothing."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import plan_import

    source = "See *this*, e.g. here."
    _path, known = source_of(tmp_path, {"a": source})
    sent = [Block(("a",), "See this, e.g.\u00a0here.")]
    plan = plan_import(known, sent, [Block(("a",), "See this, e.g. here.")])
    assert plan.empty


def test_word_text_keeps_a_no_break_space_and_collapses_layout(tmp_path: Path) -> None:
    """A tab, a line break and a run of spaces are layout, and read as one space. A no-break
    space is a character somebody chose, and is read as the character it is."""
    from manuscript_guard.docxtext import blocks

    main = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    xml = (
        f'<w:document xmlns:w="{main}"><w:body><w:p>'
        '<w:bookmarkStart w:id="0" w:name="mg-p-x-0"/><w:r>'
        '<w:t xml:space="preserve">5\u00a0mg  and\u202f:</w:t><w:tab/>'
        '<w:t xml:space="preserve"> «\u00a0x\u2007y\u00a0» \n end</w:t>'
        "</w:r></w:p></w:body></w:document>"
    )
    document = tmp_path / "a.docx"
    with zipfile.ZipFile(document, "w") as archive:
        archive.writestr("word/document.xml", xml)
    assert [b.text for b in blocks(document)] == ["5\u00a0mg and\u202f: «\u00a0x\u2007y\u00a0» end"]


@pytest.mark.parametrize("bookmark", ["kept", "lost"])
def test_a_move_elsewhere_does_not_land_inside_a_join(tmp_path: Path, bookmark: str) -> None:
    """A paragraph that is not applied - joined, deleted, moved to another file - used to keep
    its slot while the paragraphs around it moved, so another paragraph's move could land
    between two halves of a join. It travels with the paragraph it followed."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import apply_plan, plan_import

    paragraphs = {"a": "Text A here.", "b": "Text B here.", "c": "Text C here."}
    path, known = source_of(tmp_path, paragraphs)
    sent = [Block((name,), text) for name, text in paragraphs.items()]
    names = ("b", "c") if bookmark == "kept" else ("b",)
    returned = [Block(names, "Text B here. Text C here."), sent[0]]

    plan = plan_import(known, sent, returned)
    assert plan.joined == (("b", "c"),)
    apply_plan(known, plan)
    after = blocks(path.read_text(encoding="utf-8"))
    assert after == ["Text B here.", "Text C here.", "Text A here."]


def test_a_deleted_paragraph_stays_after_the_one_it_followed(tmp_path: Path) -> None:
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import apply_plan, plan_import

    paragraphs = {"a": "Text A here.", "b": "Text B here.", "c": "Text C here."}
    path, known = source_of(tmp_path, paragraphs)
    sent = [Block((name,), text) for name, text in paragraphs.items()]

    plan = plan_import(known, sent, [sent[2], sent[0]])
    assert plan.gone == ("b",)
    apply_plan(known, plan)
    after = blocks(path.read_text(encoding="utf-8"))
    assert after == ["Text C here.", "Text A here.", "Text B here."]


def test_a_paragraph_that_came_back_twice_stays_where_it_was(tmp_path: Path) -> None:
    """Its text is refused, and its place must be too: the first copy used to decide where
    the paragraph went, so a copy pasted earlier in the document moved it there."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import apply_plan, plan_import

    path = tmp_path / "main.md"
    text = "Alpha one.\n\nBeta two.\n\nGamma three.\n"
    path.write_text(text, encoding="utf-8")
    known = {
        "a": (path, "Alpha one.", 0),
        "b": (path, "Beta two.", 12),
        "c": (path, "Gamma three.", 23),
    }
    sent = [Block(("a",), "Alpha one."), Block(("b",), "Beta two."), Block(("c",), "Gamma three.")]
    returned = [Block(("c",), "Gamma three."), *sent]

    plan = plan_import(known, sent, returned)
    apply_plan(known, plan)
    assert [refusal.name for refusal in plan.refused] == ["c"]
    assert path.read_text(encoding="utf-8") == text


def test_a_rewritten_paragraph_with_its_old_text_pasted_after_it_is_not_given_away(
    tmp_path: Path,
) -> None:
    """A paragraph duplicated and its first copy rewritten reads like an identifier that slid
    onto text pasted in front of it: the untouched copy comes next, reading exactly as the
    paragraph was sent. Given to that copy, the identifier would say nothing changed, and the
    rewrite would be dropped without a word. It stays refused as a split."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import plan_import

    paragraphs = {
        "a": "Alpha comes first here.",
        "b": "The cohort included adult patients only, recruited over ten years.",
    }
    _path, known = source_of(tmp_path, paragraphs)
    sent = [Block((name,), text) for name, text in paragraphs.items()]
    rewritten = "Adults alone were recruited, across a decade of enrolment."
    plan = plan_import(known, sent, [sent[0], Block(("b",), rewritten), Block((), paragraphs["b"])])
    assert [refusal.name for refusal in plan.refused] == ["b"]
    assert not plan.merged and not plan.gone


def test_a_vanished_paragraph_is_not_found_in_text_another_one_shares(tmp_path: Path) -> None:
    """Found again by its text only when no other paragraph of the document as sent reads the
    same: a limitation stated in the Abstract and again in the Discussion could be either."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import plan_import

    same = "Spontaneous reports are subject to notoriety bias."
    paragraphs = {"a": same, "b": "Text B here.", "c": same}
    path = tmp_path / "main.md"
    text = "# One\n\n" + same + "\n\n# Two\n\nText B here.\n\n" + same + "\n"
    path.write_text(text, encoding="utf-8")
    known = {"a": (path, same, 7), "b": (path, "Text B here.", text.index("Text B")),
             "c": (path, same, text.rindex(same))}
    sent = [Block((name,), words) for name, words in paragraphs.items()]
    # "c" cut, its bookmark left on nothing, and its text pasted untagged before "b".
    plan = plan_import(known, sent, [sent[0], Block((), same), sent[1]])
    assert plan.displaced == (("c", same),) and not plan.moved and not plan.gone


def test_import_without_pandoc_says_so_rather_than_crashing(
    project: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Import rebuilds the document to compare against, and died with a BuildError traceback
    when pandoc was missing. The returned document is read first, to know which document to
    rebuild, so it has to be readable and carry one of the paper's identifiers."""
    import manuscript_guard.build.document as document
    from manuscript_guard.cli import main
    from manuscript_guard.contracts import load_project
    from manuscript_guard.gates.review import document_digest
    from manuscript_guard.roundtrip import tagged_paragraphs

    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    loaded = load_project(project)[0]
    identifier = next(
        name
        for name, (path, _text, _start) in tagged_paragraphs(loaded).items()
        if path.name == "main.md"
    )
    returned = tmp_path / "back.docx"
    with zipfile.ZipFile(returned, "w") as archive:
        archive.writestr(
            "word/document.xml",
            f'<w:document xmlns:w="{w}"><w:body><w:p>'
            f'<w:bookmarkStart w:id="0" w:name="{identifier}"/><w:bookmarkEnd w:id="0"/>'
            f"<w:r><w:t>Text.</w:t></w:r></w:p></w:body></w:document>",
        )
    stamp_into(returned, document_digest(loaded))

    real = shutil.which
    monkeypatch.setattr(
        document.shutil,
        "which",
        lambda name, *a, **k: None if name == "pandoc" else real(name, *a, **k),
    )
    assert main(["import", str(returned), str(project)]) == 2
    assert "pandoc" in capsys.readouterr().err


def test_respond_from_a_file_that_is_not_a_docx_says_so(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from manuscript_guard.cli import main

    bogus = tmp_path / "reviews.docx"
    bogus.write_text("the reviewers' comments, pasted into a text file", encoding="utf-8")
    assert main(["respond", str(project), "--open", "--from", str(bogus)]) == 2
    assert "reviews.docx" in capsys.readouterr().err
    assert not (project / "revision").exists(), "no round opened from nothing"


# ------------------------------------------- end to end: markup a rewording must not delete


def with_paragraphs(project: Path, *paragraphs: str) -> None:
    """Paragraphs added to the example's Discussion, before the document is built."""
    path = project / "manuscript" / "main.md"
    anchor = "# Data availability"
    extra = "".join(f"{p}\n\n" for p in paragraphs)
    path.write_text(path.read_text(encoding="utf-8").replace(anchor, extra + anchor, 1), "utf-8")


@needs_pandoc
def test_import_keeps_an_inline_comment_and_footnote(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """End to end, the way it was found: a co-author rewords a paragraph carrying an inline
    comment and a footnote. `import --apply` exited 0 and the source lost the comment."""
    from manuscript_guard.cli import main

    paragraph = "Text <!-- keep me --> with a marker^[the footnote] beside it."
    with_paragraphs(project, paragraph)
    returned = edit_docx(built(project), tmp_path / "back.docx", {"beside it.": "near it."})

    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    out = capsys.readouterr().out
    text = (project / "manuscript" / "main.md").read_text(encoding="utf-8")
    assert paragraph in text, "the paragraph, comment and footnote included, is untouched"
    assert "an HTML comment and a footnote" in out, out


@needs_pandoc
def test_a_comment_opener_typed_in_word_leaves_every_paragraph_identified(
    project: Path, tmp_path: Path
) -> None:
    """End to end. A co-author types `<!--` into a paragraph, and the merge writes it
    escaped, `\\<!--`, which pandoc prints as typed. The next build took it for a comment
    opened there and closed by a `-->` further down, and the paragraphs between went without
    an identifier: a co-author's next edit to them was dropped with "nothing came back"."""
    from manuscript_guard.cli import main
    from manuscript_guard.roundtrip import paragraph_text

    with_paragraphs(
        project, "Alpha comes first.", "Beta sits between.", "Gamma shows an arrow --> here."
    )
    # Written into document.xml, where Word stores a typed `<` as `&lt;`.
    edits = {"Alpha comes first.": "Alpha comes first &lt;!-- as typed."}
    returned = edit_docx(built(project), tmp_path / "back.docx", edits)

    assert main(["import", str(returned), str(project), "--apply"]) == 0
    source = (project / "manuscript" / "main.md").read_text(encoding="utf-8")
    assert f"Alpha comes first {BACKSLASH}<!-- as typed." in source
    # Pandoc prints the `--` of `<!--` as a dash; the words are what is compared.
    printed = list(paragraph_text(built(project)).values())
    assert "Beta sits between." in printed
    assert any(text.startswith("Gamma shows an arrow") for text in printed)
    assert any(text.startswith("Alpha comes first <!") for text in printed)


@needs_pandoc
def test_import_merges_around_a_footnote_it_can_leave_alone(
    project: Path, tmp_path: Path
) -> None:
    """The refusal costs only the stretch that holds the footnote: an edit on the other side
    of a binding merges, and the footnote stays where it was."""
    from manuscript_guard.cli import main

    with_paragraphs(
        project, "Readers^[an aside] will find a ratio of {{results.ror.point}} in a second look."
    )
    returned = edit_docx(
        built(project), tmp_path / "back.docx", {"in a second look.": "in a closer look."}
    )

    assert main(["import", str(returned), str(project), "--apply"]) == 0
    text = (project / "manuscript" / "main.md").read_text(encoding="utf-8")
    assert (
        "Readers^[an aside] will find a ratio of {{results.ror.point}} in a closer look." in text
    )


@needs_pandoc
def test_import_does_not_flatten_a_narrative_citation(project: Path, tmp_path: Path) -> None:
    """Word shows `@key` as the author and year. Rebuilt from that, the citation became
    plain text, and the reference left the bibliography with nothing reported."""
    from manuscript_guard.cli import main

    paragraph = "As @fictionalClassSignal2019 reported, the signal was plain."
    with_paragraphs(project, paragraph)
    returned = edit_docx(
        built(project), tmp_path / "back.docx", {"the signal was plain.": "the signal was clear."}
    )

    assert main(["import", str(returned), str(project), "--apply"]) == 0
    assert paragraph.replace("plain.", "clear.") in (project / "manuscript" / "main.md").read_text(
        encoding="utf-8"
    ), "the rewording lands, and the citation is still a citation"


# -------------------------------------------- end to end: a no-break space comes back as typed


@needs_pandoc
@pytest.mark.parametrize(
    ("paragraph", "was", "now", "expected"),
    [
        pytest.param(
            "Patients received {{results.ror.point}}\u00a0mg daily in the first week.",
            "in the first week.",
            "in the second week.",
            "Patients received {{results.ror.point}}\u00a0mg daily in the second week.",
            id="dose",
        ),
        pytest.param(
            "Le rapport vaut {{results.ror.point}}\u00a0: «\u202fnet\u202f» selon nous.",
            "selon nous.",
            "à notre avis.",
            "Le rapport vaut {{results.ror.point}}\u00a0: «\u202fnet\u202f» à notre avis.",
            id="french-beside-a-binding",
        ),
        pytest.param(
            "Le mot : clair dans le texte.",
            "Le mot : clair",
            "Le mot\u00a0: clair",
            "Le mot\u00a0: clair dans le texte.",
            id="typed-in-word",
        ),
        pytest.param(
            "As Smith et al. reported, e.g. in {{results.ror.point}} of such cohorts.",
            "of such cohorts.",
            "of most such cohorts.",
            "As Smith et al. reported, e.g. in {{results.ror.point}} of most such cohorts.",
            id="pandoc-abbreviation",
        ),
    ],
)
def test_import_carries_a_no_break_space(
    project: Path, tmp_path: Path, paragraph: str, was: str, now: str, expected: str
) -> None:
    """End to end, the way it was found: a paragraph with "5 mg" or a French "mot :" is
    reworded in Word, and `import --apply` refused it, because Word's text was read with the
    no-break space made plain and merging would have lost it."""
    from manuscript_guard.cli import main

    with_paragraphs(project, paragraph)
    returned = edit_docx(built(project), tmp_path / "back.docx", {was: now})

    assert main(["import", str(returned), str(project), "--apply"]) == 0
    assert expected in (project / "manuscript" / "main.md").read_text(encoding="utf-8")


@needs_pandoc
def test_import_does_not_drop_an_edit_to_text_the_reading_hides(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """End to end, the way the review found it: `[^missing]` prints as text, the co-author
    deletes it, and import exited 0 with "nothing came back"."""
    from manuscript_guard.cli import main

    paragraph = "See the note[^missing] for how the cohort was defined."
    with_paragraphs(project, paragraph)
    returned = edit_docx(built(project), tmp_path / "back.docx", {"note[^missing]": "note"})

    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    assert "a footnote" in capsys.readouterr().out
    assert paragraph in (project / "manuscript" / "main.md").read_text(encoding="utf-8")


@needs_pandoc
def test_import_leaves_a_link_definition_where_it_was(project: Path, tmp_path: Path) -> None:
    """A definition has no identifier and reaches Word as nothing, so `import` never splices
    into it: a rewording of the paragraph after it merges into that paragraph alone, and the
    next build still links."""
    from manuscript_guard.cli import main

    definition = f"[reg]: {REGISTRY}"
    with_paragraphs(project, "See [the registry][reg] for details.", definition, "It is public.")
    returned = edit_docx(built(project), tmp_path / "back.docx", {"It is public.": "It is open."})

    assert main(["import", str(returned), str(project), "--apply"]) == 0
    text = (project / "manuscript" / "main.md").read_text(encoding="utf-8")
    assert f"for details.\n\n{definition}\n\nIt is open.\n" in text
    assert f'Target="{REGISTRY}"' in _docx_part(built(project), "word/_rels/document.xml.rels")


@needs_pandoc
@pytest.mark.parametrize(
    ("paragraph", "was", "now"),
    [
        pytest.param(
            "[Note]: patients (all adults) were enrolled.",
            "enrolled.",
            "recruited.",
            id="words-after-title",
        ),
        pytest.param(
            "[Box 1]: Definitions. Injury was an ALT above three times\n"
            "the upper limit of normal.",
            "limit of normal.",
            "limit of normal (ULN).",
            id="first-line-swallowed",
        ),
        # Not `[Methods]`: the example has that heading, and `[Methods]` is a link to it.
        pytest.param("[Aim]: to estimate the risk.", "the risk.", "its risk.", id="swallowed"),
    ],
)
def test_import_merges_prose_that_only_opens_like_a_definition(
    project: Path, tmp_path: Path, paragraph: str, was: str, now: str
) -> None:
    """End to end, the way two rounds of review found it. Each of these was taken for a
    definition and left without an identifier. Where pandoc printed it, or the lines under
    its first, a co-author's edit to it was dropped while `import` said nothing came back;
    where pandoc did not, the paragraph was missing from the document."""
    from manuscript_guard.cli import main

    with_paragraphs(project, paragraph)
    returned = edit_docx(built(project), tmp_path / "back.docx", {was: now})

    assert main(["import", str(returned), str(project), "--apply"]) == 0
    assert now in (project / "manuscript" / "main.md").read_text(encoding="utf-8")


@needs_pandoc
@pytest.mark.parametrize(
    "heading",
    [
        pytest.param("# Findings", id="atx"),
        pytest.param("Findings\n========", id="setext"),
        pytest.param("# Results\n## Findings", id="two-headings"),
        pytest.param(f"[reg]: {REGISTRY}", id="link-definition"),
        pytest.param(f"# Findings\n[reg]: {REGISTRY}", id="heading-and-definition"),
    ],
)
def test_import_merges_a_paragraph_written_straight_under_a_heading(
    project: Path, tmp_path: Path, heading: str
) -> None:
    """End to end, the way review found it. `# Findings` with its paragraph on the next line
    is one block starting with `#`, and every such block went unmarked. Pandoc reads a
    heading and a paragraph, so the paragraph reached Word with no identifier, and a
    co-author's edit to it was dropped while `import --apply` said nothing came back. A
    link's definition over the paragraph is passed over the same way."""
    from manuscript_guard.cli import main

    with_paragraphs(project, f"{heading}\nPatients were enrolled early.")
    edit = {"enrolled early.": "enrolled late."}
    returned = edit_docx(built(project), tmp_path / "back.docx", edit)

    assert main(["import", str(returned), str(project), "--apply"]) == 0
    text = (project / "manuscript" / "main.md").read_text(encoding="utf-8")
    assert f"{heading}\nPatients were enrolled late.\n" in text


@needs_pandoc
@pytest.mark.parametrize(
    ("definition", "second", "part", "resolved"),
    [
        pytest.param(
            f"[reg]: {REGISTRY}",
            "Omega sees [the registry][reg].",
            "word/_rels/document.xml.rels",
            f'Target="{REGISTRY}"',
            id="link",
        ),
        pytest.param(
            "[^cap]: Capped at forty milligrams.",
            "Omega was capped.[^cap]",
            "word/footnotes.xml",
            "Capped at forty milligrams.",
            id="footnote",
        ),
    ],
)
def test_a_paragraph_moved_across_a_definition_is_moved(
    project: Path, tmp_path: Path, definition: str, second: str, part: str, resolved: str
) -> None:
    """A definition renders nothing in the body, and pandoc reads it wherever it stands.
    As untagged source text between two paragraphs it counted as a section boundary, so a
    co-author's move across it was refused as a move past a heading, a table or a figure.
    The paragraphs now change places around it, and it still resolves."""
    from manuscript_guard.cli import main

    first = "Alpha comes first."
    with_paragraphs(project, first, definition, second)

    def swap(xml: str) -> str:
        paragraphs = tagged_xml(xml)
        alpha = next(p for p in paragraphs if "Alpha comes first" in p)
        omega = next(p for p in paragraphs if "Omega" in p)
        return xml.replace(omega, "", 1).replace(alpha, omega + alpha, 1)

    returned = rewrite(built(project), tmp_path / "moved.docx", swap)
    assert main(["import", str(returned), str(project), "--apply"]) == 0
    text = (project / "manuscript" / "main.md").read_text(encoding="utf-8")
    assert f"{second}\n\n{definition}\n\n{first}\n\n" in text
    assert resolved in _docx_part(built(project), part)


@needs_pandoc
def test_a_definition_beside_a_line_pandoc_prints_leaves_an_edit_merged(
    project: Path, tmp_path: Path
) -> None:
    """Round four: a definition over a line holding only a no-break space still counted as
    a definition between two paragraphs, though `_blocks` leaves it unmarked for that line,
    and pandoc prints the line as a block of its own. So the gap made no new section, the
    section held an untagged block, and an edit to the paragraph above was refused as one
    that reaches Word as more than one paragraph. On #54 alone the edit merges."""
    from manuscript_guard.cli import main

    with_paragraphs(
        project,
        "Alpha comes first.",
        f"[reg]: {REGISTRY}\n{chr(0xA0)}",
        f"[other]: {REGISTRY}/o",
        "Omega sees [the registry][reg] and [o][other].",
    )
    edits = {"Alpha comes first.": "Alpha now comes first."}
    returned = edit_docx(built(project), tmp_path / "back.docx", edits)
    assert main(["import", str(returned), str(project), "--apply"]) == 0
    text = (project / "manuscript" / "main.md").read_text(encoding="utf-8")
    assert "Alpha now comes first.\n\n" in text


def test_only_definitions_between_two_paragraphs_keep_them_in_one_section(
    project: Path,
) -> None:
    """Blank lines and definitions are no boundary; a table or a heading is. A definition
    under a line pandoc does not take for blank is prose to pandoc, not a definition: text
    between two paragraphs that holds one is a boundary, as any untagged text is."""
    from manuscript_guard.contracts import load_project
    from manuscript_guard.merge import _sections
    from manuscript_guard.roundtrip import only_definitions_between, tagged_paragraphs

    assert only_definitions_between(f"\n\n[late]: {REGISTRY}/late\n\n")
    assert not only_definitions_between(f"\n\n{chr(0xA0)}\n[late]: {REGISTRY}/late\n\n")
    # Over such a line, or under one with an empty line between, as `_blocks` leaves it.
    for between in (f"\n{chr(0xA0)}\n\n", f"\n\n{chr(0xA0)}\n\n", f"\n\n{chr(0x3000)}\n\n"):
        assert not only_definitions_between(
            f"\n\n[a]: {REGISTRY}/a{between}[b]: {REGISTRY}/b\n\n"
        )
    pieces = [
        "Alpha.",
        f"[reg]: {REGISTRY}",
        "[^cap]: A note.",
        "Beta.",
        "{{table.baseline}}",
        "Gamma.",
        f"[other]: {REGISTRY}/other",
        "# Heading",
        "Delta.",
    ]
    (project / "manuscript" / "sections.md").write_text("\n\n".join(pieces) + "\n", "utf-8")
    loaded, _report = load_project(project)
    known = {
        name: entry
        for name, entry in tagged_paragraphs(loaded).items()
        if entry[0].name == "sections.md"
    }
    section = {known[name][1]: number for name, (_path, number) in _sections(known).items()}
    assert section["Alpha."] == section["Beta."]
    assert section["Gamma."] == section["Beta."] + 1
    assert section["Delta."] == section["Gamma."] + 1


@needs_pandoc
@pytest.mark.parametrize(
    ("paragraph", "was", "now", "expected"),
    [
        pytest.param(
            "As Smith et al. reported, the signal was clear.",
            "the signal was clear.",
            "the signal was plain.",
            "As Smith et al. reported, the signal was plain.",
            id="plain",
        ),
        pytest.param(
            "In such cohorts, e.g. {{results.ror.point}} was the ratio.",
            "In such cohorts",
            "In these cohorts",
            "In these cohorts, e.g. {{results.ror.point}} was the ratio.",
            id="before-a-binding",
        ),
    ],
)
def test_import_writes_pandocs_no_break_space_back_as_a_space(
    project: Path, tmp_path: Path, paragraph: str, was: str, now: str, expected: str
) -> None:
    """End to end: a paragraph with "et al." or "e.g." reworded in Word put pandoc's no-break
    space into the .md as an invisible character. `expected` has plain spaces only."""
    from manuscript_guard.cli import main

    with_paragraphs(project, paragraph)
    returned = edit_docx(built(project), tmp_path / "back.docx", {was: now})

    assert main(["import", str(returned), str(project), "--apply"]) == 0
    assert expected in (project / "manuscript" / "main.md").read_text(encoding="utf-8")


# ------------------------------------ end to end: a write the next build would not identify

SHAPED = "[x]: https://example.org/xyz"
NOTE = "[^cap]: Capped at forty."
#: A block pandoc takes into the note above it: after a blank line, indented four columns,
#: a zero-width space that shows nothing. The note is marked for it, and prints as text.
RUNS_INTO = f"    {chr(0x200B)}\nIt was rare."


def swapped(first: str, second: str):
    """A co-author, simulated: the paragraph holding `second` cut and pasted above the one
    holding `first`."""

    def swap(xml: str) -> str:
        paragraphs = tagged_xml(xml)
        above = next(p for p in paragraphs if first in p)
        below = next(p for p in paragraphs if second in p)
        return xml.replace(below, "", 1).replace(above, below + above, 1)

    return swap


@needs_pandoc
def test_a_rewording_that_leaves_a_link_definition_is_refused(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """End to end, from the round-4 review of #72. A paragraph opening `[Note]:` with a
    narrative citation after it is prose, and marked. Cut down in Word to the label and the
    citation, it is a link's definition in the shape pandoc reads no other way: the next
    build would print nothing of it. No rewording written from Word can open so, since `[`
    comes back escaped; the kept stretches do it. Refused, with the source untouched."""
    from manuscript_guard.cli import main

    with_paragraphs(project, "[Note]: @fictionalClassSignal2019 says the ratio was high.")
    source = project / "manuscript" / "main.md"
    before = source.read_text(encoding="utf-8")
    returned = edit_docx(built(project), tmp_path / "cut.docx", {"says the ratio was high.": ""})

    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    out = capsys.readouterr().out
    assert "the next build would give it no identifier" in out
    assert source.read_text(encoding="utf-8") == before


@needs_pandoc
def test_a_move_that_would_make_a_paragraph_a_definition_is_refused(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """End to end. A note is marked where what is below it would run into it, and prints
    as text. Swapped in Word with the paragraph above it, it landed over a plain paragraph,
    where the next build read it as a note again and printed nothing of it in the body -
    while `import --apply` exited 0 and said it had reordered a paragraph."""
    from manuscript_guard.cli import main

    with_paragraphs(project, "Doses were capped.[^cap]", "Alpha comes first.", NOTE, RUNS_INTO)
    source = project / "manuscript" / "main.md"
    before = source.read_text(encoding="utf-8")
    document = built(project)
    assert "Capped at forty." in _docx_part(document, "word/document.xml")
    returned = rewrite(document, tmp_path / "moved.docx", swapped("Alpha comes", "Capped at"))

    capsys.readouterr()
    assert main(["import", str(returned), str(project)]) == 1
    dry = capsys.readouterr().out
    assert "without its identifier" in dry
    assert "applies the safe changes" not in dry
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    out = capsys.readouterr().out
    assert "without its identifier" in out
    assert "reordered" not in out
    assert source.read_text(encoding="utf-8") == before
    assert "Capped at forty." in _docx_part(built(project), "word/document.xml")


@needs_pandoc
def test_a_move_that_pushes_a_note_into_a_definitions_place_holds_its_section(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Review round one: the co-author moved only the first paragraph, below the note, and
    that pushed the note, which nobody touched, up into a place where it was a definition
    again. Holding back the note alone refused a paragraph nobody moved and put the others
    in an order neither side had. No move in the section is applied now, and each is named
    with the note it would leave behind."""
    from manuscript_guard.cli import main

    with_paragraphs(project, "Doses were capped.[^cap]", "Aaa first.", NOTE, RUNS_INTO)
    source = project / "manuscript" / "main.md"
    before = source.read_text(encoding="utf-8")
    document = built(project)
    once = rewrite(document, tmp_path / "once.docx", swapped("Doses were", "Aaa first"))
    returned = rewrite(once, tmp_path / "moved.docx", swapped("Doses were", "Capped at"))

    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    out = capsys.readouterr().out
    assert "Doses were capped." in out and "it would leave behind: [^cap]" in out
    assert "reordered" not in out
    assert source.read_text(encoding="utf-8") == before


@needs_pandoc
def test_a_move_across_a_definition_that_strands_a_note_holds_its_section(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A move may cross a link's definition within a section (#64), and none may leave a
    paragraph the next build would not identify (#69). The two meet here. Swapped in Word
    with the paragraph above it, the note marked for the indented block below it crossed
    `[reg]: ...` and landed over it, where the next build reads a note and prints nothing.
    The section is held, nothing is written, and the move named is the note's."""
    from manuscript_guard.cli import main

    with_paragraphs(
        project, "Doses were capped.[^cap]", "Alpha comes first.", f"[reg]: {REGISTRY}", NOTE,
        RUNS_INTO,
    )
    source = project / "manuscript" / "main.md"
    before = source.read_text(encoding="utf-8")
    returned = rewrite(built(project), tmp_path / "moved.docx", swapped("Alpha comes", "Capped at"))

    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    out = capsys.readouterr().out
    assert f"without its identifier:\n    {NOTE}\n    Not applied" in out
    assert "reordered" not in out
    assert source.read_text(encoding="utf-8") == before


@needs_pandoc
def test_the_other_changes_beside_a_refused_move_are_applied(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Moves are held back in the one section, and a rewording there still lands, in place;
    a move in another section is applied."""
    from manuscript_guard.cli import main

    with_paragraphs(
        project,
        "Doses were capped.[^cap]",
        "Alpha comes first.",
        NOTE,
        RUNS_INTO,
        "## Later",
        "Beta was second.",
        "Gamma was third.",
    )
    source = project / "manuscript" / "main.md"
    document = built(project)
    first = rewrite(document, tmp_path / "one.docx", swapped("Alpha comes", "Capped at"))
    both = rewrite(first, tmp_path / "two.docx", swapped("Beta was", "Gamma was"))
    returned = edit_docx(both, tmp_path / "back.docx", {"Alpha comes first.": "Alpha came first."})

    assert main(["import", str(returned), str(project), "--apply"]) == 1
    text = source.read_text(encoding="utf-8")
    assert f"Alpha came first.\n\n{NOTE}\n\n{RUNS_INTO}" in text
    assert "## Later\n\nGamma was third.\n\nBeta was second." in text
    assert "without its identifier" in capsys.readouterr().out


# --------------------------------------- an identifier left on a heading, caption or entry
#
# Deleted without Track Changes, a paragraph leaves its identifier - an empty bookmark - on
# the paragraph after it (Word 365 over COM, 2026-09-25). After the last paragraph of a
# section that is the heading, after the paragraph above a table its caption, after the last
# paragraph of all the first entry of the reference list. Headings were recognised by their
# text alone, so one retitled in the same round read as the paragraph's new wording.

#: Style ids as a Japanese Word saves them: the names stay English, the ids do not.
_LOCALISED = {"Heading1": "1", "BodyText": "a0", "Caption": "ac", "Bibliography": "a9"}


def _localised(document: Path, target: Path, change) -> Path:
    """`rewrite`, with the style ids renamed as a localised Word renames them on saving: the
    id and every reference to it, never the style's name."""

    def ids(xml: str, elements: tuple[str, ...]) -> str:
        for was, now in _LOCALISED.items():
            xml = xml.replace(f'w:styleId="{was}"', f'w:styleId="{now}"')
            for element in elements:
                xml = xml.replace(f'<w:{element} w:val="{was}"', f'<w:{element} w:val="{now}"')
        return xml

    with zipfile.ZipFile(document) as zin, zipfile.ZipFile(
        target, "w", zipfile.ZIP_DEFLATED
    ) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "word/document.xml":
                data = ids(change(data.decode("utf-8")), ("pStyle",)).encode("utf-8")
            elif item.filename == "word/styles.xml":
                data = ids(data.decode("utf-8"), ("basedOn", "next", "link")).encode("utf-8")
            zout.writestr(item, data)
    return target


@needs_pandoc
@pytest.mark.parametrize("ids", ["as-built", "localised"])
@pytest.mark.parametrize(
    "where",
    [
        ("heading", ">Methods</w:t>", ">Study design</w:t>", "This analysis asks"),
        ("caption", "Reports by drug group.", "Reports of each drug group.", "The database"),
        ("reference", "Hepatic Injury in a", "Liver Injury in a", "None declared."),
    ],
    ids=lambda where: where[0],
)
def test_an_identifier_left_on_an_edited_heading_is_not_merged_as_its_text(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], ids: str, where: tuple
) -> None:
    """The paragraph before a heading, a caption or the reference list deleted without Track
    Changes, and that heading retitled, that caption or that entry edited in the same round.
    The paragraph merged as "Study design", bindings intact, or was refused with advice to
    change the analysis. It was deleted, and is reported so. Read by the style's name, since a
    localised Word saves Heading1 as "1"."""
    from manuscript_guard.cli import main

    _kind, was, now, deleted = where
    document = built(project)
    source = project / "manuscript" / "main.md"
    before = source.read_text(encoding="utf-8")

    def edit(xml: str) -> str:
        # By its words, not its place among the tagged paragraphs, which changes whenever
        # the rules for what carries an identifier do.
        (paragraph,) = [p for p in tagged_xml(xml) if f">{deleted}" in p]
        xml = _word_delete(xml, paragraph)
        assert was in xml
        return xml.replace(was, now, 1)

    target = tmp_path / "retitled.docx"
    returned = _localised(document, target, edit) if ids == "localised" else rewrite(
        document, target, edit
    )
    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    out = capsys.readouterr().out
    assert "merging" not in out and "comes from" not in out, out
    assert f"deleted in Word, left in place here: {deleted}" in out, out
    assert source.read_text(encoding="utf-8") == before


@needs_pandoc
@pytest.mark.parametrize("ids", ["as-built", "localised"])
@pytest.mark.parametrize("where", ["heading", "caption"])
def test_a_heading_an_identifier_slid_onto_is_not_read_as_joined_away(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], ids: str, where: str
) -> None:
    """Two paragraphs deleted in a row without Track Changes: the first leaves its identifier
    on a heading that still reads as it was sent, the second on the heading or caption after
    it, which is then edited to take in the first heading's words - "Funding and competing
    interests". Whether a heading was joined into the second paragraph was read from the
    headings missing before any identifier was taken off, so the first heading, carrying the
    first paragraph's identifier, counted as gone, and the edit merged into the second
    paragraph's slot. It is reported deleted."""
    from manuscript_guard.cli import main

    source = project / "manuscript" / "main.md"
    if where == "caption":
        source.write_text(
            source.read_text(encoding="utf-8").replace(
                "{{table.baseline}}",
                "## Baseline characteristics\n\nTable 2 gives the reports by drug group.\n\n"
                "{{table.baseline}}",
                1,
            ),
            encoding="utf-8",
        )
        first, second = "The database contained", "Table 2 gives the reports by drug group."
        # The caption as the build prints it, after the table's number.
        was, now = ">Table 1. Reports by drug group.", ">Table 1. Baseline characteristics."
    else:
        first, second = "The synthetic dataset", "This work received no funding."
        was, now = ">Competing interests</w:t>", ">Funding and competing interests</w:t>"
    document = built(project)
    before = source.read_text(encoding="utf-8")

    def edit(xml: str) -> str:
        for opening in (first, second):
            (paragraph,) = [p for p in tagged_xml(xml) if f">{opening}" in p]
            xml = _word_delete(xml, paragraph)
        assert was in xml
        return xml.replace(was, now, 1)

    target = tmp_path / "slid-twice.docx"
    reader = _localised if ids == "localised" else rewrite
    returned = reader(document, target, edit)
    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    out = capsys.readouterr().out
    assert source.read_text(encoding="utf-8") == before, out
    assert f"deleted in Word, left in place here: {second}" in out, out


@needs_pandoc
def test_a_paragraph_restyled_as_a_heading_is_not_reported_deleted(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """An identifier on a heading has no place only when the heading is not its own
    paragraph: one restyled as a heading in Word, its words unchanged, is still that
    paragraph, and reporting it deleted would invite deleting it."""
    from manuscript_guard.cli import main

    document = built(project)
    source = project / "manuscript" / "main.md"
    before = source.read_text(encoding="utf-8")

    def edit(xml: str) -> str:
        paragraph = tagged_xml(xml)[2]
        restyled = re.sub(r'<w:pStyle w:val="[^"]+" />', '<w:pStyle w:val="Heading2" />', paragraph)
        assert restyled != paragraph
        return xml.replace(paragraph, restyled, 1)

    returned = rewrite(document, tmp_path / "restyled.docx", edit)
    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 0
    assert "deleted in Word" not in capsys.readouterr().out
    assert source.read_text(encoding="utf-8") == before


def _styled_docx(target: Path, styles: str, paragraphs: list[tuple[str, str, str]]) -> Path:
    """A minimal document: `styles` as word/styles.xml, and one paragraph per (style id,
    identifier, text), with the style applied directly when the id starts with "outline:"."""
    w = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    body = ""
    for index, (style, name, text) in enumerate(paragraphs):
        if style.startswith("outline:"):
            props = f'<w:pPr><w:outlineLvl w:val="{style.split(":")[1]}"/></w:pPr>'
        else:
            props = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
        mark = (
            f'<w:bookmarkStart w:id="{index}" w:name="{name}"/><w:bookmarkEnd w:id="{index}"/>'
            if name
            else ""
        )
        body += f"<w:p>{props}{mark}<w:r><w:t>{text}</w:t></w:r></w:p>"
    document = f"<w:document {w}><w:body>{body}</w:body></w:document>"
    with zipfile.ZipFile(target, "w") as archive:
        archive.writestr("word/document.xml", document)
        if styles:
            archive.writestr("word/styles.xml", f"<w:styles {w}>{styles}</w:styles>")
    return target


def _paragraph_style(style_id: str, name: str, based: str = "", outline: str = "") -> str:
    parts = f'<w:name w:val="{name}"/>'
    parts += f'<w:basedOn w:val="{based}"/>' if based else ""
    parts += f'<w:pPr><w:outlineLvl w:val="{outline}"/></w:pPr>' if outline else ""
    return f'<w:style w:type="paragraph" w:styleId="{style_id}">{parts}</w:style>'


def test_a_paragraphs_role_is_read_from_its_style_name_not_its_id(tmp_path: Path) -> None:
    """Heading by outline level, inherited through `basedOn`, and a table-of-contents heading
    - built on heading 1, with its outline level set back to body text - is not one. Caption
    by name, in either case, and through `basedOn`. The ids are whatever the Word that saved
    it chose."""
    from manuscript_guard.docxtext import blocks as read

    styles = "".join(
        [
            _paragraph_style("a", "Normal"),
            _paragraph_style("1", "heading 1", "a", "0"),
            _paragraph_style("custom", "My Section", "1"),
            _paragraph_style("af0", "TOC Heading", "1", "9"),
            _paragraph_style("ac", "caption", "a"),
            _paragraph_style("TableCaption", "Table Caption", "ac"),
            _paragraph_style("a9", "Bibliography", "a"),
            _paragraph_style("a0", "Body Text", "a"),
        ]
    )
    document = _styled_docx(
        tmp_path / "styled.docx",
        styles,
        [
            ("1", "mg-p-x-1", "Heading one"),
            ("custom", "mg-p-x-2", "Custom heading"),
            ("af0", "mg-p-x-3", "Contents"),
            ("TableCaption", "mg-p-x-4", "A table caption"),
            ("a9", "mg-p-x-5", "An entry"),
            ("a0", "mg-p-x-6", "Body text"),
            ("outline:1", "mg-p-x-7", "Direct outline"),
            ("unknown", "mg-p-x-8", "No such style"),
        ],
    )
    roles = [block.role for block in read(document)]
    assert roles == ["heading", "heading", "", "caption", "reference", "", "heading", ""]
    bare = _styled_docx(tmp_path / "bare.docx", "", [("Heading1", "mg-p-x-1", "Heading")])
    assert [block.role for block in read(bare)] == [""]


def _raw_docx(target: Path, body: str, styles: str = "", numbering: str = "") -> Path:
    """A minimal document with `body` as its body's XML, `styles` as word/styles.xml and
    `numbering` as word/numbering.xml."""
    w = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    document = f"<w:document {w}><w:body>{body}</w:body></w:document>"
    with zipfile.ZipFile(target, "w") as archive:
        archive.writestr("word/document.xml", document)
        if styles:
            archive.writestr("word/styles.xml", f"<w:styles {w}>{styles}</w:styles>")
        if numbering:
            archive.writestr("word/numbering.xml", f"<w:numbering {w}>{numbering}</w:numbering>")
    return target


def test_a_list_item_and_a_quotation_are_read_as_such(tmp_path: Path) -> None:
    """Pandoc numbers each list item itself, in the body text's style, and styles a block
    quotation "Block Text". A style can number its paragraphs too, and a numbering of 0 is
    none. The build gives neither an identifier, so one found on them slid there
    (`merge._off_headings`)."""
    from manuscript_guard.docxtext import blocks as read

    numbered = '<w:numPr><w:ilvl w:val="0"/><w:numId w:val="{}"/></w:numPr>'
    styles = "".join(
        [
            _paragraph_style("Compact", "Compact"),
            _paragraph_style("BlockText", "Block Text"),
            _paragraph_style("Quoted", "My quotation", "BlockText"),
            '<w:style w:type="paragraph" w:styleId="Bullet"><w:name w:val="List Bullet"/>'
            f"<w:pPr>{numbered.format(3)}</w:pPr></w:style>",
        ]
    )
    paragraphs = [
        ('<w:pStyle w:val="Compact"/>' + numbered.format(1), "An item"),
        ('<w:pStyle w:val="BlockText"/>', "A quotation"),
        ('<w:pStyle w:val="Quoted"/>', "Another"),
        ('<w:pStyle w:val="Bullet"/>', "A styled item"),
        ('<w:pStyle w:val="Bullet"/>' + numbered.format(0), "Its numbering taken off"),
        ('<w:pStyle w:val="Compact"/>', "Plain"),
    ]
    body = "".join(
        f"<w:p><w:pPr>{props}</w:pPr><w:r><w:t>{text}</w:t></w:r></w:p>"
        for props, text in paragraphs
    )
    document = _raw_docx(tmp_path / "lists.docx", body, styles)
    assert [block.role for block in read(document)] == ["list", "quote", "quote", "list", "", ""]


def _numbered_docx(target: Path, ids: dict[str, str]) -> Path:
    """One paragraph of each kind pandoc builds, under the style and numbering ids in `ids`:
    pandoc's own, or the ones a Word saving in another language gave them."""
    styles = "".join(
        [
            '<w:style w:type="paragraph" w:default="1" w:styleId="{normal}">'
            '<w:name w:val="Normal"/></w:style>'.format(**ids),
            _paragraph_style(ids["body"], "Body Text", ids["normal"]),
            _paragraph_style("FirstParagraph", "First Paragraph", ids["body"]),
            _paragraph_style("Compact", "Compact", ids["body"]),
            _paragraph_style("DefinitionTerm", "Definition Term", ids["normal"]),
        ]
    )

    def abstract(ident: str, form: str, text: str) -> str:
        level = f'<w:lvl w:ilvl="0"><w:numFmt w:val="{form}"/><w:lvlText w:val="{text}"/></w:lvl>'
        return f'<w:abstractNum w:abstractNumId="{ident}">{level}</w:abstractNum>'

    def num(ident: str, of: str) -> str:
        return f'<w:num w:numId="{ident}"><w:abstractNumId w:val="{of}"/></w:num>'

    numbering = (
        abstract("90", "bullet", " ")
        + abstract("91", "bullet", "\N{BULLET}")
        + abstract("92", "decimal", "%1.")
        + num(ids["further"], "90")
        + num(ids["bullet"], "91")
        + num(ids["decimal"], "92")
    )

    def numbered(ident: str) -> str:
        return f'<w:numPr><w:ilvl w:val="0"/><w:numId w:val="{ident}"/></w:numPr>'

    paragraphs = [
        '<w:pStyle w:val="FirstParagraph"/>',
        f'<w:pStyle w:val="{ids["body"]}"/>',
        numbered(ids["bullet"]),
        numbered(ids["further"]),
        '<w:pStyle w:val="Compact"/>' + numbered(ids["decimal"]),
        '<w:pStyle w:val="DefinitionTerm"/>',
        f'<w:pStyle w:val="{ids["normal"]}"/>',
        numbered("0"),
        numbered("77"),
    ]
    body = "".join(
        f"<w:p><w:pPr>{props}</w:pPr><w:r><w:t>Text {at}.</w:t></w:r></w:p>"
        for at, props in enumerate(paragraphs)
    )
    return _raw_docx(target, body, styles, numbering)


def test_a_paragraph_is_known_by_its_styles_name_and_what_its_numbering_draws(
    tmp_path: Path,
) -> None:
    """Word 16 renames style ids and renumbers lists when it saves: pandoc's `BodyText` came
    back as `a0`, and its numberings 1000 and 1001 as 1 and 2. What stays is each style's
    name and what each numbering draws. Pandoc numbers a list item's further paragraph with
    a marker of one space, and an item with a bullet or a number: only the item is a list
    item. First Paragraph and Body Text are one kind, pandoc picking between them by what
    stands before the paragraph; a numbering of 0 is none, and one that cannot be read is
    taken to draw a marker."""
    from manuscript_guard.docxtext import blocks as read

    pandoc = {"normal": "Normal", "body": "BodyText"}
    pandoc |= {"further": "1000", "bullet": "1001", "decimal": "1002"}
    word = {"normal": "a", "body": "a0", "further": "1", "bullet": "2", "decimal": "3"}
    expected = [
        ("body text", ""),
        ("body text", ""),
        ("+item", "list"),
        ("+blank", ""),
        ("compact+item", "list"),
        ("definition term", ""),
        ("", ""),
        ("", ""),
        ("+item", "list"),
    ]
    for name, ids in (("pandoc", pandoc), ("word", word)):
        document = _numbered_docx(tmp_path / f"{name}.docx", ids)
        assert [(block.style, block.role) for block in read(document)] == expected, name


def test_each_identifier_is_read_with_the_text_it_holds(tmp_path: Path) -> None:
    """Word 16 puts the bookmark of a paragraph deleted with Track Changes off in front of
    the next paragraph's own, keeps a joined paragraph's where its text began, and leaves a
    cut one on the line it emptied, which can be joined onto the end of another; a tracked
    join folds two paragraphs into one. Each identifier holds the text from its bookmark to
    the next one's. Where a bookmark's place is not known, nothing is said of it."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.docxtext import blocks as read
    from manuscript_guard.merge import _held

    def mark(name: str) -> str:
        start = f'<w:bookmarkStart w:id="{name}" w:name="mg-p-x-{name}"/>'
        return f'{start}<w:bookmarkEnd w:id="{name}"/>'

    def run(text: str) -> str:
        return f'<w:r><w:t xml:space="preserve">{text}</w:t></w:r>'

    deleted = '<w:pPr><w:rPr><w:del w:id="9" w:author="A"/></w:rPr></w:pPr>'
    body = "".join(
        [
            f"<w:p>{mark('1')}{mark('2')}{run('Kept text.')}</w:p>",
            f"<w:p>{mark('3')}{run('First half.')}{run(' ')}{mark('4')}{run('Second half.')}</w:p>",
            f"<w:p>{deleted}{mark('5')}{run('Joined one.')}</w:p>",
            f"<w:p>{mark('6')}{run('Joined two.')}</w:p>",
            f"<w:p>{mark('7')}{run('Text before.')}{mark('8')}</w:p>",
        ]
    )
    held = [
        {name.removeprefix("mg-p-x-"): text for name, text in _held(block).items()}
        for block in read(_raw_docx(tmp_path / "held.docx", body))
    ]
    assert held == [
        {"1": "", "2": "Kept text."},
        {"3": "First half.", "4": " Second half."},
        {"5": "Joined one. ", "6": "Joined two."},
        {"7": "Text before.", "8": ""},
    ]
    assert _held(Block(("a", "b"), "Text.")) == {"a": None, "b": None}


@needs_pandoc
def test_a_rewording_into_a_definitions_shape_is_escaped_and_kept(
    project: Path, tmp_path: Path
) -> None:
    """The other way a paragraph could take a definition's shape is typed in Word, and that
    one never lost anything: the merge escapes the bracket, so the paragraph prints as it was
    typed and keeps its identifier. Kept here beside the move, which has no such escape."""
    from manuscript_guard.cli import main

    with_paragraphs(project, "The registry is at https://example.org/xyz for anyone.")
    edit = {"The registry is at https://example.org/xyz for anyone.": SHAPED}
    returned = edit_docx(built(project), tmp_path / "back.docx", edit)

    assert main(["import", str(returned), str(project), "--apply"]) == 0
    assert f"\n\n\\{SHAPED}\n\n" in (project / "manuscript" / "main.md").read_text(encoding="utf-8")
    assert "example.org/xyz" in _docx_part(built(project), "word/document.xml")


def test_word_text_reads_an_emoji_word_writes_as_a_choice(tmp_path: Path) -> None:
    """Word can write an emoji it inserts as `w16se:symEx` in an AlternateContent choice, with
    the character only in the fallback, which is not read: a fallback repeats its choice, so
    read, it would give the emoji twice. Read as nothing, it ran "12" and "34" together."""
    from manuscript_guard.docxtext import blocks

    main = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    xml = (
        f'<w:document xmlns:w="{main}"><w:body><w:p>'
        '<w:bookmarkStart w:id="0" w:name="mg-p-x-0"/>'
        f"<w:r><w:t>Scored 12</w:t></w:r>{word_emoji()}<w:r><w:t>34 today</w:t></w:r>"
        "</w:p></w:body></w:document>"
    )
    document = tmp_path / "a.docx"
    with zipfile.ZipFile(document, "w") as archive:
        archive.writestr("word/document.xml", xml)
    assert [b.text for b in blocks(document)] == [f"Scored 12{EMOJI}34 today"]


def test_a_move_the_next_build_would_lose_is_held_where_it_was(tmp_path: Path) -> None:
    """The plan itself, without pandoc: no move in the section is applied, the move made -
    the note's, by the order diff - is named with the note it would strand, none is listed
    as moved, and applying the plan writes nothing."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import apply_plan, plan_import

    source = tmp_path / "main.md"
    text = f"Alpha.\n\n{NOTE}\n\n{RUNS_INTO}\n"
    source.write_text(text, encoding="utf-8")
    known = {"a": (source, "Alpha.", 0), "n": (source, NOTE, text.index(NOTE))}
    sent = [Block((name,), known[name][1]) for name in known]

    plan = plan_import(known, sent, [sent[1], sent[0]])
    assert plan.held == {"a", "n"}
    assert dict(plan.held_back) == {"n": "n"}
    assert not plan.moved and not plan.refused
    apply_plan(known, plan)
    assert source.read_text(encoding="utf-8") == text


def test_a_move_that_pushes_a_note_across_a_definition_is_held(tmp_path: Path) -> None:
    """The plan, without pandoc. The section's first paragraph, moved below the note, pushes
    the note, which nobody moved, up across `[reg]: ...` into a place over the definition,
    where the next build would read a note. The section is held; the move named is the one
    made, with the note it would strand; applying the plan writes nothing."""
    from manuscript_guard.merge import apply_plan

    text = f"Doses were capped.[^cap]\n\nAaa first.\n\n[reg]: {REGISTRY}\n\n{NOTE}\n\n{RUNS_INTO}\n"
    source, known, plan = _plan_of(
        tmp_path, text, lambda by: [by["Aaa"], by["[^cap]:"], by["Doses"]]
    )
    assert plan.held == {"Doses", "Aaa", "[^cap]:"}
    assert dict(plan.held_back) == {"Doses": "[^cap]:"}
    assert not plan.moved and not plan.refused
    apply_plan(known, plan)
    assert source.read_text(encoding="utf-8") == text


def test_a_write_that_would_cost_another_paragraph_its_identifier_is_held(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A write can cost a paragraph beside it its identifier - a comment or a fence opened in
    one block runs on into the next - and which write did it cannot be told, so every
    rewording in that file is refused. Simulated: the next build is made to lose `Gamma.`
    once `Alpha.` is reworded."""
    from manuscript_guard import merge
    from manuscript_guard.docxtext import Block

    source = tmp_path / "main.md"
    text = "Alpha.\n\nGamma.\n"
    source.write_text(text, encoding="utf-8")
    known = {"a": (source, "Alpha.", 0), "g": (source, "Gamma.", 8)}
    sent = [Block((name,), known[name][1]) for name in known]
    marked = merge.marked_blocks

    def losing_gamma(raw: str) -> list:
        return [block for block in marked(raw) if "Alpha now." not in raw or block[1] != "Gamma."]

    monkeypatch.setattr(merge, "marked_blocks", losing_gamma)
    plan = merge.plan_import(known, sent, [Block(("a",), "Alpha now."), sent[1]])
    assert not plan.merged
    assert "another paragraph" in plan.refused[0].why[0]
    merge.apply_plan(known, plan)
    assert source.read_text(encoding="utf-8") == text


def _plan_of(tmp_path: Path, text: str, back) -> tuple:
    """A source of paragraphs named by their first word, and the plan for what came back:
    `back` maps those names to the returned blocks, in their returned order."""
    from manuscript_guard import merge
    from manuscript_guard.docxtext import Block
    from manuscript_guard.roundtrip import marked_blocks

    source = tmp_path / "main.md"
    source.write_text(text, encoding="utf-8")
    known = {body.split()[0]: (source, body, start) for _i, body, start in marked_blocks(text)}
    sent = [Block((name,), known[name][1]) for name in known]
    return source, known, merge.plan_import(known, sent, back({b.names[0]: b for b in sent}))


def test_a_rewording_that_strands_a_paragraph_once_its_section_is_held_is_refused(
    tmp_path: Path,
) -> None:
    """Review round two, HIGH: held, a section's moves go back, and a rewording there lands
    in place, where it can do what it did not do where it was moved. Beta, reworded with a
    `-->` and moved above Alpha, closed nothing there; held back under Alpha, it closed
    Alpha's `<!--`, and pandoc read the two as one comment. The check looked at no held
    paragraph again, so the rewording was merged, and the next build lost Beta."""
    from manuscript_guard import merge
    from manuscript_guard.docxtext import Block

    text = f"Alpha opens <!-- here.\n\nBeta plain.\n\nGamma plain.\n\n{NOTE}\n\n{RUNS_INTO}\n"
    source, known, plan = _plan_of(
        tmp_path,
        text,
        lambda by: [Block(("Beta",), "Beta --> plain."), by["Alpha"], by["[^cap]:"], by["Gamma"]],
    )
    assert "Beta" not in plan.merged
    refusal = next(r for r in plan.refused if r.name == "Beta")
    assert refusal.text == "Beta --> plain."
    assert not merge._unidentified(known, plan)
    merge.apply_plan(known, plan)
    assert source.read_text(encoding="utf-8") == text


def test_a_rewording_that_hides_moved_paragraphs_does_not_hold_the_moves(
    tmp_path: Path,
) -> None:
    """Review round two, MEDIUM: Rho's `-->` closed the `<!--` above Alpha and Beta, so the
    two came out without their identifiers, swapped or not. Every lost paragraph was acted
    on in one round: the rewording was refused and the swap held back too, blamed on a
    definition or a heading. A rewording is refused first now, and the plan checked again."""
    from manuscript_guard import merge
    from manuscript_guard.docxtext import Block

    text = "Opens <!-- here.\n\nAlpha plain.\n\nBeta plain.\n\n## Heading\n\nRho plain.\n"
    source, known, plan = _plan_of(
        tmp_path,
        text,
        lambda by: [by["Opens"], by["Beta"], by["Alpha"], Block(("Rho",), "Rho --> plain.")],
    )
    assert "Rho" in {refusal.name for refusal in plan.refused}
    assert not plan.held and not plan.held_back
    assert {entry[0] for entry in plan.moved} & {"Alpha", "Beta"}
    merge.apply_plan(known, plan)
    assert source.read_text(encoding="utf-8") == text.replace(
        "Alpha plain.\n\nBeta plain.", "Beta plain.\n\nAlpha plain."
    )


def test_a_held_section_names_the_moves_made_not_every_paragraph_they_shift(
    tmp_path: Path,
) -> None:
    """Review round two, LOW: one paragraph moved from the top of a section to below a note
    shifts every paragraph between, and each was named as moved - nine for one move."""
    paragraphs = [f"P{number} was written here." for number in range(8)]
    text = "\n\n".join([*paragraphs, NOTE, RUNS_INTO]) + "\n"
    _source, _known, plan = _plan_of(
        tmp_path,
        text,
        lambda by: [block for name, block in by.items() if name != "P0"] + [by["P0"]],
    )
    assert [name for name, _left in plan.held_back] == ["P0"]


# ------------------------------------ end to end: a paragraph cut down to its number stays named


@needs_pandoc
def test_a_paragraph_cut_down_to_its_number_can_be_edited_again(
    project: Path, tmp_path: Path
) -> None:
    """End to end, the way the review found it. A co-author deleted everything but the number;
    it merged as `{{results.ror.point}}` alone and `check` passed. The next build gave that
    paragraph no identifier, so when it was edited again in Word, import skipped the edit and
    said "nothing came back"."""
    from manuscript_guard.cli import main
    from manuscript_guard.contracts import load_project
    from manuscript_guard.roundtrip import tagged_paragraphs

    with_paragraphs(project, "The final ratio was {{results.ror.point}} overall.")
    cut = edit_docx(
        built(project), tmp_path / "cut.docx", {"The final ratio was 3.84 overall.": "3.84"}
    )
    assert main(["import", str(cut), str(project), "--apply"]) == 0
    source = project / "manuscript" / "main.md"
    assert "\n\n{{results.ror.point}}\n\n" in source.read_text(encoding="utf-8")

    named = [
        name
        for name, (_path, text, _start) in tagged_paragraphs(load_project(project)[0]).items()
        if text == "{{results.ror.point}}"
    ]
    assert named, "the paragraph has an identifier for its next edit to come back by"

    def reworded(xml: str) -> str:
        (paragraph,) = [p for p in tagged_xml(xml) if f'"{named[0]}"' in p]
        return xml.replace(paragraph, paragraph.replace(">3.84<", ">About 3.84.<"), 1)

    again = rewrite(built(project), tmp_path / "again.docx", reworded)
    assert main(["import", str(again), str(project), "--apply"]) == 0
    assert "\n\nAbout {{results.ror.point}}.\n\n" in source.read_text(encoding="utf-8")


# ------------------------------------------- what import writes, the next build must name


#: Openings a co-author can type that pandoc reads as a list, a line block, a definition or a
#: caption when they open a paragraph - and that `tag` therefore leaves without an identifier.
WRITTEN_OPENINGS = [
    pytest.param("B) the ratio was 3.84 overall.", id="capital-and-parenthesis"),
    pytest.param("(B) the ratio was 3.84 overall.", id="capital-in-parentheses"),
    pytest.param("IV. the ratio was 3.84 overall.", id="capital-roman"),
    pytest.param("A.  the ratio was 3.84 overall.", id="capital-full-stop-two-spaces"),
    pytest.param("| The ratio was 3.84 overall.", id="bar"),
    pytest.param(": the ratio was 3.84 overall.", id="colon"),
    pytest.param(":the ratio was 3.84 overall.", id="colon-without-a-space"),
    pytest.param("Table: the ratio was 3.84 overall.", id="table-colon"),
    pytest.param("iv) the ratio was 3.84 overall.", id="small-roman"),
    pytest.param("--- the ratio was 3.84 overall.", id="dashes"),
    pytest.param("The ratio } was 3.84 overall.", id="close-brace"),
]

#: What a paragraph without a binding can be cut down to in Word: as typed, each is a list, a
#: rule or a definition, or a paragraph `tag` skips.
CUT_DOWN = [
    pytest.param("-", id="dash"),
    pytest.param("+", id="plus"),
    pytest.param("---", id="rule"),
    pytest.param("===", id="equals"),
    pytest.param("--", id="two-dashes"),
    pytest.param("-- |", id="dashes-and-bar"),
    pytest.param("-:::", id="dash-and-colons"),
    pytest.param(":", id="colon"),
]


def _merged(returned: str) -> str | None:
    """What the merge writes for `returned`: into the binding's paragraph if it keeps the
    value, into a paragraph without one if not."""
    if "3.84" in returned:
        return realign(
            "The final ratio was {{results.ror.point}} overall.",
            "The final ratio was 3.84 overall.",
            returned,
        )
    return realign("Costs were low.", "Costs were low.", returned)


@pytest.mark.parametrize("returned", WRITTEN_OPENINGS)
def test_a_rewording_merges_as_a_paragraph_the_next_build_names(returned: str) -> None:
    """The writer escaped only some of what the tagger skips. `B) the ratio was...` merged,
    pandoc read it as a list at the next build, `tag` gave it no identifier, and the
    paragraph's next edit in Word was dropped with nothing reported."""
    from manuscript_guard.roundtrip import tag

    merged = _merged(returned)
    assert merged is not None
    assert tag(merged, "main.md").startswith("[]{#mg-p-"), merged


@pytest.mark.parametrize("returned", WRITTEN_OPENINGS + CUT_DOWN)
def test_a_plain_paragraph_retyped_merges_as_one_the_next_build_names(returned: str) -> None:
    """The same for a paragraph without a binding, which Word's text replaces whole."""
    from manuscript_guard.roundtrip import tag

    merged = realign("Costs were low.", "Costs were low.", returned.replace("3.84", "low"))
    assert merged is not None
    assert tag(merged, "main.md").startswith("[]{#mg-p-"), merged


def test_an_initial_that_opens_no_list_is_not_escaped() -> None:
    """Pandoc wants two spaces after a single capital and a full stop before it starts a
    list, so "E. coli" is a sentence. Escaping it anyway would put a backslash into every
    species name a co-author types."""
    assert _merged("E. coli gave 3.84 overall.") == "E. coli gave {{results.ror.point}} overall."


@pytest.mark.parametrize(
    ("source", "rendered", "returned"),
    [
        pytest.param(
            "Set {x, {{results.ror.point}}, y} was used.",
            "Set {x, 3.84, y} was used.",
            "Set {x, 3.84, y} was chosen.",
            id="close-brace-edited",
        ),
        pytest.param(
            "Set {x, {{results.ror.point}}, y} was used.",
            "Set {x, 3.84, y} was used.",
            "Sets {x, 3.84, y} was used.",
            id="open-brace-edited",
        ),
        pytest.param(
            "Set {x, {{results.ror.point}}, y} was used.",
            "Set {x, 3.84, y} was used.",
            "Set {x, 3.84, { y} was used.",
            id="brace-typed-beside",
        ),
        pytest.param(
            "Open with `{` then {{results.ror.point}} and close with `}` later.",
            "Open with { then 3.84 and close with } later.",
            "Open with { then 3.84 and close with } later, again.",
            id="braces-in-code",
        ),
        # Each merged, with a brace written bare, into what pandoc reads as attributes.
        pytest.param(
            "Set {x {{results.lab}} y} was used.",
            "Set {x [pooled] y} was used.",
            "Set {x [pooled]{.x} y} was used.",
            id="attributes-after-a-value",
        ),
        pytest.param(
            "See [Table [2] set {a, {{results.a}}, b} was used.",
            "See [Table [2] set {a, 3.84, b} was used.",
            "See [Table [2] set {a, 3.84, b}]{.c} was used.",
            id="span-over-nested-brackets",
        ),
        pytest.param(
            "See [a [b] c]{k={{results.a}} y} end.",
            "See [a [b] c]{k=3.84 y} end.",
            "See [a [b] c]{k=3.84} end.",
            id="kept-brace-after-a-bracket",
        ),
        pytest.param(
            "See [x](http://e.org){k={{results.a}} y} end.",
            "See x{k=3.84 y} end.",
            "See x{k=3.84} end.",
            id="kept-brace-after-a-link",
        ),
        pytest.param(
            "See <http://e.org>{k={{results.a}} y} end.",
            "See http://e.org{k=3.84 y} end.",
            "See http://e.org{k=3.84} end.",
            id="kept-brace-after-an-autolink",
        ),
        pytest.param(
            "See {{results.lab}}{k={{results.a}} y} end.",
            "See [pooled]{k=3.84 y} end.",
            "See [pooled]{k=3.84} end.",
            id="kept-brace-after-a-value",
        ),
    ],
)
def test_a_brace_pair_split_across_a_value_is_refused(
    source: str, rendered: str, returned: str
) -> None:
    """A brace kept from the source and its partner written from Word, escaped, no longer
    pair: merged, the paragraph would build with no identifier, and it is refused.

    #90 tried writing Word's half bare again, as `main` wrote a `}` before #72, which the
    round-3 review of #72 counted as 212 rewordings in 4,174. Each of three review rounds
    found a shape where the bare brace completed what pandoc reads as attributes - after a
    value, after a `]` closing a kept `[`, before a kept `{` after a link - and the
    paragraph printed without its brackets, braces or value while `check` passed. So none is
    written bare, as on `main`, and every such rewording is refused."""
    aligned = align(source, rendered, returned)
    assert aligned.rebuilt is None
    assert aligned.unpaired


@pytest.mark.parametrize(
    "returned",
    [
        pytest.param("Set {x, 3.84, y was chosen.", id="partner-deleted"),
        pytest.param("Set x, 3.84, y} was used.", id="opening-partner-deleted"),
        pytest.param("Set {x, 3.84, y} was chosen.", id="partner-edited"),
    ],
)
def test_a_brace_left_without_its_partner_is_named(returned: str) -> None:
    """The reason used to name only a pair split with one half written from Word; it names
    a deleted partner too, and why the half from Word is not written bare."""
    from manuscript_guard.merge import why

    aligned = align(
        "Set {x, {{results.ror.point}}, y} was used.", "Set {x, 3.84, y} was used.", returned
    )
    assert aligned.rebuilt is None
    assert aligned.unpaired
    reason = why(aligned)[0]
    assert "deleted" in reason
    assert "attributes" in reason


def test_a_brace_pair_kept_whole_still_merges() -> None:
    """Only a pair the merge would split is refused: one kept whole on its own side of the
    value merges as it always did."""
    merged = realign(
        "Note {see the note} gave {{results.ror.point}} here.",
        "Note {see the note} gave 3.84 here.",
        "Note {see the note} gave 3.84 there.",
    )
    assert merged == "Note {see the note} gave {{results.ror.point}} there."


def test_dashes_before_a_value_are_no_rule_and_stay_bare() -> None:
    """The first stretch goes on past the value, so it is no rule, and escaping its first
    dash printed `-–` where pandoc typesets `---` as an em dash."""
    merged = realign(
        "{{results.ror.point}} was the final ratio.",
        "3.84 was the final ratio.",
        "--- 3.84 was the final ratio.",
    )
    assert merged == "--- {{results.ror.point}} was the final ratio."


MU, MINUS, PLUS_MINUS = chr(0x03BC), chr(0x2212), chr(0x00B1)
WORD_MAIN = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def symbol_document(tmp_path: Path, runs: str, styles: str = "", paragraph_style: str = "") -> Path:
    """A one-paragraph document carrying an identifier, with `word/styles.xml` if given."""
    style = f'<w:pPr><w:pStyle w:val="{paragraph_style}"/></w:pPr>' if paragraph_style else ""
    xml = (
        f'<w:document xmlns:w="{WORD_MAIN}"><w:body><w:p>{style}'
        f'<w:bookmarkStart w:id="0" w:name="mg-p-x-0"/>{runs}</w:p></w:body></w:document>'
    )
    document = tmp_path / "a.docx"
    with zipfile.ZipFile(document, "w") as archive:
        archive.writestr("word/document.xml", xml)
        if styles:
            archive.writestr(
                "word/styles.xml", f'<w:styles xmlns:w="{WORD_MAIN}">{styles}</w:styles>'
            )
    return document


def text_run(text: str) -> str:
    return f'<w:r><w:t xml:space="preserve">{text}</w:t></w:r>'


def symbol(code: str, font: str = "Symbol") -> str:
    """What Insert > Symbol writes (verified with Word 16): the font and the code in it."""
    return f'<w:r><w:sym w:font="{font}" w:char="{code}"/></w:r>'


def in_font(text: str, font: str = "Symbol", *, hint: bool = False) -> str:
    """A run in `font`. Word 16 with a Japanese interface adds `w:hint="eastAsia"` to one
    typed there, which sends the private-use characters to the East Asian font instead."""
    hinted = ' w:hint="eastAsia"' if hint else ""
    fonts = f'<w:rFonts w:ascii="{font}" w:hAnsi="{font}"{hinted}/>'
    return f"<w:r><w:rPr>{fonts}</w:rPr><w:t>{text}</w:t></w:r>"


#: A character style whose font is Symbol, and a run using it.
SYMBOL_STYLE = (
    '<w:style w:type="character" w:styleId="Greek"><w:name w:val="Greek"/>'
    '<w:rPr><w:rFonts w:ascii="Symbol" w:hAnsi="Symbol"/></w:rPr></w:style>'
)
STYLED_M = '<w:r><w:rPr><w:rStyle w:val="Greek"/></w:rPr><w:t>m</w:t></w:r>'


@pytest.mark.parametrize(
    ("runs", "expected"),
    [
        (
            text_run("Mean 3.2 ") + symbol("F0B1") + text_run(" 0.4 kg"),
            f"Mean 3.2 {PLUS_MINUS} 0.4 kg",
        ),
        (text_run("5 ") + symbol("F06D") + text_run("g"), f"5 {MU}g"),
        (text_run("CI ") + symbol("F02D") + text_run("0.3"), f"CI {MINUS}0.3"),
        (text_run("5 ") + in_font("m", hint=True) + text_run("g"), f"5 {MU}g"),
        (text_run("5 ") + in_font(chr(0xF06D)) + text_run("g"), f"5 {MU}g"),
        (text_run("in ") + in_font(chr(0xF034) + chr(0xF030)) + text_run(" days"), "in 40 days"),
    ],
    ids=[
        "symbol-plus-minus",
        "symbol-mu",
        "symbol-minus",
        "typed-m",
        "typed-private-use",
        "typed-digits",
    ],
)
def test_word_text_reads_the_symbol_font_as_what_it_draws(
    tmp_path: Path, runs: str, expected: str
) -> None:
    """Insert > Symbol with the Symbol font writes `w:sym`, not text, and text typed in that
    font is in the font's own encoding: an `m` it draws as μ, or the private-use U+F06D. Read
    as nothing, an inserted ± was dropped and the rest of the edit merged without it; read as
    written, "5 μg" was "5 mg"."""
    from manuscript_guard.docxtext import blocks

    [block] = blocks(symbol_document(tmp_path, runs))
    assert block.text == expected
    assert block.unread == ()


@pytest.mark.parametrize(
    ("runs", "styles", "named"),
    [
        (text_run("Done ") + symbol("F04A", "Wingdings"), "", "Wingdings character F04A"),
        (text_run("Done ") + in_font(chr(0xF0FE), "Wingdings"), "", "Wingdings character F0FE"),
        (text_run("A ") + symbol("F0E6") + text_run("b"), "", "Symbol character F0E6"),
        (
            text_run("5 ") + STYLED_M + text_run("g"),
            SYMBOL_STYLE,
            "Symbol font from the style Greek",
        ),
        (
            text_run("5 ") + in_font(chr(0xF06D), hint=True) + text_run("g"),
            "",
            "private-use character F06D",
        ),
        (
            text_run("Done ") + in_font(chr(0xE73E), "Segoe MDL2 Assets"),
            "",
            "private-use character E73E",
        ),
        (text_run("Done ") + in_font("J", "Wingdings"), "", "Wingdings character F04A"),
        (text_run("Done ") + in_font(chr(0xFC), "Webdings"), "", "Webdings character F0FC"),
    ],
    ids=[
        "wingdings-symbol",
        "wingdings-typed",
        "bracket-piece",
        "symbol-style",
        "hinted",
        "icon",
        "wingdings-typed-letter",
        "webdings-typed-latin",
    ],
)
def test_word_text_names_what_it_cannot_read(
    tmp_path: Path, runs: str, styles: str, named: str
) -> None:
    """Wingdings has no text for most of what it draws, a piece of a tall bracket has none,
    and a font set by a style is not read as exactly as one set on the text itself. Each is
    named, so the import can refuse the paragraph rather than merge it without."""
    from manuscript_guard.docxtext import blocks

    [block] = blocks(symbol_document(tmp_path, runs, styles))
    assert block.unread == (named,)


def _style(kind: str, ident: str, font: str = "", based_on: str = "", default: bool = False) -> str:
    """A `w:style` with a font, a `basedOn`, or neither."""
    flag = ' w:default="1"' if default else ""
    based = f'<w:basedOn w:val="{based_on}"/>' if based_on else ""
    fonts = f'<w:rPr><w:rFonts w:ascii="{font}" w:hAnsi="{font}"/></w:rPr>' if font else ""
    return (
        f'<w:style w:type="{kind}"{flag} w:styleId="{ident}"><w:name w:val="{ident}"/>'
        f"{based}{fonts}</w:style>"
    )


def _run(text: str, style: str = "", font: str = "", hint: bool = False) -> str:
    props = f'<w:rStyle w:val="{style}"/>' if style else ""
    if font:
        hinted = ' w:hint="eastAsia"' if hint else ""
        props += f'<w:rFonts w:ascii="{font}" w:hAnsi="{font}"{hinted}/>'
    return f"<w:r><w:rPr>{props}</w:rPr><w:t>{text}</w:t></w:r>"


@pytest.mark.parametrize(
    ("run", "styles", "paragraph_style", "shown"),
    [
        pytest.param(
            _run("m", style="Greek"),
            _style("character", "Greek", "Symbol") + _style("paragraph", "Body", "Times New Roman"),
            "Body",
            MU,
            id="character-style-over-paragraph-style",
        ),
        pytest.param(
            _run("m", style="Roman"),
            _style("character", "Roman", "Times New Roman") + _style("paragraph", "Body", "Symbol"),
            "Body",
            "m",
            id="paragraph-style-under-character-style",
        ),
        pytest.param(
            _run("m", style="Greek", font="Times New Roman"),
            _style("character", "Greek", "Symbol"),
            "",
            "m",
            id="run-over-character-style",
        ),
        pytest.param(
            _run("m", style="Greek2"),
            _style("character", "Greek", "Symbol")
            + _style("character", "Greek2", based_on="Greek"),
            "",
            MU,
            id="based-on",
        ),
        pytest.param(
            _run("m"),
            _style("paragraph", "Normal", "Symbol", default=True),
            "",
            MU,
            id="default-paragraph-style",
        ),
        pytest.param(
            _run("m", style="A"),
            _style("character", "A", based_on="B") + _style("character", "B", based_on="A"),
            "",
            "m",
            id="based-on-cycle",
        ),
        pytest.param(_run(chr(0xD7), font="Symbol"), "", "", chr(0x22C5), id="times-in-symbol"),
        pytest.param(
            _run(chr(0xD7), font="Symbol", hint=True), "", "", chr(0xD7), id="times-hinted"
        ),
    ],
)
def test_word_text_takes_a_runs_font_where_word_takes_it(
    tmp_path: Path, run: str, styles: str, paragraph_style: str, shown: str
) -> None:
    """The rules, each checked against Word 16: the run's own font, else its character
    style, else its paragraph style, else the default paragraph style, following `basedOn`;
    and `w:hint="eastAsia"` draws × with the East Asian font, where the Symbol font draws ⋅
    at the same code. Following no `basedOn`, a μ from a style merged as "5 mg"."""
    from manuscript_guard.docxtext import blocks

    # The "g" names its own font: in a paragraph whose style is Symbol, Word draws it as γ.
    runs = text_run("5 ") + run + _run("g", font="Times New Roman")
    [block] = blocks(symbol_document(tmp_path, runs, styles, paragraph_style))
    assert block.text == f"5 {shown}g"


def test_word_text_takes_a_symbol_font_from_the_font_table(tmp_path: Path) -> None:
    """Word marks a symbol font in the document's font table with `w:charset w:val="02"`,
    as it does Symbol, Wingdings and Webdings (Word 16), and draws text in it as the font's
    own characters; one the reader has no name for is known from there. A space in it is a
    space."""
    from manuscript_guard.docxtext import blocks

    document = symbol_document(tmp_path, text_run("Done ") + in_font("J J", "MyDings"))
    table = (
        f'<w:fonts xmlns:w="{WORD_MAIN}"><w:font w:name="MyDings"><w:charset w:val="02"/>'
        '</w:font><w:font w:name="Times New Roman"><w:charset w:val="00"/></w:font></w:fonts>'
    )
    with zipfile.ZipFile(document, "a") as archive:
        archive.writestr("word/fontTable.xml", table)
    [block] = blocks(document)
    assert block.text == "Done"
    assert block.unread == ("MyDings character F04A",) * 2


@pytest.mark.parametrize(
    ("runs", "shown"),
    [
        pytest.param(in_font("J J", "MyDings"), "J J", id="unknown-symbol-font-no-font-table"),
        pytest.param(
            '<w:r><w:rPr><w:rFonts w:cs="Symbol"/><w:rtl/></w:rPr><w:t>m</w:t></w:r>', "m",
            id="complex-script-font-rtl",
        ),
        pytest.param(
            '<w:r><w:rPr><w:rFonts w:cs="Symbol"/><w:cs/></w:rPr><w:t>m</w:t></w:r>', "m",
            id="complex-script-font-cs",
        ),
        pytest.param(
            '<w:r><w:rPr><w:rFonts w:eastAsia="Symbol" w:hint="eastAsia"/></w:rPr>'
            "<w:t>患</w:t></w:r>",
            "患",
            id="east-asian-symbol-font",
        ),
    ],
)  # fmt: skip
def test_a_font_past_the_run_styles_defaults_and_theme_is_not_considered(
    tmp_path: Path, runs: str, shown: str
) -> None:
    """A known gap (DESIGN.md, Known gaps, "Fonts are resolved as far as the run, its
    styles, the defaults and the theme"): a symbol font the reader does not know by name, in
    a document with no font table, the complex-script font and an East Asian font of Symbol
    drawing CJK text are read as the characters they hold, by the import and by the audit.
    The other side: the same `m` in the Symbol font as the run's own is read as a mu."""
    from manuscript_guard.docxtext import blocks
    from manuscript_guard.text.docx import read_docx

    document = symbol_document(tmp_path, text_run("5 ") + runs)
    [block] = blocks(document)
    assert (block.text, block.unread) == (f"5 {shown}", ())
    assert read_docx(document) == f"\n5 {shown}"
    [block] = blocks(symbol_document(tmp_path, text_run("5 ") + in_font("m")))
    assert block.text == f"5 {MU}"


def test_a_table_style_s_font_is_not_considered(tmp_path: Path) -> None:
    """A known gap (DESIGN.md, Known gaps, "Fonts are resolved as far as the run, its
    styles, the defaults and the theme"): a table style that sets the Symbol font leaves its
    cells' text read as written, where a paragraph style setting it is followed."""
    from manuscript_guard.text.docx import read_docx

    fonts = '<w:rPr><w:rFonts w:ascii="Symbol" w:hAnsi="Symbol"/></w:rPr>'
    styles = (
        f'<w:style w:type="table" w:styleId="Grid"><w:name w:val="Grid"/>{fonts}</w:style>'
        f'<w:style w:type="paragraph" w:styleId="Greek"><w:name w:val="Greek"/>{fonts}</w:style>'
    )
    table = (
        '<w:tbl><w:tblPr><w:tblStyle w:val="Grid"/></w:tblPr><w:tr><w:tc><w:p><w:r>'
        "<w:t>5 m</w:t></w:r></w:p></w:tc></w:tr></w:tbl>"
    )
    document = symbol_document(tmp_path, "</w:p>" + table + "<w:p>" + text_run("after"), styles)
    assert "\n5 m\n" in read_docx(document)
    greek = symbol_document(tmp_path, text_run("5 m"), styles, paragraph_style="Greek")
    assert read_docx(greek) == f"\n5 {MU}"


@pytest.mark.parametrize(
    ("font", "code", "shown", "unread"),
    [
        ("Symbol", "F06D", MU, ()),
        ("Segoe Fluent Icons", "F0041", chr(0xF0041), ("private-use character F0041",)),
    ],
    ids=["symbol", "icon-plane-15"],
)
def test_word_text_reads_a_symbol_extension_in_the_font_it_names(
    tmp_path: Path, font: str, code: str, shown: str, unread: tuple[str, ...]
) -> None:
    """`w16se:symEx` names its font as a run does, and was read as its code whatever the
    font: U+F06D, which the Symbol font draws as μ, merged into the source as it was."""
    from manuscript_guard.docxtext import blocks

    mc = 'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'
    se = 'xmlns:w16se="http://schemas.microsoft.com/office/word/2015/wordml/symex"'
    run = (
        f'<w:r><mc:AlternateContent {mc} {se}><mc:Choice Requires="w16se">'
        f'<w16se:symEx w16se:font="{font}" w16se:char="{code}"/></mc:Choice>'
        "<mc:Fallback><w:t>?</w:t></mc:Fallback></mc:AlternateContent></w:r>"
    )
    [block] = blocks(symbol_document(tmp_path, text_run("5 ") + run + text_run("g")))
    assert block.text == f"5 {shown}g"
    assert block.unread == unread


def test_word_text_reads_every_choice_and_no_fallback_whatever_the_choice_requires(
    tmp_path: Path,
) -> None:
    """A known gap (DESIGN.md, Known gaps, "The audit and the import read every `mc:Choice`
    and no `mc:Fallback`"): text only in a fallback, behind a choice the reader does not know,
    is not read, and a second choice is read as well as the first."""
    from manuscript_guard.docxtext import blocks

    unknown = _behind_a_choice('<w99:mark xmlns:w99="urn:example"/>', "<w:t>funding</w:t>")
    [block] = blocks(symbol_document(tmp_path, text_run("no ") + unknown + text_run(".")))
    assert block.text == "no ."
    two = _behind_a_choice("<w:t>one</w:t>", "<w:t>fallback</w:t>").replace(
        "</mc:Choice>", '</mc:Choice><mc:Choice Requires="w98"><w:t>two</w:t></mc:Choice>'
    )
    [block] = blocks(symbol_document(tmp_path, text_run("a ") + two + text_run(" b")))
    assert block.text == "a onetwo b"


def test_a_new_paragraph_holding_only_a_symbol_is_new_text_beside_its_neighbour(
    tmp_path: Path,
) -> None:
    """A paragraph with no text was skipped as empty, so the rewording beside it merged and
    the check box in it was dropped. The same edit with a check mark typed as text was
    refused as a split."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import plan_import

    _path, known = source_of(tmp_path, {"a": "The task is done."})
    sent = [Block(("a",), "The task is done.")]
    box = Block((), "", unread=("Wingdings character F0FE",))
    plan = plan_import(known, sent, [Block(("a",), "The task is now done."), box])
    assert not plan.merged
    assert [r.name for r in plan.refused] == ["a"]


def test_a_paragraph_replaced_by_a_symbol_is_refused_not_deleted(tmp_path: Path) -> None:
    """Read as empty, it was reported deleted in Word, and deleting it in the .md, as the
    report advised, lost the symbol."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import plan_import

    _path, known = source_of(tmp_path, {"a": "None declared."})
    sent = [Block(("a",), "None declared.")]
    returned = [Block(("a",), "", unread=("Wingdings character F0FC",))]
    plan = plan_import(known, sent, returned)
    assert not plan.gone
    assert [r.name for r in plan.refused] == ["a"]


@pytest.mark.parametrize("where", ["theme", "defaults"])
def test_word_text_names_the_symbol_font_from_the_theme_or_the_defaults(
    tmp_path: Path, where: str
) -> None:
    """A run's font can come from the theme, by `w:asciiTheme`, or from the document's
    defaults, and is followed there as Word follows it."""
    from manuscript_guard.docxtext import blocks

    if where == "theme":
        run = '<w:r><w:rPr><w:rFonts w:asciiTheme="minorHAnsi"/></w:rPr><w:t>m</w:t></w:r>'
        styles = ""
    else:
        run = "<w:r><w:t>m</w:t></w:r>"
        styles = (
            '<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Symbol"/>'
            "</w:rPr></w:rPrDefault></w:docDefaults>"
        )
    document = symbol_document(tmp_path, text_run("5 ") + run, styles)
    if where == "theme":
        theme = (
            '<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
            "<a:themeElements><a:fontScheme><a:majorFont><a:latin typeface=\"Cambria\"/>"
            '</a:majorFont><a:minorFont><a:latin typeface="Symbol"/></a:minorFont>'
            "</a:fontScheme></a:themeElements></a:theme>"
        )
        rels = (
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId9" Target="theme/theme1.xml" Type="http://schemas.'
            'openxmlformats.org/officeDocument/2006/relationships/theme"/></Relationships>'
        )
        with zipfile.ZipFile(document, "a") as archive:
            archive.writestr("word/theme/theme1.xml", theme)
            archive.writestr("word/_rels/document.xml.rels", rels)
    [block] = blocks(document)
    assert block.text == f"5 {MU}"
    origin = "the document's theme" if where == "theme" else "the document's defaults"
    # Named once for each character the font draws: the defaults draw "5 " in it too.
    assert set(block.unread) == {f"Symbol font from {origin}"}


@pytest.mark.parametrize("before", ["The task is done.", "The task is done"])
def test_a_paragraph_holding_something_with_no_text_is_refused(
    tmp_path: Path, before: str
) -> None:
    """Pandoc never writes a symbol-font character, so one that came back was inserted in
    Word. Merged, the rest of the edit landed without it; with nothing else edited, the
    paragraph read as unchanged and the co-author's symbol was dropped without a word."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import plan_import

    _path, known = source_of(tmp_path, {"a": before})
    sent = [Block(("a",), before)]
    returned = [Block(("a",), "The task is done.", unread=("Wingdings character F04A",))]
    plan = plan_import(known, sent, returned)
    assert not plan.merged
    [refusal] = plan.refused
    assert "Wingdings character F04A" in " ".join(refusal.why)


def test_text_whose_symbol_font_a_style_sets_is_refused_as_read(tmp_path: Path) -> None:
    """It is read as the Symbol font draws it, so "no text the source can hold" was wrong
    about it: what is refused is taking a style's font as exact."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import plan_import

    _path, known = source_of(tmp_path, {"a": "The dose was 5 mg daily."})
    sent = [Block(("a",), "The dose was 5 mg daily.")]
    now = f"The dose was 5 {MU}g daily."
    returned = [Block(("a",), now, unread=("Symbol font from the style Greek",))]
    [refusal] = plan_import(known, sent, returned).refused
    why = " ".join(refusal.why)
    assert "set by the style Greek" in why, why
    assert "no text" not in why, why


def test_a_second_private_use_character_of_a_code_already_sent_is_refused(
    tmp_path: Path,
) -> None:
    """Each kind was named once, so a second of a code the paragraph held already matched
    what was sent, and merged into the source as a character the build cannot draw."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import plan_import

    pua = chr(0xF06D)
    _path, known = source_of(tmp_path, {"a": f"The mark {pua} is here."})
    once = ("private-use character F06D",)
    sent = [Block(("a",), f"The mark {pua} is here.", unread=once)]
    returned = [Block(("a",), f"The mark {pua} is here and {pua} there.", unread=once * 2)]
    plan = plan_import(known, sent, returned)
    assert not plan.merged
    [refusal] = plan.refused
    why = " ".join(refusal.why)
    assert "private-use character F06D" in why and "body font" in why, why
    assert "no text" not in why, why


def test_a_private_use_character_moved_in_its_paragraph_merges_as_moved(tmp_path: Path) -> None:
    """A known gap (DESIGN.md, Known gaps, "Fonts are resolved as far as the run, its
    styles, the defaults and the theme"): a private-use character is counted, not placed, so
    one deleted and another of the same code typed elsewhere in the paragraph is no change of
    count, and merges as the character moved; one more of it is refused (the test above)."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import plan_import

    pua = chr(0xF06D)
    was = f"The mark {pua} is here and there."
    _path, known = source_of(tmp_path, {"a": was})
    once = ("private-use character F06D",)
    sent = [Block(("a",), was, unread=once)]
    returned = [Block(("a",), f"The mark is here and {pua} there.", unread=once)]
    plan = plan_import(known, sent, returned)
    assert not plan.refused
    assert plan.merged == {"a": f"The mark is here and {pua} there."}


def test_what_the_sent_document_could_not_read_either_is_no_edit(tmp_path: Path) -> None:
    """A reference document can give a style the Symbol font, and then the document as sent
    holds the same: it is not the co-author's, and refusing it would refuse every import."""
    from manuscript_guard.docxtext import Block
    from manuscript_guard.merge import plan_import

    _path, known = source_of(tmp_path, {"a": "The task is done."})
    unread = ("Symbol font from the style Greek",)
    sent = [Block(("a",), "The task is done.", unread=unread)]
    returned = [Block(("a",), "The task is done at last.", unread=unread)]
    plan = plan_import(known, sent, returned)
    assert not plan.refused
    assert plan.merged


@pytest.mark.parametrize(
    ("sent_heading", "returned_heading", "listed"),
    [
        (
            Block((), "Funding"),
            Block((), "Funding", unread=("Wingdings character F04A",)),
            "Funding [Wingdings character F04A]",
        ),
        (None, Block((), "", unread=("Wingdings character F0FC",)), "[Wingdings character F0FC]"),
    ],
    ids=["heading", "new-paragraph"],
)
def test_a_symbol_without_an_identifier_is_listed(
    tmp_path: Path, sent_heading: object, returned_heading: object, listed: str
) -> None:
    """A paragraph without an identifier is compared by what it says and by what in it has
    no text: by its text alone, a heading that gained a Wingdings smiley, or a new paragraph
    holding only a check box, read as unchanged or empty, and was not listed."""
    from manuscript_guard.merge import plan_import

    _path, known = source_of(tmp_path, {"a": "The task is done."})
    body = Block(("a",), "The task is done.")
    sent = ([sent_heading] if sent_heading is not None else []) + [body]
    returned = [returned_heading, body]
    plan = plan_import(known, sent, returned)
    assert plan.unidentified == (listed,), plan.unidentified
    assert not plan.empty


SMILEY = "Wingdings character F04A"


def test_a_heading_that_gained_a_symbol_holds_the_moves_beside_it(tmp_path: Path) -> None:
    """A heading edited in Word is text the document as sent did not have, and it holds the
    moves in its section. One that gained a smiley typed in Wingdings read as "Funding J"
    before the symbol was read as one; by its text alone it then read as unchanged, and the
    move beside it was applied."""
    from manuscript_guard.merge import plan_import

    words = {"x": "Xray opens it.", "y": "Yankee is in the middle.", "z": "Zulu closes it."}
    path = tmp_path / "main.md"
    text = "# Funding\n\n" + "\n\n".join(words.values()) + "\n"
    path.write_text(text, encoding="utf-8")
    known = {name: (path, w, text.index(w)) for name, w in words.items()}
    sent = [Block((), "Funding"), *(Block((name,), w) for name, w in words.items())]
    moved = [Block(("y",), words["y"]), Block(("x",), words["x"], arrived=True), sent[3]]
    assert plan_import(known, sent, [sent[0], *moved]).moved, "the move alone is applied"
    plan = plan_import(known, sent, [Block((), "Funding", unread=(SMILEY,)), *moved])
    assert not plan.moved and plan.withheld, plan
    assert plan.held_by == (f"Funding [{SMILEY}]",)


def test_a_line_holding_only_a_symbol_is_not_an_empty_line(tmp_path: Path) -> None:
    """Enter pressed at the start of a paragraph leaves its identifier on the empty line, and
    only from an empty line is it given back to the text below. A line holding a smiley typed
    in Wingdings read as empty once the symbol had no text, and the smiley typed in front of
    the paragraph was taken for Enter alone: its identifier moved to the text below."""
    from manuscript_guard.merge import plan_import

    words = {"s": "Sierra is a paragraph.", "t": "Tango follows."}
    _path, known = source_of(tmp_path, words)
    sent = [Block(("s",), words["s"]), Block(("t",), words["t"])]
    empty = [Block(("s",), ""), Block((), words["s"]), sent[1]]
    assert not plan_import(known, sent, empty).refused, "an empty line gives it back"
    typed = [Block(("s",), "", unread=(SMILEY,)), Block((), words["s"]), sent[1]]
    plan = plan_import(known, sent, typed)
    assert [refusal.name for refusal in plan.refused] == ["s"], plan
    assert not plan.merged


def test_a_paragraph_holding_only_a_symbol_is_part_of_a_join(tmp_path: Path) -> None:
    """A paragraph whose text was replaced by a smiley typed in Wingdings, then joined to the
    next, was left out of the join as an empty line would be: its identifier was dropped, and
    the paragraph was reported deleted in Word, with the advice to delete it in the .md."""
    from manuscript_guard.docxtext import blocks

    deleted = f'<w:pPr><w:rPr><w:del w:id="1" {_BY}/></w:rPr></w:pPr>'
    xml = (
        f'<w:document xmlns:w="{WORD_MAIN}"><w:body>'
        f'<w:p>{deleted}<w:bookmarkStart w:id="0" w:name="mg-p-a-0"/>'
        f'{in_font("J", "Wingdings")}</w:p>'
        f'<w:p><w:bookmarkStart w:id="2" w:name="mg-p-b-0"/>{text_run("Bravo.")}</w:p>'
        "</w:body></w:document>"
    )
    document = tmp_path / "joined.docx"
    with zipfile.ZipFile(document, "w") as archive:
        archive.writestr("word/document.xml", xml)
    (joined,) = blocks(document)
    assert joined.names == ("mg-p-a-0", "mg-p-b-0"), joined
    assert joined.text == "Bravo." and joined.unread == (SMILEY,)


def _unsupported_compression(document: Path, part: str) -> None:
    """Mark one part of `document` as stored with Deflate64, which zipfile cannot read."""
    import struct

    raw = bytearray(document.read_bytes())
    with zipfile.ZipFile(document) as archive:
        offset = archive.getinfo(part).header_offset
    struct.pack_into("<H", raw, offset + 8, 9)
    at = raw.find(b"PK\x01\x02")
    while at >= 0:
        size = struct.unpack_from("<H", raw, at + 28)[0]
        if bytes(raw[at + 46 : at + 46 + size]) == part.encode():
            struct.pack_into("<H", raw, at + 10, 9)
        at = raw.find(b"PK\x01\x02", at + 4)
    document.write_bytes(bytes(raw))


def test_a_font_part_that_cannot_be_decompressed_is_refused_not_a_crash(tmp_path: Path) -> None:
    """Both readers now read the font table, and a part zipfile cannot decompress raised
    NotImplementedError out of both, where main read the document. The import refuses it,
    as for any part it cannot read safely; the audit reads the fonts the runs name."""
    from manuscript_guard.docxtext import DocumentUnreadable, blocks
    from manuscript_guard.text.docx import read_docx

    document = symbol_document(tmp_path, text_run("Mean 3.2 ") + symbol("F0B1") + text_run(" 0.4"))
    table = f'<w:fonts xmlns:w="{WORD_MAIN}"><w:font w:name="Symbol"/></w:fonts>'
    with zipfile.ZipFile(document, "a") as archive:
        archive.writestr("word/fontTable.xml", table)
    _unsupported_compression(document, "word/fontTable.xml")
    with pytest.raises(DocumentUnreadable):
        blocks(document)
    assert f"Mean 3.2 {PLUS_MINUS} 0.4" in read_docx(document)


def _declare_encoding(document: Path, part: str, encoding: str) -> None:
    """Give one part of `document` an XML declaration naming `encoding`."""
    with zipfile.ZipFile(document) as archive:
        members = {name: archive.read(name) for name in archive.namelist()}
    declared = f'<?xml version="1.0" encoding="{encoding}"?>'.encode("ascii")
    members[part] = declared + members[part]
    with zipfile.ZipFile(document, "w") as archive:
        for name, data in members.items():
            archive.writestr(name, data)


@pytest.mark.parametrize("damage", ["Deflate64", "shift_jis", "no-such-encoding"])
@pytest.mark.parametrize(
    ("part", "reader"),
    [
        ("word/document.xml", "blocks"),
        ("word/document.xml", "read_docx"),
        ("word/comments.xml", "comment_texts"),
        ("word/styles.xml", "blocks"),
        ("word/styles.xml", "read_docx"),
        ("word/fontTable.xml", "blocks"),
        ("word/fontTable.xml", "read_docx"),
    ],
)
def test_a_part_that_cannot_be_read_is_refused_not_a_crash(
    tmp_path: Path, part: str, reader: str, damage: str
) -> None:
    """A part zipfile cannot decompress - Deflate64, which other zip tools write, or an
    encrypted one - raised NotImplementedError or RuntimeError out of whichever reader read
    it: the body out of the import and the audit, the comments out of the import, the styles
    out of the audit. So did a part declaring an encoding the XML parser cannot read: a
    multi-byte one raised ValueError, an unknown name LookupError, out of each reader, and out
    of the import for the styles and the font table too once #98 stopped wrapping the font
    parts' own. Word writes UTF-8. The import refuses the document, as for any part it cannot
    read safely; the audit refuses it only for its body, and reads on without the heading
    styles or the fonts."""
    from manuscript_guard.docxtext import DocumentUnreadable, blocks, comment_texts
    from manuscript_guard.text.docx import NotADocx, read_docx

    heading = '<w:style w:type="paragraph" w:styleId="Titre1"><w:name w:val="heading 1"/></w:style>'
    document = symbol_document(tmp_path, text_run("We found 77 cases."), styles=heading)
    comment = f'<w:comment w:id="0" w:author="A"><w:p>{text_run("Check this.")}</w:p></w:comment>'
    comments = f'<w:comments xmlns:w="{WORD_MAIN}">{comment}</w:comments>'
    table = f'<w:fonts xmlns:w="{WORD_MAIN}"><w:font w:name="Calibri"/></w:fonts>'
    with zipfile.ZipFile(document, "a") as archive:
        archive.writestr("word/comments.xml", comments)
        archive.writestr("word/fontTable.xml", table)
    if damage == "Deflate64":
        _unsupported_compression(document, part)
    else:
        _declare_encoding(document, part, damage)
    read = {"blocks": blocks, "comment_texts": comment_texts, "read_docx": read_docx}[reader]
    if reader == "read_docx" and part != "word/document.xml":
        assert "We found 77 cases." in read(document)
    else:
        with pytest.raises(NotADocx if reader == "read_docx" else DocumentUnreadable):
            read(document)


@needs_pandoc
@pytest.mark.parametrize("which", ["the build record", "every part"])
def test_a_returned_document_that_cannot_be_decompressed_is_refused_not_a_crash(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], which: str
) -> None:
    """Import reads the record the build left in the document before its body, and read
    there a part zipfile cannot decompress raised NotImplementedError: a document zipped
    again with Deflate64 crashed the import before anything was compared. It is refused,
    as a document that cannot be read is."""
    from manuscript_guard.cli import main

    document = tmp_path / "back.docx"
    document.write_bytes(built(project).read_bytes())
    with zipfile.ZipFile(document) as archive:
        every = [name for name in archive.namelist() if not name.endswith("/")]
    for part in every if which == "every part" else ["docProps/custom.xml"]:
        _unsupported_compression(document, part)
    capsys.readouterr()
    assert main(["import", str(document), str(project)]) == 2
    assert "is not a readable .docx: cannot read" in capsys.readouterr().err


def test_a_heading_holding_a_symbol_out_of_place_is_listed_once(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A heading out of place among texts that all came back, only reordered, is named once,
    with them. One holding a smiley typed in Wingdings was named twice: out of place as
    "Funding", and in the new order as "Funding [Wingdings character F04A]", which the report
    took for another paragraph."""
    from manuscript_guard.cli_review import _report_plan
    from manuscript_guard.merge import plan_import

    words = {"a": "Alpha opens it.", "b": "Bravo is here.", "c": "Charlie closes it."}
    _path, known = source_of(tmp_path, words)
    a, b, c = (Block((name,), w) for name, w in words.items())
    methods, results = Block((), "Methods"), Block((), "Results")
    funding = Block((), "Funding", unread=(SMILEY,))
    sent = [methods, a, results, b, funding, c]
    plan = plan_import(known, sent, [funding, a, results, b, methods, c])
    assert ("text", f"Funding [{SMILEY}]") in plan.strayed, plan.strayed
    _report_plan(None, known, plan, applying=False)
    out = capsys.readouterr().out
    assert out.count("~ Funding") == 1, out


def _tagged(name: str, runs: str) -> str:
    """A paragraph carrying the identifier `name`, as the build writes one."""
    return f'<w:p><w:bookmarkStart w:id="{next(_WORD_IDS)}" w:name="{name}"/>{runs}</w:p>'


_HEADING = f'<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr>{text_run("Methods")}</w:p>'


@pytest.mark.parametrize("left", ["typed", "inserted", "nothing"])
def test_a_moved_paragraph_left_empty_does_not_vouch_for_a_split(
    tmp_path: Path, left: str
) -> None:
    """A paragraph split in Word leaves its second half without an identifier, and the first
    half is merged only where what stands beside it vouches that nothing there is new. A
    paragraph moved in between the halves with Track Changes on vouched for nothing while it
    held text. Once its moved text was deleted - replaced by a smiley typed in Wingdings, one
    inserted as a symbol, or nothing - it vouched for the split, and `--apply` wrote the
    paragraph as its first half."""
    from manuscript_guard.docxtext import blocks
    from manuscript_guard.merge import apply_plan, plan_import

    y, x, z = "Yankee one is here. Yankee two is there.", "Xray text is here.", "Zulu closes it."
    path = tmp_path / "main.md"
    text = f"# Methods\n\n{y}\n\n{x}\n\n{z}\n"
    path.write_text(text, encoding="utf-8")
    known = {f"mg-p-{w[0].lower()}-0": (path, w, text.index(w)) for w in (y, x, z)}
    sent = _HEADING + "".join(_tagged(name, text_run(w)) for name, (_p, w, _a) in known.items())
    typed = {"typed": in_font("J", "Wingdings"), "inserted": symbol("F04A", "Wingdings")}
    at = [next(_WORD_IDS) for _ in range(8)]
    moved_to = (
        f'<w:p><w:pPr><w:rPr><w:moveTo w:id="{at[0]}" {_BY}/></w:rPr></w:pPr>'
        f'<w:moveToRangeStart w:id="{at[1]}" {_BY} w:name="move1"/>'
        f'<w:moveTo w:id="{at[2]}" {_BY}><w:del w:id="{at[3]}" {_BY}><w:r>'
        f"<w:delText>{x}</w:delText></w:r></w:del></w:moveTo>"
        + (f'<w:ins w:id="{at[4]}" {_BY}>{typed[left]}</w:ins>' if left in typed else "")
        + f'<w:moveToRangeEnd w:id="{at[1]}"/></w:p>'
    )
    moved_from = (
        f'<w:p><w:pPr><w:rPr><w:moveFrom w:id="{at[5]}" {_BY}/></w:rPr></w:pPr>'
        f'<w:bookmarkStart w:id="{at[6]}" w:name="mg-p-x-0"/>'
        f'<w:moveFromRangeStart w:id="{at[7]}" {_BY} w:name="move1"/>'
        f'<w:moveFrom w:id="{next(_WORD_IDS)}" {_BY}><w:r><w:t>{x}</w:t></w:r></w:moveFrom>'
        f'<w:moveFromRangeEnd w:id="{at[7]}"/></w:p>'
    )
    back = _HEADING + _tagged("mg-p-y-0", text_run("Yankee one is here.")) + moved_to
    back += f"<w:p>{text_run('Yankee two is there.')}</w:p>" + moved_from
    back += _tagged("mg-p-z-0", text_run(z))
    plan = plan_import(
        known,
        blocks(word_document(tmp_path / "sent.docx", sent)),
        blocks(word_document(tmp_path / "back.docx", back)),
    )
    assert "mg-p-y-0" in [refusal.name for refusal in plan.refused], plan
    apply_plan(known, plan)
    assert path.read_text(encoding="utf-8") == text


#: A line the .md leaves empty on purpose, as the build writes it: carrying an identifier,
#: `&nbsp;` holding a no-break space and `<br>` nothing.
_SPACERS = {"&nbsp;": f"<w:r><w:t>{chr(0xA0)}</w:t></w:r>", "<br>": ""}


_ALPHA, _BRAVO = "Alpha opens it.", "Bravo follows it."


def _spaced_out(tmp_path: Path, spacer: str) -> dict:
    """The .md of a section of two paragraphs with `spacer` between them, and the
    identifiers it knows: "a", "s" for the spacer, and "b"."""
    path = tmp_path / "main.md"
    text = f"# Methods\n\n{_ALPHA}\n\n{spacer}\n\n{_BRAVO}\n"
    path.write_text(text, encoding="utf-8")
    lines = (("a", _ALPHA), ("s", spacer), ("b", _BRAVO))
    return {f"mg-p-{n}-0": (path, line, text.index(line)) for n, line in lines}


def _section(a: str, spacer: str, b: str) -> str:
    """The body of such a section: `spacer` is the XML between the two paragraphs."""
    return _HEADING + _tagged("mg-p-a-0", text_run(a)) + spacer + _tagged("mg-p-b-0", text_run(b))


def _import(tmp_path: Path, known: dict, sent: str, back: str):
    from manuscript_guard.docxtext import blocks
    from manuscript_guard.merge import plan_import

    return plan_import(
        known,
        blocks(word_document(tmp_path / "sent.docx", sent)),
        blocks(word_document(tmp_path / "back.docx", back)),
    )


@pytest.mark.parametrize("left", ["typed", "inserted"])
def test_a_symbol_on_a_new_line_below_a_spacer_is_new_text(tmp_path: Path, left: str) -> None:
    """A `&nbsp;` spacer reaches Word as an empty line carrying an identifier, which is given
    back to the text below only when that text reads as the spacer did. A new line holding
    only a smiley read as no text, as the spacer does, so it took the spacer's identifier:
    the smiley was reported as an edit to the spacer, "NOT merged", rather than listed as new
    text."""
    known = _spaced_out(tmp_path, "&nbsp;")
    spacer = _tagged("mg-p-s-0", _SPACERS["&nbsp;"])
    smiley = {"typed": in_font("J", "Wingdings"), "inserted": symbol("F04A", "Wingdings")}[left]
    sent = _section(_ALPHA, spacer, _BRAVO)
    plan = _import(tmp_path, known, sent, _section(_ALPHA, spacer + f"<w:p>{smiley}</w:p>", _BRAVO))
    assert not plan.refused, plan.refused
    assert plan.unidentified == (f"[{SMILEY}]",), plan.unidentified


@pytest.mark.parametrize("above", [True, False], ids=["reworded above", "reworded below"])
@pytest.mark.parametrize("spacer", list(_SPACERS))
def test_a_rewording_beside_a_spacer_enter_was_pressed_on_merges(
    tmp_path: Path, spacer: str, above: bool
) -> None:
    """Enter pressed at the end of a spacer line with Track Changes on marks its paragraph
    mark inserted, and with no text kept it read as a paragraph that arrived. One of those
    vouches for nothing beside it, so the rewording of the paragraph above or below was
    refused as a split, where `main` merged it. A spacer was sent empty: nothing was split
    around it, and it vouches as any paragraph does."""
    known = _spaced_out(tmp_path, spacer)
    runs = _SPACERS[spacer]
    mark = f'<w:pPr><w:rPr><w:ins w:id="{next(_WORD_IDS)}" {_BY}/></w:rPr></w:pPr>'
    entered = f'<w:p>{mark}<w:bookmarkStart w:id="{next(_WORD_IDS)}" w:name="mg-p-s-0"/>'
    entered += f"{runs}</w:p><w:p></w:p>"
    reworded = "It changed here."
    a, b = (reworded, _BRAVO) if above else (_ALPHA, reworded)
    sent = _section(_ALPHA, _tagged("mg-p-s-0", runs), _BRAVO)
    plan = _import(tmp_path, known, sent, _section(a, entered, b))
    assert not plan.refused, plan.refused
    assert plan.merged["mg-p-a-0" if above else "mg-p-b-0"] == reworded, plan.merged


@pytest.mark.parametrize("spacer", list(_SPACERS))
def test_a_spacer_moved_into_a_split_does_not_vouch_for_it(tmp_path: Path, spacer: str) -> None:
    """A paragraph split in Word, then a spacer and the paragraph under it cut together and
    pasted between the halves with Track Changes on: Word records one move, and the spacer's
    moved copy stands beside the first half, empty and holding only the spacer's
    identifier. Let vouch as a paragraph sent empty, it merged the split as its first half.
    It is an empty line wherever it came from, and what lies past it decides: the paragraph
    moved in with it, which vouches for nothing."""
    from manuscript_guard.merge import apply_plan

    y, z, o = "Yankee one is here. Yankee two is there.", "Zulu is moved.", "Oscar closes it."
    path = tmp_path / "main.md"
    text = f"# Methods\n\n{y}\n\n{spacer}\n\n{z}\n\n{o}\n"
    path.write_text(text, encoding="utf-8")
    lines = (("y", y), ("s", spacer), ("z", z), ("o", o))
    known = {f"mg-p-{n}-0": (path, line, text.index(line)) for n, line in lines}
    blank = _tagged("mg-p-s-0", _SPACERS[spacer])
    zulu, oscar = _tagged("mg-p-z-0", text_run(z)), _tagged("mg-p-o-0", text_run(o))
    sent = _HEADING + _tagged("mg-p-y-0", text_run(y)) + blank + zulu + oscar
    second = f"<w:p>{text_run('Yankee two is there.')}</w:p>"
    split = _HEADING + _tagged("mg-p-y-0", text_run("Yankee one is here.")) + second
    back = _word_paste(split + blank + zulu + oscar, [blank, zulu], second, "tracked-move")
    plan = _import(tmp_path, known, sent, back)
    assert "mg-p-y-0" in [refusal.name for refusal in plan.refused], plan
    apply_plan(known, plan)
    assert path.read_text(encoding="utf-8") == text, "a split was merged as its first half"


_YANKEE = "Yankee one is here. Yankee two is there."
_ZULU, _OSCAR = "Zulu is moved.", "Oscar closes it."
#: A display equation as the build writes one: its own paragraph, with no identifier.
_EQUATION = "<w:p><m:oMathPara><m:oMath><m:r><m:t>x=y</m:t></m:r></m:oMath></m:oMathPara></w:p>"


def _yankee_section(tmp_path: Path, between: str) -> tuple[Path, str, dict]:
    """The .md of a section Y / `between` / Z / O, and the identifiers it knows."""
    path = tmp_path / "main.md"
    text = f"# Methods\n\n{_YANKEE}\n\n{between}\n\n{_ZULU}\n\n{_OSCAR}\n"
    path.write_text(text, encoding="utf-8")
    lines = [("y", _YANKEE), ("z", _ZULU), ("o", _OSCAR)]
    if between in _SPACERS:
        lines.append(("s", between))
    return path, text, {f"mg-p-{n}-0": (path, line, text.index(line)) for n, line in lines}


def _bookmarked(name: str) -> str:
    at = next(_WORD_IDS)
    return f'<w:bookmarkStart w:id="{at}" w:name="{name}"/><w:bookmarkEnd w:id="{at}"/>'


@pytest.mark.parametrize("tracked", [False, True], ids=["untracked", "tracked"])
@pytest.mark.parametrize("spacer", list(_SPACERS))
def test_a_split_whose_second_half_took_in_the_spacer_under_it_is_not_merged(
    tmp_path: Path, spacer: str, tracked: bool
) -> None:
    """A paragraph split in Word, then Delete pressed at the end of its second half, which
    takes in the spacer line under it: the second half carries the spacer's identifier, and
    as a paragraph with an identifier it vouched that nothing beside the first half was new.
    `--apply` wrote the paragraph as its first half. Text on a line sent empty came from
    somewhere, and is new text. Word 365's own file for each (2026-09-28)."""
    from manuscript_guard.merge import apply_plan

    path, text, known = _yankee_section(tmp_path, spacer)
    runs = _SPACERS[spacer]
    rest = _tagged("mg-p-z-0", text_run(_ZULU)) + _tagged("mg-p-o-0", text_run(_OSCAR))
    sent = _HEADING + _tagged("mg-p-y-0", text_run(_YANKEE)) + _tagged("mg-p-s-0", runs) + rest
    second = text_run("Yankee two is there.")
    if tracked:
        entered = f'<w:pPr><w:rPr><w:ins w:id="{next(_WORD_IDS)}" {_BY}/></w:rPr></w:pPr>'
        deleted = f'<w:pPr><w:rPr><w:del w:id="{next(_WORD_IDS)}" {_BY}/></w:rPr></w:pPr>'
        first = f"<w:p>{entered}{_bookmarked('mg-p-y-0')}{text_run('Yankee one is here. ')}</w:p>"
        halves = first + f"<w:p>{deleted}{second}</w:p>"
        halves += f"<w:p>{_bookmarked('mg-p-s-0')}{runs}</w:p>"
    else:
        halves = _tagged("mg-p-y-0", text_run("Yankee one is here. "))
        halves += f"<w:p>{second}{_bookmarked('mg-p-s-0')}{runs}</w:p>"
    plan = _import(tmp_path, known, sent, _HEADING + halves + rest)
    assert "mg-p-y-0" in [refusal.name for refusal in plan.refused], plan
    apply_plan(known, plan)
    assert path.read_text(encoding="utf-8") == text, "a split was merged as its first half"


@pytest.mark.parametrize("between", ["&nbsp;", "$$x = y$$"])
def test_a_split_with_paragraphs_cut_in_between_without_track_changes_is_not_merged(
    tmp_path: Path, between: str
) -> None:
    """A paragraph split in Word, then the line under it and the paragraph after that cut
    together, without Track Changes, and pasted between the halves. Word keeps the bookmark
    of every paragraph but the first in a cut: the pasted paragraph stood beside the first
    half with its identifier, as if nothing had moved, and vouched for it. The second half,
    past it, was only listed as new text, and `--apply` wrote the paragraph as its first
    half. Where the line cut first is an equation, nothing in the markup says anything
    moved, so the words decide: most of what the paragraph lost came back as new text.
    Word 365's own files for both (2026-09-28)."""
    from manuscript_guard.merge import apply_plan

    path, text, known = _yankee_section(tmp_path, between)
    line = _EQUATION if between == "$$x = y$$" else _tagged("mg-p-s-0", _SPACERS[between])
    zulu, oscar = _tagged("mg-p-z-0", text_run(_ZULU)), _tagged("mg-p-o-0", text_run(_OSCAR))
    sent = _HEADING + _tagged("mg-p-y-0", text_run(_YANKEE)) + line + zulu + oscar
    # The first line of the cut lands without its identifier, which stays behind on the
    # paragraph after the cut.
    landed = _EQUATION if between == "$$x = y$$" else f"<w:p>{_SPACERS[between]}</w:p>"
    left = _bookmarked("mg-p-s-0") if between in _SPACERS else ""
    back = _HEADING + _tagged("mg-p-y-0", text_run("Yankee one is here. ")) + landed + zulu
    back += f"<w:p>{text_run('Yankee two is there.')}</w:p>"
    back += f"<w:p>{left}{_bookmarked('mg-p-o-0')}{text_run(_OSCAR)}</w:p>"
    plan = _import(tmp_path, known, sent, back)
    assert "mg-p-y-0" in [refusal.name for refusal in plan.refused], plan
    apply_plan(known, plan)
    assert path.read_text(encoding="utf-8") == text, "a split was merged as its first half"


@pytest.mark.parametrize(
    ("role", "added"),
    [
        ("heading", "Reports of hepatic injury"),
        ("caption", "Reports of hepatic injury"),
        ("", "Reporting of hepatic injury"),
        # A bold subtitle without a heading style: compared in any case, its capital
        # matched the lowercase word the rewording dropped, and made the fourth.
        ("", "Reports of hepatic injury"),
    ],
    ids=["heading", "caption", "body", "body capitalised"],
)
def test_new_text_sharing_a_few_words_a_rewording_dropped_does_not_refuse_it(
    tmp_path: Path, role: str, added: str
) -> None:
    """A rewording that dropped "reports of hepatic injury", and a heading "Reporting of
    hepatic injury" added under Results in the same round (Word 365, the example's build):
    three of the heading's four words were among the words the paragraph lost, and it was
    refused as split off - a split that never happened, where `main` merged it. A heading or
    a caption is never a split's second half, which Word gives the body style, whatever
    words it shares; and a short text shares its words with a paragraph by its "of" and
    "the" as much as by what it says, so three are not enough."""
    from manuscript_guard.merge import plan_import

    was = (
        "The reporting odds ratio was computed from a 2 x 2 table contrasting reports of "
        "hepatic injury with all other reported events, for example-drug against all other "
        "drugs in the database."
    )
    now = (
        "We computed the reporting odds ratio from a 2 x 2 table, for example-drug against all "
        "other drugs."
    )
    words = {"m": was, "r": "We found 77 cases."}
    path = tmp_path / "main.md"
    text = f"# Methods\n\n{was}\n\n# Results\n\n{words['r']}\n"
    path.write_text(text, encoding="utf-8")
    known = {name: (path, line, text.index(line)) for name, line in words.items()}
    methods, results = Block((), "Methods", role="heading"), Block((), "Results", role="heading")
    sent = [methods, Block(("m",), was), results, Block(("r",), words["r"])]
    new = Block((), added, role=role)
    plan = plan_import(known, sent, [methods, Block(("m",), now), results, sent[3], new])
    assert not plan.refused, plan.refused
    assert "m" in plan.merged, plan


@needs_pandoc
@pytest.mark.parametrize("returned", CUT_DOWN)
def test_a_paragraph_cut_down_to_a_rule_prints_as_typed(returned: str) -> None:
    """`\\---` printed `-–`, a hyphen and an en dash: neither what Word showed nor pandoc's own
    typesetting of it. Each rule character is escaped now."""
    import subprocess

    merged = realign("Costs were low.", "Costs were low.", returned)
    printed = subprocess.run(
        ["pandoc", "-f", "markdown", "-t", "plain"],
        input=(merged + "\n").encode("utf-8"),
        capture_output=True,
        check=True,
    ).stdout.decode("utf-8")
    assert printed.strip() == returned, (merged, printed)


PIPE_TABLE = "| a | b |\n|---|---|\n| 1 | 2 |"


@needs_pandoc
@pytest.mark.parametrize("returned", WRITTEN_OPENINGS + CUT_DOWN)
@pytest.mark.parametrize(
    ("above", "reads"),
    [
        pytest.param("", ["Para"], id="alone"),
        pytest.param("Above.\n\n", ["Para", "Para"], id="under-a-paragraph"),
        pytest.param(PIPE_TABLE + "\n\n", ["Table", "Para"], id="under-a-table"),
    ],
)
def test_what_import_writes_pandoc_reads_as_one_paragraph(
    returned: str, above: str, reads: list[str]
) -> None:
    """The property itself, asked of pandoc: whatever the merge writes, built, is one
    paragraph. Read where it may stand, because a definition needs the paragraph above it
    and a caption the table: alone, `: the ratio...` and `Table: ...` were paragraphs."""
    import json
    import subprocess

    merged = _merged(returned)
    built_text = above + merged.replace("{{results.ror.point}}", "3.84") + "\n"
    out = subprocess.run(
        ["pandoc", "-f", "markdown", "-t", "json"],
        input=built_text.encode("utf-8"),
        capture_output=True,
        check=True,
    ).stdout
    blocks = json.loads(out)["blocks"]
    assert [b["t"] for b in blocks] == reads, (merged, blocks)


@pytest.mark.parametrize(
    "paragraph",
    [
        pytest.param("Concentrations <LLOQ and >ULOQ were excluded.", id="unknown-tag"),
        pytest.param("<LOQ values> were imputed as half the limit.", id="unknown-tag-opening"),
        pytest.param(
            r"Concentrations \<LLOQ and >ULOQ (n = {{results.n}}) were excluded.",
            id="escaped-angle",
        ),
        pytest.param(r"Alpha beta \{&lbrace;{{results.drug}} gamma delta.", id="escaped-brace"),
        pytest.param(r"\{\{table.cases\}\}", id="escaped-braces"),
        pytest.param(r"The ratio \{ was {{results.ror.point}} overall.", id="escaped-brace-open"),
        pytest.param("Text\n<del>x</del> more.", id="opening-only-tag-on-a-later-line"),
    ],
)
def test_a_paragraph_pandoc_reads_as_one_is_tagged(paragraph: str) -> None:
    """`_untagged` took any tag it did not know for a block, and counted an escaped brace:
    pandoc reads each of these as one paragraph, and each went without an identifier. The
    first was tagged before #25."""
    from manuscript_guard.roundtrip import tag

    assert tag(paragraph, "main.md").startswith("[]{#mg-p-")


@pytest.mark.parametrize(
    "block",
    [
        pytest.param("Text <div>x</div> more.", id="block-tag-mid-line"),
        pytest.param("<section>A section.</section>", id="block-tag-opening"),
        pytest.param("Doses were adjusted <note>see it</note> as needed.", id="docbook-tag"),
        pytest.param("Doses were adjusted <case>x</case> as needed.", id="epub-tag"),
        pytest.param(r"\footnote{In one analysis.", id="open-tex-group"),
        pytest.param("And in another.}", id="tail-of-a-tex-group"),
        pytest.param(r"The set \{a, b\} was used.} after.", id="tail-holding-escaped-braces"),
        pytest.param(": a definition of the term above.", id="definition"),
        pytest.param(":a caption beside a table.", id="caption"),
    ],
)
def test_a_block_pandoc_reads_as_more_than_a_paragraph_stays_untagged(block: str) -> None:
    """What is not one paragraph keeps going without a marker, which would rewrite it. Pandoc
    splits a paragraph at a DocBook or EPUB block tag as at an HTML one; a colon opening a
    block may make it a caption or a definition, which one block alone cannot tell."""
    from manuscript_guard.roundtrip import tag

    assert not tag(block, "main.md").startswith("[]{#mg-p-")


@needs_pandoc
def test_a_brace_an_earlier_version_wrote_back_leaves_its_paragraph_uncompared(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A brace an earlier version wrote back is half a
    pair now"): `\\{a, b}` has an unpaired `}`, so its paragraph carries no identifier; it
    builds, and an edit to it in Word is listed as not compared and not applied. With the
    missing backslash, `\\{a, b\\}`, it is marked again."""
    from manuscript_guard.cli import main
    from manuscript_guard.roundtrip import tag

    old, fixed = r"The set \{a, b} was used in the cohort.", r"The set \{a, b\} was used."
    assert not tag(old, "main.md").startswith("[]{#mg-p-")
    assert tag(fixed, "main.md").startswith("[]{#mg-p-")
    with_paragraphs(project, old)
    returned = edit_docx(
        built(project), tmp_path / "back.docx", {"used in the cohort.": "used in the whole cohort."}
    )
    source = project / "manuscript" / "main.md"
    before = source.read_text(encoding="utf-8")
    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    out = capsys.readouterr().out
    assert "    - The set {a, b} was used in the cohort.\n" in out, out
    assert "    + The set {a, b} was used in the whole cohort.\n" in out, out
    assert "came back different and were not compared" in out, out
    assert source.read_text(encoding="utf-8") == before


@needs_pandoc
def test_a_paragraph_reworded_to_open_like_a_list_can_be_edited_again(
    project: Path, tmp_path: Path
) -> None:
    """End to end, the way the review of #33 found it. A co-author reworded a paragraph to
    open with `B)`; it merged, and the next build made a list of it with no identifier, so
    its next edit in Word was dropped with "nothing came back"."""
    from manuscript_guard.cli import main

    with_paragraphs(project, "The final ratio was {{results.ror.point}} overall.")
    first = edit_docx(
        built(project),
        tmp_path / "first.docx",
        {"The final ratio was 3.84 overall.": "B) the ratio was 3.84 overall."},
    )
    assert main(["import", str(first), str(project), "--apply"]) == 0
    source = project / "manuscript" / "main.md"
    assert r"B\) the ratio was {{results.ror.point}} overall." in source.read_text(
        encoding="utf-8"
    )

    again = edit_docx(
        built(project),
        tmp_path / "again.docx",
        {"B) the ratio was 3.84 overall.": "B) the ratio was 3.84 in all."},
    )
    assert main(["import", str(again), str(project), "--apply"]) == 0
    assert r"B\) the ratio was {{results.ror.point}} in all." in source.read_text(
        encoding="utf-8"
    )


@needs_pandoc
@pytest.mark.parametrize("marker", [":", "~"])
def test_a_rewording_that_brings_a_lone_marker_to_line_two_is_refused(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], marker: str
) -> None:
    """End to end, from the round-3 review of #72. A hard-wrapped paragraph ends in a line
    holding only `:`. Reworded in its first stretch, and written there from Word's text, it
    merged with that stretch's line break gone, the kept `:` came up to line 2, and the next
    build printed a definition list with no identifier - while `import --apply` exited 0.
    A stretch is written from Word's text whole now only where the edit cannot be written
    word by word: here, beside a straight quote of the source. Written word by word, the
    line breaks are kept and the paragraph stays one."""
    from manuscript_guard.cli import main

    paragraph = "We 'enrolled' patients over\ntwo years, reaching {{results.ror.point}} of\n"
    source = project / "manuscript" / "main.md"
    original = source.read_bytes()
    with_paragraphs(project, paragraph + marker)
    before = source.read_text(encoding="utf-8")
    returned = edit_docx(built(project), tmp_path / "back.docx", {"enrolled": "recruited"})

    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    assert "the next build would give it no identifier" in capsys.readouterr().out
    assert source.read_text(encoding="utf-8") == before

    source.write_bytes(original)
    with_paragraphs(project, paragraph.replace("'", "") + marker)
    before = source.read_text(encoding="utf-8")
    returned = edit_docx(built(project), tmp_path / "again.docx", {"enrolled": "recruited"})
    assert main(["import", str(returned), str(project), "--apply"]) == 0
    assert source.read_text(encoding="utf-8") == before.replace("enrolled", "recruited")


# --------------------------------------------------- a supplement is a document of its own

SUPPLEMENT = Path("manuscript") / "supplementary" / "S1_code_lists.md"


@needs_pandoc
@pytest.mark.parametrize("edited", ["reworded", "untouched"])
def test_a_supplement_that_comes_back_is_compared_with_the_supplement(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], edited: str
) -> None:
    """`build` writes the supplement as its own document, and `import` compared every
    returned document with a fresh build of the paper. An edited supplementary.docx reported
    every paragraph of the paper as deleted in Word, exit 1, and its own edits went nowhere."""
    from manuscript_guard.cli import main

    assert main(["build", str(project), "--offline"]) == 0
    source = project / SUPPLEMENT
    main_md = project / "manuscript" / "main.md"
    before, paper = source.read_text(encoding="utf-8"), main_md.read_text(encoding="utf-8")
    was = "This supplement is referred to from the Methods"
    now = "This supplement is cited from the Methods" if edited == "reworded" else was
    supplement = project / "build" / "supplementary.docx"
    returned = edit_docx(supplement, tmp_path / "back.docx", {was: now})

    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 0
    out = capsys.readouterr().out
    assert "deleted in Word" not in out
    assert main_md.read_text(encoding="utf-8") == paper
    after = source.read_text(encoding="utf-8")
    if edited == "reworded":
        # A merged paragraph comes back unwrapped, so its line breaks are not compared.
        assert blocks(after) == blocks(before.replace(was, now, 1))
    else:
        assert after == before and "nothing came back" in out


@needs_pandoc
def test_a_document_carrying_paragraphs_of_both_the_paper_and_the_supplement_is_refused(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Two paragraphs pasted from the paper into the supplement bring the second one's
    identifier with them; Word drops the first one's, as it drops a single paragraph's.
    Compared with either document alone, the other's paragraphs read as deleted or moved;
    nothing in it is imported, and the refusal says why."""
    from manuscript_guard.cli import main

    assert main(["build", str(project), "--offline"]) == 0
    with zipfile.ZipFile(project / "build" / "manuscript.docx") as archive:
        paper = archive.read("word/document.xml").decode("utf-8")
    first, second = tagged_xml(paper)[1:3]
    first = re.sub(r'<w:bookmark(Start|End) [^>]*/>', "", first)
    pasted = first + second
    returned = rewrite(
        project / "build" / "supplementary.docx",
        tmp_path / "both.docx",
        lambda xml: xml.replace("</w:body>", pasted + "</w:body>", 1)
        if "<w:sectPr" not in xml
        else xml.replace("<w:sectPr", pasted + "<w:sectPr", 1),
    )
    sources = {p: p.read_text(encoding="utf-8") for p in (project / "manuscript").rglob("*.md")}

    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    assert "paragraphs of both the manuscript and its supplement" in capsys.readouterr().out
    assert {p: p.read_text(encoding="utf-8") for p in sources} == sources


@needs_pandoc
def test_one_paragraph_pasted_from_the_paper_into_the_supplement_is_listed_not_applied(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Word drops the identifier of a single paragraph it pastes, so the supplement comes back
    with new text and nothing of the paper's: it is compared with the supplement, and the
    pasted paragraph is listed as one without an identifier, and not applied."""
    from manuscript_guard.cli import main

    assert main(["build", str(project), "--offline"]) == 0
    with zipfile.ZipFile(project / "build" / "manuscript.docx") as archive:
        paper = archive.read("word/document.xml").decode("utf-8")
    pasted = re.sub(r"<w:bookmark(Start|End) [^>]*/>", "", tagged_xml(paper)[1])
    returned = rewrite(
        project / "build" / "supplementary.docx",
        tmp_path / "pasted.docx",
        lambda xml: xml.replace("</w:body>", pasted + "</w:body>", 1)
        if "<w:sectPr" not in xml
        else xml.replace("<w:sectPr", pasted + "<w:sectPr", 1),
    )
    sources = {p: p.read_text(encoding="utf-8") for p in (project / "manuscript").rglob("*.md")}

    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    out = capsys.readouterr().out
    assert "without an identifier" in out and "deleted in Word" not in out
    assert {p: p.read_text(encoding="utf-8") for p in sources} == sources


@needs_pandoc
def test_a_paragraph_cut_from_the_supplement_into_the_paper_merges_there(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A paragraph cut from the supplement and pasted
    into the main text merges."): each document is imported on its own. The paper's import
    sees new words in the paragraph the supplement's was pasted onto, and merges them; the
    supplement's sees a paragraph deleted, which it reports and does not apply."""
    from manuscript_guard.cli import main

    assert main(["build", str(project), "--offline"]) == 0
    words = "This supplement is referred to from the Methods"
    with zipfile.ZipFile(project / "build" / "supplementary.docx") as archive:
        supplement = archive.read("word/document.xml").decode("utf-8")
    (cut,) = [p for p in tagged_xml(supplement) if words in p]
    moved = "".join(re.findall(r"<w:t(?:\s[^>]*)?>(.*?)</w:t>", cut, re.DOTALL))
    landing = "Reporting follows the checklist"

    def paste(xml: str) -> str:
        (paragraph,) = [p for p in tagged_xml(xml) if f">{landing}" in p]
        run = f'<w:r><w:t xml:space="preserve"> {moved}</w:t></w:r>'
        return xml.replace(paragraph, paragraph[: -len("</w:p>")] + run + "</w:p>", 1)

    paper = rewrite(project / "build" / "manuscript.docx", tmp_path / "paper.docx", paste)
    pruned = rewrite(
        project / "build" / "supplementary.docx",
        tmp_path / "supplement.docx",
        lambda xml: xml.replace(cut, "", 1),
    )
    main_md, supplement_md = project / "manuscript" / "main.md", project / SUPPLEMENT
    before, kept = main_md.read_text(encoding="utf-8"), supplement_md.read_text(encoding="utf-8")
    # The supplement first: once the paper's import writes, either document is stale.
    capsys.readouterr()
    assert main(["import", str(pruned), str(project), "--apply"]) == 1
    out = capsys.readouterr().out
    assert f"deleted in Word, left in place here: {words}" in out, out
    assert supplement_md.read_text(encoding="utf-8") == kept
    assert main(["import", str(paper), str(project), "--apply"]) == 0
    assert main_md.read_text(encoding="utf-8") == before.replace(
        "declared in `paper.yaml`.", f"declared in `paper.yaml`. {moved}", 1
    )


@needs_pandoc
@pytest.mark.parametrize("document", ["manuscript", "supplementary"])
def test_a_document_carrying_no_identifier_is_refused_when_there_are_two_it_could_be(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], document: str
) -> None:
    """Which document came back is read from its identifiers, and both carry the same stamp.
    One that lost every identifier (pasted into a fresh file, say) was compared with the
    paper whichever it was, and every paragraph of the paper was reported deleted in Word."""
    from manuscript_guard.cli import main

    assert main(["build", str(project), "--offline"]) == 0
    returned = rewrite(
        project / "build" / f"{document}.docx",
        tmp_path / "bare.docx",
        lambda xml: re.sub(r'<w:bookmarkStart [^>]*w:name="mg-p-[^"]*"\s*/>', "", xml),
    )
    sources = {p: p.read_text(encoding="utf-8") for p in (project / "manuscript").rglob("*.md")}

    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    out = capsys.readouterr().out
    assert "deleted in Word" not in out
    assert "no telling whether it is the manuscript or its supplement" in out
    assert {p: p.read_text(encoding="utf-8") for p in sources} == sources


@needs_pandoc
def test_a_supplement_of_headings_and_tables_only_is_not_compared_with_the_paper(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Whether the project has a supplement was read from the paragraphs carrying an
    identifier, and a supplement of headings and tables has none. Returned untouched, it was
    compared with the paper, and every paragraph of the paper was reported deleted in Word."""
    from manuscript_guard.cli import main

    # The release of the event terms is quoted in a heading: the supplement is still headings
    # and tables, and every result the analysis says is quoted is.
    (project / SUPPLEMENT).write_text(
        "# Supplementary methods\n\n## Table S1. Code lists used to identify the outcome, "
        "release {{results.dictionary.generator_event_terms}}\n\n"
        "{{table.outcome_codes}}\n\n## Table S2. The adjusted model\n\n{{table.model_adjusted}}\n",
        encoding="utf-8",
        newline="\n",
    )
    # And the controls' file (PR 3 of wave 3) is headings only, its values quoted in them.
    (project / SUPPLEMENT).with_name("S2_controls.md").write_text(
        "# The controls of the analysis\n\n" + "".join(
            f"## The {kind} control, {{{{results.control.{kind}.point}}}} "
            f"({{{{results.control.{kind}.ci_low}}}} to {{{{results.control.{kind}.ci_high}}}})"
            "\n\n" for kind in ("simulated", "positive", "negative")),
        encoding="utf-8", newline="\n")  # fmt: skip
    assert main(["build", str(project), "--offline"]) == 0
    returned = shutil.copy(project / "build" / "supplementary.docx", tmp_path / "back.docx")
    sources = {p: p.read_text(encoding="utf-8") for p in (project / "manuscript").rglob("*.md")}

    capsys.readouterr()
    assert main(["import", str(returned), str(project), "--apply"]) == 1
    out = capsys.readouterr().out
    assert "deleted in Word" not in out
    assert "no telling whether it is the manuscript or its supplement" in out
    assert {p: p.read_text(encoding="utf-8") for p in sources} == sources


@needs_pandoc
def test_a_document_refused_for_carrying_no_identifier_still_reports_its_comments(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The comments were read and then dropped when the document was refused, and with them
    the prompt to record them for G11. With no telling which document it is, they have no
    record to be filed in (`filed_comments`), and the import says so."""
    from manuscript_guard.cli import main

    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    comments = (
        f'<w:comments xmlns:w="{w}"><w:comment w:id="0" w:author="Co-author" '
        f'w:date="2026-09-25T10:00:00Z"><w:p><w:r><w:t>Please cite the 2024 review.</w:t>'
        f"</w:r></w:p></w:comment></w:comments>"
    )
    bare = rewrite(
        built(project),
        tmp_path / "bare.docx",
        lambda xml: re.sub(r'<w:bookmarkStart [^>]*w:name="mg-p-[^"]*"\s*/>', "", xml),
    )
    returned = tmp_path / "commented.docx"
    with zipfile.ZipFile(bare) as zin, zipfile.ZipFile(returned, "w") as zout:
        for item in zin.infolist():
            if item.filename != "word/comments.xml":
                zout.writestr(item, zin.read(item.filename))
        zout.writestr("word/comments.xml", comments)

    capsys.readouterr()
    assert main(["import", str(returned), str(project)]) == 1
    out = capsys.readouterr().out
    assert "no telling whether it is the manuscript or its supplement" in out
    assert "Please cite the 2024 review." in out
    assert "The comments are not filed" in out and "they are filed with it" in out
    assert not (project / "review" / "comments").exists()
