"""G7: every cited work is gathered for the checker, or its exception says why it cannot be.

A co-author is asked whether each cited work says what the sentence citing it says, and the
checker page shows the work's cited page. Basile, 2026-12-11: every reference document is
gathered, automatically where possible (`sync-sources`), by the author's hand where not, and
where the original cannot be had an exception is written (`literature/exceptions.yaml`). A work
left with neither is never left silently missing:

* `source-not-gathered`: cited works with neither a full copy stored, here or recorded and kept
  out of git, nor an exception that counts;
* `source-exception-unsigned`: an exception no person signs, or that a model's name, or a
  place held for a name ("TBD"), signs;
* `source-exception-stand-in-missing`: what an exception says stands in is not there: no
  abstract stored, no copy of the secondary work, or no file at the excerpt's name;

each a note while drafting, a warning at internal review and a failure at submission, when the
co-authors' pages go out and when the paper does (Basile, 2026-12-11). An exception that does
not count is no exception, so a work with one of the last two is not said again under the
first. And two notes and a warning on the file itself:

* `source-exception-stored`: a work with an exception has a full copy stored now, as
  `sync-sources` keeps looking for one at every run; the exception can go;
* `source-exception-uncited`: an exception for a work the manuscript does not cite, or one that
  needs none (`@software`, `@dataset`).

A copy counts as `checking/produce.holdings` counts it for the page: a full text under the
work's filed name, one a ledger entry names, or one the record lists, on this computer or
recorded and kept out of git. An abstract alone is a part of the work, and needs an exception
that says the abstract stands in.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from manuscript_guard.contracts.literature import Literature
from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import FAIL, INFO, WARN, Finding, Report
from manuscript_guard.literature.exceptions import (
    ABSTRACT,
    EXCERPT,
    FILE,
    SECONDARY,
    Excepted,
    inside_literature,
    needs_a_copy,
    read_exceptions,
)
from manuscript_guard.said import say

GATE = "G7"
#: Where `sync-sources` files an excerpt, for a hint.
EXCERPT_NAME = "sources/<key>.excerpt.pdf"


@dataclass(frozen=True)
class Gathered:
    """What is held of each cited work that needs a copy: the works stored (here or away), those
    excepted, and those with neither, each with what is held of it; and the exceptions that do
    not count, each with why."""

    cited: tuple[str, ...] = ()
    stored: tuple[str, ...] = ()
    excepted: dict[str, Excepted] = field(default_factory=dict)
    #: Each work with neither, and what is held of it (`produce.NOTHING_STORED`, ...).
    wanted: dict[str, str] = field(default_factory=dict)
    unsigned: dict[str, Excepted] = field(default_factory=dict)
    #: Each exception whose stand-in is not there, with why.
    no_stand_in: dict[str, str] = field(default_factory=dict)
    #: Exceptions of works stored now, and of works not cited or needing none.
    moot: tuple[str, ...] = ()
    uncited: tuple[str, ...] = ()
    #: Excerpts recorded by name that git ignores and this computer does not hold.
    away: frozenset[str] = frozenset()
    report: Report = field(default_factory=Report)

    @property
    def missing(self) -> dict[str, str]:
        """Every cited work with no copy and no exception that counts, with what is held of it."""
        found = dict(self.wanted)
        for key in (*self.unsigned, *self.no_stand_in):
            found.setdefault(key, "")
        return found


def cited_keys(project: Project) -> list[str]:
    """The keys the manuscript and the supplement cite, in order of first use."""
    from manuscript_guard.text.reader import citation_uses

    return list(dict.fromkeys(use.citekey for use in citation_uses(project)))


def gathered(project: Project, literature: Literature | None = None,
             keys: list[str] | None = None) -> Gathered:  # fmt: skip
    """What is held of each cited work, or of each of `keys`, and which exceptions count."""
    from manuscript_guard.checking.produce import KEPT_AWAY, _bib_records, holdings

    records = _bib_records(project)
    read = read_exceptions(project)
    held = holdings(project, literature)
    every = cited_keys(project) if keys is None else list(keys)
    known = [key for key in every if key in records and needs_a_copy(key, records.get(key))]
    stored: list[str] = []
    wanted: dict[str, str] = {}
    for key in known:
        found = held(key)
        if found is None or found[0] == KEPT_AWAY:
            stored.append(key)
        else:
            wanted[key] = found[0]
    away = _excerpts_away(project, [read.works[key] for key in wanted if key in read.works])
    excepted: dict[str, Excepted] = {}
    unsigned: dict[str, Excepted] = {}
    no_stand_in: dict[str, str] = {}
    for key in list(wanted):
        entry = read.works.get(key)
        if entry is None:
            continue
        state = wanted.pop(key)
        if not entry.signed:
            unsigned[key] = entry
            continue
        why = _stand_in_missing(project, entry, state, held, away)
        if why:
            no_stand_in[key] = why
            continue
        excepted[key] = entry
    moot = tuple(key for key in read.works if key in stored)
    # Not cited, or cited and needing no copy (`@software`, `@dataset`, the toolkit's own); a
    # cited work missing from references.bib is G7's citation check's to say (round 1 of
    # #1051), and is not here (round 2).
    uncited = tuple(key for key in read.works
                    if key not in every or not needs_a_copy(key, records.get(key)))
    return Gathered(tuple(known), tuple(stored), excepted, wanted, unsigned, no_stand_in, moot,
                    uncited, away, read.report)  # fmt: skip


def _excerpts_away(project: Project, entries: list[Excepted]) -> frozenset[str]:
    """The excerpts named that are not on this computer and that git ignores, as on a fresh clone
    of a project that keeps its copies out of git: there, as for a copy, not a fault."""
    from manuscript_guard.literature.away import ignored_by_git

    if project.sources_in_git:
        return frozenset()
    absent = {}
    for entry in entries:
        path = inside_literature(project, entry.file) if entry.instead == EXCERPT else None
        if path is None or path.exists():
            continue
        try:
            absent[path.relative_to(project.root.resolve()).as_posix()] = entry.file
        except ValueError:  # `paths:` can put the literature outside the project
            continue
    ignored = ignored_by_git(project, list(absent))
    return frozenset(absent[path] for path in ignored if path in absent)


def _stand_in_missing(project: Project, entry: Excepted, state: str, held, away) -> str:
    """Why what an exception says stands in is not there, "" where it is."""
    from manuscript_guard.checking.produce import KEPT_AWAY, ONLY_ABSTRACT

    if entry.instead == ABSTRACT and state != ONLY_ABSTRACT:
        return (f"it says the abstract of @{entry.key} stands in, and none is stored: "
                f"`manuscript-guard sync-sources` fetches it, as "
                f"literature/sources/{_filed(entry.key, '.abstract.txt')}")  # fmt: skip
    if entry.instead == SECONDARY:
        if entry.secondary == entry.key:
            return "it names the work itself as the secondary work that reports it"
        found = held(entry.secondary)
        if found is not None and found[0] != KEPT_AWAY:
            return (f"it says @{entry.secondary} stands in, and no full copy of @"
                    f"{entry.secondary} is stored: store it with `manuscript-guard "
                    "sync-sources`")  # fmt: skip
    if entry.instead == EXCERPT:
        path = inside_literature(project, entry.file)
        if path is None:
            return f"its file, {entry.file}, is outside literature/"
        if not path.is_file() and entry.file not in away:
            return (f"its file, literature/{entry.file}, is not there: save the author's copy "
                    f"of the cited words there")  # fmt: skip
    return ""


def _filed(key: str, suffix: str) -> str:
    from manuscript_guard.literature.sources import filed_name

    return filed_name(key, suffix)


def severity_at(stage: str | None) -> str:
    """A note while the paper is drafted, a warning at internal review, when the co-authors'
    pages go out, and a failure at submission (Basile, 2026-12-11)."""
    from manuscript_guard.policy import INTERNAL_REVIEW, SUBMISSION, stage_index

    if stage == SUBMISSION:
        return FAIL
    if stage is not None and stage_index(stage) >= stage_index(INTERNAL_REVIEW):
        return WARN
    return INFO


def check_gathered(project: Project, literature: Literature, stage: str | None) -> Report:
    found = gathered(project, literature)
    severity = severity_at(stage)
    bib = project.path("literature") / "references.bib"
    path = project.path("literature") / FILE
    report = found.report
    if found.wanted:
        listed = [f"@{key} ({state})" for key, state in found.wanted.items()]
        report = report.with_findings(Finding(
            gate=GATE, code="source-not-gathered", severity=severity, path=bib,
            message=say(
                "{count} cited work(s) have neither a stored copy nor an exception: {works}",
                count=len(found.wanted),
                works=listed,
            ),
            hint=say(
                "store each with `manuscript-guard sync-sources`: it takes Zotero's copy, the "
                "open copy and the PDF the DOI gives, and the literature-verify skill gets a "
                "paywalled one through your own browser; a book's cited pages, scanned, are "
                "saved as literature/sources/<key>.pdf. Where the document cannot be had, write "
                "why in literature/{file}, with what stands in for it, and sign it. The "
                "co-authors' checker pages are not written until each is one or the other",
                file=FILE,
            ),
        ))  # fmt: skip
    for key, entry in found.unsigned.items():
        report = report.with_findings(Finding(
            gate=GATE, code="source-exception-unsigned", severity=severity, path=path,
            subject=key, message=say(
                "@{citekey}: nobody has signed its exception: {name} cannot sign it" if entry.by
                else "@{citekey}: nobody has signed its exception: by is empty",
                citekey=key, name=repr(entry.by),
            ),
            hint="the person who says the document cannot be had confirms the entry and "
                 "writes their own name in `by`; a model may draft it, and name itself in "
                 "entered_by, but may not sign it. Until then the work counts as not gathered",
        ))  # fmt: skip
    for key, why in found.no_stand_in.items():
        report = report.with_findings(Finding(
            gate=GATE, code="source-exception-stand-in-missing", severity=severity, path=path,
            subject=key, message=say(
                "@{citekey}: the exception does not count, since {why}", citekey=key, why=why
            ),
            hint=say(
                "store what stands in, or say in `instead` what does: abstract, secondary "
                "(with `secondary: <key>`), excerpt (with `file: {name}`) or nothing",
                name=EXCERPT_NAME,
            ),
        ))  # fmt: skip
    if found.moot:
        report = report.with_findings(Finding(
            gate=GATE, code="source-exception-stored", severity=INFO, path=path,
            message=say(
                "{count} work(s) with an exception now have a full copy stored, which the "
                "co-authors' pages show: {works}",
                count=len(found.moot), works=[f"@{key}" for key in found.moot],
            ),
            hint=say("take their entries out of literature/{file}", file=FILE),
        ))  # fmt: skip
    if found.uncited:
        report = report.with_findings(Finding(
            gate=GATE, code="source-exception-uncited", severity=WARN, path=path,
            message=say(
                "{count} exception(s) are for a work the manuscript does not cite, or one that "
                "needs no copy (an @software or @dataset entry): {works}",
                count=len(found.uncited), works=[f"@{key}" for key in found.uncited],
            ),
            hint=say(
                "take them out of literature/{file}, or put right the key they give", file=FILE
            ),
        ))  # fmt: skip
    return report.with_counts(
        sources_cited=len(found.cited), sources_stored=len(found.stored),
        sources_excepted=len(found.excepted), sources_not_gathered=len(found.missing),
    )


__all__ = ["Gathered", "check_gathered", "cited_keys", "gathered", "severity_at"]
