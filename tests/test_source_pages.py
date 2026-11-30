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
            if text == "|":
                body += '</block><block xMin="50" yMin="100" xMax="550" yMax="800">'
                continue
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
    return [(page.number, page.text.characters[start:end])
            for page, start, end in source_pages.stands(read, passage)]  # fmt: skip


def test_a_passage_is_found_over_line_ends_hyphens_and_ligatures() -> None:
    found = _stands("An “effective” re-analysis was pre‑specified.",
                    ["Other words here."],
                    ["An “eﬀective” re-analy-", "sis was pre-specified. More."])  # fmt: skip
    assert found == [(2, 'an"effective"reanalysiswasprespecified.')]


@pytest.mark.parametrize("foot", [
    "12 Running foot", "*Correspondence to A.", "© 2021", "Downloaded from", "(Continued)",
    "- 12 -", "\N{EN DASH} 12 \N{EN DASH}", "\N{EM DASH}\N{EM DASH}",
])
def test_what_stands_under_a_block_says_nothing_of_its_last_dash(foot: str) -> None:
    """Round 4 of #895: a typesetter's hyphen at a page's end was judged by the page's foot."""
    halves = ["The crude incidence of drug-induced hepatic in-", "|", foot]
    assert len(_stands(QUOTE, halves, ["jury was 14 per 100 000 person-years."])) == 2
    quote = "a whole cohort of patients, 10 to 15, and 20-25 patients who were treated later"
    for last in ("a whole cohort of patients, 10 to 15, and 20 \N{EN DASH}",
                 "a whole cohort of patients, 10 to 15, and 20-"):  # fmt: skip
        assert len(_stands(quote, [last, "|", foot], ["25 patients who were treated later"])) == 2
    assert _stands(quote.replace("20-25", "2025"), [last, "|", foot],
                   ["25 patients who were treated later"]) == []  # fmt: skip
    # Nor a foot's or a head's own dashes of the passage (round 5).
    given, rest = "The drug was given in the trial to", "25 patients who were treated later"
    assert len(_stands(f"{given} {rest}", [given, "|", foot], [rest])) == 2
    assert len(_stands(f"{given} {rest}", [given], [foot, "|", rest])) == 2
    assert len(_stands(rest, [foot, "|", f"{rest}."])) == 1
    assert _stands(quote, ["a whole cohort of patients, 10 to 15, and 20", "|", foot],
                   ["25 patients who were treated later"]) == []  # fmt: skip


def test_what_stands_before_a_passage_is_no_part_of_it() -> None:
    """Round 5 of #895: the dash before its first character was compared."""
    for before in ("All had an outcome \N{EM DASH} ", "\N{EN DASH} ", "A range of 9\N{EN DASH}"):
        assert _stands("12 of 40 patients recovered fully",
                       [f"{before}12 of 40 patients recovered fully"]) != []  # fmt: skip


def test_a_sign_that_opens_a_page_and_a_passage_that_runs_on_is_asked() -> None:
    """Round 7 of #895."""
    opens, rest = "0.5 points a year in all of them", "and the second part is on another page."
    signed = "−" + opens
    assert len(_stands(f"{signed} {rest}", [signed], [rest])) == 2
    assert _stands(f"{signed} {rest}", [opens], [rest]) == []


def test_a_sign_set_apart_is_outlined_with_its_number() -> None:
    """Round 5 of #895; the sign ends its line, where nothing else of the line is past it."""
    read = source_pages._pages(_markup(["the slope was \N{MINUS SIGN}", "0.5 per year"]))
    ((page, start, end),) = source_pages.stands(read, "the slope was \N{MINUS SIGN} 0.5 per year")
    (first, _second) = page.boxes(start, end)
    sign = page.words[3][1]
    assert round(first[0] + first[2], 1) == round(100 * sign[2] / 600, 1)


