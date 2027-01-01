"""`review --suggestions --json`: each wording a round of the panel asks for, with where its words
stand in the text today, for a program that shows it there.

Where `review --suggestions` writes a Word document, this writes nothing and builds nothing, so
none of these needs pandoc. A place it gives is held here to the file: the words at it, replaced,
are the text with the wording in it.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml
from suggesting import READING, ROUND, finding, reading, with_edits

from manuscript_guard.cli import main
from manuscript_guard.suggestions import Edit
from manuscript_guard.suggestions_told import Text, Wording, placed

MAIN = Path("manuscript") / "main.md"
SUPPLEMENT = Path("manuscript") / "supplementary" / "S2_controls.md"


def told(project: Path, capsys, *, of: int | None = ROUND) -> dict:
    """What it prints, which `held_json.py` holds to its schema."""
    capsys.readouterr()
    named = () if of is None else ("--round", str(of))
    code = main(["review", str(project), "--suggestions", "--json", *named])
    out = capsys.readouterr()
    assert (code, out.err) == (0, "")
    return json.loads(out.out)


def one(project: Path, capsys, old: str, new: str) -> dict:
    """What is told of the one wording of a finding added to round 8."""
    with_edits(project, finding("r8-pe-02", (old, new)))
    found, = told(project, capsys)["suggestions"]
    return found


def typed(project: Path, said: str, instead: str, path: Path = MAIN) -> None:
    text = (project / path).read_text(encoding="utf-8")
    assert text.count(said) == 1, said
    (project / path).write_text(text.replace(said, instead), encoding="utf-8")


def everything(project: Path) -> dict[str, bytes]:
    return {path.relative_to(project).as_posix(): path.read_bytes()
            for path in project.rglob("*") if path.is_file()}  # fmt: skip


def taken(project: Path, found: dict) -> str:
    """The text with the wording in it, made from what is told alone."""
    place, = found["places"]
    lines = (project / place["file"]).read_text(encoding="utf-8").split("\n")
    before = "\n".join([*lines[: place["line"] - 1], lines[place["line"] - 1][: place["col"] - 1]])
    after = "\n".join(lines)[len(before) :]
    assert after.startswith(found["passage"])
    assert len(found["passage"].split("\n")[0]) == place["last_col"] - place["col"] + 1
    return before + found["new"] + after[len(found["passage"]) :]


# ----------------------------------------------------------------------- one that can be taken


def test_each_wording_is_told_with_its_finding_and_its_place_and_nothing_is_written(
    project: Path, capsys, monkeypatch
) -> None:
    from manuscript_guard import build

    monkeypatch.setattr(build, "build_document", lambda *_a, **_k: pytest.fail("it built"))
    with_edits(
        project,
        finding("r8-pe-02", ("asks whether", "asks if"), ("no such words", "words")),
        finding("r8-pe-03", ("specifically", "in particular"), severity="major"),
    )
    was = everything(project)
    said = told(project, capsys)
    assert everything(project) == was
    assert (said["round"], said["left_out"]) == (ROUND, [])
    first, second, third = said["suggestions"]
    raised = reading(project)["findings"]
    assert {key: first[key] for key in ("file", "reviewer", "reader", "id", "severity", "finding",
                                        "edit", "of", "old", "new", "answered")} == {
        "file": READING.as_posix(), "reviewer": "pharmacoepidemiologist", "reader": None,
        "id": "r8-pe-02", "severity": "minor", "finding": "Finding r8-pe-02 is about the wording.",
        "edit": 1, "of": 2, "old": "asks whether", "new": "asks if", "answered": False,
    }  # fmt: skip
    assert raised[first["place"] - 1]["id"] == first["id"]
    assert (first["state"], first["why"], first["findings"]) == ("stands", None, [])
    assert first["places"] == [
        {"file": MAIN.as_posix(), "line": 27, "col": 15, "last_col": 26,
         "section": "Introduction"}]  # fmt: skip
    assert "This analysis asks if the signal" in taken(project, first)
    assert (second["edit"], second["state"], second["why"]["code"]) == (2, "no-place", "not-there")
    assert (third["id"], third["severity"], third["edit"], third["of"]) == (
        "r8-pe-03", "major", 1, 1)  # fmt: skip


@pytest.mark.parametrize(
    "said, instead, old, new, passage",
    [
        ("asks whether the signal", "asks\nwhether  the signal", "asks whether the signal",
         "asks if the signal", "asks\nwhether  the signal"),
        ("asks whether the signal", "asks whether the drug\N{RIGHT SINGLE QUOTATION MARK}s signal",
         "the drug's signal", "its signal", "the drug\N{RIGHT SINGLE QUOTATION MARK}s signal"),
        ("asks whether", "asks *only whether*", "only whether", "if", "only whether"),
    ],
    ids=["over-a-line-break", "with-a-curly-quote", "inside-emphasis"],
)  # fmt: skip
def test_the_words_are_given_as_the_file_has_them(
    said: str, instead: str, old: str, new: str, passage: str, project: Path, capsys
) -> None:
    typed(project, said, instead)
    found = one(project, capsys, old, new)
    assert (found["state"], found["passage"]) == ("stands", passage)
    assert instead.replace(passage, new) in taken(project, found)


@pytest.mark.parametrize(
    "typed_in, old, new",
    [
        ("## How the analysis was made\n\n", "How the analysis was made", "Analysis"),
        ("- the first of the items\n- the second of the items\n\n", "the second of the items",
         "the other"),
        ("| Term | Meaning |\n|---|---|\n| a cell of words | b |\n\n", "a cell of words",
         "some words"),
    ],
    ids=["a-heading", "an-item-of-a-list", "a-cell"],
)  # fmt: skip
def test_words_that_word_could_not_bring_back_are_placed_here(
    typed_in: str, old: str, new: str, project: Path, capsys
) -> None:
    """A tracked change needs a paragraph that carries an identifier; a text does not."""
    typed(project, "# Methods\n\n", "# Methods\n\n" + typed_in)
    found = one(project, capsys, old, new)
    assert found["state"] == "stands"
    assert typed_in.replace(old, new) in taken(project, found)


def test_a_wording_of_the_supplement_names_its_file(project: Path, capsys) -> None:
    typed(project, (project / SUPPLEMENT).read_text(encoding="utf-8").splitlines()[0],
          "# The words of a supplement", SUPPLEMENT)  # fmt: skip
    found = one(project, capsys, "words of a supplement", "supplement")
    place, = found["places"]
    assert (place["file"], place["line"]) == (SUPPLEMENT.as_posix(), 1)


def test_what_it_does_to_a_claim_is_told_with_it(project: Path, capsys) -> None:
    """As the comment over a tracked change says it. It keeps nobody from taking the wording."""
    found = one(project, capsys, "This analysis asks whether the signal extends to example-drug "
                "specifically.", "Example-drug caused the signal.")  # fmt: skip
    assert found["state"] == "stands"
    said, = found["findings"]
    assert (said["code"], said["severity"]) == ("claim-stronger", "warn")
    assert "caused" in said["message"]


def test_words_in_a_comment_or_the_front_matter_are_not_the_text_s(project: Path, capsys) -> None:
    typed(project, "# Methods\n\n", "# Methods\n\n<!-- This analysis asks whether it is -->\n\n")
    assert one(project, capsys, "asks whether", "asks if")["state"] == "stands"


def test_every_wording_is_told_however_many_a_reading_has(project: Path, capsys) -> None:
    """Ten of a reading are written in Word."""
    with_edits(project, *(finding(f"r8-pe-{n}", ("asks whether", f"asks {'so ' * n}whether"))
                          for n in range(2, 15)))  # fmt: skip
    found = told(project, capsys)["suggestions"]
    assert [row["state"] for row in found] == ["stands"] * 13


# ------------------------------------------------------------------- one that cannot be placed


@pytest.mark.parametrize(
    "old, new, code, says",
    [
        ("asks whether", "asks *whether*", "not-words", "markup"),
        ("asks whether", "asks  whether", "not-words", "changes nothing"),
        ("asks whether", " ", "not-words", "empty"),
        ("words of another paper", "other words", "not-there", "not in the text"),
        ("The reporting odds ratio was", "The ratio was", "several", "2 times"),
        ("contrasting reports", "contrasting 12 reports", "facts", "12"),
        ("a period of", "a period [@fictionalClassSignal2019] of", "not-words", "markup"),
    ],
)
def test_a_wording_with_no_place_says_why(
    old: str, new: str, code: str, says: str, project: Path, capsys
) -> None:
    found = one(project, capsys, old, new)
    assert (found["state"], found["why"]["code"]) == ("no-place", code)
    assert says in found["why"]["says"], found["why"]
    assert (found["passage"], found["findings"]) == (None, [])
    assert len(found["places"]) == {"several": 2, "facts": 1}.get(code, 0)


def test_words_across_markup_are_not_in_the_text_as_typed(project: Path, capsys) -> None:
    """As Known gaps has it: the reader was sent the text as it prints."""
    typed(project, "asks whether", "asks *P* value whether")
    found = one(project, capsys, "P value", "probability")
    assert (found["state"], found["why"]["code"]) == ("no-place", "not-there")


def test_other_words_for_a_link_s_own_label_have_a_place(project: Path, capsys) -> None:
    """As Known gaps has it: the link is gone with its label, and nothing says so."""
    typed(project, "asks whether", "asks [the register] whether")
    typed(project, "# Methods\n\n", "[The register]: https://example.org/x\n\n# Methods\n\n")
    assert one(project, capsys, "the register", "a register")["state"] == "stands"


def test_words_that_are_there_only_with_a_value_say_so(project: Path, capsys) -> None:
    from manuscript_guard.contracts import load_namespace, load_project

    value = load_namespace(load_project(project)[0])[0]["results.cohort.n_reports"].display
    found = one(project, capsys, f"Of {value} reports", "Of the reports")
    assert (found["state"], found["why"]["code"]) == ("no-place", "a-value")


def test_a_wording_that_was_put_in_says_that_the_text_reads_so(project: Path, capsys) -> None:
    typed(project, "asks whether", "asks only whether")
    found = one(project, capsys, "asks whether", "asks only whether")
    assert (found["state"], found["why"], found["passage"]) == ("reads-so", None, None)
    assert [(one["line"], one["col"], one["last_col"]) for one in found["places"]] == [(27, 15, 31)]


def test_one_whose_new_words_hold_the_old_is_not_offered_twice(project: Path, capsys) -> None:
    """`the signal` stands in `the signal itself`: taken again, it would read "itself itself"."""
    typed(project, "asks whether the signal", "asks whether the signal itself")
    found = one(project, capsys, "whether the signal", "whether the signal itself")
    assert found["state"] == "reads-so"


def test_new_words_that_are_in_many_places_do_not_say_that_the_text_reads_so(
    project: Path, capsys
) -> None:
    """The passage was written again some other way. That "the" is in the text says nothing."""
    found = one(project, capsys, "words nobody typed", "the")
    assert (found["state"], found["why"]["code"], found["places"]) == ("no-place", "not-there", [])


@pytest.mark.parametrize(
    "table",
    ["+-------+-------+\n| Term  | Mean  |\n+=======+=======+\n| lume  | miro  |\n"
     "+-------+-------+\n\n", " Term    Mean\n------  ------\n lume    miro\n\n"],
    ids=["a-grid", "columns-of-spaces"],
)  # fmt: skip
def test_a_table_that_other_words_would_break_is_no_place(
    table: str, project: Path, capsys
) -> None:
    """Pandoc prints the grid as one cell, and cuts the words in two in the other."""
    typed(project, "# Methods\n\n", "# Methods\n\n" + table)
    found = one(project, capsys, "lume", "a much longer word")
    assert (found["state"], found["why"]["code"]) == ("no-place", "a-table")
    assert len(found["places"]) == 1


@pytest.mark.parametrize("new", ["- This analysis", "Table: This analysis"])
def test_one_that_would_make_a_list_or_a_caption_of_its_paragraph_has_no_place(
    new: str, project: Path, capsys
) -> None:
    found = one(project, capsys, "This analysis", new)
    assert (found["state"], found["why"]["code"]) == ("no-place", "facts")
    assert "a list" in found["why"]["says"]


@pytest.mark.parametrize(
    "typed_in", ["by `lume run` once", "by [this](https://example.org/lume/x) once"],
    ids=["code", "an-address"],
)  # fmt: skip
def test_words_that_are_no_prose_have_no_place(typed_in: str, project: Path, capsys) -> None:
    typed(project, "asks whether", f"asks {typed_in} whether")
    found = one(project, capsys, "lume", "miro")
    assert (found["state"], found["why"]["code"]) == ("no-place", "facts")


def in_a_text(typed_in: str, old: str, new: str) -> Wording:
    """What is told of one wording in a text of one section, whose analysis counts 412 reports."""
    edit = Edit(1, "r", None, Path("r.yaml"), "f", "minor", "", 1, 1, old, new, "r")
    text = Text({Path("main.md"): f"# Results\n\n{typed_in}\n"}, lambda: {"results.n": "412"})
    return placed(text, edit)


@pytest.mark.parametrize(
    "typed_in, old, new, says",
    [
        ("The study asks <!-- check with Ann --> whether it works.", "asks whether", "asks if",
         "a comment"),
        ("The study asks<!-- Ann -->\nwhether it works.", "asks whether", "asks if", "a comment"),
        ("We set $\\alpha$ at five percent.", "alpha", "the level", "an equation"),
        ("We set $$\\alpha = 1$$ here.", "alpha", "the level", "an equation"),
        ("We used \\textit{lume} here.", "textit", "textbf", "raw TeX"),
        ("It was here<br>and there.", "br", "hr", "inline HTML"),
        ("It is so^[A note of ours.] here.", "A note", "One note", "a footnote"),
        ("The aim is this.  \nWe asked.", "this. We asked", "this. We ask", "a line break"),
        ("\\begin{equation}\nrate = dose\n\\end{equation}", "dose", "the dose", "raw TeX"),
    ],
    ids=["across-a-comment", "a-comment-at-a-line-s-end", "maths", "displayed-maths", "raw-tex",
         "a-tag", "a-note", "across-a-hard-break", "an-environment"],
)  # fmt: skip
def test_what_the_text_s_words_stand_in_or_across_is_not_written_over(
    typed_in: str, old: str, new: str, says: str
) -> None:
    """The passage a program is given would hold it, and putting the words in would delete it, or
    break it: `$\\the level$`."""
    found = in_a_text(typed_in, old, new)
    assert (found.state, found.why and found.why[0]) == ("no-place", "facts")
    assert says in found.why[1] and len(found.places) == 1


def test_two_numbers_do_not_change_places() -> None:
    """Every number is there still, so that what moved them only warns (`order-changed`)."""
    found = in_a_text("In all 12 of 30 treated and 15 of 31 controls died.",
                      "12 of 30 treated and 15 of 31 controls",
                      "15 of 31 treated and 12 of 30 controls")  # fmt: skip
    assert (found.state, found.why and found.why[0]) == ("no-place", "facts")


@pytest.mark.parametrize(
    "typed_in, old, new, code",
    [
        ("It asks *P* value whether the probability counts.", "P value", "probability",
         "not-there"),
        ("It asks[^n] whether the question counts.\n\n[^n]: A note.", "asks whether",
         "the question", "not-there"),
        ("It asks [@doe2019] whether the question counts.", "asks whether", "the question",
         "not-there"),
        ("It asks\n[@doe2019]\nwhether the question counts.", "asks whether", "the question",
         "not-there"),
        ("It asks [the register](https://example.org/a) whether it counts.",
         "asks the register", "it counts", "not-there"),
        ("H~2~O is what the water is.", "H2O is", "the water is", "not-there"),
        ("> She asks\n> whether the question counts.", "asks whether", "the question",
         "not-there"),
        ("The study asks\n<!-- check with Ann -->\nwhether the question counts.", "asks whether",
         "the question", "not-there"),
        ("![Values of *P* below it, and the level by arm.](figure.png)", "Values of P below",
         "the level by arm", "not-there"),
        ("It is so.^[We ask *whether* the question counts.]", "ask whether", "the question",
         "not-there"),
        ("The patient's consent was asked, and their consent was given.",
         "The patient\N{RIGHT SINGLE QUOTATION MARK}s consent", "their consent", "not-there"),
        ("The 2010--2012 period was long, and this period too.",
         "The 2010\N{EN DASH}2012 period", "this period", "not-there"),
        ("The patients who came. The *patients*, who came.", "patients, who came",
         "patients who came", "not-there"),
        ("A mass in kg/m^2^ here, and the index of it.", "kg/m\N{SUPERSCRIPT TWO}", "the index",
         "not-there"),
        ("See [the `lume` tool](https://example.org/a), a tool.", "the lume tool", "a tool",
         "not-there"),
        ("![Of {{results.n}} reports](figure.png)", "Of 412 reports", "Of the reports", "a-value"),
        ("Of {{results.n}} reports we kept most reports of adults.", "Of 412 reports",
         "reports of adults", "a-value"),
        ("Of *{{results.n}}* reports we kept most reports of adults.", "Of 412 reports",
         "reports of adults", "a-value"),
    ],
    ids=["emphasis", "a-note", "a-citation", "a-citation-on-its-line", "a-link", "a-subscript",
         "a-quotation", "a-comment-on-its-line", "a-caption", "in-a-note", "a-curly-quote",
         "a-dash", "a-sign-in-emphasis", "a-raised-figure", "code-in-a-link",
         "a-value-in-a-caption", "a-value", "a-value-in-emphasis"],
)  # fmt: skip
def test_a_text_that_prints_the_old_words_still_does_not_read_so(
    typed_in: str, old: str, new: str, code: str
) -> None:
    """The new words are in it for a reason of their own, and the finding would look answered."""
    found = in_a_text(typed_in, old, new)
    assert (found.state, found.why and found.why[0], found.places) == ("no-place", code, ())


@pytest.mark.parametrize(
    "typed_in",
    ["The *study asks whether* it works.", "The study asks\nwhether it works.",
     "> She asks whether it works.", "- one asks\n- two asks whether it works",
     "The study asks whether $x$ works.", "The study asks whether[^1] it works.\n\n[^1]: A note.",
     "It cost $5 and asks whether $10 is more.", "The study <!-- Ann --> asks whether it works.",
     "In 12 of 30 the study asks whether 15 of 31 did.",
     "![The study asks whether it works [@doe2019].](figure.png)",
     "![The study asks whether it works.][fig]\n\n[fig]: figure.png",
     "\\begin{equation}\nrate = dose\n\\end{equation}\n\nThe study asks whether it works.",
     "It works.[^1]\n\n[^1]: The study asks whether it works."],
    ids=["emphasis", "over-a-line", "a-quotation", "a-list", "maths", "a-note", "dollars",
         "a-comment", "numbers", "a-caption", "a-caption-by-its-name", "after-an-environment",
         "in-a-note-at-the-foot"],
)  # fmt: skip
def test_words_beside_what_is_not_written_over_have_their_place(typed_in: str) -> None:
    assert in_a_text(typed_in, "asks whether", "asks if").state == "stands"


@pytest.mark.parametrize(
    "typed_in, old, new",
    [
        ("The patients who came were asked.", "patients, who came", "patients who came"),
        ("A meta-analysis of it.", "meta analysis", "meta-analysis"),
        ("The nonadherence was high.", "non-adherence", "nonadherence"),
        ("We asked the patients here.", "queried the people", "asked the patients"),
    ],
    ids=["a-comma", "a-hyphen", "one-word", "other-words"],
)
def test_a_text_that_has_the_new_words_alone_reads_so(typed_in: str, old: str, new: str) -> None:
    """The old words' letters are in it still where only a sign was changed, in the new words."""
    assert in_a_text(typed_in, old, new).state == "reads-so"


