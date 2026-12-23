"""G6 and G14 on a paper that is in no project.

Both gates read a project's manuscript folder, so the paper is put into one made for it in a
temporary folder (`audit_project`) and the gates run on that as `check` runs them: a Markdown
paper as `manuscript/main.md`; a LaTeX entry as `manuscript/main.tex`, beside the files of
its tree at their own paths, and the packages and classes its folder holds; a .docx through
the conversion `init --from` makes (`from_word.convert`), so that its words are read as they
would be once the paper is brought into a project, but for a reference list its reference
manager's field or style marks with text after it before the next heading, which is left
unread (`blanked`). Without pandoc a .docx is not converted,
and the two gates are passed over for it with a note. A PDF's text (`auditing.pdf`) is
staged as Markdown, each line that holds a section's name alone made a heading
(`_staged_pdf`). Each finding's path is put back to the paper's; in a converted .docx its line
is a line of the converted text, which the report says as the document's heading and
paragraph (`auditing.paragraphs`), and in a PDF the line of its text, which the report says
as a page and a line. A place a finding's message names, as G14 names where an abbreviation was
first defined, is put back the same way (`_relocated`): it named the staged copy,
"manuscript/main.md:476", of a paper called anything else.

The project's `paper.yaml` is empty but for what the audit is told: `--english` declares the
paper's English, `--known` lists the words its readers know, names, initials and the field's
terms, which G14 then neither asks defined, reports the spelling of nor reads as code, and
`--submission-residue` makes the residue that answers a reviewer a failure, as `check` does
at the submission stage. Neither gate's finding is counted by `--strict`.

G14's messages and hints say what to set in `paper.yaml`, which a paper audited alone has
none of, so the audit says it in its own words (`_FOR_AN_AUDIT`): the page's setting and the
command line's flag that do the same (the author's audit, 2026-11-10).
"""

from __future__ import annotations

import re
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from functools import partial
from pathlib import Path

from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import Finding
from manuscript_guard.keys import Notice
from manuscript_guard.said import PLACE, Said, filled, reworded, say
from manuscript_guard.text.once import texts_once

#: What `--english` says, as paper.yaml spells it.
ENGLISH = {"british": "en-GB", "american": "en-US"}
#: The words of `--english` for an English as paper.yaml spells it.
_ENGLISH_FLAG = {spelt: word for word, spelt in ENGLISH.items()}
#: An English as paper.yaml spells it, in words.
_ENGLISH_NAME = {"en-GB": say("British"), "en-US": say("American")}
#: What a word the readers know is given as, on the page and on the command line.
KNOWN = 'a known word (on the page, "Words to leave alone"; on the command line, --known)'

#: An English as a gate's message gives it, or the name it has in the message's pattern.
_AN_ENGLISH = r"(en-GB|en-US|\{\w+\})"
#: What G14 tells a project to set in `paper.yaml`, said as an audit sets it: each phrase, in a
#: message or in its pattern, with the pattern of what replaces it, `{chosen}` and `{flag}` made
#: from the English the phrase names. `tests/test_audit.py` holds that each one still matches
#: what the gate writes, so that a gate reworded is noticed rather than left saying paper.yaml.
#: (G4 under `--journal` reads no English from paper.yaml in an audit, `FROM_RECORDS`.)
_FOR_AN_AUDIT: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"list it in quotes under `language: known_abbreviations:` in paper\.yaml "
                r"if this journal's readers"),
     f"give it to the audit as {KNOWN} if the paper's readers"),
    (re.compile(r"list that one word under `language: accepted_spellings:` in paper\.yaml"),
     f"give it to the audit as {KNOWN}"),
    (re.compile(r"list it under `language: code_names_kept:` in paper\.yaml"),
     f"give it to the audit as {KNOWN}"),
    (re.compile(r"paper\.yaml declares no English"), "no English was chosen for this audit"),
    (re.compile(rf"[Ss]et english_variant: {_AN_ENGLISH}(?: in paper\.yaml)?"),
     'choose {chosen} English (on the page, "English of the paper"; on the command line, '
     "--english {flag})"),
    (re.compile(rf"paper\.yaml says english_variant: {_AN_ENGLISH}"),
     # The English is the reader's (--english) or, under --journal, the profile's.
     "the audit holds the paper to {chosen} English"),
)  # fmt: skip


def _english(spelt: str) -> dict[str, str]:
    return {"chosen": _ENGLISH_NAME[spelt], "flag": _ENGLISH_FLAG[spelt]}


def for_an_audit(text: str) -> str:
    """A gate's message or hint with what it tells a project to set in paper.yaml said as an
    audit sets it (`_FOR_AN_AUDIT`)."""
    for phrase, put in _FOR_AN_AUDIT:
        text = phrase.sub(partial(_named, put), text)
    return text


def _named(put: str, found: re.Match[str]) -> str:
    """What replaces a phrase of a gate's text, with the English the phrase names in it; the
    phrase itself where it names none, as a paper that quotes a pattern's `{variant}` does."""
    if not found.re.groups:
        return put
    return filled(put, _english(found[1])) if found[1] in _ENGLISH_NAME else found[0]


def pattern_for_an_audit(pattern: str) -> tuple[str, str]:
    """A gate's pattern said as an audit says it, and the name of the English it had in it, ""
    where it had none: `tools/finding_patterns.py` lists what this makes of each pattern."""
    named = ""
    for phrase, put in _FOR_AN_AUDIT:
        for found in phrase.finditer(pattern):
            named = found[1].strip("{}") if found.re.groups else named
        pattern = phrase.sub(put.replace("\\", r"\\"), pattern)
    return pattern, named


def said_for_an_audit(said: str) -> str:
    """What `for_an_audit` makes of `said`, with a pattern and values where `said` has them;
    `said` itself where the two would not read the same."""
    if not isinstance(said, Said):
        return said
    values = {name: said_for_an_audit(value) if isinstance(value, str) else value
              for name, value in said.values.items()}  # fmt: skip
    pattern, named = pattern_for_an_audit(said.pattern)
    if named and str(values.get(named)) in _ENGLISH_NAME:
        values |= _english(str(values[named]))
    names = {found[1] for found in PLACE.finditer(pattern)}
    if not names - {None} <= set(values):
        return said
    values = {name: value for name, value in values.items() if name in names}
    made = Said(filled(pattern, values), pattern, values, said.sense)
    return made if made == for_an_audit(str(said)) else said


