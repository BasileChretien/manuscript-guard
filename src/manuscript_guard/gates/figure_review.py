"""G10 — somebody has actually looked at the figure, recently, and said what they saw.

There is a class of error in figures that no parser reaches. A truncated y-axis that makes
a small difference look decisive. A legend naming a series the plot no longer contains. Two
panels drawn on different scales and presented side by side. A caption describing the
figure the author meant to make. Every number can trace back to the results and the picture
can still mislead.

So the reading is delegated to a model or a person, and this gate enforces the part that
*can* be checked mechanically: that a review exists, that it covered the required ground,
and that it applies to the figure as it stands rather than to some earlier version.

Every figure is asked for one: each file in `figures/`, one review for its exports in several
formats, and each figure file the manuscript places elsewhere, by `\\includegraphics` or as
an image (`placed_figures.py`), its review in the `<name>.review.yaml` beside it.

The honest limit, stated plainly because a gate whose limits are undocumented gets trusted
past them: **this verifies that a review happened, not that it was any good.** It is the
same bargain as `literature/attested.yaml`, where the toolkit records that a human vouched
for a value it could not fetch itself.
"""

from __future__ import annotations

from pathlib import Path

from manuscript_guard.contracts._schema import read_structured, validate
from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import FAIL, INFO, WARN, Finding, Report
from manuscript_guard.said import in_turn, say

GATE = "G10"
REVIEW_SUFFIX = ".review.yaml"