def test_the_old_words_in_another_file_are_seen() -> None:
    edit = Edit(1, "r", None, Path("r.yaml"), "f", "minor", "", 1, 1, "patients, who came",
                "patients who came", "r")  # fmt: skip
    files = {Path("main.md"): "The patients who came.\n",
             Path("s.md"): "The *patients*, who came.\n"}  # fmt: skip
    assert placed(Text(files), edit).state == "no-place"


@pytest.mark.parametrize("old, new", [("2-sided", "2-tailed"), ("IL-6", "interleukin-6")])
def test_a_name_that_is_written_otherwise_is_told_and_refuses_nothing(old: str, new: str) -> None:
    found = in_a_text(f"We used a {old} test.", old, new)
    assert found.state == "stands"
    assert [one.code for one in found.report.findings] == ["verbatim-lost", "verbatim-new"]


@pytest.mark.parametrize("sign", ["`", "[", "<"])
def test_a_long_row_of_signs_is_read_once(sign: str) -> None:
    """By the patterns for a Word document, five hundred backticks took eleven seconds."""
    assert in_a_text(f"It is {sign * 200_000} so.", "asks whether", "asks if").state == "no-place"


def test_the_new_words_are_given_as_they_are_put_in(project: Path, capsys) -> None:
    """A reading that writes them as a block ends them with a line's end, which would cut the row
    of a table in two."""
    typed(project, "# Methods\n\n",
          "# Methods\n\n| Term | Mean |\n|---|---|\n| a cell of words | b |\n\n")  # fmt: skip
    found = one(project, capsys, "a cell of words", "some words\n")
    assert (found["state"], found["new"]) == ("stands", "some words")
    assert "| some words | b |" in taken(project, found)


