"""G14, its fifth reading — no name from the code in the prose.

"hr_adj_main was 1.42" and "patients with ckd_flag" are sentences written from the
analysis's side: the name is the script's, and the reader has never seen the script. Three
kinds of word are read as such a name (Basile, D12.1, 2026-11-06):

* exactly a key the analysis emitted, `ror.point`, or the same with the namespace its
  binding gives it, `results.ror.point`: the binding without its braces;
* exactly the name of a variable in the data dictionary (`design/data_dictionary.yaml`),
  `age_group`, which the finding gives with the dictionary's label for it;
* any word written as code writes one, with underscores between its parts, `hr_adj_main`.

A key or a name is read only where it is shaped as code is: with an underscore or a dot in
it, or in camelCase from two small letters, `ckdFlag`. The example's dictionary names a
variable `sex`, and `BMI`, `eGFR` and `CD4` are the prose's words too (D12.4, 2026-11-07).

**A code span is printed too.** A key or a dictionary name written in one,
`` `hr_adj_main` ``, is read as it is in a sentence. Any other word with underscores in a
code span is not: it is a function or a package, put in code on purpose (D12.3).

**What is not prose is not read.** The views this reads have the bindings, the citation
keys, the URLs and link targets, the listings, the comments, the maths, LaTeX's commands and
the reference list taken out already (`language._hidden`, `text/latex/words.py`), and the
view of the code spans has the same places hidden (`language._set_aside`). Here a path or an
address is set aside too, a word in a run of characters that holds a slash, an `@` or a
backslash before a letter or a digit, and so is a file's name, a dotted word whose last part
is an extension; a table's cells, a Markdown table's and a LaTeX `tabular`'s, whose names
label its rows and columns (decision 13, 2026-11-13); and in Markdown the opening line of a
fenced div, an HTML tag, a pandoc attribute with an `=` in it, a TeX command, a reference
link's definition and the label of a reference link the file defines, none of which is
printed in the document. Machine text a paper quotes is set aside in two exact shapes and no
other: a name alone in angle brackets, a placeholder, `<PAPER_TEXT>`; and a `name = value`
line under a line that is only a `[section]` header, its quoted value running on to the
paragraph that closes it (Basile, 2026-11-22, "Exact shapes only", "Quote may close
later").

**The finding is a warning, and a failure at submission** (D12.2): the version a journal
receives has no word its reader cannot know. A word that is right with its underscores, a
taxon as GTDB writes it or a variable a data paper documents on purpose, is listed under
`language: code_names_kept:` in `paper.yaml` and is then not read anywhere (D12.5). Each
name is reported once, where it first stands, with how often it does.
"""

from __future__ import annotations

import re
from bisect import bisect_left
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from manuscript_guard.findings import FAIL, WARN, Finding, Report
from manuscript_guard.gates.vocabulary import context, how_often
from manuscript_guard.policy import SUBMISSION
from manuscript_guard.said import say
from manuscript_guard.text.masking import NUL

GATE = "G14"
CODE = "code-name-in-prose"

#: The namespace a binding gives a key of the results.
RESULTS = "results."

