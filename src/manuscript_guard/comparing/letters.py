"""The authors' response letter and the referee's own comments, held to the two versions.

**The letter.** Each quotation of four words or more in it, in straight or curly double
quotation marks, on one line or across a line break, and each block quotation (`>` lines, a
paragraph of them each), is looked for in both versions as G13 looks for a quoted revision
(`gates.revision.as_quoted`), as words of its own, a curly apostrophe read as a straight one.
Straight marks are paired in order within a paragraph; a paragraph whose straight marks are
odd in number, or one of which follows a digit (an inch's mark, or the end of a quotation
that ends in a number), has none of them read, and is named in a note instead:

- in v2 and not in v1: new as quoted (a note);
- in both: quoted as revised, but v1 had it (a warning);
- in v1 only: it quotes the first version (a note);
- in neither: it quotes text neither version holds (a warning), or, where the referee's
  comments are given and hold it, it quotes them (a note).

And each "Table N", "Figure N" and "Supplementary Table N" it names, and each title of a
section of either version, as the paper prints it, is a fact: where the letter names it,
and whether it changed. Nothing says whether the change is the one the letter claims.

**The referee's comments** are cut into items: numbered entries where two or more lines
open with a number ("1.", "2)", "Comment 3:"), paragraphs otherwise, a .docx's each one
(`read_text_of`). An item is matched to v2
only by a passage it quotes, or by a table, a figure or a section it names. A quoted passage
is unchanged in v2, changed (with the sentence v2 has where it stood, where the sentences
line up), gone, or not in v1 either. An item with neither is not matched, and is to be read.
No item is said to be answered.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from manuscript_guard import claims
from manuscript_guard.auditing.report import Item
from manuscript_guard.comparing.commands import Both
from manuscript_guard.comparing.differences import GATE, prose, shown
from manuscript_guard.comparing.versions import Display, Unreadable, Version, label_of
from manuscript_guard.findings import INFO, WARN
from manuscript_guard.gates.quotations import WORDS
from manuscript_guard.gates.revision import as_quoted, quoted_in
from manuscript_guard.said import anded, in_turn, say

LETTER = "Response letter"
COMMENTS = "Your comments"

NEW_AS_QUOTED = "quote-new-in-v2"
NOT_NEW = "quote-in-v1-already"
FIRST_VERSION = "quote-of-v1"
NEITHER = "quote-in-neither"
YOURS = "quote-of-your-comments"
#: What each outcome says, and how loudly.
SAID = {
    NEW_AS_QUOTED: (say("new as quoted: v2 has it and v1 did not"), INFO),
    NOT_NEW: (say("quoted as revised, but v1 had it: both versions hold it"), WARN),
    FIRST_VERSION: (say("quotes the first version: v1 has it and v2 does not"), INFO),
    NEITHER: (say("quotes text neither version holds"), WARN),
    YOURS: (say("quotes your comments, and neither version holds it"), INFO),
}

#: A quotation in curly double marks, which open and close, on one line or across a line
#: break; and a straight double mark, which does both and is an inch's mark as well.
_QUOTED = re.compile(
    r"\N{LEFT DOUBLE QUOTATION MARK}([^\N{RIGHT DOUBLE QUOTATION MARK}]+)"
    r"\N{RIGHT DOUBLE QUOTATION MARK}"
)
#: A straight mark; and one right after a digit or a vulgar fraction, which may be an inch's
#: mark, `5"` or `½"`, or the end of a quotation that ends in a number, `"the rate was 12"`:
#: which, nothing here tells.
_STRAIGHT = re.compile('"')
_AFTER_A_NUMBER = re.compile(
    r'(?<=[\d\N{VULGAR FRACTION ONE QUARTER}-\N{VULGAR FRACTION THREE QUARTERS}'
    r'\N{VULGAR FRACTION ONE SEVENTH}-\N{VULGAR FRACTION SEVEN EIGHTHS}])"')
#: What ends a paragraph, inside which the straight marks are paired.
_PARAGRAPH = re.compile(r"\n[ \t]*\n")
#: A line of a block quotation, its marks; and the marks a quoted block may be wrapped in.
_BLOCK = re.compile(r"^[ ]{0,3}>(?:[ \t]?>)*[ \t]?")
_WRAPPING = "\"'\N{LEFT DOUBLE QUOTATION MARK}\N{RIGHT DOUBLE QUOTATION MARK} "
#: A table, a figure or a supplementary one named anywhere: "Table 2", "Fig. 3", "Table S1",
#: "Supplementary Table 4".
_NAMED = re.compile(
    r"(?<![\w])(?:(?P<supp>supplementary|supplemental|suppl\.)\s+)?"
    r"(?P<kind>tables?|figures?|figs?\.)\s*(?P<s>S)?(?P<n>\d{1,3})(?![\d])",
    re.IGNORECASE,
)
#: A line that opens a numbered comment: "1.", "(2)", "3)", "Comment 4:", "Point 5 -".
_NUMBERED = re.compile(
    r"^[ \t]*(?:\(?(?P<n>\d{1,3})[.)]"
    r"|(?:comment|point|item|issue|query|question|remark)\s*(?P<m>\d{1,3})\b[.:)]?)[ \t]+",
    re.IGNORECASE | re.MULTILINE,
)


@dataclass(frozen=True)
class Quotation:
    #: The line the quotation opens on, from 1.
    line: int
    #: Its words, as a quote of the paper is compared (`as_quoted`).
    quote: str
    block: bool = False


def folded(text: str) -> str:
    return as_quoted(text).replace("\N{RIGHT SINGLE QUOTATION MARK}", "'").replace(
        "\N{LEFT SINGLE QUOTATION MARK}", "'")  # fmt: skip


def _long_enough(quote: str) -> bool:
    return sum(any(c.isalpha() for c in word) for word in quote.split()) >= WORDS


def quotations(text: str, first: int = 1) -> list[Quotation]:
    """Each quotation of four words or more in `text`, and each paragraph of a block
    quotation, in the order they open; `first` is the line `text` starts on."""
    return _quotations(text, first)[0]


def unpaired(text: str, first: int = 1) -> list[tuple[int, int]]:
    """Each paragraph of `text` whose straight quotation marks are odd in number, or one of
    which follows a number, and whose straight quotations are therefore not read: its number
    among the paragraphs, and the line it opens on."""
    return _quotations(text, first)[1]


def _quotations(text: str, first: int) -> tuple[list[Quotation], list[tuple[int, int]]]:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    original = text
    lines = text.split("\n")
    found: list[Quotation] = []
    run: list[str] = []
    opened = 0

    def close() -> None:
        said = " ".join(" ".join(run).split()).strip(_WRAPPING)
        if said and _long_enough(said):
            found.append(Quotation(opened + first - 1, folded(said), True))
        run.clear()

    for at, line in enumerate(lines, 1):
        marks = _BLOCK.match(line)
        if marks is None or not line[marks.end() :].strip():
            close()
            if marks is not None:
                lines[at - 1] = " " * len(line)
            continue
        if not run:
            opened = at
        run.append(line[marks.end() :])
        lines[at - 1] = " " * len(line)
    close()
    rest = "\n".join(lines)
    spans = [(match.start(), match.group(1)) for match in _QUOTED.finditer(rest)
             if "\n\n" not in match.group(1)]  # fmt: skip
    straight, odd = _straight(original, rest)
    spans += straight
    for start, said in spans:
        if _long_enough(said):
            line = rest.count("\n", 0, start) + first
            found.append(Quotation(line, folded(said)))
    lines_of = [(number, original.count("\n", 0, start) + first) for number, start in odd]
    return sorted(found, key=lambda q: q.line), lines_of


def _paired(marks: list[int]) -> list[tuple[int, int]] | None:
    """The straight marks of a paragraph in pairs, in order; None where they are odd in
    number, and which of them is no quotation's cannot be told."""
    if len(marks) % 2:
        return None
    return list(zip(marks[::2], marks[1::2], strict=True))


