"""The page of the cited work a co-author reads (#806).

A co-author asked whether a source says what a sentence says had the quoted words and no source.
Where the work's PDF is stored, the page its passage stands on travels with the item, drawn by
poppler with the passage outlined, or its first page where the passage's is not known; where none
can be drawn, the PDF itself.
"""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path

import pytest
import yaml
from proof_pdf import knows_word_places, typeset

from manuscript_guard import cli
from manuscript_guard.checking import pages as source_pages
from manuscript_guard.checking.bundle import MAX_BUNDLE_BYTES, same_page
from manuscript_guard.checking.items import digest_of
from manuscript_guard.checking.produce import produce
from manuscript_guard.cli import main
from manuscript_guard.contracts import load_project

needs_poppler = pytest.mark.skipif(not knows_word_places(),
                                   reason="poppler's pdftotext is not here")  # fmt: skip
KEY = "fictionalHepaticCohort2021"
QUOTE = "The crude incidence of drug-induced hepatic injury was 14 per 100 000 person-years."
#: The paper as a journal sets it: the passage is on the second page, broken over two lines.
FILLER = [f"Line {number} of the first page says something else of the cohort." for number in
          range(60)]  # fmt: skip
SECOND = ["Results", "The crude incidence of drug-induced hepatic in-",
          "jury was 14 per 100 000 person-years.", "Nothing else is said here."]  # fmt: skip
PDF = typeset(FILLER + SECOND, columns=1, per_column=60)


