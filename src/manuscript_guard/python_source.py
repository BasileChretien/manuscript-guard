"""Python code read by Python's own parser, for everything here that reads a script.

Code can nest deeper than the parser goes: each sign of `a - b - c - …`, each dot, call and
index of a chain, puts what is before it one level down. From Python 3.12 on that is an
exception, which 3.14 raises where the stack of the thread is full and not at a depth of its
own; so the levels are counted on every Python. Before 3.12, on Windows, some thirty thousand
levels run the process out of stack and end it, with nothing printed and nothing an `except`
could catch: `check` ended so on a script that added up that many names, and all of `serve`
would.

How deep a script goes is not worked out from its text. That was tried, and each reading of it
missed a form the parser takes (`True + True + …`, a chain in brackets inside another). But
every level of a chain needs a sign of its own, so their number is never under the depth, and a
script is parsed in a thread whose stack holds that many levels. What nests by a word, as
`not not …` and `elif`, the parser counts itself, afresh for each f-string in another: some
thirty thousand levels at most, which that stack holds besides. Code nested too deep is refused
with `SyntaxError`, as code with a mistake in it is, which every reader answers already.
"""

from __future__ import annotations

import ast
import re
import sys
import threading
from collections.abc import Callable
from functools import partial

_ENDS_THE_PROCESS = sys.version_info < (3, 12)
#: The signs one of which each level needs. The point of a decimal is none, and data is full
#: of them; no name begins with a digit.
_SIGN = re.compile(r"[-+*/%@&|^<>(\[]|\.(?!\d)")
#: A name of over a hundred parts, `import a.b.c…`. On every Python the parser joins the name anew
#: at each dot and keeps each one, ten gigabytes for 200,000 characters.
_PART = r"[^\s.\\!\"#$%&'()*+,\-/:;<=>?@\[\]^`{|}~]"
_LONG_NAME = re.compile(rf"(?<!{_PART})(?<!{_PART}\.)(?:(?!\d){_PART}+[\s\\]*\.[\s\\]*){{100}}")
#: What is said of code nested past that.
TOO_DEEP = "nested deeper than Python's parser goes"
#: The levels past which a script is refused, whatever the Python: a third of what ends the
#: process. Python 3.12 and 3.13 refuse one before that, of themselves.
DEEPEST = 10_000
_MB = 1 << 20
#: The stack a level is given, in bytes, where it was seen to take 80 at most; what is given for
#: the words that nest; and the most in all, since Windows makes no thread with 256 MB.
_LEVEL, _BESIDES, _LARGEST = 256, 32 * _MB, 255 * _MB
#: How large the next thread's stack is, is one setting of the whole process.
_SETTING = threading.Lock()


def parsed(code: str, mode: str = "exec") -> ast.AST:
    """The tree of `code`, or `SyntaxError` where it is no Python or nests deeper than the
    parser goes. `ValueError` is the parser's own, for a character no code can hold."""
    parse = partial(ast.parse, code, mode=mode)
    try:
        if code.count(".") >= 100 and _LONG_NAME.search(code):
            raise RecursionError
        stack = len(_SIGN.findall(code)) * _LEVEL + _BESIDES
        tree = _with_stack(stack, parse) if _ENDS_THE_PROCESS else parse()
        if _levels(tree) > DEEPEST:
            raise RecursionError
        return tree
    except (RecursionError, MemoryError):
        raise SyntaxError(TOO_DEEP) from None


def _with_stack(size: int, work: Callable[[], ast.AST]) -> ast.AST:
    """What `work` gives, done in a thread with a stack of `size` bytes."""
    if size > _LARGEST:
        raise RecursionError
    done: list[ast.AST] = []
    failed: list[BaseException] = []

    def run() -> None:
        try:
            done.append(work())
        except BaseException as error:  # noqa: BLE001 - raised again below
            failed.append(error)

    thread = threading.Thread(target=run, daemon=True)
    with _SETTING:
        before = threading.stack_size()
        try:
            threading.stack_size((size // _MB + 1) * _MB)
            thread.start()
        except (RuntimeError, ValueError, OverflowError):  # the system has no such stack to give
            raise RecursionError from None
        finally:
            threading.stack_size(before)
    thread.join()
    if failed:
        raise failed[0]
    return done[0]


def _levels(tree: ast.AST) -> int:
    """How deep `tree` goes, counted a level at a time: a call for each would be too deep too."""
    levels, here = 0, [tree]
    while here:
        levels += 1
        here = [below for node in here for below in ast.iter_child_nodes(node)]
    return levels


__all__ = ["DEEPEST", "parsed"]
