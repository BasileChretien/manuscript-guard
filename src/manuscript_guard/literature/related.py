"""The earlier outputs of the same study or the same data, and the copies taken of them.

A paper written from a database extraction that an abstract, a preprint or an earlier
article already used is held to what those said. `literature/related.yaml` names each
earlier output, what this paper shares with it, and how it is to be compared: through a
copy of its own manuscript-guard project, where an author of this paper can give one, or
through values read from its text with the sentence that states each.

The copy is taken once, by `manuscript-guard related --take`, from a path and a revision the
author supplies, and kept in `literature/related/<id>/` with the digest of every file it
wrote. `check` reads the copy and never the project, so that CI and a co-author's machine,
where the earlier project is not, give the answer the author's does. The pattern is the
lookup's: asked once, recorded, read as data.
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from datetime import date
from pathlib import Path, PurePath

import yaml

from manuscript_guard.contracts._schema import ContractError, read_structured, read_text, validate
from manuscript_guard.contracts.project import PAPER_FILE, Project, other_computer
from manuscript_guard.digests import input_digest, input_digest_matches
from manuscript_guard.findings import Finding, Report
from manuscript_guard.said import say

GATE = "G8"
RELATED_FILE = "related.yaml"
RELATED_DIR = "related"
SNAPSHOT_FILE = "snapshot.yaml"
SNAPSHOT_SCHEMA = "manuscript-guard/related-snapshot/1"

#: The files of an earlier project a copy holds, beside its results: the plan as it stood when
#: its results were first written, the plan, and its data dictionary.
DESIGN_FILES = ("plan.frozen.yaml", "plan.md", "data_dictionary.yaml")

#: How long git may take to answer for one file of an earlier project.
GIT_SECONDS = 60

#: A file of a copy, as its record names it: one of the two folders, and a name in it.
_COPIED = re.compile(r"^(?:results|design)/(?!\.\.?$)[^/\\]+$")


@dataclass(frozen=True)
class Pair:
    """A key of the earlier project beside this project's key for the same quantity."""

    earlier: str
    here: str
    because: str | None
    manuscript_says: str | None
    line: int | None


@dataclass(frozen=True)
class Recorded:
    """A value read from the earlier output's text or copied outputs, with its sentence."""

    here: str
    value: str
    source_file: str
    locator: str | None
    quote: str
    because: str | None
    manuscript_says: str | None
    line: int | None


@dataclass(frozen=True)
class Apart:
    """Keys both projects emit that are not the same quantity."""

    keys: str
    because: str


@dataclass(frozen=True)
class Changed:
    """Why a model, a section of the plan, a variable of the data dictionary or the
    dictionary's study period rightly differs from the earlier output's."""

    because: str
    model: str | None = None
    plan_section: str | None = None
    variable: str | None = None
    dictionary: str | None = None

    @property
    def named(self) -> tuple[str, str]:
        """Which of the four it names, and its name: the schema has one given."""
        return next((part, name) for part in ("model", "plan_section", "variable", "dictionary")
                    if (name := getattr(self, part)) is not None)  # fmt: skip


@dataclass(frozen=True)
class Output:
    id: str
    kind: str
    citekey: str | None
    title: str | None
    shares: tuple[str, ...]
    project: str | None
    revision: str | None
    files: tuple[str, ...]
    files_unavailable: str | None
    pairs: tuple[Pair, ...]
    not_compared: tuple[Apart, ...]
    values: tuple[Recorded, ...]
    disclosed_by: str | None
    line: int | None
    methods: tuple[Changed, ...] = ()

    @property
    def name(self) -> str:
        """How a finding names it: its id, and its citekey or title."""
        return f"{self.id} ({self.citekey or self.title})"

    @property
    def overlaps(self) -> bool:
        """Data or study shared with authors: a publication the journal has to be told of."""
        return "authors" in self.shares and bool({"data", "study"} & set(self.shares))


@dataclass(frozen=True)
class Related:
    path: Path
    outputs: tuple[Output, ...]


def related_path(project: Project) -> Path:
    return project.path("literature") / RELATED_FILE


def snapshot_dir(project: Project, output_id: str) -> Path:
    return project.path("literature") / RELATED_DIR / output_id


def unbound(key: str) -> str:
    """A key as the analysis emits it: `results.cohort.n` is `cohort.n`."""
    return key.removeprefix("results.")