# ------------------------------------------------------------------------- where it comes from


def test_a_finding_that_has_its_answer_says_so(project: Path, capsys) -> None:
    with_edits(project,
               {**finding("r8-pe-02", ("asks whether", "asks if")), "resolution": "Reworded."},
               {**finding("r8-pe-03", ("asks whether", "asks if")), "overridden": "No."},
               {**finding("r8-pe-04", ("asks whether", "asks if")), "resolution": " "})  # fmt: skip
    assert [row["answered"] for row in told(project, capsys)["suggestions"]] == [
        True, True, False]  # fmt: skip


def test_two_findings_of_one_id_are_told_apart_by_their_place(project: Path, capsys) -> None:
    with_edits(project, finding("twice", ("asks whether", "asks if")),
               finding("twice", ("specifically", "alone")))  # fmt: skip
    first, second = told(project, capsys)["suggestions"]
    assert (first["id"], second["id"]) == ("twice", "twice")
    assert second["place"] == first["place"] + 1 == len(reading(project)["findings"])


@pytest.mark.parametrize("why", ["not-sealed", "altered"])
def test_a_reading_that_is_not_as_it_was_sealed_is_left_out_and_named(
    why: str, project: Path, capsys
) -> None:
    with_edits(project, finding("r8-pe-02", ("asks whether", "asks if")), seal=why == "altered")
    if why == "altered":
        document = reading(project)
        document["findings"][-1]["edits"][0]["new"] = "asks never"
        (project / READING).write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")
    said = told(project, capsys)
    assert said["suggestions"] == []
    assert said["left_out"] == [{"file": READING.as_posix(), "why": why}]


