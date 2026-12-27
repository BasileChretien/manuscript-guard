"""G7 — every citation resolves, and every literature value has a source.

Three failures this catches, in descending order of how quietly they happen:

1. **An unpinned citation key.** Better BibTeX derives an unpinned key from metadata, so
   correcting an author's initials or a publication year silently renames it. Every
   citation using the old key stops resolving, and the failure surfaces as a missing
   reference in a built document rather than as an error. Before Better BibTeX 8, pinning
   is one line in the item's Extra field (`Citation Key: xyz`) and it removes the whole
   class; from 8, every key is kept in Zotero's own field, and the preference that gives
   an item a new key when it changes (`resetKeyOnChange`) brings the class back. Another
   setting that renews keys, such as the `autoPinOverwrite` Better BibTeX 8.0.38's changelog
   names, is not read (DESIGN.md).
2. **A citation key that resolves to nothing, or to several items.** A typo, an item deleted
   from the library, or a duplicate: two items carrying one key, which Better BibTeX refuses
   to export, so `sync-bib` stops on it.
3. **A literature value whose stored source is missing**, which turns a ledger entry from
   evidence back into an assertion.

The gate asks Zotero about the cited keys only (`zotero.lookup`), never for the whole
library, so its answer does not depend on how large the library is or how busy Zotero is.
It works from the committed `.bib` when Zotero is not running, so it still means something
in CI. Pinning can only be checked against Zotero itself, so that part downgrades to a
single warning rather than silently passing.
"""

from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path

from manuscript_guard import software
from manuscript_guard.contracts.literature import ATTESTED, Literature
from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import INFO, WARN, Finding, Report
from manuscript_guard.gates.cited_as_typed import typed_only
from manuscript_guard.gates.duplicates import check_duplicates
from manuscript_guard.gates.identifier_confirmation import check_confirmed
from manuscript_guard.gates.identifier_keys import (
    biber_reads,
    entries_finding,
    identified,
    identifier_key,
    isbn_finding,
    key_finding,
    latex_finding,
    looked_up,
    unwritten_finding,
)
from manuscript_guard.gates.identifiers import check_identifiers
from manuscript_guard.gates.lookups import check_lookups
from manuscript_guard.gates.printed_entries import prints_every_entry
from manuscript_guard.literature.written import written_keys
from manuscript_guard.other_computers import other_computer
from manuscript_guard.said import say
from manuscript_guard.zotero import Lookup, ZoteroUnavailable, available, lookup
from manuscript_guard.zotero.citations import cited_as

GATE = "G7"
BIB_FILE = "references.bib"
#: An `@comment` names no key: the lines that hold the entries `lookup` writes are two.
_BIB_KEY = re.compile(r"^@(?!(?i:comment)\b)\w+\s*\{\s*([^,\s]+)", re.MULTILINE)
#: The key of an entry, not of an `@string`, an `@preamble` or an `@comment`, which name no
#: work: what the note on the entries nothing cites counts and lists.
_ENTRY_KEY = re.compile(r"^@(?!(?i:string|preamble|comment)\b)\w+\s*\{\s*([^,\s]+)",
                        re.MULTILINE)  # fmt: skip
#: How many cited entries must name an entry in `crossref` (BibTeX's `min-crossrefs`), or in
#: biblatex's `xref` (its `minxrefs`), for the list to print it uncited; 2 in both.
MIN_CROSSREFS = 2


def bib_keys(project: Project) -> frozenset[str]:
    path = project.path("literature") / BIB_FILE
    if not path.exists():
        return frozenset()
    return frozenset(_BIB_KEY.findall(path.read_text(encoding="utf-8", errors="replace")))


def _of_supplement(project: Project, path) -> bool:
    """Whether a cited file is of the supplement, as the build finds it: under the manuscript
    folder `paths.manuscript` names, in its `supplementary/` (round 2 of #1159)."""
    from manuscript_guard.gates.numbers import is_supplementary

    where = Path(path)
    return is_supplementary(project.path("manuscript"),
                            where if where.is_absolute() else project.root / where)


