"""What is said of the project's own records keeps its pattern and its values (`said`): the
shortlist of journals, the RRID records, the data dictionary, the synthetic inputs, a script the
gates do not read, the R package installed. The English is the one printed before."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import yaml
from said_again import again, sentence, told

from manuscript_guard import ai_use_record, r_package
from manuscript_guard.contracts.dictionary import DICTIONARY, load_dictionary
from manuscript_guard.contracts.results import Fragment, Results
from manuscript_guard.contracts.values import Value
from manuscript_guard.currency.records import currency_path, read_document
from manuscript_guard.gates import rrids, shortlist, synthetic
from manuscript_guard.gates.numbers_said import _statement_hint
from manuscript_guard.gates.scripts import judge_scripts
from manuscript_guard.rrids import Typed


def _project(root: Path, **more: Any) -> SimpleNamespace:
    return SimpleNamespace(root=root, path=lambda name: root / name, **more)


def _shortlisted(root: Path, target: object = None, **candidate: Any) -> str:
    """The message of the one finding on a shortlist of one candidate, held to what a front end
    makes of it."""
    document = {
        "schema": "manuscript-guard/shortlist/1",
        "criteria": {"stated_by": "A B", "stated_on": "2026-01-01"},
        "candidates": [{"journal": "It's a Journal", **candidate}],
        "decision": {"journal": "It's a Journal", "decided_by": "A B", "decided_on": "2026-01-01"},
    }  # fmt: skip
    path = root / "journals" / "shortlist.yaml"
    path.parent.mkdir(exist_ok=True)
    path.write_text(yaml.safe_dump(document), encoding="utf-8")
    project = _project(root, target_journal=target, paper={})
    (finding,) = shortlist.check_shortlist(project).findings
    told(finding.message)
    if finding.hint and "{" in getattr(finding.hint, "pattern", ""):
        told(finding.hint)
    return finding.message


def test_a_journal_outside_an_index_says_its_part_and_what_it_lacks_as_words(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    absent = {"status": "absent", "records": []}
    answers = {"sources": {"nlm_catalog": absent, "doaj": absent}}
    monkeypatch.setattr(shortlist, "read_record", lambda project, issn: answers)
    said = _shortlisted(tmp_path, issn=["0000-0001"])
    assert said == ("It's a Journal, the journal chosen, is not currently indexed for MEDLINE, "
                    "as the NLM Catalog says")  # fmt: skip
    values = told(said)["values"]
    assert values["role"] == sentence("the journal chosen")
    assert values["said"]["values"] == {}
    said = _shortlisted(tmp_path, issn=["0000-0001"], outside_medline="it is {new}")
    assert said.endswith("; the author recorded why: it is {new}")
    assert told(said)["values"]["reason"] == "it is {new}"


def test_a_target_typed_as_a_list_is_said_with_its_brackets(tmp_path: Path) -> None:
    said = _shortlisted(tmp_path, target=["a", "b"])
    assert said.startswith("the target journal, ['a', 'b'], is none of the shortlist's candidates")


def test_the_issns_with_no_record_are_a_list(tmp_path: Path) -> None:
    said = _shortlisted(tmp_path, issn=["0000-0001", "0000-0002"])
    assert "of ISSN 0000-0001, 0000-0002 (It's a Journal), or one edited since" in said
    assert told(said)["values"]["issns"] == ["0000-0001", "0000-0002"]


@pytest.mark.parametrize(("typed", "end"), [
    (1, ""), (2, " (typed at 1 other place too)"), (4, " (typed at 3 other places too)"),
])  # fmt: skip
def test_an_rrid_typed_elsewhere_has_a_pattern_for_one_place_and_for_more(
    tmp_path: Path, typed: int, end: str
) -> None:
    places = [Typed("RRID:SCR_1", tmp_path / "m.md", 3 + at, False) for at in range(typed)]
    _record, report = rrids._record(_project(tmp_path), "RRID:SCR_1", places)
    record = {"status": "absent", "asked_on": "2026-11-12"}
    (unknown,) = rrids._judged("RRID:SCR_1", record, places)
    for said, start in (
        (report.findings[0].message,
         "RRID:SCR_1 has no record of what the RRID resolver says of it"),
        (unknown.message, "the RRID resolver does not know RRID:SCR_1, asked on 2026-11-12"),
    ):  # fmt: skip
        assert said == start + end
        assert told(said)["values"].get("more") == (typed - 1 if typed > 2 else None)
    assert told(unknown.hint)["values"]["again"] == sentence(str(rrids._AGAIN))


def test_a_cell_line_s_problem_is_a_value_quoted_by_the_sentence(tmp_path: Path) -> None:
    line = {"name": "HeLa", "problems": ['said to be "{other}"']}
    record = {"status": "found", "asked_on": "2026-11-12", "cellosaurus": line}
    (found,) = rrids._judged("RRID:CVCL_1", record, [Typed("RRID:CVCL_1", tmp_path, 1, False)])
    assert '(RRID:CVCL_1) problematic: "said to be "{other}"" (Cellosaurus, CC' in found.message
    assert told(found.message)["values"]["problem"] == 'said to be "{other}"'


@pytest.mark.parametrize("demonstration", [True, False])
def test_the_results_past_the_fifth_are_counted(monkeypatch, demonstration: bool) -> None:
    source = Path("r.json")
    values = {f"k{at}": Value(f"k{at}", at, str(at), "computed", source=source) for at in range(7)}
    fragment = Fragment(source, "a.py", "t", ({"path": "data/a.csv", "synthetic": True},), {}, {})
    monkeypatch.setattr(synthetic, "quoted_refs", lambda project: {f"results.{k}" for k in values})
    project = SimpleNamespace(paper={"demonstration": demonstration})
    (finding,) = synthetic.check_synthetic_inputs(project, Results(values, (fragment,))).findings
    made = told(finding.message)
    assert again(made["values"]["keys"]).endswith("results.k4 and 2 more")
    assert made["values"]["keys"]["values"]["more"] == 2
    assert finding.message.endswith("; the paper is a demonstration") is demonstration


def test_each_script_is_counted_in_a_sentence_of_its_own() -> None:
    def judged(text: str) -> str:
        passage = SimpleNamespace(path=Path("m.md"), text=text, printed=text, line_of=lambda at: 1)
        return judge_scripts([passage]).findings[0].message

    han, kana = chr(0x6F22), chr(0x3042)
    assert judged(f"a {han}").startswith("1 character of prose in a script the gates do not read")
    said = judged(f"a {han}{han} {kana}")
    assert said.startswith("3 characters of prose in a script the gates do not read: Han (2), Hir")
    assert [again(one) for one in told(said)["values"]["scripts"]] == ["Han (2)", "Hiragana (1)"]


def test_the_ids_given_twice_are_a_list(tmp_path: Path) -> None:
    project = _project(tmp_path)
    currency_path(project).parent.mkdir()
    entries = [{"id": one, "citekey": "a", "sentence": "S."} for one in ("c1", "c2", "c2", "c1")]
    currency_path(project).write_text(
        yaml.safe_dump({"schema": "manuscript-guard/currency/1", "entries": entries}),
        encoding="utf-8")  # fmt: skip
    (finding,) = read_document(project)[1].findings
    assert finding.message == "entries: the id c1, c2 is given to more than one entry"
    assert told(finding.message)["values"] == {"ids": ["c1", "c2"]}


def test_an_older_r_package_says_the_two_versions_and_the_folder(monkeypatch) -> None:
    copy = r_package.Copy("0.0.1", Path.home() / "R" / "library")
    monkeypatch.setattr(r_package, "newest", lambda root, env=None: copy)
    values = told(r_package.older_copy(Path(".")))["values"]
    assert values["installed"] == "0.0.1" and values["shipped"] == r_package.shipped()
    assert values["folder"] == "~/R/library", "the person's folder is not said"


def test_a_binding_to_a_statement_not_made_says_why_as_a_sentence_to_translate(
    tmp_path: Path,
) -> None:
    for authors in ({}, {"ai_use": {"uses": [{}]}}):
        said = _statement_hint(SimpleNamespace(root=tmp_path, authors=authors), "ai_use")
        assert said and said.pattern == said
    # A record of the writing assistant's work that was cut short: its file is a value, and why it
    # cannot be gone by and what to do are sentences of their own.
    record = ai_use_record.begin(tmp_path, provider="anthropic", model="claude-opus-5-6")
    record.write_bytes(record.read_bytes()[:-80])
    said = _statement_hint(SimpleNamespace(root=tmp_path, authors={}), "ai_use")
    values = told(said)["values"]
    assert values["damage"]["values"]["record"] == f"ai-use/{record.name}"
    assert values["damage"]["values"]["why"]["pattern"].startswith("it was cut short")
    assert values["mend"]["pattern"].startswith("put back the copy")


DOCUMENT = {
    "schema": "manuscript-guard/data-dictionary/1",
    "variables": [{"name": "sex", "label": "Sex", "definition": "d", "type": "categorical",
                   "values": [{"code": "1", "label": "a"}, {"code": "2", "label": "b"}],
                   "reason": "r"}],
}  # fmt: skip


def _refused(root: Path, text: str | None = None, **variable: Any) -> list[str]:
    """What is said of a dictionary of one variable, changed; each held to what is made again."""
    one = {**DOCUMENT["variables"][0], **variable}
    path = root / DICTIONARY
    path.parent.mkdir(exist_ok=True)
    path.write_text(text or yaml.safe_dump({**DOCUMENT, "variables": [one]}), encoding="utf-8")
    report = load_dictionary(_project(root))[1]
    messages = [finding.message for finding in report.findings]
    for said in messages:
        told(said)
    return messages


def test_a_fault_of_a_variable_is_a_sentence_inside_the_one_that_names_it(tmp_path) -> None:
    assert _refused(tmp_path) == []
    (said,) = _refused(tmp_path, form="gone")
    assert said == "variable sex: its form gone is not in the dictionary"
    assert told(said)["values"]["said"]["values"] == {"kind": sentence("form"), "named": "gone"}
    twice = [{"code": "9", "label": "a"}, {"code": "9", "label": "b"}]
    assert _refused(tmp_path, missing=twice) == [
        "variable sex: missing code 9 is given more than once"]  # fmt: skip
    assert _refused(tmp_path, values=twice) == ["variable sex: code 9 is given more than once"]
    (said,) = _refused(tmp_path, pattern="[a-z]")
    assert said == "variable sex: a pattern is for text and identifier variables"
    (said,) = _refused(tmp_path, range={"min": "a"})
    assert said == "variable sex: a categorical variable has no range"


def test_a_value_yaml_misreads_is_said_as_typed_and_as_read(tmp_path: Path) -> None:
    text = yaml.safe_dump(DOCUMENT).replace("label: Sex", "label: 010")
    (said,) = _refused(tmp_path, text)
    assert said.startswith("010 is read by YAML as the number 8; write it in quotes, '010', where")
    assert told(said)["values"] == {"text": "010", "read": "8"}


def test_a_file_yaml_refuses_says_the_error_s_words(tmp_path: Path) -> None:
    (said,) = _refused(tmp_path, "a: [")
    assert said.startswith("cannot be read: ")
    assert isinstance(told(said)["values"]["problem"], str)
