"""The shell guard of the vault, the folder where the data are held outside the project.

The operating system keeps the folder from the agent (`vault/`, docs/vault.md). This is a
guard against an agent's ordinary commands and not against a deliberate evasion: `vault run`
and `vault release` are the person's, at a terminal, and a command that names the folder, or
the variable a run is given it in, is refused while this session can read the folder, and
put to the person otherwise. `hooks.py` has the handler that asks (`guard_submission`).
"""

from __future__ import annotations

import contextlib
import os
import re
import sys
from pathlib import Path

from manuscript_guard import hooks_base, hooks_words
from manuscript_guard.hooks_base import _recorded
from manuscript_guard.hooks_words import (
    _DEEPEST_PATH,
    _LONGEST_PATH,
    _NAMES_TOOL,
    Readings,
    _joined,
    _stricter,
    _tool_words,
)

#: How long the shell guard waits, from the first look on disk, to learn whether a command
#: names the folder and whether the folder can be read. Past it, with a vault registered, the
#: command is taken as one that reads it.
VAULT_GUARD_LIMIT = 3.0
#: How long the session start waits for the same, counted from its own start.
VAULT_LIMIT = 5.0
#: `vault` then `run` or `release`, in one command of the line, to be read closer. The `&` of
#: `2>&1` and `&>` ends no command.
_VAULT_VERB = re.compile(
    r"(?i)\bvault\b(?:[^;&|\n]|(?<=[<>])&|&(?=>))*?\b(?:run|release)\b"
)
_VAULT_VERBS = ("run", "release")
#: The options of `vault` that take a value: what follows one is no subcommand.
_VAULT_VALUED = ("--as", "--path")
_RUNS_VAULT = (
    "`manuscript-guard vault run` runs the analysis on the data held in the vault, and `vault "
    "release` lets what it wrote into the project once the custodian's checks pass: each is "
    "the person's to run, at a terminal the agent cannot read, after reading the scripts and "
    "what they wrote (docs/vault.md). Run it yourself."
)
_NAMES_VAULT_RUN = (
    "this command names `manuscript-guard vault run` or `vault release` in a form the guard "
    "does not read exactly as an invocation of it. A run on the real data, and what leaves "
    "the vault, are the person's decision."
)
#: The variable a run on the data is given the folder in, however a shell spells it.
_VAULT_VARIABLE = re.compile(r"manuscript_guard_vault", re.IGNORECASE)
#: What a word needs to lead out of the folder a command is sent from.
_MAY_LEAVE = re.compile(r"[/\\~]|\.\.")
#: The home, as each shell names it where `~` is not written: a POSIX shell's `$HOME` and
#: `${HOME}`, PowerShell's `$env:USERPROFILE` and `$env:HOME` (braced too), cmd's
#: `%USERPROFILE%` and `%HOMEDRIVE%%HOMEPATH%`. Each is read as `~` where it begins a path;
#: in any case, the direction in which a lookalike is refused rather than let through.
_HOME_VARIABLE = re.compile(
    r"(?i)(?<![\w$%])(?:\$\{HOME\}|\$HOME|\$\{env:(?:USERPROFILE|HOME)\}|\$env:(?:USERPROFILE|HOME)"
    r"|%USERPROFILE%|%HOMEDRIVE%%HOMEPATH%)(?![\w%])"
)
#: Where a word joins one path to another: a colon (a POSIX search path, a container's
#: volume, `/secure:/data`) or a semicolon (a Windows search path inside quotes). Kept, so
#: that a drive's colon is told from a semicolon.
_JOINS = re.compile(r"([:;])")
#: The working folder, as each shell names it: read as `.` where it begins a path.
_HERE_VARIABLE = re.compile(
    r"(?i)(?<![\w$%])(?:\$\(pwd\)|\$\(Get-Location\)|\(Get-Location\)|\$\{PWD\}|\$PWD)"
    r"(?![\w%])"
)
#: Inside a quoted word, a program's own quotes, and what ends a word of it besides.
_QUOTES = re.compile(r"[\"']")
_INSIDE = re.compile(r"[\s()\[\],=;&|<>`]+")
_INSIDE_UNESCAPED = re.compile(r"(?<!\\)[\s()\[\],=;&|<>`]+")
#: A word that begins with a drive, `C:` or `C:x`: a path, though it has no separator.
_DRIVE = re.compile(r"[A-Za-z]:")
#: Git Bash's drive, written with one slash or two: `/c/x`, `//c/x`.
_GIT_BASH_DRIVES = re.compile(r"//?([A-Za-z])(/.*)")
_VAULT_UNREADABLE = (
    "The vault's local file, .manuscript-guard/vault.local.yaml, cannot be read, so which "
    "folder holds the data is not known here, and a command that names a path is refused. Run "
    "`manuscript-guard vault check`, or `manuscript-guard vault init --refresh`, at a terminal."
)


