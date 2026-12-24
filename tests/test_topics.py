"""The topics a paper means to cover, each ended in it or in a recorded decision (G7).

The paper here is an invented review of medicines and kidney injury. It means to cover proton
pump inhibitors, which it does; herbal remedies, which no search found anything on; and lithium,
which its authors leave out. What each finding catches is also in `tests/test_corruption.py`,
through the whole `check`; here are the list's shape, the endings, the words, the papers that
are asked for a list, and what a reviewer says is missing.
"""

from __future__ import annotations

import copy
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml

from manuscript_guard.contracts import load_project
from manuscript_guard.contracts.results import Table
from manuscript_guard.contracts.values import RESULTS, Value
from manuscript_guard.gates.topics import check_topics, is_review, missing
from manuscript_guard.literature.topics import folded, names, query_names, says_nothing

PAPER = """\
---
title: Medicines and kidney injury
---

# Abstract

Proton pump inhibitors, lithium and herbal remedies are discussed.

# Introduction

Lithium injures the kidney, and so may herbal remedies [@lithiumReview2019].

## Scope

We look at lithium.

# Findings

## Stomach medicines

Interstitial nephritis followed omeprazole in two cohorts [@first2020].

## Other medicines

The evidence on other drugs is thin.

# Discussion

Proton-pump inhibitors are used for longer than they are needed.

# Funding

A maker of lithium paid for nothing here.
"""


def kept() -> dict[str, Any]:
    """A whole list: one topic of each ending, each word in both languages searched."""
    return copy.deepcopy(
        {
            "schema": "manuscript-guard/topics/1",
            "languages": ["en", "fr"],
            "topics": [
                {
                    "id": "ppi",
                    "name": "Proton pump inhibitors",
                    "terms": {"en": ["proton pump inhibitor", "omeprazole", "PPI"],
                              "fr": ["inhibiteur de la pompe à protons"]},
                    "from": [{"plan": "Question 1"}],
                    "covered": {"where": ["Stomach medicines", "Discussion"]},
                },
                {
                    "id": "herbal",
                    "name": "Herbal remedies",
                    "terms": {"en": ["herbal", "aristolochic acid"], "fr": ["phytothérapie"]},
                    "from": [{"field": "the chapters of a nephrology textbook"}],
                    "nothing_found": {"searches": [
                        {"source": "PubMed", "query": '"aristolochic acid" AND kidney[tiab]',
                         "searched_on": "2026-11-02", "records": 0}]},
                },
                {
                    "id": "lithium",
                    "name": "Lithium",
                    "terms": {"en": ["lithium"], "fr": ["lithium"]},
                    "from": [{"earlier_work": "its fourth example"}],
                    "left_out": {"why": "Its kidney injury is chronic, and the paper is on the "
                                        "acute kind.",
                                 "by": "A. Author", "decided_on": "2026-11-03"},
                },
            ],
        }
    )  # fmt: skip


@pytest.fixture
def root(tmp_path: Path) -> Path:
    """The paper, its list, and nothing else."""
    write(tmp_path, "paper.yaml", "schema: manuscript-guard/paper/1\n"
                                  "title: Medicines and kidney injury\n")  # fmt: skip
    write(tmp_path, "manuscript/main.md", PAPER)
    keep(tmp_path, kept())
    return tmp_path


def write(root: Path, name: str, text: str) -> Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return path


def keep(root: Path, document: object) -> Path:
    return write(root, "literature/topics.yaml",
                 yaml.safe_dump(document, sort_keys=False, allow_unicode=True))  # fmt: skip


class Results:
    """Emitted tables, and nothing else of the results."""

    def __init__(self, **tables: Table) -> None:
        self.tables = tables


def found(root: Path, stage: str = "drafting", namespace=None, results=None) -> list:
    project, _ = load_project(root)
    report = check_topics(project, namespace or {}, results or Results(), stage)
    return list(report.findings)


def said(root: Path, stage: str = "drafting", **given: Any) -> list[tuple[str, str]]:
    return [(one.code, one.severity) for one in found(root, stage, **given)]


def lithium_covered(where: object) -> Callable[[list[dict[str, Any]]], object]:
    """The change that has the paper cover lithium, in the sections `where` names."""

    def change(topics: list[dict[str, Any]]) -> None:
        del topics[2]["left_out"]
        topics[2]["covered"] = {"where": where}

    return change


def changed(root: Path, change: Callable[[list[dict[str, Any]]], object]) -> Path:
    """The list kept with its topics as `change` leaves them."""
    document = kept()
    change(document["topics"])
    keep(root, document)
    return root


# ------------------------------------------------------------------ the list and its endings


@pytest.mark.parametrize("stage", ["design", "analysis", "drafting", "internal-review",
                                   "submission"])  # fmt: skip
def test_topics_that_all_ended_say_nothing(root: Path, stage: str) -> None:
    assert said(root, stage) == []


def test_the_counts_say_how_the_topics_stand(root: Path) -> None:
    project, _ = load_project(root)
    counts = check_topics(project, {}, Results(), "drafting").counts
    assert (counts["topics"], counts["topics_covered"], counts["topics_open"]) == (3, 1, 0)


@pytest.mark.parametrize(
    ("stage", "severity"),
    [("design", "info"), ("analysis", "info"), ("drafting", "warn"), ("internal-review", "warn"),
     ("submission", "fail")],
)  # fmt: skip
def test_a_topic_with_no_ending_is_a_note_a_warning_then_a_failure(
    root: Path, stage: str, severity: str
) -> None:
    changed(root, lambda topics: topics[2].pop("left_out"))
    assert said(root, stage) == [("topic-open", severity)]
    assert "Lithium" in found(root, stage)[0].message


def test_before_drafting_the_open_topics_are_one_note(root: Path) -> None:
    def open_all(topics: list[dict[str, Any]]) -> None:
        for topic, ending in zip(topics, ("covered", "nothing_found", "left_out"), strict=True):
            del topic[ending]

    changed(root, open_all)
    [note] = found(root, "design")
    assert note.severity == "info"
    assert "3 of the 3" in note.message and "Herbal remedies" in note.message
    assert said(root, "drafting") == [("topic-open", "warn")] * 3


def test_each_finding_stands_on_its_topic_s_line(root: Path) -> None:
    path = changed(root, lambda topics: topics[2].pop("left_out")) / "literature" / "topics.yaml"
    [one] = found(root)
    assert "id: lithium" in path.read_text(encoding="utf-8").splitlines()[one.line - 1]


def test_a_list_out_of_shape_is_said_and_never_passes_for_a_list(root: Path) -> None:
    write(root, "literature/topics.yaml", "topics: [\n")
    assert said(root) == [("schema-violation", "fail")]
    for change in (
        lambda topics: topics[0].pop("from"),
        lambda topics: topics[0].update({"terms": {}}),
        lambda topics: topics[0].update({"from": []}),
        lambda topics: topics[0]["covered"].update(where=[]),
        lambda topics: topics[1]["nothing_found"].update(searches=[]),
        lambda topics: topics[2]["left_out"].pop("by"),
        lambda topics: topics[0].update(ended="covered"),
        lambda topics: topics[0]["from"].append({"review": "round-1/newcomer"}),
        # Norwegian's code, which YAML reads as the word unless it is quoted.
        lambda topics: topics[0]["terms"].update({False: ["protonpumpehemmer"]}),
    ):
        changed(root, change)
        assert {code for code, _ in said(root)} == {"schema-violation"}, change


def test_two_endings_or_two_topics_of_one_id_are_out_of_shape(root: Path) -> None:
    changed(root, lambda topics: topics[0].update(left_out=topics[2]["left_out"]))
    [one] = found(root)
    assert one.code == "schema-violation" and "covered, left_out" in one.message
    changed(root, lambda topics: topics[1].update(id="ppi"))
    [one] = found(root)
    assert one.code == "schema-violation" and "ppi" in one.message


# ------------------------------------------------------------------ covered, and where


def test_a_topic_is_not_where_the_list_says(root: Path) -> None:
    for where, why in (
        (["Kidney stones"], "no heading is called 'Kidney stones'"),
        (["Other medicines"], "'Other medicines' holds none of its words"),
        (["Discussion", "Other medicines"], "'Other medicines' holds none of its words"),
    ):
        changed(root, lambda topics, where=where: topics[0]["covered"].update(where=where))
        for stage, severity in (("design", "info"), ("drafting", "warn"), ("submission", "fail")):
            assert said(root, stage) == [("topic-not-where-said", severity)]
        [one] = found(root)
        assert why in one.message
        assert "'Stomach medicines'" in one.hint, "where it is named is offered"


@pytest.mark.parametrize("where", ["Abstract", "Introduction", "Scope", "Funding",
                                   ["Abstract", "Introduction"]])  # fmt: skip
