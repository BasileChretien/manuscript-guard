"""What the text of a paper can use: its results and the works it can cite, each with the way it
is written in the text and what the reader sees there now.

A front end shows `{{results.ror.point}}` as 3.84 and a citation by its authors and year, and
offers a list to choose from. The list is this one, for the desktop app and for `lsp` as the
author types (`editor/offers.py`), so that none makes its own. It holds the results of the
analysis, the values of the ledger, the tables, the figures and their numbers, the steps the
Methods point at, and the entries of `references.bib`. It is read when it is asked for: no part
of it is kept.

What each prints is what the build prints, but for a work: how a journal prints a citation is
its style's to say, and here a work is shown by its authors and its year in every style.
"""

from __future__ import annotations

import contextlib
import re
from pathlib import Path
from typing import Any

from manuscript_guard.contracts import load_namespace
from manuscript_guard.contracts.project import Project
from manuscript_guard.contracts.results import Results
from manuscript_guard.contracts.values import Value
from manuscript_guard.text.placeholders import PLACEHOLDER

BIB_FILE = "references.bib"
#: The kinds of a result. A table and a figure are placed whole; a pointer prints "Table 2" and
#: a number "2"; a step prints nothing.
VALUE, TABLE, FIGURE = "value", "table", "figure"
POINTER, NUMBER, STEP, STATEMENT = "pointer", "number", "step", "statement"
WORK = "work"


def usable(project: Project, *, latex: bool = False) -> dict[str, list[dict[str, Any]]]:
    """The results and the works the project's text can use, as a Markdown file writes them, or
    as a LaTeX one does. Raises `ContractError` where a file they are read from is no file of
    its kind."""
    namespace, results, _literature, _report = load_namespace(project)
    return {"results": _results(project, namespace, results, latex), "works": works(project, latex)}


def refused(project: Project) -> list[dict[str, str]]:
    """The files the results are read from that are refused, or hold a result that is, each with
    why: what they hold is not in `usable`'s list, and nothing of the list says so."""
    from manuscript_guard.findings import FAIL

    why: dict[str, list[str]] = {}
    for one in load_namespace(project)[3].findings:
        if one.path is not None and one.severity == FAIL:
            why.setdefault(named(project, one.path), []).append(one.message)
    return [{"file": file, "why": "; ".join(said)} for file, said in why.items()]


def _results(
    project: Project, namespace: dict[str, Value], results: Results, latex: bool
) -> list[dict[str, Any]]:
    from manuscript_guard import statement
    from manuscript_guard.build.latex_values import rendered_figures

    scripts = {fragment.path: fragment.generated_by for fragment in results.fragments}
    numbered = {} if latex else _numbered(project)

    def one(name: str, kind: str, shown: str | None, source: Path | None, **more: Any) -> dict:
        return {
            "name": name, "kind": kind,
            "written": f"\\mg{{{name}}}" if latex else f"{{{{{name}}}}}",
            "shown": shown, "file": _named(project, source),
            "script": scripts.get(source) if source is not None else None,
            **dict.fromkeys(("title", "unit", "role", "bounds", "work")), **more,
        }  # fmt: skip

    out = [one(name, VALUE, value.display, value.source, unit=value.unit, role=value.role,
               bounds=_bounds(value), work=(value.detail or {}).get("citekey"))
           for name, value in namespace.items() if name != statement.REF]  # fmt: skip
    said = namespace.get(statement.REF) or statement.value_of(project)
    if said is not None:
        out.append(one(statement.REF, STATEMENT, said.display, said.source))
    titles: dict[str, tuple[str | None, Path | None]] = {}
    for key, table in results.tables.items():
        titles[f"table.{key}"] = (table.caption, table.source)
        out.append(one(f"table.{key}", TABLE, numbered.get(f"ref.table.{key}"), table.source,
                       title=table.caption))  # fmt: skip
    for key, path in rendered_figures(project).items():
        titles[f"figure.{key}"] = (None, path)
        out.append(one(f"figure.{key}", FIGURE, numbered.get(f"ref.figure.{key}"), path))
    for name, shown in numbered.items():
        kind, _, display = name.partition(".")
        title, source = titles.get(display, (None, None))
        out.append(one(name, POINTER if kind == "ref" else NUMBER, shown, source, title=title))
    for key, step in results.steps.items():
        out.append({**one(f"method.{key}", STEP, "", step.source), "script": step.script})
    # A figure's key is its file's name, which no binding may be able to write: `forest-plot`.
    return [each for each in out if PLACEHOLDER.fullmatch(f"{{{{{each['name']}}}}}")]


