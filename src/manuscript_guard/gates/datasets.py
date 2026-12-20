"""G1 — is a dataset's date the date of the data the results were computed from?

`dataset()` pins the date the data were extracted to the files' digest, and refuses a run on
other files. That is the emitter's check, made as the analysis runs. This one is made on
what is on disk, whichever emitter wrote it, and where the data themselves are not, in CI
and in a co-author's clone of a project on restricted data:

- the pin is the start of the digest of the files the fragment recorded reading
  (`dataset-pin-mismatch`), so a fragment written by hand, or by an emitter that did not
  check, cannot date other data;
- every fragment that read one of those files read the same file (`dataset-read-differs`):
  a model fitted on the new extraction, beside Methods that date the old one, is told
  where the files are missing as well as where they are there;
- every value under the role `dataset` is the date or the version its fragment's record
  holds (`dataset-value-unrecorded`): G2 does not warn of a dataset's date as typed, and a
  value that says it is one, with no record or another date, would be tied to nothing
  (round 1 of #392).

That the file at the path is still the file read is G1's `input-changed`, which names the
dataset whose date it makes stale.
"""

from __future__ import annotations

from manuscript_guard.contracts.project import Project
from manuscript_guard.contracts.results import Fragment, Results
from manuscript_guard.contracts.values import Value
from manuscript_guard.datasets import DATE_PARTS, dataset_digest, slug
from manuscript_guard.findings import Finding, Report
from manuscript_guard.said import ored, say

GATE = "G1"


def check_datasets(project: Project, results: Results) -> Report:
    """Each dataset's pin against its fragment's inputs, and every fragment that read its
    files against the files it pins."""
    del project  # the records are the whole of what is read
    report = Report()
    read_as: dict[str, list[tuple[Fragment, str]]] = {}
    for fragment in results.fragments:
        for declared in fragment.inputs:
            if isinstance(declared, dict) and declared.get("path") and declared.get("sha256"):
                read_as.setdefault(declared["path"], []).append((fragment, declared["sha256"]))
    for fragment in results.fragments:
        for name, record in sorted(fragment.datasets.items()):
            pinned = _pinned_inputs(fragment, name, record)
            if isinstance(pinned, Finding):
                report = report.with_findings(pinned)
                continue
            for path, digest in pinned.items():
                for other, other_digest in read_as.get(path, ()):
                    if other is not fragment and other_digest != digest:
                        report = report.with_findings(
                            _read_differs(name, record, path, fragment, other)
                        )
    by_path = {fragment.path: fragment for fragment in results.fragments}
    for value in results.values.values():
        if value.role == "dataset":
            problem = _unrecorded(value, by_path.get(value.source))
            if problem is not None:
                report = report.with_findings(problem)
    return report.with_counts(datasets_checked=sum(len(f.datasets) for f in results.fragments))


def _unrecorded(value: Value, fragment: Fragment | None) -> Finding | None:
    """The finding for a dataset's value that its fragment's record does not hold, or None."""
    parts = value.key.split(".")
    datasets = fragment.datasets if fragment else {}
    records = {slug(name): record for name, record in datasets.items()}
    record = records.get(parts[1]) if len(parts) == 3 and parts[0] == "dataset" else None
    held = None
    if record is not None:
        covers = record.get("covers") or {}
        held = {"extracted": record.get("extracted"), "covers_from": covers.get("from"),
                "covers_to": covers.get("to"),
                "version": record.get("version")}.get(parts[2])  # fmt: skip
    if held is not None and held == value.value:
        return None
    what = (say("no dataset record of its fragment holds it") if record is None
            else say("its dataset's record holds {held}", held=repr(held)) if held is not None
            else say("its dataset's record holds no such part"))  # fmt: skip
    return Finding(
        gate=GATE,
        code="dataset-value-unrecorded",
        message=say(
            "results.{key} says it identifies a dataset, {value}, and {what}",
            key=value.key,
            value=repr(value.value),
            what=what,
        ),
        path=value.source,
        hint=say(
            "emit it with dataset(), which records the date beside the files it is pinned to; "
            "a {date_parts} date or a version is no value to type into a fragment",
            date_parts=ored(DATE_PARTS),
        ),
    )


def _pinned_inputs(fragment: Fragment, name: str, record: dict) -> dict[str, str] | Finding:
    """The digest the fragment recorded for each of the dataset's files, where the pin is
    the start of theirs; otherwise the finding that says it is not."""
    recorded = {d["path"]: d for d in fragment.inputs if isinstance(d, dict) and d.get("path")}
    inputs = list(record.get("inputs") or ())
    missing = [path for path in inputs if path not in recorded]
    pin = str(record.get("fingerprint", ""))
    if missing:
        return _mismatch(fragment, name, record, say(
            "names {missing}, which this run did not record reading", missing=missing))  # fmt: skip
    digests = {path: str(recorded[path].get("sha256", "")) for path in inputs}
    whole = dataset_digest(sorted(digests.items()))
    accepted = {whole}
    if len(inputs) == 1:
        accepted.add(str(recorded[inputs[0]].get("raw_sha256", "")))
    if not pin or not any(digest.startswith(pin) for digest in accepted if digest):
        return _mismatch(fragment, name, record, say(
            "pins {pin}, and the data this run read are {digest}" if pin else
            "pins nothing, and the data this run read are {digest}",
            pin=pin, digest=whole[:16]))  # fmt: skip
    return digests


def _mismatch(fragment: Fragment, name: str, record: dict, what: str) -> Finding:
    return Finding(
        gate=GATE,
        code="dataset-pin-mismatch",
        message=say(
            "dataset {name}, dated as extracted on {extracted}, {what}",
            name=repr(name),
            extracted=record.get("extracted"),
            what=what,
        ),
        path=fragment.path,
        context=f"written {fragment.generated_at} by {fragment.generated_by}",
        hint=say(
            "re-run {script}: dataset() pins the date to the data it reads, "
            "and refuses other data",
            script=fragment.generated_by,
        ),
    )


def _read_differs(
    name: str, record: dict, path: str, fragment: Fragment, other: Fragment
) -> Finding:
    return Finding(
        gate=GATE,
        code="dataset-read-differs",
        message=say(
            "{reader} read {path} as other data than the extraction "
            "dataset.{slug}.extracted dates ({extracted}, in {file})",
            reader=other.path.name,
            path=path,
            slug=slug(name),
            extracted=record.get("extracted"),
            file=fragment.path.name,
        ),
        path=other.path,
        context=f"written {other.generated_at} by {other.generated_by}",
        hint=say(
            "re-run whichever of {script} and {other} read the "
            "old data, so that every result comes from the extraction the Methods date",
            script=other.generated_by,
            other=fragment.generated_by,
        ),
    )


def dataset_of(fragment: Fragment, path: str) -> tuple[str, dict] | None:
    """The dataset of `fragment` whose files include `path`, with its record, or None."""
    for name, record in sorted(fragment.datasets.items()):
        if path in (record.get("inputs") or ()):
            return name, record
    return None
