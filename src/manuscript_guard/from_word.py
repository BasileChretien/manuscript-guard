"""A paper written in Word, brought into a project: `init --from paper.docx`.

pandoc reads the document into its tree, with tracked changes accepted. Four things are
changed in the tree before pandoc writes it as Markdown, and nothing else:

- In a document with no paragraph in a heading style, each paragraph whose words are a
  section's name alone, in bold or not, numbered or not, in capitals or not, "**Abstract**",
  "ABSTRACT", "3. RESULTS", "**[References]{.underline}**", is made a heading
  (`typed_headings`), as many Word papers title their sections; by the closed list a PDF's
  lines are read by, so a title that names no section stays a paragraph. A title Word
  numbers, the lone paragraph of a top-level numbered list's item, is one too, and its
  list is split there. Where those cannot be placed, the paragraphs wholly in bold alone
  are, where they can be; else every typed title is a heading of level 1.
- Each table whose cells hold only paragraphs is written as a pipe table, which every reader
  here reads as rows of cells: a cell's paragraphs and line breaks are joined with spaces, a
  merged cell's text stands in its first row and column with the cells it covered left
  empty, and a second header row or a footer row becomes a row of the body. As pandoc writes
  a Word table by default, most are multiline tables, whose lines of dashes `check` refuses
  at every stage (`rule-opens-a-block`). A table with anything else in a cell, a list or
  another table, is written as a grid table, whose rows `check` reads as a table's and whose
  cells the audit does not read, and is named in what `init` prints. None is dropped.
- The pictures are saved in `manuscript/media/`, and each image points there.
- What stands before the first heading, the title page, is set aside in one HTML comment at
  the top of `main.md`: it is kept, and no gate reads it. Only where it is short enough to
  be one (`TITLE_PAGE_WORDS`); a longer run before the first heading is the paper's text, an
  introduction with no heading over it, and stays in it.

What pandoc reads from Word's Title, Author, Date and Abstract styles is its metadata. The
title goes to `paper.yaml`, each author's name to `authors.yaml` as the paper gives it, and
the abstract becomes the manuscript's `# Abstract`. pandoc reads the Abstract style so only
straight after the Title, Author and Date paragraphs; a paragraph in it elsewhere in the
title page joins that section too, found by reading the document again with its styles
(`docx+styles`) where it has a style of that name, and only where that reading is the
ordinary one block for block. A Title paragraph holding a note, a mark, a link or a
picture, which its plain text loses, is in the comment as well; the marks of
notes raised at its end are left out of the title, and kept there with it. Nothing else is
read from how a line looks: a name in capitals is a line of the title page like any other.

Once written as Markdown, the paper's typed reference list is read into
`literature/references.bib`, and each citation typed as text that names exactly one of its
entries is made `[@key]` (`typed_references`); `convert` does not do it, so the audit reads
the paper as typed.
"""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import NamedTuple

from manuscript_guard import typed_references
from manuscript_guard.contracts._schema import ContractError
from manuscript_guard.typed_references import TypedReferences

#: What runs pandoc for this module where it is not the pandoc on PATH: a function of
#: pandoc's arguments, its standard input and the paper, that returns what pandoc prints and
#: raises ContractError where pandoc fails. The in-browser audit page sets it to pandoc.wasm
#: (`manuscript_guard.web`), having no program to start; None runs the pandoc on PATH.
runner: Callable[[list[str], str | None, Path], str] | None = None

#: The first bytes of a Word 97-2003 document, an OLE compound file, which pandoc cannot read.
LEGACY_DOC = b"\xd0\xcf\x11\xe0"
#: The first bytes of a zip archive, which a .docx is.
ZIP = b"PK\x03\x04"
#: The most words set aside as a title page: a title, a long list of authors with their
#: affiliations, and an abstract of 300 words come to less. An introduction with no heading
#: above it, as APA style writes one, comes to more, and is left in the text.
TITLE_PAGE_WORDS = 600
#: Where the pictures go, from the project's root. Not `figures/`: that folder holds what an
#: analysis rendered, and G3 traces the numbers of every file in it. A picture here is
#: reviewed, described and read for its colours as any figure the paper places is
#: (`gates/placed_figures.py`).
MEDIA = "manuscript/media"
#: Simple and multiline tables off, so that a table of single-line cells is written as a pipe
#: table and any other as a grid table. With pandoc's default line of 72 columns, a table of
#: more than nine columns is too wide for a grid and was written as raw HTML: the widths are
#: left to the cells, and the line made long enough for any table.
COLUMNS = 100_000
WRITER = ["-t", "markdown-simple_tables-multiline_tables", "--wrap=none", f"--columns={COLUMNS}"]
#: How long a rule is written: pandoc's own, its default line of 72 columns. At the writer's
#: line a rule was `COLUMNS` hyphens (`_short_rules`).
RULE_WIDTH = 72
#: A rule as pandoc writes it at that line, on a line of its own after any indentation or
#: quotation marks: exactly `COLUMNS` hyphens. A paragraph's own are escaped (`\-\-`) and a
#: table's border holds `+` or `|`; a code block's line is written as it is, so a rule is
#: cut only where no text of the paper holds a run as long (`_write`).
_LONG_RULE = re.compile(rf"^([ \t>]*)-{{{COLUMNS}}}(?=\r?$)", re.MULTILINE)
#: The longest pandoc is given to read or write one paper.
PANDOC_SECONDS = 300

_JOINED = {"Para", "Plain", "Header", "LineBlock", "BlockQuote", "Div"}
_KIND = {
    "BulletList": "a list",
    "OrderedList": "a numbered list",
    "DefinitionList": "a list",
    "Table": "a table",
    "CodeBlock": "a block of code",
    "Figure": "a figure",
    "RawBlock": "raw markup",
    "HorizontalRule": "a rule",
}
_SPACE = {"t": "Space"}
_NO_ATTR = ["", [], []]


@dataclass(frozen=True)
class Converted:
    """A Word paper as `init` writes it."""

    title: str | None
    authors: tuple[str, ...]
    abstract: bool
    text: str
    media: tuple[tuple[str, bytes], ...]
    tables: int
    tables_left: tuple[str, ...]
    title_page: str
    #: The headings of the text: those in Word's heading styles, or else those made of its
    #: typed titles (`typed_headings`).
    headings: int
    #: `authors.yaml` holds the authors its author gave, and not the names in `authors`.
    authors_given: bool = False
    #: The Title paragraph holds what its plain text leaves out, and is in the comment too.
    title_noted: bool = False
    #: The footnote marks at the Title paragraph's end, left out of `title`.
    title_marks: str = ""
    #: In a document with no paragraph in a heading style, or whose heading styles were set
    #: aside (`stray_headers_set_aside`), the titles of the paragraphs that name a section
    #: alone, which were made its headings (`typed_headings`).
    typed_headings: tuple[str, ...] = ()
    #: Where no heading named the Abstract, the headings made of its run-in label or the line
    #: that names it alone, and of the typed title that ends it (`from_word_abstract`).
    abstract_headings: tuple[str, ...] = ()
    #: What `init --from` made of the typed reference list and citations (`typed_references`).
    references: TypedReferences | None = None
    #: The heading made of a run-in "Keywords:" that ends the Abstract, its label's words, or
    #: None (`from_word_abstract.keywords_heading`).
    keywords_heading: str | None = None
    #: What marks each reference list with no heading over it that a heading "References"
    #: was made over (`references_headings`), and each one none was made over as it could
    #: not be placed, with why (`Headed.unplaced`).
    references_headings: tuple[str, ...] = ()
    references_unplaced: tuple[tuple[str, str], ...] = ()
    #: Each such list none was made over as text follows it: what marks it, how many blocks
    #: of text follow it, the first one's opening words, and whether a heading ends them
    #: (`Headed.followed`).
    references_followed: tuple[tuple[str, int, str, bool], ...] = ()
    #: The lines of `text`, 0-based `[start, end)`, of each list of `references_followed`,
    #: which the audit's G6 and G14 do not read (`auditing.gates`): it ends where the field
    #: or the style ends, and the text after it is read (Basile, 2026-12-14, "exact end").
    unheaded_lines: tuple[tuple[int, int], ...] = ()