def test_a_topic_the_paper_only_announces_is_not_covered(root: Path, where) -> None:
    """The case this is for: a topic named in the Introduction, and in no section after it."""
    changed(root, lithium_covered(where))
    [one] = found(root)
    assert one.code == "topic-not-where-said" and "announce" in one.message
    assert "no section but the opening ones names it" in one.hint


def test_an_opening_section_named_beside_the_one_that_covers_it_is_nothing(root: Path) -> None:
    changed(root, lambda topics: topics[0]["covered"].update(where=["Abstract", "Discussion"]))
    assert said(root) == []


def test_a_heading_is_matched_by_its_words_and_a_parent_holds_its_subsections(root: Path) -> None:
    for where in ("Findings", "findings", "stomach medicines", "2.1 Stomach medicines",
                  "Findings, Stomach medicines", "**Stomach medicines**"):  # fmt: skip
        changed(root, lambda topics, where=where: topics[0]["covered"].update(where=where))
        assert said(root) == [], where


def test_a_paper_under_its_own_title_keeps_its_introduction_apart(root: Path) -> None:
    """Every heading one level down, the title typed over them: naming the title is naming the
    paper, whose Introduction, and whose title, still cover nothing."""
    body = re.sub(r"(?m)^#", "##", PAPER.split("---\n", 2)[2])
    write(root, "manuscript/main.md", "# Lithium and other medicines\n" + body)
    changed(root, lithium_covered("Introduction"))
    assert said(root) == [("topic-not-where-said", "warn")]
    changed(root, lithium_covered("Lithium and other medicines"))
    assert said(root) == [("topic-not-where-said", "warn")]


@pytest.mark.parametrize("tail", [
    "# References", "# Appendix\n\nNothing more.", "# Supplementary table 1\n\nNothing more.",
    "# Glossary\n\nNothing more.", "# Funding\n\nNone.\n\n# References",
    "# Afterword\n\nNothing more.",
])  # fmt: skip
def test_a_paper_under_its_title_keeps_its_introduction_apart_with_a_second_top_heading(
    root: Path, tail: str
) -> None:
    """The back matter typed at the title's level (round 1 of #1212): the title was no longer the
    one heading over the others, and the Introduction under it covered a topic."""
    body = re.sub(r"(?m)^#", "##", PAPER.split("---\n", 2)[2])
    write(root, "manuscript/main.md", f"# Medicines and the kidney\n{body}\n{tail}\n")
    for where in ("Abstract", "Introduction", "Scope", "Medicines and the kidney"):
        changed(root, lithium_covered(where))
        assert said(root, "submission") == [("topic-not-where-said", "fail")], where
    changed(root, lambda topics: topics[0]["covered"].update(where="Medicines and the kidney"))
    assert said(root, "submission") == []


@pytest.mark.parametrize("opening", [
    "Background", "Rationale and objectives", "Introduction", "Highlights", "Key points",
    "Plain language summary",
])  # fmt: skip
@pytest.mark.parametrize("tail", [
    "# References", "# Appendix\n\nNothing more.", "# Figure legends\n\nFigure 1. A forest.",
    # Round 2: any heading at the title's level, the back matter's and the body's.
    "# Trial registration\n\nNCT0001.", "# Author information\n\nA. Author.",
    "# Conclusion\n\nOmeprazole matters.", "# Conclusions\n\nNone.", "# Discussion\n\nNone.",
    "# Limitations\n\nNone.", "# Future directions\n\nNone.", "# Twitter\n\n@a.",
    "# Declarations\n\n## Funding\n\nNone.", "# Acknowledgements\n\nNone.\n\n# References",
    "# Conclusion\n\nNone.\n\n# Appendix\n\n## Search strategy\n\nlithium[tiab].",
])  # fmt: skip
def test_background_under_the_title_is_the_introduction_whatever_stands_beside_the_title(
    root: Path, opening: str, tail: str
) -> None:
    """The heading the opening section stands under first is the paper's title, whatever other
    heading stands at its level (rounds 1 and 2 of #1212)."""
    write(root, "manuscript/main.md",
          f"# Medicines and the kidney\n\n## {opening}\n\nLithium is old.\n\n"
          f"## Findings\n\nNephritis followed omeprazole.\n\n{tail}\n")  # fmt: skip
    changed(root, lambda topics: (topics[0]["covered"].update(where="Findings"),
                                  lithium_covered(opening)(topics)))  # fmt: skip
    assert said(root, "submission") == [("topic-not-where-said", "fail")]


def test_the_text_before_the_first_section_is_the_introduction(root: Path) -> None:
    """As Nature's papers open, under their typed title or under nothing: naming the title names
    the paper, whose opening covers nothing."""
    text = "Lithium is old.\n\n{0} Findings\n\nNephritis followed omeprazole.\n"
    for where, paper in (
        ("main text", text.format("#")),
        ("main text", f"{LETTER}\n# Methods\n\nShort.\n\n# Findings\n\nOmeprazole.\n"),
        ("main text", f"{LETTER}\n# Supplements and stomach drugs\n\n{'A dose. ' * 40}\n\n"
                      "# Findings\n\nOmeprazole.\n"),
        ("main text", "# Old medicines\n\n" + text.format("##")),
        ("Old medicines", "# Old medicines\n\n" + text.format("##")),
    ):
        write(root, "manuscript/main.md", paper)
        changed(root, lambda topics, where=where: (
            topics[0]["covered"].update(where="Findings"),
            lithium_covered(where)(topics)))  # fmt: skip
        [one] = found(root, "submission")
        assert one.code == "topic-not-where-said", (where, paper)
        assert "no section but the opening ones names it" in one.hint, (where, paper)


def test_the_heading_that_holds_the_text_is_over_the_paper(root: Path) -> None:
    """The Abstract above it, the sections one level down, a Background the first of them."""
    write(root, "manuscript/main.md",
          "# Abstract\n\nOld medicines.\n\n# Main text\n\n## Background\n\nLithium is old.\n\n"
          "## Findings\n\nNephritis followed omeprazole.\n\n# References\n")  # fmt: skip
    for where in ("Background", "Main text"):
        changed(root, lambda topics, where=where: (
            topics[0]["covered"].update(where="Main text"),
            lithium_covered(where)(topics)))  # fmt: skip
        assert said(root, "submission") == [("topic-not-where-said", "fail")], where


@pytest.mark.parametrize("title", [
    "Medicines and the kidney", "Rationale and design of the LITHIUM trial",
    "Background and design of a kidney registry", "Introduction to kidney injury by medicines",
    "Rationale, design and baseline characteristics of the LITHIUM trial",
    "Background & methods of a kidney registry", "Rationale for and design of the LITHIUM trial",
    "Introduction et conception d'une cohorte rénale", "Results of the LITHIUM trial",
    "Findings from a kidney registry", "Rationale and methods of a kidney registry",
])  # fmt: skip
@pytest.mark.parametrize("tail", [
    "# Trial registration\n\nNCT0001.", "# Conclusion\n\nBeware.",
    "# Additional information\n\n## Funding\n\nNone.",
    "# Supplementary information\n\n## Abbreviations\n\nPPI, proton pump inhibitor.",
    "# Back matter\n\n## Acknowledgements\n\nThanks.",
    "# Other information\n\n## Author contributions\n\nAll.",
    "# Statements\n\n## Ethics approval\n\nGranted.", "# End matter\n\n## References\n\n1. A.",
])  # fmt: skip
def test_the_title_is_found_whatever_it_says_and_whatever_heading_stands_beside_it(
    root: Path, title: str, tail: str
) -> None:
    """Round 3 of #1212: a title that opens like an Introduction, or like a part of the body, and
    goes on to its matter is a title; and a heading whose first section is a statement or the
    references opens no paper."""
    write(root, "manuscript/main.md",
          f"# {title}\n\n## Background\n\nLithium is old.\n\n"
          f"## Findings\n\nNephritis followed omeprazole.\n\n{tail}\n")  # fmt: skip
    changed(root, lambda topics: (topics[0]["covered"].update(where="Findings"),
                                  lithium_covered("Background")(topics)))  # fmt: skip
    assert said(root, "submission") == [("topic-not-where-said", "fail")]


