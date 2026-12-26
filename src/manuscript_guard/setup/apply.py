"""The project written from the answers: `apply_answers`.

Nothing is written while a question is open. Then every change is worked out and read back
in memory first, so that a setting `paper.yaml` would refuse, or an `authors.yaml` that
would not read back as the authors given, stops the whole of it with the files as they were.
Only then is anything written, in the order the files need: `init`, so that a Word paper
refused writes nothing, the settings with the title in the manuscript's header and the authors,
all three or none, the journal's profile, `.gitignore`, the git repository, the workflow, and
last the date in the record. A value already there is never replaced: it is kept and said, and a
change is `set`'s, with its guard. So the settings and the authors are taken before they are
judged, and written only where they are still the ones judged (`text_files`), before `git` is
waited for.
"""

from __future__ import annotations

import datetime
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from manuscript_guard.setup.answers import (
    ANSWERS_FILE,
    LATER,
    MISSING,
    answer,
    folder_parts,
    journal_slug,
)
from manuscript_guard.setup.folder import Folder, read_folder
from manuscript_guard.setup.questions import Step, ask
from manuscript_guard.setup.tools import Tool, prerequisites
from manuscript_guard.text_files import TextFiles

#: Seconds `git init` is given.
GIT_LIMIT = 60
GITIGNORE_SOURCES = "literature/sources/*"


@dataclass(frozen=True)
class Change:
    """One thing written, or that would be: the file, the setting, and why it matters."""

    file: str
    what: str
    why: str


@dataclass(frozen=True)
class Applied:
    dry_run: bool
    refused: str | None = None
    open: tuple[str, ...] = ()
    written: tuple[Change, ...] = ()
    kept: tuple[Change, ...] = ()
    notes: tuple[str, ...] = ()
    tools: tuple[Tool, ...] = ()
    after: tuple[Step, ...] = ()

    @property
    def ok(self) -> bool:
        return self.refused is None


class _Refused(Exception):
    pass


# ---------------------------------------------------------------------------- paper.yaml


@dataclass
class _Paper:
    """The edits of `paper.yaml`, each with why, applied in turn to a text."""

    edits: list[tuple[str, str, Any, str]] = field(default_factory=list)  # kind, key, value, why
    kept: list[Change] = field(default_factory=list)

    def run(self, text: str) -> str:
        from manuscript_guard import paper_edit

        for kind, key, value, _why in self.edits:
            try:
                if kind == "value":
                    text = paper_edit.edit(text, key, value, keys=paper_edit.SETUP_KEYS).text
                elif kind == "block":
                    text = paper_edit.edit_block(text, key, value).text
                else:
                    parent, child = key.split(".")
                    text = paper_edit.edit_child(text, parent, child, value).text
            except paper_edit.Refused as exc:
                raise _Refused(f"paper.yaml cannot take `{key}`: {exc}") from exc
        return text


def _english(answers: dict) -> str | None:
    language = answer(answers, "language")
    return language if language in ("en-GB", "en-US") else None


def _journal(answers: dict) -> str | None:
    journal = answer(answers, "journal")
    if isinstance(journal, dict):
        return journal.get("slug") or journal_slug(journal["name"])
    return journal if isinstance(journal, str) and journal not in (LATER, "help") else None


def _fill(paper: _Paper, folder: Folder, key: str, value: Any, why: str, *,
          kind: str = "value", blank: Callable[[Any], bool] | None = None) -> None:  # fmt: skip
    """Write `key` where `paper.yaml` holds nothing for it; keep and say what it holds."""
    if kind == "child":
        parent, child = key.split(".")
        held = (folder.setting(parent) or {}).get(child)
    else:
        held = folder.setting(key)
    empty = blank(held) if blank is not None else held in (None, "", [])
    if not folder.is_project or empty:
        paper.edits.append((kind, key, value, why))
    elif held != value:
        paper.kept.append(Change("paper.yaml", f"{key}: {held}", f"the answer, {value}, is not "
                                 "written over it; `manuscript-guard set` changes it"))  # fmt: skip


