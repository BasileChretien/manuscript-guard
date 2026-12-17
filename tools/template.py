"""Write the template a new paper's repository starts from.

    python tools/template.py                          # writes template/ from `init`
    python tools/template.py --release 0.2.560 OUT    # template/ at that version, into OUT

BasileChretien/manuscript-guard-template is a template repository on GitHub: its "Use this
template" starts a paper's repository with what `manuscript-guard init --github-actions`
writes for a new paper, as git commits it, so with no empty folder. Two files are added: a
`.pre-commit-config.yaml` naming this repository's hook, and a section of the README on how
to start.

The copy in `template/` is that, with the version written X.Y.Z, so that it changes when
`init` does and not at each release. tests/test_template.py fails while it differs from what
this writes: run this after changing what `init` writes, and commit the result. On each
release, .github/workflows/template.yml writes it with `--release` and pushes it to the
template repository. `--release` reads `template/` alone and imports only the standard
library, so that the job holding the key to that repository installs nothing.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import re
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
#: The committed copy, which the release workflow reads.
TEMPLATE = REPO / "template"
#: The version as the committed copy writes it, where a release writes its own.
PLACEHOLDER = "X.Y.Z"
#: A version a release may be given: a tag's number, and nothing a shell or YAML would read.
#: ASCII digits, as the workflow's check of the tag has them: `\d` takes any script's.
VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
#: This repository, as the README and the pre-commit configuration name it.
HOME = "https://github.com/BasileChretien/manuscript-guard"
#: The files the template has that `init` does not write.
PRE_COMMIT_CONFIG = ".pre-commit-config.yaml"
README = "README.md"

PRE_COMMIT = f"""\
# Runs `manuscript-guard check` before each commit, once `pre-commit install` has been run
# in this repository (https://pre-commit.com). The rev is a release of manuscript-guard, as
# in the workflow; `pre-commit autoupdate` moves it to the latest.
repos:
  - repo: {HOME}
    rev: v{PLACEHOLDER}
    hooks:
      - id: manuscript-guard-check
"""

START = f"""
## Starting from the template

