"""Derive `src/manuscript_guard/data/finding_patterns.json`: every pattern of what a finding says.

    python tools/finding_patterns.py            # writes the list from the package's source
    python tools/finding_patterns.py --left     # names each place still to be given a pattern
    python tools/finding_patterns.py --plain    # names our words given to `say` as a plain text
    python tools/finding_patterns.py --short    # each pattern of one or two words, and its places

A front end in another language translates a finding by its pattern (`manuscript_guard.said`):
the first argument of each `say(...)` in the source, and, for a message or a hint with no value
in it, its own text. This reads them all from the source, so that a translator has the whole
list and a front end can tell what has no translation yet. The file is never edited by hand.
`tests/test_finding_patterns.py` reads the source again and fails while the file differs.

A message or a hint is what is given as one to `Finding` or `Question`, or to a class or a
function that takes a `code` and a `message` (an item of the audit's report, a gate's own
helper), or to a class made from one of these, each the one its own file defines or imports
with `from` under that name or another (one called through a module imported whole is read by
its name alone), or what `dataclasses.replace` puts in the place of a finding's own, or the
sentence of one of the audit's notes on what it read (`keys.Notice`), read through a
conditional, an `or`, a name bound in the function or the module, a dictionary's values and
what a helper returns. One made any other way, as an f-string, has no pattern: it is counted in
`tests/data/findings_left.json` by its file. This command lowers those counts and never raises
one: a new message is written with `say`.

The list holds the words of the package's own data as well, the fields `shipped.FIELDS` names,
read as the package reads them, and what `said.ours` is given in its own words.

A pattern said in two senses, "high" of a picture and of an interval, is under `senses` too,
with each. A translation is looked up by both there, so every call that says the pattern gives
one, and a pattern said in one sense gives none. `--short` is for reading: a person sees there
whether a short pattern said in two places means one thing.
"""

from __future__ import annotations

import ast
import json
import re
import sys
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parent.parent
SRC = REPO / "src" / "manuscript_guard"
TARGET = SRC / "data" / "finding_patterns.json"
LEFT = REPO / "tests" / "data" / "findings_left.json"

#: What a finding says.
PARTS = ("message", "hint")
#: The functions that take a finding's message or hint and no `code` with it.
ALSO = frozenset({"_note", "_skip_block", "_unresolved"})
#: The class of the audit's notes on what it read, which become its report's findings: the
#: sentence is what it is given first, and what the note is about, its subject, is no part of it.
NOTES: dict[str, dict[str, int | None]] = {"Notice": {"said": 0}}
#: What hands back the sentence it is given with its values reworded alone (`said.reworded`,
#: `said.revalued`), or as an audit says it, whose patterns `package` lists.
REWORDS = frozenset({"reworded", "revalued", "spell", "said_for_an_audit"})
#: How many functions that hand on a word given to `say` are gone through to find it.
HOPS = 2
#: What `dataclasses.replace` takes, by name alone: a finding made again with other words.
REPLACED: dict[str, int | None] = {part: None for part in PARTS}
#: The classes and functions that take a `code` and a `message` and say neither to a person.
NOT = frozenset({"Keyed"})


@dataclass
class Module:
    """One file of the package: its functions and classes by name, with where each takes its
    message and its hint."""

    path: Path
    tree: ast.Module
    takes: dict[str, dict[str, int | None]] = field(default_factory=dict)
    returns: dict[str, list[tuple[ast.expr, ast.AST]]] = field(default_factory=dict)
    #: What each function it can call returns (`Reader._functions`), and the same by place in
    #: a returned tuple, as `finding_codes.bindings` reads them.
    functions: dict[str, list[tuple[ast.expr, ast.AST, Module]]] = field(default_factory=dict)
    #: The package's modules by the name this one gives each: `lookups` for `gates/lookups.py`.
    modules: dict[str, Module] = field(default_factory=dict)
    walk: Any = None
    #: Which of `say` and `ours` are the ones of `manuscript_guard.said`, and no function of
    #: its own.
    says: frozenset[str] = frozenset()
    #: The names it gives `dataclasses.replace`.
    replaces: frozenset[str] = frozenset()
    #: The classes and functions it defines, and the package's module each name it imports is
    #: taken from, with the name it has there: a call is of the one its own file means
    #: (`Reader._takes`).
    defines: frozenset[str] = frozenset()
    sources: dict[str, tuple[Module, str]] = field(default_factory=dict)