def _paper_edits(folder: Folder, answers: dict) -> _Paper:
    from manuscript_guard.gates.design import study_types
    from manuscript_guard.guide.rules import ENGLISH_NAMES
    from manuscript_guard.scaffold import UNTITLED, checked_title

    paper = _Paper()
    title = answer(answers, "title")
    if folder.is_project and isinstance(title, str) and title.strip():
        # As `init` writes a title, on one line (round 4 of #844); the reason says, once the
        # manuscript is read, what its header is given (`_title_kept`).
        _fill(paper, folder, "title", checked_title(title), _IN_PAPER_YAML,
              blank=lambda held: held in (None, "", UNTITLED))  # fmt: skip
    english = _english(answers)
    if folder.is_project and english:
        _fill(paper, folder, "english_variant", english,
              f"G14 holds the spelling to {ENGLISH_NAMES[english]}")
    design = answer(answers, "study_type")
    if isinstance(design, str):
        label = (study_types().get(design) or {}).get("label", "the design")
        _fill(paper, folder, "study_type", design, f"the plan is asked for the sections a "
              f"{label} needs")  # fmt: skip
    guidelines = answer(answers, "reporting_guideline")
    if isinstance(guidelines, list) and guidelines:
        _fill(paper, folder, "reporting_guideline", guidelines, "G5 asks for each one's "
              "checklist, every item answered by a quoted sentence")  # fmt: skip
    journal = _journal(answers)
    if journal:
        _fill(paper, folder, "target_journal", journal, "G4 holds the paper to the "
              "journal's rules, once its profile is filled from its own page")  # fmt: skip
    stage = answer(answers, "stage")
    if isinstance(stage, str):
        _fill(paper, folder, "stage", stage, f"the findings due by {stage} are held now",
              blank=lambda held: held in (None, "design"))
    registration = answer(answers, "registration")
    if isinstance(registration, list):
        _fill(paper, folder, "registration", [{"id": ident} for ident in registration],
              "G12 holds the paper to each registration", kind="block")  # fmt: skip
    count = answer(answers, "data.minimum_cell_count")
    if isinstance(count, int):
        _fill(paper, folder, "custodian.minimum_cell_count", count, f"a count below {count} "
              "that the manuscript binds fails G2 from internal review", kind="child")  # fmt: skip
    # Asked only of a private repository, and written only for one (round 1 of #844).
    private = answer(answers, "repository.visibility") == "private"
    if private and answer(answers, "repository.sources_in_git") is True:
        _fill(paper, folder, "literature.sources_in_git", True, "the stored copies are "
              "committed, and CI holds every quote to its copy", kind="child")  # fmt: skip
    return paper


# ---------------------------------------------------------------------------- the files


def _lines(path: Path) -> list[str]:
    if not path.is_file():
        return []
    try:
        return path.read_text(encoding="utf-8").splitlines()
    except UnicodeDecodeError as exc:
        raise _Refused(f"{path.name} is not UTF-8, which setup writes it in; save it as UTF-8 "
                       "first") from exc  # fmt: skip


def _ignored_now(folder: Folder) -> list[str]:
    """`.gitignore`'s lines as they are, or as `init` writes them where it will."""
    from manuscript_guard.scaffold import GITIGNORE

    path = folder.root / ".gitignore"
    if path.is_file() or folder.is_project:
        return _lines(path)
    return GITIGNORE.splitlines()


def _shown(value: Any) -> str:
    """A setting's value as the summary says it."""
    from manuscript_guard.paper_edit import written

    if isinstance(value, list) and value and isinstance(value[0], dict):
        return ", ".join(str(entry.get("id")) for entry in value)
    return written(value)


