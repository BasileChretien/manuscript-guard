"""The paper in a co-author's checker page, each number marked by what backs it.

DESIGN.md, "A co-author reads the paper where its checks are", has the reasons; Basile chose
the view on 2026-12-17. The paper is made as the build makes it, from the same assembly, every
binding put in by the annotated copy's own substitution (`annotate.annotate_assembled`), so
that the page and the annotated copy cannot class a number differently. Pandoc reads it with
citeproc, as an offline build does, into a document tree, which is cleaned before pandoc writes
it as HTML: raw HTML and TeX left out, a link kept only to the web, to mail or to a place in the
page, no attribute an author wrote. The page puts that HTML in as it is, so nothing in the text
may run. A figure is written as an empty picture the page fills from its data, where the page
carries it (`bundle.build_page`, which decides what fits).

What `submit` prints in the authors' names is made with it, as safe: an author approves both on
their page (`approving.py`), and the paper itself shows its title and little else of it.

It is made once a build, and every co-author's page carries the same.
"""

from __future__ import annotations

import base64
import json
import re
import subprocess
from dataclasses import dataclass, field, replace
from pathlib import Path

from manuscript_guard.annotate import TIERS, Mark
from manuscript_guard.approvals import Version
from manuscript_guard.checking.bundle import IMAGE_TYPES, MAX_IMAGE_BYTES
from manuscript_guard.findings import cut
from manuscript_guard.other_computers import other_computer

#: How long pandoc may take over one document, reading or writing it.
PANDOC_SECONDS = 120
#: Where an identifier of each document starts, so that a heading such as "Notes" cannot take
#: the identifier of one of the page's own controls.
PREFIXES = {False: "mg-paper-", True: "mg-supplement-"}
#: The classes citeproc gives the reference list and its entries, which the view styles.
CITEPROC_CLASSES = frozenset({"references", "csl-bib-body", "hanging-indent", "csl-entry",
                              "csl-left-margin", "csl-right-inline", "csl-block", "csl-indent"})
#: The class of the empty span the view puts at the start of each paragraph the build tags
#: (`roundtrip.tag`), which names it in `data-para` by the identifier the Word copy carries for
#: it too: a co-author's note on the paragraph is filed by it (`checking/notes.py`).
PARAGRAPH = "mg-para"
#: The paragraph style `figure_caption.lua` gives a figure's caption, and the class it takes.
CAPTION = ("Figure Caption", "mg-caption")
#: A link kept: to the web, to mail, or to a place in the page.
_KEPT_LINK = re.compile(r"(?i)^(?:https?:|mailto:|#)")
#: An address with a scheme, or one from the root of a drive or a file system.
_NOT_A_FILE = re.compile(r"(?i)^(?:[a-z][a-z0-9+.-]*:|/|\\)")
_STYLE_TIER = {style: tier for tier, (style, _colour, _meaning) in TIERS.items()}
#: Why an item is not marked where the view put its mark: a span of the text, however written,
#: carries the mark's name too, and the view takes neither (`_named_twice`).
NAMED_TWICE = "another span of the text carries the name of its mark"
#: Why an item is not marked where the page's HTML lost its mark.
NOT_SHOWN = "the view did not find where it stands"
#: Where a kind of node holds words the page does not show as its own: a picture's alternative
#: text, which is no words on the page (a figure's caption is shown, and pandoc keeps it again
#: as its picture's), and a citation's list, whose prefix and suffix citeproc writes in the
#: citation's words.
_SHOWN_ONCE = {"Image": 1, "Cite": 0}
#: Where each kind of node holds its attributes in its content.
_ATTRIBUTED = {"Header": 1, "Div": 0, "Span": 0, "Code": 0, "CodeBlock": 0, "Table": 0,
               "Figure": 0}


class ReadingError(Exception):
    """The paper cannot be put in the pages, and the message says why."""


