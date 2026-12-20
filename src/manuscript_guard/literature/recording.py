"""A value or a passage taken from a stored source, recorded only where G7 would take it.

Both records were YAML written by hand: a value with its quotation in `literature/ledger.yaml`,
and the passage that supports a citing sentence in `literature/passages.yaml`. `check` says
afterwards what is wrong with one. An agent with no editor and no hooks, in Claude Desktop, needs
the check before the writing (Basile, 2026-12-20: "Reading, plus safe writes"), and so does
anybody's typing slip.

So an entry is put through G7 alone before it is written, and it is refused where the gate would
fail it or could not check it: the quotation is not in the stored copy, the value is not in the
quotation, the passage is not in the work or is too short to say anything, or no copy that can be
read is stored. A sentence has to be one of the manuscript's that cites the work. What the gate
only warns of, a sentence that claims more than its passage, is recorded and said.

**What a person says is never written here.** Whether a passage supports its sentence, with who
judged it and when, and a value a person read in a source nobody can store (`attested.yaml`), are
statements of theirs, and no argument gives them.

An entry goes at the end of its file, whose text before it stays as it was, and the file is
written only where it reads back as the entries before and this one.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

from manuscript_guard.contracts._schema import _plain, read_structured, validate
from manuscript_guard.contracts.literature import (
    ABSTRACT_ONLY,
    FULL_TEXT,
    LEDGER_FILE,
    LITERATURE,
    Literature,
    load_literature,
)
from manuscript_guard.contracts.project import Project
from manuscript_guard.contracts.values import DisplayError, Value, derive_display, number_in
from manuscript_guard.dates import dates_in, parse_iso, readings
from manuscript_guard.findings import FAIL, INFO, Finding, Report
from manuscript_guard.literature.passages import (
    PASSAGES_FILE,
    Passage,
    read_passages,
    statement_words,
    survey,
)
from manuscript_guard.literature.sources import (
    UnreadableSource,
    _printed_forms,
    filed_name,
    is_abstract,
    normalise,
    quote_found,
    read_unfolded,
    stored_files,
)

#: The warnings that leave an entry unrecorded as a failure does: it was checked against
#: nothing, or shows nothing.
_NOT_ENOUGH = frozenset({"source-unreadable", "quote-too-short", "passage-unchecked",
                         "passage-too-short", "passage-not-here"})  # fmt: skip
#: The order an entry of the ledger is written in, as the scaffold and the skill show one.
_ORDER = ("key", "value", "display", "unit", "citekey", "depth", "source_file", "locator",
          "quote", "row", "column")  # fmt: skip
#: A number as YAML writes one. Anything else, a grouped number or "12 of 40", is kept as words.
_NUMBER = re.compile(r"-?(?:0|[1-9]\d*)(\.\d+)?")
#: An empty list, as `init` writes it, which no entry can be put after.
_EMPTY = re.compile(r"(?m)^(entries|passages):[ \t]*\[[ \t]*\](?=[ \t]*(?:#[^\r\n]*)?\r?$)")

#: The marks inside a number, of its decimals or its thousands: the Lancet prints "14·3".
_MARK = "[.,'\N{MIDDLE DOT}\N{BULLET OPERATOR}\N{DOT OPERATOR}]"
_SUPERSCRIPT = ("[\N{SUPERSCRIPT ONE}\N{SUPERSCRIPT TWO}\N{SUPERSCRIPT THREE}\N{SUPERSCRIPT ZERO}"
                "\N{SUPERSCRIPT FOUR}-\N{SUPERSCRIPT MINUS}]")  # fmt: skip
#: What a hyphen or a range's dash follows with no space, "IL-6", "10%-14%", and a minus does
#: not: a digit, a letter of a script written with spaces (U+00B0 to U+04FF: the accented, the
#: Greek and the Cyrillic, with "°" and "±"), a closing bracket, "%" or "+".
_BEFORE_A_DASH = "[0-9A-Za-z\u00b0-\u04ff%)+\\]]"
_MINUS = re.compile(rf"(?<!{_BEFORE_A_DASH})(?<!\+/)-$")
#: A dash with a space each side is a range's after a number, and may be a minus anywhere else.
_SPACED_DASH = re.compile(rf"(?<!{_BEFORE_A_DASH})(?<![0-9%)] )- $")
#: What stands before a number that is the end of another, or a limit: "14.3" is no 3, ".12" no
#: 12, "<14" no 14. A point after a word or another point ends a sentence or is an ellipsis.
_GOES_ON_BEFORE = re.compile(
    rf"[0-9]{_MARK}?$|(?<![.\w])\.$"
    "|(?<!-)[<>\N{LESS-THAN OR EQUAL TO}\N{GREATER-THAN OR EQUAL TO}\N{LESS-THAN OVER EQUAL TO}"
    "\N{GREATER-THAN OVER EQUAL TO}\N{LESS-THAN OR SLANTED EQUAL TO}"
    "\N{GREATER-THAN OR SLANTED EQUAL TO}]=? ?$")  # fmt: skip
#: And after one that is the start of another: "14.3" is no 14, "3.2 x 10-9" and "3.2e-9" no 3.2.
#: Ten to a power may have lost its superscript, "106", so ten with one or two digits is one.
_GOES_ON_AFTER = re.compile(
    rf"{_MARK}?[0-9]|{_SUPERSCRIPT}| ?\^|\*\*[-+]?[0-9]|[eE][-+]?[0-9]"
    rf"| ?[x*\N{{MULTIPLICATION SIGN}}] ?10"
    rf"(?: ?(?:\^|\*\*|{_SUPERSCRIPT})|[-+][0-9]|[1-9][0-9]?(?![0-9]))")  # fmt: skip


class NotRecorded(Exception):
    """Why an entry was not written."""


def _held_to(report: Report) -> list[Finding]:
    """What the gate says of the entry, for the person to read, or `NotRecorded`."""
    stops = [f for f in report.findings if f.severity == FAIL or f.code in _NOT_ENOUGH]
    if stops:
        raise NotRecorded("\n".join(
            f.message + (f"\n  {f.hint}" if f.hint else "") for f in stops))  # fmt: skip
    return [f for f in report.findings if f.severity != INFO]


def record_value(project: Project, entry: dict[str, Any]) -> tuple[Path, str, list[Finding]]:
    """Add `entry` to the ledger: its `key`, its `value` as text, `citekey`, `locator` and
    `quote`, and the `display`, `unit`, `row` and `column` it has; `abstract_only` where the
    stored copy is an abstract its name does not show. Which copy holds the quotation is found
    here and not taken from the caller, and is given back as the ledger has it, with its depth."""
    from manuscript_guard.gates.literature import check_literature_chain

    folder = project.path("literature")
    path = folder / LEDGER_FILE
    literature, report = load_literature(folder)
    if not report.ok:
        raise NotRecorded(report.render(project.root))
    if entry["key"] in literature.values:
        held = literature.values[entry["key"]].source.name
        raise NotRecorded(f"{entry['key']} is in {held} already; correct it there, or give "
                          "another key")  # fmt: skip
    files = _copies(folder / "sources", entry["citekey"])
    _hold_key(project, entry["citekey"])
    source = _holding(files, entry["quote"])
    source_file = source.relative_to(folder).as_posix()
    whole = {
        "display": entry["value"],
        **entry,
        "value": _number_or_words(entry["value"]),
        "depth": _depth(source, source_file, files, literature, entry.get("abstract_only")),
        "source_file": source_file,
    }
    words = isinstance(whole["value"], str) and whole["display"] != whole["value"]
    if words and not (parse_iso(whole["value"]) and readings(whole["display"])):
        # G7 holds the display alone to the quotation, and only a date's to its value.
        raise NotRecorded(
            f"{whole['value']!r} is not a number as --value takes one, 12.4, nor a date that "
            f"{whole['display']!r} states, so it is printed as it is: give the number or the "
            "date, or leave --display out")  # fmt: skip
    spec = {name: whole[name] for name in _ORDER if name in whole}
    _held_to(validate({"schema": "manuscript-guard/ledger/1", "entries": [spec]}, "ledger", path))
    try:
        display = derive_display(spec["key"], spec["value"], spec.get("display"), None)
    except DisplayError as exc:
        raise NotRecorded(str(exc)) from None
    value = Value(key=spec["key"], value=spec["value"], display=display, origin=LITERATURE,
                  source=path, unit=spec.get("unit"), quoted=True, detail=spec)  # fmt: skip
    said = _held_to(check_literature_chain(project, Literature({value.key: value}, folder, {})))
    if not _states(entry["quote"], entry["value"], spec):
        raise NotRecorded(
            f"the quotation does not state {entry['value']} itself. It may have only its "
            "rounding, a limit (<14), a longer number that holds it (14.3, 14 200), or the number "
            "after a dash that may be a minus. Give the value as the quotation has it")  # fmt: skip
    _append(path, "ledger", "entries", spec)
    copy = "the abstract alone" if spec["depth"] == ABSTRACT_ONLY else "the full text"
    return path, f"{source_file} ({copy})", said


def _states(quote: str, value: str, spec: dict[str, Any]) -> bool:
    """Whether the quotation states the value itself. G7 looks for its display there, and takes a
    number with a decimal after it or a minus before it, as it must for a ledger written by hand:
    "14" is in "14.3", in "-14" and in "<14", none of which states 14. What can be read two ways,
    a minus or a dash, one number or two, is refused."""
    dated = parse_iso(value) if isinstance(spec["value"], str) else None
    if dated is not None:
        return dated in (*readings(spec["display"]), *dates_in(normalise(quote)))
    forms = [value]
    if number_in(spec["display"]) == spec["value"]:
        forms.append(spec["display"])
    # An em dash is never a minus, and a minus sign after a word is never its hyphen.
    text = re.sub(r"(?<=[^\W\d_])\N{MINUS SIGN}", " -", quote.replace("\N{EM DASH}", "; "))
    text = normalise(text)
    cells = "row" in spec or "column" in spec
    return any(_stands_alone(text, found.start(), found.end(), cells)
               for form in forms for printed in _printed_forms(normalise(form))
               for found in re.finditer(_with_zeros(printed), text, re.IGNORECASE))  # fmt: skip


def _with_zeros(form: str) -> str:
    """The pattern of a number with the zeros a source may end it with: 14.3 is "14.30"."""
    if not re.fullmatch(r"[-+]?[0-9][0-9, ]*(\.[0-9]+)?", form):
        return re.escape(form)
    return re.escape(form) + ("0*" if "." in form else r"(?:\.0+)?")


def _stands_alone(text: str, start: int, end: int, cells: bool) -> bool:
    """Whether `text[start:end]` is a whole number with its own sign, and no limit. The `cells` of
    a table's row stand a space apart, so there "14 200" is two numbers and " - " an empty cell."""
    stated, before, after = text[start:end], text[:start], text[end:]
    if "." in stated and after[:1] == ",":
        after = ""  # no mark of its own: "(2.1,3.2)" is an interval
    if stated[-1:].isdigit() and (
            _GOES_ON_AFTER.match(after)
            or not cells and re.fullmatch(r"-?[0-9]{1,3}", stated)
            and re.match(r" [0-9]{3}(?![0-9])", after)):  # fmt: skip
        return False
    if stated[:1] == "-":
        return bool(_MINUS.search(before + "-")) and not _GOES_ON_BEFORE.search(before)
    if not (stated[:1].isdigit() or stated[:1] == "."):
        return True
    return not (
        _GOES_ON_BEFORE.search(before) or _MINUS.search(before)
        or not cells and (
            _SPACED_DASH.search(before)
            or re.match(r"[0-9]{3}(?![0-9])", stated)
            and re.search(rf"(?<![0-9])(?<!{_MARK})[0-9]{{1,3}} $", before)))  # fmt: skip


