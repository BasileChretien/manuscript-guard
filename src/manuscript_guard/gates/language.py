"""G14 — the manuscript's abbreviations agree with themselves.

Whether "ROR" needs defining is a question about a journal. Whether it *was* defined, where,
how often, and whether anything used it afterwards are questions about the manuscript, and
those have answers that need no style guide. This gate asks only the second kind, which is
why it works the same in any field:

* an abbreviation used before the sentence that defines it;
* one defined twice, or defined as two different things;
* one defined and never used again, so the reader learnt it for nothing;
* one used and never defined.

The last is the one that depends on the reader. "DNA" is a word in a genetics journal and
an abbreviation in a law review, so the list of what may stand undefined is data
(`data/abbreviations.yaml`, kept short) and the project's to extend, under
`language: known_abbreviations:` in `paper.yaml`. Most of what is left undefined in a real
paper is a name, a designation or a form every reader knows (82% of those the judges read in
the corpus of 52 preprints), which no exact rule tells from a short form that needs its
definition. So the last is one question to the author for the paper (`Asked`), listing
every form at its first use, answered by defining each or listing it as known (Basile,
2026-11-16, decision 30). A question never fails and is not counted as a warning.

**Every other finding is a warning.** A definition is recognised by its shape, a long form with
the short form in brackets after it or the other way round, after a dash, an equals sign or
a colon, after "known as" and its kin, or in a LaTeX citation's note (`_definitions`), and
the long form is matched to the short one letter by letter (Schwartz and Hearst, 2003).
That reading is good and not exact: a name in capitals is not an abbreviation, and a
definition written as a sentence of another shape ("ROR stands for") is not seen. A check
that can be wrong may advise; it may not stop a build.

Three texts are read apart, because each is read apart. The abstract is indexed and read
without the paper, so what it uses it must define. The main text does not inherit from the
abstract, nor does an abstract from another one printed beside it. The supplement is read
after the paper, so it inherits the main text's definitions and is otherwise held to its
own. The title page that opens either is not read for abbreviations at all
(`text/title_page.py`): its units and institutions need no defining. And a table or a figure
stands alone (Basile, 2026-11-21): what its caption, legend or note defines covers its own
uses, wherever they stand in it (`gates/displays.py`), and a meaning there other than the
text's is a question, not a warning (2026-11-22).

The gate has three more readings: of the terms the paper keeps to, in
`gates/vocabulary.py`, of its spelling, in `gates/spelling.py`, and of its notation, in
`gates/notation.py`. They take the files read here, so the manuscript is masked once,
and `check_language` gives all four, and says where the prose is in a script none of
them reads (`gates/scripts.py`).
"""

from __future__ import annotations

import re
import unicodedata
from bisect import bisect_left, bisect_right
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING

from manuscript_guard.contracts._schema import read_text
from manuscript_guard.contracts.dictionary import load_dictionary
from manuscript_guard.contracts.project import PAPER_FILE, Project
from manuscript_guard.contracts.results import Results, load_results
from manuscript_guard.corrections import Edit
from manuscript_guard.findings import INFO, WARN, Finding, Question, Report
from manuscript_guard.gates import abstracts, glossary, organisations
from manuscript_guard.gates.code_names import Names, Prose, judge_code_names
from manuscript_guard.gates.displays import latex_displays, markdown_displays
from manuscript_guard.gates.notation import judge_notation, notation_edits
from manuscript_guard.gates.numbers import is_supplementary, printed_order, source_files
from manuscript_guard.gates.scripts import judge_scripts
from manuscript_guard.gates.spelling import judge_spelling, opens_a_sentence, spelling_edits
from manuscript_guard.gates.vocabulary import (
    Passage,
    capitals_together,
    context,
    how_often,
    judge_vocabulary,
)
from manuscript_guard.keys import NONE, Keyed
from manuscript_guard.keys import placed as placed_in
from manuscript_guard.paths import SHIPPED_RECIPES
from manuscript_guard.policy import DRAFTING
from manuscript_guard.said import Said, say, with_said
from manuscript_guard.shipped import shipped_yaml
from manuscript_guard.text.attributes import span_markup, strip_attributes
from manuscript_guard.text.blocks import Heading, find_headings
from manuscript_guard.text.inline import (
    code_spans,
    equation_spans,
    escaped_at,
    hidden_definitions,
    holds_a_reference,
    link_labels,
    link_text_spans,
)
from manuscript_guard.text.masking import (
    NUL,
    front_matter_end,
    front_matter_title,
    kept_breaks,
    mask,
)
from manuscript_guard.text.placeholders import VALUE_NAMESPACES
from manuscript_guard.text.reference_lists import unmarked_reference_lists
from manuscript_guard.text.section_names import (
    names_highlights,
    names_other_abstract,
    names_statement,
    section_name_alone,
)
from manuscript_guard.text.section_names import plain as plain_title
from manuscript_guard.text.sections import Section
from manuscript_guard.text.tables import table_lines
from manuscript_guard.text.title_page import opening, title_page_end

if TYPE_CHECKING:
    from manuscript_guard.text.latex.structure import Source

GATE = "G14"
DATA = Path(__file__).parent.parent / "data"

ABSTRACT = "abstract"
BODY = "main text"
SUPPLEMENT = "supplement"
#: Each scope as a key names its part (`keys`).
_PART = {ABSTRACT: "abstract", BODY: "main", SUPPLEMENT: "supplement"}

#: A short form is at most this long. Schwartz and Hearst use ten; study and guideline
#: names (`READUS-PV`, `SARS-CoV-2`) run a little longer.
LONGEST = 15

# A word, with the hyphens that join its parts, and the stops a letter follows: `L.AS`, a
# short form with a stop inside it, and `ROR.The`, two sentences typed on with no space,
# which `_forms` splits again. A stop before a digit joins nothing, a superscript or a
# subscript one among them, so "GDPR.12" and "GDPR.¹²", a reference number typed on, are
# GDPR, and "BA.1" and "1.5" read as before (round 1 of #612); and so does one before "A"
# or "I" alone, the word a sentence typed on opens with, "the ICU.A total" (round 2).
# Unicode letters and digits, no underscore. A stop at its end is not in it.
_RAISED_OR_LOWERED = (
    r"[\N{SUPERSCRIPT ONE}\N{SUPERSCRIPT TWO}\N{SUPERSCRIPT THREE}"
    r"\N{SUPERSCRIPT ZERO}-\N{LATIN SUBSCRIPT SMALL LETTER T}]"
)
_PARTS = (rf"[^\W_]+(?:-[^\W_]+|\.(?=[^\W\d_])(?!{_RAISED_OR_LOWERED}|[AI](?![^\W_]))"
          r"[^\W_]+)*")  # fmt: skip
_WORD = re.compile(_PARTS)
#: What joins two parts of a word.
_JOINS = re.compile(r"[-.]")
# One level of brackets, not running on for ever: an unclosed "(" must not pair with a ")"
# three paragraphs later.
_PAREN = re.compile(r"\(([^()]{1,300})\)")
# The form a journal uses inside a parenthesis: "(hazard ratio [HR], 0.75)". A citation is
# not read as one, since `mask` has taken its key and left no word in the bracket. Nor is a
# link's text, whichever shape the link takes, `[ROR](https://...)`, `[ROR][ref]`, `[ROR][]`
# or `[ROR]` where the file defines the label: pandoc prints no brackets round it, so "A
# link defines nothing" (Basile, 2026-11-28; docx-meta-2 of the real-paper corpus), and its
# brackets are taken out before this is looked for (`_unlinked`). Its text is still a use.
# Nor is a span's text, `[HR]{.mark}`, whose brackets pandoc does not print either: "Span
# defines nothing" (Basile, 2026-11-28; 6 definitions of the real-paper corpus), and its
# markup is taken out too (`_unspanned`).
_SQUARE = re.compile(r"\[([^\[\]]{1,300})\]")
#: A link's markup before its target, which pandoc does not print: no long form holds it
#: (Basile, 2026-11-28). A reference's, `][label]`, only where the file defines the label
#: (`holds_a_reference`): `[1][2]` with no label 2 is printed as typed (round 1 of the review).
_LINK_MARKUP = re.compile(r"\]\(")
#: The label a reference link gives after its text, the `[ref]` of `[ROR][ref]`, or none.
_LABEL_AFTER = re.compile(r"\[[^\[\]\n]*\]")
# A count written as pandoc writes a subscript: the 2 of `CO~2~`.
_SUBSCRIPT = re.compile(r"~(\d{1,2})~")
_BLANK_LINE = re.compile(r"\n[ \t\r]*\n")
_QUOTES = (
    "*_\"'"
    "\N{LEFT DOUBLE QUOTATION MARK}\N{RIGHT DOUBLE QUOTATION MARK}"
    "\N{LEFT SINGLE QUOTATION MARK}\N{RIGHT SINGLE QUOTATION MARK}"
)
#: What may cling to either end of a long form and is no part of it.
_EDGES = _QUOTES + ".,;:()[]"
# The short form opening a bracket: alone, or before a separator ("ROR; 95% CI ...", "ROR:
# 3.84", read by its letters like any other). One followed by an equals sign or a number
# gives a statistic and defines nothing: "a higher risk (HR 1.32, 95% CI ...)" is no
# definition of HR, though "higher risk" begins with its letters.
_OPENS_WITH = re.compile(
    rf"[\s{re.escape(_QUOTES)}]*(?P<short>{_PARTS})[\s{re.escape(_QUOTES)}]*"
    r"(?:$|[;,:])"
)
# The short form opening a bracket before one more word or a whole number, and nothing
# else: "changing-look AGNs (CL AGNs)", "the Achieving a Better Life Experience Act (ABLE
# Act)", "the Electronic Supplementary Material (ESM 1)" (decision 29, the author,
# 2026-11-16; three preprints of the real-paper corpus). A separator may end it where
# nothing but space follows, as a citation the mask has blanked leaves pandoc's "[SDSS
# DR15; @york2000]" and as a LaTeX citation's note is, `\\citep[SDSS DR15;][]{key}`. More
# after it is a sentence's, "Wortmannin (PI3K inhibitor, 2180)", and a statistic is none:
# "(HR 1.32, 95% CI ...)", "(MDD 40 mg)". One line break between them is a space, as a PDF
# wraps "(CL\nAGNs)" (round 1 of #698). `_BEFORE_A_CITATION` is the short form and its word
# before a separator, where an author-year citation typed as text follows it.
_SHORT_AND_WORD = (
    rf"[\s{re.escape(_QUOTES)}]*(?P<short>{_PARTS})[{re.escape(_QUOTES)}]*"
    rf"(?=\s)[ \t\N{{NO-BREAK SPACE}}]*(?:\r?\n[ \t\N{{NO-BREAK SPACE}}]*)?[{re.escape(_QUOTES)}]*"
    rf"(?:(?=[^\W_]*[^\W\d_]){_PARTS}|\d+)[\s{re.escape(_QUOTES)}]*"
)
_OPENS_BEFORE = re.compile(rf"{_SHORT_AND_WORD}(?:[;,]\s*)?$")
_BEFORE_A_CITATION = re.compile(rf"{_SHORT_AND_WORD};")
# A bracket that lists short forms and nothing else, "(CAP, CAP-T, CAP-TV, CAP-PD)" (an
# education preprint of the real-paper corpus): each is read against the words before
# the bracket, as one alone is.
_LISTED = re.compile(
    rf"[\s{re.escape(_QUOTES)}]*{_PARTS}[\s{re.escape(_QUOTES)}]*"
    rf"(?:[;,][\s{re.escape(_QUOTES)}]*{_PARTS}[\s{re.escape(_QUOTES)}]*)+$"
)
_LISTED_ITEM = re.compile(_PARTS)
# The short form closing a bracket after a semicolon or a comma, its long form before the
# separator: "(i.e. time to task failure; TTF)" (an exercise physiology preprint of the
# real-paper corpus), "[that is, the hazard ratio, HR]". The last separator is the one.
_CLOSES_WITH = re.compile(
    rf"(?P<before>.*)[;,][\s{re.escape(_QUOTES)}]*(?P<short>{_PARTS})[\s{re.escape(_QUOTES)}]*$",
    re.DOTALL,
)
# A short form after a dash with a space on either side, its long form before the dash:
# "Basic Income Support for Sustainability - BISS", "Basic Payment Scheme \N{EN DASH} BPS"
# (an agricultural-policy preprint of the real-paper corpus), a hyphen, an en dash or an em
# dash, or "--" and "---", which pandoc prints as those; a no-break space is a space. The
# whole word, not a part of `BPS-based`. Only a short form that ends its clause defines
# (`_ends_its_clause`; the author, 2026-11-12, in place of the exceptions of #623).
_DASH_SPACE = r"[ \t\N{NO-BREAK SPACE}]"
_DASH = r"(?:---?|[-\N{EN DASH}\N{EM DASH}])"
_DASHED = re.compile(
    rf"(?<=\S){_DASH_SPACE}+{_DASH}{_DASH_SPACE}+(?P<short>{_PARTS})(?![^\W_]|-[^\W_])"
)
#: Spaces of any kind on one line, and the same across at most one line break.
_LINE_GAP = r"[ \t\r\N{NO-BREAK SPACE}]*"
_ONE_BREAK = rf"{_LINE_GAP}(?:\n{_LINE_GAP})?"
#: A closing quote or emphasis mark, part of the short form's typing.
_MARKS = rf"[{re.escape(_QUOTES)}]*"
#: A citation, which is no more words of the sentence: a bracket the mask has blanked,
#: `[@key]` and `[@a; @b]`, one of numbers, "[12]", "[1, 3-5]", and a superscript number,
#: "^12^". LaTeX's `~\cite{key}` is blanked whole, so spaces pass over it.
_CITED = (rf"(?:{_ONE_BREAK}(?:\[[\s\d,;\-\N{{EN DASH}}\N{{EM DASH}}]*\]"
          rf"|\^[\d,\-\N{{EN DASH}}]+\^))*")  # fmt: skip
# What follows a short form that ends its clause, a closing mark and a citation between
# them allowed: a stop, a semicolon, a closing bracket of either kind or a table cell's bar,
# a comma or a colon and a word, a closing spaced dash and a word, a hard line break (a
# backslash or two spaces before the line's end, as pandoc reads them, and as LaTeX's `\\`
# is left), or the end of the paragraph or of the text. A single line break inside a
# paragraph is read as a space. "Basic Payment Scheme - BPS, which pays farmers", "... - BPS
# [@ec2013]." and "the Scheme - BPS - replaced it" define; a statistic goes on past its
# short form, "older people - OR [95% CI ...] 1.52", "- OR of 1.52", "- OR, 1.52", "- OR -
# 1.52", and defines nothing. A stop before a digit is a decimal point. What this misses is
# in DESIGN.md's Known gaps.
_CLAUSE_ENDS = re.compile(
    rf"{_MARKS}{_CITED}"
    rf"(?:{_ONE_BREAK}(?:\.(?!\d)|[;)\]|]|[,:]{_ONE_BREAK}{_MARKS}[^\W\d_])"
    rf"|{_DASH_SPACE}+{_DASH}{_DASH_SPACE}{_ONE_BREAK}{_MARKS}[^\W\d_]"
    rf"|(?:{_DASH_SPACE}*\\| {{2,}})\r?\n"
    rf"|{_LINE_GAP}(?:\Z|\n{_LINE_GAP}(?:\n|\Z)))"
)
#: A binding that prints a value, as typed: a namespace of `VALUE_NAMESPACES`, `{{results.or}}`
#: or `{{lit.key}}`, and LaTeX's `\mg{results.or}`, its optional argument allowed. An anchor,
#: `{{method.step}}`, prints nothing, and a pointer, `{{ref.table.key}}`, prints "Table 2":
#: neither is a value.
_VALUE_BINDING = "(?:" + "|".join(VALUE_NAMESPACES) + r")\."
#: Spaces as typed, a LaTeX tie among them, which the mask reads as a space, on one line and
#: across at most one line break.
_TYPED_GAP = r"[ \t\r~\N{NO-BREAK SPACE}]*"
_TYPED_BREAK = rf"{_TYPED_GAP}(?:\n{_TYPED_GAP})?"
#: A value bound to the results after the short form, after spaces, a colon, a comma or a
#: closing dash. The mask blanks it, and a binding is where a number would be, so the short
#: form gives a statistic: "- OR {{results.or}}." defines nothing, as "- OR 1.52." does not
#: (round 2 of #643).
_BOUND = re.compile(
    rf"{_MARKS}(?:{_TYPED_GAP}(?:[:,]|{_DASH}))?{_TYPED_BREAK}"
    rf"(?:\{{\{{\s*|\\mg(?![A-Za-z])\s*(?:\[[^\]\n]*\]\s*)?\{{\s*){_VALUE_BINDING}"
)
#: A short form, then an equals sign or a colon, then its long form, which runs to a
#: separator, a stop, a bracket, a table cell's bar or the paragraph's end: a table's note,
#: "ESR= erythrocyte sedimentation rate; BDI = Beck Depression Inventory", "EA/NEA =
#: effect/non-effect allele" (decision 29; three preprints of the real-paper corpus), or a
#: sentence's. Several short forms a slash joins are paired with the parts of the long
#: form's word a slash joins (`_paired`). Nothing that joins a word stands before it, so
#: `p_exp = ...` names no `exp`. The long form ends at its line's end too: running on, it
#: took the next line's words, "ESR = erythrocyte sedimentation rate" over "Values are
#: medians", and a PDF's note stands a line to a pair (round 1 of #698). It is looked ahead
#: to, so that a pair after a label, "Countries: CM: Cameroon", is read as well as the label.
_PAIRED = re.compile(
    rf"(?<![\w/.\-])(?P<shorts>{_PARTS}(?:/{_PARTS})*)[ \t\N{{NO-BREAK SPACE}}]*(?P<sign>[=:])"
    r"(?=[ \t\N{NO-BREAK SPACE}]*(?P<long>[^;,.=:|()\[\]\r\n\x00]{1,300}))"
)
#: A comma pair, "HCQ, hydroxychloroquine", as a note's list of abbreviations gives it: a short
#: form, a comma and its long form, ended by a semicolon or a stop or by its paragraph's end. The
#: long form is matched on into the next line of its paragraph, but not into a line that opens a
#: new block (`_NEW_BLOCK`), so that the run is read on past it; such a pair defines nothing
#: (`_COMMA_PAIR_WRAPS`). It holds no comma, sign, bracket or cell's bar (Basile, 2026-12-16,
#: "Label or run"; `_comma_pairs`).
_COMMA_PAIR = re.compile(
    rf"(?P<short>{_PARTS}),[ \t\N{{NO-BREAK SPACE}}]+(?P<long>[^;,.=:|()\[\]\r\n\x00]+"
    r"(?:\r?\n(?![ \t]*(?:\r?\n|\Z))(?![ \t>]*(?:[-*+][ \t]|\d{1,9}[.)][ \t]|\\item(?![A-Za-z])"
    r"|\||#))[^;,.=:|()\[\]\r\n\x00]+)*)(?P<end>[;.](?=\s|\Z)|(?=[ \t]*(?:\r?\n[ \t]*\r?\n|\Z)))"
)
#: A line break in a comma pair's long form: the pair defines nothing, as a long form after a
#: sign that runs on defines nothing (`_RUNS_ON`), since the words after the break may be the
#: next sentence's, "ICU, intensive care unit" over "Data are shown." (round 1 of #1118; Basile,
#: 2026-12-17, "Defines nothing").
_COMMA_PAIR_WRAPS = re.compile(r"\n")
#: The label a note's list opens with, "Abbreviations:", in bold or not, and what may stand
#: between it and its first pair.
_PAIRS_LABEL = re.compile(
    r"(?<![\w-])[*_]{0,3}abbreviations?[*_]{0,3}[ \t]*:[*_]{0,3}[ \t\N{NO-BREAK SPACE}]*",
    re.IGNORECASE,
)
#: Where a pair of a run may open: a line's start, or after a semicolon, a stop or a colon and
#: a space.
_PAIR_OPENS = re.compile(r"^[ \t]*|(?<=[;.:])[ \t\N{NO-BREAK SPACE}]+", re.MULTILINE)
#: What stands between two pairs of a run, after the first one's divider: spaces, and a line's
#: end that is no paragraph's.
_BETWEEN_PAIRS = re.compile(r"[ \t\N{NO-BREAK SPACE}]*(?:\r?\n(?![ \t]*(?:\r?\n|\Z))[ \t]*)?")
#: How many pairs a run with no label holds at the least.
_FEWEST_IN_A_RUN = 2
#: A long form that runs on into the next line of its paragraph, no stop or separator at its
#: line's end: "BDI = Beck Depression" over "Inventory.", which defines nothing, since a
#: wrapped long form cannot be told from a sentence after it (Basile, 2026-11-16, "Wrapped
#: note defines nothing"). A block quote's line of `>` alone is a blank one.
_RUNS_ON = re.compile(r"\r?\n(?![ \t>\N{NO-BREAK SPACE}]*(?:\r?\n|\Z))")
#: A line that opens a new block, as typed, which ends the note's line as a blank one does:
#: a list item, LaTeX's `\\item`, a table's row and a heading (round 4 of #698).
_NEW_BLOCK = re.compile(r"[ \t>]*(?:[-*+][ \t]|\d{1,9}[.)][ \t]|\\item(?![A-Za-z])|\||#)")
#: The words that name a short form after its long form, as "long form (SHORT)" does:
#: "the L/U ratio known as IRX", "recovered individuals, commonly referred to as SIR
#: models", "the survey (hereafter SDSS)" (decision 29). Not a word's end: "so-called".
_NAMED_AS = re.compile(
    r"(?<![\w-])(?:(?:commonly[ \t\N{NO-BREAK SPACE}\n]+)?referred[ \t\N{NO-BREAK SPACE}\n]+to"
    r"[ \t\N{NO-BREAK SPACE}\n]+as|known[ \t\N{NO-BREAK SPACE}\n]+as|called|hereafter,?)"
    rf"[ \t\N{{NO-BREAK SPACE}}\n]+{_MARKS}(?P<short>{_PARTS})(?![^\W_]|-[^\W_])"
)
#: A LaTeX citation with its optional arguments, natbib's and biblatex's: `\\citep[SDSS
#: DR15;][]{key}`, `\\citet[][BC03]{key}`, `\\autocite[MaNGA]{key}`. Which command cites is
#: the reader's call (`text.latex.mask._cites`).
_CITATION = re.compile(
    r"\\(?P<name>[A-Za-z]+)\*?[ \t]*\[(?P<first>[^\[\]{}\n]{0,300})\]"
    r"(?:[ \t]*\[(?P<second>[^\[\]{}\n]{0,300})\])?[ \t]*\{"
)
#: The end of a line, after a closing mark and a citation: where a list item's ends.
_LINE_ENDS = re.compile(rf"{_MARKS}{_CITED}{_LINE_GAP}(?:\n|\Z)")
#: A list item's line as typed, in a block quote or not: "- ", "* ", "1. ", "2) ", `\item`.
_LIST_ITEM = re.compile(r"[ \t]*(?:>[ \t]*)*(?:(?:[-*+]|\d{1,9}[.)])[ \t]|\\item(?![A-Za-z]))")
#: A Markdown list item's marker, by its kind: a bullet, or a number's delimiter.
_MARKER = re.compile(r"[ \t]*(?:>[ \t]*)*(?:(?P<bullet>[-*+])|\d{1,9}(?P<delimiter>[.)]))[ \t]")
#: A block quote's `>` at a line's start, each with all the spaces after it; or nothing.
_QUOTE = re.compile(r"(?:[ \t]*>[ \t]*)*")
#: How a lead-in line a list stands under ends: "The schemes were:".
_LEAD_IN = ":"
#: What opens a line that ends the item above it: a heading, LaTeX's next `\item` or the
#: list's `\end{...}`. (A list item's line and a blank line do too.)
_ENDS_AN_ITEM = re.compile(r"[ \t]{0,3}#|[ \t]*\\(?:item|end)(?![A-Za-z])")
#: How far back a list is looked for above a line with a marker, in lines.
_LIST_LOOKBACK = 200
#: The brackets a long form opens and closes, round and square: a letter of its short form
#: is not found inside one it opens (`_inside_a_bracket`).
_OPENING = "(["
_CLOSING = ")]"
# A time of day: `11:00AM`, `10:00 PM`, `7:15` at the end of a line and `AM` on the next.
# Read as words it is `11` and `00AM`, or a `PM`, which are abbreviations to the gate.
_CLOCK = re.compile(r"(?<![\d:])\d{1,2}:[0-5]\d(?::[0-5]\d)?\s?(?:AM|PM)(?![^\W_])")
# A paragraph set entirely in bold, `**TITLE PAGE**` or `__RESULTS__`: a heading typed in Word.
_BOLD = re.compile(r"\s*(\*\*|__)(?:(?!\1).)+\1\s*", re.DOTALL)
# The rule under a table's header row: a pipe table's dashes, a grid table's `=` line.
_HEADER_RULE = re.compile(
    r"\+[:+]*=[=:+]*|(?=.*\|)\|?[ \t]*:?-+:?[ \t]*(?:\|[ \t]*:?-+:?[ \t]*)*\|?"
)
# The word standing against an opening bracket: "ROR (reporting odds ratio)".
_BEFORE_PAREN = re.compile(rf"(?P<short>{_PARTS})[ \t]?$")
# An image with its caption: `![caption](target)` or `![caption][label]`, a bracket inside
# the caption allowed one deep, for a citation. Bounded throughout, so a line of `![` with
# no closing bracket is read once and not once per `![`.
_IMAGE = re.compile(
    r"!\[(?:[^\[\]]|\[[^\[\]]{0,300}\]){0,1000}\]"
    r"(?:\([^)\n]{0,1000}\)|\[[^\]\n]{0,300}\])"
)
# I to XXXIX. Longer numerals, and the letters C, D, L and M, are left to be read as
# abbreviations: CI, MI, CD and LV are valid numerals and are far more often not numerals.
_ROMAN = re.compile(r"X{0,3}(?:IX|IV|V?I{0,3})")
# A registration or accession number: letters, then five digits or more. NCT01234567,
# CRD42020123456, ISRCTN12345678, GSE12345.
_IDENTIFIER = re.compile(r"[A-Za-z]{2,}\d{5,}")
# An RRID's accession, after "RRID:", as `data/structural.yaml`'s `rrid` reads it, an
# underscore escaped as Markdown writes it or as the LaTeX reader leaves it, `_` and a NUL,
# allowed: "CVCL_0030" names a cell line, and its letters are no abbreviation and its
# underscore no name from the code. "RRID" itself needs no definition, as "DOI" does
# (`data/abbreviations.yaml`). The reading is `rrids.py`'s, copied here and in
# `data/structural.yaml`, which a masked view and a YAML rule cannot import; a test holds the
# three to one another (`tests/test_rrid_lookup.py::test_g2_g14_and_rrids_py_read_an_rrid_alike`).
# A `.` joins before a digit only; a `-` ends it before a word of four
# small letters or more with no `:`, `_` or `-` after it.
_RRID = re.compile(
    r"(?<![A-Za-z0-9_\-])RRID:(?:[^\S\n]|\n)?\x00*(?P<accession>[A-Za-z][A-Za-z0-9]*"
    r"(?:(?:\\?[_:]\x00?|\.(?=[0-9])|-(?![a-z]{4,}(?![A-Za-z0-9_:\-])))[A-Za-z0-9]+)+"
    r"|[A-Za-z]+\d[A-Za-z0-9]*)"
)
_ARTICLES = ("the ", "a ", "an ")
# A catalogue's designation: a form in square brackets with a digit straight after the
# closing one, "[KX92]30", the thirtieth source of a catalogue KX92 (an astronomy preprint of
# the real-paper corpus). Neither a definition nor a use of a short form. As typed: a bracket
# escaped as pandoc writes one from Word, `\[KX92\]30`, and one typed in LaTeX's mathematics,
# `$[$KX92$]$30`, which prints the same.
_DESIGNATION = re.compile(
    rf"(?:\\?\[|\$\[\$)(?P<form>{_PARTS})(?:\\?\]|\$\]\$)(?=[0-9])"
)
# A name whose parts underscores join, a series' or a variable's, "QMP_RATE", "IOS_QMP": no
# part of it is a use of a short form. As typed, each underscore bare or escaped, `\_`, as
# Markdown and LaTeX write it; two parts at least, each of letters and digits.
_JOINED_BY_UNDERSCORES = re.compile(r"(?<![^\W_])[^\W_]+(?:(?:\\?_)+[^\W_]+)+")

