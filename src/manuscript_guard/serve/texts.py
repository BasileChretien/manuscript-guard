"""The paper's text for a front end with an editor: its files, what one says, and a save.

`text/files` lists the files of the text, `text/read` gives one with the digest of its bytes,
and `text/save` writes one against the digest it was read with. The engine reads and writes, and
the front end holds no path of its own: a file is named as `text/files` names it, and a name
that is not among those is refused before anything of it is looked at. So is a file a link takes
out of the text's folder, and one a script of the analysis writes, which the next run would
write over.

**What is typed is what is written.** The front end is given the text with `\\n` at the end of
each line and no byte-order mark, as an editor holds it, and gives it back so. `as_saved` puts
back what the file had: its mark, and the ending of each line that is still there. A text given
back as it was is the file, byte for byte, and nothing is written.

**A save is held to what was read.** Where the file is no longer the one with that digest, it is
answered with `CHANGED` and the digest of what is there, and nothing is written. It is written
beside the file and put in its place (`text_files.TextFiles`). A save waits for a job that writes
the text in the same folder, an import for one, and is then held to the file as that job left
it; it waits for no other job (`server`).
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import os
import re
import threading
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from pygls.exceptions import JsonRpcInvalidParams

from manuscript_guard.contracts._schema import ContractError, decoded
from manuscript_guard.serve import jobs
from manuscript_guard.text.reader import ENTRY, GLOBS
from manuscript_guard.text_files import TextChangedError, TextFiles, TextNotWrittenError

FILES = "text/files"
READ = "text/read"
SAVE = "text/save"
#: What each request gives besides the folder. All of it is text.
GIVEN = {FILES: (), READ: ("file",), SAVE: ("file", "text", "digest")}
#: The error a save is answered with where the file is no longer the one that was read.
CHANGED = -32003
#: The error of a save the system refused: another program holds the file, or it is read-only.
NOT_SAVED = -32004
#: Why a file in the text's folder is not one to edit: a script writes it, or it is elsewhere.
ANALYSIS, LINK = "analysis", "link"

_BREAK = re.compile(r"(\r\n|\r|\n)")
_MARK = "\ufeff"
#: Past this many pairs of lines, a line said many times is matched only beside another.
_PAIRS = 4_000_000


@dataclass(frozen=True)
class Asked:
    """What a request asks for. The text is a person's, and no log's."""

    folder: Path | None
    file: str = ""
    text: str = field(default="", repr=False)
    digest: str = ""


def asked(params: Any, request: str) -> Asked:
    """What `request` asks for, or `JsonRpcInvalidParams` saying what is wrong with it."""
    params = {} if params is None else params
    if not isinstance(params, dict):
        raise JsonRpcInvalidParams(f"{request} takes an object: {{folder, {GIVEN[request]}}}")
    given = {name: params.get(name) for name in GIVEN[request]}
    for name, value in given.items():
        if not isinstance(value, str):
            raise JsonRpcInvalidParams(f"{request} takes `{name}`, as text")
    try:
        given.get("text", "").encode("utf-8")
    except UnicodeEncodeError:
        raise JsonRpcInvalidParams(f"{request}: `text` holds half of a character") from None
    return Asked(jobs.folder_of(params.get("folder")), **given)


# ---------------------------------------------------------------------------- the files


@dataclass(frozen=True)
class _Text:
    """The files of a paper's text: those to edit, by the name each is given, and why each of
    the others is not one."""

    root: Path
    reader: Any
    own: dict[str, Path]
    left_out: dict[str, dict[str, Any]]

    def is_gone(self, name: str) -> bool:
        """Whether `name` could be a file of the text, and none is there: it is written as one
        is listed, in the text's folder or one below it, wherever a link leads."""
        folder = self.reader.manuscript_dir
        inside = name.removeprefix(folder.relative_to(self.root).as_posix() + "/")
        parts = inside.split("/")
        if inside == name or not name.endswith(GLOBS[self.reader.format].removeprefix("*")):
            return False
        if any(not part or part[0] in "._" or set(part) & set('\\:') for part in parts):
            return False
        path = folder.joinpath(*parts)
        return _inside(path.parent, folder) and not path.exists()


def _inside(path: Path, folder: Path) -> bool:
    """Whether `path` is in `folder`, or is it, once every link is followed."""
    return Path(os.path.realpath(path)).is_relative_to(os.path.realpath(folder))


