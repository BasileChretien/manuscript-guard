"""Where G2's findings point, and the parts of G2 no other test reached.

A mutation run on `gates/numbers.py` (December 2026) changed these lines and every test still
passed: a finding's gate, path, line or sentence dropped; the cap on the numbers listed per
file never reached; a LaTeX file's listings never judged; the share of numbers the project's
own rules accepted never weighed. Each test here fails on such a change."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
import yaml
from test_corruption import (
    _UPPER_BOUND,
    _coded_with,
    _harvested_here,
    _ledger,
    _point,
    _publish_text,
    _reads_the_ledger,
    _round_with,
    main_md,
)

from manuscript_guard.contracts import load_namespace, load_project
from manuscript_guard.digests import write_digest
from manuscript_guard.findings import INFO, WARN
from manuscript_guard.gates import check_numbers
from manuscript_guard.gates.numbers import (
    is_supplementary,
    printed_order,
    source_files,
)
from manuscript_guard.gates.numbers_file import PER_FILE_CAP
from manuscript_guard.keys import MAIN, NONE, digest, placed
from manuscript_guard.text.masking import front_matter_abstract, front_matter_problem

_CONTROLS = Path("manuscript") / "supplementary" / "S2_controls.md"


def _g2(root: Path):
    project, _report = load_project(root)
    namespace, results, literature, _loaded = load_namespace(project)
    return check_numbers(project, namespace, results, literature)


def _append(path: Path, text: str) -> None:
    path.write_text(path.read_text(encoding="utf-8") + text, encoding="utf-8")


def _line_of(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def _one(report, code: str, path: Path | None = None):
    [found] = [f for f in report.findings if f.code == code and (path is None or f.path == path)]
    return found


# ------------------------------------------------------------------ the cap on a file's list


@pytest.mark.parametrize("over", [0, 2])
def test_a_file_past_the_cap_lists_the_first_numbers_and_counts_the_rest(
    project: Path, over: int
) -> None:
    """A file of more loose numbers than the cap lists the cap's worth and says how many
    more there are, in one finding of its own; a file at the cap says nothing more."""
    loose = project / "manuscript" / "loose.md"
    sentences = [f"The ratio was {n}.37 in that group." for n in range(PER_FILE_CAP + over)]
    loose.write_text("# Results\n\n" + "\n\n".join(sentences) + "\n", encoding="utf-8")
    found = [f for f in _g2(project).findings
             if f.path == loose and f.code == "unclassified-number"]  # fmt: skip
    assert [f.line for f in found if f.line is not None] == [
        3 + 2 * n for n in range(PER_FILE_CAP)]  # fmt: skip
    summaries = [(f.gate, f.message, f.subject, f.sentence) for f in found if f.line is None]
    assert summaries == ([("G2", f"{over} further unbound number(s) in loose.md, not listed "
                           "individually", "further numbers in loose.md", NONE)]
                         if over else [])  # fmt: skip


# ------------------------------------------------------- where the findings of a binding point


def test_a_bindings_findings_point_at_it_in_the_supplement(project: Path) -> None:
    """A malformed binding, one to no key and one whose value would split its paragraph,
    each said with its gate, file, line, column and the sentence it stands in, which in a
    supplement is the supplement's."""
    _publish_text(project, "model.formula", "$$y = 2.1 x$$", quoted=False, label=True)
    page = project / _CONTROLS
    _append(page, "\n\nA {{results.Bad Key}} here.\n\nOf {{results.no.such.key}} cases.\n\n"
            "The model was {{results.model.formula}} in all.\n")  # fmt: skip
    text = page.read_text(encoding="utf-8")
    report = _g2(project)
    for code, raw, subject in (
        ("malformed-placeholder", "{{results.Bad Key}}", "{{results.Bad Key}}"),
        ("unresolved-binding", "{{results.no.such.key}}", "results.no.such.key"),
        ("value-splits-paragraph", "{{results.model.formula}}", "results.model.formula"),
    ):
        at = text.index(raw)
        found = _one(report, code)
        assert (found.gate, found.path, found.line) == ("G2", page, _line_of(text, at)), code
        assert (found.subject, found.at) == (subject, at), code
        assert found.sentence == placed(text, at, True) != placed(text, at, False), code
        if code != "malformed-placeholder":
            assert found.col == at - text.rindex("\n", 0, at), code
    assert _one(report, "unresolved-binding").message == (
        "{{results.no.such.key}} refers to a key that does not exist")


