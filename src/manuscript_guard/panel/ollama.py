"""Where each model of the Ollama on this machine runs, asked of that Ollama.

Ollama serves its cloud models at the address of those it runs here, and passes what they are
sent on to its own servers. It names them `-cloud`, but a copy (`ollama cp gpt-oss:120b-cloud
mine`), or a model made from one with a Modelfile, takes any name and is passed on all the same.
Ollama keeps where each one runs, and says it in its list of models (`GET /api/tags`): a row with
`remote_host` and `remote_model` is of a model that runs there. A model named as Ollama names its
cloud's is passed on whatever the list says, so its name is enough (`providers.passed_to`). The
same row says what a model can do, tools among it, which the assistant needs (`panel.assistant`).

**The question sends nothing of the paper**, not even the name of a model, and it goes to the
built-in Ollama's address on this machine and no other: a provider the author adds is never
asked. It is asked by a command that says where the panel goes, before it says it, or by `sign`
where the data custodian restricts that, and only where `review.models` lists a model whose name
does not say it. `check` never asks: what it says does not depend on the computer it is run on.

**What is not said is not known.** Where Ollama does not answer within `PATIENCE`, does not list
the model, or says something that cannot be read, the model is never taken to stay here.
"""

from __future__ import annotations

import json
import os
import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import TypeVar
from urllib.parse import urlsplit

from manuscript_guard import __version__
from manuscript_guard.panel.client import HttpRequest, TransportError, default_transport
from manuscript_guard.panel.providers import (
    NOT_ASKED,
    PRESETS,
    Model,
    Place,
    of_ollama,
    passed_on,
    plain_host,
)

#: How long a question may take in all, in seconds. Where nothing listens at the address the system
#: says so, on Windows in about four, so this is for an Ollama that is there and slow: one took 31
#: to say what a model holds whose file nothing had opened that day.
PATIENCE = 60.0
#: Set to anything but an empty string, Ollama is not asked, as if it were off. For a run that
#: must not depend on the machine it is on: the test suite sets it.
NO_OLLAMA = "MANUSCRIPT_GUARD_NO_OLLAMA"

NO_ANSWER = "Ollama did not answer"
SWITCHED_OFF = f"Ollama was not asked, since {NO_OLLAMA} is set"
NOT_LISTED = "Ollama does not list it"
UNREADABLE = "what Ollama says of it cannot be read"

_T = TypeVar("_T")

#: What Ollama leaves out of a name: its own registry, its own models, and the last version.
_REGISTRY = ("registry.ollama.ai", "library")
_TAG = "latest"
#: The end of a name that asks for a model that runs here, which Ollama takes off it. It refuses
#: a model that is passed on under such a name, so what it says of the rest of the name holds.
_LOCAL = ":local"


def located(models: Sequence[Model]) -> tuple[Model, ...]:
    """The same models, each with where it runs. Ollama is asked once, or not at all."""
    if not any(_to_ask(model) for model in models):
        return tuple(models)
    said = listed()
    return tuple(
        replace(model, place=_place(model.name, said)) if _to_ask(model) else model
        for model in models
    )


def _to_ask(model: Model) -> bool:
    """Whether where a model runs is for Ollama to say, and it has not been asked yet."""
    return of_ollama(model) and not passed_on(model) and model.place == NOT_ASKED


def _place(name: str, said: dict[str, Place] | str) -> Place:
    if isinstance(said, str):
        return Place(unknown=said)
    found = said.get(_full(name)) or said.get(_full(name.removesuffix(_LOCAL)))
    return found or Place(unknown=NOT_LISTED)


def _full(name: str) -> str:
    """A model's whole name, as Ollama reads one: with what is left out of it, in any case."""
    path, colon, tag = name.rpartition(":")
    if not colon or "/" in tag:
        path, tag = name, _TAG
    parts = path.split("/")
    return "/".join([*_REGISTRY[: max(0, 3 - len(parts))], *parts]).lower() + f":{tag.lower()}"


def listed() -> dict[str, Place] | str:
    """Where each model runs that Ollama lists, by its whole name, or why it did not say."""
    found = rows()
    return found if isinstance(found, str) else {full: row.place for full, row in found.items()}


