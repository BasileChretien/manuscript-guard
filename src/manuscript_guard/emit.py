"""Writing a results fragment from Python.

The only supported way for an analysis to publish a number. Hand-editing a fragment
defeats the entire toolkit, so this writes the provenance block for you and there is no
API that omits it.

    from manuscript_guard.emit import Emitter

    em = Emitter(__file__, inputs=["data/raw/reports.csv"])
    em.value("cohort.n_total", 12043)
    em.value("ror.main", 3.4211, digits=2)
    em.value("model.aic", 918.2, digits=1, quoted=False)   # intermediate, not for prose
    em.write()
"""

from __future__ import annotations

import ast
import contextlib
import contextvars
import copy
import hashlib
import importlib.metadata
import inspect
import json
import numbers
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from manuscript_guard import __version__
from manuscript_guard.contracts.project import find_root
from manuscript_guard.contracts.values import (
    DisplayError,
    MissingValueError,
    check_string_value,
    derive_display,
    missing_problem,
    missing_refusal,
    spelled_missing,
)
from manuscript_guard.datasets import NAME as DATASET_NAME
from manuscript_guard.datasets import dataset_digest, declare, pin_of, slug
from manuscript_guard.digest_cache import SMALLEST, DigestCache
from manuscript_guard.paths import lockfiles
from manuscript_guard.tables import (
    CAPTION_COLUMN,
    CAPTION_ROW,
    HEADER_ROW,
    TABLE_SECTION,
    problems_in,
)

SCHEMA = "manuscript-guard/results/1"

# A cell that is a number written as text. This is the shape that used to slip through:
# str() accepted it, nothing compared it to anything, and a hand-typed table number was
# indistinguishable from a computed one.
_NUMERIC_TEXT = re.compile(r"^\s*[-+−]?[\d,  ]*\d(?:[.,]\d+)?\s*%?\s*$")

# Numbers inside a composite cell such as "3.84 (2.10 to 7.02)". Each must be traceable.
_NUMBER_IN_TEXT = re.compile(r"\d[\d,  ]*(?:\.\d+)?")

__all__ = [
    "DIGEST_SUFFIX",
    "TABLE_SECTION",
    "Composed",
    "DisplayError",
    "Emitter",
    "digests_once",
    "input_digest",
    "input_digest_matches",
    "read_digest",
    "sha256_of",
    "source_digest",
    "source_digest_matches",
    "write_digest",
]


@dataclass(frozen=True)
class Composed:
    """A cell built from several numbers, formatted by the emitter rather than the script.

    `"77 (12.3)"` and `f"{n} ({pct:.1f})"` are the same string by the time `table()` sees
    them, so no check can tell a computed cell from a typed one. The difference has to be
    made at the API: hand over the numbers and a template, and the emitter does the
    formatting — which is the same reason `display` is resolved at emit time rather than
    read time. Build one with `Emitter.cell()`.
    """

    template: str
    parts: tuple[tuple[object, int | None, str | None], ...]

    def render(self, where: str) -> tuple[str, list[str]]:
        shown = [_emitted_display(where, value, display, digits)
                 for value, digits, display in self.parts]  # fmt: skip
        return self.template.format(*shown), shown


def _emitted_display(key: str, value: object, display: str | None, digits: int | None) -> str:
    """`derive_display`, with the emitters' own refusal first: a missing value whose display
    spells a missing value (`spelled_missing`), which files written before are not held to."""
    problem = spelled_missing(value, display)
    if problem is not None:
        raise missing_refusal(key, problem)
    return derive_display(key, value, display, digits)


@dataclass(frozen=True)
class _Verbatim:
    """Text the emitter itself assembled from structured data, not prose from the script.

    The one thing a cell can be that is neither a number nor typed text. `code_list()`
    builds these by joining a list of codes it was handed, so the cell is emitter output.

    Underscored, because the previous version said "a script cannot make one, which is what
    stops it becoming a way to type anything into a table" and that was simply false: it was
    an ordinary importable dataclass, and `Verbatim("mortality 4281003.55%")` put arbitrary
    fabricated prose into a table that `check` then passed. The name is not the fix — the
    fix is that a verbatim cell now records itself as `{}` filled with its own text, so the
    gate rebuilds it and judges that text like any other. The underscore only stops it
    looking like API.
    """

    text: str


#: A level of an interval, as `ci_level` takes it: a percentage.
_LEVEL = re.compile(r"\d{1,2}(?:\.\d+)?%")
#: What a dispersion can be: a standard deviation or a standard error.
SPREADS = ("sd", "se")


def _level_slug(level: str) -> str:
    """The key fragment naming a second interval: "90%" -> "90", "95% CrI" -> "95cri".

    Derived rather than asked for, so two analyses that quote a 90% CI produce the same key
    and a reader of the manuscript source can tell which interval a binding is without
    opening the results file. Anything that is not a letter or a digit is dropped, because
    the fragment goes into a key that also becomes a Word bookmark name.
    """
    slug = re.sub(r"[^0-9A-Za-z]", "", level).lower()
    if not slug:
        raise DisplayError(
            f"level {level!r} has no letters or digits to name a key with; use something "
            f'like "90%" or "95% CrI"'
        )
    return slug


def _part(part: object) -> tuple[object, int | None, str | None]:
    """Normalise one `cell()` argument: a number, `(number, digits)` or `(number, display)`."""
    if not isinstance(part, tuple):
        return (part, None, None)
    if len(part) != 2:
        raise DisplayError(
            f"{part!r}: a cell part is a number, a (number, digits) pair, or a "
            f"(number, display) pair"
        )
    value, second = part
    if isinstance(second, str):
        return (value, None, second)
    return (value, second, None)


def _cell(
    key: str,
    row: int,
    column: int,
    cell: object,
    digits: int | dict | None,
    computed: set[str],
    composed: set[tuple[str, int, int]],
    literals: dict[tuple[str, int, int], str],
    parts_by_cell: dict[tuple[str, int, int], list[str]],
    verbatim: set[tuple[str, int, int]],
) -> str:
    """Format one table cell, refusing a number that was typed rather than computed."""
    if row == CAPTION_ROW:
        where = f"caption of table {key!r}"
    elif row == HEADER_ROW:
        where = f"table {key!r} column {column} header"
    else:
        where = f"table {key!r} row {row} column {column}"

    if isinstance(cell, Composed):
        text, parts = cell.render(where)
        computed.update(parts)
        composed.add((key, row, column))
        literals[(key, row, column)] = cell.template
        parts_by_cell[(key, row, column)] = list(parts)
        return text
    if isinstance(cell, _Verbatim):
        composed.add((key, row, column))
        literals[(key, row, column)] = ""
        parts_by_cell[(key, row, column)] = []
        verbatim.add((key, row, column))
        return cell.text
    if isinstance(cell, bool):
        return str(cell)
    if isinstance(cell, (int, float)):
        wanted = digits.get(column) if isinstance(digits, dict) else digits
        try:
            shown = derive_display(where, cell, None, wanted)
        except MissingValueError:
            raise
        except DisplayError as exc:
            raise DisplayError(
                f"{exc}. Pass `digits=` to table() — an int for every column, or a "
                f"{{column: digits}} mapping"
            ) from exc
        computed.add(shown)
        # Recorded like a composed cell, because that is what it is: a number the emitter
        # formatted. Only the emitter knew that, so a fragment's plain numeric cells were
        # indistinguishable from typed ones the moment the check moved off the emitter —
        # and the alternative, letting the gate accept any cell that is a single number,
        # would wave through a 9999 typed straight into the file.
        composed.add((key, row, column))
        literals[(key, row, column)] = "{}"
        parts_by_cell[(key, row, column)] = [shown]
        return shown
    if isinstance(cell, str):
        if _NUMERIC_TEXT.match(cell) and any(ch.isdigit() for ch in cell):
            raise DisplayError(
                f"{where}: {cell!r} is a number written as text. Pass the number itself so "
                f"it is formatted here and traceable to this analysis; a numeric string is "
                f"typed by hand and compared to nothing"
            )
        return cell
    raise DisplayError(f"{where}: cells must be numbers or text, not {type(cell).__name__}")


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


# Suffixes whose bytes are a text encoding of the content, so a line ending is formatting
# rather than substance. Deliberately narrow: only what an analysis script can be written in.
_SOURCE_SUFFIXES = frozenset({".py", ".r", ".rmd", ".qmd", ".jl", ".do", ".sas", ".sh"})

# The same property, for the data an analysis READS.
#
# Without this, the digest chain did not survive a git checkout. A project whose analysis
# writes CSVs on Windows records CRLF digests; `.gitattributes` normalises the blob to LF; a
# fresh clone therefore mismatches every declared input, on every platform. Measured on the
# project this came from: 0 failing in the author's working copy, 35 failing in a clone of the
# same commit. The `.gitattributes` had been added to PREVENT that, and made it certain — it
# normalised what git stores while the digests went on being taken over what sits on disk.
#
# Extensions rather than content sniffing, because a rule you can read off a filename is one
# an author can predict; a heuristic that sometimes normalises is worse than one that never
# does. Everything absent from this set is hashed byte for byte, which is the right default
# and covers every format where a `\r` is content: .xlsx, .zip, .pdf, images, and anything
# the toolkit has not been told about.
#
# `.sql` and `.txt` were listed here and have been removed. Normalising rewrites every CR in
# the byte stream, not only the ones that end lines, so for a format that can carry a CR
# INSIDE a value the two are not distinguishable. Verified collisions: a .sql file inserting
# 'x\ry' against one inserting 'x\ny' hash the same, and .txt is the catch-all for
# fixed-width records and arbitrary dumps, which is where the assumption is least defensible.
# The same argument would remove .csv - a quoted free-text field can contain a bare CR - and
# .csv stays, because it is the format the whole problem is about and excluding it would
# leave the gate broken for the ordinary case. That asymmetry is a judgement, not a
# derivation, and it is recorded here rather than hidden.
_DATA_SUFFIXES = frozenset(
    {".csv", ".tsv", ".psv", ".json", ".jsonl", ".yaml", ".yml", ".toml",
     ".md", ".bib", ".xml"}
)

_TEXT_SUFFIXES = _SOURCE_SUFFIXES | _DATA_SUFFIXES


# A UTF-16 byte stream is not safe to normalise: 0x0D and 0x0A occur as the low or high byte
# of ordinary characters, so rewriting them corrupts text rather than reformatting it.
# Verified: "㐍" (U+340D) and "㐊" (U+340A) written as UTF-16LE .csv normalise to the same
# bytes. Excel's "Unicode Text" export and many Japanese-Windows CSV exports are UTF-16, so
# this is in the path of the projects this toolkit is for. A BOM settles it cheaply; a UTF-16
# file without one is taken for 8-bit text and normalised (DESIGN.md, Known gaps).
_UTF16_BOMS = (b"\xff\xfe", b"\xfe\xff")


def _is_utf16(data: bytes) -> bool:
    return data[:2] in _UTF16_BOMS


