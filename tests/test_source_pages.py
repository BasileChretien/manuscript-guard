"""The page of the cited work a co-author reads (#806).

A co-author asked whether a source says what a sentence says had the quoted words and no source.
Where the work's PDF is stored, the page its passage stands on travels with the item, drawn by
poppler with the passage outlined; where none can be drawn, the PDF itself.
"""

from __future__ import annotations

import base64
import json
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
    """Poppler's markup of pages of lines, ten points a line and six a letter."""
    written = []
    for lines in pages:
        body = ""
        for at, text in enumerate(lines):
            top, left, words = 100 + 10 * at, 50.0, ""
            for word in text.split():
                right = left + 6 * len(word)
                words += (f'<word xMin="{left}" yMin="{top}" xMax="{right}" yMax="{top + 8}">'
                          f"{word}</word>")  # fmt: skip
                left = right + 3
            box = f'xMin="50" yMin="{top}" xMax="{left}" yMax="{top + 8}"'
            body += f"<line {box}>{words}</line>"
        box = 'xMin="50" yMin="100" xMax="550" yMax="800"'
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


def test_a_passage_that_runs_on_is_found_in_its_two_parts() -> None:
    passage = "The first part of this sentence is here and the second part is on another page."
    found = _stands(passage, ["The first part of this sentence is here", "12 Running foot"],
                    ["Running head", "and the second part is on another page."])  # fmt: skip
    assert [number for number, _ in found] == [1, 2]
    assert "".join(text for _, text in found) == source_pages.letters(passage)
    within = _stands(passage, ["The first part of this sentence is here",
                               "Figure 1. A caption between the two.",
                               "and the second part is on another page."])  # fmt: skip
    assert [number for number, _ in within] == [1, 1]


def test_a_passage_printed_twice_is_outlined_where_it_stands_first() -> None:
    """A limit (DESIGN.md, Known gaps)."""
    said = "The same sentence stands twice."
    assert [number for number, _ in _stands(said, ["Abstract", said], ["Results", said])] == [1]


@pytest.mark.parametrize("passage", ["", "14 per", "words that are nowhere in this document"])
def test_a_passage_that_is_not_there_or_too_short_stands_nowhere(passage: str) -> None:
    assert _stands(passage, ["14 per 100 000", "The words of this document."]) == []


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


def test_a_work_cited_with_no_passage_shows_no_page(stored: Path) -> None:
    """A limit (DESIGN.md, Known gaps): no page of it is the one to read."""
    folder = stored / "literature"
    ledger = folder / "ledger.yaml"
    record = yaml.safe_load(ledger.read_text(encoding="utf-8"))
    record["entries"] = [one for one in record["entries"] if one["citekey"] != KEY]
    ledger.write_text(yaml.safe_dump(record), encoding="utf-8")
    document, _unread = produce(load_project(stored)[0])
    assert any(KEY in json.dumps(item["facts"]) for item in document["items"])
    assert not any(item.get("sources") for item in document["items"])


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
    assert "pdftoppm" in shown[0]["note"]
    data = payload(page_of(stored))
    (name,) = {one["pdf"] for one in shown}
    assert list(data["files"]) == [name]
    kind, _, carried = data["files"][name].partition(",")
    assert kind == "data:application/pdf;base64" and base64.b64decode(carried) == PDF
    assert all("sources" not in item for item in data["items"]), "where a file is stays here"
    assert "Each file holds copies of cited works (1 PDF(s) whole)" in out
    assert "do not post it or forward it" in out
    assert f"{KEY}.pdf: no page of it could be drawn where this was built" in out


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
    monkeypatch.setattr(source_pages, "_drawn", lambda program, path, number: b"\xff\xd8 drawn")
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
def test_a_passage_the_pdf_does_not_give_travels_with_the_pdf(stored: Path, capsys) -> None:
    (stored / "literature" / "sources" / f"{KEY}.pdf").write_bytes(
        typeset(["Another paper altogether."], columns=1))
    assert main(["checker", "build", str(stored), "--all"]) == 0
    (first, *_rest) = blocks(stored, "pdf")
    assert first["note"] == "the passage was not found in the text of this PDF"
    assert first["page"] is None
    assert "was not found in the text of this PDF" in capsys.readouterr().out