def _hold_key(project: Project, citekey: str) -> None:
    """Refuse the name a copy is filed under, `smith_2020`, where it is the copy of a work the
    paper knows by a key no file can be named by, `smith:2020`."""
    from manuscript_guard.gates.citations import bib_keys
    from manuscript_guard.gates.gathered import cited_keys

    known = {*bib_keys(project), *cited_keys(project)}
    if citekey in known:
        return
    for key in sorted(known):
        if filed_name(key, ".txt") == filed_name(citekey, ".txt"):
            raise NotRecorded(f"the copy filed as {citekey} is @{key}'s: give that key")


def _depth(source: Path, source_file: str, files: list[Path], literature: Literature,
           abstract_only: object) -> str:  # fmt: skip
    """Whether a copy is the abstract alone: by its name, as the caller says, or as the ledger
    says of it already."""
    apart = [one.name for one in files if is_abstract(one)]
    if abstract_only and apart and not is_abstract(source):
        raise NotRecorded(f"the quotation is in {source.name}, and the work's abstract is "
                          f"stored apart, in {apart[0]}")  # fmt: skip
    held = {(value.detail or {}).get("depth") for value in literature.values.values()
            if (value.detail or {}).get("source_file") == source_file}  # fmt: skip
    short = abstract_only or is_abstract(source) or ABSTRACT_ONLY in held
    return ABSTRACT_ONLY if short else FULL_TEXT


