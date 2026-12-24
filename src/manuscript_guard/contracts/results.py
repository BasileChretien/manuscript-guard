"""Loading the results namespace from one or more machine-written fragments.

A real project has several analysis scripts, so results live in a directory of fragments
rather than a single file. Each fragment carries its own provenance, which is what lets the
freshness gate say *which* script is stale rather than merely that something is.

A key defined by two fragments is an error. Last-one-wins would make the value of a number
depend on filesystem ordering. One record is not: the version of a piece of software that
two scripts each record with `software()`, the same in every field, is the same fact twice,
and the first fragment keeps it (`_same_software`), the others listed in `Results.shared`.
Two versions of it are still an error, since the Methods can name only one, and so is one
version written otherwise in any field.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from manuscript_guard.contracts._schema import read_structured, validate
from manuscript_guard.contracts.models import (
    Model,
    Variable,
    describe,
    read_models,
    read_variables,
    table_rows,
    values_of,
)
from manuscript_guard.contracts.values import RESULTS, DisplayError, Value, derive_display
from manuscript_guard.findings import Finding, Report, merge_all
from manuscript_guard.said import say

FRAGMENT_GLOB = "*.json"

#: How an analysis publishes its results, in the words every message uses. Three messages
#: said "emit()", which exists in neither language.
HOW_TO_EMIT = say(
    "Emitter(__file__, inputs=[...]) and .write() in Python, "
    "mg_emitter(script, inputs) and em$write() in R"
)


@dataclass(frozen=True)
class Fragment:
    path: Path
    generated_by: str
    generated_at: str
    inputs: tuple[dict, ...]
    vcs: dict
    session: dict
    # Digest of the analysis script as it stood when it wrote this fragment. Optional
    # because fragments written before the field existed do not carry it; G1 falls back to
    # comparing modification times for those, which is what it always did.
    generated_by_sha256: str | None = None
    # The lockfiles at the project root when the fragment was written, each with its
    # digest. None for a fragment written before the emitters recorded them.
    environment: tuple[dict, ...] | None = None
    # The data the run read, by what identifies them, as `dataset()` declared them: by
    # name, the files, the pin and the dates. G1 holds the pin to the inputs above.
    datasets: dict[str, dict] = field(default_factory=dict)
    # Where `harvest` read this fragment from an output the script is declared to write, the
    # output's path and digest, the entry it was read by and the site's receipt, if any.
    harvested: dict | None = None
    # Where a run on the data held in the vault wrote this fragment: the run's id and whether
    # a person has released it (`vault release`). G1 holds it to the release's record.
    vault: dict | None = None
    # The emitter that wrote it, by name and version. G1 says where R's is an older one.
    tool: dict = field(default_factory=dict)
    # The controls the run emitted (`control()`), each with the files of its own it read.
    controls: dict[str, dict] = field(default_factory=dict)


@dataclass(frozen=True)
class Table:
    key: str
    columns: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]
    caption: str | None
    align: tuple[str, ...]
    quoted: bool
    source: Path
    # Which cells the emitter composed, and the literal text of each template. Carried so
    # G2 can apply the emitter's own cell rule to a fragment whoever wrote it — the rule
    # used to be reachable only from inside the Python emitter, which made it a rule an
    # author stepped around by switching language.
    composed: tuple[dict, ...] = ()
    # Made by this package from a model card rather than emitted by an analysis: every cell
    # is a fact the fit recorded, so the check of typed cells has nothing to hold it to.
    generated: bool = False


@dataclass(frozen=True)
class Step:
    """A step of the analysis that ran, marked with `step()`: where its code is, and a digest
    of that code read as code. The Methods point at it with `{{method.<name>}}`."""

    name: str
    script: str
    digest: str
    source: Path
    lines: tuple[int, int] | None = None
    follows: tuple[str, ...] = ()
    # A step marked with `code_step()`: code the run named and did not execute. `script` is
    # then the file holding it, `function` its name there, `at` the commit or tag the results
    # came from, and `commit` what that names where the code was held to it, or `unchecked`
    # why it was not.
    function: str | None = None
    at: str | None = None
    commit: str | None = None
    unchecked: str | None = None

    @property
    def named(self) -> bool:
        """Whether this is a code step: the code is another file's, read and not run."""
        return self.function is not None

    @property
    def where(self) -> str:
        """The script and its lines, as an editor opens them: `analysis/a.py:12-15`, and for a
        code step the function and the commit: `code/fit.py:3-20 (fit at results-v1)`."""
        place = self.script
        if self.lines is not None:
            first, last = self.lines
            place = f"{self.script}:{first}" + (f"-{last}" if last != first else "")
        return f"{place} ({self.function} at {self.at})" if self.named else place