def refused(path: Path) -> str | None:
    """Why `path` is not read as a .docx, or None where it is one."""
    try:
        with path.open("rb") as handle:
            start = handle.read(4)
    except OSError as exc:
        return f"{path} could not be read: {exc.strerror or exc}"
    if start == LEGACY_DOC:
        return (f"{path} is a Word 97-2003 document (.doc), which pandoc cannot read: "
                "open it in Word and save it as .docx")  # fmt: skip
    if start != ZIP:
        return f"{path} is not a .docx: a Word document is a zip archive, and this is not one"
    return None


def convert(path: Path, *, titled: bool = False) -> Converted:
    """The paper at `path`, converted. Raises ContractError where it cannot be read. With
    `titled`, the title was given otherwise, and the Title paragraph is set aside."""
    path = Path(path)
    why = refused(path)
    if why is not None:
        raise ContractError(why)
    with tempfile.TemporaryDirectory(prefix="mg-docx-") as folder:
        tree = json.loads(_pandoc([str(path.resolve()), "-f", "docx", "-t", "json",
                                   f"--extract-media={folder}"], None, path))  # fmt: skip
        media = _pictures(tree, Path(folder))
    meta = tree.get("meta", {})
    unmarked, marks = (None, "") if titled else _without_marks(meta.get("title"))
    title = _plain_title(unmarked)
    # The Title paragraph stays in the metadata, and so goes into the comment, where `--title`
    # gives the title or where its plain text leaves something out: a note on the title names
    # the funder or the corresponding author, and was written nowhere.
    noted = not titled and "title" in meta and _marked(meta["title"])
    if not titled and not noted:
        meta.pop("title", None)
    names, others = _names(meta.pop("author", None))
    abstract = _as_blocks(meta.pop("abstract", None))
    blocks = tree["blocks"]
    headings = sum(1 for block in blocks if block["t"] == "Header")
    typed: tuple[str, ...] = ()
    unstyled = 0
    demoted = stray_headers_set_aside(blocks) if headings else None
    if demoted is not None:
        # Its heading styles are on stray lines alone, as the audit reads them
        # (docx-psych-A1 and docx-med-A2 of the real-paper corpus; Basile, 2026-11-15).
        (blocks, unstyled), headings = demoted, 0
    styled = bool(headings)
    if not headings:
        # Counted as made: "headings: 0" was printed after 14 were (PsyArXiv fyxeq_v2 of the
        # real-paper corpus).
        blocks, typed = typed_headings(blocks)
        headings = len(typed)
    shaped: tuple[str, ...] = ()
    if headings and not abstract:
        from manuscript_guard.from_word_abstract import abstract_headings

        # As the audit reads them (`text.docx_abstract`, Basile, 2026-11-14).
        blocks, shaped = abstract_headings(blocks, styled)
        headings += len(shaped)
    aside, body, title_page = _title_page(blocks, typed, unstyled)
    if aside and _names_the_abstract_style(path):
        # Read with styles, a document with no heading runs on past where its typed title
        # ended the title page here: the two are compared up to there.
        run = _styled_run(path)
        aside, styled = _abstract_styled(aside, _cut_as(aside, run) if typed else run)
        abstract = [*abstract, *styled]
    if abstract:
        body = [_heading("Abstract"), *abstract, *body]
    from manuscript_guard.from_word_abstract import keywords_heading

    body, keywords = keywords_heading(body)
    headings += keywords is not None
    headed = references_headings(path, body)
    body = headed.blocks
    headings += len(headed.made)
    converted, unconverted = _tables(body)
    forms = _forms(tree, [table for _said, table in unconverted], path)
    left = tuple(f"{said}; {form}" for (said, _table), form in zip(unconverted, forms,
                                                                    strict=True))  # fmt: skip
    aside = [*_leftovers(meta, others), *aside]
    written = _comment(_write(tree, aside, path)) + _write(tree, body, path)
    text, unheaded = _listed_lines(written)
    return Converted(title=title, authors=names, abstract=bool(abstract), text=text,
                     media=media, tables=converted, tables_left=left, title_page=title_page,
                     headings=headings, title_noted=noted,
                     title_marks=marks, typed_headings=typed,
                     abstract_headings=shaped, keywords_heading=keywords,
                     references_headings=headed.made, references_unplaced=headed.unplaced,
                     references_followed=headed.followed, unheaded_lines=unheaded)  # fmt: skip


class Headed(NamedTuple):
    """What `references_headings` made of the blocks of a paper's text."""

    blocks: list
    #: What marks each list a heading "References" was made over.
    made: tuple[str, ...]
    #: What marks each list none was made over as it could not be placed, and why
    #: (`DROPPED`, `FIRST_IN_NONE`, `FIRST_IN_SEVERAL`, `LAST_NOT_ONE`, `SHARED`).
    unplaced: tuple[tuple[str, str], ...]
    #: Each list none was made over as text follows it: what marks it, how many blocks of
    #: text follow it, the first one's opening words, and whether a heading ends them (else
    #: the end of the text does).
    followed: tuple[tuple[str, int, str, bool], ...]


#: Why no heading was made over a list (`Headed.unplaced`): pandoc wrote nothing of it, as it
#: writes nothing of a simple field's text; its first paragraph starts no block of what pandoc
#: wrote, or more than one; its last paragraph's words are not in exactly one block from
#: there; or its blocks are another list's too.
DROPPED = "pandoc writes none of it into the text, so the Markdown does not hold it"
FIRST_IN_NONE = "no block of the text starts with its first paragraph's words"
FIRST_IN_SEVERAL = "more than one block of the text starts with its first paragraph's words"
LAST_NOT_ONE = "its last paragraph's words are not in exactly one block from its first on"
SHARED = "its paragraphs are in a block another reference list's are in"

#: Where a list over which no heading was made opens and ends in the Markdown written, taken
#: out of the text once its lines are known (`_listed_lines`); each `APART` where it stands
#: between two lists, as pandoc writes `<!-- -->` between two lists that touch, so that
#: Markdown reads them as two (round 2 of #1086).
LIST_OPENS = "<!-- manuscript-guard: a reference list opens here -->"
LIST_ENDS = "<!-- manuscript-guard: a reference list ends here -->"
LIST_OPENS_APART = "<!-- manuscript-guard: a reference list opens here, after a list -->"
LIST_ENDS_APART = "<!-- manuscript-guard: a reference list ends here, before a list -->"
APART = "<!-- -->"
#: Each mark: whether it opens a list, and whether `APART` stands in its place.
_MARKS = {LIST_OPENS: (True, False), LIST_OPENS_APART: (True, True),
          LIST_ENDS: (False, False), LIST_ENDS_APART: (False, True)}  # fmt: skip
_LISTS = ("BulletList", "OrderedList")


