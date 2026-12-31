"""`respond --point`: one point of a round added, changed or taken out, and nothing else of the
round's file touched. What a claim says of the text is G13's to judge (`test_corruption.py`);
here is what is written, and what is refused before anything is."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from pathlib import Path

import pytest
import yaml

from manuscript_guard.answering.points import Edit, PointRefusedError, edited
from manuscript_guard.cli import main

TWIN = Path(__file__).parent / "data" / "latex" / "manuscript"
ROUND = """\
schema: manuscript-guard/revision/1
round: 1
journal: a journal   # as it signs itself
received_on: '2026-03-04'
submitted_files: {}
# The letter came on a Tuesday.
reviewers:
  - id: reviewer-1
    points:
      # The long one.
      - id: '1.1'
        comment: >-
          The first sentence
          is vague.
        response: ''   # to write
        # Charles has the numbers.
        changed:
          - kind: results
            name: case.n_cases
          # and the figure
          - {kind: figure, name: forest.svg}

      - id: '1.2'
        comment: "Which \\"model\\"?"
        response: |
          The one planned.

          See the plan.
  - id: reviewer-2
    points:
    - id: '2.1'
      comment: Thank you.
      response: We thank them.
"""


#: The same with no remark of the authors'.
BARE = re.sub(r"(?m)^ *# .*\n|   # .*$", "", ROUND)

#: A round whose claims are remarked on, under words laid out as a block.
REMARKED = """\
schema: manuscript-guard/revision/1
round: 1
journal: a journal
received_on: '2026-03-04'
submitted_files: {}
reviewers:
  - id: reviewer-1
    points:
      - id: '1.1'
        comment: Which model?
        response: |-
          The one planned.
          See the plan.
        changed:
          - kind: results
            name: case.n_cases
          # and the figure
          - kind: figure
            name: forest.svg
        # still to be read again
        rebutted: It was planned.
