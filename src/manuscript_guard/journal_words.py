"""Whether a page's words say the value that a model gives a rule, for the values that
`gates/journal_quotes` does not look for in them: the name of a style and whether it numbers, how
the review is blinded, the spelling, whether the abstract is structured, and a limit of 0 or 1.

A person who gives a rule its words says that they state it, and is not held to this. A model is
(`journal_proposals`): a sentence of the page beside a value that it does not say would show the
person words that seem to bear the value out.

The ways a page says each are a closed list, in English. Words that say it in another way, or in
another language, say nothing here, and the rule is then not proposed.

Nor is a value that they name to rule it out, by a "not" or its like before it in its sentence,
however far off, or by one after it that turns it down, "is not offered". A "but" between them ends
that. In doubt nothing is said, so a right sentence with a "not" about something else is refused
too: that costs the person a look at the page, and a wrong rule beside real words could cost the
paper.
Words that rule a value out in a way of their own, "was dropped in 2020", are not seen (Known gaps).
"""

from __future__ import annotations

import re

from manuscript_guard.gates.journal_quotes import _states, standing
from manuscript_guard.journal_rules import REFERENCES
from manuscript_guard.literature.sources import normalise

#: A word before the value, in its sentence, rules it out, however far off it stands: "do not use
#: Harvard, APA or Chicago style". "No more than 250 words" rules nothing out, and "but" ends it.
_RULED_OUT = re.compile(
    r"\b(?:not|no|never|without|cannot|nor|neither|[a-z]+n't|avoid\w*|rather than|instead of"
    r"|other than)\b"
    r"(?! (?:to )?(?:be )?(?:more|less|fewer|longer|greater|larger|exceed\w*|over|above|beyond)\b)"
    r"(?:(?! but )[^.;:])*$",
    re.IGNORECASE,
)
#: And one after it, where it says that the value itself is not asked for or not taken.
_TURNED_DOWN = re.compile(
    r"^(?:(?! but )[^.;:])*?\b(?:not|never|no longer|cannot|[a-z]+n't)\b"
    r"(?: [a-z]+ly| be| been| yet){0,2} "
    r"(?:required|needed|necessary|mandatory|obligatory|expected|offered|accepted|allowed|permitted"
    r"|used|available|supported|possible|provided|operated|practi[sc]ed|recommended)\b",
    re.IGNORECASE,
)

#: Between two words of one name: "double-blind", "double (blind)".
_GAP = r"[ /,()-]+"
_BLIND = (r"\bKIND(?:" + _GAP + r"(?:and|or|single|double|triple)){0,4}(?:" + _GAP
          + r")?(?:blind|anonym|mask)")  # fmt: skip
_BLINDED = {
    **{kind: re.compile(_BLIND.replace("KIND", kind), re.IGNORECASE)
       for kind in ("single", "double", "triple")},
    "open": re.compile(
        r"\bopen" + _GAP + r"(?:(?:signed|and|or|single|double|triple|blind)" + _GAP + r"){0,4}"
        r"(?:peer" + _GAP + r")?review|\breview(?: process)? is open\b(?! (?:to|access)\b)",
        re.IGNORECASE),
}  # fmt: skip

#: A spelling is named by its country beside a word for the language. "US" is in capitals, since
#: "contact us" is no country; and a society's name is no spelling.
_LANGUAGE = re.compile(r"\b(?:english|spelling|spelled|spelt|spell|usage)\b", re.IGNORECASE)
_NOT_A_NAME = (r"(?i:(?! (?:\w+ )?(?:society|association|journal|academy|college|medical"
               r"|psychological)\b))")  # fmt: skip
_COUNTRY = {
    "en-GB": re.compile(r"\b(?:(?i:british)\b" + _NOT_A_NAME + r"|UK\b|U\.K\.|(?i:en-gb)\b)"),
    "en-US": re.compile(r"\b(?:(?i:american)\b" + _NOT_A_NAME + r"|USA?\b|U\.S\.|(?i:en-us)\b)"),
}

_ABSTRACT = re.compile(r"\b(?:abstract|summary)\b", re.IGNORECASE)
_STRUCTURED = re.compile(r"\bstructured\b", re.IGNORECASE)
_PARTS = re.compile(r"\b(?:sub-?)?headings?\b", re.IGNORECASE)
#: Headings can be these words', and not the abstract's.
_BODY = re.compile(r"\b(?:text|articles?|manuscripts?|papers?|body)\b", re.IGNORECASE)
_NOT_STRUCTURED = re.compile(
    r"\b(?:un-?|non-? ?)structured\b"
    r"|\bnot(?: (?:be|to|use|have|need|required|divide|a|any|under|into|with|the|abstract))*"
    r" (?:structured?|divided|(?:sub-?)?headings?)\b"
    r"|\b(?:no|without)(?: any)? (?:sub-?)?headings?\b",
    re.IGNORECASE,
)

_CITED = re.compile(r"\b(?:references?|citations?|cited?|bibliography)\b", re.IGNORECASE)
#: What is numbered where the words name one of these before it.
_OTHERS = re.compile(
    r"\b(?:tables?|figures?|illustrations?|pages?|lines?|equations?|sections?|headings?|footnotes?"
    r"|appendi\w+)\b[^.;:]*$", re.IGNORECASE)  # fmt: skip
