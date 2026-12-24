"""`audit --package PKG.zip|DIR`: a package `manuscript-guard package` or `deposit` wrote, held
to its own records, for an editor or a referee who was sent it with a paper (DESIGN.md, "A
package held to its own manifest").

Read: MANIFEST.yaml against its schema; each file it lists, there with the bytes and SHA-256 it
lists; SHA256SUMS, the same files and digests, the manifest's own among them; the files neither
lists; `checks: SKIPPED`; what was withheld, and why; each results file against its `.sha256`
and its `generated_by_sha256` against the script the package holds at `generated_by`; each
receipt a harvested results file names, its output's digest against the fragment's; and the
results digest VERIFICATION.json records, against the results packaged. VERIFICATION.json's
gate counts are quoted as the authors' check, not judged again. Nothing is run: `verify` is the
reader's to run, in a container or a virtual machine (`WORDING`).

`--strict` counts a file missing or different from what the manifest or SHA256SUMS lists, a
manifest that cannot be read, a results file whose bytes are not those its `.sha256` records,
and one whose script is not the script packaged beside it (decision 8 of the editor and referee
layer); nothing else.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath, PureWindowsPath

from manuscript_guard.auditing.report import PACKAGE, Item
from manuscript_guard.auditing.unpack import MANIFEST
from manuscript_guard.findings import FAIL, INFO, WARN, cut, lines_withheld
from manuscript_guard.said import in_turn, ours, say

GATE = "audit"
SUMS = "SHA256SUMS"
VERIFICATION = "VERIFICATION.json"
SCHEMA = "manuscript-guard/package/1"
#: The largest MANIFEST.yaml or VERIFICATION.json read.
LARGEST_RECORD = 16 << 20
#: Printed every time a package is read (the design of the editor and referee layer).
WORDING = (
    "Every file is the one the package's own manifest lists, and each result names the script "
    "packaged beside it. That shows the package is whole as written. Anyone who changes a file "
    "can write a new manifest, so it says nothing of who made the package or whether the "
    "analysis is right. `manuscript-guard verify`, run in the unpacked folder, re-runs the "
    "analysis: that runs the authors' code on your machine, so do it in a container or a "
    "virtual machine, and only where the inputs are packaged."
)
_SUM_LINE = re.compile(r"([0-9a-f]{64}) [ *](.+)")


@dataclass
class PackageRead:
    """What `--package` read, and what it found."""

    given: Path
    root: Path
    listed: int = 0
    summed: int | None = None
    files: int = 0
    results: int = 0
    by_script: int = 0
    receipts: int = 0
    results_dir: Path | None = None
    packaged_with: str | None = None
    #: What the manifest lists as left out, each with why, and the files it lists, each with
    #: its digest: what `verify --package` runs by.
    withheld: dict[str, str] = field(default_factory=dict)
    digests: dict[str, str] = field(default_factory=dict)
    found: list[Item] = field(default_factory=list)

    def tell(self, code: str, message: str, severity: str = WARN, counted: bool = False,
            context: str | None = None) -> None:  # fmt: skip
        self.found.append(Item(PACKAGE, GATE, code, message, severity, counted, self.given,
                               context=context))  # fmt: skip


def _digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _inside(root: Path, name: str) -> Path | None:
    """The file `name` stands for in the package, None where it would be outside it: as
    `unpack` reads a member's name, a colon refused only on Windows, or as a drive."""
    from manuscript_guard.auditing.unpack import windows

    if (not name or name.startswith(("/", "\\")) or "\\" in name or "\0" in name
            or PureWindowsPath(name).drive or (windows() and ":" in name)):  # fmt: skip
        return None
    parts = PurePosixPath(name).parts
    if ".." in parts:
        return None
    return root.joinpath(*parts)


def _all_files(root: Path) -> list[str]:
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())