# A part of a name: letters and digits, the underscore no part of one.
_PART = r"[^\W_]+"
# What joins two parts with underscores: one or more, each typed bare, escaped as Markdown
# escapes it, `\_`, or as the LaTeX reader writes `\_`, an underscore and a NUL after it.
_UNDERSCORES = r"(?:\\?_\x00?)+"
# A word as this reading takes it: parts joined by underscores or by a dot.
_NAME = re.compile(rf"(?<![^\W_]){_PART}(?:(?:{_UNDERSCORES}|\.){_PART})*")
# What the name is with the backslashes and NULs of its underscores taken out.
_TYPED = re.compile(r"\\(?=_)|\x00")
# camelCase from two small letters: `ckdFlag`, and not `eGFR`, `mRNA` or `lncRNA`.
_CAMEL = re.compile(r"[a-z]{2,}[A-Z][a-z]")
# The last part of a file's name: `.py`, `.csv`, `.sas7bdat`.
_EXTENSION = re.compile(r"(?=[0-9]*[A-Za-z])[A-Za-z0-9]{1,10}")
# A backslash that separates the folders of a path: one before a letter or a digit, which
# Markdown escapes nothing with.
_FOLDER = re.compile(r"\\(?=[^\W_])")
# How far either side of a word its run of characters is looked at for a path.
_REACH = 200
# What ends the run of a name for G14's notation, besides a blank: the value after `=` is read,
# unless it runs on into the run of another name; no other sign ends it (Basile, 2026-11-22,
# "'=' ends the token"; DESIGN.md, Known gaps).
_RUN_ENDS = "="
# In Markdown, what is not printed: the opening or closing line of a fenced div, an HTML
# tag, a pandoc attribute holding an `=` (`{custom-style="Body_Text"}`) and a TeX command
# with its arguments.
_UNPRINTED = re.compile(
    r"^[ \t]*:{3,}[^\n]*"
    r"|</?[A-Za-z][A-Za-z0-9-]*(?:[ \t][^<>\n]*)?/?>"
    r"|\{[^{}\n]*=[^{}\n]*\}"
    r"|\\[A-Za-z]+(?:\[[^\[\]\n]*\])*(?:\{[^{}\n]*\})*",
    re.MULTILINE,
)
# A reference link's definition, `[label]: target` at the start of a line, which pandoc
# does not print, nor a line it reads as one; and a reference link's label after its text,
# `[text][label]`, which pandoc prints only where no definition has that label, matched
# whatever its case (rounds 1 and 2 of #575).
_DEFINITION = re.compile(r"^[ ]{0,3}\[([^\]\n\x00]+)\]:[^\n]*", re.MULTILINE)
_LABEL = re.compile(r"(?<=\])\[([^\[\]\n]*)\]")
# Machine text a paper quotes, in two exact shapes and no other, read in the view G14 reads
# (Basile, 2026-11-22, "Exact shapes only"). A name standing alone in angle brackets is a
# placeholder a program fills: `<PAPER_TEXT>` as Markdown takes it bare, which pandoc reads
# as an HTML tag and prints nothing of, `\<PAPER_TEXT\>` as pandoc writes it from a .docx,
# whose escapes the view holds as NULs, and `<PAPER\_TEXT>` as LaTeX writes it. Nothing of a
# word against either bracket, an escaped one too, `n\<max_len\> m`, and no blank inside, so a
# sign of a comparison, `n < max_len > m`, `1<max_len>2`, is none.
_PLACEHOLDER = re.compile(
    rf"(?:(?<![\w\\\x00])[\\\x00]|(?<![\w\\\x00]))<{_PART}(?:{_UNDERSCORES}{_PART})+"
    r"[\\\x00]?>(?!\w)"
)
# A key of a TOML file as typed: parts of letters and digits joined by underscores, bare or
# escaped, or by hyphens.
_KEY = rf"[^\W_]+(?:(?:{_UNDERSCORES}|-)[^\W_]+)*"
# A line that is only a section's header, `[bot.settings]`, its brackets escaped as Markdown
# escapes them, bold as Word writes it or not: `**\[app\]**`. Its key starts with a letter, so
# that a reference's number alone on a line, `[1]`, opens no section (#768 round 1).
_SECTION = re.compile(rf"(\*\*|__)?\\?\[(?=[^\W\d_]){_KEY}(?:\.{_KEY})*\\?\](?(1)\1)")
# A line that is only `name = value`, the value a quoted string, its quotes escaped as pandoc
# writes them from a .docx or not, a literal string, a number, true or false, or a list in
# brackets.
# What a quoted string holds: no quote, and an escaped character other than a quote.
_QUOTED = r'(?:\\[^"\n]|[^"\\\n])*'
_SETTING = re.compile(
    rf"{_KEY}[ \t]*=[ \t]*"
    rf"""(?:\\?"{_QUOTED}\\?"|'[^'\n]*'|[-+]?\d+(?:\.\d+)?|true|false"""
    r"|\\?\[[^\[\]\n]*\\?\])"
)
# A `name = value` line whose quote does not close on it, and the line that closes it: a
# value the Word conversion broke over paragraphs (Basile, 2026-11-22, "Quote may close
# later").
_OPENED = re.compile(rf'{_KEY}[ \t]*=[ \t]*\\?"{_QUOTED}')
_CLOSING = re.compile(rf'{_QUOTED}\\?"')
_LINE = re.compile(r"[^\n]+")
# What a line of the view may hold besides its text: blanks, and NULs where nothing prints.
_BLANK = " \t\r" + NUL

KEY = "key"
VARIABLE = "variable"
SNAKE = "snake"