def _straight(original: str, text: str) -> tuple[list[tuple[int, str]], list[tuple[int, int]]]:
    """Each quotation between two straight marks of one paragraph, `text` being `original`
    with its block quotations blanked; and each paragraph whose marks are not paired, odd
    in number or one of them after a number, by its number among the paragraphs of
    `original` and where it starts."""
    ends = [0, *(found.end() for found in _PARAGRAPH.finditer(original))]
    stops = [*(found.start() for found in _PARAGRAPH.finditer(original)), len(original)]
    found: list[tuple[int, str]] = []
    odd: list[tuple[int, int]] = []
    number = 0
    for low, high in zip(ends, stops, strict=True):
        if not original[low:high].strip():
            continue
        number += 1
        marks = [mark.start() for mark in _STRAIGHT.finditer(text, low, high)]
        pairs = None if _AFTER_A_NUMBER.search(text, low, high) else _paired(marks)
        if pairs is None:
            odd.append((number, low + len(original[low:high]) - len(original[low:high].lstrip())))
            continue
        found += [(opened, text[opened + 1 : closed]) for opened, closed in pairs]
    return found, odd


def held_in(quote: str, text: str) -> bool:
    """Whether `text` holds `quote` as words of its own, both as `folded` gives them: not
    the start or the end of a longer word or number ("was 2.1" is not in "was 2.15"). A
    LaTeX paper's cross-reference may stand for a number of the quote, as G13 reads one
    (`revision.quoted_in`)."""
    from manuscript_guard.text.latex.printed import POINTER

    at = text.find(quote)
    while at >= 0:
        end = at + len(quote)
        before = text[at - 1] if at else " "
        after, later = text[end : end + 1] or " ", text[end + 1 : end + 2] or " "
        joined_before = quote[:1].isalnum() and before.isalnum()
        joined_after = quote[-1:].isalnum() and (
            after.isalnum() or (quote[-1].isdigit() and after in ".," and later.isdigit()))
        if not joined_before and not joined_after:
            return True
        at = text.find(quote, at + 1)
    return POINTER in text and quoted_in(quote, text)


