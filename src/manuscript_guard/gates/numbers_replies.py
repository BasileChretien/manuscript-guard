"""G2 of the replies to the reviewers.

A reply quotes numbers too, and a typed one goes stale as one in the manuscript does: each
is a binding or a convention, read in the response file's replies. `numbers.py` has the gate
that calls these (`check_numbers`).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING

from manuscript_guard.classify import UNCLASSIFIED, Classifier
from manuscript_guard.contracts._schema import ContractError, read_structured
from manuscript_guard.contracts.project import Project
from manuscript_guard.contracts.values import Value
from manuscript_guard.findings import Finding, Report, cut
from manuscript_guard.gates.numbers_said import GATE, _hint_for, unresolved
from manuscript_guard.keys import placed, statistic
from manuscript_guard.said import say
from manuscript_guard.text.masking import mask
from manuscript_guard.text.placeholders import parse
from manuscript_guard.text.tokens import Atom, find_atoms

if TYPE_CHECKING:
    from manuscript_guard.gates.revision import PointRead, RoundRead


def _replies(
    project: Project,
    classifier: Classifier,
    namespace: dict[str, Value],
    refused: Mapping[str, str] = MappingProxyType({}),
) -> Report:
    """Numbers the authors typed into their replies to the reviewers.

    The point-by-point response prints each point's `response` and `rebutted` word for word,
    and it goes to the journal with the paper. "The adjusted OR is now 2.31 (95% CI 1.40 to
    3.80)" typed there went out unchecked, the core rule with a hole in a document we send.
    So the authors' own words in each round are read as prose is, and bound the same way:
    `{{results.<key>}}` and `{{lit.<key>}}` are filled in when the letter is written. The
    reviewer's `comment` is the reviewer's, and is not read.
    """
    from manuscript_guard.gates.revision import rounds

    report = Report()
    for number, path in rounds(project):
        try:
            document = read_structured(path)
        except ContractError:
            continue  # G13 reports a round it cannot read, in a sentence of its own
        report = report.merge(
            _round_replies(project, document, number, path, classifier, namespace, refused)
        )
    return report


def _round_replies(
    project: Project,
    document: object,
    number: int,
    path: Path,
    classifier: Classifier,
    namespace: dict[str, Value],
    refused: Mapping[str, str],
) -> Report:
    """The numbers typed into the replies of one round."""
    report = Report()
    for where, text in replies(document, number):
        report = report.merge(reply_numbers(text, path, where, classifier, namespace, refused))
        report = report.merge(_reply_refs(project, text, path, where))
    return report


def reply_reader(project: Project) -> Callable[[RoundRead, PointRead], Report]:
    """`_replies` for one point at a time, as `respond` reads a round: what `check` finds of
    the numbers in that point's words."""
    from manuscript_guard.contracts import load_namespace

    namespace, _results, literature, _report = load_namespace(project)
    classifier = Classifier.load(project.extra_conventions, project.extra_terms)

    def read(one: RoundRead, point: PointRead) -> Report:
        alone = {"reviewers": [{"id": point.reviewer, "points": [point.point]}]}
        return _round_replies(
            project, alone, one.number, one.path, classifier, namespace, literature.refused
        )

    return read


def _reply_refs(project: Project, text: str, path: Path, where: str) -> Report:
    """A reply's `{{ref....}}` and `{{num....}}` that print no number: one that names nothing
    placed, and one the count cannot number, as G2 refuses each in the manuscript (F19 of the
    Known-gaps triage: either passed in a reply, and the letter printed it as typed)."""
    refs = [one for one in parse(text)[0] if one.is_ref]
    if not refs:
        return Report()
    from manuscript_guard.crossref import Refused
    from manuscript_guard.gates.pointers import display_numbers

    numbers = display_numbers(project)
    report = Report()
    for ref in refs:
        display = numbers.display(ref)
        if isinstance(display, Refused):
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code=display.code,
                    message=say("{where}: {why}", where=where, why=display.why),
                    path=path,
                    hint=display.hint,
                    subject=ref.ref, at=ref.start, sentence=placed(text, ref.start),
                )
            )
    return report