@dataclass
class Read:
    """What the source gives: each pattern with the senses it is said in and where, the places
    with none (`file:line part`), and the calls of `say` that cannot be filled in."""

    places: dict[str, dict[str, set[str]]] = field(default_factory=dict)
    left: set[tuple[str, int, str]] = field(default_factory=set)
    wrong: list[str] = field(default_factory=list)
    #: The words of ours given to `say` as a plain text, each with where: `tests/
    #: test_our_words.py` names those that stay so, and why.
    plain: dict[str, set[str]] = field(default_factory=dict)

    def add(self, pattern: str, where: str, sense: str = "") -> None:
        self.places.setdefault(pattern, {}).setdefault(sense, set()).add(where)

    @property
    def patterns(self) -> set[str]:
        return set(self.places)

    def senses(self) -> dict[str, list[str]]:
        """The patterns said in several senses, each with its senses."""
        return {pattern: sorted(said) for pattern, said in sorted(self.places.items())
                if len(said) > 1}  # fmt: skip


def _parameters(node: ast.AST) -> list[str]:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return [a.arg for a in node.args.args if a.arg != "self"]
    return [item.target.id for item in getattr(node, "body", ())
            if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name)]


def _keywords(node: ast.AST) -> list[str]:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return [a.arg for a in node.args.kwonlyargs]
    return []


def _imported(tree: ast.Module, home: str, name: str) -> frozenset[str]:
    """The names a file gives `name` of the module `home`."""
    return frozenset(
        alias.asname or alias.name
        for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.module == home
        for alias in node.names if alias.name == name)  # fmt: skip


def _module(path: Path, codes) -> Module:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    made = Module(path, tree, walk=codes.Walk())
    made.says = frozenset(name for name in ("say", "ours")
                          if name in _imported(tree, "manuscript_guard.said", name))  # fmt: skip
    made.replaces = _imported(tree, "dataclasses", "replace")
    made.defines = frozenset(
        node.name for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)))  # fmt: skip
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        names, more = _parameters(node), _keywords(node)
        every = {*names, *more}
        if "message" in every and ("code" in every or node.name in ALSO) and node.name not in NOT:
            # A helper with `**rest` hands on a hint it does not name (`gates/related.py`).
            rest = getattr(getattr(node, "args", None), "kwarg", None) is not None
            made.takes[node.name] = {part: names.index(part) if part in names else None
                                     for part in PARTS if part in every or rest}  # fmt: skip
        elif node.name in NOTES:
            made.takes[node.name] = NOTES[node.name]
        if not isinstance(node, ast.ClassDef):
            made.returns.setdefault(node.name, []).extend(
                (one.value, node) for one in ast.walk(node)
                if isinstance(one, ast.Return) and one.value is not None)  # fmt: skip
    return made