@dataclass(frozen=True)
class Tracked:
    """One correction G14 would make in a .docx, as the document prints it: `old` becomes
    `new`, found by the words of its paragraph just `before` and `after` it; `codes` are the
    findings it corrects (`corrections.py`), and `line` the line of the converted text it
    stands on, as theirs is. `left_out` says why it cannot be written as a tracked change,
    where it cannot: its words are then the converted text's, and its finding stays a
    comment."""

    codes: tuple[str, ...]
    old: str
    new: str
    before: str = ""
    after: str = ""
    line: int = 0
    left_out: str = ""


@dataclass
class GateRun:
    """G6 and G14 on one paper: their findings, at the paper's paths, or why they did not run."""

    paper: Path
    writing: list[Finding] = field(default_factory=list)
    language: list[Finding] = field(default_factory=list)
    note: str = ""
    #: Whether the lines are lines of a converted text, not of the paper itself.
    converted: bool = False
    #: For a converted .docx, where each line of the converted text stands in the document,
    #: "Methods, paragraph 3" (`auditing.paragraphs`); for a PDF whose lines were rebuilt
    #: into paragraphs, those lines (`auditing.pdf.PdfText`), each a page and a line.
    places: object = None
    #: For a .docx whose copy in Track Changes is asked for (`--tracked`), each correction
    #: G14 is sure of; empty otherwise.
    corrections: list[Tracked] = field(default_factory=list)
    #: For a PDF, what G6 and G14 read of it (`_staged_pdf`), a note of the report's
    #: (`keys.Notice`), which it takes as it is; "" where there is none.
    read: str = ""
    #: The paper's tables and figures held to the order ICMJE asks for, as G2 holds a
    #: project's (`auditing.displays`); None where they could not be read.
    displays: object = None
    #: G4's notes on what the paper's statements say, whatever the journal
    #: (`auditing.statements`).
    statements: list[Finding] = field(default_factory=list)


@dataclass(frozen=True)
class _Staged:
    files: dict[str, str]
    back: dict[str, Path]
    converted: bool = False
    #: For a PDF, the line of its text (`auditing.pdf.PdfText.text`) that each line of the
    #: staged `main.md` is, from 1.
    lines: tuple[int, ...] = ()
    #: For a PDF whose headings cannot be placed exactly (`auditing.pdf.PdfText.placed`):
    #: where its Abstract ends is not read, so G4's limits on its words are not checked.
    unplaced: bool = False
    #: For a PDF, a line of its text in words, "page 3, line 12" (`PdfText.said`); for a
    #: .docx, a line of its converted text, "Methods, paragraph 3" (`places`).
    said: Callable[[int | None], str] | None = None
    #: For a .docx, where each line of the converted text stands (`auditing.paragraphs`).
    places: object = None
    #: For a PDF, by the staged file's name, the lines of it, from 1, that the PDF repeats at
    #: the top or the foot of its pages (`auditing.pdf.PdfText.repeated`), where G14 asks no
    #: definition of a short form.
    running: dict[str, frozenset[int]] = field(default_factory=dict)
    #: For a PDF whose lines were rebuilt into paragraphs (`auditing.pdf.read_paragraphs`), by
    #: the staged file's name, where each display runs in it, `(first, last)` lines from 1,
    #: which G14 reads as a Word paper's tables and legends (`gates.language._file`); and the
    #: files as G6 reads them, each superscript citation bracketed, "shown[2-4]". Empty
    #: otherwise.
    displays: dict[str, tuple[tuple[int, int], ...]] = field(default_factory=dict)
    cited: dict[str, str] = field(default_factory=dict)
    #: For a PDF, what G6 and G14 read of it, said once in the report: its lines rebuilt into
    #: paragraphs, or not and why; "" where it was not asked.
    read: str = ""
    #: For a PDF whose lines were rebuilt, the text that places their findings
    #: (`auditing.pdf.PdfText`), which is not the one the rest of the audit reads.
    placer: object = None

    @property
    def from_pdf(self) -> frozenset[str]:
        """The staged files' names whose text was read from a PDF, by where each came from."""
        return frozenset(name for name, source in self.back.items()
                         if source.suffix.lower() == ".pdf")  # fmt: skip


def _staged_pdf(paper: Path, paragraphs: bool = False) -> _Staged:
    """A PDF's text as the Markdown G4, G6 and G14 read: each line of it a line, and each line
    that holds a section's name alone (`auditing.pdf.heading_title`) a heading, a blank line
    before and after it, a structured abstract's a heading under the Abstract's where it can
    be placed (`PdfText.placed`), with the line of the text each line of the Markdown is. A
    run-in label's heading has the rest of its line under it; the keywords' rest is a
    paragraph of its own, the list of the paper's keywords G14 reads in the Abstract's
    scope, and the lines after it the main text's (`gates.language._keywords_lists`).

    With `paragraphs`, for G6 and G14 alone, the lines are those rebuilt from where each word
    is set (`auditing.pdf.read_paragraphs`, `_staged_paragraphs`). Where they cannot be
    rebuilt, Xpdf's pdftotext being the one found among the reasons, the lines are staged as
    without it, and `read` says why (the author, 2026-11-26, answer 1), each short form the
    paper prints with a hyphen read with it where a line prints it without
    (`_hyphens_put_back`)."""
    from manuscript_guard.auditing.pdf import UnreadablePdf, after_label, read_paragraphs, read_pdf
    from manuscript_guard.auditing.pdf_layout import NotRebuilt
    from manuscript_guard.text.section_names import names_keywords

    note = ""
    try:
        if paragraphs:
            try:
                return _staged_paragraphs(paper, read_paragraphs(paper))
            except NotRebuilt as exc:
                note = Notice(
                    say("{file}: G6 and G14 read its lines as pdftotext gives them, not rebuilt "
                        "into paragraphs, its tables and legends as its text: {why}",
                        file=paper.name, why=exc.args[0]),
                    f"{paper.name} paragraphs")  # fmt: skip
        pdf = read_pdf(paper)
    except UnreadablePdf as exc:
        raise ValueError(str(exc)) from None
    placed = pdf.placed
    levels = ({line: (title, level) for line, title, level in placed} if placed is not None
              else {line: (title, 1) for line, title in pdf.headings})  # fmt: skip
    staged: list[str] = []
    lines: list[int] = []
    repeated = pdf.repeated
    running: list[int] = []
    texts = pdf.text.split("\n")
    for at, text in enumerate(_hyphens_put_back(texts) if paragraphs else texts, 1):
        said = ["", f"{'#' * levels[at][1]} {levels[at][0]}", ""] if at in levels else [text]
        if at in repeated and at not in levels:
            running.append(len(staged) + 1)
        if at in pdf.run_in:
            # The rest of a run-in label's line is the Abstract's first text, or the keywords:
            # a PDF's text marks no paragraph, so their list is that line alone (DESIGN.md,
            # Known gaps).
            said.append(after_label(text))
            if names_keywords(levels[at][0]):
                said.append("")
        staged += said
        lines += [at] * len(said)
    return _Staged({"main.md": "\n".join(staged) + "\n"}, {"main.md": paper}, lines=tuple(lines),
                   unplaced=placed is None, said=pdf.said,
                   running={"main.md": frozenset(running)}, read=note)  # fmt: skip


