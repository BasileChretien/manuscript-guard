"""G14 — the manuscript's abbreviations agree with themselves.

The same two halves as G6. The gate must report an abbreviation that is used before it is
defined, defined twice, defined for nothing or never defined; and it must stay quiet on a
surname with two capitals, a Roman numeral, a heading in capitals and a contributor's
initials. Every finding is a warning, so a noisy rule here costs nothing at the build and
everything in attention: the quiet half is what keeps the warnings read.

The short forms never defined are one question to the author (decision 30), which holds the
warning G14 gives each: these tests of G14's reading take the warnings it holds (`warned`),
and `tests/test_undefined_asked.py` holds the question.
"""

from __future__ import annotations

import re
import shutil
from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from manuscript_guard.auditing.undefined import unasked
from manuscript_guard.contracts import load_project
from manuscript_guard.gates import check_language
from manuscript_guard.gates.language import _definitions, _file, _hidden, _latex_read, _long_form
from manuscript_guard.policy import DRAFTING, STAGES


def written(
    project: Path,
    text: str,
    *,
    supplement: str | None = None,
    stage: str | None = None,
    **files: str,
):
    """Judge exactly this text, at `stage` where one is given, as `check` gives its own. The
    example's supplement goes unless one is given, and `files` are further main-text files,
    named without their `.md`."""
    shutil.rmtree(project / "manuscript" / "supplementary", ignore_errors=True)
    (project / "manuscript" / "main.md").write_text(text, encoding="utf-8")
    for name, body in files.items():
        (project / "manuscript" / f"{name}.md").write_text(body, encoding="utf-8")
    if supplement is not None:
        folder = project / "manuscript" / "supplementary"
        folder.mkdir()
        (folder / "S1.md").write_text(supplement, encoding="utf-8")
    projekt, _ = load_project(project)
    return warned(check_language(projekt, stage))


def warned(report):
    """G14's report with its question on the short forms never defined given back as the
    warnings it holds, one for each form, in its place (`auditing.undefined.unasked`)."""
    return replace(report, findings=tuple(unasked(list(report.findings))))


def configured(project: Path, **settings) -> None:
    path = project / "paper.yaml"
    paper = yaml.safe_load(path.read_text(encoding="utf-8"))
    paper.update(settings)
    path.write_text(yaml.safe_dump(paper, sort_keys=False), encoding="utf-8")


def found(report, code: str | None = None) -> list[str]:
    return [f.message for f in report.findings if code is None or f.code == code]


def codes(report) -> set[str]:
    return {f.code for f in report.findings}


def reported(project: Path, text: str) -> list[tuple[str, str]]:
    """What G14 says of the short forms in `text`, as the Methods: each finding's code
    without its `abbreviation-` and the short form it names, in order."""
    report = written(project, f"# Methods\n\n{text}\n")
    return sorted((f.code.removeprefix("abbreviation-"), f.message.split()[0])
                  for f in report.findings if f.code.startswith("abbreviation-"))  # fmt: skip


PLAIN = (
    "Reports were included without restriction on age or sex. Duplicate records were "
    "removed by matching on report identifier, and the remaining records were classified "
    "by drug and by reported event."
)


# ---------------------------------------------------------------- what must be caught


def test_an_abbreviation_used_before_its_definition_is_reported(project: Path) -> None:
    report = written(
        project,
        "# Methods\n\nThe ROR was computed for each drug.\n\n"
        "The reporting odds ratio (ROR) compares two groups of reports.\n",
    )
    assert codes(report) == {"abbreviation-used-before-defined"}
    (finding,) = report.findings
    assert finding.line == 3, "reported where it is used, not where it is defined"
    assert "ROR" in finding.message
    assert "manuscript/main.md:5" in finding.message, "and says where the definition is"
    assert finding.hint and finding.context


def test_an_abbreviation_defined_twice_is_reported(project: Path) -> None:
    report = written(
        project,
        "# Methods\n\nThe reporting odds ratio (ROR) was computed. The ROR compares "
        "groups.\n\n# Discussion\n\nThe reporting odds ratio (ROR) was raised.\n",
    )
    assert codes(report) == {"abbreviation-redefined"}
    (finding,) = report.findings
    assert finding.line == 7, "the second definition is the one to remove"
    assert "defined again" in finding.message
    assert "manuscript/main.md:3" in finding.message


@pytest.mark.parametrize(
    ("text", "code", "said"),
    [
        ("The ROR of each drug, the reporting odds ratio (ROR), was computed.",
         "abbreviation-used-before-defined",
         "ROR is used here, and defined later on the same line"),
        ("The reporting odds ratio (ROR) and the reporting odds ratio (ROR) were computed. "
         "The ROR rose.", "abbreviation-redefined",
         "ROR is defined again; it was defined earlier on the same line"),
        ("The reporting odds ratio (ROR) and the relative odds ratio (ROR) were computed. "
         "The ROR rose.", "abbreviation-redefined",
         "ROR is defined as 'relative odds ratio' here and as 'reporting odds ratio' earlier on "
         "the same line"),
    ],
)  # fmt: skip
def test_a_definition_on_the_line_of_its_use_is_said_to_be_on_the_same_line(
    project: Path, text: str, code: str, said: str
) -> None:
    """A use and its definition on one line were told as "defined later at main.tex:158" of
    a finding on line 158, as though it were another place (corpus round, 2026-10-23): the
    same line is said to be the same line, and another is still named by file and line."""
    report = written(project, f"# Methods\n\n{text}\n")
    assert found(report, code) == [said], found(report)

def test_one_short_form_with_two_meanings_names_both(project: Path) -> None:
    report = written(
        project,
        "# Methods\n\nThe reporting odds ratio (ROR) was computed. The ROR compares "
        "groups.\n\nThe relative odds ratio (ROR) was used as a check.\n",
    )
    (message,) = found(report, "abbreviation-redefined")
    assert "relative odds ratio" in message
    assert "reporting odds ratio" in message


def test_a_definition_nothing_uses_is_reported(project: Path) -> None:
    report = written(
        project,
        "# Methods\n\nThe reporting odds ratio (ROR) was computed for each drug.\n",
    )
    assert codes(report) == {"abbreviation-unused"}
    (finding,) = report.findings
    assert "reporting odds ratio" in finding.hint, "the hint says what to write instead"


def test_a_short_form_defined_for_a_table_or_used_in_a_caption_is_unused(project: Path) -> None:
    """A known gap (DESIGN.md, Known gaps, "G14 reads a definition by its shape, and an
    abbreviation by its capitals."): tables and figures are not read, so a short form the
    text defines for a table placed after it, and uses again only in the table's caption,
    is reported as unused, and the hint says those are not read."""
    results = project / "results" / "01_disproportionality.json"
    caption = "Reports by drug group. Values are n (%) unless stated."
    data = results.read_text(encoding="utf-8")
    assert caption in data, "the fixture's caption moved"
    results.write_text(data.replace(caption, "Reports by drug group, with the PRR."),
                       encoding="utf-8")  # fmt: skip
    report = written(project, "# Methods\n\nThe proportional reporting ratio (PRR) is in the "
                     "table.\n\n{{table.baseline}}\n")  # fmt: skip
    (finding,) = report.findings
    assert (finding.code, finding.message.split()[0]) == ("abbreviation-unused", "PRR")
    assert "unless a table or a figure uses it: those are not read here" in finding.hint


def test_a_short_form_only_a_legend_s_key_defines_is_unused(project: Path) -> None:
    """A known gap (DESIGN.md, Known gaps; docx-agri-1, pdf-med-C3): the figure is not read."""
    report = written(project, "# Results\n\nFigure 1. The yields. PHT: plant height, BRN: branch "
                     "number, SYD: seed yield.\n")  # fmt: skip
    assert codes(report) == {"abbreviation-unused"}
    assert sorted(f.message.split()[0] for f in report.findings) == ["BRN", "PHT", "SYD"]


def test_an_institution_s_acronym_in_an_affiliation_is_unused(project: Path) -> None:
    """A known gap (DESIGN.md, Known gaps; pdf-med-B2, tex-stat-ap-B2): with a sentence on it,
    the title page is none to G14's reader; with none it is one, and is not read."""
    said = "This preprint was accepted for publication in the Journal of Dunes.\n\n"
    page = ("Injury of the quiet dunes\n\n{}1 Quiet Elm Institute (QEI), Fen, Marsh\n\n"
            "# Abstract\n\nIt held.\n\n# Methods\n\nIt rose.\n")  # fmt: skip
    (finding,) = written(project, page.format(said)).findings
    assert (finding.code, finding.message.split()[0]) == ("abbreviation-unused", "QEI")
    assert not written(project, page.format("")).findings


def test_a_short_form_used_only_in_a_table_s_or_a_figure_s_caption_is_not_seen(
    project: Path,
) -> None:
    """A known gap (DESIGN.md, Known gaps, "G14 reads a definition by its shape, and an
    abbreviation by its capitals."): an undefined `ALT` used only in a table's caption, or
    only in a figure's, is not reported, where the same `ALT` in the text is."""
    results = project / "results" / "01_disproportionality.json"
    caption = "Reports by drug group. Values are n (%) unless stated."
    data = results.read_text(encoding="utf-8")
    assert caption in data, "the fixture's caption moved"
    results.write_text(data.replace(caption, "Reports by drug group, with the ALT."),
                       encoding="utf-8")  # fmt: skip
    assert reported(project, "The counts are in the table.\n\n{{table.baseline}}") == []
    assert reported(project, "The values are drawn.\n\n![ALT by drug group]"
                    "(figures/forest.svg)") == []  # fmt: skip
    # The other side: the same short form in the text.
    assert reported(project, "The values are drawn.\n\n![ALT by drug group]"
                    "(figures/forest.svg)\n\nThe ALT rose.") == [("undefined", "ALT")]  # fmt: skip


@pytest.mark.parametrize(
    ("text", "said"),
    [
        # A Summary and a Key points box are main text, where an Abstract is read apart.
        ("# Summary\n\nThe reporting odds ratio (ROR) was high.\n\n# Introduction\n\n"
         "The reporting odds ratio (ROR) was used. The ROR rose.\n", [("redefined", "ROR")]),
        ("# Key points\n\nThe reporting odds ratio (ROR) was high.\n\n# Introduction\n\n"
         "The reporting odds ratio (ROR) was used. The ROR rose.\n", [("redefined", "ROR")]),
        ("# Abstract\n\nThe reporting odds ratio (ROR) was high.\n\n# Introduction\n\n"
         "The reporting odds ratio (ROR) was used. The ROR rose.\n", [("unused", "ROR")]),
        # A legend with no stop, colon or dash after its display is text.
        ("# Results\n\nThe reporting odds ratio (ROR) was used. The ROR rose.\n\nFigure 1 The "
         "reporting odds ratio (ROR) by year.\n", [("redefined", "ROR")]),
        ("# Results\n\nThe reporting odds ratio (ROR) was used. The ROR rose.\n\nFigure 1. The "
         "reporting odds ratio (ROR) by year.\n", []),
    ],
)  # fmt: skip
def test_only_an_abstract_is_read_apart_and_a_legend_only_by_its_stop(
    project: Path, text: str, said: list[tuple[str, str]]
) -> None:
    """A known gap (DESIGN.md, Known gaps, "G14 reads a definition by its shape, and an
    abbreviation by its capitals."): only a section titled "Abstract" is read apart, so a
    definition in a Summary or a Key points box repeated in the Introduction is reported as
    redefined; and a legend with no stop, colon or dash after its display is text, so a
    definition it repeats is reported."""
    report = written(project, text)
    assert sorted((f.code.removeprefix("abbreviation-"), f.message.split()[0])
                  for f in report.findings) == said  # fmt: skip


@pytest.mark.parametrize(
    ("text", "said"),
    [
        # Words that hold the letters and do not name the organisation (docx-educ-C3,
        # pdf-educ-B2): no second meaning, before or after the definition, and a use.
        ("The American Educational Research Association (AERA) asks for data and/or data files "
         "whenever feasible (AERA, 2024).", []),
        ("It asks for data and/or data files whenever feasible (AERA, n.d.). The American "
         "Educational Research Association (AERA) asks.", []),
        # Alone they define as before, and are unused or not (round 1 of #878).
        ("It asks for data and/or data files whenever feasible (AERA, 2024). AERA rose.", []),
        ("The neuropsychiatric inventory (NPI, 1994) was scored. The NPI rose.", []),
        ("The neuropsychiatric inventory (NPI, 1994) was scored.", [("unused", "NPI")]),
        ("The adult attachment scale (AAS, 1990) was given. The AAS rose.", []),
        ("The quiet dune tests (QDTs, 2019) were read. The QDTs rose.", []),
        # A surname, and an organisation's proper name, in citations alone (docx-med-B1,
        # docx-socio-2).
        ("The mild ceiling leads of development were read (McLeod, 2024).", []),
        ("The International Standards Organization (ISO, 2019) asks for it.", []),
        ("The United Nations Children's Fund (UNICEF, 2019a) asks for it.", []),
        # Given again it is given twice, and with another name it has two.
        ("The Elm Quarry Tilers (EQT, 2019) ask. The Elm Quarry Tilers (EQT, 2020) ask; EQT is "
         "paid.", [("redefined", "EQT")]),
        ("The Elm Quarry Tilers (EQT, 2019) ask. The Elm Quince Trees (EQT, 2020) grow; EQT is "
         "paid.", [("redefined", "EQT")]),
        # No year, or no citation's, or a form that does not open its bracket: as before.
        ("The Elm Quarry Tilers (EQT) ask.", [("unused", "EQT")]),
        ("The Elm Quarry Tilers (EQT, 2.4) ask.", [("unused", "EQT")]),
        ("The Elm Quarry Tilers (EQT, 2019 values) ask.", [("unused", "EQT")]),
        ("In QZB, 2019, it rose (as before).", [("undefined", "QZB")]),
        ("Data are at [the site](https://example.org/a). In QZB, 2019, it rose.",
         [("undefined", "QZB")]),
        ("Deaths (among those in the QZB, 2019, by nurses) rose.", [("undefined", "QZB")]),
    ],
)  # fmt: skip
def test_an_author_cited_by_a_short_form(
    project: Path, text: str, said: list[tuple[str, str]]
) -> None:
    """Basile, 2026-11-29, small fixes, "Organisation citations"."""
    report = written(project, f"# Methods\n\n{text}\n")
    assert sorted((f.code.removeprefix("abbreviation-"), f.message.split()[0])
                  for f in report.findings) == said, found(report)  # fmt: skip


def test_a_citation_defines_its_form_whatever_another_text_calls_it(project: Path) -> None:
    """Round 2 of #878: the Methods' definition was dropped because the Abstract words the long
    form otherwise, and the form was undefined in the Methods; so where the supplement does,
    or a table's note."""
    read = "The neuropsychiatric inventory (NPI, 1994) was scored. The NPI rose."
    other = "The neuropsychiatric inventory score (NPI) was read; the NPI rose."
    assert found(written(project, f"# Abstract\n\n{other}\n\n# Methods\n\n{read}\n")) == []
    assert found(written(project, f"# Methods\n\n{read}\n",
                         supplement=f"# Methods\n\n{other}\n")) == []  # fmt: skip


def test_the_citations_of_one_form_are_compared_in_linear_time(assert_linear) -> None:
    """Round 2 of #878: each citation was compared with each other definition of its form."""
    from manuscript_guard.gates.language import _judge, _Known

    sentence = ("The American Educational Research Association (AERA) asks for data and/or data "
                "files whenever feasible (AERA, 2024).\n\n")  # fmt: skip

    def judged(text: str):
        file = _file(0, Path("main.md"), text, [], False)
        return _judge([file], _Known(frozenset(), frozenset()), Path("."))

    assert_linear(lambda count: "# Methods\n\n" + sentence * count, judged, 50,
                  "the citations of one form")  # fmt: skip


def test_what_an_author_s_citation_leaves_is_as_design_md_says(project: Path) -> None:
    """Known gaps: an organisation's short form in a bracket of its own in each citation is a
    definition; words that do not name it are no second meaning even where they were meant as
    one; and a proper name with a year that is no citation's is not unused."""
    named = "It was read (Office of the Surgeon General (OSG), 2023)."
    report = written(project, f"# Methods\n\n{named} {named}\n")
    assert codes(report) == {"abbreviation-redefined", "abbreviation-unused"}
    meant = ("The Quiet Index (QIX) was read; QIX rose. The quenched intake mix (QIX, 2019) was "
             "read.")  # fmt: skip
    assert found(written(project, f"# Methods\n\n{meant}\n")) == []
    wave = "The Quiet Household Survey (QHS, 2019) was read."
    assert found(written(project, f"# Methods\n\n{wave}\n")) == []


@pytest.mark.parametrize(
    ("title", "names"),
    [
        ("Translational Abstract", True), ("Graphical abstract", True),
        ("Plain language abstract", True), ("**Video Abstract**", True), ("Resumen", True),
        ("RÉSUMÉ (French)", True), ("2. Zusammenfassung.", True), ("Resumo / Abstract", True),
        ("[Riassunto]{.underline}", True), ("要旨", True),
        # The paper's own, which `names_abstract` names.
        ("Abstract", False), ("Structured abstract", False), ("Abstract / Resumen", False),
        # Titles that hold the name and are another section's.
        ("Title and abstract screening", False), ("Title and abstract", False),
        ("The abstract", False), ("Coding of each abstract", False), ("Summary", False),
        ("Graphical abstracts", False), ("Resumen de los resultados", False),
        ("Resumen / Methods", False), ("", False), ("/", False),
        ("One two three four abstract", False),
    ],
)  # fmt: skip
def test_the_headings_of_an_abstract_beside_the_paper_s_own(title: str, names: bool) -> None:
    from manuscript_guard.text.section_names import names_abstract, names_other_abstract

    assert names_other_abstract(title) is names
    assert not (names and names_abstract(title))


def test_an_abstract_beside_the_paper_s_own_is_read_apart(project: Path) -> None:
    """Basile, 2026-11-29, "All three" (docx-psych-2): a Translational Abstract defines what it
    uses, as the Abstract does, and neither definition is the other's given again, nor is the
    Introduction's. What it defines and never uses is unused in it, under a key of its own, and
    the main text does not inherit from it."""
    text = ("# Abstract\n\nThe reporting odds ratio (ROR) was high; the ROR rose.\n\n"
            "# Translational Abstract\n\nThe reporting odds ratio (ROR) was high; the ROR rose. "
            "The proportional reporting ratio (PRR) was read. The quiet dune level (QDL) "
            "was read.\n\n# Introduction\n\nThe reporting odds ratio (ROR) was used. The ROR "
            "rose. The QDL rose.\n")  # fmt: skip
    report = written(project, text)
    assert sorted((f.code, f.message.split()[0], f.key) for f in report.findings) == [
        ("abbreviation-undefined", "QDL", "G14|abbreviation-undefined|QDL@main|-"),
        ("abbreviation-unused", "PRR", "G14|abbreviation-unused|PRR@translational abstract|-"),
        ("abbreviation-unused", "QDL", "G14|abbreviation-unused|QDL@translational abstract|-"),
    ], found(report)
    (undefined,) = found(report, "abbreviation-undefined")
    assert "the abstract defines it" in undefined
    # Given twice in it, or in the main text, is still given twice.
    again = text.replace("the ROR rose. The prop", "the reporting odds ratio (ROR) rose. The prop")
    assert "abbreviation-redefined" in codes(written(project, again))
    again = text.replace("The QDL rose.", "The reporting odds ratio (ROR) fell. The QDL rose.")
    assert "abbreviation-redefined" in codes(written(project, again))


def test_the_same_abstract_in_two_languages_gives_no_meaning_twice(project: Path) -> None:
    """docx-socio-2: the short form stands for the long form of each language."""
    spanish = "La inteligencia artificial (IA) creció; la IA cayó."
    report = written(project, f"# Resumen\n\n{spanish}\n\n## Resumo\n\nA inteligência artificial "
                     f"(IA) cresceu; a IA caiu.\n\n# Métodos\n\n{spanish}\n")  # fmt: skip
    assert "abbreviation-redefined" not in codes(report), found(report)


def _latex_findings(tmp_path: Path, body: str) -> list[tuple[str, str]]:
    """G14's findings on a LaTeX paper of this body, each by its code and its short form."""
    from manuscript_guard.gates.language import _judge, _Known

    (tmp_path / "main.tex").write_text(
        f"\\documentclass{{article}}\n\\begin{{document}}\n{body}\n\\end{{document}}\n",
        encoding="utf-8")  # fmt: skip
    report = _judge(_latex_read(tmp_path, None), _Known(frozenset(), frozenset()), tmp_path)
    return sorted((f.code.removeprefix("abbreviation-"), f.message.split()[0])
                  for f in unasked(list(report.findings)))  # fmt: skip


def test_a_latex_abstract_titled_by_a_line_of_its_own_is_read_apart(tmp_path: Path) -> None:
    """Basile, 2026-11-29, "All three" (tex-stat-me-1): the title in bold in the middle of the
    page is no heading to LaTeX, and opens the Abstract all the same; its word is no short
    form, in capitals too. Plain, it opens nothing."""
    defined = "The reporting odds ratio (ROR) was read, and the ROR rose."
    title = "\\begin{center}\n{\\large{\\bf ABSTRACT}}\n\\end{center}"
    body = f"{title}\n{defined}\n\n\\section{{Introduction}}\n{defined}\n"
    assert _latex_findings(tmp_path, body) == []
    plain = body.replace("{\\large{\\bf ABSTRACT}}", "The abstract").replace("center", "quote")
    assert _latex_findings(tmp_path, plain) == [("redefined", "ROR")]
    # Given twice in it is still given twice, and after it too.
    twice = body.replace("the ROR rose", "the reporting odds ratio (ROR) rose")
    assert _latex_findings(tmp_path, twice) == [("redefined", "ROR"), ("redefined", "ROR"),
                                                ("unused", "ROR"), ("unused", "ROR")]  # fmt: skip


@pytest.mark.parametrize("title", [
    "\\textbf{Background}", "{\\bf Main}", "\\textbf{1.\\ Background}", "\\textbf{Main} % main",
    "\\begin{center}\n\\textbf{1. The field}\n\\end{center}", "\\bigskip\\noindent\\textbf{Main}",
    "\\vskip 12pt\\noindent{\\bf Main}", "\\\\[4pt]\\textbf{Main}", "1. {\\bf Main}",
    "\\fontsize{12}{14}\\selectfont\\textbf{Main}", "\\textsc{Main}", "\\underline{Main}",
    "\\textbf{Keywords: dunes, sand}", "{\\bf Keywords:} dunes", "\\input{main-text}", "",
])  # fmt: skip
def test_a_latex_paper_whose_titles_are_typed_in_bold_is_read_as_it_was(
    tmp_path: Path, title: str
) -> None:
    """Round 1 of #875: only a typed "Introduction" ended the Abstract, and a paper whose
    sections are typed in bold had its main text read as its Abstract, up to the first real
    heading. Round 2: where any bold line ended it, so did a sentence's first words. Round 3:
    a title past a length or an optional argument, and no title at all after the keywords.
    Where the next title is not the Introduction's, the paper is read as it was."""
    sentence = "\\textbf{The quiet dunes of the north held as the\nother dunes rose.}"
    wrapped = (f"\\textbf{{Abstract}}\n\nThe quiet ember field (QEF) was read.\n{sentence} The QEF "
               "fell.\n\n\\section{Introduction}\n\nIt held.\n")  # fmt: skip
    assert _latex_findings(tmp_path, wrapped) == []
    body = (f"\\textbf{{Abstract}}\n\nIt held.\n\n{title}\n\nThe quiet ember field (QEF) was "
            "read.\n\n\\section*{Methods}\n\nThe QEF fell.\n")  # fmt: skip
    (tmp_path / "main-text.tex").write_text("The dunes held.\n", encoding="utf-8")
    assert _latex_findings(tmp_path, body) == []
    if title and "Keywords" not in title:
        # Nor before the Introduction's heading, where a title of its own stands between.
        assert _latex_findings(tmp_path, body.replace("section*{Methods}", "section{Introduction}")
                               ) == []  # fmt: skip
    # With nothing but a heading far below to end it, it is read as it was.
    long = (f"\\textbf{{Abstract}}\n\n{'It held. ' * 400}The quiet ember field (QEF) was read.\n\n"
            "\\section*{Methods}\n\nThe QEF fell.\n")  # fmt: skip
    assert _latex_findings(tmp_path, long) == []


def test_what_g14_reads_beside_an_abstract_no_heading_names(project: Path) -> None:
    """Known gaps (pdf-biol-2, docx-psych-2)."""
    side = ("The dunes\n\nEdited by: A. Author, Quiet Elm Institute (QEI), Fen\n\nThe quiet ember "
            "field (QEF) was read; QEF fell.\n\nKeywords: quiet ember field (QEF), dunes\n\n"
            "# Introduction\n\nIt held.\n")  # fmt: skip
    assert [(code, said.split()[0]) for code, said in _pdf_findings(side)] == [
        ("abbreviation-unused", "QEI"), ("abbreviation-redefined", "QEF")]  # fmt: skip
    defined = "The expected a posteriori score (EAP) was read. The EAP rose.\n\n"
    row = "| Term | Long form |\n| --- | --- |\n| EAP | Expected a posteriori |\n\n"
    report = written(project, f"# Translational Abstract\n\n{defined}# Introduction\n\n{row}"
                     f"# Methods\n\n{defined}")  # fmt: skip
    assert codes(report) == {"abbreviation-used-before-defined"}


def test_a_visual_abstract_in_a_pdf_takes_no_main_text() -> None:
    """Round 1 of #875: a "Visual Abstract" that labels a figure stood in the Introduction, and
    the text after it, to the next heading, was read as an Abstract's."""
    text = ("# Abstract\n\nIt held.\n\n# Introduction\n\nThe quiet abbey base (QAB) was read, and "
            "QAB fell.\n\nVisual Abstract\n\nThe quiet ember field (QEF) was read.\n\n# Methods"
            "\n\nThe QEF fell.\n")  # fmt: skip
    assert _pdf_findings(text) == []


def test_a_line_that_names_an_abstract_leaves_a_supplement_s_text_its_own() -> None:
    """Round 1 of #875: the line opened an Abstract out of the supplement's text."""
    from manuscript_guard.gates.language import _judge, _Known

    text = ("The quiet ember field (QEF) was read.\n\nRESUMEN\n\nIt held, and QEF fell.\n\nPalabras"
            " clave Quiet\n\n# Methods\n\nIt held.\n")  # fmt: skip
    read = _file(0, Path("main.md"), text, [], True, from_pdf=True)
    report = _judge([read], _Known(frozenset(), frozenset()), Path("."))
    assert not [f.message for f in report.findings if "QEF" in f.message]


def test_a_pdf_s_abstract_with_no_heading_is_read_apart() -> None:
    """Basile, 2026-11-29, "All three" (pdf-biol-C4, pdf-psych-1, tex-cs-lg-B2): the text before
    the Introduction, its keywords among it, is the Abstract of a PDF where no heading names
    one. A title page's institution stands in it, so a form the main text defines is not
    unused there, and one nothing uses is."""
    front = ("A. Author, Quiet Tide Press (QTP), Elm\n\nThe reporting odds ratio (ROR) was read. "
             "The upper reference limit (URL) was read.\n\nKEYWORDS\n\nsignals, odds\n\n")
    body = ("# Introduction\n\nThe reporting odds ratio (ROR) was used. The ROR rose. The Quiet "
            "Tide Press (QTP) printed it; QTP held.\n")  # fmt: skip

    def told(text: str) -> list[tuple[str, str]]:
        return sorted((code, message.split()[0]) for code, message in _pdf_findings(text)
                      if code != "abbreviation-undefined")  # fmt: skip

    unused = ("abbreviation-unused", "URL")
    assert told(front + body) == [unused]
    # Two definitions in the Introduction are still two.
    assert told(front + body + "\nThe reporting odds ratio (ROR) fell.\n") == [
        ("abbreviation-redefined", "ROR"), unused]  # fmt: skip
    # Neither the keywords nor an Introduction says where it ends: read as it was.
    assert told(front.replace("KEYWORDS", "Terms") + body.replace("Introduction", "Results")) == [
        ("abbreviation-redefined", "QTP"), ("abbreviation-redefined", "ROR"), unused]  # fmt: skip


def test_a_pdf_s_line_that_names_the_abstract_in_another_language_opens_it() -> None:
    """pdf-pubh-1, pdf-nurs-C1: a PDF's text has the headings the audit knows the names of and
    no other, so RESUMEN is a line of it, which its keywords end; it is no short form there."""
    text = ("RESUMEN\n\nLos cuidados de larga duración (CLD) crecen. Los CLD importan.\n\n"
            "Palabras clave Cuidados; Costa Rica\nLos cuidados de larga duración (CLD) existen. "
            "Los CLD crecen.\n\n# Discussion\n\nLos CLD.\n\n# Abstract\n\nIt held.\n")  # fmt: skip
    assert [f for f in _pdf_findings(text) if "CLD" in f[1] or "RESUMEN" in f[1]] == []
    kept = [f for f in _pdf_findings(text.replace("RESUMEN", "Crecimiento")) if "CLD" in f[1]]
    assert [code for code, _message in kept] == ["abbreviation-redefined"]


