"""A Word paper's reference list found by its reference manager's field or style, with no
heading over it.

A Zotero bibliography field around entries in the style "Bibliography", with no heading
above, was read as the text of the section before it: the audit counted no entry ("no
reference list was found under a heading") and asked whether the authors' initials, NC, GF,
RH, were short forms to define (the bibr comparison, Basile, 2026-12-14). The list is found
now by the field of Zotero, EndNote, Mendeley, Citavi or Word, by Mendeley Cite's content
control, or by the style "Bibliography" or "EndNote Bibliography" alone, as Zotero's "Unlink
citations" leaves it; it ends where the field, the control or the run of the style ends. A
heading's list stays as it was, and what the field marks past it is a list too, joined to it
where they touch. `init --from` and the audit's G6 and G14 make a heading "References" over
such a list in the Markdown they read (Basile, 2026-12-14, all four as recommended).
"""

from __future__ import annotations

import re
import shutil
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

import pytest

from manuscript_guard.audit import audit, docx_bibliography_spans
from manuscript_guard.text.docx import read_docx_text

needs_pandoc = pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not installed")

NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
STYLES = (
    f"<w:styles {NS}>"
    '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/></w:style>'
    '<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/></w:style>'
    '<w:style w:type="paragraph" w:styleId="Bibliography"><w:name w:val="Bibliography"/>'
    "</w:style>"
    '<w:style w:type="paragraph" w:styleId="EndNoteBibliography">'
    '<w:name w:val="EndNote Bibliography"/></w:style>'
    # A French Word's built-in style: its id is French, its name English.
    '<w:style w:type="paragraph" w:styleId="Bibliographie"><w:name w:val="Bibliography"/>'
    "</w:style>"
    "</w:styles>"
)

ENTRIES = (
    "1. Ward NC, Watts GF, Eckel RH. Statin toxicity. Circ Res. 2019;124(2):328-350.",
    "2. Thompson PD, Panza G, Zaleski A, Taylor B. Statin-associated side effects. "
    "J Am Coll Cardiol. 2016;67(20):2395-2410.",
    "3. Wiggins BS, Saseen JJ, Page RL 2nd, et al. Recommendations for management of "
    "clinically significant drug-drug interactions with statins. Circulation. "
    "2016;134(21):e468-e495.",
)
INTRODUCTION = ("Statin-associated muscle symptoms are common [1]. Their incidence rises with "
                "age [2], and drug interactions matter [3].")  # fmt: skip
METHODS = "We analysed 1,204 reports from a pharmacovigilance database."


def _run(text: str) -> str:
    return f'<w:r><w:t xml:space="preserve">{escape(text)}</w:t></w:r>'


def _props(style: str | None) -> str:
    return f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""


def para(text: str, style: str | None = None) -> str:
    return f"<w:p>{_props(style)}{_run(text) if text else ''}</w:p>"