@pytest.fixture(autouse=True)
def outside_ci(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CI", raising=False)


@pytest.fixture
def stored(project: Path) -> Path:
    """The example with the cohort's PDF stored, and its ledger entry naming it."""
    folder = project / "literature"
    (folder / "sources" / f"{KEY}.pdf").write_bytes(PDF)
    ledger = folder / "ledger.yaml"
    text = ledger.read_text(encoding="utf-8")
    ledger.write_text(text.replace(f"{KEY}.txt", f"{KEY}.pdf"), encoding="utf-8")
    return project


@pytest.fixture
def no_poppler(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(source_pages, "renderer", lambda: None)


def page_of(root: Path) -> Path:
    return sorted((root / "checks").glob("check-*.html"))[0]


def payload(page: Path) -> dict:
    (line,) = [one for one in page.read_text(encoding="utf-8").splitlines()
               if one.startswith("const BUNDLE = ")]  # fmt: skip
    return json.loads(line.removeprefix("const BUNDLE = ").rstrip(";"))


def blocks(root: Path, kind: str) -> list[dict]:
    return [block for item in payload(page_of(root))["items"]
            for block in item.get("evidence") or () if block["kind"] == kind]  # fmt: skip


# ------------------------------------------------------------------- where a passage stands


def _markup(*pages: list[str]) -> str:
    """Poppler's markup of pages of lines, ten points a line and six a letter; an empty line
    parts two blocks, and "^" and "_" before one set it at the page's head and foot."""
    written = []
    box = 'xMin="50" yMin="100" xMax="550" yMax="800"'
    for lines in pages:
        body = ""
        for at, text in enumerate(lines):
            if not text:
                body += f"</block><block {box}>"
                continue
            top, left, words = {"^": 20, "_": 780}.get(text[0], 100 + 10 * at), 50.0, ""
            text = text.lstrip("^_")
            for word in text.split():
                right = left + 6 * len(word)
                words += (f'<word xMin="{left}" yMin="{top}" xMax="{right}" yMax="{top + 8}">'
                          f"{word}</word>")  # fmt: skip
                left = right + 3
            edges = f'xMin="50" yMin="{top}" xMax="{left}" yMax="{top + 8}"'
            body += f"<line {edges}>{words}</line>"
        written.append(f'<page width="600" height="800"><block {box}>{body}</block></page>')
    return "".join(written)


def _stands(passage: str, *pages: list[str]) -> list[tuple[int, str]]:
    read = source_pages._pages(_markup(*pages))
    return [(page.number, page.text[start:end])
            for page, start, end in source_pages.stands(read, passage)]  # fmt: skip


def test_a_passage_is_found_over_line_ends_hyphens_and_ligatures() -> None:
    found = _stands("An “effective” re-analysis was pre‑specified.",
                    ["Other words here."],
                    ["An “eﬀective” re-analy-", "sis was pre-specified. More."])  # fmt: skip
    assert found == [(2, "aneffectivereanalysiswasprespecified")]


RUNS_ON = "The first part of this sentence is here and the second part is on another page."
HALVES = ["The first part of this sentence is here", "and the second part is on another page."]


def test_a_passage_that_runs_on_over_a_page_is_found_in_its_two_parts() -> None:
    # The foot and the head are the pages', though the foot's letters go on as the passage does.
    found = _stands(RUNS_ON, ["^Authors et al.", "", HALVES[0], "", "_and a journal", "", "_12"],
                    ["^Authors et al.", "", HALVES[1], "", "_and a journal", "", "_13"])
    assert [number for number, _ in found] == [1, 2]
    assert "".join(text for _, text in found) == source_pages.letters(RUNS_ON)
    # A word broken over the page's end, and one letter of it alone on the next.
    assert _stands("It stands here and is broken.", ["It stands here and is bro-"], ["ken. More."])
    assert not _stands("It stands here and is broken.", ["It stands here and is bro"], ["kenness."])
    # The same words whole on a later page stand there second.
    assert [number for number, _ in _stands(RUNS_ON, HALVES[:1], HALVES[1:], [RUNS_ON])] == [1, 2]
    pieces = f"{RUNS_ON} [...] The piece after it stands here."
    found = _stands(pieces, HALVES[:1], [HALVES[1], "The piece after it stands here."], [RUNS_ON])
    assert [number for number, _ in found] == [1, 2, 2]


@pytest.mark.parametrize("pages", [
    ([HALVES[0], "", "Figure 1. A caption between the two.", "", HALVES[1]],),
    ([HALVES[0], "", "A footnote of the first page."], [HALVES[1]]),
    ([HALVES[0]], ["A heading that no other page has.", "", HALVES[1]]),
    ([HALVES[0]], ["Another page."], [HALVES[1]]),
    ([HALVES[1]], [HALVES[0]]),
])  # fmt: skip
def test_a_passage_is_pieced_together_over_nothing_but_what_pages_repeat(pages) -> None:
    """A limit (DESIGN.md, Known gaps): the words between two parts are not judged."""
    assert _stands(RUNS_ON, *pages) == []


def test_a_passage_is_not_pieced_together_over_a_paragraph() -> None:
    """Round 2 of #898: a label that asks for caution was outlined as one that forbids."""
    assert _stands("The drug should not be used in patients with severe hepatic impairment.", [
        "The drug should not be used in patients with", "", "known hypersensitivity to it.", "",
        "Caution is needed in patients with", "", "severe hepatic impairment."]) == []  # fmt: skip


@pytest.mark.parametrize("line", [
    "The incidence of it was 140 per 100 000 person-years.",
    "The incidence of it was not 14 per 100 000 person-years.",
    "The incidence of it was 14.5 per 100 000 person-years.",
])  # fmt: skip
def test_a_passage_is_not_pieced_together_over_words_of_a_line(line: str) -> None:
    """Round 1 of #898: the parts of a passage that runs on could end anywhere, so a source that
    says 140, or "not", was shown with the passage's 14 outlined in it."""
    assert _stands("The incidence of it was 14 per 100 000 person-years.", [line]) == []
    first, rest = line[:24], line[24:]
    assert _stands("The incidence of it was 14 per 100 000 person-years.", [first, rest]) == []


@pytest.mark.parametrize("passage", [
    "", "14 per", "words that are nowhere in this document",
    "14 per 100 000 person-years", "ratio was 2.6 in the whole class",
    "effective in every one of the arms",
])  # fmt: skip
def test_a_passage_that_is_not_there_or_too_short_stands_nowhere(passage: str) -> None:
    """Neither in the middle of a number nor of a word, and 26 is not 2.6."""
    assert _stands(passage, ["14 per 100 000", "The words of this document.",
                             "It was 114 per 100 000 person-years.",
                             "The ratio was 26 in the whole class.",
                             "It was ineffective in every one of the arms."]) == []  # fmt: skip


def test_a_passage_ends_before_a_reference_s_number_and_starts_inside_a_line_of_japanese() -> None:
    assert _stands("seen in most of the patients.", ["It was seen in most of the patients.12,13"])
    assert _stands("医薬品の安全性情報を収集する。", ["本研究では医薬品の安全性情報を収集する。"])
    assert _stands("the median was 2·6 months", ["where the median was 2.6 months"])


def test_a_sign_is_no_letter() -> None:
    """A limit (DESIGN.md, Known gaps)."""
    assert _stands("the mean change was 14 points", ["the mean change was -14 points"])


LESS = "a difference with p{}0.05 was found"


@pytest.mark.parametrize("more", [">", " > ", ">=", " > = ", "≥",
                                  " ≧ ",
                                  "⩾",
                                  "＞"])  # fmt: skip
@pytest.mark.parametrize("less", ["<", " < ", "<=", "≤",
                                  "≦",
                                  " ⩽ ",
                                  "＜"])  # fmt: skip
def test_a_passage_is_not_outlined_where_a_comparison_says_the_opposite(
    less: str, more: str
) -> None:
    """Found by holding #898 to #895: p < 0.05 was outlined on p > 0.05."""
    less, more = LESS.format(less), LESS.format(more)
    for one, other in ((less, more), (more, less)):
        assert _stands(one, [other]) == []
        assert _stands(one, [one]) and _stands(one, [other, "", one])
        assert [number for number, _ in _stands(one, [other], [one])] == [2]
        cut = one.index("p")
        assert _stands(one, [one[:cut]], [one[cut:]])
        assert _stands(one, [other[:cut]], [other[cut:]]) == []
        assert _stands(one, [other[: cut + 4]], [other[cut + 4 :]]) == []


@pytest.mark.parametrize("printed", ["=", "", " , ", " ≤ ", "<=", " < = "])
def test_a_comparison_the_page_does_not_contradict_loses_no_passage(printed: str) -> None:
    """Taken as written, a sign lost a passage found before (round 1 of #907): a font can give
    another character for one, or none. A limit (DESIGN.md, Known gaps): less is not told from
    less or equal, nor from equal."""
    assert _stands(LESS.format("<"), [LESS.format(printed)])
    assert _stands("0.05 was the level that was set", ["p>0.05 was the level that was set"])
    assert _stands("the dose was then changed ->", ["the dose was then changed -> <5 mg"])
    short = "the difference between the arms was large [...] p < 0.05"
    assert _stands(short, ["the difference between the arms was large, p > 0.05"])


def test_a_sign_of_a_page_s_foot_is_no_sign_of_its_text() -> None:
    """Round 1 of #908: a foot's sign stood for the text's at a page's end."""
    for foot in ("_> Next page", "_<https://j.org>"):
        assert _stands(LESS.format("<"), ["a difference with p", "", foot],
                       ["<0.05 was found", "", foot])  # fmt: skip
        assert _stands(LESS.format("<"), ["a difference with p <", "", foot],
                       ["0.05 was found", "", foot])  # fmt: skip
        assert not _stands(LESS.format("<"), ["a difference with p >", "", foot],
                           ["0.05 was found", "", foot])  # fmt: skip
        assert not _stands(LESS.format("<"), ["a difference with p", "", foot],
                           [">0.05 was found", "", foot])  # fmt: skip


def test_a_running_head_s_comparison_is_compared() -> None:
    """Round 2 of #908: a passage that stands in a head was outlined whatever its sign says."""
    head = "^Statins in patients aged ≥75 years"
    pages = ([head, "", "Some text."], [head, "", "More words."])
    assert _stands("Statins in patients aged <75 years", *pages) == []
    assert _stands("Statins in patients aged >75 years", *pages)
    assert [number for number, _ in _stands("Statins in patients aged <75 years", *pages, [
        "Statins in patients aged <75 years"])] == [3]  # fmt: skip


def test_two_passages_of_opposite_comparisons_are_two(project: Path, drawn, monkeypatch) -> None:
    """Round 1 of #908: the second was taken for the first, and its page was not shown."""
    less, more = (f"The risk was higher in patients aged {one} 65 years" for one in ("<", ">="))
    markup = _markup(["The title."], [less], [more])
    monkeypatch.setattr(source_pages.SourcePages, "_placed",
                        lambda self, path: source_pages._pages(markup))  # fmt: skip
    _held, (shown,) = _carry(project, [f"a: {more}", f"a: {less}"])
    assert [block["caption"] for block in shown] == [
        "@a, a.pdf, page 3 of the PDF", "@a, a.pdf, page 2 of the PDF"]


def test_of_two_pdfs_of_a_work_the_first_is_looked_in(stored: Path) -> None:
    """A limit (DESIGN.md, Known gaps)."""
    from manuscript_guard.checking.produce import stored_pdfs
    from manuscript_guard.literature import copies

    project = load_project(stored)[0]
    second = stored / "literature" / "sources" / "a supplement.pdf"
    second.write_bytes(PDF)
    copies.write_record(project, {"a_supplement.pdf": {
        "key": KEY, "sha256": copies.digest(second)[0], "bytes": len(PDF), "from": "author",
        "copied": "2026-11-30"}})  # fmt: skip
    second.rename(second.with_name("a_supplement.pdf"))
    assert [path.name for path in stored_pdfs(project)(KEY)] == [f"{KEY}.pdf", "a_supplement.pdf"]
    document, _unread = produce(project)
    assert {one["file"] for item in document["items"] for one in item.get("sources") or ()} == {
        f"literature/sources/{KEY}.pdf"}  # fmt: skip


def test_each_piece_of_a_passage_with_words_left_out_is_outlined() -> None:
    passage = "The first piece stands here [...] and the second [sic] piece there"
    lines = ["The first piece stands here with more words between,", "and the second piece there."]
    assert [text for _, text in _stands(passage, lines)] == [
        "thefirstpiecestandshere", "andthesecondpiecethere"]  # fmt: skip
    assert _stands(passage, lines[:1]) == [], "a piece is missing"
    # In their order, as G7 reads them: the second stands in the Abstract too (round 1 of #898).
    found = _stands(passage, ["and the second piece there, in the Abstract"], lines)
    assert [number for number, _ in found] == [2, 2]
    assert _stands(passage, lines[1:], lines[:1]) == []


def test_a_passage_printed_twice_is_outlined_where_it_stands_first() -> None:
    """A limit (DESIGN.md, Known gaps)."""
    said = "The same sentence stands twice."
    assert [number for number, _ in _stands(said, ["Abstract", said], ["Results", said])] == [1]


def test_the_boxes_are_the_passage_s_words_one_a_line_in_hundredths() -> None:
    read = source_pages._pages(_markup(["Before it all the words", "of a passage end here."]))
    ((page, start, end),) = source_pages.stands(read, "all the words of a passage")
    first, second = page.boxes(start, end)
    # "Before" and "it" are 36 and 12 points wide, and the line starts at 50.
    assert first == (round(100 * (50 + 36 + 3 + 12 + 3) / 600, 2), 12.5,
                     round(100 * (18 + 3 + 18 + 3 + 30) / 600, 2), 1.0)  # fmt: skip
    assert second[0] == round(100 * 50 / 600, 2) and second[1] == round(100 * 110 / 800, 2)


@pytest.mark.parametrize(("size", "as_laid_out"), [((605, 800), True), ((800, 600), False)])
def test_a_page_turned_on_its_side_is_not_outlined(size, as_laid_out: bool) -> None:
    """Its words are placed on the page as it is stored, and the picture is as it is read."""
    width, height = size
    jpeg = (b"\xff\xd8\xff\xe0\x00\x04ab\xff\xc0\x00\x11\x08" + height.to_bytes(2, "big")
            + width.to_bytes(2, "big") + b"\x03" + bytes(9))  # fmt: skip
    page = source_pages._Page(1, 600.0, 800.0)
    assert source_pages._as_laid_out(jpeg, page) is as_laid_out
    assert not source_pages._as_laid_out(b"no picture", page)


# ------------------------------------------------------------------------ what items name


def test_an_item_names_the_pdf_its_quote_is_from(stored: Path) -> None:
    document, _unread = produce(load_project(stored)[0])
    named = [item["sources"] for item in document["items"] if item.get("sources")]
    assert {"key": KEY, "file": f"literature/sources/{KEY}.pdf", "passage": QUOTE} in named[0]
    assert len(named) >= 2, "the value, and the sentence that cites the work"
    assert all("fictionalClassSignal2019" not in json.dumps(one) for one in named), "a text file"


def test_a_passage_recorded_for_a_sentence_is_shown_from_the_work_s_own_copy(
    stored: Path,
) -> None:
    key = "fictionalClassSignal2019"
    (stored / "literature" / "sources" / f"{key}.pdf").write_bytes(
        typeset(["A signal was detected for the class as a whole (ROR 2.6)."], columns=1))
    document, _unread = produce(load_project(stored)[0])
    named = [one for item in document["items"] if item["group"] == "claim"
             for one in item.get("sources") or ()]  # fmt: skip
    assert {"key": key, "file": f"literature/sources/{key}.pdf",
            "passage": "A signal was detected for the class as a whole"} in named  # fmt: skip


def test_a_quote_taken_from_a_text_copy_is_looked_for_in_the_stored_pdf(project: Path) -> None:
    (project / "literature" / "sources" / f"{KEY}.pdf").write_bytes(PDF)
    document, _unread = produce(load_project(project)[0])
    item = next(one for one in document["items"] if one["group"] == "literature"
                and ["Cited", KEY] in one["facts"])  # fmt: skip
    assert [one["passage"] for one in item["sources"]] == [QUOTE]


def test_a_work_cited_with_no_passage_names_its_pdf_alone(stored: Path) -> None:
    ledger = stored / "literature" / "ledger.yaml"
    record = yaml.safe_load(ledger.read_text(encoding="utf-8"))
    record["entries"] = [one for one in record["entries"] if one["citekey"] != KEY]
    ledger.write_text(yaml.safe_dump(record), encoding="utf-8")
    document, _unread = produce(load_project(stored)[0])
    named = [one for item in document["items"] for one in item.get("sources") or ()]
    assert named and {(one["key"], one["passage"]) for one in named} == {(KEY, "")}


@pytest.mark.parametrize("named", [f"{KEY}.abstract.pdf", "an abstract.pdf"])
def test_the_page_of_an_abstract_s_pdf_is_not_shown_as_the_work_s(stored: Path, named: str) -> None:
    """Taken from #895: a page of the abstract was outlined beside words that nothing here holds
    the quote to the work."""
    folder = stored / "literature"
    (folder / "sources" / f"{KEY}.pdf").rename(folder / "sources" / named)
    (folder / "sources" / f"{KEY}.txt").unlink()
    ledger = folder / "ledger.yaml"
    text = ledger.read_text(encoding="utf-8").replace(f"{KEY}.pdf", named)
    ledger.write_text(text.replace("depth: full-text", "depth: abstract-only"), encoding="utf-8")
    document, _unread = produce(load_project(stored)[0])
    assert not any(item.get("sources") for item in document["items"])
    says = [entry["says"] for item in document["items"] for entry in item.get("unstored") or ()
            if entry["key"] == KEY]  # fmt: skip
    assert says and all(named in one for one in says)
    # The work's own PDF stored beside it is what is shown.
    (folder / "sources" / f"{KEY}.pdf").write_bytes(PDF)
    document, _unread = produce(load_project(stored)[0])
    assert {one["file"] for item in document["items"] for one in item.get("sources") or ()} == {
        f"literature/sources/{KEY}.pdf"}  # fmt: skip


def test_a_linked_folder_of_sources_is_read_as_the_project_s(
    stored: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Taken from #895: resolved, its files were outside the project, and none was shown."""
    import subprocess
    import sys

    folder, elsewhere = stored / "literature" / "sources", tmp_path / "elsewhere"
    folder.rename(elsewhere)
    if sys.platform == "win32":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(folder), str(elsewhere)], check=True,
                       capture_output=True)  # fmt: skip
    else:
        folder.symlink_to(elsewhere, target_is_directory=True)
    pages = source_pages.SourcePages(load_project(stored)[0])
    assert pages.file(f"literature/sources/{KEY}.pdf") is not None
    (stored / "secret.pdf").write_bytes(PDF)
    assert pages.file("secret.pdf") is None
    # A link to a folder that holds the project is no folder of sources.
    monkeypatch.setattr(source_pages.Path, "resolve",
                        lambda self, *_: stored.parent if self == folder else Path(
                            os.path.abspath(self)))  # fmt: skip
    assert source_pages.SourcePages(load_project(stored)[0]).file("secret.pdf") is None


def test_what_an_item_shows_of_a_source_is_no_part_of_what_it_asks(stored: Path) -> None:
    document, _unread = produce(load_project(stored)[0])
    item = next(one for one in document["items"] if one.get("sources"))
    assert digest_of(item) == digest_of({k: v for k, v in item.items() if k != "sources"})


# ------------------------------------------------------------------------- without poppler


def test_with_no_poppler_the_pdf_travels_once_and_the_item_says_why(
    stored: Path, no_poppler: None, capsys
) -> None:
    assert main(["checker", "build", str(stored), "--all"]) == 0
    out = capsys.readouterr().out
    shown = blocks(stored, "pdf")
    assert len(shown) >= 2 and {one["page"] for one in shown} <= {2, None}
    assert shown[0]["note"].startswith("No page of it could be drawn where this was built")
    data = payload(page_of(stored))
    (name,) = {one["pdf"] for one in shown}
    assert list(data["files"]) == [name]
    kind, _, carried = data["files"][name].partition(",")
    assert kind == "data:application/pdf;base64" and base64.b64decode(carried) == PDF
    assert all("sources" not in item for item in data["items"]), "where a file is stays here"
    assert "Each file holds copies of cited works (1 PDF(s) whole)" in out
    assert "is for the co-authors only. Do not post it or forward it." in out
    assert f"{KEY}.pdf: no page of it could be drawn where this was built" in out
    assert "(poppler's pdftoppm, which draws a page, is not installed)" in out


@pytest.mark.parametrize(("passage", "page"), [
    ("effective in every one of the arms", 3),
    ("The first piece stands here [...] and the second piece there", 2),
    ("words that are nowhere in it", None), ("", None),
])  # fmt: skip
def test_with_no_poppler_the_pdf_opens_where_the_passage_stands(
    stored: Path, no_poppler: None, monkeypatch, passage: str, page: int | None
) -> None:
    """Round 1 of #898: by the rules a drawn page is found by, not wherever the letters are."""
    from manuscript_guard.literature import sources as reader

    monkeypatch.setattr(reader, "read_in_reading_order", lambda _path: "\f".join((
        "ineffective in every one of the arms", "The first piece stands here,\nwith more words,\n"
        "and the second piece there.", "It was effective in every one of the arms.")))  # fmt: skip
    _held, ((block,),) = _carry(stored, [f"a: {passage}"])
    assert (block["kind"], block["page"]) == ("pdf", page)


def test_what_stopped_a_page_being_drawn_is_told_the_author_and_not_the_page(
    stored: Path, drawn, monkeypatch, capsys
) -> None:
    """Round 1 of #898: a program is named by its place on the author's computer."""
    monkeypatch.setattr(source_pages.SourcePages, "_placed",
                        lambda self, path: "C:/Users/ada/pdftotext could not be run")  # fmt: skip
    assert main(["checker", "build", str(stored), "--all"]) == 0
    assert "C:/Users/ada/pdftotext could not be run" in capsys.readouterr().out
    assert "Users/ada" not in page_of(stored).read_text(encoding="utf-8")


def test_a_page_with_no_stored_pdf_is_as_it_was(project: Path, capsys) -> None:
    assert main(["checker", "build", str(project), "--all"]) == 0
    data = payload(page_of(project))
    assert data["files"] == {} and not blocks(project, "pdf") + blocks(project, "page")
    assert "copies of cited works" not in capsys.readouterr().out


def test_a_pdf_too_large_for_the_page_is_left_out_and_said(
    stored: Path, no_poppler: None, capsys
) -> None:
    path = stored / "literature" / "sources" / f"{KEY}.pdf"
    path.write_bytes(PDF + b"%" + b"x" * MAX_BUNDLE_BYTES)
    assert main(["checker", "build", str(stored), "--all"]) == 0
    assert page_of(stored).stat().st_size < MAX_BUNDLE_BYTES
    data = payload(page_of(stored))
    said = [block["note"] for item in data["items"] for block in item.get("evidence") or ()
            if "too large" in (block.get("note") or "")]  # fmt: skip
    assert len(said) >= 2 and data["files"] == {}


# ----------------------------------------------------- which page, and what does not fit

LONG = "A passage that stands on the {} page."


@pytest.fixture
def drawn(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, int, int]]:
    """Three pages, each with a passage, drawn as a picture that is larger at the higher
    resolution; what was drawn."""
    done: list[tuple[str, int, int]] = []

    def draw(_program, path: Path, number: int, resolution: int) -> bytes:
        done.append((path.name, number, resolution))
        return b"\xff\xd8" + f"{path.name:>12} {number} ".encode() * resolution

    markup = _markup(["The title."], [LONG.format("second")], [LONG.format("third")])
    monkeypatch.setattr(source_pages, "_drawn", draw)
    monkeypatch.setattr(source_pages, "renderer", lambda: "pdftoppm")
    monkeypatch.setattr(source_pages.SourcePages, "_placed",
                        lambda self, path: source_pages._pages(markup))  # fmt: skip
    return done


