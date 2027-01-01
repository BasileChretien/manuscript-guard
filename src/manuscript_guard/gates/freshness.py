"""G1 — are the results still the results?

Three questions, in descending order of how badly a wrong answer would hurt:

1. Did a declared input file change after the fragment was written? Detected by hash, not
   by timestamp, because a data file can be regenerated with identical content, and
   because copying a tree resets every timestamp.
2. Was the script that produced the fragment modified afterwards?
3. Did anything else under the analysis directory change afterwards?

The first two fail. The third only warns: a shared helper may well have changed without
affecting any number, and blocking the build on that would train the author to switch the
gate off.
"""

from __future__ import annotations

import re
from pathlib import Path

from manuscript_guard import r_package
from manuscript_guard.contracts.project import Project
from manuscript_guard.contracts.results import HOW_TO_EMIT, Results
from manuscript_guard.datasets import slug
from manuscript_guard.digests import (
    DIGEST_SUFFIX,
    input_digest_matches,
    lockfile_digest_matches,
    read_digest,
    sha256_of,
    source_digest_matches,
)
from manuscript_guard.findings import INFO, WARN, Finding, Report
from manuscript_guard.gates.datasets import dataset_of
from manuscript_guard.gates.harvested import check_harvested, input_at_site, receipted
from manuscript_guard.ledger_entries import entry_digests_of
from manuscript_guard.other_computers import other_computer
from manuscript_guard.paths import SOURCE_SUFFIXES, lockfiles
from manuscript_guard.pointers import Pointer, pointer_at
from manuscript_guard.r_package import older_copy
from manuscript_guard.said import say
from manuscript_guard.vault import in_vault

GATE = "G1"

__all__ = ["SOURCE_SUFFIXES", "check_freshness"]


def check_r_emitter(project: Project, results: Results) -> Report:
    """The results an older R emitter wrote, and an older one installed (#807).

    The R package updates when somebody installs it again, and the tool and its skills name
    what the copy of their own release has. An older one is a warning at every stage: what it
    wrote is what the analysis found, and an analysis that stops for what it lacks says so.
    """
    report = Report()
    by_r = [f for f in results.fragments if f.tool.get("name") == r_package.NAME]
    old = [f for f in by_r if r_package.older(f.tool.get("version"))]
    if old:
        listed = [f"{f.path.name} ({f.tool['version']})" for f in old[:5]]
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="r-emitter-older",
                severity=WARN,
                message=say(
                    "results written by an older R emitter than the one this manuscript-guard "
                    "was released with ({version}): {files} and {more} more"
                    if len(old) > 5
                    else "results written by an older R emitter than the one this "
                    "manuscript-guard was released with ({version}): {files}",
                    version=r_package.shipped(),
                    files=listed,
                    more=len(old) - 5,
                ),
                path=old[0].path if len(old) == 1 else project.path("results"),
                hint=say(
                    "install it again in R, {install}, and run the scripts again",
                    install=r_package.INSTALL,
                ),
            )
        )
    clause = older_copy(project.root)
    if clause is not None and r_package.in_r(project.path("analysis"),
                                             [f.tool.get("name") for f in by_r]):  # fmt: skip
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="r-package-older",
                severity=WARN,
                message=clause,
                path=project.path("analysis"),
                hint=say("install it again in R: {install}", install=r_package.INSTALL),
            )
        )
    return report


