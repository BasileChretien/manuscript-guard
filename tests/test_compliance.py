"""Journal limits and reporting checklists.

The example carries an openly invented journal and checklist, the same way it carries
invented literature sources: no real journal's guidelines and no real guideline's item text
ship with this toolkit, because both change and both would be wrong silently.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import yaml

from manuscript_guard.contracts import load_namespace, load_project
from manuscript_guard.gates import check_journal, check_reporting, scaffold_completion
from manuscript_guard.gates.journal import printed_values
from manuscript_guard.text.sections import count_words, headings, measure, split_sections

JOURNAL = Path("profiles") / "journals" / "demo-journal.yaml"


def test_the_shipped_template_is_a_valid_profile() -> None:
    """The template is the first thing an author edits, so it must not start out broken.

    It also has to keep validating as the schema changes, which is the whole reason this is
    a test rather than a promise in the documentation.
    """
    from manuscript_guard.contracts._schema import read_structured, validate
    from manuscript_guard.paths import SHIPPED_JOURNALS

    path = SHIPPED_JOURNALS / "TEMPLATE.yaml"
    report = validate(read_structured(path), "journal", path)
    assert report.ok, report.render()


def test_the_template_says_where_the_style_is_read() -> None:
    """The journal's `csl` reaches a live Zotero build only; an offline build formats with
    `--csl`. The template and the schema both said offline builds used it."""
    from manuscript_guard.paths import PACKAGE, SHIPPED_JOURNALS

    schema = (PACKAGE / "contracts" / "schemas" / "journal.schema.json").read_text("utf-8")
    template = (SHIPPED_JOURNALS / "TEMPLATE.yaml").read_text("utf-8")
    for text in (schema, template):
        assert "for offline builds" not in text
        assert "used for offline builds" not in text
        assert "--csl" in text


def test_the_template_is_not_offered_as_a_journal(project: Path) -> None:
    """It names no journal. Listing it as one invites `target_journal: TEMPLATE`."""
    from manuscript_guard.contracts import load_project
    from manuscript_guard.gates.journal import available_profiles

    loaded, _ = load_project(project)
    assert "TEMPLATE" not in available_profiles(loaded)
CHECKLIST = Path("reporting") / "DEMO-OBS.yaml"


def journal_report(root: Path):
    project, _ = load_project(root)
    return check_journal(project)


def reporting_report(root: Path):
    project, _ = load_project(root)
    return check_reporting(project)


def codes(report) -> set[str]:
    return {f.code for f in report.failures}


def edit_yaml(path: Path, mutate) -> None:
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    mutate(document)
    path.write_text(yaml.safe_dump(document, sort_keys=False, allow_unicode=True), encoding="utf-8")


# ---------------------------------------------------------------- counting


def test_words_exclude_what_journals_exclude() -> None:
    text = (
        "Prose here [@smith2020] and more prose.\n\n"
        "| a | b |\n| - | - |\n| 1 | 2 |\n\n"
        ": A caption.\n\n"
        "![](figures/x.png)\n\n"
        "`code_token` and **bold** words.\n"
    )
    # "Prose here and more prose" = 5, "code_token and bold words" = 4 (code is masked).
    assert count_words(text) == 8


def test_a_bound_pointer_or_value_counts_the_words_it_prints() -> None:
    """A bound pointer counts the two words it prints, "Table 2", its number alone one, and
    a bound value the words of its printed form where the count is given them, one where it
    is not (F12 of the Known-gaps triage; Basile, 2026-12-10). The count masked every
    binding, and a paper binding its pointers near the limit was counted short."""
    assert count_words("See Table 2 here.") == 4
    assert count_words("See {{ref.table.a}} here.") == 4
    assert count_words("See Tables {{num.table.a}} and {{num.table.b}} here.") == 6
    assert count_words("It was 3.2 here.") == 4
    assert count_words("It was {{results.ror.point}} here.") == 4
    assert count_words("It was {{lit.smith.rate}} here.") == 4
    printed = {"results.model.kind": "logistic regression", "results.ror.ci": "1.4 (1.1 to 1.8)",
               "results.none": ""}  # fmt: skip
    assert count_words("A {{results.model.kind}} was fitted.", printed) == 5
    assert count_words("It was {{results.ror.ci}} here.", printed) == 7
    assert count_words("It was {{results.none}} here.", printed) == 3
    assert count_words("It was {{results.unknown}} here.", printed) == 4, "one word, unknown"
    # What prints no word of the text counts none: an anchor, a block, a binding in code.
    assert count_words("It was so. {{method.fit}}") == 3
    assert count_words("Seen.\n\n{{table.main}}\n\n{{figure.forest}}\n") == 1
    assert count_words("Type `{{results.ror.point}}` here.") == 2
    # Measured as G4 measures the main text: the heading's word, "See", the two and "here".
    assert measure("# Results\n\nSee {{ref.table.a}} here.\n").main_text_words == 5
    bound = "# Results\n\nA {{results.model.kind}} here.\n"
    assert measure(bound, printed=printed).main_text_words == 5


def test_a_pointer_counts_two_words_whatever_its_form_prints() -> None:
    """A known gap (DESIGN.md, Known gaps, "A ref counts two words"): a pointer is counted
    as "Table 2" whatever form the journal's profile gives it, so "Supplementary Table 1"
    counts two words where it prints three; and a value counts one word where the count is
    not given its printed form, as in a figure's legend."""
    assert count_words("See {{ref.table.supp}} here.") == 4
    assert count_words("A {{results.model.kind}} was fitted.") == 4


def test_sections_are_split_on_top_level_headings() -> None:
    text = "# Abstract\n\nA.\n\n# Methods\n\nB.\n\n## Detail\n\nC.\n\n# References\n\nD.\n"
    sections = split_sections(text)
    assert [s.title for s in sections] == ["Abstract", "Methods", "Detail", "References"]
    assert sections[0].is_abstract
    assert sections[-1].is_references


def test_a_subsection_stays_inside_its_parent() -> None:
    """The docstring always said so; `body` stopped at the next heading of any level, so
    every caller asking for "the Methods" got the Methods up to its first subsection."""
    text = "# Methods\n\nB.\n\n## Detail\n\nC.\n\n### Deeper\n\nD.\n\n# Results\n\nE.\n"
    methods, detail, deeper, results = split_sections(text)
    assert "C." not in methods.body, "body is the section's own text, so bodies can be summed"
    assert all(part in methods.enclosed for part in ("B.", "## Detail", "C.", "D."))
    assert "E." not in methods.enclosed
    assert "D." in detail.enclosed and "B." not in detail.enclosed
    assert deeper.enclosed.strip() == "D."
    assert results.enclosed.strip() == "E."


def test_a_subsection_of_the_abstract_is_counted_as_abstract() -> None:
    """A structured abstract written with `## Background` headings was counted as main
    text, so its words escaped the abstract's limit."""
    flat = "# Abstract\n\nOne two three four.\n\n# Introduction\n\nFive six.\n"
    nested = (
        "# Abstract\n\n## Background\n\nOne two.\n\n## Methods\n\nThree four.\n\n"
        "# Introduction\n\nFive six.\n\n# References\n\n## Primary\n\nSmith 2019.\n"
    )
    assert measure(flat).abstract_words == 4
    counts = measure(nested)
    assert counts.abstract_words == 4 + 2, "four words, plus the two subsection headings"
    assert counts.main_text_words == measure(flat).main_text_words