# Sections where capitals are people and institutions, not abbreviations a reader needs
# defined: initials in a contributions statement, a funder's name, a society's. Found by a
# word anywhere in the title, because publishers word these headings their own way:
# "CRediT authorship contribution statement", "Role of the funding source". The spelling
# is not read in them either: their wording is the taxonomy's and the funder's.
_QUIET = re.compile(
    r"\b(?:"
    r"contributions?|contributors?(?:hip)?"
    r"|acknowledge?ments?"
    r"|funding|grant\s+information|financial\s+(?:support|disclosures?)"
    r"|competing\s+interests?|conflicts?\s+of\s+interests?"
    r"|declarations?\s+of\s+(?:competing\s+)?interests?"
    r"|disclosures?"
    r"|author\s+statement"
    r")\b",
    re.IGNORECASE,
)
# A paragraph that opens with a statement's name in bold, as Word papers run a statement on
# from its label: "**Authors\' contributions** JMD, BC and CD designed ...", "**Funding:**
# The THERS programme ...". Its capitals are people and institutions as under a heading
# that names the statement. At the margin, as pandoc writes a Word paragraph: an indented
# line is a table's or a list's. The label is at most 80 characters with no `*` or `_` in
# it, so the match is short however the line goes on.
_RUN_IN = re.compile(r"(\*\*|__)(?=[^\s*_])(?P<label>[^*_\n]{1,80}?)\1")
# A backslash escape, as pandoc writes an apostrophe in Markdown: `Authors\' contributions`.
_ESCAPE = re.compile(r"\\(.)")
# The end of a paragraph: a blank line, a CRLF one too. And the blank lines before one,
# which open none.
_PARAGRAPH_END = re.compile(r"\n[ \t\r]*\n")
_BLANK_LINES = re.compile(r"(?:[ \t\r]*\n)*")
# A line break pandoc prints as a space, a SoftBreak: one with no more than one space or tab
# before it (pandoc 3.9). Two or more, or a backslash, make a LineBreak, which leaves the
# words before it on a line of their own.
_SOFT_BREAK = re.compile(r"[ \t]?\r?\n[ \t]*")

#: How a hyphenated word is read: `SARS-CoV-2` whole when it is a name, `ROR-based` as its
#: parts when it is not. Past this many parts only the parts are read, so a line of
#: `a-a-a-...` costs what its length is.
_JOINED_PARTS = 6

#: The symbols of the elements, and D for deuterium, which solvents are named with.
_PERIODIC_TABLE = (
    "H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga "
    "Ge As Se Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd "
    "Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra "
    "Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr Rf Db Sg Bh Hs Mt Ds Rg Cn Nh Fl Mc Lv "
    "Ts Og D"
)
_ELEMENTS = frozenset(_PERIODIC_TABLE.split())
#: The counts read as a formula's. Nobody writes a count of one, so `HSV1` and `PD1` are
#: not formulas; `C6H12O6` is one and `IC50` is not.
_SMALLEST_COUNT = 2
_LARGEST_COUNT = 12
#: The digits a count is written in. Not `str.isdigit`, which a superscript two also
#: answers and `int` then refuses.
_DIGITS = "0123456789"
#: The subscript digits, U+2080 to U+2089, as the digits they stand for: `CO₂` is `CO2`.
_SUBSCRIPTS = {0x2080 + digit: str(digit) for digit in range(10)}


@dataclass(frozen=True)
class _Mark:
    """One place an abbreviation stands. `order` is the file's place in the reading, so
    marks from several files sort as a reader meets them."""

    order: int
    offset: int
    quiet: bool = False
    #: The table or the figure whose own text it stands in, its file's path and the display's
    #: place among the file's (`_File.displays`); None in the text.
    display: tuple[str, int] | None = None

    @property
    def key(self) -> tuple[int, int]:
        return (self.order, self.offset)


@dataclass(frozen=True)
class _Use(_Mark):
    """A use of a short form; `undue` where it stands where no definition is owed, the
    title page, a statement, a keywords line or a PDF's running line (`_undue`)."""

    undue: bool = False


@dataclass(frozen=True)
class _Definition(_Mark):
    long: str = ""
    #: In a caption or a glossary: where a definition may be given again, and is not given
    #: twice by being so.
    restates: bool = False
    #: The long form read with a word a PDF broke at a line's end joined, each way of joining
    #: its breaks; none where the text was not read from a PDF or no word of it is broken
    #: there (`_rejoined`).
    rejoined: tuple[str, ...] = ()
    #: An author's in a citation's bracket (`organisations.names_an_author`) or a licence's
    #: code (`_LICENCE`), which nothing later is expected to use.
    cites: bool = False
    #: In a citation's bracket whose words hold its letters and do not name it
    #: (`organisations.names`), which gives no second meaning (`_meant`).
    unnamed: bool = False
    #: On a line a maths font read wrongly (`_File.garbled`): it defines the form for the
    #: uses after it, and nothing is asked of it there, given again or not used again.
    passed: bool = False


@dataclass
class _Scope:
    """What one separately-read text defines and uses, by short form."""

    name: str
    defined: dict[str, list[_Definition]] = field(default_factory=dict)
    used: dict[str, list[_Use]] = field(default_factory=dict)
    #: The Abstract, where no heading names it and what stands before its first line is read
    #: with it, a title page's institutions among it (`abstracts.unnamed_end`).
    unnamed: bool = False
    #: Which Abstract it is, where it is one beside the paper's own (`_Region.beside`).
    beside: str = ""

    @property
    def part(self) -> str:
        """The scope as a key names its part (`keys`): "abstract", "main", "supplement", or the
        Abstract beside the paper's own by its title, "translational abstract"."""
        return self.beside or _PART[self.name]


@lru_cache(maxsize=1)
def _shipped() -> tuple[frozenset[str], frozenset[str]]:
    """What needs no definition anywhere: the shipped list and the names of the reporting
    guidelines the toolkit knows; and the names G2 already reads as names, in lower case."""
    listed = shipped_yaml(DATA / "abbreviations.yaml")
    known = {str(entry) for entry in listed.get("known", ())}
    if SHIPPED_RECIPES.exists():
        for recipe in SHIPPED_RECIPES.glob("*.recipe.yaml"):
            name = recipe.name[: -len(".recipe.yaml")]
            # `TRIPOD-development` is a recipe; the guideline a manuscript names is TRIPOD.
            known.update((name, name.split("-")[0]))
    terms = shipped_yaml(DATA / "terms.yaml")
    return frozenset(known), frozenset(str(term).lower() for term in terms.get("terms", ()))


@dataclass(frozen=True)
class _Known:
    exact: frozenset[str]
    lowered: frozenset[str]
    #: What the author lists as known, under `language: known_abbreviations` or in `--known`:
    #: the answer to G14's question on a short form with a digit (`_holds_a_digit`).
    own: frozenset[str] = frozenset()

    def __contains__(self, form: object) -> bool:
        if not isinstance(form, str):
            return False
        return form in self.exact or form.lower() in self.lowered


def _listed(value: object) -> set[str]:
    """A setting's entries as words, read past one in the wrong shape: the schema reports
    that, and a gate that raised on it would fail a build over a warning's worth of work."""
    if not isinstance(value, (list, tuple)):
        return set()
    return {str(entry) for entry in value if isinstance(entry, (str, int, float))}


@lru_cache(maxsize=1)
def _statistical() -> frozenset[str]:
    """The statistical abbreviations a style manual lets stand undefined
    (`data/statistical_abbreviations.yaml`)."""
    listed = shipped_yaml(DATA / "statistical_abbreviations.yaml")
    return frozenset(str(entry) for entry in listed.get("exempt", ()))


def _asked(known: _Known, statistics: bool, named: frozenset[str]) -> _Known:
    """`known` with the statistical abbreviations added, unless the journal asks for them to
    be defined (`statistics`), and less those it names: what a journal asks to be defined
    is reported where it is not, whoever exempted it."""
    exact = known.exact if statistics else known.exact | _statistical()
    return _Known(exact - named, known.lowered - {name.lower() for name in named},
                  known.own - named)  # fmt: skip


def _known(project: Project) -> _Known:
    from manuscript_guard.gates.journal import abbreviations_asked

    exact, lowered = _shipped()
    listed = _Known(
        exact
        | set(project.known_abbreviations)
        | _listed(project.paper.get("reporting_guideline")),
        lowered | {term.lower() for term in _listed(project.paper.get("terms"))},
        frozenset(project.known_abbreviations),
    )
    return _asked(listed, *abbreviations_asked(project))


def _numeral(form: str) -> bool:
    return bool(form) and _ROMAN.fullmatch(form) is not None


def _formula(form: str) -> bool:
    """Is this a chemical formula: a word that reads from end to end as element symbols and
    their counts, two elements or more, with a count somewhere.

    The count is what tells a formula from an abbreviation. `CO2`, `H2SO4` and `NaHCO3` are
    formulas. `CO`, `CI` and `HCV` spell elements too, and so do `PCa`, `SCr` and `HCl`:
    with no count there is nothing to tell prostate cancer from a phosphorus-calcium
    compound, so all of those are still reported."""
    form = form.translate(_SUBSCRIPTS)
    if not any(char in _DIGITS for char in form):
        return False
    # reached[i]: the most elements that can be read up to character i, or -1.
    reached = [-1] * (len(form) + 1)
    reached[0] = 0
    for start in range(len(form)):
        if reached[start] < 0:
            continue
        for width in (2, 1):
            stop = start + width
            if stop > len(form) or form[start:stop] not in _ELEMENTS:
                continue
            while stop < len(form) and form[stop] in _DIGITS:
                stop += 1
            count = form[start + width : stop]
            if count and (
                count[0] == "0" or not _SMALLEST_COUNT <= int(count) <= _LARGEST_COUNT
            ):
                continue
            reached[stop] = max(reached[stop], reached[start] + 1)
    return reached[len(form)] >= 2


def _reads_as_abbreviation(form: str) -> bool:
    """Would a reader take this word, met with no definition, for an abbreviation?

    Two capitals side by side. Stricter than what a definition may introduce, on purpose:
    `McNemar`, `DeLong`, `NaCl` and `PhD` have two capitals and are not abbreviations
    anybody defines, and a rule that reported them would be switched off for the surnames
    alone. `HbA1c` and `mL` are missed by it and caught when the manuscript defines them.
    A numeral, a registration number and a chemical formula are not abbreviations either.
    """
    return (
        2 <= len(form) <= LONGEST
        and capitals_together(form)
        and not _numeral(form)
        and _IDENTIFIER.fullmatch(form) is None
        and not _formula(form)
    )


def _may_be_defined(form: str) -> bool:
    """Can this be the short form in a definition? Wider than `_reads_as_abbreviation`,
    because the long form beside it is the evidence: two capitals anywhere, or one that is
    not simply the capital of a word (`mL`, `pH`), or a capital with a digit (`T2`)."""
    if not 2 <= len(form) <= LONGEST or _numeral(form) or not any(c.isalpha() for c in form):
        return False
    capitals = sum(c.isupper() for c in form)
    if capitals >= 2:
        return True
    if capitals == 0:
        return False
    return not form[0].isupper() or any(c.isdigit() for c in form)


def _singular(form: str) -> str:
    """`RORs` is `ROR`; `CNS` and `mAbs` are themselves."""
    if len(form) > 2 and form.endswith("s") and (form[-2].isupper() or form[-2].isdigit()):
        return form[:-1]
    return form


def _defined_as(form: str, defined: set[str]) -> str | None:
    """The defined short form this word is a use of, its plural included: `RORs` for `ROR`,
    `mAbs` for `mAb`."""
    if form in defined:
        return form
    if form.endswith("s") and form[:-1] in defined:
        return form[:-1]
    return None


def _long_form(short: str, before: str, wider: str = "") -> str | None:
    """The long form `short` abbreviates, read from the end of `before`; None when its
    letters are not there in order. `wider`, where it is given, is the text `before` ends,
    in which a bracket the long form closes is read from where it opens (`_unmatched`).

    Schwartz and Hearst's rule (Pac Symp Biocomput 2003;8:451-62): going backwards, each
    letter or digit of the short form is found in turn, and the first must begin a word.
    A letter is not taken from inside a bracket the long form would open: where the nearest
    is, the bracket is passed over and its letters looked for before it, so the `S` of
    "Depression Scale (French version) (HADS)" is the one of "Scale". A long form that
    closes a bracket it does not open is none (`_unmatched`), and so is one that holds a
    link's `](`, which pandoc does not print: "Data4lifesciences](" before the next link's
    text (Basile, 2026-11-28; docx-meta-2 of the real-paper corpus). A reference's `][label]`
    is refused where the file defines the label (`_definitions`).
    """
    searched = before
    while True:
        matched = _letters(short, searched)
        if matched is None:
            return None
        opened = _inside_a_bracket(searched, matched)
        if opened is None:
            break
        searched = _passed_over(searched, opened)
    read = before[matched[-1] :].strip()
    found = read.strip(_EDGES).strip()
    text = wider if wider.endswith(before) else before
    if len(found) <= len(short) or _unmatched(text, len(text) - len(before) + matched[-1], short):
        return None
    if _LINK_MARKUP.search(found):
        return None
    # A short form does not define itself, nor through its plural: in "expressed as ORs
    # (OR, 95% CI)" the letters of OR are all in "ORs".
    words = {_singular(word.strip(_EDGES)).lower() for word in found.split()}
    if _singular(short).lower() in words:
        return None
    return found


#: What may follow a closing bracket inside a word: a hyphen, a hyphen proper and a
#: non-breaking hyphen.
_WORD_HYPHENS = "-\N{HYPHEN}\N{NON-BREAKING HYPHEN}"


def _unmatched(before: str, start: int, short: str) -> bool:
    """Does the long form of `short` that starts at `start` of `before`, the text before the
    short form, close a bracket it does not open?

    "20.6 mg (M1) to 21.5 mg (M2)" reads M2's letters back across the bracket of M1, to "M1)
    to 21.5 mg", which is no long form (the real-paper corpus, row 4 of window C). The first
    bracket the long form closes and does not open may be its own (`_its_own`); one after it
    is not. Brackets are counted as `_passed_over` counts them, round and square alike. What
    clings to the end is no part of the long form, so a bracket closing there closes one
    opened before it, "(mean arterial pressure) (MAP)". A bracket the long form opens and
    does not close is left to the short form's to close, as nested brackets are: "visual
    analogue scale (in mm (VAS))"."""
    read = before[start:]
    depth, closed = 0, False
    for at, char in enumerate(read[: len(read.rstrip(_EDGES + " \t\r\n"))]):
        if char in _OPENING:
            depth += 1
        elif char in _CLOSING and depth:
            depth -= 1
        elif char in _CLOSING:
            if closed or not _its_own(before, start, start + at, short):
                return True
            closed = True
    return False


def _its_own(before: str, start: int, close: int, short: str) -> bool:
    """Is the bracket that closes at `close` of `before`, opened before the long form of
    `short` that starts at `start`, the long form's own? What it holds is read from where it
    opens in the text before the short form, the words before Schwartz and Hearst's bound
    among it (`_read_back`), or from the start of `before` where it opens before that, in
    items a semicolon or a comma ends.

    It is where its first item is a part the short form opens with, "warning score (WSE) at
    1 hour (WSE1)", where WSE1 is the WSE at one hour, and "(HADS; Zigmond and Snaith, 1983)
    Anxiety subscale (HADS-A)"; not "(the WSE) at 1 hour (WSE1)". And it is where a hyphen
    follows it, the bracket part of a word, "(TdT)-mediated dUTP nick-end labeling (TUNEL)"
    and "(3-aminopropyl)-dimethyl-ethoxysilane (APDMES, ABCR GmbH)", unless an item of it is
    the short form itself, "(KO, S199AzF)-HIS tag (S199AzF)" (the real-paper corpus, row 4 of
    window C)."""
    items = [item.strip() for item in re.split(r"[;,]", before[_opened(before, start) : close])]
    if items[0] and len(items[0]) < len(short) and short.startswith(items[0]):
        return True
    after = before[close + 1 : close + 2]
    return bool(after) and after in _WORD_HYPHENS and short not in items


def _opened(before: str, start: int) -> int:
    """Where the text of the bracket open at `start` of `before` begins, just after its
    opening; 0 where it opens before `before` does."""
    depth = 0
    for at in range(start - 1, -1, -1):
        if before[at] in _CLOSING:
            depth += 1
        elif before[at] in _OPENING:
            if not depth:
                return at + 1
            depth -= 1
    return 0


def _letters(short: str, before: str) -> list[int] | None:
    """Where each letter or digit of `short` is found going back from the end of `before`,
    the nearest each time, the last letter first; None where one is not there."""
    at = len(before) - 1
    matched: list[int] = []
    for position in range(len(short) - 1, -1, -1):
        wanted = short[position].lower()
        if not wanted.isalnum():
            continue
        first = position == 0
        while at >= 0 and (
            before[at].lower() != wanted or (first and at > 0 and before[at - 1].isalnum())
        ):
            at -= 1
        if at < 0:
            return None
        matched.append(at)
        at -= 1
    return matched or None


def _inside_a_bracket(before: str, matched: list[int]) -> int | None:
    """Where a bracket opens that the long form would open and a letter of the short form is
    found inside, the outermost; None where there is none. `matched` are where its letters
    were found, the last letter first.

    "(WSE1) and 40 (12.5%) had a second WSE (WSE2)" has the `2` of WSE2 inside "(12.5%)",
    which is no part of a long form. A bracket closing one opened before the long form is,
    "warning score (WSE) at 1 hour (WSE1)", where WSE1 is the WSE at one hour, and so is a
    whole bracket none of the letters is in, "adjusted (for age) relative risk (aRR)"."""
    letters = set(matched)
    opened: list[int] = []
    for at in range(matched[-1], matched[0] + 1):
        char = before[at]
        if char in _OPENING:
            opened.append(at)
        elif char in _CLOSING and opened:
            opened.pop()
        elif opened and at in letters:
            return opened[0]
    return None


def _passed_over(before: str, opened: int) -> str:
    """`before` with the bracket that opens at `opened` blanked to its close, or to the end
    where it does not close, so that no letter is found in it."""
    depth, at = 0, opened
    while at < len(before):
        depth += (before[at] in _OPENING) - (before[at] in _CLOSING)
        if depth == 0:
            break
        at += 1
    return before[:opened] + " " * (min(at, len(before) - 1) + 1 - opened) + before[at + 1 :]


def _window(short: str) -> int:
    """How many words back a long form may start: Schwartz and Hearst's bound."""
    return min(len(short) + 5, len(short) * 2)


def _heading_span(text: str, heading: Heading) -> tuple[int, int]:
    end = text.find("\n", heading.start)
    if end != -1 and heading.setext:
        end = text.find("\n", end + 1)
    return heading.start, len(text) if end == -1 else end


def _hide(text: str, spans: Iterable[tuple[int, int]]) -> str:
    """`text` with `spans` replaced by NUL, offsets and line breaks kept."""
    chars = list(text)
    for start, end in spans:
        for index in range(start, end):
            if chars[index] != "\n":
                chars[index] = NUL
    return "".join(chars)


def _hidden(text: str) -> str:
    """`text` with everything that is not a sentence or a heading replaced by NUL, offsets
    and line breaks kept: what `mask` takes (listings, comments, bindings, citation keys,
    link targets), the front matter, inline code and equations, image captions, and link
    definitions.

    The one reading of a file both halves of the gate start from. The abbreviations are
    read in it with the headings hidden as well and every NUL made a space, which is the
    text they have always been read in. The vocabulary is read in it as it stands, so that
    a word before a listing and a word after it are not taken for neighbours."""
    return _views(text)[0]


def _views(text: str) -> tuple[str, str]:
    """`_hidden(text)`, and the text of its code spans with everything else NUL, as `mask`
    leaves them: a binding or a URL in a code span is no word of it. The code names are
    read in the second (`gates/code_names.py`). Masked once for both."""
    masked = mask(text)
    code = code_spans(masked)
    # A link's definition prints nothing, its label and its title no more than its target
    # (Basile, 2026-11-28, "Hide them").
    unread = [(0, front_matter_end(text)), *(found.span() for found in _IMAGE.finditer(text)),
              *hidden_definitions(text)]
    spans = [*code, *equation_spans(masked, code), *unread, *_rrids(masked),
             *_indented_code(text)]
    kept = "".join(
        "\n" if char == NUL and text[index] == "\n" else char
        for index, char in enumerate(masked)
    )
    return _hide(kept, spans), _set_aside(_only(masked, code), unread)


#: What indents a line of an indented code block, as pandoc's Markdown reads one.
_CODE_INDENT = re.compile(r"(?: {4}|\t)")
#: A roman numeral as pandoc's `romanNumeral` (Text.Pandoc.Parsing) reads one, in small
#: letters: thousands, then hundreds, tens and units each in their order, not empty, so "mix"
#: is one and "civil", "dim", "lil", "ic" and "xm" are none (round 3 of #841).
_PANDOC_ROMAN = r"(?=[ivxlcdm])m*(?:cm)?d?(?:cd)?c*(?:xc)?l?(?:xl)?x*(?:ix)?v?(?:iv)?i*"
#: The same in capitals, two letters at the least, a single capital being a letter's marker.
_PANDOC_ROMAN_CAPITALS = r"(?=[IVXLCDM]{2})" + _PANDOC_ROMAN[len("(?=[ivxlcdm])"):].upper()
#: A list item's first line, under which an indented paragraph is the item's and no code, its
#: marker as pandoc's fancy_lists reads one (round 2 of #841): a bullet; a number, a letter or
#: a roman numeral of one case, with a stop or a bracket after it or brackets round it, "a.",
#: "iv.", "MIX.", "A)", "(1)"; and a capital letter with a stop only before two spaces or a
#: tab, so "C. elegans" and "I. The cells" open no item, and "Mix." none. A word of roman
#: letters is a numeral's only where pandoc reads one (`_PANDOC_ROMAN`), so "dim." opens none.
_ITEM_LINE = re.compile(
    rf"[ \t]*(?:[-*+]|(?:\d{{1,9}}|[a-z]|{_PANDOC_ROMAN}|{_PANDOC_ROMAN_CAPITALS})[.)]|[A-Z]\)"
    rf"|[A-Z]\.(?= {{2}}|\t)"
    rf"|\((?:\d{{1,9}}|[a-z]|[A-Z]|{_PANDOC_ROMAN}|{_PANDOC_ROMAN.upper()})\))[ \t]+"
)
#: A footnote's definition, under which an indented paragraph is the note's.
_FOOTNOTE_LINE = re.compile(r"[ ]{0,3}\[\^[^\]\s]+\]:")
#: Where a footnote's paragraphs after its first start, as pandoc reads them: four spaces in.
_FOOTNOTE_COLUMN = 4


