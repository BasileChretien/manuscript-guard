"""This paper against the earlier outputs of the same data: `literature/related.yaml`, the
copy `related --take` keeps of an earlier project, and what G8 makes of the two.

Each test builds two projects from the example: the earlier one, a copy of the example
standing beside the paper, and the paper itself. A defect is planted in the earlier one, as
the analysis that made it would have left it, and the paper is held to it."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from manuscript_guard.cli import main
from manuscript_guard.contracts import load_namespace, load_project
from manuscript_guard.contracts.values import Value
from manuscript_guard.findings import FAIL, INFO, WARN
from manuscript_guard.gates.related import _printed, _same_printed, check_related
from manuscript_guard.gates.related_methods import (
    ambiguous_headings,
    folded_title,
    section_keys,
    sections_compared,
)
from manuscript_guard.literature.related import (
    SNAPSHOT_FILE,
    TakeError,
    load_related,
    read_snapshot,
    take,
)

FRAGMENT = Path("results") / "01_disproportionality.json"
CITED = "fictionalHepaticCohort2021"
SENTENCE = "The database was extracted again, with a later cut-off, for this analysis."


def _declare(root: Path, *outputs: dict) -> Path:
    path = root / "literature" / "related.yaml"
    document = {"schema": "manuscript-guard/related/1", "outputs": list(outputs)}
    path.write_bytes(yaml.safe_dump(document, sort_keys=False).encode("utf-8"))
    return path


def _entry(**rest) -> dict:
    return {"id": "abstract", "kind": "abstract", "title": "An abstract", "shares": ["data"],
            **rest}  # fmt: skip


def _set(root: Path, key: str, value: object, display: str, *, rename: str | None = None) -> None:
    """Change one value of a project's results, as a different run would have written it."""
    path = root / FRAGMENT
    document = json.loads(path.read_text(encoding="utf-8"))
    spec = document["values"].pop(key)
    spec["value"], spec["display"] = value, display
    document["values"][rename or key] = spec
    path.write_bytes(json.dumps(document, indent=2).encode("utf-8"))


def _append(root: Path, text: str) -> None:
    main_md = root / "manuscript" / "main.md"
    main_md.write_bytes(main_md.read_bytes() + f"\n{text}\n".encode())


@pytest.fixture
def earlier(project: Path) -> Path:
    """The example as an earlier project, beside the paper: `../earlier` from its root."""
    root = project.parent / "earlier"
    shutil.copytree(project, root)
    return root


def _take(root: Path, output_id: str = "abstract") -> Path:
    project, _ = load_project(root)
    related, _ = load_related(project)
    (output,) = [o for o in related.outputs if o.id == output_id]
    return take(project, output)


def _check(root: Path, *, submission: bool = False):
    project, _ = load_project(root)
    namespace, results, _literature, _loaded = load_namespace(project)
    return check_related(project, namespace, results, submission=submission)


def _found(report) -> list[tuple[str, str]]:
    return [(f.code, f.severity) for f in report.findings]


# ---------------------------------------------------------------------- nothing declared


def test_a_project_with_no_record_is_told_nothing(project: Path) -> None:
    report = _check(project)
    assert report.findings == () and report.counts == {}


# ---------------------------------------------------------------------- numbers


def test_the_same_results_compare_clean(project: Path, earlier: Path) -> None:
    _declare(project, _entry(project="../earlier"))
    _take(project)
    report = _check(project)
    assert _found(report) == []
    assert report.counts["related_values_compared"] > 10
    assert report.counts["related_values_differ"] == 0


def test_a_changed_count_warns_and_fails_at_submission(project: Path, earlier: Path) -> None:
    _set(earlier, "cohort.n_reports", 4012, "4012")
    _declare(project, _entry(project="../earlier"))
    _take(project)
    assert _found(_check(project)) == [("related-number-differs", WARN)]
    found = _check(project, submission=True)
    assert _found(found) == [("related-number-differs", FAIL)]
    assert "cohort.n_reports is 4012 there and 4000 here" in found.findings[0].message
    assert found.counts["related_values_differ"] == 1


def test_a_difference_is_explained_only_where_the_manuscript_says_it(
    project: Path, earlier: Path
) -> None:
    _set(earlier, "cohort.n_reports", 4012, "4012")
    pair = {"earlier": "cohort.n_reports", "here": "results.cohort.n_reports",
            "because": "a later cut-off", "manuscript_says": SENTENCE}  # fmt: skip
    _declare(project, _entry(project="../earlier", pairs=[pair]))
    _take(project)
    assert _found(_check(project, submission=True)) == [("related-reason-not-in-text", FAIL)]
    _append(project, f"<!-- {SENTENCE} -->")
    assert _found(_check(project)) == [("related-reason-not-in-text", WARN)], "a comment is unread"
    wrapped = "The database was extracted again,\nwith a *later* cut-off, for this analysis."
    _append(project, wrapped)
    assert _found(_check(project, submission=True)) == [("related-number-explained", INFO)]


def test_a_reason_alone_does_not_explain_a_number(project: Path, earlier: Path) -> None:
    _set(earlier, "case.n_cases", 80, "80")
    pair = {"earlier": "case.n_cases", "here": "case.n_cases", "because": "a later cut-off"}
    _declare(project, _entry(project="../earlier", pairs=[pair]))
    _take(project)
    (finding,) = _check(project).findings
    assert finding.code == "related-reason-not-in-text"
    assert "no sentence of the manuscript is given" in finding.message


def test_a_sentence_with_a_binding_is_read_filled_in(project: Path, earlier: Path) -> None:
    _set(earlier, "cohort.n_reports", 4012, "4012")
    said = "The database contained {{results.cohort.n_reports}} reports"
    pair = {"earlier": "cohort.n_reports", "here": "cohort.n_reports",
            "because": "a later cut-off", "manuscript_says": said}  # fmt: skip
    _declare(project, _entry(project="../earlier", pairs=[pair]))
    _take(project)
    assert _found(_check(project)) == [("related-number-explained", INFO)]


def test_a_renamed_key_is_compared_through_its_pair(project: Path, earlier: Path) -> None:
    _set(earlier, "case.n_cases", 79, "79", rename="n_cases")
    _declare(project, _entry(project="../earlier"))
    _take(project)
    assert _found(_check(project)) == [], "a key one side does not emit compares nothing"
    _declare(project, _entry(project="../earlier",
                             pairs=[{"earlier": "n_cases", "here": "case.n_cases"}]))  # fmt: skip
    (finding,) = _check(project).findings
    assert finding.code == "related-number-differs"
    assert "n_cases (here case.n_cases) is 79 there and 77 here" in finding.message


def test_a_pair_naming_a_key_nobody_emits_says_so(project: Path, earlier: Path) -> None:
    pairs = [{"earlier": "n_cases", "here": "case.n_cases"},
             {"earlier": "case.n_cases", "here": "case.count"}]  # fmt: skip
    _declare(project, _entry(project="../earlier", pairs=pairs))
    _take(project)
    found = _check(project, submission=True).findings
    assert [(f.code, f.severity) for f in found] == [("related-pair-unmatched", FAIL)] * 2
    assert "the earlier project emits no n_cases" in found[0].message
    assert "this project emits no case.count" in found[1].message


def test_keys_that_are_not_the_same_quantity_are_set_apart(project: Path, earlier: Path) -> None:
    _set(earlier, "ror.point", 1.91, "1.91")
    apart = [{"keys": "ror.*", "because": "another drug of interest"}]
    _declare(project, _entry(project="../earlier", not_compared=apart))
    _take(project)
    assert _found(_check(project)) == []


def test_a_value_printed_by_one_paper_only_is_not_compared(project: Path, earlier: Path) -> None:
    _set(earlier, "table2x2.a", 70, "70")
    _declare(project, _entry(project="../earlier"))
    _take(project)
    assert _found(_check(project)) == []


def test_the_same_value_printed_to_other_places_is_the_same(project: Path, earlier: Path) -> None:
    _set(earlier, "ror.point", 3.843972469205093, "3.8")
    _declare(project, _entry(project="../earlier"))
    _take(project)
    assert _found(_check(project)) == []


# ---------------------------------------------------------------------- methods


def test_a_changed_parameter_is_a_method_that_warns_and_never_fails(
    project: Path, earlier: Path
) -> None:
    _set(earlier, "param.signal.min_cases", 5, "5")
    _declare(project, _entry(project="../earlier"))
    _take(project)
    assert _found(_check(project, submission=True)) == [("related-method-differs", WARN)]
    pair = {"earlier": "param.signal.min_cases", "here": "param.signal.min_cases",
            "because": "the signal criterion of the later guideline"}  # fmt: skip
    _declare(project, _entry(project="../earlier", pairs=[pair]))
    assert _found(_check(project, submission=True)) == [("related-method-explained", INFO)]


def test_a_dictionary_release_is_a_method_and_software_is_not_compared(
    project: Path, earlier: Path
) -> None:
    _set(earlier, "dictionary.generator_event_terms", "2", "2")
    _set(earlier, "software.statsmodels", "0.13.0", "0.13.0")
    _declare(project, _entry(project="../earlier"))
    _take(project)
    assert _found(_check(project)) == [("related-method-differs", WARN)]


# ---------------------------------------------------------------------- disclosure


def test_an_overlap_of_data_and_authors_must_be_disclosed(project: Path) -> None:
    entry = _entry(citekey="earlier2025", shares=["data", "authors"], files_unavailable="lost")
    _declare(project, entry)
    assert _found(_check(project)) == [("related-undisclosed", WARN)]
    assert _found(_check(project, submission=True)) == [("related-undisclosed", FAIL)]
    _declare(project, {**entry, "citekey": CITED})
    assert _found(_check(project, submission=True)) == []


def test_a_citation_in_a_comment_discloses_nothing(project: Path) -> None:
    main_md = project / "manuscript" / "main.md"
    text = main_md.read_text(encoding="utf-8").replace(f"@{CITED}", "@fictionalClassSignal2019")
    main_md.write_bytes((text + f"\n<!-- [@{CITED}] -->\n").encode("utf-8"))
    entry = _entry(citekey=CITED, shares=["study", "authors"], files_unavailable="lost")
    _declare(project, entry)
    assert _found(_check(project)) == [("related-undisclosed", WARN)]


