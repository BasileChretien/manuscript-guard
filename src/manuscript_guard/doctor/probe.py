"""Whether this machine has each piece: `look`.

Everything the probes touch comes in through `Machine`, so that a test hands in its own PATH,
its own programs and its own Zotero and nothing runs, opens or installs. Every program run
gets a time limit. Zotero is asked only for its ping and Better BibTeX's `api.ready`, as a
build asks before it runs (`zotero.client.readiness`); a Zotero that is not running is looked
for where its installers put it, and Better BibTeX in Zotero's profile folder, which
https://www.zotero.org/support/kb/profile_directory names for each system.

`quick` asks no program anything and Zotero only its ping: what `next` and `check --next`
can afford on every run. R's packages are then left unasked, since R takes seconds to start.
"""

from __future__ import annotations

import importlib.util
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from manuscript_guard import pdf_program
from manuscript_guard.doctor.pieces import LINUX, MACOS, PIECES, WINDOWS

FOUND = "found"
MISSING = "missing"
#: There, but not all of it, or not the one that is needed.
PARTIAL = "partial"
#: Cannot be seen from here: a browser extension.
UNSEEN = "unseen"

#: Seconds a program is given to say its version.
VERSION_LIMIT = 30
POPPLER = "MANUSCRIPT_GUARD_POPPLER"
#: Better BibTeX's id, as its own sources name it, and so the name of its file in a profile.
BETTER_BIBTEX_ID = "better-bibtex@iris-advies.com"


def system() -> str:
    if sys.platform.startswith("win"):
        return WINDOWS
    return MACOS if sys.platform == "darwin" else LINUX


def _ping() -> bool:
    from manuscript_guard.zotero import client

    return client._ping(client.PROBE_TIMEOUT)


def _better_bibtex() -> str:
    from manuscript_guard.zotero import client

    return client.readiness(()).state


def _has_module(name: str) -> bool:
    return importlib.util.find_spec(name) is not None


@dataclass(frozen=True)
class Machine:
    """What the probes read of the machine; `here()` is this one."""

    system: str
    which: Callable[[str], str | None] = shutil.which
    run: Callable = subprocess.run
    env: Mapping[str, str] = field(default_factory=dict)
    home: Path = field(default_factory=Path.home)
    exists: Callable[[Path], bool] = Path.exists
    zotero_ping: Callable[[], bool] = _ping
    better_bibtex: Callable[[], str] = _better_bibtex
    has_module: Callable[[str], bool] = _has_module
    #: What a GET of a release's description on GitHub answers (`lookup.http.Response`), and
    #: how manuscript-guard itself was installed (`versions.own`). None asks nothing: a test's
    #: machine opens no connection unless it hands in its own.
    release: Callable[[str], object] | None = None
    own: Callable[[], object] | None = None
    #: What a GET of a JSON document answers: conda-forge's record of manuscript-guard at
    #: anaconda.org (`conda.conda_forge_latest`). None asks nothing, as `release`.
    get: Callable[[str], object] | None = None
    #: The pypdf installed, as `versions.Own` gives a copy (`old_pypdf.installed`). None says
    #: nothing of its version, as `own`.
    pypdf: Callable[[], object] | None = None


def _release(url: str):
    """GitHub's answer for `url`, or None where none comes."""
    return _answer(url, "application/vnd.github+json")


def _get(url: str):
    """The answer for `url`, asked for JSON, or None where none comes."""
    return _answer(url, "application/json")


def _answer(url: str, accept: str):
    from manuscript_guard.lookup import download
    from manuscript_guard.lookup.http import NoAnswer

    try:
        return download.get(url, download.session(), accept=accept)
    except NoAnswer:
        return None


def here() -> Machine:
    """This machine. On Windows a variable's name is upper case, as `os.environ` gives it
    there, and the probes ask for it so."""
    from manuscript_guard.doctor.old_pypdf import installed
    from manuscript_guard.doctor.versions import own

    return Machine(system(), env=dict(os.environ), release=_release, own=own, get=_get,
                   pypdf=installed)  # fmt: skip


