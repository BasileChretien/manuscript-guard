"""An article whose journal is abbreviated with stops, or whose DOI is typed after its pages,
is sorted as one (Basile, 2026-12-08, "Both readings")."""

from __future__ import annotations

import pytest

from manuscript_guard.auditing import by_title, journal_stops

AUTHORS = "Aragaw, G., Chala, A., and Terefe, H. (2021). "
TITLE = "Spatial distribution of factors influencing sorghum anthracnose"


@pytest.mark.parametrize("end", [
    "Int. J. Pest Manage. 67, 20–31.",
    "Int. J. Pest Manage. 67, 20–31. doi: 10.1080/09670874.2019.1668075",
    "Phytopathology 81, 548–551. doi: 10.1094/Phyto-81-548",
    "Sci. Rep. 7:9368. doi: 10.1038/s41598-017-09599-y",
    "PLoS One 5:e12018. doi: 10.1371/journal. pone.0012018",
    "J. Cell Biol. 218, 2919–2944. doi:10.1083/jcb.201902117",
    "Front. Endocrinol. (Lausanne) 12:630526.",
])  # fmt: skip
def test_an_article_by_author_and_year_is_sorted_with_its_title(end: str) -> None:
    entry = f"{AUTHORS}{TITLE}. {end}"
    assert by_title.sort(entry).kind == by_title.ARTICLE
    said = by_title.cited(entry)
    assert said is not None
    assert (said.title, said.family, said.year) == (TITLE, "Aragaw", 2021)


def test_an_article_with_a_year_in_no_brackets_is_sorted_by_its_journal_with_stops() -> None:
    entry = ("Berman HM, Westbrook J, Bourne PE. 2000. The protein data bank. "
             "Nucleic Acids Res. 28:235–242.")  # fmt: skip
    assert by_title.sort(entry).kind == by_title.ARTICLE
    assert by_title.cited(entry).title == "The protein data bank"


@pytest.mark.parametrize(("entry", "title"), [
    ("Roe A (2003) Records of things in Canada. J. Records 23:345-350.",
     "Records of things in Canada"),
    ("Roe A (2003) Bonds of things. Biophys. J. 12:3-9.", "Bonds of things"),
    ("Roe A (2003) Bonds of things. Gastroenterol. 12:3-9.", "Bonds of things"),
])  # fmt: skip
def test_three_entries_held_not_sorted_until_2026_12_08_are_articles(entry: str, title: str) -> None:
    """They were pinned as not sorted in `test_audit_by_title.py`, a journal with a stop being
    read by no form; Basile's "Both readings" reads it."""
    assert by_title.sort(entry).kind == by_title.ARTICLE
    assert by_title.cited(entry).title == title


def test_the_entry_is_given_without_its_typed_doi_and_its_journal_s_stops() -> None:
    entry = f"{AUTHORS}{TITLE}. Int. J. Pest Manage. 67, 20–31. doi: 10.1080/0967.2019"
    assert journal_stops.without(entry) == (
        f"{AUTHORS}{TITLE}. Int J Pest Manage 67, 20–31.")
    assert journal_stops.without(f"{AUTHORS}{TITLE}. Phytopathology 81, 548–551.") is None


@pytest.mark.parametrize("entry", [
    # What stands after the stop is no journal's words.
    f"{AUTHORS}{TITLE}. And what was found there. Results in brief 67, 20–31.",
    # A part of a series alone: the title may go on to it.
    f"{AUTHORS}{TITLE}. Part II. 67, 20–31.",
    # A stop inside the title: which stop ends it is not known.
    f"{AUTHORS}Detection of Salmonella enterica ser. Typhimurium. Appl. Environ. Microbiol. "
    "67, 20–31.",
    # A book's chapter and a meeting, where a journal would stand.
    f"{AUTHORS}{TITLE}. In Handb. Plant Dis. 67, 20–31.",
    f"{AUTHORS}{TITLE}. Proc. Int. Conf. Plant Dis. 67, 20–31.",
    # No title printed, as crystallography's journals give an entry.
    "Cabeza, S., Pereyra, R. & Bruno, G. (2018). J. Appl. Cryst. 51, 420–427.",
    # A DOI typed after no pages.
    f"{AUTHORS}{TITLE}. Int. J. Pest Manage. doi: 10.1080/09670874.2019.1668075",
])  # fmt: skip
def test_what_is_no_title_and_journal_apart_stays_not_sorted(entry: str) -> None:
    assert by_title.sort(entry).kind == by_title.OTHER


def test_a_typed_doi_is_left_out_only_at_the_entry_s_end() -> None:
    """A DOI named inside a title, and an address after the pages, are left as they are."""
    inside = f"{AUTHORS}What doi: 10.1000/a says of a work. Phytopathology 81, 548–551."
    assert journal_stops.without(inside) is None
    address = (f"{AUTHORS}{TITLE}. Phytopathology 81, 548–551. "
               "Available at example.org/doi: 10.1000/a b c d")  # fmt: skip
    assert journal_stops.without(address) is None
