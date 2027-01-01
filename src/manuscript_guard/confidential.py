"""A folder marked as somebody else's paper, and what stops at it.

A journal sends a paper in confidence, and it is not to be given to a model of another. The mark
is a file in the folder, `MARK`. That it is there is the mark, whatever it holds. Nothing else in
the package looks for it: the command line (`refused`), the watch on what a process opens
(`for_a_model`), the two modules that send to a provider (`stop_if_marked`) and the hooks all ask
here (docs/design, "Somebody else's paper is in a folder that says so").

Imported at the start of every command and by the hooks, so it imports the standard library alone.
"""

from __future__ import annotations

import contextlib
import errno
import os
import stat
import sys
import threading
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path, PurePath
from typing import TYPE_CHECKING, Any

from manuscript_guard import streams
from manuscript_guard.other_computers import other_computer

if TYPE_CHECKING:
    import argparse

MARK = "confidential-paper.yaml"

#: The variables by which a command knows that an agent tool started its shell: Claude Code's two
#: and the one Codex sets where its sandbox has no network. Another tool's goes here once it has
#: been seen.
AGENTS = ("CLAUDECODE", "AI_AGENT", "CODEX_SANDBOX_NETWORK_DISABLED")

#: The commands that go on in a marked folder for a person, and what each reads of the paper.
READS_THEIRS = frozenset({"audit", "compare", "screen", "confidential"})
#: The commands that hold nothing of a paper, and that go on there for a model too. A command that
#: is in neither list is refused, so that a new one is until somebody puts it here.
READS_NONE = frozenset({"cite", "doctor", "hook", "mcp", "palettes", "serve", "stages"})

#: Longer than any path the system would open.
_LONGEST = 32_767
#: What Windows answers for a name no file can have, and for a path that is no path.
_NO_SUCH_NAME = frozenset({123, 161, 267})


@dataclass(frozen=True)
class Marked:
    """A marked folder, as the path that led to it writes it. `why` is empty, or says why the
    system would not let `folder` be looked at: then it is not known whether it is marked."""

    folder: Path
    why: str = ""

    def __str__(self) -> str:
        if self.why:
            return (f"{self.folder} could not be looked at for {MARK}, the file that marks "
                    f"somebody else's paper ({self.why})")  # fmt: skip
        return f"{self.folder} is marked as somebody else's paper ({MARK} is in it)"


class Confidential(BaseException):
    """Raised where a process that reads for a model comes to a file of a marked folder. It is no
    `Exception`, so that no handler on the way takes it for a file that cannot be read. It names
    the folder and never the file: a file's name is often the paper's title."""

    def __init__(self, found: Marked) -> None:
        super().__init__(f"{found}, so nothing of it is given to a model")
        self.found = found


# -------------------------------------------------------------------------------- the mark


def marked(path: str | os.PathLike[str], *,
           looked: dict[str, Marked | None] | None = None) -> Marked | None:  # fmt: skip
    """The marked folder `path` is, or is in, or None. It is looked for from the path as given, up
    to the top of the drive, and again from where its links lead. A folder that could not be
    looked at is given where no marked one is found. `looked` keeps what each folder was found to
    be, for one who asks of several paths at once."""
    looked = {} if looked is None else looked
    unsure = None
    for start in _both(path):
        for folder in _upwards(start):
            if folder not in looked:
                looked[folder] = _here(folder)
            found = looked[folder]
            if found is not None and not found.why:
                return found
            unsure = unsure or found
    return unsure


def near(path: str, looked: dict[str, Marked | None]) -> Marked | None:
    """`marked`, for one of the many files a command opens or names: a folder is looked at once, and
    a file for being a link. `looked` keeps what was found, by folder: whether it is marked or is
    in a marked one, where `marked` keeps whether it is marked itself."""
    if len(path) > _LONGEST or "\0" in path:
        return None
    # `link/../x` is beside where the link leads, for a POSIX system, and beside the link for a
    # reader of the path.
    ways = [os.path.abspath(path)]
    if ".." in path:
        ways.append(os.path.join(os.getcwd(), path))
    unsure = None
    for way in ways:
        if _a_device(way):
            continue
        folder = way if way in looked else _nearest(way)
        if folder not in looked:
            looked[folder] = marked(folder)
        found = looked[folder]
        if found is not None and not found.why:
            return found
        unsure = unsure or found
    return unsure


def _nearest(path: str) -> str:
    """The folder to look at for `path`: itself, or the first above it that is there. What is not
    there has no mark, and one command may name thousands of such paths."""
    while True:
        try:
            what = os.lstat(path)
        except (OSError, ValueError) as error:
            above = os.path.dirname(path)
            if above == path or not _is_not_there(error):
                return above
            path = above
        else:
            folder = stat.S_ISDIR(what.st_mode) or _leads(what)
            return path if folder else os.path.dirname(path)


def _is_not_there(error: Exception) -> bool:
    """Whether the system said of a path that no file has it, or that none can."""
    return (isinstance(error, (FileNotFoundError, NotADirectoryError, ValueError))
            or getattr(error, "winerror", None) in _NO_SUCH_NAME)  # fmt: skip