REVIEWABLE = {".svg", ".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".eps", ".webp"}

# One review per figure, not per file. A figure exported as both SVG and PNG is one
# picture, and asking for it to be read twice would make the gate feel like paperwork.
# The digest is taken from the first available representation in this order, preferring
# the one whose content is most stable across renders.
PREFERENCE = [".svg", ".pdf", ".eps", ".png", ".tif", ".tiff", ".jpg", ".jpeg", ".webp"]

REQUIRED_CHECKS = {
    "values-match-results": say("every number shown matches the results file"),
    "axes-labelled-and-scaled": say(
        "axes carry units, and any log or truncated scale is declared"),
    "caption-agrees": say(
        "the caption describes the figure that is actually drawn, and the figure draws the "
        "comparison the text headlines, against the same comparator"),
    "legend-and-marks-explained": say(
        "every mark, colour, line style and series is accounted for, and the legend states n, "
        "what the error bars are, any smoothing and what each significance marker means"),
    "no-unexplained-number": say(
        "nothing appears that is neither a result nor part of the scale"),
    "scale-not-misleading": say("the visual encoding does not overstate the finding"),
    "readable-and-accessible": say(
        "legible at print size, and not dependent on colour alone"),
}  # fmt: skip


def review_path(figure: Path) -> Path:
    return figure.with_name(f"{figure.stem}{REVIEW_SUFFIX}")


def choose(paths: list[Path]) -> list[Path]:
    """One file per figure, chosen by PREFERENCE, so exports of one picture share a review."""
    by_figure: dict[tuple[Path, str], list[Path]] = {}
    for path in sorted(paths):
        by_figure.setdefault((path.parent, path.stem), []).append(path)
    order = {suffix: rank for rank, suffix in enumerate(PREFERENCE)}
    return sorted(min(found, key=lambda p: order.get(p.suffix.lower(), len(PREFERENCE)))
                  for found in by_figure.values())  # fmt: skip


def _representatives(figures_dir: Path) -> list[Path]:
    """One file per figure in `figures_dir`, chosen by PREFERENCE."""
    return choose([path for path in figures_dir.rglob("*")
                   if path.is_file() and path.suffix.lower() in REVIEWABLE])  # fmt: skip


def under(path: Path, folder: Path) -> bool:
    """Whether `path` is in `folder` or a folder of it, both resolved."""
    try:
        return path.resolve().is_relative_to(folder.resolve())
    except (OSError, RuntimeError, ValueError):
        return False


def reviewable(project: Project) -> list[tuple[Path, str]]:
    """Each figure G10 asks a review of, one file of it, with the name a finding gives it:
    every figure in `figures/`, by its file's name, and every figure file the manuscript
    places outside it (`placed_figures.py`), by its path from the project's root."""
    from manuscript_guard.gates.placed_figures import placed_files

    figures_dir = project.path("figures")
    found = [(path, path.name) for path in _representatives(figures_dir)] if (
        figures_dir.is_dir()) else []  # fmt: skip
    found += [(placed.path, placed.name) for placed in placed_files(project)
              if not under(placed.path, figures_dir)]  # fmt: skip
    return found


def _current(recorded: str, figure: Path, content_digest) -> bool:
    """Whether a review's digest is the figure's as it stands: the digest `content_digest`
    takes now, or the one it took before a PDF's dates and `/ID` were left out of it, its
    bytes whole, which a review recorded then holds (Drug_Japan D18). A figure re-rendered
    since has only the first."""
    return recorded == content_digest(figure) or recorded == content_digest(figure, legacy=True)


def check_figure_reviews(project: Project, content_digest) -> Report:
    """`content_digest` is injected so the gate and the renderer cannot drift apart."""
    figures = reviewable(project)
    if not figures and not project.path("figures").exists():
        return Report(counts={"figures_reviewed": 0})

    report = Report()
    reviewed = 0
    outstanding = 0
    # The manuscript as built, read once and only where a reply answers a finding.
    manuscript = _Built()

    for figure, name in figures:
        path = review_path(figure)
        if not path.exists():
            outstanding += 1
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="figure-unreviewed",
                    message=say("nobody has read {name}", name=name),
                    path=figure,
                    hint=say(
                        "review the rendered figure and record it in {file}; "
                        "the figure-review skill does this",
                        file=path.name,
                    ),
                )
            )
            continue

        document = read_structured(path)
        schema_report = validate(document, "figure_review", path, gate=GATE)
        report = report.merge(schema_report)
        if not schema_report.ok or not isinstance(document, dict):
            outstanding += 1
            continue

        if not _current(document["content_sha256"], figure, content_digest):
            outstanding += 1
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="figure-review-stale",
                    message=say("{name} has changed since it was reviewed", name=name),
                    path=path,
                    context=f"reviewed {document['reviewed_on']} by {document['reviewed_by']}",
                    hint="read the current figure and record a fresh review",
                )
            )
            continue

        performed = {check["id"]: check for check in document["checks"]}
        missing = sorted(set(REQUIRED_CHECKS) - set(performed))
        if missing:
            outstanding += 1
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="figure-review-incomplete",
                    message=say(
                        "{name}: {count} required check(s) not performed",
                        name=name,
                        count=len(missing),
                    ),
                    path=path,
                    context=", ".join(missing),
                    hint=in_turn([say("{check}: {does}", check=m, does=REQUIRED_CHECKS[m])
                                  for m in missing[:3]]),  # fmt: skip
                )
            )
            continue

        for check_id, check in sorted(performed.items()):
            if check.get("ok") or check_id not in REQUIRED_CHECKS:
                continue
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="figure-review-check-failed",
                    message=say("{name}: {check_id} did not pass", name=name, check_id=check_id),
                    path=path,
                    context=check.get("note", ""),
                )
            )

        answers, reply_report = _answers(figure, document.get("findings", []))
        report = report.merge(reply_report)
        for finding in document.get("findings", []):
            answer = answers.get(_said(finding["message"]))
            report = report.with_findings(
                _review_finding(name, path, finding, answer, lambda: manuscript.read(project)))

        if document["verdict"] == "concerns":
            outstanding += 1
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="figure-review-concerns",
                    message=say("the review of {name} raised concerns", name=name),
                    path=path,
                    hint="fix the figure and re-review, or record why the concern is acceptable",
                )
            )
        else:
            reviewed += 1

    return report.with_counts(figures_reviewed=reviewed, figures_outstanding=outstanding)


# ------------------------------------------------------------- the author's reply to a review

#: Beside a signed review, `<name>.reply.yaml`: the author's answers to its findings, each
#: quoting where the manuscript meets it. The review is never edited to say so: it is the
#: reviewer's record (Drug_Japan D22).
REPLY_SUFFIX = ".reply.yaml"


def reply_path(figure: Path) -> Path:
    return figure.with_name(f"{figure.stem}{REPLY_SUFFIX}")


def _said(message: str) -> str:
    """A finding's message as an answer names it: its words, however its lines are wrapped."""
    return " ".join(message.split())


