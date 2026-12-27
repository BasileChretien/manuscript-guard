"""A LaTeX manuscript's include tree (`text/latex/structure.py`) and what BUILD says of it
(DESIGN.md, "LaTeX manuscripts", "Includes"). The generated trees are in
`tests/test_properties.py`."""

from __future__ import annotations

import posixpath
from pathlib import Path

import pytest

from manuscript_guard.text.latex.structure import _bodies, read_tree

DOC = "\\documentclass{article}\n\\begin{document}\n"
END = "\\end{document}\n"


def titles(document, path: str) -> list[str]:
    (source,) = [s for s in document.sources if s.path == path]
    return [heading.title for heading in source.under]


def test_files_are_read_in_input_order_each_under_the_headings_in_force() -> None:
    files = {
        "main.tex": DOC + "\\section{Methods}\n\\input{chapters/data}\n\\input{late}\n" + END,
        "chapters/data.tex": "\\subsection{Data}\nOf 4100.\n",
        "late.tex": "after\n",
    }
    document = read_tree(files)
    assert [s.path for s in document.sources] == ["main.tex", "chapters/data.tex", "late.tex"]
    assert titles(document, "chapters/data.tex") == ["Methods"]
    # A heading of a file input reaches the text after its `\input`, as LaTeX prints it.
    assert titles(document, "late.tex") == ["Methods", "Data"]
    assert document.refusals == ()


def test_a_path_resolves_from_the_entry_files_folder_with_tex_added() -> None:
    files = {
        "main.tex": DOC + "\\input{chapters/a}\n" + END,
        "chapters/a.tex": "\\input{chapters/b}\n",
        "chapters/b.tex": "b\n",
    }
    assert [s.path for s in read_tree(files).sources] == [
        "main.tex", "chapters/a.tex", "chapters/b.tex"
    ]


@pytest.mark.parametrize(
    ("written", "said"),
    [
        ("missing", "missing.tex is not in the manuscript folder"),
        ("../out", "is outside the manuscript folder"),
        ("_drafts/old", "under a folder set aside"),
        ("\\dir/x", "is not written out in full"),
    ],
)
def test_an_input_that_cannot_be_followed_is_refused_where_it_stands(
    written: str, said: str
) -> None:
    text = DOC + "x\n\\input{" + written + "}\n" + END
    document = read_tree({"main.tex": text})
    ((path, refusal),) = document.refusals
    assert path == "main.tex" and refusal.code == "tex-refused" and said in refusal.message
    assert refusal.offset == text.index("\\input")


def test_a_file_that_inputs_itself_is_refused_and_one_input_twice_is_read_once() -> None:
    files = {
        "main.tex": DOC + "\\input{a}\n\\input{a}\n" + END,
        "a.tex": "\\input{b}\n",
        "b.tex": "\\input{a}\n",
    }
    document = read_tree(files)
    assert [s.path for s in document.sources] == ["main.tex", "a.tex", "b.tex"]
    ((path, refusal),) = document.refusals
    assert path == "b.tex" and "inputs itself" in refusal.message


def test_a_file_starts_in_the_state_its_input_stands_in() -> None:
    files = {
        "main.tex": DOC + "\\begin{abstract}\\input{summary}\\end{abstract}\n"
        "\\begin{tabular}{ll}\\input{cells}\\end{tabular}\n" + END,
        "summary.tex": "We found 12.\n",
        "cells.tex": "3 & 4 \\\\\n",
    }
    document = read_tree(files)
    assert titles(document, "summary.tex") == ["Abstract"]
    (cells,) = [s for s in document.sources if s.path == "cells.tex"]
    assert cells.reading.masked.startswith("3   4")
    assert document.refusals == ()


def test_the_authors_package_is_read_as_a_package_and_the_values_file_is_not() -> None:
    preamble = "\\documentclass{article}\n\\usepackage{macros,mgvalues}\n"
    files = {"main.tex": preamble + "\\begin{document}\n" + END}
    packages = {
        "macros.sty": "\\newcommand{\\n}{4100}\n\\def\\x@y{2}\n",
        "mgvalues.sty": "\\newcommand{\\mg}[2][]{}\n",
    }
    document = read_tree(files, packages=packages)
    assert [s.path for s in document.sources] == ["main.tex", "macros.sty"]
    (macros,) = [s for s in document.sources if s.path == "macros.sty"]
    assert "4100" in macros.reading.masked and document.refusals == ()