def test_what_g14_reads_of_an_abstract_no_heading_names_is_as_design_md_says(
    tmp_path: Path,
) -> None:
    """Known gaps: a PDF with neither keywords nor an Introduction's heading, a LaTeX title
    whose next title is not the Introduction's, or with a bold line before that, and a bold
    line in Markdown open no Abstract."""
    defined = "The reporting odds ratio (ROR) was read, and the ROR rose."
    pdf = f"{defined}\n\n# Results\n\n{defined}\n"
    assert [code for code, _said in _pdf_findings(pdf)] == ["abbreviation-redefined"]
    for after in ("", "\\section{Background}", "\\textbf{Background}",
                  "\\textbf{The dunes held.}\n\n\\section{Introduction}", "\\input{main-text}"):
        (tmp_path / "main-text.tex").write_text("The dunes held.\n", encoding="utf-8")
        body = f"\\textbf{{Abstract}}\n\n{defined}\n\n{after}\n\n{defined}\n"
        assert _latex_findings(tmp_path, body) == [("redefined", "ROR")], after
    from manuscript_guard.gates.language import _judge, _Known

    read = _file(0, Path("main.md"), f"**Abstract**\n\n{defined}\n\n# Methods\n\n{defined}\n",
                 [], False)  # fmt: skip
    report = _judge([read], _Known(frozenset(), frozenset()), Path("."))
    assert [f.code for f in report.findings] == ["abbreviation-redefined"]


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("It is open under a Creative Commons Attribution License (CC BY).", []),
        ("It is open under a Creative Commons licence [CC BY-NC-ND].", []),
        # Another definition, a use elsewhere and another bracket: as before (round 4 of #879).
        ("The quick check (CC) was read.", ["unused"]),
        ("The correlation coefficient (CC) was read. It is under a Creative Commons Attribution "
         "licence (CC BY).", ["redefined", "unused"]),
        ("The score of completeness of 0 (CC0) was reached, and CC0 held.", []),
    ],
)
def test_a_licence_s_code_in_a_bracket_is_not_unused(
    project: Path, text: str, said: list[str]
) -> None:
    """Basile, 2026-11-30, "Build the safe form"."""
    report = written(project, f"# Methods\n\n{text}\n")
    assert [f.code.removeprefix("abbreviation-") for f in report.findings
            if f.code != "abbreviation-undefined"] == said, found(report)


def test_an_abbreviation_never_defined_is_reported_once(project: Path) -> None:
    report = written(
        project,
        "# Methods\n\nThe ROR was computed. The ROR compares groups. A raised ROR is a "
        "signal.\n",
    )
    assert codes(report) == {"abbreviation-undefined"}
    (finding,) = report.findings
    assert "3 times" in finding.message, "one finding for the abbreviation, with its count"
    assert finding.line == 3
    assert "known_abbreviations" in finding.hint


def test_the_main_text_does_not_inherit_from_the_abstract(project: Path) -> None:
    report = written(
        project,
        "# Abstract\n\nThe reporting odds ratio (ROR) was raised; the ROR is not a risk.\n\n"
        "# Methods\n\nThe ROR was computed for each drug.\n",
    )
    (message,) = found(report, "abbreviation-undefined")
    assert "main text" in message
    assert "abstract defines it" in message


def test_the_abstract_does_not_inherit_from_the_main_text(project: Path) -> None:
    report = written(
        project,
        "# Abstract\n\nThe ROR was raised.\n\n"
        "# Methods\n\nThe reporting odds ratio (ROR) was computed. The ROR compares groups.\n",
    )
    (message,) = found(report, "abbreviation-undefined")
    assert "in the abstract" in message


def test_a_subsection_of_the_abstract_is_the_abstract(project: Path) -> None:
    """A structured abstract written with headings is still read apart."""
    report = written(
        project,
        "# Abstract\n\n## Results\n\nThe ROR was raised.\n\n"
        "# Methods\n\nThe reporting odds ratio (ROR) was computed. The ROR compares groups.\n",
    )
    assert "in the abstract" in " ".join(found(report, "abbreviation-undefined"))


def test_a_supplement_is_held_to_its_own_abbreviations(project: Path) -> None:
    report = written(
        project,
        f"# Methods\n\n{PLAIN}\n",
        supplement="# Supplementary methods\n\nThe PRR was computed as a check.\n",
    )
    (message,) = found(report, "abbreviation-undefined")
    assert "PRR" in message and "supplement" in message


# ---------------------------------------------------------------- what counts as a definition


@pytest.mark.parametrize(
    "definition",
    [
        "The reporting odds ratio (ROR) was computed.",
        "The ROR (reporting odds ratio) was computed.",
        "The ROR (the reporting odds ratio) was computed.",
        "The reporting odds ratio (ROR; a measure of disproportionality) was computed.",
        "The reporting odds ratio (*ROR*) was computed.",
        "The reporting odds\nratio (ROR) was computed.",
        "Reporting Odds Ratio (ROR) was computed.",
    ],
)
def test_both_orders_of_a_definition_are_read(project: Path, definition: str) -> None:
    report = written(project, f"# Methods\n\n{definition} The ROR compares groups.\n")
    assert not report.findings, found(report)


def test_a_definition_in_square_brackets_is_read(project: Path) -> None:
    """The form a journal uses inside a parenthesis, where round brackets would nest."""
    configured(project, language={"known_abbreviations": []})
    report = written(
        project,
        "# Results\n\nThe risk was lower with treatment (hazard ratio [HR], 0.75; 95% "
        "confidence interval [CI], 0.60 to 0.94). The HR was stable and the CI was narrow.\n",
    )
    assert not report.findings, found(report)


@pytest.mark.parametrize(
    "definition",
    [
        # An exercise physiology preprint of the real-paper corpus.
        "We measured endurance (i.e. time to task failure; TTF) in all.",
        "We measured endurance (that is, time to task failure, TTF) in all.",
        "We measured endurance [i.e. time to task failure; TTF] in all.",
        "We measured endurance (i.e. time to task failure; *TTF*) in all.",
    ],
)
def test_a_short_form_closing_a_bracket_after_a_separator_is_defined(
    project: Path, definition: str
) -> None:
    report = written(project, f"# Methods\n\n{definition} The TTF was long.\n")
    assert not report.findings, found(report)


@pytest.mark.parametrize(
    "dash",
    [" - ", " \N{EN DASH} ", " \N{EM DASH} ",
     # Pandoc's smart dashes as typed, and a no-break space before the dash, as Word keeps
     # a dash on the line of the word before it.
     " -- ", " --- ", "\N{NO-BREAK SPACE}\N{EN DASH} ", "\N{NO-BREAK SPACE}- "],
)  # fmt: skip
def test_a_short_form_after_a_spaced_dash_is_defined(project: Path, dash: str) -> None:
    """An agricultural-policy preprint of the real-paper corpus: "the Basic Income Support
    for Sustainability - BISS", with no bracket."""
    report = written(
        project,
        f"# Methods\n\nFarmers received the Basic Income Support for Sustainability{dash}"
        "BISS, from the state. The BISS was paid.\n",
    )
    assert not report.findings, found(report)


@pytest.mark.parametrize(
    "value",
    [", 1.52 (95% CI 1.1-2.0)", ": 1.52 (95% CI 1.1-2.0)",
     " (95% CI 1.1\N{EN DASH}2.0) 1.52", "\N{NO-BREAK SPACE}1.52 (95% CI 1.1-2.0)"],
)  # fmt: skip
def test_a_short_form_after_a_dash_with_a_comma_and_a_number_is_a_statistic(
    project: Path, value: str
) -> None:
    """Rounds 1 and 2 of #623: "older people - OR, 1.52" was read as a second definition of
    OR, as "older people", where it gives the odds ratio's value; so were the value after a
    colon, after an interval in brackets and after a no-break space."""
    configured(project, language={"known_abbreviations": ["CI"]})
    report = written(
        project,
        "# Results\n\nThe odds ratio (OR) was computed. The risk was higher in older people "
        "\N{EN DASH} OR" + value + ".\n",
    )
    assert not report.findings, found(report)


def test_a_short_form_after_a_dash_and_a_comma_before_words_is_defined(project: Path) -> None:
    report = written(
        project,
        "# Methods\n\nFarmers joined the Basic Payment Scheme \N{EN DASH} BPS, which pays "
        "farmers. The BPS was paid.\n",
    )
    assert not report.findings, found(report)


@pytest.mark.parametrize(
    "ending",
    [". It pays farmers.", "; it pays farmers.", ") to pay farmers.", "] to pay farmers.",
     ", which pays farmers.", ",\nwhich pays farmers.", "**. It pays farmers.",
     "\N{RIGHT DOUBLE QUOTATION MARK}, which pays farmers.", "\n\nIt pays farmers.", "",
     # Round 1 of #643: a citation passed over, a colon and a word, a closing spaced dash,
     # and a hard line break, a backslash or two spaces.
     " [@smith2020]. It pays farmers.", " [@smith2020; @jones2021]. It pays farmers.",
     " [12]. It pays farmers.", " [1, 3\N{EN DASH}5]; it pays farmers.", "^3^. It pays farmers.",
     ": farmers received it.", " \N{EN DASH} which pays farmers \N{EN DASH} began.",
     "\\\nIt pays farmers.", "  \nIt pays farmers."],
)  # fmt: skip
def test_a_dash_defines_where_its_short_form_ends_the_clause(project: Path, ending: str) -> None:
    """The author's decision of 2026-11-12: a dash defines where the short form is followed
    by a stop, a semicolon, a closing bracket, a comma or a colon and a word, a closing dash,
    a hard line break, or the end of its paragraph, a closing quote or emphasis mark and a
    citation between them allowed."""
    opening = {")": "(", "]": "[", "*": "**", "\N{RIGHT DOUBLE QUOTATION MARK}":
               "\N{LEFT DOUBLE QUOTATION MARK}"}.get(ending[:1], "")  # fmt: skip
    report = written(
        project,
        f"# Methods\n\nFarmers joined {opening}the Basic Payment Scheme \N{EN DASH} BPS"
        f"{ending}\n\n# Results\n\nThe BPS was paid.\n",
    )
    assert not report.findings, found(report)


@pytest.mark.parametrize(
    ("value", "reported"),
    # The final check of #623 (an agricultural-policy preprint of the real-paper corpus
    # led there): an interval in square brackets before the value, "≈", "of", and the
    # value on the next line of the paragraph; a decimal point, a colon and a number, and a
    # bracket of numbers before a number.
    [(" [95% CI 1.1\N{EN DASH}2.0] 1.52", set()), (" \N{ALMOST EQUAL TO} 1.52", set()),
     (" of 1.52", set()), ("\n1.52", set()), (" .52", set()), (": 1.52", set()),
     (" [2] 1.52", set()),
     # Round 2 of #643: a value bound to the results where the number would be, after a
     # space, a colon, a comma, a closing dash or a line break, the binding blanked to two
     # spaces before the line's end; and a number after a closing dash.
     (" {{results.or}}", set()), (": {{results.or}}", set()), (", {{results.or}}", set()),
     (" \N{EN DASH} {{results.or}}", set()), ("\n{{results.or}}", set()),
     (" {{results.or}}\n", set()), (" \N{EN DASH} 1.52", set()),
     # A limit written down in DESIGN.md's Known gaps (rounds 1 and 2 of #643): a comma or
     # a colon and a letter, and a semicolon, end the clause, so these are read as a second
     # definition.
     (", p < 0.001", {"abbreviation-redefined", "abbreviation-unused"}),
     (": p < 0.001", {"abbreviation-redefined", "abbreviation-unused"}),
     ("; 95% CI 1.1\N{EN DASH}2.0", {"abbreviation-redefined", "abbreviation-unused"})],
)  # fmt: skip
def test_a_statistic_after_a_dash_defines_nothing_whatever_its_shape(
    project: Path, value: str, reported: set[str]
) -> None:
    configured(project, language={"known_abbreviations": ["CI"]})
    report = written(
        project,
        "# Results\n\nThe odds ratio (OR) was computed. The risk was higher in older people "
        "\N{EN DASH} OR" + value + " in all.\n",
    )
    assert codes(report) == reported, found(report)


@pytest.mark.parametrize(
    "written_as",
    ["the Basic Payment Scheme \N{EN DASH} BPS was introduced in 2015.",
     "the Basic Payment Scheme \N{EN DASH} BPS\nwas introduced in 2015.",
     "the Basic Payment Scheme \N{EN DASH} BPS \nwas introduced in 2015.",
     # A citation with words in it, a locator or a prefix, is words of the sentence.
     "the Basic Payment Scheme \N{EN DASH} BPS [@ec2013, p. 3].",
     "the Basic Payment Scheme \N{EN DASH} BPS [see @ec2013].",
     "> - A\n> # Note\n> some prose\n> 2020) the Basic Payment Scheme \N{EN DASH} BPS\n> - y"],
)  # fmt: skip
def test_a_dash_definition_that_does_not_end_its_clause_defines_nothing(written_as: str) -> None:
    """A limit written down in DESIGN.md's Known gaps: a short form after a dash with more
    after it than the end of its clause is not read as defined there."""
    read = _file(0, Path("main.md"), f"# Methods\n\n{written_as}\n", [], False)
    assert "BPS" not in [short for _at, short, _long in read.definitions]


@pytest.mark.parametrize(
    "written_as",
    ["the Basic Payment Scheme \N{EN DASH} BPS",
     "| Scheme | n |\n|---|---|\n| the Basic Payment Scheme \N{EN DASH} BPS | 3 |",
     "- the Basic Payment Scheme \N{EN DASH} BPS\n- the Common Agricultural Policy",
     "1. the Basic Payment Scheme \N{EN DASH} BPS\n2. the Common Agricultural Policy",
     "> - the Basic Payment Scheme \N{EN DASH} BPS\n> - the Common Agricultural Policy",
     "- the Basic Payment Scheme \N{EN DASH} BPS [@ec2013]\n- the Common Agricultural Policy"],
)  # fmt: skip
def test_a_dash_defines_at_the_end_of_the_text_a_cell_or_a_list_item(written_as: str) -> None:
    """Round 1 of #643: the end of the text, a table cell's bar and the end of a list item's
    line each end the clause, as the end of a paragraph does."""
    read = _file(0, Path("main.md"), written_as, [], False)
    assert "BPS" in [short for _at, short, _long in read.definitions]


@pytest.mark.parametrize("heading", ["# Methods", "# Abbreviations"])
def test_a_list_written_long_form_first_defines_each_entry(project: Path, heading: str) -> None:
    """Round 1 of #643: in a tight list every item but the last is followed by the next
    item's line, and none of them defined, outside a glossary's heading or under one."""
    report = written(
        project,
        f"{heading}\n\n- Basic Payment Scheme \N{EN DASH} BPS\n- Common Agricultural Policy "
        "\N{EN DASH} CAP\n- Single Area Payment Scheme \N{EN DASH} SAPS\n\n# Results\n\n"
        "The BPS, the CAP and the SAPS were paid.\n",
    )
    assert not report.findings, found(report)


def test_a_dash_defines_in_latex_before_a_citation_in_a_list_and_at_a_line_break(
    tmp_path: Path,
) -> None:
    """Round 1 of #643: LaTeX's `~\\cite{}` is blanked, `\\item` opens a list item's line and
    `\\\\` is left as two spaces before the line's end. A citation with a locator leaves its
    words, a limit written down in DESIGN.md's Known gaps."""
    (tmp_path / "main.tex").write_text(
        "\\documentclass{article}\n\\begin{document}\n\\section{Methods}\n"
        "the Basic Payment Scheme -- BPS~\\cite{ec2013}. It pays.\n\n"
        "\\begin{itemize}\n\\item the Common Agricultural Policy -- CAP\n"
        "\\item the Single Area Payment Scheme -- SAPS\n\\end{itemize}\n\n"
        "the Young Farmer Scheme -- YFS\\\\\nIt pays.\n\n"
        "the Less Favoured Area -- LFA~\\citep[p.~3]{ec2013}. It pays.\n"
        "\\end{document}\n",
        encoding="utf-8",
    )
    defined = {short for read in _latex_read(tmp_path, None)
               for _at, short, _long in read.definitions}  # fmt: skip
    assert {"BPS", "CAP", "SAPS", "YFS"} <= defined, defined
    assert "LFA" not in defined


@pytest.mark.parametrize(
    ("bound", "longs"),
    [(" \\mg{results.or}", ["odds ratio"]),
     # Round 1 of #662: a tie before the binding is a space, and an anchor prints nothing,
     # so the definition after it stands.
     ("~\\mg{results.or}", ["odds ratio"])],
)  # fmt: skip
def test_a_value_bound_after_a_dash_in_latex_is_a_statistic(
    tmp_path: Path, bound: str, longs: list[str]
) -> None:
    """Round 2 of #643: `\\mg{results.or}` after the short form is blanked as a binding is,
    and gives the odds ratio's value, as a number would."""
    (tmp_path / "main.tex").write_text(
        "\\documentclass{article}\n\\begin{document}\n\\section{Results}\n"
        "The odds ratio (OR) was computed. The risk was higher in older people -- OR"
        f"{bound}. It held.\n\\end{{document}}\n",
        encoding="utf-8",
    )
    read = [long for read in _latex_read(tmp_path, None)
            for _at, short, long in read.definitions if short == "OR"]  # fmt: skip
    assert read == longs, read


def test_an_anchor_after_a_dash_s_short_form_leaves_its_definition_standing(
    tmp_path: Path,
) -> None:
    """Round 1 of #662: `\\mg{method.odds}` prints nothing, so it is no value, and the short
    form before it ends its clause at the stop."""
    (tmp_path / "main.tex").write_text(
        "\\documentclass{article}\n\\begin{document}\n\\section{Methods}\n"
        "Farmers were paid under the Basic Payment Scheme -- BPS \\mg{method.payments}. It "
        "held.\n\\end{document}\n",
        encoding="utf-8",
    )
    assert "BPS" in [short for read in _latex_read(tmp_path, None)
                     for _at, short, _long in read.definitions]  # fmt: skip


@pytest.mark.parametrize(
    ("written_as", "short"),
    [
        # A lazy continuation, unindented, in an item above.
        ("- the Farming Fund\nstill paid\n- the Woodland Grant Scheme \N{EN DASH} WGS\n- the "
         "Woodland Fund", "WGS"),
        # A list straight under a lead-in line: the next item is of the same kind, or the
        # list opens under a line ending in a colon.
        ("The schemes were:\n- Basic Payment Scheme \N{EN DASH} BPS\n- Common Agricultural "
         "Policy \N{EN DASH} CAP", "BPS"),
        # Round 2 of #662: the same with another marker, a next item opening with a digit,
        # and in a block quote; and an item long past the lookback.
        *((f"The schemes were:\n{one} Basic Payment Scheme \N{EN DASH} BPS\n{two} Common "
           "Agricultural Policy \N{EN DASH} CAP", "BPS")
          for one, two in (("*", "*"), ("1.", "2."), ("1)", "2)"))),
        ("The schemes were:\n- Basic Payment Scheme \N{EN DASH} BPS\n- 2015 reform of the CAP",
         "BPS"),
        ("> The schemes were:\n> - Basic Payment Scheme \N{EN DASH} BPS\n> - Common "
         "Agricultural Policy \N{EN DASH} CAP", "BPS"),
        ("1. the Farming Fund\n" + "still paid\n" * 250 + "2. the Woodland Grant Scheme "
         "\N{EN DASH} WGS\n* the Woodland Fund", "WGS"),
        ("Rates peaked in:\n2020) in older people \N{EN DASH} OR\n- 1.52 in all.", "OR"),  # a gap
        # A binding that prints no value: an anchor, and a pointer.
        ("Farmers were paid under the Basic Payment Scheme \N{EN DASH} BPS "
         "{{method.payments}}.", "BPS"),
        ("Farmers were paid under the Basic Payment Scheme \N{EN DASH} BPS "
         "{{ref.table.payments}}.", "BPS"),
    ],
)
def test_a_dash_defines_under_a_lazy_line_a_lead_in_or_before_a_binding_of_no_value(
    written_as: str, short: str
) -> None:
    """Round 1 of #662: each of these defined before #662, and must still."""
    read = _file(0, Path("main.md"), f"# Methods\n\n{written_as}\n", [], False)
    assert short in [found for _at, found, _long in read.definitions]


def test_a_closing_dash_before_a_bracket_defines_nothing() -> None:
    """A limit written down in DESIGN.md's Known gaps (round 1 of #662): after a closing dash
    a word is asked for, as after a comma, so a bracket there ends no clause."""
    read = _file(0, Path("main.md"), "# Methods\n\nThe Basic Payment Scheme \N{EN DASH} BPS "
                 "\N{EN DASH} (2015 onwards) replaced it.\n", [], False)  # fmt: skip
    assert "BPS" not in [short for _at, short, _long in read.definitions]


@pytest.mark.parametrize(
    "written_as",
    [
        # A list item hard-wrapped, its next line indented or not.
        "- the risk was higher in older people \N{EN DASH} OR\n  1.52 in all.",
        "- the risk was higher in older people \N{EN DASH} OR\n1.52 in all.",
        # A line in the middle of a paragraph that opens as a list item would.
        "Rates rose until\n2020) in older people \N{EN DASH} OR\n- 1.52 in all.",
        "Rates rose in group\n3. in older people \N{EN DASH} OR\n- 1.52 in all.",
        ">  Rates rose until\n> 2020) in older people \N{EN DASH} OR\n> - 1.52",
    ],
)
def test_a_list_item_goes_on_past_its_line_into_its_continuation(written_as: str) -> None:
    """Round 2 of #643: a list item ends where its line ends only when the next line is no
    continuation of it, and a prose line that opens "2020) " or "3. " is no list item."""
    read = _file(0, Path("main.md"), f"# Results\n\n{written_as}\n", [], False)
    assert "OR" not in [short for _at, short, _long in read.definitions]


def test_a_nested_or_continued_list_item_still_ends_at_its_line() -> None:
    """The items around a nested list, and an item after one with a continuation line,
    end where their lines do."""
    text = ("- the Basic Payment Scheme \N{EN DASH} BPS\n  - the Single Area Payment "
            "\N{EN DASH} SAP\n- the Common Agricultural Policy \N{EN DASH} CAP\n  still paid\n"
            "- the Young Farmer Scheme \N{EN DASH} YFS\n- the Area Payment")  # fmt: skip
    read = _file(0, Path("main.md"), f"# Methods\n\n{text}\n", [], False)
    assert [short for _at, short, _long in read.definitions] == ["BPS", "SAP", "YFS"]


def test_a_dash_short_form_with_words_after_it_is_reported_undefined(project: Path) -> None:
    report = written(
        project,
        "# Methods\n\nThe Basic Payment Scheme \N{EN DASH} BPS was introduced. The BPS "
        "was paid.\n",
    )
    assert codes(report) == {"abbreviation-undefined"}, found(report)


@pytest.mark.parametrize(
    "sentence",
    [
        # The letters of the short form are not before the separator.
        "Signals were sought (see the appendix; PRR) in all. The PRR was raised.",
        # A dash with no space, a hyphenated word; and a statistic after a dash.
        "Signals were sought by proportional reporting-PRR in all. The PRR was raised.",
        "The proportional reporting ratio fell \N{EN DASH} PRR 0.75 in all. The PRR was "
        "raised.",
        # Limits written down in DESIGN.md's Known gaps: the short form before the dash, and
        # a short form in the middle of a bracket.
        "The PRR \N{EN DASH} proportional reporting ratio \N{EN DASH} was sought. The PRR "
        "was raised.",
        "Signals were sought (as before, PRR, i.e. proportional reporting ratio). The PRR "
        "was raised.",
    ],
)
def test_a_bracket_s_end_or_a_dash_defines_only_by_the_letter_rule(
    project: Path, sentence: str
) -> None:
    report = written(project, f"# Methods\n\n{sentence}\n")
    assert codes(report) == {"abbreviation-undefined"}, found(report)
    assert all(f.message.startswith("PRR") for f in report.findings), found(report)


def test_markup_and_punctuation_are_no_part_of_a_long_form(project: Path) -> None:
    """An emphasised first definition and a plain second one are one meaning, and the hint
    quotes the words without their asterisks."""
    report = written(
        project,
        "# Methods\n\nThe *reporting odds ratio* (ROR) was computed. The ROR compares "
        "groups.\n\n# Discussion\n\nThe reporting odds ratio, (ROR) was raised.\n",
    )
    (message,) = found(report, "abbreviation-redefined")
    assert "defined again" in message, "not two meanings"
    unused = written(project, "# Methods\n\nThe **reporting odds ratio** (ROR) was computed.\n")
    (finding,) = unused.findings
    assert "'reporting odds ratio'" in finding.hint


def test_a_short_form_does_not_define_itself_through_its_plural(project: Path) -> None:
    report = written(
        project,
        "# Methods\n\nAssociations were expressed as ORs (OR, 95% CI). The OR was raised.\n",
    )
    assert codes(report) == {"abbreviation-undefined"}, found(report)


@pytest.mark.parametrize(
    ("definition", "use"),
    [
        ("Monoclonal antibodies (mAbs) were used.", "Each mAb was tested."),
        ("Monoclonal antibodies (mAbs) were used.", "The mAbs were tested."),
        ("A monoclonal antibody (mAb) was used.", "Two mAbs were tested."),
    ],
)
def test_a_plural_in_lower_case_is_the_singular_s(project: Path, definition: str, use: str) -> None:
    report = written(project, f"# Methods\n\n{definition} {use}\n")
    assert not report.findings, found(report)


def test_neither_a_bracket_nor_a_long_form_crosses_a_blank_line(project: Path) -> None:
    """Two paragraphs are two thoughts: a long form ending one does not define the bracket
    opening the next, and a bracket left open does not close in the next."""
    apart = written(
        project,
        "# Methods\n\nWe computed the reporting odds ratio\n\n(ROR) in each stratum. The ROR "
        "was raised.\n",
    )
    assert codes(apart) == {"abbreviation-undefined"}, found(apart)
    for opened, closed in ("()", "[]"):
        open_bracket = written(
            project,
            f"# Methods\n\nThe reporting odds ratio {opened}ROR;\n\nsee below{closed} was "
            "raised. The ROR was raised.\n",
        )
        assert codes(open_bracket) == {"abbreviation-undefined"}, found(open_bracket)


def test_definitions_are_read_in_the_order_they_stand(project: Path) -> None:
    """Square brackets are found in a second pass, and the first definition is still the
    one that stands first."""
    report = written(
        project,
        "# Results\n\nThe hazard ratio [HR] was 0.75. The HR was stable.\n\n# Discussion\n\n"
        "The hazard ratio (HR) fell.\n",
    )
    (finding,) = report.findings
    assert finding.code == "abbreviation-redefined"
    assert finding.line == 7
    assert "manuscript/main.md:3" in finding.message


def test_used_before_defined_names_the_first_use_and_the_first_definition(
    project: Path,
) -> None:
    report = written(
        project,
        "# Methods\n\nThe ROR was computed.\n\nThe ROR compares groups.\n\nThe reporting odds "
        "ratio (ROR) is a ratio. The ROR was raised.\n\nThe reporting odds ratio (ROR) fell.\n",
    )
    early = next(f for f in report.findings if f.code == "abbreviation-used-before-defined")
    assert early.line == 3
    assert "manuscript/main.md:7" in early.message


def test_a_lower_case_s_is_the_plural_s_only_after_a_plural_long_form() -> None:
    from manuscript_guard.gates.language import _stem

    assert _stem("scFvs", "single-chain variable fragments") == "scFv"
    assert _stem("scFvs", "single-chain variable fragment") == "scFvs"
    assert _stem("RORs", "reporting odds ratio") == "ROR", "after a capital it always is"


def test_a_plural_definition_defines_the_singular(project: Path) -> None:
    report = written(
        project,
        "# Methods\n\nIndividual case safety reports (ICSRs) were extracted. Each ICSR "
        "names a drug, and ICSRs naming several were counted once.\n",
    )
    assert not report.findings, found(report)


def test_a_hyphenated_use_is_a_use(project: Path) -> None:
    report = written(
        project,
        "# Methods\n\nThe reporting odds ratio (ROR) was computed. ROR-based signals were "
        "listed.\n",
    )
    assert not report.findings, found(report)


@pytest.mark.parametrize(
    ("sentence", "named"),
    [
        ("Samples were analysed by LC-MS.", "LC-MS"),
        ("Clusters were drawn with t-SNE.", "t-SNE"),
        ("In the KEYNOTE-189 trial, survival was longer.", "KEYNOTE-189"),
        ("Levels of 25-OH-D were measured.", "25-OH-D"),
        ("ROR-based signals were listed.", "ROR"),
        ("Non-ROR signals were listed.", "ROR"),
    ],
)
def test_a_hyphenated_abbreviation_is_reported_whole(
    project: Path, sentence: str, named: str
) -> None:
    """Under the name its definition would use, and once: not `LC` and `MS`. An ordinary
    word joined to it is not part of the name."""
    report = written(project, f"# Methods\n\n{sentence}\n")
    (message,) = found(report, "abbreviation-undefined")
    assert message.split()[0] == named


def test_a_hyphenated_abbreviation_defined_whole_is_used_whole(project: Path) -> None:
    report = written(
        project,
        "# Methods\n\nLiquid chromatography-mass spectrometry (LC-MS) was used. LC-MS runs "
        "took an hour.\n",
    )
    assert not report.findings, found(report)


@pytest.mark.parametrize(
    "text",
    ["The *Licence avec Accès Santé* (L.AS) admits students, and L.AS students were "
     "eligible.",
     "The L.AS (Licence avec Accès Santé) admits students; L.AS students were eligible.",
     "# Abbreviations\n\n- **L.AS**: Licence avec Accès Santé\n\n# Methods\n\nL.AS students "
     "were eligible."],
    ids=["short form in the bracket", "long form in the bracket", "a glossary's entry"],
)  # fmt: skip
def test_a_short_form_a_stop_joins_is_defined_and_used_whole(project: Path, text: str) -> None:
    """The author's paper defines "Licence avec Accès Santé (L.AS)" and uses L.AS eight
    times: read at its stop, it was `AS`, used and never defined. A stop between two parts of
    a word joins them as a hyphen does."""
    report = written(project, f"# Methods\n\n{text}\n")
    assert not report.findings, found(report)


@pytest.mark.parametrize(
    ("sentence", "named"),
    [("Students of L.AS were eligible.", "L.AS"),
     ("The score rose in the KAP.The rest fell.", "KAP"),
     ("The U.S. and the U.K. data, i.e. the KAP cohort.", "KAP"),
     ("The rule follows the GDPR.12 here.", "GDPR"),
     ("The rule follows the GDPR.\N{SUPERSCRIPT ONE}\N{SUPERSCRIPT TWO} here.", "GDPR"),
     ("They were sent to the ICU.A total of 40 came back.", "ICU")],
    ids=["undefined, whole", "a sentence typed on", "initials of a country",
         "a reference number after the stop", "a superscript number after the stop",
         "a sentence typed on that opens with A"],
)  # fmt: skip
def test_a_word_with_a_stop_is_read_by_its_parts(
    project: Path, sentence: str, named: str
) -> None:
    """An undefined short form a stop joins is reported whole, as a hyphenated one is; a
    sentence typed on with no space after an abbreviation leaves the abbreviation alone;
    and "U.S." is no abbreviation, its letters one to a part. A stop before a number joins
    nothing: "GDPR.12" is GDPR with a reference number typed on (round 1 of #612)."""
    report = written(project, f"# Methods\n\n{sentence}\n")
    (message,) = found(report, "abbreviation-undefined")
    assert message.split()[0] == named


