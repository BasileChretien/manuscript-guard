"""How pandoc reads the document the build is about to make, against how the gates read it.

The gates read the Markdown sources with a model of pandoc's reader, and every shape that
model got wrong was found by a review, one round at a time: a YAML block behind a `<div>`,
a list marker or a TeX command put another title on the title page, and a title
continuing a paragraph over `===` was a Methods heading to the gates and text to pandoc.
Five rounds of refusals each found more. So the build asks pandoc itself before it writes
the document: the metadata of the whole text must be the metadata of the build's header
alone, the headings pandoc makes must be the headings the gates read, and every listing the
gates read must be code pandoc makes where it stands. Most shapes nobody has listed are
caught here too, because nothing here lists shapes.

A listing is found by position, not by its lines: a line of its own is put first in each,
in the copy pandoc reads, and must come back once, first in a code block. Matched by its
lines, a listing the gates read inside a raw block passed for a copy of the same lines
elsewhere, and with a fixed line, for a copy of that line: the line is made new each
build. The line must change nothing else: the metadata and headings are read from the text
without it, and the reading with the lines in must be that reading once they are taken off.
Each listing's lines must be its lines as written, a placeholder standing for text within
its line. Code pandoc makes that the gates read as prose, an indented listing, is not
refused.

The gates read each source as it is on disk, placeholders and all, and the build reads the
same file with its values put in; each heading the gates read is paired with the one at
the same index in the built text, and a file whose headings change in number or level when
its values go in is a misreading of its own. Titles are compared as built, in pandoc's
words: each is read by pandoc as a numbered paragraph of its own, so `HbA~1c~`,
`$\\beta_{1}$` or `&amp;` split into words as pandoc splits them. A title pandoc makes no
paragraph of, block HTML in it, is compared in its own words: giving up on it gave up on
every heading. Raw markup and
footnotes print no words in a heading, and a heading in a quotation, a note or a figure is
left out on both sides: the gates read none there, by design (see
`test_a_quoted_heading_is_deliberately_not_a_section`). A heading in a list, a definition
or a table is the document's, and matches none the gates read: they read none there but a
setext title in a list item, `- Results` over `===`, which they take marker and all.
It takes four runs of pandoc's reader a document with listings, one of them on the header
alone and kept for the next document with the same header.
"""

from __future__ import annotations

import json
import re
import secrets
import subprocess
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from manuscript_guard.said import say
from manuscript_guard.text.fences import Fence, commented_listings, fenced_spans
from manuscript_guard.text.masking import front_matter_end
from manuscript_guard.text.placeholders import PLACEHOLDER
from manuscript_guard.text.raw_html import holds_words
from manuscript_guard.text.sections import heading_index, scannable
from manuscript_guard.text.tex import layout_part, tex_kind, unread_definition

# Containers whose headings are quoted or set apart, not the document's own.
_NESTED = frozenset({"BlockQuote", "Note", "Figure"})
# Containers whose headings are the document's, and which the gates never read as one: a
# heading there matches none of theirs. Matched by its title, it stood in for a heading the
# gates misread elsewhere, and the claim between passed under the wrong one.
_LISTED = frozenset({"BulletList", "OrderedList", "DefinitionList", "Table"})
# Inlines that print no words: raw markup, an HTML comment among them, and a footnote.
_SILENT = frozenset({"RawInline", "Note"})
# Inlines read whole, and not inside.
_PRINTED = frozenset({"Str", "Code", "Math", "Space", "SoftBreak", "LineBreak"}) | _SILENT
_WORDS = re.compile(r"[^\W_]+")
# Link reference and footnote definitions, their text on the lines after included, and
# example list items, which a title may refer to.
_DEFINITION = re.compile(
    r"^[ ]{0,3}\[[^\]\n]+\]:.*(?:\n[ \t]+\S.*)*|^\(@[\w-]+\)[ \t].*", re.MULTILINE
)


@dataclass(frozen=True)
class _Read:
    """A heading the gates read: where, its level, its title as built, and its words as
    pandoc reads them, joined by spaces."""

    where: str
    level: int
    title: str
    words: str


