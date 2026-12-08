"""A PDF's reference list that prints no number, told into entries (`auditing.unnumbered`;
Basile, 2026-12-08, "Indent, then shape").

The reading measure of 2026-12-07 found 1,987 entries of 26 of its 200 PDFs not told apart
for this one reason: a list by author and year, whose first line carries no number. Each
test here is a list as one of those PDFs sets it.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from manuscript_guard.auditing import unnumbered
from manuscript_guard.auditing.references import UNNUMBERED, UNTOLD, census_of_printed
from manuscript_guard.auditing.unnumbered import INDENT, INDENTED, SHAPE, Set

sys.path.insert(0, str(Path(__file__).parent))

#: A list by author each of whose entries opens as an author's name does.
BY_AUTHOR = [
    "Abel A, Baker B (2019) A first study of things. J Things",
    "12:345-356. https://doi.org/10.5555/a.1",
    "Baker B, Abel A (2020) A second study of the same",
    "things, at more length. J Things 13:1-9.",
    "Cole C (2018) A book of things. Thing Press, Paris.",
    "Dunn D, Cole C (2021) A fourth study. J Things 14:2-8.",
    "Evans E (2022) A fifth. J Things 15:3-4. doi:10.5555/e.5",
]
#: One whose entries open on a body's name, which no shape reads, and of which one ends
#: with no stop: only where each line is set tells its entries apart.
BY_BODY = [
    "American Diabetes Association, 2006. Diagnosis and",
    "classification of things. Diabetes Care 29, S43",
    "Baker, B., 2007. A book of things. Thing Press, Paris",
    "Centers for Disease Control, 2010. A report",
    "on many things",
    "Dunn, D., 2011. Things again. J. Things 3, 4.",
    "European Thing Agency, 2012. Guidance. ETA, Paris.",
    "Ford, F., 2013. Last. J. Things 5, 6.",
]
#: Which of its lines open an entry.
OPENS = [True, False, True, True, False, True, True, True]


def _census(lines: list[str], places=None, cited: str = "As shown.\n"):
    text = "\n".join(["References", *lines]) + "\n"
    set_at = None if places is None else (lambda: [None, *places])
    return census_of_printed(Path("p.pdf"), text, [(0, len(lines) + 1)], cited, [], set_at)


def _set(opens: list[bool], out: float = 56.0, into: float = 68.0) -> list[Set]:
    """Each line a line lower on one page, an entry's first set at `out` and the lines it
    goes on with at `into`."""
    return [Set(1, out if here else into, 100.0 + 11.0 * at) for at, here in enumerate(opens)]


def test_a_list_with_no_number_is_told_into_entries_by_how_each_line_opens() -> None:
    """With no word's place (Xpdf's pdftotext, or none asked), a line opens an entry where
    it starts as an author's name does after a line that ends an entry; the list that gives
    is in alphabetical order, so it is kept, and each entry holds its own identifier."""
    census = _census(BY_AUTHOR)
    assert (census.style, census.untold, census.split) == (UNNUMBERED, "", SHAPE)
    assert [(entry.label, entry.line, entry.number) for entry in census.entries] == [
        ("entry 1 of the list", 2, None), ("entry 2 of the list", 4, None),
        ("entry 3 of the list", 6, None), ("entry 4 of the list", 7, None),
        ("entry 5 of the list", 8, None)]
    assert census.entries[0].text == f"{BY_AUTHOR[0]} {BY_AUTHOR[1]}"
    assert [entry.dois for entry in census.entries] == [
        ("10.5555/a.1",), (), (), (), ("10.5555/e.5",)]
    assert census.problems == [] and not census.uncited


def test_a_list_that_hangs_is_told_into_entries_by_where_each_line_is_set() -> None:
    """Elsevier's and Wiley's lists by author hang: an entry's first line is set left of the
    lines it goes on with. Where each line is set tells an entry whose author is a body,
    which no shape reads, and one that ends with no stop; without the places, the shape
    opens two entries of the six and the list stays not told apart."""
    census = _census(BY_BODY, _set(OPENS))
    assert (census.style, census.split) == (UNNUMBERED, INDENT)
    assert [entry.line for entry in census.entries] == [2, 4, 5, 7, 8, 9]
    assert census.entries[2].text == "Centers for Disease Control, 2010. A report on many things"
    assert _census(BY_BODY).style == UNTOLD


def test_a_list_whose_entries_open_set_in_is_told_into_entries_too() -> None:
    """Frontiers sets an entry's first line right of the lines it goes on with, a
    paragraph's indent. Read as a list that hangs, its lines that go on would each open an
    entry, in no order; read the other way it is in order, and that reading is kept."""
    census = _census(BY_BODY, _set(OPENS, out=64.0, into=56.0))
    assert (census.style, census.split) == (UNNUMBERED, INDENTED)
    assert [entry.line for entry in census.entries] == [2, 4, 5, 7, 8, 9]


def test_a_list_in_no_alphabetical_order_stays_not_told_apart() -> None:
    """A list by author as cited, or one whose lines open on no author: neither way gives a
    list in order, so it is refused, why is said, and each identifier is looked up alone,
    as before."""
    lines = [*BY_AUTHOR[5:], *BY_AUTHOR[2:5], *BY_AUTHOR[:2]]
    census = _census(lines)
    assert census.style == UNTOLD and census.split == ""
    assert census.untold == ("its first entry carries no number, and its lines told into "
                             "entries by how each line opens give no list in alphabetical "
                             "order")
    assert [entry.dois for entry in census.entries] == [("10.5555/e.5",), ("10.5555/a.1",)]
    placed = _census([BY_BODY[at] for at in (5, 6, 0, 1, 2, 3, 4, 7)],
                     _set([True, True, True, False, True, True, False, True]))
    assert placed.untold.endswith("by where each line is set or by how each line opens give "
                                  "no list in alphabetical order")


def test_what_a_pdf_sets_after_the_list_goes_on_its_last_entry() -> None:
    """Frontiers sets its statements of interests and of copyright after the list, under no
    heading the audit reads: by where they are set each would open an entry, out of order.
    The list ends at its last entry in order, and they go on it, as the lines after a
    numbered list's last number do."""
    after = ["Conflict of Interest: The authors declare none.",
             "Copyright 2020 Abel and Baker. This is an",
             "open-access article."]
    census = _census([*BY_BODY, *after], _set([*OPENS, True, True, False]))
    assert (census.style, len(census.entries)) == (UNNUMBERED, 6)
    assert census.entries[-1].text.endswith("open-access article.")
    assert census.entries[-1].text.startswith("Ford, F., 2013.")


