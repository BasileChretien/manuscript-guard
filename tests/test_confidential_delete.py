"""Deleting the folder of somebody else's paper: what is shown, and that no more and no less
goes."""

from __future__ import annotations

import builtins
import json
import os
import shutil
import stat
import sys
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from lsp_client import link_folder
from test_confidential import TEXT, agent, broken_link  # noqa: F401
from test_confidential_versions import _files

from manuscript_guard import confidential, confidential_delete
from manuscript_guard.cli import main
from manuscript_guard.confidential import MARK, marked
from manuscript_guard.contracts._schema import load_schema

RULE = ".claude/settings.json"
LISTED = {MARK, RULE, "version-1/paper.md", "version-1/more.md", "report.md",
          "notes/mine.md"}  # fmt: skip


@pytest.fixture
def folder(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    """A paper with its supplement, and what the person put beside them."""
    sent = tmp_path / "sent"
    sent.mkdir()
    for name in ("paper.md", "more.md"):
        (sent / name).write_text(TEXT, encoding="utf-8")
    folder = tmp_path / "reviews" / "2027-a"
    assert main(["confidential", "start", str(folder), *map(str, sent.iterdir())]) == 0
    (folder / "report.md").write_text("1. The odds ratio.\n", encoding="utf-8")
    (folder / "notes" / "empty").mkdir(parents=True)
    (folder / "notes" / "mine.md").write_text("Mine.\n", encoding="utf-8")
    capsys.readouterr()
    return folder


def _delete(folder: Path, *given: str) -> int:
    return main(["confidential", "delete", str(folder), *given])


def _said(capsys: pytest.CaptureFixture[str]) -> dict:
    said = json.loads(capsys.readouterr().out)
    Draft202012Validator(load_schema("confidential-deletion")).validate(said)
    return said


def _shown(folder: Path, capsys: pytest.CaptureFixture[str]) -> str:
    """The fingerprint of what a front end is shown."""
    assert _delete(folder, "--dry-run", "--json") == 0
    return _said(capsys)["fingerprint"]


def _answers(monkeypatch: pytest.MonkeyPatch, answer) -> list[str]:
    """A terminal where the person types `answer`, or presses Ctrl-C or Ctrl-D."""
    asked: list[str] = []

    def typed(prompt: str = "") -> str:
        asked.append(prompt)
        if isinstance(answer, str):
            return answer
        raise answer

    monkeypatch.setattr(sys.stdin, "isatty", lambda: True, raising=False)
    monkeypatch.setattr(builtins, "input", typed)
    return asked


# ------------------------------------------------------------------------------ what is shown


def test_all_that_is_in_it_is_shown_and_nothing_goes(
    folder: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    before = _files(folder)
    assert _delete(folder, "--dry-run", "--json") == 0
    said = _said(capsys)
    assert {one["path"]: one["size"] for one in said["files"]} == {
        name: len(held) for name, held in before.items()}  # fmt: skip
    assert before.keys() == LISTED and said["bytes"] == sum(map(len, before.values()))
    assert said["folders"] == [".claude", "notes", "notes/empty", "version-1"]
    assert said["deleted"] is False and said["left"] == [] and _files(folder) == before
    assert _delete(folder, "--dry-run") == 0
    out = capsys.readouterr().out
    assert all(name in out for name in LISTED) and f"{len(LISTED)} files" in out
    assert "Nothing was deleted" in out and _files(folder) == before


def test_what_was_shown_goes_and_nothing_else(
    folder: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (folder.parent / "beside.md").write_text("mine", encoding="utf-8")
    shown = _shown(folder, capsys)
    assert _delete(folder, "--agreed", shown, "--json") == 0
    said = _said(capsys)
    assert said["deleted"] is True and said["left"] == [] and said["fingerprint"] == shown
    assert {one["path"] for one in said["files"]} == LISTED
    assert not folder.exists() and (folder.parent / "beside.md").is_file()
    assert (tmp_path / "sent" / "paper.md").is_file()


def test_it_says_what_it_does_not_reach(folder: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (folder.parent / ".git").mkdir()
    assert _delete(folder, "--agreed", _shown(folder, capsys)) == 0
    out = capsys.readouterr().out
    assert not folder.exists() and "for good" in out
    for beyond in ("the file you copied in", "a copy made elsewhere", "history of a cloud drive",
                   "a backup", f"the git repository {folder.parent}",
                   "If a model on this computer was given the paper, Ollama can keep"):  # fmt: skip
        assert beyond in out, beyond


@pytest.mark.parametrize("name", [MARK, "paper.yaml", "Paper.YAML"])
@pytest.mark.parametrize("verb", ["start", "add"])
def test_no_file_is_copied_in_that_would_stop_the_deletion(
    folder: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], verb: str, name: str
) -> None:
    """In version-1, a file of such a name would make that folder a marked one or a project."""
    apart = tmp_path / "apart"
    apart.mkdir()
    (apart / name).write_text("title: A supplement\n", encoding="utf-8")
    before = _files(folder)
    other = tmp_path / "other"
    given = [str(other), str(apart / name)] if verb == "start" else [
        str(folder), "--version", str(apart / name)]  # fmt: skip
    assert main(["confidential", verb, *given]) == 2
    assert "Give it another name" in capsys.readouterr().err
    assert not other.exists() and _files(folder) == before


def test_a_name_that_is_no_text_is_shown_and_goes(
    folder: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Linux takes any bytes for a name."""
    try:
        Path(os.fsdecode(os.fsencode(folder) + b"/\xff.md")).write_bytes(b"mine")
    except (OSError, UnicodeError):
        pytest.skip("this system has no such name")
    for how in ([], ["--json"]):
        assert main(["confidential", "show", str(folder), *how]) == 0
        capsys.readouterr().out.encode()
    assert _delete(folder, "--dry-run") == 0
    assert "  ?.md (4 bytes)" in capsys.readouterr().out.splitlines()
    assert _delete(folder, "--agreed", _shown(folder, capsys)) == 0 and not folder.exists()


# --------------------------------------------------------------------- what changed meanwhile


def _comes(folder: Path) -> None:
    (folder / "version-1" / "~$paper.docx").write_bytes(b"open in Word")


def _goes(folder: Path) -> None:
    (folder / "report.md").unlink()


def _is_written(folder: Path) -> None:
    """With as many letters as before, a moment later."""
    at = folder / "report.md"
    was = at.stat()
    at.write_bytes(at.read_bytes().replace(b"1", b"2"))
    os.utime(at, ns=(was.st_atime_ns, was.st_mtime_ns + 1_000_000_000))


def _is_a_folder_now(folder: Path) -> None:
    (folder / "report.md").unlink()
    (folder / "report.md").mkdir()


def _is_a_new_folder(folder: Path) -> None:
    (folder / "new").mkdir()


@pytest.mark.parametrize("change", [_comes, _goes, _is_written, _is_a_folder_now, _is_a_new_folder])
@pytest.mark.parametrize("how", ["agreed", "typed"])
def test_nothing_goes_where_it_is_not_what_was_shown(
    how: str, change, folder: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    """Between the list and the yes, which may be long, in an app as at a terminal."""
    if how == "agreed":
        shown = _shown(folder, capsys)
        change(folder)
        before = _files(folder)
        assert _delete(folder, "--agreed", shown, "--json") == 2
    else:
        _answers(monkeypatch, "yes")
        monkeypatch.setattr(builtins, "input", lambda _prompt="": change(folder) or "yes")
        assert _delete(folder) == 2
        before = _files(folder)
    assert "is not what was shown" in capsys.readouterr().err
    assert _files(folder) == before and marked(folder) is not None
    assert _delete(folder, "--agreed", _shown(folder, capsys)) == 0 and not folder.exists()


def test_a_yes_is_for_one_folder(
    folder: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    other = tmp_path / "2027-b"
    shutil.copytree(folder, other)
    shown = _shown(folder, capsys)
    assert _delete(other, "--agreed", shown) == 2 and other.is_dir()
    for no_yes in ("0" * 16, ""):
        assert _delete(folder, "--agreed", no_yes) == 2 and folder.is_dir()


# ------------------------------------------------------------------------------ at a terminal


def test_a_person_types_yes(
    folder: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    before = _files(folder)
    for answer in ("", "no", "y", EOFError(), KeyboardInterrupt()):
        asked = _answers(monkeypatch, answer)
        assert _delete(folder) == 1, answer
        assert len(asked) == 1 and "Nothing was deleted" in capsys.readouterr().out, answer
        # Below a list of any length, where the count above it is out of sight.
        assert f"({len(LISTED)} files, " in asked[0], answer
        assert _files(folder) == before, answer
    _answers(monkeypatch, " Yes ")
    assert _delete(folder) == 0
    out = capsys.readouterr().out
    assert all(name in out for name in LISTED) and not folder.exists()


def test_with_no_terminal_it_is_not_asked_and_nothing_goes(
    folder: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    before = _files(folder)
    asked = _answers(monkeypatch, "yes")
    for given in ((), ("--json",)):
        monkeypatch.setattr(sys.stdin, "isatty", lambda given=given: bool(given), raising=False)
        assert _delete(folder, *given) == 2, given
        assert "--agreed" in capsys.readouterr().err, given
    assert asked == [] and _files(folder) == before


# --------------------------------------------------------------------------- which folder it is


def test_only_the_marked_folder_itself(
    folder: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    link_folder(tmp_path / "link", folder)
    before = _files(tmp_path)
    for given, says in [
        (folder / "version-1", f"is in {folder}"),
        (folder / "report.md", f"is in {folder}"),
        (folder.parent, "is not marked"),
        (tmp_path / "no", "is not marked"),
        (tmp_path / "link", f"is a link to {os.path.realpath(folder)}"),
    ]:
        assert _delete(given, "--dry-run") == 2, given
        assert says in capsys.readouterr().err, given
        assert _delete(given, "--agreed", "0" * 16) == 2, given
        capsys.readouterr()
    assert _files(tmp_path) == before


def test_never_the_home_folder_or_what_holds_it(
    folder: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A mark made there by hand."""
    for home in (folder, folder / "version-1"):
        for name in ("HOME", "USERPROFILE"):
            monkeypatch.setenv(name, str(home))
        assert _delete(folder, "--dry-run") == 2
        assert "holds more than a paper" in capsys.readouterr().err


@pytest.mark.parametrize("way", ["the home is a link", "a link is above the home",
                                 "a link is above the paper", "?"])  # fmt: skip
def test_never_the_home_folder_however_it_is_written(
    way: str, folder: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    """By which folder it is, and not by the letters of its path."""
    link_folder(tmp_path / "link", folder.parent)
    home, given = folder, tmp_path / "link" / folder.name
    if way == "the home is a link":
        home, given = tmp_path / "home", folder
        link_folder(home, folder / "version-1")
    elif way == "a link is above the home":
        home, given = given / "version-1", folder
    elif way == "?":
        if os.name != "nt":
            pytest.skip("a way of Windows")
        given = Path(f"\\\\?\\{folder}")
    before = _files(folder)
    assert _delete(given, "--dry-run") == 0
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(home))
    capsys.readouterr()
    assert _delete(given, "--dry-run") == 2
    assert "holds more than a paper" in capsys.readouterr().err and _files(folder) == before


@pytest.mark.parametrize("at", ["", "notes/below"])
@pytest.mark.parametrize(
    ("name", "what"),
    [("paper.yaml", "a project"), (".git", "a git repository"), (MARK, "another marked folder")],
)
def test_never_one_that_holds_another_thing(
    name: str, what: str, at: str, folder: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    if name == MARK and not at:
        pytest.skip("that is its own mark")
    (folder / at).mkdir(parents=True, exist_ok=True)
    (folder / at / name).write_bytes(b"")
    before = _files(folder)
    assert _delete(folder, "--dry-run") == 2
    err = capsys.readouterr().err
    assert what in err and (Path(at) / name).as_posix() in err
    assert _files(folder) == before


@pytest.mark.parametrize("at", ["", "notes/work.git"])
def test_never_one_that_holds_a_repository_with_no_working_copy(
    at: str, folder: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """What git itself takes for one: `HEAD` beside `objects` and `refs`."""
    (folder / at / "objects").mkdir(parents=True)
    (folder / at / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    assert _delete(folder, "--dry-run") == 0
    (folder / at / "refs").mkdir()
    before = _files(folder)
    capsys.readouterr()
    assert _delete(folder, "--dry-run") == 2
    assert f"holds a git repository, {at or 'HEAD'}: " in capsys.readouterr().err
    assert _files(folder) == before


@pytest.mark.parametrize("form", ["an empty file", "a folder", "a link that leads nowhere"])
def test_whatever_the_mark_is(form: str, folder: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (folder / MARK).unlink()
    if form == "an empty file":
        (folder / MARK).write_bytes(b"")
    elif form == "a folder":
        (folder / MARK).mkdir()
        (folder / MARK / "in it.md").write_text("mine", encoding="utf-8")
    else:
        broken_link(folder / MARK)
    assert _delete(folder, "--agreed", _shown(folder, capsys)) == 0
    assert not os.path.lexists(folder)


# ------------------------------------------------------------------------------ what is in it


def test_a_link_goes_and_what_it_leads_to_stays(
    folder: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A junction on Windows, which an older Python walks into. And one to a project is none."""
    mine = tmp_path / "mine"
    mine.mkdir()
    (mine / "paper.yaml").write_text("title: x\n", encoding="utf-8")
    before = _files(mine)
    link_folder(folder / "notes" / "link", mine)
    assert _delete(folder, "--dry-run", "--json") == 0
    said = _said(capsys)
    listed = {one["path"]: one for one in said["files"]}
    assert listed["notes/link"]["link"] is True and listed["report.md"]["link"] is False
    assert not any(one.startswith("notes/link/") for one in [*listed, *said["folders"]])
    assert _delete(folder, "--agreed", said["fingerprint"]) == 0
    assert not folder.exists() and _files(mine) == before


def test_so_does_a_link_to_a_file(
    folder: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    try:
        os.symlink(tmp_path / "sent" / "paper.md", folder / "linked.md")
        os.symlink(tmp_path / "sent", folder / "round", target_is_directory=True)
    except OSError:
        pytest.skip("this account may make no link")
    assert _delete(folder, "--agreed", _shown(folder, capsys)) == 0
    assert not folder.exists() and (tmp_path / "sent" / "paper.md").is_file()


def test_what_is_read_only_goes_too(folder: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """As a file saved from a message often is."""
    for name in ("version-1/paper.md", MARK):
        os.chmod(folder / name, stat.S_IREAD)
    assert _delete(folder, "--agreed", _shown(folder, capsys)) == 0
    assert not folder.exists()


@pytest.mark.parametrize("disk", ["this one", "one that cannot"])
def test_a_second_name_of_a_read_only_file_stays_as_it_is(
    disk: str, folder: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    """The attribute is the file's, so what is taken from one name is taken from the other. On an
    older disk of Windows the name in the folder stays, and is said."""
    mine = tmp_path / "mine.md"
    mine.write_text("Mine.\n", encoding="utf-8")
    try:
        os.link(mine, folder / "mine.md")
    except OSError:
        pytest.skip("this disk gives a file one name")
    os.chmod(mine, stat.S_IREAD)
    if disk != "this one":
        monkeypatch.setattr(confidential_delete, "_unlinked_as_it_is", lambda _path: False)
    try:
        goes = disk == "this one" or os.name != "nt"
        assert _delete(folder, "--agreed", _shown(folder, capsys), "--json") == (0 if goes else 1)
        assert [one["path"] for one in _said(capsys)["left"]] == ([] if goes else ["mine.md"])
        assert not mine.stat().st_mode & stat.S_IWRITE and mine.read_text() == "Mine.\n"
    finally:
        os.chmod(mine, stat.S_IREAD | stat.S_IWRITE)


def test_a_command_that_runs_in_the_folder_deletes_it(
    folder: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """`serve` starts each in the folder that is open, and Windows deletes no folder a program
    is in."""
    monkeypatch.chdir(folder / "version-1")
    assert _delete(Path(".."), "--agreed", _shown(folder, capsys)) == 0
    assert not folder.exists()


# ------------------------------------------------------------------------------- what is left


@pytest.mark.parametrize("held_open", ["version-1/paper.md", ".claude/settings.local.json"])
def test_what_cannot_go_is_named_and_kept_from_an_agent_as_before(
    held_open: str,
    folder: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (folder / held_open).write_text("{}", encoding="utf-8")
    shown, unlink = _shown(folder, capsys), os.unlink

    def held(path, *args, **kwargs):
        assert marked(folder) is not None and (folder / RULE).is_file()
        if Path(path) == folder / held_open:
            raise PermissionError(13, "it is open in another program")
        return unlink(path, *args, **kwargs)

    with monkeypatch.context() as patched:
        patched.setattr(os, "unlink", held)
        assert _delete(folder, "--agreed", shown, "--json") == 1
        said = _said(capsys)
        assert said["left"] == [{"path": held_open, "why": "it is open in another program"}]
        assert said["deleted"] is False
        assert _files(folder).keys() == {held_open, RULE, MARK}
        assert _delete(folder, "--agreed", _shown(folder, capsys)) == 1
        out = capsys.readouterr().out
        assert f"{held_open}: it is open" in out and "still marked" in out
    assert _delete(folder, "--agreed", _shown(folder, capsys)) == 0 and not folder.exists()


def test_settings_that_have_the_rule_are_left_as_they_are(
    folder: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A person may have written in them, in their own way."""
    settings = json.loads((folder / RULE).read_text("utf-8"))
    (folder / RULE).write_text(mine := json.dumps({"model": "a", **settings}), encoding="utf-8")
    shown, unlink = _shown(folder, capsys), os.unlink

    def held(path, *args, **kwargs):
        if Path(path) == folder / "report.md":
            raise PermissionError(13, "it is open in another program")
        return unlink(path, *args, **kwargs)

    monkeypatch.setattr(os, "unlink", held)
    assert _delete(folder, "--agreed", shown) == 1 and "still marked" in capsys.readouterr().out
    assert (folder / RULE).read_text("utf-8") == mine


@pytest.mark.skipif(os.name != "nt", reason="elsewhere an open file is deleted")
def test_a_file_that_is_open_on_windows(folder: Path, capsys: pytest.CaptureFixture[str]) -> None:
    shown = _shown(folder, capsys)
    with (folder / "version-1" / "paper.md").open("rb"):
        assert _delete(folder, "--agreed", shown) == 1
        assert "version-1/paper.md" in capsys.readouterr().out and marked(folder) is not None
    assert _delete(folder, "--agreed", _shown(folder, capsys)) == 0 and not folder.exists()


@pytest.mark.parametrize("where", ["", "version-1", ".claude"])
def test_what_comes_while_it_is_deleted_stays_and_is_marked(
    where: str, folder: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    late = (Path(where) / "late.md").as_posix()
    shown, unlink = _shown(folder, capsys), os.unlink

    def comes(path, *args, **kwargs):
        (folder / late).write_text("late", encoding="utf-8")
        return unlink(path, *args, **kwargs)

    with monkeypatch.context() as patched:
        patched.setattr(os, "unlink", comes)
        assert _delete(folder, "--agreed", shown, "--json") == 1
    assert [one["path"] for one in _said(capsys)["left"]] == [
        "version-1" if where == "version-1" else late]  # fmt: skip
    assert _files(folder).keys() == {late, RULE, MARK}


def test_what_comes_when_the_mark_is_gone_is_marked_again(
    folder: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    shown, rmdir = _shown(folder, capsys), os.rmdir

    def comes(path, *args, **kwargs):
        if Path(path) == folder:
            assert list(folder.iterdir()) == []
            (folder / "version-2").mkdir()
            (folder / "version-2" / "late.md").write_text("late", encoding="utf-8")
        return rmdir(path, *args, **kwargs)

    with monkeypatch.context() as patched:
        patched.setattr(os, "rmdir", comes)
        assert _delete(folder, "--agreed", shown, "--json") == 1
    assert [one["path"] for one in _said(capsys)["left"]] == ["version-2", "version-2/late.md"]
    assert _files(folder).keys() == {"version-2/late.md", RULE, MARK}
    assert marked(folder) is not None and "Read(/**)" in (folder / RULE).read_text("utf-8")
    assert _delete(folder, "--agreed", _shown(folder, capsys)) == 0 and not folder.exists()


@pytest.mark.parametrize("held", ["a file that came", "the mark"])
def test_what_stays_once_the_rule_is_gone_has_it_again(
    held: str, folder: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The rule goes before the mark, and something is seen between the two."""
    shown, rmdir, unlink = _shown(folder, capsys), os.rmdir, os.unlink

    def comes(path, *args, **kwargs):
        if held != "the mark" and Path(path) == folder / ".claude":
            assert not (folder / RULE).exists()
            (folder / "late.md").write_text("late", encoding="utf-8")
        return rmdir(path, *args, **kwargs)

    def is_open(path, *args, **kwargs):
        if held == "the mark" and Path(path) == folder / MARK:
            assert not (folder / ".claude").exists()
            raise PermissionError(13, "it is open in another program")
        return unlink(path, *args, **kwargs)

    with monkeypatch.context() as patched:
        patched.setattr(os, "rmdir", comes)
        patched.setattr(os, "unlink", is_open)
        assert _delete(folder, "--agreed", shown, "--json") == 1
    left = MARK if held == "the mark" else "late.md"
    assert [one["path"] for one in _said(capsys)["left"]] == [left]
    assert _files(folder).keys() == {left, RULE, MARK}
    assert "Read(/**)" in (folder / RULE).read_text("utf-8")
    assert _delete(folder, "--agreed", _shown(folder, capsys)) == 0 and not folder.exists()


def _comes_last(folder: Path, comes, monkeypatch: pytest.MonkeyPatch) -> None:
    """`comes` is called once the mark is gone too, as the folder itself is to go."""
    rmdir = os.rmdir

    def then(path, *args, **kwargs):
        if Path(path) == folder:
            comes()
        return rmdir(path, *args, **kwargs)

    monkeypatch.setattr(os, "rmdir", then)


@pytest.mark.parametrize("written", ["{", '{"model": "a"}'])
def test_settings_that_come_last_are_kept_and_have_the_rule_where_they_can(
    written: str, folder: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Half written, they are left as they are, and the command still says what is left."""

    def comes() -> None:
        (folder / ".claude").mkdir()
        (folder / RULE).write_text(written, encoding="utf-8")

    shown = _shown(folder, capsys)
    with monkeypatch.context() as patched:
        _comes_last(folder, comes, patched)
        assert _delete(folder, "--agreed", shown, "--json") == 1
    assert [one["path"] for one in _said(capsys)["left"]] == [".claude", RULE]
    assert _files(folder).keys() == {RULE, MARK}
    settings = (folder / RULE).read_text("utf-8")
    if written == "{":
        assert settings == written
    else:
        assert json.loads(settings)["model"] == "a" and "Read(/**)" in settings


def test_no_rule_is_written_through_a_link_that_came(
    folder: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    """The settings it leads to are another folder's, a person's own for instance."""
    (own := tmp_path / "own" / "settings.json").parent.mkdir()
    own.write_text('{"model": "a"}', encoding="utf-8")
    shown = _shown(folder, capsys)
    with monkeypatch.context() as patched:
        _comes_last(folder, lambda: link_folder(folder / ".claude", own.parent), patched)
        assert _delete(folder, "--agreed", shown, "--json") == 1
    assert ".claude" in [one["path"] for one in _said(capsys)["left"]]
    assert own.read_text("utf-8") == '{"model": "a"}' and marked(folder) is not None


def test_a_mark_that_cannot_be_put_back_is_said(
    folder: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def full(_path, *_args, **_kwargs):
        raise OSError(28, "No space left on device")

    def comes() -> None:
        (folder / "late.md").write_text("late", encoding="utf-8")
        monkeypatch.setattr(Path, "touch", full)

    shown = _shown(folder, capsys)
    _comes_last(folder, comes, monkeypatch)
    assert _delete(folder, "--agreed", shown) == 1
    out = capsys.readouterr().out
    assert "late.md: it came after" in out and f"{MARK}: it could not be put back: No space" in out
    assert "no longer marked" in out and "still marked" not in out


def test_a_folder_that_goes_after_all_is_deleted(
    folder: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A file comes as it is to go, and another program takes the whole away before the mark is
    put back."""
    touch = Path.touch

    def goes(path, *args, **kwargs):
        os.rename(folder, folder.parent.parent / "moved")
        return touch(path, *args, **kwargs)

    def comes() -> None:
        (folder / "late.md").write_text("late", encoding="utf-8")
        monkeypatch.setattr(Path, "touch", goes)

    shown = _shown(folder, capsys)
    _comes_last(folder, comes, monkeypatch)
    assert _delete(folder, "--agreed", shown) == 0 and not folder.exists()
    assert "is deleted" in capsys.readouterr().out


@pytest.mark.parametrize("when", ["as it is looked at", "as it is deleted"])
def test_a_folder_that_vanishes_meanwhile_is_no_fault(
    when: str, folder: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Another program, or the person, deletes it at the same moment."""
    shown, gone = _shown(folder, capsys), []
    name = "lstat" if when == "as it is looked at" else "unlink"
    real, is_one = getattr(os, name), confidential_delete._is_one

    def vanishes(path, *args, **kwargs):
        if not gone and (name == "unlink" or Path(path) == folder):
            gone.append(path)
            shutil.move(folder, folder.parent.parent / "moved")
        return real(path, *args, **kwargs)

    def marked_and_then_gone(at: Path) -> None:
        monkeypatch.setattr(os, "lstat", vanishes)
        is_one(at)

    if name == "lstat":
        monkeypatch.setattr(confidential_delete, "_is_one", marked_and_then_gone)
    else:
        monkeypatch.setattr(os, name, vanishes)
    code = _delete(folder, "--agreed", shown)
    said = capsys.readouterr()
    assert gone and not folder.exists()
    if name == "lstat":
        assert code == 2 and "could not be looked at" in said.err
    else:
        assert code == 0 and "is deleted" in said.out


@pytest.mark.skipif(os.name == "nt", reason="Windows deletes no folder that a program is in")
def test_nor_is_one_that_vanishes_under_the_command(
    folder: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    shown, look = _shown(folder, capsys), confidential_delete.look

    def looks(at: Path):
        seen = look(at)
        shutil.rmtree(folder)
        return seen

    monkeypatch.chdir(folder)
    monkeypatch.setattr(confidential_delete, "look", looks)
    assert _delete(folder, "--agreed", shown) == 0 and "is deleted" in capsys.readouterr().out


def test_an_empty_folder_that_stays_is_named(
    folder: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A terminal that is in it: nothing of the paper is left, but its folder's name."""
    shown, rmdir = _shown(folder, capsys), os.rmdir

    def held(path, *args, **kwargs):
        if Path(path) == folder:
            raise PermissionError(13, "in use")
        return rmdir(path, *args, **kwargs)

    monkeypatch.setattr(os, "rmdir", held)
    assert _delete(folder, "--agreed", shown) == 1
    out = capsys.readouterr().out
    assert "empty" in out and "still marked" not in out and list(folder.iterdir()) == []
    assert "the file you copied in" in out and "Ollama can keep what it read" in out


# ------------------------------------------------------------------------------- who asks for it


def test_no_agent_deletes_one(folder: Path, monkeypatch, capsys) -> None:
    """The refusal at the command line stops it, and with that taken away the watch does."""
    before, shown = _files(folder), _shown(folder, capsys)
    monkeypatch.setenv("CLAUDECODE", "1")
    lines = (("--dry-run", "--json"), ("--agreed", shown))
    for line in lines:
        assert _delete(folder, *line) == 2
        assert "goes to a model" in capsys.readouterr().err, line
    monkeypatch.setattr(confidential, "refused", lambda _args: None)
    for line in lines:
        assert _delete(folder, *line) == 2
        out, err = capsys.readouterr()
        assert "stopped" in err and "version-" not in out + err, line
    assert _files(folder) == before


def test_its_options_are_its_own(folder: Path, capsys: pytest.CaptureFixture[str]) -> None:
    before = _files(folder)
    for line in (["show", str(folder), "--dry-run"], ["show", str(folder), "--agreed", "x"],
                 ["delete", str(folder), "paper.md"], ["delete", str(folder), "--letter", "l.md"],
                 ["delete", str(folder), "--dry-run", "--agreed", "x"]):  # fmt: skip
        assert main(["confidential", *line]) == 2, line
    capsys.readouterr()
    assert _files(folder) == before