def _keeps_the_item(line: str) -> bool:
    """Whether an indented paragraph of a list item or a footnote, opening on `line`, keeps
    the item open for the paragraphs after it, as pandoc writes an item of three paragraphs
    or more, `-   x` over `····y` and `····z`: always."""
    return bool(line)


def _column(typed: str) -> int:
    """How far in `typed` ends, a tab taken to the next stop of four, as pandoc counts."""
    return len(typed.expandtabs(4))


def _content_column(line: str) -> int | None:
    """Where an item's or a footnote's text starts on its first `line`, which a later
    paragraph is to be indented to at the least to be its: "-   x" is 4 in, "xii. x" 5, as
    pandoc reads them (round 2 of #841); None where the line opens neither."""
    item = _ITEM_LINE.match(line)
    if item is not None:
        return _column(line[: item.end()])
    return _FOOTNOTE_COLUMN if _FOOTNOTE_LINE.match(line) else None


def _indent(line: str) -> int:
    """How far in `line`'s text starts (`_column`)."""
    return _column(line[: len(line) - len(line.lstrip(" \t"))])


def _indented_code(text: str) -> list[tuple[int, int]]:
    """Where each indented code block runs, as pandoc's Markdown reads one (`CodeBlock`): lines
    indented four spaces or a tab after a blank line, to the last such line before one that is
    neither indented nor blank. Not inside a list item, from its first line to the first
    paragraph after a blank line that is not indented, whatever its paragraphs; nor inside a
    footnote so read; nor a table's line, a multiline table's row whose first cell is empty
    among them (`text.tables.table_lines`); nor a block quote's. R pasted into a Word paper's
    appendix, "SE<-as.vector(...)", is code, and no word of it is a sentence's (Basile,
    2026-11-27; docx-psych-2; round 1 of #841)."""
    lines = text.split("\n")
    offsets, at = [], 0
    for line in lines:
        offsets.append(at)
        at += len(line) + 1
    tabled = table_lines(kept_breaks(text, mask(text)))
    spans: list[tuple[int, int]] = []
    # Where the open item's or footnote's text starts, which its paragraphs are indented to;
    # None where none is open.
    index, inside = 0, None
    while index < len(lines):
        line = lines[index]
        blank_above = index == 0 or not lines[index - 1].strip()
        if not line.strip() or not blank_above:
            index += 1
            continue
        if _CODE_INDENT.match(line):
            if inside is not None and _indent(line) >= inside:
                inside = inside if _keeps_the_item(line) else None
            elif index not in tabled and not line.lstrip().startswith(("|", "+", ">")):
                # Code under an item ends the item, as pandoc ends the list there.
                inside, stop = None, index
                while stop < len(lines) and (not lines[stop].strip()
                                             or _CODE_INDENT.match(lines[stop])):  # fmt: skip
                    stop += 1
                while stop > index and not lines[stop - 1].strip():
                    stop -= 1
                spans.append((offsets[index], offsets[stop - 1] + len(lines[stop - 1])))
                index = stop
                continue
        else:
            inside = _content_column(line)
        index += 1
    return spans


def _rrids(text: str) -> list[tuple[int, int]]:
    """Where each RRID's accession runs, which G14 does not read."""
    return [found.span("accession") for found in _RRID.finditer(text)]


def _only(text: str, spans: Iterable[tuple[int, int]]) -> str:
    """`text` with all but `spans` replaced by NUL, offsets kept."""
    chars = [NUL] * len(text)
    for start, end in spans:
        chars[start:end] = text[start:end]
    return "".join(chars)


def _set_aside(code: str, spans: Iterable[tuple[int, int]]) -> str:
    """A view of the code spans with `spans` hidden too: where G14 reads no sentence, the
    front matter, an image's caption, a LaTeX figure, the preamble and the reference list, it
    reads no code either (round 1 of #575)."""
    return _hide(code, spans) if code else code


@dataclass(frozen=True)
class _Region:
    start: int
    scope: str | None  # None: not read at all (the reference list)
    quiet: bool
    #: A statement's: under a heading that names one (`section_names.names_statement`) or
    #: in a quiet one, where no use of a short form is owed its definition (`_undue`).
    statement: bool = False
    #: Which Abstract it is, where it is one beside the paper's own: its heading's title in
    #: small letters, "translational abstract" (`section_names.names_other_abstract`).
    beside: str = ""
    #: An Abstract no heading names, whose own first line is not known (`abstracts.unnamed_end`).
    unnamed: bool = False

    @property
    def text(self) -> str | None:
        """The text read apart that this is a stretch of, as `_collect` names its scopes: each
        Abstract beside the paper's own is a text of its own, so a definition given in the
        Abstract and in its translation is given once in each (Basile, 2026-11-29)."""
        return self.beside or self.scope


def _regions(
    headings: list[Heading],
    chain: list[Section],
    *,
    supplementary: bool,
    abstract_title: str | None = None,
    lists: Iterable[tuple[int, int]] = (),
    statements: Iterable[tuple[int, int]] = (),
    keywords: Mapping[int, int] | None = None,
) -> list[_Region]:
    """Which text each stretch of a file belongs to. `chain` is the headings a reader is
    under, carried from one file of a document into the next: a file that opens without a
    heading continues the section the last one ended in. `lists` are the reference lists
    under a line that is no heading (`unmarked_reference_lists`): each is read as the list
    under `# References` is, and the text after it as the text before it. `statements` are
    the paragraphs a statement's bold label opens (`_run_in_statements`): each is quiet, as
    under a heading that names the statement, in the part of the paper it stands in.
    `keywords` gives, by where it starts, each heading that names the keywords and where its
    first paragraph ends (`_keywords_lists`): where it follows the Abstract, up to there it
    is read as the Abstract's, a list of its terms and no use in the main text (round 1 of
    #689); anywhere else it is read as any heading's section is (round 2)."""

    def here(start: int) -> _Region:
        return _region(start, chain, supplementary=supplementary, abstract_title=abstract_title)

    kept = keywords or {}
    regions = [here(0)]
    for heading in headings:
        while chain and chain[-1].level >= heading.level:
            chain.pop()
        chain.append(Section(title=heading.title, level=heading.level, body="", line=0))
        # Only after the Abstract: after a reference list or a statement the list took its
        # scope, and was not read (round 2 of #689).
        if heading.start in kept and regions[-1].scope == ABSTRACT:
            before = regions[-1]
            regions.append(replace(before, start=heading.start))
            regions.append(here(kept[heading.start]))
            continue
        regions.append(here(heading.start))
    regions = _set_apart(regions, statements,
                         lambda start, at: replace(at, start=start, quiet=True,
                                                   statement=True))  # fmt: skip
    return _set_apart(regions, lists, lambda start, _at: _Region(start, None, True))


def _set_apart(
    regions: list[_Region],
    spans: Iterable[tuple[int, int]],
    apart: Callable[[int, _Region], _Region],
) -> list[_Region]:
    """`regions` with each of `spans`, in order and apart, read as `apart` says from the
    region it opens in, and what was read before it read again after it: one pass over
    both, so that a file of many statements costs what its length is (round 1 of #596)."""
    out: list[_Region] = []
    at, current = 0, regions[0]
    for start, end in spans:
        while at < len(regions) and regions[at].start <= start:
            current = regions[at]
            if current.start < start:
                out.append(current)
            at += 1
        out.append(apart(start, current))
        while at < len(regions) and regions[at].start < end:
            current = regions[at]
            at += 1
        if at == len(regions) or regions[at].start > end:
            out.append(replace(current, start=end))
    return out + regions[at:]


#: The fewest words a paragraph standing before the Abstract has to repeat the title.
_TITLE_WORDS = 4
#: What stands around a paragraph's words as typed and is no word of them: emphasis, an
#: escape, and the marks of the comment `init --from` sets a title page aside in.
_NOT_WORDS = re.compile(r"<!--|-->|[*_\\]")


def _plain_paragraph(paragraph: str) -> str:
    """A paragraph's words as a reader sees them, in one case, for one to be compared with
    another: "**The Title: a study.**" is "the title: a study"."""
    return " ".join(_NOT_WORDS.sub(" ", paragraph).split()).strip(" .:").casefold()


#: A line that gives a title as an ATX heading: `# Title`, `# Title {.unnumbered}`.
_TITLE_LINE = re.compile(r"[ \t]*#{1,6}[ \t]+(?P<title>\S.*?)[ \t#]*\Z")


def _titles_before(typed: str) -> set[str]:
    """What may be the paper's title in `typed`, the text before its Abstract, as plain words:
    each paragraph of four words or more; each line that gives one as a heading, `# Title`,
    read without its attributes as pandoc reads it, `{.unnumbered}`; and the front matter's
    title as YAML reads it (`front_matter_title`), a block's, `title: >-` over its text, among
    them (rounds 1 and 2 of #841)."""
    found = {_plain_paragraph(each) for each in _BLANK_LINE.split(typed)}
    for line in typed.split("\n"):
        titled = _TITLE_LINE.fullmatch(line)
        if titled is not None:
            found.add(_plain_paragraph(strip_attributes(titled["title"]).rstrip(" \t#")))
    header = front_matter_title(typed)
    if header is not None:
        found.add(_plain_paragraph(header[1]))
    return {each for each in found if len(each.split()) >= _TITLE_WORDS}


def _ends_the_abstract(paragraph: str, titles: set[str], read: bool) -> bool:
    """Whether a paragraph of the Abstract, once some of its text is `read`, is the title
    again in bold: wholly in bold and one of `titles`. The title in bold as the Abstract's
    first paragraph opens it, and ends nothing (round 1 of #841)."""
    return read and bool(_BOLD.fullmatch(paragraph)) and _plain_paragraph(paragraph) in titles


def _title_again(prose: str, text: str, regions: list[_Region]) -> list[_Region]:
    """`regions` with each Abstract's ended where a paragraph wholly in bold in it repeats a
    paragraph of four words or more standing before the Abstract, the paper's title, as an
    APA manuscript opens its Introduction with the title again and no heading; the main text
    opens there (decision D6, the author, 2026-11-27; docx-educ-B1, docx-educ-C3). The title is
    read as typed, inside the comment `init --from` sets a title page aside in or not."""
    out = list(regions)
    for index, region in enumerate(regions):
        if region.scope != ABSTRACT:
            continue
        end = regions[index + 1].start if index + 1 < len(regions) else len(prose)
        before = _titles_before(text[: region.start])
        start, read = region.start, False
        for gap in (*_BLANK_LINE.finditer(prose, region.start, end), None):
            stop = end if gap is None else gap.start()
            paragraph = prose[start:stop]
            # The blanked heading leaves an empty paragraph, which is no text of the Abstract.
            if paragraph.strip():
                if _ends_the_abstract(paragraph, before, read):
                    out.insert(out.index(region) + 1,
                               _Region(start, BODY, region.quiet, region.statement))  # fmt: skip
                    break
                read = True
            if gap is not None:
                start = gap.end()
    return out


def _unnamed_abstract(regions: list[_Region], end: int | None) -> list[_Region]:
    """`regions` of a PDF's text with what stands before `end` read as its Abstract, where it
    opens on one no heading names (`abstracts.unnamed_end`); as they were where it does not."""
    if not end:
        return regions
    inside = [replace(each, scope=ABSTRACT, unnamed=True) if each.scope == BODY else each
              for each in regions if each.start < end]  # fmt: skip
    after = [each for each in regions if each.start >= end]
    if not after or after[0].start > end:
        last = [each for each in regions if each.start < end][-1]
        after.insert(0, replace(last, start=end))
    return inside + after


def _of_line(hidden: str, start: int, at: _Region) -> _Region:
    """The region an Abstract beside the paper's own opens whose title is the line at `start`;
    the supplement's and a reference list's as they were (round 1 of #875)."""
    if at.scope not in (BODY, ABSTRACT):
        return replace(at, start=start)
    return replace(at, start=start, scope=ABSTRACT, unnamed=False,
                   beside=_beside(hidden[start : abstracts.line_end(hidden, start)]))  # fmt: skip


def _run_in_statements(hidden: str, headings: list[Heading]) -> list[tuple[int, int]]:
    """Where each paragraph runs that opens with a statement's name in bold (`_RUN_IN`), as
    offsets `[start, end)`: a name `STATEMENT_TITLE` reads whole, as a heading's, and that
    `_QUIET` finds, "Authors' contributions", "Funding:", "Acknowledgements". A label that
    is the whole paragraph, "**Funding**" on its own over the statement, takes the paragraph
    after it too, up to a heading. A paragraph that only opens with such a word in bold,
    "**Contributions of this study** We ...", is the paper's own, and so is one whose bold
    word goes on into its sentence, "**Funding** of the NHS fell" (`_a_label`), and a label
    inside a paragraph. `hidden` is the file masked, a listing and a comment blanked."""
    return _labelled(hidden, headings, _names_a_statement)


def _plain_statements(hidden: str, headings: list[Heading]) -> list[tuple[int, int]]:
    """Where each paragraph runs that a statement's name in plain type opens, its colon after
    it (`_PLAIN_LABEL`), a name `_names_a_statement` takes, "Funding:", "Grant information:",
    "Acknowledgements:": as a PDF's text has every label, its bold lost. Each is quiet, as a
    bold label's paragraph is (`_run_in_statements`), so that a funder named once with its
    acronym is owed no later use (Basile, 2026-12-15, "Make it quiet"). Read for a PDF's text
    rebuilt into its paragraphs alone (`displays` given to `_file`): in a Word paper or a
    Markdown file a statement's label is bold, and in a PDF's text read line by line a
    paragraph runs from one heading to the next; there a paragraph a plain label opens only
    owes its uses no definition (`_run_in_named`)."""
    return _labelled(hidden, headings, _names_a_statement, _PLAIN_LABEL)


#: A statement's run-in label in plain type at a paragraph's start, its colon after it:
#: "Funding:", "Data Availability Statement:", as a PDF's text has every one, its bold lost.
#: A capital first, eighty characters at most, no mark of emphasis in it.
_PLAIN_LABEL = re.compile(r"(?P<label>[A-Z][^\n:*_]{0,79}:)")


def _run_in_named(hidden: str, headings: list[Heading]) -> list[tuple[int, int]]:
    """Where each paragraph runs that a bold label opens as `_run_in_statements` reads one,
    whose label names a statement (`STATEMENT_TITLE`) that `_QUIET` does not find: "**Data
    availability:**", "**Ethics approval**"; and each a label in plain type opens
    (`_PLAIN_LABEL`) that names any statement, "Funding:", "Data Availability Statement:".
    Its capitals are read as anywhere, but no use in it is owed a definition (`_undue`), as
    in a statement under a heading that names one."""
    from manuscript_guard.text.section_names import STATEMENT_TITLE

    def statement(label: str) -> bool:
        return bool(STATEMENT_TITLE.match(_ESCAPE.sub(r"\1", label).strip()))

    def named(label: str) -> bool:
        return statement(label) and not _names_a_statement(label)

    return [*_labelled(hidden, headings, named),
            *_labelled(hidden, headings, statement, _PLAIN_LABEL)]  # fmt: skip


def _labelled(
    hidden: str,
    headings: list[Heading],
    names: Callable[[str], bool],
    labels: re.Pattern[str] | None = None,
) -> list[tuple[int, int]]:
    """Where each paragraph runs that opens with a label `labels` reads, bold by default
    (`_RUN_IN`, looked up when called), that `names` takes, a label alone with the paragraph
    under it (`_run_in_statements`)."""
    labels = labels or _RUN_IN
    starts = sorted(heading.start for heading in headings)
    found: list[tuple[int, int]] = []
    position = 0
    while position < len(hidden):
        # A paragraph opens past the blank lines before it, however many there are.
        position = _BLANK_LINES.match(hidden, position).end()
        if position == len(hidden):
            break
        start, (end, position) = position, _paragraph(hidden, position)
        opening = labels.match(hidden, start)
        if opening is None:
            continue
        label, rest = opening.group("label"), hidden[opening.end() : end]
        if not (names(label) and _a_label(label, rest)):
            continue
        if _alone(rest):
            under = _under_a_label(hidden, position, starts)
            if under is not None:
                end, position = under
        found.append((start, end))
    return found


def _keywords_lists(text: str, hidden: str, headings: list[Heading]) -> dict[int, int]:
    """Each heading whose title names the keywords (`section_names.names_keywords`), by where
    it starts, with where the first paragraph under it ends, or the heading itself where a
    heading follows it first: the list of the paper's keywords, which `init --from` writes
    under such a heading where a run-in "Keywords:" ends the Abstract, and the text after it
    is the main text's (round 1 of #689)."""
    from manuscript_guard.text.section_names import names_keywords

    starts = sorted(heading.start for heading in headings)
    found: dict[int, int] = {}
    for heading in headings:
        if not names_keywords(heading.title):
            continue
        after = _heading_span(text, heading)[1]
        opened = _BLANK_LINES.match(hidden, after).end()
        end = _paragraph(hidden, opened)[0] if opened < len(hidden) else after
        following = bisect_right(starts, heading.start)
        if following < len(starts) and starts[following] < end:
            end = max(after, starts[following])
        found[heading.start] = end
    return found


#: A keywords line at a paragraph's start, the label with the keywords after it on its line:
#: "Keywords", "Key words" or "Index Terms", in bold or in italics or not, then a colon, as
#: `section_names.run_in_keywords` reads one, a dash with spaces, "KEYWORDS - ...", or an em
#: dash, as IEEE sets "Index Terms—" and a LaTeX paper "\\textit{Keywords} ---".
#: Not a word that only begins so, "Keyword-based retrieval" (round 1 of #699). The line
#: alone: a PDF's text marks no paragraph, so a list carried onto a second line is read there
#: (DESIGN.md, Known gaps).
_KEYWORDS_LINE = re.compile(
    r"[ \t\x00*_]*(?:key[ \t]?words|index[ \t]+terms)[\x00*_]*"
    r"(?:[ \t]?:|[ \t\x00]*\N{EM DASH}|[ \t\x00]+(?:-{1,3}|\N{EN DASH})[ \t])[^\n]*\S",
    re.IGNORECASE,
)


def _keywords_lines(hidden: str) -> list[tuple[int, int]]:
    """Where each keywords line runs (`_KEYWORDS_LINE`) that opens a paragraph of `hidden`,
    the file as G14 reads it with what is no prose blanked, from the paragraph's start to its
    line's end."""
    found: list[tuple[int, int]] = []
    position = 0
    while position < len(hidden):
        position = _BLANK_LINES.match(hidden, position).end()
        if position == len(hidden):
            break
        start, (_end, position) = position, _paragraph(hidden, position)
        line = _KEYWORDS_LINE.match(hidden, start)
        if line is not None:
            found.append((start, line.end()))
    return found


#: The characters a maths font's glyphs come out as where a PDF gives them other characters'
#: codes: "\u00f0" and "\u00de" for round brackets, "\u00bd" for a square one, "\u00e6"
#: and "\u00c6" for angle brackets, so "(4)" reads "\u00f04\u00de". A control character,
#: which no text prints, counts with them.
_MATHS_FONT = frozenset("\u00f0\u00de\u00bd\u00e6\u00c6")
#: How many of them a line of a PDF's text holds, at least, that G14 asks nothing of.
GARBLED_LEAST = 4


def _garbled(text: str) -> list[tuple[int, int]]:
    """Where each line of a PDF's text runs that holds `GARBLED_LEAST` or more characters a
    maths font read wrongly gives (`_MATHS_FONT`): what the readings would find in its words
    and numbers is the font's, "ja\u00e6\u00c6aj is defined", "1g", "2isv" (pdf-multi-1 of
    the real-paper corpus; Basile, 2026-12-14, "Garbled maths lines"). G14 asks nothing of
    such a line: its terms, spelling, notation and code names are not read, and a short form
    it defines or uses is read as defined there and used there, with no finding at either
    (round 1 of #1087: a definition a prose line gives beside two symbols still counts)."""
    spans, at = [], 0
    for line in text.split("\n"):
        if sum(map(_maths_character, line)) >= GARBLED_LEAST:
            spans.append((at, at + len(line)))
        at += len(line) + 1
    return spans


def _maths_character(char: str) -> bool:
    """Whether `char` is one a maths font read wrongly gives (`_MATHS_FONT`), or a control
    character, which no text prints; a tab, a line's end or a page's is none."""
    return char in _MATHS_FONT or (unicodedata.category(char) == "Cc" and not char.isspace())


def _lines_at(text: str, numbers: Iterable[int]) -> list[tuple[int, int]]:
    """Where each of the lines `numbers` of `text` runs, from 1, to its break."""
    wanted = set(numbers)
    if not wanted:
        return []
    spans, at = [], 0
    for number, line in enumerate(text.split("\n"), 1):
        if number in wanted:
            spans.append((at, at + len(line)))
        at += len(line) + 1
    return spans


def _lines_spanned(text: str, spans: Iterable[tuple[int, int]]) -> tuple[tuple[int, int], ...]:
    """Where each run of lines `(first, last)` of `text`, from 1, runs, from the first's
    start to the last's break, in order."""
    starts = [0]
    for line in text.split("\n"):
        starts.append(starts[-1] + len(line) + 1)
    return tuple(sorted((starts[first - 1], starts[last] - 1) for first, last in spans
                        if 0 < first <= last < len(starts)))  # fmt: skip


def _united(spans: Iterable[tuple[int, int]]) -> tuple[tuple[int, int], ...]:
    """`spans` in order, those that meet made one, so that none is inside another
    (`_inside`)."""
    out: list[tuple[int, int]] = []
    for start, end in sorted(span for span in spans if span[0] < span[1]):
        if out and start <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], end))
        else:
            out.append((start, end))
    return tuple(out)


def _front(
    hidden: str, headings: list[Heading], abstract_title: str | None
) -> tuple[int, bool] | None:
    """Where the paper's own text opens in a Markdown file, with whether it opens on the
    Abstract (Basile, 2026-11-16, decision 28 and "No title page there"): the first heading
    or block G14's title page reads as the paper's opening (`title_page.opening`), a heading
    that names the Abstract, "**Abstract**" in bold, "Abstract: ...", "# Introduction",
    "Background: ...", a letter's salutation. A heading that opens nothing, "#
    Acknowledgements" over a title page's thanks, is passed. Only one that names the Abstract
    makes a title page of what stands before it (`_fronts`). None where nothing in the file
    opens the paper, whether it holds a heading or not."""
    return opening(hidden, headings, abstract_title)


def _paragraph(text: str, start: int) -> tuple[int, int]:
    """Where the paragraph opening at `start` ends, and where the text after it opens."""
    stop = _PARAGRAPH_END.search(text, start)
    return (stop.start(), stop.end()) if stop else (len(text), len(text))


def _alone(rest: str) -> bool:
    """Whether a label's paragraph holds nothing after it but a colon or a stop."""
    return not rest.strip(" \t\r\n:.")


def _a_label(label: str, rest: str) -> bool:
    """Whether bold words with `rest` after them in their paragraph are a label, not the
    first words of a sentence: they end in a colon or a stop, or what follows them opens
    with one, or with no small letter. "**Funding** of the NHS fell" goes on into its
    sentence (round 1 of #596), on its line or across a line break pandoc prints as a space
    (`_SOFT_BREAK`); "**Funding** none" is read as that sentence too. A hard line break
    leaves the words on a line of their own, as a label stands."""
    soft = _SOFT_BREAK.match(rest)
    after = rest[soft.end() :] if soft else rest.lstrip(" \t")
    return label.rstrip().endswith((":", ".")) or after[:1] in (":", ".") or not (
        after[:1].islower())  # fmt: skip


def _under_a_label(text: str, start: int, headings: list[int]) -> tuple[int, int] | None:
    """The paragraph under a label that stands alone, opening at `start`: where it ends and
    where the text after it opens; None where nothing follows, or a heading does. `headings`
    are where the headings start, in order."""
    if start >= len(text):
        return None
    end, after = _paragraph(text, start)
    at = bisect_left(headings, start)
    if at < len(headings) and headings[at] < end:
        return None
    return end, after


def _names_a_statement(label: str) -> bool:
    """Whether a bold label is a statement's name whose capitals are people and institutions:
    its whole text a statement's name (`STATEMENT_TITLE`) that `_QUIET` finds. "Authors'
    contributions" and "Funding:" are; "Abbreviations" is a glossary's, and "Contributions
    of this study" the paper's own."""
    from manuscript_guard.text.section_names import STATEMENT_TITLE

    label = _ESCAPE.sub(r"\1", label).strip()
    return bool(STATEMENT_TITLE.match(label) and _QUIET.search(label))


def _region(
    start: int,
    chain: list[Section],
    *,
    supplementary: bool,
    abstract_title: str | None,
    abstract: bool = False,
    references: bool = False,
) -> _Region:
    """The text a stretch under `chain` belongs to; `abstract` and `references` where a LaTeX
    environment says so, which no heading in the chain does."""
    if references or any(section.is_references for section in chain):
        return _Region(start, None, True, True)
    quiet = any(_QUIET.search(section.title) for section in chain)
    # A paper's highlights owe no definition, as a keywords section does: a journal prints
    # them beside the Abstract and not in the text (decision D4, the author, 2026-11-27).
    statement = quiet or any(names_statement(section.title) or names_highlights(section.title)
                             for section in chain)  # fmt: skip
    if supplementary:
        return _Region(start, SUPPLEMENT, quiet, statement)
    # The deepest heading that names an Abstract says which: "## Resumen" typed under "#
    # Abstract" is the translation, and "## Results" there the Abstract's own part.
    for index in range(len(chain) - 1, -1, -1):
        section = chain[index]
        if section.names_abstract(abstract_title):
            return _Region(start, ABSTRACT, quiet, statement)
        if names_other_abstract(section.title) and not _a_part(section, chain[:index]):
            return _Region(start, ABSTRACT, quiet, statement, _beside(section.title))
    if abstract:
        return _Region(start, ABSTRACT, quiet, statement)
    return _Region(start, BODY, quiet, statement)


