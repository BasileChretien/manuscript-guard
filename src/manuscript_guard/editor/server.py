"""The language server: what the editor sends in, and the diagnostics it gets back.

A document belongs to the project of the nearest `paper.yaml` above it. The whole check runs
when the server first sees a document of a project, after each save of a file in it, and when
a watched file changes: `paper.yaml`, or a file in the results folder its `paths:` names. As
the author types in a file G2 reads, G2's pass reads the unsaved text 300 ms after the last
change, and a reading for a version already replaced is not published.

A front end that runs the check itself after a save turns the whole check off here
(`wholeCheck`), so that one save has one check. The server then starts no process, and gives of
each file of the text open what G2's pass says of it as it is, from the open on. What that
pass takes from the project is read again after a run, and here there is none: so it is read
again at each save, and when a file of the literature folder or `authors.yaml` changes.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import os
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from lsprotocol import types
from pygls import uris
from pygls.lsp.server import LanguageServer

from manuscript_guard import __version__
from manuscript_guard.contracts import load_project
from manuscript_guard.contracts._schema import ContractError
from manuscript_guard.contracts.project import AUTHORS_FILE, PAPER_FILE, find_root
from manuscript_guard.editor import diagnostics, edits, offers, runs, unsaved
from manuscript_guard.editor.positions import BOM, UTF16, lines_of, units
from manuscript_guard.editor.unsaved import key

NAME = "manuscript-guard"
#: How long after the last change the reading while typing starts: vale-ls's default.
DEBOUNCE = 0.3
#: The command that checks a project now: its argument is a document's URI.
CHECK = "manuscript-guard.check"
#: The request for what a document's text can use (`usable.py`): `{"textDocument": {"uri": ...}}`.
USABLE = "manuscript-guard/usable"
#: What a front end that runs the check itself is told before each list of an open file: whether
#: the text was read. The protocol lets a client ignore any notification that begins with `$/`.
READING = "$/manuscript-guard/reading"
#: Why a text was not read, for a program to go by.
OFF, PROJECT, FILE, FAILED = "off", "project", "file", "failed"
#: The settings' section: under it, `checkWhileTyping` turns the reading while typing off, and
#: `wholeCheck` leaves the whole check to the front end.
SECTION = "manuscriptGuard"


@dataclass
class Project:
    root: Path
    runs: runs.Runs | None = None
    #: The results and the literature folder watched: the last `paper.yaml` that parsed named
    #: them.
    results: Path | None = None
    literature: Path | None = None
    settings: unsaved.Settings | None = None
    #: How many times it is being read now (`reload`).
    loading: int = 0
    #: The last report's findings, by the `key` of the file each goes on.
    findings: dict[str, list[dict]] = field(default_factory=dict)
    #: The files given diagnostics, by `key`, with the path and the URI each was given for.
    shown: dict[str, tuple[Path, str]] = field(default_factory=dict)
    #: The work-done progress of the run under way, ended once its diagnostics are out.
    token: str | None = None
    #: The next run's process, started early (runs.Spare).
    spare: runs.Spare | None = None


@dataclass
class Opened:
    uri: str
    path: Path
    root: Path
    #: The text as last saved, and as the last check that ended read it.
    saved: str
    checked: str
    #: The reading while typing's findings, and the document version they are of.
    typed: list[dict] | None = None
    typed_version: int | None = None
    #: The pass over `checked`, read after the run that checked it ended, and the text it read:
    #: the check's findings it gave, which the reading while typing replaces.
    passed: list[dict] | None = None
    passed_of: str | None = None
    waiting: asyncio.Task | None = None


class Editor:
    """What the server knows: its projects, the open documents, and the author's settings."""

    def __init__(self, server: LanguageServer) -> None:
        self.server = server
        self.projects: dict[str, Project] = {}
        self.opened: dict[str, Opened] = {}
        self.while_typing = True
        self.whole_check = True
        self.unprojected: set[str] = set()
        self.can_watch = False
        self.relative_watch = False
        self.can_progress = False
        self.watch_id: str | None = None
        # One reading at a time, off the loop that answers the editor.
        self.reader = concurrent.futures.ThreadPoolExecutor(max_workers=1)

    # ------------------------------------------------------------------ the editor's side

    def initialize(self, params: types.InitializeParams) -> None:
        caps = params.capabilities
        watched = caps.workspace.did_change_watched_files if caps.workspace else None
        self.can_watch = bool(watched and watched.dynamic_registration)
        self.relative_watch = bool(watched and watched.relative_pattern_support)
        self.can_progress = bool(caps.window and caps.window.work_done_progress)
        self._configure(params.initialization_options)

    async def configure(self, params: types.DidChangeConfigurationParams) -> None:
        settings = params.settings if isinstance(params.settings, dict) else {}
        before = self.whole_check
        self._configure(settings.get(SECTION, settings))
        for opened in self.opened.values():
            self.typed_later(opened, at_once=True)
        if before == self.whole_check:
            return
        for project in list(self.projects.values()):
            if self.whole_check:
                self.check(project)
            else:
                self.forget(project)
                await self.reload(project)
        await self.watch()
        if not self.whole_check:
            await self.end_spares()

    def _configure(self, options: object) -> None:
        if not isinstance(options, dict):
            return
        if isinstance(options.get("checkWhileTyping"), bool):
            self.while_typing = options["checkWhileTyping"]
        if isinstance(options.get("wholeCheck"), bool):
            self.whole_check = options["wholeCheck"]

    async def did_open(self, params: types.DidOpenTextDocumentParams) -> None:
        uri = params.text_document.uri
        path = Path(uris.to_fs_path(uri) or "")
        root = self.root_of(path)
        if root is None:
            return
        text = params.text_document.text
        self.opened[key(path)] = Opened(uri, path, root, saved=text, checked=text)
        project = await self.project(root)
        if self.whole_check:
            self.publish(project, path)
        elif (self.unread(project, self.opened[key(path)]) or ("",))[0] == FILE:
            await self.reload(project)  # it may have been made since the project was read
        else:
            self.typed_later(self.opened[key(path)], at_once=True)

    def did_change(self, params: types.DidChangeTextDocumentParams) -> None:
        opened = self.opened.get(key(uris.to_fs_path(params.text_document.uri) or ""))
        if opened is not None:
            self.typed_later(opened)

    async def did_save(self, params: types.DidSaveTextDocumentParams) -> None:
        path = Path(uris.to_fs_path(params.text_document.uri) or "")
        opened = self.opened.get(key(path))
        if opened is not None:
            opened.saved = self.text(opened)
        root = self.root_of(path)
        if root is None:
            return
        project = await self.project(root)
        if not self.whole_check or self.watches(project, path):
            await self.reload(project)
        self.check(project)

    def did_close(self, params: types.DidCloseTextDocumentParams) -> None:
        path = Path(uris.to_fs_path(params.text_document.uri) or "")
        opened = self.opened.pop(key(path), None)
        if opened is None:
            return
        if opened.waiting is not None:
            opened.waiting.cancel()
        project = self.projects.get(key(opened.root))
        if project is not None:
            self.publish(project, path)

    async def files_changed(self, params: types.DidChangeWatchedFilesParams) -> None:
        for change in params.changes:
            path = Path(uris.to_fs_path(change.uri) or "")
            opened = self.opened.get(key(path))
            if opened is not None and disk_text(path) == opened.saved:
                continue  # the editor's own save, which `did_save` checks
            for project in list(self.projects.values()):
                if self.watches(project, path):
                    await self.reload(project)
                    self.check(project)

    async def check_now(self, arguments: list | None) -> None:
        if not self.whole_check:
            self.log("the whole check is left to the front end (`wholeCheck`): none was started")
            return
        given = arguments[0] if arguments else None
        if isinstance(given, str):
            root = self.root_of(Path(uris.to_fs_path(given) or given))
            if root is not None:
                self.check(await self.project(root))
            return
        for project in list(self.projects.values()):
            self.check(project)

    # ------------------------------------------------------------------------ projects

    def root_of(self, path: Path) -> Path | None:
        """The project a file is in, or None: the log says so once for each folder."""
        try:
            return find_root(path.parent)
        except (ContractError, OSError):
            folder = key(path.parent)
            if folder not in self.unprojected:
                self.unprojected.add(folder)
                self.log(f"{path.parent} is in no project: no {PAPER_FILE} above it, so its "
                         "files get no diagnostics")  # fmt: skip
            return None

    async def project(self, root: Path) -> Project:
        """The project at `root`; a project seen for the first time is loaded and checked."""
        found = self.projects.get(key(root))
        if found is not None:
            return found
        project = Project(root)
        project.runs = runs.Runs(lambda: self.run(project), lambda done: self.ran(project, done))
        self.projects[key(root)] = project
        await self.reload(project)
        self.check(project)
        return project

    def watched(self, project: Project) -> list[tuple[Path, str]]:
        """What of a project is watched, each a folder and a pattern in it: what starts a run,
        and where no run of the server's reads the rest again, the rest of what G2's pass
        takes."""
        found = [(project.root, PAPER_FILE)]
        if project.results is not None:
            found.append((project.results, "**/*"))
        if not self.whole_check:
            found.append((project.root, AUTHORS_FILE))
            if project.literature is not None:
                found.append((project.literature, "*"))
        return found

    def watches(self, project: Project, path: Path) -> bool:
        """Whether a change to `path` is one of those `watched` names."""
        for folder, pattern in self.watched(project):
            if pattern == "**/*":
                found = inside(path, folder)
            elif pattern == "*":
                found = key(path.parent) == key(folder)
            else:
                found = key(path) == key(folder / pattern)
            if found:
                return True
        return False

    async def reload(self, project: Project) -> None:
        """What the reading while typing takes from the project, read again now, and the
        watch set again where `paper.yaml` parses."""
        loop = asyncio.get_running_loop()
        project.loading += 1
        try:
            settings = await loop.run_in_executor(self.reader, unsaved.load, project.root)
        except Exception as error:  # noqa: BLE001 - said of each open text, and in the log
            settings = unsaved.Settings(None, None, f"{type(error).__name__}: {error}")
            self.log(f"{project.root}: the project could not be read: {settings.said}")
        finally:
            project.loading -= 1
        project.settings = settings
        named = (settings.results, settings.literature)
        if settings.results is not None and named != (project.results, project.literature):
            project.results, project.literature = named
            await self.watch()
        for opened in self.opened.values():
            if opened.root == project.root:
                self.typed_later(opened, at_once=True)

    async def watch(self) -> None:
        """Ask the editor to say when one of the files `watched` names changes."""
        if not self.can_watch or not self.projects:
            return
        watchers = []
        for project in self.projects.values():
            for base, pattern in self.watched(project):
                glob = (types.RelativePattern(base_uri=uris.from_fs_path(str(base)) or "",
                                              pattern=pattern)
                        if self.relative_watch else f"{base.as_posix()}/{pattern}")  # fmt: skip
                watchers.append(types.FileSystemWatcher(glob_pattern=glob))
        method = types.WORKSPACE_DID_CHANGE_WATCHED_FILES
        if self.watch_id is not None:
            gone = types.Unregistration(id=self.watch_id, method=method)
            await self.server.client_unregister_capability_async(
                types.UnregistrationParams(unregisterations=[gone]))  # fmt: skip
        self.watch_id = f"{NAME}-watch-{uuid.uuid4()}"
        options = types.DidChangeWatchedFilesRegistrationOptions(watchers=watchers)
        added = types.Registration(id=self.watch_id, method=method, register_options=options)
        await self.server.client_register_capability_async(
            types.RegistrationParams(registrations=[added]))  # fmt: skip

    # ---------------------------------------------------------------------- check runs

    def check(self, project: Project) -> None:
        if self.whole_check and project.runs is not None:
            project.runs.ask()

    def forget(self, project: Project) -> None:
        """What the last run found taken away from the files not open: a front end that checks by
        itself says what is found there. An open file is given its reading (`read_typed`)."""
        if project.runs is not None:
            project.runs.forget()
        project.findings = {}
        for k, (path, _uri) in list(project.shown.items()):
            if k not in self.opened:
                self.publish(project, path)

    async def run(self, project: Project) -> runs.Outcome:
        reading = {k: opened.saved for k, opened in self.opened.items()
                   if opened.root == project.root}  # fmt: skip
        project.token = await self.progress_begin(project)
        try:
            warm = await self.spare_for(project)
            outcome = await runs.run_check(project.root, warm=warm)
        except BaseException:
            self.progress_end(project, "the check was stopped")
            raise
        if self.whole_check and project.spare is None:  # used up: the next starts now
            project.spare = await runs.start_spare(project.root)
        return runs.Outcome(outcome.report, outcome.said, outcome.log, read=reading)

    async def spare_for(self, project: Project) -> runs.Spare | None:
        """The spare this run goes in, if one is warm. A run that starts its own process
        starts the next run's spare beside it, where none is waiting."""
        waiting = project.spare
        warm, project.spare = runs.take(waiting)
        if waiting is not None and waiting is not warm and waiting is not project.spare:
            self.log(f"{project.root}: {await runs.ended(waiting)}")
        if warm is None and project.spare is None:
            project.spare = await runs.start_spare(project.root)
        return warm

    async def end_spares(self) -> None:
        """Every project's spare ended, as the server shuts down."""
        for project in self.projects.values():
            waiting, project.spare = project.spare, None
            if waiting is not None:
                await runs.end(waiting)

    async def ran(self, project: Project, outcome: runs.Outcome) -> None:
        """A run's diagnostics shown; where showing them fails, the log says why, and the run's
        progress still ends, so that the next run starts."""
        try:
            await self._ran(project, outcome)
        except Exception as error:  # noqa: BLE001 - said in the log and on the progress
            said = f"its diagnostics could not be shown: {type(error).__name__}: {error}"
            self.log(f"{project.root}: {said}")
            self.progress_end(project, said)

    async def _ran(self, project: Project, outcome: runs.Outcome) -> None:
        if outcome.log:
            self.log(outcome.log)
        if not self.whole_check:  # the front end took the check over while this one ran
            self.progress_end(project, "the check is left to the front end")
            return
        if outcome.report is None:
            said = outcome.said or "the check gave no report"
            self.server.window_show_message(types.ShowMessageParams(
                type=types.MessageType.Error, message=f"manuscript-guard: {said}"))  # fmt: skip
            self.progress_end(project, said)
            return
        summary = runs.summary(outcome.report)
        self.log(f"{project.root}: {summary}")
        for k, text in outcome.read.items():
            if k in self.opened:
                self.opened[k].checked = text
                self.opened[k].passed_of = None  # the pass's findings may differ in this run's
        project.findings = by_file(outcome.report, project.root)
        for k in set(project.findings) | set(project.shown):
            shown = project.shown.get(k)
            path = shown[0] if shown is not None else Path(project.findings[k][0]["_on"])
            self.publish(project, path)
        await self.reload(project)
        self.progress_end(project, summary)

    async def progress_begin(self, project: Project) -> str | None:
        if not self.can_progress:
            return None
        token = f"{NAME}-check-{uuid.uuid4()}"
        try:
            await self.server.work_done_progress.create_async(token)
        except Exception as error:  # noqa: BLE001 - the run goes on without progress
            self.log(f"the editor refused the run's progress: {type(error).__name__}: {error}")
            return None
        self.server.work_done_progress.begin(token, types.WorkDoneProgressBegin(
            title="manuscript-guard check", message=str(project.root)))  # fmt: skip
        return token

    def progress_end(self, project: Project, said: str) -> None:
        """The run's progress ended, with what `check` prints last, once its diagnostics are
        out."""
        token, project.token = project.token, None
        if token is not None:
            self.server.work_done_progress.end(token, types.WorkDoneProgressEnd(message=said))

    # ---------------------------------------------------------- the reading while typing

    def typed_later(self, opened: Opened, *, at_once: bool = False) -> None:
        if opened.waiting is not None:
            opened.waiting.cancel()
        opened.waiting = asyncio.ensure_future(self.read_typed(opened, 0 if at_once else DEBOUNCE))

    async def read_typed(self, opened: Opened, after: float) -> None:
        await asyncio.sleep(after)
        document = self.server.workspace.get_text_document(opened.uri)
        version, text = document.version, document.source
        project = self.projects.get(key(opened.root))
        if project is None or project.loading:
            return  # `reload` has each open text read once the project is
        loaded, unread = self.loaded_for(project, opened), self.unread(project, opened)
        typed = None
        if loaded is not None and not (self.whole_check and text == opened.checked):
            path = loaded.files[key(opened.path)]
            loop = asyncio.get_running_loop()
            checked = opened.checked
            try:
                if self.whole_check and opened.passed_of != checked:
                    opened.passed = await loop.run_in_executor(
                        self.reader, unsaved.read_unsaved, loaded, path, checked)  # fmt: skip
                    opened.passed_of = checked
                typed = await loop.run_in_executor(self.reader, unsaved.read_unsaved, loaded,
                                                   path, text)  # fmt: skip
                unread = unread if typed is not None else _not_the_paper_s(opened.path)
            except Exception as error:  # noqa: BLE001 - a reading that fails leaves the check's
                # findings shown, and says why in the log; the next save's run reads the file.
                unread = FAILED, f"{type(error).__name__}: {error}"
                self.log(f"{opened.path}: the reading while typing failed: {unread[1]}")
        if self.server.workspace.get_text_document(opened.uri).version != version:
            return  # replaced while it was read: the next reading publishes
        opened.typed, opened.typed_version = typed, version
        if not self.whole_check:  # an empty list would say the same of both
            reason, why = unread or (None, None)
            self.server.protocol.notify(READING, {
                "textDocument": {"uri": opened.uri, "version": version},
                "read": unread is None, "reason": reason, "why": why})  # fmt: skip
        self.publish(project, opened.path)

    def loaded_for(self, project: Project, opened: Opened) -> unsaved.Loaded | None:
        """What the reading while typing reads this document with, or None where it does not
        read it (`unread`)."""
        if self.unread(project, opened) is not None:
            return None
        return project.settings.loaded

    def unread(self, project: Project, opened: Opened) -> tuple[str, str] | None:
        """Why the reading while typing does not read this document, for a program and in words,
        or None where it does: the setting is off, `paper.yaml` does not parse or names a stage
        the tool does not know, or the file is none of the paper's text."""
        settings = project.settings
        if not self.while_typing:
            return OFF, "`checkWhileTyping` is off"
        if settings is None or settings.loaded is None:
            return PROJECT, settings.said if settings is not None else "it is not read yet"
        if key(opened.path) in settings.loaded.files:
            return None
        return _not_the_paper_s(opened.path)

    # ------------------------------------------------------- what the text can use

    async def usable(self, uri: str) -> dict:
        """The results and the works the document's text can use, read now, and why there are
        none where the project does not read."""
        path = Path(uris.to_fs_path(uri) or "")
        root = self.root_of(path)
        if root is None:
            return {"results": [], "works": [], "why": f"no {PAPER_FILE} above {path.parent}"}
        loop = asyncio.get_running_loop()
        try:
            listed = await loop.run_in_executor(self.reader, _usable, root, is_latex(path))
        except (ContractError, OSError) as error:
            return {"results": [], "works": [], "why": str(error)}
        return {**listed, "why": None}

    async def offered(self, params: types.CompletionParams) -> types.CompletionList | None:
        """The list wanted where the author types, or None where none is."""
        uri, at = params.text_document.uri, params.position
        lines = lines_of(self.server.workspace.get_text_document(uri).source)
        if at.line >= len(lines):
            return None
        line, latex = lines[at.line], is_latex(Path(uris.to_fs_path(uri) or ""))
        encoding = str(self.server.workspace.position_encoding or UTF16)
        where = offers.place(line, offers.characters(line, at.character, encoding), latex=latex)
        if where is None:
            return None
        listed = await self.usable(uri)
        span = types.Range(*(types.Position(at.line, units(line[:column], encoding))
                             for column in (where.start, where.end)))  # fmt: skip
        found = [as_item(one, span, where) for one in offers.offers(listed, where, latex=latex)]
        return types.CompletionList(is_incomplete=False, items=found)

    # -------------------------------------------------------------------------- showing

    def publish(self, project: Project, path: Path) -> None:
        """The diagnostics of one file of the project, as the editor holds it now."""
        k = key(path)
        found = project.findings.get(k, [])
        opened = self.opened.get(k)
        if opened is not None:
            text = self.text(opened)
            now = lines_of(text)
            if not self.whole_check:
                found = opened.typed or [] if opened.typed_version == self.version(opened) else []
            elif text != opened.checked:
                current = (opened.typed_version == self.version(opened)
                           and opened.passed_of == opened.checked)  # fmt: skip
                typed = opened.typed if current and self.loaded_for(project, opened) else None
                found = edits.merged(found, lines_of(opened.checked), now, typed, opened.passed)
            uri = opened.uri
        else:
            now = lines_of(disk_text(path))
            uri = uris.from_fs_path(str(path)) or path.as_uri()
        encoding = str(self.server.workspace.position_encoding or UTF16)
        marks = [diagnostics.mark(finding, project.root, lambda _path: now, encoding)
                 for finding in found]  # fmt: skip
        before = project.shown.pop(k, None)
        if before is not None and before[1] != uri:
            # The same file under another name, a link's or the editor's: its diagnostics go.
            self.server.text_document_publish_diagnostics(
                types.PublishDiagnosticsParams(uri=before[1], diagnostics=[]))  # fmt: skip
        if marks:
            project.shown[k] = (path, uri)
        self.server.text_document_publish_diagnostics(types.PublishDiagnosticsParams(
            uri=uri, diagnostics=[as_diagnostic(m) for m in marks],
            version=self.version(opened) if opened is not None else None))  # fmt: skip

    def text(self, opened: Opened) -> str:
        return self.server.workspace.get_text_document(opened.uri).source

    def version(self, opened: Opened) -> int | None:
        return self.server.workspace.get_text_document(opened.uri).version

    def log(self, said: str) -> None:
        self.server.window_log_message(types.LogMessageParams(type=types.MessageType.Log,
                                                              message=said))  # fmt: skip


