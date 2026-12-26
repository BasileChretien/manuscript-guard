"""Which script of the analysis writes a file of the text (`serve/script_files.py`).

A file is a script's only where a call known to write names it by its whole path: one taken for
a script's by mistake is one its author cannot save. A script that names it in any other way is
given beside it, and one that reads it, or names another file, is not.
"""

from __future__ import annotations

import json

import pytest

from manuscript_guard.serve.script_files import script_of

S1 = "manuscript/supplementary/S1.md"
#: What is said of `S1` where a script holds the line: written there, named there, or nothing.
WRITES, NAMES, NOTHING = True, False, None

R = [
    ('print(xtable(fit), file = "manuscript/supplementary/S1.md")', WRITES),
    ('writeLines(tab, "manuscript/supplementary/S1.md")', WRITES),
    ('writeLines(tab, con = "manuscript/supplementary/S1.md")', WRITES),
    ('writeLines(tab,\n           "manuscript/supplementary/S1.md")', WRITES),
    ('writeLines(text = tab, # the table\n  con = "manuscript/supplementary/S1.md")', WRITES),
    ('tab |> writeLines("manuscript/supplementary/S1.md")', WRITES),
    ("writeLines(tab, file.path('manuscript', 'supplementary', 'S1.md'))", WRITES),
    ("writeLines(tab, here::here('manuscript', 'supplementary', 'S1.md'))", WRITES),
    ("cat(x, file = file.path('manuscript', 'supplementary', 'S1.md'), append = TRUE)", WRITES),
    ("sink('manuscript/supplementary/S1.md')", WRITES),
    ("con <- file('manuscript/supplementary/S1.md', 'w')", WRITES),
    ("con <- file('manuscript/supplementary/S1.md', open = 'w')", WRITES),
    ("readr::write_lines(tab, '../manuscript/supplementary/S1.md')", WRITES),
    ("write(tab, 'manuscript\\\\supplementary\\\\S1.md')", WRITES),
    ("writeLines(c(readLines('manuscript/supplementary/S1.md'), x), "
     "'manuscript/supplementary/S1.md')", WRITES),
    # Named, and it is not shown that the file is written there.
    ("con <- file('manuscript/supplementary/S1.md')", NAMES),
    ("out <- file.path('manuscript', 'supplementary', 'S1.md')", NAMES),
    ("writeLines('manuscript/supplementary/S1.md', 'list.txt')", NAMES),
    ("cat('manuscript/supplementary/S1.md')", NAMES),
    ("count_words('manuscript/supplementary/S1.md')", NAMES),
    ("writeLines(tab, 'S1.md')", NAMES),
    ("writeLines(tab, 'old/manuscript/supplementary/S1.md')", NAMES),
    ("writeLines(tab, file.path(out, 'S1.md'))", NAMES),
    ("writeLines(tab, paste0('manuscript/supplementary/', 'S1.md'))", NAMES),
    # Read, in a comment, or another file.
    ("text <- readLines('manuscript/supplementary/S1.md')", NOTHING),
    ("writeLines(readLines('manuscript/supplementary/S1.md'), 'results/x.txt')", NOTHING),
    ("writeLines(tab, 'results/S1.md')", NOTHING),
    ("writeLines(tab, file.path('results', 'S1.md'))", NOTHING),
    ("writeLines(tab, 'manuscript/supplementary/notS1.md')", NOTHING),
    ("# writeLines(tab, 'manuscript/supplementary/S1.md')", NOTHING),
    ("x <- 1 # then 'manuscript/supplementary/S1.md'", NOTHING),
]  # fmt: skip
PYTHON = [
    ('Path("manuscript/supplementary/S1.md").write_text(table, encoding="utf-8")', WRITES),
    ('(ROOT / "manuscript" / "supplementary" / "S1.md").write_text(table)', WRITES),
    ('(Path("manuscript") / "supplementary" / "S1.md").write_text(table)', WRITES),
    ('Path(\n    "manuscript/supplementary/S1.md"\n).write_text(table)', WRITES),
    ('Path("manuscript/supplementary/S1.md").open("w").write(table)', WRITES),
    ('with open("manuscript/supplementary/S1.md", "w", encoding="utf-8") as out:', WRITES),
    ('with open("../manuscript/supplementary/S1.md", encoding="utf-8", mode="a") as out:', WRITES),
    ('with open("manuscript/supplementary/S1.md", "r+") as both:', WRITES),
    ('open(os.path.join("manuscript", "supplementary", "S1.md"), "w")', WRITES),
    ('table.to_markdown("manuscript/supplementary/S1.md")', WRITES),
    ('table.to_markdown(buf="manuscript/supplementary/S1.md")', WRITES),
    ('shutil.copy("results/S1.md", "manuscript/supplementary/S1.md")', WRITES),
    ('shutil.copy("manuscript/supplementary/S1.md", "results/S1.md")', NAMES),
    ('out = "manuscript/supplementary/S1.md"', NAMES),
    ('open(f"{ROOT}/manuscript/supplementary/S1.md", "w")', NAMES),
    # Python's ways to read, each of which once kept the author out (round 1 of #1291).
    ('with open("manuscript/supplementary/S1.md") as text:', NOTHING),
    ('with open("manuscript/supplementary/S1.md", "r") as text:', NOTHING),
    ('with open("manuscript/supplementary/S1.md", encoding="utf-8") as text:', NOTHING),
    ('with open("manuscript/supplementary/S1.md") as text, open("x.txt", "w") as out:', NOTHING),
    ('count(open("manuscript/supplementary/S1.md"), "w")', NOTHING),
    ('text = (Path("manuscript") / "supplementary" / "S1.md").read_text()', NOTHING),
    ('text = Path("manuscript/supplementary/S1.md").open().read()', NOTHING),
]  # fmt: skip


