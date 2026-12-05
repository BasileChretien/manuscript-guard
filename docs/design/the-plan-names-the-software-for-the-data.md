# The plan names the software for the data

On a real disproportionality paper of VigiBase, the analysis an agent wrote did its own joins
where the CRAN package `vigicaen` holds the source's logic: finding a drug in WHODrug, the
MedDRA levels of a case definition, a suspected drug told from a concomitant one. Nothing in
the toolkit asked which software suited the data and the question; `em.software()` records a
version, not a choice. Basile, 2026-11-05: a step of the analysis-plan skill, and a check
that holds the plan's record to the scripts; no table of the packages for each source, which
a gate would enforce, since it goes stale and favours the fields its authors know.

The step, before the analysis section is fixed: look for packages written for the source and
the question (the source's documentation, CRAN, Bioconductor, PyPI, the CRAN Task Views), read
the help page of each function the analysis calls and the vignettes, with commands that need
no agent tool, use those functions for the source's own logic, and record each package, its
version and which function does which step, and what was considered and not taken. In R the
data handling is written with dplyr and its companions unless the project or the author
says otherwise (Basile, 2026-11-09: his wish, put as a default the project overrides).

**Basile's answers** (question boxes, 2026-11-09; each the recommended option):

| Question | Answer |
|---|---|
| Where the record lives | a section of `design/plan.md` headed Software (which headings count is below), frozen and dated with the plan |
| Its format | one list item per package, opening with its name in backticks; every bare name in backticks in the item is one of its names, so a package imported by another name gives that one too; the packages considered and not used under a heading of their own below, not held to the scripts; the version and the functions not checked |
| What counts as loaded | a literal load anywhere in a file of `analysis/` or `figures/`, a function's body included, outside comments and strings: `library()`, `require()`, `requireNamespace()`, `loadNamespace()`, `pkg::`, `pkg:::`; `import`, `from`, `importlib.import_module()`; the R and Python chunks of R Markdown and Quarto files; a notebook's code cells. A name computed is not read |
| What is nobody's choice | R's fourteen packages of priority "base", written in the code (the recommended ones, survival and MASS, are a choice); `sys.stdlib_module_names`; the project's own modules, a relative import; the toolkit's emitters |
| Whether it fails at submission | no: a warning at every stage from the analysis on, as G12's other findings of the plan; the package's name in backticks under Deviations stands it down |

What `check` says (`gates/software.py`, G12):

* An item none of whose names a script loads, nor `em.software()` recorded, nor is the
  language of a script read (`R`, `Python`): `planned-package-unloaded`, a warning on the
  item's line, from the analysis stage on. At the design stage no script has to exist yet.
* A package a script loads that no item names: `plan-package-unnamed`, a note at its first
  load, by the scripts in the order of their paths, whatever the stage. Its message says
  whether the plan has no Software section or lists the package among those not used.
* A name in backticks under Deviations stands down either: it is the record of a package
  dropped, or taken up after the plan was agreed.

Round 1 of #592 settled four readings. An item's first name is its package and is held to
every load; its other names count only as a package somebody chose, so `R`, `stats` or
`json` written beside it stands nothing down. A base package R attaches counts as loaded,
as an item's first name, wherever an R script is read, since `glm()` needs no
`library(stats)`. And the data dictionary's check (`gates/collection.py`) leaves the
Software section out, as it leaves out the Deviations: its names are packages and
functions, not variables.

Which headings head the section took three rounds: read too widely, "Library preparation"
or "Package of care" lost their variables to the dictionary's check, which main reads;
read too narrowly, "Software packages" was refused though the skill asks for a heading
that opens with Software. Basile, 2026-11-09 (question box, the recommended option): a
title whose first word is Software heads the section whatever follows, "Software-based"
aside, after a number in digits, a letter, Roman numerals or "Appendix B:"; packages and
libraries, which have other senses, head it only in the forms a plan uses for software,
matched whole ("R packages", "Packages used", "Libraries", "Statistical analysis software",
"Tools and software"), with a version in brackets or an attribute block at the end. A title
that only mentions software, "Statistical analysis and software", heads the analysis.

Names are compared as `em.software()` writes its keys, case and punctuation aside, so
`scikit-learn` is `scikit_learn`; a dotted name the plan gives is matched by its first part
to what Python imports, `statsmodels.api` to `statsmodels`. R is read by a tokenizer that
skips comments, reads strings, raw strings (`r"-(...)-"`) and backticked names, and passes
over a member's call (`x$library()`); `library(help = )` loads nothing, and a bare name given
to `requireNamespace()` is a variable. Python is read through `ast`, with every node walked,
so an import in a function or a `try` block counts.

The campaign: `software_plans()` in `tests/generated.py` puts every way of loading and every
place a name is written without loading anything into each example, once for a package the
plan names and once for one it does not; `tests/test_properties.py` holds what is said, line
for line, against twenty-seven broken rules, each failing under a dozen seeds. The limits are in
Known gaps.

## Each package used is named in the Methods, and cited there

The plan's Software section and the scripts are not what a reader of the paper sees. The
Methods are, and a package is credited, and its version found again, through the reference
its authors ask users to cite. Basile, 2026-11-12: each package the analysis uses is named
in the Methods, and the sentence that names it cites something.

What `check` says (`gates/software_methods.py`, G12, a check of its own since it reads the
manuscript):

* A package is used when an item of the Software section names it and a script loads it, or
  `em.software()` recorded it, as above. Base R, the standard library, the project's own
  modules, the emitters and the language itself are left out, and so is a package named in
  backticks under Deviations, which is how a package left out on purpose is said.
* `software-unnamed`: no sentence of the Methods names it. The Methods are read as G9 reads
  them: the main text's Methods section with its subsections, and the Methods of each file
  of the supplement, a LaTeX document's in its printed view.
* `software-uncited`: sentences name it and none of them carries a citation, read as G6
  reads one beside an appeal to authority (`citation_starts`): a pandoc citation, bracketed
  or narrative, a LaTeX citation command, which the printed view writes as pandoc's, and a
  number in brackets or an author and year typed in brackets.
* Both warn at every stage and never fail. One sentence that names the package and cites is
  enough, wherever it stands in the Methods. The finding stands on the item's line in the
  plan, and an uncited one quotes the first sentence that names the package.

A name is a word. In R it is matched with its case, as R loads it, with a point inside it
and a hyphen after it ("dplyr-based"). In Python it is matched in any case, since authors
write "Matplotlib" and "NumPy", with `-`, `_` and `.` taken for one another, as PyPI
compares distribution names (PEP 503), and with a module after a point (`statsmodels.api`).
A package's names are those its item gives and those the scripts load it by, so an item that
gives `scikit-learn` and `sklearn` is named by either. A sentence is cut as the claims are
(`claims.sentence_spans`), and a stretch with no prose, a list item that is only a code
span, is a sentence of its own. Comments, the keys of bindings and citation keys name
nothing. A paper whose Methods the reader does not find is not read for its packages: G4
holds a paper to its required sections.

The example's Methods name statsmodels and not pandas or matplotlib, and cite none of them:
its references are invented, and a citation of one for a package would be false. Its
Deviations name the three and say so, and `tests/test_latex_twin.py` reads the plan without
that entry, so that the twin is held to the three findings the example would give.

The campaign: `software_methods()` in `tests/generated.py` puts into each example one
package of every kind (named and cited in the main text, in each form of citation; named
only inside a longer word; named with a citation in the next sentence only; named and cited
only in the supplement's Methods; an R package and a Python one named in another case; one
named and cited only in the Results; one the Deviations name; one planned and not loaded;
one only the emitter recorded); a form of citation after "et al.", "v." and "i.e.", and one
typed after the stop, are among the forms. `tests/test_properties.py` holds what is said
against six broken rules, each failing under a dozen seeds.
