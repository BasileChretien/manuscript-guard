"""Two versions side by side: sections, tables, figures, numbers and claims.

- **Sections** are matched by their titles as printed, without their numbers, in any case: a
  second section of one title with the second. Each is the same, changed (with its words in
  each version), new or gone, and moved where it no longer stands in the order it did.
- **Tables** are matched by their label, "Table 2" with "Table 2", "Supplementary Table 1"
  with "Table S1", and one with no label by its caption; then cell by cell, each column by
  its header where the header is in each version once, by its place among the rest, and
  each row by its first cell. A column or a row added or removed is said. A table renumbered
  is one gone and one new (DESIGN.md, "Known gaps").
- **Figures** are matched by their label, and their captions compared. A picture is not.
- **Commands** a LaTeX paper defines for itself: each used in both versions that does not stand
  for the same in both, `\\total` printing 412 in one and 421 in the other. The text has what a
  plain one prints and leaves out what any other does, so a section, a table or a caption that
  reads the same is not said to be the same where one of them, or a displayed formula, is not
  (`comparing.commands`).
- **Numbers**, with citation keys and bindings, as `reworded` reads them (`reworded.facts`),
  in the prose: those of the reference list and of the tables are left to the reference list
  and the tables. One gone and one new in two sentences paired within a changed stretch
  (`claims.changed`, which lines the sentences up), each with the one most like it by the
  words they share, or in a sentence that reads alike but for its citations and bindings, is
  one changed; the rest are gone or new, each where its sentence is not in the
  other version.
- **Claims**: each changed sentence that claims more, less or the opposite (`claims.moved`).

A PDF holds no table and no figure as one (`auditing.pdf`): where either version is a PDF, the
tables and the figures are not compared, and that is said once for each; a PDF's numbers in
its tables are compared as its prose's.

Each is a fact with its place; none is a verdict, and none is counted by `--strict`.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from collections import Counter
from collections.abc import Callable, Sequence

from manuscript_guard import claims
from manuscript_guard.auditing.measured import measured
from manuscript_guard.auditing.report import Item, about
from manuscript_guard.comparing.commands import Both, named
from manuscript_guard.comparing.versions import Display, Heading, Version
from manuscript_guard.findings import INFO, WARN, cut
from manuscript_guard.gates.revision import as_quoted
from manuscript_guard.keys import NONE, placed
from manuscript_guard.reworded import NUMBER, Fact, facts
from manuscript_guard.said import anded, in_turn, say
from manuscript_guard.text.latex.defined import Commands

GATE = "compare"
SECTIONS = "Sections"
TABLES = "Tables"
FIGURES = "Figures"
COMMANDS = "Commands of the authors' own"
NUMBERS = "Numbers, citations and bindings"
CLAIMS = "Claims"
#: How much of a sentence a finding shows with it.
SHOWN = 160


def shown(text: str) -> str:
    said = " ".join(text.split())
    return said if len(said) <= SHOWN else cut(said, SHOWN - 3) + "..."


def _key(title: str) -> str:
    return " ".join(re.findall(r"\w+", title.casefold()))


def _item(section: str, code: str, message: str, version: Version, line: int | None,
          severity: str = INFO, context: str | None = None) -> Item:  # fmt: skip
    path, at = version.place(line) if line else (version.path, None)
    return Item(section, GATE, code, message, severity, False, path, at, context)


def _words(text: str) -> int:
    return len(as_quoted(text).split())


def _ordered(pairs: list[tuple[int, int]]) -> set[tuple[int, int]]:
    """The longest run of `pairs`, given in the old order, that is in order in the new: the
    rest moved."""
    best: list[list[tuple[int, int]]] = []
    for pair in pairs:
        longest = max((run for run in best if run[-1][1] < pair[1]), key=len, default=[])
        best.append([*longest, pair])
    return set(max(best, key=len, default=[]))


# ---------------------------------------------------------------------------- sections


def _named(heading: Heading) -> str:
    if not heading.level:
        return say("the text before the first heading")
    if not heading.title:
        return say("a section with no title")
    return say("the section {title}", title=repr(heading.title))


def _occurrences(headings: Sequence[Heading]) -> dict[tuple[str, int], int]:
    seen: Counter[str] = Counter()
    keyed = {}
    for at, heading in enumerate(headings):
        key = _key(heading.title)
        keyed[(key, seen[key])] = at
        seen[key] += 1
    return keyed


def _named_under(headings: Sequence[Heading]) -> list[str]:
    """Each section as its key names it (`keys`), `parent/title`: its title as it is
    matched, after the title of the section it stands under where it stands under one,
    "results/sensitivity", so that two sections of one title under two others are told
    apart."""
    open_: list[Heading] = []
    found = []
    for heading in headings:
        while open_ and open_[-1].level >= heading.level:
            open_.pop()
        parent = _key(open_[-1].title) if open_ and heading.level else ""
        found.append(f"{parent}/{_key(heading.title)}" if parent else _key(heading.title))
        if heading.level:
            open_.append(heading)
    return found


def sections(old: Version, new: Version) -> list[Item]:
    """Each section of either version: the same, changed, new, gone or moved."""
    was, now = _occurrences(old.sections), _occurrences(new.sections)
    named_was, named_now = _named_under(old.sections), _named_under(new.sections)
    pairs = sorted((at, now[key]) for key, at in was.items() if key in now)
    kept = _ordered(pairs)
    matched = {after: before for before, after in pairs}
    both = Both(old.commands, new.commands)
    found: list[Item] = []
    for at, heading in enumerate(new.sections):
        if at not in matched:
            found.append(about(_item(SECTIONS, "section-new",
                                     say("{section} is new in v2", section=_named(heading)),
                                     new, heading.line), named_now[at], NONE))  # fmt: skip
            continue
        before = old.sections[matched[at]]
        words = _words(before.body), _words(heading.body)
        same = as_quoted(before.body) == as_quoted(heading.body)
        # Each count as it is printed, with its thousands' separator.
        said = (say("the same in both versions") if same else
                say("changed: {old} words in v1, {new} in v2", old=f"{words[0]:,}",
                    new=f"{words[1]:,}"))  # fmt: skip
        code = "section-same" if same else "section-changed"
        reasons, of_a_command = both.unlike(before.marked or before.body,
                                            heading.marked or heading.body) if same else ([], False)
        if reasons:
            code = "section-command" if of_a_command else "section-formula"
            said = say("the same words in both versions, but {reasons}", reasons=in_turn(reasons))
        if (matched[at], at) not in kept:
            code, said = "section-moved", say("moved, and {said}", said=said)
        message = say("{section}: {said}", section=_named(heading), said=said)
        found.append(about(_item(SECTIONS, code, message, new, heading.line), named_now[at],
                           NONE))  # fmt: skip
    gone = sorted(set(range(len(old.sections))) - set(matched.values()))
    # A section is keyed by its title as it is matched (`keys`).
    found += [about(_item(SECTIONS, "section-gone",
                          say("{section} is gone from v2", section=_named(old.sections[at])),
                          old, old.sections[at].line), named_was[at], NONE)
              for at in gone]  # fmt: skip
    return found


# ------------------------------------------------------------------------------ tables


def _matched(old: Sequence[Display], new: Sequence[Display]) -> list[tuple[int | None, int | None]]:
    """Each display of either version with its counterpart, or None: by label; one with no
    label by its caption, and then by the order of those with neither."""
    pairs: list[tuple[int | None, int | None]] = []
    left = list(range(len(old)))
    for at, item in enumerate(new):
        found = None
        if item.label is not None:
            found = next((b for b in left if old[b].label == item.label), None)
        elif item.caption:
            found = next((b for b in left if old[b].label is None
                          and _key(old[b].caption) == _key(item.caption)), None)  # fmt: skip
        else:
            found = next((b for b in left if old[b].label is None and not old[b].caption), None)
        if found is not None:
            left.remove(found)
        pairs.append((found, at))
    return pairs + [(b, None) for b in left]


def _name(item: Display) -> str:
    if item.label:
        return item.label
    return (say("the table {caption}", caption=repr(shown(item.caption))) if item.caption
            else say("a table with no caption"))


def _rows(rows: Sequence[tuple[str, ...]]) -> dict[tuple[str, int], tuple[str, ...]]:
    seen: Counter[str] = Counter()
    keyed = {}
    for row in rows:
        key = _key(row[0]) if row else ""
        keyed[(key, seen[key])] = row
        seen[key] += 1
    return keyed


def _folded_header(text: str) -> str:
    return " ".join(text.casefold().split())


def _columns(was: Sequence[str], now: Sequence[str]) -> tuple[list[tuple[int, int]], list[int],
                                                               list[int]]:  # fmt: skip
    """The columns of a table in the two versions, paired: the first with the first, which
    holds the rows' labels; one whose header is in each version once, and not empty, with the
    one of that header, wherever it stands, as typed first, and in any case only where the
    header as typed has no partner ("n" and "N" in one table are two columns); the rest, with
    no header or one repeated, by their order among themselves. And the columns of v1 and of
    v2 that have none: a header in one version once and in the other not at all."""
    pairs = [(0, 0)] if was and now else []
    left_was, left_now = list(range(1, len(was))), list(range(1, len(now)))
    for fold in (lambda text: " ".join(text.split()), _folded_header):
        counted_was = Counter(fold(was[at]) for at in left_was)
        counted_now = Counter(fold(now[at]) for at in left_now)
        for at in list(left_was):
            key = fold(was[at])
            if key and counted_was[key] == 1 and counted_now[key] == 1:
                other = next(there for there in left_now if fold(now[there]) == key)
                pairs.append((at, other))
                left_was.remove(at)
                left_now.remove(other)
    counted_was = Counter(_folded_header(was[at]) for at in left_was)
    counted_now = Counter(_folded_header(now[at]) for at in left_now)

    def alone(header: str, mine: Counter, theirs: Counter) -> bool:
        return bool(header) and mine[header] == 1 and not theirs[header]

    gone = [at for at in left_was if alone(_folded_header(was[at]), counted_was, counted_now)]
    new = [at for at in left_now if alone(_folded_header(now[at]), counted_now, counted_was)]
    rest_was = [at for at in left_was if at not in gone]
    rest_now = [at for at in left_now if at not in new]
    pairs += list(zip(rest_was, rest_now, strict=False))
    gone += rest_was[len(rest_now) :]
    new += rest_now[len(rest_was) :]
    return sorted(pairs, key=lambda pair: pair[1]), gone, new


def _title(header: Sequence[str], at: int) -> str:
    return header[at] if at < len(header) and header[at].strip() else str(at + 1)


def _cells(name: str, was: Sequence[tuple[str, ...]], now: Sequence[tuple[str, ...]]) -> list[str]:
    """What changed in a table, cell by cell: each column in one version only, then each row
    by its first cell, its cells by their columns as `_columns` pairs them. A column in one
    version only is said once, and its cells are not compared."""
    head_was = was[0] if was else ()
    header = now[0] if now else ()
    pairs, gone, new = _columns(head_was, header)
    said = [say("{table}: the column {column} is new in v2", table=name,
                column=repr(_title(header, at))) for at in new]
    said += [say("{table}: the column {column} is gone from v2", table=name,
                 column=repr(_title(head_was, at))) for at in gone]
    stood, stands = _rows(was[1:]), _rows(now[1:])
    for key, row in stands.items():
        if key not in stood:
            said.append(say("{table}: the row {row} is new in v2", table=name,
                            row=repr(row[0] if row else "")))
            continue
        before = stood[key]
        for one_at, two_at in pairs:
            if not one_at and not two_at:
                continue
            one = before[one_at] if one_at < len(before) else ""
            two = row[two_at] if two_at < len(row) else ""
            if " ".join(one.split()) != " ".join(two.split()):
                one, two = _as_told(one, two)
            elif _read_by_name(one) != _read_by_name(two) and _stands(one) != _stands(two):
                one, two = _quoted(_read_by_name(one)), _quoted(_read_by_name(two))
            else:
                continue
            said.append(say("{table}, row {row}, column {column}: {was} in v1, {now} in v2",
                            table=name, row=repr(row[0]), column=repr(_title(header, two_at)),
                            was=one, now=two))  # fmt: skip
    said += [say("{table}: the row {row} is gone from v2", table=name,
                 row=repr(row[0] if row else ""))
             for key, row in stood.items() if key not in stands]  # fmt: skip
    return said


def _as_told(one: str, two: str) -> tuple[str, str]:
    """Two cells that read otherwise, as they read; with the names of the commands left out where
    one of them leaves any out and the other none: "1.42*" in v1, "1.42 \\sig" in v2."""
    whole = [cell.whole if isinstance(cell, _Cell) else cell for cell in (one, two)]
    lacks = [" ".join(cell.split()) != " ".join(read.split())
             for cell, read in zip((one, two), whole, strict=True)]  # fmt: skip
    if lacks[0] != lacks[1]:
        return _quoted(whole[0]), _quoted(whole[1])
    return repr(one), repr(two)


def _quoted(text: str) -> str:
    """`repr` of a text, with the backslash of a command in it as it is typed."""
    return repr(text).replace("\\\\", "\\")


class _Cell(str):
    """A cell as it reads; with the names of the commands of the authors' own in it, which are
    shown where nothing else tells two cells apart; with what they print, which is the same
    whatever their names; and with the names of those alone that the reading leaves out."""

    named: str
    stands: str
    whole: str


def _read_by_name(cell: str) -> str:
    return cell.named if isinstance(cell, _Cell) else " ".join(cell.split())


def _stands(cell: str) -> str:
    return cell.stands if isinstance(cell, _Cell) else " ".join(cell.split())


def _named_rows(display: Display, both: Both, commands: Commands) -> list[tuple[str, ...]]:
    """A table's rows in the version of `commands`, each cell a `_Cell`."""
    rows = []
    for row, marked in zip(display.rows, (display.marked or ("", display.rows))[1], strict=True):
        cells = [_Cell(cell) for cell in row]
        for cell, one in zip(cells, marked, strict=True):
            cell.named = " ".join(both.written(one).split())
            cell.stands = both.printed(one, commands, stars=True)
            cell.whole = " ".join(named(one, commands).split())
        rows.append(tuple(cells))
    return rows


