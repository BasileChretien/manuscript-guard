"""A LaTeX source and its PDF built from a Markdown manuscript, `build --latex` (DESIGN.md,
"LaTeX out of Markdown", step 11).

The document is assembled as the Word build assembles it, and pandoc writes it as LaTeX:
with the class and options the journal's profile names, natbib or biblatex as its
`bibliography:` says, or citeproc with the citation style where it says neither, and the
title, keywords and authors as the template's variables. The source goes in one folder, as
the LaTeX submission folder does (`latex_pack.py`), with each picture under its name and the
`.bib` cut to the cited entries, and is compiled alone there.

What pandoc writes is checked twice past the gates, which read the Markdown:
1. the LaTeX reader reads the body pandoc writes, without the template, and refuses what it
   refuses, raw TeX the Word writer drops among it (`MisreadError`);
2. the digits the reader keeps in that body must be the ones the Markdown reader keeps in
   the assembled Markdown, in order (`MisreadError`). The template, the title page and the
   front matter are on neither side. Each difference pandoc makes on purpose is put right on
   one side, measured against pandoc 3.9: a figure's alternative text, which LaTeX holds in
   `\\includegraphics`'s options, is taken out of the Markdown; so is the number of an
   ordered list's item, which LaTeX prints from its counter; a footnote's digits are read at
   each of its marks, where pandoc writes it; a `longtable`'s header repeated for the pages it
   runs on to is passed over, and its caption, which pandoc writes first, may stand before or
   after its rows; and under citeproc, the citations and the reference list pandoc writes
   as text are passed over.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from manuscript_guard import software
from manuscript_guard.build import offline
from manuscript_guard.build.document import (
    GATE,
    BuildError,
    MisreadError,
    document_nocite,
    document_text,
)
from manuscript_guard.findings import WARN, Finding, Report
from manuscript_guard.gates.citations import bib_keys
from manuscript_guard.other_computers import other_computer
from manuscript_guard.said import say
from manuscript_guard.text.reader import citation_uses

#: The longest pandoc is given to write one document.
PANDOC_SECONDS = 300
#: The shape the build writes a figure in, its alternative text first, and after the image
#: the address of the script that drew it where code links are on (`assemble.py`).
_FIGURE = re.compile(r"\[!\[(?P<alt>(?:\\.|[^\]\\])*)\]\((?:[^)\\]|\\.)*\)"
                     r'(?:\{(?:"[^"\n]*"|[^"}\n])*\})?\]\{\.mg-figure\}')
#: A list item's marker, from the item's start: past a block quote's `>` and the indent.
_MARKER = re.compile(r"[ \t>]*\(?(?P<marker>[0-9]{1,9})[.)]")
#: What pandoc writes round a citation and the reference list under citeproc.
_CITEPROC = re.compile(r"\\citeproc\{")
_REFERENCES = re.compile(r"\\begin\{CSLReferences\}.*?\\end\{CSLReferences\}", re.DOTALL)
#: A character pandoc writes in text as a command, with what ends the command's name: what an
#: address holds as one character (round 3 of step 11).
_PRINTED_SIGN = re.compile(r"\\(?:textasciitilde|textasciicircum|textbackslash|textbar|textless|"
                           r"textgreater|textquotedbl|textquotesingle|ldots)(?:\{\}| (?=\S))?"
                           r"|\\\^\{\}|\\[_%&#$~{}]")
#: A key in a citation's item, as pandoc reads one: a letter, a digit, `_` or a brace after the
#: `@` (round 4 of step 11).
_KEYED = re.compile(r"(?<![\w`])-?@[\w{]")
#: A footnote's mark, and its definition at the start of a line, as `sections.py` reads them.
_NOTE_MARK = re.compile(r"\[\^(?P<label>[^\]\s]+)\]")
_NOTE_DEFINITION = re.compile(r"[ ]{0,3}\[\^(?P<label>[^\]\s]+)\]:")
#: The brackets after a narrative citation, which pandoc reads as its locator.
_LOCATOR = re.compile(r"[ \t]*\[[^\]\n]*\]")
#: A `longtable`'s caption, and its header repeated on each page it runs on to.
_CAPTION = re.compile(r"\\caption\s*\{")
_REPEATED = re.compile(r"\\endfirsthead(?P<head>.*?)\\endhead", re.DOTALL)


@dataclass(frozen=True)
class Citations:
    """How the source cites: `natbib` or `biblatex`, with the profile's style, or
    `citeproc` with the citation style's file."""

    kind: str
    style: str | None = None
    csl: Path | None = None