def _gitignore(folder: Folder, answers: dict, lines: list[str], *,
               commit_sources: bool) -> tuple[list[str], list[Change]]:  # fmt: skip
    """`.gitignore`'s lines with the data's folder added and, where `commit_sources` (the stored
    copies are committed, as paper.yaml is to say), their line taken out; and what changed."""
    changes = []
    data_folder = answer(answers, "data.folder")
    keep_out = (answer(answers, "data.where") == "project"
                and answer(answers, "data.publishable") is False)
    if keep_out and isinstance(data_folder, str):
        line = "/".join(folder_parts(data_folder)) + "/"
        if not {line, line.rstrip("/"), "/" + line} & {entry.strip() for entry in lines}:
            lines = [*lines, "", "# The data, which may not be published (setup).", line]
            changes.append(Change(".gitignore", line, "no commit holds the data"))
    if commit_sources and GITIGNORE_SOURCES in lines:
        lines = [entry for entry in lines if entry != GITIGNORE_SOURCES]
        changes.append(Change(".gitignore", f"{GITIGNORE_SOURCES} taken out", "the stored "
                              "copies of the cited works are committed"))  # fmt: skip
    return lines, changes


def _recorded(text: str, today: str) -> str:
    """`design/setup.yaml` with the day the project was written from it: a line added at its
    end, or, where its answers are not one to a line (a mapping between braces), the file
    written again with that line."""
    from manuscript_guard.contracts._schema import _plain

    before = _plain(yaml.safe_load(text)) or {}
    kept = [line for line in text.splitlines() if not line.startswith("applied_on:")]
    candidate = "\n".join([*kept, f"applied_on: {today}"]) + "\n"
    try:
        after = _plain(yaml.safe_load(candidate))
    except yaml.YAMLError:
        after = None
    wanted = {**before, "applied_on": today}
    if after == wanted:
        return candidate
    return yaml.safe_dump(wanted, allow_unicode=True, sort_keys=False)


def _git_init(root: Path, run: Callable) -> None:
    try:
        done = run(["git", "init", "-q"], cwd=root, capture_output=True, encoding="utf-8",
                   errors="replace", timeout=GIT_LIMIT, check=False)  # fmt: skip
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise _Refused(f"git init could not be run: {exc}") from exc
    if done.returncode != 0:
        raise _Refused(f"git init failed: {(done.stderr or '').strip()}")


@dataclass
class _Plan:
    paper: _Paper
    base: str | None  # paper.yaml as it is, or as init would write it
    authors: str | None
    profile: str | None
    changes: list[Change]
    git: bool
    workflow: bool
    commit_sources: bool
    header: tuple[Path, str] | None  # the manuscript, with the title answered in its header
    found: TextFiles  # paper.yaml, authors.yaml and the manuscript, as they were when judged


@dataclass(frozen=True)
class _Keep:
    """The manuscript's header is not changed, and the title not written: why."""

    reason: str


_IN_PAPER_YAML = "the document's title, in paper.yaml"
_IN_THE_HEADER = f"{_IN_PAPER_YAML} and the manuscript's header"
_HEADER_OUT = (f"{_IN_PAPER_YAML}; the manuscript's header, which cannot hold it as typed, is "
               "taken out, as `init` writes none for such a title")  # fmt: skip
_LINE_OUT = (f"{_IN_PAPER_YAML}; its line in the manuscript's header, which cannot hold it as "
             "typed, is taken out")  # fmt: skip
_NO_TITLE = f"{_IN_PAPER_YAML}; the manuscript's header holds none, and is left as it is"
_NO_MANUSCRIPT = f"{_IN_PAPER_YAML}; no main.md or main.tex was found to give it"
_COMMENTS = _Keep("the manuscript's header holds comments of the authors' beside the "
                  "placeholder, and cannot hold this title as typed; change the title in both "
                  "by hand")  # fmt: skip
_OWN_TITLE = _Keep("the manuscript's header holds a title of its own; change the two "
                   "together by hand")  # fmt: skip
_BOM = chr(0xFEFF)


def _manuscript_text(path: Path) -> str | None:
    """The manuscript's text with its line endings as they are, or None where it is not
    UTF-8, whose header setup then does not read."""
    try:
        return path.read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        return None