@pytest.mark.parametrize(("quote", "printed"), [
    ("was 1.4 per 100 000 person-years", "was 14 per 100 000 person-years"),
    ("a difference with p<0.05 was found", "a difference with p>0.05 was found"),
    ("the slope of the line was \N{MINUS SIGN}0.5 a year", "the slope of the line was 0.5 a year"),
    ("the slope of the line was \N{MINUS SIGN} 0.5 a year", "the slope of the line was 0.5 a year"),
    ("95% CI (\N{MINUS SIGN}0.5 to 0.3) for it", "95% CI (0.5 to 0.3) for it"),
    ("with a slope of β=\N{MINUS SIGN}0.5 a year", "with a slope of β=0.5 a year"),
    ("at 5×10\N{SUPERSCRIPT MINUS}\N{SUPERSCRIPT EIGHT} in all of them",
     "at 5×10\N{SUPERSCRIPT EIGHT} in all of them"),
    ("10\N{EN DASH}15 patients were treated", "1015 patients were treated"),
    ("1015 patients were treated", "10\N{EN DASH} 15 patients were treated"),
    ("the correlation was r = \N{MINUS SIGN}.45 in all", "the correlation was r = .45 in all"),
    ("a change of \N{MINUS SIGN}(0.5) in all of them", "a change of (0.5) in all of them"),
    ("\N{MINUS SIGN}0.5 points a year in all of them", "0.5 points a year in all of them"),
    ("\N{MINUS SIGN}0.5 points a year in all", "the slope was 0.5 points a year in all of them"),
])
def test_a_number_that_is_another_is_not_found(quote: str, printed: str) -> None:
    """Round 1 of #895: by its letters and digits alone, "1.4" stood where "14" is printed."""
    assert _stands(quote, [printed]) == [] and _stands(quote, [quote]) != []


def test_a_range_is_found_however_its_dash_is_written_and_set() -> None:
    assert _stands("10-15 patients were treated", ["10 \N{EN DASH}15 patients were treated"]) != []
    assert _stands("the drug-induced injury of COVID-19 patients",
                   ["the drug-", "induced in-", "jury of COVID\N{EN DASH}19 patients"]) != []
    for said in ("cases \N{EN DASH} all of them \N{EN DASH} recovered",
                 "cases\N{EM DASH}all of them\N{EM DASH}recovered"):  # fmt: skip
        assert _stands("cases - all of them - recovered", [said]) != []
    assert _stands("10--15 patients were treated", ["10\N{EN DASH}15 patients were treated"]) != []
    for lines in (
        ["of COVID-", "19 in 10\N{EN DASH}", "15 patients"],
        ["of COVID-19 in 10-15 patients"],
    ):
        assert _stands("of COVID\N{HYPHEN}19 in 10\N{EN DASH}15 patients", lines) != []


#: Two blocks of a page are parted by "|".
RUNS_ON = "The first part of this sentence is here and the second part is on another page."


def test_a_passage_that_runs_on_is_found_in_its_two_parts() -> None:
    found = _stands(RUNS_ON, ["The first part of this sentence is here", "|", "12 Running foot"],
                    ["Running head", "|", "and the second part is on another page."])  # fmt: skip
    assert [number for number, _ in found] == [1, 2]
    assert "".join(text for _, text in found) == source_pages.folded(RUNS_ON)
    within = _stands(RUNS_ON, ["The first part of this sentence is here", "|",
                               "Figure 1. A caption between the two.", "|",
                               "and the second part is on another page."])  # fmt: skip
    assert [number for number, _ in within] == [1, 1]


def test_two_sentences_of_a_page_are_no_passage_of_it() -> None:
    """Round 1 of #895: each half stood somewhere on the page, and both were outlined as a
    passage the PDF does not hold."""
    quote = "Incidence of hepatic injury was 14 per 100 000 person-years"
    said = ["Incidence of hepatic injury was not measured.",
            "Incidence of renal injury was 14 per 100 000 person-years."]
    assert _stands(quote, said) == []
    assert _stands(quote, [said[0], "|", said[1]]) == []
    assert _stands(quote, said[:1], said[1:]) == []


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
    assert {"key": KEY, "files": [f"literature/sources/{KEY}.pdf"], "passage": QUOTE} in named[0]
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
    assert {"key": key, "files": [f"literature/sources/{key}.pdf"],
            "passage": "A signal was detected for the class as a whole"} in named  # fmt: skip


