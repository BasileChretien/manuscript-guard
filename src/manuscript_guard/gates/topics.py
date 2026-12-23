"""G7: every topic the paper means to cover ends in it, or in a recorded decision.

`literature/topics.yaml` lists the topics (`literature/topics.py`). Nothing else in the tool
knows what a paper meant to say: a topic named in its Introduction, searched for with words
that miss it, or written down by a reviewer whose finding was answered "Noted; not edited", was
gone without a word (DESIGN.md, "A topic the paper means to cover ends in it, or in a recorded
decision"). This holds the list to the paper and to the reviewers, never whether a topic is
covered well:

- `topic-open`: a topic with no ending, or left out with a reason that gives none.
- `topic-not-where-said`: a topic said to be covered in a section the paper does not have, in
  one that never names it, or only where a paper announces what it will say: the Introduction,
  the Abstract, the highlights, the keywords.
- `topic-not-searched`: nothing found, and none of the queries given names the topic, or the
  search it names was never run; and, where the paper keeps its searches
  (`literature/searches.yaml`), a topic that none of them names and that names none, which stops
  a review and no other paper.
- `topic-decision-not-human`: left out, by a model.
- `topic-unlisted`: a reviewer's finding names a subject the paper leaves out (`missing`), and
  no topic says it came from that finding.
- `topic-term-missing`: a language the literature is searched in, and topics with no word in it.
- `topics-not-kept`: a review with no list.

The first four are a note before drafting, when no topic can have ended yet, a warning from
drafting, and a failure at submission; `topic-unlisted` warns from the start, since the finding
is there to be listed. The last two never fail (Basile, 2026-12-20). Every paper that keeps a
list is held to it; only a review is asked for one.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path

from manuscript_guard.contracts._schema import ContractError, read_structured, validate
from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import FAIL, INFO, WARN, Finding, Report
from manuscript_guard.literature import topics as listed
from manuscript_guard.literature.topics import COVERED, LEFT_OUT, NOTHING_FOUND, Kept, Topic
from manuscript_guard.policy import DRAFTING, SUBMISSION, stage_index
from manuscript_guard.said import anded, in_turn, say
from manuscript_guard.text.announcing import (
    announces,
    announces_anywhere,
    holds_the_text,
    is_a_main_part,
    is_abstract,
    is_called_introduction,
    is_introduction,
    is_only_a_main_part,
    opens_the_paper,
    stands_beside,
)
from manuscript_guard.text.masking import blank_comments
from manuscript_guard.text.section_names import names_conclusion, names_statement, plain
from manuscript_guard.text.sections import Section, split_sections
from manuscript_guard.text.title_page import labels_a_title_page

GATE = "G7"

#: The design a paper declares that makes it a review, and the guidelines only a review
#: follows: SANRA is a narrative review's.
REVIEW_DESIGN = "systematic-review"
REVIEW_GUIDELINES = ("PRISMA", "SANRA")

#: How many topics one sentence names before it counts the rest.
_NAMED = 8

#: What `where` calls the text that stands under no heading, the paper's and the supplement's: a
#: letter has no other.
MAIN_TEXT, SUPPLEMENT = "main text", "supplement"

#: Where a Markdown link goes, which the document does not print.
_DESTINATION = re.compile(r"(?<=\])\([^()\s]*(?:\([^()\s]*\)[^()\s]*)*\)")


@dataclass(frozen=True)
class Place:
    """A section of the paper, its subsections with it, as a topic is looked for in it."""

    title: str
    #: Whether it announces the paper, and so covers nothing: the Introduction, the Abstract.
    front: bool
    text: str
    #: Whether it is the text under no heading, which `title` then gives its name in `where`.
    unheaded: bool = False


@dataclass(frozen=True)
class Asked:
    """The searches the paper keeps: the strategy of each as the list has it, and those each was
    run with, where a run is on file."""

    listed: dict[str, str]
    ran: dict[str, tuple[str, ...]]

    @property
    def strategies(self) -> list[str]:
        """What each search asked, as it was run. A strategy edited since has found nothing by its
        new words; one not run yet is taken as the list has it."""
        return [said for one, now in self.listed.items() for said in self.ran.get(one, (now,))]


@dataclass(frozen=True)
class Missing:
    """A reviewer's finding that the paper leaves a subject out: the reading, by its file under
    `review/` without its suffix, the finding's id there, and what is left out."""

    reading: str
    finding: str
    subject: str
    path: Path


