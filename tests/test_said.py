"""A finding's sentence keeps its pattern and its values (`said`), so that it can be said in
another language without reading its English; and the list of the package's patterns."""

from __future__ import annotations

import copy
import json
import pickle
from pathlib import Path
from types import SimpleNamespace

import pytest

from manuscript_guard.auditing import abstract
from manuscript_guard.auditing.cited import CitedRead
from manuscript_guard.auditing.gates import KNOWN, _putting_back, for_an_audit
from manuscript_guard.auditing.paragraphs import Paragraph
from manuscript_guard.auditing.pdf import Place
from manuscript_guard.auditing.report import Item, _cited_said, _entries_said
from manuscript_guard.cli import main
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
from manuscript_guard.lookup.http import NOT_ASKED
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


@pytest.mark.parametrize(("display", "said"), [
    ("a\nb", "a line break"),
    ("$$x$$", "display maths"),
    ("a <div> b", "an HTML block tag"),
    ("\\begin{align} b", "a LaTeX environment"),
])  # fmt: skip
def test_what_splits_a_paragraph_is_said_in_words_of_ours(display: str, said: str) -> None:
    assert _splits(_value(display)) == said
    assert isinstance(_splits(_value(display)), Said)


def _value(display: str) -> Value:
    return Value(key="a.b", value=display, display=display, origin="results", source=Path("a"))


def test_an_audit_s_item_gives_its_pattern_as_a_finding_does() -> None:
    item = Item("numbers", "audit", "c", say("{count} rows", count=3), "WARN", True)
    assert item.as_dict()["message"] == "3 rows"
    assert item.as_dict()["said"] == {"message": {"pattern": "{count} rows",
                                                  "values": {"count": 3}}}  # fmt: skip
    plain = Item("numbers", "audit", "c", "no rows", "WARN", True, hint="read it again")
    assert "said" not in plain.as_dict()


def test_the_abstract_s_questions_and_notes_give_their_pattern() -> None:
    """Each question is one sentence, what the audit saw a sentence of its own inside it; a
    heading or a number is a value."""
    asked = made_of(abstract.asked_only_in(
        "5000", [(("Discussion", "Limitations"), "line 3"), (("Conclusion",), "line 9")],
        ("12", "4.5")))  # fmt: skip
    seen = asked["values"]["seen"]
    assert seen["pattern"].startswith("Of {number} in the Abstract, {parts} are found only {where}")
    assert seen["values"]["where"]["values"]["first"] == {
        "pattern": "under {headings} ({place})",
        "values": {"headings": ['"Discussion"', '"Limitations"'], "place": "line 3"}}  # fmt: skip
    assert asked["values"]["flags"]["pattern"] == "{first} or {rest}"
    one = made_of(abstract.asked_only_in("5000", [(("Discussion",), "line 3")], ("12",)))
    assert one["values"]["seen"]["pattern"].startswith("Of {number} in the Abstract, {parts} is")
    assert made_of(abstract.ask_background("15")) == {
        "pattern": "{number} in the Abstract's Background is given nowhere in the paper. Is it "
                   "from the literature? The Introduction should give it, with its source.",
        "values": {"number": "15"}}  # fmt: skip
    assert made_of(abstract.ASK_NO_RESULTS)["values"]["seen"]["values"] == {
        "names": abstract._NAMES}  # fmt: skip
    assert made_of(abstract._answered(None, "Findings")[1]) == {
        "pattern": '--results "{title}": no heading is "{title}"',
        "values": {"title": "Findings"}}  # fmt: skip