@pytest.mark.parametrize(
    "text",
    ["The score rose.ROR (reporting odds ratio) was high. The ROR fell.",
     "Severe acute respiratory syndrome coronavirus 2 (SARS-CoV-2) and SARS-CoV-2.B.1.1.7 "
     "spread.",
     "BA.1 and BA.2 spread."],
    ids=["a definition after a sentence typed on", "a lineage after a defined name",
         "a lineage's number after its stop"],
)  # fmt: skip
def test_a_stop_before_a_number_or_a_definition_reads_as_on_main(
    project: Path, text: str
) -> None:
    """A stop joins two parts only where a letter follows it, and a short form before a
    bracket that defines nothing with a stop in it is tried again from its last stop
    (round 1 of #612): ROR is defined, SARS-CoV-2 is used, and BA is one abbreviation."""
    report = written(project, f"# Methods\n\n{text}\n")
    said = [f.message.split()[0] for f in report.findings]
    assert said == (["BA"] if text.startswith("BA") else []), found(report)


@pytest.mark.parametrize(
    "text",
    [
        "RNA sequencing (RNA-seq) libraries were prepared; RNA-seq reads were aligned.",
        "Non-high-density lipoprotein cholesterol (non-HDL-C) was the outcome. Mean "
        "non-HDL-C fell.",
        "Chromatin immunoprecipitation sequencing (ChIP-seq) was done. ChIP-seq peaks were "
        "called.",
        "Anti-factor Xa activity (anti-FXa) was measured. The anti-FXa level rose.",
    ],
)
def test_a_name_that_holds_an_ordinary_word_is_still_one_name(project: Path, text: str) -> None:
    """Looked for whole before the word is split at `seq` or `non`. Split first, the
    definition was reported as unused and its capitals as undefined."""
    report = written(project, f"# Methods\n\n{text}\n")
    assert not report.findings, found(report)


@pytest.mark.parametrize(
    "text",
    [
        "Non-high-density lipoprotein cholesterol (non-HDL-C) was the outcome. Mean "
        "non-HDL-C fell. Non-HDL-C was lower in women.",
        "Anti-factor Xa activity (anti-FXa) was measured. The anti-FXa level rose. Anti-FXa "
        "activity was stable.",
        "We measured non-high-density lipoprotein cholesterol (non-HDL-C) and high-density "
        "lipoprotein cholesterol (HDL-C). HDL-C rose. Non-HDL-C fell.",
    ],
)
def test_a_name_takes_a_capital_at_the_start_of_a_sentence(project: Path, text: str) -> None:
    """`Non-HDL-C` is `non-HDL-C`. Matched only as written, the word was split at `Non`,
    and `HDL-C` was reported as undefined, or `non-HDL-C` as unused."""
    report = written(project, f"# Methods\n\n{text}\n")
    assert not report.findings, found(report)


def test_the_capitals_of_a_name_are_the_name(project: Path) -> None:
    """Only an ordinary word opening the name is lowered: `Rna-seq` is not `RNA-seq`."""
    report = written(
        project,
        "# Methods\n\nRNA sequencing (RNA-seq) libraries were prepared. Rna-seq reads were "
        "aligned.\n",
    )
    assert codes(report) == {"abbreviation-unused"}, found(report)


def test_a_listed_name_takes_a_capital_at_the_start_of_a_sentence(project: Path) -> None:
    """The same for a name the project lists as for one the manuscript defines."""
    text = "# Methods\n\nMean values fell. Non-HDL-C was lower in women.\n"
    (message,) = found(written(project, text))
    assert message.startswith("HDL-C is used once")
    configured(project, language={"known_abbreviations": ["non-HDL-C"]})
    assert not written(project, text).findings


def test_the_plural_of_a_name_takes_the_capital_too(project: Path) -> None:
    report = written(
        project,
        "# Methods\n\nPatients not on immune checkpoint inhibitors (non-ICI) were controls. "
        "The non-ICI group was older. Non-ICIs were excluded.\n",
    )
    assert not report.findings, found(report)


def test_a_name_inside_a_longer_word_takes_the_capital_too(project: Path) -> None:
    """Wherever in the word the name opens, not only at its head."""
    report = written(
        project,
        "# Methods\n\nNon-high-density lipoprotein cholesterol (non-HDL-C) was the outcome. "
        "Mean non-HDL-C fell. Post-Non-HDL-C values rose.\n",
    )
    assert not report.findings, found(report)


def test_a_single_letter_opening_a_name_is_not_lowered(project: Path) -> None:
    """A known gap, held so that closing it is a decision: an ordinary word has two letters
    or more, so `T-PA` opening a sentence is not `t-PA`."""
    report = written(
        project,
        "# Methods\n\nTissue plasminogen activator (t-PA) was given. The t-PA dose was fixed. "
        "T-PA was stopped early.\n",
    )
    (message,) = found(report)
    assert message.startswith("T-PA is used once")


def test_the_longest_defined_name_is_the_one_used(project: Path) -> None:
    report = written(
        project,
        "# Methods\n\nNon-high-density lipoprotein (non-HDL) and non-high-density "
        "lipoprotein cholesterol (non-HDL-C) were measured. The non-HDL fraction and "
        "non-HDL-C fell.\n",
    )
    assert not report.findings, found(report)


_RNA_SEQ = "We used RNA sequencing (RNA-seq)"


@pytest.mark.parametrize(
    ("text", "said"),
    [
        # Read whole where it opens the hyphenated word, follows an ordinary word, or
        # follows a name of two parts read whole there.
        (f"{_RNA_SEQ}. The RNA-seq-based data were read.", []),
        (f"{_RNA_SEQ}. The single-RNA-seq data were read.", []),
        (f"{_RNA_SEQ} and high-density lipoprotein cholesterol (HDL-C). The HDL-C-RNA-seq data "
         "were read.", []),
        # Not after any other part, a defined abbreviation of one part included.
        (f"{_RNA_SEQ}. The 10x-RNA-seq data were read.", [("unused", "RNA-seq")]),
        (f"{_RNA_SEQ} and the reporting odds ratio (ROR). The ROR-RNA-seq data were read.",
         [("unused", "RNA-seq")]),
        ("We used chromatin immunoprecipitation sequencing (ChIP-seq). The 10x-ChIP-seq data "
         "were read.", [("undefined", "10x-ChIP"), ("unused", "ChIP-seq")]),
        # A name with no ordinary word is read after any part.
        ("We measured high-density lipoprotein cholesterol (HDL-C). The 10x-HDL-C data were "
         "read.", []),
    ],
)  # fmt: skip
def test_a_name_with_a_word_after_its_first_part_is_read_whole_only_after_a_word(
    project: Path, text: str, said: list[tuple[str, str]]
) -> None:
    """A known gap (DESIGN.md, Known gaps, "G14 reads a definition by its shape, and an
    abbreviation by its capitals."): a defined `RNA-seq` is read whole where it opens a
    hyphenated word, after an ordinary word or after a name of two parts read whole there,
    and not after any other part, `10x-` or a defined `ROR-`; `10x-ChIP-seq` is reported as
    an undefined `10x-ChIP`; and `HDL-C`, with no ordinary word, is read after any part."""
    assert reported(project, text) == said


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("Long non-coding RNAs (lncRNAs) were read. LncRNAs rose in the second group.",
         [("undefined", "LncRNA"), ("unused", "lncRNA")]),
        ("Non-HDL-C (non-high-density lipoprotein cholesterol) was measured. The non-HDL-C "
         "rose.", [("undefined", "HDL-C"), ("unused", "Non-HDL-C")]),
        ("Tissue plasminogen activator (t-PA) was given. T-PA rose.",
         [("undefined", "T-PA"), ("unused", "t-PA")]),
        # The other side of `T-PA`: a hyphenated name whose opening word has two letters.
        ("High-sensitivity C-reactive protein (hs-CRP) was read. Hs-CRP rose.", []),
    ],
)  # fmt: skip
def test_the_capital_a_name_takes_opening_a_sentence_is_read_one_way_only(
    project: Path, text: str, said: list[tuple[str, str]]
) -> None:
    """A known gap (DESIGN.md, Known gaps, "G14 reads a definition by its shape, and an
    abbreviation by its capitals."): `LncRNAs` opening a sentence is an undefined `LncRNA`
    beside a defined `lncRNA`; a name defined with the capital opening its sentence,
    `Non-HDL-C`, is not found by its lower-case uses; and `T-PA` opening a sentence is not
    a defined `t-PA`, where `Hs-CRP` is `hs-CRP`."""
    assert reported(project, text) == said


def test_a_name_used_only_among_the_acknowledgements_is_used(project: Path) -> None:
    report = written(
        project,
        "# Methods\n\nRNA sequencing (RNA-seq) libraries were prepared.\n\n"
        "# Acknowledgements\n\nWe thank the RNA-seq core.\n",
    )
    assert not report.findings, found(report)


def test_a_subscript_exempts_the_word_it_follows_and_no_other(project: Path) -> None:
    """`CO` here is not `CO~2~`: the subscript further on belongs to another word."""
    report = written(project, "# Methods\n\nCO was measured in air, and H~2~O in water.\n")
    (message,) = found(report, "abbreviation-undefined")
    assert message.startswith("CO is used once")


def test_a_listed_name_that_holds_an_ordinary_word_is_honoured(project: Path) -> None:
    configured(
        project,
        language={"known_abbreviations": ["EMPEROR-Preserved"]},
        reporting_guideline=["DEMO-OBS", "ROBINS-Exposure"],
    )
    report = written(
        project,
        "# Methods\n\nIn EMPEROR-Preserved, events fell. We followed the ROBINS-Exposure "
        "tool.\n",
    )
    assert not report.findings, found(report)


def test_the_plural_of_a_listed_abbreviation_is_listed(project: Path) -> None:
    """Any final `s`, as for a defined one: an inhibitor class ends in a lower-case `i`."""
    text = "# Methods\n\nPARPis and SGLT2is were used, and one HDACi.\n"
    assert len(found(written(project, text), "abbreviation-undefined")) == 3
    configured(project, language={"known_abbreviations": ["PARPi", "SGLT2i", "HDACi"]})
    assert not written(project, text).findings


def test_a_defined_part_of_a_hyphenated_word_is_a_use(project: Path) -> None:
    """`ROR-PRR` with ROR defined: ROR is used, and PRR is what is missing."""
    report = written(
        project,
        "# Methods\n\nThe reporting odds ratio (ROR) was computed. ROR-PRR agreement was "
        "good.\n",
    )
    (message,) = found(report)
    assert message.startswith("PRR is used once")


def test_a_hyphenated_name_is_defined_and_used_whole(project: Path) -> None:
    report = written(
        project,
        "# Methods\n\nThe Middle East respiratory syndrome coronavirus (MERS-CoV) was the "
        "comparator. MERS-CoV reports were fewer.\n",
    )
    assert not report.findings, found(report)


def test_a_definition_in_one_file_serves_the_next(project: Path) -> None:
    """`main.md` is printed first, whatever the other files are called."""
    report = written(
        project,
        "# Methods\n\nThe reporting odds ratio (ROR) was computed.\n",
        **{"1_results": "# Results\n\nThe ROR was raised.\n"},
    )
    assert not report.findings, found(report)


def test_a_supplement_inherits_the_main_text(project: Path) -> None:
    report = written(
        project,
        "# Methods\n\nThe reporting odds ratio (ROR) was computed. The ROR compares groups.\n",
        supplement="# Supplementary methods\n\nThe ROR was recomputed by year.\n",
    )
    assert not report.findings, found(report)


@pytest.mark.parametrize(
    "aside",
    [
        "The median was raised (IQR 2.1 to 4.3) in every stratum.",
        "The ROR (see the odds ratio results) was raised.",
        "The estimate was raised (ROR) throughout.",
        "The ROR (calculated as described in the interval methods) was raised.",
    ],
)
def test_a_bracket_that_defines_nothing_is_not_a_definition(project: Path, aside: str) -> None:
    """Read as a definition, each of these would turn `undefined` into `unused` or hide it."""
    report = written(project, f"# Results\n\n{aside}\n")
    assert codes(report) == {"abbreviation-undefined"}, found(report)


def test_the_long_form_is_matched_letter_by_letter() -> None:
    assert _long_form("ROR", "we computed the reporting odds ratio") == "reporting odds ratio"
    assert _long_form("DILI", "cases of drug-induced liver injury") == "drug-induced liver injury"
    assert _long_form("ROR", "the estimate was high") is None
    assert _long_form("ROR", "the ROR") is None, "a short form does not define itself"


@pytest.mark.parametrize("value", [" = 0.41", "=0.41", " 0.41"])
def test_a_statistic_in_brackets_is_not_a_definition(project: Path, value: str) -> None:
    """A short form followed by an equals sign or a number is a statistic and defines
    nothing, though "and older adults" holds the letters of AOR in order."""
    report = written(
        project,
        "# Results\n\nThe adjusted odds ratio (AOR) was computed for each group. Use was "
        f"lower among the young and older adults (AOR{value}, 95% CI 0.22 to 0.77).\n",
    )
    assert not report.findings, found(report)


@pytest.mark.parametrize("value", [": 0.41", ":0.41", ": {{results.aor}}"])
def test_a_statistic_after_a_colon_is_read_by_its_letters_as_on_main(
    project: Path, value: str
) -> None:
    """Known gap, held where it stands: a short form followed by a colon is read by its
    letters, as any short form is, a statistic or not. "and older adults" holds A, O and R
    in order, so "(AOR: 0.41)" defines AOR a second time, as it did before, and the
    definitions are all its uses."""
    report = written(
        project,
        "# Results\n\nThe adjusted odds ratio (AOR) was computed for each group. Use was "
        f"lower among the young and older adults (AOR{value}, 95% CI 0.22 to 0.77).\n",
    )
    assert codes(report) == {"abbreviation-redefined", "abbreviation-unused"}, found(report)


@pytest.mark.parametrize(
    ("text", "long"),
    [
        ("The reporting odds ratio (ROR: 3.84, 95% CI 2.10 to 7.02) was high.",
         "reporting odds ratio"),
        ("The *reporting odds ratio* (ROR: 3.84) was high.", "reporting odds ratio"),
        ("The estimated glomerular filtration rate (eGFR: ml/min/1.73 m2) fell.",
         "estimated glomerular filtration rate"),
        ("Drug-induced liver injury (DILI: 12 cases) was rare.", "Drug-induced liver injury"),
        ("Type 2 diabetes mellitus (T2DM: 40%) was common.", "Type 2 diabetes mellitus"),
        ("Their reporting odds ratios (RORs: 3.8 and 4.1) were high.",
         "reporting odds ratios"),
        ("The reporting odds ratio (RORs: 3.8 and 4.1) was high in both.",
         "reporting odds ratio"),
        # Letters that are not one per word, read as any long form is.
        ("Creatinine clearance (CrCl: 58 mL/min) was reduced.", "Creatinine clearance"),
        ("The interquartile range (IQR: 3\N{EN DASH}7) was wide.", "interquartile range"),
        ("The Medical Dictionary for Regulatory Activities (MedDRA: 26.0) was used.",
         "Medical Dictionary for Regulatory Activities"),
        # A last word that does not hold the short form's last letter.
        ("The Hamilton Depression Rating Scale (HAM-D: 18) was high.",
         "Hamilton Depression Rating Scale"),
        ("The Charlson Comorbidity Index score (CCI: 2) was low.",
         "Charlson Comorbidity Index score"),
        ("The estimated glomerular filtration rate at baseline (eGFR: 58) was low.",
         "estimated glomerular filtration rate at baseline"),
        ("We estimated the hazard ratio for death (HR: 1.3) in each group.",
         "hazard ratio for death"),
    ],
)  # fmt: skip
def test_a_short_form_before_a_colon_defines_by_its_letters(text: str, long: str) -> None:
    """How pharmacovigilance writes a first estimate: "reporting odds ratio (ROR: 3.84)". A
    short form followed by a colon defines where its letters are found before the bracket,
    as any short form does."""
    short = re.match(r"[^\W_]+(?:-[^\W_]+)*", text[text.index("(") + 1 :])[0]
    definitions = [(found, words) for _at, found, words in _definitions(text)]
    assert definitions == [(short.removesuffix("s"), long)], definitions


@pytest.mark.parametrize(
    "text",
    [
        "Use was lower in the young and older adults (AOR = 0.41).",
        "Use was lower in the young and older adults (AOR 0.41).",
    ],
)
def test_a_statistic_after_an_equals_sign_or_a_number_defines_nothing(text: str) -> None:
    """The letters of AOR are in "and older adults" in order, which is how a definition is
    found; after an equals sign or a number the bracket is a statistic's."""
    assert _definitions(text) == []


@pytest.mark.parametrize(
    "text",
    [
        "Treatment was associated with a higher risk (HR 1.32, 95% CI 1.10 to 1.58).",
        "Treatment was associated with a higher risk (HR = 1.32, 95% CI 1.10 to 1.58).",
        "Exposure carried a reduced risk (RR 0.71).",
        "Use carried higher odds of readmission (OR 1.52).",
        "In the second cohort the odds ratio (OR 1.5) was lower.",
        "The reporting odds ratio (ROR = 3.84) was high.",
        "The reporting odds ratio (ROR 3.84) was high.",
    ],
)
def test_a_short_form_before_a_number_or_an_equals_sign_defines_nothing(text: str) -> None:
    """A statistic's bracket: "a higher risk (HR 1.32, ...)" begins with the letters of HR,
    and is no definition of it. Read as one, it was a second definition after "the hazard
    ratio (HR)", and a definition where there was none."""
    assert _definitions(text) == []


@pytest.mark.parametrize(
    ("text", "codes_found"),
    [
        ("The hazard ratio (HR) was estimated. Treatment was associated with a higher risk "
         "(HR 1.32, 95% CI 1.10 to 1.58).", set()),
        ("Treatment was associated with a higher risk (HR 1.32, 95% CI 1.10 to 1.58). The "
         "HR was stable.", {"abbreviation-undefined"}),
        ("The odds ratios (ORs) were estimated. In the second cohort the odds ratio (OR 1.5) "
         "was lower.", set()),
        ("Creatinine clearance (CrCl: 58 mL/min) was reduced. Creatinine clearance (CrCl) "
         "fell further, and CrCl was lowest at discharge.", {"abbreviation-redefined"}),
        ("The interquartile range (IQR: 3\N{EN DASH}7) was wide. The IQR was narrower "
         "later.", set()),
    ],
)  # fmt: skip
def test_what_a_statistic_s_bracket_leaves_defined(
    project: Path, text: str, codes_found: set[str]
) -> None:
    """A statistic after a number is no second definition, nor a first; a short form after a
    colon whose letters are not one per word is still a definition."""
    report = written(project, f"# Results\n\n{text}\n")
    assert codes(report) == codes_found, found(report)


@pytest.mark.parametrize(
    ("text", "short"),
    [
        ("The Hospital Anxiety and Depression Scale (French version) (HADS) was used.", "HADS"),
        ("The body mass index (in kg/m2) (BMI) was recorded.", "BMI"),
        ("Programmed cell death protein 1 (PD-1) or its ligand (PD-L1) was raised.", "PD-L1"),
    ],
)
def test_a_long_form_steps_back_past_a_bracket_it_would_open(text: str, short: str) -> None:
    """The nearest `S` of HADS is in "version", inside a bracket the long form would open:
    the bracket is passed over and the letter looked for before it, in "Scale"."""
    assert short in [found for _at, found, _long in _definitions(text)]


def test_a_statistic_in_brackets_does_not_stand_in_for_a_definition(project: Path) -> None:
    report = written(
        project,
        "# Results\n\nUse was lower among older adults (AOR 0.41). The AOR was stable.\n",
    )
    assert codes(report) == {"abbreviation-undefined"}, found(report)


@pytest.mark.parametrize(
    "text",
    [
        "A warning score was taken at entry (WSE1) and 40 (12.5%) had a second WSE (WSE2).",
        "A warning score was taken at entry (WSE1) and 40 [12.5%] had a second WSE (WSE2).",
    ],
)
def test_a_long_form_takes_no_letter_from_inside_a_bracket_it_opens(text: str) -> None:
    """The letters of `WSE2` are all there before its bracket, its `2` in a percentage and
    the rest in another short form: the long form would run into an aside."""
    assert "WSE2" not in [short for _at, short, _long in _definitions(text)]
    assert _long_form("WSE2", text[: text.rindex("(")]) is None


@pytest.mark.parametrize(
    ("text", "short", "long"),
    [
        # A short form made from another: the WSE taken after 15 minutes, the bracket it
        # closes holding the part the short form opens with.
        ("A warning score (WSE) at 15 minutes (WSE1) was taken.", "WSE1",
         "WSE) at 15 minutes"),
        # A bracket it opens and closes, its letters before it, and one its end closes,
        # opened before it, which is no part of it.
        ("The brief pain scale (Spanish version) (BPS) was used.", "BPS",
         "brief pain scale (Spanish version"),
        ("The second measure (mean arterial pressure) (MAP) was low.", "MAP",
         "mean arterial pressure"),
        # A bracket a hyphen follows, part of a word (round 1 of row 4 of window C).
        ("The terminal deoxynucleotidyl transferase (TdT)-mediated dUTP nick-end labeling "
         "(TUNEL) was used.", "TUNEL", "TdT)-mediated dUTP nick-end labeling"),
        ("Slides had a coat of (3-aminopropyl)-dimethyl-ethoxysilane (APDMES, ABCR GmbH).",
         "APDMES", "aminopropyl)-dimethyl-ethoxysilane"),
        # Round 2: a hyphen proper or a non-breaking one after the bracket, and a bracket
        # whose first item, up to a semicolon or a comma, is the part the short form opens
        # with.
        ("The terminal transferase (TdT)\N{NON-BREAKING HYPHEN}mediated uridine nick-end "
         "labelling (TUNEL) was run.", "TUNEL",
         "TdT)\N{NON-BREAKING HYPHEN}mediated uridine nick-end labelling"),
        ("The terminal transferase (TdT)\N{HYPHEN}mediated uridine nick-end labelling "
         "(TUNEL) was run.", "TUNEL", "TdT)\N{HYPHEN}mediated uridine nick-end labelling"),
        ("The scale (HADS; Zigmond and Snaith, 1983) Anxiety subscale (HADS-A) was used.",
         "HADS-A", "HADS; Zigmond and Snaith, 1983) Anxiety subscale"),
        ("The scale (HADS, 0-21) Anxiety subscale (HADS-A) was used.", "HADS-A",
         "HADS, 0-21) Anxiety subscale"),
        # A bracket it opens that the short form's bracket closes, as nested ones are.
        ("The visual analogue scale (in mm (VAS)) was used.", "VAS",
         "visual analogue scale (in mm"),
        # A whole bracket none of the letters is in.
        ("The adjusted (for sex) relative risk (aRR) was low.", "aRR",
         "adjusted (for sex) relative risk"),
    ],
)  # fmt: skip
def test_a_long_form_may_close_a_bracket_or_hold_a_whole_one(
    text: str, short: str, long: str
) -> None:
    assert (short, long) in [(found, words) for _at, found, words in _definitions(text)]


def _pdf_findings(text: str, rebuilt: bool = False) -> list[tuple[str, str]]:
    """G14's findings on `text` as a file the audit staged from a PDF: its lines as
    pdftotext reads them, or, `rebuilt`, rebuilt into paragraphs from where each word is
    set, with no display."""
    from manuscript_guard.gates.language import _judge, _Known

    file = _file(0, Path("main.md"), text, [], False, from_pdf=True,
                 displays=() if rebuilt else None)
    report = _judge([file], _Known(frozenset(), frozenset()), Path("."))
    return [(f.code, f.message) for f in report.findings]


def test_the_limits_of_a_line_s_end_in_a_pdf_are_as_design_md_says() -> None:
    """Known gaps, held where they stand: a long form whose first word a PDF breaks at a
    line's end is read from the word's second half, where it opens on the short form's first
    letter, and gives another meaning; and a short form a PDF breaks at its own hyphen is no
    use of it, its halves read as two forms never defined."""
    found = _pdf_findings("# Methods\n\nThe standardised mortality ratio (SMR) was read. The "
                          "standardi-\nsed mortality ratio (SMR) was read again.\n")
    assert ("abbreviation-redefined", "SMR is defined as 'sed mortality ratio' here and as "
            "'standardised mortality ratio' at main.md:3") in found
    found = _pdf_findings("# Methods\n\nThe Reach Effectiveness Adoption Implementation "
                          "Maintenance (RE-AIM) frame was used. The RE-\nAIM frame held.\n")
    assert [code for code, _message in found] == ["abbreviation-unused", "abbreviation-undefined"]
    # An en dash at a line's end is no break: "Kaplan\N{EN DASH}\nMeier" gives another
    # meaning than "Kaplan\N{EN DASH}Meier", as before (round 1 of #784).
    found = _pdf_findings("# Methods\n\nThe Kaplan\N{EN DASH}Meier estimator (KME) was "
                          "read. The Kaplan\N{EN DASH}\nMeier estimator (KME) was read again.\n")
    assert _meanings(found) == ["KME is defined as 'Kaplan\N{EN DASH} Meier estimator'"]


@pytest.mark.parametrize("label", ["Funding:", "Grant information:", "Acknowledgements:"])
def test_a_pdf_s_statement_under_a_plain_label_is_quiet(project: Path, label: str) -> None:
    """Basile, 2026-12-15, "Make it quiet": a PDF's text has every label, its bold lost, so a
    statement under a plain label whose name is one of the quiet statements' is quiet as a
    bold label's is in a Word paper: a funder named once with its acronym is owed no later
    use (pdf-biol-C1's NIH). So is a sentence of the text that opens on such a name and a
    colon, as Known gaps says. Only in a PDF's text rebuilt into its paragraphs (round 1 of
    #1091): read line by line, a paragraph runs from one heading to the next, and the
    statement still owes it a use, as before; so does it in a Word paper or a Markdown file;
    and a plain "Abbreviations:" opens no quiet statement."""
    text = (f"# Abstract\n\nWe read the records of the cohort in each year.\n\n{label} This "
            "work was supported by the National Institutes of Health (NIH).\n\n# Introduction"
            "\n\nThe records of the cohort were read.\n")
    unused = ["abbreviation-unused"]
    assert _pdf_findings(text, rebuilt=True) == []
    assert [code for code, _message in _pdf_findings(text)] == unused
    assert [f.code for f in written(project, text).findings] == unused
    plain = text.replace(label, "Abbreviations:")
    assert [code for code, _message in _pdf_findings(plain, rebuilt=True)] == unused
    said = (f"# Discussion\n\n{label} the National Fictional Agency (NFA) paid little.\n\n"
            "The records of the cohort were read.\n")
    assert _pdf_findings(said, rebuilt=True) == []


def _meanings(found: list[tuple[str, str]]) -> list[str]:
    """What each `abbreviation-redefined` says, up to the place it names."""
    return [message.split(";")[0].split(" here")[0] for code, message in found
            if code == "abbreviation-redefined"]  # fmt: skip


def test_a_hyphen_proper_is_a_hyphen_in_every_format() -> None:
    """Round 1 of #784: a hyphen proper and a non-breaking hyphen are read as a hyphen-minus
    is, wherever they stand: "self\N{HYPHEN}reported" and "self-reported" give one meaning
    in text from any format, and in a PDF's text a break at a hyphen proper is a break."""
    from manuscript_guard.gates.language import _judge, _Known

    typed = ("# Methods\n\nThe self\N{HYPHEN}reported fatigue scale (SFS) was read. The "
             "self-reported fatigue scale (SFS) was read again. The "
             "long\N{NON-BREAKING HYPHEN}term care unit (LCU) was read. The long-term care "
             "unit (LCU) was read again.\n")
    report = _judge([_file(0, Path("main.md"), typed, [], False)],
                    _Known(frozenset(), frozenset()), Path("."))  # fmt: skip
    found = [(f.code, f.message) for f in report.findings]
    assert _meanings(found) == ["SFS is defined again", "LCU is defined again"]
    broken = ("# Methods\n\nThe self\N{HYPHEN}reported fatigue scale (SFS) was read. The "
              "self\N{HYPHEN}\nreported fatigue scale (SFS) was read again.\n")
    assert _meanings(_pdf_findings(broken)) == ["SFS is defined again"]


def test_a_long_form_s_breaks_are_read_where_it_stands_before_its_short_form() -> None:
    """Round 1 of #784: the long form is found again where it ends before its short form's
    bracket, not where another occurrence starts nearer it: the typed "ra- tio" before
    "(ROR)" is no line's end, though the same words broken at a line's end follow."""
    found = _pdf_findings("# Methods\n\nThe reporting odds ratio (ROR) was read. The "
                          "reporting odds ra- tio (ROR) reporting odds ra-\ntio was typed.\n")
    assert _meanings(found) == ["ROR is defined as 'reporting odds ra- tio'"]
    # A long form after its short form is read in the short form's bracket, though the same
    # words, typed with no line's end, end nearer before it (round 2 of #784).
    found = _pdf_findings("# Methods\n\nThe reporting odds ra- tio was high. ROR (reporting "
                          "odds ra-\ntio) was read. The reporting odds ratio (ROR) was read "
                          "again.\n")
    assert _meanings(found) == ["ROR is defined again"]


@pytest.mark.parametrize("hyphen", ["-", "\N{HYPHEN}", "\N{SOFT HYPHEN}"])
def test_a_pdf_s_break_at_each_kind_of_hyphen_is_joined(hyphen: str) -> None:
    """Round 2 of #784: a break at a hyphen proper or a soft hyphen is joined as one at a
    hyphen-minus is, where the halves as read give another meaning."""
    found = _pdf_findings(f"# Methods\n\nThe interquartile range (IQR) was read. The inter"
                          f"{hyphen}\nquartile range (IQR) was read again.\n")
    assert _meanings(found) == ["IQR is defined again"]