def _staged_paragraphs(paper: Path, pdf) -> _Staged:
    """A PDF's lines rebuilt into paragraphs (`auditing.pdf.read_paragraphs`) staged as
    `_staged_pdf` stages its lines, with a blank line between two paragraphs, each display
    one block that opens with its legend, whose lines G14 is given (`_Staged.displays`); a
    word broken at a line's end, a short form, "RE-" then "AIM", or a word in lower case,
    "com-" then "prises", joined on its first line (`_joined`); and G6's copy of the text with
    each superscript citation bracketed. Each
    staged line is still one line of the text, and the text places their findings."""
    from manuscript_guard.auditing.pdf import after_label
    from manuscript_guard.text.section_names import names_keywords

    placed = pdf.placed
    levels = ({line: (title, level) for line, title, level in placed} if placed is not None
              else {line: (title, 1) for line, title in pdf.headings})  # fmt: skip
    texts, cited = _joined(pdf.text.split("\n"), list(pdf.cited), pdf.paragraphs, levels)
    staged: list[str] = []
    marked: list[str] = []
    lines: list[int] = []
    repeated = pdf.repeated
    running: list[int] = []
    displays: dict[int, list[int]] = {}
    previous = None
    for at, text in enumerate(texts, 1):
        if at in levels:
            said = ["", f"{'#' * levels[at][1]} {levels[at][0]}", ""]
            if at in pdf.run_in:
                said.append(after_label(text))
                if names_keywords(levels[at][0]):
                    said.append("")
            staged += said
            marked += said
            lines += [at] * len(said)
            previous = None
            continue
        if not text:
            # The rest of a word joined on the line before it.
            continue
        gap = [""] if previous is not None and pdf.paragraphs[at - 1] != previous else []
        previous = pdf.paragraphs[at - 1]
        if at in repeated:
            running.append(len(staged) + len(gap) + 1)
        display = pdf.of_display[at - 1]
        if display is not None:
            displays.setdefault(display, []).append(len(staged) + len(gap) + 1)
        staged += [*gap, text]
        marked += [*gap, cited[at - 1]]
        lines += [at] * (len(gap) + 1)
    return _Staged({"main.md": "\n".join(staged) + "\n"}, {"main.md": paper}, lines=tuple(lines),
                   unplaced=placed is None, said=pdf.said,
                   running={"main.md": frozenset(running)},
                   displays={"main.md": tuple((min(at), max(at)) for at in displays.values())},
                   cited={"main.md": "\n".join(marked) + "\n"},
                   read=Notice(_rebuilt_said(paper.name, pdf), f"{paper.name} paragraphs"),
                   placer=pdf)  # fmt: skip


def _rebuilt_said(file: str, pdf) -> str:
    """What G6 and G14 are said to have read of a PDF whose lines were rebuilt into
    paragraphs, with the publisher's matter they leave out, where any was taken out
    (`_publisher_taken`); of one whose lines were not, `_staged_pdf` says why."""
    return say(
        "{file}: G6 and G14 read its lines rebuilt into paragraphs from where each word is set "
        "({reader}), its tables and legends as displays, as a Word paper's; their findings' "
        "places count the lines down each page in reading order, left column first; they leave "
        "out the publisher's matter: {taken}" if pdf.taken else
        "{file}: G6 and G14 read its lines rebuilt into paragraphs from where each word is set "
        "({reader}), its tables and legends as displays, as a Word paper's; their findings' "
        "places count the lines down each page in reading order, left column first",
        file=file, reader=pdf.reader.split(",")[0], taken=_publisher_taken(pdf))  # fmt: skip


def _publisher_taken(pdf) -> str:
    """The publisher's matter taken out of `pdf` (`PdfText.taken`): the sidebar beside the
    first page's text, found by where its blocks stand and how they are set, and the blocks a
    publisher's label opens or stands over; "" where none was."""
    sidebar = len(pdf.taken) - pdf.labelled
    beside = say("the sidebar beside the first page's text, {blocks} set small and narrow beside "
                 "it with nothing of the text above them", blocks=_blocks(sidebar))  # fmt: skip
    labelled = say("{blocks} that a publisher's label opens or stands over (a licence, how to "
                   "cite it, the editors, the dates, a revised version's amendments and the note "
                   "under them)", blocks=_blocks(pdf.labelled))  # fmt: skip
    if sidebar and pdf.labelled:
        return say("{first}, and {rest}", first=beside, rest=labelled)
    return beside if sidebar else labelled if pdf.labelled else ""


def _blocks(count: int) -> str:
    return say("{count} block" if count == 1 else "{count} blocks", count=count)