def _begin(code: str, pieces: int = 1) -> str:
    """A field's beginning: its code split over `pieces` runs, as Word splits one."""
    size = -(-len(code) // pieces)
    parts = [code[at : at + size] for at in range(0, len(code), size)]
    codes = "".join(f'<w:r><w:instrText xml:space="preserve">{escape(part)}</w:instrText></w:r>'
                    for part in parts)  # fmt: skip
    return (f'<w:r><w:fldChar w:fldCharType="begin"/></w:r>{codes}'
            '<w:r><w:fldChar w:fldCharType="separate"/></w:r>')  # fmt: skip


_END = '<w:r><w:fldChar w:fldCharType="end"/></w:r>'


def field_list(code: str, entries=ENTRIES, style: str | None = None, *,
               end_apart: bool = False, pieces: int = 1) -> str:  # fmt: skip
    """The paragraphs of a bibliography field: its beginning in the first entry's paragraph,
    its end in the last one's, or in an empty paragraph of its own after it, as Word with
    Zotero 5 writes it."""
    out = []
    for at, entry in enumerate(entries):
        begin = _begin(code, pieces) if at == 0 else ""
        end = _END if at == len(entries) - 1 and not end_apart else ""
        out.append(f"<w:p>{_props(style)}{begin}{_run(entry)}{end}</w:p>")
    if end_apart:
        out.append(f"<w:p>{_END}</w:p>")
    return "".join(out)


def control_list(tag: str, entries=ENTRIES, style: str | None = None) -> str:
    """A content control tagged `tag` holding the entries, as Mendeley Cite writes its
    bibliography."""
    inside = "".join(para(entry, style) for entry in entries)
    return (f'<w:sdt><w:sdtPr><w:tag w:val="{tag}"/></w:sdtPr>'
            f"<w:sdtContent>{inside}</w:sdtContent></w:sdt>")  # fmt: skip


def simple_field_list(code: str, entries=ENTRIES) -> str:
    """A simple field holding the list in one paragraph, its entries broken by line."""
    runs = "<w:r><w:br/></w:r>".join(_run(entry) for entry in entries)
    return f'<w:p><w:fldSimple w:instr="{escape(code)}">{runs}</w:fldSimple></w:p>'


def paper(listed: str, *, heading: bool = False, after: str = "") -> str:
    """The probe's paper: an Introduction citing three works, a Methods section, then the
    list, under a "References" heading or none, and what comes after it."""
    return (para("Introduction", "Heading1") + para(INTRODUCTION) + para("Methods", "Heading1")
            + para(METHODS) + (para("References", "Heading1") if heading else "") + listed
            + after)  # fmt: skip


_TYPES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Types xmlns="http://schemas.'
    'openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="'
    'application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" '
    'ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="'
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
    '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-'
    'officedocument.wordprocessingml.styles+xml"/></Types>'
)
_RELS = "http://schemas.openxmlformats.org/package/2006/relationships"
_TYPE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def docx(path: Path, body: str, styles: str = STYLES) -> Path:
    """A .docx of `body` that pandoc reads too: its content types, its relationships and
    its styles."""
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("[Content_Types].xml", _TYPES)
        archive.writestr("_rels/.rels", f'<Relationships xmlns="{_RELS}"><Relationship '
                         f'Id="rId1" Type="{_TYPE}/officeDocument" Target="word/document.xml"/>'
                         "</Relationships>")  # fmt: skip
        archive.writestr("word/_rels/document.xml.rels", f'<Relationships xmlns="{_RELS}">'
                         f'<Relationship Id="rId1" Type="{_TYPE}/styles" Target="styles.xml"/>'
                         "</Relationships>")  # fmt: skip
        archive.writestr("word/document.xml",
                         f"<w:document {NS}><w:body>{body}</w:body></w:document>")
        if styles:
            archive.writestr("word/styles.xml", styles)
    return path


def lists_of(path: Path) -> list[list[str]]:
    """Each list's paragraphs that hold words, as the audit cuts it."""
    document = read_docx_text(path)
    lines = document.body.split("\n")
    return [[line for line in lines[start:end] if line.strip()]
            for start, end in docx_bibliography_spans(document)]  # fmt: skip


# ---------------------------------------------------------------- what marks a list


ZOTERO = ' ADDIN ZOTERO_BIBL {"uncited":[],"omitted":[],"custom":[]} CSL_BIBLIOGRAPHY '