"""


def _lines(text: str) -> list[str]:
    return text.splitlines()


def _points(text: str) -> dict[str, dict]:
    return {f"{by['id']} {point['id']}": point for by in yaml.safe_load(text)["reviewers"]
            for point in by["points"]}  # fmt: skip


# --------------------------------------------------------------------------- the file's text


def test_an_answer_is_written_and_every_other_line_stays() -> None:
    said = edited(ROUND, Edit("1.1", words={"response": "How often: in one in ten."}))
    was, now = _lines(ROUND), _lines(said)
    assert len(was) == len(now)
    changed = [(old, new) for old, new in zip(was, now, strict=True) if old != new]
    assert changed == [("        response: ''   # to write",
                        "        response: 'How often: in one in ten.'   # to write")]  # fmt: skip


def test_an_answer_of_two_paragraphs_keeps_the_comment_that_stood_after_the_old_one() -> None:
    said = edited(ROUND, Edit("1.1", words={"response": "We agree.\n\nIt is one in ten."}))
    assert "# to write" in said and "# Charles has the numbers." in said
    assert _points(said)["reviewer-1 1.1"]["response"] == "We agree.\n\nIt is one in ten."


def test_a_claim_goes_after_those_the_point_makes() -> None:
    claim = {"kind": "text", "quote": "It is one in ten.", "section": "Abstract"}
    said = edited(ROUND, Edit("1.1", claims=(claim,)))
    assert _points(said)["reviewer-1 1.1"]["changed"][2] == claim
    assert [line for line in _lines(ROUND) if line not in _lines(said)] == []
    back = edited(said, Edit("1.1", without=(3,)))
    assert back == ROUND


def test_a_claim_taken_out_leaves_the_others_and_the_comments_between_them() -> None:
    said = edited(ROUND, Edit("1.1", without=(1,)))
    assert _points(said)["reviewer-1 1.1"]["changed"] == [{"kind": "figure", "name": "forest.svg"}]
    assert "          # and the figure" in _lines(said)
    none = edited(BARE, Edit("1.1", without=(1, 2)))
    assert "changed" not in _points(none)["reviewer-1 1.1"]


def test_the_last_claim_is_taken_out_and_another_added_in_one_go() -> None:
    """Both are written at the end of one line: where lines end in CRLF they ran together."""
    claim = {"kind": "text", "quote": "It is one in ten."}
    edit = Edit("1.1", claims=(claim,), without=(2,))
    said = edited(ROUND, edit)
    assert _points(said)["reviewer-1 1.1"]["changed"] == [
        {"kind": "results", "name": "case.n_cases"}, claim]  # fmt: skip
    assert edited(ROUND.replace("\n", "\r\n"), edit) == said.replace("\n", "\r\n")


def test_a_new_point_goes_after_its_reviewer_s_others_and_a_new_reviewer_after_them_all() -> None:
    more = edited(ROUND, Edit("1.3", "reviewer-1", {"comment": "And the dose?"}))
    assert list(_points(more)) == [
        "reviewer-1 1.1", "reviewer-1 1.2", "reviewer-1 1.3", "reviewer-2 2.1"]  # fmt: skip
    assert [line for line in _lines(ROUND) if line not in _lines(more)] == []
    editor = edited(ROUND, Edit("E.1", "editor", {"comment": "Shorten it."}))
    assert list(_points(editor))[-1] == "editor E.1"
    assert editor.startswith(ROUND)


def test_the_point_a_round_opens_with_gives_its_place_to_the_first_one_written() -> None:
    opened = ROUND[: ROUND.index("  - id: reviewer-1")] + (
        "- id: reviewer-1\n  points:\n  - id: '1.1'\n"
        "    comment: Quote the reviewer here, in their words.\n    response: ''\n"
    )
    said = edited(opened, Edit("E.1", "editor", {"comment": "Shorten it."}))
    assert list(_points(said)) == ["editor E.1"]


def test_a_point_taken_out_takes_its_reviewer_when_it_was_their_only_one() -> None:
    assert list(_points(edited(BARE, Edit("1.1", remove=True)))) == [
        "reviewer-1 1.2", "reviewer-2 2.1"]  # fmt: skip
    one = edited(BARE, Edit("2.1", remove=True))
    assert list(_points(one)) == ["reviewer-1 1.1", "reviewer-1 1.2"]
    with pytest.raises(PointRefusedError, match="only point"):
        edited(edited(one, Edit("1.1", remove=True)), Edit("1.2", remove=True))


def test_windows_line_ends_stay_and_so_does_a_file_with_none_after_its_last_line() -> None:
    windows = ROUND.replace("\n", "\r\n")
    edit = Edit("2.1", words={"response": "We thank them.\nWe do."})
    assert edited(windows, edit) == edited(ROUND, edit).replace("\n", "\r\n")
    # One line ends otherwise, as two editors leave a file: the others keep theirs.
    mixed = windows.replace("a journal   # as it signs itself\r\n", "a journal\n")
    said = edited(mixed, Edit("2.1", words={"response": "We do."}))
    assert said == mixed.replace("We thank them.", "We do.")
    bare = edited(ROUND.rstrip("\n"), Edit("2.2", "reviewer-2", {"comment": "More."}))
    assert _points(bare)["reviewer-2 2.1"] == _points(ROUND)["reviewer-2 2.1"]


@pytest.mark.parametrize(("edit", "why"), [
    (Edit("9.9"), "no point 9.9"),
    (Edit("9.9", words={"comment": "What they wrote."}), "--reviewer"),
    (Edit("9.9", "reviewer-1", {"response": "An answer."}), "the comment"),
    (Edit("9.9", "Reviewer 1", {"comment": "What they wrote."}), "small letters"),
    (Edit("1.1", words={"comment": " "}), "not empty"),
    (Edit("1.1", without=(3,)), "claims 2 changes"),
    (Edit("2.1", without=(1,)), "claims 0 changes"),
])  # fmt: skip
def test_what_a_point_cannot_be_is_refused(edit: Edit, why: str) -> None:
    with pytest.raises(PointRefusedError, match=why):
        edited(ROUND, edit)


@pytest.mark.parametrize(("was", "now", "why"), [
    ("      response: We thank them.", "      response: &thanks We thank them.", "an anchor"),
    ("      response: We thank them.",
     "      response: We thank them.\n      response: Again.", "written twice"),
    ("    - id: '2.1'\n      comment: Thank you.\n      response: We thank them.",
     "    - {id: '2.1', comment: Thank you., response: We thank them.}", "between braces"),
])  # fmt: skip
def test_a_file_an_edit_could_change_elsewhere_is_refused(was: str, now: str, why: str) -> None:
    assert ROUND.count(was) == 1
    with pytest.raises(PointRefusedError, match=why):
        edited(ROUND.replace(was, now), Edit("2.1", words={"response": "We do."}))


@pytest.mark.parametrize("laid", [
    "      response: |  # Charles to check\n        We thank them.",
    "      response: >-   # Charles to check\n        We thank\n        them.",
    "      response:  # Charles to check\n        We thank them.",
    "      response:\n        # Charles to check\n        We thank them.",
    "      response:\n        # Charles to check\n        |\n        We thank them.",
])  # fmt: skip
def test_a_comment_among_the_words_to_replace_is_not_dropped_with_them(laid: str) -> None:
    text = ROUND.replace("      response: We thank them.", laid)
    assert _points(text)["reviewer-2 2.1"]["response"].strip() == "We thank them."
    line = text[: text.index("# Charles to check")].count("\n") + 1
    with pytest.raises(PointRefusedError, match=f"comment on line {line} "):
        edited(text, Edit("2.1", words={"response": "We do."}))


def test_a_comment_in_a_list_between_brackets_is_not_dropped_with_it() -> None:
    claim = {"kind": "text", "quote": "It is one in ten."}
    listed = ("      changed: [{kind: figure, name: 'a#1.svg'},  # the new one\n"
              "                {kind: figure, name: b.svg}]\n")  # fmt: skip
    text = ROUND + listed
    with pytest.raises(PointRefusedError, match="comment on line"):
        edited(text, Edit("2.1", claims=(claim,)))
    # A `#` of the words' own is no comment.
    said = edited(text.replace("  # the new one", ""), Edit("2.1", claims=(claim,)))
    assert _points(said)["reviewer-2 2.1"]["changed"][2] == claim
    own = ROUND.replace("We thank them.", "'We thank them #1.'  # to read again")
    kept = edited(own, Edit("2.1", words={"response": "We do."}))
    assert kept == ROUND.replace("We thank them.", "We do.  # to read again")


def test_a_comment_is_of_the_line_it_stands_on() -> None:
    claim = {"kind": "text", "quote": "It is one in ten."}
    last = "            name: forest.svg"
    under = edited(REMARKED.replace(last, last + "\n            # in colour"),
                   Edit("1.1", claims=(claim,)))  # fmt: skip
    assert "            quote: It is one in ten.\n            # in colour\n" in under
    deeper = ROUND.replace("''   # to write\n        # Charles", "''\n          # Charles")
    assert "''\n          # Charles" in deeper
    with pytest.raises(PointRefusedError, match="by hand"):
        edited(deeper, Edit("1.1", words={"response": "We agree.\n\nIt is one in ten."}))


def test_a_comment_in_the_point_a_round_opens_with_is_not_dropped_with_it() -> None:
    opened = ROUND[: ROUND.index("  - id: reviewer-1")] + (
        "- id: reviewer-1\n  points:\n  - id: '1.1'\n    # Charles has the letter.\n"
        "    comment: Quote the reviewer here, in their words.\n    response: ''\n"
    )
    with pytest.raises(PointRefusedError, match="comment on line"):
        edited(opened, Edit("E.1", "editor", {"comment": "Shorten it."}))


def test_two_points_of_one_name_are_told_apart_by_their_reviewer() -> None:
    twice = ROUND.replace("'2.1'", "'1.1'")
    with pytest.raises(PointRefusedError, match="reviewer-1, reviewer-2"):
        edited(twice, Edit("1.1", words={"response": "We do."}))
    said = edited(twice, Edit("1.1", "reviewer-2", {"response": "We do."}))
    assert said == twice.replace("We thank them.", "We do.")


# ------------------------------------------------------------------------------- the command


@pytest.fixture
def opened(project: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    """The example with a round open and its first sentence revised since."""
    assert main(["respond", str(project), "--open"]) == 0
    path = project / "manuscript" / "main.md"
    text = path.read_text(encoding="utf-8")
    assert text.count("a common reason") == 1
    path.write_text(text.replace("a common reason", "a frequent reason"), encoding="utf-8")
    capsys.readouterr()
    return project


def _note(project: Path) -> Path:
    return project / "revision" / "round-1.yaml"


def _asked(project: Path, *given: str) -> int:
    return main(["respond", str(project), "--point", *given])


ANSWERED = ("1.1", "--reviewer", "reviewer-1", "--comment", "Say how often.",
            "--response", "We now do.")  # fmt: skip


def test_a_point_is_answered_with_what_the_text_now_reads(
    opened: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    before = _note(opened).read_text(encoding="utf-8")
    assert _asked(opened, *ANSWERED, "--reads", "a frequent reason") == 0
    point = _points(_note(opened).read_text(encoding="utf-8"))["reviewer-1 1.1"]
    assert point["changed"] == [{
        "kind": "text",
        "quote": "Drug-induced hepatic injury is a frequent reason for regulatory action.",
        "section": "Abstract",
    }]  # fmt: skip
    kept = before[: before.index("reviewers:")]
    assert _note(opened).read_text(encoding="utf-8").startswith(kept)
    capsys.readouterr()
    assert main(["respond", str(opened), "--submission"]) == 0


def test_json_gives_the_rounds_as_they_then_stand(
    opened: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _asked(opened, *ANSWERED, "--reads", "a frequent reason", "--json") == 0
    said = json.loads(capsys.readouterr().out)
    assert said["ok"] and said["counts"]["answered"] == 1
    assert said["rounds"][0]["digest"] == hashlib.sha256(_note(opened).read_bytes()).hexdigest()


def test_a_claim_that_does_not_hold_is_written_and_said_to_be_refused(
    opened: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The command decides nothing: G13 says that these words were sent already."""
    assert _asked(opened, *ANSWERED, "--reads", "Disproportionality analysis of") == 0
    assert "already read it" in capsys.readouterr().out
    assert main(["respond", str(opened), "--submission"]) == 1