def test_the_forms_and_names_the_audit_lists_give_their_pattern() -> None:
    """The audit's one finding on the short forms left undefined, its note where each is on the
    list, and its one finding on the names from the code: a form, a name, where each is left
    undefined, the forms passed over and the list's sources are values."""
    from manuscript_guard.auditing import code_names, undefined

    def form(name: str, scope: str) -> Finding:
        return Finding(gate="G14", code=undefined.CODE, severity="WARN", path="m.md", line=3,
                       message=f"{name} is used 2 times in the {scope} as G14 reads it, and "
                               "not defined there")  # fmt: skip

    (one,) = undefined.one_finding(
        [form("XYZ", "abstract"), form("XYZ", "supplement"), form("QQQ", "main text"),
         form("HIV", "main text")])  # fmt: skip
    assert one.as_dict()["code"] == undefined.CODE
    said = made_of(one.message)
    assert said["pattern"] == "{head}, then {rest}; {more}. {ask}"
    assert said["values"]["head"] == {
        "pattern": "{count} short forms are used and never defined as G14 reads the paper: "
                   "'{form}' (in {scopes}) here",
        "values": {"count": 2, "form": "XYZ", "scopes": {
            "pattern": "{first} and {rest}",
            "values": {"first": {"pattern": "the abstract", "values": {}},
                       "rest": {"pattern": "the supplement", "values": {}}}}}}  # fmt: skip
    assert said["values"]["rest"] == ["QQQ"]
    assert said["values"]["more"]["pattern"].startswith("1 more passed over ({forms})")
    assert said["values"]["ask"]["pattern"] == undefined.ASK
    (noted,) = undefined.one_finding([form("HIV", "main text"), form("MRI", "main text")])
    assert made_of(noted.message)["values"]["rest"] == "MRI"
    assert made_of(noted.message)["pattern"].startswith(
        "{count} short forms used and not defined were passed over: '{form}' here, then {rest}")
    names = [Finding(gate="G14", code=code_names.CODE, severity="WARN", path="m.md", line=3,
                     message=f"'{name}' is written with underscores") for name in ("a_b", "c_d")]
    (listed,) = code_names.one_finding(names)
    assert made_of(listed.message) == {
        "pattern": "{count} names are written the way names in code are, as G14 reads the "
                   "paper: '{name}' here, then {rest}",
        "values": {"count": 2, "name": "a_b", "rest": ["c_d"]}}  # fmt: skip


def test_the_latex_reader_s_refusals_give_their_pattern() -> None:
    """What the LaTeX reader does not read, a block it skips, a file that inputs itself, and
    the finding of each with the files read past it: the command, the file and the count are
    values, and each reason a sentence of its own."""
    from manuscript_guard.build.latex_check import _said
    from manuscript_guard.text.latex.mask import read
    from manuscript_guard.text.latex.structure import read_tree

    (refused,) = read("a \\catcode`\\@=11 b", body=True).refusals
    assert made_of(refused.message) == {
        "pattern": "{what} is not read: {why}",
        "values": {"what": "\\catcode",
                   "why": {"pattern": "it changes how characters are read",
                           "values": {}}}}  # fmt: skip
    (skipped,) = read("a \\makeatletter b \\makeatother c", body=True).skipped
    assert made_of(skipped.message)["pattern"] == "{why}, up to its {closer}"
    assert made_of(skipped.message)["values"]["closer"] == "\\makeatother"
    (unclosed,) = read("a {b", body=True).refusals
    document = read_tree({"main.tex": "\\documentclass{article}\\begin{document}\\input{a}"
                                      "\\end{document}", "a.tex": "x \\input{a}"})  # fmt: skip
    ((_path, cycle),) = document.refusals
    assert made_of(cycle.message) == {
        "pattern": "{file} inputs itself, through {chain}",
        "values": {"file": "a.tex", "chain": "main.tex > a.tex > a.tex"}}  # fmt: skip
    said = _said("main.tex", unclosed, ["b.tex", "a.tex"])
    assert said == ("manuscript/main.tex: a brace is not closed; the 2 files its inputs past it "
                    "reach, manuscript/a.tex, manuscript/b.tex, are read as body under no heading")
    assert made_of(said) == {
        "pattern": "manuscript/{path}: {refusal}; {inputs}",
        "values": {"path": "main.tex",
                   "refusal": {"pattern": "{opened} is not closed",
                               "values": {"opened": {"pattern": "a brace", "values": {}}}},
                   "inputs": {"pattern": "the {count} files its inputs past it reach, {names}, "
                                         "are read as body under no heading",
                              "values": {"count": 2,
                                         "names": ["manuscript/a.tex",
                                                   "manuscript/b.tex"]}}}}  # fmt: skip


def test_a_conflict_with_the_abstract_says_its_place_apart(tmp_path, capsys) -> None:
    paper = tmp_path / "paper.md"
    paper.write_text("# Abstract\n\nThe odds ratio was 1.52 (95% CI 1.10 to 2.10).\n\n"
                     "# Methods\n\nWe fitted a model.\n\n# Results\n\nThe odds ratio was "
                     "1.52 (95% CI 1.10 to 2.01).\n", encoding="utf-8")  # fmt: skip
    main(["audit", str(paper), "--json"])
    found = json.loads(capsys.readouterr().out)["findings"]
    conflict = next(f for f in found if f["code"] == "abstract-conflict")
    assert conflict["message"] == (
        "the Abstract gives odds ratio 1.52 (95% CI 1.10 to 2.10), and where the paper reports, "
        "line 11 gives odds ratio 1.52 (95% CI 1.10 to 2.01)")
    assert conflict["said"]["message"] == {
        "pattern": "the Abstract gives {given}, and where the paper reports, {place} gives {other}",
        "values": {"given": "odds ratio 1.52 (95% CI 1.10 to 2.10)",
                   "place": {"pattern": "line {line}", "values": {"line": 11}},
                   "other": "odds ratio 1.52 (95% CI 1.10 to 2.01)"}}  # fmt: skip


