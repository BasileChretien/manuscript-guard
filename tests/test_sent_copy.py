"""What a revision round keeps of the manuscript as the journal received it, and G13's
reading of a claimed change against it (DESIGN.md, "The response to the reviewers is a
document full of unchecked claims").

A claim that a file was revised was met by any byte: a blank line at the end of `main.md`
passed `respond --submission`, and so did nothing at all once a digest in the round's note
was edited by hand. The claim is held to the text now, against a copy the note holds fast.
Half of these are the honest claims, which have to go on passing.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import zipfile
from pathlib import Path
from typing import Any

import pytest
import yaml

from manuscript_guard.cli import main
from manuscript_guard.contracts import load_project
from manuscript_guard.digests import write_digest
from manuscript_guard.gates import check_revision
from manuscript_guard.text.layout import prints_the_same

FILE = [{"kind": "manuscript", "name": "main.md"}]
#: What the example's first sentence reads once "a common reason" is revised.
REVISED = {
    "kind": "text",
    "quote": "Drug-induced hepatic injury is a frequent reason for regulatory action.",
}
TWIN = Path(__file__).parent / "data" / "latex" / "manuscript"
FAILED = "claimed-change-did-not-happen"
UNCHECKED = "claimed-change-unchecked"
ALTERED = "submitted-copy-altered"


def _note(root: Path) -> Path:
    return root / "revision" / "round-1.yaml"


def _kept(root: Path) -> Path:
    return root / "revision" / "round-1" / "submitted"


def _main(root: Path) -> Path:
    return root / "manuscript" / "main.md"


def _document(root: Path) -> dict:
    return yaml.safe_load(_note(root).read_text(encoding="utf-8"))


def _write(root: Path, document: dict) -> None:
    text = yaml.safe_dump(document, sort_keys=False, allow_unicode=True)
    _note(root).write_text(text, encoding="utf-8", newline="\n")


def _claims(root: Path, changed: list[dict]) -> None:
    """The round's one point, answered with these changes."""
    document = _document(root)
    document["reviewers"] = [{"id": "reviewer-1", "points": [
        {"id": "1.1", "comment": "State it.", "response": "We have done so.",
         "changed": changed}]}]  # fmt: skip
    _write(root, document)


def _opened(root: Path, changed: list[dict] = FILE, *options: str) -> None:
    assert main(["respond", str(root), "--open", *options]) == 0
    _claims(root, changed)


def _older(root: Path) -> None:
    """The round as a version before this one left it: no record of its copy in the note."""
    document = _document(root)
    del document["submitted_copy"], document["submitted_sha256"]
    _write(root, document)


def _said(root: Path, *, submission: bool = True) -> list[tuple[str, str]]:
    report = check_revision(load_project(root)[0], submission=submission)
    return [(found.code, found.severity) for found in report.findings]


def _state(root: Path) -> dict[str, bytes]:
    """Every file under `revision/`, which a refusal leaves as it was."""
    folder = root / "revision"
    return {path.relative_to(folder).as_posix(): path.read_bytes()
            for path in folder.rglob("*") if path.is_file()}  # fmt: skip


def _edit(root: Path, old: str, new: str) -> None:
    path = _main(root)
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, 1), encoding="utf-8", newline="\n")


# ------------------------------------------------------------------- a change of layout


def _spaces_at_line_ends(text: str) -> str:
    return text.replace("\n", "  \n")


def _rewrapped(text: str) -> str:
    return text.replace("comparing\nreports of", "comparing reports\nof", 1)


LAYOUT = {
    "a blank line at the end": lambda text: text + "\n",
    "every blank line twice": lambda text: text.replace("\n\n", "\n\n\n"),
    "a blank line taken out under a heading": lambda text: text.replace("# Methods\n\n",
                                                                       "# Methods\n", 1),
    "spaces at the lines' ends": _spaces_at_line_ends,
    "Windows line ends": lambda text: text.replace("\n", "\r\n"),
    "a byte-order mark": lambda text: "\N{ZERO WIDTH NO-BREAK SPACE}" + text,
    "a comment at the end": lambda text: text + "\n<!-- answered, reviewer 2 -->\n",
    "a comment over two lines in a sentence": lambda text: text.replace(
        "a common reason", "a <!-- reviewer 2\n\nasked --> common reason", 1),
    "a comment on a line of its own in a paragraph": lambda text: text.replace(
        "comparing\n", "comparing\n<!-- reviewer 2 -->\n", 1),
    "a comment in the front matter": lambda text: text.replace(
        "---\ntitle:", "---\n# reviewer 2 asked\ntitle:", 1),
    "a paragraph wrapped at other words": _rewrapped,
}  # fmt: skip


