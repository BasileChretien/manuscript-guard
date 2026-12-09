"""Unit tests for the parts the corruption harness exercises only indirectly.

Masking is where a checker like this most easily goes wrong in the dangerous direction: a
region masked by mistake hides real claims and the gate goes quiet. These tests pin both
sides — what must be ignored, and what must never be.
"""

from __future__ import annotations

import pytest

from manuscript_guard.classify import CONVENTION, STRUCTURAL, TERM, UNCLASSIFIED, Classifier
from manuscript_guard.text.masking import mask
from manuscript_guard.text.placeholders import parse, substitute
from manuscript_guard.text.tokens import find_atoms


def atoms_of(text: str) -> list[str]:
    return [a.text for a in find_atoms(text, mask(text))]


def verdict_of(text: str) -> str:
    classifier = Classifier.load()
    found = find_atoms(text, mask(text))
    assert found, f"no atom found in {text!r}"
    return classifier.classify(found[0]).kind


# ---------------------------------------------------------------- masking


@pytest.mark.parametrize(
    "text",
    [
        "---\nyear: 2019\n---\n\nBody.",
        "<!-- a note about 42 -->",
        "See <https://example.org/10.1000/abc123>.",
        "A claim [@smith2020hepatic].",
        "As @smith2020hepatic showed.",
        "A [link](https://example.org/page/42).",
        "A binding {{results.cohort.n_total}}.",
        "A footnote[^note42].",
    ],
)
def test_masked_regions_yield_no_atoms(text: str) -> None:
    assert atoms_of(text) == []


def test_prose_around_a_masked_region_is_still_read() -> None:
    """The dangerous failure is over-masking, so check the neighbours survive."""
    assert atoms_of("We found 37 cases [@smith2020] in 2019.") == ["37", "2019"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [("Some `code with 42` inline.", ["42"]), ("The odds ratio was `3.84`.", ["3.84"])],
)
def test_inline_code_renders_so_it_is_read_as_prose(text: str, expected: list) -> None:
    """`3.84` in backticks prints as 3.84, and inline code is a word in a sentence.

    Masking it meant a number could be published by wrapping it in punctuation. Fenced
    blocks are a different case — see the fenced-block tests — because a listing's loop
    bounds and indices are code, not claims, and reading them as prose put eleven failures
    on one honest Methods section.

    Word counting still excludes both. That question is "what would a journal count?", not
    "where is a digit not a claim?", and the two were sharing one answer.
    """
    assert atoms_of(text) == expected


FENCE = "`" * 3


def test_a_fenced_block_is_not_read_as_prose() -> None:
    """Its numbers are code, and the prose classifier has no business judging them."""
    assert atoms_of(f"Result:\n\n{FENCE}\nROR 3.84\n{FENCE}\n") == []


@pytest.mark.parametrize(
    ("body", "language", "codes"),
    [
        # A listing's own machinery: a seed, an index, a z-multiplier. Silent.
        ("set.seed(20240115)\nci <- exp(log(r) + c(-1, 1) * 1.96 * se)\n", "r", set()),
        # A number the listing *prints* is a claim, because that is text in the document.
        ('print("ROR 3.84 (95% CI 2.10 to 7.04)")\n', "python", {"code-block-text-number"}),
        # A language with no lexer is said to be unread rather than passed over.
        ("some untagged 4242 block\n", "", {"code-block-unread"}),
    ],
)
def test_a_fenced_block_is_judged_as_code(body: str, language: str, codes: set) -> None:
    from pathlib import Path

    from manuscript_guard.gates.numbers import _fenced_code

    text = f"## Statistical analysis\n\n{FENCE}{language}\n{body}{FENCE}\n"
    report = _fenced_code(Path("main.md"), text, Classifier.load())
    assert {f.code for f in report.findings} == codes


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("About ½ of the cohort was female.", ["½"]),
        ("Groups ④ and ⑧ were pooled.", ["④", "⑧"]),
        # Superscripts stay out: these are units and names, not claims.
        ("The area was 12 m² and R² was high.", ["12"]),
        ("A phase Ⅲ trial.", []),
    ],
)
def test_numbers_that_are_not_ascii_digits(text: str, expected: list) -> None:
    """`\\d` is Unicode Nd, so a vulgar fraction or a circled digit had no digit in it at
    all and the whole atom was dropped. Superscripts and Roman numerals stay excluded on
    purpose — admitting them reports every square metre and every phase Ⅲ trial."""
    assert atoms_of(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("The ROR was 3.84[@smith2020].", ["3.84"]),
        ("The response rate reached 68%[^1] in the arm.", ["68%"]),
        ("(95% CI 2.10–7.04)[@ref]", ["95%", "2.10–7.04"]),
        ("A total of 41 200[^1] reports.", ["41", "200"]),
        ("Significance was p=0.03{.highlight} throughout.", ["p=0.03"]),
        ("The value {{results.ror.point}} held.", []),
    ],
)
def test_a_number_written_hard_against_a_mask_is_still_read(text: str, expected: list) -> None:
    """The version of this test that used spaces passed while the gate was blind.

    `mask()` writes NUL to preserve offsets, and NUL is not whitespace, so a tokeniser
    splitting on `\\S+` read `3.84[@smith2020]` as one run, saw a NUL in it, and threw the
    whole run away — the visible 3.84 with it. Every one of these cases produced *zero*
    atoms, which is the gate going silent on an ordinary way of writing a citation.
    """
    assert atoms_of(text) == expected


