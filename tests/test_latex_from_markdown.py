"""LaTeX out of a Markdown manuscript, `build --latex` (`build/latex_out.py`, DESIGN.md step 11).

The checks of what pandoc writes need pandoc and skip without it; the builds need latexmk and
pdfLaTeX too, which CI's `latex` job installs. The comparison over generated Markdown is in
`tests/test_properties.py`.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import yaml

from manuscript_guard.build import latex_out
from manuscript_guard.cli import main
from manuscript_guard.contracts import load_project
from manuscript_guard.text.latex.mask import read

_PANDOC = shutil.which("pandoc")
_LATEX = shutil.which("latexmk") and shutil.which("pdflatex")
needs_pandoc = pytest.mark.skipif(not _PANDOC, reason="pandoc writes the LaTeX")
needs_latex = pytest.mark.skipif(not (_PANDOC and _LATEX),
                                 reason="pandoc, latexmk and pdflatex are needed")  # fmt: skip


def _profile(project: Path, **latex: object) -> None:
    """The example's journal profile with `latex:` set."""
    path = project / "profiles" / "journals" / "demo-journal.yaml"
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    document["latex"] = latex
    path.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")


def _typed_into_results(project: Path, typed: str) -> None:
    """`typed` as a paragraph of its own before the Results heading of the example."""
    path = project / "manuscript" / "main.md"
    text = path.read_text(encoding="utf-8")
    assert text.count("\n# Results") == 1
    path.write_text(text.replace("\n# Results", f"\n{typed}\n\n# Results"), encoding="utf-8")


def test_the_comparison_names_where_the_digits_part() -> None:
    markdown = "Of 4100 reports.\n\nA second line with 77 cases.\n"
    body = "Of 4100 reports.\n\nA second line with 78 cases.\n"
    said = latex_out.compare_digits(markdown, body, read(body, body=True), citeproc=False)
    assert said == ("LaTeX prints '8' at line 3 of the body, where the Markdown has '7' at "
                    "line 3"), said
    assert latex_out.compare_digits(markdown, markdown, read(markdown, body=True),
                                    citeproc=False) is None  # fmt: skip


def test_a_manuscript_with_no_supplement_has_no_supplement_to_write(project: Path) -> None:
    """Round 1 of step 11: `document_files` refused it, and `build --latex` with it."""
    from manuscript_guard.build.assemble import assemble
    from manuscript_guard.contracts import load_namespace

    shutil.rmtree(project / "manuscript" / "supplementary")
    root = load_project(project)[0]
    namespace, results = load_namespace(root)[:2]
    assembled = assemble(root, namespace, results)[0]
    assert latex_out._markdown(root, assembled, supplementary=True) is None
    assert latex_out._markdown(root, assembled, supplementary=False)


def _compared(markdown: str, *arguments: str) -> str | None:
    """`compare_digits` on `markdown` and the body pandoc writes for it."""
    import subprocess

    done = subprocess.run([_PANDOC, "-f", "markdown", "-t", "latex", "--wrap=preserve",
                           "--no-highlight", *(arguments or ("--natbib",))], input=markdown,
                          capture_output=True, text=True, encoding="utf-8", check=True)  # fmt: skip
    body = done.stdout
    citeproc = "--citeproc" in arguments
    reading = read(latex_out._without_citeproc_keys(body) if citeproc else body, body=True)
    return latex_out.compare_digits(markdown, body, reading, citeproc=citeproc)


@needs_pandoc
@pytest.mark.parametrize("markdown", [
    "Code at https://www.example.edu/~smith/data2024 and https://x.org/a_b|c9 here.\n",
    "Data at https://doi.org/10.5281/zenodo.1[^a] here.\n\n[^a]: 2023 release.\n",
    "Text 5.\n\n[^z]: A note nothing marks, 25 excluded.\n",
    "```\ngsub(\"[^0-9]\", \"\", x)\n```\n\nA mark with no note[^q7].\n",
    # Round 4: a mark inside another note, which pandoc prints as typed; and smart dots.
    "Text[^a].\n\n[^a]: See [^b2].\n\n[^b2]: Details.\n",
    # Round 5: one inside a note whose label the text marks as well.
    "Text[^1] and[^2].\n\n[^1]: See note [^2].\n\n[^2]: Details.\n",
    "See https://github.com/o/r/compare/v1.2...v1.3 now.\n",
])  # fmt: skip
def test_what_pandoc_writes_otherwise_on_purpose_is_put_right(markdown: str) -> None:
    """An address with a sign pandoc writes as a command, and one a note's mark follows; a
    note nothing marks, which pandoc drops; a mark in a listing, which is no mark (rounds 2
    and 3 of step 11)."""
    assert _compared(markdown) is None