class Reader:
    """Reads every message and hint of the package, from its source alone."""

    def __init__(self, src: Path = SRC, fields: dict[str, tuple[str, ...]] | None = None) -> None:
        """`fields`: the fields of the files under `data/` that a finding says; the package's
        own (`shipped.FIELDS`) for its own source."""
        import finding_codes

        self.src, self.codes, self.fields = src, finding_codes, fields or {}
        self.modules = [_module(path, finding_codes) for path in sorted(src.rglob("*.py"))]
        self.takes: dict[str, dict[str, int | None]] = {}
        for module in self.modules:
            for name, parts in module.takes.items():
                if not name.startswith("_"):
                    self.takes.setdefault(name, parts)
        #: The function and the module each returned sentence is written in.
        self._homes: dict[ast.expr, tuple[ast.AST, Module]] = {}
        named = {finding_codes._module_of(m.path, src)[0]: m for m in self.modules}
        if "manuscript_guard.said" in named:  # `anded` and `in_turn` are made beside `say`
            named["manuscript_guard.said"].says = frozenset({"say"})
        # A helper imported from a module that imports it, a class made from one made from a
        # finding's: until nothing more is learnt.
        learnt = -1
        while learnt != (learnt := sum(len(module.takes) for module in self.modules)):
            for module in self.modules:
                self._borrow(module, named)
            for module in self.modules:
                self._inherit(module)
        for module in self.modules:
            module.functions = self._functions(module, named)
            for name, held in module.functions.items():
                for value, scope, home in held:
                    for at, part in enumerate(value.elts) if isinstance(value, ast.Tuple) else (
                            (-1, value),):  # fmt: skip
                        module.walk.returns.setdefault(name, {}).setdefault(at, []).append(part)
                        self._homes[part] = scope, home
        self._names: dict[ast.AST, dict[str, list[ast.expr]]] = {}
        self.tops = finding_codes._tops({m.path: m.tree for m in self.modules}, src,
                                        finding_codes.Walk())  # fmt: skip
        self.read = Read()
        #: The calls of each function of the package, by the file that defines it and its name.
        self._calls: dict[tuple[Path, str], list[tuple[ast.Call, ast.AST, Module]]] = {}
        self._read_once: dict[tuple, list[tuple[str, str]]] = {}

    def _borrow(self, module: Module, named: dict[str, Module]) -> None:
        """What a module takes from the package's others by name: a helper, a private one too,
        with where it takes its message, and the modules themselves."""
        where, package = self.codes._module_of(module.path, self.src)
        for node in ast.walk(module.tree):
            if not isinstance(node, ast.ImportFrom):
                continue
            source = self.codes._source_of(node, where, package)
            for alias in node.names:
                name = alias.asname or alias.name
                if source in named:
                    module.sources.setdefault(name, (named[source], alias.name))
                if f"{source}.{alias.name}" in named:
                    module.modules[name] = named[f"{source}.{alias.name}"]
                elif source in named and alias.name in named[source].takes:
                    module.takes.setdefault(name, named[source].takes[alias.name])

    def _inherit(self, module: Module) -> None:
        """A class made from one that takes a message, `Question` from `Finding`, takes it where
        its base does: what a subclass adds comes after."""
        for node in ast.walk(module.tree):
            if not isinstance(node, ast.ClassDef) or node.name in module.takes:
                continue
            for base in node.bases:
                parts = self._takes(ast.Call(func=base, args=[], keywords=[]), module)
                if parts is not None:
                    module.takes[node.name] = parts
                    if not node.name.startswith("_"):
                        self.takes.setdefault(node.name, parts)
                    break

    def _takes(self, call: ast.Call, module: Module) -> dict[str, int | None] | None:
        """Where a call takes a finding's message and hint, or None where it takes none."""
        if _is_replace(call, module):
            return REPLACED
        func, name = call.func, self.codes.called(call) or ""
        if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
            home = module.modules.get(func.value.id)
            if home is not None and name in home.takes:
                return home.takes[name]
            if home is not None and self._own(home, name):
                return None
        if name in module.takes:
            return module.takes[name]
        # A name its own file defines, or imports from the file that defines it, is that one and
        # no other of the package's by that name: `merge.Refusal` takes no message, as
        # `text/latex/mask.Refusal` does.
        if self._own(module, name):
            return None
        return self.takes.get(name)

    def _own(self, module: Module, name: str, depth: int = 0) -> bool:
        """Whether `name` is, in `module`, a class or a function of the package's: defined
        there, or imported from where it is, under another name or through a package that
        imports it in its turn."""
        if name in module.defines:
            return True
        found = module.sources.get(name)
        return found is not None and depth < 8 and self._own(*found, depth + 1)

    def _functions(self, module: Module, named: dict[str, Module]) -> dict:
        """Each function a call in the module can name, its own or one it imports from the
        package, with what it returns, the function's scope and the module it is in."""
        functions = {}
        where, package = self.codes._module_of(module.path, self.src)
        for node in ast.walk(module.tree):
            if isinstance(node, ast.ImportFrom):
                home = named.get(self.codes._source_of(node, where, package))
                for alias in node.names if home else ():
                    if alias.name in home.returns and alias.name != "say":
                        functions[alias.asname or alias.name] = [
                            (v, f, home) for v, f in home.returns[alias.name]]  # fmt: skip
        functions.update({name: [(v, f, module) for v, f in values]
                          for name, values in module.returns.items()})  # fmt: skip
        return functions

    def all(self) -> Read:
        calls = []
        for module in self.modules:
            scopes = [n for n in ast.walk(module.tree)
                      if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]  # fmt: skip
            inner: dict[ast.Call, ast.AST] = {}
            for scope in [module.tree, *scopes]:  # an inner function is walked after its outer
                inner.update((n, scope) for n in ast.walk(scope) if isinstance(n, ast.Call))
            calls += [(call, scope, module) for call, scope in inner.items()]
        for call, scope, module in calls:
            called = self._defined(module, call.func)
            if called is not None:
                self._calls.setdefault(called, []).append((call, scope, module))
        for call, scope, module in calls:
            self._call(call, scope, module)
        self._data()
        self._senses()
        return self.read

    def _defined(self, module: Module, func: ast.expr, depth: int = 0) -> tuple[Path, str] | None:
        """The file that defines what a call names, and its name there: a function of the module,
        one it imports, or a method by its name alone."""
        if isinstance(func, ast.Attribute):
            home = (module.modules.get(func.value.id) if isinstance(func.value, ast.Name)
                    else None) or module  # fmt: skip
            return self._defined(home, ast.Name(func.attr), depth + 1)
        if not isinstance(func, ast.Name) or depth > 8:
            return None
        if func.id in module.defines:
            return module.path, func.id
        found = module.sources.get(func.id)
        return None if found is None else self._defined(found[0], ast.Name(found[1]), depth + 1)

    def _given(self, name: str, scope: ast.AST, module: Module
               ) -> list[tuple[ast.expr, ast.AST, Module]]:  # fmt: skip
        """What each call of the function `scope` gives it as `name`, one of its parameters, and
        what it is where a call gives none."""
        names = _parameters(scope)
        at = names.index(name) if name in names else None
        given = []
        for call, where, home in self._calls.get((module.path, getattr(scope, "name", "")), ()):
            named = [k.value for k in call.keywords if k.arg == name]
            if at is not None and at < len(call.args):
                named.append(call.args[at])
            given += [(one, where, home) for one in named]
        return given

    def _data(self) -> None:
        """The words of the package's data, marked by the loader's own reading of `fields`."""
        import yaml

        from manuscript_guard.shipped import marked, texts_at

        for name, fields in self.fields.items():
            held = yaml.safe_load((self.src / "data" / name).read_text(encoding="utf-8"))
            for one in fields:
                said = texts_at(marked(held, one), one)
                if not said:
                    self.read.wrong.append(f"data/{name}: no text at {one}")
                for text in said:
                    self.read.add(text.pattern, f"data/{name} {one}")

    def _senses(self) -> None:
        """Each pattern said in one sense by every call that gives none, or in several with
        one given by each."""
        for pattern, said in sorted(self.read.places.items()):
            places = {sense: ", ".join(sorted(where)) for sense, where in said.items()}
            if "" in said and len(said) > 1:
                self.read.wrong.append(f"{places['']}: {pattern!r} is said here in no sense, and "
                                       "in one elsewhere")  # fmt: skip
            elif "" not in said and len(said) == 1:
                self.read.wrong.append(f"{places[next(iter(said))]}: {pattern!r} is said in one "
                                       "sense only, which needs no name")  # fmt: skip

    def _call(self, call: ast.Call, scope: ast.AST, module: Module) -> None:
        if _is_say(call, module):
            self._say(call, module)
            self._values(call, scope, module)
        elif _is_say(call, module, "ours") and call.args:
            where = f"{module.path.relative_to(self.src).as_posix()}:{call.lineno}"
            for what, said in self._said(call.args[0], scope, module, through=HOPS):
                if what == "text":  # any other is read where it is made
                    self.read.add(_doubled(said), where)
        takes = self._takes(call, module)
        if takes is None:
            return
        for part, at in takes.items():
            given = [k.value for k in call.keywords if k.arg == part]
            if at is not None and at < len(call.args):
                given.append(call.args[at])
            for value in given:
                for what, said in self._said(value, scope, module):
                    where = module.path.relative_to(self.src).as_posix()
                    if what == "text":
                        self.read.add(_doubled(said), f"{where}:{call.lineno}")
                    elif what == "left":
                        self.read.left.add((where, call.lineno, part))

    def _say(self, call: ast.Call, module: Module) -> None:
        """One call of `say`: its patterns, held to the values it gives."""
        from manuscript_guard.said import PLACE

        where = f"{module.path.relative_to(self.src).as_posix()}:{call.lineno}"
        given = {k.arg for k in call.keywords}
        sense = _joined(call.args[1]) if len(call.args) > 1 else ""
        if sense is None:
            self.read.wrong.append(f"{where}: the sense is put together, not written")
        for value in _sides(call.args[0]) if call.args else ():
            if not (isinstance(value, ast.Constant) and isinstance(value.value, str)):
                self.read.wrong.append(f"{where}: the pattern is put together, not written")
                continue
            pattern = value.value
            self.read.add(pattern, where, sense or "")
            named = {found[1] for found in PLACE.finditer(pattern) if found[1]}
            if "{" in PLACE.sub("", pattern) or "}" in PLACE.sub("", pattern):
                self.read.wrong.append(f"{where}: a brace stands alone, or holds more than a name")
            if None in given or named - given:
                self.read.wrong.append(f"{where}: no value for {sorted(named - given)}")
        every = " ".join(v.value for v in _sides(call.args[0])
                         if isinstance(v, ast.Constant) and isinstance(v.value, str))
        unused = {name for name in given if name and "{" + name + "}" not in every}
        if unused:
            self.read.wrong.append(f"{where}: {sorted(unused)} stands in no pattern")

    def _values(self, call: ast.Call, scope: ast.AST, module: Module) -> None:
        """What a call of `say` is given that holds words written in the source, and no
        pattern: a front end takes them for the author's and shows them in English."""
        for value in (one for k in call.keywords for one in _members(k.value)):
            if isinstance(value, ast.Attribute) and value.attr in PARTS:
                where = f"{module.path.relative_to(self.src).as_posix()}:{call.lineno}"
                self.read.plain.setdefault(ast.unparse(value), set()).add(where)
            for _what, said in self._said(value, scope, module, through=HOPS):
                if _WORDS.search(_CODE.sub(_PUT, said)):
                    where = f"{module.path.relative_to(self.src).as_posix()}:{call.lineno}"
                    self.read.plain.setdefault(said.replace(_PUT, "{}"), set()).add(where)

    def _said(self, value: ast.expr, scope: ast.AST, module: Module, depth: int = 0,
              *, through: int = 0) -> Iterator[tuple[str, str]]:  # fmt: skip
        """What a message can be: `text` with what it says, `left` where it has no pattern,
        with the words of an f-string or a sum; nothing for one made by `say`, or handed on
        from where it was made. `through`: how many times more what a function is handed is
        looked for in the calls of it. A field of a class is not: hundreds of calls give one
        of its name."""
        if depth > 8:
            yield "left", ""
        elif isinstance(value, ast.Constant):
            if isinstance(value.value, str) and value.value:
                yield "text", value.value
        elif isinstance(value, (ast.IfExp, ast.BoolOp)):
            for side in _sides(value):
                yield from self._said(side, scope, module, depth + 1, through=through)
        elif isinstance(value, ast.Name):
            yield from self._name(value, scope, module, depth, through)
        elif isinstance(value, ast.Attribute):
            if value.attr not in PARTS:
                yield "left", ""
        elif isinstance(value, ast.Subscript) and isinstance(value.value, ast.Name):
            for bound in self.tops[module.path].get(value.value.id, ()):
                for one in bound.values if isinstance(bound, ast.Dict) else [bound]:
                    yield from self._said(one, scope, module, depth + 1, through=through)
        elif isinstance(value, ast.Call):
            yield from self._returned(value, scope, module, depth, through)
        else:
            whole = _joined(value)
            yield ("left", _written(value)) if whole is None else ("text", whole)

    def _name(self, value: ast.Name, scope: ast.AST, module: Module, depth: int,
              through: int) -> Iterator[tuple[str, str]]:  # fmt: skip
        if scope not in self._names:
            self._names[scope] = self.codes.bindings(scope, module.walk)
            for node in ast.walk(scope):
                if (isinstance(node, (ast.NamedExpr, ast.AnnAssign)) and node.value is not None
                        and isinstance(node.target, ast.Name)):  # fmt: skip
                    self._names[scope].setdefault(node.target.id, []).append(node.value)
        names = {**self.tops[module.path], **self._names[scope]}
        changed = [n for n in ast.walk(scope) if isinstance(n, ast.AugAssign)
                   and isinstance(n.target, ast.Name) and n.target.id == value.id]  # fmt: skip
        bound = names.get(value.id, [])
        if through and not bound and value.id in (*_parameters(scope), *_keywords(scope)):
            yield from self._once((scope, value.id, through),
                                  self._given(value.id, scope, module), through - 1)
            return
        if changed or (not bound and value.id not in self._handed(scope, module)):
            yield "left", ""
        for one in bound:
            if not (isinstance(one, ast.Name) and one.id == value.id):
                function, home = self._homes.get(one, (scope, module))
                yield from self._said(one, function, home, depth + 1,
                                      through=through if function is scope else 0)

    def _once(self, asked: tuple, given: Sequence[tuple[ast.expr, ast.AST, Module]],
              through: int) -> list[tuple[str, str]]:  # fmt: skip
        """What the expressions `given` for `asked` can say, read once: what a function is
        handed is put in several sentences."""
        if asked not in self._read_once:
            self._read_once[asked] = []  # met again on the way to its own answer
            self._read_once[asked] = [*dict.fromkeys(
                one for value, scope, module in given
                for one in self._said(value, scope, module, 1, through=through))]  # fmt: skip
        return self._read_once[asked]

    def _handed(self, scope: ast.AST, module: Module) -> set[str]:
        """The parts a function is handed by a caller whose own call is read."""
        name = getattr(scope, "name", "")
        return set(module.takes.get(name, ()))

    def _returned(self, value: ast.Call, scope: ast.AST, module: Module, depth: int,
                  through: int) -> Iterator[tuple[str, str]]:  # fmt: skip
        if _is_say(value, module) or _is_say(value, module, "ours"):
            return
        name = self.codes.called(value) or ""
        if name in REWORDS and value.args:
            yield from self._said(value.args[0], scope, module, depth + 1, through=through)
            return
        held = module.functions.get(name, []) if isinstance(value.func, ast.Name) else []
        if not held:
            yield "left", ""
        for returned, function, home in held:
            yield from self._said(returned, function, home, depth + 1)


