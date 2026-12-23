"""The figures lane of stage E3: what G2 says of pointers to tables and figures, and what G3
says of figure files, of their reviews and of their text, keeps its pattern and its values
(`said`), and prints what it printed before."""

from __future__ import annotations

from pathlib import Path

from manuscript_guard.crossref import FIGURE, TABLE
from manuscript_guard.gates import figure_files, figure_review, figures, pointers
from manuscript_guard.gates.pointers_latex import _to_nothing
from manuscript_guard.said import made_of

MINUS = chr(0x2212)


def _word(text: str) -> dict:
    """A sentence with no values inside another, as `--json` gives it."""
    return {"pattern": text, "values": {}}


def test_g2_s_pointers_give_their_pattern() -> None:
    """A pointer past what its document numbers, a display cited out of order and pointers not
    checked: the pointer, the numbers and the binding are values, the word of each kind a
    sentence of its own, and where the words change with the count or the kind, each has its
    pattern."""
    assert made_of(pointers._how_many(TABLE, 1, 0)) == {"pattern": "{count} table",
                                                       "values": {"count": 1}}  # fmt: skip
    key = (True, FIGURE)
    past = pointers.Pointer(FIGURE, True, 4, Path("m.tex"), 9, "Figure S4", True)
    [nothing] = _to_nothing([past], {key: 2}, {key: 1}, {key: 1}, set()).findings
    assert nothing.message == ("'Figure S4' points at figure S4, and the supplement numbers 1 "
                               "figure and 1 sent as files")  # fmt: skip
    assert made_of(nothing.message)["values"] == {
        "shown": "'Figure S4'", "word": _word("figure"), "number": "S4",
        "where": _word("the supplement"),
        "displays": {"pattern": "{placed} and {files} sent as files",
                     "values": {"placed": {"pattern": "{count} figure", "values": {"count": 1}},
                                "files": 1}}}  # fmt: skip
    cited = [pointers.Pointer(TABLE, False, n, Path("m.md"), n, f"Table {n}", True) for n in (2, 1)]
    total = {(s, k): 0 for s in (False, True) for k in (TABLE, FIGURE)}
    [late] = pointers._in_order(cited, {**total, (False, TABLE): 2}, set(), Path("m")).findings
    assert late.message == "Table 2 is first cited before table 1"
    assert late.message.pattern == "Table {number} is first cited before table {expected}"
    assert made_of(late.hint)["values"] == {"words": _word("tables")}
    [unchecked] = pointers._unchecked(cited, total, set(), Path("m")).findings
    assert unchecked.message == (
        "2 pointer(s) to the main text's tables were not checked: the main text places none by "
        "{{table.<key>}} and declares none sent as files, so its tables cannot be counted")
    assert made_of(unchecked.message)["values"]["why"] == {
        "pattern": "{where} places none by {{{{{kind}.<key>}}}} and declares none sent as files",
        "values": {"where": _word("the main text"), "kind": "table"}}


def test_g3_s_figure_files_give_their_pattern() -> None:
    """Where a figure prints, the formats it is saved in, and its smallest text and thinnest
    line: the widths, sizes, formats and counts are values, and where the words change with
    the kind or the count, each has its pattern."""
    narrowest = figure_files._printed_at(84.0, False)
    assert narrowest == "at 84 mm wide, the narrowest the journal prints at"
    assert made_of(narrowest) == {
        "pattern": "at {width} mm wide, the narrowest the journal prints at",
        "values": {"width": "84"}}  # fmt: skip
    where = figure_files._printed_at(170.5, True)
    [small, thin] = figure_files._too_small(
        Path("f.svg"), [("p = 0.03", 4.0), ("n", 5.0)], [0.1], 1.0, where,
        {"min_text_pt": 6, "min_line_pt": 0.25})  # fmt: skip
    assert small.message == ("f.svg: its smallest text 'p = 0.03' prints at 4.00 pt at 170.5 mm "
                             "wide, and the journal's least is 6 pt; 2 texts are below it")
    assert made_of(small.message) == {
        "pattern": "{said}; {count} texts are below it",
        "values": {"said": {
            "pattern": "{file}: {mark} prints at {printed} pt {where}, and the journal's least "
                       "is {limit} pt",
            "values": {"file": "f.svg",
                       "mark": {"pattern": "its smallest text '{text}'",
                                "values": {"text": "p = 0.03"}},
                       "printed": "4.00",
                       "where": {"pattern": "at {width} mm wide", "values": {"width": "170.5"}},
                       "limit": "6"}}, "count": 2}}  # fmt: skip
    assert small.hint.endswith(", or give its print width in f.guard.yaml (print_width_mm)")
    assert made_of(small.hint)["values"] == {"stem": "f"}
    assert thin.message == ("f.svg: its thinnest line prints at 0.10 pt at 170.5 mm wide, and "
                            "the journal's least is 0.25 pt")  # fmt: skip
    assert made_of(thin.message)["values"]["mark"] == _word("its thinnest line")
    [format_] = figure_files._format("forest", [Path("forest.png"), Path("forest.svg")],
                                     {"formats": ["TIFF", ".eps"]}, Path("j/x.yaml"))  # fmt: skip
    assert format_.message == "figure 'forest' is in png, svg, and the journal takes tiff, eps"
    assert made_of(format_.message)["values"] == {"name": "'forest'", "formats": ["png", "svg"],
                                                  "written": ["tiff", "eps"]}  # fmt: skip


def test_g3_s_reviews_and_figure_text_give_their_pattern(tmp_path) -> None:
    """A reviewer's finding a reply answers with a quote the manuscript does not read, and a
    number a figure draws with a minus sign: the reviewer's words, the reply's file, the quote
    and the character are values, and each part of a hint joined with a semicolon its own
    sentence."""
    review = tmp_path / "forest.review.yaml"
    finding = {"severity": "warn", "message": "the axis has no unit"}
    said = figure_review._review_finding("forest.svg", review, finding, {"quote": "in mmHg"},
                                         lambda: (None, {}))  # fmt: skip
    assert said.message == ("forest.svg: the axis has no unit; the answer in forest.reply.yaml "
                            "quotes 'in mmHg', which the manuscript does not read")
    assert made_of(said.message)["values"] == {
        "said": {"pattern": "{name}: {message}",
                 "values": {"name": "forest.svg", "message": "the axis has no unit"}},
        "reply": "forest.reply.yaml", "words": "'in mmHg'"}  # fmt: skip
    hint = figures._unbound_hint(f"{MINUS}0.5", "forest")
    assert hint == ("draw the annotation from results rather than typing it and re-render; if "
                    "it is an axis tick or scale label, declare it in forest.guard.yaml as "
                    "`value: \"-0.5\"` with a reason; the figure's text has U+2212 MINUS SIGN "
                    "where the declaration has the hyphen")
    assert made_of(hint)["pattern"] == "{first}; {rest}"
    assert made_of(hint)["values"]["rest"] == {
        "pattern": "the figure's text has U+{code} {name} where the declaration has the hyphen",
        "values": {"code": "2212", "name": "MINUS SIGN"}}  # fmt: skip
    plain = figures._unbound_hint("0.5", "forest")
    assert made_of(plain)["values"] == {"stem": "forest", "signed": "0.5"}
