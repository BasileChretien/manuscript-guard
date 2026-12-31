"""The versions of somebody else's paper: how one is added to its folder, and how `audit` and
`compare` find them there."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest
import yaml
from jsonschema import Draft202012Validator
from lsp_client import link_folder
from test_confidential import TEXT, agent  # noqa: F401

from manuscript_guard import confidential
from manuscript_guard.cli import build_parser, main
from manuscript_guard.confidential import MARK, marked
from manuscript_guard.confidential_folder import show
from manuscript_guard.confidential_reading import said_of_what_is_written
from manuscript_guard.contracts._schema import load_schema
from manuscript_guard.serve import declared

LETTER = """# Response

1. We now write that "Of 121 adults, 60 took the study drug" in the Results.
"""
COMMENTS = "1. In the Results, say how many adults were asked.\n"


@pytest.fixture
def sent(tmp_path: Path) -> Path:
    """What the journal sent, each round in a folder of its own, and what the person wrote."""
    sent = tmp_path / "sent"
    for number, adults in (("1", "120"), ("2", "121"), ("3", "122")):
        (sent / number).mkdir(parents=True)
        (sent / number / "paper.md").write_text(TEXT.replace("120", adults), encoding="utf-8")
        (sent / number / "more.md").write_text("# More\n\nNothing here.\n", encoding="utf-8")
    (sent / "letter.md").write_text(LETTER, encoding="utf-8")
    (sent / "mine.md").write_text(COMMENTS, encoding="utf-8")
    return sent


@pytest.fixture
def folder(tmp_path: Path, sent: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    """The paper's folder, with its first version."""
    folder = tmp_path / "2027-a"
    assert main(["confidential", "start", str(folder), str(sent / "1" / "paper.md")]) == 0
    capsys.readouterr()
    return folder


