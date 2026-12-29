"""`respond --word`: the response letter as a Word document.

The reviewers' words are set as they were written, the answers as the manuscript is, and a
letter that is not ready to be sent says so in itself, or is not written at a submission.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import NamedTuple

import pytest
import yaml

from manuscript_guard.build import response
from manuscript_guard.cli import main
from manuscript_guard.contracts import load_project

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
NEW = "A case was a first report of the drug with the event."
needs_pandoc = pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not installed")
#: A picture of one pixel.
PIXEL = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c6360"
    "000002000001e221bc330000000049454e44ae426082")  # fmt: skip


class Paragraph(NamedTuple):
    style: str
    text: str
    #: The words in italics, in bold, and in the colour of a mark.
    italic: str
    bold: str
    marked: str


def _letter(root: Path) -> Path:
    return root / "build" / "response-to-reviewers.docx"


def _paragraphs(document: Path) -> list[Paragraph]:
    with zipfile.ZipFile(document) as held:
        body = ET.fromstring(held.read("word/document.xml"))
    found = []
    for one in body.iter(f"{W}p"):
        style = one.find(f"{W}pPr/{W}pStyle")
        said = {"": "", "i": "", "b": "", "mark": ""}
        for run in one.iter(f"{W}r"):
            text = "".join({f"{W}t": part.text or "", f"{W}br": "\n"}.get(part.tag, "")
                           for part in run)  # fmt: skip
            said[""] += text
            for name in ("i", "b"):
                said[name] += text if run.find(f"{W}rPr/{W}{name}") is not None else ""
            named = run.find(f"{W}rPr/{W}rStyle")
            if named is not None and named.get(f"{W}val") == response.MARK_ID:
                said["mark"] += text
        found.append(Paragraph("" if style is None else style.get(f"{W}val", ""), *said.values()))
    return found


def _text(document: Path) -> str:
    return "\n".join(one.text for one in _paragraphs(document))


def _point(name: str, answer: str = "", comment: str | None = None, **more: object) -> dict:
    return {"id": name, "comment": comment or f"The words of {name}.", "response": answer, **more}


def _held(name: str, answer: str, comment: str | None = None) -> dict:
    """A point whose answer the check passes at a submission."""
    return _point(name, answer, comment, changed=[{"kind": "text", "quote": NEW}])


def _round(root: Path, *points: dict, reviewers: list[dict] | None = None) -> None:
    """Round 1 opened, one sentence then written in the paper, and these points."""
    assert main(["respond", str(root), "--open"]) == 0
    text = root / "manuscript" / "main.md"
    text.write_text(text.read_text(encoding="utf-8") + f"\n{NEW}\n", encoding="utf-8", newline="\n")
    note = root / "revision" / "round-1.yaml"
    document = yaml.safe_load(note.read_text(encoding="utf-8"))
    document["reviewers"] = reviewers or [{"id": "reviewer-1", "points": list(points)}]
    note.write_text(yaml.safe_dump(document, sort_keys=False, allow_unicode=True),
                    encoding="utf-8", newline="\n")  # fmt: skip


def _word(root: Path, *options: str) -> int:
    return main(["respond", str(root), "--word", *options])


# ------------------------------------------------------------------------- the words


def test_the_letter_in_text_has_the_words_it_had(project: Path) -> None:
    """Both letters are now made from the same parts. This one is written out, as `main` gave it
    before there was a Word letter."""
    from manuscript_guard.build.submission import response_letter

    _round(project, reviewers=[
        {"id": "editor", "points": [_point("E1", "Shortened.")]},
        {"id": "reviewer-2", "points": [
            _point("2.1", "We *now* say so.", "State the dose.\n\nAnd the unit.\n", changed=[
                {"kind": "text", "quote": NEW, "section": "Methods", "note": "one sentence"},
                {"kind": "results", "name": "ror.point"}]),
            _point("2.2"),
            _point("2.3", "We have not.", rebutted="It is out of scope."),
        ]},
    ])  # fmt: skip
    journal = load_project(project)[0].paper["target_journal"]
    assert response_letter(load_project(project)[0]) == f"""# Response to reviewers

## Round 1 — {journal}

We thank the reviewers for their comments. Each point is answered below, with what changed in \
the manuscript.

### Editor

**E1.** The words of E1.

Shortened.

### Reviewer 2

**2.1.** State the dose.

And the unit.

We *now* say so.

- The text now reads (Methods): “{NEW}” — one sentence
- Changed: results `ror.point`

**2.2.** The words of 2.2.

_No response recorded._

**2.3.** The words of 2.3.

We have not.