@dataclass(frozen=True)
class Results:
    values: dict[str, Value]
    fragments: tuple[Fragment, ...]
    tables: dict[str, Table] = field(default_factory=dict)
    # Published code lists, keyed by the table that prints them. G2 checks a code-list cell
    # against these: it is the only independent anchor such a cell has.
    code_lists: dict[str, list] = field(default_factory=dict)
    # The variables the analysis declared and the models it fitted, as `contracts.models`
    # reads them. G15 holds the two to each other.
    variables: dict[str, Variable] = field(default_factory=dict)
    models: dict[str, Model] = field(default_factory=dict)
    # The steps that ran, which the Methods point at; G9 holds each to its claim.
    steps: dict[str, Step] = field(default_factory=dict)
    # The arithmetic the analysis declares between its results, and its flow records, each
    # with the fragment that declared it; G8 holds the values to them.
    relations: tuple[dict, ...] = ()
    flows: dict[str, dict] = field(default_factory=dict)
    # How each family of p values is corrected for multiple comparisons, by family.
    corrections: dict[str, dict] = field(default_factory=dict)
    # A software record more than one fragment writes the same, by key: the fragments after
    # the first, which keeps it (`_same_software`). A package that holds one of them and not
    # the first shows the version from it (`deposit.companion.held_first`).
    shared: dict[str, tuple[Path, ...]] = field(default_factory=dict)

    def get(self, key: str) -> Value | None:
        return self.values.get(key)

    @property
    def quoted_keys(self) -> frozenset[str]:
        return frozenset(k for k, v in self.values.items() if v.quoted)

    @property
    def quoted_tables(self) -> frozenset[str]:
        return frozenset(k for k, t in self.tables.items() if t.quoted)


#: What the emitters' `software()` writes: a key under `software.` and this role.
_SOFTWARE = "software"


def _is_software(key: str, role: object) -> bool:
    return role == _SOFTWARE and key.startswith(f"{_SOFTWARE}.")


def _same_software(key: str, first: dict, spec: dict) -> bool:
    """Whether a second fragment's `spec` for `key` is the record the first fragment wrote,
    `first`: a software record in both, the same in every field, so that nothing of the
    second is dropped unsaid (round 1 of #821). Every script that ran R may say which R it
    ran; one version is one record. A field left to its default differs from the default
    written out (`quoted` absent and `quoted: true`), deliberately: two records count as one
    only when they are written alike, as both emitters' `software()` writes them (round 2)."""
    return (_is_software(key, first.get("role")) and _is_software(key, spec.get("role"))
            and spec == first)  # fmt: skip


def _shown(spec: dict) -> str:
    """A record's display, as a message names it: its value where it gives none."""
    return str(spec.get("display", spec.get("value")))