def _text_of(folder: Path) -> _Text:
    from manuscript_guard.contracts import load_paths
    from manuscript_guard.gates.software import scripts
    from manuscript_guard.text.reader import reader_for

    try:
        project, said = load_paths(folder)
        if said:
            raise JsonRpcInvalidParams(said)
        reader = reader_for(project)
        paths = [path for path in reader.files() if path.is_file()]
        code = scripts(project)
    except (ContractError, OSError) as error:
        raise JsonRpcInvalidParams(str(error)) from None
    own, left_out = {}, {}
    for path in paths:
        name = path.relative_to(project.root).as_posix()
        script = None if path.name in ENTRY.values() else _writer(code, path.name)
        if not _inside(path, reader.manuscript_dir):
            left_out[name] = {"file": name, "why": LINK, "script": None}
        elif script is not None:
            left_out[name] = {"file": name, "why": ANALYSIS, "script": script}
        else:
            own[name] = path
    return _Text(project.root, reader, own, left_out)


def _writer(code: dict[str, str], name: str) -> str | None:
    """The first script of `code` that names the file `name` other than to read it, or None. No
    script says which files it writes, so one that names a file of the text is taken to write
    it: what is typed there would be lost at its next run."""
    named = re.compile(rf"""(?<=["'/\\]){re.escape(name)}(?=\\?["'])""")
    for script, text in code.items():
        if name not in text:
            continue
        for line in text.splitlines():
            found = named.search(line)
            if found and not line.lstrip().startswith("#") and not _read_there(line, found):
                return script
    return None


def _read_there(line: str, found: re.Match[str]) -> bool:
    """Whether the file named at `found` is named to be read: `readLines("S1.md")`, or
    `Path("S1.md").read_text()`."""
    before = re.search(r"\b(?:read\w*|scan|source)\s*\([^()]*$", line[: found.start()])
    return bool(before or re.match(r"""\\?["']\s*\)\s*\.read_""", line[found.end() :]))


def files(asked: Asked) -> dict[str, Any]:
    """The files of the text in the order they are printed, the main text first, and those in
    its folder that are not to be edited, each with why. A digest is null where the file cannot
    be read."""
    from manuscript_guard.gates.numbers import is_supplementary

    assert asked.folder is not None
    text = _text_of(asked.folder)
    listed = []
    for part, supplementary in (("main", False), ("supplement", True)):
        paths = [path for path in text.own.values()
                 if is_supplementary(text.reader.manuscript_dir, path) == supplementary]
        paths = text.reader.printed_order(paths, supplementary=supplementary)
        listed += [{"file": path.relative_to(text.root).as_posix(), "part": part,
                    "format": text.reader.format, "digest": _digest_at(path)}
                   for path in paths]  # fmt: skip
    return {"files": listed, "left_out": list(text.left_out.values())}


def _own(asked: Asked, *, saved: bool = False) -> tuple[Path, Path]:
    """The project's folder, and the file the request names, one of the text's own. One that
    was, and is to be `saved`, is said to be gone."""
    assert asked.folder is not None
    text = _text_of(asked.folder)
    if asked.file in text.own:
        return text.root, text.own[asked.file]
    if saved and text.is_gone(asked.file):
        raise _changed(asked.file, None)
    why = text.left_out.get(asked.file)
    if why is None:
        said = "is not a file of the paper's text"
    elif why["why"] == LINK:
        said = "is a link out of the text's folder"
    else:
        said = f"is written by {why['script']}, whose next run would write over it"
    raise JsonRpcInvalidParams(f"{asked.file!r} {said}")


# ------------------------------------------------------------------------------ reading


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _digest_at(path: Path) -> str | None:
    try:
        return _digest(path.read_bytes())
    except OSError:
        return None


def read(asked: Asked) -> dict[str, Any]:
    """What a file of the text says, as an editor holds it, and the digest of its bytes."""
    _root, path = _own(asked)
    try:
        data = path.read_bytes()
        text = decoded(path, data)
    except OSError as error:
        said = error.strerror or str(error)
        raise JsonRpcInvalidParams(f"{asked.file} cannot be read: {said}") from None
    except ContractError as error:
        raise JsonRpcInvalidParams(str(error)) from None
    return {"file": asked.file, "text": _BREAK.sub("\n", text.removeprefix(_MARK)),
            "digest": _digest(data)}  # fmt: skip


