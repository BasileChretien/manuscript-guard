"""What the text of a paper can use, as a front end lists it (`usable.py`), and where `lsp`
offers it as the author types (`editor/offers.py`)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from manuscript_guard.contracts import load_project
from manuscript_guard.usable import by_author_and_year, plain, usable
from manuscript_guard.zotero.citations import find_citations

REPO = Path(__file__).resolve().parents[1]


def _by_name(listed: list[dict]) -> dict[str, dict]:
    assert len({one["name"] for one in listed}) == len(listed)
    return {one["name"]: one for one in listed}


@pytest.fixture(scope="module")
def example() -> dict[str, dict[str, dict]]:
    project, _ = load_project(REPO / "example")
    return {name: _by_name(listed) for name, listed in usable(project).items()}


def test_a_result_is_listed_with_what_it_prints_what_it_is_and_the_file_that_gave_it(
    example,
) -> None:
    results = REPO / "example" / "results" / "01_disproportionality.json"
    held = json.loads(results.read_text(encoding="utf-8"))["values"]
    listed = example["results"]
    low = listed["results.ror.ci_low"]
    assert low == {
        "name": "results.ror.ci_low", "kind": "value", "written": "{{results.ror.ci_low}}",
        "shown": held["ror.ci_low"]["display"], "file": "results/01_disproportionality.json",
        "script": "analysis/01_disproportionality.py", "title": None, "unit": None, "role": None,
        "bounds": {"of": "results.ror.point", "end": "low", "level": "95%"}, "work": None,
    }  # fmt: skip
    # Every value of the results file, and beside them the facts of the models it fitted.
    more = {name for name in listed if name.startswith("results.")} - {
        f"results.{key}" for key in held
    }
    assert {f"results.{key}" for key in held} <= set(listed)
    assert more and all(name.startswith("results.model.") for name in more)
    assert listed["results.param.alpha"]["role"] == "parameter"
    ledger = listed["lit.background.reported_incidence"]
    assert (ledger["file"], ledger["script"]) == ("literature/ledger.yaml", None)
    assert (ledger["work"], ledger["unit"]) == (
        "fictionalHepaticCohort2021", "per 100 000 person-years")  # fmt: skip


def test_a_table_a_figure_and_a_step_are_listed_with_their_numbers(example) -> None:
    listed = example["results"]
    table = listed["table.two_by_two"]
    assert (table["kind"], table["shown"]) == ("table", "Table 2")
    assert table["title"] == "Contingency table underlying the reporting odds ratio."
    pointer, number = listed["ref.table.two_by_two"], listed["num.table.two_by_two"]
    assert (pointer["kind"], pointer["shown"], number["kind"], number["shown"]) == (
        "pointer", "Table 2", "number", "2")  # fmt: skip
    assert pointer["title"] == table["title"]
    figure = listed["figure.forest"]
    assert (figure["shown"], figure["file"]) == ("Figure 1", "figures/forest.png")
    step = listed["method.ror"]
    assert (step["kind"], step["shown"], step["script"]) == (
        "step", "", "analysis/01_disproportionality.py")  # fmt: skip


def test_each_result_as_it_is_written_is_a_binding_the_check_resolves(
    example, project: Path
) -> None:
    """All of the list put in the text, and no finding that a binding names nothing."""
    from manuscript_guard.contracts import load_namespace
    from manuscript_guard.gates.numbers import check_numbers

    # A table or a figure placed a second time has no one number for a pointer to print.
    placed = ("table", "figure")
    rows = [one["written"] for one in example["results"].values() if one["kind"] not in placed]
    main = project / "manuscript" / "main.md"
    main.write_text(main.read_text(encoding="utf-8") + "\n\n" + "\n\n".join(rows) + "\n",
                    encoding="utf-8")  # fmt: skip
    read, _ = load_project(project)
    namespace, results, literature, _ = load_namespace(read)
    found = check_numbers(read, namespace, results, literature)
    codes = {one.code for one in found.findings}
    assert not codes & {"unresolved-binding", "malformed-placeholder", "ref-number-unknown"}


def test_a_work_is_listed_by_its_authors_and_year_and_written_as_a_citation(example) -> None:
    listed = example["works"]
    assert listed["fictionalClassSignal2019"] == {
        "name": "fictionalClassSignal2019", "kind": "work",
        "written": "[@fictionalClassSignal2019]", "shown": "Fictional and Fictional, 2019",
        "file": "literature/references.bib",
        "title": "A disproportionality signal for a fictional drug class",
    }  # fmt: skip
    assert listed["doi:10.3389/fphar.2024.1488725"]["shown"] == "Fusaroli et al., 2024"
    assert "READUS-PV" in listed["doi:10.3389/fphar.2024.1488725"]["title"]
    for name, one in listed.items():
        (cited,) = find_citations(one["written"], Path("main.md"))
        assert cited.citekey == name


def test_a_latex_file_is_given_the_same_list_as_latex_writes_it() -> None:
    project, _ = load_project(REPO / "example")
    listed = {name: _by_name(rows) for name, rows in usable(project, latex=True).items()}
    assert listed["results"]["results.ror.point"]["written"] == r"\mg{results.ror.point}"
    # `\ref` numbers a table there: `\mg` prints no pointer.
    assert not [name for name in listed["results"] if name.startswith(("ref.", "num."))]
    assert listed["results"]["table.two_by_two"]["shown"] is None
    assert listed["works"]["fictionalClassSignal2019"]["written"] == (
        r"\cite{fictionalClassSignal2019}")  # fmt: skip


@pytest.mark.parametrize(("fields", "shown"), [
    ({"author": "Evans, Stephen", "year": "2001"}, "Evans, 2001"),
    ({"author": "Evans, S and Waller, P", "year": "2001"}, "Evans and Waller, 2001"),
    ({"author": "Evans, S and Waller, P and Davis, S", "year": "2001"}, "Evans et al., 2001"),
    ({"author": "Evans, S and others", "date": "2001-05"}, "Evans et al., 2001"),
    ({"author": "{World Health Organization}"}, "World Health Organization"),
    ({"author": r'M{\"u}ller, J and G{\o}tzsche, P', "year": "1999"},
     "M\N{LATIN SMALL LETTER U WITH DIAERESIS}ller and "
     "G\N{LATIN SMALL LETTER O WITH STROKE}tzsche, 1999"),
    ({"author": r"Sal{\'\i}tez, A", "year": "2003"},
     "Sal\N{LATIN SMALL LETTER I WITH ACUTE}tez, 2003"),
    ({"editor": "Mann, Ronald", "title": "A book", "year": "2014"}, "Mann, 2014"),
    ({"title": r"The {DNA} \& its use", "year": "1999"}, "The DNA & its use, 1999"),
    ({}, ""),
])  # fmt: skip
def test_a_work_is_shown_as_a_person_names_it(fields: dict, shown: str) -> None:
    assert by_author_and_year(fields) == shown


def test_a_title_is_read_without_its_marks() -> None:
    assert plain(r"{Hepatic} injury, 2010--2019: caf{\'e}~au lait") == (
        "Hepatic injury, 2010\N{EN DASH}2019: caf\N{LATIN SMALL LETTER E WITH ACUTE} au lait")


@pytest.mark.parametrize("latex", [False, True])
def test_a_figure_no_binding_can_name_is_not_listed(tmp_path: Path, latex: bool) -> None:
    """`check` says of `{{figure.forest-plot}}` that it "is not a valid binding and will be
    printed literally" (round 1 of #1292)."""
    (tmp_path / "paper.yaml").write_text("title: A paper\n", encoding="utf-8")
    (tmp_path / "figures").mkdir()
    for name in ("forest-plot", "Figure1", "2_by_2", "two words", "good_one", "panel.a"):
        (tmp_path / "figures" / f"{name}.png").write_bytes(b"")
    listed = usable(load_project(tmp_path)[0], latex=latex)["results"]
    assert [one["name"] for one in listed] == ["figure.good_one", "figure.panel.a"]


