"""Which programs have a newer version than the one installed, and the commands that update
them: `check`.

Each package manager is asked once, for every program it knows: winget (`winget upgrade`),
Homebrew (`brew outdated --json=v2`), apt (`apt list --upgradable`, from the lists the last
`apt-get update` fetched), uv (`uv tool list`), pip (`pip index versions`) and R (CRAN's
version against the one R loads). A copy conda or pixi installed is held to conda-forge's
record instead, and updated by conda or pixi, never by pip (`conda`). The manager decides what
is out of date. A program it has no record of, one installed by hand, is said to have nothing
newer from that manager, not to be the latest there is. Better BibTeX's latest is its latest
release on GitHub. The plugin is held to the package, as the session-start hook holds them
(`hooks.stale_plugin_notice`). pypdf is held to the version that mends a known flaw, not to
PyPI's latest (`old_pypdf`).

Each question has a time limit. One not answered in time, or not at all as offline, is "not
checked": nothing waits on the network for long, and nothing fails for it. Everything comes
in through the `Machine`, so that a test asks nothing of the machine it runs on.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import zipfile
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from manuscript_guard.doctor.conda import (
    CONDA,
    CONDA_FORGE_RECORD,
    CONDA_PIP,
    FROM_CONDA_FORGE,
    PIXI_GLOBAL,
    PIXI_PROJECT,
    conda_forge_latest,
    environment,
    update_command,
)
from manuscript_guard.doctor.pieces import BY_KEY, LINUX, MACOS, PIECES, WINDOWS
from manuscript_guard.doctor.probe import BETTER_BIBTEX_ID, FOUND, PARTIAL, Machine, Seen

CURRENT = "current"
OUTDATED = "outdated"
UNCHECKED = "unchecked"

#: Seconds a package manager has to say what is out of date: winget refreshes its source
#: first, and uv, pip and R ask the network.
LATEST_LIMIT = 120
#: The keys of the two versions that are not pieces of `PIECES`.
OWN = "manuscript-guard"
PLUGIN = "plugin"
MCP_PACKAGE = "zotero-mcp-server"
R_REPOSITORY = "https://cloud.r-project.org"
R_CHECKED = ("jsonlite", "digest")
RELEASE_API = "https://api.github.com/repos/retorquere/zotero-better-bibtex/releases/latest"
WINGET_UPGRADE = ("winget", "upgrade", "--exact", "--source", "winget",
                  "--accept-package-agreements", "--accept-source-agreements")  # fmt: skip
#: winget's word for "no upgrade applies" (APPINSTALLER_CLI_ERROR_UPDATE_NOT_APPLICABLE), as
#: Python reads the exit code on Windows.
NO_UPGRADE = (0x8A15002B, 0x8A15002B - 2**32)

#: How manuscript-guard itself was installed (`Own.kind`).
EDITABLE = "editable"
UV_TOOL = "uv tool"
UV_PIP = "uv pip"
PIPX = "pipx"
PIP = "pip"
#: Run from a source tree that was never installed (`PYTHONPATH`).
SOURCE = "source"
#: How a version winget cut in its table is held: neither installed nor available is known.
CUT = "(cut)"


@dataclass(frozen=True)
class Version:
    """One program as its package manager sees it: `state`, a sentence (`said`), the version
    installed and the latest where they are known, and what updates it. A command `prefix`
    takes `names`, and versions with the same prefix are updated by one command; `commands`
    run as they are; `r_names` are installed anew by R; `xpi` fetches Better BibTeX's file."""

    key: str
    state: str
    said: str
    installed: str | None = None
    latest: str | None = None
    prefix: tuple[str, ...] = ()
    names: tuple[str, ...] = ()
    commands: tuple[tuple[str, ...], ...] = ()
    r_names: tuple[str, ...] = ()
    xpi: bool = False
    #: Whether updating it asks for an administrator's rights: sudo, for apt.
    admin: bool = False
    #: Whether its `commands` run only after the person's yes, never in the daily update: pip,
    #: where pip put manuscript-guard in a conda environment, and what updates an old pypdf. One
    #: that updates manuscript-guard too, as pixi global's does, runs in it all the same on a
    #: day manuscript-guard is itself out of date, and waits for the yes on any other.
    attended: bool = False