def _one_line(names: list[str]) -> list[str]:
    return [f"{name} A (2010) Study number {at} of things. J Things 1:{at}-9."
            for at, name in enumerate(names, 1)]


def test_a_name_that_opens_on_a_letter_with_a_stroke_ends_no_list() -> None:
    """Round 1 of #980: Unicode gives no letter and accent for the first letter of "Łukasz",
    so it sorted after "z", the list was ended at it as its last entry in order, and the
    five entries after it went on it, a list of five where ten are printed. It is filed
    under L, as "Østergaard" under O and "Æbelø" under A; and one entry out of order among
    ten is still a list not told apart."""
    stroke, slashed, joined = chr(0x141), chr(0xD8), chr(0xC6)
    names = ["Abel", "Baker", "Cole", "Dunn", "Evans", "Ford", "Green", "Hall", "Jones",
             f"{stroke}ukasz"]
    census = _census(_one_line(sorted(names, key=lambda name: name.replace(stroke, "L"))))
    assert (census.style, len(census.entries)) == (UNNUMBERED, 10)
    assert [entry.text.split()[0] for entry in census.entries][-2:] == ["Jones", f"{stroke}ukasz"]
    filed = _one_line([f"{joined}bel{chr(0xF8)}", "Baker", "Cole", "Dunn", "Evans", "Ford",
                       "Nash", f"{slashed}stergaard", "Park", "Reed"])
    assert (_census(filed).style, len(_census(filed).entries)) == (UNNUMBERED, 10)
    assert [unnumbered.first_word(f"{name} A") for name in (
        f"{stroke}ukasz", f"{slashed}stergaard", f"{joined}bel", f"{chr(0x110)}ukić")] == [
            "lukasz", "ostergaard", "aebel", "dukic"]
    wrong = _one_line(["Abel", "Baker", "Cole", "Dunn", f"{stroke}ukasz", "Evans", "Ford",
                       "Green", "Hall", "Jones"])
    assert _census(wrong).style == UNTOLD
    assert _census(_one_line(["Abel", "Baker", "Cole", "Dunn", "Ewing", "Evans", "Ford",
                              "Green", "Hall", "Jones"])).style == UNTOLD