@needs_pandoc
def test_a_bracket_pandoc_reads_as_text_is_compared_under_citeproc(tmp_path: Path) -> None:
    """An item with no key makes the bracket text to pandoc, `[see 42 cases; @key]`, and so
    does one whose `@` is in an address (rounds 2 and 3 of step 11)."""
    bib = tmp_path / "references.bib"
    bib.write_text("@article{smith2020, author = {Smith, Ann}, title = {T}, year = {2020}}\n"
                   "@article{2020who, author = {Who}, title = {U}, year = {2020}}\n",
                   encoding="utf-8")  # fmt: skip
    for markdown in ("A [see 42 cases; @smith2020] b.\n", "A [see a@b.org 42; @smith2020] b.\n",
                     "A [see @2020who, p. 12] b.\n"):
        assert _compared(markdown, "--citeproc", f"--bibliography={bib}",
                         "--metadata=link-citations:true") is None, markdown  # fmt: skip


def test_an_empty_document_includes_no_picture(project: Path) -> None:
    """Round 2 of step 11: an empty body raised as though the tool were wrong."""
    root = load_project(project)[0]
    assert latex_out._pictures(root, "\\begin{document}\n\\end{document}\n", "\n",
                               read("", body=True), project, None) == (
        "\\begin{document}\n\\end{document}\n")  # fmt: skip


