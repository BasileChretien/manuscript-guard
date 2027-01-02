"""G13 — the response to the reviewers says what actually happened.

Every other gate checks the manuscript. This one checks the letter that goes with it.

A point-by-point response is a document made almost entirely of claims: "we have revised the
Methods", "the analysis has been rerun", "Table 2 now reports the counts". Each is a
statement about the paper that nobody verifies — not the journal, which cannot see the
diff, and not the authors, who wrote it from memory at the end of a long revision. The
commonest failure is not dishonesty. It is a response written before the change, and the
change then made differently, or not at all.

So a revision round records the manuscript as the journal received it, a digest of each file
and a copy, and each response names what changed because of it. A claim that a file was
revised is checked against whether that file prints anything else than it did: a blank line,
a comment or a digest edited by hand is no revision (`text/layout.py`, `sent_copy.py`). A
claim that a results key changed is checked against whether the key exists. A point with
neither a change nor a recorded rebuttal is unanswered.

Severity follows the same rule as the internal panel: an author mid-revision must be able to
build a document to read, so ordinary work warns. Resubmitting with an unanswered point, or
with a claimed revision that did not happen, fails.

A response that says the text "now reads" something names it in `changed`, as a `text` entry
with the `quote`, and the section where it stands if the response names one. The quote is
looked for in the manuscript as it renders now, and in the copy of the manuscript as the
journal received it, which `respond --open` writes beside the round: in the first, or the
response quotes text the paper does not hold; not in the second, or nothing changed. And it is
the whole of a sentence, a title, a heading or a table cell: three words of a new sentence are
new too, and say nothing of what the sentence says (`gates/whole.py`).

And the letter is a document that goes to the journal, so what the authors wrote in it is
read as such: G6's artefacts, the tool's own words and codes, a binding left unfilled, a
place in the source files, the marker the `reviewer-response` skill leaves where the author
still has to write, and the template's own text.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from manuscript_guard.contracts._schema import (
    ContractError,
    Unreadable,
    read_structured,
    read_text,
    validate,
)
from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import FAIL, WARN, Finding, Report, cut, merge_all
from manuscript_guard.gates.as_sent import NEW, OLD, UNSURE, Newness
from manuscript_guard.gates.review import file_digests
from manuscript_guard.gates.sent_files import Unsure, held_to_files, settled
from manuscript_guard.gates.whole import laid, left_out
from manuscript_guard.other_computers import other_computer
from manuscript_guard.roundtrip import _INLINE_HTML
from manuscript_guard.said import Said, say
from manuscript_guard.sent_copy import (
    MISSING,
    RECORD,
    differences,
    file_as_sent,
    file_texts,
    folder_of,
    opened_from,
    quoted_from,
)
from manuscript_guard.text.once import texts_once

GATE = "G13"
REVISION_DIR = "revision"
#: Where `respond --open` writes the manuscript as the journal received it, rendered.
SUBMITTED_DIR = "submitted"
#: What `respond --open` keeps there of a LaTeX manuscript: its documents as LaTeX prints
#: them, values in, one Markdown file (step 8).
PRINTED_COPY = "printed.md"
#: What the `reviewer-response` skill writes where the author still has to supply something.
MARKER = re.compile(r"\[AUTHOR:[^\]\n]*\]")
#: The text `respond --open` puts in a new round for the reviewer's words.
TEMPLATE_COMMENT = "Quote the reviewer here, in their words."
#: What a response may claim it changed beside the text and the results, as a finding names it.
_ARTEFACTS = {"figure": say("figure"), "analysis": say("analysis")}


def rounds(project: Project) -> list[tuple[int, Path]]:
    root = project.root / REVISION_DIR
    if not root.exists():
        return []
    found = []
    for path in sorted(root.glob("round-*.yaml")):
        try:
            found.append((int(path.stem.split("-", 1)[1]), path))
        except (IndexError, ValueError):
            continue
    return sorted(found)


@dataclass(frozen=True)
class PointRead:
    """One point of a round, with what is found of it: of its answer, of each change it claims
    in the order of `changed`, and of the words the authors wrote in it."""

    reviewer: str
    point: dict
    answer: Report
    claims: tuple[Report, ...]
    written: Report
    #: Whether it is answered, and by a claim or a reason that holds.
    answered: bool
    #: For each change it claims, what an author has to say of it, or None.
    unsure: tuple[Unsure | None, ...] = ()

    @property
    def report(self) -> Report:
        return merge_all([self.answer, *self.claims, self.written])


@dataclass(frozen=True)
class RoundRead:
    """One round, with what is found of it and of no point: of the shape of its note, and of
    the copy it keeps. `document` is None where the note is not of that shape, or cannot be read
    (`read_rounds`), and no point of it is then read. `note` is then the note, where it is one and
    the copy beside it cannot be read."""

    number: int
    path: Path
    document: dict | None
    report: Report
    points: tuple[PointRead, ...] = ()
    note: dict | None = None


def signables(project: Project) -> list[Any]:
    """What `manuscript-guard sign` may sign of the rounds: each sentence a claim says is new
    and the file the journal received leaves in doubt."""
    seen: dict = {}
    read_rounds(project, FAIL, seen)
    return list({one.id: one for one in seen.get("signables", ())}.values())


@texts_once()
def read_rounds(
    project: Project, severity: str, seen: dict | None = None, *, each: bool = False
) -> list[RoundRead]:
    """Each round of the project, read, its findings at `severity`. One whose note or copy cannot
    be read stops the reading, as it stops the gate; with `each` it is a round of which nothing
    is read, with the finding `check` gives for it, and the others are read."""
    current = file_digests(project)
    # What `_anchor_unchanged` reads the manuscript for, read once for every point.
    seen = {} if seen is None else seen
    read = _read_or_said if each else _read_round
    return [read(project, number, path, severity, current, seen)
            for number, path in rounds(project)]  # fmt: skip


def _read_or_said(
    project: Project, number: int, path: Path, severity: str, current: dict, seen: dict
) -> RoundRead:
    """One round, or that a file of its own cannot be read. A file of the paper's is no fault of
    the round, and one the system does not give, as while another program holds it, may be read
    the next time: these are raised."""
    from manuscript_guard.running import guarded

    note = None
    try:
        note = read_structured(path)
    except ContractError as exc:
        why = exc
    else:
        try:
            return _read_round(project, number, path, severity, current, seen)
        except Unreadable as exc:
            if not exc.path.is_relative_to(folder_of(project, number)):
                raise
            why = exc
    if isinstance(why.__cause__, OSError):
        raise why

    def stopped() -> Report:
        raise why

    return RoundRead(number, path, None, guarded(GATE, stopped), note=note)


def _read_round(
    project: Project, number: int, path: Path, severity: str, current: dict, seen: dict
) -> RoundRead:
    document = read_structured(path)
    report = validate(document, "revision", path, gate=GATE)
    if not report.ok or not isinstance(document, dict):
        return RoundRead(number, path, None, report)
    report = report.with_findings(
        *(_altered(project, number, where, why, severity, opened_from(document))
          for where, why in differences(project, number, path, document))
    )  # fmt: skip
    points = []
    for reviewer in document["reviewers"]:
        for point in reviewer["points"]:
            answer, claims, answered, unsure = _check_point(
                project, number, reviewer["id"], point, document, current, severity, seen
            )
            written = _reply(project, path, number, reviewer["id"], point, severity, seen)
            points.append(
                PointRead(reviewer["id"], point, answer, claims, written, answered, unsure)
            )
    return RoundRead(number, path, document, report, tuple(points))


def check_revision(project: Project, *, submission: bool = False) -> Report:
    """`submission` raises every warning here to a failure."""
    if not rounds(project):
        # No revision round is the ordinary state of a paper that has not been submitted.
        # Saying nothing is right; inventing a finding would teach an author to ignore G13.
        return Report(counts={"revision_rounds": 0})
    read = read_rounds(project, FAIL if submission else WARN)
    points = [point for one in read for point in one.points]
    found = [part for one in read for part in (one.report, *(p.report for p in one.points))]
    return merge_all(found).with_counts(
        revision_rounds=len(read),
        revision_points=len(points),
        revision_points_answered=sum(point.answered for point in points),
    )


#: The way back for a round whose copy is lost, edited, or of text already revised.
_GIVE_IT = say(
    "`manuscript-guard respond --sent <folder>` takes the version that was sent from the "
    "project as it was then, such as a checkout of that commit"
)


def _altered(
    project: Project, number: int, path: Path, why: str, severity: str, files: list[dict]
) -> Finding:
    """The note of round `number` and its copy no longer agree on what the journal received."""
    shown = path.relative_to(project.root).as_posix()
    if why == RECORD:
        message = say(
            "round {round}: what the round records of the manuscript as submitted was changed "
            "after it was written",
            round=number,
        )
    elif why == MISSING:
        message = say(
            "round {round}: {file}, the copy kept of what the journal received, is missing",
            round=number,
            file=shown,
        )
    else:
        message = say(
            "round {round}: {file}, the copy kept of what the journal received, was changed "
            "after it was kept",
            round=number,
            file=shown,
        )
    return Finding(
        gate=GATE,
        code="submitted-copy-altered",
        severity=severity,
        message=message,
        path=path,
        hint=say(
            "every claimed change is checked against it. Put the note of the round and its folder "
            "back as they were, from version control",
        ) if files else say(
            "every claimed change is checked against it. Put the file back as it was, from "
            "version control, or give it again: {how}",
            how=_GIVE_IT,
        ),
    )


def _point(number: int, reviewer: str, point: dict) -> Said:
    """The point a finding is about, as each of them names it."""
    return say(
        "round {round}, {reviewer} point {point}",
        round=number,
        reviewer=reviewer,
        point=point["id"],
    )


def _check_point(
    project: Project,
    number: int,
    reviewer: str,
    point: dict,
    document: dict,
    current: dict,
    severity: str,
    seen: dict,
) -> tuple[Report, tuple[Report, ...], bool, tuple[Unsure | None, ...]]:
    """What is found of a point's answer, what is found of each change it claims, whether it is
    answered, and what an author has to say of each change."""
    where = _point(number, reviewer, point)
    response = str(point.get("response", "")).strip()
    rebutted = str(point.get("rebutted", "")).strip()
    changed = point.get("changed") or []
    paragraphs = document.get("submitted_paragraphs") or {}

    if not response:
        return Report((
            Finding(
                gate=GATE,
                code="point-unanswered",
                severity=severity,
                message=say("{point} has no response", point=where),
                context=cut(str(point["comment"]), 140),
                hint="every point gets an answer; a reasoned disagreement is one, and "
                "belongs in `rebutted`",
            ),
        )), (), False, ()  # fmt: skip

    if not changed and not rebutted:
        return Report((
            Finding(
                gate=GATE,
                code="response-claims-nothing",
                severity=severity,
                message=say(
                    "{point} answers without naming a change or a reason for none", point=where
                ),
                context=cut(response, 140),
                hint="list what changed in `changed`, or say in `rebutted` why nothing "
                "did; a response that does neither cannot be checked against the paper",
            ),
        )), (), False, ()  # fmt: skip

    report, ok = Report(), True
    anchor = point.get("where")
    claims_manuscript = any(entry["kind"] == "manuscript" for entry in changed)
    if anchor and paragraphs and anchor not in paragraphs and claims_manuscript:
        # Only a round written by hand, or by an older version, has one: nothing now records
        # an anchor the round's own baseline does not hold. Skipped, it passed unchecked.
        ok = False
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="anchor-unrecorded",
                severity=severity,
                message=say(
                    "{point}: the paragraph this point was attached to ({paragraph}) is not among "
                    "the paragraphs the round recorded as submitted, so whether it changed cannot "
                    "be checked",
                    point=where,
                    paragraph=anchor,
                ),
                context=cut(response, 140),
                hint="read that paragraph against the reviewer's comment yourself. Then delete "
                "`where` from the point: the claimed change is checked against the whole file",
            )
        )
    anchored = _anchor_unchanged(project, point, paragraphs, changed, seen)
    if anchored:
        ok = False
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="claimed-change-missed-the-point",
                severity=severity,
                message=say("{point}: {why}", point=where, why=anchored),
                context=cut(response, 140),
                hint="the reviewer commented on a particular paragraph. Revising elsewhere "
                "in the same file may well be the right answer - say so in `rebutted` "
                "rather than letting the response imply the paragraph was addressed",
            )
        )

    claims, unsure = [], []
    for entry in changed:
        found, holds, doubt = _check_claim(
            project, number, where, entry, response, document, current, severity, seen
        )
        claims.append(found)
        unsure.append(doubt)
        ok = ok and holds
    return report, tuple(claims), ok, tuple(unsure)


def _check_claim(
    project: Project,
    number: int,
    where: Said,
    entry: dict,
    response: str,
    document: dict,
    current: dict,
    severity: str,
    seen: dict,
) -> tuple[Report, bool, Unsure | None]:
    """What is found of one change a point claims, whether the claim holds, and what an author
    has to say of it."""
    if entry["kind"] == "text":
        return _quoted(Report(), project, number, where, entry, severity, seen, document)
    if entry["kind"] == "manuscript" and (files := opened_from(document)):
        return Report((_of_a_file(where, entry["name"], files, response),)), True, None
    if entry["kind"] == "manuscript":
        problem, checked = _unrevised(project, number, entry["name"], document, current, seen)
        if not checked:
            return Report((_unchecked(where, number, entry["name"], response),)), True, None
        hint = say(
            "the response tells a journal this changed. Make the change, or say in "
            "`rebutted` that it was not made and why. A table or a figure that changed is "
            "named by its own kind, `results` or `figure`. Where the round was opened after "
            "revising began, its copy is of the revised text: {how}",
            how=_GIVE_IT,
        )
    else:
        problem = _unverified(project, entry)
        hint = say(
            "the response tells a journal this changed. Make the change, or say in "
            "`rebutted` that it was not made and why"
        )
    if problem is None:
        return Report(), True, None
    return Report((
        Finding(
            gate=GATE,
            code="claimed-change-did-not-happen",
            severity=severity,
            message=say("{point}: {why}", point=where, why=problem),
            context=cut(response, 140),
            hint=hint,
        ),
    )), False, None  # fmt: skip


def _of_a_file(where: Said, name: str, files: list[dict], response: str) -> Finding:
    """A claim that a file of the manuscript changed, in a round opened from the document the
    journal received, which does not say which file its words were in. It does not block, as
    in a round with no copy: that a sentence was taken out can be claimed in no other way."""
    return Finding(
        gate=GATE,
        code="claimed-change-unchecked",
        severity=WARN,
        message=say(
            "{point}: whether {file} was revised, as the response says, cannot be told: the round "
            "was opened from {sent}, which does not say which file its words came from",
            point=where,
            file=name,
            sent=", ".join(one["file"] for one in files),
        ),
        context=cut(response, 140),
        hint="where the revision is new words, claim them: `kind: text`, with the new sentence "
        "as its `quote`",
    )


def _anchor_unchanged(
    project: Project, point: dict, paragraphs: dict, changed: list, seen: dict
) -> Said | None:
    """Whether the paragraph the reviewer actually commented on is still as it was.

    A response claiming a manuscript revision is satisfied by *any* difference in the file,
    and a paper's Methods is one file. When the point came from a comment attached to a
    paragraph, the tighter question is available and worth asking: the reviewer objected to
    that paragraph, and it is unchanged.

    The paragraph is found by its text, not by its identifier. The identifier is
    positional: a paragraph added above it during the revision, or a release that numbers
    paragraphs by other rules, pointed it at a neighbour, whose text differed, and a
    paragraph nobody touched passed as revised. The round keeps a hash of the text the
    reviewer read. If the manuscript still holds that text anywhere, it was not revised,
    wherever it now sits. Of two identical paragraphs, one revised, the other still reads as
    the unrevised one: a false alarm, which is the direction to be wrong in.
    """
    where = point.get("where")
    if not where or not paragraphs or where not in paragraphs:
        return None
    if not any(entry["kind"] == "manuscript" for entry in changed):
        return None

    if "passages" not in seen:
        seen["passages"] = _passages(project)
    if paragraphs[where] in seen["passages"]:
        return say(
            "the paragraph this point was attached to ({paragraph}) is unchanged, though the "
            "response says the manuscript was revised",
            paragraph=where,
        )
    return None


#: A line that ends one run of a paragraph's lines and starts another wherever it stands: a
#: code fence or div marker, or a line that is a whole HTML tag - one pandoc reads as a block.
#: A `<span>` or `<br>` alone on a line is inside the paragraph, and taken for a boundary it
#: left the old text standing as one half of a revised paragraph.
_MARKER = re.compile(
    rf"^[ ]{{0,3}}(?::::|```|~~~)"
    rf"|^[ \t]*</?(?!(?:{_INLINE_HTML})(?![\w-]))[A-Za-z][^>]*>[ \t]*$",
    re.IGNORECASE,
)
#: A heading, which pandoc reads only where a paragraph could start: first in a block, or
#: straight after a marker. Anywhere else a `#` line is part of the paragraph.
_ATX = re.compile(r"^[ ]{0,3}#{1,6}(?:[ \t]|$)")
_UNDERLINE = re.compile(r"^[ ]{0,3}(?:=+|-+)[ \t]*$")
#: A line that is a whole HTML comment prints nothing, so a paragraph reads as if it were not
#: there, wherever it stands.
_COMMENT_LINE = re.compile(r"^[ \t]*<!--.*-->[ \t]*$")


def _passages(project: Project, *, supplementary: bool | None = None) -> set[str]:
    """The hash of every stretch of the manuscript that could be a paragraph a reviewer read, or of
    the paper alone or its supplement alone with `supplementary`.

    Each block between blank lines, and each run of a block's lines between the headings and
    markers inside it, with any line that is a whole HTML comment left out. The tagged
    paragraphs alone missed one the revision had written a heading straight above, put a div
    or a comment round, or run on under its heading by dropping a blank line: still in the
    manuscript, printed the same, and passed as revised.
    """
    import hashlib

    from manuscript_guard.build.assemble import strip_front_matter
    from manuscript_guard.gates.numbers import is_supplementary, source_files

    found: set[str] = set()
    root = project.path("manuscript")

    def keep(lines: list[str]) -> None:
        text = "\n".join(lines).strip()
        if text:
            found.add(hashlib.sha256(text.encode("utf-8")).hexdigest())

    for path in source_files(root):
        if supplementary not in (None, is_supplementary(root, path)):
            continue
        text, _title = strip_front_matter(read_text(path))
        for block in re.split(r"\n\s*\n", text):
            keep(block.split("\n"))
            # A run starts where a heading could: the block's first line, or straight after a
            # marker or another heading.
            run: list[str] = []
            for line in block.split("\n"):
                if _COMMENT_LINE.match(line):
                    continue
                if _MARKER.match(line) or (not run and _ATX.match(line)):
                    keep(run)
                    run = []
                elif len(run) == 1 and _UNDERLINE.match(line):
                    run = []  # a setext heading: its title and its underline
                else:
                    run.append(line)
            keep(run)
    return found


def displays(project: Project) -> dict[str, str]:
    """What each binding prints, as the build fills it in: each value, and each ref and num
    binding as the number its table or figure has (round 1 of #378: a quote of a sentence
    with a ref in it was looked for in text that still read `{{ref.`)."""
    from manuscript_guard.contracts import load_namespace
    from manuscript_guard.gates.pointers import display_numbers

    printed = {ref: value.display for ref, value in load_namespace(project)[0].items()}
    return printed | display_numbers(project).bindings()


def rendered_manuscript(
    project: Project, rendered: dict[str, str] | None = None, *, main_text_only: bool = False
) -> str:
    """The manuscript's files, joined in order, with every binding filled in: the text a
    quote of it is looked for in, and what `respond --open` keeps as submitted. A LaTeX
    manuscript is its main text's document and then its supplement's, each as Markdown would
    print it (`text/latex/printed.py`), its headings `#` lines and its escapes the
    characters they stand for (step 8). `main_text_only` leaves the supplement out."""
    from manuscript_guard.gates.numbers import source_files
    from manuscript_guard.text.placeholders import substitute
    from manuscript_guard.text.reader import LATEX, manuscript_format

    rendered = displays(project) if rendered is None else rendered
    folder = project.path("manuscript")
    if manuscript_format(folder) == LATEX:
        from manuscript_guard.text.latex.printed import printed_document

        texts = [printed_document(folder, supplementary=part, quoting=True, items=True)
                 for part in ((False,) if main_text_only else (False, True))]  # fmt: skip
    else:
        texts = [read_text(path) for path in source_files(folder, main_text_only=main_text_only)]
    return "\n\n".join(substitute(text, rendered) for text in texts)


def as_quoted(text: str) -> str:
    """Text as a quote of it is compared: no comments, no `*` or backtick, and every run of
    space, line ends included, one space. A response quotes the sentence, not its Markdown."""
    return laid(text).text


#: What a cross-reference may print, which a quote copied from the PDF holds where the
#: paper's source has `\\ref`: a number, or a letter and a number ("1", "S2"), in brackets
#: where `\\eqref` prints them or the author typed them ("(3)"), a letter typed after it
#: ("1A"), with the name before it that `\\autoref` and `\\cref` print too ("Table 1").
#: Only such a name: another word before a number is the quote's own, and stays to be found.
_REF_NAMES = (
    r"[Tt]ables?|[Ff]igures?|[Ff]igs?\.|[Ss]ections?|[Ss]ecs?\.|[Ee]quations?|[Ee]qs?\.|"
    r"[Aa]ppendix|[Aa]ppendices|[Cc]hapters?|[Ll]istings?|[Aa]lgorithms?"
)
_REF_SHAPED = re.compile(
    rf"(?:(?<![\w.])(?P<name>{_REF_NAMES}) )?(?P<opened>\()?(?<![\w.])"
    rf"[A-Z]?\d+(?:[.:]\d+)*(?P<letter>[A-Za-z]?)(?![\w])(?P<closed>\))?"
)


def quoted_in(quote: str, text: str) -> bool:
    """Whether `text` holds `quote`, both as `as_quoted` gives them."""
    return next(places_of(quote, text), None) is not None


def places_of(quote: str, text: str) -> Iterator[tuple[int, int]]:
    """Each place `text` holds `quote`, its start and its end, both as `as_quoted` gives them.
    Where the text holds a cross-reference (`printed.POINTER`), a number in the quote, with
    the word before it, may stand for it, as the compiled paper printed it (round 1 of G13 in
    step 8)."""
    from manuscript_guard.text.latex.printed import POINTER

    at = text.find(quote)
    while at >= 0:
        yield at, at + len(quote)
        at = text.find(quote, at + 1) if quote else -1
    if POINTER not in text:
        return
    parts, at = [], 0
    for found in _REF_SHAPED.finditer(quote):
        parts += [re.escape(quote[at : found.start()]), _printed_as(found, POINTER)]
        at = found.end()
    parts.append(re.escape(quote[at:]))
    for found in re.finditer("".join(parts), text):
        yield found.span()


def _printed_as(found: re.Match[str], pointer: str) -> str:
    """What a number-shaped run of a quote may be in the text: itself, or a cross-reference
    with what the author typed round it, its name and brackets or not (round 2 of G13 in
    step 8: a bracket typed after `\\ref` was taken for the reference's own)."""
    opened, closed = found.group("opened") or "", found.group("closed") or ""
    cores = {pointer, pointer + found.group("letter")}
    shapes = {opened + core + closed for core in cores}
    if opened and closed:
        shapes |= cores  # `\\eqref` prints the brackets itself
    name = found.group("name")
    shapes |= {f"{name} {shape}" for shape in shapes} if name else set()
    options = [re.escape(found.group(0)), *(re.escape(shape) for shape in sorted(shapes))]
    return "(?:" + "|".join(options) + ")"


def _sections(text: str, section: str) -> Iterator[str]:
    """Each section of `text` whose title holds the words of `section`."""
    from manuscript_guard.text.sections import split_sections

    wanted = re.findall(r"\w+", section.casefold())
    for found in split_sections(text):
        words = re.findall(r"\w+", found.title.casefold())
        held = any(words[at : at + len(wanted)] == wanted for at in range(len(words)))
        if held:
            yield found.enclosed


def part_of(quote: str, texts: Iterable[str]) -> str | None:
    """The whole sentence, heading or cell that `quote`, as `as_quoted` gives it, is only a
    part of in `texts`; None where it stands whole in one of them (`gates/whole.py`)."""
    from manuscript_guard.text.latex.printed import POINTER

    wholes = []
    for text in texts:
        places = list(places_of(quote, as_quoted(text)))
        if places:
            whole = left_out(text, places)
            if whole is None:
                return None
            # A cross-reference's number, which only the compiled paper has.
            wholes.append(whole.replace(POINTER, "\N{HORIZONTAL ELLIPSIS}"))
    return wholes[0] if wholes else None


def _quoted(
    report: Report,
    project: Project,
    number: int,
    where: str,
    entry: dict,
    severity: str,
    seen: dict,
    document: dict,
) -> tuple[Report, bool, Unsure | None]:
    """A claim that the text now reads a quote: in the manuscript now, in the section the
    response names, not in what the journal received, and a whole sentence of it. Where the
    round was opened from the files the journal received, whether it is new is not always sure,
    and an author says so (`gates/sent_files.py`)."""
    from manuscript_guard.text.placeholders import substitute

    if "rendered" not in seen:
        seen["rendered"] = rendered_manuscript(project, _displays(project, seen))
    # A quote may hold a binding, as the sentence it quotes does: it is read filled in.
    filled = substitute(str(entry.get("quote", "")), _displays(project, seen))
    quote, now = as_quoted(filled), seen["rendered"]
    # Where the response says the sentence stands: in each section of that name, or anywhere.
    named = list(_sections(now, str(entry["section"]))) if entry.get("section") else [now]
    code = None
    if not quoted_in(quote, as_quoted(now)):
        code = "quoted-text-absent"
        message = say(
            "{point}: the response says the text now reads this, and the manuscript does not now "
            "read it",
            point=where,
        )
    elif not any(quoted_in(quote, as_quoted(text)) for text in named):
        code = "quoted-text-elsewhere"
        message = say(
            "{point}: the response says the text now reads this, and it is not in the {section}",
            point=where,
            section=entry["section"],
        )
    if code is not None:
        return (
            report.with_findings(
                Finding(
                    gate=GATE,
                    code=code,
                    severity=severity,
                    message=message,
                    context=cut(quote, 140),
                    hint="quote the sentence as the paper now prints it, or make the change",
                )
            ),
            False,
            None,
        )
    before = quoted_from(project, number, document)
    if before is None:
        return (
            report.with_findings(
                Finding(
                    gate=GATE,
                    code="quoted-text-unchecked",
                    severity=WARN,
                    message=say(
                        "{point}: whether the quoted text is new cannot be told: round {round} "
                        "has no copy of the manuscript as submitted",
                        point=where,
                        round=number,
                    ),
                    context=cut(quote, 140),
                    hint=_GIVE_IT,
                )
            ),
            True,
            None,
        )
    files = opened_from(document)
    if files:
        if "main" not in seen:
            main = rendered_manuscript(project, _displays(project, seen), main_text_only=True)
            seen["main"] = as_quoted(main)
        held = held_to_files(project, number, document, filled,
                             in_main=quoted_in(quote, seen["main"]))  # fmt: skip
    else:
        held = Newness(OLD if quoted_in(quote, as_quoted(before)) else NEW)
    if held.answer == OLD:
        return (
            report.with_findings(
                Finding(
                    gate=GATE,
                    code="quoted-text-not-new",
                    severity=severity,
                    message=say(
                        "{point}: the response offers this as a change, and the manuscript the "
                        "journal received already read it",
                        point=where,
                    ),
                    context=cut(quote, 140),
                    hint="make the change, or say in `rebutted` that the text already said "
                    "this, and where" if files else say(
                        "make the change, or say in `rebutted` that the text already said "
                        "this, and where. Where the round was opened after revising began, its "
                        "copy is of the revised text: {how}",
                        how=_GIVE_IT,
                    ),
                )
            ),
            False,
            None,
        )
    whole = part_of(quote, named)
    if whole is not None:
        return (
            report.with_findings(
                Finding(
                    gate=GATE,
                    code="quoted-text-in-part",
                    severity=severity,
                    message=say(
                        "{point}: the response quotes a part of what the text now reads, and "
                        "not the whole sentence, heading or table cell",
                        point=where,
                    ),
                    context=cut(quote, 140),
                    hint=say("quote the whole of it: {whole}", whole=repr(whole)),
                )
            ),
            False,
            None,
        )
    if held.answer == UNSURE:
        said, unsure, signable = settled(project, number, document, where, filled, held, severity)
        seen.setdefault("signables", []).append(signable)
        return report.with_findings(*said), unsure.signed is not None, unsure
    return report, True, None


#: What must never reach a journal in a letter: the tool's name, a gate with a finding code
#: of the tool's, and a place in the source files the journal never sees.
_TOOL_NAME = re.compile(r"\b(?:manuscript[-_]guard|mguard)\b", re.IGNORECASE)
#: A gate is said only with one of the tool's own finding codes after a colon, "G13:
#: point-unanswered": "G1 (well-differentiated)" is a tumour's grade and "G2/M" a phase of the
#: cell cycle.
def _gate_code() -> re.Pattern[str]:
    from manuscript_guard.policy import BINDS_AT

    codes = "|".join(sorted((re.escape(code) for code in BINDS_AT), key=len, reverse=True))
    return re.compile(rf"\bG(?:1[0-5]|[1-9])r?[ \t]*:[ \t]*(?:{codes})\b")


#: A source file's line, Markdown's or LaTeX's (step 8).
_SOURCE_PLACE = re.compile(
    r"\b[\w./-]+\.(?:md|tex)(?::\d+|,?[ \t]+lines?[ \t]+\d+)", re.IGNORECASE
)


def _reply(
    project: Project, path: Path, number: int, reviewer: str, point: dict, severity: str,
    seen: dict,
) -> Report:  # fmt: skip
    """What the authors wrote in this point, read as text that goes to the journal."""
    from manuscript_guard.gates.writing import load_rules
    from manuscript_guard.text.placeholders import parse

    where = _point(number, reviewer, point)
    report = Report()
    if str(point.get("comment", "")).strip() == TEMPLATE_COMMENT:
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="response-placeholder",
                severity=severity,
                message=say(
                    "{point} still holds the template's text where the reviewer's words go",
                    point=where,
                ),
                path=path,
                hint="quote the reviewer, in their words",
            )
        )
    rules = load_rules()
    # A changed entry's `note` is printed in the letter after the change, and read with the
    # reply (round 1 of #266: it went to the journal unread).
    written = [(field, str(point.get(field, "") or "")) for field in ("response", "rebutted")]
    written += [
        (f"changed[{at}].note", str(entry.get("note") or ""))
        for at, entry in enumerate(point.get("changed") or [])
        if isinstance(entry, dict)
    ]
    # What a claim quotes is printed too. The text it stands in is the manuscript's, whose own
    # gates read it, but for a binding the letter leaves as it is typed.
    quoted = [
        (f"changed[{at}].quote", str(entry.get("quote") or ""))
        for at, entry in enumerate(point.get("changed") or [])
        if isinstance(entry, dict)
    ]
    for field, text in written + quoted:

        def unfit(code: str, shown: str, why: str) -> Finding:
            return Finding(
                gate=GATE,
                code=code,
                severity=severity,
                message=say(
                    "{point}, `{field}`: {text} - {why}",
                    point=where,
                    field=field,  # noqa: B023 - made and called in this turn of the loop
                    text=repr(cut(shown, 60)),
                    why=why,
                ),
                path=path,
                context=cut(text, 140),  # noqa: B023
                hint="the letter goes to the journal as written; take it out or "
                "write what it stands for",
            )

        report = report.with_findings(
            *(unfit("response-leak", one.raw, say("a binding the letter prints as it is typed"))
              for one in parse(text)[0]
              if not (one.is_value or one.is_anchor) and one.ref not in _displays(project, seen))
        )  # fmt: skip
        if field.endswith(".quote"):
            continue
        unwritten = say("a place the author still has to write")
        report = report.with_findings(
            *(unfit("response-placeholder", m.group(0), unwritten) for m in MARKER.finditer(text))
        )
        for rule in rules.artefacts:
            # "Certainly, we have revised the Methods" opens many a reply to a reviewer: in a
            # letter the assistant's register is the authors' own.
            if rule["id"] == "assistant-voice":
                continue
            flags = re.MULTILINE | (re.IGNORECASE if rule.get("any_case_in_manuscript") else 0)
            report = report.with_findings(
                *(unfit("response-artefact", m.group(0), rule["why"])
                  for m in re.finditer(rule["pattern"], text, flags))
            )  # fmt: skip
        report = report.with_findings(
            *(unfit("response-leak", m.group(0), why)
              for pattern, why in (
                  (_TOOL_NAME, say("the name of the tool that checked it")),
                  (_gate_code(), say("a gate of the tool that checked it")),
                  (_SOURCE_PLACE, say("a place in the source files, which the journal never sees")),
              )
              for m in pattern.finditer(text))
        )  # fmt: skip
    return report