@dataclass(frozen=True)
class Figure:
    """A picture of the paper: the name the view knows it by, the name of its file, and the
    picture as a data address a page shows without asking for anything; or why a page cannot
    carry it. And its review record, where G10 asks one of it (`resting_code.Reviews`)."""

    key: str
    named: str
    address: str = ""
    why: str = ""
    review: dict | None = field(default=None, compare=False)


@dataclass(frozen=True)
class Paper:
    """The paper as the pages carry it: its HTML, every number's mark in document order and
    which of them stand in the text, its figures, and what to tell the author; each passage
    an item asks about, by its anchor, with the items, and each item with sentences none of
    which is marked, with why (`placing.py`); and each passage marked for what it rests on, by
    its anchor, with what the page shows of it (`resting.py`, `resting_code.py`). A figure's
    review is the figure's (`Figure.review`)."""

    html: str
    marks: tuple[Mark, ...]
    placed: frozenset[str]
    figures: tuple[Figure, ...] = ()
    said: tuple[str, ...] = ()
    asked: tuple[tuple[str, tuple[str, ...]], ...] = ()
    unplaced: tuple[tuple[str, str], ...] = ()
    rests: tuple[tuple[str, tuple[dict, ...]], ...] = ()
    #: What the paper was built from, as a Word copy's stamp says it (`document_digest`), and
    #: what each paragraph read then (`roundtrip.paragraph_record`): what a co-author's notes
    #: are filed by and vouched for with, as a Word copy's comments are.
    built_from: str = ""
    paragraphs: tuple[tuple[str, str], ...] = ()
    #: The version of the paper this is, which an author's approval given on the page is of, and
    #: what `submit` prints in the authors' names, each part by its name as HTML.
    version: Version | None = None
    front: tuple[tuple[str, str], ...] = ()

    def approves(self) -> dict | None:
        """What the page of an author holds for them to approve the paper by."""
        if self.version is None:
            return None
        return {"document_sha256": self.version.document, "front_sha256": self.version.front,
                "front": [{"part": name, "html": html} for name, html in self.front]}

    def payload(self, figures: dict[str, dict], items=()) -> dict:
        """What the page's data holds of it, with `figures` as the page carries them: each a
        data address, or why it is not carried. `items`, the identifiers of the items the page
        asks: a person's judgement of a passage is left out where one of them asks about its
        sentence, which would give the co-author the answer before they read (Basile,
        2026-12-18). So it is where the page asks about the passage by another sentence: one
        written twice, whose claim names its first place only, or one with the same words and
        other works, which shows the same passage."""
        here = {str(one) for one in items}
        asked_here = {anchor for anchor, ids in self.asked if here.intersection(ids)}
        return {
            "html": self.html,
            "marks": [{"anchor": mark.anchor, "tier": mark.tier, "shown": mark.shown,
                       "label": mark.label, "detail": mark.detail,
                       "unmarked": mark.unmarked or ("" if mark.anchor in self.placed else
                                                     "the view did not find where it stands")}
                      for mark in self.marks],  # fmt: skip
            "tiers": {tier: meaning for tier, (_style, _colour, meaning) in TIERS.items()},
            "figures": figures,
            "asked": [{"anchor": anchor, "items": list(items)} for anchor, items in self.asked],
            "unplaced": [{"id": identifier, "why": why} for identifier, why in self.unplaced],
            "rests": [*({"anchor": anchor,
                         "records": [_shown(record, here, anchor in asked_here)
                                     for record in records]}
                        for anchor, records in self.rests),
                      *({"figure": figure.key, "records": [figure.review]}
                        for figure in self.figures if figure.review)],  # fmt: skip
            "notes": {"built_from": self.built_from, "paragraphs": dict(self.paragraphs)},
        }


def _shown(record: dict, here: set[str], asked: bool) -> dict:
    """A record of what a sentence rests on as a page shows it, whose items are `here`: a
    passage without a person's judgement where the page asks about the sentence (`asked`) or
    asks a claim that shows the passage; and without the claims, which are the view's own."""
    if record.get("kind") != "cites":
        return record

    def passage(one: dict) -> dict:
        unjudged = asked or bool(here.intersection(one.get("claims", ())))
        shown = {name: value for name, value in one.items() if name != "claims"}
        return {**shown, "judged": ""} if unjudged else shown

    return {**record, "works": [{**work, "passages": [passage(one) for one in work["passages"]]}
                                for work in record["works"]]}  # fmt: skip