def references_headings(path: Path, blocks: list) -> Headed:
    """`blocks`, the text pandoc read from the paper at `path`, with a heading "References"
    made over each reference list a reference manager's field or style marks and no heading
    names, as the audit reads one (`audit.docx_bibliography_spans`, `reference_lists.Listed`),
    at the level of the text's top headings. Markdown marks a list by its heading alone, so
    G14 read such a list as the text before it, and asked about its authors' initials as
    short forms (the bibr comparison, Basile, 2026-12-14).

    The list's first paragraph is the one block it starts, its letters and digits compared,
    and its last the one block from there that holds its last paragraph's; where either is
    not one block, none is guessed and no heading is made (`_unplaced`). Nor is one made
    where text follows the list before the next heading at the level a heading over it would
    take, a deeper heading's section among it: a heading over the list would put that text
    under it, and `check` would pass over it with the list (Basile, 2026-12-14, "No heading
    there"; round 2 of #1086). The list is marked instead, for the audit to leave unread
    (`LIST_OPENS`, `unheaded_lines`), and `check` reads it as text until the author gives it
    a heading."""
    from manuscript_guard.audit import docx_bibliography_spans
    from manuscript_guard.text.docx import NotADocx, read_docx_text
    from manuscript_guard.text.reference_lists import Listed

    try:
        document = read_docx_text(path)
    except (NotADocx, OSError):
        return Headed(blocks, (), (), ())
    unheaded = [span for span in docx_bibliography_spans(document)
                if isinstance(span, Listed) and not span.headed]  # fmt: skip
    if not unheaded:
        return Headed(blocks, (), (), ())
    lines = document.body.split("\n")
    keys = [_letters(text_of(block)) for block in blocks]
    level = _made_level(blocks)
    placed: list[tuple[int, str]] = []
    followed: list[tuple[int, int, str, list, bool]] = []
    unplaced: list[tuple[str, str]] = []
    taken: set[int] = set()
    for span in unheaded:
        first_words, last_words = _letters(lines[span[0]]), _letters(lines[span[1] - 1])
        first = _one_block(keys, first_words)
        last = None if first is None else _last_block(keys, last_words, first)
        if first is None or last is None or taken & set(range(first, last + 1)):
            unplaced.append((span.by, _unplaced(keys, first_words, first, last)))
            continue
        taken |= set(range(first, last + 1))
        after, ended = _followed_by(blocks, last, level)
        if after:
            followed.append((first, last, span.by, after, ended))
        else:
            placed.append((first, span.by))
    # Each made block by its place, an end before what opens at the same place.
    inserts = [(at, 1, _heading("References", level)) for at, _by in placed]
    for first, last, _by, _after, _ended in followed:
        opens = LIST_OPENS_APART if _between_lists(blocks, first) else LIST_OPENS
        ends = LIST_ENDS_APART if _between_lists(blocks, last + 1) else LIST_ENDS
        inserts += [(first, 1, _raw(opens)), (last + 1, 0, _raw(ends))]
    made = list(blocks)
    for at, _rank, block in sorted(inserts, key=lambda one: one[:2], reverse=True):
        made.insert(at, block)
    followed.sort(key=lambda one: one[0])
    return Headed(made, tuple(by for _at, by in sorted(placed)), tuple(unplaced),
                  tuple((by, len(after), _opening(after[0]), ended)
                        for _first, _last, by, after, ended in followed))  # fmt: skip


def _one_block(keys: list[str], first: str) -> int | None:
    """The one block whose letters and digits start with `first`, a list's first
    paragraph's; None where none does, or more than one."""
    starts = [at for at, key in enumerate(keys) if first and key.startswith(first)]
    return starts[0] if len(starts) == 1 else None


def _last_block(keys: list[str], last: str, first: int) -> int | None:
    """The one block from `first` on whose letters and digits hold `last`, a list's last
    paragraph's: the list's own, or one that holds the whole list, as a list Word numbers is
    one block; None where none does, or more than one."""
    holding = [at for at in range(first, len(keys)) if last and last in keys[at]]
    return holding[0] if len(holding) == 1 else None


def _unplaced(keys: list[str], first_words: str, first: int | None, last: int | None) -> str:
    """Why a list whose first paragraph's letters and digits are `first_words`, found as the
    block `first` and the block `last` (`_one_block`, `_last_block`), was not placed."""
    if first is None:
        if not any(first_words and first_words in key for key in keys):
            return DROPPED
        starts = sum(1 for key in keys if first_words and key.startswith(first_words))
        return FIRST_IN_SEVERAL if starts > 1 else FIRST_IN_NONE
    return LAST_NOT_ONE if last is None else SHARED


def _followed_by(blocks: list, last: int, level: int) -> tuple[list, bool]:
    """The blocks after `blocks[last]` that hold words, up to the next heading of `level` or
    above, a deeper one among them, as a deeper heading's section falls under a heading of
    `level` made over the list (`gates.language._region`); and whether such a heading ends
    them, where the end of the text does not."""
    after = []
    for block in blocks[last + 1 :]:
        if block["t"] == "Header" and block["c"][0] <= level:
            return after, True
        if _letters(text_of(block)):
            after.append(block)
    return after, False


def _between_lists(blocks: list, at: int) -> bool:
    """Whether `blocks[at]` and the block before it are both lists, which pandoc writes
    `<!-- -->` between."""
    return 0 < at < len(blocks) and all(blocks[one]["t"] in _LISTS for one in (at - 1, at))


def _made_level(blocks: list) -> int:
    """The level of a heading made over a list: the text's top headings', or 1 where it has
    none."""
    return min((block["c"][0] for block in blocks if block["t"] == "Header"), default=1)


def _opening(block: object, words: int = 8) -> str:
    """The first `words` words of what a block says, as plain text."""
    said = text_of(block).split()
    return " ".join(said[:words]) + (" ..." if len(said) > words else "")


def _raw(text: str) -> dict:
    """A block pandoc writes in Markdown as `text`, on its own line."""
    return {"t": "RawBlock", "c": ["markdown", text]}


def _listed_lines(text: str) -> tuple[str, tuple[tuple[int, int], ...]]:
    """`text` without the marks of where each list no heading was made over opens and ends
    (`_MARKS`), each with the blank line pandoc writes after a block, but for `APART` in the
    place of one that stood between two lists, once; and each such list's lines in the text
    so left, 0-based `[start, end)`."""
    kept: list[str] = []
    found: list[tuple[int, int]] = []
    opened: int | None = None
    lines = text.split("\n")
    at = 0
    while at < len(lines):
        line = lines[at]
        if line not in _MARKS:
            kept.append(line)
            at += 1
            continue
        opens, apart = _MARKS[line]
        if not opens and opened is not None:
            found.append((opened, len(kept)))
            opened = None
        at += 2 if at + 1 < len(lines) and not lines[at + 1] else 1
        if apart and APART not in kept[-2:]:
            kept += [APART, ""]
        if opens:
            opened = len(kept)
    return "\n".join(kept), tuple(found)


def _letters(text: str) -> str:
    """The letters and digits of `text`, in small letters: what a paragraph as the audit
    reads it and as pandoc reads it share, whatever each makes of its spaces and marks."""
    return "".join(character for character in text.casefold() if character.isalnum())


def _pandoc(arguments: list[str], given: str | None, path: Path) -> str:
    """What pandoc prints, its lines ended by a line feed alone, as `audit.read_text` reads a
    paper: the pandoc on Windows ends them "\\r\\n", and every reader of the text read a line
    with "\\r" at its end; `count_tables` read no table in it, so `audit --journal` said
    that not all of a .docx's tables were counted, on Windows alone (2026-11-25)."""
    said = _run_pandoc(arguments, given, path)
    return said.replace("\r\n", "\n").replace("\r", "\n")


def _run_pandoc(arguments: list[str], given: str | None, path: Path) -> str:
    from manuscript_guard.build.document import BuildError, pandoc

    if runner is not None:
        return runner(arguments, given, path)
    try:
        command = [pandoc(), *arguments]
    except BuildError as exc:
        raise ContractError(f"{exc}; init needs it to read {path.name}") from None
    try:
        finished = subprocess.run(
            command, input=None if given is None else given.encode("utf-8"),
            capture_output=True, timeout=PANDOC_SECONDS, check=False,
        )  # fmt: skip
    except subprocess.TimeoutExpired:
        raise ContractError(f"pandoc did not finish {path.name} within {PANDOC_SECONDS} s; "
                            "nothing was made") from None  # fmt: skip
    if finished.returncode != 0:
        said = finished.stderr.decode("utf-8", errors="replace").strip()
        raise ContractError(f"pandoc could not convert {path.name}, so nothing was made: {said}")
    return finished.stdout.decode("utf-8")


def _write(tree: dict, blocks: list, path: Path) -> str:
    """The blocks as pandoc writes them in Markdown, a paragraph to a line, padded to no
    line of the writer's (`_unpadded`, `_short_rules`)."""
    if not blocks:
        return ""
    given = json.dumps({"pandoc-api-version": tree["pandoc-api-version"], "meta": {},
                        "blocks": _unpadded(blocks)})  # fmt: skip
    written = _pandoc(["-f", "json", *WRITER], given, path)
    return written if "-" * COLUMNS in given else _short_rules(written)


def _unpadded(node: object) -> object:
    """A copy of `node` with every table's widths left to its cells, at any depth, as
    `_tables` leaves the text's. A table kept its Word columns' widths in the title page set
    aside, in a cell and in a table left as it came, and pandoc spread them over the
    writer's whole line of 100,000 columns (`WRITER`): 22,000 characters of text came to
    5.2 MB of Markdown, every rule of G6 and G14 read it, and the audit timed out (zenodo
    10010235, in the robustness sweep of 2026-11-21)."""
    if isinstance(node, list):
        return [_unpadded(item) for item in node]
    if not isinstance(node, dict):
        return node
    copied = {key: _unpadded(value) for key, value in node.items()}
    if copied.get("t") == "Table":
        copied["c"][2] = [[spec[0], {"t": "ColWidthDefault"}] for spec in copied["c"][2]]
    return copied