def test_a_file_nothing_inputs_is_read_loose_and_accepts_what_a_preamble_does() -> None:
    files = {"main.tex": DOC + "x\n" + END, "old.tex": "\\makeatletter loose 7\n"}
    document = read_tree(files)
    assert document.loose == ("old.tex",) and document.refusals == ()


def test_a_file_a_class_or_a_package_inputs_is_theirs_and_not_read() -> None:
    """A class kept in a folder of its own inputs a list it ships beside the paper, which the
    paper never inputs: it is the class's, not loose main text (2026-10-23: a journal's
    class did, and its list's numbers and words reached the gates). So is a file a package
    the class loads inputs, one the author's package inputs, and one those input in turn.
    A file named only in a class's comment, or by a path the class does not write out, is
    still loose, and one the paper inputs too is read where the paper inputs it."""
    main = ("\\documentclass[a4]{style/journal}\n\\usepackage{mine}\n\\begin{document}\n"
            "\\input{style/shared}\nText.\n" + END)  # fmt: skip
    classes = {
        "style/journal.cls": "\\input{style/names}% \\input{style/commented}\n"
        "\\RequirePackage[x]{style/extra}\n\\input{\\@names}\n\\input{style/shared}\n",
        "style/unused.cls": "\\input{style/unloaded}\n",
    }
    packages = {"mine.sty": "\\input macros\n",
                "style/extra.sty": "\\InputIfFileExists{style/more}{}{}\n"}  # fmt: skip
    files = {
        "main.tex": main,
        "style/names.tex": "\\def\\journalname{Annals 2024}\n\\input{style/deeper}\n",
        "style/deeper.tex": "Volume 12.\n",
        "style/more.tex": "Issue 3.\n",
        "macros.tex": "\\newcommand{\\n}{4100}\n",
        "style/shared.tex": "Shared 5.\n",
        "style/commented.tex": "Commented 6.\n",
        "style/unloaded.tex": "Unloaded 7.\n",
    }
    document = read_tree(files, packages=packages, classes=classes)
    assert document.classes == ("macros.tex", "style/deeper.tex", "style/more.tex",
                                "style/names.tex")  # fmt: skip
    read = [s.path for s in document.sources]
    assert not set(document.classes) & set(read), read
    assert document.loose == ("style/commented.tex", "style/unloaded.tex")
    assert "style/shared.tex" in read and document.refusals == ()


def test_a_class_the_manuscript_holds_but_the_paper_does_not_load_inputs_nothing() -> None:
    """A class from the distribution is not read, and a file only a class the paper does not
    load inputs is loose as before."""
    files = {"main.tex": "\\documentclass{article}\n\\begin{document}\n" + END,
             "names.tex": "Annals 2024.\n"}  # fmt: skip
    document = read_tree(files, classes={"other.cls": "\\input{names}\n"})
    assert document.classes == () and document.loose == ("names.tex",)


@pytest.mark.parametrize("entry", ["main.tex", "supplementary/main.tex"])
def test_a_second_document_beside_an_entry_is_refused_and_never_read_as_its_text(
    entry: str,
) -> None:
    """A supplement kept as a document of its own beside the main text's entry file, or a
    second document in the supplement's folder, is refused, and none of it is read as the
    entry's document (2026-10-23: a paper's separate supplement was read as its main text). A
    `\\begin{document}` in a comment, a listing or an `\\iffalse` block opens no document."""
    folder = posixpath.dirname(entry)
    second = posixpath.join(folder, "supplement.tex")
    notes = posixpath.join(folder, "notes.tex")
    files = {
        entry: DOC + "Of 4100.\n" + END,
        second: "\\documentclass{article}\n\\usepackage{x}\n\\title{More}\n\\begin{document}\n"
        "Of 42 patients.\n" + END,
        notes: "% \\begin{document}\n\\begin{verbatim}\n\\begin{document}\n\\end{verbatim}\n"
        "\\iffalse\\begin{document}\\fi\nNotes 3.\n",
    }
    document = read_tree(files, entry)
    assert [s.path for s in document.sources] == [entry, notes]
    (refused,) = document.refusals
    assert refused[0] == second and refused[1].code == "tex-second-document"
    assert files[second][refused[1].offset :].startswith("\\begin{document}")
    assert document.loose == (notes,)