def test_an_abstract_s_page_is_said_to_be_the_abstract_s(stored: Path) -> None:
    """Round 1 of #895: the page was shown beside words that nothing held the quote to the
    work."""
    folder = stored / "literature"
    abstract = folder / "sources" / f"{KEY}.abstract.pdf"
    (folder / "sources" / f"{KEY}.pdf").rename(abstract)
    (folder / "sources" / f"{KEY}.txt").unlink()
    ledger = folder / "ledger.yaml"
    text = ledger.read_text(encoding="utf-8").replace(f"{KEY}.pdf", f"{KEY}.abstract.pdf")
    ledger.write_text(text.replace("depth: full-text", "depth: abstract-only"), encoding="utf-8")
    document, _unread = produce(load_project(stored)[0])
    item = next(one for one in document["items"] if one.get("sources"))
    (entry,) = item["unstored"]
    assert "nothing here holds them to the work: a page of the abstract" in entry["says"]
    assert "is not the full text." in entry["says"]


def test_words_no_page_is_shown_of_keep_their_warning(stored: Path) -> None:
    """Round 2 of #895: a ledger quote from an abstract's PDF took it from a passage of the same
    work, which no page is shown of."""
    from manuscript_guard.checking.produce import ONLY_ABSTRACT, _unstored

    for paged in (set(), {"k"}):
        (entry,) = _unstored(lambda _key: (ONLY_ABSTRACT, "Only the abstract of @k is stored"),
                             ["k"], {"k"}, paged)  # fmt: skip
        assert "nothing here holds them to the work" in entry["says"]
        assert "page shown of it is" not in entry["says"], "none may be"
    (entry,) = _unstored(lambda _key: (ONLY_ABSTRACT, "Only the abstract of @k is stored"),
                         ["k"], set(), set())  # fmt: skip
    assert "this page shows none of its words" in entry["says"]


def test_the_first_of_a_work_s_pdfs_that_holds_the_passage_is_shown(tmp_path: Path) -> None:
    """Round 1 of #895: only the first was looked in."""
    pages = object.__new__(source_pages.SourcePages)
    main_, supplement = tmp_path / "a.pdf", tmp_path / "b.pdf"
    pages._shown, pages.not_drawn = {}, {}
    pages._read = {main_: source_pages._pages(_markup(["Another text altogether."])),
                   supplement: source_pages._pages(_markup([QUOTE]))}  # fmt: skip
    for one in (main_, supplement):
        one.write_bytes(PDF)
    shown = pages.shown((main_, supplement), QUOTE)
    assert shown.path == supplement and [page.number for page, _ in shown.pages] == [1]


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
    assert shown[0]["note"] == source_pages.NOT_DRAWN and "pdftoppm" in out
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
    out = capsys.readouterr().out
    assert "passage(s) have no page in the file" in out and "copies of cited works" not in out


def test_a_passage_too_short_to_place_is_said_so(
    stored: Path, no_poppler: None, capsys
) -> None:
    """Round 1 of #895: it was said not to be in the PDF, where nothing looked for it."""
    ledger = stored / "literature" / "ledger.yaml"
    ledger.write_text(ledger.read_text(encoding="utf-8").replace(QUOTE, "14 per 100"),
                      encoding="utf-8")  # fmt: skip
    assert main(["checker", "build", str(stored), "--all"]) == 0
    notes = {one["note"] for one in blocks(stored, "pdf")}
    assert source_pages.TOO_SHORT in notes and source_pages.NOT_FOUND not in notes