@pytest.mark.parametrize("page", [
    "## Authors\n\nA. Writer.", "## Affiliations\n\nA university.",
    "## Corresponding author\n\nA. Writer.", "## Keywords\n\nkidney; medicines",
    "## Author information\n\nA. Writer.\n\n## Keywords\n\nkidney",
    # Round 4: the statements a Word manuscript puts under its title.
    "## Abbreviations\n\nPPI, proton pump inhibitor.", "## Funding\n\nNone.",
    "## List of abbreviations\n\nPPI.\n\n## Funding\n\nNone.",
    "## Conflicts of interest\n\nNone.", "## Data availability statement\n\nOn request.",
    "## Word count\n\n3,000.\n\n## Acknowledgements\n\nThanks.", "## Ethics approval\n\nGranted.",
    "## References\n\n1. A.", "## Trial registration\n\nNCT0001.", "## Disclaimer\n\nNone.",
    # Round 5: front matter of any name.
    "## Abbreviations and acronyms\n\nPPI.", "## Nonstandard abbreviations and acronyms\n\nPPI.",
    "## Trial registration number\n\nNCT0001.", "## Registration\n\nNCT0001.",
    "## PROSPERO registration\n\nCRD0001.", "## ClinicalTrials.gov identifier\n\nNCT0001.",
    "## Author affiliations\n\nA university.", "## Preprint\n\nPosted before.",
])  # fmt: skip
@pytest.mark.parametrize("tail", ["# Conclusion\n\nBeware.", "# Trial registration\n\nNCT0001."])
def test_the_title_s_opening_is_read_past_its_title_page(root: Path, page: str, tail: str) -> None:
    """The authors, their affiliations or the keywords before the Background: the title's first
    section is still its opening (round 3 of #1212)."""
    write(root, "manuscript/main.md",
          f"# Medicines and the kidney\n\n{page}\n\n## Background\n\nLithium is old.\n\n"
          f"## Findings\n\nNephritis followed omeprazole.\n\n{tail}\n")  # fmt: skip
    changed(root, lambda topics: (topics[0]["covered"].update(where="Findings"),
                                  lithium_covered("Background")(topics)))  # fmt: skip
    assert said(root, "submission") == [("topic-not-where-said", "fail")]


@pytest.mark.parametrize("beside", [
    "# Online supplement\n\n## Methods\n\nA search.\n\n## Rationale\n\nWhy.",
    "# Commentary\n\n## Conclusions\n\nBeware.\n\n## Key points\n\nThree.",
])  # fmt: skip
def test_a_part_of_the_body_ends_what_is_read_under_a_heading(root: Path, beside: str) -> None:
    """Round 5 of #1212: past a part of the body or a conclusion, a section that opens like an
    opening one opens no paper, and the title beside it is still the title."""
    write(root, "manuscript/main.md",
          "# Medicines and the kidney\n\n## Background\n\nLithium is old.\n\n## Findings\n\n"
          f"Nephritis followed omeprazole.\n\n# Conclusion\n\nBeware.\n\n{beside}\n")  # fmt: skip
    changed(root, lambda topics: (topics[0]["covered"].update(where="Findings"),
                                  lithium_covered("Background")(topics)))  # fmt: skip
    assert said(root, "submission") == [("topic-not-where-said", "fail")]


def test_a_heading_beside_the_title_with_an_opening_of_its_own_loses_the_title(
    root: Path,
) -> None:
    """Known gaps: "Study protocol" over "Design" and "Rationale" opens too, and of two headings
    that open, neither is the title."""
    write(root, "manuscript/main.md",
          "# Medicines and the kidney\n\n## Background\n\nLithium is old.\n\n## Findings\n\n"
          "Nephritis followed omeprazole.\n\n# Conclusion\n\nBeware.\n\n# Study protocol\n\n"
          "## Design\n\nA cohort.\n\n## Rationale\n\nWhy.\n")  # fmt: skip
    changed(root, lambda topics: (topics[0]["covered"].update(where="Findings"),
                                  lithium_covered("Background")(topics)))  # fmt: skip
    assert said(root, "submission") == []


@pytest.mark.parametrize(("paper", "opening"), [
    ("# Introduction to kidney injury\n\n## Background\n\nLithium is old.\n\n## Aims\n\nTo "
     "count.\n\n# Methods\n\nA cohort.\n\n# Results\n\nLithium and omeprazole injured two.\n",
     "Background"),
    ("# Rationale for this review\n\nLithium is old.\n\n# Methods\n\nA cohort.\n\n# Results\n\n"
     "Lithium and omeprazole injured two.\n", "Rationale for this review"),
    ("# Background\n\nLithium is old.\n\n# Methods\n\nA cohort.\n\n# Results\n\nLithium and "
     "omeprazole injured two.\n", "Background"),
])  # fmt: skip
def test_a_paper_whose_sections_open_like_a_title_s_keeps_its_opening(
    root: Path, paper: str, opening: str
) -> None:
    """Round 3 of #1212: the Results cover the topic and the opening does not, whether the
    opening heading is the title or the paper's Introduction."""
    write(root, "manuscript/main.md", paper)
    changed(root, lambda topics: (topics[0]["covered"].update(where="Results"),
                                  lithium_covered("Results")(topics)))  # fmt: skip
    assert said(root, "submission") == []
    changed(root, lambda topics: (topics[0]["covered"].update(where="Results"),
                                  lithium_covered(opening)(topics)))  # fmt: skip
    assert said(root, "submission") == [("topic-not-where-said", "fail")]


def test_an_appendix_that_opens_like_a_paper_keeps_its_background(root: Path) -> None:
    """A protocol in a supplement, beside another appendix: no appendix is the title, and the
    protocol's Background is its own (round 3 of #1212)."""
    write(root, "manuscript/supplementary/s1.md",
          "# Appendix S1. Protocol\n\n## Background\n\nLithium is common.\n\n## Design\n\n"
          "Lithium again.\n\n# Appendix S2. Search strategy\n\nx.\n")  # fmt: skip
    for where in ("Appendix S1. Protocol", "Background"):
        changed(root, lithium_covered(where))
        assert said(root, "submission") == [], where


def test_a_section_with_its_own_background_is_no_title(root: Path) -> None:
    """A Background first under one heading of several is a section's own, where another heading
    holds the paper's opening, or a part of the body holds it."""
    for paper in (
        "# Introduction\n\nOld.\n\n# Methods\n\n## Background\n\nLithium.\n\n## Data\n\nx.\n\n"
        "# Findings\n\nOmeprazole.\n",
        "# Abstract\n\nOld.\n\n# Results\n\n## Background\n\nLithium.\n\n## Rates\n\nx.\n\n"
        "# Findings\n\nOmeprazole.\n",
        # Round 3: nothing else at the top tells the paper's sections from a title.
        *(f"# {part}\n\n## Background\n\nLithium.\n\n## Data\n\nx.\n\n# Findings\n\nOmeprazole.\n\n"
          "# Conclusion\n\nNone.\n" for part in (
              "Methods", "Results", "Discussion", "2. Patients and methods", "Statistical methods",
              "Study design and methods", "Results of the study", "Results and discussion")),
    ):
        write(root, "manuscript/main.md", paper)
        changed(root, lambda topics: (topics[0]["covered"].update(where="Findings"),
                                      lithium_covered("Background")(topics)))  # fmt: skip
        assert said(root, "submission") == [], paper


@pytest.mark.parametrize("before", [
    "", "## Toxicity\n\nNephritis.\n\n## Background therapy\n\nOld.\n\n",
])  # fmt: skip
def test_the_one_chapter_with_an_opening_is_read_as_the_title(root: Path, before: str) -> None:
    """Known gaps: its Background covers nothing, though it is the chapter's own, wherever it
    stands in the chapter (round 5 of #1212)."""
    write(root, "manuscript/main.md",
          f"# Lithium\n\n{before}## Background\n\nLithium is old.\n\n## Doses\n\nNephritis.\n\n"
          "# Statins\n\n## Toxicity\n\nOmeprazole.\n")  # fmt: skip
    changed(root, lambda topics: (topics[0]["covered"].update(where="Statins"),
                                  lithium_covered("Background")(topics)))  # fmt: skip
    assert said(root, "submission") == [("topic-not-where-said", "fail")]


def test_a_part_of_the_body_named_in_other_words_is_read_as_the_title(root: Path) -> None:
    """Known gaps: "Main findings" is no Results to the package, and its Background covers
    nothing, though it is the section's own."""
    write(root, "manuscript/main.md",
          "# Main findings\n\n## Background\n\nLithium.\n\n## Data\n\nx.\n\n# Findings\n\n"
          "Omeprazole.\n\n# Conclusion\n\nNone.\n")  # fmt: skip
    changed(root, lambda topics: (topics[0]["covered"].update(where="Findings"),
                                  lithium_covered("Background")(topics)))  # fmt: skip
    assert said(root, "submission") == [("topic-not-where-said", "fail")]


