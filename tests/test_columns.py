"""Where on its line the words of a finding stand (`columns`), as `check --json` gives them and
`lsp` underlines them: what a gate gives as an offset, a binding or a quote becomes the first
column and the last, and nothing is guessed."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from manuscript_guard.columns import LARGEST, Lines, as_json, columns, on_disk
from manuscript_guard.findings import Finding, Report


def _finding(line: int | None = 1, **given) -> Finding:
    return Finding(gate="G2", code="unclassified-number", message="said", path=Path("main.md"),
                   line=line, **given)  # fmt: skip


def _covered(text: str, finding: Finding) -> str | None:
    first, last = columns(finding, Lines(text))
    if last is None:
        return None
    return text.split("\n")[finding.line - 1][first - 1 : last]


TEXT = "One.\nThe ratio was {{results.ror.point}}, in 47 of them.\nThe end"


@pytest.mark.parametrize(
    ("given", "words"),
    [
        ({"line": 2, "span": (TEXT.index("47"), TEXT.index("47") + 2)}, "47"),
        ({"line": 2, "at": TEXT.index("{{")}, "{{results.ror.point}}"),
        ({"line": 2, "span": (TEXT.index("{{"),) * 2}, "{{results.ror.point}}"),
        ({"line": 2, "context": "in 47 of"}, "in 47 of"),
        ({"line": 3, "span": (TEXT.index("end"), len(TEXT))}, "end"),
        ({"line": 1, "span": (0, 1)}, "O"),
    ],
    ids=["a span", "a binding at its offset", "a binding by its start", "a quote", "the last line",
         "one character"],
)  # fmt: skip
def test_the_columns_cover_the_words_a_finding_is_about(given: dict, words: str) -> None:
    assert _covered(TEXT, _finding(**given)) == words


@pytest.mark.parametrize(
    "given",
    [
        # An offset in another text, a figure's, falls on no word of this one's line.
        {"line": 2, "at": TEXT.index("ratio")},
        {"line": 1, "span": (TEXT.index("47"), TEXT.index("47") + 2)},
        {"line": 2, "span": (TEXT.index("ratio"),) * 2},
        # Quoted twice on its line, or not there: which one is not known.
        {"line": 2, "context": "e"},
        {"line": 2, "context": "The end"},
        # A quote is a window of characters around the place where the finding has an offset.
        {"line": 2, "at": TEXT.index("ratio"), "context": "The ratio was"},
        {"line": 9, "context": "One."},
        {"line": None, "context": "One."},
        {"line": 0, "context": "One."},
        {"line": 2},
    ],
)
def test_a_place_that_is_not_known_is_not_guessed(given: dict) -> None:
    assert columns(_finding(**given), Lines(TEXT)) == (None, None)
    assert columns(_finding(**given, col=4), Lines(TEXT)) == (4, None)


MARKED = "We saw 4190 of {{results.n}}.\nAnd 12 more."


@pytest.mark.parametrize(
    ("given", "place"),
    [
        ({"span": (MARKED.index("4190"), MARKED.index("4190") + 4)}, (8, 11)),
        ({"at": MARKED.index("{{")}, (16, 28)),
        ({"context": "4190 of"}, (8, 14)),
        ({"col": 8}, (8, None)),
        ({"span": (0, 2)}, (1, 2)),
        ({"line": 2, "span": (MARKED.index("12"), MARKED.index("12") + 2)}, (5, 6)),
        ({}, (None, None)),
    ],
    ids=["a span", "a binding", "a quote", "the gate's own column", "the first word",
         "the second line", "no place"],
)  # fmt: skip
def test_a_byte_order_mark_is_no_character_of_the_first_line(given: dict, place: tuple) -> None:
    """A gate reads the mark as one, and whoever shows the text shows none: "4190" was "190 "."""
    assert columns(_finding(**given), Lines(MARKED)) == place
    counted = {name: tuple(at + 1 for at in value) if name == "span"
               else value + 1 if name in ("at", "col") else value
               for name, value in given.items()}  # fmt: skip
    assert columns(_finding(**counted), Lines("\ufeff" + MARKED)) == place


def test_words_that_begin_at_the_mark_begin_at_the_first_character() -> None:
    for end, last in ((3, 2), (1, 1)):
        assert columns(_finding(span=(0, end)), Lines("\ufeff" + MARKED)) == (1, last)


def test_check_gives_a_file_saved_with_a_mark_the_columns_and_keys_it_has_without(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from manuscript_guard.cli import main

    text = project / "manuscript" / "supplementary" / "S9.md"
    written = "We saw 4190 of them, and {{results.no_such_key}}.\n\nAnd 12 more.\n"
    said = []
    for encoding in ("utf-8", "utf-8-sig"):
        text.write_text(written, encoding=encoding, newline="\n")
        capsys.readouterr()
        main(["check", str(project), "--json"])
        said.append({(one["code"], one["line"], one["col"], one["last_col"], one["key"])
                     for one in json.loads(capsys.readouterr().out)["findings"]
                     if one["path"] and Path(one["path"]).name == text.name})  # fmt: skip
    plain, marked = said
    assert marked == plain
    assert {(1, 8, 11), (1, 26, 48), (3, 5, 6)} <= {place[1:4] for place in marked}


def test_a_file_that_cannot_be_read_leaves_the_gate_s_own_column() -> None:
    assert columns(_finding(col=7, span=(6, 8)), None) == (7, None)


def test_words_that_go_on_to_the_next_line_end_with_their_first() -> None:
    text = "He was used \nin order to win."
    finding = _finding(span=(text.index("used"), text.index(" to win")))
    assert _covered(text, finding) == "used"


def test_a_line_ends_at_a_line_feed_and_nowhere_else() -> None:
    """A form feed or a next-line character is one character of its line, as the readers count
    it: `str.splitlines` would start another line there."""
    text = "a\x0cb\x85c 47 d\nlast"
    assert _covered(text, _finding(span=(text.index("47"), text.index("47") + 2))) == "47"


def test_the_report_gives_each_finding_its_place_and_its_route(tmp_path: Path) -> None:
    paper = tmp_path / "main.md"
    paper.write_bytes(b"# Results\r\n\r\nWe saw 47 of them.\r\n")
    text = "# Results\n\nWe saw 47 of them.\n"
    at = text.index("47")
    finding = Finding(gate="G2", code="unclassified-number", message="said", path=paper, line=3,
                      col=8, span=(at, at + 2))  # fmt: skip
    gone = Finding(gate="G2", code="unclassified-number", message="said",
                   path=tmp_path / "gone.md", line=3, col=8, span=(at, at + 2))  # fmt: skip
    said = json.loads(Report((finding, gone)).to_json())["findings"]
    assert {(Path(one["path"]).name, one["col"], one["last_col"]) for one in said} == {
        ("main.md", 8, 9), ("gone.md", 8, None)}  # fmt: skip
    assert all(one["route"]["skill"] and "span" not in one for one in said)


def test_a_file_too_large_to_be_a_text_is_not_read_for_a_column(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = tmp_path / "reports.csv"
    data.write_text("a,b\n", encoding="utf-8")
    assert on_disk(data) == "a,b\n"
    monkeypatch.setattr("manuscript_guard.columns.LARGEST", 3)
    assert LARGEST > 1_000_000 and on_disk(data) is None
    assert on_disk(tmp_path) is None and on_disk(tmp_path / "gone") is None


def test_the_forms_a_question_gathers_have_each_its_place(tmp_path: Path) -> None:
    from manuscript_guard.gates.language import Asked

    text = "The ROR and the PRR rose.\n"
    path = tmp_path / "main.md"
    path.write_text(text, encoding="utf-8")
    each = tuple(
        (form, Finding(gate="G14", code="abbreviation-undefined", message=f"{form} said",
                       path=path, line=1, span=(text.index(form), text.index(form) + 3)))
        for form in ("ROR", "PRR"))  # fmt: skip
    asked = Asked(gate="G14", code="abbreviation-undefined", message="two", path=path, line=1,
                  span=each[0][1].span, forms=each)  # fmt: skip
    (said,) = as_json([asked], on_disk)
    assert (said["col"], said["last_col"]) == (5, 7)
    assert [(form["col"], form["last_col"]) for form in said["forms"]] == [(5, 7), (17, 19)]


# ------------------------------------------------------------ the place each gate gives

#: A fault or more of each gate that says where its words stand, in Markdown and in LaTeX.
#: The letters at `LETTERS` are of another alphabet, one of them outside the Basic Multilingual
#: Plane: a column counted in anything but characters is another.
LETTERS = "\N{HIRAGANA LETTER A}\N{MATHEMATICAL ITALIC SMALL P}"
SEEDED = """