def _is_replace(call: ast.Call, module: Module) -> bool:
    """Whether a call is of `dataclasses.replace`, and not of a string's own `replace`."""
    func = call.func
    if isinstance(func, ast.Attribute):
        return (func.attr == "replace" and isinstance(func.value, ast.Name)
                and func.value.id == "dataclasses")  # fmt: skip
    return isinstance(func, ast.Name) and func.id in module.replaces


def _is_say(call: ast.Call, module: Module, name: str = "say") -> bool:
    return name in module.says and isinstance(call.func, ast.Name) and call.func.id == name


def _doubled(text: str) -> str:
    from manuscript_guard.said import doubled

    return doubled(text)


def _sides(value: ast.expr) -> list[ast.expr]:
    if isinstance(value, ast.IfExp):
        return [*_sides(value.body), *_sides(value.orelse)]
    if isinstance(value, ast.BoolOp):
        return [side for one in value.values for side in _sides(one)]
    return [value]


#: What stands for a value in an f-string's words (`_written`), and code between backticks.
_PUT = "\N{OBJECT REPLACEMENT CHARACTER}"
_CODE = re.compile(r"`[^`]*`")
#: Two words side by side, or one beside a value: what a sentence has and a file's name, a key
#: or a command does not. A word alone, "double", cannot be told from a key and is not read.
_WORDS = re.compile(rf"\b(?:[A-Za-z]{{2,}}|[Aa]),? [a-z]{{2,}}|[a-z]{{3,}},? {_PUT}"
                    rf"|{_PUT},? [a-z]{{3,}}")  # fmt: skip


