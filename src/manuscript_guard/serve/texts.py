"""The paper's text for a front end with an editor: its files, what one says, what a change to it
would do, and a save.

`text/files` lists the files of the text, `text/read` gives one with the digest of its bytes,
`text/reworded` says what a text that is in no file yet did besides the wording, and `text/save`
writes one, both against the digest it was read with. The engine reads and writes, and
the front end holds no path of its own: a file is named as `text/files` names it, and a name
that is not among those is refused before anything of it is looked at. So is a file a link takes
out of the text's folder, and one a script of the analysis is seen to write, which its next run
would write over. One that a script names in any other way is listed with that script
(`script_files`).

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

import hashlib
import json
import os
import re
import stat
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from difflib import SequenceMatcher
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pygls.exceptions import JsonRpcInvalidParams

from manuscript_guard.contracts._schema import ContractError, decoded
from manuscript_guard.serve import jobs
from manuscript_guard.serve.threads import in_thread
from manuscript_guard.text.reader import ENTRY, GLOBS, LATEX, MARKDOWN, Reader, latex_entry
from manuscript_guard.text_files import (
    TextChangedError,
    TextFiles,
    TextNotWrittenError,
    held_bytes,
)

if TYPE_CHECKING:
    from manuscript_guard.contracts import Project

FILES = "text/files"
READ = "text/read"
REWORDED = "text/reworded"
SAVE = "text/save"
#: What each request gives besides the folder. All of it is text.
GIVEN = {FILES: (), READ: ("file",), REWORDED: ("file", "text", "digest"),
         SAVE: ("file", "text", "digest")}  # fmt: skip
#: The error of a save, or of a comparison, where the file is no longer the one that was read.
CHANGED = -32003
#: The error of a save the system refused: another program holds the file, or it is read-only.
NOT_SAVED = -32004
#: What was to be done with a text, as a refusal says it was not.
SAVED, COMPARED = "saved", "compared"
#: The part of what is sent that the covering letter is, beside "main" and "supplement".
LETTER = "letter"
#: Why a file in the text's folder is not one to edit: a script writes it, or it is elsewhere.
ANALYSIS, LINK = "analysis", "link"

#: The endings of what is read of a text: its files, and the packages and classes beside them.
_TEXT = {MARKDOWN: (".md",), LATEX: (".tex", ".sty", ".cls")}
_BREAK = re.compile(r"(\r\n|\r|\n)")
_MARK = "\ufeff"
#: Past this many pairs of lines, a line said many times is matched only beside another. So is
#: each one said so often that looking at its every place could take more than `_SAME` looks.
_PAIRS, _SAME = 4_000_000, 1_000_000

#: How much is looked through for the text, since nothing can stop a look that has begun: the
#: files and folders in the text's folder, and in `analysis/` and `figures/`; the files of the
#: text, and what they hold together, in bytes.
MOST, MOST_TEXTS, LARGEST = 300_000, 1_000, 50_000_000
#: What the scripts hold together, the largest left where it is more, and that times the files
#: whose names are looked for in them, about ten seconds. A short script takes as long as one of
#: `_SHORT` bytes.
SCRIPTS, LOOKS, _SHORT = 100_000_000, 4_000_000_000, 5_000
#: The most scripts left unread that an answer names.
_NAMED = 10
#: And `paper.yaml`, which its parser can take the square of its length to read.
LARGEST_SETTINGS = 200_000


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
class _Own:
    """A file of the text to edit, and the script that names it, which may write it."""

    path: Path
    format: str
    named_by: str | None
    #: Set for the covering letter alone, which is in no folder of the paper's text.
    part: str | None = None


@dataclass(frozen=True)
class _Text:
    """The files of a paper's text: those to edit, by the name each is given, and why each of
    the others is not one."""

    root: Path
    readers: tuple[Reader, ...]
    own: dict[str, _Own]
    left_out: dict[str, dict[str, Any]]
    #: The scripts that were left unread, so that nothing is known of what they write, the
    #: smallest first.
    unread: tuple[str, ...]
    #: The file of the covering letter to the journal, whether or not it is there.
    letter: str | None = None

    def is_gone(self, name: str) -> bool:
        """Whether `name` could be a file of the text, and none is there: it is written as one
        is listed, in the text's folder or one below it, wherever a link leads."""
        if name == self.letter:
            return not (self.root / name).exists()
        folder = self.readers[0].manuscript_dir
        inside = name.removeprefix(_name(folder, self.root) + "/")
        parts = inside.split("/")
        ends = tuple(GLOBS[reader.format].removeprefix("*") for reader in self.readers)
        if inside == name or not name.endswith(ends):
            return False
        if any(not part or part[0] in "._" or set(part) & set('\\:') for part in parts):
            return False
        path = folder.joinpath(*parts)
        return _inside(path.parent, folder) and not path.exists()