def _captions(was: Display, now: Display, both: Both) -> tuple[str, str] | None:
    """Two captions as they are said where they differ: as they read, and where they read the
    same with the names of the commands of the authors' own that the reading leaves out. None where
    they do not, where they print the same, or where it is the names alone that do."""
    if was.prints_as(now):
        return None
    if _key(was.caption) != _key(now.caption):
        return repr(shown(was.caption)), repr(shown(now.caption))
    marked = [next(one.marked_texts()) for one in (was, now)]
    stood, stands = (" ".join(both.written(one).split()) for one in marked)
    if _key(stood) == _key(stands) or (
            _key(both.printed(marked[0], both.old)) == _key(both.printed(marked[1], both.new))):
        return None
    return tuple(_quoted(shown(" ".join(named(one, commands).split())))
                 for one, commands in zip(marked, (both.old, both.new), strict=True))  # fmt: skip


def _display_item(section: str, code: str, message: str, display: Display) -> Item:
    return Item(section, GATE, code, message, INFO, False, display.path, display.line)


def _pdf_of(old: Version, new: Version) -> Version | None:
    """The version that is a PDF, v2 before v1, or None."""
    return next((version for version in (new, old) if version.kind == "PDF"), None)


def _not_compared(kind: str, section: str, old: Version, new: Version) -> list[Item]:
    """What is said where either version is a PDF, in place of comparing its `kind`."""
    pdf = _pdf_of(old, new)
    if pdf is None:
        return []
    which = "v2" if pdf is new else "v1"
    said = say("the tables are not compared: {version} is a PDF, whose tables are lines of "
               "text and not read as tables; their numbers are compared as the prose's"
               if kind == "tables" else
               "the figures are not compared: {version} is a PDF, whose figures are lines of "
               "text and not read as figures; their numbers are compared as the prose's",
               version=which)  # fmt: skip
    return [Item(section, GATE, "displays-not-compared", said, INFO, False, pdf.path)]


