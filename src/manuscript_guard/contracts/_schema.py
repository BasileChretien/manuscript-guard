"""Schema loading and validation, shared by every contract.

Validation errors are turned into findings rather than exceptions so that a project with
three malformed files reports all three, instead of stopping at the first.
"""

from __future__ import annotations

import codecs
import copy
import json
import threading
from collections import OrderedDict
from datetime import date, datetime
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

import yaml

from manuscript_guard import _lazy
from manuscript_guard.findings import Finding, Report
from manuscript_guard.said import say

if TYPE_CHECKING:
    from jsonschema import Draft202012Validator
else:
    # jsonschema is a sixth of what starting the command line would import, and `--version`,
    # `--help` and the small commands validate nothing. It is imported at its first call.
    _lazy.bind(globals(), {"jsonschema": ("Draft202012Validator",)})

SCHEMA_DIR = Path(__file__).parent / "schemas"


class ContractError(Exception):
    """A contract file could not be used at all: missing, unreadable, unparseable, or of a
    shape that leaves the project nowhere to look. The message is written for the author."""


class Unreadable(ContractError):
    """A file whose text could not be had: it is not UTF-8, or the system would not open it.

    Said as `path: reason`, like every other `ContractError`. The path, and the line where
    one byte is at fault, are kept apart from the sentence for a caller that holds a report:
    `check` places one finding at the file, where each gate that read it raised.
    """

    def __init__(self, path: Path, reason: str, line: int | None = None) -> None:
        super().__init__(f"{path}: {reason}")
        self.path = path
        self.reason = reason
        self.line = line


@cache
def load_schema(name: str) -> dict:
    path = SCHEMA_DIR / f"{name}.schema.json"
    if not path.exists():
        raise ContractError(f"no such schema: {name}")
    return json.loads(path.read_text(encoding="utf-8"))


def _plain(node: Any) -> Any:
    """Turn YAML's native dates back into ISO strings.

    PyYAML helpfully parses `2026-08-03` into a `datetime.date`, which then fails a schema
    that asks for a string with `format: date`. Requiring authors to quote every date would
    be a trap that catches everyone once; normalising here costs nothing and keeps the
    schemas honest about what they describe.
    """
    if isinstance(node, dict):
        return {key: _plain(value) for key, value in node.items()}
    if isinstance(node, list):
        return [_plain(value) for value in node]
    if isinstance(node, (date, datetime)):
        return node.isoformat()
    return node


# Longest first: the UTF-32 little-endian mark begins with the UTF-16 one.
_OTHER_ENCODINGS = (
    (codecs.BOM_UTF32_LE, "UTF-32"),
    (codecs.BOM_UTF32_BE, "UTF-32"),
    (codecs.BOM_UTF16_LE, "UTF-16"),
    (codecs.BOM_UTF16_BE, "UTF-16"),
)


def _not_utf8(data: bytes, error: UnicodeDecodeError) -> tuple[str, int | None]:
    """What is wrong with a file that did not decode, and the line an author would look on.

    A byte-order mark names the encoding outright: Windows PowerShell 5 writes UTF-16 for
    `>`, and Notepad for "Unicode". Without one the usual cause is a code page and an
    accented name, and the line it is on is what an editor can be asked for.
    """
    named = next((name for mark, name in _OTHER_ENCODINGS if data.startswith(mark)), None)
    if named:
        what, line = f"the file is {named}", None
    else:
        # Lines as the text below is given them: ended by LF, by CR, or by the two together.
        before = data[: error.start]
        line = before.count(b"\n") + before.count(b"\r") - before.count(b"\r\n") + 1
        what = f"the byte 0x{data[error.start]:02x} on line {line} is not UTF-8"
    return f"cannot read as UTF-8: {what}. Save the file as UTF-8.", line


def read_text(path: Path) -> str:
    """The text of one of the project's files, as `Path.read_text(encoding="utf-8")` gives it.

    Whatever stops the file being read is raised as `Unreadable`, in a sentence that names
    the file. It is a `ContractError`, the one error `check` prints and exits 2 on, and the
    one the hooks pass on: a file that was not UTF-8, or that the system would not open,
    once ended in a traceback, which a hook takes for a fault of the tool and meets with
    silence.

    The gates and the commands that read the manuscript's text come through here as well
    as the structured files, so a source saved in a code page is refused in the same
    sentence by `explain`, `render` and the build, and by each gate. Three readers go round
    it: the review panel's prompt decodes the files itself (`panel/prompt.py`) and says
    less, `review` reads only their bytes for the digest, and the note after an edit
    replaces what it cannot decode.
    """
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise Unreadable(path, f"cannot read: {exc.strerror or exc}") from exc
    # Line endings as `Path.read_text` folds them. What was parsed before is what is
    # parsed now, and every position a gate reports is an offset into this text.
    return decoded(path, data).replace("\r\n", "\n").replace("\r", "\n")


