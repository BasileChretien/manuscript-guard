"""What the project at hand needs (`read_project`, `need`), and how this machine gets what it
lacks (`plan`).

Inside a project a piece is needed when the project uses what it unlocks: pandoc for a
manuscript in Markdown, LaTeX for one in LaTeX, R for an analysis in R (a Quarto document
counts only where Quarto renders it with knitr), git for a project kept in a repository;
Zotero, its two extensions and poppler for every project. A project that keeps its R
packages with renv has them in a library doctor does not look in, so they are left to renv
(`in_project`).
Outside one, each piece a project may need is said with the condition, and those every
project needs, Markdown included since `init` starts a paper in it, are the ones `--install`
takes.

The plan is one command for the system's package manager, winget, Homebrew or apt, naming
every missing piece it installs, then the R packages through R itself, Better BibTeX's file,
and a sentence and a link for each step only the person can take. Where pandoc or poppler is
missing and conda-forge has manuscript-guard, it offers pixi's one command too, which installs
a copy of manuscript-guard of its own that brings both (`conda.PIXI_INSTALL`).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, replace
from pathlib import Path

from manuscript_guard.doctor.conda import PIXI_INSTALL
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
from manuscript_guard.doctor.quarto import runs_r

# Characters that end a word, or start something else, in PowerShell, cmd or sh, as in a
# path under C:/Users/O'Neil, and the backslash, which Git Bash drops from a word not in
# quotes: a word holding one is put in double quotes (rounds 4 and 5 of the review of #1068).
# Double quotes leave `$`, a backtick and `%` as they are, in sh, PowerShell or cmd, so a word
# holding one of those may still be read as more than itself.
QUOTED = frozenset(" '&();,{}|<>\\")

NEEDED = "needed"
#: Outside a project: needed by a project that uses what the piece unlocks.
IF = "if"
NOT_NEEDED = "not-needed"

#: Where winget and Homebrew come from, when the system has neither.
APP_INSTALLER = "https://apps.microsoft.com/detail/9nblggh4nns1"
HOMEBREW = ('/bin/bash -c "$(curl -fsSL '
            'https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"')  # fmt: skip
REPOSITORY_FOR_R = "https://cloud.r-project.org"
#: What says a project keeps its R packages with renv.
RENV = ("renv.lock", "renv/activate.R")
#: The R emitter, as renv::install() takes it: not on CRAN, so from the repository's folder
#: that `r_package.INSTALL` names.
EMITTER_FOR_RENV = "BasileChretien/manuscript-guard/r/manuscriptguard"
#: The pieces conda-forge's package brings with manuscript-guard, as its recipe names them.
FROM_CONDA_FORGE = ("pandoc", "poppler")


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
    """Whether Quarto renders a Quarto document with knitr, which runs R; one that cannot be
    read counts, as every Quarto document did before its engine was read."""
    try:
        text = document.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return True
    return runs_r(text)


def in_project(seen: dict[str, Seen], project: Project) -> dict[str, Seen]:
    """`seen` as it holds for `project`: under renv, R's packages are the project library's,
    which doctor does not look in and `--install` does not install into."""
    from manuscript_guard.setup.tools import R_PACKAGES

    if not project.renv or project.root is None:
        return seen
    said = "this project keeps its R packages with renv, in a library doctor does not look in; "
    state, packages = _locked(project.root / "renv.lock")
    absent = [name for name in R_PACKAGES if name not in packages]
    elsewhere = [name for name in R_PACKAGES
                 if name in packages and not _restorable(name, packages[name])]  # fmt: skip
    lacking = [name for name in R_PACKAGES if name in absent or name in elsewhere]
    if not lacking:
        said += (f"its renv.lock records {_and(R_PACKAGES)}: renv::restore(), from R in the "
                 "project, installs them there where they are not")  # fmt: skip
    else:
        said += {NO_LOCK: "it has no renv.lock yet", UNREAD: "its renv.lock cannot be read"}.get(
            state, f"its renv.lock does not record "
            f"{_and(absent + [f'{name} from GitHub' for name in elsewhere])}")  # fmt: skip
        said += f": from R in the project, {_renv_install(lacking)}, then renv::snapshot()"
    return {**seen, "r-packages": replace(seen["r-packages"], state=UNSEEN, said=said, lacks=())}


NO_LOCK, UNREAD, READ = "no lock", "unread", "read"


def _locked(lock: Path) -> tuple[str, dict]:
    """What `lock` records: NO_LOCK where there is none yet, UNREAD where it cannot be read,
    READ and its packages otherwise; a lock with no packages records none."""
    if not lock.is_file():
        return NO_LOCK, {}
    try:
        read = json.loads(lock.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return UNREAD, {}
    packages = read.get("Packages", {}) if isinstance(read, dict) else None
    return (READ, packages) if isinstance(packages, dict) else (UNREAD, {})


#: Where renv::restore() fetches a package from that is not a repository of packages: the
#: emitter is in none, so only these give it.
FETCHED = ("github", "gitlab", "bitbucket", "git", "url")


def _restorable(name: str, record: object) -> bool:
    """Whether renv::restore() can fetch `name` as the lock records it: the emitter, which is not
    on CRAN, only from a place in `FETCHED`. A path on this machine (`Local`) is not counted."""
    if name != "manuscriptguard":
        return True
    return isinstance(record, dict) and _source(record) in FETCHED


def _source(record: dict) -> str:
    """The source renv reads in a lock's record (`renv_record_source` in renv's R/records.R):
    its `Source`, small, with git2r and xgit as git and cran as repository, but as it stands
    where it holds a slash or a backslash, which renv takes for a path; with none, a repository
    where the record names one, and unknown otherwise. `RemoteType` is not read."""
    source = record.get("Source")
    if source is None:
        return "repository" if record.get("Repository") is not None else "unknown"
    source = str(source)
    if re.search(r"[/\\]", source):
        return source
    source = source.lower()
    return {"git2r": "git", "xgit": "git", "cran": "repository"}.get(source, source)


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
    #: Each command that updates what is out of date, and the keys of what it updates
    #: (`versions.check`).
    updates: tuple[tuple[str, ...], ...] = ()
    updated: tuple[str, ...] = ()
    #: pixi's command that installs a copy of manuscript-guard from conda-forge, with pandoc
    #: and poppler, where one of them is missing and conda-forge has the package.
    conda_forge: tuple[str, ...] = ()
    #: The keys the person picked (`--only`); empty where they picked none.
    only: tuple[str, ...] = ()

    @property
    def line(self) -> str:
        """The commands as one line to paste."""
        return " && ".join(" ".join(argv) for argv in self.commands)

    @property
    def update_lines(self) -> tuple[str, ...]:
        """The updates, a line each to paste: lines pasted together run one after another in
        every shell, and each runs whether the one before it worked or not, where `&&` would
        stop at the first that failed, and Windows PowerShell 5.1 refuses `&&` (round 2 of the
        review of #1068). A word with a space, a backslash or another of `QUOTED` in it, the
        path of the Python pip runs in or of a `claude.cmd`, is in double quotes. On Windows a
        line that starts with one is written for PowerShell, the terminal Windows opens:
        PowerShell reads a quoted word that opens a line as text, not as a program, and its
        call operator `&` runs it, in Windows PowerShell 5.1 and PowerShell 7 alike (rounds 3
        to 5)."""
        return tuple(self._line(argv) for argv in self.updates)

    @property
    def for_powershell(self) -> bool:
        """Whether a line of `update_lines` is written for PowerShell alone."""
        return any(line.startswith("& ") for line in self.update_lines)

    def _line(self, argv: tuple[str, ...]) -> str:
        words = [f'"{word}"' if QUOTED & set(word) else word for word in argv]
        if self.system == WINDOWS and words and words[0].startswith('"'):
            return "& " + " ".join(words)
        return " ".join(words)

    @property
    def empty(self) -> bool:
        return not (self.commands or self.updates or self.r_code or self.better_bibtex)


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


def conda_forge_helps(seen: dict[str, Seen], project: Project) -> bool:
    """Whether a piece conda-forge's package brings, pandoc or poppler, is needed here and
    lacking."""
    return any(need(BY_KEY[key], project) == NEEDED and _lacking(seen[key])
               for key in FROM_CONDA_FORGE)  # fmt: skip


def plan(seen: dict[str, Seen], project: Project, system: str, which,
         versions: dict | None = None, *, install: bool = True,
         conda_forge: bool = False, only: tuple[str, ...] = ()) -> Plan:
    """What `--install` would do on this system for what the project needs and lacks, and
    for each program `versions` says is out of date; with `install` False, the updates
    alone, as the daily update outside a project (`daily.run`). Where `conda_forge`, conda-forge
    has manuscript-guard, and pixi's command is offered beside the rest where it helps.

    With `only`, the keys the person picked, the plan is theirs alone, installed or updated,
    and what they named is planned whether or not the project needs it."""
    from manuscript_guard.doctor.versions import OUTDATED, update_commands

    needed = [piece for piece in PIECES
              if (piece.key in only if only else need(piece, project) == NEEDED)]
    lacking = [piece for piece in needed if _lacking(seen[piece.key])] if install else []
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
    missing_r = (packages.lacks if install and packages.state == MISSING and packages.lacks
                 and any(piece.key == "r-packages" for piece in needed) else ())  # fmt: skip
    outdated = [version for version in (versions or {}).values()
                if version.state == OUTDATED and (not only or version.key in only)]
    old_r = tuple(name for version in outdated for name in version.r_names
                  if name not in missing_r)  # fmt: skip
    return Plan(
        system, name, commands(name, installed) if name else (),
        tuple(piece.key for piece in installed),
        r_code(tuple(missing_r) + old_r) if missing_r or old_r else None,
        any(piece.key == "better-bibtex" for piece in lacking)
        or any(version.xpi for version in outdated),
        tuple(by_hand), tuple(fixes), no_manager if lacking else None,
        update_commands(outdated),
        tuple(version.key for version in outdated if version.prefix or version.commands),
        PIXI_INSTALL if conda_forge and install and conda_forge_helps(seen, project) else (),
        tuple(only),
    )


def alone(piece: Piece, system: str) -> str | None:
    """The one command that installs `piece` alone on `system`, for a piece not needed here."""
    name = {WINDOWS: "winget", MACOS: "brew", LINUX: "apt"}[system]
    found = commands(name, [piece])
    return " && ".join(" ".join(argv) for argv in found) or None


__all__ = ["FOUND", "IF", "NEEDED", "NOT_NEEDED", "Plan", "Project", "alone",
           "conda_forge_helps", "in_project", "need", "plan", "read_project"]