We have not made this change: It is out of scope.
"""


@needs_pandoc
def test_the_word_letter_holds_each_comment_its_answer_and_its_changes(
    project: Path, capsys
) -> None:
    _round(project, _held("1.1", "We *now* say so.", "State the case\ndefinition.\n\nWhich terms?"),
           _point("1.2", "We have not.", rebutted="It is out of scope."))  # fmt: skip
    capsys.readouterr()
    assert _word(project) == 0
    said = capsys.readouterr().out
    assert "wrote build/response-to-reviewers.md" in said
    assert "wrote build/response-to-reviewers.docx" in said
    found = _paragraphs(_letter(project))
    texts = [one.text for one in found]
    assert texts[0] == "Response to reviewers"
    assert [one.text for one in found if one.style == "Heading2"] == ["Reviewer 1"]
    comments = [one for one in found if one.style == response.COMMENT_ID]
    # A line the journal wrapped is one line, and a paragraph stays one.
    assert [one.text for one in comments] == ["1.1. State the case definition.", "Which terms?",
                                              "1.2. The words of 1.2."]  # fmt: skip
    # The comment is told from its answer: in italics, its number in bold and upright.
    assert comments[0].italic.strip() == "State the case definition."
    assert comments[0].bold == "1.1."
    # The answer is Markdown, as the paper is.
    answer = found[texts.index("We now say so.")]
    assert answer.italic == "now" and answer.style != response.COMMENT_ID
    assert f"The text now reads: “{NEW}”" in texts
    assert "We have not made this change: It is out of scope." in texts


@needs_pandoc
def test_the_reviewer_s_words_are_read_as_nothing_but_words(project: Path) -> None:
    words = (r"p<0.05 *in both* and [see 12](http://example.org/x.png) with ![a](b.png), $x_1$, "
             r"`code`, <LOD and >ULOQ, <!-- not hidden -->, \textbf{bold}, @smith2020, a_b_c, "
             "5 < 6 & 7, 1\\. ~~no~~ “quoted” — {{results.ror.point}} # and ^2^")  # fmt: skip
    listed = "The authors should:\n- state the dose;\n- state the unit;\n1. and\n(b) the route."
    _round(project, _held("1.1", "Done.", words), _held("1.2", "Done.", listed),
           _held("1.3", "Done.",
                 "# Major\n\n> quoted\n\n    four spaces\n\n---\n\n| a | b |"))  # fmt: skip
    assert _word(project) == 0
    comments = [one.text for one in _paragraphs(_letter(project))
                if one.style == response.COMMENT_ID]  # fmt: skip
    assert comments == [
        f"1.1. {words}",
        # An item of a list keeps the line its reviewer gave it.
        f"1.2. {listed}",
        "1.3. # Major", "> quoted", "four spaces", "---", "| a | b |",
    ]  # fmt: skip


@needs_pandoc
@pytest.mark.parametrize(
    ("answer", "printed"),
    [
        ("% of patients is now given.", "% of patients is now given."),
        ("Values <LOD and >ULOQ were kept.", "Values <LOD and >ULOQ were kept."),
        ("The pairs where a<b and c>d are left out.", "The pairs where a<b and c>d are left out."),
        ("So p<q and s>u, not i<var or u>v.", "So p<q and s>u, not i<var or u>v."),
        ("Pairs where a<br and c>d are left out.", "Pairs where a<br and c>d are left out."),
        ("<pre>one two three</pre>", "<pre>one two three</pre>"),
        ("```{=html}\n<p>one <b>two</b></p>\n```", "<p>one <b>two</b></p>"),
        ("```{=rst}\none *two*\n```", "one *two*"),
        (r"The macro \textbf{x} was removed.", r"The macro \textbf{x} was removed."),
        (r"The \LaTeX template, at \alpha level.", r"The \LaTeX template, at \alpha level."),
        ("Water, H<sub>2</sub>O.<!-- ask Ann -->", "Water, H2O."),
        ("One line<br>and another.", "One line\nand another."),
        ("We say so.\n\n---\nstage: two\n---\n\nAnd so.", "stage: two"),
        ("The ROR is {{results.ror.point}}.", "The ROR is "),
    ],
)
def test_no_word_of_an_answer_is_lost(project: Path, answer: str, printed: str) -> None:
    """Each but the last is one pandoc takes for its own and leaves out of a Word file."""
    _round(project, _held("1.1", answer), _held("1.2", "The next answer."))
    assert _word(project) in (0, 1)
    said = _text(_letter(project))
    assert printed in said and "The next answer." in said
    assert "{{" not in said and "ask Ann" not in said


@needs_pandoc
def test_a_page_break_of_word_s_own_is_kept_in_an_answer(project: Path) -> None:
    """A block that is marked as Word's is a block, where the letter's own words are in lines."""
    page = '```{=openxml}\n<w:p><w:r><w:br w:type="page"/></w:r></w:p>\n```'
    _round(project, _held("1.1", f"Before.\n\n{page}\n\nAfter."))
    assert _word(project) == 0
    with zipfile.ZipFile(_letter(project)) as held:
        assert b'<w:br w:type="page"/>' in held.read("word/document.xml")
    assert "Before." in _text(_letter(project)) and "After." in _text(_letter(project))


@needs_pandoc
@pytest.mark.parametrize("tag", [
    '<span class="x">', "<a href='http://example.org/a?b=c'>", "<td colspan=2>", "</p>", "<hr />",
    "<details open>", "<br>", "<BR />", '<br clear="all">',
])  # fmt: skip
def test_a_tag_of_a_text_is_not_printed(tag: str) -> None:
    """Each is a tag and nothing more, and an answer that has one prints no sign of it."""
    kept = response._Answers(frozenset()).kept([{"t": "RawInline", "c": ["html", tag]}])
    assert kept == ([{"t": "LineBreak"}] if tag[:3].lower() == "<br" else [])


@needs_pandoc
@pytest.mark.parametrize(
    "left_open",
    ["```\ncode with no end", "- an item\n\n    of a list", "::: note\nset apart", "<div>\nmore",
     "$$ x", "| a | b |\n|---|---|\n| 1 | 2 |", "We cite it.[^1]\n\n[^1]: The first note."],
    ids=["code", "list", "division", "html", "formula", "table", "footnote"],
)  # fmt: skip
def test_an_answer_ends_where_the_next_comment_begins(project: Path, left_open: str) -> None:
    second = "So is it.[^1]\n\n[^1]: The second note." if "[^1]" in left_open else "Second."
    _round(project, _held("1.1", left_open), _held("1.2", second, "The second comment."))
    assert _word(project) in (0, 1)
    found = _paragraphs(_letter(project))
    at = [one.text for one in found].index("1.2. The second comment.")
    assert found[at].style == response.COMMENT_ID
    after = next(one.text for one in found[at + 1 :] if one.text)
    assert after.startswith(second.split("[")[0])
    if "[^1]" in left_open:
        with zipfile.ZipFile(_letter(project)) as held:
            notes = held.read("word/footnotes.xml").decode("utf-8")
        assert "The first note." in re.sub("<[^>]+>", "", notes)
        assert "The second note." in re.sub("<[^>]+>", "", notes)


@needs_pandoc
def test_a_work_an_answer_cites_is_printed_and_listed(project: Path, capsys) -> None:
    bib = project / "literature" / "references.bib"
    key = re.search(r"@\w+\{([^,\s]+),", bib.read_text(encoding="utf-8"))[1]
    _round(project, _held("1.1", f"As reported before [@{key}], and by others [@nobody1999]."))
    capsys.readouterr()
    assert _word(project) == 0
    said = capsys.readouterr().out
    text = _text(_letter(project))
    assert f"@{key}" not in text and "Works cited in this letter" in text
    # A work the library has no entry for is printed as it was typed, and said.
    assert "[@nobody1999]" in text and "nobody1999" in said and key not in said


@needs_pandoc
def test_a_letter_that_cites_nothing_ends_with_its_last_answer(project: Path) -> None:
    _round(project, _held("1.1", "Done."))
    assert _word(project) == 0
    assert "Works cited" not in _text(_letter(project))


@needs_pandoc
def test_a_picture_of_an_answer_is_in_the_letter(project: Path) -> None:
    (project / "revision").mkdir(exist_ok=True)
    (project / "revision" / "extra.png").write_bytes(PIXEL)
    _round(project, _held("1.1", "See the plot.\n\n![A plot for the reviewer](revision/extra.png)"))
    assert _word(project) == 0
    with zipfile.ZipFile(_letter(project)) as held:
        pictures = [held.read(name) for name in held.namelist() if name.startswith("word/media/")]
    assert pictures == [PIXEL]


@needs_pandoc
def test_a_picture_on_the_web_is_refused_and_not_fetched(project: Path, capsys) -> None:
    _round(project, _held("1.1", "![a plot](https://example.org/plot.png)"))
    capsys.readouterr()
    assert _word(project) == 2
    assert "https://example.org/plot.png" in capsys.readouterr().err
    assert not _letter(project).exists()
    # The letter in text is written all the same.
    assert (project / "build" / "response-to-reviewers.md").is_file()


@needs_pandoc
def test_a_picture_that_is_not_there_is_said(project: Path, capsys) -> None:
    _round(project, _held("1.1", "See it.\n\n![a plot](revision/none.png)"))
    capsys.readouterr()
    _word(project)
    assert "revision/none.png" in capsys.readouterr().out


# ------------------------------------------------- what no document that is sent may hold

INVISIBLE = chr(0x200B)


def _reviewed_blind(root: Path) -> None:
    from manuscript_guard.gates.journal import profile_path

    paper = load_project(root)[0]
    profile = profile_path(paper, paper.target_journal)
    held = yaml.safe_load(profile.read_text(encoding="utf-8"))
    profile.write_text(yaml.safe_dump({**held, "blinding": "double"}), encoding="utf-8")


@needs_pandoc
@pytest.mark.parametrize(("answer", "says"), [
    ("Ada Example read each report again.", "Ada Example"),
    (f"The dose is sta{INVISIBLE}ted.", "U+200B inside the word"),
])  # fmt: skip
def test_a_letter_is_held_to_what_a_built_paper_is(
    project: Path, capsys, answer: str, says: str
) -> None:
    """It goes to the reviewers too, who are not to know the authors where the review is blind."""
    from manuscript_guard.build import assemble_pack

    _reviewed_blind(project)
    _round(project, _held("1.1", answer))
    capsys.readouterr()
    assert _word(project) == 1
    out = capsys.readouterr().out
    assert says in out and "wrote build/response-to-reviewers.docx" in out
    assert _letter(project).is_file()
    assert _word(project, "--submission") == 1
    out = capsys.readouterr().out
    assert says in out and "wrote build/response-to-reviewers.docx" not in out
    assert not _letter(project).exists()

    paper = project / "build" / "manuscript.docx"
    paper.write_bytes(b"PK\x03\x04 placeholder")
    pack = assemble_pack(load_project(project)[0], paper)
    assert response.DOCUMENT not in {path.name for path in pack.files}
    (said,) = [one for one in pack.notes if response.DOCUMENT in one]
    assert says in said and "is not packed" in said


@needs_pandoc
@pytest.mark.parametrize("comment", [
    "The work of Ada Example (2020) should be cited.",
    "The work of Ada\nExample (2020) should be cited.",
    f"The work of Ada Exa{INVISIBLE}mple (2020) should be cited.",
])  # fmt: skip
def test_a_reviewer_who_names_an_author_does_not_stop_the_letter(
    project: Path, capsys, comment: str
) -> None:
    """Reviewers do ask for the authors' own work, and their words are not the authors' to change:
    the letter is written, and the command says where the name is."""
    _reviewed_blind(project)
    _round(project, _held("1.1", "Done."), _held("1.2", "It is cited now.", comment))
    capsys.readouterr()
    assert _word(project, "--submission") == 0
    said = capsys.readouterr().out
    assert "'Ada Example' is in a reviewer's comment of response-to-reviewers.docx" in said
    assert "is in the text of" not in said and "take it out of the manuscript" not in said
    assert " ".join(comment.replace(INVISIBLE, "").split()) in _text(_letter(project))


ASKED = "The work of Ada Example (2020) should be cited."


@needs_pandoc
@pytest.mark.parametrize("answer", [
    "Ada Example is cited.",
    # In the look of a comment, which is the look and not whose words they are.
    '::: {custom-style="Reviewer Comment"}\nAda Example is cited.\n:::',
    '::: {custom-style="reviewer comment"}\nAda Example is cited.\n:::',
    '```{=openxml}\n<w:p><w:pPr><w:pStyle w:val="ReviewerComment"/></w:pPr>'
    "<w:r><w:t>Ada Example is cited.</w:t></w:r></w:p>\n```",
])  # fmt: skip
def test_an_author_named_in_an_answer_stops_the_letter(
    project: Path, capsys, answer: str
) -> None:
    """Also where a comment has the name, and says which of the two is the authors' to change."""
    _reviewed_blind(project)
    _round(project, _held("1.1", "Done."), _held("1.2", answer, ASKED))
    capsys.readouterr()
    assert _word(project, "--submission") == 1
    said = capsys.readouterr().out
    assert "'Ada Example' is in the text of response-to-reviewers.docx" in said
    assert "'Ada Example' is in a reviewer's comment of response-to-reviewers.docx" in said
    assert not _letter(project).exists()