@pytest.mark.parametrize(
    "definition",
    [
        "\\newcommand{\\abstracttext}{\\input{abstract}}",
        "\\renewcommand*\\abstracttext[1][{a]b}]{\\par\\input{abstract}}",
        "\\providecommand{\\abstracttext}\n  {\\iftrue{\\relax{\\input{abstract}}}\\fi}",
        "\\DeclareRobustCommand\\abstracttext{\\input abstract\n}",
        "\\def\\abstracttext#1.{\\input{abstract}}",
        "\\long\\gdef\\abstracttext{{\\input{abstract}}}",
        "\\edef\\abstracttext{\\noexpand\\input{abstract}}",
        "\\protected\\xdef\\abstracttext{\\noexpand\\InputIfFileExists{abstract}{}{}}",
        "\\expandafter\\def\\csname abstracttext\\endcsname{\\@input{abstract}}",
        "\\csdef{abstracttext}{\\input{abstract}}",
        "\\NewDocumentCommand{\\abstracttext}{O{} m}{\\input{abstract}}",
        "\\newenvironment{abstracttext}[1]{\\begin{center}}{\\input{abstract}\\end{center}}",
        "\\NewDocumentEnvironment{abstracttext}{m}{}{\\input{abstract}}",
        "\\def\\outer{\\newcommand\\abstracttext{x}\\input{abstract}}",
        "\\def\\a{\\{}\\def\\abstracttext{\\input{abstract}\\}}",
        "\\@namedef{abstracttext}#1{\\input{abstract}}",
        "\\protected@edef\\abstracttext{\\noexpand\\input{abstract}}",
        "\\protected@xdef\\abstracttext{\\noexpand\\input{abstract}}",
        "\\cs_new:Npn \\mine_abstract:n #1 { \\input{abstract} }",
        "\\cs_set:Npn \\mine_abstract: { \\input{abstract} }",
        "\\cs_gset:Npx \\mine_abstract: { \\exp_not:N \\input{abstract} }",
        "\\cs_new_protected:cpn { mine_abstract:n } #1 { \\input{abstract} }",
        "\\cs_set:cpx {mine_abstract:} {\\exp_not:N\\input{abstract}}",
        "\\cs_new:Nn \\mine_abstract:n { \\input{abstract} }",
        "\\newcommandx\\abstracttext[2][1=x, usedefault]{\\input{abstract}}",
    ],
)
def test_an_input_inside_a_definition_of_a_class_or_a_package_is_not_theirs(
    definition: str,
) -> None:
    """A package that defines a command to input a file inputs it where the paper uses the
    command, and the file is then the paper's to print: it is read, and warned of as one the
    tree does not follow, at any depth inside any kind of definition's body (round 1 of
    #445: `\\newcommand{\\abstracttext}{\\input{abstract}}` made the paper's abstract the
    package's, read by no gate). A load past the definition's closing brace, or one where a
    defining command is only copied, is the package's still."""
    main = "\\documentclass{article}\n\\usepackage{mine}\n\\begin{document}\n\\abstracttext\n"
    files = {"main.tex": main + END, "abstract.tex": "Of 4100 patients, 12 died.\n",
             "names.tex": "Annals 2024.\n", "copied.tex": "Annals 2025.\n"}  # fmt: skip
    package = (f"{definition}\n\\input{{names}}\n\\let\\olddef\\def\n\\input{{copied}}\n"
               "\\let\\oldnew=\\newcommand\\input{copied}\n")  # fmt: skip
    for packages, classes in (({"mine.sty": package}, {}),
                              ({}, {"mine.cls": package})):  # fmt: skip
        tree = dict(files, **{"main.tex": files["main.tex"].replace("{article}", "{mine}")})
        document = read_tree(tree if classes else files, packages=packages, classes=classes)
        assert "abstract.tex" in document.loose, (definition, document)
        assert document.classes == ("copied.tex", "names.tex"), (definition, document)