def test_a_word_a_pdf_breaks_at_a_line_s_end_is_joined_only_there() -> None:
    """A long form broken inside a word at a line's end gives the same meaning in a PDF's
    text, and another where the hyphen and a space are typed in a line."""
    broken = ("# Methods\n\nThe interquartile range (IQR) was read. The inter-\nquartile range "
              "(IQR) was read again.\n")
    assert [m.split(";")[0] for code, m in _pdf_findings(broken)
            if code == "abbreviation-redefined"] == ["IQR is defined again"]  # fmt: skip
    typed = broken.replace("inter-\nquartile", "inter- quartile")
    assert [m.split(" here")[0] for code, m in _pdf_findings(typed)
            if code == "abbreviation-redefined"] == [  # fmt: skip
        "IQR is defined as 'inter- quartile range'"
    ]


@pytest.mark.parametrize(
    ("text", "short"),
    [
        # The real-paper corpus (row 4 of window C): a pair of doses, the second short form's
        # letters read back across the first's bracket.
        ("Doses rose from 20.6 mg (M1) to 21.5 mg (M2) of oil.", "M2"),
        # A short form made from a sibling, its digit in a later word: the bracket it closes
        # holds more than the part it opens with.
        ("The score was taken at entry (WSE1) and after 2 hours (WSE2).", "WSE2"),
        ("Scored at entry (WSE1) and 20 (12%) had a second WSE (WSE2).", "WSE2"),
        # A bracket closed inside the long form that holds a list or another short form.
        ("A reading of the scores (SD; Range) by school (SE) was made.", "SE"),
        ("Bound to receptors (Fc gamma Rs), or a bivalent analyte model (FcRn).", "FcRn"),
        ("A construct (KO, S199AzF)-HIS Addgene tag (S199AzF) was used.", "S199AzF"),
        # Round 2: what the bracket holds is read from where it opens.
        ("A score (the WSE) at 1 hour (WSE1) was taken.", "WSE1"),
        ("A construct (S199AzF, clone 4)-tagged protein (S199AzF) was used.", "S199AzF"),
        # Round 2: the bracket read from where it opens, before the words the long form is
        # looked for in, and a second bracket closed, though the first is the long form's.
        ("A score (the WSE) at 1 hour of the second day (WSE1) was taken.", "WSE1"),
        ("The scale ((WSE) x)-based score at 1 hour (WSE1) was taken.", "WSE1"),
    ],
)  # fmt: skip
def test_a_long_form_holding_an_unmatched_bracket_defines_nothing(text: str, short: str) -> None:
    """A long form read across a bracket it does not open is garbled, "M1) to 21.5 mg", and
    defines nothing: it gave false `abbreviation-redefined` findings in the real-paper corpus
    and no true one."""
    assert short not in [found for _at, found, _long in _definitions(text)], _definitions(text)


def test_the_limits_of_the_bracket_rules_are_as_design_md_says() -> None:
    """Known gaps, held where they stand: after a colon, a short form is read by its letters,
    a statistic or not, so words that hold them in order define it; a colon before words is
    read the same way; and a comma makes no statistic."""

    def shorts(text: str) -> list[str]:
        return [short for _at, short, _long in _definitions(text)]

    assert shorts("It was associated with a higher risk (HR: 1.32, 95% CI 1.1 to 1.6).") == ["HR"]
    assert shorts("Use was lower in the young and older adults (AOR: 0.41).") == ["AOR"]
    assert shorts("Use was lower after adjusted odds ratio analysis (AOR: 0.41).") == ["AOR"]
    assert shorts("Physical activity (PA: walking or cycling) was low.") == ["PA"]
    assert shorts("Use was lower in the young and older adults (AOR, 0.41).") == ["AOR"]
    # A whole number alone after the short form, as "(ESM 1)" is (decision 29).
    assert shorts("The reporting odds ratio (ROR 3) was high.") == ["ROR"]
    # A bracket of a single letter is a part every short form with that letter opens with,
    # so "(M) to 21.5 mg" is read as M2's long form.
    assert shorts("Doses rose from 20.6 mg (M) to 21.5 mg (M2) of oil.") == ["M2"]
    # Only a hyphen puts a bracket in a word: after an en dash or a slash it closes one the
    # long form does not open, and the long form is refused.
    assert shorts("The terminal transferase (TdT)\N{EN DASH}mediated uridine nick-end "
                  "labelling (TUNEL) was run.") == []
    assert shorts("The terminal transferase (TdT)/mediated uridine nick-end labelling "
                  "(TUNEL) was run.") == []
    # An elliptical short form made from a sibling's bracket defines nothing.
    assert shorts("The score was taken at entry (WSE1) and after 2 hours (WSE2).") == []


_UNDEFINED_ROR = [("undefined", "ROR")]


@pytest.mark.parametrize(
    ("text", "said"),
    [
        # Sentences of a shape G14 does not read.
        ("The reporting odds ratio, which we call the ROR, was high. The ROR rose.",
         _UNDEFINED_ROR),
        ("The reporting odds ratio was high; ROR stands for it. The ROR rose.", _UNDEFINED_ROR),
        ("Research and outreach programmes, or ROR, ran. The ROR rose.", _UNDEFINED_ROR),
        # The words before a short form that are read.
        ("The reporting odds ratio, known as ROR, was high. The ROR rose.", []),
        ("The reporting odds ratio, referred to as ROR, was high. The ROR rose.", []),
        ("The reporting odds ratio, called ROR, was high. The ROR rose.", []),
        ("The reporting odds ratio, hereafter ROR, was high. The ROR rose.", []),
        # A citation inside the bracket, and a semicolon or a comma.
        ("The reporting odds ratio (ROR [@fictionalClassSignal2019]) was high. The ROR rose.",
         _UNDEFINED_ROR),
        ("The reporting odds ratio (ROR; see below) was high. The ROR rose.", []),
        ("The reporting odds ratio (ROR, see below) was high. The ROR rose.", []),
        # Brackets inside brackets: the inner is read and the outer is not, and a long form
        # in the bracket that holds a bracket of its own is missed.
        ("It was high (reporting odds ratio (ROR) 3.84). The ROR rose.", []),
        ("It was the reporting odds ratio (ROR, as the proportional reporting ratio (PRR) was "
         "not used). The ROR and the PRR rose.", _UNDEFINED_ROR),
        ("The ratio was high (ROR, reporting odds ratio (crude)). The ROR rose.",
         _UNDEFINED_ROR),
        # A short form in square brackets defines, but a link's text does not, whichever
        # shape the link takes (Basile, 2026-11-28, "A link defines nothing"): to an
        # address, a reference, a collapsed one, a shortcut whose label the file defines in
        # any case, and a file; nor an image's. A bracket whose label nothing defines is
        # printed with its brackets, and defines.
        ("The reporting odds ratio [ROR] was read. The ROR rose.", []),
        ("The reporting odds ratio [ROR][ref] was read. The ROR rose.\n\n"
         "[ref]: https://example.org", _UNDEFINED_ROR),
        ("The reporting odds ratio [ROR](https://example.org) was read. The ROR rose.",
         _UNDEFINED_ROR),
        ("The reporting odds ratio [ROR][] was read. The ROR rose.\n\n"
         "[ROR]: https://example.org", _UNDEFINED_ROR),
        ("The reporting odds ratio [ROR] was read. The ROR rose.\n\n"
         "[ror]: https://example.org", _UNDEFINED_ROR),
        ("The reporting odds ratio [ROR](glossary.md) was read. The ROR rose.", _UNDEFINED_ROR),
        ("The reporting odds ratio ![ROR](x.png) was read. The ROR rose.", _UNDEFINED_ROR),
        ("The reporting odds ratio ![ROR](https://example.org/x.png) was read. The ROR rose.",
         _UNDEFINED_ROR),
        ("The reporting odds ratio [ROR][none] was read. The ROR rose.", []),
        # Nor does a span's text, whose brackets pandoc does not print either, whatever its
        # attributes (Basile, 2026-11-28, "Span defines nothing"); braces that are no
        # attributes leave a bracket pandoc prints, which defines.
        ("The reporting odds ratio [ROR]{.mark} was read. The ROR rose.", _UNDEFINED_ROR),
        ("The reporting odds ratio [ROR]{.underline} was read. The ROR rose.",
         _UNDEFINED_ROR),
        ("The reporting odds ratio [ROR]{.smallcaps} was read. The ROR rose.",
         _UNDEFINED_ROR),
        ('The reporting odds ratio [ROR]{#ror .term lang="en"} was read. The ROR rose.',
         _UNDEFINED_ROR),
        ("The reporting odds ratio [[ROR]{.mark}]{.underline} was read. The ROR rose.",
         _UNDEFINED_ROR),
        ("The reporting odds ratio [ROR]{see below} was read. The ROR rose.", []),
        # Brackets that are no link's in a long form, `[1][2]` with no label 2 defined, are
        # no link's markup (round 1 of the review); a collapsed reference whose text, across a
        # line break, the link reader misses, and whose text the file defines as a label, is.
        ("The odds ratio [1][2] (OR) was read. The OR rose.", []),
        ("The quiet [small\ndeep][] lake survey (QLS) was read. The QLS rose.\n\n"
         "[Small  Deep]: https://q.example", [("undefined", "QLS")]),
    ],
)  # fmt: skip
def test_a_definition_is_read_by_the_shapes_g14_reads_and_no_other(
    project: Path, text: str, said: list[tuple[str, str]]
) -> None:
    """A known gap (DESIGN.md, Known gaps, "G14 reads a definition by its shape, and an
    abbreviation by its capitals."): "which we call the ROR", "ROR stands for" and
    "programmes, or ROR" define nothing, where "known as", "referred to as", "called" and
    "hereafter" do; `(ROR [@key])` defines nothing, where `(ROR; ...)` and `(ROR, ...)` do;
    of brackets inside brackets the inner is read and the outer not, and a long form in the
    bracket holding a bracket is missed; and a short form in square brackets defines, where
    pandoc prints the brackets, and a link's text of any shape does not (Basile, 2026-11-28,
    "A link defines nothing"), nor a span's (Basile, 2026-11-28, "Span defines nothing")."""
    assert reported(project, text) == said


#: docx-meta-2 of the real-paper corpus, a Word paper, made fictional: two short forms its
#: glossary defines, each the text of a link the text gives after words that hold its
#: letters, one of them a link's text after another link's. Read as definitions, each was a
#: second meaning: EDIC as "emerging national ... infrastructures like", and DLS as
#: "Data4lifestudies](".
LINKED_AGAIN = (
    "# Abbreviations\n\n"
    "the European Data Infrastructure Commons (EDIC) and the Dutch Life Sciences hub (DLS) "
    "were named.\n\n"
    "# Introduction\n\n"
    "Stewards need skills to be able to interact with emerging national and international "
    "data infrastructures like [EDIC](http://www.edic-portal.example) and "
    "[Health-QX](https://www.health-qx.example).\n\n"
    "Alignment with SARF, [LQRDM](https://www.lqrdm.example/en), ZanMw, "
    "[Data4lifestudies](https://data4lifestudies.example/), "
    "[DLS](https://www.dls.example/fair-data/), [Health-QX](https://www.health-qx.example) "
    "was sought. The EDIC and the DLS met.\n"
)


def test_a_link_s_text_after_words_that_hold_its_letters_defines_nothing(project: Path) -> None:
    """Basile, 2026-11-28, "A link defines nothing": pandoc prints no brackets round a link's
    text, so the text of a link is no short form in square brackets after its long form. The
    two short forms the glossary defines, the text of links later on, are defined once, and
    each link's text is a use: nothing is said of either."""
    report = written(project, LINKED_AGAIN)
    said = [f.message for f in report.findings if f.code.startswith("abbreviation-")
            and f.message.split()[0] in ("EDIC", "DLS")]  # fmt: skip
    assert said == [], said
    read = _file(0, Path("main.md"), LINKED_AGAIN, [], False)
    assert sorted((short, long) for _at, short, long in read.definitions
                  if short in ("EDIC", "DLS")) == [
        ("DLS", "Dutch Life Sciences hub"), ("EDIC", "European Data Infrastructure Commons")]


@pytest.mark.parametrize(
    ("text", "short", "long"),
    [
        # A round bracket after a link, its long form the link's text.
        ("The [European Open Science Cloud](https://eosc.example) (EOSC) was read.", "EOSC",
         "European Open Science Cloud"),
        ("The [Northern Quiet Network][nq] (NQN) was read.\n\n[nq]: https://nq.example",
         "NQN", "Northern Quiet Network"),
        # A link's text in round brackets or before a colon, read as printed (round 1 of the
        # review): the first as before, the second a pair it was not.
        ("The reporting odds ratio ([ROR](https://x.example)) was read.", "ROR",
         "reporting odds ratio"),
        ("*Note.* [ROR](https://x.example): reporting odds ratio.", "ROR",
         "reporting odds ratio"),
        # A long form a link's text is a part of, read as pandoc prints it.
        ("The [quiet](https://q.example) lake index (QLI) was read.", "QLI",
         "quiet lake index"),
        ("The [Quiet Lake](https://q.example) Survey [QLS] was read.", "QLS",
         "Quiet Lake Survey"),
        ("Of [Qata4lifesciences](https://q.example/), [QLS] was read.", "QLS",
         "Qata4lifesciences"),
    ],
)  # fmt: skip
def test_a_definition_beside_a_link_is_read_as_pandoc_prints_it(
    text: str, short: str, long: str
) -> None:
    """A link defines nothing, but a definition after one is read (Basile, 2026-11-28): its
    long form the link's text, or words a link's text is one of, without the link's markup,
    which pandoc does not print. A long form never holds `](`."""
    read = _file(0, Path("main.md"), text, [], False)
    assert [(found, words) for _at, found, words in read.definitions] == [(short, long)]


def test_a_long_form_holding_a_link_s_markup_is_none() -> None:
    """A link whose text runs across a line break is not found as a link's text (DESIGN.md,
    Known gaps), so its markup is left in what G14 reads: a long form holding `](`, or
    `][label]` by a label the file defines, is none, rather than one pandoc never prints,
    "Qata4 lifesciences](" (Basile, 2026-11-28; round 1 of the review).
    One that closes a bracket it does not open inside it was none already (`_unmatched`)."""
    text = "Of [Qata4\nlifesciences](https://q.example/), [QLS] was read."
    read = _file(0, Path("main.md"), text, [], False)
    assert read.definitions == []
    assert _long_form("DLS", "with [Data4lifestudies]( ,") is None
    # `][label]` only where the file defines the label, in any case and its spaces run
    # together, a collapsed reference's by its text (round 1 of the review). A full
    # reference's label the file defines, which the link reader reads as a shortcut link of
    # its own, `[ref]`, is the label still where it follows the `]` that closes the text's
    # bracket, so it is not taken out, and the long form is refused (round 2).
    for written, label, defines in (("[ref]", "REF", False), ("[ref]", "other", True),
                                    ("[]", "Small  Deep", False), ("[]", "other", True)):
        text = (f"The quiet [small\ndeep]{written} lake survey (QLS) was read.\n\n"
                f"[{label}]: https://q.example")
        read = _file(0, Path("main.md"), text, [], False)
        assert bool(read.definitions) is defines, (written, label, read.definitions)
    # After a `]` that closes no bracket, escaped or with no `[` before it, `[ref]` is a
    # shortcut link, as pandoc reads it, and is taken out as one.
    from manuscript_guard.gates.language import _closes_a_bracket

    for before, closes in (("[small\ndeep]", True), ("[a [b] c]", True), ("\\[a]", False),
                           ("a]", False), ("[a\\]", False), ("[a\n\nb]", False)):
        assert _closes_a_bracket(before, len(before) - 1) is closes, before


def test_an_escaped_bracket_is_no_reference_s() -> None:
    """pandoc prints `\\[a\\]\\[ref\\]` as the text "[a][ref]", and `[ref]` after `\\]` as a
    shortcut link of its own: an escaped bracket is none of a reference's markup (round 2 of
    the review). The mask leaves the backslashes, so they are in the long form as typed."""
    from manuscript_guard.text.inline import holds_a_reference

    labels = frozenset({"ref"})
    assert holds_a_reference("quiet [a][ref] lake", labels)
    assert not holds_a_reference("quiet [a\\][ref] lake", labels)
    assert not holds_a_reference("quiet \\[a\\]\\[ref\\] lake", labels)
    assert holds_a_reference("quiet [a\\\\][ref] lake", labels)
    # A collapsed reference whose text's `[` is escaped: pandoc 3.9 prints "[Small Deep][]"
    # as typed, and no link, so the bracket's text is no label the reference is read by.
    assert not holds_a_reference("quiet \\[Small Deep][] lake", frozenset({"small deep"}))
    text = ("The quiet \\[a\\]\\[ref\\] lake survey (QLS) was read.\n\n"
            "[ref]: https://q.example")
    read = _file(0, Path("main.md"), text, [], False)
    assert [(short, long) for _at, short, long in read.definitions] == [
        ("QLS", "quiet \\[a\\]\\[ref\\] lake survey")]


def test_the_link_reader_misses_a_link_after_a_note_s_marker_and_an_escaped_bracket() -> None:
    """Two shapes the link reader reads otherwise than pandoc 3.9 (DESIGN.md, Known gaps). A
    link right after a footnote's marker is not found, so its text defines by its brackets,
    which pandoc does not print. After an escaped bracket, `\\[small deep][ref]`, pandoc
    prints "[small deep]" and a link "ref", and the link reader reads `[small deep]` as the
    text of a reference by the label ref."""
    text = ("The reporting odds ratio [^1][ROR](https://x.org) was read.\n\n"
            "[^1]: A note.")
    read = _file(0, Path("main.md"), text, [], False)
    assert [(short, long) for _at, short, long in read.definitions] == [
        ("ROR", "reporting odds ratio")]
    text = ("The quiet \\[small deep][ref] lake survey (QLS) was read.\n\n"
            "[ref]: https://q.example")
    read = _file(0, Path("main.md"), text, [], False)
    assert [(short, long) for _at, short, long in read.definitions] == [
        ("QLS", "quiet \\ small deep lake survey")]


@pytest.mark.parametrize(
    ("text", "long"),
    [
        ("The reporting odds ratio [@smith2020][ROR](https://x.org) was read. The ROR rose.",
         "reporting odds ratio ["),
        ("The reporting odds ratio [1][ROR](https://x.org) was read. The ROR rose.",
         "reporting odds ratio [1"),
    ],
)  # fmt: skip
def test_a_link_after_a_citation_or_a_number_in_brackets_is_text(text: str, long: str) -> None:
    """A known gap (DESIGN.md, Known gaps): after a citation in brackets or a number in
    brackets, `[ROR](https://...)` is no link to pandoc 3.9, which prints it as typed: its
    native AST is Str "[", a Cite, Str "][ROR](https://x.org)", and with --citeproc it prints
    "[Smith (2020)][ROR](https://x.org)"; `[1][ROR](https://x.org)` is one Str. The link
    reader takes `[ROR]` for the label of the bracket before it and leaves it as typed, so
    its brackets, which pandoc prints, define ROR, with a long form that holds the `[` of
    the bracket before it (#860, round 3 of the review)."""
    read = _file(0, Path("main.md"), text, [], False)
    assert [(short, words) for _at, short, words in read.definitions] == [("ROR", long)]


def test_a_link_in_a_heading_defines_nothing() -> None:
    """A heading under a named section defines (decision 29), but not by a link's text in it
    (Basile, 2026-11-28, "A link defines nothing"; round 1 of the review)."""
    for heading, defined in (("## Reporting odds ratio [ROR](https://x.example)", []),
                             ("## Reporting odds ratio (ROR)", ["ROR"])):
        text = f"# Methods\n\n{heading}\n\nThe ROR rose.\n"
        read = _file(0, Path("main.md"), text, [], False)
        assert [short for _at, short, _long in read.definitions] == defined, heading


#: Notes that pair a link's text with its long form after a colon, read as printed (round 1
#: of the review): one in the text after the text's definition, which it restates, and one
#: under a table, the table's own, giving ROR another meaning than the text's.
NOTED_LINKS = (
    "# Methods\n\nThe reporting odds ratio (ROR) was computed.\n\n"
    "*Note.* [ROR](https://x.example): reporting odds ratio.\n\nThe ROR rose.\n",
    "# Methods\n\nThe ratio of odds reported (ROR) was computed, and the ROR rose.\n\n"
    "| Drug | n |\n|---|---|\n| one | 3 |\n\n*Note.* [ROR](https://x.example): reporting odds "
    "ratio.\n",
)
#: What G14 says of each, as it says it with no link.
NOTED_SAID = (
    [],
    ["ROR is defined as 'reporting odds ratio' here, in a table's or a figure's own text, and "
     "as 'reported' at manuscript/main.md:3 in the text: is it the same thing?"],
)


@pytest.mark.parametrize(("text", "said"), zip(NOTED_LINKS, NOTED_SAID, strict=True))
def test_a_colon_pair_round_a_link_s_text_in_a_note_reads_as_with_no_link(
    project: Path, text: str, said: list[str]
) -> None:
    """A link's text before a colon in a note is read as pandoc prints it, "ROR: reporting
    odds ratio", and the note is found by that pair as it is with no link: one in the text
    restates the text's definition, and one under a table is the table's own (round 1 of
    the review). The pairs a note is found by were read with the link's markup in, and the
    first said ROR was defined again."""
    for typed in (text, text.replace("[ROR](https://x.example)", "ROR")):
        report = written(project, typed)
        assert found(report, "abbreviation-redefined") == said, typed


def test_a_link_s_definition_is_no_use_and_its_title_no_definition(project: Path) -> None:
    """Basile, 2026-11-28, "Hide them": pandoc prints nothing of a link's definition,
    `[ROR]: https://...`, so its label is no use of a short form, and a definition the text
    does not use again is reported as unused; nor does its title define, on its line or the
    next. A footnote's definition is printed, and defines."""
    text = "The reporting odds ratio (ROR) was read."
    assert reported(project, text) == [("unused", "ROR")]
    assert reported(project, f"{text}\n\n[ROR]: https://x.example") == [("unused", "ROR")]
    titled = '[x]: https://x.example\n    "Quiet Query Index (QQI)"\n\nThe QQI held.'
    assert reported(project, titled) == [("undefined", "QQI")]
    noted = "The QQI held.[^1]\n\n[^1]: The quiet query index (QQI) was read."
    assert reported(project, noted) == [("used-before-defined", "QQI")]


#: Definitions and lines shaped like them, each with the capitals G14 reads in it, as
#: pandoc 3.9 prints it (`test_pandoc_prints_the_capitals_g14_reads_of_a_definition`).
DEFINITION_LINES = [
    # Pandoc prints nothing of a definition: its label, its target, its title on its line
    # in either quotation marks or in round brackets, or on the next line, indented or not,
    # its attributes, its target on the next line, and words there, which it reads as one.
    ("[QQR]: https://x.example", []),
    ('[QQR]: https://x.example "Quiet Query Index (QQI)"', []),
    ("[QQR]: https://x.example 'Quiet Query Index (QQI)'", []),
    ("[QQR]: https://x.example (Quiet Query Index (QQI))", []),
    ('[QQR]: https://x.example\n    "Quiet Query Index (QQI)"', []),
    ('[QQR]: https://x.example\n"Quiet Query Index (QQI)"', []),
    ('[QQR]: <https://x.example> "Quiet Query Index (QQI)"', []),
    ("[QQR]: https://x.example {#qqr .term}", []),
    ('[QQR]:\n  https://x.example "Quiet Query Index (QQI)"', []),
    ("[QQR]:\nThe quiet words QQW held", []),
    # In a quotation, its title on a line of the quotation's or on a lazy line; in a list
    # item, bulleted or numbered, the first or a later one, and in a quotation in an item.
    ('> [QQR]: https://x.example "Quiet Query Index (QQI)"', []),
    ('> [QQR]: https://x.example\n"Quiet Query Index (QQI)"', []),
    ('- [QQR]: https://x.example "Quiet Query Index (QQI)"', []),
    ("1. [QQR]: https://x.example", []),
    ("- One item.\n- [QQR]: https://x.example", []),
    ("- > [QQR]: https://x.example", []),
    # A footnote is printed, and so is a line shaped like a definition under a paragraph's
    # line, in a quotation, in a list item, or at the margin: these four as before.
    ("Some text.[^qn]\n\n[^qn]: The quiet note (QQN) held.", ["QQN"]),
    ('The quiet reed was read.\n[QQR]: https://x.example "Quiet Query Index (QQI)"',
     ["QQI", "QQR"]),
    ("> Quoted text.\n> [QQR]: https://x.example", ["QQR"]),
    ("- One item.\n  [QQR]: https://x.example", ["QQR"]),
    # Words after a title, or after an address in angle brackets, or a line under a target
    # that opens with a title and goes on, make the definition text, and so does a bracket
    # where its target would be: printed, and read, as before.
    ('[QQR]: https://x.example "The title" and QQW held', ["QQR", "QQW"]),
    ("[QQR]: <https://x.example> and QQW held", ["QQR", "QQW"]),
    ("[QQR]: https://x.example\n(the QQW) is read.", ["QQR", "QQW"]),
    ("[QQR]:\n[QQS]: https://x.example", ["QQR", "QQS"]),
    # A line under a definition that holds no title is a paragraph of its own, and a
    # quotation under one is a quotation: the definition is not, and they are.
    ("[QQR]: https://x.example\nThe quiet index (QQI) held.", ["QQI"]),
    ('[QQR]: https://x.example\n> "Quiet Query Index (QQI)"', ["QQI"]),
    # A label holding a `@` is read as text, so a citation's bracket before a colon, which
    # pandoc prints, is never hidden, whatever its words (round 3 of the review); nor is a
    # line shaped like a definition later in its paragraph, up to a blank line or, under an
    # item's line, the next item.
    ("[@qq2020]: The quiet index (QQI) held.", ["QQI"]),
    ("[@qq2020; @rr2021]: The QQI held.", ["QQI"]),
    ("[see @qq2020]: The QQI.", ["QQI"]),
    ('[@qq2020]: https://x.example "Quiet Query Index (QQI)"', ["QQI"]),
    ('[-@qq2020]: https://x.example "Quiet Query Index (QQI)"', ["QQI"]),
    ('[see&nbsp;@qq]: https://x.example "Quiet Query Index (QQI)"', ["QQI"]),
    ('[$a;b$ @qq]: https://x.example "Quiet Query Index (QQI)"', ["QQI"]),
    ('[@{q`a`q}]: https://x.example "Quiet Query Index (QQI)"', ["QQI"]),
    ('[see \\a*@qq]: https://x.example "Quiet Query Index (QQI)"', ["QQI"]),
    ("[@qq2020]: the quiet words\n[QQR]: https://x.example", ["QQR"]),
    ("[@qq2020]: the quiet words\n- [QQR]: https://x.example", ["QQR"]),
    ("> [@qq2020]: the quiet words\n> [QQR]: https://x.example", ["QQR"]),
    ("[@qq2020]: the quiet words\n1. the quiet text\n2. [QQR]: https://x.example", ["QQR"]),
    ("[@qq2020]: the quiet words\n- [QQS]: the\n- [QQR]: https://x.example", ["QQR", "QQS"]),
    ("[@qq2020]: the quiet words\n\n[QQR]: https://x.example", []),
    ("[@qq2020]: the quiet words\n  \n[QQR]: https://x.example", []),
    ("- [@qq2020]: the quiet words\n- [QQR]: https://x.example", []),
    ("- [@qq2020]: the quiet words\n[QQR]: https://x.example", ["QQR"]),
    ("> [@qq2020]: the quiet words\n>\n> [QQR]: https://x.example", []),
    ("[@qq2020]: the quiet words\n>\n[QQR]: https://x.example", ["QQR"]),
    # A quotation's mark in a list item's paragraph, or a paragraph's, is its text (rounds 5
    # and 6), and in a quotation's, one of its own depth alone on a line is a blank line.
    ("- One item.\n> - [QQR]: https://x.example", ["QQR"]),
    ("The words.\n>\n[QQR]: https://x.example", ["QQR"]),
    ("The words.\n> More words.\n>\n> [QQR]: https://x.example", ["QQR"]),
    ("The words.\n> More words.\n>\n[QQR]: https://x.example", ["QQR"]),
    ("[@qq2020]: the words\n> more words\n>\n[QQR]: https://x.example", ["QQR"]),
    ("> The words.\n>>\n> [QQR]: https://x.example", ["QQR"]),
    ("> > The words.\n> >\n> > [QQR]: https://x.example", []),
    # A quotation or a list may end inside a comment over several lines, which a definition
    # may take for its target too, and an indented one opens a paragraph: what stands under
    # them is text (rounds 7 to 9, and Basile, 2026-11-29, "Strict rule").
    ("[x]:\n<!-- a\n\nb -->\n[QQR]: https://x.example", ["QQR"]),
    ("- One item.\n\n  [x]: #x\n<!-- a\n\nb -->\n[QQR]: https://x.example", ["QQR"]),
    ("- One item.\n\n  [x]: #x\n<!-- a\n- b -->\n[QQR]: https://x.example", ["QQR"]),
    ("> The words.\n<!-- a\n\nb -->\n>\n> [QQR]: https://x.example", ["QQR"]),
    ("> The words.\n>\n<!-- a\n\nb -->\n> [QQR]: https://x.example", ["QQR"]),
    ("> > The words.\n> >\n> <!-- a\n>\n> b -->\n> > [QQR]: https://x.example", ["QQR"]),
    ("> The words.\n> <!-- a note -->\n>\n> [QQR]: https://x.example", []),
    ("> The words.\n<!-- a note -->\n>\n> [QQR]: https://x.example", []),
    ("> The words.\n>\n[x]: #x\n<!-- a\n\nb -->\n[QQR]: https://x.example", ["QQR"]),
    ("  <!-- a note -->\n- [QQR]: https://x.example", ["QQR"]),
    ("- [x]: #x\n<!-- a\n- item\nb -->\n[QQR]: https://x.example", ["QQR"]),
    # An item of another depth opens no list there, and what stands under it is its text.
    ("- [x]: #x\n> - [y]: #x\n> The words.\n- One item.\n> - [QQR]: https://x.example", ["QQR"]),
    ("> The words.\n>\n> [QQR]: https://x.example", []),
    # A comment in a paragraph, over a blank line or not, opens no block, and one where a
    # block may start leaves it to start (round 4 of the review).
    ("The words.\n<!-- note -->\n[QQR]: https://x.example", ["QQR"]),
    ("The words <!-- a\n\nb -->\n[QQR]: https://x.example", ["QQR"]),
    ("[@qq2020]: the words <!-- a\n\nb -->\n[QQR]: https://x.example", ["QQR"]),
    ("[QQS]: https://x.example\n<!-- note -->\n[QQR]: https://x.example", []),
    ("- One item.\n<!-- note -->\n- [QQR]: https://x.example", []),
    # A comment after a title leaves no definition; after an address it is the address's.
    ('[QQR]: https://x.example "Title" <!-- note -->', ["QQR"]),
    ('[QQR]: https://x.example "Title" <!-- a\n\nb -->', ["QQR"]),
    ('[QQR]: https://x.example <!-- a "Title" b -->', ["QQR"]),
    ("[QQR]: https://x.example <!-- note -->", []),
    ("- [QQR]: https://x.example <!-- a\n\nb -->\n- [QQS]: the (QQI) words", ["QQI", "QQS"]),
    ("[QQR]: <https://x.example> <!-- note -->", ["QQR"]),
    # A title as pandoc's `referenceTitle` reads one: quotation marks of its own inside it,
    # round brackets to any depth, across a line break, and on the line after a blank one
    # where nothing follows the label; a round bracket that does not close, or a quotation
    # mark, is a piece of the target. Words after a title that closes make the line text.
    ('[QQR]: https://x.example "The "best" table (QQI)"', []),
    ("[QQR]: https://x.example (a (b (c (QQI))))", []),
    ("[QQR]: https://x.example (a (b (c QQI))", []),
    ('[QQR]: https://x.example "a "b "c QQI', []),
    ('[QQR]: https://x.example "Quiet\nQuery Index (QQI)"', []),
    ('[QQR]: <https://x.example> "Quiet\nQuery Index (QQI)"', []),
    ('[QQR]:\n\n"Quiet Query Index (QQI)"', []),
    ('[QQR]: https://x.example "a "b" c" QQW', ["QQR", "QQW"]),
    ('[QQR]: https://x.example "a\\" b" QQW', ["QQR", "QQW"]),
    # Attributes only where pandoc reads a block: braces that are none are a piece of the
    # target before a title, and words after one; a block may stand on the next line.
    ('[QQR]: https://x.example "T" {1,2}', ["QQR"]),
    ('[QQR]: https://x.example {not attrs} "Quiet Query Index (QQI)"', []),
    ('[QQR]: https://x.example {#qqr} "Quiet Query Index (QQI)"', ["QQI", "QQR"]),
    ('[QQR]: https://x.example "Quiet Query Index (QQI)"\n  {#qqr}', []),
    # Every list marker pandoc's Markdown reads: a bullet with a tab after it; a number, a
    # `#`, a letter, a roman numeral or an example's `@`, with a stop, a bracket after it
    # or brackets round it; a capital letter with a stop before two spaces. A capital
    # letter with a stop before one space, or a word of roman letters that is no numeral,
    # is no marker, and the line is a paragraph's.
    ("-\t[QQR]: https://x.example", []),
    ("1) [QQR]: https://x.example", []),
    ("(1) [QQR]: https://x.example", []),
    ("#. [QQR]: https://x.example", []),
    ("#) [QQR]: https://x.example", []),
    ("(#) [QQR]: https://x.example", []),
    ("a. [QQR]: https://x.example", []),
    ("A) [QQR]: https://x.example", []),
    ("(a) [QQR]: https://x.example", []),
    ("A.  [QQR]: https://x.example", []),
    ("iv. [QQR]: https://x.example", []),
    ("IV. [QQR]: https://x.example", []),
    ("(iv) [QQR]: https://x.example", []),
    ("(@) [QQR]: https://x.example", []),
    ("(@qq) [QQR]: https://x.example", []),
    ("@. [QQR]: https://x.example", []),
    ("A. [QQR]: https://x.example", ["QQR"]),
    ("dim. [QQR]: https://x.example", ["QQR"]),
]  # fmt: skip


