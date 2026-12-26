"""An identifier key: a citation key that is a work's DOI, PMID, arXiv identifier or ISBN,
`@doi:10.1038/nature12373`, as Manubot reads one (DESIGN.md, "A work cited by its identifier
is looked up, and its entry written from the answer").

What G7 can know of one without asking anyone: whether its identifier has the shape the
offline checks of `gates/identifiers.py` give an entry's, and whether a plain DOI key was cut
short where pandoc ends a plain key, `[@doi:10.1016/S0140-6736(20)30183-5]` read as the key
`doi:10.1016/S0140-6736` and "(20)30183-5" printed as text (pandoc 3.9.0.2, 2026-12-15).
"""

from __future__ import annotations

import posixpath
import re
from collections.abc import Iterable
from dataclasses import dataclass

from manuscript_guard.findings import Finding
from manuscript_guard.gates.identifiers import _ARXIV, _DOI, _PMID, isbn_valid
from manuscript_guard.said import anded, in_turn, say
from manuscript_guard.zotero.citations import cited_as

GATE = "G7"

#: The prefixes of an identifier key, matched in any case, `DOI:` as `doi:`.
KINDS = ("doi", "pmid", "arxiv", "isbn")
#: The kinds `lookup` asks the registries for, and writes an entry of: every kind.
LOOKED_UP = KINDS
_PREFIXED = re.compile(rf"(?i)({'|'.join(KINDS)}):(.*)", re.DOTALL)
#: What may follow a plain DOI key with no space and is the rest of its DOI, not the
#: sentence's: a round bracket, or a semicolon followed by more of it, as in a SICI DOI's
#: ".CO;2-E". A comma is a locator's (`[@key,p. 4]`) as often as a DOI's, and is left. A
#: square bracket ends what follows the key (`CitationUse.glued`).
_RUNS_ON = re.compile(r"\(|;[A-Za-z0-9]")
#: The marks after a key that are the sentence's.
_STOPS = ".,;:"
#: The characters pandoc 3.9.0.2 cannot read in the key of a `.bib` entry (2026-12-17): it takes
#: `%` for a comment and stops at the rest, and leaves the whole file unread, so the build fails
#: whatever else it cites. Citeproc reads `references.bib` in every Word build, so an
#: identifier key holding one is refused, and `lookup` writes no entry under it. A SICI DOI
#: holds `<` and `>`.
UNREADABLE = frozenset('%#~\\{},"<>')
_WHAT_IS_WRONG = {
    "doi": say('has not the shape of a DOI, "10.", a registrant\'s number, "/" and a suffix'),
    "pmid": say("is not a number"),
    "arxiv": say('has neither of its forms, "2101.01234" or "hep-th/9901001"'),
    "isbn": say("is not an ISBN-10 or ISBN-13 whose check digit adds up"),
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


def unreadable(key: IdentifierKey) -> str:
    """The characters of the key's identifier pandoc cannot read in a `.bib` key, each once,
    in the order they first come; "" where it holds none."""
    return "".join(dict.fromkeys(each for each in key.identifier if each in UNREADABLE))


def identified(citekey: str) -> IdentifierKey | None:
    """The identifier of a well-formed identifier key, which is no Zotero item's and is never
    asked of Zotero, whether or not pandoc can read it (round 1 of #1156: a key pandoc cannot
    read, asked of Zotero, made `sync-bib` fail as a whole). None for any other key, a
    malformed one among them (round 1 of #1115)."""
    key = identifier_key(citekey)
    if key is None or key.kind not in LOOKED_UP or malformed(key) is not None:
        return None
    return key


def looked_up(citekey: str) -> IdentifierKey | None:
    """The identifier of a key `lookup` asks the registries for and writes an entry of: a
    well-formed identifier key that pandoc can read in a `.bib` entry. None for any other
    key."""
    key = identified(citekey)
    return None if key is None or unreadable(key) else key


def normal(key: IdentifierKey) -> str:
    """A well-formed identifier as it is looked up and compared, as the duplicates gate
    compares one: a DOI in lower case, a PMID without the zeros before it, an ISBN as the
    thirteen digits of its ISBN-13. An arXiv identifier is as typed: its well-formed shape has
    one spelling, the version included where it names one."""
    if key.kind == "doi":
        return key.identifier.lower()
    if key.kind == "pmid":
        return str(int(key.identifier))
    if key.kind == "isbn":
        from manuscript_guard.gates.duplicates import isbn_13

        return isbn_13(key.identifier)
    return key.identifier


def cut_short(citekey: str, glued: str) -> str | None:
    """The whole key a plain DOI key was cut from, where the text glued to it (`glued`, what
    `zotero.find_citations` read after the key with no space) is the rest of a DOI: a bracket
    or a semicolon and more. None for any other key, and for one that was not cut. It ends
    where `cut_doi` ends it, and then without the stops and the bracket of the sentence's
    before that: `"as @doi:10.1016/S0140-6736(20)30183-5."` is that DOI (round 3 of #1156)."""
    key = identifier_key(citekey)
    # The stops a plain key can hold come first, then the character that ended it.
    if key is None or key.kind != "doi" or _RUNS_ON.match(glued.lstrip(".:")) is None:
        return None
    return _balanced(cut_doi(citekey + glued))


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
    if (said := _unreadable_finding(use, whole)) is not None:
        return said
    if whole is not None:
        return Finding(
            gate=GATE,
            code="identifier-key-cut",
            message=say(
                "{citation} is cut short: pandoc ends a key at "
                '"{character}", and prints the rest of the DOI as text',
                citation=cited_as(use.citekey, use.raw),
                character=use.glued.lstrip(".:")[:1],
            ),
            path=use.path,
            line=use.line,
            span=use.span,
            hint=say(
                "cite it in braces, @{{{citekey}}}, which pandoc reads to the closing brace",
                citekey=whole,
            ),
        )
    key = identifier_key(use.citekey)
    if key is None or use.citekey in known or (wrong := malformed(key)) is None:
        return None
    return Finding(
        gate=GATE,
        code="identifier-key-malformed",
        message=say(
            '{citation} is cited by its {kind}, and "{identifier}" {wrong}',
            citation=cited_as(use.citekey, use.raw),
            kind=_NAMES[key.kind],
            identifier=key.identifier,
            wrong=wrong,
        ),
        path=use.path,
        line=use.line,
        span=use.span,
        hint=say(
            "write the {kind} as the registry gives it, or cite the work under "
            "a key of references.bib",
            kind=_NAMES[key.kind],
        ),
    )


_NAMES = {"doi": "DOI", "pmid": "PMID", "arxiv": say("arXiv identifier"), "isbn": "ISBN"}


def cut_doi(whole: str) -> str:
    """A DOI key cut short, as `cut_short` gives it whole, to the comma, the quotation mark or
    the next key of its group (`;@`, `;-@`) glued to it, which ends the key rather than holding
    a character of the DOI (rounds 1 and 2 of #1156)."""
    return re.split(r'[,"]|;-?@', whole, maxsplit=1)[0]


def _unreadable_finding(use, whole: str | None) -> Finding | None:
    """A well-formed identifier key, or the whole of a DOI key cut short, that holds a
    character pandoc cannot read in a `.bib` key: said whether or not references.bib holds an
    entry under it, since pandoc reads none of the file. In braces cannot help, so it is said
    in place of the key cut short. `whole` is a cut key as `cut_short` reads it, up to what
    ends the key: `[@doi:10.1016/S0140-6736(20)30183-5,p. 4]` was said to hold "," (round 1
    of #1156)."""
    key = identifier_key(whole or use.citekey)
    if key is None or malformed(key) is not None or not (held := unreadable(key)):
        return None
    cited = cited_as(whole) if whole is not None else cited_as(use.citekey, use.raw)
    # A LaTeX paper's build compiles its references.bib with BibTeX or biber, not pandoc.
    then = (say("so no entry is written under it") if use.path.suffix == ".tex"
            else say("and the build would read none of the file"))  # fmt: skip
    return Finding(
        gate=GATE,
        code="identifier-key-unreadable",
        message=say(
            "{citation} is cited by its {kind}, which holds {characters}: pandoc cannot read a "
            "key holding it in references.bib, {then}"
            if len(held) == 1 else
            "{citation} is cited by its {kind}, which holds {characters}: pandoc cannot read a "
            "key holding them in references.bib, {then}",
            citation=cited, kind=_NAMES[key.kind], characters=_quoted(held), then=then,
        ),  # fmt: skip
        path=use.path,
        line=use.line,
        span=use.span,
        hint="cite the work under a key of your own: its key in Zotero, or an entry you write "
        "in references.bib under another key",
    )


def _quoted(characters: str) -> str:
    """Each character in quotation marks, with "and" between them."""
    return anded([f'"{each}"' for each in characters])


#: What biber cannot read in a key, beside what pandoc cannot (`UNREADABLE`, which holds its
#: `"` and `,`): measured with biber 2.24 and the biblatex of 2026-11-29 under MiKTeX, with and
#: without hyperref (2026-12-17). BibTeX through natbib reads each of them.
BIBER_UNREADABLE = frozenset("()'=")
#: biblatex's backends that are BibTeX: any other, biber the default among them, is biber.
_BIBTEX_BACKENDS = frozenset({"bibtex", "bibtex8", "bibtexu"})
#: biblatex's `backend=` option, after a comma, a line break or the bracket; its value bare or
#: in braces, `backend={bibtex}`.
_BACKEND = re.compile(r"(?:^|[,\s])\s*backend\s*=\s*(\{[^{}]*\}|[^,\s%\]]+)")
#: Options given to a package ahead of it, `\PassOptionsToPackage{options}{packages}`, which
#: its own `\usepackage[options]` follow: the last `backend=` read is then the latter's.
_PASSED = re.compile(r"\\PassOptionsToPackage\s*\{((?:[^{}]|\{[^{}]*\})*)\}\s*\{([^{}]*)\}")
#: A comment of LaTeX's, to the end of its line, where the `%` is not `\%`.
_COMMENT = re.compile(r"(?<!\\)%[^\n]*")


def biber_reads(project) -> frozenset[bool]:
    """The documents whose LaTeX build reads references.bib with biber, the main text (False)
    and the supplement (True): in a LaTeX manuscript, each whose own files load biblatex with
    biber (`biber_document`), so the main text is not held to the keys of a supplement
    compiled apart (round 1 of #1159), and a supplement with no entry file of its own, which
    is compiled only where the main text inputs it, as the main text is; in a Markdown one,
    both where its journal asks for biblatex (`latex: {bibliography: {kind: biblatex}}`),
    with which `submit --latex` builds them."""
    from manuscript_guard.gates.journal import _profile
    from manuscript_guard.text.latex.structure import read_document
    from manuscript_guard.text.reader import LATEX, manuscript_format

    folder = project.path("manuscript")
    if manuscript_format(folder) != LATEX:
        stated = ((_profile(project) or {}).get("latex") or {}).get("bibliography") or {}
        return frozenset({False, True}) if stated.get("kind") == "biblatex" else frozenset()
    main = biber_document(read_document(folder).sources)
    supplement = read_document(folder, supplementary=True).sources
    apart = any(not source.loose for source in supplement)
    held = {False: main, True: biber_document(supplement) if apart else main}
    return frozenset(document for document, biber in held.items() if biber)


#: A TeX or LaTeX conditional, of whose branches the reader keeps both: `\if...` (`\ifx`, a
#: switch of `\newif`, `\ifthenelse`), `\If...` (`\IfFileExists`), `\@if...`
#: (`\@ifpackageloaded`), `\InputIfFileExists`, and expl3's `\..._if...:` (round 5 of #1159);
#: not `\iffalse`, whose block the reader drops. Its `_if` is looked ahead for, so that a long
#: name with no colon is read once, not from each `_if` in it (round 6).
_CONDITIONAL = re.compile(
    r"\\(?!iffalse(?![A-Za-z@]))(?:@?if|If|InputIfFileExists)[A-Za-z@]*|\\(?=[A-Za-z@_]*_if)[A-Za-z@_]+:")


def biber_document(sources) -> bool:
    """Whether one document's files, `sources` as the LaTeX reader gives them, load biblatex
    with biber: with the options each `\\PassOptionsToPackage{...}{biblatex}` outside a
    comment gives it ahead of where it is loaded, then its own (`biber_backend`); LaTeX ignores
    a pass after the package is loaded (round 2 of #1159). The files are read in the order TeX
    reads them, from the entry file on: a file it inputs, or a package of the author's it
    loads, where the command stands, since the reader lists a file's packages and its inputs
    after the file itself (round 3).

    The package's first load decides, a later one doing nothing (round 4); but where a
    conditional stands in the files read, the reader keeps both of its branches, and which one
    TeX takes is not known, so any load with biber decides (round 5; Basile, 2026-12-18).
    Files the entry does not reach count only where it loads biblatex nowhere, and then any
    load among them with biber decides. The options a class file gives biblatex are not read,
    nor a package only another package loads (Known gaps)."""
    by_path = {source.path: source for source in sources}
    entry = next((source for source in sources if not source.loose), None)
    folder = posixpath.dirname(entry.path) if entry is not None else ""
    passed: list[str] = []
    done: set[str] = set()
    loads: list[bool] = []
    conditional: list[str] = []

    def walk(source) -> None:
        """Each load of biblatex in `source`, and in the files it inputs or loads, in the order
        TeX reads them, into `loads`; each conditional read, into `conditional`."""
        done.add(source.path)
        # A comment blanked to its length, so that where a pass stands is where it was written.
        text = _COMMENT.sub(lambda found: " " * len(found.group()), source.text)
        conditional.extend(found.group() for found in _CONDITIONAL.finditer(text))
        events = sorted(
            [(found.start(), "pass", found.group(1)) for found in _PASSED.finditer(text)
             if "biblatex" in (name.strip() for name in found.group(2).split(","))]
            + [(at, "load", name) for at, name in source.reading.packages]
            + [(at, "input", path) for at, path in source.targets],
            key=lambda event: event[0],
        )
        # Each load of biblatex with the options the reader declared for it, in order; a
        # placed part declares none (round 3).
        options = iter([said for kind, said in source.reading.declared if kind == "biblatex"])
        for _at, kind, named in events:
            if kind == "pass":
                passed.append(named)
            elif kind == "load" and named == "biblatex":
                loads.append(biber_backend(",".join([*passed, next(options, "")])))
            else:
                path = posixpath.join(folder, f"{named}.sty") if kind == "load" else named
                if path in by_path and path not in done:
                    walk(by_path[path])

    if entry is not None:
        walk(entry)
    if loads:
        return any(loads) if conditional else loads[0]
    for source in sources:
        if source.path not in done:
            walk(source)
    return any(loads)


def biber_backend(options: str) -> bool:
    """Whether biblatex loaded with these options reads the `.bib` with biber: its `backend=`
    outside a comment, the last where several are given, its braces taken off, is not one of
    BibTeX's."""
    named = _BACKEND.findall(_COMMENT.sub("", options))
    return not named or named[-1].strip("{} \t\n").lower() not in _BIBTEX_BACKENDS


def latex_finding(use) -> Finding | None:
    """`identifier-key-latex`: a well-formed identifier key that holds a character biber
    cannot read in a key (`BIBER_UNREADABLE`), where biber reads references.bib
    (`biber_reads`), whether or not references.bib holds an entry under it."""
    key = identifier_key(use.citekey)
    if key is None or malformed(key) is not None:
        return None
    held = "".join(dict.fromkeys(each for each in key.identifier if each in BIBER_UNREADABLE))
    if not held:
        return None
    return Finding(
        gate=GATE,
        code="identifier-key-latex",
        message=say(
            "{citation} is cited by its {kind}, which holds {characters}: biber cannot read a "
            "key holding it in references.bib, so the LaTeX build cites nothing under it"
            if len(held) == 1 else
            "{citation} is cited by its {kind}, which holds {characters}: biber cannot read a "
            "key holding them in references.bib, so the LaTeX build cites nothing under it",
            citation=cited_as(use.citekey, use.raw), kind=_NAMES[key.kind],
            characters=_quoted(held),
        ),  # fmt: skip
        path=use.path,
        line=use.line,
        span=use.span,
        hint="cite the work under a key of your own: its key in Zotero, or an entry you write "
        "in references.bib under another key",
    )


def unwritten_finding(project, use, known: frozenset[str] | set[str]) -> Finding | None:
    """What G7 says of a citation of an identifier key that has no entry, in place of
    `citation-unresolved`: never looked up, or looked up and no entry can be written from
    what the registries said (`literature/written`). None for any other citation, and for a
    key whose entry the records write and the block does not yet hold, which
    `identifier-entries-stale` says once for the file."""
    from manuscript_guard.literature import written
    from manuscript_guard.literature.lookups import record_path

    key = looked_up(use.citekey)
    if key is None or use.citekey in known:
        return None
    name, shown = _NAMES[key.kind], cited_as(use.citekey, use.raw)
    if not record_path(project, use.citekey).exists():
        return Finding(gate=GATE, code="identifier-key-not-looked-up",
                       message=say("{citation} is cited by its {kind}, which was never looked "
                                   "up, so it has no entry", citation=shown, kind=name),
                       path=use.path, line=use.line, span=use.span,
                       hint=say("run `manuscript-guard lookup`: it asks the registries for the "
                                "{kind} and writes the work's entry into references.bib",
                                kind=name))  # fmt: skip
    record = written.record_of(project, use.citekey)
    if record is None:
        return Finding(gate=GATE, code="identifier-key-not-looked-up",
                       message=say("{citation} is cited by its {kind}, and its record in "
                                   "literature/lookups is not as `lookup` wrote it for this key, "
                                   "so it has no entry", citation=shown, kind=name),
                       path=use.path, line=use.line, span=use.span,
                       hint="run `manuscript-guard lookup --again`, which writes the record "
                       "again")  # fmt: skip
    entry = written.entry(use.citekey, record)
    if not isinstance(entry, written.Unwritten):
        return None
    return Finding(gate=GATE, code="identifier-key-unwritten",
                   message=say("{citation} is cited by its {kind}, and no entry can be written "
                               "for it: {why}", citation=shown, kind=name, why=entry.why),
                   path=use.path, line=use.line, span=use.span,
                   hint="run `manuscript-guard lookup`, which asks again" if entry.again
                   else "cite the work under a key of references.bib, with its entry from "
                   "Zotero or written by hand")  # fmt: skip


def isbn_finding(project, use) -> Finding | None:
    """`isbn-unconfirmed`: an ISBN key whose entry `lookup` wrote from one catalogue's word,
    where only Open Library or only Citoid has the ISBN, or the two give titles that disagree.
    Neither catalogue is an authority. None for any other citation."""
    from manuscript_guard.literature import written

    key = looked_up(use.citekey)
    if key is None or key.kind != "isbn" or use.citekey not in written.written_keys(project):
        return None
    record = written.record_of(project, use.citekey)
    why = written.unconfirmed(record["sources"]) if record is not None else None
    if why is None:
        return None
    return Finding(gate=GATE, code="isbn-unconfirmed",
                   message=say("{citation} is cited by its ISBN, and its entry rests on one "
                               "catalogue's word: {why}",
                               citation=cited_as(use.citekey, use.raw), why=why),
                   path=use.path, line=use.line, span=use.span,
                   hint="hold the entry against the book's title page. Where it is another "
                   "book, or another edition, correct the ISBN; where the catalogue is wrong, "
                   "write the entry by hand under the same key, outside the two lines that "
                   "hold the written entries")  # fmt: skip


def entries_finding(project, cited: Iterable[str]) -> Finding | None:
    """`identifier-entries-stale`: the block of `references.bib` that holds the entries
    `lookup` writes is not what the records write today for the cited keys, or its two lines
    are not one pair. None where it is, or where there is no block and nothing to write."""
    from manuscript_guard.literature import written

    path = project.path("literature") / written.BIB_FILE
    try:
        now = written.current(project).replace("\r\n", "\n")
    except written.Broken as exc:
        return Finding(gate=GATE, code="identifier-entries-stale",
                       message=str(exc), path=path,
                       hint="put the two lines back as `lookup` wrote them, or remove both, "
                       "and run `manuscript-guard lookup`")  # fmt: skip
    wanted = written.expected(project, cited)
    if now == wanted:
        return None
    have, want = _by_key(now), _by_key(wanted)
    gone, new = sorted(set(have) - set(want)), sorted(set(want) - set(have))
    other = sorted(k for k in set(have) & set(want) if have[k] != want[k])
    said = [
        *([say("no longer cited: {works}", works=[f"@{k}" for k in gone])] if gone else []),
        *([say("not written yet: {works}", works=[f"@{k}" for k in new])] if new else []),
        *([say("not as its record writes it: {works}", works=[f"@{k}" for k in other])]
          if other else []),
    ]  # fmt: skip
    return Finding(gate=GATE, code="identifier-entries-stale",
                   message=say("the entries `lookup` writes into references.bib are not what "
                               "the records in literature/lookups write: {said}",
                               said=in_turn(said or [say("edited")])),
                   path=path,
                   hint="run `manuscript-guard lookup`, which writes them again and asks the "
                   "registries only for a key with no current record; an entry of your own goes "
                   "outside the two lines, under the same key")  # fmt: skip


def _by_key(block: str) -> dict[str, str]:
    from manuscript_guard.literature.bibfile import entry_spans

    return {key: block[start:end] for _kind, key, start, _body, end in entry_spans(block)}

__all__ = ["KINDS", "LOOKED_UP", "IdentifierKey", "cut_short", "entries_finding",
           "identifier_key", "isbn_finding", "key_finding", "looked_up", "malformed", "normal",
           "unwritten_finding"]
