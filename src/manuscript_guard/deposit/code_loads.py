"""The files of the project a script's code loads, from what `python_code` and `r_code` read.

A Python import is looked for where Python looks: in the script's own folder, in each folder
the code adds to `sys.path`, and, for a project installed or run as a module, at the
project's root and in its `src/`. A module of the standard library is looked for in the first
two only, where a file of that name would stand for it. An R path is looked for from the
project's root, where `verify` runs a script, and then from the script's own folder; in an R
Markdown or Quarto file, which knitr runs from its own folder, the other way round.

Three answers are kept apart, and none is guessed at: a file of the project (`Found`), code
outside it or under a path only this computer has (`Outside`), and what the reading could not
follow (`Unread`).
"""

from __future__ import annotations

import posixpath
import re
import sys
from dataclasses import dataclass, field

from manuscript_guard.gates.software import PYTHON, R, code_of, r_loads
from manuscript_guard.said import say

from .code_places import FOLDER, Load, Tree, absolute, outside
from .python_code import Import, PythonCode, python_code
from .r_code import r_code

_STDLIB = frozenset(sys.stdlib_module_names)
_BUILT_IN = frozenset(sys.builtin_module_names)
#: The suffixes a file's code is read from, as `code_of` knows them.
READ = frozenset({".py", ".r", ".rmd", ".qmd", ".ipynb"})
_KNITTED = frozenset({".rmd", ".qmd"})
#: Where an import is looked for besides the script's folders: for a project run as a module
#: or installed, its root and its `src/`.
PROJECT_FOLDERS = ("", "src")
_DESCRIBED = re.compile(r"^Package:[ \t]*([A-Za-z][A-Za-z0-9.]*)[ \t]*$", re.MULTILINE)


@dataclass(frozen=True)
class Found:
    """A file of the project a script loads: its path from the root, where and how the script
    loads it, and whether the script can do without it."""

    path: str
    by: str
    line: int | None
    verb: str
    optional: bool = False


@dataclass(frozen=True)
class Outside:
    by: str
    line: int | None
    said: str


@dataclass(frozen=True)
class Unread:
    by: str
    line: int | None
    said: str


@dataclass(frozen=True)
class Unplaced:
    """An import found in none of the folders looked in, and of no standard library: another's
    package, unless a file of the project has its name."""

    by: str
    line: int | None
    module: str


@dataclass
class Loaded:
    found: list[Found] = field(default_factory=list)
    outside: list[Outside] = field(default_factory=list)
    unread: list[Unread] = field(default_factory=list)
    unplaced: list[Unplaced] = field(default_factory=list)
    #: The folders an import of the script's is looked for in, for what it imports in turn.
    search: tuple[str, ...] = ()


