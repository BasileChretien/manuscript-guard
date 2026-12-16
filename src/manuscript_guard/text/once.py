"""Reading the same text once in one run.

Every gate reads the manuscript for itself: where its listings are, its comments, its
front matter, its headings, its bindings. Each asks the same few functions of the same
text. On a paper of 540 KB, `check` called `fenced_spans` 487 times on 16 texts and `mask`
19 times on 4, and spent forty of its ninety seconds on answers it had already given.

Inside `texts_once` a function marked `read_once` answers each set of arguments once and
gives the same answer when asked again. What it learnt ends with the block, as
`digests.digests_once` forgets its digests: the next run, a test's stand-in for a rule, or a
long-lived process, reads afresh. Outside a block the function is called as written.
"""

from __future__ import annotations

import contextlib
import contextvars
import functools
from collections.abc import Callable, Iterator
from typing import Any, TypeVar

#: How many answers a function keeps in one run before it forgets its oldest. A run asks
#: each of at most a few hundred texts (the manuscript, its supplement, the pieces cut from
#: them): the bound is there for a caller that asks of thousands, whose texts would
#: otherwise all stay in memory until the run ends.
KEPT = 256

_Function = TypeVar("_Function", bound=Callable[..., Any])

#: The answers of the run being made, by function and arguments; None outside one.
_RUN: contextvars.ContextVar[dict[Callable, dict[tuple, Any]] | None] = (
    contextvars.ContextVar("manuscript_guard_run_texts", default=None))  # fmt: skip


@contextlib.contextmanager
def texts_once() -> Iterator[None]:
    """Answer each `read_once` function once for each set of arguments until the block
    ends: one run of the gates, one audit, one comparison. A block inside another is part
    of it. Usable as a decorator: `@texts_once()`."""
    if _RUN.get() is not None:
        yield
        return
    token = _RUN.set({})
    try:
        yield
    finally:
        _RUN.reset(token)


def read_once(function: _Function) -> _Function:
    """Mark a function of text whose answer depends on its arguments alone, to be answered
    once for each set of them inside `texts_once`.

    The answer is kept as given, and a list in it is handed out as a copy each time, so a
    caller that sorts or extends what it was given changes nobody else's. What the lists hold
    must not be changed in place: frozen dataclasses, tuples, numbers and strings. A list among
    the arguments counts by what it holds, and every argument by its type too; an argument that
    cannot be hashed calls the function as written.
    """

    @functools.wraps(function)
    def answered(*args: Any, **kwargs: Any) -> Any:
        run = _RUN.get()
        if run is None:
            return function(*args, **kwargs)
        try:
            key = (_frozen(args), _frozen(tuple(sorted(kwargs.items()))))
            hash(key)
        except TypeError:
            return function(*args, **kwargs)
        kept = run.setdefault(function, {})
        if key in kept:
            return _fresh(kept[key])
        answer = function(*args, **kwargs)
        if len(kept) >= KEPT:
            del kept[next(iter(kept))]
        kept[key] = answer
        return _fresh(answer)

    return answered  # type: ignore[return-value]


def _frozen(value: Any) -> Any:
    """`value` as a key: a list or tuple as the tuple of what it holds, and anything else with
    its type, so that nothing is taken for another value equal to it: a list for a tuple, a
    subclass of str (`blocks.Unprinted`) for a str, True for 1."""
    if isinstance(value, list | tuple):
        return (type(value), tuple(_frozen(item) for item in value))
    return (type(value), value)


def _fresh(answer: Any) -> Any:
    """The answer to hand out: a copy of a list, and of each list directly in a tuple."""
    if isinstance(answer, list):
        return list(answer)
    if type(answer) is tuple and any(isinstance(item, list) for item in answer):
        return tuple(list(item) if isinstance(item, list) else item for item in answer)
    return answer
