"""What `--json` gives of a sentence made by `say`, and the sentence made from it again: shared
by the tests of the messages the plan's and the results' gates write."""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

from manuscript_guard.said import PLACE, made_of


def again(made: Any) -> str:
    """A sentence made again from what `--json` gives of it, as a front end makes it: one
    replacement in the pattern, a value that is a sentence made in its turn, a list said with
    commas."""
    if isinstance(made, list):
        return ", ".join(map(again, made))
    if not isinstance(made, dict):
        return str(made)

    def put(found) -> str:
        return found[0][0] if found[1] is None else again(made["values"][found[1]])

    return PLACE.sub(put, made["pattern"])


def told(said: str | None) -> dict[str, Any]:
    """What `--json` gives of a sentence, which says the whole of it."""
    made = json.loads(json.dumps(made_of(said)))
    assert made is not None and again(made) == said, said
    return made


def sentence(pattern: str) -> dict[str, Any]:
    """Words with no value in them, as `--json` gives them inside a sentence."""
    return {"pattern": pattern, "values": {}}


def leaves(made: Any) -> Iterator[str]:
    """Each value of a sentence that is no sentence itself, as it is shown."""
    if isinstance(made, dict):
        for value in made["values"].values():
            yield from leaves(value)
    elif isinstance(made, list):
        for value in made:
            yield from leaves(value)
    else:
        yield str(made)
