"""The sections in which a paper says what it is about, told by their titles and their place.

G7 asks whether the paper covers a topic, and a section that announces one does not: the
Introduction, the Abstract and the summaries beside it, the keywords, the references and a
journal's statements. `section_names` reads such a title by the word it opens with, which is
right for a rule that passes over a section and wrong for one that fails a paper: "Background
therapy with lithium" is a narrative review's own section (round 1 of #1212). So here a title
names the opening where it says nothing but that, "Introduction and objectives", "Background of
the study", or goes on after a colon; and one that goes on to the paper's matter, "Introduction
to kidney injury", only where the paper has not begun.
"""

from __future__ import annotations

import re

from manuscript_guard.text.section_names import (
    INTRODUCTION_TITLE,
    names_discussion,
    names_highlights,
    names_keywords,
    names_methods,
    names_other_abstract,
    names_paper_summary,
    names_results,
    names_statement,
    plain,
)
from manuscript_guard.text.sections import Section

#: What joins words, and what a paper calls itself.
_OF_THE_PAPER = frozenset({
    "a", "an", "and", "the", "this", "these", "our", "of", "for", "to", "on", "in", "behind", "et",
    "de", "du", "des", "la", "le", "les", "l", "cette", "notre", "study", "studies", "review",
    "reviews", "paper", "article", "work", "project", "research", "report", "survey", "trial",
    "protocol", "present", "current", "general", "générale", "général", "étude", "revue", "travail",
})  # fmt: skip
#: What an opening section says beside its name: "Introduction and objectives".
_OPENING_WORDS = _OF_THE_PAPER | {
    "introduction", "background", "rationale", "aim", "aims", "objective", "objectives", "goal",
    "goals", "purpose", "purposes", "hypothesis", "hypotheses", "question", "questions", "scope",
    "context", "motivation", "significance", "importance", "overview", "outline", "problem",
    "statement", "literature", "related", "previous", "prior", "knowledge", "gap", "gaps",
    "definitions", "terminology", "theoretical", "conceptual", "framework", "objectif", "objectifs",
    "but", "buts", "contexte", "problématique", "justification",
}  # fmt: skip
#: The same beside the reference list's name: "References and notes".
_REFERENCE_WORDS = _OF_THE_PAPER | {
    "references", "bibliography", "notes", "cited", "list", "further", "recommended", "selected",
    "suggested", "additional", "reading", "supplementary", "supplemental", "supplement", "online",
    "appendix", "methods", "main", "text", "included",
}  # fmt: skip
#: What a part of the body's title says beside its name: "Patients and methods", "Results of the
#: study". Not "Results of the LITHIUM trial", a paper's title.
_PART_WORDS = _OF_THE_PAPER | {
    "methods", "method", "methodology", "materials", "material", "patients", "participants",
    "subjects", "population", "setting", "data", "sources", "design", "statistical", "analysis",
    "analyses", "experimental", "procedures", "results", "result", "findings", "discussion",
    "conclusions", "conclusion", "main",
}  # fmt: skip
_WORD = re.compile(r"[^\W\d_]+")
#: A subtitle, after which a title says what it likes: "Introduction: old medicines", or a note in
#: brackets that ends it.
_SUBTITLE = re.compile(r"\s*(?:[:.\N{EN DASH}\N{EM DASH}](?:\s|$)|--?\s|\([^()]*\)\W*$)")
#: The Abstract, and what its title may add: "Abstract and keywords", "Abstract in English". Not
#: "Abstract words", which a paper on language has a section on.
_ABSTRACT = re.compile(
    r"(?:structured\s+)?abstract\b(?:\s+(?:(?:and|&)\s+key\s?words|in\s+\w+|word\s+count))?",
    re.IGNORECASE,
)
_REFERENCES = re.compile(r"(?:references|bibliography|works\s+cited)\b", re.IGNORECASE)
#: A title that opens like an Introduction's and goes on to the paper's matter: "Introduction to
#: kidney injury", "Background and burden of kidney injury". Not "Introduction of lithium into
#: practice", an event, nor "Background therapy with lithium".
_TO_ITS_MATTER = re.compile(
    r"(?:introduction(?!\s+of\b)|background|rationale)"
    r"\s*(?:[,&]|(?:to|and|on|of|for|behind|et|à)\b)", re.IGNORECASE)  # fmt: skip
