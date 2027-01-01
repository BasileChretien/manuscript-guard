"""A returned document whose words are set otherwise: in bold, in italics, as a subscript.

`import` takes words from Word and no formatting, so a species name a co-author put in italics was
dropped, and the import said that nothing had come back. Each such place is told now, with what it
was and what it is, and stays the author's to set in the source.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest
from test_import_json import ALPHA, BRAVO, MAIN, _back, _kinds, _said, _sent

from manuscript_guard import word_marks
from manuscript_guard.cli import main

needs_pandoc = pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not installed")

LEAD = "**Background.** Delta paragraph weighs the CO2 that *Escherichia coli* gives off."
TRACKED = ('<w:rPrChange w:id="77" w:author="Ada" w:date="2027-01-02T00:00:00Z"><w:rPr/>'
           "</w:rPrChange>")  # fmt: skip


def _set(xml: str, words: str, properties: str) -> str:
    """`words` in a run of their own with those properties, in the one plain run that has them."""
    found = re.search(
        r"<w:r>(?:<w:rPr>(?:(?!</w:rPr>).)*</w:rPr>)?<w:t[^>]*>([^<]*"
        + re.escape(words) + r"[^<]*)</w:t></w:r>", xml)  # fmt: skip
    assert found, words
    before, after = found.group(1).split(words, 1)

    def run(text: str, held: str = "") -> str:
        return f'<w:r>{held}<w:t xml:space="preserve">{text}</w:t></w:r>' if text else ""

    held = f"<w:rPr>{properties}</w:rPr>" if properties else ""
    return xml.replace(found.group(0), run(before) + run(words, held) + run(after), 1)


def _told(said: dict) -> list[tuple[str | None, str | None]]:
    return [(item["was"], item["now"]) for one in said["left"] if one["kind"] == "formatting"
            for item in one["items"]]  # fmt: skip


@needs_pandoc
@pytest.mark.parametrize("tracked", [TRACKED, ""], ids=["tracked", "not-tracked"])
def test_italics_alone_are_something_that_came_back(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], tracked: str
) -> None:
    path = _sent(project, "# Methods", ALPHA, BRAVO)
    before = path.read_bytes()
    back = _back(project, tmp_path, lambda xml: _set(
        xml, "exposure window", f"<w:i/><w:iCs/>{tracked}"))  # fmt: skip
    status, said = _said(capsys, back, project)
    assert (status, said["ok"], said["changes"]) == (1, False, [])
    (left,) = said["left"]
    (item,) = left["items"]
    line = before.decode("utf-8").splitlines().index(BRAVO) + 1
    assert (item["was"], item["now"]) == ("exposure window.", "*exposure window*.")
    assert (item["what"], item["file"], item["line"]) == ("text", MAIN, line)
    assert item["paragraph"]

    assert main(["import", str(back), str(project), "--apply"]) == 1
    printed = capsys.readouterr().out
    assert "nothing came back" not in printed
    assert f"{MAIN}:{line}" in printed and "+ *exposure window*." in printed, printed
    assert path.read_bytes() == before, "it is told, and never written"


@needs_pandoc
def test_marks_taken_off_and_a_subscript_in_a_word_are_told(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _sent(project, "# Methods", LEAD)

    def change(xml: str) -> str:
        xml = _set(xml, "Background.", "")
        return _set(xml, "2", '<w:vertAlign w:val="subscript"/>')

    _status, said = _said(capsys, _back(project, tmp_path, change), project)
    assert _told(said) == [("**Background.**", "Background."), ("CO2", "CO~2~")]


@needs_pandoc
def test_new_words_in_italics_are_written_and_their_italics_are_told(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = _sent(project, "# Methods", ALPHA, BRAVO)

    def change(xml: str) -> str:
        return _set(xml, "cohort", "<w:i/>").replace(">cohort<", ">E. coli<", 1)

    back = _back(project, tmp_path, change)
    status, said = _said(capsys, back, project, "--apply")
    assert status == 1 and [one["now"] for one in said["changes"]] == [
        ALPHA.replace("cohort", "E. coli")]  # fmt: skip
    assert _told(said) == [(None, "*E. coli*")]
    assert ALPHA.replace("cohort", "E. coli") in path.read_text(encoding="utf-8")


@needs_pandoc
def test_words_typed_inside_bold_stay_bold_and_nothing_is_told_of_them(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    lead = LEAD.replace("Background.", "What was known before.")
    _sent(project, "# Methods", lead)
    back = _back(project, tmp_path, lambda xml: xml.replace("was known", "was written", 1))
    _status, said = _said(capsys, back, project)
    assert [one["now"] for one in said["changes"]] == [lead.replace("known", "written")]
    assert said["left"] == []


@needs_pandoc
def test_a_heading_and_a_list_item_are_told_without_a_place(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _sent(project, "# Methods in mice", ALPHA, "- Mus musculus\n- Homo sapiens")

    def change(xml: str) -> str:
        return _set(_set(xml, "mice", "<w:i/>"), "Mus musculus", '<w:highlight w:val="yellow"/>')

    _status, said = _said(capsys, _back(project, tmp_path, change), project)
    assert _told(said) == [("mice", "*mice*"), ("Mus musculus", "[Mus musculus]{.mark}")]
    assert _kinds(said) == ["formatting"]
    assert {item["file"] for item in said["left"][0]["items"]} == {None}


@needs_pandoc
def test_what_another_program_writes_of_the_same_look_is_no_change(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Each property written out as off, a run cut in two, bold on a space, and bold said for both
    kinds of script: a reader sees what was sent."""
    _sent(project, "# Methods", LEAD, ALPHA, BRAVO)
    off = ('<w:b w:val="0"/><w:i w:val="false"/><w:strike w:val="0"/><w:u w:val="none"/>'
           '<w:vertAlign w:val="baseline"/><w:highlight w:val="none"/>')  # fmt: skip

    def change(xml: str) -> str:
        xml = _set(xml, "cohort", off)
        xml = _set(xml, "exposure ", "").replace(
            '<w:t xml:space="preserve">exposure </w:t>',
            '<w:t>exposure</w:t></w:r><w:r><w:rPr><w:b/></w:rPr><w:t xml:space="preserve"> </w:t>',
            1)  # fmt: skip
        return _set(xml, "Background.", "<w:b/><w:bCs/>")

    back = _back(project, tmp_path, change)
    assert main(["import", str(back), str(project)]) == 0
    assert "nothing came back" in capsys.readouterr().out