@needs_pandoc
def test_a_pdf_figure_is_in_the_folders_files(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every file but the documents' PDFs is sent: a figure rendered as a PDF only among
    them (round 2 of step 11)."""
    from manuscript_guard.build import latex_pack
    from manuscript_guard.build.assemble import assemble
    from manuscript_guard.build.latex import Compiled
    from manuscript_guard.contracts import load_namespace

    for path in (project / "figures").glob("forest.*"):
        if path.suffix in (".png", ".svg"):
            path.unlink()
    (project / "figures" / "forest.pdf").write_bytes(b"%PDF-1.5 a picture")
    monkeypatch.setattr(latex_pack, "_alone", lambda _p, folder, names, _e, headings: [
        Compiled(folder / f"{name}.pdf") for name in names])  # fmt: skip
    root = load_project(project)[0]
    namespace, results = load_namespace(root)[:2]
    packed = latex_out.build_from_markdown(root, assemble(root, namespace, results)[0])
    assert "forest.pdf" in {path.name for path in packed.files}


def test_the_citations_are_as_the_profile_says(project: Path) -> None:
    root = load_project(project)[0]
    assert latex_out.citations(root, None).kind == "citeproc"
    _profile(project, bibliography={"kind": "bibtex", "bst": "plainnat"})
    assert latex_out.citations(load_project(project)[0], None) == latex_out.Citations(
        "natbib", "plainnat")
    _profile(project, bibliography={"kind": "biblatex", "style": "authoryear"})
    assert latex_out.citations(load_project(project)[0], None).kind == "biblatex"


def test_the_template_names_no_author_where_review_is_blind(project: Path) -> None:
    named = latex_out._header(load_project(project)[0], False)
    assert "author:" in named
    path = project / "profiles" / "journals" / "demo-journal.yaml"
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    document["blinding"] = "double"
    path.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")
    assert "author:" not in latex_out._header(load_project(project)[0], False)


@pytest.mark.parametrize(
    ("declared", "lang"), [("en-GB", "en-GB"), ("en-US", "en-US"), (None, "en")]
)
def test_the_template_is_given_the_english_declared_or_english_with_no_region(
    project: Path, declared: str | None, lang: str
) -> None:
    """Declaring none, the document is English with no region (Basile, 2026-10-23)."""
    path = project / "paper.yaml"
    text = path.read_text(encoding="utf-8")
    assert text.count("english_variant: en-GB\n") == 1, "the example changed under this test"
    line = "" if declared is None else f"english_variant: {declared}\n"
    path.write_text(text.replace("english_variant: en-GB\n", line), encoding="utf-8")
    header = latex_out._header(load_project(project)[0], False)
    assert f"\nlang: {lang}\n" in header


@needs_pandoc
def test_tex_in_the_markdown_the_reader_refuses_is_not_built(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Raw TeX the Word writer drops reaches the `.tex` and takes effect: a conditional in the
    body is refused there as in a LaTeX manuscript (step 11, check 2), though the reader skips
    it to its `\\fi` and reads on, since no check reads what it holds (2026-11-13)."""
    _typed_into_results(project, "\\ifdefined\\something kept\\fi")
    assert main(["build", str(project), "--latex", "--skip-checks"]) == 1
    said = capsys.readouterr().err
    assert "the LaTeX reader refuses" in said, said


@needs_pandoc
def test_a_number_tex_in_the_markdown_hides_is_not_built(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The Markdown reader reads the 7 that `\\iffalse` keeps LaTeX from printing: the digits
    differ, and the build says where (step 11, check 3)."""
    _typed_into_results(project, "Of these \\iffalse 7\\fi none were excluded.")
    assert main(["build", str(project), "--latex", "--skip-checks"]) == 1
    said = capsys.readouterr().err
    assert "prints other digits" in said, said


@needs_latex
def test_build_latex_writes_one_folder_and_its_pdfs(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Under natbib as the profile says: the documents, the cut `.bib`, the figure under its
    name, and the PDFs the folder compiles to alone."""
    _profile(project, **{"class": "article", "bibliography": {"kind": "bibtex",
                                                               "bst": "plainnat"}})  # fmt: skip
    assert main(["build", str(project), "--latex", "--skip-checks"]) == 0, capsys.readouterr()
    folder = project / "build" / "latex" / "submission"
    held = {path.name for path in folder.iterdir()}
    assert {"manuscript.tex", "supplementary.tex", "references.bib", "forest.png"} <= held, held
    written = (folder / "manuscript.tex").read_text(encoding="utf-8")
    assert "\\citep{" in written and "\\bibliographystyle{plainnat}" in written
    assert "\\includegraphics" in written and "{forest.png}" in written and "{{" not in written
    built = {path.name.replace(".UNCHECKED", "") for path in (project / "build").glob("*.pdf")}
    assert built == {"manuscript.pdf", "supplementary.pdf"}, built


@needs_latex
def test_submit_latex_packs_a_markdown_manuscript_as_latex(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Under citeproc, the profile naming no bibliography: the source in `latex/`, the PDFs
    beside the other documents, and no Word document."""
    assert main(["submit", str(project), "--latex", "--skip-checks"]) == 0, capsys.readouterr()
    pack = project / "build" / "submission"
    assert (pack / "latex" / "manuscript.tex").is_file()
    assert (pack / "manuscript.pdf").read_bytes()[:4] == b"%PDF"
    assert not list(pack.glob("*.docx"))


@needs_latex
def test_a_box_set_apart_is_built_and_packed_as_a_latex_document_of_its_own(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """`file: separate` in a Markdown manuscript built as LaTeX (Basile, 2026-12-14): the box is
    cut from `manuscript.tex` as the Word build cuts it, written by pandoc with the journal's
    template as `<id>.tex`, its values in, compiled beside the manuscript, given as
    `build/<id>.pdf`, and packed beside the manuscript's PDF with its source in `latex/`."""
    path = project / "profiles" / "journals" / "demo-journal.yaml"
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    document["boxes"] = [{"id": "highlights", "heading": "^highlights$", "file": "separate"}]
    path.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")
    main_text = project / "manuscript" / "main.md"
    text = main_text.read_text(encoding="utf-8")
    main_text.write_text(text.replace("# Abstract\n", "# Highlights\n\n- The signal held at "
                                      "{{results.ror.point}}.\n\n# Abstract\n", 1),
                         encoding="utf-8")  # fmt: skip
    assert main(["build", str(project), "--latex", "--skip-checks"]) == 0, capsys.readouterr()
    assert "(the box highlights, a file of its own" in capsys.readouterr().out
    folder = project / "build" / "latex" / "submission"
    written = (folder / "manuscript.tex").read_text(encoding="utf-8")
    assert "Highlights" not in written and "The signal held at" not in written
    box = (folder / "highlights.tex").read_text(encoding="utf-8")
    assert "\\documentclass" in box and box.endswith("\\end{document}\n")
    assert "Highlights" in box and "The signal held at" in box and "{{" not in box, box
    built = {path.name.replace(".UNCHECKED", "") for path in (project / "build").glob("*.pdf")}
    assert built == {"manuscript.pdf", "supplementary.pdf", "highlights.pdf"}, built
    assert main(["submit", str(project), "--latex", "--skip-checks"]) == 0, capsys.readouterr()
    pack = project / "build" / "submission"
    assert (pack / "highlights.pdf").read_bytes()[:4] == b"%PDF"
    assert (pack / "latex" / "highlights.tex").is_file()


#: Two entries nothing in the example cites, for a `nocite` to print.
_UNCITED = (
    "\n@article{zeta2001,\n  author = {Zeta, Zoe}, title = {T}, year = {2001},\n}\n"
    "\n@article{alpha2002,\n  author = {Alpha, Al}, title = {U}, year = {2002},\n"
    "  crossref = {zeta2001},\n}\n"
)


@needs_pandoc
@pytest.mark.parametrize("kind", ["natbib", "biblatex", "citeproc"])
@pytest.mark.parametrize(("value", "kept"), [("@*", {"zeta2001", "alpha2002"}),
                                             ("@zeta2001", {"zeta2001"})])  # fmt: skip
def test_the_latex_carries_the_nocite_of_the_files_front_matter(
    project: Path, monkeypatch: pytest.MonkeyPatch, kind: str, value: str, kept: set[str]
) -> None:
    """The header the LaTeX is written under holds the `nocite` main.md's front matter
    declares: under natbib and biblatex pandoc writes it as `\\nocite`, and the folder's
    `.bib` keeps the entries it names; under citeproc the reference list prints them."""
    from manuscript_guard.build import latex_pack
    from manuscript_guard.build.assemble import assemble
    from manuscript_guard.build.latex import Compiled
    from manuscript_guard.contracts import load_namespace

    if kind == "natbib":
        _profile(project, bibliography={"kind": "bibtex", "bst": "plainnat"})
    elif kind == "biblatex":
        _profile(project, bibliography={"kind": "biblatex", "style": "authoryear"})
    bib = project / "literature" / "references.bib"
    bib.write_text(bib.read_text(encoding="utf-8") + _UNCITED, encoding="utf-8")
    main_md = project / "manuscript" / "main.md"
    text = main_md.read_text(encoding="utf-8")
    main_md.write_text(text.replace("---\n", f"---\nnocite: '{value}'\n", 1), encoding="utf-8")
    monkeypatch.setattr(latex_pack, "_alone", lambda _p, folder, names, _e, headings: [
        Compiled(folder / f"{name}.pdf") for name in names])  # fmt: skip
    root = load_project(project)[0]
    namespace, results = load_namespace(root)[:2]
    packed = latex_out.build_from_markdown(root, assemble(root, namespace, results)[0])
    held = {path.name: path for path in packed.files}
    written = held["manuscript.tex"].read_text(encoding="utf-8")
    supplement = held["supplementary.tex"].read_text(encoding="utf-8")
    if kind == "citeproc":
        assert {key for key, name in (("zeta2001", "Zeta"), ("alpha2002", "Alpha"))
                if f"{name}, " in written} == kept, written[-1500:]  # fmt: skip
        assert "Zeta, " not in supplement, "the supplement's files declare none"
        return
    assert f"\\nocite{{{value[1:]}}}" in written, written[-800:]
    assert "\\nocite" not in supplement, "the supplement's files declare none"
    cut = held["references.bib"].read_text(encoding="utf-8")
    assert {key for key in ("zeta2001", "alpha2002") if f"{{{key}," in cut} == kept, cut


def _latex_with_nocite(project: Path, monkeypatch: pytest.MonkeyPatch, relative: str,
                       value: str):  # fmt: skip
    """`build --latex`'s folder under natbib, compiled by nothing, with `_UNCITED` in
    `references.bib` and `nocite: <value>` opening `manuscript/<relative>`, `value` between
    single quotation marks unless it is a list or quoted already."""
    from manuscript_guard.build import latex_pack
    from manuscript_guard.build.assemble import assemble
    from manuscript_guard.build.latex import Compiled
    from manuscript_guard.contracts import load_namespace

    _profile(project, bibliography={"kind": "bibtex", "bst": "plainnat"})
    bib = project / "literature" / "references.bib"
    bib.write_text(bib.read_text(encoding="utf-8") + _UNCITED, encoding="utf-8")
    path = project / "manuscript" / relative
    text = path.read_text(encoding="utf-8")
    typed = value if value[:1] in "'\"[" else f"'{value}'"
    line = f"nocite: {typed}\n"
    text = text.replace("---\n", f"---\n{line}", 1) if text.startswith("---\n") else (
        f"---\n{line}---\n\n{text}")  # fmt: skip
    path.write_text(text, encoding="utf-8")
    monkeypatch.setattr(latex_pack, "_alone", lambda _p, folder, names, _e, headings: [
        Compiled(folder / f"{name}.pdf") for name in names])  # fmt: skip
    root = load_project(project)[0]
    namespace, results = load_namespace(root)[:2]
    return latex_out.build_from_markdown(root, assemble(root, namespace, results)[0])


@needs_pandoc
def test_the_supplement_s_latex_carries_its_own_files_nocite(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Round 1 of #852: a supplement file's own `nocite` reaches supplementary.tex, and the
    folder's `.bib` keeps the entry; the main text's document carries none."""
    packed = _latex_with_nocite(project, monkeypatch, "supplementary/S1_code_lists.md",
                                "@zeta2001")  # fmt: skip
    held = {path.name: path for path in packed.files}
    assert "\\nocite{zeta2001}" in held["supplementary.tex"].read_text(encoding="utf-8")
    assert "\\nocite" not in held["manuscript.tex"].read_text(encoding="utf-8")
    cut = held["references.bib"].read_text(encoding="utf-8")
    assert "{zeta2001," in cut and "{alpha2002," not in cut, cut
    assert packed.report.findings == ()


def _journal_template_without_nocite(project: Path) -> None:
    """A journal's own pandoc template for the example's journal, with no `nocite-ids`."""
    folder = project / "profiles" / "journals" / "latex" / "demo-journal"
    folder.mkdir(parents=True)
    (folder / "template.latex").write_text(
        "\\documentclass{article}\n\\usepackage{natbib}\n\\begin{document}\n$body$\n"
        "\\bibliographystyle{plainnat}\n\\bibliography{references}\n\\end{document}\n",
        encoding="utf-8")  # fmt: skip


@needs_pandoc
@pytest.mark.parametrize(("value", "asked", "left"), [
    ("['@fictionalHepaticCohort2021', '@zeta2001']", "(@zeta2001)", "@zeta2001"),
    ("@*", "(every entry of references.bib)", "some of them"),
])  # fmt: skip
def test_a_journal_template_that_prints_no_nocite_is_warned_of(
    project: Path, monkeypatch: pytest.MonkeyPatch, value: str, asked: str, left: str
) -> None:
    """Round 1 of #852: pandoc's default template writes `\\nocite` from `nocite-ids`, and a
    journal's own template may not. There nothing prints the works the `nocite` names that
    nothing cites, and the `.bib` keeps none of them, so the build warns, naming them."""
    from manuscript_guard.findings import WARN

    _journal_template_without_nocite(project)
    packed = _latex_with_nocite(project, monkeypatch, "main.md", value)
    held = {path.name: path for path in packed.files}
    assert "\\nocite" not in held["manuscript.tex"].read_text(encoding="utf-8")
    (finding,) = [f for f in packed.report.findings if f.code == "nocite-not-in-template"]
    assert finding.severity == WARN and finding.gate == "BUILD"
    assert finding.path.name == "template.latex"
    assert "prints no" in finding.message and "manuscript.tex" in finding.message
    assert f"{asked}, and the `.bib` leaves out {left}" in finding.message, finding.message
    assert "fictionalHepaticCohort2021" not in finding.message, finding.message


@needs_pandoc
def test_a_journal_template_is_not_warned_of_where_the_nocite_names_only_cited_works(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Round 2 of #852: a key the text cites prints from its citation, and the `.bib` keeps
    it, whatever the template does with `nocite`: nothing is left out, and nothing said."""
    _journal_template_without_nocite(project)
    packed = _latex_with_nocite(project, monkeypatch, "main.md", "@fictionalHepaticCohort2021")
    assert [f for f in packed.report.findings if f.code == "nocite-not-in-template"] == []


_S1 = "supplementary/S1_code_lists.md"


@needs_pandoc
@pytest.mark.parametrize(("relative", "value", "typed", "said"), [
    # One `.bib` for both documents: it keeps what main.md cites, and what that needs.
    (_S1, "@fictionalHepaticCohort2021", "", "(@fictionalHepaticCohort2021)"),
    (_S1, "['@fictionalHepaticCohort2021', '@zeta2001']", "",
     "(@fictionalHepaticCohort2021, @zeta2001), and the `.bib` leaves out @zeta2001"),
    ("main.md", "@zeta2001", "As was said [@alpha2002].", "(@zeta2001)"),
    # The works the text cites are those pandoc reads there, an escaped `@` none. The keys
    # `find_citations` does not read hold no digit, which `compare_digits` would refuse.
    ("main.md", "@_who", "As was said [@_who].", None),
    ("main.md", "@zeta.book", "As was said [@{zeta.book}].", None),
    ("main.md", "@zetabook", "As was said\\citep{zetabook}.", None),
    ("main.md", "@zetabook", "As \\@zetabook said.", "(@zetabook)"),
    # The works the `nocite` names too: the joined string hides `@zeta2001` in a code span,
    # and a YAML block of the body sets the field again.
    ("main.md", "['`x', '@zeta2001` @alpha2002']", "",
     "(@alpha2002), and the `.bib` leaves out @alpha2002"),
    ("main.md", "@zeta2001", "---\nnocite: '@alpha2002'\n---",
     "(@alpha2002), and the `.bib` leaves out @alpha2002"),
])  # fmt: skip
def test_the_nocite_warning_names_the_works_pandoc_reads(
    project: Path, monkeypatch: pytest.MonkeyPatch, relative: str, value: str, typed: str,
    said: str | None,
) -> None:  # fmt: skip
    """Round 3 of #852: in the `nocite` and in the text, and it says the `.bib` leaves one
    out where the `.bib` does."""
    _journal_template_without_nocite(project)
    _typed_into_results(project, typed)
    packed = _latex_with_nocite(project, monkeypatch, relative, value)
    warned = [f.message.partition("its text does not cite ")[2] for f in packed.report.findings
              if f.code == "nocite-not-in-template"]  # fmt: skip
    assert warned == ([said] if said else [])


@needs_pandoc
def test_a_journal_template_with_the_block_is_not_blamed_for_a_joined_string(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Round 3 of #852: the block prints nothing of a key the joined string hides, and the
    template that has it was told to add it."""
    _journal_template_without_nocite(project)
    path = project / "profiles" / "journals" / "latex" / "demo-journal" / "template.latex"
    block = "$if(nocite-ids)$\\nocite{$for(nocite-ids)$$it$$sep$, $endfor$}$endif$"
    path.write_text(path.read_text(encoding="utf-8").replace("$body$", f"$body$\n{block}"),
                    encoding="utf-8")  # fmt: skip
    packed = _latex_with_nocite(project, monkeypatch, "main.md", "['`x', '@zeta2001`']")
    assert packed.report.findings == ()


@needs_pandoc
def test_pandoc_s_default_template_is_not_blamed_for_a_joined_string_that_hides_a_key(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Round 2 of #852: under natbib the strings are joined, and the code span `` `x ``
    opens hides `@zeta2001`, so pandoc's own template writes no `\\nocite`. That is the
    Known-gaps point on joining, not a journal's template: no warning names one."""
    packed = _latex_with_nocite(project, monkeypatch, "main.md", "['`x', '@zeta2001`']")
    held = {path.name: path for path in packed.files}
    assert "\\nocite" not in held["manuscript.tex"].read_text(encoding="utf-8")
    assert [f for f in packed.report.findings if f.code == "nocite-not-in-template"] == []