def _number_or_words(text: str) -> int | float | str:
    number = _NUMBER.fullmatch(text)
    if number is None:
        return text
    return float(text) if number[1] else int(text)


def _copies(sources: Path, citekey: str) -> list[Path]:
    """The stored copies of a work, the full text before the abstract. By the names the folder
    has: where a disk does not tell `Smith` from `smith`, a key spelled so opens the file, and
    would be written as no work's."""
    names = {one.name for one in sources.iterdir()} if sources.is_dir() else set()
    files = [one for one in stored_files(sources, citekey)
             if one.name in names and not citekey.endswith(".abstract")]  # fmt: skip
    if not files:
        raise NotRecorded(
            f"no copy of @{citekey} is stored under {sources.parent.name}/{sources.name}/; "
            "`manuscript-guard sync-sources` copies it from Zotero, and a value a person read "
            "in a source nobody can store goes in attested.yaml, under their name")  # fmt: skip
    return files


def _holding(files: list[Path], quote: str) -> Path:
    """The copy that holds the quotation; the first where none does, for the gate to say what
    stands in the way."""
    for path in files:
        try:
            if quote_found(path, quote, read_unfolded(path)):
                return path
        except UnreadableSource:
            continue
    return files[0]


def record_passage(project: Project, spec: dict[str, Any]) -> tuple[Path, str, list[Finding]]:
    """Add a passage: the citing `sentence`, the work's `citekey`, the `passage` and its
    `locator`. The sentence is written as the manuscript has it, and the copies the passage was
    looked for in are given back."""
    from manuscript_guard.checking.produce import cited_sentences
    from manuscript_guard.gates.passages import _findings, citing_documents
    from manuscript_guard.literature.away import away

    folder = project.path("literature")
    path = folder / PASSAGES_FILE
    before, report = read_passages(folder)
    if not report.ok:
        raise NotRecorded(report.render(project.root))
    sentences = cited_sentences(citing_documents(project))
    wanted, key = statement_words(spec["sentence"]), spec["citekey"]
    same = [one for one in sentences if statement_words(one.text) == wanted]
    citing = next((one for one in same if key in one.keys), None)
    if citing is None:
        why = (f"the sentence does not cite @{key}; it cites "
               + ", ".join(f"@{one}" for one in same[0].keys) if same
               else "no sentence of the manuscript that cites a work reads so; copy it as "
               "`manuscript-guard passages --json` gives it")  # fmt: skip
        raise NotRecorded(why)
    for held in before:
        if (held.citekey, statement_words(held.sentence), " ".join(held.passage.split())) == (
                key, wanted, " ".join(spec["passage"].split())):  # fmt: skip
            raise NotRecorded(f"{held.named} is recorded already")
    entry = {**spec, "sentence": " ".join(citing.text.split())}
    _held_to(validate({"schema": "manuscript-guard/passages/1", "passages": [entry]},
                      "passages", path))  # fmt: skip
    passage = Passage(number=len(before) + 1, sentence=entry["sentence"], citekey=key,
                      passage=entry["passage"], locator=entry["locator"])  # fmt: skip
    found = survey(folder / "sources", sentences, (passage,), away(project).keys)
    said = _held_to(Report(tuple(_findings(found.passages[0], path))))
    _append(path, "passages", "passages", entry)
    return path, ", ".join(f"sources/{one}" for one in found.passages[0].looked_in), said