def _short_rules(markdown: str) -> str:
    """`markdown` with each rule `RULE_WIDTH` hyphens long, where pandoc wrote it as long as
    the writer's line, 100,000 hyphens (`_LONG_RULE`). The rule is pandoc's own, so it stands
    apart from the blocks about it as pandoc puts it, and reads back as it did: written as
    raw Markdown instead, it stood on the line under a plain paragraph, under another rule
    and over a plain paragraph, and read back as a heading or a table (rounds 1 to 3 of
    #732). A rule in a table's cell is no line of its own and keeps the line's length, and so
    does every rule of a paper whose text holds a run as long (DESIGN.md, Known gaps)."""
    return _LONG_RULE.sub(lambda found: found[1] + "-" * RULE_WIDTH, markdown)


def _comment(markdown: str) -> str:
    """What is set aside, in one HTML comment that nothing in it can close."""
    if not markdown.strip():
        return ""
    kept = markdown.strip().replace("-->", "--&gt;")
    return (
        "<!--\nSet aside by `manuscript-guard init --from`: what stood before the first "
        "heading of the Word document, and what its title styles held that paper.yaml and "
        "authors.yaml do not. No gate reads this comment and the build does not print it. "
        "Move into the text below anything that belongs to the paper, an abstract for one.\n\n"
        f"{kept}\n-->\n\n"
    )


def _pictures(tree: dict, folder: Path) -> tuple[tuple[str, bytes], ...]:
    """Each picture pandoc saved under `folder`, by its path in the project, with every image
    pointed at that path. pandoc saves them in `media/`, which the path in the project leaves
    out; one saved elsewhere in `folder` keeps the rest of its path, so that no image points
    into `folder`, which is deleted once read. An image that points outside `folder`, a web
    address, was not saved by pandoc and is left as it is."""
    base = folder.resolve()
    found: dict[str, bytes] = {}
    whence: dict[str, Path] = {}
    for image in _walk([*tree.get("meta", {}).values(), tree["blocks"]], "Image"):
        target = Path(image["c"][2][0])
        try:
            inside = target.resolve().relative_to(base)
        except (ValueError, OSError):
            continue
        parts = inside.parts[1:] if inside.parts[:1] == ("media",) else inside.parts
        name = "/".join([MEDIA, *parts])
        if name not in found:
            found[name] = target.read_bytes()
            whence[name] = inside
        elif whence[name] != inside:
            raise ContractError(f"pandoc saved two pictures of the Word paper that would both "
                                f"be {name}; nothing was made")  # fmt: skip
        image["c"][2][0] = name
    return tuple(sorted(found.items()))


def _walk(node: object, kind: str):
    """Each element of `kind` in the tree, outermost first."""
    if isinstance(node, dict):
        if node.get("t") == kind:
            yield node
        yield from _walk(node.get("c"), kind)
    elif isinstance(node, list):
        for item in node:
            yield from _walk(item, kind)


def _in_the_body(node: object, kind: str):
    """Each element of `kind` in the tree but in a note's text, which the audit reads apart
    from the body (round 2 of #688)."""
    if isinstance(node, dict) and node.get("t") == "Note":
        return
    if isinstance(node, dict):
        if node.get("t") == kind:
            yield node
        yield from _in_the_body(node.get("c"), kind)
    elif isinstance(node, list):
        for item in node:
            yield from _in_the_body(item, kind)


#: The blocks whose text ends with a space, so that two of them do not run together.
_BLOCKS = frozenset({"Para", "Plain", "Header", "LineBlock", "CodeBlock"})


def text_of(node: object) -> str:
    """What a piece of pandoc's tree says, as plain text: a picture's description and a
    note's text are left out, and an identifier or a link's address is not text."""
    if isinstance(node, list):
        return "".join(text_of(item) for item in node)
    if not isinstance(node, dict):
        return ""
    kind = node.get("t")
    if kind in ("Str", "MetaString"):
        return node["c"]
    if kind in ("Space", "SoftBreak", "LineBreak"):
        return " "
    if kind in ("Code", "Math", "RawInline", "CodeBlock"):
        return node["c"][1] + (" " if kind == "CodeBlock" else "")
    if kind in ("Image", "Note"):
        return ""
    inner = text_of(node.get("c"))
    return inner + " " if kind in _BLOCKS else inner


def _words(blocks: list) -> int:
    return len(text_of(blocks).split())


def _plain_title(value: dict | None) -> str | None:
    """The Title paragraph as plain text: its pictures and notes left out, its lines joined."""
    if value is None:
        return None
    title = " ".join(text_of(value).split())
    return title or None


#: A superscript that is a footnote's mark: digits or the usual signs, several with commas.
_MARK = re.compile(r"[\d*†‡§¶‖#]+(?:\s*,\s*[\d*†‡§¶‖#]+)*")
#: What stands between two marks, in the line rather than raised with them.
_BETWEEN = re.compile(r"\s*,\s*")
_GAPS = frozenset({"Space", "SoftBreak", "LineBreak"})


def _without_marks(value: dict | None) -> tuple[dict | None, str]:
    """The Title paragraph without the footnote marks at its end, and those marks as they
    read. `text_of` keeps a superscript's text and glues it on, and "a fall¹" was the title
    "a fall1". Only a superscript at the end, of digits or the usual signs, is taken for a
    mark: "CD4⁺ T cells", "Na⁺" and a superscript inside the title are the title's."""
    if value is None:
        return None, ""
    value = json.loads(json.dumps(value))
    if value.get("t") == "MetaInlines":
        inlines = value["c"]
    elif value.get("t") == "MetaBlocks" and value["c"] and value["c"][-1]["t"] in ("Para", "Plain"):
        inlines = value["c"][-1]["c"]
    else:
        return value, ""
    end = _trimmed(inlines, len(inlines))
    cut = end
    while cut and _is_mark(inlines[cut - 1]):
        cut = _trimmed(inlines, cut - 1)
        if cut and inlines[cut - 1]["t"] == "Str" and _BETWEEN.fullmatch(inlines[cut - 1]["c"]):
            further = _trimmed(inlines, cut - 1)
            if further and _is_mark(inlines[further - 1]):
                cut = further
    if cut == end or not text_of(inlines[:cut]).strip():
        return value, ""
    marks = text_of(inlines[cut:end]).strip()
    del inlines[cut:]
    return value, marks


def _trimmed(inlines: list, end: int) -> int:
    while end and inlines[end - 1]["t"] in _GAPS:
        end -= 1
    return end


def _is_mark(inline: dict) -> bool:
    return inline["t"] == "Superscript" and bool(_MARK.fullmatch(text_of(inline).strip()))


#: What `text_of` leaves out of a paragraph, or keeps only part of: a note, a picture, a
#: link's address. A superscript is kept as text, but stands for a mark.
_DROPPED = ("Superscript", "Note", "Image", "Link")


def _marked(value: object) -> bool:
    """Whether `value` holds something its plain text does not carry whole."""
    return any(next(_walk(value, kind), None) for kind in _DROPPED)


#: What a name does not hold: a list of several, an affiliation's number or mark, a note.
_NOT_A_NAME = re.compile(r"[,;&*†‡§\d]|\band\b", re.IGNORECASE)


def _names(value: dict | None) -> tuple[tuple[str, ...], list]:
    """The names of Word's Author paragraphs, one name each, and the paragraphs that are not
    one name, which are set aside with the title page."""
    if value is None:
        return (), []
    entries = value["c"] if value.get("t") == "MetaList" else [value]
    names: list[str] = []
    others: list = []
    for entry in entries:
        said = " ".join(text_of(entry).split())
        if not said:
            continue
        if _marked(entry) or _NOT_A_NAME.search(said):
            others.append(entry)
        else:
            names.append(said)
    return tuple(names), others