@needs_pandoc
@pytest.mark.parametrize("comment", [
    "State it for Ada\n\nExample two is not given.",
    "The re\N{SOFT HYPHEN}port of Ada Exam\N{SOFT HYPHEN}ple, of non\N{NON-BREAKING HYPHEN}cases.",
    "The work of:\n- Ada Example\n- others",
])  # fmt: skip
def test_a_comment_is_known_whatever_its_lines_and_hyphens(
    project: Path, capsys, comment: str
) -> None:
    """pandoc makes a mark of Word's own of a hyphen that a page's text brings."""
    _reviewed_blind(project)
    _round(project, _held("1.1", "Done.", comment))
    capsys.readouterr()
    assert _word(project, "--submission") == 0, capsys.readouterr()
    said = capsys.readouterr().out
    assert "'Ada Example' is in a reviewer's comment of" in said and "is in the text" not in said


@needs_pandoc
def test_no_name_is_made_of_an_answer_and_the_words_beside_it(project: Path, capsys) -> None:
    """A comment that ends on "group A." before an answer that opens on "Example" names nobody,
    nor do two answers with a comment between them."""
    _reviewed_blind(project)
    ends = [{"kind": "text", "quote": NEW, "note": "as in group A."}]
    _round(project, _point("1.1", "Example one is given.", "Show it for group A.", changed=ends),
           _held("1.2", "Example two is given."))  # fmt: skip
    capsys.readouterr()
    assert _word(project, "--submission") == 0, capsys.readouterr()
    said = capsys.readouterr().out
    assert "'Ada Example'" not in said
    assert "'Example', an author's family name, stands alone in the text of" in said