def check(given: Path, root: Path) -> PackageRead:
    """The package at `root`, as `given` names it, held to its own records."""
    read = PackageRead(given, root)
    manifest = _manifest(read)
    listed: dict[str, dict] = {}
    if manifest is not None:
        read.packaged_with = str(manifest.get("packaged_with") or "") or None
        listed = _listed_files(read, manifest)
        _checks_and_withheld(read, manifest)
    sums = _sums(read)
    present = _all_files(root)
    read.files = len(present)
    _held(read, listed, sums)
    _unlisted(read, present, listed, sums)
    _results(read, manifest)
    _verification(read)
    return read


def _manifest(read: PackageRead) -> dict | None:
    from manuscript_guard.contracts._schema import validate

    path = read.root / MANIFEST
    if path.stat().st_size > LARGEST_RECORD:
        read.tell(
            "package-manifest-invalid",
            say(
                "{manifest} is over {largest_record} bytes, and was not read",
                manifest=MANIFEST,
                largest_record=LARGEST_RECORD,
            ),
            FAIL,
            True,
        )
        return None
    try:
        import yaml

        document = yaml.safe_load(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001 - whatever the parser raises is about this file
        read.tell(
            "package-manifest-invalid",
            say("{manifest} cannot be read: {exc}", manifest=MANIFEST, exc=str(exc)),
            FAIL,
            True,
        )
        return None
    report = validate(document, "package", path)
    if not report.ok:
        read.tell(
            "package-manifest-invalid",
            say(
                "{manifest} is not a manifest of the shape {schema}: {why}",
                manifest=MANIFEST,
                schema=SCHEMA,
                why=in_turn([ours(f.message) for f in report.findings[:5]]),
            ),
            FAIL,
            True,
        )
        return None
    return document


def _listed_files(read: PackageRead, manifest: dict) -> dict[str, dict]:
    listed: dict[str, dict] = {}
    for entry in manifest["files"]:
        name = entry["file"]
        if _inside(read.root, name) is None:
            read.tell(
                "package-manifest-invalid",
                say(
                    "{manifest} lists {name}, which is not a path inside the package",
                    manifest=MANIFEST,
                    name=repr(name),
                ),
                FAIL,
                True,
            )
            continue
        listed[name] = entry
        read.digests[name] = entry["sha256"]
    read.listed = len(listed)
    return listed


def _checks_and_withheld(read: PackageRead, manifest: dict) -> None:
    checks = str(manifest.get("checks") or "")
    if checks.upper().startswith("SKIPPED"):
        read.tell("package-checks-skipped", "the manifest says the package was made with its "
                 "checks skipped", context=checks)  # fmt: skip
    for held in manifest.get("withheld") or []:
        read.withheld[str(held["path"])] = str(held["why"])
        read.tell(
            "package-withheld",
            say("{path}: withheld, {why}", path=held["path"], why=held["why"]),
            INFO,
        )


def _sums(read: PackageRead) -> dict[str, str] | None:
    path = read.root / SUMS
    if not path.is_file():
        read.tell("package-sums-missing", say("the package has no {sums}", sums=SUMS))
        return None
    sums: dict[str, str] = {}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError) as exc:
        read.tell(
            "package-sums-missing", say("{sums} cannot be read: {exc}", sums=SUMS, exc=str(exc))
        )
        return None
    for number, line in enumerate(lines, 1):
        found = _SUM_LINE.fullmatch(line)
        if line.strip() and found is None:
            read.tell(
                "package-sums-differ",
                say("{sums} line {number} is not a digest and a path", sums=SUMS, number=number),
                context=cut(line, 120),
            )
        elif found is not None:
            sums[found[2]] = found[1]
    read.summed = len(sums)
    return sums