def test_a_typed_release_and_an_undeclared_threshold_point_at_their_files(
    project: Path,
) -> None:
    _coded_with(project, meddra="26.1")
    page = project / _CONTROLS
    _append(page, "\n\nEvents were coded with MedDRA version 26.1.\n")
    main = main_md(project)
    text = main.read_text(encoding="utf-8")
    main.write_text(text.replace("# Methods\n", "# Methods\n\nA two-sided p < 0.01 was taken "
                                 "as significant.\n", 1), encoding="utf-8")  # fmt: skip
    report = _g2(project)
    assert _one(report, "typed-dictionary-release").path == page
    assert _one(report, "threshold-undeclared").path == main


# ------------------------------------------------------------- the project's own rules, weighed


def _own_rules_accept(root: Path, others: int) -> None:
    """A manuscript of three numbers the project's own rules accept, two by a convention and
    one by a term, and `others` numbers nothing accepts."""
    paper = root / "paper.yaml"
    document = yaml.safe_load(paper.read_text(encoding="utf-8"))
    document["conventions"] = [{"id": "house-code", "pattern": r"\b4417\b", "why": "a code"}]
    document["terms"] = ["XQ-9"]
    paper.write_text(yaml.safe_dump(document, sort_keys=False, allow_unicode=True), "utf-8")
    folder = root / "manuscript"
    shutil.rmtree(folder / "supplementary")
    loose = ", ".join(f"{n + 2}.37" for n in range(others))
    main_md(root).write_text(f"# Results\n\nThe codes 4417 and 4417 were read beside XQ-9, "
                             f"and the ratios were {loose}.\n", encoding="utf-8")  # fmt: skip


@pytest.mark.parametrize(("others", "severity"), [(9, WARN), (10, INFO)])
def test_a_quarter_of_the_numbers_accepted_by_the_projects_own_rules_is_a_warning(
    project: Path, others: int, severity: str
) -> None:
    """Three numbers of twelve are a quarter, and warned of; three of thirteen are noted.
    Each rule is named with how many numbers it accepted, a term by the term."""
    _own_rules_accept(project, others)
    report = _g2(project)
    found = _one(report, "project-exemption")
    assert report.counts["numeric_atoms"] == 3 + others
    assert (found.gate, found.severity) == ("G2", severity)
    assert found.message == (
        f"3 of {3 + others} numbers were accepted by this project's own `conventions:` or "
        "`terms:`, not by the shipped rules — project:house-code (2); terms: xq-9 (1)")


# --------------------------------------------------------------------- no manuscript to read


@pytest.mark.parametrize(("aside", "said"), [
    (0, ""),
    (1, "; 1 such file is set aside by its name"),
    (2, "; 2 such files are set aside by their names"),
])  # fmt: skip
def test_a_folder_with_no_markdown_to_read_says_what_it_holds(
    project: Path, aside: int, said: str
) -> None:
    folder = project / "manuscript"
    shutil.rmtree(folder)
    folder.mkdir()
    (folder / "paper.qmd").write_text("# Draft\n", encoding="utf-8")
    (folder / "NOTES").write_text("to do\n", encoding="utf-8")
    for n in range(aside):
        (folder / f"_draft{n}.md").write_text("# Draft\n", encoding="utf-8")
    found = _one(_g2(project), "manuscript-empty")
    assert found.message == (
        "manuscript/ holds no Markdown file the gates read: they read every *.md in it and "
        "its subfolders, except one whose name, or a folder's above it, starts with '.' or "
        f"'_'{said}; it holds .qmd file(s), which are not read")
    assert (found.gate, found.path, found.subject, found.sentence) == (
        "G0", folder, "manuscript", NONE)


