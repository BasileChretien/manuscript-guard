"""Words of the manuscript's text that pandoc reads as HTML, which the Word writer leaves out.

"The pairs where a<b and c>d are left out of the count" passed `check` and the build, and the
document said "The pairs where ad are left out of the count": `<b and c>` is a tag to pandoc, and
a Word file holds no tag. So is what stands between two signs where the first is right before a
letter, and a whole `<pre>` with its words. It is said where TeX that the writer leaves out is,
and as firmly (`tests/test_raw_tex.py`, `tests/test_tex_in_check.py`).

A tag that is one and nothing more prints no word in HTML either, and stays.
"""

from __future__ import annotations

import html
import re
import shutil
import zipfile
from pathlib import Path

import pytest
from test_raw_tex import ABOVE, FENCE, N, refusal
from test_tex_in_check import HELD, checked, main_md, of, supplement_md, write

from manuscript_guard.build import reading, tex_check
from manuscript_guard.cli import main
from manuscript_guard.contracts.project import outside_maths
from manuscript_guard.text.raw_html import holds_words

needs_pandoc = pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not installed")
CODE = "tex-in-the-text"
LEAVES_OUT = "which the Word writer leaves out of the document with the words in it"
PAIRS = "The pairs where a<b and c>d are left out of the count."

#: Text the document would be printed without part of, and the piece the refusal names.
LEFT_OUT = {
    "pairs of letters": (PAIRS, "<b and c>"),
    "pairs whose letters are other tags": ("So p<q and s>u of it.", "<q and s>"),
    "a name that is no tag's": ("Those <LOD and >ULOQ were kept.", "<LOD and >"),
    "a number between the signs": ("Where a<b with n=4127 and c>d of it.", "<b with n=4127 and c>"),
    "the words of a place to fill in": ("We thank <name> for it.", "<name>"),
    "a sign on each of two lines": (f"Where a<b and{N}c>d of it.", "<b and"),
    "a block with its words": ("<pre>Dose: 5 mg</pre>", "<pre>Dose: 5 mg</pre>"),
    "a block of code with its tags": (
        "<pre><code>dose</code></pre>", "<pre><code>dose</code></pre>"),
    "a field with its words": ("<textarea>Dose: 5 mg</textarea>",
                               "<textarea>Dose: 5 mg</textarea>"),
    "a block marked as HTML": (
        f"{FENCE}{{=html}}{N}<p>Dose: 5 mg</p>{N}{FENCE}", "<p>Dose: 5 mg</p>"),
    "a span marked as HTML": ("It is `<b>5 mg</b>`{=html} a day.", "<b>5 mg</b>"),
    "in a cell": (f"| a | b |{N}|---|---|{N}| a<b and c>d | 2 |", "<b and c>"),
    "in a list": ("- a<b and c>d", "<b and c>"),
    "in a note": (f"So it is.[^1]{N}{N}[^1]: Where a<b and c>d.", "<b and c>"),
    "in a link": ("[a<b and c>d](https://example.org)", "<b and c>"),
    "in a figure's caption": ("![Where a<b and c>d](figures/forest.svg)", "<b and c>"),
    "in emphasis": ("*Where a<b and c>d*", "<b and c>"),
    "after a remark": ("So.<!-- ask --> Where a<b and c>d.", "<b and c>"),
}  # fmt: skip

#: Text that is printed whole, and markup that holds no word of the document's.
KEPT = {
    "a space on each side": "The pairs where a < b and c > d are left out.",
    "a sign before a number": "Where p<0.05 and r>0.3 of it.",
    "a sign after a backslash": "The pairs where a\\<b and c\\>d are left out.",
    "maths": "The pairs where $a<b$ and $c>d$ are left out.",
    "code": "The pairs where `a<b and c>d` are left out.",
    "a listing": f"{FENCE}{N}a<b and c>d{N}{FENCE}",
    "one sign alone": "The pairs where a<b are left out.",
    "an address": "See <https://example.org> and <ada@example.org>.",
    "a remark": "So it is.<!-- ask Ann whether a<b and c>d -->",
    "a remark over paragraphs": f"<!-- one{N}{N}and two -->{N}{N}So it is.",
    "subscripts": "Water, H<sub>2</sub>O, at 10<sup>3</sup> <u>units</u>.",
    "a line's break": "One line<br>and another<br/>and<br />a third.",
    "a span with a class": '<span class="small">So it is.</span>',
    "a link": '<a href="https://example.org/?a=b">So it is</a>.',
    "a picture": '<img src="figures/forest.svg" alt="a plot" width=200>',
    "a division": f'<div class="note">{N}{N}So it is.{N}{N}</div>',
    "a table": f"<table>{N}<tr><td colspan=2 nowrap>One</td></tr>{N}</table>",
    "a tag that says what it has": '<iframe src="https://example.org" allowfullscreen></iframe>',
    "a link to a file": '<a href="x.pdf" download>So it is</a>.',
    "a box that is ticked": '<input type="checkbox" checked> So it is.',
    "an address with a query": "<a href=https://example.org/?a=b&c=d>So it is</a>.",
    "a style sheet": f"<style>{N}p {{color: red}}{N}</style>{N}{N}So it is.",
}  # fmt: skip