def test_a_year_in_prose_is_not_exempt() -> None:
    """A study period is data and belongs in results, so a bare year must be reported."""
    assert verdict_of("Recruitment ran until 2019.") == UNCLASSIFIED


# ---------------------------------------------------------------- tokenising


def test_atoms_keep_digit_bearing_names_whole() -> None:
    assert atoms_of("Both CYP3A4 and COVID-19 were considered.") == ["CYP3A4", "COVID-19"]


def test_surrounding_punctuation_is_trimmed() -> None:
    assert atoms_of("The value was (12.4%), then fell.") == ["12.4%"]


def test_words_without_digits_are_not_atoms() -> None:
    assert atoms_of("No numbers here at all.") == []


# ---------------------------------------------------------------- classifying


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Both CYP2C19 phenotypes.", TERM),
        ("Reported for COVID-19.", TERM),
        ("Shown in Table 2.", STRUCTURAL),
        ("See Figure 1 and Supplementary Table 3.", STRUCTURAL),
        ("Grade 3 events were rare.", STRUCTURAL),
        ("At day 30 after exposure.", STRUCTURAL),
        ("30-day mortality was assessed.", STRUCTURAL),
        ("Significance was set at p < 0.05.", CONVENTION),
        ("Reported with 95% CI.", CONVENTION),
        ("A 95% confidence interval was used.", CONVENTION),
        ("Rates per 100 000 person-years.", CONVENTION),
        ("A 2 x 2 contingency table.", CONVENTION),
        ("The odds ratio was 3.42.", UNCLASSIFIED),
        ("There were 128 reports.", UNCLASSIFIED),
        ("Mortality reached 12.4%.", UNCLASSIFIED),
    ],
)
def test_classification(text: str, expected: str) -> None:
    assert verdict_of(text) == expected


@pytest.mark.parametrize("text", ["p < 0.37", "p < 0.5", "an 89% CI", "power of 63%"])
def test_conventions_are_pinned_to_conventional_values(text: str) -> None:
    assert verdict_of(f"We report {text} here.") == UNCLASSIFIED


@pytest.mark.parametrize(
    "text",
    [
        # `per <digits>` was a shape, not a set of conventional values, so a cohort size
        # written this way was exempted from the gate entirely.
        "The rate was 12 per 83,214 patients treated.",
        "Observed in 4 per 617 exposures.",
        # `<digits>+` matched with the unit optional, so any rounded count was an age band.
        "The trial enrolled 500+ patients across ten centres.",
        "Response was seen in 45+ mg dosing groups.",
        # `<keyword> <digits>` with an unbounded `\d+`: ordinary English word order, needing
        # only a missing comma, filed the count as a category or a timepoint.
        "In the exposed arm 47 hepatic events occurred.",
        "In the pooled cohort 3841 reports were assessed.",
        "Over the study years 1204 reports were received.",
    ],
)
def test_a_widened_rule_does_not_wave_a_real_number_through(text: str) -> None:
    """Each of these classified as convention or structural, and none is either."""
    classifier = Classifier.load()
    found = find_atoms(text, mask(text))
    assert found
    assert all(classifier.classify(a).kind == UNCLASSIFIED for a in found), [
        (a.text, classifier.classify(a).rule) for a in found
    ]


@pytest.mark.parametrize(
    "text",
    [
        "Rates per 100,000 person-years.",
        "Per 1 000 patients treated.",
        "Adults aged 65+ years.",
        "Grade 3 events were rare.",
        "A phase 2 trial of the same agent.",
        "Assessed at day 365 of follow-up.",
        "Randomised to arm 2 of the study.",
    ],
)
def test_narrowing_those_rules_kept_the_cases_they_exist_for(text: str) -> None:
    assert verdict_of(text) in (CONVENTION, STRUCTURAL)


