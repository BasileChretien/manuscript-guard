"""The paper's text, listed, read and saved through `serve` (`serve/texts.py`).

A front end with an editor asks for the files of the text, reads one with its digest, and saves
it against that digest. What is held here is what the desktop app's page promises
(`docs/serve.md`): a file opened and saved with no change is the same, byte for byte; a line that
was not touched keeps its ending; nothing is saved over a file that changed; a save waits for a
job that writes the text and for no other; and nothing outside the text's folder is read or
written, whatever a name or a link says.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import random
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

pytest.importorskip("pygls")

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hypothesis import given, settings  # noqa: E402
from hypothesis import strategies as st  # noqa: E402
from pygls.exceptions import JsonRpcInvalidParams  # noqa: E402
from test_serve import Serve  # noqa: E402
from test_serve_jobs import beating, endless  # noqa: E402

from manuscript_guard.cli import build_parser  # noqa: E402
from manuscript_guard.serve import declared, jobs, script_files, texts  # noqa: E402

MAIN = "manuscript/main.md"
REFUSED = -32602
CANCELLED = -32800


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@pytest.fixture(scope="module")
def served():
    server = Serve()
    yield server
    server.end()


@pytest.fixture
def paper(tmp_path: Path) -> Path:
    """A project with a main text and a supplement, and nothing else a gate would want."""
    root = tmp_path / "paper"
    (root / "manuscript" / "supplementary").mkdir(parents=True)
    (root / "analysis").mkdir()
    (root / "paper.yaml").write_text("title: A paper\n", encoding="utf-8")
    (root / "manuscript" / "main.md").write_bytes(b"# Results\n\nOne line.\n")
    (root / "manuscript" / "supplementary" / "S1.md").write_bytes(b"# Codes\n")
    return root


def read(server: Serve, root: Path, file: str = MAIN) -> dict:
    return server.ask("text/read", folder=str(root), file=file)


def save(server: Serve, root: Path, text: str, against: str, file: str = MAIN) -> dict:
    return server.ask("text/save", folder=str(root), file=file, text=text, digest=against)


# ---------------------------------------------------------------------------- the files


def test_the_files_of_the_text_are_listed_as_they_are_printed(served: Serve, paper: Path) -> None:
    (paper / "manuscript" / "a_part.md").write_bytes(b"A part.\n")
    (paper / "manuscript" / "_drafts").mkdir()
    (paper / "manuscript" / "_drafts" / "old.md").write_bytes(b"Old.\n")
    (paper / "manuscript" / "notes.txt").write_bytes(b"Notes.\n")
    said = served.ask("text/files", folder=str(paper))["result"]
    supplement = "manuscript/supplementary/S1.md"
    assert said == {
        "files": [
            {"file": file, "part": part, "format": "markdown",
             "digest": digest((paper / file).read_bytes()), "named_by": None}
            for file, part in ((MAIN, "main"), ("manuscript/a_part.md", "main"),
                               (supplement, "supplement"))
        ],
        "left_out": [],
        "unread": {"scripts": 0, "largest": []},
    }  # fmt: skip


def test_the_files_of_a_latex_text_are_its_tex_files(served: Serve, paper: Path) -> None:
    (paper / MAIN).unlink()
    folder = paper / "manuscript"
    (folder / "main.tex").write_bytes(
        b"\\documentclass{article}\n\\begin{document}\n\\input{b}\n\\input{a}\n\\end{document}\n")
    (folder / "a.tex").write_bytes(b"Second.\n")
    (folder / "b.tex").write_bytes(b"First.\n")
    (folder / "mgvalues.sty").write_bytes(b"% the values\n")
    said = served.ask("text/files", folder=str(paper))["result"]
    assert [(one["file"], one["format"]) for one in said["files"]] == [
        ("manuscript/main.tex", "latex"), ("manuscript/b.tex", "latex"),
        ("manuscript/a.tex", "latex")]  # fmt: skip
    assert read(served, paper, "manuscript/a.tex")["result"]["text"] == "Second.\n"


LATEX = b"\\documentclass{article}\n\\begin{document}\nOne line.\n\\end{document}\n"


@pytest.mark.parametrize("main", [None, b"\\documentclas{article}\nOne line.\n", b""],
                         ids=["gone", "its class mistyped", "emptied"])  # fmt: skip
def test_a_latex_text_with_no_main_file_to_read_can_still_be_saved(
    served: Serve, paper: Path, main: bytes | None
) -> None:
    """With no `\\documentclass` to say that it is LaTeX, the text was taken for Markdown, and no
    file of it could be saved, the main one included."""
    folder = paper / "manuscript"
    (paper / MAIN).unlink()
    (folder / "b.tex").write_bytes(b"First.\n")
    if main is not None:
        (folder / "main.tex").write_bytes(main)
    said = served.ask("text/files", folder=str(paper))["result"]["files"]
    named = {one["file"]: (one["part"], one["format"]) for one in said}
    assert named.pop("manuscript/supplementary/S1.md") == ("supplement", "markdown")
    assert named.pop("manuscript/b.tex") == ("main", "latex")
    assert named == ({} if main is None else {"manuscript/main.tex": ("main", "latex")})
    saved = save(served, paper, "Second.\n", digest(b"First.\n"), "manuscript/b.tex")
    assert saved["result"]["digest"] == digest(b"Second.\n")
    answer = save(served, paper, LATEX.decode(), digest(main or b""), "manuscript/main.tex")
    if main is None:
        assert answer["error"]["code"] == texts.CHANGED
        assert answer["error"]["data"] == {"file": "manuscript/main.tex", "digest": None}
    else:
        assert (folder / "main.tex").read_bytes() == LATEX and "result" in answer


@pytest.mark.parametrize("whole", [True, False])
def test_a_text_kept_outside_the_project_is_named_as_paper_yaml_says_it(
    served: Serve, paper: Path, whole: bool
) -> None:
    """`paper.yaml` may name one, on a mapped drive for one, or beside the project."""
    kept = paper.parent / "elsewhere"
    (paper / "manuscript").rename(kept)
    folder = kept.as_posix() if whole else "../elsewhere"
    settings = f"title: A paper\npaths: {{manuscript: '{folder}'}}\n"
    (paper / "paper.yaml").write_text(settings, encoding="utf-8")
    said = served.ask("text/files", folder=str(paper))["result"]
    main, supplement = f"{folder}/main.md", f"{folder}/supplementary/S1.md"
    assert [one["file"] for one in said["files"]] == [main, supplement]
    opened = read(served, paper, main)["result"]
    assert "result" in save(served, paper, "Mine.\n", opened["digest"], main)
    assert (kept / "main.md").read_bytes() == b"Mine.\n"
    gone = save(served, paper, "Mine.\n", "0", f"{folder}/none.md")["error"]
    assert (gone["code"], gone["data"]["digest"]) == (texts.CHANGED, None)
    for other in (paper / "paper.yaml", kept / "notes.txt", paper.parent / "none.md"):
        assert save(served, paper, "Mine.\n", "0", other.as_posix())["error"]["code"] == REFUSED


SUPPLEMENT = "manuscript/supplementary/S1.md"


def test_a_file_the_analysis_writes_is_not_the_papers_own_text(served: Serve, paper: Path) -> None:
    """The next run of the analysis would write over what is typed in it."""
    line = 'Path("manuscript/supplementary/S1.md").write_text(table)\n'
    (paper / "analysis" / "tables.py").write_text(line, encoding="utf-8")
    said = served.ask("text/files", folder=str(paper))["result"]
    assert [one["file"] for one in said["files"]] == [MAIN]
    assert said["left_out"] == [
        {"file": SUPPLEMENT, "why": "analysis", "script": "analysis/tables.py"}]  # fmt: skip
    was = (paper / SUPPLEMENT).read_bytes()
    for answer in (read(served, paper, SUPPLEMENT),
                   save(served, paper, "Mine.\n", digest(was), SUPPLEMENT)):  # fmt: skip
        assert answer["error"]["code"] == REFUSED
        assert "analysis/tables.py" in answer["error"]["message"]
    assert (paper / SUPPLEMENT).read_bytes() == was


def test_a_file_a_script_only_names_is_the_papers_own_and_said_to_be_named(
    served: Serve, paper: Path
) -> None:
    """It may be written there, and nothing shows it: the person is told, and is not kept out."""
    line = 'out <- "manuscript/supplementary/S1.md"\nwriteLines(table, out)\n'
    (paper / "analysis" / "tables.R").write_text(line, encoding="utf-8")
    said = served.ask("text/files", folder=str(paper))["result"]
    assert [(one["file"], one["named_by"]) for one in said["files"]] == [
        (MAIN, None), (SUPPLEMENT, "analysis/tables.R")]  # fmt: skip
    opened = read(served, paper, SUPPLEMENT)["result"]
    assert "result" in save(served, paper, "Mine.\n", opened["digest"], SUPPLEMENT)


@pytest.mark.parametrize(
    ("line", "named_by"),
    [("writeLines(all, 'manuscript/main.md')", "analysis/all.R"),
     ("count_words('manuscript/main.md')", "analysis/all.R"),
     ("count_words('manuscript/results.md')", None)],
)  # fmt: skip
def test_the_main_file_is_the_author_s_whatever_a_script_does(
    served: Serve, paper: Path, line: str, named_by: str | None
) -> None:
    (paper / "analysis" / "all.R").write_text(line + "\n", encoding="utf-8")
    said = served.ask("text/files", folder=str(paper))["result"]
    assert (said["files"][0]["file"], said["files"][0]["named_by"]) == (MAIN, named_by)
    assert said["left_out"] == []


def test_a_file_whose_name_a_script_puts_together_is_not_seen_to_be_the_analysis_s(
    served: Serve, paper: Path
) -> None:
    """Known gaps: no script says which files it writes, and this one names none."""
    line = 'writeLines(table, paste0("manuscript/supplementary/S", 1, ".md"))\n'
    (paper / "analysis" / "tables.R").write_text(line, encoding="utf-8")
    said = served.ask("text/files", folder=str(paper))["result"]
    assert len(said["files"]) == 2 and said["left_out"] == []
    assert all(one["named_by"] is None for one in said["files"])


# ------------------------------------------------------------------- kept as it is typed


KINDS = {
    "lf": b"# One\n\nTwo.\n",
    "crlf": b"# One\r\n\r\nTwo.\r\n",
    "cr": b"# One\r\rTwo.\r",
    "mixed": b"# One\r\n\nTwo.\rThree.\n\r\nFour.\r\n",
    "no last line end": b"# One\n\nTwo.",
    "mixed, no last line end": b"One.\r\nTwo.\nThree.",
    "a mark at its start": b"\xef\xbb\xbf# One\r\n\nTwo.\n",
    "empty": b"",
    "a mark alone": b"\xef\xbb\xbf",
    "one line end": b"\r\n",
    "line breaks that are none": "One\u2028two\x85three\x0cfour\x0bfive.\n".encode(),
    "japanese": "結果は一つ。\r\n二つ目の行。\n".encode(),
}


@pytest.mark.parametrize("was", KINDS.values(), ids=KINDS.keys())
def test_a_file_opened_and_saved_with_no_change_is_the_same(
    served: Serve, paper: Path, was: bytes
) -> None:
    """Byte for byte, and it is not written at all: OneDrive has nothing to send."""
    path = paper / MAIN
    path.write_bytes(was)
    before = path.stat().st_mtime_ns
    opened = read(served, paper)["result"]
    assert opened["digest"] == digest(was) and opened["file"] == MAIN
    assert "\r" not in opened["text"] and not opened["text"].startswith("\ufeff")
    kept = save(served, paper, opened["text"], opened["digest"])
    assert kept["result"] == {"file": MAIN, "digest": digest(was)}
    assert path.read_bytes() == was
    assert path.stat().st_mtime_ns == before


@pytest.mark.parametrize(
    ("was", "text", "then"),
    [
        (b"a\r\nb\r\n", "a\nnew\nb\n", b"a\r\nnew\r\nb\r\n"),
        (b"a\r\nb\nc\n", "a!\nb\nc\n", b"a!\r\nb\nc\n"),  # a line changed keeps its own too
        (b"a\r\nb\nc\r\n", "b\nc\n", b"b\nc\r\n"),
        (b"a\r\nb\nc\r\n", "a\nb\nnew\nc\n", b"a\r\nb\nnew\nc\r\n"),
        (b"a\r\n\nb\r\n\nc", "a\n\nnew\n\nb\n\nc", b"a\r\n\nnew\n\nb\r\n\nc"),
        (b"a\nb\r\nc", "a\nb\nc\n", b"a\nb\r\nc\r\n"),  # the last line had none to keep
        (b"a\nb\r\n", "a\nb", b"a\nb"),
        (b"a", "a\nb\n", b"a\nb\n"),
        (b"\xef\xbb\xbfa\r\n", "b\n", b"\xef\xbb\xbfb\r\n"),
        (b"a\r\n", "a\r\nb\r\n", b"a\r\nb\r\n"),  # an editor that gives the file's own endings
        (b"a\nb\r\n", "", b""),
    ],
)  # fmt: skip
def test_a_line_that_was_not_touched_keeps_its_ending(was: bytes, text: str, then: bytes) -> None:
    assert texts.as_saved(was, text) == then


def _mixed(lines: list[str]) -> bytes:
    ends = random.Random(1).choices(["\n", "\r\n"], k=len(lines))
    return "".join(line + end for line, end in zip(lines, ends, strict=True)).encode()


@pytest.mark.timing
@pytest.mark.parametrize("kinds", [2, 100, 1_000, 300_000])
def test_a_long_file_of_two_endings_is_saved_in_a_moment(kinds: int) -> None:
    """A line said very often was looked for at each place it is said: a million short lines
    changed at both ends held the save for hours."""
    draw = random.Random(2)
    lines = [str(draw.randrange(kinds)) for _ in range(300_000)]
    begun = time.perf_counter()
    saved = texts.as_saved(_mixed(lines), "\n".join(["first", *lines, "last", ""]))
    taken = time.perf_counter() - begun
    assert taken < 30, f"{taken:.1f} s"
    assert saved.decode().replace("\r\n", "\n").split("\n") == ["first", *lines, "last", ""]


def test_a_long_file_changed_at_both_ends_keeps_the_ending_of_each_line() -> None:
    """As a short one does, where most of its lines are said once or a few times."""
    lines = [f"line {number % 5_000}" for number in range(20_000)]
    was = _mixed(lines)
    saved = texts.as_saved(was, "\n".join(["first", *lines, "last", ""]))
    assert saved.split(b"first", 1)[1].split(b"\n", 1)[1].startswith(was)


def test_in_a_long_file_a_line_said_very_often_takes_the_ending_at_its_place() -> None:
    lines = [str(number % 2) for number in range(20_000)]
    was = _mixed(lines)
    assert texts.as_saved(was, "\n".join([*lines, ""])) == was
    now = texts.as_saved(was, "\n".join(["first", *lines, "last", ""]))
    ends = [line.endswith(b"\r\n") for line in was.splitlines(keepends=True)]
    assert [line.endswith(b"\r\n") for line in now.splitlines(keepends=True)][:20_000] == ends


ENDS = st.sampled_from(["\n", "\r\n", "\r"])


@settings(max_examples=200, deadline=None)
@given(st.lists(ENDS, min_size=1, max_size=30), st.data())
def test_a_line_that_was_not_touched_keeps_its_ending_whatever_was_done(
    ends: list[str], data: st.DataObject
) -> None:
    """Lines are taken away, changed and added anywhere in a file of every ending."""
    lines = [f"line {number}" for number in range(len(ends))]
    was = "".join(line + end for line, end in zip(lines, ends, strict=True)).encode()
    now: list[str] = []
    for line in lines:
        now += {"keep": [line], "drop": [], "change": [line + "!"], "add": ["new", line]}[
            data.draw(st.sampled_from(["keep", "drop", "change", "add"]))
        ]
    saved = texts.as_saved(was, "".join(line + "\n" for line in now))
    assert saved.decode().replace("\r\n", "\n").replace("\r", "\n").split("\n")[:-1] == now
    for line, end in zip(lines, ends, strict=True):
        if line in now:
            after = saved.decode().split(line, 1)[1] if line + "!" not in now else ""
            assert after.startswith(end) and not (end == "\r" and after.startswith("\r\n"))


# ---------------------------------------------------------------- how much is looked through


def _refused(root: Path, *requests: str) -> str:
    """What each request for the text of `root` is refused with, the same for all of them."""
    said = set()
    for request in requests or (texts.FILES, texts.READ, texts.SAVE):
        given = {"folder": str(root), "file": MAIN, "text": "Mine.\n", "digest": "0" * 64}
        work = {texts.FILES: texts.files, texts.READ: texts.read, texts.SAVE: texts.save}[request]
        with pytest.raises(JsonRpcInvalidParams) as refusal:
            work(texts.asked(given, request))
        said.add(str(refusal.value))
    (one,) = said
    return one


def test_a_text_folder_too_large_to_look_through_is_refused(
    paper: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`paths.manuscript` may name a whole disk, and nothing can stop a look once it began."""
    monkeypatch.setattr(texts, "MOST", 12)
    many = paper / "manuscript" / "figures"
    many.mkdir()
    for number in range(7):
        (many / f"{number}.png").touch()
    assert texts.files(texts.Asked(paper))["files"]
    for number in range(7, 20):
        (many / f"{number}.png").touch()
    said = _refused(paper)
    assert "manuscript" in said and "12 files and folders" in said