#: A short form broken at a line's end: its first part, ending on a capital or a digit,
#: and the hyphen; and its rest at the next line's start, a capital or a digit first.
_BROKEN_FORM = re.compile(r"(\S*[A-Z0-9])-$")
_FORM_REST = re.compile(r"[A-Z0-9][A-Za-z0-9]*(?:-[A-Za-z0-9]+)*(?=[^\w-]|$)")
#: A word cut at a line's end: its first part, letters and the hyphens between them, at the
#: line's start or after a space, a bracket, a quote or a dash, and the hyphen; and its rest
#: at the next line's start, letters and the hyphens between them. A web address cut at one of
#: its hyphens, "kites-and-", follows none of these and is not joined.
_CUT_WORD = re.compile(
    r"(?:^|(?<=[\s(\[{\"'\u2018\u201c\u2013\u2014]))([^\W\d_]+(?:-[^\W\d_]+)*)-$")
_WORD_REST = re.compile(r"[^\W\d_]+(?:-[^\W\d_]+)*(?=[^\w-]|$)")
#: Words a line prints joined by hyphens, "well-known".
_HYPHENED_WORDS = re.compile(r"[^\W\d_]+(?:-[^\W\d_]+)+")
#: The words a suspended hyphen stands before, "low- and middle-income", "short- or long-term",
#: "low- vs. high-income": a line that ends on such a hyphen cuts no word, and is left as
#: printed for G14 to read as it did (round 1 of #1123).
_SUSPENDED_BEFORE = frozenset({"and", "or", "versus", "vs"})
#: Words a suspended hyphen stands before only where a hyphened word follows them on the line,
#: "low- to middle-income", "short- nor long-term": "do-" then "nor was" is "donor" and "pho-"
#: then "to was" is "photo" (rounds 2 and 3 of #1123). A word of letters or digits then a
#: hyphen is hyphened, "middle- and high-income", "3-fold" (round 4).
_SUSPENDED_BEFORE_HYPHENED = frozenset({"to", "nor"})
_HYPHENED_NEXT = re.compile(r"\s+[^\W_]+-")


def _joined(texts: list[str], cited: list[str], paragraphs: tuple[int, ...],
            headings: dict) -> tuple[list[str], list[str]]:  # fmt: skip
    """The lines, and G6's copy of them, with each word broken at a line's end joined on the
    first of two lines of one paragraph where neither line is a heading (`headings`, by line
    from 1), as `_word_cut` joins it: a short form, "RE-" then "AIM", with its hyphen, and a word
    in lower case, "com-" then "prises", as Xpdf's pdftotext joins it. A long form G14 reads
    is joined so before G14 reads it. G14 reads the breaks this leaves as before, by its own
    way of joining a word of a long form a line cut (`gates.language._rejoined`, #784): a
    suspended hyphen, "low-" then "and", a rest that opens on a capital, and a hyphen other
    than the hyphen-minus. The second line keeps the rest of its words; it is empty where it
    held the rest alone."""
    texts, cited = list(texts), list(cited)
    printed = _printed_pairs(texts)
    for at in range(len(texts) - 1):
        if paragraphs[at] != paragraphs[at + 1] or at + 1 in headings or at + 2 in headings:
            continue
        cut = _word_cut(texts[at], texts[at + 1], printed)
        if cut is None:
            continue
        word, kept = cut
        texts[at] = (texts[at] if kept else texts[at][:-1]) + word
        texts[at + 1] = texts[at + 1][len(word):].lstrip()
        if cited[at].endswith("-") and cited[at + 1].startswith(word):
            cited[at] = (cited[at] if kept else cited[at][:-1]) + word
            cited[at + 1] = cited[at + 1][len(word):].lstrip()
    return texts, cited


def _word_cut(first: str, second: str, printed: frozenset[str]) -> tuple[str, bool] | None:
    """The rest of a word `first` breaks at its end and `second` opens on, and whether the
    hyphen between stays; None where `first` breaks no word or `second` holds no rest of one.
    A short form's two parts hold two capitals or more between them and its hyphen stays. A
    word in lower case, its first part ending and its rest opening on a lower-case letter, is
    joined as Xpdf's pdftotext joins it, the hyphen dropped, unless the paper prints the word
    on each side of it joined by a hyphen inside a line (`printed`, `_printed_pairs`): a
    compound, "well-known", keeps it (Basile, 2026-12-16, "As Xpdf, paper's own"). A rest that
    is a word a suspended hyphen stands before, "low-" then "and middle-income" or "to
    middle-income", is none (`_suspended`)."""
    form, rest = _BROKEN_FORM.search(first), _FORM_REST.match(second)
    if form is not None and rest is not None:
        if sum(char.isupper() for char in form.group(1) + rest.group()) < 2:
            return None
        return rest.group(), True
    word, rest = _CUT_WORD.search(first), _WORD_REST.match(second)
    if word is None or rest is None:
        return None
    left, right = word.group(1), rest.group()
    if not _in_lower_case(left, right) or _suspended(right, second[rest.end():]):
        return None
    pair = f"{left.rsplit('-', 1)[-1]}-{right.split('-', 1)[0]}".casefold()
    return right, pair in printed


def _suspended(right: str, after: str) -> bool:
    """Whether a line's end on a hyphen is a suspended one: its rest `right` is a word of
    `_SUSPENDED_BEFORE`, or of `_SUSPENDED_BEFORE_HYPHENED` with a hyphened word next
    (`after`, the line's words after the rest)."""
    word = right.casefold()
    return word in _SUSPENDED_BEFORE or (word in _SUSPENDED_BEFORE_HYPHENED
                                         and _HYPHENED_NEXT.match(after) is not None)


def _in_lower_case(left: str, right: str) -> bool:
    """Whether a word cut into `left` and `right` is cut in lower case: `left` ends and
    `right` opens on a lower-case letter. A rest that opens on a capital, "anti-" then
    "Inflammatory", is no word's."""
    return left[-1].islower() and right[0].islower()