def render(project, items=()) -> Paper:
    """The paper and its supplement as a co-author's page shows them, citations in the style of
    the Word copy the build made (`_style`), each sentence `items` ask about marked where it
    stands (`placing.py`). `ReadingError` where they cannot be made: no pandoc, a manuscript
    that does not assemble, pandoc failing."""
    from manuscript_guard.annotate import annotate_assembled
    from manuscript_guard.approvals import version_of
    from manuscript_guard.build.assemble import assemble
    from manuscript_guard.build.document import BuildError, pandoc
    from manuscript_guard.checking.placing import Placing, placing, texts_of
    from manuscript_guard.checking.resting import literature
    from manuscript_guard.checking.resting_argued import argued
    from manuscript_guard.checking.resting_code import Reviews, methods
    from manuscript_guard.contracts import ContractError, load_namespace
    from manuscript_guard.roundtrip import paragraph_record

    try:
        exe = pandoc()
        namespace, results, _literature, _report = load_namespace(project)
        assembled, report = assemble(project, namespace, results)
        if not report.ok:
            raise ReadingError("the manuscript does not assemble; `manuscript-guard check` "
                               "says why")  # fmt: skip
        texts = texts_of(project)
        rests = [replace(rest, record={**rest.record, "id": number}) for number, rest in
                 enumerate([*literature(project, texts), *methods(project, texts, results),
                            *argued(project, texts)])]
        asked = (placing(project, items, namespace, exe, rests, texts) if items or rests
                 else Placing())  # fmt: skip
        inserts = asked.inserts()
        for path, tags in _paragraph_tags(project, texts).items():
            inserts.setdefault(path, []).extend(tags)
        marked, marks = annotate_assembled(project, assembled, namespace, results, exe,
                                           inserts)  # fmt: skip
        record = paragraph_record(project)
        style, said = _style(project)
        cleaner = _Cleaner(project, namespace, {m.anchor: m for m in marks if not m.unmarked},
                           said, {place.anchor: place.items for place in asked.places},
                           Reviews(project), frozenset(record))
        trees = [(supplementary, _tree(project, ordered, supplementary, exe, style, said))
                 for supplementary in (False, True)
                 if (ordered := _ordered(project, marked, supplementary))]  # fmt: skip
        cleaner.twice = _named_twice([tree for _supplementary, tree in trees])
        cleaner.paragraphs_twice = _named_twice([tree for _supplementary, tree in trees],
                                                PARAGRAPH, "data-para")  # fmt: skip
        parts = [_written(project, tree, supplementary, exe, cleaner)
                 for supplementary, tree in trees]  # fmt: skip
        version = version_of(project)
        front = _front(project, version.printed, namespace, exe, said)
    except (BuildError, ContractError, OSError, subprocess.SubprocessError) as exc:
        raise ReadingError(str(exc)) from exc
    shown = [(anchor, items) for anchor, items in cleaner.asked.items()
             if anchor in cleaner.seen and items]  # fmt: skip
    resting = tuple((place.anchor, tuple(rests[index].record for index in place.rests))
                    for place in asked.places if place.rests and place.anchor in cleaner.seen)
    return Paper("".join(parts), tuple(marks), frozenset(cleaner.placed),
                 tuple(cleaner.figures), tuple(dict.fromkeys(said)), tuple(shown),
                 _unplaced(asked.unplaced, cleaner.asked, cleaner.seen, cleaner.twice),
                 resting, version.document, tuple(record.items()), version, front)  # fmt: skip