def _json(
    markdown: str, pandoc: str, cwd: Path | None, limit: float | None = None
) -> dict | None:
    """Pandoc's reading of `markdown`, or None when pandoc cannot read it at all, which
    the build's own run of pandoc then reports. `limit` is how many seconds pandoc is
    given: past it pandoc is stopped and `subprocess.TimeoutExpired` is raised. The build
    gives none and waits, as it waits for the run that makes the document."""
    finished = subprocess.run(
        [pandoc, "-f", "markdown", "-t", "json"],
        input=markdown.encode("utf-8"),
        capture_output=True,
        cwd=cwd,
        timeout=limit,
    )
    if finished.returncode != 0:
        return None
    return json.loads(finished.stdout)


@lru_cache(maxsize=16)
def _header_meta(header: str, pandoc: str) -> str | None:
    """The metadata of the build's header read alone, as JSON text so that nothing can
    change the copy kept. It was read in one run with the titles and the definitions they
    refer to, and a footnote's definition holding a YAML block set a title there too."""
    read = _json(header, pandoc, None)
    return None if read is None else json.dumps(read["meta"], sort_keys=True)


def _nodes(tree, into: Callable[[dict], bool]) -> Iterator[dict]:
    """Every element of pandoc's reading in document order, read inside only where `into`
    says so. Without recursion: six hundred nested divs overflowed the stack."""
    stack = [tree]
    while stack:
        item = stack.pop()
        if isinstance(item, list):
            stack.extend(reversed(item))
        elif isinstance(item, dict):
            yield item
            if into(item):
                stack.append(item.get("c"))


def _plain(node) -> str:
    """The text of inlines as they print: `Str`, the text of code and maths, and a space
    for a space. Attributes and link targets are strings inside lists, and print nothing."""
    printed = []
    for item in _nodes(node, lambda item: item.get("t") not in _PRINTED):
        kind, content = item.get("t"), item.get("c")
        if kind == "Str":
            printed.append(content)
        elif kind in ("Code", "Math"):
            printed.append(f" {content[1]} ")
        elif kind in _PRINTED:
            printed.append(" ")
    return "".join(printed)


def _words(text: str) -> str:
    return " ".join(_WORDS.findall(text.lower()))


@dataclass(frozen=True)
class _Printed:
    """A heading pandoc makes: its level, its words, its text for a message, and whether it
    stands in a list, a definition or a table, where the gates read none but a setext title
    in a list item, which they take whole, marker and all."""

    level: int
    words: str
    text: str
    listed: bool


def _headers(blocks: list) -> list[_Printed]:
    """Each heading pandoc makes, outside quotations, notes and figures. Walked with a
    stack, not by recursion, carrying whether a list, a definition or a table holds it."""
    found: list[_Printed] = []
    stack: list[tuple[object, bool]] = [(blocks, False)]
    while stack:
        item, listed = stack.pop()
        if isinstance(item, list):
            stack.extend((child, listed) for child in reversed(item))
        elif isinstance(item, dict):
            kind = item.get("t")
            if kind in _NESTED:
                continue
            if kind == "Header":
                level, _attributes, inlines = item["c"]
                text = _plain(inlines)
                found.append(_Printed(level, _words(text), " ".join(text.split()), listed))
                continue
            stack.append((item.get("c"), listed or kind in _LISTED))
    return found


def _changed(name: str, written: str, written_at: list, built_at: list) -> str | None:
    """How the headings the gates read in a file as written differ from those of its text
    with the values put in, or None when they pair one to one at the same levels. A value
    is data and holds no heading; one that changed the headings would have the gates judge
    other sections than the ones the build prints."""
    at = next(
        (
            k
            for k, (w, b) in enumerate(zip(written_at, built_at, strict=False))
            if w.level != b.level
        ),
        min(len(written_at), len(built_at)),
    )
    if at == len(written_at) == len(built_at):
        return None
    before = (
        f"the level-{written_at[at].level} heading {written_at[at].title!r} at "
        f"{name}:{written.count(chr(10), 0, written_at[at].start) + 1}"
        if at < len(written_at)
        else "no heading"
    )
    after = (
        f"a level-{built_at[at].level} heading {built_at[at].title!r}"
        if at < len(built_at)
        else "none"
    )
    return (
        f"{name} with its values put in as other headings than the gates read in it: "
        f"{before} as written, and {after} as built"
    )