def check_citations(project: Project, literature: Literature) -> Report:
    from manuscript_guard.text.reader import LATEX, citation_uses, manuscript_format

    report = Report()
    uses = citation_uses(project)

    seen: set[str] = {use.citekey for use in uses}
    # What each key was first cited in, which a finding names it as (`cited_as`).
    raws: dict[str, str] = {}
    for use in uses:
        raws.setdefault(use.citekey, use.raw)
    committed = bib_keys(project)
    bib_path = project.path("literature") / BIB_FILE

    # Zotero is asked only when something is cited, and only about what is cited. A key that
    # is a work's DOI or PMID is no Zotero item's: its entry is written by `lookup`.
    asked = {key for key in seen if identified(key) is None}
    zotero = Lookup()
    running = bool(asked) and available()
    online = running
    if running:
        try:
            zotero = lookup(tuple(sorted(asked)))
        except ZoteroUnavailable as exc:
            online = False
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="zotero-unreadable",
                    severity=WARN,
                    message=str(exc),
                    hint="the committed references.bib is being used instead",
                )
            )

    known = committed | zotero.found
    checkable = online or bool(committed)
    if asked and not checkable:
        where = (
            say("references.bib is empty") if bib_path.exists() else say(
                "there is no references.bib"
            )
        )
        zotero_state = say("Zotero could not be read") if running else say("Zotero is not running")
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="no-reference-source",
                severity=WARN,
                message=say(
                    "{bibliography} and {zotero}, so citations are unchecked",
                    bibliography=where,
                    zotero=zotero_state,
                ),
                path=bib_path,
                hint="run `manuscript-guard sync-bib` with Zotero open",
            )
        )

    # Only a build of a Markdown manuscript adds the toolkit's entry: a LaTeX one prints the
    # key as undefined, and fails as for any other (round 1 of #893).
    added = manuscript_format(project.path("manuscript")) != LATEX
    if (added and checkable and software.KEY in seen - known
            and software.KEY not in zotero.ambiguous):  # fmt: skip
        use = next(use for use in uses if use.citekey == software.KEY)
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="toolkit-entry-missing",
                severity=WARN,
                message=say(
                    "@{citekey} is cited, and neither references.bib nor Zotero holds it",
                    citekey=software.KEY,
                ),
                path=use.path,
                line=use.line,
                span=use.span,
                hint="`manuscript-guard cite` prints the entry: add it to Zotero under that key "
                "for a live build; an offline build, and `submit --latex`, add it themselves",
            )
        )
    held = software.held_version(bib_path)
    # A LaTeX manuscript's statement names the version its values file was written with.
    from manuscript_guard.build.latex_values import named_version

    printed = software.VERSION if added else named_version(project) or software.VERSION
    if held is not None and software.KEY in seen and held != printed and (
            software.cited_by_statement(project)):  # fmt: skip
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="toolkit-entry-outdated",
                severity=WARN,
                message=say(
                    "references.bib cites manuscript-guard {cited}, and the AI-use statement the "
                    "build writes names {printed}, the version that runs"
                    if added else
                    "references.bib cites manuscript-guard {cited}, and the AI-use statement of "
                    "the values file names {printed}",
                    cited=held, printed=printed,
                ),  # fmt: skip
                path=bib_path,
                hint="run `manuscript-guard sync-bib`, or put `manuscript-guard cite`'s entry in "
                "the place of the one there (in Zotero too, where it holds one)"
                if added else
                "run `manuscript-guard sync-bib`, or put `manuscript-guard cite`'s entry in "
                "the place of the one there (in Zotero too, where it holds one), and run "
                "`manuscript-guard values`",
            )
        )
    weighed: set[str] = set()
    # Where biber reads references.bib, a key it cannot read is said (A1, by engine).
    # Each document by its own preamble: the main text's or the supplement's (round 1 of #1159).
    biber = (biber_reads(project) if any(identifier_key(use.citekey) for use in uses)
             else frozenset())  # fmt: skip
    for use in uses:
        if added and use.citekey == software.KEY:
            continue
        # A DOI, PMID, arXiv identifier or ISBN cited as the key: what is wrong with it is
        # said in place of a key that resolves to nothing (`gates/identifier_keys.py`).
        wrong = key_finding(use, known) or (latex_finding(use)
                                            if _of_supplement(project, use.path) in biber
                                            else None)  # fmt: skip
        if wrong is not None:
            report = report.with_findings(wrong)
            continue
        # A book's entry written from one catalogue's word, said where it is first cited.
        if use.citekey not in weighed and (said := isbn_finding(project, use)) is not None:
            report = report.with_findings(said)
        weighed.add(use.citekey)
        if looked_up(use.citekey) is not None and use.citekey not in known:
            if (wrong := unwritten_finding(project, use, known)) is not None:
                report = report.with_findings(wrong)
            continue
        if checkable and use.citekey not in known and use.citekey not in zotero.ambiguous:
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="citation-unresolved",
                    message=say(
                        "{citation} matches nothing in the library",
                        citation=cited_as(use.citekey, use.raw),
                    ),
                    path=use.path,
                    line=use.line,
                    span=use.span,
                    hint=_nearest(use.citekey, known, use.raw) if use.citekey != software.KEY
                    else "add the entry `manuscript-guard cite --format bibtex` prints to "
                    "literature/references.bib",
                )
            )
    # An identifier key's written entry no person has confirmed is the work cited, said where
    # it is first cited (`gates/identifier_confirmation.py`).
    report = report.with_findings(*check_confirmed(project, literature, uses))

    for citekey in sorted(seen & set(zotero.ambiguous)):
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="citation-key-ambiguous",
                message=say(
                    "{citation} is carried by {count} items in Zotero, "
                    "so Better BibTeX cannot tell which one is cited and `sync-bib` will stop",
                    citation=cited_as(citekey, raws[citekey]),
                    count=zotero.ambiguous[citekey],
                ),
                hint="merge the duplicates in Zotero (Duplicate Items), or move the extra copy "
                "to the trash, then run the check again",
            )
        )

    for citekey in sorted(seen & zotero.unpinned):
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="citation-key-unpinned",
                message=say(
                    "{citation} is not pinned in Zotero", citation=cited_as(citekey, raws[citekey])
                ),
                hint=say(
                    "an unpinned key is regenerated from metadata and will change under "
                    "you. With Better BibTeX before 8, put the line `Citation Key: "
                    "{citekey}` at the top of the item's Extra field, or update Better BibTeX: "
                    "from 8 it keeps every key in Zotero's own Citation Key field. From 8, a key "
                    "is taken as pinned where Better BibTeX's preferences can be read and its "
                    "setting that gives an item a new key when the item changes is off",
                    citekey=citekey,
                ),
            )
        )

    if asked and not online:
        reason = say("Zotero could not be read") if running else say("Zotero is not running")
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="pinning-unchecked",
                severity=WARN,
                message=say(
                    "{reason}, so citation keys were not checked for pinning", reason=reason
                ),
                hint="run the check again with Zotero open before submitting",
            )
        )

    if (stale_block := entries_finding(project, seen)) is not None:
        report = report.with_findings(stale_block)
    report = report.merge(_sources_exist(project, literature))
    report = report.merge(check_identifiers(project))
    # What the registries said of each cited reference, read from the records `lookup`
    # wrote; nothing is asked here.
    report = report.merge(check_lookups(project, sorted(seen), literature))
    report = report.merge(check_duplicates(project, seen))
    # An entry `lookup` wrote that nothing cites is `identifier-entries-stale`'s.
    stale = sorted(committed - seen - written_keys(project)) if committed else []
    typed = typed_only(project, stale)
    latex = manuscript_format(project.path("manuscript")) == LATEX
    # Where the bibliography prints only the cited works, an entry nothing cites never
    # reaches the paper: one note for the file, not a warning for each (Basile, 2026-11-27).
    every = bool(stale) and prints_every_entry(project)
    untyped = {key for key in stale if typed.get(key) is None}
    # An `@string`, an `@preamble` or an `@comment` names no work: it is neither warned of
    # nor in the note.
    text = bib_path.read_text(encoding="utf-8", errors="replace") if untyped else ""
    entries = set(_ENTRY_KEY.findall(text))
    for citekey in stale:
        if citekey not in untyped or every and citekey in entries:
            report = report.with_findings(
                _uncited(citekey, bib_path, typed.get(citekey), any_key=bool(seen), latex=latex)
            )
    if untyped and not every:
        # Of the rest, an entry two cited ones name in `crossref` or `xref` is printed by
        # BibTeX and biblatex: it is not in the note, and not warned of.
        printed = _printed_by_cited(bib_path, seen) if latex else frozenset()
        nowhere = [key for key in stale if key in untyped and key in entries
                   and key.casefold() not in printed]  # fmt: skip
        if nowhere:
            report = report.with_findings(_uncited_entries(nowhere, len(entries), bib_path,
                                                           latex=latex))  # fmt: skip

    return report.with_counts(
        citations=len(uses),
        citations_distinct=len(seen),
        citations_narrative=sum(1 for u in uses if u.narrative),
    )