def _displays(project: Project, seen: dict) -> dict[str, str]:
    if "displays" not in seen:
        seen["displays"] = displays(project)
    return seen["displays"]


def _unchecked(where: Said, number: int, name: str, response: str) -> Finding:
    """A claim on a file the round holds no copy of. A warning at every stage: a paper whose
    round an older version opened stays submittable (decided 2026-12-26)."""
    return Finding(
        gate=GATE,
        code="claimed-change-unchecked",
        severity=WARN,
        message=say(
            "{point}: whether {file} was revised, as the response says, cannot be told: round "
            "{round} has no copy of it as submitted",
            point=where,
            file=name,
            round=number,
        ),
        context=cut(response, 140),
        hint=_GIVE_IT,
    )


def _unrevised(
    project: Project, number: int, name: str, document: dict, current: dict, seen: dict
) -> tuple[Said | None, bool]:
    """Why the claim that a manuscript file was revised is not true, None where it is; and
    whether that could be told, which it cannot where nothing says how the file was sent.

    The file as it prints now, its values in, is held to the copy the round keeps of it. Its
    bytes are not asked: a blank line changes them and nothing a reader sees, and a result
    computed again changes what is printed under bytes that stay (`text/layout.py`)."""
    from manuscript_guard.text.layout import prints_the_same
    from manuscript_guard.text.placeholders import substitute

    submitted = document.get("submitted_files") or {}
    if name not in current:
        return say("the response names {file}, which is not a manuscript file", file=name), True
    if submitted and name not in submitted:
        # Absent from a baseline that lists other files. `.get` returning None is never
        # equal to a digest, so falling through read as "verified" - a claimed revision of
        # any file the baseline happened not to list passed unconditionally, which is the
        # one thing this function exists to refuse.
        return say(
            "the response says {file} was revised, and the round's baseline does not record "
            "what it looked like when it was submitted, so nothing can confirm it",
            file=name,
        ), True
    if "files" not in seen:
        seen["files"] = file_texts(project, _displays(project, seen))
    before, now = file_as_sent(project, number, document, name), seen["files"].get(name)
    if before is None or now is None:
        if submitted.get(name) != current[name]:
            return None, False
        return say(
            "the response says {file} was revised, and it is byte-identical to what was "
            "submitted",
            file=name,
        ), True
    # A binding the copy has unfilled, as an older version left a table's number, is read
    # with today's value: that it is filled now is no revision.
    before = substitute(before, _displays(project, seen))
    if not prints_the_same(before, now, latex=name.endswith(".tex")):
        return None, True
    return say(
        "the response says {file} was revised, and it still reads as it did when it was "
        "submitted, blank lines, line ends and comments aside",
        file=name,
    ), True


