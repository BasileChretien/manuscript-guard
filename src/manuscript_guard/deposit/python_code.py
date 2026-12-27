"""What Python code loads of the project's own files, read without running it.

Every import, a function's body included; each folder the code adds to `sys.path`; and each
file it runs or imports by its path (`runpy.run_path`, `spec_from_file_location`,
`exec(open(...).read())`). A path is worked out from literals, `__file__`, `pathlib` and
`os.path`, and from a name the module gives one such value and nothing else. Any other is
said to be one the code computes.

An import the code can do without is said to be optional: one in a `try` whose handler takes
the failed import, in a `with suppress(ImportError)`, or under `if TYPE_CHECKING`.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field

from manuscript_guard.python_source import parsed
from manuscript_guard.said import say

from .code_places import Load, Place, above, joined

#: The handlers that take a failed import.
_TAKES_IMPORT = frozenset({"ImportError", "ModuleNotFoundError", "Exception", "BaseException"})
#: What a parser raises on code it cannot take, or that is nested deeper than it goes.
_UNPARSED = (SyntaxError, ValueError, RecursionError, MemoryError)
#: The calls that hand back the path they are given, as its text or made absolute.
_SAME = frozenset({"str", "fspath", "abspath", "realpath", "normpath", "expanduser", "resolve",
                   "absolute", "as_posix"})  # fmt: skip
#: How deep a path's expression is followed, a name standing for another among it.
_DEEPEST = 30


@dataclass(frozen=True)
class Import:
    """`import a.b` (module `a.b`) or `from a import b` (module `a`, names `b`), and how many
    points a relative one opens with."""

    module: tuple[str, ...]
    line: int
    names: tuple[str, ...] = ()
    level: int = 0
    optional: bool = False


@dataclass
class PythonCode:
    imports: list[Import] = field(default_factory=list)
    #: The folders added to `sys.path`: None for one the code computes.
    entries: list[tuple[Place | None, int]] = field(default_factory=list)
    files: list[Load] = field(default_factory=list)
    #: What the code loads by a name or from a text it computes, and where.
    computed: list[tuple[str, int]] = field(default_factory=list)
    parsed: bool = True


def _last(node: ast.expr) -> str | None:
    """The last name of what is called: `run_path` of `runpy.run_path`."""
    if isinstance(node, ast.Attribute):
        return node.attr
    return node.id if isinstance(node, ast.Name) else None


def _is_sys_path(node: ast.expr) -> bool:
    return isinstance(node, ast.Attribute) and node.attr == "path" and \
        isinstance(node.value, ast.Name) and node.value.id == "sys"  # fmt: skip


def _constants(tree: ast.Module) -> dict[str, ast.expr]:
    """The names the module gives one value, at its top level, and no other anywhere."""
    given: dict[str, ast.expr] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and \
                isinstance(node.targets[0], ast.Name):  # fmt: skip
            given[node.targets[0].id] = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value:
            given[node.target.id] = node.value
    bound: dict[str, int] = {}
    for node in ast.walk(tree):
        names: list[str] = []
        if isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
            names = [node.id]
        elif isinstance(node, ast.arg):
            names = [node.arg]
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names = [node.name]
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [alias.asname or alias.name.split(".")[0] for alias in node.names]
        elif isinstance(node, ast.ExceptHandler) and node.name:
            names = [node.name]
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            names = list(node.names)
        for name in names:
            bound[name] = bound.get(name, 0) + 1
    return {name: value for name, value in given.items() if bound.get(name) == 1}


class _Reader:
    def __init__(self, tree: ast.Module, relative: str) -> None:
        self.relative = relative
        self.names = _constants(tree)
        self.code = PythonCode()

    # ------------------------------------------------------------------ a path's value

    def value(self, node: ast.expr | None, depth: int = 0) -> Place | None:
        """The path an expression gives, or None where the reading cannot say."""
        if node is None or depth > _DEEPEST:
            return None
        if isinstance(node, ast.Constant):
            return Place(node.value) if isinstance(node.value, str) else None
        if isinstance(node, ast.Name):
            if node.id == "__file__":
                return Place(self.relative, anchored=True)
            return self.value(self.names.get(node.id), depth + 1)
        if isinstance(node, ast.JoinedStr):
            return self._text([part.value if isinstance(part, ast.FormattedValue) and
                               part.format_spec is None else part for part in node.values], depth)
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Div, ast.Add)):
            if isinstance(node.op, ast.Add):
                return self._text([node.left, node.right], depth)
            return self._joined([node.left, node.right], depth)
        if isinstance(node, ast.Attribute) and node.attr == "parent":
            held = self.value(node.value, depth + 1)
            return None if held is None else above(held)
        if isinstance(node, ast.Subscript):
            return self._parents(node, depth)
        if isinstance(node, ast.Call):
            return self._called(node, depth)
        return None

    def _text(self, nodes: list[ast.expr], depth: int) -> Place | None:
        parts = [self.value(node, depth + 1) for node in nodes]
        if not parts or any(part is None or (part.anchored and number)
                            for number, part in enumerate(parts)):  # fmt: skip
            return None
        return Place("".join(part.path for part in parts), parts[0].anchored)

    def _joined(self, nodes: list[ast.expr], depth: int) -> Place | None:
        parts = [self.value(node, depth + 1) for node in nodes]
        return None if any(part is None for part in parts) else \
            joined(parts[0], *parts[1:]) if parts else Place("")  # fmt: skip

    def _parents(self, node: ast.Subscript, depth: int) -> Place | None:
        """`x.parents[n]`."""
        held, at = node.value, node.slice
        if not (isinstance(held, ast.Attribute) and held.attr == "parents" and
                isinstance(at, ast.Constant) and isinstance(at.value, int)
                and 0 <= at.value < _DEEPEST):  # fmt: skip
            return None
        place = self.value(held.value, depth + 1)
        for _ in range(at.value + 1):
            place = None if place is None else above(place)
        return place

    def _called(self, node: ast.Call, depth: int) -> Place | None:
        name, args = _last(node.func), list(node.args)
        if any(isinstance(arg, ast.Starred) for arg in args) or node.keywords and \
                name not in ("resolve", "realpath"):  # fmt: skip
            return None
        method = isinstance(node.func, ast.Attribute)
        if name in ("Path", "PurePath", "PosixPath", "WindowsPath", "join"):
            # A string's own `join`, `", ".join(...)`, is no path.
            if name == "join" and not (method and _last(node.func.value) == "path"):
                return None
            return self._joined(args, depth)
        if name == "dirname" and len(args) == 1:
            held = self.value(args[0], depth + 1)
            return None if held is None else above(held)
        if name in ("getcwd", "cwd") and not args:
            return Place("")
        if name == "home" and not args:
            return Place("~")
        if method and name == "joinpath":
            return self._joined([node.func.value, *args], depth)
        if name in _SAME:
            # `os.path.abspath(x)` and `str(x)` are given the path; `x.resolve()` is its own.
            return self.value(args[0] if args else node.func.value if method else None, depth + 1)
        return None

    # -------------------------------------------------------------- what the code loads

    def visit(self, node: ast.AST, optional: bool = False) -> None:
        if isinstance(node, ast.Import):
            self.code.imports += [Import(tuple(alias.name.split(".")), node.lineno,
                                         optional=optional) for alias in node.names]  # fmt: skip
        elif isinstance(node, ast.ImportFrom):
            self.code.imports.append(Import(
                tuple(node.module.split(".")) if node.module else (), node.lineno,
                tuple(alias.name for alias in node.names), node.level, optional))  # fmt: skip
        elif isinstance(node, ast.Call):
            self._call(node, optional)
        elif isinstance(node, (ast.Assign, ast.AugAssign)):
            self._assigned(node)
        if type(node).__name__ in ("Try", "TryStar"):
            self._try(node, optional)
            return
        for child, spared in _parts(node):
            self.visit(child, optional or spared)

    def _try(self, node, optional: bool) -> None:
        taken = any(_takes_import(handler.type) for handler in node.handlers)
        for child in node.body:
            self.visit(child, optional or taken)
        for handler in node.handlers:
            # What a handler imports instead is loaded only where the first is not there.
            for child in handler.body:
                self.visit(child, optional or _takes_import(handler.type))
        for child in [*node.orelse, *node.finalbody]:
            self.visit(child, optional)

    def _call(self, node: ast.Call, optional: bool) -> None:
        name, args = _last(node.func), node.args
        if isinstance(node.func, ast.Attribute) and _is_sys_path(node.func.value):
            if name == "append" and args:
                self._entry(args[0], node.lineno)
            elif name == "insert" and len(args) > 1:
                self._entry(args[1], node.lineno)
            elif name == "extend" and args:
                self._entries(args[0], node.lineno)
        elif name == "addsitedir" and args:
            self._entry(args[0], node.lineno)
        elif name == "run_path" and args:
            self.code.files.append(Load(self.value(args[0]), node.lineno, say("runs"), optional))
        elif name in ("spec_from_file_location", "SourceFileLoader"):
            given = [k.value for k in node.keywords if k.arg in ("location", "path")]
            given = given or list(args[1:2])
            if given:
                self.code.files.append(Load(self.value(given[0]), node.lineno, say("imports"),
                                            optional))  # fmt: skip
        elif name in ("import_module", "__import__", "run_module") and args:
            self._by_name(node, name, args[0], optional)
        elif name == "exec" and isinstance(node.func, ast.Name) and args:
            self._exec(node, args[0], optional)

    def _by_name(self, node: ast.Call, name: str, given: ast.expr, optional: bool) -> None:
        module = given.value if isinstance(given, ast.Constant) else None
        if isinstance(module, str) and module and not module.startswith("."):
            self.code.imports.append(Import(tuple(module.split(".")), node.lineno,
                                            optional=optional))  # fmt: skip
        else:
            self.code.computed.append(
                (say("{call}() of a name the code computes", call=name), node.lineno)
            )

    def _exec(self, node: ast.Call, given: ast.expr, optional: bool) -> None:
        """`exec` of a file's text: `exec(open(p).read())`, `exec(Path(p).read_text())`."""
        if isinstance(given, ast.Constant):
            return
        for inner in ast.walk(given):
            if not isinstance(inner, ast.Call):
                continue
            name = _last(inner.func)
            if name == "open" and isinstance(inner.func, ast.Name) and inner.args:
                found = self.value(inner.args[0])
            elif name in ("read_text", "read_bytes") and isinstance(inner.func, ast.Attribute):
                found = self.value(inner.func.value)
            else:
                continue
            self.code.files.append(Load(found, node.lineno, say("runs"), optional))
            return
        self.code.computed.append((say("exec() of code it computes"), node.lineno))

    def _assigned(self, node: ast.Assign | ast.AugAssign) -> None:
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        for target in targets:
            if isinstance(target, ast.Subscript):
                target = target.value  # noqa: PLW2901 - `sys.path[:0] = [...]`
            if _is_sys_path(target):
                self._entries(node.value, node.lineno)

    def _entries(self, node: ast.expr, line: int) -> None:
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            self._entries(node.left, line)
            self._entries(node.right, line)
        elif isinstance(node, (ast.List, ast.Tuple)):
            for part in node.elts:
                self._entry(part, line)
        elif not _is_sys_path(node):
            self.code.entries.append((None, line))

    def _entry(self, node: ast.expr, line: int) -> None:
        if isinstance(node, ast.Starred):
            self._entries(node.value, line)
        else:
            self.code.entries.append((self.value(node), line))