def test_the_statement_on_ai_is_listed_once_the_authors_have_declared_it(tmp_path: Path) -> None:
    (tmp_path / "paper.yaml").write_text("title: A paper\n", encoding="utf-8")
    project, _ = load_project(tmp_path)
    assert usable(project) == {"results": [], "works": []}
    (tmp_path / "authors.yaml").write_text(
        "ai_use: {declared_by: Ada Example, declared_on: 2026-11-30, uses: []}\n",
        encoding="utf-8")  # fmt: skip
    (statement,) = usable(load_project(tmp_path)[0])["results"]
    assert (statement["written"], statement["file"]) == ("{{statement.ai_use}}", "authors.yaml")
    assert "no generative artificial intelligence" in statement["shown"]


# --------------------------------------------------------------------------- the places

HERE = "|"


@pytest.mark.parametrize(("line", "wanted", "replaced", "latex"), [
    ("The odds were {{|", "results", "", False),
    ("The odds were {{res|", "results", "res", False),
    ("The odds were {{ror po|}} of", "results", "ror po}}", False),
    ("The odds were {{results.r|or.point}} of", "results", "results.ror.point}}", False),
    ("The odds were {{|}}", "results", "}}", False),
    ("The odds were {{|results are", "results", "", False),
    ("As shown [@|]", "works", "", False),
    ("As shown [@eva|]", "works", "eva", False),
    ("As shown [see @a2001; @ev|ans2001]", "works", "evans2001", False),
    ("@|", "works", "", False),
    ("As @evans2001 [-@w|", "works", "w", False),
    # A mark after the key is the sentence's, unless a letter or a digit follows it.
    ("As @ev|. Then", "works", "ev", False),
    ("As @ev|ans2001: then", "works", "evans2001", False),
    ("Is it @ev|? No", "works", "ev", False),
    ("As @ev|...", "works", "ev", False),
    ("As @doi:10|.1016/j.x-2. Then", "works", "doi:10.1016/j.x-2", False),
    ("At @https:|//example.org/a_1/.", "works", "https://example.org/a_1", False),
    # A brace the editor closed by itself goes with the one it closes.
    ("As shown [@{|}]", "works", "{}", False),
    ("As shown [@{doi:|10.1016/S0(20)3}; @b]", "works", "{doi:10.1016/S0(20)3}", False),
    ("As shown [@{a{|b}c}].", "works", "{a{b}c}", False),
    ("As shown [@{ev|; @b] and {{results.a}}", "works", "{ev", False),
    ("One brace {|", None, "", False),
    ("Done {{results.a}} |", None, "", False),
    ("Write to name@|", None, "", False),
    ("In code `@|", None, "", False),
    ("Done [@evans2001] |", None, "", False),
    (r"The odds were \mg{|}", "results", "}", True),
    (r"The odds were \mg[n]{results.r|", "results", "results.r", True),
    (r"As shown \citep{|}", "works", "", True),
    (r"As shown \citep[see][p.~4]{a2001, ev|}", "works", "ev", True),
    (r"As shown \textcite{ev|ans2001}", "works", "evans2001", True),
    (r"As shown \citep{ev|ans.2001 , b}", "works", "evans.2001", True),
    (r"As shown \citep{b, O|'Neil(2001)a}", "works", "O'Neil(2001)a", True),
    # Not closed yet, the comma or the brace that comes next is the sentence's.
    (r"As shown \citep{ev|. Then", "works", "ev", True),
    (r"(see \citep{ev|), and then", "works", "ev", True),
    (r"(see \citep{ev|ans2001), and then {\em b}", "works", "evans2001", True),
    (r"\footnote{See \citet{ev|.}", "works", "ev", True),
    (r"\footnote{(see \citet{ev|)---also}", "works", "ev", True),
    # The end of a footnote that an earlier line opens.
    (r"See \citet{ev|ans2001).}", "works", "evans2001", True),
    # The brace of what stands around a value is not the value's.
    (r"\textbf{\mg{r|}}", "results", "r}", True),
    (r"\footnote{The odds were \mg{r|.}", "results", "r", True),
    (r"The odds were \mg{res|ults.}", "results", "results.}", True),
    (r"The odds were \mg{results|.ror}", "results", "results.ror}", True),
    (r"\footnote{We saw \mg{r|} of", "results", "r}", True),
    (r"The \emph{|}", None, "", True),
    (r"The {{|", None, "", True),
])  # fmt: skip
def test_the_list_wanted_where_the_author_types(
    line: str, wanted: str | None, replaced: str, latex: bool
) -> None:
    from manuscript_guard.editor.offers import place

    at = line.index(HERE)
    text = line.replace(HERE, "", 1)
    where = place(text, at, latex=latex)
    if wanted is None:
        assert where is None
        return
    assert where is not None and where.wanted == wanted
    assert text[where.start : where.end] == replaced