@pytest.mark.parametrize("edit", LAYOUT)
@pytest.mark.parametrize("older", [False, True], ids=["opened now", "opened before"])
def test_a_change_of_layout_does_not_meet_a_claim(project: Path, edit: str, older: bool) -> None:
    _opened(project)
    if older:
        _older(project)
    path = _main(project)
    text = path.read_text(encoding="utf-8")
    changed = LAYOUT[edit](text)
    assert changed != text
    path.write_bytes(changed.encode("utf-8"))
    assert _said(project) == [(FAILED, "fail")]
    assert _said(project, submission=False) == [(FAILED, "warn")]


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("Groups with p > 0.05\nwere dropped.", "Groups with p\n> 0.05 were dropped."),
        ("They enrolled in 2019. The\ncohort grew.", "They enrolled in\n2019. The cohort grew."),
        ("A range of - 3 to\n5 kilos.", "A range of\n- 3 to 5 kilos."),
        ("They gained + 4\nkilos.", "They gained\n+ 4 kilos."),
        ("Given P(A | B) was\nlow.", "Given P(A\n| B) was low."),
        ("The sign # of\nthe hash.", "The sign\n# of the hash."),
        ("- With p > 0.05\n  they left.", "- With p\n  > 0.05 they left."),
        ("Said.[^1]\n\n[^1]: With p > 0.05\n    here.",
         "Said.[^1]\n\n[^1]: With p\n    > 0.05 here."),
        ("Said.[^1]\n\n[^1]: One.\n\n    With p > 0.05\n    here.",
         "Said.[^1]\n\n[^1]: One.\n\n    With p\n    > 0.05 here."),
        ("Allotted at\nrandom, 2 : 1\nby site.", "Allotted at\nrandom, 2\n: 1 by site."),
        ("- one\n- two here", "- one\n-\n  two here"),
    ],
)
def test_a_line_wrapped_before_a_sign_goes_on_the_paragraph(one: str, other: str) -> None:
    """Pandoc lets no quotation, list, table or heading interrupt a paragraph, so a wrap that
    leaves its sign at a line's start is layout (round 1 of #1289)."""
    assert prints_the_same(one, other)
    assert not prints_the_same(one, other.replace("e", "a", 1))


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("- one\n- two", "- one - two"),
        ("Term\n: what it is", "Term : what it is"),
        ("| a | b |\n|---|---|\n| c | d |", "| a | b |\n|---|---|\n| c | e |"),
        ("One.\n\n> Two.", "One. > Two."),
        ("The ratio was 2 : 1 by site.", "The ratio was 2\n: 1 by site."),
        ("Term\n: one\n: two", "Term\n: one : two"),
        ("Said.[^1]\n\n[^1]: One.\n\n    - a\n    - b", "Said.[^1]\n\n[^1]: One.\n\n    - a - b"),
        ("Said.[^1]\n\n[^1]: One.\n\nWith p.\n\n> 0.05",
         "Said.[^1]\n\n[^1]: One.\n\nWith p. > 0.05"),
    ],
)
def test_a_sign_that_opens_a_block_still_does(one: str, other: str) -> None:
    assert not prints_the_same(one, other)


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("Drug       Cases\n-------    -----\naspirin    3",
         "Drug       Cases\n--------   -----\naspirin    3"),
        ("| a | b |\n|---|---|\n| c | d |", "| a | b |\n|-----|---|\n| c | d |"),
        ("+---+---+\n| a | b |\n+===+===+\n| c | d |\n+---+---+",
         "+----+---+\n| a  | b |\n+====+===+\n| c  | d |\n+----+---+"),
        ("a | b\n---|---\nc | d", "a | b\n----- | ---\nc | d"),
        ("a | b\n:---|---:\nc | d", "a | b\n:----- | ---:\nc | d"),
    ],
    ids=["columns", "pipes", "grid", "bars between", "bars between, aligned"],
)
def test_how_many_dashes_draw_a_table_s_rule_is_layout(one: str, other: str) -> None:
    """The rule under a simple table's titles is a line of their paragraph (round 2 of #1289)."""
    assert prints_the_same(one, other)
    assert not prints_the_same(one, other.replace("d", "e").replace("3", "4"))


@pytest.mark.parametrize(("one", "other"), [
    ("| 1-2 |\n|---|\n| a |", "| 1--2 |\n|---|\n| a |"),
    ("a | b\n---|---\nc | d", "a | b\n---|---:\nc | d"),
    ("a b\nc d\n--|--\ne | f", "a b\nc d\n---|--\ne | f"),
    ("One two -- three.", "One two\n--\nthree."),
])  # fmt: skip
def test_dashes_that_are_no_length_of_a_rule_are_read_as_typed(one: str, other: str) -> None:
    """As pandoc reads each: a cell, an alignment, a paragraph's third line, a heading."""
    assert not prints_the_same(one, other)


@pytest.mark.parametrize("mark", ["```", "~~~"])
def test_a_listing_in_a_comment_is_not_printed(mark: str) -> None:
    """A fence was looked for before the comment round it (round 1 of #1289)."""
    text = "One.\n\nTwo.\n"
    listing = f"{mark}\nx <- 1\n\ny <- 2\n{mark}\n"
    assert prints_the_same(text, f"One.\n\n<!--\n{listing}-->\n\nTwo.\n")
    assert not prints_the_same(text, f"One.\n\n{listing}\nTwo.\n")
    # In a listing a comment is code, and is printed.
    assert not prints_the_same(f"{mark}\na\n{mark}\n", f"{mark}\na\n<!-- b -->\n{mark}\n")


@pytest.mark.parametrize(
    ("one", "other"),
    [
        (r"\paragraph{Design.} We used \emph{this} and that.",
         "\\paragraph{Design.} We used \\emph{this}\nand that."),
        (r"\paragraph{Design.} We used it.", "\\paragraph{Design.}\nWe used it."),
        (r"\section{A long title} Text.", "\\section{A long\ntitle}\nText."),
        (r"\item[\textbf{a}] one \item two", "\\item[\\textbf{a}]\none\n\\item two"),
        ("\\caption{Of [0, 1) and {this}}\nText.", "\\caption{Of [0, 1)\nand {this}} Text."),
        (r"One \label{a} two.", "One\n\\label{a}\ntwo."),
        ("\\item\nFirst thing", "\\item%\nFirst thing"),
        ("\\centering\n\\includegraphics{at}", "\\centering%\n\\includegraphics{at}"),
        (r"\caption{Of it}", "\\caption%\n  {Of it}"),
        ("at & b \\\\\nc & d", "at &b\\\\%\nc& d"),
    ],
)
def test_a_latex_line_ended_elsewhere_prints_the_same(one: str, other: str) -> None:
    """A line of prose that ended on a brace cut its paragraph (round 1 of #1289)."""
    assert prints_the_same(one, other, latex=True)
    assert not prints_the_same(one, other.replace("t", "d", 1), latex=True)
    assert not prints_the_same(one, one + "\n\nMore.", latex=True)


