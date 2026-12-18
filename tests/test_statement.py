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


@pytest.mark.parametrize("broken", [{"tool": "X"}, {"what": "y", "tool": " "}, "a word", None,
                                    {"tool": "ChatGPT", "purpose": "drafting", "what": "."}])
@pytest.mark.parametrize("beside", [True, False], ids=["beside a use", "alone"])
def test_a_use_that_names_no_tool_or_no_work_makes_no_statement(
    no_readings: Path, broken: object, beside: bool
) -> None:
    """Round 1 of #893: dropped, it left a statement with a tool unsaid, or one that none was
    used."""
    declare(no_readings, *([use()] if beside else []), broken)
    made = said(no_readings)
    assert made.sentences == () and "names no tool" in made.why


def test_what_the_authors_typed_prints_as_typed() -> None:
    """A citation, a binding or an emphasis in their words is not one in the document."""
    words = "it wrote [@key], {{results.x}}, *not* $x$, a_b, `c` and <i>"
    written = statement.Statement((words,)).markdown
    assert "\\[&commat;key\\]" in written and "\\{\\{results.x\\}\\}" in written
    assert written.endswith(f"version {__version__} [@manuscript-guard].")
    assert "".join(statement._unescaped(written)).startswith(words)


def test_an_address_in_the_authors_words_is_no_citation() -> None:
    """Round 1 of #893: an escaped `@` is text to pandoc and a citation to what reads them, and
    a live build asked Zotero for @example.org."""
    from manuscript_guard.zotero import find_citations

    made = statement.Statement(("it answered mail at help@example.org, and cited [@key].",))
    found = [use.citekey for use in find_citations(made.markdown, Path("main.md"))]
    assert found == ["manuscript-guard"]
    assert "help@example.org" in statement.in_latex(made.markdown)[0]
    # Written by its number it held the digits 64, and the LaTeX has none (round 2 of #893).
    assert not any(one.isdigit() for one in made.markdown.split("version")[0])


@needs_pandoc
def test_the_latex_written_from_markdown_holds_the_digits_of_the_statement(project: Path) -> None:
    from manuscript_guard.build import latex_out
    from manuscript_guard.text.latex.mask import read

    body = statement.Statement(("it answered mail at help@example.org in 2 hours.",)).markdown
    loaded, _ = load_project(project)
    tex = latex_out._pandoc(loaded, body, [])
    assert "help@example.org" in tex.replace("\\@", "@")
    difference = latex_out.compare_digits(body, tex, read(tex, body=True), citeproc=False)
    assert difference is None


# ------------------------------------------------------------------------- what reads it


def codes(root: Path) -> set[str]:
    from manuscript_guard.running import gate_run

    return {finding.code for finding in gate_run(root)[0].findings}


def findings(root: Path, code: str) -> list:
    from manuscript_guard.running import gate_run

    return [finding for finding in gate_run(root)[0].findings if finding.code == code]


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
    assert "toolkit-entry-outdated" not in found


def test_an_entry_of_another_version_is_said(project: Path) -> None:
    """Round 1 of #893: `sync-bib` writes the version that ran, the text names the one that
    runs, and nothing compared them."""
    declare(project)
    bib = project / "literature" / "references.bib"
    older = software.bibtex().replace(__version__, "0.1.0")
    bib.write_text(bib.read_text(encoding="utf-8") + "\n" + older, encoding="utf-8")
    assert "toolkit-entry-outdated" not in codes(project), "the statement is not placed"
    place(project)
    (found,) = findings(project, "toolkit-entry-outdated")
    assert found.severity == "warn" and "0.1.0" in found.message and __version__ in found.message