def outcome(quote: str, old: str, new: str, mine: str | None = None) -> str:
    """Where a quotation stands: `old`, `new` and `mine` as `folded` gives them."""
    in_old, in_new = held_in(quote, old), held_in(quote, new)
    if in_new:
        return NOT_NEW if in_old else NEW_AS_QUOTED
    if in_old:
        return FIRST_VERSION
    return YOURS if mine is not None and held_in(quote, mine) else NEITHER


def held(letter: str, old: str, new: str, mine: str | None = None) -> list[tuple[Quotation, str]]:
    """Each quotation of the letter, with where it stands in the two versions' texts."""
    texts = folded(old), folded(new), None if mine is None else folded(mine)
    return [(quote, outcome(quote.quote, *texts)) for quote in quotations(letter)]


# ---------------------------------------------------------------------- what is named


def named(text: str, titles: list[str], first: int = 1) -> dict[str, list[int]]:
    """Each table, figure and section title `text` names, with the lines it names it on."""
    found: dict[str, list[int]] = {}
    for match in _NAMED.finditer(text):
        label = label_of(match["kind"], bool(match["supp"] or match["s"]), match["n"])
        found.setdefault(label, []).append(text.count("\n", 0, match.start()) + first)
    for title in titles:
        pattern = r"(?<![\w])" + r"\s+".join(map(re.escape, title.split())) + r"(?![\w])"
        for match in re.finditer(pattern, text):
            found.setdefault(title, []).append(text.count("\n", 0, match.start()) + first)
    return found