def test_audit_and_compare_give_what_they_say_apart(tmp_path, capsys) -> None:
    """A place in a file is a sentence of its own, with its heading beside it."""
    text = ("# Abstract\n\nWe saw 12 of 400 patients.\n\n# Methods\n\nWe counted.\n\n"
            "# Results\n\nThere were 12 of 400 patients, and 37 more.\n")  # fmt: skip
    old, paper, outputs = (tmp_path / name for name in ("v1.md", "v2.md", "out.csv"))
    paper.write_text(text, encoding="utf-8")
    old.write_text(text.replace(", and 37 more", ""), encoding="utf-8")
    outputs.write_text("n\n400\n12\n", encoding="utf-8")

    def said(*argv: str) -> dict:
        main([*argv, "--json"])
        found = json.loads(capsys.readouterr().out)["findings"]
        return {(f["code"], f["message"]): f.get("said", {}).get("message") for f in found}

    audited = said("audit", str(paper), "--against", str(outputs))
    assert audited["not-found", "37 is in no output given"] == {
        "pattern": "{number} is in no output given", "values": {"number": "37"}}  # fmt: skip
    found = audited["abstract-found", "12 in the Abstract is found at line 11 (Results)"]
    assert found["pattern"] == "{number} in the Abstract is found at {place}"
    assert found["values"]["place"] == {
        "pattern": "{place} ({heading})",
        "values": {"place": {"pattern": "line {line}", "values": {"line": 11}},
                   "heading": "Results"}}  # fmt: skip
    compared = said("compare", str(old), str(paper))
    assert compared["abstract-found", "Abstract against Results: 12 in the Abstract is found at "
                    "line 11 (Results)"]["values"] == {
        "section": {"pattern": "Abstract against Results", "values": {}},
        "finding": {"pattern": "{number} in the Abstract is found at {place}",
                    "values": {"number": "12", "place": found["values"]["place"]}}}  # fmt: skip


def test_compare_s_letter_comments_and_versions_give_their_pattern() -> None:
    """A comment's name, the lines a letter names a table on, what a quotation is, a
    paragraph whose quotations cannot be paired, a version's displays not numbered and how a
    PDF was read: the numbers, the names and the file are values, and each kind its pattern."""
    from manuscript_guard.auditing import pdf
    from manuscript_guard.comparing import letters, versions

    names = [name for name, _line, _text in letters.comment_items_of("1. One.\n2. Two.\n")]
    assert [made_of(name) for name in names] == [
        {"pattern": "comment {number}", "values": {"number": "1"}},
        {"pattern": "comment {number}", "values": {"number": "2"}}]  # fmt: skip
    one, many = letters._lines([4, 4]), letters._lines([4, 9, 4])
    assert (one, many) == ("line 4", "lines 4, 9")
    assert made_of(many) == {"pattern": "lines {lines}", "values": {"lines": [4, 9]}}
    message, _severity = letters.SAID[letters.NOT_NEW]
    assert message.pattern == "quoted as revised, but v1 had it: both versions hold it"
    unpaired = letters._unpaired(say("this comment"))
    assert unpaired.startswith("the straight quotation marks in this comment cannot be paired")
    assert made_of(unpaired)["values"] == {"where": {"pattern": "this comment", "values": {}}}
    note = versions._not_numbered("figures")
    assert note.startswith("its figures are not numbered here: a figure LaTeX numbers")
    assert note.pattern == note and made_of(note) is None
    read = SimpleNamespace(pages=1, numbered=False, paragraphs=False, path=Path("v2.pdf"),
                           reader="pdftotext 4.04")  # fmt: skip
    described = pdf.described(read)
    assert described == ("v2.pdf: read by pdftotext 4.04, 1 page; each place is a page and a line "
                         "counted down that page's text as read, its running head and page "
                         "number left out")  # fmt: skip
    assert made_of(described)["values"]["pages"] == {"pattern": "{count} page",
                                                     "values": {"count": 1}}  # fmt: skip