@pytest.mark.parametrize(("text", "words", "quoted"), [
    # An abbreviation or an initial may end a sentence for G13, which then refuses no honest
    # quote. What is written to be sent is not cut there.
    ("It was read by J. Smith and us. It rose.", "read by", ["It was read by J. Smith and us."]),
    ("As we feared: the rate rose. It fell.", "rate rose", ["As we feared: the rate rose."]),
    ("We gave vitamin D. The rate rose. It fell.", "gave", ["We gave vitamin D. The rate rose."]),
    # What is typed before the words and does not print with them.
    ("**Results:** The rate rose. It fell.", "rate rose", ["The rate rose."]),
    ("Table: Rates by group.\n\nText.", "Rates", ["Rates by group."]),
    ("## The model {#model}\nWe fitted it.\n", "model", ["The model"]),
    ('---\ntitle: "A rate that rose"\nlang: en\n---\n\nText.\n', "rate that", ["A rate that rose"]),
    # The marks round a value are YAML's, also where only its first or its last sentence is
    # quoted; a mark a value has of its own stays.
    ('---\nabstract: "**Aim** One rose. Two fell."\n---\n\nText.\n', "One rose", ["One rose."]),
    ("---\nabstract: 'One rose. Two fell.' # kept\n---\n\nText.\n", "Two", ["Two fell."]),
    ("---\nabstract: >\n  **Aim** One rose.\n---\n\nText.\n", "One", ["One rose."]),
    ("---\ntitle: The rate of the wards'\n---\n\nText.\n", "rate", ["The rate of the wards'"]),
    ("**Methods**\\\nWe used one model. It ran.\n", "one model", ["We used one model."]),
    ("![Flow of patients.](flow.png){width=80%}\n", "patients", ["Flow of patients."]),
    ("It rose.^[See the supplement.] It fell.", "supplement", ["See the supplement."]),
    ("It rose.^[See the supplement] It fell.", "fell", ["It fell."]),
    # A note in the midst of its sentence parts nothing of it, whatever stops the note holds.
    ("The rate^[Of them all.] rose here. It fell.", "rose here",
     ["The rate^[Of them all.] rose here."]),
    ("The rate rose^[See S1] in all. It fell.", "The rate", ["The rate rose^[See S1] in all."]),
    ("The rate^[Of them all.] rose here. It fell.", "them all", ["Of them all."]),
    # A label in bold is not said with its sentence; words in italics may be a name's.
    ("It fell. **Methods** We used one model.", "one model", ["We used one model."]),
    ("*Escherichia coli* K12 was not found.", "was not",
     ["Escherichia coli K12 was not found."]),
    # A citation is a part of its sentence.
    ("This agrees with @smith2020. It fell.", "agrees", ["This agrees with @smith2020."]),
    ("This agrees [@smith2020]. It fell.", "agrees", ["This agrees [@smith2020]."]),
    # A paragraph, an item and a cell each by itself, and all of what a cell holds.
    ("It rose. It fell.\n\nIt rose again. End.", "fell. It rose", ["It fell.", "It rose again."]),
    ("- first item\n- second item\n", "first", ["first item"]),
    ("| Cases (%) | 12 |\n|---|---|\n| Few | 13 |\n", "Cases", ["Cases (%)"]),
    # What is typed as no word and prints with its sentence, where the sentence opens or ends on
    # it: a value, a unit, an isotope, a citation, a link's address. A marker of a step prints
    # nothing, and a raised number after a stop is a citation of the sentence before.
    ("The ratio was {{results.a}} (95% CI {{results.b}} to {{results.c}}). It fell.", "ratio",
     ["The ratio was {{results.a}} (95% CI {{results.b}} to {{results.c}})."]),
    ("It fell. {{results.n}} patients were included.", "included",
     ["{{results.n}} patients were included."]),
    ("**Results** {{results.n}} women fell. It rose.", "women", ["{{results.n}} women fell."]),
    ("**{{results.a}}** (95% CI 1.2 to 1.9) was the ratio.", "ratio",
     ["{{results.a}} (95% CI 1.2 to 1.9) was the ratio."]),
    ("We fitted it.{{method.fit}} The rate rose. It fell.", "rose", ["The rate rose."]),
    ("The index was 25 kg/m^2^. It fell.", "index", ["The index was 25 kg/m^2^."]),
    ("The area was {{results.a}}^2^. It fell.", "area", ["The area was {{results.a}}^2^."]),
    ("| BMI, kg/m\N{SUPERSCRIPT TWO} | 25 |\n|---|---|\n| Few | 13 |\n", "BMI",
     ["BMI, kg/m\N{SUPERSCRIPT TWO}"]),
    ("It fell.^1,2^ ^18^F-FDG uptake rose.", "uptake", ["^18^F-FDG uptake rose."]),
    ("It fell.^1,2^ The rate rose.", "rose", ["The rate rose."]),
    ("This agrees with [1]. It fell.", "agrees", ["This agrees with [1]."]),
    ("It fell. @smith2020 found that rates rose.", "rates", ["@smith2020 found that rates rose."]),
    ("It fell.[see @smith2020, p. 3] The rate rose.", "rose", ["The rate rose."]),
    ("![Adapted from @smith2020.](flow.png)\n", "Adapted", ["Adapted from @smith2020."]),
    ("The data are at [the site](https://example.org/a). It fell.", "data",
     ["The data are at [the site](https://example.org/a)."]),
    # So do a raised figure with its sign, or after a mark, and an address however it is typed.
    ("Uptake was 3 mL\N{DOT OPERATOR}kg\N{SUPERSCRIPT MINUS}\N{SUPERSCRIPT ONE}. It fell.",
     "Uptake", ["Uptake was 3 mL\N{DOT OPERATOR}kg\N{SUPERSCRIPT MINUS}\N{SUPERSCRIPT ONE}."]),
    ("We measured it with *I*^2^. It fell.", "measured", ["We measured it with I^2^."]),
    ("It rose by 3 events (per year)^2^. It fell.", "rose",
     ["It rose by 3 events (per year)^2^."]),
    ("The data are at [the\nsite](https://example.org/a). It fell.", "data",
     ["The data are at [the site](https://example.org/a)."]),
    ("Write to <jane@example.org>. It fell.", "Write", ["Write to <jane@example.org>."]),
    ("It fell. <jane@example.org> has the data.", "has", ["<jane@example.org> has the data."]),
    # Two raised figures after a stop, or a range of them, are a citation as one is.
    ("It fell.\N{SUPERSCRIPT ONE}\N{SUPERSCRIPT TWO} The rate rose.", "rose",
     ["The rate rose."]),
    ("It fell.\N{SUPERSCRIPT ONE}\N{SUPERSCRIPT MINUS}\N{SUPERSCRIPT THREE}\N{SUPERSCRIPT FOUR} "
     "The rate rose.", "rose", ["The rate rose."]),
    # What prints nothing is left: a note's mark, a tag closed that opened before the words, a
    # remark of the front matter, the marks that close a heading.
    ("The rate rose[^1]. It fell.\n\n[^1]: Of all.\n", "rose", ["The rate rose"]),
    ("<span>The rate rose</span>\n\nIt fell.\n", "rose", ["The rate rose"]),
    ("The rate <b>rose</b>. It fell.", "rate", ["The rate <b>rose</b>."]),
    ("It fell. <i>The rate</i> rose.", "rose", ["<i>The rate</i> rose."]),
    ("It fell. <b>Methods</b> The rate rose.", "rose", ["The rate rose."]),
    ("![The rate rose](flow.png){width=80%}\n", "rose", ["The rate rose"]),
    # The braces of a formula are no attribute, and the bracket of an interval closes nothing.
    ("The cells were CD4$^{+}$. It fell.", "cells", ["The cells were CD4$^{+}$."]),
    ("We gave Na$^{+}$ and HCO$_3^{-}$. It fell.", "gave", ["We gave Na$^{+}$ and HCO$_3^{-}$."]),
    ("The cells were CD4^{+}. It fell.", "cells", ["The cells were CD4^{+}."]),
    ("It was $\\sqrt[3]{x}$. It fell.", "was", ["It was $\\sqrt[3]{x}$."]),
    ("It was $\\frac {1} {2}$. It fell.", "was", ["It was $\\frac {1} {2}$."]),
    ("It is the set {a, b}. It fell.", "the set", ["It is the set {a, b}."]),
    ("Scores were coded {-1, 0, 1}. It fell.", "coded", ["Scores were coded {-1, 0, 1}."]),
    ("It was $10^ {-3}$ here. It fell.", "was", ["It was $10^ {-3}$ here."]),
    # An attribute may stand against its word, and holds several.
    ("## The rate rose{#sec:rate}\n\nIt fell.\n", "rose", ["The rate rose"]),
    ("## The rate rose{-}\n\nIt fell.\n", "rose", ["The rate rose"]),
    ("## The rate rose {- #sec:rate .wide key=\"a, b\"}\n\nIt fell.\n", "rose", ["The rate rose"]),
    ("The model was $$y = ax$${#eq:model}\n", "model was", ["The model was $$y = ax$$"]),
    ("Ages were cut at (18, 65]. It fell.", "Ages", ["Ages were cut at (18, 65]."]),
    ("![Rates in ages (18, 65\\] by sex](flow.png)\n", "sex", ["Rates in ages (18, 65\\] by sex"]),
    ("![The rate rose]\n\n[The rate rose]: flow.png\n", "rose", ["The rate rose"]),
    ("| Age | N |\n| --- | --- |\n| [0, 18) | 4 |\n| (18, 65][^a] | 12 |\n", "65", ["(18, 65]"]),
    ("Ages were [0, 18). Others were (18, 65]. It fell.", "Others", ["Others were (18, 65]."]),
    ("## Ages (18, 65]\n\nIt fell.\n", "Ages", ["Ages (18, 65]"]),
    ("| Age | N |\n| --- | --- |\n| (18, 65] | 12 |\n", "18", ["(18, 65]"]),
    ("It rose^[As the note says] in all. It fell.", "note", ["As the note says"]),
    ("It rose.^[It was so. As the note says.] It fell.", "note", ["As the note says."]),
    ("[It fell. The rate rose]{.mark}. It ran.", "rate", ["The rate rose"]),
    ("It fell.\N{SUPERSCRIPT ONE}\N{SUPERSCRIPT ZERO}\N{EN DASH}\N{SUPERSCRIPT ONE}"
     "\N{SUPERSCRIPT TWO} The rate rose. It ran.", "rose", ["The rate rose."]),
    ('They said "it fell."\N{SUPERSCRIPT ONE}\N{SUPERSCRIPT TWO} The rate rose. It ran.', "rose",
     ["The rate rose."]),
    ("---\ntitle: The rate rose in C# code # to be read again\n---\n\nText.\n", "rose",
     ["The rate rose in C# code"]),
    ('---\ntitle: "The rate rose" # to be read again\n---\n\nText.\n', "rose", ["The rate rose"]),
    ("## The rate rose ##\n\nIt fell.\n", "rose", ["The rate rose"]),
    # No plain word in small letters opens a sentence: a quote is one too long, and not cut.
    ("Covariates (age, sex, etc.) were adjusted for. It fell.", "adjusted",
     ["Covariates (age, sex, etc.) were adjusted for."]),
    ("The std. error rose in France. It fell.", "error", ["The std. error rose in France."]),
    ("They asked \"Why?\" and left. It fell.", "left", ['They asked "Why?" and left.']),
    ("Les chutes, etc. \N{LATIN SMALL LETTER E WITH ACUTE}taient rares. Il court.", "rares",
     ["Les chutes, etc. \N{LATIN SMALL LETTER E WITH ACUTE}taient rares."]),
    ("It fell. *p* was 0.03.", "was", ["p was 0.03."]),
    ("It fell. mRNA rose.", "rose", ["mRNA rose."]),
    ("It fell. p-Tau rose.", "rose", ["p-Tau rose."]),
    # The stop of a title, of a place's name or of a month.
    ("Patients at St. Mary's Hospital were enrolled. It fell.", "enrolled",
     ["Patients at St. Mary's Hospital were enrolled."]),
    ("We asked Dr. Smith and Prof. Lee. It fell.", "asked", ["We asked Dr. Smith and Prof. Lee."]),
    ("It ran to Dec. 2021 here. It fell.", "ran", ["It ran to Dec. 2021 here."]),
])  # fmt: skip
def test_words_are_quoted_with_the_whole_they_stand_in(
    text: str, words: str, quoted: list[str]
) -> None:
    from manuscript_guard.gates.revision import as_quoted, part_of, places_of
    from manuscript_guard.gates.whole import laid, wholes

    view = laid(text)
    start, end = next(places_of(as_quoted(words), view.text))
    found = [quote for _at, quote in wholes(text, view.places[start], view.places[end - 1] + 1)]
    assert found == quoted
    filled = [re.sub(r"\{\{results\.\w+\}\}", "12", one) for one in (text, *found)]
    assert all(part_of(quote, filled[:1]) is None for quote in filled[1:])