def test_a_document_built_before_the_records_changed_is_stale(project: Path) -> None:
    """Round 1 of #893: what the statement says was in no digest."""
    from manuscript_guard.gates.review import document_digest

    declare(project, use())
    before = document_digest(load_project(project)[0])
    declare(project, use(), use("DeepL"))
    assert document_digest(load_project(project)[0]) == before, "the manuscript places none"
    place(project)
    stamped = document_digest(load_project(project)[0])
    declare(project, use("Another"))
    assert document_digest(load_project(project)[0]) != stamped
    declare(project, use(), use("DeepL"))
    assert document_digest(load_project(project)[0]) == stamped
    read_by_a_model(project)
    assert document_digest(load_project(project)[0]) != stamped


def test_a_binding_that_prints_nothing_is_not_placed(project: Path) -> None:
    """Round 2 of #893: the author's own words, and the binding kept in a comment."""
    from manuscript_guard.gates.review import document_digest

    place(project, f"<!-- {BINDING} --> In our own words, with [@manuscript-guard].")
    bib = project / "literature" / "references.bib"
    older = software.bibtex().replace(__version__, "0.1.0")
    bib.write_text(bib.read_text(encoding="utf-8") + "\n" + older, encoding="utf-8")
    declare(project, use())
    before = document_digest(load_project(project)[0])
    declare(project, use("DeepL"))
    assert document_digest(load_project(project)[0]) == before
    assert "toolkit-entry-outdated" not in codes(project), "the build names no version"