def check_topics(project: Project, namespace: Mapping[str, object], results, stage: str) -> Report:
    """The list held to the paper, and the reviewers' findings held to the list."""
    kept, report = listed.read_topics(project)
    path = listed.topics_path(project)
    if kept is None and not report.ok:
        return report  # out of shape: which topics it holds cannot be told
    if kept is None:
        return _not_kept(project, stage, path).merge(_unlisted(project, None, stage, path))
    places = read_places(project, namespace, results) if _any(kept, COVERED) else []
    asked = _asked(project)
    found = [*_languages(kept, path), *_endings(kept, places, stage, path, asked),
             *(_unnamed(kept, asked, _severity(stage, stops=is_review(project)), path)
               if asked else ())]  # fmt: skip
    return report.with_findings(*found).merge(_unlisted(project, kept, stage, path)).with_counts(
        topics=len(kept.topics),
        topics_covered=sum(topic.ending == COVERED for topic in kept.topics),
        topics_open=sum(topic.ending is None for topic in kept.topics),
    )


def _asked(project: Project) -> Asked | None:
    """The paper's searches, or None where it keeps none or the list cannot be read, which
    `gates/searches.py` says."""
    from manuscript_guard.literature.searches import read_runs, read_searches

    searches, _report = read_searches(project)
    if searches is None:
        return None
    ran: dict[str, tuple[str, ...]] = {}
    for run in read_runs(project):
        # One changed since it was filed did run, and `search-record-edited` says the rest.
        if run.record is not None:
            ran[run.search] = (*ran.get(run.search, ()), run.record["strategy"])
    return Asked({one.id: one.strategy for one in searches}, ran)


def _any(kept: Kept, ending: str) -> bool:
    return any(topic.ending == ending for topic in kept.topics)


def _severity(stage: str, *, stops: bool = True) -> str:
    """A topic that has not ended: a note while the paper is not being written, a warning while
    it is, a failure where it is sent, unless it is a finding that `stops` no paper."""
    if stage == SUBMISSION and stops:
        return FAIL
    return WARN if stage_index(stage) >= stage_index(DRAFTING) else INFO


# ------------------------------------------------------------------ which papers keep a list


def is_review(project: Project) -> bool:
    """Whether the paper says it is a review of the literature: by its design, or by a guideline
    only a review follows, PRISMA with its extensions and versions, or SANRA."""
    from manuscript_guard.gates.design import extensions
    from manuscript_guard.gates.reporting import _counts_as

    if project.study_type == REVIEW_DESIGN:
        return True
    return any(_counts_as(given, name, extensions(name))
               for given in project.reporting_guidelines for name in REVIEW_GUIDELINES)  # fmt: skip


def _not_kept(project: Project, stage: str, path: Path) -> Report:
    if not is_review(project):
        return Report()
    return Report((Finding(
        gate=GATE, code="topics-not-kept",
        severity=WARN if stage_index(stage) >= stage_index(DRAFTING) else INFO,
        message="this review keeps no list of the topics it means to cover, so one left out on "
        "the way is said by nobody",
        path=path,
        hint="write literature/topics.yaml before the first search: each topic with its words "
        "in every language searched, where it came from, and how it ended",
    ),))  # fmt: skip


# ------------------------------------------------------------------ the paper's sections


