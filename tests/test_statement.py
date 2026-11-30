"""The AI-use statement the build writes where `{{statement.ai_use}}` is placed, and how a paper
cites the toolkit (#805).

On a real study (the bisphosphonates paper, 2026-11-26) an agent wrote the statement by hand from
the records and cited the toolkit by an entry somebody had made, with no version. The statement
says what the records and the authors' declaration say, and nothing where the authors declared
nothing; G2, G4, G7, the build and the LaTeX values read it as they read a bound value.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
import yaml

from manuscript_guard import __version__, software, statement
from manuscript_guard.cli import main
from manuscript_guard.contracts import load_namespace, load_project

BINDING = "{{statement.ai_use}}"
needs_pandoc = pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not here")
#: A model's reading of the manuscript, as `review --run` files one.
READING = {
    "schema": "manuscript-guard/review/1",
    "reader": "openai/gpt-5.1",
    "reviewed_on": "2026-11-20",
    "round": 1,
    "provenance": {"provider": "openai", "model": "gpt-5.1"},
    "findings": [],
}


def declare(root: Path, *uses: dict) -> None:
    path = root / "authors.yaml"
    record = yaml.safe_load(path.read_text(encoding="utf-8"))
    record["ai_use"] = {"declared_by": "Ada Example", "declared_on": "2026-11-30",
                        "uses": list(uses)}  # fmt: skip
    path.write_text(yaml.safe_dump(record, allow_unicode=True), encoding="utf-8")


def use(tool: str = "Claude Opus 5", **more: str) -> dict:
    return {"tool": tool, "provider": "Anthropic", "purpose": "drafting",
            "what": "it drafted the Introduction, which the authors rewrote.", **more}  # fmt: skip


def read_by_a_model(root: Path) -> None:
    folder = root / "review" / "round-1"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "gpt.yaml").write_text(yaml.safe_dump(READING), encoding="utf-8")


def place(root: Path, text: str = BINDING) -> None:
    path = root / "manuscript" / "main.md"
    path.write_text(path.read_text(encoding="utf-8") + f"\n\n## Use of AI\n\n{text}\n",
                    encoding="utf-8")  # fmt: skip


@pytest.fixture
def no_readings(project: Path) -> Path:
    """The example with no record of a model at work."""
    from manuscript_guard.gates.ai_use import model_work

    for work in model_work(load_project(project)[0]):
        (project / work.record).unlink(missing_ok=True)
    assert model_work(load_project(project)[0]) == []
    return project


def said(root: Path) -> statement.Statement:
    return statement.ai_use_statement(load_project(root)[0])


# -------------------------------------------------------------------------------- the text


def test_it_says_each_use_the_authors_declare(no_readings: Path) -> None:
    declare(no_readings, use(), use("DeepL", provider="", purpose="translation",
                                    what="it translated\n  the abstract"))  # fmt: skip
    assert said(no_readings).plain == (
        "Claude Opus 5 (Anthropic) was used for drafting the text: it drafted the Introduction, "
        "which the authors rewrote. DeepL was used for translation: it translated the abstract. "
        "The numbers of the manuscript were bound to the analysis and to the sources cited with "
        f"manuscript-guard, version {__version__}."
    )


def test_it_says_what_each_model_on_record_did(no_readings: Path) -> None:
    declare(no_readings)
    read_by_a_model(no_readings)
    folder = no_readings / "review" / "design" / "round-1"
    folder.mkdir(parents=True)
    (folder / "gpt.yaml").write_text(yaml.safe_dump(
        {**READING, "schema": "manuscript-guard/design-review/1"}), encoding="utf-8")  # fmt: skip
    assert said(no_readings).sentences == (
        "The project's records show that gpt-5.1 (openai) read the manuscript and read the "
        "analysis plan.",
    )


def test_without_a_declaration_there_is_none_whatever_the_records_hold(no_readings: Path) -> None:
    """The records alone would read as the whole, and that is the authors' to say."""
    read_by_a_model(no_readings)
    assert said(no_readings).sentences == () and "authors.yaml" in said(no_readings).why
    assert "uses: []" in said(no_readings).why


def test_an_empty_declaration_and_no_record_say_that_none_was_used(no_readings: Path) -> None:
    declare(no_readings)
    assert said(no_readings).sentences == (statement.NONE_USED,)
    read_by_a_model(no_readings)
    assert statement.NONE_USED not in said(no_readings).sentences


