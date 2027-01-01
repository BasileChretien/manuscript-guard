"""The guard: whether an agent may write a file, asked before it is written.

`asked` puts a write to each rule of `guard_rules.py` and `guard_journal.py` and gives one answer,
with why: allowed, refused, or put to the person, since it says what only they can. The hook on
an edit (`hooks_write.guard_write`) and what the engine writes for the app's assistant ask this
one function, so that neither knows a file the other does not.

They differ in what is done where it cannot be told. A hook lets the edit through: it stands in
a session that is not its own, over files that may be half set up, and one that stopped the
author's work would be taken out, with the rules that were working. The assistant has a person
waiting for one change, who loses nothing by a no. So with `strict` the answer is no unless each
rule was asked, of a text known whole, in a paper whose settings say where its folders are.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from manuscript_guard import guard_journal, guard_rules, hooks_base, hooks_confidential
from manuscript_guard.hooks_base import (
    _edited_paths,
    _or_nothing,
    _recorded,
    _relative_to_project,
)

ALLOWED, REFUSED, PERSON = "allowed", "refused", "person"

_CANNOT_TELL = "It cannot be told whether this may be written"
_Rule = Callable[[Path], "str | None"]


@dataclass(frozen=True)
class Answer:
    """What the guard says of a write, and why where it is not a plain yes. `PERSON` is a yes
    only once a person gave it, so that whoever cannot ask them takes it for a no."""

    says: str
    why: str = ""

    @property
    def allowed(self) -> bool:
        return self.says == ALLOWED


def writing(file: Path, text: str) -> dict[str, Any]:
    """The event of a tool that writes `file`, by its whole path, so that it holds `text`."""
    return {"tool_name": "Write", "tool_input": {"file_path": str(file), "content": text}}


def asked(event: dict, *, strict: bool = False) -> Answer:
    """Whether the write an event speaks of may be made. The event is one an agent tool sends its
    hook. With `strict` only the event of a file written whole (`writing`) can be a yes, and
    whatever cannot be told is a no; without, it is a yes."""
    if not strict:
        return _answer(event, _or_nothing)
    file, _text = _written(event)
    near = Path(file).parent if file else None
    return or_no(lambda: _answer(_known(event), _told), near)


def or_no(ask: Callable[[], Answer], near: Path | None) -> Answer:
    """What `ask` answers of the paper `near` is in, and a no that says why where it cannot: what a
    file of the paper says stopped it, or it failed."""
    from manuscript_guard.contracts import ContractError

    try:
        answer = ask()
    except ContractError as error:
        answer = Answer(REFUSED, f"{_CANNOT_TELL}: {_unquoted(str(error))}")
    except OSError as error:
        answer = Answer(REFUSED, f"{_CANNOT_TELL}: {error.strerror or type(error).__name__}")
    except Exception as error:  # noqa: BLE001 - a fault of a rule is no yes
        _recorded(error, "guard-write")
        failed = f"the rules that say so failed ({type(error).__name__})"
        answer = Answer(REFUSED, f"{_CANNOT_TELL}: {failed}")
    if near is None or not near.is_absolute():
        return answer
    return replace(answer, why=_from_the_paper(answer.why, near))


def _unquoted(said: str) -> str:
    """What a reader says of a file it cannot parse, down to the file and the line. The rest quotes
    the file, by the line or by a word: a folder of the person's, or what a reviewer wrote."""
    file, stopped, words = said.partition(": cannot parse: ")
    lines = re.findall(r'in "<unicode string>", line (\d+),', words)
    return file + stopped[:-2] + (f" at line {lines[-1]}" if lines else "")


def writable(text: str) -> None:
    """Whether a file can hold `text`: a `ContractError` where a part of it is no character."""
    from manuscript_guard.contracts import ContractError

    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        raise ContractError("what it writes holds half of a character") from None


def placed(near: Path) -> None:
    """Whether the settings of the paper `near` is in say where its folders are: a `ContractError`
    where they do not, with the setting and not with the folder it names."""
    from manuscript_guard.contracts import ContractError, load_paths

    _project, said = load_paths(near)
    if said:
        setting = re.search(r"`paths(\.\w+)?`", said)
        raise ContractError(f"{setting[0] if setting else 'a setting'} in paper.yaml names no "
                            "folder that can be used")  # fmt: skip