def _uncited_hint(citekey: str, *, latex: bool) -> str:
    """What to do of an entry no citation key points to and no bracket names. A citation in
    the sentence is not read, so the work may be cited all the same: that comes first. The
    removal is by hand, since `sync_bib` would take every other such work with it."""
    cite = f"\\cite{{{citekey}}}" if latex else f"@{citekey}"
    return (
        say(
            'if the text does cite this work in words, as in "Smith (2020) showed", write that '
            "citation with its key, {cite}. If the work really is not cited, delete its entry "
            "from references.bib by hand, and do not use `sync-bib` for this: when it writes the "
            "file, it keeps only the entries a citation key points to, so it would also drop any "
            "other work the text cites only in words",
            cite=cite,
        )
    )


def _printed_by_cited(path: Path, cited: set[str]) -> frozenset[str]:
    """The entries, case folded, that `MIN_CROSSREFS` cited entries or more name in their
    `crossref` field, or in biblatex's `xref`, which BibTeX and biblatex then print though
    nothing cites them. Keys are matched without case, as BibTeX matches them. Pandoc's
    citeproc prints no such entry, so a Markdown paper's are not read."""
    from collections import Counter

    from manuscript_guard.literature.bibfile import read_entries

    wanted = {key.casefold() for key in cited}
    named: Counter[str] = Counter()
    for key, fields in read_entries(path).items():
        if key.casefold() not in wanted:
            continue
        named.update({fields.get(field, "").strip().casefold()
                      for field in ("crossref", "xref")} - {""})  # fmt: skip
    return frozenset(key for key, count in named.items() if count >= MIN_CROSSREFS)


