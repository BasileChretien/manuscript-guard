"""The journal's rules and what is known of each, for a program to read: `journal --json`.

It gives the journal, its pages as they are stored, each rule with its state, its value, its words
and where they stand on the page with the page's text around them (`journal_rules`), and the rules
under `manual:`, which no check reads, with what models proposed from the pages
(`journal_proposals`). `contracts/schemas/journal-rules.schema.json` describes it.

`journal --begin`, `--add`, `--store`, `--confirm`, `--no-rule`, `--take-out` and `--propose` print
the same object with `--json`, as it is once they are done, with what they wrote or why they wrote
nothing. Only `--propose --dry-run` has an object of its own, of what would be sent (`Told.says`).
`Told` keeps the two. What G4 finds of the profile is not in it: `check` says that.
"""

from __future__ import annotations

import contextlib
import json
import sys
from argparse import Namespace
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from manuscript_guard.contracts import ContractError
from manuscript_guard.contracts._schema import read_structured, validate
from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import lines_withheld
from manuscript_guard.gates.journal import available_profiles, profile_path
from manuscript_guard.gates.journal_quotes import Page, page_digest
from manuscript_guard.journal_rules import Place, Proposed, Read, Rule, read

if TYPE_CHECKING:
    from manuscript_guard.journal_proposals import Reading

SCHEMA = "manuscript-guard/journal-rules/1"

#: Why the command stopped.
NO_PROJECT = "project"
OPTIONS = "options"
NO_JOURNAL = "no-journal"
PROFILE = "profile"
PAGE = "page"
ALREADY = "already-there"
ANOTHER = "another-page"
REFUSED = "refused"
NOT_WRITTEN = "not-written"
UNEXPECTED = "unexpected"
#: What of a rule that a person confirms is wrong (`journal_confirm`).
RULE, VALUE, WORDS, PERSON, CHANGED = "rule", "value", "quote", "person", "changed"
#: Why a model was not asked about the pages, or why its answer was not kept (`panel/journal.py`).
MODEL, ARTICLE, NOT_SENT, NO_ANSWER = "model", "article-type", "not-sent", "no-answer"
ERRORS = (NO_PROJECT, OPTIONS, NO_JOURNAL, PROFILE, PAGE, ALREADY, ANOTHER, REFUSED, NOT_WRITTEN,
          UNEXPECTED, RULE, VALUE, WORDS, PERSON, CHANGED, MODEL, ARTICLE, NOT_SENT,
          NO_ANSWER)  # fmt: skip

INSTRUCTIONS, FURTHER, OWN = "instructions", "further", "own"


@dataclass
class Told:
    """One `journal`, as it tells what it does."""

    project: Project | None = None
    #: The journal the answer is about: the target, or the one just begun.
    slug: str | None = None
    #: What was written, a `profile`, a `page` or a `reading`, and where.
    wrote: list[tuple[str, Path]] = field(default_factory=list)
    error: tuple[str, str] | None = None
    #: An object that `--json` prints in the place of the rules.
    says: dict[str, Any] | None = None
    #: The exit status, once it has ended.
    status: int | None = None

    def refused(self, code: str, says: str) -> int:
        """Nothing is done, for this reason, which is said here. The exit status."""
        print(f"manuscript-guard: {says}", file=sys.stderr)
        self.error = (code, says)
        return 2


@dataclass(frozen=True)
class Profile:
    """The profile of a journal: what it holds, or why nothing of it is read."""

    slug: str
    path: Path
    held: dict | None
    why: str | None


def profile_of(project: Project, slug: str | None) -> Profile | None:
    """The journal's profile, read and held to its schema; None where the project has none."""
    path = profile_path(project, slug) if slug else None
    if path is None:
        return None
    try:
        held = read_structured(path)
    except ContractError as exc:
        return Profile(str(slug), path, None, str(exc))
    wrong = validate(held, "journal", path)
    if not wrong.ok or not isinstance(held, dict):
        said = [str(finding.message) for finding in wrong.findings] or ["it holds no rules"]
        return Profile(str(slug), path, None, "; ".join(said))
    return Profile(str(slug), path, held, None)


def answered(args: Namespace, command: Callable[[Namespace, Told], int]) -> int:
    """Run `command`, and with `--json` print what it told as one object, on every exit but a
    command line it could not read. Its sentences then go to standard error."""
    told = Told()
    as_asked = getattr(args, "json", False)
    aside = contextlib.redirect_stdout(sys.stderr) if as_asked else contextlib.nullcontext()
    try:
        with aside:
            told.status = command(args, told)
    except BrokenPipeError:
        raise
    except Exception as exc:
        # `cli.main` says it, and ends with 2.
        told.status, told.error = 2, _why(exc, told)
        if as_asked:
            print(as_json(told))
        raise
    if as_asked:
        print(as_json(told))
    return told.status