def test_a_defining_command_copied_with_let_defines_nothing() -> None:
    """`\\let\\olddef\\def` copies `\\def` and defines nothing, so the hook on the next line is
    no body of a definition: a file it inputs is the package's, as a hook runs whether or not
    the paper asks for it (round 2 of #445)."""
    files = {"main.tex": "\\documentclass{article}\n\\usepackage{mine}\n\\begin{document}\n" + END,
             "names.tex": "Annals 2024.\n"}  # fmt: skip
    package = "\\let\\olddef\\def\n\\AtBeginDocument{\\input{names}}\n"
    document = read_tree(files, packages={"mine.sty": package})
    assert document.classes == ("names.tex",) and document.loose == (), document


@pytest.mark.parametrize(
    "declared", ["{standalone}", "[tikz, border=2pt]{standalone}", "[main.tex]{subfiles}",
                 "[../main.tex]{subfiles}"],
)  # fmt: skip
def test_a_standalone_picture_is_read_loose_and_is_no_second_document(declared: str) -> None:
    """A picture in the `standalone` class has a document of its own, which the paper prints,
    by `\\includestandalone` or as the PDF compiled from it: one the paper does not place is
    read as a file nothing inputs, warned of, and not refused (round 1 of #445: it failed
    BUILD at every stage). So is a part in the `subfiles` class (round 2). One the paper
    places is read where it is placed (`test_a_placed_part_is_read_where_it_is_placed`)."""
    main = ("\\documentclass{article}\n\\usepackage{standalone}\n\\begin{document}\n"
            "\\includestandalone[width=\\linewidth]{fig}\n\\includegraphics{tikz}\n" + END)
    picture = (f"\\documentclass{declared}\n\\usepackage{{tikz}}\n"
               "\\begin{document}\n\\begin{tikzpicture}\\node{n = 42};\\end{tikzpicture}\n"
               + END)  # fmt: skip
    document = read_tree({"main.tex": main, "fig.tex": picture, "tikz.tex": picture})
    assert document.loose == ("tikz.tex",) and document.refusals == ()


@pytest.mark.parametrize("placing", ["\\subfile{{{}}}", "\\includestandalone{{{}}}",
                                     "\\includestandalone[width=3cm,\n mode=tex]\n{{{}}}"])
@pytest.mark.parametrize("declared", ["[tikz]{standalone}", "[../main.tex]{subfiles}"])
def test_a_placed_part_is_read_where_it_is_placed(placing: str, declared: str) -> None:
    """A `\\subfile` and an `\\includestandalone` place the part they name: its document body
    is read where the command stands, under the heading in force there and inside the
    environments it stands in, and its preamble and what follows its `\\end{document}` are
    TeX's to pass over (`unprinted`), so the submission folder writes the body alone. The
    file is no longer loose, and `\\subfile` no longer refused (Known gaps, 2026-10-27)."""
    main = (DOC + "\\section{Methods}\n\\begin{figure}\n" + placing.format("parts/fig")
            + "\n\\caption{A}\n\\end{figure}\n" + END)  # fmt: skip
    text = (f"\\documentclass{declared}\n\\usepackage{{tikz}}% a note\n\\input{{settings}}\n"
            "\\begin{document}\nOf 42 patients.\n\\end{document}\ntrailing\n")  # fmt: skip
    document = read_tree({"main.tex": main, "parts/fig.tex": text, "settings.tex": "x\n"})
    assert document.refusals == () and document.loose == ("settings.tex",), document
    (part,) = [s for s in document.sources if s.path == "parts/fig.tex"]
    assert titles(document, "parts/fig.tex") == ["Methods"]
    assert part.reading.masked.replace("\x00", "").split() == ["Of", "42", "patients."]
    assert part.reading.figures and part.reading.declared == () and part.reading.inputs == ()
    kept = [text[start:end] for start, end in part.reading.unprinted]
    assert kept[0].endswith("\\begin{document}") and kept[1] == "\\end{document}\ntrailing\n"


