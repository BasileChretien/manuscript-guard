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
    ],
)  # fmt: skip
def test_a_query_names_a_topic_by_its_word_or_the_start_of_one(query: str, word: str) -> None:
    assert query_names(query, (word,))


@pytest.mark.parametrize("query", ["li* AND kidney", "kidney AND injury", "monolith* AND renal",
                                   "neph*", "*", ""])  # fmt: skip
def test_a_query_that_could_not_find_it_does_not_name_it(query: str) -> None:
    assert not query_names(query, ("lithium",))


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
