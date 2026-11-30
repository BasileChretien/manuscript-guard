"""The questions only the authors can answer, asked before a paper is drafted on a guess (#803).

On a real study (the bisphosphonates paper, 25 and 26 November 2026) an agent drafted the whole
manuscript without asking who the authors were, their roles, their funding and interests or the
ethics approval, wrote placeholders where the answers go, and `check` passed at drafting.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from manuscript_guard import author_questions, hooks, scaffold
from manuscript_guard.cli import main
from manuscript_guard.contracts import load_project
from manuscript_guard.contracts._schema import validate
from manuscript_guard.gates.author_questions import OPEN, check_author_questions
from manuscript_guard.gates.disclosures import grants, is_no_funding

#: A byline with every question answered.
ANSWERED = {
    "schema": "manuscript-guard/authors/1",
    "affiliations": [{"id": "a1", "text": "Department of Pharmacology, Somewhere, France"}],
    "authors": [{
        "given": "Ada", "family": "Example", "affiliations": ["a1"], "corresponding": True,
        "email": "ada@example.org", "credit": ["Conceptualization"], "funding": ["None"],
        "competing_interests": "None declared.", "equal_contribution": False,
    }],
}  # fmt: skip


def opened(authors: object) -> list[str]:
    return [found.question.id for found in author_questions.open_in_record(authors)]


def answered(**changed: object) -> dict:
    record = json.loads(json.dumps(ANSWERED))
    for field, value in changed.items():
        if value is None:
            record["authors"][0].pop(field)
        else:
            record["authors"][0][field] = value
    return record


# ------------------------------------------------------------------------------ the table


def test_each_question_says_what_it_asks_why_and_where_its_answer_goes() -> None:
    asked = author_questions.table()
    assert list(asked) == ["authors", "corresponding", "contributions", "funding", "interests",
                           "ethics", "data"]  # fmt: skip
    for id_, question in asked.items():
        assert question.id == id_ and question.ask.rstrip().endswith("?"), id_
        assert question.name and question.why and question.answered_in, id_
        assert "  " not in question.ask and "\n" not in question.answered_in


# ----------------------------------------------------------------------------- what is open


def test_a_record_with_every_answer_leaves_none_open() -> None:
    assert opened(ANSWERED) == []
    assert validate(ANSWERED, "authors", Path("authors.yaml")).ok


@pytest.mark.parametrize("authors", [None, {}, [], "a word", {"authors": []},
                                     {"authors": ["Ada Example"]}], ids=str)  # fmt: skip
def test_no_byline_is_the_one_question_the_rest_wait_for(authors: object) -> None:
    assert opened(authors) == ["authors"]


def test_the_authors_file_init_writes_is_no_answer() -> None:
    assert opened(yaml.safe_load(scaffold.AUTHORS)) == ["authors"]


@pytest.mark.parametrize(("field", "value", "left"), [
    ("credit", None, "contributions"), ("credit", [], "contributions"),
    ("funding", None, "funding"), ("funding", [], "funding"),
    ("funding", ["TO CONFIRM"], "funding"), ("funding", [""], "funding"),
    ("competing_interests", None, "interests"), ("competing_interests", " ", "interests"),
    ("competing_interests", "TO BE CONFIRMED WITH THE AUTHORS", "interests"),
    ("competing_interests", "<!-- ask -->", "interests"),
    ("corresponding", False, "corresponding"), ("email", None, "corresponding"),
    ("family", "PLACEHOLDER", "authors"), ("given", "", "authors"),
    ("affiliations", [], "authors"),
])
def test_a_field_absent_empty_or_holding_a_place_is_open(
    field: str, value: object, left: str
) -> None:
    assert opened(answered(**{field: value})) == [left]


@pytest.mark.parametrize("text", [
    "PLACEHOLDER: affiliation to be given by the author", "Department, Institution, City, Country",
    "TBD", "to be confirmed", "", "???", "[affiliation]",
])
def test_an_affiliation_that_holds_a_place_is_open(text: str) -> None:
    record = answered()
    record["affiliations"][0]["text"] = text
    assert opened(record) == ["authors"]


@pytest.mark.parametrize("text", [
    "Grant 12-TBX-4, Agence Nationale de la Recherche", "None", "JSPS KAKENHI JP25K12345",
    "The Todorov Foundation", "Placebo supplied by Acme, who had no other role",
    "None declared.", "Employee of Tobacco Data Inc.", "Wellcome 203139/Z/16/Z",
    "Consulting fees from Acme that have nothing to do with this work.",
    "Travel grant from Acme to complete a training course.", "Todo Foundation, grant 12",
    "Fees, the amount to be confirmed by the sponsor every year", "NOTHING TO ADD",
    "Pending publication, the data are kept by the hospital that collected them",
    "To complete a training course, Acme paid a fee", "Pending patent with Acme",
    "Pending grant ANR-26", "<https://osf.io/abcd>", "Pending CPP decision",
    "<ftp://ftp.pride.ebi.ac.uk/PXD012345>",
    "To be provided by the corresponding author on reasonable request",
])
def test_an_answer_is_one_whatever_it_resembles(text: str) -> None:
    assert author_questions.filled(text)


@pytest.mark.parametrize("text", ["as discussed", "Same as last time", "See the e-mail"])
def test_words_outside_the_placeholder_list_are_an_answer(text: str) -> None:
    """A limit (DESIGN.md, Known gaps): the list of words is fixed."""
    assert author_questions.filled(text)


@pytest.mark.parametrize("text", [
    "Pending", "To be provided by the authors", "to check", "TO BE DECIDED.", "\N{EM DASH}", "..",
    "___", "PLACEHOLDER: affiliation to be given by the author", "xxx", "<!-- TO CONFIRM -->",
    "TO CONFIRM WITH THE AUTHORS", "Fees from Acme (TO CONFIRM)", "Placeholder affiliation",
    "Placeholder: affiliation", "To be confirmed by the CPP", "To be confirmed (ANR)",
    "To be confirmed with co-authors", "Todo: ask the sponsor", "TO DO: ask the sponsor",
    "TBD by the authors", "- TBD", "_TBD_", "[Repository]", "[Insert DOI]", "CPP: TBD",
    "IRB 2026-XXX", "ANR (TBC)", "tbd by the authors", "<Affiliation: department, city>",
    "to be provided by the authors", "To do: ask the sponsor", "Pending\n\n[Insert DOI]",
    "To be confirmed by the sponsor.\n\nFees from Acme",
])
def test_a_field_that_marks_a_gap_is_no_answer(text: str) -> None:
    assert not author_questions.filled(text)


def test_a_name_and_an_address_that_look_like_a_mark_are_answers() -> None:
    """Round 1 of #902: a family name hid every other question."""
    assert opened(answered(family="Todo")) == []
    assert opened(answered(email="todo@hosp.example")) == []
    assert opened(answered(email="<your.email@institution.org>")) == ["corresponding"]
    for family in ("TODO", "<Surname>", "[Surname]", "Placeholder", "To Be Confirmed"):
        assert opened(answered(family=family)) == ["authors"], family
    for email in ("to be given", "[email@institution.org]", "TBD@institution.org",
                  "you@institution.example", ""):  # fmt: skip
        assert opened(answered(email=email)) == ["corresponding"], email