@needs_pandoc
def test_a_work_of_the_authors_own_is_cited_in_a_blind_letter(project: Path, capsys) -> None:
    """The works at the end are a reference list, which the check of the paper passes over too."""
    _reviewed_blind(project)
    library = project / "literature" / "references.bib"
    library.write_text(library.read_text(encoding="utf-8") + (
        "\n@article{own2020, author={Example, Ada}, year={2020}, title={An earlier paper}}\n"),
        encoding="utf-8")  # fmt: skip
    _round(project, _held("1.1", "As shown before [@own2020]."))
    assert _word(project, "--submission") == 0, capsys.readouterr()
    assert "Example, Ada. 2020." in _text(_letter(project))


@needs_pandoc
def test_a_character_no_one_sees_in_a_comment_is_left_out(project: Path, capsys) -> None:
    """A page's text pasted from a browser holds some. The comment prints as it did, and the
    author is not asked to clean the reviewer's words."""
    family = "\N{WOMAN}\N{ZERO WIDTH JOINER}\N{GIRL}"
    _round(project, _held("1.1", "Done.", f"Sta{INVISIBLE}te the do{INVISIBLE}se {family}."))
    assert _word(project, "--submission") == 0, capsys.readouterr()
    assert f"State the dose {family}." in _text(_letter(project))