This repository began as a copy of
[manuscript-guard-template](https://github.com/BasileChretien/manuscript-guard-template),
which holds the files `manuscript-guard init --github-actions` writes for a new paper, at
manuscript-guard {PLACEHOLDER}. To start a paper of your own from it, press **Use this
template** on that page. Choose **Private** for a paper that is not public yet: the
repository will hold the analysis and the drafts.

Then, on your computer:

1. Install manuscript-guard, with Python 3.10 or later, and clone the new repository:

   ```bash
   pip install manuscript-guard
   git clone https://github.com/<you>/<your-paper>
   cd <your-paper>
   ```

2. Give the paper its title. With an agent tool that has the manuscript-guard plugin, such
   as Claude Code or Codex, tell it to use manuscript-guard for this paper: it asks you each
   decision the project needs, the title first, and writes your answers in. Without one, put
   the title in `paper.yaml` and in the header of `manuscript/main.md`.
3. Run `manuscript-guard next`. It says what to do first, and the command that does it.
4. To have git run `manuscript-guard check` before each commit, install
   [pre-commit](https://pre-commit.com) and run `pre-commit install` once here.

Then put the paper's title in the first line of this file, and replace this section with a
few lines about the paper.

On each push to `main` and each pull request, GitHub runs `check` and builds the documents
(`.github/workflows/manuscript-guard.yml`). That file and `.pre-commit-config.yaml` name
manuscript-guard {PLACEHOLDER}. What the workflow does, and how to move both to a later
release:
[Checking a paper in GitHub Actions]({HOME}/blob/main/docs/github-actions.md).

New to keeping a paper in code?
[Getting started]({HOME}/blob/main/docs/getting-started.md) says what you need and what
to do in your first hour.
"""


def generated(version: str = PLACEHOLDER) -> dict[str, str]:
    """The template's files by their path from its root, with `version` where a release's
    number goes: what `init --github-actions` writes in a new folder, as git commits it, with
    the pre-commit configuration and the README's section on starting."""
    from manuscript_guard import __version__
    from manuscript_guard.cli import main
    from manuscript_guard.github_workflow import WORKFLOW, github_workflow

    with tempfile.TemporaryDirectory() as temporary:
        project = Path(temporary) / "paper"
        # The root of a repository, as the paper's is: `init` writes the workflow at the root
        # of the repository a project is in, and the temporary folder may be inside one.
        (project / ".git").mkdir(parents=True)
        with contextlib.redirect_stdout(io.StringIO()):
            code = main(["init", str(project), "--github-actions"])
        if code != 0:
            raise SystemExit(f"`manuscript-guard init --github-actions` exited with {code}")
        (project / ".git").rmdir()
        files = read(project)
    workflow = WORKFLOW.as_posix()
    if files.get(workflow) != github_workflow(__version__, "."):
        raise SystemExit(f"{workflow} is not the workflow `github_workflow` writes for the "
                         "project at the repository's root; this script must follow `init`")
    files[workflow] = github_workflow(PLACEHOLDER, ".")
    named = sorted(name for name, text in files.items() if __version__ in text)
    if named:
        raise SystemExit(f"`init` writes the version {__version__} into {', '.join(named)}, "
                         f"which this script does not write as {PLACEHOLDER}")
    files[README] = files[README] + START
    files[PRE_COMMIT_CONFIG] = PRE_COMMIT
    return with_version(dict(sorted(files.items())), version)


def with_version(files: dict[str, str], version: str) -> dict[str, str]:
    """`files` with `version` wherever the placeholder stands: the workflow's pin, the
    pre-commit configuration's `rev` and the README's mention of them."""
    if version != PLACEHOLDER and not VERSION.fullmatch(version):
        raise SystemExit(f"{version!r} is not a release's version, such as 0.2.560")
    if not any(PLACEHOLDER in text for text in files.values()):
        raise SystemExit(f"no file of the template holds {PLACEHOLDER}")
    return {name: text.replace(PLACEHOLDER, version) for name, text in files.items()}


def read(folder: Path) -> dict[str, str]:
    """The files of `folder`, by their path from it, as `generated` gives them."""
    return {path.relative_to(folder).as_posix(): path.read_bytes().decode("utf-8")
            for path in sorted(folder.rglob("*")) if path.is_file()}  # fmt: skip


def differences(folder: Path, files: dict[str, str]) -> list[str]:
    """How `folder` differs from `files`: each file missing, extra or changed, by its path."""
    held = read(folder) if folder.is_dir() else {}
    said = [f"{name}: missing" for name in files if name not in held]
    said += [f"{name}: not written by tools/template.py" for name in held if name not in files]
    said += [f"{name}: differs" for name in files if name in held and held[name] != files[name]]
    return sorted(said)


def write(folder: Path, files: dict[str, str]) -> None:
    """Make `folder` hold `files` and nothing else, each written as its bytes."""
    for name in read(folder) if folder.is_dir() else {}:
        if name not in files:
            (folder / name).unlink()
    for name, text in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
    for path in sorted(folder.rglob("*"), reverse=True):
        if path.is_dir() and not any(path.iterdir()):
            path.rmdir()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    parser.add_argument("--release", metavar="VERSION",
                        help="write template/ with this version into OUT, importing nothing "
                             "but the standard library")  # fmt: skip
    parser.add_argument("out", nargs="?", type=Path,
                        help="the folder to write into, which must be empty (with --release)")
    args = parser.parse_args(argv)
    if args.release is None:
        if args.out is not None:
            parser.error("OUT is given only with --release")
        write(TEMPLATE, generated())
        print(f"wrote {TEMPLATE.relative_to(REPO).as_posix()}/")
        return 0
    if not VERSION.fullmatch(args.release):
        parser.error(f"{args.release!r} is not a release's version, such as 0.2.560")
    if args.out is None:
        parser.error("--release needs OUT")
    if args.out.exists() and (not args.out.is_dir() or any(args.out.iterdir())):
        parser.error(f"{args.out} is not an empty folder")
    write(args.out, with_version(read(TEMPLATE), args.release))
    print(f"wrote the template at {args.release} into {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