# Faults

As in [@nobody2020; see @somebody2021] and by @doi:10.1000/none.such,
tumour and tumor, randomised and randomized.

LETTERS We saw 4.37 of them, and {{results.no_such_key}}
LETTERS and {{results.}} in 2020-05-04.

The odds ratio was {{results.ror.point}}
(90% CI {{results.ror.ci_low}} to {{results.ror.ci_high}}).

The ratio was {{results.ror.point}}
(95% CI {{results.ror.ci_high}} to {{results.ror.ci_low}}),
with P=0.01 and p = 0.03, 5mg and 12 %.

See Table 9 and {{ref.table.no_such_table}}
and Tables 2-3, in the dataframe df_main.

It is important to note that this delves into a rich tapestry.
Studies have shown that XYZ is common.
""".replace("LETTERS", LETTERS)
SEEDED_LATEX = r"""

\section{Faults}

As in \citep{nobody2020} and by
\citet[see][p.~4]{somebody2021, fictionalHepaticCohort2021},
tumour and tumor, randomised and randomized.

LETTERS We saw 4.37 of them, and \mg{results.no_such_key} in 2020-05-04.

The odds ratio was \mg{results.ror.point}
(90\% CI \mg{results.ror.ci_low} to \mg{results.ror.ci_high}).

