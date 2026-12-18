"""What the Methods and the figures rest on, for a co-author's reading view, in the margin.

DESIGN.md, "A co-author reads the paper where its checks are", PR 3b (Basile's choices of
2026-12-18). Beside a Methods paragraph, each step of the code it points at: where its code is,
G9's word on the pair (read against the code and as it was, changed since, never read, or a step
no run recorded), whether its script changed since the run, and, where `code_links` is on, the
script at the commit the run recorded. The code itself is the Methods question's, not the
margin's. A paragraph that points at no step says so.

Beside a figure, its review record (G10): the verdict, who and when, whether the figure changed
since or was never reviewed, and each check with what the reviewer saw.

The Methods claims are G9's own (`gates/methods.anchored`), found where they stand as the
placing finds the Methods items (`placing._span_of`), so a claim's question and what it rests on
share its one mark.
"""

from __future__ import annotations

from pathlib import Path

from manuscript_guard.checking.placing import Rest

#: Whether a Methods text matches its step as read, changed since, was never read against it,
#: or points at a step no run recorded: the page draws the second and the last apart.
MATCHES, CHANGED, NEVER, MISSING = "matches", "changed", "never", "missing"
#: What a co-author reads of a step whose script is not what the run recorded.
RAN = {
    "missing": "its script is not in the project now",
    "stale": "its code has changed since the run read it from the commit it names",
    "changed": "its script has changed since the run that recorded the step",
    "unrecorded": ("the run recorded no digest of its script, so whether it is the code that ran "
                   "cannot be told"),  # fmt: skip
}
#: Why a code step, read from a commit and not run, has no link: its commit is named.
NAMED = "its code is named by its commit, above"
#: The states of a figure's review.
REVIEWED, REVIEW_STALE, UNREVIEWED, UNREADABLE = "reviewed", "changed", "unreviewed", "unreadable"


def methods(project, texts: dict[Path, str], results) -> list[Rest]:
    """Each Methods claim and paragraph that points at no step, where it stands in `texts`,
    with the steps it points at. None where G9 cannot read the Methods, which leaves the
    Methods items out of the page too."""
    from manuscript_guard.build.code_links import code_links
    from manuscript_guard.checking.methods import ran_of
    from manuscript_guard.checking.placing import _span_of
    from manuscript_guard.contracts._schema import ContractError
    from manuscript_guard.gates.methods import (
        _judged,
        _locked,
        _reconciled,
        analysis_digests,
        anchored,
        read_lock,
    )

    try:
        claims, open_ = anchored(project)
    except ContractError:
        return []
    if not claims and not open_:
        return []
    lock = read_lock(project)
    reconciled = bool(analysis_digests(project)) and _reconciled(lock)
    pairs = _judged(claims, results.steps, _locked(lock) if reconciled else None)
    ran = ran_of(project, results)
    links = code_links(project, results)
    fragments = {Path(fragment.path): fragment for fragment in results.fragments}
    steps: dict[object, list[dict]] = {}
    for pair in pairs:
        steps.setdefault(pair.claim, []).append(
            _step(pair, ran, reconciled, links, fragments))  # fmt: skip
    rests: list[Rest] = []
    for one, shown in [*((claim, steps.get(claim, [])) for claim in claims),
                       *((paragraph, []) for paragraph in open_)]:  # fmt: skip
        path = Path(one.path).resolve()
        span = _span_of(texts.get(path, ""), one.line, one.text)
        if span is not None:
            rests.append(Rest(path, *span, {"id": len(rests), "kind": "methods",
                                            "steps": shown}))  # fmt: skip
    return rests


