"""A finding's sentence keeps its pattern and its values (`said`), so that it can be said in
another language without reading its English; and the list of the package's patterns."""

from __future__ import annotations

import copy
import json
import pickle
from pathlib import Path
from types import SimpleNamespace

from manuscript_guard.auditing.report import Item
from manuscript_guard.contracts.values import Value
from manuscript_guard.findings import Finding, Report
from manuscript_guard.gates.ai_use import Named, _listed, _sources
from manuscript_guard.gates.collection import _in_chain
from manuscript_guard.gates.custodian import _recovered, as_cells, recoverable
from manuscript_guard.gates.data_sources import _not_chosen, _page_text
from manuscript_guard.gates.data_statement import _given_as, _unpublished_hint
from manuscript_guard.gates.journal import _check_limits
from manuscript_guard.gates.journal_boxes import held
from manuscript_guard.gates.lookups import _details
from manuscript_guard.gates.numbers_file import _splits
from manuscript_guard.gates.statements import FUNDING, LABELLED, _missing_finding
from manuscript_guard.policy import apply_stage
from manuscript_guard.said import Said, anded, filled, in_turn, made_of, ored, reworded, say
from manuscript_guard.sent.keys import WITHHELD
from manuscript_guard.text.boxes import Found
from manuscript_guard.text.sections import STATEMENTS, Counts, LeftOut, left_out_said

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


def test_parts_joined_by_a_word_are_each_a_sentence_still() -> None:
    parts = [say("volume {volume}", volume="3"), "doi:10.1/x", say("no identifier")]
    assert anded(parts) == "volume 3 and doi:10.1/x and no identifier"
    assert ored(parts) == "volume 3 or doi:10.1/x or no identifier"
    assert in_turn(parts) == "volume 3; doi:10.1/x; no identifier"
    assert made_of(in_turn(parts[:2])) == {"pattern": "{first}; {rest}", "values": {
        "first": {"pattern": "volume {volume}", "values": {"volume": "3"}},
        "rest": "doi:10.1/x"}}  # fmt: skip
    assert anded(parts[:1]) is parts[0] and anded([]) == ored([]) == in_turn([]) == ""


def test_hundreds_of_parts_are_written_as_json() -> None:
    """A few long readings of one entry can give as many quotes that are not found."""
    parts = [say("quote {n}", n=n) for n in range(2000)]
    for joined, between in ((in_turn(parts), "; "), (anded(parts), " and "), (ored(parts), " or ")):
        assert joined == between.join(parts)
        said = json.loads(json.dumps(_finding(joined).as_dict()))["said"]["message"]
        assert str(said).count("'quote {n}'") == 2000


def test_a_finding_on_a_cited_work_says_each_part_apart(tmp_path) -> None:
    """Two things wrong with one reference: one message, as before, with a pattern for each."""
    [found] = _details("key", {"volume": "3", "pages": "12-19"},
                       {"volume": "4", "page": "21-28", "article_number": "e7"}, tmp_path)
    assert found.message == ("@key: volume 3, registered 4; first page or number 12, "
                             "registered 21 or e7")  # fmt: skip
    said = found.as_dict()["said"]["message"]
    assert said["pattern"] == "@{citekey}: {said}"
    assert [said["values"]["said"]["values"][part]["pattern"] for part in ("first", "rest")] == [
        "volume {cited}, registered {registered}",
        "first page or number {cited}, registered {registered} or {number}",
    ]


