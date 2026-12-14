"""The LaTeX submission folder (`build/latex_pack.py`, DESIGN.md step 10).

The tests of what the folder holds run the writer with the build and the compile alone
stood in for, so that they need no LaTeX; those that compile skip without latexmk and
pdfLaTeX, and CI's `latex` job runs them.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import yaml

from manuscript_guard.build import BuildError, latex_pack
from manuscript_guard.build.latex import Compiled
from manuscript_guard.cli import main
from manuscript_guard.contracts import load_namespace, load_project
from manuscript_guard.text.latex.mask import read

TWIN = Path(__file__).parent / "data" / "latex" / "manuscript"
_LATEX = shutil.which("latexmk") and shutil.which("pdflatex")
needs_latex = pytest.mark.skipif(not _LATEX, reason="latexmk and pdflatex are needed")


@pytest.fixture
def twin(project: Path) -> Path:
    """The example project with the twin for its manuscript: its `main.tex`."""
    shutil.rmtree(project / "manuscript")
    shutil.copytree(TWIN, project / "manuscript")
    return project / "manuscript" / "main.tex"


def _typed_before(entry: Path, anchor: str, typed: str) -> None:
    text = entry.read_text(encoding="utf-8")
    assert text.count(anchor) == 1
    entry.write_text(text.replace(anchor, f"{typed}\n{anchor}"), encoding="utf-8")


def _packed(root: Path, monkeypatch: pytest.MonkeyPatch, read: tuple[Path, ...] = (),
            cited: tuple[str, ...] = ()) -> latex_pack.LatexPack:  # fmt: skip
    """What the writer makes, with the build and the compile alone stood in for: `read` the
    files the build's LaTeX read, `cited` the keys its `.aux` holds."""
    monkeypatch.setattr(latex_pack, "build_latex",
                        lambda *_a, **_k: [Compiled(Path("x.pdf"), (), read, cited)])  # fmt: skip

    def alone(_project, folder, names, _engine, **_options):
        for name in names:
            (folder / f"{name}.pdf").write_bytes(b"%PDF")
        return [Compiled(folder / f"{name}.pdf") for name in names]

    monkeypatch.setattr(latex_pack, "_alone", alone)
    project = load_project(root)[0]
    (project.path("build") / "latex").mkdir(parents=True, exist_ok=True)
    namespace, results = load_namespace(project)[:2]
    return latex_pack.pack_latex(project, namespace, results)


def _written(root: Path, monkeypatch: pytest.MonkeyPatch, read: tuple[Path, ...] = ()) -> Path:
    """The folder the writer makes."""
    return _packed(root, monkeypatch, read).folder


def test_the_reader_records_comments_what_tex_never_prints_and_pictures() -> None:
    text = ("\\documentclass{article}\n\\begin{document}\nA 95\\% x% old: 12 cases\n"
            "\\iffalse draft 13 \\fi y\n\\begin{comment}\nold 14\n\\end{comment}\n"
            "\\includegraphics[width=2cm]{img/a} and \\verb|%x| z\n\\end{document}\n")  # fmt: skip
    reading = read(text)
    assert [text[start:end] for start, end in reading.comments] == ["% old: 12 cases"]
    assert [text[start:end] for start, end in reading.unprinted] == [" draft 13 ", "\nold 14"]
    assert [(text[start:end], text[opened:end]) for start, end, opened in reading.graphics] == [
        ("\\includegraphics[width=2cm]{img/a}", "{img/a}")]