@dataclass(frozen=True)
class Seen:
    """One piece as found: its state, a sentence on what was seen, and where it applies,
    the program the next step uses (`path`) and a command that puts it right where
    installing would not (`fix`)."""

    key: str
    state: str
    said: str
    path: str | None = None
    fix: str | None = None
    #: What it lacks, by name, where that is a list: R's packages.
    lacks: tuple[str, ...] = ()


def _version(machine: Machine, program: str, flag: str = "--version") -> str:
    """The first line `program` prints for `flag`, or "" where it says nothing in time."""
    try:
        done = machine.run([program, flag], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=VERSION_LIMIT, check=False)  # fmt: skip
    except (OSError, subprocess.SubprocessError):
        return ""
    said = f"{done.stdout or ''}\n{done.stderr or ''}".strip()
    return said.splitlines()[0].strip() if said else ""


def _which(machine: Machine, key: str, program: str, quick: bool,
           flag: str = "--version") -> Seen:
    found = machine.which(program)
    if not found:
        return Seen(key, MISSING, f"no {program} is on PATH")
    version = "" if quick else _version(machine, found, flag)
    return Seen(key, FOUND, f"{version or program} at {found}", path=found)


def _latex(machine: Machine) -> Seen:
    found = {name: machine.which(name) for name in ("latexmk", "pdflatex")}
    there = [f"{name} at {path}" for name, path in found.items() if path]
    absent = [name for name, path in found.items() if not path]
    if not absent:
        return Seen("latex", FOUND, "; ".join(there))
    state = PARTIAL if there else MISSING
    return Seen("latex", state, f"no {' or '.join(absent)} on PATH"
                + (f" ({'; '.join(there)})" if there else ""))  # fmt: skip


# ---------------------------------------------------------------------------- Zotero


def _zotero_places(machine: Machine) -> list[Path]:
    """Where Zotero's installers and packages put it, on this system."""
    env, home = machine.env, machine.home
    if machine.system == WINDOWS:
        roots = [env.get("PROGRAMFILES"), env.get("PROGRAMFILES(X86)"), env.get("LOCALAPPDATA")]
        return [Path(root) / "Zotero" / "zotero.exe" for root in roots if root]
    if machine.system == MACOS:
        return [Path("/Applications/Zotero.app"), home / "Applications" / "Zotero.app"]
    on_path = machine.which("zotero")
    return [*([Path(on_path)] if on_path else []), Path("/opt/zotero/zotero"),
            Path("/usr/lib/zotero/zotero"), Path("/var/lib/flatpak/app/org.zotero.Zotero"),
            home / ".local" / "share" / "flatpak" / "app" / "org.zotero.Zotero"]  # fmt: skip


def _profiles(machine: Machine) -> list[Path]:
    """The folders that hold Zotero's profiles on this system: on Linux, Flathub's Zotero keeps
    its own, under `~/.var/app`."""
    if machine.system == WINDOWS:
        roaming = machine.env.get("APPDATA") or str(machine.home / "AppData" / "Roaming")
        return [Path(roaming) / "Zotero" / "Zotero" / "Profiles"]
    if machine.system == MACOS:
        return [machine.home / "Library" / "Application Support" / "Zotero" / "Profiles"]
    return [machine.home / ".zotero" / "zotero",
            machine.home / ".var" / "app" / "org.zotero.Zotero" / ".zotero" / "zotero"]


def _in_a_profile(machine: Machine) -> bool:
    profiles = []
    for folder in _profiles(machine):
        try:
            profiles += [path for path in folder.iterdir() if path.is_dir()]
        except OSError:
            continue
    names = (f"{BETTER_BIBTEX_ID}.xpi", BETTER_BIBTEX_ID)
    return any(machine.exists(profile / "extensions" / name)
               for profile in profiles for name in names)  # fmt: skip


