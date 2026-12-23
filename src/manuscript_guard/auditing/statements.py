"""G4 on a paper that is in no project: what its statements say, whatever the journal.

An audited paper (2026-12-15) printed a competing interests statement one sentence of which
said that part of it was still to come. It also printed a Data availability statement that
promised a deposit on a repository and named nothing to find it by, and printed that statement
twice. Without `--journal` the audit said none of it, and with one it said nothing of
the first and the last. So three notes are made whatever the journal. They are read in the
paper's text as G4 reads a project's statements (`gates.statements`), and `--strict` does not
count them. Each is read as Basile chose (2026-12-16):

- `statement-placeholder`: a sentence of a statement that says its text is still to come, "to
  be added", "to be confirmed", "placeholder", or "are pending", "is still pending", "remains
  pending" of what the statement is made of, its disclosures, details or grant number (Basile,
  2026-12-17, "Statement's own matter"); or a statement that says only that ("Pending."). A
  disclosure of a "patent pending", or of a patent application or a grant application that is
  pending, says no such thing. "TBD", "TODO" and "XXX" are G6's.
- `data-deposit-promised`: a Data availability statement with a sentence that promises a
  deposit, "will archive", "will be deposited", "will be made publicly available", or a deposit
  put off to acceptance, "to be deposited upon acceptance", and no identifier anywhere in it
  (`data_statement.IDENTIFIERS`). "Upon publication" alone promises nothing: "Data on
  publication counts" are no deposit (round 1 of #1120). A sentence that offers the data on
  request promises no deposit.
- `statement-printed-twice`: a statement of a kind whose name and words are those of an
  earlier one of the same kind, case, marks and white space aside. Two statements G4 reads as
  one kind under other names, "Funding" and "Acknowledgements", each saying "Not applicable.",
  are two (Basile, 2026-12-17, "Same name too"). A second copy is said once, by this note.

A statement is found where `check` finds one: the text under a heading of its kind, or a
paragraph's label of it and what follows the label (`disclosures._label`). Under a Declarations
heading only, a statement also starts after a sentence that is only a statement's name, as
"Funding." or "Data availability." (a run-in heading once a PDF has lost its bold). It runs to
the next sentence that reads as a label.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from dataclasses import dataclass
from pathlib import Path

from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import INFO, Finding
from manuscript_guard.said import say

GATE = "G4"
PLACEHOLDER = "statement-placeholder"
PROMISED = "data-deposit-promised"
TWICE = "statement-printed-twice"
CODES = (PLACEHOLDER, PROMISED, TWICE)

#: Something said to be pending, "are pending", "is still pending", "remains pending".
_PENDING_VERB = r"\b(?:is|are|remains?|still)\s+(?:still\s+|currently\s+)?pending\b"
#: A sentence that says its statement's text is still to come whatever it is about: "to be
#: added", "placeholder".
_TO_COME = (r"\bto be (?:added|confirmed|checked|completed|written|filled in|decided"
            r"|determined|provided|supplied)\b|\bplaceholder\b")
#: Either, or "to follow": a sentence with one is no statement's name (`_named`).
_PENDING = re.compile(f"{_PENDING_VERB}|{_TO_COME}|\\bto follow\\b", re.IGNORECASE)
#: What a statement is made of (Basile, 2026-12-17, "Statement's own matter").
_OWN_MATTER = (r"(?:disclosures?|declarations?|details?|information|statements?|texts?"
               r"|contributions?|funding|funders?|numbers?|identifiers?|DOIs?|accessions?|links?)")
#: A name in a pending statement's subject: initials or a name in capitals, or the authors.
_NAME = (r"(?:(?-i:[A-Z]{1,4}|[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)|(?:the\s+)?(?:(?:other|remaining"
         r"|two|three|four|five|both|all)\s+)?(?:co-?)?authors?)")
#: Names joined by commas and "and", "AB, CD and EF".
_NAMES = rf"{_NAME}(?:\s*,\s*{_NAME})*(?:\s*,?\s+and\s+{_NAME})?"
#: Whose a disclosure is, "CD's", "the authors'": only before a disclosure or a declaration,
#: so "AB's funding is pending." is a disclosure (round 5 of #1120).
_POSSESSIVE = r"(?:(?-i:[A-Z][\w-]*)['\u2019]s|(?:co-?)?authors['\u2019]|(?:co-?)?author['\u2019]s)"
#: The kind of statement a word of its matter may follow, "the approval number".
_KIND_WORD = (r"(?:approval|ethics|grant|funding|disclosure|registration|consent"
              r"|competing\s+interests?|conflicts?\s+of\s+interest)")


def _own_pending(names: str, possessive: str = _POSSESSIVE,
                 disclosed: str = r"(?:disclosures?|declarations?)") -> re.Pattern[str]:
    """A whole sentence, from its first word to its stop, that says its statement is still
    to come with "is pending": "[The|Our] [<possessive> [kind] disclosure | [kind] <own
    word>] [details|information|number|form|report] [(...)] [of|for|from <names>]
    is/are/remains [still|currently] pending." (round 4 of #1120). A patent application or
    a grant application that is pending is a disclosure (round 1), and so is anything but a
    disclosure after a possessive, "AB's funding" (round 5). Read strictly after three
    fix-only rounds, as #384 and #801 were (Basile, 2026-12-17, "Strict exact forms")."""
    return re.compile(
        rf"^\W*(?:(?:the|our)\s+)?(?:{possessive}\s+(?:{_KIND_WORD}\s+)?{disclosed}"
        rf"|(?:{_KIND_WORD}\s+)?{_OWN_MATTER})"
        r"(?:\s+(?:details|information|numbers?|forms?|reports?))?(?:\s*\([^()]*\))?"
        rf"(?:\s+(?:of|for|from)\s+{names})?\s+(?:is|are|remains?)\s+(?:still\s+|currently\s+)?"
        r"pending\W*$",
        re.IGNORECASE,
    )