def _as_lf(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _spellings(path: Path, suffixes: frozenset[str]) -> Iterator[str]:
    """The digests this file's current content may have been recorded as, the first being
    the one `_digest_of` gives: its bytes' own where its line endings are content, read in
    blocks and never whole; otherwise its content with LF, then its bytes, then its content
    with CRLF and with CR. A generator, so that `_matches` stops at the first that matches.

    A file whose suffix says its line endings are formatting is read whole, once, since its
    endings are rewritten in memory; a UTF-16 one is hashed as its bytes (`_is_utf16`).
    """
    if path.suffix.lower() not in suffixes:
        yield sha256_of(path)
        return
    data = path.read_bytes()
    if _is_utf16(data):
        yield _sha256(data)
        return
    as_lf = _as_lf(data)
    yield _sha256(as_lf)
    yield _sha256(data)
    del data
    yield _sha256(as_lf.replace(b"\n", b"\r\n"))
    yield _sha256(as_lf.replace(b"\n", b"\r"))


@dataclass
class _Run:
    """The digests one run has taken (`digests_once`), by file, every spelling of each in
    `_spellings`' order; and those kept between runs, where the run may answer from them."""

    taken: dict[tuple, tuple[str, ...]] = field(default_factory=dict)
    kept: DigestCache | None = None
    #: How many blocks are open inside the one that began it.
    inside: int = 0


#: The run being made, None outside one.
_RUN: contextvars.ContextVar[_Run | None] = (
    contextvars.ContextVar("manuscript_guard_run_digests", default=None))  # fmt: skip


@contextlib.contextmanager
def digests_once() -> Iterator[None]:
    """Take each file's digests at most once until the block ends: one run of the gates.

    `check` asked each declared input for its digest once for each fragment that declared
    it, and read a binary one twice each time, its bytes and then its digest: a study
    declaring seven gigabytes of a pharmacovigilance extract, several files in two
    fragments, waited over two minutes. Inside the block a file is read once, and every
    spelling of its digest is taken from that reading (`_taken`). What it learnt ends with
    the block, and the next run reads every file again, large inputs aside where the run asks
    to answer from the digests kept between runs (`keep_digests`). A block inside another is
    part of it, but for one inside a run that answers from those digests, which reads the files
    itself: nobody asked it to.

    A file is known again by its path, its size and the time it was last written, so that one
    rewritten during the run is read again.
    """
    outer = _RUN.get()
    if outer is not None and outer.kept is None:
        outer.inside += 1
        try:
            yield
        finally:
            outer.inside -= 1
        return
    run = _Run()
    token = _RUN.set(run)
    try:
        yield
        if run.kept is not None:
            run.kept.save()
    finally:
        _RUN.reset(token)


def keep_digests(build: Path) -> None:
    """Let this run answer, for a large input, from the digests kept under the project's
    build folder, and keep there those it takes (`digest_cache`). Nothing outside a run, nor
    in a block inside another, whose run is not its own."""
    run = _RUN.get()
    if run is not None and run.kept is None and not run.inside:
        run.kept = DigestCache.at(build)


def _taken(path: Path, suffixes: frozenset[str]) -> tuple[str, ...] | None:
    """Every spelling of this file's digest, from one reading of it in this run; None outside
    a run. A file whose line endings are content has one, its bytes' own, and so has a text
    file in UTF-16 with a byte-order mark; any other text file has four, all taken from the
    bytes read once (`_spellings`). Taken whole, they answer every record compared with the
    file later in the run, a stale one or one in another spelling, without reading it again:
    the three a text file's first record does not need cost two more full-size copies of its
    bytes, with CRLF and with CR, and three more hashes, and no reading."""
    run = _RUN.get()
    if run is None:
        return None
    stat = path.stat()
    # Where the run answers from the cache, a file read as an input apart from the same one
    # read as a script, whose digest says what the code is and is never answered from it
    # (round 1 of #882). Otherwise the one reading is both's.
    as_input = run.kept is not None and suffixes is _TEXT_SUFFIXES
    key = (os.path.normcase(os.path.abspath(path)), path.suffix.lower() in suffixes, as_input,
           stat.st_size, stat.st_mtime_ns)  # fmt: skip
    if key not in run.taken:
        kept = run.kept if as_input and stat.st_size >= SMALLEST else None
        run.taken[key] = _kept_or_read(path, suffixes, stat, kept)
    return run.taken[key]


def _kept_or_read(
    path: Path, suffixes: frozenset[str], stat: os.stat_result, kept: DigestCache | None
) -> tuple[str, ...]:
    if kept is None:
        return tuple(_spellings(path, suffixes))
    known = kept.known(path, stat)
    if known is None:
        began = time.time_ns()
        known = tuple(_spellings(path, suffixes))
        kept.keep(path, stat, began, known)
    return known


def _digest_of(path: Path, suffixes: frozenset[str]) -> str:
    taken = _taken(path, suffixes)
    return taken[0] if taken is not None else next(_spellings(path, suffixes))


def _matches(path: Path, recorded: str, suffixes: frozenset[str]) -> bool:
    """Whether `recorded` is a digest of this file's current content, however spelt.

    The file's ACTUAL bytes are tried, then each canonical spelling — LF, CRLF, CR. Trying
    only the canonical three was a regression: a file with mixed endings, which is what
    you get from appending CRLF rows to an LF header or from a partially normalised
    repository, matches none of them, so an untouched input that had been passing began to
    fail. The commit that introduced this claimed to be non-breaking and was not, for exactly
    that class. Including the raw bytes restores the old behaviour as a floor: nothing that
    passed before can fail now.

    A file whose CONTENT changed matches none of the candidates, so this admits several ways
    of writing one file rather than a second file. Inside `digests_once` the file is read
    once however many records are compared with it.
    """
    taken = _taken(path, suffixes)
    if taken is not None:
        return recorded in taken
    return any(recorded == digest for digest in _spellings(path, suffixes))


def _belongs(key: str, of: str | None, over: str | None, family: str | None) -> dict:
    """What a statistic says it belongs to, checked: the fields `value()` writes for it."""
    if of == key or over == key:
        raise ValueError(f"{key!r} declares itself as what it belongs to")
    if over is not None and of is None:
        raise ValueError(
            f"{key!r}: a share names its numerator with `of` beside its denominator `over`"
        )
    if family is not None and (of is None or over is not None):
        raise ValueError(
            f"{key!r}: a family is of p values, each naming its estimate with `of` and no `over`"
        )
    fields = {"of": of, "over": over, "family": family}
    return {name: named for name, named in fields.items() if named is not None}


def _of_variable(key: str, variable: object, skewed_ok: object) -> dict:
    """The variable a value is of and the reason its skew is let stand, checked: the fields
    `value()` writes for them. The reason is a sentence, and stands down the skew of a mean
    that names its variable, so it comes with one."""
    fields: dict = {}
    if variable is not None:
        if not isinstance(variable, str) or not variable.strip():
            raise ValueError(f"{key!r}: variable names an entry of the data dictionary")
        fields["variable"] = variable
    if skewed_ok is not None:
        if not isinstance(skewed_ok, str) or not skewed_ok.strip():
            raise ValueError(f"{key!r}: skewed_ok is a sentence giving the reason")
        if variable is None:
            raise ValueError(
                f"{key!r}: skewed_ok is said of a mean that names its variable with `variable`"
            )
        fields["skewed_ok"] = skewed_ok
    return fields


def input_digest(path: Path) -> str:
    """The digest of a file an analysis READ, ignoring line endings where they are formatting.

    Distinct from `sha256_of`, which stays byte-exact for the results fragment itself: that
    digest has to be reproducible from any language that can emit results, and "hash the bytes
    you just wrote" is the only operation meaning the same thing everywhere. An input is
    different — nobody is reproducing it, they are checking it has not changed, and a line
    ending git rewrote on checkout is not a change.
    """
    return _digest_of(path, _TEXT_SUFFIXES)


def input_digest_matches(path: Path, recorded: str) -> bool:
    """Whether `path` still holds the content `recorded` was taken from."""
    return _matches(path, recorded, _TEXT_SUFFIXES)


def _from_root(path: Path, root: Path) -> str:
    """`path` from `root`, with "." and ".." collapsed as text, or whole where it is on
    another drive."""
    full = os.path.normpath(path)
    try:
        return os.path.relpath(full, root).replace("\\", "/")
    except ValueError:  # on another drive than the project
        return Path(full).as_posix()


def _outside(recorded: str) -> bool:
    """Whether a recorded path is outside the project: above it, or on another drive."""
    return recorded == ".." or recorded.startswith(("../", "/")) or recorded[1:2] == ":"


def source_digest(path: Path) -> str:
    """The digest of a *script*, ignoring line endings.

    Separate from `sha256_of` on purpose. A results fragment is hashed byte for byte, because
    that digest has to be reproducible from any language that can emit results, and "hash the
    bytes you just wrote" is the only operation meaning the same thing everywhere. A script is
    different: git rewrites its line endings on checkout, and CRLF instead of LF cannot change
    what the script computed.

    Without this, G1 reports `script-newer` for a script nobody touched. This repository's own
    .gitattributes already pins `eol=lf`, and its comment records the symptom — "CI failed
    exactly that way on Ubuntu and macOS while passing on the machine the digests were computed
    on" — but a project scaffolded by `init` never got that file, so the fix protected the
    toolkit and not the people using it. `init` now ships one; this keeps the gate right where
    it is missing anyway, on a repository predating it or not created by `init`.
    """
    return _digest_of(path, _SOURCE_SUFFIXES)


def source_digest_matches(path: Path, recorded: str) -> bool:
    """Whether `path` is the script `recorded` was taken from.

    Fragments written before `source_digest` existed recorded raw bytes, so the record depends
    on the line endings of whichever checkout produced it. Accepting only the normalised digest
    and today's raw digest left one combination broken, and it is the likeliest one: a digest
    recorded on Windows over CRLF, against a file git has since handed out as LF. Both
    candidates then hash the LF bytes and neither matches the CRLF record, so G1 reported
    `script-newer` for a script nobody had touched — the very failure this function exists to
    prevent, surviving in the legacy case.

    So the recorded digest is compared against every canonical spelling of the *current
    content*: LF, CRLF and CR. A script whose content changed matches none of them, so this
    admits three ways of writing one file rather than a second file.
    """
    return _matches(path, recorded, _SOURCE_SUFFIXES)


def lockfile_digest(path: Path) -> str:
    """The digest of a lockfile, ignoring line endings whatever its suffix.

    `renv.lock` and `uv.lock` are JSON and TOML, a requirements file is lines of pins: none
    can hold a line end inside a value, and git checks each out with CRLF on Windows and LF
    elsewhere. The suffix lists above cannot say so, since `.lock` and `.txt` name other
    things too.
    """
    return _digest_of(path, frozenset({path.suffix.lower()}))


def lockfile_digest_matches(path: Path, recorded: str) -> bool:
    """Whether `path` is the lockfile `recorded` was taken from, however its lines end."""
    return _matches(path, recorded, frozenset({path.suffix.lower()}))


#: The analysis plan, and the copy of it frozen when the first results are written.
PLAN = Path("design") / "plan.md"
FROZEN_PLAN = Path("design") / "plan.frozen.yaml"

#: What every key a feasibility script emits opens with: `feasibility.n_reports`.
FEASIBILITY = "feasibility."
#: What every count of the data checks opens with (`check_data`, G16): what the data hold, as
#: the feasibility counts say it.
QUALITY = "quality."  # `quality.PREFIX`, which `test_emit.py` holds it to


def counts_only(document: Mapping) -> bool:
    """Whether a fragment holds counts of what the data hold and no other result: each value
    it emits is under `feasibility.` or `quality.`, and it holds no table and no model. The
    write of one does not freeze the plan, which is settled on such counts (#808).

    A table is a result whatever it prints, since its key has no dot and cannot say; a model
    holds estimates, and emits none of them as a value."""
    values = document.get("values")
    if values == []:  # no value, as R wrote it until #883
        values = {}
    return (isinstance(values, Mapping)
            and all(str(key).startswith((FEASIBILITY, QUALITY)) for key in values)
            and not document.get("tables") and not document.get("models"))  # fmt: skip


def freeze_plan(root: Path, script: Path | str, *, synthetic: bool = False) -> Path | None:
    """Keep the plan as it stands, the first time the analysis writes results, and never again.

    A plan rewritten after the results are known is how a hypothesis comes to fit its
    results, and nothing recorded whether it had been. So the first write of a result, one
    that is more than counts of what the data hold (`counts_only`), keeps the plan's text,
    its digest, the day and the script that wrote it, in a file of its own beside the plan:
    the results folder is cleared and written again on every run, and a copy kept there would
    be frozen again on the changed plan. Written as JSON, which is YAML too, so that the R
    emitter writes the same file. Never overwritten: a second run finds it and leaves it.

    A plan that is not UTF-8 text, or that holds a NUL as one saved in UTF-16 does, is not
    kept, and the first run after it is put right keeps it. G12 says a plan is not UTF-8
    (`plan-not-utf8`) where its bytes do not decode; UTF-16 with no byte-order mark, of
    ASCII text, decodes, NULs and all, and is not said to be. R cannot hold a NUL in a
    string, and stopped there with the results already written (round 1 of #271).

    `synthetic` says every input of that first write was declared synthetic: a dry run on
    simulated data. The copy says so, and G12 then does not date the study's first results
    by it, which a registration made after the dry run would otherwise be held to (Basile's
    choice, 2026-10-21, round 1 of #390).
    """
    plan, frozen = root / PLAN, root / FROZEN_PLAN
    if not plan.is_file() or frozen.exists():
        return None
    try:
        # Without a byte-order mark, which G12 strips when it reads the plan, so that the
        # copy reads as the plan does (round 1 of #271: a re-wrapped plan then differed).
        text = plan.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError:
        return None
    if "\x00" in text:
        return None
    record = {
        "schema": "manuscript-guard/plan-frozen/1",
        "frozen_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "by": str(Path(script).relative_to(root)).replace("\\", "/"),
        "sha256": source_digest(plan),
        "plan": text,
    }
    if synthetic:
        record["synthetic"] = True
    frozen.write_text(
        json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    return frozen


FIRST_READS = Path("design") / "first_reads.yaml"
FIRST_READS_SCHEMA = "manuscript-guard/first-reads/1"
#: A line of the plan that opens, after any indentation, with `held_out`, bare or quoted, and a
#: colon: the plan declares held-out data, and the record of first reads is kept. Found in
#: the text, as R finds it, with no YAML read (DESIGN.md, "The record of first reads").
HELD_OUT_LINE = re.compile(r"(?m)^[ \t]*[\"']?held_out[\"']?[ \t]*:")


def record_first_reads(root: Path, script: str, inputs: list[dict]) -> Path | None:
    """Add to `design/first_reads.yaml` each input this script read that the record does not
    yet list for it, once the plan declares held-out data, and never change an entry.

    A fragment is written again on every run, so it says what a script read last, never what
    it read first; G1 and G12 need the first, to hold a held-out input to the scripts the
    plan let read it then, and the model to the one the validation first read it with. Each
    entry gives the script, the input, the time, the digest of every input of the run and
    the digest of the plan as it stood; the plan's text is kept once for each digest, so that
    the `held_out` block an entry was written under can be read again. An input declared
    synthetic is not entered: a dry run on a synthetic copy is no read of the held-out data.

    Nothing is written where the plan is not UTF-8 text, holds no `held_out` line, or where
    the record there does not read as one this writes: an entry is never rewritten, and a
    record put right by hand is the author's, not a thing to write over (G12 says so).
    """
    plan, path = root / PLAN, root / FIRST_READS
    try:
        text = plan.read_bytes().decode("utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return None
    if "\x00" in text or not HELD_OUT_LINE.search(text):
        return None
    record: dict = {"schema": FIRST_READS_SCHEMA, "plans": {}, "reads": []}
    if path.exists():
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not _first_reads_shaped(record):
            return None
    listed = {(read["script"], read["input"]) for read in record["reads"]}
    new = [entry for entry in inputs if isinstance(entry, dict) and not entry.get("synthetic")
           and (script, entry.get("path")) not in listed]  # fmt: skip
    if not new:
        return None
    digest = source_digest(plan)
    record["plans"].setdefault(digest, text)
    at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    digests = [{"path": entry["path"], "sha256": entry["sha256"]} for entry in inputs
               if isinstance(entry, dict) and "path" in entry and "sha256" in entry]  # fmt: skip
    for entry in new:
        record["reads"].append({"script": script, "input": entry["path"], "read_at": at,
                                "plan": digest, "inputs": digests})  # fmt: skip
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    return path


def merge_first_reads(root: Path, incoming: dict) -> int:
    """Add to the project's record of first reads each read the incoming record holds that the
    project's does not, by script and input, with the plan's text it was written under; no
    entry is changed. How a run under `vault run`, which wrote its record in the vault's copy,
    brings its first reads back at its release (Basile, 2026-11-09, round 1 of PR 2b). The
    number of reads added; nothing is written where the project's record does not read."""
    if not _first_reads_shaped(incoming):
        raise ValueError("the record of first reads does not read as the emitters write it")
    path = root / FIRST_READS
    record: dict = {"schema": FIRST_READS_SCHEMA, "plans": {}, "reads": []}
    if path.exists():
        record = json.loads(path.read_text(encoding="utf-8"))
        if not _first_reads_shaped(record):
            raise ValueError(f"{FIRST_READS.as_posix()} in the project does not read as the "
                             "emitters write it")  # fmt: skip
    listed = {(read["script"], read["input"]) for read in record["reads"]}
    added = [read for read in incoming["reads"] if (read["script"], read["input"]) not in listed]
    for read in added:
        record["plans"].setdefault(read["plan"], incoming["plans"][read["plan"]])
        record["reads"].append(read)
    if added:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n",
                        encoding="utf-8", newline="\n")  # fmt: skip
    return len(added)


def _first_reads_shaped(record: object) -> bool:
    """Whether a record reads as one `record_first_reads` writes."""
    if not isinstance(record, dict) or record.get("schema") != FIRST_READS_SCHEMA:
        return False
    plans, reads = record.get("plans"), record.get("reads")
    if not isinstance(plans, dict) or not all(isinstance(t, str) for t in plans.values()):
        return False
    return isinstance(reads, list) and all(
        isinstance(read, dict) and isinstance(read.get("script"), str)
        and isinstance(read.get("input"), str) and isinstance(read.get("plan"), str)
        and read["plan"] in plans and isinstance(read.get("inputs"), list)
        # Each input as the run recorded it, a path and a digest (round 1 of PR 2b: a read
        # edited out of this shape raised in both gates that read the record).
        and all(isinstance(one, dict) and isinstance(one.get("path"), str)
                and isinstance(one.get("sha256"), str) for one in read["inputs"])
        for read in reads
    )  # fmt: skip


DIGEST_SUFFIX = ".sha256"


def write_digest(fragment: Path) -> Path:
    """Write `<fragment>.sha256` so that hand-editing a results file is detectable.

    Without it, the one file the whole toolkit trusts is the one file nothing checks.

    A sidecar rather than a field inside the fragment, because the digest has to be
    reproducible from every language that can emit results. Canonical-JSON agreement
    between Python and R is delicate — float formatting alone will break it — whereas
    "hash the bytes you just wrote" is the same operation everywhere.

    This detects accidents, not adversaries: anyone editing the fragment can recompute the
    sidecar. The point is that they cannot do it without noticing, so a hand-edit stops
    being something that happens quietly at 23:00 before a deadline.
    """
    digest = sha256_of(fragment)
    path = fragment.with_name(fragment.name + DIGEST_SUFFIX)
    path.write_text(f"{digest}  {fragment.name}\n", encoding="utf-8", newline="\n")
    return path


def read_digest(fragment: Path) -> str | None:
    path = fragment.with_name(fragment.name + DIGEST_SUFFIX)
    if not path.exists():
        return None
    return path.read_text(encoding="utf-8").split()[0].strip()


def _git(root: Path, *args: str) -> str | None:
    try:
        out = subprocess.run(
            ["git", *args], cwd=root, capture_output=True, text=True, timeout=10, check=False
        )
        return out.stdout.strip() if out.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


#: The part of a parameter's key the author writes; `param.` is put in front of it.
_PARAMETER_KEY = re.compile(r"[a-z0-9_]+(?:\.[a-z0-9_]+)*")

#: A model's key names its values and its table, and a table key takes no dots.
_TABLE_SAFE_KEY = re.compile(r"[a-z][a-z0-9_]*")
#: A results key, as the results schema writes it.
_RESULT_KEY = re.compile(r"[a-z][a-z0-9_]*(?:\.[a-z0-9_]+)*")
#: The relations an analysis can declare, and how many keys each is of (0: one or more).
RELATIONS = {"sum": 0, "difference": 2, "ratio": 2, "at_most": 1, "in_order": 1}


def flow_problem(
    stages: list[int], exclusions: list[list[int]], arms: list[int], overlapping: bool | list
) -> str | None:
    """What is wrong with a flow's arithmetic, or None. Shared with G8, which reads the
    counts back from the results. `overlapping` is True for every step, or the numbers of
    the steps whose reasons overlap: step n goes from stage n to stage n + 1."""
    steps = zip(stages, stages[1:], exclusions, strict=False)
    for n, (here, there, reasons) in enumerate(steps, 1):
        excluded = here - there
        if excluded < 0:
            return f"stage {n + 1} ({there}) is larger than stage {n} ({here})"
        if overlapping is True or (isinstance(overlapping, list) and n in overlapping):
            if sum(reasons) < excluded or max(reasons, default=0) > excluded:
                return (f"the reasons after stage {n} ({', '.join(map(str, reasons))}) cannot "
                        f"account for the {excluded} excluded, even overlapping")  # fmt: skip
        elif sum(reasons) != excluded:
            return (f"stage {n} ({here}) less its exclusions ({sum(reasons)}) is "
                    f"{here - sum(reasons)}, and stage {n + 1} is {there}")  # fmt: skip
    if arms and sum(arms) != stages[-1]:
        return f"the arms sum to {sum(arms)}, and the last stage is {stages[-1]}"
    return None


def _overlapping(key: str, overlapping: object, steps: int) -> bool | list[int]:
    """True, False, or the step numbers in order, each once; anything else is refused.
    NumPy's truth values and whole numbers are taken as Python's (round 2 of #293)."""
    if _truth_value(overlapping):
        return bool(overlapping)
    # A NumPy array of whole numbers is taken as a list of them (round 1 of #340). R takes
    # any numeric vector of whole values, a single number too, where Python wants a list.
    listed = isinstance(overlapping, (list, tuple, set, frozenset)) or getattr(
        overlapping, "ndim", None) == 1  # fmt: skip
    named = list(overlapping) if listed else []
    if not named or any(not _whole_number(n) or not 1 <= n <= steps for n in named):
        raise ValueError(
            f"flow {key!r}: overlapping is True, False, or the numbers of the steps whose "
            f"reasons overlap, from 1 to {steps}"
        )
    return sorted({int(n) for n in named})


def _truth_value(given: object) -> bool:
    """A truth value, Python's or NumPy's: a scalar whose dtype is of kind "b", not an
    array of them (round 1 of #340)."""
    return isinstance(given, bool) or (
        getattr(getattr(given, "dtype", None), "kind", "") == "b"
        and getattr(given, "ndim", None) == 0
    )


def _whole_number(given: object) -> bool:
    """A whole number, Python's or NumPy's, that is no truth value."""
    return isinstance(given, numbers.Integral) and not _truth_value(given)


#: What a variable can be meant to be. The data hold numbers and strings, and cannot say
#: whether 1 to 4 is a grade, a code or a count.
VARIABLE_KINDS = ("binary", "categorical", "ordinal", "continuous", "count")

#: More distinct values than this, and the levels a variable was observed to take are not
#: listed: a continuous variable has as many as it has rows.
_MOST_LEVELS = 50


def _meddra_release(path: Path) -> str:
    """The MedDRA version `meddra_release.asc` states: the first `$`-separated field of its
    first line that is not blank, "26.1" in "26.1$English$...". A file that does not open
    with a version is refused rather than read as one."""
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError:
        text = path.read_bytes().decode("latin-1")
    line = next((line for line in text.splitlines() if line.strip()), "")
    version = line.split("$", 1)[0].strip()
    if not re.fullmatch(r"\d+(?:\.\d+)?", version):
        raise ValueError(
            f"{path.name}: its first line, {line[:40]!r}, does not open with a MedDRA version"
        )
    return version


def _same_distribution(name: str) -> str:
    """A distribution's name as the version lookup compares it, `scikit_learn` and
    `Scikit.Learn` being `scikit-learn`."""
    return re.sub(r"[-_.]+", "-", name).lower()


def _own_modules(name: str) -> set[str]:
    """The top-level modules an installed distribution says it provides.

    Read from that distribution alone: the modules its `top_level.txt` declares, and those its
    list of files names. A wheel built without a `top_level.txt` (statsmodels 0.15, by
    meson-python) declares none, and its files name them in every version of Python.
    """
    distribution = importlib.metadata.distribution(name)
    modules = set((distribution.read_text("top_level.txt") or "").split())
    for file in distribution.files or ():
        top = file.parts[0] if file.parts else ""
        if not top or top.startswith(".") or top.endswith((".dist-info", ".data", ".pth")):
            continue
        # A module that is one compiled file is named before its first suffix.
        single = inspect.getmodulename(top) if len(file.parts) == 1 else None
        modules.add(single or top.removesuffix(".py"))
    # A distribution installed by a system package manager may list no files either; its
    # module is then most often its own name.
    modules.add(re.sub(r"[-.]", "_", name.lower()))
    return modules


def _modules_of(name: str) -> set[str]:
    """The top-level modules an installed distribution provides, by every account.

    `_own_modules`, and what `packages_distributions` gives the distribution. That table is
    built from every installed distribution, seconds where several hundred are installed, so
    `_imported` asks for it only where the distribution's own account names nothing the run
    has imported.

    A name is compared as the version lookup compares it: where a distribution lists no
    files, a name the lookup had found was refused as never imported.
    """
    wanted = _same_distribution(name)
    return _own_modules(name) | {
        module
        for module, owners in importlib.metadata.packages_distributions().items()
        if any(_same_distribution(owner) == wanted for owner in owners)
    }


def _imported(name: str) -> bool:
    """Whether this run has imported a module of the installed distribution `name`."""
    loaded = set(sys.modules)
    return bool(_own_modules(name) & loaded or _modules_of(name) & loaded)


def _level(level: object) -> str:
    """A level as the fragment writes it: the text a reader sees, whatever its type."""
    if isinstance(level, bool):
        return str(level)
    if isinstance(level, float) and level.is_integer():
        return str(int(level))
    return str(level)


def _is_missing(item: object) -> bool:
    """None, a value unequal to itself (a NaN of any float type, NaT), or pandas' NA.

    Compared with itself NA is NA again, neither true nor false, so it is known by what it
    is. pandas is looked up and not imported: a run that never loaded it holds no NA.
    """
    pandas = sys.modules.get("pandas")
    if item is None or (pandas is not None and item is getattr(pandas, "NA", None)):
        return True
    try:
        return bool(item != item)
    except (TypeError, ValueError):
        # A value with no single answer to the question, such as an array in a cell: it is
        # not shown to be missing, and is written as the level it prints.
        return False


def _observed(values: object, kind: str) -> dict:
    """What the data hold of a variable: levels (where few), distinct values, missing."""
    present: set[str] = set()
    missing = 0
    for item in values:
        if _is_missing(item):
            missing += 1
        else:
            present.add(_level(item))
    out: dict = {"distinct": len(present), "missing": missing}
    if kind in ("binary", "categorical", "ordinal") or len(present) <= _MOST_LEVELS:
        out["levels"] = sorted(present)
    return out


def _variables_in(code: str, columns: set[str]) -> list[str]:
    """The data's columns a formula's factor reads: `C(age, Treatment('18-44'))` reads age."""
    try:
        tree = ast.parse(code, mode="eval")
    except SyntaxError:
        return [code] if code in columns else []
    return sorted({node.id for node in ast.walk(tree) if isinstance(node, ast.Name)} & columns)


_COMPARISONS = (ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.In, ast.NotIn)


def _compares(node: ast.AST) -> bool:
    if isinstance(node, ast.Compare):
        return all(isinstance(op, _COMPARISONS) for op in node.ops)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.Not, ast.Invert)):
        return _compares(node.operand)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "I":
        return len(node.args) == 1 and not node.keywords and _compares(node.args[0])
    return False


