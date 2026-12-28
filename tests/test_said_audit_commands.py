"""What `reworded` says, and what is said of a gate that could not run, of an author's approval, of
a person's sign-off and of the files that would be sent, keeps its pattern and its values
(`said`), as a finding of `check` does: each sentence here is held to the English it was, and to
what it is made of.
`tests/test_said.py` holds the rest of the package."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from manuscript_guard import reworded, running, sent, sign_offs
from manuscript_guard.approvals import check_approvals
from manuscript_guard.cli import main
from manuscript_guard.contracts import ContractError, Unreadable
from manuscript_guard.contracts.project import Project, load_project
from manuscript_guard.findings import INFO, Finding
from manuscript_guard.panel import custodian
from manuscript_guard.said import Said, made_of, say
from manuscript_guard.sent import identifiers, keys, numbers

HERE = Path("main.md")


def _says(said: str | None, text: str, pattern: str, /, **values: object) -> None:
    """`said` is `text` in English, made of `pattern` and `values`; a value given as a text is
    held to the text it is shown as, whether it is a sentence of its own or not."""
    assert said == text
    assert isinstance(said, Said) and said.pattern == pattern
    assert dict(said.values) == values


# --- what a rewording changed


@pytest.mark.parametrize(("was", "now", "text", "values"), [
    ("It was 12.", "It was.", "the number '12' is gone: it stood on line 1 before the edit",
     {"what": "the number '12'", "lines": "line 1"}),
    ("12 and\n12 of us.", "Of us.",
     "the number '12' is gone: it stood twice before the edit, on lines 1 and 2",
     {"what": "the number '12'", "times": "twice", "lines": "lines 1 and 2"}),
    ("12, 12 and 12.", "12 of us.",
     "the number '12' stood 3 times before the edit, on line 1, and stands once now",
     {"what": "the number '12'", "times": "3 times", "lines": "line 1", "now": "once"}),
    ("Of us.", "Of 12.", "the number '12' is new: it did not stand in the text before the edit",
     {"what": "the number '12'"}),
    ("Of us.", "12 of 12.", "the number '12' is new: it did not stand in the text before the edit, "
     "and stands twice now, on line 1",
     {"what": "the number '12'", "times": "twice", "lines": "line 1"}),
    ("Of 12.", "12 of 12.", "the number '12' stands twice now, on line 1, and stood once before "
     "the edit", {"what": "the number '12'", "times": "twice", "lines": "line 1",
                  "before": "once"}),
    ("As @lee2019 found.", "As found.",
     "the citation @lee2019 is gone: it stood on line 1 before the edit",
     {"what": "the citation @lee2019", "lines": "line 1"}),
    ("Of {{results.n}} we saw.", "Of all we saw.",
     "the binding {{results.n}} is gone: it stood on line 1 before the edit",
     {"what": "the binding {{results.n}}", "lines": "line 1"}),
])  # fmt: skip
def test_a_fact_gone_or_new_is_said_with_how_often_and_where(
    was: str, now: str, text: str, values: dict
) -> None:
    (one,) = reworded.compare(was, now, HERE).findings
    assert one.message == text
    assert one.message.values == values
    assert all(isinstance(value, Said) for value in one.message.values.values())


def test_where_a_fact_stands_is_a_number_or_a_list_with_its_last_apart() -> None:
    def lines(*at: int) -> str:
        return reworded._lines([reworded.Fact("number", "1", 0, line) for line in at])

    _says(lines(4, 4), "line 4", "line {lines}", lines=4)
    assert lines(1, 2, 3) == "lines 1, 2 and 3"
    assert lines(1, 2, 3).values["lines"].values == {"first": [1, 2], "last": 3}
    many = lines(*range(1, 10))
    assert many == "lines 1, 2, 3, 4, 5, 6 and 3 more"
    assert many.values["lines"].values["last"].values == {"count": 3}


def test_the_same_facts_in_another_order_are_listed_and_the_rest_counted() -> None:
    (one,) = reworded.compare("1 and 2 of us.", "2 and 1 of us.").findings
    _says(one.message, "the same bindings, citations and numbers stand here in another order: "
          "before the edit '1', '2'; now '2', '1'",
          "the same bindings, citations and numbers stand here in another order: before the edit "
          "{before}; now {now}", before=["'1'", "'2'"], now=["'2'", "'1'"])  # fmt: skip
    many = " ".join(str(n) for n in range(1, 9))
    turned = " ".join(str(n) for n in (*range(2, 9), 1))
    (one,) = reworded.compare(f"We saw {many} here.", f"We saw {turned} here.").findings
    _says(one.message.values["before"], "'1', '2', '3', '4', '5', '6', and 2 more",
          "{shown}, and {count} more", shown=["'1'", "'2'", "'3'", "'4'", "'5'", "'6'"],
          count=2)  # fmt: skip


@pytest.mark.parametrize(("was", "now", "code", "text"), [
    ("A slope of -2 here.", "A slope of 2 here.", "sign-lost",
     "the number '2' has lost its minus sign: '-2' stood on line 1 before the edit"),
    ("From -2 to -2 here.", "From -2 to 2 here.", "sign-lost",
     "the number '2' stood as '-2' twice before the edit, on line 1, and stands as '-2' once now"),
    ("A slope of 2 here.", "A slope of -2 here.", "sign-new",
     "the number '2' has a minus sign it did not have: '-2' stands on line 1"),
    ("From -2 to 2 here.", "From -2 to -2 here.", "sign-new",
     "the number '2' stands as '-2' twice now, on line 1, and stood as '-2' once before the edit"),
    ("A slope *n*-2 here.", "A slope *n* 2 here.", "sign-unsure",
     "the number '2' may have lost a minus sign: a dash stood before it once before the edit, on "
     "line 1, and does not now"),
    ("A slope *n*-2, *n*-2 here.", "A slope *n*-2, *n* 2 here.", "sign-unsure",
     "the number '2' may have lost a minus sign: a dash stood before it twice before the edit, on "
     "line 1, and stands before it once now"),
    ("A slope *n* 2 here.", "A slope *n*-2 here.", "sign-unsure",
     "the number '2' may have gained a minus sign: a dash stands before it once now, on line 1, "
     "and none stood before it before the edit"),
    ("A slope *n*-2, *n* 2 here.", "A slope *n*-2, *n*-2 here.", "sign-unsure",
     "the number '2' may have gained a minus sign: a dash stands before it twice now, on line 1, "
     "and stood before it once before the edit"),
    ("Fell by -2 and rose by 2.", "Fell by 2 and rose by -2.", "sign-moved",
     "the dash before the number '2' stands at another of its 2 places: before the edit at the "
     "1st, on line 1, and now at the 2nd, on line 1"),
])  # fmt: skip
def test_a_minus_sign_s_change_has_a_pattern_for_each_way(
    was: str, now: str, code: str, text: str
) -> None:
    (one,) = reworded.compare(was, now).findings
    assert (one.code, str(one.message)) == (code, text)
    assert isinstance(one.message, Said)
    assert one.message.values["number"].values == {"number": "2"}


@pytest.mark.parametrize(("at", "text"), [
    (1, "1st"), (2, "2nd"), (3, "3rd"), (4, "4th"), (11, "11th"), (12, "12th"), (13, "13th"),
    (21, "21st"), (22, "22nd"), (103, "103rd"), (111, "111th"),
])  # fmt: skip
def test_a_place_is_an_ordinal_with_a_pattern_for_each_ending(at: int, text: str) -> None:
    said = reworded._ordinal(at)
    assert said == text and said.values == {"place": at}
    assert said.pattern == "{place}" + text.removeprefix(str(at))


@pytest.mark.parametrize(("text", "gone", "said"), [
    ("Of 12.", True, "this file is gone, and 1 binding, citation or number with it"),
    ("12 of 13.", False, "this file is new since v1, and 2 bindings, citations and numbers with "
     "it"),
    ("Of us.", True, "this file is gone; it held no binding, citation or number"),
    ("Of us.", False, "this file is new since v1; it holds no binding, citation or number"),
])  # fmt: skip
def test_a_file_one_text_lacks_is_said_with_what_it_holds(text: str, gone: bool, said: str) -> None:
    (one,) = reworded._alone(text, HERE, gone=gone, since="v1").findings
    assert one.message == said
    assert one.message.values["said"].values == ({} if gone else {"commit": "v1"})


# --- a gate that could not run


def test_a_manuscript_file_that_cannot_be_read_names_the_gates_that_stopped(
    tmp_path: Path,
) -> None:
    project = Project(tmp_path, {}, None)
    file = tmp_path / "main.md"
    unreadable = {file: Unreadable(file, "it is not UTF-8", 3)}

    def said(*stopped: str) -> Finding:
        (one,) = running._unreadable_report(project, unreadable, list(stopped)).findings
        return one

    _says(said().message, "main.md: it is not UTF-8", "{file}: {why}", file="main.md",
          why="it is not UTF-8")  # fmt: skip
    assert said().hint is None
    _says(said("G1").hint, "G1 read the manuscript and did not run",
          "{gate} read the manuscript and did not run", gate="G1")  # fmt: skip
    _says(said("G1", "G2", "G6").hint, "G1, G2 and G6 read the manuscript and did not run",
          "{gates} and {gate} read the manuscript and did not run", gates=["G1", "G2"],
          gate="G6")  # fmt: skip


def test_a_gate_that_raised_gives_its_name_and_the_error_apart(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from manuscript_guard.diagnostics import crashes

    def refused() -> None:
        raise ContractError("results.yaml: no results")

    def broken() -> None:
        raise KeyError("n")

    (one,) = running.guarded("G2", refused).findings
    _says(one.message, "G2 could not run: results.yaml: no results", "{gate} could not run: {why}",
          gate="G2", why="results.yaml: no results")  # fmt: skip
    monkeypatch.setattr(crashes, "record", lambda *a, **k: None)
    (one,) = running.guarded("G2", broken).findings
    _says(one.message, "G2 could not run: KeyError: 'n'", "{gate} could not run: {error}: {why}",
          gate="G2", error="KeyError", why="'n'")  # fmt: skip
    bug = ("this is a bug in manuscript-guard, or a file it could not read; the manuscript has not "
           "been checked by this gate")  # fmt: skip
    assert one.hint == bug
    monkeypatch.setattr(crashes, "record", lambda *a, **k: Path("crashes/abc123.json"))
    (one,) = running.guarded("G2", broken).findings
    _says(one.hint, f"{bug}; `manuscript-guard report-issue abc123` writes a report of it",
          "{bug}; `manuscript-guard report-issue {record}` writes a report of it", bug=bug,
          record="abc123")  # fmt: skip


# --- approvals and sign-offs


def test_an_approval_missing_or_stale_gives_the_author_and_the_date(project: Path) -> None:
    loaded, _report = load_project(project)
    missing = check_approvals(loaded).findings
    who = missing[0].message.values["author"]
    _says(missing[0].message, f"{who} has not approved the manuscript",
          "{author} has not approved the manuscript", author=who)  # fmt: skip
    _says(missing[0].hint, f'they run `manuscript-guard approve --as "{who}"` once they have read '
          "it", 'they run `manuscript-guard approve --as "{author}"` once they have read it',
          author=who)  # fmt: skip
    assert main(["approve", str(project), "--as", str(who)]) == 0
    (record,) = (project / "approvals").glob("*.yaml")
    given = yaml.safe_load(record.read_text(encoding="utf-8"))

    def after(**changed: str) -> Finding:
        record.write_text(yaml.safe_dump({**given, **changed}), encoding="utf-8")
        (one,) = [f for f in check_approvals(loaded).findings if f.path == record]
        return one

    text = after(document_sha256="0" * 64).message
    on = str(given["approved_on"])
    _says(text, f"{who} approved the manuscript on {on}, and it has changed since",
          "{author} approved the manuscript on {date}, and it has changed since", author=who,
          date=on)  # fmt: skip
    front = after(front_sha256="0" * 64).message
    assert front == (f"{who} approved the manuscript on {on}, and its title page, CRediT statement "
                     "or declarations have changed since")  # fmt: skip
    assert front.values == {"author": who, "date": on}
    other = after(author="Someone Else", orcid="0000-0002-1825-0097").message
    _says(other, f"{who} has not approved the manuscript: {record.name} is Someone Else's",
          "{author} has not approved the manuscript: {file} is {other}'s", author=who,
          file=record.name, other="Someone Else")  # fmt: skip


def _signable(role: str = "statistician", hint: str | None = None, digest: str = "d" * 64,
              earlier: tuple = ()) -> sign_offs.Signable:  # fmt: skip
    finding = Finding("G15", "model-ph", say("{model} was not checked", model="cox"), hint=hint)
    return sign_offs.Signable(role, "G15/cox", digest, (finding,), earlier)


def test_who_signs_a_finding_is_said_with_the_role_and_the_command_apart(tmp_path: Path) -> None:
    def hint(authors: dict, role: str = "statistician", hint: str | None = None) -> str:
        (one,) = sign_offs.settle(Project(tmp_path, {}, authors), _signable(role, hint))
        return one.hint

    them = "`manuscript-guard sign --as <them> --finding G15/cox`"
    _says(hint({}), "name the statistician under `roles:` in authors.yaml; if they judge it "
          f"acceptable, they sign it off with {them}",
          "name {role} under `roles:` in authors.yaml; if they judge it acceptable, they sign it "
          "off with {command}", role="the statistician", command=them)  # fmt: skip
    marked = hint({}, "corresponding_author")
    assert marked.startswith("mark one author `corresponding: true` in authors.yaml; if they judge")
    assert marked.values == {"command": them}
    nobody = hint({"roles": {"statistician": "Nobody"}})
    assert nobody.startswith("`roles: statistician` in authors.yaml: 'Nobody' is not an author")
    assert nobody.values["role"] == "statistician"
    chris = {"roles": {"statistician": {"name": "Chris Keeper"}}}
    said = hint(chris)
    assert said == ("Chris Keeper, the statistician, signs it off with `manuscript-guard sign --as "
                    '"Chris Keeper" --finding G15/cox` if they judge it acceptable')  # fmt: skip
    assert isinstance(said.values["role"], Said) and said.values["person"] == "Chris Keeper"
    _says(hint(chris, hint="test it"), f"test it; or {said}", "{hint}; or {why}", hint="test it",
          why=said)  # fmt: skip
    anyone = hint({}, "author")
    assert anyone == ("any author signs it off with `manuscript-guard sign --as <author> --finding "
                      "G15/cox` if they judge it acceptable")  # fmt: skip


def test_a_sign_off_as_it_stands_gives_the_person_the_date_and_the_finding(tmp_path: Path) -> None:
    chris = {"roles": {"statistician": {"name": "Chris Keeper"}}}
    project = Project(tmp_path, {}, chris)
    path = sign_offs.sign(project, _signable(), sign_offs.Holder("Chris Keeper"), "I looked")
    record = yaml.safe_load(path.read_text(encoding="utf-8"))
    on = str(record["signed_on"])
    (one,) = sign_offs.settle(project, _signable())
    assert one.severity == INFO
    _says(one.message,
          f"cox was not checked; signed off by Chris Keeper, the statistician, on {on}",
          "{finding}; signed off by {person}, {role}, on {date}", finding="cox was not checked",
          person="Chris Keeper", role="the statistician", date=on)  # fmt: skip
    assert one.message.values["finding"].values == {"model": "cox"}
    _says(one.hint, "they said: I looked", "they said: {note}", note="I looked")

    def hint(signable: sign_offs.Signable, **changed: str) -> str:
        path.write_text(yaml.safe_dump({**record, **changed}), encoding="utf-8")
        found = [f for f in sign_offs.settle(project, signable) if f.code == "model-ph"]
        return found[0].hint

    again = '`manuscript-guard sign --as "Chris Keeper" --finding G15/cox`'
    changed = hint(_signable(digest="e" * 64))
    assert changed == (f"Chris Keeper signed it off on {on}, and it has changed since; if it still "
                       f"stands, they sign it again with {again}")  # fmt: skip
    assert changed.values == {"person": "Chris Keeper", "date": on, "command": again}
    untaken = hint(_signable(digest="e" * 64, earlier=(("d" * 64, say("covariates")),)))
    assert untaken == (f"Chris Keeper signed it off on {on}, and the signature did not take its "
                       f"covariates; if it still stands, they sign it again with {again}")
    assert isinstance(untaken.values["what"], Said)
    other = hint(_signable(), finding="G15/other")
    assert other == f"{path.name} signs another finding; Chris Keeper runs {again}"
    signer = hint(_signable(), person="Sam Other")
    assert signer == (f"{path.name} was signed by Sam Other, who is not the statistician; Chris "
                      f"Keeper signs it off with {again}")  # fmt: skip
    assert signer.values["signer"] == "Sam Other"
    unread = hint(_signable(), schema="another")
    _says(unread, f"{path.name} is not a sign-off it can read",
          "{file} is not a sign-off it can read", file=path.name)  # fmt: skip


def test_a_sign_off_by_an_author_nobody_lists_is_said_with_what_it_names(tmp_path: Path) -> None:
    ada = {"authors": [{"given": "Ada", "family": "Example", "orcid": "0000-0001-5109-3700"}]}
    project = Project(tmp_path, {}, ada)
    signable = _signable("author")
    path = sign_offs.sign(project, signable, sign_offs.Holder("Sam Other"))
    command = "`manuscript-guard sign --as <author> --finding G15/cox`"
    (one,) = sign_offs.settle(project, signable)
    assert one.hint == (f"{path.name} was signed by Sam Other, and authors.yaml lists no one "
                        f"author of that name; an author signs it off with {command}")  # fmt: skip
    sign_offs.sign(project, signable, sign_offs.Holder("Sam Other", "0000-0002-1825-0097"))
    (one,) = sign_offs.settle(project, signable)
    assert "lists no one author of that name and ORCID iD; an author" in one.hint
    assert one.hint.values == {"file": path.name, "signer": "Sam Other", "command": command}


# --- what would be sent


def test_a_key_or_a_path_in_a_file_is_said_with_the_file_the_line_and_the_kind(
    tmp_path: Path,
) -> None:
    def found(line: str) -> str:
        ((_at, key),) = keys.keys_in_text(line)
        (one,) = sent.key_findings("PACKAGE", "package-key", "a.R", HERE, None, [key])
        return one.message

    password = found('password = "' + "aB3$dE5" + 'fG7hJ9"')
    _says(password, "a.R, line 1: a password written into the file, which would be published with "
          "it", "{file}, line {line}: {kind}, which would be published with it", file="a.R", line=1,
          kind="a password written into the file")  # fmt: skip
    assert isinstance(password.values["kind"], Said)
    token = found('api_key = "' + "aB3dE5fG7hJ9kL1m" + 'N3pQ5rS7tU9vW1xY3z"')
    assert token.values["kind"].values == {"word": "api_key"}
    assert sent._kind("github-pat") == "a key of the kind betterleaks names github-pat"
    assert sent._kind("github-pat").values == {"kind": "github-pat"}

    home = "C:/" + "Users/ada/data.csv"
    one = sent.path_finding("PACKAGE", "x", "a.R", HERE, f'read("{home}")\n')
    _says(one.message, "a.R: a line names a path on the author's own computer, the first on line 1",
          "{file}: a line names a path on the author's own computer, the first on line {line}",
          file="a.R", line=1)  # fmt: skip
    two = sent.path_finding("PACKAGE", "x", "a.R", HERE, f'\nread("{home}")\nread("{home}")\n')
    assert two.message == ("a.R: 2 lines name a path on the author's own computer, the first on "
                           "line 2")  # fmt: skip
    assert two.message.values == {"file": "a.R", "count": 2, "line": 2}


def test_a_column_of_identifiers_is_said_with_each_kind_and_how_many(tmp_path: Path) -> None:
    project = Project(tmp_path, {}, {})
    table = b"patient_name,mail2\nAda,ada@site.org\nBo,bo@site.org\nCy,\n"
    files = [sent.Sent("d.csv", "1" * 64, data=table, shared_data=True),
             sent.Sent("d.rds", "2" * 64, data=b"", shared_data=True)]  # fmt: skip
    found, _signable = sent.check_sent(project, files, gate="PACKAGE", prefix="package")
    said = {str(one.message): one.message for one in found}
    assert sorted(said) == [
        "d.csv, column 'mail2': e-mail address, 2 values; the file would be shared whole",
        "d.csv, column 'patient_name': its name says a person's name; the file would be shared "
        "whole",
        "d.rds is shared, and is not a delimited text file the tool reads, so nothing looked in it "
        "for direct identifiers",
    ]
    mail = made_of(said[min(said)])["values"]
    assert mail["file"] == "d.csv"
    assert mail["found"]["pattern"] == "{column}: {found}"
    assert mail["found"]["values"]["column"] == {"pattern": "column {name}",
                                                 "values": {"name": "'mail2'"}}  # fmt: skip
    assert mail["found"]["values"]["found"] == {
        "pattern": "{kind}, {count} values",
        "values": {"kind": {"pattern": "e-mail address", "values": {}}, "count": 2},
    }
    one = identifiers.Identified(identifiers.Column("", 3).label(), say("a date of birth"),
                                 (("NHS number", 1), ("card number", 4)))  # fmt: skip
    assert one.said() == ("column 3: its name says a date of birth; NHS number, 1 value; card "
                          "number, 4 values")  # fmt: skip


def test_each_kind_a_column_may_hold_is_a_sentence_to_translate() -> None:
    assert set(identifiers.KINDS) == {*numbers.STRONG, *numbers.WEAK, "e-mail address"}
    assert all(isinstance(kind, Said) for kind in identifiers.KINDS.values())
    assert all(isinstance(named, Said) for named in identifiers.NAMED)
    assert all(isinstance(role, Said) for role in sign_offs.ROLES.values())


def test_where_a_custodian_lets_a_manuscript_go_names_the_host_apart(tmp_path: Path) -> None:
    paper = {"custodian": {"restricts_sending": True}, "review": {"models": ["openai/some-model"]}}
    project = Project(tmp_path, paper, {})
    (signable,) = custodian.send_signables(project)
    said = signable.findings[0].message
    host = said.values["host"]
    _says(said, "the data custodian restricts where the manuscript and its results may be sent, "
          f"and review.models sends them to {host}",
          "the data custodian restricts where the manuscript and its results may be sent, and "
          "review.models sends them to {host}", host=host)  # fmt: skip
    from manuscript_guard.panel.providers import configured_models

    elsewhere = configured_models({"review": {"models": ["mistral/some-model"]}})
    (one,) = custodian.unauthorised(project, elsewhere)
    assert one.message == ("the data custodian restricts where the manuscript may be sent, and "
                           f"{elsewhere[0].provider.host} is not one review.models names")
    assert one.message.values == {"host": elsewhere[0].provider.host}


def test_an_ollama_that_passes_a_call_on_is_said_with_its_host() -> None:
    from dataclasses import replace

    from manuscript_guard.panel.providers import Place, configured_models

    (model,) = configured_models({"review": {"models": ["ollama/some-model"]}})
    host = model.provider.host
    cloud = replace(model, place=Place(passed_to="ollama.com"))
    _says(custodian.where_sent(model.provider, [cloud]), f"{host} and on to Ollama's servers",
          "{host} and on to Ollama's servers", host=host)  # fmt: skip
    lab = replace(model, place=Place(passed_to="gpu.lab.example"))
    _says(custodian.where_sent(model.provider, [lab]), f"{host} and on to gpu.lab.example",
          "{host} and on to {others}", host=host, others="gpu.lab.example")  # fmt: skip
    # Beside it, one that Ollama has said nothing of is signed for as Ollama's own.
    _says(custodian.where_sent(model.provider, [lab, model]),
          f"{host} and on to gpu.lab.example, Ollama's servers",
          "{host} and on to {others}", host=host,
          others="gpu.lab.example, Ollama's servers")  # fmt: skip
    # Of a model that Ollama has said nothing of, no more is said than is known.
    _says(custodian.where_sent(model.provider, [model]),
          f"{host}, which may pass it on to Ollama's servers",
          "{host}, which may pass it on to Ollama's servers", host=host)  # fmt: skip
    (other,) = configured_models({"review": {"models": ["mistral/some-model"]}})
    assert custodian.where_sent(other.provider, [other]) == other.provider.host


# --- the command


def test_reworded_s_json_gives_what_each_finding_is_made_of(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    was, now = tmp_path / "was.md", tmp_path / "now.md"
    was.write_text("It was 12.\n", encoding="utf-8")
    now.write_text("It was.\n", encoding="utf-8")
    assert main(["reworded", str(now), "--before", str(was), "--json"]) == 1
    (one,) = json.loads(capsys.readouterr().out)["findings"]
    assert one["message"] == "the number '12' is gone: it stood on line 1 before the edit"
    assert one["said"]["message"]["values"] == {
        "what": {"pattern": "the number '{number}'", "values": {"number": "12"}},
        "lines": {"pattern": "line {lines}", "values": {"lines": 1}},
    }
