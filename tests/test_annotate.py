"""The annotated copy: what a human checks by eye.

`check` gives a verdict; this is the artefact that lets somebody see why each number is
trusted. The tiers are the whole point, so most of these tests are about a number being
coloured *correctly* rather than coloured at all.
"""

from __future__ import annotations

import shutil
import zipfile
from pathlib import Path

import pytest

from manuscript_guard.annotate import (
    DEFECT,
    EXEMPT,
    TIERS,
    TRACED,
    annotate,
    appendix,
    finish,
    legend,
)
from manuscript_guard.classify import Classifier
from manuscript_guard.contracts import load_namespace, load_project

PANDOC = shutil.which("pandoc") is not None
needs_pandoc = pytest.mark.skipif(not PANDOC, reason="pandoc is not installed")


def marked(project: Path):
    projekt, _ = load_project(project)
    namespace, results, _lit, _r = load_namespace(projekt)
    classifier = Classifier.load(projekt.extra_conventions, projekt.extra_terms)
    text = (project / "manuscript" / "main.md").read_text(encoding="utf-8")
    return annotate(text, namespace, classifier, counter=[0])


def test_a_bound_number_is_traced_and_names_its_key(project: Path) -> None:
    _text, marks = marked(project)
    ror = next(m for m in marks if m.label == "results.ror.point")
    assert ror.tier == TRACED
    assert "01_disproportionality" in ror.detail
    assert ror.tooltip.startswith("results.ror.point")


def test_a_convention_is_exempt_not_traced(project: Path) -> None:
    """The one place a binary verified/not would lie.

    A convention is a number the gate agreed not to look at. Colouring it like a value
    traced to an artefact would make the annotated copy actively misleading, in the document
    whose entire purpose is to be trusted at a glance.
    """
    _text, marks = marked(project)
    conventions = [m for m in marks if m.label.startswith("convention:")]
    assert conventions, "the example must exercise at least one convention"
    assert all(m.tier == EXEMPT for m in conventions)
    assert all(m.tier != TRACED for m in conventions)


def test_an_attested_value_is_its_own_tier(project: Path) -> None:
    """A person's written word is traceable to a name, not to a document."""
    _text, marks = marked(project)
    attested = [m for m in marks if m.tier == "attested"]
    assert attested, "the example carries an author attestation"
    assert "attested by" in attested[0].detail


def test_an_unbound_number_is_marked_a_defect(project: Path) -> None:
    path = project / "manuscript" / "main.md"
    path.write_text(path.read_text(encoding="utf-8") + "\n\nA loose 4321 here.\n", encoding="utf-8")
    _text, marks = marked(project)
    assert any(m.tier == DEFECT and m.shown == "4321" for m in marks)


def test_every_mark_gets_its_own_anchor(project: Path) -> None:
    """Two numbers that read the same must not share a provenance, and in a paper full of
    1s and 2s that happens immediately."""
    _text, marks = marked(project)
    anchors = [m.anchor for m in marks]
    assert len(anchors) == len(set(anchors))


def test_the_appendix_lists_every_mark(project: Path) -> None:
    _text, marks = marked(project)
    table = appendix(marks)
    for mark in marks:
        assert mark.anchor in table


def test_the_legend_says_yellow_is_not_a_verification() -> None:
    assert "not a verification" in legend()
    assert set(TIERS) == {TRACED, "attested", EXEMPT, DEFECT}


@needs_pandoc
def test_the_annotated_build_carries_styles_and_tooltips(project: Path) -> None:
    """Pandoc drops a link title on the way to .docx - verified, not assumed - so the hover
    text is injected afterwards, keyed on the anchor."""
    from manuscript_guard.cli import main

    assert main(["build", str(project), "--offline", "--annotated"]) == 0
    output = project / "build" / "manuscript.annotated.docx"
    assert output.exists()

    archive = zipfile.ZipFile(output)
    document = archive.read("word/document.xml").decode("utf-8")
    styles = archive.read("word/styles.xml").decode("utf-8")
    for style, _colour, _meaning in TIERS.values():
        assert f'w:styleId="{style}"' in styles, style
    assert document.count("w:tooltip") > 10
    assert "results." in document or "w:tooltip" in document


@needs_pandoc
def test_the_annotated_copy_is_not_stamped_as_the_manuscript(project: Path) -> None:
    """The stamp is what `check` reads to decide whether the document a co-author opens is
    current. There must be exactly one such document, and this is not it."""
    from manuscript_guard.build.document import SOURCE_STAMP
    from manuscript_guard.cli import main

    assert main(["build", str(project), "--offline", "--annotated"]) == 0
    annotated = project / "build" / "manuscript.annotated.docx"
    assert not annotated.with_name(annotated.name + SOURCE_STAMP).exists()