def _is_comparison(code: str) -> bool:
    """Whether a formula's factor is a comparison: `stage == 'IV'`, `I(age >= 65)`.

    Known by its syntax, at the top of the expression, bare or inside `I()`, and the negation
    of one. A comparison is true or false of each row, a binary term of its own, and G15
    does not hold it to the kind, the levels or the reference of the variable it reads. A
    comparison deeper in the expression (`C(stage == 'IV')`, `np.where(age > 65, 1, 0)`) is
    not one: what the call around it makes of it is not known from the syntax.
    """
    try:
        return _compares(ast.parse(code.strip(), mode="eval").body)
    except SyntaxError:
        return False


def _treatment_levels(categories: tuple, suffixes: list[str]) -> list[str] | None:
    """The level each column of a treatment coding stands for, written as the levels are.

    patsy names such a column "[T.<level>]" with the level as Python prints it, so a float
    code is "[T.2.0]" where the levels say "2". Each suffix is therefore looked up among the
    names patsy gives the categories. None where that does not give one level for each
    column: another coding, or two categories written alike ("1" beside 1), where the
    reference would be a guess.
    """
    levels = [_level(category) for category in categories]
    named = {
        "[T.%s]" % (category,): level  # noqa: UP031 - written as patsy writes it
        for category, level in zip(categories, levels, strict=True)
    }
    if len(named) != len(levels) or len(set(levels)) != len(levels):
        return None
    if not suffixes or any(suffix not in named for suffix in suffixes):
        return None
    return [named[suffix] for suffix in suffixes]


def _entered(factor: object, info: object, contrast: object, columns: set[str]) -> tuple:
    """How a term took one factor, and for a treatment coding the level of each column."""
    record: dict = {"expression": factor.code, "variables": _variables_in(factor.code, columns)}
    shown = None
    if info.type == "categorical":
        record["as"] = "categorical"
        record["levels"] = [_level(level) for level in info.categories]
        suffixes = list(contrast.column_suffixes) if contrast is not None else []
        shown = _treatment_levels(info.categories, suffixes)
        left = [level for level in record["levels"] if level not in shown] if shown else []
        if len(left) == 1:
            record["reference"] = left[0]
    else:
        record["as"] = "numerical"
    if _is_comparison(factor.code):
        record["comparison"] = True
    return record, shown


def _by_level(
    record: dict, shown: list[str], columns_at: range, exog: object, successes: list[float]
) -> dict[str, int]:
    """The events at each level of a term of one categorical variable."""
    by_level = dict.fromkeys(record["levels"], 0.0)
    for row, outcome in zip(exog, successes, strict=True):
        hit = [level for level, at in zip(shown, columns_at, strict=True) if row[at] == 1]
        by_level[hit[0] if hit else record["reference"]] += outcome
    return {level: int(count) for level, count in by_level.items()}


def _outcome(model: object, data: object, columns: set[str]) -> tuple[dict, bool | None]:
    """The outcome as the formula has it, and whether it is two columns of counts.

    statsmodels names a one-column outcome by its expression. A binomial outcome of two
    columns is either grouped data, `successes + failures`, or one categorical variable with
    a column for each level; which, and the expressions, are read from the design of the
    left-hand side. None where there are several columns and no such design to read.
    """
    names = model.endog_names
    info = getattr(getattr(data, "orig_endog", None), "design_info", None)
    factors = [factor for term in getattr(info, "terms", ()) for factor in term.factors]
    if isinstance(names, str) or not factors:
        codes, counts = [str(names)], False if isinstance(names, str) else None
    else:
        codes = [factor.code for factor in factors]
        counts = all(info.factor_infos[factor].type == "numerical" for factor in factors)
    read = {variable for code in codes for variable in _variables_in(code, columns)}
    record: dict = {"expression": " + ".join(codes), "variables": sorted(read)}
    if len(codes) == 1 and _is_comparison(codes[0]):
        record["comparison"] = True
    return record, counts


def _successes(model: object, data: object, counts: bool | None) -> tuple:
    """For a binary outcome, the events of each row and, for grouped data, the trials in all.

    Grouped data are read where the outcome is two columns of counts: the first holds the
    events, and `n_trials` the total of each row. An outcome of one column that is not 0 or
    1 is a proportion, whose trials are in weights that may be anything else as well, so no
    events are recorded for it. (None, None) for whatever cannot be read exactly.
    """
    trials = getattr(model, "n_trials", None)
    if counts is None or (counts and trials is None):
        return None, None
    if counts:
        return [float(row[0]) for row in data.endog], int(round(sum(map(float, trials))))
    each = [float(value) for value in model.endog]
    if any(value not in (0.0, 1.0) for value in each):
        return None, None
    return each, None


def _statsmodels_engine(model: object) -> dict:
    engine = {"language": "Python", "package": "statsmodels", "class": type(model).__name__}
    family = getattr(model, "family", None)
    if family is not None:
        engine["family"] = type(family).__name__
        engine["link"] = type(family.link).__name__
    return engine


def _converged(fit: object) -> bool:
    if hasattr(fit, "converged"):
        return bool(fit.converged)
    if isinstance(getattr(fit, "mle_retvals", None), dict):
        return bool(fit.mle_retvals.get("converged", True))
    return True


def _units(frame, data, unit: str) -> int:
    """How many distinct values of `unit` the rows the model used hold.

    The frame is the data the fit read, `subset=` applied, and the rows it dropped for
    missing values are left out. A row with no unit is refused: how many units such rows
    hold cannot be counted, and counted one way here and another in R, the two emitters
    disagreed (round 1 of #268).
    """
    if unit not in {str(column) for column in frame.columns}:
        raise ValueError(
            f"model: unit {unit!r} is not a column of the data the model was fitted on"
        )
    dropped = set(getattr(data, "missing_row_idx", None) or [])
    used = [at for at in range(len(frame)) if at not in dropped]
    column, missing = frame[unit], frame[unit].isna()
    absent = sum(1 for at in used if missing.iloc[at])
    if absent:
        raise ValueError(
            f"model: unit {unit!r} is missing in {absent} of the rows the model used, so how "
            f"many units they hold cannot be counted"
        )
    return len({column.iloc[at] for at in used})


def rows_digest(labels) -> str:
    """The digest of a fit's rows: the SHA-256 of their labels, one to a line."""
    return hashlib.sha256("\n".join(labels).encode("utf-8")).hexdigest()