def test_a_manuscript_folder_outside_the_project_is_named_by_its_path(
    project: Path, tmp_path: Path
) -> None:
    elsewhere = tmp_path / "elsewhere"
    paper = project / "paper.yaml"
    _append(paper, f"\npaths:\n  manuscript: {elsewhere.as_posix()}\n")
    found = _one(_g2(project), "manuscript-empty")
    assert found.message == f"there is no manuscript folder: {elsewhere} does not exist"


# ------------------------------------------------------------------------------ code blocks


def test_a_latex_files_listings_are_judged_where_they_stand(project: Path) -> None:
    """A number a listing prints, under the Results, is a finding at its own line; a verbatim
    block with numbers in it is said to be unread, by the line it opens on. The file opens
    on a blank line, and the second listing's line is counted on from the first's."""
    folder = project / "manuscript"
    shutil.rmtree(folder)
    folder.mkdir()
    entry = folder / "main.tex"
    text = ("\n\\documentclass{article}\n\\usepackage{listings}\n\\begin{document}\n"
            "\\section{Methods}\nThe code was run once.\n\\section{Results}\n"
            "The code printed its result.\n\\begin{lstlisting}[language=Python]\nx = 1\n"
            'print("p < 0.05 held")\n\\end{lstlisting}\nIt was run again.\n\n'
            "\\begin{verbatim}\nseed 2024\n\\end{verbatim}\n\\end{document}\n")  # fmt: skip
    entry.write_text(text, encoding="utf-8")
    report = _g2(project)
    printed = _one(report, "code-block-text-number")
    assert (printed.gate, printed.path, printed.line) == (
        "G2", entry, _line_of(text, text.index("print(")))
    unread = _one(report, "code-block-unread")
    opens = _line_of(text, text.index("\\begin{verbatim}"))
    assert (unread.gate, unread.path, unread.line) == ("G2", entry, opens)
    assert unread.message.startswith(f"listing at line {opens} contains numbers")


_RAW = ("<w:p><w:r><w:t>" + "A paragraph typed straight into the document. " * 4
        + "</w:t></w:r></w:p>")


def test_a_raw_block_after_the_front_matter_is_said_and_the_blocks_after_it_are_read(
    project: Path,
) -> None:
    """A raw block in the front matter reaches no document and is passed over; one that
    opens on the line after it is said, with its line and the start of what it holds, and
    the blocks after both are still read."""
    page = project / "manuscript" / "code.md"
    text = ("---\ntitle: Code\nheader-includes: |\n  ```{=latex}\n  \\usepackage{amsmath}\n"
            f"  ```\n---\n```{{=openxml}}\n{_RAW}\n```\n\n# Results\n\n```julia\n"
            "seed = 2024\n```\n")  # fmt: skip
    page.write_text(text, encoding="utf-8")
    report = _g2(project)
    raw = _one(report, "raw-block", page)
    opens = _line_of(text, text.index("```{=openxml}"))
    assert (raw.gate, raw.line, raw.context) == ("G2", opens, _RAW[:160])
    assert raw.message.startswith(f"a raw {{=openxml}} block at line {opens} is written")
    unread = _one(report, "code-block-unread", page)
    assert unread.message.startswith(
        f"fenced block at line {_line_of(text, text.index('```julia'))} contains numbers")


def test_a_number_a_fenced_block_prints_is_said_at_its_line(project: Path) -> None:
    """Under the Results, a number a listing prints is a claim, at the line it is on. The
    file opens on a blank line, which the line counts."""
    page = project / "manuscript" / "code.md"
    text = ('\n# Results\n\nThe code printed this.\n\n```python\nx = 1\nprint("p < 0.05 held")\n'
            "```\n\nThen this.\n\n```julia\nseed = 2024\n```\n")  # fmt: skip
    page.write_text(text, encoding="utf-8")
    report = _g2(project)
    printed = _one(report, "code-block-text-number", page)
    assert (printed.gate, printed.line) == ("G2", _line_of(text, text.index("print(")))
    unread = _one(report, "code-block-unread", page)
    opens = _line_of(text, text.index("```julia"))
    assert unread.line == opens + 1
    assert unread.message.startswith(f"fenced block at line {opens} contains numbers")


