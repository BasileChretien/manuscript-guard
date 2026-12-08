"""An article's entry whose journal is abbreviated with stops, "Int. J. Pest Manage. 67,
20-31.", or whose DOI is typed after its pages, "67, 20-31. doi: 10.1080/a" (Basile,
2026-12-08, "Both readings"; 746 of the 1,301 entries not sorted in the lists by author and
year of the reading measure's 200 PDFs).

Such an entry is given as the closed forms that end with a volume and its pages read one
(`by_title._by_volume_and_pages`, `by_title._by_volume_and_a_comma`): without the DOI, and
without the stops of its journal. The journal is what stands between the first stop that may
end a title and the volume, where that is a journal's words by their shape and holds a stop.
A title that goes on after a short form's stop, "enterica ser. Typhimurium", is read by
none. Nothing else is changed, and those forms hold the rest: one stop between the title and the
journal, the authors, and what is no journal.
"""

from __future__ import annotations

import re

from manuscript_guard.auditing import volume_colon, volume_year
from manuscript_guard.auditing.volume_colon import _DOI, _TITLE_END

#: A DOI typed after an entry's pages, "doi: 10.1080/a" or "DOI 10.1080/a", with the stop
#: before it and up to the entry's end. A line's end may have cut it in two (`_DOI`).
_TYPED = re.compile(rf"(?<=[\w)])\.?\s+(?:doi|DOI)\s?:?\s?{_DOI}\s*$")
#: A stop of an abbreviation in a journal's name.
_STOP = re.compile(r"\.")
#: A short form a title goes on after, "enterica ser. Typhimurium" or "Bacillus sp. nov.": its
#: stop ends no title, so that the name after it opens no journal.
_GOES_ON = frozenset({"ser", "sp", "spp", "ssp", "subsp", "var", "cv", "pv", "f", "nov", "gen",
                      "str", "cf", "ca", "approx", "incl", "resp", "etc", "al"})  # fmt: skip


def without(text: str) -> str | None:
    """`text` without the DOI typed after its pages and without the stops of its journal's
    abbreviations, where it then ends with a volume and its pages; or None where it has
    neither, or ends otherwise."""
    bare = _TYPED.sub(".", text)
    for comma in (True, False):
        found = volume_colon.end(bare, year=False, comma=comma)
        if found is None:
            continue
        plain = _unstopped(bare, found.journal)
        if plain is not None:
            return plain
        return bare if bare != text else None
    return None


def _unstopped(text: str, end: int) -> str | None:
    """`text` with the journal that ends at `end` written with no stop, or None where no
    journal with a stop stands there: the words after the first stop that may end a title,
    which are a journal's by their shape (`volume_year.names_a_journal`) and no part of a
    series alone (`volume_colon.a_part`). None too where that stop follows a short form a
    title goes on after (`_GOES_ON`)."""
    for stop in _TITLE_END.finditer(text, 0, end):
        journal = text[stop.end():end].strip()
        if not _STOP.search(journal) or not volume_year.names_a_journal(journal):
            continue
        before = text[:stop.start()].split()
        if volume_colon.a_part(journal) or (before and before[-1].strip("(") in _GOES_ON):
            return None
        return f"{text[:stop.end()]} {_STOP.sub('', journal)}{text[end:]}"
    return None


__all__ = ["without"]