def _printed_pairs(texts: list[str]) -> frozenset[str]:
    """Each two words a line prints joined by a hyphen, "well-known", case folded: a word
    that runs on from one line to the next is in neither line whole, and is in none."""
    pairs: set[str] = set()
    for text in texts:
        for match in _HYPHENED_WORDS.finditer(text):
            parts = match.group().casefold().split("-")
            pairs.update(f"{one}-{other}" for one, other in zip(parts, parts[1:], strict=False))
    return frozenset(pairs)


#: A short form printed with a hyphen, "GPS-RT", "SARS-CoV-2": its first part, two capitals
#: or digits or more with a capital among them, and each other part after a hyphen.
_HYPHENED_FORM = re.compile(r"(?<![\w-])[A-Z0-9]*[A-Z][A-Z0-9]*(?:-[A-Za-z0-9]+)+(?![\w-])")


def _hyphens_put_back(texts: list[str]) -> list[str]:
    """The lines with each word that is a short form the paper prints with hyphens, its
    hyphens taken out, read with them: Xpdf's pdftotext joins a short form cut at its hyphen
    across a line's end without the hyphen, "GPS-" and "RT" becoming "GPSRT", which is read
    as "GPS-RT" where the paper prints that (Basile, 2026-12-15, "Hyphen-dropped only"). A
    word two printed forms both give, "AB-C" and "A-BC", is left as it stands, and so is a
    word inside a longer one or a hyphened one."""
    found: dict[str, set[str]] = {}
    for text in texts:
        for match in _HYPHENED_FORM.finditer(text):
            found.setdefault(match.group().replace("-", ""), set()).add(match.group())
    forms = {bare: form for bare, printed in found.items()
             if (form := _the_one(printed)) and len(form.split("-", 1)[0]) >= _FORM_LETTERS}
    if not forms:
        return list(texts)
    alone = re.compile(_ALONE.format("|".join(map(re.escape, sorted(forms, key=len,
                                                                    reverse=True)))))
    return [alone.sub(lambda match: forms[match.group(1)], text) for text in texts]


def _the_one(printed: set[str]) -> str | None:
    """The one form of `printed`, the hyphened forms of a word; None where there are two."""
    return next(iter(printed)) if len(printed) == 1 else None


#: The fewest capitals and digits a short form's first part holds, "GPS" or "IL": a part of
#: one letter, "T-cell", is a word's.
_FORM_LETTERS = 2
#: A word standing alone, `{}` the words: not inside a longer word or a hyphened one.
_ALONE = r"(?<![\w-])({})(?![\w-])"


def _stage(paper: Path, tree=None, paragraphs: bool = False) -> _Staged:
    """What the manuscript folder holds for `paper`, by path, and where each file came from,
    a PDF's lines rebuilt into paragraphs where `paragraphs` (`_staged_pdf`). Raises
    ValueError with what to say where it cannot be staged."""
    from manuscript_guard.audit import read_text
    from manuscript_guard.contracts._schema import ContractError
    from manuscript_guard.text.latex.encodings import CODECS, as_utf8

    suffix = paper.suffix.lower()
    if suffix == ".pdf":
        return _staged_pdf(paper, paragraphs)
    if suffix == ".docx":
        from manuscript_guard import from_word
        from manuscript_guard.build.document import BuildError, pandoc

        # Asked here, so that the note is audit's: through `convert` it said "init needs it"
        # (round 1 of #463). Not where pandoc is run otherwise than from PATH, as the
        # in-browser page runs pandoc.wasm (`from_word.runner`).
        if from_word.runner is None:
            try:
                pandoc()
            except BuildError as exc:
                raise ValueError(f"{exc}; audit needs it to convert {paper.name} to the text "
                                 "G6 and G14 read") from None  # fmt: skip
        try:
            converted = from_word.convert(paper)
        except ContractError as exc:
            raise ValueError(str(exc)) from None
        from manuscript_guard.auditing.paragraphs import of_markdown

        # Placed in the text as converted, whose lines the text read keeps one for one.
        places = of_markdown(converted.text)
        return _Staged({"main.md": blanked(converted.text, converted.unheaded_lines)},
                       {"main.md": paper}, converted=True, said=places.said,
                       places=places)  # fmt: skip
    if suffix != ".tex":
        return _Staged({"main.md": read_text(paper)}, {"main.md": paper})
    if tree is None:
        raise ValueError(f"{paper.name}: its tree was not read")
    entry = paper.relative_to(tree.folder).as_posix()
    files, back = {}, {}
    for path, source in tree.files:
        name = path.relative_to(tree.folder).as_posix()
        if name == "main.tex" and name != entry:
            raise ValueError(f"{paper.name} inputs a file named main.tex, the name its own "
                             "copy is given here")  # fmt: skip
        name = "main.tex" if name == entry else name
        files[name], back[name] = source.text, path
    codec = CODECS.get(getattr(tree, "encoding", None) or "")
    for path in sorted([*tree.folder.rglob("*.sty"), *tree.folder.rglob("*.cls")]):
        name = path.relative_to(tree.folder).as_posix()
        try:
            # In the encoding the tree was read in, its declarations UTF-8's, as the files
            # of the tree are (`auditing.latex._gathered`).
            files[name] = as_utf8(read_text(path, codec)) if codec else read_text(path)
        except (OSError, ValueError):
            continue
        back[name] = path
    return _Staged(files, back)


def blanked(text: str, spans: tuple[tuple[int, int], ...]) -> str:
    """`text` with its lines in `spans`, 0-based `[start, end)`, left empty: a reference list
    a field or a style marks and that no heading was made over in the converted text, as
    text follows it before the next heading (`from_word.Converted.unheaded_lines`). G6 and
    G14 then read neither the list nor, as under a heading, the text after it as the list:
    the list ends where the field or the style ends (Basile, 2026-12-14, "exact end"). Every
    line keeps its number, so that a finding's place is the converted text's."""
    lines = text.split("\n")
    for start, end in spans:
        lines[start:end] = [""] * (end - start)
    return "\n".join(lines)