def _as_blocks(value: dict | None) -> list:
    if value is None:
        return []
    if value.get("t") == "MetaBlocks":
        return value["c"]
    if value.get("t") == "MetaInlines":
        return [{"t": "Para", "c": value["c"]}]
    if value.get("t") == "MetaList":
        return [block for item in value["c"] for block in _as_blocks(item)]
    if value.get("t") == "MetaString":
        return [{"t": "Para", "c": [{"t": "Str", "c": value["c"]}]}]
    return []


def _leftovers(meta: dict, others: list) -> list:
    """The metadata no file of the project takes, a paragraph each, labelled with its style."""
    out = []
    for entry in others:
        out += _labelled("Author", _as_blocks(entry))
    for key in sorted(meta):
        out += _labelled(key.capitalize(), _as_blocks(meta[key]))
    return out


def _labelled(label: str, blocks: list) -> list:
    if not blocks:
        return []
    first = blocks[0]
    if first["t"] in ("Para", "Plain"):
        inlines = [{"t": "Str", "c": f"{label}:"}, _SPACE, *first["c"]]
        return [{"t": "Para", "c": inlines}, *blocks[1:]]
    return [{"t": "Para", "c": [{"t": "Str", "c": f"{label}:"}]}, *blocks]


#: The paragraph style pandoc reads as the abstract, where it stands after the title.
ABSTRACT_STYLE = "Abstract"


def _local(name: str) -> str:
    """An element's or an attribute's name without its namespace."""
    return name.rpartition("}")[2]


def _attribute(element, name: str) -> str | None:
    """The value of the attribute of `element` called `name`, in any namespace, or None."""
    return next((value for key, value in element.attrib.items() if _local(key) == name), None)


def _names_the_abstract_style(path: Path) -> bool:
    """Whether the paper has a style named Abstract, in any case: by its name, or by its id
    where it has none. pandoc (3.9.0.2) reads a paper's styles from `word/styles.xml` alone,
    names each by its name or else its id, and gives a paragraph in a style that part does
    not define no style; so where none is named so, the reading with styles
    (`_styled_run`) finds no paragraph in the Abstract style, and is not made. Most Word
    papers have none: 49 of the 50 of the robustness sweep of 2026-11-21, of which 29 pandoc
    read a second time for nothing, a quarter of the time it took to convert the 50. The
    elements are found by their names in any namespace: pandoc goes by the `w:` prefix, which
    a Strict Open XML document binds to another (round 1 of #752). True where the part cannot
    be read, so that pandoc's reading decides."""
    from manuscript_guard.safexml import UnsafeDocument, open_archive, read_part

    try:
        with open_archive(path) as archive:
            if "word/styles.xml" not in archive.namelist():
                return False
            styles = read_part(archive, "word/styles.xml", what=f"{path.name}:word/styles.xml")
    except UnsafeDocument:
        return True
    for style in styles.iter():
        if _local(style.tag) != "style":
            continue
        names = [child for child in style if _local(child.tag) == "name"]
        said = _attribute(names[0], "val") if names else None
        named = said if said is not None else _attribute(style, "styleId") or ""
        if named.casefold() == ABSTRACT_STYLE.casefold():
            return True
    return False


def _styled_run(path: Path) -> list[tuple[dict, str | None]]:
    """The blocks before the first heading as pandoc reads them with each paragraph's style
    (`docx+styles`), each with the style it is in, or None; with the styles taken off, so
    that they compare with the blocks of the ordinary reading."""
    tree = json.loads(_pandoc([str(path.resolve()), "-f", "docx+styles", "-t", "json"], None, path))
    run: list[tuple[dict, str | None]] = []
    for block in tree["blocks"]:
        if block.get("t") == "Header":
            break
        style = _custom_style(block)
        if style is None:
            run.append((_unstyled(block), None))
        else:
            run += [(inner, style) for inner in _unstyled(block["c"][1])]
    return run


def _custom_style(node: dict) -> str | None:
    """The style of a Div or a Span `docx+styles` wraps a paragraph or a run in."""
    if node.get("t") not in ("Div", "Span"):
        return None
    identifier, classes, pairs = node["c"][0]
    if identifier or classes or len(pairs) != 1 or pairs[0][0] != "custom-style":
        return None
    return pairs[0][1]


def _unstyled(node: object) -> object:
    """A piece of the tree with every style's Div and Span taken off and each image's address
    left out, which the ordinary reading has elsewhere: what the two readings share."""
    if isinstance(node, list):
        out: list = []
        for item in node:
            if isinstance(item, dict) and _custom_style(item) is not None:
                out.extend(_unstyled(item["c"][1]))
            else:
                out.append(_unstyled(item))
        return out
    if not isinstance(node, dict):
        return node
    if node.get("t") == "Image":
        attr, words, (_target, title) = node["c"]
        return {"t": "Image", "c": [_unstyled(attr), _unstyled(words), ["", title]]}
    return {key: _unstyled(value) for key, value in node.items()}


def _cut_as(aside: list, run: list[tuple[dict, str | None]]) -> list[tuple[dict, str | None]]:
    """The reading with styles up to where the title page `aside` ends, and where a typed
    title made the first heading of a list's item, with that list cut where the title page
    cut it: the items before the title, which end the title page, and none after
    (`typed_headings`; round 1 of #682). A list there that does not begin with those items
    is left whole, and the two readings then differ, as they did."""
    cut = run[: len(aside)]
    if not cut or aside[-1].get("t") != "OrderedList":
        return cut
    block, style = cut[-1]
    kept = _unstyled(aside[-1])
    items = kept["c"][1]
    if block.get("t") == "OrderedList" and block["c"][0] == kept["c"][0] and \
            block["c"][1][: len(items)] == items:  # fmt: skip
        cut[-1] = (kept, style)
    return cut


def _abstract_styled(aside: list, styled: list[tuple[dict, str | None]]) -> tuple[list, list]:
    """The title page less its paragraphs in the Abstract style, and those paragraphs: what
    pandoc reads as the abstract only straight after the title, author and date. Taken only
    where the reading with styles is, its styles taken off, the ordinary one block for
    block; otherwise all is left set aside, as before."""
    if [block for block, _style in styled] != _unstyled(aside):
        return aside, []
    lifted = [block for block, (_b, style) in zip(aside, styled, strict=True)
              if style == ABSTRACT_STYLE and block["t"] in ("Para", "Plain")]  # fmt: skip
    if not lifted:
        return aside, []
    kept = [block for block, (_b, style) in zip(aside, styled, strict=True)
            if not (style == ABSTRACT_STYLE and block["t"] in ("Para", "Plain"))]  # fmt: skip
    return kept, lifted


def _heading(text: str, level: int = 1, identifier: str | None = None) -> dict:
    """A heading of `text`, its identifier `text` in small letters unless one is given; ""
    leaves it to pandoc, which writes none and makes one when it reads the heading back:
    "competing interests", with its space, was written `{#competing interests}`."""
    words = text.split()
    inlines: list = []
    for word in words:
        inlines += [_SPACE, {"t": "Str", "c": word}] if inlines else [{"t": "Str", "c": word}]
    named = text.lower() if identifier is None else identifier
    return {"t": "Header", "c": [level, [named, [], []], inlines]}


#: Inlines that change only how their words look, whose words a typed title's can be: what
#: pandoc writes for bold, underlined words, small capitals and italics, and a span (a
#: highlight, a character style), each with where its words are. The gaps between words are
#: `_GAPS`, above.
_LOOKS = {"Strong": None, "Underline": None, "SmallCaps": None, "Emph": None, "Span": 1}


def _words_only(inlines: list) -> bool | None:
    """Whether `inlines` hold a word; None where they hold anything but words and how they
    look, a note, a link, a picture, code or maths, which a title does not."""
    found = False
    for node in inlines:
        kind = node.get("t")
        if kind in _GAPS:
            continue
        if kind == "Str":
            found = True
            continue
        if kind not in _LOOKS:
            return None
        inner = _words_only(node["c"][_LOOKS[kind]] if _LOOKS[kind] is not None else node["c"])
        if inner is None:
            return None
        found = found or inner
    return found


def _in_bold(inlines: list, bold: bool = False) -> bool:
    """Whether every word of `inlines` is in bold, in a Strong."""
    return all(bold if node.get("t") == "Str" else node.get("t") not in _LOOKS or _in_bold(
        node["c"][_LOOKS[node["t"]]] if _LOOKS[node["t"]] is not None else node["c"],
        bold or node["t"] == "Strong") for node in inlines)  # fmt: skip