def _titles(
    sources: list[tuple[str, str]], built: list[str], lead: str
) -> tuple[list[tuple[str, int, str]], str] | str:
    """Every heading the gates read, where and at what level, with its title as built, and
    a document reading each title as a paragraph of its own behind `lead` and its number,
    the built definitions after them. A phrase for `misreading` instead when a file's
    headings change with its values put in."""
    found: list[tuple[str, int, str]] = []
    paragraphs: list[str] = []
    definitions: list[str] = []
    for (name, written), made in zip(sources, built, strict=True):
        # From the text the gates do not take for code or a comment (`scannable`): a
        # commented-out footnote holding YAML pandoc cannot read, copied, made the titles'
        # own run fail. One in a `<pre>` is still copied (see Known gaps).
        definitions += (
            made[match.start() : match.end()] for match in _DEFINITION.finditer(scannable(made))
        )
        written_at, built_at = heading_index(written), heading_index(made)
        changed = _changed(name, written, written_at, built_at)
        if changed is not None:
            return changed
        for heading, shown in zip(written_at, built_at, strict=True):
            where = f"{name}:{written.count(chr(10), 0, heading.start) + 1}"
            paragraphs.append(f"{lead}{len(found)} {shown.title}")
            found.append((where, heading.level, shown.title))
    return found, "\n\n".join([*paragraphs, *definitions])


def _numbered(blocks: list, lead: str) -> dict[int, str]:
    """The text of each paragraph that opens with `lead` and a number, by its number. A
    number that comes back twice is dropped, and its title compared in its own words."""
    pattern = re.compile(rf"{lead}(\d+)")

    def number_of(node: dict) -> int | None:
        content = node.get("c")
        if node.get("t") not in ("Para", "Plain") or not content:
            return None
        if content[0].get("t") != "Str":
            return None
        numbered = pattern.fullmatch(content[0]["c"])
        return None if numbered is None else int(numbered.group(1))

    found: dict[int, str] = {}
    twice: set[int] = set()
    for node in _nodes(blocks, lambda node: number_of(node) is None):
        number = number_of(node)
        if number is not None:
            if number in found:
                twice.add(number)
            found[number] = _plain(node["c"][1:])
    return {number: text for number, text in found.items() if number not in twice}


def _first_difference(read: list[_Read], printed: list[_Printed]) -> str | None:
    """The first heading, in document order, that one side reads and the other does not,
    the two lists aligned so that one extra heading names itself and not the next pair."""
    rows, columns = len(read), len(printed)

    def same(i: int, j: int) -> bool:
        return (
            not printed[j].listed
            and read[i].level == printed[j].level
            and read[i].words == printed[j].words
        )

    common = [[0] * (columns + 1) for _ in range(rows + 1)]
    for i in range(rows - 1, -1, -1):
        for j in range(columns - 1, -1, -1):
            common[i][j] = (
                common[i + 1][j + 1] + 1
                if same(i, j)
                else max(common[i + 1][j], common[i][j + 1])
            )

    def only_read(i: int) -> str:
        # As text, or as a heading in a list, a definition or a table, which is never
        # paired: the gates take `- Results` over `===` whole, marker and all.
        return (
            f"as text, or in a list, a definition or a table, the level-{read[i].level} "
            f"heading {read[i].title!r} at {read[i].where}, which the gates read as a heading"
        )

    def only_printed(j: int) -> str:
        where = " in a list, a definition or a table," if printed[j].listed else ""
        return (
            f"a level-{printed[j].level} heading {printed[j].text!r}{where} that the gates "
            "read as text"
        )

    i = j = 0
    while i < rows and j < columns:
        if same(i, j):
            i, j = i + 1, j + 1
            continue
        if common[i + 1][j + 1] == common[i][j] and not printed[j].listed:
            return (
                f"the heading {printed[j].text!r} (level {printed[j].level}) where the gates "
                f"read {read[i].title!r} (level {read[i].level}) at {read[i].where}"
            )
        return only_read(i) if common[i + 1][j] >= common[i][j + 1] else only_printed(j)
    if i < rows:
        return only_read(i)
    return only_printed(j) if j < columns else None