MARKED = {
    "Zotero's field in its style": field_list(ZOTERO, style="Bibliography"),
    "Zotero's field alone": field_list(" ADDIN ZOTERO_BIBL CSL_BIBLIOGRAPHY ", end_apart=True),
    "EndNote's field": field_list(" ADDIN EN.REFLIST ", style="EndNoteBibliography"),
    "Mendeley's field": field_list(" ADDIN Mendeley Bibliography CSL_BIBLIOGRAPHY ",
                                   pieces=3),
    "Mendeley Cite's control": control_list("MENDELEY_BIBLIOGRAPHY"),
    "Citavi's field": field_list(" ADDIN CITAVI.BIBLIOGRAPHY eyJXb3JkIjoxfQ== "),
    "Citavi's field with a space": field_list(" ADDIN CITAVI BIBLIOGRAPHY "),
    "Word's field": field_list(" BIBLIOGRAPHY \\l 1033 ", style="Bibliography"),
    "the style Bibliography": "".join(para(entry, "Bibliography") for entry in ENTRIES),
    "the style EndNote Bibliography": "".join(para(entry, "EndNoteBibliography")
                                              for entry in ENTRIES),  # fmt: skip
    "the style Bibliography by its French id": "".join(para(entry, "Bibliographie")
                                                       for entry in ENTRIES),  # fmt: skip
}


@pytest.mark.parametrize("kind", sorted(MARKED))
def test_a_list_its_field_or_style_marks_is_read_with_no_heading_over_it(
    tmp_path: Path, kind: str
) -> None:
    path = docx(tmp_path / "paper.docx", paper(MARKED[kind]))
    assert lists_of(path) == [list(ENTRIES)], kind


def test_a_simple_field_marks_its_paragraph_and_its_lines_are_one_entry(tmp_path: Path) -> None:
    """A simple field holds one paragraph: its list is found, and its entries, broken by
    line inside it as ONLYOFFICE writes Zotero's, are read as one paragraph, one entry
    (DESIGN.md, Known gaps)."""
    path = docx(tmp_path / "paper.docx", paper(simple_field_list("BIBLIOGRAPHY")))
    assert lists_of(path) == [[" ".join(ENTRIES)]]
    assert len(audit([path], None).references[0].entries) == 1


def test_a_field_whose_code_names_no_list_marks_none(tmp_path: Path) -> None:
    """A citation's field, a link's and a field of another name around the same paragraphs
    mark no list: they are read as before, as text."""
    for code in (' ADDIN ZOTERO_ITEM CSL_CITATION {"citationItems":[]} ',
                 ' HYPERLINK "https://example.org" ', " ADDIN EN.CITE ", " TOC \\o "):
        path = docx(tmp_path / "paper.docx", paper(field_list(code)))
        assert lists_of(path) == [], code


def test_a_field_that_never_ends_marks_no_list(tmp_path: Path) -> None:
    """Where the field does not end, nothing says where its list does: none is guessed."""
    listed = field_list(" ADDIN ZOTERO_BIBL CSL_BIBLIOGRAPHY ").replace(_END, "")
    path = docx(tmp_path / "paper.docx", paper(listed, after=para("The study was funded.")))
    assert lists_of(path) == []


def test_a_list_ends_where_its_field_ends(tmp_path: Path) -> None:
    """What follows the field in no heading is the paper's text, not the list's: a note on
    the data and its number are read as text (Basile, 2026-12-14: the exact end)."""
    after = para("Data were extracted on 3 March 2024; 87 reports were withdrawn.")
    for listed in (field_list(ZOTERO, style="Bibliography"), field_list(ZOTERO, end_apart=True),
                   control_list("MENDELEY_BIBLIOGRAPHY")):
        path = docx(tmp_path / "paper.docx", paper(listed, after=after))
        assert lists_of(path) == [list(ENTRIES)]


def test_a_style_s_list_goes_on_over_an_empty_paragraph_and_ends_at_the_text(
    tmp_path: Path
) -> None:
    """An empty paragraph between two entries in the style is inside the run; a paragraph of
    text in another style ends it."""
    listed = (para(ENTRIES[0], "Bibliography") + para("") + para(ENTRIES[1], "Bibliography")
              + para(ENTRIES[2], "Bibliography") + para("Funding: none.")
              + para("4. Stray entry styled apart. Lancet. 2019;393:100-10.", "Bibliography"))
    path = docx(tmp_path / "paper.docx", paper(listed))
    assert lists_of(path) == [list(ENTRIES),
                              ["4. Stray entry styled apart. Lancet. 2019;393:100-10."]]


