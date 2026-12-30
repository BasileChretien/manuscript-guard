"""A folder marked as somebody else's paper: where the mark is found, and what stops at it.

The paper of these tests has an invented word in its text, in a file's name and in the name of a
folder below the marked one. No answer meant for a model may hold it, a refusal included.
"""

from __future__ import annotations

import errno
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from jsonschema import Draft202012Validator
from lsp_client import link_folder
from test_reads_nothing import LATEX as ON_A_PROJECT

from manuscript_guard import confidential, streams
from manuscript_guard.cli import build_parser, main
from manuscript_guard.confidential import MARK, Confidential, for_a_model, marked
from manuscript_guard.contracts._schema import load_schema

WORD = "zorvexin"
TEXT = f"""# Effect of {WORD} on falls

## Results

Of 120 adults, 60 took {WORD}. The odds ratio was 0.70 (95% CI 0.55 to 0.90; P = 0.60).
"""


@pytest.fixture
def theirs(tmp_path: Path) -> Path:
    """A marked folder, with its paper in two versions."""
    folder = tmp_path / "above" / "a paper"
    below = folder / f"{WORD}-files"
    below.mkdir(parents=True)
    (folder / MARK).write_bytes(b"")
    (folder / f"{WORD}.md").write_bytes(TEXT.encode())
    (below / "v2.md").write_bytes(TEXT.replace("120", "121").encode())
    return folder


@pytest.fixture
def agent(monkeypatch: pytest.MonkeyPatch) -> None:
    """As a command an agent types in its shell."""
    monkeypatch.setenv("CLAUDECODE", "1")


# ------------------------------------------------------------------------------- the mark


def broken_link(path: Path) -> None:
    try:
        os.symlink(path.parent / "gone", path)
    except OSError:
        pytest.skip("no links here")


FORMS = {
    "empty": lambda path: path.write_bytes(b""),
    "no YAML": lambda path: path.write_bytes(b"{[:\x00"),
    "of a later version": lambda path: path.write_bytes(b"schema: manuscript-guard/confidential/9"),
    "a folder": lambda path: path.mkdir(),
    "a link that leads nowhere": broken_link,
}


@pytest.mark.parametrize("form", FORMS)
def test_that_the_file_is_there_is_the_mark(tmp_path: Path, form: str) -> None:
    paper = tmp_path / "paper"
    (paper / "deep" / "er").mkdir(parents=True)
    assert marked(paper) is None
    FORMS[form](paper / MARK)
    for path in (paper, paper / "deep" / "er" / "x.docx", paper / "not there"):
        found = marked(path)
        assert found is not None and found.folder == paper and not found.why, path
    assert marked(tmp_path / "another") is None and marked(tmp_path) is None


def test_it_is_looked_for_past_a_project_and_a_repository(tmp_path: Path) -> None:
    (tmp_path / MARK).write_bytes(b"")
    inside = tmp_path / "project" / "manuscript"
    inside.mkdir(parents=True)
    (tmp_path / "project" / "paper.yaml").write_bytes(b"title: x\n")
    (tmp_path / "project" / ".git").mkdir()
    found = marked(inside / "main.md")
    assert found is not None and found.folder == tmp_path


def test_it_is_found_through_a_link_from_either_side(tmp_path: Path, theirs: Path) -> None:
    ours = tmp_path / "ours"
    ours.mkdir()
    (ours / "own.md").write_bytes(b"own")
    link_folder(ours / "manuscript", theirs)
    link_folder(theirs / "elsewhere", ours)
    for path in (ours / "manuscript" / f"{WORD}.md", theirs / "elsewhere" / "own.md"):
        assert marked(path) is not None, path
    assert marked(ours / "own.md") is None