def tables(old: Version, new: Version) -> list[Item]:
    """Each table of either version: gone, new, its caption changed, and its cells."""
    if _pdf_of(old, new) is not None:
        return _not_compared("tables", TABLES, old, new)
    both = Both(old.commands, new.commands)
    found: list[Item] = []
    for before, after in _matched(old.tables, new.tables):
        if after is None:
            gone = old.tables[before]
            found.append(_display_item(TABLES, "table-gone",
                                       say("{table} is gone from v2", table=_name(gone)),
                                       gone))  # fmt: skip
            continue
        table = new.tables[after]
        if before is None:
            found.append(_display_item(TABLES, "table-new",
                                       say("{table} is new in v2", table=_name(table)),
                                       table))  # fmt: skip
            continue
        was = old.tables[before]
        changes = []
        if table.label and (captions := _captions(was, table, both)) is not None:
            changes.append(say("{table}: its caption changed: {was} in v1, {now} in v2",
                               table=_name(table), was=captions[0], now=captions[1]))  # fmt: skip
        if not (was.read and table.read):
            unread = anded([v for v, read in (("v1", was.read), ("v2", table.read))
                            if not read])  # fmt: skip
            found.append(_display_item(TABLES, "table-not-read",
                                       say("{table}: its cells in {versions} were not read: the "
                                           "float there holds no one table this reading pairs "
                                           "with its one caption, or a file it inputs was not "
                                           "read", table=_name(table), versions=unread),
                                       table))  # fmt: skip
            found += [_display_item(TABLES, "table-changed", said, table) for said in changes]
            continue
        changes += _cells(_name(table), _named_rows(was, both, old.commands),
                          _named_rows(table, both, new.commands))  # fmt: skip
        cells = sum(len(row) for row in table.rows)
        if not changes and (reasons := both.displays_unlike(was, table)):
            found.append(_display_item(TABLES, "table-command",
                                       say("{table}: its cells read the same in both versions "
                                           "({count} cells), but {reasons}", table=_name(table),
                                           count=cells, reasons=in_turn(reasons)),
                                       table))  # fmt: skip
        elif not changes:
            found.append(_display_item(TABLES, "table-same",
                                       say("{table}: the same in both versions, cell by cell "
                                           "({count} cells)", table=_name(table), count=cells),
                                       table))  # fmt: skip
        found += [_display_item(TABLES, "table-changed", said, table) for said in changes]
    return found


