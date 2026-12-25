"""A command that reads the paper contacts no computer the paper names.

On Windows, looking whether `//computer/share` is there signs in to that computer, and gives it
what it needs to try the person's password. A paper can come from somebody else, and its
`paper.yaml` with it: opening its folder is enough for the hooks and the editor to read that.
"""

from __future__ import annotations

import builtins
import io
import json
import os
import sys
from pathlib import Path, PureWindowsPath

import pytest

from manuscript_guard import hooks
from manuscript_guard.cli import main
from manuscript_guard.contracts import ContractError, load_paths, load_project
from manuscript_guard.contracts.project import DEFAULT_PATHS, other_computer

COMPUTER = "computer.invalid"

#: How a folder of another computer is written: either slash, and by Windows' other names for one.
SHARED = [f"//{COMPUTER}/share", rf"\\{COMPUTER}\share", rf"/\{COMPUTER}/share",
          rf"\\?\UNC\{COMPUTER}\share", f"//./UNC/{COMPUTER}/share"]  # fmt: skip


@pytest.fixture
def contacts(monkeypatch) -> list[str]:
    """Each time the disk is asked for something on `COMPUTER`. It is never let through."""
    asked: list[str] = []

    def watched(name: str, as_it_was):
        def look(*args, **kwargs):
            given = [os.fspath(one) for one in args[:2] if isinstance(one, (str, os.PathLike))]
            if any(COMPUTER in str(one) for one in given):
                asked.append(name)
                raise FileNotFoundError(f"{name} of {given}")
            return as_it_was(*args, **kwargs)

        return look

    for name in ("stat", "lstat", "open", "scandir", "listdir", "mkdir", "readlink", "access"):
        monkeypatch.setattr(os, name, watched(name, getattr(os, name)))
    for name in ("realpath", "exists", "isdir", "isfile", "lexists"):
        monkeypatch.setattr(os.path, name, watched(name, getattr(os.path, name)))
    for name in ("resolve", "stat", "lstat", "exists", "is_dir", "is_file", "is_symlink", "open",
                 "iterdir", "glob", "rglob", "mkdir", "read_text", "read_bytes"):  # fmt: skip
        monkeypatch.setattr(Path, name, watched(name, getattr(Path, name)))
    monkeypatch.setattr(builtins, "open", watched("open", builtins.open))
    monkeypatch.setattr(io, "open", builtins.open)
    return asked


def _with_paths(project: Path, folder: str, where: str) -> None:
    paper = project / "paper.yaml"
    said = json.dumps({folder: where})
    paper.write_text(f"{paper.read_text(encoding='utf-8')}paths: {said}\n", encoding="utf-8")


def test_the_watch_sees_a_look_at_another_computer(contacts: list[str]) -> None:
    for look in (Path(SHARED[0]).is_dir, Path(SHARED[0]).read_text, lambda: os.stat(SHARED[1])):
        with pytest.raises(FileNotFoundError):
            look()
    assert len(contacts) == 3


@pytest.mark.parametrize("folder", sorted(DEFAULT_PATHS))
def test_a_folder_on_another_computer_is_refused_and_not_looked_for(
    project: Path, contacts: list[str], capsys, folder: str
) -> None:
    _with_paths(project, folder, SHARED[0])
    capsys.readouterr()
    assert main(["check", str(project)]) == 2
    captured = capsys.readouterr()
    said = f"`paths.{folder}` names a folder on another computer ({SHARED[0]})"
    assert captured.out == "" and said in captured.err
    assert f"`{folder}: Z:/{folder}`" in captured.err  # what to do instead
    assert main(["next", str(project), "--json"]) == 0
    read = json.loads(capsys.readouterr().out)["project"]
    assert read["kind"] == "unreadable" and said in read["error"]
    assert contacts == []


@pytest.mark.parametrize("folder", ["analysis", "manuscript"])
@pytest.mark.parametrize(
    "command",
    [["doctor"], ["setup", "questions"], ["setup", "apply", "--dry-run"], ["setup", "apply"],
     ["explain", "manuscript/main.md"], ["verify"], ["build", "--offline"]],
    ids=" ".join,
)  # fmt: skip
def test_no_other_command_looks_for_it(
    project: Path, contacts: list[str], capsys, command: list[str], folder: str
) -> None:
    _with_paths(project, folder, SHARED[0])
    # A title answered, and none in paper.yaml yet: `setup` looks for the manuscript's header.
    (project / "design" / "setup.yaml").write_text(
        "schema: manuscript-guard/setup/1\ntitle: A title\n", encoding="utf-8")  # fmt: skip
    with pytest.MonkeyPatch.context() as there:
        there.chdir(project)
        main(command)
    assert contacts == [], capsys.readouterr()


@pytest.mark.parametrize("event", ["session-start", "guard-write", "after-edit", "stop"])
def test_no_hook_looks_for_it(
    project: Path, contacts: list[str], monkeypatch, capsys, event: str
) -> None:
    """They run when the folder is opened, before the person has asked for anything."""
    for folder in ("results", "manuscript"):
        _with_paths(project, folder, SHARED[0])
        given = {"cwd": str(project), "tool_name": "Edit", "tool_input": {
            "file_path": str(project / "manuscript" / "main.md"), "old_string": "a",
            "new_string": "b"}}  # fmt: skip
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(given)))
        hooks.main([event])
        assert contacts == [], capsys.readouterr()