def _a_part(section: Section, above: list[Section]) -> bool:
    """Whether a heading that names an Abstract in English alone is a part of the section it is
    typed under, "## Generated abstract" under "# Methods": one whose whole title, in emphasis
    or not, is a section's name and names no Abstract, under which a second one may be typed.
    One in another language, "## Résumé" or "## Resumo / Abstract" typed under the last
    section, is no part of it (rounds 1 and 2 of #875)."""
    return all("abstract" in part.casefold() for part in re.split(r"[/|]", section.title)) and any(
        section_name_alone(plain_title(one.title)) is not None and not one.names_abstract(None)
        for one in above)


def _beside(title: str) -> str:
    """What an Abstract beside the paper's own is called, from its heading: "## **Résumé**"
    is the "résumé". No bar, which divides a key (`keys`)."""
    return " ".join(plain_title(title).replace("|", "/").rstrip(" .:").split()).casefold()


def _latex_regions(
    source: Source, *, supplementary: bool, abstract_title: str | None = None
) -> list[_Region]:
    """Which text each stretch of a LaTeX file belongs to: the headings in force at each
    place, as the include tree gives them, a file input after a heading under it; the
    abstract where an abstract runs, or where the file is input inside one; and no text in a
    reference list typed in `thebibliography`.

    The heading the reader gives an abstract is in force past its end until the next
    heading, so it is left out of every chain, and the abstract's own span says where it
    runs (`Reading.abstracts`)."""
    reading = source.reading
    abstract = (*reading.abstracts, *abstracts.typed(source))
    spans = (*abstract, *reading.references)
    edges = {0, *(heading.start for heading in reading.headings),
             *(end for end, _after in source.resumes),
             *(edge for span in spans for edge in span)}  # fmt: skip
    regions = []
    for start in sorted(edges):
        chain = [Section(title=heading.title, level=heading.level, body="", line=0)
                 for heading in source.chain_at(start + 1) if heading.end != -1]  # fmt: skip
        inside = "abstract" in source.environments or _within(abstract, start)
        regions.append(_region(start, chain, supplementary=supplementary,
                               abstract_title=abstract_title, abstract=inside,
                               references=_within(reading.references, start)))  # fmt: skip
    return regions


def _within(spans: Iterable[tuple[int, int]], offset: int) -> bool:
    return any(start <= offset < end for start, end in spans)


def _restates(captions: tuple, glossaries: tuple, offset: int) -> bool:
    """Whether a definition at `offset` is in a caption or a glossary, where it may restate
    one the text gives."""
    return _inside(captions, offset) or _inside(glossaries, offset)


def _in_a_glossary(file: _File, offset: int) -> bool:
    """Whether a word at `offset` is in a glossary, whose lines are not uses."""
    return _inside(file.glossaries, offset)


def _on_the_title_page(file: _File, offset: int) -> bool:
    """Whether a word at `offset` is on the title page that opens the file, which G14 does
    not read for abbreviations: nothing there needs defining, and nothing there is a use or
    a definition (`text/title_page.py`)."""
    return offset < file.title_page


def _on_title_pages(files: list[_File]) -> dict[str, set[str]]:
    """The words the files' title pages hold, whole and by their parts, by the text each
    stands in: the paper's, or the supplement's. A title typed as a heading among them,
    "# Drug safety in the PACES year" (round 2 of #654). Where one is an entry of that
    text's list of abbreviations, the title page uses it, the one use it makes (Basile,
    2026-11-12); where one is a short form that text defines and never uses, its hint says
    that the title page's use was not counted."""
    found: dict[str, set[str]] = {}
    for file in files:
        for word in _WORD.finditer(file.printed, 0, file.title_page):
            scope = file.region_at(word.start()).scope
            if scope is not None:
                found.setdefault(scope, set()).update((word.group(0),
                                                       *_JOINS.split(word.group(0))))  # fmt: skip
    return found


def _inside(spans: tuple[tuple[int, int], ...], offset: int) -> bool:
    """`_within` for spans in order and none inside another, by halving."""
    at = bisect_right(spans, (offset, float("inf"))) - 1
    return at >= 0 and spans[at][0] <= offset < spans[at][1]


def _in_capitals(prose: str) -> list[tuple[int, int]]:
    """Where `prose` holds a heading typed in capitals: a paragraph set entirely in bold
    whose letters are all capitals, "**ABSTRACT**", which is how a manuscript converted from
    Word writes a heading, pandoc making one only of a heading style; a paragraph that is
    only a section's name in capitals, numbered or not, "2. DISCUSSION", "ABSTRACT", as a
    paper typed in Word has its headings in plain capitals (`_names_a_section`); and a cell
    of a table's header row whose letters are, "MODEL 1". Not a table's body, whose cells
    name what the rows count, `COPD` among them, nor any other plain paragraph or a list
    item. In order, and none inside another."""
    spans: list[tuple[int, int]] = []
    start = 0
    for gap in (*_BLANK_LINE.finditer(prose), None):
        end = len(prose) if gap is None else gap.start()
        paragraph = prose[start:end]
        if paragraph.isupper() and (_BOLD.fullmatch(paragraph) or _names_a_section(paragraph)):
            spans.append((start, end))
        else:
            spans += _header_cells(prose, start, end)
        if gap is not None:
            start = gap.end()
    return sorted(spans)


def _names_a_section(paragraph: str) -> bool:
    """Whether a paragraph is only a section's name, of the closed list a title standing
    alone is read as a heading by (`section_name_alone`), a number before it or none, its
    stop escaped as pandoc writes a numbered Word paragraph or not: "2. DISCUSSION",
    "1\\. INTRODUCTION", "ABSTRACT" (corpus papers converted from Word)."""
    return section_name_alone(_ESCAPE.sub(r"\1", paragraph)) is not None


def _header_cells(prose: str, start: int, end: int) -> list[tuple[int, int]]:
    """The cells of the header rows of the tables between `start` and `end` whose letters
    are all capitals: the rows above a pipe table's dashes or a grid table's `=` rule."""
    lines = []
    at = start
    for line in prose[start:end].split("\n"):
        lines.append((at, line))
        at += len(line) + 1
    cells = []
    for index, (_at, line) in enumerate(lines):
        if not _HEADER_RULE.fullmatch(line.strip()):
            continue
        header = []
        for above in reversed(lines[:index]):
            if not above[1].lstrip().startswith("|"):
                break
            header.insert(0, above)
        for row in _rows(header):
            cells += _capitals_in_row(prose, row)
    return cells


def _rows(header: list[tuple[int, str]]) -> list[list[tuple[int, str]]]:
    """The lines of a header as its rows: one row, a grid table's cell running over
    several lines, where each line has its bars where the first has them; else a row for
    each line."""
    if not header:
        return []
    bars = [index for index, char in enumerate(header[0][1]) if char == "|"]
    if all(len(line) > bars[-1] and all(line[bar] == "|" for bar in bars)
           for _at, line in header):  # fmt: skip
        return [header]
    return [[line] for line in header]


def _capitals_in_row(prose: str, row: list[tuple[int, str]]) -> list[tuple[int, int]]:
    """The cells of one row whose letters are all capitals, a cell read whole over all the
    lines of the row: "Patients with" over "COPD" is one cell, and has small letters."""
    bars = [index for index, char in enumerate(row[0][1]) if char == "|"]
    cells = []
    for left, right in zip(bars, [*bars[1:], None], strict=True):
        pieces = [(at + left + 1, at + (len(line) if right is None else right))
                  for at, line in row]  # fmt: skip
        if " ".join(prose[low:high] for low, high in pieces).isupper():
            cells += pieces
    return cells


def _stem(short: str, long: str) -> str:
    """The form a definition defines: `RORs` defines `ROR`, and `mAbs` after "monoclonal
    antibodies" defines `mAb`, since a plural long form says the `s` is the plural's."""
    single = _singular(short)
    if single != short:
        return single
    last = long.split()[-1].strip(_EDGES) if long.split() else ""
    if (
        len(short) > 2
        and short.endswith("s")
        and last.lower().endswith("s")
        and _may_be_defined(short[:-1])
    ):
        return short[:-1]
    return short


def _short_inside(prose: str, bracket: re.Match[str]) -> tuple[int, str, str] | None:
    """A definition with its short form in the bracket: "reporting odds ratio (ROR)", and
    before one more word or a number, "changing-look AGNs (CL AGNs)" (`_OPENS_BEFORE`)."""
    opening = (_OPENS_WITH.match(bracket.group(1)) or _OPENS_BEFORE.match(bracket.group(1))
               or _before_a_typed_citation(prose, bracket))  # fmt: skip
    if opening is None or not _may_be_defined(opening.group("short")):
        return None
    short = opening.group("short")
    long = _read_back(short, _paragraph_before(prose, bracket.start()))
    if long is None:
        return None
    return bracket.start(1) + opening.start("short"), _stem(short, long), long


#: A number, with the letter a year takes where an author has two works in it: whether it is
#: a citation's year is the typed-citation reading's to say (`typed_citation`).
_A_NUMBER = re.compile(r"(?<![\w.])\d+[a-z]?(?![\w])")


def _before_a_typed_citation(prose: str, bracket: re.Match[str]) -> re.Match[str] | None:
    """The short form and its word before a semicolon, where what follows it in the bracket is
    author-year citations typed as text, each part a year the typed-citation reading reads as
    one (`typed_citation`): "(SDSS DR15; York et al., 2000)", which a .docx or a PDF prints
    where pandoc's `[SDSS DR15; @york2000]` stands (round 1 of #698). None otherwise."""
    opening = _BEFORE_A_CITATION.match(bracket.group(1))
    if opening is None:
        return None
    return opening if _typed_citations(prose, bracket.start(1) + opening.end(),
                                       bracket.end(1)) else None  # fmt: skip


def _typed_citations(prose: str, at: int, end: int) -> bool:
    """Whether the text from `at` to `end` is author-year citations typed as text and nothing
    else, a semicolon between two: each part ends on a year, and each of its numbers is a
    year the typed-citation reading reads as a citation's (`typed_citation`), "York et al.,
    2000; Lee, 2001"."""
    from manuscript_guard.gates.typed_citations import typed_citation

    parts, start = [], at
    for stop in [*(at + found.start() for found in re.finditer(";", prose[at:end])), end]:
        parts.append((start, stop))
        start = stop + 1
    for low, high in parts:
        years = list(_A_NUMBER.finditer(prose, low, high))
        if not years or prose[years[-1].end() : high].strip() or not all(
                typed_citation(prose, year.start(), year.end()) for year in years):  # fmt: skip
            return False
    return True


def _short_closing(bracket: re.Match[str]) -> tuple[int, str, str] | None:
    """A definition with its short form closing the bracket after a semicolon or a comma,
    and its long form before the separator: "(i.e. time to task failure; TTF)"."""
    closing = _CLOSES_WITH.match(bracket.group(1))
    if closing is None or not _may_be_defined(closing.group("short")):
        return None
    short = closing.group("short")
    long = _read_back(short, closing.group("before"))
    if long is None:
        return None
    return bracket.start(1) + closing.start("short"), _stem(short, long), long


def _dashed(prose: str, typed: str | None = None) -> list[tuple[int, str, str]]:
    """The definitions with a dash: "Basic Payment Scheme - BPS", the long form before the
    dash in its paragraph, the short form ending its clause. `typed` is the text as typed,
    where a list item's marker stands, of the length of `prose`."""
    lines = typed if typed is not None and len(typed) == len(prose) else prose
    found = []
    for dash in _DASHED.finditer(prose):
        short = dash.group("short")
        if not _may_be_defined(short) or not _ends_its_clause(prose, lines, dash):
            continue
        long = _read_back(short, _paragraph_before(prose, dash.start()))
        if long is not None:
            found.append((dash.start("short"), _stem(short, long), long))
    return found


def _ends_its_clause(prose: str, typed: str, dash: re.Match[str]) -> bool:
    """Does the short form `dash` found end its clause (`_CLAUSE_ENDS`), or a list item,
    which ends where its line does when the next line is no continuation of it? A value
    bound to the results after it ends nothing (`_BOUND`)."""
    if _BOUND.match(typed, dash.end()):
        return False
    if _CLAUSE_ENDS.match(prose, dash.end()):
        return True
    line = typed.rfind("\n", 0, dash.start()) + 1
    ending = _LINE_ENDS.match(prose, dash.end())
    return bool(ending and _in_a_list_item(typed, line) and _item_ends(typed, ending.end()))


def _in_a_list_item(typed: str, line: int) -> bool:
    """Is the line starting at `line` a list item's: opened by a marker, with the next line
    an item of the same kind, or in a list that opens its block, with a marker or indented,
    or opens under a lead-in line ending in a colon? The lines between are the items above
    it, their indented lines and their lazy continuations, unindented, as `_item_ends` reads
    them. Each line is read through a block quote's `>`. A line in the middle of a paragraph
    that opens "2020) " or "3. " is no list item. `\\item` is one wherever it stands."""
    listed = _LIST_ITEM.match(typed, line)
    if listed is None:
        return False
    if "\\item" in listed.group(0):
        return True
    marked = _MARKER.match(typed, line)
    below = _MARKER.match(_line_at(typed, len(_line_at(typed, line)) + line + 1))
    if marked is not None and below is not None and _kind(below) == _kind(marked):
        return True
    at = line
    for _step in range(_LIST_LOOKBACK):
        here = _line_at(typed, at)
        if at == 0:
            return _opens_a_list(here)
        above = typed.rfind("\n", 0, at - 1) + 1
        written = typed[_QUOTE.match(typed, above).end() : at - 1]
        if not written.strip(" \t\r") or _ENDS_AN_ITEM.match(written):
            return _opens_a_list(here)
        if written.rstrip(" \t\r").endswith(_LEAD_IN) and _MARKER.match(here):
            return True
        at = above
    return True


def _line_at(typed: str, start: int) -> str:
    """The line of `typed` that starts at `start`, without its line break."""
    stop = typed.find("\n", start)
    return typed[start:] if stop < 0 else typed[start:stop]


def _kind(marker: re.Match[str]) -> str:
    """The kind of a list item's marker: its bullet, or a number's delimiter."""
    return marker["bullet"] or marker["delimiter"]


def _opens_a_list(written: str) -> bool:
    """Does the line `written`, the first of its block, open a list: a marker's or indented,
    read through a block quote's `>`?"""
    unquoted = written[_QUOTE.match(written).end() :]
    return bool(_MARKER.match(written)) or unquoted[:1] in (" ", "\t")


def _item_ends(typed: str, after: int) -> bool:
    """Does the list item end at the line break before `after`: is the next line blank,
    another item's, a heading or the list's end, and not its own continuation?"""
    if after >= len(typed):
        return True
    stop = typed.find("\n", after)
    written = typed[after:] if stop < 0 else typed[after:stop]
    return (not written.strip(" \t\r>") or bool(_LIST_ITEM.match(written))
            or bool(_ENDS_AN_ITEM.match(written)))  # fmt: skip


def _paragraph_before(prose: str, end: int) -> str:
    """The text of the paragraph before `end`, at most 400 characters of it."""
    return _BLANK_LINE.split(prose[max(0, end - 400) : end])[-1]


def _read_back(short: str, before: str) -> str | None:
    """The long form `short` abbreviates at the end of `before`, within Schwartz and
    Hearst's bound, of its singular where the plural's letters are not there. The whole of
    `before` is given too, so that a bracket the long form closes is read from where it
    opens, before the bound or not (`_its_own`)."""
    whole = " ".join(before.split())
    words = " ".join(before.split()[-_window(short) :])
    long = _long_form(short, words, whole)
    if long is None and short != _singular(short):
        long = _long_form(_singular(short), words, whole)
    return long


def _long_inside(prose: str, bracket: re.Match[str]) -> tuple[int, str, str] | None:
    """A definition with its long form in the bracket: "ROR (reporting odds ratio)"."""
    standing = _BEFORE_PAREN.search(prose, max(0, bracket.start() - LONGEST - 1), bracket.start())
    if standing is None:
        return None
    head, short = standing.start("short"), standing.group("short")
    found = _long_after(prose, bracket, head, short)
    # A sentence typed on with no space puts the word before its stop in the short form,
    # "rose.ROR (reporting odds ratio)": tried again from the last stop (round 1 of #612).
    if found is None and "." in short:
        cut = short.rindex(".") + 1
        found = _long_after(prose, bracket, head + cut, short[cut:])
    return found


def _long_after(
    prose: str, bracket: re.Match[str], head: int, short: str
) -> tuple[int, str, str] | None:
    """`_long_inside` for the short form `short` standing at `head` before the bracket."""
    if not _may_be_defined(short):
        return None
    # The search starts a short form's length back, so it can start inside a word.
    if head > 0 and (prose[head - 1].isalnum() or prose[head - 1] == "-"):
        return None
    long = _spelt_after(short, _before_citations(prose, bracket).split(), one_word=True)
    if long is None:
        return None
    return head, _stem(short, long), long


def _before_citations(prose: str, bracket: re.Match[str]) -> str:
    """What a bracket holds before the author-year citations typed after its first
    semicolon, where all that follows it is such citations (`_typed_citations`): "QP2
    (Quiet Profile 2; Fictional, 2014)" spells out "Quiet Profile 2", and the citation is
    no part of the long form. The whole bracket otherwise."""
    inside = bracket.group(1)
    cut = inside.find(";")
    if cut < 0 or not _typed_citations(prose, bracket.start(1) + cut + 1, bracket.end(1)):
        return inside
    return inside[:cut]


def _spelt_after(short: str, words: list[str], one_word: bool = False) -> str | None:
    """The long form `short` abbreviates where `words` stand after it and are its long form
    whole, give or take an article: "ROR (see the ratio results)" matches its letters from
    "ratio" on and defines nothing. Two words at least, and within Schwartz and Hearst's
    bound; or, where `one_word`, in the bracket after the short form, one word that is a long
    form of its own (`_one_word`), "HCQ (hydroxychloroquine)"."""
    if not (one_word and _one_word(short, words)) and not 2 <= len(words) <= _window(short):
        return None
    joined = " ".join(words)
    long = _long_form(_singular(short), joined)
    if long is None:
        return None
    rest = joined[: joined.rfind(long)].strip(_EDGES + " ").lower()
    if rest and rest + " " not in _ARTICLES:
        return None
    return long


#: How many letters longer than its short form a long form of one word is at the least.
_ONE_WORD_LONGER = 3


def _one_word(short: str, words: list[str]) -> bool:
    """Whether `words`, in the bracket after `short`, are one word that may be its long form
    alone (decision D8, the author, 2026-11-27; docx-med-A3's "HCQ (Hydroxychloroquine,)"): a
    word of letters only, opening with the short form's first letter and at least
    `_ONE_WORD_LONGER` letters longer than it; whether it holds the letters is the letter
    rule's to say. After a sign two words are still the least, so "XY: Kenya" defines
    nothing."""
    if len(words) != 1:
        return False
    word = words[0].strip(_EDGES)
    return (word.isalpha() and len(word) >= len(short) + _ONE_WORD_LONGER
            and word[:1].casefold() == short[:1].casefold())  # fmt: skip


def _definitions(
    prose: str,
    typed: str | None = None,
    links: Iterable[tuple[int, int]] = (),
    labels: frozenset[str] = frozenset(),
    spanned: Iterable[tuple[int, int, int]] = (),
) -> list[tuple[int, str, str]]:
    """Every definition in `prose`: where its short form stands, the form it defines, and
    the long form. Both orders in round brackets, "reporting odds ratio (ROR)" and "ROR
    (reporting odds ratio)", and the short form in square ones, "hazard ratio [HR]"; in
    either, the short form closing the bracket after a separator with its long form before
    that, "(i.e. time to task failure; TTF)"; and the short form after a dash, "Basic
    Payment Scheme - BPS", read by the text as `typed` too where that is given.

    And the shapes of decision 29 (the author, 2026-11-16), each only saying where a long
    form and a short form stand, the letters deciding as they do for the rest: each short
    form of a bracket that lists them, "(CAP, CAP-T)"; "X = long form" and "X: long form"
    (`_paired`); "known as X" and its kin (`_named_as`); and a LaTeX citation's optional
    argument opening with the short form, `\\citep[SDSS DR15;][]{key}`, after its long form
    (`_cited_as`), read in `typed`.

    `links` are where each link's text stands in `prose`, its brackets with it, as pandoc
    reads a link (`text.inline.link_text_spans`): all of it is read without their markup
    (`_unlinked`), so a link defines nothing (Basile, 2026-11-28). `labels` are the labels
    the file defines (`text.inline.link_labels`): no long form holds a reference by one,
    `][label]`, a reference link the link reader missed (round 1 of the review). `spanned`
    are where each span's markup stands in `prose` (`text.attributes.span_markup`), which
    is read without it too (`_unspanned`), so a span defines nothing either (Basile,
    2026-11-28, "Span defines nothing")."""
    prose = _unspanned(_unlinked(prose, links), spanned)
    found: list[tuple[int, str, str]] = []
    listed: list[tuple[int, str, str]] = []
    # Where a bracket opens that defines its short forms after their long form, "(CAP-PD)"
    # or "(CAP, CAP-T)", which a colon pair the same words could make gives way to.
    after_long: set[int] = set()
    for bracket in _PAREN.finditer(prose):
        if _BLANK_LINE.search(bracket.group(1)):
            continue
        inside = _short_inside(prose, bracket) or _before_a_pointer(prose, bracket)
        definition = inside or _long_inside(prose, bracket) or _short_closing(bracket)
        if definition is not None:
            found.append(definition)
        found += [each for each in _bracket_pairs(prose, bracket)
                  if each[0] not in {at for at, _short, _long in found}]  # fmt: skip
        items = _listed_inside(prose, bracket)
        listed += items
        if inside is not None or items:
            after_long.add(bracket.start())
    for bracket in _SQUARE.finditer(prose):
        if _BLANK_LINE.search(bracket.group(1)):
            continue
        inside = _short_inside(prose, bracket)
        definition = inside or _short_closing(bracket)
        if definition is not None:
            found.append(definition)
        items = _listed_inside(prose, bracket)
        listed += items
        if inside is not None or items:
            after_long.add(bracket.start())
    # A short form a bracket already defines where it stands is not defined there again.
    bracketed = {at for at, _short, _long in found}
    found += [each for each in _dashed(prose, typed) if each[0] not in bracketed]
    taken = {at for at, _short, _long in found}
    paired = [*_paired(prose, typed, frozenset(after_long)), *_comma_pairs(prose)]
    for each in (*listed, *paired, *_named_as(prose), *_cited_as(prose, typed)):
        if each[0] not in taken:
            taken.add(each[0])
            found.append(each)
    return [each for each in found if not holds_a_reference(each[2], labels)]


def _unlinked(prose: str, links: Iterable[tuple[int, int]]) -> str:
    """`prose` with each link's markup a space and its text kept, offsets kept: the brackets
    round the text of each link of `links` (`_definitions`), the `(` its target opens, which
    the mask leaves before an address it takes, and a reference's label in its brackets
    after the text, `[ref]` of `[ROR][ref]`. pandoc prints none of them, so "A link defines
    nothing" (Basile, 2026-11-28): its text is no short form in square brackets, and a long
    form is read as printed, "[European Open Science Cloud](https://...) (EOSC)".

    Not a link the link reader found that is the label of a reference whose text it missed,
    one across a line break, `[small\\ndeep][ref]` (`_closes_a_bracket`): pandoc does not
    print the label, and left as typed it refuses the long form that holds it
    (`text.inline.holds_a_reference`; round 2 of the review)."""
    chars = list(prose)
    for start, end in links:
        if _closes_a_bracket(prose, start - 1):
            continue
        chars[start] = chars[end - 1] = " "
        label = _LABEL_AFTER.match(prose, end)
        if prose.startswith("(", end):
            chars[end] = " "
        elif label is not None:
            chars[end : label.end()] = " " * (label.end() - end)
    return "".join(chars)


def _unspanned(prose: str, spanned: Iterable[tuple[int, int, int]]) -> str:
    """`prose` with each span's markup a space and its text kept, offsets kept: the brackets
    round its text and its attribute block, each span of `spanned` its opening bracket, its
    closing one and where its block ends (`text.attributes.span_markup`). pandoc prints none
    of them, so a span defines nothing (Basile, 2026-11-28, "Span defines nothing"): its
    text is no short form in square brackets, "hazard ratio [HR]{.mark}", and what stands
    round it or inside it is read as printed, "hazard ratio ([HR]{.mark})" and "[Hazard
    Quiet Tool (HQT)]{.mark}" as before."""
    chars = list(prose)
    for start, close, end in spanned:
        chars[start] = " "
        chars[close:end] = " " * (end - close)
    return "".join(chars)


#: How far back a bracket is looked for that a `]` closes: as far as a long form is read.
_BRACKET_BACK = 400


def _closes_a_bracket(prose: str, at: int) -> bool:
    """Whether `prose[at]` is a `]` no backslash escapes that closes a `[` in its paragraph,
    no backslash escaping that either and brackets between them paired: the text of a
    reference link, after which a bracket is its label, as pandoc reads `[small\\ndeep][ref]`.
    After `\\[a]`, `a]` or `[a\\]` the `]` closes nothing, and `[ref]` is a shortcut link."""
    if at < 0 or prose[at] != "]" or escaped_at(prose, at):
        return False
    depth, low = 1, max(0, at - _BRACKET_BACK)
    for index in range(at - 1, low - 1, -1):
        char = prose[index]
        if char == "\n" and _BLANK_LINE.match(prose, index):
            return False
        if char not in "[]" or escaped_at(prose, index):
            continue
        depth += 1 if char == "]" else -1
        if depth == 0:
            return True
    return False


