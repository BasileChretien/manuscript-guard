"""Where a change the app's assistant proposes may go: the paper's text, and the answers of the
open round.

Nothing else, whether the guard knows the file or not. The guard says which files a tool writes
and which words are a person's; a list of what is left is as long as a paper's folder, with its
settings, its authors, its references and its code in it. So a proposal has two locks: this list,
and the guard, asked strictly (`guard.py`). A fault in one leaves the other.

The paper's text is the files an editor is given (`texts.py`), by the names it is given them
under, and in the paper's own folder. Three kinds of file an editor is given are left out: what an
agent is told (`AGENTS.md`), whatever folder it lies in; a file in the folder of the results, of the
literature or of the figures, where a paper keeps that one inside its text's; and, where the text is
kept in the project's own folder, so that each Markdown file of the project is one of it, all but
the main text and the supplement. The open round is the last one, as it is for `respond`; an
answer to a point is its `response`, its `changed` and its `rebutted`. All the rest of the
round's note stays as it is, but for blank lines: the reviewers' words, what was sent, and what
the authors wrote there for themselves are the same to the letter.
"""

from __future__ import annotations

import os
import re
import unicodedata
from pathlib import Path
from typing import Any

import yaml
from pygls.exceptions import JsonRpcInvalidParams

from manuscript_guard import covering_letter, guard
from manuscript_guard.contracts._schema import (
    read_text,
    structured,
    validate,
)
from manuscript_guard.contracts.dictionary import given_twice
from manuscript_guard.guard import REFUSED, Answer
from manuscript_guard.hooks_base import ROUND_NOTE
from manuscript_guard.serve import texts
from manuscript_guard.text.reader import ENTRY

#: What the authors say of a reviewer's point, in a round's note.
ANSWERS = ("response", "changed", "rebutted")
#: The files an agent is told what to do in, by the name each agent looks for, with what may be put
#: after it: `AGENTS.override.md`, `CLAUDE.local.md`.
_TELLS_AN_AGENT = re.compile(
    r"(agents|claude|gemini|qwen|crush|warp|skill|copilot-instructions)(\.\w+)?\.md", re.IGNORECASE
)
ONLY = (
    "A proposal may change the paper's text and the answers of the open round, and nothing else."
)


def asked(folder: Path, file: str, text: str) -> Answer:
    """Whether it may be proposed that `file` hold `text`, in the paper `folder` is in. The file is
    named as `text/files` names one of the text, or `revision/round-<n>.yaml`. Asked again when
    the proposal is accepted, since the paper may have changed; anything but a yes is a no."""
    return guard.or_no(lambda: _asked(folder, file, text), folder)


def _asked(folder: Path, file: str, text: str) -> Answer:
    guard.placed(folder)
    guard.writable(text)
    if ROUND_NOTE.match(file):
        root, path, why = _open_round(folder, file, text)
    else:
        root, path, why = _text(folder, file)
    if why is None and not texts._inside(path, root):
        why = "this file is outside the paper's folder"
    if why is not None:
        return Answer(REFUSED, f"{why}. {ONLY}")
    return guard.asked(guard.writing(path, text), strict=True)


def _text(folder: Path, file: str) -> tuple[Path, Path, str | None]:
    """The paper's folder and the file, one of its text's, or why it is none."""
    try:
        root, path = texts._own(texts.Asked(folder, file))
    except JsonRpcInvalidParams as error:
        # What stopped the list, a file or the system, is worded by `guard.or_no`.
        if isinstance(error.__context__, Exception):
            raise error.__context__ from None
        return folder, folder, error.message
    return root, _as_listed(root, path), _no_prose(root, path, file)


def _no_prose(root: Path, path: Path, file: str) -> str | None:
    """Why a file an editor is given as one of the text is not one a model may change."""
    from manuscript_guard.contracts import load_paths
    from manuscript_guard.contracts.project import DEFAULT_PATHS
    from manuscript_guard.gates.numbers import is_supplementary

    if texts._inside(path, root / covering_letter.FOLDER):
        return f"{file} is the covering letter, which only a person writes"
    if _TELLS_AN_AGENT.fullmatch(path.name):
        return f"{file} is what an agent is told"
    project, _said = load_paths(root)
    text = project.path("manuscript")
    of_another = [which for which in DEFAULT_PATHS if which != "manuscript"
                  and texts._inside(path, project.path(which))
                  and not texts._inside(text, project.path(which))]  # fmt: skip
    if of_another:
        return f"{file} is in the folder of the {of_another[0]}"
    if texts._inside(root, text) and not (
        path in [text / name for name in ENTRY.values()] or is_supplementary(text, path)
    ):
        return (f"the text is kept in the project's own folder, and nothing says that {file} is "
                "one of its files")  # fmt: skip
    return None