def _name(path: Path, root: Path) -> str:
    """How a file is named: by its path from the project's folder, or its whole path where
    `paper.yaml` keeps the text elsewhere."""
    return (path.relative_to(root) if path.is_relative_to(root) else path).as_posix()


def _inside(path: Path, folder: Path) -> bool:
    """Whether `path` is in `folder`, or is it, once every link is followed."""
    return Path(os.path.realpath(path)).is_relative_to(os.path.realpath(folder))


def _is_own(path: Path, folder: Path, root: Path) -> bool:
    """Whether a file listed in the text's `folder` is there, and not one that a link in the
    project takes out of the project: the text's folder may be one above it, and hold both."""
    real, kept = Path(os.path.realpath(path)), Path(os.path.realpath(folder))
    named = kept / path.relative_to(folder)
    left = named.is_relative_to(root) and not real.is_relative_to(root)
    return real.is_relative_to(kept) and not left


def _measured(readers: tuple[Reader, ...], root: Path) -> None:
    """`ContractError` where the text's folder holds more than is looked through. It is walked
    here as the `readers` walk it, and what none of them reads is no text: a LaTeX paper may lie
    beside a library that has a README for each of a thousand packages."""
    folder, read = readers[0].manuscript_dir, {end for one in readers for end in _TEXT[one.format]}
    size = texts = 0
    for seen, path in enumerate(folder.rglob("*"), 1):
        end = path.suffix.lower()
        if end in read and not any(part[0] in "._" for part in path.relative_to(folder).parts):
            size += _size(path, root)
            texts += end in (".md", ".tex")
        for much, most, of in (
            (seen, MOST, "files and folders"),
            (texts, MOST_TEXTS, "files of text"),
            (size, LARGEST, "bytes of text"),
        ):
            if much > most:
                raise ContractError(
                    f"the folder of the paper's text, {_name(folder, root)}, holds more than "
                    f"{most:,} {of}, which is too much to look through; keep the text in a folder "
                    "of its own, and give it as `manuscript` under `paths` in paper.yaml"
                )


def _size(path: Path, root: Path) -> int:
    """How many bytes the file at `path` holds; 0 for a folder, or what cannot be read, and
    `ContractError` for what has no end: a device, a pipe, or a file the system makes up as it is
    read, which says that it is empty and is not."""
    try:
        found = path.stat()
        if stat.S_ISDIR(found.st_mode):
            return 0
        if stat.S_ISREG(found.st_mode):
            if found.st_size:
                return found.st_size
            with path.open("rb", buffering=0) as opened:
                if not opened.read(4096):
                    return 0
    except OSError:
        return 0
    raise ContractError(f"{_name(path, root)} is no file: it leads to a device or a pipe")


def _scripts(project: Project, texts: int) -> tuple[dict[str, str], list[str]]:
    """The scripts of the analysis, the smallest first, as far as they are looked through for the
    names of so many `texts`, and the names of those that are left."""
    from manuscript_guard.gates.software import script_files, scripts

    sized = sorted((_size(path, project.root), path) for path in script_files(project, MOST))
    read, held, looks = 0, 0, 0
    for size, _path in sized:
        held += size
        looks += (size + _SHORT) * texts
        if held > SCRIPTS or looks > LOOKS:
            break
        read += 1
    paths = [path for _size, path in sized]
    left = [path.relative_to(project.root).as_posix() for path in paths[read:]]
    return scripts(project, paths[:read]), left


def _readers(folder: Path, root: Path) -> tuple[Reader, ...]:
    """The reader of the text in `folder`, as the gates take it. Where no main file says which
    it is, both: a LaTeX main file that is gone, or was saved while its `\\documentclass` was
    being typed, would else leave a person no file they may save, that one included. So it is where
    that file is too large to be read for it, which `_measured` then refuses."""
    if (folder / ENTRY[MARKDOWN]).is_file():
        return (Reader(folder, MARKDOWN),)
    if _size(folder / ENTRY[LATEX], root) <= LARGEST and latex_entry(folder):
        return (Reader(folder, LATEX),)
    return Reader(folder, MARKDOWN), Reader(folder, LATEX)