def _numbered(project: Project) -> dict[str, str]:
    """What `{{ref.table.key}}` and `{{num.table.key}}` print, for each table and figure the
    text places and the count can number. A LaTeX file has `\\ref` for them."""
    from manuscript_guard.gates.pointers import display_numbers

    return display_numbers(project).bindings()


def _bounds(value: Value) -> dict[str, str | None] | None:
    """The value a bound is an end of, which end, and of which interval."""
    if value.bounds is None:
        return None
    return {"of": f"{value.namespace}.{value.bounds}", "end": value.bound, "level": value.level}


def works(project: Project, latex: bool = False) -> list[dict[str, Any]]:
    """The works of `references.bib`, in the file's order."""
    from manuscript_guard.literature.bibfile import read_entries
    from manuscript_guard.zotero.citations import cited_as

    path = project.path("literature") / BIB_FILE
    if not path.is_file():
        return []
    return [
        {
            "name": key, "kind": WORK,
            "written": cited_as(key, latex=True) if latex else f"[{cited_as(key)}]",
            "shown": by_author_and_year(fields), "file": _named(project, path),
            "title": plain(fields.get("title", "")) or None,
        }
        for key, fields in read_entries(path, braces=True).items()
    ]  # fmt: skip


def by_author_and_year(fields: dict[str, str]) -> str:
    """A work as a person names it: "Evans, 2001", "Evans and Waller, 2001", "Evans et al.,
    2001". By its editors where it has no author, and by its title where it has neither."""
    from manuscript_guard.literature.names import cited
    from manuscript_guard.text.latex.words import letters

    # The letters before the names: `Sal{\\'\\i}tez` without its braces is another word to TeX.
    listed = cited(letters(fields.get("author") or fields.get("editor") or ""))
    names = [name for name in (plain(one.group or one.family) for one in listed.names) if name]
    if not names:
        who = plain(fields.get("title", ""))
    elif listed.truncated or len(names) > 2:
        who = f"{names[0]} et al."
    else:
        who = " and ".join(names)
    year = re.search(r"\d{4}", fields.get("year") or fields.get("date") or "")
    return ", ".join(part for part in (who, year.group() if year else "") if part)


def plain(written: str) -> str:
    """A field of a `.bib` file as it reads: a letter typed as a command is the letter,
    `M{\\"u}ller` Müller, and the braces, the escapes and the ties are gone."""
    from manuscript_guard.literature.written import plain as unescaped
    from manuscript_guard.text.latex.words import letters

    read = unescaped(letters(written)).replace("---", "\N{EM DASH}").replace("--", "\N{EN DASH}")
    return " ".join(read.replace("~", " ").split())


def named(project: Project, path: Path) -> str:
    """A file by its path from the project's folder, which `paper.yaml` may name by another way
    to it: `/tmp` on a Mac is a link to `/private/tmp`. Whole where it is outside it."""
    try:
        return path.relative_to(project.root).as_posix()
    except ValueError:
        pass
    # The folder alone is followed, so that a link in it keeps its own name.
    for here in path.parents:
        with contextlib.suppress(OSError):
            if here.samefile(project.root):
                return path.relative_to(here).as_posix()
    return path.as_posix()


def _named(project: Project, path: Path | None) -> str | None:
    """A file by its path from the project's folder, or whole where it is outside it."""
    if path is None:
        return None
    try:
        return path.relative_to(project.root).as_posix()
    except ValueError:
        return path.as_posix()


__all__ = ["BIB_FILE", "by_author_and_year", "named", "plain", "refused", "usable", "works"]