def _said(script: str, text: str, file: str = S1) -> bool | None:
    found = script_of({"analysis/none.R": "x <- 1\n", script: text + "\n"}, file)
    if found is None:
        return None
    assert found[0] == script
    return found[1]


@pytest.mark.parametrize(("line", "said"), R, ids=[line for line, _ in R])
def test_what_a_line_of_r_does_to_the_file_it_names(line: str, said: bool | None) -> None:
    assert _said("analysis/tables.R", line) is said
    assert _said("analysis/tables.Rmd", f"Prose.\n\n```{{r}}\n{line}\n```") is said


@pytest.mark.parametrize(("line", "said"), PYTHON, ids=[line for line, _ in PYTHON])
def test_what_a_line_of_python_does_to_the_file_it_names(line: str, said: bool | None) -> None:
    assert _said("analysis/tables.py", line) is said
    cells = [{"cell_type": "markdown", "source": ['open("manuscript/supplementary/S1.md", "w")']},
             {"cell_type": "code", "source": line.splitlines(keepends=True)}]  # fmt: skip
    notebook = json.dumps({"cells": cells, "metadata": {}, "nbformat": 4})
    assert _said("analysis/tables.ipynb", notebook) is said


def test_the_author_s_file_is_not_a_script_s_for_another_of_its_name() -> None:
    """`manuscript/methods.md` was left out for `results/methods.md` (round 1 of #1291)."""
    line = 'writeLines(tab, "results/methods.md")'
    assert _said("analysis/tables.R", line, "manuscript/methods.md") is None


def test_a_script_that_writes_the_file_comes_before_one_that_names_it() -> None:
    code = {"analysis/1.R": f"out <- '{S1}'", "analysis/2.R": f"writeLines(tab, '{S1}')",
            "analysis/3.R": f"cat('{S1}')"}  # fmt: skip
    assert script_of(code, S1) == ("analysis/2.R", True)
    assert script_of({**code, "analysis/2.R": ""}, S1) == ("analysis/1.R", False)


def test_a_script_of_many_lines_is_read_in_a_moment() -> None:
    """Each place is read from where its statement starts, however long the script is."""
    line = "x = f(1, 'a', [2, 3])\n"
    text = line * 20_000 + f"open('{S1}')\n" * 2_000
    assert _said("analysis/long.py", text) is None
