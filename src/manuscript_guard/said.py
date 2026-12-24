"""A sentence that keeps what it was made of: its pattern, and the values in it.

A finding says its message and its hint in English. A front end in another language looks a
translation up by the pattern, and puts the values in it, without reading the English
(stage E3 of the desktop app; Basile, 2026-12-20). So a message with values is written

    say("{count} numbers of {file} are bound to nothing", count=len(left), file=path.name)

and is, wherever a string is used, the English it was before: what the commands print, and the
keys of the findings (`keys.SCHEME`), do not change.

A pattern holds `{name}` for each value, and `{{` or `}}` for a brace, and nothing else: a
front end fills it in with one replacement. A value is a number, a text as it is shown, a
sentence of its own made by `say`, for words a translation has to change too
(`kind=say("figure")`), or a list of these, said with commas. Where the words change with a
number, there is a pattern for each, since a language may not make a plural with a letter:

    say("{count} row is empty" if count == 1 else "{count} rows are empty", count=count)

A text given as a value is the author's or a file's, shown as it is and never looked up. So a
word of ours that stands in one is a sentence too: `say("a table")`, or `ours(text)` for one
that is not written where it is put in, a field of `data/*.yaml` (`shipped.FIELDS`) or another
finding's message. Where one pattern is said in two senses, `say("high", "a picture's height")`
says which.

`tools/finding_patterns.py` lists every pattern of the package in `data/finding_patterns.json`,
read from the source, so a pattern is written where `say` is called and never put together.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from operator import is_
from pathlib import PurePath
from typing import Any

#: A value's place in a pattern, or a brace of the text.
PLACE = re.compile(r"\{\{|\}\}|\{([a-z_][a-z0-9_]*)\}")


class Said(str):
    """A sentence, with its `pattern` and its `values`: a string wherever one is used. `sense`
    says which is meant of a pattern that has two, and is empty for any other."""

    pattern: str
    values: dict[str, Any]
    sense: str

    def __new__(cls, said: str, pattern: str, values: dict[str, Any], sense: str = "") -> Said:
        made = super().__new__(cls, said)
        made.pattern = pattern
        made.values = values
        made.sense = sense
        return made

    def __getnewargs__(self) -> tuple[Any, ...]:  # type: ignore[override]
        # So that a copy, or a pickle, keeps what the sentence was made of.
        return str(self), self.pattern, self.values, self.sense


def say(pattern: str, sense: str = "", /, **values: Any) -> Said:
    """The sentence `pattern` makes with `values`. A call that chooses between two patterns
    gives the values of both, and the sentence keeps those its own pattern names. `sense` is
    given where the package says the pattern in two senses, and then by each call
    (`tools/finding_patterns.py` holds them to it)."""
    named = {found[1] for found in PLACE.finditer(pattern)}
    own = {name: value for name, value in values.items() if name in named}
    return Said(filled(pattern, own), pattern, own, sense)


def doubled(text: str) -> str:
    """A text with no value, as a pattern: its braces doubled."""
    return text.replace("{", "{{").replace("}", "}}")


def ours(text: str) -> Said:
    """A text of ours as the sentence it is, for one read from the package's data or made
    elsewhere: put in another as a plain text, it would be taken for the author's. One made by
    `say` stays as it is."""
    return text if isinstance(text, Said) else Said(text, doubled(text), {})


def anded(parts: Sequence[str]) -> str:
    """The parts with "and" between them, each a place of its own for a translation's word.

    Joined in halves, so that hundreds of parts nest a few levels deep and not hundreds: each
    level is an object within an object in what `--json` writes."""
    if len(parts) < 2:
        return parts[0] if parts else ""
    half = len(parts) // 2
    return say("{first} and {rest}", first=anded(parts[:half]), rest=anded(parts[half:]))


def ored(parts: Sequence[str]) -> str:
    """The same with "or"."""
    if len(parts) < 2:
        return parts[0] if parts else ""
    half = len(parts) // 2
    return say("{first} or {rest}", first=ored(parts[:half]), rest=ored(parts[half:]))


def in_turn(parts: Sequence[str]) -> str:
    """The parts with a semicolon between them, each kept as the sentence it is, joined in
    halves as `anded` joins them."""
    if len(parts) < 2:
        return parts[0] if parts else ""
    half = len(parts) // 2
    return say("{first}; {rest}", first=in_turn(parts[:half]), rest=in_turn(parts[half:]))


def filled(pattern: str, values: dict[str, Any]) -> str:
    """`pattern` with each value in its place. A name it has no value for is an error of the
    call's, which `tests/test_finding_patterns.py` finds in the source of every call."""

    def put(found: re.Match[str]) -> str:
        name = found[1]
        return found[0][0] if name is None else _shown(values[name])

    return PLACE.sub(put, pattern)


