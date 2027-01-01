"""G4: the covering letter to the journal, held to the paper it goes with.

The letter is a text of the project (`covering_letter.py`), and is read as the paper's own is, by
the same rules, under codes of its own where what to do differs. Read is the letter of the next
submission alone: one to another journal, or to this one before its revision, is what an editor has.

* `letter-gap`: a gap the letter was begun with, or any other placeholder.
* `letter-unbound-number` (G2): a number typed by hand. What the letter repeats from the record, an
  address or the title, is the record's; so is the day it is dated, on a line of its own, the
  number the journal gave the manuscript, and a telephone number (`text/telephones.py`).
* `unresolved-binding`, `malformed-placeholder` (G2): a binding that would be printed as typed.
* `letter-empty`, `letter-unreadable`.

Each of these stops the submission. A letter with none of them may still say what is so no longer,
which is a warning: `letter-title-differs`, `letter-journal-unnamed`, and, for an earlier paper
that the editor has to be told of, `letter-overlap-undeclared`. And what a model leaves in a text
is found here as G6 finds it in the paper (`model-artefact`, `ai-phrasing`).

No letter is no finding: some journals take none, and `submit` says so.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import replace

from manuscript_guard import covering_letter
from manuscript_guard.classify import UNCLASSIFIED, Classifier
from manuscript_guard.contracts._schema import ContractError, read_text
from manuscript_guard.contracts.project import Project
from manuscript_guard.contracts.values import Value
from manuscript_guard.covering_letter import Letter
from manuscript_guard.dates import readings
from manuscript_guard.findings import WARN, Finding, Report, cut
from manuscript_guard.keys import placed, statistic
from manuscript_guard.said import say
from manuscript_guard.text.masking import mask
from manuscript_guard.text.placeholders import INLINE_NAMESPACES, parse
from manuscript_guard.text.telephones import follows_a_word, telephones
from manuscript_guard.text.tokens import Atom, find_atoms

GATE = "G4"
NUMBERS = "G2"
#: The section its numbers are read in: none of the paper's, so that no rule of the Methods'
#: accepts one.
SECTION = ("Covering letter",)
#: What a letter is of G6's: a slot is a gap, a model's words are the paper's own finding. Its rates
#: are of a paper's length, and "as the reviewer asked" belongs in a letter.
_OF_G6 = ("model-artefact", "ai-phrasing")
#: A line that is a date, with the place it is written from before it, or `Date:`.
_DATED = re.compile(r"(?m)^[ \t]*[*_]*"
                    r"(?:(?:[Dd]ate[ \t]*[*_]*:|[^\W\d_][^\d\n]{0,60},)[ \t*_]*)?"
                    r"(\d[^\n]{0,30}?|[^\W\d_]{3,9}\.? \d[^\n]{0,30}?)"
                    r"[ \t]*\.?[*_]*[ \t]*\\?$")  # fmt: skip
#: The number a journal gave the manuscript, after the words that say it is one.
_NUMBERED = re.compile(r"(?i)\bmanuscript[ \t]+(?:number|no|id|reference|ref)\b"
                       r"(?:[ \t]+(?:is|was)\b)?[ \t.:#*(]*"
                       r"([A-Za-z0-9][\w./-]*(?:[ \t]\(?R\d{1,2}\b\)?)?)")  # fmt: skip
#: The same by the shape journals give it, wherever it stands: capitals, then parts joined by
#: hyphens, one of them of three figures or more, and the revision. "HR-0.87" is not one. The
#: BMJ's journals write theirs in small letters, "bmjopen-2026-078123".
_CODED = re.compile(r"(?<![\w./-])((?=[\w/-]*\d{3})[A-Z]{2,}\w*(?:[-/]\w+)+"
                    r"(?:\.[A-Za-z0-9]{1,3}\b)?(?:[ \t]\(?R\d{1,2}\b\)?)?"
                    r"|[a-z]{2,}-20\d\d-(?:0\d{3,}|\d{5,})(?:\.R\d{1,2}\b)?"
                    r"(?:[ \t]\(?R\d{1,2}\b\)?)?)")  # fmt: skip
#: The revision at the end of it, which a letter may leave out where it gives the number again.
_REVISION = re.compile(r"(?:[ \t]\(?|\.)R\d{1,2}\)?$")


def check_covering_letter(
    project: Project, namespace: Mapping[str, Value], refused: Mapping[str, str]
) -> Report:
    """What is found in the letter of the next submission, nothing where there is none."""
    letter = covering_letter.of(project)
    if letter is None or not letter.path.is_file():
        return Report()
    try:
        text = read_text(letter.path)
    except ContractError as error:
        return Report((_found(letter, "letter-unreadable", say("{why}", why=str(error))),))
    if not covering_letter.as_read(text).strip():
        return Report((_found(letter, "letter-empty", say("the covering letter has no words"),
                              hint="write it, or delete the file and begin it again with "
                              "`manuscript-guard covering-letter --begin`"),))  # fmt: skip
    wording, gaps = _wording(letter, text)
    classifier = Classifier.load(project.extra_conventions, project.extra_terms)
    facts = covering_letter.facts(project, letter)
    typed = [_typed(letter, text, atom) for atom in typed_numbers(text, classifier, facts, gaps)]
    return (Report(tuple([*wording, *typed]))
            .merge(_bindings(project, letter, text, dict(namespace), refused))
            .merge(_of_the_record(project, letter, covering_letter.as_read(text),
                                  namespace)))  # fmt: skip


def _found(letter: Letter, code: str, message: str, **more: object) -> Finding:
    return Finding(gate=GATE, code=code, message=message, path=letter.path, **more)


def _wording(letter: Letter, text: str) -> tuple[list[Finding], list[tuple[int, int]]]:
    """What G6's rules say of the letter, each slot as a gap of it, and where the gaps are."""
    from manuscript_guard.gates.writing import judge_texts

    said, gaps = [], []
    for one in judge_texts([(letter.path, text)])[0].findings:
        if one.code == "model-artefact" and (one.subject or "").startswith("placeholder"):
            gaps.append(one.span)
            said.append(_gap(letter, text, one.span, line=one.line, subject=one.subject, at=one.at,
                             sentence=one.sentence))  # fmt: skip
        elif one.code in _OF_G6:
            said.append(one)
    for start, end in covering_letter.gaps_begun(text):
        if not any(first < end and start < last for first, last in gaps):
            gaps.append((start, end))
            said.append(_gap(letter, text, (start, end), line=text.count("\n", 0, start) + 1,
                             subject="placeholder-capitals", at=start,
                             sentence=placed(text, start)))  # fmt: skip
    return said, gaps