def _markdown_header(text: str, title: str) -> tuple[str, str] | None | _Keep:
    """`text`, a main.md, with `title` on the line of its header that holds `init`'s
    placeholder, or that line taken out where the header cannot hold the title, as `init`
    then writes none (round 3 of #844); None where the header holds no title, or there is
    none; `_Keep` where it holds a title of its own, or comments of the authors' that would be
    left as the header's only lines (round 5 of #844). The text comes with what was done to
    it. Each line keeps its ending, and a byte-order mark is kept; a header that held the title
    alone goes whole."""
    from manuscript_guard.scaffold import UNTITLED, _header

    mark = _BOM if text.startswith(_BOM) else ""
    lines = text[len(mark):].splitlines(keepends=True)
    if not lines or lines[0].rstrip("\r\n") != "---":
        return None
    close = next((n for n, line in enumerate(lines[1:], 1)
                  if line.rstrip("\r\n") in ("---", "...")), None)  # fmt: skip
    if close is None:
        return None
    try:
        head = yaml.safe_load("".join(lines[1:close]))
    except yaml.YAMLError:
        return _OWN_TITLE
    if not isinstance(head, dict) or "title" not in head:
        return None
    placeholder = _header(UNTITLED).splitlines()[1]
    held = [n for n in range(1, close) if lines[n].rstrip("\r\n") == placeholder]
    if head["title"] != UNTITLED or len(held) != 1:
        return _OWN_TITLE
    ours = _header(title).splitlines()
    line = lines[held[0]]
    if len(ours) >= 2:
        lines[held[0]] = ours[1] + line[len(line.rstrip("\r\n")):]
        return mark + "".join(lines), _IN_THE_HEADER
    rest = [lines[n] for n in range(1, close) if n != held[0]]
    if all(not entry.strip() for entry in rest):
        # The header held the title alone: it goes, and the blank line after it.
        blank = 1 if len(lines) > close + 1 and not lines[close + 1].strip() else 0
        del lines[: close + 1 + blank]
        return mark + "".join(lines), _HEADER_OUT
    if all(not entry.strip() or entry.lstrip().startswith("#") for entry in rest):
        # Comments alone are no metadata to pandoc, which would print what is left, and they
        # are the authors': the header stays as it is (round 5 of #844).
        return _COMMENTS
    del lines[held[0]]
    return mark + "".join(lines), _LINE_OUT


def _latex_header(text: str, title: str) -> tuple[str, str] | None | _Keep:
    """`text`, a main.tex, with `title` in the `title` command that holds `init`'s placeholder;
    None where it has no such command, and `_Keep` where it holds a title of its own."""
    from manuscript_guard.build.latex_values import NotPrintable, escaped
    from manuscript_guard.scaffold import UNTITLED

    command = chr(92) + "title{"
    line = command + escaped(UNTITLED, "title") + "}"
    if text.count(line) != 1:
        return None if command not in text else _OWN_TITLE
    try:
        made = text.replace(line, command + escaped(title, "title") + "}", 1)
    except NotPrintable as exc:
        raise _Refused(f"the title cannot be printed in LaTeX: {exc}") from exc
    return made, _IN_THE_HEADER


def _manuscripts(folder: Folder) -> tuple[Path, Path]:
    """Where the manuscript of a project is, in Markdown and in LaTeX."""
    paths = folder.setting("paths")
    named = paths.get("manuscript", "manuscript") if isinstance(paths, dict) else "manuscript"
    return folder.root / named / "main.md", folder.root / named / "main.tex"