def test_an_entry_filed_out_of_its_place_ends_no_list() -> None:
    """Round 1 of #980: "van Dijk" filed under D sorts after every entry that follows it,
    so the list was ended at it and the entries after it, sixteen at most, went on it. An
    entry whose first word sorts after the next one's, where the next is in order after
    those before, ends no list: in a list long enough to be in order with one such entry,
    each entry after it is told apart. What the PDF sets after the list still goes on the
    list's last entry."""
    names = ["Abel", "Adams", "Baker", "Brown", "Clark", "Cole", "Davis", "Dunn", "Ellis",
             "Evans", "Ford", "Fox", "Green", "Hall", "Hill", "Jones", "King", "Lee", "van Dijk",
             "Nash", "Park", "Reed", "Zhou"]
    lines = _one_line(names)
    census = _census(lines)
    assert (census.style, census.split, len(census.entries)) == (UNNUMBERED, SHAPE, 23)
    after = ["Conflict of Interest: The authors declare none.",
             "Copyright 2020 Abel and Baker. This is an", "open-access article."]
    census = _census([*lines, *after])
    assert len(census.entries) == 23 and census.entries[-1].text.startswith("Zhou")
    assert census.entries[-1].text.endswith("open-access article.")
    assert unnumbered._ended(lines, [True] * 23) == [True] * 23


@pytest.mark.parametrize("names, statement", [
    (["Abel", "Baker", "Cole", "Park", "Reed"], "Publisher's Note: Springer Nature remains"),
    (["Abel", "Baker", "Cole", "Smith", "Wang"], "Supplementary Material is available"),
])  # fmt: skip
def test_the_last_entry_before_a_statement_is_not_one_filed_out_of_its_place(
    names: list[str], statement: str,
) -> None:
    """Round 2 of #980: a statement whose first word sorts between the last two entries',
    "Publisher's Note" after "Park" and "Reed", made the last entry read as one filed out
    of its place, and the statement opened an entry of a list that hangs. One opening in
    order after an entry says nothing: the list ends at its last entry, and the statement
    goes on it."""
    lines = [part for line in _one_line(names) for part in line.split(" of ")]
    lines += [statement, "neutral with regard to claims."]
    opens = [True, False] * 6
    assert unnumbered._ended(lines, opens) == [True, False] * 5 + [False] * 2
    census = _census(lines, _set(opens))
    assert (census.style, census.split, len(census.entries)) == (UNNUMBERED, INDENT, 5)
    assert census.entries[-1].text.endswith("neutral with regard to claims.")


@pytest.mark.parametrize("last, statements", [
    (["Lee", "Zhou"], ["Publisher's Note Springer Nature remains neutral with regard to",
                       "jurisdictional claims in published maps.",
                       "Springer Nature or its licensor holds exclusive rights to this",
                       "article under a publishing agreement."]),
    (["Smith", "Wang"], ["Supplementary Material",
                         "is given online.",
                         "The Supplementary Material for this article can be found",
                         "online at the journal's site."]),
])  # fmt: skip
def test_two_statements_in_order_after_a_long_list_are_no_entries(
    last: list[str], statements: list[str],
) -> None:
    """Round 3 of #980: two statements whose first words are in order between the last two
    entries', Springer's "Publisher's Note" and "Springer Nature or its licensor" after
    "Lee" and "Zhou", made the last entry read as filed out of its place, and in a list of
    twenty-two entries that hangs each statement was counted as a reference. Neither is an
    entry, which opens as an author's name does and holds a year: the list ends at its last
    entry, and both go on it."""
    names = ["Abel", "Adams", "Baker", "Brown", "Clark", "Cole", "Davis", "Dunn", "Ellis",
             "Evans", "Ford", "Fox", "Green", "Hall", "Hill", "Jones", "Katz", "Kim", "King",
             "Klein", *last]
    lines = [part for line in _one_line(names) for part in line.split(" of ")]
    opens = [True, False] * 24
    census = _census([*lines, *statements], _set(opens))
    assert (census.style, census.split, len(census.entries)) == (UNNUMBERED, INDENT, 22)
    assert census.entries[-1].text.startswith(last[-1])
    assert census.entries[-1].text.endswith(statements[-1])