def _both(path: str | os.PathLike[str]) -> list[str]:
    """`path` in full, and where its links lead."""
    given = os.fspath(path)
    if len(given) > _LONGEST or "\0" in given:
        return []  # no file has such a path
    written, given = given, os.path.abspath(given)
    if _a_device(given):
        return []
    try:
        led = os.path.realpath(written)
    except (OSError, ValueError):
        return [given]
    return [given] if led == given else [given, led]


def _a_device(path: str) -> bool:
    """`nul`, a pipe or a console of Windows: below `\\\\.\\nul` any file "is there"."""
    return os.name == "nt" and path.startswith(("\\\\.\\", "\\\\?\\pipe\\"))


def _upwards(path: str) -> Iterator[str]:
    while True:
        yield path
        above = os.path.dirname(path)
        if above == path:
            return
        path = above


def _here(folder: str) -> Marked | None:
    """Whether `folder` itself is marked. `lstat`, so that a link that leads nowhere marks."""
    try:
        os.lstat(os.path.join(folder, MARK))
    except (OSError, ValueError) as error:
        if _is_not_there(error):
            return None
        if error.errno == errno.ENAMETOOLONG and not os.path.lexists(folder):
            return None  # a sentence, which Linux and macOS call too long for a name
        return Marked(Path(folder), error.strerror or type(error).__name__)
    return Marked(Path(folder))


def stop_if_marked(paths: Iterable[str | os.PathLike[str]]) -> None:
    """Raises `Confidential` where one of `paths` is in a marked folder now. The two ways out to a
    provider ask this just before they send: the mark may have been made since the files were
    read."""
    for path in dict.fromkeys(map(os.fspath, paths)):
        found = marked(path)
        if found is not None:
            raise Confidential(found)


# ----------------------------------------------------------------- who reads what is printed


def _agent() -> str | None:
    """The variable by which this command knows that an agent tool started it."""
    no = ("", "0", "false")
    return next((name for name in AGENTS
                 if os.environ.get(name, "").strip().lower() not in no), None)  # fmt: skip


def read_by_a_model() -> bool:
    """Whether what this command prints goes to a model. `serve` and `mcp` say it of the commands
    they start (`streams.JOB`). Where nobody said, an agent tool's own variables do."""
    said = streams.job()
    return said == streams.FOR_A_MODEL if said else _agent() is not None


def reads_for_a_model(args: argparse.Namespace) -> bool:
    """Whether this command runs under the watch. `review --run` and `journal --propose` send what
    they read, whoever starts them. `confidential start` copies the paper in and prints none of
    it."""
    if args.command in READS_NONE or _starts(args):
        return False
    sends = {"review": "run", "journal": "propose"}.get(args.command)
    return read_by_a_model() or bool(sends and getattr(args, sends, False))


def _starts(args: argparse.Namespace) -> bool:
    return args.command == "confidential" and getattr(args, "verb", None) == "start"


# ------------------------------------------------------------------- 1. the command line


def refused(args: argparse.Namespace) -> str | None:
    """Why this command does not start: the folder it works in, or a path it is given, is in a
    marked folder. None where it goes on."""
    if args.command in READS_NONE or _starts(args) or _of_a_failure(args):
        return None
    for_a_model_, theirs = reads_for_a_model(args), args.command in READS_THEIRS
    if theirs and not for_a_model_:
        return None
    found = concerns(args)
    if found is None or (found.why and not for_a_model_):
        return None
    if for_a_model_ and read_by_a_model():
        agent = None if streams.job() else _agent()
        how = f" ({agent} is set, as an agent tool sets it)" if agent else ""
        return (f"{found}. Not run: what {args.command} prints goes to a model{how}. Nothing of "
                "the paper was read.")  # fmt: skip
    if args.command == "review":
        return (f"{found}. Not run: a journal sends a paper in confidence, and no review panel "
                "reads it, whatever model is named")  # fmt: skip
    return (f"{found}. Not run: {args.command} is for a paper of your own. What reads this one, "
            "on this computer, is audit, compare and screen")  # fmt: skip


def _of_a_failure(args: argparse.Namespace) -> bool:
    """`report-issue` on a failure of ours, whose record has none of a marked folder's text
    (`diagnostics.crashes`). With `--about` it reads a file."""
    return args.command == "report-issue" and not getattr(args, "about", None)


def concerns(args: argparse.Namespace) -> Marked | None:
    """The marked folder a command works in or is given a path of. Every text it is given is
    looked at as a path would be, so that no argument has to be known for one: `paper.md:12` and
    a plain word lead to the folders they would be in, and to no other. One on another computer
    than the folder it works in is passed over: to look is to sign in there
    (`other_computers.py`), and the command may never do it. If it opens the file for a model, the
    watch looks first."""
    given, looked = vars(args), {}
    works_in = next((given[name] for name in ("path", "root") if given.get(name)), os.getcwd())
    root = PurePath(os.path.abspath(works_in))
    beside = (text for text in _texts(given)
              if not other_computer(text, root) and _leads_away(text))  # fmt: skip
    unsure = None
    for path in dict.fromkeys([os.fspath(works_in), *beside]):
        found = marked(path, looked=looked)
        if found is not None and not found.why:
            return found
        unsure = unsure or found
    return unsure