def test_a_gate_s_finding_keeps_its_pattern_in_an_audit(tmp_path) -> None:
    """What an audit says otherwise is in the values alone, a file of the folder the paper is
    read in; where its own words change too, the text is given with no pattern."""
    paper = tmp_path / "paper.md"
    back = _putting_back(tmp_path / "manuscript", {"main.md": paper})
    made = _finding(say("defined later at {place}", place="manuscript/main.md:26"))
    put = back(made)
    assert put.message == "defined later at paper.md:26"
    assert made_of(put.message) == {"pattern": "defined later at {place}",
                                    "values": {"place": "paper.md:26"}}  # fmt: skip
    worded = back(_finding(say("at manuscript/main.md:26, {count} words", count=3)))
    assert worded.message == "at paper.md:26, 3 words" and made_of(worded.message) is None


@pytest.mark.parametrize(("said", "text", "made"), [
    (say("{respell}. If the paper is in {theirs} English, set english_variant: {variant} in "
         "paper.yaml", respell=say("respell it, or list that one word under `language: "
                                   "accepted_spellings:` in paper.yaml if it is a name"),
         theirs=say("British"), variant="en-GB"),
     f"respell it, or give it to the audit as {KNOWN} if it is a name. If the paper is in "
     'British English, choose British English (on the page, "English of the paper"; on the '
     "command line, --english british)",
     {"pattern": "{respell}. If the paper is in {theirs} English, choose {chosen} English (on the "
                 'page, "English of the paper"; on the command line, --english {flag})',
      "values": {"respell": {"pattern": f"respell it, or give it to the audit as {KNOWN} if it is "
                                        "a name", "values": {}},
                 "theirs": {"pattern": "British", "values": {}},
                 "chosen": {"pattern": "British", "values": {}}, "flag": "british"}}),
    (say("{count} words; paper.yaml says english_variant: {variant}", count=3, variant="en-US"),
     "3 words; the audit holds the paper to American English",
     {"pattern": "{count} words; the audit holds the paper to {chosen} English",
      "values": {"count": 3, "chosen": {"pattern": "American", "values": {}}}}),
    # A value in which the author's own words name the setting, or no English: as before.
    (say("the hint is '{quoted}'", quoted="set english_variant: {variant}"),
     "the hint is 'set english_variant: {variant}'",
     {"pattern": "the hint is '{quoted}'", "values": {"quoted": "set english_variant: {variant}"}}),
    (say("the hint is '{quoted}'", quoted="Set english_variant: en-GB"),
     'the hint is \'choose British English (on the page, "English of the paper"; on the command '
     "line, --english british)'",
     {"pattern": "the hint is '{quoted}'",
      "values": {"quoted": 'choose British English (on the page, "English of the paper"; on the '
                           'command line, --english british)'}}),
])  # fmt: skip
def test_an_audit_s_own_setting_is_in_the_pattern(tmp_path, said, text, made) -> None:
    """Where a gate tells a project to set something in paper.yaml, an audit names its own
    setting: the pattern says it too, and the text is what it was."""
    put = _putting_back(tmp_path / "manuscript", {})(_finding(said))
    assert put.message == text == for_an_audit(str(said))
    assert made_of(put.message) == made


def test_communicate_check_s_findings_give_their_pattern() -> None:
    """A fact a communication gives beyond its statements, a claim made stronger and the
    sentence the front matter allows, why a sentence claims, and a front matter that is not
    one: the facts, the statements, the words that moved and the reason are values."""
    from manuscript_guard.communicate import checking, texts

    ids = say("the brief's {ids}", ids=["findings.1", "findings.2"])
    fact, stronger = checking._fidelity(None, "Smoking causes 12 cancers.",
                                        "Smoking is associated with cancer.", ids,
                                        Path("x.md"), 3, None)  # fmt: skip
    assert made_of(fact.message) == {
        "pattern": "it gives {facts}, which {ids} does not",
        "values": {"facts": ["12"],
                   "ids": {"pattern": "the brief's {ids}",
                           "values": {"ids": ["findings.1", "findings.2"]}}}}  # fmt: skip
    assert made_of(stronger.message)["pattern"] == "it claims more than {ids}: {parts}"
    assert stronger.message == ("it claims more than the brief's findings.1, findings.2: "
                                "'associated' (association) is now 'causes' (causation)")
    (allowed,) = checking._claimed("Smoking causes cancer.", "Smoking may be associated with "
                                   "cancer.", "its quote (findings.1)", Path("x.md"), 3,
                                   "the trial shows it")  # fmt: skip
    assert made_of(allowed.hint) == {"pattern": "allowed in the text's front matter: {reason}",
                                     "values": {"reason": "the trial shows it"}}  # fmt: skip
    (sentence,) = texts.read("Smoking causes cancer in 12 people.\n").sentences
    assert made_of(sentence.why) == {"pattern": "the word '{word}'", "values": {"word": "causes"}}
    error = texts.front_matter("---\na: [\n---\nx")[1]
    assert made_of(error)["pattern"] == "its front matter is not YAML: {error}"