def test_a_record_that_check_refuses_is_named_and_no_empty_list_hides_it(
    project: Path, capsys
) -> None:
    with_edits(project, finding("r8-pe-02", ("asks whether", "asks if")))
    document = reading(project)
    del document["verdict"]
    (project / READING).write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")
    said = told(project, capsys)
    assert said["suggestions"] == []
    assert said["left_out"] == [{"file": READING.as_posix(), "why": "refused"}]


@pytest.mark.parametrize("wrong", ["no-such-round", "a-panel-of-another-shape", "not-yaml"])
def test_a_round_that_cannot_be_read_says_so_and_prints_no_list(
    wrong: str, project: Path, capsys
) -> None:
    with_edits(project, finding("r8-pe-02", ("asks whether", "asks if")))
    panel = project / "review" / f"panel-{ROUND}.yaml"
    named = panel.name
    if wrong == "no-such-round":
        panel.unlink()
        named = f"round {ROUND}"
    elif wrong == "not-yaml":
        (project / READING).write_text("findings: [", encoding="utf-8")
        named = READING.name
    else:
        panel.write_text("round: 8\n", encoding="utf-8")
    capsys.readouterr()
    code = main(["review", str(project), "--suggestions", "--json", "--round", str(ROUND)])
    out = capsys.readouterr()
    assert (code, out.out) == (2, "") and named in out.err


def test_the_last_round_is_told_where_none_is_named(project: Path, capsys) -> None:
    from manuscript_guard.contracts import load_project
    from manuscript_guard.gates.review import panels

    last = panels(load_project(project)[0])[-1][0]
    assert told(project, capsys, of=None)["round"] == last
    for path in (project / "review").glob("panel-*.yaml"):
        path.unlink()
    assert told(project, capsys, of=None) == {
        "schema": "manuscript-guard/review-suggestions/1", "round": None, "suggestions": [],
        "left_out": []}  # fmt: skip


@pytest.mark.parametrize(
    "option",
    [["--design"], ["--submission"], ["--ai-use"], ["--digest"], ["--seal", "x"], ["--run"],
     ["--record", "x"], ["--verdict", "pass"], ["--by", "x"]],
    ids=lambda given: given[0],
)  # fmt: skip
def test_it_goes_with_no_option_but_the_round(option: list[str], project: Path, capsys) -> None:
    """One passed over would look as though it had been done."""
    capsys.readouterr()
    code = main(["review", str(project), "--suggestions", "--json", *option])
    out = capsys.readouterr()
    assert (code, out.out) == (2, "")
    assert option[0] in out.err and "--round" in out.err