# --------------------------------------------------------------- a letter not yet ready


@needs_pandoc
def test_a_letter_with_no_answer_to_a_point_says_so_in_itself(project: Path, capsys) -> None:
    _round(project, _held("1.1", "Done."), _point("1.2"))
    capsys.readouterr()
    _word(project)
    found = _paragraphs(_letter(project))
    marks = [one.marked for one in found if one.marked]
    assert marks == ["Draft, not to be sent: 1 of 2 points is not answered yet.",
                     "Not answered yet."]  # fmt: skip
    # Where the mark stands: at the head, and under the comment with no answer.
    assert found[1].marked == marks[0]
    assert found[-2].text == "1.2. The words of 1.2." and found[-1].marked == marks[1]
    assert "Draft, not to be sent: 1 of 2 points" in capsys.readouterr().out


@needs_pandoc
def test_a_letter_whose_answer_does_not_hold_says_so_in_itself(project: Path) -> None:
    _round(project, _held("1.1", "Done."),
           _point("1.2", "Added.", changed=[{"kind": "text", "quote": "Never written."}]),
           _point("1.3", "Changed."), _point("1.4"))  # fmt: skip
    _word(project)
    found = _paragraphs(_letter(project))
    marks = [one.marked for one in found if one.marked]
    refused = "The check refuses this answer."
    assert marks == [
        "Draft, not to be sent: 1 of 4 points is not answered yet, and the check refuses 2 "
        "answers.", refused, refused, "Not answered yet."]  # fmt: skip
    # Beside the answer it is about, after its changes.
    texts = [one.text for one in found]
    assert texts[texts.index("The text now reads: “Never written.”") + 1] == refused


@needs_pandoc
def test_a_letter_that_is_ready_holds_no_mark(project: Path) -> None:
    _round(project, _held("1.1", "Done."))
    assert _word(project) == 0
    found = _paragraphs(_letter(project))
    assert not any(one.marked for one in found) and "Draft" not in _text(_letter(project))


@needs_pandoc
def test_a_letter_that_is_not_ready_is_not_written_at_a_submission(project: Path, capsys) -> None:
    _round(project, _held("1.1", "Done."), _point("1.2"))
    assert _word(project) == 0
    assert _letter(project).is_file()
    capsys.readouterr()
    assert _word(project, "--submission") == 1
    said = capsys.readouterr().out
    assert "1 of 2 points is not answered yet" in said and "not written" in said
    # Nor is the one written before left there to be sent.
    assert not _letter(project).exists()


@needs_pandoc
def test_what_g2_alone_refuses_is_not_written_at_a_submission_either(
    project: Path, capsys
) -> None:
    """A number typed in an answer is G2's to find, and `respond` prints G13."""
    _round(project, _held("1.1", "The ratio is now 7.31."))
    capsys.readouterr()
    assert _word(project, "--submission") == 1
    assert "the check refuses 1 answer" in capsys.readouterr().out
    assert not _letter(project).exists()


#: Answers that hold something and print no word of it.
BLANK = ["<!-- ask Ann about the dose -->", "<!-- ask Ann -->\n\n<!-- and Bob -->", "&nbsp;", "---",
         "[a]: Smith et al. say so", "<p></p>", "[](http://example.org)",
         '```{=openxml}\n<w:p><w:r><w:br w:type="page"/></w:r></w:p>\n```']  # fmt: skip


@needs_pandoc
@pytest.mark.parametrize("answer", BLANK)
def test_an_answer_that_prints_nothing_is_no_answer(project: Path, answer: str, capsys) -> None:
    """The check reads its file and passes it; the reviewer would read a comment and no reply."""
    _round(project, _held("1.1", answer), _held("1.2", "Done."))
    capsys.readouterr()
    assert _word(project) == 0
    draft = "Draft, not to be sent: 1 answer prints nothing."
    assert draft in capsys.readouterr().out
    found = _paragraphs(_letter(project))
    assert [one.marked for one in found if one.marked] == [draft, "Not answered yet."]
    at = [one.text for one in found].index("1.1. The words of 1.1.")
    assert found[at + 1].marked == "Not answered yet."
    assert _word(project, "--submission") == 1
    said = capsys.readouterr().out
    assert "was not written: 1 answer prints nothing" in said
    assert "wrote build/response-to-reviewers.docx" not in said
    assert not _letter(project).exists()