def load_related(project: Project) -> tuple[Related | None, Report]:
    """The record, or None where the project keeps none or it is not in its shape."""
    path = related_path(project)
    if not path.exists():
        return None, Report()
    document = read_structured(path)
    report = validate(document, "related", path, gate=GATE)
    if not report.ok:
        return None, report
    lines = _located(read_text(path))
    outputs = tuple(
        _output(entry, (lines.get(("outputs", at)), lines, at))
        for at, entry in enumerate(document["outputs"])
    )
    seen: set[str] = set()
    for output in outputs:
        if output.id in seen:
            return None, report.with_findings(
                Finding(
                    gate=GATE,
                    code="related-id-repeated",
                    message=say("two earlier outputs are named {output}", output=repr(output.id)),
                    path=path,
                    line=output.line,
                    hint="give each its own id: its copy is kept under that name",
                )
            )
        seen.add(output.id)
    return Related(path, outputs), report


def _output(entry: dict, where: tuple[int | None, dict, int]) -> Output:
    line, lines, at = where
    # A revision or a value YAML read as a number is taken as it was typed: `1.50` is not
    # `1.5`, nor `0.00005` `5e-05`, and a short commit of digits is no integer.
    typed = {key: raw for key, raw in lines.items() if isinstance(raw, str)}

    def text(key: str, item: dict = entry) -> str | None:
        value = item.get(key)
        return None if value is None else str(value)

    return Output(
        id=entry["id"],
        kind=entry["kind"],
        citekey=text("citekey"),
        title=text("title"),
        shares=tuple(entry["shares"]),
        project=text("project"),
        revision=typed.get(("outputs", at, "revision"), text("revision")),
        files=tuple(str(f) for f in entry.get("files", ())),
        files_unavailable=text("files_unavailable"),
        pairs=tuple(
            Pair(
                earlier=unbound(pair["earlier"]),
                here=unbound(pair["here"]),
                because=text("because", pair),
                manuscript_says=text("manuscript_says", pair),
                line=lines.get(("outputs", at, "pairs", number)),
            )
            for number, pair in enumerate(entry.get("pairs", ()))
        ),
        not_compared=tuple(
            Apart(keys=unbound(str(apart["keys"])), because=str(apart["because"]))
            for apart in entry.get("not_compared", ())
        ),
        values=tuple(
            Recorded(
                here=unbound(value["here"]),
                value=typed.get(("outputs", at, "values", number, "value"), str(value["value"])),
                source_file=str(value["source_file"]),
                locator=text("locator", value),
                quote=str(value["quote"]),
                because=text("because", value),
                manuscript_says=text("manuscript_says", value),
                line=lines.get(("outputs", at, "values", number)),
            )
            for number, value in enumerate(entry.get("values", ()))
        ),
        disclosed_by=text("disclosed_by"),
        line=line,
        methods=tuple(
            Changed(
                str(changed["because"]),
                **{part: text(part, changed)
                   for part in ("model", "plan_section", "variable", "dictionary")},
            )  # fmt: skip
            for changed in entry.get("methods", ())
        ),
    )


def _located(text: str) -> dict[tuple, int | str]:
    """The line each output, pair and value starts on, for a finding to point at, and the
    text of a revision and of a value as typed."""
    try:
        root = yaml.compose(text, Loader=yaml.SafeLoader)
    except yaml.YAMLError:
        return {}
    found: dict[tuple, int | str] = {}
    if not isinstance(root, yaml.MappingNode):
        return found
    for key, value in root.value:
        if key.value != "outputs" or not isinstance(value, yaml.SequenceNode):
            continue
        for at, item in enumerate(value.value):
            found[("outputs", at)] = item.start_mark.line + 1
            if not isinstance(item, yaml.MappingNode):
                continue
            for name, listed in item.value:
                if name.value == "revision" and isinstance(listed, yaml.ScalarNode):
                    found[("outputs", at, "revision")] = listed.value
                if name.value in ("pairs", "values") and isinstance(listed, yaml.SequenceNode):
                    for number, node in enumerate(listed.value):
                        found[("outputs", at, name.value, number)] = node.start_mark.line + 1
                        for field, scalar in getattr(node, "value", ()):
                            if field.value == "value" and isinstance(scalar, yaml.ScalarNode):
                                found[("outputs", at, name.value, number, "value")] = scalar.value
    return found


# ------------------------------------------------------------------------------ the copy


class TakeError(Exception):
    """The earlier project could not be copied, in a sentence for the author."""


