"""What the project at hand needs (`read_project`, `need`), and how this machine gets what it
lacks (`plan`).

Inside a project a piece is needed when the project uses what it unlocks: pandoc for a
manuscript in Markdown, LaTeX for one in LaTeX, R for an analysis in R (a Quarto document
counts only where a chunk of it is R), git for a project kept in a repository; Zotero, its
two extensions and poppler for every project. A project that keeps its R packages with renv
has them in a library doctor does not look in, so they are left to renv (`in_project`).
Outside one, each piece a project may need is said with the condition, and those every
project needs, Markdown included since `init` starts a paper in it, are the ones `--install`
takes.

The plan is one command for the system's package manager, winget, Homebrew or apt, naming
every missing piece it installs, then the R packages through R itself, Better BibTeX's file,
and a sentence and a link for each step only the person can take.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, replace
from pathlib import Path

from manuscript_guard.doctor.pieces import (
    ALWAYS,
    BY_KEY,
    LATEX,
    LINUX,
    MACOS,
    MARKDOWN,
    OPTIONAL,
    PIECES,
    QUARTO,
    REPOSITORY,
    WINDOWS,
    Piece,
    R,
)
from manuscript_guard.doctor.probe import FOUND, MISSING, PARTIAL, UNSEEN, Seen

NEEDED = "needed"
#: Outside a project: needed by a project that uses what the piece unlocks.
IF = "if"
NOT_NEEDED = "not-needed"

#: Where winget and Homebrew come from, when the system has neither.
APP_INSTALLER = "https://apps.microsoft.com/detail/9nblggh4nns1"
HOMEBREW = ('/bin/bash -c "$(curl -fsSL '
            'https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"')  # fmt: skip
REPOSITORY_FOR_R = "https://cloud.r-project.org"
#: What in a Quarto document runs through R: a chunk in R, or in an engine knitr runs from R
#: ("```{r}", "```{r, echo=FALSE}", "``` {Rcpp}", "```{sql, connection=db}"), inline R
#: ("`r mean(x)`"), or knitr named as the engine. A chunk written as `{.r}` or `{{r}}` is shown,
#: not run.
R_CHUNK = re.compile(r"^[ \t]*`{3,}[ \t]*\{[ \t]*(?:r|rcpp|sql|stan)(?=[\s,}])"
                     r"|(?<!`)`r[ \t]+[^`\n]+`"
                     r"|^engine:[ \t]*knitr\b", re.IGNORECASE | re.MULTILINE)  # fmt: skip
#: What says a project keeps its R packages with renv.
RENV = ("renv.lock", "renv/activate.R")
#: The R emitter, as renv::install() takes it: not on CRAN, so from the repository's folder
#: that `r_package.INSTALL` names.
EMITTER_FOR_RENV = "BasileChretien/manuscript-guard/r/manuscriptguard"


@dataclass(frozen=True)
class Project:
    """What a project uses, as its files say; `root` None outside one."""

    root: Path | None = None
    format: str | None = None
    languages: tuple[str, ...] = ()
    quarto: bool = False
    repository: bool = False
    renv: bool = False


def _above(path: Path) -> Path | None:
    for folder in [path, *path.parents]:
        if (folder / "paper.yaml").is_file():
            return folder
    return None


def read_project(path: Path) -> Project:
    """The project `path` is in, or `Project()` where it is in none. A file it cannot read
    leaves what that file says unknown, as `check` will say: doctor is about the machine."""
    from manuscript_guard.github_workflow import repository_root
    from manuscript_guard.setup.answers import load_answers
    from manuscript_guard.setup.folder import SetupRefused, _yaml
    from manuscript_guard.text.reader import manuscript_format

    root = _above(Path(path).resolve())
    if root is None:
        return Project()
    try:
        paper = _yaml(root / "paper.yaml")
    except SetupRefused:
        paper = None
    paper = paper if isinstance(paper, dict) else {}
    paths = paper.get("paths") if isinstance(paper.get("paths"), dict) else {}
    analysis = root / str(paths.get("analysis", "analysis"))
    languages = _languages(analysis)
    try:
        answered = load_answers(root).get("analysis")
    except SetupRefused:
        answered = None
    if answered in ("python", "r"):
        languages.add(answered)
    quarto = analysis.is_dir() and any(analysis.rglob("*.qmd"))
    return Project(root, manuscript_format(root / str(paths.get("manuscript", "manuscript"))),
                   tuple(sorted(languages)), quarto, repository_root(root) is not None,
                   any((root / name).is_file() for name in RENV))  # fmt: skip


def _languages(analysis: Path) -> set[str]:
    """The languages of the analysis's files, as `setup` reads them, but a Quarto document's
    by its chunks: Quarto runs Python as well as R."""
    from manuscript_guard.setup.folder import LANGUAGES

    if not analysis.is_dir():
        return set()
    found = set()
    for path in analysis.rglob("*"):
        suffix = path.suffix.lower()
        if not path.is_file() or suffix not in LANGUAGES:
            continue
        if suffix != ".qmd" or _runs_r(path):
            found.add(LANGUAGES[suffix])
    return found


def _runs_r(document: Path) -> bool:
    """Whether a Quarto document runs anything through R; one that cannot be read counts, as
    every Quarto document did before its chunks were read."""
    try:
        return R_CHUNK.search(document.read_text(encoding="utf-8", errors="replace")) is not None
    except OSError:
        return True


def in_project(seen: dict[str, Seen], project: Project) -> dict[str, Seen]:
    """`seen` as it holds for `project`: under renv, R's packages are the project library's,
    which doctor does not look in and `--install` does not install into."""
    from manuscript_guard.setup.tools import R_PACKAGES

    if not project.renv or project.root is None:
        return seen
    said = "this project keeps its R packages with renv, in a library doctor does not look in; "
    recorded = _recorded(project.root / "renv.lock")
    lacking = [name for name in R_PACKAGES if name not in (recorded or ())]
    if not lacking:
        said += (f"its renv.lock records {_and(R_PACKAGES)}: renv::restore(), from R in the "
                 "project, installs them there where they are not")  # fmt: skip
    else:
        said += ("its renv.lock cannot be read" if recorded is None
                 else f"its renv.lock does not record {_and(lacking)}")  # fmt: skip
        said += f": from R in the project, {_renv_install(lacking)}, then renv::snapshot()"
    return {**seen, "r-packages": replace(seen["r-packages"], state=UNSEEN, said=said, lacks=())}


def _recorded(lock: Path) -> set[str] | None:
    """The packages `lock` records; none where there is no lock yet, None where it cannot be
    read."""
    if not lock.is_file():
        return set()
    try:
        packages = json.loads(lock.read_text(encoding="utf-8")).get("Packages")
    except (OSError, ValueError, AttributeError):
        return None
    return set(packages) if isinstance(packages, dict) else None


def _renv_install(lacking: list[str]) -> str:
    calls = []
    plain = [name for name in lacking if name != "manuscriptguard"]
    if len(plain) == 1:
        calls.append(f'renv::install("{plain[0]}")')
    elif plain:
        quoted = ", ".join(f'"{name}"' for name in plain)
        calls.append(f"renv::install(c({quoted}))")
    if "manuscriptguard" in lacking:
        calls.append(f'renv::install("{EMITTER_FOR_RENV}")')
    return " and ".join(calls)


def _and(names) -> str:
    names = list(names)
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def need(piece: Piece, project: Project) -> str:
    """NEEDED, IF (outside a project), NOT_NEEDED (inside one), or OPTIONAL."""
    if piece.when == OPTIONAL:
        return OPTIONAL
    if piece.when in (ALWAYS, MARKDOWN) and project.root is None:
        return NEEDED
    if project.root is None:
        return IF
    uses = {ALWAYS: True, MARKDOWN: project.format == "markdown",
            LATEX: project.format == "latex", R: "r" in project.languages,
            QUARTO: project.quarto, REPOSITORY: project.repository}  # fmt: skip
    return NEEDED if uses[piece.when] else NOT_NEEDED


@dataclass(frozen=True)
class Plan:
    """What `--install` would do, and what is left to the person."""

    system: str
    #: "winget", "brew", "apt", or None where the system has none of them.
    manager: str | None
    #: Each command `--install` runs, in order, and the pieces they install.
    commands: tuple[tuple[str, ...], ...] = ()
    installs: tuple[str, ...] = ()
    #: The R code that installs the R packages lacking, once R is there.
    r_code: str | None = None
    better_bibtex: bool = False
    #: `(piece, sentence)`: a step only the person can take, with its link.
    by_hand: tuple[tuple[str, str], ...] = ()
    #: `(piece, command)`: a variable to set where the program is there but not found.
    fixes: tuple[tuple[str, str], ...] = ()
    #: How to get the package manager, where the system has none.
    no_manager: str | None = None

    @property
    def line(self) -> str:
        """The commands as one line to paste."""
        return " && ".join(" ".join(argv) for argv in self.commands)

    @property
    def empty(self) -> bool:
        return not (self.commands or self.r_code or self.better_bibtex)


def manager(system: str, which) -> tuple[str | None, str | None]:
    """The package manager this system has, or None and how to get one."""
    if system == WINDOWS:
        return ("winget", None) if which("winget") else (
            None, f"winget comes with Microsoft's App Installer: {APP_INSTALLER}")
    if system == MACOS:
        return ("brew", None) if which("brew") else (
            None, f"Homebrew installs with one line from https://brew.sh: {HOMEBREW}")
    if which("apt-get"):
        return "apt", None
    return None, "install each with your distribution's package manager; its page says how"


def commands(name: str, pieces: list[Piece]) -> tuple[tuple[str, ...], ...]:
    """The commands `name` installs `pieces` with."""
    if name == "winget":
        ids = [pkg for piece in pieces for pkg in piece.winget]
        return (("winget", "install", "--exact", "--source", "winget",
                 "--accept-package-agreements", "--accept-source-agreements", *ids),) if ids else ()
    if name == "brew":
        formulae = [pkg for piece in pieces for pkg in piece.brew]
        casks = [pkg for piece in pieces for pkg in piece.cask]
        return tuple(argv for argv in (("brew", "install", *formulae) if formulae else (),
                                       ("brew", "install", "--cask", *casks) if casks else ())
                     if argv)  # fmt: skip
    if name == "apt":
        packages = [pkg for piece in pieces for pkg in piece.apt]
        return (("sudo", "apt-get", "update"),
                ("sudo", "apt-get", "install", "-y", *packages)) if packages else ()
    return ()


def r_code(missing: tuple[str, ...]) -> str:
    """R code that installs `missing` of `R_PACKAGES` into the user's own library, which a
    script run without a question cannot be asked to create."""
    from manuscript_guard.r_package import INSTALL

    lines = ["lib <- path.expand(Sys.getenv('R_LIBS_USER'))",
             "if (nzchar(lib)) { dir.create(lib, recursive = TRUE, showWarnings = FALSE); "
             ".libPaths(c(lib, .libPaths())) }"]  # fmt: skip
    plain = [name for name in missing if name != "manuscriptguard"]
    if plain:
        named = ", ".join(f"'{name}'" for name in plain)
        lines.append(f"install.packages(c({named}), repos = '{REPOSITORY_FOR_R}')")
    if "manuscriptguard" in missing:
        lines.append("if (!requireNamespace('remotes', quietly = TRUE)) "
                     f"install.packages('remotes', repos = '{REPOSITORY_FOR_R}')")
        lines.append(INSTALL)
    return "; ".join(lines)


def _lacking(seen: Seen) -> bool:
    """Missing, or there but not the one that is needed, with nothing but installing to
    put it right."""
    return seen.state == MISSING or (seen.state == PARTIAL and not seen.fix
                                     and seen.key not in ("r", "r-packages"))  # fmt: skip


def plan(seen: dict[str, Seen], project: Project, system: str, which) -> Plan:
    """What `--install` would do on this system for what the project needs and lacks."""
    needed = [piece for piece in PIECES if need(piece, project) == NEEDED]
    lacking = [piece for piece in needed if _lacking(seen[piece.key])]
    name, no_manager = manager(system, which)
    installed = [piece for piece in lacking if name and piece.manager_names(name)]
    by_hand = [(piece.key, said) for piece in lacking if piece not in installed
               for said in piece.by_hand_on(system)]  # fmt: skip
    if not name:
        by_hand += [(piece.key, f"{piece.name}: {piece.page}") for piece in lacking
                    if piece.manager_names("winget" if system == WINDOWS else
                                           "brew" if system == MACOS else "apt")]  # fmt: skip
    if any(piece.key == "connector" for piece in needed):
        by_hand += [("connector", said) for said in BY_KEY["connector"].by_hand_on(system)]
    fixes = [(piece.key, seen[piece.key].fix) for piece in needed if seen[piece.key].fix]
    packages = seen["r-packages"]
    code = (r_code(packages.lacks) if packages.state == MISSING and packages.lacks
            and any(piece.key == "r-packages" for piece in needed) else None)  # fmt: skip
    return Plan(
        system, name, commands(name, installed) if name else (),
        tuple(piece.key for piece in installed), code,
        any(piece.key == "better-bibtex" for piece in lacking),
        tuple(by_hand), tuple(fixes), no_manager if lacking else None,
    )


def alone(piece: Piece, system: str) -> str | None:
    """The one command that installs `piece` alone on `system`, for a piece not needed here."""
    name = {WINDOWS: "winget", MACOS: "brew", LINUX: "apt"}[system]
    found = commands(name, [piece])
    return " && ".join(" ".join(argv) for argv in found) or None


__all__ = ["FOUND", "IF", "NEEDED", "NOT_NEEDED", "Plan", "Project", "alone", "in_project",
           "need", "plan", "read_project"]
