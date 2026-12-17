"""What arXiv, Open Library and Wikimedia's Citoid say of one arXiv identifier or ISBN, read
into a lookup record's terms, under the statuses of `lookup/sources.py`.

The shapes were read from live answers on 2026-12-15 and 2026-12-16 (DESIGN.md, "A work
cited by its identifier is looked up, and its entry written from the answer"):
* arXiv's API answers Atom XML, and for an identifier it does not know HTTP 200 with
  `opensearch:totalResults` 0.
* Open Library answers a JSON object keyed `ISBN:<isbn>`, and `{}` for an ISBN it does not
  hold.
* Citoid answers a list of Zotero items, and for an ISBN no catalogue it reads holds, HTTP 404
  with `{"error": "Unable to retrieve data from ISBN <isbn>"}`.

Neither catalogue is an authority: for a made-up ISBN, Open Library answered a test record
and Citoid an unrelated book. So an ISBN is held as confirmed only where both have it and
their titles agree (`literature/written.unconfirmed`).
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote

from manuscript_guard.literature import names
from manuscript_guard.lookup.http import Request, Response, user_agent
from manuscript_guard.lookup.sources import (
    ABSENT,
    FOUND,
    REFUSED,
    SHAPE,
    Ask,
    _ask,
    _authors,
    _json,
    _kept,
    _listed,
    _status_only,
    _text,
    unresolvable,
)
from manuscript_guard.safexml import UnsafeDocument, parse_xml

_ATOM = "{http://www.w3.org/2005/Atom}"
_SEARCH = "{http://a9.com/-/spec/opensearch/1.1/}"
_ARXIV = "{http://arxiv.org/schemas/atom}"
#: Citoid's words for an ISBN that no catalogue it reads holds.
_NOT_HELD = "Unable to retrieve data from ISBN"


def headers() -> dict[str, str]:
    """The tool's name and the project's address, which Wikimedia's policy asks a client to
    send; never the author's."""
    from manuscript_guard.software import URL

    return {"User-Agent": f"{user_agent(None)} ({URL})"}


def without_version(identifier: str) -> str:
    """An arXiv identifier without the version it may name: "1706.03762v2" as "1706.03762"."""
    return re.sub(r"v\d+$", "", identifier)


# --------------------------------------------------------------------------------- arXiv


def arxiv(identifier: str, ask: Ask, base: str) -> dict[str, Any]:
    """arXiv's API, `?id_list=<id>`, for an identifier DataCite does not know yet: a paper of
    the last day or two. It is asked with the version where the key names one."""
    answer = _ask(ask, Request(base, {"id_list": identifier}, headers=headers()))
    if isinstance(answer, dict):
        return answer
    said = _status_only(answer)
    if said:
        return said
    try:
        root = parse_xml(answer.body, what="arXiv's answer")
    except UnsafeDocument:
        return unresolvable(SHAPE)
    total = (root.findtext(f"{_SEARCH}totalResults") or "").strip()
    entries = root.findall(f"{_ATOM}entry")
    if root.tag != f"{_ATOM}feed" or not total.isdigit():
        return unresolvable(SHAPE)
    if total == "0" and not entries:
        return {"status": ABSENT}
    if len(entries) != 1:
        return unresolvable(SHAPE)
    return _arxiv_entry(identifier, entries[0])


def _arxiv_entry(identifier: str, entry: Any) -> dict[str, Any]:
    # An identifier arXiv cannot read comes back as an entry whose id is an error's address.
    named = re.fullmatch(r"https?://arxiv\.org/abs/(.+)", (entry.findtext(f"{_ATOM}id") or "")
                         .strip())  # fmt: skip
    title = _text(entry.findtext(f"{_ATOM}title"))
    if named is None or title is None:
        return unresolvable(SHAPE)
    answered = named.group(1)
    if without_version(answered) != without_version(identifier):
        return {"status": REFUSED, "why": f"arXiv answered for another identifier, {answered}"}
    people = [a.findtext(f"{_ATOM}name") for a in entry.findall(f"{_ATOM}author")]
    return {
        "status": FOUND,
        **_kept(
            {
                "id": answered,
                "title": title,
                "authors": _authors([names.displayed(p) for p in people if p and p.strip()]),
                "published": _day(entry.findtext(f"{_ATOM}published")),
                "updated": _day(entry.findtext(f"{_ATOM}updated")),
                # The DOI of the version a journal published, where the authors gave it.
                "published_as": (_text(entry.findtext(f"{_ARXIV}doi")) or "").lower(),
            }
        ),
    }