def test_the_digest_holds_no_version_of_the_toolkit(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An upgrade changes nothing the authors approved."""
    from manuscript_guard.gates.review import document_digest

    declare(project, use())
    place(project)
    before = document_digest(load_project(project)[0])
    monkeypatch.setattr(statement, "TOOLKIT", "Another sentence, version 99")
    assert document_digest(load_project(project)[0]) == before


def test_a_communication_binds_no_statement() -> None:
    """Round 1 of #893: its Markdown, the citation among it, would have been a post's text."""
    from manuscript_guard.text.placeholders import INLINE_NAMESPACES, VALUE_NAMESPACES, parse

    ((bound,), _malformed) = parse(BINDING)
    assert bound.is_value and bound.namespace in INLINE_NAMESPACES
    assert bound.namespace not in VALUE_NAMESPACES


def test_the_panel_is_sent_it_as_it_prints(project: Path) -> None:
    from manuscript_guard.panel.prompt import _as_read

    declare(project, use())
    place(project)
    namespace, results, _literature, _ = load_namespace(load_project(project)[0])
    text, _missing = _as_read(BINDING, namespace, results)
    assert "Claude Opus 5 (Anthropic) was used" in text
    declare(project, use(what="it answered help@example.org"))
    namespace, results, _literature, _ = load_namespace(load_project(project)[0])
    assert "it answered help@example.org" in _as_read(BINDING, namespace, results)[0]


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
    assert not {"ai-use-model-unnamed", "unresolved-binding", "toolkit-entry-missing"} & said
    (found,) = findings(twin, "citation-unresolved")
    assert "manuscript-guard cite" in found.hint, "no build of a LaTeX manuscript adds it"
    loaded, _ = load_project(twin)
    namespace, results, _literature, _ = load_namespace(loaded)
    (written,) = [one.text for one in values_files(loaded, namespace, results)
                  if one.path.parent == twin / "manuscript"]  # fmt: skip
    assert "mg@statement.ai_use" in written and "\\cite{manuscript-guard}." in written


def test_a_binding_in_the_authors_own_package_places_it(twin: Path) -> None:
    """Round 4 of #893: only `.md` and `.tex` files were looked in for the name, so the binding
    resolved to nothing and the finding said nothing of why."""
    path = twin / "manuscript" / "main.tex"
    text = path.read_text(encoding="utf-8")
    text = text.replace("\\begin{document}", "\\usepackage{declared}\n\\begin{document}", 1)
    path.write_text(text.replace("\\end{document}", "\\aiuse\n\\end{document}"), encoding="utf-8")
    package = twin / "manuscript" / "declared.sty"
    package.write_text("\\newcommand{\\aiuse}{\\mg{statement.ai_use}}\n", encoding="utf-8")
    (found,) = findings(twin, "unresolved-binding")
    assert "uses: []" in found.hint
    declare(twin, use())
    assert "unresolved-binding" not in codes(twin)


def test_a_newer_toolkit_alone_leaves_the_values_file_as_written(twin: Path, monkeypatch) -> None:
    """Round 1 of #893: the version in the statement failed the file at each upgrade."""
    path = twin / "manuscript" / "main.tex"
    text = path.read_text(encoding="utf-8")
    added = "\n\\section{Use of AI}\n\\mg{statement.ai_use}\n"
    path.write_text(text.replace("\\end{document}", added + "\\end{document}"),
                    encoding="utf-8")  # fmt: skip
    declare(twin, use())
    assert main(["values", str(twin)]) == 0
    assert "values-file-stale" not in codes(twin)
    # What the file prints, and not what runs, is what the reference is held to (round 3).
    bib = twin / "literature" / "references.bib"
    held = bib.read_text(encoding="utf-8")
    bib.write_text(held + "\n" + software.bibtex(), encoding="utf-8")
    monkeypatch.setattr(statement, "TOOLKIT", statement.TOOLKIT.replace(__version__, "99.1.2"))
    monkeypatch.setattr(software, "VERSION", "99.1.2")
    assert not {"values-file-stale", "toolkit-entry-outdated"} & codes(twin)
    # One kept in a folder no document is read from is not what is printed (round 4).
    written = (twin / "manuscript" / "mgvalues.sty").read_text(encoding="utf-8")
    old = twin / "manuscript" / "_old" / "mgvalues.sty"
    old.parent.mkdir()
    old.write_text(written.replace(f"version {__version__}", "version 0.1.0"), encoding="utf-8")
    assert "version 0.1.0" in old.read_text(encoding="utf-8")
    assert "toolkit-entry-outdated" not in codes(twin)
    bib.write_text(held + "\n" + software.bibtex().replace(__version__, "99.1.2"),
                   encoding="utf-8")  # fmt: skip
    (found,) = findings(twin, "toolkit-entry-outdated")
    assert f"of the values file names {__version__}" in found.message
    assert "manuscript-guard values" in found.hint
    declare(twin, use("DeepL"))
    assert "values-file-stale" in codes(twin)


def test_a_binding_kept_in_a_latex_comment_is_no_value_of_the_file(twin: Path) -> None:
    """Round 3 of #893: the file held it, and a use declared then made it stale."""
    path = twin / "manuscript" / "main.tex"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("\\end{document}",
                                 "% \\mg{statement.ai_use}\n\\end{document}"),
                    encoding="utf-8")  # fmt: skip
    declare(twin, use())
    assert main(["values", str(twin)]) == 0
    declare(twin, use("DeepL"))
    assert "values-file-stale" not in codes(twin)


# ------------------------------------------------------------------------------- the build


def _printed(path: Path, part: str) -> str:
    """The text of each such element of a Word file, one a line."""
    import xml.etree.ElementTree as ET
    import zipfile

    word = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with zipfile.ZipFile(path) as archive:
        root = ET.fromstring(archive.read("word/document.xml"))
    found = root.iterfind(".//" + "/".join(word + name for name in part.split("/")))
    return "\n".join("".join(run.text or "" for run in one.iter(word + "t")) for one in found)


@needs_pandoc
def test_an_offline_build_prints_it_and_adds_the_toolkit_s_entry(project: Path, capsys) -> None:
    """Nothing is written to the author's `references.bib`."""
    declare(project, use())
    place(project)
    bib = project / "literature" / "references.bib"
    before = bib.read_bytes()
    assert main(["build", str(project), "--offline", "--skip-checks"]) == 0
    told = capsys.readouterr().out
    assert "toolkit-entry-added" in told or "the build added its own" in told
    assert bib.read_bytes() == before
    built = next((project / "build").glob("manuscript*.docx"))
    text = _printed(built, "p")
    assert "Claude Opus 5 (Anthropic) was used for drafting the text" in text
    assert BINDING not in text and "@manuscript-guard" not in text
    assert "Chrétien" in text and "manuscript-guard" in text.rsplit("Chrétien", 1)[1]