def audit_project(
    root: Path, staged: _Staged, english: str | None, known: tuple[str, ...] = ()
) -> Project:
    """A project at `root` whose manuscript is what `staged` holds, its English and the
    words its readers know (`--known`) declared as paper.yaml would declare them."""
    manuscript = root / "manuscript"
    for name, text in staged.files.items():
        target = manuscript / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\n")
    paper: dict = {"english_variant": ENGLISH[english]} if english else {}
    if known:
        paper["language"] = {"known_abbreviations": list(known),
                             "accepted_spellings": list(known),
                             "code_names_kept": list(known)}  # fmt: skip
    return Project(root=root, paper=paper, authors=None)


@texts_once()
def run_gates(
    paper: Path,
    tree=None,
    *,
    english: str | None = None,
    residue: bool = False,
    known: tuple[str, ...] = (),
    corrected: bool = False,
    paragraphs: bool = False,
) -> GateRun:
    """G6 and G14 on `paper`, its LaTeX tree given where it is one; and, `corrected`, G14's
    corrections of a .docx for the copy `--tracked` writes, which are worked out only where
    that copy is asked for (Basile, 2026-11-12: "only when asked"). With `paragraphs`, a
    PDF's lines are rebuilt into paragraphs where they can be (`_staged_pdf`), as `audit`
    reads one; `compare` reads its lines as before (the author, 2026-11-26, answer 4)."""
    from manuscript_guard.gates.language import check_language
    from manuscript_guard.gates.writing import check_writing

    try:
        staged = _stage(paper, tree, paragraphs)
    except ValueError as exc:
        return GateRun(paper, note=say("G6 and G14 were not run on {file}: {why}",
                                       file=paper.name, why=str(exc)))  # fmt: skip
    with tempfile.TemporaryDirectory(prefix="mg-audit-") as folder:
        root = Path(folder).resolve()
        # G6 reads the copy with each superscript citation bracketed, G14 the text as set.
        project = audit_project(root, replace(staged, files={**staged.files, **staged.cited}),
                                english, known)  # fmt: skip
        put_back = _putting_back(root / "manuscript", staged.back, staged.lines, staged.said,
                                 word=staged.converted)  # fmt: skip
        try:
            writing = check_writing(project, submission=residue, zero_width=False)
            if staged.cited:
                project = audit_project(root, staged, english, known)
            language = check_language(project, running=staged.running, pdf=staged.from_pdf,
                                      displays=staged.displays)  # fmt: skip
            from manuscript_guard.auditing.statements import notes_of

            statements = notes_of(project)
        except Exception as exc:  # noqa: BLE001 - a gate that raised is said, not hidden
            from manuscript_guard.diagnostics import crashes

            crashes.record(exc, kind=crashes.GATE, name="G6 and G14")
            return GateRun(paper, note=say(
                "G6 and G14 could not run on {file}: {error}: {why}", file=paper.name,
                error=type(exc).__name__, why=str(exc)))  # fmt: skip
        from manuscript_guard.auditing import code_names, undefined
        from manuscript_guard.auditing.measured import PDF, measured
        from manuscript_guard.findings import Report

        # The short forms used and not defined in one question (`auditing.undefined`), made
        # again from the warnings G14's question on them holds, and the names from the code
        # in one finding (`auditing.code_names`), from G14's warnings in the order it gave
        # them, its reading order, then sorted.
        said = code_names.one_finding(
            undefined.one_finding([put_back(f) for f in undefined.unasked(language.findings)]))
        # Only a .docx is copied with its corrections in Track Changes, and only where asked.
        corrections = _corrections(project) if corrected and staged.converted else []
        # Each at the severity the audit gives its code where that was measured on real
        # papers (`auditing.measured`), for text read from a PDF where it was measured on
        # that, before they are sorted by it.
        read_from = PDF if staged.from_pdf else None
        writing = Report(tuple(measured(f, read_from=read_from) for f in writing.findings))
        displays = _displays(paper, tree, staged, project, put_back, read_from)
        return GateRun(
            paper,
            writing=[put_back(f) for f in writing.sorted().findings],
            language=list(Report(tuple(measured(f, read_from=read_from)
                                       for f in said)).sorted().findings),
            converted=staged.converted,
            # A PDF's rebuilt lines place the findings G6 and G14 gave on them.
            places=staged.placer if staged.placer is not None else staged.places,
            corrections=corrections,
            read=staged.read,
            displays=displays,
            statements=[put_back(f) for f in statements],
        )


def _displays(paper: Path, tree, staged: _Staged, project: Project, put_back, read_from):
    """The paper's tables and figures (`auditing.displays`), at its own places, each finding
    at the severity the audit gives its code where that was measured; None where reading them
    raised, which is recorded as a crash and leaves G6's and G14's findings as they are."""
    from manuscript_guard.auditing import displays
    from manuscript_guard.auditing.measured import measured
    from manuscript_guard.diagnostics import crashes

    if staged.from_pdf and staged.placer is None:
        return displays.unread_pdf(paper)
    try:
        read = (displays.of_latex(project) if tree is not None
                else displays.of_files(staged.files, project.path("manuscript")))  # fmt: skip
    except Exception as exc:  # noqa: BLE001 - the findings on the words stand without it
        if crashes.debugging():
            raise
        crashes.record(exc, kind=crashes.GATE, name="G2 on the tables and figures")
        return None
    read = read.mapped(put_back)
    return replace(read, findings=tuple(measured(f, read_from=read_from) for f in read.findings))


def _corrections(project: Project) -> list[Tracked]:
    """G14's corrections of the converted .docx, as the document prints them; none where
    reading them raised, which is recorded as a crash and leaves G14's findings as they are,
    each a comment of the copy."""
    from manuscript_guard.diagnostics import crashes
    from manuscript_guard.gates.language import language_edits

    try:
        return as_tracked(language_edits(project))
    except Exception as exc:  # noqa: BLE001 - the findings stand without their corrections
        if crashes.debugging():
            raise
        crashes.record(exc, kind=crashes.GATE, name="G14's corrections")
        return []


