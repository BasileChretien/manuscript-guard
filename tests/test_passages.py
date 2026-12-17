"""The passage of a cited work that supports a sentence citing it.

`literature/passages.yaml` holds, for a sentence that cites a work, the words of that work
that support it. G7 looks for each in the work's stored files, belongs it to its sentence by
the sentence's words and the key, says where a sentence lost its passage, and counts the
statements that carry none (Basile's four answers of 2026-10-20). The co-author checker shows
the passage beside the sentence, and `passages` lists them.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
import yaml

from manuscript_guard.cli import main
from manuscript_guard.contracts import load_project
from manuscript_guard.findings import FAIL, INFO, WARN
from manuscript_guard.gates import check_passages
from manuscript_guard.literature.passages import statement_words

PASSAGES = Path("literature") / "passages.yaml"
#: The example's first cited sentence, as its passage records it.
SENTENCE = (
    "In a national cohort, the crude incidence was {{lit.background.reported_incidence}} per "
    "100 000 person-years, and a disproportionality signal has been reported for the drug "
    "class as a whole (ROR {{lit.background.class_ror}})."
)
CLASS = "fictionalClassSignal2019"
COHORT = "fictionalHepaticCohort2021"


def entries(root: Path) -> list[dict]:
    return yaml.safe_load((root / PASSAGES).read_text(encoding="utf-8"))["passages"]


def write(root: Path, *passages: dict) -> None:
    document = {"schema": "manuscript-guard/passages/1", "passages": list(passages)}
    (root / PASSAGES).write_text(yaml.safe_dump(document, sort_keys=False, allow_unicode=True),
                                 encoding="utf-8")  # fmt: skip


def entry(**changed: str) -> dict:
    return {"sentence": SENTENCE, "citekey": CLASS,
            "passage": "A signal was detected for the class as a whole",
            "locator": "Abstract, Results", **changed}  # fmt: skip


def report(root: Path, stage: str = "drafting"):
    return check_passages(load_project(root)[0], stage)


def said(root: Path, stage: str = "drafting") -> list[tuple[str, str]]:
    return [(f.code, f.severity) for f in report(root, stage).findings]


def main_md(root: Path) -> Path:
    return root / "manuscript" / "main.md"


def swap(root: Path, old: str, new: str) -> None:
    path = main_md(root)
    text = path.read_text(encoding="utf-8")
    assert old in text, old
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


# ---------------------------------------------------------------- the example


def test_the_example_passage_is_verified_and_the_others_counted(project: Path) -> None:
    """Two passages: the invented one, and the one of the work the example cites by its DOI
    (A1)."""
    found = report(project)
    assert found.counts["passages_verified"] == 2
    assert found.counts["cited_statements"] == 4
    assert found.counts["cited_statements_with_passage"] == 2
    [note] = found.findings
    assert (note.code, note.severity) == ("statements-without-passage", INFO)
    assert note.message.endswith(": 2 of 4")


@pytest.mark.parametrize(
    ("stage", "severity"),
    [("design", INFO), ("drafting", INFO), ("internal-review", WARN), ("submission", WARN)],
)
def test_statements_without_a_passage_are_a_note_then_a_warning(
    project: Path, stage: str, severity: str
) -> None:
    """Basile, 2026-10-20: a note while drafting, a warning from internal-review, never a
    failure, whatever the stage."""
    assert said(project, stage) == [("statements-without-passage", severity)]


def test_a_project_that_cites_nothing_has_no_note(project: Path) -> None:
    path = main_md(project)
    path.write_text(path.read_text(encoding="utf-8").replace("@", ""), encoding="utf-8")
    found = report(project, "submission")
    assert found.counts["cited_statements"] == 0
    assert [f.code for f in found.findings] == ["passage-stale", "passage-stale"]


def test_check_runs_the_gate_at_the_project_stage(project: Path, capsys) -> None:
    main(["check", str(project), "--json", "--stage", "internal-review"])
    printed = json.loads(capsys.readouterr().out)
    [note] = [f for f in printed["findings"] if f["code"] == "statements-without-passage"]
    assert note["severity"] == WARN
    assert printed["counts"]["cited_statements_with_passage"] == 2


# ------------------------------------------------------- belonging to the sentence


@pytest.mark.parametrize(
    "sentence",
    [
        pytest.param(SENTENCE, id="without its citations"),
        pytest.param(SENTENCE.replace(" (ROR", " [@a; @b, p. 4] (ROR") + " [@x]", id="others"),
        pytest.param(SENTENCE.upper(), id="in capitals"),
        pytest.param(SENTENCE.replace(" ", "\n  ", 4), id="wrapped"),
        pytest.param(SENTENCE.rstrip("."), id="no final stop"),
        pytest.param(SENTENCE.replace("cohort,", "cohort ,"), id="a space before a comma"),
        pytest.param(SENTENCE.replace(" a whole", "\N{NO-BREAK SPACE}a whole"), id="nbsp"),
    ],
)
def test_a_passage_belongs_to_its_sentence_however_it_is_typed(
    project: Path, sentence: str
) -> None:
    write(project, entry(sentence=sentence))
    found = report(project)
    assert found.counts["cited_statements_with_passage"] == 1
    assert "passage-stale" not in [f.code for f in found.findings]


#: The example's cited sentence and the one after it, as main.md writes them.
CITED_END = "[@fictionalClassSignal2019]. The\nnational agency"


@pytest.mark.parametrize(
    ("old", "new"),
    [
        pytest.param("class as a whole", "class {{method.ror}} as a whole", id="inside"),
        pytest.param(CITED_END, "[@fictionalClassSignal2019] {{method.ror}}. The\nnational agency",
                     id="before the stop"),
        pytest.param(CITED_END, "[@fictionalClassSignal2019]. {{method.ror}} The\nnational agency",
                     id="after the stop"),
        pytest.param(CITED_END, "[@fictionalClassSignal2019].{{method.ror}}\nThe national agency",
                     id="after the stop, no space"),
        pytest.param(CITED_END, "[@fictionalClassSignal2019]. {{ method.ror }} {{method.ci}} "
                     "The\nnational agency", id="two after the stop, spaced"),
    ],
)  # fmt: skip
def test_a_sentence_that_gains_a_methods_anchor_keeps_its_passage(
    project: Path, old: str, new: str
) -> None:
    """An anchor prints nothing (methods-writer). Found linking a real paper's Methods to its
    code: two recorded passages went stale the moment their sentences took an anchor, one
    because the anchor was read as words, one because an anchor after the full stop joined
    the sentence to the next, and the author had to move anchors to keep them."""
    swap(project, old, new)
    found = report(project)
    assert found.counts["cited_statements"] == 4
    assert found.counts["cited_statements_with_passage"] == 2
    assert "passage-stale" not in [f.code for f in found.findings]


def test_an_anchor_is_no_word_of_a_statement() -> None:
    plain = statement_words("Risk rose with age [@a].")
    for written in ("Risk rose with age [@a] {{method.age}}.",
                    "Risk {{ method.age }} rose with age [@a].",
                    "Risk rose with age [@a]. {{method.age}}"):  # fmt: skip
        assert statement_words(written) == plain
    # A value is a word of the statement, as it is printed.
    assert statement_words("Risk rose by {{lit.a}} [@a].") != statement_words("Risk rose by [@a].")


def test_a_sentence_that_moves_keeps_its_passage(project: Path) -> None:
    """Keyed on the words and the key, never on a file or a line (DESIGN.md, "What the digest
    covers"): to another place in the file, and to another file."""
    path = main_md(project)
    text = path.read_text(encoding="utf-8")
    start = text.index("In a national cohort")
    end = text.index("The\nnational agency")
    moved = text[start:end]
    elsewhere = text.replace(moved, "").replace("# Discussion\n", f"# Discussion\n\n{moved}\n\n")
    path.write_text(elsewhere, encoding="utf-8")
    assert report(project).counts["cited_statements_with_passage"] == 2
    path.write_text(text.replace(moved, ""), encoding="utf-8")
    supplement = project / "manuscript" / "supplementary" / "s9.md"
    supplement.write_text(f"# More\n\n{moved}\n", encoding="utf-8")
    assert report(project).counts["cited_statements_with_passage"] == 2


@pytest.mark.parametrize(
    ("change", "why"),
    [
        pytest.param(("has been reported", "was reported"), "was reworded; it may now read",
                     id="reworded"),
        pytest.param(("[@fictionalClassSignal2019]", ""), "no longer cites", id="uncited"),
        pytest.param(("In a national cohort, the crude", "Nothing here. The crude"),
                     "was reworded", id="cut in two, most words kept"),
    ],
)  # fmt: skip
def test_a_sentence_reworded_or_uncited_leaves_its_passage_stale(
    project: Path, change: tuple[str, str], why: str
) -> None:
    swap(project, *change)
    found = report(project)
    stale = [f for f in found.findings if f.code == "passage-stale"]
    assert [f.severity for f in stale] == [INFO]
    assert why in stale[0].message
    assert found.counts["passages_stale"] == 1


def test_a_sentence_gone_leaves_its_passage_stale_with_nowhere_named(project: Path) -> None:
    write(project, entry(sentence="An entirely different claim about something else."))
    [stale] = [f for f in report(project).findings if f.code == "passage-stale"]
    assert "no sentence of the manuscript citing @fictionalClassSignal2019 reads so" in (
        stale.message
    )


def test_a_passage_of_a_work_the_sentence_does_not_cite_is_stale(project: Path) -> None:
    write(project, entry(citekey="fictionalAgencyReport"))
    [stale] = [f for f in report(project).findings if f.code == "passage-stale"]
    assert "no longer cites @fictionalAgencyReport" in stale.message


def test_a_sentence_that_kept_its_words_and_gained_as_many_is_named_as_changed() -> None:
    """Round 1 of #374: nearness was the words shared over the words of both sentences, so a
    sentence of eight words rewritten with all eight and nine more was said to be gone."""
    from manuscript_guard.checking.produce import CitedSentence
    from manuscript_guard.literature.passages import CHANGED, Passage, survey

    old = "Hepatic injury was more common in older women [@a]."
    new = ("Hepatic injury was more common in older women, and markedly so among those "
           "taking three or more drugs [@a].")  # fmt: skip
    cited = [CitedSentence(Path("main.md"), 1, new, ("a",))]
    passage = Passage(1, old, "a", "words", "p. 1")
    [checked] = survey(Path("no sources"), cited, (passage,)).passages
    assert (checked.stale, checked.near) == (CHANGED, cited[0])


def test_a_binding_spaced_otherwise_is_the_same_binding() -> None:
    """Round 1 of #374: the renderer reads `{{ lit.x }}` as `{{lit.x}}`."""
    assert statement_words("A rate of {{ lit.background.rate }} [@a].") == statement_words(
        "A rate of {{lit.background.rate}}"
    )
    assert statement_words("A rate of {{lit.a}}") != statement_words("A rate of {{lit.b}}")


def test_the_words_folded_are_only_those_no_reader_would_tell_apart() -> None:
    assert statement_words("Risk rose [@a].") == statement_words("risk  rose")
    assert statement_words("As @a showed, risk rose.") != statement_words("As showed, risk rose")
    assert statement_words("Risk rose.") != statement_words("Risk fell.")
    assert statement_words("Risk rose in 2019.") != statement_words("Risk rose in 2018.")
    assert statement_words("“Rare” [@a].") == statement_words('"rare"')


# ------------------------------------------------------------- in the source


def test_a_passage_from_another_work_fails(project: Path) -> None:
    """The cohort's words, recorded for the class signal."""
    write(project, entry(passage="Incidence rose with age and did not differ meaningfully"))
    found = report(project)
    [failed] = [f for f in found.findings if f.severity == FAIL]
    assert failed.code == "passage-not-in-source"
    assert "fictionalClassSignal2019.txt" in failed.message
    assert found.counts["passages_failed"] == 1


def test_a_passage_with_words_left_out_is_looked_for_piece_by_piece(project: Path) -> None:
    write(project, entry(passage="A signal was detected [...] as a whole (ROR 2.6"))
    assert report(project).counts["passages_verified"] == 1
    write(project, entry(passage="as a whole [...] A signal was detected"))
    assert report(project).counts["passages_failed"] == 1


def test_a_passage_of_a_work_with_no_stored_copy_is_a_warning(project: Path) -> None:
    (project / "literature" / "sources" / f"{CLASS}.txt").unlink()
    found = report(project)
    assert ("passage-unchecked", WARN) in said(project)
    assert found.counts["passages_unchecked"] == 1


def test_a_passage_not_in_the_only_stored_abstract_is_unchecked_not_failed(project) -> None:
    """Round 1 of #565: `sync-sources` writes `<key>.abstract.txt` for each work it finds no
    full text of, and a passage from the paper's Results, unchecked before, then failed
    against the abstract. An abstract alone verifies a passage it holds, and leaves one it
    does not hold unchecked."""
    sources = project / "literature" / "sources"
    (sources / f"{CLASS}.txt").unlink()
    (sources / f"{CLASS}.abstract.txt").write_text("An abstract that says little.\n", "utf-8")
    found = report(project)
    assert ("passage-not-in-source", FAIL) not in said(project)
    (unchecked,) = [f for f in found.findings if f.code == "passage-unchecked"]
    assert "only its abstract" in unchecked.message
    assert found.counts["passages_unchecked"] == 1
    (sources / f"{CLASS}.abstract.txt").write_text(
        "A signal was detected for the class as a whole.\n", "utf-8")
    assert report(project).counts["passages_verified"] == 2


def test_a_passage_of_a_work_whose_copy_is_kept_out_of_git_is_noted(project: Path) -> None:
    """In CI the copy is recorded and not there: not checked here, a note, not a warning."""
    from kept_away import keep_away

    keep_away(project, f"{CLASS}.txt", CLASS)
    found = report(project)
    assert ("passage-not-here", INFO) in said(project)
    assert ("passage-unchecked", WARN) not in said(project)
    note = next(f for f in found.findings if f.code == "passage-not-here")
    assert "not on this computer" in note.message
    assert (found.counts["passages_not_here"], found.counts["passages_unchecked"]) == (1, 0)


def test_a_passage_not_in_the_abstract_here_waits_for_the_full_text_kept_away(
    project: Path,
) -> None:
    """The abstract is committed and the full text is out of git: a passage of the full text
    is not in the abstract, and is not checked here rather than failed. One the abstract
    holds is verified."""
    from kept_away import keep_away

    sources = project / "literature" / "sources"
    (sources / f"{CLASS}.abstract.txt").write_text("An abstract that says little.\n", "utf-8")
    keep_away(project, f"{CLASS}.txt", CLASS)
    assert ("passage-not-in-source", FAIL) not in said(project)
    assert ("passage-not-here", INFO) in said(project)
    (sources / f"{CLASS}.abstract.txt").write_text(
        "A signal was detected for the class as a whole.\n", "utf-8")
    assert report(project).counts["passages_verified"] == 2
    # A copy git does not ignore is not kept out of git: it is unchecked, as before.
    (sources / f"{CLASS}.abstract.txt").unlink()
    (project / ".gitignore").unlink()
    assert ("passage-unchecked", WARN) in said(project)


def test_passages_lists_a_copy_kept_away_with_the_stored_ones(project: Path, capsys) -> None:
    from kept_away import keep_away

    keep_away(project, f"{CLASS}.txt", CLASS)
    assert main(["passages", str(project), "--json"]) == 0
    listed = json.loads(capsys.readouterr().out)
    cites = [c for s in listed["statements"] for c in s["cites"] if c["key"] == CLASS]
    assert cites and all(c["stored"] == [] for c in cites)
    assert all(c["recorded_not_here"] == [f"{CLASS}.txt"] for c in cites)


def test_a_short_passage_is_a_warning(project: Path) -> None:
    write(project, entry(passage="the class as"))
    assert ("passage-too-short", WARN) in said(project)
    write(project, entry(passage="A signal was detected [...]"))
    assert ("passage-too-short", WARN) not in said(project)


# ------------------------------------------------------------- a person's judgement


def judged(support: str, by: str = "Ada Example") -> dict:
    return entry(support=support, judged_by=by, judged_on="2026-10-20")


@pytest.mark.parametrize(
    ("support", "expected"),
    [
        ("supports", []),
        ("partly", [("passage-partly-supports", WARN)]),
        ("does-not", [("passage-does-not-support", FAIL)]),
    ],
)
def test_a_judgement_is_reported_as_it_says(project: Path, support: str, expected: list) -> None:
    """`does-not` is a failure here; the stage policy makes it a note until internal-review."""
    write(project, judged(support))
    assert [x for x in said(project) if x[0] != "statements-without-passage"] == expected


def test_a_judgement_that_the_passage_does_not_support_waits_for_internal_review(
    project: Path, capsys
) -> None:
    write(project, judged("does-not"))

    def severity(stage: str) -> str:
        main(["check", str(project), "--json", "--stage", stage])
        printed = json.loads(capsys.readouterr().out)
        [found] = [f for f in printed["findings"] if f["code"] == "passage-does-not-support"]
        return found["severity"]

    assert severity("drafting") == INFO
    assert severity("internal-review") == FAIL


@pytest.mark.parametrize("judge", ["Claude", "GPT-5", "an AI assistant"])
def test_a_model_may_not_judge(project: Path, judge: str) -> None:
    write(project, judged("supports", by=judge))
    assert ("judgement-not-human", FAIL) in said(project)


def test_a_judgement_of_a_stale_passage_is_said_in_the_note_only(project: Path) -> None:
    write(project, judged("does-not"))
    swap(project, "has been reported", "was reported")
    findings = report(project).findings
    assert "passage-does-not-support" not in [f.code for f in findings]
    [stale] = [f for f in findings if f.code == "passage-stale"]
    assert "Ada Example's judgement (does-not) was of the old words" in stale.message


@pytest.mark.parametrize(
    ("judge", "reworded", "said"),
    [
        ("Ada Example", False, "passages judged against their sentence by a person: 1, by "
         "Ada Example"),
        # Round 1 of #374: a judgement G7 refuses, and one of words the manuscript no longer
        # has, were said to be recorded.
        ("Claude", False, None),
        ("Ada Example", True, None),
    ],
)  # fmt: skip
def test_check_says_how_many_passages_a_person_judged(
    project: Path, judge: str, reworded: bool, said: str | None, capsys
) -> None:
    write(project, judged("supports", by=judge))
    if reworded:
        swap(project, "has been reported", "was reported")
    main(["check", str(project)])
    [line] = [line for line in capsys.readouterr().out.splitlines()
              if "cited statements with a passage" in line]  # fmt: skip
    assert ("judged" in line) is (said is not None)
    if said:
        assert line.endswith(said)
    assert "Claude" not in line


def test_check_names_only_who_judged_a_current_passage(project: Path, capsys) -> None:
    """Round 2 of #374: the count left a stale judgement out and the names did not."""
    cohort = ("The cohort incidence of {{lit.background.reported_incidence}} per 100 000 "
              "person-years is the only population-level figure available, and it predates "
              "the marketing of example-drug.")  # fmt: skip
    write(project, judged("supports"),
          {**judged("supports", by="Bo Person"), "sentence": cohort, "citekey": COHORT,
           "passage": "Incidence rose with age and did not differ meaningfully by sex"})
    swap(project, "has been reported", "was reported")
    main(["check", str(project)])
    [line] = [line for line in capsys.readouterr().out.splitlines()
              if "cited statements with a passage" in line]  # fmt: skip
    assert line.endswith("by a person: 1, by Bo Person")


# ------------------------------------------ how strongly the sentence claims against it

#: Words of the cohort's stored source.
FINDING = "Incidence rose with age and did not differ meaningfully by sex"


def cited_claim(root: Path, sentence: str, passage: str = FINDING, **more: str) -> str:
    """`sentence`, citing the cohort, written as a paragraph of its own before the Discussion,
    with `passage` the one passage recorded for it; the sentence as the manuscript has it."""
    cited = f"{sentence} [@{COHORT}]."
    swap(root, "\n# Discussion", f"\n{cited}\n\n# Discussion")
    write(root, {"sentence": cited, "citekey": COHORT, "passage": passage,
                 "locator": "Results, paragraph 2", **more})  # fmt: skip
    return cited


def claim_findings(root: Path, stage: str = "drafting") -> list:
    return [f for f in report(root, stage).findings if f.code.startswith("passage-claim-")]


@pytest.mark.parametrize(
    ("sentence", "code", "moved"),
    [
        pytest.param("Incidence differed by sex", "passage-claim-stronger", "'not' is gone",
                     id="a negation gone"),
        pytest.param("Incidence rose with age and did not differ by sex, nor by region",
                     "passage-claim-stronger", "'nor' is new", id="a negation new"),
        pytest.param("Age increased incidence, which did not differ meaningfully by sex",
                     "passage-claim-stronger", "'increased' (effect) is new",
                     id="a word of the ladder new"),
        pytest.param("Age may have increased incidence, which did not differ meaningfully by "
                     "sex", "passage-claim-moved", "'may' is new; 'increased' (effect) is new",
                     id="both ways"),
        pytest.param("Incidence may have risen with age and did not differ meaningfully by sex",
                     None, None, id="weaker"),
        pytest.param("Incidence rose with age and did not differ by sex", None, None,
                     id="as strong"),
    ],
)  # fmt: skip
def test_a_cited_sentence_is_held_to_how_strongly_its_passage_claims(
    project: Path, sentence: str, code: str | None, moved: str | None
) -> None:
    """Item 2 of the plan of 2026-11-06: `claims.compare_pair(passage, sentence)`. Stronger,
    or a negation gone or new, warns as stronger; a move both ways warns as moved; a claim
    made weaker says nothing. The finding stands on the sentence and names the passage and
    the words that moved."""
    cited_claim(project, sentence)
    found = claim_findings(project)
    if code is None:
        assert found == []
        return
    [one] = found
    assert (one.gate, one.code, one.severity) == ("G7", code, WARN)
    assert one.message.startswith(f"passage 1 (@{COHORT}, ")
    assert one.message.endswith(f": {moved}"), one.message
    assert one.path == main_md(project)
    text = main_md(project).read_text(encoding="utf-8").splitlines()
    assert text[one.line - 1].startswith(sentence), (one.line, text[one.line - 1])
    assert one.context.startswith(sentence)


def stored(root: Path, words: str) -> str:
    """`words` added to the cohort's stored source, as a sentence of its own."""
    source = root / "literature" / "sources" / f"{COHORT}.txt"
    source.write_text(source.read_text(encoding="utf-8") + f"\n{words}.\n", "utf-8")
    return words


def test_a_hedge_of_the_work_dropped_claims_more(project: Path) -> None:
    cited_claim(project, "The excess in women is explained by exposure",
                passage=stored(project, "The excess in women may be explained by exposure"))
    [one] = claim_findings(project)
    assert (one.code, one.message.rsplit(": ", 1)[-1]) == ("passage-claim-stronger",
                                                            "'may' is gone")  # fmt: skip


@pytest.mark.parametrize(
    ("passage", "sentence", "code"),
    [
        pytest.param("Use was associated with lower incidence and reduced admissions",
                     "Use was associated with lower incidence", "passage-claim-moved",
                     id="a higher rung dropped, the lowest kept"),
        pytest.param("Incidence was higher among women",
                     "Female sex was associated with a higher incidence",
                     "passage-claim-stronger", id="a result cited as an association"),
        pytest.param(FINDING, "Incidence rose with age and was similar in men and women",
                     "passage-claim-stronger", id="a negation paraphrased away"),
    ],
)  # fmt: skip
def test_what_a_list_of_words_cannot_tell_is_as_known_gaps_says(
    project: Path, passage: str, sentence: str, code: str
) -> None:
    """Round 1 of #571: `compare_pair` reads a sentence by its lowest rung, a sentence with no
    word of the ladder as one that states, and a negation by its word, so a sentence that
    claims less is told moved, and a faithful paraphrase can warn. DESIGN.md, Known gaps."""
    if passage != FINDING:
        stored(project, passage)
    cited_claim(project, sentence, passage=passage)
    assert [f.code for f in claim_findings(project)] == [code]


@pytest.mark.parametrize(
    ("passage", "sentence", "moved"),
    [
        pytest.param("[...] reduce hepatic injury", "Example-drug reduces hepatic injury",
                     None, id="a hedge left out with an elision"),
        pytest.param("Example-drug may in some patients reduce hepatic injury",
                     "Example-drug reduces hepatic injury", "'may' is gone",
                     id="the hedge recorded"),
        pytest.param("Example-drug may in some patients reduce hepatic injury",
                     "Example-drug reduces hepatic injury, and may lower costs", None,
                     id="a hedge on another clause"),
        pytest.param("Example-drug reduced hepatic injury. The effect may be small",
                     "Example-drug reduces hepatic injury", "'may' is gone",
                     id="a hedge in the passage's other sentence"),
        pytest.param("Example-drug may in some patients reduce hepatic injury",
                     "Example-drug may reduce hepatic injury, but not costs", "'not' is new",
                     id="a negation on another clause, beside the hedge"),
        pytest.param("Example-drug reduced hepatic injury",
                     "Example-drug reduced hepatic injury, only in this sample", None,
                     id="a limit on another clause"),
    ],
)  # fmt: skip
def test_a_passage_is_read_as_it_is_recorded_and_a_sentence_whole(
    project: Path, passage: str, sentence: str, moved: str | None
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A cited sentence is held to its passage by a list
    of words", its point "The passage is read as it is recorded"): "may [...] reduce"
    recorded as "[...] reduce" holds no hedge, so the sentence's "reduces" is told nothing;
    a passage of two sentences is read whole, its hedge in the other sentence counting for
    the claim; and a hedge, a limit or a negation on another clause of the sentence counts
    for the whole claim."""
    stored(project, "Example-drug may in some patients reduce hepatic injury")
    stored(project, "Example-drug reduced hepatic injury. The effect may be small")
    cited_claim(project, sentence, passage=passage)
    assert "passage-not-in-source" not in {f.code for f in report(project).findings}
    found = [one.message.rsplit(": ", 1)[-1] for one in claim_findings(project)]
    assert found == ([moved] if moved else [])


def test_each_passage_is_compared_with_its_sentence_alone(project: Path) -> None:
    """A known gap (DESIGN.md, Known gaps, "A cited sentence is held to its passage by a list
    of words", its point "Each passage is compared with its sentence alone"): a sentence
    resting on an association in one work and an effect in the other warns for the first,
    and one that sets itself against its work reads as saying the opposite, and warns."""
    association = stored(project, "Example-drug was associated with hepatic injury")
    signal = project / "literature" / "sources" / f"{CLASS}.txt"
    signal.write_text(signal.read_text(encoding="utf-8")
                      + "\nExample-drug increased hepatic injury.\n", "utf-8")  # fmt: skip
    both = f"Example-drug increased hepatic injury [@{COHORT}; @{CLASS}]."
    swap(project, "\n# Discussion", f"\n{both}\n\n# Discussion")
    write(project,
          {"sentence": both, "citekey": COHORT, "passage": association, "locator": "Results"},
          {"sentence": both, "citekey": CLASS, "passage": "Example-drug increased hepatic "
           "injury", "locator": "Results"})  # fmt: skip
    found = claim_findings(project)
    assert [(one.code, one.message.split(", ")[0]) for one in found] == [
        ("passage-claim-stronger", f"passage 1 (@{COHORT}")]
    swap(project, both, f"Unlike @{COHORT}, we found no association of example-drug with "
         "hepatic injury.")
    against = f"Unlike @{COHORT}, we found no association of example-drug with hepatic injury."
    write(project, {"sentence": against, "citekey": COHORT, "passage": association,
                    "locator": "Results"})  # fmt: skip
    found = claim_findings(project)
    assert [(one.code, one.message.rsplit(": ", 1)[-1]) for one in found] == [
        ("passage-claim-stronger", "'no' is new")]
    assert "the sentence may say the opposite of what the passage says" in found[0].message


def test_a_sentence_written_twice_is_held_to_its_passage_in_each_place(project: Path) -> None:
    """Round 1 of #571: a passage belongs to every copy of its sentence, the main text's and
    the supplement's, and each copy that claims more is told where it stands."""
    cited = cited_claim(project, "Incidence differed by sex")
    supplement = project / "manuscript" / "supplementary" / "S1_code_lists.md"
    supplement.write_text(supplement.read_text(encoding="utf-8") + f"\n{cited}\n", "utf-8")
    found = claim_findings(project)
    assert sorted((f.code, f.path.name) for f in found) == [
        ("passage-claim-stronger", "S1_code_lists.md"), ("passage-claim-stronger", "main.md")]


@pytest.mark.parametrize("stage", ["design", "analysis", "drafting", "internal-review",
                                   "submission"])  # fmt: skip
def test_a_sentence_claiming_more_than_its_passage_warns_at_every_stage(
    project: Path, stage: str, capsys
) -> None:
    """D2.1 of 2026-11-06: a warning at every stage, like every other claim-strength
    finding."""
    cited_claim(project, "Incidence differed by sex")
    main(["check", str(project), "--json", "--stage", stage])
    printed = json.loads(capsys.readouterr().out)
    found = [f["severity"] for f in printed["findings"] if f["code"].startswith("passage-claim")]
    assert found == [WARN]


def test_a_persons_judgement_that_the_passage_supports_changes_nothing(project: Path) -> None:
    """D2.2 of 2026-11-06: the judgement stays as it is, and is read as before."""
    cited_claim(project, "Incidence differed by sex", support="supports",
                judged_by="Ada Example", judged_on="2026-11-06")
    assert [f.code for f in claim_findings(project)] == ["passage-claim-stronger"]
    assert report(project).counts["passages_judged"] == 1


@pytest.mark.parametrize(
    "how",
    ["not in its source", "no stored copy", "copy kept away", "sentence reworded"],
)
def test_a_passage_not_found_or_of_no_sentence_is_not_compared(project: Path, how: str) -> None:
    """Only a passage found in its work's stored source, whose sentence the manuscript still
    has: one not there fails already, one unchecked is not yet known to be the work's, and a
    stale one belongs to no sentence."""
    cited = cited_claim(project, "Incidence differed by sex",
                        passage=FINDING.replace(" meaningfully", "")
                        if how == "not in its source" else FINDING)  # fmt: skip
    if how == "no stored copy":
        (project / "literature" / "sources" / f"{COHORT}.txt").unlink()
    elif how == "copy kept away":
        from kept_away import keep_away

        keep_away(project, f"{COHORT}.txt", COHORT)
    elif how == "sentence reworded":
        swap(project, cited, cited.replace("differed", "varied"))
    assert claim_findings(project) == []
    expected = {"not in its source": "passage-not-in-source", "no stored copy":
                "passage-unchecked", "copy kept away": "passage-not-here",
                "sentence reworded": "passage-stale"}[how]  # fmt: skip
    assert expected in [f.code for f in report(project).findings]


def test_a_sentence_of_the_supplement_is_held_to_its_passage(project: Path) -> None:
    """Basile, 2026-10-21: the supplement is held to the same rules."""
    supplement = project / "manuscript" / "supplementary" / "S1_code_lists.md"
    cited = f"Incidence differed by sex [@{COHORT}]."
    supplement.write_text(supplement.read_text(encoding="utf-8") + f"\n{cited}\n", "utf-8")
    write(project, {"sentence": cited, "citekey": COHORT, "passage": FINDING,
                    "locator": "Results, paragraph 2"})  # fmt: skip
    [one] = claim_findings(project)
    assert (one.code, one.path) == ("passage-claim-stronger", supplement)
    assert supplement.read_text(encoding="utf-8").splitlines()[one.line - 1] == cited


def test_a_latex_sentence_is_held_to_its_passage_at_its_tex_line(project: Path) -> None:
    """A LaTeX manuscript's cited sentences are read as they print, each at its `.tex`
    line (step 8)."""
    folder = project / "manuscript"
    shutil.rmtree(folder)
    shutil.copytree(Path(__file__).parent / "data" / "latex" / "manuscript", folder)
    tex = folder / "main.tex"
    text = tex.read_text(encoding="utf-8")
    assert "\n\\section{Discussion}" in text
    tex.write_text(text.replace("\n\\section{Discussion}", "\nIncidence differed by sex "
                                f"\\cite{{{COHORT}}}.\n\n\\section{{Discussion}}", 1), "utf-8")
    write(project, {"sentence": f"Incidence differed by sex [@{COHORT}].", "citekey": COHORT,
                    "passage": FINDING, "locator": "Results, paragraph 2"})  # fmt: skip
    [one] = claim_findings(project)
    assert (one.code, one.path) == ("passage-claim-stronger", tex)
    assert tex.read_text(encoding="utf-8").splitlines()[one.line - 1].startswith(
        "Incidence differed by sex")


@pytest.mark.parametrize(
    "broken",
    [
        pytest.param({"support": "supports"}, id="a judgement with no judge"),
        pytest.param({"judged_by": "Ada Example"}, id="a judge with no judgement"),
        pytest.param({"support": "yes", "judged_by": "A", "judged_on": "2026-10-20"},
                     id="a judgement of no kind"),
        pytest.param({"passage": "  "}, id="a blank passage"),
        pytest.param({"locator": ""}, id="no locator"),
    ],
)  # fmt: skip
def test_the_schema_refuses_an_entry_that_says_less_than_it_must(
    project: Path, broken: dict
) -> None:
    write(project, entry(**broken))
    found = report(project)
    assert "schema-violation" in [f.code for f in found.failures]
    assert found.counts["cited_statements_with_passage"] == 0


def test_a_file_that_cannot_be_parsed_is_said(project: Path) -> None:
    (project / PASSAGES).write_text("passages: [unclosed\n", encoding="utf-8")
    [failed] = report(project).failures
    assert failed.code == "schema-violation" and "cannot parse" in failed.message


# ------------------------------------------------------------- the listing


def test_passages_lists_each_statement_and_writes_nothing(project: Path, capsys) -> None:
    before = sorted(p.read_bytes() for p in project.rglob("*") if p.is_file())
    assert main(["passages", str(project)]) == 0
    printed = capsys.readouterr().out
    assert "@fictionalClassSignal2019: passage 1, Abstract, Results: verified" in printed
    assert "@fictionalHepaticCohort2021: no passage (fictionalHepaticCohort2021.txt)" in printed
    assert printed.rstrip().endswith("a work they cite: 2 of 4; stale passages: 0")
    assert sorted(p.read_bytes() for p in project.rglob("*") if p.is_file()) == before


def test_passages_missing_lists_the_statements_with_none(project: Path, capsys) -> None:
    assert main(["passages", str(project), "--missing", "--json"]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert [s["line"] for s in listed["statements"]] == [113, 118]
    assert all(not c["passages"] for s in listed["statements"] for c in s["cites"])
    assert listed["statements"][0]["sentence"].startswith("The reporting odds ratio")


def test_passages_lists_a_stale_passage(project: Path, capsys) -> None:
    swap(project, "has been reported", "was reported")
    main(["passages", str(project), "--json"])
    [stale] = json.loads(capsys.readouterr().out)["stale"]
    assert (stale["number"], stale["why"]) == (1, "changed")


def test_passages_refuses_a_file_it_cannot_use(project: Path, capsys) -> None:
    write(project, entry(support="supports"))
    assert main(["passages", str(project)]) == 2
    assert "judged_by" in capsys.readouterr().err


# ------------------------------------------------------------- the co-author checker


def claim_items(root: Path) -> list[dict]:
    from manuscript_guard.checking.items import items_from
    from manuscript_guard.checking.produce import produce

    document, unread = produce(load_project(root)[0])
    assert unread == ()
    checked = items_from(document, root / "checks" / "items.json")
    return [item for item in checked.items if item["group"] == "claim"]


def first(items: list[dict]) -> dict:
    [item] = [i for i in items if i["sentences"][0]["text"].startswith("In a national cohort")]
    return item


def test_the_checker_shows_the_passage_and_its_locator_beside_the_sentence(
    project: Path,
) -> None:
    item = first(claim_items(project))
    [shown] = [e for e in item["evidence"] if "supporting this sentence" in (e["caption"] or "")]
    assert shown["text"] == "A signal was detected for the class as a whole"
    assert shown["caption"].endswith(": Abstract, Results")


def test_an_anchor_added_to_a_cited_sentence_leaves_its_item_as_it_was(project: Path) -> None:
    """The item is the sentence a co-author reads, and an anchor prints nothing: adding one
    gave the claim a new id, so an answer about it was lost, and showed it as `[ror]`."""
    before = first(claim_items(project))
    swap(project, CITED_END, "[@fictionalClassSignal2019]. {{method.ror}} The\nnational agency")
    after = first(claim_items(project))
    assert (after["id"], after["title"], after["digest"]) == (
        before["id"], before["title"], before["digest"])
    assert after["sentences"][0]["text"] == before["sentences"][0]["text"]
    assert "[ror]" not in json.dumps(after["sentences"]) and "method" not in after["title"]
    shown = [e for e in after["evidence"] if "supporting this sentence" in (e["caption"] or "")]
    assert len(shown) == 1


def test_a_passage_changed_after_a_co_author_read_it_changes_the_item(project: Path) -> None:
    """The evidence's words are in the digest (DESIGN.md, "What the digest covers"): an answer
    about the old passage is not one about the new."""
    before = first(claim_items(project))["digest"]
    write(project, entry(passage="A signal was detected for the class"))
    assert first(claim_items(project))["digest"] != before
    write(project, entry(locator="Abstract"))
    assert first(claim_items(project))["digest"] != before


def test_the_authors_judgement_is_not_shown_to_a_co_author(project: Path) -> None:
    """Shown, it would tell them the answer before they read; and its digest would refuse
    their answer for a judgement recorded after it."""
    before = first(claim_items(project))["digest"]
    # A judge named nowhere else in the example: Ada Example signs the cited work's exception,
    # which the page shows in full (#1051).
    write(project, judged("supports", by="Grace Judgement"))
    item = first(claim_items(project))
    assert item["digest"] == before
    assert "Grace Judgement" not in json.dumps(item) and "judged" not in json.dumps(item)


def test_a_passages_file_the_checker_cannot_use_is_said(project: Path) -> None:
    from manuscript_guard.checking.produce import produce

    write(project, entry(judged_by="Ada Example"))
    _document, unread = produce(load_project(project)[0])
    assert unread and "schema-violation" in unread[0]
