"""The figures lane of stage E3, its second part: what G3 says of a figure's colours, of its
script's bars and estimates and of its alternative text, and what G4 says of the main
document the journal takes, keeps its pattern and its values (`said`), and prints what it
printed before."""

from __future__ import annotations

from pathlib import Path

from manuscript_guard.colour import Confusion
from manuscript_guard.findings import INFO, WARN
from manuscript_guard.gates import figure_alt, figure_bars, figure_colours, main_document
from manuscript_guard.gates.figure_estimates import check_figure_estimates
from manuscript_guard.said import made_of


def _word(text: str) -> dict:
    """A sentence with no values inside another, as `--json` gives it."""
    return {"pattern": text, "values": {}}


def test_g3_s_colours_give_their_pattern() -> None:
    """Colours one way of seeing makes one, more of them than are named, and the reasons the
    guard file gives: each pair, the count past those named and each reason are values, and
    the pairs and the reasons each a sentence joined with a semicolon."""
    pairs = [Confusion(f"#00000{n}", "#ffffff", "deuteranopia", 40.0 + n, 1.5) for n in range(4)]
    allowed = {frozenset(("#000000",)): "marked by shape", frozenset(("#000001",)): "dashed"}
    found = figure_colours._confused(Path("f.svg"), "deuteranopia", pairs, allowed, INFO, None,
                                     "figures/f.svg")  # fmt: skip
    threshold = format(figure_colours.THRESHOLD, "g")
    assert found.message == (
        "f.svg: colours that are one colour to a reader with deuteranopia (CIEDE2000; "
        f"{threshold} is the least taken to tell two apart): #000000 and #ffffff, 40 apart to "
        "normal vision, 1.5; #000001 and #ffffff, 41 apart to normal vision, 1.5; #000002 and "
        "#ffffff, 42 apart to normal vision, 1.5; and 1 more pairs")
    said = made_of(found.message)
    assert said["pattern"] == "{said}; and {count} more pairs"
    assert said["values"]["count"] == 1
    who = said["values"]["said"]["values"]["who"]
    assert who == {"pattern": "to a reader with {way}",
                   "values": {"way": {"pattern": "deuteranopia", "values": {}}}}  # fmt: skip
    assert said["values"]["said"]["values"]["named"]["values"]["first"] == {
        "pattern": "{first} and {second}, {normal} apart to normal vision, {after}",
        "values": {"first": "#000000", "second": "#ffffff", "normal": "40", "after": "1.5"}}
    assert found.hint == "the figure's guard file gives the reason: dashed; marked by shape"
    assert made_of(found.hint)["values"]["reasons"] == {
        "pattern": "{first}; {rest}", "values": {"first": "dashed", "rest": "marked by shape"}}


def test_g3_s_bars_estimates_and_alt_text_give_their_pattern() -> None:
    """What to do about a bar with no points, an estimate a figure's script makes as it draws
    and a figure with no alternative text: where a sentence was put together from pieces,
    each case has its pattern, and the ways to settle an estimate are joined with "or"."""
    assert figure_bars._hint(True, "p.guard.yaml") == (
        "draw the points over the summary (geom_jitter, geom_beeswarm, sns.stripplot, "
        "ax.scatter), or a box or dot plot in its place; or give the reason in p.guard.yaml "
        f"under {figure_bars.KEY}")
    given = figure_bars._hint(False, "p.guard.yaml")
    assert given.endswith("in its place; a proportion and its interval can stay a bar; or give "
                          f"the reason in p.guard.yaml under {figure_bars.KEY}")  # fmt: skip
    assert made_of(given)["values"] == {"file": "p.guard.yaml", "key": figure_bars.KEY}
    text = 'import seaborn as sns\nsns.regplot(x="a", y="b", data=table)\n'
    [found] = check_figure_estimates(Path("f.py"), text, "python", {}).findings
    assert found.hint == (
        "compute it in the analysis and emit it, so that the text and the figure show one "
        "result; or ci=None or fit_reg=False or give seed; or give the reason in f.guard.yaml "
        "under allow_estimates")
    assert made_of(found.hint)["values"]["ways"] == {
        "pattern": "{first} or {rest}",
        "values": {"first": "ci=None", "rest": {
            "pattern": "{first} or {rest}",
            "values": {"first": "fit_reg=False",
                       "rest": {"pattern": "give {stated}", "values": {"stated": "seed"}}}}}}
    missing = figure_alt._missing("forest", Path("figures/forest.guard.yaml"), WARN, True)
    assert missing.message == ("figure 'forest' has no alternative text, and the journal "
                               "requires one")  # fmt: skip
    assert made_of(missing.message)["values"]["asks"] == _word("the journal requires one")
    assert missing.hint == (
        "write it in forest.guard.yaml under `alt:`: what the figure shows and its main message, "
        "in a sentence or two, not 'a figure'; quote a result by binding, {{results.key}}; the "
        "figure-review skill has a note on writing it")
    [unbound] = figure_alt._bindings("forest", "the {{results.nothing}} rate", Path("f.yaml"), {})
    assert unbound.message == ("in the alternative text of figure 'forest', {{results.nothing}} "
                               "names a value nothing emits")  # fmt: skip
    assert made_of(unbound.message)["values"]["why"] == _word("names a value nothing emits")


def test_g4_s_main_document_gives_its_pattern() -> None:
    """The ways to the main document a journal takes: the formats, the route and the step at a
    revision are values, and "or" between the formats has its own pattern."""
    assert main_document.names(("pdf", "docx", "rtf")) == "PDF, Word (.docx) or RTF"
    assert made_of(main_document.names(("pdf", "docx", "rtf"))) == {
        "pattern": "{some} or {last}", "values": {"some": ["PDF", "Word (.docx)"], "last": "RTF"}}
    route = main_document.how_to(("pdf",), ("docx",), latex_manuscript=False, revision=True)
    assert route == (
        "run `manuscript-guard submit --latex`, which packs the PDF LaTeX makes, with its source "
        "in latex/; at a revision it packs no marked-up copy, which `build --marked-up` makes as "
        "Word documents; or open the .docx, refresh its citations (Zotero: Refresh), save it as "
        "PDF and send that as the main document, which the manifest's checksums do not cover")
    said = made_of(route)
    assert said["pattern"] == "{route}; or {save_as}"
    assert said["values"]["route"]["pattern"] == (
        "{route}; at a revision it packs no marked-up copy, which `build --marked-up` makes as "
        "Word documents")
    assert said["values"]["save_as"]["values"] == {"formats": "PDF"}
