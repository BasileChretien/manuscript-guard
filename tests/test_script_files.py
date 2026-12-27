"""Which script of the analysis writes a file of the text (`serve/script_files.py`).

A file is a script's only where a statement of the script itself writes it anew and gives its
whole path in one string: one taken for a script's by mistake is one its author cannot save. A
script that holds the file's name in any other way is given beside it, since what is typed in a
file that a script writes unseen is lost.
"""

from __future__ import annotations

import ast
import base64
import json
import random
import time
import unicodedata

import pytest

from manuscript_guard.serve import script_files


def scripts_of(code: dict[str, str], files: list[str]) -> dict[str, tuple[str, bool]]:
    """The script of each file, where every script was read."""
    found, unread = script_files.scripts_of(code, files)
    assert unread == []
    return found


S1 = "manuscript/supplementary/S1.md"
METHODS = "manuscript/methods.md"
#: What is said of `S1` where a script holds the line: written there, named there, or nothing.
WRITES, NAMES, NOTHING = True, False, None

R = [
    ('writeLines(tab, "manuscript/supplementary/S1.md")', WRITES),
    ('writeLines(tab, con = "manuscript/supplementary/S1.md")', WRITES),
    ('writeLines(knitr::kable(tab), "manuscript/supplementary/S1.md")  # the table', WRITES),
    ('tab |> writeLines("manuscript/supplementary/S1.md")', WRITES),
    ('kable(tab, format = md) %>% readr::write_lines("manuscript/supplementary/S1.md")', WRITES),
    ("readr::write_lines(tab, '../manuscript/supplementary/S1.md')", WRITES),
    ("sink('manuscript/supplementary/S1.md')", WRITES),
    ("cat(tab, file = './manuscript/supplementary/S1.md')", WRITES),
    ("write(tab, 'manuscript\\\\supplementary\\\\S1.md')", WRITES),
    ("fmt <- function(x) {\n  x\n}\n# (the table\n"
     "writeLines(tab, 'manuscript/supplementary/S1.md')", WRITES),
    ('x <- r"(it\'s {)"\nwriteLines(tab, "manuscript/supplementary/S1.md")', WRITES),
    ('a <- "a \\" (" ; b %in% c # don\'t\n'
     'writeLines(tab, "manuscript/supplementary/S1.md")', WRITES),
    # Written, and in no form that shows it.
    ('writeLines(tab,\n           "manuscript/supplementary/S1.md")', NAMES),
    ("writeLines(tab, file.path('manuscript', 'supplementary', 'S1.md'))", NAMES),
    ("cat(tab, file = 'manuscript/supplementary/S1.md', append = TRUE)", NAMES),
    ("con <- file('manuscript/supplementary/S1.md', 'w')", NAMES),
    ("out <- 'manuscript/supplementary/S1.md'", NAMES),
    ("writeLines(tab, paste0('manuscript/supplementary/', 'S1.md'))", NAMES),
    ("write_all <- function(tab) {\n  writeLines(tab, 'manuscript/supplementary/S1.md')\n}", NAMES),
    ("save_it <- function(tab)\nwriteLines(tab, 'manuscript/supplementary/S1.md')", NAMES),
    ('cat("Table\none", file = "manuscript/supplementary/S1.md")', NAMES),
    ('writeLines(glue("\n| {n} |\n"), "manuscript/supplementary/S1.md")', NAMES),
    ('file.copy("results/S1.md", "manuscript/supplementary/")', NAMES),
    ('file.copy(made, "manuscript/supplementary")', NAMES),
    ('file.copy(made, file.path("manuscript", "supplementary"), overwrite = TRUE)', NAMES),
    ('file.copy(f, sprintf("manuscript/supplementary/%s", basename(f)))', NAMES),
    ('file.copy(f, glue("manuscript/supplementary/S{n}.md"))', NAMES),
    # Read and written back: what is typed there is kept at the next run.
    ("s <- readLines('manuscript/supplementary/S1.md')\ns <- gsub('NNN', n, s)\n"
     "writeLines(s, 'manuscript/supplementary/S1.md')", NAMES),
    ("s <- readLines(file.path('manuscript', 'supplementary', 'S1.md'))\n"
     "writeLines(s, 'manuscript/supplementary/S1.md')", NAMES),
    ("s <- readLines(sprintf('%s/S1.md', folder))\n"
     "writeLines(s, 'manuscript/supplementary/S1.md')", NAMES),
    ("s <- readLines('results/S1.md')\nwriteLines(s, 'manuscript/supplementary/S1.md')", WRITES),
    # Not written, or not run: a sentence, and the file stays its author's.
    ("if (FALSE) {\nwriteLines(tab, 'manuscript/supplementary/S1.md')\n}", NAMES),
    ("if (FALSE)\nwriteLines(tab, 'manuscript/supplementary/S1.md')", NAMES),
    ("if (a &&\n    b)\n\nwriteLines(tab, 'manuscript/supplementary/S1.md')", NAMES),
    ('off <- "\nwriteLines(tab, \'manuscript/supplementary/S1.md\')\n"', NAMES),
    ('off <- r"(\nwriteLines(tab, "manuscript/supplementary/S1.md")\n)"', NAMES),
    ("# writeLines(tab, 'manuscript/supplementary/S1.md')", NAMES),
    ("writeLines('manuscript/supplementary/S1.md', 'list.txt')", NAMES),
    ("text <- readLines('manuscript/supplementary/S1.md')", NAMES),
    ("writeLines(tab, 'results/S1.md')", NAMES),
    ("writeLines(tab, 'manuscript/Supplementary/s1.md')", NAMES),
    ('file.copy("manuscript/supplementary/S1.md", "backup")', NAMES),
    # Another file, and a folder of the text in which nothing is put.
    ("writeLines(tab, 'manuscript/supplementary/notS1.md')", NOTHING),
    ("writeLines(tab, 'manuscript/supplementary/S1.mdx')", NOTHING),
    ('file.copy("figures/a.png", "manuscript/figures")', NOTHING),
    ('files <- list.files("manuscript/supplementary")', NOTHING),
]  # fmt: skip
PYTHON = [
    ('Path("manuscript/supplementary/S1.md").write_text(table, encoding="utf-8")', WRITES),
    ('pathlib.Path("manuscript/supplementary/S1.md").write_bytes(table)', WRITES),
    ('Path(\n    "manuscript/supplementary/S1.md"\n).write_text(table)', WRITES),
    ('Path("manuscript/supplementary/S1.md").open("w").write(table)', WRITES),
    ('Path("manuscript/supplementary/S1.md").open(encoding="utf-8", mode="w").write(t)', WRITES),
    ('with open("manuscript/supplementary/S1.md", "w", encoding="utf-8") as o:\n    pass', WRITES),
    ('with lock:\n    with open("../manuscript/supplementary/S1.md", mode="w") as out:\n'
     '        pass', WRITES),
    ('out = open("manuscript/supplementary/S1.md", "w")', WRITES),
    ('table.to_markdown("manuscript/supplementary/S1.md")', WRITES),
    ('table.to_markdown(buf="manuscript/supplementary/S1.md", index=False)', WRITES),
    ('shutil.copy("results/S1.md", "manuscript/supplementary/S1.md")', WRITES),
    ('r"""\nopen("x"\n"""\nopen("manuscript/supplementary/S1.md", "w").write(t)', WRITES),
    # Written, and in no form that shows it.
    ('(ROOT / "manuscript" / "supplementary" / "S1.md").write_text(table)', NAMES),
    ('open(os.path.join("manuscript", "supplementary", "S1.md"), "w")', NAMES),
    ('open(f"{ROOT}/manuscript/supplementary/S1.md", "w")', NAMES),
    ('open("manuscript/supplementary/S1.md", mode)', NAMES),
    ('open("manuscript/supplementary/S1.md", "a").write(table)', NAMES),
    ('table.to_markdown("manuscript/supplementary/S1.md", mode="a")', NAMES),
    ('def main():\n    Path("manuscript/supplementary/S1.md").write_text(table)', NAMES),
    ('if ready:\n    Path("manuscript/supplementary/S1.md").write_text(table)', NAMES),
    ('json.dump(table, open("manuscript/supplementary/S1.md", "w"))', NAMES),
    ('out = "manuscript/supplementary/S1.md"', NAMES),
    ('shutil.copy("results/S1.md", "manuscript/supplementary/")', NAMES),
    ('shutil.copytree("built", "manuscript", dirs_exist_ok=True)', NAMES),
    ('shutil.move(made, Path("manuscript") / "supplementary")', NAMES),
    ('open("manuscript/supplementary/S1.md", "w").write(  # not Python\n', NAMES),
    ('shutil.copy(p, f"manuscript/supplementary/{p.name}")', NAMES),
    ('shutil.copy(p, "manuscript/supplementary/%s" % p.name)', NAMES),
    ('os.system(f"cp {p} manuscript/{p.parent.name}/{p.name}")  # a copy', NAMES),
    # Read and written back: what is typed there is kept at the next run.
    ('text = Path("manuscript/supplementary/S1.md").read_text()\n'
     'Path("manuscript/supplementary/S1.md").write_text(text.replace("NNN", str(n)))', NAMES),
    ('text = (ROOT / "manuscript" / "supplementary" / "S1.md").read_text()\n'
     'Path("manuscript/supplementary/S1.md").write_text(fill(text))', NAMES),
    ('text = open(f"{ROOT}/S1.md").read()\n'
     'open("manuscript/supplementary/S1.md", "w").write(fill(text))', NAMES),
    # Not written, or not run: a sentence, and the file stays its author's.
    ('"""\nwith open("manuscript/supplementary/S1.md", "w") as f:\n    f.write(t)\n"""', NAMES),
    ('# open("manuscript/supplementary/S1.md", "w")', NAMES),
    ('with open("manuscript/supplementary/S1.md") as text:\n    pass', NAMES),
    ('text = Path("manuscript/supplementary/S1.md").read_text()', NAMES),
    ('count(open("manuscript/supplementary/S1.md"), "w")', NAMES),
    ('Path("list.txt").write_text("manuscript/supplementary/S1.md")', NAMES),
    ('shutil.copy("manuscript/supplementary/S1.md", BACKUP / "manuscript" / "S1.md")', NAMES),
    ('shutil.copy(*pair, "manuscript/supplementary/S1.md")', NAMES),
    ('store.copy("results/S1.md", "manuscript/supplementary/S1.md")', NAMES),
    ('open(3, "w").write("no file of the text")', NOTHING),
    ('print(f"manuscript/supplementary/{p.name}")', NOTHING),
]  # fmt: skip