def _as_listed(root: Path, path: Path) -> Path:
    """`path` with each part as its folder lists it. The settings may spell the text's folder in
    another case than the disk, or with its accents composed another way, and macOS opens it and
    says neither; the guard reads a file by the name that is listed."""
    if not path.is_relative_to(root):
        return path
    here = root
    for part in path.relative_to(root).parts:
        names = os.listdir(here)
        same = [name for name in names if _folded(name) == _folded(part)]
        here /= part if part in names or len(same) != 1 else same[0]
    return here


def _folded(name: str) -> str:
    return unicodedata.normalize("NFC", unicodedata.normalize("NFC", name).casefold())


def _open_round(folder: Path, file: str, text: str) -> tuple[Path, Path, str | None]:
    """The paper's folder and the note of its open round, or why `file` is not that note, or not
    to hold `text`."""
    from manuscript_guard.contracts import find_root, load_paths
    from manuscript_guard.gates.revision import rounds

    root = find_root(folder)
    notes = rounds(load_paths(root)[0])
    of_the_last = [path for number, path in notes if number == notes[-1][0]]
    names = [path.relative_to(root).as_posix() for path in of_the_last]
    if len(names) != 1:
        why = f"{' and '.join(names)} are one round's" if names else "no round is open"
        return root, root, f"{file} is not the note of the open round: {why}"
    if file != names[0]:
        return root, root, f"{file} is not the note of the open round, {names[0]}"
    [path] = of_the_last
    if Path(os.path.realpath(path)) != Path(os.path.realpath(root), file):
        return root, path, f"{file} is a link to a file elsewhere"
    return root, path, _more_than_answers(path, file, text)


def _more_than_answers(path: Path, file: str, text: str) -> str | None:
    """Why the round's note may not hold `text`, or None where only its answers are other ones."""
    was, text = read_text(path).removeprefix("\ufeff"), text.removeprefix("\ufeff")
    held = structured(path, was)
    if not validate(held, "revision", path).ok:
        return f"{file} is not yet a round's note as `check` reads one"
    now = structured(path, text)
    refused = validate(now, "revision", path).findings
    if refused:
        return f"{file} would no longer be a round's note: {refused[0].message}"
    twice = given_twice(yaml.compose(text, Loader=yaml.SafeLoader))
    if twice:
        return f"in {file}, {twice[0][0]}"
    # Read as a document too: an answer that another part of the note repeats (`*name`) would
    # change that part, and not a character there.
    if _besides(was) == _besides(text) and _unanswered(held) == _unanswered(now):
        return None
    return f"in {file}, this changes more than the answers to the reviewers' points"


def _unanswered(note: dict[str, Any]) -> dict[str, Any]:
    """A round's note with the answer to each point taken out."""
    return {**note, "reviewers": [
        {**reviewer, "points": [{key: value for key, value in point.items() if key not in ANSWERS}
                                for point in reviewer["points"]]}
        for reviewer in note["reviewers"]
    ]}  # fmt: skip


def _besides(text: str) -> list[str]:
    """The lines of a round's note besides its answers, with the comments beside those."""
    note = yaml.compose(text, Loader=yaml.SafeLoader)
    spans = {
        (key.start_mark.index, _end(value))
        for point in _items(_items([note], "reviewers"), "points")
        for key, value in point.value if key.value in ANSWERS
    }  # fmt: skip
    for start, end in sorted(spans, reverse=True):
        text = f"{text[:start]}\n{text[end:]}"
    return [line.rstrip() for line in text.split("\n") if line.strip()]


def _items(nodes: list[Any], key: str) -> list[Any]:
    """Each item of the list under `key`, of each of the mappings `nodes`."""
    return [item for node in nodes for name, items in node.value if name.value == key
            for item in items.value]  # fmt: skip


def _end(node: Any) -> int:
    """Where a value ends in its text. A list or a mapping written over several lines is said to
    end where the next thing begins, past the comments between: it ends with its last value."""
    if isinstance(node, yaml.ScalarNode) or node.flow_style or not node.value:
        return node.end_mark.index
    last = node.value[-1]
    return _end(last[1] if isinstance(last, tuple) else last)