def _titles(old: Version, new: Version) -> list[str]:
    titles = {heading.title for version in (old, new) for heading in version.sections}
    return sorted((title for title in titles if re.search(r"[^\W\d_]{2}", title)),
                  key=lambda title: (-len(title), title))  # fmt: skip


def _key(title: str) -> str:
    return " ".join(re.findall(r"\w+", title.casefold()))


def status(name: str, old: Version, new: Version) -> str:
    """Whether the table, figure or section `name` changed between the versions."""
    if re.fullmatch(r"(?:Table|Figure) S?\d+", name):
        kind = "tables" if name.startswith("Table") else "figures"
        pdfs = [label for label, version in (("v1", old), ("v2", new)) if version.kind == "PDF"]
        if pdfs:
            # A PDF holds no table and no figure as one (`auditing.pdf`): never "the same".
            return (say("not compared: {version} is a PDF", version=pdfs[0]) if len(pdfs) == 1
                    else say("not compared: v1 and v2 are PDFs"))  # fmt: skip
        was = [d for d in getattr(old, kind) if d.label == name]
        now = [d for d in getattr(new, kind) if d.label == name]
        unnumbered = [name for name, version in (("v1", old), ("v2", new))
                      if any(note.startswith(f"its {kind} ") for note in version.notes)]
        if unnumbered:
            versions = anded(unnumbered)
            return (say("the tables of {versions} are not numbered here", versions=versions)
                    if kind == "tables" else
                    say("the figures of {versions} are not numbered here", versions=versions))
        if not all(d.read for d in [*was, *now]):
            return say("its cells were not read")
        held_by = lambda d: (_key(d.caption), d.rows)  # noqa: E731
    else:
        kind = "sections"
        was = [h for h in old.sections if h.title == name]
        now = [h for h in new.sections if h.title == name]
        held_by = lambda h: as_quoted(h.body)  # noqa: E731
    if not was and not now:
        return say("found in neither version")
    if not now:
        return say("in v1 only: gone from v2")
    if not was:
        return say("new in v2")
    same = [held_by(d) for d in was] == [held_by(d) for d in now]
    reasons = _not_all_the_same(was, now, Both(old.commands, new.commands)) if same else []
    if reasons:
        return say("it reads the same in both versions, but {reasons}", reasons=in_turn(reasons))
    if kind == "tables":
        return say("its cells and caption the same in both versions" if same else
                   "its cells and caption changed")  # fmt: skip
    if kind == "figures":
        return say("its caption the same in both versions" if same else "its caption changed")
    return say("its text the same in both versions" if same else "its text changed")


def _not_all_the_same(was: list, now: list, both: Both) -> list[str]:
    """Why what reads the same is not (`comparing.commands`), each reason once."""
    found = []
    for before, after in zip(was, now, strict=True):
        if isinstance(after, Display):
            found += both.displays_unlike(before, after)
        else:
            found += both.unlike(before.marked or before.body, after.marked or after.body)[0]
    return list(dict.fromkeys(found))


def _lines(lines: list[int]) -> str:
    unique = list(dict.fromkeys(lines))
    return (say("line {line}", line=unique[0]) if len(unique) == 1
            else say("lines {lines}", lines=unique))  # fmt: skip


def _back(path: Path):
    """The line of the file a line of `read_text_of`'s text is: a .docx's paragraphs are set
    a blank line apart there."""
    if path.suffix.lower() == ".docx":
        return lambda line: (line + 1) // 2
    return lambda line: line


def _unpaired_items(section: str, path: Path, text: str, first: int = 1,
                    name: str = "") -> list[Item]:  # fmt: skip
    """A note for each paragraph whose straight quotations were not read; in a comment, of
    the comment, whose paragraphs are not the document's."""
    back = _back(path)
    found = [Item(section, GATE, "quotation-unpaired",
                  say("{comment}: {said}", comment=name, said=_unpaired(say("this comment")))
                  if name else _unpaired(say("paragraph {number}", number=number)),
                  INFO, False, path, back(line))
             for number, line in unpaired(text, first)]  # fmt: skip
    return found[:1] if name else found