@needs_pandoc
@pytest.mark.parametrize("case", list(LEFT_OUT))
def test_words_the_document_would_be_printed_without_are_refused(case: str) -> None:
    written, named = LEFT_OUT[case]
    said = refusal(written)
    assert said is not None
    at = (ABOVE + written).split(N)
    line = next(number for number, text in enumerate(at, 1) if named.split(N)[0] in text)
    assert f"HTML `{named}" in said and f"(main.md:{line})" in said and LEAVES_OUT in said


@needs_pandoc
@pytest.mark.parametrize("case", list(KEPT))
def test_text_the_document_is_printed_with_whole_is_not_refused(case: str) -> None:
    assert refusal(KEPT[case]) is None


@needs_pandoc
@pytest.mark.parametrize("written", ["In arm <a> of the trial.", "Where k<m n=5>j of it."])
def test_a_word_that_is_a_tag_s_name_is_taken_for_the_tag(written: str) -> None:
    """A limit (docs/design/known-gaps.md): nothing in the text tells the one from the other."""
    assert refusal(written) is None


@needs_pandoc
@pytest.mark.parametrize("tag", ["video", "math", "recipe"])
def test_a_tag_off_the_list_is_refused_though_it_holds_no_word(tag: str) -> None:
    said = refusal(f"So <{tag}>it</{tag}> is.")
    assert said is not None and f"HTML `<{tag}>`" in said


def test_the_words_of_a_title_between_two_signs_are_not_said() -> None:
    """A limit (docs/design/known-gaps.md): the title page is printed "Pairs where ad"."""
    assert outside_maths("Pairs where a<b and c>d") is None
    assert outside_maths("At \\alpha level") is not None


def test_past_the_twenty_named_what_is_left_is_said_to_be_html_too_only_where_some_is() -> None:
    tex = [f"\\approx {n}" for n in range(1, 22)]
    for pieces, said in ((tex, "1 more kinds of TeX in the text"),
                         ([*tex, reading.Html("<b and c>")], "2 more kinds of TeX and HTML in")):
        *_named, left = tex_check.findings_of(pieces, [], [], [], [])
        assert said in left.message


@needs_pandoc
def test_the_refusal_says_what_to_do_and_counts_what_comes_after() -> None:
    said = refusal(f"{PAIRS}{N}{N}So p<q and s>u.{N}{N}At \\alpha level.")
    assert said is not None and "`<b and c>` (main.md:5), and 2 more after it" in said
    assert "a space on each side" in said and "`\\<`" in said and "dollar signs" in said
    # The way out for a tag that holds no word and is taken for one that does.
    assert '`<video class="">`' in said and refusal('So <video class="">it</video> is.') is None
    # Of the two kinds, the one that stands first is the one named.
    first = refusal(f"At \\alpha level.{N}{N}{PAIRS}")
    assert first is not None and first.startswith("as TeX `\\alpha` (main.md:5), and 1 more after")


@pytest.mark.parametrize("raw", [
    "<b>", "</b>", "<b/>", "<br >", "<SUB>", "<td nowrap>", "<td colspan=2>", "<details open>",
    '<a href="x" title=\'a > b\'>', "</anything>", '<path d="M0"/>', "<!-- a --><!-- b -->",
    '<a href="x.pdf" download>', '<a download href="x.pdf">', '<input type="checkbox" checked>',
    '<option value="1" selected disabled>', "<a href=https://example.org/?a=b>", "<img src=a?b=c>",
    "<!-- a -->\n", "<script>var words = 1;</script>", '<style media="print">p {}</style>',
])  # fmt: skip
def test_a_tag_or_a_remark_holds_no_words(raw: str) -> None:
    assert not holds_words(raw)