@pytest.mark.skipif(os.name == "nt", reason="Windows reads `link/..` as the folder of the link")
def test_a_way_through_a_link_and_back_is_read_as_the_system_reads_it(
    tmp_path: Path, theirs: Path
) -> None:
    ours = tmp_path / "ours"
    ours.mkdir()
    link_folder(ours / "link", theirs / f"{WORD}-files")
    path = f"{ours}/link/../{WORD}.md"
    assert Path(path).read_bytes() and marked(path) is not None
    with pytest.raises(Confidential), for_a_model():
        open(path).close()


def _ways(ours: Path, theirs: Path) -> list[str]:
    """Paths that are there and that are not, written in each way, in a marked folder and out."""
    link_folder(ours / "manuscript", theirs)
    link_folder(ours / "link", theirs / f"{WORD}-files")
    link_folder(theirs / "elsewhere", ours)
    (ours.parent / "other" / "deep").mkdir(parents=True)
    link_folder(ours / "out", ours.parent / "other" / "deep")
    (ours / "marked").mkdir()
    (ours / "marked" / MARK).write_bytes(b"")
    below = [
        "", "own.md", "own.md/x", "gone", "gone/deep/x.md", "gone/../own.md", "gone/../../x",
        "../ours/own.md", "../../gone/x.md", "..", '"key1":/x.csv', "a: b/c?*.md", "n" * 300 + "/x",
        f"manuscript/{WORD}.md", "manuscript/gone/x.md", "manuscript/../own.md",
        f"link/../{WORD}.md", "link/../gone/x.md", "link/../own.md", "link/v2.md",
        "out/../marked/x.md", "out/../gone/x.md", "out/../../above/a paper/gone.md", "out/x.md",
        "marked", "marked/gone/x.md", "link/../marked/x.md", "marked/../own.md", "marked/gone/../x",
        "../above/a paper/gone.md", "../above/gone.md", "../above/a paper/../x.md",
    ]  # fmt: skip
    of_theirs = ["", "gone.md", f"{WORD}-files/gone/x", "elsewhere/own.md", "elsewhere/gone/x",
                 "../x.md", f"{WORD}-files/../gone/x.md", f"{MARK}/x"]  # fmt: skip
    return [f"{ours}/{one}" for one in below] + [f"{theirs}/{one}" for one in of_theirs] + below