def read_places(project: Project, namespace: Mapping[str, object], results) -> list[Place]:
    """Every section of the main text and of the supplement, as the build prints them: each
    value's display and each emitted table's caption and cells, and no citation, link
    destination or comment, whose words are not the paper's."""
    from manuscript_guard.contracts._schema import read_text
    from manuscript_guard.gates.checklist_quotes import documents
    from manuscript_guard.gates.numbers import source_files
    from manuscript_guard.text.reader import LATEX, manuscript_format

    folder = project.path("manuscript")
    if manuscript_format(folder) == LATEX:
        from manuscript_guard.text.latex.printed import printed_document

        texts = [printed_document(folder, supplementary=part, quoting=True)
                 for part in (False, True)]  # fmt: skip
    else:
        texts = documents({path.relative_to(folder).as_posix(): read_text(path)
                           for path in source_files(folder)})  # fmt: skip
    tables = getattr(results, "tables", None) or {}
    return [place for text, unheaded in zip(texts, (MAIN_TEXT, SUPPLEMENT), strict=True)
            for place in places(text, namespace, tables, unheaded)]  # fmt: skip


def places(text: str, namespace: Mapping[str, object], tables: Mapping[str, object],
           unheaded: str = MAIN_TEXT) -> list[Place]:  # fmt: skip
    """The sections of one document, and the text under none of its headings, called `unheaded`. A
    section's text is its own and its subsections', headings included, less the parts that
    announce the paper. The text under no heading is one of those where sections follow it that
    are the paper's, its Methods or others longer than it is, as Nature's papers open; a
    letter's, with its conclusion or its references after it, is its body, and so is a
    supplement's, which opens nothing."""
    sections = split_sections(blank_comments(text))
    parents = _parents(sections)
    over = _over_all(sections, parents, typed=unheaded == MAIN_TEXT)
    bare = [index == over or (not one.title.strip() and parents[index] in (None, over))
            for index, one in enumerate(sections)]  # fmt: skip
    front = _front(sections, parents, over, bare)
    printed = [listed.folded("\n".join((
                   "" if bare[index] else one.title, _printed(one.body, namespace, tables))))
               if one.enclosed.strip() else "" for index, one in enumerate(sections)]  # fmt: skip
    unnamed = "\n".join(said for index, said in enumerate(printed) if bare[index]).strip()
    body = [index for index, one in enumerate(sections)
            if not (front[index] or bare[index] or stands_beside(one)
                    or names_conclusion(one.title))]  # fmt: skip
    opening = unheaded == MAIN_TEXT and (
        any(is_a_main_part(sections[index]) for index in body)
        or sum(len(printed[index]) for index in body) >= len(unnamed)
    )  # fmt: skip
    inside: list[list[str]] = [[] for _ in sections]
    for index in range(len(sections)):
        at = None if bare[index] and opening else index
        while at is not None:
            inside[at].append(printed[index])
            at = None if front[index] else parents[at]
    return [
        *([Place(unheaded, opening, unnamed, unheaded=True)] if unnamed else []),
        *(Place(one.title, front[index], "\n".join(inside[index]))
          for index, one in enumerate(sections) if one.title.strip()),
    ]  # fmt: skip


def _parents(sections: list[Section]) -> list[int | None]:
    """The heading each section stands under, by its place in the list. One with no title, as the
    printed view of a LaTeX paper closes its Abstract by, ends what came before and holds
    nothing."""
    out: list[int | None] = []
    above: list[int] = []
    for index, section in enumerate(sections):
        while above and sections[above[-1]].level >= section.level:
            above.pop()
        titled = [one for one in above if sections[one].title.strip()]
        out.append(titled[-1] if titled else None)
        above.append(index)
    return out