@needs_pandoc
@pytest.mark.parametrize("reason", [BLANK[0], BLANK[1], "&nbsp;", "<p></p>"])
def test_a_reason_that_prints_nothing_is_no_sentence_with_no_end(
    project: Path, reason: str, capsys
) -> None:
    """The letter said "We have not made this change: " and stopped."""
    _round(project, _point("1.1", "We disagree.", rebutted=reason),
           _point("1.2", "Nor here.", rebutted=f"It is out of scope.{reason}"))  # fmt: skip
    capsys.readouterr()
    assert _word(project) == 0
    assert "Draft, not to be sent: 1 answer prints nothing." in capsys.readouterr().out
    said = [one.text for one in _paragraphs(_letter(project))]
    at = said.index("We disagree.")
    assert said[at + 1] == "Not answered yet."
    assert [one.strip() for one in said if "We have not made" in one] == [
        "We have not made this change: It is out of scope."]  # fmt: skip
    assert _word(project, "--submission") == 1
    assert not _letter(project).exists()


@needs_pandoc
@pytest.mark.parametrize("after", ["", "\n<!-- reason? -->", "<!-- reason? -->", "&nbsp;"])
def test_an_answer_that_is_the_letter_s_own_words_alone_is_none(
    project: Path, after: str, capsys
) -> None:
    """Typed as the answer itself, and its reason never written."""
    _round(project, _held("1.1", f"We have not made this change:{after}"))
    capsys.readouterr()
    assert _word(project, "--submission") == 1
    assert "was not written: 1 answer prints nothing" in capsys.readouterr().out
    assert not _letter(project).exists()


@needs_pandoc
def test_an_answer_that_begins_as_the_letter_s_own_words_do_is_an_answer(project: Path) -> None:
    """Its first words are the author's own, one of them joined to the reason."""
    _round(project, _held("1.1", "We have not made this change:impossible."))
    assert _word(project, "--submission") == 0
    assert "We have not made this change:impossible." in _text(_letter(project))


@needs_pandoc
def test_an_answer_that_prints_nothing_is_counted_beside_those_there_are_not(
    project: Path, capsys
) -> None:
    _round(project, _held("1.1", BLANK[0]), _held("1.2", BLANK[1]), _point("1.3"))
    capsys.readouterr()
    assert _word(project) == 0
    says = "1 of 3 points is not answered yet, and 2 answers print nothing."
    assert says in capsys.readouterr().out
    assert _paragraphs(_letter(project))[1].marked.endswith(says)


@needs_pandoc
@pytest.mark.parametrize("answer", [
    "![a plot](figures/plot.png)", "$x_1$", "`code`", "```\ncode\n```", "[@held2020]",
    "| a |\n|---|\n| 1 |", "So.<!-- ask -->",
    "```{=openxml}\n<w:p><w:r><w:t>So.</w:t></w:r></w:p>\n```",
])  # fmt: skip
def test_an_answer_that_prints_something_is_an_answer(answer: str) -> None:
    read = response._asked(shutil.which("pandoc"), answer)["blocks"]
    assert response._says(response._Answers(frozenset({"held2020"})).kept(read))


@needs_pandoc
def test_a_letter_that_is_ready_is_written_at_a_submission(project: Path) -> None:
    _round(project, _held("1.1", "Done."))
    assert _word(project, "--submission") == 0
    assert "Done." in _text(_letter(project))


# ------------------------------------------------------------------------ the command


def test_there_is_no_word_letter_with_no_round(project: Path, capsys) -> None:
    assert _word(project) == 1
    assert "no revision rounds" in capsys.readouterr().out
    assert not _letter(project).exists()


def test_a_note_that_is_no_round_is_not_made_a_letter_of(project: Path, capsys) -> None:
    _round(project, _held("1.1", "Done."))
    note = project / "revision" / "round-1.yaml"
    note.write_text(note.read_text(encoding="utf-8").replace("round: 1", "round: one"),
                    encoding="utf-8")  # fmt: skip
    capsys.readouterr()
    assert _word(project) == 1
    assert "revision/round-1.yaml" in capsys.readouterr().out
    assert not _letter(project).exists()


@pytest.mark.parametrize("other", [["--open"], ["--sent", "."], ["--from", "x.docx"]])
def test_the_word_letter_is_not_asked_for_with_a_round_to_open(
    project: Path, capsys, other: list[str]
) -> None:
    assert _word(project, *other) == 2
    assert other[0] in capsys.readouterr().err
    assert not (project / "revision").exists()


def test_without_pandoc_the_command_says_what_is_missing(
    project: Path, capsys, monkeypatch
) -> None:
    from manuscript_guard.build import document

    def missing() -> str:
        raise document.BuildError("pandoc is not here")

    monkeypatch.setattr(document, "pandoc", missing)
    _round(project, _held("1.1", "Done."))
    capsys.readouterr()
    assert _word(project) == 2
    assert "pandoc is not here" in capsys.readouterr().err
    assert (project / "build" / "response-to-reviewers.md").is_file()


