"""`journal_words`: whether the words of a journal's page say the value that a model gives a rule.

Each list of ways to say it is closed. What is held here is that the usual ones are in it, and that
words about something else, or that rule the value out, say nothing."""

from __future__ import annotations

from typing import Any

import pytest

from manuscript_guard.journal_words import says

STYLE, BLIND, ENGLISH = "references", "blinding", "english_variant"
SHAPE = "structure.abstract_structured"
TABLES, FIGURES, BOTH = "limits.tables", "limits.figures", "limits.display_items"
CITE = "Cite in the Vancouver style, with numbered references."
MAIN = "There should be no figures or tables in the main file"


def style(name: str | None = None, numbered: bool | None = None) -> dict[str, Any]:
    return {**({"style_name": name} if name else {}),
            **({"numbered": numbered} if numbered is not None else {})}  # fmt: skip


SAID = [
    (STYLE, style("Vancouver"), "Cite in the Vancouver style"),
    (STYLE, style("Vancouver", True), CITE),
    (STYLE, style("Vancouver"), "Use not the Harvard but the Vancouver style"),
    (STYLE, style(None, True), "References are numbered in the order they appear"),
    (STYLE, style(None, True), "Number the references consecutively"),
    (STYLE, style(None, True), "Cite references as superscript numerals"),
    (STYLE, style(None, True), "List references alphabetically, and numbered"),
    (STYLE, style("Harvard", False), "Use the Harvard (author-date) style of citation"),
    (STYLE, style(None, False), "Do not number the references"),
    (STYLE, style(None, False), "List the references alphabetically"),
    (STYLE, style(None, False), "Cite by author and year, not by number, in the text"),
    (BLIND, "single", "single- or double-blind review"),
    (BLIND, "double", "single- or double-blind review"),
    (BLIND, "double", "Peer review: Double\N{HYPHEN}blind"),
    (BLIND, "double", "Double anonymized review"),
    (BLIND, "triple", "Triple-masked peer review"),
    (BLIND, "open", "The journal has open peer review"),
    (BLIND, "open", "open, signed peer review"),
    (ENGLISH, "en-GB", "Use British English spelling"),
    (ENGLISH, "en-GB", "Use British, not American, spelling"),
    (ENGLISH, "en-GB", "English (UK) is the language"),
    (ENGLISH, "en-US", "Write in US English"),
    (ENGLISH, "en-US", "Spelling is American throughout"),
    (ENGLISH, "either", "Use British or American spelling, not both"),
    (SHAPE, True, "A structured abstract of no more than 250 words"),
    (SHAPE, True, "The abstract must not exceed 250 words and must be structured"),
    (SHAPE, True, "The abstract has no more than 150 words, under the headings Aim and Outcome"),
    (SHAPE, False, "An unstructured abstract of 150 words"),
    (SHAPE, False, "a non-structured summary is needed"),
    (SHAPE, False, "The abstract should not be structured"),
    (SHAPE, False, "Write the abstract without headings"),
    (SHAPE, False, "Do not divide the abstract under headings"),
    (TABLES, 1, "no more than one table"),
    (TABLES, 1, "a single table may be sent"),
    (FIGURES, 1, "only a single multi-panel figure"),
    (TABLES, 0, "a letter has no tables or figures"),
    (FIGURES, 0, "a letter has no tables or figures"),
    (BOTH, 0, "a letter with no figures or tables"),
    (TABLES, 0, "Tables are not allowed."),
    (TABLES, 0, "Tables: none, figures: 1"),
    (TABLES, 0, "Tables: 0, figures: 1"),
    ("limits.authors", 1, "no more than one author"),
    # What is not held here is held elsewhere.
    (TABLES, 2, "two or three of them"),
    ("structure.abstract_title", "Summary", "two or three of them"),
]
NOT_SAID = [
    (STYLE, style("Harvard"), CITE),
    (STYLE, style("Harvard", True), CITE),
    (STYLE, style("Vancouver", False), CITE),
    (STYLE, style("Harvard"), "Do not use the Harvard style"),
    (STYLE, style("Vancouver", True), "Cite in the Vancouver style"),
    (STYLE, style(None, True), "The number of references is limited to 50"),
    (STYLE, style(None, True), "Do not number the references"),
    (STYLE, style(None, True), "References are unnumbered"),
    (STYLE, style(None, True), "Pages are numbered throughout"),
    (BLIND, "double", CITE),
    (BLIND, "double", "Use double spacing and blind the manuscript"),
    (BLIND, "double", "We do not offer double-blind review"),
    (BLIND, "single", "Peer review is double-blind"),
    (BLIND, "open", "an open access journal with peer review"),
    (BLIND, "open", "The journal is open access. Review is single-blind"),
    (BLIND, "open", "review is open to all"),
    (ENGLISH, "en-US", CITE),
    (ENGLISH, "en-US", "Contact us about English editing"),
    (ENGLISH, "en-US", "Use British, not American, spelling"),
    (ENGLISH, "en-US", "American Medical Association style and British spelling"),
    (ENGLISH, "en-GB", "Write in good English"),
    (ENGLISH, "either", "Use British spelling"),
    (ENGLISH, "either", "Use British, not American, spelling"),
    (SHAPE, True, CITE),
    (SHAPE, False, CITE),
    (SHAPE, True, "An unstructured abstract"),
    (SHAPE, True, "Divide the main text under headings"),
    (SHAPE, True, "Structured and unstructured abstracts are taken"),
    (SHAPE, False, "Structured and unstructured abstracts are taken"),
    (SHAPE, False, "A structured abstract of no more than 250 words"),
    (SHAPE, False, "The abstract must not exceed 250 words and must be structured"),
    (SHAPE, False, "Letters have no headings"),
    (SHAPE, True, "A structured abstract is not required."),
    (BLIND, "double", "Double-blind review is not offered."),
    (ENGLISH, "en-US", "American spelling is not accepted."),
    (STYLE, style("APA"), "Do not use Harvard, APA or Chicago style."),
    (STYLE, style(None, True),
     "Tables should be numbered in the order in which they are cited in the text."),
    (STYLE, style(None, False),
     "References should be listed in order of citation, not alphabetically."),
    (STYLE, style(None, False), "Do not use author-date citations."),
    (TABLES, 1, "No more than five tables, each on one page."),
    (TABLES, 1, "The paper may have one or two tables."),
    (TABLES, 1, "At least one table is needed."),
    (TABLES, 1, "Only one of the tables may be in colour."),
    (FIGURES, 1, "Supply all panels as a single figure."),
    (FIGURES, 1, "Send one figure per file."),
    (FIGURES, 0, "No figures should be embedded in the text."),
    (FIGURES, 0, "Tables: 0, figures: 1"),
    (ENGLISH, "en-US", "Please avoid American spelling."),
    (ENGLISH, "en-US", "Don't use American spelling."),
    (TABLES, 1, "No more than one table and three figures on each page."),
    (TABLES, 1, "Table: 1.5 line spacing"),
    (TABLES, 0, "The word limit includes no tables."),
    (SHAPE, True, "The abstract is followed by the main text under the headings Introduction, "
     "Methods and Discussion."),
    (SHAPE, False, "The text has no headings and follows an abstract of 200 words."),
    (TABLES, 1, "no more than two tables"),
    (TABLES, 0, "no more than two tables"),
    (TABLES, 1, "in a single column, with two tables"),
    (FIGURES, 1, "a single table and figures"),
    (TABLES, 0, MAIN),
    (FIGURES, 0, MAIN),
    (TABLES, 0, "Tables are not allowed in the text"),
    (TABLES, 0, "There is no table of contents"),
    (TABLES, 0, "There is no limit on tables"),
    (BOTH, 0, "with no tables, and two figures"),
    ("limits.keywords", 1, "no more than six keywords"),
    ("limits.abstract_words", 1, "no more than six words"),
]


@pytest.mark.parametrize(("rule", "value", "words"), SAID)
def test_the_usual_ways_to_say_a_value_are_known(rule: str, value: object, words: str) -> None:
    assert says(rule, value, words)
    assert says(rule, value, words.replace(" ", "\n  ")), "in the lines of a page"


@pytest.mark.parametrize(("rule", "value", "words"), NOT_SAID)
def test_words_about_something_else_say_no_value(rule: str, value: object, words: str) -> None:
    assert not says(rule, value, words)
