"""What the emitter reads in the analysis's own code.

`parameter_read` says whether the value a `parameter(...)` call hands back is read.
`step_code` records what a `with em.step(name):` block runs, and `definition_code` what a
named function or class is: its lines, the functions it calls, and a digest of them read as
code, so that a comment or a blank line changes nothing. `code_at` holds that record to the
same code at a commit. `emit.py` has the emitter, which calls these.
"""

from __future__ import annotations

import ast
import copy
import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from manuscript_guard.python_source import TOO_DEEP, parsed

#: What binds a name: the nearest of these round an assignment is the name's scope.
_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)


#: Written round a call, these hold its value where nothing here follows it.
_DISPLAYS = (ast.Tuple, ast.List, ast.Set, ast.Dict)


def _read_by_name(
    statement: ast.AST, name: str, parents: dict[ast.AST, ast.AST], imported: bool
) -> bool | None:
    """Whether `name`, assigned by `statement`, is read in the scope that binds it.

    None where the name is not that scope's to read: a class keeps it as an attribute, read
    as `Settings.ALPHA` from anywhere, and `global` or `nonlocal` binds it in another scope.
    So does the top level of an `imported` module, whose names other files read as
    `settings.ALPHA`. Each was read as a name nothing reads, and a parameter in use failed
    as unread.
    """
    scope = statement
    while scope in parents and not isinstance(scope, _SCOPES):
        scope = parents[scope]
    if isinstance(scope, ast.ClassDef) or (imported and isinstance(scope, ast.Module)):
        return None
    waiting = list(ast.iter_child_nodes(scope))
    while waiting:
        node = waiting.pop()
        if isinstance(node, (ast.Global, ast.Nonlocal)) and name in node.names:
            return None
        if not isinstance(node, _SCOPES):
            waiting.extend(ast.iter_child_nodes(node))
    return any(
        isinstance(node, ast.Name) and node.id == name and isinstance(node.ctx, ast.Load)
        for node in ast.walk(scope)
    )


def parameter_read(script: Path, line: int, key: str, *, imported: bool = False) -> bool | None:
    """Whether the value `parameter(key, ...)` hands back on `line` of `script` is read.

    False when the call is a statement of its own, or assigns a name that nothing in its
    scope reads. True when a name it assigns is read, or when the call sits inside a larger
    expression, an argument or an operand. None when the script cannot be read or the call
    cannot be found, or when the value goes somewhere this does not follow: an attribute, a
    class's own name, a name declared `global` or `nonlocal`, or a tuple, list, set or
    dictionary written round the call. A name read again is all this establishes.

    `imported` says `script` is not the script the emitter was given but a module that
    script imports. A name at its top level then records nothing either: the importing
    file reads it as the module's attribute. A name inside one of its functions is judged
    there, as anywhere, and a name at the top of the emitter's own script, which nothing
    imports, is unread when nothing in it reads it.
    """
    try:
        tree = parsed(script.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, UnicodeDecodeError, ValueError):
        return None
    parents: dict[ast.AST, ast.AST] = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parents[child] = node
    calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "parameter"
    ]
    named = [
        call
        for call in calls
        if call.args and isinstance(call.args[0], ast.Constant) and call.args[0].value == key
    ]
    if len(named) != 1:
        named = [call for call in calls if call.lineno <= line <= (call.end_lineno or line)]
    if len(named) != 1:
        return None
    call = named[0]
    parent = parents[call]
    if isinstance(parent, ast.Expr):
        return False
    if isinstance(parent, _DISPLAYS):
        return None
    if isinstance(parent, ast.NamedExpr):
        target = parent.target
        if not isinstance(parents[parent], ast.Expr):
            return True
    elif isinstance(parent, (ast.Assign, ast.AnnAssign)) and parent.value is call:
        targets = parent.targets if isinstance(parent, ast.Assign) else [parent.target]
        if len(targets) != 1 or not isinstance(targets[0], ast.Name):
            return None
        target = targets[0]
    else:
        return True
    return _read_by_name(parent, target.id, parents, imported)


#: A step's name, which the Methods bind as `{{method.<name>}}`.
_STEP_NAME = re.compile(r"[a-z][a-z0-9_]*(?:\.[a-z0-9_]+)*")