def _lines(code: str) -> str:
    """A listing's lines without their indentation and blank lines, spaces run together."""
    return "\n".join(" ".join(line.split()) for line in code.split("\n") if line.strip())


def _marked(source: str, mark: str) -> tuple[str, list[Fence]]:
    """`source` with `mark` and a number put first in each listing the gates read in it,
    and those listings."""
    fences = fenced_spans(source, front_matter_end(source))
    pieces: list[str] = []
    at = 0
    for number, fence in enumerate(fences):
        pieces += [source[at : fence.body_start], f"{mark}{number}\n"]
        at = fence.body_start
    pieces.append(source[at:])
    return "".join(pieces), fences


def _without_marks(read: dict, mark: str) -> str:
    """Pandoc's reading of the marked copy, as JSON text, with each marked line taken out:
    off the code or raw block it opens, or out of the comment that holds its listing. That
    is what pandoc reads as the text without them, when the lines changed nothing else. A
    marked line anywhere else, a paragraph's, leaves an empty word behind, and does not."""
    return re.sub(rf"{mark}\d+(?:\\n)?", "", json.dumps(read))


def _in_comments(blocks: list, mark: str) -> Counter[str]:
    """Each marked line pandoc reads inside an HTML comment, counted."""
    found: Counter[str] = Counter()
    for node in _nodes(blocks, lambda node: node.get("t") not in ("RawBlock", "RawInline")):
        if node.get("t") in ("RawBlock", "RawInline"):
            kind, content = node["c"]
            if kind == "html" and content.startswith("<!--"):
                found.update(re.findall(rf"{mark}\d+", content))
    return found


def _fits(written: str, built: str) -> bool:
    """Does a listing as built read as the listing as written, line for line, each
    placeholder standing for text within its own line? Compared built to built only, a
    value holding a fence ended a listing early, and the lines after it printed as prose."""
    wanted, got = _lines(written).split("\n"), _lines(built).split("\n")
    return len(wanted) == len(got) and all(
        _fits_line(template, line) for template, line in zip(wanted, got, strict=True)
    )


def _fits_line(template: str, line: str) -> bool:
    """The parts of `template` between its placeholders, found in `line` in order, the
    first at its start and the last at its end."""
    parts = PLACEHOLDER.sub("\0", template).split("\0")
    if len(parts) == 1:
        return template == line
    first, last = parts[0], parts[-1]
    if len(line) < len(first) + len(last) or not (
        line.startswith(first) and line.endswith(last)
    ):
        return False
    at, end = len(first), len(line) - len(last)
    for part in parts[1:-1]:
        found = line.find(part, at, end)
        if found < 0:
            return False
        at = found + len(part)
    return True


def _first_lines(blocks: list) -> Counter[tuple[str, str]]:
    """The first line of every code block and raw block pandoc makes, with which it is,
    counted."""
    found: Counter[tuple[str, str]] = Counter()
    for node in _nodes(blocks, lambda node: node.get("t") not in ("CodeBlock", "RawBlock")):
        if node.get("t") in ("CodeBlock", "RawBlock"):
            found[(node["c"][1].split("\n", 1)[0], node["t"])] += 1
    return found