def replies(document: object, number: int) -> list[tuple[str, str]]:
    """Each piece of a round the authors wrote, with where it stands, read as written."""
    found = []
    reviewers = document.get("reviewers") if isinstance(document, dict) else None
    for reviewer in reviewers if isinstance(reviewers, list) else []:
        points = reviewer.get("points") if isinstance(reviewer, dict) else None
        for point in points if isinstance(points, list) else []:
            if not isinstance(point, dict):
                continue
            where = f"round {number}, {reviewer.get('id')} point {point.get('id')}"
            for field in ("response", "rebutted"):
                text = point.get(field)
                if isinstance(text, str) and text.strip():
                    found.append((f"{where}, `{field}`", text))
            # A changed entry's note is printed in the letter too (round 1 of #266).
            changed = point.get("changed")
            for at, entry in enumerate(changed if isinstance(changed, list) else []):
                note = entry.get("note") if isinstance(entry, dict) else None
                if isinstance(note, str) and note.strip():
                    found.append((f"{where}, `changed[{at}].note`", note))
    return found


#: The section a reply is read in: no Methods, so a threshold typed there is a result, as in
#: the Results, and not the alpha the Methods chose (round 1 of #266).
REPLY_SECTION = ("Response to reviewers",)


#: A place in the letter, the paper or the review a reply names by number: "line 120",
#: "lines 120-125", "lines 120 and 125", "Reviewer 2", "comment 1.3", "page 4". Not a result,
#: and no binding could give it. A comma alone does not run on from a place: "As Reviewer 1
#: asked, 312 controls were added" types a count (round 2 of #266). Nor does a blank line.
_REPLY_PLACE = re.compile(
    r"(?i)\b(?:lines?|ll?\.|pages?|pp?\.|paragraphs?|para\.|reviewers?|referees?|comments?"
    r"|points?|queries|query|questions?|remarks?|issues?)[^\S\n]*(?:\n[^\S\n]*)?#?[^\S\n]*"
    r"(?:\d+(?:\.\d+)*[^\S\n]*(?:[-\u2013\u2014]|,?[^\S\n]*(?:and|&)|to|through)[^\S\n]*)*\Z"
)


def reply_numbers(
    text: str,
    path: Path,
    where: str,
    classifier: Classifier,
    namespace: dict[str, Value],
    refused: Mapping[str, str] = MappingProxyType({}),
) -> Report:
    """One reply's numbers and bindings, as a paragraph of its own section is read.

    A number that names a place in the letter, the paper or the review is not a result: the
    manuscript's line numbers, a reviewer's, a comment's, a page's. A typed result is
    `reply-unbound-number`, which fails at submission, as the rest of the letter's checks
    do: an author mid-revision writes the reply before the analysis is run again.
    """
    report = _values_said(text, path, where, namespace, refused)
    for atom in find_atoms(text, mask(text)):
        if classifier.classify(atom, REPLY_SECTION).kind != UNCLASSIFIED or a_place(text, atom):
            continue
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="reply-unbound-number",
                message=say(
                    "{where}: {text} is not bound to any source", where=where, text=repr(atom.text)
                ),
                path=path,
                context=cut(atom.line_text.strip(), 160),
                hint=say("{bind} The letter fills a binding in as the paper does.",
                         bind=_hint_for(atom)),  # fmt: skip
                subject=statistic(atom.text), at=atom.start, sentence=placed(text, atom.start),
            )
        )
    return report


def a_place(text: str, atom: Atom) -> bool:
    """Whether a number of a letter names a place in it, in the paper or in the review."""
    return _REPLY_PLACE.search(text, 0, atom.start) is not None


def bindings_said(
    project: Project, text: str, path: Path, where: str, namespace: dict[str, Value],
    refused: Mapping[str, str],
) -> Report:  # fmt: skip
    """What G2 says of the bindings of a text that is sent with the paper and is no part of it."""
    return _values_said(text, path, where, namespace, refused).merge(
        _reply_refs(project, text, path, where)
    )


def _values_said(
    text: str, path: Path, where: str, namespace: dict[str, Value], refused: Mapping[str, str]
) -> Report:
    """Each binding of the text that would be printed as it is typed."""
    report = Report()
    placeholders, malformed = parse(text)
    for raw, offset, _line in malformed:
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="malformed-placeholder",
                message=say(
                    "{where}: {raw} is not a valid binding and will be printed literally",
                    where=where,
                    raw=raw,
                ),
                path=path,
                hint="the form is {{results.key}} or {{lit.key}}",
                subject=raw, at=offset, sentence=placed(text, offset),
            )
        )
    for placeholder in placeholders:
        if placeholder.is_value and placeholder.ref not in namespace:
            said, hint = unresolved(placeholder.raw, placeholder.ref, namespace, refused)
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="unresolved-binding",
                    message=say("{where}: {said}", where=where, said=said),
                    path=path,
                    hint=hint,
                    subject=placeholder.ref, at=placeholder.start,
                    sentence=placed(text, placeholder.start),
                )
            )
    return report