def _from_the_paper(said: str, near: Path) -> str:
    """A sentence with each file of the paper named from its folder. A whole path names the person
    at this computer, and a model that is told no is told why, wherever it runs."""
    root = hooks_base._project_root({"cwd": str(near)})
    # As the file was asked about, which a link or a short name can make another path.
    folders = [root, *(up for up in (near, *near.parents) if up.resolve() == root)] \
        if root else [near]  # fmt: skip
    for folder in folders:
        for spelled in (str(folder), folder.as_posix()):
            for ends in (os.sep, "/"):
                said = said.replace(spelled.rstrip("\\/") + ends, "")
            said = said.replace(spelled, "the paper's folder")
    return said


def _answer(event: dict, look: Callable[[_Rule, Path], str | None]) -> Answer:
    """What the rules say of an event, each asked of each file through `look`.

    A patch is applied whole, so one generated file in it refuses all of it, and the reason
    names each generated file and none of the others.
    """
    # A patch may write many files of one project, and where that project keeps `results/`
    # is asked of it once.
    projects: dict[Path, dict[str, str]] = {}
    paths = _edited_paths(event)
    refuses: tuple[_Rule, ...] = (
        hooks_confidential.edited,
        lambda file: guard_rules._refusal(file, projects),
        lambda file: guard_rules._baseline(file, event),
        lambda file: guard_rules._records_the_assistant(file, event),
    )
    # Of each file, the first rule that refuses it.
    said = (next(filter(None, (look(one, path) for one in refuses)), None) for path in paths)
    refusals = [why for why in said if why]
    if refusals:
        return Answer(REFUSED, "\n".join(refusals))
    asks: tuple[_Rule, ...] = (
        lambda file: guard_rules._attests(file, event),
        lambda file: guard_rules._excepts(file, event),
        lambda file: guard_rules._judges(file, event),
        lambda file: guard_rules._decides(file, event),
        lambda file: guard_rules._answers(file, event),
        lambda file: guard_rules._drops(file, event),
        lambda file: guard_rules._an_approval(file),
        lambda file: guard_rules._reserves(file, event),
        lambda file: guard_rules._declares(file, event),
        lambda file: guard_journal.confirms(file, event),
    )
    questions = [why for one in asks for path in paths if (why := look(one, path))]
    return Answer(PERSON, "\n".join(questions)) if questions else Answer(ALLOWED)


def _told(rule: _Rule, path: Path) -> str | None:
    """What a rule says of a file, and its failure where it fails: `_or_nothing` hides that."""
    return rule(path)


def _written(event: object) -> tuple[str | None, str | None]:
    """The file an event writes and all the text it would hold, each None where it is not said."""
    given = event.get("tool_input") if isinstance(event, dict) else None
    file, text = (given.get(name) if isinstance(given, dict) else None
                  for name in ("file_path", "content"))  # fmt: skip
    return file if isinstance(file, str) else None, text if isinstance(text, str) else None


def _known(event: dict) -> dict[str, Any]:
    """The event cut down to the file it writes and the text the file would hold, or a
    `ContractError` saying what of it cannot be told.

    A rule reads a file by its name in the paper, a text by its words, and where the folders are
    in `paper.yaml`, and says nothing where one of them fails it. Each is looked at here instead,
    once and before any rule. The file must be there, and under the name its folder lists: a link,
    another case or a dot at the end can make a name another file's, and a rule reads the name.
    """
    from manuscript_guard.contracts import ContractError
    from manuscript_guard.contracts._schema import read_text, structured

    file, text = _written(event)
    if file is None or text is None:
        raise ContractError("it does not say which file it writes and all that the file would hold")
    writable(text)
    path = Path(file)
    if not path.is_absolute():
        raise ContractError(f"{file} is not a whole path")
    if not path.is_file():
        raise ContractError(f"there is no file {file}")
    found = _relative_to_project(path)
    if found is None:
        raise ContractError(f"{path.name} is in no paper's folder")
    root, relative = found
    here = root
    for part in relative.split("/"):  # macOS leaves a name in the case it was asked in
        if part not in os.listdir(here):
            raise ContractError(f"{relative} is not the name the file is listed under")
        here /= part
    placed(root)
    was = read_text(path)
    if path.suffix.lower() in (".yaml", ".yml"):
        structured(path, was)
        structured(path, text)
    return writing(root / relative, text)