@dataclass(frozen=True)
class Prose:
    """One manuscript file as this reading takes it: `printed` is the text G14 reads as
    sentences and headings, NUL elsewhere; `code` is the text of its code spans, NUL
    elsewhere. Both have the file's length, so an offset is the file's. `tables` are where
    its tables' cells run, which are not read: a Markdown table's lines, of the four kinds
    pandoc reads, and a LaTeX `tabular` and its kin less its captions and footnotes
    (`language._File.tables`). `headings` are where its headings run, in order, as the
    reading finds them (`language._File.headings`)."""

    path: Path
    text: str
    printed: str
    code: str
    line_of: Callable[[int], int]
    tables: tuple[tuple[int, int], ...] = ()
    headings: tuple[tuple[int, int], ...] = ()


@dataclass(frozen=True)
class Names:
    """What the analysis and the dictionary name: the keys of the results, each variable's
    label by its name, and the words the paper keeps although they look like code."""

    keys: frozenset[str] = frozenset()
    labels: dict[str, str] = field(default_factory=dict)
    kept: frozenset[str] = frozenset()


@dataclass(frozen=True)
class _Use:
    place: int
    offset: int
    length: int
    prose: Prose
    in_code: bool


@dataclass
class _Found:
    name: str
    kind: str
    label: str | None
    uses: list[_Use] = field(default_factory=list)


def code_shaped(name: str) -> bool:
    """Whether a key or a dictionary name is one no word of the prose is written like: with
    an underscore or a dot in it, or in camelCase from two small letters."""
    return "_" in name or "." in name or bool(_CAMEL.match(name))


def joined_names(text: str) -> Iterator[tuple[int, int]]:
    """Where each word joined by underscores stands in `text`, `(start, end)`, its
    underscores typed as this reading reads them: bare, escaped, or as the LaTeX reader
    writes `\\_`."""
    for found in _NAME.finditer(text):
        if "_" in found.group():
            yield found.span()


def joined_runs(text: str) -> Iterator[tuple[int, int]]:
    """Where each run of characters with no blank in it that holds a word joined by
    underscores stands in `text`, `(start, end)`, taken as a path is looked for around a
    word (`_run`), but ended by `_RUN_ENDS` too: `UNEMP\\_DURA\\_6-12mth` whole, whose name
    ends at the hyphen, and `C_max` alone in `C_max=12mg`. G14's notation reads no space left
    out anywhere in one (`notation`; Basile, 2026-11-22, "Skip the whole token", "'=' ends
    the token")."""
    for start, end in joined_names(text):
        yield _run(text, start, end, _RUN_ENDS)


def _exact(name: str, names: Names) -> tuple[str, str | None] | None:
    """What a word is that is exactly a dictionary's variable or a key of the results, and
    the variable's label; None for any other word. A variable before a key: its label says
    what to write instead."""
    if not code_shaped(name):
        return None
    if name in names.labels:
        return VARIABLE, names.labels[name]
    if name in names.keys or (name.startswith(RESULTS) and name[len(RESULTS) :] in names.keys):
        return KEY, None
    return None


def _runs_on(text: str, at: int) -> bool:
    """Whether the character at `at` belongs to the run a word stands in: anything but a
    blank, and a NUL only where the LaTeX reader put it after an underscore."""
    char = text[at]
    if char == NUL:
        return at > 0 and text[at - 1] == "_"
    return not char.isspace()


def _run(text: str, start: int, end: int, ends: str = "") -> tuple[int, int]:
    """Where the run of characters the word from `start` to `end` stands in begins and ends,
    looked at no further than `_REACH` either side; a character of `ends` ends it too."""
    left = start
    while (left > max(0, start - _REACH) and _runs_on(text, left - 1)
           and text[left - 1] not in ends):  # fmt: skip
        left -= 1
    right = end
    while (right < min(len(text), end + _REACH) and _runs_on(text, right)
           and text[right] not in ends):  # fmt: skip
        right += 1
    return left, right


def _in_a_path(text: str, start: int, end: int) -> bool:
    """Whether the word from `start` to `end` is part of a path or an address: its run of
    characters holds a slash, an `@` or a backslash between two folders."""
    left, right = _run(text, start, end)
    run = text[left:right]
    return "/" in run or "@" in run or bool(_FOLDER.search(run))


