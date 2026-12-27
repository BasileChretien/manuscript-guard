"""What the package, a deposit, a communication and the project's own files are said to have
wrong keeps its pattern and its values (`said`), as `test_said.py` holds the other areas."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml
from test_package import ready

from manuscript_guard.communicate import brief, lifecycle, own_doi, sharing, status
from manuscript_guard.contracts import load_namespace, load_project
from manuscript_guard.contracts import project as project_file
from manuscript_guard.contracts._schema import validate
from manuscript_guard.deposit import (
    bound,
    bundles,
    counts,
    helpers,
    metadata,
    plan,
    preflight,
    verification,
)
from manuscript_guard.deposit.code_loads import Found, Reading
from manuscript_guard.deposit.code_places import Tree

# `crate` takes `people` and `settings` from their modules when it is first loaded. Loaded
# inside a test that has put stand-ins there, it would keep them for every test after it.
from manuscript_guard.deposit.crate import CRATE  # noqa: F401
from manuscript_guard.deposit.write import manifest_text
from manuscript_guard.said import Said, made_of, say
from manuscript_guard.sent.keys import WITHHELD

TOKEN = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
ROOT = Path("paper")


def _entry(path: str, why: str = "") -> plan.Entry:
    return plan.Entry(path, why or say("a figure"), "0" * 64, 1)


# ------------------------------------------------------------------------ the package


def test_what_a_script_loads_is_said_with_the_script_the_file_and_what_it_does() -> None:
    """The verb is a sentence of its own, and a results file's script another pattern: "was
    written by" turns the two round."""
    loads = made_of(helpers._sentence(Found("lib/a.py", "analysis/b.py", 3, say("imports"))))
    assert loads == {
        "pattern": "{script} {loads} {file}",
        "values": {"script": "analysis/b.py", "loads": {"pattern": "imports", "values": {}},
                   "file": "lib/a.py"}}  # fmt: skip
    written = Found("lib/a.py", "results/r.json", None, helpers.WRITTEN_BY)
    assert made_of(helpers._sentence(written)) == {
        "pattern": "{results} was written by {script}",
        "values": {"results": "results/r.json", "script": "lib/a.py"}}  # fmt: skip


def test_the_reason_of_a_file_taken_for_a_script_begins_as_the_readme_looks_for_it() -> None:
    """`texts.readme` lists the folders of the files whose reason begins with `WHY`, and the
    patterns are written out, so this holds them to it."""
    for verb in (say("imports"), helpers.WRITTEN_BY):
        why = helpers._reason(Found("lib/a.py", "analysis/b.py", 3, verb))
        assert why == f"{helpers.WHY} analysis/b.py {verb}"
        assert isinstance(why, Said) and why.startswith(helpers.WHY)


@pytest.mark.parametrize("optional", [False, True])
def test_a_script_s_file_left_out_says_why_apart(optional: bool) -> None:
    held = SimpleNamespace(entries={}, withheld=[], tracked=None)
    project = SimpleNamespace(root=ROOT, path=lambda name: ROOT / name)
    said = helpers._Helpers(held, project, False, set())
    found = Found("manuscript/a.py", "analysis/b.py", 3, say("runs"), optional)
    said._left_out(found, said._stays_out(found.path))
    (left,) = said.findings
    assert left.message == (
        "analysis/b.py runs manuscript/a.py, which the package leaves out (a file of the "
        "manuscript's folder, which goes with --with-manuscript)"
        + (", and the script may do without it" if optional else ""))  # fmt: skip
    made = made_of(left.message)
    assert made["pattern"] == "{loads}, which the package leaves out ({why})" + (
        ", and the script may do without it" if optional else "")  # fmt: skip
    assert made["values"]["why"]["pattern"].startswith("a file of the manuscript's folder")


def test_a_path_a_script_computes_and_one_outside_the_project_are_sentences(tmp_path) -> None:
    """What the code reading could not follow is a clause of the finding's own sentence, and
    the call and the path are its values."""
    (tmp_path / "a.R").write_text("source(x)\nsource('../../up.R')\nlapply(f, source)\n",
                                  encoding="utf-8")  # fmt: skip
    (tmp_path / "b.py").write_text("import sys\nsys.path.append('../../out')\nexec(code)\n",
                                   encoding="utf-8")  # fmt: skip
    reading = Reading(Tree(tmp_path))
    read = [reading.read(name) for name in ("a.R", "b.py")]
    said = [one.said for loaded in read for one in (*loaded.unread, *loaded.outside)]
    assert [str(one) for one in said] == [
        "source() of a path the code computes", "source() of files the code computes",
        "sources ../../up.R, which is outside the project", "exec() of code it computes",
        "looks for imports in ../../out, which is outside the project"]  # fmt: skip
    assert all(isinstance(one, Said) for one in said)
    assert made_of(said[0])["values"] == {"call": "source"}
    assert made_of(said[2])["values"] == {"loads": {"pattern": "sources", "values": {}},
                                          "path": "../../up.R"}  # fmt: skip


