"""`lsp` reads a LaTeX file as it is typed, in its document, as `check` reads it once saved.

A LaTeX file is not read by itself: it is under the headings its `\\input` stands under, and
one file defines what another uses. So what is held here is that the reading of a text that is
not saved is what `check` says of the file once it is, for each kind of file a manuscript has,
and that what stops the reader is said, since every finding after it goes.
"""

from __future__ import annotations

import asyncio
import json
import shutil
from collections import Counter
from pathlib import Path

import pytest

from manuscript_guard.editor import edits
from manuscript_guard.editor.positions import lines_of
from manuscript_guard.editor.unsaved import key, load, read_unsaved

TWIN = Path(__file__).parent / "data" / "latex" / "manuscript"


@pytest.fixture
def twin(project: Path) -> Path:
    """The example's project with its manuscript in LaTeX."""
    folder = project / "manuscript"
    shutil.rmtree(folder)
    shutil.copytree(TWIN, folder)
    return project


def _said(finding: dict) -> tuple:
    return (finding["gate"], finding["code"], finding["severity"], finding.get("line"),
            finding["col"], finding["last_col"], finding["message"], finding["key"],
            json.dumps(finding["route"], sort_keys=True))  # fmt: skip


def _read(root: Path, path: Path, text: str) -> list[dict] | None:
    loaded = load(root).loaded
    assert loaded is not None
    return read_unsaved(loaded, loaded.files[key(path)], text)