#: The code of the one note for the entries of `references.bib` nothing cites, where the
#: bibliography prints only the cited works.
UNCITED_ENTRIES = "bib-entries-uncited"


def _uncited_entries(keys: list[str], held: int, path: Path, *, latex: bool) -> Finding:
    """The entries of `references.bib` nothing cites, not even as typed text, in one note,
    where the bibliography prints only the works cited (`printed_entries`): none of them
    reaches the paper, so it is housekeeping, not a fault (Basile, 2026-11-27, "One note
    per .bib"). Its key names the file, so that it is one finding however many entries it
    lists. A work the text cites in words is among them, which is what its hint says first."""
    count = len(keys)
    cite = f"\\cite{{{keys[0]}}}" if latex else f"[@{keys[0]}]"
    return Finding(
        gate=GATE,
        code=UNCITED_ENTRIES,
        severity=INFO,
        message=say(
            "{count} of the {held} entries of {file} are cited nowhere, and the bibliography "
            "prints only the works cited, so none of them reaches the paper: {works}"
            if count > 1 else
            "1 of the {held} entries of {file} is cited nowhere, and the bibliography prints "
            "only the works cited, so it does not reach the paper: {works}"
            if held > 1 else
            "The one entry of {file} is cited nowhere, and the bibliography prints only the "
            "works cited, so it does not reach the paper: {works}",
            count=count, held=held, file=BIB_FILE, works=[f"@{key}" for key in keys],
        ),  # fmt: skip
        path=path,
        hint=say(
            'if the text cites one of these works in words, as in "Smith (2020) showed", '
            "write that citation with its key, as in {cite}, or the work is not printed. "
            "Otherwise nothing reaches the paper. To tidy {file}, delete the entries by "
            "hand, and do not use `sync-bib` for this: when it writes the file, it keeps only the "
            "entries a citation key points to, so it would also drop any work the text cites only "
            "in words",
            cite=cite,
            file=BIB_FILE,
        ),
        subject=BIB_FILE,
    )


def _typed_only_hint(citekey: str, *, latex: bool) -> str:
    """What to do of an entry cited only as typed text. Its own key is not enough before
    `sync_bib`, which would still drop any other work the text cites only in words."""
    cite = f"\\cite{{{citekey}}}" if latex else f"[@{citekey}]"
    return (
        say(
            "to keep the entry, write the citation as {cite} and check that the work is in your "
            "Zotero library. Do not run `sync-bib` until every work the text cites has its key, "
            "this one and any other cited only in words: when it writes the file, it keeps only "
            "the entries a citation key points to",
            cite=cite,
        )
    )


