"""Derive `src/manuscript_guard/data/finding_codes.json`: every finding code the package reports.

    python tools/finding_codes.py      # writes the file from the package's source

The package has no list of its codes while it runs: each is a string where a finding is made.
This reads the source instead, and writes what it finds, so that `manuscript-guard serve` can
say which codes there are (`serve.capabilities`) without reading 300 files each time it starts,
which takes half a minute. The file is never edited by hand.
`tests/test_serve.py::test_the_codes_file_is_what_the_source_gives` reads the source again and
fails while the file differs, and its message names this command:
run it after adding, renaming or removing a code, and commit what it writes.

A code is each value given as a finding's `code`, by keyword or by position to a function whose
parameter is `code`, read through a conditional, a name bound in the function or the module, a
place of a tuple a helper returns or a table holds, the keys of a table it is looked up in, or
an f-string; each code the stage policy lists; and the
design rounds' codes made from the review gate's seal. An f-string whose end is not read leaves
its fixed start, as `design-`. So is each code given to an item of the report `audit` or
`compare` prints (`ITEMS`), and one whose code the source does not say is in `unread`. The codes
of `NO_FINDING`'s modules are not read: they are of something else.
`tests/test_guide.py` holds every code read here to a route of `next`.

Beside each code are the gates it is made under, where the call that makes it says: the gate
given to `Finding` or `Question` (first by position, or `gate=`), or to a helper whose
parameter is `gate`, as text or as a name bound to text (`GATE = "G0"`), in the module or in
the module of the package it is imported from; or the gate a helper of the same module makes
its finding under when it is handed the code. A gate the code works out as it runs is not
read, and such a code has no gate here.
"""

from __future__ import annotations

import ast
import functools
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SRC = REPO / "src" / "manuscript_guard"
TARGET = SRC / "data" / "finding_codes.json"

#: What a finding code looks like.
SHAPE = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)+")
#: What one given to a report's item directly may look like: `unreadable` is a code there.
WORD = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*")
#: The fixed start of a code an f-string makes: `f"design-{f.code}"`.
_PREFIX = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*-")
#: What a gate looks like where a finding is made: `G2`, `G8r`, `BUILD`, `audit`, `compare`.
GATE = re.compile(r"G\d+r?|[A-Z][A-Z0-9]*|audit|compare")
#: The functions that make a finding with the gate first and the code second.
MAKERS = ("Finding", "Question")
#: An item of `audit`'s or `compare`'s own report, by where it takes its gate and its code. Other
#: modules have an `Item` of their own: only one that is `REPORT`'s is read.
ITEMS = {"Item": (1, 2)}
REPORT = "manuscript_guard.auditing.report"
#: The modules whose codes are no finding's: `build --json`'s reasons for a document not to be
#: sent, or for a build that stopped, `package --json`'s for one that stopped, `submit --json`'s for
#: what is left to do, `import --json`'s for a document it refuses, `checker --json`'s for why it
#: stopped, and `journal --json`'s for a page or a profile it does not write, each in a list of its
#: own in its schema.
NO_FINDING = frozenset({
    "manuscript_guard.build_told", "manuscript_guard.import_told", "manuscript_guard.journal_told",
    "manuscript_guard.package_told", "manuscript_guard.submit_told",
    "manuscript_guard.checking.told", "manuscript_guard.cli_checker",
})  # fmt: skip