def _header_with(folder: Folder, title: str) -> tuple[Path, str, str] | str | _Keep:
    """The manuscript of a project under way with `title` in its header where the header holds
    `init`'s placeholder, with what was done to it; where nothing is written into it, why the
    title goes into paper.yaml alone; `_Keep`, with why, where it holds a title of its own,
    holds only the authors' comments beside a placeholder that cannot take this title, or
    cannot be read: none of which setup writes over."""
    markdown, latex = _manuscripts(folder)
    for path, edit in ((markdown, _markdown_header), (latex, _latex_header)):
        if path.is_file():
            text = _manuscript_text(path)
            if text is None:
                return _Keep(f"{path.name} is not UTF-8, so its header was not read; change "
                             "the title in both by hand")  # fmt: skip
            made = edit(text, title)
            if made is None:
                return _NO_TITLE
            return (path, *made) if isinstance(made, tuple) else made
    return _NO_MANUSCRIPT


def _title_kept(paper: _Paper, folder: Folder) -> tuple[Path, str] | None:
    """The manuscript's header with the title answered, or the title taken out of the edits
    and kept, with why, where the header is not setup's to change."""
    edit = next((e for e in paper.edits if e[1] == "title"), None)
    if edit is None or not folder.is_project:
        return None
    header = _header_with(folder, edit[2])
    if isinstance(header, _Keep):
        paper.edits.remove(edit)
        paper.kept.append(Change("paper.yaml", f"title: {folder.setting('title')}",
                                 header.reason))  # fmt: skip
        return None
    said = header if isinstance(header, str) else header[2]
    paper.edits[paper.edits.index(edit)] = (*edit[:3], said)
    return None if isinstance(header, str) else header[:2]


def _writable(folder: Folder, paper: _Paper) -> None:
    """`set`'s refusals of a paper.yaml it would replace: read-only, a link, or linked."""
    from manuscript_guard import paper_edit

    if not (folder.is_project and paper.edits):
        return
    try:
        paper_edit._writable(folder.root / "paper.yaml")  # noqa: SLF001 - set's own guards
        paper_edit._one_file(folder.root / "paper.yaml")  # noqa: SLF001
    except paper_edit.Refused as exc:
        raise _Refused(f"paper.yaml is as it was, since {exc}") from exc


def _pandoc_for(start: object) -> None:
    """A Word paper is brought in by pandoc: refused now, before anything is written, where
    there is none."""
    if not (isinstance(start, str) and start.lower().endswith(".docx")):
        return
    from manuscript_guard.build import document

    try:
        document.pandoc()
    except document.BuildError as exc:
        raise _Refused(f"{exc}; it brings {start} in") from exc