def _day(written: str | None) -> str | None:
    found = re.match(r"\s*(\d{4}-\d{2}-\d{2})", written or "")
    return found.group(1) if found else None


# --------------------------------------------------------------------------- Open Library


def open_library(isbn: str, ask: Ask, base: str) -> dict[str, Any]:
    """Open Library's books API, `?bibkeys=ISBN:<isbn>&format=json&jscmd=data`."""
    request = Request(base, {"bibkeys": f"ISBN:{isbn}", "format": "json", "jscmd": "data"},
                      headers=headers())  # fmt: skip
    answer = _ask(ask, request)
    if isinstance(answer, dict):
        return answer
    said = _status_only(answer)
    if said:
        return said
    data = _json(answer)
    if not isinstance(data, dict):
        return unresolvable(SHAPE)
    if not data:
        return {"status": ABSENT}
    book = data.get(f"ISBN:{isbn}")
    if len(data) != 1 or not isinstance(book, dict) or _text(book.get("title")) is None:
        return unresolvable(SHAPE)
    people = [a.get("name") for a in _listed(book.get("authors")) if isinstance(a, dict)]
    return {
        "status": FOUND,
        **_kept(
            {
                "title": _text(book.get("title")),
                "subtitle": _text(book.get("subtitle")),
                "authors": _authors([names.displayed(p) for p in people
                                     if isinstance(p, str) and p.strip()]),  # fmt: skip
                "publisher": _first_name(book.get("publishers")),
                "place": _first_name(book.get("publish_places")),
                "year": _year_in(book.get("publish_date")),
            }
        ),
    }


def _first_name(listed: Any) -> str | None:
    return _text([one.get("name") for one in _listed(listed) if isinstance(one, dict)])


def _year_in(written: Any) -> int | None:
    """The year of a date a catalogue writes as it likes: "2009", "March 2009", "c2009"; and
    none of "0000" or "1/1/0001", which a record cannot hold."""
    found = re.search(r"(?<!\d)([1-9]\d{3})(?!\d)", written) if isinstance(written, str) else None
    return int(found.group(1)) if found else None


# --------------------------------------------------------------------------------- Citoid


def citoid(isbn: str, ask: Ask, base: str) -> dict[str, Any]:
    """Citoid's `/data/citation/mediawiki/<isbn>`: the first of the Zotero items it reads
    from a library catalogue (the Library of Congress or K10plus, for instance)."""
    answer = _ask(ask, Request(base + quote(isbn, safe=""), headers=headers()))
    if isinstance(answer, dict):
        return answer
    if answer.status == 404:
        return {"status": ABSENT} if _not_held(answer) else unresolvable("HTTP 404")
    said = _status_only(answer)
    if said:
        return said
    data = _json(answer)
    items = [one for one in _listed(data) if isinstance(one, dict)]
    if not items or _text(items[0].get("title")) is None:
        return unresolvable(SHAPE)
    item = items[0]
    return {
        "status": FOUND,
        **_kept(
            {
                "type": _text(item.get("itemType")),
                "title": _text(item.get("title")),
                "authors": _authors([names.citoid(p) for p in _listed(item.get("author"))]),
                "editors": _authors([names.citoid(p) for p in _listed(item.get("editor"))]),
                "publisher": _text(item.get("publisher")),
                "place": _text(item.get("place")),
                "edition": _text(item.get("edition")),
                "year": _year_in(item.get("date")),
                "catalogue": _text(item.get("libraryCatalog")),
            }
        ),
    }


def _not_held(answer: Response) -> bool:
    said = _json(answer)
    return isinstance(said, dict) and _NOT_HELD in str(said.get("error", ""))


__all__ = ["arxiv", "citoid", "headers", "open_library", "without_version"]