def _levels(blocks: list, found: list, section_levels) -> tuple[int, ...] | None:
    from manuscript_guard.from_word_abstract import keywords_block

    ends = [at for at, _name, _typed in found[1:]] + [len(blocks)]
    worded = [_words(blocks[at + 1 : end]) > 0
              for (at, _name, _typed), end in zip(found, ends, strict=True)]  # fmt: skip
    # A run-in "Keywords:" under the Abstract's own words ends it, as the audit reads it
    # (`text.docx.keywords_line`; Basile, 2026-11-15).
    ended = [keywords_block(blocks, at + 1, end) is not None
             for (at, _name, _typed), end in zip(found, ends, strict=True)]  # fmt: skip
    return section_levels([name for _at, name, _typed in found], worded, ended)


def typed_headings(blocks: list) -> tuple[list, tuple[str, ...]]:
    """`blocks` with each paragraph whose words are a section's name alone
    (`section_name_alone`), in bold or not, numbered or not, in capitals or not, "Abstract",
    "**Abstract**", "ABSTRACT", "3. RESULTS", "**[References]{.underline}**", "**2.
    Methods**", made a heading, and their titles. For a document with no paragraph in a
    heading style, where such a paragraph is how its sections are titled: read as a
    paragraph, the title page, a glossary, the statements and the reference list were prose
    to every gate, and a title not in bold was prose to the audit too, so its Abstract went
    unfound (Basile, 2026-11-11, after 52 real preprints). Only a top-level paragraph, which
    a list's item, a table's cell and a caption are not, and only by the closed list of
    names a PDF's line is read by, so "Our cohort" and a sentence that opens with "Results"
    stay text. A structured abstract's titles are the Abstract's, at level 2, where
    `section_levels` can place them. Where it cannot place them all, those wholly in bold
    alone are made headings, where it can place those, as the audit places them, and a
    plain title is left a paragraph; else every typed title is made a heading of level 1,
    and the Abstract ends at its first. A heading is titled with the paragraph's words, its
    number kept and a colon or a stop after it left out, "2. Methods".
    A top-level numbered list's item that is one paragraph naming a section alone is read
    as such a paragraph, a title Word numbers, "1. INTRODUCTION" (Basile, 2026-11-14); made
    a heading, it splits its list there, the items before and after it lists of their own.
    Its heading is titled with its words alone: pandoc numbers a list's items by its own
    count, not Word's, and gave "5. METHODS" where Word prints "2. METHODS" (docx-educ-A3 of
    the real-paper corpus), so the number is not written."""
    blocks, lists, found, levels = _typed_titles(blocks)
    if not found:
        return _closed_lists(blocks, lists), ()
    levels = levels or (1,) * len(found)
    out = list(blocks)
    for (at, _name, typed), level in zip(found, levels, strict=True):
        out[at] = _heading(typed, level, identifier="")
    return _closed_lists(out, lists), tuple(typed for _at, _name, typed in found)


def _typed_titles(blocks: list) -> tuple[list, list, list[tuple[int, str, str]],
                                         tuple[int, ...] | None]:  # fmt: skip
    """`blocks` with their lists opened at each title (`_opened_lists`), the lists, each
    typed title `typed_headings` makes a heading of, by place, name and words, and their
    levels, None where they cannot be placed."""
    from manuscript_guard.text.section_names import section_levels, section_name_alone

    blocks, lists = _opened_lists(blocks, section_name_alone)
    found: list[tuple[int, str, str]] = []
    for at, block in enumerate(blocks):
        if block.get("t") != "Para" or not _words_only(block["c"]):
            continue
        typed = " ".join(text_of(block["c"]).split())
        name = section_name_alone(typed)
        if name is not None:
            found.append((at, name, typed.rstrip(" :.")))
    if not found:
        return blocks, lists, found, None
    levels = _levels(blocks, found, section_levels)
    bold = [one for one in found if _in_bold(blocks[one[0]]["c"])]
    if levels is None and bold and (placed := _levels(blocks, bold, section_levels)):
        found, levels = bold, placed  # as the audit falls back (round 3 of #641)
    return blocks, lists, found, levels


def stray_headers_set_aside(blocks: list) -> tuple[list, int] | None:
    """`blocks` with each top-level heading made a paragraph of its own words, exactly,
    where the paper's heading styles are set aside as the audit sets them aside
    (`text.docx.styles_set_aside`): no heading, a table's cell's among them, names a section
    alone, each is a stray line, before the first typed title or a sentence, and its typed
    titles can be placed and name an Abstract and a Results; with how many headings there
    were, a cell's counted as the audit counts it; None otherwise. Its typed titles are then
    made its headings (`typed_headings`), as in a paper with no heading style."""
    from manuscript_guard.text.docx import styles_set_aside

    demoted = [{"t": "Para", "c": block["c"][2]} if block["t"] == "Header" else block
               for block in blocks]  # fmt: skip
    made = {id(block) for block, was in zip(demoted, blocks, strict=True) if block is not was}
    opened, _lists, found, levels = _typed_titles(demoted)
    first = found[0][0] if found else len(opened)
    styled: list[tuple[str, bool]] = []
    for at, block in enumerate(opened):
        # A heading made a paragraph stands in `opened` as it is, a list's item never.
        inlines = [block["c"]] if id(block) in made else [
            header["c"][2] for header in _in_the_body(block, "Header")]
        styled += [(" ".join(text_of(one).split()), at < first) for one in inlines]
    titles = [typed for _at, _name, typed in found]
    if not styles_set_aside(styled, titles, levels is not None):
        return None
    return demoted, len(styled)


def _opened_lists(blocks: list, named) -> tuple[list, list]:
    """`blocks` with each top-level numbered list opened at each item that is one paragraph
    of words naming a section alone (`named`), that item a paragraph standing where it was,
    and the items between such items a list each; and for each block, None, or the list it
    came from by its place and attributes, with its items as `(place, item)`."""
    opened: list = []
    lists: list = []
    for at, block in enumerate(blocks):
        items = block["c"][1] if block.get("t") == "OrderedList" else []
        titles = [_titles_a_section(item, named) for item in items]
        if not any(titles):
            opened.append(block)
            lists.append(None)
            continue
        attributes = block["c"][0]
        run: list = []
        for place, (item, title) in enumerate(zip(items, titles, strict=True)):
            if title and run:
                opened.append(_numbered(attributes, run))
                lists.append((at, attributes, run))
            if title:
                opened.append({"t": "Para", "c": item[0]["c"]})
                lists.append((at, attributes, [(place, item)]))
                run = []
            else:
                run.append((place, item))
        if run:
            opened.append(_numbered(attributes, run))
            lists.append((at, attributes, run))
    return opened, lists


def _numbered(attributes: list, items: list) -> dict:
    """A numbered list of `items`, `(place, item)`, numbered from where the first stood in
    the list of `attributes`."""
    start, style, delimiter = attributes
    return {"t": "OrderedList", "c": [[start + items[0][0], style, delimiter],
                                      [item for _place, item in items]]}  # fmt: skip


def _titles_a_section(item: list, named) -> bool:
    """Whether a list's item is one paragraph whose words name a section alone."""
    if len(item) != 1 or item[0].get("t") not in ("Para", "Plain") or not _words_only(
            item[0]["c"]):  # fmt: skip
        return False
    return named(" ".join(text_of(item[0]["c"]).split())) is not None


def _closed_lists(blocks: list, lists: list) -> list:
    """`blocks` with each list `_opened_lists` opened closed again around what was made a
    heading in it: the items between two headings, or before or after one, a list, each
    numbered from where it stood in pandoc's."""
    out: list = []
    held: tuple[int, list, list] | None = None
    for block, came in zip(blocks, lists, strict=True):
        if held is not None and (came is None or block["t"] == "Header" or came[0] != held[0]):
            out.append(_numbered(held[1], held[2]))
            held = None
        if came is None or block["t"] == "Header":
            out.append(block)
            continue
        if held is None:
            held = (came[0], came[1], [])
        held[2].extend(came[2])
    if held is not None:
        out.append(_numbered(held[1], held[2]))
    return out


