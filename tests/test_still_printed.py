"""A wording is said to be in the text already only where its old words are gone from what the text
prints, however they are typed (`still_printed`).

Each text below has the new words, and prints the old ones another way: by the page, or by the text
that a reader was sent. Said to be taken, the finding would read as settled while it stands.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from manuscript_guard.contracts import load_project
from manuscript_guard.still_printed import readings
from manuscript_guard.suggestions import Edit
from manuscript_guard.suggestions_told import Text, placed

MAIN = Path("main.md")


def asked(old: str, new: str) -> Edit:
    return Edit(1, "r", None, Path("r.yaml"), "f", "minor", "", 1, 1, old, new, "r")


STILL_PRINTED = {
    "a Greek letter in maths": (
        "The $\\alpha$-blocker group, then alpha-blockers.", "\N{GREEK SMALL LETTER ALPHA}-blocker "
        "group", "alpha-blockers"),
    "a unit in maths": (
        "A dose of 5 $\\mu$g daily, that dose.", "5 \N{MICRO SIGN}g daily", "that dose"),
    "a unit set upright": ("Take $5\\,\\mathrm{mg}$ daily, the dose.", "5 mg daily", "the dose"),
    "a sign between figures": (
        "Take $3 \\times 5$ mg, the dose.", "3 \N{MULTIPLICATION SIGN} 5 mg", "the dose"),
    "a command of TeX": ("The \\textit{P} value was low, the level.", "The P value", "the level"),
    "a sign alone": ("It was &ge; five, at least.", "\N{GREATER-THAN OR EQUAL TO}", "at least"),
    "a link by its name": (
        "It asks [the register][reg] whether it counts.", "the register whether", "it counts"),
    "an address with brackets": (
        "It asks [the register](https://e.org/A_(b)) whether it counts.", "the register whether",
        "it counts"),
    "an address over two lines": (
        "It asks [the register](https://e.org/a\n\"Its title\") whether it counts.",
        "the register whether", "it counts"),
    "words with attributes": (
        "It asks [the register]{.smallcaps} whether it counts.", "the register whether",
        "it counts"),
    "code with attributes": ("Run `lume`{.bash} once, the tool.", "Run lume once", "the tool"),
    "struck through": ("The ~~old~~ aim is this, our goal.", "old aim", "our goal"),
    "a tag over two lines": (
        "The main<span\nclass=\"a\"> aim</span> is our goal.", "main aim", "our goal"),
    "a citation in the sentence": (
        "As @doe2019 [p. 5] asks *whether* it does, the question.", "asks whether",
        "the question"),
    "a citation in braces": (
        "It asks [@{https://e.org/a}] whether, the question.", "asks whether", "the question"),
    "two notes": (
        "It asks[^a]^,^[^b] whether the question counts.", "asks whether", "the question"),
    "a link and a citation in a note": (
        "It asks^[See [a page](https://e.org/a) of [@doe; @roe], *here*.] whether the question "
        "counts.", "asks whether", "the question"),
    "an accent of its own": (
        "The *cafe\N{COMBINING ACUTE ACCENT}* noir, the drink.",
        "caf\N{LATIN SMALL LETTER E WITH ACUTE} noir", "the drink"),
    "between two signs": (
        "Values <LOD were replaced by half the limit [@doe] as usual, and those >ULOQ were left "
        "out.", "half the limit as usual", "half the limit"),
    "between two signs far apart": (
        "Values <LOD were kept.\n\nWe asked all the patients [@doe] again, and patients too.\n\n"
        "A P value >0.05 is large.", "the patients again", "patients too"),
    "over a link in a note": (
        "The code is public.^[It is in [the project repository](https://e.org/a) on GitHub.]",
        "the project repository on GitHub", "the project repository"),
    "over a link in a caption that names a work": (
        "![Study flow. Adapted from @doe2019 under a [CC BY 4.0](https://e.org/a) licence.](f.png)",
        "CC BY 4.0 licence", "CC BY 4.0"),
    "over a link in a caption by its name that names a work": (
        "![Adapted from @doe2019, [CC BY 4.0](https://e.org/a) licence.][fig]\n\n[fig]: f.png",
        "CC BY 4.0 licence", "CC BY 4.0"),
    "over a link in words with attributes that name a work": (
        "[Adapted from @doe2019 under a [CC BY 4.0](https://e.org/a) licence.]{.new}",
        "CC BY 4.0 licence", "CC BY 4.0"),
    "two citations and a note's mark": (
        "It asks [see @doe, p. 5][@roe][^a] whether, the question.", "asks whether",
        "the question"),
    "a citation before a note's mark": (
        "It asks [see @doe, p. 5][^a] whether, the question.", "asks whether", "the question"),
    "after a break in a cell": (
        "| Name | Of |\n|---|---|\n| Age<br>Mean[^a] score | the score |\n\n[^a]: A note.",
        "Mean score", "the score"),
    "within the new words, and elsewhere": (
        "The low P value is so, and a *P* value.", "P value", "low P value"),
    "with the new words in a note": (
        "*Patients*[@x], who came.^[The Patients who came were many.]", "Patients, who came",
        "Patients who came"),
}  # fmt: skip


@pytest.mark.parametrize("typed, old, new", STILL_PRINTED.values(), ids=STILL_PRINTED)
def test_words_that_print_another_way_are_not_said_to_be_taken(
    typed: str, old: str, new: str
) -> None:
    found = placed(Text({MAIN: f"# Results\n\n{typed}\n"}), asked(old, new))
    assert (found.state, found.why and found.why[0]) == ("no-place", "not-there")


TAKEN = {
    "beside what is typed otherwise": (
        "The $\\alpha$ level asks if it works.", "asks whether", "asks if"),
    "the letter written out": (
        "The alpha-blockers group.", "\N{GREEK SMALL LETTER ALPHA}-blockers", "alpha-blockers"),
    "the words apart from each other": (
        "It asks if. One asks a person whether.", "asks whether", "asks if"),
    "within the new words alone": ("The low P value is so.", "P value", "low P value"),
    "within a longer word": ("The nonadherence, once.", "adherence", "once"),
    "beside a tag and two signs": (
        "The <em>rate</em> rose [@doe], and P <0.05 or >0.1.", "level climbed", "rose"),
}  # fmt: skip


@pytest.mark.parametrize("typed, old, new", TAKEN.values(), ids=TAKEN)
def test_words_that_are_gone_are(typed: str, old: str, new: str) -> None:
    found = placed(Text({MAIN: f"# Results\n\n{typed}\n"}), asked(old, new))
    assert found.state == "reads-so"


def test_letters_that_stand_elsewhere_with_other_signs_may_be_the_words() -> None:
    """As Known gaps has it: "cases; controls" may be "cases, controls", typed another way."""
    typed = "We asked the cases; controls came later. We kept the pairs."
    found = placed(Text({MAIN: f"# Results\n\n{typed}\n"}), asked("cases, controls", "the pairs"))
    assert (found.state, found.why and found.why[0]) == ("no-place", "not-there")


@pytest.mark.parametrize("words", ["Table 2 is", "Reports by group", "Table 2. Reports"])
def test_a_table_and_its_number_are_printed_as_a_reader_was_sent_them(
    words: str, project: Path
) -> None:
    """The text a reader is sent has "Table 2" and the table where the authors typed bindings."""
    main = project / "manuscript" / "main.md"
    text = main.read_text(encoding="utf-8")
    emitted = (project / "results" / "01_disproportionality.json").read_text(encoding="utf-8")
    caption = json.loads(emitted)["tables"]["two_by_two"]["caption"]
    main.write_text(text.replace(
        "# Methods\n", "The {{ref.table.two_by_two}} is ours, and nobody else's.\n\n# Methods\n", 1,
    ), encoding="utf-8")  # fmt: skip
    words = words.replace("Reports by group", caption).replace("Reports", caption.split()[0])
    found = placed(Text.of(load_project(project)[0]), asked(words, "nobody else's"))
    assert (found.state, found.why and found.why[0]) == ("no-place", "a-value")


@pytest.mark.parametrize("sign", ["`", "[", "<", "{", "@", "![", "^[", "[a](", "\\", "<a ", "`a "])
def test_a_long_row_of_signs_is_read_in_one_go(sign: str) -> None:
    """No pattern may start again from each of them: 200,000 would not end."""
    typed, words = readings(f"It asks {sign * (200_000 // len(sign))} whether so.")
    assert typed.row.startswith("Itasks") and words.row.endswith("whetherso")


def test_a_long_character_reference_is_read_as_a_short_one_is() -> None:
    """Python refuses a number of more than 4,300 digits, where a browser reads it."""
    typed, words = readings(f"The &#{'0' * 5000}80; value was low.")
    assert typed.row == words.row == "ThePvaluewaslow"