#: What Markdown writes that a Word document does not print: emphasis, a raised or lowered
#: piece, a link's or a span's brackets, a code span, an HTML tag, a table's cell marks,
#: maths, and a backslash that escapes nothing, which ends a line. A correction holding one
#: is not written, and its finding stays a comment; the words around one are cut at it.
_UNPRINTED = frozenset("*_^~[]{}`<>|$\\")
#: What pandoc's Markdown writer, its `smart` extension on, prints for a character of the
#: document's own: two hyphens for an en dash, three for an em dash, three dots for an
#: ellipsis. Hyphens and dots of the document's own it writes escaped, "1\--2" (pandoc
#: 3.9, 2026-11-12).
_SMART = (("---", "—"), ("--", "–"), ("...", "…"))
#: A quotation mark or an apostrophe pandoc writes straight, which the document has curly,
#: opening or closing, or straight where it writes it escaped: the words around a
#: correction may hold one, which then stands for any of them, and its own words not.
_STRAIGHT = frozenset("'\"")
#: What opens a line as a heading or an item of a list, which the document prints as
#: neither.
_LINE_MARK = re.compile(r"(?:#{1,6}|[-+]|\d{1,9}[.)])[ \t]+")
#: Why a correction is left out that changes nothing the document prints, "1--2" made an
#: en dash, which pandoc's two hyphens already are: no change to place, and none the audit
#: counts as not placed.
NOTHING_PRINTED = "it changes nothing the document prints"
#: A note's definition in the converted text, "[^1]: ..." and the lines indented under it,
#: where no change is written: its words may stand in the body too (round 2 of #666).
_NOTE = re.compile(r"^\[\^[^\]\n]+\]:.*(?:\n(?:[ \t]*\n)*(?: {4}|\t).*)*", re.MULTILINE)
_IN_A_NOTE = "it is in a note, where nothing is written"
#: How many characters of its paragraph each side of a correction find it in the document.
_AROUND = 40


def as_tracked(edits: list) -> list[Tracked]:
    """G14's edits of the converted text of a .docx (`main.md`) as the document prints
    them: each correction's words, and the words of its paragraph either side of it, cut
    at a word and at a mark the document does not print, with pandoc's escapes taken off
    and its dashes and dots put back. One the document cannot be given exactly is kept
    with why (`left_out`), so that its finding stays a comment."""
    from manuscript_guard.corrections import corrections

    texts = {edit.passage.path: edit.passage.text for edit in edits}
    out = []
    made = corrections(edits)
    for one in made:
        if one.path.name != "main.md":
            continue
        text = texts[one.path]
        start, end = one.offset, one.offset + len(one.old)
        old, new = _printed(one.old, exact=True), _printed(one.new, exact=True)
        why = _why_left_out(one.old, one.new, old, new) or next(
            (_IN_A_NOTE for note in _NOTE.finditer(text) if note.start() <= start < note.end()), "")
        if why:
            out.append(Tracked(one.codes, one.old, one.new, line=one.line, left_out=why))
            continue
        before, after = _around(text, start, end)
        out.append(Tracked(one.codes, old, new, before, after, one.line))
    return out + _refused(edits)


def _refused(edits: list) -> list[Tracked]:
    """Each edit of `main.md` that `corrections` refuses, as it refuses two that change the
    same words differently, "haemoglobin" respelt inside "HbA1c (glycated haemoglobin)"
    written out: a place of its finding with no change written, kept with why so that the
    finding stays a comment (round 1 of #666). Grouped as `corrections` groups them."""
    from manuscript_guard.corrections import _agreed, _order, _overlapping

    by_passage: dict[tuple, list] = {}
    for edit in edits:
        if edit.passage.path.name == "main.md":
            by_passage.setdefault((edit.passage.path, edit.passage.text), []).append(edit)
    out = []
    for found in by_passage.values():
        unique = {(e.start, e.end, e.new, e.code, e.within): e for e in found}
        for group in _overlapping(sorted(unique.values(), key=_order)):
            kept = {id(edit) for edit in _agreed(group)}
            for edit in group:
                if id(edit) in kept:
                    continue
                start, end = edit.within
                out.append(Tracked((edit.code,), edit.passage.text[start:end], "",
                                   line=edit.passage.line_of(start),
                                   left_out="another reading changes the same words "
                                   "otherwise"))  # fmt: skip
    return out


def _why_left_out(old: str, new: str, printed_old: str | None, printed_new: str | None) -> str:
    """Why a correction cannot be written as the document prints it, or ""."""
    if "\n" in old or "\n" in new:
        return "it runs over a line of the converted text"
    if printed_old is None or printed_new is None:
        if any(kind == "straight" for words in (old, new) for *_, kind in _pieces(words)):
            return "its words hold a quotation mark the converted text writes straight"
        return "its words hold a mark the document does not print"
    if not printed_old or printed_old == printed_new:
        return NOTHING_PRINTED
    return ""


def _around(text: str, start: int, end: int) -> tuple[str, str]:
    """The words of the line `text[start:end]` stands on, either side of it, as the
    document prints them: at most `_AROUND` characters, cut at a word where the line runs
    on and at the mark nearest it that the document does not print, and without what opens
    the line as a heading or an item of a list."""
    opened = text.rfind("\n", 0, start) + 1
    marked = _LINE_MARK.match(text, opened)
    if marked is not None and marked.end() <= start:
        opened = marked.end()
    closed = text.find("\n", end)
    closed = len(text) if closed < 0 else closed
    before = text[max(opened, start - _AROUND) : start]
    if start - _AROUND > opened:
        space = re.search(r"\s", before)
        before = before[space.end() :] if space else ""
    after = text[end : min(closed, end + _AROUND)]
    if end + _AROUND < closed:
        space = max(after.rfind(" "), after.rfind("\t"))
        after = after[:space] if space >= 0 else ""
    return (_printed(_cut(before, last=True), exact=False) or "",
            _printed(_cut(after, last=False), exact=False) or "")  # fmt: skip