class Reading:
    """What the scripts of one project load: each script is read once for each set of folders
    its imports are looked for in."""

    def __init__(self, tree: Tree) -> None:
        self.tree = tree
        self.own_package = self._own_package()

    def _own_package(self) -> str | None:
        """The name of the R package the project itself is, as DESCRIPTION gives it."""
        if self.tree.file("DESCRIPTION") is None:
            return None
        try:
            text = (self.tree.root / "DESCRIPTION").read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None
        named = _DESCRIBED.search(text)
        return named.group(1) if named else None

    def read(self, relative: str, search: tuple[str, ...] | None = None) -> Loaded:
        """What the script at `relative` loads. `search` is the folders of the script that
        imports it, where one does."""
        loaded = Loaded()
        try:
            raw = (self.tree.root / relative).read_bytes()
        except OSError:
            return loaded
        for language, code in code_of(relative, raw.decode("utf-8-sig", "replace")).items():
            if language == PYTHON:
                self._python(loaded, relative, python_code(code, relative), search)
            elif language == R:
                self._r(loaded, relative, code)
        if posixpath.splitext(relative)[1].lower() == ".ipynb":
            # A notebook's lines are the JSON's, and not the cells'.
            for kept in (loaded.found, loaded.outside, loaded.unread, loaded.unplaced):
                kept[:] = [type(one)(**{**vars(one), "line": None}) for one in kept]
        return loaded

    # ------------------------------------------------------------------------ a path

    def _path(self, loaded: Loaded, by: str, load: Load, bases: tuple[str, ...]) -> None:
        """The file or files a path leads to."""
        assert load.place is not None
        where = self.tree.candidates(load.place, bases)
        inside = [path for path in where if not outside(path)]
        for path in inside:
            files = self._at(path, load.kind)
            if files:
                loaded.found += [Found(file, by, load.line, load.verb, load.optional)
                                 for file in files]  # fmt: skip
                if absolute(load.place.path) and not load.place.anchored:
                    loaded.outside.append(Outside(by, load.line, say(
                        "{loads} {path}, a path only this computer has", loads=load.verb,
                        path=load.place.path)))  # fmt: skip
                return
        written = inside[0] if load.place.anchored and inside else load.place.path
        if not inside:
            loaded.outside.append(Outside(by, load.line, say(
                "{loads} {path}, which is outside the project", loads=load.verb,
                path=written)))  # fmt: skip
        elif load.kind != "box" or load.place.path.startswith("."):
            loaded.unread.append(Unread(by, load.line, say(
                "{loads} {path}, which is not in the project where it is looked for",
                loads=load.verb, path=written)))  # fmt: skip

    def _at(self, path: str, kind: str) -> list[str]:
        tree = self.tree
        if kind == "file":
            found = tree.file(path)
            return [found] if found else []
        if kind == "box":
            for name in (f"{path}.r", f"{path}.R", f"{path}/__init__.r", f"{path}/__init__.R"):
                found = tree.file(name)
                if found:
                    return [found]
            return []
        folder = tree.folder(path)
        if folder is None:
            return []
        if kind == "package":
            return self._r_package(folder)
        return tree.r_files(folder, deep=kind == "deep")

    def _r_package(self, folder: str) -> list[str]:
        """What an R package's code is made of: its records, its R files and its sources."""
        at = f"{folder}/" if folder else ""
        files = [found for name in ("DESCRIPTION", "NAMESPACE")
                 if (found := self.tree.file(at + name))]  # fmt: skip
        files += self.tree.r_files(f"{at}R")
        files += [f"{at}src/{name}" for name, what in sorted(self.tree.names(f"{at}src").items())
                  if what != FOLDER and name.lower().endswith((".c", ".cpp", ".h", ".f", ".f90"))]
        return files

    # ------------------------------------------------------------------------------ R

    def _r(self, loaded: Loaded, relative: str, text: str) -> None:
        folder = posixpath.dirname(relative)
        knitted = posixpath.splitext(relative)[1].lower() in _KNITTED
        bases = (folder, "") if knitted else ("", folder)
        code = r_code(text)
        loaded.unread += [Unread(relative, line, said) for said, line in code.computed]
        for load in code.files:
            # A box module is looked for from the file that names it, whatever the language
            # runs it from.
            self._path(loaded, relative, load, (folder, "") if load.kind == "box" else bases)
        if self.own_package is None:
            return
        for named in r_loads(text):
            if named.name == self.own_package:
                loaded.found += [Found(file, relative, named.line, say("loads"))
                                 for file in self._r_package("")]  # fmt: skip
                return

    # -------------------------------------------------------------------------- Python

    def _python(self, loaded: Loaded, relative: str, code: PythonCode,
                search: tuple[str, ...] | None) -> None:  # fmt: skip
        folder = posixpath.dirname(relative)
        if not code.parsed:
            loaded.unread.append(Unread(relative, None, say(
                "does not parse as Python here, so what it loads is not read")))  # fmt: skip
        loaded.unread += [Unread(relative, line, said) for said, line in code.computed]
        named = [folder] if search is None else list(search)
        for place, line in code.entries:
            if place is None:
                loaded.unread.append(Unread(relative, line, say(
                    "looks for imports in a folder the code computes")))  # fmt: skip
                continue
            where = [path for path in self.tree.candidates(place, ("",)) if not outside(path)]
            if not where:
                loaded.outside.append(Outside(relative, line, say(
                    "looks for imports in {path}, which is outside the project",
                    path=place.path)))  # fmt: skip
            elif absolute(place.path) and not place.anchored:
                loaded.outside.append(Outside(relative, line, say(
                    "looks for imports in {path}, a path only this computer has",
                    path=place.path)))  # fmt: skip
            for path in where[:1]:
                at = self.tree.folder(path)
                if at is not None and at not in named:
                    named.append(at)
        loaded.search = tuple(named)
        for one in code.imports:
            self._import(loaded, relative, one, named)
        for load in code.files:
            if load.place is None:
                loaded.unread.append(Unread(relative, load.line, say(
                    "{loads} a file by a path the code computes", loads=load.verb)))  # fmt: skip
            else:
                self._path(loaded, relative, load, ("", folder))

    def _import(self, loaded: Loaded, relative: str, one: Import, named: list[str]) -> None:
        if one.level:
            base = posixpath.dirname(relative)
            for _ in range(one.level - 1):
                base = posixpath.dirname(base)
            files = self._module(base, one, regular=False) or []
        else:
            top = one.module[0]
            if top in _BUILT_IN:
                return
            bases = list(named)
            if top not in _STDLIB:
                # The project's root and its `src/`, for a project run as a module or
                # installed; a name Python has itself is not looked for there.
                bases += [base for base in PROJECT_FOLDERS if base not in bases]
            files = next((f for regular in (True, False) for base in bases
                          if (f := self._module(base, one, regular=regular))), [])  # fmt: skip
            if not files and top not in _STDLIB:
                loaded.unplaced.append(Unplaced(relative, one.line, top))
        loaded.found += [Found(file, relative, one.line, say("imports"), one.optional)
                         for file in files]  # fmt: skip

    def _module(self, base: str, one: Import, *, regular: bool) -> list[str] | None:
        """The files an import loads from a folder, or None where the folder does not hold
        it: the module, the `__init__.py` of each package above it, and each name it takes
        that is a module itself. With `regular`, a folder with no `__init__.py` is none."""
        tree, at, files = self.tree, base, []
        for number, part in enumerate(one.module):
            held = tree.names(at)
            here = f"{at}/{part}" if at else part
            if held.get(part) == FOLDER and "__init__.py" in tree.names(here):
                files.append(f"{here}/__init__.py")
            elif f"{part}.py" in held:
                # What follows is the module's own, and no file.
                return [*files, f"{here}.py"]
            elif held.get(part) != FOLDER or (number == 0 and regular):
                return files or None
            at = here
        for name in one.names:
            held = tree.names(at)
            here = f"{at}/{name}" if at else name
            if held.get(name) == FOLDER and "__init__.py" in tree.names(here):
                files.append(f"{here}/__init__.py")
            elif f"{name}.py" in held:
                files.append(f"{here}.py")
        return files or None


__all__ = ["READ", "Found", "Loaded", "Outside", "Reading", "Unplaced", "Unread"]