def check_freshness(project: Project, results: Results) -> Report:
    report = check_r_emitter(project, results)
    analysis_dir = project.path("analysis")
    checked_inputs = 0

    for fragment in results.fragments:
        stamp = fragment.path.stat().st_mtime
        report = report.merge(_check_digest(fragment.path))

        for declared in fragment.inputs:
            checked_inputs += 1
            if in_vault(declared) is not None:
                # Outside the project, in the vault: held to design/vault.yaml's digest
                # (`gates/vault.py`), as a site's receipt holds an input at the site.
                continue
            if other_computer(declared["path"], project.root):
                # Not looked for, there or at a site's: a receipt has the digests of its own.
                report = report.with_findings(
                    input_at_site(fragment, declared) if receipted(fragment)
                    else _input_elsewhere(fragment, declared["path"]))  # fmt: skip
                continue
            input_path = project.root / declared["path"]
            # Before the file is read: a Git LFS or git-annex pointer stands where the data
            # is not fetched, and its own bytes are no evidence of a change (item 35).
            pointer = pointer_at(input_path)
            if pointer is not None:
                report = report.merge(_pointed(declared, pointer, fragment))
                continue
            if not input_path.exists() and receipted(fragment):
                # The data of a run at a site stay there: its receipt has their digests.
                report = report.with_findings(input_at_site(fragment, declared))
                continue
            if not input_path.exists():
                report = report.with_findings(
                    Finding(
                        gate=GATE,
                        code="input-missing",
                        message=say("input {path} no longer exists", path=declared['path']),
                        path=fragment.path,
                        hint=say(
                            "restore it, or re-run {generated_by}",
                            generated_by=fragment.generated_by,
                        ),
                    )
                )
                continue
            if isinstance(declared.get("entries"), dict):
                # The ledger read entry by entry: the results hold to those entries, and
                # another added or changed makes nothing stale (Drug_Japan D29).
                report = report.merge(_entries_read(declared, input_path, fragment))
                continue
            # `input_digest_matches` rather than a byte comparison, for the same reason the
            # script check below uses `source_digest_matches`: git rewrites line endings on
            # checkout, and a CSV handed out as LF where it was written as CRLF is the same
            # data. Before this, a fresh clone of a clean repository failed every input.
            if not input_digest_matches(input_path, declared["sha256"]):
                report = report.with_findings(
                    Finding(
                        gate=GATE,
                        code="input-changed",
                        message=_changed(fragment, declared["path"]),
                        path=fragment.path,
                        context=f"written {fragment.generated_at} by {fragment.generated_by}",
                        hint=say(
                            "re-run {generated_by}, with the date of the new extraction and its "
                            "pin"
                            if dataset_of(fragment, declared["path"])
                            else "re-run {generated_by}",
                            generated_by=fragment.generated_by,
                        ),
                    )
                )

        report = report.merge(_check_environment(project, fragment))
        report = report.merge(check_harvested(project, fragment))

        if other_computer(fragment.generated_by, project.root):
            report = report.with_findings(_script_elsewhere(fragment))
            continue
        script_path = project.root / fragment.generated_by
        if receipted(fragment) and script_path.exists():
            # The numbers are the site's run, and the script is held to the one it ran
            # (`gates/harvested.py`), not to the one the centre had when it harvested.
            continue
        if not script_path.exists():
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="script-missing",
                    message=say(
                        "the script that produced these results is gone: {generated_by}",
                        generated_by=fragment.generated_by,
                    ),
                    path=fragment.path,
                    hint="results with no reproducible origin cannot back a claim",
                )
            )
        else:
            # By digest when the fragment records one, by mtime otherwise. The mtime test
            # was the only test, and `touch` defeats it: edit the analysis, stamp the
            # fragment forward, and the change was invisible. G1's own docstring says
            # hashes are used "because timestamps lie" — which was true of the inputs and
            # not of the code that read them. Fragments written before this field existed
            # still get the old test, so an older project degrades rather than breaking.
            #
            # `source_digest_matches` rather than a byte comparison, because git rewrites
            # line endings on checkout and CRLF instead of LF cannot change what a script
            # computed. Comparing bytes reported `script-newer` for a script nobody had
            # touched: recorded on Windows, checked out on Linux, and the gate fired on a
            # clean tree. It accepts the raw digest too, so fragments written before that
            # distinction existed keep verifying.
            declared = fragment.generated_by_sha256
            changed = (
                not source_digest_matches(script_path, declared)
                if declared
                else script_path.stat().st_mtime > stamp
            )
            if changed:
                report = report.with_findings(
                    Finding(
                        gate=GATE,
                        code="script-newer",
                        message=say(
                            "{generated_by} has changed since it wrote {file}",
                            generated_by=fragment.generated_by,
                            file=fragment.path.name,
                        ),
                        path=script_path,
                        hint=say("re-run {generated_by}", generated_by=fragment.generated_by),
                    )
                )

    if results.fragments and analysis_dir.exists():
        newest_fragment = max(f.path.stat().st_mtime for f in results.fragments)
        declared_scripts = {
            (project.root / f.generated_by).resolve() for f in results.fragments
            if not other_computer(f.generated_by, project.root)
        }  # fmt: skip
        for path in sorted(analysis_dir.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in SOURCE_SUFFIXES:
                continue
            if path.resolve() in declared_scripts:
                continue
            if path.stat().st_mtime > newest_fragment:
                report = report.with_findings(
                    Finding(
                        gate=GATE,
                        code="analysis-newer",
                        severity=WARN,
                        message=say(
                            "{rel} changed after the newest results fragment",
                            rel=_rel(path, project.root),
                        ),
                        path=path,
                        hint="if any results depend on it, re-run them",
                    )
                )

    report = report.merge(_check_built_document(project))
    return report.with_counts(
        fragments_checked=len(results.fragments), inputs_checked=checked_inputs
    )


def _input_elsewhere(fragment, path: str) -> Finding:
    """An input a results file names on another computer: an error, as one that is gone is,
    since nothing says whether it changed (Basile, 2026-12-26)."""
    return Finding(
        gate=GATE,
        code="input-missing",
        message=say(
            "input {path} is named on another computer, and is not looked for, so nothing says "
            "whether it changed",
            path=path,
        ),
        path=fragment.path,
        hint=say(
            "on Windows just looking for it signs you in to that computer; give the shared folder "
            "a drive letter, as in `Z:/data.csv`, or copy the file into the project, name it so "
            "in {generated_by}, and run that again",
            generated_by=fragment.generated_by,
        ),
    )


def _script_elsewhere(fragment) -> Finding:
    return Finding(
        gate=GATE,
        code="script-missing",
        message=say(
            "the script that produced these results is named on another computer, and is not "
            "looked for: {generated_by}",
            generated_by=fragment.generated_by,
        ),
        path=fragment.path,
        hint="on Windows just looking for it signs you in to that computer; copy the script into "
        "analysis/ and run it there",
    )


def _changed(fragment, path: str) -> str:
    """That `path` changed, with what it makes stale beyond the results: the date of a dataset
    it is one of the files of, which the Methods print as the date of the data they describe."""
    found = dataset_of(fragment, path)
    if found is None:
        return say("input {path} changed since these results were written", path=path)
    name, record = found
    return say(
        "input {path} changed since these results were written, and dataset.{dataset}.extracted "
        "dates the data as they were ({day})",
        path=path,
        dataset=slug(name),
        day=record.get("extracted"),
    )


def _entries_read(declared: dict, path: Path, fragment) -> Report:
    """Each entry of the ledger the analysis read (`Emitter.literature`) that is gone or
    changed since the results were written, by the digest of its own text. A fragment
    written before the emitter read entries records the file whole, and is held to it."""
    now = entry_digests_of(path)
    report = Report()
    for key, digest in declared["entries"].items():
        if now.get(key) == digest:
            continue
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="input-changed",
                message=say(
                    "ledger entry {key} is gone from {path} since these results were written"
                    if key not in now
                    else "ledger entry {key} changed in {path} since these results were written",
                    key=key,
                    path=declared["path"],
                ),
                path=fragment.path,
                context=f"written {fragment.generated_at} by {fragment.generated_by}",
                hint=say("re-run {generated_by}", generated_by=fragment.generated_by),
            )
        )
    return report