def test_marking_a_list_moves_no_line(tmp_path: Path) -> None:
    """The text is read line for line as before: the field's empty paragraph is folded as
    any empty paragraph is, and no mark keeps it."""
    plain = docx(tmp_path / "plain.docx", paper("".join(para(e) for e in ENTRIES) + para("")
                                                + para("") + para("Figure 1. Reports.")))
    marked = docx(tmp_path / "marked.docx",
                  paper(field_list(ZOTERO, style="Bibliography", end_apart=True) + para("")
                        + para("Figure 1. Reports.")))
    assert read_docx_text(marked).body == read_docx_text(plain).body


def test_a_list_inside_a_table_or_a_text_box_is_not_marked(tmp_path: Path) -> None:
    cell = "".join(para(entry, "Bibliography") for entry in ENTRIES)
    table = f"<w:tbl><w:tr><w:tc>{cell}</w:tc></w:tr></w:tbl>"
    field = field_list(ZOTERO, style="Bibliography")
    box = ('<w:p><w:r><w:pict><v:shape xmlns:v="urn:schemas-microsoft-com:vml"><v:textbox>'
           f"<w:txbxContent>{field}</w:txbxContent></v:textbox></v:shape></w:pict></w:r></w:p>")
    for name, inside in (("table", table), ("text box", box)):
        path = docx(tmp_path / f"{name}.docx", paper(inside))
        assert lists_of(path) == [], name


def test_a_style_is_read_by_word_s_id_only_where_the_document_defines_none_so(
    tmp_path: Path
) -> None:
    """A style whose id is "Bibliography" and whose name is another sets no list; with no
    styles part, Word's id is read (review of #1086)."""
    other = STYLES.replace('w:styleId="Bibliography"><w:name w:val="Bibliography"/>',
                           'w:styleId="Bibliography"><w:name w:val="Body Text"/>')
    listed = "".join(para(entry, "Bibliography") for entry in ENTRIES)
    assert lists_of(docx(tmp_path / "other.docx", paper(listed), styles=other)) == []
    assert lists_of(docx(tmp_path / "none.docx", paper(listed), styles="")) == [list(ENTRIES)]


# ---------------------------------------------------------------- a heading and a field


def test_a_heading_s_list_is_read_as_before_with_a_field_inside_it(tmp_path: Path) -> None:
    """The probe's paper with its "References" heading: the list is the heading's, from the
    heading, as it was without the field (Basile, 2026-12-14: the heading stands)."""
    bare = docx(tmp_path / "bare.docx", paper("".join(para(e) for e in ENTRIES), heading=True,
                                              after=para("Appendix", "Heading1")))
    fielded = docx(tmp_path / "fielded.docx",
                   paper(field_list(ZOTERO, style="Bibliography"), heading=True,
                         after=para("Appendix", "Heading1")))
    assert lists_of(fielded) == lists_of(bare) == [["References", *ENTRIES]]
    before = docx_bibliography_spans(read_docx_text(bare))
    assert docx_bibliography_spans(read_docx_text(fielded)) == before


def test_the_field_carries_a_heading_s_list_on_past_where_it_stopped(tmp_path: Path) -> None:
    """An entry in a heading style that no rule reads as an entry ended the heading's list
    there, and the entries after it were read as text: the field marks them, and they go on
    the list, joined to it."""
    entries = [ENTRIES[0], ENTRIES[1], "Untitled conference talk", ENTRIES[2]]
    body = field_list(ZOTERO, entries, style="Bibliography").split("</w:p>")
    body[2] = body[2].replace('<w:pStyle w:val="Bibliography"/>',
                              '<w:pStyle w:val="Heading1"/>')
    listed = "</w:p>".join(body)
    path = docx(tmp_path / "paper.docx", paper(listed, heading=True,
                                               after=para("Appendix", "Heading1")))
    assert lists_of(path) == [["References", *entries]]