@pytest.mark.parametrize("next_entry", [
    "Evans A (in press) Study number 7 of things. J Things 1:7-9.",
    "Evans A (n.d.) Study number 7 of things. J Things.",
    "European Thing Agency (2010) Study number 7 of things. J Things 1:7-9.",
    "Evans, Eric. 2010. Study number 7 of things. J Things 1:7-9.",
])  # fmt: skip
def test_an_entry_out_of_its_place_before_one_with_no_year_or_no_short_name_ends_the_list(
    next_entry: str,
) -> None:
    """Known gaps, "A PDF manuscript" (round 4 of #980; Basile, 2026-12-08, "Write the limit
    down"): an entry filed out of its place ends no list only where the two entries after
    it each open as an author's name does and hold a year. Where one of them holds none
    ("in press", "n.d."), or opens on a body's name or a given name in full, no later entry
    sorts at or after it and sixteen entries at most follow, the list is ended at it and
    every entry after goes on it: twenty-two entries are read as six. With a year and a
    short name on each, they are twenty-two; and where the entry so made holds two DOIs the
    list is not told apart."""
    names = ["Abel", "Baker", "Brown", "Cole", "Dunn", "van Dijk", "Evans", "Ford", "Fox",
             "Green", "Hall", "Hill", "Jones", "King", "Lee", "Nash", "Park", "Reed", "Smith",
             "Taylor", "Thomas", "Turner"]
    entries = _one_line(names)
    places = _set([True, False] * 22)

    def census(of: list[str]):
        return _census([part for line in of for part in line.split(" of ")], places)

    whole = census(entries)
    assert (whole.style, whole.split, len(whole.entries)) == (UNNUMBERED, INDENT, 22)
    entries[6] = next_entry
    cut = census(entries)
    assert (cut.style, cut.split, len(cut.entries)) == (UNNUMBERED, INDENT, 6)
    assert cut.entries[-1].text.startswith("van Dijk A (2010)")
    assert cut.entries[-1].text.endswith("things. J Things 1:22-9.")
    assert census([f"{line} doi:10.5555/x.{at}" for at, line in enumerate(entries)]).style == UNTOLD


def test_a_journal_s_line_that_opens_as_a_name_does_cuts_an_entry_of_a_long_list() -> None:
    """Known gaps, "A PDF manuscript" (round 1 of #980, finding 2): read by how each line
    opens, a line that opens on a journal's short name, "Am J Epidemiol", after a title that
    ends with a stop opens as an author's name does. In a list of twenty-one entries or
    more, one such line out of order is let through, and its entry is counted as two."""
    names = ["Abel", "Adams", "Baker", "Brown", "Clark", "Cole", "Davis", "Dunn", "Ellis",
             "Evans", "Ford", "Fox", "Green", "Hall", "Hill", "Jones", "King", "Lee", "Nash",
             "Park", "Reed"]
    lines = _one_line(names)
    lines[17:18] = ["Lee A (2010) Study number 18 of things.", "Am J Epidemiol 2010;1:18-9."]
    census = _census(lines)
    assert (census.style, len(census.entries)) == (UNNUMBERED, 22)
    assert census.entries[18].text == "Am J Epidemiol 2010;1:18-9."
    assert _census(lines[8:]).style == UNTOLD


def test_a_list_of_which_one_is_numbered_and_one_is_not_stays_not_told_apart() -> None:
    """Two lists under two headings, one numbered: as before, none is told apart."""
    text = "\n".join(["References", "1. Abel A. One.", "2. Baker B. Two.", "Further reading",
                      *BY_AUTHOR]) + "\n"
    census = census_of_printed(Path("p.pdf"), text, [(0, 3), (3, 11)], "As shown.\n", [])
    assert census.style == UNTOLD
    assert census.untold == "its first entry carries no number, so none is told from the next"