def _members(value: ast.expr) -> Iterator[ast.expr]:
    """A value, or each of a list of them, one joined by `said.anded` and the like too."""
    if isinstance(value, (ast.List, ast.Tuple)):
        for one in value.elts:
            yield from _members(one.value if isinstance(one, ast.Starred) else one)
    elif isinstance(value, (ast.ListComp, ast.GeneratorExp)):
        yield from _members(value.elt)
    elif (isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and value.args
          and value.func.id in {"anded", "ored", "in_turn", "list", "sorted", "str"}):  # fmt: skip
        yield from _members(value.args[0])
    else:
        yield value


def _written(value: ast.expr) -> str:
    """The words of an f-string, or of texts added together, each value in them one sign."""
    if isinstance(value, ast.JoinedStr):
        return "".join(str(one.value) if isinstance(one, ast.Constant) else _PUT
                       for one in value.values)  # fmt: skip
    if isinstance(value, ast.BinOp) and isinstance(value.op, ast.Add):
        return _written(value.left) + _written(value.right)
    return value.value if isinstance(value, ast.Constant) and isinstance(value.value, str) \
        else _PUT


def _joined(value: ast.expr) -> str | None:
    """Constants added together, or None where anything else is among them."""
    if isinstance(value, ast.Constant) and isinstance(value.value, str):
        return value.value
    if isinstance(value, ast.BinOp) and isinstance(value.op, ast.Add):
        left, right = _joined(value.left), _joined(value.right)
        return None if left is None or right is None else left + right
    return None