def test_the_abstract_in_front_matter_is_checked_like_any_other_prose() -> None:
    """Front matter was masked whole, so pandoc rendered a title and an abstract that no
    gate had read. The abstract is the most-read part of a paper, and a fabricated ROR and
    cohort size sitting in it were invisible. Machinery in the same block stays masked."""
    text = (
        "---\n"
        'title: "A 3.84-fold excess"\n'
        "lang: en-GB\n"
        "zotero:\n"
        "  client: zotero\n"
        "abstract: |\n"
        "  ROR 3.84 across 41200 reports.\n"
        "---\n"
        "\n"
        "Body.\n"
    )
    assert atoms_of(text) == ["3.84-fold", "3.84", "41200"]


def test_a_rule_after_a_blank_line_is_not_front_matter() -> None:
    """Pandoc prints `---` followed by a blank line as a horizontal rule, and the prose after
    it. Masked as front matter up to the next rule, the numbers in it were read by nothing."""
    assert atoms_of("---\n\nThe ROR was 3.84 in 41200 reports.\n\n---\n\nEnd.\n") == [
        "3.84",
        "41200",
    ]


METHODS_AND_RESULTS = """# Paper

## Methods

Significance was set at p < 0.05 throughout, with power of 80%.

### Sensitivity analyses

A stricter p < 0.01 was applied here.

## Results

The association was significant (p < 0.001).

## Discussion

This remained true at p < 0.05.
"""


def test_a_threshold_is_a_convention_in_methods_and_a_finding_elsewhere() -> None:
    """`p < 0.05` means two different things and has the same characters both times.

    Where the paper describes its own method it is the alpha the author chose in advance.
    In the Results it is a finding — and as a convention everywhere, a significance claim
    the analysis never produced walked straight past the gate. A Methods *subsection*
    counts: `### Sensitivity analyses` is still Methods, which is why the section is read
    as a chain of enclosing headings rather than as the nearest one.
    """
    from manuscript_guard.text.sections import section_chain

    classifier = Classifier.load()
    found = {}
    for atom in find_atoms(METHODS_AND_RESULTS, mask(METHODS_AND_RESULTS)):
        chain = section_chain(METHODS_AND_RESULTS, atom.start)
        found[(chain[-1], atom.text)] = classifier.classify(atom, chain).kind

    assert found[("Methods", "0.05")] == CONVENTION
    assert found[("Methods", "80%")] == CONVENTION
    assert found[("Sensitivity analyses", "0.01")] == CONVENTION
    assert found[("Results", "0.001")] == UNCLASSIFIED
    assert found[("Discussion", "0.05")] == UNCLASSIFIED


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # The suffix renders. A fabricated interval travelled into the .docx inside one,
        # carrying a citation — which DESIGN calls worse than an unsourced number.
        ("Shown [@key2019, which reported an ROR of 9.99 in 41 200 reports] here.",
         ["9.99", "41", "200"]),
        ("Suppressed [-@key2019, 9204 events] here.", ["9204"]),
        # The prefix was already read; the asymmetry was an accident of anchoring at `[@`.
        ("See [see 9203 reports; @key2019] here.", ["9203"]),
        # The key itself must still go: Better BibTeX keys routinely end in a year.
        ("A plain claim [@smith2020hepatic].", []),
        ("As @smith2020hepatic showed.", []),
    ],
)
def test_a_citation_masks_its_key_not_its_whole_bracket(text: str, expected: list) -> None:
    assert atoms_of(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "As shown [@key2019, p. 33].",
        "Reported [@other2020, pp. 12-19].",
        # Punctuation hard after the bracket: `import` writes this when a co-author deletes
        # the words between a citation and a value. The atom ran on through the `]` as
        # `3]/`, which no locator rule covers, and G2 failed an honest paragraph.
        "As @key2019 [p. 3]/{{results.x}} overall.",
        "As @key2019 [p. 3]//{{results.x}} overall.",
        "As @key2019 [p. 3]:/{{results.x}} overall.",
        "Shown [@key2019, p. 33]/{{results.x}} here.",
    ],
)
def test_a_citation_locator_is_structural(text: str) -> None:
    """Reading the bracket means meeting the one thing legitimately written in it."""
    classifier = Classifier.load()
    found = find_atoms(text, mask(text))
    assert found
    assert all(classifier.classify(a).kind == STRUCTURAL for a in found), [
        (a.text, classifier.classify(a).kind) for a in found
    ]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("As @key2019 [p. 3]/5 mg here.", ["3", "/5"]),
        ("Shown [@key2019, p. 33]-4.2 here.", ["33", "-4.2"]),
        # A bracket opened inside the atom is the atom's own, and keeps it whole.
        ("The x[2]y value.", ["x[2]y"]),
    ],
)
def test_a_bracket_closed_from_outside_ends_an_atom(text: str, expected: list) -> None:
    """A number written after a citation's bracket is read as its own atom. Joined to the
    locator as `3]/5`, it was one unclassified atom that named the locator too."""
    assert atoms_of(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("An x]y2 here.", ["y2"]),
        ("See [the x]y2 here.", ["y2"]),
        # The other side: a bracket the run opens itself keeps it whole.
        ("An x[a]y2 here.", ["x[a]y2"]),
    ],
)
def test_a_bracket_closed_from_outside_cuts_the_run_wherever_it_stands(
    text: str, expected: list
) -> None:
    """A known gap (DESIGN.md, Known gaps, "An atom cut at a bracket keeps what the trimming
    leaves"): a `]` that closes no bracket the run opened cuts it wherever it stands, whether
    a bracket was opened before the run or none was, so an identifier written across one,
    `x]y2`, is read as `y2`."""
    assert atoms_of(text) == expected