def test_a_name_taken_says_why_the_file_goes_in() -> None:
    project = SimpleNamespace(root=ROOT)
    (taken,) = plan._names_taken(project, [_entry("readme.md", plan.LINK)])
    assert made_of(taken.message) == {
        "pattern": "{file} ({why}) would be written at {place}, which the package holds already",
        "values": {"file": "readme.md", "why": {"pattern": str(plan.LINK), "values": {}},
                   "place": "README.md"}}  # fmt: skip
    (over,) = bundles.name_taken((_entry("a"), _entry("A")))
    assert over.message == "A (a figure) would be written over a"
    assert made_of(over.message)["values"]["why"] == {"pattern": "a figure", "values": {}}


def test_every_reason_a_file_goes_in_is_a_sentence_and_the_manifest_holds_plain_text(
    project: Path,
) -> None:
    """The reason a file goes in may stand in a finding, so each keeps its pattern; MANIFEST.yaml
    is written by a YAML writer that refuses anything but a plain text."""
    sources = project / "literature" / "sources"
    sources.mkdir(exist_ok=True)
    (sources / "a.txt").write_text("a cited work's text", encoding="utf-8")
    (project / "figures" / "_notes").mkdir()
    loaded, _ = load_project(ready(project))
    results = load_namespace(loaded)[1]
    made = plan.plan_package(loaded, results, with_manuscript=True, ro_crate=True)
    plain = [entry.path for entry in made.entries if not isinstance(entry.why, Said)]
    assert not plain, plain
    away = {held.path: held.why for held in made.withheld}
    assert isinstance(away["literature/sources/"], Said)
    listed = yaml.safe_load(manifest_text(loaded, made, checked=True))["withheld"]
    assert {one["path"]: one["why"] for one in listed} == away


def test_a_small_count_says_its_place_apart() -> None:
    document = {
        "tables": {"t": {"columns": ["group", "n"], "rows": [["a", "3"], ["b", "40"]]}},
        "models": {"m": {"events": 2, "events_by_level": {"sex": {"F": 1, "M": 60}}}},
        "variables": {"v": {"observed": {"missing": 4}}},
    }
    small = counts.small_in(document, "results/a.json", 5)
    assert [(str(one.where), one.count) for one in small] == [
        ("table t, row 1, column 2", 3), ("model m, events", 2),
        ("model m, events_by_level sex F", 1), ("variable v, missing", 4)]  # fmt: skip
    assert made_of(small[0].where) == {
        "pattern": "table {table}, row {row}, column {column}",
        "values": {"table": "t", "row": 1, "column": 2}}  # fmt: skip


def test_a_large_table_is_read_without_a_sentence_for_each_count(monkeypatch) -> None:
    """A count's place is put in words where the count is small, and few of thousands are."""
    made: list[str] = []
    monkeypatch.setattr(counts, "say", lambda pattern, **values: made.append(pattern) or
                        say(pattern, **values))  # fmt: skip
    rows = [["a", str(100 + n)] for n in range(200)] + [["b", "3"]]
    levels = {f"l{n}": 100 + n for n in range(200)}
    document = {
        "tables": {"t": {"columns": ["group", "n"], "rows": rows}},
        "models": {"m": {"events": 500, "events_by_level": {"site": levels}}},
        "variables": {"v": {"observed": {"missing": 90}}},
    }
    (small,) = counts.small_in(document, "results/a.json", 5)
    assert small.where == "table t, row 201, column 2" and len(made) == 1


def test_a_date_that_is_a_list_is_shown_as_the_list_it_is(monkeypatch) -> None:
    """`say` joins a list with commas, and a joined one would read as a day of the calendar."""
    given = {"date": ["2026-11-02"]}
    monkeypatch.setattr(plan, "settings", lambda _project: given)
    monkeypatch.setattr(metadata, "people", lambda _project: [SimpleNamespace(name="A B")])
    (found,) = plan._described(SimpleNamespace(root=ROOT), None, "citation")
    assert found.message.startswith("package.date is ['2026-11-02'], which is no day of the ")