def test_an_entry_of_a_list_by_author_with_two_dois_tells_none_apart() -> None:
    """The rule a numbered list has, kept: two DOIs in one entry are two entries read as
    one, or an entry that gives a second, and no entry of the list is then told apart."""
    lines = [*BY_AUTHOR[:4], BY_AUTHOR[4] + " doi:10.5555/c.3 and doi:10.5555/c.4", *BY_AUTHOR[5:]]
    census = _census(lines)
    assert census.style == UNTOLD
    assert census.untold == "entry 3 of the list holds more than one DOI"


def _markup(pages: list[list[tuple[float, float, str]]]) -> str:
    """Poppler's `-bbox-layout` markup of pages whose lines are `(left, top, text)`."""
    out = ["<doc>"]
    for lines in pages:
        out.append('<page width="595.0" height="842.0"><flow><block xMin="50.0" yMin="90.0" '
                   'xMax="540.0" yMax="800.0">')
        for left, top, text in lines:
            words, x = [], left
            for word in text.split():
                words.append(f'<word xMin="{x:.1f}" yMin="{top:.1f}" xMax="{x + 20:.1f}" '
                             f'yMax="{top + 9:.1f}">{word}</word>')
                x += 25
            out.append(f'<line xMin="{left:.1f}" yMin="{top:.1f}" xMax="{x:.1f}" '
                       f'yMax="{top + 9:.1f}">{"".join(words)}</line>')
        out.append("</block></flow></page>")
    return "".join([*out, "</doc>"])


def test_a_line_of_the_text_is_placed_by_its_letters_on_its_page() -> None:
    """The text and the markup are two readings of the PDF. A line is found by its letters
    and digits on its page, the first such line not yet taken; a line the text gives in
    parts, "Mu", its accent and "ller" on lines of their own (an accent set as a glyph of
    its own, in The Rockefeller University Press's and Oxford's lists), is the one line of
    their letters together, and its later parts open nothing; and a line the markup does
    not hold so is not placed."""
    umlaut = chr(0xA8)
    marked = _markup([
        [(56.0, 100.0, f"Mu{umlaut}ller, A. (2019). One."), (68.0, 111.0, "of things."),
         (56.0, 122.0, "Nash, N. (2020). Two"), (68.0, 133.0, "of things.")],
        [(56.0, 100.0, "Owen, O. (2021). Three.")]])
    lines = ["Mu", f"{umlaut}ller, A. (2019). One.", "of things.", "Nash, N. (2020). Two",
             "of things.", "Owen, O. (2021). Three.", "Owen, O. (2021). Three.", "Page 3"]
    found = unnumbered.placed(marked, lines, [1, 1, 1, 1, 1, 2, 1, 2])
    assert found == [Set(1, 56.0, 100.0), Set(1, 56.0, 100.0, within=True),
                     Set(1, 68.0, 111.0), Set(1, 56.0, 122.0), Set(1, 68.0, 133.0),
                     Set(2, 56.0, 100.0), None, None]
    opens = unnumbered.by_indent(lines[:5], found[:5])
    assert opens == [True, False, False, True, False]


def test_a_list_too_few_of_whose_lines_are_placed_is_read_by_how_each_line_opens() -> None:
    """Where under `PLACED` of a list's lines are found in the markup, or the list is set at
    one edge, its indent says nothing, and its lines are read by how each opens."""
    few = [*_set([True, False, True]), None, None, None, None]
    assert unnumbered.by_indent(BY_AUTHOR, few) is None
    flush = [Set(1, 56.0, 100.0 + 11.0 * at) for at in range(len(BY_AUTHOR))]
    assert unnumbered.by_indent(BY_AUTHOR, flush) is None
    assert _census(BY_AUTHOR, flush).split == SHAPE


def test_two_columns_and_two_pages_are_each_read_by_their_own_edge() -> None:
    """A list goes on in the next column and on the next page, whose left edge is another:
    a line is held only to the line under it in its own column, so the first line of a
    column says nothing of the last of the one before, and the lines of a column all set
    alike open where their shape does: a body's name does not, an author's does."""
    lines = BY_BODY
    places = [Set(1, 56.0, 700.0), Set(1, 68.0, 711.0), Set(1, 56.0, 722.0),
              Set(1, 310.0, 100.0), Set(1, 322.0, 111.0), Set(1, 310.0, 122.0),
              Set(2, 40.0, 100.0), Set(2, 40.0, 111.0)]
    opens = unnumbered.by_indent(lines, places)
    assert opens == [True, False, True, True, False, True, False, True]
    assert unnumbered.by_shape(lines)[-2:] == [False, True]