def citations(project, csl: Path | None) -> Citations:
    """As the journal's profile says under `latex: {bibliography: ...}`: BibTeX through natbib,
    biblatex, or neither, which citeproc formats."""
    from manuscript_guard.gates.journal import _profile

    stated = (((_profile(project) or {}).get("latex") or {}).get("bibliography")) or {}
    if stated.get("kind") == "bibtex":
        return Citations("natbib", _here(project, stated.get("bst"), "a BibTeX style"))
    if stated.get("kind") == "biblatex":
        return Citations("biblatex", _here(project, stated.get("style"), "a biblatex style"))
    return Citations("citeproc", csl=csl)


def _here(project, named: str | None, what: str) -> str | None:
    """`named`, a class or a style of the journal's profile, which TeX opens; refused where it
    is on another computer. One copied into the project is not found either: the folder is
    compiled alone, and holds none."""
    if named and other_computer(str(named), project.root):
        raise BuildError(f"the journal's profile names {what} on another computer ({named}), and "
                         "TeX would open it there, which on Windows signs you in to that "
                         "computer: install it in your TeX distribution, and give its name "
                         "alone")  # fmt: skip
    return named


def _refuse_typed(project, whole: str) -> None:
    """`BuildError` where LaTeX that pandoc handed on as it was typed, or that the journal's
    template holds, names a file on another computer: a picture or a folder of pictures, which
    this build would look for, or any other, which TeX would open."""
    from manuscript_guard.gates.placed_figures import folders_named, pictures_named
    from manuscript_guard.text.latex.elsewhere import files_named

    for _start, path in pictures_named(whole):
        if other_computer(path, project.root):
            raise _picture_elsewhere(path)
    for _start, path in folders_named(whole):
        if other_computer(path, project.root):
            raise BuildError(f"the text names a folder of pictures on another computer ({path}), "
                             "and TeX would look in it, which on Windows signs you in to that "
                             "computer: copy its pictures into the project, and name their "
                             "folder there")  # fmt: skip
    for _command, _start, path in files_named(whole):
        if other_computer(path, project.root):
            raise BuildError(f"the text names a file on another computer ({path}), and TeX would "
                             "open it there, which on Windows signs you in to that computer: copy "
                             "the file into the project, and name it there; where the text only "
                             "says where a file is, write its name as code")  # fmt: skip


def _picture_elsewhere(path: str) -> BuildError:
    return BuildError(f"the text places a picture on another computer ({path}), and TeX would "
                      "open it there, which on Windows signs you in to that computer: copy the "
                      "file into the project, and name it there")  # fmt: skip


