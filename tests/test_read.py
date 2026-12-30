"""`read`: what an agent is given of a paper, its text, its results, its references and the
scripts of its analysis (`agent_tools.code`, `agent_tools.text`).

What it is given goes to a model's provider. Each case of what is not given is a file written
here, whose words are then looked for in everything the command prints.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tracemalloc
from pathlib import Path

import pytest

from manuscript_guard.agent_tools import code
from manuscript_guard.agent_tools.passwords import without_passwords
from manuscript_guard.cli import main

EXAMPLE = Path(__file__).resolve().parents[1] / "example"
#: A row of a patient's, in every data file here, and a key and a password no one has.
ROW = "Zylberstein;1951-03-02;melanoma"
KEY = "ghp_" + "a7Kd92LmQx41ZtRv" + "Bn63WsYe08HuJp5cTg2f"
PASSWORD = "Tr0ub4dor-and-3"


@pytest.fixture
def paper(tmp_path: Path) -> Path:
    root = tmp_path / "paper"
    (root / "analysis").mkdir(parents=True)
    (root / "manuscript").mkdir()
    _settings(root, "")
    (root / "manuscript" / "main.md").write_text(
        "A line before.\n\n# Methods\n\nWe fitted a model.\n\n## 2.1 Participants\n\nAdults.\n\n"
        "# Results\n\nIt was {{results.ror.point}}.\n", encoding="utf-8")  # fmt: skip
    (root / "analysis" / "model.R").write_text("fit <- glm(y ~ x)\n", encoding="utf-8")
    return root


def _settings(root: Path, more: str) -> None:
    settings = f"schema: paper/v1\ntitle: A paper\n{more}\n"
    (root / "paper.yaml").write_text(settings, encoding="utf-8")


def asked(capsys, root: Path, *line: str) -> tuple[int, dict, str]:
    """What `read` answers: its exit, its JSON where it gives some, and all that it printed."""
    exit_code = main(["read", line[0], str(root), *line[1:], "--json"])
    said = capsys.readouterr()
    return exit_code, json.loads(said.out) if said.out.strip() else {}, said.out + said.err


def _link(at: Path, to: Path) -> None:
    try:
        at.symlink_to(to, target_is_directory=to.is_dir())
    except OSError:
        pytest.skip("this account may not make a link")


# ------------------------------------------------------------------------- the scripts


def test_the_scripts_are_listed_and_given_by_name(paper: Path, capsys) -> None:
    (paper / "analysis" / "deep").mkdir()
    (paper / "analysis" / "deep" / "prepare.do").write_text("use cohort\n", encoding="utf-8")
    exit_code, listed, _ = asked(capsys, paper, "code")
    assert exit_code == 0
    assert listed == {"scripts": ["analysis/deep/prepare.do", "analysis/model.R"], "left_out": []}
    exit_code, given, _ = asked(capsys, paper, "code", "--file", "analysis/model.R")
    assert exit_code == 0
    assert given == {
        "file": "analysis/model.R", "text": "fit <- glm(y ~ x)\n", "keys_withheld": 0,
        "letters_unread": 0,
    }  # fmt: skip


#: Files that lie beside the scripts and are none: data, what a run printed, and settings.
NOT_SCRIPTS = ("cohort.csv", "cohort.rds", "cohort.dta", "cohort.xlsx", "cohort.json", "run.log",
               "model.Rout", "report.html", "notes.txt", "notes.md", "query.sql", ".env",
               ".Rprofile", ".hidden.R", "config.yaml", "renv.lock", "cohort")  # fmt: skip


@pytest.mark.parametrize("name", NOT_SCRIPTS)
def test_a_file_that_is_no_script_is_neither_listed_nor_given(
    paper: Path, capsys, name: str
) -> None:
    (paper / "analysis" / name).write_text(ROW, encoding="utf-8")
    _, listed, said = asked(capsys, paper, "code")
    assert listed == {"scripts": ["analysis/model.R"], "left_out": []} and name not in said
    exit_code, given, said = asked(capsys, paper, "code", "--file", f"analysis/{name}")
    assert exit_code == 2 and not given and "is no script" in said and ROW not in said


def test_nothing_is_said_of_what_stands_at_a_name_that_is_refused(paper: Path, capsys) -> None:
    """A file that is there and one that is not are refused in the same words, wherever the name
    leads: by `..`, from the root of the disk, or in another folder of the paper."""
    outside = paper.parent / "secret.R"
    outside.write_text(ROW, encoding="utf-8")
    (paper / "data").mkdir()
    (paper / "data" / "clean.R").write_text(ROW, encoding="utf-8")
    for name in ("../secret.R", "analysis/../../secret.R", str(outside), outside.as_posix(),
                 "data/clean.R", "analysis/../data/clean.R", "analysis/none.R", "paper.yaml",
                 "analysis", "", "analysis/model.R/", "analysis\\model.R"):  # fmt: skip
        exit_code, given, said = asked(capsys, paper, "code", "--file", name)
        assert exit_code == 2 and not given, name
        assert said.strip() == (f"manuscript-guard read: {name} is no script of the paper's "
                                "analysis or figures; `read code` lists them"), name  # fmt: skip


@pytest.mark.parametrize("to", ["analysis/cohort.csv", "analysis/.env", "analysis/.keys/x.R",
                                "data/clean.R", "../secret.R", "analysis/renv/lib.R"])  # fmt: skip
def test_a_link_to_what_is_no_script_of_the_analysis_is_not_followed(
    paper: Path, capsys, to: str
) -> None:
    target = paper / to
    target.parent.mkdir(exist_ok=True)
    target.write_text(ROW, encoding="utf-8")
    _link(paper / "analysis" / "linked.R", target)
    _, listed, _ = asked(capsys, paper, "code")
    assert [one["file"] for one in listed["left_out"]] == ["analysis/linked.R"]
    exit_code, given, said = asked(capsys, paper, "code", "--file", "analysis/linked.R")
    assert exit_code == 2 and not given and "is left out: a link" in said and ROW not in said


def _folder_link(at: Path, to: Path) -> None:
    """A link to a folder: a junction on Windows, which any account may make."""
    if sys.platform == "win32":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(at), str(to)], check=True,
                       capture_output=True, timeout=60)  # fmt: skip
    else:
        _link(at, to)


def test_a_folder_that_links_out_of_the_analysis_is_not_entered(paper: Path, capsys) -> None:
    outside = paper.parent / "elsewhere"
    outside.mkdir()
    (outside / "theirs.R").write_text(ROW, encoding="utf-8")
    _folder_link(paper / "analysis" / "more", outside)
    _, listed, _ = asked(capsys, paper, "code")
    assert listed == {"scripts": ["analysis/model.R"], "left_out": []}
    exit_code, _, said = asked(capsys, paper, "code", "--file", "analysis/more/theirs.R")
    assert exit_code == 2 and ROW not in said


def test_an_analysis_folder_that_stands_elsewhere_is_refused(paper: Path, capsys) -> None:
    outside = paper.parent / "elsewhere"
    outside.mkdir()
    (outside / "theirs.R").write_text(ROW, encoding="utf-8")
    _settings(paper, "paths: {analysis: ../elsewhere}")
    for line in (("code",), ("code", "--file", "../elsewhere/theirs.R")):
        exit_code, given, said = asked(capsys, paper, *line)
        assert exit_code == 2 and not given and "out of the paper's own" in said


def test_the_scripts_are_those_of_the_folder_the_paper_names(paper: Path, capsys) -> None:
    (paper / "scripts").mkdir()
    (paper / "scripts" / "fit.py").write_text("fit()\n", encoding="utf-8")
    _settings(paper, "paths: {analysis: scripts}")
    assert asked(capsys, paper, "code")[1]["scripts"] == ["scripts/fit.py"]


@pytest.mark.parametrize("base", ["analysis", "figures"])
def test_installed_packages_and_hidden_folders_are_not_the_analysis(
    paper: Path, capsys, base: str
) -> None:
    for folder in ("renv", ".git", "node_modules", "site-packages"):
        (paper / base / folder).mkdir(parents=True)
        (paper / base / folder / "theirs.R").write_text("x\n", encoding="utf-8")
    listed = asked(capsys, paper, "code")[1]
    assert listed == {"scripts": ["analysis/model.R"], "left_out": []}


# ------------------------------------------------------------------ the figures' scripts


def _drawn(paper: Path, text: str = "plot(fit)\n") -> None:
    (paper / "figures").mkdir(exist_ok=True)
    (paper / "figures" / "forest.R").write_text(text, encoding="utf-8")


def test_the_scripts_of_the_figures_are_listed_and_given_too(paper: Path, capsys) -> None:
    _drawn(paper, f'plot(fit)\npw <- "{PASSWORD}"\n# {KEY}\n')
    for name in ("forest.png", "forest.render.json", "forest.review.yaml", "points.csv",
                 "points.sql"):  # fmt: skip
        (paper / "figures" / name).write_text(ROW, encoding="utf-8")
    exit_code, listed, said = asked(capsys, paper, "code")
    assert exit_code == 0 and ROW not in said
    assert listed == {"scripts": ["analysis/model.R", "figures/forest.R"], "left_out": []}
    exit_code, given, said = asked(capsys, paper, "code", "--file", "figures/forest.R")
    assert exit_code == 0 and given["text"].startswith("plot(fit)\n")
    assert given["keys_withheld"] == 2 and KEY not in said and PASSWORD not in said
    for name in ("figures/points.csv", "figures/points.sql", "figures/forest.png"):
        exit_code, given, said = asked(capsys, paper, "code", "--file", name)
        assert exit_code == 2 and not given and "is no script" in said and ROW not in said


@pytest.mark.parametrize("to", ["figures/points.csv", "figures/.keys/x.R", "data/clean.R",
                                "../secret.R", "figures/renv/lib.R"])  # fmt: skip
def test_a_link_among_the_figures_to_what_is_no_script_is_not_followed(
    paper: Path, capsys, to: str
) -> None:
    _drawn(paper)
    target = paper / to
    target.parent.mkdir(exist_ok=True)
    target.write_text(ROW, encoding="utf-8")
    _link(paper / "figures" / "linked.R", target)
    _, listed, _ = asked(capsys, paper, "code")
    assert [one["file"] for one in listed["left_out"]] == ["figures/linked.R"]
    exit_code, given, said = asked(capsys, paper, "code", "--file", "figures/linked.R")
    assert exit_code == 2 and not given and "is left out: a link" in said and ROW not in said


def test_a_link_from_a_figure_to_a_script_of_the_analysis_is_that_script(
    paper: Path, capsys
) -> None:
    _drawn(paper)
    _link(paper / "figures" / "model.R", paper / "analysis" / "model.R")
    _, given, _ = asked(capsys, paper, "code", "--file", "figures/model.R")
    assert given["text"] == "fit <- glm(y ~ x)\n"


def test_a_folder_that_links_out_of_the_figures_is_not_entered(paper: Path, capsys) -> None:
    _drawn(paper)
    outside = paper.parent / "elsewhere"
    outside.mkdir()
    (outside / "theirs.R").write_text(ROW, encoding="utf-8")
    _folder_link(paper / "figures" / "more", outside)
    _, listed, _ = asked(capsys, paper, "code")
    assert listed == {"scripts": ["analysis/model.R", "figures/forest.R"], "left_out": []}
    exit_code, _, said = asked(capsys, paper, "code", "--file", "figures/more/theirs.R")
    assert exit_code == 2 and ROW not in said


@pytest.mark.parametrize("how", ["named", "whole path", "linked"])
def test_a_figures_folder_that_stands_elsewhere_is_named_and_closes_nothing_else(
    paper: Path, capsys, how: str
) -> None:
    """The analysis was read before the figures were, in such a paper too."""
    outside = paper.parent / "elsewhere"
    outside.mkdir()
    (outside / "theirs.R").write_text(ROW, encoding="utf-8")
    if how != "linked":
        where = "../elsewhere" if how == "named" else outside.as_posix()
        _settings(paper, f"paths: {{figures: '{where}'}}")
    else:
        _folder_link(paper / "figures", outside)
    exit_code, listed, said = asked(capsys, paper, "code")
    assert exit_code == 0 and listed["scripts"] == ["analysis/model.R"] and ROW not in said
    assert listed["left_out"] == [{"file": "figures", "why": code.FOLDER_ELSEWHERE}]
    assert "elsewhere" not in said
    for name in ("../elsewhere/theirs.R", "figures/theirs.R", f"{outside.as_posix()}/theirs.R",
                 "figures"):  # fmt: skip
        exit_code, given, said = asked(capsys, paper, "code", "--file", name)
        assert exit_code == 2 and not given and ROW not in said


@pytest.mark.parametrize("paths", ["{figures: analysis}", "{figures: analysis/plots}",
                                   "{analysis: figures/code, figures: figures}"])  # fmt: skip
def test_a_script_in_both_folders_is_listed_once(paper: Path, capsys, paths: str) -> None:
    _settings(paper, f"paths: {paths}")
    for folder in ("analysis/plots", "figures/code"):
        (paper / folder).mkdir(parents=True)
        (paper / folder / "forest.R").write_text("plot(fit)\n", encoding="utf-8")
    listed = asked(capsys, paper, "code")[1]["scripts"]
    assert len(listed) == len(set(listed)) and [one for one in listed if "forest.R" in one]
    name = next(one for one in listed if "forest.R" in one)
    assert asked(capsys, paper, "code", "--file", name)[1]["text"] == "plot(fit)\n"


def test_a_paper_with_no_analysis_gives_the_scripts_of_its_figures(paper: Path, capsys) -> None:
    _drawn(paper)
    (paper / "analysis" / "model.R").unlink()
    (paper / "analysis").rmdir()
    assert asked(capsys, paper, "code")[1]["scripts"] == ["figures/forest.R"]


def test_the_keys_of_a_script_are_taken_out_and_its_code_is_left(paper: Path, capsys) -> None:
    script = (
        "import os\n"
        f'token = "{KEY}"\n'
        f'con = connect(user="ada", password="{PASSWORD}")\n'
        "password = args.password\n"
        'api_key = os.environ["REDCAP_TOKEN"]\n'
    )
    (paper / "analysis" / "pull.py").write_text(script, encoding="utf-8")
    exit_code, given, said = asked(capsys, paper, "code", "--file", "analysis/pull.py")
    assert exit_code == 0 and KEY not in said and PASSWORD not in said
    assert given["text"] == script.replace(KEY, "[key withheld]").replace(
        PASSWORD, "[key withheld]")  # fmt: skip
    assert given["keys_withheld"] == 2 and given["letters_unread"] == 0


@pytest.mark.parametrize("encoding, note", [("latin-1", "âge à l'entrée"), ("cp932", "年齢")])
def test_a_script_in_other_letters_says_how_many_were_not_read(
    paper: Path, capsys, encoding: str, note: str
) -> None:
    (paper / "analysis" / "old.R").write_bytes(f"# {note}\nx <- 1\n".encode(encoding))
    given = asked(capsys, paper, "code", "--file", "analysis/old.R")[1]
    assert given["text"].endswith("\nx <- 1\n")
    assert given["letters_unread"] == given["text"].count(chr(0xFFFD)) > 0


def test_a_key_of_a_line_as_long_as_data_is_taken_out(paper: Path, capsys) -> None:
    (paper / "analysis" / "long.R").write_text(
        f'password <- "{PASSWORD}"; x <- c({"1, " * 2000}1)\n', encoding="utf-8")  # fmt: skip
    assert PASSWORD not in asked(capsys, paper, "code", "--file", "analysis/long.R")[2]


#: A token with no form of its own, as many research services give.
TOKEN = "9f3kQ27xLm81ZtRv"
#: A line of a script, `@` standing for what is typed in it, in the ways `sent.keys` does not know.
TYPED_IN = [
    'ch <- odbcDriverConnect("driver={SQL Server};server=srv1;uid=ada;pwd=@")',
    'ch <- odbcDriverConnect("driver={SQL Server};PWD=@;uid=ada")',
    'con = pyodbc.connect("UID=ada; Password = @; Encrypt=yes")',
    'con = pyodbc.connect("UID=ada;PWD={@;1};Encrypt=yes")',
    '           pwd=@"',
    "con = psycopg2.connect('host=srv password=@ user=ada')",
    "con = psycopg2.connect('host=srv user=ada password=@')",
    "connect to odbc (user=ada password=@);",
    "select * from connection to odbc (user=ada password=@) as cohort",
    "connect to odbc (password=@ user=ada);",
    'd <- read.csv("https://server.example/export?format=csv&token=@")',
    "# see https://server.example/export?token=@&format=csv",
    'con <- dbConnect("postgresql://ada:TOK@server.example/cohort")',
    'r <- GET(u, add_headers(Authorization = "Bearer @"))',
    'r <- GET(u, add_headers(Authorization = paste("Bearer", "@")))',
    'headers = {"Authorization": "Basic @=="}',
    'password: str = "@"', 'pw <- "@"', "cfg$pass = '@'", 'passphrase="@"', 'cfg["pw"] = "@"',
    "%let pw = @;", "%let dbpw = @;", 'dbpass <- "@"', "pw=@", "    password=@",
    "libname cdw oracle user=ada password=@", '"host = srv user = ada password = @"',
    'paste0("Bearer ", "@")', 'h = "Bearer " + "@"', 'sprintf("Bearer %s", "@")',
    'local pw "@"', 'global password "@"', "global password @", 'assign("pw", "@")',
    '"@" -> password', "alter user ada password '@'", "pwd <-\\\n  '@'", "password =\n    '@'",
    'pwd <- Sys.getenv("PW", "@")', 'pwd = os.getenv("PW") or "@"', 'pwd = password or "@"',
    'assign("password",\n  "@")', "# mot de passe : @",
    "client_secret = @", "s3(access_key=@)", "%let u = postgresql://ada@corp.example:TOK@srv/db;",
    'passwords <- c(ada = "@")', 'requests.get(url, auth=("ada", "@"))', "# Passwort: @",
    'authenticate("ada", "@", type = "basic")', 'auth = HTTPBasicAuth("ada", password="@")',
    'paste0("uid=ada;pwd=", "@")', 'census_api_key("@")', '"https://server.example/export?key=@"',
    '"postgresql://ada@corp.example:TOK@server.example/cohort"',
    'add_headers(Authorization = "@")', "password(@) clear",
    "odbc load, exec(q) dsn(cohort) user(ada) password(@)",
    'odbc load, exec(q) dsn(cohort) user("ada") password("@")',
    "# auth_key: @", "auth_key: @", "It is asked with the auth_key: @", "auth_key = @",
    "# api.key: @", "api.key: @", "It is asked with the api.key: @", "api.key = @",
    "# secret.key: @",
]


def _typed(line: str, secret: str) -> str:
    return line.replace("TOK", secret) if "TOK" in line else line.replace("@", secret)


@pytest.mark.parametrize("line", TYPED_IN)
def test_a_password_with_its_name_beside_it_is_taken_out_of_the_code(
    paper: Path, capsys, line: str
) -> None:
    """Each went to the provider as typed, `keys_withheld: 0` (rounds 1 and 2 of #1315)."""
    script = f"x <- 1\n{line}\ny <- 2\n"
    (paper / "analysis" / "db.R").write_text(_typed(script, TOKEN), encoding="utf-8")
    _exit, given, said = asked(capsys, paper, "code", "--file", "analysis/db.R")
    assert TOKEN not in said and given["keys_withheld"] == 1
    assert given["text"].startswith("x <- 1\n" + re.match(r"[\s#]*\w*", line)[0])
    assert given["text"].endswith("\ny <- 2\n")


@pytest.mark.timing
@pytest.mark.parametrize("said", [
    "=", "pw=", ";pw={", "://a:", "=a pw", "pw(", "pw: a ", "Bearer abc-", "-abc", "data:a/b,",
    "<svg ", " ", "\t", "( ", '"pw=%s", ', "--pw a ", "a, ", '\\"pw\\": ', "' ", '" ', "\\",
])  # fmt: skip
@pytest.mark.parametrize("first", ["Bearer pw", '"pw=', "password = f(", '"--pw", "a" or ',
                                   "a, pw = ", "!t --pw "])
def test_a_table_on_one_line_is_read_in_time_that_grows_with_it(
    first: str, said: str, assert_linear
) -> None:
    """Hours, where a pattern looks to the end of the line from each of its letters. 8,000 spaces
    after `"pw=` took 28 seconds, where two runs of them met (round 3 of #1315)."""
    def read(line: str) -> None:
        without_passwords(line)
        code._WRITTEN_IN.sub("", line)

    assert_linear(lambda n: first + said * n + "1", read, 8_000 // len(said),
                  f"a script's line of {said!r} after {first!r}")  # fmt: skip


@pytest.mark.parametrize("first", ['"pw=', "'pw=", 'pw = """'])
def test_a_long_line_is_read_without_a_place_kept_for_each_of_its_characters(first: str) -> None:
    """380 MB for a line of a million tabs: the Mac that runs the tests took twice the time a
    character that it took of a short line, and the test of the time failed."""
    line = first + "\t" * 200_000 + "1"
    tracemalloc.start()
    try:
        without_passwords(line)
        taken = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert taken // len(line) < 20


@pytest.mark.parametrize("line", [
    'pwd <- paste0(\n  "@")', 'password = """\n@\n"""', 'x = "uid=ada;pwd=" + \\\n  "@"',
    'x <- paste0("uid=ada;pwd=",\n  "@")',
])  # fmt: skip
def test_a_password_that_goes_on_at_the_next_line_is_taken_out(
    paper: Path, capsys, line: str
) -> None:
    script = f"x <- 1\n{line.replace('@', TOKEN)}\n\ny <- 2\n"
    (paper / "analysis" / "db.R").write_text(script, encoding="utf-8")
    _exit, given, said = asked(capsys, paper, "code", "--file", "analysis/db.R")
    assert TOKEN not in said and given["keys_withheld"]
    assert given["text"].startswith("x <- 1\n") and given["text"].endswith("\ny <- 2\n")


#: Where what stands is what was typed: in a text, after SAS's `%let`, `libname` and `connect to`,
#: in Stata's option and macro.
@pytest.mark.parametrize("secret", [
    "LabPass1", "mypass", "MySecret", "Winter2024", "Winter2024!", "winterberry",
])  # fmt: skip
@pytest.mark.parametrize("line", [
    'odbcDriverConnect("server=srv1;uid=ada;PWD=@;")', '"uid=ada;PWD=@"', '"uid=ada;pass=@"',
    '"uid=ada;PWD={@};"', "'uid=ada;pw=@;db=x'", '"password: @"', 'f(\'it\', "uid=ada;pw=@")',
    "%let password=@;", "%let dbpw = @;", "%let pw = @;", "%if &x %then %let pw = @;",
    "libname x oracle user=ada pw=@ path=p;", "libname x oracle user=ada password=@",
    "connect to odbc (user=ada password=@);", "from connection to odbc (user=ada pw=@) as c",
    "password(@)", "odbc load, dsn(d) pass(@) clear", "global pw @", "qui local pass @",
    'x <- connect("uid=ada;\n  PWD=@;\n  db=x")', 'x <- connect("uid=ada;\n  PWD=@")',
    '"user: ada, password: @, db: x"', '"uid=ada;token=\'@\';db=x"',
])
def test_a_password_that_ends_as_the_name_of_one_is_no_variable(line: str, secret: str) -> None:
    """`LabPass1` was taken for a variable called so, in a text too, and `Winter2024` for a year of
    weights (round 3 of #1315)."""
    said = without_passwords(f"x <- 1\n{line.replace('@', secret)}\ny <- 2")
    assert secret.rstrip("!") not in said, said
    assert said.startswith("x <- 1\n" + line[:3]) and said.endswith("\ny <- 2")


@pytest.mark.parametrize("line", [
    'pw: str = "@"', 'db_pass: str = "@"', 'token: str = "@"', 'pw: str | None = "@"',
    'pw: Optional[str] = "@"', 'pw: str = os.getenv("PW", "@")', "# pw: @", "# pw = @",
    'pw <- Sys.getenv("PW", unset = "@")', 'pw = os.getenv("PW") or "@"',
    'password = args.password if args.password else "@"', 'pw <- Sys.getenv("PW") %||% "@"',
    'pw <- if (nzchar(x)) x else "@"', 'pw = os.environ.get("DBP", "@")', "password=@;",
    'parser.add_argument("--password", default="@")', '    pwd=@")', "  Pwd=@;",
    'make_option(c("-p", "--pw"), type = "character", default = "@")',
    'config.get("password", default="@")', 'getOption("db.password") %||% "@"',
    'p.add_argument(\n    "--password",\n    type=str,\n    default="@",\n)',
    'p.add_argument("--pw", type=str,\n               default="@")',
    'password = os.environ.get(\n    "DBP",\n    "@",\n)',
    'password = os.environ.get(\n    "DBP", "@"\n)', 'pw = os.getenv(\n    "DBP", "@"\n)',
    'password <- Sys.getenv(\n  "DBP",\n  unset = "@"\n)',
    'password = (\n    os.getenv("DBP")\n    or "@"\n)', 'pw = (\n    x\n    or "@"\n)',
    'c = connect("""\n  host=srv\n  password=@\n""")', 'pw <- Sys.getenv("PW") %||%\n  "@"',
    'make_option(\n  c("-p", "--password"),\n  type = "character",\n  default = "@"\n)',
    'password <- args$password %||%\n  "@"', 'pw <- args$pw %||%\n  "@"',
    'pw <- if (x) y else\n  "@"', 'connect(password=args.password if a else "@", token=x)',
    'p.add_argument("--password"\n  , default = "@")', 'connect(h, Sys.getenv("PW", unset = "@"))',
    'password = get("a)",\n  "@")',
    "# token: @=", 'pwd = f(x, "@"', 'password = f(\n  "a",\n  "b",\n  c,\n  "@")',
    'make_option(c("-p", "--password"),\n  type = "character",\n  default = "@")',
])
def test_a_password_given_beside_what_asks_for_it_is_taken_out(line: str) -> None:
    """A default was taken out in some forms, and after `pw`, `pass` and `token` in none."""
    for secret in ("Hunter2sea", "LabPass1", "Winter2024"):
        said = without_passwords(f"x <- 1\n{line.replace('@', secret)}\ny <- 2")
        assert secret not in said, said
        assert said.startswith("x <- 1\n") and said.endswith("\ny <- 2")


@pytest.mark.parametrize("secret", [
    "Hunter2sea", "LabPass1", "mypass", "MySecret", "Winter2024", "winterberry",
])  # fmt: skip
@pytest.mark.parametrize("line", [
    'sprintf("uid=%s;pwd=%s", "ada", "@")', '"uid=ada;pwd=%s" % "@"', '"pw=%s;db=x" % ("@",)',
    'sprintf(\n  "uid=%s;pwd=%s",\n  "ada",\n  "@"\n)', 'sprintf("pwd=%s db=x",\n  "@")',
    'x = ("uid=%s;pwd=%s"\n     % ("ada", "@"))', '\'{"password":"%s"}\' % "@"',
    'parser.add_argument("--password", "-p", default="@")', 'option("--pw", "-w", default="@")',
    'click.option("--password", "-p", "password", default="@")',
    'click.option("--password", "password", default="@")',
    'click.option(\n  "--password",\n  "-p",\n  default="@",\n)',
    'p.add_argument("--password", "-p",\n  default="@")',
    'click.option("--password", "dbword",\n  default="@")',
    'f(get("password"), g(\n  "a"), default="@")', '["tool", "--password", "@"]',
    'f("--password", "-p", g(\n  "a"), default="@")',
    'user, password = "ada", "@"', 'user, pw = "ada", "@"', 'pw, user = "@", "ada"',
    'user, password = os.environ["USER"], "@"', 'user, pw = [f("a"), "@"]',
    'self.user, self.password = "ada", "@"', '(user, pw) = ("ada", "@")',
    'user, pw = (\n  "ada",\n  "@",\n)',
    '"{\\"password\\":\\"@\\"}"', '"{\\"user\\": \\"ada\\", \\"pw\\": \\"@\\"}"',
    '"{\\"password\\":\\"%s\\"}",\n  "@")',
    "!tool --user ada --password @", "!tool --password @ --db x", 'system("tool --password @")',
    'os.system("tool --token @ --db x")', "!tool --pass '@' --db x", "!tool -password @",
    "!tool --password=@ --db x", "tool --pw=@", "%env PW = @",
    "%env DB_PASSWORD @", "%env DB_PASS @", "%set_env PW @", "%env DB_PASSWORD=@",
])
def test_a_password_typed_in_an_ordinary_way_is_taken_out(line: str, secret: str) -> None:
    """Filled into a text, after an option's short name, given with others at once, in JSON typed
    in a text, and after a shell's option: each was left (round 4 of #1315)."""
    said = without_passwords(f"x <- 1\n{line.replace('@', secret)}\ny <- 2")
    assert secret not in said, said
    assert said.startswith("x <- 1\n") and said.endswith("\ny <- 2")


def test_what_follows_the_call_a_password_stands_in_is_left() -> None:
    said = without_passwords(
        'con <- connect(\n  password = Sys.getenv(\n    "DBP", "Hunter2sea"), host = "srv2")\n'
        'p.add_argument(\n  "--password", type=str\n)\nf(default="mean2")\n'
    )
    assert "Hunter2sea" not in said and 'host = "srv2")' in said and 'f(default="mean2")' in said
    said = without_passwords('f(\n  g(password = args.password), "a1")\nh(\n  "b2")')
    assert '"a1")' in said and '"b2")' in said
    assert 'y = "b2"' in without_passwords('# --token (see\ny = "b2"\n)')


def test_a_number_is_a_password_where_the_name_is_one_and_no_count() -> None:
    assert "42" not in without_passwords('"uid=ada;pwd=42;db=x"\npassword = 42\n%let pwd = 42;')


#: What a value may hold: a quote, a bracket, or what ends one elsewhere.
@pytest.mark.parametrize("secret", [
    "it's4Me!x9", "ab)cd9", "ab'cd9", "ab;cd9", "ab, cd9", "ab cd9", "{ab;cd9}", "ab\\\"cd9",
])  # fmt: skip
@pytest.mark.parametrize("line", [
    'pw <- "@"', '"uid=ada;pwd=@"', 'password("@")', 'connect(user="ada", password="@")',
    '"postgresql://ada:TOK!@srv/db"', "'postgresql://ada:TOK!@srv/db'",
])  # fmt: skip
def test_no_part_of_a_password_is_left(paper: Path, capsys, line: str, secret: str) -> None:
    (paper / "analysis" / "db.R").write_text(_typed(line, secret), encoding="utf-8")
    said = asked(capsys, paper, "code", "--file", "analysis/db.R")[2]
    if "://" not in line or " " not in secret:  # An address has no space in it.
        assert "cd9" not in said and "x9" not in said, said


@pytest.mark.parametrize("line", [
    "password = args.password", 'password <- Sys.getenv("PW")',
    "con = connect(host=h, password=pw)",
    'ch <- odbcDriverConnect(paste0("uid=ada;pwd=", pw))', "# Basic characteristics of patients",
    "# Basic demographics/characteristics", "# Basic COVID-19 model",
    "# the Bearer authentication of the server", 'paste("Bearer", token_of_today)',
    "local wt \"[pw=perwt]\"", "regress y x [pw=perwt];", "if score>50 then pass=1;",
    "ipw <- 1 / predict(fit2, newdata = d)", "%svy(data=d, pw=perwt2010, by=sex)",
    'unnest_tokens(word, text, token = "ngrams", n = 2)', "f <- function(user, password, host) 1",
    'pwd <- rstudioapi::askForPassword("Database password")', "x <- c(password = NULL, y = 2)",
    'password = os.environ["PW"]', 'password = os.environ.get("PW")', "password=password, host=h",
    'password <- keyring::key_get("db", "ada")', "pwd = getpass.getpass('Password: ')",
    'x <- readline("Password: ")', "libname x odbc password=&dbpw.;",
    "odbc load, password(`pw')", "if not password:\n    stop()",
    'con = f"uid=ada;pwd={pw};host=srv"', "password = config$db$password", 'bypass <- "CABG"',
    'password = cfg["password"]', "def connect(user: str, password: str):",
    'password_file = "a.txt"',
    'levels = c("Basic", "Fully adjusted")', "password <- readLines('pw.txt')[1]",
    'x <- c("author", "login")', 'levels = ("pass", "minor-revision")', 'TOKEN = "OSF_TOKEN"',
    'compass <- "north"', 'odbc(uid = "ada", pwd = , db = "x")', "mean x [pw=wt2010adj], over(sex)",
    'headers["x-api-key"] = key', 'help = "Pass \'name\' to tell them apart."',
    'if kind == "password":\n    x = 1', 'f("OPENAI_API_KEY",\n  **more)',
    'model(author = c("Lee", "Kim"))', "if password is None:",
    "if (pass == 'all') x", "passes = 'all'", "tokens = text.split()", "bypass = 3",
    'read.csv("https://server.example:8080/export?format=csv")', 'pass_rate <- mean(d$pass)',
    "%let year = Winter2024;", 'sprintf("n_pass = %d", n)', "pass(1)", '"pass=1"', "pw = 0.05",
    'sqldf("select * from d where pass = 1 and age > 40")', "pw <- ifelse(trt == 1, 1/p, 1/(1-p))",
    'con = f"uid=ada;pwd={cfg.password};host=srv"', 'glue("uid=ada;pwd={pw};host=srv")',
    '"uid=ada;pwd={pw};host=srv".format(pw=pw)', '"uid=ada;pwd=&pw;host=srv"', '"pwd=$pw;uid=ada"',
    'connect(password=args.password, host="srv2")', 'paste0("pwd=", pw2)', "pw <- NULL",
    'x = f(password=password, default="mean2")\n', "local pass = `pass' + 1", "scalar pw = 0.8",
    'connect(sprintf("uid=%s;pwd=%s", user, pw), host = "srv2")', "!tool --password $PW --db x",
    'connect(sprintf("uid=%s;pwd=%s",\n  user, pw), host = "srv2")\nq("a1")', "%env DB_PASSWORD",
    'p.add_argument("--password", "-p", help="a password")', "!tool --password {pw} --db x",
    "!tool --password=$PW --db x",
    'system("tool --password ${PW} --db x")', 'n, m = "a1", "b2"', '!tool --password "$PW" --db x',
    'p.add_argument("--password", f(\n  "a"))\nq(default="mean2")',
    'the `"else"`-token (see\nrec(x, rec = "1,2=1; 3,4=2")', "loss at -gpass dB",
    "# the `db`-password is asked for", 'connect(sprintf("pwd=%s", pw),\n  host = "srv2")',
    'x = "uid=%s;pwd=%s" % (\n  user, pw)\ny = "b2"', 'user, pw = auth.split(":", 1)',
    'user, pw = dialog(\n  "A title")', 'f("--pw", g(\n  "a"))\ny(default="b2")',
    'user, n = "a1", f(password=pw)', '!tool --password', "!tool --password --db x",
    "by `g': gen pw = pass", 'f(password = pw); h(k(\n  default="mean2"))',
    '"uid=ada;pwd=;db=x"', 'cols = ["a", "password"]\nq(default="mean2")',
    'p.add_argument("--password", help="a password")\nq(default="mean2")', "# don't: password = pw",
    "#' @param password as pw\n#' connect(password = pw)", "pw <- f(\n  type = \"response2\")",
    "auth_key = os.environ['K']", "f(auth_key=auth_key, n=2)", 'auth_key <- Sys.getenv("K")',
    "api.key = opts$key", "f(api.key = api.key, n = 2)", 'api.key <- Sys.getenv("K")',
    'api.key.file <- "a.txt"', "GET(u, query = list(key = api.key, n = 2))",
])  # fmt: skip
def test_code_that_names_a_password_and_holds_none_is_left(paper: Path, capsys, line: str) -> None:
    (paper / "analysis" / "db.R").write_text(line + "\n", encoding="utf-8")
    given = asked(capsys, paper, "code", "--file", "analysis/db.R")[1]
    assert given == {"file": "analysis/db.R", "text": line + "\n", "keys_withheld": 0,
                     "letters_unread": 0}  # fmt: skip


def test_what_stands_beside_a_password_in_quotes_is_kept(paper: Path, capsys) -> None:
    """The query of a cohort may stand on the line of the connection."""
    line = 'd <- q(connect(password = "@", host = h), "select age from cohort where age > 50")\n'
    (paper / "analysis" / "db.R").write_text(line.replace("@", TOKEN), encoding="utf-8")
    given = asked(capsys, paper, "code", "--file", "analysis/db.R")[1]
    assert given["text"] == line.replace("@", "[key withheld]") and given["keys_withheld"] == 1


def test_a_password_with_no_name_beside_it_is_not_known_for_one(paper: Path, capsys) -> None:
    """A known gap (Known gaps, "The analysis code an agent is given holds what its author typed
    in it."), and so are rows of data typed into a script."""
    script = f'con <- dbConnect(drv, "srv", "ada", "{PASSWORD}")\nd <- read.csv2(text = "{ROW}")\n'
    for line in ("!mysql -u ada -pHunter2sea", "!curl -u ada:winterberry"):
        assert without_passwords(line) == line
    (paper / "analysis" / "db.R").write_text(script, encoding="utf-8")
    text = asked(capsys, paper, "code", "--file", "analysis/db.R")[1]["text"]
    assert PASSWORD in text and ROW in text


@pytest.mark.parametrize("line", [
    'pw <-\n  "Hunter2sea"', 'pwd_prod <- "Hunter2sea"', 'input$password == "Hunter2sea"',
    '"pwd=$Hunter2sea;"', 'x <- c("\n  password=mypass\n")',
    'paste0("uid=ada;pwd=", "#Hunter2sea", ";db=x")', 'pw <- ifelse(is.na(pw), "Hunter2sea", pw)',
    'pw = coalesce(pw, "Hunter2sea")', 'pw: str = Field(default="Hunter2sea")',
    'password <- if (a) {\n  b\n} else {\n  "Hunter2sea"\n}',
    'c(user, password) %<-% c("ada", "Hunter2sea")', '# the password was "Hunter2sea"',
    "* password Hunter2sea ;", "data a(pw=winterberry);", "# pw: winterberry",
    'local pw "winterberry"', 'pw = b"winterberry".decode()', "export DB_PASSWORD=mypass",
    "password: mypass",
])  # fmt: skip
def test_a_password_in_a_form_the_rule_does_not_read_is_left(line: str) -> None:
    """A known gap (Known gaps, "The analysis code an agent is given holds what its author typed
    in it."). A form that is read one day goes from here to the tests above."""
    said = without_passwords(line)
    assert any(one in said for one in ("Hunter2sea", "winterberry", "mypass"))


def _notebook(**more) -> dict:
    printed = {"output_type": "execute_result", "data": {"text/plain": [ROW]}, "metadata": {}}
    return {"nbformat": 4, "nbformat_minor": 5, "metadata": {"title": ROW}, "cells": [
        {"cell_type": "markdown", "metadata": {}, "source": ["# The model\n", "It is fitted."],
         "attachments": {"a.png": {"image/png": ROW}}},
        {"cell_type": "code", "metadata": {"note": ROW}, "execution_count": 1,
         "source": f'token = "{KEY}"\ncohort.head()', "outputs": [printed]},
        {"cell_type": "raw", "metadata": {}, "source": ROW},
        {"cell_type": "markdown", "metadata": {},
         "source": "![a figure](data:image/png;base64,aGlkZGVu) as seen"},
    ], **more}  # fmt: skip


def test_a_notebook_gives_its_code_and_its_notes_and_nothing_it_printed(
    paper: Path, capsys
) -> None:
    file = paper / "analysis" / "look.ipynb"
    file.write_text(json.dumps(_notebook()), encoding="utf-8")
    exit_code, given, said = asked(capsys, paper, "code", "--file", "analysis/look.ipynb")
    assert exit_code == 0 and ROW not in said and KEY not in said and "aGlkZGVu" not in said
    assert given["text"] == (
        "# %% [markdown]\n# The model\nIt is fitted.\n\n"
        '# %%\ntoken = "[key withheld]"\ncohort.head()\n\n'
        "# %% [markdown]\n![a figure]([left out]) as seen")  # fmt: skip


@pytest.mark.parametrize("held", [
    json.dumps({"nbformat": 3, "worksheets": [{"cells": [{"cell_type": "code", "input": ROW}]}]}),
    json.dumps([ROW]), ROW, "[" * 100_000,
], ids=["format 3", "a list", "a row", "brackets"])  # fmt: skip
def test_a_notebook_that_is_not_read_as_one_is_not_given_as_text(
    paper: Path, capsys, held: str
) -> None:
    (paper / "analysis" / "old.ipynb").write_text(held, encoding="utf-8")
    exit_code, given, said = asked(capsys, paper, "code", "--file", "analysis/old.ipynb")
    assert exit_code == 2 and not given and ROW not in said


def test_a_table_saved_as_a_script_is_left_out(paper: Path, capsys, monkeypatch) -> None:
    (paper / "analysis" / "saved.R").write_bytes(ROW.encode("utf-16"))
    exit_code, _, said = asked(capsys, paper, "code", "--file", "analysis/saved.R")
    assert exit_code == 2 and "cannot be read as text" in said
    monkeypatch.setattr(code, "LARGEST", 20)
    (paper / "analysis" / "dump.R").write_text(ROW * 9, encoding="utf-8")
    listed = asked(capsys, paper, "code")[1]
    assert {"file": "analysis/dump.R", "why": code.LARGE} in listed["left_out"]
    # A notebook is measured by what is given of it: most of one is what it printed.
    cell = {"cell_type": "code", "source": "x" * 21, "outputs": []}
    (paper / "analysis" / "big.ipynb").write_text(json.dumps({"cells": [cell]}), encoding="utf-8")
    exit_code, given, _ = asked(capsys, paper, "code", "--file", "analysis/big.ipynb")
    assert exit_code == 2 and not given


@pytest.mark.parametrize("custodian, held", [
    ("{restricts_sending: true}", True), ('{restricts_sending: "yes"}', True), ("yes", True),
    ("{restricts_sending: false}", False), ("{}", False),
])  # fmt: skip
def test_no_code_is_given_where_the_custodian_restricts_sending(
    paper: Path, capsys, custodian: str, held: bool
) -> None:
    _settings(paper, f"custodian: {custodian}")
    _drawn(paper)
    for line in (("code",), ("code", "--file", "analysis/model.R"),
                 ("code", "--file", "figures/forest.R")):  # fmt: skip
        exit_code, given, said = asked(capsys, paper, *line)
        assert (exit_code == 2 and not given and "custodian" in said) == held
    # The rest of the paper is read as it was.
    assert asked(capsys, paper, "text")[0] == 0


# ---------------------------------------------------------------------------- the text


def test_the_text_is_outlined_and_given_by_section_as_it_is_saved(paper: Path, capsys) -> None:
    exit_code, said, _ = asked(capsys, paper, "text")
    (file,) = said["files"]
    assert exit_code == 0 and (file["file"], file["part"]) == ("manuscript/main.md", "main")
    assert [(one["title"], one["level"], one["line"]) for one in file["sections"]] == [
        ("", 0, 1), ("Methods", 1, 3), ("2.1 Participants", 2, 7), ("Results", 1, 11)]  # fmt: skip
    (one,) = asked(capsys, paper, "text", "--section", "methods")[1]["passages"]
    assert one["text"] == ("# Methods\n\nWe fitted a model.\n\n## 2.1 Participants\n\nAdults.\n\n")
    assert (one["section"], one["line"]) == ("Methods", 3)
    (one,) = asked(capsys, paper, "text", "--section", "Participants")[1]["passages"]
    assert one["text"] == "## 2.1 Participants\n\nAdults.\n\n"
    (one,) = asked(capsys, paper, "text", "--section", "Results")[1]["passages"]
    assert "{{results.ror.point}}" in one["text"]
    (one,) = asked(capsys, paper, "text", "--file", "manuscript/main.md")[1]["passages"]
    assert one["text"] == (paper / "manuscript" / "main.md").read_text(encoding="utf-8")


def test_a_section_the_supplement_has_too_is_given_twice_or_by_its_file(
    paper: Path, capsys
) -> None:
    (paper / "manuscript" / "supplementary").mkdir()
    (paper / "manuscript" / "supplementary" / "s1.md").write_text("# Methods\n\nMore.\n")
    both = asked(capsys, paper, "text", "--section", "Methods")[1]["passages"]
    assert [one["part"] for one in both] == ["main", "supplement"]
    (one,) = asked(capsys, paper, "text", "--section", "Methods",
                   "--file", "manuscript/supplementary/s1.md")[1]["passages"]  # fmt: skip
    assert one["text"] == "# Methods\n\nMore.\n"


def test_a_section_of_a_latex_paper_is_given_in_latex(paper: Path, capsys) -> None:
    (paper / "manuscript" / "main.md").unlink()
    (paper / "manuscript" / "main.tex").write_text(
        "\\documentclass{article}\n\\begin{document}\n\\section{Methods}\nWe fitted a model."
        "\n\\section{Results}\nIt was \\mg{results.ror.point}.\n\\end{document}\n",
        encoding="utf-8")  # fmt: skip
    (one,) = asked(capsys, paper, "text", "--section", "Methods")[1]["passages"]
    assert one["text"].startswith("\\section{Methods}\nWe fitted a model.\n")
    assert "Results" not in one["text"]
    (one,) = asked(capsys, paper, "text", "--section", "Results")[1]["passages"]
    assert "\\mg{results.ror.point}" in one["text"]


def test_a_section_of_a_latex_paper_is_given_without_the_files_it_takes_in(
    paper: Path, capsys
) -> None:
    """A known gap (Known gaps, "A section of a LaTeX paper is given without the files it takes
    in.")."""
    (paper / "manuscript" / "main.md").unlink()
    (paper / "manuscript" / "main.tex").write_text(
        "\\documentclass{article}\n\\begin{document}\n\\section{Methods}\n\\input{methods}"
        "\n\\end{document}\n", encoding="utf-8")  # fmt: skip
    (paper / "manuscript" / "methods.tex").write_text("We fitted a model.\n", encoding="utf-8")
    (one,) = asked(capsys, paper, "text", "--section", "Methods")[1]["passages"]
    assert "\\input{methods}" in one["text"] and "fitted" not in one["text"]
    listed = [file["file"] for file in asked(capsys, paper, "text")[1]["files"]]
    assert listed == ["manuscript/main.tex", "manuscript/methods.tex"]
    (one,) = asked(capsys, paper, "text", "--file", "manuscript/methods.tex")[1]["passages"]
    assert one["text"] == "We fitted a model.\n"


def test_what_is_no_file_or_section_of_the_text_is_refused(paper: Path, capsys) -> None:
    for line in (("--file", "paper.yaml"), ("--file", "../secret.md"), ("--section", "Funding"),
                 ("--file", "analysis/model.R"), ("--file", "")):  # fmt: skip
        exit_code, given, _ = asked(capsys, paper, "text", *line)
        assert exit_code == 2 and not given, line


def test_a_file_of_the_text_that_links_out_of_the_paper_is_named_and_not_given(
    paper: Path, capsys
) -> None:
    outside = paper.parent / "theirs.md"
    outside.write_text(ROW, encoding="utf-8")
    _link(paper / "manuscript" / "linked.md", outside)
    exit_code, said, printed = asked(capsys, paper, "text")
    assert exit_code == 0 and ROW not in printed
    assert said["left_out"] == ["manuscript/linked.md"]
    exit_code, _, printed = asked(capsys, paper, "text", "--file", "manuscript/linked.md")
    assert exit_code == 2 and ROW not in printed


def _tree(paper: Path) -> tuple[Path, Path]:
    """A letter beside the manuscript, in a folder of its own, and a link to that folder."""
    (paper / "letters").mkdir()
    (paper / "letters" / "letter.md").write_text(f"# Reviewer 1\n\n{ROW}\n", encoding="utf-8")
    (paper / "manuscript" / "supplementary").mkdir()
    _folder_link(paper / "manuscript" / "supplementary" / "more", paper / "letters")
    return paper / "manuscript", paper / "letters" / "letter.md"


def test_a_file_that_a_link_in_the_manuscript_s_folder_leads_to_is_no_text(
    paper: Path, capsys
) -> None:
    """The letter was a file of the supplement, given whole, and `explain` could then quote it
    (round 1 of #1315)."""
    from manuscript_guard.agent_tools.text import quotable
    from manuscript_guard.contracts import load_project

    _manuscript, letter = _tree(paper)
    _exit, said, printed = asked(capsys, paper, "text")
    # Python walks into a linked folder on Windows, and elsewhere it does not.
    assert set(said["left_out"]) <= {"manuscript/supplementary/more/letter.md"}
    assert [one["file"] for one in said["files"]] == ["manuscript/main.md"]
    named = ("--file", "manuscript/supplementary/more/letter.md")
    for line in (("--section", "Reviewer 1"), named):
        exit_code, given, printed = asked(capsys, paper, "text", *line)
        assert exit_code == 2 and not given and ROW not in printed
    may = quotable(load_project(paper)[0])
    assert os.path.realpath(letter) not in may
    assert os.path.realpath(paper / "manuscript" / "main.md") in may


@pytest.mark.parametrize("target", ["manuscript/table.csv", "letters/letter.md"])
def test_a_file_that_is_no_text_is_none_by_a_link(paper: Path, capsys, target: str) -> None:
    (paper / target).parent.mkdir(exist_ok=True)
    (paper / target).write_text(ROW, encoding="utf-8")
    _link(paper / "manuscript" / "linked.md", paper / target)
    said, printed = asked(capsys, paper, "text")[1:]
    assert said["left_out"] == ["manuscript/linked.md"] and ROW not in printed


def test_a_manuscript_s_folder_that_links_out_of_the_paper_gives_nothing(
    paper: Path, capsys
) -> None:
    outside = paper.parent / "theirs"
    shutil.move(paper / "manuscript", outside)
    (outside / "main.md").write_text(f"# Methods\n\n{ROW}\n", encoding="utf-8")
    _folder_link(paper / "manuscript", outside)
    _exit, said, printed = asked(capsys, paper, "text")
    assert said.get("files", []) == [] and ROW not in printed
    assert ROW not in asked(capsys, paper, "text", "--section", "Methods")[2]


def test_a_paper_named_through_a_link_gives_what_it_gives_by_its_own_name(
    paper: Path, capsys
) -> None:
    """As `/tmp` on a Mac, a link to `/private/tmp` (round 1 of #1315)."""
    other = paper.parent / "also"
    _folder_link(other, paper)
    paths = {name: str(other / name) for name in ("analysis", "manuscript")}
    _settings(paper, f"paths: {json.dumps(paths)}")
    assert "analysis/model.R" in asked(capsys, paper, "code")[1]["scripts"]
    assert asked(capsys, paper, "code", "--file", "analysis/model.R")[0] == 0
    (one,) = asked(capsys, paper, "text")[1]["files"]
    assert one["file"] == "manuscript/main.md"


def test_a_key_in_the_text_is_taken_out(paper: Path, capsys) -> None:
    (paper / "manuscript" / "main.md").write_text(
        f'# Methods\n\nWith password = "{PASSWORD}".\n', encoding="utf-8")  # fmt: skip
    for line in ((), ("--section", "Methods"), ("--file", "manuscript/main.md")):
        assert PASSWORD not in asked(capsys, paper, "text", *line)[2]


# ------------------------------------------------------ the results and the references


def test_the_results_and_the_works_are_those_the_paper_can_use(tmp_path: Path, capsys) -> None:
    from manuscript_guard.contracts import load_project
    from manuscript_guard.usable import usable

    root = tmp_path / "example"
    shutil.copytree(EXAMPLE, root, ignore=shutil.ignore_patterns("build", ".cache"))
    held = usable(load_project(root)[0])
    exit_code, said, _ = asked(capsys, root, "results")
    assert exit_code == 0 and said["results"] == held["results"] and said["results"]
    assert said["left_out"] == []
    exit_code, said, _ = asked(capsys, root, "references")
    assert exit_code == 0 and said == {"references": held["works"]} and said["references"]


def test_a_results_file_that_is_refused_is_named_with_why(paper: Path, capsys) -> None:
    (paper / "results").mkdir(exist_ok=True)
    (paper / "results" / "bad.json").write_text('{"schema": "results/v9"}', encoding="utf-8")
    exit_code, said, _ = asked(capsys, paper, "results")
    assert exit_code == 0
    assert [one["file"] for one in said["left_out"]] == ["results/bad.json"]
    assert all(one["why"] for one in said["left_out"])
    assert main(["read", "results", str(paper)]) == 0
    assert "left out: results/bad.json, " in capsys.readouterr().out


@pytest.mark.parametrize("drawn", [
    "![a](data:image/png;base64, aGlkZGVu)",
    f'<img src="data:image/png;base64,\n{"aGlkZGVu" * 9}\n{"aGlkZGVu" * 9}\naGlkZGVu==">',
    "<svg width='1'>\n<text>aGlkZGVu</text>\n</svg>", "<svg><text>aGlkZGVu</text>",
])  # fmt: skip
def test_a_picture_written_into_a_note_is_left_out_however_it_is_written(
    paper: Path, capsys, drawn: str
) -> None:
    cell = {"cell_type": "markdown", "source": f"Before.\n\n{drawn}\n"}
    after = {"cell_type": "markdown", "source": "After."}
    (paper / "analysis" / "note.ipynb").write_text(json.dumps({"cells": [cell, after]}),
                                                   encoding="utf-8")  # fmt: skip
    text = asked(capsys, paper, "code", "--file", "analysis/note.ipynb")[1]["text"]
    assert "aGlkZGVu" not in text and "Before." in text and "After." in text


@pytest.mark.parametrize("space", ["", " "])
def test_the_words_after_a_picture_s_address_are_kept(paper: Path, capsys, space: str) -> None:
    note = f"See data:image/png;base64,{space}aGlkZGVu and the model (fitted twice)."
    cell = {"cell_type": "markdown", "source": note}
    (paper / "analysis" / "note.ipynb").write_text(json.dumps({"cells": [cell]}), encoding="utf-8")
    text = asked(capsys, paper, "code", "--file", "analysis/note.ipynb")[1]["text"]
    assert text.endswith("See [left out] and the model (fitted twice).")


def test_an_option_that_is_not_that_kind_s_is_refused(paper: Path, capsys) -> None:
    for line in (("results", "--file", "x"), ("references", "--section", "x"),
                 ("code", "--section", "x")):  # fmt: skip
        exit_code, given, said = asked(capsys, paper, *line)
        assert exit_code == 2 and not given and "takes no" in said, line


def test_reading_writes_nothing(paper: Path, capsys) -> None:
    def held() -> dict[str, bytes]:
        return {os.path.join(here, name): Path(here, name).read_bytes()
                for here, _, names in os.walk(paper) for name in names}  # fmt: skip

    before = held()
    for line in (("text",), ("text", "--section", "Methods"), ("results",), ("references",),
                 ("code",), ("code", "--file", "analysis/model.R")):  # fmt: skip
        assert asked(capsys, paper, *line)[0] == 0, line
        assert main(["read", line[0], str(paper), *line[1:]]) == 0  # and as words
        capsys.readouterr()
    assert held() == before