def _carry(root: Path, *items: list[str], room: int = MAX_BUNDLE_BYTES):
    """What a page carries of items, each the passages it quotes, "key: passage"."""
    named = []
    for passages in items:
        sources = []
        for one in passages:
            key, _, passage = one.partition(": ")
            path = root / "literature" / "sources" / f"{key}.pdf"
            path.write_bytes(PDF + key.encode())
            sources.append({"key": key, "file": f"literature/sources/{key}.pdf",
                            "passage": passage})  # fmt: skip
        named.append(sources)
    return source_pages.carry(named, source_pages.SourcePages(load_project(root)[0]), room)


def test_a_passage_whose_page_is_not_known_shows_the_first_and_says_why(
    project: Path, drawn
) -> None:
    held, (none, lost, short, shorter) = _carry(
        project, ["a: "], ["a: Words that are not in the paper."], ["a: 2.6"],
        ["a: only 5 [...] of 20 died"])
    for blocks_, why in ((none, "no passage of it is recorded"), (lost, "were not found"),
                         (short, "too few"), (shorter, "too few")):  # fmt: skip
        (block,) = blocks_
        assert block["kind"] == "page" and block["boxes"] == []
        assert block["note"].startswith("the first page, since") and why in block["note"]
        assert block["caption"] == "@a, a.pdf, page 1 of the PDF"
    assert held.pictures == 1 and {name for name, _n, _r in drawn} == {"a.pdf"}
    assert len(held.reasons) == 3


