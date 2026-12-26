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
import os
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
from test_serve import Serve  # noqa: E402
from test_serve_jobs import beating, endless  # noqa: E402

from manuscript_guard.cli import build_parser  # noqa: E402
from manuscript_guard.serve import declared, jobs, texts  # noqa: E402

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
    """The answer says what was done: a save that was written is not answered as cancelled."""
    began, go = threading.Event(), threading.Event()
    real = texts._own

    def slow(*asked, **named):
        began.set()
        assert go.wait(60)
        return real(*asked, **named)

    monkeypatch.setattr(texts, "_own", slow)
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

    ended, said = asyncio.run(given_up(texts.read))
    assert ended and isinstance(said, asyncio.CancelledError)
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
