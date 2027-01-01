"""Whether a page's words say the value that a model gives a rule, for the values that
`gates/journal_quotes` does not look for in them: the name of a style and whether it numbers, how
the review is blinded, the spelling, whether the abstract is structured, and a limit of 0 or 1.

A person who gives a rule its words says that they state it, and is not held to this. A model is
(`journal_proposals`): a sentence of the page beside a value that it does not say would show the
person words that seem to bear the value out.

The ways a page says each are a closed list, in English. Words that say it in another way, or in
another language, say nothing here, and the rule is then not proposed: the person finds it on the
page. So is a value the words name to rule it out, "not a double-blind review", as far as the words
just before it tell.
"""

from __future__ import annotations

import re

from manuscript_guard.gates.journal_quotes import _states, standing
from manuscript_guard.journal_rules import REFERENCES
from manuscript_guard.literature.sources import normalise

#: What rules out the value after it in the same part of a sentence. "No more than 250 words" rules
#: nothing out.
_RULED_OUT = re.compile(
    r"\b(?:not|no|never|without|cannot|nor|neither|rather than|instead of)\b"
    r"(?! (?:to )?(?:be )?(?:more|less|fewer|longer|greater|larger|exceed\w*|over|above|beyond)\b)"
    r"(?:(?! but )[^.;:,]){0,40}$",
    re.IGNORECASE,
)
_BEFORE = 60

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
_NOT_STRUCTURED = re.compile(
    r"\b(?:un-?|non-? ?)structured\b"
    r"|\bnot(?: (?:be|to|use|have|need|required|divide|a|any|under|into|with|the|abstract))*"
    r" (?:structured?|divided|(?:sub-?)?headings?)\b"
    r"|\b(?:no|without)(?: any)? (?:sub-?)?headings?\b",
    re.IGNORECASE,
)

_CITED = re.compile(r"\b(?:references?|citations?|cited?|bibliography)\b", re.IGNORECASE)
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
        return _states(words, value) or _none_or_one(rule, value, text)
    return True


def _said(way: re.Pattern[str], text: str) -> bool:
    """Whether the text says it, in a place where it is not ruled out."""
    return any(not _ruled_out(text, found.start()) for found in way.finditer(text))


def _ruled_out(text: str, at: int) -> bool:
    return _RULED_OUT.search(text[max(0, at - _BEFORE) : at]) is not None


def _style(value: dict[str, object], text: str) -> bool:
    name, numbered = value.get("style_name"), value.get("numbered")
    if name is not None and all(
        _ruled_out(text, at) for at in standing(text.lower(), normalise(str(name)).lower())
    ):
        return False
    if numbered is None:
        return True
    # "Listed alphabetically and numbered" is numbered: that it is not is said by nothing else.
    yes = _said(_NUMBERED, _NOT_NUMBERED.sub(" ", text))
    said = yes if numbered else not yes and _NOT_NUMBERED.search(text) is not None
    return said and _CITED.search(text) is not None


def _structured(text: str) -> bool | None:
    """What the words say of the abstract; None where they say nothing, or both. Headings are the
    abstract's where the words name it."""
    named = _ABSTRACT.search(text) is not None
    no = any(named or "structured" in one[0].casefold() for one in _NOT_STRUCTURED.finditer(text))
    rest = _NOT_STRUCTURED.sub(" ", text)
    yes = _said(_STRUCTURED, rest) or (named and _said(_PARTS, rest))
    return None if yes == no else yes


def _none_or_one(rule: str, number: int, text: str) -> bool:
    """Whether the text gives 0 or 1 of what the rule counts without writing the number. "No more
    than two tables" gives neither, and "no tables in the text" says where they go."""
    counted = _COUNTED.get(rule)
    if counted is None:
        return False
    if number:
        single = rf"\bsingle (?:(?!and |or |no )[\w-]+ ){{0,2}}{counted}\b"
        return _said(re.compile(single, re.IGNORECASE), text)
    where = rf"\b(?!{_BESIDE} (?:in|as|within|on|of|legends?|captions?|titles?|limits?)\b)"
    return re.search(
        rf"\bno{_BESIDE} {counted}{where}|\b{counted}:? none\b"
        rf"|\b{counted}{_BESIDE} (?:are|is) not (?:allowed|permitted|accepted){where}",
        text, re.IGNORECASE) is not None  # fmt: skip


__all__ = ["says"]