@dataclass
class Walk:
    """What the walk of the source found: the codes, and the prefixes of codes made at run
    time, with where each code-taking function takes its `code`."""

    codes: set[str] = field(default_factory=set)
    prefixes: set[str] = field(default_factory=set)
    positions: dict[str, set[int]] = field(default_factory=lambda: {"Finding": {1}})
    #: What each function returns, by place in a returned tuple (-1 for a bare value).
    returns: dict[str, dict[int, list[ast.expr]]] = field(default_factory=dict)
    #: Where each function takes its `gate`.
    gate_positions: dict[str, set[int]] = field(default_factory=lambda: {
        name: {0} for name in MAKERS})  # fmt: skip
    #: The gates each code is made under, where the source says.
    gates: dict[str, set[str]] = field(default_factory=dict)
    #: What each module binds a name to at its top, by the module's last name and that name:
    #: `by_title.CODES`.
    tops: dict[tuple[str, str], list[ast.expr]] = field(default_factory=dict)
    #: The functions that hand an item of a report a code they are called with, and the names
    #: they take it by.
    handing: dict[str, set[str]] = field(default_factory=dict)
    #: Each item of a report whose code the source does not say where it is made, by its module
    #: and line: none, which `tests/test_guide.py` holds.
    unread: list[str] = field(default_factory=list)

    def like(self) -> Walk:
        """A walk that has found nothing, and follows a name as this one does."""
        return Walk(positions=self.positions, returns=self.returns, tops=self.tops)


@functools.cache
def walked(scope: ast.AST) -> tuple[ast.AST, ...]:
    """Every node under `scope`, itself first: read once, since each function is gone through
    several times. `read_source` empties it, which holds the whole package's source."""
    return tuple(ast.walk(scope))


def strings(value: ast.expr, names: dict[str, list[ast.expr]], walk: Walk,
            depth: int = 0, shape: re.Pattern[str] = SHAPE) -> None:  # fmt: skip
    """Add the codes `value` can be to `walk`: a string, either side of a conditional, a name
    bound to one in the function or the module, a value of a dict a name is bound to, an
    element of a tuple a helper returns, or the fixed start of an f-string."""
    if depth > 6:
        return
    if isinstance(value, ast.IfExp):
        for side in (value.body, value.orelse):
            strings(side, names, walk, depth + 1, shape)
    elif isinstance(value, ast.Constant) and isinstance(value.value, str):
        if shape.fullmatch(value.value):
            walk.codes.add(value.value)
    elif isinstance(value, ast.Subscript):
        for bound in _dicts(value.value, names, walk):
            for held in bound.values:
                strings(held, names, walk, depth + 1, shape)
    elif isinstance(value, ast.Attribute):
        for bound in _of_module(value, walk):
            strings(bound, names, walk, depth + 1, shape)
    elif isinstance(value, ast.JoinedStr) and value.values:
        first = value.values[0]
        fixed = _PREFIX.match(first.value) if isinstance(first, ast.Constant) else None
        ends = _endings(value, names)
        if ends:
            walk.codes |= {first.value + end for end in ends if shape.fullmatch(first.value + end)}
        elif fixed:
            walk.prefixes.add(fixed.group())
    elif isinstance(value, ast.Name):
        for bound in names.get(value.id, ()):
            strings(bound, names, walk, depth + 1, shape)


def _endings(value: ast.JoinedStr, names: dict[str, list[ast.expr]]) -> set[str]:
    """What `how` can be in `f"comment-quote-{how}"`, where each thing it is bound to is text;
    none where one is not, or the f-string is of another make."""
    if len(value.values) != 2 or not isinstance(value.values[0], ast.Constant):
        return set()
    filled = value.values[1]
    name = getattr(filled, "value", None)
    held = names.get(name.id, []) if isinstance(name, ast.Name) else []
    texts = [one.value for one in held
             if isinstance(one, ast.Constant) and isinstance(one.value, str)]
    return set(texts) if len(texts) == len(held) else set()


def _of_module(value: ast.expr, walk: Walk) -> list[ast.expr]:
    """What `module.NAME` is bound to at that module's top."""
    if not (isinstance(value, ast.Attribute) and isinstance(value.value, ast.Name)):
        return []
    return walk.tops.get((value.value.id, value.attr), [])


def _dicts(value: ast.expr, names: dict[str, list[ast.expr]], walk: Walk) -> list[ast.Dict]:
    """The literal dicts `value` can be: by its name, by its name in another module, or as a
    helper returns it."""
    if isinstance(value, ast.Name):
        bound = names.get(value.id, [])
    elif isinstance(value, ast.Call):
        bound = walk.returns.get(called(value) or "", {}).get(-1, [])
    else:
        bound = _of_module(value, walk)
    return [one for one in bound if isinstance(one, ast.Dict)]