def _said(script: str, text: str, file: str = S1) -> bool | None:
    found = scripts_of({"analysis/none.R": "x <- 1\n", script: text + "\n"}, [file, "a/b.md"])
    assert "a/b.md" not in found
    if file not in found:
        return None
    assert found[file][0] == script
    return found[file][1]


@pytest.mark.parametrize(("line", "said"), R, ids=[line for line, _ in R])
def test_what_a_script_of_r_does_to_the_file_it_names(line: str, said: bool | None) -> None:
    assert _said("analysis/tables.R", f"library(readr)\n{line}") is said
    assert _said("analysis/tables.R", f"{line}\nx <- 1".replace("\n", "\r\n")) is said


@pytest.mark.parametrize(("line", "said"), PYTHON, ids=[line for line, _ in PYTHON])
def test_what_a_script_of_python_does_to_the_file_it_names(line: str, said: bool | None) -> None:
    assert _said("analysis/tables.py", line) is said
    cells = [{"cell_type": "markdown", "source": ["The table."]},
             {"cell_type": "code", "source": ["%matplotlib inline\n",
                                              *line.splitlines(keepends=True)]}]  # fmt: skip
    notebook = json.dumps({"cells": cells, "metadata": {}, "nbformat": 4})
    assert _said("analysis/tables.ipynb", notebook) is said