def _zotero(machine: Machine) -> tuple[Seen, Seen]:
    from manuscript_guard.zotero import client

    if machine.zotero_ping():
        state = machine.better_bibtex()
        if state in (client.READY, client.KEYS_MISSING):
            bbt = Seen("better-bibtex", FOUND, "answering in Zotero")
        elif state == client.BUSY:
            bbt = Seen("better-bibtex", FOUND, "in Zotero, which is busy and answered slowly")
        elif state == client.NO_BETTER_BIBTEX:
            bbt = Seen("better-bibtex", MISSING, "Zotero is running and Better BibTeX does "
                       "not answer in it")  # fmt: skip
        else:
            bbt = _bbt_in_profile(machine)
        return Seen("zotero", FOUND, "running"), bbt
    installed = next((place for place in _zotero_places(machine) if machine.exists(place)), None)
    if installed is None:
        return (Seen("zotero", MISSING, "not running, and not where its installers put it"),
                Seen("better-bibtex", MISSING, "it needs Zotero first"))  # fmt: skip
    zotero = Seen("zotero", FOUND, f"installed at {installed}; not running, so not asked",
                  path=str(installed))  # fmt: skip
    return zotero, _bbt_in_profile(machine)


def _bbt_in_profile(machine: Machine) -> Seen:
    if _in_a_profile(machine):
        return Seen("better-bibtex", FOUND, "installed in Zotero's profile; start Zotero for "
                    "it to answer")  # fmt: skip
    folders = " or ".join(str(folder) for folder in _profiles(machine))
    return Seen("better-bibtex", MISSING, f"not in Zotero's profile folder ({folders})")


# ---------------------------------------------------------------------------- poppler


def _beside(machine: Machine, program: str, name: str) -> bool:
    """Whether `name` is in the folder of `program`, as the variable's poppler is used."""
    folder = Path(program).parent
    return any(machine.exists(folder / candidate) for candidate in (name, f"{name}.exe"))


def _set_variable(machine: Machine, name: str, value: str) -> str:
    if machine.system == WINDOWS:
        return f'setx {name} "{value}"'
    return f"export {name}=\"{value}\" (in your shell's profile, so that it lasts)"


def _poppler(machine: Machine, quick: bool) -> Seen:
    """The pdftotext the tool asks for each word's place here, chosen as
    `pdf_program.placing` chooses it, each candidate asked to read a one-page PDF, the only one
    too: a program can be on PATH and not run, as MiKTeX's and Git's did not under Codex's
    Windows sandbox, which runs commands as another Windows user. One where winget or Homebrew
    put poppler is a candidate too, after PATH's (`pdf_program.install_folders`). Where none
    reads a PDF, the lines of none are read either. `quick` runs nothing."""
    named = machine.env.get(POPPLER, "").strip()
    if named and not _runs(machine, named):
        return _named_nothing(machine, named)
    windows, mac = machine.system == WINDOWS, machine.system == MACOS
    found = pdf_program.candidates(machine.env, machine.which, machine.exists, windows,
                                   installed=pdf_program.install_folders(machine.env, windows,
                                                                         mac))  # fmt: skip
    if not found:
        where = ", nor where winget puts poppler" if windows else (
            ", nor where Homebrew puts poppler" if mac else "")  # fmt: skip
        return Seen("poppler", MISSING, f"no pdftotext is on PATH{where}")
    if quick:
        others = (f", and {len(found) - 1} more; which reads PDFs is asked of each when one "
                  "is read" if len(found) > 1 else "")  # fmt: skip
        return Seen("poppler", FOUND, f"pdftotext found at {found[0]}{others}", path=found[0])
    chosen = pdf_program.choose(found, named=bool(named), run=machine.run, alone=True)
    broken = next((one for one in chosen.tried[:1] if named and one.failed), None)
    fix = (f"correct {POPPLER} or remove it: {broken.program} does not run here"
           if broken else None)  # fmt: skip
    passed = "".join(f"; passed over the one at {one.program}: {one.failed}"
                     for one in chosen.passed_over)  # fmt: skip
    if chosen.program is None:
        return Seen("poppler", MISSING, "no pdftotext here reads a PDF" + passed
                    + "; a program installed for one user may not run for another, as under "
                    "an agent's sandbox", fix=fix)  # fmt: skip
    family = next(one.family for one in chosen.tried if one.program == chosen.program)
    if family != "poppler":
        return Seen("poppler", PARTIAL, f"the pdftotext that runs here, at {chosen.program}, is "
                    f"{family or 'not poppler'}'s, which gives no word's place for a PDF's "
                    f"paragraphs{passed}", path=chosen.program, fix=fix)  # fmt: skip
    beside = [name for name in ("pdftoppm", "pdfinfo")
              if not (_beside(machine, chosen.program, name) or machine.which(name))]
    if beside:
        return Seen("poppler", PARTIAL, f"poppler's pdftotext at {chosen.program}, without "
                    f"{' or '.join(beside)}{passed}", path=chosen.program, fix=fix)  # fmt: skip
    state = PARTIAL if fix else FOUND
    return Seen("poppler", state, f"poppler's pdftotext, pdftoppm and pdfinfo "
                f"({chosen.program}){passed}", path=chosen.program, fix=fix)  # fmt: skip


