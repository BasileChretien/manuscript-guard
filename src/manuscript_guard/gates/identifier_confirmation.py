"""G7's `identifier-key-unconfirmed`: a key `lookup` wrote the entry of, which no person has
confirmed names the work cited.

A key `[@doi:...]` takes its entry from the registry's record, so G7's comparisons of the
entry with the record always agree, and nothing shows that the work is the one the sentence
means. The design ("Confirmed at submission", docs/design/a-work-cited-by-its-identifier-is-
looked-up-and-its-entry.md) asks one of three of each such key, and the finding binds from
submission (`policy.py`):

- a passage of the work, recorded for a sentence that cites the key and found in the work's
  stored source, or recorded where its copy is kept out of git and not on this computer, as G7
  counts that passage elsewhere (`literature/passages`);
- a co-author's answer "ok" on the key's reference item in the co-author check, given on the
  item as it now stands (`checking/store.counting_of`), by a person `authors.yaml` lists;
- a sign-off by any author (`sign_offs.ANY_AUTHOR`), bound to the key and to the work's title,
  first author and year.

Until a person confirms it, the message names that title, author and year, so that the author
sees at every `check` which work the identifier resolved to.
"""

from __future__ import annotations

import csv
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import INFO, Finding, cut
from manuscript_guard.gates.identifier_keys import _NAMES, looked_up
from manuscript_guard.said import say
from manuscript_guard.sign_offs import ANY_AUTHOR, Signable, digest_of, settle
from manuscript_guard.zotero.citations import cited_as

GATE = "G7"
CODE = "identifier-key-unconfirmed"
#: The id a sign-off of an identifier key is filed under, the key after it.
PREFIX = "G7/identifier/"
#: The co-author check's answer that confirms an item (`checking/items.py`).
OK = "ok"
#: A year at the start of a date.
_YEAR = re.compile(r"\s*(\d{4})\b")
#: How long a title the message gives in full.
_TITLE = 160


@dataclass(frozen=True)
class Work:
    """The work an identifier key's written entry names, as a sign-off binds it: its title,
    its first author's family name (a group's whole name) and its year, each "" where the
    entry has none."""

    title: str
    author: str
    year: str

    @property
    def said(self) -> str:
        title = self.title if len(self.title) <= _TITLE else cut(self.title, _TITLE - 3) + "..."
        who = ", ".join(part for part in (self.author, self.year) if part)
        return say('"{title}" ({who})' if who else '"{title}"',
                   title=title or say("a work with no title"), who=who)  # fmt: skip


def work_of(project: Project, citekey: str) -> Work | None:
    """The work an identifier key's entry names, where `lookup` wrote it and its record writes
    it; None for any other key."""
    from manuscript_guard.literature import written
    from manuscript_guard.literature.bibfile import entries_in

    if looked_up(citekey) is None or citekey not in written.written_keys(project):
        return None
    record = written.record_of(project, citekey)
    entry = written.entry(citekey, record) if record is not None else None
    if not isinstance(entry, str):
        return None
    fields = entries_in(entry, braces=True).get(citekey, {})
    names = fields.get("author") or fields.get("editor") or ""
    found = _YEAR.match(fields.get("date") or fields.get("year") or "")
    return Work(written.plain(fields.get("title", "")), _first_family(names),
                found.group(1) if found else "")  # fmt: skip


def _first_family(names: str) -> str:
    """The first name of a BibLaTeX name list, read with its braces: a group's whole name, or a
    person's family name."""
    from manuscript_guard.literature.written import plain

    depth, first = 0, names
    for at, character in enumerate(names):
        depth += {"{": 1, "}": -1}.get(character, 0)
        if depth == 0 and names.startswith(" and ", at):
            first = names[:at]
            break
    first = first.strip()
    if first.startswith("{") and first.endswith("}"):
        return plain(first)
    return plain(first.partition(",")[0])


def signable_of(citekey: str, work: Work, finding: Finding) -> Signable:
    """What an author signs of an identifier key: the key and the work it names."""
    return Signable(role=ANY_AUTHOR, id=PREFIX + citekey, findings=(finding,),
                    digest=digest_of("identifier", citekey, work.title, work.author,
                                     work.year))  # fmt: skip


def _finding(use, work: Work) -> Finding:
    key = looked_up(use.citekey)
    name = _NAMES[key.kind] if key is not None else say("identifier")
    return Finding(gate=GATE, code=CODE,
                   message=say("{citation} is cited by its {kind}, which names {work}, and no "
                               "person has confirmed that it is the work cited",
                               citation=cited_as(use.citekey, use.raw), kind=name,
                               work=work.said),
                   path=use.path, line=use.line, span=use.span,
                   hint="check that it is: record a passage of the work that supports a "
                   "sentence citing it (`manuscript-guard passages --missing`), or have a "
                   "co-author answer \"ok\" on its reference item (`manuscript-guard checker "
                   "build`)")  # fmt: skip


def _due(project: Project, uses) -> dict[str, tuple[Any, Work]]:
    """Each cited key with a written entry, at its first citation, and the work it names."""
    found: dict[str, tuple[Any, Work]] = {}
    for use in uses:
        if use.citekey in found or looked_up(use.citekey) is None:
            continue
        work = work_of(project, use.citekey)
        if work is not None:
            found[use.citekey] = (use, work)
    return found