def _append(path: Path, schema: str, name: str, spec: dict[str, Any]) -> None:
    """Put `spec` at the end of the list `name`, the file's text before it kept as it was."""
    held = path.read_bytes().decode("utf-8") if path.exists() else (
        f"schema: manuscript-guard/{schema}/1\n\n{name}:\n")  # fmt: skip
    before = ((read_structured(path) or {}).get(name) or []) if path.exists() else []
    if not before:
        held = _EMPTY.sub(rf"{name}:", held)
    newline = "\r\n" if "\r\n" in held else "\n"
    dumped = yaml.safe_dump([spec], sort_keys=False, allow_unicode=True, width=88)
    # The list indented or not, whichever reads back as the entries before and this one
    # (`harvest.config.append_entry`).
    for indent in ("  ", ""):
        block = "".join(f"{indent}{line}{newline}" for line in dumped.splitlines())
        text = held + ("" if held.endswith("\n") else newline) + block
        if _reads_as(text, name, [*before, spec]):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(text.encode("utf-8"))
            return
    raise NotRecorded(
        f"{path.name} does not end in its list of {name}, so an entry added at its end would not "
        "read as one of them; add it there by hand")  # fmt: skip


def _reads_as(text: str, name: str, entries: list[dict[str, Any]]) -> bool:
    try:
        reread = _plain(yaml.safe_load(text))
    except yaml.YAMLError:
        return False
    return isinstance(reread, dict) and reread.get(name) == entries