def _vault_subcommand(words: list[str]) -> str | None:
    """The subcommand of `vault`, as argparse reads it: the first word after `vault` that is
    neither an option nor the value of one that takes a value."""
    valued = False
    for word in words:
        if valued:
            valued = False
        elif word.startswith("-"):
            valued = word in _VAULT_VALUED
        else:
            return word.casefold()
    return None


def _vault_runs(command: str) -> tuple[str | None, str | None]:
    """Why a `vault run` or `vault release` in this command is refused, and why one is put to
    the person, read as `_posts` reads `communicate publish --post`: refused in an invocation
    of `vault` read exactly whose subcommand is one of them, the same words in both shells'
    reading; asked where the tool, `vault` and the verb are named in a form not read exactly,
    or outside an invocation. A file or a person named `release` is no subcommand."""
    joined = _joined(command)
    texts = [*joined, *(re.sub("[\\\\`'\"]", "", text) for text in joined)]
    if not any(_NAMES_TOOL.search(text) and _VAULT_VERB.search(text) for text in texts):
        return None, None
    return _stricter(command, _vault_runs_as_read)


def _vault_runs_as_read(readings: Readings) -> tuple[str | None, str | None]:
    running = named_elsewhere = False
    for invocations, _clean in readings:
        for words in invocations:
            tool = _tool_words(words)
            if tool and tool[0].casefold() == "vault":
                running = running or _vault_subcommand(tool[1:]) in _VAULT_VERBS
            elif tool is None:
                said = " ".join(words)
                named_elsewhere = named_elsewhere or bool(
                    _NAMES_TOOL.search(said) and _VAULT_VERB.search(said))  # fmt: skip
    exact = all(clean for _invocations, clean in readings)
    if exact and running:
        return _RUNS_VAULT, None
    if exact and not named_elsewhere:
        return None, None
    return None, _NAMES_VAULT_RUN


def _names_vault_variable(command: str) -> bool:
    return bool(_VAULT_VARIABLE.search(command)
                or _VAULT_VARIABLE.search(re.sub("[\\\\`'\"]", "", command)))  # fmt: skip


def _comparable(path: str) -> str:
    """A path as two spellings of it compare: `..` and `.` taken out, and on Windows one
    kind of slash and one case. On macOS one case too: its volumes are most often
    case-insensitive, and on one that is not, a command is refused that need not be."""
    found = os.path.normcase(os.path.normpath(path))
    return found.lower() if sys.platform == "darwin" else found


def _within(path: str, folder: str) -> bool:
    """Whether `path` is `folder` or inside it, both `_comparable`. A folder whose name
    begins with the vault's, `data2` beside `data`, is not inside it."""
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def _pieces(word: str) -> list[str]:
    """The word, then each path it joins to another by a colon or a semicolon, where it joins
    any: `/opt/lib:/secure/extract` is also `/opt/lib` and `/secure/extract`. On Windows a
    drive's letter keeps its colon, `C:/tools;D:/secure` being `C:/tools` and `D:/secure`."""
    split = _JOINS.split(word)
    if len(split) == 1:
        return [word]
    parts = [split[0]]
    for join, part in zip(split[1::2], split[2::2], strict=True):
        # One letter, a colon, then a slash: a drive's colon on Windows. Across a semicolon
        # there is no drive: `C;/tools` is `C` and `/tools`.
        if (os.name == "nt" and join == ":" and len(parts[-1]) == 1 and parts[-1].isalpha()
                and part[:1] in ("/", "\\")):  # fmt: skip
            parts[-1] += ":" + part
        else:
            parts.append(part)
    return [word, *(part for part in parts if part)]