def test_the_hooks_read_the_other_folders_and_say_why_check_stops(project: Path) -> None:
    paper = project / "paper.yaml"
    paths = f"paths: {{results: '{SHARED[0]}', build: out}}\n"
    paper.write_text(paper.read_text(encoding="utf-8") + paths, encoding="utf-8")
    read, said = load_paths(project)
    assert read.path("results") == project.resolve() / "results"
    assert read.path("build") == project.resolve() / "out"
    assert said is not None and said.startswith("paper.yaml: `paths.results` names a folder on")


@pytest.mark.parametrize("where", SHARED)
def test_it_is_refused_however_it_is_written(
    project: Path, contacts: list[str], where: str
) -> None:
    _with_paths(project, "results", where)
    with pytest.raises(ContractError, match="names a folder on another computer"):
        load_project(project)
    assert contacts == []


@pytest.mark.parametrize("where", ["out", "../shared/results", "a//b", "/srv/results", "Z:/results",
                                   r"Z:\results", "./results/"])  # fmt: skip
def test_a_folder_of_this_computer_is_read_as_before(project: Path, where: str) -> None:
    """A drive letter too: the person gave it to the share, on this computer."""
    _with_paths(project, "results", where)
    assert load_project(project)[0].path("results") == project.resolve() / where


@pytest.mark.parametrize(
    ("root", "folder", "other"),
    [
        (r"\\nas\lab\paper", r"\\nas\lab\results", False),
        (r"\\nas\lab\paper", "//NAS/data/results", False),
        (r"\\nas\lab\paper", "//nas2/lab/results", True),
        (r"\\nas\lab\paper", "//nas@80/lab/results", True),
        (r"C:\paper", "//nas/lab/results", True),
        (r"\\?\C:\paper", r"\\?\UNC\nas\lab", True),
        (r"\\.\C:\paper", r"\\.\UNC\nas\lab", True),
    ],
)
def test_the_computer_the_paper_is_on_is_not_another(root: str, folder: str, other: bool) -> None:
    """A paper kept on a laboratory's shared drive is read there already."""
    assert other_computer(folder, PureWindowsPath(root)) is other


def test_related_take_reads_no_results_folder_on_another_computer() -> None:
    """The earlier paper it copies from names its results folder in a `paper.yaml` too."""
    from manuscript_guard.literature.related import _results_dir

    def folder(where: str, source: str) -> str:
        paper = json.dumps({"paths": {"results": where}}).encode()
        return _results_dir(paper, PureWindowsPath(source))

    for where in SHARED:
        kept = folder(where, r"C:\old")
        assert not PureWindowsPath(kept).anchor and COMPUTER in kept
    assert folder(r"\\nas\lab\results", r"\\nas\lab\old") == r"\\nas\lab\results"
    assert folder("output/", r"C:\old") == "output"


def test_a_package_on_another_computer_is_not_taken_for_the_paper_s_own(project: Path) -> None:
    """`verify --package` runs its code. The hook asks the author but for the project's own."""
    given = {"cwd": str(project)}
    command = "manuscript-guard verify --package {}/package/p"
    _with_paths(project, "build", "out")
    assert hooks._runs_a_package(command.format("out"), given) is None
    paper = project / "paper.yaml"
    paper.write_text(paper.read_text(encoding="utf-8").replace('"out"', f'"{SHARED[0]}"'),
                     encoding="utf-8")  # fmt: skip
    assert hooks._runs_a_package(command.format(SHARED[0]), given) is not None


def test_setup_says_why_it_stops(project: Path, capsys) -> None:
    _with_paths(project, "manuscript", SHARED[0])
    capsys.readouterr()
    assert main(["setup", "questions", str(project)]) == 2
    assert "paper.yaml: `paths.manuscript` names a folder on another" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("file", "written", "instead"),
    [
        ("literature/ledger.yaml", "source_file: sources/", "source_file: {}/"),
        ("results/01_disproportionality.json", '"generated_by": "', '"generated_by": "{}/'),
        ("results/01_disproportionality.json", '"path": "data/reports.csv"',
         '"path": "{}/reports.csv"'),
        ("paper.yaml", "target_journal: demo-journal", "target_journal: '{}/demo-journal'"),
        ("paper.yaml", "reporting_guideline:", "reporting_guideline: ['{}/STROBE']\nx-was:"),
        ("manuscript/main.md", "# Introduction",
         rf"![A figure.](\\\\{COMPUTER}\\share\\x.png)" "\n\n# Introduction"),
    ],
    ids=["ledger", "script", "input", "journal", "guideline", "image"],
)  # fmt: skip
def test_what_the_paper_names_elsewhere_is_still_looked_for(
    project: Path, contacts: list[str], file: str, written: str, instead: str
) -> None:
    """A gap, held as it stands: Known gaps, "`check` looks for some files on the computer a
    paper names"."""
    at = project / file
    text = at.read_text(encoding="utf-8")
    assert written in text
    at.write_text(text.replace(written, instead.format(SHARED[0]), 1), encoding="utf-8")
    main(["check", str(project)])
    assert contacts != []