def inside(path: Path, folder: Path) -> bool:
    """Whether `path` is in `folder`, or below it."""
    under, above = key(path), key(folder).rstrip("\\/")
    return under.startswith(above + os.sep)


def disk_text(path: Path) -> str:
    """A file's text as an editor opening it would hold it: no byte-order mark."""
    try:
        return path.read_bytes().decode("utf-8", errors="replace").removeprefix(BOM)
    except OSError:
        return ""


def by_file(report: dict, root: Path) -> dict[str, list[dict]]:
    """A report's findings by the `key` of the file each goes on, each with the path it goes on
    under `_on`."""
    out: dict[str, list[dict]] = {}
    for finding in report.get("findings") or []:
        if not isinstance(finding, dict):
            continue
        path, _named = diagnostics.target(finding, root)
        out.setdefault(key(path), []).append({**finding, "_on": str(path)})
    return out


def _not_the_paper_s(path: Path) -> tuple[str, str]:
    """Why a text is not read that is none of the paper's, for a program and in words."""
    return FILE, f"{path.name} is not one of the files the paper's text is read from"


def is_latex(path: Path) -> bool:
    return path.suffix.lower() == ".tex"


def _usable(root: Path, latex: bool) -> dict:
    from manuscript_guard.usable import usable

    project, _report = load_project(root)
    return usable(project, latex=latex)