def read_statsmodels(fit: object, unit: str | None = None) -> dict:
    """The model card of a statsmodels fit made through the formula API.

    Raises ValueError for anything else: a card is read from the fit or not written, since
    a model described by hand is the thing this exists to replace.

    `unit` names the column of the data whose values the rows belong to, a patient or a
    site: the card then counts the units among the rows used, beside the fit's covariance
    type, so that G15 can say when several rows of one unit were taken as independent.
    """
    model = getattr(fit, "model", None)
    data = getattr(model, "data", None)
    spec = getattr(data, "design_info", None) or getattr(data, "model_spec", None)
    frame = getattr(data, "frame", None)
    if model is None or spec is None or frame is None or not hasattr(spec, "term_codings"):
        raise ValueError(
            "model: not a statsmodels fit made through the formula API (smf.glm, smf.logit, "
            "smf.ols and the like), so the terms cannot be read from it"
        )
    columns = {str(column) for column in frame.columns}
    engine = _statsmodels_engine(model)
    outcome, counts = _outcome(model, data, columns)
    binary = engine.get("family") == "Binomial" or engine["class"] in ("Logit", "Probit")
    successes, trials = _successes(model, data, counts) if binary else (None, None)

    slices = dict(spec.term_name_slices)
    exog = model.exog
    terms, events_by_level = [], {}
    for term in spec.terms:
        if not term.factors:
            continue
        entered = []
        for coding in spec.term_codings[term]:
            for factor in coding.factors:
                contrast = coding.contrast_matrices.get(factor)
                record, shown = _entered(factor, spec.factor_infos[factor], contrast, columns)
                if successes is not None and len(term.factors) == 1 and "reference" in record:
                    columns_at = range(*slices[term.name()].indices(exog.shape[1]))
                    counted = _by_level(record, shown, columns_at, exog, successes)
                    for variable in record["variables"]:
                        events_by_level[variable] = dict(counted)
                entered.append(record)
        terms.append({"term": term.name(), "entered": entered})

    card: dict = {
        "engine": engine,
        "formula": str(model.formula),
        "outcome": outcome,
        "terms": terms,
        "parameters": int(exog.shape[1] - getattr(model, "k_constant", 0)),
        "n_input": len(frame),
        "n_used": len(model.endog),
        "n_dropped": len(list(getattr(data, "missing_row_idx", None) or [])),
        "converged": _converged(fit),
    }
    covariance = getattr(fit, "cov_type", None)
    if isinstance(covariance, str):
        card["covariance"] = covariance
    labels = getattr(data, "row_labels", None)
    if labels is not None:
        card["rows_sha256"] = rows_digest(str(label) for label in labels)
    if _varies(getattr(model, "offset", None)) or _varies(getattr(model, "exposure", None)):
        card["offset"] = True
    if unit is not None:
        card["unit"] = {"column": unit, "units": _units(frame, data, unit)}
    if successes is not None:
        card["events"] = int(sum(successes))
        if trials is not None:
            card["trials"] = trials
        if events_by_level:
            card["events_by_level"] = events_by_level
    return card


def _varies(values: object) -> bool:
    """Whether an offset or an exposure differs between rows. A constant one, nought or the
    log of one person-time for all, is the intercept's and makes no rate (round 2 of #289:
    it was taken for a rate model, and the variance of a risk ratio went unread)."""
    if values is None:
        return False
    import numpy as np

    array = np.asarray(values, dtype=float).ravel()
    return array.size > 1 and bool(np.ptp(array) > 0)


#: What binds a name: the nearest of these round an assignment is the name's scope.
_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)

#: Written round a call, these hold its value where nothing here follows it.
_DISPLAYS = (ast.Tuple, ast.List, ast.Set, ast.Dict)


def _read_by_name(
    statement: ast.AST, name: str, parents: dict[ast.AST, ast.AST], imported: bool
) -> bool | None:
    """Whether `name`, assigned by `statement`, is read in the scope that binds it.

    None where the name is not that scope's to read: a class keeps it as an attribute, read
    as `Settings.ALPHA` from anywhere, and `global` or `nonlocal` binds it in another scope.
    So does the top level of an `imported` module, whose names other files read as
    `settings.ALPHA`. Each was read as a name nothing reads, and a parameter in use failed
    as unread.
    """
    scope = statement
    while scope in parents and not isinstance(scope, _SCOPES):
        scope = parents[scope]
    if isinstance(scope, ast.ClassDef) or (imported and isinstance(scope, ast.Module)):
        return None
    waiting = list(ast.iter_child_nodes(scope))
    while waiting:
        node = waiting.pop()
        if isinstance(node, (ast.Global, ast.Nonlocal)) and name in node.names:
            return None
        if not isinstance(node, _SCOPES):
            waiting.extend(ast.iter_child_nodes(node))
    return any(
        isinstance(node, ast.Name) and node.id == name and isinstance(node.ctx, ast.Load)
        for node in ast.walk(scope)
    )


def parameter_read(script: Path, line: int, key: str, *, imported: bool = False) -> bool | None:
    """Whether the value `parameter(key, ...)` hands back on `line` of `script` is read.

    False when the call is a statement of its own, or assigns a name that nothing in its
    scope reads. True when a name it assigns is read, or when the call sits inside a larger
    expression, an argument or an operand. None when the script cannot be read or the call
    cannot be found, or when the value goes somewhere this does not follow: an attribute, a
    class's own name, a name declared `global` or `nonlocal`, or a tuple, list, set or
    dictionary written round the call. A name read again is all this establishes.

    `imported` says `script` is not the script the emitter was given but a module that
    script imports. A name at its top level then records nothing either: the importing
    file reads it as the module's attribute. A name inside one of its functions is judged
    there, as anywhere, and a name at the top of the emitter's own script, which nothing
    imports, is unread when nothing in it reads it.
    """
    try:
        tree = ast.parse(script.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, UnicodeDecodeError, ValueError):
        return None
    parents: dict[ast.AST, ast.AST] = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parents[child] = node
    calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "parameter"
    ]
    named = [
        call
        for call in calls
        if call.args and isinstance(call.args[0], ast.Constant) and call.args[0].value == key
    ]
    if len(named) != 1:
        named = [call for call in calls if call.lineno <= line <= (call.end_lineno or line)]
    if len(named) != 1:
        return None
    call = named[0]
    parent = parents[call]
    if isinstance(parent, ast.Expr):
        return False
    if isinstance(parent, _DISPLAYS):
        return None
    if isinstance(parent, ast.NamedExpr):
        target = parent.target
        if not isinstance(parents[parent], ast.Expr):
            return True
    elif isinstance(parent, (ast.Assign, ast.AnnAssign)) and parent.value is call:
        targets = parent.targets if isinstance(parent, ast.Assign) else [parent.target]
        if len(targets) != 1 or not isinstance(targets[0], ast.Name):
            return None
        target = targets[0]
    else:
        return True
    return _read_by_name(parent, target.id, parents, imported)


#: A step's name, which the Methods bind as `{{method.<name>}}`.
_STEP_NAME = re.compile(r"[a-z][a-z0-9_]*(?:\.[a-z0-9_]+)*")

#: Fields of a node that say nothing about what the code does: how a string was prefixed,
#: a type comment, and whether a name is read or written, which its place already says.
_UNSAID = frozenset({"kind", "type_comment", "ctx"})


def _canonical(node: object) -> object:
    """A node as data, without its positions, so the digest leaves layout and comments out.

    Not `ast.dump`, which writes a node differently from one Python to the next (3.13 drops
    empty fields): a step re-run on another Python would read as changed. Empty fields are
    left out here on every version, and a function's docstring with them.
    """
    if isinstance(node, ast.AST):
        fields = []
        for name, value in ast.iter_fields(node):
            if name in _UNSAID or value is None or value == []:
                continue
            if name == "body" and isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                value = value[1:] if ast.get_docstring(node, clean=False) is not None else value
            fields.append([name, _canonical(value)])
        return [type(node).__name__, fields]
    if isinstance(node, list):
        return [_canonical(item) for item in node]
    return repr(node)


def _names_step(node: ast.AST, name: str) -> bool:
    """Whether `node` is a call `<anything>.step(name)` with the name written out."""
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "step"
        and len(node.args) == 1
        and isinstance(node.args[0], ast.Constant)
        and node.args[0].value == name
    )


def step_code(script: Path, line: int, name: str) -> dict | None:
    """What `with em.step(name):` on `line` of `script` runs, as the fragment records it.

    The first and last line of its body; the functions of the script it calls, followed
    through the functions they call; and a digest of the body and those functions read as
    code, so that a comment, a blank line or a re-wrapped call changes nothing. None when
    the script cannot be read or holds no such `with` there.
    """
    try:
        tree = ast.parse(script.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, UnicodeDecodeError, ValueError):
        return None
    blocks = [
        node
        for node in ast.walk(tree)
        if isinstance(node, (ast.With, ast.AsyncWith))
        and any(_names_step(item.context_expr, name) for item in node.items)
    ]
    if len(blocks) > 1:
        blocks = [
            block
            for block in blocks
            for item in block.items
            if _names_step(item.context_expr, name)
            and item.context_expr.lineno <= line <= (item.context_expr.end_lineno or line)
        ]
    if len(blocks) != 1:
        return None
    body = blocks[0].body
    functions = {
        node.name: node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    follows: set[str] = set()
    waiting: list[list[ast.stmt]] = [body]
    while waiting:
        for node in (n for stmt in waiting.pop() for n in ast.walk(stmt)):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id in functions
                and node.func.id not in follows
            ):
                follows.add(node.func.id)
                waiting.append([functions[node.func.id]])
    code = [_canonical(body), *(_canonical(functions[f]) for f in sorted(follows))]
    record: dict = {
        "lines": [body[0].lineno, body[-1].end_lineno or body[-1].lineno],
        "digest": hashlib.sha256(json.dumps(code).encode("utf-8")).hexdigest(),
    }
    if follows:
        record["follows"] = sorted(follows)
    return record


#: What `code_step()` names in a file: a function or a class at its top level, or a method or a
#: nested class through the classes that hold it, `Model.fit`.
_QUALNAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*")
_DEFINITIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


def _definition(tree: ast.Module, qualname: str) -> ast.AST | None:
    """The definition `qualname` names, through classes only: a function defined inside another
    function is not reachable by import, and so names no code a reader could find by its name.
    Defined twice in one scope, the later is the one Python binds, and the one returned."""
    scope: list[ast.stmt] = tree.body
    found: ast.AST | None = None
    for part in qualname.split("."):
        if found is not None and not isinstance(found, ast.ClassDef):
            return None
        named = [node for node in scope if isinstance(node, _DEFINITIONS) and node.name == part]
        if not named:
            return None
        found = named[-1]
        scope = found.body
    return found


def _canonical_definition(node: ast.AST) -> object:
    """`_canonical`, with a class's docstring left out as a function's is: rewording what a
    class is for changes nothing it does."""
    if isinstance(node, ast.ClassDef) and ast.get_docstring(node, clean=False) is not None:
        node = copy.copy(node)
        node.body = node.body[1:]
    return _canonical(node)