@pytest.mark.parametrize("page", ["", "## Authors\n\nA. Writer.\n\n## Abbreviations\n\nPPI.\n\n"])
@pytest.mark.parametrize("layout", [
    "# Abstract\n\nOld medicines.\n\n{title}", "{title}\n# Abstract\n\nOld medicines.\n",
    "# Abstract in French\n\nVieux.\n\n{title}",
])  # fmt: skip
def test_a_title_beside_an_abstract_at_the_top_is_the_title(
    root: Path, layout: str, page: str
) -> None:
    """Round 6 of #1212: an Abstract at the top, before the title or after it, hid the title,
    and its Background covered; the title holds its own Abstract beside one in French."""
    own = "## Abstract\n\nOld.\n\n" if "French" in layout else ""
    title = (f"# Medicines and the kidney\n\n{own}{page}## Background\n\nLithium is old.\n\n"
             "## Findings\n\nNephritis followed omeprazole.\n")  # fmt: skip
    write(root, "manuscript/main.md", layout.format(title=title))
    changed(root, lambda topics: (topics[0]["covered"].update(where="Findings"),
                                  lithium_covered("Background")(topics)))  # fmt: skip
    assert said(root, "submission") == [("topic-not-where-said", "fail")]


@pytest.mark.parametrize("own", ["## Abstract\n\nOld.", "## Introduction\n\nOld."])
def test_a_title_that_holds_its_own_abstract_beside_another_is_the_title(
    root: Path, own: str
) -> None:
    """Beside an Abstract in French at the top, the title that holds its own Abstract or its
    Introduction is the title, whatever comes before it (round 6 of #1212)."""
    write(root, "manuscript/main.md",
          "# Abstract in French\n\nVieux.\n\n# Medicines and the kidney\n\n## Abbreviations and "
          f"acronyms\n\nPPI.\n\n{own}\n\n## Background\n\nLithium is old.\n\n## Findings\n\n"
          "Nephritis followed omeprazole.\n")  # fmt: skip
    changed(root, lambda topics: (topics[0]["covered"].update(where="Findings"),
                                  lithium_covered("Background")(topics)))  # fmt: skip
    assert said(root, "submission") == [("topic-not-where-said", "fail")]


def test_front_matter_of_another_name_hides_the_title_beside_an_abstract(root: Path) -> None:
    """Known gaps: beside an Abstract at the top, the title's opening is its first section past
    a title page's labels, the statements and the references, and "Abbreviations and acronyms"
    is none of them: the title's Background covers."""
    write(root, "manuscript/main.md",
          "# Abstract\n\nOld medicines.\n\n# Medicines and the kidney\n\n## Abbreviations and "
          "acronyms\n\nPPI.\n\n## Background\n\nLithium is old.\n\n## Findings\n\n"
          "Nephritis followed omeprazole.\n")  # fmt: skip
    changed(root, lambda topics: (topics[0]["covered"].update(where="Findings"),
                                  lithium_covered("Background")(topics)))  # fmt: skip
    assert said(root, "submission") == []


@pytest.mark.parametrize("own", ["Key points", "Background"])
def test_a_chapter_beside_the_abstract_is_no_title(root: Path, own: str) -> None:
    """With the Abstract at the top, the paper's sections are at the top too: a chapter whose
    own Key points come after its first section is no title (round 5 of #1212)."""
    write(root, "manuscript/main.md",
          f"# Abstract\n\nOld.\n\n# Lithium\n\n## Pharmacology\n\nx.\n\n## {own}\n\nLithium.\n\n"
          "# Statins\n\n## Pharmacology\n\nOmeprazole.\n")  # fmt: skip
    changed(root, lambda topics: (topics[0]["covered"].update(where="Statins"),
                                  lithium_covered(own)(topics)))  # fmt: skip
    assert said(root, "submission") == []


def test_a_chapter_is_not_the_paper_s_title(root: Path) -> None:
    """Two chapters, each with a Background: neither heading is over the paper, and each names
    what it is about. With one, it is read as the title (Known gaps, round 5 of #1212)."""
    write(root, "manuscript/main.md",
          "# Lithium\n\n## Background therapy\n\nIt is old.\n\n## Background\n\nIt is toxic."
          "\n\n# Stomach medicines\n\n## Background\n\nOld too.\n\n## Omeprazole\n\n"
          "Nephritis followed.\n")  # fmt: skip
    changed(root, lambda topics: (topics[0]["covered"].update(where="Stomach medicines"),
                                  lithium_covered("Lithium")(topics)))  # fmt: skip
    assert said(root, "submission") == []


@pytest.mark.parametrize("title", [
    "Background therapy with lithium", "Rationale for combination therapy with lithium",
    "Abstract reasoning under lithium", "Abstract words", "Introduction of lithium into practice",
    "Introduction to lithium therapy", "Background and dose of lithium",
    "Background rates", "Bibliography of lithium", "References to lithium in old pharmacopoeias",
    "Key findings", "Significance",
])  # fmt: skip
def test_a_body_section_whose_title_opens_like_an_introduction_is_the_body_s(
    root: Path, title: str
) -> None:
    """Round 1 of #1212: at the top level, as a narrative review's sections stand, each was said
    to announce the paper and cover nothing."""
    write(root, "manuscript/main.md",
          PAPER.replace("## Other medicines\n", f"# {title}\n\nLithium injured two.\n"))
    changed(root, lithium_covered(title))
    assert said(root, "submission") == []


@pytest.mark.parametrize("title", [
    "Introduction to old medicines", "Rationale for old medicines: a review",
    "Background rates of kidney injury", "Introduction: a primer on old medicines",
    "Abstract reasoning under old medicines",
])  # fmt: skip
@pytest.mark.parametrize("first", ["Introduction", "Abstract", "Background"])
def test_a_paper_whose_title_opens_like_an_introduction_covers_its_topics(
    root: Path, title: str, first: str
) -> None:
    """The title typed over the sections is over the paper, whatever word it opens with."""
    if first == "Background" and ":" in title[:14]:
        return  # "Introduction: ..." over a Background is an Introduction
    write(root, "manuscript/main.md",
          f"# {title}\n\n## {first}\n\nOld.\n\n## Findings\n\nLithium, omeprazole.\n\n"
          "# References\n")  # fmt: skip
    changed(root, letter_topics("Findings"))
    assert said(root, "submission") == []
    changed(root, letter_topics(first))
    assert [code for code, _ in said(root)] == ["topic-not-where-said"] * 2


def test_a_lone_section_beside_an_introduction_is_no_title(root: Path) -> None:
    """Its own words cover, however short beside its subsections'; and so in a supplement, whose
    one heading may be over one thing."""
    findings = f"# Findings\n\nLithium.\n\n## Others\n\n{'Omeprazole, at a dose. ' * 20}\n"
    write(root, "manuscript/main.md",
          f"# Introduction to kidney injury\n\nOld.\n\n{findings}\n# References\n")  # fmt: skip
    changed(root, letter_topics("Findings"))
    assert said(root, "submission") == []
    write(root, "manuscript/main.md", "# Introduction\n\nOld.\n\n# Results\n\nNone.\n")
    write(root, "manuscript/supplementary/s1.md", findings)
    assert said(root, "submission") == []


@pytest.mark.parametrize("title", ["Informed consent", "Ethics", "Support", "Transparency",
                                   "Disclosure", "Patient and public involvement"])  # fmt: skip
def test_a_section_called_as_a_statement_is_one_where_the_paper_s_text_is_over(
    root: Path, title: str
) -> None:
    """A review of consent has a section on it, between others; after the last, it is a journal's
    statement, as it is before the first."""
    section = f"# {title}\n\nLithium was given.\n\n"
    findings, rest = "# Findings\n\nOmeprazole.\n\n", "# Conclusion\n\nBeware.\n"
    for paper, covers in ((f"# Introduction\n\nOld.\n\n{section}{findings}{rest}", True),
                          (f"# Introduction\n\nOld.\n\n{findings}{section}{rest}", False),
                          (f"# Introduction\n\nOld.\n\n{findings}{rest}{section}", False),
                          (f"{section}# Introduction\n\nOld.\n\n{findings}", False)):
        write(root, "manuscript/main.md", paper)
        changed(root, lambda topics: (topics[0]["covered"].update(where="Findings"),
                                      lithium_covered(title)(topics)))  # fmt: skip
        assert bool(said(root, "submission")) is not covers, paper


@pytest.mark.parametrize("title", [
    "Introduction", "1. Introduction", "**Introduction**", "INTRODUCTION", "Introduction:",
    "Introduction and objectives", "Introduction: old medicines", "Introduction (short)",
    "Introduction générale", "Introduction et objectifs", "Introduction / Background",
    "Introduction and literature review", "Introduction to this review", "Background",
    "Background and aims", "2 Background & objectives", "Background \N{EN DASH} old medicines",
    "Background of the study", "Rationale", "Rationale for the review", "Rationale and scope",
    "Introduction to kidney injury", "Background on kidney injury",
    "Background and burden of kidney injury", "Rationale for looking at old medicines",
    "Abstract", "Structured abstract", "Abstract (English)", "Abstract and keywords",
    "**Abstract**", "Abstract in English", "Abstract: old medicines",
    "Introduction - old medicines",
    "Graphical abstract", "Highlights", "Key findings", "Significance", "Lay summary",
    "References and notes", "References", "Competing interests",
])  # fmt: skip
def test_a_paper_s_opening_section_covers_nothing_whatever_its_title_adds(
    root: Path, title: str
) -> None:
    """Every way the paper may title the section that stands first."""
    write(root, "manuscript/main.md",
          f"# {title}\n\nLithium is old.\n\n# Findings\n\nNephritis followed omeprazole.\n")
    changed(root, lambda topics: (topics[0]["covered"].update(where="Findings"),
                                  lithium_covered(title)(topics)))  # fmt: skip
    [one] = found(root, "submission")
    assert "announces it and covers nothing" in one.message