def _leads_away(text: str) -> bool:
    """Whether a text can lead out of the folder the command is run from, or names a file there:
    a plain word, `analysis` or `STROBE`, does neither."""
    return any(sign in text for sign in ("/", "\\", ":")) or os.path.lexists(text)


def _texts(given: dict[str, Any]) -> Iterator[str]:
    for name, value in given.items():
        if name == "command":
            continue
        for one in value if isinstance(value, (list, tuple)) else [value]:
            if isinstance(one, (list, tuple)):
                yield from (str(each) for each in one if isinstance(each, (str, os.PathLike)))
            elif isinstance(one, (str, os.PathLike)) and os.fspath(one):
                yield os.fspath(one)


# ------------------------------------------------- 2. the watch on what a process opens

#: What Python says before it opens a file, lists a folder, or moves or links a file: the event,
#: and how many of its arguments are paths. `lxml` and other code in C says nothing, and the
#: engine has none that reads a file (tests/test_confidential.py holds the list).
_EVENTS = {"open": 1, "os.listdir": 1, "os.scandir": 1, "os.rename": 2, "os.link": 2,
           "os.symlink": 2, "os.truncate": 1}  # fmt: skip
_PROGRAM = "subprocess.Popen"

_lock = threading.Lock()
_running = 0
_thread = threading.local()
_hooked = False
#: The folders looked at since the watch began. The ways out look again for themselves.
_looked: dict[str, Marked | None] = {}


@contextlib.contextmanager
def for_a_model(*, this_thread: bool = False) -> Iterator[None]:
    """While it runs, no file of a marked folder is opened in this process, no marked folder is
    listed, and no program is given a path of one: `Confidential` is raised. On every thread,
    since a command reads on several, or with `this_thread` on this one alone, where `serve`
    answers a person on the others."""
    global _running, _hooked
    with _lock:
        if not _hooked:
            sys.addaudithook(_watch)  # it cannot be taken away again, and does nothing between
            _hooked = True
        _looked.clear()
        _running += not this_thread
    before = getattr(_thread, "watched", False)
    _thread.watched = before or this_thread
    try:
        yield
    finally:
        _thread.watched = before
        with _lock:
            _running -= not this_thread


def _watch(event: str, args: tuple[Any, ...]) -> None:
    if not _running and not getattr(_thread, "watched", False):
        return
    if event in _EVENTS:
        paths: Iterable[Any] = args[: _EVENTS[event]]
        if event in ("os.listdir", "os.scandir") and args[0] is None:
            paths = ["."]
    elif event == _PROGRAM:
        paths = _given_to_a_program(args[1], args[2])
    else:
        return
    for path in paths:
        if isinstance(path, (str, bytes, os.PathLike)):
            found = near(os.fsdecode(path), _looked)
            if found is not None:
                raise Confidential(found)


def _leads(what: os.stat_result) -> bool:
    """A link, or a junction or another point of Windows' that leads elsewhere."""
    reparse = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    return stat.S_ISLNK(what.st_mode) or bool(getattr(what, "st_file_attributes", 0) & reparse)


def _given_to_a_program(words: Any, folder: Any) -> list[str]:
    """The paths a program is started in and is given: each word of its line, and each part of a
    word that an option or a list of paths joins, from the folder it is started in."""
    where = os.path.abspath(os.fsdecode(folder)) if folder else os.getcwd()
    if isinstance(words, (str, bytes)):
        words = _split(os.fsdecode(words))
    texts = [os.fsdecode(word) for word in words if isinstance(word, (str, bytes, os.PathLike))]
    parts = dict.fromkeys(part for text in texts for part in _parts(text))
    return [where, *(os.path.join(where, part) for part in parts)]


def _parts(word: str) -> Iterator[str]:
    yield word
    yield from (word[2:],) if word[:1] == "-" and word[1:2] not in ("-", "") else ()
    for one in (word, *word.split("=")[1:]):
        yield from one.split(os.pathsep)
        yield one.lstrip("@")


def _split(line: str) -> list[str]:
    """The words of a program's line, as Windows itself takes it apart."""
    if os.name != "nt" or not line.strip():
        return [line]
    import ctypes

    apart = ctypes.windll.shell32.CommandLineToArgvW
    apart.restype = ctypes.POINTER(ctypes.c_wchar_p)
    apart.argtypes = [ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_int)]
    free = ctypes.windll.kernel32.LocalFree
    free.argtypes = [ctypes.c_void_p]
    many = ctypes.c_int()
    words = apart(line, ctypes.byref(many))
    if not words:
        return [line]
    try:
        return [words[at] or "" for at in range(many.value)]
    finally:
        free(words)