@dataclass(frozen=True)
class Snapshot:
    """A copy as `check` reads it: where it is, what it says of itself, and the files that
    no longer have the digest it gave them, or were added beside them."""

    folder: Path
    manifest: dict
    edited: tuple[str, ...]


def read_snapshot(project: Project, output_id: str) -> tuple[Snapshot | None, str | None]:
    """The copy kept for `output_id`, or None with why where there is none to read."""
    folder = snapshot_dir(project, output_id)
    path = folder / SNAPSHOT_FILE
    if not path.exists():
        return None, None
    try:
        manifest = read_structured(path)
    except ContractError as exc:
        return None, str(exc)
    problems = validate(manifest, "related-snapshot", path).findings
    if problems:
        return None, f"{path.name}: {problems[0].message}"
    edited = []
    for name, digest in sorted(manifest["files"].items()):
        copied = folder / name
        # Held as an analysis's input is: a line ending git rewrote on checkout is no edit.
        if not copied.is_file() or not input_digest_matches(copied, digest):
            edited.append(name)
    for part in ("results", "design"):
        for copied in _visible((folder / part).glob("*")):
            if f"{part}/{copied.name}" not in manifest["files"]:
                edited.append(f"{part}/{copied.name}")
    return Snapshot(folder, manifest, tuple(edited)), None


def take(project: Project, output: Output, *, today: date | None = None) -> Path:
    """Copy the earlier project's results and design files into this project, and record
    what was copied with each file's digest. Returns the record's path."""
    if output.project is None:
        raise TakeError(f"{output.id}: no `project` names its manuscript-guard project")
    if other_computer(str(output.project), project.root):
        raise TakeError(
            f"{output.id}: `project` names a folder on another computer ({output.project}), and on "
            "Windows just looking for it signs you in there; copy that project to this computer, "
            "or give the shared folder a drive letter, as in `project: Z:/earlier-paper`"
        )
    source = project.root / output.project
    if not source.is_dir():
        raise TakeError(f"{output.id}: {output.project} is not a folder")
    read = _Reader(source, output.revision)
    paper = read(PAPER_FILE)
    if paper is None:
        raise TakeError(
            f"{output.id}: {output.project} has no {PAPER_FILE}"
            + (f" at {output.revision}" if output.revision else "")
            + ", so it is not a manuscript-guard project; record its values from its "
            "outputs instead (`files:` and `values:`)"
        )
    results_dir = _results_dir(paper, source)
    wanted = {
        f"results/{name}": f"{results_dir}/{name}"
        for name in read.listed(results_dir)
        if name.endswith(".json")
    }
    if not any(name.endswith(".json") for name in wanted):
        raise TakeError(
            f"{output.id}: {output.project} has no results in {results_dir}/"
            + (f" at {output.revision}" if output.revision else "")
            + "; run its analysis, or name the revision its paper was made from"
        )
    wanted.update({f"design/{name}": f"design/{name}" for name in DESIGN_FILES})
    copied = {name: data for name, there in wanted.items() if (data := read(there)) is not None}
    stamp = (read.commit, read.uncommitted(results_dir, "design"))
    return _write(project, output, copied, stamp, today or date.today())


def _results_dir(paper: bytes, source: PurePath) -> str:
    try:
        settings = yaml.safe_load(paper.decode("utf-8"))
    except (UnicodeDecodeError, yaml.YAMLError):
        settings = None
    paths = settings.get("paths") if isinstance(settings, dict) else None
    chosen = paths.get("results") if isinstance(paths, dict) else None
    if not isinstance(chosen, str) or not chosen.strip():
        return "results"
    # `\\computer\share` is on another computer than the project, and is not looked for there.
    return chosen.strip("/\\" if other_computer(chosen, source) else "/")