def _step(pair, ran, reconciled: bool, links, fragments: dict) -> dict:
    """One step of a Methods text as the margin shows it: where its code is, G9's word on the
    pair, whether its script is what ran, and its link where `code_links` is on."""
    from manuscript_guard.checking.methods import _step_fact

    step = pair.found
    state, read = _read(pair, reconciled)
    out = {"name": pair.step, "where": _step_fact(step) if step is not None else "",
           "read": read, "state": state, "ran": _ran(step, ran), "link": "", "unlinked": "",
           "at": ""}  # fmt: skip
    if links is None or step is None:
        return out
    if step.named:
        return {**out, "unlinked": NAMED}
    fragment = fragments.get(Path(step.source))
    vcs = fragment.vcs if fragment is not None and isinstance(fragment.vcs, dict) else {}
    link = links.linker.link(step.script, fragment.generated_by_sha256 if fragment else None,
                             vcs.get("sha"))  # fmt: skip
    if isinstance(link, str):
        return {**out, "unlinked": link}
    return {**out, "link": link.url, "at": link.sha}


def _read(pair, reconciled: bool) -> tuple[str, str]:
    """G9's word on a step and the text pointing at it, as `gates.methods._judged` stands it."""
    on = f" on {pair.read_on}" if pair.read_on else ""
    if pair.standing == "unknown":
        return MISSING, "no run of the analysis recorded this step"
    if not reconciled:
        return NEVER, ("not yet read against its code: the Methods have never been reconciled "
                       "with the analysis")  # fmt: skip
    if pair.standing == "code":
        return CHANGED, f"its code has changed since the text was read against it{on}"
    if pair.standing == "claim":
        return CHANGED, f"the text has changed since it was read against the code{on}"
    if pair.standing == "read":
        return MATCHES, f"read against the code{on}; neither has changed since"
    return NEVER, "not yet read against its code"


def _ran(step, ran) -> str:
    """Whether a step's script is what the run recorded, where it is not (`checking.methods`)."""
    if step is None:
        return ""
    if step.script in ran.missing:
        return RAN["missing"]
    if step.named:
        return RAN["stale"] if step.name in ran.stale else ""
    if step.script in ran.changed:
        return RAN["changed"]
    return RAN["unrecorded"] if step.script in ran.unrecorded else ""


class Reviews:
    """The review record of each figure G10 asks a review of, by any file of it: one review
    serves the figure's exports in several formats (`gates.figure_review.choose`)."""

    def __init__(self, project) -> None:
        from manuscript_guard.gates.figure_review import reviewable

        self.project = project
        self.figures = {(path.resolve().parent, path.stem): (path, name)
                        for path, name in reviewable(project)}  # fmt: skip

    def of(self, path: Path | None) -> dict | None:
        """The record of the figure at `path`, or None where G10 asks no review of it."""
        found = self.figures.get((path.parent, path.stem)) if path is not None else None
        return None if found is None else _review(*found)


def _review(figure: Path, name: str) -> dict:
    """A figure's review as the margin shows it: its verdict, who and when, whether it is of the
    figure as it stands, and each check with what was seen."""
    from manuscript_guard.contracts._schema import read_structured, validate
    from manuscript_guard.gates.figure_review import REQUIRED_CHECKS, _current, review_path
    from manuscript_guard.gates.figures import content_digest

    out = {"kind": "figure", "figure": name, "state": UNREVIEWED,
           "found": "nobody has reviewed it", "verdict": "", "checks": []}  # fmt: skip
    path = review_path(figure)
    if not path.exists():
        return out
    try:
        document = read_structured(path)
        readable = validate(document, "figure_review", path, gate="G10").ok
    except (OSError, ValueError):
        readable = False
    if not readable or not isinstance(document, dict):
        return {**out, "state": UNREADABLE, "found": f"its review, {path.name}, cannot be read"}
    by = f"on {document['reviewed_on']} by {document['reviewed_by']}"
    current = _current(document["content_sha256"], figure, content_digest)
    checks = [{"id": check["id"], "says": REQUIRED_CHECKS.get(check["id"], ""),
               "ok": check["ok"], "note": check.get("note", "")}
              for check in document["checks"]]  # fmt: skip
    return {**out, "state": REVIEWED if current else REVIEW_STALE,
            "found": f"reviewed {by}" if current else f"changed since it was reviewed {by}",
            "verdict": str(document["verdict"]), "checks": checks}  # fmt: skip
