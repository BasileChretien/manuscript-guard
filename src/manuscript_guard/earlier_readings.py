"""A figure read again: the new reading takes the record's name, and the one that was there is kept.

`<name>.review.yaml` is the reading `check` goes by, the newest. The one before it is kept beside
it as `<name>.earlier-1.review.yaml`, with the author's reply to it, `<name>.earlier-1.reply.yaml`,
which answers its findings and none of the new one's; the next as `earlier-2`, and so on. Nothing
of an earlier reading is changed, and its name still ends as a review record's does: it stays out
of what a deposit holds, and a model that made it still counts among the AI use.

Two records are no reading and are not put aside: a form `review --record-figure` wrote that nobody
finished, and one that cannot be read. Each is somebody's to finish, mend or delete.
"""

from __future__ import annotations

import contextlib
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from manuscript_guard.contracts._schema import ContractError, read_structured, validate
from manuscript_guard.finished_reading import NotFiledError
from manuscript_guard.gates.figure_review import (
    REQUIRED_CHECKS,
    REVIEW_SUFFIX,
    REVIEWABLE,
    reply_path,
    review_path,
)
from manuscript_guard.said import say
from manuscript_guard.text_files import TextChangedError, TextFiles, TextNotWrittenError

_EARLIER = re.compile(r"\.earlier-([1-9]\d*)", re.ASCII)


def earlier(figure: Path) -> list[Path]:
    """`figure` under the name each of its earlier readings goes by, `forest.earlier-1.svg`, the
    newest first: `review_path` and `reply_path` of it are that reading and the reply to it. No
    picture is kept, and there is none at these paths. A copy whose filing did not go through is of
    the reading the figure still has, and is none of these."""
    kept = [_named(figure, number) for number in sorted(_numbers(figure), reverse=True)]
    if kept:
        now, copy = review_path(figure), review_path(kept[0])
        held = TextFiles.at([now, copy], figure.parent).held
        if held[now] is not None and held[now] == held[copy]:
            return kept[1:]
    return kept


def is_earlier(review: Path) -> bool:
    """Whether the record at `review` has the name an earlier reading is kept under, and is not the
    review of a picture that has such a name itself."""
    stem = os.path.normcase(review.name[: -len(REVIEW_SUFFIX)])
    named = re.search(_EARLIER.pattern + r"\Z", stem, re.ASCII) is not None
    return named and not _is_a_figure(review.with_name(f"{stem}.svg"))


@dataclass(frozen=True)
class Before:
    """The reading a figure has: its record, the files it is in as they were found, and the name
    it is kept under once another is filed."""

    figure: Path
    record: dict[str, Any]
    files: TextFiles
    kept: Path

    @property
    def path(self) -> Path:
        """Where its record is kept."""
        return review_path(self.kept)

    def give_way(self, text: str) -> None:
        """File `text` as the figure's record, this one kept. First the copies, then the new record
        in one move: stopped in between, nothing is lost, and the same command finds the copies.

        Nor is a copy taken away where the move is refused. Somebody else who files over the same
        reading may have found it there by then, made none, and be about to go by it."""
        from manuscript_guard.panel.run import _write_new

        now, reply = review_path(self.figure), reply_path(self.figure)
        try:
            self.files.unchanged()
            self.files.writable([now])
            for path, at in _pairs(self.figure, self.kept):
                held = self.files.held[path]
                # Another file of that name, filed since it was free, is refused by the writing.
                if held is not None and TextFiles.at([at], at.parent).held[at] != held:
                    _write_new(at, held)
            self.files.write({now: text.encode("utf-8")})
        except (FileExistsError, TextChangedError):
            raise _meanwhile(now) from None
        except OSError as error:
            raise _not_written(self.path, error) from None
        if self.files.held[reply] is not None:
            # It is in its copy. Where another program holds it, it stays, and G10 says that its
            # answers are to an earlier review.
            with contextlib.suppress(OSError):
                reply.unlink()


def file_over(figure: Path, text: str, was: Before | None) -> None:
    """File `text` as the record of `figure`, and keep the reading it had, `was`."""
    from manuscript_guard.panel.run import _write_new

    if was is not None:
        was.give_way(text)
        return
    path = review_path(figure)
    try:
        _write_new(path, text)
    except FileExistsError:
        raise _meanwhile(path) from None
    except OSError as error:
        raise _not_written(path, error) from None