# ---------------------------------------------------------------- what the audit says


def test_the_audit_counts_the_entries_and_names_what_marks_the_list(tmp_path: Path) -> None:
    path = docx(tmp_path / "paper.docx", paper(field_list(ZOTERO, style="Bibliography")))
    report = audit([path], None)
    (census,) = report.references
    assert [entry.number for entry in census.entries] == [1, 2, 3]
    assert not census.note
    (said,) = [notice for notice in report.not_audited if "reference list" in str(notice)]
    assert "read as the reference list Zotero's bibliography field marks" in str(said), said


def test_the_audit_names_the_style_where_the_style_alone_marks_the_list(tmp_path: Path) -> None:
    listed = "".join(para(entry, "Bibliography") for entry in ENTRIES)
    report = audit([docx(tmp_path / "paper.docx", paper(listed))], None)
    (said,) = [notice for notice in report.not_audited if "reference list" in str(notice)]
    assert 'read as the reference list the style "Bibliography" marks' in str(said), said
    assert len(report.references[0].entries) == 3


def test_the_text_after_the_list_is_read_and_the_list_is_cut(tmp_path: Path) -> None:
    """The list's own numbers go uncompared, and the text after its end is read: the 87
    of a note after the field is a number of the paper."""
    from manuscript_guard.audit import read_paper

    after = para("Data were extracted in 2024; 87 reports were withdrawn.")
    path = docx(tmp_path / "paper.docx", paper(field_list(ZOTERO, style="Bibliography"),
                                               after=after))
    text, _spans, _tables, _original, _numbered = read_paper(path)
    assert "87 reports were withdrawn" in text
    assert "Ward NC" not in text


def test_a_supplement_s_list_is_found_by_its_field_too(tmp_path: Path) -> None:
    """The paper and its supplement, audited together: the supplement's list under no
    heading is read as the paper's is (the supplement follows the same rules)."""
    main = docx(tmp_path / "paper.docx", paper("".join(para(e) for e in ENTRIES), heading=True))
    supplement_entries = ("1. Example A, Example B. Supplementary methods. BMJ. 2020;368:m1.",
                          "2. Example C. Sensitivity analyses. Lancet. 2021;397:200-10.")
    supplement = docx(tmp_path / "supplement.docx",
                      para("Supplementary methods", "Heading1")
                      + para("Table S1 lists the sensitivity analyses [1, 2].")
                      + field_list(" ADDIN EN.REFLIST ", supplement_entries,
                                   style="EndNoteBibliography"))  # fmt: skip
    report = audit([main, supplement], None)
    counted = {census.path.name: len(census.entries) for census in report.references}
    assert counted == {"paper.docx": 3, "supplement.docx": 2}


# ---------------------------------------------------------------- the Markdown G14 and init read


@needs_pandoc
def test_the_conversion_makes_a_references_heading_over_the_list(tmp_path: Path) -> None:
    from manuscript_guard.from_word import convert, what_was_done

    path = docx(tmp_path / "paper.docx", paper(field_list(ZOTERO, style="Bibliography"),
                                               after=para("Appendix", "Heading1")
                                               + para("The WHO coded 45 reactions.")))
    converted = convert(path)
    lines = converted.text.split("\n")
    first = next(at for at, line in enumerate(lines) if line.startswith("1\\. Ward NC")
                 or line.startswith("1. Ward NC"))  # fmt: skip
    above = [line for line in lines[:first] if line.strip()]
    assert above[-1] == "# References", above[-3:]
    assert converted.references_headings == ("Zotero's bibliography field",)
    said = what_was_done(path, converted)
    assert ('a heading "References" was made over the reference list Zotero\'s bibliography '
            "field marks") in said, said


@needs_pandoc
def test_the_conversion_makes_no_second_heading_over_a_list_under_one(tmp_path: Path) -> None:
    from manuscript_guard.from_word import convert

    path = docx(tmp_path / "paper.docx", paper(field_list(ZOTERO, style="Bibliography"),
                                               heading=True))
    converted = convert(path)
    assert converted.text.count("# References") == 1
    assert converted.references_headings == ()


