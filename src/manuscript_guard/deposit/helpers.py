"""The code a packaged script loads from outside `analysis/` and `figures/`, taken into the
package with it, and said where it cannot be.

`package` took those two folders and nothing else, so a script that imported `lib/helpers.py`
was packaged without it: `verify`, which copies the whole project, reproduced every value, and
the package stopped on its first line. Basile, 2026-12-02: a helper goes where git tracks it,
at its own path, as a file of `analysis/` does, and one the package still leaves out refuses
it. What may not go is not taken for being code: a declared input goes by the input's rule, a
link and a file git does not track stay out, and a file of the manuscript's folder goes with
the manuscript only.

What `code_loads` could not follow is said, never guessed: code outside the project is a
warning, and a path the code computes a note, since the run from the package alone
(`verify --package`) is what decides.
"""

from __future__ import annotations

import os
import posixpath
from collections.abc import Iterable
from pathlib import Path

from manuscript_guard.contracts.project import Project
from manuscript_guard.contracts.results import Results
from manuscript_guard.findings import FAIL, INFO, WARN, Finding
from manuscript_guard.gates.software import LIBRARIES
from manuscript_guard.said import say
from manuscript_guard.verify import _is_junction

from .code_loads import READ, Found, Loaded, Reading, Unplaced
from .code_places import Tree
from .counts import GATE

#: How the reason of a file taken for a script's sake begins (`_reason`): the README lists its
#: folder.
WHY = "code that"
#: What a results file says of the script that wrote it, where a script says what it loads.
WRITTEN_BY = say("was written by")


def collect_code(collect, project: Project, results: Results, with_manuscript: bool,
                 withheld_inputs: Iterable[str]) -> list[Finding]:  # fmt: skip
    """Take what the packaged scripts load into `collect` (`plan._Collector`), and say what
    of it stays out."""
    return _Helpers(collect, project, with_manuscript, set(withheld_inputs)).run(results)