def build_from_markdown(project, assembled, *, engine: str = "pdflatex",
                        csl: Path | None = None):  # fmt: skip
    """Write the LaTeX folder of each document, check what pandoc wrote, and compile it alone:
    the folder, its files and the PDFs, as `latex_pack.LatexPack`."""
    from manuscript_guard.build.document import pandoc
    from manuscript_guard.build.elsewhere import refuse_elsewhere
    from manuscript_guard.build.latex import fresh_root, with_boxes
    from manuscript_guard.build.latex_pack import (
        MAIN,
        STAGED,
        SUPPLEMENT,
        LatexPack,
        _alone,
        _cut,
        _Names,
        _no_reference_list,
    )

    cited = citations(project, csl)
    root = fresh_root(project)
    folder = root / STAGED
    folder.mkdir()
    names = _Names([f"{name}.{suffix}" for name in (MAIN, SUPPLEMENT)
                    for suffix in ("tex", "pdf", "bbl", "aux", "log")]
                   + ["references.bib"])  # fmt: skip
    written, keys, report, unprinted = [], set(), Report(), {}
    apart: list = []
    for supplementary in (False, True):
        ordered = _ordered(project, assembled, supplementary=supplementary)
        if ordered is None:
            continue
        if not supplementary:
            ordered, apart = _set_apart(project, ordered)
            names.reserve([f"{box.id}.{suffix}" for box in apart
                           for suffix in ("tex", "pdf", "bbl", "aux", "log")])  # fmt: skip
        body_markdown = document_text(ordered)
        name = SUPPLEMENT if supplementary else MAIN
        # The header too, which prints nothing without the template: citeproc writes the
        # reference list in the document's language, as the standalone document has it, and
        # the works the files' `nocite` names in it. One string under natbib and biblatex,
        # whose `\nocite` pandoc writes from no list (`nocite_lines`).
        nocite = document_nocite(ordered)
        header = _header(project, supplementary, nocite, one_string=cited.kind != "citeproc")
        # pandoc opens no picture to write LaTeX: this build looks for each, and TeX opens it.
        refuse_elsewhere(header + body_markdown, project.root, pandoc(), settings=True)
        body = _pandoc(project, header + body_markdown, _citing(project, cited))
        reading = _checked(body, body_markdown, cited, name)
        keys |= {found.key for found in reading.cited}
        whole = _pandoc(project, header + body_markdown,
                        ["--standalone", *_template(project), *_citing(project, cited)])
        _refuse_typed(project, whole)
        # Under natbib and biblatex pandoc's default template writes the `\nocite`, outside
        # the body: the `.bib` keeps the entries it names, `*` every one. A journal's own
        # template may write none, and nothing prints them.
        nocited = _nocited(whole)
        keys |= nocited
        if cited.kind != "citeproc" and nocite and not nocited and _journal_template(project):
            unprinted[name] = (_nocite_ids(project, header + body_markdown, cited)
                               - {found.key for found in reading.cited})  # fmt: skip
        written_out = _pictures(project, whole, body, reading, folder, names)
        (folder / f"{name}.tex").write_text(written_out, encoding="utf-8", newline="")
        written.append(name)
    entries = cut = ""
    if cited.kind != "citeproc" and keys:
        entries = _entries(project, keys)
        cut = _cut(entries, None if "*" in keys else keys)
        (folder / "references.bib").write_text(cut, encoding="utf-8", newline="\n")
    for name, missing in unprinted.items():
        # One `.bib` for both documents: it leaves out a key whose entry it would hold were
        # the key one of `keys`, and does not.
        left = {key for key in missing
                if _cut(entries, None if "*" in keys | {key} else keys | {key}) != cut}  # fmt: skip
        report = report.with_findings(
            *_nocite_not_in_template(project, f"{name}.tex", missing, left))
    boxes = _write_boxes(project, apart, folder, cited)
    alone = _alone(project, folder, written, engine, headings=False)
    compiled_boxes = _alone(project, folder, boxes, engine, headings=False) if boxes else []
    _no_reference_list(folder, boxes)
    if compiled_boxes:
        alone[0] = with_boxes(alone[0], list(zip(boxes, compiled_boxes, strict=True)))
    # Every file but the documents' and the boxes' PDFs: a figure may be a PDF (round 2 of
    # step 11).
    made = {f"{name}.pdf" for name in [*written, *boxes]}
    files = tuple(sorted(path for path in folder.iterdir() if path.name not in made))
    undefined = tuple(dict.fromkeys(left for compiled in [*alone, *compiled_boxes]
                                    for left in compiled.undefined))  # fmt: skip
    return LatexPack(folder, files, tuple(compiled.pdf for compiled in alone), undefined,
                     tuple(alone), report,
                     boxes=tuple(compiled.pdf for compiled in compiled_boxes))  # fmt: skip


def _set_apart(project, ordered: list) -> tuple[list, list]:
    """The main text's files with each box the journal takes as a file of its own cut out,
    as the Word build cuts it (`apart.set_apart`), and the boxes cut; `BuildError` where a box
    holds what a file of its own cannot."""
    from manuscript_guard.build.apart import SetApartError, set_apart

    try:
        return set_apart(project, ordered)
    except SetApartError as exc:
        raise BuildError(str(exc)) from exc


def _write_boxes(project, apart: list, folder: Path, cited: Citations) -> list[str]:
    """Each box cut written as a LaTeX document of its own in `folder`, `<id>.tex`, as pandoc
    writes it with the journal's class and template, several sections of one box in one
    document: under no title, as the Word build writes a box's file. The name of each."""
    from manuscript_guard.build.document import document_language, pandoc
    from manuscript_guard.build.elsewhere import refuse_elsewhere

    by_id: dict[str, list[str]] = {}
    for box in apart:
        by_id.setdefault(box.id, []).append(box.text)
    header = f"---\nlang: {document_language(project)}\n---\n\n"
    for box_id, texts in by_id.items():
        refuse_elsewhere(header + "\n".join(texts), project.root, pandoc(), settings=True)
        whole = _pandoc(project, header + "\n".join(texts),
                        ["--standalone", *_template(project), *_citing(project, cited)])
        _refuse_typed(project, whole)
        (folder / f"{box_id}.tex").write_text(whole, encoding="utf-8", newline="")
    return list(by_id)