def render(read: Read) -> str:
    """The list, a pattern a line, sorted, so that a change to the source changes its own."""
    about = ("Derived by tools/finding_patterns.py from the package's source. Never edit it by "
             "hand: run that command after a finding's words are changed.")  # fmt: skip
    lines = ",\n".join(json.dumps(one, ensure_ascii=False) for one in sorted(read.patterns))
    senses = ",\n".join(f"{json.dumps(one, ensure_ascii=False)}: "
                        f"{json.dumps(said, ensure_ascii=False)}"
                        for one, said in read.senses().items())  # fmt: skip
    return (f'{{\n"about": {json.dumps(about)},\n"patterns": [\n{lines}\n],\n'
            f'"senses": {{\n{senses}\n}}\n}}\n')  # fmt: skip


def short(read: Read) -> list[str]:
    """Each pattern of one or two words, its values aside, with where it is said."""
    from manuscript_guard.said import PLACE

    return [f"{pattern!r}{f' ({sense})' if sense else ''}: {', '.join(sorted(where))}"
            for pattern, said in sorted(read.places.items())
            if 0 < len([w for w in PLACE.sub(" ", pattern).split() if w[0].isalpha()]) < 3
            for sense, where in sorted(said.items())]  # fmt: skip


def counted(read: Read) -> dict[str, int]:
    """How many messages and hints have no pattern, by file."""
    counts: dict[str, int] = {}
    for where, _line, _part in sorted(read.left):
        counts[where] = counts.get(where, 0) + 1
    return counts


