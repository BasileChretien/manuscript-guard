"""The paper's text for an agent, by section, as it is saved.

An agent asks first what the text is made of, then for the section it needs, so that a question
about the Methods sends the Methods. What is given is the source, bindings and all: a rewording is
held to it. A file of the text that a link leads out of the manuscript's folder, or to what is no
text, is left out and named, and a key the engine recognises is taken out, though none should be in
a paper (`sent.keys`).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from manuscript_guard.contracts.project import Project

MAIN, SUPPLEMENT = "main", "supplement"


class NotThere(Exception):
    """The text has no file, or no section, of that name."""


@dataclass(frozen=True)
class _File:
    """A file of the text, and its headings, each with where it starts, its level and its title."""

    name: str
    part: str
    text: str
    headings: tuple[tuple[int, int, str], ...]


@dataclass(frozen=True)
class _Section:
    title: str
    level: int
    start: int
    end: int


def _files(project: Project) -> tuple[list[_File], list[str]]:
    """The files of the text in the order they are printed, and the names of those left out."""
    from manuscript_guard.contracts._schema import read_text
    from manuscript_guard.gates.numbers import is_supplementary
    from manuscript_guard.text.blocks import find_headings
    from manuscript_guard.text.reader import LATEX, reader_for
    from manuscript_guard.usable import named

    reader = reader_for(project)
    latex = {}
    if reader.format == LATEX:
        from manuscript_guard.text.latex.views import files

        latex = {one.path: one.source for one in files(reader.manuscript_dir)}
    found, left_out = [], []
    root, own = (Path(os.path.realpath(one)) for one in (project.root, reader.manuscript_dir))
    listed = reader.files()
    for supplementary in (False, True):
        part = [path for path in listed
                if is_supplementary(reader.manuscript_dir, path) == supplementary]
        for path in reader.printed_order(part, supplementary=supplementary):
            leads, name = Path(os.path.realpath(path)), named(project, path)
            if not (leads.is_relative_to(own) and leads.is_relative_to(root)
                    and leads.suffix.lower() == path.suffix.lower()):  # fmt: skip
                left_out.append(name)
                continue
            source = latex.get(path)
            text = source.text if source else read_text(path)
            headings = tuple((one.start, one.level, one.title) for one in
                             (source.reading.headings if source else find_headings(text)))
            found.append(_File(name, SUPPLEMENT if supplementary else MAIN, text, headings))
    return found, left_out


def quotable(project: Project) -> frozenset[str]:
    """The files of the paper's text, and those a round of review records as what the journal
    received, each by where it really stands."""
    from manuscript_guard.gates.revision import rounds
    from manuscript_guard.sent_copy import COPY, folder_of

    found = {os.path.realpath(project.root / one.name) for one in _files(project)[0]}
    for number, note in rounds(project):
        kept = Path(os.path.realpath(folder_of(project, number)))
        try:
            recorded = yaml.safe_load(note.read_text(encoding="utf-8"))[COPY]
            sent = [Path(os.path.realpath(kept / name)) for name in recorded]
        except (OSError, ValueError, TypeError, KeyError, yaml.YAMLError):
            continue  # A note with no copy, or one `check` refuses: nothing is known to be sent.
        # A name, or a link, that leads out of the copy is none of it.
        found.update(str(one) for one in sent if one.is_relative_to(kept))
    return frozenset(found)


def _sections(file: _File) -> list[_Section]:
    """Each heading of a file with all that stands under it, to the next of its level or above;
    and what stands before the first, under no title."""
    first = file.headings[0][0] if file.headings else len(file.text)
    found = [_Section("", 0, 0, first)] if file.text[:first].strip() else []
    for index, (start, level, title) in enumerate(file.headings):
        end = next((at for at, under, _title in file.headings[index + 1 :] if under <= level),
                   len(file.text))  # fmt: skip
        found.append(_Section(title, level, start, end))
    return found


def _line(file: _File, at: int) -> int:
    return file.text.count("\n", 0, at) + 1


def outline(project: Project) -> dict[str, Any]:
    """The files of the text with the title of each section, its level, its line and its length."""
    files, left_out = _files(project)
    return {
        "files": [
            {"file": file.name, "part": file.part,
             "sections": [{"title": one.title, "level": one.level, "line": _line(file, one.start),
                           "characters": one.end - one.start} for one in _sections(file)]}
            for file in files
        ],
        "left_out": left_out,
    }  # fmt: skip


def passages(project: Project, file: str | None, section: str | None) -> dict[str, Any]:
    """What is asked for, as it is saved: a file, a section wherever a file has one of that title,
    or the section of one file. `NotThere` where there is none."""
    from manuscript_guard.sent.keys import withheld_between

    files, _left_out = _files(project)
    asked = [one for one in files if file is None or one.name == file]
    if not asked:
        raise NotThere(f"{file} is no file of the paper's text: "
                       + (", ".join(one.name for one in files) or "it has none"))  # fmt: skip
    out = []
    for one in asked:
        whole = [_Section("", 0, 0, len(one.text))]
        for found in whole if section is None else _named(_sections(one), section):
            out.append({"file": one.name, "part": one.part, "section": found.title,
                        "line": _line(one, found.start),
                        "text": withheld_between(one.text, found.start, found.end)})  # fmt: skip
    if not out:
        raise NotThere(f"no section is called {section!r}; `read text` lists them")
    return {"passages": out}


def _named(sections: list[_Section], title: str) -> list[_Section]:
    """The sections of that title as it is written, else as it is printed: "2. Methods" is asked
    for as Methods."""
    from manuscript_guard.text.section_names import plain

    def of(read) -> list[_Section]:
        return [one for one in sections if read(one.title) == read(title)]

    return of(lambda name: " ".join(name.split()).casefold()) or of(
        lambda name: plain(name).strip().casefold())  # fmt: skip


__all__ = ["NotThere", "outline", "passages"]