def _defined_twice(key: str, spec: dict, first: dict, kept: Value, path: Path) -> Finding:
    """`duplicate-key` for a second fragment's `key`, the first fragment having written
    `first` and kept `kept`: for software, with how each fragment recorded it, and as two
    versions only where the values differ, since the Methods can name only one."""
    if _is_software(key, first.get("role")) and _is_software(key, spec.get("role")):
        if spec.get("value") != first.get("value"):
            said = say(
                "{key} is {first} in {first_file} and {other} in {other_file}: two versions of "
                "one piece of software",
                key=repr(key),
                first=_shown(first),
                first_file=kept.source.name,
                other=_shown(spec),
                other_file=path.name,
            )
            hint = "run both scripts with one version, or record it from one script only"
        else:
            fields = sorted(name for name in {*first, *spec} if first.get(name) != spec.get(name))
            said = say(
                "{key} is recorded as {first} in {first_file} and {other} in {other_file}, "
                "differing in {fields}",
                key=repr(key),
                first=repr(_shown(first)),
                first_file=kept.source.name,
                other=repr(_shown(spec)),
                other_file=path.name,
                fields=fields,
            )
            hint = "record it with software() in both scripts, or from one script only"
        return Finding(gate="G0", code="duplicate-key", message=said, path=path,
                       context=f"also recorded in {kept.source.name}", hint=hint)  # fmt: skip
    return Finding(
        gate="G0",
        code="duplicate-key",
        message=say("results key {key} is defined twice", key=repr(key)),
        path=path,
        context=f"also defined in {kept.source.name}",
        hint="rename one, or have a single script own the key",
    )