@dataclass(frozen=True)
class Own:
    """manuscript-guard as installed: its version, how (`kind`), the Python it runs in, the
    checkout an editable install is from, and the environment conda or pixi keeps it in
    (`prefix`), with a pixi workspace's manifest."""

    version: str
    kind: str
    python: str
    checkout: str = ""
    prefix: str = ""
    manifest: str = ""


def own() -> Own:
    """This copy of manuscript-guard, as its installed files say now. The version is read from
    them each time, not taken from the module: `__version__` keeps the version it was imported
    with, so after an update it would hold the plugin to the old one, and an update that worked
    would be said to have failed (round 1 of the review of #1068).

    An editable install is the exception: its files were written once, by `pip install -e`,
    and `git pull` moves `__version__` alone, which doctor never updates (round 2). A copy
    that is not the installed one, run through `PYTHONPATH` from a checkout beside an
    installed wheel or from a checkout an editable install does not point at, is run from a
    source tree, which git updates; so is one where no installation is found."""
    from importlib import metadata

    from manuscript_guard import __version__

    # Not resolved: under uv's `--link-mode symlink` the file links into uv's cache, outside
    # the installation it belongs to (round 3).
    here = Path(__file__).absolute()
    tree = Own(__version__, SOURCE, sys.executable, str(here.parents[1]))
    try:
        dist = metadata.distribution(OWN)
    except (metadata.PackageNotFoundError, ValueError, OSError):
        return tree
    try:
        direct = json.loads(dist.read_text("direct_url.json") or "{}")
        installer = (dist.read_text("INSTALLER") or "").strip()
    except (ValueError, OSError):
        direct, installer = {}, ""
    if isinstance(direct, dict) and (direct.get("dir_info") or {}).get("editable"):
        checkout = path_of(str(direct.get("url", "")))
        # The running copy's own checkout, src/manuscript_guard/doctor/ up from here: one nested
        # inside it, a worktree under .claude/worktrees say, is another source tree (round 3).
        if _same(here.parents[3], checkout):
            return Own(__version__, EDITABLE, sys.executable, checkout)
        return tree
    try:
        installed_here = _under(here, str(dist.locate_file("")))
    except (OSError, TypeError, ValueError, NotImplementedError):
        installed_here = False
    if not installed_here:
        return tree
    version = str(dist.version or __version__)
    prefix = Path(sys.prefix)
    if (prefix / "uv-receipt.toml").is_file():
        return Own(version, UV_TOOL, sys.executable)
    if (prefix / "pipx_metadata.json").is_file():
        return Own(version, PIPX, sys.executable)
    kind, manifest = environment(prefix, installer, os.environ, _home(prefix))
    if kind:
        return Own(version, kind, sys.executable, prefix=str(prefix), manifest=manifest)
    return Own(version, UV_PIP if installer == "uv" else PIP, sys.executable)


def _home(prefix: Path) -> Path:
    """The user's home folder; `prefix` where none is known, which holds no pixi."""
    try:
        return Path.home()
    except (RuntimeError, KeyError, OSError):
        return prefix


def _brew_said(name: str, old: dict, installed: str, latest: str) -> str:
    """What is installed and what is newer, where brew may leave out which version is
    installed (round 4 of the review of #1068)."""
    unsaid = [item for item, pair in old.items() if pair[0] == "?"]
    if not unsaid:
        return f"{installed} installed; {name} has {latest}"
    if len(unsaid) == len(old):
        return f"{name} has {latest}, and does not say which version is installed"
    said = ", ".join(pair[0] for pair in old.values() if pair[0] != "?")
    return (f"{said} installed, and {name} does not say which version of "
            f"{', '.join(unsaid)} is; {name} has {latest}")


def _under(path: Path, root: str) -> bool:
    """Whether `path` lies in the folder `root`, letter case aside on Windows, as written or
    with every link followed."""
    if not root:
        return False
    try:
        pairs = ((path.absolute(), Path(root).absolute()), (path.resolve(), Path(root).resolve()))
    except (OSError, ValueError):
        return False
    for inside, top in ((os.path.normcase(str(a)), os.path.normcase(str(b))) for a, b in pairs):
        if inside == top or inside.startswith(top.rstrip(os.sep) + os.sep):
            return True
    return False