@pytest.mark.parametrize("declared", ["{standalone}", "[../main.tex]{subfiles}"])
def test_a_placed_part_s_preamble_defines_nothing_for_the_paper(declared: str) -> None:
    """TeX passes over the preamble of a part the paper places, and what it defines there was
    told to every file of the tree all the same (round 1 of #452): a command it defines with
    delimited parameters had main's own command of that name refused, and its definition of a
    class's front matter made main's `\\keywords` the author's. What its body defines is
    the paper's."""
    main = ("\\documentclass{article}\n\\def\\x#1{[#1]}\n\\begin{document}\n"
            "\\keywords{alpha 77}\nWe saw \\x{3} cases.\n\\subfile{part}\n" + END)
    preamble = "\\def\\x#1.{(#1)}\n\\providecommand{\\keywords}[1]{}\n"
    part = f"\\documentclass{declared}\n{preamble}\\begin{{document}}\nOf 42.\n" + END
    plain = f"\\documentclass{declared}\n\\begin{{document}}\nOf 42.\n" + END
    for placing in ("\\subfile{part}", "\\includestandalone{part}"):
        told = read_tree({"main.tex": main.replace("\\subfile{part}", placing),
                          "part.tex": part})  # fmt: skip
        alone = read_tree({"main.tex": main.replace("\\subfile{part}", placing),
                           "part.tex": plain})  # fmt: skip
        assert told.refusals == alone.refusals == (), told.refusals
        assert told.sources[0].reading.masked == alone.sources[0].reading.masked
    # Defined in the part's body, a command with delimited parameters is the paper's.
    body = f"\\documentclass{declared}\n\\begin{{document}}\n\\def\\x#1.{{(#1)}}\nOf 42.\n" + END
    defined = read_tree({"main.tex": main, "part.tex": body})
    assert defined.refusals, "a command the part's body defines is told to the tree"


def test_a_standalone_picture_the_folder_lacks_is_an_image_and_a_plain_file_is_an_input() -> None:
    """An `\\includestandalone` of a picture whose `.tex` the folder lacks places the image
    compiled from it, which no gate reads: passed over, as before. A `\\subfile` of a file
    that is no part is read as an `\\input` of it; one of a file the folder lacks is refused,
    as an `\\input` of one is."""
    main = DOC + "\\includestandalone{pic}\n\\subfile{plain}\n\\subfile{gone}\n" + END
    document = read_tree({"main.tex": main, "plain.tex": "Of 42.\n"})
    assert document.loose == () and "plain.tex" in [s.path for s in document.sources]
    said = [r.message for _p, r in document.refusals]
    assert said == ["gone.tex is not in the manuscript folder"], said


def test_a_file_refused_before_a_begin_document_in_a_listing_is_read_past_its_refusal() -> None:
    """A file refused in its preamble before the `\\begin{document}` it shows in a listing is
    not a second document: it keeps its refusal and is read past it (round 1 of #445: it was
    refused as a document of its own at its first character, and not read)."""
    notes = "\\csname x\\endcsname 42.\n\\begin{verbatim}\\begin{document}\\end{verbatim}\n"
    document = read_tree({"main.tex": DOC + END, "notes.tex": notes})
    assert document.loose == ("notes.tex",)
    assert [(path, r.code) for path, r in document.refusals] == [("notes.tex", "tex-refused")]


@pytest.mark.parametrize(
    "abstract",
    ["\\abstract{Of 4100 reports, 12 were fatal.}", "\\begin{abstract}12\\end{abstract}"],
)
def test_an_abstract_in_the_preamble_is_read_under_abstract_and_naming_it_is_no_abstract(
    abstract: str,
) -> None:
    """Round 1 of #385 found it blanked unread; round 2 found the refusal that followed fail
    a class that prints it from the preamble, as PNAS's does, and a restyling that only names
    the command. It is read as prose under Abstract."""
    from manuscript_guard.text.latex.mask import read

    text = "\\documentclass{article}\n" + abstract + "\n\\begin{document}\nx\n" + END
    reading = read(text)
    assert reading.refusals == () and "12" in reading.masked
    assert [(h.start, h.title) for h in reading.headings] == [(text.index("\\", 5), "Abstract")]
    restyled = ("\\documentclass{article}\n\\let\\oldabstract\\abstract\n"
                "\\let\\endoldabstract\\endabstract\n"
                "\\renewenvironment{abstract}{\\begin{oldabstract}}{\\end{oldabstract}}\n"
                "\\renewcommand{\\abstract}[1]{\\textbf{#1}}\n"
                "\\newcommand{\\summary}{\\abstract{12}}\n\\let\\abstract\\relax\n"
                "\\begin{document}\n\\begin{abstract}12\\end{abstract}\n" + END)  # fmt: skip
    assert read(restyled).refusals == ()
    # Round 3: one a `filecontents` holds is written to a file, and printed by nothing.
    kept = ("\\documentclass{article}\n\\begin{filecontents}{a.tex}\n" + abstract
            + "\n\\end{filecontents}\n\\begin{document}\nx\n" + END)  # fmt: skip
    assert "12" not in read(kept).masked and read(kept).headings == ()


