"""The gates that read the manuscript's text keep the pattern and the values of what they say
(`said`): G14 on the short forms, the notation, the spelling, the vocabulary and the names of
code, G6 on the writing, and the notes beside them."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from manuscript_guard.author_questions import Open
from manuscript_guard.contracts import load_project
from manuscript_guard.findings import Finding, Report
from manuscript_guard.gates import (
    author_questions,
    code_names,
    duplicates,
    interpretation,
    language,
    notation,
    spelling,
    summaries,
    vocabulary,
    writing,
)
from manuscript_guard.said import Said, filled, made_of
from manuscript_guard.stats import skew


def _passages(*texts: str) -> list[vocabulary.Passage]:
    files = [language._file(order, Path(f"file{order}.md"), text, [], False)
             for order, text in enumerate(texts)]  # fmt: skip
    return [vocabulary.Passage(f.path, f.text, f.printed, f.line_of) for f in files]


def _forms(*texts: str) -> Report:
    files = [language._file(order, Path(f"file{order}.md"), text, [], False)
             for order, text in enumerate(texts)]  # fmt: skip
    return language._judge(files, language._Known(*language._shipped()), Path("."))


def _only(report: Report, code: str) -> Finding:
    (found,) = [finding for finding in report.findings if finding.code == code]
    return found


def _pattern(said: str | None) -> str:
    """The pattern of what a finding says, which its values fill again to the same text."""
    assert isinstance(said, Said) and filled(said.pattern, said.values) == said
    return said.pattern


def test_how_often_a_thing_stands_has_a_pattern_for_one_and_for_several() -> None:
    assert [str(vocabulary.how_often(n)) for n in (1, 2, 40)] == ["once", "2 times", "40 times"]
    assert _pattern(vocabulary.how_often(1)) == "once"
    assert made_of(vocabulary.how_often(40)) == {"pattern": "{count} times",
                                                 "values": {"count": 40}}  # fmt: skip


def test_a_short_form_used_before_its_definition_gives_the_place_as_a_value() -> None:
    """The place is a value where the definition stands on another line, and words of the
    pattern where it stands on the same one."""
    used = "# Methods\n\nThe ROR was read."
    given = "The reporting odds ratio (ROR) is a ratio. The ROR is one."
    apart = _only(_forms(f"{used}\n\n{given}\n"), "abbreviation-used-before-defined")
    assert _pattern(apart.message) == "{short} is used here, and defined later at {place}"
    assert made_of(apart.message)["values"] == {"short": "ROR", "place": "file0.md:5"}
    beside = _only(_forms(f"{used} {given}\n"), "abbreviation-used-before-defined")
    assert _pattern(beside.message) == "{short} is used here, and defined later on the same line"
    listed = _only(_forms(f"{used}\n\n# Abbreviations\n\nROR: reporting odds ratio\n"),
                   "abbreviation-used-before-defined")  # fmt: skip
    assert made_of(listed.message)["values"]["place"] == {"pattern": "at {place}",
                                                          "values": {"place": "file0.md:7"}}


def test_two_meanings_of_a_short_form_are_values() -> None:
    finding = _only(_forms("# Methods\n\nThe reporting odds ratio (ROR) is one.\n\n"
                           "The rate of return (ROR) is one. The ROR is one.\n"),
                    "abbreviation-redefined")  # fmt: skip
    assert _pattern(finding.message) == (
        "{short} is defined as '{long}' here and as '{first}' {place}")
    assert made_of(finding.message)["values"] == {
        "short": "ROR", "long": "rate of return", "first": "reporting odds ratio",
        "place": {"pattern": "at {place}", "values": {"place": "file0.md:3"}}}  # fmt: skip
    assert _pattern(finding.hint) == "one short form, one meaning: a reader keeps the first"


def test_a_short_form_not_used_again_names_the_part_in_words_to_translate() -> None:
    finding = _only(_forms("# Methods\n\nThe reporting odds ratio (ROR) is one.\n"),
                    "abbreviation-unused")  # fmt: skip
    assert made_of(finding.message)["values"]["part"] == {"pattern": "main text", "values": {}}
    assert made_of(finding.hint)["values"] == {"long": "reporting odds ratio"}
    # With a digit it may be a name given once: a question, a sentence of its own.
    asked = _only(_forms("# Methods\n\nThe epidermal growth factor 2 (EGF2) is one.\n"),
                  "abbreviation-unused")  # fmt: skip
    question = made_of(asked.message)["values"]["question"]
    assert question["pattern"].startswith("Is it a name given once")
    assert asked.message.endswith(f"as G14 reads it. {question['pattern']}")


@pytest.mark.parametrize(("forms", "opens"), [
    (["QZX"], "{count} short form is used"), (["QZX", "QZY"], "{count} short forms are used"),
])  # fmt: skip
def test_the_question_on_the_forms_never_defined_lists_each_as_a_sentence(
    forms: list[str], opens: str
) -> None:
    text = "# Methods\n\n" + " ".join(f"The {form} was read." for form in forms) + "\n"
    question = _only(_forms(text), language.UNDEFINED)
    assert _pattern(question.message).startswith(opens)
    assert made_of(question.message)["values"] == {
        "count": len(forms),
        "forms": [{"pattern": "{short} at {place}",
                   "values": {"short": form, "place": "file0.md:3"}} for form in forms]}
    abstract = _only(_forms("# Abstract\n\nThe QZX was read.\n\n# Methods\n\nIt was.\n"),
                     language.UNDEFINED)  # fmt: skip
    (listed,) = made_of(abstract.message)["values"]["forms"]
    assert listed["pattern"] == "{short} at {place} (in the abstract)"


def test_words_latex_cannot_read_have_a_pattern_for_one_and_for_several() -> None:
    for count, opens in ((1, "{count} word here holds"), (2, "{count} words here hold")):
        file = SimpleNamespace(path=Path("main.tex"), typed="x\\'{}e y\\'{}e", text="",
                               unread=[(0, 6), (7, 13)][:count], line_of=lambda _offset: 1)
        (finding,) = language._not_read([file]).findings
        assert _pattern(finding.message).startswith(opens)
        assert made_of(finding.message)["values"] == {"count": count, "typed": '"x\\\\\'{}e"'}


def test_every_join_of_an_interval_has_its_words() -> None:
    """`_JOINS_SAID` holds each form `_JOINS` can read, or a finding on it would stop."""
    assert set(notation._JOINS_SAID) == set(notation._JOINS.values())
    assert all(said == form for form, said in notation._JOINS_SAID.items())


def test_notation_findings_give_the_forms_and_the_counts() -> None:
    report = notation.judge_notation(_passages(
        "# Results\n\nIt rose (P = 0.03; 95% CI 1.2 to 1.9), by 5mg.\n\nIt fell (P = 0.02; 95% CI "
        "1.1 to 1.4).\n\nIt held (P=0.04; 95% CI 1.3-1.8) for 10hours.\n"))  # fmt: skip
    sign = _only(report, "notation-sign-spacing")
    assert made_of(sign.message)["values"] == {
        "spaces": {"pattern": "no space around it", "values": {}},
        "times": {"pattern": "once", "values": {}}, "example": "'P=0.04'",
        "kept": {"pattern": "a space on each side of it", "values": {}},
        "kept_times": {"pattern": "{count} times", "values": {"count": 2}},
        "kept_example": "'P = 0.03'"}  # fmt: skip
    interval = _only(report, "notation-interval")
    assert made_of(interval.message)["values"]["join"] == {"pattern": "a hyphen", "values": {}}
    assert made_of(_only(report, "notation-unit").message)["values"]["examples"] == ["'5mg'"]
    assert made_of(_only(report, "notation-space-missing").message)["values"]["examples"] == [
        "'10hours'"]  # fmt: skip
    assert _pattern(notation._hint(False)) == notation._KEEP
    assert _pattern(notation._hint(True)) == (
        "{keep}, or the later of the two, since they are level")


def test_the_subject_of_a_notation_finding_is_the_form_as_it_was() -> None:
    """A key names the form in English, whatever the sentence says it in (`keys`)."""
    report = notation.judge_notation(_passages(
        "# Results\n\nIt rose (95% CI 1.2 to 1.9).\n\nIt held (95% CI 1.3-1.8).\n"))  # fmt: skip
    (finding,) = report.findings
    assert finding.subject == "a hyphen" and type(finding.subject) is str


def test_a_word_in_the_other_english_gives_both_and_why() -> None:
    declared = spelling.judge_spelling(
        _passages("# Methods\n\nThe anesthetized animals. The colour, the centre.\n"),
        "en-GB", [], Path("paper.yaml"))  # fmt: skip
    (finding,) = declared.findings
    assert made_of(finding.message)["values"] == {
        "word": "'anesthetized'", "theirs": {"pattern": "American", "values": {}},
        "instead": {"pattern": "{first} or {rest}",
                    "values": {"first": "'anaesthetised'", "rest": "'anaesthetized'"}},
        "times": {"pattern": "once", "values": {}},
        "english": {"pattern": "this paper is in {ours} English",
                    "values": {"ours": {"pattern": "British", "values": {}}}}}  # fmt: skip
    assert made_of(finding.hint) is None, "a hint with no value is its own pattern"
    undeclared = spelling.judge_spelling(
        _passages("# Methods\n\nThe color was read. The colour, the centre.\n"),
        None, [], Path("paper.yaml"))  # fmt: skip
    (finding,) = undeclared.findings
    assert made_of(finding.hint)["values"]["variant"] == "en-US"
    assert made_of(finding.message)["values"]["english"]["values"]["count"] == 2


def test_a_paper_in_the_other_english_lists_the_words_to_respell() -> None:
    american = "color tumor center fiber behavior favor hemoglobin estrogen labor honor rumor"
    words = [*american.split(), "anesthetized", "pediatric"]
    for some, more in ((words[:spelling.MANY], None), (words, 1)):
        report = spelling.judge_spelling(
            _passages(f"# Methods\n\nThe {' and the '.join(some)}.\n"), "en-GB", [],
            Path("paper.yaml"))  # fmt: skip
        values = made_of(_only(report, "spelling-not-as-declared").hint)["values"]
        assert values.get("more") == more and len(values["words"]) == min(len(some), 12)
        assert values["words"][0] == {
            "pattern": "{word} ({instead}, {times})",
            "values": {"word": "color", "instead": "colour",
                       "times": {"pattern": "once", "values": {}}}}  # fmt: skip


def test_both_endings_give_their_words_apart() -> None:
    report = spelling.judge_spelling(
        _passages("# Methods\n\nIt was randomised and randomised.\n\nIt was summarized.\n"),
        "en-GB", [], Path("paper.yaml"))  # fmt: skip
    finding = _only(report, "spelling-mixed")
    assert made_of(finding.message)["values"]["s_words"] == ["'randomised'"]
    assert made_of(finding.message)["values"]["z_words"] == ["'summarized'"]
    assert made_of(finding.hint)["values"] == {"ending": "-ize"}


def test_a_vocabulary_that_disagrees_and_a_term_given_up_give_their_terms() -> None:
    entries = [{"use": use, "avoid": ["subject"]} for use in ("person", "case", "patient")]
    (finding,) = vocabulary.judge_vocabulary([], entries, Path("paper.yaml")).findings
    assert finding.message == "'subject' is to give way to 'person', 'case' and 'patient'"
    assert made_of(finding.message)["values"]["terms"] == {
        "pattern": "{terms} and {last}",
        "values": {"terms": ["'person'", "'case'"], "last": "'patient'"}}  # fmt: skip
    (finding,) = vocabulary.judge_vocabulary(
        _passages("# Methods\n\nEach subject was read.\n"),
        [{"use": "patient", "avoid": ["subject"]}], Path("paper.yaml")).findings  # fmt: skip
    assert made_of(finding.message) == {
        "pattern": "{term} is used {times}; this paper's term is {kept}",
        "values": {"term": "'subject'", "times": {"pattern": "once", "values": {}},
                   "kept": "'patient'"}}  # fmt: skip


def test_a_name_of_code_says_what_it_is_in_a_sentence_of_its_own() -> None:
    prose = SimpleNamespace(path=Path("main.md"), text="age_at_onset", line_of=lambda _offset: 1)
    use = code_names._Use(0, 0, 12, prose, True)
    entry = code_names._Found("age_at_onset", code_names.VARIABLE, "Age at onset", [use, use])
    finding = code_names._finding(entry, "warn")
    assert finding.message == (
        "'age_at_onset' is the name of a variable in the data dictionary, which labels it 'Age at "
        "onset', and the reader has never seen it: it is used 2 times, first in a code span")
    values = made_of(finding.message)["values"]
    assert values["said"]["values"] == {"name": "'age_at_onset'", "label": "'Age at onset'"}
    assert values["where"] == {"pattern": "a code span", "values": {}}
    key = code_names._finding(code_names._Found("results.ror.point", code_names.KEY, "", [use]),
                              "warn")  # fmt: skip
    assert made_of(key.hint)["values"]["what"]["values"] == {"binding": "{{results.ror.point}}"}


def _written(project: Path, text: str, bib: str = "", *, submission: bool = False) -> Report:
    (project / "manuscript" / "main.md").write_text(text, encoding="utf-8")
    if bib:
        (project / "literature" / "references.bib").write_text(bib, encoding="utf-8")
    return writing.check_writing(load_project(project)[0], submission=submission)


def test_what_g6_found_and_why_are_values(project: Path) -> None:
    joiner = "\N{ZERO WIDTH SPACE}"
    report = _written(project, "# Methods\n\nWe analysed TODO reports. Studies have shown that it "
                      f"is so. {'It was read. ' * 30}The hepato{joiner}toxic one was "
                      "read [@zz1].\n",
                      "@article{zz1,\n  title = {A TODO title},\n}\n")  # fmt: skip
    typed, printed = [f for f in report.findings if f.code == "model-artefact"]
    assert made_of(typed.message)["values"]["found"] == "'TODO'"
    assert made_of(printed.message)["values"]["where"] == {
        "pattern": "the {field} of @{key}", "values": {"field": "title", "key": "zz1"}}  # fmt: skip
    vague = _only(report, "vague-attribution")
    assert _pattern(vague.message) == "{found} with no citation nearby"
    zero = _only(report, "zero-width-in-word")
    assert made_of(zero.message) == {
        "pattern": "{characters} inside the word {word}",
        "values": {"characters": ["U+200B"], "word": "'hepatotoxic'"}}  # fmt: skip
    assert zero.hint.endswith("; it fails at submission")


def test_a_reference_s_field_is_named_only_where_something_is_found_in_it(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A paper prints thousands of fields, and each one's name was made whether or not a
    finding was to say it."""
    made: list[str] = []
    real = writing.say
    monkeypatch.setattr(writing, "say", lambda pattern, /, **values: made.append(pattern)
                        or real(pattern, **values))  # fmt: skip
    _written(project, "# Methods\n\nIt was read [@zz1].\n",
             "@article{zz1,\n  title = {A title},\n  journal = {A journal},\n}\n")  # fmt: skip
    assert "the {field} of @{key}" not in made