def _capitals(text: str) -> list[str]:
    return sorted(set(re.findall(r"\b[A-Z]{2,}\b", text)))


@pytest.mark.parametrize(("text", "read"), DEFINITION_LINES)
def test_g14_reads_nothing_of_a_link_s_definition(text: str, read: list[str]) -> None:
    """Basile, 2026-11-28, "Hide them": G14 reads a link's definition as pandoc prints it,
    which is not at all, and a line shaped like one that pandoc prints as text as text."""
    assert _capitals(_hidden(f"Para.\n\n{text}\n").replace("\0", " ")) == read


def _pandoc_capitals(text: str) -> list[str]:
    """The capitals of the words pandoc prints of `text`, read as the build reads it, its
    citations on: each `Str` of its native output, so that a list's number, which pandoc
    keeps apart, and an address are not among them."""
    import subprocess

    native = subprocess.run(
        [shutil.which("pandoc"), "-f", "markdown", "-t", "native"],
        input=f"Para.\n\n{text}\n", capture_output=True, text=True, encoding="utf-8",
        check=True,
    ).stdout
    return _capitals(" ".join(re.findall(r'Str "((?:[^"\\]|\\.)*)"', native)))


@pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not installed")
def test_pandoc_prints_the_capitals_g14_reads_of_a_definition() -> None:
    """Each row of `DEFINITION_LINES` is what pandoc prints: the capitals of its words."""
    for text, read in DEFINITION_LINES:
        assert _pandoc_capitals(text) == read, text


#: Definitions G14 reads as text (DESIGN.md, Known gaps), with the capitals it reads in
#: each, where pandoc prints none
#: (`test_pandoc_prints_nothing_of_the_definitions_g14_reads_as_text`).
DEFINITIONS_READ_OTHERWISE = [
    # A label that holds a `@` and is no citation's bracket to pandoc, an e-mail address
    # first (round 3 of the review).
    ('[a@b.example]: https://x.example "Quiet Query Index (QQI)"', ["QQI"]),
    ('[x.@a]: https://x.example "Quiet Query Index (QQI)"', ["QQI"]),
    ('[see; @qq]: https://x.example "Quiet Query Index (QQI)"', ["QQI"]),
    ('[@qq; text]: https://x.example "Quiet Query Index (QQI)"', ["QQI"]),
    ('[@{qq 2020}]: https://x.example "Quiet Query Index (QQI)"', ["QQI"]),
    ('[,_@qq]: https://x.example "Quiet Query Index (QQI)"', ["QQI"]),
    ('[\\emph{see @qq}]: https://x.example "Quiet Query Index (QQI)"', ["QQI"]),
    ('- [a@b.example]: https://x.example "Quiet Query Index (QQI)"', ["QQI"]),
    # A definition straight under such a one.
    ("[a@b.example]: https://x.example\n[QQR]: https://x.example", ["QQR"]),
    # A definition in a later paragraph of a list item, indented under a blank line.
    ("- One item.\n\n    [QQR]: https://x.example", ["QQR"]),
    # A definition straight under a heading, a thematic break or a div's line, with no blank
    # line or a comment between (round 5 of the review).
    ("# A heading\n[QQR]: https://x.example", ["QQR"]),
    ("# A heading\n<!-- note -->\n[QQR]: https://x.example", ["QQR"]),
    ("***\n<!-- note -->\n[QQR]: https://x.example", ["QQR"]),
    ("::: words\n[QQR]: https://x.example\n:::", ["QQR"]),
    # In a quotation under one, and under a quotation's lazy line; after a quotation's mark,
    # or a citation's line at the margin, between a list's items (round 7).
    ("# A heading\n> words\n>\n> [QQR]: https://x.example", ["QQR"]),
    ("> words\na lazy line\n>\n> [QQR]: https://x.example", ["QQR"]),
    ("- One item.\n>\n- [QQR]: https://x.example", ["QQR"]),
    ("- [QQS]: https://x.example\n[@qq2020]: words\n- [QQR]: https://x.example", ["QQR"]),
    # Under a comment over several lines, one in a quotation as deep as it or a quotation
    # commented out, or an indented one; and an item's after an item-shaped line that is
    # another's text (rounds 8 and 9, and Basile, 2026-11-29, "Strict rule").
    ("<!-- a\n\nb -->\n[QQR]: https://x.example", ["QQR"]),
    ("<!--\n> an old quotation\n-->\n[QQR]: https://x.example", ["QQR"]),
    ("> The words.\n> <!-- a\n> b -->\n>\n> [QQR]: https://x.example", ["QQR"]),
    ("> The words.\n> <!-- a\n>\n> b -->\n>\n> [QQR]: https://x.example", ["QQR"]),
    ("- [QQS]: https://x.example\n<!-- a\nb -->\n- [QQR]: https://x.example", ["QQR"]),
    ("- One item.\n\n  <!-- a note -->\n  [QQR]: https://x.example", ["QQR"]),
    ("- One item.\n  > - the words\n- [QQR]: https://x.example", ["QQR"]),
]  # fmt: skip

#: Lines shaped like a definition that G14 hides and pandoc prints (DESIGN.md, Known gaps):
#: a heading by its underline, a definition list's term and a pipe table's header.
LINES_HIDDEN_AS_DEFINITIONS = [
    "[QQR]: https://x.example\n====",
    "[QQR]: https://x.example\n:   The words.",
    "[QQR]: https://x.example\n\n:   The words.",
    "[QQR]: the | words\n--- | ---\none | two",
]


def test_g14_hides_a_heading_a_term_and_a_table_s_header_shaped_like_a_definition() -> None:
    """A known gap (DESIGN.md, Known gaps): the rows of `LINES_HIDDEN_AS_DEFINITIONS`."""
    for text in LINES_HIDDEN_AS_DEFINITIONS:
        assert _capitals(_hidden(f"Para.\n\n{text}\n").replace("\0", " ")) == [], text


@pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not installed")
def test_pandoc_prints_a_heading_a_term_and_a_table_s_header_shaped_like_a_definition() -> None:
    """The gap is one: pandoc prints each row of `LINES_HIDDEN_AS_DEFINITIONS`."""
    for text in LINES_HIDDEN_AS_DEFINITIONS:
        assert _pandoc_capitals(text) == ["QQR"], text


def test_g14_reads_a_definition_whose_label_holds_an_at_sign_as_text() -> None:
    """A known gap (DESIGN.md, Known gaps): the rows of `DEFINITIONS_READ_OTHERWISE`."""
    for text, read in DEFINITIONS_READ_OTHERWISE:
        assert _capitals(_hidden(f"Para.\n\n{text}\n").replace("\0", " ")) == read, text


@pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not installed")
def test_pandoc_prints_nothing_of_the_definitions_g14_reads_as_text() -> None:
    """Pandoc prints no capitals of any row of `DEFINITIONS_READ_OTHERWISE`, where G14 reads
    some: the gap is one."""
    for text, read in DEFINITIONS_READ_OTHERWISE:
        assert read and _pandoc_capitals(text) == [], text


def test_a_citation_s_bracket_before_a_colon_is_text_and_defines(project: Path) -> None:
    """Round 1 of the review: pandoc reads `[@qq2020]:` as a citation, not a link's
    definition, and prints the line, so the definition in it stands and its short form is
    defined for the text after it."""
    text = "[@qq2020]: the quiet query index (QQI)\n\nThe QQI was read."
    assert reported(project, text) == []


def test_no_edit_writes_out_a_link_s_text(project: Path) -> None:
    """A shortcut reference, `[ROR]` where a heading's title is the label, as pandoc reads
    one, runs on into nothing, so the edit that writes out a definition not used again took
    its brackets out and broke the link. A link defines nothing now (Basile, 2026-11-28), so
    no edit meets one."""
    from manuscript_guard.corrections import corrections
    from manuscript_guard.gates.language import language_edits

    text = "# Methods\n\n## ROR\n\nThe reporting odds ratio [ROR] was read.\n"
    written(project, text)
    assert [one.old for one in corrections(language_edits(load_project(project)[0]))
            if "abbreviation-unused" in one.codes] == []
    # The same bracket with no label defined is a definition, and its edit is made.
    written(project, text.replace("## ROR\n\n", ""))
    assert [one.old for one in corrections(language_edits(load_project(project)[0]))
            if "abbreviation-unused" in one.codes] == ["reporting odds ratio [ROR]"]


@pytest.mark.parametrize(
    ("text", "defined"),
    [
        # A span's text after words that hold its letters, as Word's highlighting, underlining
        # and small capitals are written, is a use and no definition.
        ("The hazard quiet ratio [HQR]{.mark} was read.", []),
        ("Quiet Data Access: A Survey. [QDA Letters]{.underline}, v. 11, p. 56726--56740.", []),
        ('The hazard quiet ratio [HQR]{lang="en"} was read.', []),
        # Round brackets round a span are printed, and define as they do round its text.
        ("The hazard quiet ratio ([HQR]{.mark}) was read.", [("HQR", "hazard quiet ratio")]),
        # A definition inside a span, in the text or in a table's cell as Word highlights one.
        ("The [Hazard Quiet Tool (HQT)]{.mark} was read.", [("HQT", "Hazard Quiet Tool")]),
        ("| Board |\n|---|\n| - [Central Quiet Board (CQB)]{.mark} |\n",
         [("CQB", "Central Quiet Board")]),
        ("| Board |\n|---|\n| - [CQB (central quiet board)]{.mark} |\n",
         [("CQB", "central quiet board")]),
        # A long form a span's text is, or is a part of, read as pandoc prints it.
        ("The [hazard quiet ratio]{.underline} (HQR) was read.", [("HQR", "hazard quiet ratio")]),
        ("The [hazard]{.mark} quiet ratio [HQR] was read.", [("HQR", "hazard quiet ratio")]),
        # A colon round a span's text pairs it as printed.
        ("*Note.* [ROR]{.mark}: reporting odds ratio.", [("ROR", "reporting odds ratio")]),
        # A span holding a link, as pandoc writes a link Word highlights with the words round
        # it, and a link holding a span, as it writes a highlighted link.
        ("The hazard quiet ratio [[HQR](https://x.example)]{.mark} was read.", []),
        ("The hazard quiet ratio [and the [HQR](https://x.example) one]{.mark} was read.", []),
        ("The hazard quiet ratio [[HQR]{.mark}](https://x.example) was read.", []),
    ],
)  # fmt: skip
def test_a_span_defines_nothing_and_a_definition_beside_one_is_read_as_printed(
    text: str, defined: list[tuple[str, str]]
) -> None:
    """Basile, 2026-11-28, "Span defines nothing": pandoc prints no brackets round a span's
    text, so it is no short form in square brackets after its long form, as a link's is not
    (#860); its text is still a use. What stands round it or inside it is read as printed."""
    read = _file(0, Path("main.md"), text, [], False)
    assert [(short, long) for _at, short, long in read.definitions] == defined


@pytest.mark.parametrize(
    ("text", "defined"),
    [
        ("The reporting odds ratio [[ROR][]]{.mark} was read. The ROR rose.\n\n"
         "[ROR]: https://x.org", [("ROR", "reporting odds ratio")]),
        ("The reporting odds ratio [[ROR][ref]]{.mark} was read. The ROR rose.\n\n"
         "[ref]: https://x.org", []),
        ("The reporting odds ratio [[ROR](https://x.org)]{.mark} was read. The ROR rose.", []),
    ],
)  # fmt: skip
def test_a_collapsed_reference_in_a_span_is_not_found(
    text: str, defined: list[tuple[str, str]]
) -> None:
    """A known gap (DESIGN.md, Known gaps): a collapsed reference inside a span,
    `[[ROR][]]{.mark}`, leaves the span round it unfound: the link reader finds the
    reference's text (`text.inline.link_text_spans`), but its empty label, `[]`, is left in
    what `text.attributes.span_markup` reads, which meets a bracket in the span and passes
    it over. ROR is then defined by brackets pandoc does not print ("The reporting odds
    ratio ROR was read."), as before Basile's decision of 2026-11-28. A full reference and a
    link to an address in a span are read without their markup (round 1 of the review)."""
    read = _file(0, Path("main.md"), text, [], False)
    assert [(short, long) for _at, short, long in read.definitions] == defined


def test_a_span_in_a_heading_defines_nothing() -> None:
    """A heading under a named section defines (decision 29), but not by a span's text in it
    (Basile, 2026-11-28, "Span defines nothing")."""
    for heading, defined in (("## Hazard quiet ratio [HQR]{.mark}", []),
                             ("## Hazard quiet ratio ([HQR]{.mark})", ["HQR"])):
        text = f"# Methods\n\n{heading}\n\nThe HQR rose.\n"
        read = _file(0, Path("main.md"), text, [], False)
        assert [short for _at, short, _long in read.definitions] == defined, heading


def test_no_edit_writes_out_a_span_s_text(project: Path) -> None:
    """A span defines nothing (Basile, 2026-11-28), so no edit takes its brackets out, and
    a definition inside one is written out inside it. Braces that are no attributes are
    printed after a bracket that defines, and no edit runs the long form into them."""
    from manuscript_guard.corrections import corrections
    from manuscript_guard.gates.language import language_edits

    for text, old in (("The hazard quiet ratio [HQR]{.mark} was read.", []),
                      ("The [hazard quiet ratio (HQR)]{.mark} was read.",
                       ["hazard quiet ratio (HQR)"]),
                      ("The hazard quiet ratio [HQR]{see below} was read.", [])):
        written(project, f"# Methods\n\n{text}\n")
        assert [one.old for one in corrections(language_edits(load_project(project)[0]))
                if "abbreviation-unused" in one.codes] == old, text


def test_a_span_across_a_line_break_is_not_found() -> None:
    """A known gap (DESIGN.md, Known gaps): a span whose text runs across a line break is not
    found as a span (`text.attributes.span_markup` reads one line, as `without_spans` does),
    so its brackets are read as typed, and a short form opening them defines, where pandoc
    prints none. A long form that is a span's text across the break is read as printed all
    the same."""
    text = "The hazard quiet ratio [HQR, as\nhighlighted]{.mark} was read."
    read = _file(0, Path("main.md"), text, [], False)
    assert [(short, long) for _at, short, long in read.definitions] == [
        ("HQR", "hazard quiet ratio")]
    text = "The [hazard quiet\nratio]{.mark} (HQR) was read."
    read = _file(0, Path("main.md"), text, [], False)
    assert [(short, long) for _at, short, long in read.definitions] == [
        ("HQR", "hazard quiet ratio")]


def test_a_long_form_matched_by_letters_may_start_early(project: Path) -> None:
    """A known gap (DESIGN.md, Known gaps, "G14 reads a definition by its shape, and an
    abbreviation by its capitals."): "the ratio as before (ROR)" is a definition whose long
    form is "ratio as before": it is counted, and beside the real one it is reported as a
    second meaning, quoted with that long form."""
    assert reported(project, "We kept the ratio as before (ROR). The ROR rose.") == []
    report = written(project, "# Methods\n\nWe kept the ratio as before (ROR). Later the "
                     "reporting odds ratio (ROR) rose. The ROR rose.\n")  # fmt: skip
    (message,) = found(report, "abbreviation-redefined")
    assert message.startswith("ROR is defined as 'reporting odds ratio' here and as 'ratio as "
                              "before' earlier"), message  # fmt: skip


def test_a_long_form_matched_by_letters_may_start_late(project: Path) -> None:
    """A known gap (DESIGN.md, Known gaps, "G14 reads a definition by its shape, and an
    abbreviation by its capitals."): "the relative risk ratio (RR)" is read with the long
    form "risk ratio", a word late, so beside "the risk ratio (RR)" it is one meaning
    defined again, where "the rate ratio (RR)" is a second meaning."""
    late = written(project, "# Methods\n\nWe used the risk ratio (RR). Later the relative risk "
                   "ratio (RR) was used. The RR rose.\n")  # fmt: skip
    assert found(late, "abbreviation-redefined") == [
        "RR is defined again; it was defined earlier on the same line"]  # fmt: skip
    # The other side: a long form its letters do not shorten is a second meaning.
    other = written(project, "# Methods\n\nWe used the risk ratio (RR). Later the rate ratio "
                    "(RR) was used. The RR rose.\n")  # fmt: skip
    assert [message.split(" on the")[0] for message in found(other, "abbreviation-redefined")] == [
        "RR is defined as 'rate ratio' here and as 'risk ratio' earlier"]  # fmt: skip


@pytest.mark.parametrize(
    ("after", "said", "long"),
    [("# Abbreviations\n\nCI = 95% confidence interval", [("redefined", "CI")],
      "'95% confidence interval'"),
     # The other side: the same long form as the text's.
     ("# Abbreviations\n\nCI = confidence interval", [], ""),
     # A legend's long form is compared too; one with a number before it defines nothing,
     # since `_spelt_after` refuses anything before the long form but an article.
     ("Table 1. Odds by year. CI = credible interval.", [("redefined", "CI")],
      "'credible interval'"),
     ("Table 1. Odds by year. CI = 95% confidence interval.", [], ""),
     ("Table 1. Odds by year. CI = 95% credible interval.", [], "")],
)  # fmt: skip
def test_a_glossary_s_long_form_is_compared_with_the_text_s_as_written(
    project: Path, after: str, said: list[tuple[str, str]], long: str
) -> None:
    """A known gap (DESIGN.md, Known gaps, "G14 reads a definition by its shape, and an
    abbreviation by its capitals."): "CI = 95% confidence interval" in a glossary beside
    "confidence interval (CI)" in the text is reported as two meanings; a legend's long
    form is compared too, so its "CI = credible interval" is reported, and its "CI = 95%
    confidence interval" or "CI = 95% credible interval" defines nothing."""
    report = written(project, "# Methods\n\nThe confidence interval (CI) was computed. The CI "
                     f"was wide.\n\n{after}\n")  # fmt: skip
    assert sorted((f.code.removeprefix("abbreviation-"), f.message.split()[0])
                  for f in report.findings) == said  # fmt: skip
    if said:
        assert long in report.findings[0].message


def test_what_follows_the_long_form_may_hold_a_bracket(project: Path) -> None:
    """A citation between the long form and its short form is masked to an empty bracket,
    and the long form's letters do not cross it; a definition nested in a bracket that also
    gives a statistic is read, and so is a short form with a separator after it."""
    report = written(
        project,
        "# Results\n\nThe reporting odds ratio [@smith2020] (ROR) was raised. The ROR was "
        "high (Adjusted odds ratio (AOR): 0.52, 95% CI 0.30 to 0.88), and the AOR was "
        "stable. The proportional reporting ratio (PRR, 2.1) agreed, as the PRR did.\n",
    )
    assert not report.findings, found(report)


# ---------------------------------------------------------------- what must stay quiet


def test_ordinary_prose_has_nothing_to_report(project: Path) -> None:
    report = written(project, f"# Methods\n\n{PLAIN}\n")
    assert not report.findings, found(report)
    assert report.counts["abbreviations_read"] == 0


@pytest.mark.parametrize(
    "sentence",
    [
        "McNemar's test and the DeLong method were used.",
        "Samples were diluted in NaCl by a PhD student.",
        "Patients with type II diabetes in a phase III trial received factor VIII.",
        "DNA was extracted in the USA and the UK.",
        "SARS-CoV-2 and COVID-19 reports were excluded, as were HER2 and CYP3A4 terms.",
        "Reporting follows STROBE and the RECORD-PE extension.",
        "The model is in `ROR_MODEL` and at https://example.org/ROR/API.",
        "As reported [@RORStudyGroup2020], the ratio was raised.",
        "The ratio was {{results.ror.point}} overall.",
        "<!-- ROR to be defined once the Methods are settled -->\n\nThe ratio was raised.",
        "The ratio $ROR = ad/bc$ was computed.",
        "The solution of H2SO4 and NaHCO3 was saturated with CO2, then dried over MgSO4.",
        "CO~2~ and H~2~SO~4~ were bubbled through (NH~4~)~2~SO~4~, with NH~3~ and CH~4~.",
        "The CO\N{SUBSCRIPT TWO} was vented.",
        "Spectra were recorded at 400 MHz and 2 GPa in CDCl3, with 5 MBq of tracer.",
        "The trial is registered as NCT01234567 and the review as CRD42020123456.",
        "Reporting follows TRIPOD for the model and PRISMA for the search.",
        "![The PRR by drug](figures/prr.svg)",
        "![The PRR by drug [@fictionalClassSignal2019]](figures/prr.svg)",
        "![The PRR by drug][prr]\n\n[prr]: figures/prr.svg",
    ],
)
def test_what_is_not_an_abbreviation_is_not_reported(project: Path, sentence: str) -> None:
    report = written(project, f"# Methods\n\n{sentence}\n")
    assert not report.findings, found(report)


@pytest.mark.parametrize(
    "sentence",
    [
        "The IC50 was 12 nM.",  # element letters, and a count no formula has
        "The IC~50~ was 12 nM.",  # the same, typeset
        "HSV1 was isolated.",  # nobody writes a count of one
        "KOH was added.",  # a formula with nothing to tell it from an abbreviation
        "HCl was added.",  # the same: no count
        "PCa was diagnosed.",  # prostate cancer, which spells phosphorus and calcium
        "SCr was measured.",  # serum creatinine, which spells sulfur and chromium
        "The ABCDEFGHIJKLMNO score was raised.",  # as long as a short form may be
    ],
)
def test_what_only_looks_exempt_is_still_reported(project: Path, sentence: str) -> None:
    report = written(project, f"# Methods\n\n{sentence}\n")
    assert codes(report) == {"abbreviation-undefined"}, found(report)


@pytest.mark.parametrize(
    ("text", "said"),
    [
        # No two capitals together: missed, where `iPSC` and `siRNA` are caught.
        ("The HbA1c, the mL and the Hb were low, as were iPSC and siRNA.",
         [("undefined", "iPSC"), ("undefined", "siRNA")]),
        # The capital of a word cannot be defined: neither is tracked, so neither is unused.
        ("The haemoglobin (Hb) was low, and the regulatory T cells (Tregs) rose.", []),
        # Each entry of `data/terms.yaml`, in any case, where `ALT` is not one.
        ("The eGFR, the EGFR, the ECOG and NYHA classes and the Meddra terms were read; ALT "
         "rose.", [("undefined", "ALT")]),
        # A formula with no count, organic shorthand, a group in brackets and a charge are
        # reported.
        ("HCl, NaOH, KOH, HCN and NO were added, with EtOAc, MeOH, (NH4)2SO4 and SO42-.",
         [("undefined", short) for short in ("2SO4", "EtOAc", "HCN", "HCl", "KOH", "MeOH",
                                             "NO", "NaOH", "SO42")]),
        # A name spelt in element symbols with a count from two to twelve is a formula.
        ("PI3K, VO2, CD3, CIN2, CKD3, PIP2 and ICD10 were measured.", []),
        # The unit symbols not among the nine shipped are reported.
        ("The plant gave 5 MW, 3 MJ, 2 MV, 40 MDa, 1 TWh, 400 IU and 30 HU.",
         [("undefined", short) for short in ("HU", "IU", "MDa", "MJ", "MV", "MW", "TWh")]),
        # A word in capitals for emphasis is reported, unless its paragraph is all in bold
        # with no small letter, or all in bold and of 150 characters or fewer, a heading
        # typed in Word (decision D5).
        ("This was NOT a randomised trial.", [("undefined", "NOT")]),
        ("**This was NOT a randomised trial**", []),
        ("**This was NOT a randomised trial of the drug, and nothing in the records of the "
         "sites tells how each patient came to be given it or how long each was followed up "
         "for**", [("undefined", "NOT")]),
        ("**THIS WAS NOT A RANDOMISED TRIAL**", []),
    ],
)  # fmt: skip
def test_the_capitals_g14_reads_and_the_names_it_exempts_are_as_design_md_says(
    project: Path, text: str, said: list[tuple[str, str]]
) -> None:
    """A known gap (DESIGN.md, Known gaps, "G14 reads a definition by its shape, and an
    abbreviation by its capitals."): an abbreviation with no two capitals together is
    missed, and `Hb` and `Tregs` cannot be defined; every entry of `data/terms.yaml` is
    exempt in any case; the formula rule reports a formula with no count, organic
    shorthand, a group in brackets and a charge, and takes a name of element symbols with a
    count from two to twelve for a formula; the units exempt are the nine shipped; and a
    word in capitals for emphasis is reported unless its paragraph is all bold and has no
    small letter."""
    assert reported(project, text) == said


def journal_asks(project: Path, rules: dict) -> None:
    """The example's journal profile, with `abbreviations:` set to `rules`."""
    path = project / "profiles" / "journals" / "demo-journal.yaml"
    profile = yaml.safe_load(path.read_text(encoding="utf-8"))
    profile["abbreviations"] = rules
    path.write_text(yaml.safe_dump(profile, sort_keys=False), encoding="utf-8")


STATISTICS = "# Results\n\nThe mean (SD) age was 54 (12), and an ANOVA and the RMSE were used.\n"


def test_a_statistical_abbreviation_on_the_list_needs_no_definition(project: Path) -> None:
    assert not written(project, STATISTICS).findings


@pytest.mark.parametrize(
    "sentence",
    [
        "The OR was 2.1 (95% CI 1.2 to 3.4).",  # journals that ask CI expanded: not listed
        "The HR and the IQR were given.",
        "The SE and the SEM were given.",  # SE is status epilepticus, SEM a microscope
    ],
)
def test_what_the_statistical_list_leaves_out_is_still_reported(
    project: Path, sentence: str
) -> None:
    configured(project, language={"known_abbreviations": []})
    report = written(project, f"# Results\n\n{sentence}\n")
    assert codes(report) == {"abbreviation-undefined"}, found(report)


def test_a_journal_that_asks_statistics_defined_has_them_reported(project: Path) -> None:
    journal_asks(project, {"define_statistics": True})
    report = written(project, STATISTICS)
    assert sorted(f.message.split()[0] for f in report.findings) == ["ANOVA", "RMSE", "SD"]


def test_a_journal_names_what_it_asks_defined(project: Path) -> None:
    """The example lists CI in paper.yaml; a journal that names it has it reported, and
    names nothing else."""
    journal_asks(project, {"define": ["CI", "SD"]})
    report = written(project, f"{STATISTICS}\nThe OR was 2.1 (95% CI 1.2 to 3.4).\n")
    assert sorted(f.message.split()[0] for f in report.findings) == ["CI", "OR", "SD"]