def _over_all(sections: list[Section], parents: list[int | None], *, typed: bool) -> int | None:
    """The paper's title, typed as a heading, its sections one level down: the one heading at its
    level but for what announces the paper or stands beside its text, "References", "Appendix"
    (round 1 of #1212: either hid it); or, beside others, the one that holds the Abstract. Where
    an Abstract or an Introduction stands at that level, the paper's sections do, unless one
    heading says that it holds the text, "Main text". A heading with no other under it is the
    title of a paper, where it is `typed` first, and not of a supplement, whose one table it may
    name. What has an Abstract or an Introduction under it announces nothing, though it is called
    "Introduction to kidney injury"; and the one heading that opens the paper is the title,
    whatever stands beside it. Beside an Abstract at the top, the paper's sections may stand
    there too, and a title that holds no Abstract or Introduction of its own opens with its
    first section past what `_opens` reads past: a chapter whose own Key points come later is no
    title (rounds 5 and 6 of #1212)."""
    tops = [index for index, one in enumerate(sections)
            if parents[index] is None and one.title.strip()]  # fmt: skip
    abstracts = [top for top in tops if is_abstract(sections[top])]
    heads = {parents[index] for index, one in enumerate(sections)
             if is_abstract(one) or is_called_introduction(one)}.difference(abstracts)  # fmt: skip
    if any(is_introduction(sections[top]) for top in tops if top not in heads):
        return None
    opened = _opened(sections, parents, tops, heads)
    if len(opened) == 1 and (not abstracts or opened[0] in heads
                             or _opens(sections, parents, opened[0], first=True)):  # fmt: skip
        return opened[0]
    own = [top for top in tops if top in heads or not (
        announces(sections[top]) or stands_beside(sections[top]))]  # fmt: skip
    if abstracts:
        return own[0] if len(own) == 1 and holds_the_text(sections[own[0]]) else None
    opening = [top for top in tops if top not in heads and opens_the_paper(sections[top])]
    if opening:
        # "Introduction to kidney injury": the title, where the paper's sections are under it
        # and none is beside it.
        return opening[0] if not own and len(opening) == 1 and opening[0] in parents else None
    if len(own) == 1:
        first = not any(one.body.strip() for one in sections[: own[0]])
        return own[0] if own[0] in parents or (typed and first) else None
    holding = {parents[index] for index, one in enumerate(sections)
               if is_abstract(one) and parents[index] in tops}  # fmt: skip
    return holding.pop() if len(holding) == 1 else None


def _opened(sections: list[Section], parents: list[int | None], tops: list[int],
            heads: set[int | None]) -> list[int]:  # fmt: skip
    """The headings at the top that hold the paper's Introduction or Abstract, or under which a
    section opens the paper (`_opens`): such a heading is its title, "Conclusion", "Trial
    registration" beside it (rounds 1 and 2 of #1212). Not a part of the body
    nor an appendix, whose Background is its own, nor one that only announces, "Introduction";
    but one that opens like an Introduction or a part and goes on to its matter, "Rationale and
    design of the LITHIUM trial", "Results of the LITHIUM trial", may be a title (round 3)."""
    out = []
    for top in tops:
        heading = sections[top]
        if is_only_a_main_part(heading) or names_conclusion(heading.title) \
                or stands_beside(heading):  # fmt: skip
            continue
        if announces(heading) and (is_introduction(heading) or not opens_the_paper(heading)):
            continue
        if top in heads or _opens(sections, parents, top):
            out.append(top)
    return out


def _opens(sections: list[Section], parents: list[int | None], top: int, *,
           first: bool = False) -> bool:
    """Whether a section under `top` opens the paper, a Background, the Highlights, before any
    part of its body or its conclusion. What a manuscript puts under its title before its
    opening is read past whatever it is called, "Authors", "Funding", "Trial registration
    number", "Preprint": a list of their names missed one in each round (rounds 3 to 5 of
    #1212, Basile, 2026-12-22). A title page's label, a statement and the references announce
    and open nothing, so a heading over those alone, "Additional information" over "Funding",
    opens nothing. With `first`, only those are read past (round 6)."""
    for index in range(top + 1, len(sections)):
        one = sections[index]
        if one.level <= sections[top].level:
            break
        if parents[index] != top or not one.title.strip():
            continue
        read_past = labels_a_title_page(one.title) or names_statement(one.title) \
            or one.is_references  # fmt: skip
        if announces(one) and not read_past:
            return True
        if (first and not read_past) or is_a_main_part(one) or names_conclusion(one.title):
            break
    return False