def test_a_place_in_a_pdf_and_in_a_word_file_is_a_sentence() -> None:
    assert made_of(Place(3, 12, 145).said()) == {
        "pattern": "page {page}, line {line} (numbered {printed})",
        "values": {"page": 3, "line": 12, "printed": 145}}  # fmt: skip
    assert Place(3, 12).said() == "page 3, line 12"
    under = [Paragraph("", 2, False), Paragraph("Methods", 3, True), Paragraph("Methods", 0, False)]
    assert [one.said() for one in under] == [
        "before the first heading, paragraph 2", "Methods, paragraph 3 (a table)",
        "the heading Methods"]  # fmt: skip
    assert made_of(under[0].said())["values"]["heading"] == {
        "pattern": "before the first heading", "values": {}}  # fmt: skip


def test_compare_s_differences_give_their_pattern() -> None:
    """A table's cells, a section, and the places and the times a fact stands in each
    version: the table, the column, the cells, the lines and the count are values, and the
    words between them the pattern's."""
    from manuscript_guard.comparing import differences
    from manuscript_guard.comparing.versions import Heading

    new, gone, cell = differences._cells("Table 1", [("Group", "n", "Age"), ("A", "10", "50")],
                                         [("Group", "n", "Sex"), ("A", "12", "F")])  # fmt: skip
    assert made_of(new)["pattern"] == "{table}: the column {column} is new in v2"
    assert made_of(gone)["pattern"] == "{table}: the column {column} is gone from v2"
    assert cell == "Table 1, row 'A', column 'n': '10' in v1, '12' in v2"
    assert made_of(cell)["values"] == {"table": "Table 1", "row": "'A'", "column": "'n'",
                                       "was": "'10'", "now": "'12'"}  # fmt: skip
    lines = differences._places([say("line {line}", line=4), say("line {line}", line=9)])
    assert made_of(lines) == {"pattern": "lines {lines} and {last}",
                              "values": {"lines": ["4"], "last": "9"}}  # fmt: skip
    places = differences._places([say("{file} line {line}", file="results.tex", line=2),
                                  say("line {line}", line=7)])  # fmt: skip
    assert places == "results.tex line 2 and line 7"
    assert made_of(places)["pattern"] == "{places} and {last}"
    assert [str(differences._times(n)) for n in (1, 2, 5)] == ["once", "twice", "5 times"]
    assert made_of(differences._times(5)) == {"pattern": "{count} times", "values": {"count": 5}}
    assert made_of(differences._named(Heading("Methods", 1, 3, ""))) == {
        "pattern": "the section {title}", "values": {"title": "'Methods'"}}  # fmt: skip


def test_counts_in_an_audit_have_a_pattern_for_one_and_for_several() -> None:
    entries = [SimpleNamespace(entry=SimpleNamespace(label=f"entry {n}")) for n in (1, 2)]
    assert [_entries_said(entries[:n]) for n in (0, 1, 2)] == [
        "0 references", "1 reference (entry 1)", "2 references (entry 1, entry 2)"]  # fmt: skip
    assert made_of(_entries_said(entries))["values"] == {
        "references": {"pattern": "{count} references", "values": {"count": 2}},
        "entries": ["entry 1", "entry 2"]}  # fmt: skip
    row = SimpleNamespace(path=Path("a.md"), line=3, sentence="It is so [1].", entry=object())
    read = CitedRead(rows=[row], author_year=2, written=Path("cited.csv"), fetched=[
        SimpleNamespace(answer={"abstract": "Text."}), SimpleNamespace(answer={"why": NOT_ASKED})])
    assert _cited_said(read) == (
        "1 row, one for each work a citation names, in 1 sentence; 1 with its entry of the "
        "reference list, 0 with none; written to cited.csv; Europe PMC asked of 1 work, 1 with an "
        "abstract; 1 work not asked of Europe PMC, no registry having been reached; not listed: 2 "
        "citation(s) by author and year, 0 pandoc citation(s) by key")
    read = CitedRead(rows=[row, row], fetched=[
        SimpleNamespace(answer={"why": NOT_ASKED})] * 2)  # fmt: skip
    assert _cited_said(read) == (
        "2 rows, one for each work a citation names, in 1 sentence; 2 with its entry of the "
        "reference list, 0 with none; 2 works not asked of Europe PMC, no registry having been "
        "reached")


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
