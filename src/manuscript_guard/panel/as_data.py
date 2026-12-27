"""`review --providers --json` and `review --run --dry-run --json`: what the two print, as data.

A front end puts the question to the person itself: what is sent, to whom, how much and on what
terms. So the second says what `plan.describe` says, from the same plan, with what
`data/provider_terms.yaml` records of each provider's terms, which the printed statement leaves to
docs/review-panel.md. Each document names its schema, in `contracts/schemas/`.

The person's yes is to what they were shown, and the run is another process that makes the plan
again. `fingerprint` stands for every request in it: given to `review --run --yes --agreed`, the
run sends nothing where a request has changed since.

A key is never here: its variable's name, and whether it holds one.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from manuscript_guard import __version__
from manuscript_guard.contracts.project import Project
from manuscript_guard.panel.plan import (
    AS_TEXT,
    CHARS_PER_TOKEN,
    Plan,
    dry_run_dir,
    passed_on_calls,
    reply_lines,
    usable,
    where_it_goes,
    where_one_goes,
)
from manuscript_guard.panel.prompt import FROM_PANEL, FROM_PAPER, NOT_SENT, NOT_SENT_DESIGN
from manuscript_guard.panel.providers import Model, Provider, key_is_set, passed_on, untold
from manuscript_guard.panel.terms import terms_for, terms_of

#: /2 of both: `goes` has the value `not-known`.
PROVIDERS = "manuscript-guard/review-providers/2"
SENDING = "manuscript-guard/review-sending/2"

#: Where a call goes: to somebody else, to a server on this machine, to one that is known to
#: pass it on, as Ollama does for its cloud models, or to an Ollama that has not said.
THIRD_PARTY, THIS_MACHINE, PASSED_ON = "third-party", "this-machine", "passed-on"
NOT_KNOWN = "not-known"


def goes(model: Model) -> str:
    if passed_on(model):
        return PASSED_ON
    if untold(model):
        return NOT_KNOWN
    return THIS_MACHINE if model.provider.local else THIRD_PARTY


def _key(provider: Provider, environ: Mapping[str, str] | None) -> dict[str, str] | None:
    state = key_is_set(provider, environ)
    if state is None:
        return None
    said = "unset" if not state else "set" if usable(provider, environ) else "unusable"
    return {"variable": provider.key_env or "", "state": said}


def _shown(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix() if path.is_relative_to(root) else path.as_posix()


def _written(document: dict[str, Any]) -> str:
    return json.dumps(document, indent=2, ensure_ascii=False)


def providers(project: Project | None, known: Mapping[str, Provider], models: Sequence[Model],
              environ: Mapping[str, str] | None = None) -> str:  # fmt: skip
    """Every provider there is here, and the models paper.yaml lists."""
    return _written({
        "schema": PROVIDERS,
        "tool_version": __version__,
        "project": None if project is None else str(project.root),
        "providers": [{
            "name": provider.name,
            "builtin": provider.builtin,
            "host": provider.host,
            "base_url": provider.base_url,
            "goes": THIS_MACHINE if provider.local else THIRD_PARTY,
            "key": _key(provider, environ),
            "terms": terms_of(provider),
            "terms_passed_on": terms_of(provider, passed_on=True),
        } for provider in known.values()],
        "models": [{
            "reader": model.reader,
            "provider": model.provider.name,
            "model": model.name,
            "goes": goes(model),
            "where": where_one_goes(model),
            "terms": terms_for(model),
        } for model in models],
    })  # fmt: skip


def _to(plan: Plan, provider: Provider, environ: Mapping[str, str] | None) -> dict[str, Any]:
    calls = [call for call in plan.calls if call.model.provider == provider]
    ways = {goes(call.model) for call in calls}
    rest = THIS_MACHINE if provider.local else THIRD_PARTY
    way = next((one for one in (PASSED_ON, NOT_KNOWN) if one in ways), rest)
    return {
        "provider": provider.name,
        "builtin": provider.builtin,
        "host": provider.host,
        "base_url": provider.base_url,
        "goes": way,
        "where": where_it_goes(plan, provider),
        "calls": len(calls),
        "calls_passed_on": len(passed_on_calls(plan, provider)),
        "bytes": sum(len(call.body) for call in calls),
        "key": _key(provider, environ),
        "terms": _terms(provider, [call.model for call in calls if goes(call.model) == way]),
    }


def _terms(provider: Provider, models: Sequence[Model]) -> dict[str, Any] | None:
    """The terms of who reads what these models are sent, all of which go one way: none where
    nothing is recorded of one of them, so that what is known of another is not taken for it."""
    each = [terms_for(model) for model in models] or [terms_of(provider)]
    return None if None in each else each[0]


def sending(plan: Plan, project: Project, *, stops: Sequence[str] = (),
            waiting: Sequence[tuple[str, str]] = (),
            environ: Mapping[str, str] | None = None) -> str:  # fmt: skip
    """What a run of `plan` would send, to whom, how much and on what terms. `stops` says why a
    run would send nothing, and `waiting` whom the panel names and the run would not ask."""
    material, folder = plan.material, dry_run_dir(plan, project)
    largest = max((len(call.body) for call in plan.calls), default=0)
    where = _shown(folder, project.root)
    return _written({
        "schema": SENDING,
        "tool_version": __version__,
        "project": str(project.root),
        "design": plan.design,
        "round": plan.round,
        "panel": {"path": _shown(plan.panel, project.root), "exists": plan.panel_exists},
        "reviewers": [
            {"id": one["id"], "role": str(one.get("role") or "")} for one in plan.reviewers
        ],
        "models": [model.reader for model in plan.models],
        "one_each": plan.one_each,
        "already_filed": plan.already_filed,
        "left_out": [{"reviewer": who, "reader": reader} for who, reader in plan.excluded],
        "waiting": [{"reviewer": who, "reader": reader} for who, reader in waiting],
        "sends": {
            "files": [{"name": sent.label, "note": sent.note} for sent in material.sent],
            "from_paper": FROM_PAPER,
            "from_panel": FROM_PANEL,
            "bindings_without_value": material.unrendered,
            "not_sent": list(NOT_SENT_DESIGN if plan.design else NOT_SENT),
        },
        "to": [_to(plan, provider, environ)
               for provider in dict.fromkeys(model.provider for model in plan.models)],
        "size": {
            "calls": len(plan.calls),
            "largest_bytes": largest,
            "largest_tokens": largest // CHARS_PER_TOKEN,
            "bytes": sum(len(call.body) for call in plan.calls),
        },
        "calls": [{
            "reviewer": call.reviewer,
            "reader": call.model.reader,
            "goes": goes(call.model),
            "bytes": len(call.body),
            "sha256": call.prompt_sha256,
            "file": f"{where}/{call.filename}.json",
        } for call in plan.calls],
        "as_text": f"{where}/{AS_TEXT}" if plan.calls else None,
        "reply": {
            "cap_tokens": plan.max_output_tokens,
            "wait_seconds": plan.timeout_seconds,
            "said": reply_lines(plan),
        },
        "stops": list(stops),
        "fingerprint": plan.fingerprint if plan.calls else None,
    })  # fmt: skip


__all__ = ["PROVIDERS", "SENDING", "goes", "providers", "sending"]