def decoded(path: Path, data: bytes) -> str:
    """What the file at `path` says, whose bytes are `data`, with its line endings as they are."""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise Unreadable(path, *_not_utf8(data, exc)) from exc


#: The documents parsed so far, each under the text it was parsed from and whether that text
#: was read as JSON, the last one asked for last. One `check` of the example read 49 files 142
#: times, the journal's profile 31 times, and parsing them again was a quarter of its run.
#: Kept under the text and not under the file: a file is read from the disk at every call, so
#: one rewritten is parsed as it now is, whatever its size and its time say, and nothing has
#: to be forgotten when a command, a test or the browser's page writes one. A text that does
#: not parse is not kept, since the sentence that refuses it names its file.
_PARSED: OrderedDict[tuple[bool, str], Any] = OrderedDict()
#: How many documents are kept. A project's settings, records and review files are a few
#: hundred; past that the one asked for longest ago goes.
KEPT = 512
#: In characters: a text longer than this is parsed at each reading, as before. What is kept
#: is the text and its document, and a results file of a large study is both many megabytes.
#: The limit is on each text and not on all of them: at the most, `KEPT` texts of this length
#: are held, with their documents.
LARGEST = 1 << 20
#: The hooks' server and the panel read from more than one thread.
_PARSED_LOCK = threading.Lock()
_NOT_KEPT = object()
#: What a document holds that no caller can change, so that one copy serves every reader.
_FIXED = (str, int, float, bool, type(None))


#: The most values the aliases of a file may repeat. Each is made anew at every place that names
#: it, and ten of ten of ten of them, in a file of a few lines, were hours of reading.
REPEATED = 100_000


class _Loader(yaml.SafeLoader):
    """YAML as `yaml.safe_load` reads it, and refused before anything is made of it where its
    aliases (`*name`) stand for more than `REPEATED` values."""

    def get_single_node(self) -> yaml.Node | None:
        node = super().get_single_node()
        written: dict[int, int] = {}
        if node is not None and _values(node, written) - len(written) > REPEATED:
            raise yaml.YAMLError(
                f"its aliases (`*name`) repeat more than {REPEATED:,} values; write out what "
                "each one stands for, or take away those that repeat others"
            )
        return node


def _values(node: yaml.Node, written: dict[int, int]) -> int:
    """How many values `node` is with each of its aliases written out. `written` holds the
    answer for each node by its `id`; one that holds itself is refused later, as it is copied."""
    known = written.get(id(node))
    if known is not None:
        return known
    written[id(node)] = values = 1
    if isinstance(node, yaml.SequenceNode):
        values += sum(_values(one, written) for one in node.value)
    elif isinstance(node, yaml.MappingNode):
        values += sum(_values(one, written) for pair in node.value for one in pair)
    written[id(node)] = values
    return values


def _own(node: Any) -> Any:
    """A copy of a parsed document that is its caller's to change. Callers fill in defaults
    and take keys out of what they are given, and the next reader must not see that."""
    if isinstance(node, _FIXED):
        return node
    if type(node) is dict:
        return {key: _own(value) for key, value in node.items()}
    if type(node) is list:
        return [_own(value) for value in node]
    # A `!!set`, a `!!binary` or a key that is a tuple: rare, and copied whatever it is.
    return copy.deepcopy(node)


def _kept(as_json: bool, text: str) -> Any:
    """The caller's own copy of the document this text was parsed to, or `_NOT_KEPT`."""
    if len(text) > LARGEST:
        return _NOT_KEPT
    with _PARSED_LOCK:
        document = _PARSED.get((as_json, text), _NOT_KEPT)
        if document is not _NOT_KEPT:
            _PARSED.move_to_end((as_json, text))
    if document is _NOT_KEPT:
        return _NOT_KEPT
    try:
        return _own(document)
    except RecursionError:
        # Kept from a shallower call than this one: parsed again, as a text never kept is.
        return _NOT_KEPT