def test_what_is_of_this_computer_is_not_told_to_the_co_author(
    stored: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    """Round 1 of #895: the reason a program could not be run names it, by its path."""
    from manuscript_guard.auditing import pdf_layout

    def fails(path, found=None):
        raise pdf_layout.NotRebuilt("/home/ana/pdftotext could not be run")

    monkeypatch.setattr(source_pages, "renderer", lambda: "pdftoppm")
    monkeypatch.setattr(pdf_layout, "markup", fails)
    assert main(["checker", "build", str(stored), "--all"]) == 0
    assert "/home/ana/pdftotext could not be run" in capsys.readouterr().out, "the author's"
    assert "/home/ana" not in page_of(stored).read_text(encoding="utf-8")


def _shown_on(*numbers: int) -> source_pages.Shown:
    return source_pages.Shown(Path("x.pdf"), tuple(
        (source_pages._Page(number, 600.0, 800.0), ()) for number in numbers))  # fmt: skip


class _Pictures:
    """Pages drawn of 200 kB each, as a page is, and which were asked for."""

    def __init__(self) -> None:
        self.asked: list[int] = []
        self.not_drawn: dict[str, set[str]] = {}

    def picture(self, path: Path, number: int, *, draw: bool = True) -> bytes | None:
        if not draw:
            return None
        self.asked.append(number)
        return bytes([number]) * 200_000

    def digest(self, path: Path) -> str:
        return "0" * 64


def test_a_passage_on_two_pages_is_carried_whole_or_not_at_all() -> None:
    """Round 1 of #895: the first page was carried, and shown by nothing."""
    carried = source_pages.Carried(room=600_000)
    pictures = _Pictures()
    (_, _) = source_pages._blocks_of("k", _shown_on(1, 2), "a", pictures, carried)
    assert (carried.pictures, carried.left_out) == (2, 0)
    carried, pictures = source_pages.Carried(room=400_000), _Pictures()
    (left,) = source_pages._blocks_of("k", _shown_on(1, 2), "a", pictures, carried)
    assert pictures.asked == []
    assert left["kind"] == "none" and carried.files == {} and carried.left_out == 1


def test_no_page_is_drawn_that_there_is_no_room_for() -> None:
    """Round 2 of #895: there was room for 32 kB, and a page takes some 270."""
    pictures = _Pictures()
    carried = source_pages.Carried(room=150_000)
    (left,) = source_pages._blocks_of("k", _shown_on(7), "a", pictures, carried)
    assert pictures.asked == [] and "too large" in left["note"] and "(page 7)" in left["note"]


def test_a_page_carried_already_takes_no_more_room() -> None:
    """Round 4 of #895: it was counted again, and the second page was said to be too large."""
    class Cached(_Pictures):
        def picture(self, path: Path, number: int, *, draw: bool = True) -> bytes | None:
            if number in self.asked:
                return bytes([number]) * 200_000
            return super().picture(path, number, draw=draw)

    pictures, carried = Cached(), source_pages.Carried(room=670_000)
    source_pages._blocks_of("k", _shown_on(1), "a", pictures, carried)
    blocks = source_pages._blocks_of("k", _shown_on(1, 2), "b", pictures, carried)
    assert [block["kind"] for block in blocks] == ["page", "page"] and carried.pictures == 2


def test_each_page_is_captioned_by_the_key_that_cites_it(tmp_path: Path) -> None:
    """Round 1 of #895: one PDF of two keys was captioned by the first asked."""
    pictures, carried = _Pictures(), source_pages.Carried(room=10**6)
    for key in ("one", "other"):
        (block,) = source_pages._blocks_of(key, _shown_on(1), "a", pictures, carried)
        assert block["caption"] == f"@{key}, x.pdf, page 1 of the PDF"
    assert carried.pictures == 1


def test_a_round_of_very_many_passages_is_written(
    stored: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Round 1 of #895: the blocks of 2500 items passed what was kept for them, and no page was
    written. Each passage is of a page of its own here, so that the room is spent (round 2)."""
    from manuscript_guard.checking import build_page
    from manuscript_guard.checking.items import items_from

    monkeypatch.setattr(source_pages, "renderer", lambda: "pdftoppm")
    monkeypatch.setattr(source_pages, "_drawn", lambda _program, _path, number: (
        b"\xff\xd8" + number.to_bytes(4, "big") * 50_000))  # fmt: skip
    count = 2500
    said = [[f"passage {at} of the work, line {line} of it here" for line in range(12)]
            for at in range(count)]  # fmt: skip
    placed = source_pages._pages(_markup(*said))
    monkeypatch.setattr(source_pages.SourcePages, "_placed", lambda self, path: placed)
    document = {
        "schema": "manuscript-guard/checking/1", "title": "t",
        "groups": [{"id": "claim", "title": "t", "ask": "?", "seconds": 1}],
        "items": [{"id": f"i{at}", "group": "claim", "title": f"t{at}", "sources": [
            {"key": "k", "files": [f"literature/sources/{KEY}.pdf"],
             "passage": " ".join(said[at])}]} for at in range(count)],
    }  # fmt: skip
    project = load_project(stored)[0]
    items = items_from(document, stored / "checks" / "items.json")
    sources = source_pages.SourcePages(project)
    built = build_page(items, person="Ada", title="t", out=tmp_path / "page.html",
                       sources=sources)  # fmt: skip
    assert MAX_BUNDLE_BYTES * 0.9 < built.size < MAX_BUNDLE_BYTES
    (held,) = sources.carried
    assert held.left_out > 2000 and held.pictures + held.left_out == count


def test_a_file_outside_the_literature_is_never_sent(stored: Path) -> None:
    secret = stored / "secret.pdf"
    secret.write_bytes(PDF)
    pages = source_pages.SourcePages(load_project(stored)[0])
    for named in ("secret.pdf", "literature/../secret.pdf", str(secret), "literature/ledger.yaml",
                  "literature/sources/absent.pdf", ""):  # fmt: skip
        assert pages.files([named]) == (), named
    assert len(pages.files([f"literature/sources/{KEY}.pdf"])) == 1


def test_a_linked_folder_of_sources_is_read_as_the_project_s(stored: Path, tmp_path: Path) -> None:
    """Round 1 of #895: resolved, its files were outside the project, and none was shown."""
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
    assert len(pages.files([f"literature/sources/{KEY}.pdf"])) == 1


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


def test_the_rule_for_git_names_the_folder_the_pages_are_in(
    stored: Path, no_poppler: None, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Round 1 of #895: the rule was `checks/`'s whatever the folder, and every page was named
    where git could not be asked."""
    import subprocess

    from manuscript_guard.literature import away

    subprocess.run(["git", "init", "-q", str(stored)], check=True)
    (stored / ".gitignore").write_text("build/\n", encoding="utf-8")
    wanted = ["checker", "build", str(stored), "--all", "-o", str(stored / "drafts")]
    assert main(wanted) == 0
    assert "add `drafts/check-*.html` to .gitignore" in capsys.readouterr().out
    one = ["checker", "build", str(stored), "--for", "Ada Example", "-o"]
    assert main([*one, str(stored / "drafts" / "ada.html")]) == 0
    assert "add `drafts/ada.html` to .gitignore" in capsys.readouterr().out
    # A name's own brackets are no pattern's (round 3).
    assert main([*one, str(stored / "drafts" / "ada [v2].html")]) == 0
    rule = capsys.readouterr().out.split("add `")[1].split("`")[0]
    (stored / ".gitignore").write_text(f"{rule}\n", encoding="utf-8")
    asked = subprocess.run(["git", "-C", str(stored), "check-ignore", "drafts/ada [v2].html"],
                           capture_output=True, text=True, check=False)  # fmt: skip
    assert asked.returncode == 0, rule
    monkeypatch.setattr(away, "asked_of_git", lambda project, paths: None)
    assert main(wanted) == 0
    assert "git would take" not in capsys.readouterr().out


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
    assert first["note"] == source_pages.NOT_FOUND
    assert first["page"] is None
    assert source_pages.NOT_FOUND in capsys.readouterr().out