#: What a bracket points to after its semicolon, a display: "Figure 1, Panel B", "see Table
#: 2", "Supplementary Fig. S3", "Box 1" (docx-psych-C4).
_POINTER_AFTER = re.compile(
    r"\s*(?:see\s+)?(?:(?:supplementa(?:ry|l)|online)\s+)?"
    r"(?:fig(?:ure)?s?\.?|tables?|box(?:es)?|panels?)\s*[A-Z]?\d",
    re.IGNORECASE,
)


def _before_a_pointer(prose: str, bracket: re.Match[str]) -> tuple[int, str, str] | None:
    """A definition with its short form and one word in the bracket before a semicolon, after
    which the bracket points to a display: "a low rank position (LR hierarchy; Figure 1,
    Panel B)" (decision D10, the author, 2026-11-27). The bracket's word is the long form's
    head, so the long form loses its last words while the rest still spells the short form
    (`_trimmed`), "low rank". The word holds a letter (`_a_word_before`): "(OR 3; Table 2)"
    gives a value. None otherwise: "(LR hierarchy; the low arm)"."""
    opening = _BEFORE_A_CITATION.match(bracket.group(1))
    if (opening is None or not _POINTER_AFTER.match(bracket.group(1), opening.end())
            or not _a_word_before(bracket.group(1), opening)):  # fmt: skip
        return None
    short = opening.group("short")
    if not _may_be_defined(short):
        return None
    long = _read_back(short, _paragraph_before(prose, bracket.start()))
    if long is None:
        return None
    long = _trimmed(short, long)
    return bracket.start(1) + opening.start("short"), _stem(short, long), long


def _a_word_before(inside: str, opening: re.Match[str]) -> bool:
    """Whether what stands between a bracket's short form and its semicolon, `opening` of
    `inside`, holds a letter: "LR hierarchy" does, "OR 3" and "SD 12" give a value (round 1
    of #838)."""
    return re.search(r"[^\W\d_]", inside[opening.end("short") : opening.end()]) is not None


def _trimmed(short: str, long: str) -> str:
    """`long` less its last words while the words before them still spell `short` whole (the
    letter rule, `_long_form`), two words kept at the least: "low rank position" for LR is
    "low rank", and so is "low rank role", though "role" holds an R (round 1 of #838)."""
    words = long.split()
    while len(words) > 2 and _long_form(short, " ".join(words[:-1])) == " ".join(words[:-1]):
        words = words[:-1]
    return " ".join(words)


#: An item of a bracket of pairs: its long form, a comma or none, and its short form in
#: capitals, "strongly agree, SA", "agree A" (docx-educ-A3).
_PAIR_ITEM = re.compile(rf"(?P<long>[^;]*?[^\W\d_][^;]*?),?\s+(?P<short>{_PARTS})\s*")
#: The fewest items a bracket of pairs has: two are a definition and an aside as often.
_FEWEST_PAIRS = 3


def _bracket_pairs(prose: str, bracket: re.Match[str]) -> list[tuple[int, str, str]]:
    """Each definition of a bracket of pairs a semicolon divides, each item a long form then
    its short form in capitals: each item is read as "long form (SHORT)" would be, its long
    form the item's words before the short form (Basile, 2026-11-27; docx-educ-A3, of which
    only the last item was read). So "(strongly agree, SA; neutral answer, NA; strongly
    disagree, SDA)" defines all three, and "(strongly agree, SA; agree A; neutral, N;
    disagree, D)" defines SA alone, a single capital being no short form. Three items at
    least, each of that shape, or none is read: "(OR, 1.2; HR, 0.8; RR, 1.1)" gives
    statistics."""
    parts = bracket.group(1).split(";")
    if len(parts) < _FEWEST_PAIRS:
        return []
    found, at = [], bracket.start(1)
    for part in parts:
        item = _PAIR_ITEM.fullmatch(part)
        if item is None or not item.group("short").isupper():
            return []
        short = item.group("short")
        long = _read_back(short, item.group("long")) if _may_be_defined(short) else None
        if long is not None:
            found.append((at + item.start("short"), _stem(short, long), long))
        at += len(part) + 1
    return found


def _listed_inside(prose: str, bracket: re.Match[str]) -> list[tuple[int, str, str]]:
    """Each short form of a bracket that lists short forms and nothing else, "Content
    Acquisition Podcasts (CAP, CAP-T, CAP-TV)", whose letters the words before the bracket
    hold: each is read against those words on its own, as it would be alone in the
    bracket, so one long form may define several. None where an item is not a short form."""
    inside = bracket.group(1)
    if _LISTED.match(inside) is None:
        return []
    items = list(_LISTED_ITEM.finditer(inside))
    if not all(_may_be_defined(item.group(0)) for item in items):
        return []
    before = _paragraph_before(prose, bracket.start())
    found = []
    for item in items:
        long = _read_back(item.group(0), before)
        if long is not None:
            found.append((bracket.start(1) + item.start(), _stem(item.group(0), long), long))
    return found


def _paired(
    prose: str, typed: str | None = None, after_long: frozenset[int] = frozenset()
) -> list[tuple[int, str, str]]:
    """The definitions "X = long form" and "X: long form" (`_PAIRED`), one for each pair of
    a list: the long form after the sign is matched as one in brackets after its short form
    is (`_spelt_after`). Short forms a slash joins, "EA/NEA = effect/non-effect allele",
    are each paired with the part of the long form's one word a slash joins in as many
    parts, the rest of its words shared: "effect allele" and "non-effect allele". Where no
    word, or more than one, has as many parts, none of them is read.

    A pair whose long form runs up to a bracket of `after_long`, one that defines its short
    forms after their long form, is none: the bracket's definition wins, so "the latest of
    the CAPs: Content Acquisition Podcasts Plus (CAP-P)" defines CAP-P and not CAP (Basile,
    2026-11-21, "Bracket wins"; `_bracket_wins`)."""
    found = []
    for pair in _PAIRED.finditer(prose):
        if _bracket_wins(prose, pair.end("long"), after_long):
            continue
        shorts = pair.group("shorts").split("/")
        # A section's name before a colon is a label, a structured abstract's "RESULT:", and
        # never a short form (round 1 of #698).
        if pair.group("sign") == ":" and section_name_alone(pair.group("shorts")) is not None:
            continue
        lines = typed if typed is not None and len(typed) == len(prose) else prose
        ends = lines.find("\n", pair.end("long"))
        if (_RUNS_ON.match(prose, pair.end("long")) and not _NEW_BLOCK.match(lines, ends + 1)
                and not lines[:ends].rstrip().endswith("\\\\")):
            continue
        words = pair.group("long").split()
        if len(shorts) == 1:
            readings = [(0, shorts[0], words)]
        else:
            joined = [at for at, word in enumerate(words) if word.count("/") == len(shorts) - 1]
            if len(joined) != 1:
                continue
            parts = words[joined[0]].split("/")
            readings, start = [], 0
            for short, part in zip(shorts, parts, strict=True):
                readings.append((start, short, [*words[: joined[0]], part,
                                                *words[joined[0] + 1 :]]))  # fmt: skip
                start += len(short) + 1
        for start, short, spelt in readings:
            long = _spelt_after(short, spelt) if _may_be_defined(short) else None
            if long is None and len(shorts) == 1 and _may_be_defined(short):
                long = _paired_past_commas(prose, lines, pair, short, after_long)
            if long is not None:
                found.append((pair.start("shorts") + start, _stem(short, long), long))
    return found


def _comma_pairs(prose: str) -> list[tuple[int, str, str]]:
    """The definitions of a note's list of comma pairs, "HCQ, hydroxychloroquine" (`_COMMA_PAIR`):
    each pair after an "Abbreviations:" label, and each of a run of two pairs or more with no
    label, the pairs a semicolon or a stop divides (Basile, 2026-12-16, "Label or run"). A run
    opens at a line's start or after a semicolon, a stop or a colon, and every pair of it has a
    short form's shape (`_may_be_defined`). The long form is matched as one after a sign is
    (`_spelt_after`), and may be one word as in a bracket after its short form, "HCQ,
    hydroxychloroquine" (decision D8). A lone pair in a sentence, "In ICU, treatment ...", is none,
    and nor is a pair whose words do not spell its short form. A pair whose long form runs past
    its line's end, as a PDF's note may wrap one, defines nothing, but the run is read on past it
    (`_COMMA_PAIR_WRAPS`; Basile, 2026-12-17, "Defines nothing")."""
    found: list[tuple[int, str, str]] = []
    labels = {label.end() for label in _PAIRS_LABEL.finditer(prose)}
    read: set[int] = set()
    for start in sorted(labels | {opens.end() for opens in _PAIR_OPENS.finditer(prose)}):
        if start in read:
            continue
        run, at = [], start
        while (pair := _COMMA_PAIR.match(prose, at)) is not None and _may_be_defined(
                pair.group("short")):  # fmt: skip
            run.append(pair)
            at = _BETWEEN_PAIRS.match(prose, pair.end()).end()
            read.add(at)
            if not pair.group("end"):
                break
        if len(run) < (1 if start in labels else _FEWEST_IN_A_RUN):
            continue
        for pair in run:
            if _COMMA_PAIR_WRAPS.search(pair.group("long")):
                continue
            short = pair.group("short")
            long = _spelt_after(short, pair.group("long").split(), one_word=True)
            if long is not None:
                found.append((pair.start("short"), _stem(short, long), long))
    return found


#: A colon pair's long form read past its commas: to a semicolon, a stop, a sign, a bracket,
#: a table cell's bar or its line's end.
_PAIR_PAST_COMMAS = re.compile(r"[^;.=:|()\[\]\r\n\x00]{1,300}")


def _paired_past_commas(
    prose: str, lines: str, pair: re.Match[str], short: str, after_long: frozenset[int]
) -> str | None:
    """The long form of a pair whose long form holds a comma, "DASS: Depression, Anxiety and
    Stress Scale;" (docx-sport-A3): where the long form cut at the first comma spells nothing,
    the words to the next semicolon, stop or line's end are read as it, by the same rules: its
    words whole, ended on its line, and no bracket's long form; and never into the next pair's
    short form (`_before_the_next_pair`). None otherwise, so "AIM: to test, in mice, the dose"
    and "CM: Cameroon, AZ: Azerbaijan" (pdf-med-A1) define nothing."""
    wider = _PAIR_PAST_COMMAS.match(prose, pair.start("long"))
    if wider is None or _bracket_wins(prose, wider.end(), after_long):
        return None
    ends = lines.find("\n", wider.end())
    if (_RUNS_ON.match(prose, wider.end()) and not _NEW_BLOCK.match(lines, ends + 1)
            and not lines[:ends].rstrip().endswith("\\\\")):  # fmt: skip
        return None
    long = _before_the_next_pair(prose, wider)
    return _spelt_after(short, long.split()) if "," in long else None


def _before_the_next_pair(prose: str, wider: re.Match[str]) -> str:
    """The words of `wider` before the next pair of a list a comma divides, where a sign ends
    them: "Cameroon, AZ" before ": Azerbaijan" is "Cameroon", and "follow-up, IBQ" before "=
    infant ..." is "follow-up" (pdf-med-A1, pdf-nutr-C1)."""
    if prose[wider.end() : wider.end() + 1] in ("=", ":"):
        return wider.group(0)[: wider.group(0).rfind(",")]
    return wider.group(0)


def _bracket_wins(prose: str, end: int, after_long: frozenset[int]) -> bool:
    """Whether the long form of a colon pair or an equals sign's, ending at `end`, runs up to
    a bracket that defines its short forms after their long form, spaces between them
    allowed: the same words are then the bracket's long form."""
    opened = end
    while opened < len(prose) and prose[opened] in " \t\N{NO-BREAK SPACE}":
        opened += 1
    return opened in after_long


def _named_as(prose: str) -> list[tuple[int, str, str]]:
    """The definitions "long form, known as X" and its kin (`_NAMED_AS`), read as "long form
    (X)" is: the long form at the end of the words before."""
    found = []
    for named in _NAMED_AS.finditer(prose):
        short = named.group("short")
        if not _may_be_defined(short):
            continue
        long = _read_back(short, _paragraph_before(prose, named.start()))
        if long is not None:
            found.append((named.start("short"), _stem(short, long), long))
    return found


def _cited_as(prose: str, typed: str | None) -> list[tuple[int, str, str]]:
    """The definitions a LaTeX citation's optional argument gives, "the Sloan Digital Sky
    Survey \\citep[SDSS DR15;][]{key}": its note opens with the short form as a bracket
    would (`_OPENS_WITH`, `_OPENS_BEFORE`), and the long form stands before the command,
    as before "(SDSS)". The note is the first argument, or the second where the first is
    empty, `\\citet[][BC03]{key}`. Read only where the reader blanked the command and kept
    the note as words, which is a citation's in LaTeX."""
    from manuscript_guard.text.latex.mask import _cites

    if typed is None or len(typed) != len(prose) or "\\" not in typed:
        return []
    found = []
    for cited in _CITATION.finditer(typed):
        group = "first" if cited.group("first").strip() or cited.group("second") is None \
            else "second"  # fmt: skip
        start, end = cited.span(group)
        if not _cites(cited.group("name")) or prose[cited.start() : start].strip():
            continue
        note = prose[start:end]
        opening = _OPENS_WITH.match(note) or _OPENS_BEFORE.match(note)
        if opening is None or not _may_be_defined(opening.group("short")):
            continue
        short = opening.group("short")
        long = _read_back(short, _paragraph_before(prose, cited.start()))
        if long is not None:
            found.append((start + opening.start("short"), _stem(short, long), long))
    return found


def _listed_as(form: str, known: _Known) -> bool:
    """Is this word, or the singular it is the plural of, one the lists exempt? Any final
    `s` counts, as for a defined abbreviation: `PARPis` for a listed `PARPi`."""
    return form in known or (form.endswith("s") and form[:-1] in known)


def _joined(token: str, parts: list[str], starts: list[int], begin: int, end: int) -> str:
    """The parts of `token` from `begin` to `end` as the word writes them, with the hyphen
    or the stop between each two: `L.AS`, `SARS-CoV-2`."""
    return token[starts[begin] : starts[end - 1] + len(parts[end - 1])]


def _named(
    token: str,
    parts: list[str],
    starts: list[int],
    index: int,
    defined: set[str],
    known: _Known,
) -> tuple[int, list[tuple[int, str, bool]]] | None:
    """A defined or listed name of two parts or more that starts here, and where it stops.

    Looked for before the word is split at its ordinary words, because a name may hold
    one: `RNA-seq`, `non-HDL-C`, `EMPEROR-Preserved`. Split first, `RNA-seq` was never
    matched whole, so its definition was reported as unused.

    A name that opens with an ordinary word takes a capital at the start of a sentence, so
    `Non-HDL-C` is looked for as `non-HDL-C` too. Only there: the capitals of the name
    itself are the name, and `Rna-seq` is not `RNA-seq`."""
    opening = parts[index]
    lowered = opening[0].lower() + opening[1:] if _is_word(opening) else opening
    for stop in range(len(parts), index + 1, -1):
        whole = _joined(token, parts, starts, index, stop)
        for form in dict.fromkeys((whole, lowered + whole[len(opening) :])):
            base = _defined_as(form, defined)
            if base is not None:
                return stop, [(starts[index], base, True)]
            if _listed_as(form, known):
                return stop, []
    return None


def _is_word(part: str) -> bool:
    """An ordinary word in a hyphenated one: `based` in `ROR-based`, `Non` in `Non-ICI`."""
    return len(part) >= 2 and part.isalpha() and part[1:].islower()


def _run(
    token: str,
    parts: list[str],
    starts: list[int],
    begin: int,
    end: int,
    defined: set[str],
    known: _Known,
) -> list[tuple[int, str, bool]]:
    """The abbreviations in one stretch of a hyphenated word that holds no ordinary word.

    Read whole where the whole is defined or known, `SARS-CoV-2`. Where nothing in it is,
    it is reported whole, so `LC-MS` is one abbreviation and not `LC` and `MS`, and a
    trial is named `KEYNOTE-189`, as its definition would name it; and `L.AS` is one,
    whose parts a stop joins."""
    found: list[tuple[int, str, bool]] = []
    loose: list[int] = []
    index = begin
    while index < end:
        for stop in range(end, index, -1):
            form = _joined(token, parts, starts, index, stop)
            base = _defined_as(form, defined)
            if base is not None:
                found.append((starts[index], base, True))
                index = stop
                break
            if _listed_as(form, known):
                found.append((starts[index], "", True))
                index = stop
                break
        else:
            loose.append(index)
            index += 1
    shaped = [index for index in loose if _reads_as_abbreviation(_singular(parts[index]))]
    whole = _singular(_joined(token, parts, starts, begin, end))
    if not found and shaped and len(whole) <= LONGEST:
        return [(starts[begin], whole, False)]
    found = [entry for entry in found if entry[1]]
    return found + [(starts[index], _singular(parts[index]), False) for index in shaped]


def _forms(token: str, defined: set[str], known: _Known) -> list[tuple[int, str, bool]]:
    """The abbreviations in one word: where each starts in it, its short form, and whether
    it is one the manuscript defines. Its parts are what a hyphen or a stop joins (`_WORD`):
    `ROR-based` is ROR and a word, `L.AS` one abbreviation, and `ROR.The`, a sentence typed
    on with no space, ROR and a word."""
    parts = _JOINS.split(token)
    starts = [0]
    for part in parts[:-1]:
        starts.append(starts[-1] + len(part) + 1)
    found: list[tuple[int, str, bool]] = []
    joined = len(parts) <= _JOINED_PARTS
    index = 0
    while index < len(parts):
        named = _named(token, parts, starts, index, defined, known) if joined else None
        if named is not None:
            index, uses = named
            found += uses
            continue
        if _is_word(parts[index]):
            index += 1
            continue
        stop = index + 1
        if joined:
            while stop < len(parts) and not _is_word(parts[stop]):
                stop += 1
        found += _run(token, parts, starts, index, stop, defined, known)
        index = stop
    return found


@dataclass
class _File:
    order: int
    path: Path
    text: str
    regions: list[_Region]
    definitions: list[tuple[int, str, str]]
    #: The text the abbreviations are read in: sentences, everything else a space.
    prose: str = ""
    #: The text the vocabulary is read in: sentences and headings, less the reference
    #: list, everything else NUL.
    printed: str = ""
    #: The text the spelling is read in: `printed` less the sections whose wording is
    #: somebody else's, the ones `_QUIET` finds.
    spelt: str = ""
    #: The text of the code spans, everything else NUL, which the code names are read in
    #: beside `printed`.
    code: str = ""
    #: Where its tables' cells run, which the code names are not read in: a Markdown table of
    #: the four kinds pandoc reads (`text.tables.table_lines`), a LaTeX `tabular` and its kin
    #: less its captions and footnotes (`_latex_cells`).
    tables: tuple[tuple[int, int], ...] = ()
    starts: list[int] = field(default_factory=list)
    breaks: list[int] = field(default_factory=list)
    #: The stretch of the file this reads, where a LaTeX file is read in stretches, the text
    #: up to a file it inputs and the text after it; the whole file otherwise.
    stretch: tuple[int, int] | None = None
    #: Where each word stands that the LaTeX reader could not read, an accent command in it.
    unread: tuple[tuple[int, int], ...] = ()
    #: A LaTeX file as typed, where `text` is the file as Markdown writes it.
    typed: str = ""
    #: Where a caption or a legend runs, and where a glossary's body does, in order.
    captions: tuple[tuple[int, int], ...] = ()
    glossaries: tuple[tuple[int, int], ...] = ()
    #: Where the definitions stand that are in a caption or a glossary.
    restating: frozenset[int] = frozenset()
    #: Where the definitions stand that open a citation's bracket, "(ISO, 2019)".
    citing: frozenset[int] = frozenset()
    #: Where the definitions stand that are a licence's code alone in a bracket (`_LICENCE`).
    licences: frozenset[int] = frozenset()
    #: Where the definitions stand that are in a heading, which define only in the main text.
    in_headings: frozenset[int] = frozenset()
    #: Whether the file has a heading; None for a LaTeX file, whose sections G14 reads from
    #: its commands.
    headed: bool | None = None
    supplementary: bool = False
    #: The authors' initials its contributions statement names (`_initials`).
    initials: frozenset[str] = frozenset()
    #: Where the title page that opens the file ends, 0 where it opens with none
    #: (`text/title_page.py`): no abbreviation is read before it.
    title_page: int = 0
    #: Where the paper's own text opens in the file, and whether it opens on the Abstract,
    #: which makes what stands before it the title page to G14's places (`_front`,
    #: `_fronts`); None where nothing in the file opens the paper.
    front: tuple[int, bool] | None = None
    #: Where no use of a short form is owed its definition, besides the title page and the
    #: statements: a keywords line or section, a LaTeX statement, a PDF's running line; in
    #: order, none inside another (`_undue`).
    undue: tuple[tuple[int, int], ...] = ()
    #: Where a word stands whose letters are no short form, a catalogue's designation's and a
    #: name's that underscores join, in order (`_no_short_forms`): no use and no definition.
    apart: tuple[tuple[int, int], ...] = ()
    #: Where each table's and each figure's own text runs, in order (`gates.displays`): what
    #: it defines covers its own uses, and another meaning there than the text's is asked
    #: about (Basile, 2026-11-21, "Table stands alone"; `_asked_of_displays`).
    displays: tuple[tuple[int, int], ...] = ()
    #: Where each heading runs, in order: Markdown's as `find_headings` finds them, a setext
    #: heading's underline with it, and LaTeX's as its reader does.
    headings: tuple[tuple[int, int], ...] = ()
    #: Whether the audit staged the file from a PDF, whose text pdftotext printed with a word
    #: broken at a line's end as two (`_rejoined`).
    from_pdf: bool = False
    #: For a PDF's text, where each line runs that G14 asks nothing of, a maths font read
    #: wrongly (`_garbled`), in order: `printed`, `spelt` and `code` hide it, and a short
    #: form's definition and use there are read (`_Definition.passed`, `_undue`).
    garbled: tuple[tuple[int, int], ...] = ()

    def __post_init__(self) -> None:
        self.starts = [region.start for region in self.regions]
        if not self.breaks:
            self.breaks = [index for index, char in enumerate(self.text) if char == "\n"]
        if self.stretch is None:
            self.stretch = (0, len(self.text))

    def region_at(self, offset: int) -> _Region:
        return self.regions[bisect_right(self.starts, offset) - 1]

    def line_of(self, offset: int) -> int:
        return bisect_left(self.breaks, offset) + 1

    def display_of(self, offset: int) -> tuple[str, int] | None:
        """The display whose own text `offset` stands in, as `_Mark.display` names it."""
        at = bisect_right(self.displays, (offset, len(self.text) + 1)) - 1
        if at < 0 or offset >= self.displays[at][1]:
            return None
        return (str(self.path), at)


def _file(
    order: int,
    path: Path,
    text: str,
    chain: list[Section],
    supplementary: bool,
    abstract_title: str | None = None,
    opens: bool | None = None,
    from_pdf: bool = False,
    running: Iterable[int] = (),
    displays: Iterable[tuple[int, int]] | None = None,
) -> _File:
    """A Markdown file read. `opens` where it is the first file of the paper or of the
    supplement, which a title page may open; by default, where `order` is 0. `from_pdf`
    where the audit staged it from a PDF, whose lines as pdftotext reads them hold no table,
    legend or note G14 can find, so none is a display of its own and all of it is the text's
    (DESIGN.md, Known gaps); unless `displays` gives where each display runs, `(first,
    last)` lines from 1, as for a PDF whose lines were rebuilt into paragraphs from where
    each word is set (`auditing.gates._staged_paragraphs`): each is read as a Word paper's
    display is. `running` are the lines, from 1, that a PDF the file was staged from repeats
    at the top or the foot of its pages (`auditing.pdf.PdfText.repeated`). A line of a PDF's
    text that a maths font read wrongly is asked nothing of (`_garbled`)."""
    headings = find_headings(text)
    hidden, code = _views(text)
    garbled = _garbled(text) if from_pdf else []
    if opens is None:
        opens = order == 0
    title_page = (title_page_end(hidden, headings, abstract_title) or 0) if opens else 0
    # A heading in capitals is not an abbreviation, and one that uses an abbreviation is
    # not where a reader expects it defined: the abbreviations are read without them.
    spans = [_heading_span(text, heading) for heading in headings]
    prose = _hide(hidden, spans).replace(NUL, " ")
    statements = _run_in_statements(hidden, headings)
    if from_pdf and displays is not None:
        statements = sorted({*statements, *_plain_statements(hidden, headings)})
    keywords = _keywords_lists(text, hidden, headings)
    named = _under_a_section(headings, chain)
    regions = _regions(headings, chain, supplementary=supplementary, abstract_title=abstract_title,
                       lists=unmarked_reference_lists(text), statements=statements,
                       keywords=keywords)  # fmt: skip
    undue = _united([*_run_in_named(hidden, headings), *keywords.items(),
                     *_keywords_lines(hidden), *_lines_at(text, running),
                     *_bold_headings(prose), *garbled])  # fmt: skip
    titled = [(heading.start, _heading_span(text, heading)[1], heading.level, heading.title)
              for heading in headings]  # fmt: skip
    # A glossary under a heading that names it, and one a paragraph of its own opens, as a
    # paper typed in Word has it with no title: "List of abbreviations and acronyms used".
    glossaries = glossary.united([*glossary.sections(titled, len(text)),
                                  *glossary.opened(prose, text, titled, _may_be_defined)])
    captions = tuple(glossary.markdown_captions(prose))
    # A PDF's text has a line to each of its lines and no blank line but around a heading, so
    # a block of it runs from heading to heading: one caption in it would make the section a
    # display of its own (window C of the real-paper corpus, row 6).
    displayed = None if from_pdf else (
        lambda paired: markdown_displays(text, prose, captions, _noted(text, paired), spans))
    if displays is not None:
        given = _lines_spanned(text, displays)
        displayed = lambda paired: given  # noqa: E731 - the same shape as above
    regions = _title_again(prose, text, regions)
    if from_pdf:
        regions = _unnamed_abstract(
            regions, abstracts.unnamed_end(hidden, headings, abstract_title))
        lines = abstracts.beside_lines(hidden, headings)
        regions = _set_apart(regions, lines,
                             lambda start, at: _of_line(hidden, start, at))  # fmt: skip
        undue = _united([*undue, *((start, abstracts.line_end(hidden, start))
                                   for start, _end in lines)])  # fmt: skip
    links = tuple(link_text_spans(text, in_spans=True))
    return _assembled(
        order, path, text, hidden, prose, regions,
        captions=captions,
        displayed=displayed,
        glossaries=glossaries,
        headed=bool(headings), supplementary=supplementary, code=code,
        tables=_markdown_tables(text),
        initials=_initials(prose, _contributions(hidden, titled, statements)),
        title_page=title_page, front=_front(hidden, headings, abstract_title), undue=undue,
        titles=_titles(hidden, spans, named), headings=tuple(sorted(spans)), from_pdf=from_pdf,
        garbled=tuple(garbled), links=links, labels=link_labels(text),
        spanned=_spanned(text, hidden, links),
    )  # fmt: skip


