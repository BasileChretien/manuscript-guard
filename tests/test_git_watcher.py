"""No git of the suite waits for a file system monitor (tests/conftest.py, `git_settings`).

With `core.fsmonitor` on for the machine, as Git for Windows' installer offers, the first git
command in a repository starts a watcher and waits for it, now and then for ever: on 28
December 2026 a `git add` in a repository a test had just made held two workers for twenty
minutes. The product's own calls turn it off each by itself, and the tests of that turn it on
in their repository, which must still win over what is set here.
"""

from __future__ import annotations

import ast
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import git_settings

needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
#: A test file that takes git's variables out of the environment by their prefix, as a hook that
#: runs the suite with GIT_DIR set asks for: the name of the suite's settings goes with them.
DROPS = re.compile(r"""["']GIT_["']""")
#: What starts a program, by the name it is called by.
STARTS = {"run", "Popen", "call", "check_call", "check_output"}

#: A program that starts git, as a script of a paper or the tool itself does.
STARTS_GIT = """
import subprocess, sys
sys.stdout.write(subprocess.run(["git", "config", "--type=bool", "core.fsmonitor"],
                                capture_output=True, text=True).stdout)
"""


def _run(root: Path, *command: str, env: dict[str, str] | None = None) -> str:
    done = subprocess.run(command, cwd=root, env=env, capture_output=True, text=True,
                          encoding="utf-8", timeout=60)  # fmt: skip
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def asks_the_watcher(source: str) -> list[int]:
    """The lines of a test file that drops git's variables where git is started and the
    command does not turn the watcher off. A command that is not written out in the call is
    one too: what it says is not read here."""
    found = []
    for call in ast.walk(ast.parse(source)):
        if not (isinstance(call, ast.Call) and getattr(call.func, "attr", "") in STARTS):
            continue
        command = call.args[0] if call.args else None
        if not isinstance(command, ast.List) or isinstance(command.elts[0], ast.Starred):
            found.append(call.lineno)
        elif getattr(command.elts[0], "value", None) == "git":
            said = [getattr(word, "value", None) for word in command.elts]
            if said[1:3] != ["-c", "core.fsmonitor=false"]:
                found.append(call.lineno)
    return found


def test_a_file_that_drops_git_s_variables_turns_the_watcher_off_in_each_command() -> None:
    """On 28 December 2026 a `git add` of tests/test_emit_code_step.py froze again with the
    watcher turned off by variables: its helper starts git without them."""
    here = Path(__file__)
    sources = {path.name: path.read_text(encoding="utf-8")
               for path in here.parent.glob("*.py") if path != here}  # fmt: skip
    dropping = {name: source for name, source in sources.items() if DROPS.search(source)}
    assert dropping, "no test file drops them: this reads nothing"
    asking = {name: lines for name in dropping if (lines := asks_the_watcher(dropping[name]))}
    assert not asking, f"git is started where nothing turns its watcher off: {asking}"


@pytest.mark.parametrize(("call", "asks"), [
    ('subprocess.run(["git", "-c", "core.fsmonitor=false", *args], env=env)', False),
    ('subprocess.run([sys.executable, "-c", CODE], env=env)', False),
    ('subprocess.run(["git", *args], env=env)', True),
    ('subprocess.run(["git", "-c", "user.name=T", *args], env=env)', True),
    ('subprocess.check_output(["git", "add", "-A"])', True),
    ('subprocess.run([*GIT, *args], env=env)', True),
    ("subprocess.run(command, env=env)", True),
])  # fmt: skip
def test_a_git_that_would_ask_the_watcher_is_found(call: str, asks: bool) -> None:
    assert asks_the_watcher(f"import subprocess\n\n{call}\n") == ([3] if asks else [])


@pytest.fixture
def repository(tmp_path: Path) -> Path:
    root = tmp_path / "paper"
    root.mkdir()
    _run(root, "git", "init", "-q")
    return root


@needs_git
@pytest.mark.parametrize("command", [
    ("git", "config", "--type=bool", "core.fsmonitor"),
    (sys.executable, "-c", STARTS_GIT),
], ids=["git", "a program that starts git"])  # fmt: skip
def test_the_watcher_is_off_in_a_repository_a_test_makes(
    repository: Path, command: tuple[str, ...]
) -> None:
    assert _run(repository, *command) == "false"


@needs_git
def test_a_repository_that_turns_the_watcher_on_is_obeyed(repository: Path) -> None:
    """The tests that the product does not ask the watcher turn it on so. Set where it would
    win over the repository (`GIT_CONFIG_COUNT`), they would pass whatever the product did."""
    _run(repository, "git", "config", "core.fsmonitor", ".git/monitor")
    assert _run(repository, "git", "config", "core.fsmonitor") == ".git/monitor"


@needs_git
@pytest.mark.parametrize("where", ["the home folder", "a file the user names"])
def test_the_user_s_own_settings_are_read_and_the_watcher_is_off_all_the_same(
    repository: Path, tmp_path: Path, where: str
) -> None:
    home = tmp_path / "a home"
    home.mkdir()
    own = home / ".gitconfig"
    own.write_text("[core]\n\tfsmonitor = true\n[user]\n\tname = Ada\n", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k not in ("GIT_CONFIG_GLOBAL", "XDG_CONFIG_HOME")}
    env |= {"HOME": str(home), "USERPROFILE": str(home)}
    if where == "a file the user names":
        own = own.rename(tmp_path / "ada's settings")
        env["GIT_CONFIG_GLOBAL"] = str(own)
    assert _run(repository, "git", "config", "user.name", env=env) == "Ada"
    settings = tmp_path / "settings"
    settings.write_text(git_settings(env), encoding="utf-8")
    env["GIT_CONFIG_GLOBAL"] = str(settings)
    assert _run(repository, "git", "config", "user.name", env=env) == "Ada"
    assert _run(repository, "git", "config", "core.fsmonitor", env=env) == "false"


def test_git_runs_with_no_home_folder_to_read() -> None:
    """git stops at a `~` it cannot expand, so none is written where there is no home."""
    if os.name == "nt":
        pytest.skip("git finds the home folder by itself on Windows")
    assert "~" not in git_settings({})