The ratio was \mg{results.ror.point}
(95\% CI \mg{results.ror.ci_high} to \mg{results.ror.ci_low}),
with p<0.05, $P=0.01$ and p = 0.03, 5mg and 12 \%.

See Table~9 and Tables 2--3, in the dataframe df\_main.

It is \emph{important} to note that this delves into a rich tapestry.
Studies have shown that XYZ is common.

""".replace("LETTERS", LETTERS)
WORDS = {
    ("unclassified-number", "4.37"), ("unclassified-number", "2020-05-04"),
    ("unclassified-number", "P=0.01"), ("unclassified-number", "0.03"),
    ("unclassified-number", "5mg"), ("ai-phrasing", "delves into"),
    ("ai-phrasing", "rich tapestry"), ("vague-attribution", "Studies have shown"),
    ("notation-sign-spacing", "p = 0.03"), ("notation-unit", "5mg"),
    ("spelling-variant", "tumor"), ("spelling-mixed", "randomized"),
}  # fmt: skip
MARKDOWN_WORDS = WORDS | {
    ("unresolved-binding", "{{results.no_such_key}}"), ("malformed-placeholder", "{{results.}}"),
    ("interval-level-differs", "{{results.ror.ci_low}}"),
    ("interval-reversed", "{{results.ror.ci_high}}"),
    ("unresolved-binding", "{{ref.table.no_such_table}}"), ("pointer-to-nothing", "Table 9"),
    ("pointer-to-nothing", "Tables 2-3"), ("citation-unresolved", "@nobody2020"),
    ("citation-unresolved", "@somebody2021"), ("code-name-in-prose", "df_main"),
    ("identifier-key-not-looked-up", "@doi:10.1000/none.such"), ("notation-percent", "12 %"),
    ("ai-phrasing", "It is important to note"),
}  # fmt: skip
LATEX_WORDS = WORDS | {
    ("unresolved-binding", r"\mg{results.no_such_key}"),
    ("interval-level-differs", r"\mg{results.ror.ci_low}"),
    ("interval-reversed", r"\mg{results.ror.ci_high}"), ("citation-unresolved", "nobody2020"),
    ("citation-unresolved", "somebody2021"), ("code-name-in-prose", r"df\_main"),
    ("notation-percent", r"12 \%"), ("ai-phrasing", r"It is \emph{important} to note"),
    ("unclassified-number", "2--3"),
}  # fmt: skip


@pytest.mark.parametrize("latex", [False, True], ids=["markdown", "latex"])
def test_each_gate_gives_the_place_of_the_words_its_finding_is_about(
    project: Path, capsys: pytest.CaptureFixture[str], latex: bool
) -> None:
    from manuscript_guard.cli import main

    text = project / "manuscript" / "main.md"
    if latex:
        shutil.rmtree(project / "manuscript")
        shutil.copytree(Path(__file__).parent / "data" / "latex" / "manuscript",
                        project / "manuscript")  # fmt: skip
        text = project / "manuscript" / "main.tex"
    was = text.read_text(encoding="utf-8")
    end = was.index(r"\end{document}") if latex else len(was)
    seeded = SEEDED_LATEX if latex else SEEDED
    text.write_text(was[:end] + seeded + was[end:], encoding="utf-8", newline="\n")
    lines = text.read_text(encoding="utf-8").split("\n")
    first = was[:end].count("\n") + 1
    capsys.readouterr()
    main(["check", str(project), "--json", "--stage", "submission"])
    covered = {
        (one["code"], lines[one["line"] - 1][one["col"] - 1 : one["last_col"]])
        for one in json.loads(capsys.readouterr().out)["findings"]
        if one["path"] and Path(one["path"]).name == text.name and one["last_col"]
        and one["line"] > first
    }  # fmt: skip
    assert covered >= (LATEX_WORDS if latex else MARKDOWN_WORDS)
    # And no finding of the seeded lines covers other words than its own.
    allowed = {code for code, _words in LATEX_WORDS | MARKDOWN_WORDS} | {"abbreviation-undefined"}
    more = {one for one in covered - (LATEX_WORDS if latex else MARKDOWN_WORDS)
            if one[0] in allowed}  # fmt: skip
    assert {words for _code, words in more} <= {"12", "9", "4", "p<0.05"}, more