LETTER = ("Lithium injured two patients, and no study has followed proton pump inhibitors in "
          "them.\n")  # fmt: skip


def letter_topics(where: object) -> Callable[[list[dict[str, Any]]], object]:
    return lambda topics: (topics[0]["covered"].update(where=where),
                           lithium_covered(where)(topics))  # fmt: skip


@pytest.mark.parametrize("paper", [
    LETTER, f"---\ntitle: A letter\n---\n\n{LETTER}", f"{LETTER}\n# References\n",
    f"{LETTER}\n## Funding\n\nNone.\n\n## References\n", f"{LETTER}\n# Conclusion\n\nBeware.\n",
    f"{LETTER}\n# Appendix\n\nA form.\n", f"{LETTER}\n# Who we are\n\nTwo nurses.\n",
    f"{LETTER}\n# Table 1. Doses\n\n{'A dose. ' * 40}\n",
    f"# Old medicines\n\n{LETTER}\n## References\n",
])  # fmt: skip
def test_a_paper_without_headings_covers_a_topic_in_its_main_text(root: Path, paper: str) -> None:
    """Round 1 of #1212: text under no heading was read by nothing, so a letter could cover no
    topic, whatever `where` said."""
    write(root, "manuscript/main.md", paper)
    for where in ("main text", "Main text", ["main text"]):
        changed(root, letter_topics(where))
        assert said(root, "submission") == [], where
    changed(root, letter_topics("Letter"))
    for one in found(root, "submission"):
        assert "'main text'" in one.hint or "Old medicines" in one.hint, "what to write is said"
    write(root, "manuscript/main.md", paper.replace("Lithium", "Salts"))
    changed(root, letter_topics("main text"))
    [one] = found(root, "submission")
    assert "holds none of its words" in one.message and "no section names it" in one.hint


def test_a_letter_under_its_typed_title_is_named_by_it(root: Path) -> None:
    for paper in (f"# Old medicines\n\n{LETTER}", f"# Old medicines\n\n{LETTER}\n# References\n"):
        write(root, "manuscript/main.md", paper)
        for where in ("Old medicines", "main text"):
            changed(root, letter_topics(where))
            assert said(root, "submission") == [], (where, paper)
    # Its title names what it is about, and the text under it says nothing of it.
    write(root, "manuscript/main.md",
          f"# Lithium and others\n\n{LETTER.replace('Lithium', 'Salts')}\n# References\n")
    changed(root, letter_topics("Lithium and others"))
    assert said(root, "submission") == [("topic-not-where-said", "fail")]


def test_a_supplement_without_headings_is_the_supplement(root: Path) -> None:
    write(root, "manuscript/supplementary/s1.md", "Lithium is rare.\n")
    changed(root, lithium_covered("supplement"))
    assert said(root, "submission") == []
    changed(root, lithium_covered("main text"))
    assert said(root, "submission") == [("topic-not-where-said", "fail")], "another document's"
    # A heading that holds the word is still found by it.
    write(root, "manuscript/supplementary/s1.md",
          "Salts are rare.\n\n# Supplement 1. Further medicines\n\nLithium is rare.\n")
    changed(root, lithium_covered("supplement"))
    assert said(root, "submission") == []


def test_a_heading_called_main_text_is_that_section(root: Path) -> None:
    """As BMC's reviews are set: Background, Main text, Conclusions."""
    write(root, "manuscript/main.md",
          "# Background\n\nLithium is old.\n\n# Main text\n\n## Stomach medicines\n\n"
          "Omeprazole is not.\n\n# Conclusions\n\nBeware.\n")  # fmt: skip
    changed(root, letter_topics("Main text"))
    [one] = found(root, "submission")
    assert one.subject == "lithium" and "holds none of its words" in one.message


def test_a_latex_letter_without_sections_covers_a_topic_in_its_main_text(root: Path) -> None:
    """With an Abstract, which the printed view closes by a heading of no title, and without."""
    (root / "manuscript" / "main.md").unlink()
    for abstract in ("", "\\begin{abstract}\nA letter.\n\\end{abstract}\n"):
        write(root, "manuscript/main.tex",
              "\\documentclass{article}\n\\title{Old medicines}\n\\begin{document}\n"
              f"{abstract}{LETTER}\\end{{document}}\n")  # fmt: skip
        changed(root, letter_topics("main text"))
        assert said(root, "submission") == [], abstract


def test_background_inside_the_results_is_the_results(root: Path) -> None:
    write(root, "manuscript/main.md",
          PAPER.replace("## Stomach medicines", "## Background therapy"))  # fmt: skip
    changed(root, lambda topics: topics[0]["covered"].update(where="Background therapy"))
    assert said(root) == []


def test_the_supplement_covers_a_topic_as_the_main_text_does(root: Path) -> None:
    changed(root, lithium_covered("Further medicines"))
    assert said(root) == [("topic-not-where-said", "warn")]
    write(root, "manuscript/supplementary/s1.md", "# Further medicines\n\nLithium is rare.\n")
    assert said(root) == []


def test_a_citation_key_a_comment_a_binding_or_a_link_does_not_name_a_topic(root: Path) -> None:
    changed(root, lithium_covered("Other medicines"))
    value = Value(key="lithium.n", value=3, display="3", origin=RESULTS)
    for written in (
        "Some are known [@lithiumReview2019].", "As @lithiumReview2019 found.",
        "Some <!-- lithium? --> are known.", "There were {{results.lithium.n}} reports.",
        "See [the notes](https://example.org/lithium).", "{{figure.lithium}}",
    ):  # fmt: skip
        write(root, "manuscript/main.md", PAPER.replace("The evidence on other drugs is thin.",
                                                        written))  # fmt: skip
        assert said(root, namespace={"results.lithium.n": value}) == [
            ("topic-not-where-said", "warn")
        ], written


def test_a_value_s_display_and_an_emitted_table_s_words_name_a_topic(root: Path) -> None:
    changed(root, lithium_covered("Other medicines"))
    write(root, "manuscript/main.md",
          PAPER.replace("The evidence on other drugs is thin.", "{{results.top}}\n\n{{table.t}}"))
    drug = Value(key="top", value="lithium", display="lithium", origin=RESULTS)
    assert said(root) == [("topic-not-where-said", "warn")]
    assert said(root, namespace={"results.top": drug}) == []
    for caption, cell in (("Reports of lithium", "a"), (None, "Lithium")):
        table = Table(key="t", columns=("Drug",), rows=((cell,),), caption=caption,
                      align=("left",), quoted=False, source=Path("t.json"))  # fmt: skip
        assert said(root, results=Results(t=table)) == []


def test_a_latex_paper_is_read_as_it_prints(root: Path) -> None:
    (root / "manuscript" / "main.md").unlink()
    latex = (
        "\\documentclass{article}\n\\title{Medicines and kidney injury}\n\\begin{document}\n"
        "\\begin{abstract}\nLithium is discussed.\n\\end{abstract}\n"
        "\\section{Introduction}\nLithium injures the kidney.\n"
        "\\section{Findings}\nNephritis followed \\emph{omeprazole} \\citep{lithium2019}.\n"
        "% lithium\n\\section{Discussion}\nProton-pump\ninhibitors are overused.\n"
        "\\end{document}\n"
    )
    write(root, "manuscript/main.tex", latex)
    changed(root, lambda topics: topics[0]["covered"].update(where=["Findings", "Discussion"]))
    assert said(root) == []
    for where in ("Abstract", "Introduction", "Findings"):
        changed(root, lambda topics, where=where: (
            topics[0]["covered"].update(where="Findings"), topics[2].pop("left_out"),
            topics[2].update(covered={"where": where})))  # fmt: skip
        assert said(root) == [("topic-not-where-said", "warn")], where


# ------------------------------------------------------------------ nothing found, left out


def test_nothing_found_by_a_query_that_never_named_the_topic(root: Path) -> None:
    def ask(*queries: str) -> None:
        changed(root, lambda topics: topics[1]["nothing_found"].update(searches=[
            {"source": "PubMed", "query": query, "searched_on": "2026-11-02"}
            for query in queries]))  # fmt: skip

    ask("plants AND kidney injury")
    for stage, severity in (("design", "info"), ("drafting", "warn"), ("submission", "fail")):
        assert said(root, stage) == [("topic-not-searched", severity)]
    ask("plants AND kidney injury", "nephropathy")
    assert "none of the 2 queries" in found(root)[0].message
    ask("plants AND kidney injury", "herb* AND kidney")
    assert said(root) == []


