"""Which `pdftotext` reads a PDF here, for its lines and for each word's place.

The candidates are each `pdftotext` on PATH in PATH's order and the program
`MANUSCRIPT_GUARD_POPPLER` names, then one where winget or Homebrew put poppler
(`install_folders`). A PDF's lines, which every reader of its text reads, are
read by the first on PATH that reads a PDF, else by the variable's, else by one where winget or
Homebrew put poppler (`program`). Each word's
place, for its paragraphs (`auditing.pdf_layout`) and the words of a page drawn
(`checking.pages`), is asked of the variable's program where it reads a PDF, else of the
first poppler that does, only poppler's giving it, else of the first program that does
(`places_program`). Where there is one candidate, it is the one, and nothing is run to choose
it. Where there are more, each in turn is asked its version and given a one-page PDF made
here (`PROBE`) until one is chosen.

A program can be on PATH and not run there. Codex's Windows sandbox runs each command as
another Windows user: there MiKTeX's pdftotext, installed for one user, found no setup, and
Windows would not start Git's (2026-12-15). The lines are read by the first on PATH that
runs, as they were by the first on PATH before: poppler's reads them otherwise than Xpdf's,
and with it, in place of the Xpdf first on PATH in Git Bash, 13 of the corpus's 55 PDFs had
their reference list no longer told into entries (2026-12-15). `pdfinfo` and `pdftoppm` are
taken from the folder of the program asked for each word's place, else from PATH (`beside`).

A program started before poppler was installed, an agent's app among them, has the PATH of
before: under Codex's Windows sandbox the only pdftotext on PATH was MiKTeX's, which did not
run, and the agent could not install poppler, winget not starting there and no address
resolving (2026-12-16). Installed by the person, poppler is found where winget or Homebrew
put it, after those on PATH and the variable's, as a new terminal finds it last on PATH. One
anywhere else is not looked for (docs/design/known-gaps.md). Each choice is made once a
process for the same programs on disk (`choice`, `placing`); `forget` drops them.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from manuscript_guard.findings import cut

#: The variable that names a pdftotext, asked first for each word's place.
POPPLER = "MANUSCRIPT_GUARD_POPPLER"
NAME = "pdftotext"
#: Seconds a program is given to say its version or to read `PROBE`. MiKTeX's first start
#: for a user can take some of them.
PROBE_SECONDS = 30
#: The line `PROBE` holds.
WORDS = "manuscript-guard reads this line"
#: winget's id for poppler, the package `doctor` installs on Windows (`doctor.pieces`).
WINGET_ID = "oschwartz10612.Poppler"
#: Where Homebrew puts the programs it installs: on Apple silicon, then on Intel.
HOMEBREW = (Path("/opt/homebrew/bin"), Path("/usr/local/bin"))


def _probe(words: str) -> bytes:
    """A PDF of one page that holds `words` in Helvetica, each offset of its cross-reference
    table counted as the file is written."""
    stream = b"BT /F1 12 Tf 72 720 Td (" + words.encode("ascii") + b") Tj ET"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    table = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1, table)  # fmt: skip
    return bytes(out)


PROBE = _probe(WORDS)


@dataclass(frozen=True)
class Tried:
    """A candidate as it answered: its family ("poppler", "Xpdf" or ""), its version, and
    why it did not read `PROBE`, a clause, or "" where it read it."""

    program: str
    family: str
    version: str
    failed: str

    @property
    def name(self) -> str:
        """As a report names it: "pdftotext 24.04.0 (poppler)"."""
        name = f"{NAME} {self.version}" if self.version else NAME
        return f"{name} ({self.family})" if self.family else name


@dataclass(frozen=True)
class Choice:
    """The program chosen, or None, and the candidates tried to choose it, in their order:
    none where there was one candidate or none."""

    program: str | None
    tried: tuple[Tried, ...] = ()

    @property
    def passed_over(self) -> tuple[Tried, ...]:
        return tuple(one for one in self.tried if one.failed)


def _named(named: str, is_file: Callable[[Path], bool], windows: bool,
           env: Mapping[str, str] | None = None) -> str | None:
    """The file the variable names, as the system would run it: on Windows a name with no
    extension runs as the first of its forms PATHEXT lists that is there, before a file of
    that name with none, which Windows does not start."""
    path = Path(named)
    if windows and not path.suffix:
        for form in _forms(path.name, os.environ if env is None else env, windows):
            if is_file(path.with_name(form)):
                return str(path.with_name(form))
    return named if is_file(path) else None


def _same(path: str) -> str:
    return os.path.normcase(os.path.realpath(path))


def _forms(name: str, env: Mapping[str, str], windows: bool) -> tuple[str, ...]:
    """The files that run as `name`: on Windows those with an extension PATHEXT lists, a
    file with none being one Windows does not start; elsewhere the name itself."""
    if not windows:
        return (name,)
    extensions = [ext for ext in env.get("PATHEXT", "").split(os.pathsep) if ext.strip()]
    return tuple(f"{name}{ext.strip().lower()}" for ext in extensions or (".exe",))


def _runs_as_is(program: str, env: Mapping[str, str], windows: bool) -> bool:
    return not windows or Path(program).name.lower() in _forms(NAME, env, windows)


def candidates(env: Mapping[str, str], which: Callable[[str], str | None],
               is_file: Callable[[Path], bool], windows: bool, *,
               named_first: bool = True, installed: Sequence[Path] = ()) -> list[str]:
    """The programs to choose from, in their order: where `which` finds a pdftotext, that one
    and each other in PATH's folders, on Windows only a file PATHEXT says Windows runs; and
    the one the variable names, where it is a file, before them where `named_first`, as for
    each word's place, else after them, as for the lines; then the one in each of `installed`
    (`install_folders`). A program reached twice, by a link or by two spellings of its
    folder, is counted once, where it comes first."""
    on_path = []
    first = which(NAME)
    if first:
        if _runs_as_is(first, env, windows):
            on_path.append(first)
        files = _forms(NAME, env, windows)
        for folder in env.get("PATH", "").split(os.pathsep):
            there = next((Path(folder) / file for file in files
                          if folder and is_file(Path(folder) / file)), None)  # fmt: skip
            if there is not None:
                on_path.append(str(there))
    named = env.get(POPPLER, "").strip()
    file = _named(named, is_file, windows, env) if named else None
    found = ([file] if file else []) + on_path if named_first else on_path + (
        [file] if file else [])  # fmt: skip
    for folder in installed:
        there = next((folder / form for form in _forms(NAME, env, windows)
                      if is_file(folder / form)), None)  # fmt: skip
        if there is not None:
            found.append(str(there))
    unique: dict[str, str] = {}
    for program in found:
        unique.setdefault(_same(program), program)
    return list(unique.values())


def _version_key(name: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", name))


def install_folders(env: Mapping[str, str], windows: bool, mac: bool) -> list[Path]:
    """The folders the package manager `doctor` installs poppler with puts its programs in,
    looked in past PATH. On Windows, winget's, as `winget --info` names them (read
    2026-12-16): for the user, then for the machine, the links folder and the folder of each
    version of `WINGET_ID` in the packages folder, newest first, then the machine's 32-bit
    packages folder, which has no links of its own. winget adds the package's folder to PATH
    where it cannot make links, as on a Windows without developer mode. On a Mac, Homebrew's.
    Elsewhere none: apt puts poppler in /usr/bin, which is on every PATH."""
    if mac:
        return list(HOMEBREW)
    if not windows:
        return []
    roots = [(Path(env[key], *below), links) for key, below, links in (
        ("LOCALAPPDATA", ("Microsoft", "WinGet"), True), ("PROGRAMFILES", ("WinGet",), True),
        ("PROGRAMFILES(X86)", ("WinGet",), False)) if env.get(key)]  # fmt: skip
    folders = []
    for root, links in roots:
        if links:
            folders.append(root / "Links")
        try:
            found = list((root / "Packages").glob(f"{WINGET_ID}_*/poppler-*/Library/bin"))
        except OSError:
            found = []
        folders += sorted(found, key=lambda folder: _version_key(folder.parent.parent.name),
                          reverse=True)  # fmt: skip
    return folders


def installed_here() -> list[Path]:
    """`install_folders` for this machine. The test suite makes it give none
    (tests/conftest.py), so that a test that empties PATH finds no poppler that the machine
    running it has elsewhere."""
    return install_folders(os.environ, os.name == "nt", sys.platform == "darwin")


#: What each program's `-v` said, by the program and its size and time on disk. The choice
#: for the lines, the one for each word's place and the audit's notes of the program each
#: asked it again, four or five runs in one audit. An answer of one that did not start is not
#: kept, so that it is asked again; `forget` drops the rest.
_SAID: dict[tuple, tuple[str, str, str]] = {}


def _identify(program: str, run: Callable | None = None) -> tuple[str, str, str]:
    """Its family and version as `program -v` says them, "" for each it does not say, and
    why it does not start, as a clause, or "". Its exit says nothing, Xpdf's `-v` ending
    with 99. Asked again of the program unchanged on disk, it answers as it did, unless
    `run` is given (`_SAID`)."""
    if run is not None:
        return _asked(program, run)
    key = (program, stamp(program))
    if key not in _SAID:
        said = _asked(program, None)
        if said[2]:
            return said
        _SAID[key] = said
    return _SAID[key]


def _asked(program: str, run: Callable | None) -> tuple[str, str, str]:
    """`_identify`, running `program -v`."""
    try:
        done = (run or subprocess.run)(
            [program, "-v"], capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=PROBE_SECONDS, check=False,
        )  # fmt: skip
    except subprocess.TimeoutExpired:
        return "", "", f"it did not answer within {PROBE_SECONDS} seconds"
    except (OSError, subprocess.SubprocessError) as exc:
        return "", "", f"it could not be started ({getattr(exc, 'strerror', None) or exc})"
    said = f"{done.stdout or ''}\n{done.stderr or ''}"
    version = re.search(r"pdftotext version (\S+)", said)
    # Poppler's says Glyph & Cog's copyright too, under its own.
    family = "poppler" if "oppler" in said else "Xpdf" if "Glyph & Cog" in said else ""
    return family, version.group(1) if version else "", ""


def identify(program: str, run: Callable | None = None) -> tuple[str, str]:
    """Its family and version as `program -v` says them, or "" for each it does not say."""
    return _identify(program, run)[:2]


def _code(code: int) -> str:
    """An exit code as Windows names one of its own, "0xC0000269", or as a number."""
    if code < 0 and os.name == "nt":
        code &= 0xFFFFFFFF
    return f"exit 0x{code:08X}" if code >= 0xC0000000 else f"exit {code}"


def reads(program: str, run: Callable | None = None, started: str | None = None) -> str:
    """Why `program` did not read `PROBE`, as a clause, or "" where it read it: it gave the
    page's text on its standard output and ended with 0. Where no file can be written for it
    to read, only whether it starts is known: `started`, where it was asked already, as
    `_identify` asks it."""
    try:
        folder = tempfile.mkdtemp(prefix="mg-pdftotext-")
    except OSError:
        return _identify(program, run)[2] if started is None else started
    page = Path(folder) / "probe.pdf"
    try:
        try:
            page.write_bytes(PROBE)
        except OSError:
            return _identify(program, run)[2] if started is None else started
        done = (run or subprocess.run)(
            [program, "-enc", "UTF-8", str(page), "-"], capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=PROBE_SECONDS, check=False,
        )  # fmt: skip
    except subprocess.TimeoutExpired:
        return f"it did not answer within {PROBE_SECONDS} seconds"
    except (OSError, subprocess.SubprocessError) as exc:
        return f"it could not be started ({getattr(exc, 'strerror', None) or exc})"
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    said = cut(" ".join(f"{done.stderr or ''} {done.stdout or ''}".split()), 200)
    if done.returncode != 0:
        return f"it stopped with {_code(done.returncode)}" + (": " + said if said else "")
    if not (done.stdout or "").strip():
        return "it gave no text for a page that holds a line" + (" (" + said + ")" if said else "")
    return ""


def choose(found: Sequence[str], *, named: bool = False, run: Callable | None = None,
           alone: bool = False, places: bool = True) -> Choice:
    """The program to read with among `found` (`candidates`), as the module's docstring says:
    where `places`, for each word's place, the first where it reads and is the variable's
    (`named`, the first being the variable's) or poppler's, else the first that reads; else,
    for the lines, the first that reads. One candidate is taken untried unless `alone` asks
    for it to be tried too, as doctor does."""
    if not found:
        return Choice(None)
    if len(found) == 1 and not alone:
        return Choice(found[0])
    tried = []
    for at, program in enumerate(found):
        family, version, start = _identify(program, run)
        # One that does not start is not given the page: it would not start for that either.
        one = Tried(program, family, version, start or reads(program, run, started=""))
        tried.append(one)
        if not one.failed and (not places or (named and at == 0) or family == "poppler"):
            return Choice(program, tuple(tried))
    first = next((one.program for one in tried if not one.failed), None)
    return Choice(first, tuple(tried))


_CHOSEN: dict[tuple, Choice] = {}


def stamp(program: str) -> tuple[int, int] | None:
    """`program`'s size and time on disk, which change when it is replaced; None where it is
    no file, as a bare name."""
    try:
        stat = os.stat(program)
    except OSError:
        return None
    return stat.st_size, stat.st_mtime_ns


def _chosen(places: bool) -> Choice:
    """This process's choice, for each word's place or for the lines, for the variable and
    PATH as they are and the programs as they are on disk; made again where any changed, as
    where poppler has been installed since."""
    env, windows = os.environ, os.name == "nt"
    found = candidates(env, shutil.which, Path.is_file, windows, named_first=places,
                       installed=installed_here())  # fmt: skip
    named = env.get(POPPLER, "").strip()
    first_named = bool(places and named and found
                       and found[0] == _named(named, Path.is_file, windows))  # fmt: skip
    key = (places, tuple((program, stamp(program)) for program in found), first_named)
    if key not in _CHOSEN:
        _CHOSEN[key] = choose(found, named=first_named, places=places)
    return _CHOSEN[key]


def choice() -> Choice:
    """The choice of the pdftotext that reads a PDF's lines here (`program`)."""
    return _chosen(places=False)


def placing() -> Choice:
    """The choice of the pdftotext asked for each word's place here (`places_program`)."""
    return _chosen(places=True)


def program() -> str | None:
    """The pdftotext that reads a PDF's lines here, for every reader of its text: the first on
    PATH that reads a PDF, else the variable's, else one where winget or Homebrew put poppler;
    None where none is there or none reads one."""
    return choice().program


def places_program() -> str | None:
    """The pdftotext asked for each word's place here: the variable's where it reads a PDF,
    else the first poppler that does, else the first program that does; None where none is
    there or none reads one."""
    return placing().program


def family(program: str) -> str:
    """Whose `program` is, "poppler", "Xpdf" or "": as it said when the choice for each word's
    place tried it (`placing`), else as its `-v` says now."""
    known = next((one.family for one in placing().tried if one.program == program), None)
    return known if known is not None else identify(program)[0]


def forget() -> None:
    """Drop the choices made and what each program said, so that the next is made afresh."""
    _CHOSEN.clear()
    _SAID.clear()


def in_folder(name: str, folder: Path, windows: bool | None = None) -> str | None:
    """The program `name` in `folder`, as the system runs it there, or None."""
    windows = os.name == "nt" if windows is None else windows
    for file in _forms(name, os.environ, windows):
        if (folder / file).is_file():
            return str(folder / file)
    return None


def beside(name: str) -> str | None:
    """Poppler's `pdfinfo` or `pdftoppm`: the one in the folder of the pdftotext asked for each
    word's place (`places_program`), else the one on PATH, else None."""
    chosen = places_program()
    there = in_folder(name, Path(chosen).parent) if chosen else None
    return there or shutil.which(name)


def _system() -> str:
    """This system as `doctor` names it."""
    return "windows" if os.name == "nt" else "macos" if sys.platform == "darwin" else "linux"


def fix() -> str:
    """What to do where no pdftotext reads a PDF here: the command `doctor` gives for this
    system, for the person to run, where its package manager is here (`planning.manager`),
    else what `doctor` says. Under Codex's Windows sandbox the agent tried winget and a
    download, and neither could work there (2026-12-16); poppler installed is then found
    where that command puts it (`install_folders`), with nothing restarted."""
    from manuscript_guard.doctor import pieces, planning

    system = _system()
    manager, _get_one = planning.manager(system, shutil.which)
    command = planning.alone(pieces.BY_KEY["poppler"], system) if manager else None
    install = (f"the person runs `{command}` in a terminal of their own, since an agent's "
               "sandbox may not run an installer or reach the network, and it is then found "
               "where that puts it (`manuscript-guard doctor` says which program it finds)"
               if command else "`manuscript-guard doctor` says how")  # fmt: skip
    return (f"install poppler's pdftotext: {install}; or name one that runs here in {POPPLER}; "
            "or ask for the manuscript's source, a .docx, .md or .tex")


def unusable(found: Choice | None = None) -> str:
    """Why no pdftotext here reads a PDF, as a sentence's end: none was found, or each one
    found and what it did. "" where one is chosen."""
    found = found or choice()
    if found.program is not None:
        return ""
    named = os.environ.get(POPPLER, "").strip()
    gone = (f"{POPPLER} names {named}, which is not there; " if named and not _named(
        named, Path.is_file, os.name == "nt") else "")  # fmt: skip
    if not found.tried:
        return f"{gone}no pdftotext is installed here: {fix()}"
    each = "; ".join(f"the one at {one.program}: {one.failed}" for one in found.tried)
    return f"{gone}no pdftotext here reads a PDF: {each}. A program installed for one user " \
           f"may not run for another, as under an agent's sandbox: {fix()}"


def failing(why: str) -> str:
    """Why a PDF the chosen pdftotext failed on, or gave no text for, was not read: where
    that program does not read `PROBE` either (it was taken untried, being the only one), the
    program is said to be at fault, and what to do; else `why`, what that PDF gave."""
    found = choice()
    if found.program is None or found.tried:
        return why
    failed = reads(found.program)
    if not failed:
        return why
    return (f"the pdftotext at {found.program}, the only one here, does not read a PDF: "
            f"{failed}. A program installed for one user may not run for another, as under "
            f"an agent's sandbox: {fix()}")


__all__ = [
    "HOMEBREW",
    "NAME",
    "POPPLER",
    "PROBE",
    "PROBE_SECONDS",
    "WINGET_ID",
    "WORDS",
    "Choice",
    "Tried",
    "beside",
    "candidates",
    "choice",
    "choose",
    "failing",
    "family",
    "fix",
    "forget",
    "identify",
    "in_folder",
    "install_folders",
    "installed_here",
    "placing",
    "places_program",
    "program",
    "reads",
    "unusable",
]