def _held(read: PackageRead, listed: dict[str, dict], sums: dict[str, str] | None) -> None:
    """Each file the manifest or SHA256SUMS lists, there with the bytes and digest each
    records; said once a file. The manifest's own line of SHA256SUMS is held once, below
    (round 1 of #487: it was held here as well, and an edited manifest counted twice)."""
    names = [*listed, *(name for name in sums or {}
                        if name not in listed and name not in (MANIFEST, SUMS))]  # fmt: skip
    for name in names:
        path = _inside(read.root, name)
        entry = listed.get(name)
        if path is None:
            read.tell(
                "package-sums-differ",
                say(
                    "{sums} lists {name}, which is not a path inside the package",
                    sums=SUMS,
                    name=repr(name),
                ),
            )
            continue
        if not path.is_file():
            by = MANIFEST if entry is not None else SUMS
            read.tell(
                "package-file-missing",
                say("{name}: {by} lists it, and the package does not hold it", name=name, by=by),
                FAIL,
                True,
            )
            continue
        actual, size = _digest(path), path.stat().st_size
        wrong = []
        if entry is not None and (entry["sha256"] != actual or entry["bytes"] != size):
            wrong.append(
                say(
                    "{manifest} lists {bytes} bytes, SHA-256 {digest}",
                    manifest=MANIFEST,
                    bytes=entry["bytes"],
                    digest=entry["sha256"][:12],
                )
            )
        summed = (sums or {}).get(name)
        if summed is not None and summed != actual:
            wrong.append(say("{sums} lists SHA-256 {digest}", sums=SUMS, digest=summed[:12]))
        if wrong:
            read.tell(
                "package-file-changed",
                say(
                    "{name}: {wrong}; the file holds {size} bytes, SHA-256 {digest}",
                    name=name,
                    wrong=wrong[0]
                    if len(wrong) == 1
                    else say("{first}, and {rest}", first=wrong[0], rest=wrong[1]),
                    size=size,
                    digest=actual[:12],
                ),
                FAIL,
                True,
            )
        elif entry is not None and sums is not None and summed is None:
            read.tell(
                "package-sums-differ",
                say(
                    "{name}: {manifest} lists it and {sums} does not",
                    name=name,
                    manifest=MANIFEST,
                    sums=SUMS,
                ),
            )
    if sums is not None and listed and MANIFEST not in sums:
        read.tell(
            "package-sums-differ",
            say(
                "{sums} does not list {manifest}, so nothing records the manifest's own digest",
                sums=SUMS,
                manifest=MANIFEST,
            ),
        )
    elif sums is not None and MANIFEST in sums and sums[MANIFEST] != _digest(read.root / MANIFEST):
        read.tell(
            "package-file-changed",
            say(
                "{manifest}: {sums} lists SHA-256 {digest}, and the manifest is not that file",
                manifest=MANIFEST,
                sums=SUMS,
                digest=sums[MANIFEST][:12],
            ),
            FAIL,
            True,
        )


def _unlisted(read: PackageRead, present: list[str], listed: dict[str, dict],
              sums: dict[str, str] | None) -> None:  # fmt: skip
    for name in present:
        if name in listed or name in (MANIFEST, SUMS) or name in (sums or {}):
            continue
        read.tell(
            "package-file-unlisted",
            say(
                "{name}: in the package, and neither {manifest} nor {sums} lists it",
                name=name,
                manifest=MANIFEST,
                sums=SUMS,
            ),
        )


def _results_dir(root: Path) -> Path:
    """The results folder the packaged paper.yaml names, `results` by default."""
    import yaml

    folder = "results"
    try:
        paper = yaml.safe_load((root / "paper.yaml").read_text(encoding="utf-8"))
        named = ((paper or {}).get("paths") or {}).get("results")
        folder = named if isinstance(named, str) and named else folder
    except Exception:  # noqa: BLE001 - the default folder, where paper.yaml says nothing readable
        pass
    return _inside(root, folder.strip("/")) or root / "results"


def _results(read: PackageRead, manifest: dict | None) -> None:
    folder = _results_dir(read.root)
    if not folder.is_dir():
        read.tell("package-no-results", "the package holds no results folder", INFO)
        return
    read.results_dir = folder
    withheld = {str(held["path"]) for held in (manifest or {}).get("withheld") or []}
    # A file only: a folder named as one is no results file (round 1 of #487).
    for path in sorted(p for p in folder.glob("*.json") if p.is_file()):
        read.results += 1
        _result(read, path, withheld)