SPOOFS = {
    "fenced code comment": (
        f"## Methods\n\nAlpha set.\n\n{FENCE}python\n# Methods\nx = 1\n{FENCE}\n\n"
        "## Results\n\nSignificant (p < 0.05).\n"
    ),
    "html comment": "## Results\n\n<!--\n## Methods\n-->\n\nSignificant (p < 0.05).\n",
    # Pandoc prints each of these as prose: a heading cannot interrupt a paragraph, and a
    # lone `#` is an empty heading rather than the first half of one.
    "atx continuing a paragraph": "## Results\n\nIt was significant\n## Methods\n(p < 0.05).\n",
    "setext continuing a paragraph": (
        "## Results\n\nIt was significant\nMethods\n-------\n\n(p < 0.05).\n"
    ),
    "lone hash": "## Results\n\nPrevious prose.\n\n#\nMethods\n\nSignificant (p < 0.05).\n",
}


@pytest.mark.parametrize("name", sorted(SPOOFS))
def test_a_heading_cannot_be_forged_from_code_or_a_comment(name: str) -> None:
    """`#` is a comment character, and headings are found by scanning for it.

    Once fenced code stopped being masked — correctly, since it renders — an ordinary
    Python comment became a level-1 heading, which *popped* the real `## Methods` so that
    `## Results` nested underneath it. `is_methods` looks at the whole chain, so a threshold
    in the Results was accepted as the alpha chosen in advance. No attacker needed. The HTML
    comment version is worse: invisible in the rendered document.
    """
    from manuscript_guard.text.blocks import Unprinted
    from manuscript_guard.text.sections import section_chain

    text = SPOOFS[name]
    classifier = Classifier.load()
    atom = next(a for a in find_atoms(text, mask(text)) if a.text == "0.05")
    chain = section_chain(text, atom.start)
    # A `## Methods` pandoc prints as prose is still in the chain, marked, because it ends the
    # Results above it; it is never a Methods heading.
    assert not [title for title in chain if title == "Methods" and type(title) is not Unprinted]
    assert classifier.classify(atom, chain).kind == UNCLASSIFIED


def test_a_heading_pandoc_prints_as_text_ends_a_section_and_never_opens_methods() -> None:
    """A line shaped like a heading that the walk does not place is still a section break
    for G2, so a construct the walk does not model cannot run the Methods on past a heading
    pandoc prints. Its title is marked, and a marked title never opens Methods: it counts
    against Methods, as "Results" does, and never for them. The printed headings, which
    word counts and section checks read, leave it out."""
    from manuscript_guard.classify import is_methods
    from manuscript_guard.text.blocks import Unprinted
    from manuscript_guard.text.sections import heading_index, headings, section_chain

    text = "# Methods\n\nAlpha was set.\n\nProse ran on\n# Results\n\nIt was 0.05.\n"
    assert headings(text) == ["Methods"]
    breaks = heading_index(text)
    assert [(b.level, b.title) for b in breaks] == [(1, "Methods"), (1, "Results")]
    assert type(breaks[1].title) is Unprinted
    assert section_chain(text, text.index("0.05")) == ("Results",)

    assert not is_methods((Unprinted("Methods"),))
    assert not is_methods(("Methods", Unprinted("Results")))
    # Nested under a printed Methods, it is still Methods: pandoc prints it all there.
    assert is_methods(("Methods", Unprinted("Sensitivity")))
    # Emphasis is a mark a title keeps: `## **Results**` is Results.
    assert not is_methods(("**Results**", "Sensitivity analyses"))
    assert not is_methods(("_Results_", "Sensitivity analyses"))


