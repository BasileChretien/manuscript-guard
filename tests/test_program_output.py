"""What a program prints is read in an encoding the call names.

git writes UTF-8 on every system, and so does pandoc, but for an error of its runtime on
Windows (`build/pandoc_run.py`). A call that asks for text and names no encoding reads it in
the system's, which on Windows is a code page: a byte the page has no character for stops the
reading, and any other is misread. It was put right one call at a time (#1262, and the build
here), so the last test looks for the next one in the source.
"""

from __future__ import annotations

import ast
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

from manuscript_guard.build import OFFLINE, assemble, build_document
from manuscript_guard.build.apart import Apart, SetApartError, write_boxes
from manuscript_guard.contracts import load_namespace, load_project

SRC = Path(__file__).resolve().parent.parent / "src" / "manuscript_guard"

needs_pandoc = pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not installed")
needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")

#: Windows' Western code page has no character for a byte of the first name in UTF-8, and
#: misreads the second.
NAMES = pytest.mark.parametrize("name", ["解析", "données"])


@pytest.fixture
def code_page(monkeypatch: pytest.MonkeyPatch) -> Callable:
    """`subprocess.run` as on a Windows of Western Europe, on every system: where a call asks
    for text and names no encoding, what the program printed is read in cp1252."""
    run = subprocess.run

    def read(command, **options):
        if not options.get("text") or "encoding" in options:
            return run(command, **options)
        done = run(command, **{**options, "text": False})
        done.stdout, done.stderr = (said and said.decode("cp1252").replace("\r\n", "\n")
                                    for said in (done.stdout, done.stderr))  # fmt: skip
        return done

    monkeypatch.setattr(subprocess, "run", read)
    return read


@needs_pandoc
@NAMES
def test_a_build_says_what_pandoc_warns_of_as_pandoc_wrote_it(
    project: Path, code_page: Callable, name: str
) -> None:
    """A picture that is not there: the build stopped on an error of its own for the first
    name, and its report named another file for the second."""
    main = project / "manuscript" / "main.md"
    text = main.read_text(encoding="utf-8")
    assert "# Introduction\n" in text
    main.write_text(text.replace("# Introduction\n", f"# Introduction\n\n![]({name}.png)\n", 1),
                    encoding="utf-8")  # fmt: skip
    loaded = load_project(project)[0]
    namespace, results = load_namespace(loaded)[:2]
    built = build_document(loaded, assemble(loaded, namespace, results)[0], mode=OFFLINE)
    warned = [f.message for f in built.report.findings if f.code == "pandoc-warning"]
    assert len(warned) == 1 and f"{name}.png" in warned[0], warned


@needs_pandoc
def test_a_box_pandoc_cannot_make_is_refused_with_what_pandoc_said(
    project: Path, code_page: Callable
) -> None:
    """A box the journal takes as a file of its own, made here with a reference document that
    is not there: pandoc's runtime says so, in the console's code page on Windows."""
    loaded = load_project(project)[0]
    written = "# Highlights\n"
    box = Apart("highlights", project / "manuscript" / "main.md", written, written)
    output = project / "build" / "manuscript.docx"
    output.parent.mkdir(exist_ok=True)
    with pytest.raises(SetApartError, match="on the box 'highlights'(?s:.*)données"):
        write_boxes(loaded, [box], output, project / "données.docx", shutil.which("pandoc"), "en")


@pytest.mark.parametrize(("name", "page"), [("données", "cp850"), ("摘要", "cp936")])
def test_an_error_of_pandoc_s_runtime_is_read_in_the_console_s_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str, page: str
) -> None:
    """pandoc's warning in UTF-8, then its runtime's error in the console's page: the document
    Word holds open is known by its name. `摘要` in the Chinese page is also valid UTF-8, for
    two other letters, so what tells the two apart is the program's name before the error
    (review of #1264)."""
    from manuscript_guard.build import pandoc_run
    from manuscript_guard.build.document import DocumentHeldOpen, _pandoc_failed

    monkeypatch.setattr(pandoc_run, "_from_the_runtime", lambda line: line.decode(page))
    warned = f"[WARNING] Could not fetch resource {name}.png\r\n"
    held = f"pandoc.EXE: {name}.docx: withBinaryFile: permission denied\r\n"
    printed = warned.encode() + held.encode(page)
    assert pandoc_run.as_text(printed, "pandoc.exe") == (warned + held).replace("\r\n", "\n")
    said = pandoc_run.as_text(held.encode(page), "pandoc.exe")
    assert isinstance(_pandoc_failed(said, tmp_path / f"{name}.docx"), DocumentHeldOpen)


@needs_git
@NAMES
def test_what_git_says_of_a_folder_is_read_as_git_wrote_it(
    tmp_path: Path, code_page: Callable, name: str
) -> None:
    """`setup` says why git could not make the repository, and a run on the vault's data is
    recorded with no commit where git gives none."""
    from manuscript_guard.setup.apply import _git_init, _Refused
    from manuscript_guard.vault.run import commit_of

    root = tmp_path / name
    root.mkdir()
    (root / ".git").write_text("no repository\n", encoding="utf-8")
    with pytest.raises(_Refused, match=f"git init failed: .*{name}"):
        _git_init(root, code_page)
    assert commit_of(root) is None


#: The functions that ask a program for text and name no encoding, and why each may.
IN_THE_SYSTEM_S = {
    "build/latex.py:_miktex": "looks for one ASCII word in what a TeX program says it is",
    "harvest/receipt.py:_version": "the runner is any program, in an encoding of its own",
    "process_tree.py:descendants": "`ps`, asked for numbers",
    "setup/tools.py:ask_r": "R writes in its locale's encoding, and the answer read is ASCII",
}


def test_a_call_that_reads_a_program_s_text_names_the_encoding() -> None:
    unnamed = set()
    for path in SRC.rglob("*.py"):
        for scope in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(scope, ast.FunctionDef):
                continue
            for call in (node for node in ast.walk(scope) if isinstance(node, ast.Call)):
                given = {keyword.arg for keyword in call.keywords}
                if (given & {"text", "universal_newlines"} and "encoding" not in given
                        and given & {"capture_output", "stdout", "stderr"}):  # fmt: skip
                    unnamed.add(f"{path.relative_to(SRC).as_posix()}:{scope.name}")
    assert unnamed == set(IN_THE_SYSTEM_S), (
        "name the encoding the program writes in (encoding=\"utf-8\", errors=\"replace\" for "
        "git), run pandoc by `pandoc_run.run`, or list the call here with the reason"
    )