def _gap(letter: Letter, text: str, span: tuple[int, int], **where: object) -> Finding:
    return _found(
        letter, "letter-gap",
        say("the covering letter still has a gap: {gap}",
            gap=cut(" ".join(text[slice(*span)].split()), 120)),
        span=span, hint="write what it asks for, in your own words, or take it out", **where,
    )  # fmt: skip


# ------------------------------------------------------------------------------ its numbers


def typed_numbers(
    text: str, classifier: Classifier, facts: Iterable[str], gaps: Iterable[tuple[int, int]] = ()
) -> list[Atom]:
    """The numbers typed into the letter that no rule accepts and none of the `facts` holds, those
    of the record (`covering_letter.facts`)."""
    from manuscript_guard.gates.numbers_replies import a_place

    chars = list(mask(text))
    for start, end in (*gaps, *_repeated(text, facts), *_its_own(text)):
        chars[start:end] = "\x00" * (end - start)
    return [atom for atom in find_atoms(text, "".join(chars))
            if classifier.classify(atom, SECTION).kind == UNCLASSIFIED and not a_place(text, atom)]


def _repeated(text: str, facts: Iterable[str]) -> Iterable[tuple[int, int]]:
    """Where the letter repeats a fact whole, however its lines are wrapped."""
    for fact in facts:
        words = r"\s+".join(re.escape(word) for word in fact.split())
        for found in re.finditer(rf"(?<!\w){words}(?!\w)", text):
            yield found.span()


def _its_own(text: str) -> Iterable[tuple[int, int]]:
    """The numbers that are the letter's: the day it is dated, a telephone number, and what the
    journal calls the manuscript, there and wherever the letter repeats it."""
    for found in _DATED.finditer(text):
        if (any(one.precision == "day" for one in readings(found[1]))
                and not _ends_a_sentence(text, found)):  # fmt: skip
            yield found.span(1)
    yield from telephones(text)
    for rule in (_NUMBERED, _CODED):
        yield from (found.span(1) for found in rule.finditer(text))
    # A name of figures alone would let a result through wherever it is the same.
    whole = [found[1].rstrip("./-") for found in _NUMBERED.finditer(text)]
    named = {*whole, *(_REVISION.sub("", name) for name in whole)}
    yield from _repeated(text, sorted(name for name in named if re.search("[A-Za-z]", name)))