def figures(old: Version, new: Version) -> list[Item]:
    """Each figure of either version by its label: its caption the same or changed, new or
    gone. Its picture is not compared."""
    if _pdf_of(old, new) is not None:
        return _not_compared("figures", FIGURES, old, new)
    both = Both(old.commands, new.commands)
    found: list[Item] = []
    for before, after in _matched(old.figures, new.figures):
        if after is None:
            gone = old.figures[before]
            found.append(_display_item(FIGURES, "figure-gone",
                                       say("{figure} is gone from v2", figure=gone.label),
                                       gone))  # fmt: skip
        elif before is None:
            figure = new.figures[after]
            found.append(_display_item(FIGURES, "figure-new",
                                       say("{figure} is new in v2", figure=figure.label),
                                       figure))  # fmt: skip
        else:
            was, figure = old.figures[before], new.figures[after]
            if (captions := _captions(was, figure, both)) is not None:
                said = say("its caption changed: {was} in v1, {now} in v2", was=captions[0],
                           now=captions[1])  # fmt: skip
                code = "figure-changed"
            elif reasons := both.displays_unlike(was, figure):
                said = say("its caption has the same words in both versions, but {reasons}",
                           reasons=in_turn(reasons))
                code = "figure-command"
            else:
                said, code = say("its caption is the same in both versions"), "figure-same"
            found.append(_display_item(FIGURES, code,
                                       say("{figure}: {said} (its picture is not compared)",
                                           figure=figure.label, said=said),
                                       figure))  # fmt: skip
    return found