def _front(sections: list[Section], parents: list[int | None], over: int | None,
           bare: list[bool]) -> list[bool]:  # fmt: skip
    """Which sections announce the paper: one of its own, so titled, or a subsection of one. A
    section of its own stands under the paper's title or under nothing: "Background" inside the
    Results is the Results'."""
    owned = [parent in (None, over) and not bare[index] for index, parent in enumerate(parents)]
    last = max((index for index, one in enumerate(sections) if owned[index] and not (
        announces(one, begun=True) or stands_beside(one) or names_conclusion(one.title))),
        default=-1)  # fmt: skip
    out: list[bool] = []
    begun = False
    for index, section in enumerate(sections):
        parent, own = parents[index], owned[index]
        said = announces(section, begun, index < last) if own else (
            not bare[index] and announces_anywhere(section))  # fmt: skip
        out.append(said or (parent is not None and out[parent]))
        begun = begun or (own and (not said or opens_the_paper(section)))
    return out


def _printed(body: str, namespace: Mapping[str, object], tables: Mapping[str, object]) -> str:
    """A section's own text with what it prints in the place of what it says: a value's display,
    a table's caption and cells, and nothing for a citation, a figure or a pointer."""
    from manuscript_guard.text.placeholders import parse
    from manuscript_guard.zotero.citations import NARRATIVE, bracketed

    spans: list[tuple[int, int, str]] = []
    for one in parse(body)[0]:
        said = ""
        if one.is_value and one.ref in namespace:
            said = str(namespace[one.ref].display)  # type: ignore[attr-defined]
        elif one.namespace == "table" and one.key in tables:
            said = _table(tables[one.key])
        spans.append((one.start, one.end, f" {said} "))
    for cited in (*bracketed(body), *NARRATIVE.finditer(body), *_DESTINATION.finditer(body)):
        spans.append((cited.start(), cited.end(), " "))
    out, at = [], 0
    for start, end, said in sorted(spans):
        if start < at:
            continue
        out += [body[at:start], said]
        at = end
    return "".join([*out, body[at:]])


def _table(table) -> str:
    """An emitted table's words: its caption, its columns' names and its cells."""
    rows = [table.caption or "", *table.columns, *(cell for row in table.rows for cell in row)]
    return "\n".join(map(str, rows))


# ------------------------------------------------------------------ how each topic ended


def _endings(kept: Kept, where: list[Place], stage: str, path: Path,
             asked: Asked | None) -> Iterator[Finding]:  # fmt: skip
    """What is wrong with how the topics ended, in the list's order. Before drafting, the topics
    with no ending are one note: none can have one yet."""
    severity = _severity(stage)
    lines = _lines(path)
    still_open: list[Topic] = []
    for topic in kept.topics:
        if topic.ending is None:
            still_open.append(topic)
            if severity != INFO:
                yield _open(topic, severity, path, lines)
        elif topic.ending == COVERED:
            yield from _covered(topic, where, severity, path, lines)
        elif topic.ending == NOTHING_FOUND:
            yield from _searched(topic, severity, path, lines, asked)
        else:
            yield from _left_out(topic, severity, path, lines)
    if still_open and severity == INFO:
        yield Finding(
            gate=GATE, code="topic-open", severity=INFO, path=path,
            message=say(
                "{count} of the {total} topics the paper means to cover has no ending yet: {names}"
                if len(still_open) == 1 else
                "{count} of the {total} topics the paper means to cover have no ending yet: "
                "{names}",
                count=len(still_open), total=len(kept.topics), names=_names(still_open)),
            hint="nothing to do before the paper is written; from drafting each is asked for",
        )  # fmt: skip


def _open(topic: Topic, severity: str, path: Path, lines: Mapping[str, int]) -> Finding:
    return Finding(
        gate=GATE, code="topic-open", severity=severity, path=path, line=lines.get(topic.id),
        subject=topic.id,
        message=say("the topic {name} has no ending: not where the paper covers it, not a search "
                    "that found nothing, not who left it out and why", name=repr(topic.name)),
        hint="write one of the three under it: `covered` with the sections, `nothing_found` with "
        "the queries, or `left_out` with the reason a person gives",
    )  # fmt: skip


