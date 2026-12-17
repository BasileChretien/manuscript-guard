"""A PDF's word cut at a line's end, as the audit stages a PDF's text for G6 and G14
(`auditing.gates._joined`, `auditing.gates._hyphens_put_back`).

Under poppler, whose lines the audit rebuilds into paragraphs, a word cut at a line's end
stays in two parts, "com-" and "prises", and G14 read "prises" as the British spelling of
"prizes". Xpdf's pdftotext joins every such word and drops its hyphen, a compound's too, and
that is held to, but a compound the paper prints with its hyphen inside a line keeps it there
(Basile, 2026-12-16, "As Xpdf, paper's own"). Under Xpdf, a short form joined across a line's
end loses its hyphen, "GPS-" and "RT" become "GPSRT", and G14 read it as a form never
defined: where the paper prints it with the hyphen it is read so (Basile, 2026-12-15,
"Hyphen-dropped only")."""

from __future__ import annotations

import pytest

from manuscript_guard.auditing.gates import _hyphens_put_back, _joined


def _join(*texts: str, paragraphs: tuple[int, ...] | None = None,
          headings: dict | None = None) -> list[str]:  # fmt: skip
    joined, _cited = _joined(list(texts), list(texts), paragraphs or (1,) * len(texts),
                             headings or {})
    return joined


def test_a_lower_case_word_cut_at_a_line_s_end_is_joined_without_its_hyphen() -> None:
    assert _join("The sample com-", "prises forty kites.") == ["The sample comprises",
                                                               "forty kites."]


def test_a_word_cut_that_held_the_rest_of_its_line_alone_leaves_the_line_empty() -> None:
    assert _join("The sample com-", "prises", "forty kites.") == ["The sample comprises", "",
                                                                  "forty kites."]


def test_a_compound_the_paper_prints_with_its_hyphen_keeps_it() -> None:
    joined = _join("The winds are well-", "known on the coast.", "A well-known wind blew.")
    assert joined[0] == "The winds are well-known"


def test_a_compound_printed_with_its_hyphen_in_another_case_keeps_it() -> None:
    joined = _join("Well-known winds blew.", "The winds are well-", "known on the coast.")
    assert joined[1] == "The winds are well-known"


def test_a_compound_the_paper_never_prints_with_its_hyphen_is_joined_as_xpdf_joins_it() -> None:
    assert _join("The winds are well-", "known on the coast.")[0] == "The winds are wellknown"


def test_a_word_of_three_parts_keeps_the_hyphen_it_prints_and_drops_the_cut_one() -> None:
    assert _join("the co-occur-", "rence of winds")[0] == "the co-occurrence"


def test_the_rest_of_a_cut_word_takes_its_own_hyphen_and_stops_at_a_mark() -> None:
    joined = _join("a re-", "analysis-based count, read", "A re-analysis held.")
    assert joined[:2] == ["a re-analysis-based", "count, read"]


def test_a_short_form_cut_at_its_hyphen_still_keeps_it() -> None:
    assert _join("the (RE-", "AIM) frame")[0] == "the (RE-AIM"


@pytest.mark.parametrize("texts", [
    # A web address cut at one of its hyphens.
    ("see https://example.org/kites-and-", "winds/report for it"),
    # A rest that opens on a capital: Xpdf joins it, and so would G14's reading of a name.
    ("an anti-", "Inflammatory arm"),
    # A rest that opens on a digit.
    ("the pre-", "2019 cohort"),
    # A hyphen that stands alone.
    ("the winds -", "known to all"),
    # A hyphen proper and a soft hyphen: only a hyphen-minus cuts a word.
    ("The sample com\u2010", "prises forty kites."),
    ("The sample com\u00ad", "prises forty kites."),
    # A suspended hyphen, before "and", "or" or "versus": Xpdf joins it, "firstand" (round 1
    # of #1123).
    ("first-", "and second-order winds"),
    ("the short-", "or long-term arm"),
    ("the short-", "versus long-term arm"),
    # Before "vs", and before "to" or "nor" with a hyphened word after it (round 3 of #1123).
    ("in low-", "vs. high-income sites"),
    ("from low-", "to middle-income towns"),
    ("Most sites were in low-", "to middle-income countries (LMICs)."),
    ("neither short-", "nor long-term use"),
    # A second suspended hyphen next, or a hyphened word that opens on a digit (round 4).
    ("Sites were in low-", "to middle- and high-income countries."),
    ("a two-", "to 3-fold rise"),
])
def test_no_other_line_s_end_is_joined(texts: tuple[str, ...]) -> None:
    assert _join(*texts) == list(texts)