@pytest.mark.parametrize("backwards", [False, True], ids=["in order", "backwards"])
def test_the_quick_look_finds_what_the_whole_one_does(
    backwards: bool, tmp_path: Path, theirs: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`near` keeps what it found for the next path, and passes over what is not there."""
    ours = tmp_path / "ours"
    ours.mkdir()
    (ours / "own.md").write_bytes(b"own")
    paths = [path for path in _ways(ours, theirs) if path]
    monkeypatch.chdir(ours)
    looked: dict[str, confidential.Marked | None] = {}
    whole = {path: marked(path) is not None for path in paths}
    quick = {path: confidential.near(path, looked) is not None
             for path in (reversed(paths) if backwards else paths)}  # fmt: skip
    assert {path for path in paths if whole[path] != quick[path]} == set()
    assert 10 < sum(whole.values()) < len(paths) - 10


def test_the_same_words_from_another_folder_are_another_path(
    tmp_path: Path, theirs: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What was found of a folder is kept while the watch runs, under its full path."""
    (tmp_path / "ours" / "below").mkdir(parents=True)
    (tmp_path / "ours" / f"{WORD}.md").write_text("ours\n", encoding="utf-8")
    (theirs / "below").mkdir()
    with for_a_model():
        monkeypatch.chdir(tmp_path / "ours" / "below")
        open(f"../{WORD}.md").close()
        monkeypatch.chdir(theirs / "below")
        with pytest.raises(Confidential):
            open(f"../{WORD}.md").close()


def test_a_folder_that_cannot_be_looked_at_is_not_said_to_have_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    look = os.lstat

    def shut(path, *more, **named):
        if os.path.dirname(os.fspath(path)) == str(tmp_path):
            raise PermissionError(13, "Permission denied")
        return look(path, *more, **named)

    monkeypatch.setattr(confidential.os, "lstat", shut)
    found = marked(tmp_path / "paper" / "v1.md")
    assert found is not None and found.folder == tmp_path and "denied" in found.why
    # A person's own command goes on, and what is for a model does not.
    (tmp_path / "paper").mkdir()
    (tmp_path / "paper" / "v1.md").write_bytes(TEXT.encode())
    assert main(["audit", str(tmp_path / "paper" / "v1.md")]) == 0
    monkeypatch.setenv("AI_AGENT", "some-agent")
    assert main(["audit", str(tmp_path / "paper" / "v1.md")]) == 2


SENTENCE = "The odds ratio was 1.44 (95% CI: 1.10 to 1.88) in men and women who fell at home. "


def _as_linux_looks(monkeypatch: pytest.MonkeyPatch) -> None:
    """Linux and macOS say "File name too long" where Windows says that no file has such a name."""
    look = os.lstat

    def looked(path, *more, **named):
        names = os.fspath(path).replace("\\", "/").split("/")
        if max(len(name.encode()) for name in names) > 255:
            raise OSError(errno.ENAMETOOLONG, "File name too long")
        return look(path, *more, **named)

    monkeypatch.setattr(confidential.os, "lstat", looked)


@pytest.mark.parametrize("as_linux", [False, True], ids=["as here", "as on Linux"])
@pytest.mark.parametrize("sentence", [
    SENTENCE * 4, SENTENCE * 90, "of 12/40 falls, " * 40, "\u8ee2\u5012: " * 90,
], ids=["a colon", "a page", "a slash", "in Japanese"])  # fmt: skip
def test_a_long_sentence_is_no_folder_that_could_not_be_looked_at(
    sentence: str, as_linux: bool, theirs: Path, tmp_path: Path, agent: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """`record passage` takes one, and was refused in a project that holds no such paper."""
    ours = tmp_path / "ours"
    ours.mkdir()
    monkeypatch.chdir(ours)
    if as_linux:
        _as_linux_looks(monkeypatch)
    line = ["record", "passage", "--sentence", sentence, "--passage", sentence]
    assert confidential.refused(build_parser().parse_args(line)) is None
    assert marked(theirs / ("x" * 300)) is not None, "the folders above such a name are looked at"
    monkeypatch.chdir(theirs)
    assert confidential.refused(build_parser().parse_args(line)) is not None


def test_a_folder_that_is_there_and_whose_mark_has_too_long_a_path_may_be_marked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A path is too long for the system as a whole too, and then the folder is there."""
    look = os.lstat

    def looked(path, *more, **named):
        if os.path.basename(path) == MARK and os.path.dirname(path) == str(tmp_path):
            raise OSError(errno.ENAMETOOLONG, "File name too long")
        return look(path, *more, **named)

    monkeypatch.setattr(confidential.os, "lstat", looked)
    found = marked(tmp_path / "v1.md")
    assert found is not None and "too long" in found.why


THERE = "//computer.invalid/share"


@pytest.mark.parametrize("named", [
    THERE, r"\\computer.invalid\share", r"\\?\UNC\computer.invalid\share",
    r"\??\UNC\computer.invalid\share",
])  # fmt: skip
def test_no_command_asks_another_computer_for_the_mark_before_it_starts(
    named: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """On Windows to look there signs in to it (`other_computers.py`), and `journal --page` may
    name a page there that the command itself never looks for. What a command works in is asked."""
    asked: list[str] = []
    monkeypatch.setattr(confidential, "marked", lambda path, **_: asked.append(os.fspath(path)))
    monkeypatch.setattr(confidential.os.path, "lexists", lambda path: asked.append(path) or False)

    def of(*line: str) -> list[str]:
        asked.clear()
        assert confidential.concerns(build_parser().parse_args(line)) is None
        return [path for path in asked if "computer.invalid" in path]

    page = f"{named}/page.txt"
    assert of("journal", str(tmp_path), "--reread", "again.txt", "--page", page) == []
    assert of("audit", "paper.md", "--against", page) == []
    if named == THERE:
        paper = os.fspath(Path(f"{THERE}/paper"))
        assert of("check", f"{THERE}/paper") == [paper]
        beside = of("journal", f"{THERE}/paper", "--reread", "again.txt", "--page", page)
        assert beside == [paper, page]


def test_what_a_model_s_command_opens_on_another_computer_is_asked_about(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The command line passes it over, so the watch is what stops it, as the file is opened."""
    look = os.lstat

    def looked(path, *more, **named):
        if "computer.invalid" in os.fspath(path):
            raise FileNotFoundError(path)
        return look(path, *more, **named)

    monkeypatch.setattr(confidential.os, "lstat", looked)
    monkeypatch.setattr(confidential, "marked", lambda path, **_: confidential.Marked(Path(path)))
    with pytest.raises(Confidential), for_a_model():
        Path(f"{THERE}/a paper/v1.md").read_bytes()


# --------------------------------------------------------------- 1. the command line, alone

#: Every command, and how it is asked of the marked folder {m} or of a file of it, {f}. The rest
#: of a line is what its parser needs. `None` is one that holds nothing of a paper.
LINES: dict[str, list[str] | None] = {
    "init": ["init", "{m}/project"], "setup": ["setup", "questions", "{m}"],
    "doctor": None, "next": ["next", "{m}"], "set": ["set", "stage", "analysis", "--path", "{m}"],
    "stages": None, "journal": ["journal", "{m}"], "style": ["style", "{m}"],
    "install-skills": ["install-skills", "--dir", "{m}/skills"],
    "report-issue": ["report-issue", "--about", "G3", "--flagged", "--snippet-file", "{f}"],
    "check": ["check", "{m}"], "lsp": ["lsp"], "serve": None, "mcp": None,
    "read": ["read", "text", "{m}"], "audit": ["audit", "{f}"], "screen": ["screen", "{f}"],
    "compare": ["compare", "{f}", "{f}"], "confidential": ["confidential", "show", "{m}"],
    "explain": ["explain", "{f}"], "bind": ["bind", "{m}"], "impact": ["impact", "{f}"],
    "reworded": ["reworded", "{f}"], "methods": ["methods", "{m}"],
    "checklist": ["checklist", "STROBE", "--path", "{m}"],
    "fetch": ["fetch", "STROBE", "--root", "{m}"], "transcribe": ["transcribe", "--root", "{m}"],
    "verify": ["verify", "{m}"], "harvest": ["harvest", "a.csv", "--path", "{m}"],
    "vault": ["vault", "check", "--path", "{m}"], "values": ["values", "{m}"],
    "trace": ["trace", "{m}"], "models": ["models", "{m}"], "dictionary": ["dictionary", "{m}"],
    "palettes": None, "related": ["related", "{m}"], "lookup": ["lookup", "{m}"],
    "search": ["search", "falls"], "sync-bib": ["sync-bib", "{m}"],
    "sync-sources": ["sync-sources", "{m}"], "passages": ["passages", "{m}"],
    "record": ["record", "value", "{m}"], "references": ["references", "{m}"],
    "cite": None, "review": ["review", "{m}", "--run", "--yes"],
    "checker": ["checker", "status", "{m}"], "import": ["import", "{f}", "{m}"],
    "respond": ["respond", "{m}"], "covering-letter": ["covering-letter", "{m}", "--begin"],
    "approve": ["approve", "{m}", "--as", "A"],
    "sign": ["sign", "{m}", "--as", "A", "--finding", "G15/x/y"],
    "declare": ["declare", "ai-use", "{m}", "--as", "A", "--none"],
    "render": ["render", "{m}"], "build": ["build", "{m}"], "submit": ["submit", "{m}"],
    "package": ["package", "{m}"],
    "deposit": ["deposit", "{m}", "--target", "arxiv", "--bundle", "preprint"],
    "proof": ["proof", "{f}", "{m}"], "communicate": ["communicate", "brief", "{m}"],
    "hook": None,
}  # fmt: skip


def commands() -> dict[str, object]:
    sub = next(a for a in build_parser()._actions if a.dest == "command")
    return dict(sub.choices)  # type: ignore[arg-type]


def test_every_command_says_what_it_does_in_a_marked_folder() -> None:
    assert set(LINES) == set(commands())
    assert {name for name, line in LINES.items() if line is None} == set(confidential.READS_NONE)


@pytest.mark.parametrize("through_a_link", [False, True], ids=["in it", "through a link"])
@pytest.mark.parametrize("name", [name for name, line in LINES.items() if line])
def test_no_command_an_agent_types_says_a_word_of_it(
    name: str, through_a_link: bool, theirs: Path, tmp_path: Path, agent: None,
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    """In the folder or given a file of it: refused, whatever the command, before it starts. The
    watch is taken away, so that the command line alone is what refuses."""
    monkeypatch.setattr(confidential, "for_a_model", _no_watch)
    given, here = theirs, theirs
    if through_a_link:
        given, here = tmp_path / "ours" / "link", tmp_path / "ours"
        here.mkdir()
        link_folder(given, theirs)
        if not any("{" in one for one in LINES[name]):
            here = given
    monkeypatch.chdir(here)
    line = [one.format(m=given, f=given / f"{WORD}-files" / "v2.md") for one in LINES[name]]
    before = sorted(theirs.rglob("*"))
    assert main(line) == 2
    out, err = capsys.readouterr()
    assert WORD not in out + err and "somebody else's paper" in err, err
    assert sorted(theirs.rglob("*")) == before


#: What needs no project, waits for a client, or looks at this computer.
APART = {*confidential.READS_NONE, "fetch", "install-skills", "lsp", "report-issue", "search",
         "transcribe", "confidential"}  # fmt: skip


#: Those that take a folder where the table gives them the text.
SEVERAL = ("audit",)


@pytest.mark.parametrize("name", sorted(set(ON_A_PROJECT) - APART))
def test_no_command_on_a_project_that_holds_it_says_a_word_of_it(
    name: str, project: Path, agent: None, capsys: pytest.CaptureFixture[str]
) -> None:
    """A marked folder moved into a project: the project is worked on, and what comes to a file of
    the folder stops. Only the watch is there to see it."""
    theirs = project / "manuscript" / "a paper"
    (theirs / f"{WORD}-files").mkdir(parents=True)
    (theirs / MARK).write_bytes(b"")
    for file in (theirs / f"{WORD}.md", theirs / f"{WORD}-files" / "v2.md"):
        file.write_bytes(TEXT.encode())
    _kind, line = ON_A_PROJECT[name]
    text = project / "manuscript"
    main([one.format(project=project, tex=text if name in SEVERAL else text / "main.md")
          for one in line])  # fmt: skip
    out, err = capsys.readouterr()
    assert WORD not in out + err
    if name in (*SEVERAL, "check", "read"):
        assert "somebody else's paper" in err, "it came to no file of the folder"


def test_a_person_s_check_reads_a_marked_folder_in_their_project(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A limit, as it is written in the known gaps. Nothing of it goes to a model."""
    theirs = project / "manuscript" / "a paper"
    theirs.mkdir()
    (theirs / MARK).write_bytes(b"")
    (theirs / "v1.md").write_bytes(TEXT.encode())
    main(["check", str(project)])
    out, err = capsys.readouterr()
    assert "a paper/v1.md" in out.replace("\\", "/") and "somebody else's paper" not in err


@pytest.mark.parametrize("name", [name for name, line in LINES.items() if line])
def test_for_a_person_only_the_commands_that_read_such_a_paper_go_on(
    name: str, theirs: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(theirs)
    line = [one.format(m=theirs, f=theirs / f"{WORD}.md") for one in LINES[name]]
    went: list[str] = []
    refused = confidential.refused(build_parser().parse_args(line))
    if refused is None:
        went.append(name)
    assert went == ([name] if name in confidential.READS_THEIRS else [])


def test_a_paper_is_not_taken_out_from_under_its_mark(
    theirs: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """`init --from` would copy the paper into a project, which the panel may be sent."""
    new = tmp_path / "new"
    assert main(["init", str(new), "--from", str(theirs / f"{WORD}.docx")]) == 2
    assert not new.exists() and WORD not in capsys.readouterr().err


# ------------------------------------------------------------------------ 2. the watch, alone


def _no_watch(*_args, **_named):
    from contextlib import nullcontext

    return nullcontext()


WAYS = {
    "open": lambda paper: open(paper / f"{WORD}.md").close(),
    "os.open": lambda paper: os.close(os.open(paper / f"{WORD}.md", os.O_RDONLY)),
    "read_bytes": lambda paper: (paper / f"{WORD}.md").read_bytes(),
    "listdir": lambda paper: os.listdir(paper),
    "scandir": lambda paper: list(os.scandir(paper / f"{WORD}-files")),
    "walk from above": lambda paper: list(os.walk(paper.parent)),
    "glob from above": lambda paper: list(paper.parent.rglob("*.md")),
    "moved out": lambda paper: os.rename(paper / f"{WORD}.md", paper.parent / "out.md"),
    "a program given it": lambda paper: subprocess.run(
        [sys.executable, "-c", "", str(paper / f"{WORD}.md")], check=False),
    "a program given it by an option": lambda paper: subprocess.run(
        [sys.executable, "-c", "", f"--file={paper / f'{WORD}.md'}"], check=False),
    "a program started in it": lambda paper: subprocess.run(
        [sys.executable, "-c", ""], cwd=paper, check=False),
}  # fmt: skip


@pytest.mark.parametrize("way", WAYS)
def test_the_watch_stops_each_way_to_a_file_of_it(theirs: Path, way: str) -> None:
    WAYS[way](theirs) if way != "moved out" else None  # nothing stops a person's own
    with pytest.raises(Confidential) as stopped, for_a_model():
        WAYS[way](theirs)
    assert WORD not in str(stopped.value) and str(theirs) in str(stopped.value)
    assert (theirs / f"{WORD}.md").exists()


def test_the_watch_lets_the_rest_through_and_ends_with_its_block(
    theirs: Path, tmp_path: Path
) -> None:
    (tmp_path / "own.md").write_bytes(b"own")
    with for_a_model():
        assert (tmp_path / "own.md").read_bytes() == b"own"
        assert os.listdir(theirs.parent) == [theirs.name]
        subprocess.run([sys.executable, "-c", "", "own.md"], cwd=tmp_path, check=True)
    assert (theirs / f"{WORD}.md").read_bytes() == TEXT.encode()


def test_no_handler_takes_the_watch_s_stop_for_a_file_that_cannot_be_read(theirs: Path) -> None:
    def careful() -> str:
        try:
            return (theirs / f"{WORD}.md").read_text(encoding="utf-8")
        except Exception:  # noqa: BLE001 - what a gate does with a file it cannot read
            return "could not be read"

    with pytest.raises(Confidential), for_a_model():
        careful()


def test_the_watch_reaches_a_thread_of_a_command(theirs: Path) -> None:
    from concurrent.futures import ThreadPoolExecutor

    with pytest.raises(Confidential), for_a_model(), ThreadPoolExecutor(1) as pool:
        pool.submit((theirs / f"{WORD}.md").read_bytes).result()


def test_a_folder_above_it_stops_whole(
    theirs: Path, agent: None, capsys: pytest.CaptureFixture[str]
) -> None:
    """A report that left the marked folder out would be read as whole."""
    (theirs.parent / "own.md").write_bytes(b"# Own\n\nOf 10 adults, 5 fell.\n")
    assert main(["audit", str(theirs.parent), "--json"]) == 2
    out, err = capsys.readouterr()
    assert WORD not in out + err and "somebody else's paper" in err


def test_a_setting_that_leads_into_it_is_stopped(
    theirs: Path, tmp_path: Path, agent: None, capsys: pytest.CaptureFixture[str]
) -> None:
    ours = tmp_path / "ours"
    ours.mkdir()
    settings = {"title": "Ours", "paths": {"manuscript": os.path.relpath(theirs, ours)}}
    (ours / "paper.yaml").write_text(yaml.safe_dump(settings), encoding="utf-8")
    assert main(["check", str(ours)]) == 2
    out, err = capsys.readouterr()
    assert WORD not in out + err and "somebody else's paper" in err


@pytest.mark.parametrize("kind", [".md", ".tex", ".docx", ".pdf"])
def test_no_reading_of_a_paper_rests_on_a_program_alone(
    kind: str, theirs: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What a program opens by itself the watch does not see. So each reading opens the file in
    our own code first, and the watch stops it with nothing said of programs."""
    paper = theirs / f"v{kind}"
    paper.write_bytes(b"%PDF-1.4\n" if kind == ".pdf" else TEXT.encode())
    monkeypatch.setattr(confidential, "_given_to_a_program", lambda *_args: [])
    monkeypatch.setattr(confidential, "refused", lambda _args: None)
    monkeypatch.setenv("CLAUDECODE", "1")
    assert main(["audit", str(paper)]) == 2


# ----------------------------------------------------------------- who reads what is printed


def test_who_reads_what_a_command_prints(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(streams, "_job", "")
    assert not confidential.read_by_a_model()
    for name in confidential.AGENTS:
        monkeypatch.setenv(name, "1")
        assert confidential.read_by_a_model(), name
        # `serve` started from an agent's shell still runs what a person asks of the app.
        monkeypatch.setattr(streams, "_job", "1")
        assert not confidential.read_by_a_model(), name
        monkeypatch.setattr(streams, "_job", "")
        monkeypatch.delenv(name)
    monkeypatch.setattr(streams, "_job", streams.FOR_A_MODEL)
    assert confidential.read_by_a_model()


# ---------------------------------------------------------------------------- start and show


def test_start_makes_the_folder_marks_it_and_copies_the_paper(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    paper, more = tmp_path / "in" / "paper.docx", tmp_path / "in" / "supplement.pdf"
    paper.parent.mkdir()
    paper.write_bytes(b"the paper")
    more.write_bytes(b"the supplement")
    folder = tmp_path / "to review"
    assert main(["confidential", "start", str(folder), str(paper), str(more), "--json"]) == 0
    said = json.loads(capsys.readouterr().out)
    Draft202012Validator(load_schema("confidential")).validate(said)
    assert (folder / "version-1" / "paper.docx").read_bytes() == b"the paper"
    kept = yaml.safe_load((folder / MARK).read_text(encoding="utf-8"))
    files = ["version-1/paper.docx", "version-1/supplement.pdf"]
    assert kept["versions"] == [{"files": files}] == said["versions"]
    assert said["folder"] == str(folder) and said["since"] == str(kept["since"])
    assert said["started"]["copied_from"] == [str(paper), str(more)] and paper.exists()
    assert marked(folder / "version-1") is not None

    assert main(["confidential", "show", str(folder), "--json"]) == 0
    shown = json.loads(capsys.readouterr().out)
    assert shown["versions"] == said["versions"] and shown["gone"] == [] == shown["other"]


def test_the_mark_is_there_before_the_paper(tmp_path: Path, monkeypatch) -> None:
    paper, folder = tmp_path / "paper.md", tmp_path / "theirs"
    paper.write_bytes(b"x")
    seen = []

    def copy(_source, to):
        seen.append(marked(to))
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(shutil, "copyfile", copy)
    assert main(["confidential", "start", str(folder), str(paper)]) == 2
    assert seen[0] is not None and marked(folder) is not None


def test_start_takes_only_a_new_folder_outside_a_project(
    tmp_path: Path, theirs: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    paper = tmp_path / "paper.md"
    paper.write_bytes(b"x")
    full, project = tmp_path / "full", tmp_path / "project"
    full.mkdir()
    (full / "notes.txt").write_bytes(b"mine")
    project.mkdir()
    (project / "paper.yaml").write_bytes(b"title: x\n")
    for folder, said in [
        (full, "not empty"), (project / "theirs", "inside the project"),
        (theirs / "again", "somebody else's paper"), (paper, "a file"),
    ]:  # fmt: skip
        assert main(["confidential", "start", str(folder), str(paper)]) == 2, folder
        assert said in capsys.readouterr().err
    assert os.listdir(full) == ["notes.txt"] and not (project / "theirs").exists()


def test_start_keeps_nothing_of_a_paper_it_cannot_take(tmp_path: Path, capsys) -> None:
    good, folder = tmp_path / "a.md", tmp_path / "theirs"
    good.write_bytes(b"x")
    for given in ([tmp_path / "gone.docx"], [good, tmp_path / "gone.docx"], [good, good], []):
        assert main(["confidential", "start", str(folder), *map(str, given)]) == 2, given
        assert not folder.exists(), given
    capsys.readouterr()


def test_start_writes_the_rule_for_claude_code(tmp_path: Path) -> None:
    paper, folder = tmp_path / "a.md", tmp_path / "theirs"
    paper.write_bytes(b"x")
    assert main(["confidential", "start", str(folder), str(paper)]) == 0
    settings = json.loads((folder / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert "Read(/**)" in settings["permissions"]["deny"]


def test_show_says_what_is_gone_and_what_else_is_there(
    tmp_path: Path, theirs: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    paper, folder = tmp_path / "a.md", tmp_path / "to review"
    paper.write_bytes(b"x")
    assert main(["confidential", "start", str(folder), str(paper)]) == 0
    (folder / "version-1" / "a.md").unlink()
    (folder / "my notes.txt").write_bytes(b"mine")
    capsys.readouterr()
    assert main(["confidential", "show", str(folder), "--json"]) == 0
    shown = json.loads(capsys.readouterr().out)
    assert shown["gone"] == ["version-1/a.md"] and shown["other"] == ["my notes.txt"]
    # A mark that holds no list is a mark all the same, and a folder without one is none.
    assert main(["confidential", "show", str(theirs), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["versions"] is None
    assert main(["confidential", "show", str(tmp_path)]) == 2


def test_an_agent_may_start_one_and_is_told_nothing_of_the_paper(
    tmp_path: Path, agent: None, capsys: pytest.CaptureFixture[str]
) -> None:
    """Somebody says that a journal sent them a paper: the agent makes the folder, unread."""
    paper = tmp_path / "paper.md"
    paper.write_bytes(TEXT.encode())
    folder = tmp_path / "to review"
    assert main(["confidential", "start", str(folder), str(paper)]) == 0
    assert WORD not in "".join(capsys.readouterr())
    assert main(["confidential", "show", str(folder)]) == 2


# -------------------------------------------------------------------- a failure's own record


def test_a_failure_in_it_is_recorded_without_its_message(
    theirs: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from manuscript_guard import cli
    from manuscript_guard.diagnostics import crashes

    kept = tmp_path / "records"
    monkeypatch.setenv(crashes.FOLDER, str(kept))
    monkeypatch.delenv(crashes.DEBUG, raising=False)
    monkeypatch.delenv(crashes.OFF, raising=False)
    monkeypatch.delenv("CI", raising=False)

    def fails(_args):
        raise RuntimeError(f"cannot read the line: {WORD} in 120 adults")

    monkeypatch.setattr(cli, "cmd_audit", fails)
    assert main(["audit", str(theirs / f"{WORD}.md")]) == 2
    [record] = kept.glob("*.json")
    text = record.read_text(encoding="utf-8")
    assert "RuntimeError" in text and WORD not in text