def _takes_import(caught: ast.expr | None) -> bool:
    if caught is None:
        return True
    named = caught.elts if isinstance(caught, ast.Tuple) else [caught]
    return any(_last(one) in _TAKES_IMPORT for one in named)


def _parts(node: ast.AST) -> list[tuple[ast.AST, bool]]:
    """A node's children, each with whether what it imports can be done without."""
    spared: list[ast.stmt] = []
    if isinstance(node, (ast.With, ast.AsyncWith)):
        for item in node.items:
            held = item.context_expr
            if isinstance(held, ast.Call) and _last(held.func) == "suppress" and \
                    any(_takes_import(arg) for arg in held.args):  # fmt: skip
                spared = node.body
    elif isinstance(node, ast.If) and _last(node.test) == "TYPE_CHECKING":
        spared = node.body
    inside = {id(child) for child in spared}
    return [(child, id(child) in inside) for child in ast.iter_child_nodes(node)]


def python_code(text: str, relative: str) -> PythonCode:
    """What the code of the script at `relative` loads: nothing, and `parsed` false, where
    the Python that reads it cannot parse it."""
    try:
        tree = parsed(text)
        reader = _Reader(tree, relative)
        reader.visit(tree)
    except _UNPARSED:
        return PythonCode(parsed=False)
    return reader.code


__all__ = ["Import", "PythonCode", "python_code"]