def _covered(topic: Topic, where: list[Place], severity: str, path: Path,
             lines: Mapping[str, int]) -> Iterator[Finding]:  # fmt: skip
    """A topic said to be covered: somewhere other than where a paper announces itself, and in
    each such place the list names, by one of its words."""
    wrong, stands, announced = [], False, []
    for named in topic.where:
        matched = _matched(named, where)
        body = [place for place in matched if not place.front]
        if not matched:
            wrong.append(say("no heading is called {heading}", heading=repr(named)))
        elif not body:
            announced.append(repr(named))
        elif any(listed.names(place.text, topic.words) for place in body):
            stands = True
        else:
            wrong.append(say("{heading} holds none of its words", heading=repr(named)))
    if announced and not stands and not wrong:
        wrong.append(say(
            "{headings} announces it and covers nothing" if len(announced) == 1 else
            "{headings} announce it and cover nothing", headings=anded(announced)))  # fmt: skip
    if not wrong:
        return
    yield Finding(
        gate=GATE, code="topic-not-where-said", severity=severity, path=path,
        line=lines.get(topic.id), subject=topic.id,
        message=say("the topic {name} is said to be covered, and is not where the list says: "
                    "{problems}", name=repr(topic.name), problems=in_turn(wrong)),
        hint=_where_named(topic, where),
    )  # fmt: skip


def _where_named(topic: Topic, where: list[Place]) -> str:
    """What to write in `where`, or to do, by where the paper does name the topic."""
    naming = [place for place in where if listed.names(place.text, topic.words)]
    body = [place for place in naming if not place.front]
    headings = [repr(place.title) for place in body if not place.unheaded]
    if headings:
        return say("it is named under {headings}: say so in `where` if that covers it",
                   headings=anded(list(dict.fromkeys(headings))[:_NAMED]))  # fmt: skip
    if body:
        return say("it is named in text under no heading, which `where` calls {name}: say so if "
                   "that covers it", name=repr(body[0].title))  # fmt: skip
    if naming:
        return ("no section but the opening ones names it: cover it in another, give `terms` the "
                "words the paper uses for it, or record why it is left out")  # fmt: skip
    return ("no section names it: cover it, give `terms` the words the paper uses for it, or "
            "record why it is left out")  # fmt: skip


def _matched(named: str, where: list[Place]) -> list[Place]:
    """The sections a `where` names: those with that heading, its number and its marks aside, or
    failing one those whose heading holds it, or is held by it, as G5 matches an answer's; and
    the text under no heading, by its whole name alone."""
    from manuscript_guard.gates.checklist_quotes import _names as holds

    wanted = listed.folded(plain(named))
    called = [place for place in where if listed.folded(plain(place.title)) == wanted]
    if any(not place.unheaded for place in called):
        return called
    return called + [place for place in where
                     if not place.unheaded and holds(named, plain(place.title))]  # fmt: skip


def _searched(topic: Topic, severity: str, path: Path, lines: Mapping[str, int],
              asked: Asked | None) -> Iterator[Finding]:  # fmt: skip
    """A topic nothing was found on: by a query that names it, written out or as a search ran,
    or by a search meant to find it without naming it."""
    given = topic.said["searches"]
    ids = [one for one in given if isinstance(one, str)]
    if not set(ids) <= set(asked.listed if asked else ()):
        return  # an id the paper does not list, or a list that cannot be read: said of those
    ran = asked.ran if asked else {}
    queries = [str(one["query"]) for one in given if isinstance(one, dict)]
    queries += [said for one in ids for said in ran.get(one, ())]
    if any(listed.query_names(query, topic.words) for query in queries) or \
            any(one in topic.searches and one in ran for one in ids):  # fmt: skip
        return
    unrun = [one for one in ids if one not in ran]
    if unrun:
        yield Finding(
            gate=GATE, code="topic-not-searched", severity=severity, path=path,
            line=lines.get(topic.id), subject=topic.id,
            message=say(
                "nothing was found on the topic {name}, and the search it names, {searches}, has "
                "no run on file" if len(unrun) == 1 else
                "nothing was found on the topic {name}, and the searches it names, {searches}, "
                "have no run on file", name=repr(topic.name), searches=unrun),
            hint="run the search and file it with `manuscript-guard record search`",
        )  # fmt: skip
        return
    yield Finding(
        gate=GATE, code="topic-not-searched", severity=severity, path=path,
        line=lines.get(topic.id), subject=topic.id,
        message=say(
            "nothing was found on the topic {name}, and the query given does not name it"
            if len(queries) == 1 else
            "nothing was found on the topic {name}, and none of the {count} queries given names "
            "it", name=repr(topic.name), count=len(queries)),
        hint="search for it by its own words, its members' names and its brand names, or add "
        "to `terms` the word the query used",
    )  # fmt: skip


