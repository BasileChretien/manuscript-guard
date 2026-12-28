"""The key taken out of words that come from outside, whole or in part.

A model is never sent the key, but a server between could repeat it, and a tool could read it in a
file of the paper's: an analysis script that holds the same one. What comes in is shown, recorded
and sent on, so `KEY_RUN` characters of the key in a row are put as `[key]` before anybody is told.
Fewer are not looked for: a key begins with its vendor's prefix, which is an ordinary word.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

#: As many characters of a key in a row as no word of a paper has. A key shorter than `KEY_LEAST`
#: is a word given to a server that asks for none, and is not looked for. As `panel.run` has them.
KEY_RUN, KEY_LEAST = 12, 8
IN_ITS_PLACE = "[key]"


class WithoutKey:
    """Takes the key out of words that come in pieces: what may be the start of it waits for the
    next piece, and `rest` gives what still waits at the end."""

    def __init__(self, key: str | None) -> None:
        self._key = key if key and len(key) >= KEY_LEAST else ""
        self._width = min(len(self._key), KEY_RUN)
        starts = range(len(self._key) - self._width + 1) if self._key else ()
        self._parts = frozenset(self._key[at : at + self._width] for at in starts)
        self._held = ""

    def take(self, words: str) -> str:
        if not self._key:
            return words
        held = self._held + words
        most = min(len(held), len(self._key))
        waits = next((n for n in range(most, 0, -1) if held[-n:] in self._key), 0)
        self._held = held[len(held) - waits :]
        return self.out_of(held[: len(held) - waits])

    def rest(self) -> str:
        held, self._held = self._held, ""
        return self.out_of(held)

    def out_of(self, words: str) -> str:
        """`words` with each run of the key's characters in them put as `[key]`."""
        found = sorted({at for part in self._parts for at in _places(words, part)})
        out, end = [], 0
        for at in found:
            if at > end or not out:
                out += [words[end:at], IN_ITS_PLACE]
            end = at + self._width
        return "".join([*out, words[end:]])

    def out_of_all(self, value: Any) -> Any:
        """The same of every text in a value that JSON can hold. One without the key comes back
        as it was: several providers refuse a reply that was changed."""
        if isinstance(value, str):
            return self.out_of(value)
        if isinstance(value, dict):
            return {self.out_of(str(name)): self.out_of_all(one) for name, one in value.items()}
        return [self.out_of_all(one) for one in value] if isinstance(value, list) else value


def _places(words: str, part: str) -> Iterator[int]:
    at = words.find(part)
    while at >= 0:
        yield at
        at = words.find(part, at + 1)


__all__ = ["IN_ITS_PLACE", "KEY_LEAST", "KEY_RUN", "WithoutKey"]
