"""The gates read English, and say where a manuscript's prose is in a script they do not.

A number in digits is read in Chinese, Japanese and Korean, cut from the characters beside it
(`text.east_asian`), but of its words only those of an interval's level and of a pointer to a
table or a figure are known. A sentence that writes its numbers in Chinese numerals, "四千", is
not read as holding a number at all. G4 counts words between spaces, where a journal writing in
Chinese counts characters; G6's phrasing and G14's abbreviations, terms and spelling are lists
of English. So a manuscript file whose prose holds Han, Hiragana,
Katakana or Hangul is said to, with how much of it there is and what was not read in it.

It is a warning and never more. An English paper may quote a title, a name or a term in
another script, and those words are right where they stand.
"""

from __future__ import annotations

import re
from collections import Counter

from manuscript_guard.findings import WARN, Finding, Report
from manuscript_guard.gates.vocabulary import Passage
from manuscript_guard.said import say
from manuscript_guard.text.east_asian import SCRIPTS

GATE = "G14"

_ANY = re.compile("[" + "".join(SCRIPTS.values()) + "]")
_EACH = {name: re.compile("[" + span + "]") for name, span in SCRIPTS.items()}

_NOT_READ = say(
    "numbers written in its numerals, which are not seen as numbers; what its words make of a "
    "number in digits, but for the level of an interval and a pointer to a table or a figure; "
    "the word count, which counts words between spaces; and AI phrasing, abbreviations, terms "
    "and spelling, which are read in English"
)


def scripts_in(text: str) -> Counter[str]:
    """How many characters of each script the gates do not read `text` holds."""
    found: Counter[str] = Counter()
    for match in _ANY.finditer(text):
        character = match.group()
        for name, pattern in _EACH.items():
            if pattern.match(character):
                found[name] += 1
                break
    return found


def judge_scripts(passages: list[Passage]) -> Report:
    """One warning for each file whose prose holds a script the gates do not read."""
    report = Report()
    total = 0
    for passage in passages:
        found = scripts_in(passage.printed)
        if not found:
            continue
        count = sum(found.values())
        total += count
        first = _ANY.search(passage.printed)
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="script-not-read",
                severity=WARN,
                message=say(
                    "{count} character of prose in a script the gates do not read: {scripts}. "
                    "Not checked in them: {not_read}"
                    if count == 1
                    else "{count} characters of prose in a script the gates do not read: "
                    "{scripts}. Not checked in them: {not_read}",
                    count=count,
                    scripts=[
                        say("{script} ({count})", script=name, count=n)
                        for name, n in sorted(found.items())
                    ],
                    not_read=_NOT_READ,
                ),
                path=passage.path,
                line=passage.line_of(first.start()) if first else None,
                hint="a quoted title or name in another script is fine where it is; a "
                "manuscript written in it is read by these gates as English",
            )
        )
    return report.with_counts(prose_not_read=total)


__all__ = ["SCRIPTS", "judge_scripts", "scripts_in"]