# ---------------------------------------------------------------- the authors' commands


def commands(old: Version, new: Version) -> list[Item]:
    """Each command the paper defines and uses in both versions that does not stand for the same
    in both, with what it prints in each, where it is defined."""
    found = []
    for one in Both(old.commands, new.commands).changed(_marked(old), _marked(new)):
        version = new if one.in_new else old
        defined = version.commands.definitions[one.name][-1]
        found.append(about(Item(COMMANDS, GATE, "command-changed", one.message, INFO, False,
                                defined.path, defined.line), f"\\{one.name}", NONE))  # fmt: skip
    return found


def _marked(version: Version) -> list[str]:
    """What the version's commands stand in: its sections, and its tables and figures."""
    return [*(one.marked for one in version.sections),
            *(text for one in (*version.tables, *version.figures) for text in one.marked_texts())]


# ----------------------------------------------------------------------------- numbers


def prose(version: Version, *, apart: bool = True,
          tables: bool = True) -> tuple[str, Callable[[int], int]]:  # fmt: skip
    """The version's text as its sentences are cut, and the line of the version each of its
    lines is: the lines set apart emptied, the reference list's and the tables', unless
    `apart` is false. A .docx's paragraphs, a line each, are set a blank line apart, so that
    a sentence ends where its paragraph does: a heading is no part of the sentence after it."""
    lines = version.text.split("\n")
    # With `tables` false a table's lines are prose, as a PDF's are, where the other version
    # is one: set apart on one side only, its numbers would be gone or new on the other.
    kept = version.set_apart if tables else version.set_apart - version.table_lines
    if apart and kept:
        lines = ["" if at in kept else line for at, line in enumerate(lines, 1)]
    if version.kind == "PDF":
        # A PDF's heading is a line of its own, which no sentence goes on through.
        titled = {heading.line for heading in version.sections if heading.level}
        lines = ["" if at in titled else line for at, line in enumerate(lines, 1)]
    if version.kind == "Word":
        return "\n\n".join(lines), lambda line: (line + 1) // 2
    return "\n".join(lines), lambda line: line


