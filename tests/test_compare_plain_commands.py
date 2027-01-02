"""A plain command of the authors' own, read as what it prints, by `compare` and by a model.

Both read "We counted \\total{} adults" as "We counted adults", and named the command. Where it is
defined once, in the paper's own files, and prints only text, inline maths and its arguments, each
once and in order, they are now given "We counted 412 adults" (`comparing.plain`). Any other keeps
its name. No gate reads the text so, nor `audit`, nor the copy of what a journal received.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from manuscript_guard.comparing import differences
from manuscript_guard.comparing.versions import (
    ForAModel,
    Version,
    latex_text,
    read_for_a_model,
    read_version,
)
from manuscript_guard.text.latex.printed import printed_document


def tex(text: str) -> str:
    """LaTeX written with `!` for each backslash."""
    return text.replace("!", chr(92))


def paper(folder: Path, preamble: str, body: str, **others: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    whole = f"!documentclass{{article}}\n{preamble}\n!begin{{document}}\n{body}\n!end{{document}}\n"
    for name, text in {"main_tex": whole, **others}.items():
        (folder / name.replace("_", ".")).write_text(tex(text), encoding="utf-8", newline="\n")
    return folder / "main.tex"


def reads(folder: Path, preamble: str, body: str, **others: str) -> tuple[Version, ForAModel]:
    path = paper(folder, preamble, body, **others)
    return read_version(path), read_for_a_model(path)


TOTAL = "!newcommand{!total}{412}"
CI = "!newcommand{!ci}[2]{(95!% CI #1 to #2)}"
DRUG = "!newcommand{!drug}{warfarin!xspace}"


@pytest.mark.parametrize(
    ("preamble", "body", "text"),
    [
        (TOTAL, "We counted !total{} adults.", "We counted 412 adults."),
        (TOTAL, "We counted !total! adults.", "We counted 412 adults."),
        (TOTAL, "We counted {!total} adults.", "We counted 412 adults."),
        (TOTAL, "All (!total) replied, !total.", "All (412) replied, 412."),
        # TeX passes over the space after a command's name.
        (TOTAL, "We counted !total adults.", "We counted 412adults."),
        (TOTAL, "We counted !textbf{!total} adults.", "We counted 412 adults."),
        ("!def!total{412}", "We counted !total{} adults.", "We counted 412 adults."),
        ("!NewDocumentCommand{!total}{}{412}", "All !total{} replied.", "All 412 replied."),
        (TOTAL + "!newcommand{!all}{all !total}", "Of !all{} adults.", "Of all 412 adults."),
        (CI, "It was 1.42 !ci{1.10}{1.83}.", "It was 1.42 (95% CI 1.10 to 1.83)."),
        (CI, "It was 1.42 !ci {1.10} {1.83}.", "It was 1.42 (95% CI 1.10 to 1.83)."),
        (CI, "It was 1.42 !ci{1.10}%\n  {1.83}.", "It was 1.42 (95% CI 1.10 to 1.83)."),
        (CI + TOTAL, "It was !ci{!total}{!textit{500}}.", "It was (95% CI 412 to 500)."),
        ("!newcommand{!two}[2]{#1!,(#2)}", "It was !two{4}{2}.", "It was 4 (2)."),
        # An edge that prints, and one that does not.
        ("!newcommand{!n}{412 }", "We saw !n{}adults.", "We saw 412 adults."),
        ("!newcommand{!n}[1]{ of #1}", "Some!n{4} replied.", "Some of 4 replied."),
        ("!newcommand{!n}{!bf 412}", "We saw !n{} adults.", "We saw 412 adults."),
        # xspace puts a space where a word follows, and none before a sign.
        (DRUG, "Of !drug users, !drug, and !drug.", "Of warfarin users, warfarin, and warfarin."),
        (DRUG, "On !drug (daily), !drug: !drug{}s.", "On warfarin (daily), warfarin: warfarins."),
        (DRUG, "On !drug!textbf{daily}.", "On warfarin daily."),
        (DRUG, "On !drug\ndaily.", "On warfarin daily."),
        ("!newcommand{!of}[1]{#1 mg!xspace}", "Of !of{5}daily, !of{5}.", "Of 5 mg daily, 5 mg."),
        # A formula is typed out where quotes are looked for.
        ("!newcommand{!hr}{$r = 2$}", "It was !hr{} here.", "It was r = 2 here."),
        ("!newcommand{!pv}[1]{$p = #1$}", "It was !pv{0.04}.", "It was p = 0.04."),
        ("!newcommand{!who}{M!'elanie}", "By !who{} alone.",
         "By M\N{LATIN SMALL LETTER E WITH ACUTE}lanie alone."),
        ("!newcommand{!range}[2]{#1--#2}" + TOTAL, "It was !range{!textit{1}}{!total}.",
         "It was 1\N{EN DASH}412."),
        ("!newcommand{!n}{4-}", "It was !n!textbf{9}.", "It was 4-9."),
        ("!newcommand{!n}{4-}", "It was !n{}-9, at !n{}9.", "It was 4--9, at 4-9."),
        # Which Markdown would read as a heading.
        ("!newcommand{!n}{!# 1}", "!n{} was first.", "!# 1 was first."),
        ("!newcommand{!n}{!# 1}", "{!color{red}!n{} was first.}", "!# 1 was first."),
        ("!newcommand{!range}[2]{#1--#2}", "It was !range{1}{2}.",
         "It was 1\N{EN DASH}2."),
    ],
)  # fmt: skip
def test_a_plain_command_is_read_as_what_it_prints(
    tmp_path: Path, preamble: str, body: str, text: str
) -> None:
    """By `compare` and by a model alike, and nothing of it is said to be left out."""
    version, given = reads(tmp_path, preamble, body)
    assert " ".join(version.text.split()) == " ".join(given.text.split()) == tex(text)
    assert version.left_out == given.notes == ()


@pytest.mark.parametrize(
    ("preamble", "body", "text"),
    [
        # Defined in two ways.
        (TOTAL + "!renewcommand{!total}{421}", "We saw !total{} adults.", "We saw !total adults."),
        # An option, and an argument that is not in braces.
        ("!newcommand{!n}[1][4]{#1}", "We saw !n{} adults.", "We saw !n adults."),
        (CI, "It was !ci 12.", "It was !ci 12."),
        # An argument twice, left out, or moved.
        ("!newcommand{!n}[1]{#1 and #1}", "We saw !n{4} adults.", "We saw !n 4 adults."),
        ("!newcommand{!n}[1]{some}", "We saw !n{4} adults.", "We saw !n 4 adults."),
        ("!newcommand{!n}[2]{#2 of #1}", "We saw !n{4}{ 2} adults.", "We saw !n 4 2 adults."),
        # What is not known exactly, and a result bound to the analysis.
        ("!newcommand{!n}{!fancy{4}}", "We saw !n{} adults.", "We saw !n adults."),
        ("!newcommand{!n}{10!textsuperscript{3}}", "We saw !n{} adults.", "We saw !n adults."),
        ("!newcommand{!n}{!mg{results.n}}", "We saw !n{} adults.", "We saw !n adults."),
        # xspace within what it prints, and a line that TeX joins to the next.
        ("!newcommand{!n}{4!xspace of 9}", "We saw !n{} adults.", "We saw !n adults."),
        (TOTAL, "We saw !total\nadults.", "We saw !total adults."),
        # TeX makes one dash of two hyphens that touch, and one quotation mark of two.
        ("!newcommand{!n}{4-}", "It was !n-9 adults.", "It was !n -9 adults."),
        ("!newcommand{!n}[1]{-#1}", "It was !n{-9} adults.", "It was !n -9 adults."),
        ("!newcommand{!n}{4-}!newcommand{!of}{-9}", "It was !n!of{} adults.",
         "It was !n -9 adults."),
        ("!newcommand{!n}{'s}", "It was the one'!n{} adults.", "It was the one' !n adults."),
    ],
)  # fmt: skip
def test_any_other_keeps_its_name(tmp_path: Path, preamble: str, body: str, text: str) -> None:
    version, given = reads(tmp_path, preamble, body)
    assert " ".join(given.text.split()) == tex(text)
    assert [one in given.notes[0] for one in map(tex, ("!total", "!n ", "!ci"))].count(True) == 1
    assert " ".join(version.text.split()) == " ".join(
        one for one in tex(text).split() if not one.startswith(tex("!")))


def test_one_in_a_formula_or_a_unit_keeps_its_name(tmp_path: Path) -> None:
    version, given = reads(tmp_path, TOTAL, "It was $n = !total$, and !SI{5}{!total}.")
    assert " ".join(given.text.split()) == tex("It was n = !total, and 5 !total .")
    assert version.left_out == ("total",)


def test_one_defined_in_an_input_and_in_a_package_of_the_authors(tmp_path: Path) -> None:
    body = "We saw !total{} adults on !drug{} here."
    version, _given = reads(tmp_path, "!usepackage{names}!input{numbers}", body, names_sty=DRUG,
                            numbers_tex=TOTAL)  # fmt: skip
    assert "We saw 412 adults on warfarin here." in version.text


FLOATS = ("!section{Users of !drug}\nAll replied.\n!begin{table}!caption{The !total{} adults on "
          "!drug.}!begin{tabular}{ll}Arm & HR !! !drug & 1.42 !ci{1.10}{1.83} !!!end{tabular}"
          "!end{table}\n!begin{figure}!includegraphics{a}!caption{Of !total{}!textbf{ adults}, "
          "!ci{!emph{1.10}} {1.83}}!end{figure}")  # fmt: skip


def test_a_heading_a_caption_and_a_cell_hold_it(tmp_path: Path) -> None:
    version, given = reads(tmp_path, TOTAL + CI + DRUG, FLOATS)
    assert [one.title for one in version.sections] == ["Users of warfarin"]
    (table,), (figure,) = version.tables, version.figures
    assert table.caption == "The 412 adults on warfarin."
    assert table.rows == (("Arm", "HR"), ("warfarin", "1.42 (95% CI 1.10 to 1.83)"))
    assert figure.caption == "Of 412 adults , (95% CI 1.10 to 1.83)"
    for words in (table.caption, *table.rows[1], "Of 412 adults, (95% CI 1.10 to 1.83)"):
        assert words in given.text


def test_each_line_keeps_its_place(tmp_path: Path) -> None:
    version, _given = reads(tmp_path, TOTAL + CI + DRUG, "One !drug\nuser.\n\nThe !ci\n{1.10}\n"
                            "{1.83} one.\n\nThe last line.")  # fmt: skip
    for words in ("user.", "1.10", "1.83", "The last line."):
        path, line = version.placed(version.text.count("\n", 0, version.text.index(words)) + 1)
        assert words in path.read_text(encoding="utf-8").splitlines()[line - 1]


def test_a_model_is_given_a_cell_and_a_caption_in_which_a_sign_opens(tmp_path: Path) -> None:
    """Nothing there is escaped, as it is at the start of a line of the text."""
    body = FLOATS.replace("The !total{} adults", "!first{} adults").replace("1.42", "!first{}")
    _version, given = reads(tmp_path, TOTAL + CI + DRUG + "!newcommand{!first}{!# 1}", body)
    for line in ("# 1 adults on warfarin.", "# 1 (95% CI 1.10 to 1.83)"):
        assert line in given.text.splitlines()


@pytest.mark.parametrize(("used", "printed"), [
    ("!drug!com{} then", "drug, and then"), ("!drug!word{} then", "drug word then"),
    ("!drug!par{x} then", "drug (x) then"), ("!drug!brace{} then", "drugword then"),
    ("!twice adults", "drug adults"), ("!twice, all", "drug, all"), ("!twice{} then", "drug then"),
    ("!twice!com{} then", "drug, and then"), ("!each{a}{b}then", "a/b then"),
    ("!each{4}{7}!each{4}{7} then", "4/7 4/7 then"), ("!drug!each{,}{7} then", "drug,/7 then"),
])  # fmt: skip
def test_xspace_reads_a_command_that_follows_as_what_it_prints(
    tmp_path: Path, used: str, printed: str
) -> None:
    """Each as LaTeX prints it, in a sentence and in a caption."""
    defined = ("!newcommand{!drug}{drug!xspace}!newcommand{!com}{, and}!newcommand{!word}{word}"
               "!newcommand{!par}[1]{(#1)}!newcommand{!brace}{{!bf word}}!newcommand{!twice}{!drug}"
               "!newcommand{!each}[2]{#1/#2!xspace}")  # fmt: skip
    body = f"So {used}.!begin{{figure}}!includegraphics{{a}}!caption{{So {used}}}!end{{figure}}"
    version, given = reads(tmp_path, defined, body)
    assert f"So {printed}." in version.text and f"So {printed}." in given.text
    assert version.figures[0].exact == f"So {printed}"
    assert not version.left_out


@pytest.mark.parametrize("used", ["!drug!none{}then", "!drug!first{}then"])
def test_a_space_that_xspace_may_or_may_not_put_keeps_the_command_named(
    tmp_path: Path, used: str
) -> None:
    defined = "!newcommand{!drug}{drug!xspace}!newcommand{!none}{}!newcommand{!first}[1]{#1 x}"
    version, _given = reads(tmp_path, defined, f"All replied. So {used}.")
    assert "drug" in version.left_out


def test_the_last_number_of_a_named_command_and_the_first_of_a_plain_one_are_two(
    tmp_path: Path,
) -> None:
    defined = "!newcommand{!dose}[1]{#1!footnotemark}!newcommand{!each}[1]{#1 mg}"
    version, given = reads(tmp_path, defined, "All had !dose{4}!each{7} then, or a!each{7}.")
    assert "had 4 7 mg then, or a7 mg." in version.text
    assert "4 7 mg then, or a7 mg." in " ".join(given.text.split())


# ------------------------------------------------------------------- two versions compared


def compared(tmp_path: Path, old: tuple[str, str], new: tuple[str, str]) -> dict[str, list[str]]:
    was, now = (read_version(paper(tmp_path / name, preamble, "!section{Results}\n" + body))
                for name, (preamble, body) in (("v1", old), ("v2", new)))  # fmt: skip
    return {which.__name__: [one.message for one in which(was, now)] for which in (
        differences.sections, differences.numbers, differences.tables, differences.commands)}


def test_a_number_that_changed_in_a_command_is_told_as_one_that_is_typed(tmp_path: Path) -> None:
    body = "We saw !total{} adults."
    told = compared(tmp_path, (TOTAL, body), ("!newcommand{!total}{421}", body))
    assert told == {
        "sections": ["the section 'Results': changed: 4 words in v1, 4 in v2"],
        "numbers": ["'412' on line 5 of v1 is '421' in v2"],
        "tables": [], "commands": [tex("!total prints '412' in v1 and '421' in v2")],
    }  # fmt: skip


@pytest.mark.parametrize("back", [False, True])
def test_a_number_moved_into_a_command_is_no_change(tmp_path: Path, back: bool) -> None:
    """v1 types what v2 prints by a command. It read as gone."""
    typed = ("", "We saw 412 adults (95!% CI 1.10 to 1.83) on warfarin.")
    used = (TOTAL + CI + DRUG, "We saw !total{} adults !ci{1.10}{1.83} on !drug.")
    told = compared(tmp_path, *((used, typed) if back else (typed, used)))
    assert told == {"sections": ["the section 'Results': the same in both versions"],
                    "numbers": [], "tables": [], "commands": []}  # fmt: skip


def test_a_number_that_changed_in_a_cell_is_told_cell_by_cell(tmp_path: Path) -> None:
    told = compared(tmp_path, *((f"!newcommand{{!hr}}{{{one}}}" + TOTAL + CI + DRUG,
                                 FLOATS.replace("1.42", "!hr{}")) for one in ("1.42", "1.24")))
    (table,) = told["tables"]
    assert table.endswith("row 'warfarin', column 'HR': '1.42 (95% CI 1.10 to 1.83)' in v1, "
                          "'1.24 (95% CI 1.10 to 1.83)' in v2")  # fmt: skip


@pytest.mark.parametrize("back", [False, True])
@pytest.mark.parametrize(("defined", "used", "typed"), [
    ("!newcommand{!range}[2]{#1--#2}", "!range{18}{40}", "18--40"),
    ("!newcommand{!who}{M!'elanie}", "!who", "M!'elanie"),
    ("!newcommand{!ci}[2]{(95!% CI #1 to !textit{#2})}", "!ci{1}{2}", "(95!% CI 1 to !textit{2})"),
    ("!newcommand{!hr}{$r = 1.42$}", "!hr", "$r = 1.42$"),
    ("!newcommand{!hr}{1.42*}", "!hr", "1.42*"),
    ("!newcommand{!hr}{!textcolor{red}{1.42}}", "!hr", "1.42"),
    ("!newcommand{!hr}{$!Sigma$!xspace}", "!hr", "$!Sigma$"),
], ids=["a dash", "an accent", "an argument", "a formula", "a star", "a colour",
        "xspace"])  # fmt: skip
def test_a_caption_and_a_cell_whose_words_moved_into_a_command_are_the_same(
    tmp_path: Path, defined: str, used: str, typed: str, back: bool
) -> None:
    """The reader gives a typed caption and a typed cell more as they are typed, "95!% of 1--2",
    than a sentence."""
    floats = ("All replied.!begin{table}!caption{Of THIS, all}!begin{tabular}{ll}Arm & HR !! THIS "
              "& THIS !!!end{tabular}!end{table}!begin{figure}!includegraphics{a}!caption{In THIS, "
              "all!label{fig:a}}!end{figure}")  # fmt: skip
    pair = [(defined, floats.replace("THIS", used)), ("", floats.replace("THIS", typed))]
    was, now = (read_version(paper(tmp_path / name, *one))
                for name, one in zip("ab", pair[::-1] if back else pair, strict=True))  # fmt: skip
    found = [*differences.tables(was, now), *differences.figures(was, now)]
    assert [one.code for one in found] == ["table-same", "figure-same"]


@pytest.mark.parametrize(("printed", "where", "code"), [
    ("stra{!ss}e", "In THIS, all replied.", "section-changed"),
    ("4{!bf 2}", "In THIS, all replied.", "section-changed"),
    ("M!'elanie", "All replied.!begin{figure}!includegraphics{a}"
     "!caption{In THIS!footnotemark, all}!end{figure}", "figure-changed"),
])  # fmt: skip
def test_words_read_less_well_typed_read_as_changed(
    tmp_path: Path, printed: str, where: str, code: str
) -> None:
    """A known limit: the command's words are the page's, and the typed ones are not."""
    was, now = (read_version(paper(tmp_path / name, f"!newcommand{{!it}}{{{printed}}}",
                                   "!section{Users}" + where.replace("THIS", words)))
                for name, words in (("a", printed), ("b", "!it{}")))  # fmt: skip
    found = [*differences.sections(was, now), *differences.figures(was, now)]
    assert code in [one.code for one in found]


def test_a_caption_in_other_capitals_is_the_same_where_a_command_prints_a_word_of_it(
    tmp_path: Path,
) -> None:
    """What the command prints is compared as the caption's words are, and not again as a command
    that the other version has not."""
    figure = "All replied.!begin{figure}!includegraphics{a}!caption{THIS}!end{figure}"
    was, now = (read_version(paper(tmp_path / name, TOTAL, figure.replace("THIS", caption)))
                for name, caption in (("a", "Of !total{} Adults"), ("b", "Of 412 adults")))
    assert [one.code for one in differences.figures(was, now)] == ["figure-same"]


def test_a_caption_that_prints_something_else_is_not_the_same(tmp_path: Path) -> None:
    figure = ("All replied.!begin{figure}!includegraphics{a}!caption{In !range{18}{40}, all}"
              "!end{figure}")  # fmt: skip
    was, now = (read_version(paper(tmp_path / name, f"!newcommand{{!range}}[2]{{#1{between}#2}}",
                                   figure)) for name, between in (("a", "--"), ("b", " of ")))
    assert [one.code for one in differences.figures(was, now)] == ["figure-changed"]


# ------------------------------------------------------------------------ who reads as before


def test_the_gates_and_what_a_journal_received_are_read_as_before(tmp_path: Path) -> None:
    """What they keep of a paper, the sentence that cites a work or the copy a round was opened
    from, was kept as the reader gives it: read otherwise, it would seem to have changed."""
    path = paper(tmp_path, TOTAL, "We saw !total{} adults.")
    gates = printed_document(tmp_path, supplementary=False, quoting=True)
    assert " ".join(gates.split()) == " ".join(latex_text(path)[0].split()) == "We saw adults."