@needs_pandoc
def test_the_latex_written_from_markdown_has_the_toolkit_s_entry(project: Path) -> None:
    """Round 1 of #893: only the Word build added it, and citeproc printed "manuscript-guard?"."""
    from manuscript_guard.build import latex_out

    declare(project, use())
    place(project)
    loaded, _ = load_project(project)
    arguments = latex_out._citing(loaded, latex_out.Citations("citeproc"))
    added = [one for one in arguments if one.endswith("manuscript-guard.bib")]
    assert len(added) == 1
    text = "As written [@manuscript-guard]."
    written = latex_out._pandoc(loaded, text, arguments)
    assert "manuscript-guard?" not in written and "Chrétien" in written
    bib = project / "literature" / "references.bib"
    bib.write_text(bib.read_text(encoding="utf-8") + "\n" + software.bibtex(), encoding="utf-8")
    assert not [one for one in latex_out._citing(loaded, latex_out.Citations("citeproc"))
                if one.endswith("manuscript-guard.bib")]  # fmt: skip


def test_the_bib_cut_for_a_journal_s_bibtex_holds_the_toolkit_s_entry(project: Path) -> None:
    """Rounds 1 and 2 of #893: natbib and biblatex read the folder's `.bib`, and a paper that
    cites nothing else has no `references.bib`."""
    from manuscript_guard.build import latex_out
    from manuscript_guard.build.document import BuildError

    loaded, _ = load_project(project)
    both = latex_out._entries(loaded, {"fictionalHepaticCohort2021", "manuscript-guard"})
    assert both.count("@software{manuscript-guard") == 1 and "@article{fictionalHep" in both
    assert "@software" not in latex_out._entries(loaded, {"fictionalHepaticCohort2021"})
    (project / "literature" / "references.bib").unlink()
    assert latex_out._entries(loaded, {"manuscript-guard"}) == software.bibtex()
    with pytest.raises(BuildError, match="sync-bib"):
        latex_out._entries(loaded, {"fictionalHepaticCohort2021", "manuscript-guard"})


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
    declare(project, use())
    place(project)
    assert main(["build", str(project), "--offline", "--skip-checks", "--annotated"]) == 0
    built = project / "build" / "manuscript.annotated.docx"
    text = _printed(built, "body/p")
    assert "was used for drafting the text" in text and BINDING not in text
    told = _printed(built, "tc")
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
    from manuscript_guard.literature import written

    declare(project)
    place(project)
    asked: list[list[str]] = []
    monkeypatch.setattr(zotero, "export",
                        lambda keys: (asked.append(list(keys)), "@book{a,\n}\n")[1])
    monkeypatch.setattr(citations, "lookup", lambda _keys: zotero.Lookup())
    path, _count = citations.sync_bib(load_project(project)[0])
    assert "manuscript-guard" not in asked[0]
    # The entries `lookup` wrote, which sync-bib keeps, come after it: the example's (A1).
    before = written.parts(path.read_text(encoding="utf-8")).before
    assert before.rstrip("\n").endswith(software.bibtex().rstrip("\n"))
    monkeypatch.setattr(citations, "lookup",
                        lambda keys: zotero.Lookup(found=frozenset(keys)))
    citations.sync_bib(load_project(project)[0])
    assert "manuscript-guard" in asked[1]
    # Two items of one key: Zotero is asked, and refuses it, as for any other (round 1 of #893).
    monkeypatch.setattr(citations, "lookup",
                        lambda keys: zotero.Lookup(ambiguous=dict.fromkeys(keys, 2)))
    citations.sync_bib(load_project(project)[0])
    assert "manuscript-guard" in asked[2]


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