def test_a_body_under_an_abstract_heading_of_a_higher_level_is_the_abstract_s(
    project: Path,
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A body under an abstract heading of a higher
    level is the abstract's"): with `# Abstract` and the paper's sections at `##`, G4 finds
    none of the required sections and the whole body is counted as abstract."""
    import re

    main = project / "manuscript" / "main.md"
    text = main.read_text(encoding="utf-8")
    flat = measure(text)
    main.write_text(re.sub(r"^# (?!Abstract\n)", "## ", text, flags=re.MULTILINE),
                    encoding="utf-8")  # fmt: skip
    missing = sorted(f.message for f in journal_report(project).failures
                     if f.code == "missing-required-section")  # fmt: skip
    assert missing == [
        "the journal requires a 'Discussion' section",
        "the journal requires a 'Methods' section",
        "the journal requires a 'Results' section",
        "the journal requires an 'Introduction' section",
    ]
    counts = measure(main.read_text(encoding="utf-8"))
    assert counts.main_text_words == 0
    assert counts.abstract_words == counts.total_words > flat.abstract_words


@pytest.mark.parametrize("gap", ["", "\n"])
@pytest.mark.parametrize(
    "front",
    [
        '---\ntitle: "Hepatic injury with example-drug"\n---\n',
        "---\ntitle: A study\nabstract: |\n  Background words.\n  Results words.\n"
        "keywords: [one, two]\nlang: en-GB\n...\n",
        "---  \r\ntitle: A study\r\n---  \r\n",
    ],
)
def test_front_matter_is_not_counted(front: str, gap: str) -> None:
    """`split_sections` trims the text before the first heading, so the block reached
    `count_words` without the newline after its closing `---` that the front-matter pattern
    needs. It went unrecognised, and every word of it, keys included, counted as main text.

    The rendered keys do not count either. The build strips the whole block and prints the
    title from paper.yaml, and it prints no front-matter abstract at all."""
    body = "# Abstract\n\nOne two three.\n\n# Introduction\n\nFour five.\n"
    assert measure(front + gap + body) == measure(body)


def test_the_example_counts_what_the_build_prints(project: Path) -> None:
    """The example's title line, 16 words with its key, made its main text 573 words, not 557."""
    from manuscript_guard.build.assemble import strip_front_matter

    text = (project / "manuscript" / "main.md").read_text(encoding="utf-8")
    printed, title = strip_front_matter(text)
    assert title, "the example is meant to carry front matter"
    assert measure(text) == measure(printed)


def test_front_matter_does_not_push_a_paper_over_its_limit(project: Path) -> None:
    """A paper at exactly the journal's limit was reported over it by its title's length."""
    from manuscript_guard.build.assemble import strip_front_matter

    text = (project / "manuscript" / "main.md").read_text(encoding="utf-8")
    # Each value counted as the words it prints, as G4 counts it (F12).
    values = printed_values(load_namespace(load_project(project)[0])[0])
    printed = measure(strip_front_matter(text)[0], printed=values).main_text_words
    edit_yaml(project / JOURNAL, lambda d: d["limits"].update(main_text_words=printed))
    report = journal_report(project)
    assert report.counts["main_text_words"] == printed
    assert "over-journal-limit" not in codes(report)


def test_the_abstract_and_references_are_counted_apart(project: Path) -> None:
    text = (project / "manuscript" / "main.md").read_text(encoding="utf-8")
    counts = measure(text)
    assert counts.abstract_words > 0
    assert counts.main_text_words > counts.abstract_words
    # The 2 x 2 and baseline characteristics. The code list is in the supplement, and this
    # reads main.md — which is what a journal's display-item limit is about.
    assert counts.tables == 2
    assert counts.figures == 1


def test_headings_are_found_for_the_checklist_to_point_at(project: Path) -> None:
    found = headings((project / "manuscript" / "main.md").read_text(encoding="utf-8"))
    assert {"Abstract", "Methods", "Results", "Discussion", "Funding"} <= set(found)


# ---------------------------------------------------------------- the journal gate


def test_the_example_satisfies_its_journal(project: Path) -> None:
    report = journal_report(project)
    assert report.ok, report.render(project)
    assert report.counts["main_text_words"] > 0


def test_no_journal_chosen_is_information_not_failure(project: Path) -> None:
    path = project / "paper.yaml"
    edit_yaml(path, lambda d: d.pop("target_journal"))
    report = journal_report(project)
    assert report.ok
    assert any(f.code == "no-journal-chosen" for f in report.findings)


def test_an_unknown_journal_is_a_failure(project: Path) -> None:
    edit_yaml(project / "paper.yaml", lambda d: d.update(target_journal="not-a-journal"))
    assert "journal-profile-missing" in codes(journal_report(project))


def test_exceeding_a_word_limit_is_caught(project: Path) -> None:
    edit_yaml(project / JOURNAL, lambda d: d["limits"].update(main_text_words=50))
    report = journal_report(project)
    assert "over-journal-limit" in codes(report)
    assert any("limit 50" in f.message for f in report.failures)


def test_approaching_a_limit_warns(project: Path) -> None:
    text = (project / "manuscript" / "main.md").read_text(encoding="utf-8")
    values = printed_values(load_namespace(load_project(project)[0])[0])
    actual = measure(text, printed=values).main_text_words

    def near(document: dict) -> None:
        document["limits"].update(main_text_words=actual + 1)
        # A limit the page does not state fails its quote; unquoted, it is a warning.
        document["quotes"].pop("limits.main_text_words")

    edit_yaml(project / JOURNAL, near)
    report = journal_report(project)
    assert report.ok
    assert any(f.code == "near-journal-limit" for f in report.warnings)


def test_too_many_display_items_is_caught(project: Path) -> None:
    edit_yaml(project / JOURNAL, lambda d: d["limits"].update(figures=0))
    assert "over-journal-limit" in codes(journal_report(project))


def test_a_missing_required_statement_is_caught(project: Path) -> None:
    path = project / "manuscript" / "main.md"
    path.write_text(
        path.read_text(encoding="utf-8").replace("# Funding", "# Acknowledgements"),
        encoding="utf-8",
    )
    report = journal_report(project)
    assert "missing-required-statement" in codes(report)
    assert any("funding" in f.message for f in report.failures)


#: A fence line a comment strays into, and a tilde fence and a fence indented a space, each
#: directly under prose; with the bare fence line of a later listing that it pairs with.
_STRAY_FENCES = {
    "a fence line inside a comment": ("\n\n<!-- to do\n```\n-->", "\n\n```"),
    "a tilde fence under prose": ("\n~~~", "\n\n~~~"),
    "an indented fence under prose": ("\n ```", "\n\n```"),
}


def _missing_statements(report) -> list[str]:
    return sorted(
        f.message for f in report.failures if f.code == "missing-required-statement"
    )


@pytest.mark.parametrize("construct", sorted(_STRAY_FENCES))
def test_a_stray_fence_hides_what_follows_from_the_statement_and_abstract_searches(
    project: Path, construct: str
) -> None:
    """A known gap (DESIGN.md, Known gaps, "G4's blanking of comments and fences is close
    to pandoc's reading, not the same"): a fence line inside a comment, or a tilde or
    indented fence directly under prose, is paired with the next fence line and what stands
    between is blanked, so the statements there and the abstract's heading there are
    reported missing, though pandoc prints them."""
    path = project / "manuscript" / "main.md"
    text = path.read_text(encoding="utf-8")
    stray, closer = _STRAY_FENCES[construct]
    statements = text.replace("required.\n\n# Funding", f"required.{stray}\n\n# Funding")
    path.write_text(statements.rstrip("\n") + closer + "\n", encoding="utf-8")
    assert _missing_statements(journal_report(project)) == [
        "the journal requires a competing-interests statement",
        "the journal requires a funding statement",
    ]
    # The other side of the same rule: with no stray fence line, the later one hides nothing.
    path.write_text(text.rstrip("\n") + closer + "\n", encoding="utf-8")
    assert _missing_statements(journal_report(project)) == []

    def headed(document):
        document["structure"]["abstract_headings"] = [
            "Background", "Methods", "Results", "Conclusions"
        ]

    edit_yaml(project / JOURNAL, headed)
    abstract = text.replace("ci_high}}).\n**Conclusions.**",
                            f"ci_high}}}}).{stray}\n**Conclusions.**")  # fmt: skip
    path.write_text(abstract.replace("establish risk.\n", f"establish risk.{closer}\n", 1),
                    encoding="utf-8")  # fmt: skip
    found = [f.message for f in journal_report(project).failures
             if f.code == "abstract-headings-missing"]  # fmt: skip
    assert found == ["structured abstract is missing: Conclusions"]


def test_a_raw_openxml_block_is_blanked_and_an_indented_code_block_is_not(
    project: Path,
) -> None:
    """A known gap (DESIGN.md, Known gaps, "G4's blanking of comments and fences is close
    to pandoc's reading, not the same"): a statement in a ```` ```{=openxml} ```` block,
    whose text pandoc passes into the document, is reported missing; a line of an indented
    code block meets a pattern written for a phrase, and not one anchored on a heading."""
    path = project / "manuscript" / "main.md"
    text = path.read_text(encoding="utf-8")

    def phrased(document):
        document["required_statements"].append(
            {"id": "no-funding", "pattern": "received no funding"}
        )

    edit_yaml(project / JOURNAL, phrased)
    no_funding = "the journal requires a no-funding statement"
    assert _missing_statements(journal_report(project)) == []
    raw = "```{=openxml}\n<w:p><w:r><w:t>This work received no funding.</w:t></w:r></w:p>\n```"
    path.write_text(text.replace("This work received no funding.", raw), encoding="utf-8")
    assert _missing_statements(journal_report(project)) == [no_funding]
    # An indented code block: the phrase's pattern is met by a line of code, the heading's
    # is not, with the real heading gone.
    code = "Nothing to add.\n\n    # Funding\n    x <- 'received no funding'"
    path.write_text(text.replace("# Funding\n\nThis work received no funding.", code),
                    encoding="utf-8")  # fmt: skip
    assert _missing_statements(journal_report(project)) == [
        "the journal requires a funding statement"
    ]


def test_a_missing_required_section_is_caught(project: Path) -> None:
    path = project / "manuscript" / "main.md"
    path.write_text(
        path.read_text(encoding="utf-8").replace("# Methods", "# How we did it"), encoding="utf-8"
    )
    assert "missing-required-section" in codes(journal_report(project))


@pytest.mark.parametrize("gap", ["", "\n"], ids=["under the table", "apart"])
def test_a_heading_under_a_dash_table_is_missed_by_the_counts(project: Path, gap: str) -> None:
    """A known gap (DESIGN.md, Known gaps, "A table written with lines of dashes is read as
    a paragraph"): `# Discussion` directly under a table with no header, which pandoc
    prints as a heading, is not among the sections the word counts go by, and the required
    section is reported missing. After a blank line it is found."""
    path = project / "manuscript" / "main.md"
    text = path.read_text(encoding="utf-8")
    assert text.count("\n# Discussion\n") == 1
    table = f"------  -----\nCases   120\n------  -----\n{gap}"
    path.write_text(text.replace("\n# Discussion\n", f"\n{table}# Discussion\n"), "utf-8")
    sections = measure(path.read_text(encoding="utf-8")).sections
    assert ("Discussion" in sections) is bool(gap)
    missing = [f for f in journal_report(project).failures if f.code == "missing-required-section"]
    assert [("Discussion" in f.message) for f in missing] == ([] if gap else [True])


def test_a_structured_abstract_missing_a_heading_is_caught(project: Path) -> None:
    def mutate(document):
        document["structure"]["abstract_headings"] = ["Background", "Methods", "Objective"]

    edit_yaml(project / JOURNAL, mutate)
    report = journal_report(project)
    assert "abstract-headings-missing" in codes(report)
    assert any("Objective" in f.message for f in report.failures)


def test_a_list_typed_where_paper_yaml_takes_a_word_is_said_as_typed(project: Path) -> None:
    """The schema refuses it and the gates still run: "paper.yaml says en-GB" of a paper that
    the journal wants in en-GB would be no reason (round 1 of #1213)."""
    from manuscript_guard.contracts.values import Value
    from manuscript_guard.gates.data_dates import dates_in_english

    edit_yaml(project / "paper.yaml", lambda d: d.update(english_variant=["en-GB"]))
    [variant] = [f for f in journal_report(project).findings
                 if f.code == "english-variant-mismatch"]  # fmt: skip
    assert variant.message == "the journal wants en-GB, paper.yaml says ['en-GB']"
    date = Value(key="dataset.reports.extracted", value="2024-03-01", display="March 1, 2024",
                 origin="results", role="dataset")  # fmt: skip
    [dated] = dates_in_english({"d": date}, ["en-US"]).findings
    assert "paper.yaml declares ['en-US'], which prints '1 March 2024'" in dated.message
    edit_yaml(project / "paper.yaml", lambda d: d.update(target_journal=["demo-journal"]))
    [missing] = journal_report(project).findings
    assert "writes profiles/journals/['demo-journal'].yaml; available: " in missing.hint


def test_an_english_variant_clash_is_caught(project: Path) -> None:
    edit_yaml(project / JOURNAL, lambda d: d.update(english_variant="en-US"))
    assert "english-variant-mismatch" in codes(journal_report(project))


def _english_said(root: Path, journal: str | None, paper: str | None):
    """What G4 says of the English, by code, severity, message and hint, with the journal's
    profile and paper.yaml naming these (None: the line left out)."""

    def put(value):
        def mutate(document):
            document.pop("english_variant", None)
            if value is not None:
                document["english_variant"] = value

        return mutate

    edit_yaml(root / JOURNAL, put(journal))
    edit_yaml(root / "paper.yaml", put(paper))
    return [
        (f.code, f.severity, f.message, f.hint)
        for f in journal_report(root).findings
        if f.code.startswith("english-variant")
    ]


@pytest.mark.parametrize(
    ("journal", "english"), [("en-US", "American English"), ("en-GB", "British English")]
)
def test_a_paper_that_declares_no_english_is_told_the_journal_s(
    project: Path, journal: str, english: str
) -> None:
    """Basile, 2026-10-23: a journal that names an English and a paper.yaml that declares
    none is a note of G4, never a failure. Nothing declared is nothing to compare, and G14
    holds such a paper to the English its spellings show, which may not be the
    journal's."""
    assert _english_said(project, journal, None) == [
        (
            "english-variant-undeclared",
            "info",
            f"the journal asks for {english} ({journal}), and paper.yaml declares no English",
            f"declare english_variant: {journal} in paper.yaml to be held to it; until then "
            "G14 holds the paper to the English its spellings show",
        )
    ]


@pytest.mark.parametrize(
    ("journal", "paper"),
    [
        ("en-GB", "en-GB"),
        ("en-US", "en-US"),
        (None, None),
        (None, "en-GB"),
        ("either", None),
        ("either", "en-US"),
    ],
)
def test_a_journal_and_a_paper_that_agree_or_ask_nothing_hear_nothing(
    project: Path, journal: str | None, paper: str | None
) -> None:
    assert _english_said(project, journal, paper) == []


@pytest.mark.parametrize(("journal", "paper"), [("en-US", "en-GB"), ("en-GB", "en-US")])
def test_a_paper_that_declares_the_other_english_is_the_mismatch_as_before(
    project: Path, journal: str, paper: str
) -> None:
    assert _english_said(project, journal, paper) == [
        (
            "english-variant-mismatch",
            "fail",
            f"the journal wants {journal}, paper.yaml says {paper}",
            f"set english_variant: {journal} in paper.yaml and re-read the prose",
        )
    ]


def test_the_note_of_an_undeclared_english_fails_no_stage(project: Path) -> None:
    from manuscript_guard.policy import STAGES, apply_stage

    _english_said(project, "en-US", None)
    report = journal_report(project)
    for stage in STAGES:
        staged, _ = apply_stage(report, stage)
        said = [(f.code, f.severity) for f in staged.findings if f.code.startswith("english")]
        assert said == [("english-variant-undeclared", "info")], stage


@pytest.mark.parametrize("declared", [None, "en-GB"])
def test_an_american_paper_that_declares_no_english_passes_a_british_journal(
    project: Path, declared: str | None
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A paper that declares no English is held to a
    count, and is built in no region."): nothing compares the journal's English with the
    English the paper's words are in, so a paper in American spelling that declares none,
    under a journal that asks for British English, passes G4 and G14 with G4's note alone.
    The other side: declared British, G14 reports its American words."""
    from manuscript_guard.gates import check_language

    main = project / "manuscript" / "main.md"
    text = main.read_text(encoding="utf-8")
    assert text.count("analysed") == 1, "the fixture's one British word moved"
    main.write_text(text.replace("analysed", "analyzed") + "\n# Appendix\n\nThe color of "
                    "the tumor and the behavior of the center were noted.\n",
                    encoding="utf-8")  # fmt: skip
    said = _english_said(project, "en-GB", declared)
    spelling = [f.code for f in check_language(load_project(project)[0]).findings
                if f.code.startswith("spelling-")]  # fmt: skip
    if declared is None:
        assert [(code, severity) for code, severity, _m, _h in said] == [
            ("english-variant-undeclared", "info")]  # fmt: skip
        assert spelling == []
    else:
        assert said == []
        assert spelling == ["spelling-not-as-declared"]


def test_an_old_profile_warns(project: Path) -> None:
    edit_yaml(project / JOURNAL, lambda d: d.update(retrieved_on="2020-01-01"))
    report = journal_report(project)
    assert any(f.code == "journal-profile-stale" for f in report.warnings)


# ------------------------------------------------- the rules of a profile, on its page

PAGE = Path("profiles") / "journals" / "sources" / "demo-journal.txt"
QUOTED = {
    "journal-quote-not-on-page",
    "journal-limit-not-in-quote",
    "journal-format-not-in-quote",
    "journal-rule-unquoted",
    "journal-quote-names-no-rule",
    "journal-page-not-stored",
    "journal-page-changed",
}


def _quoted(report) -> list[tuple[str, str]]:
    return sorted((f.code, f.severity) for f in report.findings if f.code in QUOTED)


def test_every_rule_of_the_example_s_profile_is_on_its_page(project: Path) -> None:
    assert _quoted(journal_report(project)) == []


@pytest.mark.parametrize(
    ("change", "said"),
    [
        # A rule read wrong: the page says four.
        (lambda d: d["limits"].update(figures=5), "journal-limit-not-in-quote"),
        # A rule never on the page, quoted all the same.
        (lambda d: d["quotes"].update({"limits.tables": "no more than six tables"}),
         "journal-quote-not-on-page"),
        (lambda d: d["manual"].append({"rule": "title page", "quote": "Order the title page."}),
         "journal-quote-not-on-page"),
    ],
)  # fmt: skip
def test_a_rule_not_on_the_page_fails(project: Path, change, said: str) -> None:
    edit_yaml(project / JOURNAL, change)
    report = journal_report(project)
    assert said in codes(report)
    assert all(f.path == project / JOURNAL for f in report.failures if f.code in QUOTED)


def test_a_rule_without_a_quote_is_named_and_only_warned_of(project: Path) -> None:
    def unquote(document: dict) -> None:
        document["quotes"].pop("limits.references")
        document["quotes"].pop("required_statements.funding")

    edit_yaml(project / JOURNAL, unquote)
    report = journal_report(project)
    assert report.ok
    said = [f for f in report.warnings if f.code == "journal-rule-unquoted"]
    assert len(said) == 1
    assert "limits.references, required_statements.funding" in said[0].message


def test_a_quote_for_a_rule_the_profile_does_not_state_is_warned_of(project: Path) -> None:
    edit_yaml(project / JOURNAL, lambda d: d["quotes"].update({"limits.keywords": "Cite"}))
    assert _quoted(journal_report(project)) == [("journal-quote-names-no-rule", "warn")]


def test_a_page_not_stored_or_changed_since_is_warned_of(project: Path) -> None:
    from manuscript_guard.gates.journal_quotes import page_digest

    page = project / PAGE
    text = page.read_text(encoding="utf-8")
    page.write_text(text.replace("Cite no more than 50", "Cite no more than 60"), encoding="utf-8")
    report = journal_report(project)
    said = [("journal-page-changed", "warn"), ("journal-quote-not-on-page", "fail")]
    assert _quoted(report) == said
    changed = next(f for f in report.findings if f.code == "journal-page-changed")
    assert page_digest(page.read_text(encoding="utf-8")) in changed.hint
    page.unlink()
    assert _quoted(journal_report(project)) == [("journal-page-not-stored", "warn")]


@pytest.mark.parametrize(
    ("page_was", "quote"),
    [
        ("exceed 300 words", "300 words."),
        # "no more than four" alone is on the page all the same: "no more than four tables".
        ("Include no more than four figures", "Include no more than four"),
    ],
)
def test_a_quote_inside_longer_words_on_the_page_is_not_on_it(
    project: Path, page_was: str, quote: str
) -> None:
    """Round 1 of #297: "300 words." is in "1300 words." as characters, and a limit with a
    digit dropped passed both checks."""
    page = project / PAGE
    text = page.read_text(encoding="utf-8")
    longer = page_was.replace("300", "1300").replace("four figures", "fourteen figures")
    page.write_text(text.replace(page_was, longer), encoding="utf-8")
    key = "limits.abstract_words" if "300" in quote else "limits.figures"
    edit_yaml(project / JOURNAL, lambda d: d["quotes"].update({key: quote}))
    assert "journal-quote-not-on-page" in codes(journal_report(project))


def test_a_page_outside_the_project_is_named_whole(project: Path, tmp_path: Path) -> None:
    """Round 1 of #297: a `page_file` outside the project could not be said from its root,
    and G4 raised where it was not there or had changed."""
    outside = tmp_path / "elsewhere" / "page.txt"
    edit_yaml(project / JOURNAL, lambda d: d.update(page_file=outside.as_posix()))
    said = journal_report(project)
    assert [f.message for f in said.findings if f.code == "journal-page-not-stored"] == [
        f"the journal's page is not stored at {outside.as_posix()}, so no quote of the "
        "profile can be held to it"
    ]
    outside.parent.mkdir()
    outside.write_text("Something else.", encoding="utf-8")
    assert "journal-page-changed" in {f.code for f in journal_report(project).findings}


def test_a_quote_filed_under_a_key_that_is_not_text_is_refused_by_the_schema(
    project: Path,
) -> None:
    """Round 1 of #297: YAML reads `2026:` as a number, and G4 raised on it."""
    edit_yaml(project / JOURNAL, lambda d: d["quotes"].update({2026: "Cite"}))
    report = journal_report(project)
    assert not report.ok and not {f.code for f in report.findings} & QUOTED


def test_the_page_may_be_stored_where_the_profile_says(project: Path) -> None:
    moved = project / "guidelines" / "demo.txt"
    moved.parent.mkdir()
    (project / PAGE).replace(moved)
    edit_yaml(project / JOURNAL, lambda d: d.update(page_file="guidelines/demo.txt"))
    assert _quoted(journal_report(project)) == []


def _manual(root: Path) -> list:
    return [f for f in journal_report(root).findings if f.code == "journal-manual-unsigned"]


def test_the_rules_no_gate_checks_are_signed_off_by_the_corresponding_author(
    project: Path,
) -> None:
    """Item 50: a rule under `manual:` was kept, and nobody was asked to hold the paper to
    it. The pack carries it as a checklist, and the corresponding author signs it off,
    bound to the rules and their quotes."""
    from manuscript_guard.cli import main
    from manuscript_guard.gates.journal_quotes import journal_checklist

    [said] = _manual(project)
    assert (said.severity, said.message) == (
        "warn", "1 rule(s) of the demo-journal profile are checked by no gate: cover letter"
    )  # fmt: skip
    key = "G4/journal-manual/demo-journal"
    assert f'manuscript-guard sign --as "Ada Example" --finding {key}' in said.hint
    checklist = journal_checklist(load_project(project)[0])
    assert ("| [ ] | cover letter | Send a cover letter of no more than one page with every "
            "submission. |") in checklist  # fmt: skip
    assert "\nNot signed off yet by the corresponding author.\n" in checklist
    # Round 1 of #318: with two rules, "; " stood between them, and the line of who signed
    # was cut from there.
    second = {"rule": "title page; its order", "quote": "Give a running title."}
    edit_yaml(project / JOURNAL, lambda d: d["manual"].append(second))
    assert main(["sign", str(project), "--as", "Blaise Sample", "--finding", key]) == 2
    assert main(["sign", str(project), "--as", "Example", "--finding", key]) == 0
    [signed] = _manual(project)
    assert signed.severity == "info"
    assert "signed off by Ada Example, the corresponding author, on " in signed.message
    assert "\nSigned off by Ada Example, the corresponding author, on " in journal_checklist(
        load_project(project)[0]
    )
    # A rule changed wants it signed again.
    edit_yaml(project / JOURNAL, lambda d: d["manual"][1].update(rule="running title"))
    [again] = _manual(project)
    assert again.severity == "warn" and "changed since" in again.hint


def test_a_journal_checklist_whose_sign_off_cannot_be_read_says_it_is_not_signed(
    project: Path,
) -> None:
    """Round 1 of #318: `settle` says more than one thing of a sign-off it cannot read, and
    the checklist, which took one, raised while the pack was being assembled."""
    from manuscript_guard.gates.journal_quotes import journal_checklist
    from manuscript_guard.sign_offs import path_of

    record = path_of(load_project(project)[0], "G4/journal-manual/demo-journal")
    record.parent.mkdir(parents=True)
    record.write_text("finding: [\n", encoding="utf-8")
    checklist = journal_checklist(load_project(project)[0])
    assert checklist.endswith("\nNot signed off yet by the corresponding author.\n")


def test_the_pack_s_checklist_says_alike_a_sign_off_void_and_one_never_made(
    project: Path,
) -> None:
    """A known gap (DESIGN.md, Known gaps, "Sign-offs and approvals"): the unsigned checklist
    in the pack does not say whether a sign-off was void or never made."""
    from manuscript_guard.cli import main
    from manuscript_guard.gates.journal_quotes import journal_checklist

    never = journal_checklist(load_project(project)[0])
    assert never.endswith("\nNot signed off yet by the corresponding author.\n")
    key = "G4/journal-manual/demo-journal"
    assert main(["sign", str(project), "--as", "Example", "--finding", key]) == 0
    signed = journal_checklist(load_project(project)[0])
    assert "\nSigned off by Ada Example, the corresponding author, on " in signed
    edit_yaml(project / JOURNAL, lambda d: d["manual"][0].update(rule="covering letter"))
    [void] = _manual(project)
    assert void.severity == "warn" and "changed since" in void.hint
    voided = journal_checklist(load_project(project)[0])
    assert voided == never.replace("| cover letter |", "| covering letter |")


def test_with_no_corresponding_author_the_hint_says_to_mark_one(project: Path, capsys) -> None:
    from manuscript_guard.cli import main

    def nobody(document: dict) -> None:
        for author in document["authors"]:
            author["corresponding"] = False

    edit_yaml(project / "authors.yaml", nobody)
    [said] = _manual(project)
    assert "mark one author `corresponding: true` in authors.yaml" in said.hint
    key = "G4/journal-manual/demo-journal"
    assert main(["sign", str(project), "--as", "Example", "--finding", key]) == 2
    assert "marks no single author `corresponding: true`" in capsys.readouterr().err


def test_a_page_read_again_shows_what_changed_and_which_rules_it_touches(
    project: Path, capsys
) -> None:
    """Item 50: a profile a year old is read against the page again. What changed is shown,
    and each rule whose quote the new page no longer holds is named, to be read again."""
    from manuscript_guard.cli import main

    page = (project / PAGE).read_text(encoding="utf-8")
    new = project / "page-again.txt"
    new.write_text(page.replace("should not exceed 300 words", "should not exceed 250 words")
                   + "\nGive a running title of no more than 40 characters.\n",
                   encoding="utf-8")  # fmt: skip
    assert main(["journal", str(project), "--reread", str(new)]) == 1
    out = capsys.readouterr().out
    assert "+Give a running title of no more than 40 characters." in out
    assert "NOT on the page    limits.abstract_words" in out
    assert "still on the page  manual: cover letter" in out
    assert "1 rule(s) quote words the page no longer has" in out
    # Nothing is written: adopting the page is the author's.
    assert (project / PAGE).read_text(encoding="utf-8") == page

    new.write_text(page, encoding="utf-8")
    assert main(["journal", str(project), "--reread", str(new)]) == 0
    assert "The page read again is the stored page, word for word." in capsys.readouterr().out
    new.write_bytes(b"\xff\xfe not UTF-8")
    assert main(["journal", str(project), "--reread", str(new)]) == 2


@pytest.mark.parametrize(
    ("quote", "value", "states"),
    [
        ("should not exceed 3500 words", 3500, True),
        ("should not exceed 3,500 words", 3500, True),
        ("a 3500-word limit", 3500, True),
        ("no more than four figures", 4, True),
        ("no more than fourteen figures", 4, False),
        ("should not exceed 13500 words", 3500, False),
        ("should not exceed 3500.5 words", 3500, False),
        ("three hundred words", 300, False),
        # Round 1 of #297, and after.
        ("should not exceed 3 500 words", 500, False),
        ("should not exceed 12 500 words", 500, False),
        ("Original research 3500 250 5 40", 250, True),
        ("Original research 3500 250 5 40", 40, True),
        ("Brief report 900 150 10 2", 150, True),
    ],
)
def test_a_limit_is_stated_as_digits_or_a_small_number_word(
    quote: str, value: int, states: bool
) -> None:
    from manuscript_guard.gates.journal_quotes import _states

    assert _states(quote, value) is states


#: A sentence of a page in Japanese, and the words of it a profile would quote.
_JAPANESE = ("本誌の規定：抄録は300語以内"
             "とする。")  # fmt: skip
_JAPANESE_QUOTE = "抄録は300語以内"
#: And in Chinese: a quote run on from the words before it, and one a colon and a stop set
#: apart.
_CHINESE = "本刊规定摘要不超过300字。"
_CHINESE_APART = "本刊规定：摘要不超过300字。"
_CHINESE_QUOTE = "摘要不超过300字"


@pytest.mark.parametrize(
    ("page", "quote", "on_page"),
    [
        (_JAPANESE, _JAPANESE_QUOTE, False),
        (f"See: {_JAPANESE_QUOTE} here.", _JAPANESE_QUOTE, True),
        (_CHINESE, _CHINESE_QUOTE, False),
        (_CHINESE_APART, _CHINESE_QUOTE, True),
        ("should not exceed 300 words2.", "should not exceed 300 words", False),
        ("should not exceed 300 words 2.", "should not exceed 300 words", True),
        ("no more than four&nbsp;figures", "no more than four figures", False),
        ("no more than four fig­ures", "no more than four figures", False),
        ("no more than four fig-\nures", "no more than four figures", False),
        ("no more than four\nfigures", "no more than four figures", True),
    ],
)
def test_a_quote_in_a_script_without_spaces_or_across_markup_is_not_on_the_page(
    page: str, quote: str, on_page: bool
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A journal's quoted rules"): a quote run on from
    the words of a sentence of Chinese or Japanese, or before a footnote digit glued to it,
    is refused, and an HTML entity, a soft hyphen or a word broken across lines is not
    folded; the other side of each, the words set apart by spaces, by marks of punctuation
    or by a plain line break, is on the page. The
    2026-11-09 triage planned a fix (F12), which will change this test."""
    from manuscript_guard.gates.journal_quotes import _on_page

    assert _on_page(page, quote) is on_page


@pytest.mark.parametrize(
    ("quote", "value", "states"),
    [
        ("no more than twenty-four figures", 4, True),
        ("no more than twenty-four figures", 24, False),
        # One number, its thousands set off by a space: it states neither of its groups
        # (F12 of the Known-gaps triage; Basile, 2026-12-10).
        ("should not exceed 3 500 words", 3, False),
        ("should not exceed 3 500 words", 500, False),
        ("should not exceed 3 500 words", 3500, True),
        ("should not exceed 3\N{THIN SPACE}500 words", 3, False),
        ("should not exceed 3\N{NO-BREAK SPACE}500 words", 3500, True),
        ("should not exceed 12 456 words", 12, False),
        ("should not exceed 12 456 words", 456, False),
        ("should not exceed 1 250 000 characters", 1, False),
        ("should not exceed 1 250 000 characters", 250, False),
        # The other side: a number before a group that is not of three digits is a number
        # of its own.
        ("up to 3 50-word summaries", 3, True),
        ("up to 3 5000-word reviews", 3, True),
        ("up to 3, 500-word summaries", 3, True),
        # Nor is white space that is no single space a separator of thousands: a table of
        # limits copied from a page, a line break, two spaces (round 1 of #1013).
        ("Review\t4000\t250\t6\t150", 6, True),
        ("Review\t4000\t250\t6\t150", 150, False),
        ("Figures: 6\n150 references", 6, True),
        ("Figures 6  150 references", 6, True),
        # A number whose thousands a line break sets off is still read whole, as before.
        ("no more than 3\n500 words", 3500, True),
        ("no more than 3\n500 words", 3, True),
        ("no more than 3\N{NARROW NO-BREAK SPACE}500 words", 3, False),
        # The limit: a group of three digits before another is read as two numbers, as a
        # table of limits saved as text sets them ("900 150"), so "123 456" states 456; and
        # a count before a number of three digits is read as its thousands.
        ("should not exceed 123 456 words", 456, True),
        ("abstract 900 150", 150, True),
        ("up to 3 500-word summaries", 3, False),
    ],
)
def test_a_quote_states_a_number_its_longer_number_holds(
    quote: str, value: int, states: bool
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A journal's quoted rules"): "twenty-four" states
    4 and "123 456" states 456. A group of one or two digits, a space and a group of three
    are one number, which states neither group; so "3 500-word summaries" does not state
    3."""
    from manuscript_guard.gates.journal_quotes import _states

    assert _states(quote, value) is states


@pytest.mark.parametrize("stored", ["not UTF-8", "a folder"])
def test_a_page_not_utf8_or_a_folder_is_called_not_stored(project: Path, stored: str) -> None:
    """A known gap (DESIGN.md, Known gaps, "A journal's quoted rules"): a stored page that
    is not UTF-8, or a folder where the page should be, is said to be not stored. The
    2026-11-09 triage planned a fix (F12), which will change this test."""
    page = project / PAGE
    if stored == "a folder":
        page.unlink()
        page.mkdir()
    else:
        page.write_bytes(b"\xff\xfe" + page.read_bytes())
    report = journal_report(project)
    assert _quoted(report) == [("journal-page-not-stored", "warn")]
    assert [f.message for f in report.findings if f.code == "journal-page-not-stored"] == [
        f"the journal's page is not stored at {PAGE.as_posix()}, so no quote of the profile "
        "can be held to it"
    ]


def test_an_empty_list_of_headings_needs_a_quote_and_a_negative_limit_is_not_held(
    project: Path,
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A journal's quoted rules"): an empty
    `abstract_headings` is a rule that wants its quote where an empty `required_sections`
    is none; a negative limit is not held to its quote's number, where one above 1 is. The
    2026-11-09 triage planned a fix (F12), which will change this test."""
    from manuscript_guard.gates.journal_quotes import check_quotes

    def emptied(document: dict) -> None:
        document["structure"]["required_sections"] = []
        document["structure"]["abstract_headings"] = []
        document["quotes"].pop("structure.required_sections")

    edit_yaml(project / JOURNAL, emptied)
    [said] = [f for f in journal_report(project).findings if f.code == "journal-rule-unquoted"]
    assert said.message == (
        "1 rule(s) of the profile carry no quote from the journal's page: "
        "structure.abstract_headings"
    )
    loaded = load_project(project)[0]
    document = yaml.safe_load((project / JOURNAL).read_text(encoding="utf-8"))
    document["structure"]["abstract_headings"] = ["Background"]
    document["quotes"]["structure.abstract_headings"] = "Cite"
    for value, held in ((-5, False), (5, True)):
        document["limits"]["figures"] = value
        found = check_quotes(loaded, "demo-journal", document, project / JOURNAL)
        codes_found = [f.code for f in found.findings if f.code == "journal-limit-not-in-quote"]
        assert codes_found == (["journal-limit-not-in-quote"] if held else []), value


def test_a_profile_the_schema_refuses_is_read_for_its_checklist_and_its_page(
    project: Path, capsys
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A journal's quoted rules"): G4 stops at a
    profile its schema refuses, and its checklist and `journal --reread` read the target's
    profile without the schema; `--reread` says a profile it cannot read names no journal,
    and diffs a stored page that is missing as an empty one. The 2026-11-09 triage planned
    a fix (F12), which will change this test."""
    from manuscript_guard.cli import main
    from manuscript_guard.gates.journal_quotes import journal_checklist

    text = (project / PAGE).read_text(encoding="utf-8")
    new = project / "page-again.txt"
    new.write_text(text, encoding="utf-8")
    edit_yaml(project / JOURNAL, lambda d: d["limits"].update(figures="four"))
    report = journal_report(project)
    assert not report.ok and not {f.code for f in report.findings} & QUOTED
    checklist = journal_checklist(load_project(project)[0])
    assert checklist is not None and "| [ ] | cover letter |" in checklist
    assert main(["journal", str(project), "--reread", str(new)]) == 0
    assert "The page read again is the stored page, word for word." in capsys.readouterr().out
    (project / PAGE).unlink()
    assert main(["journal", str(project), "--reread", str(new)]) == 0
    out = capsys.readouterr().out
    first = text.splitlines()[0]
    assert f"--- stored page\n+++ page read again\n@@ -0,0 +1,{len(text.splitlines())} @@\n" \
        f"+{first}\n" in out
    (project / JOURNAL).write_text("schema: [\n", encoding="utf-8")
    assert main(["journal", str(project), "--reread", str(new)]) == 2
    assert capsys.readouterr().err.strip() == (
        "manuscript-guard: paper.yaml names no journal with a profile to read the page for"
    )


@pytest.mark.parametrize(
    ("limit", "value", "quote"),
    [
        ("figures", 0, "Letters may not include figures or tables."),
        ("figures", 0, "There is no limit on the number of figures"),
        ("tables", 1, "a single table"),
    ],
)
def test_a_limit_of_none_or_one_is_held_to_the_page_and_not_to_its_number(
    project: Path, limit: str, value: int, quote: str
) -> None:
    """After the budget of #297: a page says none and one in too many ways to read either
    from its words, and each reading tried passed a wrong limit or failed a right one. Such a
    limit's quote is held to the page, and its number to nothing (Known gaps)."""
    page = project / PAGE
    page.write_text(page.read_text(encoding="utf-8") + f"\n{quote}\n", encoding="utf-8")

    def none_or_one(document: dict) -> None:
        document["limits"][limit] = value
        document["quotes"][f"limits.{limit}"] = quote

    edit_yaml(project / JOURNAL, none_or_one)
    found = {f.code for f in journal_report(project).findings}
    assert not found & {"journal-limit-not-in-quote", "journal-quote-not-on-page"}, found


def test_a_limit_of_two_is_held_to_its_quote_s_number(project: Path) -> None:
    """Round 4 of #297: the cut-off is above one, and nothing held it there: a cut-off of
    two passed the suite."""
    page = project / PAGE
    quote = "no more than three tables"
    page.write_text(page.read_text(encoding="utf-8") + f"\n{quote}\n", encoding="utf-8")

    def two(document: dict) -> None:
        document["limits"]["tables"] = 2
        document["quotes"]["limits.tables"] = quote

    edit_yaml(project / JOURNAL, two)
    assert ("journal-limit-not-in-quote", "fail") in _quoted(journal_report(project))


# ---------------------------------------------------------------- the reporting gate


def test_the_example_checklist_is_complete(project: Path) -> None:
    report = reporting_report(project)
    assert report.ok, report.render(project)
    assert report.counts["checklists_complete"] == 1


def test_a_guideline_with_no_retrieved_checklist_fails_loudly(project: Path) -> None:
    """The one thing it must not do is pass quietly.

    A name no recipe will ever produce, so this keeps testing the missing case even as
    more checklists are transcribed into the shipped profiles directory.
    """
    edit_yaml(project / "paper.yaml", lambda d: d.update(reporting_guideline=["NOT-A-GUIDELINE"]))
    report = reporting_report(project)
    assert "checklist-not-retrieved" in codes(report)
    assert any("reporting-checklist skill" in (f.hint or "") for f in report.failures)
    # Not `fetch NOT-A-GUIDELINE`: no recipe of that name exists, so that command would fail.
    hints = " ".join(f.hint or "" for f in report.failures)
    assert "no recipe for NOT-A-GUIDELINE" in hints
    assert "manuscript-guard fetch NOT-A-GUIDELINE" not in hints
    # In the recipes clause itself: the trailing "available:" list can hold a name too.
    recipes = hints.split("(recipes: ", 1)[1].split(")", 1)[0].split(", ")
    assert "STROBE" in recipes, "the recipes that do exist are listed"


def test_a_guideline_with_a_recipe_is_told_the_commands_that_retrieve_it(project: Path) -> None:
    """Someone without the plugin has no skill to open, and a hint that named `fetch` for a
    guideline with no recipe sent them to a command that answers "no recipe"."""
    edit_yaml(project / "paper.yaml", lambda d: d.update(reporting_guideline=["STROBE"]))
    report = reporting_report(project)
    assert "checklist-not-retrieved" in codes(report)
    hints = " ".join(f.hint or "" for f in report.failures)
    assert "manuscript-guard fetch STROBE" in hints
    assert "manuscript-guard transcribe STROBE" in hints
    assert "no recipe" not in hints


@pytest.mark.parametrize(
    ("named", "replaced"),
    [("TRIPOD-development", "TRIPOD+AI"), ("TRIPOD-validation", "TRIPOD+AI"), ("STROBE", None)],
)
def test_a_guideline_its_authors_replaced_is_pointed_out(
    project: Path, named: str, replaced: str | None
) -> None:
    """TRIPOD+AI's authors say its checklist replaces TRIPOD 2015's. A project naming the old
    one is told, as a warning: a journal may still ask for it."""
    edit_yaml(project / "paper.yaml", lambda d: d.update(reporting_guideline=[named]))
    said = [f for f in reporting_report(project).findings if f.code == "guideline-superseded"]
    if replaced is None:
        assert said == []
        return
    from manuscript_guard.findings import WARN

    assert [(f.severity, f.path.name) for f in said] == [(WARN, "paper.yaml")]
    assert f"replaced by {replaced}" in said[0].message
    assert f"manuscript-guard fetch {replaced}" in said[0].hint


def test_a_recipe_the_project_wrote_is_told_the_commands_too(project: Path) -> None:
    """`fetch` and `transcribe` read a project's own recipes as well as the shipped ones, so
    the hint has to as well, or it says "no recipe" for one they would use."""
    recipes = project / "profiles" / "reporting" / "recipes"
    recipes.mkdir(parents=True)
    (recipes / "MY-GUIDE.recipe.yaml").write_text("schema: manuscript-guard/recipe/1\n", "utf-8")
    edit_yaml(project / "paper.yaml", lambda d: d.update(reporting_guideline=["MY-GUIDE"]))
    hints = " ".join(f.hint or "" for f in reporting_report(project).failures)
    assert "manuscript-guard fetch MY-GUIDE" in hints
    assert "no recipe" not in hints


def test_the_hint_and_the_commands_agree_on_which_recipes_exist(project: Path) -> None:
    from manuscript_guard.cli_checking import _recipe_paths
    from manuscript_guard.gates.reporting import recipe_names

    recipes = project / "profiles" / "reporting" / "recipes"
    recipes.mkdir(parents=True)
    (recipes / "MY-GUIDE.recipe.yaml").write_text("schema: manuscript-guard/recipe/1\n", "utf-8")
    loaded, _ = load_project(project)
    by_command = sorted(p.name.split(".recipe")[0] for p in _recipe_paths(project, None))
    assert recipe_names(loaded) == by_command
    assert "MY-GUIDE" in by_command


def test_the_checklist_command_names_the_retrieval_commands(project: Path) -> None:
    project_obj, _ = load_project(project)
    with pytest.raises(FileNotFoundError, match="manuscript-guard fetch STROBE"):
        scaffold_completion(project_obj, "STROBE")
    with pytest.raises(FileNotFoundError, match="no recipe for NOT-A-GUIDELINE"):
        scaffold_completion(project_obj, "NOT-A-GUIDELINE")


def test_an_unanswered_item_is_caught(project: Path) -> None:
    edit_yaml(project / CHECKLIST, lambda d: d["items"][3].update(where=""))
    assert "checklist-item-unanswered" in codes(reporting_report(project))


def test_a_tick_is_not_a_reason(project: Path) -> None:
    def mutate(document):
        document["items"][3].update(where="", not_applicable="n/a")

    edit_yaml(project / CHECKLIST, mutate)
    report = reporting_report(project)
    assert "checklist-non-reason" in codes(report)


@pytest.mark.parametrize("reason", ["no interventions were assigned", "the study had no follow-up"])
def test_a_real_reason_is_accepted(project: Path, reason: str) -> None:
    def mutate(document):
        document["items"][3].update(where="", not_applicable=reason)

    edit_yaml(project / CHECKLIST, mutate)
    assert reporting_report(project).ok


def test_pointing_at_a_section_that_does_not_exist_warns(project: Path) -> None:
    edit_yaml(project / CHECKLIST, lambda d: d["items"][0].update(where="Appendix Q"))
    report = reporting_report(project)
    assert any(f.code == "checklist-location-unknown" for f in report.warnings)


@pytest.mark.parametrize(("text", "named"), [
    ("#\n\nWords.\n", "none"), ("Words.\n", "none"), ("# Results\n\nWords.\n", "results"),
])  # fmt: skip
def test_the_headings_a_place_is_none_of_are_named(project: Path, text: str, named: str) -> None:
    """A lone `#` is a heading with no title: alone, it names none (round 1 of #1210)."""
    shutil.rmtree(project / "manuscript" / "supplementary", ignore_errors=True)
    (project / "manuscript" / "main.md").write_text(text, encoding="utf-8")
    edit_yaml(project / CHECKLIST, lambda d: d["items"][0].update(where="Appendix Q"))
    hints = {f.hint for f in reporting_report(project).findings
             if f.code == "checklist-location-unknown"}  # fmt: skip
    assert hints == {f"headings: {named}"}


# ------------------------------------------------ an answer quotes the sentence that gives it


def quote_findings(root: Path, stage: str = "internal-review") -> list:
    loaded, _ = load_project(root)
    return [f for f in check_reporting(loaded, stage=stage).findings
            if f.code.startswith("checklist-quote")]  # fmt: skip


def quote(root: Path, index: int, **changes) -> None:
    edit_yaml(root / CHECKLIST, lambda d: d["items"][index].update(**changes))


def test_the_example_quotes_each_answer_under_the_heading_it_names(project: Path) -> None:
    assert quote_findings(project, "submission") == []


@pytest.mark.parametrize(
    ("stage", "severity"),
    [("drafting", "info"), ("internal-review", "warn"), ("submission", "fail")],
)
def test_an_answer_that_quotes_nothing_is_noted_then_warned_of_then_failed(
    project: Path, stage: str, severity: str
) -> None:
    """Basile's choice: a heading alone is satisfied by any manuscript, so an answer that
    quotes no sentence is a note while drafting, a warning from internal review and a failure
    at submission."""
    edit_yaml(project / CHECKLIST, lambda d: d["items"][2].pop("quote"))
    found = quote_findings(project, stage)
    assert [(f.code, f.severity) for f in found] == [("checklist-quote-missing", severity)]
    assert "DEMO-OBS 3" in found[0].message and "'Methods'" in found[0].message


def test_a_quote_of_two_words_is_no_quote(project: Path) -> None:
    quote(project, 3, quote="Confidence intervals")
    found = quote_findings(project)
    assert [f.code for f in found] == ["checklist-quote-missing"]
    assert "2 words" in found[0].message


def test_a_quote_under_another_heading_says_which(project: Path) -> None:
    """`where` is then wrong: the finding names the heading searched and the one the quote
    stands under, and the hint points `where` there."""
    quote(project, 6, where="Methods")
    (found,) = quote_findings(project)
    assert found.code == "checklist-quote-not-found"
    assert "the quote 'Reporting of hepatic injury was disproportionate for example-drug'" in (
        found.message)  # fmt: skip
    assert "is not under 'Methods' or 'Supplementary methods'" in found.message
    assert found.message.endswith("it stands under 'Results'")
    assert "point `where` at 'Results'" in found.hint


def test_a_quote_the_manuscript_does_not_have_is_not_found(project: Path) -> None:
    quote(project, 6, quote="Reporting of hepatic injury was proportionate for example-drug in "
                            "these data")  # fmt: skip
    (found,) = quote_findings(project)
    assert found.code == "checklist-quote-not-found"
    assert "'Reporting of hepatic injury was proportionate for example-drug ...'" in (
        found.message)  # fmt: skip
    assert "stands under" not in found.message
    assert "not addressed yet" in found.hint


def test_a_quote_inside_a_comment_is_not_found(project: Path) -> None:
    quote(project, 4, quote="That checklist is a demonstration profile, not a published guideline")
    assert [f.code for f in quote_findings(project)] == ["checklist-quote-not-found"]


def test_a_quote_copied_from_the_built_document_is_found(project: Path) -> None:
    """The values the build prints in place of the bindings, as an author copies the sentence
    from the .docx; and a quote that is half one and half the other is not found."""
    from manuscript_guard.contracts import load_namespace

    namespace = load_namespace(load_project(project)[0])[0]
    alpha = namespace["results.param.alpha"].display
    quote(project, 4, quote=f"are 95% confidence intervals, two\N{EN DASH}sided at an alpha "
                            f"of {alpha}")  # fmt: skip
    assert quote_findings(project) == []
    n_reports, n_drug = (namespace[f"results.cohort.{key}"].display
                         for key in ("n_reports", "n_drug_reports"))  # fmt: skip
    quote(project, 5, quote=f"The database contained {n_reports} reports, of which {n_drug} "
                            "named example-drug.")  # fmt: skip
    assert quote_findings(project) == []
    quote(project, 5, quote=f"The database contained {n_reports} reports, of which "
                            "{{results.cohort.n_drug_reports}} named example-drug.")  # fmt: skip
    assert [f.code for f in quote_findings(project)] == ["checklist-quote-not-found"]


#: Words of the example's title, `paper.yaml`'s, that no heading's text holds.
_IN_TITLE = "Reporting of hepatic injury with example-drug: a disproportionality analysis"


@pytest.mark.parametrize("where", ["Title", "title", "The title", "Title."])
def test_an_item_addressed_in_the_title_is_held_to_the_paper_s_title(
    project: Path, where: str
) -> None:
    """READUS-PV's items 1a and 1b are addressed in the title, and on the bisphosphonates
    paper `where: Title` named no heading, since a Markdown manuscript's title is in
    paper.yaml: G5 warned that the item pointed nowhere, and its quote, the title itself, was
    never found. `where: Title` names paper.yaml's title, and the quote is held to it."""
    quote(project, 0, where=where, quote=_IN_TITLE)
    loaded, _ = load_project(project)
    report = check_reporting(loaded, stage="submission")
    assert [f.code for f in report.findings if f.code.startswith("checklist-")] == []
    # Words not in the title are not found there, and the finding says where it looked.
    quote(project, 0, where=where, quote="Hepatic injury with example-drug in a cohort study")
    (found,) = quote_findings(project)
    assert found.code == "checklist-quote-not-found"
    assert "is not under the title in paper.yaml" in found.message


def test_words_of_the_title_quoted_under_a_heading_say_they_stand_in_the_title(
    project: Path,
) -> None:
    """The title is where the quote stands, and `where` is then wrong, as for a heading."""
    quote(project, 0, where="Methods", quote=_IN_TITLE)
    (found,) = quote_findings(project)
    assert found.code == "checklist-quote-not-found"
    assert found.message.endswith("it stands under the title in paper.yaml")
    assert "point `where` at `Title`" in found.hint


def test_title_and_abstract_still_names_the_abstract(project: Path) -> None:
    """Only `Title` names the title: STROBE's "Title and abstract" goes on naming the
    Abstract heading, as G5 has always matched one, and a quote in the title is not found
    there."""
    quote(project, 0, where="Title and abstract", quote=_IN_TITLE)
    (found,) = quote_findings(project)
    assert found.code == "checklist-quote-not-found"
    assert "'Abstract'" in found.message


def test_the_running_title_is_not_part_of_the_title(project: Path) -> None:
    """Rounds 2 and 3 of #813: `short_title` prints as a subtitle under the title in the Word
    build and as the running title in the submission ("Running title."), but an item
    addressed in the title is addressed in the title alone: a quote the short title alone
    holds, or one that runs from the title into it, does not stand in the title."""
    edit_yaml(project / "paper.yaml",
              lambda d: d.update(short_title="A cohort study of hepatic injury"))  # fmt: skip
    for words in ("A cohort study of hepatic injury",
                  "spontaneous reporting database A cohort study"):  # fmt: skip
        quote(project, 0, where="Title", quote=words)
        assert [f.code for f in quote_findings(project, "submission")] == [
            "checklist-quote-not-found"], words


def test_a_misplaced_quote_in_a_section_and_the_title_is_pointed_at_the_section(
    project: Path,
) -> None:
    """Round 1 of #813: the sentence that addresses the item is the section's, so the hint
    names the section; the title is named only where no section holds the quote."""
    quote(project, 0, where="Introduction",
          quote="Disproportionality analysis of a synthetic spontaneous reporting database")
    (found,) = quote_findings(project)
    assert found.message.endswith("it stands under 'Abstract' and the title in paper.yaml")
    assert "point `where` at 'Abstract'" in found.hint


def test_one_sentence_may_be_quoted_for_two_items(project: Path) -> None:
    """Known gaps: nothing holds a quote to one item."""
    sentence = "Confidence intervals were derived from the standard error of the log odds ratio"
    quote(project, 2, quote=sentence)
    quote(project, 3, quote=sentence)
    assert quote_findings(project, "submission") == []


def test_a_quote_copied_across_a_printed_citation_is_not_found(project: Path) -> None:
    """Known gaps: a citation is read as the Markdown writes it, not as the build prints it;
    the words either side of it, with `...` between, are found."""
    quote(project, 1, quote="per 100 000 person-years (1), and a disproportionality signal")
    assert [f.code for f in quote_findings(project)] == ["checklist-quote-not-found"]
    quote(project, 1, quote="per 100 000 person-years [@fictionalHepaticCohort2021], and a "
                            "disproportionality signal")  # fmt: skip
    assert quote_findings(project) == []
    quote(project, 1, quote="per 100 000 person-years ... and a disproportionality signal")
    assert quote_findings(project) == []


@pytest.mark.parametrize("headed", [True, False], ids=["subsection", "no heading"])
def test_a_section_carries_on_into_the_next_file_as_the_build_prints_it(
    project: Path, headed: bool
) -> None:
    """The build prints the main text's files joined, `main.md` first and the rest by name
    (`printed_order`), so a section carries on into the next file, under a subsection of its
    own or under no heading at all. Read file by file, the Methods ended where `main.md`
    did (round 1 of #651). The file is `01_...`, which sorts before `main.md` by path."""
    folder = project / "manuscript"
    (folder / "main.md").write_text("# Methods\n\nThe first paragraph of the Methods.\n", "utf-8")
    heading = "## Statistical analysis\n\n" if headed else ""
    (folder / "01_statistics.md").write_text(
        f"{heading}Confidence intervals were derived from the standard error of the log "
        "odds ratio.\n", "utf-8")  # fmt: skip
    told = [f for f in quote_findings(project) if f.message.startswith("DEMO-OBS 4 ")]
    assert told == [], told


def test_a_quote_left_empty_is_a_missing_quote_not_a_schema_error(project: Path) -> None:
    """The skill says to leave `quote:` empty where no sentence addresses the item, and a
    bare `quote:` is null in YAML: refused by the schema, the whole file went unread (round
    1 of #651)."""
    path = project / CHECKLIST
    text = path.read_text("utf-8")
    written = ("    quote: Confidence intervals were derived from the standard error of the log "
               "odds ratio\n")  # fmt: skip
    assert text.count(written) == 1
    path.write_text(text.replace(written, "    quote:\n"), "utf-8")
    report = reporting_report(project)
    assert [(f.code, f.message.split(" ")[1]) for f in report.findings] == [
        ("checklist-quote-missing", "4")], report.findings  # fmt: skip


def test_an_excluded_item_quotes_nothing(project: Path) -> None:
    def mutate(document):
        document["items"][2].update(where="", not_applicable="no records were selected")
        document["items"][2].pop("quote")

    edit_yaml(project / CHECKLIST, mutate)
    assert quote_findings(project, "submission") == []


def test_a_quote_stands_in_a_subsection_of_the_supplement(project: Path) -> None:
    """The heading's section with its subsections, and the supplement read as the main text."""
    quote(project, 2, where="Supplementary methods",
          quote="The case definition belongs here rather than in the Methods because it is a list")
    assert quote_findings(project, "submission") == []
    quote(project, 2, where="Supplementary methods",
          quote="The case definition belongs here rather than in the Results")
    assert [f.code for f in quote_findings(project)] == ["checklist-quote-not-found"]


def test_a_quote_stands_in_the_caption_of_the_table_or_figure_where_names(project: Path) -> None:
    """An emitted table's caption, under the number the build gives the table, and a figure's
    legend typed as a paragraph that opens with its pointer; `where` naming either is a
    place, not an unknown heading."""
    quote(project, 5, where="Table 1", quote="Reports by drug group. Values are n (%)")
    report = reporting_report(project)
    assert not [f for f in report.findings if f.code.startswith("checklist-")], report.findings
    quote(project, 5, where="Table 2")
    (found,) = quote_findings(project)
    assert found.message.endswith("it stands under the caption of Table 1"), found.message
    main = project / "manuscript" / "main.md"
    main.write_text(main.read_text("utf-8").replace(
        "{{figure.forest}}\n", "{{figure.forest}}\n\nFigure 1. The reporting odds ratio of "
        "hepatic injury for example-drug, with its interval.\n", 1), "utf-8")  # fmt: skip
    quote(project, 6, where="Figure 1",
          quote="The reporting odds ratio of hepatic injury for example-drug, with its interval")
    assert [f.code for f in quote_findings(project)] == ["checklist-quote-not-found"], (
        "item 6 still quotes Table 1's caption under Table 2")  # fmt: skip
    quote(project, 5, where="Table 1")
    assert quote_findings(project, "submission") == []


def test_a_dropped_item_is_caught(project: Path) -> None:
    edit_yaml(project / CHECKLIST, lambda d: d["items"].pop(2))
    assert "checklist-item-missing" in codes(reporting_report(project))


def test_an_item_the_guideline_does_not_have_warns(project: Path) -> None:
    edit_yaml(project / CHECKLIST, lambda d: d["items"].append({"id": "99", "where": "Methods"}))
    report = reporting_report(project)
    assert any(f.code == "checklist-item-unknown" for f in report.warnings)


def test_no_checklist_file_at_all_is_caught(project: Path) -> None:
    (project / CHECKLIST).unlink()
    assert "checklist-not-started" in codes(reporting_report(project))


def test_scaffolding_preserves_answers_already_given(project: Path) -> None:
    project_obj, _ = load_project(project)
    before = yaml.safe_load((project / CHECKLIST).read_text(encoding="utf-8"))
    path, total, added = scaffold_completion(project_obj, "DEMO-OBS")
    after = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert added == 0
    assert total == len(before["items"])
    assert [i.get("where") for i in after["items"]] == [i.get("where") for i in before["items"]]
    assert [i.get("quote") for i in after["items"]] == [i.get("quote") for i in before["items"]]


def test_scaffolding_adds_only_new_items(project: Path) -> None:
    edit_yaml(project / CHECKLIST, lambda d: d["items"].pop())
    project_obj, _ = load_project(project)
    path, _total, added = scaffold_completion(project_obj, "DEMO-OBS")
    assert added == 1
    new = yaml.safe_load(path.read_text(encoding="utf-8"))["items"][-1]
    assert new == {"id": "10", "where": "", "quote": "", "note": "Funding"}


# ------------------------------------------- a guideline claimed in prose but never declared


def test_a_guideline_claimed_in_prose_must_be_declared(project: Path) -> None:
    """The worked example said "Analyses followed STROBE and RECORD-PE" while declaring
    neither — and RECORD-PE, which is for routinely collected health data, was the wrong
    guideline for a spontaneous-report study altogether. Nothing caught it, because nothing
    read the sentence. A reader who went looking for those items would find none.
    """
    from manuscript_guard.contracts import load_project
    from manuscript_guard.gates import check_reporting

    path = project / "manuscript" / "main.md"
    path.write_text(
        path.read_text(encoding="utf-8") + "\n\nAnalyses followed STROBE and RECORD-PE.\n",
        encoding="utf-8",
    )
    projekt, _ = load_project(project)
    report = check_reporting(projekt)
    claimed = " ".join(
        f.message for f in report.findings if f.code == "guideline-claimed-not-declared"
    )
    assert "STROBE" in claimed and "RECORD-PE" in claimed, claimed


def test_a_guideline_named_in_a_comment_is_not_a_claim(project: Path) -> None:
    """A comment reaches no document, and explaining a guideline is not following it."""
    from manuscript_guard.contracts import load_project
    from manuscript_guard.gates import check_reporting

    path = project / "manuscript" / "main.md"
    path.write_text(
        path.read_text(encoding="utf-8") + "\n\n<!-- A real study would follow READUS-PV. -->\n",
        encoding="utf-8",
    )
    projekt, _ = load_project(project)
    codes = {f.code for f in check_reporting(projekt).findings}
    assert "guideline-claimed-not-declared" not in codes


_SIMPLE_TABLE = (
    "Guideline   Note\n"
    "----------  ----------------------------\n"
    "RECORD-PE   for routinely collected data\n"
    "Analyses    reported in full\n"
)
_MULTILINE_TABLE = (
    "----------------------------------------\n"
    "Guideline   Reported\n"
    "----------  ----------------------------\n"
    "RECORD-PE   for routinely collected\n"
    "            data\n"
    "----------------------------------------\n"
)
_PIPE_TABLE = (
    "| Guideline | Note |\n|---|---|\n| RECORD-PE | for routinely collected data |\n"
    "| Analyses | reported in full |\n"
)


@pytest.mark.parametrize(
    ("table", "claimed"),
    [(_SIMPLE_TABLE, True), (_MULTILINE_TABLE, True), (_PIPE_TABLE, False)],
    ids=["simple", "multiline", "pipe"],
)
def test_the_rows_of_a_simple_or_multiline_table_are_read_as_one_sentence(
    project: Path, table: str, claimed: bool
) -> None:
    """A known gap (DESIGN.md, Known gaps, "Left by round 2 of #452"): G5 reads the rows of a
    simple or a multiline table as one sentence, so a row naming a guideline not declared is
    joined to another row's word of a claim; a pipe table's rows each end the sentence."""
    from manuscript_guard.contracts import load_project
    from manuscript_guard.gates import check_reporting

    path = project / "manuscript" / "main.md"
    path.write_text(path.read_text(encoding="utf-8") + f"\n\n{table}\n", encoding="utf-8")
    said = [f.message for f in check_reporting(load_project(project)[0]).findings
            if f.code == "guideline-claimed-not-declared"]  # fmt: skip
    assert said == (["the manuscript says it followed RECORD-PE, which is not in "
                     "`reporting_guideline:`"] if claimed else [])  # fmt: skip


@pytest.mark.parametrize(
    "sentence",
    [
        "According to the medical record, the reaction resolved on withdrawal.",
        "Each record was reported to the national centre before analysis.",
        "Patients who arrive at the emergency department are triaged according to severity.",
        "Reports were prepared from the hospital record system.",
    ],
)
def test_an_ordinary_english_word_is_not_an_adherence_claim(project: Path, sentence: str) -> None:
    """RECORD and ARRIVE are also words, and the name was matched case-insensitively.

    So the gate warned "the manuscript says it followed RECORD" on the Methods section of
    essentially every observational paper — a false positive about the paper's own conduct,
    which is the fastest way to teach an author that this output is noise. Guideline names
    are published in capitals and written that way; requiring the published casing costs
    nothing and removes the whole family.
    """
    from manuscript_guard.contracts import load_project
    from manuscript_guard.gates import check_reporting

    path = project / "manuscript" / "main.md"
    path.write_text(path.read_text(encoding="utf-8") + f"\n\n{sentence}\n", encoding="utf-8")
    projekt, _ = load_project(project)
    claimed = [
        f.message
        for f in check_reporting(projekt).findings
        if f.code == "guideline-claimed-not-declared"
    ]
    assert not claimed, claimed


@pytest.mark.parametrize(("declared", "claimed"), [(["SRQR-2014"], False), (["STROBE"], True)],
                         ids=["its-recipe", "another"])  # fmt: skip
def test_a_claim_of_srqr_is_covered_by_its_recipe_s_name(
    project: Path, declared: list[str], claimed: bool
) -> None:
    """SRQR is in `CLAIMABLE`, and its recipe is SRQR-2014: a paper that declares SRQR-2014
    and says it followed SRQR is not told the claim is undeclared, and one that declares
    another guideline is."""
    from manuscript_guard.contracts import load_project
    from manuscript_guard.gates import check_reporting

    edit_yaml(project / "paper.yaml", lambda d: d.update(reporting_guideline=declared))
    path = project / "manuscript" / "main.md"
    sentence = "The interviews are reported following the SRQR checklist."
    path.write_text(path.read_text(encoding="utf-8") + f"\n\n{sentence}\n", encoding="utf-8")
    said = [f.message for f in check_reporting(load_project(project)[0]).findings
            if f.code == "guideline-claimed-not-declared"]  # fmt: skip
    assert bool(said) is claimed, said
    assert all("SRQR" in message for message in said), said


def test_the_example_claims_no_guideline_it_has_not_completed(project: Path) -> None:
    """The template every new user copies must model the behaviour the gate asks for."""
    from manuscript_guard.contracts import load_project
    from manuscript_guard.gates import check_reporting

    projekt, _ = load_project(project)
    codes = {f.code for f in check_reporting(projekt).findings}
    assert "guideline-claimed-not-declared" not in codes


def test_the_example_demonstrates_every_public_emitter_api() -> None:
    """The example is the spec: it is what every new user copies.

    `code_list()` existed for a day before anything in `example/` used it - the one API
    added to make a reporting requirement satisfiable, undemonstrated in the artefact that
    demonstrates the toolkit. Nothing noticed, because nothing was looking.
    """
    import ast
    import re
    from pathlib import Path as _Path

    repo = _Path(__file__).resolve().parent.parent
    source = (repo / "src" / "manuscript_guard" / "emit.py").read_text(encoding="utf-8")
    public = {
        name
        for name in re.findall(r"\n    def ([a-z_]+)\(", source)
        if not name.startswith("_")
    }
    # `document`, `render` and `add_input` are plumbing rather than things an analysis writes.
    public -= {"document", "render", "add_input"}
    # `profile` describes a file of the vault for its synthetic copy, run under `vault run`;
    # the example holds simulated data and declares no custodian's minimum, which it needs,
    # and declaring one would move every small-cell check made of the example.
    public -= {"profile"}
    # `vault_input` reads a file of a vault, the folder outside the project that the operating
    # system keeps from the agent, registered by `vault init` and run on by a person at a
    # terminal. The example is a folder every user copies, with simulated data in data/ and no
    # vault: showing it there would mean a vault the example does not have, or a synthetic
    # copy standing for data it does not hold apart. docs/vault.md shows it, and
    # tests/test_vault_run.py runs it in both cases and in R.
    public -= {"vault_input"}
    # `code_step` names code an earlier pinned run executed, for a script that only renders
    # that run's results again, held to the commit or tag of the run. The example runs its
    # whole analysis under the emitter and is copied without its git history, so a code step
    # in it would have no commit to name, and every copy would warn that it was never checked.
    # The methods-writer skill's references/code-steps.md shows it, and
    # tests/test_emit_code_step.py runs it in a repository and without one.
    public -= {"code_step"}
    # `literature` reads a ledger entry for the analysis, and the fragment lists that entry's
    # digest among its inputs (Drug_Japan D29). The example quotes each of its literature values
    # in the text and computes nothing with one, and the suite changes the entries of its
    # ledger to test G7: an example analysis that read one would make its results stale
    # wherever a test changes that entry. The warning that an entry is never quoted names it in
    # its hint, where an author needs it (D36), and tests/test_emit.py and
    # tests/test_r_emitter.py run it.
    public -= {"literature"}

    # Parsed, not searched. `.code_list(` inside a comment or a docstring satisfies a text
    # search, so an example could stop demonstrating an API while this still passed - the
    # same "not checked looks like checked" shape this file exists to catch.
    called: set[str] = set()
    for path in (repo / "example").rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        called |= {
            node.func.attr
            for node in ast.walk(tree)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        }
    missing = sorted(public - called)
    assert not missing, (
        f"public emitter API not demonstrated in example/: {missing}. Every new user copies "
        f"that directory; an API absent from it is an API nobody will find."
    )
