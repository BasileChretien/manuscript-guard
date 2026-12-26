"""Where on its line the words of a finding stand (`columns`), as `check --json` gives them and
`lsp` underlines them: what a gate gives as an offset, a binding or a quote becomes the first
column and the last, and nothing is guessed."""

from __future__ import annotations

import json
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