def _front(project, printed, namespace, exe: str, said: list[str]) -> tuple[tuple[str, str], ...]:
    """What `submit` prints in the authors' names (`approvals.front_of`), each part as HTML the
    page puts in as it is, cleaned as the paper is; "" for one there is nothing of yet."""
    out = []
    for name, text in printed:
        html = ""
        if text.strip():
            # Who did what is a role a line, and is read so.
            reads = "markdown+hard_line_breaks" if name == "credit" else "markdown"
            tree = json.loads(_pandoc(exe, project, ["-f", reads, "-t", "json"], text, said))
            clean = _Cleaner(project, namespace, {}, said).document(tree)
            html = _pandoc(exe, project, ["-f", "json", "-t", "html5", "--wrap=none",
                                          f"--id-prefix=mg-front-{name}-"],
                           json.dumps(clean), said)  # fmt: skip
        out.append((name, html))
    return tuple(out)


def _paragraph_tags(project, texts: dict[Path, str]) -> dict[Path, list[tuple[int, tuple, str]]]:
    """An empty `PARAGRAPH` span at the start of each paragraph the build tags, where the build
    puts its identifier (`roundtrip.identified`), as an insert of `annotate`'s: after a passage
    that ends there and before one that starts, so that neither takes it in."""
    from manuscript_guard.roundtrip import identified

    folder = project.path("manuscript").resolve()
    return {path: [(start, (0.5,), f'[]{{.{PARAGRAPH} data-para="{name}"}}')
                   for name, _text, start in identified(raw, path.relative_to(folder).as_posix())]
            for path, raw in texts.items()}  # fmt: skip


def _unplaced(before, asked: dict, seen, twice) -> tuple[tuple[str, str], ...]:
    """The items none of whose passages the page marks, each once with the first reason found:
    the placing's, or why the page lost a passage it placed (round 2 of #1162)."""
    shown = {one for anchor, items in asked.items() if anchor in seen for one in items}
    lost = [(one, NAMED_TWICE if anchor in twice else NOT_SHOWN)
            for anchor, items in asked.items() if anchor not in seen
            for one in items if one not in shown]  # fmt: skip
    out: dict[str, str] = {}
    for identifier, why in [*before, *lost]:
        out.setdefault(identifier, why)
    return tuple(out.items())


def _style(project) -> tuple[Path | None, list[str]]:
    """The style the paper's citations are printed in, and what to say of it: the one
    `build/manuscript.docx` was formatted in where it says (`_built_in`), the copy a co-author
    holds, and the same on every path that writes the pages, `build`, `set stage` or `checker
    build`, so that none writes them again for a style alone (round 2 of #1157). Otherwise the
    journal's (`_journals`)."""
    said, style = _built_in(project)
    return (style, []) if said else _journals(project)


def _journals(project) -> tuple[Path | None, list[str]]:
    """The style an offline build given no `--csl` formats in: the journal's where it is kept,
    else pandoc's own, saying so where the journal names one the project does not keep
    (`cli._journal_style`, which prints it). The style a live copy's citations are in too."""
    from manuscript_guard.gates.journal import _profile
    from manuscript_guard.journal_style import profile_style, stored

    document = _profile(project)
    named = profile_style(document) if document is not None else ""
    found = stored(project, named) if named else None
    if named and found is None:
        return None, [f"The journal's citation style {named} is not kept, so the paper in the "
                      "pages prints citations in pandoc's own; `manuscript-guard check` says why"]
    return (None if found is None else found.path), []