GLOSSARY_USES = "# Methods\n\nThe ROR, the PRR, the IC, the EBGM and the SDR were computed.\n"


@pytest.mark.parametrize(
    "heading", ["Abbreviations", "List of abbreviations", "GLOSSARY", "Acronyms",
                "List of Acronyms", "Abbreviations:", "[Abbreviations]{.underline}",
                "[[List of abbreviations]{.smallcaps}]{.mark}"],
)  # fmt: skip
def test_a_glossary_defines_its_entries(project: Path, heading: str) -> None:
    """A glossary's title is read as pandoc prints it, a span's words alone: pandoc writes
    an underlined Word heading as `# [Abbreviations]{.underline}`."""
    report = written(
        project,
        f"# {heading}\n\nROR = reporting odds ratio\nPRR: proportional reporting ratio\n\n"
        "- IC \N{EN DASH} information component\n- **EBGM**: empirical Bayes geometric "
        "mean\n\nSDR\n:   signal detection ratio\n\n" + GLOSSARY_USES,
    )
    assert not report.findings, found(report)


def test_a_glossary_in_one_paragraph_defines_each_entry(project: Path) -> None:
    """BMC's "List of abbreviations" runs its entries on in one paragraph, with a semicolon
    between them: each is an entry, and none takes the others into its long form (round 1
    of #446: "ROR is defined as 'reporting odds ratio; PRR: proportional reporting ratio'").
    A semicolon inside a long form, with no short form and sign after it, stays in it."""
    report = written(
        project,
        "# Methods\n\nThe reporting odds ratio (ROR) and the proportional reporting ratio "
        "(PRR) were computed. The ROR and PRR rose.\n\n# Abbreviations\n\nROR: reporting "
        "odds ratio; PRR: proportional reporting ratio; IC: information component; see "
        "Methods\n\n# Results\n\nThe IC was computed for each pair. The IC was raised.\n",
    )
    assert not report.findings, found(report)


@pytest.mark.parametrize(
    "glossary",
    ["ROR: reporting odds ratio; PRR: proportional\nreporting ratio; IC: information component",
     "ROR: reporting odds ratio; PRR:\nproportional reporting ratio; IC: information component",
     "ROR: reporting odds ratio;\nPRR: proportional reporting ratio; IC: information\ncomponent"],
    ids=["wrapped in a long form", "wrapped after a sign", "wrapped at a semicolon"],
)  # fmt: skip
def test_a_glossary_in_one_wrapped_paragraph_defines_each_entry(
    project: Path, glossary: str
) -> None:
    """The paragraph hard-wrapped in the source is one text: a wrap inside an entry kept the
    entries after it in its long form (round 2 of #446: "PRR is defined as 'proportional
    reporting ratio; IC: information component'", and IC undefined)."""
    report = written(
        project,
        "# Methods\n\nThe reporting odds ratio (ROR) and the proportional reporting ratio "
        "(PRR) were computed. The ROR and PRR rose.\n\n# Abbreviations\n\n" + glossary
        + "\n\n# Results\n\nThe IC was computed for each pair. The IC was raised.\n",
    )
    assert not report.findings, found(report)


def test_a_definition_list_term_after_a_run_on_line_is_an_entry_of_its_own(
    project: Path,
) -> None:
    """A run-on line's paragraph ends at a line that opens an entry, a definition list's
    term among them, which only the `:` line under it makes one (round 3 of #446: asked
    with no line under it, "IC" ran on into PRR's long form, "proportional reporting
    ratio IC", and IC was lost)."""
    report = written(
        project,
        "# Methods\n\nThe reporting odds ratio (ROR) and the proportional reporting ratio "
        "(PRR) were computed. The ROR and PRR rose.\n\n# Abbreviations\n\nROR: reporting "
        "odds ratio; PRR: proportional reporting ratio\nIC\n:   information component\n\n"
        "# Results\n\nThe IC was computed for each pair. The IC was raised.\n",
    )
    assert not report.findings, found(report)


def test_a_wrapped_glossary_entry_is_placed_on_its_own_source_line(project: Path) -> None:
    """The joined paragraph's offsets are the file's: IC's entry, on the second line of a
    wrapped paragraph, is named on that line where the text gives IC another meaning."""
    report = written(
        project,
        "# Abbreviations\n\nROR: reporting odds ratio; PRR: proportional\nreporting ratio; "
        "IC: information component\n\n# Methods\n\nThe ROR and the PRR were computed. The "
        "ROR and PRR rose.\n\n# Results\n\nThe intensive care (IC) unit was used. The IC was "
        "full.\n",
    )
    assert found(report) == [
        "IC is defined as 'intensive care' here and as 'information component' at "
        "manuscript/main.md:4"
    ]


def test_a_glossary_in_a_table_defines_its_entries(project: Path) -> None:
    report = written(
        project,
        "# Abbreviations\n\n| Abbreviation | Meaning |\n|---|---|\n| ROR | reporting odds "
        "ratio |\n| PRR | proportional reporting ratio |\n| IC | information component |\n"
        "| EBGM | empirical Bayes geometric mean |\n| SDR | signal detection ratio |\n\n"
        + GLOSSARY_USES,
    )
    assert not report.findings, found(report)


def test_a_glossary_is_a_definition_where_it_stands(project: Path) -> None:
    """A use above the glossary is used before its definition, as above any definition;
    the glossary's own lines are not uses, so an entry nothing else uses is unused; and
    what it does not list is undefined."""
    report = written(
        project,
        "# Introduction\n\nThe ROR was raised.\n\n# Abbreviations\n\nROR: reporting odds "
        "ratio\nPRR: proportional reporting ratio\n\n# Methods\n\nThe ROR and the SDR were "
        "computed.\n",
    )
    assert sorted((f.code, f.message.split()[0]) for f in report.findings) == [
        ("abbreviation-undefined", "SDR"),
        ("abbreviation-unused", "PRR"),
        ("abbreviation-used-before-defined", "ROR"),
    ]


#: A list of abbreviations as a paper typed in Word has it after its Conclusions, with no
#: title: a sentence, then letters' labels in bold and an item for each entry, an entry with
#: no capital among them (the author's paper, 2026-11-10).
WORD_GLOSSARY = (
    "List of abbreviations and acronyms used in the text, tables, and figures.\n\n"
    "**A--C**\n\n- **AIC**: Akaike Information Criterion\n\n- **CV**: Coefficient of "
    "Variation\n\n**D--I**\n\n- **df**: degrees of freedom\n\n- **EBM**: Evidence-based "
    "medicine\n\n"
)


def test_a_glossary_a_sentence_opens_defines_its_entries(project: Path) -> None:
    """The sentence opens a glossary: its entries are definitions where they stand, its
    lines are not uses, and an entry after the label of letters and the entry with no
    capital is one of them. A use above it is used before its definition, as above any."""
    uses = "# Methods\n\nThe AIC, the CV and the EBM were computed.\n\n"
    after = "# Conclusions\n\nIt worked.\n\n" + WORD_GLOSSARY
    assert not written(project, after + uses.replace("# Methods", "# Appendix")).findings
    report = written(project, uses + after)
    assert sorted((f.code, f.message.split()[0]) for f in report.findings) == [
        ("abbreviation-used-before-defined", "AIC"),
        ("abbreviation-used-before-defined", "CV"),
        ("abbreviation-used-before-defined", "EBM"),
    ]


def test_an_entry_of_the_list_is_said_as_one(project: Path) -> None:
    """The list's entries are said as such (the author's audit, 2026-11-11): a use above an
    entry the text never spells out is to be spelt out where it first appears, not "defined
    later at" the list; an entry nothing else uses is to come out of the list, not to be
    written out in the text. A definition in the text is said as before, its long form as
    typed, an apostrophe and all."""
    report = written(project, "# Methods\n\nThe AIC was computed.\n\n# Conclusions\n\nIt "
                     "worked.\n\n" + WORD_GLOSSARY)  # fmt: skip
    said = {f.message.split()[0]: f for f in report.findings}
    assert said["AIC"].message.startswith(
        "AIC is used here and not spelt out; only the list of abbreviations defines it, at ")
    assert said["AIC"].hint.startswith("spell it out where it first appears")
    assert said["CV"].message == ("CV is in the list of abbreviations and not used in the "
                                  "main text as G14 reads it")
    assert said["CV"].hint.startswith("take it out of the list")
    # Spelt out in the text after the list too: defined later there, as before (review of
    # #634).
    both = written(project, "# Introduction\n\nThe ROR was raised.\n\n# Abbreviations\n\nROR: "
                   "reporting odds ratio\n\n# Methods\n\nThe reporting odds ratio (ROR) was "
                   "computed.\n")  # fmt: skip
    ror = [f.message for f in both.findings if f.code == "abbreviation-used-before-defined"]
    assert ror == ["ROR is used here, and defined later at manuscript/main.md:7"], ror
    text = written(project, "# Methods\n\nThe Centre d'Enseignement Universitaire (CEU) "
                   "met.\n")  # fmt: skip
    assert text.findings[0].hint.startswith(
        "write 'Centre d'Enseignement Universitaire' out and drop the short form")


@pytest.mark.parametrize(
    "after",
    ["The UMC was consulted.", "Note: the UMC was consulted.", "# Limitations\n\nUMC: the "
     "centre was consulted."],
    ids=["a sentence", "a line shaped like an entry", "a heading"],
)  # fmt: skip
def test_a_glossary_a_sentence_opens_ends_with_its_last_entry(project: Path, after: str) -> None:
    """What follows the last entry is text: a sentence, a line that opens like an entry
    with a word for its short form, and a section's first line after a heading, however
    it is shaped."""
    report = written(project, "# Conclusions\n\nIt worked.\n\n" + WORD_GLOSSARY + after
                     + "\n\nThe AIC, the CV and the EBM fell.\n")  # fmt: skip
    assert found(report) == [
        "UMC is used once in the main text as G14 reads it, and not defined there"
    ]


@pytest.mark.parametrize(
    "opening",
    ["Abbreviations were spelt out at first use.", "We list the abbreviations below."],
    ids=["no entry after it", "the word not opening it"],
)  # fmt: skip
def test_a_paragraph_that_names_abbreviations_opens_no_glossary(
    project: Path, opening: str
) -> None:
    """A paragraph opens a glossary only where it opens with the word and an entry follows:
    the line after these is text, and its abbreviation undefined."""
    follows = "UMC: the centre was consulted." if "below" in opening else "The UMC was used."
    report = written(project, f"# Methods\n\n{opening}\n\n{follows}\n")
    assert found(report) == [
        "UMC is used once in the main text as G14 reads it, and not defined there"
    ]


def test_a_glossary_and_a_first_use_define_one_thing_once(project: Path) -> None:
    """A journal that asks for both gets both: the expansion at first use repeats the
    glossary, and is not defined again. A second definition in the text still is, and a
    glossary that means something else is two meanings."""
    glossary = "# Abbreviations\n\nROR: reporting odds ratio\n\n"
    text = "# Methods\n\nThe reporting odds ratio (ROR) was computed. The ROR was raised.\n"
    assert not written(project, glossary + text).findings
    assert not written(project, text + "\n" + glossary).findings
    again = written(project, glossary + text + "\n# Discussion\n\nThe reporting odds ratio "
                    "(ROR) fell.\n")  # fmt: skip
    (message,) = found(again, "abbreviation-redefined")
    assert "defined again" in message and "main.md:7" in message, message
    other = written(project, "# Abbreviations\n\nROR: relative odds ratio\n\n" + text)
    (message,) = found(other, "abbreviation-redefined")
    assert "relative odds ratio" in message


@pytest.mark.parametrize(
    "caption",
    [
        "Table: Reports by drug; reporting odds ratio (ROR) with its interval.",
        ": Reports by drug; reporting odds ratio (ROR) with its interval.",
        "**Table 2.** Reports by drug; reporting odds ratio (ROR) with its interval.",
        "Figure 1. The reporting odds ratio (ROR) by year.",
    ],
)
def test_a_caption_may_restate_a_definition(project: Path, caption: str) -> None:
    table = "| Drug | Reports |\n|---|---|\n| one | 12 |\n"
    placed = f"{table}\n{caption}\n" if caption.startswith((":", "Table:")) else f"{caption}\n"
    report = written(
        project,
        "# Results\n\nThe reporting odds ratio (ROR) was computed. The ROR was raised.\n\n"
        f"{placed}\nThe ROR fell.\n",
    )
    assert not report.findings, found(report)


def test_a_caption_that_means_something_else_is_asked_about(project: Path) -> None:
    """A legend defines for its own figure: another meaning there than the text's is a
    question, never a warning (Basile, 2026-11-21, "Table stands alone"; 2026-11-22, "Ask,
    don't drop"); the same words in the text are two meanings, a warning."""
    report = written(
        project,
        "# Results\n\nThe reporting odds ratio (ROR) was computed. The ROR was raised.\n\n"
        "Figure 1. The relative odds ratio (ROR) by year.\n",
    )
    (asked,) = [f for f in report.findings if f.code == "abbreviation-redefined"]
    assert asked.question and asked.severity == "info", asked
    assert "relative odds ratio" in asked.message, asked.message
    report = written(
        project,
        "# Results\n\nThe reporting odds ratio (ROR) was computed. The ROR was raised.\n\n"
        "In Figure 1, the relative odds ratio (ROR) by year.\n",
    )
    (message,) = found(report, "abbreviation-redefined")
    assert "relative odds ratio" in message


def test_a_latex_caption_may_restate_a_definition() -> None:
    """A table's caption is read in LaTeX, so a definition it restates is read there; it
    is not given twice."""
    from manuscript_guard.gates.language import _judge, _Known, _latex_file
    from manuscript_guard.text.latex.structure import read_tree

    tex = (
        "\\documentclass{article}\n\\begin{document}\n\\section{Results}\nThe reporting "
        "odds ratio (ROR) was computed. The ROR was raised.\n\\begin{table}\n\\caption[By "
        "drug]{The reporting odds ratio (ROR) by drug.}\n\\begin{tabular}{l}one \\\\\n"
        "\\end{tabular}\n\\end{table}\n%\\caption{a comment (PRR)}\n\\end{document}\n"
    )
    source = read_tree({"main.tex": tex}).sources[0]
    whole = _latex_file(source, False, None)
    from manuscript_guard.gates.language import _assembled
    from manuscript_guard.text.masking import NUL

    file = _assembled(0, Path("main.tex"), whole.view, whole.words,
                      whole.untitled.replace(NUL, " "), whole.regions, breaks=whole.breaks,
                      typed=tex, captions=whole.captions, glossaries=whole.glossaries)  # fmt: skip
    assert [tex[start:end] for start, end in whole.captions] == [
        "The reporting odds ratio (ROR) by drug."
    ]
    report = _judge([file], _Known(frozenset(), frozenset()), Path("."))
    assert not report.findings, [f.message for f in report.findings]


HEADLESS = (
    "**Abstract**\n\nThe reporting odds ratio (ROR) was raised.\n\n**Methods**\n\n"
    "The reporting odds ratio (ROR) was computed. The ROR and the PRR were raised.\n"
)


def test_a_manuscript_with_no_headings_is_read_as_one_text_and_says_so(project: Path) -> None:
    """Converted from Word with bold lines for headings: nothing tells the abstract from
    the main text, so a definition repeated in each is not reported, and G14 says why once,
    at drafting. A bold line is no heading. What is undefined is still reported."""
    report = written(project, HEADLESS, stage=DRAFTING)
    assert sorted((f.code, f.severity) for f in report.findings) == [
        ("abbreviation-undefined", "warn"),
        ("no-headings", "info"),
    ]
    (note,) = found(report, "no-headings")
    assert "abbreviation-redefined is not reported" in note
    headed = written(project, "# Methods\n\n" + HEADLESS, stage=DRAFTING)
    assert "abbreviation-redefined" in codes(headed)
    assert "no-headings" not in codes(headed)


@pytest.mark.parametrize("stage", [None, *(stage for stage in STAGES if stage != DRAFTING)])
def test_no_headings_is_said_at_drafting_only(project: Path, stage: str | None) -> None:
    """Basile, 2026-10-23: "No headings: a note once, at drafting". At any other stage, and
    where no stage is given, the paper is still read as one text, and nothing says so."""
    report = written(project, HEADLESS, stage=stage)
    assert sorted(f.code for f in report.findings) == ["abbreviation-undefined"], found(report)


def test_a_headless_supplement_says_nothing(project: Path) -> None:
    report = written(
        project, f"# Methods\n\n{PLAIN}\n", supplement="Supplementary text with no heading.\n"
    )
    assert not report.findings, found(report)


def test_a_clock_time_is_not_an_abbreviation(project: Path) -> None:
    """`11:00AM` is read as the words `11` and `00AM`, and `10:00 PM` has `PM` in it: both
    are the time of day."""
    report = written(
        project,
        "# Methods\n\nVisits ran from 8:30AM to 5:45PM. Doses were given at 10:00 PM, at "
        "12:30:15PM or at 7:15\nAM.\n",
    )
    assert not report.findings, found(report)


@pytest.mark.parametrize(
    "sentence",
    [
        "The PM was high at 10:00.",  # particulate matter, with a time of day near it
        "The dose was given at 9 AM.",  # a time with no minutes: a known gap
    ],
)
def test_what_is_near_a_clock_time_is_still_read(project: Path, sentence: str) -> None:
    report = written(project, f"# Methods\n\n{sentence}\n")
    assert codes(report) == {"abbreviation-undefined"}, found(report)


def test_a_heading_typed_in_capitals_is_not_an_abbreviation(project: Path) -> None:
    """A manuscript converted from Word has its headings as bold paragraphs, often in
    capitals, and its tables' column labels in a header row: none of their words is an
    abbreviation. A grid table's header cell may run over two lines."""
    report = written(
        project,
        f"**TITLE PAGE**\n\nA study of reports.\n\n**ABSTRACT**\n\n{PLAIN}\n\n"
        "**MATERIALS AND\nMETHODS**\n\n__RESULTS__\n\n"
        "| GROUP | MODEL 1 |\n|---|---|\n| women | 3 |\n\n"
        "+-------+----+\n| MODEL | N  |\n| 1     |    |\n+=======+====+\n| men   | 3  |\n"
        "+-------+----+\n"
        f"\n# Discussion\n\n{PLAIN}\n",
    )
    assert not report.findings, found(report)


@pytest.mark.parametrize(
    ("text", "reported"),
    [
        # A table's body: a baseline table's conditions are abbreviations.
        ("| Group | n |\n|---|---|\n| COPD | 12 |\n| CKD | 4 |\n", ["CKD", "COPD"]),
        ("+-------+----+\n| Group | n  |\n+=======+====+\n| COPD  | 3  |\n+-------+----+\n",
         ["COPD"]),
        # A list item and a plain paragraph in capitals.
        ("- COPD\n- CKD\n", ["CKD", "COPD"]),
        ("ICU\n", ["ICU"]),
        # A paragraph only partly bold.
        ("**ICU** stays were short.\n", ["ICU"]),
        # A header cell over two lines, read as one cell, which has small letters.
        ("+---------------+----+\n| Patients with | n  |\n| COPD          |    |\n"
         "+===============+====+\n| 3             | 4  |\n+---------------+----+\n",
         ["COPD"]),
    ],
)  # fmt: skip
def test_what_is_not_a_heading_in_capitals_is_still_read(
    project: Path, text: str, reported: list[str]
) -> None:
    report = written(project, f"# Results\n\n{text}")
    assert sorted(f.message.split()[0] for f in report.findings) == reported, found(report)


def test_a_cell_or_a_line_with_small_letters_is_still_read(project: Path) -> None:
    report = written(
        project,
        "# Results\n\n| Group | n |\n|---|---|\n| ICU stay | 12 |\n\nThe PRR was raised.\n",
    )
    assert sorted(f.message.split()[0] for f in report.findings) == ["ICU", "PRR"]


def test_a_defined_abbreviation_in_a_cell_in_capitals_is_a_use(project: Path) -> None:
    """The cell is not hidden: the abbreviation in it is used. What nobody defined goes
    unreported there, `HIV` here, which is a known gap."""
    report = written(
        project,
        "# Results\n\nThe relative risk (RR) was computed.\n\n| RR | HIV |\n|---|---|\n"
        "| 1.2 | 3 |\n",
    )
    assert not report.findings, found(report)


def test_a_word_in_capitals_too_long_for_a_short_form_is_not_reported(project: Path) -> None:
    report = written(project, "# Methods\n\nThe ABCDEFGHIJKLMNOP score was raised.\n")
    assert not report.findings, found(report)


def test_an_undefined_abbreviation_is_reported_where_it_is_first_used(project: Path) -> None:
    report = written(
        project,
        "# Methods\n\nThe ROR was computed.\n\nThe ROR compares groups.\n\nA raised ROR is "
        "a signal.\n",
    )
    (finding,) = report.findings
    assert finding.line == 3
    assert "3 times" in finding.message
    assert "in quotes" in finding.hint, "unquoted, YAML reads NO and ON as booleans"


def test_a_project_s_terms_are_names_here_too(project: Path) -> None:
    text = "# Methods\n\nABCB11 expression was raised.\n"
    assert codes(written(project, text)) == {"abbreviation-undefined"}
    configured(project, terms=["ABCB11"])
    assert not written(project, text).findings


def test_a_fenced_listing_is_not_read(project: Path) -> None:
    report = written(
        project, f"# Methods\n\n{PLAIN}\n\n```r\nROR <- (a * d) / (b * c)\n```\n"
    )
    assert not report.findings, found(report)


def test_a_heading_in_capitals_is_not_an_abbreviation(project: Path) -> None:
    report = written(project, f"# METHODS\n\n{PLAIN}\n\nRESULTS\n=======\n\n{PLAIN}\n")
    assert not report.findings, found(report)


@pytest.mark.parametrize(
    "line", ["2. DISCUSSION", "ABSTRACT", "1. INTRODUCTION", "1\\. INTRODUCTION",
             "MATERIALS AND METHODS:", "IV. RESULTS"],
)  # fmt: skip
def test_a_section_s_name_on_a_plain_line_in_capitals_is_not_an_abbreviation(
    project: Path, line: str
) -> None:
    """A paper typed in Word has its headings as plain paragraphs in capitals, "2.
    DISCUSSION", and the name was reported as an undefined abbreviation (the real-paper
    corpus). A line that is only a section's name, numbered or not, is a heading."""
    report = written(project, f"# Methods\n\n{PLAIN}\n\n{line}\n\n{PLAIN}\n")
    assert not report.findings, found(report)


@pytest.mark.parametrize(
    ("line", "reported"),
    [("2. ICU", ["ICU"]), ("DISCUSSION ICU", ["DISCUSSION", "ICU"]),
     ("The DISCUSSION was short.", ["DISCUSSION"])],
)  # fmt: skip
def test_a_line_that_is_more_than_a_section_s_name_is_still_read(
    project: Path, line: str, reported: list[str]
) -> None:
    report = written(project, f"# Methods\n\n{PLAIN}\n\n{line}\n")
    assert sorted(f.message.split()[0] for f in report.findings) == reported, found(report)


@pytest.mark.parametrize(
    "heading",
    [
        "Author contributions",
        "Authors' contributions",
        "Contributors",
        "Acknowledgements",
        "Acknowledgments",
        "Funding",
        "Competing interests",
        "Conflict of interest",
        "Declaration of interests",
        "CRediT authorship contribution statement",
        "Declaration of competing interest",
        "Role of the funding source",
        "Sources of funding",
        "Financial disclosure",
        "Author statement",
        # F1000's (Basile, 2026-12-15, "Add both labels").
        "Grant information",
    ],
)
def test_initials_and_funders_are_not_abbreviations(project: Path, heading: str) -> None:
    report = written(
        project,
        f"# Methods\n\n{PLAIN}\n\n# {heading}\n\nJB and CD analysed the data, funded by "
        "the NIHR and the ANR.\n",
    )
    assert not report.findings, found(report)


@pytest.mark.parametrize(
    "label", ["**Authors\\' contributions**", "**Author contributions:**", "__Funding__",
              "**Acknowledgements.**", "**Competing interests**:"],
)  # fmt: skip
def test_initials_after_a_bold_statement_label_are_not_abbreviations(
    project: Path, label: str
) -> None:
    """A Word paper runs its statements on from a bold label, under one Declarations
    heading or none: "**Authors' contributions** JMD, BC and CD designed the study". Its
    initials and funders were reported as abbreviations, one finding each; they are people
    and institutions as under a heading that names the statement. The label alone over its
    paragraph does the same, unless a heading stands under it; and the paragraph after a
    statement is the paper's again."""
    statement = "JB and CD analysed the data, funded by the NIHR and the ANR."
    report = written(project, f"# Methods\n\n{PLAIN}\n\n# Declarations\n\n{label} {statement}\n")
    assert not report.findings, found(report)
    alone = written(project, f"# Methods\n\n{PLAIN}\n\n# Declarations\n\n{label}\n\n{statement}\n")
    assert not alone.findings, found(alone)
    after = written(project, f"# Methods\n\n{PLAIN}\n\n{label} {statement}\n\nThe EMA agreed.\n")
    assert [f.message.split()[0] for f in after.findings] == ["EMA"], found(after)
    headed = written(project, f"# Methods\n\n{PLAIN}\n\n{label}\n\n# Results\n\n{statement}\n")
    assert sorted(f.message.split()[0] for f in headed.findings) == ["ANR", "CD", "JB", "NIHR"]


@pytest.mark.parametrize(
    "statement",
    ["# Authors' contributions\n\nJMD, BC and CD designed the study at UNICAEN.",
     "**Authors\\' contributions** JMD, BC and CD designed the study at UNICAEN.",
     "# CRediT authorship contribution statement\n\nJ-MD: methodology. BC and CD: analysis, "
     "at UNICAEN."],
    ids=["under a heading", "after a bold label", "CRediT, an initial with a hyphen"],
)  # fmt: skip
def test_the_initials_a_contributions_statement_names_are_people_everywhere(
    project: Path, statement: str
) -> None:
    """The author's paper says "by a single author (CD)" in its Methods, and its
    contributions statement names CD with the others: CD was reported undefined there. The
    initials a contributions statement names, two to four capitals, are people in a
    bracket that holds only such initials; "J-MD" is taken whole and as "JMD", and not as
    an `MD`, which is still reported. Anywhere else they are read as abbreviations (Basile,
    2026-11-10): BC in a sentence, and in a bracket with an institution or a mark. A
    longer word of capitals in the statement, an institution, is still reported where the
    text uses it, and so are the capitals of the acknowledgements and the funding."""
    hyphened = "J-MD; " if "J-MD" in statement else ""
    methods = (f"# Methods\n\nInterviews were run by a single author (CD), checked ({hyphened}"
               "JMD and CD) and coded [CD & JMD], with the CEMU and the ANR (MD). BC ran "
               "the site (UNICAEN, BC) and (BC?).\n\n")  # fmt: skip
    rest = "\n\n# Acknowledgements\n\nWe thank the CEMU.\n\n# Funding\n\nThe ANR paid.\n"
    report = written(project, methods + statement + rest)
    said = sorted(f.message.split()[0] for f in report.findings)
    assert said == ["ANR", "BC", "CEMU", "MD", "UNICAEN"], found(report)


def test_jama_s_additional_contributions_name_no_initials(project: Path) -> None:
    """JAMA's acknowledgements are titled "Additional contributions", and their capitals are
    institutions: an undefined "(NIH)" elsewhere is still reported (round 2 of #611)."""
    report = written(project, "# Methods\n\nThe data came from one centre (NIH).\n\n"
                     "## Additional contributions\n\nWe thank the staff of the NIH.\n")  # fmt: skip
    assert found(report) == [
        "NIH is used once in the main text as G14 reads it, and not defined there"
    ]


def test_what_a_bold_label_cannot_tell_apart(project: Path) -> None:
    """The limits DESIGN.md's Known gaps write down, as written: a label is told from a
    sentence's first words by what follows it, so a statement that goes on in a small letter
    is read as prose, a simple table whose first header cell names a statement is read as
    one, and bold words before a hard line break or a no-break space are a label. A bold word
    that goes on into its sentence across a line break pandoc prints as a space is that
    sentence's, as on its line: it was taken for a label, its paragraph's capitals left
    unreported."""

    def reported(text: str) -> list[str]:
        report = written(project, f"# Methods\n\n{PLAIN}\n\n{text}\n")
        return sorted(f.message.split()[0] for f in report.findings)

    assert reported("**Funding** this study was funded by the NIHR.") == ["NIHR"]
    assert reported("**Funding:** this study was funded by the NIHR.") == []
    assert reported("**Funding** of the NHS fell.") == ["NHS"]
    # A line break pandoc prints as a space, with one space or tab before it or none; a hard
    # one, two spaces or a backslash, leaves the bold words on a line of their own, a label.
    assert reported("**Funding**\nof the NHS fell.") == ["NHS"]
    assert reported("**Funding** \nof the NHS fell.") == ["NHS"]
    assert reported("**Funding**\t\nof the NHS fell.") == ["NHS"]
    assert reported("**Funding**  \nof the NHS fell.") == []
    assert reported("**Funding**\\\nof the NHS fell.") == []
    assert reported("**Funding**\nThe NIHR paid.") == []
    # Only a space or a tab is read past on the label's line: after a no-break space, the
    # bold words are a label.
    assert reported(f"**Funding**{chr(0xA0)}the NIHR paid.") == []
    table = "{}   Count\n------------------   -----\nNIHR                 3\n"
    assert reported(table.format("Source            ")) == ["NIHR"]
    assert reported(table.format("**Funding source**")) == []