def _sub_words(word: str) -> list[str]:
    """The word, each part of it between quotes of either kind, and each word of those parts:
    a quoted program names its paths inside it, `python -c "pd.read_csv('/secure/x.csv')"`.
    The parts keep their spaces, so that a path with a space in it is read whole too."""
    parts = [part for part in _QUOTES.split(word) if part]
    words = [one for part in parts for one in _INSIDE.split(part) if one]
    # And split where a space is not escaped, the escape then taken off: `cat /x/My\ Data/y`
    # inside `bash -c "..."` (the fix-only round of #488).
    escaped = [one.replace("\\ ", " ") for part in parts
               for one in _INSIDE_UNESCAPED.split(part) if one]  # fmt: skip
    return list(dict.fromkeys([word, *parts, *words, *escaped]))


def _vault_path(word: str, cwd: Path) -> str | None:
    """Where a word of a command points, as written: from the folder the command is sent from,
    `~` as the home, and Git Bash's `/c/...` and `//c/...` as `C:/...`."""
    if len(word) > _LONGEST_PATH:
        return None
    if word.startswith("~"):
        word = os.path.expanduser(word)
    elif os.name == "nt" and (drive := _GIT_BASH_DRIVES.fullmatch(word)):
        word = f"{drive[1]}:{drive[2]}"
    return os.path.join(cwd, word)


def _vault_named(command: str, cwd: Path, folders: list[str], *, links: bool = True) -> bool:
    """Whether a word of the command is the vault's folder or a path inside it, in any
    spelling `hooks_words._words` finds a path in: quoted or not, after an `=` or an `@`, joined
    to another by a colon or a semicolon, relative, from the home as `~` or as each shell
    names it, as
    Git Bash writes a drive, with another case on Windows and macOS, or through a link of the
    command's. `folders` are the folder's spellings the registration kept, as typed and as its
    links lead, so that none of the folder's links is looked up here. A path held in a variable
    of the agent's own, built at run time or globbed for the folder itself is not seen
    (DESIGN.md, Known gaps)."""
    kept = {_comparable(folder) for folder in folders}
    text = _HERE_VARIABLE.sub(".", _HOME_VARIABLE.sub("~", command))
    # The command's own words, the parts and words inside their quotes (`_sub_words`, the word
    # itself first), and the pieces each is joined from by `:` or `;`.
    pieces = list(dict.fromkeys(piece for word in hooks_words._words(text)
                                for sub in _sub_words(word) for piece in _pieces(sub)))  # fmt: skip
    # Every path as written first, which needs no look on disk.
    paths = dict.fromkeys(path for piece in pieces if (path := _vault_path(piece, cwd)))
    if any(_within(_comparable(path), one) for path in paths for one in kept):
        return True
    if not links:
        return False
    # Then through links, on this machine only: asking Windows about `//host/share` waits for
    # the host. The working folder first, once: inside the vault, every name is a path in it.
    with contextlib.suppress(OSError, ValueError, RuntimeError):
        if any(_within(_comparable(os.path.realpath(cwd)), one) for one in kept):
            return True
    # A piece that could be a path is followed, every one. A bare name leads out of the
    # working folder only as a link the folder holds, so it is followed only where it names
    # one: the folder is listed once, and a long quoted program is a few looks, not hundreds.
    held = _links_held(cwd)
    followed = dict.fromkeys(
        path for piece in pieces
        if (_MAY_LEAVE.search(piece) or (os.name == "nt" and _DRIVE.match(piece))
            or _bare(piece) in held)
        and (path := _vault_path(piece, cwd))
    )  # fmt: skip
    for path in followed:
        if path.startswith(("\\\\", "//")) or len(Path(path).parts) > _DEEPEST_PATH:
            continue
        with contextlib.suppress(OSError, ValueError, RuntimeError):
            if any(_within(_comparable(os.path.realpath(path)), one) for one in kept):
                return True
    return False