@pytest.mark.parametrize("closed", ["}", ""], ids=["closed", "left open"])
@pytest.mark.parametrize("sign", ["\\frac{a}{b", "\\item[{a", "\\section{a"])
def test_a_latex_line_of_many_braces_is_read_in_linear_time(
    assert_linear: Any, sign: str, closed: str
) -> None:
    """One line of 25 fractions held `check` for more than 20 s: the pattern tried every way
    to share the braces out (round 1 of #1289)."""
    assert_linear(
        lambda count: "\\begin{align} " + (sign + closed + " + ") * count + "c",
        lambda line: prints_the_same(line, line + " d", latex=True), 500,
        f"a LaTeX line of {sign}{closed}")  # fmt: skip


@pytest.mark.parametrize(
    ("one", "other", "latex"),
    [
        ("A *word* here.", "A _word_ here.", False),
        ("## Methods", "## Methods {#sec:methods}", False),
        ("a. one\nb. two", "a. one\n\nb. two", False),
        ("> one two\n> three", "> one\n> two three", False),
        ("> one\n> two", "> one\n> <!-- c -->\n> two", False),
        ("One.\n\n```\nx\n```", "<!--\n```\n-->\n\nOne.\n\n```\nx\n```", False),
        ("| one two", "| one\n  two", False),
        ("a | b\n---|---\nc | d", "a|b\n---+---\nc|d", False),
        ("[a]: http://x.org\n\nOne.", "[a]: http://x.org\nOne.", False),
        ("<div>\nOne.\n</div>", "<div> One.\n</div>", False),
        (r"A \emph{word} here.", r"A \textit{word} here.", True),
    ],
)
def test_markup_that_prints_the_same_reads_as_a_revision(
    one: str, other: str, latex: bool
) -> None:
    """Known gaps: a claim met by another way to write the same thing."""
    assert not prints_the_same(one, other, latex=latex)


def test_a_blank_line_that_makes_a_list_is_a_revision() -> None:
    """Pandoc prints the first as one paragraph, and the second as a paragraph and a list."""
    assert not prints_the_same("We did:\n- one\n- two\n", "We did:\n\n- one\n- two\n")


def test_two_spaces_that_break_a_line_are_no_revision() -> None:
    """Known gaps: inside a paragraph they print a line break. Spaces at a line's end are
    layout wherever they stand, since an editor leaves or strips them unasked."""
    assert prints_the_same("One line\nthen another.\n", "One line  \nthen another.\n")


def test_what_latex_prints_otherwise_at_a_label_and_in_a_listing_is_no_revision() -> None:
    """Known gaps: a paragraph parted where a label stands, and two lines of a listing in one."""
    assert prints_the_same(r"One.\label{p} Two.", "One.\\label{p}\n\nTwo.", latex=True)
    listing = "\\begin{verbatim}\na\nb\n\\end{verbatim}"
    assert prints_the_same(listing, listing.replace("a\nb", "a b"), latex=True)
    assert prints_the_same(r"See \verb|a & b|.", r"See \verb|a&b|.", latex=True)


def test_a_list_nested_in_another_is_no_revision() -> None:
    """Known gaps: how far a line is set in is layout, and in a list it is the list's depth."""
    assert prints_the_same("- one\n- two\n", "- one\n  - two\n")


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("Drug       Cases\n-------    -----\na              3",
         "Drug       Cases\n-------    --------\na              3"),
        ("- one\n  - two", "- one\n  -\n    two"),
    ],
    ids=["a column aligned to the left", "a heading of one dash"],
)
def test_what_a_rule_of_dashes_sets_is_no_revision(one: str, other: str) -> None:
    """Known gaps: pandoc aligns a simple table's column by where its rule ends, and reads a
    line over a dash as a heading. The words are the same."""
    assert prints_the_same(one, other)