def _spanned(
    text: str, hidden: str, links: Iterable[tuple[int, int]]
) -> tuple[tuple[int, int, int], ...]:
    """Where each span's markup stands in `text`, as `text.attributes.span_markup` finds
    it, a span round a link's text among them (`links`): only a span whose brackets the
    mask leaves in `hidden`, not one in code or a comment."""
    return tuple(each for each in span_markup(text, links)
                 if hidden[each[0]] == "[" and hidden[each[1]] == "]")  # fmt: skip


#: The longest paragraph in bold read as a heading typed in Word, in characters.
_BOLD_HEADING_MOST = 150


def _bold_headings(prose: str) -> list[tuple[int, int]]:
    """Where each paragraph wholly in bold of `_BOLD_HEADING_MOST` characters or fewer runs,
    "**CAP-S**", "**Types of podcasts**": a heading typed in Word, which pandoc makes a
    heading only of a paragraph in a heading's style (decision D5, the author, 2026-11-27;
    docx-educ-B1). A use there owes no definition and is still a use (`_undue`)."""
    spans, start = [], 0
    for gap in (*_BLANK_LINE.finditer(prose), None):
        end = len(prose) if gap is None else gap.start()
        paragraph = prose[start:end].strip()
        if paragraph and len(paragraph) <= _BOLD_HEADING_MOST and _BOLD.fullmatch(paragraph):
            spans.append((start, end))
        if gap is not None:
            start = gap.end()
    return spans


def _noted(text: str, paired: list[int]) -> Callable[[int, int], bool]:
    """Whether the paragraph `[start, end)` of `text` is a display's note: it opens with a
    note's mark (`auditing.adjusted.NOTE_MARK`: "Note", "Abbreviations", a footnote's), or
    pairs a short form with its long form, "ICC: intraclass correlation", at one of
    `paired`, in order."""
    from manuscript_guard.auditing.adjusted import NOTE_MARK

    def noted(start: int, end: int) -> bool:
        at = bisect_left(paired, start)
        return NOTE_MARK.match(text, start) is not None or (at < len(paired) and paired[at] < end)

    return noted


def _titles(
    words: str, spans: Iterable[tuple[int, int]], named: frozenset[int]
) -> tuple[tuple[int, str], ...]:
    """Each heading's text in `words`, where it starts, every NUL a space: what a definition
    in a heading is read in, each heading on its own. Only a heading under one that names a
    section, whose starts are `named` (`_under_a_section`)."""
    return tuple((start, words[start:end].replace(NUL, " ")) for start, end in sorted(spans)
                 if start in named and words[start:end].strip(NUL + " \t\r\n"))  # fmt: skip


def _under_a_section(headings: Sequence[Heading], chain: Iterable[Section] = ()) -> frozenset[int]:
    """Where each heading starts that stands under a heading naming a section by the closed
    list (`section_name_alone`), "## Force and electromyography (EMG)" under the Methods:
    only such a heading defines (Basile, 2026-11-16, "Only under a named section"). A title,
    or any heading with none such over it, defines nothing, as before #698. `chain` are the
    headings a file opens under; `headings` have a `title`, a `level` and a `start`."""
    over = [(one.level, section_name_alone(plain_title(one.title)) is not None) for one in chain]
    found = set()
    for heading in headings:
        while over and over[-1][0] >= heading.level:
            over.pop()
        if any(named for _level, named in over):
            found.add(heading.start)
        over.append((heading.level, section_name_alone(plain_title(heading.title)) is not None))
    return frozenset(found)


def _in_titles(
    titles: Iterable[tuple[int, str]],
    links: Iterable[tuple[int, int]] = (),
    labels: frozenset[str] = frozenset(),
    spanned: Iterable[tuple[int, int, int]] = (),
) -> list[tuple[int, str, str]]:
    """The definitions in each heading of `titles` (`_titles`), at their places in the file,
    each read without the markup of the `links` in it, where in the file each link's text
    stands, nor of the spans of `spanned`, where each span's markup stands, and with the
    `labels` the file defines (`_definitions`)."""
    links, spanned = list(links), list(spanned)
    return [(start + at, short, long) for start, title in titles
            for at, short, long in _definitions(title, links=[
                (low - start, high - start) for low, high in links
                if start <= low and high <= start + len(title)], labels=labels, spanned=[
                (low - start, close - start, high - start) for low, close, high in spanned
                if start <= low and high <= start + len(title)])]  # fmt: skip


def _markdown_tables(text: str) -> tuple[tuple[int, int], ...]:
    """Where the lines of a Markdown file's tables run, each line from its start to its
    break: a pipe, a grid, a simple and a multiline table (`text.tables.table_lines`), read
    from the masked text, so that one in a fenced block or a comment is none."""
    lines = table_lines(kept_breaks(text, mask(text)))
    spans, at = [], 0
    for number, line in enumerate(text.split("\n")):
        if number in lines:
            spans.append((at, at + len(line)))
        at += len(line) + 1
    return tuple(spans)


#: The statements whose capitals are the authors' initials, by a word of the heading or the
#: label: "Authors' contributions", "CRediT authorship contribution statement", "Author
#: statement". Not the acknowledgements, the funding or the interests, whose capitals are
#: institutions as often as people, JAMA's "Additional contributions" among them, which are
#: its acknowledgements (round 2 of #611).
_CONTRIBUTED = re.compile(
    r"\b(?<!additional )(?:contributions?|contributors?(?:hip)?|author\s+statement)\b",
    re.IGNORECASE,
)
#: A bracket, round or square, on one line; and what may stand between the initials in one
#: that holds only initials: "(CD)", "(JB, CD)", "[JB and CD]", "(JB; CD)", "(JB & CD)".
_BRACKETED = re.compile(r"[(\[](?P<inside>[^()\[\]\n]{1,80})[)\]]")
_BETWEEN_INITIALS = " \t,;&"
#: An author's initials as a contributions statement writes them: two to four capitals,
#: "CD", "JMD", and "J-MD", which is taken whole and as "JMD", never as its parts: an `MD`
#: elsewhere is as often a mean difference.
_INITIALS_SPAN = range(2, 5)


def _people(prose: str, initials: frozenset[str]) -> frozenset[int]:
    """Where each word stands that is a person: an author's initials (`_initials`) in a
    bracket that holds nothing but such initials, "by a single author (CD)", "(JB and CD)".
    Anywhere else the letters are read as an abbreviation, since an author whose initials
    are AE would otherwise hide every undefined AE (DESIGN.md, Known gaps)."""
    if not initials:
        return frozenset()
    found: set[int] = set()
    for bracket in _BRACKETED.finditer(prose):
        inside = bracket.group("inside")
        named = [word for word in _WORD.finditer(inside) if word.group(0) != "and"]
        if not named or any(word.group(0) not in initials for word in named):
            continue
        # Nothing but the initials, "and" and the marks between them.
        if _WORD.sub("", inside).strip(_BETWEEN_INITIALS):
            continue
        found.update(bracket.start("inside") + word.start() for word in named)
    return frozenset(found)


def _contributions(
    hidden: str, titled: list[tuple[int, int, int, str]], statements: list[tuple[int, int]]
) -> list[tuple[int, int]]:
    """Where a contributions statement runs: the body of a heading that names one, to the
    next heading of its level or above, and a paragraph a bold label that names one opens
    (`_run_in_statements`)."""
    ordered = sorted(titled)
    spans = []
    for index, (_start, end, level, title) in enumerate(ordered):
        if _QUIET.search(title) and _CONTRIBUTED.search(title):
            stop = next((later[0] for later in ordered[index + 1 :] if later[2] <= level),
                        len(hidden))  # fmt: skip
            spans.append((end, stop))
    for start, end in statements:
        opening = _RUN_IN.match(hidden, start)
        if opening is not None and _CONTRIBUTED.search(_ESCAPE.sub(r"\1", opening["label"])):
            spans.append((start, end))
    return spans


def _initials(prose: str, spans: Iterable[tuple[int, int]]) -> frozenset[str]:
    """The authors' initials a contributions statement names, "JMD, BC and CD designed the
    study": each word of two to four capitals in it. In a bracket of initials anywhere in
    the paper, "by a single author (CD)", such a word is a person (`_people`)."""
    found = set()
    for start, end in spans:
        for word in _WORD.finditer(prose, start, end):
            letters = word.group(0).replace("-", "")
            if len(letters) in _INITIALS_SPAN and letters.isalpha() and letters.isupper():
                found.update((word.group(0), letters))
    return frozenset(found)


#: A Creative Commons licence's code alone in a bracket, "(CC BY)", "[CC BY-NC-ND]", where the
#: words before it, "Creative Commons Attribution License", hold the letters of CC.
_LICENCE = re.compile(r"[(\[]\s*(?P<code>CC\s+BY(?:-(?:NC|ND|SA))*)\s*[)\]]")


def _no_short_forms(raw: str) -> tuple[tuple[int, int], ...]:
    """Where a word stands, in the text as typed, that is no short form, though its letters
    read as one: a catalogue's designation, the form of "[KX92]30" (`_DESIGNATION`), and a
    name whose parts underscores join, "QMP_RATE" (`_JOINED_BY_UNDERSCORES`). In order."""
    spans = [*(found.span("form") for found in _DESIGNATION.finditer(raw)),
             *(found.span() for found in _JOINED_BY_UNDERSCORES.finditer(raw))]  # fmt: skip
    return _united(spans)


def _assembled(
    order: int,
    path: Path,
    text: str,
    hidden: str,
    prose: str,
    regions: list[_Region],
    *,
    titles: tuple[tuple[int, str], ...] = (),
    links: tuple[tuple[int, int], ...] = (),
    labels: frozenset[str] = frozenset(),
    spanned: tuple[tuple[int, int, int], ...] = (),
    **more,
) -> _File:
    """A file read: its regions, its definitions, and the texts each reading reads in. A
    glossary's entries are definitions, after those of its sentences, and one of them stands
    where a sentence's would. `titles` are the headings' texts (`_titles`): a definition in
    a heading counts as one in the text does (decision 29, the author, 2026-11-16), "Force
    and electromyography (EMG)", though no use in a heading is read. `links` are where each
    link's text stands, which defines nothing, and `labels` the labels the file defines
    (`_definitions`); a note's pairs are read without the links' markup too, so that a pair
    round a link's text, "[ROR](https://...): reporting odds ratio", makes the note one as
    it defines (round 1 of the review). `spanned` are where each span's markup stands, read
    as a link's is (Basile, 2026-11-28, "Span defines nothing")."""
    ends = [*(region.start for region in regions[1:]), len(text)]
    spans = list(zip(regions, ends, strict=True))
    references = [(region.start, end) for region, end in spans if region.scope is None]
    # A reference list is quiet too, so this hides it with the rest.
    quiet = [(region.start, end) for region, end in spans if region.quiet]
    captions, glossaries = more.get("captions", ()), more.get("glossaries", ())
    raw = more.get("typed") or text
    listed = [(entry.at, _stem(entry.short, entry.long), entry.long)
              for span in glossaries for entry in glossary.entries(prose, raw, span)
              if _may_be_defined(entry.short)]  # fmt: skip
    entries = {at for at, _short, _long in listed}
    headed = _in_titles(titles, links=links, labels=labels, spanned=spanned)
    sentences = [*_definitions(prose, raw, links, labels, spanned), *headed]
    unmarked = _unspanned(_unlinked(prose, links), spanned)
    paired = [*_paired(unmarked, raw), *_comma_pairs(unmarked)]
    # A designation and a name underscores join define nothing, whatever stands beside them.
    apart = _no_short_forms(raw)
    definitions = [each for each in (*(each for each in sentences if each[0] not in entries),
                                     *listed) if not _inside(apart, each[0])]  # fmt: skip
    # A heading's definition and a note's, "X = long form", may restate the text's, as a
    # caption's may (Basile, 2026-11-16, "As a restatement"; round 1 of #698).
    restated = {at for at, _short, _long in (*headed, *paired)}
    # Where each table's and figure's own text runs, its notes found by the pairs they hold.
    displayed = more.pop("displayed", None)
    if displayed is not None:
        more["displays"] = displayed(sorted(at for at, _short, _long in paired))
    restating = frozenset(at for at, _short, _long in definitions
                          if at in restated or _restates(captions, glossaries, at))  # fmt: skip
    citing = frozenset(at for at, short, _long in definitions
                       if organisations.cited(prose, at, short))  # fmt: skip
    codes = {found.start("code") for found in _LICENCE.finditer(prose)}
    licences = frozenset(at for at, _short, _long in definitions if at in codes)
    garbled = more.get("garbled", ())
    more["code"] = _hide(_set_aside(more.get("code", ""), references), garbled)
    return _File(
        in_headings=frozenset(at for at, _short, _long in headed),
        order=order,
        path=path,
        text=text,
        regions=regions,
        definitions=definitions,
        restating=restating,
        citing=citing,
        licences=licences,
        apart=apart,
        prose=prose,
        printed=_hide(hidden, [*references, *garbled]),
        spelt=_hide(hidden, [*quiet, *garbled]),
        **more,
    )


def _latex_read(root: Path, abstract_title: str | None) -> list[_File]:
    """A LaTeX manuscript as a reader meets it: the main text's document, then the
    supplement's, each in stretches in the order the build prints them, a file input where
    its `\\input` ends. So a word in the entry file after an `\\input` is read after the
    words of the file input there, as LaTeX prints it."""
    from manuscript_guard.text.latex.structure import read_document

    files: list[_File] = []
    for supplementary in (False, True):
        read: dict[str, _LatexFile] = {}
        document = read_document(root, supplementary=supplementary)
        for source, start, end in _stretches(document.sources):
            if source.path not in read:
                read[source.path] = _latex_file(source, supplementary, abstract_title)
            whole = read[source.path]
            outside = ((0, start), (end, len(source.text)))
            files.append(_assembled(
                len(files), root / source.path, whole.view, _hide(whole.words, outside),
                _hide(whole.untitled, outside).replace(NUL, " "), whole.regions,
                breaks=whole.breaks, stretch=(start, end), typed=source.text,
                unread=tuple(span for span in whole.unread if start <= span[0] < end),
                captions=whole.captions, glossaries=whole.glossaries,
                supplementary=supplementary, code=_hide(whole.code, outside),
                tables=whole.cells, initials=whole.initials, displays=whole.displays,
                front=_latex_front(source, whole.regions, start, end),
                undue=tuple(span for span in whole.undue if span[0] < end and span[1] > start),
                titles=tuple(title for title in whole.titles if start <= title[0] < end),
                headings=tuple(span for span in whole.headings if start <= span[0] < end),
            ))  # fmt: skip
    return files


def _latex_front(
    source: Source, regions: list[_Region], start: int, end: int
) -> tuple[int, bool] | None:
    """Where the paper's own text opens in the stretch `[start, end)` of a LaTeX file, with
    whether it opens on the Abstract (decision 28 and "No title page there"): where an
    abstract runs first, as the reader marks one (`Reading.abstracts`), what stands before it
    the title page; or a heading before it or with none, which makes no title page. None
    where the stretch holds neither."""
    starts = [region.start for region in regions]
    if regions[bisect_right(starts, start) - 1].text == ABSTRACT:
        return start, True
    abstract = next((region.start for region in regions if start <= region.start < end
                     and region.text == ABSTRACT), None)  # fmt: skip
    heading = next((heading.start for heading in source.reading.headings
                    if start <= heading.start < end and heading.end != -1), None)  # fmt: skip
    if abstract is not None and (heading is None or abstract <= heading):
        return abstract, True
    return None if heading is None else (heading, False)


@dataclass(frozen=True)
class _LatexFile:
    """What G14 reads of a LaTeX file, worked out once for each of its stretches: the file as
    Markdown writes it, `\\mg{results.key}` as `{{results.key}}`, which the notation reads a
    bound value in and a finding quotes; its words (`text/latex/words.py`), and less its
    headings' titles; its regions; where its lines break; and the words it cannot read."""

    view: str
    words: str
    untitled: str
    regions: list[_Region]
    breaks: list[int]
    unread: tuple[tuple[int, int], ...]
    #: Where its captions' text runs, and its glossaries' bodies.
    captions: tuple[tuple[int, int], ...] = ()
    glossaries: tuple[tuple[int, int], ...] = ()
    #: The text of its code, `\\verb` and `\\texttt`, as the reader masks it, NUL elsewhere.
    code: str = ""
    #: The authors' initials its contributions statement names (`_initials`).
    initials: frozenset[str] = frozenset()
    #: Where its tables' cells run (`_latex_cells`).
    cells: tuple[tuple[int, int], ...] = ()
    #: Where no use is owed a definition: its keywords lines and its statements typed as an
    #: environment or as AASTeX's `\\acknowledgments` (`_latex_statements`).
    undue: tuple[tuple[int, int], ...] = ()
    #: Its headings' texts, where each starts (`_titles`).
    titles: tuple[tuple[int, str], ...] = ()
    #: Where each table's own text runs (`gates.displays.latex_displays`).
    displays: tuple[tuple[int, int], ...] = ()
    #: Where each heading runs, in order, as the reader finds them.
    headings: tuple[tuple[int, int], ...] = ()


#: A note's text, `\\footnote` or `\\tablefootnote`, which a table's cell prints at the foot.
_NOTE_ARGUMENT = re.compile(
    r"\\(?:table)?footnote(?:text)?(?![A-Za-z])\s*(?:\[[^\[\]]*\]\s*)?\{")


def _latex_cells(
    source: Source, captions: Iterable[tuple[int, int]]
) -> tuple[tuple[int, int], ...]:
    """Where a LaTeX file's tables run (the reader's `tables`: a `tabular` and its kin), less
    the text of each caption and each footnote in them, which is prose: only the cells are no
    sentence (round 1 of #673, finding 2)."""
    from manuscript_guard.text.latex.printed import _arguments, _passed_over

    read, comments = _passed_over(source.reading)
    notes = [(opened + 1, closed) for begun, opened, closed
             in _arguments(source.text, _NOTE_ARGUMENT, 0, len(source.text), comments)
             if read(begun)]  # fmt: skip
    holes = sorted([*captions, *notes])
    cells: list[tuple[int, int]] = []
    for start, end in source.reading.tables:
        at = start
        for low, high in holes:
            if high <= at or low >= end:
                continue
            if low > at:
                cells.append((at, low))
            at = max(at, high)
        if at < end:
            cells.append((at, end))
    return tuple(cells)


def _latex_file(source: Source, supplementary: bool, abstract_title: str | None) -> _LatexFile:
    from manuscript_guard.text.latex.views import bindings, markdown_view
    from manuscript_guard.text.latex.words import _preamble, words

    seen = words(source)
    titles = [(heading.start, max(heading.end, heading.start))
              for heading in source.reading.headings]  # fmt: skip
    titled = [(heading.start, max(heading.end, heading.start), heading.level, heading.title)
              for heading in source.reading.headings]  # fmt: skip
    regions = _latex_regions(source, supplementary=supplementary, abstract_title=abstract_title)
    # A word in a reference list is none G14 skips: it reads no word there, and a typed
    # list's accented names were said unread (round 1 of step 7).
    starts = [region.start for region in regions]
    unread = tuple(span for span in seen.unread
                   if regions[bisect_right(starts, span[0]) - 1].scope is not None)  # fmt: skip
    # An RRID's accession is read neither as words nor as a name from the code.
    accessions = _rrids(source.reading.masked)
    captions = tuple(glossary.latex_captions(source))
    return _LatexFile(
        view=_hide(markdown_view(source, bindings(source)[0]), accessions),
        words=_hide(seen.text, accessions),
        untitled=_hide(seen.text, [*titles, *accessions]),
        titles=_titles(_hide(seen.text, accessions), titles,
                       _under_a_section(source.reading.headings)),
        regions=regions,
        breaks=[index for index, char in enumerate(source.text) if char == "\n"],
        unread=unread,
        captions=captions,
        cells=_latex_cells(source, captions),
        displays=latex_displays(source),
        headings=tuple(titles),
        glossaries=tuple(glossary.sections(titled, len(source.text))),
        initials=_initials(seen.text, _contributions(seen.text, titled, [])),
        code=_set_aside(_only(source.reading.masked, source.reading.code),
                        [*_preamble(source.reading), *source.reading.figures]),
        undue=_united([*_keywords_lines(seen.text), *_latex_statements(source),
                       *((start, abstracts.line_end(source.text, start))
                         for start, _end in abstracts.typed(source))]),
    )  # fmt: skip


#: A statement typed as an environment, `\\begin{acknowledgements}` (A&A's, revtex's),
#: `\\begin{funding}`, whose name is a statement's (`STATEMENT_TITLE`), to its `\\end`; and
#: AASTeX's `\\acknowledgments`, which prints the heading and takes no argument, to the next
#: heading, `\\appendix`, the reference list or the document's end.
_LATEX_STATEMENT = re.compile(
    r"\\begin\s*\{(?P<name>[A-Za-z]+)\*?\}|\\acknowledge?ments?(?![A-Za-z@])")
_LATEX_STATEMENT_ENDS = re.compile(
    r"\\(?:appendix|bibliography|printbibliography|begin\s*\{thebibliography\}"
    r"|end\s*\{document\})(?![A-Za-z@])")


def _latex_statements(source: Source) -> list[tuple[int, int]]:
    """Where each statement of a LaTeX file runs that no heading opens (`_LATEX_STATEMENT`),
    in its body and outside a comment and a definition's body."""
    from manuscript_guard.text.section_names import STATEMENT_TITLE

    reading, text = source.reading, source.text
    if reading.body_start < 0:
        return []
    passed = _united([*reading.comments, *reading.bodies])
    headings = sorted(heading.start for heading in reading.headings)
    found = []
    for opened in _LATEX_STATEMENT.finditer(text, reading.body_start):
        at = opened.start()
        if _inside(passed, at):
            continue
        name = opened.group("name")
        if name is not None:
            if not STATEMENT_TITLE.match(name):
                continue
            closed = re.compile(rf"\\end\s*\{{{name}\*?\}}").search(text, opened.end())
            found.append((at, closed.end() if closed else len(text)))
            continue
        ends = [len(text)]
        following = bisect_right(headings, at)
        if following < len(headings):
            ends.append(headings[following])
        stop = _LATEX_STATEMENT_ENDS.search(text, opened.end())
        if stop is not None:
            ends.append(stop.start())
        found.append((at, min(ends)))
    return found


def _stretches(sources) -> Iterator[tuple[Source, int, int]]:
    """Each stretch of each file, `(source, start, end)`, in the order the build prints them:
    a file up to an `\\input` it holds, the file input there, then the rest of it. `sources`
    are in the include tree's order, each file before the files it inputs; the author's
    packages, which no `\\input` reads, come last."""
    # A file input is text whatever the case of its suffix: `Methods.TEX`, which the file
    # list holds where the file system's names are not case-sensitive, is read as
    # `methods.tex` is (round 1 of step 7).
    texts = [source for source in sources if not _package(source)]
    queue = iter(texts)

    def of(source: Source) -> Iterator[tuple[Source, int, int]]:
        at = 0
        for cut in _input_ends(source):
            yield source, at, cut
            following = next(queue, None)
            if following is not None:
                yield from of(following)
            at = cut
        yield source, at, len(source.text)

    for source in queue:
        yield from of(source)
    for source in sources:
        if _package(source):
            yield source, 0, len(source.text)


def _package(source: Source) -> bool:
    """Whether a source is the author's package, `macros.sty`, which no `\\input` reads."""
    return source.path.lower().endswith(".sty")


def _input_ends(source: Source) -> list[int]:
    """Where each file the source inputs ends its `\\input`, in order: the include tree reads
    each file there, and lists it next."""
    return [end for end, _after in source.resumes]