class _Read:
    """A version's prose, its facts and its sentences, each fact with its sentence."""

    def __init__(self, version: Version, tables: bool = True) -> None:
        self.version = version
        text, self.line = prose(version, tables=tables)
        self.text = text
        self.facts = facts(text)
        # A PDF's lines are no Markdown: a line opening on a list's marker opens a sentence.
        markdown = version.kind != "PDF"
        self.sentences = claims.sentences(text, markdown)
        spans = claims.sentence_spans(text, markdown)
        starts = [start for start, _first, _end in spans]
        self.spans = spans
        self.of = [bisect_right(starts, fact.start) - 1 for fact in self.facts]

    def said(self, line: int) -> str:
        """Where a line of the prose stands, in words: "line 4", "results.tex line 2"."""
        path, at = self.version.place(self.line(line))
        if self.version.pdf is not None and at:
            return self.version.pdf.said(at)
        if path == self.version.path:
            return say("line {line}", line=at) if at else say("at a line not known")
        return (say("{file} line {line}", file=path.name, line=at) if at
                else say("{file} at a line not known", file=path.name))

    def sentence(self, at: int) -> str:
        if at < 0 or at >= len(self.spans):
            return ""
        _start, first, end = self.spans[at]
        return self.text[first:end]


def numbers(old: Version, new: Version) -> list[Item]:
    """The numbers, citation keys and bindings of the prose gone, new or changed. Where
    either version is a PDF, whose tables cannot be set apart, the tables of both are read as
    prose, and that is said once."""
    pdf = _pdf_of(old, new)
    was, now = _Read(old, tables=pdf is None), _Read(new, tables=pdf is None)
    stood, stands = Counter(f.key for f in was.facts), Counter(f.key for f in now.facts)
    gone_left, new_left = stood - stands, stands - stood
    found: list[Item] = [] if pdf is None else [Item(
        NUMBERS, GATE, "tables-read-as-prose",
        say("tables are read as prose in both versions, since {version} is a PDF, whose "
            "tables cannot be set apart", version="v2" if pdf is new else "v1"),
        INFO, False, pdf.path)]  # fmt: skip
    taken_was: set[int] = set()
    taken_now: set[int] = set()
    for before, after in _units(was, now):
        lost = _taken([k for k in range(len(was.facts)) if was.of[k] in before],
                      was.facts, gone_left)  # fmt: skip
        came = _taken([k for k in range(len(now.facts)) if now.of[k] in after],
                      now.facts, new_left)  # fmt: skip
        for one, two in _paired(was, now, lost, came):
            taken_was.add(one)
            taken_now.add(two)
            fact = now.facts[two]
            # Keyed by what it was and is, and by the sentence of v2 it stands in (`keys`).
            found.append(about(_item(NUMBERS, "fact-changed",
                                     say("{was} on {place} of v1 is {now} in v2",
                                         was=was.facts[one].shown,
                                         place=was.said(was.facts[one].line), now=fact.shown),
                                     new, now.line(fact.line),
                                     context=shown(now.sentence(now.of[two]))),
                               f"{_said(was.facts[one].key)}\u2192{_said(fact.key)}",
                               placed(now.text, fact.start), fact.start))  # fmt: skip
        # What was taken out of the pools and found no partner goes back to them.
        for k in lost:
            if k not in taken_was:
                gone_left[was.facts[k].key] += 1
        for k in came:
            if k not in taken_now:
                new_left[now.facts[k].key] += 1
    found += _alone(was, gone_left, taken_was, (stood, stands), now, gone=True)
    found += _alone(now, new_left, taken_now, (stood, stands), was, gone=False)
    return found