def test_a_journal_s_limit_says_what_it_counts_and_what_it_leaves_out_apart() -> None:
    """Words and displays are two patterns, for a language that has no plural in a letter."""
    left = (LeftOut("boxes", "Highlights", 55), LeftOut("keywords", "Keywords", 11),
            LeftOut(STATEMENTS, "Funding", 20), LeftOut(STATEMENTS, "Ethics", 30))  # fmt: skip
    counts = Counts(90, 1200, 1290, (), tables=2, figures=4, left_out=left)
    limits = {"main_text_words": 1000, "figures": 3}
    words, figures = _check_limits({"limits": limits}, counts, Path("j.yaml")).findings
    assert (words.message, words.hint) == (
        "main text: 1200 words, limit 1000, leaving out the Highlights (55), the Keywords (11) "
        "and 2 statements (50)", "200 words over")  # fmt: skip
    assert (figures.message, figures.hint) == ("figures: 4, limit 3", "1 over")
    said = words.as_dict()["said"]["message"]
    assert said["pattern"] == "{label}: {value} words, limit {limit}{after}"
    apart = said["values"]["after"]["values"]["said"]
    assert apart["pattern"] == "{first} and {last}"
    boxes, last = apart["values"]["first"], apart["values"]["last"]
    assert [one["pattern"] for one in boxes] == ["the {title} ({words})"] * 2
    assert last["pattern"] == "{count} statements ({words})"
    assert left_out_said(left[:1]) == "the Highlights (55)" and left_out_said(()) == ""
    assert left_out_said(left[2:3]) == "1 statement (20)"


def test_a_box_s_item_over_two_limits_says_each_apart() -> None:
    entry = {"id": "key-points", "item_max_chars": 10, "item_max_words": 2, "items_min": 2}
    box = Found("key-points", "Key points", 4, ("one two three",), "one two three")
    few, long = held(entry, box, Path("main.md"), "WARN")
    assert few.message == "the box key-points has 1 item(s); the journal asks for at least 2"
    assert long.message == ("item 1 of the box key-points is 13 characters, limit 10 and "
                            '3 words, limit 2: "one two three"')  # fmt: skip
    over = long.as_dict()["said"]["message"]["values"]["over"]["values"]
    assert [over[part]["pattern"] for part in ("first", "rest")] == [
        "{count} characters, limit {limit}", "{count} words, limit {limit}"]  # fmt: skip


def test_a_missing_statement_says_what_is_recorded_and_what_to_write_apart() -> None:
    recorded = say("authors.yaml records {records}", records="Ada Example: ANR-1")
    found = _missing_finding(FUNDING, None, "FAIL", recorded, how=LABELLED)
    assert found.hint == (
        "name each funder and grant, or say that the work received no funding, under a heading "
        'such as "Funding" or in a paragraph labelled "Funding:"; authors.yaml records Ada '
        "Example: ANR-1; a label of it has only a comment or a placeholder after it: write the "
        'statement after its label ("Funding: ..."); the submission-pack skill drafts the '
        "declarations from authors.yaml")  # fmt: skip
    patterns = json.dumps(found.as_dict()["said"]["hint"])
    for words in ("{write}, under a heading such as", "authors.yaml records {records}",
                  "a label of it has only a comment", "the submission-pack skill drafts"):
        assert words in patterns
    assert _missing_finding(FUNDING, None, "FAIL", "").hint.count("; ") == 1


def test_models_on_record_say_where_each_was_found_apart() -> None:
    one = Named("model-a", ("model-a",), ("reviews/1.yaml",), "a provider")
    two = Named("model-b", ("model-b",), ("ai_use", "reviews/1.yaml", "reviews/2.yaml"))
    assert _listed([one, two]) == ["model-a (a provider)", "model-b"]
    said = _sources([one, two])
    assert said == "model-a: reviews/1.yaml; model-b: ai_use and 2 more"
    assert made_of(said)["values"]["rest"]["pattern"] == "{model}: {source} and {count} more"


def test_a_copy_keeps_what_the_sentence_was_made_of() -> None:
    said = say("{count} rows", count=2)
    for again in (copy.copy(said), copy.deepcopy(said), pickle.loads(pickle.dumps(said))):
        assert again == said and isinstance(again, Said) and made_of(again) == made_of(said)