def _uncited(citekey: str, path: Path, typed: str | None, *, any_key: bool,
             latex: bool) -> Finding:  # fmt: skip
    """An entry of `references.bib` no citation key points to: a warning where nothing cites
    it and the bibliography prints every entry, a note where the manuscript cites it as typed
    text, `typed` (Basile, 2026-11-23). The
    note keeps the warning's key, made from the warning's words, so that a verdict on the
    one is paired with the other. It says what `sync_bib` does: it writes the file from the
    manuscript's keys, and with `any_key` false, no key at all, it stops and writes nothing."""
    nothing = Finding(
        gate=GATE,
        code="reference-uncited",
        severity=WARN,
        message=say("references.bib holds @{citekey}, which nothing cites", citekey=citekey),
        path=path,
        hint=_uncited_hint(citekey, latex=latex),
    )
    if typed is None:
        return nothing
    return replace(
        nothing,
        severity=INFO,
        message=say(
            "references.bib holds @{citekey}, which the manuscript cites only as typed "
            'text ("{typed}"): no citation key points to it, so `sync-bib` would drop it from '
            "the file",
            citekey=citekey,
            typed=typed,
        )
        if any_key
        else say(
            "references.bib holds @{citekey}, which the manuscript cites only as typed "
            'text ("{typed}"): no citation key points to it. The manuscript has no citation key '
            "yet, so `sync-bib` stops and writes nothing; once it has one, `sync-bib` would drop "
            "this entry",
            citekey=citekey,
            typed=typed,
        ),
        hint=_typed_only_hint(citekey, latex=latex),
        keyed_on=nothing.message,
    )


def _sources_exist(project: Project, literature: Literature) -> Report:
    """A ledger entry without its stored source is an assertion, not evidence.

    Unless the source is elsewhere for a reason that is not a fault. A new project keeps
    `literature/sources/` out of git and `literature/sources.yaml` in it (Basile, 2026-10-20,
    confirmed 2026-11-05), so on a fresh clone or in CI a copy the record lists is not there:
    that is noted, and the quote is not checked here. Only where git says the copy's path is
    ignored (`literature/away.py`): a tracked copy, or one where git cannot be asked, fails as
    any other does, and so does every copy where `paper.yaml` says they are committed
    (`literature: {sources_in_git: true}`)."""
    from manuscript_guard.literature.away import away
    from manuscript_guard.literature.copies import recorded_names

    report = Report()
    root = project.path("literature")
    recorded = None if project.sources_in_git else recorded_names(project)
    kept = away(project)
    missing = 0
    not_here = 0
    for key, value in sorted(literature.values.items()):
        detail = value.detail or {}
        if value.origin == ATTESTED:
            continue
        source = str(detail.get("source_file") or "").strip()
        if not source:
            # The ledger's schema refuses a blank `source_file`. Should one get here all the
            # same, it is a value with no source, not a value to pass over.
            missing += 1
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="literature-source-missing",
                    message=say("{key}: no stored source is named", key=key),
                    path=value.source,
                    hint="name the file under literature/ that the quote was copied from, or "
                    "move the entry to attested.yaml and say who read it",
                )
            )
            continue
        if other_computer(source, project.root):
            missing += 1
            report = report.with_findings(_source_elsewhere(key, source, value.source))
            continue
        if (root / source).exists():
            continue
        if kept.holds(source):
            not_here += 1
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="literature-source-not-here",
                    severity=INFO,
                    message=say(
                        "{key}: {source} is not on this computer. literature/sources.yaml "
                        "records it as stored, and the copies are kept out of git, so the quote "
                        "was not checked against it here",
                        key=key,
                        source=source,
                    ),
                    path=value.source,
                    hint=say(
                        "on the computer that holds the copies, `check` holds the quote to it; "
                        "{how}. A private repository that commits the copies sets "
                        "`literature: {{sources_in_git: true}}` in paper.yaml",
                        how=_back_here(kept.source_of(source)),
                    ),
                )
            )
            continue
        missing += 1
        unread = recorded is None and not project.sources_in_git
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="literature-source-missing",
                message=say("{key}: the stored source {source} is gone", key=key, source=source),
                path=value.source,
                hint=say(
                    "restore the file, or move the entry to attested.yaml and say who read it. "
                    "A file you saved by hand is recorded by `manuscript-guard sync-sources`, and "
                    "a recorded copy git ignores is then a note where it is absent, as in CI"
                    "{unread}",
                    unread=_unread_record(project) if unread else "",
                ),
            )
        )
    return report.with_counts(literature_sources_missing=missing,
                              literature_sources_not_here=not_here)  # fmt: skip