def _nocite_ids(project, markdown: str, cited: Citations) -> set[str]:
    """The keys pandoc reads in the document's `nocite`, as it gives them to the template
    under `nocite-ids`: `*` for every entry. The header's, unless a YAML block of the body
    sets it again."""
    with tempfile.TemporaryDirectory() as folder:
        template = Path(folder) / "nocite.latex"
        template.write_text("$for(nocite-ids)$$it$ $endfor$", encoding="utf-8")
        said = _pandoc(project, markdown, [f"--template={template}", *_citing(project, cited)])
    return set(said.split())


def _nocite_not_in_template(project, name: str, missing: set[str],
                            left: set[str]) -> tuple[Finding, ...]:  # fmt: skip
    """A warning where the journal's own template wrote no `\\nocite` and the document's
    files declare a `nocite` that asks for a work its text does not cite (`missing`): every
    entry, `*`, or a key pandoc reads in the `nocite` and in no citation of the body it
    writes. Pandoc's default template writes it from `nocite-ids`; one without that block
    prints none of them, nor keeps in the `.bib` those in `left`. A key the text cites
    prints from its citation, and one the joined string hides is in no `nocite-ids` (Known
    gaps), so neither is said."""
    if not missing:
        return ()
    what = (say("every entry of references.bib") if "*" in missing
            else [f"@{key}" for key in sorted(missing)])  # fmt: skip
    out = say("some of them") if "*" in left else [f"@{key}" for key in sorted(left)]
    return (Finding(
        gate=GATE,
        code="nocite-not-in-template",
        severity=WARN,
        message=say(
            "the journal's LaTeX template prints no `\\nocite`, so {file} does not print what "
            "its files' `nocite` asks for and its text does not cite ({works}), and the `.bib` "
            "leaves out {out}" if left
            else "the journal's LaTeX template prints no `\\nocite`, so {file} does not print "
            "what its files' `nocite` asks for and its text does not cite ({works})",
            file=name, works=what, out=out),
        path=_journal_template(project),
        hint="add pandoc's `$if(nocite-ids)$\\nocite{$for(nocite-ids)$$it$$sep$, $endfor$}"
        "$endif$` to the template, before the bibliography; or cite each work in the text",
    ),)


def _markdown(project, assembled, *, supplementary: bool) -> str | None:
    """The document's Markdown, assembled as the Word build's is; None for a supplement the
    manuscript does not have."""
    ordered = _ordered(project, assembled, supplementary=supplementary)
    return None if ordered is None else document_text(ordered)


def _nocited(whole: str) -> set[str]:
    """The keys of each `\\nocite` in the document pandoc wrote, its template's included, as
    the LaTeX reader reads them: `*` for every entry."""
    from manuscript_guard.text.latex.mask import read

    return {found.key for found in read(whole).cited
            if whole.startswith("\\nocite", found.start)}  # fmt: skip


def _ordered(project, assembled, *, supplementary: bool) -> list | None:
    """The document's files, in the order the Word build sets them out; None for a
    supplement the manuscript does not have, or a document of no files."""
    from manuscript_guard.build.document import document_files
    from manuscript_guard.gates.numbers import is_supplementary, source_files

    folder = project.path("manuscript")
    # `document_files` refuses a supplement the manuscript does not have (round 1 of step 11).
    if supplementary and not any(is_supplementary(folder, path)
                                 for path in source_files(folder)):  # fmt: skip
        return None
    ordered = document_files(project, assembled, supplementary=supplementary)
    return ordered or None