def _read(
    project: Project,
    running: Mapping[str, Iterable[int]] | None = None,
    pdf: Collection[str] = (),
    displays: Mapping[str, Iterable[tuple[int, int]]] | None = None,
) -> list[_File]:
    """The manuscript as a reader meets it: the paper's files in printed order, then the
    supplement's. The abstract is the section the journal's profile names as one, where it
    names one ("Summary"), as G4 reads it. `running` gives, by a file's path under
    `manuscript/`, the lines a PDF it was staged from repeats at its pages' edges; `pdf`, by
    the same paths, the files the audit staged from a PDF; `displays`, by the same paths,
    where a rebuilt PDF's displays run."""
    from manuscript_guard.gates.journal import abstract_title
    from manuscript_guard.text.reader import LATEX, manuscript_format

    named = abstract_title(project)
    root = project.path("manuscript")
    if manuscript_format(root) == LATEX:
        return _latex_read(root, named)
    sources = source_files(root)
    paper = printed_order(
        [p for p in sources if not is_supplementary(root, p)], supplementary=False
    )
    supplement = printed_order(
        [p for p in sources if is_supplementary(root, p)], supplementary=True
    )
    files: list[_File] = []
    for document, supplementary in ((paper, False), (supplement, True)):
        chain: list[Section] = []
        for at, path in enumerate(document):
            text = read_text(path)
            lines = _running_at(running, root, path)
            shown = (tuple(_running_at(displays, root, path))
                     if displays and _staged_as(displays, root, path) else None)  # fmt: skip
            files.append(_file(len(files), path, text, chain, supplementary, named, at == 0,
                               from_pdf=_staged_as(pdf, root, path), running=lines,
                               displays=shown))  # fmt: skip
    return files


def _running_at(
    running: Mapping[str, Iterable[int]] | None, root: Path, path: Path
) -> Iterable[int]:
    """The running lines `running` gives for the file at `path` under `root`; none where it
    gives none, or the file is not under it."""
    if not running:
        return ()
    try:
        return running.get(path.relative_to(root).as_posix(), ())
    except ValueError:
        return ()


def _staged_as(names: Collection[str], root: Path, path: Path) -> bool:
    """Whether the file at `path` is one of `names`, paths under `root` as `running`'s are."""
    if not names:
        return False
    try:
        return path.relative_to(root).as_posix() in names
    except ValueError:
        return False


def _collect(files: list[_File], known: _Known) -> dict[str, _Scope]:
    beside = dict.fromkeys(region.text for file in files for region in file.regions
                           if region.beside)  # fmt: skip
    scopes = {ABSTRACT: _Scope(ABSTRACT),
              **{text: _Scope(ABSTRACT, beside=text) for text in beside},
              BODY: _Scope(BODY), SUPPLEMENT: _Scope(SUPPLEMENT)}  # fmt: skip
    scopes[ABSTRACT].unnamed = any(region.unnamed for file in files for region in file.regions)
    defined: set[str] = set()
    defining: set[tuple[int, int]] = set()

    for file in files:
        for offset, short, long in file.definitions:
            region = file.region_at(offset)
            # Nothing on the title page is a definition: its institutions' names are not
            # the paper's terms (Basile, 2026-11-12).
            if region.scope is None or _on_the_title_page(file, offset):
                continue
            # A heading defines only as a section's heading of the main text, the paper's
            # or the supplement's, and not in an Abstract (rounds 1 and 2 of #698).
            if offset in file.in_headings and region.scope == ABSTRACT:
                continue
            defined.add(short)
            defining.add((file.order, offset))
            scopes[region.text].defined.setdefault(short, []).append(
                _Definition(file.order, offset, region.quiet, file.display_of(offset), long,
                            offset in file.restating,
                            _rejoined(file.prose, offset, long) if file.from_pdf else (),
                            offset in file.licences or (
                                offset in file.citing
                                and organisations.names_an_author(short, long)),
                            offset in file.citing and not organisations.names(short, long),
                            _inside(file.garbled, offset))
            )

    # The authors' initials a contributions statement names, which are people in a bracket
    # of initials anywhere in the paper: "by a single author (CD)".
    initials = frozenset().union(*(file.initials for file in files))
    fronts = _fronts(files)
    for file in files:
        capitals = _in_capitals(file.prose)
        starts = [start for start, _end in capitals]
        people = _people(file.prose, initials)
        front = fronts.get(file.order, 0)
        for word in _WORD.finditer(_CLOCK.sub(lambda time: " " * len(time[0]), file.prose)):
            token = word.group(0)
            if token.islower() or token.isdigit():
                continue
            region = file.region_at(word.start())
            # A glossary's lines are its entries, and none of them is a use; nor is a word
            # of the title page, its departments, units and institutions.
            if (region.scope is None or _in_a_glossary(file, word.start())
                    or _on_the_title_page(file, word.start())):  # fmt: skip
                continue
            at = bisect_right(starts, word.start()) - 1
            shouted = at >= 0 and word.start() < capitals[at][1]
            undue = _undue(file, word.start(), region, front) or _authors_a_citation(
                file.prose, word.end())
            for within, short, is_defined in _forms(token, defined, known):
                offset = word.start() + within
                if (file.order, offset) in defining or _apart(file, word.start(), offset):
                    continue
                if not is_defined and offset in people:
                    continue
                # A word of a heading typed in capitals, or of a table's label, is a use of
                # what the manuscript defines and is not reported as undefined.
                if not is_defined and (region.quiet or shouted):
                    continue
                if not is_defined:
                    # `CO~2~`: the word is `CO`, and with its subscript it is a formula.
                    count = _SUBSCRIPT.match(file.prose, offset + len(short))
                    if count is not None and _formula(short + count.group(1)):
                        continue
                scopes[region.text].used.setdefault(short, []).append(
                    _Use(file.order, offset, region.quiet, file.display_of(offset), undue)
                )
    return scopes


#: A citation's year after its author, a comma between them or none: "NIH 2016a", "APA, 2020".
_YEAR_AFTER = re.compile(r"[ \t]*,?[ \t]*(?P<year>(?:1[89]|20)\d\d[a-z]?)(?![\w])")
#: How far a citation's bracket is looked for on either side of its author, in characters.
_CITATION_REACH = 300


def _authors_a_citation(prose: str, end: int) -> bool:
    """Whether the word ending at `end` is the author of a citation typed as text, its year
    after it: "(EOSC-HLEG, 2016)", which the typed-citation reading reads (`typed_citation`),
    and "(Kaye et al. 2009, NIH 2016a, NIH 2016b)", author-year citations a comma divides,
    which it does not: a bracket on one line whose author's part ends at its year
    (`_ends_its_part`) and whose every other part is an author and a year (`_citation_parts`,
    `_cited_part`) (Basile, 2026-11-27; docx-pharm-epi-A1; rounds 1 and 2 of #838).
    Such a use owes no definition, as a keywords line's does, and is a use (`_undue`)."""
    from manuscript_guard.gates.typed_citations import typed_citation

    year = _YEAR_AFTER.match(prose, end)
    if year is None:
        return False
    if typed_citation(prose, year.start("year"), year.end("year")) is not None:
        return True
    opened = prose.rfind("(", max(0, end - _CITATION_REACH), end)
    closed = prose.find(")", end, end + _CITATION_REACH)
    if opened < 0 or closed < 0 or ")" in prose[opened:end] or "\n" in prose[opened:closed]:
        return False
    if not _ends_its_part(prose, year.end("year")):
        return False
    # A list of citations: every other part of the bracket an author and a year, so "(IQR
    # 1850, 2010)" and "(ICD-10 2019, DSM-5 2013)" are none (round 1 of #838).
    parts = _citation_parts(prose[opened + 1 : closed])
    own = year.start("year") - opened - 1
    return len(parts) >= 2 and all(_cited_part(part) for start, part in parts
                                   if not start <= own <= start + len(part))  # fmt: skip


#: A part of a bracket that is the year of the author's part before it, a comma between:
#: "Kaye et al., 2009" (round 2 of #838).
_YEAR_PART = re.compile(r"\s*(?:1[89]|20)\d\d[a-z]?\s*")
#: A part that is a further letter of the year before it: "Kaye 2009a,b" (round 2 of #838).
_LETTER_PART = re.compile(r"\s*[a-z]\s*")
#: A year with its letter at the end of a part: "2009a".
_LETTERED_YEAR_END = re.compile(r"(?:1[89]|20)\d\d[a-z]\s*$")


def _citation_parts(inside: str) -> list[tuple[int, str]]:
    """The parts of a bracket a comma or a semicolon divides, each with where it starts in
    `inside`, a citation's own pieces kept together: a part ending in "et al." with the year
    after it, "Kaye et al., 2009", and a letter after a year with its letter, "Kaye 2009a,b"
    (round 2 of #838). A year alone after a citation's year, "(NIH 2016, 2017; Kaye 2009)",
    stays a part of its own: it cannot be told from "(IQR 1850, 2010)"."""
    parts: list[tuple[int, str]] = []
    start = 0
    for piece in re.split(r"([,;])", inside):
        if piece in (",", ";"):
            start += 1
            continue
        if parts and _continues(parts[-1][1], piece):
            parts[-1] = (parts[-1][0], f"{parts[-1][1]},{piece}")
        else:
            parts.append((start, piece))
        start += len(piece)
    return parts


def _continues(before: str, piece: str) -> bool:
    """Whether `piece` goes on the citation of the part `before` it (`_citation_parts`)."""
    if _YEAR_PART.fullmatch(piece):
        return before.rstrip().endswith("et al.")
    return bool(_LETTER_PART.fullmatch(piece)) and _LETTERED_YEAR_END.search(before) is not None


#: A part of a list of citations typed as text: an author, its words of letters, "et al." and
#: "&" among them, then a year: "Kaye et al. 2009", "NIH 2016a".
_CITED_PART = re.compile(
    r"\s*[^\W\d_](?:[^\W\d_]|['’.&-])*(?:\s+(?:[^\W\d_](?:[^\W\d_]|['’.&-])*|&))*,?\s+"
    r"(?:1[89]|20)\d\d[a-z]?(?:\s*,\s*[a-z])*\s*"
)


#: A span's brackets and attributes around a part, "[Holdren 2012]{.mark}" as pandoc writes
#: a citation Word highlighted, and emphasis: what is left is read (docx-pharm-epi-A1).
_PART_MARKUP = re.compile(r"\]\{[^{}\n]*\}|[\[\]*]")


def _cited_part(part: str) -> bool:
    """Whether a part of a bracket is an author-year citation typed as text (`_CITED_PART`),
    once a span's or emphasis's markup around it is set aside (`_PART_MARKUP`)."""
    return _CITED_PART.fullmatch(_PART_MARKUP.sub("", part)) is not None


def _ends_its_part(prose: str, at: int) -> bool:
    """Whether the year ending at `at` ends its part of the bracket: a comma, a semicolon or
    the close follows it, once the markup closing the part is passed (`_past_markup`)."""
    at = _past_markup(prose, at)
    return prose[at : at + 1] in (",", ";", ")")


#: The markup `_PART_MARKUP` sets aside, any run of it, and the spaces G14's text leaves where
#: a span's attributes were.
_MARKUP_RUN = re.compile(rf"(?:{_PART_MARKUP.pattern}|[ \t])*")


def _past_markup(prose: str, at: int) -> int:
    """Where the markup that closes a citation's part after its year ends: "[NIH 2016a]{.mark}"
    and "*NIH 2016a*" are the author's own part, highlighted or in italics (round 2 of #838)."""
    return _MARKUP_RUN.match(prose, at).end()


def _apart(file: _File, word: int, offset: int) -> bool:
    """Whether the short form at `offset`, in the word that starts at `word`, is a part of a
    designation or of a name underscores join (`_File.apart`): each part of a hyphenated
    word on its own, so "anti-QMP_RATE", which opens with a word, holds no use of QMP. `word`
    is not read here: it is there for the test that breaks this rule in place, by reading
    where the word starts instead (`BROKEN` in `tests/test_properties.py`)."""
    return _inside(file.apart, offset)


def _undue(file: _File, offset: int, region: _Region, front: int) -> bool:
    """Whether a use at `offset` stands where no definition is owed (Basile, 2026-11-16,
    decision 28): on the title page, before `front`, where the paper's own text opens
    (`_fronts`); in a statement (`_Region.statement`); in a keywords line or section, a LaTeX
    statement or a PDF's running line (`_File.undue`). Such a use asks no definition, is not
    counted, and comes before no definition; it is a use all the same, of a short form
    defined and not used again."""
    return offset < front or region.statement or _inside(file.undue, offset)


def _fronts(files: list[_File]) -> dict[int, int]:
    """By a file's `order`, where the title page in it ends: in the paper and in the
    supplement apart, where the first file in which something opens the paper (`_File.front`)
    opens it on the Abstract, each file before it is the title page whole, and that one up to
    there. None where it opens otherwise, or nothing does: where nothing names the Abstract
    there is no title page, and the text before the first heading is read as the paper's
    (Basile, 2026-11-16, "No title page there")."""
    ends: dict[int, int] = {}
    for supplementary in (False, True):
        document = [file for file in files if file.supplementary == supplementary]
        first = next((at for at, file in enumerate(document) if file.front is not None), None)
        if first is None or not document[first].front[1]:
            continue
        ends.update((file.order, len(file.text)) for file in document[:first])
        ends[document[first].order] = document[first].front[0]
    return ends


#: What a word broken at a line's end ends on: a hyphen, a hyphen proper or a soft hyphen.
_BREAKING = "-\N{HYPHEN}\N{SOFT HYPHEN}"
#: How far from a definition's short form its long form is looked for, besides its length.
_REJOIN_REACH = 400
#: The most breaks a long form is joined at in every way: two to the power of them.
_MOST_BREAKS = 4


def _rejoined(prose: str, offset: int, long: str) -> tuple[str, ...]:
    """`long` with each word a PDF broke at a line's end joined, in every way of joining
    the first `_MOST_BREAKS` of them; none where it holds no such break.

    pdftotext prints a word broken at a line's end as its first part, a hyphen, the line's
    end and the rest, "Chlamydia trachoma-\\ntis", and a compound broken at its own hyphen
    the same way, "self-\\nreported" (the real-paper corpus, row 7 of window C). The long
    form G14 reads joins its words with a space, "trachoma- tis"; it is found again in
    `prose` beside the short form at `offset`: in the bracket that opens after it where one
    does and the long form is there, "ROR (reporting odds ratio)", the first occurrence
    there (`_bracket_after`); otherwise the occurrence that ends nearest before it, or where
    none ends before it the one that starts nearest after it. Its words are read as they
    stand with what stands between them. A break is where a word ends on a hyphen and a
    line's end follows it.
    The long form as read keeps each break as a hyphen, which `_same_meaning` reads as a
    space, so each reading here joins some: two long forms are the same where any readings
    of them are. A hyphen and a space typed in a line is no break."""
    words = long.split()
    if len(words) < 2 or not any(word[-1] in _BREAKING for word in words[:-1]):
        return ()
    low = max(0, offset - len(long) - _REJOIN_REACH)
    high = min(len(prose), offset + len(long) + _REJOIN_REACH)
    found = list(re.finditer(r"\s+".join(map(re.escape, words)), prose[low:high]))
    if not found:
        return ()
    inside = _bracket_after(prose, offset)
    within = [match for match in found
              if inside is not None and inside[0] <= low + match.start() < inside[1]]  # fmt: skip
    nearest = within[0] if within else min(
        found, key=lambda match: _distance(low + match.start(), low + match.end(), offset))
    between = re.findall(r"\s+", nearest.group(0))
    breaks = [at for at, gap in enumerate(between)
              if words[at][-1] in _BREAKING and "\n" in gap][:_MOST_BREAKS]  # fmt: skip
    readings = []
    for chosen in range(1, 2 ** len(breaks)):
        joined = {at for bit, at in enumerate(breaks) if chosen >> bit & 1}
        reading = words[0]
        for at, word in enumerate(words[1:]):
            reading = reading[:-1] + word if at in joined else f"{reading} {word}"
        readings.append(reading)
    return tuple(readings)


#: The short form at a definition's place and a bracket opening after it, as "ROR
#: (reporting odds ratio)" stands: the long form is in that bracket.
_SHORT_THEN_BRACKET = re.compile(r"[^\s()\[\]]+[ \t]*[(\[]")


def _bracket_after(prose: str, offset: int) -> tuple[int, int] | None:
    """Where the text of the bracket that opens just after the short form at `offset` runs,
    from after its opening to its close or the text's end; None where none opens there."""
    opening = _SHORT_THEN_BRACKET.match(prose, offset)
    if opening is None:
        return None
    depth, at = 1, opening.end()
    while at < len(prose) and depth:
        depth += (prose[at] in _OPENING) - (prose[at] in _CLOSING)
        at += 1
    return opening.end(), at


def _distance(start: int, end: int, offset: int) -> tuple[int, int]:
    """How far the text from `start` to `end` stands from the short form at `offset`: text
    that ends before it comes first, by how far, then text that starts after it."""
    if end <= offset:
        return (0, offset - end)
    return (1, max(0, start - offset))


def _alike(one: _Definition, other: _Definition) -> bool:
    """Do two definitions give the same meaning: their long forms, or a reading of one with
    a word a PDF broke at a line's end joined (`_rejoined`)."""
    return any(_same_meaning(first, second) for first in (one.long, *one.rejoined)
               for second in (other.long, *other.rejoined))  # fmt: skip


#: What `_same_meaning` reads as a hyphen, and so as a space: a hyphen-minus, a hyphen
#: proper and a non-breaking hyphen, wherever they stand, in text from any format.
_READ_AS_HYPHENS = "-\N{HYPHEN}\N{NON-BREAKING HYPHEN}"


def _same_meaning(one: str, other: str) -> bool:
    """Do two long forms give the same meaning: the same words in any case, each hyphen
    read as a space (`_READ_AS_HYPHENS`), less an article before them and an `s` after."""

    def plain(long: str) -> str:
        words = re.sub(f"[{_READ_AS_HYPHENS}\\s]+", " ", long.lower()).strip()
        for article in _ARTICLES:
            if words.startswith(article):
                words = words[len(article) :]
        return words.rstrip("s")

    return plain(one) == plain(other)


def _told_before(mark: _Definition, told: Iterable[_Definition]) -> bool:
    """Whether the meaning `mark` gives is one of `told`'s, the definitions whose meanings
    were already reported as another than the first."""
    return any(_alike(mark, each) for each in told)


def _given_again(
    short: str, definitions: list[_Definition], stands
) -> list[tuple[_Definition, str, str]]:
    """Each definition of `short` after the first that is a finding, with its message and
    hint: one that gives another meaning than the first, wherever it stands; and one that
    gives the same meaning again, unless a caption or a glossary gives it, which may restate
    what the text defines, or none of the text's own came before it. `definitions` are in
    the order they stand; `stands(mark, here)` names where `mark` stands, seen from `here`.

    Each other meaning is reported once, where it is first given: a later definition with a
    meaning already reported is not reported again, so one long form a paper gives in each
    of six table notes is one finding and not six (`_told_before`). A definition on a line G14
    asks nothing of (`_Definition.passed`) is reported neither way, and its meaning is not
    told by it, so the next definition to give it is reported (round 2 of #1087)."""
    first = definitions[0]
    given: _Definition | None = None
    told: list[_Definition] = []
    found = []
    for again in definitions:
        if again is not first and not _alike(first, again):
            if not again.passed and not _told_before(again, told):
                told.append(again)
                found.append((
                    again,
                    # The long forms quoted as typed: `repr` doubled a backslash an escape
                    # had, "d\'Intérêt" (the author's audit, 2026-11-11).
                    say("{short} is defined as '{long}' here and as '{first}' {place}", short=short,
                        long=again.long, first=first.long, place=stands(first, again)),
                    say("one short form, one meaning: a reader keeps the first"),
                ))  # fmt: skip
        elif (again is not first and not again.restates and not again.passed
                and given is not None):  # fmt: skip
            found.append((
                again,
                say("{short} is defined again; it was defined {place}", short=short,
                    place=stands(given, again)),
                say("define an abbreviation once and use the short form after that"),
            ))  # fmt: skip
        if given is None and not again.restates:
            given = again
    return found


#: Whether a table's or a figure's definition counts for a use outside it where the text
#: defines the form nowhere, as a definition there did before "Table stands alone": it does
#: (Basile, 2026-11-22, "Still counts"), so a use in the text whose only definition is a
#: table's note is defined, or used before it is defined, and not asked about.
_DISPLAYS_DEFINE_FOR_THE_TEXT = True


def _may_stand_undefined(short: str, known: _Known) -> bool:
    """Whether `short` is a form of the statistical list that the journal does not ask
    defined (`_asked`), which owes no definition wherever the paper defines it."""
    return short in _statistical() and short in known


def _quiet_later(short: str, known: _Known, covering: list[_Definition]) -> bool:
    """Whether a use of `short` before `covering`, the definitions a use outside a display is
    held to, is no use before its definition: where `short` may stand undefined
    (`_may_stand_undefined`) and only a table's or a figure's own text defines it, as SD in
    docx-psych-C4's table note; the running text's definition, RMSE in tex-cs-lg-1's, is owed
    at first use (Basile, 2026-11-27, "Narrow it to displays")."""
    return _may_stand_undefined(short, known) and all(
        mark.display is not None for mark in covering)


def _covering(definitions: Iterable[_Definition]) -> list[_Definition]:
    """The definitions of one form, in order, that a use outside a display defining it is
    held to: the text's, and where the text gives none, the displays'
    (`_DISPLAYS_DEFINE_FOR_THE_TEXT`)."""
    definitions = list(definitions)
    text = [mark for mark in definitions if mark.display is None]
    return text if text or not _DISPLAYS_DEFINE_FOR_THE_TEXT else definitions


def _loose(uses: Iterable[_Use], definitions: Iterable[_Definition]) -> list[_Use]:
    """The uses no definition of their own table or figure covers: those in the text, and
    those in a display that does not define the form."""
    defining = {mark.display for mark in definitions if mark.display is not None}
    return [use for use in uses if use.display is None or use.display not in defining]


def _meant(definitions: list[_Definition]) -> list[_Definition]:
    """`definitions` of one form in one text less the citations that give it no second meaning:
    a bracket with a citation's year whose words hold its letters and do not name it, "and/or
    data files whenever feasible (AERA, 2024)", where the text defines the form otherwise and
    with another meaning (Basile, 2026-11-29). Each still defines the form, so no use beside
    it changes; a table's or a figure's own are compared as before (rounds 1 and 2 of #878)."""
    text = [mark for mark in definitions if mark.display is None]
    named = {mark.long: mark for mark in text if not mark.unnamed}
    if not named:
        return definitions
    alike: dict[str, bool] = {}
    for mark in text:
        if mark.unnamed and mark.long not in alike:
            alike[mark.long] = any(_alike(mark, each) for each in named.values())
    return [mark for mark in definitions
            if not mark.unnamed or mark.display is not None or alike[mark.long]]


def _given_again_apart(
    short: str, definitions: list[_Definition], stands
) -> list[tuple[_Definition, str, str, bool]]:
    """`_given_again` on the text's definitions of `short` together, and on each table's
    or figure's apart (Basile, 2026-11-21, "Table stands alone"), each a warning; and the
    displays' other meanings than the text's, each a question (`_asked_of_displays`). The
    findings in the order their definitions stand, each with whether it is asked."""
    groups: dict[tuple[str, int] | None, list[_Definition]] = {}
    for mark in definitions:
        groups.setdefault(mark.display, []).append(mark)
    found = [(*each, False) for group in groups.values()
             for each in _given_again(short, group, stands)]  # fmt: skip
    # A definition its own display already gives another meaning to is warned of there, or
    # was where that meaning was first given in it, and is not asked about besides (rounds 1
    # and 2 of #759).
    warned = frozenset(id(mark) for display, group in groups.items() if display is not None
                       for mark in group[1:] if not _alike(group[0], mark))
    found += [(*each, True) for each in _asked_of_displays(short, definitions, stands, warned)]
    return sorted(found, key=lambda each: each[0].key)


def _asked_of_displays(
    short: str, definitions: list[_Definition], stands, warned: frozenset[int] = frozenset()
) -> list[tuple[_Definition, str, str]]:
    """Each definition of `short` in a table's or a figure's own text that gives another
    meaning than every one the text gives, asked about where that meaning is first given in
    a display, once (Basile, 2026-11-22, "Ask, don't drop"). A display that gives the text's
    meaning again says nothing, and two displays are not compared with each other, so where
    the text defines the form nowhere nothing is asked. `definitions` are in order; one
    whose `id` is in `warned` gives another meaning than its own display's first, which
    that display is warned of, and is passed over here, so the next display to give its
    meaning is asked about; so is one on a line G14 asks nothing of (`_Definition.passed`,
    round 2 of #1087). `stands(mark, here, beside)` names
    where `mark` stands, seen from `here`, with `beside` for the same line."""
    text = [mark for mark in definitions if mark.display is None]
    if not text:
        return []
    told: list[_Definition] = []
    found = []
    for mark in definitions:
        if (mark.display is None or id(mark) in warned or mark.passed
                or any(_alike(mark, each) for each in text)):  # fmt: skip
            continue
        if _told_before(mark, told):
            continue
        told.append(mark)
        # The text's definition may stand later on this line, a LaTeX float typed on one line
        # before the sentence (round 1 of #759).
        beside = say("earlier on the same line" if text[0].key < mark.key
                     else "later on the same line")  # fmt: skip
        found.append((
            mark,
            say("{short} is defined as '{long}' here, in a table's or a figure's own text, and "
                "as '{first}' {place} in the text: is it the same thing?", short=short,
                long=mark.long, first=text[0].long, place=stands(text[0], mark, beside)),
            say("a table or a figure may define a form for itself; where it means what the text "
                "does, give the text's long form there too, and where it means something else, "
                "give it another short form"),
        ))  # fmt: skip
    return found


