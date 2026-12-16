"""The hook a paper's repository runs from pre-commit: .pre-commit-hooks.yaml at this
repository's root, held to the tool it runs and to docs/github-actions.md, which gives the
lines a paper's .pre-commit-config.yaml needs. pre-commit itself is not a dependency; where it
is installed, its own reader of the file reads it too. The daily update's refusal to start
under pre-commit is in tests/test_doctor_daily.py."""

from __future__ import annotations

import argparse
import re
import shlex
from pathlib import Path

import pytest
import yaml

from manuscript_guard.cli import build_parser

REPO = Path(__file__).resolve().parent.parent
HOOKS = REPO / ".pre-commit-hooks.yaml"
DOCS = REPO / "docs" / "github-actions.md"
SECTION = "Before each commit, with pre-commit"
#: What pre-commit refuses a hook without.
REQUIRED = {"id", "name", "entry", "language"}


def _hooks() -> list[dict]:
    hooks = yaml.safe_load(HOOKS.read_text(encoding="utf-8"))
    assert isinstance(hooks, list) and hooks, "the file is a list of hooks"
    return hooks


def _subcommands() -> dict[str, argparse.ArgumentParser]:
    return next(
        action.choices
        for action in build_parser()._actions  # noqa: SLF001 - argparse offers no other way
        if isinstance(action, argparse._SubParsersAction)  # noqa: SLF001
    )


def _scripts() -> set[str]:
    """The names under `[project.scripts]` in pyproject.toml, read without tomllib, which
    Python 3.10 lacks."""
    text = (REPO / "pyproject.toml").read_text(encoding="utf-8")
    table = text.split("\n[project.scripts]\n", 1)[1].split("\n[", 1)[0]
    return set(re.findall(r"^([\w.-]+) = ", table, flags=re.MULTILINE))


@pytest.mark.parametrize("hook", _hooks(), ids=lambda hook: str(hook.get("id")))
def test_each_hook_runs_a_command_the_tool_has(hook: dict) -> None:
    assert set(hook) >= REQUIRED, f"pre-commit refuses a hook without {REQUIRED - set(hook)}"
    assert hook["language"] == "python", "pre-commit installs this repository's package"
    program, command, *rest = shlex.split(hook["entry"])
    assert program in _scripts(), f"{program} is not a script the package installs"
    assert command in _subcommands(), f"{command} is not a subcommand"
    assert command != "hook", "`hook` is an agent tool's, never an author's"
    # What pre-commit runs, with the arguments a paper's configuration adds, reads as the
    # tool reads its arguments.
    build_parser().parse_args([command, *rest, *hook.get("args", [])])


@pytest.mark.parametrize("hook", _hooks(), ids=lambda hook: str(hook.get("id")))
def test_check_is_given_no_file_names(hook: dict) -> None:
    """`check` takes one folder, the project's, and reads all of it: the files a commit
    changes, handed on, would be read as the folder, or refused as more than one."""
    if shlex.split(hook["entry"])[1] == "check":
        assert hook.get("pass_filenames") is False
        with pytest.raises(SystemExit):
            build_parser().parse_args(["check", "manuscript/main.md", "results/model.json"])


@pytest.mark.parametrize("hook", _hooks(), ids=lambda hook: str(hook.get("id")))
def test_check_runs_on_a_commit_that_only_deletes(hook: dict) -> None:
    """pre-commit hands a hook the files a commit adds, copies, modifies or renames, never
    one it deletes, and skips a hook it has no file for: `git rm` of a result a sentence is
    bound to would be committed unchecked (round 1 of the review of #1098)."""
    if shlex.split(hook["entry"])[1] == "check":
        assert hook.get("always_run") is True


def test_the_ids_are_unique_and_the_page_names_each() -> None:
    ids = [hook["id"] for hook in _hooks()]
    assert len(ids) == len(set(ids))
    # The workflow above the section has an `- id:` of its own, a step's.
    page = DOCS.read_text(encoding="utf-8").split(f"\n## {SECTION}\n", 1)[1].split("\n## ")[0]
    configured = re.findall(r"^\s*- id: ([\w.-]+)$", page, flags=re.MULTILINE)
    assert set(configured) == set(ids), "the page's .pre-commit-config.yaml names every hook"
    assert "repo: https://github.com/BasileChretien/manuscript-guard" in page


def test_pre_commit_reads_the_file_as_written() -> None:
    clientlib = pytest.importorskip("pre_commit.clientlib")
    loaded = clientlib.load_manifest(str(HOOKS))
    assert [hook["id"] for hook in loaded] == [hook["id"] for hook in _hooks()]