def package() -> Read:
    """What the package's own source and data give, and what an audit makes of a gate's words
    that name paper.yaml, which a paper audited alone does not have."""
    from manuscript_guard.auditing.gates import pattern_for_an_audit
    from manuscript_guard.shipped import FIELDS

    read = Reader(SRC, FIELDS).all()
    for pattern, said in list(read.places.items()):
        audited, _english = pattern_for_an_audit(pattern)
        if audited != pattern:
            for sense, where in said.items():
                for place in where:
                    read.add(audited, f"{place} in an audit", sense)
    return read


def main(argv: list[str]) -> int:
    sys.path[:0] = [str(REPO / "src"), str(REPO / "tools")]
    read = package()
    if argv == ["--plain"]:
        for said, where in sorted(read.plain.items(), key=lambda one: sorted(one[1])):
            print(f"{', '.join(sorted(where))}: {said!r}")
        return 0
    if argv == ["--short"]:
        print("\n".join(short(read)))
        return 0
    if argv == ["--left"]:
        for where, line, part in sorted(read.left):
            print(f"src/manuscript_guard/{where}:{line} {part}")
        return 0
    for said in read.wrong:
        print(said, file=sys.stderr)
    counts = counted(read)
    before = json.loads(LEFT.read_text(encoding="utf-8")) if LEFT.is_file() else counts
    more = {where: n for where, n in counts.items() if n > before.get(where, 0)}
    for where in more:
        print(f"src/manuscript_guard/{where}: {more[where]} messages or hints with no pattern, "
              f"where there were {before.get(where, 0)}: write them with `say` "
              "(manuscript_guard/said.py); `--left` names each", file=sys.stderr)  # fmt: skip
    if read.wrong or more:
        return 1
    TARGET.write_bytes(render(read).encode("utf-8"))
    LEFT.write_bytes((json.dumps(counts, indent=1) + "\n").encode("utf-8"))
    print(f"wrote {TARGET.relative_to(REPO).as_posix()}: {len(read.patterns)} patterns; "
          f"{sum(counts.values())} messages and hints in {len(counts)} files have none yet")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
