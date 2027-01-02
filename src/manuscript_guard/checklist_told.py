"""`checklist --json`: each reporting guideline the paper follows, its items in the guideline's
own words, and what the paper answers to each.

It says what `check` says of them (G5), from the same place (`gates.reporting.read_checklist`), at
the stage the paper is at, and writes nothing. Its schema is
`contracts/schemas/checklist.schema.json`.

Each item has a `fingerprint`, which stands for what a person was shown of it: the item as it is
published and the answer there was. Given back with their answer (`checklist --item --agreed`),
nothing is written where either has changed since, so that nobody writes over an answer given
meanwhile.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Protocol

from manuscript_guard import __version__
from manuscript_guard.approvals_told import as_json, given_as_findings
from manuscript_guard.contracts._schema import ContractError
from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import Finding, Report
from manuscript_guard.gates.reporting import (
    NOT_RETRIEVED,
    UNREADABLE,
    Checklist,
    Item,
    Reading,
    completion_path,
    of_the_choice,
    read_checklist,
    recipe_names,
    recipe_says,
    superseded_by,
)
from manuscript_guard.policy import apply_stage, resolve_stage
from manuscript_guard.said import say

SCHEMA = "manuscript-guard/checklist/1"
#: What a guideline's list is: a reporting checklist, or a scale an editor scores.
GUIDELINE, SCALE = "guideline", "scale"
#: What is said of a guideline as its own document says it.
_ABOUT = ("long_name", "version", "applies_to", "source_url", "retrieved_on", "licence")
#: What its recipe says of it too, for a person who is asked whether to fetch it.
_BEFORE = ("source_url", "licence")


class Written(Protocol):
    """What `checklist_answer.answer` says of an answer it wrote."""

    changed: bool
    instead: dict[str, str] | None


def told(
    project: Project, namespace: dict | None, results, *, name: str | None = None,
    item: str | None = None, written: Written | None = None,
) -> dict[str, Any]:  # fmt: skip
    """The document: of the guidelines `paper.yaml` names, or of `name` alone, and of its `item`
    alone where one is named. `written` is what was just done to that item's answer."""
    stage = resolve_stage(project, None, False)
    reading = Reading(project, namespace, results, stage)
    names = [str(one) for one in project.reporting_guidelines] if name is None else [name]
    found = [_read(project, one, reading) for one in names]
    items = [[one for one in checklist.items if item in (None, one.published["id"])]
             for checklist in found]  # fmt: skip
    choice = of_the_choice(project).findings if name is None else ()
    groups = [choice, *(one.findings for one in found),
              *(one.findings for held in items for one in held)]  # fmt: skip
    said = iter(given_as_findings([_at(stage, group) for group in groups]))
    of_all, of_each = next(said), [next(said) for _one in found]
    done = {} if written is None else {
        "written": {"changed": written.changed, "instead": None if written.instead is None else {
            key: written.instead.get(key) for key in ("where", "quote", "not_applicable")}}}
    return {
        "schema": SCHEMA,
        "tool_version": __version__,
        "project": str(project.root),
        "stage": stage,
        "findings": of_all,
        "checklists": [
            {**_guideline(project, checklist), "findings": findings,
             "items": [_item(checklist.name, one, next(said)) for one in held]}
            for checklist, findings, held in zip(found, of_each, items, strict=True)
        ],
        **done,
    }  # fmt: skip


def fingerprint_of(name: str, item: Item) -> str:
    """What stands for an item as a person would be shown it now."""
    held = [name, item.published, item.answer]
    text = json.dumps(held, sort_keys=True, ensure_ascii=True, default=str)
    return hashlib.sha256(text.encode("ascii")).hexdigest()


def _at(stage: str, findings: tuple[Finding, ...]) -> tuple[Finding, ...]:
    """The findings as `check` gives them at the paper's stage."""
    return apply_stage(Report(findings), stage)[0].findings


def _read(project: Project, name: str, reading: Reading) -> Checklist:
    """`read_checklist`, and a file of one guideline that is no YAML said of that one: the others
    are read."""
    try:
        return read_checklist(project, name, reading)
    except ContractError as exc:
        return Checklist(name, UNREADABLE, findings=(Finding(
            gate="G5", code="schema-violation", path=completion_path(project, name), message=say(
                "the {name} checklist cannot be read: {why}", name=name, why=str(exc))),
        ))  # fmt: skip


def _guideline(project: Project, one: Checklist) -> dict[str, Any]:
    published = one.published or {}
    elsewhere = one.state == NOT_RETRIEVED
    recipe = recipe_says(project, one.name) if elsewhere else {}
    about = {key: recipe.get(key) for key in _BEFORE} if elsewhere else published
    return {
        "name": one.name,
        **{key: _text(about.get(key)) for key in _ABOUT},
        "download_url": _text(recipe.get("download_url")),
        "kind": SCALE if published.get("kind") == SCALE else GUIDELINE,
        "superseded_by": superseded_by(project, one.name),
        "state": one.state,
        "can_fetch": elsewhere and one.name in recipe_names(project),
        "file": None if elsewhere
        else completion_path(project, one.name).relative_to(project.root).as_posix(),
    }  # fmt: skip


def _text(value: Any) -> str | None:
    said = "" if value is None else str(value).strip()
    return said or None


def _item(name: str, one: Item, findings: list[dict[str, Any]]) -> dict[str, Any]:
    published, answer = one.published, one.answer or {}
    return {
        "id": published["id"],
        "section": _text(published.get("section")),
        "topic": published["topic"],
        "text": published["text"],
        "applies_to": list(published.get("applies_to") or ()),
        "clarification": _text(published.get("clarification")),
        "options": [{"score": option["score"], "statement": option["statement"]}
                    for option in published.get("options") or ()],
        "state": one.state,
        **{key: _text(answer.get(key)) for key in ("where", "quote", "not_applicable", "note")},
        "findings": findings,
        "fingerprint": fingerprint_of(name, one),
    }  # fmt: skip


__all__ = ["SCHEMA", "as_json", "fingerprint_of", "told"]