def _listing_misread(
    blocks: list,
    source: str,
    fences: list[Fence],
    sources: list[tuple[str, str]],
    built: list[str],
    mark: str,
) -> str | None:
    """The first listing the gates read in `sources` that pandoc does not make where it
    stands. Each is paired with the one at its place in the same file as built, values in,
    and in order with the listings in `source`, the text the build hands pandoc, each of
    which must hold the same lines and be one code block, or raw block for `{=format}`,
    opening with its marked line. One the gates read in a comment may instead be in a
    comment pandoc reads, once: `check` lets such a listing be, on the gates' reading of
    where comments are, which a stray backtick can fool."""
    made = _first_lines(blocks)
    commented = _in_comments(blocks, mark)
    held = {fence.start for fence in commented_listings(source, front_matter_end(source))}
    number = 0
    for (name, text), shown in zip(sources, built, strict=True):
        written = fenced_spans(text, front_matter_end(text))
        own = fenced_spans(shown, front_matter_end(shown))
        if len(written) != len(own):
            return (
                f"{name} with its values put in as other listings than the gates read in it: "
                f"{len(written)} as written, and {len(own)} as built"
            )
        for fence, as_built in zip(written, own, strict=True):
            at = fences[number] if number < len(fences) else None
            kind = "RawBlock" if at is not None and at.is_raw else "CodeBlock"
            as_shown = shown[as_built.body_start : as_built.body_end]
            line = f"{mark}{number}"
            placed = (made[(line, kind)], commented[line])
            if (
                at is None
                or not _fits(text[fence.body_start : fence.body_end], as_shown)
                or _lines(as_shown) != _lines(source[at.body_start : at.body_end])
                or placed not in ({(1, 0), (0, 1)} if at.start in held else {(1, 0)})
            ):
                where = f"{name}:{text.count(chr(10), 0, fence.start) + 1}"
                opener = text[fence.start : fence.body_start].strip()
                return f"as something other than code the listing opened by {opener!r} at {where}"
            number += 1
    if len(fences) > number:
        extra = fences[number]
        opener = source[extra.start : extra.body_start].strip()
        return f"a listing opened by {opener!r} that the gates did not read in the sources"
    return None


#: A command, at the start of what pandoc read as a piece of TeX.
_COMMAND = re.compile(r"\\[A-Za-z@]+")
#: How a piece of HTML opens, up to the end of its name.
_OPENS = re.compile(r"</?[A-Za-z][\w:-]*")
#: The mark the build puts before a paragraph, which `import` finds it again by (`roundtrip`).
_MARK = re.compile(r"^\[\]\{#mg-p-[A-Za-z0-9_.-]+\}")


def located(
    raw: str, sources: list[tuple[str, str]], built: list[str]
) -> tuple[int, int | None] | None:
    """Where to look for `raw`, a piece of TeX as pandoc read it: which of `sources` holds
    it, the first that does, and at which line of the file as it is written.

    The line was counted in the text as built, where the front matter is taken off and the
    tables are put in: the example's Results sentence was named four lines above where it
    stands. What is looked for is the piece's first line, and failing that its command,
    since the piece itself is often in no source: the number after `\\approx` is a value
    put in, and pandoc takes the `> ` off each line of a quotation. Where only the text as
    built holds it, a value or a table put it there, and the line is None. None where
    nothing holds it, which is what a macro makes.

    The text as built is looked in first, since it holds the piece as pandoc read it, with
    its value: the piece's command is then the one in the file that as many of the same
    command stand before, below the file's own header, which the build takes off. Looked
    for by its command alone, `\\approx` before a bound number was found at a `$\\approx$`
    further up, which is right as it is written, and the author was sent there.

    HTML is looked for by how it opens (`_typed_html`): "a<b with n={{results.n}} and c>d" is
    in no file as pandoc reads it, and was said with no line.

    It is where the text stands, and pandoc may have read it as TeX further down: the same
    piece in maths or in a code span above is found first, and a macro's expansion is
    found in its definition."""
    first = raw.strip().split("\n", 1)[0].strip()
    if not first:
        return None
    command = _COMMAND.match(first)
    key = command[0] if command else first
    for index, ((_name, source), text) in enumerate(zip(sources, built, strict=True)):
        at = text.find(first)
        if at == -1:
            continue
        if command is None and _OPENS.match(first):
            found = _typed_html(source, text, at, first)
        else:
            found = _nth(source, key, text.count(key, 0, at), front_matter_end(source))
        return index, None if found is None else source.count(chr(10), 0, found) + 1
    for wanted in dict.fromkeys((first, key)):
        for index, (_name, text) in enumerate(sources):
            at = text.find(wanted)
            if at != -1:
                return index, text.count(chr(10), 0, at) + 1
    return None


def _typed_html(source: str, built: str, at: int, first: str) -> int | None:
    """Where in `source`, a file as it is written, the HTML stands that `built` holds at `at`:
    of the places where its name opens, one on a line that prints the line of `built`, the one
    that as many others stand before where it is such a place, and else the first. None where a
    value or a table puts it there.

    A name is short, `<b`, and a value or a table that holds another before it moves the count,
    which is right for a command of TeX nearly always."""
    name = _OPENS.match(first)[0]
    line = _MARK.sub("", _line_at(built, at))
    start = front_matter_end(source)
    counted = _nth(source, name, built.count(name, 0, at), start)
    if counted is not None and _fits_line(_line_at(source, counted), line):
        return counted
    place = source.find(name, start)
    while place != -1:
        if _fits_line(_line_at(source, place), line):
            return place
        place = source.find(name, place + len(name))
    return _nth(source, first, 0, start)