def test_a_bare_name_input_from_the_preamble_is_the_distributions() -> None:
    """Round 1 of #385: `\\input{glyphtounicode}`, common in templates, failed BUILD. In the
    body a missing file is still refused, its prose unread."""
    preamble = "\\documentclass{article}\n\\input{glyphtounicode}\n\\input glyphtounicode\n"
    assert read_tree({"main.tex": preamble + "\\begin{document}\n" + END}).refusals == ()
    text = preamble + "\\begin{document}\n\\input{glyphtounicode}\n" + END
    ((_path, refusal),) = read_tree({"main.tex": text}).refusals
    assert refusal.offset == text.rindex("\\input")


@pytest.mark.parametrize("written", ["\\input macros", "\\input macros.tex", "\\input  macros%",
                                     "\\input macros\\relax"])
def test_a_preamble_input_without_braces_is_followed(written: str) -> None:
    """TeX's `\\input macros` without braces, in the preamble, names `macros.tex` by the name
    up to a space, a command or a comment: the author's file is read as preamble, its
    definitions known where they are used, and it is not loose (Known gaps, 2026-10-27: it
    was read as a file nothing inputs, warned of). In the body the form is refused as
    before."""
    macros = "\\newcommand{\\cohort}{Of 4100 reports}\n"
    preamble = "\\documentclass{article}\n" + written + "\n\\begin{document}\n\\cohort.\n" + END
    document = read_tree({"main.tex": preamble, "macros.tex": macros})
    assert document.loose == () and document.refusals == (), document
    (source,) = [s for s in document.sources if s.path == "macros.tex"]
    assert source.reading.body_start < 0
    body = DOC + written + "\n" + END
    assert [r.code for _p, r in read_tree({"main.tex": body, "macros.tex": macros}).refusals] == [
        "tex-refused"]


def test_the_import_package_names_a_file_in_a_folder_and_subimport_one_under_it() -> None:
    """An Elsevier template's `\\import{./}{intro}` was refused, and every section it named
    read loose (2026-10-23). `\\import`'s folder is the manuscript's, `\\subimport`'s is under
    the one the file it stands in was imported from, and an `\\input` in an imported file is
    found from the entry file's folder first, then from the folder it was imported from."""
    files = {
        "main.tex": DOC + "\\section{Methods}\n\\import{./}{intro}\n\\import{sections/}{data}\n"
                    + END,
        "intro.tex": "i\n",
        "sections/data.tex": "\\subimport{parts/}{cohort}\n\\input{table}\n\\input{shared}\n",
        "sections/parts/cohort.tex": "\\input{note}\n",
        "sections/parts/note.tex": "n\n",
        "sections/table.tex": "t\n",
        "shared.tex": "s\n",
        "sections/shared.tex": "not this one\n",
    }
    document = read_tree(files)
    assert [s.path for s in document.sources if not s.loose] == [
        "main.tex", "intro.tex", "sections/data.tex", "sections/parts/cohort.tex",
        "sections/parts/note.tex", "sections/table.tex", "shared.tex"]  # fmt: skip
    assert titles(document, "sections/parts/note.tex") == ["Methods"]
    (data,) = [s for s in document.sources if s.path == "sections/data.tex"]
    text = files["sections/data.tex"]
    assert data.targets == ((0, "sections/parts/cohort.tex"),
                            (text.index("\\input{table}"), "sections/table.tex"),
                            (text.index("\\input{shared}"), "shared.tex"))  # fmt: skip
    assert document.refusals == ()