def test_an_analysis_too_large_to_look_through_is_refused(
    paper: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The scripts say which files are not to be typed in, so none is said to be free unread."""
    monkeypatch.setattr(texts, "MOST", 12)
    for folder in ("renv", ".cache", "out"):
        (paper / "analysis" / folder).mkdir()
        for number in range(20 if folder != "out" else 5):
            (paper / "analysis" / folder / f"{number}.rds").touch()
    assert texts.files(texts.Asked(paper))["files"], "an installed library is not looked through"
    (paper / "figures").mkdir()
    for number in range(9):
        (paper / "figures" / f"{number}.png").touch()
    said = _refused(paper)
    assert "analysis/ and figures/" in said and "12 files and folders" in said


def test_a_text_of_more_files_than_a_paper_has_is_refused(
    paper: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each script is searched for the name of each file, at every request."""
    monkeypatch.setattr(texts, "MOST_TEXTS", 4)
    for folder in ("_drafts", ".venv", "more"):
        (paper / "manuscript" / folder).mkdir()
        for number in range(2 if folder == "more" else 9):
            (paper / "manuscript" / folder / f"{number}.md").touch()
    assert len(texts.files(texts.Asked(paper))["files"]) == 4, "what is set aside does not count"
    (paper / "manuscript" / "more" / "2.md").touch()
    assert "4 files of text" in _refused(paper)


def _beside_node_modules(paper: Path, main: str, says: bytes, other: str) -> str:
    """The paper with its text at the root of the project, in `main`, and nine other files so named
    in `node_modules`. The name of the main file is given back."""
    (paper / MAIN).unlink()
    (paper / "manuscript" / "supplementary" / "S1.md").unlink()
    (paper / "paper.yaml").write_text("title: A\npaths:\n  manuscript: .\n", encoding="utf-8")
    (paper / main).write_bytes(says)
    for number in range(9):
        folder = paper / "node_modules" / f"p{number}"
        folder.mkdir(parents=True)
        (folder / other).write_bytes(b"0" * 500)
    return main


@pytest.mark.parametrize("limit, most", [("MOST_TEXTS", 4), ("LARGEST", 1_000)])
@pytest.mark.parametrize(
    "main, says, other",
    [("main.tex", b"\\documentclass{article}\n", "README.md"),
     ("main.md", b"# Results\n", "guide.tex")],
    ids=["latex", "markdown"],
)  # fmt: skip
def test_only_the_files_of_the_paper_s_own_format_count(
    paper: Path, monkeypatch: pytest.MonkeyPatch, main: str, says: bytes, other: str,
    limit: str, most: int,
) -> None:  # fmt: skip
    """A LaTeX paper at the root of its project was refused for the README of each package in the
    `node_modules` beside it, which are no text of its own."""
    _beside_node_modules(paper, main, says, other)
    monkeypatch.setattr(texts, limit, most)
    assert [one["file"] for one in texts.files(texts.Asked(paper))["files"]] == [main]
    was = texts.read(texts.Asked(paper, main))
    assert was["text"] == says.decode()
    texts.save(texts.Asked(paper, main, was["text"] + "Mine.\n", was["digest"]))
    assert (paper / main).read_bytes() == says + b"Mine.\n"


@pytest.mark.parametrize(
    "main, says", [("main.md", b"# Results\n"), ("main.tex", b"\\documentclas{article}\n")],
    ids=["markdown", "no main file says which"],
)  # fmt: skip
def test_a_paper_whose_format_is_that_of_a_library_beside_it_is_refused(
    paper: Path, monkeypatch: pytest.MonkeyPatch, main: str, says: bytes
) -> None:
    """A README is a file of a Markdown paper's text where the text's folder is the project's own
    (Known gaps): what is refused is said, with what to do."""
    _beside_node_modules(paper, main, says, "README.md")
    monkeypatch.setattr(texts, "MOST_TEXTS", 4)
    said = _refused(paper)
    assert "4 files of text" in said and "a folder of its own" in said


@pytest.mark.parametrize("name", ["main.md", "supplementary/S1.md", "notes/a.sty"])
def test_a_text_too_large_to_edit_is_refused(
    paper: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    """All of it is read at each request, and a file of any size is one a link can lead to."""
    monkeypatch.setattr(texts, "LARGEST", 1_000)
    if name.endswith(".sty"):
        (paper / MAIN).unlink()
        (paper / "manuscript" / "main.tex").write_bytes(b"\\documentclass{article}\n")
        (paper / "manuscript" / "notes").mkdir()
    (paper / "manuscript" / "picture.png").write_bytes(b"0" * 5_000)
    (paper / "manuscript" / "_old").mkdir()
    (paper / "manuscript" / "_old" / "a.md").write_bytes(b"0" * 5_000)
    assert texts.files(texts.Asked(paper))["files"]
    (paper / "manuscript" / name).write_bytes(b"0" * 1_001)
    said = _refused(paper)
    assert "manuscript" in said and "of text" in said


def test_a_main_file_too_large_is_not_read_for_its_format(
    paper: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (paper / MAIN).unlink()
    (paper / "manuscript" / "main.tex").write_bytes(b"\\documentclass{article}\n" + b"0" * 1_000)
    monkeypatch.setattr(texts, "LARGEST", 1_000)
    monkeypatch.setattr(texts, "latex_entry", lambda _folder: pytest.fail("it was read"))
    assert "1,000 bytes of text" in _refused(paper)


def test_a_paper_yaml_too_large_to_be_one_is_refused(paper: Path) -> None:
    """Its parser takes the square of the length for some of what it may hold."""
    (paper / "paper.yaml").write_text("title: A\n#" + "x" * texts.LARGEST_SETTINGS, "utf-8")
    assert "paper.yaml" in _refused(paper)


def test_a_paper_yaml_of_aliases_without_end_is_refused(paper: Path) -> None:
    lines = ["a0: &a0 [x, x, x, x, x, x, x, x, x, x]"]
    lines += [f"a{n}: &a{n} [{', '.join([f'*a{n - 1}'] * 10)}]" for n in range(1, 30)]
    (paper / "paper.yaml").write_text("\n".join(lines), encoding="utf-8")
    assert "aliases" in _refused(paper)


def test_the_largest_scripts_are_left_where_all_are_more_than_is_read(
    paper: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A notebook that holds its pictures is read last: no notebook is seen to write a file,
    and one that is not read is one less to say beside it."""
    (paper / "manuscript" / "t1.md").write_bytes(b"1\n")
    (paper / "manuscript" / "t2.md").write_bytes(b"1\n")
    (paper / "analysis" / "z.R").write_text("writeLines(tab, 'manuscript/t1.md')\n", "utf-8")
    long = paper / "analysis" / "a.R"
    long.write_text("# manuscript/t2.md\n" + "x <- 1\n" * 200, "utf-8")
    monkeypatch.setattr(texts, "SCRIPTS", 1_000)

    def said() -> tuple[list, dict]:
        found = texts.files(texts.Asked(paper))
        named = {one["file"]: one["named_by"] for one in found["files"]}
        return [one["file"] for one in found["left_out"]], named

    def unread() -> dict:
        return texts.files(texts.Asked(paper))["unread"]

    left_out, named = said()
    assert left_out == ["manuscript/t1.md"] and named["manuscript/t2.md"] is None
    assert unread() == {"scripts": 1, "largest": ["analysis/a.R"]}
    monkeypatch.setattr(texts, "SCRIPTS", 2_000)
    left_out, named = said()
    assert left_out == ["manuscript/t1.md"] and named["manuscript/t2.md"] == "analysis/a.R"
    assert unread() == {"scripts": 0, "largest": []}
    # And so they are where the files of the text are many: each is looked for in each script.
    monkeypatch.setattr(texts, "LOOKS", 4 * (2 * texts._SHORT + 1_000))
    assert said() == (["manuscript/t1.md"], {**named, "manuscript/t2.md": None})
    assert unread() == {"scripts": 1, "largest": ["analysis/a.R"]}


def test_the_answer_says_how_many_scripts_were_not_read_and_names_the_largest(
    paper: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Those left for their size and those left while they were looked through, largest first, and
    ten names at most: there may be as many scripts as files are looked through."""
    for number in range(14):
        code = f"open('manuscript/{number}.md', 'w')\n" + "x = 1\n" * (100 + number)
        (paper / "analysis" / f"{number}.py").write_bytes(code.encode())
        (paper / "manuscript" / f"{number}.md").write_bytes(b"1\n")
    sizes = [(paper / "analysis" / f"{number}.py").stat().st_size for number in range(14)]
    monkeypatch.setattr(texts, "SCRIPTS", sum(sizes[:12]))
    monkeypatch.setattr(script_files, "_READ", 700)
    said = texts.files(texts.Asked(paper))
    assert [one["file"] for one in said["left_out"]] == ["manuscript/0.md"]
    assert said["unread"] == {
        "scripts": 13, "largest": [f"analysis/{number}.py" for number in range(13, 3, -1)]
    }  # fmt: skip


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="no pipe with a name here")
@pytest.mark.parametrize("to", ["/dev/zero", None, "/proc/self/pagemap"],
                         ids=["device", "pipe", "made up as it is read"])  # fmt: skip
@pytest.mark.parametrize("name", ["paper.yaml", "manuscript/main.tex", "manuscript/more.sty",
                                  "manuscript/more.md", "analysis/a.R"])  # fmt: skip
def test_what_is_no_file_is_not_read(paper: Path, name: str, to: str | None) -> None:
    """A device gives bytes without end, a pipe none until somebody writes to it, and what Linux
    makes up as it is read says that it is a file of no bytes. In a
    process of its own: where it fails, it fills the memory or never ends. macOS takes no limit on
    the memory, so there it is the time that ends it."""
    if name.endswith((".tex", ".sty")):
        (paper / MAIN).unlink()
        (paper / "manuscript" / "main.tex").write_bytes(b"\\documentclass{article}\n")
    if to and not os.path.exists(to):
        pytest.skip("this system has no such file")
    (paper / name).unlink(missing_ok=True)
    os.symlink(to, paper / name) if to else os.mkfifo(paper / name)
    code = (
        "import resource, sys\nfrom pathlib import Path\n"
        "if sys.platform == 'linux':\n"
        "    resource.setrlimit(resource.RLIMIT_AS, (2_000_000_000,) * 2)\n"
        "from manuscript_guard.serve import texts\n"
        "asked = texts.Asked(Path(sys.argv[1]))\n"
        "try:\n    print([one['file'] for one in texts.files(asked)['files']])\n"
        "except Exception as error:\n    print(type(error).__name__, error)\n"
    )
    done = subprocess.run([sys.executable, "-c", code, str(paper)], capture_output=True,
                          text=True, timeout=60)  # fmt: skip
    assert done.returncode == 0, done.stderr[-500:]
    if name == "analysis/a.R" and to != "/proc/self/pagemap":  # passed over, as it is no file
        assert done.stdout.startswith("['manuscript/main.md'")
    else:
        assert "JsonRpcInvalidParams" in done.stdout and name.split("/")[-1] in done.stdout


# ----------------------------------------------------------------- saved against a digest


def test_a_line_typed_is_saved_and_the_next_save_is_against_the_new_digest(
    served: Serve, paper: Path
) -> None:
    opened = read(served, paper)["result"]
    first = save(served, paper, opened["text"] + "Two.\n", opened["digest"])["result"]
    assert (paper / MAIN).read_bytes() == b"# Results\n\nOne line.\nTwo.\n"
    assert first["digest"] == digest((paper / MAIN).read_bytes())
    second = save(served, paper, opened["text"] + "Three.\n", first["digest"])["result"]
    assert (paper / MAIN).read_bytes() == b"# Results\n\nOne line.\nThree.\n"
    assert second["digest"] == read(served, paper)["result"]["digest"]
    assert not list(paper.rglob("*.tmp"))


@pytest.mark.parametrize("now", [b"A co-author's.\n", None], ids=["changed", "gone"])
def test_a_file_that_changed_is_not_written_over(
    served: Serve, paper: Path, now: bytes | None
) -> None:
    """The answer gives the digest of what is there, so that the front end can show both."""
    opened = read(served, paper)["result"]
    if now is None:
        (paper / MAIN).unlink()
    else:
        (paper / MAIN).write_bytes(now)
    answer = save(served, paper, "Mine.\n", opened["digest"])["error"]
    assert answer["code"] == texts.CHANGED
    assert answer["data"] == {"file": MAIN, "digest": None if now is None else digest(now)}
    assert ((paper / MAIN).read_bytes() if now is not None else None) == now
    assert (paper / MAIN).exists() == (now is not None)


def test_of_two_saves_at_once_against_one_digest_one_is_refused(served: Serve, paper: Path) -> None:
    opened = read(served, paper)["result"]
    asked = [
        served.start("text/save", folder=str(paper), file=MAIN, text=f"{n}.\n",
                     digest=opened["digest"])
        for n in range(6)
    ]  # fmt: skip
    answers = [served.answer(one) for one in asked]
    kept = [n for n, one in enumerate(answers) if "result" in one]
    assert len(kept) == 1
    assert (paper / MAIN).read_bytes() == b"%d.\n" % kept[0]
    assert all(one["error"]["code"] == texts.CHANGED for one in answers if "error" in one)


@pytest.mark.parametrize("held_for", [2, 1000])
def test_a_file_another_program_holds_is_said_to_be_held(
    paper: Path, monkeypatch: pytest.MonkeyPatch, held_for: int
) -> None:
    """OneDrive and Word hold a file on Windows: for a moment, which is waited for, or longer."""
    tries, real = [], os.replace

    def replace(new, place) -> None:
        tries.append(place)
        if len(tries) < held_for:
            raise PermissionError(13, "Permission denied")
        real(new, place)

    monkeypatch.setattr(os, "replace", replace)
    was = (paper / MAIN).read_bytes()
    asked = texts.Asked(paper, MAIN, "Mine.\n", digest(was))
    if held_for == 2:
        assert texts.save(asked) == {"file": MAIN, "digest": digest(b"Mine.\n")}
        return
    with pytest.raises(jobs.Refused, match="could not be written") as refused:
        texts.save(asked)
    assert refused.value.code == texts.NOT_SAVED
    assert (paper / MAIN).read_bytes() == was
    assert not list(paper.rglob("*.tmp"))


@pytest.mark.parametrize("held_for", [2, 1000])
def test_a_file_that_cannot_be_read_is_not_said_to_be_gone(
    paper: Path, monkeypatch: pytest.MonkeyPatch, held_for: int
) -> None:
    was, real, tries = (paper / MAIN).read_bytes(), Path.read_bytes, []

    def held(path: Path) -> bytes:
        if path.name == "main.md" and len(tries) < held_for:
            tries.append(path)
            raise PermissionError(13, "Permission denied")
        return real(path)

    monkeypatch.setattr(Path, "read_bytes", held)
    asked = texts.Asked(paper, MAIN, "Mine.\n", digest(was))
    if held_for == 2:
        assert texts.save(asked)["digest"] == digest(b"Mine.\n") and len(tries) == 2
        return
    with pytest.raises(jobs.Refused, match="cannot be read .Permission denied.") as refused:
        texts.save(asked)
    assert refused.value.code == texts.NOT_SAVED
    assert real(paper / MAIN) == was


# -------------------------------------------------------------- nothing but the text


@pytest.mark.parametrize(
    "name",
    ["paper.yaml", "manuscript/../paper.yaml", "../secret.md", "manuscript/../../secret.md",
     "{outside}", "manuscript", "", ".", "manuscript/_drafts/old.md", "manuscript/none.md",
     "manuscript/main.md/", "./manuscript/main.md", "manuscript//main.md", "manuscript/main.md.",
     "manuscript/main.md::$DATA", "manuscript/notes.txt", "manuscript/.main.md"],
)  # fmt: skip
def test_a_name_that_is_not_listed_is_neither_read_nor_written(
    served: Serve, paper: Path, name: str
) -> None:
    outside = paper.parent / "secret.md"
    outside.write_bytes(b"A secret.\n")
    (paper / "manuscript" / "_drafts").mkdir()
    for other in ("_drafts/old.md", "notes.txt", ".main.md"):
        (paper / "manuscript" / other).write_bytes(b"Not the text.\n")
    before = {path: path.read_bytes() for path in paper.parent.rglob("*") if path.is_file()}
    name = name.format(outside=outside)
    assert read(served, paper, name)["error"]["code"] == REFUSED
    for was in set(before.values()):
        answer = save(served, paper, "Mine.\n", digest(was), name)["error"]
        # One that is written as a file of the text is, and is not there, is said to be gone.
        gone = {"file": name, "digest": None} if name == "manuscript/none.md" else None
        assert answer.get("data") == gone, answer
        assert answer["code"] == (REFUSED if gone is None else texts.CHANGED)
    assert {path: path.read_bytes() for path in before} == before
    assert not list(paper.parent.rglob("*.tmp"))


def _linked(link: Path, to: Path) -> None:
    """`link` leading to `to`: a symbolic link, or on Windows a junction, which needs no right
    a person does not have."""
    if os.name == "nt" and to.is_dir():
        done = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(to)],
                              capture_output=True, timeout=60)  # fmt: skip
        assert done.returncode == 0, done.stderr
        return
    try:
        link.symlink_to(to, target_is_directory=to.is_dir())
    except OSError:
        pytest.skip("this system lets nobody make a link here")


@pytest.mark.parametrize("kind", ["folder", "file"])
def test_a_link_out_of_the_texts_folder_is_not_followed(
    served: Serve, paper: Path, kind: str
) -> None:
    outside = paper.parent / "outside"
    outside.mkdir()
    (outside / "secret.md").write_bytes(b"A secret.\n")
    if kind == "folder":
        _linked(paper / "manuscript" / "more", outside)
        name = "manuscript/more/secret.md"
    else:
        name = "manuscript/more.md"
        _linked(paper / name, outside / "secret.md")
    said = served.ask("text/files", folder=str(paper))["result"]
    assert [one["file"] for one in said["files"]] == [MAIN, "manuscript/supplementary/S1.md"]
    # A folder that is a link is walked by some Pythons and not by others.
    assert said["left_out"] in ([], [{"file": name, "why": "link", "script": None}])
    assert read(served, paper, name)["error"]["code"] == REFUSED
    against = digest(b"A secret.\n")
    assert save(served, paper, "Mine.\n", against, name)["error"]["code"] == REFUSED
    assert (outside / "secret.md").read_bytes() == b"A secret.\n"
    if kind == "folder":  # nor is it said what is not there
        missing = save(served, paper, "Mine.\n", against, "manuscript/more/none.md")["error"]
        assert missing["code"] == REFUSED


@pytest.mark.parametrize("folder", ["..", ".", "up"])
def test_a_link_out_of_the_project_is_not_the_papers_own_where_the_text_is_kept_above_it(
    served: Serve, paper: Path, folder: str
) -> None:
    """The text's folder is then more than the project, and the name of the link says that the
    file is in the project: a person would type in a file of another one."""
    (paper / "paper.yaml").write_text(f"paths:\n  manuscript: {folder}\n", encoding="utf-8")
    if folder == "up":
        if os.name == "nt":
            pytest.skip("a junction to a folder above it is entered again and again, for minutes")
        _linked(paper / "up", paper.parent)
    (paper.parent / "other").mkdir()
    (paper.parent / "other" / "b.md").write_bytes(b"Another's.\n")
    _linked(paper / "more", paper.parent / "other")
    here = {"..": "../paper/", ".": "", "up": "up/paper/"}[folder]
    said = served.ask("text/files", folder=str(paper))["result"]
    names = [one["file"] for one in said["files"]]
    assert here + MAIN in names and here + "more/b.md" not in names
    assert (f"{folder}/other/b.md" in names) == (folder != ".")
    assert read(served, paper, here + "more/b.md")["error"]["code"] == REFUSED
    assert "result" in read(served, paper, here + MAIN)


def test_a_text_folder_that_is_a_link_is_the_texts_folder(served: Serve, paper: Path) -> None:
    """An author may keep the text in a folder of its own, a clone of Overleaf's, and link it."""
    kept = paper.parent / "overleaf"
    (paper / "manuscript").rename(kept)
    _linked(paper / "manuscript", kept)
    opened = read(served, paper)["result"]
    assert "result" in save(served, paper, opened["text"] + "Two.\n", opened["digest"])
    assert (kept / "main.md").read_bytes().endswith(b"Two.\n")


def test_a_file_that_is_not_utf_8_is_refused_with_what_is_wrong(served: Serve, paper: Path) -> None:
    (paper / MAIN).write_bytes("Café.\n".encode("cp1252"))
    answer = read(served, paper)["error"]
    assert answer["code"] == REFUSED
    assert "main.md" in answer["message"] and "UTF-8" in answer["message"]
    assert len(served.ask("text/files", folder=str(paper))["result"]["files"]) == 2


@pytest.mark.parametrize(
    ("request_", "given", "says"),
    [
        ("text/files", {"folder": 3}, "folder"),
        ("text/read", {}, "file"),
        ("text/read", {"file": 3}, "file"),
        ("text/save", {"file": MAIN, "text": "a"}, "digest"),
        ("text/save", {"file": MAIN, "text": ["a"], "digest": "0"}, "text"),
        ("text/save", {"file": MAIN, "text": "half \ud83d", "digest": "0"}, "text"),
        ("text/reworded", {"file": MAIN, "text": "a"}, "digest"),
    ],
)
def test_a_request_of_another_shape_is_refused(
    served: Serve, paper: Path, request_: str, given: dict, says: str
) -> None:
    answer = served.ask(request_, **{"folder": str(paper), **given})["error"]
    assert answer["code"] == REFUSED and says in answer["message"]


def test_the_text_of_a_save_that_is_refused_is_in_no_log(paper: Path) -> None:
    """`serve` writes its log on its standard error, which a front end may keep in a file."""
    server, typed = Serve(), "Words nobody has published."
    assert save(server, paper, typed, "0")["error"]["code"] == texts.CHANGED
    assert save(server, paper, typed, "0", "paper.yaml")["error"]["code"] == REFUSED
    assert server.ask("text/save", folder=str(paper), file=3, text=typed)["error"]
    assert reworded(server, paper, typed, "0")["error"]["code"] == texts.CHANGED
    waits = server.start("text/save", folder=str(paper), file=MAIN, text=typed, digest="0")
    server.cancel(waits)
    server.answer(waits)
    # A message of another version is answered by nobody, and pygls logs it.
    given = {"folder": str(paper), "file": MAIN, "text": typed, "digest": "0"}
    for version in ({"jsonrpc": "1.0"}, {}):
        server.send({**version, "id": 1, "method": "text/save", "params": given})
    assert "result" in read(server, paper)
    server.end()
    assert typed not in repr(texts.Asked(paper, MAIN, typed, "0"))
    assert typed.encode() not in b"".join([*server.said, *server.frames])


def test_a_folder_that_holds_no_paper_is_refused(served: Serve, tmp_path: Path) -> None:
    for folder in (tmp_path, tmp_path / "none"):
        answer = served.ask("text/files", folder=str(folder))["error"]
        assert answer["code"] == REFUSED and str(folder.name) in answer["message"]


# ------------------------------------------------------------- compared, and in no file yet

BOUND = (
    "# Results\n\nThe risk was {{results.ror.point}} [@lee2019].\n\n"
    "Of 120 patients, 14 may have had the event.\n"
)


def reworded(server: Serve, root: Path, text: str, against: str, file: str = MAIN) -> dict:
    return server.ask("text/reworded", folder=str(root), file=file, text=text, digest=against)


@pytest.fixture
def bound(served: Serve, paper: Path) -> dict:
    """The paper with a binding, a citation and two numbers in its main text, as it is read."""
    (paper / MAIN).write_bytes(BOUND.encode())
    return read(served, paper)["result"]


@pytest.mark.parametrize(
    ("was", "now", "codes"),
    [
        ("The risk was", "We found a risk of", []),
        ("{{results.ror.point}}", "{{results.ror.lower}}", ["fact-lost", "fact-new"]),
        (" [@lee2019]", "", ["fact-lost"]),
        ("120", "102", ["fact-lost", "fact-new"]),
    ],
    ids=["words", "binding", "citation", "number"],
)
def test_a_text_in_no_file_is_compared_with_its_file(
    served: Serve, paper: Path, bound: dict, was: str, now: str, codes: list[str]
) -> None:
    """What a person is shown before a change is taken. Nothing is written for it."""
    text = bound["text"].replace(was, now)
    before = {path: path.stat().st_mtime_ns for path in paper.rglob("*")}
    answer = reworded(served, paper, text, bound["digest"])["result"]
    assert answer["file"] == MAIN
    report = answer["report"]
    assert sorted(one["code"] for one in report["findings"]) == codes
    assert report["ok"] is not bool(codes)
    assert {path: path.stat().st_mtime_ns for path in paper.rglob("*")} == before


def test_what_is_gone_stands_on_no_line_of_the_text_given(
    served: Serve, paper: Path, bound: dict
) -> None:
    """Its message counts the lines of the file as it was read; a front end places it on none."""
    was = bound["text"].index("[@lee2019]")
    text = "Two lines\n\nare put before.\n\n" + bound["text"].replace(" [@lee2019]", "")
    [gone] = [one for one in
              reworded(served, paper, text, bound["digest"])["result"]["report"]["findings"]
              if one["code"] == "fact-lost"]  # fmt: skip
    line = bound["text"].count("\n", 0, was) + 1
    assert gone["line"] is None and f"on line {line} before the edit" in gone["message"]


def test_the_comparison_is_the_one_the_command_makes(
    served: Serve, paper: Path, bound: dict, capsys
) -> None:
    """Once saved, `reworded FILE --before COPY --json` says the same of it, word for word."""
    from manuscript_guard.cli import main

    text = bound["text"].replace("14 may have had", "14 had")
    said = reworded(served, paper, text, bound["digest"])["result"]["report"]
    copy = paper / "before.md"
    copy.write_bytes((paper / MAIN).read_bytes())
    save(served, paper, text, bound["digest"])
    assert main(["reworded", str(paper / MAIN), "--before", str(copy), "--json"]) == 0
    assert said == json.loads(capsys.readouterr().out)
    (finding,) = said["findings"]
    assert finding["code"].startswith("claim-") and finding["line"] == 5


def test_a_text_is_not_compared_with_a_file_that_changed(
    served: Serve, paper: Path, bound: dict
) -> None:
    """The findings would be of what somebody else changed."""
    (paper / MAIN).write_bytes(b"A co-author's.\n")
    answer = reworded(served, paper, bound["text"], bound["digest"])["error"]
    assert answer["code"] == texts.CHANGED and "nothing was compared" in answer["message"]
    assert answer["data"] == {"file": MAIN, "digest": digest(b"A co-author's.\n")}
    (paper / MAIN).unlink()
    answer = reworded(served, paper, bound["text"], bound["digest"])["error"]
    assert answer["code"] == texts.CHANGED and answer["data"]["digest"] is None


def test_a_latex_text_is_refused_and_not_read_as_markdown(served: Serve, paper: Path) -> None:
    """The comparison reads Markdown alone. A LaTeX binding would be taken for words, and a
    text that lost one would be said to be only reworded."""
    main_file = "manuscript/main.tex"
    (paper / MAIN).unlink()
    (paper / main_file).write_text("\\documentclass{article}\n\\mg{results.n}\n", encoding="utf-8")
    opened = read(served, paper, main_file)["result"]
    answer = reworded(served, paper, opened["text"], opened["digest"], main_file)["error"]
    assert answer["code"] == REFUSED and "LaTeX" in answer["message"]


@pytest.mark.parametrize("name", ["paper.yaml", "../elsewhere.md", "manuscript/none.md"])
def test_a_file_that_is_not_of_the_text_is_not_compared(
    served: Serve, paper: Path, name: str
) -> None:
    answer = reworded(served, paper, "One line.\n", "0", name)["error"]
    assert answer["code"] == (texts.CHANGED if name.endswith("none.md") else REFUSED)


# -------------------------------------------------------------------- while a job runs


def test_a_save_does_not_wait_for_a_check(project: Path, served: Serve, tmp_path: Path) -> None:
    beat = endless(project, tmp_path)
    running = served.start("run", command="verify", folder=str(project))
    served.until(lambda: beating(beat), "the analysis's program starting")
    opened = read(served, project)["result"]
    saved = save(served, project, opened["text"] + "\nTyped.\n", opened["digest"])
    assert "result" in saved and running not in served.answers
    assert (project / MAIN).read_text(encoding="utf-8").endswith("\nTyped.\n")
    served.cancel(running)
    assert served.answer(running)["error"]["code"] == CANCELLED


#: Read by the Python of `serve` and of its jobs as each starts. The one whose command line has
#: the word `HOLDS`, once it is about to put a file in place, says so in the file `HELD` and waits
#: until that file is gone.
HOLDS = """import os, pathlib, sys, time
replace = os.replace


def held(*given, **named):
    mark = pathlib.Path(os.environ["HELD"])
    if os.environ["HOLDS"] in sys.argv and not mark.with_suffix(".seen").exists():
        mark.with_suffix(".seen").touch()
        mark.touch()
        for _ in range(3000):
            if not mark.exists():
                break
            time.sleep(0.02)
    return replace(*given, **named)


os.replace = held
"""


def holding(tmp_path: Path, command: str) -> tuple[Serve, Path]:
    """A `serve` that is held, or whose job of `command` is, and the file that says so."""
    site, mark = tmp_path / "site", tmp_path / "held"
    site.mkdir()
    (site / "sitecustomize.py").write_text(HOLDS, encoding="utf-8")
    paths = os.pathsep.join(filter(None, [str(site), os.environ.get("PYTHONPATH")]))
    return Serve({"PYTHONPATH": paths, "HELD": str(mark), "HOLDS": command}), mark


def test_a_save_waits_for_the_one_being_written(paper: Path, tmp_path: Path) -> None:
    """The first has compared the file for the last time and is about to put its own in place: a
    second against the same digest would be written, answered as saved, and written over."""
    server, mark = holding(tmp_path, "serve")
    save_ = {"folder": str(paper), "file": MAIN, "digest": digest((paper / MAIN).read_bytes())}
    first = server.start("text/save", **save_, text="First.\n")
    server.until(mark.exists, "the first save being about to be written")
    # The same paper, named by another of its folders.
    second = server.start("text/save", **{**save_, "folder": str(paper / "manuscript")},
                          text="Second.\n")  # fmt: skip
    assert "result" in read(server, paper), "a read waits for no save"
    time.sleep(0.5)  # longer than a save takes that waits for nothing
    assert second not in server.answers
    mark.unlink()
    assert server.answer(first)["result"]["digest"] == digest(b"First.\n")
    assert server.answer(second)["error"]["code"] == texts.CHANGED
    assert (paper / MAIN).read_bytes() == b"First.\n"
    server.end()


def test_a_save_being_written_is_written_though_serve_is_told_to_end(
    paper: Path, tmp_path: Path
) -> None:
    server, mark = holding(tmp_path, "serve")
    save_ = {"folder": str(paper), "file": MAIN, "text": "Mine.\n"}
    server.start("text/save", **save_, digest=digest((paper / MAIN).read_bytes()))
    server.until(mark.exists, "the save being about to be written")
    threading.Timer(1, mark.unlink).start()
    assert server.end() == 0
    assert (paper / MAIN).read_bytes() == b"Mine.\n"
    assert not list(paper.rglob("*.tmp"))


@pytest.fixture
def binding(project: Path, tmp_path: Path):
    """A `serve` whose job is writing a binding in the main text, held at that: the server, the
    job's request, and what lets it go on."""
    path = project / MAIN
    text = path.read_text(encoding="utf-8")
    typed = text.replace("{{results.ror.point}} (95% CI", "3.84 (95% CI", 1)
    assert typed != text
    path.write_text(typed, encoding="utf-8", newline="\n")
    server, mark = holding(tmp_path, "bind")
    asked = server.start("run", command="bind", values={"apply": True}, folder=str(project))
    server.until(mark.exists, "bind being about to write")
    yield server, asked, mark.unlink
    mark.unlink(missing_ok=True)
    if server.process.poll() is None:  # a test of its end has ended it
        server.end()


def test_a_save_waits_for_a_job_that_writes_the_text(binding, project: Path) -> None:
    server, job, let_go = binding
    opened = read(server, project)["result"]  # a read waits for nothing
    waits = server.start("text/save", folder=str(project), file=MAIN,
                         text=opened["text"] + "\nTyped.\n", digest=opened["digest"])  # fmt: skip
    other = "manuscript/supplementary/S1_code_lists.md"
    # Of the same paper, though the request names another of its folders.
    apart = server.start("text/save", folder=str(project / "manuscript"), file=other,
                         text="Mine.\n", digest=digest((project / other).read_bytes()))  # fmt: skip
    assert "result" in server.ask("capabilities")
    assert waits not in server.answers and apart not in server.answers
    let_go()
    assert server.answer(job)["result"]["exit"] == 0
    refused = server.answer(waits)["error"]
    left = (project / MAIN).read_bytes()
    assert refused["code"] == texts.CHANGED and refused["data"]["digest"] == digest(left)
    assert b"Typed." not in left and left != opened["text"].encode()
    assert "result" in server.answer(apart), "a file the job left as it was is saved"
    assert (project / other).read_bytes() == b"Mine.\n"


def test_a_save_that_waits_can_be_given_up(binding, project: Path) -> None:
    server, job, let_go = binding
    was = (project / MAIN).read_bytes()
    waits = server.start("text/save", folder=str(project), file=MAIN, text="Mine.\n",
                         digest=digest(was))  # fmt: skip
    assert "result" in server.ask("capabilities")
    server.cancel(waits)
    assert server.answer(waits)["error"]["code"] == CANCELLED
    let_go()
    assert server.answer(job)["result"]["exit"] == 0
    opened = read(server, project)["result"]
    assert "Mine." not in opened["text"]
    assert "result" in save(server, project, "Mine.\n", opened["digest"])


def test_a_save_that_waits_is_given_up_where_serve_is_told_to_end(binding, project: Path) -> None:
    server, _job, _let_go = binding
    was = (project / MAIN).read_bytes()
    server.start("text/save", folder=str(project), file=MAIN, text="Mine.\n", digest=digest(was))
    assert "result" in server.ask("capabilities")
    assert server.end() == 0
    assert (project / MAIN).read_bytes() == was


def test_a_save_being_written_is_not_given_up_and_a_read_is(
    paper: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The answer says what was done: a save that was written is not answered as cancelled, and
    one that still looks for its file is given up, with nothing written then or later."""
    began, go = threading.Event(), threading.Event()

    def slowly(patch: pytest.MonkeyPatch, name: str) -> None:
        real = getattr(texts, name)

        def slow(*asked, **named):
            began.set()
            assert go.wait(60)
            return real(*asked, **named)

        patch.setattr(texts, name, slow)

    asked = texts.Asked(paper, MAIN, "Mine.\n", digest((paper / MAIN).read_bytes()))

    async def given_up(work):
        began.clear()
        go.clear()
        doing = asyncio.ensure_future(texts.away(work, asked))
        while not began.is_set():
            await asyncio.sleep(0.01)
        doing.cancel()
        await asyncio.sleep(0.05)
        ended = doing.done()
        go.set()
        return ended, (await asyncio.gather(doing, return_exceptions=True))[0]

    was = (paper / MAIN).read_bytes()
    with monkeypatch.context() as looking:
        slowly(looking, "_own")
        for work in (texts.read, texts.save):
            ended, said = asyncio.run(given_up(work))
            assert ended and isinstance(said, asyncio.CancelledError)
        time.sleep(0.3)  # longer than a save takes
        assert (paper / MAIN).read_bytes() == was
    slowly(monkeypatch, "as_saved")
    ended, said = asyncio.run(given_up(texts.save))
    assert not ended and said == {"file": MAIN, "digest": digest(b"Mine.\n")}
    assert (paper / MAIN).read_bytes() == b"Mine.\n"


def test_the_runs_said_to_write_the_text_are_runs_the_commands_take() -> None:
    assert set(declared.WRITES_TEXT) == {"bind", "import", "setup"}
    assert declared.writes_text("bind", {"apply": True})
    assert not declared.writes_text("bind", {"apply": False})
    assert declared.writes_text("setup", {"verb": "apply"})
    assert not declared.writes_text("setup", {"verb": "questions"})
    assert not declared.writes_text("check", {})
    lines = {"bind": ["bind", "--apply"], "import": ["import", "x.docx", "--apply"],
             "setup": ["setup", "apply"]}  # fmt: skip
    for command, line in lines.items():
        assert declared.writes_text(command, vars(build_parser().parse_args(line)))