@needs_pandoc
def test_a_text_that_changed_since_says_it_was_not_looked_at(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The author may have set the words otherwise meanwhile: the co-author is not said to have."""
    path = _sent(project, "# Methods", ALPHA, BRAVO)
    back = _back(project, tmp_path, lambda xml: _set(xml, "cohort", "<w:i/>"))
    path.write_text(path.read_text(encoding="utf-8").replace("exposure", "**exposure**"),
                    encoding="utf-8")  # fmt: skip
    _status, said = _said(capsys, back, project, "--force")
    assert _told(said) == []
    assert any("bold, italics" in one and "not looked at" in one for one in said["notes"])


@needs_pandoc
def test_with_force_italics_alone_are_not_said_to_be_nothing(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """It is enough that another file of the build changed, and then no text is different."""
    _sent(project, "# Methods", ALPHA, BRAVO)
    back = _back(project, tmp_path, lambda xml: _set(xml, "cohort", "<w:i/>"))
    works = project / "literature" / "references.bib"
    works.write_text(works.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    _status, said = _said(capsys, back, project, "--force")
    assert any("bold, italics" in one and "not looked at" in one for one in said["notes"])
    main(["import", str(back), str(project), "--force"])
    printed = capsys.readouterr().out
    assert "nothing came back" in printed and "not looked at" in printed


@needs_pandoc
@pytest.mark.parametrize("item", ["- **Exposure.** Any dispensing.", "- Any dispensing of it."])
def test_a_paragraph_deleted_before_a_list_says_nothing_of_how_its_item_is_set(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], item: str
) -> None:
    """With Track Changes off the identifier of the paragraph slides onto the item after it."""
    from test_corruption import _word_paragraph
    from test_roundtrip import _word_delete

    _sent(project, "# Methods", ALPHA, "Three terms were used in this study.", item, BRAVO)
    back = _back(project, tmp_path, lambda xml: _word_delete(
        xml, _word_paragraph(xml, "Three terms")))  # fmt: skip
    _status, said = _said(capsys, back, project)
    assert _told(said) == [], said["left"]


@needs_pandoc
@pytest.mark.parametrize("cited", ["", " [@fictionalClassSignal2019]"], ids=["plain", "cited"])
def test_a_list_item_with_a_live_citation_is_told_too(
    project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str], cited: str,
) -> None:  # fmt: skip
    """It has no identifier and is found by its words, where the citation is a field on one side
    and as the source writes it on the other."""
    import zipfile

    from test_roundtrip import _built_live, edit_docx

    path = project / MAIN
    text = path.read_text(encoding="utf-8")
    at = text.index("\n\n", text.index("[@fictionalClassSignal2019]"))
    path.write_text(text[:at] + f"\n\n- Seen in mice before{cited}\n- And in rats" + text[at:],
                    encoding="utf-8")  # fmt: skip
    built = _built_live(project, tmp_path, monkeypatch, capsys)
    with zipfile.ZipFile(built) as archive:
        xml = archive.read("word/document.xml").decode("utf-8")
    changed = _set(xml, "Seen in mice before", "<w:i/>")
    # `edit_docx` takes the paragraph as it was and as it is.
    start = next(at for at, (a, b) in enumerate(zip(xml, changed, strict=False)) if a != b)
    begin = xml.rindex("<w:p>", 0, start)
    was, now = (one[begin : one.index("</w:p>", start)] for one in (xml, changed))
    back = edit_docx(built, tmp_path / "back.docx", {was: now})
    _status, said = _said(capsys, back, project)
    (told,) = _told(said)
    assert "*Seen in mice before*" in (told[1] or "")


@needs_pandoc
def test_bold_as_a_style_is_bold_and_a_link_is_no_underlining(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Word's own "Strong", one made after it, and the style it gives a link somebody puts in."""
    import zipfile

    _sent(project, "# Methods", ALPHA, BRAVO)
    styles = {
        "Ours": '<w:name w:val="Ours"/><w:basedOn w:val="OurBase"/>',
        "OurBase": '<w:name w:val="Our base"/><w:rPr><w:b/></w:rPr>',
        "OurLink": '<w:name w:val="Followed Hyperlink"/><w:rPr><w:u w:val="single"/></w:rPr>',
    }

    def change(xml: str) -> str:
        xml = _set(xml, "cohort", '<w:rStyle w:val="Ours"/>')
        return _set(xml, "window", '<w:rStyle w:val="OurLink"/>')

    back, styled = _back(project, tmp_path, change), tmp_path / "styled.docx"
    with zipfile.ZipFile(back) as archive, zipfile.ZipFile(styled, "w") as out:
        for name in archive.namelist():
            held = archive.read(name)
            if name == "word/styles.xml":
                held = held.replace(b"</w:styles>", "".join(
                    f'<w:style w:type="character" w:styleId="{one}">{of}</w:style>'
                    for one, of in styles.items()).encode() + b"</w:styles>")  # fmt: skip
            out.writestr(name, held)
    _status, said = _said(capsys, styled, project)
    assert _told(said) == [("cohort", "**cohort**")]


@pytest.mark.parametrize(
    ("sent", "came", "told"),
    [
        ([("E. coli grows", "")], [("E. coli", "i"), (" grows", "")],
         [("E. coli", "*E. coli*")]),
        ([("of 10", ""), ("9", "^"), (" cells", "")], [("of 109 cells", "")],
         [("10^9^", "109")]),
        ([("one two three", "")], [("one", "b"), (" ", ""), ("two", "bi"), (" three", "")],
         [("one two", "**one** ***two***")]),
        ([("one two three", "")], [("one", "b"), (" two ", ""), ("three", "b")],
         [("one", "**one**"), ("three", "**three**")]),
        # New words beside words that are set so already, and new words that lose what all had.
        ([("all of it", "i")], [("all of ", "i"), ("just ", "i"), ("it", "i")], []),
        ([("a ", ""), ("bold", "b"), (" b", "")], [("a plain b", "")], []),
        ([("a bold b", "")], [("a b", "")], []),
        # Without spaces between its words, a text is read character by character.
        ([("患者は東京に住む", "")], [("患者は", ""), ("東京", "b"), ("に住む", "")],
         [("東京", "**東京**")]),
    ],
)  # fmt: skip
def test_which_words_are_said_to_be_set_otherwise(sent, came, told) -> None:
    names = {"b": word_marks.BOLD, "i": word_marks.ITALIC, "^": word_marks.SUPERSCRIPT}

    def text(runs) -> word_marks.Text:
        return word_marks.Text(tuple(
            (char, frozenset(names[one] for one in marks))
            for words, marks in runs for char in words))  # fmt: skip

    assert [(one.was, one.now) for one in word_marks.differences(text(sent), text(came))] == told


def test_each_mark_has_its_markdown() -> None:
    for mark, (opens, closes) in word_marks.MARKDOWN.items():
        shown = word_marks.markdown([(char, frozenset({mark})) for char in "so "])
        assert shown == f"{opens}so{closes} "
