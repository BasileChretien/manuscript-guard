"""A word as it is typed after a flag in a command a message prints.

A printed command is copied into a shell nobody chose: bash, PowerShell or cmd. No quoting
is right in all three, so the plainest that works is taken (F15 of the Known-gaps triage).
"""

from __future__ import annotations

import re
import shlex

#: A word no shell reads anything into.
_BARE = re.compile(r"[A-Za-z0-9_.,:/@%+=-]+")
#: What a shell acts on between double quotes: bash and PowerShell on `$` and a backtick,
#: bash on a backslash and `!`, cmd on `%`, and each on the quote itself.
_ACTS_IN_DOUBLE = frozenset('"$' + "`\\!%")


def word(text: str) -> str:
    """`text` as one word of a command: bare where no shell reads anything into it; between
    double quotes, which bash, PowerShell and cmd all take, where nothing in it acts there
    (a space, an apostrophe); between single quotes, which bash and PowerShell take as
    written, where it holds no apostrophe; and otherwise as bash quotes it."""
    if _BARE.fullmatch(text) and "%" not in text:
        return text
    if not _ACTS_IN_DOUBLE & set(text):
        return f'"{text}"'
    if "'" not in text:
        return f"'{text}'"
    return shlex.quote(text)