def _text_of(folder: Path) -> _Text:
    from manuscript_guard.contracts import find_root, load_paths
    from manuscript_guard.contracts.project import PAPER_FILE
    from manuscript_guard.serve.script_files import scripts_of

    try:
        root = find_root(folder)
        if _size(root / PAPER_FILE, root) > LARGEST_SETTINGS:
            raise ContractError(f"{PAPER_FILE} holds more than {LARGEST_SETTINGS:,} bytes")
        project, said = load_paths(root)
        if said:
            raise JsonRpcInvalidParams(said)
        readers = _readers(project.path("manuscript"), root)
        _measured(readers, root)
        paths = [(path, reader) for reader in readers for path in reader.files() if path.is_file()]
        names = [_name(path, project.root) for path, _reader in paths]
        code, left = _scripts(project, len(names))
        found, unread = scripts_of(code, names)
    except (ContractError, OSError) as error:
        raise JsonRpcInvalidParams(str(error)) from None
    own: dict[str, _Own] = {}
    left_out: dict[str, dict[str, Any]] = {}
    for path, reader in paths:
        name = _name(path, project.root)
        script, writes = found.get(name, (None, False))
        if not _is_own(path, reader.manuscript_dir, root):
            left_out[name] = {"file": name, "why": LINK, "script": None}
        elif writes and path.name not in ENTRY.values():
            left_out[name] = {"file": name, "why": ANALYSIS, "script": script}
        else:  # the main file is the author's, whatever a script does to it
            own[name] = _Own(path, reader.format, script)
    letter = _letter(project, own)
    return _Text(project.root, readers, own, left_out, (*unread, *left), letter)


def _letter(project: Project, own: dict[str, _Own]) -> str | None:
    """The covering letter of the next submission put among the files to edit, where it is written,
    and its name, whether or not it is; None where no journal is chosen."""
    from manuscript_guard import covering_letter

    letter = covering_letter.of(project)
    if letter is None:
        return None
    name = letter.file(project)
    if letter.path.is_file() and _inside(letter.path, project.root) and name not in own:
        if _size(letter.path, project.root) > LARGEST:
            raise ContractError(f"{name} holds more than {LARGEST:,} bytes")
        own[name] = _Own(letter.path, MARKDOWN, None, LETTER)
    return name


def files(asked: Asked) -> dict[str, Any]:
    """The files of the text in the order they are printed, the main text first, and the covering
    letter last, where there is one; and those in the text's folder that are not to be edited, each
    with why. A digest is null where the file cannot be read. And how many scripts were left unread
    for the limits, with the largest by name."""
    from manuscript_guard.gates.numbers import is_supplementary

    assert asked.folder is not None
    text = _text_of(asked.folder)
    listed = []
    for part, supplementary in (("main", False), ("supplement", True)):
        for reader in text.readers:
            paths = [one.path for one in text.own.values()
                     if one.format == reader.format and one.part is None
                     and is_supplementary(reader.manuscript_dir, one.path) == supplementary]
            for path in reader.printed_order(paths, supplementary=supplementary):
                name = _name(path, text.root)
                named_by = text.own[name].named_by
                listed.append({"file": name, "part": part, "format": reader.format,
                               "digest": _digest_at(path), "named_by": named_by})  # fmt: skip
    listed += [{"file": name, "part": one.part, "format": one.format,
                "digest": _digest_at(one.path), "named_by": None}
               for name, one in text.own.items() if one.part is not None]  # fmt: skip
    unread = {"scripts": len(text.unread), "largest": list(text.unread[: -_NAMED - 1 : -1])}
    return {"files": listed, "left_out": list(text.left_out.values()), "unread": unread}


def _own(asked: Asked, *, then: str = "") -> tuple[Path, Path]:
    """The project's folder, and the file the request names, one of the text's own. Of one that
    was, and is to be `then` saved or compared, it is said that it is gone."""
    assert asked.folder is not None
    text = _text_of(asked.folder)
    if asked.file in text.own:
        return text.root, text.own[asked.file].path
    if then and text.is_gone(asked.file):
        raise _changed(asked.file, None, then)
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
        return _digest(held_bytes(path))
    except OSError:
        return None


def read(asked: Asked) -> dict[str, Any]:
    """What a file of the text says, as an editor holds it, and the digest of its bytes."""
    _root, path = _own(asked)
    data, text = _says(asked, path)
    return {"file": asked.file, "text": text, "digest": _digest(data)}