def _built_in(project) -> tuple[bool, Path | None]:
    """What `build/manuscript.docx` says of the style it was formatted in. (True, the style)
    where it was built offline in one and the record it names says which
    (`roundtrip.read_citations`, which trusts a record only where its bytes are the ones the
    document names), from the project's root as the record keeps a style inside the project.
    (True, None) where it was built offline in pandoc's own, and records none: a journal style
    kept since does not change how that copy prints (round 3 of #1157). (False, None) where it
    says nothing this can use: no copy, one built live (formatted in Zotero, in the journal's
    style), one that cannot be read, or a style no longer there."""
    from manuscript_guard.roundtrip import (
        OFFLINE_CITATIONS,
        RoundTripError,
        cited_of,
        read_citations,
    )

    build = project.path("build")
    document = build / "manuscript.docx"
    if not document.is_file():
        return False, None
    try:
        named = read_citations(build, document).get("style")
        cited = cited_of(document)
    except (RoundTripError, ValueError):
        # ValueError: a part of the document that is not UTF-8 (round 3 of #1157).
        return False, None
    if named:
        # The record first: a copy that does not say how its citations were made says
        # "offline" all the same (round 1 of #1162).
        found = Path(named)
        found = found if found.is_absolute() else project.root / found
        if not other_computer(named, project.root) and found.is_file():
            return True, found
    return (True, None) if cited == OFFLINE_CITATIONS and not named else (False, None)


def _ordered(project, marked, supplementary: bool) -> list:
    """The files of the paper or of its supplement in the order they are printed; none where
    there is no supplement."""
    from manuscript_guard.build.document import BuildError, document_files

    try:
        return document_files(project, marked, supplementary=supplementary)
    except BuildError:
        if supplementary:
            return []
        raise


def _tree(project, ordered, supplementary: bool, exe: str, style: Path | None,
          said: list[str]) -> dict:  # fmt: skip
    """One document as pandoc reads it with citeproc."""
    from manuscript_guard.build.document import _front_matter, document_nocite, document_text

    nocite = document_nocite(ordered)
    body = document_text(ordered)
    text = _front_matter(project, supplementary=supplementary, nocite=nocite) + body
    return json.loads(_pandoc(exe, project, _reading(project, body, nocite, style), text, said))


def _written(project, tree: dict, supplementary: bool, exe: str, cleaner: _Cleaner) -> str:
    """One document cleaned, and written as HTML."""
    written = _pandoc(exe, project, ["-f", "json", "-t", "html5", "--wrap=none",
                                     f"--id-prefix={PREFIXES[supplementary]}"],
                      json.dumps(cleaner.document(tree)), cleaner.said)  # fmt: skip
    document = "supplementary" if supplementary else "manuscript"
    return f'<article class="mg-doc" data-document="{document}">{written}</article>'


def _unasked(node):
    """`node` with each passage span of the view's made a plain span."""
    from manuscript_guard.checking.placing import SAID

    if isinstance(node, list):
        return [_unasked(one) for one in node]
    if not isinstance(node, dict):
        return node
    content = node.get("c")
    if node.get("t") == "Span" and isinstance(content, list) and len(content) == 2:
        (identifier, classes, pairs), inlines = content
        return {"t": "Span", "c": [[identifier, [one for one in classes if one != SAID], pairs],
                                   _unasked(inlines)]}  # fmt: skip
    return {key: _unasked(value) for key, value in node.items()}


def _named_twice(trees: list[dict], marked: str = "", attribute: str = "data-said") -> set[str]:
    """The names more than one passage span carries, in the documents and their titles alike:
    pandoc reads an attribute's character references and the title's Markdown, so a name the
    view gave may come back from a span an author wrote, however it was written (round 1 of
    #1162). Such a name is no mark of the view's.

    Only what the page shows is counted. Pandoc keeps a figure's caption again as its picture's
    alternative text, and with citeproc a citation's prefix and suffix again in the words it
    writes for the citation: neither copy is a second span (round 2 of #1162).

    With `marked` and `attribute`, the names spans of that class carry in that attribute: a
    paragraph's (`PARAGRAPH`), which a span an author wrote may carry too."""
    from manuscript_guard.checking.placing import SAID

    marked = marked or SAID
    seen: dict[str, int] = {}
    work: list = list(trees)
    while work:
        node = work.pop()
        if isinstance(node, list):
            work.extend(node)
        elif isinstance(node, dict):
            kind, content = node.get("t"), node.get("c")
            if kind == "Span" and isinstance(content, list) and content:
                (_id, classes, pairs), *_rest = content
                anchor = dict(pairs).get(attribute) if marked in classes else None
                if anchor:
                    seen[anchor] = seen.get(anchor, 0) + 1
            # A YAML key named `t` holds a value, not a node's kind (round 3 of #1162).
            if isinstance(kind, str) and kind in _SHOWN_ONCE and isinstance(content, list):
                work.extend(one for at, one in enumerate(content) if at != _SHOWN_ONCE[kind])
            else:
                work.extend(node.values())
    return {anchor for anchor, count in seen.items() if count > 1}