def _links_held(folder: Path) -> set[str]:
    """The names of the entries of `folder` that are links, as `_bare` writes a name: a symbolic
    link, and on Windows a junction or any other reparse point, which `is_symlink` misses.
    Empty where the folder cannot be listed."""
    import stat

    held: set[str] = set()
    with contextlib.suppress(OSError), os.scandir(folder) as entries:
        for entry in entries:
            with contextlib.suppress(OSError):
                reparse = os.name == "nt" and bool(
                    getattr(entry.stat(follow_symlinks=False), "st_file_attributes", 0)
                    & stat.FILE_ATTRIBUTE_REPARSE_POINT)  # fmt: skip
                if entry.is_symlink() or reparse:
                    held.add(_bare(entry.name))
    return held


def _bare(name: str) -> str:
    """A bare name as the file system matches it: as `_comparable` writes it, and on Windows
    without the trailing dots and spaces Win32 drops (`extract.` is `extract`)."""
    return _comparable(name.rstrip(". ") if os.name == "nt" else name)


def _names_the_vault(command: str, cwd: Path, folders: list[str], *,
                     links: bool = True) -> str | None:  # fmt: skip
    """`variable` where the command names MANUSCRIPT_GUARD_VAULT, `folder` where a word of it
    is the vault's folder or a path inside it (`_vault_named`; through a link of the command's
    only with `links`), else None."""
    if _names_vault_variable(command):
        return "variable"
    if folders and _vault_named(command, cwd, folders, links=links):
        return "folder"
    return None


def _vault_reasons(variable: bool | None, readable: bool) -> str:
    what = {True: "names MANUSCRIPT_GUARD_VAULT, the variable a run on the data is given "
                  "the vault's folder in",
            False: "names the vault's folder",
            None: "may name the vault's folder"}[variable]  # fmt: skip
    if readable:
        return (
            f"This command {what}, and the data there can be read from this session (or "
            "whether they can was not found in time): the separation the vault relies on is "
            "not in place, so the command is refused. Work on data/synthetic/; the person "
            "runs what reads the data, at a terminal (docs/vault.md)."
        )
    return (
        f"This command {what}. The folder cannot be read from this session now, but what a "
        "command does there is the person's decision (docs/vault.md)."
    )


def _vault_here(payload: dict) -> bool:
    """Whether a vault is registered on this machine for the project the command is sent
    from."""
    from manuscript_guard.vault import probe

    try:
        root = hooks_base._project_root(payload)
        return root is not None and probe.local_file(root).is_file()
    except (OSError, ValueError):
        return True  # not known: asked


def _vault_looked_at(command: str, payload: dict, found: dict) -> None:
    """What `_guards_vault` asks of the disk, each answer put in `found` as it comes: whether
    a vault is registered here, what the command names of it, and whether it can be read."""
    from manuscript_guard.vault import probe

    here = Path(os.path.abspath(payload.get("cwd") or Path.cwd()))
    # Upwards from the folder as written first: one reached through a link into the vault
    # resolves to a folder above which there is no project.
    try:
        root = next((up for up in (here, *here.parents) if (up / "paper.yaml").is_file()),
                    None) or hooks_base._project_root(payload)  # fmt: skip
    except (OSError, ValueError):
        root = hooks_base._project_root(payload)
    if root is None or not probe.local_file(root).is_file():
        return
    found["registered"] = True
    try:
        spellings = probe.local_spellings(root)
    except probe.VaultFileError:
        found["unreadable"] = True
        return
    cwd = Path(os.path.abspath(payload.get("cwd") or Path.cwd()))
    # As written first, with no look on disk; then through the command's links.
    named = _names_the_vault(command, cwd, spellings, links=False)
    if named is None:
        named = _names_the_vault(command, cwd, spellings)
    found["named"] = named
    if found["named"] is not None:
        try:
            found["said"] = probe.state(root)[0]
        except (probe.VaultFileError, OSError, ValueError):
            found["said"] = None  # not known: taken as readable