def _pandoc(project, markdown: str, arguments: list[str]) -> str:
    """What pandoc writes as LaTeX for `markdown`, run from the project's folder."""
    from manuscript_guard.build.document import FIGURE_CAPTION_LUA, pandoc

    # Code as `verbatim`: highlighted, it is commands whose arguments the reader reads. The
    # filter the Word build runs places a figure's link to its code after the caption, and
    # changes nothing else LaTeX prints.
    command = [pandoc(), "-f", "markdown", "-t", "latex", "--wrap=preserve", "--no-highlight",
               f"--lua-filter={FIGURE_CAPTION_LUA.resolve()}", *arguments]  # fmt: skip
    try:
        done = subprocess.run(command, input=markdown, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", cwd=project.root,
                              env=offline.environment(),
                              timeout=PANDOC_SECONDS, check=False)  # fmt: skip
    except subprocess.TimeoutExpired as exc:
        raise BuildError(f"pandoc took longer than {PANDOC_SECONDS} s to write the LaTeX") from exc
    if (refusal := offline.stopped(done.stderr)) is not None:
        raise refusal
    if done.returncode != 0:
        raise BuildError(f"pandoc failed:\n{done.stderr.strip()}")
    return done.stdout


def _entries(project, keys: set[str]) -> str:
    """What the folder's `.bib` is cut from: `references.bib`, and the toolkit's own entry where
    it is cited and held by nothing, as the Word build adds it."""
    bib = project.path("literature") / "references.bib"
    if not bib.is_file() and keys != {software.KEY}:
        raise BuildError(f"{bib} does not exist; run `manuscript-guard sync-bib` with Zotero "
                         "open")  # fmt: skip
    entries = bib.read_text(encoding="utf-8", errors="replace") if bib.is_file() else ""
    if software.KEY in keys and software.KEY not in bib_keys(project):
        entries = f"{entries.rstrip()}\n\n{software.bibtex()}".lstrip()
    return entries


def _citing(project, cited: Citations) -> list[str]:
    if cited.kind == "natbib":
        return ["--natbib", "--metadata=bibliography:references.bib",
                *([f"--variable=biblio-style:{cited.style}"] if cited.style else [])]  # fmt: skip
    if cited.kind == "biblatex":
        options = [f"--variable=biblatexoptions:style={cited.style}"] if cited.style else []
        return ["--biblatex", "--metadata=bibliography:references.bib", *options]
    from manuscript_guard.build.document import beside_the_style, relative_to_root

    bib = project.path("literature") / "references.bib"
    arguments = ["--citeproc", "--metadata=link-citations:true"]
    if bib.is_file():
        arguments.append(f"--bibliography={relative_to_root(project, bib)}")
    added = software.added_bibliography(
        bib_keys(project), tuple({use.citekey for use in citation_uses(project, whole=True)}),
        project.path("build") / ".cache")  # fmt: skip
    if added is not None:
        arguments.append(f"--bibliography={relative_to_root(project, added)}")
    if cited.csl is not None:
        arguments += [f"--csl={relative_to_root(project, cited.csl.resolve())}",
                      beside_the_style(project, cited.csl)]  # fmt: skip
    return arguments


def _template(project) -> list[str]:
    """The class and options the journal's profile names, and its pandoc template where the
    project keeps one beside the profile, `profiles/journals/latex/<slug>/template.latex`."""
    from manuscript_guard.gates.journal import _profile

    stated = (((_profile(project) or {}).get("latex")) or {})
    # Pandoc 3.9's template quotes each keyword for the PDF's properties with `\\xmpquote`,
    # which hyperref defines only in its recent versions: measured, MiKTeX's of 2024-06 does
    # not, and the compile stopped on it. Given where it is not defined, it prints the word.
    arguments = ["--variable=header-includes:\\providecommand{\\xmpquote}[1]{#1}",
                 "--variable=documentclass:"
                 f"{_here(project, stated.get('class'), 'a class') or 'article'}"]  # fmt: skip
    arguments += [f"--variable=classoption:{option}" for option in stated.get("class_options", [])]
    template = _journal_template(project)
    if template is not None:
        arguments.append(f"--template={template.resolve()}")
    return arguments


def _journal_template(project) -> Path | None:
    """The journal's own pandoc template, `profiles/journals/latex/<slug>/template.latex`;
    None where the project keeps none, or the journal is named on another computer, where its
    profile is not looked for either (`profile_path`), and pandoc's default is used."""
    slug = project.target_journal
    if other_computer(str(slug), project.root):
        return None
    template = project.root / "profiles" / "journals" / "latex" / str(slug) / "template.latex"
    return template if slug and template.is_file() else None