def _reading(project, body: str, nocite, style: Path | None) -> list[str]:
    """What pandoc is told to read a document with: citeproc over `references.bib`, as an
    offline build reads it (`build_document`), the toolkit's own entry where it is cited and the
    file holds none. Where there is no `references.bib`, citeproc prints each key it cannot
    find as it does, and says so."""
    from manuscript_guard import software
    from manuscript_guard.build.document import (
        FIGURE_CAPTION_LUA,
        _references_filter,
        beside_the_style,
        nocite_asks,
        outside_code,
        relative_to_root,
    )
    from manuscript_guard.gates.citations import bib_keys
    from manuscript_guard.zotero import find_citations

    where = Path("paper.md")
    keys = tuple(sorted({use.citekey for use in find_citations(outside_code(body), where)}))
    bib = project.path("literature") / "references.bib"
    added = software.added_bibliography(bib_keys(project), keys,
                                        project.path("build") / ".cache")  # fmt: skip
    arguments = ["-f", "markdown", "-t", "json", f"--lua-filter={FIGURE_CAPTION_LUA.resolve()}"]
    every, named = nocite_asks(nocite)
    if find_citations(body, where) or every or named:
        arguments += _references_filter(project, style, citeproc=True)
    arguments.append("--citeproc")
    arguments += [f"--bibliography={relative_to_root(project, one)}"
                  for one in (bib, added) if one is not None and one.exists()]  # fmt: skip
    if style is not None:
        arguments += [f"--csl={relative_to_root(project, style.resolve())}",
                      beside_the_style(project, style)]  # fmt: skip
    return arguments


def _pandoc(exe: str, project, arguments: list[str], given: str, said: list[str]) -> str:
    """Pandoc's output for `given`, run from the project's root and asking the web for nothing;
    what it warns of, said."""
    from manuscript_guard.build import offline
    from manuscript_guard.build.document import BuildError

    finished = subprocess.run([exe, *arguments], input=given, capture_output=True,
                              encoding="utf-8", cwd=project.root.resolve(),
                              env=offline.environment(),
                              timeout=PANDOC_SECONDS, check=False)  # fmt: skip
    if (refusal := offline.stopped(finished.stderr)) is not None:
        raise refusal
    if finished.returncode != 0:
        raise BuildError(f"pandoc could not put the paper in the pages: "
                         f"{cut(finished.stderr.strip(), 400)}")  # fmt: skip
    said += [f"Pandoc, putting the paper in the pages, says: {line.strip()}"
             for line in finished.stderr.splitlines() if line.strip()][:5]
    return finished.stdout