def _line_at(text: str, at: int) -> str:
    """The line of `text` that holds the place `at`."""
    end = text.find("\n", at)
    return text[text.rfind("\n", 0, at) + 1 : len(text) if end == -1 else end]


def _nth(text: str, wanted: str, others: int, start: int) -> int | None:
    """Where `wanted` stands in `text` from `start` on, after `others` occurrences of it
    that do not overlap; None where there are not so many."""
    at = text.find(wanted, start)
    for _ in range(others):
        if at == -1:
            break
        at = text.find(wanted, at + len(wanted))
    return None if at == -1 else at


def placed(shown: str, raw: str, sources: list[tuple[str, str]], built: list[str]) -> str:
    """`shown`, how a finding says the piece `raw`, with `located` in words after it:
    "(name:line)", "(name, where a value or a table puts it)" for a piece only the text as
    built holds, and nothing where nothing holds it."""
    found = located(raw, sources, built)
    if found is None:
        return shown
    index, line = found
    return say(
        "{tex} ({file}, where a value or a table puts it)" if line is None
        else "{tex} ({file}:{line})", tex=shown, file=sources[index][0], line=line)  # fmt: skip


def _everything(tree: object) -> Iterator[dict]:
    """Every element of pandoc's reading in document order, whatever key holds it.

    `_nodes` goes inside an element by its content only, which is where every block and
    inline is but one: a citation holds what stands before and after its key under names
    of their own, and TeX there was not seen. A figure holds its caption twice, as the
    caption and as its image's own text, and the second is passed over: the text of an
    image in the figure's content, and of no other. Every image under a figure was passed
    over, the caption's among them, and an image in a caption lost the TeX of its
    description unseen. Without recursion, as `_nodes` is."""
    stack: list[tuple[object, bool]] = [(tree, False)]
    while stack:
        item, captioned = stack.pop()
        if isinstance(item, list):
            stack.extend((child, captioned) for child in reversed(item))
        elif isinstance(item, dict):
            kind = item.get("t")
            if kind is not None:
                yield item
            if kind == "Image" and captioned:
                continue
            held = item.get("c")
            if kind == "Figure" and isinstance(held, list) and len(held) == 3:
                attributes, caption, content = held
                stack.extend(((content, True), (caption, False), (attributes, captioned)))
                continue
            stack.extend((child, captioned) for child in reversed(item.values()))


class Html(str):
    """A piece of the text that pandoc reads as HTML and that holds words: "<b and c>" of "where
    a<b and c>d". It stands among the pieces of TeX, and is said in words of its own."""

    __slots__ = ()


def _left_out(blocks: list) -> tuple[list[str], list[str]]:
    """What the Word writer leaves out of the document: the TeX pandoc reads in the text outside
    maths, and the HTML with words in it (`Html`), which lose something; and what is nothing but
    layout commands, with or without definitions beside them. Of the second, the layout
    commands only: a definition read in one piece with a page break does something, and the
    warning named it with the break as doing nothing. A piece that is only a macro's
    definitions is in neither. TeX the author marked as raw for another format, `{=latex}`, is
    not read here at all: pandoc labels that `latex` and this `tex`, as it does TeX marked
    `{=tex}`, which is therefore taken for unmarked. HTML that is marked is labelled as any
    other."""
    lost: list[str] = []
    layout: list[str] = []
    for node in _everything(blocks):
        if node["t"] not in ("RawBlock", "RawInline"):
            continue
        form, raw = node["c"]
        if form == "html" and holds_words(raw):
            lost.append(Html(raw))
        if form != "tex":
            continue
        kind = tex_kind(raw)
        if kind == "layout":
            layout.append(layout_part(raw))
        elif kind != "definitions":
            lost.append(raw)
    return lost, layout


#: How the sentence of `tex_said` opens, which the build's refusal says itself.
_PANDOC_READS = "pandoc reads "