#: Fields of a node that say nothing about what the code does: how a string was prefixed,
#: a type comment, and whether a name is read or written, which its place already says.
_UNSAID = frozenset({"kind", "type_comment", "ctx"})


def _fields(node: ast.AST) -> list[tuple[str, object]]:
    """The fields of a node that say something, without a function's docstring. Empty ones are
    left out: 3.13 leaves some out of `ast.dump`, which is why the digest is not made of that,
    and a step re-run on another Python would read as changed."""
    said = [(name, value) for name, value in ast.iter_fields(node)
            if name not in _UNSAID and value is not None and value != []]  # fmt: skip
    if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return said
    documented = ast.get_docstring(node, clean=False) is not None
    return [(name, value[1:] if name == "body" and documented else value) for name, value in said]


def _part(value: object) -> object:
    """A node or a list as it is, to be taken apart in its turn, and anything else as JSON."""
    if isinstance(value, (ast.AST, list)):
        return value
    return json.dumps(repr(value)).encode("ascii")


def _taken_apart(item: ast.AST | list) -> list[object]:
    """The JSON of `item` one level down: what is written, in bytes, and between them each node
    and list it holds, still to be taken apart."""
    if isinstance(item, list):
        opens, held, closes = b"[", [[_part(value)] for value in item], b"]"
    else:
        opens, closes = f'["{type(item).__name__}", ['.encode("ascii"), b"]]"
        held = [[f'["{name}", '.encode("ascii"), _part(value), b"]"]
                for name, value in _fields(item)]  # fmt: skip
    parts: list[object] = [opens]
    for at, one in enumerate(held):
        parts += [b", ", *one] if at else one
    return [*parts, closes]


def _digest(code: list) -> str:
    """The digest of `code`, a list of nodes and of lists of them, read as data without their
    positions, so that layout and comments change nothing.

    What is digested is JSON: a node is `[its type, [[field, value], ...]]`, and what is neither
    a node nor a list is its `repr`. Every step a project has recorded was digested from these
    bytes, so they stay as they are. They are written from a list of what is left to write, and
    not by a call for each level, which `json.dumps` makes too: the thousandth term of a sum is a
    thousand levels down, past where Python stops the calls.
    """
    digest = hashlib.sha256()
    left: list[object] = [code]
    while left:
        item = left.pop()
        if isinstance(item, bytes):
            digest.update(item)
        else:
            left += reversed(_taken_apart(item))
    return digest.hexdigest()


def _names_step(node: ast.AST, name: str) -> bool:
    """Whether `node` is a call `<anything>.step(name)` with the name written out."""
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "step"
        and len(node.args) == 1
        and isinstance(node.args[0], ast.Constant)
        and node.args[0].value == name
    )


def step_code(script: Path, line: int, name: str) -> dict | None:
    """What `with em.step(name):` on `line` of `script` runs, as the fragment records it.

    The first and last line of its body; the functions of the script it calls, followed
    through the functions they call; and a digest of the body and those functions read as
    code, so that a comment, a blank line or a re-wrapped call changes nothing. None when
    the script cannot be read or holds no such `with` there.
    """
    try:
        tree = parsed(script.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, UnicodeDecodeError, ValueError):
        return None
    blocks = [
        node
        for node in ast.walk(tree)
        if isinstance(node, (ast.With, ast.AsyncWith))
        and any(_names_step(item.context_expr, name) for item in node.items)
    ]
    if len(blocks) > 1:
        blocks = [
            block
            for block in blocks
            for item in block.items
            if _names_step(item.context_expr, name)
            and item.context_expr.lineno <= line <= (item.context_expr.end_lineno or line)
        ]
    if len(blocks) != 1:
        return None
    body = blocks[0].body
    functions = {
        node.name: node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    follows: set[str] = set()
    waiting: list[list[ast.stmt]] = [body]
    while waiting:
        for node in (n for stmt in waiting.pop() for n in ast.walk(stmt)):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id in functions
                and node.func.id not in follows
            ):
                follows.add(node.func.id)
                waiting.append([functions[node.func.id]])
    record: dict = {
        "lines": [body[0].lineno, body[-1].end_lineno or body[-1].lineno],
        "digest": _digest([body, *(functions[f] for f in sorted(follows))]),
    }
    if follows:
        record["follows"] = sorted(follows)
    return record