def _write(
    project: Project,
    output: Output,
    copied: dict[str, bytes],
    stamp: tuple[str | None, bool],
    today: date,
) -> Path:
    """Write the copy, replacing only what an earlier copy of this one wrote."""
    folder = snapshot_dir(project, output.id)
    record = folder / SNAPSHOT_FILE
    try:
        before = read_structured(record)
    except ContractError:
        before = None
    listed = before.get("files") if isinstance(before, dict) else None
    # Only names in the copy's own two folders: a record edited to name another file
    # deletes nothing.
    ours = {name for name in listed or () if _COPIED.match(str(name))}
    for part in ("results", "design"):
        for found in _visible((folder / part).glob("*")):
            name = f"{part}/{found.name}"
            if name not in ours:
                raise TakeError(
                    f"{output.id}: {found} was not written by `related --take`, and is not "
                    "written over; move it out of the copy's folder"
                )
    for name in ours:
        (folder / name).unlink(missing_ok=True)
    for name, data in copied.items():
        target = folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    commit, uncommitted = stamp
    manifest: dict = {
        "schema": SNAPSHOT_SCHEMA,
        "id": output.id,
        "project": output.project,
        "revision": output.revision,
        "commit": commit,
    }
    if output.revision is None and uncommitted:
        manifest["uncommitted"] = True
    manifest["taken_on"] = today.isoformat()
    manifest["files"] = {name: input_digest(folder / name) for name in sorted(copied)}
    text = yaml.safe_dump(manifest, sort_keys=False, allow_unicode=True, width=100)
    record.write_bytes(text.encode("utf-8"))
    return record


class _Reader:
    """The earlier project's files at its revision, through git, or as they stand."""

    def __init__(self, source: Path, revision: str | None) -> None:
        self.source = source
        self.revision = revision
        if revision is not None:
            if revision.startswith("-"):
                # Given to git as it is, it would be read as an option.
                raise TakeError(f"{source}: {revision!r} is not a revision")
            found = _git(source, "rev-parse", "--verify", "--quiet", f"{revision}^{{commit}}")
            if found is None:
                raise TakeError(f"{source}: git knows no revision {revision!r} there")
            self.commit: str | None = found.decode("ascii").strip()
        else:
            head = _git(source, "rev-parse", "--verify", "--quiet", "HEAD")
            self.commit = head.decode("ascii").strip() if head else None

    def uncommitted(self, *folders: str) -> bool:
        """Whether git lists a difference from the commit recorded in the folders copied from.
        False says nothing of the files: git lists none it ignores, and may not have answered.
        So the record says `uncommitted: true` or nothing."""
        if self.revision is not None or self.commit is None:
            return False
        changed = _git(self.source, "status", "--porcelain", "--", *folders)
        return bool(changed and changed.strip())

    def __call__(self, name: str) -> bytes | None:
        """The file's content, or None where there is no such file. One the commit holds and
        git does not hand back is refused: left out, nothing would say it is missing."""
        if self.revision is None:
            path = self.source / name
            return path.read_bytes() if path.is_file() else None
        data = _git(self.source, "cat-file", "blob", f"{self.commit}:./{name}")
        if data is None and self._held(name):
            raise self._unread(name)
        return data

    def listed(self, folder: str) -> list[str]:
        """The names of the files directly in `folder`."""
        if self.revision is None:
            path = self.source / folder
            if not path.is_dir():
                return []
            return [p.name for p in _visible(path.glob("*")) if p.is_file()]
        return sorted(name for name in self._held(f"{folder}/") if not name.startswith("."))

    def _held(self, path: str) -> list[str]:
        """The names of the files the commit holds at `path`: that file's own, or, where it
        ends in `/`, those of the files directly in that folder. Given a path, `ls-tree`
        prints nothing and succeeds where the commit has nothing there: a failure is git's."""
        found = _git(self.source, "ls-tree", "-z", str(self.commit), f"./{path}")
        if found is None:
            raise self._unread(path)
        entries = (entry.partition("\t") for entry in found.decode("utf-8").split("\0"))
        return [name.rpartition("/")[2] for kind, _, name in entries if " blob " in kind]

    def _unread(self, path: str) -> TakeError:
        return TakeError(
            f"{self.source}: git could not read {path} at {self.revision}, or not within "
            f"{GIT_SECONDS} seconds, so nothing was copied; try again, and run `git fsck` "
            "there if it fails again"
        )


def _git(source: Path, *args: str) -> bytes | None:
    """What git prints, or None where it fails, is not there or does not answer in time. The
    file system monitor is turned off for the call: git waits for the one it starts."""
    try:
        done = subprocess.run(
            ["git", "-c", "core.fsmonitor=false", "-C", str(source), *args],
            capture_output=True,
            timeout=GIT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 else None


def _visible(paths) -> list[Path]:
    """The files a person put there, without those a system leaves (`.DS_Store`). A fragment
    is read whatever its name, `.extra.json` included, so it is never left out."""
    return sorted(p for p in paths if not p.name.startswith(".") or p.suffix == ".json")