def test_a_short_form_with_a_digit_not_used_again_is_a_question(project: Path) -> None:
    """Basile, 2026-11-29, "Report as a question": a gene's symbol beside its name, used
    nowhere else, is asked about, and never warned of; a short form with no digit is warned
    of; an entry of the list of abbreviations that nothing uses is warned of, its digit or
    not, as before; and a use ends the question."""
    text = "# Methods\n\nThe cannabinoid receptor 1 (CNR1) was read in the dune (QDL).\n"
    (asked,) = [f for f in written(project, text).findings if f.message.startswith("CNR1")]
    assert (asked.question, asked.severity, asked.code) == (True, "info", "abbreviation-unused")
    assert asked.message == (
        "CNR1 is defined and not used again in the main text as G14 reads it. Is it a name "
        "given once, as a gene's symbol is, to list among the abbreviations your readers know, "
        "or a short form to drop?")  # fmt: skip
    assert "known_abbreviations" in asked.hint and "cannabinoid" not in asked.hint
    assert asked.key == "G14|abbreviation-unused|CNR1@main|-"
    warned = written(project, text.replace("cannabinoid receptor 1 (CNR1)",
                                           "cannabinoid receptor (CNR)"))  # fmt: skip
    assert [(f.question, f.severity) for f in warned.findings
            if f.message.startswith("CNR ")] == [(False, "warn")]  # fmt: skip
    used = written(project, text + "\nCNR1 rose.\n")
    assert not [f for f in used.findings if f.message.startswith("CNR1")], found(used)
    listed = written(project, "# Abbreviations\n\nCNR1: cannabinoid receptor 1\n\n"
                              "# Methods\n\nThe dune held.\n")  # fmt: skip
    assert [(f.question, f.severity) for f in listed.findings
            if f.message.startswith("CNR1 is in the list")] == [(False, "warn")]  # fmt: skip


@pytest.mark.parametrize("label", ["# Grant information\n\n", "**Grant information:** "])
def test_f1000_s_grant_information_is_a_funding_statement(project: Path, label: str) -> None:
    """Basile, 2026-12-15 ("Add both labels"): F1000's "Grant information", under a heading or
    as a bold label, is read as a funding statement is: a funder named once with its acronym
    is not unused, and a funder's capitals are not abbreviations owed a definition."""
    report = written(
        project,
        f"# Methods\n\n{PLAIN}\n\n{label}Funded by the National Institutes of Health (NIH) "
        "and the ANR.\n",
    )
    assert not report.findings, found(report)


def test_a_funder_named_once_with_its_acronym_is_not_unused(project: Path) -> None:
    report = written(
        project,
        f"# Methods\n\n{PLAIN}\n\n# Funding\n\nFunded by the Agence Nationale de la "
        "Recherche (ANR).\n",
    )
    assert not report.findings, found(report)


def test_a_file_with_no_heading_continues_the_section_before_it(project: Path) -> None:
    """The build prints the files one after the other, so the funding statement that ends
    `main.md` is still the section when the next file opens without a heading."""
    report = written(
        project,
        f"# Methods\n\n{PLAIN}\n\n# Funding\n\nFunded by the ANR.\n",
        **{"2_more": "The NIHR paid for the second year.\n"},
    )
    assert not report.findings, found(report)


def test_a_reference_list_is_not_read(project: Path) -> None:
    report = written(
        project,
        f"# Methods\n\n{PLAIN}\n\n# References\n\n1. Smith J. The ROR in practice. JAMA.\n",
    )
    assert not report.findings, found(report)


@pytest.mark.parametrize(
    "title",
    [
        # Headings the audit knew and the sections did not.
        "# Literature cited",
        "# Reference list",
        # Word's conversion: a title in a block quote, numbered, a colon after it; and one
        # with a bookmark on it, a link (corpus papers converted from Word).
        "> **11. REFERENCES**:",
        "[**References**](#_Ref89712232)",
        # Read already, kept read.
        "References",
        "**References**",
        "**\\\nReferences**",
    ],
)
def test_a_reference_list_under_each_title_word_writes_is_not_read(
    project: Path, title: str
) -> None:
    """The journals' names and the capitals in the titles of a list under one of these were
    reported as undefined abbreviations on real papers (`NHANES`, `BMJ`)."""
    report = written(
        project,
        f"# Methods\n\n{PLAIN}\n\n{title}\n\nSmith J. The NHANES data. BMJ. 2020;1:1-2.\n",
    )
    assert not report.findings, found(report)


@pytest.mark.parametrize(
    "heading", ["## Reference list screening", "## Literature cited by the trials"],
)  # fmt: skip
def test_a_heading_that_only_opens_with_a_list_s_title_is_read(
    project: Path, heading: str
) -> None:
    """Round 1 of #623: "Reference list screening", a systematic review's subsection, was
    taken for the reference list by its opening words, and its prose was not read."""
    report = written(project, f"# Methods\n\n{heading}\n\nThe NHANES data were read.\n")
    assert sorted(f.message.split()[0] for f in report.findings) == ["NHANES"], found(report)


@pytest.mark.parametrize(
    "line",
    ["[**References**](#_Ref89712232) were read by two pharmacists.",
     "> References were read by two pharmacists."],
)  # fmt: skip
def test_a_link_or_a_quote_in_a_sentence_opens_no_reference_list(
    project: Path, line: str
) -> None:
    report = written(project, f"# Methods\n\n{line}\n\nThe NHANES data were used.\n")
    assert sorted(f.message.split()[0] for f in report.findings) == ["NHANES"], found(report)


def test_a_project_lists_what_it_leaves_undefined(project: Path) -> None:
    text = "# Results\n\nThe median was raised (IQR 2.1 to 4.3) by PCR.\n"
    assert len(found(written(project, text), "abbreviation-undefined")) == 2
    configured(project, language={"known_abbreviations": ["IQR", "PCR"]})
    assert not written(project, text).findings


def test_a_declared_guideline_is_a_name(project: Path) -> None:
    """The project's own guideline is named in its Methods, and is not shipped."""
    text = "# Methods\n\nReporting follows the DEMO-OBS checklist.\n"
    assert not written(project, text).findings


def test_a_known_abbreviation_the_author_defines_is_still_held_to_its_definition(
    project: Path,
) -> None:
    report = written(
        project,
        "# Methods\n\nDNA was extracted.\n\nDeoxyribonucleic acid (DNA) was then stored.\n",
    )
    assert codes(report) == {"abbreviation-used-before-defined"}


@pytest.mark.parametrize(
    "settings",
    [
        {"language": ["CI"]},
        {"language": {"known_abbreviations": "CI"}},
        {"language": {"known_abbreviations": [False, ["CI"], {"a": 1}]}},
        {"terms": 5},
        {"terms": [["a"], {"b": 1}]},
        {"reporting_guideline": [["a"], ["b"]]},
        {"reporting_guideline": [{"a": 1}]},
    ],
)
def test_a_setting_in_the_wrong_shape_does_not_stop_the_gate(
    project: Path, settings: dict
) -> None:
    """The schema reports the setting; G14 still reads the manuscript. A gate that raises
    is a failure, and this one has only warnings to give."""
    configured(project, **settings)
    report = written(project, "# Methods\n\nThe ROR was computed.\n")
    assert codes(report) == {"abbreviation-undefined"}


def test_nothing_here_fails_a_build(project: Path) -> None:
    report = written(
        project,
        "# Abstract\n\nThe ROR was raised.\n\n# Methods\n\nThe PRR was computed. The "
        "reporting odds ratio (ROR) and the reporting odds ratio (ROR) agree.\n",
    )
    assert len(report.findings) >= 3
    assert report.ok, "a reading that can be wrong advises; it does not stop a build"


def test_the_example_is_read_and_says_what_it_finds(project: Path) -> None:
    """Dogfooding. The example leaves `CI` undefined on purpose and says so in paper.yaml.
    Its Introduction uses ROR without defining it, which is a real slip in the example and
    stays one: its review records are tied to the text they read."""
    projekt, _ = load_project(project)
    report = check_language(projekt)
    assert report.ok
    assert [(f.code, f.line) for f in report.findings] == [("abbreviation-undefined", 23)]
    assert "ROR" in report.findings[0].message


# ---------------------------------------------------------------- a whole manuscript

REALISTIC = """---
title: "DILI with ICIs: a WHO VigiBase study"
---

# Abstract

**Background.** Immune checkpoint inhibitors (ICIs) cause drug-induced liver injury (DILI).
**Methods.** We queried VigiBase, the World Health Organization (WHO) pharmacovigilance
database. **Results.** ICIs were associated with DILI (IC025 1.2). **Conclusions.** DILI
reporting was raised.

# Introduction

Immune checkpoint inhibitors (ICIs) targeting programmed cell death protein 1 (PD-1) or its
ligand (PD-L1) have changed oncology [@smith2020]. Drug-induced liver injury (DILI) is a
known immune-related adverse event (irAE). In the KEYNOTE-189 trial, grade III-IV irAEs
occurred in 10% of patients. The FDA and EMA have issued warnings. We used the Medical
Dictionary for Regulatory Activities (MedDRA) and its Standardised MedDRA Queries (SMQs).

# Methods

VigiBase is maintained by the Uppsala Monitoring Centre (UMC). We computed the information
component (IC) and its 95% credibility interval; IC025 is the lower bound. Analyses used R
version 4.3.1 and SAS. Liver tests included ALT, AST and ALP, expressed as multiples of the
upper limit of normal (ULN). Patients with HBV or HCV infection were flagged. A sensitivity
analysis used the reporting odds ratio (ROR). An mAb was defined as a monoclonal antibody
(mAb). T2DM (type 2 diabetes mellitus) was a covariate. We followed STROBE. Time to onset
(TTO) was the delay between first dose and reaction. A P value < 0.05 was significant. In
Table 2, HRs are shown. See Figure S1 and Appendix A. I.V. administration and IV infusion
were pooled. Elderly (aged >= 65 years) patients were analysed separately. The U.S. reports
were compared with EU reports. OR 2.3 (95% CI 1.2-3.4). Non-ICI drugs were the comparator.
anti-PD-1 and anti-CTLA-4 agents were grouped. The Naranjo scale and RUCAM were applied.

# Results

The SMQ retrieved 1200 reports. The irAE was fatal in 5%. TTO was 42 days. ULN multiples
are in Table 2. The ROR agreed with the IC.

# Discussion

AI/ML methods were not used. COVID-19 vaccination did not confound. ICIs remain useful.
In the USA, the NIH funds such work. The UMC had no role. HBV reactivation was rare.

# Author contributions

BC and CD designed the study. SF supervised.

# Funding

Supported by INSERM and the ANR (grant ANR-21-CE17).
"""


def test_a_realistic_manuscript_is_reported_as_design_md_says(project: Path) -> None:
    """The measurement behind "every finding is a warning": 22 findings, 20 of them
    abbreviations a copy-editor would query and two of them names, a trial and a package.
    What the list leaves out matters as much: the title, the surnames and product names,
    the numerals, `P`, `R`, the initials and the funders."""
    report = written(project, REALISTIC)
    # The abbreviations only. The example's `paper.yaml` keeps to "hepatic injury", so this
    # text's "liver injury" is a finding of the other reading, held in test_vocabulary.py.
    reported = sorted(
        (f.code.removeprefix("abbreviation-"), f.message.split()[0])
        for f in report.findings
        if f.code.startswith("abbreviation-")
    )
    assert [f.message for f in report.findings if f.code == "term-avoided"] == [
        "'liver injury' is used 2 times; this paper's term is 'hepatic injury'"
    ]
    assert reported == [
        ("undefined", "AI"),
        ("undefined", "ALP"),
        ("undefined", "ALT"),
        ("undefined", "AST"),
        ("undefined", "EMA"),
        ("undefined", "FDA"),
        ("undefined", "HBV"),
        ("undefined", "HCV"),
        ("undefined", "HR"),
        ("undefined", "IC025"),  # in the abstract
        ("undefined", "IC025"),  # and in the main text
        ("undefined", "KEYNOTE-189"),  # a name, not an abbreviation
        ("undefined", "ML"),
        ("undefined", "NIH"),
        ("undefined", "OR"),
        ("undefined", "RUCAM"),
        ("undefined", "SAS"),  # a name, not an abbreviation
        ("unused", "DILI"),  # in the main text; the abstract uses its own
        ("unused", "PD-L1"),
        ("unused", "T2DM"),
        ("unused", "WHO"),  # in the abstract
        ("used-before-defined", "mAb"),
    ]
    assert report.counts["abbreviations_read"] == 31
    assert report.counts["abbreviations_defined"] == 15


# ---------------------------------------------------------------- one reading, two texts


def test_what_is_hidden_is_a_space_to_the_abbreviations_and_keeps_its_lines(
    project: Path,
) -> None:
    """A file is read once and each half of the gate takes its text from that reading.
    The vocabulary's keeps what is hidden as NUL. The abbreviations' has a space there, as
    it always had: with the NUL left in, a long form beside inline code is another long
    form, and a second definition "two meanings". Both keep every line break, or the line
    of a finding below is wrong: a listing's, which `mask` hides, and those of the front
    matter, of an equation set over three lines and of the reference list, which this
    module hides itself."""
    from manuscript_guard.gates.language import _file

    last = "The HR fell, and the PRR rose."
    text = (
        '---\ntitle: "A title"\nsubtitle: over three lines\n---\n\n'
        "# Methods\n\nThe hazard ratio (HR) was used. The hazard ratio `hr` (HR) was high.\n\n"
        "```\ncode\nmore code\n```\n\n$$\nx = y\n$$\n\n"
        f"{last}\n\n# References\n\n1. Smith J.\n2. Jones K.\n"
    )
    file = _file(0, Path("main.md"), text, [], False)
    assert "\x00" not in file.prose
    assert "\x00" in file.printed
    for reading in (file.prose, file.printed, file.spelt, _hidden(text)):
        assert len(reading) == len(text)
        assert [at for at, char in enumerate(reading) if char == "\n"] == file.breaks
    assert "Smith" not in file.printed, "the reference list is hidden from the vocabulary"

    report = written(project, text)
    (message,) = found(report, "abbreviation-redefined")
    assert "defined again" in message, "one meaning, not two"
    (undefined,) = [f for f in report.findings if f.code == "abbreviation-undefined"]
    assert undefined.line == text.split("\n").index(last) + 1, "below all that is hidden"


# ---------------------------------------------------------------- reading at any size


def test_unclosed_brackets_are_read_in_linear_time(assert_linear) -> None:
    def brackets(count: int) -> str:
        return "The ratio (ROR was raised " * count

    assert_linear(brackets, _definitions, 2000, "the definition scan, by unclosed bracket")


def test_unclosed_images_are_read_in_linear_time(assert_linear) -> None:
    def images(count: int) -> str:
        return "![" * count

    assert_linear(images, _hidden, 2000, "the reading of a file, by `![`")


def test_many_findings_are_made_in_linear_time(assert_linear) -> None:
    """One finding for each repeated definition, each with its line and its context: the
    line was counted from the top of the file each time, and the report copied."""
    from manuscript_guard.gates.language import _file, _judge, _Known

    nothing = _Known(frozenset(), frozenset())

    def repeated(count: int) -> list:
        text = "# Methods\n\n" + "The reporting odds ratio (ROR) was raised.\n" * count
        return [_file(0, Path("main.md"), text, [], False)]

    def judge(files: list) -> None:
        report = _judge(files, nothing, Path("."))
        # Each definition after the first is a redefinition, and nothing uses the first.
        assert len(report.findings) == len(files[0].definitions)

    assert_linear(repeated, judge, 500, "the findings, by repeated definition")


def test_many_statements_and_headings_are_read_in_linear_time(assert_linear) -> None:
    """Each statement run on from a bold label was set apart by scanning every region, and
    each label alone looked at every heading: a file of many was read in the square of its
    length (round 1 of #596)."""
    from manuscript_guard.gates.language import _file

    def labelled(count: int) -> str:
        return "# Methods\n\n**Funding:** the NIH.\n\n**Funding**\n\nThe NIH.\n\n" * count

    assert_linear(labelled, lambda text: _file(0, Path("main.md"), text, [], False), 300,
                  "the statements run on from a label, by statement and heading")  # fmt: skip


def test_a_statement_in_crlf_text_ends_with_its_paragraph() -> None:
    """A blank line written CRLF ends a paragraph too: else the first statement ran on to
    the end of the file and every abbreviation after it went unreported (round 1 of #596)."""
    from manuscript_guard.gates.language import _run_in_statements, _views

    text = "**Funding:** NIH.\r\n\r\nThe WHO data were used.\r\n"
    hidden, _code = _views(text)
    assert _run_in_statements(hidden, []) == [(0, text.index("\n"))]


def test_a_long_hyphenated_word_is_read_in_linear_time(assert_linear) -> None:
    from manuscript_guard.gates.language import _forms, _Known

    nothing = _Known(frozenset(), frozenset())

    def chained(count: int) -> str:
        return "-".join(["AB"] * count)

    # From 50 parts: reading every stretch of the word whole is cubic, and from 2,000 a
    # return of it would not fail this test but stall it for hours.
    assert_linear(chained, lambda token: _forms(token, set(), nothing), 50, "one word, by hyphen")


# ------------------------------------------------------------------- the title page

#: A title page as pandoc writes a Word paper's, its title a heading in the Title style's
#: place: authors in capitals with their degrees and marks, French affiliations in a
#: numbered list with their units and institutions, a note, the corresponding author.
FRENCH_TITLE_PAGE = (
    "# Pharmacology exam success in second-year medical students\n\n"
    "Ana MARTIN\\*^1^, Paul GIRARD, PharmD, MSc\\*^2,3^, Lea ROUX, MD, PhD^4^\n\n"
    "1.  Université Caen Normandie, UNICAEN, CEMU, F-14000 Caen, France\n\n"
    "2.  Normandie Univ, UNICAEN, INSERM U1237, UMR-S 1237, PhIND, Institut Blood and Brain "
    "\\@ Caen-Normandie (BB\\@C), GIP Cyceron, F-14000 Caen, France\n\n"
    "3.  Nagoya University Graduate School of Medicine, Department of International Medical "
    "Education, Nagoya, Japan.\n\n"
    "4.  Department of Pharmacology, CHU de Caen Normandie, F-14000 Caen, France\n\n"
    "\\*: These authors equally contributed to this work\n\n"
    "**Corresponding author**\n\n"
    "Dr. Lea ROUX, MD, PhD\n\n"
    "Pharmacology Department, CHU de Caen Normandie, 14033 Caen, France\n\n"
    "Email: <lea.roux@example.org>\n\n"
    "ORCID: 0000-0002-1825-0097\n\n"
)
BODY = (
    "# Introduction\n\nThe reporting odds ratio (ROR) was computed for each drug.\n\n"
    "# Methods\n\nThe ROR was compared between groups.\n"
)


def _named(report) -> set[str]:
    return {f.message.split()[0] for f in report.findings}


def test_a_title_page_like_the_author_s_gives_no_finding(project: Path) -> None:
    """The author's audit, 2026-11-12: a title page's departments, units and institutions,
    "INSERM U1237", "UMR-S", "CHU de Caen Normandie", "PhIND", "GIP Cyceron", and its
    authors' names in capitals were each an undefined abbreviation. The title page ends at
    the Abstract, and from there the paper is read as before."""
    text = FRENCH_TITLE_PAGE + "# Abstract\n\nThe NIH paid for it.\n\n" + BODY
    report = written(project, text)
    assert _named(report) == {"NIH"}, found(report)
    (finding,) = report.findings
    assert finding.line == text[: text.index("The NIH")].count("\n") + 1


@pytest.mark.parametrize("label", ["**Author information**",
                                   "**[Author Information]{.underline}**",
                                   "[Author information]{.underline}"])  # fmt: skip
def test_an_author_information_label_ends_no_title_page(project: Path, label: str) -> None:
    """"Author information" names a section (docx-socio-A2, Basile, 2026-11-14), and it is a
    title page's label too: over the affiliations, in bold or underlined, it ends no title
    page, and G14 reads none of the affiliations' short forms; nor does the title page end
    there read from the text as it is written, with the underline's markup in it, as G14's
    masked view of it hides (rounds 2 and 3 of #683)."""
    from manuscript_guard.text.blocks import find_headings
    from manuscript_guard.text.title_page import title_page_end

    text = (f"Ana Martin, Paul Girard\n\n{label}\n\n"
            "Department of Pharmacology, CHU de Caen, UNICAEN, Caen, France\n\n"
            "# Abstract\n\nThe NIH paid for it.\n\n" + BODY)  # fmt: skip
    assert _named(written(project, text)) == {"NIH"}
    assert title_page_end(text, find_headings(text)) == text.index("# Abstract")


@pytest.mark.parametrize("opening", ["# Introduction", "**Background**", "## 1. Main text"])
def test_without_an_abstract_the_title_page_ends_at_the_first_section(
    project: Path, opening: str
) -> None:
    """A paper with no abstract, a research letter, has its title page end at the first
    heading that names a section of the paper, and at a paragraph in bold that does."""
    text = FRENCH_TITLE_PAGE + opening + "\n\nThe CHU paid for it.\n"
    assert _named(written(project, text)) == {"CHU"}


@pytest.mark.parametrize(
    "salutation", ["Dear Editor,", "To the Editor:", "Sir,", "Dear Sir or Madam,"]
)
def test_a_letter_s_title_page_ends_at_its_salutation(project: Path, salutation: str) -> None:
    """A letter has no heading at all: its title page ends where the letter opens."""
    text = (
        "Pharmacology exam success\n\nAna Martin and Paul Girard\n\n"
        "Department of Pharmacology, CHU de Rouen, UNICAEN, Rouen, France\n\n"
        f"{salutation}\n\nWe read the report on the NIH survey with interest.\n"
    )
    assert _named(written(project, text)) == {"NIH"}


def test_a_title_page_ends_where_running_prose_begins(project: Path) -> None:
    """With no heading and no salutation, the title page ends at the first paragraph of
    prose, where it has two lines only a title page holds."""
    text = (
        "Pharmacology exam success\n\nAna MARTIN, MD^1^\n\n"
        "^1^ Department of Pharmacology, CHU de Rouen, Rouen, France\n\n"
        "We read the report on the NIH survey with interest.\n"
    )
    assert _named(written(project, text)) == {"NIH"}


def test_one_line_of_a_title_page_before_prose_is_read(project: Path) -> None:
    """Where prose ends it, one line only a title page holds is not enough: the opening is
    read whole, its CHU reported (DESIGN.md, Known gaps)."""
    text = (
        "Pharmacology exam success\n\nAna MARTIN\n\n"
        "Department of Pharmacology, CHU de Rouen, Rouen, France\n\n"
        "We read the report on the NIH survey with interest.\n"
    )
    assert {"CHU", "MARTIN", "NIH"} <= _named(written(project, text))


LISTS_ON_THE_TITLE_PAGE = [
    "Abbreviations: Food and Drug Administration (FDA); World Health Organization (WHO)",
    "**Abbreviations:**\n\nFDA: Food and Drug Administration\n\nWHO: World Health Organization",
    "**Abbreviations:** FDA: Food and Drug Administration\n\nWHO: World Health Organization",
    "Abbreviations: FDA, Food and Drug Administration; WHO, World Health Organization",
]


@pytest.mark.parametrize("listed", [*LISTS_ON_THE_TITLE_PAGE, "Abréviations : Agence "
                                    "nationale de sécurité du médicament (ANSM)"])  # fmt: skip
def test_a_list_of_abbreviations_on_the_title_page_is_read(project: Path, listed: str) -> None:
    """A journal may ask for the list on the title page (Pediatrics): it ends the title page
    and defines its entries, as it did before the title page was set aside (round 1 of
    #654)."""
    text = (
        "Pharmacology exam success\n\nAna MARTIN\n\n"
        "Department of Pharmacology, CHU de Rouen, Rouen, France\n\n"
        f"{listed}\n\n# Introduction\n\nThe "
        + " and the ".join(re.findall(r"\b[A-Z]{3,}\b", listed)) + " paid for it.\n"
    )
    report = written(project, text)
    assert _named(report) == set(), found(report)


@pytest.mark.parametrize("listed", LISTS_ON_THE_TITLE_PAGE)
def test_a_list_on_the_title_page_is_read_as_with_no_title_page(listed: str) -> None:
    """Whatever G14 makes of a list of abbreviations, it makes the same of one on the title
    page: an entry on the label's own line is no entry in either (DESIGN.md, Known gaps)."""
    from manuscript_guard.gates.language import _file, _judge, _Known

    nothing = _Known(frozenset(), frozenset())
    opening = ("Pharmacology exam success\n\nAna MARTIN\n\n"
               "Department of Pharmacology, CHU de Rouen, Rouen, France\n\n")  # fmt: skip
    text = f"{opening}{listed}\n\n# Introduction\n\nThe FDA and the WHO paid for it.\n"

    def read(opens: bool) -> list[tuple[str, str]]:
        report = _judge([_file(0, Path("main.md"), text, [], False, opens=opens)], nothing,
                        Path("."))  # fmt: skip
        return sorted((f.code, f.message.split()[0]) for f in report.findings
                      if f.message.split()[0] in ("FDA", "WHO"))  # fmt: skip

    assert read(True) == read(False)


def test_a_short_form_only_the_title_page_uses_again_is_said_so(project: Path) -> None:
    """Defined in the text and used again only on the title page, a short form is unused,
    and its hint says the title page's use was not counted (round 1 of #654)."""
    text = (
        "Pharmacology exam success\n\nAna MARTIN\n\n"
        "Department of Pharmacology, CHU de Rouen, Rouen, France\n\n# Introduction\n\n"
        "The Centre Hospitalier Universitaire (CHU) paid for it.\n\n"
        "The Food and Drug Administration (FDA) approved it.\n"
    )
    hints = {f.message.split()[0]: f.hint for f in written(project, text).findings}
    assert hints.keys() == {"CHU", "FDA"}
    assert "the title page uses it" in hints["CHU"]
    assert "title page" not in hints["FDA"]


def test_the_title_page_uses_an_entry_of_the_list_of_abbreviations(project: Path) -> None:
    """The list of abbreviations covers the title page's units and institutions too: an
    entry only the title page uses is used (Basile, 2026-11-12, "Yes, count it"). An entry
    nothing uses is still the list's to drop."""
    text = (
        "Pharmacology exam success\n\nAna MARTIN\n\n"
        "Department of Pharmacology, CHU de Rouen, UNICAEN, Rouen, France\n\n"
        "# Introduction\n\nNothing.\n\n# Abbreviations\n\n"
        "UNICAEN: Université de Caen Normandie\n\nFDA: Food and Drug Administration\n"
    )
    report = written(project, text)
    assert sorted((f.code, f.message.split()[0]) for f in report.findings) == [
        ("abbreviation-unused", "FDA")], found(report)
    (finding,) = report.findings
    assert "title page" not in finding.hint


def test_a_title_typed_as_a_heading_uses_an_entry_of_its_text_s_list(project: Path) -> None:
    """A title typed as a heading is the title page's too, and uses the paper's entry; the
    supplement's title page uses none of the paper's (round 2 of #654)."""
    page = "# Drug safety in the {} year\n\nAna MARTIN\n\nDepartment of Pharmacology, Rouen\n\n"
    listed = "# Abbreviations\n\nPACES: first year of health studies\n"
    report = written(project, page.format("PACES") + "# Introduction\n\nNone.\n\n" + listed)
    assert _named(report) == set(), found(report)
    report = written(project, "# Introduction\n\nNone.\n\n" + listed,
                     supplement=page.format("PACES") + "# Methods\n\nNone.\n")  # fmt: skip
    assert _named(report) == {"PACES"}, found(report)


def test_a_french_letter_s_title_page_is_not_read(project: Path) -> None:
    """A letter in French: its service and department, its salutation (round 1 of #654)."""
    text = (
        "Succès à l'examen de pharmacologie\n\nAna MARTIN et Paul GIRARD\n\n"
        "Service de Pharmacologie, Département de Pharmacologie, Caen, France\n\n"
        "Madame, Monsieur,\n\nNous avons lu le rapport du CHU avec intérêt.\n"
    )
    assert _named(written(project, text)) == {"CHU"}


def test_prose_wrapped_over_lines_is_read_as_one_paragraph(project: Path) -> None:
    """An opening paragraph wrapped over several lines is one block: read a line at a time,
    its lines that name a department and a faculty were a title page's, and hid its CHU
    (round 1 of #654)."""
    text = (
        "Teaching pharmacology to second-year students\n"
        "at the Department of Pharmacology, CHU de Rouen,\n"
        "and the Faculty of Medicine, Université de Rouen,\n"
        "was reviewed in 2021 and we found that it\n"
        "was less used than the faculty.\n\n# Introduction\n\nNothing.\n"
    )
    assert _named(written(project, text)) == {"CHU"}


def test_nothing_on_the_title_page_defines_or_uses(project: Path) -> None:
    """INSERM spelt out on the title page does not define the text's INSERM, and the
    title page's UNICAEN is no use of the text's definition."""
    text = (
        "Pharmacology exam success\n\nAna MARTIN^1^\n\n"
        "^1^ Institut national de la santé et de la recherche médicale (INSERM), UNICAEN, "
        "Caen, France\n\n# Abstract\n\nNone.\n\n# Introduction\n\n"
        "The INSERM paid for it, and the University of Caen (UNICAEN) hosted it.\n"
    )
    report = written(project, text)
    assert sorted((f.code, f.message.split()[0]) for f in report.findings) == [
        ("abbreviation-undefined", "INSERM"), ("abbreviation-unused", "UNICAEN")]


@pytest.mark.parametrize(
    "opening",
    [
        # Opening prose that names a university, with no title page above it.
        "Students of the University of Rouen sat the CHU exam in 2021.\n\n",
        "Pharmacology exam success\n\nWe taught at the University of Rouen, France, in 2021, "
        "with the CHU.\n\n",
        # A title alone, and a paper that opens on its Introduction.
        "Teaching at the CHU of Rouen University Hospital\n\n",
        "",
        # A Markdown paper whose title is in its front matter.
        "---\ntitle: Exam success\nauthor: Ana Martin\n---\n\n",
    ],
)
def test_a_paper_with_no_title_page_is_read_whole(project: Path, opening: str) -> None:
    text = opening + "# Introduction\n\nThe CHU paid for it.\n"
    assert _named(written(project, text)) == {"CHU"}


def test_a_title_page_over_600_words_is_read(project: Path) -> None:
    """Six hundred words is more than a title page holds, as `init --from` counts one: a
    longer run is read, as the paper's own text may be, and G14's title page finds none. What
    stands before the heading that names the Abstract asks no definition all the same
    (Basile, 2026-11-16, decision 28 and "No title page there", which set no limit to it), so
    its CHU is asked where the Abstract uses it too, once."""
    affiliations = "".join(f"^{at}^ Department of Pharmacology, CHU de Rouen, Rouen, France\n\n"
                           for at in range(1, 80))  # fmt: skip
    text = f"Exam success\n\nAna MARTIN^1^\n\n{affiliations}# Abstract\n\nThe CHU paid.\n"
    assert _file(0, Path("main.md"), text, [], False).title_page == 0
    assert found(written(project, text), "abbreviation-undefined") == [
        "CHU is used once in the abstract as G14 reads it, and not defined there"]


