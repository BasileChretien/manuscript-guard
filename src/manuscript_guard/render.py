"""Recording what a figure script actually rendered.

G3 reads a figure's text layer, which only vector formats have. A raster beside a vector of
the same name was therefore skipped: the sibling carries the text, so the numbers are
checked and warning twice would be noise.

Nothing proved the two were the same picture. Render `forest.svg` and `forest.png` honestly,
then re-render only the PNG from a script somewhere else — retouched, with a different
number in it — and the check passes while the build embeds the PNG. Verified end to end
during an adversarial review: the PNG in the .docx had the retouched digest, and the SVG
that G3 had inspected showed the correct value.

So the pairing has to be recorded rather than assumed. A figure script calls `record()` with
everything it wrote, and gets `figures/<stem>.render.json` holding each file's digest and
the script's, and, in a project, the script's path from its root and the commit checked out
when it was drawn (`vcs`), which a build reads to link the figure to the script at that
commit. Drawn again with the same script and outputs, a record naming a commit that is HEAD
or before it and still holds the script is left as it is (`_drawn_as_recorded`). G3 skips a
raster only when the manifest says it came from the same run as the vector it is standing
behind, and both files still match their digests.

    from manuscript_guard.render import record

    fig.savefig(OUT / "forest.svg")
    fig.savefig(OUT / "forest.png", dpi=300)
    record(__file__, OUT / "forest.svg", OUT / "forest.png")
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from manuscript_guard.digests import sha256_of, source_digest, source_digest_matches

SUFFIX = ".render.json"
SCHEMA = "manuscript-guard/render/1"


def manifest_path(figure: Path) -> Path:
    return figure.with_name(f"{figure.stem}{SUFFIX}")


def record(script: str | Path, *outputs: str | Path) -> Path:
    """Write the manifest for one figure. Returns its path.

    All outputs must share a stem — they are one figure in several formats, which is the
    only thing this proves anything about.
    """
    paths = [Path(p).resolve() for p in outputs]
    if not paths:
        raise ValueError("record() needs at least one rendered file")
    missing = [p for p in paths if not p.exists()]
    if missing:
        raise FileNotFoundError(f"not written yet: {', '.join(p.name for p in missing)}")
    stems = {p.stem for p in paths}
    if len(stems) != 1:
        raise ValueError(
            f"one manifest describes one figure, but these have different stems: "
            f"{', '.join(sorted(stems))}"
        )

    script_path = Path(script).resolve()
    document: dict = {"schema": SCHEMA, "rendered_by": script_path.name}
    root = _project_root(script_path)
    if root is not None:
        document["rendered_by_path"] = script_path.relative_to(root).as_posix()
    document["rendered_by_sha256"] = source_digest(script_path)
    if root is not None:
        from manuscript_guard.emit import vcs_of

        vcs = vcs_of(root)
        if vcs:
            document["vcs"] = vcs
    document["outputs"] = {p.name: sha256_of(p) for p in sorted(paths, key=lambda p: p.name)}
    path = manifest_path(paths[0])
    text = json.dumps(document, indent=2, ensure_ascii=False) + "\n"
    if not _drawn_as_recorded(path, text, root, document.get("rendered_by_path")):
        path.write_text(text, encoding="utf-8", newline="\n")
    return path


#: The block of a record naming the commit, as `record` and R's `mg_record` write it, and
#: the commit it names, read only as a commit's name can be written.
_VCS = re.compile(r'  "vcs": \{\n(?:    [^\n]*\n)*?  \},\n')
_SHA = re.compile(r'\n    "sha": "([0-9a-f]{40}|[0-9a-f]{64})",?\n')


def _drawn_as_recorded(path: Path, text: str, root: Path | None, script: str | None) -> bool:
    """Whether the record at `path` already says `text`, but for the commit: the same script,
    by name, path and digest, and the same outputs, each with its digest. It is then left as
    it is, naming the commit the figure was first drawn at, so that a run that draws the
    same figure after another commit changes no file (Basile, 2026-12-16).

    One naming a commit is kept only where git says that commit is HEAD or comes before it,
    and holds the script, by its path from the project's root, as it is now (`_holds`), the
    rule Basile chose in round 2 of #1113. What else in the tree was uncommitted when it was
    drawn (`"dirty"`) does not matter. One naming no commit is kept only where `text` names
    none either. Where git cannot answer, the record is written again, naming the commit
    `text` names, if any."""
    try:
        old = path.read_bytes().decode("utf-8").replace("\r\n", "\n")
    except (OSError, UnicodeDecodeError):
        return False
    if _VCS.sub("", old, count=1) != _VCS.sub("", text, count=1):
        return False
    block = _VCS.search(old)
    if block is None:
        return _VCS.search(text) is None
    sha = _SHA.search(block.group())
    return sha is not None and root is not None and script is not None and _holds(
        root, sha.group(1), script
    )


def _holds(root: Path, sha: str, script: str) -> bool:
    """Whether commit `sha` is HEAD or an ancestor of it, and holds `script`, a path from
    `root`, as it is in the working tree, as `git diff` compares them: after `core.autocrlf`
    and the eol attributes, so a script whose line endings alone changed may count as held or
    not, as git's settings say. A script git ignores, or a commit a squash merge left behind,
    is not held. R's `mg_git_holds` asks the same three questions."""
    from manuscript_guard.emit import _git

    return (
        _git(root, "merge-base", "--is-ancestor", sha, "HEAD") is not None
        and _git(root, "cat-file", "-e", f"{sha}:./{script}") is not None
        and _git(root, "--literal-pathspecs", "diff", "--quiet", sha, "--", script) is not None
    )