@pytest.mark.parametrize(
    "above", ["| Parameter | Value |\n|---|---|\n| Alpha | set |", "{{table.alpha}}"]
)
def test_a_table_over_a_rule_does_not_end_methods(above: str) -> None:
    """The walk reads the last row of a table as a row, and the `---` under it as a rule, as
    pandoc does. Shaped like a title over an underline, the row still ended the Methods for
    G2, and the threshold stated after it was reported."""
    from manuscript_guard.classify import CONVENTION
    from manuscript_guard.text.sections import section_chain

    text = f"## Methods\n\n{above}\n---\n\nSignificance was set at p < 0.05.\n"
    atom = next(a for a in find_atoms(text, mask(text)) if a.text == "0.05")
    chain = section_chain(text, atom.start)
    assert chain == ("Methods",)
    assert Classifier.load().classify(atom, chain).kind == CONVENTION


@pytest.mark.parametrize(
    "heading", ["Protocol deviations", "Design of the sub-study", "Methods used by others"]
)
def test_a_heading_that_merely_starts_like_methods_is_not_methods(heading: str) -> None:
    """The match ended in `\\b`, so it was a prefix match: an ordinary Results subsection
    called "Protocol deviations" re-admitted every threshold rule underneath it."""
    from manuscript_guard.classify import is_methods

    assert not is_methods((heading,))


@pytest.mark.parametrize(
    "heading",
    ["Methods", "Materials and Methods", "2. Methods", "Statistical analysis", "Study design"],
)
def test_a_real_methods_heading_still_is_one(heading: str) -> None:
    from manuscript_guard.classify import is_methods

    assert is_methods((heading,))


@pytest.mark.parametrize(
    "title",
    [
        "<del>Results</del>",
        'Results <a id="r"></a>',
        "Results <!-- final -->",
        "Results \\label{sec:results}",
        "**Results** <br> {#sec-results}",
    ],
)
def test_a_results_title_is_read_through_raw_markup(title: str) -> None:
    """Found by the sixth review of #38. Pandoc prints raw HTML and TeX in a title as nothing,
    so the page reads "Results". Read as typed, the title was nothing the gates knew, and a
    Methods heading under it kept the Methods rules."""
    from manuscript_guard.classify import is_methods

    assert not is_methods((title, "Methods"))


def test_a_results_line_printed_as_text_stays_on_the_printed_chain() -> None:
    """Found by the sixth review of #38. A Results heading after a comment is marked as text,
    and was left off the printed chain; a `#` line pandoc prints as text then took it off the
    other one, and both chains said Methods."""
    from manuscript_guard.classify import is_methods
    from manuscript_guard.text.sections import section_chain

    text = (
        "# Methods\n\n<!-- x --># Results\n\nProse ran on\n# Outcomes\n\n"
        "Statistical analysis\n-\n\nIt was 0.05.\n"
    )
    chain = section_chain(text, text.index("0.05"))
    assert chain.printed == ("Results", "Statistical analysis")
    assert not is_methods(chain)


def test_a_caller_with_no_sections_keeps_every_rule() -> None:
    """Figure text and the audit have no headings, and a `p < 0.05` in a legend is a
    legend convention. Passing no section must not silently tighten those callers."""
    text = "Marked * where p < 0.05."
    atom = find_atoms(text, mask(text))[0]
    assert Classifier.load().classify(atom).kind == CONVENTION


def test_a_citation_rule_needed_only_for_rendered_text_stays_out_of_the_gate() -> None:
    """`author-year-citation` spans a whole parenthetical, and a span accepts every atom in
    it, so in manuscript source `(Smith 2019, n = 412)` filed 412 as structural. Source
    citations are `[@key]` and already masked, so the rule belongs to `audit` alone."""
    text = "In a cohort study (Smith 2019, n = 412) the effect held."
    atoms = find_atoms(text, mask(text))
    assert [Classifier.load().classify(a).kind for a in atoms] == [UNCLASSIFIED, UNCLASSIFIED]
    rendered = Classifier.load(rendered=True)
    assert [rendered.classify(a).kind for a in atoms] == [STRUCTURAL, STRUCTURAL]