# ---------------------------------------------------------------- numbers in paper.yaml's prose


def test_a_number_in_paper_yamls_title_and_keywords_is_said_with_its_sentence(
    project: Path,
) -> None:
    """A title is no Methods: `p < 0.05` in it is no threshold the author chose. With no
    short title, the keywords are still read; a keyword is reworded, a title may be bound."""
    paper = project / "paper.yaml"
    document = yaml.safe_load(paper.read_text(encoding="utf-8"))
    title = ("Reporting of hepatic injury with example-drug at p < 0.05: a disproportionality "
             "analysis of a synthetic spontaneous reporting database, read again in full with "
             "its controls")
    document["title"] = title
    document.pop("short_title")
    document["keywords"] = ["pharmacovigilance", "hepatotoxicity in 4.37% of reports"]
    paper.write_text(yaml.safe_dump(document, sort_keys=False, allow_unicode=True), "utf-8")
    found = {f.message.split(" in paper.yaml ")[1]: f for f in _g2(project).findings
             if f.path == paper and f.code == "unclassified-number"}  # fmt: skip
    assert sorted(found) == ["`keywords` is not bound to any source",
                             "`title` is not bound to any source"]  # fmt: skip
    said = found["`title` is not bound to any source"]
    assert len(title) > 160 and said.context == title[:160]
    assert said.at == title.index("0.05") and said.sentence == digest(MAIN, f"title: {title}")
    assert "bind it, {{results.<key>}}" in said.hint
    keyword = found["`keywords` is not bound to any source"]
    assert "reword the keyword" in keyword.hint and "bind it" not in keyword.hint
    said = "hepatotoxicity in 4.37% of reports"
    assert (keyword.context, keyword.at) == (said, said.index("4.37"))


# ------------------------------------------------------- where G2's other findings point


def test_an_unreadable_header_and_a_header_abstract_point_at_their_lines(
    project: Path,
) -> None:
    main = main_md(project)
    text = main.read_text(encoding="utf-8")
    broken = text.replace("---\n", "---\nkeywords: [one, two\n", 1)
    main.write_text(broken, encoding="utf-8")
    reason, line = front_matter_problem(broken)
    found = _one(_g2(project), "front-matter-unreadable")
    assert (found.path, found.line, found.context) == (main, line, reason)

    words = "An abstract typed into the front matter, which the build never prints. " * 3
    main.write_text(text.replace("---\n", f"---\nabstract: {words}\n", 1), encoding="utf-8")
    line, said = front_matter_abstract(main.read_text(encoding="utf-8"))
    found = _one(_g2(project), "front-matter-abstract")
    assert len(said) > 120 and (found.line, found.context) == (2, said[:120])


def _fragment(root: Path) -> Path:
    return next((root / "results").glob("*.json"))


def test_a_value_of_words_and_a_forged_table_cell_point_at_the_results_file(
    project: Path,
) -> None:
    _publish_text(project, "spin.conclusion", "The drug causes liver failure")
    fragment = _fragment(project)
    document = json.loads(fragment.read_text(encoding="utf-8"))
    key = next(iter(document["tables"]))
    document["tables"][key]["rows"][0][2] = "412"
    document["tables"][key]["composed"] = [
        entry for entry in document["tables"][key].get("composed", [])
        if not (entry.get("row") == 0 and entry.get("column") == 2)
    ]  # fmt: skip
    fragment.write_text(json.dumps(document, indent=2), encoding="utf-8")
    write_digest(fragment)
    report = _g2(project)
    words = _one(report, "prose-as-value")
    assert (words.gate, words.severity, words.path) == ("G2", WARN, fragment)
    cell = _one(report, "unemitted-table-number")
    assert (cell.gate, cell.path) == ("G2", fragment)