def test_a_long_run_of_question_marks_is_read_at_once() -> None:
    """The query of an address was matched from each of its question marks in turn."""
    assert holds_words("<a b=" + "?" * 20_000 + '=">')


@pytest.mark.parametrize("raw", [
    "<b and c>", "<mean>", "<address>", "<b>x</b>", "<b><i>", "<!-- a --> words", "words",
    "<td nowrap and>",
    "<q and r=2 of s>", "<style>p {}</style> words", "<styles>p</styles>", "<?php echo ?>",
    # The name of what a tag says of itself, where nothing else says that it is a tag.
    "<a download>", "<b required and c>", "<m n=5 selected>", '<b and type="x" and c>', "<b n=5=c>",
    "<b n=5 checked and c>", "<p = 0.03 and q>", "<p=0.03 and q=0.5 selected>", '<b default "c">',
])  # fmt: skip
def test_what_is_more_than_a_tag_may_hold_words(raw: str) -> None:
    assert holds_words(raw)


# ------------------------------------------------------------------- `check` and the build


@needs_pandoc
def test_check_fails_for_the_words_at_their_line(project: Path, capsys) -> None:
    line = write(project, f"Of those where a<b and c>d, {HELD}")
    code, report = checked(project, capsys)
    assert code == 1
    [finding] = of(report, CODE)
    assert finding["message"] == (
        f"pandoc reads as HTML `<b and c>` (main.md:{line}), {LEAVES_OUT}")  # fmt: skip
    assert Path(finding["path"]) == main_md(project) and finding["line"] == line
    assert (finding["gate"], finding["severity"]) == ("BUILD", "fail")
    assert "a space on each side" in finding["hint"]


@needs_pandoc
def test_words_with_a_value_among_them_are_said_at_their_line(project: Path, capsys) -> None:
    """The piece as pandoc reads it holds the value, and the file its key: it was said with no
    line, "where a value or a table puts it"."""
    line = write(project, "Where a<b with n={{results.cohort.n_reports}} and c>d, " + HELD)
    _code, report = checked(project, capsys)
    [finding] = of(report, CODE)
    assert finding["line"] == line and f"(main.md:{line})" in finding["message"]
    assert "`<b with n=" in finding["message"] and "{{" not in finding["message"]


@needs_pandoc
def test_words_of_the_supplement_are_said_at_its_file(project: Path, capsys) -> None:
    source = supplement_md(project)
    text = source.read_bytes().decode("utf-8")
    source.write_bytes(f"{text}{N}{PAIRS}{N}".encode())
    code, report = checked(project, capsys)
    assert code == 1
    [finding] = of(report, CODE)
    assert Path(finding["path"]) == source and finding["line"] == text.count(N) + 2


@needs_pandoc
def test_each_piece_is_a_finding_and_tex_is_said_beside_it(project: Path, capsys) -> None:
    write(project, f"{PAIRS} And a<b and c>d. So <mean> is \\alpha here. {HELD}")
    _code, report = checked(project, capsys)
    said = [finding["message"] for finding in of(report, CODE)]
    assert [one.split("`")[1] for one in said] == ["<b and c>", "<mean>", "\\alpha"]
    assert "and 1 more like it" in said[0] and "reads as TeX" in said[2]


@needs_pandoc
def test_the_build_refuses_what_check_fails_and_prints_it_once_put_right(
    project: Path, capsys
) -> None:
    write(project, f"{PAIRS} {HELD}")
    assert main(["build", str(project), "--offline", "--skip-checks"]) != 0
    printed = capsys.readouterr()
    assert "pandoc reads as HTML `<b and c>`" in printed.out + printed.err
    paper = project / "build" / "manuscript.docx"
    assert not paper.exists()

    source = main_md(project)
    spaced = PAIRS.replace("<", " < ").replace(">", " > ")
    text = source.read_text(encoding="utf-8").replace(PAIRS, spaced)
    source.write_text(text, encoding="utf-8", newline=N)
    assert main(["build", str(project), "--offline", "--skip-checks"]) == 0
    with zipfile.ZipFile(paper) as document:
        xml = document.read("word/document.xml").decode("utf-8")
    assert spaced in html.unescape("".join(re.findall(r"<w:t[^>]*>([^<]*)", xml)))