class _Helpers:
    def __init__(self, collect, project: Project, with_manuscript: bool,
                 withheld_inputs: set[str]) -> None:  # fmt: skip
        self.collect = collect
        self.root = project.root
        self.with_manuscript = with_manuscript
        self.manuscript = self._from_root(project.path("manuscript"))
        self.build = self._from_root(project.path("build"))
        self.withheld_inputs = {os.path.normcase(path) for path in withheld_inputs}
        self.tree = Tree(project.root)
        self.reading = Reading(self.tree)
        self.findings: list[Finding] = []
        self.said: set[tuple] = set()
        self.unplaced: list[Unplaced] = []

    def _from_root(self, path: Path) -> str | None:
        try:
            return Path(os.path.normpath(path)).relative_to(self.root).as_posix()
        except ValueError:
            return None

    def run(self, results: Results) -> list[Finding]:
        self._writers(results)
        queue: list[tuple[str, tuple[str, ...] | None]] = [
            (path, None) for path in sorted(self.collect.entries) if self._is_script(path)]
        done = set(queue)
        while queue:
            path, search = queue.pop(0)
            loaded = self.reading.read(path, search)
            self._say(loaded)
            for found in loaded.found:
                self._take(found)
                following = (found.path, loaded.search or None)
                if found.path in self.collect.entries and following not in done and \
                        _suffix(found.path) in READ:  # fmt: skip
                    done.add(following)
                    queue.append(following)
        self._placed_elsewhere()
        return self.findings

    def _is_script(self, path: str) -> bool:
        """Whether a packaged file is code that is run: not a declared input, and not the
        manuscript's source."""
        entry = self.collect.entries[path]
        return entry.source is not None and _suffix(path) in READ and not (
            entry.why.startswith("an input") or _under(path, self.manuscript))  # fmt: skip

    def _writers(self, results: Results) -> None:
        """The script each packaged results file names as the one that wrote it, where it is
        kept outside the folders the package takes."""
        from .plan import canonical, inside

        for fragment in sorted(results.fragments, key=lambda f: f.path.name):
            at = self._from_root(fragment.path)
            script = canonical(fragment.generated_by or "")
            # One a site's receipt covers was run where the data are, and is not run here.
            receipted = isinstance((fragment.harvested or {}).get("receipt"), dict)
            if at not in self.collect.entries or not inside(script) or receipted:
                continue
            found = self.tree.file(script)
            if found is not None:
                self._take(Found(found, at, None, WRITTEN_BY))

    # ------------------------------------------------------------------ what is taken

    def _take(self, found: Found) -> None:
        if found.path in self.collect.entries:
            return
        why = self._stays_out(found.path)
        if why is None:
            before = len(self.collect.withheld)
            self.collect.take(self.root / found.path, _reason(found))
            if found.path in self.collect.entries:
                return
            why = self.collect.withheld[-1].why if len(self.collect.withheld) > before else \
                say("a declared input, which goes by its own rule")  # fmt: skip
        self._left_out(found, why)

    def _stays_out(self, path: str) -> str | None:
        """Why a file is not taken for being code: None where it may be."""
        from .plan import LINK

        for held in self.collect.withheld:
            if held.path == path:
                return held.why
        at = self.root
        for part in path.split("/"):
            at = at / part
            if at.is_symlink() or _is_junction(str(at)):
                return LINK
        if _under(path, self.manuscript) and not self.with_manuscript:
            return say("a file of the manuscript's folder, which goes with --with-manuscript")
        if _under(path, self.build):
            return say("a file of the build folder, which is made again")
        return None

    def _left_out(self, found: Found, why: str) -> None:
        key = ("left out", found.by, found.path)
        if key in self.said:
            return
        self.said.add(key)
        if os.path.normcase(found.path) in self.withheld_inputs:
            # Named in INPUTS.md already, with how to obtain it: nothing is unsaid.
            self.findings.append(Finding(
                GATE, "package-code-withheld",
                say("{loads}, an input the package withholds: the script cannot be run from the "
                    "package alone", loads=_sentence(found)),
                INFO, self.root / found.by, found.line,
                hint="list it in package.share where it may be shared"))  # fmt: skip
            return
        severity = WARN if found.optional else FAIL
        self.findings.append(Finding(
            GATE, "package-code-left-out",
            say("{loads}, which the package leaves out ({why}), and the script may do without it"
                if found.optional else "{loads}, which the package leaves out ({why})",
                loads=_sentence(found), why=why), severity, self.root / found.by, found.line,
            hint="commit the file, or move it beside the scripts; where it may not be shared, "
            "declare it an input of the script and say in package.request how to obtain "
            "it"))  # fmt: skip

    # ------------------------------------------------------------------- what is said

    def _say(self, loaded: Loaded) -> None:
        self.unplaced += loaded.unplaced
        for one in loaded.outside:
            self._once(("outside", one.by, one.said), Finding(
                GATE, "package-code-outside",
                say("{script} {loads}: the package does not hold it", script=one.by,
                    loads=one.said), WARN, self.root / one.by, one.line,
                hint="keep the code in the project, and name it by a path from there"))  # fmt: skip
        for one in loaded.unread:
            self._once(("unread", one.by, one.line, one.said), Finding(
                GATE, "package-code-unread",
                say("{script} {loads}: whether the package holds what it loads is not known",
                    script=one.by, loads=one.said), INFO, self.root / one.by, one.line,
                hint="`manuscript-guard verify --package`, given the package, runs "
                "it"))  # fmt: skip

    def _once(self, key: tuple, finding: Finding) -> None:
        if key not in self.said:
            self.said.add(key)
            self.findings.append(finding)

    def _placed_elsewhere(self) -> None:
        """An import found nowhere it is looked for, where a file of the project that the
        package leaves out has its name: said, and not taken for it."""
        if not self.unplaced:
            return
        named = self._modules()
        packaged = {os.path.normcase(path) for path in self.collect.entries}
        for one in self.unplaced:
            # As git lists them, in the case the system compares names in.
            paths = [self.tree.file(path) or path
                     for path in named.get(os.path.normcase(one.module), [])]  # fmt: skip
            if not paths or any(os.path.normcase(path) in packaged for path in paths):
                continue
            self._once(("unplaced", one.by, one.module), Finding(
                GATE, "package-code-unread",
                say("{script} imports {module}, which no folder it is known to look in holds, and "
                    "{file}, which the package leaves out, has that name", script=one.by,
                    module=one.module, file=paths[0]), INFO, self.root / one.by, one.line,
                hint="where the script loads that file, add its folder to sys.path in the "
                "script, by its path from the project"))  # fmt: skip

    def _modules(self) -> dict[str, list[str]]:
        """The project's Python modules by the name an import gives them: those git tracks,
        or outside a repository those on the disk, an installed library's aside."""
        tracked = self.collect.tracked
        paths = [path.replace("\\", "/") for path in tracked] if tracked is not None \
            else self._on_disk()  # fmt: skip
        named: dict[str, list[str]] = {}
        for path in sorted(paths):
            folder, name = posixpath.split(path)
            if not name.endswith(".py"):
                continue
            module = posixpath.basename(folder) if name == "__init__.py" else name[:-3]
            if module:
                named.setdefault(os.path.normcase(module), []).append(path)
        return named

    def _on_disk(self) -> list[str]:
        out = []
        build = self.root / (self.build or "build")
        for here, folders, files in os.walk(self.root):
            folders[:] = [name for name in folders if not name.startswith(".")
                          and name not in LIBRARIES and Path(here) / name != build]  # fmt: skip
            out += [(Path(here) / file).relative_to(self.root).as_posix() for file in files]
        return out


def _suffix(path: str) -> str:
    return posixpath.splitext(path)[1].lower()


def _under(path: str, folder: str | None) -> bool:
    return bool(folder) and folder != "." and (path == folder or path.startswith(f"{folder}/"))


def _sentence(found: Found) -> str:
    if found.verb == WRITTEN_BY:
        return say("{results} was written by {script}", results=found.by, script=found.path)
    return say("{script} {loads} {file}", script=found.by, loads=found.verb, file=found.path)


def _reason(found: Found) -> str:
    """Why a file is taken for a script's sake: it begins as `WHY` does."""
    if found.verb == WRITTEN_BY:
        return say("code that {results} was written by", results=found.by)
    return say("code that {script} {loads}", script=found.by, loads=found.verb)


__all__ = ["WHY", "collect_code"]