def load_results(results_dir: Path) -> tuple[Results, Report]:
    """Read and merge every fragment in `results_dir`."""
    if not results_dir.exists():
        return Results({}, ()), Report(
            (
                Finding(
                    gate="G0",
                    code="no-results-dir",
                    message=say(
                        "results directory not found: {results_dir}", results_dir=results_dir
                    ),
                    path=results_dir,
                    hint="run the analysis, or set paths.results in paper.yaml",
                ),
            )
        )

    paths = sorted(results_dir.glob(FRAGMENT_GLOB))
    if not paths:
        return Results({}, ()), Report(
            (
                Finding(
                    gate="G0",
                    code="no-results",
                    message=say("no results fragments in {results_dir}", results_dir=results_dir),
                    path=results_dir,
                    hint=say(
                        "an analysis script writes one: {how_to_emit}", how_to_emit=HOW_TO_EMIT
                    ),
                ),
            )
        )

    reports: list[Report] = []
    values: dict[str, Value] = {}
    owner: dict[str, Path] = {}
    # Each key's record as the fragment that keeps it wrote it, and the fragments after it
    # that write the same software record (`_same_software`).
    written: dict[str, dict] = {}
    shared: dict[str, list[Path]] = {}
    fragments: list[Fragment] = []
    tables: dict[str, Table] = {}
    code_lists: dict[str, list] = {}
    table_owner: dict[str, Path] = {}
    variables: dict[str, Variable] = {}
    models: dict[str, Model] = {}
    steps: dict[str, Step] = {}
    relations: list[dict] = []
    flows: dict[str, dict] = {}
    corrections: dict[str, dict] = {}

    for path in paths:
        document = read_structured(path)
        report = validate(document, "results", path)
        reports.append(report)
        if not report.ok or not isinstance(document, dict):
            continue

        prov = document["provenance"]
        fragments.append(
            Fragment(
                path=path,
                generated_by=prov["generated_by"],
                generated_at=prov["generated_at"],
                inputs=tuple(prov.get("inputs", ())),
                vcs=prov.get("vcs", {}),
                session=prov.get("session", {}),
                generated_by_sha256=prov.get("generated_by_sha256"),
                environment=(
                    tuple(prov["environment"]) if "environment" in prov else None
                ),
                datasets=dict(document.get("datasets") or {}),
                harvested=prov.get("harvested"),
                vault=prov.get("vault"),
                tool=dict(prov.get("tool") or {}),
                controls=dict(document.get("controls") or {}),
            )
        )
        corrections.update(document.get("corrections") or {})

        for key, spec in document["values"].items():
            if key in owner:
                if _same_software(key, written[key], spec):
                    shared.setdefault(key, []).append(path)
                    continue
                reports.append(Report((_defined_twice(key, spec, written[key], values[key],
                                                      path),)))  # fmt: skip
                continue
            try:
                display = derive_display(
                    key, spec["value"], spec.get("display"), spec.get("digits")
                )
            except DisplayError as exc:
                reports.append(
                    Report((Finding(gate="G0", code="no-display", message=str(exc), path=path),))
                )
                continue
            owner[key] = path
            written[key] = spec
            values[key] = Value(
                key=key,
                value=spec["value"],
                display=display,
                origin=RESULTS,
                source=path,
                unit=spec.get("unit"),
                quoted=spec.get("quoted", True),
                label=bool(spec.get("label", False)),
                same_as=spec.get("same_as"),
                bounds=spec.get("bounds"),
                bound=spec.get("bound"),
                level=spec.get("level"),
                role=spec.get("role"),
                read=spec.get("read"),
                of=spec.get("of"),
                over=spec.get("over"),
                family=spec.get("family"),
                spread=spec.get("spread"),
                count=spec.get("count"),
                variable=spec.get("variable"),
                skewed_ok=spec.get("skewed_ok"),
                dates=spec.get("dates"),
                at=tuple(spec.get("at") or ()),
            )

        for key, spec in document.get("tables", {}).items():
            if key in table_owner:
                reports.append(
                    Report(
                        (
                            Finding(
                                gate="G0",
                                code="duplicate-table",
                                message=say("table {key} is defined twice", key=repr(key)),
                                path=path,
                                context=f"also defined in {table_owner[key].name}",
                            ),
                        )
                    )
                )
                continue
            table_owner[key] = path
            columns = tuple(spec["columns"])
            code_lists.update(document.get("code_lists") or {})
            tables[key] = Table(
                key=key,
                columns=columns,
                rows=tuple(tuple(row) for row in spec.get("rows", ())),
                caption=spec.get("caption"),
                align=tuple(spec.get("align") or ["left"] * len(columns)),
                quoted=spec.get("quoted", True),
                source=path,
                composed=tuple(spec.get("composed") or ()),
            )
        reports.append(_read_cards(document, path, variables, models))
        reports.append(_read_steps(document, path, steps))
        relations += [{**relation, "source": path} for relation in document.get("relations", ())]
        # A flow two fragments record is the first's, as its counts are: `duplicate-key` says
        # so of the second's values (round 1 of #293, where the second record was checked
        # against the first's counts).
        for key, flow in (document.get("flows") or {}).items():
            flows.setdefault(key, {**flow, "source": path})

    models_report, values, tables = _models_into(
        models, variables, values, tables
    )
    reports.append(models_report)

    merged = merge_all(reports).with_counts(
        results_fragments=len(fragments),
        results_values=len(values),
        results_tables=len(tables),
    )
    results = Results(
        values, tuple(fragments), tables, code_lists, variables, models, steps,
        tuple(relations), flows, corrections,
        {key: tuple(paths) for key, paths in shared.items()},
    )
    return results, merged


def _read_steps(document: dict, path: Path, steps: dict[str, Step]) -> Report:
    """A fragment's steps, into the project's. A step's name is one step: the Methods could
    not say which of two they describe."""
    findings = []
    script = document["provenance"]["generated_by"]
    for name, spec in (document.get("steps") or {}).items():
        if name in steps:
            findings.append(
                Finding(
                    gate="G0",
                    code="duplicate-step",
                    message=say("step {name} is marked by two scripts", name=repr(name)),
                    path=path,
                    context=f"also marked by {steps[name].script}",
                    hint="give each step its own name: {{method.<name>}} points at one",
                )
            )
            continue
        named = spec.get("file")
        if named is not None and not _inside(str(named)):
            # Every reader of a step opens `root / file`: a fragment naming `../../secrets`
            # would put that file's lines on a co-author's checking page.
            findings.append(
                Finding(
                    gate="G0",
                    code="step-file-outside",
                    message=say(
                        "step {name} names {named}, which is not a file of the project",
                        name=repr(name),
                        named=named,
                    ),
                    path=path,
                    hint="a code step names a file by its path from the project's root; run "
                    "the analysis again rather than editing its results",
                )
            )
            continue
        lines = spec.get("lines")
        steps[name] = Step(
            name=name,
            script=named or script,
            digest=spec["digest"],
            source=path,
            lines=(lines[0], lines[1]) if lines else None,
            follows=tuple(spec.get("follows") or ()),
            function=spec.get("function") if named else None,
            at=spec.get("at") if named else None,
            commit=spec.get("commit") if named else None,
            unchecked=spec.get("unchecked") if named else None,
        )
    return Report(tuple(findings))