def test_a_sentence_can_disclose_what_is_not_cited(project: Path) -> None:
    said = "Preliminary results were presented at a meeting of the society."
    entry = _entry(shares=["data", "authors"], files_unavailable="lost", disclosed_by=said)
    _declare(project, entry)
    (finding,) = _check(project).findings
    assert finding.code == "related-undisclosed" and "not in the manuscript" in finding.message
    _append(project, said)
    assert _found(_check(project, submission=True)) == []


def test_a_sentence_that_explains_or_discloses_is_found_as_words_anywhere(
    project: Path, earlier: Path
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A sentence that explains or discloses is looked for
    as text, not as a sentence"): `manuscript_says: "1987"` passes wherever the word is
    printed, and a citation in the sentence is matched as the source writes it (`[@key]`),
    not as printed."""
    _set(earlier, "cohort.n_reports", 4012, "4012")
    pair = {"earlier": "cohort.n_reports", "here": "cohort.n_reports",
            "because": "a later cut-off", "manuscript_says": "1987"}  # fmt: skip
    _declare(project, _entry(project="../earlier", pairs=[pair]))
    _take(project)
    assert _found(_check(project)) == [("related-reason-not-in-text", WARN)]
    _append(project, "The first such reports date from 1987.")
    assert _found(_check(project)) == [("related-number-explained", INFO)]
    cited = "[@fictionalHepaticCohort2021] is the only population-level figure available"
    printed = "(Fictional et al., 2021) is the only population-level figure available"
    for says, found in ((cited, ("related-number-explained", INFO)),
                        (printed, ("related-reason-not-in-text", WARN))):  # fmt: skip
        _declare(project, _entry(project="../earlier", pairs=[{**pair, "manuscript_says": says}]))
        assert _found(_check(project)) == [found], says


def test_a_disclosing_sentence_is_found_as_words_anywhere(project: Path) -> None:
    """A known gap (DESIGN.md, Known gaps, "A sentence that explains or discloses is looked for
    as text, not as a sentence"): `disclosed_by: "abstract"` passes wherever the word is
    printed."""
    entry = _entry(shares=["data", "authors"], files_unavailable="lost", disclosed_by="abstract")
    _declare(project, entry)
    assert _found(_check(project)) == [("related-undisclosed", WARN)]
    _append(project, "The abstract is short.")
    assert _found(_check(project, submission=True)) == []


def test_a_value_a_yaml_merge_key_brings_in_is_read_as_yaml_reads_it(project: Path) -> None:
    """A known gap (DESIGN.md, Known gaps, "A sentence that explains or discloses is looked for
    as text, not as a sentence"): a value brought into an entry by a YAML merge key
    (`<<: *common`) is read as YAML reads it, `1.50` as `1.5`, not as typed."""
    quote = "an odds ratio of 1.50 (95% CI 1.50 to 1.90) in the abstract"
    _source(project, quote)
    (project / "literature" / "related.yaml").write_bytes(
        b"schema: manuscript-guard/related/1\n"
        b"outputs:\n"
        b"  - id: abstract\n"
        b"    kind: abstract\n"
        b"    title: An abstract\n"
        b"    shares: [data]\n"
        b"    values:\n"
        b"      - &common\n"
        b"        here: ror.point\n"
        b"        value: 1.50\n"
        b"        source_file: sources/abstract2025.txt\n"
        b"        quote: " + quote.encode() + b"\n"
        b"      - <<: *common\n"
        b"        here: ror.ci_low\n"
    )
    loaded, _ = load_related(load_project(project)[0])
    (output,) = loaded.outputs
    # The other side: the value typed in the entry itself is read as typed.
    assert [(v.here, v.value) for v in output.values] == [("ror.point", "1.50"),
                                                          ("ror.ci_low", "1.5")]  # fmt: skip


def test_data_shared_without_authors_needs_no_disclosure(project: Path) -> None:
    _declare(project, _entry(citekey="someone2024", shares=["data"]))
    assert _found(_check(project, submission=True)) == []


# ---------------------------------------------------------------------- a LaTeX manuscript

TWIN = Path(__file__).parent / "data" / "latex" / "manuscript"


def _as_twin(root: Path) -> Path:
    """The example's manuscript in LaTeX (`tests/test_latex_twin.py`): its `main.tex`."""
    shutil.rmtree(root / "manuscript")
    shutil.copytree(TWIN, root / "manuscript")
    return root / "manuscript" / "main.tex"


def _before_data_availability(entry: Path, text: str) -> None:
    typed = entry.read_text(encoding="utf-8")
    heading = "\\section{Data availability}"
    assert typed.count(heading) == 1
    entry.write_bytes(typed.replace(heading, f"{text}\n\n{heading}").encode("utf-8"))


def test_a_latex_manuscript_discloses_by_its_citation_command(project: Path) -> None:
    """Step 8: the twin's `\\cite` discloses the earlier output, and one in a comment does
    not."""
    entry = _as_twin(project)
    _declare(project, _entry(citekey=CITED, shares=["data", "authors"], files_unavailable="lost"))
    assert _found(_check(project, submission=True)) == []
    typed = entry.read_text(encoding="utf-8")
    entry.write_bytes((typed.replace(f"\\cite{{{CITED}}}", "\\cite{fictionalClassSignal2019}")
                       .replace("\\end{document}", f"% \\cite{{{CITED}}}\n\\end{{document}}"))
                      .encode("utf-8"))  # fmt: skip
    assert _found(_check(project)) == [("related-undisclosed", WARN)]


@pytest.mark.parametrize("cited", ["\\nocite{%s}", "%s"])
def test_a_latex_citation_nothing_prints_in_the_text_discloses_nothing(
    project: Path, cited: str
) -> None:
    """Round 1 of G13 in step 8: `\\nocite` lists an entry without citing it in the text, and
    a file nothing inputs prints nothing."""
    entry = _as_twin(project)
    typed = entry.read_text(encoding="utf-8").replace(f"\\cite{{{CITED}}}",
                                                      "\\cite{fictionalClassSignal2019}")
    if cited.startswith("\\"):
        typed = typed.replace("\\end{document}", f"{cited % CITED}\n\\end{{document}}")
    else:
        (entry.parent / "old.tex").write_text(f"Seen \\cite{{{CITED}}}.\n", encoding="utf-8")
    entry.write_bytes(typed.encode("utf-8"))
    _declare(project, _entry(citekey=CITED, shares=["data", "authors"], files_unavailable="lost"))
    assert _found(_check(project)) == [("related-undisclosed", WARN)]


def test_a_latex_manuscript_discloses_by_a_sentence_as_it_prints_it(project: Path) -> None:
    """Step 8: a sentence is found in the twin as LaTeX prints it, a command's braces and the
    line breaks left out, and not in a comment."""
    entry = _as_twin(project)
    said = "Preliminary results were presented at a meeting of the society."
    _declare(project, _entry(shares=["data", "authors"], files_unavailable="lost",
                             disclosed_by=said))  # fmt: skip
    _before_data_availability(entry, f"% {said}")
    assert _found(_check(project)) == [("related-undisclosed", WARN)]
    _before_data_availability(entry, "Preliminary results were \\emph{presented} at a\n"
                                     "meeting of the society.")  # fmt: skip
    assert _found(_check(project, submission=True)) == []


def test_a_latex_sentence_with_a_binding_is_read_filled_in(project: Path, earlier: Path) -> None:
    """Step 8: the twin's `\\mg` is read as the value it prints."""
    _as_twin(project)
    _set(earlier, "cohort.n_reports", 4012, "4012")
    said = "The database contained {{results.cohort.n_reports}} reports"
    pair = {"earlier": "cohort.n_reports", "here": "cohort.n_reports",
            "because": "a later cut-off", "manuscript_says": said}  # fmt: skip
    _declare(project, _entry(project="../earlier", pairs=[pair]))
    _take(project)
    assert _found(_check(project)) == [("related-number-explained", INFO)]


# ---------------------------------------------------------------------- the supplement


def _supplement(root: Path, text: str) -> None:
    path = root / "manuscript" / "supplementary" / "s1.md"
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def test_the_supplement_is_held_as_the_main_text_is(project: Path, earlier: Path) -> None:
    """A count printed only in an eTable is compared, and the sentence that explains it and
    the citation that discloses the overlap count where they stand in the supplement."""
    main_md = project / "manuscript" / "main.md"
    text = main_md.read_text(encoding="utf-8")
    text = text.replace("{{results.case.n_serious}} were flagged", "some were flagged")
    main_md.write_bytes(text.replace("@fictionalClassSignal2019", f"@{CITED}").encode("utf-8"))
    _supplement(project, "# eTable 1\n\nOf the cases, {{results.case.n_serious}} were serious.\n")
    _set(earlier, "case.n_serious", 30, "30")
    entry = _entry(project="../earlier", citekey="fictionalClassSignal2019",
                   shares=["data", "authors"])  # fmt: skip
    _declare(project, entry)
    _take(project)
    assert _found(_check(project, submission=True)) == [
        ("related-undisclosed", FAIL), ("related-number-differs", FAIL),
    ]  # fmt: skip
    pair = {"earlier": "case.n_serious", "here": "case.n_serious",
            "because": "a later cut-off", "manuscript_says": SENTENCE}  # fmt: skip
    _declare(project, {**entry, "pairs": [pair]})
    _supplement(project, f"# eTable 1\n\nOf the cases, {{{{results.case.n_serious}}}} were "
                f"serious [@fictionalClassSignal2019].\n\n{SENTENCE}\n")  # fmt: skip
    assert _found(_check(project, submission=True)) == [("related-number-explained", INFO)]


def test_a_value_may_be_quoted_from_the_earlier_output_s_supplement(project: Path) -> None:
    path = project / "literature" / "sources" / "abstract2025-supplement.txt"
    path.write_bytes(b"eTable 2. Of 28 serious reports, most were of older patients.")
    value = {"here": "case.n_serious", "value": "28",
             "source_file": "sources/abstract2025-supplement.txt",
             "quote": "Of 28 serious reports, most were of older patients."}  # fmt: skip
    _declare(project, _entry(values=[value]))
    assert _found(_check(project)) == []
    path.write_bytes(b"eTable 2. Of 30 serious reports, most were of older patients.")
    _declare(project, _entry(values=[{**value, "value": "30", "quote": value["quote"].replace(
        "28", "30")}]))  # fmt: skip
    assert _found(_check(project)) == [("related-number-differs", WARN)]


# ---------------------------------------------------------------------- asking for files


def test_an_output_of_our_own_authors_asks_for_its_files(project: Path) -> None:
    _declare(project, _entry(citekey=CITED, shares=["data", "authors"]))
    assert _found(_check(project, submission=True)) == [("related-files-missing", WARN)]
    _declare(project, _entry(citekey=CITED, shares=["data", "authors"],
                             files_unavailable="the sponsor"))  # fmt: skip
    assert _found(_check(project)) == []


def test_a_paper_of_our_own_authors_on_other_data_asks_for_nothing(project: Path) -> None:
    """Listed for the text it may share, it has no numbers to compare (round 1 of #391)."""
    _declare(project, _entry(citekey="ours2023", shares=["authors"]))
    assert _found(_check(project, submission=True)) == []


def test_a_named_output_file_must_be_there(project: Path) -> None:
    _declare(project, _entry(shares=["data", "authors"], citekey=CITED,
                             files=["related/abstract/files/counts.csv"]))  # fmt: skip
    assert _found(_check(project)) == [("related-file-missing", WARN)]


# ---------------------------------------------------------------------- methods as data


def _card(root: Path, change) -> None:
    """Change the adjusted model's card, as a different fit would have written it."""
    path = root / FRAGMENT
    document = json.loads(path.read_text(encoding="utf-8"))
    change(document["models"]["adjusted"])
    path.write_bytes(json.dumps(document, indent=2).encode("utf-8"))


def _plan(root: Path, old: str, new: str) -> None:
    """Change the earlier project's plan as it stood when its results were first written."""
    path = root / "design" / "plan.frozen.yaml"
    document = json.loads(path.read_text(encoding="utf-8"))
    assert old in document["plan"], old
    document["plan"] = document["plan"].replace(old, new)
    path.write_bytes(json.dumps(document, indent=2).encode("utf-8"))


def test_a_model_fitted_otherwise_is_a_method_said_and_never_failed(
    project: Path, earlier: Path
) -> None:
    def changed(card: dict) -> None:
        card["engine"]["family"] = "Poisson"
        card["terms"] = [t for t in card["terms"] if t["term"] != "C(sex, Treatment('F'))"]

    _card(earlier, changed)
    _declare(project, _entry(project="../earlier"))
    _take(project)
    (finding,) = _check(project, submission=True).findings
    assert (finding.code, finding.severity) == ("related-method-differs", WARN)
    assert "model adjusted: its family is Poisson/Logit there and Binomial/Logit here" in (
        finding.message
    )
    assert "it enters sex here and not there" in finding.message
    why = [{"model": "adjusted", "because": "the sex of each report is now recorded"}]
    _declare(project, _entry(project="../earlier", methods=why))
    assert _found(_check(project)) == [("related-method-explained", INFO)]


def test_a_reference_level_changed_is_said(project: Path, earlier: Path) -> None:
    def changed(card: dict) -> None:
        for term in card["terms"]:
            for entered in term["entered"]:
                if entered.get("reference") == "F":
                    entered["reference"] = "M"

    _card(earlier, changed)
    _declare(project, _entry(project="../earlier"))
    _take(project)
    (finding,) = _check(project).findings
    assert "sex has the reference M there and F here" in finding.message


def test_a_section_of_the_plan_worded_otherwise_is_a_method(project: Path, earlier: Path) -> None:
    _plan(earlier, "## Outcome\n\n", "## Outcome\n\nOnly serious reports counted. ")
    _declare(project, _entry(project="../earlier"))
    _take(project)
    (finding,) = _check(project, submission=True).findings
    assert (finding.code, finding.severity) == ("related-method-differs", WARN)
    assert "the plan's Outcome: it reads 'only serious reports counted." in finding.message
    why = [{"plan_section": "2. OUTCOME", "because": "all reports, as the journal asked"}]
    _declare(project, _entry(project="../earlier", methods=why))
    assert _found(_check(project)) == [("related-method-explained", INFO)]


@pytest.mark.parametrize("hyphen", [chr(0x2011), "-"], ids=["word-hyphen", "hyphen"])
def test_a_reason_names_a_section_whose_heading_has_word_s_hyphen(
    project: Path, earlier: Path, hyphen: str
) -> None:
    """Round 1 of #853: a plan heading's Unicode hyphen is read as a hyphen, and a reason
    that named the section as the plan writes it, with Word's non-breaking hyphen, was
    folded without that reading and named nothing. Either hyphen names it now."""
    heading = f"## Follow{chr(0x2011)}up\n\n"
    _plan(earlier, "## Outcome\n\n", heading + "Each patient seen once.\n\n## Outcome\n\n")
    plan = project / "design" / "plan.md"
    followed = heading + "Each patient seen twice.\n\n## Outcome\n\n"
    plan.write_bytes(plan.read_bytes().replace(b"## Outcome\n\n", followed.encode()))
    why = [{"plan_section": f"Follow{hyphen}up", "because": "a second visit was added"}]
    _declare(project, _entry(project="../earlier", methods=why))
    _take(project)
    assert _found(_check(project)) == [("related-method-explained", INFO)]


def test_a_plan_rewrapped_or_its_own_deviations_changed_reads_the_same(
    project: Path, earlier: Path
) -> None:
    path = earlier / "design" / "plan.frozen.yaml"
    document = json.loads(path.read_text(encoding="utf-8"))
    plan = document["plan"]
    outcome = plan.index("## Outcome\n\n") + len("## Outcome\n\n")
    end = plan.index("\n## ", outcome)
    body = plan[outcome:end].replace(" ", "\n", 3).replace("hepatic", "*hepatic*", 1)
    plan = plan[:outcome] + body.replace(" ", " <!-- reread --> ", 1) + plan[end:]
    document["plan"] = plan + "\nA deviation the abstract recorded.\n"
    path.write_bytes(json.dumps(document, indent=2).encode("utf-8"))
    _declare(project, _entry(project="../earlier"))
    _take(project)
    assert _found(_check(project)) == []


def test_a_copy_with_no_frozen_plan_reads_its_plan(project: Path, earlier: Path) -> None:
    (earlier / "design" / "plan.frozen.yaml").unlink()
    plan = earlier / "design" / "plan.md"
    plan.write_bytes(plan.read_bytes().replace(b"## Outcome\n\n", b"## Outcome\n\nNot so. "))
    _declare(project, _entry(project="../earlier"))
    _take(project)
    assert _found(_check(project)) == [("related-method-differs", WARN)]


def test_a_variable_or_an_outcome_entered_by_another_expression_is_said(
    project: Path, earlier: Path
) -> None:
    """Round 1 of #402: the expression is compared, and every way a variable is entered."""

    def changed(card: dict) -> None:
        card["outcome"]["expression"] = "I(hepatic > 0)"
        for term in card["terms"]:
            for entered in term["entered"]:
                if entered["expression"] == "exposed":
                    entered["expression"] = "np.log1p(exposed)"
        card["terms"].append({"term": "exposed:sex", "entered": [
            {"expression": "exposed:sex", "variables": ["exposed"], "as": "numerical"}]})

    _card(earlier, changed)
    _declare(project, _entry(project="../earlier"))
    _take(project)
    (finding,) = _check(project).findings
    assert "its outcome is I(hepatic > 0) there and hepatic here" in finding.message
    assert "exposed is entered as exposed:sex (numerical); np.log1p(exposed) (numerical) there" in (
        finding.message
    )
    assert "exposed:sex (numerical)" in finding.message


def test_a_heading_twice_is_said_by_check_and_a_reason_for_it_explains_nothing(
    project: Path, earlier: Path
) -> None:
    doubled = "## Notes\n\n### Definition\n\nA.\n\n### Definition\n\nB.\n\n## Outcome\n\n"
    _plan(earlier, "## Outcome\n\n", doubled)
    plan = project / "design" / "plan.md"
    plan.write_bytes(plan.read_bytes().replace(b"## Outcome\n\n", doubled.encode()))
    why = [{"plan_section": "Definition", "because": "x"}]
    _declare(project, _entry(project="../earlier", methods=why))
    _take(project)
    assert _found(_check(project)) == [("related-section-ambiguous", INFO),
                                       ("related-pair-unmatched", WARN)]  # fmt: skip


def test_a_reason_for_a_model_or_section_neither_has_is_said(
    project: Path, earlier: Path
) -> None:
    why = [{"model": "unadjusted", "because": "x"}, {"plan_section": "Comparator", "because": "y"}]
    _declare(project, _entry(project="../earlier", methods=why))
    _take(project)
    found = _check(project, submission=True)
    assert _found(found) == [("related-pair-unmatched", FAIL)] * 2
    assert found.counts["related_values_differ"] == 0


def test_this_plan_not_in_utf8_is_read_and_not_refused(project: Path, earlier: Path) -> None:
    _declare(project, _entry(project="../earlier"))
    _take(project)
    plan = project / "design" / "plan.md"
    plan.write_bytes(plan.read_bytes() + "\nA note of the caf\u00e9.\n".encode("cp1252"))
    assert _found(_check(project)) == []


def test_an_earlier_plan_frozen_with_crlf_reads_the_same(project: Path, earlier: Path) -> None:
    path = earlier / "design" / "plan.frozen.yaml"
    document = json.loads(path.read_text(encoding="utf-8"))
    document["plan"] = chr(0xFEFF) + document["plan"].replace("\n", "\r\n")
    path.write_bytes(json.dumps(document, indent=2).encode("utf-8"))
    _declare(project, _entry(project="../earlier"))
    _take(project)
    assert _found(_check(project)) == []


def test_what_a_plan_s_planned_results_and_deviations_hold_is_not_compared() -> None:
    then = "# Plan\n\n## Planned results\n\n### Primary\n\n- `a.b`\n"
    now = "# Plan\n\n## Planned results\n\n### Primary\n\n- `c.d`\n"
    assert sections_compared(then, now) == []


def test_a_heading_that_stands_twice_is_said_and_not_guessed() -> None:
    then = ("# Plan\n\n## Exposure\n\n### Definition\n\nA drug.\n\n"
            "## Outcome\n\n### Definition\n\nAn event.\n")
    now = then.replace("An event.", "A serious event.")
    assert sections_compared(then, now) == []
    assert ambiguous_headings(then, now) == ["Definition"]
    assert "definition" not in section_keys(then)


def test_a_plan_with_no_title_has_its_first_section_compared() -> None:
    """The post-budget round of #402: a first section with a subsection is no title."""
    then = ("## Exposure\n\nUsers of drug A.\n\n### Definition\n\nA dispensing.\n\n"
            "## Outcome\n\nAn event.\n")
    now = then.replace("drug A", "drug B")
    assert [found[0] for found in sections_compared(then, now)] == ["Exposure"]
    assert {"exposure", "definition", "outcome"} <= section_keys(then)
    assert folded_title("2.1 Definition") == folded_title("Definition")
    assert folded_title("2 Exposure") == folded_title("3 Exposure")
    assert folded_title("2019 cohort") != folded_title("2020 cohort")


def test_a_plan_with_an_appendix_is_matched_without_its_title() -> None:
    """Round 2 of #402: a second top-level heading kept the title in one plan's paths."""
    then = "# Analysis plan\n\n## Exposure\n\nA.\n"
    now = "# Analysis plan\n\n## Exposure\n\nB.\n\n# Appendix\n\nx\n"
    assert [found[0] for found in sections_compared(then, now)] == ["Exposure"]


def _compared(then: str, now: str) -> list[str]:
    return [found[0] for found in sections_compared(f"# Plan\n\n{then}", f"# Plan\n\n{now}")]


def test_a_plan_s_section_is_compared_as_words_under_one_heading() -> None:
    """A known gap (DESIGN.md, Known gaps, "An earlier output's methods are compared as words
    and cards, never as meaning"): a section reworded with nothing changed differs, and one
    that keeps its words under another heading is compared with nothing; a word in emphasis by
    underscores is read with them; a list marked `*` there and `-` here differs, and a
    heading given an attribute is the same heading."""
    assert _compared("## Outcome\n\nA serious event.\n",
                     "## Outcome\n\nAn event that was serious.\n") == ["Outcome"]  # fmt: skip
    assert _compared("## Outcome\n\nAn event.\n", "## Endpoint\n\nA serious event.\n") == []
    assert _compared("## Outcome\n\nA _case_ of injury.\n",
                     "## Outcome\n\nA case of injury.\n") == ["Outcome"]  # fmt: skip
    # The other side of the underscores: emphasis by asterisks is read without them.
    assert _compared("## Outcome\n\nA *case* of injury.\n",
                     "## Outcome\n\nA case of injury.\n") == []  # fmt: skip
    assert _compared("## Outcome\n\n* A.\n* B.\n", "## Outcome\n\n- A.\n- B.\n") == ["Outcome"]
    assert _compared("## Outcome {#out}\n\nAn event.\n",
                     "## Outcome\n\nA serious event.\n") == ["Outcome"]  # fmt: skip


def test_a_heading_s_number_of_one_or_two_digits_is_dropped() -> None:
    """A known gap (DESIGN.md, Known gaps, "An earlier output's methods are compared as words
    and cards, never as meaning"): a heading that opens with a number of one or two digits
    loses it, so `12 months` and `24 months` are one heading: in one plan both stand twice,
    and across the two they are compared as one section."""
    assert folded_title("12 months") == folded_title("24 months")
    assert _compared("## 12 months\n\nA.\n", "## 24 months\n\nB.\n") == ["24 months"]
    both = "# Plan\n\n## 12 months\n\nA.\n\n## 24 months\n\nB.\n"
    assert ambiguous_headings(both, both) == ["12 months"]
    assert sections_compared(both, both.replace("B.", "C.")) == []
    # The other side: a number of three digits is a word of the heading.
    assert folded_title("120 months") != folded_title("240 months")
    assert _compared("## 120 months\n\nA.\n", "## 240 months\n\nB.\n") == []


def test_a_plan_with_a_second_top_level_heading_keeps_its_title_as_a_section() -> None:
    """A known gap (DESIGN.md, Known gaps, "An earlier output's methods are compared as words
    and cards, never as meaning"): with an appendix in both plans, the words under the title
    (a version, a date) are compared, and a title the Deviations rule matches ("amendment 2")
    leaves the whole plan out."""
    then = "# Analysis plan\n\nVersion 1.\n\n## Exposure\n\nA.\n\n# Appendix\n\nx\n"
    assert [found[0] for found in sections_compared(then, then.replace("1.", "2."))] == [
        "Analysis plan"]  # fmt: skip
    # The other side: with no appendix, the title encloses the plan and is no section.
    alone = "# Analysis plan\n\nVersion 1.\n\n## Exposure\n\nA.\n"
    assert sections_compared(alone, alone.replace("1.", "2.")) == []
    amended = then.replace("# Analysis plan", "# Analysis plan, amendment 2")
    assert sections_compared(amended, amended.replace("A.", "B.")) == []
    assert [found[0] for found in sections_compared(then, then.replace("A.", "B."))] == [
        "Exposure"]  # fmt: skip


def test_what_g8_does_not_compare_of_an_earlier_output_s_methods(
    project: Path, earlier: Path
) -> None:
    """A known gap (DESIGN.md, Known gaps, "An earlier output's methods are compared as words
    and cards, never as meaning"): two Methods sections of the manuscripts are not compared,
    tables are not compared, a count printed only in a table is compared with nothing, a
    model renamed since is compared with nothing, and its engine's class is not compared."""
    methods = earlier / "manuscript" / "main.md"
    text = methods.read_text(encoding="utf-8")
    assert "# Methods\n\n" in text
    methods.write_bytes(text.replace("# Methods\n\n", "# Methods\n\nAll of it was done "
                                     "otherwise. ", 1).encode("utf-8"))  # fmt: skip
    path = earlier / FRAGMENT
    document = json.loads(path.read_text(encoding="utf-8"))
    document["tables"]["two_by_two"]["rows"][0][1] = "78"
    document["models"]["adjusted"]["engine"]["class"] = "MixedLM"
    renamed = {**document["models"]["adjusted"], "engine": {
        **document["models"]["adjusted"]["engine"], "family": "Poisson"}}  # fmt: skip
    document["models"]["adjusted_then"] = renamed
    path.write_bytes(json.dumps(document, indent=2).encode("utf-8"))
    _declare(project, _entry(project="../earlier"))
    _take(project)
    assert _found(_check(project, submission=True)) == []
    # The other side: the same family changed under the model's own key is said.
    document["models"]["adjusted"] = renamed
    path.write_bytes(json.dumps(document, indent=2).encode("utf-8"))
    _take(project)
    (finding,) = _check(project).findings
    assert "model adjusted: its family is Poisson/Logit there and Binomial/Logit here" in (
        finding.message)


def test_a_reason_for_a_model_explains_a_later_change_to_it(project: Path, earlier: Path) -> None:
    """A known gap (DESIGN.md, Known gaps, "An earlier output's methods are compared as words
    and cards, never as meaning"): a reason under `methods:` answers for its model, not for
    one difference, so a later change to a model already explained is explained by the old
    reason."""
    _card(earlier, lambda card: card["engine"].update(family="Poisson"))
    why = [{"model": "adjusted", "because": "counts were modelled then"}]
    _declare(project, _entry(project="../earlier", methods=why))
    _take(project)
    assert _found(_check(project)) == [("related-method-explained", INFO)]
    _card(earlier, lambda card: card["engine"].update(link="Probit"))
    _take(project)
    (finding,) = _check(project).findings
    assert (finding.code, finding.severity) == ("related-method-explained", INFO)
    assert "Poisson/Probit there" in finding.message


def test_the_listing_shows_a_method_changed(project: Path, earlier: Path, capsys) -> None:
    _card(earlier, lambda card: card["engine"].update(link="Probit"))
    _declare(project, _entry(project="../earlier"))
    _take(project)
    assert main(["related", str(project)]) == 0
    assert "model adjusted: " in capsys.readouterr().out


# ---------------------------------------------------------------------- the data dictionary

DICTIONARY = """\
schema: manuscript-guard/data-dictionary/1
study_period: {start: 2015-01-01, end: 2024-12-31}
code_lists:
  yes_no:
    - {code: 1, label: "Yes"}
    - {code: 0, label: "No"}
variables:
  - name: hepatic
    label: Hepatic injury
    definition: >-
      A report coded to a term of the hepatic disorders query.
    type: binary
    values: [{code: 1, label: "Yes"}, {code: 0, label: "No"}]
    standard: {system: MedDRA, version: "26.0", level: SMQ, term: Drug related hepatic disorders}
  - name: sex
    label: Sex
    definition: Sex as reported.
    type: categorical
    values: [{code: F, label: Female}, {code: M, label: Male}]
  - name: severity
    label: Severity
    definition: How severe the reaction was, as reported.
    type: ordinal
    values: [{code: 1, label: Mild}, {code: 2, label: Moderate}, {code: 3, label: Severe}]
  - name: age
    label: Age
    definition: Age in completed years at the reaction.
    type: continuous
    unit: years
    range: {min: 0, max: 110}
  - name: onset
    label: Onset
    definition: The date the reaction began.
    type: date
  - name: start
    label: Start
    definition: The date the drug was started.
    type: date
  - name: latency
    label: Latency
    definition: Days from the start of the drug to the reaction.
    type: count
    unit: days
    derived_from: [start, onset]
    derivation: onset minus start, in days
  - name: received
    label: Received
    definition: When the report was received.
    type: datetime
    range: {min: 2015-01-01 10:00:00Z, max: 2024-12-31T23:59:00Z}
"""


def _dictionary(root: Path, *edits: tuple[str, str]) -> None:
    """Write the data dictionary into a project, each edit made to it as a later one would."""
    text = DICTIONARY
    for old, new in edits:
        assert old in text, old
        text = text.replace(old, new)
    (root / "design" / "data_dictionary.yaml").write_bytes(text.encode("utf-8"))


def _dictionaries(project: Path, earlier: Path, *edits: tuple[str, str], **entry) -> None:
    """This paper's dictionary as it is, the earlier project's with the edits, copied in."""
    _dictionary(project)
    _dictionary(earlier, *edits)
    _declare(project, _entry(project="../earlier", **entry))
    _take(project)


def test_the_same_dictionary_compares_clean(project: Path, earlier: Path) -> None:
    _dictionaries(project, earlier)
    assert (project / "literature" / "related" / "abstract" / "design" / "data_dictionary.yaml"
            ).is_file()  # fmt: skip
    report = _check(project)
    assert _found(report) == []
    assert report.counts["related_values_differ"] == 0


def test_a_variable_defined_otherwise_is_a_method_said_and_never_failed(
    project: Path, earlier: Path
) -> None:
    _dictionaries(project, earlier, ("A report coded", "A serious report coded"))
    (finding,) = _check(project, submission=True).findings
    assert (finding.code, finding.severity) == ("related-method-differs", WARN)
    assert ("variable hepatic: its definition is 'serious report coded to a term of the' there "
            "and 'report coded to a term of the hepatic' here") in finding.message
    why = [{"variable": "hepatic", "because": "all reports, as the journal asked"}]
    _declare(project, _entry(project="../earlier", methods=why))
    (finding,) = _check(project).findings
    assert (finding.code, finding.severity) == ("related-method-explained", INFO)
    assert finding.message.endswith(": all reports, as the journal asked")


def test_a_changed_meddra_version_is_said(project: Path, earlier: Path) -> None:
    _dictionaries(project, earlier, ('version: "26.0"', 'version: "25.1"'))
    (finding,) = _check(project, submission=True).findings
    assert (finding.code, finding.severity) == ("related-method-differs", WARN)
    assert "variable hepatic: its MedDRA version is 25.1 there and 26.0 here" in finding.message


def test_a_changed_study_period_is_said_and_explained_by_its_reason(
    project: Path, earlier: Path
) -> None:
    _dictionaries(project, earlier, ("end: 2024-12-31", "end: 2023-06-30"))
    (finding,) = _check(project, submission=True).findings
    assert (finding.code, finding.severity) == ("related-method-differs", WARN)
    assert ("the data dictionary: its study period is 2015-01-01 to 2023-06-30 there and "
            "2015-01-01 to 2024-12-31 here") in finding.message
    why = [{"dictionary": "study_period", "because": "re-extracted with a later cut-off"}]
    _declare(project, _entry(project="../earlier", methods=why))
    assert _found(_check(project)) == [("related-method-explained", INFO)]


def test_each_field_recorded_otherwise_is_said(project: Path, earlier: Path) -> None:
    _dictionaries(
        project,
        earlier,
        ("type: categorical", "type: text\n    pattern: '^[FM]$'"),
        ("values: [{code: F, label: Female}, {code: M, label: Male}]", ""),
        ("{code: 2, label: Moderate}, {code: 3", "{code: 3, label: Severe}, {code: 2"),
        ("label: Severe}]", "label: Moderate}]"),
        ("unit: years", "unit: months"),
        ("max: 110", "max: 120"),
        ("level: SMQ, term: Drug related hepatic disorders",
         "level: PT, term: Hepatotoxicity, code: '10019851'"),
        ("derived_from: [start, onset]", "derived_from: [onset, age]"),
        ("onset minus start", "onset minus the start"),
    )
    said = {f.message.split(": ", 2)[1]: f.message.split(": ", 2)[2]
            for f in _check(project).findings}  # fmt: skip
    assert said == {
        "variable sex": "its type is text there and categorical here; its code F is not given "
        "there and Female here; its code M is not given there and Male here",
        "variable severity": "its order of codes is 1, 3, 2 there and 1, 2, 3 here",
        "variable age": "its unit is months there and years here; its range is 0 to 120 there "
        "and 0 to 110 here",
        "variable hepatic": "its MedDRA level is PT there and SMQ here; its MedDRA term is "
        "Hepatotoxicity there and Drug related hepatic disorders here; its MedDRA code is "
        "10019851 there and not given here",
        "variable latency": "its inputs are age, onset there and onset, start here; its "
        "derivation is 'the start, in days' there and 'start, in days' here",
    }


def test_a_code_relabelled_or_added_is_said(project: Path, earlier: Path) -> None:
    _dictionaries(project, earlier, ("{code: 2, label: Moderate}", "{code: 2, label: Marked}"),
                  ("label: Severe}]", "label: Severe}, {code: 4, label: Fatal}]"))  # fmt: skip
    (finding,) = _check(project).findings
    assert finding.message.endswith(
        "variable severity: its code 2 is Marked there and Moderate here; its code 4 is Fatal "
        "there and not given here"
    )


def test_what_reads_the_same_is_not_said(project: Path, earlier: Path) -> None:
    """Rewrapped, in capitals, from a list of codes rather than inline, its inputs in
    another order, a bound written with a point, a term in another case: the same."""
    _dictionaries(
        project,
        earlier,
        ("A report coded to a term", "A REPORT\n      coded to   a term"),
        ('values: [{code: 1, label: "Yes"}, {code: 0, label: "No"}]', "code_list: yes_no"),
        ("derived_from: [start, onset]", "derived_from: [onset, start]"),
        ("max: 110", "max: 110.0"),
        ("Drug related hepatic disorders", "drug related HEPATIC disorders"),
        ("label: Mild", "label: mild"),
    )
    assert _found(_check(project)) == []


def test_a_dictionary_is_compared_by_variable_name_and_what_defines_and_codes_one(
    project: Path, earlier: Path
) -> None:
    """A known gap (DESIGN.md, Known gaps, "An earlier output's data dictionary is compared by
    variable name, and by what defines and codes a variable"): a variable renamed, or whose
    name changed case, is two variables compared with nothing; its label, question, missing
    codes, condition, required, form, timing, recorder, source, dataset, instrument, item,
    pattern and reporting items are not compared, nor the dictionary's forms, instruments,
    datasets and rules; a list of codes is compared by its codes, never by its name."""
    identifier = ("  - name: received\n", "  - name: report_id\n    label: Report\n"
                  "    definition: The report's number.\n    type: identifier\n"
                  "  - name: received\n")  # fmt: skip
    _dictionaries(
        project,
        earlier,
        identifier,
        ("code_lists:\n  yes_no:", "datasets:\n  - {id: reports, label: Reports}\nforms:\n"
         "  - {id: base, label: Baseline}\ninstruments:\n  - {id: scale, name: A scale, "
         "version: '1', citation: x2020, licence: free}\ncode_lists:\n  binary_codes:"),
        ("    type: binary\n    values: [{code: 1, label: \"Yes\"}, {code: 0, label: \"No\"}]",
         "    type: binary\n    code_list: binary_codes"),
        ("    label: Sex\n    definition: Sex as reported.\n",
         "    label: Sex recorded\n    question: What is the sex?\n"
         "    definition: Sex as reported.\n    missing: [{code: U, label: Unknown}]\n"
         "    required: true\n    form: base\n    timing: at the report\n"
         "    recorded_by: the reporter\n    source: the report\n    dataset: reports\n"
         "    reporting: {STROBE: ['6a']}\n"),
        ("    type: ordinal\n", "    type: ordinal\n    applies_if: {variable: hepatic, in: [1]}\n"
         "    instrument: scale\n    item: '3'\n"),
        ("    type: identifier\n", "    type: identifier\n    pattern: '^[0-9]+$'\n"),
        ("  - name: age\n", "  - name: age_years\n"),
        ("max: 110", "max: 120"),
        ("  - name: start\n    label: Start\n    definition: The date the drug was started.",
         "  - name: Start\n    label: Start\n    definition: The day the drug was begun."),
    )
    (earlier / "design" / "data_dictionary.yaml").write_bytes(
        (earlier / "design" / "data_dictionary.yaml").read_bytes()
        + b"rules:\n  - {id: one_row, says: One row per report, unique: [report_id]}\n")
    _dictionary(project, identifier,
                ("    type: binary\n    values: [{code: 1, label: \"Yes\"}, {code: 0, "
                 "label: \"No\"}]", "    type: binary\n    code_list: yes_no"))  # fmt: skip
    _take(project)
    assert _found(_check(project, submission=True)) == []


def test_a_unit_is_compared_as_written(project: Path, earlier: Path) -> None:
    """A known gap (DESIGN.md, Known gaps, "An earlier output's data dictionary is compared by
    variable name, and by what defines and codes a variable"): `mg/dL` and `mg/dl` differ."""
    _dictionaries(project, earlier, ("unit: years", "unit: mg/dL"))
    _dictionary(project, ("unit: years", "unit: mg/dl"))
    (finding,) = _check(project).findings
    assert finding.message.endswith("variable age: its unit is mg/dL there and mg/dl here")
    _dictionary(project, ("unit: years", "unit: mg/dL"))
    assert _found(_check(project)) == []


def test_a_reason_for_a_variable_explains_a_later_change_to_it(
    project: Path, earlier: Path
) -> None:
    """A known gap (DESIGN.md, Known gaps, "An earlier output's data dictionary is compared by
    variable name, and by what defines and codes a variable"): a reason under `methods:`
    answers for the variable, not for one part of it, so a later change to a variable already
    explained is explained by the old reason."""
    why = [{"variable": "age", "because": "months were recorded then"}]
    _dictionaries(project, earlier, ("unit: years", "unit: months"), methods=why)
    assert _found(_check(project)) == [("related-method-explained", INFO)]
    _dictionary(earlier, ("unit: years", "unit: months"), ("max: 110", "max: 1320"))
    _take(project)
    (finding,) = _check(project).findings
    assert (finding.code, finding.severity) == ("related-method-explained", INFO)
    assert "its range is 0 to 1320 there" in finding.message


def test_a_time_bound_quoted_or_written_with_another_zone_is_the_same_bound(
    project: Path, earlier: Path
) -> None:
    """Round 1 of #415: YAML makes an unquoted timestamp a time, which the loader writes in
    ISO form, and leaves a quoted one as typed; one instant read two ways was a difference."""
    _dictionaries(project, earlier, ("min: 2015-01-01 10:00:00Z", 'min: "2015-01-01 10:00:00Z"'),
                  ("max: 2024-12-31T23:59:00Z", 'max: "2024-12-31T23:59:00Z"'))  # fmt: skip
    assert _found(_check(project)) == []
    _dictionary(earlier, ("min: 2015-01-01 10:00:00Z", "min: 2015-01-01 11:00:00Z"))
    _take(project)
    (finding,) = _check(project).findings
    assert "variable received: its range is 2015-01-01T11:00:00+00:00 to " in finding.message


def test_a_variable_whose_type_changed_keeps_a_range_written_alike(
    project: Path, earlier: Path
) -> None:
    """Round 2 of #415: read by each side's own type, a date and a datetime of one written
    bound never compared equal, and the range was said to differ and shown the same."""
    zoned = "type: datetime\n    range: {min: 2015-01-01 10:00:00Z, max: 2024-12-31T23:59:00Z}"
    days = 'range: {min: "2015-01-01", max: "2024-12-31"}'
    _dictionaries(project, earlier, (zoned, f"type: date\n    {days}"))
    _dictionary(project, (zoned, f"type: datetime\n    {days}"))
    (finding,) = _check(project).findings
    assert finding.message.endswith("variable received: its type is date there and datetime here")


def test_a_copy_yaml_cannot_parse_is_said_once_on_one_line(project: Path, earlier: Path) -> None:
    """Rounds 1 and 2 of #415: the loader's own "cannot be read:" was said again, with the
    parser's line breaks inside the note; then its first line alone dropped the problem."""
    _dictionaries(project, earlier)
    (earlier / "design" / "data_dictionary.yaml").write_bytes(b"variables: [\n")
    _take(project)
    (finding,) = _check(project).findings
    assert finding.code == "related-dictionary-unreadable"
    assert "cannot be read (cannot be read" not in finding.message
    assert "\n" not in finding.message
    assert "expected the node content" in finding.message


def test_a_variable_one_dictionary_lacks_is_not_compared_nor_named(
    project: Path, earlier: Path
) -> None:
    gone = DICTIONARY[DICTIONARY.index("  - name: sex"):DICTIONARY.index("  - name: severity")]
    why = [{"variable": "sex", "because": "x"}, {"variable": "Sex", "because": "y"}]
    _dictionaries(project, earlier, (gone, gone.replace("Sex as", "Sex, as")), methods=why)
    _dictionary(project, (gone, ""))
    found = _check(project, submission=True)
    assert _found(found) == [("related-pair-unmatched", FAIL)] * 2
    assert "variable sex" in found.findings[0].message


def test_a_study_period_neither_dictionary_gives_explains_nothing(
    project: Path, earlier: Path
) -> None:
    no_period = ("study_period: {start: 2015-01-01, end: 2024-12-31}\n", "")
    why = [{"dictionary": "study_period", "because": "x"}]
    _dictionaries(project, earlier, no_period, methods=why)
    _dictionary(project, no_period)
    (finding,) = _check(project).findings
    assert finding.code == "related-pair-unmatched"
    assert "the data dictionary's study period" in finding.message


def test_a_study_period_one_dictionary_gives_is_a_difference(
    project: Path, earlier: Path
) -> None:
    _dictionaries(project, earlier, ("study_period: {start: 2015-01-01, end: 2024-12-31}\n", ""))
    (finding,) = _check(project).findings
    assert "its study period is not given there and 2015-01-01 to 2024-12-31 here" in (
        finding.message
    )


@pytest.mark.parametrize("side", ["earlier", "here"])
def test_a_dictionary_that_cannot_be_read_is_said_and_compares_nothing(
    project: Path, earlier: Path, side: str
) -> None:
    broken = ("type: continuous", "type: decimal")
    why = [{"variable": "age", "because": "x"}]
    _dictionaries(project, earlier, *([broken] if side == "earlier" else []), methods=why)
    if side == "here":
        _dictionary(project, broken, ("A report coded", "Another"))
    found = _check(project, submission=True).findings
    assert [(f.code, f.severity) for f in found] == [("related-dictionary-unreadable", INFO),
                                                     ("related-pair-unmatched", FAIL)]  # fmt: skip
    said = "its copied data dictionary" if side == "earlier" else "this paper's data dictionary"
    assert said in found[0].message


def test_a_dictionary_on_one_side_only_is_not_compared(project: Path, earlier: Path) -> None:
    (project / "design" / "data_dictionary.yaml").unlink(missing_ok=True)
    _dictionary(earlier, ("type: continuous", "type: decimal"))
    _declare(project, _entry(project="../earlier"))
    _take(project)
    assert _found(_check(project)) == []
    (earlier / "design" / "data_dictionary.yaml").unlink()
    _take(project)
    _dictionary(project, ("Sex as", "Sex, as"))
    assert _found(_check(project)) == []


def test_the_listing_shows_a_variable_recorded_otherwise(
    project: Path, earlier: Path, capsys
) -> None:
    _dictionaries(project, earlier, ('version: "26.0"', 'version: "25.1"'))
    assert main(["related", str(project)]) == 0
    printed = capsys.readouterr().out
    assert ("variable hepatic: MedDRA version 25.1 there, MedDRA version 26.0 here: method "
            "changed") in printed


# ---------------------------------------------------------------------- the copy


def test_a_project_named_and_not_copied_compares_nothing(project: Path, earlier: Path) -> None:
    _declare(project, _entry(project="../earlier"))
    assert _found(_check(project)) == [("related-not-taken", WARN)]
    assert _found(_check(project, submission=True)) == [("related-not-taken", FAIL)]


def test_a_copy_edited_by_hand_fails(project: Path, earlier: Path) -> None:
    _declare(project, _entry(project="../earlier"))
    record = _take(project)
    copied = record.parent / FRAGMENT
    copied.write_bytes(copied.read_bytes().replace(b'"4000"', b'"4001"'))
    found = _check(project).findings
    assert [(f.code, f.severity) for f in found] == [("related-snapshot-edited", FAIL)]
    assert "results/01_disproportionality.json" in found[0].message


def test_a_fragment_added_to_a_copy_is_an_edit(project: Path, earlier: Path) -> None:
    _declare(project, _entry(project="../earlier"))
    record = _take(project)
    (record.parent / "results" / "02_extra.json").write_bytes(b"{}")
    assert _found(_check(project)) == [("related-snapshot-edited", FAIL)]


def test_a_copy_of_another_revision_is_said(project: Path, earlier: Path) -> None:
    _git(earlier, "init", "-q")
    _git(earlier, "add", "-A")
    _git(earlier, "commit", "-qm", "earlier")
    _git(earlier, "tag", "v1")
    _declare(project, _entry(project="../earlier"))
    _take(project)
    _declare(project, _entry(project="../earlier", revision="v1"))
    assert _found(_check(project)) == [("related-taken-elsewhere", WARN)]
    # Round 1: compared with another output than the one named, it does not go out so.
    assert _found(_check(project, submission=True)) == [("related-taken-elsewhere", FAIL)]


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t",
                    "-c", "commit.gpgsign=false", *args], check=True)  # fmt: skip


def test_a_revision_is_copied_as_it_was_committed(project: Path, earlier: Path) -> None:
    _git(earlier, "init", "-q")
    _git(earlier, "add", "-A")
    _git(earlier, "commit", "-qm", "as submitted")
    _git(earlier, "tag", "submitted")
    _set(earlier, "cohort.n_reports", 4100, "4100")  # the work went on after the abstract
    _declare(project, _entry(project="../earlier", revision="submitted"))
    record = _take(project)
    manifest = yaml.safe_load(record.read_text(encoding="utf-8"))
    head = subprocess.run(["git", "-C", str(earlier), "rev-parse", "submitted"],
                          capture_output=True, text=True, check=True).stdout.strip()  # fmt: skip
    assert manifest["commit"] == head and manifest["revision"] == "submitted"
    assert "uncommitted" not in manifest
    assert "design/plan.md" in manifest["files"] and "results/01_disproportionality.json" in (
        manifest["files"]
    )
    assert _found(_check(project)) == []
    _declare(project, _entry(project="../earlier"))
    record = _take(project)
    assert yaml.safe_load(record.read_text(encoding="utf-8"))["uncommitted"] is True
    assert _found(_check(project)) == [("related-number-differs", WARN)]


@pytest.mark.parametrize("why", ["they are the commit's", "git ignores them", "git fails"])
def test_a_copy_says_its_files_were_uncommitted_only_where_git_lists_one(
    project: Path, earlier: Path, why: str
) -> None:
    """Rounds 1 and 2 of #1256: the record says `uncommitted: true` or nothing. Nothing is no
    statement that the files are the commit's, which `git status` cannot support: it lists no
    file git ignores, and may fail."""
    if why == "git ignores them":
        (earlier / ".gitignore").write_text("results/\n", encoding="utf-8")
    _git(earlier, "init", "-q")
    _git(earlier, "add", "-A")
    _git(earlier, "commit", "-qm", "as submitted")
    if why == "git fails":
        _set(earlier, "cohort.n_reports", 4100, "4100")
        (earlier / ".git" / "index").write_bytes(b"no index")
    _declare(project, _entry(project="../earlier"))
    manifest = yaml.safe_load(_take(project).read_text(encoding="utf-8"))
    assert manifest["commit"] and "uncommitted" not in manifest


def test_a_copy_asks_git_without_the_file_system_monitor(project: Path, earlier: Path) -> None:
    """As the emitters do (tests/test_figures.py): git waits for the monitor it starts."""
    _git(earlier, "init", "-q")
    _git(earlier, "add", "-A")
    _git(earlier, "commit", "-qm", "as submitted")
    monitor = earlier / ".git" / "monitor"
    monitor.write_bytes(b"#!/bin/sh\necho ran >> .git/monitor-ran\nexit 1\n")
    monitor.chmod(0o755)
    _git(earlier, "config", "core.fsmonitor", ".git/monitor")
    _set(earlier, "cohort.n_reports", 4100, "4100")
    _declare(project, _entry(project="../earlier"))
    manifest = yaml.safe_load(_take(project).read_text(encoding="utf-8"))
    assert manifest["uncommitted"] is True
    assert not (earlier / ".git" / "monitor-ran").exists()
    _git(earlier, "status", "--porcelain")
    assert (earlier / ".git" / "monitor-ran").exists(), "git runs it where it is not turned off"


def _committed_without(earlier: Path, *lost: str) -> None:
    """The earlier project committed and tagged `v1`, then the objects of `lost`, each a file
    or a folder of that commit, removed from the repository."""
    _git(earlier, "init", "-q")
    _git(earlier, "add", "-A")
    _git(earlier, "commit", "-qm", "as submitted")
    _git(earlier, "tag", "v1")
    for name in lost:
        asked = ["git", "-C", str(earlier), "rev-parse", f"v1:{name}"]
        found = subprocess.run(asked, capture_output=True, text=True, check=True).stdout.strip()
        stored = earlier / ".git" / "objects" / found[:2] / found[2:]
        stored.chmod(0o666)
        stored.unlink()


def _held_by(folder: Path) -> dict[str, bytes]:
    return {p.relative_to(folder).as_posix(): p.read_bytes()
            for p in folder.rglob("*") if p.is_file()}  # fmt: skip


@pytest.mark.parametrize("lost", ["results/second.json", "design/plan.md", "results", "design",
                                  "paper.yaml"])  # fmt: skip
def test_take_refuses_what_git_holds_and_does_not_hand_back(
    project: Path, earlier: Path, lost: str
) -> None:
    """A file git listed and could not give was left out of the copy without a word, so this
    paper was compared with fewer of the earlier one's numbers; a results folder it could not
    list was a project with no results. The refusal names what is missing, and an earlier copy
    stays as it was."""
    (earlier / "results" / "second.json").write_bytes(b"{}")
    _declare(project, _entry(project="../earlier"))
    folder = _take(project).parent
    before = _held_by(folder)
    _committed_without(earlier, lost)
    _declare(project, _entry(project="../earlier", revision="v1"))
    with pytest.raises(TakeError, match=f"git could not read .*{lost}.* at v1"):
        _take(project)
    assert _held_by(folder) == before
    shutil.rmtree(folder)
    with pytest.raises(TakeError, match="nothing was copied"):
        _take(project)
    assert not folder.exists()


def test_take_refuses_a_file_git_is_too_slow_to_hand_back(
    project: Path, earlier: Path, monkeypatch
) -> None:
    _committed_without(earlier)
    _declare(project, _entry(project="../earlier", revision="v1"))
    run = subprocess.run

    def slow(command, **options):
        if command[-1].endswith("/plan.md") and "cat-file" in command:
            raise subprocess.TimeoutExpired(command, options["timeout"])
        return run(command, **options)

    monkeypatch.setattr("manuscript_guard.literature.related.subprocess.run", slow)
    with pytest.raises(TakeError, match=r"git could not read design/plan\.md at v1"):
        _take(project)


def test_take_copies_a_commit_that_holds_no_design_file(project: Path, earlier: Path) -> None:
    """A design file a commit does not hold is no failure of git's, and is left out; nor is a
    folder named as a fragment is. A commit with no results is said to have none."""
    shutil.rmtree(earlier / "design")
    (earlier / "results" / "old.json").mkdir()
    (earlier / "results" / "old.json" / "note.txt").write_bytes(b"x")
    _committed_without(earlier)
    _declare(project, _entry(project="../earlier", revision="v1"))
    files = yaml.safe_load(_take(project).read_text(encoding="utf-8"))["files"]
    assert files and all(name.startswith("results/") for name in files)
    assert "results/old.json" not in files
    shutil.rmtree(earlier / "results")
    _git(earlier, "commit", "-qam", "no results")
    _git(earlier, "tag", "v2")
    _declare(project, _entry(project="../earlier", revision="v2"))
    with pytest.raises(TakeError, match="has no results in results/ at v2"):
        _take(project)


def test_take_copies_a_project_kept_in_a_folder_of_a_larger_repository(
    project: Path, earlier: Path
) -> None:
    """`git ls-tree <commit>:./results`, asked in a folder of the repository, lists nothing:
    such a project, a revision named, was said to have no results (review of #1263)."""
    larger = earlier.parent / "larger"
    larger.mkdir()
    shutil.move(earlier, larger / "earlier")
    _git(larger, "init", "-q")
    _git(larger, "add", "-A")
    _git(larger, "commit", "-qm", "as submitted")
    _git(larger, "tag", "v1")
    _declare(project, _entry(project="../larger/earlier", revision="v1"))
    files = yaml.safe_load(_take(project).read_text(encoding="utf-8"))["files"]
    assert "design/plan.md" in files and "results/01_disproportionality.json" in files


def test_a_copy_checked_out_with_other_line_endings_is_not_edited(
    project: Path, earlier: Path
) -> None:
    """Round 1: a plan saved with CRLF and committed under `eol=lf` is checked out with LF on
    every other machine, and that is no edit of the copy."""
    plan = earlier / "design" / "plan.md"
    plan.write_bytes(plan.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    _declare(project, _entry(project="../earlier"))
    record = _take(project)
    copied = record.parent / "design" / "plan.md"
    assert b"\r\n" in copied.read_bytes()
    copied.write_bytes(copied.read_bytes().replace(b"\r\n", b"\n"))
    assert _found(_check(project)) == []


def test_files_a_system_leaves_in_a_copy_are_not_edits(project: Path, earlier: Path) -> None:
    _declare(project, _entry(project="../earlier"))
    record = _take(project)
    (record.parent / "results" / ".DS_Store").write_bytes(b"\0\0\0\1Bud1")
    assert _found(_check(project)) == []
    _take(project)
    assert (record.parent / "results" / ".DS_Store").is_file()
    # A fragment is read whatever its name, so one added is an edit (round 2).
    (record.parent / "results" / ".extra.json").write_bytes(b"{}")
    assert _found(_check(project)) == [("related-snapshot-edited", FAIL)]


def test_a_revision_or_a_value_typed_as_a_number_is_read_as_typed(project: Path) -> None:
    """Round 1: YAML reads `1.50` as 1.5 and a short commit of digits as an integer."""
    quote = "an odds ratio of 1.50 (95% CI 1.20 to 1.90) in the abstract"
    _source(project, quote)
    (project / "literature" / "related.yaml").write_bytes(
        b"schema: manuscript-guard/related/1\n"
        b"outputs:\n"
        b"  - id: abstract\n"
        b"    kind: abstract\n"
        b"    title: An abstract\n"
        b"    shares: [data]\n"
        b"    project: ../earlier\n"
        b"    revision: 1.10\n"
        b"    values:\n"
        b"      - here: ror.point\n"
        b"        value: 1.50\n"
        b"        source_file: sources/abstract2025.txt\n"
        b"        quote: " + quote.encode() + b"\n"
    )
    loaded, _ = load_related(load_project(project)[0])
    (output,) = loaded.outputs
    assert (output.revision, output.values[0].value) == ("1.10", "1.50")
    found = [f for f in _check(project).findings if f.code != "related-not-taken"]
    assert [f.code for f in found] == ["related-number-differs"]
    assert "ror.point is 1.50 there" in found[0].message


def test_take_names_a_copy_outside_the_project_by_its_path(
    project: Path, earlier: Path, capsys
) -> None:
    shutil.move(project / "literature", project.parent / "lit")
    paper = project / "paper.yaml"
    # An absolute path: one relative to the project, `../lit`, is still printed from it.
    outside = (project.parent / "lit").as_posix()
    paper.write_bytes(paper.read_bytes() + f"\npaths:\n  literature: '{outside}'\n".encode())
    record = {"schema": "manuscript-guard/related/1", "outputs": [_entry(project="../earlier")]}
    (project.parent / "lit" / "related.yaml").write_bytes(yaml.safe_dump(record).encode())
    assert main(["related", str(project), "--take"]) == 0
    assert str(project.parent / "lit" / "related" / "abstract") in capsys.readouterr().out


def test_take_writes_over_nothing_it_did_not_write(project: Path, earlier: Path) -> None:
    _declare(project, _entry(project="../earlier"))
    folder = project / "literature" / "related" / "abstract" / "results"
    folder.mkdir(parents=True)
    (folder / "mine.json").write_bytes(b"{}")
    with pytest.raises(TakeError, match="was not written by"):
        _take(project)
    assert (folder / "mine.json").read_bytes() == b"{}"


def test_take_again_replaces_only_its_own_files(project: Path, earlier: Path) -> None:
    _declare(project, _entry(project="../earlier"))
    record = _take(project)
    kept = record.parent / "files" / "counts.csv"
    kept.parent.mkdir()
    kept.write_bytes(b"n\n4000\n")
    (earlier / "design" / "plan.frozen.yaml").unlink()
    record = _take(project)
    assert not (record.parent / "design" / "plan.frozen.yaml").exists()
    assert kept.read_bytes() == b"n\n4000\n"
    assert read_snapshot(load_project(project)[0], "abstract")[0].edited == ()


def test_a_folder_with_no_paper_yaml_is_not_copied(project: Path, tmp_path: Path) -> None:
    (tmp_path / "scripts").mkdir()
    _declare(project, _entry(project="../scripts"))
    with pytest.raises(TakeError, match="not a manuscript-guard project"):
        _take(project)


def test_an_unknown_revision_is_refused(project: Path, earlier: Path) -> None:
    _git(earlier, "init", "-q")
    _declare(project, _entry(project="../earlier", revision="no-such-tag"))
    with pytest.raises(TakeError, match="no revision 'no-such-tag'"):
        _take(project)
    _declare(project, _entry(project="../earlier", revision="--output=x"))
    with pytest.raises(TakeError, match="is not a revision"):
        _take(project)


# ---------------------------------------------------------------------- from the text


def _source(project: Path, text: str) -> str:
    path = project / "literature" / "sources" / "abstract2025.txt"
    path.write_bytes(text.encode("utf-8"))
    return "sources/abstract2025.txt"


def test_a_value_from_the_text_is_held_to_its_quote_and_to_this_paper(project: Path) -> None:
    quote = "Of 4,012 reports in the database, 77 described hepatic injury."
    source = _source(project, f"Results. {quote} More text.")
    value = {"here": "cohort.n_reports", "value": "4,012", "source_file": source, "quote": quote}
    _declare(project, _entry(values=[value]))
    (finding,) = _check(project).findings
    assert finding.code == "related-number-differs"
    assert "cohort.n_reports is 4,012 there and 4000 here" in finding.message
    same = {**value, "here": "case.n_cases", "value": "77"}
    _declare(project, _entry(values=[same]))
    assert _found(_check(project)) == []


def test_a_quote_of_a_word_broken_at_a_line_s_end_is_found_in_its_copy(project: Path) -> None:
    """Drug_Japan D7: a related output's quote is looked for as G7 looks for a ledger quote,
    so a word its copy broke at a line's end with a hyphen is one word; a space there keeps
    two words two."""
    quote = "Of 4,012 reports in the database, 77 described hepatic injury."
    source = _source(project, "Results. Of 4,012 reports in the data-\nbase, 77 described "
                              "hep-\natic injury. More text.")  # fmt: skip
    value = {"here": "case.n_cases", "value": "77", "source_file": source, "quote": quote}
    _declare(project, _entry(values=[value]))
    assert _found(_check(project)) == []
    _source(project, "Results. Of 4,012 reports in the data \nbase, 77 described hepatic injury.")
    assert _found(_check(project)) == [("related-quote-not-in-source", FAIL)]


def test_a_value_whose_quote_is_not_in_its_source_fails(project: Path) -> None:
    source = _source(project, "Of 4,000 reports in the database, 77 described hepatic injury.")
    quote = "Of 4,012 reports in the database, 77 described hepatic injury."
    value = {"here": "cohort.n_reports", "value": "4,012", "source_file": source, "quote": quote}
    _declare(project, _entry(values=[value]))
    assert _found(_check(project)) == [("related-quote-not-in-source", FAIL)]
    _declare(project, _entry(values=[{**value, "value": "4,013", "quote": quote.replace(
        "4,012", "4,000")}]))  # fmt: skip
    assert _found(_check(project)) == [("related-value-not-in-quote", FAIL)]
    _declare(project, _entry(values=[{**value, "source_file": "sources/gone.pdf"}]))
    assert _found(_check(project)) == [("related-source-missing", FAIL)]


def test_a_value_whose_copy_is_kept_out_of_git_is_noted_and_still_compared(
    project: Path,
) -> None:
    """In CI the earlier output's copy is recorded and not there: a note, not a failure, and
    what needs no copy still runs: the value in its quote, the pair, the comparison."""
    from kept_away import keep_away

    quote = "Of 4,012 reports in the database, 77 described hepatic injury."
    source = _source(project, f"Results. {quote} More text.")
    value = {"here": "cohort.n_reports", "value": "4,012", "source_file": source, "quote": quote}
    _declare(project, _entry(values=[value]))
    keep_away(project, "abstract2025.txt", "abstract2025")
    report = _check(project)
    assert _found(report) == [("related-source-not-here", INFO), ("related-number-differs", WARN)]
    assert "not on this computer" in report.findings[0].message
    assert report.counts["related_values_not_here"] == 1
    _declare(project, _entry(values=[{**value, "value": "4,013"}]))
    assert _found(_check(project)) == [("related-source-not-here", INFO),
                                       ("related-value-not-in-quote", FAIL)]  # fmt: skip
    # A copy git does not ignore is not kept out of git: missing, it fails as before.
    (project / ".gitignore").unlink()
    assert _found(_check(project)) == [("related-source-missing", FAIL)]


def test_a_value_from_the_text_of_a_key_this_paper_lacks_says_so(project: Path) -> None:
    quote = "Of 4,000 reports in the database, 77 described hepatic injury."
    source = _source(project, quote)
    value = {"here": "cohort.n_all", "value": "4,000", "source_file": source, "quote": quote}
    _declare(project, _entry(values=[value]))
    assert _found(_check(project)) == [("related-pair-unmatched", WARN)]


@pytest.mark.parametrize(
    ("printed", "display", "value", "same"),
    [
        ("4,000", "4000", 4000, True),
        ("4 000", "4000", 4000, True),
        ("4000", "4012", 4012, False),
        ("3.8", "3.84", 3.843972469205093, True),
        ("3.84", "3.8", 3.843972469205093, True),
        ("3.9", "3.84", 3.843972469205093, False),
        ("3" + chr(0x00B7) + "84", "3.84", 3.843972469205093, True),
        ("36.4%", "36.4", 36.36363636363637, True),
        (chr(0x2212) + "0.4", "-0.4", -0.4, True),
        (".45", "0.45", 0.45, True),
        ("-.45", "-0.45", -0.45, True),
        (".46", "0.45", 0.45, False),
        ("met", "met", "met", True),
        ("not met", "met", "met", False),
    ],
)
def test_a_printed_value_is_read_as_the_number_it_prints(
    printed: str, display: str, value: object, same: bool
) -> None:
    now = Value(key="k", value=value, display=display, origin="results")
    assert _same_printed(printed, now) is same


def test_a_printed_value_that_is_no_number_is_text() -> None:
    assert _printed("2.3 (1.9 to 2.8)") is None and _printed("1,23") is None
    assert _printed("-") is None and _printed("%") is None and _printed(".") is None


def test_a_printed_value_is_compared_as_printed_and_paired_by_the_author(
    project: Path,
) -> None:
    """A known gap (DESIGN.md, Known gaps, "What a comparison read from a PDF cannot see"): a
    printed value that is not one number is compared as text, a percentage there against a
    proportion here (`12.5%` and `0.125`) is reported as a difference, and a pair of two
    different quantities that happen to be equal passes."""
    interval = Value(key="k", value=2.3, display="2.3 (1.9 to 2.8)", origin="results")
    assert _same_printed("2.3 (1.9 to 2.8)", interval) is True
    assert _same_printed("2.3 (1.9 to 2.9)", interval) is False
    assert _same_printed("2.3 (1.90 to 2.8)", interval) is False
    quote = "Of 4,012 reports, 12.5% were serious and 77 were fatal."
    source = _source(project, f"Results. {quote} More text.")
    from manuscript_guard.digests import write_digest

    _set(project, "case.pct_serious", 0.125, "0.125")
    write_digest(project / FRAGMENT)
    share = {"here": "case.pct_serious", "value": "12.5%", "source_file": source, "quote": quote}
    _declare(project, _entry(values=[share]))
    (finding,) = _check(project).findings
    assert finding.code == "related-number-differs"
    assert "case.pct_serious is 12.5% there and 0.125 here" in finding.message
    # The 77 there are deaths and the 77 here hepatic injuries: one number, paired, passes.
    deaths = {**share, "here": "case.n_cases", "value": "77"}
    _declare(project, _entry(values=[deaths]))
    assert _found(_check(project)) == []


# ---------------------------------------------------------------------- the record


@pytest.mark.parametrize(
    ("entry", "said"),
    [
        (_entry(revision="v1"), "revision"),
        (_entry(pairs=[{"earlier": "a", "here": "b"}]), "'project' is a dependency of 'pairs'"),
        (_entry(project="../x", files_unavailable="lost"), "should not be valid"),
        (_entry(pairs=[{"earlier": "a", "here": "b", "manuscript_says": "It."}]), "because"),
        ({"id": "a", "kind": "abstract", "shares": ["data"]}, "any of the given schemas"),
        (_entry(shares=[]), "shares"),
        (_entry(project="../x", methods=[{"dictionary": "rules", "because": "x"}]),
         "is not one of"),
        (_entry(project="../x", methods=[{"variable": "a", "model": "a", "because": "x"}]),
         "valid under each of"),
    ],
)
def test_a_record_out_of_shape_is_refused(project: Path, entry: dict, said: str) -> None:
    _declare(project, entry)
    report = _check(project)
    assert {f.code for f in report.findings} == {"schema-violation"}
    assert said in " ".join(f.message for f in report.findings)


def test_two_outputs_of_one_id_are_refused(project: Path) -> None:
    _declare(project, _entry(), _entry())
    assert _found(_check(project)) == [("related-id-repeated", FAIL)]


def test_a_finding_points_at_its_entry(project: Path) -> None:
    path = _declare(project, _entry(project="../a"), _entry(id="second", project="../b"))
    lines = path.read_text(encoding="utf-8").splitlines()
    found = _check(project).findings
    assert [lines[f.line - 1].strip() for f in found] == ["- id: abstract", "- id: second"]


# ---------------------------------------------------------------------- the command


def test_related_take_and_list(project: Path, earlier: Path, capsys) -> None:
    _set(earlier, "cohort.n_reports", 4012, "4012")
    _declare(project, _entry(project="../earlier"))
    assert main(["related", str(project), "--take"]) == 0
    copied = "abstract: copied ../earlier into literature/related/abstract/"
    assert copied in capsys.readouterr().out
    assert (project / "literature" / "related" / "abstract" / SNAPSHOT_FILE).is_file()
    assert main(["related", str(project)]) == 0
    printed = capsys.readouterr().out
    assert "cohort.n_reports: 4012 there, 4000 here: differs" in printed
    assert "case.n_cases: 77 there, 77 here: same" in printed
    assert main(["related", str(project), "--json"]) == 0
    said = json.loads(capsys.readouterr().out)
    assert said["outputs"][0]["copy"]["project"] == "../earlier"
    assert [f["code"] for f in said["findings"]] == ["related-number-differs"]


def test_related_without_a_record_or_with_an_unknown_id(project: Path, capsys) -> None:
    assert main(["related", str(project)]) == 2
    _declare(project, _entry())
    assert main(["related", str(project), "--take", "nope"]) == 2
    assert main(["related", str(project), "--take"]) == 2
    assert "names its project" in capsys.readouterr().err


def test_check_reports_the_difference_under_g8(project: Path, earlier: Path, capsys) -> None:
    _set(earlier, "cohort.n_reports", 4012, "4012")
    _declare(project, _entry(project="../earlier"))
    _take(project)
    main(["check", str(project), "--json", "--stage", "submission"])
    said = json.loads(capsys.readouterr().out)
    (found,) = [f for f in said["findings"] if f["code"].startswith("related-")]
    assert (found["gate"], found["code"], found["severity"]) == ("G8", "related-number-differs",
                                                                  "fail")  # fmt: skip
