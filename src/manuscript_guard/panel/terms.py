"""What each built-in provider's own pages say it does with what the panel sends it.

The toolkit sets none of it and cannot hold a provider to it. It is written down, with the day it
was read and the pages it was read on, so that a front end can put it before the person who
decides whether an unpublished manuscript goes there (`panel.as_data`). A provider the author adds
has none here: only they can know what they agreed to. The data is `data/provider_terms.yaml`.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

from manuscript_guard.panel.providers import Model, Provider, is_ollama_s, passed_to, untold
from manuscript_guard.shipped import shipped_yaml

DATA = Path(__file__).resolve().parent.parent / "data" / "provider_terms.yaml"


@lru_cache(maxsize=1)
def recorded() -> dict[str, Any]:
    return shipped_yaml(DATA)


def terms_of(provider: Provider, *, passed_on: bool = False) -> dict[str, Any] | None:
    """What is recorded of `provider`, or with `passed_on` of whom a server on this machine
    passes its calls on to. None where nothing is: a provider the author added, whatever its
    name."""
    if not provider.builtin:
        return None
    document = recorded()
    found = document["passed_on" if passed_on else "providers"].get(provider.name)
    if found is None:
        return None
    return {**found, "mind": found.get("mind"), "read": document["read"].isoformat()}


def terms_for(model: Model) -> dict[str, Any] | None:
    """The terms of who reads what `model` is sent: where a server here passes it on, or may
    for all that is known, of whom it passes it to. None where nothing is recorded of them, as
    of a host that Ollama passes a model on to and that is not Ollama's."""
    host = passed_to(model)
    if host is not None and not is_ollama_s(host):
        return None
    return terms_of(model.provider, passed_on=bool(host or untold(model)))


__all__ = ["DATA", "recorded", "terms_for", "terms_of"]