def _plan(folder: Folder, answers: dict, found: TextFiles) -> _Plan:
    """What is to be written. `found` is `paper.yaml` and `authors.yaml` as they were before
    `folder` was read."""
    from manuscript_guard import paper_edit
    from manuscript_guard.scaffold import UNTITLED, checked_title, paper_text
    from manuscript_guard.setup.authors_file import AuthorsRefused, authors_data, checked_authors

    changes: list[Change] = []
    if folder.is_project:
        found = found.and_at(_manuscripts(folder))
    start = answer(answers, "start")
    if folder.is_project:
        base = paper_edit.read(folder.root / "paper.yaml")[1]
    else:
        title = answer(answers, "title")
        given = title if isinstance(title, str) and title.strip() else UNTITLED
        base = paper_text(checked_title(given, latex=start == "latex"), _english(answers))
        how = {"markdown": "manuscript/main.md", "latex": "manuscript/main.tex"}.get(
            start, f"manuscript/main.md, from {start}")
        changes.append(Change("(the project)", f"made with {how}", "the files every check "
                              "reads, each written where none is"))  # fmt: skip
        if _english(answers):
            changes.append(Change("paper.yaml", f"english_variant: {_english(answers)}",
                                  "G14 holds the spelling to it"))
    _pandoc_for(start)
    paper = _paper_edits(folder, answers)
    header = _title_kept(paper, folder)
    paper.run(base)  # refused here, before anything is written
    _writable(folder, paper)
    if header is not None:
        found.writable([header[0]])  # as the settings: refused before anything is written
    changes += [Change("paper.yaml", f"{key}: {_shown(value)}", why)
                for _kind, key, value, why in paper.edits]
    authors = None
    if folder.authors_blank and isinstance(answer(answers, "authors"), list):
        try:
            data = authors_data(answers)
            authors = checked_authors(data)
        except AuthorsRefused as exc:
            raise _Refused(str(exc)) from exc
        changes.append(Change("authors.yaml", f"{len(data['authors'])} author(s), "
                              f"{len(data['affiliations'])} affiliation(s)", "the title page "
                              "and the declarations are built from it"))  # fmt: skip
    # A template only for the journal paper.yaml is to name, and only where it has none.
    planned = any(key == "target_journal" for _kind, key, _value, _why in paper.edits)
    profile = _journal(answers) if planned else None
    if profile and profile in folder.profiles:
        profile = None
    if profile:
        changes.append(Change(f"profiles/journals/{profile}.yaml", "the annotated template",
                              "to be filled from the journal's own instructions page"))
    # The line goes only on the answer, in a private repository whose paper.yaml is to say
    # that the copies are committed or says it already (round 2 of #844).
    # In a private repository, the line follows paper.yaml where it says the copies are
    # committed and the question was not asked, and otherwise the answer (rounds 2 and 3 of
    # #844): never against an answer of no.
    held = (folder.setting("literature") or {}).get("sources_in_git")
    said = answer(answers, "repository.sources_in_git")
    planned = any(key == "literature.sources_in_git" for _k, key, _v, _w in paper.edits)
    commit_sources = answer(answers, "repository.visibility") == "private" and (
        (said is True and (planned or held is True)) or (said is MISSING and held is True))
    _lines_, ignored = _gitignore(folder, answers, _ignored_now(folder),
                                  commit_sources=commit_sources)  # fmt: skip
    changes += ignored
    git = answer(answers, "repository.git") is True and folder.repository is None
    if git:
        changes.append(Change("(the folder)", "a git repository", "history dates the plan "
                              "before the results"))  # fmt: skip
    workflow = answer(answers, "repository.github_actions") is True and not folder.workflow
    if workflow:
        changes.append(Change(".github/workflows/manuscript-guard.yml", "the workflow",
                              "check runs on each push and pull request"))
    return _Plan(paper, base, authors, profile, changes, git, workflow, commit_sources, header,
                 found)  # fmt: skip


def _notes(answers: dict) -> list[str]:
    notes = []
    if answer(answers, "language") == "other":
        notes.append("No English is declared. The numbers, the citations and the sources are "
                     "checked as for a paper in English; the writing checks (G6, G14 and the "
                     "abbreviation rules) read English, and their findings on another "
                     "language are not to be taken as they stand.")
    start = answer(answers, "start")
    if isinstance(start, str) and start.lower().endswith(".docx") and not answer(answers, "title"):
        notes.append(f"The title is the one {start}'s Title style holds.")
    return notes


