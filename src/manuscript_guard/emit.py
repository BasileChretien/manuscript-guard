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

import contextlib
import importlib.metadata
import inspect
import json
import numbers
import os
import platform
import re
import subprocess
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import yaml

from manuscript_guard import __version__
from manuscript_guard.contracts.project import find_root
from manuscript_guard.contracts.values import (
    DATES,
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
from manuscript_guard.digests import (
    DIGEST_SUFFIX,
    digests_once,
    input_digest,
    input_digest_matches,
    lockfile_digest,
    read_digest,
    sha256_of,
    source_digest,
    source_digest_matches,
    write_digest,
)
from manuscript_guard.emit_code import (
    _QUALNAME,
    _STEP_NAME,
    code_at,
    definition_code,
    parameter_read,
    step_code,
    unread,
)
from manuscript_guard.emit_models import _level, read_statsmodels
from manuscript_guard.input_paths import clash, read_at, recorded_path
from manuscript_guard.ledger_entries import entry_digests_of
from manuscript_guard.paths import lockfiles
from manuscript_guard.places import checked_places
from manuscript_guard.said import say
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
#: The refusal of the ledger declared whole by a script that reads it entry by entry.
_LEDGER_READ_BY_ENTRY = (
    "{path} is read entry by entry with literature(), which records the entries read; "
    "declared whole as well, every entry of it would make these results stale. Take it out "
    "of the inputs"
)
_NUMBER_IN_TEXT = re.compile(r"\d[\d,  ]*(?:\.\d+)?")
#: The refusal of a place in a file the script does not declare it read.
_PLACE_NOT_READ = (
    "{key!r}: its place {path} is no input of {script}: declare the file with add_input() or "
    "dataset(), or read the ledger's entry with literature(), before write()"
)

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
        # Filled the way `tables.rebuilt` and the R emitter split it, on `{}` alone, so a
        # doubled brace stays as written and the cell rebuilds to itself: `str.format`
        # printed `{{a.b}}` as `{a.b}`, which no template rebuilt (F07 of the Known-gaps
        # triage). A template whose `{}` are not as many as its parts is left to
        # `str.format`, as before.
        pieces = self.template.split("{}")
        if len(pieces) != len(shown) + 1:
            return self.template.format(*shown), shown
        filled = (piece + part for piece, part in zip(pieces, [*shown, ""], strict=True))
        return "".join(filled), shown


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
            if row in (CAPTION_ROW, HEADER_ROW):
                # The table's `digits=` rounds the body's cells only, so it is no advice
                # for a caption or a header (F07 of the Known-gaps triage).
                raise DisplayError(
                    f"{exc}. The table's `digits=` rounds the cells of its body only: "
                    f'compose this one, as em.cell("{{}}", (value, digits))'
                ) from exc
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


def results_written(folder: Path) -> bool:
    """Whether `folder` holds a results file the emitters would have kept the plan on writing:
    one that is more than counts of what the data hold (`counts_only`), or one that does not
    read, whose content is not known. Asked before a write, so that a plan kept when results
    were already on disk says it came late (`freeze_plan`)."""
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else ():
        try:
            document = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            return True
        if not isinstance(document, Mapping) or not counts_only(document):
            return True
    return False


def freeze_plan(
    root: Path, script: Path | str, *, synthetic: bool = False, late: bool = False
) -> Path | None:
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
    (`plan-not-utf8`) where its bytes do not decode, where it holds a NUL, and where it is
    UTF-16, which it then reads as UTF-16 (Basile, 2026-12-14). R cannot hold a NUL in a
    string, and stopped there with the results already written (round 1 of #271).

    `synthetic` says every input of that first write was declared synthetic: a dry run on
    simulated data. The copy says so, and G12 then does not date the study's first results
    by it, which a registration made after the dry run would otherwise be held to (Basile's
    choice, 2026-10-21, round 1 of #390).

    `late` says results were already in the folder before this write (`results_written`): a
    plan written after a first run, or a copy deleted and kept again. The copy says so, and
    G12 warns that whether the plan came first cannot be told (`plan-frozen-late`; Basile,
    2026-12-14). A copy deleted with the results is kept as though it were the first.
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
    if late:
        record["late"] = True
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


def _git(root: Path, *args: str) -> str | None:
    """What git prints, or None where it failed, could not be run or did not answer in time:
    never to be read as an empty answer. The file system monitor is turned off for the call:
    git waits for the one it starts, past the limit on a busy machine. git writes names in
    UTF-8 whatever the system's encoding is, and a byte that is no UTF-8 is replaced."""
    try:
        out = subprocess.run(
            ["git", "-c", "core.fsmonitor=false", *args],
            cwd=root, capture_output=True, encoding="utf-8", errors="replace", timeout=10,
            check=False,
        )  # fmt: skip
        return out.stdout.strip() if out.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def vcs_of(root: Path) -> dict:
    """The commit checked out at `root`, whether anything in the tree differs from it, and
    the branch: what a results fragment and a figure's record of drawing write as `vcs`.
    Empty where `root` is in no repository, or git cannot be run. `dirty` is left out where
    git did not say what differs: no answer is not a clean tree. R's `mg_vcs` is the same."""
    sha = _git(root, "rev-parse", "HEAD")
    if not sha:
        return {}
    vcs: dict = {"sha": sha}
    changed = _git(root, "status", "--porcelain")
    if changed is not None:
        vcs["dirty"] = bool(changed)
    branch = _git(root, "rev-parse", "--abbrev-ref", "HEAD")
    if branch:
        vcs["branch"] = branch
    return vcs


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
            return say("stage {after} ({there}) is larger than stage {stage} ({here})",
                       after=n + 1, there=there, stage=n, here=here)  # fmt: skip
        if overlapping is True or (isinstance(overlapping, list) and n in overlapping):
            if sum(reasons) < excluded or max(reasons, default=0) > excluded:
                return say("the reasons after stage {stage} ({reasons}) cannot account for the "
                           "{excluded} excluded, even overlapping", stage=n,
                           reasons=list(reasons), excluded=excluded)  # fmt: skip
        elif sum(reasons) != excluded:
            return say("stage {stage} ({here}) less its exclusions ({exclusions}) is {left}, and "
                       "stage {after} is {there}", stage=n, here=here, exclusions=sum(reasons),
                       left=here - sum(reasons), after=n + 1, there=there)  # fmt: skip
    if arms and sum(arms) != stages[-1]:
        return say("the arms sum to {total}, and the last stage is {last}", total=sum(arms),
                   last=stages[-1])  # fmt: skip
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
    # The entries of the ledger the analysis read (`literature()`), each with the digest of
    # its own text, and where the ledger is read.
    _ledger: dict[str, str] = field(default_factory=dict, init=False)
    _ledger_at: Path | None = field(default=None, init=False)

    def __post_init__(self) -> None:
        self.script = Path(self.script).resolve()
        self.root = Path(self.root).resolve() if self.root else find_root(self.script.parent)
        if self.ci_level is not None and not _LEVEL.fullmatch(self.ci_level):
            raise ValueError(
                f"ci_level {self.ci_level!r}: a level is a percentage, \"95%\" or \"90%\""
            )
        for given in self.inputs:
            self._refuse_a_clash(given)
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
        dates: str | None = None,
        at: object = None,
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

        A date of an event in the world, the day a law took effect, says so with `dates`:

            em.value("otc.widened", "2023-04-01", display="1 April 2023", dates="event")

        G2 warns of a date emitted as a string where its sentence reads as dating the data,
        and not of one so declared (Drug_Japan D38). A date of the data is `dataset()`'s.

        `at` names the place in an input the value was read at, a row, a line, a page or a
        cell (`places.py`), and `manuscript-guard trace` lists it beside each number the
        manuscript prints, and checks that the place prints it:

            em.value("arrests.2019", 1278354, at={"path": "data/arrests.csv", "row": 468})
            em.value("share.2019", 41.2, digits=1,
                     at={"path": "data/arrests.csv", "row": 468, "computed": True})

        A list of places is a value computed from several. Each `path` is one of the
        script's inputs, declared with `add_input` or `dataset`, or the ledger `literature()`
        reads; another is refused when the fragment is written (Drug_Japan D30).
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
        if dates is not None:
            if dates not in DATES:
                raise ValueError(f"{key!r}: dates is {', '.join(map(repr, DATES))}, the date "
                                 f"of an event in the world, not {dates!r}")  # fmt: skip
            spec["dates"] = dates
        if at is not None:
            spec["at"] = checked_places(key, at)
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
            why = unread(script.read_text(encoding="utf-8", errors="surrogateescape"))
            if why is not None:
                raise ValueError(f"step {name!r}: {script} {''.join(why)}")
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
        if record is None and (why := unread(source)):
            raise ValueError(f"code step {name!r}: {shown} {''.join(why)}")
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
            self._refuse_a_clash(release_file)
            path = self._read_at(release_file)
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
            self._refuse_a_clash(raw)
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
        either as `em.cell("Reports by group, of {} in all.", n)`; the table's `digits=`
        rounds the body only, so a float goes into either through `em.cell` with its own
        digits. A `{{...}}` binding in any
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
        self._refuse_a_clash(path)
        recorded = self._input_path(path)
        if self._ledger_at is not None and recorded == self._input_path(self._ledger_at):
            raise ValueError(_LEDGER_READ_BY_ENTRY.format(path=recorded))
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

    def literature(self, key: str) -> object:
        """The value of the ledger's entry `key`, read for the analysis, which records that
        it read that entry:

            wada = em.literature("wada2011.table1_cannabis_lifetime_users_2007")
            if wada != users_2007:
                raise SystemExit("the household estimate is not the one Wada printed")

        The fragment lists the ledger among its inputs with the digest of each entry read,
        and G1 holds these results to those entries alone: another entry added or changed
        makes nothing stale (Drug_Japan D29). G2 counts an entry so read as in use, and does
        not warn that it is never quoted (D36). The ledger is `literature/ledger.yaml`, or
        the one `paths.literature` in paper.yaml names; declared whole with `add_input`,
        every entry of it would be an input, and that is refused.
        """
        ledger = self._ledger_file()
        recorded = self._input_path(ledger)
        if recorded in self._recorded:
            raise ValueError(_LEDGER_READ_BY_ENTRY.format(path=recorded))
        if not ledger.is_file():
            raise FileNotFoundError(f"literature({key!r}): there is no ledger at {recorded}")
        document = yaml.safe_load(ledger.read_text(encoding="utf-8")) or {}
        entries = document.get("entries") if isinstance(document, dict) else None
        found = next((entry for entry in entries or [] if isinstance(entry, dict)
                      and entry.get("key") == key), None)  # fmt: skip
        if found is None or "value" not in found:
            raise ValueError(f"literature({key!r}): {recorded} has no entry of that key")
        digest = entry_digests_of(ledger).get(key)
        if digest is None:
            raise ValueError(f"literature({key!r}): the entry is not an item of the block list "
                             f"under `entries:` in {recorded}, as the tool writes one, so its "
                             "text cannot be told from the rest; write it so, or declare the "
                             "file whole with add_input() and read it yourself")  # fmt: skip
        self._ledger_at = ledger
        self._ledger[key] = digest
        return found["value"]

    def _ledger_file(self) -> Path:
        """Where the ledger is: in the folder `paths.literature` of paper.yaml names, or in
        `literature/`, as G1 and G2 read it. R's `mg_ledger_file` is the same."""
        assert self.root is not None
        folder = "literature"
        try:
            paper = yaml.safe_load((self.root / "paper.yaml").read_text(encoding="utf-8"))
            paths = paper.get("paths") if isinstance(paper, dict) else None
            named = paths.get("literature") if isinstance(paths, dict) else None
            if isinstance(named, str) and named.strip():
                folder = named
        except (OSError, yaml.YAMLError):
            pass  # no paper.yaml, or one G0 reports: the folder the tool writes by default
        return self.root / folder / "ledger.yaml"

    def _read_at(self, path: str | Path) -> Path:
        """Where an input is read: as written, from the project root where it is relative,
        `~` alone or before a separator the home folder (`input_paths.read_at`)."""
        assert self.root is not None
        return read_at(path, self.root)

    def _refuse_a_clash(self, path: str | Path) -> None:
        """Refuse a relative input where the folder the analysis runs in holds another file
        under that name, or the only one (`input_paths.clash`). R's `mg_input_clash` is the
        same."""
        assert self.root is not None
        said = clash(path, self.root)
        if said is not None:
            raise ValueError(said)

    def _input_path(self, path: str | Path) -> str:
        """The path an input is recorded under (`input_paths.recorded_path`). R's
        `mg_input_path` is the same."""
        assert self.root is not None
        return recorded_path(path, self.root)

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
        # The ledger read entry by entry: the file as it was, and the digest of each entry
        # read, which G1 compares rather than the file's.
        if self._ledger_at is not None:
            path = self._ledger_at
            if not path.exists():
                raise FileNotFoundError(f"the ledger read does not exist: {path}")
            inputs.append({"path": self._input_path(path), "sha256": input_digest(path),
                           "raw_sha256": sha256_of(path), "bytes": path.stat().st_size,
                           "entries": dict(self._ledger)})  # fmt: skip
        # Each file of the vault by its label, never by where the folder is. Every one is
        # restricted: the data stay in the custodian's hands.
        for label, path in self._vault.items():
            inputs.append({"path": f"vault:{label}", "sha256": input_digest(path),
                           "raw_sha256": sha256_of(path), "bytes": path.stat().st_size,
                           "restricted": True, "vault": True})  # fmt: skip

        vcs = vcs_of(root)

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
            "values": self._placed_values(),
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

    def _placed_values(self) -> dict:
        """The values as the fragment writes them, each place's path the one its input is
        recorded under. Checked here rather than in `value()`, as a table's cells are, since
        a script may declare an input after the value read from it."""
        read = set(self._recorded)
        if self._ledger_at is not None:
            read.add(self._input_path(self._ledger_at))
        values = {}
        for key, spec in self._values.items():
            if "at" not in spec:
                values[key] = spec
                continue
            places = []
            for place in spec["at"]:
                recorded = self._input_path(place["path"])
                if recorded not in read:
                    raise ValueError(_PLACE_NOT_READ.format(key=key, path=place["path"],
                                                            script=self.script))  # fmt: skip
                places.append({**place, "path": recorded})
            values[key] = {**spec, "at": places}
        return values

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
            unread = (f"the project could not be loaded, so paper.yaml's terms and "
                      f"conventions were not applied: {exc}")  # fmt: skip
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
        # Asked before the write, which replaces this script's own results of a run before;
        # not at all once the plan is kept, as on every run after the first.
        late = (not counts_only(document) and not (root / FROZEN_PLAN).exists()
                and results_written(path.parent))
        path.write_text(payload + "\n", encoding="utf-8", newline="\n")
        write_digest(path)
        if not counts_only(document):
            # By the path each is recorded under, which is how `_synthetic` names them.
            every = bool(self.inputs) and all(self._input_path(i) in self._synthetic
                                              for i in self.inputs)  # fmt: skip
            freeze_plan(root, self.script, synthetic=every, late=late)
        provenance = document["provenance"]
        record_first_reads(root, provenance["generated_by"], provenance["inputs"])
        return path