def _inside(relative: str) -> bool:
    """Whether a path a fragment names stays inside the project: relative, on no drive, and
    never climbing out of the folder it starts from."""
    pure = PurePosixPath(relative.replace("\\", "/"))
    return (bool(relative) and not pure.is_absolute() and ":" not in relative
            and ".." not in pure.parts)  # fmt: skip


def _read_cards(
    document: dict,
    path: Path,
    variables: dict[str, Variable],
    models: dict[str, Model],
) -> Report:
    """A fragment's variables and models, into the project's. A variable two scripts both
    declare must be declared alike; a model key is one model."""
    findings = []
    for name, variable in read_variables(document, path).items():
        known = variables.get(name)
        if known is not None and (known.kind, known.label, known.levels, known.reference) != (
            variable.kind, variable.label, variable.levels, variable.reference,
        ):  # fmt: skip
            findings.append(
                Finding(
                    gate="G0",
                    code="variable-declared-twice",
                    message=say(
                        "variable {name} is declared differently by two scripts", name=repr(name)
                    ),
                    path=path,
                    context=f"also declared in {known.source.name}",
                    hint="declare it the same way in both, or in one",
                )
            )
            continue
        variables.setdefault(name, variable)
    for key, model in read_models(document, path).items():
        if key in models:
            findings.append(
                Finding(
                    gate="G0",
                    code="duplicate-model",
                    message=say("model {key} is recorded twice", key=repr(key)),
                    path=path,
                    context=f"also recorded in {models[key].source.name}",
                )
            )
            continue
        models[key] = model
    return Report(tuple(findings))


def _models_into(
    models: dict[str, Model],
    variables: dict[str, Variable],
    values: dict[str, Value],
    tables: dict[str, Table],
) -> tuple[Report, dict[str, Value], dict[str, Table]]:
    """Each model's bindable values and its table, derived from its card.

    `{{results.model.<key>.kind}}` is the name the fit goes by, and `{{table.model_<key>}}`
    the outcome and each variable with the kind it was declared and how it entered: the
    model as the paper describes it is the model as it was fitted, not a retyping of it.
    """
    findings = []
    values, tables = dict(values), dict(tables)
    for model in models.values():
        for key, value in values_of(model).items():
            if key in values:
                findings.append(
                    Finding(
                        gate="G0",
                        code="duplicate-key",
                        message=say(
                            "{key} is a value of model {model} and is also emitted",
                            key=repr(value.key),
                            model=repr(model.key),
                        ),
                        path=model.source,
                        hint=say("keys under model.{model}. are the model's own", model=model.key),
                    )
                )
                continue
            values[key] = value
        key = f"model_{model.key}"
        if key in tables:
            findings.append(
                Finding(
                    gate="G0",
                    code="duplicate-table",
                    message=say(
                        "table {key} is model {model}'s and is also emitted",
                        key=repr(key),
                        model=repr(model.key),
                    ),
                    path=model.source,
                )
            )
            continue
        tables[key] = Table(
            key=key,
            columns=("Variable", "Declared as", "Entered as", "Levels"),
            rows=tuple(tuple(row) for row in table_rows(model, variables)),
            caption=f"{model.name}. {describe(model, variables)}",
            align=("left", "left", "left", "left"),
            quoted=True,
            source=model.source,
            generated=True,
        )
    return Report(tuple(findings)), values, tables