def identifier_signables(project: Project) -> list[Signable]:
    """What `manuscript-guard sign` may sign of the identifier keys the manuscript cites."""
    from manuscript_guard.text.reader import citation_uses

    return [signable_of(key, work, _finding(use, work))
            for key, (use, work) in _due(project, citation_uses(project)).items()]  # fmt: skip


@dataclass(frozen=True)
class _Key:
    """An identifier key with a written entry: what an author may sign of it, its finding as a
    sign-off leaves it with any fault in the record, and whether something else confirms it."""

    signable: Signable
    settled: tuple[Finding, ...]
    confirmed: bool

    @property
    def said(self) -> list[Finding]:
        return [finding for finding in self.settled if finding.code == CODE]

    @property
    def faults(self) -> list[Finding]:
        return [finding for finding in self.settled if finding.code != CODE]


def _signed(settled: tuple[Finding, ...]) -> bool:
    said = [finding for finding in settled if finding.code == CODE]
    return bool(said) and all(finding.severity == INFO for finding in said)


def _keys(project: Project, literature, uses) -> list[_Key]:
    """Each such key the manuscript cites. A co-author's "ok" confirms it; and a passage, looked
    for only where no author signed it."""
    due = _due(project, uses)
    if not due:
        return []
    answered = _answered(project, literature, {key: work for key, (_use, work) in due.items()})
    offered = {key: signable_of(key, work, _finding(use, work))
               for key, (use, work) in due.items()}  # fmt: skip
    settled = {key: settle(project, signable) for key, signable in offered.items()}
    waiting = frozenset(key for key in due if key not in answered and not _signed(settled[key]))
    confirmed = answered | (_with_passage(project, waiting) if waiting else frozenset())
    return [_Key(offered[key], settled[key], key in confirmed) for key in due]


def check_confirmed(project: Project, literature, uses) -> list[Finding]:
    """`identifier-key-unconfirmed` for each cited key with a written entry that neither a
    co-author's "ok", nor a sign-off, nor a passage confirms; information for one an author
    signed off. A sign-off that cannot be read is said whatever confirms the key."""
    signed: list[Finding] = []
    waiting: list[Finding] = []
    for key in _keys(project, literature, uses):
        signed += key.faults
        if not key.confirmed:
            (signed if _signed(key.settled) else waiting).extend(key.said)
    return signed + waiting


def signables_asked(project: Project, literature) -> list[Signable]:
    """The identifier keys `check_confirmed` speaks of, those an author signed among them: what
    a list of what needs a signature holds. `sign` takes any key (`identifier_signables`)."""
    from manuscript_guard.text.reader import citation_uses

    return [key.signable for key in _keys(project, literature, citation_uses(project))
            if not key.confirmed]  # fmt: skip


def _answered(project: Project, literature, works: dict[str, Work]) -> frozenset[str]:
    """The keys an author answered "ok" on the reference item of, as the item now stands."""
    from manuscript_guard.approvals import AmbiguousAuthor, NoSuchAuthor, find_author
    from manuscript_guard.checking.produce import reference_items
    from manuscript_guard.checking.store import decisions_path, read_decisions

    if not decisions_path(project.root).is_file():
        return frozenset()
    items = reference_items(project, literature, works)
    now = {str(item["id"]): str(item["digest"]) for item in items.values()}
    try:
        decisions = read_decisions(project.root)
    except (OSError, UnicodeDecodeError, csv.Error):
        # The record cannot be read: the co-author check says so, and nothing is confirmed.
        return frozenset()

    def an_author(person: str) -> bool:
        try:
            find_author(project, person)
        except AmbiguousAuthor:
            # A name two authors share names an author either way (round 1 of 2c).
            return True
        except NoSuchAuthor:
            return False
        return True

    ok = answered_ok(decisions, now, an_author)
    return frozenset(key for key, item in items.items() if str(item["id"]) in ok)


def answered_ok(decisions, now: dict[str, str], an_author: Callable[[str], bool]
                ) -> frozenset[str]:  # fmt: skip
    """The ids of the items of `now` that a person `an_author` holds to be an author answered
    "ok" on as the item stands: the answer of theirs that counts (`checking/store.counting_of`),
    their latest about the item as `now` gives its digest."""
    from manuscript_guard.checking.store import counting_of

    return frozenset(one.id for one in counting_of(decisions, now)
                     if one.status == OK and an_author(one.by))  # fmt: skip


def _with_passage(project: Project, keys: frozenset[str]) -> frozenset[str]:
    """The keys with a passage of a sentence that cites them, found in the work's stored
    source, or kept with a copy that is not on this computer (`NOT_HERE`)."""
    from manuscript_guard.checking.produce import cited_sentences
    from manuscript_guard.gates.passages import citing_documents
    from manuscript_guard.literature.away import away
    from manuscript_guard.literature.passages import NOT_HERE, VERIFIED, read_passages, survey

    passages, _report = read_passages(project.path("literature"))
    mine = tuple(passage for passage in passages if passage.citekey in keys)
    if not mine:
        return frozenset()
    sentences = cited_sentences(citing_documents(project))
    found = survey(project.path("literature") / "sources", sentences, mine, away(project).keys)
    return frozenset(checked.passage.citekey for checked in found.passages
                     if checked.found in (VERIFIED, NOT_HERE) and checked.sentences)  # fmt: skip