def tex_said(
    piece: str, sources: list[tuple[str, str]], built: list[str], *, like: int = 0,
    after: int = 0,
) -> tuple[str, str]:  # fmt: skip
    """What is said of `piece`, TeX or `Html` that loses something: the sentence, and what to do
    about it. `like` counts the pieces of its kind it speaks for besides, and `after` those of any
    kind that come after it.

    Pandoc reads a backslash before a letter as TeX and takes with it what TeX would: the
    number after `\\approx`, the words in the braces of `\\textit`, everything from `\\begin`
    to its `\\end`. The Word writer leaves all of it out. `\\approx {{results.n}}` passed
    every gate, each of which had counted the number as printed, and the build, and the
    document was printed without the number.

    What it says to do holds through `check`: a code span marked `{=latex}`, where a block
    so marked is failed by G2 from `drafting` on. And it does not say that of a definition
    in a form that is not read, since marked, pandoc no longer applies it: that one is
    told to be a `\\newcommand` with its braces, and only that one. A definition that is
    read, with a number under it that the piece takes, was told so too.

    The build and `check` both say it, the build of the first piece and `check` of each
    kind, so that neither can come to word it otherwise than the other."""
    first = piece.strip()
    lines = first.split("\n")
    if not first:
        named = say("a macro that leaves nothing of the text it takes")
    else:
        shown = f"`{lines[0]}`" if len(lines) == 1 else say(
            "{first} to {last}", first=f"`{lines[0]}`", last=f"`{lines[-1]}`")  # fmt: skip
        named = placed(shown, first, sources, built)
        if named is shown:
            named = say(
                "{tex} (not found as written in a source: a macro or a value makes it)", tex=shown
            )
    if like:
        named = say("{tex}, and {count} more like it", tex=named, count=like)
    elif after:
        named = say("{tex}, and {count} more after it", tex=named, count=after)
    if isinstance(piece, Html):
        return say(
            "pandoc reads as HTML {html}, which the Word writer leaves out of the document with "
            "the words in it",
            html=named,
        ), (
            "A sign that compares two values has a space on each side, a backslash before it, "
            "`\\<`, or stands in maths, between dollar signs; HTML whose words are for the paper "
            "is written as Markdown; and a tag taken for words that holds none passes with a "
            "value in quotes: `<video class=\"\">`, `download=\"\"`"
        )
    if unread_definition(first):
        remedy = (
            "It opens as a macro's definition, in a form that is not read here: write it as "
            "`\\newcommand{\\name}{...}`, with its braces, which pandoc applies in maths and "
            "the build lets pass"
        )
    else:
        remedy = (
            "Maths is kept between dollar signs; text that is no TeX, a path or a pattern, "
            "goes in a code span or has its backslash doubled; and TeX that is meant for a "
            "PDF only goes in a code span marked `{=latex}`"
        )
    said = say(
        "pandoc reads as TeX {tex}, which the Word writer leaves out of the document with "
        "whatever the command takes after it",
        tex=named,
    )
    return said, remedy


class TexLeftOut(str):
    """What `misreading` says of TeX or HTML that the Word writer leaves out. It is the one
    misreading `check` reports too, where pandoc is installed, and the build's refusal
    says so of it and of no other."""

    __slots__ = ()


def _tex_left_out(
    lost: list[str], sources: list[tuple[str, str]], built: list[str]
) -> TexLeftOut | None:
    """A phrase to follow "pandoc reads" for what loses something, or None for none:
    `tex_said` of the first piece, with the rest counted."""
    if not lost:
        return None
    said, remedy = tex_said(lost[0], sources, built, after=len(lost) - 1)
    return TexLeftOut(f"{said.removeprefix(_PANDOC_READS)}. {remedy}")


def tex_read(
    source: str, pandoc: str, limit: float | None = None
) -> tuple[list[str], list[str]] | None:
    """The TeX and HTML pandoc reads outside maths in `source`, a document as the build would hand
    it over: what loses something and what is only layout (`_left_out`). None where pandoc
    cannot read the source at all. `limit` is how many seconds pandoc is given (`_json`).

    It is `check`'s question, and the part of `misreading` that one run of pandoc answers:
    the rest compares pandoc's reading with the gates', which takes up to three more."""
    read = _json(source, pandoc, None, limit)
    return None if read is None else _left_out(read["blocks"])


