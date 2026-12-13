"""A word as it is typed after a flag in a command a message prints.

A printed command is copied into a shell nobody chose: bash, PowerShell or cmd. No quoting
is right in all three, so the plainest that works is taken (F15 of the Known-gaps triage).
"""

from __future__ import annotations

import re
import shlex

#: A word bash, PowerShell and cmd each pass on as typed. Not one that opens with `@`,
#: which PowerShell reads as a splat and passes nothing of, nor one with a `%`, which
#: cmd fills in between two of them (round 1 of #1040).
_BARE = re.compile(r"(?!@)[A-Za-z0-9_.,:/@+=-]+")
#: What bash or PowerShell acts on between double quotes: both on `$` and a backtick,
#: bash on a backslash and `!`, and each on the quote itself. A `%` is not here: only
#: cmd acts on it, and cmd reads single quotes as letters of the word.
_ACTS_IN_DOUBLE = frozenset('"$' + "`\\!")


def word(text: str) -> str:
    """`text` as one word of a command: bare where each shell passes it on as typed;
    between double quotes, which bash, PowerShell and cmd all take, where nothing in it
    acts there for bash or PowerShell (a space, an apostrophe, a `%`, an `@` in front,
    and one `!` at the end, which bash leaves before the closing quote); between single
    quotes, which bash and PowerShell take as written and cmd does not, where it holds
    no apostrophe; and otherwise as bash quotes it."""
    if _BARE.fullmatch(text):
        return text
    inside = text[:-1] if text.endswith("!") else text
    if not _ACTS_IN_DOUBLE & set(inside):
        return f'"{text}"'
    if "'" not in text:
        return f"'{text}'"
    return shlex.quote(text)