@needs_pandoc
def test_the_conversion_makes_no_heading_where_the_first_entry_is_not_one_block(
    tmp_path: Path
) -> None:
    """The list's first paragraph stands twice in the paper, quoted in its text too: where
    pandoc's reading holds it as no one block, no heading is guessed, and that is said."""
    from manuscript_guard.from_word import FIRST_IN_SEVERAL, convert, what_was_done

    body = (para("Introduction", "Heading1") + para(ENTRIES[0]) + para("Methods", "Heading1")
            + para(METHODS) + field_list(ZOTERO, style="Bibliography"))
    path = docx(tmp_path / "paper.docx", body)
    converted = convert(path)
    assert "# References" not in converted.text
    assert converted.references_unplaced == (("Zotero's bibliography field", FIRST_IN_SEVERAL),)
    assert _written(converted.text) == [ENTRIES[0], *ENTRIES]
    said = what_was_done(path, converted)
    assert ("no heading was made over the reference list Zotero's bibliography field marks, "
            f"which no heading names: {FIRST_IN_SEVERAL}; put a heading") in said, said


@needs_pandoc
def test_the_conversion_makes_no_heading_where_the_last_entry_is_not_one_block(
    tmp_path: Path
) -> None:
    """The list's last paragraph is quoted in the text after it: from the first entry's block
    on, its words are in two blocks, so no last block is guessed and no heading made; the
    list is written as text under the heading before it, as `main` writes it, and why none
    was made is said (round 2 of #1086)."""
    from manuscript_guard.from_word import LAST_NOT_ONE, convert, what_was_done

    path = docx(tmp_path / "paper.docx", paper(field_list(ZOTERO, style="Bibliography"),
                                               after=para(ENTRIES[-1])))
    converted = convert(path)
    assert "# References" not in converted.text
    assert converted.references_unplaced == (("Zotero's bibliography field", LAST_NOT_ONE),)
    assert converted.unheaded_lines == ()
    assert _written(converted.text)[:3] == list(ENTRIES)
    said = what_was_done(path, converted)
    assert f"which no heading names: {LAST_NOT_ONE}; put a heading" in said, said


@needs_pandoc
def test_the_conversion_says_a_simple_field_s_list_pandoc_writes_none_of(
    tmp_path: Path
) -> None:
    """pandoc writes nothing of a simple field's text: no heading is made, and init says the
    Markdown lacks the list rather than asking for a heading over it (round 2 of #1086)."""
    from manuscript_guard.from_word import DROPPED, convert, what_was_done

    path = docx(tmp_path / "paper.docx", paper(simple_field_list(" BIBLIOGRAPHY ")))
    converted = convert(path)
    assert "Ward NC" not in converted.text
    assert converted.references_unplaced == (("Word's bibliography field", DROPPED),)
    said = what_was_done(path, converted)
    assert f"which no heading names: {DROPPED}\n" in said + "\n", said
    assert "Word's bibliography field marks, which no heading names: " + DROPPED + ";" not in said


def _written(text: str) -> list[str]:
    """The lines of Markdown that hold one of `ENTRIES`, as written, its stop unescaped."""
    lines = [line.replace("\\.", ".") for line in text.split("\n")]
    return [line for line in lines if any(line.endswith(entry[-12:]) for entry in ENTRIES)]


#: The reviewer's probe (round 1 of #1086): a sentence between the field's end and the next
#: heading, and one under that heading.
AFTER = (para("Of these, the KRBV coded 87 reports.") + para("Appendix", "Heading1")
         + para("The WHO coded 45 reactions."))  # fmt: skip
INITIALS = ("NC", "GF", "RH", "PD", "BS", "JJ", "RL")