def gate_strings(value: ast.expr, names: dict[str, list[ast.expr]], depth: int = 0) -> set[str]:
    """The gates `value` can be: text, either side of a conditional, or a name bound to one."""
    if depth > 6:
        return set()
    if isinstance(value, ast.Constant) and isinstance(value.value, str):
        return {value.value} if GATE.fullmatch(value.value) else set()
    if isinstance(value, ast.IfExp):
        return gate_strings(value.body, names, depth + 1) | gate_strings(
            value.orelse, names, depth + 1
        )
    if isinstance(value, ast.Name):
        found: set[str] = set()
        for bound in names.get(value.id, ()):
            found |= gate_strings(bound, names, depth + 1)
        return found
    return set()


def called(call: ast.expr) -> str | None:
    if not isinstance(call, ast.Call):
        return None
    return getattr(call.func, "id", None) or getattr(call.func, "attr", None)


def bindings(scope: ast.AST, walk: Walk, outside: dict[str, list[ast.expr]] | None = None,
             ) -> dict[str, list[ast.expr]]:  # fmt: skip
    """Each name the scope binds, with what it may be bound to: an assignment, one place of a
    tuple unpacked from a tuple or from a helper's return, one place of the items of a loop
    over a list or tuple, a literal one or one the scope adds to, an item taken from a list the
    scope adds to, a tuple looked up in a dict of `outside`, the module's names, or a key of one
    the name is looked up in."""
    names: dict[str, list[ast.expr]] = {}
    added = _added(scope)

    def bind(target: ast.expr, value: ast.expr) -> None:
        if isinstance(target, ast.Name):
            names.setdefault(target.id, []).append(value)
            for held in walk.returns.get(called(value) or "", {}).get(-1, ()):
                names[target.id].append(held)
            if isinstance(value, ast.Subscript):
                for item in added.get(getattr(value.value, "id", None), ()):
                    bind(target, item)
        elif isinstance(target, (ast.Tuple, ast.List)):
            if isinstance(value, (ast.Tuple, ast.List)) and len(value.elts) == len(target.elts):
                for part, held in zip(target.elts, value.elts, strict=True):
                    bind(part, held)
            for index, part in enumerate(target.elts):
                for held in walk.returns.get(called(value) or "", {}).get(index, ()):
                    bind(part, held)
            if isinstance(value, ast.Subscript):
                for looked in _dicts(value.value, outside or {}, walk):
                    for held in looked.values:
                        if isinstance(held, ast.Tuple):
                            bind(target, held)

    for node in walked(scope):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                bind(target, node.value)
        elif isinstance(node, (ast.For, ast.comprehension)):
            looped = node.iter
            for item in (looped.elts if isinstance(looped, (ast.Tuple, ast.List))
                         else added.get(getattr(looped, "id", None), ())):  # fmt: skip
                bind(node.target, item)
        elif isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Name):
            for held in _dicts(node.value, outside or {}, walk):
                for key in held.keys:
                    if not (isinstance(key, ast.Constant) and not _a_code(key.value)):
                        bind(node.slice, key)
    return names


def _a_code(word: object) -> bool:
    return isinstance(word, str) and SHAPE.fullmatch(word) is not None


def _added(scope: ast.AST) -> dict[str, list[ast.expr]]:
    """What the scope appends to each list it names."""
    added: dict[str, list[ast.expr]] = {}
    for node in walked(scope):
        if (isinstance(node, ast.Call) and node.args and isinstance(node.func, ast.Attribute)
                and node.func.attr == "append" and isinstance(node.func.value, ast.Name)):
            added.setdefault(node.func.value.id, []).append(node.args[0])
    return added