def _unnamed(kept: Kept, asked: Asked, severity: str, path: Path) -> Iterator[Finding]:
    """The topics no search of the paper's names, and that name none. One left out needs no
    search, and one nothing was found on is held to its own (`_searched`), in any paper. Before
    drafting they are one note, as the open topics are. In a paper that is no review it is never
    a failure: such a paper may cover a topic from what its authors know."""
    strategies = asked.strategies
    unnamed = [topic for topic in kept.topics
               if topic.ending not in (LEFT_OUT, NOTHING_FOUND) and not topic.searches
               and not any(listed.query_names(one, topic.words) for one in strategies)]
    if severity == INFO and unnamed:
        yield Finding(
            gate=GATE, code="topic-not-searched", severity=INFO, path=path,
            message=say(
                "{count} of the {total} topics the paper means to cover is named by no search of "
                "literature/searches.yaml: {names}" if len(unnamed) == 1 else
                "{count} of the {total} topics the paper means to cover are named by no search of "
                "literature/searches.yaml: {names}",
                count=len(unnamed), total=len(kept.topics), names=_names(unnamed)),
            hint=_TO_SEARCH,
        )  # fmt: skip
        return
    lines = _lines(path)
    for topic in unnamed:
        since = [one for one, said in asked.listed.items()
                 if one in asked.ran and listed.query_names(said, topic.words)]  # fmt: skip
        yield Finding(
            gate=GATE, code="topic-not-searched", severity=severity, path=path,
            line=lines.get(topic.id), subject=topic.id,
            message=say("no search of literature/searches.yaml names the topic {name}",
                        name=repr(topic.name)),
            hint=say("{searches} names it now and did not when it was run: run it again and file "
                     "the run with `manuscript-guard record search`", searches=since)
            if since else _TO_SEARCH,
        )  # fmt: skip


#: What to do for a topic no search names.
_TO_SEARCH = ("add its words to a search and run it, or give the topic `searches` with the id of "
              "one meant to find it without naming it")  # fmt: skip


def _left_out(topic: Topic, severity: str, path: Path, lines: Mapping[str, int]
              ) -> Iterator[Finding]:  # fmt: skip
    """A topic left out: for a reason, and by a person."""
    from manuscript_guard.gates.literature import _MODEL_NAME

    if listed.says_nothing(topic.said["why"], listed.NO_REASON):
        yield Finding(
            gate=GATE, code="topic-open", severity=severity, path=path,
            line=lines.get(topic.id), subject=topic.id,
            message=say("the topic {name} is left out, and the reason given is none: {why}",
                        name=repr(topic.name), why=repr(topic.said["why"])),
            hint="say why a reader would not miss it, or take it up again",
        )  # fmt: skip
    if _MODEL_NAME.search(topic.said["by"]):
        yield Finding(
            gate=GATE, code="topic-decision-not-human", severity=severity, path=path,
            line=lines.get(topic.id), subject=topic.id,
            message=say("the topic {name} was left out by {by}, which is a model: what a paper "
                        "leaves out is its authors' to decide",
                        name=repr(topic.name), by=repr(topic.said["by"])),
            hint="put the topic and the reason to an author, and record their name in `by`",
        )  # fmt: skip


def _languages(kept: Kept, path: Path) -> Iterator[Finding]:
    """The languages the literature is searched in, and the topics no word in one can find."""
    for language in kept.languages:
        wordless = [topic for topic in kept.topics if language not in topic.terms]
        if not wordless:
            continue
        yield Finding(
            gate=GATE, code="topic-term-missing", severity=WARN, path=path, subject=language,
            message=say(
                "{count} topic has no word in {language}, a language the literature is searched "
                "in: {names}" if len(wordless) == 1 else
                "{count} topics have no word in {language}, a language the literature is "
                "searched in: {names}",
                count=len(wordless), language=language, names=_names(wordless)),
            hint="a search in that language cannot find what it has no word for: add the words "
            "the field uses there, not a translation of the English",
        )  # fmt: skip