@pytest.mark.parametrize("suffix", ["Rmd", "qmd"])
def test_a_chunk_that_may_not_be_run_only_names_the_file(suffix: str) -> None:
    """`eval = FALSE` is said in the chunk's options, in the file's header or in a setup chunk."""
    line = f"writeLines(tab, '{S1}')"
    assert _said(f"analysis/tables.{suffix}", f"Prose.\n\n```{{r}}\n{line}\n```") is NAMES


@pytest.mark.parametrize("line", [
    'shutil.copy("manuscript/methods.md", BACKUP / "manuscript" / "methods.md")',
    'Path("list.txt").write_text("manuscript/methods.md")',
    'open("results/methods.md", "w").write(text)',
])  # fmt: skip
def test_the_author_s_file_stays_theirs(line: str) -> None:
    """Each once kept the author out of `methods.md` (rounds 1 and 2 of #1291)."""
    assert _said("analysis/tables.py", line, METHODS) is NAMES
    archived = 'file.copy("manuscript/methods.md", file.path(old, "manuscript", "methods.md"))'
    assert _said("analysis/tables.R", archived, METHODS) is NAMES


@pytest.mark.parametrize("form", ["NFC", "NFD"])
def test_a_name_with_an_accent_is_found_however_it_is_typed(form: str) -> None:
    file = "manuscript/" + unicodedata.normalize(form, "m\u00e9thode.md")
    for typed in ("NFC", "NFD"):
        line = f"text <- '{unicodedata.normalize(typed, file)}'"
        assert _said("analysis/a.R", line, file) is NAMES
        cell = {"cell_type": "code", "source": f"text = '''\n{line}'''"}
        notebook = json.dumps({"cells": [cell], "metadata": {}, "nbformat": 4})
        assert _said("analysis/a.ipynb", notebook, file) is NAMES