def _says(asked: Asked, path: Path) -> tuple[bytes, str]:
    """The bytes of a file of the text, and what they say as an editor holds it."""
    try:
        data = held_bytes(path)
        text = decoded(path, data)
    except OSError as error:
        said = error.strerror or str(error)
        raise JsonRpcInvalidParams(f"{asked.file} cannot be read: {said}") from None
    except ContractError as error:
        raise JsonRpcInvalidParams(str(error)) from None
    return data, _as_held(text)


def _as_held(text: str) -> str:
    return _BREAK.sub("\n", text.removeprefix(_MARK))


# ----------------------------------------------------------------------------- comparing


def reworded(asked: Asked) -> dict[str, Any]:
    """What the text given, which is in no file yet, did to the file it is of besides the
    wording: what `manuscript-guard reworded FILE --before COPY --json` says once it is saved,
    `COPY` being the file as it was read. Held to the digest it was read with: a file changed
    since would lay somebody else's change to it."""
    from manuscript_guard.reworded import NotRead, of_a_text

    _root, path = _own(asked, then=COMPARED)
    was = _held(asked, path, COMPARED)
    if was is None or _digest(was) != asked.digest:
        raise _changed(asked.file, was, COMPARED)
    try:
        report = of_a_text(path, _as_held(decoded(path, was)), _as_held(asked.text))
    except (NotRead, ContractError) as error:
        raise JsonRpcInvalidParams(str(error)) from None
    return {"file": asked.file, "report": json.loads(report.to_json())}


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
    if popular:
        many = _SAME // len(old)
        for line in [line for line, places in matched.b2j.items() if len(places) > many]:
            del matched.b2j[line]
    for _tag, first, last, to, end in matched.get_opcodes():
        for step in range(min(last - first, end - to)):
            kept[start + to + step] = ends[start + first + step]
    return kept


def save(asked: Asked) -> dict[str, Any]:
    """Write a file of the text, where it is still the one with the digest given."""
    return _saved(asked, *_own(asked, then=SAVED))


def _saved(asked: Asked, root: Path, path: Path) -> dict[str, Any]:
    was = _held(asked, path, SAVED)
    if was is None or _digest(was) != asked.digest:
        raise _changed(asked.file, was, SAVED)
    found = TextFiles({path: was}, root)
    try:
        new = as_saved(was, asked.text)
        if new != was:
            found.write({path: new})
    except UnicodeDecodeError:
        raise JsonRpcInvalidParams(f"{asked.file} is not UTF-8 text") from None
    except TextChangedError:
        raise _changed(asked.file, _held(asked, path, SAVED), SAVED) from None
    except TextNotWrittenError as error:
        raise jobs.Refused(str(error), NOT_SAVED, {"file": asked.file}) from None
    return {"file": asked.file, "digest": _digest(new)}


def _held(asked: Asked, path: Path, then: str) -> bytes | None:
    """What the file to be saved or compared holds, or None where it is gone. One that is there
    and cannot be read is refused as one that cannot be written: another program has it."""
    try:
        return held_bytes(path)
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError as error:
        said = error.strerror or str(error)
        raise jobs.Refused(f"{asked.file} cannot be read ({said}), so nothing was {then}. Where "
                           "another program holds it, close it there and try again.", NOT_SAVED,
                           {"file": asked.file}) from None  # fmt: skip


def _changed(file: str, now: bytes | None, then: str) -> jobs.Refused:
    said, digest = ("is gone", None) if now is None else ("changed", _digest(now))
    return jobs.Refused(f"{file} {said} since it was read, so nothing was {then}", CHANGED,
                        {"file": file, "digest": digest})  # fmt: skip


# ------------------------------------------------------------------- away from the loop


async def placed(asked: Asked) -> tuple[Asked, Path]:
    """`asked` with its folder found, and the folder of the paper it is in."""
    where = await jobs.found(asked.folder)
    return replace(asked, folder=where.folder), where.paper


async def away(work: Callable[[Any], dict[str, Any]], asked: Any) -> dict[str, Any]:
    """`work` done in a thread, so that a slow disk holds up no other request. A cancel ends the
    wait for a file that is read, or is still looked for. One that is being written is written to
    its end, and answered so: this waits for it through a cancel, and so does `serve`, which
    cancels each request and waits for it before it ends."""
    if work is not save:
        return await in_thread(partial(work, asked))
    where = await in_thread(partial(_own, asked, then=SAVED))
    return await in_thread(partial(_saved, asked, *where), to_its_end=True)