def test_an_ethics_approval_marked_as_to_come_is_open() -> None:
    """Whatever the manuscript says: the field named for the answer holds none."""
    for approval, left in (("TBD", ["ethics"]), ("CPP 2026-12", []), (None, [])):
        lead = {"author": "Example"} | ({"approval": approval} if approval else {})
        assert opened({**ANSWERED, "roles": {"ethics_lead": lead}}) == left


def test_a_question_names_the_authors_it_is_open_for() -> None:
    record = answered()
    record["authors"].append({**record["authors"][0], "given": "Blaise", "family": "Sample",
                              "corresponding": False, "funding": []})  # fmt: skip
    (found,) = author_questions.open_in_record(record)
    assert (found.question.id, found.of) == ("funding", ("Blaise Sample",))


@pytest.mark.parametrize(("roles", "recorded"), [
    ({"ethics_lead": {"author": "Example", "approval": "CPP 2026-12"}}, True),
    ({"ethics_lead": {"author": "Example", "approval": "TBD"}}, False),
    ({"ethics_lead": "Example"}, False), ({}, False), (None, False),
])
def test_an_ethics_approval_is_on_record_by_its_reference(roles: object, recorded: bool) -> None:
    assert author_questions.ethics_recorded({**ANSWERED, "roles": roles}) is recorded


# ------------------------------------------------------------------------------ what is said


def write(root: Path, record: dict) -> None:
    (root / "authors.yaml").write_text(yaml.safe_dump(record, allow_unicode=True),
                                       encoding="utf-8")  # fmt: skip


def said(root: Path, stage: str | None = None) -> list[tuple[str, str]]:
    report = check_author_questions(load_project(root)[0], stage)
    return [(finding.subject, finding.severity) for finding in report.findings]