def test_the_licences_and_authors_of_a_record_are_counted(monkeypatch) -> None:
    from manuscript_guard.deposit import texts

    monkeypatch.setattr(texts, "licences", lambda _project: ["MIT", "CC-BY-4.0"])
    assert made_of(metadata.licence_note(None))["values"] == {"count": 2}
    monkeypatch.setattr(metadata, "people", lambda _project: [SimpleNamespace(name="")])
    assert made_of(metadata.creators_note(None))["values"] == {"count": 1}


@pytest.mark.parametrize("loose", [("a.tex",), ("a.tex", "b/c.tex")])
def test_bindings_the_latex_reader_never_reached_are_said_of_one_file_or_several(
    monkeypatch, tmp_path, loose
) -> None:
    from manuscript_guard.text.latex import views

    document = SimpleNamespace(sources=[SimpleNamespace(path=p, loose=True) for p in loose])
    placed = SimpleNamespace(namespace="results")
    refusal = say("{place} ({why})", place="manuscript/x.tex:3", why=say("a macro"))
    monkeypatch.setattr(bound, "manuscript_format", lambda _folder: bound.LATEX)
    monkeypatch.setattr(views, "bindings", lambda _source: ([placed], []))
    monkeypatch.setattr(bound, "_documents", lambda _project: [(False, document)])
    monkeypatch.setattr(bound, "_first_refusal", lambda _document: ((1,), refusal))
    monkeypatch.setattr(bound, "_latex_rows", lambda _project: [(None, None), (None, refusal)])
    said = bound.latex_unread(SimpleNamespace(path=lambda _name: tmp_path))
    files = [f"manuscript/{path}" for path in loose]
    one = len(loose) == 1
    assert said == (
        f"{', '.join(files)} {'holds' if one else 'hold'} bindings, and nothing the reader reads "
        f"inputs {'it' if one else 'them'}, so they are not listed (the reader stops at "
        "manuscript/x.tex:3 (a macro)); past manuscript/x.tex:3 (a macro), which the reader "
        "refuses, each binding is listed with no heading known")  # fmt: skip
    first = made_of(said)["values"]["first"]
    assert first["values"]["files"] == files
    assert first["values"]["refusal"]["values"]["why"] == {"pattern": "a macro", "values": {}}


def test_a_package_that_failed_alone_lists_what_it_did_not_reproduce(monkeypatch) -> None:
    run = {"files_unchanged_since": True, "ran_on": "2026-12-01", "failed": ["a.json", "b.json"]}
    monkeypatch.setattr(verification, "package_run", lambda *_given: run)
    (found,) = bundles._run_alone(SimpleNamespace(root=ROOT), "x")
    assert found.message == ("the run of the package alone on 2026-12-01 did not reproduce "
                             "a.json, b.json")  # fmt: skip
    assert made_of(found.message)["values"] == {"day": "2026-12-01",
                                                "files": ["a.json", "b.json"]}  # fmt: skip


def test_a_deposit_the_custodian_has_not_signed_counts_its_files(monkeypatch) -> None:
    from manuscript_guard.panel import custodian

    monkeypatch.setattr(custodian, "restricts_sending", lambda _project: True)
    project = SimpleNamespace(root=ROOT)
    entries = (_entry("results/a.json"), _entry("README.md"))
    package = plan._deposit_signable(project, list(entries), False).findings[0]
    assert made_of(package.message)["values"] == {"files": 2, "results": 1}
    sent = preflight.signable(project, "zenodo", "release", entries).findings[0]
    assert made_of(sent.message)["values"] == {"count": 2, "target": "zenodo"}


# ------------------------------------------------------------------- a communication


def _shared(monkeypatch, policy: object, channel: str = "blog", where: str | None = "a-blog",
            published: str | None = None) -> object:  # fmt: skip
    monkeypatch.setattr(sharing, "_policy", lambda _project: policy)
    project = SimpleNamespace(paper={"publication": {"published_on": published}})
    front = {"attachments": ["a.pdf", "b.docx"], "version_shared": "preprint"}
    (found,) = sharing.sharing_findings(project, ROOT, front, channel, {"where": where},
                                        date(2026, 12, 1))  # fmt: skip
    return found


