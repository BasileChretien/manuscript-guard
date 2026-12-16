"""An identifier key: a citation key that is a work's DOI, PMID, arXiv identifier or ISBN,
`@doi:10.1038/nature12373`, as Manubot reads one (DESIGN.md, "A work cited by its identifier
is looked up, and its entry written from the answer").

What G7 can know of one without asking anyone: whether its identifier has the shape the
offline checks of `gates/identifiers.py` give an entry's, and whether a plain DOI key was cut
short where pandoc ends a plain key, `[@doi:10.1016/S0140-6736(20)30183-5]` read as the key
`doi:10.1016/S0140-6736` and "(20)30183-5" printed as text (pandoc 3.9.0.2, 2026-12-15).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from manuscript_guard.findings import Finding
from manuscript_guard.gates.identifiers import _ARXIV, _DOI, _PMID, isbn_valid
from manuscript_guard.zotero.citations import cited_as

GATE = "G7"

#: The prefixes of an identifier key, matched in any case, `DOI:` as `doi:`.
KINDS = ("doi", "pmid", "arxiv", "isbn")
_PREFIXED = re.compile(rf"(?i)({'|'.join(KINDS)}):(.*)", re.DOTALL)
#: What may follow a plain DOI key with no space and is the rest of its DOI, not the
#: sentence's: a round bracket, or a semicolon followed by more of it, as in a SICI DOI's
#: ".CO;2-E". A comma is a locator's (`[@key,p. 4]`) as often as a DOI's, and is left. A
#: square bracket ends what follows the key (`CitationUse.glued`).
_RUNS_ON = re.compile(r"\(|;[A-Za-z0-9]")
#: The marks after a key that are the sentence's.
_STOPS = ".,;:"
_WHAT_IS_WRONG = {
    "doi": 'has not the shape of a DOI, "10.", a registrant\'s number, "/" and a suffix',
    "pmid": "is not a number",
    "arxiv": 'has neither of its forms, "2101.01234" or "hep-th/9901001"',
    "isbn": "is not an ISBN-10 or ISBN-13 whose check digit adds up",
}


@dataclass(frozen=True)
class IdentifierKey:
    """The kind of an identifier key, in lower case, and its identifier as typed."""

    kind: str
    identifier: str


def identifier_key(citekey: str) -> IdentifierKey | None:
    """The identifier a key names, where it opens with one of the four prefixes and a colon."""
    found = _PREFIXED.fullmatch(citekey)
    if found is None:
        return None
    return IdentifierKey(found.group(1).lower(), found.group(2))


def malformed(key: IdentifierKey) -> str | None:
    """What is wrong with the key's identifier, by G7's offline checks, or None."""
    shaped = {
        "doi": lambda written: _DOI.fullmatch(written) is not None,
        "pmid": lambda written: _PMID.fullmatch(written) is not None,
        "arxiv": lambda written: _ARXIV.fullmatch(written) is not None,
        "isbn": isbn_valid,
    }[key.kind]
    return None if shaped(key.identifier) else _WHAT_IS_WRONG[key.kind]


def cut_short(citekey: str, glued: str) -> str | None:
    """The whole key a plain DOI key was cut from, where the text glued to it (`glued`, what
    `zotero.find_citations` read after the key with no space) is the rest of a DOI: a bracket
    or a semicolon and more. None for any other key, and for one that was not cut."""
    key = identifier_key(citekey)
    # The stops a plain key can hold come first, then the character that ended it.
    if key is None or key.kind != "doi" or _RUNS_ON.match(glued.lstrip(".:")) is None:
        return None
    return _balanced(citekey + glued)


def _balanced(written: str) -> str:
    """`written` without the stops after it, and without a closing bracket it never opened,
    the one round a narrative citation, "(see @doi:10.1/x(1)2)"."""
    whole = written.rstrip(_STOPS)
    for opening, closing in ("()", "[]"):
        while whole.endswith(closing) and whole.count(closing) > whole.count(opening):
            whole = whole[:-1].rstrip(_STOPS)
    return whole


def key_finding(use, known: frozenset[str] | set[str]) -> Finding | None:
    """What G7 says of a citation of an identifier key in place of `citation-unresolved`:
    a DOI key cut short, whatever the key resolves to, since the rest of the DOI is printed
    as text; and an identifier that fails the offline checks, where no entry is held under
    the key. A key with an entry of the author's is that entry's, and is checked as any
    other is. None for any other citation."""
    whole = cut_short(use.citekey, use.glued)
    if whole is not None:
        return Finding(
            gate=GATE,
            code="identifier-key-cut",
            message=f"{cited_as(use.citekey, use.raw)} is cut short: pandoc ends a key at "
            f"\"{use.glued.lstrip('.:')[:1]}\", and prints the rest of the DOI as text",
            path=use.path,
            line=use.line,
            hint=f"cite it in braces, @{{{whole}}}, which pandoc reads to the closing brace",
        )
    key = identifier_key(use.citekey)
    if key is None or use.citekey in known or (wrong := malformed(key)) is None:
        return None
    return Finding(
        gate=GATE,
        code="identifier-key-malformed",
        message=f"{cited_as(use.citekey, use.raw)} is cited by its {_NAMES[key.kind]}, and "
        f"\"{key.identifier}\" {wrong}",
        path=use.path,
        line=use.line,
        hint=f"write the {_NAMES[key.kind]} as the registry gives it, or cite the work under "
        "a key of references.bib",
    )


_NAMES = {"doi": "DOI", "pmid": "PMID", "arxiv": "arXiv identifier", "isbn": "ISBN"}

__all__ = ["KINDS", "IdentifierKey", "cut_short", "identifier_key", "key_finding",
           "malformed"]