def _project_root(script: Path) -> Path | None:
    """The root of the project the script is in, the folder holding paper.yaml, or None
    where it is in none.

    A record names the script by its path from there (`rendered_by_path`) and the commit
    checked out (`vcs`), as a results fragment does, so that a build can link the figure to
    the script at that commit; one written outside a project names it by its file name
    alone, as every record did before."""
    from manuscript_guard.contracts.project import ContractError, find_root

    try:
        root = find_root(script.parent)
    except ContractError:
        return None
    return root if script.is_relative_to(root) else None


def read(figure: Path) -> dict | None:
    """The figure's render manifest, or None where it has none that can be read.

    One that is not UTF-8 is refused in the sentence the project's files are refused in,
    which names it (`contracts.read_text`): it raised `UnicodeDecodeError`, and G3 said
    "could not run" under the class's name, as a fault of the tool. One the system will not
    open, or that is not JSON, is no manifest, as before.
    """
    from manuscript_guard.contracts import Unreadable, read_text

    path = manifest_path(figure)
    if not path.exists():
        return None
    try:
        document = json.loads(read_text(path))
    except Unreadable as exc:
        if isinstance(exc.__cause__, UnicodeDecodeError):
            raise
        return None
    except json.JSONDecodeError:
        return None
    return document if isinstance(document, dict) else None


def same_render(raster: Path, vector: Path) -> bool:
    """Whether the manifest says these two came from one run, and everything still matches.

    Be clear about what this proves, because it is less than it looks. The manifest, the
    figures and the script all sit in the same directory and are all writable by whoever
    holds the checkout. Retouch the PNG *and* rewrite its digest here and this returns True
    again — tested, it does. This is a drift detector of exactly the same strength as a
    `.sha256` sidecar, and it is defeated the same way; see "re-signing defeats G1" in
    DESIGN. `verify` is the answer to that problem for results, by re-running the analysis.
    There is no equivalent for figures, because re-rendering is not reproducible across
    plotting-library versions — the reason a figure review goes stale on a different
    machine, already recorded as a known gap.

    What it does catch, which is the ordinary case rather than the adversarial one:

    * a raster re-rendered or edited on its own, with the manifest left behind — the stale
      PNG beside a fresh SVG, which is how the wrong figure actually reaches a journal;
    * a manifest that has gone stale because the script changed after it was written;
    * a manifest copied from another figure, naming outputs or a script that do not match.

    The script digest is checked for the second and third of those, not the first.
    """
    document = read(raster)
    if document is None:
        return False
    outputs = document.get("outputs")
    if not isinstance(outputs, dict):
        return False
    for path in (raster, vector):
        recorded = outputs.get(path.name)
        if not recorded or not path.exists() or sha256_of(path) != recorded:
            return False

    named = document.get("rendered_by")
    recorded_script = document.get("rendered_by_sha256")
    if not named or not recorded_script:
        return False
    script = raster.with_name(str(named))
    return script.exists() and source_digest_matches(script, recorded_script)


__all__ = ["SCHEMA", "SUFFIX", "manifest_path", "read", "record", "same_render"]