def test_an_upload_the_journal_does_not_allow_is_one_sentence_for_each_reason(monkeypatch) -> None:
    preprint = {"where": ["a-blog"], "embargo_months": 12}
    said = [
        _shared(monkeypatch, None),
        _shared(monkeypatch, None, channel="", where=None),
        _shared(monkeypatch, None, where=None),
        _shared(monkeypatch, {}),
        _shared(monkeypatch, {"preprint": {"where": ["x", "y"]}}),
        _shared(monkeypatch, {"preprint": {"where": []}}),
        _shared(monkeypatch, {"preprint": preprint}),
        _shared(monkeypatch, {"preprint": preprint}, published="2026-11-30"),
    ]
    made = [made_of(one.message) for one in said]
    assert len({one["pattern"] for one in made}) == len(said)
    assert all(one["values"]["files"] == ["a.pdf", "b.docx"] for one in made)
    assert all(str(one.message).startswith("it uploads a.pdf, b.docx, and ") for one in said)
    assert made[4]["values"] == {"files": ["a.pdf", "b.docx"], "version": "preprint",
                                 "places": ["x", "y"], "channel": "blog",
                                 "where": "a-blog"}  # fmt: skip
    assert "be shared at nowhere, and" in said[5].message
    assert made[7]["values"]["day"] == "2027-11-30" and made[7]["values"]["months"] == 12


def test_a_doi_crossref_does_not_know_yet_is_worth_asking_again(monkeypatch) -> None:
    record = {"doi": "10.1234/abc", "looked_up_on": date(2026, 12, 1),
              "crossref": {"status": "absent"}}  # fmt: skip
    monkeypatch.setattr(own_doi, "record_path", lambda _project: ROOT)
    monkeypatch.setattr(own_doi, "read_record", lambda _project: record)
    hints = {}
    for out in ("accepted", "published-online"):
        paper = {"publication": {"doi": "10.1234/abc", "status": out}}
        (found,) = own_doi.findings(SimpleNamespace(paper=paper))
        assert made_of(found.message)["values"] == {"doi": "10.1234/abc", "day": "2026-12-01"}
        hints[out] = found.hint
    assert hints["accepted"] == hints["published-online"] + (
        "; a publisher often registers the DOI when the paper is published, so ask again "
        "then")  # fmt: skip


def test_a_text_ahead_of_its_paper_says_what_it_links_and_a_status_not_given_apart() -> None:
    project = SimpleNamespace(paper={"publication": {"doi": "10.1234/abc"}})
    (found,) = status.status_findings(project, ROOT, "See https://doi.org/10.1234/abc today.")
    assert made_of(found.message)["values"] == {
        "links": {"pattern": "it links the paper's DOI, {doi}", "values": {"doi": "10.1234/abc"}},
        "status": {"pattern": "not given", "values": {}}}  # fmt: skip


def test_an_embargo_says_when_it_lifts() -> None:
    project = SimpleNamespace(paper={"publication": {"embargo_until": "2999-01-01T09:01+09:00"}})
    (found,) = lifecycle.embargo_findings(project, ROOT)
    assert made_of(found.message)["values"] == {"moment": "2999-01-01 00:01 UTC"}


def test_a_brief_s_statement_is_named_with_the_file_it_quotes(monkeypatch) -> None:
    monkeypatch.setattr(brief, "_sources", lambda _project: {"main.md": [("one.",)]})
    held = tuple(brief.Statement(name, "findings", "t", file, "two.", (), None)
                 for name, file in (("a", "main.md"), ("b", "other.md")))  # fmt: skip
    found = brief.quote_findings(None, brief.Brief(ROOT, held))
    assert [made_of(one.message)["values"] for one in found] == [
        {"name": "a", "file": "main.md"}, {"name": "b", "file": "other.md"}]  # fmt: skip


# ----------------------------------------------------------------- the project's files


def test_a_file_its_schema_refuses_says_the_place_apart() -> None:
    found = validate({"authors": [3]}, "authors", ROOT).findings
    place = {made_of(one.message)["values"]["where"] for one in found
             if isinstance(made_of(one.message)["values"]["where"], str)}  # fmt: skip
    assert "authors/0" in place
    (whole,) = validate([], "authors", ROOT).findings
    assert whole.message == "(root): [] is not of type 'object'"
    assert made_of(whole.message)["values"]["where"] == {"pattern": "(root)", "values": {}}
    assert made_of(whole.hint) == {"pattern": "see the {schema} schema",
                                   "values": {"schema": "authors"}}  # fmt: skip