#: Summaries whose names a section of the body has too, once the paper has begun; and statements
#: that are a subject too, the paper's while its text goes on after them.
_SUMMARY_OR_SECTION = re.compile(r"(?:key\s+findings|significance)\W*", re.IGNORECASE)
_STATEMENT_OR_SECTION = re.compile(
    r"(?:(?:informed\s+|patient\s+)?consent|ethics|ethical\s+(?:considerations|aspects)|support"
    r"|transparency|disclosures?|patient\s+and\s+public\s+involvement)\W*", re.IGNORECASE
)  # fmt: skip
#: What stands beside a paper's text, after it, and is neither its body nor its opening: so named
#: and no more, "Appendix", or with its number or its caption, "Table 1. Doses". "Supplements and
#: kidney injury" is a section.
_BESIDE = re.compile(
    r"(?:e?appendi(?:x|ces)|annex(?:es)?|supplement|supporting\s+information"
    r"|supplement(?:ary|al)\s+(?:materials?|information|data|methods|results|appendix|files?|text"
    r"|notes?|content|tables?|figures?)"
    r"|e?tables?(?:\s+and\s+figures?)?|e?figures?(?:\s+and\s+tables?)?"
    r"|(?:tables?|figures?)\s+(?:legends?|captions?)|box(?:es)?|(?:foot|end)?notes|glossary"
    r"|extended\s+data|additional\s+files?|search\s+strateg(?:y|ies)|afterword|postscript)"
    r"(?:\s+(?:\w?\d+|[a-z])\b.*|\s*[:.(\N{EN DASH}\N{EM DASH}].*)?", re.IGNORECASE | re.DOTALL
)  # fmt: skip
#: A heading over the paper's whole text, its Abstract above it.
_WHOLE_TEXT = re.compile(
    r"(?:(?:main|full)\s+text|body(?:\s+text)?|article|manuscript|paper)\W*", re.IGNORECASE)


def _only(title: str, name: re.Pattern[str], words: frozenset[str]) -> bool | None:
    """Whether a title that opens with `name` says no more than it: the rest is a subtitle, or
    holds none but `words`. None where it does not open with it."""
    said = plain(title)
    found = name.match(said)
    if found is None:
        return None
    rest = said[found.end() :]
    return bool(_SUBTITLE.match(rest)) or words.issuperset(_WORD.findall(rest.casefold()))


def is_abstract(section: Section) -> bool:
    """Whether a section is the paper's Abstract: not "Abstract reasoning under lithium"."""
    return section.is_abstract and _only(section.title, _ABSTRACT, frozenset()) is not False


def is_introduction(section: Section) -> bool:
    """Whether a section's title says that it is the opening and no more, as "Introduction" or
    "Background and aims" does."""
    return bool(_only(section.title, INTRODUCTION_TITLE, _OPENING_WORDS))


def announces_anywhere(section: Section) -> bool:
    """Whether a section announces what is around it wherever it stands: one called Introduction,
    the Abstract, the keywords, the references."""
    if section.is_references:
        return _only(section.title, _REFERENCES, _REFERENCE_WORDS) is not False
    named = plain(section.title).casefold().startswith("introduction")
    return (is_abstract(section) or names_keywords(section.title)
            or (named and is_introduction(section)))  # fmt: skip


def announces(section: Section, begun: bool = False, goes_on: bool = False) -> bool:
    """Whether a section of the paper's own, one that stands under no other, announces it and
    covers nothing. `begun` is whether an Introduction or a section of the body came before it,
    and `goes_on` whether one of the body comes after."""
    title, said = section.title, plain(section.title)
    if announces_anywhere(section) or is_introduction(section):
        return True
    if begun and (_SUMMARY_OR_SECTION.fullmatch(said)
                  or (goes_on and _STATEMENT_OR_SECTION.fullmatch(said))):  # fmt: skip
        return False
    return (not begun and _TO_ITS_MATTER.match(said) is not None) or any(
        named(title) for named in (
            names_other_abstract, names_paper_summary, names_highlights, names_statement)
    )  # fmt: skip


def is_called_introduction(section: Section) -> bool:
    """Whether a section is an Introduction by that word: "1. Introduction", not "Background"."""
    return announces_anywhere(section) and is_introduction(section)


def opens_the_paper(section: Section) -> bool:
    """Whether a section that announces the paper is its Introduction, whatever its title adds."""
    return bool(INTRODUCTION_TITLE.match(plain(section.title)))


def stands_beside(section: Section) -> bool:
    """Whether a section is beside the paper's text: an appendix, the tables, the legends."""
    return _BESIDE.fullmatch(plain(section.title)) is not None


def holds_the_text(section: Section) -> bool:
    """Whether a heading says that the paper's text is under it: "Main text", "Article"."""
    return _WHOLE_TEXT.fullmatch(plain(section.title)) is not None


def is_a_main_part(section: Section) -> bool:
    """Whether a section is the Methods, the Results or the Discussion."""
    title = section.title
    return names_methods(title) or names_results(title) or names_discussion(title)


def is_only_a_main_part(section: Section) -> bool:
    """Whether a section is the Methods, the Results or the Discussion and its title says no
    more: "2. Patients and methods", "Results of the study"; not "Results of the LITHIUM trial"
    nor "Rationale and methods of a kidney registry", which title papers (round 3 of #1212)."""
    words = _WORD.findall(plain(section.title).casefold())
    return is_a_main_part(section) and _PART_WORDS.issuperset(words)


__all__ = [
    "announces", "announces_anywhere", "holds_the_text", "is_a_main_part", "is_abstract",
    "is_called_introduction", "is_introduction", "is_only_a_main_part", "opens_the_paper",
    "stands_beside",
]  # fmt: skip