def _same(folder: Path, other: str) -> bool:
    """Whether `folder` is the folder `other`, letter case aside on Windows."""
    if not other:
        return False
    try:
        mine, theirs = folder.resolve(), Path(other).resolve()
    except (OSError, ValueError):
        return False
    return os.path.normcase(str(mine)) == os.path.normcase(str(theirs))


def path_of(url: str) -> str:
    """The folder a `file:` URL names, as this system writes it: "file:///home/u/x" is
    "/home/u/x", and "file:///C:/x" on Windows is "C:\\x"."""
    from urllib.parse import urlparse
    from urllib.request import url2pathname

    parts = urlparse(url)
    return url2pathname(parts.path) if parts.scheme == "file" else url


def numbers(text: str | None) -> tuple[int, ...] | None:
    """"v7.0.5" as (7, 0, 5); None for anything that is not dotted digits after a "v"."""
    match = re.fullmatch(r"v?(\d+(?:\.\d+)*)", (text or "").strip())
    return tuple(int(part) for part in match.group(1).split(".")) if match else None


# ---------------------------------------------------------------------------- asking


def _ask(machine: Machine, argv: list[str], env: dict | None = None) -> tuple[int, str] | None:
    """What `argv` prints on its standard output and its exit code; None where it cannot be
    run or does not finish in time."""
    extra = {"env": env} if env is not None else {}
    try:
        done = machine.run(argv, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=LATEST_LIMIT, check=False, **extra)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.returncode, done.stdout or ""


def winget_outdated(code: int, text: str, ids: Iterable[str]) -> dict[str, tuple[str, str]] | None:
    """`{id: (installed, available)}` for each of `ids` in `winget upgrade`'s table; {} where
    it printed no table and said it was done, None where it failed. Its headings are in the
    system's language and its names may be cut, but an id and the two versions after it are
    not, so a row is found by the id alone."""
    lines = text.splitlines()
    if not any(len(line.strip()) >= 10 and set(line.strip()) == {"-"} for line in lines):
        return {} if code == 0 or code in NO_UPGRADE else None
    wanted = {name.lower(): name for name in ids}
    found: dict[str, tuple[str, str]] = {}
    cut: set[str] = set()
    for line in lines:
        tokens = line.split()
        for index, token in enumerate(tokens):
            if token.lower() not in wanted:
                cut |= _cut(token, wanted)
                continue
            installed, rest = _version_token(tokens[index + 1:])
            available, _rest = _version_token(rest)
            if installed and available:
                found[wanted[token.lower()]] = (installed, available)
    return {**{name: (CUT, CUT) for name in cut}, **found}


def _cut(token: str, wanted: dict[str, str]) -> set[str]:
    """The ids of `wanted` that `token` may be cut from ("JohnMacFarlane.Pa\u2026"): a row
    winget cut cannot say what it holds, so each is "not checked" rather than current."""
    stem = token.removesuffix("\u2026").removesuffix("...")
    if stem == token or len(stem) < 3:
        return set()
    return {name for lowered, name in wanted.items() if lowered.startswith(stem.lower())}


def _version_token(tokens: list[str]) -> tuple[str, list[str]]:
    """The first version in `tokens`, "< 26.4" as winget writes one it cannot read, and the
    rest."""
    if not tokens:
        return "", []
    if tokens[0] in ("<", ">") and len(tokens) > 1:
        return f"{tokens[0]} {tokens[1]}", tokens[2:]
    return tokens[0], tokens[1:]


def brew_outdated(text: str) -> dict[str, tuple[str, str]] | None:
    """`{name: (installed, current)}` from `brew outdated --json=v2`, formulae and casks."""
    try:
        data = json.loads(text)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    found = {}
    for kind in ("formulae", "casks"):
        for item in data.get(kind) or []:
            if not isinstance(item, dict) or not isinstance(item.get("name"), str):
                continue
            installed = item.get("installed_versions") or ["?"]
            current = item.get("current_version")
            if current:
                found[item["name"]] = (str(installed[-1]), str(current))
    return found


APT_LINE = re.compile(r"^([^/\s]+)/\S+\s+(\S+)\s+\S+\s+\[upgradable from: ([^\]]+)\]")