_NUMBERED = re.compile(
    r"\bnumbered\b|\bnumber (?:the |each |all )?(?:references?|citations?)\b"
    r"|\b(?:reference|citation) numbers?\b|\bby numbers?\b|\bnumerical(?:ly)?\b|\bsuperscripts?\b",
    re.IGNORECASE,
)
_NOT_NUMBERED = re.compile(
    r"\b(?:authors?|names?)(?:'s?)?(?: names?)?[ -](?:and[ -])?(?:the )?(?:date|year)\b"
    r"|\balphabetical(?:ly)?\b|\bun-?numbered\b"
    r"|\bnot(?: (?:be|to|use|the|by|a))* number(?:ed|s)?\b",
    re.IGNORECASE,
)

#: What each limit that can be 0 or 1 counts.
_COUNTED = {
    "limits.tables": "tables?",
    "limits.figures": "(?:figures?|illustrations?)",
    "limits.display_items": "(?:display items?|figures? (?:and|or) tables?|tables? (?:and|or) "
    "figures?)",
    "limits.references": "references?",
    "limits.keywords": "key ?words?",
    "limits.authors": "authors?",
}
_BESIDE = r"(?: (?:figures?|tables?|illustrations?|display items?|and|or|any|other))*"
_TAKEN = r"(?:allowed|permitted|accepted|included|published|sent|submitted)"
#: The ways to give 1, and 0, of what is counted. A number anywhere in the words is none of them,
#: "no more than five tables, each on one page", nor is one for each page, or what a count leaves
#: out, "the word limit includes no tables".
_ONE = (
    r"\b(?:(?:no|not) more than|not exceed|at most|up to|maximum(?: of)?|max\.?|only|limited to"
    r"|limit of) (?:a )?(?:one|1|single)(?: (?!and |or |to |of )[\w-]+){0,2} COUNTED\b"
    r"(?![^.;:]*\b(?:per|each|every)\b)",
    r"\b(?<!as )(?:a single|only one|one|1)(?: (?!and |or |to |of )[\w-]+){0,2} COUNTED"
    r" (?:is|may be|can be) TAKEN\b",
    r"\bCOUNTED ?(?:\(?max(?:imum)?\.?\)?)? ?[:=] ?(?:one|1)\b(?! ?(?:or|to|-)\b|[.,][0-9])",
)
_NONE = (
    r"(?:^|[.;:])(?:(?!\bcount|\blimit)[^.;:])*?\b(?:no|zero)BESIDE COUNTEDBESIDE"
    r"(?= ?(?:$|[.;,)])| (?:is|are|may be|can be) TAKEN\b(?! (?:in|as|within|on)\b))",
    r"\bCOUNTED ?[:=] ?(?:none|0|zero)\b",
    r"\bCOUNTEDBESIDE (?:are|is) not TAKEN\b(?! (?:in|as|within|on)\b)",
)


def says(rule: str, value: object, words: str) -> bool:
    """Whether `words` say the value of `rule`. True for a rule that is not held here."""
    text = normalise(words)
    if rule == REFERENCES and isinstance(value, dict):
        return _style(value, text)
    if rule == "blinding":
        return _said(_BLINDED[str(value)], text)
    if rule == "english_variant":
        named = _COUNTRY.values() if value == "either" else (_COUNTRY[str(value)],)
        return bool(_LANGUAGE.search(text)) and all(_said(one, text) for one in named)
    if rule == "structure.abstract_structured":
        return _structured(text) is value
    if rule.startswith("limits.") and isinstance(value, int) and value < 2:
        return _none_or_one(rule, value, text) if rule in _COUNTED else _states(words, value)
    return True


def _said(way: re.Pattern[str], text: str) -> bool:
    """Whether the text says it, in a place where it is not ruled out."""
    return any(not _ruled_out(text, *found.span()) for found in way.finditer(text))


def _ruled_out(text: str, start: int, end: int) -> bool:
    before, after = text[:start], text[end:]
    return _RULED_OUT.search(before) is not None or _TURNED_DOWN.match(after) is not None


def _style(value: dict[str, object], text: str) -> bool:
    name, numbered = value.get("style_name"), value.get("numbered")
    named = normalise(str(name)).lower()
    if name is not None and all(
        _ruled_out(text, at, at + len(named)) for at in standing(text.lower(), named)
    ):
        return False
    if numbered is None:
        return True
    # "Listed alphabetically and numbered" is numbered: that it is not is said by nothing else.
    rest = _NOT_NUMBERED.sub(" ", text)
    yes = any(
        not _ruled_out(rest, *found.span()) and not _OTHERS.search(rest[: found.start()])
        for found in _NUMBERED.finditer(rest)
    )
    said = yes if numbered else not yes and _said(_NOT_NUMBERED, text)
    return said and _CITED.search(text) is not None


def _structured(text: str) -> bool | None:
    """What the words say of the abstract; None where they say nothing, or both. Headings are the
    abstract's where the words name it."""
    # Of an article with headings, the abstract is not said to have them.
    named = _ABSTRACT.search(text) is not None and _BODY.search(text) is None
    no = any(named or "structured" in one[0].casefold() for one in _NOT_STRUCTURED.finditer(text))
    rest = _NOT_STRUCTURED.sub(" ", text)
    yes = _said(_STRUCTURED, rest) or (named and _said(_PARTS, rest))
    return None if yes == no else yes


def _none_or_one(rule: str, number: int, text: str) -> bool:
    """Whether the text gives 0 or 1 of what the rule counts. "No more than two tables" gives
    neither, and "no tables in the text" says where they go."""
    return any(
        re.search(
            way.replace("COUNTED", _COUNTED[rule]).replace("TAKEN", _TAKEN).replace(
                "BESIDE", _BESIDE),
            text, re.IGNORECASE)
        for way in (_ONE if number else _NONE)
    )  # fmt: skip


__all__ = ["says"]