def _unpaired(where: str) -> str:
    """What is said of a paragraph, or a comment, whose straight quotations are not read."""
    return say("the straight quotation marks in {where} cannot be paired: one has no partner, "
               "or one follows a number, where it may be an inch's mark or a quotation's end; "
               "its straight quotations were not read", where=where)


def letter_items(path: Path, letter: str, old: Version, new: Version,
                 mine: str | None = None) -> list[Item]:  # fmt: skip
    """What the response letter quotes and names, each held to the two versions, and each
    paragraph whose straight quotations were not read."""
    back = _back(path)
    found = _unpaired_items(LETTER, path, letter)
    for quote, said in held(letter, old.text, new.text, mine):
        message, severity = SAID[said]
        found.append(Item(LETTER, GATE, said,
                          say("the block quotation: {said}" if quote.block else
                              "the quotation: {said}", said=message),
                          severity, False, path, back(quote.line), shown(quote.quote)))  # fmt: skip
    for name, lines in named(letter, _titles(old, new)).items():
        lines = [back(line) for line in lines]
        found.append(Item(LETTER, GATE, "named",
                          say("{name}, named on {lines}: {status}", name=name,
                              lines=_lines(lines), status=status(name, old, new)),
                          INFO, False, path, lines[0]))  # fmt: skip
    return sorted(found, key=lambda item: item.line or 0)


# --------------------------------------------------------------------- the comments


def comment_items_of(text: str) -> list[tuple[str, int, str]]:
    """The referee's comments, each with its name, its first line and its text: numbered
    entries where two or more lines open with a number, paragraphs otherwise."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    starts = list(_NUMBERED.finditer(text))
    found = []
    if len(starts) >= 2:
        if text[: starts[0].start()].strip():
            found.append((say("the text before the first numbered comment"), 1,
                          text[: starts[0].start()]))  # fmt: skip
        ends = [match.start() for match in starts[1:]] + [len(text)]
        for match, end in zip(starts, ends, strict=True):
            number = match["n"] or match["m"]
            line = text.count("\n", 0, match.start()) + 1
            found.append((say("comment {number}", number=number), line,
                          text[match.start() : end]))  # fmt: skip
        return found
    at, count = 0, 0
    for paragraph in re.split(r"(\n[ \t]*\n)", text):
        if paragraph.strip() and not re.fullmatch(r"\n[ \t]*\n", paragraph):
            count += 1
            line = text.count("\n", 0, at) + 1 + len(paragraph) - len(paragraph.lstrip("\n"))
            found.append((say("paragraph {number}", number=count), line, paragraph))
        at += len(paragraph)
    return found


def _sentences(text: str, markdown: bool) -> tuple[list, list[tuple[int, int]], str]:
    """A version's sentences, where each stands in the text all of them make, folded;
    `markdown` is false for a PDF's text (`claims.block_cuts`)."""
    read = claims.sentences(text, markdown)
    joined, spans = "", []
    for _start, first, end in claims.sentence_spans(text, markdown):
        said = folded(text[first:end])
        spans.append((len(joined), len(joined) + len(said)))
        joined += said + " "
    return read, spans, joined


def now_reads(quote: str, old: Version, new: Version) -> tuple[str, str | None]:
    """What v2 has where a passage of v1 stood: "changed" with v2's sentences there, or with
    None where they cannot be lined up; or "gone" where v2 has no sentence in its place."""
    before_text, after_text = prose(old, apart=False)[0], prose(new, apart=False)[0]
    was, spans, joined = _sentences(before_text, old.kind != "PDF")
    now = claims.sentences(after_text, new.kind != "PDF")
    at = joined.find(quote)
    if at < 0:
        return "changed", None
    stood = {k for k, (start, end) in enumerate(spans) if start < at + len(quote) and at < end}
    index = {id(sentence): k for k, sentence in enumerate(was)}
    now_spans = claims.sentence_spans(after_text, new.kind != "PDF")
    now_index = {id(sentence): k for k, sentence in enumerate(now)}
    for before, after in claims.changed(was, now):
        if stood & {index[id(sentence)] for sentence in before}:
            texts = [after_text[now_spans[now_index[id(s)]][1] : now_spans[now_index[id(s)]][2]]
                     for s in after]  # fmt: skip
            return "changed", shown(" ".join(texts))
    return "gone", None