@dataclass(frozen=True)
class Row:
    """A model in Ollama's list: its name as Ollama writes it, where it runs, the digest of its
    files, and whether it writes text. None where the list does not say one."""

    name: str
    place: Place
    digest: str | None
    writes: bool | None


def rows() -> dict[str, Row] | str:
    """The models that Ollama lists, by their whole names, or why it did not say."""
    document = asked("/api/tags")
    if isinstance(document, str):
        return document
    listing = document.get("models")
    if not isinstance(listing, list):
        return NO_ANSWER
    found: dict[str, Row] = {}
    for row in listing:
        name = row.get("name") if isinstance(row, dict) else None
        if not isinstance(name, str):
            continue
        said, digest = _said(row), row.get("digest")
        # Of two rows of one name, the one that does not stay is believed.
        if said != Place() or _full(name) not in found:
            found[_full(name)] = Row(name, said, digest if isinstance(digest, str) else None,
                                     _can(row, "completion"))  # fmt: skip
    return found


def row_of(name: str, found: Mapping[str, _T]) -> _T | None:
    """What `found` holds of the model that `name` names, as Ollama reads a name."""
    return found.get(_full(name)) or found.get(_full(name.removesuffix(_LOCAL)))


def asked(path: str, question: Mapping[str, object] | None = None) -> dict | str:
    """What Ollama answers at `path` to a question that holds nothing of a paper, or why there is
    no answer."""
    if os.environ.get(NO_OLLAMA):
        return SWITCHED_OFF
    try:
        document = json.loads(_answer(path, question) or b"")
    except (ValueError, RecursionError):
        return NO_ANSWER
    return document if isinstance(document, dict) else NO_ANSWER


def _said(row: dict) -> Place:
    """Where a row of the list says that its model runs. Any program can stand at Ollama's
    address, and the host is printed, so it is taken only as an address writes one."""
    host, model = row.get("remote_host"), row.get("remote_model")
    if host in (None, "") and model in (None, ""):
        return Place(tools=_tools(row))
    try:
        found = urlsplit(host).hostname if isinstance(host, str) and host.isprintable() else None
    except ValueError:
        found = None
    if found and plain_host(found):
        return Place(passed_to=found, tools=_tools(row), remote=(str(host), str(model)))
    return Place(unknown=UNREADABLE)


def _tools(row: dict) -> bool | None:
    """Whether a row says that its model can use tools. An Ollama from before it said what a
    model can do lists nothing, which is no answer."""
    return _can(row, "tools")


def _can(row: dict, what: str) -> bool | None:
    can = row.get("capabilities")
    return what in can if isinstance(can, list) and can else None


def address() -> str:
    """Where the Ollama of this computer is asked."""
    at = urlsplit(PRESETS["ollama"].base_url)
    return f"{at.scheme}://{at.netloc}"


def _answer(path: str = "/api/tags", question: Mapping[str, object] | None = None) -> bytes | None:
    """The body of Ollama's answer, or None where it gave none in time.

    `urllib` limits each step, the two addresses of `localhost` and each read among them, and
    not their sum, so the whole is waited for beside it.
    """
    request = HttpRequest(
        address() + path,
        {"User-Agent": f"manuscript-guard/{__version__}", "Content-Type": "application/json"},
        b"" if question is None else json.dumps(question).encode("utf-8"),
        method="GET" if question is None else "POST",
    )
    bodies: list[bytes] = []

    def ask() -> None:
        try:
            response = default_transport(request, PATIENCE)
        except TransportError:
            return
        if response.status == 200:
            bodies.append(response.body)

    worker = threading.Thread(target=ask, name="manuscript-guard-ollama", daemon=True)
    worker.start()
    worker.join(PATIENCE)
    return bodies[0] if bodies else None


__all__ = [
    "NOT_LISTED",
    "NO_ANSWER",
    "NO_OLLAMA",
    "PATIENCE",
    "SWITCHED_OFF",
    "UNREADABLE",
    "Row",
    "address",
    "asked",
    "listed",
    "located",
    "row_of",
    "rows",
]