def _result(read: PackageRead, path: Path, withheld: set[str]) -> None:
    from manuscript_guard.digests import DIGEST_SUFFIX, source_digest_matches

    name = path.relative_to(read.root).as_posix()
    sidecar = path.with_name(path.name + DIGEST_SUFFIX)
    if not sidecar.is_file():
        read.tell(
            "package-result-no-digest",
            say(
                "{name}: no {digest_suffix} beside it, so "
                "nothing records the bytes the analysis wrote",
                name=name,
                digest_suffix=DIGEST_SUFFIX,
            ),
        )
    else:
        recorded = sidecar.read_text(encoding="utf-8", errors="replace").split()
        if not recorded or recorded[0] != _digest(path):
            read.tell(
                "package-result-edited",
                say(
                    "{name}: its bytes are not those its "
                    "{digest_suffix} records, so it is not the file the analysis wrote",
                    name=name,
                    digest_suffix=DIGEST_SUFFIX,
                ),
                FAIL,
                True,
            )
    try:
        document = json.loads(path.read_bytes().decode("utf-8").removeprefix(chr(0xFEFF)))
        provenance = document["provenance"]
        script = str(provenance["generated_by"])
    except (OSError, ValueError, KeyError, TypeError) as exc:
        read.tell(
            "package-result-unreadable",
            say(
                "{name}: not a results file the audit can read ({error})",
                name=name,
                error=exc.__class__.__name__,
            ),
        )
        return
    at = _inside(read.root, script)
    if at is None or not at.is_file():
        read.tell(
            "package-script-missing",
            say(
                "{name}: written by {script}, which the package does not hold (the manifest says "
                "it was withheld)"
                if script in withheld
                else "{name}: written by {script}, which the package does not hold",
                name=name,
                script=script,
            ),
        )
    elif not provenance.get("generated_by_sha256"):
        read.tell(
            "package-result-unpinned",
            say(
                "{name}: records no digest of {script}, so nothing ties it to the script packaged",
                name=name,
                script=script,
            ),
        )
    elif not source_digest_matches(at, str(provenance["generated_by_sha256"])):
        read.tell(
            "package-result-not-by-script",
            say(
                "{name}: not written by the script packaged "
                "beside it: {script} is not the script whose digest it records",
                name=name,
                script=script,
            ),
            FAIL,
            True,
        )
    else:
        read.by_script += 1
    harvested = provenance.get("harvested")
    if isinstance(harvested, dict) and isinstance(harvested.get("receipt"), dict):
        _receipt(read, name, harvested)


def _receipt(read: PackageRead, name: str, harvested: dict) -> None:
    """The site's receipt a harvested results file names, its output's digest against the
    one the results file was read from."""
    from manuscript_guard.digests import input_digest_matches
    from manuscript_guard.harvest import HarvestError, read_receipt, run_of

    recorded = harvested["receipt"]
    where = str(recorded.get("path", ""))
    path = _inside(read.root, where)
    if path is None or not path.is_file():
        read.tell(
            "package-receipt-not-packaged",
            say(
                "{name}: harvested under the receipt {receipt}, which the package does not hold",
                name=name,
                receipt=where or say("(no path)"),
            ),
            INFO,
        )
        return
    read.receipts += 1
    if not input_digest_matches(path, str(recorded.get("sha256", ""))):
        read.tell(
            "package-receipt-differs",
            say(
                "{name}: {where} is not the receipt it was harvested under", name=name, where=where
            ),
        )
        return
    try:
        run = run_of(read_receipt(path), harvested["spec"]["key"])
    except (HarvestError, KeyError, TypeError):
        run = None
    output = str(harvested.get("output", ""))
    outs = [out for out in (run or {}).get("outputs", []) if out.get("path") == output]
    if not outs or outs[0].get("sha256") != harvested.get("sha256"):
        read.tell(
            "package-receipt-output-differs",
            say(
                "{name}: the receipt {where} records no "
                "output {output} with the digest it was harvested from",
                name=name,
                where=where,
                output=output,
            ),
        )