@pytest.mark.parametrize("broken", [{"tool": "X"}, {"what": "y", "tool": " "}, "a word", None])
def test_a_use_that_names_no_tool_or_no_work_is_left_to_its_schema(
    no_readings: Path, broken: object
) -> None:
    declare(no_readings, use(), broken)
    assert len(said(no_readings).sentences) == 1


def test_what_the_authors_typed_prints_as_typed() -> None:
    """A citation, a binding or an emphasis in their words is not one in the document."""
    words = "it wrote [@key], {{results.x}}, *not* $x$, a_b, `c` and <i>"
    written = statement.Statement((words,)).markdown
    assert "\\[\\@key\\]" in written and "\\{\\{results.x\\}\\}" in written
    assert written.endswith(f"version {__version__} [@manuscript-guard].")
    assert "".join(statement._unescaped(written)).startswith(words)


# ------------------------------------------------------------------------- what reads it


def codes(root: Path) -> set[str]:
    from manuscript_guard.cli import _gate_run

    return {finding.code for finding in _gate_run(root)[0].findings}


def findings(root: Path, code: str) -> list:
    from manuscript_guard.cli import _gate_run

    return [finding for finding in _gate_run(root)[0].findings if finding.code == code]


def test_a_project_that_places_none_has_none_in_its_namespace(project: Path) -> None:
    declare(project)
    assert statement.REF not in load_namespace(load_project(project)[0])[0]
    place(project)
    value = load_namespace(load_project(project)[0])[0][statement.REF]
    assert (value.reference, value.namespace) == (BINDING, "statement")


def test_g4_reads_the_models_named_in_it(project: Path) -> None:
    read_by_a_model(project)
    place(project, "An assistant helped.")
    assert "ai-use-model-unnamed" in codes(project)
    path = project / "manuscript" / "main.md"
    path.write_text(path.read_text(encoding="utf-8").replace("An assistant helped.", BINDING),
                    encoding="utf-8")  # fmt: skip
    declare(project, use())
    found = codes(project)
    assert not {"ai-use-model-unnamed", "unresolved-binding", "unclassified-number",
                "prose-as-value", "section-empty"} & found  # fmt: skip


def test_a_binding_with_no_declaration_is_unresolved_and_says_why(project: Path) -> None:
    place(project)
    (found,) = findings(project, "unresolved-binding")
    assert "ai_use" in found.hint and "uses: []" in found.hint
    declare(project)
    assert findings(project, "unresolved-binding") == []


def test_another_statement_is_unresolved(project: Path) -> None:
    declare(project)
    place(project, "{{statement.funding}}")
    (found,) = findings(project, "unresolved-binding")
    assert BINDING in found.hint


def test_g7_counts_the_toolkit_as_cited_and_says_where_nothing_holds_it(project: Path) -> None:
    declare(project)
    assert "toolkit-entry-missing" not in codes(project)
    place(project)
    (found,) = findings(project, "toolkit-entry-missing")
    assert (found.severity, found.path.name) == ("warn", "main.md")
    assert "manuscript-guard cite" in found.hint and "citation-unresolved" not in codes(project)
    bib = project / "literature" / "references.bib"
    bib.write_text(bib.read_text(encoding="utf-8") + "\n" + software.bibtex(), encoding="utf-8")
    found = codes(project)
    assert not {"toolkit-entry-missing", "reference-uncited", "bib-entries-uncited"} & found


def test_the_panel_is_sent_it_as_it_prints(project: Path) -> None:
    from manuscript_guard.panel.prompt import _as_read

    declare(project, use())
    place(project)
    namespace, results, _literature, _ = load_namespace(load_project(project)[0])
    text, _missing = _as_read(BINDING, namespace, results)
    assert "Claude Opus 5 (Anthropic) was used" in text


def test_bind_offers_no_number_the_statement(project: Path) -> None:
    """A number typed as the version is no value of the analysis."""
    from manuscript_guard.binding import unbound

    declare(project)
    place(project)
    path = project / "manuscript" / "main.md"
    path.write_text(path.read_text(encoding="utf-8") + f"\nVersion {__version__} and 4242.\n",
                    encoding="utf-8")  # fmt: skip
    loaded, _ = load_project(project)
    offered = [one.offers for one in unbound(loaded, load_namespace(loaded)[0])
               if hasattr(one, "offers")]  # fmt: skip
    assert statement.REF not in json.dumps(offered, default=str)