@pytest.mark.parametrize(("stage", "severity"), [
    ("design", "info"), ("analysis", "info"), ("drafting", "warn"), (None, "warn"),
    ("internal-review", "fail"), ("submission", "fail"),
])
def test_an_open_question_is_a_note_then_a_warning_then_a_failure(
    project: Path, stage: str | None, severity: str
) -> None:
    write(project, answered(funding=[]))
    assert said(project, stage) == [("funding", severity)]


def test_the_finding_is_the_question_in_its_exact_words(project: Path) -> None:
    write(project, answered(funding=[]))
    (found,) = check_author_questions(load_project(project)[0]).findings
    question = author_questions.table()["funding"]
    assert found.message == f"{question.ask} (not given for Ada Example)"
    assert question.answered_in in found.hint and "never fill it from a guess" in found.hint
    assert (found.code, found.path.name) == (OPEN, "authors.yaml")


def test_check_says_it_and_fails_from_internal_review(project: Path, capsys) -> None:
    write(project, answered(funding=[]))
    asked = author_questions.table()["funding"].ask
    main(["check", str(project)])
    assert asked in " ".join(capsys.readouterr().out.split())
    assert main(["check", str(project), "--stage", "internal-review", "--json"]) == 1
    found = json.loads(capsys.readouterr().out)["findings"]
    assert [one["severity"] for one in found if one["code"] == OPEN] == ["fail"]


def test_a_project_with_its_answers_says_nothing(project: Path) -> None:
    assert said(project) == []


# ------------------------------------------------------------------------------ no funding


@pytest.mark.parametrize(("entry", "none"), [
    ("None", True), ("none.", True), ("No specific funding", True), ("No funding", True),
    ("None declared", True), ("Nonesuch Foundation", False), ("NIH R01 HL123456", False),
    ("No-cost extension of grant 4412", False), ("No funding was received", True),
    ("This work received no specific funding.", True),
    ("There was no funding for this study", True),
    ("The authors received no funding from any source.", True),
    ("Acme Foundation, 4412; no funding from industry", False),
    ("No funding number: internal budget of the hospital", False),
    ("Acme, with no funding from any other source 12", False),
    ("No funding from any source other than the Wellcome Trust", False),
    ("The authors received no funding from any company except Pfizer", False),
    ("This research did not receive any specific grant from funding agencies in the public, "
     "commercial, or not-for-profit sectors.", True),
    ("No funding was received for conducting this study.", True),
    ("The author(s) received no specific funding for this work.", True),
    ("No funds, grants, or other support was received.", True),
    ("No funding from public bodies, only from the commercial sector", False),
    ("No funding from public agencies", False), ("No funding from sponsors", False),
    ("This research did not receive any specific grant from funding bodies in the public, "
     "commercial, or not-for-profit sectors.", True),
    ("This research received no specific grant from any funding agency in the public, commercial, "
     "or not-for-profit sectors.", True),
])
def test_an_entry_that_says_there_was_none_is_no_grant(entry: str, none: bool) -> None:
    assert is_no_funding(entry) is none
    assert grants({"funding": [entry]}) == ([] if none else [entry])


def test_the_hint_of_a_statement_that_denies_a_grant_says_what_to_write(project: Path) -> None:
    """Round 1 of #902: it said to empty the field, which opens the question."""
    from manuscript_guard.gates.disclosures import check_disclosures

    write(project, answered(funding=["Agence Nationale de la Recherche (ANR-20-CE17-0001)"]))
    path = project / "manuscript" / "main.md"
    path.write_text(path.read_text(encoding="utf-8")
                    + "\n\n## Funding\n\nThis work received no funding.\n", encoding="utf-8")
    (found,) = [one for one in check_disclosures(load_project(project)[0]).findings
                if one.code == "funding-denied"]  # fmt: skip
    assert '["None"]' in found.hint


def test_g4_asks_no_statement_to_name_the_word_none(project: Path) -> None:
    from manuscript_guard.gates.disclosures import check_disclosures

    codes = [f.code for f in check_disclosures(load_project(project)[0], "drafting").findings]
    assert not [code for code in codes if code.startswith("funding-")]


def test_the_declarations_say_that_there_was_none(project: Path) -> None:
    from manuscript_guard.build.submission import declarations

    written = declarations(load_project(project)[0])
    assert "The authors declare that this work received no funding." in written
    record = yaml.safe_load((project / "authors.yaml").read_text(encoding="utf-8"))
    record["authors"][0]["funding"] = ["NIH R01 HL123456"]
    write(project, record)
    written = declarations(load_project(project)[0])
    assert "NIH R01 HL123456" in written and "No funding: B.S." in written
    record["authors"][0]["funding"] = []
    write(project, record)
    assert "No funding is recorded." in declarations(load_project(project)[0])