def _names(topics: list[Topic]) -> str:
    """The topics by name, the first few, and how many more."""
    shown = [topic.name for topic in topics[:_NAMED]]
    rest = len(topics) - len(shown)
    return say("{names} and {rest} more", names=shown, rest=rest) if rest else ", ".join(shown)


def _lines(path: Path) -> dict[str, int]:
    """The line each topic's id is written on."""
    from manuscript_guard.contracts._schema import read_text

    out: dict[str, int] = {}
    for number, line in enumerate(read_text(path).splitlines(), 1):
        found = re.match(r"""\s*(?:-\s+)?["']?id["']?\s*:\s*["']?([a-z0-9][a-z0-9-]*)""", line)
        if found:
            out.setdefault(found[1], number)
    return out


# ------------------------------------------------------------------ what the reviewers miss


def missing(project: Project) -> list[Missing]:
    """Every finding of a filed reading that names a subject the paper leaves out, of the
    manuscript's rounds and of the plan's, at any severity and however it was answered."""
    return [
        Missing(reading, str(finding.get("id")), " ".join(str(finding["missing"]).split()), path)
        for reading, path, document in _readings(project)
        for finding in document.get("findings") or []
        if not listed.says_nothing(finding.get("missing"))
    ]  # fmt: skip


def _readings(project: Project) -> Iterator[tuple[str, Path, dict]]:
    """Each reading filed under `review/`, by its file's path there without its suffix. A file
    that cannot be read, or is no reading, is G11's and G12's to say."""
    from manuscript_guard.gates.design_review import design_root
    from manuscript_guard.gates.review import review_root

    root = review_root(project)
    for base, schema in ((root, "review"), (design_root(project), "design-review")):
        if not base.is_dir():
            continue
        for path in sorted(base.glob("round-*/*.yaml")):
            try:
                document = read_structured(path)
            except ContractError:
                continue
            if isinstance(document, dict) and "findings" in document and \
                    validate(document, schema, path).ok:  # fmt: skip
                yield path.relative_to(root).with_suffix("").as_posix(), path, document


def _came_from(kept: Kept | None) -> set[tuple[str, str]]:
    """The findings the topics say they came from, each as the reading and the finding's id."""
    return {
        (_reading(origin["review"]), origin["finding"].strip())
        for topic in (kept.topics if kept else ())
        for origin in topic.origins if "review" in origin
    }  # fmt: skip


def _reading(given: str) -> str:
    """A reading as the list names it, however much of its path is typed."""
    given = given.strip().replace("\\", "/").removeprefix("./").removeprefix("review/")
    return given.removesuffix(".yaml").removesuffix(".yml")


def _unlisted(project: Project, kept: Kept | None, stage: str, path: Path) -> Report:
    """The subjects reviewers say the paper leaves out that no topic came from. A finding
    answered, or overridden, is held like any other: its answer is where the topic was lost."""
    known = _came_from(kept)
    severity = FAIL if stage == SUBMISSION else WARN
    return Report(tuple(
        Finding(
            gate=GATE, code="topic-unlisted", severity=severity, path=one.path,
            subject=f"{one.reading}/{one.finding}",
            message=say("{reading} says the paper leaves out {subject} ({finding}), and no topic "
                        "of literature/topics.yaml came from that finding",
                        reading=one.reading, subject=repr(one.subject), finding=one.finding),
            hint=say("add to the topic's `from`, or to a new topic's: review: {reading}, "
                     "finding: {finding}; then give the topic an ending, left_out with the "
                     "reason if the paper will not cover it",
                     reading=one.reading, finding=one.finding),
        )
        for one in missing(project) if (one.reading, one.finding) not in known
    ))  # fmt: skip


__all__ = [
    "LEFT_OUT", "MAIN_TEXT", "SUPPLEMENT", "Missing", "Place", "check_topics", "is_review",
    "missing", "places", "read_places",
]  # fmt: skip