def apt_outdated(text: str) -> dict[str, tuple[str, str]]:
    """`{package: (installed, candidate)}` from `apt list --upgradable`, run in the C locale."""
    found = {}
    for line in text.splitlines():
        match = APT_LINE.match(line.strip())
        if match:
            found[match.group(1)] = (match.group(3).strip(), match.group(2))
    return found


UV_LINE = re.compile(r"^(\S+) v(\S+)(?: \[latest: v?([^\]\s]+)\])?\s*$")


def uv_tools(text: str) -> dict[str, tuple[str, str | None]]:
    """`{tool: (installed, latest)}` from `uv tool list`, latest None where it is not said."""
    found = {}
    for line in text.splitlines():
        match = UV_LINE.match(line.strip())
        if match and not line.startswith("-"):
            found[match.group(1)] = (match.group(2), match.group(3))
    return found


def pip_latest(text: str) -> str | None:
    """The latest version `pip index versions` names."""
    match = re.search(r"^\s*LATEST:\s*(\S+)", text, re.MULTILINE) or re.match(
        r"\s*\S+ \(([^)]+)\)", text)
    return match.group(1) if match else None


#: R code that says which of `R_CHECKED` CRAN has a newer version of than the one R loads,
#: then that it finished. `old.packages()` would also name an older copy in another library,
#: one R does not load. A warning, as offline, is a failure, so that nothing is said to be
#: current that was not asked.
R_OLD = (
    "ok <- TRUE; ap <- tryCatch(available.packages(repos = '" + R_REPOSITORY + "'), "
    "warning = function(w) { ok <<- FALSE; NULL }, error = function(e) { ok <<- FALSE; NULL }); "
    "if (ok) { for (p in c(" + ", ".join(f"'{name}'" for name in R_CHECKED) + ")) { "
    "v <- tryCatch(as.character(packageVersion(p)), error = function(e) NA_character_); "
    "if (!is.na(v) && p %in% rownames(ap) && "
    "package_version(ap[p, 'Version']) > package_version(v)) "
    "cat('MG_OLD', p, v, ap[p, 'Version'], '\\n') }; cat('MG_DONE\\n') }"
)


def r_outdated(text: str) -> dict[str, tuple[str, str]] | None:
    if "MG_DONE" not in text:
        return None
    found = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 4 and parts[0] == "MG_OLD" and parts[1] in R_CHECKED:
            found[parts[1]] = (parts[2], parts[3])
    return found


# ---------------------------------------------------------------------------- one source each


def _manager_versions(machine: Machine, seen: dict[str, Seen]) -> list[Version]:
    """The pieces found here, as the system's package manager sees them."""
    name = {WINDOWS: "winget", MACOS: "brew", LINUX: "apt"}[machine.system]
    pieces = [piece for piece in PIECES
              if _installed(piece.key, seen, machine) and piece.manager_names(name)]
    if not pieces:
        return []
    if not machine.which("apt-get" if name == "apt" else name):
        return [Version(piece.key, UNCHECKED, f"{name} is not installed, so no newer version "
                        "was looked for") for piece in pieces]  # fmt: skip
    outdated = _outdated(machine, name, [n for p in pieces for n in p.manager_names(name)])
    if outdated is None:
        return [Version(piece.key, UNCHECKED, f"{name} did not say, in "
                        f"{LATEST_LIMIT} seconds, whether a newer version exists")
                for piece in pieces]  # fmt: skip
    versions = []
    for piece in pieces:
        old = {n: outdated[n] for n in piece.manager_names(name) if n in outdated}
        if any(CUT in pair for pair in old.values()):
            versions.append(Version(piece.key, UNCHECKED, f"{name} cut its id in its table, so "
                                    "whether it has a newer version cannot be read"))
            continue
        if not old:
            versions.append(Version(piece.key, CURRENT, _nothing_newer(name, piece)))
            continue
        installed = ", ".join(pair[0] for pair in old.values())
        latest = ", ".join(pair[1] for pair in old.values())
        prefix, admin = _prefix(name, piece, old)
        said = _brew_said(name, old, installed, latest)
        versions.append(Version(piece.key, OUTDATED, said, installed, latest, prefix, tuple(old),
                                admin=admin))  # fmt: skip
    return versions