def _pieces(words: str):
    """Each character the document prints for `words` of the converted text, with where it
    starts there and what it is: "text", "unprinted" (`_UNPRINTED`), or "straight"
    (`_STRAIGHT`). An escape is the mark it escapes, and pandoc's dashes and dots
    (`_SMART`) the one character each stands for."""
    at = 0
    while at < len(words):
        if _ESCAPED.match(words, at):
            yield at, words[at + 1], "text"
            at += 2
            continue
        smart = next((pair for pair in _SMART if words.startswith(pair[0], at)), None)
        if smart is not None:
            yield at, smart[1], "text"
            at += len(smart[0])
            continue
        char = words[at]
        yield at, char, ("unprinted" if char in _UNPRINTED
                         else "straight" if char in _STRAIGHT else "text")  # fmt: skip
        at += 1


def _cut(words: str, *, last: bool) -> str:
    """`words` cut at the mark the document does not print nearest the correction: the
    words after the last one where they stand before it (`last`), else before the first."""
    marks = [at for at, _char, kind in _pieces(words) if kind == "unprinted"]
    if not marks:
        return words
    return words[marks[-1] + 1 :] if last else words[: marks[0]]


def _printed(words: str, *, exact: bool) -> str | None:
    """`words` of the converted text as the document prints them, a line's break a space;
    None where they hold a mark the document does not print, or, `exact`, a quotation mark
    written straight, which may stand for either curly one."""
    out = []
    for _at, char, kind in _pieces(words):
        if kind == "unprinted" or (exact and kind == "straight"):
            return None
        out.append(char)
    return re.sub(r"[ \t\r\n]+", " ", "".join(out))


#: A mark of ASCII punctuation pandoc writes with a backslash in front, "p\<0.05", so that
#: Markdown does not read it as its own: the Word document has none.
_ESCAPED = re.compile(r"\\([!-/:-@\[-`{-~])")
#: A word quoted in Markdown's emphasis, "'*p*'", which the Word document prints in italics
#: or in bold.
_QUOTED_BOLD = re.compile(r"'\*\*([^*'\n]+)\*\*'")
_QUOTED_ITALIC = re.compile(r"'\*([^*'\n]+)\*'")
#: The name of the G6 rule a phrasing finding opens with, "importance-tail: ", which means
#: nothing to a reader of the report (the author's audit, 2026-11-10).
_RULE_NAME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*: ")


def as_in_word(text: str) -> str:
    """Text a gate quotes from a .docx's converted Markdown, as the document prints it: its
    escapes taken off, a word quoted in emphasis said to be in italics or in bold."""
    text = _QUOTED_BOLD.sub(r"'\1' in bold", text)
    text = _QUOTED_ITALIC.sub(r"'\1' in italics", text)
    return _ESCAPED.sub(r"\1", text)


def _putting_back(manuscript: Path, back: dict[str, Path], lines: tuple[int, ...] = (),
                  said: Callable[[int | None], str] | None = None, *, word: bool = False,
                  ) -> Callable[[Finding], Finding]:  # fmt: skip
    """Each finding at the paper's path; in a PDF at the line of its text, with no column,
    which is the staged Markdown's (`_staged_pdf`). The places its message and its hint
    name, the paper's too (`_relocated`). A phrasing finding's message without the rule's
    name; and in a .docx converted (`word`), what it quotes as the document prints it
    (`as_in_word`)."""
    relocated = _relocated(back, lines, said)
    shown = as_in_word if word else (lambda text: text)

    def in_the_audit(text: str) -> str:
        # Said in the audit's own settings (`for_an_audit`), then as Word prints it.
        return shown(for_an_audit(relocated(text)))

    def of_a_phrasing(text: str) -> str:
        return in_the_audit(_RULE_NAME.sub("", text, count=1))

    def put_back(finding: Finding) -> Finding:
        # With its pattern, the audit's where it says its own settings, and where what is left
        # to change is in its values alone (`said.reworded`). A
        # phrasing's is its rule's own text once the rule's name is off, which has no value.
        change = of_a_phrasing if finding.code == "ai-phrasing" else in_the_audit
        finding = replace(finding, message=reworded(said_for_an_audit(finding.message), change),
                          hint=finding.hint and reworded(said_for_an_audit(finding.hint),
                                                         in_the_audit),
                          context=finding.context and shown(finding.context))  # fmt: skip
        if finding.path is None:
            return finding
        try:
            name = Path(finding.path).resolve().relative_to(manuscript).as_posix()
        except ValueError:
            # paper.yaml, which the paper has none of.
            return replace(finding, path=None)
        if lines and name == "main.md":
            line = finding.line
            at = lines[line - 1] if line is not None and 0 < line <= len(lines) else None
            return replace(finding, path=back.get(name), line=at, col=None)
        return replace(finding, path=back.get(name))

    return put_back


def _relocated(
    back: dict[str, Path], lines: tuple[int, ...] = (),
    said: Callable[[int | None], str] | None = None,
) -> Callable[[str], str]:  # fmt: skip
    """What puts a place in the staged project back in the paper. A gate names a manuscript
    file by its path from the project's root, "manuscript/main.md:476", and the staged
    `main.md` or `main.tex` is the paper under another name: it is named by the paper's
    name, a file of its LaTeX tree by its path in the tree, a line of a PDF's staged
    Markdown as the page and the line of its text, "page 3, line 12", and a line of a
    .docx's converted text as its section and paragraph, "Methods, paragraph 3" (`said` with
    no `lines`). Those two are places in the very paper whose finding names them, which the
    report names over it, so its name is not said again at each (the author's audit,
    2026-11-11: "defined later at Pharmaquest_manuscript_untracked.docx, Conclusions,
    paragraph 26")."""
    if not back:
        return lambda text: text
    names = "|".join(re.escape(name) for name in sorted(back, key=len, reverse=True))
    # Standing alone: after a space, a bracket or a quotation mark, or at the start.
    place = re.compile(rf"(?<![^\s(\[\"'`])manuscript/({names})(?::(\d+))?(?![\w/]|\.\w)")

    def shown(match: re.Match[str]) -> str:
        name, line = match[1], match[2]
        file = back[name].name if name in ("main.md", "main.tex") else name
        if line is None:
            return file
        if said is not None and name == "main.md":
            at = int(line)
            if not lines:
                return said(at)
            return said(lines[at - 1] if 0 < at <= len(lines) else None)
        return f"{file}:{line}"

    return lambda text: place.sub(shown, text)