@pytest.mark.parametrize("why", ["Noted; not edited.", "noted", "N/A", "TBD", "none", "-",
                                 "See above", "No change"])  # fmt: skip
def test_a_reason_that_gives_none_ends_nothing(root: Path, why: str) -> None:
    """ "Noted; not edited" answered the reviewer's finding the topic was lost with."""
    changed(root, lambda topics: topics[2]["left_out"].update(why=why))
    assert said(root, "submission") == [("topic-open", "fail")]


def test_a_model_decides_nothing(root: Path) -> None:
    changed(root, lambda topics: topics[2]["left_out"].update(by="Claude"))
    assert said(root) == [("topic-decision-not-human", "warn")]
    assert said(root, "submission") == [("topic-decision-not-human", "fail")]


def test_a_topic_with_no_word_in_a_language_searched(root: Path) -> None:
    changed(root, lambda topics: (topics[0]["terms"].pop("fr"), topics[2]["terms"].pop("fr")))
    for stage in ("design", "drafting", "submission"):
        assert said(root, stage) == [("topic-term-missing", "warn")]
    [one] = found(root)
    assert "fr" in one.message and "Proton pump inhibitors, Lithium" in one.message
    document = kept()
    del document["languages"], document["topics"][0]["terms"]["fr"]
    keep(root, document)
    assert said(root) == [], "no language is said to be searched, so none is missed"


# ------------------------------------------------------------------ which papers keep a list


REVIEWS = ("study_type: systematic-review", "reporting_guideline: [SANRA]",
           "reporting_guideline: [PRISMA]", "reporting_guideline: [PRISMA-2020]",
           "reporting_guideline: [PRISMA-ScR, CHECKS]")  # fmt: skip
OTHERS = ("study_type: cohort", "study_type: other", "reporting_guideline: [STROBE]",
          "reporting_guideline: [PRISMA-P]", "reporting_guideline: [PRISMA for Abstracts]",
          "title_note: a review")  # fmt: skip


@pytest.mark.parametrize("line", REVIEWS)
def test_a_review_with_no_list_is_asked_for_one_and_never_failed(root: Path, line: str) -> None:
    (root / "literature" / "topics.yaml").unlink()
    write(root, "paper.yaml", f"schema: manuscript-guard/paper/1\ntitle: A title\n{line}\n")
    assert is_review(load_project(root)[0])
    assert said(root, "design") == [("topics-not-kept", "info")]
    for stage in ("drafting", "internal-review", "submission"):
        assert said(root, stage) == [("topics-not-kept", "warn")]


@pytest.mark.parametrize("line", OTHERS)
def test_another_paper_is_asked_for_nothing(root: Path, line: str) -> None:
    (root / "literature" / "topics.yaml").unlink()
    write(root, "paper.yaml", f"schema: manuscript-guard/paper/1\ntitle: A title\n{line}\n")
    assert not is_review(load_project(root)[0])
    assert said(root, "submission") == []


def test_a_review_whose_list_is_out_of_shape_is_not_told_it_has_none(root: Path) -> None:
    write(root, "paper.yaml", f"schema: manuscript-guard/paper/1\ntitle: A title\n{REVIEWS[0]}\n")
    write(root, "literature/topics.yaml", "topics: []\n")
    assert {code for code, _ in said(root)} == {"schema-violation"}


def test_an_empty_list_file_is_no_list(root: Path) -> None:
    """A file made and left empty is a review's list not kept, and nothing said would be a
    pass."""
    write(root, "literature/topics.yaml", "")
    assert said(root) == []
    write(root, "paper.yaml", "schema: manuscript-guard/paper/1\ntitle: Medicines\n"
                              "study_type: systematic-review\n")  # fmt: skip
    assert said(root) == [("topics-not-kept", "warn")]


# ------------------------------------------------------------------ what a reviewer misses


READING = {
    "schema": "manuscript-guard/review/1", "round": 3, "reviewer": "newcomer",
    "reviewed_on": "2026-11-20", "reviewed_by": "B. Reader", "verdict": "minor-revision",
    "summary": "Reads well.",
    "manuscript_sha256": "0" * 64,
}  # fmt: skip


def file_reading(root: Path, *findings: dict[str, Any], name: str = "round-3/newcomer.yaml"
                 ) -> Path:  # fmt: skip
    document = {**READING, "findings": [
        {"id": f"n{number}", "severity": "comment", "finding": "The paper leaves it out.", **one}
        for number, one in enumerate(findings, 1)]}  # fmt: skip
    if name.startswith("design/"):
        document.pop("manuscript_sha256")
        document |= {"schema": "manuscript-guard/design-review/1", "plan_sha256": "0" * 64}
    return write(root, f"review/{name}", yaml.safe_dump(document, sort_keys=False))


@pytest.mark.parametrize("severity", ["major", "minor", "comment"])
@pytest.mark.parametrize("answer", [{}, {"resolution": "Noted; not edited."},
                                    {"overridden": "Out of scope.", "overridden_by": "A. Author"}
                                    ])  # fmt: skip
def test_what_a_reviewer_says_is_missing_is_held_until_a_topic_takes_it(
    root: Path, severity: str, answer: dict[str, str]
) -> None:
    """Whatever the severity, and whatever answers the finding: the answer is where it was
    lost."""
    path = file_reading(root, {"severity": severity, "missing": "Contrast media", **answer})
    for stage, level in (("design", "warn"), ("drafting", "warn"), ("submission", "fail")):
        assert said(root, stage) == [("topic-unlisted", level)]
    [one] = found(root)
    assert one.path == path and "Contrast media" in one.message and "round-3/newcomer" in one.hint
    changed(root, lambda topics: topics[2]["from"].append(
        {"review": "round-3/newcomer", "finding": "n1"}))  # fmt: skip
    assert said(root, "submission") == []


def test_a_reading_is_named_however_much_of_its_path_is_typed(root: Path) -> None:
    file_reading(root, {"missing": "Contrast media"}, name="round-3/newcomer.gpt-x.yaml")
    for typed in ("round-3/newcomer.gpt-x", "review/round-3/newcomer.gpt-x.yaml",
                  "review\\round-3\\newcomer.gpt-x"):  # fmt: skip
        changed(root, lambda topics, typed=typed: topics[2]["from"].append(
            {"review": typed, "finding": "n1"}))  # fmt: skip
        assert said(root) == [], typed
    changed(root, lambda topics: topics[2]["from"].append(
        {"review": "round-3/newcomer", "finding": "n1"}))  # fmt: skip
    assert said(root) == [("topic-unlisted", "warn")], "the reader's reading is another's"


def test_a_paper_with_no_list_and_a_finding_that_names_a_topic(root: Path) -> None:
    """In any paper, a review or not: the finding is what asks for the list."""
    (root / "literature" / "topics.yaml").unlink()
    file_reading(root, {"missing": "Contrast media"}, {"finding": "The title is long."})
    assert said(root) == [("topic-unlisted", "warn")]
    assert said(root, "submission") == [("topic-unlisted", "fail")]


def test_what_a_reader_of_the_plan_misses_is_held_too(root: Path) -> None:
    file_reading(root, {"missing": "Contrast media"}, name="design/round-1/methodologist.yaml")
    assert said(root, "design") == [("topic-unlisted", "warn")]
    changed(root, lambda topics: topics[2]["from"].append(
        {"review": "design/round-1/methodologist", "finding": "n1"}))  # fmt: skip
    assert said(root, "design") == []


@pytest.mark.parametrize("nothing", ["none", "N/A", "No.", "nothing"])
def test_a_finding_that_names_no_topic_is_none(root: Path, nothing: str) -> None:
    file_reading(root, {"missing": nothing}, {})
    assert missing(load_project(root)[0]) == []


def test_a_reading_that_cannot_be_read_is_left_to_the_review_s_gate(root: Path) -> None:
    write(root, "review/round-3/newcomer.yaml", "findings: [\n")
    write(root, "review/round-3/notes.yaml", "findings: [{missing: Contrast media}]\n")
    assert said(root) == []


# ------------------------------------------------------------------ a topic's words