def _runs(machine: Machine, named: str) -> bool:
    """Whether `named` is a file the system would run: on Windows a name with no extension
    runs as its ".exe", which Windows adds when it starts a program (round 2 of the review of
    #1043)."""
    path = Path(named)
    if machine.exists(path):
        return True
    return (machine.system == WINDOWS and not path.suffix
            and machine.exists(path.with_name(f"{path.name}.exe")))  # fmt: skip


def _named_nothing(machine: Machine, named: str) -> Seen:
    """MANUSCRIPT_GUARD_POPPLER naming no file: the tool reads with a pdftotext on PATH, if one
    is there, but the variable says the author meant another, so putting it right is the step,
    and installing poppler is one only where PATH has none."""
    fix = f"correct {POPPLER} or remove it: it names {named}, which is not there"
    on_path = machine.which("pdftotext")
    if on_path:
        return Seen("poppler", PARTIAL, f"{POPPLER} names {named}, which is not there; the "
                    f"pdftotext on PATH is {on_path}", path=on_path, fix=fix)  # fmt: skip
    return Seen("poppler", MISSING, f"{POPPLER} names {named}, which is not there, and no "
                "pdftotext is on PATH", fix=fix)  # fmt: skip


# ---------------------------------------------------------------------------- R


def _r_places(machine: Machine) -> list[Path]:
    """Rscript where CRAN's Windows installer puts it, newest first: it adds nothing to PATH."""
    if machine.system != WINDOWS:
        return []
    found = []
    for root, below in (("PROGRAMFILES", ("R",)), ("LOCALAPPDATA", ("Programs", "R"))):
        if not machine.env.get(root):
            continue
        base = Path(machine.env[root], *below)
        try:
            versions = sorted((path for path in base.iterdir() if path.name.startswith("R-")),
                              key=lambda path: _version_key(path.name), reverse=True)  # fmt: skip
        except OSError:
            continue
        found += [path / "bin" / "Rscript.exe" for path in versions]
    return [path for path in found if machine.exists(path)]


