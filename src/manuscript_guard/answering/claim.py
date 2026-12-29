"""What a point of a round claims the text now reads, taken from the text (`respond --point
--reads`).

The person gives the words that are new, or some of them, as the file holds them or as they
print. The claim written is the whole they stand in, since G13 holds a quote to that
(`gates/whole.py`): the sentences, the heading, the title or the table cell, with the heading
they are under as its section. It is quoted as the source has it, `{{results.key}}` for a value,
so that a result that changes later changes in the response too.

Nothing here says whether the words are new. G13 does, once the claim is in the round.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

from manuscript_guard.contracts._schema import ContractError, read_text
from manuscript_guard.contracts.project import Project
from manuscript_guard.gates.revision import as_quoted, displays, places_of
from manuscript_guard.gates.whole import laid, wholes
from manuscript_guard.said import say
from manuscript_guard.text.latex.printed import POINTER
from manuscript_guard.text.placeholders import parse, substitute

#: What a heading holds beside its title: a citation, a note's mark, its attributes.
_NOT_TITLE = re.compile(r"\[[^\[\]]*@[^\[\]]*\]|\[\^[^\]\s]+\]|\{[#.][^{}]*\}\s*$")


class NotFoundError(ContractError):
    """The words name no one place of the text, and the sentence says why."""


@dataclass(frozen=True)
class _Stretch:
    """Where a stretch of the view starts, and in which file, where in it. Of one that is not
    `linear`, a citation or a formula, only the start is known."""

    at: int
    path: Path
    start: int
    linear: bool = True


@dataclass(frozen=True)
class _View:
    """The manuscript as G13 looks for a quote in it, its bindings not filled in."""

    text: str
    stretches: tuple[_Stretch, ...]

    def lines(self, start: int, end: int, texts: dict[Path, str]) -> Iterator[tuple[Path, int]]:
        """The file and the line of each end of each stretch `text[start:end]` is made of."""
        for one, until in self._with_ends():
            if one.at < end and start < until:
                first = one.start + (max(start, one.at) - one.at if one.linear else 0)
                last = one.start + (min(end, until) - one.at - 1 if one.linear else 0)
                for at in (first, last):
                    yield one.path, texts[one.path].count("\n", 0, at) + 1

    def typed(self, path: Path, start: int, end: int) -> tuple[int, int] | None:
        """Where the view holds what `path` has from `start` to `end`."""
        found = []
        for one, until in self._with_ends():
            if one.path != path:
                continue
            if not one.linear:
                if start <= one.start < end:
                    found.append((one.at, until))
                continue
            low = max(start, one.start)
            high = min(end, one.start + until - one.at)
            if low < high:
                found.append((one.at + low - one.start, one.at + high - one.start))
        return (min(at for at, _ in found), max(at for _, at in found)) if found else None

    def _with_ends(self) -> Iterable[tuple[_Stretch, int]]:
        ends = [one.at for one in self.stretches[1:]] + [len(self.text)]
        return zip(self.stretches, ends, strict=True)


def claims(
    project: Project, words: str, *, at: tuple[str, int] | None = None, section: str | None = None
) -> tuple[dict[str, str], ...]:
    """A claim for each whole that `words` stand in: one, unless they run over the end of a
    paragraph. `at` is the file, by its path in the project, and the line the words are on, where
    the text has them more than once; `section` the section to name, where it is not the
    heading they are under."""
    if not re.search(r"[^\W_]", as_quoted(words)):
        raise NotFoundError(say("the words given hold no letter and no figure"))
    view, texts = _view(project)
    rendered = displays(project)
    found = [*_as_printed(view.text, words, rendered)] or [*_as_typed(view, texts, words)]
    if not found:
        raise NotFoundError(say(
            "the manuscript does not read these words now. Make the change in the text first, "
            "then claim it"))  # fmt: skip
    if at is not None:
        path = (project.root / at[0]).resolve()
        found = [span for span in found if _on(view.lines(*span, texts), path, at[1])]
        if not found:
            raise NotFoundError(say(
                "the manuscript reads these words, and not on line {line} of {file}",
                line=at[1], file=at[0]))  # fmt: skip
    held: list[tuple[dict[str, str], ...]] = []
    for start, end in found:
        claim = tuple(
            _claim(view.text, begins, _numbered(quote, words, rendered), section, rendered)
            for begins, quote in wholes(view.text, start, end)
        )
        if claim not in held:
            held.append(claim)
    if len(held) > 1:
        path, line = next(view.lines(*found[0], texts))
        raise NotFoundError(say(
            "the manuscript reads these words in {count} places that differ. Give more of the "
            "words, or the line they are on, such as `--at {place}`", count=len(held),
            place=f"{path.relative_to(project.root.resolve()).as_posix()}:{line}"))  # fmt: skip
    return held[0]


def _on(lines: Iterable[tuple[Path, int]], path: Path, line: int) -> bool:
    of = [number for where, number in lines if where == path]
    return bool(of) and min(of) <= line <= max(of)


def _view(project: Project) -> tuple[_View, dict[Path, str]]:
    """The manuscript as `rendered_manuscript` joins it, before a binding is filled in, and what
    each of its files holds."""
    from manuscript_guard.gates.numbers import source_files
    from manuscript_guard.text.reader import LATEX, manuscript_format

    folder = project.path("manuscript").resolve()
    texts: dict[Path, str] = {}
    documents: list[tuple[str, list[_Stretch]]] = []
    if manuscript_format(folder) == LATEX:
        from manuscript_guard.text.latex.printed import printed_of

        for part in (False, True):
            printed = printed_of(folder, supplementary=part, quoting=True, items=True)
            stretches = []
            for at, source, start, linear in printed.origins:
                path = (folder / source.path).resolve()
                texts[path] = source.text
                stretches.append(_Stretch(at, path, start, linear))
            documents.append((printed.text, stretches))
    else:
        for path in source_files(folder):
            texts[path] = read_text(path)
            documents.append((texts[path], [_Stretch(0, path, 0)]))
    joined, at = [], 0
    for text, stretches in documents:
        joined += [_Stretch(at + one.at, one.path, one.start, one.linear) for one in stretches]
        at += len(text) + len("\n\n")
    return _View("\n\n".join(text for text, _ in documents), tuple(joined)), texts


def _as_printed(text: str, words: str, rendered: dict[str, str]) -> Iterator[tuple[int, int]]:
    """Where `text` reads `words` once its bindings are filled in, as G13 reads both."""
    pieces: list[str] = []
    # Each binding filled in: where it starts and ends in the text filled in, and in `text`.
    values: list[tuple[int, int, int, int]] = []
    at = size = 0
    for one in sorted(parse(text)[0], key=lambda found: found.start):
        value = "" if one.is_anchor else rendered.get(one.ref)
        if value is None:
            continue
        pieces += [text[at : one.start], value]
        size += one.start - at
        values.append((size, size + len(value), one.start, one.end))
        at, size = one.end, size + len(value)
    printed = laid("".join([*pieces, text[at:]]))

    def back(place: int, last: bool) -> int:
        shift = 0
        for start, end, was, until in values:
            if place < start:
                break
            if place < end:
                return until - 1 if last else was
            shift = until - end
        return place + shift

    for start, end in places_of(as_quoted(substitute(words, rendered)), printed.text):
        yield back(printed.places[start], False), back(printed.places[end - 1], True) + 1


def _as_typed(
    view: _View, texts: dict[Path, str], words: str
) -> Iterator[tuple[int, int]]:
    """Where the view holds words given as a file has them typed: `\\cite{key}` in LaTeX."""
    for path, text in texts.items():
        typed = laid(text)
        for start, end in places_of(as_quoted(words), typed.text):
            span = view.typed(path, typed.places[start], typed.places[end - 1] + 1)
            if span is not None:
                yield span


def _numbered(quote: str, words: str, rendered: dict[str, str]) -> str:
    """`quote` with the numbers its cross-references print, which only the compiled paper has:
    those in the words given, where they are all of it. Left as it is, the claim would hold a
    character that prints as nothing in the place of each number."""
    if POINTER not in quote:
        return quote
    whole, given = (as_quoted(substitute(text, rendered)) for text in (quote, words))
    for start, end in places_of(given, whole):
        typed = (re.escape(one) for one in whole[start:end].split(POINTER))
        numbers = re.fullmatch("(.+?)".join(typed), given)
        left = whole[:start] + whole[end:]
        if numbers and POINTER not in given and not re.search(rf"[^\W_]|{POINTER}", left):
            pieces = zip(quote.split(POINTER), [*numbers.groups(), ""], strict=True)
            return "".join(piece + number for piece, number in pieces)
    raise NotFoundError(say(
        "the sentence these words stand in holds a cross-reference, whose number only the "
        "compiled paper has. Give the whole sentence, with the number as it prints where the "
        "dots are: {sentence}", sentence=whole.replace(POINTER, "\N{HORIZONTAL ELLIPSIS}")
    ))  # fmt: skip


def _claim(
    text: str, at: int, quote: str, section: str | None, rendered: dict[str, str]
) -> dict[str, str]:
    under = section if section is not None else _under(text, at, rendered)
    return {"kind": "text", "quote": quote, **({"section": under} if under else {})}


def _under(text: str, at: int, rendered: dict[str, str]) -> str:
    """The title of the heading that what stands at `at` is under, as it prints; of a heading, the
    one it is under itself. Empty where there is none, as over the text."""
    from manuscript_guard.text.sections import find_headings

    before = [found for found in find_headings(text) if found.start <= at]
    if not before:
        return ""
    under = before[-1]
    ends = text.find("\n", under.start)
    if under.setext and ends >= 0:
        ends = text.find("\n", ends + 1)
    if ends < 0 or at < ends:
        above = [found for found in before[:-1] if found.level < under.level]
        if not above:
            return ""
        under = above[-1]
    title = " ".join(as_quoted(_NOT_TITLE.sub(" ", substitute(under.title, rendered))).split())
    return title if re.search(r"\w", title) and POINTER not in title else ""