def test_the_supplement_s_title_page_is_not_read(project: Path) -> None:
    """The supplement opens on a title page of its own as often as the paper does."""
    supplement = FRENCH_TITLE_PAGE + "# Supplementary methods\n\nThe NIH paid for it.\n"
    report = written(project, "# Methods\n\nNothing.\n", supplement=supplement)
    assert _named(report) == {"NIH"}, found(report)


def test_only_the_first_file_of_the_paper_may_open_on_a_title_page(project: Path) -> None:
    """A second file of the paper continues it, and is read whole."""
    report = written(project, FRENCH_TITLE_PAGE + "# Abstract\n\nNone.\n",
                     zz_more=FRENCH_TITLE_PAGE + "# Methods\n\nNone.\n")  # fmt: skip
    assert "UNICAEN" in _named(report)


def test_the_title_page_is_found_in_linear_time(assert_linear) -> None:
    from manuscript_guard.text.blocks import find_headings
    from manuscript_guard.text.title_page import title_page_end

    def lines(count: int) -> str:
        return "Title\n\n" + "Department of X, CHU de Rouen\n\n" * count + "# Abstract\n"

    assert_linear(lines, lambda text: title_page_end(text, find_headings(text)), 200,
                  "the title page, by line")  # fmt: skip


# ------------------------------------------------- the keywords, a list of the Abstract's terms

#: An Abstract that defines COPD, its keywords under a heading of their own that list it, and
#: an Introduction that defines it again (round 1 of #689's review: `init --from` writes such a
#: heading where a run-in "Keywords:" ends the Abstract).
KEYWORDS_UNDER_A_HEADING = (
    "# Abstract\n\nIn chronic obstructive pulmonary disease (COPD), 77 of 412 fell.\n\n"
    "# Keywords\n\nCOPD; falls\n\n"
    "# Introduction\n\nChronic obstructive pulmonary disease (COPD) is common. COPD harms.\n"
)


def test_a_keywords_list_under_its_heading_is_read_with_the_abstract(project: Path) -> None:
    """The keywords are a list of the Abstract's terms, not a use in the main text: under a
    heading "Keywords" after the Abstract, their paragraph is read in the Abstract's scope,
    and COPD in it is no use before the Introduction defines it."""
    report = written(project, KEYWORDS_UNDER_A_HEADING)
    assert not found(report, "abbreviation-used-before-defined"), found(report)
    assert not found(report, "abbreviation-unused"), found(report)


def test_a_keywords_list_not_after_the_abstract_is_read_as_before(project: Path) -> None:
    """A "Keywords" heading after the reference list, or anywhere but after the Abstract,
    takes no scope of the section before it: its list is read as the main text, as before,
    so what it defines is defined there (round 2 of #689: it took the reference list's scope
    and was not read). A short form it lists asks no definition (decision 28)."""
    report = written(project, "# Introduction\n\nThe ROR rose.\n\n# References\n\n"
                              "Hicks A. 2004.\n\n# Keywords\n\nreporting odds ratio (ROR); "
                              "XQZ; falls\n")  # fmt: skip
    assert found(report, "abbreviation-used-before-defined") == [
        "ROR is used here, and defined later at manuscript/main.md:11"], found(report)
    assert not found(report, "abbreviation-undefined"), found(report)


def test_the_text_after_the_keywords_list_is_the_main_text(project: Path) -> None:
    """Only the list is the Abstract's: a paragraph after it under "Keywords", an
    Introduction with no heading of its own, is the main text, whose definitions the
    Methods use."""
    report = written(
        project,
        "# Abstract\n\nIn chronic obstructive pulmonary disease (COPD), 77 of 412 fell.\n\n"
        "# Keywords\n\nCOPD; falls\n\nThe body mass index (BMI) of older people varies.\n\n"
        "# Methods\n\nThe BMI was read from the records.\n",
    )
    assert not found(report, "abbreviation-undefined"), found(report)
    assert not found(report, "abbreviation-used-before-defined"), found(report)


# ------------------------------------------- short forms read as no short form (corpus round)


def test_another_meaning_given_in_each_note_is_reported_once(project: Path) -> None:
    """A paper of the real-paper corpus defined one short form once in its text and with
    another long form in each of six table notes: six findings of one meaning. Each other
    meaning is reported once, where it is first given, and a third meaning is a finding of
    its own; the text's own meaning given again is still "defined again". A meaning that
    differs by an apostrophe alone, "Kids' Quiet Scale", is another meaning to
    `_same_meaning`, reported once too, as DESIGN.md's Known gaps write down. The notes stand
    in the text here, under no table: a table's own note is compared with nothing outside it
    (Basile, 2026-11-21, "Table stands alone"), which the end of this test holds."""
    notes = "*Note.* KQS = Kids Quiet Scale short form.\n\n" * 3
    possessive = "*Note.* KQS = Kids' Quiet Scale.\n\n" * 2
    report = written(
        project,
        "# Methods\n\nThe Kids Quiet Scale (KQS) was given. The KQS held.\n\n" + notes
        + possessive + "The Kids Quiet Scale Short Forms (KQS) were also given.\n\nThe kids "
        "quiet score (KQS) was read.\n\nThe Kids Quiet Scale (KQS) was given again.\n",
    )
    assert found(report, "abbreviation-redefined") == [
        "KQS is defined as 'Kids Quiet Scale short form' here and as 'Kids Quiet Scale' at "
        "manuscript/main.md:3",
        "KQS is defined as 'Kids' Quiet Scale' here and as 'Kids Quiet Scale' at "
        "manuscript/main.md:3",
        "KQS is defined as 'kids quiet score' here and as 'Kids Quiet Scale' at "
        "manuscript/main.md:3",
        "KQS is defined again; it was defined at manuscript/main.md:3",
    ], found(report)
    lines = [f.line for f in report.findings if f.code == "abbreviation-redefined"]
    assert lines[0] == 5, "the other meaning is reported where it is first given"
    tabled = "".join(f"| Item | n |\n|---|---|\n| one | {n} |\n\n*Note.* KQS = Kids Quiet Scale "
                     "short form.\n\n" for n in range(3))  # fmt: skip
    report = written(project, "# Methods\n\nThe Kids Quiet Scale (KQS) was given. The KQS "
                              "held.\n\n" + tabled)
    (asked,) = [f for f in report.findings if f.code == "abbreviation-redefined"]
    assert asked.question and asked.line == 9, asked


@pytest.mark.parametrize(
    "cited",
    ["Fictional, 2014", "Fictional et al., 2014", "Fictional, 2014; Other & Made, 2015a"],
)
def test_a_citation_after_a_long_form_in_its_bracket_is_no_part_of_it(cited: str) -> None:
    """A paper of the real-paper corpus gave an instrument's short form, its name and its
    citation in one bracket, and the citation was read into the long form, and so as another
    meaning than a table note's. What follows the first semicolon is author-year citations
    typed as text, which the typed-citation reading reads as such, and no part of the long
    form. A semicolon before anything else, and a citation after a comma, leave the bracket
    whole: a limit DESIGN.md's Known gaps write down."""
    text = f"For instance, the QP2 (Quiet Profile 2; {cited}) scores were read."
    assert [(short, long) for _at, short, long in _definitions(text)] == [
        ("QP2", "Quiet Profile 2")]
    for kept in ("Quiet Profile 2; see Part 2", "Quiet Profile 2, Fictional, 2014"):
        text = f"For instance, the QP2 ({kept}) scores were read."
        assert [long for _at, _short, long in _definitions(text)] == [kept]


def test_a_citation_after_a_long_form_gives_no_second_meaning(project: Path) -> None:
    report = written(
        project,
        "# Methods\n\nThe QP2 (Quiet Profile 2; Fictional, 2014) was read. The QP2 held.\n\n"
        "| Item | n |\n|---|---|\n| QP2 | 3 |\n\n*Note.* QP2 = Quiet Profile 2.\n",
    )
    assert not found(report, "abbreviation-redefined"), found(report)


@pytest.mark.parametrize("designated", ["[ZK92]30", "\\[ZK92\\]30", "[ZK92]4"])
def test_a_catalogue_designation_is_no_short_form(project: Path, designated: str) -> None:
    """"[KX92]30", as an astronomy preprint of the real-paper corpus names the thirtieth
    source of a catalogue, was read as a definition of the catalogue's name whose long form
    was the words after it, and as a use. A form in square brackets with a digit straight
    after the closing one is neither, as typed or escaped as pandoc writes it from Word; one
    with a space before its number is read as before, a limit DESIGN.md's Known gaps write
    down."""
    other = designated.replace("30", "21").replace("]4", "]5")
    report = written(
        project,
        f"# Results\n\nThe outflow of the protostar {designated} is faint. The jets from "
        f"{designated} and {other} are seen.\n",
    )
    assert not report.findings, found(report)
    spaced = written(project, "# Results\n\nThe outflow of [ZK92] 30 is faint.\n")
    assert "ZK92" in " ".join(found(spaced, "abbreviation-undefined")), found(spaced)


def test_a_square_bracket_definition_before_a_flattened_citation_reads_as_a_designation(
    project: Path,
) -> None:
    """The limit of the rule above, as DESIGN.md's Known gaps write it down (review round 1
    of #717): a definition in square brackets with a citation's number flattened straight
    after it, as a PDF or plain text prints a superscript, is a designation by its typing,
    so it defines nothing and its short form is asked about as undefined. The same in round
    brackets defines."""
    square = written(project, "# Results\n\nThe C-reactive protein [CRP]12 was measured. "
                              "The CRP rose.\n")  # fmt: skip
    assert [f.message.split()[0] for f in square.findings] == ["CRP"], found(square)
    assert found(square, "abbreviation-undefined"), found(square)
    round_ = written(project, "# Results\n\nThe C-reactive protein (CRP)12 was measured. "
                              "The CRP rose.\n")  # fmt: skip
    assert not round_.findings, found(round_)


def test_a_latex_catalogue_designation_is_no_short_form(tmp_path: Path) -> None:
    """In LaTeX, the brackets typed bare and typed in mathematics, `$[$ZK92$]$12`, which
    prints "[ZK92]12" and leaves only "ZK92" to read."""
    from manuscript_guard.gates.language import _judge, _Known

    (tmp_path / "main.tex").write_text(
        "\\documentclass{article}\n\\begin{document}\n\\section{Results}\n"
        "The jets from [ZK92]21, and [ZK92]23. The source $[$ZK92$]$12 is faint.\n"
        "\\begin{tabular}{ll}\n$[$ZK92$]$30 & I \\\\\n\\end{tabular}\n\\end{document}\n",
        encoding="utf-8",
    )
    files = _latex_read(tmp_path, None)
    assert not [each for read in files for each in read.definitions], "nothing is defined"
    report = _judge(files, _Known(frozenset(), frozenset()), tmp_path)
    assert not report.findings, [f.message for f in report.findings]


@pytest.mark.parametrize(
    "joined", ["QMP_RATE", "QMP\\_RATE", "IOS_QMP", "QMP_DURA_12mth", "anti-QMP_RATE"]
)
def test_a_name_underscores_join_is_no_use_of_a_short_form(project: Path, joined: str) -> None:
    """A series' name in a table of an economics preprint of the real-paper corpus, a short
    form and a word joined by an underscore, was read as a use of the short form before the
    text defined it. A name whose parts
    underscores join, bare or escaped as Markdown writes one, is no use of any of its parts;
    a short form alone is, and so is one an emphasis mark encloses."""
    text = (f"# Results\n\n| Series | Loading |\n|---|---|\n| {joined} | 0.13 |\n\n"
            "The quarterly market price (QMP) rose. The QMP fell.\n")  # fmt: skip
    report = written(project, text)
    assert not report.findings, found(report)
    used = written(project, text.replace(joined, "_QMP_"))
    assert found(used, "abbreviation-used-before-defined"), found(used)


def test_a_short_form_used_only_in_names_underscores_join_is_unused(project: Path) -> None:
    """The limit of the rule above, as DESIGN.md's Known gaps write it down: a short form the
    paper defines and then writes only inside such names is defined and not used again."""
    report = written(project, "# Results\n\nThe quarterly market price (QMP) rose.\n\n"
                              "| Series | Loading |\n|---|---|\n| QMP_RATE | 0.13 |\n")  # fmt: skip
    assert found(report) == [
        "QMP is defined and not used again in the main text as G14 reads it"], found(report)


@pytest.mark.parametrize(
    ("cell", "said"),
    [("LOG_GDP-QMP", ["QMP is used here, and defined later at manuscript/main.md:7"]),
     ("LOG_QMP-IOS", ["IOS is used once in the main text as G14 reads it, and not defined "
                      "there"])],
)  # fmt: skip
def test_a_word_a_hyphen_joins_after_a_joined_name_is_read_on_its_own(
    project: Path, cell: str, said: list[str]
) -> None:
    """The limit DESIGN.md's Known gaps write down (review round 2 of #717): the name
    underscores join ends at a hyphen, so a word a hyphen joins after it is read on its own.
    QMP after "LOG_GDP-" is a use, before the text defines it; in "LOG_QMP-IOS", QMP is a
    part of the name and no use, and IOS after the hyphen is read, and never defined."""
    report = written(project, f"# Results\n\n| Series | Loading |\n|---|---|\n| {cell} | 0.13 "
                              "|\n\nThe quarterly market price (QMP) rose. The QMP fell.\n")
    assert found(report) == said, found(report)


def test_a_latex_name_underscores_join_is_no_use_of_a_short_form(tmp_path: Path) -> None:
    """In LaTeX, `QMP\\_RATE`, which the reader leaves as an underscore and a NUL."""
    from manuscript_guard.gates.language import _judge, _Known

    (tmp_path / "main.tex").write_text(
        "\\documentclass{article}\n\\begin{document}\n\\section{Results}\n"
        "\\begin{tabular}{ll}\nQMP\\_RATE & 0.13 \\\\\nIOS\\_QMP & 0.2 \\\\\n"
        "QMP\\_DURA\\_6-12mth & 0.1 \\\\\n\\end{tabular}\n"
        "The quarterly market price (QMP) rose. The QMP fell.\n\\end{document}\n",
        encoding="utf-8",
    )
    report = _judge(_latex_read(tmp_path, None), _Known(frozenset(), frozenset()), tmp_path)
    assert not report.findings, [f.message for f in report.findings]


# ---------------------------------------- the list of abbreviations typed in Word (2026-11-27)


def test_a_glossary_line_whose_tab_word_printed_as_a_space_defines_where_its_words_spell_it(
    project: Path,
) -> None:
    """docx-meta-2: Word's list of abbreviations puts a tab between the short form and its
    long form, which converted text prints as a space, "DTL Dutch Techcentre for Life Science
    (www.dtls.nl)". Under a glossary's heading such a line is an entry where the words after
    the short form spell it whole, its long form cut before the bracket; one whose words do
    not, "HANDS Handbook Handbook for the staff", and a sentence under the heading are not."""
    report = written(
        project,
        "# Abbreviations\n\nDTL Dutch Techcentre for Life Science (www.dtls.nl)\n\n"
        "RDA Research Data Alliance\n\nLO Local Office\n\nHANDS Handbook Handbook for the "
        "staff\n\nNPOS was set up in 2016.\n\n# Methods\n\nThe DTL and the RDA met. The HANDS "
        "and the NPOS were read.\n",
    )
    assert sorted((f.code, f.message.split()[0]) for f in report.findings) == [
        ("abbreviation-undefined", "HANDS"),
        ("abbreviation-undefined", "NPOS"),
        ("abbreviation-unused", "LO"),
    ], found(report)
    from manuscript_guard.gates import glossary

    text = "DTL Dutch Techcentre for Life Science (www.dtls.nl)\n"
    assert [(entry.short, entry.long) for entry in glossary.entries(text, text, (0, len(text)))] \
        == [("DTL", "Dutch Techcentre for Life Science")]  # fmt: skip
    # One word, as in the short form's bracket (decision D8; round 1 of #838).
    text = "HCQ Hydroxychloroquine\n"
    assert [(entry.short, entry.long) for entry in glossary.entries(text, text, (0, len(text)))] \
        == [("HCQ", "Hydroxychloroquine")]  # fmt: skip


# ------------------------------------ a statistical abbreviation defined later (2026-11-27)



def test_a_statistical_abbreviation_defined_later_was_not_used_before_its_definition(
    project: Path,
) -> None:
    """Decision D2, narrowed (Basile, 2026-11-27, "Narrow it to displays"; docx-psych-C4,
    tex-cs-lg-1): a form of the statistical list, which may stand undefined where the
    journal does not ask, is not used before its definition where only a table's or a
    figure's own text defines it later, SD in a table's note; where the running text spells
    it out later, the use before is used before its definition, as DOI's is; and where the
    journal asks the statistics defined, the note's SD is too."""
    methods = "# Methods\n\nThe mean (SD) age and the DOI of each record were read.\n\n"
    note = ("# Results\n\n| Group | Age |\n|---|---|\n| one | 54 |\n\n*Note.* The standard "
            "deviation (SD) of each group, and the digital object identifier (DOI).\n")
    spelt = ("# Results\n\nThe standard deviation (SD) was 12, and the digital object "
             "identifier (DOI) was kept. The SD and the DOI were read again.\n")

    def early(text: str) -> list[str]:
        return sorted(f.message.split()[0] for f in written(project, text).findings
                      if f.code == "abbreviation-used-before-defined")  # fmt: skip

    assert early(methods + note) == ["DOI"]
    assert early(methods + spelt) == ["DOI", "SD"]
    journal_asks(project, {"define_statistics": True})
    assert early(methods + note) == ["DOI", "SD"]


def test_a_statistical_abbreviation_a_latex_float_defines_later_was_not_used_before_it(
    tmp_path: Path,
) -> None:
    """The same in LaTeX: a table's float that defines SD in its caption after the text used
    it leaves the use alone, and the running text's later definition does not."""
    from manuscript_guard.gates.language import _asked, _judge, _Known, _shipped

    exact, lowered = _shipped()
    known = _asked(_Known(exact, lowered), False, frozenset())
    floated = ("\\begin{table}\n\\caption{Ages by group, and the standard deviation (SD) of "
               "each.}\n\\begin{tabular}{ll}\none & 54 \\\\\n\\end{tabular}\n\\end{table}\n")
    spelt = "The standard deviation (SD) was 12, and the SD held.\n"
    for later, said in ((floated, []), (spelt, ["SD"])):
        (tmp_path / "main.tex").write_text(
            "\\documentclass{article}\n\\begin{document}\n\\section{Methods}\nThe mean (SD) "
            f"age was read.\n\n\\section{{Results}}\n{later}\\end{{document}}\n",
            encoding="utf-8")  # fmt: skip
        report = _judge(_latex_read(tmp_path, None), known, tmp_path)
        assert [f.message.split()[0] for f in report.findings
                if f.code == "abbreviation-used-before-defined"] == said, later


def test_a_statistical_abbreviation_a_word_legend_defines_later_was_not_used_before_it(
    tmp_path: Path, capsys,
) -> None:
    """The same in the audit of a .docx: a table's legend typed as a paragraph, "Table 1.
    ...", that defines SD after the text used it leaves the use alone, and the running
    text's later definition does not."""
    import json
    import sys

    if shutil.which("pandoc") is None:
        pytest.skip("pandoc is not installed")
    sys.path.insert(0, str(Path(__file__).parent))
    from test_definition_shapes import _docx, _paragraph

    from manuscript_guard.cli import main

    legend = "Table 1. Ages by group; the standard deviation (SD) of each."
    spelt = "The standard deviation (SD) was 12, and the SD held."
    for at, (later, said) in enumerate(((legend, []), (spelt, ["SD"]))):
        paper = _docx(tmp_path / f"paper{at}.docx", [
            _paragraph("Methods", "Heading1"), _paragraph("The mean (SD) age was read."),
            _paragraph("Results", "Heading1"), _paragraph(later)])
        assert main(["audit", str(paper), "--json"]) in (0, 1)
        report = json.loads(capsys.readouterr().out)
        assert [f["message"].split()[0] for f in report["findings"]
                if f["code"] == "abbreviation-used-before-defined"] == said, later


# ------------------------------------------------- code pasted into a Word paper (2026-11-27)


def test_an_indented_code_block_is_hidden_and_a_list_item_s_paragraph_is_read(
    project: Path,
) -> None:
    """docx-psych-2: R pasted as a block indented four spaces after a blank line is a code
    block as pandoc reads one, and no word of it is a use or a definition. A list item's
    indented paragraph is the item's and is read; and, a limit written down in DESIGN.md's
    Known gaps, a block quote's own indented code, `>     SE <- 1`, is read too."""
    code = "    SE<-as.vector(fit)\n    #SE: Posterior Standard Deviation\n"
    report = written(project, f"# Methods\n\nWe fitted the model.\n\n{code}\nIt held.\n")
    assert not report.findings, found(report)
    report = written(project, "# Methods\n\n- The SE was kept.\n\n    SE: standard error\n")
    assert codes(report) == {"abbreviation-used-before-defined"}, found(report)
    report = written(project, "# Methods\n\n> The SE was kept.\n>\n>     SE: standard error\n")
    assert codes(report) == {"abbreviation-used-before-defined"}, found(report)


@pytest.mark.parametrize(
    "written_as",
    [
        # A list item of three paragraphs, as pandoc writes one (round 1 of #841).
        "-   The SE was kept.\n\n    It held.\n\n    SE: standard error\n",
        # A lettered, a roman and a bracketed item, as pandoc writes Word's lists.
        "a.  The SE was kept.\n\n    SE: standard error\n",
        "iv. The SE was kept.\n\n    SE: standard error\n",
        "A)  The SE was kept.\n\n    SE: standard error\n",
        "(1) The SE was kept.\n\n    SE: standard error\n",
        # A footnote's second paragraph.
        "The ratio was low.[^1]\n\n[^1]: The SE was kept.\n\n    SE: standard error\n",
        # A multiline table's row whose first cell is empty.
        "The SE was kept.\n\n-------------------------------------\n  Group       Note\n"
        "----------- -------------------------\n  one         It held.\n\n"
        "              The standard error (SE) of it.\n-------------------------------------\n",
    ],
    ids=["third paragraph", "lettered", "roman", "letter and bracket", "bracketed number",
         "footnote", "multiline table"],
)  # fmt: skip
def test_an_indented_paragraph_of_an_item_a_note_or_a_table_is_read(
    project: Path, written_as: str
) -> None:
    """Round 1 of #841: an indented paragraph is no code inside a list item, whatever its
    marker and its place among the item's paragraphs, inside a footnote, or in a table's
    row: the definition in it is read, so the use above it is used before it."""
    report = written(project, f"# Methods\n\n{written_as}")
    assert codes(report) == {"abbreviation-used-before-defined"}, found(report)


@pytest.mark.parametrize(
    ("written_as", "code"),
    [
        # A capital and a stop before one space, and a word of mixed case, open no item, as
        # pandoc 3.9 reads them: the indented paragraph under them is code.
        ("C. elegans strains were used.\n\n    SE <- 1\n    # SE: standard error\n", True),
        ("Mix. The cells were kept.\n\n    SE <- 1\n    # SE: standard error\n", True),
        # Words of roman letters that are no numeral as pandoc's `romanNumeral` reads one
        # open no item, so code indented as far as such an item's text would start is code
        # (round 3 of #841).
        ("civil. The cells grew.\n\n       SE <- 1\n       # SE: standard error\n", True),
        ("dim. The cells grew.\n\n     SE <- 1\n     # SE: standard error\n", True),
        ("ic. The cells grew.\n\n    SE <- 1\n    # SE: standard error\n", True),
        # An item whose text starts five in, which four spaces do not reach.
        ("xii. The cells were kept.\n\n    SE <- 1\n    # SE: standard error\n", True),
        # A capital and a stop before two spaces, and a roman numeral of capitals, open one.
        ("Q.  The SE was kept.\n\n    SE: standard error\n", False),
        ("IV. The SE was kept.\n\n    SE: standard error\n", False),
    ],
    ids=["capital and one space", "mixed case", "no numeral, civil", "no numeral, dim",
         "no numeral, ic", "item five in", "capital and two spaces",
         "roman capitals"],
)  # fmt: skip
def test_an_item_opens_as_pandoc_s_fancy_lists_open_one(
    project: Path, written_as: str, code: bool
) -> None:
    """Round 2 of #841: an item's marker, and how far its paragraphs are indented, are read as
    pandoc's fancy_lists reads them, so an indented paragraph is code where pandoc makes it a
    `CodeBlock` and the item's where pandoc keeps it in the item."""
    report = written(project, f"# Methods\n\n{written_as}")
    expected = set() if code else {"abbreviation-used-before-defined"}
    assert codes(report) == expected, found(report)

#: A table's note that defines its short forms by comma pairs (Basile, 2026-12-16, "Label or
#: run"): the AMA's, after a label, a semicolon dividing them; and with no label, a stop or
#: a semicolon dividing them, after a sentence or opening the paragraph, a long form of one
#: word, and pairs on two lines of a paragraph.
COMMA_NOTES = [
    "Abbreviations: HCQ, hydroxychloroquine; ICU, intensive care unit; BMI, body mass index.",
    "**Abbreviations:** HCQ, hydroxychloroquine; ICU, intensive care unit; BMI, body mass index.",
    "Counts are numbers of studies. HCQ, hydroxychloroquine.\nICU, intensive care unit. BMI,"
    " body mass index.",
    "HCQ, hydroxychloroquine; ICU, intensive care unit; BMI, body mass index",
]


@pytest.mark.parametrize("note", COMMA_NOTES)
def test_a_table_s_note_of_comma_pairs_defines_its_short_forms(project: Path, note: str) -> None:
    """"HCQ, hydroxychloroquine. ICU, intensive care unit." under a table defined nothing, so the
    table's short forms and the text's were reported as never defined (an author's paper,
    2026-12-16). The note defines each, for its table and for the text after it, and gives
    the text's meaning again as a caption may."""
    text = ("# Results\n\nWe pooled the studies of body mass index (BMI).\n\n"
            "| Outcome | Studies |\n|---|---|\n| HCQ | 4 |\n| ICU | 3 |\n| BMI | 2 |\n\n"
            f"Table: Outcomes of the studies.\n\n{note}\n\n# Discussion\n\n"
            "The HCQ, ICU and BMI results agree.\n")  # fmt: skip
    report = written(project, text)
    assert [f for f in report.findings if f.code.startswith("abbreviation")] == [], found(report)


@pytest.mark.parametrize(("text", "forms"), [
    ("We began. ICU, intensive care unit. Then we read the beds of the ICU.", {"ICU"}),
    ("Then in ICU, intensive care unit, we read the ICU.", {"ICU"}),
    ("Abbreviations: ICU, the beds.\n\nWe read the ICU.", {"ICU"}),
    ("However, the ICU was read. Thus, the beds of the ICU agreed.", {"ICU"}),
    ("Abbreviations: FDA, U.S. Food and Drug Administration.\n\nThe FDA paid.", {"FDA"}),
    ("Abbreviations: ICU, intensive care unit, BMI, body mass index.\n\nThe ICU and BMI agreed.",
     {"ICU", "BMI"}),
    ("Abbreviations: HR, hazard ratio (adjusted).\n\nThe HR rose.", {"HR"}),
])  # fmt: skip
def test_a_comma_pair_that_is_no_note_s_defines_nothing(
    project: Path, text: str, forms: set[str]
) -> None:
    """A lone pair at a sentence's start or inside a sentence, a label's pair whose words do
    not spell the short form, one whose long form holds a stop that ends no sentence, and
    pairs a comma divides define nothing: their forms stay never defined (Basile, 2026-12-16,
    "Label or run")."""
    report = written(project, f"# Results\n\n{text}\n")
    assert _named(report) == forms, found(report)


def test_comma_pairs_are_read_where_they_stand_in_a_run() -> None:
    """Each pair of a run is read where its short form stands, its long form the words after
    the comma; a single capital, "P, pia mater", is no short form and ends the run, a pair whose
    long form would run into a list item is none, and one whose long form runs past its line's
    end defines nothing. A run of one pair on each side of a single capital defines neither."""
    from manuscript_guard.gates.language import _comma_pairs

    assert _comma_pairs("QLR, quiet lake ratio; P, pia mater; WMR, wide marsh ratio.") == []

    text = ("fAstro, fibrous astrocyte; P, pia mater; SVZ, subventricular zone; VZ, ventricular\n"
            "zone.\n\nAbbreviations: CI, confidence\n- interval of the mean")  # fmt: skip
    assert _comma_pairs(text) == [(text.index("SVZ"), "SVZ", "subventricular zone")]


def test_a_comma_pair_whose_long_form_runs_past_its_line_defines_nothing(project: Path) -> None:
    """A pair with no divider at its line's end took the next line's words into its long form,
    "ICU, intensive care unit" over "Data are shown.", so G14 said ICU was defined again as
    "intensive care unit Data are shown" and never used (round 1 of #1118). A long form that
    runs past its line's end defines nothing, as after a sign, and the run is read on past it:
    OR, after a wrapped pair in a run with no label, defines (Basile, 2026-12-17, "Defines
    nothing")."""
    from manuscript_guard.gates.language import _comma_pairs

    text = ("# Results\n\nThe intensive care unit (ICU) was full.\n\n"
            "Abbreviations: CI, confidence interval; ICU, intensive care unit\nData are shown.\n")
    report = written(project, text)
    assert [f for f in report.findings if "ICU" in f.message] == [], found(report)

    run = "HCQ, hydroxychloroquine. ICU, intensive care\nunit; OR, odds ratio."
    assert _comma_pairs(run) == [(0, "HCQ", "hydroxychloroquine"),
                                 (run.index("OR"), "OR", "odds ratio")]  # fmt: skip
    wrapped = "ICU, intensive care\nunit; OR, odds ratio."
    assert _comma_pairs(wrapped) == [(wrapped.index("OR"), "OR", "odds ratio")]