def test_the_folder_holds_each_document_whole_with_its_values_and_no_comments(
    project: Path, twin: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each input written in, an `\\include`d one between `\\clearpage`s; each binding as the
    values file prints it, a table as its `tabular` and a figure with its options; `mgvalues`
    as `graphicx`; a comment's text out and its `%` kept; an `\\iffalse` block's content and a
    `comment` environment's lines out; an escaped `%` and one in `\\verb` kept."""
    (twin.parent / "part.tex").write_text("Part words.% a draft said DRAFTD\n",
                                          encoding="utf-8")  # fmt: skip
    (twin.parent / "chap.tex").write_text("Chapter words.\n", encoding="utf-8")
    text = twin.read_text(encoding="utf-8").replace("\\usepackage{mgvalues}",
                                                    "\\usepackage{amsmath,mgvalues}")  # fmt: skip
    twin.write_text(text, encoding="utf-8")
    _typed_before(twin, "\\section{Discussion}",
                  "\\input{part}\n\\include{chap}\n"
                  "Kept 95\\% and \\verb|50%|.% an old draft said DRAFTA\n"
                  "\\iffalse DRAFTB\\fi\n"
                  "\\begin{comment} DRAFTE\nDRAFTC\n\\end{comment}\n"
                  "\\mg[width=3cm]{figure.forest}\n")  # fmt: skip
    folder = _written(project, monkeypatch)
    written = (folder / "manuscript.tex").read_text(encoding="utf-8")
    assert "\\mg" not in written and "mgvalues" not in written, written
    assert "\\usepackage{amsmath,graphicx}" in written
    assert "Part words.%\n" in written and "\\clearpage\nChapter words.\n\n\\clearpage" in written
    assert "Kept 95\\% and \\verb|50%|.%\n" in written
    assert "\\iffalse\\fi" in written and "\\begin{comment}\n\\end{comment}" in written
    for draft in ("DRAFTA", "DRAFTB", "DRAFTC", "DRAFTD", "DRAFTE"):
        assert draft not in written, draft
    assert "\\includegraphics[width=3cm]{forest.png}" in written
    assert (folder / "forest.png").is_file()
    namespace = load_namespace(load_project(project)[0])[0]
    assert namespace["results.param.alpha"].display in written


def test_the_bibliography_holds_the_cited_entries_and_those_they_need(
    project: Path, twin: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bib = project / "literature" / "references.bib"
    bib.write_text(bib.read_text(encoding="utf-8")
                   + "\n@string{jr = {Journal}}\n@comment{a note}\n"
                   + "@article{uncitedOne2020, title = {Not cited}}\n"
                   + "@book{neededBook2018, title = {Named by a crossref}}\n",
                   encoding="utf-8")  # fmt: skip
    bib.write_text(bib.read_text(encoding="utf-8")
                   + "@misc{relatedOne2017, title = {Named by related}}\n"
                   + "@misc{inAuxOnly2016, title = {Cited through a macro}}\n",
                   encoding="utf-8")  # fmt: skip
    text = bib.read_text(encoding="utf-8").replace(
        "@article{fictionalClassSignal2019,", "@article{fictionalClassSignal2019,\n  crossref = "
        "{NEEDEDBOOK2018},\n  related = {relatedOne2017},")  # fmt: skip
    bib.write_text(text, encoding="utf-8")
    folder = _packed(project, monkeypatch, cited=("inAuxOnly2016",)).folder
    kept = (folder / "references.bib").read_text(encoding="utf-8")
    for key in ("fictionalHepaticCohort2021", "fictionalClassSignal2019", "neededBook2018",
                "relatedOne2017", "inAuxOnly2016"):  # fmt: skip
        assert f"{{{key}," in kept, key
    assert "@string{jr" in kept
    assert "uncitedOne2020" not in kept and "a note" not in kept


def test_every_entry_is_kept_where_the_document_cites_them_all(
    project: Path, twin: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bib = project / "literature" / "references.bib"
    bib.write_text(bib.read_text(encoding="utf-8") + "\n@article{uncitedOne2020, title = {x}}\n",
                   encoding="utf-8")  # fmt: skip
    _typed_before(twin, "\\bibliographystyle{plain}", "\\nocite{*}")
    assert "uncitedOne2020" in (_written(project, monkeypatch) / "references.bib").read_text(
        encoding="utf-8")


def test_a_picture_of_the_manuscript_is_in_the_folder_under_its_name(
    project: Path, twin: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Named from a folder, by its name without an extension, as graphicx finds it; and one of
    the same name in another folder under its path's name."""
    (twin.parent / "img").mkdir()
    (twin.parent / "other").mkdir()
    picture = shutil.copyfile(project / "figures" / "forest.png", twin.parent / "img" / "a.png")
    other = shutil.copyfile(picture, twin.parent / "other" / "a.png")
    _typed_before(twin, "\\section{Discussion}",
                  "\\includegraphics{img/a}\n\\includegraphics{other/a.png}\n")  # fmt: skip
    folder = _written(project, monkeypatch, read=(Path(picture), Path(other)))
    written = (folder / "manuscript.tex").read_text(encoding="utf-8")
    assert "\\includegraphics{a.png}\n\\includegraphics{other-a.png}\n" in written
    assert (folder / "a.png").is_file() and (folder / "other-a.png").is_file()


def test_a_pdf_picture_is_sent_and_only_the_documents_pdfs_are_left_out(
    project: Path, twin: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Round 1 of step 10: every `.pdf` was left out, a PDF picture among them."""
    (project / "figures" / "forest.pdf").write_bytes(b"%PDF-1.5 a picture")
    pack = _packed(project, monkeypatch)
    assert "forest.pdf" in {path.name for path in pack.files}
    assert not {"manuscript.pdf", "supplementary.pdf"} & {path.name for path in pack.files}


def test_a_file_named_by_its_name_keeps_it_or_is_refused(
    project: Path, twin: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A picture found through `\\graphicspath` is found under its name; where another file
    the build read has it, the folder would print the other (round 1 of step 10)."""
    (twin.parent / "img").mkdir()
    (twin.parent / "other").mkdir()
    picture = shutil.copyfile(project / "figures" / "forest.png", twin.parent / "img" / "a.png")
    other = shutil.copyfile(picture, twin.parent / "other" / "a.png")
    _typed_before(twin, "\\begin{document}", "\\graphicspath{{img/}}")
    _typed_before(twin, "\\section{Discussion}",
                  "\\includegraphics{other/a}\n\\includegraphics{a}\n")  # fmt: skip
    with pytest.raises(BuildError, match="two files the manuscript reads are named a.png"):
        _written(project, monkeypatch, read=(Path(other), Path(picture)))


def test_an_input_file_ends_its_last_line_and_stops_at_endinput(
    project: Path, twin: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """TeX ends a file's last line, so a comment on it does not take the line after the
    `\\input` with it; and `\\endinput` ends the file, not the document (round 1 of
    step 10)."""
    (twin.parent / "part.tex").write_text("Words.% a note", encoding="utf-8")
    (twin.parent / "short.tex").write_text("Shown.\\endinput kept\nHidden DRAFTF.\n",
                                           encoding="utf-8")  # fmt: skip
    _typed_before(twin, "\\section{Discussion}", "\\input{part} Kept.\n\\input{short}\n")
    written = (_written(project, monkeypatch) / "manuscript.tex").read_text(encoding="utf-8")
    assert "Words.%\n Kept." in written and "Shown. kept\n" in written
    assert "DRAFTF" not in written and "\\endinput" not in written


def test_a_file_the_import_package_names_is_written_in_where_it_stands(
    project: Path, twin: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The file an `\\import` or a `\\subimport` names is the one the tree found, in its
    folder, and not one of the same name in the entry file's; a picture an imported file
    names is found in the folder it was imported from, as LaTeX finds it (2026-10-23)."""
    (twin.parent / "sections" / "parts").mkdir(parents=True)
    (twin.parent / "sections" / "intro.tex").write_text(
        "Imported words.\n\\subimport{parts/}{deep}\n\\includegraphics{pic}\n",
        encoding="utf-8")  # fmt: skip
    (twin.parent / "sections" / "parts" / "deep.tex").write_text("Deep words.\n",
                                                                 encoding="utf-8")  # fmt: skip
    (twin.parent / "deep.tex").write_text("Wrong DRAFTG.\n", encoding="utf-8")
    picture = shutil.copyfile(project / "figures" / "forest.png",
                              twin.parent / "sections" / "pic.png")  # fmt: skip
    _typed_before(twin, "\\section{Discussion}", "\\import{sections/}{intro}\n")
    folder = _written(project, monkeypatch, read=(Path(picture),))
    written = (folder / "manuscript.tex").read_text(encoding="utf-8")
    # The file a `\subimport` names ends its last line, as one `\input` names does.
    assert "Imported words.\nDeep words.\n\n\\includegraphics{pic.png}" in written, written
    assert "DRAFTG" not in written and "import{" not in written
    assert (folder / "pic.png").is_file()


def test_a_placed_part_is_written_in_without_its_preamble(
    project: Path, twin: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A part a `\\subfile` or an `\\includestandalone` places is written in where the
    command stands, its document body alone: its preamble, its `\\begin{document}` and its
    `\\end{document}` are not, nor a comment in its preamble (Known gaps, 2026-10-27)."""
    (twin.parent / "sections").mkdir(exist_ok=True)
    (twin.parent / "sections" / "part.tex").write_text(
        "\\documentclass[../main.tex]{subfiles}\n% DRAFTH\n\\begin{document}\nPart words.\n"
        "\\end{document}\nDRAFTI\n", encoding="utf-8")  # fmt: skip
    (twin.parent / "pic.tex").write_text(
        "\\documentclass[tikz]{standalone}\n\\begin{document}\n\\begin{tikzpicture}"
        "\\node{Drawn};\\end{tikzpicture}\n\\end{document}\n", encoding="utf-8")  # fmt: skip
    _typed_before(twin, "\\section{Discussion}",
                  "\\subfile{sections/part}\n\\includestandalone[width=3cm]{pic}\n")
    written = (_written(project, monkeypatch) / "manuscript.tex").read_text(encoding="utf-8")
    assert "\nPart words.\n" in written and "\\node{Drawn};" in written, written
    assert written.count("\\documentclass") == 1 and written.count("\\begin{document}") == 1
    assert "DRAFTH" not in written and "DRAFTI" not in written
    assert "\\subfile" not in written and "\\includestandalone" not in written


def test_what_filecontents_writes_and_a_commented_bibliography_are_kept(
    project: Path, twin: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A `%` in a file `filecontents` writes is the file's; a comment in a bibliography's list
    of names is taken out with the list (round 1 of step 10)."""
    _typed_before(twin, "\\begin{document}", "\\begin{filecontents*}{notes.txt}\n"
                  "fifty % of it\n\\end{filecontents*}")  # fmt: skip
    text = twin.read_text(encoding="utf-8").replace(
        "\\bibliography{references}", "\\bibliography{references,% the main list\n}")
    twin.write_text(text, encoding="utf-8")
    written = (_written(project, monkeypatch) / "manuscript.tex").read_text(encoding="utf-8")
    assert "fifty % of it" in written and "\\bibliography{references}" in written


def test_the_aux_s_citations_are_read_in_order(tmp_path: Path) -> None:
    from manuscript_guard.build import latex as latex_build

    (tmp_path / "main.aux").write_text("\\citation{a,b}\n\\abx@aux@cite{0}{c}\n"
                                       "\\@input{part.aux}\n", encoding="utf-8")  # fmt: skip
    (tmp_path / "part.aux").write_text("\\citation{d}\n", encoding="utf-8")
    assert latex_build.aux_citations(tmp_path / "main.aux") == ["a", "b", "c", "d"]


def test_a_figure_the_build_wrote_is_none_of_the_authors(tmp_path: Path) -> None:
    """The build writes a rendered figure over an old one of the author's of the same name;
    the copy's is not taken for the author's (round 1 of step 10)."""
    from manuscript_guard.build import latex as latex_build

    source, root = tmp_path / "manuscript", tmp_path / "copy"
    (source / "figures").mkdir(parents=True)
    (source / "figures" / "forest.png").write_bytes(b"old")
    (source / "logo.png").write_bytes(b"logo")
    shutil.copytree(source, root / "manuscript")
    entry = root / "manuscript" / "main.tex"
    (entry.parent / "main.fls").write_text(
        f"PWD {entry.parent.as_posix()}\nINPUT ./figures/forest.png\nINPUT ./logo.png\n",
        encoding="utf-8")  # fmt: skip
    made = frozenset({(entry.parent / "figures" / "forest.png").resolve()})
    copy = latex_build._Copy(root, source, (entry.parent,), made=made)
    assert [path.name for path in latex_build._recorded(copy, entry)] == ["logo.png"]


@pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc writes the abstract")
def test_an_abstract_with_a_formula_is_left_out_of_abstract_txt(project: Path, twin: Path) -> None:
    """The printed view writes an inline formula as a word, which is no text for a portal's
    box: the abstract is left out with the reason, as a Markdown one with maths is (round 2
    of step 10)."""
    from manuscript_guard.build.submission import abstract_text

    original = twin.read_text(encoding="utf-8")
    # Inline, and displayed (round 3 of step 10).
    for formula in ("$P<0.001$", "\\[P<0.001\\]"):
        twin.write_text(original.replace("(95\\% CI \\mg{results.ror.ci_low}",
                                         f"({formula}; 95\\% CI \\mg{{results.ror.ci_low}}"),
                        encoding="utf-8")  # fmt: skip
        written, why = abstract_text(load_project(project)[0])
        assert written is None and "maths" in why, (formula, written, why)


def test_endinput_where_tex_reads_it_as_text_ends_nothing(
    project: Path, twin: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """In a definition, a `\\verb` or a listing `\\endinput` stops no file (round 2 of
    step 10)."""
    (twin.parent / "part.tex").write_text(
        "\\newcommand{\\stopped}{\\endinput}\nShown \\verb|\\endinput| here.\n"
        "\\begin{verbatim}\n\\endinput\n\\end{verbatim}\nKept after.\n",
        encoding="utf-8")  # fmt: skip
    _typed_before(twin, "\\section{Discussion}", "\\input{part}\n")
    written = (_written(project, monkeypatch) / "manuscript.tex").read_text(encoding="utf-8")
    assert "Kept after." in written and written.count("\\endinput") == 3


def test_the_other_document_and_a_tested_path_are_named_as_the_folder_holds_them(
    project: Path, twin: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """xr's `\\externaldocument{../main}` in the supplement is the folder's `manuscript`, and
    a path `\\IfFileExists` tests is the file's name there (round 2 of step 10)."""
    (twin.parent / "img").mkdir()
    logo = shutil.copyfile(project / "figures" / "forest.png", twin.parent / "img" / "logo.png")
    _typed_before(twin, "\\section{Discussion}",
                  "\\IfFileExists{img/logo.png}{\\includegraphics{img/logo}}{}\n")  # fmt: skip
    supplement = twin.parent / "supplementary" / "main.tex"
    _typed_before(supplement, "\\begin{document}", "\\usepackage{xr}\n\\externaldocument{../main}")
    folder = _written(project, monkeypatch, read=(Path(logo),))
    assert ("\\IfFileExists{logo.png}{\\includegraphics{logo.png}}{}" in
            (folder / "manuscript.tex").read_text(encoding="utf-8"))  # fmt: skip
    assert "\\externaldocument{manuscript}" in (folder / "supplementary.tex").read_text(
        encoding="utf-8")


def test_a_tested_path_is_the_files_own_name_in_the_folder(
    project: Path, twin: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An author's package keeps its name, a rendered figure has its own, and a test shown in
    `\\verb` is text; a `\\texttt` is no `\\verb`, and an `\\endinput` in it ends the file
    (round 3 of step 10)."""
    package = twin.parent / "mine.sty"
    package.write_text("\\newcommand{\\mine}{}\n", encoding="utf-8")
    (twin.parent / "part.tex").write_text("A\\texttt{\\endinput}\nDRAFTH\n", encoding="utf-8")
    (twin.parent / "sections").mkdir()
    (twin.parent / "sections" / "extra.tex").write_text("Extra words.\n", encoding="utf-8")
    _typed_before(twin, "\\begin{document}",
                  "\\begin{filecontents*}{written.tex}\n"
                  "\\IfFileExists{figures/forest.png}{}{}\n\\end{filecontents*}")  # fmt: skip
    _typed_before(twin, "\\section{Discussion}",
                  "\\IfFileExists{sections/extra.tex}{\\input{sections/extra}}{}\n"
                  "\\IfFileExists{mine.sty}{\\usepackage{mine}}{}\n"
                  "\\IfFileExists{figures/forest.png}{\\includegraphics{figures/forest}}{}\n"
                  "\\verb|\\IfFileExists{figures/forest.png}|\n\\input{part}\n")  # fmt: skip
    folder = _written(project, monkeypatch, read=(package,))
    written = (folder / "manuscript.tex").read_text(encoding="utf-8")
    assert "\\IfFileExists{mine.sty}{\\usepackage{mine}}{}" in written
    # Round 4: in a file `filecontents` writes, rewritten; of a file written in, as typed.
    assert "\\begin{filecontents*}{written.tex}\n\\IfFileExists{forest.png}" in written
    assert "\\IfFileExists{sections/extra.tex}{Extra words.\n}" in written
    assert "\\IfFileExists{forest.png}{\\includegraphics{forest.png}}{}" in written
    assert "\\verb|\\IfFileExists{figures/forest.png}|" in written
    assert "DRAFTH" not in written and (folder / "mine.sty").is_file()


def test_a_rendered_figure_named_by_its_path_is_in_the_folder(
    project: Path, twin: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`\\includegraphics{figures/forest}`, the path the build gives the rendered figure
    beside the entry file, with no binding (round 2 of step 10)."""
    _typed_before(twin, "\\section{Discussion}", "\\includegraphics{figures/forest}\n")
    folder = _written(project, monkeypatch)
    assert "\\includegraphics{forest.png}" in (folder / "manuscript.tex").read_text(
        encoding="utf-8")
    assert (folder / "forest.png").is_file()


def test_bibtex_and_biber_look_in_the_folder_alone(
    project: Path, twin: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A `.bib` an author keeps on BIBINPUTS is not read (round 2 of step 10)."""
    from manuscript_guard.build import latex as latex_build

    seen = {}

    def run(_command, _folder, env):
        seen.update(env)
        return False, ""

    monkeypatch.setattr(latex_build, "_run", run)
    monkeypatch.setattr(latex_build, "_miktex", lambda _binary: False)
    monkeypatch.setenv("BIBINPUTS", "elsewhere")
    with pytest.raises(BuildError):
        latex_build._compile(load_project(project)[0],
                             latex_build._Copy(twin.parent, twin.parent, (), inner=""), twin,
                             ("latexmk", "pdflatex"), "pdflatex", supplementary=False)  # fmt: skip
    assert seen["BIBINPUTS"] == seen["BSTINPUTS"] == seen["TEXINPUTS"]


def test_a_reference_list_typed_in_the_source_names_no_author(project: Path) -> None:
    """A self-citation in `thebibliography` is the list's, as the Word check passes the
    bibliography over (round 2 of step 10)."""
    from manuscript_guard.build.blinding import check_blinded_latex

    profile = project / "profiles" / "journals" / "demo-journal.yaml"
    document = yaml.safe_load(profile.read_text(encoding="utf-8"))
    document["blinding"] = "double"
    profile.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")
    first = yaml.safe_load((project / "authors.yaml").read_text(encoding="utf-8"))["authors"][0]
    name = f"{first['given']} {first['family']}"
    source = project / "listed.tex"
    source.write_text("\\begin{document}\nText.\n\\begin{thebibliography}{1}\n"
                      f"\\bibitem{{x}} {name}. A title.\n\\end{{thebibliography}}\n"
                      "\\end{document}\n", encoding="utf-8")  # fmt: skip
    assert check_blinded_latex(load_project(project)[0], [source]).ok
    source.write_text(f"\\begin{{document}}\n{name} wrote it.\n\\end{{document}}\n",
                      encoding="utf-8")  # fmt: skip
    assert not check_blinded_latex(load_project(project)[0], [source]).ok


@pytest.mark.parametrize(
    "typed",
    [
        "\\fnm{Ada} \\sur{Example}",
        "A.~Example",
        "Ada~Example",
        "Example,~A.",
        "Zo\\'e Chr\\'{e}tien",
        "Z.~Chr{\\'e}tien",
        "\\email{first\\_last@uni.edu}",
        "Faculty of Arts \\& Sciences",
        "Bj\\o rn Mart\\'\\i nez",
        "Ece Y{\\i}ld{\\i}z",
    ],
)
def test_a_name_is_found_as_latex_types_it(typed: str) -> None:
    """A tie, a template's commands between the words, an accent as a command, and `\\_` or
    `\\&` (round 3 of step 12, part 2)."""
    from manuscript_guard.build.blinding import names_in, sought

    acute = "\N{LATIN SMALL LETTER E WITH ACUTE}"
    authors = {
        "authors": [
            {"given": "Ada", "family": "Example", "email": "first_last@uni.edu"},
            {"given": f"Zo{acute}", "family": f"Chr{acute}tien"},
            {"given": "Bj\N{LATIN SMALL LETTER O WITH STROKE}rn",
             "family": "Mart\N{LATIN SMALL LETTER I WITH ACUTE}nez"},
            {"given": "Ece", "family": "Y\N{LATIN SMALL LETTER DOTLESS I}ld"
             "\N{LATIN SMALL LETTER DOTLESS I}z"},
        ],
        "affiliations": [{"text": "Faculty of Arts & Sciences, Springfield"}],
    }
    assert names_in(f"See {typed} here.", sought(authors, latex=True))
    assert not names_in("\\fnm{Ada} \\sur{Exampled} and Chr\\'{e}tiens",
                        sought(authors, latex=True))  # fmt: skip


def test_a_picture_outside_the_manuscript_is_refused(
    project: Path, twin: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _typed_before(twin, "\\section{Discussion}", "\\includegraphics{../figures/forest}\n")
    with pytest.raises(BuildError, match="outside the manuscript's folder"):
        _written(project, monkeypatch)


def test_an_authors_package_is_written_as_the_documents_are(
    project: Path, twin: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (twin.parent / "mine.sty").write_text(
        "\\newcommand{\\alphalevel}{\\mg{results.param.alpha}}% was 0.01 in a draft\n",
        encoding="utf-8")  # fmt: skip
    _typed_before(twin, "\\begin{document}", "\\usepackage{mine}")
    written = (_written(project, monkeypatch) / "mine.sty").read_text(encoding="utf-8")
    assert "\\mg" not in written and "0.01" not in written and written.endswith("}%\n")


def test_a_document_the_reader_refuses_is_not_written(
    project: Path, twin: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _typed_before(twin, "\\section{Discussion}", "\\ifdefined\\x a\\fi\n")
    with pytest.raises(BuildError, match="the reader refused it"):
        _written(project, monkeypatch)


def test_submit_refuses_a_document_for_a_latex_manuscript(
    project: Path, twin: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["submit", str(project), "--skip-checks", "--document", str(twin)]) == 2
    assert "packed from its source" in capsys.readouterr().err


def test_submit_refuses_a_source_that_names_an_author_where_review_is_blind(
    project: Path, twin: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The preamble's `\\author` is in the source the journal is sent."""
    profile = project / "profiles" / "journals" / "demo-journal.yaml"
    document = yaml.safe_load(profile.read_text(encoding="utf-8"))
    document["blinding"] = "double"
    profile.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")
    authors = yaml.safe_load((project / "authors.yaml").read_text(encoding="utf-8"))
    first = authors["authors"][0]
    name = f"{first['given']} {first['family']}"
    _typed_before(twin, "\\begin{document}", f"\\author{{{name}}}")
    monkeypatch.setattr(latex_pack, "build_latex",
                        lambda *_a, **_k: [Compiled(Path("x.pdf"))] * 2)  # fmt: skip
    monkeypatch.setattr(latex_pack, "_alone", lambda _p, folder, names, _e: [
        Compiled(Path(shutil.copyfile(project / "figures" / "forest.png",
                                      folder / f"{name}.pdf"))) for name in names])  # fmt: skip
    (project / "build" / "latex").mkdir(parents=True, exist_ok=True)
    assert main(["submit", str(project), "--skip-checks"]) == 1
    said = capsys.readouterr().out
    assert name in said and "not assembled" in said, said


@needs_latex
def test_submit_packs_the_twin_as_one_folder_that_compiles_alone(
    project: Path, twin: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Its PDFs the compile alone's, at the pack's root as the Word documents are; its source in
    `latex/` with the `.bbl`, each file in the manifest; and a Word supplement an earlier build
    left is not packed."""
    (project / "build").mkdir(exist_ok=True)
    (project / "build" / "supplementary.docx").write_bytes(b"an old build's")
    assert main(["submit", str(project), "--skip-checks"]) == 0, capsys.readouterr()
    pack = project / "build" / "submission"
    held = {path.name for path in (pack / "latex").iterdir()}
    assert {"manuscript.tex", "supplementary.tex", "references.bib", "manuscript.bbl",
            "forest.png"} <= held, held  # fmt: skip
    assert (pack / "manuscript.pdf").read_bytes()[:4] == b"%PDF"
    assert (pack / "supplementary.pdf").read_bytes()[:4] == b"%PDF"
    assert not (pack / "supplementary.docx").exists()
    listed = {entry["file"] for entry in yaml.safe_load(
        (pack / "MANIFEST.yaml").read_text(encoding="utf-8"))["files"]}  # fmt: skip
    assert {"latex/manuscript.tex", "latex/references.bib", "manuscript.pdf",
            "supplementary.pdf"} <= listed, listed  # fmt: skip


@needs_latex
def test_a_folder_that_needs_a_file_it_does_not_hold_is_refused(
    project: Path, twin: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A package named by a path into a folder builds, and the folder, which holds it under
    its name, does not compile alone. A picture found through `\\graphicspath` does: graphicx
    looks where TeX finds files too, and the folder holds it there."""
    (twin.parent / "img").mkdir()
    shutil.copyfile(project / "figures" / "forest.png", twin.parent / "img" / "logo.png")
    (twin.parent / "sty").mkdir()
    (twin.parent / "sty" / "mine.sty").write_text("\\newcommand{\\mine}{}\n", encoding="utf-8")
    _typed_before(twin, "\\begin{document}", "\\graphicspath{{img/}}\n\\usepackage{sty/mine}")
    _typed_before(twin, "\\section{Discussion}", "\\includegraphics{logo}\n")
    assert main(["submit", str(project), "--skip-checks"]) == 1
    said = capsys.readouterr().err
    assert "does not compile alone" in said and "sty/mine" in said, said
    assert "logo" not in said, said


@needs_latex
@pytest.mark.parametrize(("where", "typed", "kept"), [
    ("\\begin{document}", "\\AtBeginDocument{\\nocite{*}}", True),
    ("\\section{Discussion}", "\\iffalse \\nocite{*} \\fi", False),
])  # fmt: skip
def test_the_pack_keeps_every_entry_where_tex_runs_a_nocite_of_every_entry(
    project: Path, twin: Path, capsys: pytest.CaptureFixture[str], where: str, typed: str,
    kept: bool,
) -> None:
    """Round 1 of #835: a `\\nocite{*}` in a hook is no citation the reader records, and TeX
    runs it, so the `.aux` cites every entry and the pack's `references.bib` keeps them all,
    as G7's warnings say. One in an `\\iffalse` block TeX never runs: the pack keeps only the
    cited entries, though G7 warns of each (DESIGN.md, Known gaps)."""
    bib = project / "literature" / "references.bib"
    bib.write_text(bib.read_text(encoding="utf-8") + "\n@article{uncitedOne2020,\n"
                   "  author = {One, Ann}, title = {Not cited}, journal = {J}, year = {2020},\n}\n",
                   encoding="utf-8")  # fmt: skip
    _typed_before(twin, where, typed)
    assert main(["submit", str(project), "--skip-checks"]) == 0, capsys.readouterr()
    packed = project / "build" / "submission" / "latex" / "references.bib"
    assert ("uncitedOne2020" in packed.read_text(encoding="utf-8")) == kept


# ------------------------------------------------------------------- a box set apart (F12)


def _set_apart(root: Path) -> None:
    """The example's journal profile with its highlights taken as a file of their own."""
    path = root / "profiles" / "journals" / "demo-journal.yaml"
    profile = yaml.safe_load(path.read_text(encoding="utf-8"))
    profile["boxes"] = [{"id": "highlights", "heading": "^highlights$", "file": "separate"}]
    path.write_text(yaml.safe_dump(profile, sort_keys=False), encoding="utf-8")


def test_a_box_set_apart_is_a_document_of_its_own_beside_the_manuscript(
    project: Path, twin: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`file: separate` in a LaTeX manuscript (Basile, 2026-12-14): the folder's manuscript
    holds neither the box's heading nor what is under it, and the box is `<id>.tex`, the
    manuscript's preamble written as the folder holds it and each part of the box in order,
    its values in, its comments out, a part in an input file too; its PDF is the pack's, not
    one of the folder's files."""
    _set_apart(project)
    (twin.parent / "boxes.tex").write_text(
        "\\begin{highlights}\n\\item From an input file.\n\\end{highlights}\nAfter the box.\n",
        encoding="utf-8")  # fmt: skip
    _typed_before(twin, "\\section{Introduction}",
                  "\\section*{Highlights}\n\\begin{itemize}\n\\item Its point was "
                  "\\mg{results.ror.point}.% a draft said DRAFTH\n\\end{itemize}\n")  # fmt: skip
    _typed_before(twin, "\\section{Discussion}", "\\input{boxes}")
    pack = _packed(project, monkeypatch)
    written = (pack.folder / "manuscript.tex").read_text(encoding="utf-8")
    assert "Highlights" not in written and "Its point was" not in written, written
    assert "From an input file" not in written and "After the box.\n" in written
    assert "\\section{Introduction}" in written and "\\section{Discussion}" in written
    box = (pack.folder / "highlights.tex").read_text(encoding="utf-8")
    assert box.startswith("\\documentclass{article}\n\\usepackage{graphicx}\n"), box
    namespace = load_namespace(load_project(project)[0])[0]
    point = namespace["results.ror.point"].display
    assert box.endswith(
        "\\begin{document}\n\\section*{Highlights}\n\\begin{itemize}\n\\item Its point "
        f"was {point}.%\n\\end{{itemize}}\n\n\\begin{{highlights}}\n\\item From an input file."
        "\n\\end{highlights}\n\\end{document}\n"), box  # fmt: skip
    assert pack.boxes == (pack.folder / "highlights.pdf",)
    assert "highlights.pdf" not in {path.name for path in pack.files}
    assert "highlights.tex" in {path.name for path in pack.files}


@pytest.mark.parametrize(
    ("typed", "said"),
    [
        ("\\section*{Highlights}\n\\begin{table}\\caption{A.}\\end{table}\n",
         "holds a table or a figure"),
        ("\\section*{Highlights}\nAs \\mg{table.baseline} shows.\n", "holds a table or a figure"),
        ("\\section*{Highlights}\n\\includegraphics{forest}\n", "holds a picture"),
        ("\\begin{highlights}\n\\item As shown \\cite{fictionalClassSignal2019}.\n"
         "\\end{highlights}\n", "holds a citation"),
        ("\\section*{Highlights}\nSee Table~\\ref{tab:counts}.\n", "holds a cross-reference"),
        ("\\section*{Highlights}\n\\bibliography{references}\n", "holds a reference list"),
        ("\\begin{center}\n\\section*{Highlights}\nOne.\n\\end{center}\n",
         "the end of an environment it does not open (center)"),
        # Round 1 of #1083: the manuscript would lose its line numbers, or its title.
        ("\\section*{Highlights}\nOne.\n\\linenumbers\n",
         "holds \\linenumbers, which acts on the whole manuscript"),
        ("\\section*{Highlights}\nOne.\n\\maketitle\n",
         "holds \\maketitle, which acts on the whole manuscript"),
        # Round 2 of #1083: the manuscript would lose its two columns.
        ("\\section*{Highlights}\nOne.\n\\twocolumn\n",
         "holds \\twocolumn, which acts on the whole manuscript"),
    ],
)  # fmt: skip
def test_a_latex_box_set_apart_that_holds_what_its_document_cannot_print_is_refused(
    project: Path, twin: Path, monkeypatch: pytest.MonkeyPatch, typed: str, said: str
) -> None:
    """A box that goes to a document of its own holds what that document prints as the
    manuscript does: a float, a table or figure binding, a picture, a citation, a
    cross-reference, a reference list, a command that acts on the whole manuscript
    (`\\linenumbers`, `\\maketitle`), or an environment it does not open or close stops the
    build with a sentence that names the box; the text sent to a review panel cuts it all the
    same, and not set apart the box is the manuscript's."""
    from manuscript_guard.build.latex_pack import written_documents

    _set_apart(project)
    _typed_before(twin, "\\section{Introduction}", typed)
    with pytest.raises(BuildError) as refused:
        _packed(project, monkeypatch)
    message = str(refused.value)
    assert "'highlights'" in message and said in message and "file: separate" in message
    loaded = load_project(project)[0]
    namespace, results = load_namespace(loaded)[:2]
    [(_name, sent), *_] = written_documents(loaded, namespace, results).documents
    assert "Highlights" not in sent and "highlights}" not in sent
    profile = project / "profiles" / "journals" / "demo-journal.yaml"
    document = yaml.safe_load(profile.read_text(encoding="utf-8"))
    document["boxes"][0].pop("file")
    profile.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")
    shutil.rmtree(project / "build" / "latex" / "submission")
    assert "highlights" in (_written(project, monkeypatch) / "manuscript.tex").read_text(
        encoding="utf-8").lower()  # fmt: skip


def test_a_box_in_a_file_input_ends_where_tex_stops_reading_the_file(
    project: Path, twin: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Round 1 of #1083: a box under a heading in a file input ran on past the file's
    `\\endinput`, so its document held the `\\endinput`, which stops TeX before the
    document's end, and the manuscript kept the box. It ends where TeX stops reading the
    file, and a box written after that is none, since TeX never reads it; an `\\endinput`
    in a comment or a file `filecontents` writes stops nothing. Round 2: TeX reads the line of
    the `\\endinput` to its end, and the box takes it all; the file keeps the `\\endinput`
    where it stood, and the box's document leaves it out."""
    _set_apart(project)
    (twin.parent / "hl.tex").write_text(
        "% A comment says \\endinput.\n\\begin{filecontents*}{notes.sty}\n\\endinput\n"
        "\\end{filecontents*}\n\\section*{Highlights}\nA point. \\endinput Also this.\n"
        "Never read.\n\\section*{Highlights}\nNor this.\n", encoding="utf-8")  # fmt: skip
    _typed_before(twin, "\\section{Introduction}", "\\input{hl}")
    pack = _packed(project, monkeypatch)
    written = (pack.folder / "manuscript.tex").read_text(encoding="utf-8")
    assert "A point." not in written and "Also this." not in written, written
    assert "Never read." not in written and "\\section{Introduction}" in written, written
    assert "\\endinput\n\\end{filecontents*}" in written, written
    box = (pack.folder / "highlights.tex").read_text(encoding="utf-8")
    assert box.endswith("\\begin{document}\n\\section*{Highlights}\nA point.  Also this.\n"
                        "\\end{document}\n"), box  # fmt: skip
    loaded = load_project(project)[0]
    namespace, results = load_namespace(loaded)[:2]
    from manuscript_guard.build import latex

    shutil.rmtree(loaded.path("build") / "latex")  # the pack's, which the build did not make
    copy = latex._copy(loaded, namespace, results)
    [(_box_id, entry)] = latex._set_apart(loaded, copy)
    assert "\\endinput" not in entry.read_text(encoding="utf-8")
    assert "A point.  Also this." in entry.read_text(encoding="utf-8")
    kept = (copy.manuscript / "hl.tex").read_text(encoding="utf-8")
    assert kept == ("% A comment says \\endinput.\n\\begin{filecontents*}{notes.sty}\n"
                    "\\endinput\n\\end{filecontents*}\n\n\\endinput\nNever read.\n"
                    "\\section*{Highlights}\nNor this.\n"), kept  # fmt: skip


@pytest.mark.parametrize(
    "box",
    ["\\section*{Highlights}\nA point.\n",
     "\\begin{highlights}\n\\item A point.\n\\end{highlights}\n"],
)  # fmt: skip
def test_a_package_the_preamble_writes_ends_no_box(
    project: Path, twin: Path, monkeypatch: pytest.MonkeyPatch, box: str
) -> None:
    """Round 2 of #1083: a package written in the preamble by `filecontents` ends in
    `\\endinput`, as a package does, and the box reader took it for the end of the manuscript:
    it found no box, so `check` said a required box was missing and the build left the box in
    the manuscript. That `\\endinput` ends the file written, and the box goes to its own."""
    _set_apart(project)
    _typed_before(twin, "\\begin{document}", "\\begin{filecontents*}{defs.sty}\n"
                  "\\ProvidesPackage{defs}\n\\endinput\n\\end{filecontents*}")  # fmt: skip
    _typed_before(twin, "\\section{Introduction}", box)
    pack = _packed(project, monkeypatch)
    written = (pack.folder / "manuscript.tex").read_text(encoding="utf-8")
    assert "A point." not in written and "\\ProvidesPackage{defs}\n\\endinput" in written
    assert "A point." in (pack.folder / "highlights.tex").read_text(encoding="utf-8")


#: The commands that act on the whole manuscript, each of which keeps a box from a file of its
#: own (rounds 1 and 2 of #1083).
WHOLE = ("maketitle", "tableofcontents", "listoffigures", "listoftables", "linenumbers",
         "nolinenumbers", "onecolumn", "twocolumn", "frontmatter", "mainmatter", "backmatter",
         "appendix", "printindex", "printglossary", "printglossaries")  # fmt: skip


def _highlights_holding(typed: str, files: dict[str, str] | None = None):
    """The highlights box of a manuscript that holds `typed` under its heading, as the
    build reads it: the file, the stretch of the box, and the rule."""
    from manuscript_guard.text.boxes import box_rules
    from manuscript_guard.text.latex.structure import read_tree

    text = ("\\documentclass{article}\n\\begin{document}\n\\section*{Highlights}\nOne.\n"
            f"{typed}\n\\section{{Introduction}}\nx\n\\end{{document}}\n")  # fmt: skip
    rules, _ = box_rules({"boxes": [{"id": "highlights", "heading": "^highlights$",
                                     "file": "separate"}]})  # fmt: skip
    document = read_tree({"main.tex": text, **(files or {})})
    return document, rules


@pytest.mark.parametrize("name", WHOLE)
def test_a_command_that_acts_on_the_whole_manuscript_keeps_a_box_from_a_file_of_its_own(
    name: str,
) -> None:
    from manuscript_guard.build import apart_latex

    document, rules = _highlights_holding(f"\\{name}")
    source = document.sources[0]
    [(start, end, _rule)] = apart_latex.latex_extents(source, rules)
    assert apart_latex.refused(source, start, end) == (
        f"\\{name}, which acts on the whole manuscript")
    # A longer name is another command, and a comment holds none.
    document, rules = _highlights_holding(f"\\{name}x % \\{name}")
    source = document.sources[0]
    [(start, end, _rule)] = apart_latex.latex_extents(source, rules)
    assert apart_latex.refused(source, start, end) is None


def test_an_endinput_under_a_condition_stops_nothing(
    project: Path, twin: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A known gap (DESIGN.md, Known gaps, "The boxes a journal prints beside the abstract
    (2026-10-28), what G4 does not read"): the reader works out no condition, so a file that
    guards itself with `\\ifdefined...\\endinput\\fi` is read whole, as TeX reads it the first
    time: the box after the guard goes to its own file, and the build's copy of the file keeps
    the guard and the rest. The submission folder, written from what the reader reads, refuses
    a file with a conditional in its body, as it did (round 2 of #1083)."""
    from manuscript_guard.build import latex

    _set_apart(project)
    (twin.parent / "hl.tex").write_text(
        "\\ifdefined\\hlloaded\\endinput\\fi\n\\section*{Highlights}\nTwo.\n"
        "\\section{Background}\nRead on.\n", encoding="utf-8")  # fmt: skip
    _typed_before(twin, "\\section{Introduction}", "\\input{hl}")
    loaded = load_project(project)[0]
    namespace, results = load_namespace(loaded)[:2]
    copy = latex._copy(loaded, namespace, results)
    [(_box_id, entry)] = latex._set_apart(loaded, copy)
    assert "Two." in entry.read_text(encoding="utf-8")
    kept = (copy.manuscript / "hl.tex").read_text(encoding="utf-8")
    assert kept.startswith("\\ifdefined\\hlloaded\\endinput\\fi\n") and "Read on." in kept
    assert "Two." not in kept, kept
    with pytest.raises(BuildError, match="ifdefined in the body opens a conditional"):
        _packed(project, monkeypatch)


def test_a_whole_manuscript_command_printed_as_code_still_refuses_a_box() -> None:
    """A known gap (DESIGN.md, Known gaps, "The boxes a journal prints beside the abstract
    (2026-10-28), what G4 does not read"): `\\maketitle` inside `\\verb` or `verbatim` is
    printed and not run, and still keeps the box from a file of its own."""
    from manuscript_guard.build import apart_latex

    for typed in ("\\verb|\\maketitle|", "\\begin{verbatim}\n\\maketitle\n\\end{verbatim}"):
        document, rules = _highlights_holding(typed)
        source = document.sources[0]
        [(start, end, _rule)] = apart_latex.latex_extents(source, rules)
        assert apart_latex.refused(source, start, end) == (
            "\\maketitle, which acts on the whole manuscript"), typed


def test_a_box_that_holds_another_box_set_apart_is_refused(
    project: Path, twin: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Round 1 of #1083: highlights written under the heading of the key points went into
    the key points' file, and no file of highlights was made, without a word. Each box goes to
    a file of its own, so a box that holds another stops the build with a sentence naming
    both; the text sent to a review panel cuts the outer box whole."""
    from manuscript_guard.build.latex_pack import written_documents

    path = project / "profiles" / "journals" / "demo-journal.yaml"
    profile = yaml.safe_load(path.read_text(encoding="utf-8"))
    profile["boxes"] = [{"id": "keypoints", "heading": "^key points$", "file": "separate"},
                        {"id": "highlights", "heading": "^highlights$", "file": "separate"}]
    path.write_text(yaml.safe_dump(profile, sort_keys=False), encoding="utf-8")
    _typed_before(twin, "\\section{Introduction}",
                  "\\section*{Key points}\nA key point.\n\\begin{highlights}\n"
                  "\\item A highlight.\n\\end{highlights}\n")  # fmt: skip
    with pytest.raises(BuildError, match="the box 'keypoints' holds the box 'highlights', and "
                                         "the journal takes each as a file of its own"):
        _packed(project, monkeypatch)
    loaded = load_project(project)[0]
    namespace, results = load_namespace(loaded)[:2]
    [(_name, sent), *_] = written_documents(loaded, namespace, results).documents
    assert "A key point" not in sent and "A highlight" not in sent


def test_a_box_s_reference_list_is_no_file_of_the_submission(
    project: Path, twin: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Round 1 of #1083: biber writes an empty `.bbl` for a box's document, and it reached
    the submission folder beside the box. A box cites nothing; its `.bbl` is left out."""
    _set_apart(project)
    _typed_before(twin, "\\section{Introduction}", "\\section*{Highlights}\nOne.\n")
    monkeypatch.setattr(latex_pack, "build_latex",
                        lambda *_a, **_k: [Compiled(Path("x.pdf"), (), (), ())])  # fmt: skip

    def alone(_project, folder, names, _engine, **_options):
        for name in names:
            (folder / f"{name}.pdf").write_bytes(b"%PDF")
            (folder / f"{name}.bbl").write_text("\\begin{thebibliography}{}\n", encoding="utf-8")
        return [Compiled(folder / f"{name}.pdf") for name in names]

    monkeypatch.setattr(latex_pack, "_alone", alone)
    loaded = load_project(project)[0]
    (loaded.path("build") / "latex").mkdir(parents=True, exist_ok=True)
    namespace, results = load_namespace(loaded)[:2]
    pack = latex_pack.pack_latex(loaded, namespace, results)
    names = {path.name for path in pack.files}
    assert "highlights.tex" in names and "highlights.bbl" not in names, names
    assert "manuscript.bbl" in names, names


def test_the_build_s_copy_leaves_a_box_set_apart_out_line_for_line(
    project: Path, twin: Path
) -> None:
    """The build compiles its copy with the box cut and each of its lines left blank, so an
    error LaTeX names is at the manuscript's line, and the box as a document of its own
    beside it, the manuscript's preamble and the box as written; a file of the author's by
    that document's name is refused."""
    from manuscript_guard.build import latex

    _set_apart(project)
    typed = "\\section*{Highlights}\nThe odds ratio was \\mg{results.ror.point}.\n"
    _typed_before(twin, "\\section{Introduction}", typed)
    loaded = load_project(project)[0]
    namespace, results = load_namespace(loaded)[:2]
    copy = latex._copy(loaded, namespace, results)
    [(box_id, entry)] = latex._set_apart(loaded, copy)
    source = twin.read_text(encoding="utf-8").split("\n")
    compiled = (copy.manuscript / "main.tex").read_text(encoding="utf-8").split("\n")
    assert len(compiled) == len(source)
    changed = [n for n, (was, now) in enumerate(zip(source, compiled, strict=True)) if was != now]
    assert [source[n] for n in changed] == typed.rstrip("\n").split("\n")
    assert all(compiled[n] == "" for n in changed)
    assert (box_id, entry.name) == ("highlights", "highlights-set-apart.tex")
    box = entry.read_text(encoding="utf-8")
    assert box.startswith("\\documentclass{article}\n\\usepackage{mgvalues}\n"), box
    assert box.endswith(f"\\begin{{document}}\n{typed}\\end{{document}}\n"), box
    (twin.parent / "highlights-set-apart.tex").write_text("Mine.\n", encoding="utf-8")
    copy = latex._copy(loaded, namespace, results)
    with pytest.raises(BuildError, match="highlights-set-apart.tex is a file of the manu"):
        latex._set_apart(loaded, copy)


@needs_latex
def test_build_and_submit_give_a_latex_box_set_apart_as_a_pdf_of_its_own(
    project: Path, twin: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """`build` writes the box's PDF beside the manuscript's and says so; `submit` packs it
    beside the manuscript's PDF, its source in `latex/` and in the manifest."""
    _set_apart(project)
    _typed_before(twin, "\\section{Introduction}",
                  "\\section*{Highlights}\n\\begin{itemize}\n\\item The odds ratio was "
                  "\\mg{results.ror.point}.\n\\end{itemize}\n")  # fmt: skip
    assert main(["build", str(project), "--skip-checks"]) == 0, capsys.readouterr()
    said = capsys.readouterr().out
    assert "(the box highlights, a file of its own, as the journal takes it)" in said, said
    built = [path for path in (project / "build").glob("*.pdf") if "highlights" in path.name]
    assert [path.name for path in built] == ["highlights.pdf"], built
    assert built[0].read_bytes()[:4] == b"%PDF"
    assert main(["submit", str(project), "--skip-checks"]) == 0, capsys.readouterr()
    pack = project / "build" / "submission"
    assert (pack / "highlights.pdf").read_bytes()[:4] == b"%PDF"
    assert (pack / "latex" / "highlights.tex").is_file()
    assert not (pack / "latex" / "highlights.pdf").exists()
    listed = {entry["file"] for entry in yaml.safe_load(
        (pack / "MANIFEST.yaml").read_text(encoding="utf-8"))["files"]}  # fmt: skip
    assert {"highlights.pdf", "latex/highlights.tex", "manuscript.pdf"} <= listed, listed


def test_a_box_s_document_holds_it_inside_the_environments_it_is_written_in(
    project: Path, twin: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A class may print a box only where it is written: Elsevier's `elsarticle` keeps its
    `highlights` for the end of the `frontmatter`. The box's document holds each part inside
    the environments open where it stands, those its `\\input` stands in too, each `\\begin`
    with the arguments written straight after it."""
    from manuscript_guard.build import apart_latex
    from manuscript_guard.text.latex.structure import read_document

    _set_apart(project)
    (twin.parent / "front.tex").write_text(
        "\\begin{minipage}[t]{0.5\\linewidth}\n\\begin{highlights}\n\\item Framed.\n"
        "\\end{highlights}\n\\end{minipage}\n", encoding="utf-8")  # fmt: skip
    _typed_before(twin, "\\section{Introduction}",
                  "\\begin{center}\n\\input{front}\n\\end{center}\n")  # fmt: skip
    loaded = load_project(project)[0]
    [cut] = apart_latex.cuts(loaded, read_document(loaded.path("manuscript"),
                                                   supplementary=False))  # fmt: skip
    assert cut.path == "front.tex" and cut.around == (
        ("center", "\\begin{center}"), ("minipage", "\\begin{minipage}[t]{0.5\\linewidth}"))
    box = (_written(project, monkeypatch) / "highlights.tex").read_text(encoding="utf-8")
    assert box.endswith(
        "\\begin{document}\n\\begin{center}\n\\begin{minipage}[t]{0.5\\linewidth}\n"
        "\\begin{highlights}\n\\item Framed.\n\\end{highlights}\n\\end{minipage}\n"
        "\\end{center}\n\\end{document}\n"), box  # fmt: skip


_ELSARTICLE = (
    "\\documentclass[preprint,12pt]{elsarticle}\n\\usepackage{mgvalues}\n"
    "\\journal{A Journal}\n\\begin{document}\n\\begin{frontmatter}\n\\title{A title}\n"
    "\\author{An Author}\n\\begin{highlights}\n\\item The odds ratio held at "
    "\\mg{results.ror.point}.\n\\end{highlights}\n\\begin{abstract}\nAn abstract.\n"
    "\\end{abstract}\n\\end{frontmatter}\n\\section{Introduction}\nText.\n\\end{document}\n"
)


@needs_latex
@pytest.mark.skipif(not shutil.which("kpsewhich"), reason="kpsewhich finds the class")
def test_an_elsarticle_manuscript_s_highlights_set_apart_print_in_their_own_pdf(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Elsevier's class, where it is installed: its `highlights` environment alone prints no
    page, and in the front matter it is written in its own PDF prints the box."""
    import subprocess

    found = subprocess.run(["kpsewhich", "elsarticle.cls"], capture_output=True, text=True,
                           timeout=60, check=False)  # fmt: skip
    if not found.stdout.strip():
        pytest.skip("elsarticle is not installed")
    _set_apart(project)
    for path in (project / "manuscript").rglob("*.md"):
        path.unlink()
    (project / "manuscript" / "main.tex").write_text(_ELSARTICLE, encoding="utf-8")
    assert main(["build", str(project), "--skip-checks"]) == 0, capsys.readouterr()
    box = project / "build" / "highlights.pdf"
    assert box.read_bytes()[:4] == b"%PDF"
    if shutil.which("pdftotext"):
        printed = subprocess.run(["pdftotext", str(box), "-"], capture_output=True, timeout=60,
                                 check=True).stdout.decode("utf-8", "replace")  # fmt: skip
        assert "Highlights" in printed and "The odds ratio held at" in printed, printed
