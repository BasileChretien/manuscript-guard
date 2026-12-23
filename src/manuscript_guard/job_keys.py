"""The keys a front end gives to one job, and to no other.

A key of the person's (a model provider's, for the review panel) is read from the environment at
the terminal. A front end that keeps the key itself, the desktop app in the system's own store,
cannot put it there: `serve`'s environment is every job's, and the environment of a job that runs
an analysis is that analysis's. So `run` takes `keys`, and `serve` hands them to the one job over
its standard input, before anything else is on it, and then closes it (`serve.jobs`).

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
from collections import ChainMap
from collections.abc import Iterator, Mapping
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


class Keys(Mapping[str, str]):
    """Keys by the name of the variable each is read from at the terminal."""

    __slots__ = ("_held",)

    def __init__(self, held: Mapping[str, str] | None = None) -> None:
        self._held = dict(held or {})

    def __getitem__(self, name: str) -> str:
        return self._held[name]

    def __iter__(self) -> Iterator[str]:
        return iter(self._held)

    def __len__(self) -> int:
        return len(self._held)

    def __repr__(self) -> str:
        return f"<withheld: {', '.join(self._held)}>" if self._held else "<no keys>"

    def _spellings(self) -> list[tuple[str, str]]:
        """Each key as it may stand in a text, and as JSON writes it, longest first."""
        found = {}
        for name, key in self._held.items():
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
        return json.dumps(self._held).encode("utf-8")


_held = Keys()


def held() -> Keys:
    """The keys this process was given as a job, none where it is not one that was."""
    return _held


def hold(keys: Mapping[str, str]) -> None:
    global _held
    _held = Keys(keys)


def take(stream: BinaryIO | None) -> None:
    """Read the keys `serve` wrote on standard input, to its end. What cannot be read is no key:
    the command then says which variable is not set, as at the terminal."""
    if stream is None:
        return
    with contextlib.suppress(OSError, ValueError):
        given = json.loads(stream.read().decode("utf-8"))
        if isinstance(given, dict):
            hold({name: key for name, key in given.items() if isinstance(key, str)})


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


def over(environ: Mapping[str, str]) -> Mapping[str, str]:
    """`environ` with this job's keys before it: a key given for this job is the one it uses."""
    return ChainMap(_held, environ)  # type: ignore[arg-type]