def test_project_terms_extend_the_shipped_list() -> None:
    classifier = Classifier.load(extra_terms=("widget-7",))
    atom = find_atoms("The widget-7 device.", mask("The widget-7 device."))[0]
    assert classifier.classify(atom).kind == TERM


# ---------------------------------------------------------------- placeholders


def test_parse_finds_bindings_and_flags_malformed() -> None:
    good, bad = parse("{{results.a.b}} and {{lit.c}} and {{oops}} and {{Results.D}}")
    assert [p.ref for p in good] == ["results.a.b", "lit.c"]
    assert {raw for raw, _o, _l in bad} == {"{{oops}}", "{{Results.D}}"}


def test_a_missing_closing_brace_is_malformed_not_invisible() -> None:
    """`{{results.x}` needed `}}` to be recognised at all.

    So it was neither a binding nor malformed: it travelled into the built document as
    literal text, in the place where a number was supposed to be. That is the worst outcome
    available for a binding, and it needed one typo.
    """
    good, bad = parse("The ratio was {{results.ror.point} in the cohort.")
    assert good == []
    assert [raw for raw, _o, _l in bad] == ["{{results.ror.point}"]


def test_an_ordinary_brace_is_not_mistaken_for_a_binding() -> None:
    assert parse("A set { 1, 2 } and a stray {{ here.") == ([], [])


def test_block_namespaces_are_recognised_but_not_values() -> None:
    good, _ = parse("{{table.baseline}} {{figure.forest}}")
    assert [p.ref for p in good] == ["table.baseline", "figure.forest"]
    assert not any(p.is_value for p in good)


def test_substitute_replaces_only_known_refs() -> None:
    out = substitute("a={{results.a}} b={{results.b}}", {"results.a": "12"})
    assert out == "a=12 b={{results.b}}"


#: The lines of a paper with a binding wherever one can stand: at the start of a line,
#: mid-line, after a comment on its line and after one of three lines, and on a last line
#: that nothing ends. Three that are printed are malformed, and so is one in a comment.
_PLACED = (
    "{{results.first}} opens the file.",
    "Mid-line there is {{lit.second}}, and {{Results.Second}} beside it.",
    "<!-- a draft that quoted {{results.gone}} -->{{results.third}} follows a comment.",
    "<!--",
    "not printed: {{results.cut}",
    "-->",
    "{{table.fourth}}",
    "{{oops}} is no binding, nor is {{results.cut} here.",
    "",
    "The last line has no line end: {{figure.last}}",
)
#: Each binding of `_PLACED` with its line and its column, and each malformed one that is
#: printed with its line, as `parse` gave them when it counted the line breaks from the top
#: of the file for every one.
_BINDINGS = [
    ("results.first", 1, 1),
    ("lit.second", 2, 19),
    ("results.third", 3, 46),
    ("table.fourth", 7, 1),
    ("figure.last", 10, 32),
]
_MALFORMED = [("{{Results.Second}}", 2), ("{{oops}}", 8), ("{{results.cut}", 8)]

#: What `str.splitlines` ends a line at and `parse` does not: a carriage return, a vertical
#: tab, a form feed, the file, group and record separators, and Unicode's next line, line
#: separator and paragraph separator.
_NO_LINE_END = (0x0D, 0x0B, 0x0C, 0x1C, 0x1D, 0x1E, 0x85, 0x2028, 0x2029)


def _placed(text: str) -> tuple[list[tuple[str, int, int]], list[tuple[str, int]]]:
    good, bad = parse(text)
    return [(p.ref, p.line, p.col) for p in good], [(raw, line) for raw, _offset, line in bad]


@pytest.mark.parametrize("line_end", ["\n", "\r\n"], ids=["folded", "as Windows wrote them"])
def test_a_binding_is_placed_by_the_line_and_the_column_it_stands_at(line_end: str) -> None:
    """A finding names a binding by its line and column, both counted from 1, and a
    malformed one by its line. They are looked up among the starts of the lines now, and
    have to come out as they did when each was counted from the top of the file. Every
    caller folds the line ends of Windows before `parse` reads a text. Left in, the
    carriage return before each line feed is the last character of its line, and moves
    nothing: that case is a guard, and no path a command takes."""
    assert _placed(line_end.join(_PLACED)) == (_BINDINGS, _MALFORMED)


@pytest.mark.parametrize("line_end", ["\r\n", "\r"], ids=["Windows", "old Mac OS"])
def test_a_binding_is_placed_alike_whatever_ends_the_lines_of_its_file(
    line_end: str, tmp_path
) -> None:
    """`read_text` folds the line ends of Windows into one character each, so a binding in
    a file saved there is on the line and at the column its author sees."""
    from manuscript_guard.contracts._schema import read_text

    path = tmp_path / "main.md"
    path.write_bytes(line_end.join(_PLACED).encode("utf-8"))
    assert _placed(read_text(path)) == (_BINDINGS, _MALFORMED)