def _keep(as_json: bool, text: str, document: Any) -> Any:
    """Keep the document this text was parsed to, and give the caller its own copy."""
    if len(text) > LARGEST:
        return document
    try:
        own = _own(document)
    except RecursionError:
        # Lists in one another about as deep as Python calls, which `json` reads and the
        # copy, made a level at a time, does not: not kept, and the caller's as it is.
        return document
    with _PARSED_LOCK:
        _PARSED[(as_json, text)] = document
        _PARSED.move_to_end((as_json, text))
        while len(_PARSED) > KEPT:
            _PARSED.popitem(last=False)
    return own


def forget_parsed() -> None:
    """Drop every document kept. Nothing needs it for a right answer; a test that counts
    the parser's calls starts from none."""
    with _PARSED_LOCK:
        _PARSED.clear()


def read_structured(path: Path) -> Any:
    """Read a .json, .yaml or .yml file. Returns None when the file does not exist.

    Whatever stops the file being read is raised as `ContractError`, in a sentence that names
    the file; see `read_text`.

    The file is read from the disk at every call, and its text parsed once: see `_PARSED`.
    """
    return structured(path, read_text(path)) if path.exists() else None


def structured(path: Path, text: str) -> Any:
    """What `text` says, read as `read_structured` reads the file at `path`: the text that file
    holds, or one that is to be written there."""
    as_json = path.suffix.lower() == ".json"
    kept = _kept(as_json, text)
    if kept is not _NOT_KEPT:
        return kept
    try:
        if as_json:
            # Without the mark of UTF-8 in front, which Notepad's "UTF-8 with BOM" writes
            # and YAML's parser has always passed over: `json` refused it, "Unexpected UTF-8
            # BOM", and `check` stopped on a fragment it could read.
            document = json.loads(text.removeprefix("\N{ZERO WIDTH NO-BREAK SPACE}"))
        else:
            document = _plain(yaml.load(text, _Loader))
        return _keep(as_json, text, document)
    except Exception as exc:  # noqa: BLE001 - whatever the parser raises is about this file
        # Not only the parsers' own two errors. `verified_on: 2026-09-31` is a date to YAML
        # until the date is made, and that fails with a plain `ValueError`; a list that holds
        # itself ends in `RecursionError`. Each was a traceback, and silence from the hooks.
        raise ContractError(f"{path}: cannot parse: {exc}") from exc


def validate(
    document: Any, schema_name: str, path: Path, gate: str = "G0", code: str = "schema-violation"
) -> Report:
    """Validate a parsed document, returning one finding per schema violation.

    `code` exists so a contract that is merely unfinished can be told apart from one that is
    malformed. A freshly scaffolded authors.yaml is a to-do list, and failing a build over it
    on day one teaches the author to stop running the check.
    """
    validator = Draft202012Validator(load_schema(schema_name))
    errors = sorted(validator.iter_errors(document), key=lambda e: list(e.absolute_path))
    # An empty string is refused by a field's `minLength` and again by its `pattern`, `\S`
    # most often: two findings of one fact, as each empty `attested_by` was (HTA B2). The
    # pattern's is dropped where the length's stands at the same place.
    empty = {tuple(error.absolute_path) for error in errors
             if error.validator == "minLength" and error.instance == ""}  # fmt: skip
    errors = [error for error in errors
              if not (error.validator == "pattern" and tuple(error.absolute_path) in empty)]
    findings = []
    for error in errors:
        where = "/".join(str(p) for p in error.absolute_path) or say("(root)")
        findings.append(
            Finding(
                gate=gate,
                code=code,
                message=say("{where}: {said}", where=where, said=error.message),
                path=path,
                hint=say("see the {schema} schema", schema=schema_name),
            )
        )
    return Report(tuple(findings), {f"{schema_name}_files": 1})


def refused_items(document: Any, schema_name: str, field: str = "entries") -> set[int] | None:
    """The places in `document[field]` of the items the schema refuses, where nothing else of
    the document is refused; None where something outside those items is, and the document
    is not of its kind at all. What `validate` reports, said as which items to leave out: one
    entry of a ledger refused left every key of the file unknown (HTA B1)."""
    validator = Draft202012Validator(load_schema(schema_name))
    refused: set[int] = set()
    for error in validator.iter_errors(document):
        path = list(error.absolute_path)
        if len(path) < 2 or path[0] != field or not isinstance(path[1], int):
            return None
        refused.add(path[1])
    return refused
