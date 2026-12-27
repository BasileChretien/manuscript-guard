# LaTeX manuscripts

A manuscript can be written in LaTeX instead of Markdown. The gates read it as they read a
Markdown one: each number is bound, cited or a convention, and the check says where one is
not. A few commands do not read LaTeX yet ("Not yet for LaTeX" below). This page says what
changes. The design, and every known limit, is in [DESIGN.md](../DESIGN.md), under "LaTeX
manuscripts".

## Starting

```bash
manuscript-guard init my-paper --title "Working title" --latex
```

This writes `manuscript/main.tex`, which declares its class and loads `mgvalues`, and
`manuscript/mgvalues.sty` beside it. A manuscript is LaTeX when `manuscript/main.tex`
declares a class and there is no `main.md` beside it, which `check` fails (`two-formats`). It
is one format or the other: `init --latex` makes nothing where
`manuscript/` holds Markdown, and `check` fails a Markdown file in a LaTeX manuscript
(`other-format-file`). A supplement is `manuscript/supplementary/main.tex`, a document of
its own.

A paper already written goes in `manuscript/` as it is, the file that holds `\documentclass`
named `main.tex`, with its class, style and picture files where they were. Its citations
are checked against the library, `literature/references.bib`, which `build` puts beside the
entry file as `references.bib` and compiles with. Bring the paper's `.bib` into it, through
Zotero and `sync-bib` or by copying the file there, and have the document name it,
`\bibliography{references}`. Then run `check`: a refusal names a line the reader cannot
read exactly ("What the reader reads" below). `lookup` asks the registries about each
reference the `.tex` files cite, the keys G7 reads, by the DOI or PMID of its entry in the
library. An entry with neither is searched for by its title, unless `paper.yaml` lists it
under `lookup: not_indexed`, its title cannot be searched for (none, too few words, or
mostly in another script than Latin), or its DOI or PMID is malformed; `lookup` says which.
A part the reader refuses hides the citations after it, so `lookup` refuses the paper until
it is put right, as `sync-bib` does, wherever the part stands, the supplement included.

A `.tex` file that the class or a package you load inputs, such as a list of journals a
journal's class keeps in its own folder, is the class's: `check` does not read it. One that
a class or a package inputs only inside a command's definition, as
`\newcommand{\abstracttext}{\input{abstract}}` does, is printed where the paper uses the
command, and is read. A `.tex` file that nothing inputs is read as main text and warned of
(`tex-not-input`). One input past where `check` stopped reading the file that inputs it, or
only inside a block `check` skipped, is read as main text too, and named once in that
refusal's finding rather than warned of on its own. It is still warned of on its own where a command builds its path
(`\input{\dir/methods}`), where a skipped block inputs it without braces or by `\import` or
`\subimport`, where the file that inputs it was itself input only inside a skipped block,
and where the file that inputs it was itself reached past a stop and stopped before that
`\input`. A picture in the `standalone` class that the paper places with
`\includestandalone`, and a part in the `subfiles` class that it places with `\subfile`, are
read where the command stands, under its heading and inside its float, past their own
preamble; one the paper places nowhere is read as main text and warned of. The submission
folder writes such a picture's body where the command stood, without the command's width or
scale. One that
is a document of its own, with its own `\begin{document}`, is never read as part of the main
text: `check` fails it (`tex-second-document`). If it is the supplement, make it
`manuscript/supplementary/main.tex`, with its paths to pictures written from that folder;
if it is not, move it out of `manuscript/` or into a folder whose name starts with `_`.

A file named on another computer, as `\usepackage{//computer/share/macros}` names one, fails
`check` whatever the command (`tex-file-on-another-computer`), and no build starts TeX on it, with
`--skip-checks` too: on Windows opening it signs you in to that computer. Copy the file beside the
manuscript and name it there. To say in the text where a file is, write its name in `\texttt{}` or
`\url{}`. A name that TeX puts together from parts is not seen, nor is a font given by its file's
name in brackets ([Known gaps](design/known-gaps.md)).

## Bindings

| Markdown | LaTeX |
|---|---|
| `{{results.key}}`, `{{lit.key}}` | `\mg{results.key}`, `\mg{lit.key}` |
| `{{table.key}}` | `\mg{table.key}`, inside the float you caption |
| `{{figure.key}}` | `\mg[width=\linewidth]{figure.key}`, the options `\includegraphics`'s |
| `{{method.step}}` | `\mg{method.step}`, which prints nothing |
| `{{statement.ai_use}}` | `\mg{statement.ai_use}`, the AI-use statement the records make, with its citation as `\cite{manuscript-guard}`: add the entry `manuscript-guard cite --format bibtex` prints to `references.bib` |