def _title_page(blocks: list, typed: tuple[str, ...] = (), unstyled: int = 0
                ) -> tuple[list, list, str]:  # fmt: skip
    """The blocks set aside, the blocks of the text, and what was done, in words. `typed`
    are the titles of the headings made from paragraphs that name a section alone
    (`typed_headings`), and `unstyled` the paragraphs in a heading style made paragraphs
    (`stray_headers_set_aside`)."""
    first = next((at for at, block in enumerate(blocks) if block["t"] == "Header"), None)
    if first is None:
        return [], blocks, (
            "no paragraph is in a heading style, and none names a section alone, so nothing "
            "was set aside as the title page; a section whose title is no section's name is "
            "not a section to any gate")
    made = ""
    if typed:
        named = ("the paragraph that names a section alone was made a heading"
                 if len(typed) == 1 else f"the {len(typed)} paragraphs that name a section "
                 "alone were made its headings")  # fmt: skip
        made = f"{_why_typed(unstyled)}, so {named} ({', '.join(typed)}); "
    if first == 0:
        return [], blocks, f"{made}the document opens on a heading, so nothing was set aside"
    if typed and not _opens_a_paper(typed[0]):
        # A short paper with no heading but a bold "References" is its own text up to there,
        # not a title page (round 1 of #598).
        return [], blocks, (f"{made}the first, {typed[0]}, opens no paper, so nothing was set "
                            "aside as a title page")  # fmt: skip
    before = blocks[:first]
    words = _words(before)
    if words > TITLE_PAGE_WORDS:
        return [], blocks, (
            f"{made}the {words} words before the first heading are more than a title page "
            f"holds ({TITLE_PAGE_WORDS}), so they were left in the text; set the title page "
            "aside in a comment by hand")
    return before, blocks[first:], (
        f"{made}the {words} words before the first heading were set aside in a comment at "
        "the top of main.md, which no gate reads; move into the text what belongs to the paper")


def _why_typed(count: int) -> str:
    """Why typed titles were made headings: no paragraph is in a heading style, or those
    that are, `count`, name no section and were made paragraphs."""
    if not count:
        return "no paragraph is in a heading style"
    if count == 1:
        return ("its one paragraph in a heading style names no section alone and was made a "
                "paragraph, and its typed titles name an Abstract and a Results")
    return (f"none of its {count} paragraphs in a heading style names a section alone, and "
            "they were made paragraphs, as its typed titles name an Abstract and a Results")


def _opens_a_paper(title: str) -> bool:
    """Whether a heading made from a title in bold is one a paper opens on, its Abstract, the
    Lancet's "Summary" among them, or its Introduction, above which a title page stands."""
    from manuscript_guard.text.section_names import names_abstract, names_introduction

    return names_abstract(title, "Summary") or names_introduction(title)


def _tables(blocks: list) -> tuple[int, list[tuple[str, dict]]]:
    """Rewrite each table of the text as a pipe table where it can be one, in place, and
    leave every table's widths to its cells; the number rewritten, and each table left as it
    came, with why."""
    done = 0
    left: list[tuple[str, dict]] = []
    for number, table in enumerate(_tables_in(blocks), start=1):
        why = _flatten(table)
        table["c"][2] = [[spec[0], {"t": "ColWidthDefault"}] for spec in table["c"][2]]
        if why is None:
            done += 1
        else:
            first = " ".join(text_of(table["c"][3:5]).split())[:40]
            left.append((f'table {number} ("{first}"): {why}', table))
    return done, left


#: What stands between the tables left as they came where they are written in one run of
#: pandoc (`_forms`): raw Markdown, which pandoc writes as it is, and a table's text, which
#: it escapes, does not.
_APART = "<!-- manuscript-guard: the next table -->"


def _forms(tree: dict, tables: list[dict], path: Path) -> list[str]:
    """What kind of table pandoc wrote each of `tables` as (`_form`), in one run of pandoc:
    it was started once for each, for a line of what `init` prints that the audit never
    reads, 12 times for zenodo-7225070 of the robustness sweep of 2026-11-21. Each is told
    apart by what stands before it (`_APART`); where the pieces are not one to a table, each
    is written alone, as it was."""
    if len(tables) < 2:
        return [_form(_write(tree, [table], path)) for table in tables]
    apart = {"t": "RawBlock", "c": ["markdown", _APART]}
    pieces = _write(tree, [block for table in tables for block in (apart, table)],
                    path).split(_APART)  # fmt: skip
    if len(pieces) != len(tables) + 1 or pieces[0].strip():
        return [_form(_write(tree, [table], path)) for table in tables]
    return [_form(piece) for piece in pieces[1:]]


def _form(markdown: str) -> str:
    """What kind of table pandoc wrote."""
    start = markdown.lstrip()
    if start.startswith("+"):
        return "written as a grid table"
    if start.startswith("<"):
        return "written as raw HTML"
    return "written as pandoc writes it"


def _tables_in(node: object):
    """Each table of the text, outermost only: one inside a cell is part of its table."""
    if isinstance(node, dict):
        if node.get("t") == "Table":
            yield node
            return
        yield from _tables_in(node.get("c"))
    elif isinstance(node, list):
        for item in node:
            yield from _tables_in(item)


def _flatten(table: dict) -> str | None:
    """Make `table` one pipe tables can write, in place; None where it was made one, or what
    a cell holds that a pipe table cannot."""
    _attr, _caption, specs, head, bodies, foot = table["c"]
    rows = [*head[1]]
    for body in bodies:
        rows += [*body[2], *body[3]]
    rows += foot[1]
    width = len(specs)
    grid = _grid(rows, width)
    if isinstance(grid, str):
        return grid
    made = [[_NO_ATTR, cells] for cells in grid]
    heads = 1 if head[1] else 0
    table["c"][3] = [head[0], made[:heads]]
    table["c"][4] = [[_NO_ATTR, 0, [], made[heads:]]]
    table["c"][5] = [foot[0], []]
    return None


def _grid(rows: list, width: int) -> list | str:
    """The rows as a grid of `width` cells of one line each, a merged cell's text in its first
    row and column; or what a cell holds that cannot be one line."""
    grid: list[list] = [[None] * width for _ in rows]
    for at, row in enumerate(rows):
        column = 0
        for cell in row[1]:
            while column < width and grid[at][column] is not None:
                column += 1
            if column >= width:
                return "a row with more cells than the table has columns"
            _attr, align, down, across, content = cell
            inlines = _one_line(content)
            if isinstance(inlines, str):
                return f"{inlines} in a cell"
            for below in range(at, min(at + down, len(rows))):
                for right in range(column, min(column + across, width)):
                    grid[below][right] = _cell(align, [] if (below, right) != (at, column)
                                               else inlines)  # fmt: skip
            column += across
    return [[cell or _cell({"t": "AlignDefault"}, []) for cell in row] for row in grid]


def _cell(align: dict, inlines: list) -> list:
    return [_NO_ATTR, align, 1, 1, [{"t": "Plain", "c": inlines}] if inlines else []]


def _one_line(blocks: list) -> list | str:
    """A cell's blocks as one line of text, or the kind of block that cannot be one."""
    out: list = []
    for block in blocks:
        kind = block["t"]
        if kind not in _JOINED:
            return _KIND.get(kind, f"a {kind}")
        if kind in ("Para", "Plain"):
            part = block["c"]
        elif kind == "Header":
            part = block["c"][2]
        elif kind == "LineBlock":
            part = [inline for line in block["c"] for inline in [_SPACE, *line]]
        else:
            part = _one_line(block["c"] if kind == "BlockQuote" else block["c"][1])
            if isinstance(part, str):
                return part
        part = _unbroken(part)
        if out and part:
            out.append(_SPACE)
        out += part
    while out and out[0]["t"] == "Space":
        out.pop(0)
    while out and out[-1]["t"] == "Space":
        out.pop()
    return out


def _unbroken(inlines: list) -> list:
    """The inlines with each line break a space, inside emphasis too but not inside a note,
    whose paragraphs are its own."""
    out = []
    for inline in inlines:
        kind = inline["t"]
        if kind in ("SoftBreak", "LineBreak"):
            out.append(_SPACE)
        elif kind in ("Emph", "Strong", "Underline", "Strikeout", "Superscript", "Subscript",
                      "SmallCaps"):  # fmt: skip
            out.append({"t": kind, "c": _unbroken(inline["c"])})
        elif kind in ("Span", "Link", "Quoted", "Cite"):
            head, inner, *rest = inline["c"]
            out.append({"t": kind, "c": [head, _unbroken(inner), *rest]})
        else:
            out.append(inline)
    return out