def test_the_failure_names_the_file_and_the_way_out(project: Path) -> None:
    _opened(project)
    path = _main(project)
    path.write_text(path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    (found,) = check_revision(load_project(project)[0], submission=True).findings
    assert "main.md" in found.message and "still reads as it did" in found.message
    assert "respond --sent" in found.hint and "rebutted" in found.hint


# ------------------------------------------------------------------------ an honest claim


def _moved(text: str) -> str:
    """The Introduction's two paragraphs, the second first."""
    first, second = re.search(
        r"# Introduction\n\n(.*?)\n\n(.*?)\n\n# Methods", text, re.DOTALL).groups()  # fmt: skip
    return text.replace(f"{first}\n\n{second}", f"{second}\n\n{first}")


HONEST = {
    "a word": lambda text: text.replace("a common reason", "a frequent reason", 1),
    "a letter": lambda text: text.replace("commonest reasons", "commonest reason", 1),
    "a word taken out": lambda text: text.replace("a common reason", "a reason", 1),
    "a sentence at the end": lambda text: text + "\nA later sentence.\n",
    "a paragraph moved": _moved,
    "a paragraph taken out": lambda text: text.replace(
        "This analysis asks whether the signal extends to example-drug specifically.\n\n", ""),
    "a paragraph parted in two": lambda text: text.replace(
        "years. Reports were", "years.\n\nReports were", 1),
    "a word in italics": lambda text: text.replace("national cohort", "*national* cohort", 1),
    "a citation": lambda text: text.replace(
        "risk.\n", "risk [@fictionalHepaticCohort2021].\n", 1),
    "a heading": lambda text: text.replace("# Introduction", "# Background", 1),
    "the title": lambda text: text.replace("synthetic spontaneous reporting database\"",
                                           "synthetic database\"", 1),
    "a table typed": lambda text: text + "\n| Group | Count |\n|---|---|\n| Women | 12 |\n",
    "a comment opened up": lambda text: text.replace(
        "a common reason", "a <!-- rare --> frequent reason", 1),
    "a binding for another": lambda text: text.replace(
        "{{results.ror.ci_low}}", "{{results.ror.ci90_low}}", 1),
}  # fmt: skip


@pytest.mark.parametrize("edit", HONEST)
@pytest.mark.parametrize("older", [False, True], ids=["opened now", "opened before"])
def test_a_change_of_what_is_printed_meets_a_claim(project: Path, edit: str, older: bool) -> None:
    _opened(project)
    if older:
        _older(project)
    path = _main(project)
    text = path.read_text(encoding="utf-8")
    changed = HONEST[edit](text)
    assert changed != text
    path.write_text(changed, encoding="utf-8", newline="\n")
    assert _said(project) == []


@pytest.mark.parametrize("older", [False, True], ids=["opened now", "opened before"])
def test_a_result_changed_under_a_binding_the_text_keeps_meets_a_claim(
    project: Path, older: bool
) -> None:
    """The file is byte-identical, and the paper prints another number: the analysis was run
    again as the reviewer asked."""
    _opened(project)
    if older:
        _older(project)
    assert _said(project) == [(FAILED, "fail")]
    fragment = project / "results" / "01_disproportionality.json"
    document = json.loads(fragment.read_text(encoding="utf-8"))
    document["values"]["ror.point"]["display"] = "7.77"
    fragment.write_text(json.dumps(document, indent=2), encoding="utf-8")
    write_digest(fragment)
    assert _said(project) == []


def test_a_table_and_a_figure_are_claimed_by_their_own_kinds(project: Path) -> None:
    """The text places them and does not hold them: redrawn or run again, they leave what
    the file itself prints as it was, and the response names each as what it is."""
    _opened(project, [{"kind": "results", "name": "baseline"},
                      {"kind": "figure", "name": "forest.svg"}])  # fmt: skip
    assert _said(project) == []


def test_a_claim_on_the_supplement_is_held_to_the_supplement(project: Path) -> None:
    supplement = project / "manuscript" / "supplementary" / "S2_controls.md"
    _opened(project, [{"kind": "manuscript", "name": "supplementary/S2_controls.md"}])
    _edit(project, "a common reason", "a frequent reason")
    assert _said(project) == [(FAILED, "fail")]
    text = supplement.read_text(encoding="utf-8")
    supplement.write_text(text + "\n\n", encoding="utf-8")
    assert _said(project) == [(FAILED, "fail")]
    supplement.write_text(text + "\nA later sentence.\n", encoding="utf-8")
    assert _said(project) == []


# --------------------------------------------------------------------------------- LaTeX


def _twin(root: Path) -> Path:
    folder = root / "manuscript"
    shutil.rmtree(folder)
    shutil.copytree(TWIN, folder)
    return folder / "main.tex"


LATEX_LAYOUT = {
    "a blank line at the end": lambda text: text + "\n",
    "a comment at a line's end": lambda text: text.replace(
        "\\section{Discussion}\n", "\\section{Discussion} % reviewer 2\n", 1),
    "a comment on a line of its own": lambda text: text.replace(
        "\\section{Discussion}\n", "% reviewer 2 asked\n\\section{Discussion}\n", 1),
    "every blank line twice": lambda text: text.replace("\n\n", "\n\n\n"),
}  # fmt: skip


@pytest.mark.parametrize("edit", LATEX_LAYOUT)
def test_a_change_of_layout_in_latex_does_not_meet_a_claim(project: Path, edit: str) -> None:
    entry = _twin(project)
    _opened(project, [{"kind": "manuscript", "name": "main.tex"}])
    text = entry.read_text(encoding="utf-8")
    changed = LATEX_LAYOUT[edit](text)
    assert changed != text
    entry.write_text(changed, encoding="utf-8", newline="\n")
    assert _said(project) == [(FAILED, "fail")]


def test_a_sentence_and_a_result_in_latex_meet_a_claim(project: Path) -> None:
    entry = _twin(project)
    _opened(project, [{"kind": "manuscript", "name": "main.tex"}])
    text = entry.read_text(encoding="utf-8")
    entry.write_text(text.replace("\\section{Discussion}\n",
                                  "\\section{Discussion}\n\nA later sentence.\n\n", 1),
                     encoding="utf-8", newline="\n")  # fmt: skip
    assert _said(project) == []
    entry.write_text(text, encoding="utf-8", newline="\n")
    assert _said(project) == [(FAILED, "fail")]
    fragment = project / "results" / "01_disproportionality.json"
    document = json.loads(fragment.read_text(encoding="utf-8"))
    document["values"]["ror.point"]["display"] = "7.77"
    fragment.write_text(json.dumps(document, indent=2), encoding="utf-8")
    write_digest(fragment)
    assert _said(project) == []


def test_a_latex_round_opened_before_says_the_claim_was_not_checked(project: Path) -> None:
    """Such a round kept each document whole, and not each file: a claim on a file whose
    bytes differ is not refused, and is said to be unchecked."""
    entry = _twin(project)
    _opened(project, [{"kind": "manuscript", "name": "main.tex"}])
    shutil.rmtree(_kept(project) / "sources")
    _older(project)
    assert _said(project) == [(FAILED, "fail")]
    entry.write_text(entry.read_text(encoding="utf-8") + "\n", encoding="utf-8", newline="\n")
    assert _said(project) == [(UNCHECKED, "warn")]


# ------------------------------------------------- the note and the copy, held together


def test_a_round_left_alone_is_as_it_was_kept(project: Path) -> None:
    """An author's own work in the note, the points and the day the letter came, is not the
    record of what was sent; nor is the note saved by another YAML writer, nor a copy
    checked out with other line ends."""
    _opened(project)
    _edit(project, "a common reason", "a frequent reason")
    document = _document(project)
    document["received_on"], document["editor"] = "2026-01-02", "The editor"
    _note(project).write_text(json.dumps(document, indent=4), encoding="utf-8")
    copy = _kept(project) / "main.md"
    copy.write_bytes(copy.read_bytes().replace(b"\n", b"\r\n"))
    assert _said(project) == []


def test_a_digest_edited_by_hand_confirms_nothing_and_is_said(project: Path) -> None:
    _opened(project)
    document = _document(project)
    document["submitted_files"]["main.md"] = "0" * 64
    _write(project, document)
    assert sorted(_said(project)) == [(FAILED, "fail"), (ALTERED, "fail")]
    assert (ALTERED, "warn") in _said(project, submission=False)


def test_a_digest_edited_by_hand_confirms_nothing_in_an_older_round(project: Path) -> None:
    _opened(project)
    _older(project)
    document = _document(project)
    document["submitted_files"]["main.md"] = "0" * 64
    _write(project, document)
    assert _said(project) == [(FAILED, "fail")]


@pytest.mark.parametrize("field", ["submitted_copy", "submitted_sha256"])
def test_half_of_the_record_taken_out_is_said(project: Path, field: str) -> None:
    _opened(project)
    _edit(project, "a common reason", "a frequent reason")
    document = _document(project)
    del document[field]
    _write(project, document)
    assert (ALTERED, "fail") in _said(project)


def test_the_copy_edited_by_hand_is_said(project: Path) -> None:
    _opened(project)
    copy = _kept(project) / "main.md"
    copy.write_text(copy.read_text(encoding="utf-8").replace("a common", "a rare", 1),
                    encoding="utf-8", newline="\n")  # fmt: skip
    (found,) = check_revision(load_project(project)[0], submission=True).findings
    assert (found.code, found.severity) == (ALTERED, "fail")
    assert "revision/round-1/submitted/main.md" in found.message
    assert "respond --sent" in found.hint


def test_the_copy_taken_away_is_said_and_no_claim_is_confirmed(project: Path) -> None:
    quote = {"kind": "text", "quote": "A later sentence."}
    _opened(project, [*FILE, quote])
    path = _main(project)
    path.write_text(path.read_text(encoding="utf-8") + "\nA later sentence.\n", encoding="utf-8")
    assert _said(project) == []
    shutil.rmtree(_kept(project))
    said = _said(project)
    assert (ALTERED, "fail") in said
    assert (UNCHECKED, "warn") in said and ("quoted-text-unchecked", "warn") in said


def test_a_file_added_to_the_copy_is_no_part_of_what_was_sent(project: Path) -> None:
    quote = {"kind": "text", "quote": "A later sentence."}
    _opened(project, [quote])
    path = _main(project)
    path.write_text(path.read_text(encoding="utf-8") + "\nA later sentence.\n", encoding="utf-8")
    (_kept(project) / "more.md").write_text("A later sentence.\n", encoding="utf-8")
    assert _said(project) == []


def test_a_name_that_leaves_the_folder_is_refused(project: Path) -> None:
    _opened(project)
    for name in ("../../../paper.md", "/etc/hosts.md", "C:/hosts.md", "a\\b.md"):
        document = _document(project)
        document["submitted_copy"][name] = "0" * 64
        _write(project, document)
        report = check_revision(load_project(project)[0], submission=True)
        assert not report.ok and ALTERED not in {found.code for found in report.findings}, name


# -------------------------------------------- a round opened by an older version, or late


def test_a_round_with_no_copy_warns_and_does_not_block(project: Path) -> None:
    """Basile's decision of 2026-12-26: such a paper stays submittable, and each claim that
    was not checked is named, with the way to give the version sent."""
    _opened(project, [*FILE, {"kind": "text", "quote": "A later sentence."}])
    shutil.rmtree(_kept(project))
    _older(project)
    path = _main(project)
    path.write_text(path.read_text(encoding="utf-8") + "\nA later sentence.\n", encoding="utf-8")
    report = check_revision(load_project(project)[0], submission=True)
    assert report.ok
    assert [(found.code, found.severity) for found in report.findings] == [
        (UNCHECKED, "warn"), ("quoted-text-unchecked", "warn")]  # fmt: skip
    assert all("respond --sent" in found.hint for found in report.findings)


def test_a_round_with_no_copy_still_refuses_a_file_left_as_it_was(project: Path) -> None:
    _opened(project)
    shutil.rmtree(_kept(project))
    _older(project)
    assert _said(project) == [(FAILED, "fail")]


def test_a_file_the_copy_does_not_hold_is_not_checked(project: Path) -> None:
    _opened(project)
    (_kept(project) / "main.md").unlink()
    _older(project)
    _edit(project, "a common reason", "a frequent reason")
    assert _said(project) == [(UNCHECKED, "warn")]


def test_a_round_with_no_baseline_at_all_says_so(project: Path) -> None:
    _opened(project)
    shutil.rmtree(_kept(project))
    _older(project)
    document = _document(project)
    document["submitted_files"] = {}
    _write(project, document)
    assert _said(project) == [(UNCHECKED, "warn")]


# ------------------------------------------------------------- `respond --sent`, the way out


@pytest.fixture
def sent(project: Path, tmp_path: Path) -> Path:
    """The project as it was sent, in a folder of its own, as a checkout of its commit is."""
    folder = tmp_path / "as-sent"
    shutil.copytree(project, folder, ignore=shutil.ignore_patterns("build"))
    return folder


def _late(project: Path, sent: Path) -> None:
    """The round the guide described until now: opened once revising had begun, and given the
    digests of the version sent by hand."""
    from manuscript_guard.gates.review import file_digests

    _edit(project, "a common reason", "a frequent reason")
    _opened(project, [*FILE, REVISED])
    document = _document(project)
    document["submitted_files"] = file_digests(load_project(sent)[0])
    _write(project, document)


@pytest.mark.parametrize("older", [False, True], ids=["opened now", "opened before"])
def test_the_version_sent_is_given_to_a_round_opened_late(
    project: Path, sent: Path, older: bool, capsys: pytest.CaptureFixture[str]
) -> None:
    _late(project, sent)
    if older:
        _older(project)
    said = {code for code, severity in _said(project) if severity == "fail"}
    assert {FAILED, "quoted-text-not-new"} <= said
    before = _document(project)
    assert main(["respond", str(project), "--sent", str(sent)]) == 0
    assert "round 1" in capsys.readouterr().out
    assert _said(project) == []
    after = _document(project)
    assert after["reviewers"] == before["reviewers"]
    assert after["submitted_files"] == before["submitted_files"]
    assert "a common reason" in (_kept(project) / "main.md").read_text(encoding="utf-8")


def test_the_version_sent_is_given_to_a_round_with_no_copy(project: Path, sent: Path) -> None:
    _opened(project)
    shutil.rmtree(_kept(project))
    _older(project)
    path = _main(project)
    text = path.read_text(encoding="utf-8")
    path.write_text(text + "\n", encoding="utf-8")
    assert _said(project) == [(UNCHECKED, "warn")]
    assert main(["respond", str(project), "--sent", str(sent)]) == 0
    assert _said(project) == [(FAILED, "fail")]
    path.write_text(text + "\nA later sentence.\n", encoding="utf-8")
    assert _said(project) == []


def test_every_other_line_of_the_note_stays_as_typed(project: Path, sent: Path) -> None:
    _opened(project)
    _older(project)
    typed = _note(project).read_text(encoding="utf-8")
    typed = "# What the editor sent on Monday.\n" + typed.replace(
        "reviewers:\n", "\n# The first is the statistician.\nreviewers:   # two of them\n", 1)
    _note(project).write_bytes(typed.replace("\n", "\r\n").encode("utf-8"))
    for _ in range(2):  # a second time leaves the file as the first did
        assert main(["respond", str(project), "--sent", str(sent)]) == 0
        written = _note(project).read_bytes().decode("utf-8")
        assert "\r\n" in written and "\n" not in written.replace("\r\n", "")
        kept = re.sub(r"(?m)^submitted_(?:copy|sha256):.*\n(?:^[ ].*\n)*", "",
                      written.replace("\r\n", "\n"))  # fmt: skip
        assert kept == typed
        assert _said(project) == [(FAILED, "fail")]


def test_a_folder_that_is_not_what_was_sent_is_refused(
    project: Path, sent: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _opened(project)
    note, copy = _note(project).read_bytes(), (_kept(project) / "main.md").read_bytes()
    _edit(sent, "a common reason", "a rare reason")
    assert main(["respond", str(project), "--sent", str(sent)]) == 1
    said = capsys.readouterr()
    assert "main.md" in said.out + said.err
    assert _note(project).read_bytes() == note
    assert (_kept(project) / "main.md").read_bytes() == copy


def test_a_checkout_with_other_line_ends_is_what_was_sent(project: Path, sent: Path) -> None:
    _opened(project)
    path = _main(sent)
    path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    assert main(["respond", str(project), "--sent", str(sent)]) == 0


def test_a_folder_that_is_no_project_is_refused(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The project is looked for upwards from a folder, so one inside this paper would be
    read as this paper."""
    _opened(project)
    assert main(["respond", str(project), "--sent", str(project / "manuscript")]) == 2
    assert "paper.yaml" in capsys.readouterr().err


def test_a_paper_with_no_round_has_nothing_to_give_it_to(
    project: Path, sent: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["respond", str(project), "--sent", str(sent)]) == 1
    assert "--open --sent" in capsys.readouterr().out


def test_a_round_is_opened_against_the_version_sent(project: Path, sent: Path) -> None:
    """Revising has begun, and the round is opened from the version sent."""
    from manuscript_guard.gates.review import file_digests

    _edit(project, "a common reason", "a frequent reason")
    _opened(project, [*FILE, REVISED],
            "--sent", str(sent))  # fmt: skip
    assert _document(project)["submitted_files"] == file_digests(load_project(sent)[0])
    assert _said(project) == []
    _main(project).write_bytes(_main(sent).read_bytes() + b"\n")
    assert {code for code, _severity in _said(project)} == {FAILED, "quoted-text-absent"}


@pytest.mark.parametrize("name", ["its own", "from inside", "a link"])
def test_the_paper_itself_is_not_taken_for_what_was_sent(
    project: Path, tmp_path: Path, name: str, monkeypatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Asked for the folder of what was sent, a person gave the paper itself by another name of
    its folder, and the round was opened from the revised text."""
    monkeypatch.syspath_prepend(str(Path(__file__).parent))
    from lsp_client import link_folder

    folder = project
    if name == "from inside":
        monkeypatch.chdir(project)
        folder = Path(".")
    elif name == "a link":
        folder = tmp_path / "another name"
        link_folder(folder, project)
    assert main(["respond", str(project), "--open", "--sent", str(folder)]) == 2
    said = capsys.readouterr().err
    assert "is this project itself" in said and "leave --sent out" in said
    assert not (project / "revision").exists()


def test_a_round_is_given_the_copy_of_a_paper_that_is_still_what_was_sent(project: Path) -> None:
    """Without `--open` the round's own digests say which version was sent, and the paper itself
    may be it."""
    _opened(project)
    shutil.rmtree(_kept(project))
    _older(project)
    assert main(["respond", str(project), "--sent", str(project)]) == 0
    assert _said(project) == [(FAILED, "fail")]


def test_a_round_opened_on_the_revised_text_is_told_how_to_begin_again(
    project: Path, sent: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Its digests are the revised text's, so the version sent is not what it records: an
    honest claim fails there, and the refusal says what does repair it."""
    _edit(project, "a common reason", "a frequent reason")
    _opened(project)
    assert [code for code, _severity in _said(project)] == [FAILED]
    capsys.readouterr()
    assert main(["respond", str(project), "--sent", str(sent)]) == 1
    said = capsys.readouterr().out
    assert "respond --open --sent <folder>" in said and "`--from`" in said
    _note(project).unlink()
    shutil.rmtree(_kept(project).parent)
    _opened(project, FILE, "--sent", str(sent))
    assert _said(project) == []


def _built(sent: Path, name: str) -> bytes:
    """A document of this name in the folder's `build/`, built from the manuscript there as
    far as its stamp says, which is all that is asked of it."""
    from manuscript_guard.gates.review import document_digest
    from manuscript_guard.roundtrip import stamp_into

    path = sent / "build" / name
    path.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(path, "w") as made:
        made.writestr("[Content_Types].xml", "<Types></Types>")
        made.writestr("_rels/.rels", "<Relationships></Relationships>")
        made.writestr("word/document.xml", f"<document>{name}</document>")
    stamp_into(path, document_digest(load_project(sent)[0]))
    return path.read_bytes()


def test_a_document_put_in_the_round_by_hand_is_left(project: Path, sent: Path) -> None:
    """Where the folder has the paper it built too, which is kept only where none is: its
    supplement, which nobody put there, shows that the folder's documents were looked at."""
    _opened(project)
    document = _kept(project) / "manuscript.docx"
    document.write_bytes(b"the file the author sent")
    assert _said(project) == [(FAILED, "fail")]  # and nothing is said of the document
    _built(sent, "manuscript.docx")
    supplement = _built(sent, "supplementary.docx")
    assert main(["respond", str(project), "--sent", str(sent)]) == 0
    assert document.read_bytes() == b"the file the author sent"
    assert (_kept(project) / "supplementary.docx").read_bytes() == supplement


# ------------------------------------------------ a folder that cannot give what was sent


def _no_results(sent: Path) -> None:
    shutil.rmtree(sent / "results")


def _one_value_gone(sent: Path) -> None:
    fragment = sent / "results" / "01_disproportionality.json"
    document = json.loads(fragment.read_text(encoding="utf-8"))
    del document["values"]["ror.point"]
    fragment.write_text(json.dumps(document, indent=2), encoding="utf-8")
    write_digest(fragment)


def _no_literature(sent: Path) -> None:
    shutil.rmtree(sent / "literature")


LACKING = {
    "no results": (_no_results, "results.ror.point", "`results/`"),
    "one value gone": (_one_value_gone, "results.ror.point", "`results/`"),
    "no literature": (_no_literature, "lit.", "`literature/`"),
}


@pytest.mark.parametrize("lacking", LACKING)
def test_a_folder_that_cannot_fill_a_binding_is_refused(
    project: Path, sent: Path, lacking: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """The copy kept the binding unfilled, over a good copy if there was one, and it was read
    with today's value: an honest claim that a result changed was refused. Nothing is
    written, and the refusal says what the folder lacks."""
    take_away, binding, folder = LACKING[lacking]
    _opened(project)
    before = _state(project)
    take_away(sent)
    capsys.readouterr()
    assert main(["respond", str(project), "--sent", str(sent)]) == 1
    said = capsys.readouterr().out
    assert binding in said and folder in said and "Nothing was written" in said
    assert "table." not in said and "figure." not in said
    assert _state(project) == before
    fragment = project / "results" / "01_disproportionality.json"
    document = json.loads(fragment.read_text(encoding="utf-8"))
    document["values"]["ror.point"]["display"] = "7.77"
    fragment.write_text(json.dumps(document, indent=2), encoding="utf-8")
    write_digest(fragment)
    assert _said(project) == []


def test_the_folder_asked_for_is_the_one_the_paper_names(
    project: Path, sent: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """`paths` in `paper.yaml` names another folder than `results/`, and that is the one read."""
    for root in (project, sent):
        paper = root / "paper.yaml"
        paper.write_text(paper.read_text(encoding="utf-8")
                         + "\npaths:\n  results: output/values\n", encoding="utf-8")  # fmt: skip
        (root / "output").mkdir()
        (root / "results").rename(root / "output" / "values")
    _opened(project)
    shutil.rmtree(sent / "output")
    capsys.readouterr()
    assert main(["respond", str(project), "--sent", str(sent)]) == 1
    said = capsys.readouterr().out
    assert "`output/values/`" in said and "`results/`" not in said


def test_a_statement_is_asked_of_the_authors_file(
    project: Path, sent: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    text = _main(sent).read_text(encoding="utf-8")
    _main(sent).write_text(text + "\n{{statement.ai_use}}\n", encoding="utf-8", newline="\n")
    assert main(["respond", str(project), "--open", "--sent", str(sent)]) == 1
    said = capsys.readouterr().out
    assert "statement.ai_use" in said and "`authors.yaml`" in said and "`results/`" not in said


def test_a_round_with_no_copy_gets_none_from_a_folder_with_no_results(
    project: Path, sent: Path
) -> None:
    _opened(project)
    shutil.rmtree(_kept(project))
    _older(project)
    before = _state(project)
    _no_results(sent)
    assert main(["respond", str(project), "--sent", str(sent)]) == 1
    assert _state(project) == before and not _kept(project).exists()


def test_no_round_is_opened_from_a_folder_with_no_results(
    project: Path, sent: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """`--open --sent` writes the same copy, so it is refused for the same reason."""
    _no_results(sent)
    assert main(["respond", str(project), "--open", "--sent", str(sent)]) == 1
    said = capsys.readouterr().out
    assert "results.ror.point" in said and "`results/`" in said
    assert not (project / "revision").exists()


def test_a_latex_folder_with_no_results_is_refused(
    project: Path, sent: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _twin(project)
    _twin(sent)
    _opened(project, [{"kind": "manuscript", "name": "main.tex"}])
    assert main(["respond", str(project), "--sent", str(sent)]) == 0
    before = _state(project)
    _no_results(sent)
    capsys.readouterr()
    assert main(["respond", str(project), "--sent", str(sent)]) == 1
    assert "results.ror.point" in capsys.readouterr().out
    assert _state(project) == before


def test_a_binding_in_a_comment_asks_nothing_of_the_folder(project: Path, tmp_path: Path) -> None:
    """Nothing prints it, and `check` passes it."""
    path = _main(project)
    text = path.read_text(encoding="utf-8")
    path.write_text(text + "\n<!-- was {{results.dropped_since}} -->\n", encoding="utf-8")
    sent = tmp_path / "as-sent"
    shutil.copytree(project, sent, ignore=shutil.ignore_patterns("build"))
    _opened(project)
    assert main(["respond", str(project), "--sent", str(sent)]) == 0
    assert _said(project) == [(FAILED, "fail")]


def test_a_round_opened_on_a_paper_with_an_unfilled_binding_keeps_it_unfilled(
    project: Path,
) -> None:
    """Known gaps: `check` fails the paper for it at every stage, and `--open` does not ask."""
    _no_results(project)
    _opened(project)
    assert "{{results." in (_kept(project) / "main.md").read_text(encoding="utf-8")


# ---------------------------------------------------------------- the paragraphs' digests


def _seeded(root: Path) -> str:
    """The round as one read from a returned document has it: each paragraph's digest, and
    its point on one of them, whose identifier is given. Not sealed, as before #1289."""
    from manuscript_guard.roundtrip import tagged_paragraphs

    _opened(root)
    _older(root)
    document = _document(root)
    document["submitted_paragraphs"] = {
        name: hashlib.sha256(entry[1].encode("utf-8")).hexdigest()
        for name, entry in tagged_paragraphs(load_project(root)[0]).items()}  # fmt: skip
    where = next(name for name, entry in tagged_paragraphs(load_project(root)[0]).items()
                 if "a common reason" in entry[1])  # fmt: skip
    document["reviewers"][0]["points"][0]["where"] = where
    _write(root, document)
    return where


MISSED = "claimed-change-missed-the-point"


@pytest.mark.parametrize("ends", [b"\n", b"\r\n"], ids=["LF", "CRLF"])
def test_the_paragraphs_as_they_were_sent_are_sealed(
    project: Path, sent: Path, ends: bytes
) -> None:
    where = _seeded(project)
    recorded = _document(project)["submitted_paragraphs"]
    path = _main(sent)
    path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", ends))
    assert main(["respond", str(project), "--sent", str(sent)]) == 0
    assert _document(project)["submitted_paragraphs"] == recorded and where in recorded
    _edit(project, "# Introduction", "# Background")
    assert _said(project) == [(MISSED, "fail")]
    _edit(project, "a common reason", "a frequent reason")
    assert _said(project) == []


@pytest.mark.parametrize("typed", ["another", "another paragraph's", "of none"])
def test_a_paragraph_s_digest_edited_by_hand_is_not_sealed(
    project: Path, sent: Path, typed: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """The folder says what each paragraph read when it was sent, so a digest that is not its
    paragraph's is refused, and the finding that says the note was changed stays."""
    where = _seeded(project)
    assert main(["respond", str(project), "--sent", str(sent)]) == 0
    document = _document(project)
    recorded = document["submitted_paragraphs"]
    if typed == "of none":
        where = "p1"
    recorded[where] = "0" * 64 if typed != "another paragraph's" else next(
        digest for name, digest in recorded.items() if name != where)
    _write(project, document)
    _edit(project, "# Introduction", "# Background")
    assert (ALTERED, "fail") in _said(project)
    before = _state(project)
    capsys.readouterr()
    assert main(["respond", str(project), "--sent", str(sent)]) == 1
    said = capsys.readouterr().out
    assert where in said and "submitted_paragraphs" in said and "Nothing was written" in said
    assert _state(project) == before
    assert (ALTERED, "fail") in _said(project)


def test_the_paragraphs_digests_taken_out_are_not_sealed_as_none(
    project: Path, sent: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Without them a point on a paragraph is met by a change anywhere in the file."""
    where = _seeded(project)
    assert main(["respond", str(project), "--sent", str(sent)]) == 0
    document = _document(project)
    del document["submitted_paragraphs"]
    _write(project, document)
    _edit(project, "# Introduction", "# Background")
    assert _said(project) == [(ALTERED, "fail")]
    before = _state(project)
    capsys.readouterr()
    assert main(["respond", str(project), "--sent", str(sent)]) == 1
    said = capsys.readouterr().out
    assert where in said and "`where`" in said and "Nothing was written" in said
    assert _state(project) == before
    del document["reviewers"][0]["points"][0]["where"]
    _write(project, document)
    assert main(["respond", str(project), "--sent", str(sent)]) == 0
    assert _said(project) == []


# --------------------------------------------------------------- two rounds of one version


def _second(root: Path, text: str | None = None) -> Path:
    """A second round of the same manuscript, its note as given or as the first one's."""
    note = _note(root).with_name("round-2.yaml")
    note.write_text(text or yaml.safe_dump({**_document(root), "round": 2}, sort_keys=False),
                    encoding="utf-8", newline="\n")  # fmt: skip
    return note


def test_two_rounds_of_the_version_sent_are_each_given_the_copy(
    project: Path, sent: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _opened(project)
    _older(project)
    note = _second(project)
    assert main(["respond", str(project), "--sent", str(sent)]) == 0
    said = capsys.readouterr().out
    assert "round 1 now" in said and "round 2 now" in said
    copies = [_kept(project), project / "revision" / "round-2" / "submitted"]
    assert copies[0].joinpath("main.md").read_bytes() == copies[1].joinpath("main.md").read_bytes()
    for held in (_document(project), yaml.safe_load(note.read_text(encoding="utf-8"))):
        assert "submitted_copy" in held and "submitted_sha256" in held
    assert ALTERED not in {code for code, _severity in _said(project)}


def test_a_second_round_that_cannot_be_given_the_copy_leaves_the_first_as_it_was(
    project: Path, sent: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Every note is looked at before any is written: the refusal said that nothing was
    written, and the first round was."""
    _opened(project)
    _older(project)
    _second(project, json.dumps({**_document(project), "round": 2}))
    before = _state(project)
    capsys.readouterr()
    assert main(["respond", str(project), "--sent", str(sent)]) == 1
    said = capsys.readouterr().out
    assert "round-2.yaml" in said and "Nothing was written" in said
    assert "one setting to a line" in said and "--open --sent" not in said
    assert _state(project) == before


def test_a_second_round_with_a_paragraph_edited_by_hand_leaves_the_first_as_it_was(
    project: Path, sent: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    where = _seeded(project)
    document = {**_document(project), "round": 2}
    document["submitted_paragraphs"] = {**document["submitted_paragraphs"], where: "0" * 64}
    _second(project, yaml.safe_dump(document, sort_keys=False))
    before = _state(project)
    assert main(["respond", str(project), "--sent", str(sent)]) == 1
    said = capsys.readouterr().out
    assert "round 2" in said and where in said
    assert _state(project) == before