def test_a_rate_is_said_with_its_numbers(project: Path) -> None:
    rules = SimpleNamespace(density=[], structure=[
        {"id": "dash", "pattern": "x", "per_1000": 2.5, "why": "x"}])  # fmt: skip
    (finding,) = writing._density(rules, [(Path("main.md"), "x x x", "x x x")], 600).findings
    assert finding.message == "dash: 3 in 600 words (5.0 per 1000, threshold 2.5)"
    assert made_of(finding.message)["values"] == {
        "rule": "dash", "count": 3, "words": 600, "rate": "5.0", "threshold": 2.5}  # fmt: skip


def test_a_mean_of_skewed_data_cites_the_rule_as_a_sentence_of_its_own() -> None:
    mean = SimpleNamespace(key="alt.mean", variable="alt", display="3.1", source=Path("r.json"))
    sd = SimpleNamespace(key="alt.sd", variable="alt", display="4.5", source=Path("r.json"))
    finding = summaries._finding(summaries.Held(mean, sd, 0, True))
    values = made_of(finding.message)["values"]
    assert values["mean"] == "alt.mean" and values["floor"] == "0"
    # The reason is a value of its own, however `stats/skew.py` makes it.
    assert finding.message.values["why"] == skew.said("3.1", "4.5", "0")
    assert made_of(finding.hint)["values"] == {"mean": "alt.mean"}


