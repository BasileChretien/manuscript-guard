"""What pandoc gives as raw HTML, and whether a document without it lacks words.

Pandoc takes `<` right before a letter for a tag wherever a `>` comes after it, and a Word file
holds no tag: "where a<b and c>d" was printed "where ad". A tag that is one and nothing more,
`<sub>`, prints no word in HTML either, and is what an author types tags for.
"""

from __future__ import annotations

import re

#: The names of the tags a text is written with. A name alone between two signs that is none of
#: these is a word: "<mean>", and "<title>" or "<address>", where one is to be put.
_NAMES = (
    "a|abbr|b|bdi|bdo|big|blockquote|br|caption|center|cite|code|col|colgroup|dd|del|details|dfn"
    "|div|dl|dt|em|figcaption|figure|font|h[1-6]|hr|i|img|ins|kbd|li|mark|nobr|ol|p|pre|q|rp|rt"
    "|ruby|s|samp|section|small|span|strike|strong|sub|summary|sup|table|tbody|td|tfoot|th|thead"
    "|tr|tt|u|ul|var|wbr"
)
#: What a tag may say of itself with no value: `<details open>`. Any other name with none is a
#: word: "<b and c>".
_BARE = (
    "allowfullscreen|autoplay|compact|controls|disabled|hidden|loop|muted|noshade|nowrap|open"
    "|reversed"
)
#: What it says so too and is a word of a text besides, "a<b selected>": of a tag only where a
#: value in quotes stands in it, `<input type="checkbox" checked>`.
_TICKED = "checked|default|download|ismap|multiple|readonly|required|selected"
#: Without quotes a value holds `=` only in the query of an address, `<a href=page?a=b>`.
_VALUED = (
    r"[\w:.-]+\s*=\s*(?:\"[^\"]*\"|'[^']*'"
    r"|(?=[^\s\"'=<>`])[^\s\"'=<>`?]*(?:\?[^\s\"'<>`]*)?)"
)
_TAG = re.compile(
    rf"</[a-z][\w:-]*\s*>"
    rf"|<(?:(?:{_NAMES})(?:\s+(?:{_BARE}))*|[a-z][\w:-]*(?:\s+(?:{_BARE}))*\s+{_VALUED})"
    rf"(?:\s+(?:{_BARE}|{_VALUED}))*\s*/?>"
    rf"|<[a-z][\w:-]*(?=[^\"'<>]*=\s*[\"'])(?:\s+(?:{_BARE}|{_TICKED}|{_VALUED}))+\s*/?>",
    re.IGNORECASE,
)
_REMARKS = re.compile(r"(?:<!--(?:(?!-->).)*-->\s*)+", re.DOTALL)
#: What a browser reads and does not print.
_UNPRINTED = re.compile(
    r"<(?P<name>style|script)(?:\s[^<>]*)?>(?:(?!</(?P=name)).)*</(?P=name)\s*>",
    re.IGNORECASE | re.DOTALL,
)


def holds_words(raw: str) -> bool:
    """Whether `raw`, one piece that pandoc reads as HTML, may hold words of the text: all that is
    neither one tag alone, nor remarks, nor a style sheet or a script."""
    piece = raw.strip()
    return not any(kind.fullmatch(piece) for kind in (_TAG, _REMARKS, _UNPRINTED))