# ------------------------------------------------------------------------------- saving


def as_saved(was: bytes, text: str) -> bytes:
    """`text` as the file that held `was` is to hold it: with its byte-order mark, and at the
    end of each line that is still there the ending it had. A line changed keeps the ending of
    the one it takes the place of, and a line added ends as the one before it does."""
    held = was.decode("utf-8")
    mark = _MARK if held.startswith(_MARK) else ""
    before = _BREAK.split(held.removeprefix(_MARK))
    lines, ends = before[::2], before[1::2]
    now = _BREAK.split(text)[::2]
    usual = Counter(ends).most_common(1)[0][0] if ends else "\n"
    if len(set(ends)) < 2:
        return (mark + usual.join(now)).encode("utf-8")
    kept = _ends_kept(lines, [*ends, ""], now)
    out, last = [mark], next((end for end in kept if end), usual)
    for line, end in zip(now[:-1], kept, strict=False):
        last = end or last
        out += (line, last)
    return "".join([*out, now[-1]]).encode("utf-8")


def _ends_kept(lines: list[str], ends: list[str], now: list[str]) -> list[str]:
    """For each line of `now`, the ending of the line of `lines` it is, or takes the place of;
    empty for one that is new, or was the file's last with no ending."""
    most = min(len(lines), len(now))
    start = next((at for at in range(most) if lines[at] != now[at]), most)
    most -= start
    tail = next((at for at in range(most) if lines[-1 - at] != now[-1 - at]), most)
    old, new = lines[start : len(lines) - tail], now[start : len(now) - tail]
    kept = [""] * len(now)
    kept[:start] = ends[:start]
    if tail:
        kept[-tail:] = ends[-tail:]
    popular = len(old) * len(new) > _PAIRS
    matched = SequenceMatcher(None, old, new, autojunk=popular)
    for _tag, first, last, to, end in matched.get_opcodes():
        for step in range(min(last - first, end - to)):
            kept[start + to + step] = ends[start + first + step]
    return kept


def save(asked: Asked) -> dict[str, Any]:
    """Write a file of the text, where it is still the one with the digest given."""
    root, path = _own(asked, saved=True)
    found = TextFiles.at([path], root)
    was = found.held[path]
    if was is None or _digest(was) != asked.digest:
        raise _changed(asked.file, None if was is None else _digest(was))
    try:
        new = as_saved(was, asked.text)
        if new != was:
            found.write({path: new})
    except UnicodeDecodeError:
        raise JsonRpcInvalidParams(f"{asked.file} is not UTF-8 text") from None
    except TextChangedError:
        raise _changed(asked.file, _digest_at(path)) from None
    except TextNotWrittenError as error:
        raise jobs.Refused(str(error), NOT_SAVED, {"file": asked.file}) from None
    return {"file": asked.file, "digest": _digest(new)}


def _changed(file: str, now: str | None) -> jobs.Refused:
    said = "is gone" if now is None else "changed"
    return jobs.Refused(f"{file} {said} since it was read, so nothing was saved", CHANGED,
                        {"file": file, "digest": now})  # fmt: skip


# ------------------------------------------------------------------- away from the loop


async def away(work: Callable[[Asked], dict[str, Any]], asked: Asked) -> dict[str, Any]:
    """`work` done in a thread, so that a slow disk holds up no other request. A cancel ends the
    wait for a file that is read. One that is being written is written to its end, and answered
    so, and `serve` does not end before it is."""
    loop = asyncio.get_running_loop()
    done: asyncio.Future[Any] = loop.create_future()
    writes = work is save

    def end(result: Any) -> None:
        if not done.done():
            done.set_result(result)

    def run() -> None:
        try:
            result: Any = work(asked)
        except Exception as error:  # said to the request, which would otherwise wait for ever
            result = error
        with contextlib.suppress(RuntimeError):  # `serve` has ended meanwhile
            loop.call_soon_threadsafe(end, result)

    threading.Thread(target=run, daemon=not writes).start()
    while True:
        try:
            result = await asyncio.shield(done)
            break
        except asyncio.CancelledError:
            if not writes:
                raise
    if isinstance(result, Exception):
        raise result
    return result