def _parts(word: str, start: int) -> list[tuple[int, str]]:
    """The parts of a dotted word as typed, each with its offset."""
    parts, at = [], start
    for part in word.split("."):
        parts.append((at, part))
        at += len(part) + 1
    return parts


def _names_in(
    text: str, names: Names, *, in_code: bool
) -> Iterable[tuple[int, int, str, str, str | None]]:
    """Each name from the code in `text`: its offset, its length as typed, the name, what
    it is and the variable's label. In a code span only a key or a dictionary's variable.
    A path is looked for in `text` as it is, with what Markdown does not print taken out:
    pandoc drops `\\study` and `\\raw` from `C:\\study\\raw_hr_adj` as TeX commands, and
    prints `C:_hr_adj` (round 2 of #575)."""
    for found in _NAME.finditer(text):
        typed = found.group()
        name = _TYPED.sub("", typed)
        if not code_shaped(name) or name in names.kept:
            continue
        if _in_a_path(text, found.start(), found.end()):
            continue
        exact = _exact(name, names)
        if exact is not None:
            yield found.start(), len(typed), name, *exact
            continue
        parts = _parts(typed, found.start())
        if len(parts) > 1 and _EXTENSION.fullmatch(parts[-1][1]):
            continue  # a file's name: `ckd_flag.csv`
        for at, part in parts:
            plain = _TYPED.sub("", part)
            if "_" not in plain or plain in names.kept:
                continue
            exact = _exact(plain, names)
            if exact is not None:
                yield at, len(part), plain, *exact
            elif not in_code and any(char.isalpha() for char in plain):
                yield at, len(part), plain, SNAKE, None


def _label(written: str) -> str:
    """A reference link's label as pandoc matches it: in small letters, as pandoc lowers it
    (not `casefold`, which makes `ß` `ss`), its runs of blanks folded."""
    return " ".join(written.split()).lower()


def _blank(found: re.Match[str]) -> str:
    return re.sub(r"[^\n]", NUL, found.group())


def _unprinted(printed: str, defined: set[str]) -> str:
    """`printed` with what Markdown does not print taken out as NUL: `_UNPRINTED`, the
    reference links' definitions, and each reference link's label in `defined`."""
    printed = _DEFINITION.sub(_blank, printed)
    printed = _LABEL.sub(
        lambda found: _blank(found) if _label(found[1]) in defined else found.group(), printed
    )
    return _UNPRINTED.sub(_blank, printed)


def _in_a_heading(start: int, end: int, headings: Sequence[tuple[int, int]]) -> bool:
    """Whether the line from `start` to `end` holds part of one of `headings`, in order and
    apart: the last that starts before `end` reaches past `start`."""
    at = bisect_left(headings, (end, -1)) - 1
    return at >= 0 and max(headings[at][1], headings[at][0] + 1) > start


def _machine_text(printed: str, headings: Sequence[tuple[int, int]]) -> list[tuple[int, int]]:
    """Where `printed`, the view G14 reads, quotes machine text: each placeholder
    (`_PLACEHOLDER`), and each `name = value` line (`_SETTING`) under a line that is only a
    `[section]` header (`_SECTION`), with only such lines or blank ones between; a line of
    nothing printed is blank. A value whose quote does not close on its line runs on to the
    line that closes it (`_closed`), a heading the reading finds ending it (`headings`,
    where each runs, in order). A boxed environment as such is not set aside (Basile,
    2026-11-22, "Exact shapes only", "Quote may close later")."""
    spans = [found.span() for found in _PLACEHOLDER.finditer(printed)]
    lines = []  # each line's text without its blanks, where that starts, and if a heading
    for line in _LINE.finditer(printed):
        typed = line.group()
        heading = _in_a_heading(line.start(), line.end(), headings)
        lines.append((line.start() + len(typed) - len(typed.lstrip(_BLANK)),
                      typed.strip(_BLANK), heading))  # fmt: skip
    under_a_section, at = False, 0
    while at < len(lines):
        start, bare, _heading = lines[at]
        last = _closed(lines, at) if under_a_section and _OPENED.fullmatch(bare) else None
        if _SECTION.fullmatch(bare):
            under_a_section = True
        elif under_a_section and _SETTING.fullmatch(bare):
            spans.append((start, start + len(bare)))
        elif last is not None:
            spans.append((start, lines[last][0] + len(lines[last][1])))
            at = last
        elif bare:
            under_a_section = False
        at += 1
    return spans