@pytest.mark.parametrize("code", _NO_LINE_END, ids=lambda code: f"U+{code:04X}")
def test_only_a_line_feed_ends_a_line_for_a_binding(code: int) -> None:
    """A line is what a line feed ends, as an editor numbers them. Split the way Python
    splits lines, a form feed or a carriage return alone would start another, and every
    binding after it would be reported a line down from where it is."""
    mark = chr(code)
    good, bad = parse(f"one{mark}{{{{results.a}}}} and {{{{oops}}}}\ntwo{mark}{mark}{{{{lit.b}}}}")
    assert [(p.line, p.col) for p in good] == [(1, 5), (2, 6)]
    assert [line for _raw, _offset, line in bad] == [1]


# ------------------------------------------------------ a hint that names what you wrote


def hint_for(text: str, atom_text: str) -> str:
    from manuscript_guard.gates.numbers_said import _hint_for
    from manuscript_guard.text.masking import mask
    from manuscript_guard.text.tokens import find_atoms

    atom = next(a for a in find_atoms(text, mask(text)) if a.text == atom_text)
    return _hint_for(atom)


def test_a_date_is_told_to_bind_as_one_placeholder() -> None:
    """"Bind it with {{results.<key>}}" is true of every unbound number and useful for
    almost none of them. An author who has just written a study period does not think of a
    date as a result, and the tokenizer splits it into three atoms besides.
    """
    hint = hint_for("Reports received between 1 January 2015 and 31 December 2022.", "2015")
    assert "one placeholder" in hint
    assert "period.start" in hint


def test_a_design_parameter_is_told_where_it_comes_from() -> None:
    hint = hint_for("The risk window was 30 days after the index prescription.", "30")
    assert "design parameter" in hint
    assert "cannot drift" in hint


def test_an_ordinary_number_still_gets_the_ordinary_hint() -> None:
    hint = hint_for("The exposed arm held 412 patients.", "412")
    assert "conventions:" in hint
    assert "design parameter" not in hint


# ------------------------------------------------- one scan per document, not per atom


def test_a_list_marker_past_the_old_window_classifies() -> None:
    """`ordered-list-marker` only ever fired in the first 160 characters of a file.

    Rules were matched against a window around each atom, so `^` meant "start of this
    160-character slice" - a position 160 characters before the number, and almost never the
    start of anything. Every numbered list further down a real manuscript was reported as
    unbound numbers, by a rule that exists specifically to accept them.
    """
    from manuscript_guard.classify import UNCLASSIFIED, Classifier
    from manuscript_guard.text.masking import mask
    from manuscript_guard.text.tokens import find_atoms

    text = "# Methods\n\n" + ("filler " * 60) + "\n\n1. The first step.\n2. The second.\n"
    classifier = Classifier.load()
    scan = classifier.scan(text)
    markers = [a for a in find_atoms(text, mask(text)) if a.text in {"1.", "1", "2.", "2"}]
    assert markers, "the list markers must be atoms in the first place"
    for atom in markers:
        verdict = classifier.classify(atom, None, scan)
        assert verdict.kind != UNCLASSIFIED, f"{atom.text!r} at {atom.start} went unclassified"
        assert verdict.rule == "ordered-list-marker"


def test_the_scanned_and_unscanned_paths_agree() -> None:
    """Two code paths with different semantics is a bug this file has had several times."""
    from manuscript_guard.classify import Classifier
    from manuscript_guard.text.masking import mask
    from manuscript_guard.text.tokens import find_atoms

    text = (
        "# Methods\n\nDrugs were coded to ATC class L01XC and ICD-10 K71.0.\n"
        "Significance was set at p < 0.05, and see Table 2 for the 412 patients.\n\n"
        "1. A step.\n\n# Results\n\nThe ROR was 3.84 and the interval excluded 1.\n"
    )
    classifier = Classifier.load()
    scan = classifier.scan(text)
    for atom in find_atoms(text, mask(text)):
        with_scan = classifier.classify(atom, None, scan)
        without = classifier.classify(atom, None)
        assert with_scan == without, f"{atom.text!r} judged differently by the two paths"