def _header(project, supplementary: bool, nocite: tuple[str, ...] = (), *,
            one_string: bool = False) -> str:  # fmt: skip
    """The title, the keywords and, where the journal's review is not blind, the authors, for
    the template to print, and the `nocite` of the document's files (`nocite_lines`)."""
    from manuscript_guard.build.blinding import BLIND
    from manuscript_guard.build.document import _yaml_text, document_language, nocite_lines
    from manuscript_guard.gates.journal import blinding
    from manuscript_guard.titles import printed_setting

    title = printed_setting(project, "title")
    if supplementary:
        title = f"Supplementary material for: {title}"
    lines = ["---", f"title: {_yaml_text(project, 'title', title)}"]
    authors = (project.authors or {}).get("authors") if isinstance(project.authors, dict) else []
    names = [" ".join(str(person.get(part) or "").strip() for part in ("given", "family")).strip()
             for person in authors or [] if isinstance(person, dict)]  # fmt: skip
    if blinding(project) not in BLIND and any(names):
        lines.append("author:")
        lines += [f"  - {_yaml_text(project, 'authors', name)}" for name in names if name]
    keywords = None if supplementary else project.keywords
    if keywords:
        written = ", ".join(_yaml_text(project, "keywords", keyword) for keyword in keywords)
        lines.append(f"keywords: [{written}]")
    lines += [f"lang: {document_language(project)}",
              *nocite_lines(nocite, one_string=one_string), "---", ""]  # fmt: skip
    return "\n".join(lines)


def _pictures(project, text: str, body: str, reading, folder: Path, names) -> str:
    """`text`, the standalone document, with each picture of the project's its body includes
    copied into the folder and named there by its name. The pictures are the reader's of the
    body, which the standalone document holds as pandoc writes it alone: its template is no
    text the reader is asked to read."""
    written = body.strip("\n")
    if not written:
        # A document whose body is empty includes no picture (round 2 of step 11).
        return text
    offset = text.find(written) - (len(body) - len(body.lstrip("\n")))
    if text.find(written) < 0:
        raise BuildError("pandoc's standalone document does not hold its body as pandoc "
                         "writes it alone, so its pictures cannot be placed; please report "
                         "this")  # fmt: skip
    out, at = [], 0
    root = project.root.resolve()
    for _start, end, opened in reading.graphics:
        path = body[opened + 1 : end - 1].strip()
        if other_computer(path, project.root):
            raise _picture_elsewhere(path)
        found = (root / path).resolve()
        if not found.is_file() or not found.is_relative_to(root):
            continue
        name = names.claim(found, path.replace("\\", "/"))
        shutil.copyfile(found, folder / name)
        out += [text[at : offset + opened], "{" + name + "}"]
        at = offset + end
    return "".join(out) + text[at:]


def _checked(body: str, markdown: str, cited: Citations, name: str):
    """The reader's reading of the body pandoc wrote for `markdown`, or `MisreadError` where it
    refuses it or keeps other digits."""
    from manuscript_guard.text.latex.mask import read

    citeproc = cited.kind == "citeproc"
    reading = read(_without_citeproc_keys(body) if citeproc else body, body=True)
    # A block the reader skips is refused here too: what it holds is read by no check
    # (2026-11-13).
    for refusal in sorted((*reading.refusals, *reading.skipped), key=lambda one: one.offset):
        line = body.count("\n", 0, refusal.offset) + 1
        raise MisreadError(f"pandoc writes LaTeX for {name} that the LaTeX reader refuses, at "
                           f"line {line} of its body: {refusal.message}. The text that makes "
                           "it is likely TeX written in the Markdown")  # fmt: skip
    differs = compare_digits(markdown, body, reading, citeproc=citeproc)
    if differs is not None:
        raise MisreadError(f"pandoc's LaTeX for {name} prints other digits than the gates read "
                           f"in the Markdown: {differs}")  # fmt: skip
    return reading