def test_an_entry_given_twice_gives_its_keys_and_the_identifier(project: Path) -> None:
    entry = "@book{%s,\n  title = {A book},\n  isbn = {978-3-16-148410-0},\n  volume = {2},\n}\n"
    (project / "literature" / "references.bib").write_text(
        "".join(entry % key for key in ("a", "b", "c")), encoding="utf-8")
    (finding,) = duplicates.check_duplicates(load_project(project)[0], {"a", "b", "c"}).findings
    assert finding.message == (
        "@a and @b and @c are one work, by the same ISBN (9783161484100, volume 2), and the "
        "reference list prints it once for each")
    values = made_of(finding.message)["values"]
    assert values["kind"] == "ISBN" and values["keys"]["pattern"] == "{first} and {rest}"
    assert values["value"] == {"pattern": "{isbn}, volume {volume}",
                               "values": {"isbn": "9783161484100", "volume": "2"}}  # fmt: skip


def test_an_open_question_names_the_authors_it_is_open_for() -> None:
    question = SimpleNamespace(id="x", ask="Who?", why="It is printed.", answered_in="authors.yaml")
    assert author_questions._asked(Open(question)) == "Who?"
    named = tuple(f"Author {n}" for n in range(1, 8))
    assert made_of(author_questions._asked(Open(question, named[:5]))) == {
        "pattern": "{question} (not given for {authors})",
        "values": {"question": "Who?", "authors": list(named[:5])}}  # fmt: skip
    assert made_of(author_questions._asked(Open(question, named))) == {
        "pattern": "{question} (not given for {authors} and {more} more)",
        "values": {"question": "Who?", "authors": list(named[:5]), "more": 2}}  # fmt: skip


@pytest.mark.parametrize(("bare", "verb"), [(1, "rests"), (2, "rest")])
def test_the_note_on_the_interpretation_counts_its_sentences(
    project: Path, monkeypatch: pytest.MonkeyPatch, bare: int, verb: str
) -> None:
    path = project / "manuscript" / "main.md"
    ones = [SimpleNamespace(path=path, line=n, sentence="It may.", rests=n >= bare)
            for n in range(3)]  # fmt: skip
    paper = SimpleNamespace(found=ones, headed=True, argues=True, first=path)
    monkeypatch.setattr(interpretation, "read_paper", lambda _project: paper)
    (finding,) = interpretation.check_interpretation(load_project(project)[0]).findings
    assert f"claim ladder {verb} on neither" in _pattern(finding.message)
    assert made_of(finding.message)["values"] == {"count": bare, "total": 3}
    assert made_of(finding.hint)["values"] == {"file": "manuscript/main.md"}