Put each table and figure in a float with a `\caption` and a `\label`: LaTeX numbers it by
its caption, and a `\mg{table.key}` outside a float is a table it does not number. G4 holds
the journal's limits on tables and figures to the displays the captions number, so a figure
placed with `\includegraphics` and captioned counts as one bound with `\mg`. Point at
one with `\ref` to its label, or type "Table 2": G2 holds a typed pointer to what the
document's captions number, and the main text's tables and figures to the order ICMJE asks
for, a `\ref` counting as a citation. A range, `Figures~\ref{a}--\ref{b}` with any dash,
`Figures~\ref{a} to~\ref{b}`, or cleveref's `\crefrange{a}{b}`, cites every figure from a
to b, as "Figures 2-4" and "Figures 2 to 4" do; after "Figure", "to" joins nothing, as in
"Figure 2 to 4", and the two cite their ends only. The floats of a `subfigures` or a
`subtables` (the subfloat package's) of its kind are one figure or table, Figure 3a and 3b,
in the group's file or each in a file it inputs, and a `\ref` to the label after `\begin` or
to one of the floats' cites it; a table in a `subfigures` is numbered as any table. A table or figure in the appendix, after `\appendix`
or IEEEtran's `\appendices`, or in an `appendices` or `appendix` environment, is the
supplement's, and so is one under a heading whose title names a supplement ("Supplementary
material", "Appendix A", "Supporting information", "Additional file 1") up to the next
heading of its level or the reference list. It is held neither to that order nor to being
cited, and a pointer typed to it is still held to its place among the document's. A heading
that only uses the word, "Supplementary analyses", holds the main text's tables. A figure's legend is its caption, and G4 holds it to the journal's limit on a
legend's words.

A figure placed with `\includegraphics` is reviewed, described and read for its colours as
one bound with `\mg` is. `check` finds its file as graphicx does: from the entry file's
folder, then from each folder `\graphicspath` names, and a name written with no extension
with each extension pdfTeX tries, `.pdf` before `.png`; one in a command's definition is
not read, even where the command is used. A figure is known by its path from
the project's root, `manuscript/figs/chart.pdf`: its review is `chart.review.yaml` beside
it (`manuscript-guard review --record-figure manuscript/figs/chart.pdf --verdict pass --by
"A. Reader"`), and its alternative text goes under `alt:` in `chart.guard.yaml` beside it. A
figure the analysis does not emit is not traced to the results: one note names each such
figure (`figure-untraced`). Rendered from a script into `figures/` and placed with
`\mg{figure.key}`, G3 reads the numbers it draws.

`manuscript-guard values` writes `mgvalues.sty` from the results. The entry file loads it
with `\usepackage{mgvalues}`, so the `.tex` compiles in any editor with the numbers in.
Commit it, and run `values` again after the analysis. `check` compares it with what `values`
would write and fails a stale one, as it fails a stale results file. Do not edit it by hand.

`manuscript-guard explain manuscript/main.tex` shows how each number of a file was
classified. `manuscript-guard bind` lists each unbound number and offers `\mg{...}` where
it reads as one published value, and `bind --apply --only manuscript/main.tex:42` writes
those of one line. A number in a siunitx command is not offered, since siunitx parses a
number and a value prints as text.

## What the reader reads

The reader reads LaTeX under TeX's default category codes, one pass per file, through the
include tree that `\input`, `\include`, the import package's `\import` and `\subimport`,
`\subfile` and `\includestandalone` make; in the preamble, TeX's `\input macros` without
braces is followed too. What it cannot read exactly, it refuses, naming the line. A conditional in the body
and `\makeatletter` in the body are refused, but skipped to their end where they keep to the
rule below. A citation command the reader does not know, one whose name holds `cite` such as
`\mycitep`, is refused: cite with `\cite` or natbib's, biblatex's, apacite's or chicago's
commands. So
is a command defined with `\def` and delimited parameters, `\def\x#1.{...}`, where the
document prints it, since what it takes there is not known: define it with `\newcommand`.
One whose parameter text holds no parameter, `\def\eg/{e.g.\@}`, takes nothing and is read,
the `/` after each use passed over. A reference list BibTeX wrote, pasted into
`thebibliography`, is read with its header, the conditionals and `\makeatletter` before
its first `\bibitem` too; G2 reads none of its numbers, as a Markdown paper's list is never
read. An accent command, `Chr\'etien`, is read as the accented letter, and a word `\-`
splits as one word. `\providecommand` of a command already defined defines
nothing. A command a package gives, siunitx's `\unit` say, is yours where you define it
and no file loads that package. A comment between a command and its argument is passed over,
as TeX passes it. An input encoding other than UTF-8 is refused, unless every file is plain
ASCII, which reads the same in all of them; `audit` reads a paper that declares latin1,
latin9, cp1252 or ansinew in that encoding. A command the
reader reads may be let to another it reads the same way, as `\let\footnote=\endnote` lets
the endnotes package's note stand for the footnote, but not between headings, citations or
cross-references, which print a level, a kind of citation or a name of their own, nor
where either is an input, an import, `\texttt` or `\mg`. A command the reader reads that your
preamble, a file it inputs or your own `.sty` defines again, `\renewcommand\section` or
`\def\eqref#1{...}`, is read there, and refused where the document uses it, since what it
prints is your definition; defined again in the body, it is refused where it stands. Three
forms are read as before: a heading restyled with LaTeX's own `\@startsection` of its name,
as arxiv.sty does; a heading defined as the CVPR and ICCV author kit defines it,
`\def\section{\@ifstar\iccvssect\iccvsect}` with each helper defined above it and handing
its argument on to that `\@startsection`, where a use with a short title in brackets,
`\section[Intro]{Introduction}`, is refused, since the kit's helper prints the bracket as
the heading; and a cross-reference defined as another of its argument among plain words, as
ICLR's `\def\eqref#1{equation~\ref{#1}}`. A
preamble's `\expandafter` that only redefines a command,
`\expandafter\def\expandafter\normalsize\expandafter{...}`, is passed over.
A journal class's front matter in the body, Elsevier's `frontmatter` with its title,
authors, addresses and keywords, or Wiley's issue and dates, is passed over as a Markdown
manuscript's YAML header is; an abstract or Elsevier's highlights in it are read. A command
of that front matter you define yourself, `\keywords` say, is read as your own. The title
page the classes write outside such an environment is passed over too: the running head's
short title in
`\title[short]{...}`, Springer's `\author*`, Elsevier's `\author{...}[orcid=...]`, its marks
and CRediT roles, and acmart's CCS concepts, `CCSXML` and `\ccsdesc`. The title itself is
read. So is the abstract, under the heading Abstract, which the `audit` compares with the
Results: the `abstract` environment, a class's `\abstract{...}`, or `\Abstract{...}`, which
LaTeXTemplates' Stylish Article defines and prints in its title, in the body or in the
preamble the class prints it from. A class or a preamble that defines `\abstract` or
`\Abstract` again has it read all the same. No other command's case is folded: `\Section`
is not `\section`, and an environment `Abstract` is no abstract.
A TikZ picture's options, coordinates and paths are passed over, as a picture's file is, with
`\tikzset` and `\tikzstyle`; the text it prints is read: a node's, a label's, a pin's, a
matrix of nodes' cells and pgfplots' axis labels and legend. So a count typed in a flow
diagram's box is unbound until you write it with `\mg`; what pgfplots computes from the
data, its tick labels, is read by no check. In a command's definition, a length in a unit
TeX sets the page in, `\def\bibhang{24pt}` or `\lower.5ex`, is layout, not a number of the
paper's; in the text, and in millimetres, centimetres, inches, `bp`, `cc` or `pc`, which a
paper uses for base pairs, cubic centimetres and parsecs, a length is a number like any
other.
Past a refusal nothing more of the file is read, so nothing it did not understand, a comment
or a command, becomes a finding; `check` fails on the refusal, and `audit` says the file was
not read past that line. Write a number the reader cannot see as a binding, or move the
construct to the preamble. Two constructs in the body have a bounded end, and are skipped to
it rather than stopping the reading: a `\makeatletter` to its `\makeatother`, and a
conditional, `\ifx`, `\if0\blind` or one `\newif` made, to its matching `\fi`, neither branch
read. Nothing in the block is read, and the file is read on past it; `check` still fails on
the block, and `audit` names the lines it skipped. The rule is kept conservative:

- A `\makeatletter` block is skipped only where everything it defines is a command whose name
  holds `@` and is not `\@` alone, by `\def`, `\edef`, `\gdef`, `\xdef`, `\let`,
  `\newcommand`, `\renewcommand` or `\providecommand` (starred forms too), and it holds no
  environment definition (`\newenvironment`, `\renewenvironment`, xparse's
  `\NewDocumentEnvironment` and its kin), no `\@namedef`, no other definer
  (`\DeclareRobustCommand`, xparse's command definers, etoolbox's `\newrobustcmd` and its
  kin, `\newif`), no `\catcode` and no conditional.
- A conditional is skipped only where it holds no definition of any kind, by any of those
  commands or `\@namedef`, no `\makeatletter`, no `\makeatother` and no `\catcode`.

Any other, and one with no end in the file, stops the reading as any refusal does: move the
definition or the `\makeatletter` to the preamble. A definition by a command the rule does
not name, `\DeclareMathOperator` say, is not looked for.

## Building and submitting

`build` compiles the PDF with latexmk, in a copy under `build/latex/`, with no shell escape
and no write outside the copy. It needs TeX Live or MiKTeX, with latexmk. The engine is the
one the journal's profile names under `latex: {engine: ...}`, pdfLaTeX otherwise. An error
is named at the manuscript's file and line, and an undefined citation or reference fails at
`--submission`. Under MiKTeX the build turns its installer off, so a package that is not
installed stops the compile and is named, rather than installed then.

BUILD's checks of the Markdown build do not run on a LaTeX manuscript, whose build is
checked by its compile.

`submit` packs the source a journal compiles, in one folder, `latex/` in the pack, where
`check --stage submission` passes, as it packs a Markdown manuscript:

- each document is one file, `manuscript.tex` and `supplementary.tex`, with its inputs
  written in, its values written in and the text of its comments taken out;
- each picture and file it reads is in the folder under its own name;
- `references.bib` holds the cited entries only, with the `.bbl` beside it.

The folder is compiled alone, in an empty folder, before it is packed, and refused if it
needs anything outside itself. The PDFs are at the pack's root. Where the journal's review
is blind, a name, an address, an ORCID iD or an institution of `authors.yaml` fails the pack
where it stands in the folder's `.tex` or `.sty` files, as LaTeX types it too, or in a PDF or
SVG picture's text; a reference list typed in `thebibliography` is passed over.

A box the journal takes as a file of its own (`file: separate`,
[journal-profiles.md](journal-profiles.md)) is cut from what is compiled and sent, and is a
document of its own: the manuscript's preamble and the box, inside the environments it is
written in (`frontmatter` for `elsarticle`'s highlights). A box that holds what its own
document cannot print as the manuscript does (a float, a picture, a citation, a
cross-reference, a reference list, a command that acts on the whole manuscript such as
`\maketitle` or `\twocolumn`, another box set apart) stops the build with a sentence naming
it. `build` gives its PDF as
`build/<id>.pdf` beside the manuscript's, and the folder holds its source as `<id>.tex`. The
manuscript's files keep the box, and `check` reads it there.

## From Markdown to LaTeX

A Markdown manuscript can be sent as LaTeX too:

```bash
manuscript-guard build --latex     # build/latex/submission/ and the PDF
manuscript-guard submit --latex    # the pack, with the source in latex/
```

Pandoc writes it, with the class and the citation package the journal's profile names. The
build then checks what pandoc wrote: the LaTeX reader must not refuse it, and the digits it
prints must be the ones the gates read in the Markdown. A difference stops the build and
names the line of each.

## Reviews and revisions

A review panel (`review --run`) is sent each document as the submission folder writes it,
from its `\begin{document}`, with no comment's text. The preamble stays on the machine, and
each name, address, ORCID iD and institution of `authors.yaml` is sent as `[withheld]` where
the body holds it, a reference list typed in `thebibliography` apart. `respond --open` keeps
that source of the round in `revision/round-N/submitted/latex/`, beside the printed copy G13
looks for a quote in and, in `sources/`, each `.tex` file with its values in and its
comments' text out, which a claim that the file was revised is held to; where the
submission folder's writer refuses the source, it says so and keeps the other two.

## Not yet for LaTeX

Every check reads a LaTeX manuscript. A check added later that reads Markdown only says so
with `not-read-in-latex`, a note before `submission` and a failure from it, so that a
manuscript only part of the checks read is never passed for submission.

These commands read Markdown only, and refuse a LaTeX manuscript with a sentence: `render`,
`reworded`, `checker`, `import` (the Word round trip), `proof`, `impact`,
`respond --open --from` a returned Word document, `review --suggestions`,
`references --comments`, and `build --annotated` and `--marked-up`, which make Word copies.
`audit` reads a `.tex` paper with the files it inputs ([audit.md](audit.md)).