def test_the_reading_of_a_latex_file_is_what_check_says_of_it_once_saved(
    twin: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Each file of the example's twin, in the main text and in the supplement, with numbers
    typed, a table written by hand, a binding misspelt, one malformed, and an environment not
    closed below them: read before it is saved, it gives what `check --json` gives for it
    after, in place, words, key and route."""
    from manuscript_guard.cli import main

    files = sorted((twin / "manuscript").rglob("*.tex"))
    assert any("supplementary" in path.parts for path in files) and len(files) > 2
    typed, before = {}, {}
    for path in files:
        own = "".join(letter for letter in path.stem if letter.isalpha())
        seeded = (f"\nIn {own} we saw 4.37 of them, and \\mg{{results.no_such_key}} and \\mg{{}}."
                  f"\n\nThe {own} part saw 4.37 of them, and 4.37 again.\n\n"
                  f"\\begin{{tabular}}{{lr}}\nArm & n \\\\\n{own} & 12 \\\\\n\\end{{tabular}}\n\n"
                  "\\begin{table}\nNever closed, and 9.99 is not read.\n")  # fmt: skip
        before[path] = path.read_text(encoding="utf-8")
        end = before[path].rfind("\\end{document}")
        at = len(before[path]) if end < 0 else end
        text = before[path][:at] + seeded + before[path][at:]
        typed[path] = (text, _read(twin, path, text))
    # Only now is any of them on the disk: no reading above saw another's text.
    for path, (text, _found) in typed.items():
        path.write_text(text, encoding="utf-8", newline="\n")

    capsys.readouterr()
    main(["check", str(twin), "--json"])
    report = json.loads(capsys.readouterr().out)
    for path, (text, _found) in typed.items():
        checked = [f for f in report["findings"] if f.get("path") and key(f["path"]) == key(path)]
        # Read again with the others as they are now: an environment open in one may hold the
        # next one's text.
        passed = _read(twin, path, text)
        assert {"unclassified-number", "unresolved-binding", "malformed-placeholder",
                "hand-authored-table", "tex-unbalanced"} <= {
            f["code"] for f in passed}, path  # fmt: skip
        assert not [f for f in passed if "9.99" in f["message"]]
        assert Counter(map(_said, passed)) <= Counter(map(_said, checked)), path
        # An editor's line endings change none of it.
        assert _read(twin, path, text.replace("\n", "\r\n")) == passed

        edited = text.replace("\\begin{table}\n", "", 1)
        now = _read(twin, path, edited)
        assert [f for f in now if "9.99" in f["message"]], "past it, the text is read again"
        others = Counter(map(_said, checked)) - Counter(map(_said, passed))
        shown = edits.merged(checked, lines_of(text), lines_of(edited), now, passed)
        assert Counter(map(_said, shown)) - Counter(map(_said, now)) <= others, path


MAIN = """\\documentclass{own}
\\usepackage{macros}
\\newcommand{\\arm}[1]{the #1 arm}
\\begin{document}
\\section{Methods}
\\input{methods}
\\section{Results}
\\input{results}
\\end{document}
"""
FILES = {
    "main.tex": MAIN,
    "macros.sty": "\\newcommand{\\cohort}{the cohort}\n",
    "own.cls": "\\LoadClass{article}\n\\input{journals}\n",
    "journals.tex": "\\def\\journal{12}\n",
    "methods.tex": "We took \\arm{first}.\n",
    "results.tex": "We saw \\cohort.\n",
    "aside.tex": "Nothing inputs this.\n",
    "supplementary/main.tex": MAIN.replace("own", "article").replace(
        "\\usepackage{macros}\n", "").replace("methods", "more"),
    "supplementary/more.tex": "More.\n",
    "supplementary/results.tex": "Even more.\n",
}


@pytest.fixture
def paper(tmp_path: Path) -> Path:
    (tmp_path / "paper.yaml").write_text("title: A paper\nstage: drafting\n", encoding="utf-8")
    for name, text in FILES.items():
        path = tmp_path / "manuscript" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    return tmp_path


def _codes(found: list[dict] | None) -> list[tuple[str, int]]:
    return sorted((one["code"], one["line"]) for one in found or [])


def test_a_file_is_read_under_the_headings_and_with_the_commands_of_its_document(
    paper: Path,
) -> None:
    """`p < 0.05` is the threshold the author chose under Methods, and a finding in Results:
    neither heading is in the file that is typed in. A command another file defines is read."""
    folder = paper / "manuscript"
    said = "We held \\arm{first} to $p < 0.05$.\n"
    assert _codes(_read(paper, folder / "methods.tex", said)) == []
    assert _codes(_read(paper, folder / "results.tex", said)) == [("unclassified-number", 1)]
    assert _codes(_read(paper, folder / "supplementary" / "more.tex", said)) == []
    # The heading typed in the file that inputs it is read once that file is saved.
    renamed = MAIN.replace("{Methods}", "{Findings}")
    assert _codes(_read(paper, folder / "main.tex", renamed)) == []
    assert _codes(_read(paper, folder / "methods.tex", said)) == []
    (folder / "main.tex").write_text(renamed, encoding="utf-8")
    assert _codes(_read(paper, folder / "methods.tex", said)) == [("unclassified-number", 1)]


CLOSED = "\\begin{itemize}\n\\item We saw 4.37.\n\\end{itemize}\nAnd 5.55.\n"


@pytest.mark.parametrize(("name", "typed", "codes"), [
    # In the entry file, an input, the author's package, the supplement and a file nothing
    # inputs: a number typed, and what stops the reader with the number after it not read.
    ("results.tex", CLOSED, [("unclassified-number", 2), ("unclassified-number", 4)]),
    ("results.tex", "We saw 4.37.\n" + CLOSED.replace("\\end{itemize}\n", ""),
     [("tex-unbalanced", 2), ("unclassified-number", 1)]),
    ("main.tex", MAIN.replace("\\section{Results}", "\\section{Results}\nWe saw 4.37 of \\textbf{"),
     [("tex-unbalanced", 8), ("unclassified-number", 8)]),
    ("macros.sty", "\\newcommand{\\cohort}{4.37}\n\\begin{x}\n",
     [("tex-unbalanced", 2), ("unclassified-number", 1)]),
    ("supplementary/more.tex", "$x\n\n4.37\n", [("tex-unbalanced", 1)]),
    ("aside.tex", "We saw 4.37.\n", [("unclassified-number", 1)]),
    # An input that cannot be followed stops nothing.
    ("results.tex", "\\input{gone}\nWe saw 4.37.\n",
     [("tex-refused", 1), ("unclassified-number", 2)]),
    # Nor does a block it skips, which has the code of a stop. Past a stop a binding is still
    # found, by its shape (docs/editor.md, "Whether the text was read").
    ("results.tex", "\\ifdefined\\x\n4.4\n\\fi\nWe saw 3.3.\n",
     [("tex-refused", 1), ("unclassified-number", 4)]),
    ("results.tex", "\\ifdefined\\x\n4.4\n\\fi\nWe saw 3.3.\n\\begin{table}\n9.9\n"
     "\\mg{results.no_such_key}\n",
     [("tex-refused", 1), ("tex-unbalanced", 5), ("unclassified-number", 4),
      ("unresolved-binding", 7)]),
    # A document of its own is none of the paper's text, and is said to be one.
    ("aside.tex", "\\documentclass{article}\n\\begin{document}\n4.37\n\\end{document}\n",
     [("tex-second-document", 2)]),
])  # fmt: skip
def test_each_kind_of_file_is_read_as_it_is_once_saved(
    paper: Path, name: str, typed: str, codes: list[tuple[str, int]]
) -> None:
    from manuscript_guard.build.latex_check import check_latex
    from manuscript_guard.contracts import load_namespace, load_project
    from manuscript_guard.gates import check_numbers

    path = paper / "manuscript" / name
    found = _read(paper, path, typed)
    assert _codes(found) == sorted(codes)
    path.write_text(typed, encoding="utf-8", newline="\n")
    project, _ = load_project(paper)
    namespace, results, literature, _ = load_namespace(project)
    saved = check_latex(project).merge(check_numbers(project, namespace, results, literature))
    # `tex-not-input` is of the files that do not input it, and waits for the check.
    checked = Counter((one.code, one.line, one.message) for one in saved.findings
                      if one.path == path and one.code != "tex-not-input")  # fmt: skip
    assert Counter((one["code"], one["line"], one["message"]) for one in found) == checked


def test_a_file_the_paper_does_not_read_is_no_text_with_nothing_to_find(paper: Path) -> None:
    """A list of journals that a journal's class inputs is the class's, unless the paper's own
    text inputs it."""
    folder = paper / "manuscript"
    assert _read(paper, folder / "journals.tex", "We saw 4.37.\n") is None
    (folder / "results.tex").write_text("\\input{journals}\n", encoding="utf-8")
    assert _codes(_read(paper, folder / "journals.tex", "We saw 4.37.\n")) == [
        ("unclassified-number", 1)]  # fmt: skip


def test_what_stops_the_reader_fails_at_every_stage(paper: Path) -> None:
    (paper / "paper.yaml").write_text("title: A paper\nstage: analysis\n", encoding="utf-8")
    found = _read(paper, paper / "manuscript" / "results.tex", "We saw 4.37 of \\emph{them.\n")
    assert {one["code"]: one["severity"] for one in found} == {
        "tex-unbalanced": "fail", "unclassified-number": "info"}  # fmt: skip


def test_the_server_reads_a_latex_file_as_it_is_typed(twin: Path) -> None:
    """Over the server's own pipes, as an editor and the desktop app hear it."""
    pytest.importorskip("pygls")
    from lsp_client import Client

    main = twin / "manuscript" / "main.tex"
    text = main.read_text(encoding="utf-8")

    def codes() -> set[str]:
        return {one["code"] for one in client.of(main)}

    def typed(line: str) -> str:
        return text.replace("\\end{document}", line + "\n\\end{document}", 1)

    client = Client(twin, options={"wholeCheck": False})
    try:
        client.open(main)
        client.until(lambda: client.readings, 60, "the reading of the open file")
        assert client.readings[-1]["read"] is True and codes() == set()
        client.change(main, typed("We saw 7.77 of them."))
        client.until(lambda: "unclassified-number" in codes(), 60, "the number typed")
        (mark,) = client.of(main)
        line = lines_of(typed("We saw 7.77 of them.")).index("We saw 7.77 of them.")
        assert mark["range"] == {"start": {"line": line, "character": 7},
                                 "end": {"line": line, "character": 11}}  # fmt: skip
        client.change(main, typed("\\begin{table}We saw 7.77 of them."))
        client.until(lambda: codes() == {"tex-unbalanced"}, 60, "what stops the reader")
        assert client.readings[-1]["read"] is True
    finally:
        client.close()


def test_a_file_that_becomes_none_of_the_paper_s_is_said_not_to_be_read(paper: Path) -> None:
    pytest.importorskip("pygls")
    from test_lsp_front_end import Speaks, Text, _params, _still, _told

    from manuscript_guard.editor import server

    editor = server.Editor(Speaks())
    editor._configure({"wholeCheck": False})
    journals = paper / "manuscript" / "journals.tex"

    async def session() -> None:
        await editor.did_open(_params(journals, text=Text.source))
        await _still(editor)

    asyncio.run(session())
    told = _told(editor, journals)
    assert told and {(one["read"], one["reason"]) for one in told} == {(False, "file")}
    assert all("journals.tex" in one["why"] for one in told)