def test_a_work_s_first_page_is_shown_once_and_not_beside_its_passage_s(
    project: Path, drawn
) -> None:
    _held, (beside, twice) = _carry(
        project,
        [f"a: {LONG.format('second')}", "a: Words that are not in the paper."],
        ["a: Words that are not in the paper.", "a: Nor are these words of it."])
    assert [block["kind"] for block in beside] == ["page", "none"]
    assert "not found" in beside[1]["note"]
    assert [block["kind"] for block in twice] == ["page", "none"]


def test_pages_that_do_not_fit_are_drawn_smaller(project: Path, drawn) -> None:
    items = [[f"a: {LONG.format('second')}"], [f"a: {LONG.format('third')}"]]
    whole, _ = _carry(project, *items)
    assert {resolution for *_at, resolution in drawn} == {110}
    size = sum(len(uri) for uri in whole.files.values())
    smaller, evidence = _carry(project, *items, room=size - 1)
    assert 90 in {resolution for *_at, resolution in drawn}
    assert len(smaller.files) == 2 and not smaller.left_out
    assert all(block["kind"] == "page" for blocks_ in evidence for block in blocks_)


def test_what_still_does_not_fit_is_left_out_first_pages_first_and_said(
    project: Path, drawn
) -> None:
    items = [["first: "], [f"a: {LONG.format('second')}"], [f"b: {LONG.format('third')}"],
             ["first: "]]  # fmt: skip
    whole, _ = _carry(project, *items)
    size = len(next(iter(whole.files.values())))
    held, evidence = _carry(project, *items, room=int(2 * size * 0.85))
    assert [blocks_[0]["kind"] for blocks_ in evidence] == ["none", "page", "page", "none"]
    assert held.left_out == {"first": 2}
    note = evidence[0][0]["note"]
    assert "too large to send" in note and "ask the author" in note
    held, evidence = _carry(project, *items, room=int(size * 0.9))
    assert [blocks_[0]["kind"] for blocks_ in evidence] == ["none", "page", "none", "none"]
    assert held.left_out == {"first": 2, "b": 1}
    held, evidence = _carry(project, *items, room=-1)
    assert not held.files and held.left_out == {"first": 2, "a": 1, "b": 1}