def test_a_key_typed_into_a_project_s_file_is_withheld_from_the_values_too() -> None:
    """A schema quotes the value it refuses, and a convention's pattern is quoted whole."""
    refused = validate({"authors": TOKEN}, "authors", ROOT).findings
    entry = {"id": "a", "pattern": f"[{TOKEN}"}
    refused += project_file._unusable_conventions({"conventions": [entry]}, ROOT).findings
    said = [json.dumps(one.as_dict()) for one in refused]
    assert len(said) >= 2 and not any(TOKEN in one for one in said)
    assert all(made_of(one.message) for one in refused if WITHHELD in one.message)
    assert sum(WITHHELD in one.message for one in refused) == 2


def test_a_password_seen_only_beside_its_name_takes_the_values_with_it(monkeypatch) -> None:
    """The place names it and the schema quotes it, so neither value alone is a secret."""
    from manuscript_guard.contracts import _schema

    secret = "hunter2-Xy7!pQ"
    asked = {"properties": {"password": {"type": "integer"}}}
    monkeypatch.setattr(_schema, "load_schema", lambda _name: asked)
    (found,) = validate({"password": secret}, "any", ROOT).findings
    assert found.message == f"password: '{WITHHELD}' is not of type 'integer'"
    assert made_of(found.message) is None and secret not in json.dumps(found.as_dict())


def test_tex_outside_maths_says_why_and_what_to_do_apart() -> None:
    said = project_file.outside_maths("TGF-$\\beta$1 is")
    assert said == (
        "`\\beta` stands after a `$` that opens no maths, since a digit follows the next `$`, "
        "and the document is printed without it; put the digit inside the dollar signs or a "
        "space before it, or write `\\$` for a dollar sign that is only one")  # fmt: skip
    made = made_of(said)["values"]
    assert made["first"]["values"]["command"] == "\\beta"
    assert made["first"]["values"]["how"]["pattern"].startswith("stands after a `$` that opens")
    assert made["rest"]["values"]["money"]["pattern"].startswith("write `\\$` for a dollar")
    past = project_file.outside_maths("[18F]FDG and \\beta")
    assert made_of(past)["values"]["sign"] == {"pattern": "a `[`", "values": {}}
    keyword = project_file.outside_maths("a \\beta b", keyword=True)
    assert made_of(keyword)["values"]["rest"]["values"]["as_text"] == {
        "pattern": "write it as text and not as maths", "values": {}}  # fmt: skip


@pytest.mark.parametrize(
    ("character", "said"),
    [
        ("\x07", "the control character U+0007"),
        ("\ud800", "the surrogate U+D800"),
        ("\ufffe", "the non-character U+FFFE"),
    ],
)
def test_a_character_no_document_can_carry_is_named_by_its_kind(character, said) -> None:
    (found,) = project_file._unprintable({"title": f"a{character}"}, ROOT).findings
    assert found.message == f"title: holds {said}, which no document can carry"
    named = made_of(found.message)["values"]["character"]
    assert named == {"pattern": said.rsplit(" ", 1)[0] + " {code}",
                     "values": {"code": said.rsplit(" ", 1)[1]}}  # fmt: skip


def test_a_letter_an_escape_takes_says_what_the_escape_is_apart(tmp_path) -> None:
    path = tmp_path / "paper.yaml"
    path.write_text('title: "The $\\nu$ and $\\tau$"\n', encoding="utf-8")
    line, tab = project_file._lost_letters(path).findings
    assert line.message == ("title: `\\nu` between double quotation marks is the end of a line and "
                            "then `u`, so the document loses the `n`")  # fmt: skip
    said = [made_of(one.message)["values"]["said"]["values"] for one in (line, tab)]
    assert [one["reads_as"]["pattern"] for one in said] == ["the end of a line", "a tab"]
    assert [one["letter"] for one in said] == ["n", "t"]


def test_a_convention_that_names_nothing_says_why_apart() -> None:
    entries = [{"id": "  ", "pattern": "a"}, {"id": "a\nb", "pattern": "a"}]
    found = project_file._unusable_conventions({"conventions": entries}, ROOT).findings
    assert [made_of(one.message)["values"]["why"]["pattern"] for one in found] == [
        "it holds nothing but spaces", "it runs over more than one line"]  # fmt: skip