def test_an_unplaced_table_is_told_how_to_be_working_output_by_where_it_came_from(
    project: Path,
) -> None:
    """A table `harvest` wrote is made working output in harvest.yaml, an emitted one in the
    analysis, whichever else the project harvested."""
    _harvested_here(project)
    codes = project / "manuscript" / "supplementary" / "S1_code_lists.md"
    codes.write_text(codes.read_text(encoding="utf-8").replace("{{table.outcome_codes}}", ""),
                     encoding="utf-8")  # fmt: skip
    found = {f.message: f for f in _g2(project).findings if f.code == "unplaced-table"}
    harvested = found["table 'est' is emitted but no source file places it"]
    emitted = found["table 'outcome_codes' is emitted but no source file places it"]
    assert harvested.hint == ("write {{table.est}} where it belongs, or give its entry of "
                              "harvest.yaml `quoted: false` if it is working output")
    assert emitted.hint == ("write {{table.outcome_codes}} where it belongs, or emit it with "
                            "quoted=False if it is working output")
    assert emitted.gate == harvested.gate == "G2"
    assert emitted.path.suffix == ".json" and emitted.path != harvested.path
    assert _g2(project).counts["tables_unplaced"] == 2


def test_ledger_entries_quoted_nowhere_point_at_the_ledger(project: Path) -> None:
    _reads_the_ledger(project)
    ledger = _ledger(project)
    _append(ledger, _UPPER_BOUND)
    report = _g2(project)
    read = _one(report, "literature-read-by-analysis")
    unused = _one(report, "unused-literature")
    assert (read.gate, read.severity, read.path) == ("G2", INFO, ledger)
    assert (unused.gate, unused.severity, unused.path) == ("G2", WARN, ledger)
    key = "background.class_ror_high"
    assert unused.message == f"literature key {key!r} is never quoted"
    assert unused.hint == ("remove the entry, or quote it; where the analysis reads it, read it "
                           f'with em.literature("{key}") in Python or em$literature("{key}") in '
                           "R, which counts it as in use")
    assert (report.counts["literature_unused"], report.counts["literature_read_by_analysis"]) \
        == (1, 1)


def _add_value(root: Path, key: str, display: str, *, quoted: bool) -> Path:
    fragment = _fragment(root)
    document = json.loads(fragment.read_text(encoding="utf-8"))
    document["values"][key] = {"value": display, "display": display, "quoted": quoted}
    fragment.write_text(json.dumps(document, indent=2), encoding="utf-8")
    write_digest(fragment)
    return fragment


def test_a_quoted_result_nothing_references_points_at_its_results_file(project: Path) -> None:
    before = _g2(project).counts
    fragment = _add_value(project, "extra.count", "7", quoted=True)
    report = _g2(project)
    found = _one(report, "unquoted-result")
    assert (found.gate, found.path) == ("G2", fragment)
    assert found.message == ("results key 'extra.count' is declared as quoted but nothing "
                             "references it")
    assert found.hint == ("reference it as {{results.extra.count}}, or mark it quoted=false in "
                          "the analysis to declare it an intermediate")
    assert (report.counts["results_quoted"], report.counts["results_uncovered"]) == (
        before["results_quoted"] + 1, before["results_uncovered"] + 1)


@pytest.mark.parametrize(("cell", "said"), [("1,234", False), ("1234", False), ("1235", True)])
def test_a_table_cell_may_drop_the_thousands_separator_of_a_published_value(
    project: Path, cell: str, said: bool,
) -> None:
    fragment = _add_value(project, "extra.total", "1,234", quoted=False)
    document = json.loads(fragment.read_text(encoding="utf-8"))
    key = next(iter(document["tables"]))
    document["tables"][key]["rows"][0][2] = cell
    document["tables"][key]["composed"] = [
        entry for entry in document["tables"][key].get("composed", [])
        if not (entry.get("row") == 0 and entry.get("column") == 2)
    ]  # fmt: skip
    fragment.write_text(json.dumps(document, indent=2), encoding="utf-8")
    write_digest(fragment)
    codes = [f.code for f in _g2(project).findings]
    assert ("unemitted-table-number" in codes) is said