_OWN_PENDING = _own_pending(_NAMES)
#: A whole sentence that says its statement is still to come with "to follow": "To follow.",
#: "Details to follow.", "Funding details to follow." (round 4 of #1120).
_TO_FOLLOW = re.compile(
    rf"^\W*(?:{_OWN_MATTER}\s+)?(?:(?:details|information)\s+)?to\s+follow\W*$",
    re.IGNORECASE,
)
#: A verb of depositing, in any tense.
_DEPOSIT = (r"\b(?:archiv(?:e|ed|es|ing)|deposit(?:ed|s|ing)?|upload(?:ed|s|ing)?"
            r"|releas(?:e|ed|es|ing)|post(?:ed|s|ing)?|publish(?:ed|es|ing)?)\b")
#: Data made publicly available.
_PUBLIC = r"\b(?:publicly|openly|freely)\s+(?:available|accessible)\b"
#: A sentence that promises a deposit: a verb of depositing in the future tense, or its data
#: made publicly available.
_PROMISE = re.compile(
    rf"\bwill(?:\s+(?:also|soon|then|later|\w+ly))?\s+(?:be\s+)?{_DEPOSIT}"
    rf"|\bwill(?:\s+(?:also|soon|then|later))?\s+(?:be\s+made|make)\b[^.;]{{0,80}}?{_PUBLIC}",
    re.IGNORECASE,
)
#: Data put off to the paper's acceptance or publication: a verb in the future of depositing,
#: sharing or making available, then acceptance or publication ending its clause, "will be
#: made available on acceptance.", "are to be deposited upon publication of the paper,"
#: (Basile, 2026-12-17, "Strict exact forms", round 3 of #1120).
_PUT_OFF = re.compile(
    rf"\b(?:will|shall|(?:is|are)\s+to)\s+(?:also\s+)?be\s+(?:{_DEPOSIT}|shared"
    r"|(?:made\s+(?:publicly\s+|openly\s+|freely\s+)?)?available)\b[^.;]*?"
    r"\b(?:(?:up)?on|after)\s+(?:the\s+)?(?:acceptance|publication)"
    r"(?:\s+of\s+(?:the|this|our)\s+(?:paper|article|manuscript|study|work))?(?=\s*(?:[.,;:)]|$))",
    re.IGNORECASE,
)
#: A sentence that offers the data to whoever asks, or to those whose proposal is approved,
#: which promises no deposit (round 3 of #1120).
_ON_REQUEST = re.compile(r"\brequest|\bpropos\w*\b[^.;]*\bapproved\b", re.IGNORECASE)
#: Words a statement's name holds none of: a sentence with one says something.
_SAYS = re.compile(
    r"\b(?:is|are|was|were|be|been|has|have|had|will|would|shall|should|may|can|did|does"
    r"|do|no|not|none|nothing)\b",
    re.IGNORECASE,
)
#: The most words a sentence that is only a statement's name holds: "Ethics approval and
#: consent to participate" (BMC).
_NAME_WORDS = 6
#: The most words a sentence that names a statement of no standard kind holds, "Consent for
#: publication": a longer one is read as a sentence of the statement before it.
_OTHER_NAME_WORDS = 3
#: Initials or an acronym, "AB": a name of no kind holds none.
_INITIALS = re.compile(r"^[A-Z]{2,}[,.]?$")
#: A verb in the past, "checked": a name of no kind holds none.
_PAST = re.compile(r"ed[,.]?$", re.IGNORECASE)
#: Where a sentence ends: a stop, then white space and a capital or a digit.
_SENTENCE_END = re.compile(r"(?<=[.!?])[\"')\]”’]*\s+(?=[\"'(\[“‘]*[A-Z0-9])")
#: A run of lines with words on them: a paragraph.
_PARAGRAPH = re.compile(r"(?:[^\n]*\S[^\n]*(?:\n|$))+")


