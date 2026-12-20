"""A finding's sentence keeps its pattern and its values (`said`), so that it can be said in
another language without reading its English; and the list of the package's patterns."""

from __future__ import annotations

import copy
import json
import pickle
from pathlib import Path

from manuscript_guard.auditing.report import Item
from manuscript_guard.contracts.values import Value
from manuscript_guard.findings import Finding, Report
from manuscript_guard.gates.numbers_file import _splits
from manuscript_guard.policy import apply_stage
from manuscript_guard.said import Said, filled, made_of, reworded, say
from manuscript_guard.sent.keys import WITHHELD

TOKEN = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"


def test_a_sentence_is_the_english_it_was_with_what_it_was_made_of() -> None:
    said = say("{count} numbers of {file} are bound to nothing: {left}", count=3,
               file="main.md", left=["1.2", "3.4"])  # fmt: skip
    assert said == "3 numbers of main.md are bound to nothing: 1.2, 3.4"
    assert isinstance(said, str)
    assert made_of(said) == {
        "pattern": "{count} numbers of {file} are bound to nothing: {left}",
        "values": {"count": 3, "file": "main.md", "left": ["1.2", "3.4"]},
    }


def test_a_brace_of_the_text_is_doubled_in_the_pattern() -> None:
    assert say("write {{{{results.{key}}}}} or {{x}}", key="n") == "write {{results.n}} or {x}"


def test_a_value_is_put_in_as_it_is_whatever_it_holds() -> None:
    """A manuscript's own braces are no place in the pattern, and no backslash is read."""
    assert say("{text} of {file}", text=r"{file} \1 {{", file="a") == r"{file} \1 {{ of a"


def test_words_that_change_in_another_language_are_a_sentence_of_their_own() -> None:
    said = say("the {kind} is cited nowhere", kind=say("figure"))
    assert said == "the figure is cited nowhere"
    assert made_of(said)["values"] == {"kind": {"pattern": "figure", "values": {}}}


def test_a_sentence_keeps_the_values_its_own_pattern_names() -> None:
    """A call that chooses between two patterns gives the values of both."""
    for level, values in ((None, {"key": "or.x"}), ("95%", {"level": "95%", "key": "or.x"})):
        said = say("the {level} interval of {key}" if level else "the interval of {key}",
                   level=level, key="or.x")  # fmt: skip
        assert made_of(said)["values"] == values


def test_a_sentence_with_no_values_says_nothing_more_of_itself() -> None:
    assert made_of(say("no file {{here}}")) is None
    assert "said" not in _finding(say("no file")).as_dict()


def test_a_copy_keeps_what_the_sentence_was_made_of() -> None:
    said = say("{count} rows", count=2)
    for again in (copy.copy(said), copy.deepcopy(said), pickle.loads(pickle.dumps(said))):
        assert again == said and isinstance(again, Said) and made_of(again) == made_of(said)


def _finding(message: str, hint: str | None = None) -> Finding:
    return Finding(gate="G2", code="unclassified-number", message=message, hint=hint)


def test_json_gives_the_pattern_and_the_values_of_what_a_finding_says() -> None:
    plain = _finding("3 rows of t.csv are empty", "fill them").as_dict()
    made = _finding(say("{count} rows of {file} are empty", count=3, file="t.csv"),
                    "fill them").as_dict()  # fmt: skip
    assert "said" not in plain, "a text with no values is its own pattern"
    assert made.pop("said") == {"message": {
        "pattern": "{count} rows of {file} are empty", "values": {"count": 3, "file": "t.csv"}}}
    assert json.dumps(made) == json.dumps(plain), "and nothing else of it changes, its key too"


def test_a_finding_not_due_yet_keeps_the_pattern_of_what_it_says() -> None:
    text = say("{text} is not bound to any source", text="'5'")
    report = Report((Finding("G2", "unclassified-number", text),))
    found = apply_stage(report, "design")[0].findings[0]
    assert found.message == "'5' is not bound to any source  [not due until drafting]"
    assert found.as_dict()["said"]["message"] == {
        "pattern": "{said}  [not due until {due}]",
        "values": {"said": made_of(text), "due": "drafting"}}  # fmt: skip


def test_some_values_are_words_of_the_english_yet() -> None:
    """A value's display maths is named by a text and not by a sentence of its own."""
    assert made_of(_splits(_value("a\nb"))) is None
    assert isinstance(_splits(_value("a\nb")), Said)
    assert not isinstance(_splits(_value("$$x$$")), Said)


def _value(display: str) -> Value:
    return Value(key="a.b", value=display, display=display, origin="results", source=Path("a"))


def test_an_audit_gives_no_pattern_yet() -> None:
    """As written in Known gaps: an audit's and a compare's items are `Item`s."""
    item = Item("numbers", "audit", "c", say("{count} rows", count=3), "WARN", True)
    assert item.as_dict()["message"] == "3 rows" and "said" not in item.as_dict()


def test_a_key_is_withheld_from_the_values_as_from_the_text() -> None:
    made = _finding(say("{file} holds {text}", file="a.R", text=TOKEN)).as_dict()
    assert TOKEN not in json.dumps(made) and WITHHELD in made["message"]
    assert made["said"]["message"]["values"]["file"] == "a.R"
    nested = _finding(say("in {place}", place=say("the line {line}", line=TOKEN))).as_dict()
    assert TOKEN not in json.dumps(nested)
    listed = _finding(say("found {all}", all=["x", TOKEN])).as_dict()
    assert TOKEN not in json.dumps(listed)


def test_a_key_seen_only_in_the_whole_sentence_takes_the_values_with_it() -> None:
    secret = "hunter2-Xy7!pQ"
    made = _finding(say('password = "{text}"', text=secret)).as_dict()
    assert secret not in json.dumps(made)


def test_a_sentence_reworded_in_its_values_keeps_its_pattern() -> None:
    """A hint's binding is written as a LaTeX manuscript writes it: the words are the same."""

    def latex(text: str) -> str:
        return text.replace("{{results.n}}", r"\\mg{results.n}")

    inner = say("write {binding}", binding="{{results.n}}")
    said = reworded(say("{first}, or reword it", first=inner), latex)
    assert said == r"write \\mg{results.n}, or reword it"
    assert made_of(said)["values"]["first"]["pattern"] == "write {binding}"
    in_the_words = reworded(say("write {{{{results.n}}}} in {file}", file="a.tex"), latex)
    assert in_the_words == r"write \\mg{results.n} in a.tex" and made_of(in_the_words) is None


def test_a_pattern_filled_again_gives_the_text() -> None:
    said = say("{a} {{b}} {c}", a=1, c=say("{d}s", d="x"))
    assert filled(said.pattern, said.values) == said == "1 {b} xs"