@needs_pandoc
def test_the_conversion_makes_no_heading_where_text_follows_the_list(tmp_path: Path) -> None:
    """A heading over the list would put the sentence after it under "References", which
    `check` passes over: none is made, what follows is said, and the list's lines are given
    for the audit to leave unread (Basile, 2026-12-14, "No heading there")."""
    from manuscript_guard.from_word import LIST_ENDS, LIST_OPENS, convert, what_was_done

    path = docx(tmp_path / "paper.docx", paper(field_list(ZOTERO, style="Bibliography"),
                                               after=AFTER))
    converted = convert(path)
    assert "# References" not in converted.text
    assert LIST_OPENS not in converted.text and LIST_ENDS not in converted.text
    assert converted.references_headings == ()
    assert converted.references_followed == (
        ("Zotero's bibliography field", 1, "Of these, the KRBV coded 87 reports.", True),)
    lines = converted.text.split("\n")
    ((start, end),) = converted.unheaded_lines
    listed = [line for line in lines[start:end] if line.strip()]
    assert [line.replace("\\.", ".") for line in listed] == list(ENTRIES), listed
    assert "KRBV" not in "".join(lines[start:end]) and "KRBV" in lines[end], lines[end:]
    said = what_was_done(path, converted)
    assert ("no heading was made over the reference list Zotero's bibliography field marks, "
            'which no heading names: text follows it, from "Of these, the KRBV coded 87 '
            "reports.\", up to the next heading at the level of the text's top headings") in said


@needs_pandoc
def test_the_audit_reads_the_text_after_a_list_no_heading_was_made_over(
    tmp_path: Path
) -> None:
    """G14 reads the sentence between the field's end and the next heading, and the one
    under it, and not the list: KRBV and WHO are asked about, the initials are not, and
    KRBV is placed where the paper has it (round 1 of #1086)."""
    from manuscript_guard.auditing.gates import run_gates
    from manuscript_guard.from_word import convert

    path = docx(tmp_path / "paper.docx", paper(field_list(ZOTERO, style="Bibliography"),
                                               after=AFTER))
    run = run_gates(path)
    undefined = [f for f in run.language if f.code == "abbreviation-undefined"]
    asked = " ".join(f.message for f in undefined)
    assert "KRBV" in asked and "WHO" in asked, asked
    assert not set(INITIALS) & set(re.findall(r"[A-Z]{2,}", asked)), asked
    lines = convert(path).text.split("\n")
    placed = [f.line for f in undefined if "KRBV" in f.message]
    assert placed and all("KRBV" in lines[line - 1] for line in placed), placed


#: The reviewer's probe of round 2 of #1086: a section one level deeper than the text's top
#: headings straight after the list, which falls under a heading over the list.
DEEPER = para("Sensitivity analysis", "Heading2") + para("The KRBV recoded 87 reports.")


@needs_pandoc
def test_a_deeper_section_after_the_list_is_text_that_follows_it(tmp_path: Path) -> None:
    """A level-2 section after the list in a paper of level-1 sections: a "# References" over
    the list would hold it, and G14 would pass over it with the list. No heading is made, the
    section is said to follow, and the audit asks about its KRBV and not the initials (round 2
    of #1086)."""
    from manuscript_guard.auditing.gates import run_gates
    from manuscript_guard.from_word import convert, what_was_done

    path = docx(tmp_path / "paper.docx", paper(field_list(ZOTERO, style="Bibliography"),
                                               after=DEEPER))
    converted = convert(path)
    assert "# References" not in converted.text
    assert "## Sensitivity analysis" in converted.text
    assert converted.references_followed == (
        ("Zotero's bibliography field", 2, "Sensitivity analysis", False),)
    assert 'from "Sensitivity analysis", up to the end of the text' in what_was_done(
        path, converted)
    asked = " ".join(f.message for f in run_gates(path).language
                     if f.code == "abbreviation-undefined")  # fmt: skip
    assert "KRBV" in asked, asked
    assert not set(INITIALS) & set(re.findall(r"[A-Z]{2,}", asked)), asked