def _without_citeproc_keys(body: str) -> str:
    """`body` with the command and the key of each citation citeproc wrote, `\\citeproc{ref-x}`,
    and the reference list as spaces, its line breaks kept, so that the reader reads the text
    a citation prints as a group, which the comparison passes over with the list. The
    commands are pandoc's, and the author-facing reader refuses them as citation commands
    it does not know."""
    spans = [(found.start(), _group_end(body, found.end() - 1))
             for found in _CITEPROC.finditer(body)]  # fmt: skip
    spans += [found.span() for found in _REFERENCES.finditer(body)]
    shown = list(body)
    for start, end in spans:
        for index in range(start, end):
            if shown[index] not in "\r\n":
                shown[index] = " "
    return "".join(shown)


def compare_digits(markdown: str, body: str, reading, *, citeproc: bool) -> str | None:
    """None where the digits the LaTeX reader keeps in `body` are those the Markdown reader
    keeps in `markdown`, in order, less what pandoc moves or LaTeX prints on its own; else
    where they part, said."""
    wanted = _markdown_digits(markdown, citeproc=citeproc)
    at = 0
    for kind, first, second in _latex_units(body, reading, citeproc=citeproc):
        size = len(first) + len(second)
        here = "".join(digit for digit, _ in wanted[at : at + size])
        printed = "".join(digit for digit, _ in first + second)
        rotated = "".join(digit for digit, _ in second + first)
        if here == printed or (kind == "table" and here == rotated):
            at += size
            continue
        both = first + second
        part = next((index for index in range(min(len(here), len(both)))
                     if here[index] != printed[index]), min(len(here), len(both)))  # fmt: skip
        markdown_at = wanted[at + part][1] if at + part < len(wanted) else len(markdown)
        latex_at = both[part][1] if part < len(both) else len(body)
        return (f"LaTeX prints {printed[part : part + 12] or 'nothing'!r} at line "
                f"{body.count(chr(10), 0, latex_at) + 1} of the body, where the Markdown has "
                f"{here[part : part + 12] or 'nothing'!r} at line "
                f"{markdown.count(chr(10), 0, markdown_at) + 1}")
    if at < len(wanted):
        line = markdown.count("\n", 0, wanted[at][1]) + 1
        return f"the Markdown has digits from line {line} that the LaTeX does not print"
    return None


def _markdown_digits(markdown: str, *, citeproc: bool) -> list[tuple[str, int]]:
    """Each digit the Markdown reader keeps, with where it stands: a figure's alternative text
    and an ordered list's numbers taken out, a footnote's digits at each of its marks, and under
    citeproc, whose citations the comparison passes over, each citation with its locator."""
    from manuscript_guard.text.blocks import list_items
    from manuscript_guard.text.masking import mask, masked_spans, metadata_blocks
    from manuscript_guard.text.sections import footnote_index

    shown = list(mask(markdown))
    noted = footnote_index(markdown, unreferenced=True)
    # A note's mark is no number, but one with no definition pandoc prints as it is typed,
    # `[^1]`, in LaTeX as in Word, and the mask blanks it all the same. Only where the mask
    # blanked it as a mark: one in a listing or a comment is not printed (round 2 of step 11).
    # Only a note something marks: a mark inside another note pandoc prints as typed
    # (round 4 of step 11), whatever its label (round 5).
    defined = {found["label"] for note in noted if note.references
               and (found := _NOTE_DEFINITION.match(markdown, note.start)) is not None}  # fmt: skip
    hidden = [span for name, spans in masked_spans(markdown).items() if name != "footnote"
              for span in spans]  # fmt: skip
    for found in _NOTE_MARK.finditer(markdown):
        within = any(note.start < found.start() < note.end for note in noted)
        if (found["label"] in defined and not within
                or any(a <= found.start() < b for a, b in hidden)):  # fmt: skip
            continue
        for index in range(found.start("label"), found.end("label")):
            if markdown[index].isdigit():
                shown[index] = markdown[index]
    # A YAML block pandoc reads as metadata wherever it stands, which the body does not print.
    for start, end in metadata_blocks(markdown):
        for index in range(start, end):
            shown[index] = " "
    if citeproc:
        from manuscript_guard.zotero.citations import NARRATIVE, bracketed

        # Pandoc's citation group: each of its items, apart at `;`, names a key. A bracket
        # with an item that names none is text, and a key in it a narrative citation
        # (measured, round 2 of step 11).
        spans = [found.span() for found in bracketed(markdown)
                 if all(_KEYED.search(item) for item in found["body"].split(";"))]  # fmt: skip
        for found in NARRATIVE.finditer(markdown):
            # `@key [p. 33]`: pandoc takes the brackets after a narrative key as its locator.
            after = _LOCATOR.match(markdown, found.end())
            spans.append((found.start(), after.end() if after else found.end()))
        for start, end in spans:
            for index in range(start, end):
                shown[index] = " "
    for found in _FIGURE.finditer(markdown):
        for index in range(found.start("alt"), found.end("alt")):
            shown[index] = " "
    for start in list_items(markdown):
        marker = _MARKER.match(markdown, start)
        if marker is not None:
            for index in range(marker.start("marker"), marker.end("marker")):
                shown[index] = " "
    placed: dict[int, list[tuple[str, int]]] = {}
    # A note nothing marks pandoc does not print, and its digits go with it (round 2).
    for note in noted:
        digits = [(shown[index], index) for index in range(note.start, note.end)
                  if shown[index].isdigit()]  # fmt: skip
        # Pandoc writes the note at each of its marks (round 1 of step 11).
        for reference in note.references:
            placed.setdefault(reference, []).extend(digits)
        for index in range(note.start, note.end):
            shown[index] = " "
    out: list[tuple[str, int]] = []
    for index, character in enumerate(shown):
        out.extend(placed.get(index, ()))
        if character.isdigit():
            out.append((character, index))
    return out