#: What `code_step()` names in a file: a function or a class at its top level, or a method or a
#: nested class through the classes that hold it, `Model.fit`.
_QUALNAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*")


_DEFINITIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


def _definition(tree: ast.Module, qualname: str) -> ast.AST | None:
    """The definition `qualname` names, through classes only: a function defined inside another
    function is not reachable by import, and so names no code a reader could find by its name.
    Defined twice in one scope, the later is the one Python binds, and the one returned."""
    scope: list[ast.stmt] = tree.body
    found: ast.AST | None = None
    for part in qualname.split("."):
        if found is not None and not isinstance(found, ast.ClassDef):
            return None
        named = [node for node in scope if isinstance(node, _DEFINITIONS) and node.name == part]
        if not named:
            return None
        found = named[-1]
        scope = found.body
    return found


def _undocumented(node: ast.AST) -> ast.AST:
    """A definition with a class's docstring left out, as `_fields` leaves out a function's:
    rewording what a class is for changes nothing it does."""
    if isinstance(node, ast.ClassDef) and ast.get_docstring(node, clean=False) is not None:
        node = copy.copy(node)
        node.body = node.body[1:]
    return node


def definition_code(source: str, qualname: str) -> dict | None:
    """What `code_step()` records of the definition `qualname` in `source`: its first line
    (its first decorator's) and last; the top-level functions of the file it calls, followed
    through the functions they call, as `step_code` follows a step's; and a digest of it and
    them read as code. None when `source` is no Python or defines no such name."""
    try:
        tree = parsed(source)
    except (SyntaxError, ValueError):
        return None
    node = _definition(tree, qualname)
    if node is None:
        return None
    functions = {
        top.name: top
        for top in tree.body
        if isinstance(top, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    # The definition itself is not one of what it calls: a recursive function would otherwise
    # be counted twice, and a function named in the record as one it follows.
    itself = qualname if "." not in qualname else None
    follows: set[str] = set()
    waiting: list[ast.AST] = [node]
    while waiting:
        for inner in ast.walk(waiting.pop()):
            if (
                isinstance(inner, ast.Call)
                and isinstance(inner.func, ast.Name)
                and inner.func.id in functions
                and inner.func.id != itself
                and inner.func.id not in follows
            ):
                follows.add(inner.func.id)
                waiting.append(functions[inner.func.id])
    decorators = getattr(node, "decorator_list", [])
    record: dict = {
        "lines": [min([node.lineno, *(d.lineno for d in decorators)]),
                  node.end_lineno or node.lineno],
        "digest": _digest([_undocumented(node), *(functions[f] for f in sorted(follows))]),
    }  # fmt: skip
    if follows:
        record["follows"] = sorted(follows)
    return record


def unread(source: str) -> tuple[str, str] | None:
    """Why the code of a file is not read, said after the file's name, and what to do about it;
    None where it is read. `step_code` and `definition_code` give None for that as for code that
    is not there, and an author told that a block is missing looks for one that stands in front
    of them. A byte that is no UTF-8 is a lone surrogate in `source`, as `surrogateescape`
    leaves it: Python runs such a script, and one that begins with a byte order mark."""
    try:
        parsed(source)
    except UnicodeError:
        return "is not in UTF-8", "; save it in UTF-8, without a line that names another encoding"
    except (SyntaxError, ValueError) as exc:
        if source.startswith("\ufeff"):
            return "begins with a byte order mark", "; save it as UTF-8 without one"
        if TOO_DEEP in str(exc):
            return f"is {TOO_DEEP}", "; write its longest expression in several statements"
        return f"is not read as Python: {exc}", ""
    return None


def _git_here(folder: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
    """git run in `folder`, with what it printed and how it exited.

    The repository is the one that holds `folder`, found from it, whatever the environment
    says: a pre-push hook running the tests sets GIT_DIR to its own repository, and the code
    of the file was then compared with a commit of another project. Raises ValueError where git
    cannot be run at all: that is git failing, not the absence of a repository.

    In the C locale, as git is run elsewhere in the package: `code_at` reads "not a git
    repository" from what git says, and git speaking French made the copy `verify` runs refuse
    a step that English records unchecked (the fix round of #564).
    """
    env = {key: value for key, value in os.environ.items()
           if key not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_PREFIX")}  # fmt: skip
    env.update({"LC_ALL": "C", "LANGUAGE": "C"})
    try:
        return subprocess.run(
            ["git", *args], cwd=folder, capture_output=True, timeout=30, check=False, env=env
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError(f"git could not be run in {folder}: {exc}") from None


def _said(done: subprocess.CompletedProcess[bytes]) -> str:
    """What git said when it failed, on one line."""
    said = done.stderr.decode("utf-8", "replace").strip() or f"exit status {done.returncode}"
    return " ".join(said.split())


def _git_failed(done: subprocess.CompletedProcess[bytes], shown: str, at: str) -> ValueError:
    return ValueError(
        f"git could not be asked whether {shown} is the code at {at}: {_said(done)}. Fix git "
        "here and run again; the step is not recorded while its code cannot be held to its commit"
    )


def code_at(file: Path, shown: str, qualname: str, at: str, now: dict) -> tuple[str | None, str]:
    """Hold the code `now` records of `qualname` in `file` to the same code at commit `at`.

    Returns the commit `at` names and "" where the two are the same code. Returns no commit and
    the reason only where there is no repository to ask: git is not on PATH, or git says no
    repository holds the file and no .git is in its folder or above it, as in the copy
    `manuscript-guard verify` runs. Any other failure of git raises ValueError with what git
    said: round 1 of #564 found every failure read as "no repository", so a broken git
    configuration let code edited since `at` be recorded unchecked, and pass. Raises
    ValueError too where the code is not the same, or `at` names nothing: the Methods would
    then show code that is not what produced the results. `shown` is the file as the messages
    name it.
    """
    folder = file.parent
    if shutil.which("git") is None:
        return None, (f"git is not installed here, so whether this is the code at {at} was not "
                      "checked")  # fmt: skip
    prefix = _git_here(folder, "rev-parse", "--show-prefix")
    if prefix.returncode != 0:
        alone = not any((place / ".git").exists() for place in (folder, *folder.parents))
        if alone and "not a git repository" in _said(prefix).lower():
            return None, (f"no git repository holds {shown} here, so whether this is the code at "
                          f"{at} was not checked")  # fmt: skip
        raise _git_failed(prefix, shown, at)
    commit = _git_here(folder, "rev-parse", "--verify", "--quiet", f"{at}^{{commit}}")
    if commit.returncode != 0 and commit.stderr.strip():
        raise _git_failed(commit, shown, at)
    if commit.returncode != 0:
        raise ValueError(
            f"at {at!r} names no commit or tag of the repository that holds {shown}; name the "
            "commit or the results tag whose run produced the results"
        )
    sha = commit.stdout.decode("ascii", "replace").strip()
    inside = prefix.stdout.decode("utf-8", "replace").strip() + file.name
    # Asked first, and apart: a path the commit does not hold is listed as nothing, with git
    # succeeding, so that a failure reading the file is not taken for the file being absent.
    listed = _git_here(folder, "ls-tree", "--full-tree", "--name-only", sha, "--", inside)
    if listed.returncode != 0:
        raise _git_failed(listed, shown, at)
    if not listed.stdout.strip():
        raise ValueError(
            f"{shown} is not in {at} (commit {sha[:12]}), so the code it names did not produce "
            "results at that commit; name the commit the results came from"
        )
    blob = _git_here(folder, "cat-file", "blob", f"{sha}:{inside}")
    if blob.returncode != 0:
        raise _git_failed(blob, shown, at)
    source = blob.stdout.decode("utf-8", "replace")
    then = definition_code(source, qualname)
    if then is None and (why := unread(source)):
        raise ValueError(
            f"{shown} at {at} (commit {sha[:12]}) {why[0]}, so {qualname} cannot be held to the "
            "code that produced the results there"
        )
    if then is None:
        raise ValueError(
            f"{qualname} is not defined in {shown} at {at} (commit {sha[:12]}); the Methods "
            "would point at code that did not produce the results there"
        )
    if then["digest"] != now["digest"]:
        raise ValueError(
            f"{qualname} in {shown} is not the code it was at {at} (commit {sha[:12]}): the "
            "Methods would show code that is not what produced the results. Check out the "
            f"code of {at} for this file, or name the commit that has this code, and run again"
        )
    return sha, ""
