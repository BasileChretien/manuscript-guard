"""A citation key as pandoc reads one after its `@`: the one grammar the readers share.

A key is plain, a letter and then the characters a key may hold, or braced, pandoc's
`@{doi:10.1016/S0140-6736(20)30183-5}`. Measured with pandoc 3.9.0.2 (2026-12-15, `-t json`):

- a plain key ends at the first character it may not hold, so a DOI with a bracket in it is
  cut there, `@doi:10.1016/S0140-6736` and "(20)30183-5" printed as text;
- a braced key is everything between its braces, `;`, `<`, `>`, `]` and a stop at its end
  included, and the braces are no part of it; a brace inside it, one deep, is part of it,
  `@{a{b}c}` the key `a{b}c`;
- a braced key that holds white space is no key, `@{a b}` printed as it stands;
- a full stop, comma, semicolon or colon after a plain key is the sentence's, as
  `zotero/citations.py` has always read it.

The pattern was written in nine modules, each with its own idea of where a key ends, and none
but the Word round trip and the build's `_unread_keys` read braces (DESIGN.md, "A work cited
by its identifier is looked up, and its entry written from the answer"). Here, and not under
`zotero/`, because masking imports it and `zotero/__init__.py` loads the Zotero client.
"""

from __future__ import annotations

#: A plain key: a letter, then what a key may hold. Pandoc reads one that opens with a digit
#: or an underscore too; the readers here do not (`build.document._unread_keys` says so).
PLAIN = r"[A-Za-z][\w:.#$%&+?<>~/-]*"
#: A braced key, with its braces: no white space, and braces inside it one deep.
BRACED = r"\{(?:[^\s{}]|\{[^\s{}]*\})+\}"
#: Either, braced first: a plain key cannot open with a brace, so the order costs nothing.
KEY = rf"(?:{BRACED}|{PLAIN})"
#: What ends a sentence and is no part of a plain key written before it.
_TRAILING = ".,;:"


def unbraced(written: str) -> str:
    """A match of `KEY` without the braces of the braced form, and as it is otherwise: for a
    reader that takes the marks after a plain key off in its own way, or not at all."""
    return written[1:-1] if is_braced(written) else written


def key_of(written: str) -> str:
    """The key a match of `KEY` names: a braced one without its braces and as written inside
    them, a plain one without the stop, comma, semicolon or colon after it."""
    return unbraced(written) if is_braced(written) else written.rstrip(_TRAILING)


def is_braced(written: str) -> bool:
    """Whether a match of `KEY` is the braced form."""
    return written.startswith("{") and written.endswith("}")


__all__ = ["BRACED", "KEY", "PLAIN", "is_braced", "key_of", "unbraced"]