def test_latex_prints_it_with_the_citation_as_a_command() -> None:
    from manuscript_guard.build.latex_values import escaped

    made = statement.Statement(("50% of it, by A_B & C",))
    text, cited = statement.in_latex(made.markdown)
    assert cited == "~\\cite{manuscript-guard}."
    assert escaped(text, statement.REF).startswith("50\\% of it, by A\\_B \\& C")
    assert "[@" not in text and not text.endswith(".")


@pytest.fixture
def twin(project: Path) -> Path:
    """The example with its manuscript in LaTeX."""
    from test_latex_twin import TWIN

    shutil.rmtree(project / "manuscript")
    shutil.copytree(TWIN, project / "manuscript")
    return project


def test_a_latex_manuscript_places_it_as_any_binding(twin: Path) -> None:
    from manuscript_guard.build.latex_values import values_files

    read_by_a_model(twin)
    path = twin / "manuscript" / "main.tex"
    text = path.read_text(encoding="utf-8")
    added = "\n\\section{Use of AI}\n\\mg{statement.ai_use}\n"
    path.write_text(text.replace("\\end{document}", added + "\\end{document}"), encoding="utf-8")
    (found,) = findings(twin, "unresolved-binding")
    assert "uses: []" in found.hint
    declare(twin, use())
    said = codes(twin)
    assert not {"ai-use-model-unnamed", "unresolved-binding", "citation-unresolved"} & said
    assert "toolkit-entry-missing" in said
    loaded, _ = load_project(twin)
    namespace, results, _literature, _ = load_namespace(loaded)
    (written,) = [one.text for one in values_files(loaded, namespace, results)
                  if one.path.parent == twin / "manuscript"]  # fmt: skip
    assert "mg@statement.ai_use" in written and "\\cite{manuscript-guard}." in written


# ------------------------------------------------------------------------------- the build


@needs_pandoc
def test_an_offline_build_prints_it_and_adds_the_toolkit_s_entry(project: Path, capsys) -> None:
    """Nothing is written to the author's `references.bib`."""
    from docx import Document

    declare(project, use())
    place(project)
    bib = project / "literature" / "references.bib"
    before = bib.read_bytes()
    assert main(["build", str(project), "--offline", "--skip-checks"]) == 0
    told = capsys.readouterr().out
    assert "toolkit-entry-added" in told or "the build added its own" in told
    assert bib.read_bytes() == before
    built = next((project / "build").glob("manuscript*.docx"))
    text = "\n".join(paragraph.text for paragraph in Document(str(built)).paragraphs)
    assert "Claude Opus 5 (Anthropic) was used for drafting the text" in text
    assert BINDING not in text and "@manuscript-guard" not in text
    assert "Chrétien" in text and "manuscript-guard" in text.rsplit("Chrétien", 1)[1]


@needs_pandoc
def test_a_build_whose_bibliography_holds_the_entry_adds_none(project: Path, capsys) -> None:
    declare(project)
    place(project)
    bib = project / "literature" / "references.bib"
    bib.write_text(bib.read_text(encoding="utf-8") + "\n" + software.bibtex(), encoding="utf-8")
    assert main(["build", str(project), "--offline", "--skip-checks"]) == 0
    assert "the build added its own" not in capsys.readouterr().out


@needs_pandoc
def test_a_returned_document_keeps_the_binding_and_an_edit_of_it_is_refused(
    project: Path, tmp_path: Path, capsys
) -> None:
    """The paragraph is the build's: a co-author's words in it are for the record, and an edit
    beside it comes back."""
    from test_roundtrip import edit_docx

    declare(project, use())
    place(project, f"{BINDING}\n\nThe authors read every word.")
    assert main(["build", str(project), "--offline", "--skip-checks"]) == 0
    built = next((project / "build").glob("manuscript*.docx"))
    path = project / "manuscript" / "main.md"
    before, kept = path.read_text(encoding="utf-8"), path.read_bytes()
    capsys.readouterr()
    assert main(["import", str(built), str(project), "--apply"]) == 0
    assert path.read_text(encoding="utf-8") == before, "nothing changed in Word"
    beside = edit_docx(built, tmp_path / "beside.docx",
                       {"The authors read every word.": "The authors checked every word."})
    assert main(["import", str(beside), str(project), "--apply"]) == 0
    now = path.read_text(encoding="utf-8")
    assert now == before.replace("read every word", "checked every word")
    path.write_bytes(kept)
    edited = edit_docx(built, tmp_path / "edited.docx",
                       {"was used for drafting the text": "was never used"})
    capsys.readouterr()
    assert main(["import", str(edited), str(project), "--apply"]) == 1
    assert BINDING in path.read_text(encoding="utf-8")
    assert "never used" not in path.read_text(encoding="utf-8")
    assert "statement.ai_use" in capsys.readouterr().out