def test_finishing_a_document_with_no_marks_is_harmless(tmp_path: Path) -> None:
    assert finish(tmp_path / "nothing.docx", []) == 0


def test_two_variables_that_display_the_same_get_different_hovers(project: Path) -> None:
    """The collision question, and the reason marks are built from offsets.

    Nothing here matches on text. A binding's span comes from the placeholder parser and a
    literal's from the tokenizer, so two keys that happen to render the same string are
    still two marks with two anchors and two tooltips. Matching on the visible value would
    have attached one provenance to both, and in a paper full of 1s and 2s that is not an
    edge case - it is the common case.
    """
    path = project / "manuscript" / "main.md"
    path.write_text(
        path.read_text(encoding="utf-8")
        + "\n\nCases: {{results.case.n_cases}} and serious: {{results.case.n_serious}}, "
        "with {{results.case.n_cases}} again.\n",
        encoding="utf-8",
    )
    _text, marks = marked(project)

    quoted = [m for m in marks if m.label.startswith("results.case.n_")]
    assert len(quoted) >= 3
    assert len({m.anchor for m in quoted}) == len(quoted), "each occurrence needs its own anchor"

    # The same key quoted twice keeps its identity; two different keys never share one.
    by_label = {}
    for mark in quoted:
        by_label.setdefault(mark.label, set()).add(mark.tooltip)
    assert all(len(tips) == 1 for tips in by_label.values()), "one key, one provenance"
    assert len(by_label) >= 2, "the test must exercise two different keys"


def test_a_literal_equal_to_an_emitted_value_is_still_a_defect(project: Path) -> None:
    """The other half of the collision question.

    A typed number that happens to equal a published value is not thereby traced. The
    annotated copy colours it red, because in source a results-derived number may not be a
    literal at all - which is exactly why the gate does not compare values.
    """
    from manuscript_guard.contracts import load_namespace, load_project

    projekt, _ = load_project(project)
    namespace, _results, _lit, _r = load_namespace(projekt)
    display = namespace["results.case.n_cases"].display

    path = project / "manuscript" / "main.md"
    path.write_text(
        path.read_text(encoding="utf-8") + f"\n\nA typed {display} here.\n", encoding="utf-8"
    )
    _text, marks = marked(project)
    typed = [m for m in marks if m.shown == display and m.tier == DEFECT]
    assert typed, "a literal equal to an emitted value must not borrow its provenance"


@needs_pandoc
def test_the_highlight_reaches_the_page(project: Path) -> None:
    """It did not, and nothing failed.

    The colour was a custom character style wrapping a link. OOXML allows one `w:rStyle`
    per run, pandoc's Link writer puts `Hyperlink` there, and the custom style was silently
    discarded - styles defined, document valid, every number unmarked. Asserted on the
    bytes now, because looking at the XML for the style definition is what missed it.
    """
    from manuscript_guard.cli import main

    assert main(["build", str(project), "--offline", "--annotated"]) == 0
    document = zipfile.ZipFile(project / "build" / "manuscript.annotated.docx").read(
        "word/document.xml"
    ).decode("utf-8")
    assert document.count("<w:highlight") > 10
    for colour in ("green", "yellow"):
        assert f'<w:highlight w:val="{colour}"/>' in document
    # rStyle must come first inside rPr, or Word drops what follows it.
    assert "<w:highlight" not in document.split("<w:rStyle")[0].split("<w:rPr>")[-1]


@needs_pandoc
def test_the_annotated_copy_contains_the_tables_and_the_figure(project: Path) -> None:
    """The first version annotated the source and substituted only value bindings, so
    `{{table.baseline}}` printed literally: an audit document missing the artefacts a stale
    number is likeliest to survive in."""
    from manuscript_guard.cli import main

    assert main(["build", str(project), "--offline", "--annotated"]) == 0
    archive = zipfile.ZipFile(project / "build" / "manuscript.annotated.docx")
    document = archive.read("word/document.xml").decode("utf-8")
    assert "{{table." not in document and "{{figure." not in document
    assert document.count("<w:tbl>") >= 4
    assert any(name.startswith("word/media/") for name in archive.namelist())