def test_what_a_list_with_no_number_misreads() -> None:
    """Known gaps, "A PDF manuscript": read by how each line opens, an entry after one
    that ends with no stop, and one whose author is a body, go on the entry before; a list
    whose entries open on a bullet, one of fewer than five entries, and one sorted otherwise
    than by its first authors stay not told apart; and a second list in order after the
    first goes on the first's last entry."""
    lines = [BY_AUTHOR[0], BY_AUTHOR[1], "Baker B (2020) A book. Thing Press, Paris",
             "Cole C (2018) Three. J Things 1:2.", "Centers for Things (2019) A report.",
             *BY_AUTHOR[5:], "Ford F (2023) Six. J Things 2:3."]
    census = _census(lines)
    assert census.split == SHAPE and len(census.entries) == 5
    assert census.entries[1].text.endswith("Centers for Things (2019) A report.")
    assert "Cole C (2018)" in census.entries[1].text
    bullet = chr(0x2022)
    assert _census([f"{bullet} {line}" if line[0] in "ABCDE" and "(" in line else line
                    for line in BY_AUTHOR]).style == UNTOLD
    assert _census(BY_AUTHOR[:5]).style == UNTOLD
    by_year = ["Cole C (2018) One. J Things 1:2.", "Abel A (2019) Two. J Things 1:3.",
               "Baker B (2020) Three. J Things 1:4.", "Dunn D (2021) Four. J Things 1:5.",
               "Evans E (2022) Five. J Things 1:6.", "Able A (2023) Six. J Things 1:7."]
    assert _census(by_year).style == UNTOLD
    further = [f"{name} Z (2001) More. J Things 9:{at}." for at, name in enumerate(
        ("Adams", "Brown", "Clark", "Davis", "Ellis"), 1)]  # fmt: skip
    census = _census([*BY_AUTHOR, *further])
    assert len(census.entries) == 5 and census.entries[-1].text.endswith("J Things 9:5.")


def test_the_report_says_how_a_list_with_no_number_was_told_apart(capsys) -> None:
    """What the audit is worth is said where it is read: the list's line of the report says
    its entries were told apart, how, and that the order of the list is what kept them."""
    from manuscript_guard.audit import AuditReport
    from manuscript_guard.auditing import report as reporting

    census = _census(BY_AUTHOR)
    report = AuditReport(papers=(census.path,))
    report.references.append(census)
    said = " ".join(" ".join(reporting._references(report, _Show())).split())
    assert ("5 entries, 2 with a DOI, 0 with a PMID; not numbered, its entries told apart by "
            "how each line opens, an author's name after a line that ends an entry, and kept "
            "as the list they give is in alphabetical order") in said


class _Show:
    def __call__(self, path: Path) -> str:
        return path.name

    def at(self, path: Path, line: int) -> str:
        return f"{path.name}:{line}"


def test_a_pdf_s_list_that_hangs_is_read_by_its_indent_from_the_pdf_itself(tmp_path: Path) -> None:
    """From a PDF, with poppler's own word places: the audit asks them of a list with no
    number only, finds each line of the list in them, and tells its entries by where they
    are set."""
    from proof_pdf import LEADING, LEFT, TOP, Piece, knows_word_places, pdf

    from manuscript_guard import audit

    if not knows_word_places():
        pytest.skip("the pdftotext found gives no word's place (poppler's does)")
    body = ["A study of things", "Abel and Baker", "Results", "Things were seen in many.",
            "References"]
    pieces = [Piece(LEFT, TOP - LEADING * at, line) for at, line in enumerate(body)]
    pieces += [Piece(LEFT if here else LEFT + 12.0, TOP - LEADING * (len(body) + at), line)
               for at, (line, here) in enumerate(zip(BY_BODY, OPENS, strict=True))]
    paper = tmp_path / "paper.pdf"
    paper.write_bytes(pdf([pieces]))
    report = audit.AuditReport(papers=(paper,))
    audit._read_pdf(report, [], paper)
    census = report.references[0]
    assert (census.style, census.split, len(census.entries)) == (UNNUMBERED, INDENT, 6)
    assert census.entries[3].text == BY_BODY[5]