def _pointed(declared: dict, pointer: Pointer, fragment) -> Report:
    """An input whose content is not here, only the pointer to it. The pointer names the
    content by its SHA-256 and its size, or by a size and another digest: what it names is
    compared with the raw-byte digest and the size the emitter recorded. The same content is
    accepted as unchanged without the data, a different size or digest is a change, and a
    pointer that cannot be compared is a warning, since nothing says either way."""
    name = declared["path"]
    raw, size = declared.get("raw_sha256"), declared.get("bytes")
    by_size = pointer.size is not None and size is not None and pointer.size != size
    by_digest = pointer.sha256 is not None and raw is not None and pointer.sha256 != raw
    if by_size or by_digest:
        return Report((Finding(
            gate=GATE,
            code="input-changed",
            message=say(
                "input {name} is a {tool} pointer to other content than these "
                "results were written from",
                name=name,
                tool=pointer.tool,
            ),
            path=fragment.path,
            context=f"written {fragment.generated_at} by {fragment.generated_by}",
            hint=say("fetch it and re-run {generated_by}", generated_by=fragment.generated_by),
        ),))  # fmt: skip
    if pointer.sha256 is not None and raw is not None:
        return Report((Finding(
            gate=GATE,
            code="input-by-pointer",
            severity=INFO,
            message=say(
                "input {name} is not fetched; its {tool} pointer names the "
                "content these results were written from",
                name=name,
                tool=pointer.tool,
            ),
            path=fragment.path,
        ),))  # fmt: skip
    why = (
        say(
            "these results were written before the emitter recorded the digest a pointer is "
            "compared with"
        ) if raw is None
        else say(
            "the pointer names its content by {named_by}, not by its SHA-256",
            named_by=pointer.named_by,
        )
    )  # fmt: skip
    return Report((Finding(
        gate=GATE,
        code="input-not-fetched",
        severity=WARN,
        message=say(
            "input {name} is not fetched, only its {tool} pointer, and whether it "
            "is what these results were written from is not known: {why}",
            name=name,
            tool=pointer.tool,
            why=why,
        ),
        path=fragment.path,
        hint=say(
            "fetch it to check it, or re-run {generated_by} where it is fetched, so "
            "that the results record the digest its pointer names",
            generated_by=fragment.generated_by,
        ),
    ),))  # fmt: skip