def _guards_vault(command: str, payload: dict) -> tuple[str | None, str | None]:
    """Why a command that names the vault's folder or its variable is refused, and why one is
    put to the person: refused while this session can read the folder (decision 3 of the
    vault's design), or where that cannot be learnt in `VAULT_GUARD_LIMIT`; asked where it
    cannot. Nothing is asked of a project with no vault registered on this machine.

    Every look on disk, the project's vault files, the links of the command's words and the
    probe, is made on a thread within `VAULT_GUARD_LIMIT`, but for `_vault_here`'s look behind a
    command that only names `vault run` or `release`. The words are compared as written
    first, with no look on disk. Past the limit: a command that names the folder as written is
    refused, the probe not having said it cannot be read; one whose words were being followed
    through their links, in a project whose vault is known, is refused as one that may name
    it; one stopped before the vault was found is let through. A vault local file that is
    there and cannot be read refuses the command.

    A command with no word that can lead out of the folder it is sent from, no slash, no
    backslash, no `~` and no `..`, names no folder outside the project, and is let through
    before any folder is looked at: the guard fires on every shell command."""
    import threading

    if not _MAY_LEAVE.search(command) and not _names_vault_variable(command):
        return None, None
    from manuscript_guard.vault import probe

    found: dict = {}

    def look() -> None:
        try:
            _vault_looked_at(command, payload, found)
        except Exception as exc:  # noqa: BLE001 - a hook must never break the session
            _recorded(exc, "guard-submission: the vault")
            found["failed"] = True

    worker = threading.Thread(target=look, name="manuscript-guard-vault-guard", daemon=True)
    worker.start()
    worker.join(VAULT_GUARD_LIMIT)
    if worker.is_alive():
        hooks_base._LEFT_RUNNING.append(worker)
        if not found.get("registered") or ("named" in found and found["named"] is None):
            return None, None
        named = found.get("named")
        return _vault_reasons(None if named is None else named == "variable", readable=True), None
    if found.get("unreadable"):
        return _VAULT_UNREADABLE, None
    if found.get("failed") or found.get("named") is None:
        return None, None
    variable = found["named"] == "variable"
    if found.get("said") == probe.UNREACHABLE:
        return None, _vault_reasons(variable, readable=False)
    return _vault_reasons(variable, readable=True), None


def _vault_line(answer: str | None) -> str:
    """The session's line on the vault, from what the probe answered."""
    from manuscript_guard.vault import probe

    if answer == probe.READABLE:
        return (
            "manuscript-guard: the data in the vault's folder can be read from this session, "
            "so the separation the vault relies on is not in place (docs/vault.md). Work on "
            "data/synthetic/, and do not read the folder, list it or name it in a command: the "
            "person runs what reads the data, at a terminal."
        )
    if answer == probe.UNREACHABLE:
        return "manuscript-guard: the vault's folder cannot be reached from this session."
    return (
        f"manuscript-guard: whether this session can read the vault's folder was not found in "
        f"{VAULT_LIMIT:g} s, or its files under .manuscript-guard/ and design/ could not be "
        "read: run `manuscript-guard vault check`. Until it says otherwise, do not read the "
        "folder or name it in a command."
    )


def _vault_started(payload: dict):
    """The probe of the vault, started, where the project has one registered here."""
    from manuscript_guard.vault import probe

    root = hooks_base._project_root(payload)
    if root is None or not probe.local_file(root).is_file():
        return None
    return probe.Pending(root)