def _nothing_newer(name: str, piece) -> str:
    if name == "brew" and piece.cask:
        # `brew outdated` leaves out a cask that updates itself unless asked with --greedy;
        # asked so, it would name one its own updater has already brought up to date.
        return ("brew lists no newer version; it leaves a cask that updates itself to that "
                "program's own updater")
    return f"{name} has no newer version"


def _prefix(name: str, piece, old: dict) -> tuple[tuple[str, ...], bool]:
    if name == "winget":
        return WINGET_UPGRADE, False
    if name == "apt":
        return ("sudo", "apt-get", "install", "--only-upgrade", "-y"), True
    casks = [n for n in old if n in piece.cask]
    return (("brew", "upgrade", "--cask") if casks else ("brew", "upgrade")), False


def _outdated(machine: Machine, name: str, names: list[str]) -> dict | None:
    if name == "winget":
        asked = _ask(machine, ["winget", "upgrade", "--source", "winget",
                               "--accept-source-agreements", "--disable-interactivity"])
        return None if asked is None else winget_outdated(*asked, names)
    if name == "brew":
        asked = _ask(machine, ["brew", "outdated", "--json=v2"])
        return None if asked is None or asked[0] != 0 else brew_outdated(asked[1])
    asked = _ask(machine, ["apt", "list", "--upgradable"], env={**machine.env, "LC_ALL": "C"})
    return None if asked is None or asked[0] != 0 else apt_outdated(asked[1])


def _installed(key: str, seen: dict[str, Seen], machine: Machine) -> bool:
    if key == "model":
        return bool(machine.which("ollama"))
    return key in seen and seen[key].state in (FOUND, PARTIAL)


def _ask_uv(machine: Machine, *more: str) -> tuple[int, str] | None:
    return _ask(machine, ["uv", "tool", "list", *more]) if machine.which("uv") else None


def _uv(listed: tuple[int, str] | None,
        newer: tuple[int, str] | None) -> dict[str, tuple[str, str | None]] | None:
    """Each uv tool, with its latest where a newer one exists, from `uv tool list` and
    `uv tool list --outdated`; None where uv cannot say."""
    if listed is None or listed[0] != 0:
        return None
    tools = uv_tools(listed[1])
    if newer is None or newer[0] != 0:
        return {name: (version, "?") for name, (version, _latest) in tools.items()}
    return {**{name: (version, None) for name, (version, _latest) in tools.items()},
            **uv_tools(newer[1])}


def _uv_version(key: str, package: str, tools: dict | None, what: str) -> Version:
    if tools is None:
        return Version(key, UNCHECKED, f"uv did not say whether {what} has a newer version")
    installed, latest = tools[package]
    if latest == "?":
        return Version(key, UNCHECKED, f"{installed} installed; uv did not say, in "
                       f"{LATEST_LIMIT} seconds, whether a newer version exists", installed)
    if latest is None:
        return Version(key, CURRENT, f"{installed}, the latest uv knows of", installed, installed)
    return Version(key, OUTDATED, f"{installed} installed; {latest} is out", installed, latest,
                   ("uv", "tool", "upgrade"), (package,))


def _mcp(machine: Machine, seen: dict[str, Seen], tools: dict | None) -> Version | None:
    if not _installed("zotero-mcp", seen, machine):
        return None
    if tools is not None and MCP_PACKAGE in tools:
        return _uv_version("zotero-mcp", MCP_PACKAGE, tools, "it")
    return Version("zotero-mcp", UNCHECKED, "not installed with uv, so no newer version was "
                   f"looked for; with uv, `uv tool install {MCP_PACKAGE}` installs it so")


def _r_packages(machine: Machine, seen: dict[str, Seen], renv: bool) -> Version | None:
    packages = seen.get("r-packages")
    if packages is None or packages.state != FOUND or not packages.path:
        return None
    if renv:
        return Version("r-packages", UNCHECKED, "renv keeps this project's packages: in R, "
                       "renv::status() says what is out of date")  # fmt: skip
    asked = _ask(machine, [packages.path, "--vanilla", "-e", R_OLD])
    outdated = None if asked is None else r_outdated(asked[1])
    if outdated is None:
        return Version("r-packages", UNCHECKED, f"R did not say, in {LATEST_LIMIT} seconds, "
                       "whether CRAN has a newer jsonlite or digest")  # fmt: skip
    if not outdated:
        return Version("r-packages", CURRENT, "CRAN has no newer jsonlite or digest")
    said = "; ".join(f"{name} {old} installed, CRAN has {new}"
                     for name, (old, new) in outdated.items())  # fmt: skip
    return Version("r-packages", OUTDATED, said,
                   ", ".join(pair[0] for pair in outdated.values()),
                   ", ".join(pair[1] for pair in outdated.values()), r_names=tuple(outdated))