@pytest.mark.parametrize(
    ("text", "word"),
    [
        ("Proton-pump\ninhibitors were stopped.", "proton pump inhibitor"),
        ("ANTIBIOTICS", "antibiotic"), ("the nephrotoxic ones", "nephro"),
        ("**Lithium** carbonate", "lithium"), ("age*lithium", "lithium"),
        ("proton *pump* inhibitors", "proton pump inhibitor"), ("lithium salts", "lithi*"),
        ("la phytotherapie", "phytothérapie"),
        ("ΛΊΘΙΟ", "λίθιο"), ("cœur", "coeur"), ("the PPIs", "PPI"), ("PPI use", "ppi"),
        ("急性リチウム中毒の報告", "リチウム"), ("リチウムは", "リチウム"), ("ＰＰＩ薬", "PPI"),
        ("non-steroidal anti‑inflammatory drugs", "anti-inflammatory"),
        ("ACE inhibitors/ARBs", "ARB"), ("beta\N{SOFT HYPHEN}blockers", "betablocker"),
    ],
)  # fmt: skip
def test_a_topic_s_word_is_found(text: str, word: str) -> None:
    assert names(folded(text), (word,))


#: One of each way a word changes from one to several: what changes, and in which languages.
NUMBERS = (
    ("herbal remedy", "herbal remedies"), ("biopsy", "biopsies"), ("midwife", "midwives"),
    ("foreign body", "foreign bodies"), ("gas", "gases"),
    ("antibody", "antibodies"), ("diagnosis", "diagnoses"), ("metastasis", "metastases"),
    ("arthritis", "arthritides"), ("rash", "rashes"), ("skin rash", "skin rashes"),
    ("virus", "viruses"), ("abscess", "abscesses"), ("fungus", "fungi"), ("thrombus", "thrombi"),
    ("bacterium", "bacteria"), ("ovum", "ova"), ("mitochondrion", "mitochondria"),
    ("phenomenon", "phenomena"), ("protozoon", "protozoa"), ("vertebra", "vertebrae"),
    ("carcinoma", "carcinomata"), ("matrix", "matrices"), ("cortex", "cortices"),
    ("calyx", "calyces"), ("larynx", "larynges"), ("foramen", "foramina"), ("leaf", "leaves"),
    ("knife", "knives"), ("axis", "axes"), ("pregnant woman", "pregnant women"),
    ("diabetic foot", "diabetic feet"), ("wisdom tooth", "wisdom teeth"),
    ("travail", "travaux"),
    ("knockout mouse", "knockout mice"), ("head louse", "head lice"), ("child", "children"),
    ("older person", "older people"), ("genus", "genera"), ("corpus luteum", "corpora lutea"),
    ("black fly", "black flies"), ("kidney injury", "kidney injuries"),
    ("proton pump inhibitor", "proton pump inhibitors"),
    ("inhibitor of the proton pump", "inhibitors of the proton pump"),
    ("attorney general", "attorneys general"), ("NSAID", "NSAIDs"), ("PPI", "PPIs"),
    ("inhibiteur de la pompe à protons", "inhibiteurs de la pompe à protons"),
    ("anti-inflammatoire non stéroïdien", "anti-inflammatoires non stéroïdiens"),
    ("médicament antiviral", "médicaments antiviraux"), ("mal de tête", "maux de tête"),
    ("noyau", "noyaux"), ("pou", "poux"), ("œil", "yeux"), ("accident de travail",
                                                          "accidents de travail"),
    ("remedio herbal", "remedios herbales"), ("lombriz", "lombrices"),
    ("inhibidor de la bomba de protones", "inhibidores de la bomba de protones"),
    ("infecção renal", "infecções renais"), ("imagem", "imagens"),
    # Words of four letters (round 2): French, Spanish and Portuguese, Latin.
    ("anticoagulant oral", "anticoagulants oraux"), ("contraceptif oral", "contraceptifs oraux"),
    ("anticoagulante oral", "anticoagulantes orales"),
    ("contraceptivo oral", "contraceptivos orais"),
    ("item", "itens"), ("apex", "apices"), ("iris", "irides"), ("edad", "edades"),
)  # fmt: skip


@pytest.mark.parametrize(("one", "many"), NUMBERS)
def test_a_topic_s_word_is_found_in_the_other_number(one: str, many: str) -> None:
    """Round 1 of #1212: an ending was allowed after the whole term alone, so a plural inside it,
    or one that changes a word's last letters, was not found. Written in the plural, a term finds
    the singular too."""
    assert names(folded(f"Two {many} were seen."), (one,)), "the singular finds the plural"
    assert names(folded(f"One {one} was seen."), (many,)), "the plural finds the singular"
    assert query_names(f'"{many}"[tiab] AND kidney', (one,))
    assert names(folded(f"One {one.upper()}, or two {many.upper()}."), (one,))


@pytest.mark.parametrize(
    ("query", "word"),
    [
        ("remed* AND kidney", "remedy"), ("herbal remedi*", "herbal remedy"),
        ("antibodi*[tiab]", "antibody"), ("biopsie*", "biopsy"),
        ("diagnose* AND renal", "diagnosis"),
        ("inhibiteurs de la pompe*", "inhibiteur de la pompe à protons"),
        ("(kidney, proton pumps inhib*)", "proton pump inhibitor"),
    ],
)  # fmt: skip
def test_a_query_that_cuts_the_plural_short_names_the_topic(query: str, word: str) -> None:
    assert query_names(query, (word,))


@pytest.mark.parametrize(
    ("text", "word"),
    [
        ("hepatitis and fever", "hepatitis A"), ("vitamin deficiency", "vitamin D"),
        ("factor xii", "factor XI"),
        # A short word grows by its plural alone, and an abbreviation by an "s".
        ("the flux was high", "flu"), ("aves", "AF"), ("a hearing aid", "AIDS"), ("et al.", "ALS"),
        ("acetylcholinesterase inhibitors", "ACE inhibitor"), ("he would come", "coma"),
        ("cares", "CAR"), ("le taux de", "tau"), ("pour eux", "EU"), ("it gives", "GIF"),
        ("Chen et al.", "China"), ("cola drinks", "colon"),
        ("the virulence", "virus"),
        ("a pancreatic cyst", "pancreas"), ("mumbling", "mumps"),
        # The words of a phrase stay one beside the other, and in their order.
        ("the remedy was herbal", "herbal remedy"), ("proton and pump inhibitors",
                                                     "proton pump inhibitor"),
        ("remedied", "remedy"), ("diagnosed", "diagnoses"),
        # A word of one letter is whole, wherever it stands in a term (round 2).
        ("We classified hepatitis as drug induced.", "hepatitis A"),
        ("influenza as a cause", "influenza A"), ("vitamin as a supplement", "vitamin A"),
        ("la hepatitis es rara", "hepatitis E"), ("factor vs control", "factor V"),
        ("bs cell", "B cell"), ("type as personality", "type A personality"),
        ("factor xes", "factor X"),
        # Four letters: a plural of the others is no word of these.
        ("Silva da Costa", "data"), ("the scares", "scar"), ("Lem wrote", "lens"),
        ("le taux", "tau"), ("plus or minus", "MINI"), ("thes", "this"),
        ("celles qui", "cell"), ("les filles", "fill"),
    ],
)  # fmt: skip
def test_another_word_is_not_the_topic_s_in_the_other_number(text: str, word: str) -> None:
    assert not names(folded(text), (word,))


@pytest.mark.parametrize(
    ("text", "word"),
    [
        ("the service was slow", "ICE"), ("this article", "ART"), ("in party", "art"),
        ("tetralithium", "lithium"), ("the ppiase enzyme", "PPI"), ("lithiase", "lithium"),
        ("ピペ", "ビペ"), ("", "lithium"), ("anything", "-"),
    ],
)  # fmt: skip
def test_another_word_is_not_the_topic_s(text: str, word: str) -> None:
    assert not names(folded(text), (word,))


@pytest.mark.parametrize(
    ("query", "word"),
    [
        ('"Proton Pump Inhibitors"[Mesh]', "proton pump inhibitor"),
        ("lithi* AND kidney", "lithium"),
        ("proton pump inhib$ and renal", "proton pump inhibitor"), ("(lithium)", "lithium"),
        ("neph* AND lithium", "lithium"), ("リチウム AND 腎", "リチウム"),
        ("hepatitis A AND kidney", "hepatitis A"), ("(Hepatitis-A)", "hepatitis A"),
        ("anticoagulants oraux", "anticoagulant oral"), ("B cells", "B cell"),
    ],
)  # fmt: skip
def test_a_query_names_a_topic_by_its_word_or_the_start_of_one(query: str, word: str) -> None:
    assert query_names(query, (word,))


@pytest.mark.parametrize("query", ["li* AND kidney", "kidney AND injury", "monolith* AND renal",
                                   "neph*", "*", ""])  # fmt: skip
def test_a_query_that_could_not_find_it_does_not_name_it(query: str) -> None:
    assert not query_names(query, ("lithium",))