def comment_items(path: Path, text: str, old: Version, new: Version) -> list[Item]:
    """Each of the referee's comments, matched to v2 by what it quotes or names, or not."""
    olds, news = folded(old.text), folded(new.text)
    titles = _titles(old, new)
    back = _back(path)
    found = []
    for name, line, said in comment_items_of(text):
        found += _unpaired_items(COMMENTS, path, said, line, name)
        anchors = []
        for quote in quotations(said, line):
            if held_in(quote.quote, olds):
                if held_in(quote.quote, news):
                    anchors.append((quote.line, "comment-quote-unchanged",
                                    say("the passage it quotes is unchanged in v2"),
                                    quote.quote))  # fmt: skip
                    continue
                how, reads = now_reads(quote.quote, old, new)
                message = (say("the passage it quotes is gone from v2") if how == "gone" else
                           say("the passage it quotes changed in v2; v2 has there: {reads}",
                               reads=repr(reads)) if reads else
                           say("the passage it quotes changed in v2"))  # fmt: skip
                anchors.append((quote.line, f"comment-quote-{how}", message, quote.quote))
            elif held_in(quote.quote, news):
                anchors.append((quote.line, "comment-quote-in-v2",
                                say("the passage it quotes is not in v1, and v2 has it"),
                                quote.quote))  # fmt: skip
            else:
                anchors.append((quote.line, "comment-quote-in-neither",
                                say("the passage it quotes is not in v1 either, nor in v2"),
                                quote.quote))  # fmt: skip
        for label, lines in named(said, titles, line).items():
            anchors.append((lines[0], "comment-named",
                            say("it names {label}: {status}", label=label,
                                status=status(label, old, new)), None))  # fmt: skip
        if not anchors:
            found.append(Item(COMMENTS, GATE, "comment-not-matched",
                              say("{comment}: not matched: it quotes no passage and names no "
                                  "table, figure or section; read it", comment=name),
                              INFO, False, path, back(line)))  # fmt: skip
        found += [Item(COMMENTS, GATE, code, say("{comment}: {said}", comment=name, said=message),
                       INFO, False, path, back(at), None if quote is None else shown(quote))
                  for at, code, message, quote in anchors]  # fmt: skip
    return found


def read_text_of(path: Path, what: str) -> str:
    """A letter's or a comments file's text: Markdown or text as it is, a .docx as `audit`
    reads one, its paragraphs, a line each, set a blank line apart, so that each is a
    paragraph of its own, as Word shows it (`_back` gives the line back). Raises
    Unreadable."""
    from manuscript_guard.audit import UnreadableText, read_text
    from manuscript_guard.text.docx import NotADocx, read_docx_text

    if not path.is_file():
        raise Unreadable(f"{what} {path} does not exist" if not path.exists()
                         else f"{what} {path} is not a file")  # fmt: skip
    suffix = path.suffix.lower()
    try:
        if suffix == ".docx":
            return "\n\n".join(read_docx_text(path).text.split("\n"))
        if suffix in {".md", ".markdown", ".txt"}:
            return read_text(path).replace("\r\n", "\n").replace("\r", "\n")
    except (NotADocx, UnreadableText, OSError) as exc:
        raise Unreadable(f"{what} {path} cannot be read: {exc}") from None
    raise Unreadable(f"{what} {path} is not a .docx, .md or .txt, which is what compare reads")