def test_a_letter_open_in_word_is_said_with_the_command_that_writes_it(tmp_path: Path) -> None:
    from manuscript_guard.build import document

    said = document.held_open(tmp_path / response.DOCUMENT)
    assert "run `respond --word` again." in said and "`-o`" not in said
    assert "build again, or" in document.held_open(tmp_path / "manuscript.docx")


@needs_pandoc
def test_with_json_the_object_stands_alone_and_the_letter_is_written(
    project: Path, capsys
) -> None:
    _round(project, _held("1.1", "Done."), _point("1.2"))
    capsys.readouterr()
    status = _word(project, "--json")
    out, err = capsys.readouterr()
    said = json.loads(out)
    assert status == 0 and said["ok"] and said["counts"]["unanswered"] == 1
    assert "wrote build/response-to-reviewers.docx" in err and _letter(project).is_file()
    assert _word(project, "--json", "--submission") == 1
    assert json.loads(capsys.readouterr().out)["ok"] is False


@needs_pandoc
def test_a_letter_someone_changed_is_kept_before_it_is_written_again(project: Path) -> None:
    from manuscript_guard.build.kept import is_kept_copy

    _round(project, _held("1.1", "Done."))
    assert _word(project) == 0
    with zipfile.ZipFile(_letter(project), "a") as held:
        held.writestr("word/a-co-author-s-edit.xml", "<x/>")
    changed = _letter(project).read_bytes()
    assert _word(project) == 0
    copies = [path for path in _letter(project).parent.glob("*.docx") if is_kept_copy(path.name)]
    assert [path.read_bytes() for path in copies] == [changed]
    # And one nobody changed is not.
    assert _word(project) == 0
    assert len(list(_letter(project).parent.glob("*.docx"))) == 2


@needs_pandoc
def test_check_asks_no_build_record_of_the_letter(project: Path) -> None:
    """It is no copy of the paper, and `build` would not write it again."""
    from manuscript_guard.gates.freshness import _check_built_document

    _round(project, _held("1.1", "Done."))
    assert _word(project) == 0
    assert _check_built_document(load_project(project)[0]).findings == ()
    shutil.copy(_letter(project), project / "build" / "another.docx")
    found = _check_built_document(load_project(project)[0]).findings
    assert [one.code for one in found] == ["document-unstamped"]


@needs_pandoc
def test_a_letter_older_than_its_round_is_not_reported(project: Path, capsys) -> None:
    """A limit written in Known gaps: nothing compares the letter with the note it came from."""
    _round(project, _held("1.1", "Done."))
    assert _word(project) == 0
    note = project / "revision" / "round-1.yaml"
    note.write_text(note.read_text(encoding="utf-8").replace("Done.", "Done again."),
                    encoding="utf-8")  # fmt: skip
    capsys.readouterr()
    main(["check", str(project)])
    assert "response-to-reviewers" not in capsys.readouterr().out
    assert "Done." in _text(_letter(project))


@needs_pandoc
def test_the_author_s_own_look_of_a_comment_is_kept(project: Path, monkeypatch, tmp_path) -> None:
    """The one style of that name is the one of their `reference.docx`, where it has it."""
    from manuscript_guard.build import styles

    theirs = tmp_path / "reference.docx"
    styles.reference_with(shutil.which("pandoc"), theirs, response.STYLES[response.COMMENT_ID]
                          .replace("<w:keepNext/>", '<w:jc w:val="right"/>'))  # fmt: skip
    monkeypatch.setattr(styles, "user_reference", lambda _pandoc: theirs)
    _round(project, _held("1.1", "Done."))
    assert _word(project) == 0
    with zipfile.ZipFile(_letter(project)) as held:
        found = held.read("word/styles.xml").decode("utf-8")
    assert found.count(f'w:styleId="{response.COMMENT_ID}"') == 1
    kept = found[found.index(f'w:styleId="{response.COMMENT_ID}"') :]
    assert '<w:jc w:val="right"' in kept[: kept.index("</w:style>")]


@needs_pandoc
def test_the_pack_of_a_revision_has_the_word_letter(project: Path) -> None:
    """Made as the pack is, from the round: one left in build/ is not the one that is sent."""
    from manuscript_guard.build import assemble_pack

    _round(project, _held("1.1", "Done."))
    assert _word(project) == 0
    note = project / "revision" / "round-1.yaml"
    note.write_text(note.read_text(encoding="utf-8").replace("Done.", "Done again."),
                    encoding="utf-8")  # fmt: skip
    paper = project / "build" / "manuscript.docx"
    paper.write_bytes(b"PK\x03\x04 placeholder")
    pack = assemble_pack(load_project(project)[0], paper)
    (letter,) = [path for path in pack.files if path.name == response.DOCUMENT]
    assert letter.parent == pack.directory and "Done again." in _text(letter)
    assert not any("response" in one for one in pack.notes)