@pytest.mark.parametrize("file", ["../text/S1.md", "D:/a paper/text/S1.md", "/home/a/text/S1.md"])
def test_a_text_kept_outside_the_project_is_found_by_the_path_it_is_named_by(file: str) -> None:
    assert _said("analysis/a.R", f"writeLines(tab, '{file}')", file) is WRITES
    assert _said("analysis/a.R", "writeLines(tab, 'S1.md')", file) is NAMES
    assert _said("analysis/a.R", "file.copy(made, 'text')", file) is NAMES


def test_a_script_that_writes_the_file_comes_before_one_that_names_it() -> None:
    code = {"analysis/1.R": f"out <- '{S1}'", "analysis/2.R": f"writeLines(tab, '{S1}')",
            "analysis/3.R": f"cat('{METHODS}')\nsink('{S1}')"}  # fmt: skip
    files = [S1, METHODS, "manuscript/main.md"]
    assert scripts_of(code, files) == {S1: ("analysis/2.R", True), METHODS: ("analysis/3.R", False)}
    # Of several it is the first by its name, though the smallest is looked through first.
    code["analysis/4.R"] = code["analysis/2.R"]
    assert scripts_of(dict(reversed(code.items())), files) == scripts_of(code, files)
    assert scripts_of(code, files)[S1] == ("analysis/2.R", True)
    code["analysis/2.R"] = code["analysis/3.R"] = code["analysis/4.R"] = ""
    assert scripts_of(code, files) == {S1: ("analysis/1.R", False)}


#: What a line of data may be made of, and what a pattern could try again from each place of.
LONG = {
    "calls": "(1,2),", "strings": '"a",', "spaces": " ", "words": "a", "escapes": '\\"',
    "raw strings": 'r"(', "dashes": 'r"-', "ticks": "`'", "operators": "%", "opens": "(",
    "closes": ")", "folders": "manuscript ", "copies": "copy", "names": "S1.md ",
}  # fmt: skip