@pytest.mark.parametrize(("text", "words", "quoted"), [
    ("The study ended in Dec. The rate rose. It fell.", "rate",
     "The study ended in Dec. The rate rose."),
    ("It fell. tau levels rose.", "tau", "It fell. tau levels rose."),
    ("It fell. \N{GREATER-THAN OR EQUAL TO} 3 drugs were given.", "drugs", "3 drugs were given."),
    ("The rate rose[^1] [@smith2020]. It fell.", "rate", "The rate rose"),
    ("It fell. <b><i>The rate</i></b> rose.", "rose", "<i>The rate</i></b> rose."),
    ('## Results <a id="res"></a>\n\nIt fell.\n', "Results", 'Results <a id="res"></a>'),
    ("[It fell. The rate rose](https://example.org/a). It ran.", "rate",
     "The rate rose](https://example.org/a)."),
    ("![The rate rose][flow]\n\n[flow]: flow.png\n", "rose", "The rate rose][flow]"),
    ("The count^[Ages were (18, 65\\]. The rate rose] was low.", "rate", "The rate rose] was low."),
    ("[It fell. The rate rose.] It ran.", "rate", "The rate rose.]"),
    ("It fell. <b>Group</b> 3 rose.", "rose", "3 rose."),
    ("We fitted it{{ method.fit }}. It fell.", "fitted", "We fitted it{{ method.fit }}."),
    ("---\nabstract: |\n  Methods: Item #3 of the scale was dropped.\n---\n\nText.\n", "dropped",
     "#3 of the scale was dropped."),
    ("It is on [the site](https://example.org/a){target=_blank}. It fell.", "It is on",
     "It is on [the site](https://example.org/a){target=_blank}."),
])  # fmt: skip
def test_what_a_claim_holds_too_much_or_too_little_of(text: str, words: str, quoted: str) -> None:
    from manuscript_guard.gates.revision import as_quoted, places_of
    from manuscript_guard.gates.whole import laid, wholes

    view = laid(text)
    start, end = next(places_of(as_quoted(words), view.text))
    ((_first, quote),) = wholes(text, view.places[start], view.places[end - 1] + 1)
    assert quote == quoted