_NUMBERING = (
    f"<w:numbering {NS}>"
    + "".join(f'<w:abstractNum w:abstractNumId="{n}"><w:lvl w:ilvl="0"><w:start w:val="1"/>'
              '<w:numFmt w:val="decimal"/><w:lvlText w:val="%1."/></w:lvl></w:abstractNum>'
              for n in (0, 1))
    + "".join(f'<w:num w:numId="{n + 1}"><w:abstractNumId w:val="{n}"/></w:num>' for n in (0, 1))
    + "</w:numbering>"
)


def _numbered(text: str, numbering: int, style: str | None = None) -> str:
    """A paragraph Word numbers in the count `numbering` of `_NUMBERING`."""
    shown = f'<w:pStyle w:val="{style}"/>' if style else ""
    return (f'<w:p><w:pPr>{shown}<w:numPr><w:ilvl w:val="0"/><w:numId w:val="{numbering}"/>'
            f"</w:numPr></w:pPr>{_run(text)}</w:p>")  # fmt: skip


def _with_numbering(path: Path) -> Path:
    """The .docx at `path` with `_NUMBERING` as its numbering part."""
    with zipfile.ZipFile(path) as archive:
        parts = {name: archive.read(name) for name in archive.namelist()}
    parts["word/numbering.xml"] = _NUMBERING.encode()
    parts["word/_rels/document.xml.rels"] = parts["word/_rels/document.xml.rels"].replace(
        b"</Relationships>", f'<Relationship Id="rId2" Type="{_TYPE}/numbering" '
        'Target="numbering.xml"/></Relationships>'.encode())
    with zipfile.ZipFile(path, "w") as archive:
        for name, part in parts.items():
            archive.writestr(name, part)
    return path


@needs_pandoc
def test_a_numbered_list_is_kept_apart_from_a_numbered_list_beside_it(tmp_path: Path) -> None:
    """A list in the style Word numbers, straight after a numbered list of the Methods and
    with text after it: pandoc writes `<!-- -->` between two lists that touch, so that Markdown
    reads two, and taking out the marks of where the reference list opens leaves it there,
    and the reference list's lines are its own (round 2 of #1086)."""
    from manuscript_guard.from_word import APART, convert

    methods = _numbered("We searched MEDLINE.", 1) + _numbered("We screened 412 reports.", 1)
    listed = "".join(_numbered(entry.split(". ", 1)[1], 2, "Bibliography") for entry in ENTRIES)
    body = (para("Introduction", "Heading1") + para(INTRODUCTION) + para("Methods", "Heading1")
            + methods + listed + _numbered("Of these, 87 were withdrawn.", 1)
            + para("Appendix", "Heading1") + para("The WHO coded 45 reactions."))
    converted = convert(_with_numbering(docx(tmp_path / "paper.docx", body)))
    lines = converted.text.split("\n")
    ((start, end),) = converted.unheaded_lines
    said = [line for line in lines if line.strip()]
    screened = said.index("2.  We screened 412 reports.")
    assert said[screened + 1] == APART, said
    assert said[screened + 2].startswith("1.  Ward NC"), said
    # Word numbers it on from the Methods' list, whose count it is in.
    assert said[screened + 5] == APART and said[screened + 6].startswith("3.  Of these"), said
    within = [line for line in lines[start:end] if line.strip()]
    assert len(within) == 3 and within[0].startswith("1.  Ward NC"), within


@needs_pandoc
def test_the_audit_asks_no_short_form_of_the_authors_initials(tmp_path: Path) -> None:
    from manuscript_guard.auditing.gates import run_gates

    for heading in (False, True):
        path = docx(tmp_path / f"paper{heading}.docx",
                    paper(field_list(ZOTERO, style="Bibliography"), heading=heading))
        run = run_gates(path)
        undefined = [f.message for f in run.language if f.code == "abbreviation-undefined"]
        assert undefined == [], (heading, undefined)