@pytest.mark.timing
@pytest.mark.parametrize("unit", LONG.values(), ids=LONG)
def test_a_line_as_long_as_a_table_of_data_is_read_in_a_moment(
    monkeypatch: pytest.MonkeyPatch, unit: str
) -> None:
    """The regular expression engine lets nothing else of `serve` run while it reads, a cancel
    included: 100 kB of some of these once took it more than twelve seconds (round 2 of #1291).
    Each line is as long as a script may be that is read for a statement: a longer one costs a
    step more on Linux, in memory, which a ratio of two sizes took for a slide from linear.
    Python's own parser is timed apart and left out: it takes a second or more for each of these
    lines, which is most of the time and none of the patterns'."""
    parser, parsing = script_files.parsed, []

    def parsed(code: str) -> ast.AST:
        begun = time.perf_counter()
        try:
            return parser(code)
        finally:
            parsing.append(time.perf_counter() - begun)

    monkeypatch.setattr(script_files, "parsed", parsed)

    def script(before: str, after: str) -> str:
        after += "\nmanuscript/methods.md\n"
        room = script_files._LONGEST - len(before) - len(after)
        return before + unit * (room // len(unit)) + after

    codes = [{name: script(before, after)}
             for before, after in (("", ""), ("x = [", "]"), ("file.path(", f"'{S1}')"),
                                   ("writeLines(", f", '{S1}')"), ("x = '", f"' ; '{S1}'"))
             for name in ("analysis/a.R", "analysis/a.py")]  # fmt: skip
    begun = time.perf_counter()
    for code in codes:
        scripts_of(code, [S1, METHODS])
    taken = time.perf_counter() - begun - sum(parsing)
    assert parsing, "a script of Python is parsed"
    assert taken < 10, f"{taken:.1f} s"


@pytest.mark.timing
def test_a_notebook_that_holds_its_pictures_is_searched_in_a_moment() -> None:
    """Every request for the text reads every script: with 40 files of the text, one notebook of
    5 MB made each wait for more than twenty seconds (round 3 of #1291)."""
    picture = base64.b64encode(random.Random(1).randbytes(3_750_000)).decode()
    cells = [{"cell_type": "code", "source": f"shutil.copy(made, '{S1}')", "metadata": {},
              "outputs": [{"output_type": "display_data", "data": {"image/png": picture}}]}]
    notebook = json.dumps({"cells": cells, "metadata": {}, "nbformat": 4})
    files = [S1, *(f"manuscript/part_{number}/S{number}.md" for number in range(2, 41))]
    begun = time.perf_counter()
    found = scripts_of({"analysis/a.ipynb": notebook}, files)
    taken = time.perf_counter() - begun
    assert found == {S1: ("analysis/a.ipynb", NAMES)}
    assert taken < 5, f"{taken:.1f} s"


def test_where_a_file_is_named_is_told_as_one_pattern_over_the_whole_script_tells_it() -> None:
    """The pattern is tried only where the name stands. Over the whole script, for each file that
    it writes, it took half an hour for scripts within every limit (the security reading)."""
    draw = random.Random(0)
    names = [script_files._name(folders, last) for folders, last in
             ((["manuscript"], "s1.md"), ([], "s1.md"), (["a", "s1.md"], "s1.md"))]  # fmt: skip
    bits = ["s1.md", "manuscript", "/", "\\", "\\n", "%s", "$dir", "$", "a", "-", " ", '"', "é",
            "_", ".", "s1"]  # fmt: skip
    once = 0
    for _ in range(4_000):
        words = "".join(draw.choice(bits) for _ in range(draw.randrange(12)))
        for name in names:
            said = script_files._named_once(name, words, script_files._Places(1_000))
            assert said == (len(name.here.findall(words)) == 1), words
            once += said
    assert once > 1_000


@pytest.mark.timing
def test_a_script_that_writes_every_file_of_the_text_is_read_in_a_moment() -> None:
    files = [f"manuscript/s{number}.md" for number in range(1_000)]
    code = {f"analysis/{number}.py": "".join(f'open("{file}", "w")\n' for file in files)
            for number in range(2)}  # fmt: skip
    begun = time.perf_counter()
    found = scripts_of(code, files)
    taken = time.perf_counter() - begun
    assert found == dict.fromkeys(files, ("analysis/0.py", True))
    assert taken < 10, f"{taken:.1f} s"


def test_a_look_ends_where_the_names_stand_at_too_many_places(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Folders called `a`, `aa`, `aaa` stand at every letter of a script of nothing else."""
    code = {"analysis/1.R": "file.copy(x, 'manuscript')", "analysis/2.py": "copy" + "a" * 5_000,
            "analysis/3.R": "# notes.md"}  # fmt: skip
    files = [METHODS, "notes.md", *(f"{'a' * long}/b.md" for long in range(1, 9))]
    assert scripts_of(code, files)["notes.md"] == ("analysis/3.R", False)
    monkeypatch.setattr(script_files, "_PLACES", 10_000)
    assert script_files.scripts_of(code, files) == (
        {METHODS: ("analysis/1.R", False)}, ["analysis/2.py", "analysis/3.R"]
    )  # fmt: skip


def test_only_so_much_of_the_scripts_is_read_for_a_statement(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The first that come, which are the smallest where `serve` lists the text."""
    line = f'open("{S1}", "w")\n'
    code = {"analysis/1.py": f"# {S1}\n", "analysis/2.py": line}
    shown = {"analysis/0.Rmd": f"{S1}\n" * 9, "analysis/1.R": "x <- 1\n" * 99, **code}
    monkeypatch.setattr(script_files, "_READ", len("".join(code.values())))
    assert scripts_of(code, [S1]) == {S1: ("analysis/2.py", True)}
    assert scripts_of(shown, [S1]) == {S1: ("analysis/2.py", True)}, "only what is read counts"
    monkeypatch.setattr(script_files, "_READ", len("".join(code.values())) - 1)
    assert script_files.scripts_of(code, [S1]) == (
        {S1: ("analysis/1.py", False)}, ["analysis/2.py"]
    )  # fmt: skip


def test_a_script_too_long_to_be_one_a_person_wrote_only_names_the_file() -> None:
    line = f"writeLines(tab, '{S1}')\n"
    assert _said("analysis/a.R", line + "x <- 1\n" * 10_000) is WRITES
    assert _said("analysis/a.R", line + "x <- 1\n" * 40_000) is NAMES


@pytest.mark.parametrize("one", ["-a", ".a", "()", "[a]", "<<a", "@a"])
def test_a_python_script_nested_past_what_the_parser_holds_only_names_the_file(one: str) -> None:
    """Python 3.10's own parser runs out of stack on such an expression and ends the process,
    which is all of `serve`: no `except` sees it (Windows, the checks of #1291)."""
    writes = f"open('{S1}', 'w').write(tab)\n"
    assert _said("analysis/a.py", f"x = a{one * (190_000 // len(one))}\n{writes}") is NAMES
    assert _said("analysis/a.py", f"x = a{one}\n" * 4_000 + writes) is WRITES


@pytest.mark.parametrize("flat", ["# " + "-" * 78 + "\n", "x = [" + "0.12, " * 20 + "]\n",
                                  "x = [" + "(1, 2), " * 20 + "]\n"])  # fmt: skip
def test_a_python_script_with_many_signs_that_nest_nothing_is_still_read(flat: str) -> None:
    writes = f"open('{S1}', 'w').write(tab)\n"
    assert _said("analysis/a.py", flat * 600 + writes) is WRITES


def test_the_most_signs_that_nest_in_a_python_script_that_is_parsed() -> None:
    writes = f"open('{S1}', 'w').write(tab)\n"
    assert _said("analysis/a.py", "x = a" + "-a" * 900 + "\n" + writes) is WRITES
    lines = "x = a" + "-a" * 100 + "\n"
    assert _said("analysis/a.py", lines * 600 + writes) is WRITES  # no line is deeper