@needs_pandoc
def test_the_annotated_copy_prints_it(project: Path) -> None:
    from docx import Document

    declare(project, use())
    place(project)
    assert main(["build", str(project), "--offline", "--skip-checks", "--annotated"]) == 0
    document = Document(str(project / "build" / "manuscript.annotated.docx"))
    text = "\n".join(paragraph.text for paragraph in document.paragraphs)
    assert "was used for drafting the text" in text and BINDING not in text
    told = "\n".join(cell.text for table in document.tables for row in table.rows
                     for cell in row.cells)  # fmt: skip
    assert "written by the build from the records of models at work" in told


def test_a_live_build_is_told_to_add_the_entry_to_zotero() -> None:
    from manuscript_guard.build.document import zotero_not_ready
    from manuscript_guard.zotero import KEYS_MISSING, client

    alone = client.Readiness(KEYS_MISSING, missing=("manuscript-guard",))
    assert "manuscript-guard cite" in zotero_not_ready(alone)[1]
    assert "add each work" not in zotero_not_ready(alone)[1]
    both = client.Readiness(KEYS_MISSING, missing=("manuscript-guard", "smith2020"))
    assert "manuscript-guard cite" in zotero_not_ready(both)[1]
    assert "add each work" in zotero_not_ready(both)[1]


def test_sync_bib_writes_the_toolkit_s_entry_where_zotero_holds_none(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from manuscript_guard import zotero
    from manuscript_guard.gates import citations

    declare(project)
    place(project)
    asked: list[list[str]] = []
    monkeypatch.setattr(zotero, "export",
                        lambda keys: (asked.append(list(keys)), "@book{a,\n}\n")[1])
    monkeypatch.setattr(citations, "lookup", lambda _keys: zotero.Lookup())
    path, _count = citations.sync_bib(load_project(project)[0])
    assert "manuscript-guard" not in asked[0]
    assert path.read_text(encoding="utf-8").endswith(software.bibtex())
    monkeypatch.setattr(citations, "lookup",
                        lambda keys: zotero.Lookup(found=frozenset(keys)))
    citations.sync_bib(load_project(project)[0])
    assert "manuscript-guard" in asked[1]


# -------------------------------------------------------------------------------- the entry


def test_the_entry_is_of_the_version_that_runs(capsys) -> None:
    assert main(["cite", "--format", "csl-json"]) == 0
    (entry,) = json.loads(capsys.readouterr().out)
    assert (entry["id"], entry["type"], entry["version"]) == (
        "manuscript-guard", "software", __version__)  # fmt: skip
    assert main(["cite", "--format", "bibtex"]) == 0
    written = capsys.readouterr().out
    assert written.startswith("@software{manuscript-guard,\n")
    assert f"version = {{{__version__}}}" in written
    assert main(["cite"]) == 0
    assert "@software{" in (both := capsys.readouterr().out) and '"type": "software"' in both


@pytest.mark.parametrize(("held", "day"), [
    ({"version": __version__, "released": "2026-12-01"}, "2026-12-01"),
    ({"version": "0.0.1", "released": "2026-12-01"}, None),
    ({"version": __version__, "released": "December"}, None),
    ({"version": __version__}, None), ([], None), (None, None),
])
def test_the_day_is_the_one_this_version_s_release_recorded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, held: object, day: str | None
) -> None:
    (tmp_path / "data").mkdir()
    if held is not None:
        (tmp_path / "data" / "release.json").write_text(json.dumps(held), encoding="utf-8")
    monkeypatch.setattr(software.resources, "files", lambda _package: tmp_path)
    assert software.released() == day
    assert ("issued" in software.csl()) is (day is not None)
    assert (f"date = {{{day}}}" in software.bibtex()) is (day is not None)


def test_the_author_is_the_one_citation_cff_gives() -> None:
    cff = yaml.safe_load((Path(__file__).resolve().parent.parent / "CITATION.cff")
                         .read_text(encoding="utf-8"))  # fmt: skip
    (author,) = cff["authors"]
    assert {"family": author["family-names"], "given": author["given-names"]} == software.AUTHOR
    assert (cff["url"], cff["title"]) == (software.URL, software.TITLE)
    assert "version" not in cff