def test_the_title_of_a_supplement_is_quoted_with_its_key() -> None:
    from manuscript_guard.gates.whole import wholes

    text = '# Results\n\nIt rose.\n\n---\ntitle: "Extra tables"\n---\n\n# More\n\nIt fell.\n'
    ((_at, quote),) = wholes(text, text.index("Extra"), text.index("Extra") + 5)
    assert quote == 'title: "Extra tables"'


def test_a_value_is_quoted_as_its_binding_whether_its_words_are_given_typed_or_printed(
    opened: Path,
) -> None:
    from manuscript_guard.contracts import load_project
    from manuscript_guard.gates.revision import displays

    cases = displays(load_project(opened)[0])["results.case.n_cases"]
    for reads in (f"{cases} described", "{{results.case.n_cases}} described"):
        assert _asked(opened, *ANSWERED, "--reads", reads) == 0
    claims = _points(_note(opened).read_text(encoding="utf-8"))["reviewer-1 1.1"]["changed"]
    assert len(claims) == 2 and claims[0] == claims[1]
    assert "{{results.case.n_cases}} described" in claims[0]["quote"]


def test_words_in_two_places_are_refused_until_one_is_named(
    opened: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    before = _note(opened).read_bytes()
    words = ("--reads", "reports of hepatic injury")
    assert _asked(opened, *ANSWERED, *words) == 2
    said = capsys.readouterr().err
    assert "2 places" in said and _note(opened).read_bytes() == before
    where = said.split("--at ")[1].split("`")[0]
    assert _asked(opened, *ANSWERED, *words, "--at", where) == 0
    line = int(where.rpartition(":")[2])
    text = (opened / "manuscript" / "main.md").read_text(encoding="utf-8").splitlines()
    assert "reports of hepatic injury" in " ".join(text[line - 1 : line + 1])


def test_words_the_text_does_not_read_are_refused(
    opened: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    before = _note(opened).read_bytes()
    assert _asked(opened, *ANSWERED, "--reads", "a common reason") == 2
    assert "does not read these words now" in capsys.readouterr().err
    assert _asked(opened, *ANSWERED, "--reads", "...") == 2
    assert _note(opened).read_bytes() == before


def test_a_file_changed_since_it_was_read_is_left_as_it_is(
    opened: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    digest = hashlib.sha256(_note(opened).read_bytes()).hexdigest()
    assert _asked(opened, *ANSWERED, "--digest", digest) == 0
    before = _note(opened).read_bytes()
    assert _asked(opened, "1.1", "--response", "Later words.", "--digest", digest) == 2
    assert "has changed since it was read" in capsys.readouterr().err
    assert _note(opened).read_bytes() == before


def test_the_round_is_the_last_one_unless_another_is_named(
    opened: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["respond", str(opened), "--open"]) == 0
    first = _note(opened).read_bytes()
    assert _asked(opened, *ANSWERED) == 0
    second = opened / "revision" / "round-2.yaml"
    assert "We now do." in second.read_text(encoding="utf-8")
    assert _note(opened).read_bytes() == first
    assert _asked(opened, *ANSWERED, "--round", "1") == 0
    assert _note(opened).read_bytes() != first
    assert _asked(opened, *ANSWERED, "--round", "7") == 2
    assert "no round 7" in capsys.readouterr().err


def test_a_note_saved_with_a_byte_order_mark_keeps_it(opened: Path) -> None:
    mark = b"\xef\xbb\xbf"
    _note(opened).write_bytes(mark + _note(opened).read_bytes())
    assert _asked(opened, *ANSWERED) == 0
    assert _note(opened).read_bytes().startswith(mark + b"schema:")


def test_a_file_that_is_no_round_is_not_written(
    opened: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    for text in ("reviewers: [", "schema: manuscript-guard/revision/1\n"):
        _note(opened).write_text(text, encoding="utf-8")
        assert _asked(opened, *ANSWERED) == 2
        assert "round-1.yaml" in capsys.readouterr().err
        assert _note(opened).read_text(encoding="utf-8") == text


@pytest.mark.parametrize(("given", "why"), [
    (("--response", "Words."), "goes with --point"),
    (("--point", "1.1"), "say what to do with it"),
    (("--point", "1.1", "--open", "--response", "Words."), "does not go with --open"),
    (("--point", "1.1", "--word", "--response", "Words."), "or --word"),
    (("--point", "1.1", "--remove", "--response", "Words."), "goes with none"),
    (("--point", "1.1", "--note", "Words."), "--reads or --changed"),
    (("--point", "1.1", "--at", "main.md:3", "--response", "Words."), "--reads"),
    (("--point", "1.1", "--reads", "Words.", "--at", "main.md"), "a file and a line"),
    (("--letter", "letter.txt", "--point", "1.1", "--response", "Words."), "without --point"),
    (("--letter", "letter.txt", "--response", "Words."), "goes with --point"),
])  # fmt: skip
def test_options_that_do_not_go_together_are_refused(
    tmp_path: Path, given: tuple[str, ...], why: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["respond", str(tmp_path), *given]) == 2
    assert why in capsys.readouterr().err


def test_a_latex_paper_s_words_are_taken_as_typed_or_as_printed(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = project / "manuscript"
    shutil.rmtree(folder)
    shutil.copytree(TWIN, folder)
    assert main(["respond", str(project), "--open"]) == 0
    path = folder / "main.tex"
    text = path.read_text(encoding="utf-8")
    new = "The rate was \\emph{twice} that of others~\\cite{fictionalClassSignal2019}, as planned."
    at = text.index("\\section{Discussion}") + len("\\section{Discussion}")
    path.write_text(text[:at] + f"\n{new}\n\n" + text[at:], encoding="utf-8")
    line = path.read_text(encoding="utf-8")[: at + 1].count("\n") + 1
    capsys.readouterr()
    quotes = []
    for number, reads in enumerate(("\\emph{twice} that of others", "twice that of"), 1):
        assert _asked(project, f"1.{number}", "--reviewer", "reviewer-1", "--comment", "Say it.",
                      "--response", "We do.", "--reads", reads,
                      "--at", f"manuscript/main.tex:{line}") == 0  # fmt: skip
        claim, = _points(_note(project).read_text(encoding="utf-8"))[
            f"reviewer-1 1.{number}"]["changed"]  # fmt: skip
        assert claim["section"] == "Discussion"
        quotes.append(claim["quote"])
    assert quotes[0] == quotes[1] and "as planned." in quotes[0] and "\\" not in quotes[0]
    assert main(["respond", str(project), "--submission"]) == 0


def test_a_sentence_with_a_cross_reference_is_claimed_with_its_number_as_printed(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Only the compiled paper has the number. A character that prints as nothing stood for it in
    the claim, and went to the journal."""
    folder = project / "manuscript"
    shutil.rmtree(folder)
    shutil.copytree(TWIN, folder)
    assert main(["respond", str(project), "--open"]) == 0
    path = folder / "main.tex"
    head, mark, rest = path.read_text(encoding="utf-8").partition("\\section{Discussion}")
    new = "\n\nThe new rates are all in Table~\\ref{tab:new}, by year.\n\n"
    path.write_text(head + mark + new + rest, encoding="utf-8")
    before = _note(project).read_bytes()
    capsys.readouterr()
    assert _asked(project, *ANSWERED, "--reads", "The new rates are") == 2
    assert "cross-reference" in capsys.readouterr().err and _note(project).read_bytes() == before
    whole = "The new rates are all in Table 3, by year."
    assert _asked(project, *ANSWERED, "--reads", whole) == 0
    claim, = _points(_note(project).read_text(encoding="utf-8"))["reviewer-1 1.1"]["changed"]
    assert claim == {"kind": "text", "quote": whole, "section": "Discussion"}
    assert main(["respond", str(project), "--submission"]) == 0


@pytest.mark.parametrize(("typed", "part", "printed", "quoted"), [
    # The reference at either end of its sentence is a part of it.
    ("\\autoref{tab:new} shows the new rates.", "shows the new rates.",
     "Table 3 shows the new rates.", None),
    ("The new rates are in Table~\\ref{tab:new}.", "The new rates are in Table",
     "The new rates are in Table 3.", None),
    ("See (\\ref{eq:a}) and Figures~\\ref{fig:a} and~\\ref{fig:b} here.", "See (2) and Figures",
     "See (2) and Figures 1 and S2 here.", None),
    # The sentence is given as it prints, its values too, which stay bound in the claim.
    ("\\mg{results.case.n_cases} new cases (Table~\\ref{tab:new}).", "new cases",
     "VALUE new cases (Table 3).", "{{results.case.n_cases}} new cases (Table 3)."),
])  # fmt: skip
def test_a_cross_reference_is_never_left_out_of_a_claim(
    project: Path, capsys: pytest.CaptureFixture[str], typed: str, part: str, printed: str,
    quoted: str | None,
) -> None:  # fmt: skip
    from manuscript_guard.contracts import load_project
    from manuscript_guard.gates.revision import displays

    folder = project / "manuscript"
    shutil.rmtree(folder)
    shutil.copytree(TWIN, folder)
    assert main(["respond", str(project), "--open"]) == 0
    path = folder / "main.tex"
    head, mark, rest = path.read_text(encoding="utf-8").partition("\\section{Discussion}")
    path.write_text(f"{head}{mark}\n\n{typed}\n\n{rest}", encoding="utf-8")
    before = _note(project).read_bytes()
    value = displays(load_project(project)[0])["results.case.n_cases"]
    printed = printed.replace("VALUE", value)
    capsys.readouterr()
    assert _asked(project, *ANSWERED, "--reads", part) == 2
    # What to give is shown, with dots for each number.
    dots = re.sub(r"(?:(?<=\()|(?<=and )|(?<=Table )|(?<=Figures )|^Table )[1-3S]+(?=\W)",
                  "\N{HORIZONTAL ELLIPSIS}", printed)  # fmt: skip
    assert dots in " ".join(capsys.readouterr().err.split())
    assert _note(project).read_bytes() == before
    assert _asked(project, *ANSWERED, "--reads", printed) == 0
    claim, = _points(_note(project).read_text(encoding="utf-8"))["reviewer-1 1.1"]["changed"]
    assert claim["quote"] == (quoted or printed)
    assert main(["respond", str(project), "--submission"]) == 0


@pytest.mark.parametrize("edits", ([(2,), (1,)], [(1,), (1,)], [(1, 2)]))
def test_a_remark_among_the_claims_is_not_taken_out_with_the_last_of_them(
    edits: list[tuple],
) -> None:
    """One claim taken out leaves the remark above it. Once the last goes too, a remark left where
    it was would be read as a line of the response, which ends on a block of words, and taken out
    it was lost in silence."""
    *first, last = edits
    text = REMARKED
    for without in first:
        text = edited(text, Edit("1.1", without=without))
    line = text[: text.index("# and the figure")].count("\n") + 1
    with pytest.raises(PointRefusedError, match=f"a comment on line {line} of the file"):
        edited(text, Edit("1.1", without=last))
    text = edited(text.replace("          # and the figure\n", ""), Edit("1.1", without=last))
    point = yaml.safe_load(text)["reviewers"][0]["points"][0]
    assert "changed" not in point and point["response"] == "The one planned.\nSee the plan."
    assert "        # still to be read again\n" in text


REBUTTED = "        rebutted: It was planned.\n"
CLAIMED = "          - kind: figure\n            name: forest.svg\n"


@pytest.mark.parametrize(("held", "laid", "edit"), [
    (REBUTTED, "        rebutted: It was planned.  # Ada\n", Edit("1.1", words={"rebutted": ""})),
    (REBUTTED, REBUTTED + "          # Ada\n", Edit("1.1", words={"rebutted": ""})),
    (REBUTTED, "        rebutted: >-  # Ada\n          It was planned.\n",
     Edit("1.1", words={"rebutted": ""})),
    (CLAIMED, CLAIMED.replace(".svg", ".svg  # Ada"), Edit("1.1", without=(2,))),
    (CLAIMED, CLAIMED.replace("figure\n", "figure\n            # Ada\n"),
     Edit("1.1", without=(2,))),
    (CLAIMED, CLAIMED.replace(".svg", ".svg  # Ada"), Edit("1.1", without=(1, 2))),
    (CLAIMED, CLAIMED.replace(".svg", ".svg  # Ada"), Edit("1.2", remove=True)),
    ("  - id: reviewer-1\n", "  - id: reviewer-1  # Ada\n", Edit("1.2", remove=True)),
], ids=["beside", "under", "before-the-words", "beside-a-claim", "in-a-claim", "with-all-claims",
        "in-the-point", "beside-the-reviewer"])  # fmt: skip
def test_a_remark_is_not_taken_out_with_what_it_stands_with(
    held: str, laid: str, edit: Edit
) -> None:
    """Each went with the words it stood with, and nothing said so. Moved above them, it stays."""
    alone = edit.remove and "reviewer" in held
    text = re.sub(r"(?m)^ *# .*\n", "", REMARKED).replace(held, laid)
    other = "      - id: '1.0'\n        comment: Thank you.\n        response: ''\n"
    if edit.remove:
        text = text.replace("'1.1'", "'1.2'") + (
            f"  - id: reviewer-2\n    points:\n{other}" if alone else other)  # fmt: skip
    line = text[: text.index("# Ada")].count("\n") + 1
    with pytest.raises(PointRefusedError, match=f"a comment on line {line} of the file"):
        edited(text, edit)
    bare = text.replace(laid, held)
    above = bare.replace("reviewers:\n", "# Ada\nreviewers:\n")
    assert edited(above, edit) == edited(bare, edit).replace(
        "reviewers:\n", "# Ada\nreviewers:\n")  # fmt: skip


def test_the_line_named_is_the_file_s_whatever_was_to_change_above_it() -> None:
    """The words are replaced one key after the other, and a longer comment moved the rest."""
    text = ROUND.replace("      response: We thank them.",
                         "      response: |  # Ada\n        We thank them.")  # fmt: skip
    line = text[: text.index("# Ada")].count("\n") + 1
    longer = {"comment": "Thank you.\n\nIt is clear.", "response": "We thank them both."}
    with pytest.raises(PointRefusedError, match=f"a comment on line {line} of the file"):
        edited(text, Edit("2.1", words=longer))


BESIDE = ROUND.replace("response: We thank them.", "response: We thank them.  # Ada")


def test_a_remark_beside_an_empty_reason_is_not_taken_out_with_it() -> None:
    """The words asked for are the ones there, and the line went all the same: a program that
    gives every field each time it saves asks this."""
    empty = ROUND.replace("We thank them.", "We thank them.\n      rebutted: ''  # Ada")
    line = empty[: empty.index("# Ada")].count("\n") + 1
    nothing = Edit("2.1", words={"rebutted": ""})
    with pytest.raises(PointRefusedError, match=f"a comment on line {line} of the file"):
        edited(empty, nothing)
    assert edited(empty.replace("  # Ada", ""), nothing) == ROUND
    # And words that stay as they are, on a line that stays, ask nothing.
    assert edited(BESIDE, Edit("2.1", words={"response": "We thank them."})) == BESIDE


@pytest.mark.parametrize("without", [(1,), (3,), (1, 2), (1, 3), (2, 3)])
def test_a_remark_beside_a_list_in_brackets_stays_whichever_claims_go(without: tuple) -> None:
    """The list is laid out one claim to a line for the first that goes. The remark then stood
    beside the last one left, and went with it when that was the next to go."""
    names = ("a.svg", "b.svg", "c.svg")
    listed = ", ".join(f"{{kind: figure, name: {name}}}" for name in names)
    text = ROUND.replace("We thank them.", f"We thank them.\n      changed: [{listed}]  # Ada")
    left = [name for at, name in enumerate(names, 1) if at not in without]
    said = edited(text, Edit("2.1", without=without))
    assert [one["name"] for one in _points(said)["reviewer-2 2.1"]["changed"]] == left
    assert said.startswith(text[: text.index("[{kind")].rstrip()) and said.count("# Ada") == 1
    with pytest.raises(PointRefusedError, match="a comment on line"):
        edited(text, Edit("2.1", without=(1, 2, 3)))


@pytest.mark.parametrize(("edit", "why"), [
    (Edit("2.1", remove=True), "only point"),
    (Edit("2.1", words={"comment": ""}), "not empty"),
])
def test_what_no_moving_of_a_remark_would_allow_is_said_first(edit: Edit, why: str) -> None:
    alone = BESIDE[: BESIDE.index("  - id: reviewer-1")] + BESIDE[
        BESIDE.index("  - id: reviewer-2") :].replace("Thank you.", "Thank you.  # Bo")  # fmt: skip
    with pytest.raises(PointRefusedError, match=why):
        edited(alone, edit)