class _Cleaner:
    """A document tree as pandoc's JSON holds it, made safe to put in a page as it is: raw
    HTML and TeX left out, a link kept only where `_KEPT_LINK` allows, every attribute an author
    wrote taken away, each number's mark made the view's, each picture one the page fills."""

    def __init__(self, project, namespace, known: dict[str, Mark], said: list[str],
                 asked: dict[str, tuple[str, ...]] | None = None,
                 reviews=None, paragraphs: frozenset[str] = frozenset()) -> None:  # fmt: skip
        self.project = project
        #: The paragraphs the build tags, by identifier; those named once in the page, and
        #: those named more than once, by a span an author wrote too (`_named_twice`).
        self.paragraphs = paragraphs
        self.named: set[str] = set()
        self.paragraphs_twice: set[str] = set()
        self.reviews = reviews
        self.namespace = namespace
        self.known = known
        self.said = said
        self.asked = asked or {}
        self.seen: set[str] = set()
        self.twice: set[str] = set()
        self.placed: set[str] = set()
        self.figures: list[Figure] = []
        self.files: dict[Path, Figure] = {}

    def document(self, tree: dict) -> dict:
        blocks = [*_title_of(tree.get("meta") or {}, self._inner),
                  *self._inner(tree.get("blocks") or [])]
        return {**tree, "meta": {}, "blocks": blocks}

    def one(self, node):
        """A node cleaned, or None where it is left out."""
        if isinstance(node, list):
            return self._inner(node)
        if not isinstance(node, dict) or "t" not in node:
            return node
        kind, content = node["t"], node.get("c")
        if kind in ("RawBlock", "RawInline"):
            return None
        if kind == "Span" and (mark := self._mark(content)) is not None:
            return mark
        if kind == "Span" and (passage := self._asked(content)) is not None:
            return passage
        if kind == "Span" and (paragraph := self._paragraph(content)) is not None:
            return paragraph
        if kind == "Link":
            return self._link(content)
        if kind == "Image":
            return self._image(content)
        if kind in _ATTRIBUTED:
            at = _ATTRIBUTED[kind]
            content = [*content[:at], _attributes(content[at]), *content[at + 1 :]]
        return {"t": kind, "c": self.one(content)} if "c" in node else {"t": kind}

    def _inner(self, nodes: list) -> list:
        """The nodes of a list cleaned, less those left out. A null that is no node stays: a
        caption's short form is one where it has none."""
        return [kept for node in nodes if (kept := self.one(node)) is not None or node is None]

    def _mark(self, content) -> dict | None:
        """The annotated copy's mark around a number, made the view's: a span the page knows
        by its anchor, once. Any other span is an author's, and stays a plain one."""
        (_id, _classes, pairs), inlines = content
        style = dict(pairs).get("custom-style")
        if style not in _STYLE_TIER or len(inlines) != 1 or inlines[0].get("t") != "Link":
            return None
        _attributes_, shown, (target, _title) = inlines[0]["c"]
        anchor = target.removeprefix("#")
        mark = self.known.get(anchor)
        if mark is None or anchor in self.placed or _STYLE_TIER[style] != mark.tier:
            return None
        self.placed.add(anchor)
        return {"t": "Span", "c": [["", ["mg-mark", f"mg-{mark.tier}"], [["data-mark", anchor]]],
                                   self._inner(shown)]}  # fmt: skip

    def _asked(self, content) -> dict | None:
        """A passage an item asks about (`placing.py`), made the view's: a span the page knows
        by its anchor, once. Any other is an author's, and stays a plain span."""
        from manuscript_guard.checking.placing import SAID

        (_id, classes, pairs), inlines = content
        anchor = dict(pairs).get("data-said")
        if (SAID not in classes or anchor not in self.asked or anchor in self.seen
                or anchor in self.twice):  # fmt: skip
            return None
        self.seen.add(anchor)
        return {"t": "Span", "c": [["", [SAID], [["data-said", anchor]]], self._inner(inlines)]}

    def _paragraph(self, content) -> dict | None:
        """The view's empty span naming a paragraph, as the view writes it; None for any other,
        or for a name another span carries too, which is then no mark of the view's."""
        (_identifier, classes, pairs), inlines = content
        name = dict(pairs).get("data-para")
        if (PARAGRAPH not in classes or inlines or name not in self.paragraphs
                or name in self.named or name in self.paragraphs_twice):  # fmt: skip
            return None
        self.named.add(name)
        return {"t": "Span", "c": [["", [PARAGRAPH], [["data-para", name]]], []]}

    def _link(self, content) -> dict:
        attributes, inlines, (target, title) = content
        if _KEPT_LINK.match(target) and not target.startswith("#mg-n"):
            return {"t": "Link", "c": [_attributes(attributes), self._inner(inlines),
                                       [target, title]]}  # fmt: skip
        return {"t": "Span", "c": [["", [], []], self._inner(inlines)]}

    def _image(self, content) -> dict:
        """A picture as one the page fills from its data by its name, with no address."""
        _attributes_, alt, (target, _title) = content
        root = self.project.root.resolve()
        path = None if _NOT_A_FILE.match(target) else (root / target).resolve()
        figure = self._figure(target, path)
        # No passage is taken in it, as none is counted there (`_named_twice`): the page shows
        # it as no words, so a span in it is no mark a co-author sees (round 3 of #1162).
        alt = self._inner(_unasked(alt)) or _alt_of(self.project, self.namespace, path)
        attributes = ["", ["mg-figure"], [["data-figure", figure.key]]]
        return {"t": "Image", "c": [attributes, alt, ["", ""]]}

    def _figure(self, target: str, path: Path | None) -> Figure:
        """The figure at `target`, the file `path` where it names one, one for each file, read
        once: the picture, or why a page cannot carry it."""
        root = self.project.root.resolve()
        if path is not None and path in self.files:
            return self.files[path]
        named = target.rsplit("/", 1)[-1] or target
        kind = IMAGE_TYPES.get(path.suffix.lower(), "") if path is not None else ""
        address = why = ""
        if path is None or not path.is_relative_to(root) or not path.is_file():
            why = "it is not a file of the project, and the page loads nothing else"
        elif not kind:
            why = f"a browser does not show a {path.suffix} picture in a page"
        elif path.stat().st_size > MAX_IMAGE_BYTES:
            why = (f"it comes to {path.stat().st_size // 1024 // 1024} MB, over the "
                   f"{MAX_IMAGE_BYTES // 1024 // 1024} MB one picture may be")  # fmt: skip
        else:
            address = f"data:{kind};base64,{base64.b64encode(path.read_bytes()).decode('ascii')}"
        review = self.reviews.of(path) if self.reviews is not None else None
        figure = Figure(f"figure-{len(self.figures) + 1}", named, address, why, review)
        self.figures.append(figure)
        if path is not None:
            self.files[path] = figure
        if why:
            self.said.append(f"{named} is not shown in the paper in the pages: {why}")
        return figure