def _ends_a_sentence(text: str, dated: re.Match[str]) -> bool:
    """Whether a line that is a date is the end of a sentence begun on the line before: "Enrolment
    ended on" and then "31 December 2023."."""
    before = text[: dated.start()].removesuffix("\n").rpartition("\n")[2]
    last = "" if before.endswith("  ") or not before.strip() else before.split()[-1]
    return (last[:1].islower() and last[-1:].isalnum()
            and "." in text[dated.end(1) : dated.end()])  # fmt: skip


def _typed(letter: Letter, text: str, atom: Atom) -> Finding:
    from manuscript_guard.gates.numbers_said import _hint_for

    hint = say("{bind} `submit` fills it in, in the letter as in the paper.", bind=_hint_for(atom))
    if follows_a_word(text, atom.start):
        hint = say('if this is a telephone number, write it from "+" and its country\'s number. '
                   "Otherwise {hint}", hint=hint)  # fmt: skip
    return Finding(
        gate=NUMBERS,
        code="letter-unbound-number",
        message=say("{text} is typed in the covering letter, and bound to nothing",
                    text=repr(atom.text)),
        path=letter.path, line=atom.line, context=cut(atom.line_text.strip(), 160),
        hint=hint,
        subject=statistic(atom.text), at=atom.start, span=(atom.start, atom.end),
        sentence=placed(text, atom.start),
    )  # fmt: skip


def _bindings(
    project: Project, letter: Letter, text: str, namespace: dict[str, Value],
    refused: Mapping[str, str],
) -> Report:  # fmt: skip
    """A binding of the letter that prints nothing: one no source answers, as in a reply to the
    reviewers, and a table or a figure, which a letter does not hold."""
    from manuscript_guard.gates.numbers_replies import bindings_said

    held = [Finding(gate=NUMBERS, code="unresolved-binding",
                    message=say("{binding} places a table, a figure or a step of the code, and a "
                                "letter holds none", binding=one.raw),
                    path=letter.path, subject=one.ref, at=one.start,
                    sentence=placed(text, one.start),
                    hint="quote a value, {{results.key}} or {{lit.key}}")
            for one in parse(text)[0] if one.namespace not in INLINE_NAMESPACES]  # fmt: skip
    said = bindings_said(project, text, letter.path, say("the covering letter"), namespace,
                         refused)  # fmt: skip
    return Report(tuple(replace(one, line=text.count("\n", 0, one.at or 0) + 1)
                        for one in (*held, *said.findings)))  # fmt: skip


# ------------------------------------------------------------------------- what it says of itself


def _of_the_record(
    project: Project, letter: Letter, text: str, namespace: Mapping[str, Value]
) -> Report:
    """What the letter, as the editor reads it, says no longer or does not say of the record."""
    from manuscript_guard.text.placeholders import substitute
    from manuscript_guard.titles import printed_setting

    printed = covering_letter.folded(
        substitute(text, {ref: value.display for ref, value in namespace.items()}))  # fmt: skip
    title = printed_setting(project, "title", dict(namespace))
    found = []
    if title and covering_letter.folded(title).rstrip(" .") not in printed:
        found.append(_found(
            letter, "letter-title-differs",
            say("the covering letter does not give the title the paper has now, {title}",
                title=repr(cut(title, 160))), severity=WARN,
            hint="write the title as `title` in paper.yaml has it",
        ))  # fmt: skip
    if letter.name and covering_letter.folded(letter.name) not in printed:
        found.append(_found(
            letter, "letter-journal-unnamed",
            say("the covering letter to {journal} does not name it", journal=letter.name),
            severity=WARN, hint="name the journal it goes to, and no other",
        ))  # fmt: skip
    for output in covering_letter.undeclared(project, text):
        found.append(_found(
            letter, "letter-overlap-undeclared",
            say("the covering letter does not name {output}, an earlier output this paper "
                "overlaps with", output=output.name), severity=WARN, subject=output.id,
            hint="declare it to the editor (ICMJE: overlapping publications), by its citation "
            "or its title. Where this paper has the same title, say what the earlier one is, in a "
            "paragraph or a point of a list that begins so: \"an article: ...\"",
        ))  # fmt: skip
    return Report(tuple(found))
