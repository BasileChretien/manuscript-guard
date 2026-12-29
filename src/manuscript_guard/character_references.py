"""The character references of a text from outside, `&amp;` and `&#8722;`, whatever their length.

`html.unescape` asks Python for the number of one, and so does `HTMLParser`; Python refuses a
number of more than 4,300 digits with a bare ValueError, where a browser reads it. So a web page, a
registry's title, a publisher's proof or somebody's paper that held one stopped the command that
read it (the review of #1310). `tests/test_character_references.py` holds every reader to this.
"""

from __future__ import annotations

import html
import re

#: A reference by a number of more digits than any character's takes.
_LONG = re.compile(r"&#([0-9]{100,})")


def shortened(text: str) -> str:
    """`text` with each long reference written as a short one of the same character, for an
    `HTMLParser`: without the zeros it begins with, and by its first digits alone, which are past
    the last character as the whole is."""
    return _LONG.sub(lambda found: "&#" + (found.group(1).lstrip("0")[:8] or "0"), text)


def unescaped(text: str) -> str:
    """`text` with each reference read as `html.unescape` reads it, whatever its length."""
    return html.unescape(shortened(text))