@dataclass(frozen=True)
class Statement:
    """A statement of one kind: its words, where its heading or label starts, and its name,
    the heading's title, the label or the sentence that names it."""

    kind: str
    text: str
    start: int
    name: str = ""


def _sentences(text: str, at: int = 0) -> list[tuple[str, int]]:
    """Each sentence of `text` with where it starts, offset by `at`."""
    out, start = [], 0
    for end in [*_SENTENCE_END.finditer(text), None]:
        stop = end.start() if end is not None else len(text)
        piece = text[start:stop]
        if piece.strip():
            out.append((piece.strip(), at + start + len(piece) - len(piece.lstrip())))
        if end is not None:
            start = end.end()
    return out


def _named(sentence: str, data_heading: str | None) -> list[str] | None:
    """The kinds a sentence that is only a statement's name opens, "Funding." or "Ethics
    approval and consent to participate.", where it is one; None where it says something."""
    from manuscript_guard.gates.statements import _label_of

    words = sentence.strip().rstrip(".:").strip(" *_")
    # A colon inside is a list's, "AE: Conceptualization, Funding acquisition.", as PLOS
    # writes the contributions; and a placeholder, "Placeholder for the funders.", is none.
    if (not words or not words[:1].isupper() or len(words.split()) > _NAME_WORDS
            or re.search(r"[\d:]", words) or _SAYS.search(words) or _PENDING.search(words)
            or not sentence.rstrip().endswith((".", ":"))):  # fmt: skip
        return None
    kinds = _label_of(words, data_heading)
    if kinds:
        return kinds
    # A name of no statement, "Animal welfare." or "Consent for publication.", ends the one
    # before it; a short sentence, "Both authors read it." or "AB and CD.", does not.
    tokens = words.split()
    if (len(tokens) > _OTHER_NAME_WORDS or any(_INITIALS.match(token) for token in tokens)
            or any(_PAST.search(token) for token in tokens)):  # fmt: skip
        return None
    return []


def _run_in(body: str, at: int, data_heading: str | None) -> list[Statement]:
    """The statements a Declarations section's own text holds after a sentence that is
    only a statement's name, each running to the next sentence or paragraph's label."""
    from manuscript_guard.gates.disclosures import _label

    marks: list[tuple[int, int, list[str], str]] = []
    for paragraph in _PARAGRAPH.finditer(body):
        if _label(paragraph[0]) is not None:
            marks.append((at + paragraph.start(), at + paragraph.start(), [], ""))
            continue
        for sentence, start in _sentences(paragraph[0], at + paragraph.start()):
            kinds = _named(sentence, data_heading)
            if kinds is not None:
                marks.append((start, start + len(sentence), kinds, sentence))
    out = []
    for index, (start, end, kinds, name) in enumerate(marks):
        stop = marks[index + 1][0] if index + 1 < len(marks) else at + len(body)
        text = body[end - at:stop - at]
        out += [Statement(kind, text, start, name) for kind in kinds]
    return out