# --------------------------------------------------------------------------- next, the hook


def next_actions(root: Path, capsys, *options: str) -> list[dict]:
    assert main(["next", str(root), "--json", *options]) == 0
    return json.loads(capsys.readouterr().out)["actions"]


def test_next_puts_the_open_questions_first_in_their_exact_words(project: Path, capsys) -> None:
    write(project, answered(funding=[], credit=None))
    first, *rest = next_actions(project, capsys)
    assert (first["id"], first["tier"], first["who"]) == ("ask-authors", 1, "author")
    asked = author_questions.table()
    assert [one["question"] for one in first["asked"]] == [
        asked["contributions"].ask, asked["funding"].ask]  # fmt: skip
    assert first["asked"][1]["answered_in"] == asked["funding"].answered_in
    assert not [action for action in rest if OPEN in action["codes"]], "said once"


def test_next_shows_them_as_text(project: Path, capsys) -> None:
    write(project, answered(funding=[]))
    assert main(["next", str(project)]) == 0
    out = capsys.readouterr().out
    assert "1. Ask the authors a question only they can answer" in out
    assert author_questions.table()["funding"].ask in out
    assert "the answer goes in `funding` on each author" in out


def without_statements(root: Path) -> None:
    """The manuscript with no ethics and no data statement, for no journal that lists its own."""
    from manuscript_guard.gates.statements import check_statements

    paper = root / "paper.yaml"
    record = yaml.safe_load(paper.read_text(encoding="utf-8"))
    record.pop("target_journal", None)
    paper.write_text(yaml.safe_dump(record, allow_unicode=True), encoding="utf-8")
    path = root / "manuscript" / "main.md"
    text = path.read_text(encoding="utf-8")
    kept, dropping = [], False
    for line in text.split("\n"):
        if line.startswith("#"):
            dropping = any(word in line.lower() for word in ("ethic", "availability"))
        if not dropping:
            kept.append(line)
    path.write_text("\n".join(kept), encoding="utf-8")
    found = {f.subject for f in check_statements(load_project(root)[0]).findings}
    assert "data" in found


def test_next_asks_for_what_the_manuscript_answers_where_it_does_not(
    project: Path, capsys
) -> None:
    """The finding is `declaration-missing`, and the question its table's."""
    without_statements(project)
    (first, *_rest) = next_actions(project, capsys)
    assert first["id"] == "ask-authors" and "declaration-missing" in first["codes"]
    ids = [one["id"] for one in first["asked"]]
    assert "data" in ids
    lead = {"author": "Example", "approval": "CPP 2026-12"}
    write(project, {**ANSWERED, "roles": {"ethics_lead": lead}})
    (first, *_rest) = next_actions(project, capsys)
    assert [one["id"] for one in first["asked"]] == ["data"], "the approval is on record"


@pytest.mark.parametrize("under", [
    "<!-- to confirm -->", "TO CONFIRM", "TBD", "[TO BE COMPLETED]", "", "TODO: name the archive",
    "TBD by the authors", "- TBD", "_TBD_", "[TO BE COMPLETED BY THE AUTHORS]", "[PENDING]",
    "[Repository]", "To be confirmed with the hospital that holds them, and its committee.",
    "PLACEHOLDER: the repository", "TO DO",
])
def test_a_heading_over_nothing_does_not_answer_the_question(
    project: Path, capsys, under: str
) -> None:
    """Round 1 of #902: G4 says the heading or the placeholder, and the questions were silent."""
    without_statements(project)
    path = project / "manuscript" / "main.md"
    path.write_text(path.read_text(encoding="utf-8") + f"\n\n## Data availability\n\n{under}\n",
                    encoding="utf-8")  # fmt: skip
    (first, *_rest) = next_actions(project, capsys)
    asked = [one["id"] for one in first["asked"]]
    assert asked.count("data") == 1, "once, whichever gate says it"
    line = hooks._status_of(project)
    assert "data sharing" in line
    path.write_text(path.read_text(encoding="utf-8").replace(
        f"## Data availability\n\n{under}", "## Data availability\n\nOn Zenodo."), encoding="utf-8")
    (first, *_rest) = next_actions(project, capsys)
    assert "data" not in [one["id"] for one in first.get("asked", [])]