def _bbt_installed(machine: Machine) -> str | None:
    """The version of the Better BibTeX in Zotero's profile, from its manifest."""
    from manuscript_guard.doctor.probe import _profiles

    for folder in _profiles(machine):
        try:
            profiles = [path for path in folder.iterdir() if path.is_dir()]
        except OSError:
            continue
        for profile in profiles:
            packed = profile / "extensions" / f"{BETTER_BIBTEX_ID}.xpi"
            unpacked = profile / "extensions" / BETTER_BIBTEX_ID / "manifest.json"
            try:
                if packed.is_file():
                    with zipfile.ZipFile(packed) as xpi:
                        manifest = json.loads(xpi.read("manifest.json"))
                elif unpacked.is_file():
                    manifest = json.loads(unpacked.read_text("utf-8"))
                else:
                    continue
            except (OSError, ValueError, KeyError, zipfile.BadZipFile):
                continue
            version = manifest.get("version") if isinstance(manifest, dict) else None
            if isinstance(version, str):
                return version
    return None


def _better_bibtex(machine: Machine, seen: dict[str, Seen]) -> Version | None:
    if not _installed("better-bibtex", seen, machine):
        return None
    installed = _bbt_installed(machine)
    if installed is None:
        return Version("better-bibtex", UNCHECKED, "its version cannot be read from Zotero's "
                       "profile; Zotero updates its plugins itself unless that is turned off")
    latest = _release_tag(machine)
    if latest is None:
        return Version("better-bibtex", UNCHECKED, f"{installed} installed; GitHub did not say "
                       "which release is the latest", installed)  # fmt: skip
    have, out = numbers(installed), numbers(latest)
    if have is None or out is None:
        return Version("better-bibtex", UNCHECKED, f"{installed} installed; the latest release "
                       f"is {latest}, and the two cannot be compared", installed, latest)
    if have >= out:
        return Version("better-bibtex", CURRENT, f"{installed}, the latest release",
                       installed, latest)  # fmt: skip
    return Version("better-bibtex", OUTDATED, f"{installed} installed; {latest} is out (Zotero "
                   "updates its plugins itself unless that is turned off)", installed, latest,
                   xpi=True)  # fmt: skip


def _release_tag(machine: Machine) -> str | None:
    if machine.release is None:
        return None
    answer = machine.release(RELEASE_API)
    if answer is None or getattr(answer, "status", None) != 200:
        return None
    try:
        tag = json.loads(answer.body).get("tag_name")
    except (ValueError, AttributeError):
        return None
    return str(tag).removeprefix("v") if isinstance(tag, str) else None