def _verification(read: PackageRead) -> None:
    """VERIFICATION.json, where the package holds one: its check quoted, its results digest
    held to the results packaged; the other digests are of the authors' project."""
    from manuscript_guard.assurance import results_digest

    path = read.root / VERIFICATION
    if not path.is_file():
        return
    try:
        if path.stat().st_size > LARGEST_RECORD:
            raise ValueError("too large to read")
        record = json.loads(path.read_text(encoding="utf-8"))
        check, digests = record["check"], record["digests"]
        gates = check["gates"]
        # Of the shape `deposit` writes, or said unreadable: a list where a mapping is, or a
        # digest that is no string, raised on the way (round 1 of #487).
        if not (isinstance(check, dict) and isinstance(gates, dict)
                and isinstance(digests, dict)):  # fmt: skip
            raise ValueError("its check, gates or digests are not of the shape deposit writes")
        computed = results_digest(read.results_dir or read.root / "results")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        read.tell(
            "package-verification-unreadable",
            say("{verification} cannot be read: {exc}", verification=VERIFICATION, exc=str(exc)),
        )
        return
    failing = sorted(gate for gate, said in gates.items()
                     if isinstance(said, dict) and said.get("failing"))  # fmt: skip
    quoted = say(
        "`check --stage submission` passed"
        if check.get("passed")
        else "`check --stage submission` did not pass"
    )
    if failing:
        quoted = say("{quoted}, failing in {gates}", quoted=quoted, gates=failing)
    read.tell(
        "package-verification-quoted",
        say(
            "{verification} says {quoted}: the authors' check, quoted and not run again; its "
            "digests of the manuscript and of the title page are of the authors' project, and not "
            "recomputed",
            verification=VERIFICATION,
            quoted=quoted,
        ),
        INFO,
    )
    if digests.get("results_sha256") != computed:
        read.tell(
            "package-verification-differs",
            say(
                "{verification} records a digest of the "
                "results that the results packaged do not give (a results file withheld, "
                "or one changed since)",
                verification=VERIFICATION,
            ),
        )


def counts(read: PackageRead) -> dict[str, int]:
    return {"package_files": read.files, "package_listed": read.listed,
            "package_results": read.results, "package_results_by_script": read.by_script,
            "package_receipts": read.receipts,
            "package_counted": sum(item.counted for item in read.found)}  # fmt: skip


def summary(read: PackageRead) -> str:
    sums = ("no SHA256SUMS" if read.summed is None
            else f"{read.summed} line{'s' if read.summed != 1 else ''} of SHA256SUMS")
    return (f"{read.files} file{'s' if read.files != 1 else ''} in the package; {read.listed} "
            f"listed in {MANIFEST}, {sums}; {read.results} results file"
            f"{'s' if read.results != 1 else ''}, {read.by_script} with the digest of the "
            f"script packaged beside it; {read.receipts} receipt"
            f"{'s' if read.receipts != 1 else ''} read")  # fmt: skip


def render(read: PackageRead, show) -> list[str]:
    """The section: what was read, the findings, and the wording printed every time."""
    lines = [f"  {show(read.given)}: {summary(read)}"
             + (f"; packaged with {read.packaged_with}" if read.packaged_with else "") + "."]
    for heading, chosen in (
        ("A FILE THAT DIFFERS FROM WHAT THE PACKAGE LISTS, OR A RESULT NOT WRITTEN BY THE "
         "SCRIPT PACKAGED BESIDE IT (counted by --strict):", lambda i: i.counted),
        ("Warnings (not counted by --strict):", lambda i: not i.counted and i.severity == WARN),
        ("Notes:", lambda i: not i.counted and i.severity == INFO),
    ):
        mine = [item for item in read.found if chosen(item)]
        if mine:
            lines.append(heading)
            for item in mine:
                lines.append(f"  {item.message}")
                if item.context:
                    lines.append(f"      {item.context}")
    counted = any(item.counted for item in read.found)
    if not read.listed and not counted:
        # Not "each file listed" of none (round 1 of #487).
        lines.append("  Nothing was held to the manifest: the manifest lists no file.")
    elif not counted:
        lines.append("  Each file listed was read with the bytes and SHA-256 listed, and no "
                     "result read records a script other than the one packaged.")  # fmt: skip
    return [*map(lines_withheld, lines), "", WORDING]


__all__ = ["PACKAGE", "WORDING", "PackageRead", "check", "counts", "render", "summary"]