def _fields(tree: ast.AST, walk: Walk) -> None:
    """Where each class with a field `code` is given it, and the code it holds where it is not
    given one."""
    for node in walked(tree):
        if not isinstance(node, ast.ClassDef) or node.name in ITEMS:
            continue
        fields = [part for part in node.body
                  if isinstance(part, ast.AnnAssign) and isinstance(part.target, ast.Name)]
        for index, part in enumerate(fields):
            if part.target.id != "code":
                continue
            walk.positions.setdefault(node.name, set()).add(index)
            if part.value is not None:
                strings(part.value, {}, walk)


def _returns(tree: ast.AST, walk: Walk) -> None:
    """Where each function takes its `code` and its `gate`, and what it returns, by place."""
    for node in walked(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        names = [a.arg for a in node.args.args if a.arg != "self"]
        if "code" in names:
            walk.positions.setdefault(node.name, set()).add(names.index("code"))
        if "gate" in names:
            walk.gate_positions.setdefault(node.name, set()).add(names.index("gate"))
        held = walk.returns.setdefault(node.name, {})
        for returned in walked(node):
            if not isinstance(returned, ast.Return) or returned.value is None:
                continue
            if isinstance(returned.value, ast.Tuple):
                for index, part in enumerate(returned.value.elts):
                    held.setdefault(index, []).append(part)
            else:
                held.setdefault(-1, []).append(returned.value)


def _reports(tree: ast.AST, module: str) -> bool:
    """Whether the module's `Item` is an item of a report."""
    return module == REPORT or any(
        isinstance(node, ast.ImportFrom) and node.module == REPORT
        and any(alias.name in ITEMS for alias in node.names)
        for node in walked(tree))  # fmt: skip


def _item(node: ast.AST) -> tuple[ast.expr, ast.expr] | None:
    """The gate and the code a call gives an item of a report, where it makes one: by place or
    by name, or the call itself for one it does not write out."""
    at = ITEMS.get(called(node) or "")
    if at is None or not isinstance(node, ast.Call):
        return None
    named = {word.arg: word.value for word in node.keywords}
    gate, code = (node.args[place] if place < len(node.args) else named.get(name, node)
                  for place, name in zip(at, ("gate", "code"), strict=True))  # fmt: skip
    return gate, code


def _sides(value: ast.expr, names: dict[str, list[ast.expr]]) -> list[ast.expr]:
    """Each side of a conditional, written there or bound to the name there, or the value where
    it is none."""
    if isinstance(value, ast.IfExp):
        return [*_sides(value.body, {}), *_sides(value.orelse, {})]
    bound = names.get(value.id, []) if isinstance(value, ast.Name) else []
    return [value, *(side for one in bound if isinstance(one, ast.IfExp)
                     for side in _sides(one, {}))]  # fmt: skip


def _items(tree: ast.AST, walk: Walk) -> None:
    """Where a function hands an item of a report one of its own arguments as its code, by any
    name (`_notice`'s `kind`): what it is called with there is a code."""
    for node in walked(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        names = [a.arg for a in node.args.args if a.arg != "self"]
        for inner in walked(node):
            given = _item(inner)
            if given and isinstance(given[1], ast.Name) and given[1].id in names:
                walk.positions.setdefault(node.name, set()).add(names.index(given[1].id))
                walk.handing.setdefault(node.name, set()).add(given[1].id)


def _code_and_gate(node: ast.AST, walk: Walk) -> tuple[list[ast.expr], list[ast.expr]]:
    """What a call gives as a finding's code, and as its gate."""
    if not isinstance(node, ast.Call):
        return [], []
    name = called(node) or ""
    codes = [k.value for k in node.keywords if k.arg == "code"]
    codes += [node.args[i] for i in walk.positions.get(name, ()) if i < len(node.args)]
    gates = [k.value for k in node.keywords if k.arg == "gate"]
    gates += [node.args[i] for i in walk.gate_positions.get(name, ()) if i < len(node.args)]
    return codes, gates


def _helper_gates(
    tree: ast.AST, module: dict[str, list[ast.expr]], walk: Walk
) -> dict[str, set[str]]:
    """For each function of the module that takes a code, the gates it makes a finding under
    when it hands that code on."""
    helpers: dict[str, set[str]] = {}
    for node in walked(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        taken = [a.arg for a in node.args.args if a.arg != "self"]
        handed = {name for index, name in enumerate(taken)
                  if index in walk.positions.get(node.name, ())}  # fmt: skip
        if not handed:
            continue
        names = {**module, **bindings(node, walk)}
        for inner in walked(node):
            codes, gates = _code_and_gate(inner, walk)
            given = _item(inner)
            if given:
                gates, codes = [*gates, given[0]], [*codes, given[1]]
            if any(isinstance(c, ast.Name) and c.id in handed for c in codes):
                for gate in gates:
                    helpers.setdefault(node.name, set()).update(gate_strings(gate, names))
    return helpers


def _read_items(
    tree: ast.AST, module: dict[str, list[ast.expr]], walk: Walk, named: str
) -> None:
    """Add the codes given to a report's items, directly or through a helper that hands them on
    (`_items`), each under the gate its item is given. One read from what was made elsewhere
    (`problem.code`) is read there."""
    functions = [node for node in walked(tree)
                 if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]  # fmt: skip
    inside = {id(inner) for scope in functions for inner in walked(scope)}
    for scope in [*functions, tree]:
        names = {**module, **(bindings(scope, walk, module) if scope is not tree else {})}
        taken = {a.arg for a in scope.args.args} if scope is not tree else set()
        for node in walked(scope):
            if scope is tree and id(node) in inside:
                continue
            given = _item(node)
            if given:
                gates, codes = [given[0]], [given[1]]
            elif called(node) in walk.handing:
                codes, gates = _code_and_gate(node, walk)
                by_name = walk.handing[called(node)] - {"code"}
                codes += [word.value for word in node.keywords if word.arg in by_name]
            else:
                continue
            for code in (side for given in codes for side in _sides(given, names)):
                made = walk.like()
                strings(code, names, made, shape=WORD)
                walk.codes |= made.codes
                walk.prefixes |= made.prefixes
                for one in made.codes:
                    under = walk.gates.setdefault(one, set())
                    for gate in gates:
                        under |= gate_strings(gate, names)
                elsewhere = isinstance(code, ast.Attribute) and code.attr == "code"
                handed = isinstance(code, ast.Name) and code.id in taken
                if not (made.codes or made.prefixes or elsewhere or handed):
                    walk.unread.append(f"{named}:{node.lineno}")


def _module_of(path: Path, src: Path) -> tuple[str, bool]:
    """The dotted name of the package's module at `path`, and whether it is a package."""
    parts = list(path.relative_to(src).with_suffix("").parts)
    package = parts[-1] == "__init__"
    return ".".join([src.name, *(parts[:-1] if package else parts)]), package


def _source_of(node: ast.ImportFrom, module: str, package: bool) -> str:
    """The module an import names, a relative one read from `module`."""
    if not node.level:
        return node.module or ""
    base = module.split(".")
    base = base[: len(base) - node.level + (1 if package else 0)]
    return ".".join([*base, *([node.module] if node.module else [])])


def _tops(trees: dict[Path, ast.Module], src: Path, walk: Walk) -> dict[Path, dict]:
    """Each module's names bound at its top, with those it imports from the package's other
    modules: a name a module imports from one that imports it in turn is followed."""
    own = {}
    for path, tree in trees.items():
        top = ast.Module(body=[n for n in tree.body if isinstance(n, ast.Assign)], type_ignores=[])
        own[path] = bindings(top, walk)
    named = {_module_of(path, src)[0]: path for path in trees}
    walk.tops = {(_module_of(path, src)[0].rpartition(".")[2], name): bound
                 for path, names in own.items() for name, bound in names.items()}
    tops = {path: dict(names) for path, names in own.items()}
    for _ in range(4):
        for path, tree in trees.items():
            module, package = _module_of(path, src)
            for node in walked(tree):
                if not isinstance(node, ast.ImportFrom):
                    continue
                held = tops.get(named.get(_source_of(node, module, package)))
                for alias in node.names if held else ():
                    if alias.name in held and (alias.asname or alias.name) not in own[path]:
                        tops[path][alias.asname or alias.name] = held[alias.name]
    return tops


def read_source(src: Path = SRC) -> Walk:
    """Every code the package reports, with its gates, as far as reading its source says."""
    from manuscript_guard.policy import BINDS_AT

    trees = {
        path: ast.parse(path.read_text(encoding="utf-8")) for path in sorted(src.rglob("*.py"))
        if _module_of(path, src)[0] not in NO_FINDING
    }
    walk = Walk()
    reports = {path for path, tree in trees.items() if _reports(tree, _module_of(path, src)[0])}
    for path, tree in trees.items():
        _returns(tree, walk)
        _fields(tree, walk)
        if path in reports:
            _items(tree, walk)
    tops = _tops(trees, src, walk)
    for path, tree in trees.items():
        module = tops[path]
        if path in reports:
            _read_items(tree, module, walk, _module_of(path, src)[0])
        helpers = _helper_gates(tree, module, walk)
        scopes = [node for node in walked(tree)
                  if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]  # fmt: skip
        for scope in [tree, *scopes]:
            names = {**module, **(bindings(scope, walk, module) if scope is not tree else {})}
            for node in walked(scope):
                if isinstance(node, ast.keyword) and node.arg == "code":
                    strings(node.value, names, walk)
                codes, gates = _code_and_gate(node, walk)
                if not codes:
                    continue
                made = walk.like()
                for code in codes:
                    strings(code, names, made)
                    strings(code, names, walk)
                under: set[str] = set()
                for gate in gates:
                    under |= gate_strings(gate, names)
                under |= helpers.get(called(node) or "", set())
                for code in made.codes:
                    walk.gates.setdefault(code, set()).update(under)
    seal = next(node for node in walked(trees[src / "gates" / "review.py"])
                if isinstance(node, ast.FunctionDef) and node.name == "_check_seal")  # fmt: skip
    sealed = {node.value for node in walked(seal) if isinstance(node, ast.Constant)
              and isinstance(node.value, str) and SHAPE.fullmatch(node.value)}  # fmt: skip
    walk.codes |= set(BINDS_AT) | {f"design-{code}" for code in sealed}
    # A design round's seal is checked by the review gate and reported by the design review's,
    # under its own `GATE` (`gates/design_review.py`).
    design = gate_strings(ast.Name("GATE"), tops[src / "gates" / "design_review.py"])
    for code in sealed:
        walk.gates.setdefault(f"design-{code}", set()).update(design)
    walked.cache_clear()
    return walk


def render(walk: Walk) -> str:
    """The file: one line for each code with its gates, then the starts of codes made at run
    time. Sorted, so that a change to the source changes only its own lines."""
    lines = [
        "{",
        '"about": "Derived by tools/finding_codes.py from the package\'s source. Never edit it '
        'by hand: run that command after a code is added, renamed or removed.",',
        '"codes": {',
    ]
    entries = [
        f"{json.dumps(code)}: {json.dumps(sorted(walk.gates.get(code, ())))}"
        for code in sorted(walk.codes)
    ]
    lines.append(",\n".join(entries))
    lines.append("},")
    lines.append(f'"prefixes": {json.dumps(sorted(walk.prefixes))}')
    lines.append("}")
    return "\n".join(lines) + "\n"


def main() -> int:
    sys.path.insert(0, str(REPO / "src"))
    text = render(read_source())
    TARGET.write_bytes(text.encode("utf-8"))
    codes = json.loads(text)["codes"]
    print(f"wrote {TARGET.relative_to(REPO).as_posix()}: {len(codes)} codes, "
          f"{sum(1 for gates in codes.values() if gates)} with a gate")  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