def _source_elsewhere(key: str, source: str, ledger: Path | None) -> Finding:
    return Finding(
        gate=GATE,
        code="literature-source-missing",
        message=say(
            "{key}: the stored source is named on another computer ({source}), and is not looked "
            "for",
            key=key,
            source=source,
        ),
        path=ledger,
        hint="on Windows just looking for it signs you in to that computer; copy the file into "
        "literature/sources/ and name it there, as in `source_file: sources/smith2020.pdf`",
    )


def _back_here(taken_from: str | None) -> str:
    """How a copy kept out of git gets onto this computer, by where the record says it came
    from: `sync-sources` takes Zotero's again, and a folder's with `--from` (round 1 of
    #534), or with `--inbox`; it fetches again what it took from the web; and it never writes
    into the name of a file the author saved (round 2 of #525)."""
    from manuscript_guard.literature.copies import FROM_AUTHOR, FROM_FOLDER, FROM_INBOX

    if taken_from == FROM_AUTHOR:
        return say("it was saved there by hand, so get it from whoever saved it: "
                   "`sync-sources` puts no other copy in its name")  # fmt: skip
    if taken_from == FROM_FOLDER:
        return say("to have the copy here, run `manuscript-guard sync-sources --from <folder>` "
                   "with the folder of PDFs it was taken from")  # fmt: skip
    if taken_from == FROM_INBOX:
        return say("to have the copy here, run `manuscript-guard sync-sources --inbox <folder>` "
                   "with the folder its PDF was saved to")  # fmt: skip
    return say("to have the copy here, run `manuscript-guard sync-sources`")


def _unread_record(project: Project) -> str:
    """Why literature/sources.yaml vouches for no copy, for a hint."""
    from manuscript_guard.literature.copies import newer_record

    newer = newer_record(project)
    if newer is not None:
        return say("; literature/sources.yaml was written by a newer version of "
                   "manuscript-guard ({written_by}), which this one cannot read: upgrade it "
                   "(pip install --upgrade manuscript-guard)", written_by=newer)  # fmt: skip
    return say("; literature/sources.yaml is not a record `sync-sources` wrote, so it vouches "
               "for no copy")  # fmt: skip


def _nearest(citekey: str, known: frozenset[str], raw: str = "") -> str:
    """The keys of the library spelt nearest `citekey`, named as it is cited (`cited_as`)."""
    import difflib

    close = difflib.get_close_matches(citekey, known, n=3, cutoff=0.6)
    if close:
        return say("did you mean {citations}?", citations=[cited_as(c, raw) for c in close])
    return "check the key exists and is pinned in Zotero"


def sync_bib(project: Project) -> tuple[Path, int]:
    """Write `literature/references.bib` from the keys the manuscript actually cites. A key
    that is a work's DOI or PMID is not asked of Zotero: the entries `lookup` writes, and an
    author's own entry under such a key, are kept as they stand (`literature/written.kept`).
    Any other key, an arXiv identifier or a malformed DOI among them, is asked of Zotero, since
    `lookup` writes no entry for it (round 1 of #1115).
    Where nothing else is cited, the file is left as it is, and the count is 0. Raises
    `literature.written.Broken` where the lines that hold the written entries are broken."""
    from manuscript_guard.literature.written import kept
    from manuscript_guard.text.reader import citation_uses
    from manuscript_guard.zotero import export

    citekeys = sorted({use.citekey for use in citation_uses(project, whole=True)})
    if not citekeys:
        raise ZoteroUnavailable("the manuscript cites nothing, so there is no bibliography")
    path = project.path("literature") / BIB_FILE
    old = path.read_bytes().decode("utf-8", "replace") if path.is_file() else ""
    keep = kept(old)
    others = [key for key in citekeys if identified(key) is None]
    if not others:
        return path, 0

    # The toolkit's own entry where Zotero holds none: the rest of the bibliography is not held
    # up for it.
    held = lookup((software.KEY,)) if software.KEY in others else Lookup()
    ours = (software.KEY in others and software.KEY not in held.found
            and software.KEY not in held.ambiguous)  # fmt: skip
    asked = [key for key in others if not (ours and key == software.KEY)]
    text = export(asked) if asked else ""
    if ours:
        text = (text.rstrip("\n") + "\n\n" if text else "") + software.bibtex()
    if keep:
        text = (text.rstrip("\n") + "\n\n" if text else "") + keep
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path, len(citekeys)