def test_classifying_is_linear_in_the_number_of_atoms(assert_linear) -> None:
    """One scan of the text, not one per atom.

    Running every rule over an atom's whole line once per atom (until 469d7e8) is quadratic
    in the numbers on a paragraph written as one line, and scanning the whole text for each
    atom fails this, reading about 60 or more. What made `check` spend 30 seconds on 8,000
    numbers after that, 168,000 scans of a 320-character window (until 553f64f), was
    linear, and no ratio sees it: that is the budget's job, in
    `test_check_finishes_on_pathological_prose`. This used to assert
    `large < small * 4 + 0.5` at twice the atoms, which a quadratic classifier passes:
    twice the atoms is four times the time.
    """
    from manuscript_guard.classify import Classifier
    from manuscript_guard.text.masking import mask
    from manuscript_guard.text.tokens import find_atoms

    classifier = Classifier.load()

    def paragraph(count: int) -> tuple[str, list]:
        text = "The ratio was " + "1.0 " * count + "overall.\n"
        return text, find_atoms(text, mask(text))

    def classify(given: tuple[str, list]) -> None:
        text, atoms = given
        scan = classifier.scan(text)
        for atom in atoms:
            classifier.classify(atom, None, scan)

    assert_linear(paragraph, classify, 50, "classifying atoms")


# ------------------------------------------------------ bindings inside an HTML comment


def test_a_binding_in_a_comment_need_not_resolve() -> None:
    """Pandoc deletes an HTML comment, so what is inside one reaches no document.

    Requiring it to resolve made an ordinary editing habit fail the gate: comment out a
    draft paragraph, remove the key it quoted, and `unresolved-binding` was reported against
    text nobody will ever read.
    """
    from manuscript_guard.text.placeholders import parse

    found, malformed = parse("<!-- {{results.gone}} -->\n\nThe value is {{results.here}}.\n")
    assert [p.ref for p in found] == ["results.here"]
    assert not malformed


def test_a_comment_does_not_shift_the_line_numbers_after_it() -> None:
    """Blanked, not removed: every offset still refers to the file the author is reading."""
    from manuscript_guard.text.placeholders import parse

    found, _ = parse("<!--\na\nb\n-->\n{{results.here}}\n")
    assert [p.line for p in found] == [5]


def test_substitution_leaves_a_commented_binding_alone() -> None:
    from manuscript_guard.text.placeholders import substitute

    text = "<!-- {{results.x}} -->\n{{results.x}}\n"
    assert substitute(text, {"results.x": "42"}) == "<!-- {{results.x}} -->\n42\n"


def test_a_malformed_binding_in_a_comment_is_not_reported() -> None:
    from manuscript_guard.text.placeholders import parse

    _found, malformed = parse("<!-- {{results.}} -->\n")
    assert not malformed


def test_a_heading_in_bold_is_the_abstract_and_not_the_methods() -> None:
    """The limit DESIGN.md's Known gaps write down, as written: the Methods' title is read as
    typed, so a heading in bold is not the Methods, where a bold Results is the Results, and
    since 2026-11-27 a bold Abstract the Abstract (docx-educ-2): "**Abstract**",
    "__Abstract__", "**1. Abstract**" name it, "**Abstract** of the trial" does not."""
    from manuscript_guard.classify import is_methods
    from manuscript_guard.text.section_names import names_abstract, names_results
    from manuscript_guard.text.sections import split_sections

    titles = {word: split_sections(f"# **{word}**\n\nThe ROR was 2.1.\n")[0].title
              for word in ("Abstract", "Results", "Methods")}  # fmt: skip
    assert names_abstract(titles["Abstract"]) and names_abstract("[Abstract]{.underline}")
    for title in ("**Abstract**", "__Abstract__", "**1. Abstract**", "***Abstract:***"):
        assert names_abstract(title), title
    assert not names_abstract("**Abstract** of the trial")
    # Round 1 of #841: in bold the title names it only whole.
    assert not names_abstract("**Abstract reasoning tasks**")
    assert not names_abstract("### **Abstract reasoning tasks**".lstrip("# "))
    assert names_results(titles["Results"])
    assert not is_methods([titles["Methods"]]) and is_methods(["Methods"])


def test_a_mark_inside_a_span_is_read_as_the_heading_s_own() -> None:
    """The limit DESIGN.md's Known gaps write down, as written: a closing `#` or an
    attribute block inside a span's words is taken off as the heading's, where pandoc
    prints both as the span's text."""
    from manuscript_guard.text.sections import split_sections

    def titled(title: str) -> str:
        return split_sections(f"# {title}\n\nThe ROR was 2.1.\n")[0].title

    assert titled("[C#]{.underline}") == "C"
    assert titled("[Results {-}]{.underline}") == "Results"