def _write(folder: Folder, answers: dict, plan: _Plan, today: str, run: Callable,
           done: list[str]) -> list[str]:  # fmt: skip
    """Write what `plan` says, in order, naming in `done` each file as it is written; the
    notes `init --from` gives of a Word paper."""
    from manuscript_guard import __version__, paper_edit
    from manuscript_guard.github_workflow import write_github_workflow
    from manuscript_guard.paths import SHIPPED_JOURNALS
    from manuscript_guard.scaffold import UNTITLED, init_project

    root, notes, found = folder.root, [], plan.found
    path, people = root / "paper.yaml", root / "authors.yaml"
    found.unchanged()  # refused here, before anything is written
    start, title = answer(answers, "start"), answer(answers, "title")
    given = title if isinstance(title, str) and title.strip() else None
    if not folder.is_project and isinstance(start, str) and start.lower().endswith(".docx"):
        from manuscript_guard.from_word import init_from_word, what_was_done

        created, converted = init_from_word(root, root / start, title=given,
                                            english=_english(answers),
                                            authors=plan.authors)  # fmt: skip
        notes.append(what_was_done(root / start, converted))
        done.append("the project")
    elif not folder.is_project:
        created = init_project(root, title=given or UNTITLED, latex=start == "latex",
                               english=_english(answers), authors=plan.authors)  # fmt: skip
        done.append("the project")
    else:
        created = []
    # A file that is there and that `init` did not make is one somebody saved meanwhile.
    found = found.and_at([one for one in (path, people) if one in created])
    mark, text = paper_edit.read(path)
    edited = plan.paper.run(text)
    texts: dict[Path, bytes] = {}
    if edited != text:
        texts[path] = (mark + edited).encode("utf-8")
    if plan.header is not None:
        texts[plan.header[0]] = plan.header[1].encode("utf-8")
    authors = None if people in created else plan.authors
    if authors is not None and found.held[people] is not None:
        texts[people] = authors.encode("utf-8")
    # All of them or none: a title in paper.yaml alone is one the next run would take as given.
    found.write(texts)
    done += [one.relative_to(root).as_posix() for one in texts]
    if authors is not None and people not in texts:
        with people.open("x", encoding="utf-8", newline="\n") as made:  # never over a file
            made.write(authors)
        done.append("authors.yaml")
    if plan.profile:
        target = root / "profiles" / "journals" / f"{plan.profile}.yaml"
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            source = (SHIPPED_JOURNALS / "TEMPLATE.yaml").read_text(encoding="utf-8")
            target.write_text(source, encoding="utf-8", newline="\n")
            done.append(f"profiles/journals/{plan.profile}.yaml")
    ignore = root / ".gitignore"
    lines, ignored = _gitignore(folder, answers, _lines(ignore),
                                commit_sources=plan.commit_sources)  # fmt: skip
    if ignored:
        ignore.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
        done.append(".gitignore")
    if plan.git:  # after the authors' files: `git` takes a while, and a save goes on meanwhile
        _git_init(root, run)
        done.append("the git repository")
    if plan.workflow:
        write_github_workflow(root, __version__)
        done.append("the workflow")
    record = root / ANSWERS_FILE
    record.write_text(_recorded(record.read_text(encoding="utf-8"), today), encoding="utf-8",
                      newline="\n")  # fmt: skip
    return notes


def apply_answers(root: Path, *, dry_run: bool = False, today: str | None = None,
                  run: Callable = subprocess.run, which: Callable | None = None,
                  env: dict | None = None) -> Applied:  # fmt: skip
    """Write the project at `root` from its `design/setup.yaml`; with `dry_run`, say what
    would be written and write nothing. `SetupRefused` where the folder cannot be set up."""
    import shutil

    from manuscript_guard.contracts import ContractError
    from manuscript_guard.setup.answers import load_answers

    where = Path(root).resolve()
    # Before they are read: what is written over is what was judged, and nothing saved since.
    found = TextFiles.at((where / "paper.yaml", where / "authors.yaml"), where)
    folder = read_folder(root)
    answers = load_answers(folder.root)
    asked = ask(folder, answers)
    if not asked.ready:
        still = tuple(q.id for q in asked.questions) + tuple(place for place, _ in asked.waiting)
        return Applied(dry_run, refused="questions are still open", open=still)
    try:
        plan = _plan(folder, answers, found)
    except (_Refused, ContractError) as exc:
        return Applied(dry_run, refused=str(exc))
    tools = prerequisites(answer(answers, "analysis"), run=run, which=which or shutil.which,
                          env=env)  # fmt: skip
    notes = _notes(answers)
    if not dry_run:
        done: list[str] = []
        try:
            notes += _write(folder, answers, plan, today or datetime.date.today().isoformat(),
                            run, done)  # fmt: skip
        except (_Refused, ContractError, OSError) as exc:
            wrote = ", ".join(done) or "nothing"
            return Applied(False, refused=f"{exc}; written before it: {wrote}",
                           kept=tuple(plan.paper.kept))  # fmt: skip
    return Applied(dry_run, written=tuple(plan.changes), kept=tuple(plan.paper.kept),
                   notes=tuple(notes), tools=tools, after=asked.after)  # fmt: skip