def _check_environment(project: Project, fragment) -> Report:
    """Whether the packages pinned when these results were written are pinned still.

    A lockfile records what the analysis ran with: `renv.lock`, `uv.lock`, a requirements
    file. One that changed, went, or appeared since the results were written means a re-run
    may run with other packages, and a result can move with them. A warning: the numbers on
    disk are still the ones the analysis wrote. A fragment written before the emitter
    recorded the environment says nothing here.
    """
    report = Report()
    if fragment.environment is None:
        return report
    recorded = {entry["path"]: entry["sha256"] for entry in fragment.environment}
    now = {
        str(path.relative_to(project.root)).replace("\\", "/"): path
        for path in lockfiles(project.root)
    }
    for name in sorted(set(recorded) | set(now)):
        if name not in now:
            said = say(
                "{name} pinned the packages these results were written with, and is gone",
                name=name,
            )
        elif name not in recorded:
            said = say("{name} was not there when these results were written", name=name)
        elif not lockfile_digest_matches(now[name], recorded[name]):
            said = say("{name} changed since these results were written", name=name)
        else:
            continue
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="environment-changed",
                severity=WARN,
                message=said,
                path=fragment.path,
                context=f"written {fragment.generated_at} by {fragment.generated_by}",
                hint=say(
                    "re-run {generated_by} with the packages as they are pinned now",
                    generated_by=fragment.generated_by,
                ),
            )
        )
    return report


def _check_built_document(project: Project) -> Report:
    """Is the .docx on disk the one this manuscript would produce?

    Nothing checked. A stale `build/manuscript.docx` beside changed sources passed silently,
    and that is the file a co-author opens and a journal receives — edit the manuscript,
    forget to rebuild, and every gate stays green over a document holding the old number.
    Rebuilding is cheap; knowing you need to is the part that was missing.

    Only checked when a document exists and carries the stamp `build` writes beside it, so
    a project that has never built, or built with an older version, is not nagged.

    Four files in `build/` are not built documents and are left out. The annotated copy,
    which the build leaves unstamped on purpose so that one document carries the stamp, was
    reported unstamped after every annotated build, and rebuilding could not clear it
    (Drug_Japan D21). Word's owner file, `~$` and the rest of the name, which Word writes
    beside a document it has open, was reported as a document of its own (Drug_Japan D31).
    The copy `build` keeps of a document someone changed, which is theirs to import or to
    delete, and which no build makes current. And the response to the reviewers, which `respond`
    writes from the round's note: it is no copy of the paper.
    """
    from manuscript_guard.audit import is_lock_file
    from manuscript_guard.build.document import ANNOTATED, SOURCE_STAMP
    from manuscript_guard.build.kept import is_kept_copy
    from manuscript_guard.build.response import DOCUMENT as RESPONSE
    from manuscript_guard.gates.review import document_digest

    report = Report()
    build_dir = project.path("build")
    if not build_dir.exists():
        return report

    for document in sorted(build_dir.glob("*.docx")):
        if (document.name in (ANNOTATED, RESPONSE) or is_lock_file(document)
                or is_kept_copy(document.name)):  # fmt: skip
            continue
        stamp = document.with_name(document.name + SOURCE_STAMP)
        if not stamp.exists():
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="document-unstamped",
                    severity=WARN,
                    message=say(
                        "{name} carries no record of the source it was built "
                        "from, so nothing can tell whether it is current",
                        name=document.name,
                    ),
                    path=document,
                    hint="rebuild with `manuscript-guard build`; a document older than this "
                    "check is not evidence of anything",
                )
            )
            continue
        report = report.merge(_citations_not_live(document))
        # Capped: a digest line is 80 bytes, and this is read by a command documented as
        # safe to run on a manuscript someone sent you. An 8 MB sidecar was read whole.
        with stamp.open("rb") as handle:
            head = handle.read(4096)
        recorded = head.decode("utf-8", "replace").split()[0].strip() if head.split() else ""
        if recorded == document_digest(project):
            continue
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="document-stale",
                message=say(
                    "{name} was built from a different manuscript than the one on disk",
                    name=document.name,
                ),
                path=document,
                hint=_no_build_makes_it(project, document)
                or "rebuild with `manuscript-guard build`; this is the file a co-author "
                "opens, and it currently disagrees with the source every gate just passed",
            )
        )
    return report