def _version_key(name: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", name))


def _r(machine: Machine, quick: bool) -> tuple[Seen, Seen]:
    from manuscript_guard.setup.tools import R_PACKAGES, ask_r, r_advice
    from manuscript_guard.verify import RSCRIPT_VARIABLE

    rscript = machine.env.get(RSCRIPT_VARIABLE) or machine.which("Rscript")
    fix = None
    if not rscript:
        placed = _r_places(machine)
        if not placed:
            return (Seen("r", MISSING, "no Rscript is on PATH"),
                    Seen("r-packages", MISSING, "they need R first", lacks=R_PACKAGES))
        rscript = str(placed[0])
        fix = _set_variable(machine, RSCRIPT_VARIABLE, rscript)
    off_path = f"; it is not on PATH, and {RSCRIPT_VARIABLE} names it" if fix else ""
    r_state = PARTIAL if fix else FOUND
    if quick:
        return (Seen("r", r_state, f"Rscript at {rscript}{off_path}", path=rscript, fix=fix),
                Seen("r-packages", UNSEEN, "not asked here: `manuscript-guard doctor` asks R"))
    answer = ask_r(rscript, machine.run)
    if answer.failure:
        return (Seen("r", PARTIAL, answer.failure, path=rscript, fix=fix),
                Seen("r-packages", UNSEEN, "R did not say which packages it has"))
    r = Seen("r", r_state, f"R {answer.version} at {rscript}{off_path}", path=rscript, fix=fix)
    if not answer.missing:
        return r, Seen("r-packages", FOUND, ", ".join(R_PACKAGES), path=rscript)
    return r, Seen("r-packages", MISSING, f"R lacks {', '.join(answer.missing)}; in R, "
                   f"{r_advice(answer.missing)}", path=rscript, lacks=answer.missing)


# ---------------------------------------------------------------------------- the rest


def _pypdf(machine: Machine) -> Seen:
    """pypdf, with its version where its metadata gives one: it is never imported."""
    if not machine.has_module("pypdf"):
        return Seen("pypdf", MISSING, "not importable by this Python")
    version = machine.pypdf().version if machine.pypdf is not None else ""
    return Seen("pypdf", FOUND, f"{version}, importable" if version else "importable")


def _model(machine: Machine) -> Seen:
    from manuscript_guard.panel.providers import PRESETS

    keys = sorted({preset.key_env for preset in PRESETS.values()
                   if preset.key_env and machine.env.get(preset.key_env)})  # fmt: skip
    ollama = machine.which("ollama")
    if keys or ollama:
        seen = [*(f"{name} is set" for name in keys), *([f"Ollama at {ollama}"] if ollama else [])]
        return Seen("model", FOUND, "; ".join(seen))
    return Seen("model", MISSING, "no provider's key is set, and no ollama is on PATH")


def look(machine: Machine | None = None, *, quick: bool = False) -> dict[str, Seen]:
    """Every piece of `PIECES`, as found on `machine` (this one by default). The probes that
    wait on a program or on Zotero run side by side, so that the whole takes as long as the
    slowest, R starting, and not their sum."""
    from concurrent.futures import ThreadPoolExecutor

    machine = machine or here()
    with ThreadPoolExecutor(max_workers=4) as pool:
        zotero = pool.submit(_zotero_quick if quick else _zotero, machine)
        r = pool.submit(_r, machine, quick)
        poppler = pool.submit(_poppler, machine, quick)
        pandoc = pool.submit(_which, machine, "pandoc", "pandoc", quick)
        # It says its version with a command of its own, and refuses --version.
        mcp = pool.submit(_which, machine, "zotero-mcp", "zotero-mcp", quick, "version")
        found = {
            "latex": _latex(machine),
            "perl": _which(machine, "perl", "perl", quick=True),
            "connector": Seen("connector", UNSEEN, "a browser extension cannot be seen from "
                              "here: if your browser has no Zotero button, install it"),
            "quarto": _which(machine, "quarto", "quarto", quick=True),
            "git": _which(machine, "git", "git", quick=True),
            "pypdf": _pypdf(machine),
            "model": _model(machine),
        }
        found["zotero"], found["better-bibtex"] = zotero.result()
        found["r"], found["r-packages"] = r.result()
        found["poppler"] = poppler.result()
        found["pandoc"] = pandoc.result()
        found["zotero-mcp"] = mcp.result()
    return {piece.key: found[piece.key] for piece in PIECES}


def _zotero_quick(machine: Machine) -> tuple[Seen, Seen]:
    """Zotero's ping alone; Better BibTeX unasked unless it may be looked for on disk."""
    if machine.zotero_ping():
        return (Seen("zotero", FOUND, "running"),
                Seen("better-bibtex", UNSEEN, "not asked here: `manuscript-guard doctor` asks"))
    return _zotero(machine)