def test_a_path_outside_the_manuscript_folder_is_no_supplement(tmp_path: Path) -> None:
    folder = tmp_path / "manuscript"
    assert not is_supplementary(folder, tmp_path / "supplementary" / "S1.md")
    assert is_supplementary(folder, folder / "supplementary" / "S1.md")


# ---------------------------------------------------------------- the files and what they hold


def test_the_build_prints_a_documents_files_by_their_names_whatever_their_folders() -> None:
    """The supplement's files by name; the main text's with `main.md` first, then by name."""
    folder = Path("manuscript")
    later, sooner = folder / "a" / "z.md", folder / "b" / "a.md"
    assert printed_order([later, sooner], supplementary=True) == [sooner, later]
    main = folder / "main.md"
    assert printed_order([later, main, sooner], supplementary=False) == [main, sooner, later]


def test_the_main_text_goes_on_past_the_supplement(tmp_path: Path) -> None:
    """Read for the main text alone, a file whose name sorts after `supplementary/` is still
    read."""
    (tmp_path / "supplementary").mkdir()
    for name in ("a.md", "supplementary/s1.md", "z.md"):
        (tmp_path / name).write_text("# Text\n", encoding="utf-8")
    assert source_files(tmp_path, main_text_only=True) == [tmp_path / "a.md", tmp_path / "z.md"]


def test_each_count_of_g2_rises_by_what_one_more_file_holds(project: Path) -> None:
    """One more file, with two bindings and a number of each kind the shipped rules accept,
    adds one to each count."""
    before = _g2(project).counts
    page = project / "manuscript" / "zz_counted.md"
    page.write_text("# Results\n\nAs Table 1 shows, the ratio was {{results.ror.point}} "
                    "(95% CI {{results.ror.ci_low}} to 5.12) in COVID-19.\n",
                    encoding="utf-8")  # fmt: skip
    after = _g2(project).counts
    counted = ("source_files", "bindings", "atoms_term", "atoms_structural", "atoms_convention")
    assert {name: after[name] - before[name] for name in counted} == {
        "source_files": 1, "bindings": 2, "atoms_term": 1, "atoms_structural": 1,
        "atoms_convention": 1}  # fmt: skip


def test_a_listing_under_the_methods_keeps_the_rules_of_the_methods(project: Path) -> None:
    """Under the Methods, `p < 0.05` printed by a listing is the threshold chosen, as in the
    prose; the ratio beside it is still said."""
    page = project / "manuscript" / "code.md"
    text = ('\n# Methods\n\nThe code was run once.\n\n```python\nx = 1\n'
            'print("p < 0.05 held")\nprint("ratio 2.37 held")\n```\n')  # fmt: skip
    page.write_text(text, encoding="utf-8")
    printed = [f.line for f in _g2(project).findings
               if f.path == page and f.code == "code-block-text-number"]  # fmt: skip
    assert printed == [_line_of(text, text.index("ratio"))]


def test_a_value_holding_a_lone_carriage_return_splits_its_paragraph(project: Path) -> None:
    _publish_text(project, "model.note", "2.1\r3.4", quoted=False, label=True)
    _append(main_md(project), "\n\nThe note was {{results.model.note}} in all.\n")
    found = _one(_g2(project), "value-splits-paragraph")
    assert found.message == ("{{results.model.note}} prints a line break into its paragraph, "
                             "where it can break the paragraph in parts in Word")