def test_a_choice_leaves_a_whole_binding_and_a_whole_citation() -> None:
    from manuscript_guard.editor.offers import offers, place

    row = {"title": None, "file": "a", "script": None, "shown": "3.84"}
    listed = {"results": [{**row, "name": "results.ror.point"}],
              "works": [{**row, "name": name} for name in ("evans2001", "doi:10.1016/S0(20)3")],
              }  # fmt: skip

    def chosen(line: str, *, latex: bool = False, which: int = 0) -> str:
        at = line.index(HERE)
        text = line.replace(HERE, "", 1)
        where = place(text, at, latex=latex)
        assert where is not None
        return text[: where.start] + offers(listed, where, latex=latex)[which].text + text[
            where.end :]  # fmt: skip

    whole = "Odds {{results.ror.point}}."
    assert {chosen(line) for line in ("Odds {{|.", "Odds {{ror|.", "Odds {{|}}.",
                                      "Odds {{re|sults.old}}.")} == {whole}  # fmt: skip
    assert chosen(r"Odds \mg{r|}.", latex=True) == r"Odds \mg{results.ror.point}."
    assert chosen(r"\textbf{\mg{r|}}", latex=True) == r"\textbf{\mg{results.ror.point}}"
    assert chosen("Shown [@|].") == "Shown [@evans2001]."
    assert chosen("Shown [@{|}].") == "Shown [@evans2001]."
    assert [chosen(line) for line in ("As @ev|. Then", "As @ev|: then", "Is it @ev|? No")] == [
        "As @evans2001. Then", "As @evans2001: then", "Is it @evans2001? No"]
    # A key pandoc reads in braces alone is written in them.
    assert chosen("Shown [@|].", which=1) == "Shown [@{doi:10.1016/S0(20)3}]."
    assert chosen(r"Shown \cite{a,|}.", latex=True) == r"Shown \cite{a,evans2001}."


def test_a_column_is_read_as_the_editor_counts_it() -> None:
    from manuscript_guard.editor.offers import characters
    from manuscript_guard.editor.positions import UTF8, UTF16, UTF32, units

    line = "\N{MATHEMATICAL ITALIC SMALL P} \N{LATIN SMALL LETTER E WITH ACUTE} {{"
    for encoding in (UTF8, UTF16, UTF32):
        for column in range(len(line) + 1):
            assert characters(line, units(line[:column], encoding), encoding) == column
    assert characters(line, 999, UTF16) == len(line)
