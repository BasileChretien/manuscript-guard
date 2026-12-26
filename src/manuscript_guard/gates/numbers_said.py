"""What G2 says of a number: the gate's name, a finding's key, and the hint.

The hint tells an author what to do about a number the gate refuses: bind it, declare it a
convention, or cite it. `numbers.py` has the gate (`check_numbers`); the checks of
intervals, of typed choices and of the replies to reviewers, each in a module of its own
beside it, say what they find with these.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from pathlib import Path

from manuscript_guard import statement
from manuscript_guard.classify import declarable
from manuscript_guard.contracts.project import Project
from manuscript_guard.contracts.values import Value
from manuscript_guard.gates.typed_citations import Works, typed_in
from manuscript_guard.gates.typed_citations import hint as typed_hint
from manuscript_guard.keys import in_supplement, placed, statistic
from manuscript_guard.said import say

GATE = "G2"


_GENERIC_HINT = say(
    "bind it with {result} or {cited}; if it is a writing convention, add it to `conventions:` "
    "in paper.yaml with a justification",
    result="{{results.<key>}}",
    cited="{{lit.<key>}}",
)


_DATE = re.compile(
    r"(?i)\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b"
    r"|\b\d{4}-\d{2}-\d{2}\b"
)


_DURATION = re.compile(
    r"(?i)\b\d+(?:\.\d+)?\s*(?:days?|weeks?|months?|years?|hours?)\b"
    r"|\b(?:follow[\s-]?up|washout|wash[\s-]?out|risk\s+window|lag|induction|latency|"
    r"look[\s-]?back|baseline\s+period|enrolment|enrollment|censor\w*|grace\s+period)\b"
)


#: A name that YAML reads as it is written, between the brackets of `terms: [...]`.
_PLAIN_NAME = re.compile(r"[\w+./-]+")


def _keyed(atom, text: str, path: Path) -> dict:
    """What the key of a finding on a number is made of (`keys`): the number as typed, and
    the sentence of `text` it stands in; and where the number stands."""
    return {"subject": statistic(atom.text), "at": atom.start, "span": (atom.start, atom.end),
            "sentence": placed(text, atom.start, in_supplement(path))}


def _how_to_declare(atom) -> str:
    """What to say first of an unbound atom where it reads as a name written with a
    subscript or a superscript (`classify.declarable`): how to declare it. Empty where it
    reads as anything else.

    A name is matched against the terms with its signs taken out, so that is how it is
    declared, and `CO~2~` reported without a word of it left the author to find out that
    `terms: ['CO~2']` worked.
    """
    name = declarable(atom)
    if name is None:
        return ""
    shown = name if _PLAIN_NAME.fullmatch(name) else json.dumps(name, ensure_ascii=False)
    return say(
        "if this is a name and not a number, declare it in paper.yaml without its subscript "
        "and superscript signs, `terms: [{name}]`; otherwise ",
        name=shown,
    )


def _how_to_declare_a_name(atom) -> str:
    """What to say first of an unbound atom that opens with a letter, holds a digit and no
    sign: a trial's name, "MA.17R", or a gene's, which is declared as it is written. Told
    only to bind it or to add a writing convention, an author had no word of `terms:`
    (HTA B6). Empty where the atom reads as anything else. What follows it is what the
    atom is told where it is no name (`_window_hint`), the date's or the duration's hint
    beside one, "visit V3 at follow-up of 12 weeks"."""
    text = atom.text
    if not (text[:1].isalpha() and _PLAIN_NAME.fullmatch(text)):
        return ""
    if not any(ch.isdigit() for ch in text):
        return ""
    return say(
        "if this is a name and not a number, a trial's or a gene's, declare it in paper.yaml "
        "as it is written, `terms: [{name}]`; otherwise ",
        name=text,
    )


def _window_hint(window: str) -> str:
    """What an unbound number is told from the words around it: that a date is one
    placeholder, that a follow-up window is a design parameter, or else to bind it."""
    if _DATE.search(window):
        return say(
            "a date is one placeholder, not one per number in it. The date the data were "
            "extracted and the period they cover are declared with the data, "
            'em.dataset("<name>", "<file>", extracted="2024-03-01", covers=("2010", '
            '"2023-12-31"), fingerprint=...), and bound as {binding}; a date the study chose is '
            'a parameter, em.parameter("period.start", "2015-01-01", display="1 January 2015")',
            binding="{{results.dataset.<name>.extracted}}",
        )
    if _DURATION.search(window):
        return say(
            "a follow-up window, washout or censoring horizon is a design parameter the "
            "analysis also uses: emit it from the script that applies it, so the prose and "
            "the code cannot drift. If it is a reported duration rather than a chosen one, "
            "it is a result like any other"
        )
    return _GENERIC_HINT


def _hint_for(atom, works: Works | None = None, *, latex: bool = False) -> str:
    """A hint that names the thing the author is looking at.

    "Bind it with {{results.<key>}}" is true of every unbound number and useful for almost
    none of them: an author who has just written a study period does not think of a date as
    a result, so the generic hint reads as the tool not understanding the sentence. Dates
    and design parameters are the two that come up in every observational paper, and both
    have a specific answer. So has a name written with a subscript: how it is declared.

    With `works`, `references.bib`'s keys by first author and year, so has the year of a
    citation typed as text, "(Fictional, 2018)", as a co-author types one in Word: the key
    of each work it may be (`gates.typed_citations`), and the hint it had before. The year
    still fails. `bind` and the annotated copy give the same hint (Basile, 2026-12-14).
    """
    if works is not None:
        typed = typed_in(atom.source, atom.start, atom.end, works)
        if typed is not None:
            return typed_hint(typed, works, latex=latex, otherwise=_hint_for(atom))
    declare = _how_to_declare(atom)
    if declare:
        return say("{declare}{bind}", declare=declare, bind=_GENERIC_HINT)
    named, window = _how_to_declare_a_name(atom), _window_hint(atom.window)
    return say("{declare}{bind}", declare=named, bind=window) if named else window


def _statement_hint(project: Project, key: str) -> str:
    """Why the statement a binding names prints nothing."""
    if key != statement.KEY:
        return say("the one statement a binding prints is {{{{{ref}}}}}", ref=statement.REF)
    return statement.ai_use_statement(project).hint


def unresolved(
    raw: str, ref: str, namespace: dict[str, Value], refused: Mapping[str, str]
) -> tuple[str, str]:
    """What is said of a binding to no value, and its hint: the file whose entry for the key
    the schema refused (`Literature.refused`), where it did, or that no such key exists, with
    the keys it may have meant. A refused entry was said to be no key at all, with guesses at
    other keys, when the key was there and the entry only unfinished (HTA B1)."""
    file = refused.get(ref.removeprefix("lit.")) if ref.startswith("lit.") else None
    if file:
        return (
            say("{raw} rests on an entry of {file} that the schema refuses", raw=raw, file=file),
            say(
                "its G0 finding at literature/{file} says what is wrong with the entry; put "
                "that right and the binding resolves",
                file=file,
            ),
        )
    return (
        say("{raw} refers to a key that does not exist", raw=raw),
        _nearest_hint(ref, namespace),
    )


def _nearest_hint(ref: str, namespace: dict[str, Value]) -> str:
    """Suggest the closest existing key, which is almost always a typo fix."""
    import difflib

    close = difflib.get_close_matches(ref, namespace.keys(), n=3, cutoff=0.6)
    if close:
        return say("did you mean {keys}?", keys=["{{" + c + "}}" for c in close])
    return say("check the key exists in results/ or literature/")
