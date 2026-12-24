"""The keys a front end gives to one job, and to no other.

A key of the person's (a model provider's, for the review panel) is read from the environment at
the terminal. A front end that keeps the key itself, the desktop app in the system's own store,
cannot put it there: `serve`'s environment is every job's, and the environment of a job that runs
an analysis is that analysis's. So `run` takes `keys`, and `serve` hands them to the one job over
its standard input, before anything else is on it, and then closes it (`serve.jobs`).

Each is for one address, and is read for a provider at that address alone: a variable's name is
not enough, since `paper.yaml` can name any address for a provider it adds, two of them under one
variable, and Moonshot's two services share one.

They are in no environment and on no command line, which other programs of the same person can
read, and a program the job starts inherits nothing of them. The job takes them as it starts
(`streams.utf8_when_piped`) and holds them here, where `panel.providers` looks before the
environment, and `diagnostics.scrub` knows them for secrets.

`Withheld` and `Keys` print as what they are and never as what they hold: a library that logs a
request it refused logs `params`, and `params` holds these.

Imported by `streams` for a job that is given keys, so it imports nothing of the tool's.
"""

from __future__ import annotations

import contextlib
import json
import sys
from collections.abc import Iterable
from typing import Any, BinaryIO

#: A shorter value is not looked for in a text: "test" or "none", which some servers on a
#: person's own machine are given for a key, would be taken out of words.
SHORTEST = 6


class Withheld:
    """What a request gave as its keys, before it is read: anything, printed as nothing."""

    __slots__ = ("given",)

    def __init__(self, given: Any) -> None:
        self.given = given

    def __repr__(self) -> str:
        return "<withheld>"


class Keys:
    """Keys, each by the variable it is read from at the terminal and the address it is for."""

    __slots__ = ("_held",)

    def __init__(self, held: Iterable[tuple[str, str, str]] = ()) -> None:
        self._held = {(variable, address): key for variable, address, key in held}

    def at(self, variable: str, address: str) -> str | None:
        """The key given for `variable` at `address`, and for no other address."""
        return self._held.get((variable, address))

    def __len__(self) -> int:
        return len(self._held)

    def __repr__(self) -> str:
        if not self._held:
            return "<no keys>"
        return f"<withheld: {', '.join(variable for variable, _address in self._held)}>"

    def _spellings(self) -> list[tuple[str, str]]:
        """Each key as it may stand in a text, and as JSON writes it, longest first."""
        found = {}
        for (name, _address), key in self._held.items():
            if len(key) >= SHORTEST:
                found[key] = found[json.dumps(key)[1:-1]] = f"<SECRET:{name}>"
        return sorted(found.items(), key=lambda pair: -len(pair[0]))

    @property
    def longest(self) -> int:
        """The most characters a key takes in a text, 0 where there is none to look for."""
        return max((len(spelt) for spelt, _label in self._spellings()), default=0)

    def out_of(self, text: str) -> str:
        """`text` with each key replaced by a label that names its variable."""
        for spelt, label in self._spellings():
            text = text.replace(spelt, label)
        return text

    def as_sent(self) -> bytes:
        """The keys as the job's standard input carries them."""
        return json.dumps([[*place, key] for place, key in self._held.items()]).encode("utf-8")


_held = Keys()


def held() -> Keys:
    """The keys this process was given as a job, none where it is not one that was."""
    return _held


def hold(keys: Keys) -> None:
    global _held
    _held = keys


def take(stream: BinaryIO | None) -> None:
    """Read the keys `serve` wrote on standard input, to its end. What cannot be read is no key:
    the command then says which variable is not set, as at the terminal."""
    if stream is None:
        return
    with contextlib.suppress(OSError, ValueError, TypeError):
        given = json.loads(stream.read())
        if all(isinstance(one, list) and all(isinstance(part, str) for part in one)
               for one in given):  # fmt: skip
            hold(Keys(given))


def close_to_others() -> None:
    """Keep this process's folder in `/proc` from the person's other programs, on Linux, where
    any of them can open `/proc/<pid>/fd/0` and read what waits there: a script `verify` runs
    could take a request, and its keys, out of `serve`'s standard input. A pipe has another end,
    in the process that writes to it, which nothing here can close: docs/serve.md asks a front end
    for a socket. It ends with this process and is not passed on to a program it starts.
    Elsewhere there is no such folder, and nothing is done."""
    if not sys.platform.startswith("linux"):
        return
    with contextlib.suppress(OSError, ImportError, AttributeError):
        import ctypes

        # prctl(PR_SET_DUMPABLE, 0), which man 2 prctl describes.
        ctypes.CDLL(None).prctl(4, 0, 0, 0, 0)