@needs_pandoc
@pytest.mark.parametrize(("answer", "says"), [
    ("As shown before [@nowhere2020].", "no entry for nowhere2020"),
    ("See it.\n\n![a plot](revision/none.png)", "revision/none.png"),
])  # fmt: skip
def test_what_a_packed_letter_lacks_is_said(project: Path, answer: str, says: str) -> None:
    from manuscript_guard.build import assemble_pack

    _round(project, _held("1.1", answer))
    paper = project / "build" / "manuscript.docx"
    paper.parent.mkdir(exist_ok=True)
    paper.write_bytes(b"PK\x03\x04 placeholder")
    pack = assemble_pack(load_project(project)[0], paper)
    assert response.DOCUMENT in {path.name for path in pack.files}
    (said,) = [one for one in pack.notes if response.DOCUMENT in one]
    assert says in said and "not packed" not in said


@needs_pandoc
def test_the_pack_says_that_a_name_is_in_a_reviewer_s_comment(project: Path) -> None:
    """Its note is the one line that is read, and "in the text" sends an author to the paper."""
    from manuscript_guard.build import assemble_pack

    _reviewed_blind(project)
    _round(project, _held("1.1", "It is cited now.", ASKED))
    paper = project / "build" / "manuscript.docx"
    paper.parent.mkdir(exist_ok=True)
    paper.write_bytes(b"PK\x03\x04 placeholder")
    pack = assemble_pack(load_project(project)[0], paper)
    assert response.DOCUMENT in {path.name for path in pack.files}
    (said,) = [one for one in pack.notes if response.DOCUMENT in one]
    assert "'Ada Example' is in a reviewer's comment of" in said and "is in the text" not in said


@needs_pandoc
def test_a_paragraph_whose_style_has_no_name_is_read_for_the_authors(project: Path) -> None:
    from manuscript_guard.build.blinding import check_blinded

    _reviewed_blind(project)
    paper = project / "build" / "unnamed.docx"
    paper.parent.mkdir(exist_ok=True)
    words = ('```{=openxml}\n<w:p><w:pPr><w:pStyle w:val=""/></w:pPr>'
             "<w:r><w:t>Ada Example wrote it.</w:t></w:r></w:p>\n```\n")  # fmt: skip
    subprocess.run([shutil.which("pandoc"), "-f", "markdown", "-o", str(paper)],
                   input=words.encode(), check=True, timeout=60)  # fmt: skip
    (found,) = check_blinded(load_project(project)[0], paper).findings
    assert "'Ada Example' is in the text of unnamed.docx" in str(found.message)


@needs_pandoc
@pytest.mark.parametrize(("point", "why"), [
    (_point("1.1"), "1 of 1 point is not answered yet"),
    (_held("1.1", "![a plot](https://example.org/plot.png)"), "https://example.org/plot.png"),
    (_held("1.1", BLANK[0]), "is: 1 answer prints nothing"),
])  # fmt: skip
def test_a_word_letter_that_cannot_be_sent_is_not_packed_and_said(
    project: Path, point: dict, why: str
) -> None:
    from manuscript_guard.build import assemble_pack

    _round(project, point)
    paper = project / "build" / "manuscript.docx"
    paper.parent.mkdir(exist_ok=True)
    paper.write_bytes(b"PK\x03\x04 placeholder")
    pack = assemble_pack(load_project(project)[0], paper)
    assert response.DOCUMENT not in {path.name for path in pack.files}
    assert f"{response.NAME}.md" in {path.name for path in pack.files}
    (said,) = [one for one in pack.notes if response.DOCUMENT in one]
    assert why in said


@pytest.mark.parametrize("supplementary", [False, True])
def test_a_proof_is_not_compared_with_the_letter_in_the_pack(
    project: Path, supplementary: bool
) -> None:
    """The pack holds two Word files then, and the paper is one of them."""
    from manuscript_guard.proof.sent import NotSent, document_for

    pack = project / "build" / "submission"
    pack.mkdir(parents=True)
    (pack / response.DOCUMENT).write_bytes(b"")
    with pytest.raises(NotSent, match="^no "):
        document_for(load_project(project)[0], None, supplementary)
    paper = pack / ("supplementary.docx" if supplementary else "manuscript.docx")
    paper.write_bytes(b"")
    assert document_for(load_project(project)[0], None, supplementary) == paper


# ------------------------------------------------------------------------ the pieces


@pytest.mark.parametrize(
    ("comment", "lines"),
    [
        ("one\ntwo", [["one two"]]),
        ("one\n\ntwo", [["one"], ["two"]]),
        ("one\n  \n\ntwo\n", [["one"], ["two"]]),
        ("- a\n- b", [["- a", "- b"]]),
        ("a:\n1) b\n(c) d\niv. e\n• f", [["a:", "1) b", "(c) d", "iv. e", "• f"]]),
        ("in the year\n2019 it was", [["in the year 2019 it was"]]),
        ("  ", [[""]]),
    ],
)
def test_a_comment_keeps_its_paragraphs_and_its_lists(comment: str, lines: list) -> None:
    found = []
    for block in response.set_as_typed(comment):
        said = [""]
        for one in block:
            if one["t"] == "LineBreak":
                said.append("")
            else:
                said[-1] += " " if one["t"] == "Space" else one["c"]
        found.append(said)
    assert found == lines