def statements_in(text: str, data_heading: str | None = None) -> list[Statement]:
    """Each statement of a standard kind `text` holds, in the order they start."""
    from manuscript_guard.gates.disclosures import DECLARATIONS, _label, _own
    from manuscript_guard.gates.statements import (
        KINDS,
        _cut,
        _label_of,
        _one_blank_line,
        _unprinted,
        kinds_of,
    )
    from manuscript_guard.text.blocks import scannable
    from manuscript_guard.text.sections import split_sections

    printed = _unprinted(scannable(text))
    starts = [0, *(found.end() for found in re.finditer(r"\n", printed))]
    sections = [s for s in split_sections(printed) if s.title]
    found: list[Statement] = []
    spans: list[tuple[int, list[str]]] = []
    for section in sections:
        start = starts[section.line - 1]
        kinds = kinds_of(section.title, data_heading)
        spans.append((start, kinds))
        if _declares(kinds, DECLARATIONS):
            body_at = printed.find(section.body, start) if section.body else -1
            if body_at >= 0:
                found += _run_in(section.body, body_at, data_heading)
        found += [Statement(kind, _own(_one_blank_line(section.enclosed), kind), start,
                            section.title)
                  for kind in kinds if kind in KINDS]  # fmt: skip
    heads = [start for start, _kinds in spans]
    for paragraph in _PARAGRAPH.finditer(printed):
        labelled = _label(paragraph[0])
        if labelled is None or paragraph[0].lstrip().startswith("#"):
            continue
        label, rest = labelled
        here = bisect_right(heads, paragraph.start()) - 1
        within = spans[here][1] if here >= 0 else []
        after = heads[here + 1] if here + 1 < len(heads) else len(printed)
        held = rest if rest.strip() else _cut(printed[paragraph.end():after], data_heading)
        found += [Statement(kind, held, paragraph.start(), label)
                  for kind in _label_of(label, data_heading) if kind not in within]  # fmt: skip
    return sorted(found, key=lambda statement: statement.start)


def _declares(kinds: list[str], declarations: str) -> bool:
    """Whether a heading of `kinds` is a Declarations heading, under which a sentence that is
    only a statement's name opens one (Basile, 2026-12-16: there only)."""
    return declarations in kinds


def _identified(text: str) -> bool:
    """Whether a statement names a DOI, an accession number, a handle or an archived page."""
    from manuscript_guard.gates.data_statement import IDENTIFIERS

    return any(re.search(pattern, text, re.IGNORECASE) for pattern in IDENTIFIERS)


def _deposits(kind: str) -> bool:
    """Whether a promised deposit is noted in a statement of `kind`: in the Data
    availability statement only."""
    from manuscript_guard.gates.statements import DATA

    return kind == DATA


def _words(text: str) -> str:
    """A statement's words, as two copies of it are compared: case, accents, marks and white
    space aside."""
    from manuscript_guard.gates.disclosures import fold

    return " ".join(re.findall(r"\w+", fold(text)))


def _copy_of(statement: Statement) -> tuple[str, str, str]:
    """What two copies of one statement share: its kind, its name without a heading's number,
    "6. Funding" (round 2 of #1120), and its words, each as `_words` reads them (Basile,
    2026-12-17, "Same name too")."""
    from manuscript_guard.gates.disclosures import _NUMBER

    return statement.kind, _words(_NUMBER.sub("", statement.name)), _words(statement.text)


def _still_to_come(sentence: str) -> bool:
    """Whether a sentence of a statement says part of it is still to come: "to be added" or
    "placeholder" in it, or the whole sentence one of the forms of "is pending" or "to
    follow" (`_OWN_PENDING`, `_TO_FOLLOW`)."""
    said = sentence.strip()
    return (re.search(_TO_COME, said, re.IGNORECASE) is not None
            or _OWN_PENDING.match(said) is not None or _TO_FOLLOW.match(said) is not None)


def _promises(sentence: str) -> bool:
    """Whether a sentence promises a deposit: a verb of depositing in the future tense, the data
    to be made public, or data put off to acceptance or publication (`_PUT_OFF`)."""
    return _PROMISE.search(sentence) is not None or _PUT_OFF.search(sentence) is not None


def _finding(code: str, message: str, hint: str, kind: str, path: Path | None,
             line: int | None) -> Finding:  # fmt: skip
    return Finding(gate=GATE, code=code, severity=INFO, message=message, path=path, line=line,
                   hint=hint, subject=kind)  # fmt: skip