@pytest.fixture
def two(folder: Path, sent: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    assert _add(folder, "--version", sent / "2" / "paper.md", sent / "2" / "more.md",
                "--letter", sent / "letter.md", "--comments", sent / "mine.md") == 0  # fmt: skip
    capsys.readouterr()
    return folder


def _add(folder: Path, *given: str | Path) -> int:
    return main(["confidential", "add", str(folder), *map(str, given)])


def _listed(folder: Path) -> list[dict]:
    return yaml.safe_load((folder / MARK).read_text(encoding="utf-8"))["versions"]


def _files(folder: Path) -> dict[str, bytes]:
    return {path.relative_to(folder).as_posix(): path.read_bytes()
            for path in folder.rglob("*") if path.is_file()}  # fmt: skip


# ------------------------------------------------------------------------------------ add


def test_a_version_is_added_with_its_letter_and_the_comments_on_the_one_before(
    folder: Path, sent: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    before = yaml.safe_load((folder / MARK).read_text(encoding="utf-8"))["since"]
    copied = [sent / "2" / "paper.md", sent / "2" / "more.md", sent / "letter.md", sent / "mine.md"]
    assert _add(folder, "--version", *copied[:2], "--letter", copied[2],
                "--comments", copied[3], "--json") == 0  # fmt: skip
    said = json.loads(capsys.readouterr().out)
    Draft202012Validator(load_schema("confidential")).validate(said)
    assert _listed(folder) == said["versions"] == [
        {"files": ["version-1/paper.md"], "comments": "version-1/mine.md"},
        {"files": ["version-2/paper.md", "version-2/more.md"], "letter": "version-2/letter.md"},
    ]
    assert said["gone"] == [] == said["other"] and said["added"]["version"] == 2
    assert sorted(said["added"]["copied_from"]) == sorted(map(str, copied))
    assert (folder / "version-2" / "paper.md").read_bytes() == copied[0].read_bytes()
    kept = (folder / MARK).read_text(encoding="utf-8")
    assert yaml.safe_load(kept)["since"] == before and kept.startswith("# Somebody else wrote")


def test_what_goes_with_a_version_may_come_after_it(folder: Path, sent: Path) -> None:
    """The comments on the first version are written before the second one comes."""
    assert _add(folder, "--comments", sent / "mine.md") == 0
    assert _add(folder, "--version", sent / "2" / "paper.md") == 0
    assert _add(folder, "--letter", sent / "letter.md") == 0
    assert _listed(folder) == [
        {"files": ["version-1/paper.md"], "comments": "version-1/mine.md"},
        {"files": ["version-2/paper.md"], "letter": "version-2/letter.md"},
    ]


def test_a_file_that_is_in_the_folder_is_listed_where_it_stands(
    folder: Path, sent: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (folder / "notes").mkdir()
    shutil.copy(sent / "mine.md", folder / "notes" / "mine.md")
    assert _add(folder, "--comments", folder / "notes" / "mine.md", "--json") == 0
    said = json.loads(capsys.readouterr().out)
    assert said["added"]["copied_from"] == [] and said["other"] == []
    assert _listed(folder) == [{"files": ["version-1/paper.md"], "comments": "notes/mine.md"}]


def test_a_name_in_other_capitals_is_the_file_that_is_there(
    folder: Path, sent: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Listed as typed, it was said to be gone, and the file itself to be in no list."""
    (folder / "notes").mkdir()
    shutil.copy(sent / "mine.md", folder / "notes" / "mine.md")
    typed = folder / "NOTES" / "MINE.md"
    if not typed.is_file():
        pytest.skip("here another case is another file")
    assert _add(folder, "--comments", typed, "--json") == 0
    said = json.loads(capsys.readouterr().out)
    assert said["gone"] == [] == said["other"] and said["added"]["copied_from"] == []
    assert _listed(folder) == [{"files": ["version-1/paper.md"], "comments": "notes/mine.md"}]


@pytest.mark.parametrize("linked", ["the folder", "the file"])
def test_a_file_reached_through_a_link_to_the_folder_is_in_it(
    linked: str, folder: Path, sent: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """It was copied in a second time, and the person told to delete the one inside."""
    shutil.copy(sent / "mine.md", folder / "mine.md")
    link_folder(tmp_path / "link", folder)
    one, other = tmp_path / "link", folder
    if linked == "the file":
        one, other = other, one
    assert _add(one, "--comments", other / "mine.md", "--json") == 0
    said = json.loads(capsys.readouterr().out)
    assert said["gone"] == [] == said["other"] and said["added"]["copied_from"] == []
    assert _listed(folder) == [{"files": ["version-1/paper.md"], "comments": "mine.md"}]
    assert _add(one, "--version", other / MARK) == 2
    assert "is the mark" in capsys.readouterr().err


def test_a_file_that_a_link_in_the_folder_leads_to_is_copied_in(
    folder: Path, sent: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """It is elsewhere: `show` follows no link, and would have said that it is gone."""
    link_folder(folder / "round", sent / "2")
    assert _add(folder, "--version", folder / "round" / "paper.md", "--json") == 0
    said = json.loads(capsys.readouterr().out)
    assert said["gone"] == [] and _listed(folder)[-1] == {"files": ["version-2/paper.md"]}
    assert said["added"]["copied_from"] == [str(folder / "round" / "paper.md")]


@pytest.mark.parametrize(("given", "says"), [
    (["--version", "2/gone.md"], "not there"),
    (["--version", "2"], "a folder"),
    (["--version", "2/paper.md", "3/paper.md"], "two of the files"),
    (["--version", "2/paper.md", "--letter", "2/paper.md"], "two of the files"),
    ([], "nothing to add"),
])  # fmt: skip
def test_what_cannot_be_added_changes_nothing(
    given: list[str], says: str, folder: Path, sent: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    before = _files(folder)
    given = [one if one.startswith("--") else str(sent / one) for one in given]
    assert _add(folder, *given) == 2
    assert says in capsys.readouterr().err
    assert _files(folder) == before


def test_nothing_that_is_there_is_written_over(
    two: Path, sent: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    before = _files(two)
    for given, says in [
        (["--letter", sent / "mine.md"], "has a letter already"),
        (["--comments", two / "version-1" / "paper.md"], "in the list already"),
        (["--comments", two / MARK], "is the mark"),
    ]:
        assert _add(two, *given) == 2, given
        assert says in capsys.readouterr().err, given
    assert _files(two) == before
    (two / "version-3").mkdir()
    (two / "version-3" / "paper.md").write_bytes(b"put there by hand")
    assert _add(two, "--version", sent / "3" / "paper.md") == 2
    assert "is there already" in capsys.readouterr().err
    assert (two / "version-3" / "paper.md").read_bytes() == b"put there by hand"


@pytest.mark.parametrize("fails", ["the second copy", "the list"])
def test_what_fails_on_the_way_is_taken_back_and_the_mark_stays(
    fails: str, folder: Path, sent: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    """A disk that is full, a mark that is open in another program."""
    before, copy, replace = _files(folder), shutil.copyfile, os.replace

    def copyfile(source, to):
        assert marked(folder) is not None
        if fails == "the second copy" and Path(to).name == "more.md":
            Path(to).write_bytes(b"half")
            raise OSError(28, "No space left on device")
        return copy(source, to)

    def put(source, to):
        assert marked(folder) is not None
        if fails == "the list" and Path(to).name == MARK:
            raise PermissionError(13, "Permission denied")
        return replace(source, to)

    monkeypatch.setattr(shutil, "copyfile", copyfile)
    monkeypatch.setattr(os, "replace", put)
    assert _add(folder, "--version", sent / "2" / "paper.md", sent / "2" / "more.md") == 2
    assert "Nothing was added" in capsys.readouterr().err
    assert _files(folder) == before and not (folder / "version-2").exists()


def test_a_copy_that_is_stopped_leaves_no_half_of_a_file(
    folder: Path, sent: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ctrl-C: half a file there would be taken for the paper, and `add` would not copy over it."""
    before = _files(folder)

    def half(_source, to):
        Path(to).write_bytes(b"half")
        raise KeyboardInterrupt

    with monkeypatch.context() as patched:
        patched.setattr(shutil, "copyfile", half)
        with pytest.raises(KeyboardInterrupt):
            _add(folder, "--version", sent / "2" / "paper.md")
    assert _files(folder) == before and not (folder / "version-2").exists()
    assert _add(folder, "--version", sent / "2" / "paper.md") == 0


@pytest.mark.parametrize("comes", ["the file", "the list", "the list being written"])
def test_two_at_once_lose_nothing(
    comes: str, folder: Path, sent: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    """What another `add`, or the person, puts there once this one has looked, and before it
    writes, is not written over and not taken back."""
    came = {"the file": folder / "version-2" / "more.md", "the list": folder / MARK,
            "the list being written": folder / f"{MARK}.new"}[comes]  # fmt: skip
    listed, copy = (folder / MARK).read_bytes(), shutil.copyfile
    theirs = listed.replace(b"version-1/paper.md", b"version-1/other.md")
    assert theirs != listed

    def copyfile(source, to):
        if Path(to).name == "paper.md":
            came.write_bytes(theirs)
        return copy(source, to)

    with monkeypatch.context() as patched:
        patched.setattr(shutil, "copyfile", copyfile)
        assert _add(folder, "--version", sent / "2" / "paper.md", sent / "2" / "more.md") == 2
    assert "Nothing was added" in capsys.readouterr().err
    assert came.read_bytes() == theirs
    assert (folder / MARK).read_bytes() == (theirs if comes == "the list" else listed)
    left = {"version-2/more.md"} if comes == "the file" else set()
    assert {name for name in _files(folder) if name.startswith("version-2")} == left


@pytest.mark.parametrize("name", [
    "Smith: a trial.md",
    pytest.param("a\\b.md", marks=pytest.mark.skipif(os.name == "nt", reason="a folder there")),
])  # fmt: skip
def test_a_name_that_the_list_cannot_hold_is_refused(
    name: str, folder: Path, sent: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The list is read on Windows too, where a colon or a backslash leads elsewhere, so what
    reads it refuses them: a name with one, once listed, would leave a list that nothing reads.
    (Windows takes the colon here for a stream of the file `Smith`, which is a file as well.)"""
    odd = sent / name
    shutil.copyfile(sent / "2" / "paper.md", odd)
    assert odd.is_file()
    before = _files(folder)
    for option in ("--version", "--letter", "--comments"):
        assert _add(folder, option, odd) == 2, option
        err = capsys.readouterr().err
        assert name in err and "a colon or a backslash" in err, option
    assert _files(folder) == before and show(folder).versions == _listed(folder)
    new = tmp_path / "2027-b"
    assert main(["confidential", "start", str(new), str(odd)]) == 2
    assert name in capsys.readouterr().err and not new.exists()


@pytest.mark.skipif(os.name == "nt", reason="Windows has no folder of such a name")
def test_nor_is_one_listed_where_it_stands(
    folder: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (folder / "round: 2").mkdir()
    (folder / "round: 2" / "mine.md").write_text(COMMENTS, encoding="utf-8")
    before = _files(folder)
    assert _add(folder, "--comments", folder / "round: 2" / "mine.md") == 2
    assert "a colon or a backslash" in capsys.readouterr().err
    assert _files(folder) == before


def test_a_folder_whose_list_cannot_be_read_takes_nothing(
    folder: Path, sent: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (folder / MARK).write_bytes(b"")
    assert _add(folder, "--version", sent / "2" / "paper.md") == 2
    assert "its list" in capsys.readouterr().err
    assert (folder / MARK).read_bytes() == b"" and not (folder / "version-2").exists()
    assert _add(sent, "--version", sent / "2" / "paper.md") == 2
    assert "in no folder marked" in capsys.readouterr().err


def test_each_option_is_of_its_own_verb(folder: Path, sent: Path, capsys, tmp_path: Path) -> None:
    paper, letter = str(sent / "2" / "paper.md"), str(sent / "letter.md")
    for line in (["start", str(tmp_path / "new"), paper, "--letter", letter],
                 ["show", str(folder), "--letter", letter], ["show", str(folder), paper],
                 ["add", str(folder), paper]):  # fmt: skip
        assert main(["confidential", *line]) == 2, line
    assert not (tmp_path / "new").exists()
    capsys.readouterr()


def test_no_agent_adds_one(
    folder: Path, sent: Path, agent: None, monkeypatch, capsys  # noqa: F811
) -> None:  # fmt: skip
    """What `add` prints lists every file of the folder. The refusal at the command line stops it,
    and with that taken away the watch does."""
    before = _files(folder)
    line = ("--version", sent / "2" / "paper.md", "--comments", sent / "mine.md")
    assert _add(folder, *line) == 2
    assert "goes to a model" in capsys.readouterr().err and _files(folder) == before
    monkeypatch.setattr(confidential, "refused", lambda _args: None)
    assert _add(folder, *line) == 2
    out, err = capsys.readouterr()
    assert "stopped" in err and "version-" not in out + err and _files(folder) == before


# -------------------------------------------------------------- what `audit` and `compare` read


def _audited(capsys: pytest.CaptureFixture[str], *given: str | Path) -> tuple[int, str, str]:
    code = main(["audit", *map(str, given)])
    out, err = capsys.readouterr()
    return code, out, err


def test_audit_reads_the_newest_version_and_no_other(
    two: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out, err = _audited(capsys, two)
    assert code in (0, 1) and "Audited 2 file(s)" in out
    assert "version 2" in err and "version-2/paper.md" in err and "version-1" not in err
    # By hand, whatever is named.
    code, out, err = _audited(capsys, two / "version-1" / "paper.md")
    assert "Audited 1 file(s)" in out and "version 2" not in err


def test_audit_reads_a_pdf_that_the_list_names(
    folder: Path, tmp_path: Path, monkeypatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """In a folder a PDF is passed over, since it may be a copy. Here the list says what it is."""
    from manuscript_guard.auditing import pdf

    (tmp_path / "paper.pdf").write_bytes(b"%PDF-1.4\n")
    assert _add(folder, "--version", tmp_path / "paper.pdf") == 0
    capsys.readouterr()
    monkeypatch.setattr(pdf, "can_read", lambda: False)
    code, _out, err = _audited(capsys, folder)
    assert code == 2 and "paper.pdf is a PDF, and" in err


def test_what_audit_does_not_read_of_a_version_is_named(
    folder: Path, sent: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "data.xlsx").write_bytes(b"PK")
    assert _add(folder, "--version", sent / "2" / "paper.md", tmp_path / "data.xlsx") == 0
    capsys.readouterr()
    code, out, err = _audited(capsys, folder)
    assert "Audited 1 file(s)" in out and "not read here: version-2/data.xlsx" in err
    assert _add(folder, "--version", tmp_path / "data.xlsx") == 0
    capsys.readouterr()
    code, _out, err = _audited(capsys, folder)
    assert code == 2 and "version 3" in err


def test_compare_sets_the_last_two_versions_side_by_side(
    two: Path, sent: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["compare", str(two), "--json"]) == 0
    found, err = capsys.readouterr()
    given = [two / "version-1" / "paper.md", two / "version-2" / "paper.md",
             "--response", two / "version-2" / "letter.md",
             "--comments", two / "version-1" / "mine.md"]  # fmt: skip
    assert main(["compare", *map(str, given), "--json"]) == 0
    by_hand = capsys.readouterr().out
    assert json.loads(found) == json.loads(by_hand)
    assert "version 1" in err and "version 2" in err and "version-2/more.md" in err
    # With a third, the first two are left alone.
    assert _add(two, "--version", sent / "3" / "paper.md") == 0
    capsys.readouterr()
    assert main(["compare", str(two)]) == 0
    out, err = capsys.readouterr()
    assert "version-1" not in out + err and "121" in out and "122" in out


def test_what_is_given_by_hand_goes_before_what_is_listed(
    two: Path, sent: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    other = sent / "other.md"
    other.write_text("1. We now write that \"no such words are in any version\" here.\n",
                     encoding="utf-8")  # fmt: skip
    assert main(["compare", str(two), "--response", str(other)]) == 0
    out, _err = capsys.readouterr()
    assert "no such words" in out and "60 took the study drug" not in out


def test_a_letter_that_compare_does_not_read_is_named_and_left_out(
    folder: Path, sent: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "letter.pdf").write_bytes(b"%PDF-1.4\n")
    assert _add(folder, "--version", sent / "2" / "paper.md",
                "--letter", tmp_path / "letter.pdf") == 0  # fmt: skip
    capsys.readouterr()
    assert main(["compare", str(folder)]) == 0
    assert "not read here: version-2/letter.pdf" in capsys.readouterr().err


def test_what_goes_with_a_version_and_is_not_read_is_named(
    two: Path, sent: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The comments on the newest version wait for the next, and the letter of the one before it
    answered others: `compare` reads neither, and `audit` no letter and no comments."""
    (sent / "on-2.md").write_text(COMMENTS, encoding="utf-8")
    assert _add(two, "--comments", sent / "on-2.md") == 0
    capsys.readouterr()

    def left(command: str) -> list[str]:
        assert main([command, str(two)]) in (0, 1)
        lines = capsys.readouterr().err.splitlines()
        return [line.split("not read here: ")[1] for line in lines if "not read here: " in line]

    assert left("compare") == ["version-2/more.md, version-2/on-2.md"]
    assert left("audit") == ["version-2/letter.md, version-2/on-2.md"]
    assert _add(two, "--version", sent / "3" / "paper.md") == 0
    capsys.readouterr()
    assert left("compare") == ["version-2/more.md, version-2/letter.md"]
    assert left("audit") == []


@pytest.mark.parametrize("command", ["audit", "compare"])
def test_nothing_is_guessed_where_the_list_does_not_say(
    command: str, two: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (two / "version-2" / "paper.md").unlink()
    assert main([command, str(two)]) == 2
    assert "version-2/paper.md" in capsys.readouterr().err
    (two / MARK).write_bytes(b"")
    assert main([command, str(two)]) == 2
    assert "name the paper's files yourself" in capsys.readouterr().err


@pytest.mark.parametrize("between", [
    ["--json"], ["--response", "letter.md"], ["--json", "--comments", "mine.md"], ["--json", "--"],
], ids=" ".join)  # fmt: skip
def test_an_option_may_stand_between_the_two_versions(
    between: list[str], sent: Path, monkeypatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Up to Python 3.12, argparse takes an argument that may be missing for missing at the first
    option, and does not know the file that comes after it."""
    monkeypatch.chdir(sent)
    said = []
    after = [one for one in between if one != "--"]
    for given in (["1/paper.md", *between, "2/paper.md"], ["1/paper.md", "2/paper.md", *after]):
        assert main(["compare", *given]) == 0, given
        said.append(capsys.readouterr().out)
    assert said[0] == said[1] and "121" in said[0]


@pytest.mark.parametrize("given", [
    ["1/paper.md", "--json", "2/paper.md", "3/paper.md"],
    ["1/paper.md", "2/paper.md", "--json", "3/paper.md"],
    ["1/paper.md", "--no-such-option"], ["1/paper.md", "--no-such-option", "2/paper.md"],
], ids=" ".join)  # fmt: skip
def test_what_compare_does_not_know_is_still_refused(
    given: list[str], sent: Path, monkeypatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(sent)
    with pytest.raises(SystemExit) as stopped:
        main(["compare", *given])
    assert stopped.value.code == 2 and "unrecognized arguments" in capsys.readouterr().err


@pytest.mark.parametrize("command", ["audit", "compare"])
@pytest.mark.parametrize("because", ["a file is gone", "the list is not read"])
def test_a_program_is_told_why_it_did_not_happen(
    because: str, command: str, two: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """With `--json`, as wherever else an audit did not happen (docs/audit.md)."""
    if because == "a file is gone":
        (two / "version-2" / "paper.md").unlink()
    else:
        (two / MARK).write_bytes(b"")
    assert main([command, str(two), "--json"]) == 2
    out, err = capsys.readouterr()
    said = json.loads(out)
    assert said["ok"] is False and said["error"].startswith(f"manuscript-guard {command}: {two}")
    assert said["error"] in err
    assert main([command, str(two)]) == 2
    assert capsys.readouterr().out == ""


def test_one_version_alone_has_none_to_be_compared_with(
    folder: Path, sent: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["compare", str(folder)]) == 2
    assert "one version" in capsys.readouterr().err
    assert main(["compare", str(sent / "1" / "paper.md")]) == 2
    assert "name the version before and the revised one" in capsys.readouterr().err


# ------------------------------------------------------------------ what is written elsewhere


WRITES = [(command, name) for command in ("audit", "compare")
          for name, roles in declared.COMMANDS[command].paths.items()
          if declared.WRITE in roles]  # fmt: skip


@pytest.mark.parametrize(("command", "option"), WRITES)
def test_what_is_written_outside_the_folder_is_said_to_have_no_mark(
    command: str, option: str, two: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Each option that writes a file, from the engine's own table, so that none is forgotten."""
    for where, outside in ((tmp_path, True), (two, False)):
        out = where / "made.x"
        args = build_parser().parse_args([command, str(two), f"--{option.replace('_', '-')}",
                                          str(out)])  # fmt: skip
        with said_of_what_is_written(args, command):
            out.write_bytes(b"of the paper")
        said = f"{out} is outside the marked folder" in capsys.readouterr().err
        assert said is outside


@pytest.mark.parametrize("line", [["audit", "--report-draft"], ["compare", "--out"]])
def test_the_command_says_it(
    line: list[str], two: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    command, option = line
    assert main([command, str(two), option, str(tmp_path / "made.md")]) in (0, 1)
    assert "made.md is outside the marked folder" in capsys.readouterr().err


def test_so_it_does_of_the_folder_above(
    two: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A folder given is read with all that is below it, and the paper is in the report."""
    above = tmp_path / "reviews"
    above.mkdir()
    shutil.move(two, above / "a")
    out = tmp_path / "made.md"
    assert main(["audit", str(above), "--report-draft", str(out)]) in (0, 1)
    err = capsys.readouterr().err
    assert "0.70" in out.read_text(encoding="utf-8")
    assert f"{out} is outside the marked folder" in err
    # And of one with nothing marked below it, nothing is said.
    own = tmp_path / "own"
    own.mkdir()
    (own / "own.md").write_text(TEXT, encoding="utf-8")
    main(["audit", str(own), "--report-draft", str(tmp_path / "draft.md")])
    assert (tmp_path / "draft.md").is_file()
    assert "outside the marked folder" not in capsys.readouterr().err


def test_a_file_that_was_there_is_not_said_to_be_written(
    two: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "mine.md").write_bytes(b"mine")
    main(["audit", str(two), "--report-draft", str(tmp_path / "mine.md")])
    assert "outside the marked folder" not in capsys.readouterr().err
    # And a paper of one's own is written where one likes.
    (tmp_path / "own.md").write_text(TEXT, encoding="utf-8")
    main(["audit", str(tmp_path / "own.md"), "--report-draft", str(tmp_path / "draft.md")])
    assert (tmp_path / "draft.md").is_file()
    assert "outside the marked folder" not in capsys.readouterr().err


@pytest.mark.parametrize("line", [["audit"], ["compare"]])
def test_an_agent_is_given_neither(
    line: list[str], two: Path, agent: None, monkeypatch, capsys  # noqa: F811
) -> None:  # fmt: skip
    """The list is not read either: it holds the files' names."""
    assert main([*line, str(two)]) == 2
    out, err = capsys.readouterr()
    assert "goes to a model" in err and "version-" not in out + err
    monkeypatch.setattr(confidential, "refused", lambda _args: None)
    assert main([*line, str(two)]) == 2
    out, err = capsys.readouterr()
    assert "stopped" in err and "version-" not in out + err