def _why(exc: Exception, told: Told) -> tuple[str, str]:
    if isinstance(exc, ContractError):
        return NO_PROJECT if told.project is None else NOT_WRITTEN, str(exc)
    return UNEXPECTED, f"{type(exc).__name__}: {exc}"


def document(told: Told) -> dict[str, Any]:
    """The journal and its rules as `journal --json` says them."""
    project = told.project
    profile = profile_of(project, told.slug) if project is not None else None
    held = profile.held if profile is not None else None
    found = read(project, profile.slug, held) if held is not None else Read((), (), ())
    return {
        "schema": SCHEMA,
        "ok": told.status == 0,
        "target_journal": str(project.target_journal)
        if project is not None and project.target_journal else None,
        "available": available_profiles(project) if project is not None else [],
        "profile": _profile(project, profile),
        "pages": [_page(project, page, text) for page, text in found.pages],
        "rules": [_rule(project, one) for one in found.rules],
        "manual": [{"rule": one.key, **_words(project, one)} for one in found.manual],
        "readings": [_reading(project, one) for one in found.readings],
        "proposed_manual": [_proposed(project, one) for one in found.for_manual],
        "wrote": [{"what": what, "path": _where(project, path)} for what, path in told.wrote],
        "error": None if told.error is None
        else {"code": told.error[0], "says": lines_withheld(told.error[1])},
    }  # fmt: skip


def _profile(project: Project | None, profile: Profile | None) -> dict[str, Any] | None:
    if profile is None:
        return None
    held = profile.held or {}
    return {
        "slug": profile.slug,
        "path": _where(project, profile.path),
        "why_unread": lines_withheld(profile.why) if profile.why else None,
        **{name: held.get(name)
           for name in ("name", "publisher", "article_type", "source_url", "retrieved_on")},
    }  # fmt: skip


def _page(project: Project | None, page: Page, text: str | None) -> dict[str, Any]:
    digest = page_digest(text) if text is not None else None
    recorded = [one for _name, one in page.recorded]
    return {
        "path": _where(project, page.path),
        "kind": INSTRUCTIONS if page.instructions else FURTHER if page.further else OWN,
        "blocks": [] if page.instructions else list(page.blocks),
        "source_url": page.url,
        "retrieved_on": page.read_on,
        "sha256": digest,
        "lines": None if text is None else text.count("\n") + (not text.endswith("\n")),
        "as_recorded": None if digest is None else all(one == digest for one in recorded),
    }


def _rule(project: Project | None, rule: Rule) -> dict[str, Any]:
    word = rule.word
    return {
        "rule": rule.key,
        "asked": rule.asked,
        "state": rule.state,
        "value": rule.value,
        "sha256": rule.digest,
        **_words(project, rule),
        "person": None if word is None
        else {"says": word.says, "by": word.by, "on": word.on, "stands": word.stands,
              "of": word.of},
        "proposals": [_proposed(project, one) for one in rule.proposals],
    }  # fmt: skip


def _proposed(project: Project | None, one: Proposed) -> dict[str, Any]:
    held = one.proposal.held
    return {
        "value": held.value,
        "sha256": held.digest,
        "quote": held.quote,
        "left_out": list(held.left_out),
        "places": [_place(project, place) for place in one.places],
        "times": one.times,
        "readings": [_where(project, reading.path) for reading in one.proposal.readings],
    }


def _reading(project: Project | None, one: Reading) -> dict[str, Any]:
    from manuscript_guard.journal_proposals import REASONS

    return {
        "path": _where(project, one.path),
        "why_unread": lines_withheld(one.why) if one.why else None,
        "reader": one.reader,
        "read_on": one.on,
        "article_type": one.article_type,
        "old": one.old,
        "proposals": len(one.holds),
        "refused": [{"why": why, "says": REASONS[why], "times": times}
                    for why, times in one.refused],
    }  # fmt: skip


def _words(project: Project | None, rule: Rule) -> dict[str, Any]:
    return {"quote": rule.quote, "places": [_place(project, one) for one in rule.places],
            "times": rule.times}  # fmt: skip


def _place(project: Project | None, place: Place) -> dict[str, Any]:
    return {"page": _where(project, place.page.path), "line": place.line,
            "last_line": place.last_line, "before": place.before, "words": place.words,
            "after": place.after}  # fmt: skip


def _where(project: Project | None, path: Path) -> str:
    """The path from the project's root, or whole where it is outside it."""
    inside = project is not None and path.is_relative_to(project.root)
    return path.relative_to(project.root).as_posix() if inside else path.as_posix()


def as_json(told: Told) -> str:
    """What `journal --json` prints. In ASCII, for the reason `Report.to_json` gives."""
    said = told.says if told.says is not None and told.status == 0 else document(told)
    return json.dumps(said, indent=2, ensure_ascii=True)