def notes(text: str, place, data_heading: str | None = None) -> list[Finding]:
    """The three notes on the statements of `text`, one document; `place` gives the path
    and the line of an offset in it, and how a message names that place."""
    from manuscript_guard.gates.statements import NAMES, _placeholder

    seen: dict[tuple[str, str, str], Statement] = {}
    out: list[Finding] = []
    for statement in statements_in(text, data_heading):
        words, name = _words(statement.text), NAMES[statement.kind]
        if not words:
            continue
        path, line, _said = place(statement.start)
        first = seen.get(_copy_of(statement))
        if first is not None:
            out.append(_finding(
                TWICE, say("the {statement} is printed twice, the same words both times; the "
                           "first is at {place}", statement=name, place=place(first.start)[2]),
                "keep one of them, where the journal asks for the statement", statement.kind,
                path, line))  # fmt: skip
            continue
        seen[_copy_of(statement)] = statement
        if _placeholder(statement.text):
            out.append(_finding(
                PLACEHOLDER, say("the {statement} says only that it is still to come: {text}",
                                 statement=name, text=repr(" ".join(statement.text.split()))),
                _WRITE_IT, statement.kind, path, line))  # fmt: skip
            continue
        sentences = _sentences(statement.text)
        for sentence, _at in sentences:
            if _still_to_come(sentence):
                out.append(_finding(
                    PLACEHOLDER, say("the {statement} says part of it is still to come: {text}",
                                     statement=name, text=repr(" ".join(sentence.split()))),
                    _WRITE_IT, statement.kind,
                    *_where(text, sentence, statement.start, place)))  # fmt: skip
        promised = next((sentence for sentence, _at in sentences if _promises(sentence)
                         and not _ON_REQUEST.search(sentence)), None)  # fmt: skip
        if _deposits(statement.kind) and promised is not None and not _identified(
                statement.text):
            out.append(_finding(
                PROMISED, say("the {statement} promises a deposit and names nothing to find it "
                              "by: {text}", statement=name,
                              text=repr(" ".join(promised.split()))),
                "deposit the data and the code before the paper is sent and give the DOI or the "
                "accession number, or say where and how they can be had now", statement.kind,
                *_where(text, promised, statement.start, place)))
    return out


#: What a placeholder's note asks.
_WRITE_IT = ("write the statement as it will be sent, or take the sentence out until it can "
             "be: a journal prints the statement as the authors' declaration")


def _where(text: str, sentence: str, start: int, place) -> tuple[Path | None, int | None]:
    """The path and the line of `sentence` in `text`, looked for from `start`, or the
    statement's own where it is not found as it stands."""
    found = text.find(sentence, start)
    path, line, _said = place(found if found >= 0 else start)
    return path, line


def notes_of(project: Project) -> list[Finding]:
    """The notes on the statements of the main text and of the supplement, each read as one
    document: a statement in both is printed once in each."""
    from manuscript_guard.gates.ai_use import supplement_text
    from manuscript_guard.gates.data_statement import _profile_heading
    from manuscript_guard.gates.journal import main_text
    from manuscript_guard.gates.statements import _document, _located, _main_file
    from manuscript_guard.text.reader import LATEX, manuscript_format

    folder = project.path("manuscript")
    if not folder.is_dir():
        return []
    heading = _profile_heading(project)
    root = project.root
    if manuscript_format(folder) == LATEX:
        # The printed view stands for the document as a whole, whose lines are not the files'.
        main = _main_file(folder)

        def nowhere(_offset: int):
            return main, None, _shown(main, None, root)

        return [*notes(main_text(project), nowhere, heading),
                *notes(supplement_text(project), nowhere, heading)]
    out: list[Finding] = []
    for supplementary in (False, True):
        joined, sources = _document(folder, supplementary=supplementary)

        def placed(offset: int, joined=joined, sources=sources):
            path, line = _located(joined, sources, offset)
            return path, line, _shown(path, line, root)

        out += notes(joined, placed, heading)
    return out


def _shown(path: Path | None, line: int | None, root: Path) -> str:
    """A place as a gate names one, "manuscript/main.md:12", which the audit puts back in the
    paper (`auditing.gates._relocated`)."""
    if path is None:
        return "the manuscript"
    try:
        named = Path(path).resolve().relative_to(Path(root).resolve()).as_posix()
    except ValueError:
        named = Path(path).name
    return f"{named}:{line}" if line is not None else named


__all__ = ["CODES", "PLACEHOLDER", "PROMISED", "TWICE", "Statement", "notes", "notes_of",
           "statements_in"]  # fmt: skip