@pytest.mark.parametrize(("query", "word"), [
    ("(kidney or renal) adj2 (injur* or failure)", "kidney injury"),
    ("(kidney or renal) adj2 (injur* or failure)", "renal failure"),
    ("((kidney or renal) adj2 (injur* or failure)).ti,ab.", "kidney injury"),
    ("(kidney or renal).ti,ab. adj2 injur*.ti,ab.", "kidney injury"),
    ("acute kidney adj injur*", "acute kidney injury"),
    ("acut* kidn* adj2 injur$3", "acute kidney injury"),
    ("lithium AND (drug* adj3 (kidney adj2 injur*))", "kidney injury"),
    ('"kidney injury" NEXT acute', "acute kidney injury"),
    ('("head and neck" N3 cancer*) OR lithium', "head and neck cancer"),
    ("kidney PRE/1 injury", "kidney injury"), ("injury adj2 (kidney or liver)", "kidney injury"),
    ("Alzheimer's adj2 disease*", "Alzheimer disease"),
    ("Crohn\N{RIGHT SINGLE QUOTATION MARK}s adj2 disease", "Crohn's disease"),
    ("anti-inflammatory adj2 (drug* or agent*)", "anti-inflammatory drug"),
    # The number of a line of the strategy, and a field's name before the words or their group.
    ("1. exp lithium/\n2. kidney adj2 injur*.ti,ab.\n3. 1 and 2", "kidney injury"),
    ("#2 kidney NEAR/3 injur*", "kidney injury"), ("2\tkidney adj2 injur*", "kidney injury"),
    ("TI (kidney or renal) N3 injur*", "kidney injury"),
    ("TI heart N3 failure OR AB kidney N3 injur*", "kidney injury"),
    ("TS=(kidney OR renal) NEAR/3 injur*", "renal injury"),
])  # fmt: skip
def test_a_query_names_a_topic_by_words_an_operator_puts_near_each_other(
    query: str, word: str
) -> None:
    assert query_names(query, (word,))


@pytest.mark.parametrize(("query", "word"), [
    ("kidney AND injury", "kidney injury"), ("kidney OR injury", "kidney injury"),
    # Near a third word, and not near each other.
    ("(kidney or injury) adj2 lithium", "kidney injury"),
    ("kidney adj2 stone* AND liver adj2 injur*", "kidney injury"),
    ("kidney adj2 stone*\nliver adj2 injur*", "kidney injury"),
    ("(kidney adj2 stone*) or injury", "kidney injury"),
    ("kidney adj2 in*", "kidney injury"), ("kidney adj2 failure", "kidney injury"),
    ("kidney adj2", "kidney injury"), ("adj2 injury) kidney", "kidney injury"),
    # A word of each phrase, and the two are of different things.
    ("heart failure adj3 kidney disease", "heart disease"),
    ("kidney disease adj3 heart failure", "heart disease"),
    ("breast cancer NEAR/3 lung metastas*", "breast metastases"),
    ("kidney stone adj3 liver injury", "kidney injury"),
    ("kidney,stone adj2 injury", "kidney injury"),
    ("not-for-profit adj2 hospital*", "for-profit hospital"),
    ("heart TI adj2 failure", "heart failure"),
    # A word beside the group.
    ("(heart or lung) transplant adj3 failure", "heart failure"),
    ("(heart or lung or liver) transplant* adj3 failure", "lung failure"),
    ("((heart or lung) transplant or graft) adj3 failure", "heart failure"),
    # Another operator beside it, or in the group.
    ("heart adj failure adj3 kidney adj disease", "heart disease"),
    ("((heart or lung or liver) adj2 transplant*) adj3 failure", "lung failure"),
    # What NOT takes out, and what AND adds.
    ("kidney adj2 (disease not injury)", "kidney injury"),
    ("kidney adj2 (disease not (stone or injury or cancer))", "kidney injury"),
    ("(kidney and heart) adj2 injury", "kidney injury"),
])  # fmt: skip
def test_words_asked_for_apart_name_no_topic(query: str, word: str) -> None:
    assert not query_names(query, (word,))


@pytest.mark.parametrize(("query", "word"), [
    ("acute kidney adj2 injur*", "kidney injury"), ("injur* adj3 acute kidney", "kidney injury"),
    ("(acute or chronic) kidney adj2 injur*", "kidney injury"),
    ("((acute or chronic) adj2 kidney) adj3 injur*", "kidney injury"),
    ("acute NEAR/2 kidney NEAR/2 injur*", "acute kidney injury"),
    ("(kidney or (renal or nephr*)) adj2 injur*", "kidney injury"),
    ("(kidney adj2 injur*).ti, ab. adj3 lithium", "lithium kidney injury"),
    ("kidney adj2 injur*.ti,ab. (1,234)", "kidney injury"),
    ("colo?r adj2 vision", "color vision"),
])  # fmt: skip
def test_a_topic_asked_for_in_any_but_the_plain_form_is_not_seen(query: str, word: str) -> None:
    """Each of these does look for the topic, and it is not read: the forms that do not are told
    from these by one word. The topic then names the search by its id."""
    assert not query_names(query, (word,))


def test_an_operator_that_keeps_the_order_names_a_topic_in_either() -> None:
    for near in ("NEXT", "PRE/2"):
        assert query_names(f"injury {near} kidney", ("kidney injury",))


def test_a_first_word_cut_short_names_the_whole_topic() -> None:
    assert query_names("kidney* AND stone*", ("kidney injury",))
    assert not query_names("kidney AND stone*", ("kidney injury",))


def test_what_says_nothing() -> None:
    for text in ("", "  ", "None.", "n/a", "N.A.", "nothing", None, 3):
        assert says_nothing(text), text
    for text in ("None of the opioids", "nicotine", "no-code drugs", "リチウム"):
        assert not says_nothing(text), text


# ------------------------------------------------------------------ the limits, as written down


def test_a_word_in_another_sense_covers_a_topic(root: Path) -> None:
    """Known gaps: the word is looked for, not its sense. A longer word that opens like it, a
    sentence that says the topic was not looked at, and the same word for another thing all
    count."""
    changed(root, lithium_covered("Other medicines"))
    for sentence in ("The tablets dispensed lithiumlike salts.", "We did not look at lithium.",
                     "The scales ran on a lithium battery."):  # fmt: skip
        write(root, "manuscript/main.md", PAPER.replace("# Other medicines\n",
                                                        f"# Other medicines\n\n{sentence}\n"))
        assert said(root) == [], sentence


@pytest.mark.parametrize(("word", "printed"), [
    ("farmaco", "I farmaci erano tre."), ("Protonenpumpenhemmern", "Der Protonenpumpenhemmer."),
    ("리튬", "리튬은 오래된 약이다."),
])  # fmt: skip
def test_a_form_of_a_word_no_rule_gives_is_the_author_s_to_list(word: str, printed: str) -> None:
    """Known gaps: a language that changes a word otherwise than its plurals here. The form the
    paper prints, once listed, is found."""
    assert not names(folded(printed), (word,))
    assert names(folded(printed), (word, printed.split()[0 if word == "리튬" else 1].strip(".")))


@pytest.mark.parametrize("title", ["Einleitung", "Introducción", "はじめに"])
def test_an_introduction_called_so_in_another_language_covers(root: Path, title: str) -> None:
    """Known gaps: the opening sections are told by the titles English gives them."""
    write(root, "manuscript/main.md",
          f"# {title}\n\nLithium.\n\n# Methods\n\nNone.\n\n# Findings\n\nOmeprazole.\n")
    changed(root, lambda topics: (topics[0]["covered"].update(where="Findings"),
                                  lithium_covered(title)(topics)))  # fmt: skip
    assert said(root, "submission") == []


def test_an_opening_longer_than_the_sections_after_it_is_read_as_the_body(root: Path) -> None:
    """Known gaps: a long opening with no heading, and two short sections of no known name."""
    write(root, "manuscript/main.md",
          f"{'Lithium is an old medicine. ' * 20}\n\n# Stomach medicines\n\nOmeprazole.\n\n"
          "# Heart medicines\n\nNone.\n")  # fmt: skip
    changed(root, lambda topics: (topics[0]["covered"].update(where="Stomach medicines"),
                                  lithium_covered("main text")(topics)))  # fmt: skip
    assert said(root, "submission") == []


def test_a_finding_that_only_says_a_topic_is_missing_is_not_held(root: Path) -> None:
    """Known gaps: the reader marks what is missing, and an unmarked finding is not read for
    it."""
    file_reading(root, {"finding": "The paper never mentions contrast media."})
    assert said(root, "submission") == []


def test_a_topic_taken_in_from_a_finding_need_not_be_the_one_it_names(root: Path) -> None:
    """Known gaps: the finding is answered by any topic that says it came from it."""
    file_reading(root, {"missing": "Contrast media"})
    changed(root, lambda topics: topics[0]["from"].append(
        {"review": "round-3/newcomer", "finding": "n1"}))  # fmt: skip
    assert said(root, "submission") == []