def misreading(
    source: str,
    header: str,
    sources: list[tuple[str, str]],
    pandoc: str,
    cwd: Path,
    *,
    built: list[str] | None = None,
    inert: list[str] | None = None,
) -> str | None:
    """What pandoc reads in `source`, the text the build hands it, otherwise than the gates
    read `sources`, each file's name and text as it is on disk, and anything the build adds,
    in order: a phrase to follow "pandoc reads". `built` is each of those texts as the
    build puts it in `source`, values in; without it, the sources are taken as built. None
    when they agree, and when pandoc cannot read `source` at all, which the build's own run
    of pandoc then reports.

    TeX outside maths is part of it, and HTML with words in it: the gates count what either
    takes as printed, and the Word writer leaves it out (`_tex_left_out`). TeX that is nothing
    but layout commands loses nothing, and is put in `inert`, where one is given, for the
    build to warn of."""
    try:
        return _compared(source, header, sources, pandoc, cwd, built, inert)
    except RecursionError:
        # Python's JSON reader recurses, and two thousand nested divs overflow it. Not
        # compared is not agreed: the build stops.
        return (
            "a document nested too deep for its reading to be compared with the gates'. "
            "Quotations, lists or divs nested hundreds deep do this"
        )


def _compared(
    source: str,
    header: str,
    sources: list[tuple[str, str]],
    pandoc: str,
    cwd: Path,
    built: list[str] | None,
    inert: list[str] | None,
) -> str | None:
    """`misreading`, which see."""
    made = built if built is not None else [text for _name, text in sources]
    # Leads nobody can type: a paragraph of the author's that opens with a fixed one came
    # back as a title's, and a listing opening with one passed for another listing.
    lead = f"mgtitle{secrets.token_hex(8)}n"
    titled = _titles(sources, made, lead)
    if isinstance(titled, str):
        return titled
    found, titles = titled
    whole = _json(source, pandoc, cwd)
    if whole is None:
        return None
    meta = _header_meta(header, pandoc)
    alone = _json(f"{titles}\n", pandoc, cwd) if found else {"blocks": []}
    if meta is None or alone is None:
        # The document reads, and what it is compared with does not: passed, the check was
        # off for every heading of a document holding a misread one.
        return (
            "the document, but not the build's header or the gates' titles set out on their "
            "own, so their reading cannot be compared with the gates'"
        )
    # The line put first in each listing to find it can change how the text reads: a
    # caption over a listing opening with dashes is a table to pandoc, and a line of its own
    # made it a code block. So the metadata and headings are read without the lines, and the
    # reading with them must be that reading once they are taken off.
    mark = f"mglisting{secrets.token_hex(8)}n"
    marked, fences = _marked(source, mark)
    listed = _json(marked, pandoc, cwd) if fences else whole
    moved = (
        "the text otherwise once a line is put first in each listing the gates read, so "
        "those listings are not the code pandoc makes"
    )
    if listed is None:
        return moved
    set_by_header = json.loads(meta)
    set_by_text = sorted(
        key
        for key in set(whole["meta"]) | set(set_by_header)
        if whole["meta"].get(key) != set_by_header.get(key)
    )
    if set_by_text:
        return (
            f"metadata in the text itself ({', '.join(set_by_text)}), which the gates never "
            "read and only the build's header, from paper.yaml, may set. A YAML block below "
            "the front matter does this; move what it holds into paper.yaml"
        )
    numbered = _numbered(alone["blocks"], lead)
    read = [
        _Read(
            where,
            level,
            title,
            _words(numbered[number]) if number in numbered else _words(title),
        )
        for number, (where, level, title) in enumerate(found)
    ]
    differs = (
        _first_difference(read, _headers(whole["blocks"]))
        or _listing_misread(listed["blocks"], source, fences, sources, made, mark)
        or (moved if fences and _without_marks(listed, mark) != json.dumps(whole) else None)
    )
    if differs is not None:
        return differs
    lost, layout = _left_out(whole["blocks"])
    if inert is not None:
        inert.extend(layout)
    return _tex_left_out(lost, sources, made)