def _shown(value: Any) -> str:
    return ", ".join(map(str, value)) if isinstance(value, (list, tuple)) else str(value)


def made_of(said: str | None) -> dict[str, Any] | None:
    """A sentence's pattern and values, for `--json`; None for a text with no values, which is
    its own pattern, unless it has a sense to say."""
    return _made(said) if isinstance(said, Said) and (said.values or said.sense) else None


def with_said(out: dict[str, Any]) -> dict[str, Any]:
    """A finding as `--json` gives it, or one a finding lists, with what its message and its
    hint were made of under `said`, where either has values."""
    made = {name: made_of(out.get(name)) for name in ("message", "hint")}
    if not any(made.values()):
        return out
    return {**out, "said": {name: what for name, what in made.items() if what}}


def _made(said: Said) -> dict[str, Any]:
    """The same of a sentence inside another, where one with no values says it is a sentence to
    translate, and not a text to show as it is."""
    return {"pattern": said.pattern, **({"sense": said.sense} if said.sense else {}),
            "values": {name: _plain(value) for name, value in said.values.items()}}  # fmt: skip


def _plain(value: Any) -> Any:
    if isinstance(value, Said):
        return _made(value)
    if isinstance(value, (list, tuple)):
        return [_plain(one) for one in value]
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value
    return str(value)


def reworded(said: str, change: Callable[[str], str]) -> str:
    """What `change` makes of `said`, with its pattern where the change is in its values alone:
    a key withheld from a value, a binding in one written as LaTeX writes it. Where the change
    is in the pattern's own words, or shows only in the whole sentence, as a password after
    the word "password", what comes back is the text alone, with no pattern and no values."""
    shown = change(str(said))
    if shown == said:
        return said
    if not isinstance(said, Said):
        return shown
    values = {name: _changed(value, change) for name, value in said.values.items()}
    again = filled(said.pattern, values)
    return Said(again, said.pattern, values, said.sense) if again == shown else shown


def revalued(said: Said, change: Callable[[str], str]) -> Said:
    """`said` with `change` made in each of its values, read by itself and not in the words
    the pattern puts around it, a sentence inside it after its own values: `said` itself where
    none changes."""
    values = {name: _each(value, change) for name, value in said.values.items()}
    if all(values[name] is value for name, value in said.values.items()):
        return said
    return Said(filled(said.pattern, values), said.pattern, values, said.sense)


def _each(value: Any, change: Callable[[str], str]) -> Any:
    if isinstance(value, (list, tuple)):
        listed = [_each(one, change) for one in value]
        return value if all(map(is_, listed, value)) else listed
    if isinstance(value, Said):
        return change(revalued(value, change))
    if isinstance(value, PurePath):
        now = change(str(value))
        return value if now == str(value) else now
    return change(value) if isinstance(value, str) else value


def _changed(value: Any, change: Callable[[str], str]) -> Any:
    if isinstance(value, (list, tuple)):
        return [_changed(one, change) for one in value]
    if isinstance(value, (str, PurePath)):
        return reworded(value if isinstance(value, str) else str(value), change)
    return value


__all__ = [
    "PLACE",
    "Said",
    "anded",
    "doubled",
    "filled",
    "in_turn",
    "made_of",
    "ored",
    "ours",
    "revalued",
    "reworded",
    "say",
    "with_said",
]