def _closed(lines: list[tuple[int, str, bool]], at: int) -> int | None:
    """The index of the line that closes the quote the line at `at` opens: the first after
    it with a quote in it, where that quote ends the line and nothing between is a
    `[section]` or a `name = value` line or a heading; None where the quotes do not pair so."""
    for index in range(at + 1, len(lines)):
        _start, bare, heading = lines[index]
        if heading or any(shape.fullmatch(bare) for shape in (_SECTION, _SETTING, _OPENED)):
            return None
        if '"' in bare:
            return index if _CLOSING.fullmatch(bare) else None
    return None


def _celled(view: str, tables: Iterable[tuple[int, int]]) -> str:
    """`view` with each table's text NUL, its line breaks kept: a name in a cell labels a
    row or a column, and is no word of a sentence (decision 13, 2026-11-13: 98 findings in
    one paper's tabulars, all false). The machine text a paper quotes is set aside so too
    (`_machine_text`)."""
    out = list(view)
    for start, end in tables:
        out[start:end] = [char if char == "\n" else NUL for char in view[start:end]]
    return "".join(out)


def _views(prose: Prose) -> tuple[str, str]:
    """The sentences and the code spans of `prose` as this reading reads them: the tables'
    cells out of both, and the machine text it quotes out of the sentences only, since a key
    or a variable in a code span inside it is still one the reader cannot know (#768 round
    1)."""
    aside = [*prose.tables, *_machine_text(prose.printed, prose.headings)]
    return _celled(prose.printed, aside), _celled(prose.code, prose.tables)


def judge_code_names(passages: Iterable[Prose], names: Names, stage: str | None = None) -> Report:
    """The findings of this reading over the whole manuscript in the order it is read: one
    for each name, at its first use, with how often it is used. A warning, and a failure at
    the submission stage."""
    found: dict[str, _Found] = {}
    passages = list(passages)
    # The labels defined anywhere, as typed: under the reference list, which `printed` has
    # hidden, or in another file, which the build joins to this one (round 3 of #575).
    defined = {_label(hit[1]) for prose in passages for hit in _DEFINITION.finditer(prose.text)}
    for place, prose in enumerate(passages):
        printed, code = _views(prose)
        uses = [
            (offset, length, name, kind, label, in_code)
            for text, in_code in ((_unprinted(printed, defined), False), (code, True))
            for offset, length, name, kind, label in _names_in(text, names, in_code=in_code)
        ]
        for offset, length, name, kind, label, in_code in sorted(uses, key=lambda use: use[0]):
            entry = found.setdefault(name, _Found(name, kind, label))
            entry.uses.append(_Use(place, offset, length, prose, in_code))
    severity = FAIL if stage == SUBMISSION else WARN
    return Report(tuple(_finding(entry, severity) for entry in found.values()))


def _finding(entry: _Found, severity: str) -> Finding:
    first = entry.uses[0]
    prose = first.prose
    where = say("a code span" if first.in_code else "the prose")
    if entry.kind == VARIABLE:
        said = say("{name} is the name of a variable in the data dictionary, which labels it "
                   "{label}", name=repr(entry.name), label=repr(entry.label))  # fmt: skip
        what = say("write what it is, as the label says: {label}", label=repr(entry.label))
    elif entry.kind == KEY:
        said = say("{name} is a key of the results the analysis wrote", name=repr(entry.name))
        what = say("write what the value is, and bind the value itself as `{binding}`",
                   binding=f"{{{{results.{entry.name.removeprefix(RESULTS)}}}}}")  # fmt: skip
    else:
        said = say("{name} is written with underscores, the way a name in code is written",
                   name=repr(entry.name))  # fmt: skip
        what = say(
            "write what it is in words; a subscript is written `C~max~`, or in maths. "
            "Put a function's or a package's name in a code span"
        )
    return Finding(
        gate=GATE,
        code=CODE,
        severity=severity,
        message=say("{said}, and the reader has never seen it: it is used {times}, first in "
                    "{where}", said=said, times=how_often(len(entry.uses)), where=where),
        path=prose.path,
        line=prose.line_of(first.offset),
        context=context(prose.text, first.offset, first.length),
        hint=say("{what}. If the paper is right to print it, list it under `language: "
                 "code_names_kept:` in paper.yaml", what=what),
        subject=entry.name,
        at=first.offset,
        span=(first.offset, first.offset + first.length),
    )
