"""What a LaTeX paper's own commands print, where two versions are set side by side.

The reader of LaTeX leaves out what it does not know, a command of the authors' own among it, and
so `compare` said "the same in both versions" of a section whose number stood in one and changed.
It never does now: each command used whose definition differs is a fact of its own, no section, no
table and no caption that uses one is said to be the same, and what the text leaves out is said of
each version (`comparing.commands`). What a plain command prints is in the text
(`tests/test_compare_plain_commands.py`); `!fancy`, which no file defines, keeps one here from
being plain.
"""

from __future__ import annotations

import itertools
import json
import re
from pathlib import Path

import pytest

from manuscript_guard.cli import main
from manuscript_guard.comparing import differences, letters
from manuscript_guard.comparing.commands import left_out_said
from manuscript_guard.comparing.report import compare, render
from manuscript_guard.comparing.versions import (
    Unreadable,
    latex_text,
    read_for_a_model,
    read_version,
)
from manuscript_guard.text.latex.defined import Commands, Definition


def tex(text: str) -> str:
    """LaTeX written with `!` for each backslash."""
    return text.replace("!", chr(92))


def paper(folder: Path, preamble: str, body: str, **others: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    for name, text in others.items():
        (folder / name.replace("_", ".")).write_text(tex(text), encoding="utf-8", newline="\n")
    main_file = folder / "main.tex"
    main_file.write_text(
        tex(f"!documentclass{{article}}\n{preamble}\n!begin{{document}}\n!section{{Results}}\n"
            f"{body}\n!section{{Discussion}}\nNothing here changed.\n!end{{document}}\n"),
        encoding="utf-8", newline="\n")  # fmt: skip
    return main_file


def both(tmp_path: Path, old: tuple[str, str], new: tuple[str, str]):
    return (read_version(paper(tmp_path / "v1", *old)),
            read_version(paper(tmp_path / "v2", *new)))  # fmt: skip


def said(items) -> list[str]:
    return [item.message for item in items]


COUNTED = "We counted !total{} adults."
#: A command that is not read as what it prints.
ODD = "!newcommand{!total}{!fancy{412}}", "!newcommand{!total}{!fancy{421}}"
SAID = "!total is defined as '!fancy{412}' in v1 and as '!fancy{421}' in v2"


def test_a_section_that_uses_a_command_defined_otherwise_is_not_the_same(tmp_path: Path) -> None:
    """The two papers of the report: 412 and 421, in a command of the preamble alone."""
    old, new = both(tmp_path, *((one, COUNTED) for one in ODD))
    found = differences.sections(old, new)
    assert [(item.code, item.message) for item in found] == [
        ("section-command", tex("the section 'Results': the same words in both versions, but what "
                                "!total stands for in it is not the same")),
        ("section-same", "the section 'Discussion': the same in both versions"),
    ]  # fmt: skip


def test_what_the_command_prints_in_each_version_is_a_fact_of_its_own(tmp_path: Path) -> None:
    old, new = both(tmp_path, ("!newcommand{!total}{412}", COUNTED),
                    ("% counted again\n!newcommand{!total}{421}", COUNTED))  # fmt: skip
    (fact,) = differences.commands(old, new)
    assert fact.message == tex("!total prints '412' in v1 and '421' in v2")
    assert (fact.code, fact.path.name, fact.line) == ("command-changed", "main.tex", 3)


def test_compare_prints_both_and_what_each_version_leaves_out(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    old, new = (paper(tmp_path / name, one, COUNTED)
                for name, one in zip(("v1", "v2"), ODD, strict=True))  # fmt: skip
    report = render(compare(old, new))
    assert tex(SAID) in report
    assert "'Results': the same in both versions" not in report
    for name, number in (("v1", 412), ("v2", 421)):
        assert re.search(rf"{name}: its text leaves out what 1 command .*total .*{number}", report)
    assert main(["compare", str(old), str(new), "--json"]) == 0
    told = json.loads(capsys.readouterr().out)
    assert told["counts"]["commands_changed"] == 1
    assert {"command-changed", "section-command", "version-commands"} <= {
        one["code"] for one in told["findings"]}  # fmt: skip


@pytest.mark.parametrize(
    ("old", "new", "fact"),
    [
        # Each way of defining one.
        ("!def!total{412}", "!def!total{421}", "!total prints '412' in v1 and '421' in v2"),
        ("!newcommand!total{412}", "!renewcommand{!total}{421}",
         "!total prints '412' in v1 and '421' in v2"),
        ("!NewDocumentCommand{!total}{}{412}", "!DeclareDocumentCommand{!total}{}{421}",
         "!total prints '412' in v1 and '421' in v2"),
        # Through another command of the authors'.
        ("!newcommand{!n}{412}!newcommand{!total}{!n{} in all}",
         "!newcommand{!n}{421}!newcommand{!total}{!n{} in all}",
         "!total prints '412 in all' in v1 and '421 in all' in v2"),
        # What the reader cannot print is given as it is typed.
        ("!newcommand{!total}{!fancy{412}}", "!newcommand{!total}{!fancy{421}}",
         "!total is defined as '!fancy{412}' in v1 and as '!fancy{421}' in v2"),
        ("!newcommand{!n}{!fancy{412}}!newcommand{!total}{!n}",
         "!newcommand{!n}{!fancy{421}}!newcommand{!total}{!n}",
         "!n, which !total uses, is defined as '!fancy{412}' in v1 and as '!fancy{421}' in v2"),
        # Defined twice: which one prints is not read.
        ("!newcommand{!total}{412}!renewcommand{!total}{413}",
         "!newcommand{!total}{412}!renewcommand{!total}{421}",
         "!total is defined as '412' or '413' in v1 and as '412' or '421' in v2"),
        ("!newcommand{!total}{412}", "",
         "!total prints '412' in v1 and is not defined in the files of v2"),
        ("", "!newcommand{!total}{421}",
         "!total prints '421' in v2 and is not defined in the files of v1"),
    ],
)  # fmt: skip
def test_each_way_a_definition_differs_is_said(
    tmp_path: Path, old: str, new: str, fact: str
) -> None:
    one, two = both(tmp_path, (old, COUNTED), (new, COUNTED))
    assert said(differences.commands(one, two)) == [tex(fact)]
    read = "prints '4" in fact
    assert differences.sections(one, two)[0].code == f"section-{'changed' if read else 'command'}"


@pytest.mark.parametrize(
    ("old", "new"),
    [
        # A colour taken out, a space typed otherwise, a remark: the same words print.
        ("!newcommand{!total}{!textcolor{red}{412}}", "!newcommand{!total}{412}"),
        ("!newcommand{!total}{412}", "!newcommand{!total}{412!xspace}"),
        ("!newcommand{!total}{412}", "!newcommand{!total}{% in all\n  412}"),
        ("!newcommand{!total}{412}", "!def!total{412}"),
        # And defined in another way, where what it prints is not worked out.
        ("!newcommand{!total}{!fancy{412}}", "!NewDocumentCommand{!total}{}{!fancy{412}}"),
        # One changed that the text never uses, and one in a remark.
        ("!newcommand{!total}{412}!newcommand{!spare}{1}",
         "!newcommand{!total}{412}!newcommand{!spare}{2}"),
        ("%!newcommand{!total}{410}\n!newcommand{!total}{412}", "!newcommand{!total}{412}"),
    ],
)  # fmt: skip
def test_what_prints_the_same_is_still_the_same(tmp_path: Path, old: str, new: str) -> None:
    one, two = both(tmp_path, (old, COUNTED), (new, COUNTED))
    assert [item.code for item in differences.sections(one, two)] == ["section-same"] * 2
    assert differences.commands(one, two) == []


def test_a_mark_round_the_words_that_changed_is_no_change(tmp_path: Path) -> None:
    """A revision is often sent with its new words in colour, by a command of its own."""
    marks = "!newcommand{!rev}[1]{!textcolor{red}{#1}}"
    old, new = both(tmp_path, ("", "We counted 412 adults."),
                    (marks, "We counted !rev{412} adults."))  # fmt: skip
    assert [item.code for item in differences.sections(old, new)] == ["section-same"] * 2
    assert new.left_out == () and differences.commands(old, new) == []


def test_another_command_in_the_place_of_one_is_not_the_same(tmp_path: Path) -> None:
    both_defined = "!newcommand{!total}{!fancy{412}}!newcommand{!asked}{!fancy{421}}"
    old, new = both(tmp_path, (both_defined, COUNTED),
                    (both_defined, "We counted !asked{} adults."))  # fmt: skip
    (results, _discussion) = differences.sections(old, new)
    assert (results.code, results.message) == (
        "section-command", tex("the section 'Results': the same words in both versions, but not "
                               "the same commands of the authors' own: !total in v1, !asked in "
                               "v2"))  # fmt: skip
    assert differences.commands(old, new) == []


def test_a_command_gone_from_a_sentence_is_said(tmp_path: Path) -> None:
    old, new = both(tmp_path, (ODD[0], COUNTED), (ODD[0], "We counted adults."))
    assert differences.sections(old, new)[0].message == tex(
        "the section 'Results': the same words in both versions, but not the same commands of the "
        "authors' own: !total in v1, none in v2")  # fmt: skip


@pytest.mark.parametrize(
    ("body", "code"),
    [("The ratio, $n = !total$, was high.", "section-command"),
     ("The ratio was high.\n!begin{equation}\nn = !total\n!end{equation}", "section-command"),
     ("The ratio was high. !footnote{Of !total{} adults.}", "section-changed")],
)  # fmt: skip
def test_one_in_a_formula_or_a_footnote_counts(tmp_path: Path, body: str, code: str) -> None:
    old, new = both(tmp_path, ("!newcommand{!total}{412}", body),
                    ("!newcommand{!total}{421}", body))  # fmt: skip
    assert differences.sections(old, new)[0].code == code
    assert said(differences.commands(old, new)) == [
        tex("!total prints '412' in v1 and '421' in v2")]  # fmt: skip


def test_one_in_a_title_counts_for_its_section(tmp_path: Path) -> None:
    body = "All was well.\n!subsection{Adults: !total}\nThey were asked once."
    old, new = both(tmp_path, *((one, body) for one in ODD))
    assert [item.code for item in differences.sections(old, new)] == [
        "section-same", "section-command", "section-same"]  # fmt: skip


def test_one_that_sizes_a_picture_prints_nothing(tmp_path: Path) -> None:
    body = "All was well. !includegraphics[width=!wide]{one} !label{!wide} !vspace{!wide}"
    old, new = both(tmp_path, ("!newcommand{!wide}{4cm}", body),
                    ("!newcommand{!wide}{5cm}", body))  # fmt: skip
    assert differences.sections(old, new)[0].code == "section-same"
    assert differences.commands(old, new) == [] and new.left_out == ()


def test_one_in_a_file_that_is_input_and_in_a_package_of_the_authors_counts(
    tmp_path: Path,
) -> None:
    for name, number in (("v1", "412"), ("v2", "421")):
        paper(tmp_path / name, "!usepackage{ours}", "!input{counts}",
              ours_sty=f"!newcommand{{!total}}{{{number}}}\n", counts_tex=COUNTED + "\n")
    old, new = (read_version(tmp_path / name / "main.tex") for name in ("v1", "v2"))
    (fact,) = differences.commands(old, new)
    assert (fact.message, fact.path.name) == (
        tex("!total prints '412' in v1 and '421' in v2"), "ours.sty")
    assert differences.sections(old, new)[0].code == "section-changed"


TABLE = ("!begin{table}!caption{Adults, !total{} in all}\n!begin{tabular}{ll}\nSite & n !!\n"
         "All & CELL !!\n!end{tabular}!end{table}")  # fmt: skip


def test_a_table_and_a_caption_that_use_one_are_not_the_same(tmp_path: Path) -> None:
    def pair(body: str):
        return both(tmp_path, *((one, body) for one in ODD))

    (found,) = differences.tables(*pair(TABLE.replace("CELL", "!total").replace("!total{}", "9")))
    assert (found.code, found.message) == (
        "table-command", tex("Table 1: its cells read the same in both versions (4 cells), but "
                             "what !total stands for in it is not the same"))  # fmt: skip
    figure = "!begin{figure}!includegraphics{a}!caption{The !total{} adults}!end{figure}"
    (found,) = differences.figures(*pair(figure))
    assert found.code == "figure-command"
    assert found.message == tex(
        "Figure 1: its caption has the same words in both versions, but what !total stands for in "
        "it is not the same (its picture is not compared)")  # fmt: skip


@pytest.mark.parametrize(
    ("was", "now", "code", "message"),
    [
        # In a cell, in the first of a row, which names it, and in the caption.
        (("All", "!total"), ("All", "!asked"), "table-changed",
         "Table 1, row 'All', column 'n': '!total' in v1, '!asked' in v2"),
        (("!total", "9"), ("!asked", "9"), "table-command",
         "Table 1: its cells read the same in both versions (4 cells), but not the same commands "
         "of the authors' own: !total in v1, !asked in v2"),
        (("All", "9 of !total"), ("All", "8 of !asked"), "table-changed",
         "Table 1, row 'All', column 'n': '9 of' in v1, '8 of' in v2"),
    ],
)  # fmt: skip
def test_another_command_in_a_cell_is_told_cell_by_cell(
    tmp_path: Path, was: tuple[str, str], now: tuple[str, str], code: str, message: str
) -> None:
    """Named where nothing else tells two cells apart; where the cells read otherwise, they are
    said as they read."""
    table = TABLE.replace("!total{}", "9").replace("All & CELL", "ROW & CELL")
    preamble = ODD[0] + "!newcommand{!asked}{!fancy{500}}"
    old, new = both(tmp_path, *((preamble, table.replace("ROW", row).replace("CELL", cell))
                                for row, cell in (was, now)))  # fmt: skip
    (found,) = differences.tables(old, new)
    assert (found.code, found.message) == (code, tex(message))


@pytest.mark.parametrize("command", ["", "!total{} "])
def test_a_caption_in_other_capitals_is_still_the_same(tmp_path: Path, command: str) -> None:
    figure = "!begin{figure}!includegraphics{a}!caption{The WORDS}!end{figure}"
    old, new = both(tmp_path, *(("!newcommand{!total}{412}", figure.replace("WORDS", command + one))
                                for one in ("Women, 2010-2022", "women: 2010--2022.")))  # fmt: skip
    assert [item.code for item in differences.figures(old, new)] == ["figure-same"]
    assert letters.status("Figure 1", old, new) == "its caption the same in both versions"


def test_another_command_in_a_caption_is_told_by_its_name(tmp_path: Path) -> None:
    preamble = ODD[0] + "!newcommand{!asked}{!fancy{500}}"
    figure = "!begin{figure}!includegraphics{a}!caption{The WHICH{} adults}!end{figure}"
    old, new = both(tmp_path, *((preamble, figure.replace("WHICH", one))
                                for one in ("!total", "!asked")))  # fmt: skip
    (found,) = differences.figures(old, new)
    assert found.code == "figure-changed"
    assert found.message.startswith(tex(
        "Figure 1: its caption changed: 'The !total adults' in v1, 'The !asked adults' in v2"
    ))  # fmt: skip


def test_a_table_read_alike_in_both_is_still_the_same(tmp_path: Path) -> None:
    body = TABLE.replace("CELL", "!total").replace("!total{} in all", "in all")
    same = ("!newcommand{!total}{412}", body)
    (found,) = differences.tables(*both(tmp_path, same, same))
    assert (found.code, found.message) == (
        "table-same", "Table 1: the same in both versions, cell by cell (4 cells)")


def test_a_displayed_formula_that_changed_is_not_the_same(tmp_path: Path) -> None:
    """The view writes a displayed formula as nothing, so its change read as none."""
    def body(number: str, label: str) -> str:
        return f"The ratio:\n!begin{{equation}}!label{{{label}}}\nr = {number}\n!end{{equation}}"

    old, new = both(tmp_path, ("", body("1.42", "a")), ("", body("1.24", "a")))
    assert [(item.code, item.message) for item in differences.sections(old, new)][0] == (
        "section-formula", "the section 'Results': the same words in both versions, but the "
                           "displayed formulas in it are not the same")  # fmt: skip
    before, formula = body("1.42", "a").split("\n", 1)
    old, new = both(tmp_path, ("", f"{before}\n{formula}"), ("", f"{formula}\n{before}"))
    assert differences.sections(old, new)[0].message.endswith(
        "but the displayed formulas in it stand in other places")  # fmt: skip
    old, new = both(tmp_path, ("", body("1.42", "a")), ("", body("1.42  % as before", "b")))
    assert differences.sections(old, new)[0].code == "section-same"


CI = "!newcommand{!ci}[2]{(95!% CI #1 to #2)}"
#: One that is not read as what it prints, since it turns its arguments round.
TURNED = "!newcommand{!ci}[2]{(from #2 down to #1)}"


def test_two_arguments_are_never_one_number(tmp_path: Path) -> None:
    body = "The ratio was 1.42 !ci{1.10}{1.83}, and !other{3} {4} or !other[5]{6}."
    version = read_version(paper(tmp_path, TURNED, body))
    assert "1.42 1.10 1.83, and 3 4" in " ".join(version.text.split())
    assert "1.101.83" not in version.text
    (table,) = read_version(paper(tmp_path / "t", TURNED, TABLE.replace(
        "CELL", "!ci{1.10}{1.83}").replace("!total{} ", ""))).tables  # fmt: skip
    assert table.rows[1] == ("All", "1.10 1.83")


@pytest.mark.parametrize("gap", [" ", "\n", "%\n", "  % the upper bound\n  "], ids=ascii)
def test_two_arguments_on_two_lines_are_never_one_number(tmp_path: Path, gap: str) -> None:
    body = f"The ratio was 1.42 !ci{{1.10}}{gap}{{1.83}}, and !other{{3}}{gap}{{4}}."
    version = read_version(paper(tmp_path, TURNED, body))
    assert "1.42 1.10 1.83, and 3 4." in " ".join(version.text.split())


def test_arguments_a_command_sets_side_by_side_stay_one_number(tmp_path: Path) -> None:
    joined = "!newcommand{!thousands}[2]{#1#2}"
    version = read_version(paper(tmp_path, joined, "We counted !thousands{4}{12} adults."))
    assert "We counted 412 adults." in version.text


def test_a_number_before_a_command_is_not_run_into_its_argument(tmp_path: Path) -> None:
    version = read_version(paper(tmp_path, TURNED, "The ratio was 1.42!ci{1.10}{1.83}."))
    assert "1.42 1.10 1.83" in " ".join(version.text.split())


def test_a_command_between_brackets_makes_no_word_of_its_own(tmp_path: Path) -> None:
    """Each section's words are counted and told: "(!total)" is one, as it prints."""
    version = read_version(paper(tmp_path, ODD[0], "All (!total) replied."))
    assert "All () replied." in version.text


def test_what_the_journal_received_is_read_as_before(tmp_path: Path) -> None:
    """`respond --sent` holds a revision's sentences to this text, and would take one that reads
    otherwise for a new one."""
    path = paper(tmp_path, CI + "!newcommand{!total}{412}",
                 COUNTED + " The ratio was 1.42 !ci{1.10}{1.83}.")  # fmt: skip
    text, typed, absent, unreadable = latex_text(path)
    assert "We counted  adults." in text and "1.101.83" in text
    assert tex("We counted  !total  adults.") in typed and not (absent or unreadable)


# ------------------------------------------------------------------ for a model to read


def test_a_model_is_given_the_command_s_name_where_it_prints(tmp_path: Path) -> None:
    path = paper(tmp_path, TURNED + ODD[0] + "!newcommand{!rev}[1]{!emph{#1}}",
                 COUNTED + " The ratio was !rev{1.42} !ci{1.10}{1.83}.\n" + TABLE.replace(
                     "CELL", "!total"))  # fmt: skip
    read = read_for_a_model(path)
    text = " ".join(read.text.split())
    assert tex("We counted !total adults. The ratio was 1.42 !ci 1.10 1.83.") in text
    assert tex("Adults, !total in all") in text
    assert tex("We counted !total adults.") in " ".join(read.sections[0].body.split())
    assert read.notes == (tex(
        "its text leaves out what 2 commands of the authors' own print, and gives their names: "
        "!total ('!fancy{412}') and !ci ('(from #2 down to #1)')"),)  # fmt: skip


def test_one_that_another_uses_no_longer_is_not_said_to_have_changed(tmp_path: Path) -> None:
    """!n is as it was: it is !total that changed, and uses it in one version alone."""
    with_it, without = "!newcommand{!total}{!fancy{!n}}", "!newcommand{!total}{!fancy{5}}"
    for old, new in ((with_it, without), (without, with_it)):
        one, two = both(tmp_path, *((f"!newcommand{{!n}}{{412}}{each}", COUNTED)
                                    for each in (old, new)))  # fmt: skip
        (fact,) = differences.commands(one, two)
        assert fact.message.startswith(tex("!total is defined as "))


def test_very_many_commands_are_set_side_by_side_in_a_moment(tmp_path: Path) -> None:
    """Each of 400 uses the one before it, and the text uses each: what is under one is looked
    through once, and a sentence names the first of them."""
    names = ["zq" + "".join(chr(97 + int(digit)) for digit in f"{at:03}") for at in range(400)]
    chain = "".join(f"!newcommand{{!{name}}}{{!{before}{{}} a}}"
                    for before, name in itertools.pairwise(names))  # fmt: skip
    body = " ".join(f"We had !{name}{{}} there." for name in names)
    old, new = both(tmp_path, *((f"!newcommand{{!{names[0]}}}{{!fancy{{{each}}}}}{chain}", body)
                                for each in (1, 2)))  # fmt: skip
    looked_through = []
    each_within = Commands.within

    def within(self: Commands, name: str) -> tuple[str, ...]:
        looked_through.append(name)
        return each_within(self, name)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(Commands, "within", within)
        (section, _same) = differences.sections(old, new)
        facts = differences.commands(old, new)
    assert section.message.count("!".replace("!", chr(92))) == 12
    assert section.message.endswith("and 388 more stand for in it is not the same")
    assert facts[0].message == tex(
        f"!{names[0]} is defined as '!fancy{{1}}' in v1 and as '!fancy{{2}}' in v2")
    # Once in each version to know who uses whom, for the sections and for the facts, and once
    # more in each to name them: a few times each, and never once for each that stands over it.
    assert len(looked_through) <= 6 * len(names)


def test_many_commands_are_counted_and_the_first_named(tmp_path: Path) -> None:
    names = [f"!x{chr(97 + at)}" for at in range(15)]
    preamble = "".join(f"!newcommand{{{one}}}{{!fancy{{{at}1}}}}" for at, one in enumerate(names))
    path = paper(tmp_path, preamble, "Of these, " + ", ".join(f"{one}{{}}" for one in names) + ".")
    version = read_version(path)
    note = left_out_said(version.left_out, version.commands)
    assert "what 15 commands" in note and note.endswith("and 3 more")


# ------------------------------------------------- a referee's comments, and their report


def test_the_start_of_a_report_says_what_changed_and_what_was_left_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for version, each in (("v1", ODD[0]), ("v2", ODD[1]), ("v3", ODD[1])):
        paper(tmp_path / version, each, COUNTED)
    monkeypatch.chdir(tmp_path)
    for old, name in (("v1", "one.md"), ("v3", "two.md")):
        assert main(["compare", f"{old}/main.tex", "v2/main.tex", "--report-draft", name]) == 0
    capsys.readouterr()
    one, two = ((tmp_path / name).read_text(encoding="utf-8") for name in ("one.md", "two.md"))
    assert tex(SAID) in one
    assert tex("what !total stands for in it is not the same") in one
    for name, number in (("v1", 412), ("v2", 421)):
        assert tex(f"{name}: its text leaves out what 1 command of the authors' own prints: !total "
                   f"('!fancy{{{number}}}').") in one
    assert "Commands of the authors' own: 1 in v1 and 1 in v2 read, and it reported nothing." in two


@pytest.mark.parametrize(
    ("name", "old", "new", "words"),
    [
        ("Results", "412", "421",
         "it reads the same in both versions, but what !total stands for in it is not the same"),
        ("Table 1", "412", "421",
         "it reads the same in both versions, but what !total stands for in it is not the same"),
        ("Results", "412", "412", "its text the same in both versions"),
        ("Table 1", "412", "412", "its cells and caption the same in both versions"),
    ],
)  # fmt: skip
def test_what_a_comment_names_is_not_said_to_be_the_same(
    tmp_path: Path, name: str, old: str, new: str, words: str
) -> None:
    one, two = both(tmp_path, *((f"!newcommand{{!total}}{{!fancy{{{each}}}}}",
                                 f"{COUNTED}\n{TABLE}") for each in (old, new)))  # fmt: skip
    assert letters.status(name, one, two) == tex(words)


# --------------------------------------------------------------------------- known gaps


def test_a_number_moved_into_a_command_reads_as_gone(tmp_path: Path) -> None:
    """v1 types the number and v2 prints it by a command that is not read: the text of v2 has no
    412."""
    old, new = both(tmp_path, ("", "We counted 412 adults."), (ODD[0], COUNTED))
    (gone,) = differences.numbers(old, new)
    assert gone.message == "'412' is gone: it stood on line 5 of v1"
    assert new.left_out == ("total",)


@pytest.mark.parametrize(
    ("preamble", "old", "new"),
    [
        ("", "We used !packaged{} here.", "We used !other{} here."),
        ("!newcommand{!setup}{!renewcommand{!total}{NUMBER}}!setup", COUNTED, COUNTED),
        ("!newenvironment{result}{Of NUMBER:}{}", "!begin{result}It was so.!end{result}",
         "!begin{result}It was so.!end{result}"),
        ("", "See Table~!ref{tab:a} there.", "See Table~!ref{tab:b} there."),
        ("!newacronym{hr}{HR}{the ratio of NUMBER}", "The !gls{hr} there.", "The !gls{hr} there."),
    ],
)  # fmt: skip
def test_a_command_no_file_of_the_paper_defines_is_not_seen(
    tmp_path: Path, preamble: str, old: str, new: str
) -> None:
    one, two = both(tmp_path, (preamble.replace("NUMBER", "412"), old),
                    (preamble.replace("NUMBER", "421"), new))  # fmt: skip
    assert differences.sections(one, two)[0].code == "section-same"


def of_the_results(tmp_path: Path, old: tuple[str, str], new: tuple[str, str]) -> tuple[str, list]:
    """The code of the Results of two papers, and what is said of their commands."""
    was, now = both(tmp_path, old, new)
    (code,) = [one.code for one in differences.sections(was, now) if "'Results'" in one.message]
    return code, said(differences.commands(was, now))


TWICE = "!newcommand{!total}{412}!renewcommand{!total}{421}"
REV = "!newcommand{!rev}[1]"


@pytest.mark.parametrize(("old", "new"), [
    (("", "Adults (412) came."), (REV + "{!textcolor{red}{#1}}", "Adults (!rev{412}) came.")),
    ((REV + "{!hl{#1}}", "We saw !rev{412} adults."), ("", "We saw 412 adults.")),
    ((REV + "{!colorbox{red}{#1}}", "We saw !rev{412} adults."), ("", "We saw 412 adults.")),
    (("!newcommand{!total}{412}", COUNTED),
     ("!newcommand{!all}{412}", "We counted !all{} adults.")),
    (("!newcommand{!n}[1]{#1 of 9}", "We saw !n{4}."),
     ("!newcommand{!m}[1]{#1 of 9}", "We saw !m{4}.")),
    (("", "So.\n![r=1.42!]\nIt ends."), ("", "So.\n![\nr = 1.42\n!]\nIt ends.")),
    (("", "So.\n![!alpha x=1!]\nIt ends."), ("", "So.\n![!alpha  x = 1!]\nIt ends.")),
    (("!newcommand{!total}{412}", COUNTED),
     ("!newcommand{!total}{412}!providecommand{!total}{412}", COUNTED)),
], ids=["a colour in brackets", "a highlight", "a box of colour", "another name",
        "another name round an argument", "a formula's spaces", "a name's space",
        "twice alike"])  # fmt: skip
def test_an_ordinary_revision_that_prints_the_same_is_the_same(
    old: tuple[str, str], new: tuple[str, str], tmp_path: Path
) -> None:
    assert of_the_results(tmp_path, old, new) == ("section-same", [])


@pytest.mark.parametrize(("old", "new", "fact"), [
    ("!newcommand{!total}{!fancy{!#1}}", "!newcommand{!total}{!fancy{!#2}}",
     "!total is defined as '!fancy{!#1}' in v1 and as '!fancy{!#2}' in v2"),
    ("!newcommand{!total}{10!textsuperscript{3}}", "!newcommand{!total}{103}",
     "!total is defined as '10!textsuperscript{3}' in v1 and prints '103' in v2"),
    (TWICE, TWICE + "!renewcommand{!total}{412}",
     "!total is defined more than once, the last time as '421' in v1 and as '412' in v2"),
    (TWICE, "!newcommand{!total}{421}" + TWICE,
     "!total is defined as '412' or '421' in both versions, in another order"),
    ("!newcommand{!a}{1}!newcommand{!b}{2}!let!total!a",
     "!newcommand{!a}{1}!newcommand{!b}{2}!let!total!b",
     "!total is defined as '!a' in v1 and as '!b' in v2"),
    ("!newcommand{!n}{!fancy{4}}!newcommand{!total}{!n}",
     "!newcommand{!n}{!fancy{4}}!newcommand{!total}{4}",
     "!total is defined as '!n' in v1 and prints '4' in v2"),
], ids=["a number sign", "a power", "the last one in force", "another order", "another alias",
        "one that did not change"])  # fmt: skip
def test_a_change_is_said_once_and_as_it_is(
    old: str, new: str, fact: str, tmp_path: Path
) -> None:
    code, facts = of_the_results(tmp_path, (old, COUNTED), (new, COUNTED))
    # What v2 prints is a number in its text, which v1 has not.
    assert (code, facts) == ("section-changed" if "prints" in fact else "section-command",
                             [tex(fact)])


@pytest.mark.parametrize(("old", "new"), [
    ("!text{if not}", "!text{ifnot}"), ("x! y", "x y"), ("!beta x", "!alpha x"),
])  # fmt: skip
def test_a_space_that_prints_in_a_formula_counts(old: str, new: str, tmp_path: Path) -> None:
    found = [("", f"So.\n![{one}!]\nIt ends.") for one in (old, new)]
    assert of_the_results(tmp_path, *found) == ("section-formula", [])


def test_a_file_whose_first_definition_never_closes_holds_no_text(tmp_path: Path) -> None:
    with pytest.raises(Unreadable, match="holds no text to compare"):
        read_version(paper(tmp_path, "!newcommand{!total}{4", COUNTED))


def test_a_switch_is_not_followed(tmp_path: Path) -> None:
    """Known gaps: which of two definitions a switch of the preamble chooses."""
    chosen = "!iffinal!newcommand{!total}{412}!else!newcommand{!total}{421}!fi"
    found = [(f"!newif!iffinal{one}{chosen}", COUNTED) for one in ("!finaltrue", "!finalfalse")]
    assert of_the_results(tmp_path, *found) == ("section-same", [])


@pytest.mark.parametrize("body", [
    "They took !SI{5}{!dose} each.", "They took !qty{5}{!dose} (daily).",
    "It is in !si{!dose} here.", "It was !SIrange{5}{6}{!per{!dose}} then.",
])  # fmt: skip
def test_a_command_in_a_unit_counts(body: str, tmp_path: Path) -> None:
    """The reader leaves a unit out: mg read the same as the microgram."""
    old, new = [(f"!usepackage{{siunitx}}!newcommand{{!dose}}{{{one}!gram}}", body)
                for one in ("!milli", "!micro")]  # fmt: skip
    assert of_the_results(tmp_path, old, new) == ("section-command", [tex(
        "!dose is defined as '!milli!gram' in v1 and as '!micro!gram' in v2")])
    version = read_version(tmp_path / "v1" / "main.tex")
    assert version.left_out == ("dose",)
    assert latex_text(tmp_path / "v1" / "main.tex")[0] == version.text
    assert tex("!dose") in read_for_a_model(tmp_path / "v1" / "main.tex").text


def test_a_unit_that_is_typed_is_not_seen(tmp_path: Path) -> None:
    """Known gaps: the reader leaves every unit out."""
    found = [("!usepackage{siunitx}", f"They took !SI{{5}}{{{unit}}} each.")
             for unit in ("mg", "ug")]  # fmt: skip
    assert of_the_results(tmp_path, *found) == ("section-same", [])


def test_a_formula_typed_another_way_is_another(tmp_path: Path) -> None:
    """Known gaps: two ways of typing one symbol."""
    found = [("", f"So.\n![{one} = 1!]\nIt ends.") for one in ("{!bf x}", "!mathbf{x}")]
    assert of_the_results(tmp_path, *found) == ("section-formula", [])


def test_an_option_of_a_unit_s_command_is_none_of_its_words(tmp_path: Path) -> None:
    old, new = [("!usepackage{siunitx}!newcommand{!how}{" + one + "}",
                 "They took !SI[per-mode=!how]{5}{mg}.") for one in ("symbol", "fraction")]
    assert of_the_results(tmp_path, old, new) == ("section-same", [])


@pytest.mark.parametrize("mark", [
    "!textcolor{blue}{#1}", "{!color{blue}#1}", "{!color{blue} #1}", "!hl{#1}", "!ul{#1}",
    "!uline{#1}", "!uwave{#1}", "!colorbox{yellow}{#1}", "!fbox{#1}", "!textbf{#1}",
    "{!protect!color{blue}!uwave{#1}}", "!textcolor[rgb]{0,0,1}{#1}",
    "!textcolor{blue}{!uline{#1}}",
])  # fmt: skip
def test_a_mark_taken_off_the_words_of_a_revision_is_no_change(mark: str, tmp_path: Path) -> None:
    old = REV + f"{{{mark}}}", "We saw !rev{412} (!rev{of 500}) adults."
    new = "", "We saw 412 (of 500) adults."
    assert of_the_results(tmp_path, old, new) == ("section-same", [])
    assert of_the_results(tmp_path, new, old) == ("section-same", [])


@pytest.mark.parametrize(("mark", "code"), [
    ("!textcolor{blue}{#1}", "section-same"), ("{!color{blue} #1}", "section-same"),
    ("{!protect!color{blue}!uwave{#1}}", "section-same"),
    ("!textbf{#1}", "section-formula"), ("!underline{#1}", "section-formula"),
])  # fmt: skip
def test_a_colour_changes_no_symbol_of_a_formula_and_a_bold_letter_is_another(
    mark: str, code: str, tmp_path: Path
) -> None:
    old, new = [(REV + f"{{{mark}}}!newcommand{{!blue}}{{!color{{blue}}}}", f"So.\n![{one}!]\n.")
                for one in ("{!blue a}!rev{r}^!alpha!rev{!beta}x = !rev{1.42}",
                            "a r^!alpha!beta x = 1.42")]  # fmt: skip
    assert of_the_results(tmp_path, old, new) == (code, [])
    assert of_the_results(tmp_path, new, old) == (code, [])


def test_words_struck_out_are_not_read_as_words_that_stand(tmp_path: Path) -> None:
    """A line through a word takes it back, so taking the line away is a change."""
    old, new = (REV + "{!sout{#1}}", "We saw !rev{412} adults."), ("", "We saw 412 adults.")
    assert of_the_results(tmp_path, old, new)[0] == "section-command"


@pytest.mark.parametrize(("old", "new", "code"), [
    ("{!color{red} r = 1.42}", "r=1.42", "section-same"),
    ("r = {!color{red}1.42}", "r = 1.42", "section-same"),
    ("!frac{!color{red}1}{2}", "!frac{1}{2}", "section-same"),
    ("!textcolor{red}{x+y}^2", "{x+y}^2", "section-same"),
    ("!textcolor{red}{x+y}^2", "x+y^2", "section-formula"),
    ("!textcolor{red}{12.5}^2", "12.5^2", "section-same"),
    ("!frac{!textcolor{red}{1}}{2}", "!frac{1}{3}", "section-formula"),
    ("a !! b", "a!!b", "section-same"),
    ("a! b", "ab", "section-formula"),
    ("!alpha{}x", "!alpha x", "section-same"),
    ("T{}^a_b", "T^a_b", "section-formula"),
], ids=ascii)  # fmt: skip
def test_what_prints_nothing_in_a_formula_is_no_change(
    old: str, new: str, code: str, tmp_path: Path
) -> None:
    found = [("", f"So.\n![{one}!]\nIt ends.") for one in (old, new)]
    assert of_the_results(tmp_path, *found) == (code, [])


NAMED = ("!newcommand{!total}{412}", "!newcommand{!all}{412}")


def test_another_name_in_a_table_a_caption_and_a_formula_is_no_change(tmp_path: Path) -> None:
    body = ("As !ref{tab:a} says.\n!begin{table}!caption{Of NAME{} adults}!label{tab:a}\n"
            "!begin{tabular}{ll}Arm & Adults!! One & NAME!! Two & 9!!!end{tabular}!end{table}\n"
            "!begin{figure}!caption{Where NAME{} live}!label{fig:a}!end{figure}\n"
            "![ n = NAME !]\nIt ends.")  # fmt: skip
    old, new = both(tmp_path, *((preamble, body.replace("NAME", name)) for preamble, name in
                                zip(NAMED, ("!total", "!all"), strict=True)))  # fmt: skip
    found = [*differences.sections(old, new), *differences.tables(old, new),
             *differences.figures(old, new), *differences.commands(old, new)]
    assert {one.code for one in found} == {"section-same", "table-same", "figure-same"}


def test_a_command_that_changed_in_a_formula_is_the_one_thing_said_of_it(tmp_path: Path) -> None:
    old, new = both(tmp_path, ("!newcommand{!total}{412}", "So,\n![ n = !total !]\nas said."),
                    ("!newcommand{!total}{421}", "So,\n![n=!total!]\nas\nsaid."))  # fmt: skip
    section = differences.sections(old, new)[0]
    assert section.code == "section-command"
    assert section.message.endswith(
        tex("the same words in both versions, but what !total stands for in it is not the same"))


def test_a_command_moved_past_a_formula_is_told(tmp_path: Path) -> None:
    define, formula = "!newcommand{!total}{412}", "\n![ r = 1.42 !]\n"
    old, new = ((define, f"So, {one} it is.") for one in
                (f"!total{{}}{formula}", f"{formula}!total{{}}"))  # fmt: skip
    assert of_the_results(tmp_path, old, new) == ("section-formula", [])


STARS = "!newcommand{!sig}{ONE}!newcommand{!sigg}{TWO}"


@pytest.mark.parametrize(("one", "two", "cells"), [
    ("*", "**", ("1.42*", "1.42**")), ("$^{*}$", "$^{**}$", ("1.42^*", "1.42^**")),
    ("*", "!dag", ("1.42*", "1.42 !sigg")),
    ("!textsuperscript{*}", "!textsuperscript{**}", ("1.42 !sig", "1.42 !sigg")),
])  # fmt: skip
def test_the_stars_of_two_commands_are_told_apart(
    one: str, two: str, cells: tuple[str, str], tmp_path: Path
) -> None:
    """A text is compared without its `*`, which are Markdown's in most of what is read. What a
    command prints is not: a regression table gives its significance so."""
    defined = STARS.replace("ONE", one).replace("TWO", two)
    body = ("The HR was 1.42SIG here.\n!begin{table}!caption{Of adultsSIG}!label{tab:a}\n"
            "!begin{tabular}{ll}Arm & HR!! One & 1.42SIG!! Two & 9!!!end{tabular}!end{table}")
    old, new = both(tmp_path, *((defined, body.replace("SIG", name))
                                for name in ("!sig{}", "!sigg{}")))  # fmt: skip
    section = differences.sections(old, new)[0]
    assert section.code == "section-command"
    assert section.message.endswith(tex("!sig in v1, !sigg in v2"))
    table = "\n".join(said(differences.tables(old, new)))
    assert tex("'{}' in v1, '{}' in v2".format(*cells)) in table


def test_a_star_that_is_typed_in_place_of_its_command_is_no_change(tmp_path: Path) -> None:
    defined = STARS.replace("ONE", "*").replace("TWO", "**")
    found = [(defined, f"The HR was 1.42{one} here, of !total{{}} (1.10{one}).\n![ r = 1 !]\nSo.")
             for one in ("**", "!sigg{}", "!sigg", "*")]
    found = [(f"!newcommand{{!total}}{{412}}{preamble}", body) for preamble, body in found]
    for at, (old, new, code) in enumerate([
        (found[0], found[1], "section-same"), (found[1], found[0], "section-same"),
        (found[3], found[1], "section-command"),
        # No command's: what is typed is compared without its stars, as in any other text.
        (found[3], found[0], "section-same"),
    ]):  # fmt: skip
        assert of_the_results(tmp_path / str(at), old, new)[0] == code


BOLD = ("{!bf x}", "!textbf{x}", "!mathbf{x}", "{!boldmath x}", "!textit{x}", "!b{x}")


@pytest.mark.parametrize(("typed", "prints"), [
    ("!ss", "\N{LATIN SMALL LETTER SHARP S}"), ("{!o}", "\N{LATIN SMALL LETTER O WITH STROKE}"),
    ("S{!o}rby", "S\N{LATIN SMALL LETTER O WITH STROKE}rby"),
    ("!textbf{!AE}", "\N{LATIN CAPITAL LETTER AE}"),
    ("!'e", "\N{LATIN SMALL LETTER E WITH ACUTE}"), ("hy!-phen", "hyphen"), ("!`{}", None),
    ("!'", None), ("!c{#1}", None),
])  # fmt: skip
def test_a_letter_typed_as_a_command_is_what_one_prints(typed: str, prints: str | None) -> None:
    """Alone or in braces too, where the reader of a text leaves it out."""
    name = "total"
    made = Definition(name, "", tex(typed), 0, Path("main.tex"), 1, 0)
    assert Commands({name: (made,)}).prints(name) == prints



@pytest.mark.parametrize("bold", BOLD)
@pytest.mark.parametrize("formula", ["![ VEC = 1 !]", "!begin{equation}y = VEC^2!end{equation}"])
def test_a_command_for_a_bold_letter_is_another_symbol_in_a_formula(
    bold: str, formula: str, tmp_path: Path
) -> None:
    defined = "!newcommand{!b}[1]{{!bf #1}}!newcommand{!vx}{" + bold + "}"
    bodies = [f"So,\n{formula.replace('VEC', one)}\nas said." for one in ("!vx", "x")]
    old, new = [(defined, body) for body in bodies]
    assert of_the_results(tmp_path, old, new) == ("section-formula", [])
    assert of_the_results(tmp_path, new, old) == ("section-formula", [])
    # Another name for it, and the letter typed as the command gives it, are no change.
    other = defined + "!newcommand{!vy}{" + bold + "}", bodies[0].replace("!vx", "!vy")
    assert of_the_results(tmp_path, old, other) == ("section-same", [])
    if "!b{" not in bold:
        assert of_the_results(tmp_path, old, (defined, bodies[0].replace("!vx", bold))) == (
            "section-same", [])  # fmt: skip


@pytest.mark.parametrize("formula", ["\n![ !vx = 1 !]\n", "$!vx = 1$"], ids=["displayed", "inline"])
@pytest.mark.parametrize(("old", "new", "facts"), [
    ("!newcommand{!vx}{{!bf x}}", "!newcommand{!vx}{x}",
     ["!vx is defined as '{!bf x}' in v1 and as 'x' in v2"]),
    ("!newcommand{!b}{!bf}!newcommand{!vx}{{!b x}}", "!newcommand{!b}{!it}!newcommand{!vx}{{!b x}}",
     ["!b, which !vx uses, is defined as '!bf' in v1 and as '!it' in v2"]),
    ("!newcommand{!vx}{x}", "!newcommand{!vx}{x!xspace}", []),
    ("!newcommand{!vx}{x}", "!newcommand{!vx}{!textcolor{red}{x}}", []),
    ("!newcommand{!vx}{!textbf{x}}", "!def!vx{!textbf{x}}% bold", []),
])  # fmt: skip
def test_a_command_made_bold_is_told_where_a_formula_uses_it(
    old: str, new: str, facts: list[str], formula: str, tmp_path: Path
) -> None:
    code = "section-command" if facts else "section-same"
    found = [(one + "\n", f"So, {formula} as said.") for one in (old, new)]
    assert of_the_results(tmp_path, *found) == (code, [tex(one) for one in facts])


def test_a_command_made_bold_is_no_change_in_a_sentence(tmp_path: Path) -> None:
    old, new = [(f"!newcommand{{!total}}{{{one}}}", f"{COUNTED}\n![ r = 1.42 !]")
                for one in ("412", "!textbf{412}")]  # fmt: skip
    assert of_the_results(tmp_path, old, new) == ("section-same", [])


@pytest.mark.parametrize(("old", "new", "moved"), [
    ("We counted !total{} adults.FORMULA", "We counted !all{} adults.FORMULA", False),
    ("We counted !total{} adults.FORMULA", "We counted adults.FORMULA", False),
    ("We counted adults !total{} here.FORMULA", "We !total{} counted adults here.FORMULA", False),
    ("We counted !total{} adults.FORMULA", "We countedFORMULA!all{} adults.", True),
])  # fmt: skip
def test_a_formula_stands_elsewhere_only_where_it_moved(
    old: str, new: str, moved: bool, tmp_path: Path
) -> None:
    formula = "\n![ r = 1.42 !]\n"
    defined = ODD[0] + "!newcommand{!all}{!fancy{421}}"
    was, now = both(tmp_path, *((defined, one.replace("FORMULA", formula)) for one in (old, new)))
    section = differences.sections(was, now)[0]
    assert section.code == "section-command"
    assert ("the displayed formulas in it stand in other places" in section.message) == moved


def in_files(folder: Path, **files: str) -> Path:
    """A paper of several files, its main file's preamble and body in `main`."""
    others = {name: text for name, text in files.items() if name != "main"}
    return paper(folder, files["main"], COUNTED, **others)


SETS = "!newcommand{!total}{412}", "!renewcommand{!total}{421}"
IN_ONE = {"main": "".join(SETS)}


@pytest.mark.parametrize("files", [
    {"main": "!input{macros}" + SETS[1], "macros_tex": SETS[0]},
    {"main": SETS[0] + "!input{macros}", "macros_tex": SETS[1]},
    {"main": "!usepackage{macros}" + SETS[1], "macros_sty": SETS[0]},
    {"main": "!input{one}!input{two}", "one_tex": SETS[0], "two_tex": SETS[1]},
    {"main": "!input{one}" + SETS[1], "one_tex": "!input{two}", "two_tex": SETS[0]},
    {"main": "!input{one}", "one_tex": "!input{two}" + SETS[1], "two_tex": SETS[0]},
    {"main": "".join(SETS) + "!providecommand{!total}{412}"},
], ids=lambda files: " ".join(files) + f" {len(files['main'])}")  # fmt: skip
def test_the_last_definition_is_the_last_that_latex_reads(files: dict, tmp_path: Path) -> None:
    """Moved to a file of its own, a definition is read where its `!input` stands."""
    def compared(folder: str, old: dict, new: dict) -> list[str]:
        was, now = (read_version(in_files(tmp_path / folder / name, **each))
                    for name, each in (("v1", old), ("v2", new)))  # fmt: skip
        return said(differences.commands(was, now))

    if "providecommand" in files["main"]:  # a third definition, which LaTeX passes over
        files = {"main": files["main"]}
        other = {"main": "!providecommand{!total}{412}!renewcommand{!total}{421}"}
        assert compared("provided", files, other) == []
    else:
        assert compared("same", IN_ONE, files) == compared("back", files, IN_ONE) == []
    turned = {"main": "!newcommand{!total}{421}!renewcommand{!total}{412}"}
    assert compared("turned", files, turned) == [tex(
        "!total is defined more than once, the last time as '421' in v1 and as '412' in v2")]


def test_another_name_hides_no_command_that_changed(tmp_path: Path) -> None:
    """One has another name, and the other, which is not read exactly, stands for something else."""
    body = "We counted NAME{} adults at !site{}."
    old, new = [(f"{preamble}!newcommand{{!site}}{{!fancy{{{at}}}}}", body.replace("NAME", name))
                for preamble, name, at in zip(NAMED, ("!total", "!all"), "56", strict=True)]
    was, now = both(tmp_path, old, new)
    section = differences.sections(was, now)[0]
    assert section.code == "section-command"
    assert section.message.endswith(tex("but what !site stands for in it is not the same"))
    assert said(differences.commands(was, now)) == [
        tex("!site is defined as '!fancy{5}' in v1 and as '!fancy{6}' in v2")]


def test_another_name_for_what_is_not_read_exactly_is_no_change(tmp_path: Path) -> None:
    """Defined alike, it prints alike; unless what it uses was defined otherwise."""
    use, body = "We counted NAME{} adults.", "{!fancy{!n}}"
    for number, code in (("412", "section-same"), ("421", "section-command")):
        old, new = [(f"!newcommand{{!n}}{{{each}}}!newcommand{{{name}}}{body}",
                     use.replace("NAME", name))
                    for each, name in (("412", "!total"), (number, "!all"))]  # fmt: skip
        assert of_the_results(tmp_path, old, new)[0] == code


def test_one_that_prints_nothing_can_go(tmp_path: Path) -> None:
    old, new = ("!newcommand{!later}{}", "We counted !later{} adults."), ("", "We counted adults.")
    assert of_the_results(tmp_path, old, new) == ("section-same", [])


def test_a_file_cut_anywhere_is_read_or_refused(tmp_path: Path) -> None:
    """Saved half way, or sent cut: never an error of the tool's own."""
    whole = paper(tmp_path, "!newcommand{!ci}[2]{(95!% CI #1 to #2)}!let!n!ci",
                  "It was !ci{1}{2} $n$.\n![ n = !ci{1}{2} !]").read_text(encoding="utf-8")
    full = read_version(tmp_path / "main.tex")
    (tmp_path / "cut").mkdir()
    for end in range(1, len(whole), 3):
        cut = tmp_path / "cut" / "main.tex"
        cut.write_text(whole[:end], encoding="utf-8", newline="\n")
        try:
            half = read_version(cut)
        except Unreadable:
            continue
        differences.sections(half, full)
        differences.commands(full, half)