def _unverified(project: Project, entry: dict) -> Said | None:
    """Why a claimed change to a result, a figure or a script cannot be confirmed, or None
    if it can."""
    kind, name = entry["kind"], entry["name"]

    if kind == "results":
        from manuscript_guard.contracts import load_results

        results, _report = load_results(project.path("results"))
        if name not in results.values and name not in results.tables:
            return say("the response names results key {key}, which nothing emits", key=name)
        return None

    # Contained, not merely joined. `Path / "C:/Windows/win.ini"` discards the left side
    # entirely, and `../paper.yaml` walks out of the directory - so "does this artefact
    # exist" was satisfiable by naming any file on the machine.
    named = _ARTEFACTS[kind]
    root = project.path("figures" if kind == "figure" else "analysis").resolve()
    try:
        # By its name first: resolving a file on another computer looks for it there.
        here = not other_computer(name, project.root)
        path = (root / name).resolve() if here else root
        inside = here and path.is_relative_to(root)
    except (OSError, ValueError):
        return say(
            "the response names {kind} {file}, which is not a usable path", kind=named, file=name
        )
    if not inside:
        return say(
            "the response names {kind} {file}, which is outside {folder}/",
            kind=named,
            file=name,
            folder=root.name,
        )
    if not path.exists():
        return say("the response names {kind} {file}, which does not exist", kind=named, file=name)
    return None