def test_build_lists_the_works_left_out(stored: Path, drawn, monkeypatch, capsys) -> None:
    monkeypatch.setattr(source_pages.Carried, "take", lambda self, shown: None)
    assert main(["checker", "build", str(stored), "--all"]) == 0
    said = capsys.readouterr().out
    assert "Left out, since the file would have been too large to send, and said on each " in said
    assert f"item: @{KEY} (" in said
    assert "holds copies of cited works" not in said


def test_an_item_someone_has_checked_shows_no_page_of_its_works(stored: Path, drawn) -> None:
    from manuscript_guard.checking.bundle import build_page
    from manuscript_guard.checking.items import items_from

    project = load_project(stored)[0]
    document, _unread = produce(project)
    for item in document["items"]:
        item["already"] = "checked by hand"
    items = items_from(document, stored / "checks" / "items.json")
    out = stored / "checks" / "page.html"
    build_page(items, person="A", title="T", out=out, sources=source_pages.SourcePages(project))
    assert payload(out)["files"] == {} and not drawn


def test_a_page_that_takes_too_long_to_draw_is_not_waited_for(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import subprocess

    seen = {}

    def slow(_command, **given):
        seen.update(given)
        raise subprocess.TimeoutExpired("pdftoppm", given["timeout"])

    monkeypatch.setattr(source_pages.subprocess, "run", slow)
    assert source_pages._drawn("pdftoppm", tmp_path / "a.pdf", 1, 110) is None
    assert seen["timeout"] == source_pages.SECONDS


def test_a_page_the_program_does_not_draw_travels_as_the_pdf(
    project: Path, drawn, monkeypatch
) -> None:
    monkeypatch.setattr(source_pages, "_drawn", lambda *_args: None)
    held, ((block,),) = _carry(project, [f"a: {LONG.format('second')}"])
    assert block["kind"] == "pdf" and "could not be drawn" in block["note"]
    assert held.pdfs == 1 and held.pictures == 0


def test_a_file_outside_the_literature_is_never_sent(stored: Path) -> None:
    secret = stored / "secret.pdf"
    secret.write_bytes(PDF)
    pages = source_pages.SourcePages(load_project(stored)[0])
    for named in ("secret.pdf", "literature/../secret.pdf", str(secret), "literature/ledger.yaml",
                  "literature/sources/absent.pdf", ""):  # fmt: skip
        assert pages.file(named) is None, named
    assert pages.file(f"literature/sources/{KEY}.pdf") is not None


# ---------------------------------------------------------------------- the round's pages


def test_the_round_s_pages_are_compared_by_what_they_show_not_how_it_was_drawn(
    stored: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A page built where poppler is, and one built where it is not, show the same work."""
    monkeypatch.setattr(source_pages, "_drawn", lambda *_args: b"\xff\xd8 drawn")
    monkeypatch.setattr(source_pages, "renderer", lambda: "pdftoppm")
    placed = source_pages._pages(_markup(["none"], [QUOTE]))
    monkeypatch.setattr(source_pages.SourcePages, "_placed", lambda self, path: placed)
    cli._round_pages(load_project(stored)[0])
    page = page_of(stored)
    before = page.read_bytes()
    assert blocks(stored, "page")
    monkeypatch.undo()
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.setattr(source_pages, "renderer", lambda: None)
    cli._round_pages(load_project(stored)[0])
    assert page.read_bytes() == before, "the same work and passage"
    (stored / "literature" / "sources" / f"{KEY}.pdf").write_bytes(PDF + b"% a later copy")
    cli._round_pages(load_project(stored)[0])
    assert page.read_bytes() != before and blocks(stored, "pdf")


def test_a_round_whose_pages_stand_draws_nothing(
    stored: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(source_pages, "renderer", lambda: None)
    cli._round_pages(load_project(stored)[0])

    def refuse(*_args, **_kwargs):
        raise AssertionError("a page was drawn")

    monkeypatch.setattr(source_pages.SourcePages, "shown", refuse)
    monkeypatch.setattr(source_pages.SourcePages, "draw", refuse)
    cli._round_pages(load_project(stored)[0])


def test_a_passage_on_two_pages_is_one_thing_shown(tmp_path: Path) -> None:
    one = tmp_path / "one.html"
    other = tmp_path / "other.html"
    data = {"items": [{"id": "a", "group": "claim", "evidence": [
        {"kind": "page", "of": "x", "img": "1"}, {"kind": "page", "of": "x", "img": "2"}]}]}
    also = {"items": [{"id": "a", "group": "claim", "evidence": [
        {"kind": "pdf", "of": "x", "pdf": "3"}]}]}  # fmt: skip
    for path, held in ((one, data), (other, also)):
        path.write_text(f"const BUNDLE = {json.dumps(held)};\n", encoding="utf-8")
    assert same_page(one, other)


# ------------------------------------------------------------------------------------ git


def test_a_page_git_would_take_in_is_said(stored: Path, no_poppler: None, capsys) -> None:
    import subprocess

    subprocess.run(["git", "init", "-q", str(stored)], check=True)
    (stored / ".gitignore").write_text("build/\nliterature/sources/*\n", encoding="utf-8")
    assert main(["checker", "build", str(stored), "--all"]) == 0
    assert "add `checks/check-*.html` to .gitignore" in capsys.readouterr().out
    (stored / ".gitignore").write_text("checks/check-*.html\n", encoding="utf-8")
    assert main(["checker", "build", str(stored), "--all"]) == 0
    assert ".gitignore" not in capsys.readouterr().out
    (stored / ".gitignore").write_text("build/\n", encoding="utf-8")
    paper = stored / "paper.yaml"
    record = yaml.safe_load(paper.read_text(encoding="utf-8"))
    record["literature"] = {"sources_in_git": True}
    paper.write_text(yaml.safe_dump(record), encoding="utf-8")
    assert main(["checker", "build", str(stored), "--all"]) == 0
    assert ".gitignore" not in capsys.readouterr().out, "a private repository keeps the copies"


def test_a_git_that_does_not_answer_takes_no_page_in(
    stored: Path, no_poppler: None, monkeypatch, capsys
) -> None:
    """Taken from #895: each page was said to be one git would take."""
    import subprocess

    from manuscript_guard.literature import away

    subprocess.run(["git", "init", "-q", str(stored)], check=True)

    def slow(*_args, **given):
        raise subprocess.TimeoutExpired("git", given["timeout"])

    monkeypatch.setattr(away.subprocess, "run", slow)
    assert main(["checker", "build", str(stored), "--all"]) == 0
    assert "git would take" not in capsys.readouterr().out


def test_a_page_written_beside_the_project_in_its_repository_is_said_too(
    stored: Path, no_poppler: None, capsys
) -> None:
    """Round 1 of #898."""
    import subprocess

    subprocess.run(["git", "init", "-q", str(stored.parent)], check=True)
    where = stored.parent / "round1"
    assert main(["checker", "build", str(stored), "--all", "-o", str(where)]) == 0
    said = capsys.readouterr().out
    assert "git would take round1/check-" in said
    assert "add them to the .gitignore at the repository's root" in said
    (stored.parent / ".gitignore").write_text("round1/check-*.html\n", encoding="utf-8")
    assert main(["checker", "build", str(stored), "--all", "-o", str(where)]) == 0
    assert ".gitignore" not in capsys.readouterr().out
    outside = stored.parent.parent / f"{stored.parent.name}-outside"
    assert main(["checker", "build", str(stored), "--all", "-o", str(outside)]) == 0
    assert ".gitignore" not in capsys.readouterr().out


def test_init_leaves_the_pages_out_of_git() -> None:
    from manuscript_guard.scaffold import GITIGNORE

    assert "checks/check-*.html" in GITIGNORE.splitlines()


# ------------------------------------------------------------------------------- poppler's


@needs_poppler
def test_the_page_is_drawn_and_the_passage_outlined(stored: Path, capsys) -> None:
    assert source_pages.renderer() is not None, "poppler's pdftoppm beside its pdftotext"
    assert main(["checker", "build", str(stored), "--all"]) == 0
    assert "1 page(s) drawn" in capsys.readouterr().out
    shown = blocks(stored, "page")
    assert shown and {one["caption"] for one in shown} == {f"@{KEY}, {KEY}.pdf, page 2 of the PDF"}
    data = payload(page_of(stored))
    (name,) = {one["img"] for one in shown}
    kind, _, carried = data["files"][name].partition(",")
    assert kind == "data:image/jpeg;base64"
    picture = base64.b64decode(carried)
    assert source_pages._size(picture) is not None and len(picture) > 4000
    boxes = shown[0]["boxes"]
    assert len(boxes) == 2, "the passage is set over two lines"
    for left, top, width, height in boxes:
        assert 0 < left < 100 and 0 < top < 100 and 1 < width < 100 and 0 < height < 5
    # The passage is the second and third of the page's lines, at its top.
    assert boxes[0][1] < boxes[1][1] < 15
    assert shown[0]["note"] == "the passage is outlined"


@needs_poppler
def test_a_passage_the_pdf_does_not_give_shows_its_first_page(stored: Path, capsys) -> None:
    (stored / "literature" / "sources" / f"{KEY}.pdf").write_bytes(
        typeset(["Another paper altogether."], columns=1))
    assert main(["checker", "build", str(stored), "--all"]) == 0
    (first, *_rest) = blocks(stored, "page")
    assert first["note"] == ("the first page, since the words quoted were not found together in "
                             "the text it gives")  # fmt: skip
    assert first["boxes"] == []
    assert f"{KEY}.pdf: the words quoted were not found" in capsys.readouterr().out


def _rebuilt(pdf: bytes) -> bytes:
    """A PDF whose objects moved, without its table of where they are: poppler makes it again."""
    return pdf[: pdf.rindex(b"xref", 0, pdf.rindex(b"startxref"))] + pdf[pdf.rindex(b"trailer") :]


def _shown(project: Path, pdf: bytes) -> source_pages.Shown:
    (project / "literature" / "sources" / f"{KEY}.pdf").write_bytes(pdf)
    pages = source_pages.SourcePages(load_project(project)[0])
    quoted = pages.quoted([{"key": KEY, "file": f"literature/sources/{KEY}.pdf",
                            "passage": QUOTE}])  # fmt: skip
    pages.draw(quoted, 110)
    return pages.shown(quoted[0], 110)


@needs_poppler
def test_a_page_cropped_is_outlined_where_its_words_are_and_one_turned_is_not(
    stored: Path,
) -> None:
    """Poppler places the words on the sheet and draws the sheet, so a crop changes neither; a
    page turned on its side is drawn as it is read, and its words are placed as it is set."""
    as_set = _shown(stored, PDF)
    cropped = _shown(stored, _rebuilt(PDF.replace(
        b"/MediaBox [0 0 ", b"/CropBox [30 40 400 500] /MediaBox [0 0 ")))  # fmt: skip
    assert as_set.pages[0].boxes
    assert [one.boxes for one in cropped.pages] == [one.boxes for one in as_set.pages]
    assert source_pages._size(cropped.pages[0].picture) == source_pages._size(
        as_set.pages[0].picture)
    turned = _shown(stored, _rebuilt(PDF.replace(
        b"/MediaBox [0 0 ", b"/Rotate 90 /MediaBox [0 0 ")))  # fmt: skip
    assert turned.pages and all(one.boxes == () for one in turned.pages)