def _headless(files: list[_File]) -> Finding | None:
    """The note that the main text of a Markdown manuscript has no heading at all, so that
    its abstract and its sections are read as one text; None where it has one."""
    paper = [file for file in files if file.headed is not None and not file.supplementary]
    if not paper or any(file.headed for file in paper):
        return None
    return Finding(
        gate=GATE,
        code="no-headings",
        severity=INFO,
        message="the manuscript has no headings, so its abstract and main text are read as "
        "one; abbreviation-redefined is not reported",
        path=paper[0].path,
        hint="give each section a Markdown heading, `# Abstract`, `# Methods`: a line in bold "
        "is not one",
        subject=paper[0].path.name,
        sentence=NONE,
    )


def _says_headless(stage: str | None) -> bool:
    """Whether the `no-headings` note is said at this stage: once, at drafting (Basile,
    2026-10-23), when the sections are being written. At any other stage, or where `check`
    gave none, the paper is still read as one text, and the note is not said."""
    return stage == DRAFTING


def _judge(files: list[_File], known: _Known, root: Path, stage: str | None = None) -> Report:
    """The findings, from files already read, at `stage` where one is given. Apart from
    `check_language` so that what it costs can be measured on a manuscript of any size
    without writing one to disk."""
    scopes = _collect(files, known)

    def where(mark: _Mark) -> str:
        file = files[mark.order]
        try:
            shown = file.path.relative_to(root).as_posix()
        except ValueError:
            shown = str(file.path)
        return f"{shown}:{file.line_of(mark.offset)}"

    def together(mark: _Mark, here: _Mark) -> bool:
        """Whether `mark` and `here` stand on the same line of the same file, which the place
        would name as though it were another (corpus round, 2026-10-23: "defined later at
        main.tex:158" of a use on line 158)."""
        one, other = files[mark.order], files[here.order]
        return one.path == other.path and one.line_of(mark.offset) == other.line_of(here.offset)

    def placed(mark: _Mark, here: _Mark, beside: Said) -> Said:
        """Where `mark` stands, said from `here`: `beside` where the two are `together`."""
        return beside if together(mark, here) else say("at {place}", place=where(mark))

    def listed(mark: _Mark) -> bool:
        """Whether `mark` stands in a list of abbreviations, whose entries are said as such
        (the author's audit, 2026-11-11: "defined later at ... Conclusions, paragraph 26" of
        the list at the end, and "write '...' out and drop the short form" of its entries)."""
        return _in_a_glossary(files[mark.order], mark.offset)

    def finding(code: str, mark: _Mark, short: str, message: str, hint: str,
                asked: bool = False) -> Finding:  # fmt: skip
        """G14's warning on `short` at `mark`, in the scope read now, or its question where
        `asked`: its key's subject is the form and the scope, "HR@abstract" (`keys`), and its
        sentence the one `mark` stands in, which only a definition given again keeps
        (`keys.PAPER_LEVEL`)."""
        file = files[mark.order]
        return (Question if asked else Finding)(
            gate=GATE,
            code=code,
            severity=INFO if asked else WARN,
            message=message,
            path=file.path,
            line=file.line_of(mark.offset),
            context=context(file.text, mark.offset, len(short)),
            hint=hint,
            subject=f"{short}@{scope.part}",
            sentence=None if code != "abbreviation-redefined" else placed_in(
                file.text, mark.offset, file.supplementary),
            at=mark.offset,
            span=(mark.offset, mark.offset + len(short)),
        )

    findings: list[Finding] = []
    # Each short form used and not defined: its form, how the question lists it, and G14's
    # warning on it, made one question at the end (`_one_question`).
    undefined: list[tuple[str, Said, Finding]] = []
    everything: set[str] = set()
    defined_anywhere: set[str] = set()
    title_paged = _on_title_pages(files)
    headless = _headless(files)
    if headless is not None and _says_headless(stage):
        findings.append(headless)

    for text, scope in scopes.items():
        everything.update(scope.defined, scope.used)
        defined_anywhere.update(scope.defined)

        for short, definitions in scope.defined.items():
            definitions.sort(key=lambda mark: mark.key)
            first = definitions[0]
            uses = sorted(scope.used.get(short, ()), key=lambda mark: mark.key)
            # A use where no definition is owed, a title page's or a statement's, is no
            # use before the definition (Basile, 2026-11-16, decision 28); nor is a use in a
            # table or a figure that defines the form itself, wherever it does (Basile,
            # 2026-11-21, "Table stands alone"). The others are held to the text's.
            owed = [use for use in _loose(uses, definitions) if not use.undue]
            covering = _covering(definitions)
            # A form the statistical list lets stand undefined, where the journal does not
            # ask it defined, is not used before a later definition that only a table's or a
            # figure's own text gives (decision D2, the author, 2026-11-27, "Narrow it to
            # displays": the statistical list only, and the running text's later definition
            # is owed at first use, as the shipped list's and G2's names are).
            before = (bool(covering) and bool(owed) and owed[0].key < covering[0].key
                      and not _quiet_later(short, known, covering))  # fmt: skip

            if before and all(listed(mark) for mark in covering):
                # Defined only in the list of abbreviations, after this use: the text owes
                # the long form at first use as well, as most journals ask. Where the text
                # spells it out too, after the list, it is defined later there, as before
                # (review of #634).
                findings.append(
                    finding(
                        "abbreviation-used-before-defined",
                        owed[0],
                        short,
                        say("{short} is used here and not spelt out; only the list of "
                            "abbreviations defines it, {place}", short=short,
                            place=placed(covering[0], owed[0], say("on the same line"))),
                        "spell it out where it first appears, the long form then the short "
                        "form in brackets: most journals ask for that besides the list",
                    )
                )
            elif before:
                findings.append(
                    finding(
                        "abbreviation-used-before-defined",
                        owed[0],
                        short,
                        say("{short} is used here, and defined later on the same line"
                            if together(covering[0], owed[0]) else
                            "{short} is used here, and defined later at {place}", short=short,
                            place=where(covering[0])),
                        "define an abbreviation where it first appears: the long form, then "
                        "the short form in brackets",
                    )
                )

            # Without headings nothing tells the abstract from the main text, so a
            # definition the abstract repeats would be reported as one given twice.
            meant = _meant(definitions)
            for again, message, hint, asked in [] if headless and scope.name == BODY else (
                _given_again_apart(
                    short,
                    meant,
                    lambda mark, here, beside=_EARLIER: placed(mark, here, beside),
                )
            ):
                findings.append(finding("abbreviation-redefined", again, short, message, hint,
                                        asked))

            # A funder or a society named in full with its acronym, once, is how those
            # statements are written; nothing later is expected to use it.
            if first.passed:
                continue
            if not uses and not first.quiet and all(listed(mark) for mark in definitions):
                # An entry of the list of abbreviations nothing else uses: the list's to drop,
                # not the text's to write out. Its use on the title page is one: the list
                # covers the title page's units and institutions too (Basile, 2026-11-12,
                # "Yes, count it"). It is the only use the title page makes.
                if short not in title_paged.get(scope.name, ()):
                    findings.append(
                        finding(
                            "abbreviation-unused",
                            first,
                            short,
                            # Not "nowhere else": another entry of the list may use it, and
                            # the list's lines are no uses (review of #634).
                            say("{short} is in the list of abbreviations and not used in the "
                                "{part} as G14 reads it", short=short, part=_PART_SAID[scope.name]),
                            "take it out of the list, unless a table, a figure, another entry "
                            "of the list or the supplementary material uses it: tables and "
                            "figures are not read here",
                        )
                    )
            # Nor is an organisation's in the citations that name it and nothing else, and a
            # citation of it by the form alone is a use (Basile, 2026-11-29); nor is a
            # licence's code (Basile, 2026-11-30, "Build the safe form").
            elif (not uses and not first.quiet and not all(mark.cites for mark in definitions)
                    and len(meant) == len(definitions)
                    and not _leaned_on(scopes, text, short)):  # fmt: skip
                asked = _holds_a_digit(short)
                # The author's answer that it is a name, which ends the question (`_A_SYMBOL`).
                if asked and short in known.own:
                    continue
                findings.append(
                    finding(
                        "abbreviation-unused",
                        first,
                        short,
                        say("{short} is defined and not used again in the {part} as G14 reads "
                            "it. {question}" if asked else
                            "{short} is defined and not used again in the {part} as G14 reads it",
                            short=short, part=_PART_SAID[scope.name], question=_A_SYMBOL),
                        _A_SYMBOL_ANSWERED if asked else
                        say("write '{long}' out and drop the short form, unless a table or a "
                            "figure uses it: those are not read here; the title page uses it, and "
                            "is not read for abbreviations"
                            if short in title_paged.get(scope.name, ()) else
                            "write '{long}' out and drop the short form, unless a table or a "
                            "figure uses it: those are not read here", long=first.long),
                        asked=asked,
                    )  # fmt: skip
                )

        for short, uses in scope.used.items():
            if short in known or _covering(scope.defined.get(short, ())):
                continue
            if scope.name == SUPPLEMENT and _covering(scopes[BODY].defined.get(short, ())):
                continue
            # A use among the acknowledgements, on the title page, in a keywords line or a
            # PDF's running line counts as a use, and is not where a reader is owed the
            # definition (Basile, 2026-11-16, decision 28); a use in a table or a figure
            # that defines the form is defined there.
            uses = sorted((use for use in _loose(uses, scope.defined.get(short, ()))
                           if not use.undue), key=lambda mark: mark.key)  # fmt: skip
            if not uses:
                continue
            # As G14 reads it: not a figure's caption or a LaTeX `comment` (DESIGN.md, Known
            # gaps), so a use or a definition there is not counted (corpus round, 2026-11-10).
            abstract_defines = scope.name == BODY and any(
                short in each.defined for each in scopes.values() if each.name == ABSTRACT)
            one = finding(
                UNDEFINED,
                uses[0],
                short,
                say("{short} is used {times} in the {part} as G14 reads it, and not defined "
                    "there; the abstract defines it, and is read apart from the paper"
                    if abstract_defines else
                    "{short} is used {times} in the {part} as G14 reads it, and not defined there",
                    short=short, times=how_often(len(uses)), part=_PART_SAID[scope.name]),
                "define it at first use, or list it in quotes under `language: "
                "known_abbreviations:` in paper.yaml if this journal's readers take it "
                "for a word or a name",
            )
            findings.append(one)
            undefined.append((short, _form_said(short, where(uses[0]), scope.name,
                                                abstract_defines), one))  # fmt: skip

    return Report(
        tuple(_one_question(findings, undefined)),
        {"abbreviations_read": len(everything), "abbreviations_defined": len(defined_anywhere)},
    )


#: What is asked of a short form with a digit in it, defined and not used again
#: (`_holds_a_digit`).
_A_SYMBOL = say("Is it a name given once, as a gene's symbol is, to list among the abbreviations "
                "your readers know, or a short form to drop?")  # fmt: skip
#: How it is answered: a list the project keeps, `--known` in an audit, or the text changed.
_A_SYMBOL_ANSWERED = (
    "a name stays: list it in quotes under `language: known_abbreviations:` in paper.yaml, or "
    "give it to an audit's --known, to be asked no more; an abbreviation is written out where "
    "it is defined and its short form dropped, unless a table or a figure uses it")
#: The code of G14's question on the short forms used and never defined.
UNDEFINED = "abbreviation-undefined"
#: The parts read apart from each other, as a finding names them.
_PART_SAID = {
    ABSTRACT: say("abstract", "a part of the paper"),
    BODY: say("main text"),
    SUPPLEMENT: say("supplement"),
}
#: Where a definition stands that comes before another on its line.
_EARLIER = say("earlier on the same line")
#: How the question is answered: by the author, form by form.
#: In quotes: unquoted, YAML reads NO, ON and YES as booleans, and the list then holds
#: "False" (round 1 of #701).
ASK_HINT = ("list those your readers know, in quotes, under `language: known_abbreviations` in "
            "paper.yaml, and define the others at their first use, the long form then the "
            "short form in brackets")  # fmt: skip


@dataclass(frozen=True)
class Asked(Question):
    """G14's one question on the short forms a paper uses and never defines, at the first
    one's first use: whether any needs defining, where no exact rule can tell a short form
    that does from a name, a designation or an everyday form (Basile, 2026-11-16, decision
    30: 82% of those the judges read in the corpus were). `forms` holds each form with what
    G14 says of it, at its first use, in G14's reading order: the abstract, the main text,
    the supplement, and in each by first use."""

    forms: tuple[tuple[str, Finding], ...] = ()

    def as_dict(self) -> dict:
        out = {key: value for key, value in super().as_dict().items() if key != "forms"}
        out["forms"] = [with_said({
            "form": form, "message": warning.message,
            "path": None if warning.path is None else str(warning.path),
            "line": warning.line, "context": warning.context, "key": warning.key,
        }) for form, warning in self.forms]  # fmt: skip
        return out

    def keyed(self) -> Keyed:
        """The question's key stands for the list, `G14|abbreviation-undefined|-|-`; each
        form keeps the key its warning had."""
        return Keyed(self.gate, self.code, NONE)


def _form_said(short: str, place: str, part: str, abstract_defines: bool) -> Said:
    """How the question lists a form used and not defined, first at `place`: with the part it
    is in where that is read apart from the main text, or that the abstract alone defines it."""
    if abstract_defines:
        return say("{short} at {place} (the abstract defines it, and is read apart from the "
                   "paper)", short=short, place=place)  # fmt: skip
    if part == ABSTRACT:
        return say("{short} at {place} (in the abstract)", short=short, place=place)
    if part == SUPPLEMENT:
        return say("{short} at {place} (in the supplement)", short=short, place=place)
    return say("{short} at {place}", short=short, place=place)


def _one_question(
    findings: list[Finding], undefined: list[tuple[str, Said, Finding]]
) -> list[Finding]:
    """`findings` with the warnings on the short forms used and not defined made one question
    (`Asked`) where the first of them stood; as they were where there is none. `undefined`
    holds each warning with its form and how the question lists it."""
    if not undefined:
        return findings
    first = undefined[0][2]
    count = len({form for form, _said, _warning in undefined})
    message = say("{count} short form is used and never defined as G14 reads the paper: "
                  "{forms}. Do any of them need defining?" if count == 1 else
                  "{count} short forms are used and never defined as G14 reads the paper: "
                  "{forms}. Do any of them need defining?", count=count,
                  forms=[said for _form, said, _warning in undefined])  # fmt: skip
    question = Asked(gate=GATE, code=UNDEFINED, message=message, path=first.path,
                     line=first.line, span=first.span, context=first.context, hint=ASK_HINT,
                     forms=tuple((form, warning) for form, _said, warning in undefined))
    taken = {id(warning) for _form, _said, warning in undefined}
    out: list[Finding] = []
    for one in findings:
        if id(one) == id(first):
            out.append(question)
        elif id(one) not in taken:
            out.append(one)
    return out


def check_language(
    project: Project,
    stage: str | None = None,
    results: Results | None = None,
    running: Mapping[str, Iterable[int]] | None = None,
    pdf: Collection[str] = (),
    displays: Mapping[str, Iterable[tuple[int, int]]] | None = None,
) -> Report:
    """The five readings of the manuscript: its abbreviations, the terms it keeps to, its
    spelling, its notation and the names from its code; and where its prose is in a script
    none of them reads. `stage` is the one `check` runs at, which decides whether
    `no-headings` is said and whether a name from the code fails. `results` are the
    analysis's, read from the project where they are not given. `running` gives, by a file's
    path under `manuscript/`, the lines from 1 that a PDF the audit staged it from repeats at
    the top or the foot of its pages, where no use of a short form is owed its definition;
    `pdf` names, by the same paths, the files the audit staged from a PDF, whose notation is
    read as pdftotext prints it, and whose long forms are compared with a word broken at a
    line's end joined (`_rejoined`); `displays`, by the same paths, where each display of a
    PDF whose lines were rebuilt into paragraphs runs, `(first, last)` lines from 1
    (`auditing.gates._staged_paragraphs`), read as a Word paper's displays are."""
    files = _read(project, running, pdf, displays)
    passages = [Passage(file.path, file.text, file.printed, file.line_of) for file in files]
    from_pdf = frozenset(file.path for file in files if file.from_pdf)
    prose = [Prose(file.path, file.text, file.printed, file.code, file.line_of, file.tables,
                   file.headings)
             for file in files]  # fmt: skip
    # A contributions statement names its roles as CRediT spells them and a funding
    # statement is worded by the funder, so the spelling is read without those sections.
    # The vocabulary is read in them: a term the author gave up is the author's there too.
    spelt = [Passage(file.path, file.text, file.spelt, file.line_of) for file in files]
    paper = project.root / PAPER_FILE
    return (
        _judge(files, _known(project), project.root, stage)
        .merge(judge_vocabulary(passages, project.vocabulary, paper))
        .merge(
            judge_spelling(spelt, project.english_variant, project.accepted_spellings, paper)
        )
        # A P value in an acknowledgement is the author's, so this one reads them all.
        .merge(judge_notation(passages, from_pdf))
        .merge(judge_code_names(prose, _code_names(project, results), stage))
        # And where the prose is in a script none of the readings is written for, said once
        # for each file, which a LaTeX file read in stretches is again here.
        .merge(judge_scripts(_whole(files)))
        .merge(_not_read(files))
    )


def language_edits(project: Project) -> list[Edit]:
    """The exact edits G14's readings would make (`corrections.py`), the manuscript read as
    `check_language` reads it: each abbreviation defined and not used again written out,
    each word of the other English respelt, and the notation set as the manuscript's own."""
    files = _read(project)
    passages = [Passage(file.path, file.text, file.printed, file.line_of) for file in files]
    spelt = [Passage(file.path, file.text, file.spelt, file.line_of) for file in files]
    return (abbreviation_edits(files, _known(project))
            + spelling_edits(spelt, project.english_variant, project.accepted_spellings)
            + notation_edits(passages))  # fmt: skip


def abbreviation_edits(files: list[_File], known: _Known) -> list[Edit]:
    """Each abbreviation `abbreviation-unused` says is defined and not used again, written
    out where it is defined, at every place: "the reporting odds ratio (ROR)" becomes "the
    reporting odds ratio", and "ROR (reporting odds ratio)" becomes "reporting odds ratio",
    with a capital where it opens a sentence (the author, 2026-11-11). Only where the
    bracket holds the one form and nothing more; not an entry of a list of abbreviations,
    which the list is to drop; not a definition among the acknowledgements, where a funder
    is named in full with its acronym; not the main text's where the supplementary
    material uses the form, which the main text's definition serves (round 1 of #645); and
    not a form with a digit in it, which is asked about (`_holds_a_digit`)."""
    edits = []
    scopes = _collect(files, known)
    for name, scope in scopes.items():
        for short, definitions in scope.defined.items():
            definitions = sorted(definitions, key=lambda mark: mark.key)
            if (scope.used.get(short) or definitions[0].quiet or definitions[0].passed
                    or _holds_a_digit(short)
                    or all(mark.cites for mark in definitions)
                    or len(_meant(definitions)) < len(definitions)):  # fmt: skip
                continue
            if _leaned_on(scopes, name, short):
                continue
            for mark in definitions:
                file = files[mark.order]
                if _kept(file, mark):
                    continue
                edit = _written_out(file, mark, short)
                edits += [edit] if edit is not None else []
    return edits


#: "a" or "an" before a short form, which was chosen for how the short form is said: "an
#: SAE (serious adverse event)" written out would read "an serious adverse event". Across
#: a line break, a no-break space, a LaTeX tie or a mark of emphasis or quotation as well
#: (round 2 of #645).
_AN_ARTICLE = re.compile(rf"(?<![\w-])an?[\s~{re.escape(_QUOTES)}]+\Z", re.IGNORECASE)


def _after_an_article(text: str, at: int) -> bool:
    """Is the short form at `at` after "a" or "an", which no edit puts right (rounds 1 and
    2 of #645)?"""
    return _AN_ARTICLE.search(text, max(0, at - 16), at) is not None


def _runs_on(text: str, end: int) -> bool:
    """Does a square bracket closing just before `end` run on into a link's address, a
    reference or a span's attributes, "[ROR](https://...)", "[HR]{.smallcaps}" (round 1 of
    #645)? A link's text and a span's define nothing since Basile's decisions of 2026-11-28,
    "A link defines nothing" and "Span defines nothing", so no edit meets either; this keeps
    a bracket pandoc prints whose edit would run the long form into what follows it, braces
    that are no attributes, "[HR]{see below}", or a label nothing defines, "[HR][none]". A
    round bracket is no link's: "(ROR)[@smith2020]" is a definition and a citation (round 2
    of #645)."""
    return text[end - 1 : end] == "]" and text[end : end + 1] in ("(", "[", "{")


def _takes_a_capital(long: str) -> bool:
    """Does the long form take the capital of a sentence it opens: not where its first word
    keeps a case of its own, "mRNA vaccine" (round 2 of #645)."""
    return long.split()[0].islower()


def _holds_a_digit(short: str) -> bool:
    """Whether `short` is one a paper may give once for what it names, the symbol of a gene
    or a protein beside its name, "cannabinoid receptor 1 (CNR1)", and never use: one with a
    digit in it, defined and not used again, is asked about and not warned of (Basile,
    2026-11-29, "Report as a question"; of those judged in the corpus, 15 were no fault and
    6 were, 2D, HIV-1 and RQ1 among them, and nothing in the form tells them apart)."""
    return any(character.isdigit() for character in short)


def _kept(file: _File, mark: _Definition) -> bool:
    """Is the definition at `mark` one no edit writes out: a funder's among the
    acknowledgements, named in full with its acronym, or an entry of a list of
    abbreviations, which the list is to drop?"""
    return mark.quiet or mark.passed or _in_a_glossary(file, mark.offset)


def _leaned_on(scopes: dict, name: str, short: str) -> bool:
    """Is the main text's definition of `short` what the supplementary material's use of it
    leans on, so that it is used after all (rounds 1 and 2 of #645)? Not where the
    supplementary material defines it itself (round 3 of #645). And a definition in an
    Abstract no heading names, of a form the main text defines or uses: what stands before
    the Abstract's own first line is read with it, so the form may be a title page's, "the
    Antwerp Police Department (APD)" of pdf-socio-A3's thanks."""
    if scopes[name].unnamed:
        return short in scopes[BODY].used or short in scopes[BODY].defined
    supplement = scopes[SUPPLEMENT]
    return name == BODY and bool(supplement.used.get(short)) and short not in supplement.defined


def _written_out(file: _File, mark: _Definition, short: str) -> Edit | None:
    """The edit that drops the short form of one definition, or None where it is not one
    of the two shapes an edit is sure of."""
    text, at, long = file.text, mark.offset, mark.long
    end = at + len(short)
    if text[at:end] != short or not long:
        return None
    passage = Passage(file.path, file.text, file.printed, file.line_of)
    bracket = text[at - 1 : at] + text[end : end + 1]
    if (bracket in ("()", "[]") and text[at - 2 - len(long) : at - 1] == long + " "
            and not _runs_on(text, end + 1)):  # fmt: skip
        return Edit("abbreviation-unused", passage, at - 2, end + 1, "",
                    (at - 2 - len(long), end + 1))  # fmt: skip
    after = f" ({long})"
    if text[end : end + len(after)] == after and not _after_an_article(text, at):
        opens = opens_a_sentence(text, at) and _takes_a_capital(long)
        spelt = long[:1].upper() + long[1:] if opens else long
        return Edit("abbreviation-unused", passage, at, end + len(after), spelt,
                    (at, end + len(after)))  # fmt: skip
    return None


def _code_names(project: Project, results: Results | None) -> Names:
    """The names the code-name reading looks for: the keys of the results, the labels of
    the dictionary's variables by their names, and the words the paper keeps. A dictionary
    that cannot be read gives no names here; G12 reports what is wrong with it."""
    if results is None:
        results, _report = load_results(project.path("results"))
    dictionary, _report = load_dictionary(project)
    labels = {} if dictionary is None else {v.name: v.label for v in dictionary.variables}
    return Names(frozenset(results.values), labels, frozenset(project.code_names_kept))


def _whole(files: list[_File]) -> list[Passage]:
    """Each file once, in the order it is first read, its stretches put back together."""
    stretches: dict[Path, list[_File]] = {}
    for file in files:
        stretches.setdefault(file.path, []).append(file)
    passages = []
    for path, parts in stretches.items():
        printed = "".join(part.printed[part.stretch[0] : part.stretch[1]]
                          for part in sorted(parts, key=lambda part: part.stretch))  # fmt: skip
        passages.append(Passage(path, parts[0].text, printed, parts[0].line_of))
    return passages


def _not_read(files: list[_File]) -> Report:
    """Once for each LaTeX file, how many of its words hold an accent command over no letter,
    which the reader cannot write as a letter, and so G14 does not read."""
    unread: dict[Path, list[tuple[_File, tuple[int, int]]]] = {}
    for file in files:
        unread.setdefault(file.path, []).extend((file, span) for span in file.unread)
    findings = []
    for path, found in unread.items():
        if not found:
            continue
        file, (start, end) = min(found, key=lambda each: each[1])
        typed = file.typed or file.text
        findings.append(Finding(
            gate=GATE, code="tex-words-not-read", severity=WARN, path=path,
            message=say("{count} word here holds an accent command over no letter, and G14 does "
                        "not read it: the first is {typed}" if len(found) == 1 else
                        "{count} words here hold an accent command over no letter, and G14 does "
                        "not read them: the first is {typed}", count=len(found),
                        typed=repr(typed[start:end])),
            line=file.line_of(start), context=context(typed, start, end - start),
            hint="put the accent over its letter, `\\'{e}` rather than `\\'{}e`, or type the "
            "accented letter as itself: the file is read as UTF-8",
            subject=path.name, sentence=NONE,
        ))  # fmt: skip
    return Report(tuple(findings))