@needs_pandoc
def test_the_annotated_copy_prints_no_manuscript_file_s_own_front_matter(
    project: Path, capsys
) -> None:
    """A subtitle in main.md's YAML block prints neither in the manuscript, whose build strips
    the block, nor in the annotated copy, which strips it too since it was found to print the
    block's title over paper.yaml's (Known gaps, closed). Its number is still listed, by the
    copy's appendix and the view, as in the file's own header."""
    import json
    import re

    from manuscript_guard.annotate import IN_FRONT_MATTER
    from manuscript_guard.cli import main

    path = project / "manuscript" / "main.md"
    text = path.read_text(encoding="utf-8")
    assert text.startswith("---\ntitle:")
    path.write_text(text.replace("\n---\n", "\nsubtitle: A look at 412 reports\n---\n", 1),
                    encoding="utf-8")  # fmt: skip

    def printed(name: str) -> str:
        xml = zipfile.ZipFile(project / "build" / name).read("word/document.xml").decode("utf-8")
        return "".join(re.findall(r"<w:t(?: [^>]*)?>([^<]*)</w:t>", xml))

    # The build is UNCHECKED for one reason: G2 reads the subtitle's 412, bound to nothing.
    capsys.readouterr()
    main(["check", str(project), "--json"])
    found = json.loads(capsys.readouterr().out)["findings"]
    assert [(f["code"], f["message"].split("'")[1]) for f in found
            if f["severity"] == "fail"] == [("unclassified-number", "412")]  # fmt: skip
    assert main(["build", str(project), "--offline", "--skip-checks"]) == 0
    assert main(["build", str(project), "--offline", "--annotated", "--skip-checks"]) == 0
    assert "A look at 412 reports" not in printed("manuscript.UNCHECKED.docx")
    assert "A look at 412 reports" not in printed("manuscript.annotated.docx")
    _text, marks = marked(project)
    assert [mark.unmarked for mark in marks if mark.shown == "412"] == [IN_FRONT_MATTER]
    # Listed all the same by the copy and the view, from the files as they assemble, and in
    # the copy's appendix with why (round 1 of #1165).
    from manuscript_guard.annotate import annotate_assembled
    from manuscript_guard.build.assemble import assemble
    from manuscript_guard.build.document import pandoc

    loaded = load_project(project)[0]
    namespace, results, _lit, _r = load_namespace(loaded)
    assembled, _ = assemble(loaded, namespace, results)
    _texts, marks = annotate_assembled(loaded, assembled, namespace, results, pandoc())
    assert [mark.unmarked for mark in marks if mark.shown == "412"] == [IN_FRONT_MATTER]
    assert IN_FRONT_MATTER in printed("manuscript.annotated.docx").replace("\u2019", "'")


@needs_pandoc
@pytest.mark.parametrize("subtitle", ["Fit by a model", "Fit by {{results.model.name}}"])
def test_a_header_a_value_makes_unreadable_leaves_every_mark_checked(
    project: Path, subtitle: str
) -> None:
    """A mark that changes how pandoc reads its paragraph is taken out whatever the file's
    header holds. The check read the file with its header, and a bound value that YAML cannot
    read made pandoc refuse it, so the marks were kept unchecked once the header was cut
    from the copy (round 1 of #1167)."""
    from manuscript_guard.annotate import READ_OTHERWISE, annotate_assembled
    from manuscript_guard.build.assemble import assemble
    from manuscript_guard.build.document import pandoc
    from manuscript_guard.emit import Emitter

    script = project / "analysis" / "02_model.py"
    script.write_text("# names the model\n", encoding="utf-8")
    emitter = Emitter(script, root=project)
    emitter.value("model.name", "Cox: proportional hazards", label=True)
    emitter.write()
    path = project / "manuscript" / "main.md"
    text = path.read_text(encoding="utf-8").replace("\n---\n", f"\nsubtitle: {subtitle}\n---\n", 1)
    # The width in the tag is read as a number, its mark changes the paragraph, and every
    # mark there is taken out (test_corruption's test_a_mark_pandoc_reads_otherwise_is_taken_out).
    path.write_text(text + '\nA figure <img src="f.png" width="300"> of 12 patients.\n',
                    encoding="utf-8")  # fmt: skip
    loaded = load_project(project)[0]
    namespace, results, _lit, _r = load_namespace(loaded)
    assembled, _ = assemble(loaded, namespace, results)
    _texts, marks = annotate_assembled(loaded, assembled, namespace, results, pandoc())
    assert [mark.unmarked for mark in marks if mark.shown == "12"] == [READ_OTHERWISE]