def _no_build_makes_it(project: Project, document: Path) -> str | None:
    """What clears a supplement's document once the paper has no supplement, which building
    again does not: the finding stood, and stopped `submit`, whatever was built (2027-01-01)."""
    from manuscript_guard.gates.numbers import SUPPLEMENTARY, has_supplement

    if document.name != f"{SUPPLEMENTARY}.docx" or has_supplement(project.path("manuscript")):
        return None
    return say("the paper has no supplement now, so no build writes {name} again: move it out of "
               "the build folder", name=document.name)  # fmt: skip


#: A reference list citeproc formatted, as pandoc writes it: the list's bookmark, `refs`,
#: and straight after it its first entry's, `ref-<key>`. A bookmark `ref-...` alone is no
#: list: pandoc bookmarks a heading by its id, "Ref-seq results" as `ref-seq-results`
#: (round 1 of #811).
_FORMATTED_REFERENCE = re.compile(
    rb'w:name="refs"[^>]*/>\s*<w:bookmarkStart\b[^>]*\bw:name="ref-[^"]'
)


def _citations_not_live(document: Path) -> Report:
    """A note where a built document's citations are text rather than Zotero fields.

    Read from the document, never from Zotero: what its build recorded of how its citations
    were made (`roundtrip.cited_of`), and a reference list formatted as text in it, so that a
    document citing nothing is noted of nothing. A note at every stage: an offline build is
    what CI and a co-author without Zotero make, and a journal may want the text; the author
    who wanted Word's Zotero plugin to keep working learns here that it has nothing to work
    on (the bisphosphonates paper, 2026-11-25)."""
    from manuscript_guard.roundtrip import LIVE_CITATIONS, RoundTripError, cited_of
    from manuscript_guard.safexml import UnsafeDocument, open_archive, read_member

    # Opened with the size caps every document from elsewhere gets: `check` is run on
    # projects someone sent.
    try:
        with open_archive(document) as archive:
            body = read_member(archive, "word/document.xml")
        if cited_of(document) == LIVE_CITATIONS:
            return Report()
    except (RoundTripError, UnsafeDocument, UnicodeDecodeError):
        # Properties that are not UTF-8 are not a record this can read (round 1 of #811).
        return Report()
    if not _FORMATTED_REFERENCE.search(body):
        return Report()
    return Report(
        (
            Finding(
                gate=GATE,
                code="citations-not-live",
                severity=INFO,
                message=say(
                    "{name} was built --offline: its citations and reference "
                    "list are formatted text, not Zotero fields, so Word's Zotero plugin cannot "
                    "refresh, restyle or add to them",
                    name=document.name,
                ),
                path=document,
                hint="for Zotero fields, open Zotero with Better BibTeX and run `manuscript-guard "
                "build` without --offline; the build says what stops a live one",
            ),
        )
    )


def _check_digest(path: Path) -> Report:
    """Has the fragment been edited since the analysis wrote it?"""
    declared = read_digest(path)
    if declared is None:
        return Report(
            (
                Finding(
                    gate=GATE,
                    # A failure, not a warning. A fragment with no sidecar is a file nobody
                    # can show was written by an analysis, and the emitter always writes
                    # one — so its absence means the file was made some other way. Hand-write
                    # `results/national.json` with a headline estimate and a confidence
                    # interval the analysis never produced, omit the sidecar, and while this
                    # was a warning the whole thing passed `check --submission` cleanly.
                    # Deferred to `analysis` by the stage policy, since at `design` there is
                    # no analysis to have written anything.
                    code="no-digest",
                    message=say(
                        "{file} has no {digest_suffix} sidecar, so nothing shows an "
                        "analysis wrote it",
                        file=path.name,
                        digest_suffix=DIGEST_SUFFIX,
                    ),
                    path=path,
                    hint=say(
                        "re-run the analysis, which writes it through {how_to_emit}; a "
                        "fragment written by hand cannot be a result",
                        how_to_emit=HOW_TO_EMIT,
                    ),
                ),
            )
        )
    actual = sha256_of(path)
    if actual == declared:
        return Report()
    return Report(
        (
            Finding(
                gate=GATE,
                code="results-edited",
                message=say("{file} has been modified since the analysis wrote it", file=path.name),
                path=path,
                context=f"declared {declared[:12]}…, actual {actual[:12]}…",
                hint="results are machine-written; change the analysis and re-run it "
                "rather than editing this file",
            ),
        )
    )


def _rel(path: Path, root: Path) -> str:
    try:
        return str(path.relative_to(root)).replace("\\", "/")
    except ValueError:
        return str(path)