def definition_code(source: str, qualname: str) -> dict | None:
    """What `code_step()` records of the definition `qualname` in `source`: its first line
    (its first decorator's) and last; the top-level functions of the file it calls, followed
    through the functions they call, as `step_code` follows a step's; and a digest of it and
    them read as code. None when `source` is no Python or defines no such name."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return None
    node = _definition(tree, qualname)
    if node is None:
        return None
    functions = {
        top.name: top
        for top in tree.body
        if isinstance(top, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    # The definition itself is not one of what it calls: a recursive function would otherwise
    # be counted twice, and a function named in the record as one it follows.
    itself = qualname if "." not in qualname else None
    follows: set[str] = set()
    waiting: list[ast.AST] = [node]
    while waiting:
        for inner in ast.walk(waiting.pop()):
            if (
                isinstance(inner, ast.Call)
                and isinstance(inner.func, ast.Name)
                and inner.func.id in functions
                and inner.func.id != itself
                and inner.func.id not in follows
            ):
                follows.add(inner.func.id)
                waiting.append(functions[inner.func.id])
    code = [_canonical_definition(node), *(_canonical(functions[f]) for f in sorted(follows))]
    decorators = getattr(node, "decorator_list", [])
    record: dict = {
        "lines": [min([node.lineno, *(d.lineno for d in decorators)]),
                  node.end_lineno or node.lineno],
        "digest": hashlib.sha256(json.dumps(code).encode("utf-8")).hexdigest(),
    }  # fmt: skip
    if follows:
        record["follows"] = sorted(follows)
    return record


def _git_here(folder: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
    """git run in `folder`, with what it printed and how it exited.

    The repository is the one that holds `folder`, found from it, whatever the environment
    says: a pre-push hook running the tests sets GIT_DIR to its own repository, and the code
    of the file was then compared with a commit of another project. Raises ValueError where git
    cannot be run at all: that is git failing, not the absence of a repository.

    In the C locale, as git is run elsewhere in the package: `code_at` reads "not a git
    repository" from what git says, and git speaking French made the copy `verify` runs refuse
    a step that English records unchecked (the fix round of #564).
    """
    env = {key: value for key, value in os.environ.items()
           if key not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_PREFIX")}  # fmt: skip
    env.update({"LC_ALL": "C", "LANGUAGE": "C"})
    try:
        return subprocess.run(
            ["git", *args], cwd=folder, capture_output=True, timeout=30, check=False, env=env
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError(f"git could not be run in {folder}: {exc}") from None


def _said(done: subprocess.CompletedProcess[bytes]) -> str:
    """What git said when it failed, on one line."""
    said = done.stderr.decode("utf-8", "replace").strip() or f"exit status {done.returncode}"
    return " ".join(said.split())


def _git_failed(done: subprocess.CompletedProcess[bytes], shown: str, at: str) -> ValueError:
    return ValueError(
        f"git could not be asked whether {shown} is the code at {at}: {_said(done)}. Fix git "
        "here and run again; the step is not recorded while its code cannot be held to its commit"
    )


def code_at(file: Path, shown: str, qualname: str, at: str, now: dict) -> tuple[str | None, str]:
    """Hold the code `now` records of `qualname` in `file` to the same code at commit `at`.

    Returns the commit `at` names and "" where the two are the same code. Returns no commit and
    the reason only where there is no repository to ask: git is not on PATH, or git says no
    repository holds the file and no .git is in its folder or above it, as in the copy
    `manuscript-guard verify` runs. Any other failure of git raises ValueError with what git
    said: round 1 of #564 found every failure read as "no repository", so a broken git
    configuration let code edited since `at` be recorded unchecked, and pass. Raises
    ValueError too where the code is not the same, or `at` names nothing: the Methods would
    then show code that is not what produced the results. `shown` is the file as the messages
    name it.
    """
    folder = file.parent
    if shutil.which("git") is None:
        return None, (f"git is not installed here, so whether this is the code at {at} was not "
                      "checked")  # fmt: skip
    prefix = _git_here(folder, "rev-parse", "--show-prefix")
    if prefix.returncode != 0:
        alone = not any((place / ".git").exists() for place in (folder, *folder.parents))
        if alone and "not a git repository" in _said(prefix).lower():
            return None, (f"no git repository holds {shown} here, so whether this is the code at "
                          f"{at} was not checked")  # fmt: skip
        raise _git_failed(prefix, shown, at)
    commit = _git_here(folder, "rev-parse", "--verify", "--quiet", f"{at}^{{commit}}")
    if commit.returncode != 0 and commit.stderr.strip():
        raise _git_failed(commit, shown, at)
    if commit.returncode != 0:
        raise ValueError(
            f"at {at!r} names no commit or tag of the repository that holds {shown}; name the "
            "commit or the results tag whose run produced the results"
        )
    sha = commit.stdout.decode("ascii", "replace").strip()
    inside = prefix.stdout.decode("utf-8", "replace").strip() + file.name
    # Asked first, and apart: a path the commit does not hold is listed as nothing, with git
    # succeeding, so that a failure reading the file is not taken for the file being absent.
    listed = _git_here(folder, "ls-tree", "--full-tree", "--name-only", sha, "--", inside)
    if listed.returncode != 0:
        raise _git_failed(listed, shown, at)
    if not listed.stdout.strip():
        raise ValueError(
            f"{shown} is not in {at} (commit {sha[:12]}), so the code it names did not produce "
            "results at that commit; name the commit the results came from"
        )
    blob = _git_here(folder, "cat-file", "blob", f"{sha}:{inside}")
    if blob.returncode != 0:
        raise _git_failed(blob, shown, at)
    then = definition_code(blob.stdout.decode("utf-8", "replace"), qualname)
    if then is None:
        raise ValueError(
            f"{qualname} is not defined in {shown} at {at} (commit {sha[:12]}); the Methods "
            "would point at code that did not produce the results there"
        )
    if then["digest"] != now["digest"]:
        raise ValueError(
            f"{qualname} in {shown} is not the code it was at {at} (commit {sha[:12]}): the "
            "Methods would show code that is not what produced the results. Check out the "
            f"code of {at} for this file, or name the commit that has this code, and run again"
        )
    return sha, ""


@dataclass
class Emitter:
    """Collects values, then writes one fragment with its provenance.

    Mutable by design: an emitter is a builder used inside a single script run, not a
    value passed around. What it produces is immutable on disk.
    """

    script: str | Path
    inputs: list[str | Path] = field(default_factory=list)
    root: Path | None = None
    # The level of every interval this script emits without one of its own, "95%" mostly:
    # recorded on its bounds, so that G2 can hold the label the text writes beside them to
    # it (item 33). Said once here, since `interval(level=...)` names a second interval's
    # keys, and giving the first interval its level that way would rename its bounds.
    ci_level: str | None = None
    _values: dict[str, dict] = field(default_factory=dict, init=False)
    _tables: dict[str, dict] = field(default_factory=dict, init=False)
    # Display strings this emitter formatted itself, inside a Composed cell. They are
    # traceable for the same reason an emitted value is: the emitter did the rounding.
    _computed: set[str] = field(default_factory=set, init=False)
    # Which cells the emitter itself composed, via `cell()`, keyed by position rather than
    # by the text produced. A typed string and a composed one are the same characters by the
    # time they are checked, so something has to record which was which — and keying on the
    # text meant the exemption was shared: a stale copy-paste of group A's interval into
    # group B's row passed, with group B's own values never used.
    _composed: set[tuple[str, int, int]] = field(default_factory=set, init=False)
    # The literal text of each composed cell's template, keyed the same way. What the
    # emitter formatted is exempt from the emitted-value check; what the script typed
    # around it is not.
    _literals: dict[tuple[str, int, int], str] = field(default_factory=dict, init=False)
    # The rendered parts of each composed cell, so the fragment can publish them. Once the
    # cell check reads a fragment rather than this object, the parts are the only record
    # that the numbers inside a composed template were formatted here.
    _parts: dict[tuple[str, int, int], list[str]] = field(default_factory=dict, init=False)
    # Cells the emitter joined from a published code list, checked against that list.
    _verbatim: set[tuple[str, int, int]] = field(default_factory=set, init=False)
    # Code lists as data, beside the table that prints them: RECORD 6.1 asks for the list,
    # and a list is more useful to a reader and to a later check than its rendering.
    _code_lists: dict[str, list[dict]] = field(default_factory=dict, init=False)
    # The variables the analysis declares, with the kind each is meant to be, and the models
    # it fitted, as read from the fit. Facts only: the name a model goes by, its description
    # and its table are derived from them when the results are read, once for both languages.
    _variables: dict[str, dict] = field(default_factory=dict, init=False)
    _models: dict[str, dict] = field(default_factory=dict, init=False)
    # The steps of the analysis that ran, each with where its code is and a digest of it.
    _steps: dict[str, dict] = field(default_factory=dict, init=False)
    # Arithmetic the analysis declares between its results, and its flow records: G8 holds
    # the values to both, and their displays to agreeing within their rounding.
    _relations: list[dict] = field(default_factory=list, init=False)
    _flows: dict[str, dict] = field(default_factory=dict, init=False)
    _corrections: dict[str, dict] = field(default_factory=dict, init=False)
    # The path each input is recorded under (`_input_path`), so that `add_input` lists a
    # file once without working out the path of every input before it.
    _recorded: set[str] = field(default_factory=set, init=False)
    # The inputs declared restricted, by the path each is recorded under.
    _restricted: set[str] = field(default_factory=set, init=False)
    # The inputs declared synthetic: simulated data, a dummy extract, a test fixture.
    _synthetic: set[str] = field(default_factory=set, init=False)
    # The controls this run emitted, each with the files of its own it read, and the control
    # each such file belongs to, by the path it is recorded under (`control()`).
    _controls: dict[str, dict] = field(default_factory=dict, init=False)
    _control_inputs: dict[str, str] = field(default_factory=dict, init=False)
    # The data the analysis read, by what identifies them, as `dataset()` declared them.
    _datasets: dict[str, dict] = field(default_factory=dict, init=False)
    # The files of the vault read under a run on the real data, by label, each with where it
    # was read; and the run's id, which `vault run` gives.
    _vault: dict[str, Path] = field(default_factory=dict, init=False)
    _vault_run: str | None = field(default=None, init=False)

    def __post_init__(self) -> None:
        self.script = Path(self.script).resolve()
        self.root = Path(self.root).resolve() if self.root else find_root(self.script.parent)
        if self.ci_level is not None and not _LEVEL.fullmatch(self.ci_level):
            raise ValueError(
                f"ci_level {self.ci_level!r}: a level is a percentage, \"95%\" or \"90%\""
            )
        self._recorded = {self._input_path(given) for given in self.inputs}

    @staticmethod
    def cell(template: str, *parts: object) -> Composed:
        """A table cell composed from numbers, e.g. the ubiquitous "n (%)".

            em.cell("{} ({})", n, (100 * n / total, 1))

        Each part is a number, a `(number, digits)` pair when it needs rounding, or a
        `(number, display)` pair when the number is not written as itself — the same rules
        as `value()`, because they are the same rules. `em.cell("{}", (p, "<0.001"))` is how
        a p-value too small to state goes into a table: the display is checked against the
        value, so it can only say "below 0.001" of something that is.

        Use this rather than an f-string: a formatted string arrives here indistinguishable
        from a typed one, so the emitter has to be the thing that formats it.
        """
        return Composed(template=template, parts=tuple(_part(p) for p in parts))

    def value(
        self,
        key: str,
        value: object,
        *,
        display: str | None = None,
        digits: int | None = None,
        unit: str | None = None,
        quoted: bool = True,
        note: str | None = None,
        same_as: str | None = None,
        label: bool = False,
        bounds: str | None = None,
        bound: str | None = None,
        level: str | None = None,
        of: str | None = None,
        over: str | None = None,
        family: str | None = None,
        spread: str | None = None,
        variable: str | None = None,
        skewed_ok: str | None = None,
    ) -> None:
        """Record one value. Raises immediately on a duplicate key or unformattable float.

        `same_as` names another key this one is the same quantity as, and G8 then fails if
        the two ever disagree. Worth using whenever a number has to appear under a second
        key — a headline figure repeated for an abstract, a value recomputed by a second
        script. G8 otherwise notices two keys only while they still *agree*, and goes quiet
        at the moment they diverge.

        A statistic that means nothing alone says what it belongs to, and G2 warns where a
        sentence quotes it without that:

            em.value("ror.p", 0.003, of="ror.point", family="secondary")
            em.value("female.pct", 52.1, digits=1, of="female.n", over="cohort.n")

        A p value names its estimate with `of`, and the family of tests it is one of with
        `family`; `correction()` says how the family is corrected, and G8 warns on a family
        of more than one with none declared. A share names its numerator with `of` and its
        denominator with `over`: "n/N (%)", not a percentage alone.

        A dispersion says which it is, a standard deviation or a standard error, and of what:

            em.value("age.sd", 12.3, digits=1, spread="sd", of="age.mean")

        G2 warns where the text labels it the other ("SE" beside a standard deviation).

        A mean names the variable of the data dictionary it is of with `variable`, and G15
        holds it and each SD of it to the variable's floor, its `range.min`: a mean less
        than twice its SD above the floor shows skewed data, which a median and an
        interquartile range describe better (Altman and Bland, BMJ 1996;313:1200, for a
        floor of 0; the Cochrane Handbook for Systematic Reviews of Interventions, version
        6.5.1, section 10.5.3, for another).
        `skewed_ok` gives the reason the mean (SD) is reported all the same:

            em.value("crp.mean", 5.1, digits=1, variable="crp",
                     skewed_ok="reported as the trial registered it; medians in Table S2")
        """
        if key in self._values:
            raise ValueError(f"{key!r} emitted twice by {self.script}")
        # Resolve the display string here rather than at read time, so the fragment is
        # self-describing: a figure script in any language reads one field and gets the
        # same string the prose will show. Failing here also puts the error in front of the
        # person who can fix it, while they are running the analysis.
        if isinstance(value, str):
            check_string_value(key, value, label=label)
        spec: dict = {"value": value, "display": _emitted_display(key, value, display, digits)}
        if label:
            spec["label"] = True
        if digits is not None:
            spec["digits"] = digits
        if unit is not None:
            spec["unit"] = unit
        if not quoted:
            spec["quoted"] = False
        if note is not None:
            spec["note"] = note
        if same_as is not None:
            if same_as == key:
                raise ValueError(f"{key!r} declares same_as itself")
            spec["same_as"] = same_as
        if bounds is not None:
            if bound not in ("low", "high"):
                raise ValueError(f"{key!r} declares bounds without bound='low' or 'high'")
            spec["bounds"] = bounds
            spec["bound"] = bound
            if level is not None:
                spec["level"] = level
        elif level is not None:
            raise ValueError(f"{key!r} declares a level without being a bound of anything")
        spec.update(_belongs(key, of, over, family))
        if spread is not None:
            if spread not in SPREADS:
                raise ValueError(f"{key!r}: spread is one of {', '.join(SPREADS)}, not {spread!r}")
            if over is not None or family is not None:
                raise ValueError(f"{key!r}: a spread names the estimate it is of with `of` alone")
            spec["spread"] = spread
        spec.update(_of_variable(key, variable, skewed_ok))
        self._values[key] = spec

    def correction(self, family: str, method: str, *, reason: str | None = None) -> None:
        """Declare how a family of p values is corrected for multiple comparisons.

            em.correction("secondary", "holm")
            em.correction("exploratory", "none", reason="hypothesis-generating, as stated")

        "none" is a declaration too, and needs its `reason`. Families are declared, never
        guessed: G8 warns on a family of more than one p value with no correction declared.
        """
        if not family or not method:
            raise ValueError("correction: a family and a method, both named")
        if family in self._corrections:
            raise ValueError(f"correction for {family!r} declared twice by {self.script}")
        if method.strip().lower() == "none" and not reason:
            raise ValueError(
                f"correction for {family!r}: 'none' is a decision, and needs its reason"
            )
        self._corrections[family] = {"method": method, **({"reason": reason} if reason else {})}

    def parameter(
        self,
        key: str,
        value: object,
        *,
        display: str | None = None,
        digits: int | None = None,
        unit: str | None = None,
        note: str | None = None,
    ) -> object:
        """Record a choice the analysis made, and hand it back for the analysis to use.

            alpha = em.parameter("alpha", 0.05)
            z = NormalDist().inv_cdf(1 - alpha / 2)

        Writes `param.alpha`, which the Methods quote as `{{results.param.alpha}}`. The value
        the prose states is then the value the code ran with: a threshold typed in the Methods
        passes G2 as a convention, and it stays a convention after the code has moved on to
        another one. G2 fails a Methods number that equals a declared parameter and is typed
        rather than bound.

        A float is written as it was typed unless `digits` or `display` says otherwise:
        a threshold is not rounded.

        Declared is not used. The script is read where the call stands, and the fragment
        records whether the value handed back is read again (`read`): `false` when it is
        thrown away or assigned to a name nothing reads, which G2 fails, and absent when the
        reading cannot tell. A read is not proof that the value changes a result. It can be
        read inside a `print` or in a branch that never runs, and nothing here looks.
        """
        if not _PARAMETER_KEY.fullmatch(key):
            raise ValueError(
                f"parameter {key!r}: a key is lowercase letters, digits and underscores, in "
                f"parts joined by dots, so that the Methods can bind it"
            )
        full = f"param.{key}"
        if isinstance(value, float) and display is None and digits is None:
            # Written as typed. A threshold is not a measurement to round: 0.025 to two
            # places is 0.03, a different test. Fifteen significant digits give back any
            # constant typed in the code, and are what the R emitter writes too.
            display = f"{value:.15g}"
        self.value(full, value, display=display, digits=digits, unit=unit, note=note)
        self._values[full]["role"] = "parameter"
        caller = sys._getframe(1)
        called_in = Path(caller.f_code.co_filename)
        elsewhere = called_in.resolve() != self.script
        read = parameter_read(called_in, caller.f_lineno, key, imported=elsewhere)
        if read is not None:
            self._values[full]["read"] = read
        return value

    def step(self, name: str) -> contextlib.AbstractContextManager[None]:
        """Mark the code a Methods claim describes, and record that it ran.

            with em.step("ci"):
                se = math.sqrt(1 / a + 1 / b + 1 / c + 1 / d)
                low = math.exp(math.log(ror) - z * se)

        The Methods point at it by ending the claim with `{{method.ci}}`, which prints
        nothing. The fragment records the lines of the block and a digest of its code, read
        as code: a comment or a re-wrapped line leaves the digest as it was. Functions the
        block calls that are defined in this script are part of the digest too; a function
        from a package is not followed. G9 compares the digest with the one recorded when a
        person last read the step against its claim.

        A step that never runs, in a branch not taken, is not recorded, so a claim pointing
        at it fails. The name must be written out in the `with` statement, where the script
        can be read for the block.
        """
        if not _STEP_NAME.fullmatch(name):
            raise ValueError(
                f"step {name!r}: a name is lowercase letters, digits and underscores, starting "
                f"with a letter, in parts joined by dots, so that the Methods can bind it"
            )
        caller = sys._getframe(1)
        script = Path(caller.f_code.co_filename)
        record = step_code(script, caller.f_lineno, name)
        if record is None and not script.is_file():
            # A notebook cell, or `python -c`: the name may well be written out.
            raise ValueError(
                f"step {name!r}: it was called from {script}, which is no file the block can "
                f"be read from; mark a step in a script, not in a notebook cell or `python -c`"
            )
        if record is None:
            raise ValueError(
                f"step {name!r}: no `with ....step({name!r}):` block was found in {script} "
                f"where it was called; write the name out in the `with` statement"
            )
        if self._steps.get(name, record) != record:
            raise ValueError(f"step {name!r} marks two different blocks of code")
        self._steps[name] = record
        return contextlib.nullcontext()

    def code_step(self, name: str, path: str | os.PathLike, function: str, *, at: str) -> None:
        """Mark code in another file of the project as a step, without running it.

            em.code_step("model.stacked", "code/analysis.py", "fit_stacked",
                         at="results-review8-v2")

        For results that came from an earlier run, pinned to its commit, which this script
        only renders again: a `step()` here would digest this script, and no Methods text could
        point at the code that fitted the models. `function` is a function or a class at the
        top level of the file, or a method through its class, `Model.fit`; not a range of
        lines, which an edit above them moves onto other code with nothing to say so. `path`
        is the file in the project, relative to its root.

        The step records what `step()` does, read from that file: the lines of the definition,
        a digest of it read as code, with the functions of the file it calls, and the file,
        the name and `at`, the commit or tag the results came from. The Methods point at it
        with `{{method.model.stacked}}`, and G9 holds it as any step. Where a git repository
        holds the file, the code at `at` must be the code in the working tree, or the step is
        refused: the Methods would show code that is not what produced the results. Where none
        does, as in the copy `manuscript-guard verify` runs, the file is read as it is and the
        step records that the commit was not checked.
        """
        if not _STEP_NAME.fullmatch(name):
            raise ValueError(
                f"step {name!r}: a name is lowercase letters, digits and underscores, starting "
                f"with a letter, in parts joined by dots, so that the Methods can bind it"
            )
        if not isinstance(function, str) or not _QUALNAME.fullmatch(function):
            raise ValueError(
                f"code step {name!r}: function {function!r} is not a name of Python code; name "
                "a function or a class, or a method as Class.method"
            )
        if not isinstance(at, str) or not at.strip() or at != at.strip() or at.startswith("-"):
            raise ValueError(
                f"code step {name!r}: at={at!r} is no commit or tag; name the commit or the "
                "results tag whose run produced the results"
            )
        given = Path(path)
        file = (given if given.is_absolute() else self.root / given).resolve()
        try:
            shown = file.relative_to(self.root).as_posix()
        except ValueError:
            raise ValueError(
                f"code step {name!r}: {path} is outside the project at {self.root}; the code a "
                "Methods text points at is code a reader of the project can open"
            ) from None
        if file.suffix.lower() != ".py":
            raise ValueError(
                f"code step {name!r}: {shown} is not a Python file; a code step reads a Python "
                "file as code (for an R analysis, mark the code with em$step() where it runs)"
            )
        try:
            source = file.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise ValueError(f"code step {name!r}: {shown} cannot be read: {exc}") from None
        record = definition_code(source, function)
        if record is None:
            raise ValueError(
                f"code step {name!r}: {shown} defines no {function}; name a function or a "
                "class at its top level, or a method as Class.method"
            )
        try:
            commit, unchecked = code_at(file, shown, function, at, record)
        except ValueError as exc:
            raise ValueError(f"code step {name!r}: {exc}") from None
        record.update({"file": shown, "function": function, "at": at})
        if commit:
            record["commit"] = commit
        else:
            record["unchecked"] = unchecked
        if self._steps.get(name, record) != record:
            raise ValueError(f"step {name!r} marks two different pieces of code")
        self._steps[name] = record

    def software(self, name: str) -> str:
        """Record the version of a piece of software this run used, as the run found it.

            em.software("python")         # writes software.python
            em.software("statsmodels")    # writes software.statsmodels

        The Methods quote it as `{{results.software.statsmodels}}`, so the version they name
        is the one that computed the results rather than the one installed when the sentence
        was written. A distribution the run never imported is refused: the Methods would name
        software that computed nothing.
        """
        if name.lower() == "python":
            version = platform.python_version()
        else:
            try:
                version = importlib.metadata.version(name)
            except importlib.metadata.PackageNotFoundError:
                raise ValueError(
                    f"software {name!r}: no installed distribution has that name"
                ) from None
            if not _imported(name):
                raise ValueError(
                    f"software {name!r}: version {version} is installed, but this run has not "
                    f"imported it, so it computed none of these results"
                )
        key = "software." + re.sub(r"[^a-z0-9_]", "_", name.lower())
        self.value(key, version, label=True)
        self._values[key]["role"] = "software"
        return version

    def dictionary(
        self, name: str, release: str | None = None, *, release_file: str | Path | None = None
    ) -> str:
        """Record a coding dictionary the analysis coded with, and its release.

            em.dictionary("MedDRA", release_file="data/MedAscii/meddra_release.asc")
            em.dictionary("WHODrug", "Global B3 March 2025", release_file="data/whodrug.txt")
            em.dictionary("ICD-10", "2019")

        Writes `dictionary.meddra`, which the Methods quote as
        `{{results.dictionary.meddra}}`, so the release they name is the one the events were
        coded with. A file named is the dictionary's own, as the analysis has it: it is
        digested as an input, so a new release is a change G1 sees. MedDRA's ASCII release
        carries its version in `meddra_release.asc`, the first of the `$`-separated fields of
        its first line, and it is read from there; for any other dictionary the release is
        given, and given with that file too it has to agree with it.
        """
        if not re.search(r"[A-Za-z]", name):
            raise ValueError(f"dictionary {name!r}: a dictionary is named by its name")
        if release is not None and not isinstance(release, str):
            # A number has no digits of its own: 27.0 is "27" in R and "27.0" here.
            raise ValueError(
                f"dictionary {name!r}: give the release as text, as the dictionary writes it "
                f"(\"27.0\", not 27.0)"
            )
        read = None
        if release_file is not None:
            path = Path(release_file)
            if not path.is_absolute() and self.root is not None:
                path = self.root / path
            if not path.is_file():
                raise FileNotFoundError(f"dictionary {name!r}: no file {path}")
            if path.name.lower() == "meddra_release.asc":
                read = _meddra_release(path)
            self.add_input(release_file)
        given = None if release is None else " ".join(str(release).split())
        if given is not None and read is not None and given != read:
            raise ValueError(
                f"dictionary {name!r}: release {given!r} was given, and {path.name} says "
                f"{read!r}"
            )
        version = read or given
        if not version:
            raise ValueError(
                f"dictionary {name!r}: give its release, or the file that states it"
            )
        key = "dictionary." + re.sub(r"[^a-z0-9_]", "_", name.lower())
        self.value(key, version, label=True)
        self._values[key]["role"] = "dictionary"
        return version

    def dataset(
        self,
        name: str,
        path: str | Path | list[str | Path] | tuple[str | Path, ...],
        *,
        extracted: str | None = None,
        fingerprint: str | None = None,
        covers: tuple[str | None, str | None] | None = None,
        version: str | None = None,
        dates: object = None,
        restricted: bool = False,
        synthetic: bool = False,
    ) -> None:
        """Declare the data the analysis read by what identifies them: the date they were
        extracted or downloaded, the period they cover, and the source's version where it
        has one.

            em.dataset("vigibase", "data/vigibase.csv", extracted="2024-03-01",
                       covers=("1968", "2023-12-31"), fingerprint="3f9a1c2b7e4d5a60")

        Writes `dataset.vigibase.extracted`, `.covers_from`, `.covers_to`, and `.version`
        where one is given, which the Methods quote: "extracted on
        {{results.dataset.vigibase.extracted}}". Dates are ISO 8601 to a year, a month or a
        day, printed in the English paper.yaml declares. The name is the source's id in
        `design/data_sources.yaml` where the project keeps one.

        Many databases have one version, or none a user can name. What identifies the data
        is then the extraction date and the file, so `fingerprint` pins the one to the other:
        twelve or more characters from the start of the file's digest, as G1 records it or
        as `sha256sum` prints it, or for several files the digest `datasets.dataset_digest`
        names. A run on another file is refused, so that data extracted again cannot go out
        under the old date, and the refusal gives the digest to pin.

        `dates` is the data's own dates, a column of them: none may lie wholly outside
        `covers`, or after the extraction. The files are declared as inputs, as `add_input`
        declares them, `restricted` and `synthetic` as there.
        """
        if not isinstance(name, str) or not DATASET_NAME.fullmatch(name):
            raise ValueError(
                f"dataset {name!r}: a name is lowercase letters, digits, hyphens and "
                f"underscores, as design/data_sources.yaml names a source"
            )
        taken = {slug(other): other for other in self._datasets}
        if slug(name) in taken:
            raise ValueError(
                f"dataset {name!r}: {taken[slug(name)]!r} is already declared by "
                f"{self.script}, under the same keys"
            )
        given = [path] if isinstance(path, (str, Path)) else list(path)
        if not given:
            raise ValueError(f"dataset {name!r}: name the file or files the data are in")
        assert self.root is not None
        files: list[tuple[str, Path]] = []
        for raw in given:
            full = self._read_at(raw)
            if not full.is_file():
                raise FileNotFoundError(f"dataset {name!r}: no file {full}")
            rel = self._input_path(raw)
            # A file named twice, however it is spelt, is one file of the data (rounds 1
            # and 2 of #392).
            if rel not in {done for done, _full in files}:
                files.append((rel, full))
        whole = dataset_digest([(rel, input_digest(full)) for rel, full in files])
        # One file is also known by its bytes as they are, which `sha256sum` prints.
        accepted = {whole} | ({sha256_of(files[0][1])} if len(files) == 1 else set())
        what = files[0][0] if len(files) == 1 else f"the {len(files)} files"
        stated = declare(name, extracted=extracted, covers=covers, version=version,
                         dates=dates)  # fmt: skip
        pin = pin_of(name, fingerprint, whole, accepted, what, stated.extracted.iso)
        for _rel, full in files:
            self.add_input(full, restricted=restricted, synthetic=synthetic)
        english = self._english()
        for part, value, display in stated.values(english):
            key = f"dataset.{slug(name)}.{part}"
            self.value(key, value, display=display, label=True)
            self._values[key]["role"] = "dataset"
        self._datasets[name] = stated.record([rel for rel, _full in files], pin)

    def _english(self) -> str | None:
        """The English paper.yaml declares, and None where it declares none or cannot be
        read: a date is then printed day, month, year, and the build gives the document no
        region (Basile, 2026-10-23)."""
        try:
            from manuscript_guard.contracts import load_project

            project, _report = load_project(self.root)
            return project.english_variant
        except Exception:  # noqa: BLE001 - a half-configured project must not stop an analysis
            return None

    def variable(
        self,
        name: str,
        kind: str,
        *,
        label: str,
        levels: list | None = None,
        reference: object = None,
        unit: str | None = None,
        values: object = None,
    ) -> None:
        """Declare a variable a model uses, with the kind it is meant to be.

            em.variable("age_group", "categorical", label="age group",
                        levels=["18-44", "45-64", "65-74", "75+"], reference="18-44",
                        values=data["age_group"])

        `kind` is one of binary, categorical, ordinal, continuous or count. The data cannot
        say which: an ordinal grade and a nominal code are both integers. G15 compares the
        kind with how each model entered the variable, and `values`, when given, with what
        the data hold: the levels observed, how many distinct values, how many missing.
        """
        if kind not in VARIABLE_KINDS:
            raise ValueError(f"variable {name!r}: kind is one of {', '.join(VARIABLE_KINDS)}")
        if name in self._variables:
            raise ValueError(f"variable {name!r} declared twice by {self.script}")
        entry: dict = {"kind": kind, "label": label}
        if levels is not None:
            entry["levels"] = [_level(level) for level in levels]
        if reference is not None:
            entry["reference"] = _level(reference)
            if levels is not None and entry["reference"] not in entry["levels"]:
                raise ValueError(f"variable {name!r}: reference {reference!r} is not a level")
        if unit is not None:
            entry["unit"] = unit
        if values is not None:
            entry["observed"] = _observed(values, kind)
        self._variables[name] = entry

    def check_data(
        self,
        data: object,
        *,
        dataset: str | None = None,
        computed: Mapping[str, object] | None = None,
    ) -> dict[str, list[int]]:
        """Check a table the analysis read against the data dictionary, and emit each count.

            reports = pandas.read_csv("data/reports.csv")
            flags = em.check_data(reports, computed={"no_pregnant_men": pregnant & male})
            reports = reports.drop(reports.index[flags["age.out_of_range"]])

        Each variable of `design/data_dictionary.yaml` the table has a column for is checked
        as its entry says, and each count is emitted under `quality.`: `quality.rows`, then
        `quality.<variable>.<check>` (missing, wrong_type, out_of_range, not_allowed,
        not_matching, outside_period, not_applicable, the ones its entry asks for), and
        `quality.rule.<rule>` for each rule over variables of this table and each computed
        rule given, with the rows that break it as one truth value for each row. A dictionary
        that lists datasets is checked one dataset at a time (`dataset="reports"`, counting
        rows under `quality.rows.reports`). Counts only: no value leaves the script.

        The Methods bind them: "{{results.quality.age.out_of_range}} reports gave an
        impossible age and were left out". A count below the data custodian's minimum
        (`paper.yaml`, `custodian.minimum_cell_count`) is printed "<5", and none is a result
        the manuscript must quote. The dictionary is an input of the run, so G1 says when it
        changed after the counts were made.

        Returns, for each count but the rows', the places of the rows it counted, from
        nought, for the script to leave out the ones it means to.
        """
        from manuscript_guard import quality

        assert self.root is not None
        spec = quality.read_dictionary(self.root)
        rows, counts = quality.check(spec, data, dataset=dataset, computed=computed)
        minimum = quality.minimum_cell_count(self.root)
        self.add_input(quality.DICTIONARY)
        whole = quality.PREFIX + quality.rows_key(dataset)
        self.value(whole, rows, display=quality.held_back(rows, minimum), quoted=False)
        for count in counts:
            shown = quality.held_back(count.value, minimum)
            self.value(quality.PREFIX + count.key, count.value, display=shown, quoted=False)
        return {count.key: list(count.rows) for count in counts}

    def profile(
        self,
        data: object,
        *,
        name: str,
        read_as: Mapping[str, object] | None = None,
        dataset: str | None = None,
    ) -> Path:
        """Write the profile of a file of the vault, for its synthetic copy.

            with open(folder / "cohort.csv", newline="", encoding="utf-8") as handle:
                em.profile(list(csv.DictReader(handle)), name="cohort.csv",
                           read_as={"header_of": folder / "cohort.csv"})

        `name` is the file's label in the vault. The profile goes to
        `profiles/data/<name>.profile.json`: each column's type (the data dictionary's where
        it has the column), its missing values, and its levels or the centiles of its values,
        every count below the custodian's minimum (`paper.yaml`,
        `custodian.minimum_cell_count`) held back, and no centile that is the smallest or
        largest value (`vault/profile.py`). At a minimum of 1 nothing is held back, and with
        few rows the centiles, mean and SD together can give the ends back. `read_as` says
        how the file was read, for the copy to be written alike: `delimiter`, `decimal`,
        `encoding`, `quoting` ("minimal" or "all"), `newline`, `dates` (a column's name to its
        format, of %Y %m %d %H %M %S), and `header_of`, the file whose header line is read for
        the delimiter, a byte-order mark and the line ending. A byte-order mark before the
        first column's name is taken off it and recorded. `dataset` is the dictionary's
        dataset the table is, recorded too. A table of fewer rows than the minimum is
        refused. Run under `vault run`, the profile leaves the vault only when a person
        releases it; `vault synthesize` then draws the copy from it.
        """
        from manuscript_guard.vault import profile as profiling

        assert self.root is not None
        minimum = profiling.minimum_of(self.root)
        document = profiling.profile(
            data, name=name, minimum=minimum, dictionary=profiling.dictionary_of(self.root),
            dataset=dataset, read_as=read_as,
        )  # fmt: skip
        return profiling.write(self.root, document)

    def model(
        self,
        key: str,
        fit: object,
        *,
        name: str,
        description: str | None = None,
        unit: str | None = None,
    ) -> None:
        """Record a fitted model as the fit itself describes it.

            fit = smf.glm("hepatic ~ exposed + C(age_group)", data,
                          family=sm.families.Binomial()).fit()
            em.model("adjusted", fit, name="Adjusted model",
                     description="The primary analysis: the crude ratio, adjusted for age group.")

        Read from the fit, not described: the engine, family and link, the formula, each term
        with how every variable entered it (as a number, or as categories with their levels
        and reference), the rows used and dropped, the events of a binary outcome, by level of
        each categorical term, and whether the fit converged. For grouped data, an outcome
        of two columns of counts, the events are those of the table and its trials are
        recorded beside them. `name` is what the paper calls the model and `description`
        what it is for, which no fit can say.

        The statsmodels formula API is read. A fit it cannot read is refused rather than
        guessed at.

        `unit` names the column of the data whose values the rows belong to, when a unit
        can have more than one row: a patient seen at several visits, a site with many
        patients. The card counts the units among the rows used, and G15 warns where there
        are more rows than units and the fit is neither cluster-robust nor mixed.
        """
        if not _TABLE_SAFE_KEY.fullmatch(key):
            raise ValueError(
                f"model {key!r}: a key is lowercase letters, digits and underscores, so that its "
                f"values and its table can be bound"
            )
        if key in self._models:
            raise ValueError(f"model {key!r} recorded twice by {self.script}")
        card = read_statsmodels(fit, unit)
        card["name"] = name
        if description is not None:
            card["description"] = description
        self._models[key] = card

    def interval(
        self,
        key: str,
        point: float | None = None,
        low: float | None = None,
        high: float | None = None,
        *,
        level: str | None = None,
        digits: int | None = None,
        unit: str | None = None,
        quoted: bool = True,
    ) -> None:
        """Publish an estimate and its interval as one thing.

            em.interval("ror", 3.8439, 2.1032, 7.0210, digits=2)

        Writes `ror.point`, `ror.ci_low` and `ror.ci_high`, checks that the bounds really do
        bracket the estimate, and records which end each bound is.

        That last part is the point. Three keys named point, ci_low and ci_high are three
        unrelated numbers as far as any check is concerned, so
        `{{results.ror.ci_high}} to {{results.ror.ci_low}}` resolved cleanly, passed every
        gate, and printed "3.84 (95% CI 7.02 to 2.10)". The table path has refused a typed
        composite cell since round two because "a point estimate and its bounds can be
        transposed and still pass"; prose had no equivalent, and for a paper whose result is
        one ratio and one interval that is the sentence that matters.

        A second interval on the same estimate — a 90% CI beside the 95%, or a credibility
        interval beside a frequentist one — is named by its `level`:

            em.interval("ror", 3.8439, 2.1032, 7.0210, digits=2)
            em.interval("ror", low=2.5104, high=5.8722, level="90%", digits=2)

        which writes `ror.ci90_low` and `ror.ci90_high` and leaves `ror.point` alone. The
        first interval's level is the emitter's `ci_level`, recorded on its bounds without
        naming them. Omit
        `point` and it must already exist: re-emitting the estimate under a second key is
        what `same_as` is for, and two keys holding one number is the thing G8 is watching
        for. The bounds of each level are checked against the estimate and against each
        other, and never across levels — a 90% interval nested inside a 95% one is correct,
        not a contradiction.
        """
        if low is None or high is None:
            raise DisplayError(f"{key}: an interval needs both `low` and `high`")

        point_key = f"{key}.point"
        given = point is not None
        if not given:
            if point_key not in self._values:
                raise DisplayError(
                    f"{key}: no `point` given and {point_key} has not been emitted. Publish "
                    f"the estimate with its first interval, then add further levels"
                )
            point = self._values[point_key]["value"]

        # Every part is read before any key is written, so that a refusal leaves nothing
        # behind: the estimate was written first, and a script that caught a refused bound
        # and called again was told "'ror.point' emitted twice" (round 1 of #812).
        stem = f"ci{_level_slug(level)}" if level else "ci"
        parts = [(point_key, point)] if given else []
        parts += [(f"{key}.{stem}_low", low), (f"{key}.{stem}_high", high)]
        for part_key, part in parts:
            # Before the bracket: a NaN brackets nothing, and the refusal said the
            # arguments were in the wrong order.
            problem = missing_problem(part)
            if problem is not None:
                raise missing_refusal(part_key, problem, point=point_key)
            if part_key in self._values:
                raise ValueError(f"{part_key!r} emitted twice by {self.script}")
        if not low <= point <= high:
            raise DisplayError(
                f"{key}: the interval does not bracket the estimate — {low!r} to {high!r} "
                f"around {point!r}. Check the order of the arguments"
            )
        for part_key, part in parts:
            derive_display(part_key, part, None, digits)

        if given:
            self.value(point_key, point, digits=digits, unit=unit, quoted=quoted)
        for end, bound in ((low, "low"), (high, "high")):
            self.value(
                f"{key}.{stem}_{bound}", end, digits=digits, unit=unit, quoted=quoted,
                bounds=point_key, bound=bound, level=level or self.ci_level,
            )

    def control(
        self,
        key: str,
        estimate: float,
        lower: float,
        upper: float,
        *,
        inputs: list[str | Path] | None = None,
        digits: int | None = None,
    ) -> None:
        """Publish a control: data simulated with a known effect, a positive control or a
        negative control, put through the analysis that gives the result it stands beside.

            em.control("control.headache", 1.04, 0.81, 1.33, digits=2)

        Written by the script that writes that result, as the plan's `of` names it, and
        judged by G12 against the rule the plan declares for it. It publishes the estimate
        and its interval as `interval()` does, `<key>.point`, `<key>.ci_low` and
        `<key>.ci_high`, quoted, so that the manuscript reports it as any result.

        `inputs` names the files a simulated control reads, if it reads any: each is an
        input of the run, declared synthetic and marked as this control's, so that G1 does
        not take the run's other results to come from synthetic data. A positive or a
        negative control reads the study's data, declared as any input is, and names none.
        """
        if not _RESULT_KEY.fullmatch(key):
            raise ValueError(f"control {key!r}: a key is lower case, digits and underscores, "
                             "joined by dots")  # fmt: skip
        if key in self._controls:
            raise DisplayError(f"control {key}: it is emitted once")
        named = []
        for path in inputs or ():
            recorded = self._input_path(path)
            if recorded in {seen for _given, seen in named}:
                # One file named twice, or spelt two ways, is one input (round 2 of #599).
                continue
            owner = self._control_inputs.get(recorded)
            if owner is not None or recorded in self._recorded:
                raise DisplayError(
                    f"control {key}: {recorded} is "
                    + (f"control {owner}'s data" if owner else "an input of the run")
                    + "; a control's inputs are its own, read by nothing else in the run"
                )
            named.append((path, recorded))
        self.interval(key, estimate, lower, upper, digits=digits)
        for path, recorded in named:
            self._control_inputs[recorded] = key
            self.add_input(path, synthetic=True)
        self._controls[key] = {"inputs": [recorded for _path, recorded in named]}

    def table(
        self,
        key: str,
        columns: list[str],
        rows: list[list[object]],
        *,
        caption: str | Composed | float | None = None,
        align: list[str] | None = None,
        quoted: bool = True,
        digits: int | dict[int, int] | None = None,
    ) -> None:
        """Record a table. Cells are formatted here rather than in the manuscript.

        Tables are emitted rather than written because a hand-typed table is the single
        most reliable place for a stale number to survive: it is long, it is boring to
        re-read, and nobody diffs it.

        A numeric cell must be a number, and it is formatted by the same rules as
        `value()` — pass a float and you must say how to round it. What is refused is a
        *numeric string*: `"9999"` typed into a cell was previously passed through `str()`
        and compared to nothing at all, so "tables are emitted, not written" was satisfied
        by *calling* the emitter while the numbers were still typed by hand. Text cells
        (labels, group names, "n/a") are unaffected.

        The caption and the column headers take what a cell takes, so a count goes into
        either as `em.cell("Reports by group, of {} in all.", n)`. A `{{...}}` binding in any
        of them is refused: bindings are resolved in the prose, not in emitted text, and one
        left in a caption would print as braces.
        """
        if key in self._tables:
            raise ValueError(f"table {key!r} emitted twice by {self.script}")
        width = len(columns)
        for index, row in enumerate(rows):
            if len(row) != width:
                raise ValueError(
                    f"table {key!r}: row {index} has {len(row)} cells, header has {width}"
                )
        spec: dict = {
            # Headers go through `_cell` too. "Exposed (n = 412)" is where a group size is
            # normally written, and a header was `list[str]`, so the only way to put the
            # count there was to type it — which the header check then refused, leaving no
            # way to write an ordinary table header at all. Passing a `Composed` used to
            # fail with "'Composed' object is not iterable" three frames away.
            "columns": [
                _cell(
                    key, HEADER_ROW, column, text, None, self._computed, self._composed,
                    self._literals, self._parts,
                    self._verbatim,
                )
                for column, text in enumerate(columns)
            ],
            "rows": [
                [
                    _cell(
                        key, index, column, cell, digits, self._computed, self._composed,
                        self._literals, self._parts,
                        self._verbatim,
                    )
                    for column, cell in enumerate(row)
                ]
                for index, row in enumerate(rows)
            ],
        }
        if caption is not None:
            # The caption goes through `_cell` for the reason the headers do. Stored raw, a
            # count in it could only be typed, which the caption check refused, and a
            # `Composed` failed with "'Composed' object is not iterable". A study met both
            # and its only way out was to move the sentence into the prose. The fragment
            # keeps the rendered text, so the build and every gate reading a caption see the
            # words as printed; the `composed` entry is what lets G2 rebuild them.
            spec["caption"] = _cell(
                key, CAPTION_ROW, CAPTION_COLUMN, caption, None, self._computed,
                self._composed, self._literals, self._parts, self._verbatim,
            )
        if align is not None:
            if len(align) != width:
                raise ValueError(f"table {key!r}: align has {len(align)} entries, need {width}")
            spec["align"] = list(align)
        if not quoted:
            spec["quoted"] = False
        self._tables[key] = spec

    def code_list(
        self,
        key: str,
        entries: list[dict],
        *,
        caption: str | Composed | None = None,
        columns: tuple[str, str, str] = ("Concept", "Coding system", "Codes"),
    ) -> None:
        """The table of codes RECORD 6.1 asks for, built from the lists the analysis used.

            em.code_list("outcome_codes", [
                {"concept": "Hepatic injury", "system": "ICD-10",
                 "codes": ["K71.0", "K71.1", "K71.9"]},
                {"concept": "Hepatic injury", "system": "MedDRA PT",
                 "codes": ["10019663", "10019708"]},
            ])

        RECORD 6.1 requires the code lists to be published, and this toolkit made that
        impossible: a cell reading "10019663, 10019708" was refused as "a number written as
        text", and even spelled out one code per row the numeric codes would not classify,
        because the system that names them is in the next column and the check reads one
        cell at a time. A reporting guideline the toolkit ships could not be complied with
        using the toolkit.

        Passing the codes as a list rather than a string is what makes them traceable: the
        emitter joins them, so the cell is its output rather than the script's prose, and
        the same list is available to the analysis that selected on it. A code list is a
        definition, not a measurement — nothing upstream to check it against — so what is
        worth guaranteeing is that the paper prints the list the code actually used.
        """
        rows: list[list[object]] = []
        structured = []
        for index, entry in enumerate(entries):
            missing = {"concept", "system", "codes"} - set(entry)
            if missing:
                raise DisplayError(
                    f"code list {key!r} entry {index}: missing {', '.join(sorted(missing))}"
                )
            codes = [str(code) for code in entry["codes"]]
            if not codes:
                raise DisplayError(
                    f"code list {key!r} entry {index}: no codes. An empty list published as a "
                    f"definition says the concept matched nothing, which is a finding, not a "
                    f"formatting choice"
                )
            rows.append([str(entry["concept"]), str(entry["system"]), _Verbatim(", ".join(codes))])
            structured.append(
                {"concept": str(entry["concept"]), "system": str(entry["system"]), "codes": codes}
            )

        self.table(key, list(columns), rows, caption=caption)
        self._code_lists[key] = structured

    def relation(self, kind: str, key: str, of: list[str], *, scale: float | None = None) -> None:
        """Declare arithmetic between results, which G8 then holds them to.

            em.relation("sum", "cohort.n", ["cohort.n_men", "cohort.n_women"])
            em.relation("difference", "risk.difference", ["risk.treated", "risk.control"])
            em.relation("ratio", "rate.per_1000", ["events.n", "person_years"], scale=1000)
            em.relation("at_most", "case.n_cases", ["cohort.n_reports"])
            em.relation("in_order", "cohort.period_start", ["cohort.period_end"])

        A sum is the key equal to the sum of the others; a difference the first less the
        second; a ratio the first over the second, times `scale`; `at_most` the key no more
        than the other; `in_order` the key not after the other, dates or numbers. The keys may
        be another script's: G8 reads every fragment together. A relation the values break
        fails; one their displays break by more than their rounding allows is a warning.
        """
        if kind not in RELATIONS:
            raise ValueError(f"relation {key!r}: the kinds are {', '.join(RELATIONS)}")
        # One key given as a string was read as its letters, "cohort.n" as eight keys
        # (round 1 of #293); and a key that is none of the results' is refused here, not
        # at `write`.
        if isinstance(of, (str, bytes)):
            raise ValueError(f"relation {key!r}: `of` is a list of keys, [{of!r}] for one")
        of = list(of)
        for name in (key, *of):
            if not isinstance(name, str) or not _RESULT_KEY.fullmatch(name):
                raise ValueError(f"relation {key!r}: {name!r} is no results key")
        expected = RELATIONS[kind]
        if expected and len(of) != expected:
            raise ValueError(f"relation {key!r}: a {kind} is of {expected} key(s), not {len(of)}")
        if not of:
            raise ValueError(f"relation {key!r}: a {kind} is of at least one key")
        if scale is not None and kind != "ratio":
            raise ValueError(f"relation {key!r}: only a ratio has a scale")
        if scale is not None and (
            isinstance(scale, bool)
            or not isinstance(scale, (int, float))
            or not 0 < scale < float("inf")
        ):
            raise ValueError(f"relation {key!r}: a ratio's scale is a positive number")
        entry: dict = {"kind": kind, "key": key, "of": [str(name) for name in of]}
        if scale is not None:
            entry["scale"] = scale
        self._relations.append(entry)

    def flow(
        self,
        key: str,
        stages: dict[str, int],
        exclusions: list[dict[str, int]],
        *,
        arms: dict[str, int] | None = None,
        overlapping: bool | list[int] = False,
        quoted: bool = True,
    ) -> None:
        """Record a flow of participants or records, every count a result of its own.

            em.flow("consort",
                    stages={"Assessed for eligibility": 412, "Randomised": 300},
                    exclusions=[{"Not meeting criteria": 87, "Declined": 25}],
                    arms={"Drug": 151, "Placebo": 149})

        `exclusions` holds, for each step from one stage to the next, the reasons and their
        counts. Each stage less its exclusions is the next stage, and the arms sum to the
        last stage. Where one record can be excluded for several reasons, `overlapping`
        names the steps where that happens, `[3]` for the step from stage 3 to stage 4, or
        is True for every step: their reasons may then sum to more than the step removed,
        and the stages must still agree. `quoted=False` writes every count as an
        intermediate, drawn by a figure and not quoted, as `value` does. The counts are written as
        `flow.<key>.stage.<n>`, `flow.<key>.excluded.<n>.<m>` and `flow.<key>.arm.<n>`, to be
        bound in the text and drawn by a figure script from the results; a count that breaks
        the arithmetic is refused here, as G8 refuses it on disk.
        """
        if not _TABLE_SAFE_KEY.fullmatch(key):
            raise ValueError(f"flow {key!r}: a key is lowercase letters, digits and underscores")
        if key in self._flows:
            raise ValueError(f"flow {key!r} recorded twice by {self.script}")
        if len(stages) < 2 or len(exclusions) != len(stages) - 1:
            raise ValueError(
                f"flow {key!r}: {len(stages)} stage(s) need {max(len(stages) - 1, 1)} set(s) of "
                f"exclusions, one for each step, and there are {len(exclusions)}"
            )
        counts = [*stages.values(), *(n for step in exclusions for n in step.values()),
                  *(arms or {}).values()]  # fmt: skip
        if any(not _whole_number(n) or n < 0 for n in counts):
            raise ValueError(f"flow {key!r}: every count is a whole number, none below 0")
        # NumPy's whole numbers as Python's, as R takes any whole numeric (round 2 of #293).
        stages = {label: int(n) for label, n in stages.items()}
        exclusions = [{reason: int(n) for reason, n in step.items()} for step in exclusions]
        arms = {label: int(n) for label, n in arms.items()} if arms else arms
        overlapping = _overlapping(key, overlapping, len(stages) - 1)
        problem = flow_problem(list(stages.values()),
                               [list(step.values()) for step in exclusions],
                               list((arms or {}).values()), overlapping)  # fmt: skip
        if problem:
            raise ValueError(f"flow {key!r}: {problem}")
        record: dict = {"stages": [], "exclusions": [], "overlapping": overlapping}
        for n, (label, count) in enumerate(stages.items(), 1):
            self.value(f"flow.{key}.stage.{n}", count, quoted=quoted)
            record["stages"].append({"label": label, "key": f"flow.{key}.stage.{n}"})
        for n, step in enumerate(exclusions, 1):
            reasons = []
            for m, (reason, count) in enumerate(step.items(), 1):
                self.value(f"flow.{key}.excluded.{n}.{m}", count, quoted=quoted)
                reasons.append({"reason": reason, "key": f"flow.{key}.excluded.{n}.{m}"})
            record["exclusions"].append(reasons)
        if arms:
            record["arms"] = []
            for n, (label, count) in enumerate(arms.items(), 1):
                self.value(f"flow.{key}.arm.{n}", count, quoted=quoted)
                record["arms"].append({"label": label, "key": f"flow.{key}.arm.{n}"})
        self._flows[key] = record

    def add_input(
        self, path: str | Path, *, restricted: bool = False, synthetic: bool = False
    ) -> None:
        """Declare a data file the analysis read. `restricted` says the data custodian
        forbids it leaving their hands: G1 then fails while git tracks it. `synthetic` says it
        is not the real data, a simulation, a dummy extract or a test fixture: G1 then says
        so of every result the manuscript quotes from this run, and fails at submission."""
        recorded = self._input_path(path)
        if recorded not in self._recorded:
            self._recorded.add(recorded)
            self.inputs.append(path)
        elif recorded in self._control_inputs:
            # Declared synthetic again, it kept the control's mark, and G1 read the run's own
            # data as the control's (round 1 of the PR).
            raise DisplayError(f"{recorded} is control {self._control_inputs[recorded]}'s data; "
                               "a control's inputs are its own, read by nothing else in the "
                               "run")  # fmt: skip
        if restricted:
            self._restricted.add(recorded)
        if synthetic:
            self._synthetic.add(recorded)

    def vault_input(self, label: str) -> Path:
        """The path to read a file of the vault at, declared as read. The script never knows
        where the data are.

        Under a run on the real data, where `vault run` sets MANUSCRIPT_GUARD_VAULT to the
        vault's folder, it is the real file: declared restricted, and recorded as
        `vault:<label>` with its digests, never with where it is, so that G1 holds it to the
        digests `design/vault.yaml` registers. Otherwise it is the synthetic copy,
        `data/synthetic/<label>`, declared synthetic, and refused where there is none."""
        from manuscript_guard.vault import RUN_VARIABLE, SYNTHETIC, VARIABLE, checked_label

        label = checked_label(label)
        folder = os.environ.get(VARIABLE)
        if folder:
            path = Path(folder).joinpath(*label.split("/"))
            if not path.is_file():
                raise FileNotFoundError(f"vault:{label} is not in the vault's folder: is it "
                                        "the label design/vault.yaml registers?")  # fmt: skip
            self._vault[label] = path
            self._vault_run = os.environ.get(RUN_VARIABLE) or None
            return path
        assert self.root is not None
        path = self.root.joinpath(*SYNTHETIC.parts, *label.split("/"))
        if not path.is_file():
            raise FileNotFoundError(
                f"{SYNTHETIC}/{label} is not there: the analysis runs on a synthetic copy "
                f"outside a vault run. Make one with `manuscript-guard vault synthesize`, from "
                f"the released profile, or put one there yourself"
            )
        self.add_input(path, synthetic=True)
        return path

    def _read_at(self, path: str | Path) -> Path:
        """Where an input is read: as written, from the project root where it is relative."""
        assert self.root is not None
        given = Path(path).expanduser()
        return given if given.is_absolute() else self.root / given

    def _input_path(self, path: str | Path) -> str:
        """The path an input is recorded under: from the project root, with "." and ".."
        collapsed as text, so that one file spelt two ways is one input (the review of
        76880fc3, #392). No link is followed: a git-annex input is a link into .git/annex,
        and its own path is the one that names it. Where the path as written leaves the
        project, as one written through a link to it does (a home folder that is a link,
        on a cluster), the folder it is in is resolved, as the root is, and the name kept
        (round 1 of #409). R's `mg_input_path` is the same."""
        assert self.root is not None
        written = self._read_at(path)
        recorded = _from_root(written, self.root)
        if not _outside(recorded):
            return recorded
        inside = _from_root(Path(os.path.realpath(written.parent)) / written.name, self.root)
        return recorded if _outside(inside) else inside

    def _provenance(self) -> dict:
        root = self.root
        assert root is not None
        inputs = []
        # Each file once, digested where the analysis read it.
        reads: dict[str, Path] = {}
        for raw in self.inputs:
            reads.setdefault(self._input_path(raw), self._read_at(raw))
        for recorded, path in reads.items():
            if not path.exists():
                raise FileNotFoundError(f"declared input does not exist: {path}")
            inputs.append(
                {
                    "path": recorded,
                    "sha256": input_digest(path),
                    # The bytes as they are, which a Git LFS or git-annex pointer names the
                    # content by, so G1 can tell an input that is not fetched (item 35).
                    "raw_sha256": sha256_of(path),
                    "bytes": path.stat().st_size,
                    **({"restricted": True} if recorded in self._restricted else {}),
                    **({"synthetic": True} if recorded in self._synthetic else {}),
                    # A simulated control's own data: synthetic, and no taint on the rest.
                    **({"control": self._control_inputs[recorded]}
                       if recorded in self._control_inputs else {}),  # fmt: skip
                }
            )
        # Each file of the vault by its label, never by where the folder is. Every one is
        # restricted: the data stay in the custodian's hands.
        for label, path in self._vault.items():
            inputs.append({"path": f"vault:{label}", "sha256": input_digest(path),
                           "raw_sha256": sha256_of(path), "bytes": path.stat().st_size,
                           "restricted": True, "vault": True})  # fmt: skip

        sha = _git(root, "rev-parse", "HEAD")
        status = _git(root, "status", "--porcelain")
        vcs: dict = {}
        if sha:
            vcs["sha"] = sha
            vcs["dirty"] = bool(status)
            branch = _git(root, "rev-parse", "--abbrev-ref", "HEAD")
            if branch:
                vcs["branch"] = branch

        return {
            "generated_by": str(Path(self.script).relative_to(root)).replace("\\", "/"),
            # The script's own digest. G1 compared modification times to decide whether an
            # analysis had changed since it last wrote — and an mtime is set by `touch`, so
            # editing the script and stamping the fragment forward made the edit invisible.
            # G1's own docstring says hashes are used "because timestamps lie"; that was
            # true of the inputs and not of the code that read them.
            "generated_by_sha256": source_digest(Path(self.script)),
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "tool": {"name": "manuscript-guard", "version": __version__},
            "vcs": vcs,
            "inputs": inputs,
            # The packages the analysis ran with, as the project's lockfiles pin them. G1
            # says when one changed after these results were written, with its line endings
            # left out (`lockfile_digest`).
            "environment": [
                {
                    "path": str(path.relative_to(root)).replace("\\", "/"),
                    "sha256": lockfile_digest(path),
                }
                for path in lockfiles(root)
            ],
            "session": {
                "language": "Python",
                "version": sys.version.split()[0],
                "platform": platform.platform(),
            },
            # The run on the real data these results came from, and whether a person has
            # released them: `vault release` says so, and G1 holds the fragment to its record.
            **({"vault": {"run": self._vault_run, "released": False}} if self._vault else {}),
        }

    def document(self) -> dict:
        self._check_composite_cells()
        document = {
            "schema": SCHEMA,
            "provenance": self._provenance(),
            "values": dict(self._values),
        }
        if self._tables:
            document["tables"] = {
                key: {**spec, **self._composition_of(key)} for key, spec in self._tables.items()
            }
        if self._code_lists:
            # Beside the table that prints them, not instead of it. The table is what
            # RECORD 6.1 asks the reader for; the list is what a later check, or the next
            # study reusing the definition, actually wants.
            document["code_lists"] = dict(self._code_lists)
        if self._variables:
            document["variables"] = dict(self._variables)
        if self._models:
            document["models"] = dict(self._models)
        if self._steps:
            document["steps"] = dict(self._steps)
        if self._relations:
            document["relations"] = list(self._relations)
        if self._flows:
            document["flows"] = dict(self._flows)
        if self._corrections:
            document["corrections"] = dict(self._corrections)
        if self._datasets:
            document["datasets"] = dict(self._datasets)
        if self._controls:
            document["controls"] = {key: dict(spec) for key, spec in self._controls.items()}
        return document

    def _composition_of(self, key: str) -> dict:
        """The `composed` block for one table, as the fragment publishes it.

        Without this the check could never move off the emitter: a composed cell and a typed
        one are the same characters by the time anyone reads the file. The literal is the
        part of the template the script typed, and the parts are the displays the emitter
        derived — the only record, once the emitter object is gone, that the numbers inside
        the template were formatted here rather than keyed in.
        """
        entries = []
        for (table, row, column), template in sorted(self._literals.items()):
            if table != key:
                continue
            # A caption has no row or column on the wire; it says so, as a code list says
            # `codes`. The schema keeps `row` and `column` non-negative indexes into the table.
            entry: dict = (
                {"caption": True, "template": template}
                if row == CAPTION_ROW
                else {"column": column, "template": template}
            )
            if row not in (HEADER_ROW, CAPTION_ROW):
                entry["row"] = row
            parts = self._parts.get((table, row, column))
            if parts:
                entry["parts"] = list(parts)
            if (table, row, column) in self._verbatim:
                entry["codes"] = True
            entries.append(entry)
        return {"composed": entries} if entries else {}

    def _check_composite_cells(self) -> None:
        """Every *claim* inside a text cell must be a value this analysis emitted.

        `table()` refuses a bare numeric string, but a composite one — "3.84 (2.10 to 7.02)"
        — is how a confidence interval is actually written in a results table, and demanding
        three emitted values and a compose step for every row is the friction that gets a
        tool abandoned. So the cell stays a string, and the numbers in it must be numbers
        this fragment published. A typed interval fails; a composed one passes.

        The rule itself lives in `tables.py`, because G2 applies the same one to whatever is
        on disk. Here it raises, naming the call that was just made; there it reports,
        naming a file. One implementation either way: this check has been the only thing
        standing behind "tables are emitted, not written", and it was reachable only from
        the Python emitter.

        Checked at write time rather than in `table()` because it needs every value, and a
        table may legitimately be emitted before the values it quotes.
        """
        known = {spec["display"] for spec in self._values.values()} | self._computed
        known |= {shown.replace(",", "") for shown in known}
        classifier, unread = self._classifier()
        for key, spec in self._tables.items():
            merged = {**spec, **self._composition_of(key)}
            for problem in problems_in(key, merged, known, classifier, self._code_lists):
                raise DisplayError(f"{problem.where}: {problem.message}"
                                   + (f" ({unread})" if unread else ""))  # fmt: skip

    def _classifier(self):
        """The project's classifier when there is a project, the shipped one otherwise, and
        why the project's could not be had where there is a paper.yaml. A half-configured
        project must not stop an analysis, so the shipped one stands in; but its `terms:`
        and `conventions:` are then not applied, which is said on stderr and in a cell's
        refusal, rather than left to look like the cell's fault."""
        from manuscript_guard.classify import Classifier

        try:
            from manuscript_guard.contracts import load_project

            project, _report = load_project(self.root)
            return Classifier.load(project.extra_conventions, project.extra_terms), ""
        except Exception as exc:  # noqa: BLE001 - a half-configured project must not stop an analysis
            if self.root is None or not (Path(self.root) / "paper.yaml").is_file():
                return Classifier.load(), ""
            unread = (f"paper.yaml could not be read, so its terms and conventions were not "
                      f"applied: {exc}")  # fmt: skip
            print(f"manuscript-guard: {unread}", file=sys.stderr)
            return Classifier.load(), unread

    def write(self, path: str | Path | None = None) -> Path:
        """Write the fragment. Defaults to results/<script stem>.json."""
        root = self.root
        assert root is not None
        if path is None:
            results_dir = root / "results"
            results_dir.mkdir(parents=True, exist_ok=True)
            path = results_dir / f"{Path(self.script).stem}.json"
        path = Path(path)
        if not path.is_absolute():
            path = root / path
        path.parent.mkdir(parents=True, exist_ok=True)
        document = self.document()
        payload = json.dumps(document, indent=2, ensure_ascii=False, sort_keys=False)
        path.write_text(payload + "\n", encoding="utf-8", newline="\n")
        write_digest(path)
        if not counts_only(document):
            every = bool(self.inputs) and all(str(i) in self._synthetic for i in self.inputs)
            freeze_plan(root, self.script, synthetic=every)
        provenance = document["provenance"]
        record_first_reads(root, provenance["generated_by"], provenance["inputs"])
        return path