def _own(mine: Own | None, tools: dict | None, latest: str | None,
         machine: Machine) -> Version | None:
    """manuscript-guard as installed, against the latest uv, PyPI or, for a copy conda or pixi
    installed, conda-forge names (`latest`)."""
    if mine is None:
        return None
    if mine.kind in (EDITABLE, SOURCE):
        how = "an editable install from" if mine.kind == EDITABLE else "run from the source tree at"
        return Version(OWN, UNCHECKED, f"{mine.version}, {how} {mine.checkout or 'a checkout'}: "
                       "git updates it, not doctor", mine.version)  # fmt: skip
    if mine.kind == PIXI_PROJECT:
        # Left at the workspace's lock, as an renv project's R packages are (Basile,
        # 2026-12-17): updating it would change pixi.lock, which the author keeps.
        where = f"the pixi workspace of {mine.manifest}" if mine.manifest else "a pixi workspace"
        return Version(OWN, UNCHECKED, f"{mine.version}, from {where}: it stays at that "
                       "workspace's lock, and `pixi update manuscript-guard`, run there, "
                       "updates it", mine.version)  # fmt: skip
    if mine.kind == UV_TOOL:
        if tools is None or OWN not in tools:
            return Version(OWN, UNCHECKED, f"{mine.version}; uv did not say whether a newer "
                           "version exists", mine.version)  # fmt: skip
        return _uv_version(OWN, OWN, tools, "manuscript-guard")
    forge = mine.kind in FROM_CONDA_FORGE
    source = "conda-forge" if forge else "PyPI"
    if latest is None:
        said = ("conda-forge's record did not say which is its latest" if forge
                else f"PyPI was not reached in {LATEST_LIMIT} seconds")  # fmt: skip
        return Version(OWN, UNCHECKED, f"{mine.version}; {said}", mine.version)
    have, out = numbers(mine.version), numbers(latest)
    if have is None or out is None:
        return Version(OWN, UNCHECKED, f"{mine.version} installed; {source}'s latest is "
                       f"{latest}, and the two cannot be compared", mine.version, latest)
    if have >= out:
        return Version(OWN, CURRENT, f"{mine.version}, the latest on {source}", mine.version,
                       latest)  # fmt: skip
    pip = (mine.python, "-m", "pip", "install", "--upgrade", OWN)
    commands = ((update_command(machine, mine),) if forge else
                {PIPX: (("pipx", "upgrade", OWN),),
                 UV_PIP: (("uv", "pip", "install", "--python", mine.python, "--upgrade", OWN),),
                 PIP: (pip,), CONDA_PIP: (pip,)}[mine.kind])  # fmt: skip
    said = f"{mine.version} installed; {latest} is on {source}"
    if mine.kind == CONDA_PIP:
        said += (". pip installed it in a conda environment, so the daily update leaves it for "
                 "`doctor --install`")
    return Version(OWN, OUTDATED, said, mine.version, latest, commands=commands,
                   attended=mine.kind == CONDA_PIP)  # fmt: skip


def _pypi_latest(machine: Machine, mine: Own) -> str | None:
    if mine.kind == UV_PIP:
        if not machine.which("uv"):
            return None
        asked = _ask(machine, ["uv", "pip", "list", "--outdated", "--python", mine.python,
                               "--format", "json"])  # fmt: skip
        if asked is None or asked[0] != 0:
            return None
        try:
            rows = json.loads(asked[1])
        except ValueError:
            return None
        row = next((row for row in rows if isinstance(row, dict) and row.get("name") == OWN),
                   None)  # fmt: skip
        return str(row.get("latest_version")) if row else mine.version
    asked = _ask(machine, [mine.python, "-m", "pip", "index", "versions", OWN,
                           "--disable-pip-version-check"])  # fmt: skip
    return None if asked is None or asked[0] != 0 else pip_latest(asked[1])


def _plugin_entry(machine: Machine) -> tuple[str, dict] | str | None:
    """The `claude` found and the manuscript-guard plugin it lists; None where there is no
    `claude` or it has no such plugin, UNCHECKED where it did not say. `claude` is run as
    found, since on Windows an npm install's `claude.cmd` is found by its full name alone."""
    claude = machine.which("claude") if machine.own is not None else None
    if not claude:
        return None
    asked = _ask(machine, [claude, "plugin", "list", "--json"])
    try:
        listed = json.loads(asked[1]) if asked and asked[0] == 0 else None
    except ValueError:
        listed = None
    if not isinstance(listed, list):
        return UNCHECKED
    entry = next((item for item in listed if isinstance(item, dict)
                  and str(item.get("id", "")).split("@")[0] == OWN), None)  # fmt: skip
    return (claude, entry) if entry is not None else None