def _alt_of(project, namespace, path: Path | None) -> list[dict]:
    """A bound figure's alternative text, as the Word copy carries it (`gates/figure_alt.py`):
    the annotated copy places the picture without it."""
    from manuscript_guard.gates.figure_alt import printed_alt, raw_alt

    if path is None or path.parent != project.path("figures").resolve():
        return []
    raw = raw_alt(project, path.stem)
    return [{"t": "Str", "c": printed_alt(raw, namespace)}] if raw else []


def _attributes(attributes: list) -> list:
    """An element's attributes as the view has them: its identifier, which pandoc prefixes,
    citeproc's classes, and a figure's caption as the view's class; nothing an author wrote."""
    identifier, classes, pairs = attributes
    kept = [name for name in classes if name in CITEPROC_CLASSES]
    if dict(pairs).get("custom-style") == CAPTION[0]:
        kept.append(CAPTION[1])
    return [identifier, kept, []]


def _title_of(meta: dict, clean) -> list[dict]:
    """The title and the short title as the Word copy prints them, at the head of the view,
    their words cleaned by `clean` as the text's are: pandoc reads a title as Markdown, raw
    HTML and all."""
    blocks = []
    for name in ("title", "subtitle"):
        value = meta.get(name) or {}
        inlines = (value.get("c") if value.get("t") == "MetaInlines"
                   else [{"t": "Str", "c": value["c"]}] if value.get("t") == "MetaString"
                   else None)  # fmt: skip
        inlines = clean(inlines) if isinstance(inlines, list) else None
        if not inlines:
            continue
        blocks.append({"t": "Header", "c": [1, ["", ["mg-title"], []], inlines]} if name == "title"
                      else {"t": "Div", "c": [["", ["mg-subtitle"], []],
                                              [{"t": "Para", "c": inlines}]]})  # fmt: skip
    return blocks
