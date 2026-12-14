"""A word as it is typed after a flag in a command a message prints.

A printed command is copied into a shell nobody chose: bash, PowerShell or cmd. A word goes
bare where each passes it on as typed, and between double quotes where each takes it so. For
any other word no one form is read alike by the three, and `word` says so (F15 of the
Known-gaps triage). Bash's quoting was printed there, which cmd does not take and, for a
word with an apostrophe, PowerShell does not read; the caller now prints a word that needs
no quoting in its place, as `gates.review.reading_word` prints the name a reading is filed
under.
"""

from __future__ import annotations

import re

#: A word bash, PowerShell and cmd each pass on as typed. Not one that opens with `@`,
#: which PowerShell reads as a splat and passes nothing of, nor one with a `%`, which
#: cmd fills in between two of them (round 1 of #1040).
_BARE = re.compile(r"(?!@)[A-Za-z0-9_.,:/@+=-]+")
#: What bash or PowerShell acts on between double quotes: both on `$` and a backtick,
#: bash on a backslash and `!`, and each on the quote itself, which PowerShell also reads
#: in its curved forms. A `%` is not here: only cmd acts on it, and only between two.
_ACTS_IN_DOUBLE = frozenset(
    '"$`\\!\N{LEFT DOUBLE QUOTATION MARK}'
    "\N{RIGHT DOUBLE QUOTATION MARK}\N{DOUBLE LOW-9 QUOTATION MARK}"
)


def word(text: str) -> str | None:
    """`text` as one word of a command that bash, PowerShell and cmd all read as `text`, or
    None where there is none.

    Bare where each shell passes it on as typed; otherwise between double quotes, which all
    three take, where nothing in it acts there: a space, an apostrophe, one `%`, an `@` in
    front, and one `!` at the end, which bash leaves before the closing quote. None for a
    word that holds anything else that acts there, two `%`, between which cmd fills in a
    variable it knows, or a character that does not print, such as a line break, which ends
    cmd's command.
    """
    if _BARE.fullmatch(text):
        return text
    inside = text[:-1] if text.endswith("!") else text
    if _ACTS_IN_DOUBLE & set(inside) or text.count("%") > 1 or not text.isprintable():
        return None
    return f'"{text}"'