def test_a_number_in_a_hand_written_table_of_the_supplement_is_said_as_one(
    project: Path,
) -> None:
    """Its message names the table row, its context is the first 160 characters of the row,
    and its sentence is the supplement's."""
    page = project / _CONTROLS
    row = "| " + "a group of reports read again " * 6 + "| 12.5 |"
    _append(page, f"\n\n| Group | Ratio |\n|---|---|\n{row}\n")
    text = page.read_text(encoding="utf-8")
    found = _one(_g2(project), "hand-authored-table", page)
    at = text.index("12.5")
    assert found.message == "'12.5' in a hand-written table row"
    assert len(row) > 160 and found.context == row[:160]
    assert found.sentence == placed(text, at, True) != placed(text, at, False)


def test_an_interval_quoted_upper_bound_first_points_at_its_file(project: Path) -> None:
    main = main_md(project)
    text = main.read_text(encoding="utf-8")
    quoted = "{{results.ror.ci_low}} to {{results.ror.ci_high}})."
    reversed_ = "{{results.ror.ci_high}} to {{results.ror.ci_low}})."
    main.write_text(text.replace(quoted, reversed_, 1), encoding="utf-8")
    found = _one(_g2(project), "interval-reversed")
    assert (found.gate, found.path) == ("G2", main)


def test_a_dataset_date_is_held_to_the_english_paper_yaml_declares(project: Path) -> None:
    paper = project / "paper.yaml"
    paper.write_text(paper.read_text(encoding="utf-8").replace(
        "english_variant: en-GB", "english_variant: en-US"), encoding="utf-8")  # fmt: skip
    found = _one(_g2(project), "dataset-date-english")
    assert found.message == ("results.dataset.reports.extracted is printed '3 August 2026', and "
                             "paper.yaml declares en-US, which prints 'August 3, 2026'")


def test_a_project_that_declares_no_parameter_is_not_told_its_threshold_is_undeclared(
    project: Path,
) -> None:
    fragment = _fragment(project)
    document = json.loads(fragment.read_text(encoding="utf-8"))
    for value in document["values"].values():
        if value.get("role") == "parameter":
            del value["role"]
    fragment.write_text(json.dumps(document, indent=2), encoding="utf-8")
    write_digest(fragment)
    main = main_md(project)
    main.write_text(main.read_text(encoding="utf-8").replace(
        "# Methods\n", "# Methods\n\nA two-sided p < 0.01 was taken as significant.\n", 1),
        encoding="utf-8")  # fmt: skip
    assert "threshold-undeclared" not in {f.code for f in _g2(project).findings}


def test_an_emitted_caption_that_opens_with_another_number_is_said(project: Path) -> None:
    fragment = _fragment(project)
    document = json.loads(fragment.read_text(encoding="utf-8"))
    table = document["tables"]["baseline"]
    table["caption"] = "Table 9. " + table["caption"]
    fragment.write_text(json.dumps(document, indent=2), encoding="utf-8")
    write_digest(fragment)
    main = main_md(project)
    text = main.read_text(encoding="utf-8")
    found = _one(_g2(project), "caption-names-another")
    assert (found.path, found.line) == (main, _line_of(text, text.index("{{table.baseline}}")))
    assert found.message == ("the caption emitted for {{table.baseline}} opens with 'Table 9', "
                             "which is Table 1 in the main text")


def test_a_replys_bindings_resolve_against_the_results_and_name_a_refused_entry(
    project: Path,
) -> None:
    """In a reply to the reviewers, a binding to a published result is no finding, and one to a
    ledger entry the schema refuses says that it is refused, and in which file."""
    ledger = project / "literature" / "ledger.yaml"
    document = yaml.safe_load(ledger.read_text(encoding="utf-8"))
    del document["entries"][0]["locator"]
    ledger.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")
    _round_with(project, [_point(
        response="The ratio is now {{results.ror.point}}, against "
                 "{{lit.background.reported_incidence}} before.",
        rebutted="x",
    )])  # fmt: skip
    found = [f for f in _g2(project).findings
             if f.code == "unresolved-binding" and f.path.name == "round-1.yaml"]  # fmt: skip
    assert [f.subject for f in found] == ["lit.background.reported_incidence"]
    assert found[0].message.endswith("{{lit.background.reported_incidence}} rests on an entry "
                                     "of ledger.yaml that the schema refuses")
