"""An article in the Brazilian standard's style (ABNT NBR 6023), "ALAHI, M. E. E. et al. Title.
Sensors, v. 23, n. 11, p. 5206, 2023.", read by a closed grammar of its end and of the people it
opens with (Basile, 2026-12-01). None is taken for one unless all its authors are read and it gives
a journal, a volume, then pages or an issue's number or both, and its year, and nothing after them
but an ISSN: a book in volumes, "Paris: Example, 1988. v. 13", a chapter, "In: ... 2015. v. 5, p.
247-348.", a law, "BRASIL. Lei ...", and a report, "v. 33, 08 2004", have no such end or no such
people.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_YEAR = r"(?:1[5-9]\d{2}|20\d{2})"
#: A capital, and a letter of a name in capitals: an accented one may have stayed small where a
#: program wrote the others in capitals, "JO\u00e3O" or "FRAN\u00e7A".
_CAPITAL = r"[^\W\d_a-z\u00df-\u00f6\u00f8-\u00ff]"
_IN_CAPITALS = r"[^\W\d_a-z]"
_NAME = rf"{_CAPITAL}(?:['\u2019-]?{_IN_CAPITALS})+"
_FAMILY = rf"{_NAME}(?:\s+{_NAME}){{0,2}}"
#: Initials, "M. E. E.", "P.-P." or "K. D. L. d.", whose last stands for a particle.
_INITIALS = rf"{_CAPITAL}\.(?:[\s-]?{_CAPITAL}\.|\s[a-z]\.(?=;|\s)){{0,5}}"
_PARTICLE = r"(?:de|da|do|dos|das|del|di|du|la|las|los|van|von|der|den|e|y)"
#: Given names in full, "Jo\u00e3o Carlos da", "Maria A." or "Ana-Maria", and no initial before
#: them: "J. Machado" may be an initial and a title's first word.
_WORD = rf"{_CAPITAL}[^\W\d_A-Z]+(?:['\u2019-]{_CAPITAL}?[^\W\d_A-Z]+)*"
_IN_FULL = rf"{_WORD}(?:\s(?:{_WORD}|{_PARTICLE})(?![\w'\u2019-])){{0,5}}"
#: A particle after initials, "SOUZA, J. da", which what ends a name follows.
_LAST = rf"(?:\s{_PARTICLE}){{1,2}}(?=[.;]|\s+et\s)"
_GIVEN = rf"(?:{_INITIALS}(?:{_LAST})?|{_IN_FULL}(?:\s{_INITIALS}(?:{_LAST})?)?)"
#: What no title opens with: an initial, or a word in small letters, which after an initial is what
#: follows a title's own, "A. thaliana".
_NO_TITLE = rf"(?:{_CAPITAL}\.|[a-z])"
_PEOPLE = re.compile(
    rf"(?P<family>{_FAMILY}),\s{_GIVEN}(?:;\s+{_FAMILY},\s{_GIVEN})*"
    # "et al.", or the stop of an initial or of a name in full.
    rf"(?:[;,]?\s+et\s+al\.|(?<=\.)|\.)\s+(?=[^\W_])(?!{_NO_TITLE})"
)
#: The words of a body, which stand where given names do, "MINAS GERAIS, Tribunal de Justi\u00e7a.",
#: or in its name, and a place it may stand with, "OECD, Paris.".
_BODY = re.compile(
    r"\b(?:Ag\u00eancia|Assembl[e\u00e9]ia|Associa\u00e7\u00e3o|Banco|C\u00e2mara|Casa Civil|"
    r"Centro|Comiss\u00e3o|Comit\u00ea|Congresso|Conselho|Coordena\w+|Departamento|Diretoria|"
    r"Empresa|Escola|Estado|Faculdade|Fund\w+|Governo|Grupo|Institut\w+|Juizado|"
    r"Minist\u00e9rio|Organiza\u00e7\u00e3o|Prefeitura|Presid\u00eancia|Procuradoria|"
    r"Secretaria|Senado|Sociedade|Superior|Supremo|Tribunal|Universidade)(?!\w)"
    r"|,\s(?:Bras\u00edlia|Genebra|Geneva|Lisboa|London|Londres|Nova York|Paris|Rio de Janeiro|"
    r"S\u00e3o Paulo)[.;]",
    re.IGNORECASE,
)
_MONTH = (r"(?:jan(?:eiro)?|fev(?:ereiro)?|mar(?:\u00e7o)?|abr(?:il)?|maio?|jun(?:ho)?|jul(?:ho)?|"
          r"ago(?:sto)?|set(?:embro)?|out(?:ubro)?|nov(?:embro)?|dez(?:embro)?|january|"
          r"feb(?:ruary)?|march|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|"
          r"oct(?:ober)?|november|dec(?:ember)?|ene(?:ro)?|dic(?:iembre)?)\.?")  # fmt: skip
_PAGE = r"[A-Za-z]{0,3}\d{1,9}"
#: The end: a volume, an issue's number, pages or an article's number, the month and the year.
_END = re.compile(
    r",\sv\.\s?\d{1,4}"
    r"(?P<number>,\sn\.\s?(?:\d[\w/\u2013-]{0,11}|esp(?:ecial)?\.?))?"
    rf"(?P<pages>,\sp\.\s?{_PAGE}(?:\s?[-\u2010-\u2013]\s?{_PAGE})?)?"
    rf",\s(?:{_MONTH}(?:\s?[/-]\s?{_MONTH})?\s)?(?P<year>{_YEAR})[a-z]?\."
    r"(?:\sISSN:?\s\d{4}-\d{3}[\dXx]\.?)?\s*$",
    re.IGNORECASE,
)
#: A word of a title that no name and no journal's abbreviation holds: in small letters, of three
#: letters or more.
_OF_A_TITLE = re.compile(r"(?<![\w.'\u2019-])[a-z\u00df-\u00f6\u00f8-\u00ff]{3,}")
#: A journal's first word, where the title was to stand.
_A_JOURNAL = re.compile(
    r"(?:Revista|Rev\.|Cadernos?|Boletim|Anais|Arquivos|Journal|Annals|Proceedings|Transactions)"
    r"(?![\w-])"
)
#: The word whose stop ends a title: of three letters or more, a number, or capitals, "IoT" and
#: "AI)"; of four letters or more where the journal holds stops too, so that an abbreviation's,
#: "sp. PCC 6803", is not taken for it.
_ENDS = tuple(
    re.compile(
        rf"(?:(?<![^\W_])[^\W\d_]{{{least},}}|\d|[^\W\d_]*{_CAPITAL}[^\W\d_]*{_CAPITAL}[^\W\d_]*)"
        r"['\u2019\u201d\")]*\.$"
    )
    for least in (3, 4)
)
#: What a second sentence opens with, "A Systematic Review.", and few journals' abbreviations hold.
_ARTICLE = re.compile(r"(?:^|\s)(?:An?|The|Uma?|Os?|As|El|La|Los|Las)\s")
#: What a journal's name opens with: a capital or a digit, or a small letter before one, "e-Comp",
#: "mBio".
_OPENS_A_JOURNAL = re.compile(rf"(?:[a-z]{{1,3}}-?(?={_CAPITAL})|npj\s)?(?:{_CAPITAL}|\d)")
#: A colon a journal's name holds, "Physica A: Statistical Mechanics" or "Journal of Physics:
#: Conference Series", and no place's before a publisher.
_ITS_COLON = re.compile(r"\b(?:Journal|Revista|Physica|Research|Acta)\b[^:]*(?P<colon>:)")
#: What is no journal after a title: a chapter's "In", an edition, editors, a medium or a place and
#: its publisher, a meeting, a thesis, a report, a publisher, or an official journal.
_NO_JOURNAL = re.compile(
    r"[:\[]|\bed\.|\((?:Eds?|Orgs?|Coords?)\b|(?:^|[.?!]\s+)In\s(?!vi(?:tro|vo)\b)|"
    r"\b(?:Congresso|Simp\u00f3sio|Semin\u00e1rio|Encontro|Confer\u00eancia|Jornadas?|"
    r"Col\u00f3quio|Congress|Conference(?! Series)|Symposium|Workshop|Meeting|Editora|"
    r"Edi\u00e7\u00f5es|Livraria|Tese|Disserta\u00e7\u00e3o|Monografia|Relat\u00f3rio|"
    r"(?:Technical|Research) Report|Working Papers?|Trabalho de Conclus\w+|Cole\u00e7\u00e3o|"
    r"Di\u00e1rio (?:Oficial|d[ae] Justi\u00e7a))\b|"
    r"\bAnais\s?(?:\.\.\.|\u2026|eletr\u00f4nicos)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Article:
    """The first author's family name, where the title starts, after the authors, where the
    journal ends, before the volume, and the year."""

    family: str
    title: int
    journal: int
    year: int


def read(text: str) -> Article | None:
    """The people `text` opens with and its end, where it gives both as ABNT does, or None."""
    end = _END.search(text)
    if end is None or not (end["number"] or end["pages"]):
        return None
    people = _PEOPLE.match(text, 0, end.start())
    if people is None or _BODY.search(people.group()):
        return None
    return Article(people["family"], people.end(), end.start(), int(end["year"]))


def a_title(parts: list[str]) -> bool:
    """Whether `parts`, what the stops between the authors and the volume part, are a title and a
    journal: the title's first part has a word in small letters or four words and no journal's word
    first, a main title that ends in "?" or "!" may stand before it, and the journal names no book,
    meeting, thesis or report (`_NO_JOURNAL`). A title that holds a stop, "E. coli in things" or a
    second sentence, is not told from one that its stop ends, and is none before a journal that
    does not end with a stop, as "Rev. Bras. Bot." does. A stop that parts nothing, "vs.", "St.",
    leaves the title whole."""
    last = 0
    while last < len(parts) - 2 and parts[last].endswith(("?", "!")):
        last += 1
    title, journal = parts[0], " ".join(parts[last + 1 :])
    if len(parts) - last > 2 and (
        not journal.endswith(".") or _OF_A_TITLE.search(journal) or _ARTICLE.search(journal)
    ):
        return False
    if not parts[last].endswith(("?", "!")) and not _ENDS[len(parts) - last > 2].search(
        parts[last]
    ):
        return False
    colon = _ITS_COLON.search(journal)
    if colon is not None:
        journal = journal[: colon.start("colon")] + journal[colon.end("colon") :]
    return bool(
        (_OF_A_TITLE.search(title) or len(title.split()) > 3)
        and not _A_JOURNAL.match(title)
        and not re.match(r"(?:In|Em):", title)
        and _OPENS_A_JOURNAL.match(journal)
        and not _NO_JOURNAL.search(journal)
    )


__all__ = ["Article", "a_title", "read"]