def test_names_in_a_chain_say_the_word_between_them_apart() -> None:
    assert _in_chain(["a"]) == "a" and _in_chain(["a", "b", "a"]) == "a from b from a"
    assert _given_as(["x", "y", "z"]) == "x and as y and as z"
    assert made_of(_in_chain(["a", "b"])) == {
        "pattern": "{first} from {rest}", "values": {"first": "a", "rest": "b"}}  # fmt: skip


def test_a_count_worked_out_says_the_line_it_is_read_from_apart() -> None:
    """One other count leaves it, and several leave it: a pattern for each."""

    def found(*rows: tuple[str, str]) -> Finding:
        table = SimpleNamespace(columns=["", "Cases"], rows=[("Women", "<5"), *rows])
        (one,) = recoverable(as_cells(table), 5)
        return _recovered("table.sex", one, Path("main.md"), 3, declared=False)

    several = found(("Men", "10"), ("Others", "7"), ("Total", "20"))
    assert several.message == (
        "table.sex: <5 in row 'Women', column 'Cases' can only be 3: the 'Total' row, column "
        "'Cases', prints 20, and the other 2 rows above it leave 3 of it, if the total is the sum "
        "of the counts beside it, which nothing declares")  # fmt: skip
    said = several.as_dict()["said"]["message"]["values"]["said"]
    assert said["pattern"].endswith("and the other {others} {parts} leave {value} of it")
    assert said["values"]["parts"]["pattern"] == "rows above it"
    assert said["values"]["name"]["pattern"] == "row {row}, column {column}"
    one = found(("Men", "10"), ("Total", "13"))
    assert "and the other row above it leaves 3 of it, if the total" in one.message
    said = one.as_dict()["said"]["message"]["values"]["said"]
    assert said["pattern"].endswith("and the other {part} leaves {value} of it")


def test_a_dataset_not_chosen_says_what_the_record_made_of_it_apart() -> None:
    fragment = SimpleNamespace(path=Path("results/a.json"), generated_by="a.py", generated_at="")
    document = {"decision": {"rejected": [{"source": "faers"}]}, "candidates": []}
    found = _not_chosen("faers", fragment, document, ["vigibase", "eudra"])
    assert found.message == (
        "dataset 'faers', which a.json declares, is not a source the record of data sources chose "
        "(vigibase, eudra); the record rejected it")  # fmt: skip
    values = found.as_dict()["said"]["message"]["values"]
    assert values["first"]["values"]["picked"] == ["vigibase", "eudra"]
    assert values["rest"]["pattern"] == "the record rejected it"
    plain = _not_chosen("other", fragment, document, ["vigibase"])
    assert str(plain.message).endswith("chose (vigibase)")


def test_a_page_not_stored_and_one_not_read_are_two_patterns(tmp_path) -> None:
    from manuscript_guard.data_sources import page_path

    project, found = SimpleNamespace(root=tmp_path), []
    stored = page_path(project, "one.txt")
    assert _page_text(project, "one.txt", {"name": "S"}, stored, found) is None
    stored.parent.mkdir(parents=True)
    stored.write_bytes(b"\xff\xfe\x00")
    assert _page_text(project, "one.txt", {"name": "S"}, stored, found) is None
    gone, unread = (one.as_dict()["said"]["message"] for one in found)
    assert gone["pattern"] == "{name}: the page {page} is not stored, so its quotes are not checked"
    assert "cannot be read: {error}, so" in unread["pattern"] and unread["values"]["error"]


def test_what_to_do_of_a_deposit_not_published_is_said_in_three_parts() -> None:
    receipt = {"target": "zenodo", "bundle": "release"}
    hint = _unpublished_hint(receipt, ["a", "b"], cited=False)
    assert "then cite @a or @b in the text by its key" in hint and hint.count("; ") == 2
    patterns = json.dumps(made_of(hint))
    for words in ("publish the deposit (`manuscript-guard deposit --target {target}",
                  "then cite {named} in the text", "{first} or {rest}",
                  "or, where the paper is deposited elsewhere"):  # fmt: skip
        assert words in patterns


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
