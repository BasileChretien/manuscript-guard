"""`review --ai-use --json`: what the records show of a model's work and what the authors declare,
as data, for a front end that shows them and asks the authors for the rest.

It says what `gates/ai_use.describe` prints, and what a person needs beside it to declare: every
kind of record there is, those that hold nothing too, so that a list of them is whole and one added
to the engine is on the page, with whether the statement names its models; who may declare; the
statement as the paper prints it, or why there is none; and where it stands in the text. What an
author typed under `ai_use` in another form than a declaration's is there as YAML reads it
(`unread`), and is never "nothing declared"; a record of the writing assistant's work that cannot be
gone by is named (`damaged`), with whether it is a later version's and whole. Its schema is
`contracts/schemas/ai-use.schema.json`.

An author who declares says that the records and what they add are the whole of it. `fingerprint`
stands for the records and what they were shown of `ai_use`: given to `declare ai-use --agreed`, it
writes nothing where either has changed since.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from manuscript_guard import __version__, statement
from manuscript_guard.contracts.project import Project
from manuscript_guard.gates import ai_use
from manuscript_guard.gates.ai_use import (
    KINDS,
    Work,
    damaged,
    declaration,
    every_work,
    unread,
)

SCHEMA = "manuscript-guard/ai-use/1"
#: What the use of a tool can be for, as a list to choose from says it.
OTHER = "something else"


def told(project: Project) -> dict[str, Any]:
    """The document."""
    from manuscript_guard.approvals import authors_of, name_of

    kinds, declares = _kinds(every_work(project)), _declares(declaration(project))
    left, broken = unread(project), _damaged(project)
    return {
        "schema": SCHEMA,
        "tool_version": __version__,
        "project": str(project.root),
        "kinds": kinds,
        "damaged": broken,
        "declaration": declares,
        "unread": left,
        "authors": [name for author in authors_of(project) if (name := name_of(author))],
        "purposes": [{"purpose": one, "says": statement._FOR.get(one, OTHER)}
                     for one in statement.PURPOSES],
        "statement": _statement(project),
        "fingerprint": _fingerprint(kinds, declares, left, broken),
    }  # fmt: skip


def as_json(project: Project) -> str:
    return json.dumps(told(project), indent=2, ensure_ascii=False)


def fingerprint(project: Project) -> str:
    """What stands for the records and what is under `ai_use` as they are now."""
    return _fingerprint(_kinds(every_work(project)), _declares(declaration(project)),
                        unread(project), _damaged(project))  # fmt: skip


def _fingerprint(kinds: list[dict[str, Any]], declares: dict[str, Any] | None,
                 left: list[str], broken: list[dict[str, Any]]) -> str:  # fmt: skip
    held = json.dumps([kinds, declares, left, broken], sort_keys=True, ensure_ascii=True)
    return hashlib.sha256(held.encode("ascii")).hexdigest()


def _kinds(works: list[Work]) -> list[dict[str, Any]]:
    return [{
        "kind": kind.name, "title": kind.title, "did": kind.did,
        "in_statement": kind.name not in ai_use.NOT_NEEDED,
        "records": [{
            "provider": work.provider, "model": work.model, "reported": work.reported,
            "record": work.record, "number": work.number, "on": work.on, "taken": work.taken,
            "assistant": _assistant(work),
        } for work in works if work.did == kind.did],
    } for kind in KINDS]  # fmt: skip


def _assistant(work: Work) -> dict[str, Any] | None:
    """What came of a conversation with the writing assistant, in numbers: the text of a change is
    in its record, and in none of what a front end is told."""
    one = work.assisted
    return None if one is None else {
        "answered": list(one.answered), "purposes": list(one.purposes), "as_proposed": one.whole,
        "in_part": one.in_part, "changed": one.changed, "refused": one.refused,
        "unfinished": one.unfinished,
    }  # fmt: skip


def _damaged(project: Project) -> list[dict[str, Any]]:
    return [{"record": _named(project, found.path), "why": str(found.why), "later": found.later}
            for found in damaged(project)]  # fmt: skip


def _text(value: object) -> str | None:
    """A field of the block as text: one that is no text, in a block its schema refuses, as YAML
    read it."""
    return None if value is None else str(value)


def _declares(block: dict | None) -> dict[str, Any] | None:
    """The declaration, and None for what has no list of uses: that is no declaration, and an empty
    list would say that there was none."""
    uses = block.get("uses") if block is not None else None
    if block is None or not isinstance(uses, list):
        return None
    return {
        "declared_by": _text(block.get("declared_by")),
        "declared_on": _text(block.get("declared_on")),
        "reviewed": block.get("reviewed") is True,
        "uses": [{key: _text(use.get(key)) for key in ("tool", "provider", "purpose", "what")}
                 for use in uses if isinstance(use, dict)],
    }  # fmt: skip


def _statement(project: Project) -> dict[str, Any]:
    from manuscript_guard.text.reader import LATEX, manuscript_format

    made = statement.ai_use_statement(project)
    latex = manuscript_format(project.path("manuscript")) == LATEX
    return {
        "text": None if made.why else made.plain,
        "why": str(made.why) or None,
        "written": f"\\mg{{{statement.REF}}}" if latex else f"{{{{{statement.REF}}}}}",
        "placed_in": [_named(project, path) for path in statement.placed_in(project)],
    }


def _named(project: Project, path: Path) -> str:
    inside = path.is_relative_to(project.root)
    return path.relative_to(project.root).as_posix() if inside else path.as_posix()


__all__ = ["SCHEMA", "as_json", "fingerprint", "told"]