def _answers(figure: Path, findings: list[dict]) -> tuple[dict[str, dict], Report]:
    """The reply's answers beside `figure`'s review, by the finding each names, and what is
    said of the reply: where it does not fit its schema, and each answer to a finding the
    review does not hold, as after a fresh review, whose findings are answered afresh."""
    path = reply_path(figure)
    document = read_structured(path)
    if document is None:
        return {}, Report()
    report = validate(document, "figure_review_reply", path, gate=GATE)
    if not report.ok or not isinstance(document, dict):
        return {}, report
    held = {_said(finding["message"]) for finding in findings}
    answers: dict[str, dict] = {}
    for entry in document["answers"]:
        said = _said(entry["finding"])
        if said in held:
            answers.setdefault(said, entry)
            continue
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="figure-review-reply-unmatched",
                severity=WARN,
                message=say(
                    "{file} answers a finding the review of {name} does not hold",
                    file=path.name,
                    name=figure.name,
                ),
                path=path,
                context=said[:140],
                subject=said,
                hint="copy the finding's `message` from the review as it stands now; a fresh "
                "review's findings are answered afresh",
            )
        )
    return answers, report


class _Built:
    """The manuscript as the build prints it, its bindings filled in, as a response to the
    journal's reviewers is looked for in it (`revision.rendered_manuscript`): read once, and
    only where a reply answers a finding. None where it cannot be read."""

    def __init__(self) -> None:
        self._read: tuple | None = None

    def read(self, project: Project) -> tuple:
        if self._read is None:
            from manuscript_guard.anchoring import read_of
            from manuscript_guard.contracts import ContractError
            from manuscript_guard.gates.revision import displays, rendered_manuscript

            try:
                shown = displays(project)
                self._read = (read_of([rendered_manuscript(project, shown)]), shown)
            except (ContractError, OSError):
                self._read = (None, {})
        return self._read


def answered(quote: str, manuscript, shown: dict[str, str]) -> bool:
    """Whether an answer's quote is where the manuscript meets the finding: its bindings
    filled in as the build prints them, it holds `anchoring.QUOTE_WORDS` words or more, and
    they stand in the manuscript as built, as words of their own, folded as a panel's quote
    is (`anchoring.stands`): a caption or a sentence, copied as it is printed or as it is
    written, however its lines are wrapped. A word or two is found in any paper."""
    from manuscript_guard.anchoring import QUOTE_WORDS, stands, words
    from manuscript_guard.text.placeholders import substitute

    wanted = substitute(quote, shown)
    return words(wanted) >= QUOTE_WORDS and stands(wanted, manuscript)


#: How many of a quote's first words a finding shows.
_SHOWN_WORDS = 8


def _first_words(quote: str) -> str:
    said = quote.split()
    return " ".join(said[:_SHOWN_WORDS]) + (" ..." if len(said) > _SHOWN_WORDS else "")


def _review_finding(name: str, path: Path, finding: dict, answer: dict | None, built) -> Finding:
    """A finding of the review, at the severity it was recorded with; a warning the reply
    answers with a quote the manuscript reads, a note, which says so. A failure stays one:
    the reviewer said the figure is wrong, and only a fresh review says it is not. An answer
    whose quote the manuscript does not read leaves the finding as it was, and says that."""
    severity = {"fail": FAIL, "warn": WARN, "info": INFO}[finding["severity"]]
    said = say("{name}: {message}", name=name, message=finding["message"])
    message = said
    hint = None
    if answer is not None:
        quote = str(answer["quote"])
        reply = path.name.removesuffix(REVIEW_SUFFIX) + REPLY_SUFFIX
        manuscript, shown = built()
        if severity == FAIL:
            message = say(
                "{said}; {reply} answers it, and a failure is cleared by a fresh review",
                said=said,
                reply=reply,
            )  # fmt: skip
            hint = "fix the figure or the text, and record a fresh review"
        elif manuscript is not None and answered(quote, manuscript, shown):
            severity = INFO
            message = say(
                "{said}; answered in {reply}: the manuscript reads {words}",
                said=said,
                reply=reply,
                words=repr(_first_words(quote)),
            )  # fmt: skip
        else:
            message = say(
                "{said}; the answer in {reply} quotes {words}, which the manuscript does not read",
                said=said,
                reply=reply,
                words=repr(_first_words(quote)),
            )  # fmt: skip
            hint = ("copy the caption or the sentence as the paper prints it, its bindings as "
                    "written or the values the build prints, four words or more; where the "
                    "manuscript does not meet the finding yet, change it first")  # fmt: skip
    return Finding(gate=GATE, code="figure-review-finding", severity=severity, message=message,
                   path=path, context=finding.get("where"), hint=hint)  # fmt: skip