@pytest.mark.parametrize(
    ("written", "said"),
    [
        ("\\import{./}{missing}", "missing.tex is not in the manuscript folder"),
        ("\\import{../}{out}", "is outside the manuscript folder"),
        ("\\subimport{/abs/}{x}", "is outside the manuscript folder"),
        ("\\import{\\dir}{x}", "is not written out in full"),
        ("\\import{intro}", "a folder and a file are not both written in braces"),
    ],
)
def test_an_import_that_cannot_be_followed_is_refused_where_it_stands(
    written: str, said: str
) -> None:
    """In the preamble too: a file an `\\import` names is the author's, never the
    distribution's, as a bare `\\input` there may be."""
    for text in (DOC + written + "\n" + END,
                 "\\documentclass{article}\n" + written + "\n\\begin{document}\n" + END):
        ((path, refusal),) = read_tree({"main.tex": text, "intro.tex": "i\n"}).refusals
        assert path == "main.tex" and said in refusal.message, refusal
        assert refusal.offset == text.index(written)


def test_a_command_defined_with_delimited_parameters_is_refused_where_any_file_uses_it() -> None:
    """The definition is read wherever it stands; a use is refused where it would print, in
    another file of the tree as in its own, and in a file read loose."""
    files = {
        "main.tex": "\\documentclass{article}\n\\usepackage{macros}\n\\def\\bSig\\mathbf{\\Sigma}\n"
                    "\\begin{document}\n\\input{a}\n" + END,
        "a.tex": "We use $\\bSig$ of 12.\n",
        "b.tex": "Loose \\pair(1,2).\n",
    }
    packages = {"macros.sty": "\\def\\pair(#1,#2){#1 to #2}\n"}
    document = read_tree(files, packages=packages)
    assert [(path, refusal.offset) for path, refusal in document.refusals] == [
        ("a.tex", files["a.tex"].index("\\bSig")), ("b.tex", files["b.tex"].index("\\pair"))]
    assert read_tree({**files, "a.tex": "No use.\n", "b.tex": "None.\n"},
                     packages=packages).refusals == ()  # fmt: skip
    # Round 2: a file nothing inputs defines nothing the document uses.
    loose = read_tree({"main.tex": DOC + "\\newcommand{\\R}{x}\n$\\R$\n" + END,
                       "old.tex": "\\def\\R#1.{#1}\n"})  # fmt: skip
    assert loose.refusals == ()


def test_an_input_without_braces_is_named_so_and_one_past_a_line_break_is_followed() -> None:
    text = DOC + "\\input methods\n\\input\n  {results}\n" + END
    document = read_tree({"main.tex": text, "methods.tex": "m\n", "results.tex": "r\n"})
    ((_path, refusal),) = document.refusals
    assert "no path is written in braces" in refusal.message
    assert [s.path for s in document.sources if not s.loose] == ["main.tex", "results.tex"]


def test_the_chain_at_a_point_takes_a_heading_right_after_an_input_and_a_part_over_a_chapter(
) -> None:
    """Round 1 of #385: a heading that starts where an `\\input` ends was lost, and a chapter
    closed its part."""
    text = DOC + "\\part{I}\\chapter{A}\\input{a}\\section{B}\nafter\n" + END
    (main, _a) = read_tree({"main.tex": text, "a.tex": "\\section{C}\n"}).sources
    assert [h.title for h in main.chain_at(text.index("after"))] == ["I", "A", "B"]


def test_a_heading_is_found_where_its_command_stands(tmp_path: Path) -> None:
    from manuscript_guard.text.latex.mask import read

    text = "\\section*[Short]{Methods 2}\n\\abstract{We found 12.}\n"
    reading = read(text, body=True)
    assert [(h.start, h.level, h.title) for h in reading.headings] == [
        (0, 1, "Methods 2"), (text.index("\\abstract"), 1, "Abstract")
    ]
    assert reading.abstracts == ((text.index("\\abstract"), len(text) - 1),)


# Not in the `timing` run: at the square of the length this takes minutes, and linear, a moment.
def test_definitions_with_no_brace_after_them_are_read_in_linear_time(assert_linear) -> None:
    """Each `\\def` looked for its brace to the end of the package: 25 kB of them took 19 s, and a
    package may be megabytes (the security reading of the limits of `serve`)."""
    assert_linear(lambda lines: "\\def\\a\n" * lines, _bodies, 2_000, "definitions with no body")
    body = "\\def\\a{\\input{b}}"
    assert _bodies(body + "\\def\\a\n" * 3) == [(6, len(body))]
    assert _bodies("\\def\\a \\def\\b{c}\\def\\d") == [(13, 16)]