def as_item(one: offers.Offer, span: types.Range, where: offers.Place) -> types.CompletionItem:
    kinds = types.CompletionItemKind
    return types.CompletionItem(
        label=one.label,
        label_details=types.CompletionItemLabelDetails(description=one.shown),
        kind=kinds.Value if where.wanted == offers.RESULTS else kinds.Reference,
        detail=one.shown,
        documentation=one.about,
        filter_text=one.searched,
        text_edit=types.TextEdit(range=span, new_text=one.text),
    )


def as_diagnostic(mark: diagnostics.Mark) -> types.Diagnostic:
    start = types.Position(line=mark.span.line, character=mark.span.start)
    end = types.Position(line=mark.span.line, character=mark.span.end)
    return types.Diagnostic(
        range=types.Range(start=start, end=end),
        severity=types.DiagnosticSeverity(mark.severity),
        code=mark.code,
        source=diagnostics.SOURCE,
        message=mark.message,
        data={"key": mark.key, "gate": mark.gate, "route": mark.route},
    )


def build() -> LanguageServer:
    """The server, every handler in place."""
    server = LanguageServer(NAME, __version__)
    editor = Editor(server)

    @server.feature(types.INITIALIZE)
    def initialize(params: types.InitializeParams) -> None:
        editor.initialize(params)

    @server.feature(types.WORKSPACE_DID_CHANGE_CONFIGURATION)
    async def configuration(params: types.DidChangeConfigurationParams) -> None:
        await editor.configure(params)

    # pygls answers `shutdown` itself, once this has run.
    @server.feature(types.SHUTDOWN)
    async def shutdown(*_arguments: object) -> None:
        await editor.end_spares()

    @server.feature(types.TEXT_DOCUMENT_DID_OPEN)
    async def opened(params: types.DidOpenTextDocumentParams) -> None:
        await editor.did_open(params)

    @server.feature(types.TEXT_DOCUMENT_DID_CHANGE)
    def changed(params: types.DidChangeTextDocumentParams) -> None:
        editor.did_change(params)

    @server.feature(types.TEXT_DOCUMENT_DID_SAVE)
    async def saved(params: types.DidSaveTextDocumentParams) -> None:
        await editor.did_save(params)

    @server.feature(types.TEXT_DOCUMENT_DID_CLOSE)
    def closed(params: types.DidCloseTextDocumentParams) -> None:
        editor.did_close(params)

    @server.feature(types.WORKSPACE_DID_CHANGE_WATCHED_FILES)
    async def files(params: types.DidChangeWatchedFilesParams) -> None:
        await editor.files_changed(params)

    @server.feature(types.TEXT_DOCUMENT_COMPLETION,
                    types.CompletionOptions(trigger_characters=list(offers.TRIGGERS)))  # fmt: skip
    async def offered(params: types.CompletionParams) -> types.CompletionList | None:
        return await editor.offered(params)

    @server.feature(USABLE)
    async def usable(params: Any) -> dict:
        return await editor.usable(str(params.textDocument.uri))

    # The first parameter is named `ls`, so that pygls gives the server there and every
    # argument of the command after it: given another, it takes the server for an argument.
    @server.command(CHECK)
    async def check_now(ls: LanguageServer, *arguments: object) -> None:
        await editor.check_now(list(arguments))

    return server