def _said(key: tuple[str, str]) -> str:
    """A fact as its key names it: a number as typed, a citation or a binding with its
    kind."""
    kind, text = key
    return text if kind == NUMBER else f"{kind}:{text}"


def _units(was: _Read, now: _Read) -> list[tuple[set[int], set[int]]]:
    """The sentences of v1 and of v2 in which a fact may have changed, by their places: each
    stretch the two texts differ in (`claims.changed`), and each sentence that stands once
    in each with the same words, which may differ in what those leave out, a citation key
    or a binding."""
    index_was = {id(s): at for at, s in enumerate(was.sentences)}
    index_now = {id(s): at for at, s in enumerate(now.sentences)}
    units = [({index_was[id(s)] for s in before}, {index_now[id(s)] for s in after})
             for before, after in claims.changed(was.sentences, now.sentences)]  # fmt: skip
    keyed_was = Counter(s.key for s in was.sentences)
    keyed_now = Counter(s.key for s in now.sentences)
    where = {s.key: at for at, s in enumerate(now.sentences)}
    units += [({at}, {where[s.key]}) for at, s in enumerate(was.sentences)
              if keyed_was[s.key] == 1 and keyed_now[s.key] == 1]  # fmt: skip
    return units


def _words_of(read: _Read, at: int) -> set[str]:
    """A sentence's words, without its numbers, as sentences are set side by side."""
    if not 0 <= at < len(read.sentences):
        return set()
    return set(re.findall(r"[^\W\d_]+", read.sentences[at].key.casefold()))


def _paired(was: _Read, now: _Read, lost: list[int], came: list[int]) -> list[tuple[int, int]]:
    """The facts of a changed stretch, one gone with one new: each sentence of v1 with the
    sentence of v2 most like it, by the share of their words they have in common, each
    taken once, the likest first; and in each such pair of sentences the facts of one kind,
    in their order. A fact whose sentence has no counterpart, or none of its kind there, is
    paired with nothing."""
    alike = []
    for one in sorted({was.of[k] for k in lost}):
        mine = _words_of(was, one)
        for two in sorted({now.of[k] for k in came}):
            theirs = _words_of(now, two)
            shared = len(mine & theirs) / len(mine | theirs) if mine | theirs else 0.0
            if shared > 0:
                alike.append((-shared, one, two))
    used_was: set[int] = set()
    used_now: set[int] = set()
    pairs: list[tuple[int, int]] = []
    for _shared, one, two in sorted(alike):
        if one in used_was or two in used_now:
            continue
        used_was.add(one)
        used_now.add(two)
        for kind in dict.fromkeys(was.facts[k].kind for k in lost if was.of[k] == one):
            pairs += zip([k for k in lost if was.of[k] == one and was.facts[k].kind == kind],
                         [k for k in came if now.of[k] == two and now.facts[k].kind == kind],
                         strict=False)  # fmt: skip
    return pairs