def _plugin(found: tuple[str, dict] | str | None, package: str | None) -> Version | None:
    """The plugin Claude Code has installed, held to this package as it is installed now
    (`package`), as the session-start hook holds them."""
    if found is None:
        return None
    if found == UNCHECKED:
        return Version(PLUGIN, UNCHECKED, f"Claude Code did not say, in {LATEST_LIMIT} seconds, "
                       "which plugins it has")  # fmt: skip
    claude, entry = found
    plugin = str(entry.get("version", ""))
    have, wanted = numbers(plugin), numbers(package)
    if have is None or wanted is None:
        return Version(PLUGIN, UNCHECKED, f"Claude Code names its version {plugin!r}")
    if have > wanted:
        return Version(PLUGIN, CURRENT, f"{plugin}, newer than this package ({package}): "
                       "updating the package brings them level", plugin, plugin)  # fmt: skip
    if have == wanted:
        return Version(PLUGIN, CURRENT, f"{plugin}, the package's version", plugin, package)
    plugin_id = str(entry.get("id"))
    market = plugin_id.split("@", 1)[1] if "@" in plugin_id else OWN
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", market):
        # A name a command line could misread is not put in one: Claude Code says it.
        return Version(PLUGIN, OUTDATED, f"{plugin} in Claude Code, behind this package "
                       f"({package}); update it from Claude Code's /plugin menu", plugin, package)
    return Version(PLUGIN, OUTDATED, f"{plugin} in Claude Code, behind this package "
                   f"({package}); a session started after the update has the new skills",
                   plugin, package,
                   commands=((claude, "plugin", "marketplace", "update", market),
                             (claude, "plugin", "update", plugin_id)))  # fmt: skip


# ---------------------------------------------------------------------------- all of them


def check(machine: Machine, seen: dict[str, Seen], *, renv: bool = False) -> dict[str, Version]:
    """Each program found here, and manuscript-guard and its plugin, as their package managers
    see them. Every question runs at once, each in a thread of its own, so that the whole
    takes as long as the slowest, which has its time limit. The plugin is held to the package
    as uv, or else its installed files, say it is now."""
    from manuscript_guard.doctor import old_pypdf

    mine = machine.own() if machine.own is not None else None
    with ThreadPoolExecutor(max_workers=8) as pool:
        managed = pool.submit(_manager_versions, machine, seen)
        listed = pool.submit(_ask_uv, machine)
        newer = pool.submit(_ask_uv, machine, "--outdated")
        r = pool.submit(_r_packages, machine, seen, renv)
        bbt = pool.submit(_better_bibtex, machine, seen)
        entry = pool.submit(_plugin_entry, machine)
        # pip reads PyPI for pip's own copy in a conda environment, and writes nothing there.
        kind = mine.kind if mine is not None else None
        newest = (pool.submit(_pypi_latest, machine, mine)
                  if kind in (PIP, UV_PIP, PIPX, CONDA_PIP) else
                  pool.submit(conda_forge_latest, machine) if kind in FROM_CONDA_FORGE
                  else None)  # fmt: skip
        uv = _uv(listed.result(), newer.result())
        mine_now = _own(mine, uv, newest.result() if newest is not None else None, machine)
        package = mine_now.installed if mine_now is not None else None
        found = [*managed.result(), r.result(), bbt.result(), _mcp(machine, seen, uv),
                 old_pypdf.version(machine, seen), mine_now, _plugin(entry.result(), package)]
    return {version.key: version for version in found if version is not None}


def update_commands(versions: Iterable[Version]) -> tuple[tuple[str, ...], ...]:
    """The commands that update the outdated `versions`: one for each command prefix, naming
    every program it updates, then those that run as they are. winget is given one program to
    a command: where one of several ids finds no single copy to update (two installed, say),
    winget stops the whole command ("Not all queries returned one result", 0x8A150067), and
    the others are not updated either, as winget 1.30's log showed on 2026-12-12."""
    grouped: dict[tuple[str, ...], list[str]] = {}
    own_commands: list[tuple[str, ...]] = []
    for version in versions:
        if version.state != OUTDATED:
            continue
        if version.prefix:
            grouped.setdefault(version.prefix, []).extend(
                name for name in version.names if name not in grouped.get(version.prefix, []))
        own_commands += [command for command in version.commands if command not in own_commands]
    commands: list[tuple[str, ...]] = []
    for prefix, names in grouped.items():
        if prefix[0] == "winget":
            commands += [(*prefix, name) for name in names]
        else:
            commands.append(prefix + tuple(names))
    return (*commands, *own_commands)


def label(key: str) -> str:
    return {OWN: "manuscript-guard", PLUGIN: "its plugin"}.get(key) or BY_KEY[key].label


__all__ = ["CONDA", "CONDA_FORGE_RECORD", "CONDA_PIP", "CURRENT", "OUTDATED", "OWN",
           "PIXI_GLOBAL", "PIXI_PROJECT", "PLUGIN", "UNCHECKED", "Own", "Version", "check",
           "environment", "label", "own", "update_commands"]