def _meanwhile(path: Path) -> NotFiledError:
    return NotFiledError(say(
        "somebody filed or changed {file} meanwhile, so nothing was filed. Look at it, and file "
        "the reading again", file=path.name))  # fmt: skip


def _not_written(path: Path, error: OSError) -> TextNotWrittenError:
    return TextNotWrittenError(say(
        "{file} could not be written ({why}), so nothing was filed", file=path.name,
        why=error.strerror or "refused"))  # fmt: skip


def before(figure: Path) -> Before | None:
    """The reading `figure` has, or None where it has none. `NotFiledError` where its record is no
    reading to keep."""
    path, reply = review_path(figure), reply_path(figure)
    if not path.exists():
        return None
    files = TextFiles.at([path, reply], figure.parent)
    record = record_at(path)
    if record is None:
        raise NotFiledError(say(
            "{file} is there and cannot be read as a figure's review, so it is not put aside. "
            "Mend it, or delete it, and file the reading again", file=path.name))  # fmt: skip
    if left := unanswered(record):
        raise NotFiledError(say(
            "{file} was begun and is not finished: {checks} has no answer. Finish it, or delete "
            "it, and file the reading again", file=path.name, checks=", ".join(left)))  # fmt: skip
    return Before(figure, record, files, _place(figure, files))


def record_at(path: Path) -> dict[str, Any] | None:
    """The review record at `path`, or None where it cannot be read as one."""
    try:
        record = read_structured(path)
        fits = isinstance(record, dict) and validate(record, "figure_review", path).ok
    except (ContractError, OSError):
        return None
    return record if fits else None


def unanswered(record: dict[str, Any]) -> list[str]:
    """The questions `--record-figure` wrote in `record` that nobody has answered since."""
    return [check["id"] for check in record["checks"]
            if not check["ok"] and is_the_question(check["id"], check.get("note", ""))]  # fmt: skip


def is_the_question(check: str, note: str) -> bool:
    """Whether `note` is no answer to `check` but the question, however its lines are wrapped."""
    return check in REQUIRED_CHECKS and _folded(note) == _folded(REQUIRED_CHECKS[check])


def _folded(words: str) -> str:
    return " ".join(words.split()).casefold()


def _place(figure: Path, files: TextFiles) -> Path:
    """The name the reading is kept under: the next number, or the last where a command stopped
    half-way has put this very reading there already."""
    last = max(_numbers(figure), default=0)
    if last:
        pairs = _pairs(figure, _named(figure, last))
        there = TextFiles.at([at for _path, at in pairs], figure.parent).held
        if all(there[at] in (None, files.held[path]) for path, at in pairs):
            return _named(figure, last)
    number = last + 1
    while _is_a_figure(_named(figure, number)):
        number += 1
    return _named(figure, number)


def _pairs(figure: Path, kept: Path) -> list[tuple[Path, Path]]:
    """The record and the reply of `figure`, each with the file it is kept in."""
    return [(review_path(figure), review_path(kept)), (reply_path(figure), reply_path(kept))]


def _is_a_figure(name: Path) -> bool:
    """Whether a picture has that name, so that a review filed under it would be that picture's."""
    return any(name.with_name(name.stem + suffix).exists() for suffix in REVIEWABLE)


def _numbers(figure: Path) -> set[int]:
    """The number of each earlier reading beside `figure`."""
    stem = os.path.normcase(figure.stem)
    found = set()
    for path in figure.parent.iterdir():
        name = os.path.normcase(path.name)
        if name.startswith(stem) and name.endswith(REVIEW_SUFFIX):
            number = _EARLIER.fullmatch(name[len(stem):-len(REVIEW_SUFFIX)])
            if number and not _is_a_figure(_named(figure, int(number[1]))):
                found.add(int(number[1]))
    return found


def _named(figure: Path, number: int) -> Path:
    return figure.with_name(f"{figure.stem}.earlier-{number}{figure.suffix}")


__all__ = ["Before", "before", "earlier", "file_over", "is_earlier", "is_the_question",
           "record_at", "unanswered"]  # fmt: skip