def _taken(indices: list[int], found: Sequence[Fact], left: Counter) -> list[int]:
    """Those of `indices` whose fact is one more in this version than in the other, taken
    out of `left`."""
    taken = []
    for k in indices:
        key = found[k].key
        if left[key] > 0:
            left[key] -= 1
            taken.append(k)
    return taken


def _times(count: int) -> str:
    if count == 1:
        return say("once")
    return say("twice") if count == 2 else say("{count} times", count=count)


def _places(places: list[str]) -> str:
    """"line 4", "lines 4 and 9", "results.tex line 2 and line 7"."""
    places = list(dict.fromkeys(places))
    if all(place.startswith("line ") for place in places) and len(places) > 1:
        lines = [place[len("line ") :] for place in places]
        return say("lines {lines} and {last}", lines=lines[:-1], last=lines[-1])
    if len(places) == 1:
        return places[0]
    return say("{places} and {last}", places=places[:-1], last=places[-1])


def _alone(read: _Read, left: Counter, taken: set[int], counts: tuple[Counter, Counter],
           other: _Read, *, gone: bool) -> list[Item]:  # fmt: skip
    """Each fact one version holds more often than the other, and not paired as changed: at
    the places where its sentence is not in the other version, where those are enough to
    account for it, and otherwise at every place it stands."""
    stood, stands = counts
    elsewhere = {sentence.key for sentence in other.sentences}
    found = []
    for key in [key for key, count in left.items() if count > 0]:
        mine = [k for k, fact in enumerate(read.facts) if fact.key == key and k not in taken]
        if not mine:
            continue
        alone = [k for k in mine
                 if 0 <= read.of[k] < len(read.sentences)
                 and read.sentences[read.of[k]].key not in elsewhere]  # fmt: skip
        mine = alone if len(alone) >= left[key] else mine
        first = read.facts[mine[0]]
        lines = _places([read.said(read.facts[k].line) for k in mine])
        before, after = _times(stood[key]), _times(stands[key])
        if gone:
            said = say("{fact} is gone: it stood on {places} of v1" if not stands[key] else
                       "{fact} stood {before} in v1 and stands {after} in v2; on {places} of v1",
                       fact=first.shown, places=lines, before=before, after=after)  # fmt: skip
        elif not stood[key]:
            said = say("{fact} is new in v2, on {places}" if len(mine) > 1 else
                       "{fact} is new in v2", fact=first.shown, places=lines)  # fmt: skip
        else:
            said = say("{fact} stands {after} in v2 and stood {before} in v1; on {places} of v2",
                       fact=first.shown, places=lines, before=before, after=after)
        # One finding for all the places it stands: keyed by the fact alone (`keys`).
        found.append(about(_item(NUMBERS, "fact-gone" if gone else "fact-new", said,
                                 read.version, read.line(first.line),
                                 context=shown(read.sentence(read.of[mine[0]]))), _said(key),
                           NONE))  # fmt: skip
    return found


def claim_moves(old: Version, new: Version) -> list[Item]:
    """Each changed sentence of v2 that claims more, less or the opposite of what it did: a
    warning, but a sentence that may now say the opposite is a note, by how often it was
    right on real papers (`auditing.measured`)."""
    tables = _pdf_of(old, new) is None
    (was, _line), (now, line) = prose(old, tables=tables), prose(new, tables=tables)
    return [
        measured(_item(CLAIMS, finding.code, finding.message, new, line(finding.line), WARN))
        for finding in claims.moved(was, now, markdown=(old.kind != "PDF", new.kind != "PDF"),
                                    versions=True)
    ]  # fmt: skip