_Digits = list[tuple[str, int]]


def addresses(body: str, reading) -> list[tuple[int, int]]:
    """Where each address or DOI pandoc writes as text stands in `body`, which the Markdown
    mask blanks (round 1 of step 11). A character pandoc writes as a command is part of it,
    `\\textasciitilde smith` and `a\\_b`, with the space or the `{}` that ends the command's
    name; any other command ends it, `\\footnote{` after one (rounds 2 and 3)."""
    from manuscript_guard.text.latex.mask import NUL
    from manuscript_guard.text.masking import _URL

    view = list(re.sub(f"{NUL}{{2,}}", lambda run: " " * len(run.group()), reading.masked))
    for found in _PRINTED_SIGN.finditer(body):
        for index in range(found.start(), found.end()):
            view[index] = "x"
    return [found.span() for found in _URL.finditer("".join(view))]


def _latex_units(body: str, reading, *, citeproc: bool) -> list[tuple[str, _Digits, _Digits]]:
    """The digits the LaTeX reader keeps, each with where it stands, in order, as runs of text
    and tables: a table's caption apart from its rows, its repeated header and, under
    citeproc, the citations and the reference list passed over."""
    from manuscript_guard.text.latex.mask import NUL

    shown = list(reading.masked.replace(NUL, " "))
    for start, end in addresses(body, reading):
        for index in range(start, end):
            shown[index] = " "
    skipped = [found.span() for found in _REFERENCES.finditer(body)] if citeproc else []
    if citeproc:
        for found in _CITEPROC.finditer(body):
            end = _group_end(body, found.end() - 1)
            skipped.append((found.start(), _group_end(body, end) if end < len(body) else end))
    for start, end in skipped:
        for index in range(start, min(end, len(shown))):
            shown[index] = " "

    def digits(start: int, end: int) -> _Digits:
        return [(shown[index], index) for index in range(start, min(end, len(shown)))
                if shown[index].isdigit()]  # fmt: skip

    units: list[tuple[str, _Digits, _Digits]] = []
    at = 0
    for start, end in sorted(reading.tables):
        if start < at:
            continue
        units.append(("text", digits(at, start), []))
        for found in _REPEATED.finditer(body, start, end):
            for index in range(found.start("head"), found.end("head")):
                shown[index] = " "
        caption = _CAPTION.search(body, start, end)
        if caption is None:
            units.append(("text", digits(start, end), []))
        else:
            close = _group_end(body, caption.end() - 1)
            units.append(("table", digits(caption.start(), close),
                          digits(start, caption.start()) + digits(close, end)))  # fmt: skip
        at = end
    units.append(("text", digits(at, len(shown)), []))
    return units


def _group_end(text: str, opened: int) -> int:
    """Past the brace group that opens at `opened`."""
    depth = 0
    for at in range(opened, len(text)):
        if text[at] == "\\":
            continue
        if text[at] == "{" and text[at - 1 : at] != "\\":
            depth += 1
        elif text[at] == "}" and text[at - 1 : at] != "\\":
            depth -= 1
            if depth == 0:
                return at + 1
    return len(text)