def test_a_label_over_a_gap_does_not_answer_the_question_and_a_comment_hides_nothing(
    project: Path, capsys
) -> None:
    """Round 2 of #902: the mark was looked for in the raw text, and took a comment's end."""
    without_statements(project)
    path = project / "manuscript" / "main.md"
    text = path.read_text(encoding="utf-8")
    for label in ("**Data availability:** TBD", "**Data availability.** _TBD_",
                  "Data availability: to be confirmed by the hospital."):  # fmt: skip
        path.write_text(f"{text}\n\n{label}\n\n**Code availability:** On GitHub.\n",
                        encoding="utf-8")  # fmt: skip
        (first, *_rest) = next_actions(project, capsys)
        assert "data" in [one["id"] for one in first["asked"]], label
    for said in ("<https://osf.io/abcd>", "On Zenodo, the number TBD.", "Pending publication, the "
                 "data are kept by the hospital.", "TODO: add the DOI once minted.\n\nOn Zenodo, "
                 "under CC BY.", "To be provided by the corresponding author on request."):
        path.write_text(f"{text}\n\n## Data availability\n\n{said}\n", encoding="utf-8")
        (first, *_rest) = next_actions(project, capsys)
        assert "data" not in [one["id"] for one in first.get("asked", [])], said
    path.write_text(f"{text}\n\n<!-- dose table\nTODO -->\n\n## Data availability\n\nOn Zenodo.\n\n"
                    "<!-- end -->\n", encoding="utf-8")  # fmt: skip
    (first, *_rest) = next_actions(project, capsys)
    assert "data" not in [one["id"] for one in first.get("asked", [])]


@pytest.mark.parametrize(("text", "stated_"), [
    ("# Methods\n\n## Ethics\n\nTo be confirmed by the ethics committee.", False),
    ("## Declarations\n\n**Ethics approval:** To be confirmed by the ethics committee.", False),
    ("# Methods\n\n## Ethics\n\nApproved by the ethics committee, 2026-12.", True),
    ("## Ethics\n\nTODO: check it.\n\nApproved by CPP Nord-Ouest III (2026-A00123).", True),
    ("# Methods\n\nThe ethics committee approved it; PROSPERO number TBD.", True),
])
def test_a_mark_is_no_statement_wherever_g4_reads_one(text: str, stated_: bool) -> None:
    """Round 4 of #902: the Methods and the Declarations section were read for the word alone."""
    from manuscript_guard.gates.statements import STATED, stated

    assert (stated(f"{text}\n", marks=False).get("ethics") == STATED) is stated_


def test_a_profile_that_lists_the_statements_asks_neither_question(project: Path, capsys) -> None:
    """A limit (DESIGN.md, Known gaps): G4 asks for no statement the journal's profile leaves
    out, so neither question is asked."""
    without_statements(project)
    profiles = project / "profiles" / "journals"
    profiles.mkdir(parents=True, exist_ok=True)
    (profiles / "j.yaml").write_text(
        "schema: manuscript-guard/journal/1\nname: J\nretrieved_on: 2026-11-26\n"
        "source_url: https://example.org/j\nrequired_statements:\n"
        "  - id: interests\n    pattern: '(?im)^#+\\s*competing'\n", encoding="utf-8")  # fmt: skip
    paper = project / "paper.yaml"
    record = yaml.safe_load(paper.read_text(encoding="utf-8"))
    paper.write_text(yaml.safe_dump({**record, "target_journal": "j"}), encoding="utf-8")
    assert all(action["id"] != "ask-authors" for action in next_actions(project, capsys))


def test_next_asks_nothing_of_authors_who_answered(project: Path, capsys) -> None:
    assert all(action["id"] != "ask-authors" for action in next_actions(project, capsys))
    assert all("asked" in action for action in next_actions(project, capsys, "--all"))


def test_the_status_line_lists_them(project: Path) -> None:
    write(project, answered(funding=[], credit=None))
    line = hooks._status_of(project)
    assert "2 questions for the authors are open: contributions, funding." in line
    write(project, answered(funding=[]))
    assert "1 question for the authors is open: funding." in hooks._status_of(project)
    write(project, answered())
    assert "for the authors" not in hooks._status_of(project)


def test_the_status_line_counts_what_next_asks(project: Path) -> None:
    """The questions the manuscript answers too: one line, one count."""
    without_statements(project)
    lead = {"author": "Example", "approval": "CPP 2026-12"}
    write(project, {**answered(funding=[]), "roles": {"ethics_lead": lead}})
    line = hooks._status_of(project)
    assert "2 questions for the authors are open: funding, data sharing." in line
    assert "Next: Ask the authors 2 questions only they can answer (" in line


def test_the_rules_for_an_agent_say_to_ask_and_never_to_guess() -> None:
    rules = " ".join(scaffold.AGENTS.split())
    assert 'under "asked"' in rules and "in its exact words" in rules
    assert "Never fill one from a guess" in rules