def test_a_word_cut_before_a_rest_that_is_a_word_is_joined() -> None:
    """Round 2 of #1123: "do-" then "nor" is "donor", as Xpdf gives it."""
    assert _join("Each kidney do-", "nor was matched.")[0] == "Each kidney donor"
    assert _join("The mi-", "nor allele was rare.")[0] == "The minor"
    assert _join("A pho-", "to was taken.")[0] == "A photo"


def test_a_word_cut_before_and_or_or_or_before_to_and_a_hyphened_word_stays_cut() -> None:
    assert _join("at the Rol-", "and Garros final") == ["at the Rol-", "and Garros final"]
    assert _join("on a col-", "or scale") == ["on a col-", "or scale"]
    assert _join("A pho-", "to self-portrait hung.") == ["A pho-", "to self-portrait hung."]


def test_a_suspended_hyphen_before_to_or_nor_and_a_plain_word_is_joined() -> None:
    """Known gaps: before "to" or "nor", a hyphen is suspended only where a hyphened word
    comes next on the line (round 4 of #1123)."""
    assert _join("in low-", "to middle income countries")[0] == "in lowto"
    assert _join("neither short-", "nor long term use")[0] == "neither shortnor"


def test_a_word_is_not_joined_across_two_paragraphs_or_into_a_heading() -> None:
    assert _join("The sample com-", "prises kites.", paragraphs=(1, 2)) == [
        "The sample com-", "prises kites."]
    assert _join("The sample com-", "prises kites.", headings={2: ("prises", 1)}) == [
        "The sample com-", "prises kites."]


def test_g6_s_copy_is_joined_as_the_text_is() -> None:
    texts = ["The sample com-", "prises kites.", "Well-known winds.", "They are well-",
             "known."]
    cited = [*texts[:4], "known. [3]"]
    joined, joined_cited = _joined(texts, cited, (1,) * 5, {})
    assert joined[:2] == ["The sample comprises", "kites."]
    assert joined_cited[:2] == ["The sample comprises", "kites."]
    assert joined_cited[3:] == ["They are well-known", ". [3]"]


def test_a_short_form_printed_without_its_hyphen_is_read_with_it() -> None:
    texts = ["Real-time GPS (GPS-RT) was read.", "The GPSRT cases rose."]
    assert _hyphens_put_back(texts) == [texts[0], "The GPS-RT cases rose."]


def test_a_form_of_several_hyphens_and_digits_is_put_back_too() -> None:
    texts = ["SARS-CoV-2 and IL-6 were read.", "SARSCoV2 rose, and IL6 fell."]
    assert _hyphens_put_back(texts)[1] == "SARS-CoV-2 rose, and IL-6 fell."


@pytest.mark.parametrize("texts", [
    # Two hyphened forms give the same word: which one it is cannot be told.
    ("AB-C and A-BC were read.", "ABC rose."),
    ("AB-CD and ABC-D were read.", "ABCD rose."),
    # A first part of one letter: no short form.
    ("T-cell counts were read.", "Tcell counts rose."),
    # A compound in lower case.
    ("A well-known wind.", "A wellknown wind."),
    # A name.
    ("Kaplan-Meier curves.", "KaplanMeier curves."),
    # The form inside a longer word or a hyphened one.
    ("GPS-RT was read.", "GPSRTs and pre-GPSRT rose."),
])
def test_no_other_word_takes_a_hyphen(texts: tuple[str, ...]) -> None:
    assert _hyphens_put_back(list(texts)) == list(texts)