def test_the_figure_sheet_lists_the_exemptions_the_figure_declares(project: Path) -> None:
    """It read `presentational`; the sidecar sections are `allow` and `allow_source`.

    So the sheet told every reader "no values are declared presentational, so every number
    drawn on this figure has to match a results value" — including for the shipped example,
    which declares five axis ticks. The one page whose whole job is to show what was exempted
    was guaranteed to claim nothing was, and it was wrong precisely when it mattered. Read
    from disk rather than from a fixture, because reading the wrong key is the bug.
    """
    from manuscript_guard.annotate import figure_sheet

    projekt, _ = load_project(project)
    _namespace, results, _lit, _r = load_namespace(projekt)
    sidecar = project / "figures" / "forest.guard.yaml"
    assert "allow:" in sidecar.read_text(encoding="utf-8"), "the fixture no longer declares any"

    sheet = figure_sheet(projekt, results)
    assert "x-axis tick, and the line of no effect" in sheet, sheet
    assert "No exemptions are declared" not in sheet
    # Round 1 of #288: a statistic the script estimates, allowed with its reason, is listed.
    extra = "\nallow_estimates:\n  - value: barplot\n    why: the bars show the raw means\n"
    sidecar.write_text(sidecar.read_text(encoding="utf-8") + extra, encoding="utf-8")
    sheet = figure_sheet(projekt, results)
    assert "| barplot | estimated by the figure's script | the bars show the raw means |" in sheet
    # And bars drawn with no points, allowed with their reason under `allow_bars`.
    extra = '\nallow_bars: "each bar is a proportion with its interval"\n'
    sidecar.write_text(sidecar.read_text(encoding="utf-8") + extra, encoding="utf-8")
    sheet = figure_sheet(projekt, results)
    assert ("| bars | drawn with no points of the data | each bar is a proportion with its "
            "interval |") in sheet, sheet


def test_the_figure_sheet_says_so_when_nothing_is_exempt(project: Path) -> None:
    """The reassuring sentence has to be earned, so it needs its own case."""
    from manuscript_guard.annotate import figure_sheet

    (project / "figures" / "forest.guard.yaml").unlink()
    projekt, _ = load_project(project)
    _namespace, results, _lit, _r = load_namespace(projekt)
    assert "No exemptions are declared" in figure_sheet(projekt, results)


def test_a_claim_published_as_a_value_is_not_painted_green(project: Path) -> None:
    """Green says "traced to a results value" — the strongest thing this document claims.

    A sentence the author typed into an analysis script wore it, over its own key and
    "emitted by 01_disproportionality.json". Red is the honest colour: nothing verified the
    words, and no prose gate ever saw them, because they are not in a manuscript source.
    """
    import json

    from manuscript_guard.digests import write_digest

    fragment = next((project / "results").glob("*.json"))
    document = json.loads(fragment.read_text(encoding="utf-8"))
    document["values"]["spin.conclusion"] = {
        "value": "The drug causes liver failure",
        "display": "The drug causes liver failure",
        "quoted": True,
    }
    document["values"]["study.drug"] = {
        "value": "example-drug",
        "display": "example-drug",
        "label": True,
        "quoted": True,
    }
    fragment.write_text(json.dumps(document, indent=2), encoding="utf-8")
    write_digest(fragment)

    main = project / "manuscript" / "main.md"
    main.write_text(
        main.read_text(encoding="utf-8")
        + "\n\nIn conclusion, {{results.spin.conclusion}} for {{results.study.drug}}.\n",
        encoding="utf-8",
    )

    _text, marks = marked(project)
    by_label = {mark.label: mark for mark in marks}
    assert by_label["results.spin.conclusion"].tier == DEFECT
    assert "nothing checked the words" in by_label["results.spin.conclusion"].detail
    # A name really is traced to the analysis, and stays green.
    assert by_label["results.study.drug"].tier == TRACED


def test_the_annotated_copy_gives_a_typed_citation_s_year_g2_s_hint(project: Path) -> None:
    """Known gaps, closed: "The year of a citation typed as text is read in the author-year
    forms only". The annotated copy marked the year of "(Fictional, 2021)" red with the
    generic hint, though `references.bib` holds the work, where `check` named its key; it
    gives G2's hint now, word for word (Basile, 2026-12-14). Without the project it has no
    `references.bib` to read, and the hint is the one it gave before."""
    from manuscript_guard.gates.numbers import check_numbers

    path = project / "manuscript" / "main.md"
    path.write_text(path.read_text(encoding="utf-8")
                    + "\n\nThe counts were as reported (Fictional, 2021).\n",
                    encoding="utf-8")  # fmt: skip
    projekt, _ = load_project(project)
    namespace, results, literature, _r = load_namespace(projekt)
    classifier = Classifier.load(projekt.extra_conventions, projekt.extra_terms)
    text = path.read_text(encoding="utf-8")
    _text, marks = annotate(text, namespace, classifier, counter=[0], project=projekt)
    years = [mark for mark in marks if mark.shown == "2021" and mark.tier == DEFECT]
    assert len(years) == 1, years
    assert "[@fictionalHepaticCohort2021]" in years[0].detail, years[0].detail
    report = check_numbers(projekt, namespace, results, literature)
    (said,) = [f.hint for f in report.failures if f.message == "'2021' is not bound to any source"]
    assert years[0].detail == said
    _text, marks = marked(project)
    years = [mark for mark in marks if mark.shown == "2021" and mark.tier == DEFECT]
    assert years[0].detail.startswith("bind it with {{results.<key>}}"), years[0].detail