def what_was_done(docx: Path, converted: Converted) -> str:
    """What `init --from` made of the paper, for the author to read before anything else."""
    name = Path(docx).name
    lines = [f"from {name}:"]
    lines.append(f"  title: {converted.title!r}, from its Title paragraph" if converted.title
                 else "  title: none taken from a Title paragraph")  # fmt: skip
    if converted.title_noted:
        lines.append("    paper.yaml has it as plain text, and the Title paragraph is in the "
                     "comment too, with the notes, marks, links or pictures it holds")  # fmt: skip
    if converted.title_marks:
        lines.append(f"    the superscript {converted.title_marks!r} at its end was taken for "
                     "the mark of a note and left out of it; if it is part of the title, put "
                     "it back in paper.yaml and in main.md's header")  # fmt: skip
    if converted.authors:
        where = ("; authors.yaml holds the authors you gave" if converted.authors_given
                 else ", in authors.yaml; split each name into given and family")  # fmt: skip
        lines.append(f"  authors: {len(converted.authors)} named in Author paragraphs{where}")
    if converted.abstract:
        lines.append("  abstract: from its Abstract paragraphs, as the section # Abstract")
    lines.append(f"  title page: {converted.title_page}")
    lines.append(f"  headings: {converted.headings}")
    if converted.abstract_headings:
        lines.append("    no heading named the Abstract, so its run-in label or the line that "
                     "names it alone, and a title typed after it that ends it, were made "
                     "headings, as the audit reads them: "
                     + ", ".join(converted.abstract_headings))  # fmt: skip
    if converted.keywords_heading:
        lines.append(f"    a run-in \"{converted.keywords_heading}:\" after the Abstract's words "
                     "ended it and was made a heading, as the audit reads it; what follows it "
                     "up to the next heading is no Abstract's: if it is the Introduction, "
                     "give it its heading")  # fmt: skip
    lines += [f"    a heading \"References\" was made over the reference list {by} marks, "
              "which no heading named, as the audit reads it"
              for by in converted.references_headings]  # fmt: skip
    lines += [f"    no heading was made over the reference list {by} marks, which no heading "
              f"names: {why}" + ("" if why == DROPPED else "; put a heading \"References\" "
                                "over it, or check reads it as text")
              for by, why in converted.references_unplaced]  # fmt: skip
    lines += [f"    no heading was made over the reference list {by} marks, which no heading "
              f"names: text follows it, from \"{opening}\", up to "
              + ("the next heading at the level of the text's top headings" if ended
                 else "the end of the text")
              + ", which a heading over the list would put under it; put a heading "
              "\"References\" over the list and one over what follows it, or check reads "
              "the list as text"
              for by, _count, opening, ended in converted.references_followed]  # fmt: skip
    lines.append(f"  tables: {converted.tables} written as pipe tables")
    if converted.tables_left:
        lines.append("  tables left as pandoc writes them: check reads a grid table's rows, "
                     "but the audit does not read its cells; rewrite each as a pipe table, "
                     "or emit it from the analysis:")  # fmt: skip
        lines += [f"    {left}" for left in converted.tables_left]
    lines.append(f"  pictures: {len(converted.media)} in {MEDIA}/")
    if converted.references is not None:
        lines += typed_references.said(converted.references)
    return "\n".join(lines)


#: The authors file `init --from` writes where Word's Author paragraphs named people.
AUTHORS = """\
schema: manuscript-guard/authors/1

affiliations:
  - id: a1
    text: "Department, Institution, City, Country"

# Each name is as the paper's Author paragraphs give it. Split it into its given and family
# name: `init --from` does not guess which is which.
authors:
{entries}"""

_ENTRY = """\
  # {name}
  - given: ""
    family: ""
    affiliations: [a1]
    corresponding: {corresponding}
    equal_contribution: false
"""


def authors_yaml(names: tuple[str, ...]) -> str:
    """`authors.yaml` with an entry for each name, the name in a comment above it."""
    entries = "".join(
        _ENTRY.format(name=name, corresponding="true" if at == 0 else "false")
        for at, name in enumerate(names)
    )
    return AUTHORS.format(entries=entries)


def init_from_word(root: Path, docx: Path, title: str | None = None,
                   english: str | None = None,
                   authors: str | None = None) -> tuple[list[Path], Converted]:  # fmt: skip
    """Make a project at `root` whose manuscript is the Word paper `docx`. `init` writes over
    nothing, so nothing is made where the paper cannot be read, where `root` already has a
    manuscript, where a picture cannot be written, or where `paper.yaml` or `authors.yaml`
    is there and the paper's title or names would go into neither. A file that is there and
    that nothing from the paper goes into is kept, as plain `init` keeps it. `english` is
    the English `paper.yaml` declares, as for plain `init`, and `authors` the text of
    `authors.yaml`, where its author has given it: the paper's names then go nowhere."""
    from manuscript_guard.gates.numbers import source_files
    from manuscript_guard.scaffold import UNTITLED, init_project

    root = Path(root).resolve()
    manuscript = root / "manuscript"
    there = source_files(manuscript) + source_files(manuscript, glob="*.tex")
    if there:
        raise ContractError(f"{there[0]} is already there, and init --from writes the paper as "
                            "manuscript/main.md over nothing; nothing was made")  # fmt: skip
    converted = convert(docx, titled=title is not None)
    if converted.title is not None and (root / "paper.yaml").exists():
        raise ContractError("paper.yaml is already there, and init keeps it, so the Word "
                            "paper's title would be written nowhere; move it aside, or give "
                            "--title to keep paper.yaml as it is; nothing was made")  # fmt: skip
    if converted.authors and (root / "authors.yaml").exists():
        named = len(converted.authors)
        raise ContractError(f"authors.yaml is already there, and init keeps it, so the "
                            f"{'name' if named == 1 else f'{named} names'} of the Word paper's "
                            "Author paragraphs would be written nowhere; move it aside; "
                            "nothing was made")  # fmt: skip
    why = _in_the_way(root, [name for name, _ in converted.media])
    if why is not None:
        raise ContractError(f"{why}, and init --from writes over nothing; nothing was made")
    typed = typed_references.read(converted.text,
                                  bib_there=(root / typed_references.BIBLIOGRAPHY).exists())
    created = init_project(
        root, title if title is not None else converted.title or UNTITLED, text=typed.text,
        authors=authors or (authors_yaml(converted.authors) if converted.authors else None),
        english=english,
    )  # fmt: skip
    typed = typed_references.write(root, typed, Path(docx).name, created)
    converted = replace(converted, text=typed.text, references=typed,
                        authors_given=authors is not None)  # fmt: skip
    for name, data in converted.media:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as handle:
            handle.write(data)
        created.append(path)
    return created, converted


def _in_the_way(root: Path, names: list[str]) -> str | None:
    """Why the pictures cannot all be written, asked before anything is made: a file where
    the project or a folder of a picture goes, something already at a picture's path, or two
    pictures whose paths differ only by case, which Windows and macOS take for one file."""
    folders = {"/".join(steps[:depth]).casefold(): "/".join(steps[:depth])
               for steps in (name.split("/") for name in names)
               for depth in range(1, len(steps))}  # fmt: skip
    files: dict[str, str] = {}
    for name in names:
        key = name.casefold()
        if key in files:
            return (f"two pictures of the Word paper, {files[key]} and {name}, differ only by "
                    "case, which Windows and macOS take for one file")  # fmt: skip
        if key in folders:
            return f"a picture of the Word paper, {name}, would be the folder {folders[key]}"
        files[key] = name
        steps = name.split("/")[:-1]
        for depth in range(len(steps) + 1):
            folder = root.joinpath(*steps[:depth])
            if folder.exists() and not folder.is_dir():
                return f"{folder} is a file where init --from puts a folder"
        if (root / name).exists() or (root / name).is_symlink():
            return f"{root / name} is already there"
    if root.exists() and not root.is_dir():
        return f"{root} is a file where init --from puts the project"
    return None
