"""Auditing a paper that was never written with this toolkit.

`manuscript-guard check` works because the manuscript source contains bindings: a
results-derived number cannot be written as a literal, so nothing passes by coincidence.
An existing paper has no bindings. Every number is a literal, and the only question that can
be asked is the weak one: does this number appear anywhere in the outputs?

That question is much less useful than it sounds, and the honest thing is to say so with a
measurement rather than a disclaimer. In the project that preceded this one, set-membership
checking of exactly this kind was measured and found near-vacuous: with the analysis outputs
as the backing set, **100% of integers up to 100 and 97% of integers up to 1000 already
matched something**, and of fifteen deliberately corrupted headline numbers it detected
none.

So this audit reports two things, and the second is not optional:

* the numbers in the paper that match nothing — the actual candidates for a stale value;
* **what a match is worth in this particular project**, computed from the backing set the
  user supplied, so a clean report cannot be mistaken for a clean paper.

It is a triage tool for existing work. For a paper being written, bind the numbers instead.
"""

from __future__ import annotations

import bisect
import codecs
import csv
import io
import json
import math
import os
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import NamedTuple

from manuscript_guard.auditing.own_reports import written_by
from manuscript_guard.auditing.spreads import binary_means, whole_number_sd
from manuscript_guard.classify import UNCLASSIFIED, Classifier
from manuscript_guard.findings import cut, on_one_line
from manuscript_guard.keys import MAIN, Notice, digest, in_table, placed
from manuscript_guard.paths import file_identity
from manuscript_guard.safexml import COMPOUND_FILE, compound_file_said, is_compound_file
from manuscript_guard.said import say
from manuscript_guard.stats.granularity import described as described_mean
from manuscript_guard.stats.granularity import names, possible, table_means
from manuscript_guard.stats.intervals import (
    ASYMMETRY,
    asymmetry,
    described_against,
    described_asymmetry,
    described_outside,
    outside_interval,
    p_against,
    reported_intervals,
)
from manuscript_guard.stats.margins import over_n, sums_off
from manuscript_guard.stats.margins import said as said_recovered
from manuscript_guard.stats.reported import described, judge, reported_tests
from manuscript_guard.stats.shares import described as described_share
from manuscript_guard.stats.shares import off, table_shares
from manuscript_guard.text import east_asian
from manuscript_guard.text import reference_lists as _reference_lists
from manuscript_guard.text.blocks import Unprinted, heading_shaped, scannable, section_breaks
from manuscript_guard.text.comments import unclear_comment_lines
from manuscript_guard.text.docx import NotADocx, is_docx, read_docx_text, typed_heading_levels
from manuscript_guard.text.fences import unclear_fence_lines
from manuscript_guard.text.masking import NUL, front_matter_end, kept_breaks, mask
from manuscript_guard.text.once import texts_once
from manuscript_guard.text.reference_lists import (
    Listed,
    ends_a_list_alone,
    entries_from,
    is_bibliography_heading,
    is_no_entry,
)
from manuscript_guard.text.tables import Table, markdown_tables
from manuscript_guard.text.tokens import DIGIT, Atom, find_atoms, trim, written

PAPER_SUFFIXES = {".docx", ".md", ".txt", ".markdown", ".tex", ".pdf"}
#: What a folder given as a paper is searched for: a PDF in a folder is a figure, or a
#: copy of the paper beside its source, as often as it is the paper, and is read only
#: where it is named (`auditing.pdf`).
FOLDER_SUFFIXES = PAPER_SUFFIXES - {".pdf"}
BACKING_SUFFIXES = {".json", ".csv", ".tsv", ".txt", ".yaml", ".yml", ".md"}
FIGURE_SUFFIXES = {".svg", ".pdf"}

# A leading minus is part of the number. U+2212 is always one: it can only be a minus. A
# hyphen or an en dash is one only where it can be a sign: at the start, or after a space,
# an opening bracket, a table pipe, `=`, `:`, `,`, `$`, a comparison, a dash, or another
# hyphen or a slash, as in "-0.72--0.30", which R's `paste0(lo, "-", hi)` writes. Anywhere
# else it joins two things: "0.72-0.82", "0.72–0.82" and "50%-60%" are ranges, "2019-03-04"
# a date, "x-5" a name. Listed rather than excluded, because the first version excluded
# digits, letters and points, and read "50%-60%" as 50 and -60; the second left out the
# hyphen and the slash, so "−0.72-−0.30" in a paper matched an interval running to +0.30;
# and the third read an en dash only as a range, so "–0.51" copied from a typeset PDF, or
# LaTeX's `$-0.51$`, went into the outputs as 0.51.
# With no sign at all, -0.51 in the outputs went in as 0.51, so a paper quoting it correctly
# never matched and a paper printing 0.51 for it did.
# A number may start at its point, as APA writes a p or an r: ".661" is 0.661. It needed a
# digit first, so "p = .661" in the outputs went in as 661, and the paper's .661 never
# matched. A point after a letter, a digit, an underscore or another point is no such start:
# "a.0.b" and "results.json" are names, "1.2.7" a version, "...5" an ellipsis.
_SIGN_MAY_FOLLOW = r"\s(\[{|*=:;,<>~/$\u00b1\u2264\u2265\u2013\u2014\"'\u201c\u2018\-"
_NUMBER = re.compile(
    rf"(?:(?<![^{_SIGN_MAY_FOLLOW}])[-\u2013]|\u2212)?"
    r"(?:\d[\d,\u202f\xa0]*(?:\.\d+)?|(?<![\w.])\.\d+)(?:[eE][+-]?\d+)?"
    # And what multiplies it in Chinese, Japanese or Korean, "46万", with what follows, "3万5千":
    # as printed it is another number than 46, and found where the outputs print it so.
    rf"(?:{east_asian.MULTIPLIED}(?:\d[\d,]*(?:\.\d+)?)?)*"
)

# `--` between digits is a separator and a minus in every format, Markdown included,
# although pandoc renders it as an en dash in Markdown prose. Reading it as pandoc does meant
# knowing where pandoc does and does not: fenced, indented and inline code, HTML comments.
# Each gap in that knowledge flipped a sign in code, where R's output puts "-0.72--0.30"
# meaning -0.30, or swallowed prose. This way every misreading is a false alarm: a Markdown
# range written "2010--2019" reports -2019 as not found.


# Digests, ids and hashes, stripped from backing text before numbers are extracted. Two
# reasons: a hex run like "4e308" parses as an overflowing float, and, worse, the digit
# fragments inside hashes would join the backing set and make every match likelier, quietly
# inflating the very statistic this module exists to report honestly.
_OPAQUE = re.compile(
    r"\b[0-9a-fA-F]{16,}\b|\b[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\b"
)
#: And the decimals of a number, which are no identifier however many the outputs print: Python
#: prints 93% of the numbers between 0 and 1 at 16 or more, and 16/31, 0.5161290322580645, was
#: read as the 0 before its point; so was one of 15 and an exponent, whose letter is a sixteenth
#: hexadecimal digit, 5.161290322580645e-05. Only where the number stands alone: the digits after a
#: version's points, or a digest's with a point before it, stay an identifier's.
_IDENTIFIER_OR_DECIMAL = re.compile(
    r"(?P<decimal>(?<![\w.])\d{0,15}\.(?:\d{16,}|\d{12,}[eE][-+]?\d{1,3})"
    r"(?!\.?\w))|" + _OPAQUE.pattern
)
_MAX_DIGITS = 24


@dataclass
class Candidate:
    text: str
    normalised: str
    source: Path
    line: int
    context: str
    #: Its offset in the text read, and the digest of its sentence, which make its key in
    #: `--json` with the number as typed (`keys`).
    at: int | None = None
    sentence: str | None = None


@dataclass
class Disagreement:
    """A test statistic whose P, as the paper prints it, does not follow from it, or an
    estimate whose interval, or the P beside it, does not fit it; or a mean and its SD that
    show skewed data, `code` saying which (`auditing.skew`)."""

    source: Path
    line: int
    message: str
    context: str
    code: str = "does-not-fit"
    #: What its key in `--json` is made of (`keys`): the statistic as typed, with what is
    #: wrong of it where one statistic can be wrong in several ways, the digest of its
    #: sentence and its offset there. None where the reader that makes it gives none.
    subject: str | None = None
    sentence: str | None = None
    at: int | None = None


class Unwritten(NamedTuple):
    """A file an audit was asked for and could not write: the option, the path and why."""

    option: str
    path: Path
    why: str


@dataclass
class AuditReport:
    papers: tuple[Path, ...] = ()
    backing_files: tuple[Path, ...] = ()
    backing_values: set[str] = field(default_factory=set)
    matched: list[Candidate] = field(default_factory=list)
    #: Each number found in the outputs only as a rounding of one there: the outputs carry it
    #: at more places than the paper prints it, "3.8" for 3.84. Listed apart from `matched`
    #: and not counted by --strict, as the Abstract against Results lists its own roundings:
    #: a paper that prints fewer places than its analysis stores is printing, not a defect.
    rounded: list[Candidate] = field(default_factory=list)
    #: The outputs' numbers a number of the paper is looked for among as a rounding
    #: (`auditing.roundings.Roundings`), None where nothing was compared.
    roundings: object = None
    #: Each percentage found in the outputs only as a proportion there, 38% for 0.382, with
    #: the proportion (#888). A weaker match still, since no unit of the outputs is read:
    #: listed apart and not counted by --strict.
    as_percentage: list[tuple[Candidate, str]] = field(default_factory=list)
    #: The outputs' numbers it is looked for among (`auditing.percentages.Percentages`).
    percentages: object = None
    unmatched: list[Candidate] = field(default_factory=list)
    classified: int = 0
    unreadable: list[str] = field(default_factory=list)
    #: Outputs named in --against that were not read, or not read as what they claimed to be.
    skipped: list[str] = field(default_factory=list)
    #: Each Word 97-2003 document (.doc) found in a folder given as a paper, which is not
    #: read, with what to do about it. A note: the papers beside it were audited, so
    #: --strict does not count it. A .doc named on its own is in `unreadable`.
    passed_over: list[str] = field(default_factory=list)
    #: Stretches of a paper that were read and deliberately not audited: the reference list.
    not_audited: list[str] = field(default_factory=list)
    #: How a .docx's or a Markdown paper's headings were read where no heading style or
    #: Markdown heading gave them: from its titles in bold, or not at all (`_headings_said`).
    headings: list[str] = field(default_factory=list)
    #: Numbers found nowhere, on lines taken for reference entries by their shape. Listed
    #: apart from `unmatched`, where volumes and pages would bury the findings, but listed:
    #: four review rounds each found a caption some shape accepted.
    reference_like: list[Candidate] = field(default_factory=list)
    #: Each name with a digit in it that is in no output, "GPT-4": listed apart as well, since
    #: a name is no quantity, and not counted by --strict (`auditing.names`, #887).
    names: list[Candidate] = field(default_factory=list)
    #: Each test whose P does not follow from its statistic. No backing set is needed for
    #: these, and they are listed apart: --strict does not count them.
    disagreements: list[Disagreement] = field(default_factory=list)
    #: Each of those that may fit after all, asked of the author instead (`auditing.adjusted`):
    #: a P larger than its statistic gives, in a paper that says its P values are adjusted,
    #: a P a one-sided test gives, in a paper that says its tests are one-sided, and a share
    #: off its column's n, in a table that says its shares are weighted.
    arithmetic_asked: list = field(default_factory=list)
    #: The rows --whole-numbers named, and how many means were read in them.
    whole_numbers: tuple[str, ...] = ()
    means_read: int = 0
    #: Each mean of whole numbers whose n is too large for the places it is printed to.
    means_not_assessable: list[Disagreement] = field(default_factory=list)
    #: Each label --whole-numbers gave under which no mean was read: no table row's label
    #: holds it, or no cell of those rows is a mean under a column that names its n.
    whole_numbers_unfound: list[str] = field(default_factory=list)
    #: The SDs of those means held to them by GRIMMER, and each that cannot go with its
    #: mean and n; the rows --binary named, the means and SDs read in them for DEBIT, each
    #: pair that cannot be of numbers each 0 or 1, and each label under which none was read;
    #: and why each spread of either held to nothing was, one reason a spread
    #: (`auditing.spreads`).
    sds_read: int = 0
    sds_off: list[Disagreement] = field(default_factory=list)
    sds_passed_over: list[str] = field(default_factory=list)
    binary: tuple[str, ...] = ()
    binary_read: int = 0
    binary_off: list[Disagreement] = field(default_factory=list)
    binary_unfound: list[str] = field(default_factory=list)
    binary_passed_over: list[str] = field(default_factory=list)
    #: The rows --non-negative named (`audit(non_negative=...)`), whose means and SDs are of
    #: a variable that cannot be negative; how many were read in them, each named row not
    #: read and why, and each label under which nothing was (`auditing.skew`).
    non_negative: tuple[str, ...] = ()
    spreads_read: int = 0
    non_negative_unread: list[Disagreement] = field(default_factory=list)
    non_negative_unfound: list[str] = field(default_factory=list)
    #: Whether outputs were given. Without them no number is compared, and `uncompared`
    #: counts the numbers that would have been.
    compared: bool = True
    uncompared: int = 0
    #: Each paper's reference list, counted (`auditing.references.Census`).
    references: list = field(default_factory=list)
    #: What was asked of the registries (`auditing.references.Looked`), with --lookup;
    #: None where nothing was to be.
    lookups: list | None = None
    #: Each entry with no DOI and no PMID, sorted, and what Crossref's search by its title
    #: found (`auditing.by_title.Searched`), with --lookup; None without it.
    titles: list | None = None
    #: Why --lookup looked nothing up, where it reached no registry before any answered and
    #: the lookup cache held nothing (`lookup.http.Watch.offline`); "" where it ran, or was not
    #: asked for.
    unreached: str = ""
    #: G6 and G14 on each paper (`auditing.gates.GateRun`).
    gates: list = field(default_factory=list)
    #: Each LaTeX entry's tree as it was read (`auditing.latex.Tree`).
    trees: list = field(default_factory=list)
    #: Each total of a table whose printed counts do not add up to it (`stats.margins`),
    #: and each characteristic whose categories add up to more than their column's n. Exact
    #: arithmetic: --strict counts them. Categories over their n by no more than rounding
    #: weighted counts can make are in `over_n_rounding`, a note --strict does not count.
    sums_off: list[Disagreement] = field(default_factory=list)
    over_n: list[Disagreement] = field(default_factory=list)
    over_n_rounding: list[Disagreement] = field(default_factory=list)
    #: Each count held back that a total beside it gives away, by a printed total
    #: (`recovered`, which --strict counts) or only by its column's n (`recovered_by_n`,
    #: which it does not: the n is their total only where none of the column lacks them).
    recovered: list[Disagreement] = field(default_factory=list)
    recovered_by_n: list[Disagreement] = field(default_factory=list)
    #: The data custodian's minimum, `--minimum-cell-count`; None where none was given, and
    #: a count held back is then taken to hide every count from one up to its bound.
    minimum: int | None = None
    #: How many lists were read as flows (`stats.flows`); each flow whose arithmetic does
    #: not hold, which --strict counts; and what was allowed for or passed over in one, or
    #: found and not read, which it does not.
    flows_read: int = 0
    #: Of them, those under a heading, or after a caption or a paragraph, that names a flow.
    flows_named: int = 0
    flows_broken: list[Disagreement] = field(default_factory=list)
    flow_notes: list[Disagreement] = field(default_factory=list)
    #: The Abstract against what the paper reports (`auditing.abstract.AbstractRead`).
    abstract: object = None
    #: The titles of the headings the author says hold the paper's results, `--results`: a
    #: Results heading to the Abstract against Results alone (`auditing.abstract.placed`).
    results_named: tuple[str, ...] = ()
    #: G4 held to the journal's profile, `--journal` (`auditing.journal.JournalRun`); None
    #: where no profile was given.
    journal: object = None
    #: What each .docx holds besides its text (`auditing.document.DocumentFacts`), where a
    #: reader option was given.
    documents: list = field(default_factory=list)
    #: The causal words of `--design` (`auditing.causal.CausalRead`), the cited sentences of
    #: `--cited` (`auditing.cited.CitedRead`) and the self-citation count
    #: (`auditing.selfcite.SelfCitation`); None where not asked for.
    causal: object = None
    cited: object = None
    #: The tables of baseline characteristics with P values, `--design trial`
    #: (`auditing.baseline.BaselineRead`); None where not asked for.
    baseline: object = None
    self_citation: object = None
    #: Each PDF read, by its path (`auditing.pdf.PdfText`): what its places are said by.
    pdfs: dict = field(default_factory=dict)
    #: Each .docx read, by its path: where each line of its text stands, its section and its
    #: paragraph (`auditing.paragraphs.Paragraphs`), what its places are said by.
    places: dict = field(default_factory=dict)
    #: The package `--package` names, held to its own manifest (`auditing.package.PackageRead`).
    package: object = None
    #: Whether a reader option was given (`auditing.READER_FLAGS`), and the paper is then taken
    #: as sent in confidence: no finding of it is given a skill or a command.
    in_confidence: bool = False
    #: The files asked for that could not be written (`cli_checking`): the audit goes on
    #: without each, and says so.
    not_written: list[Unwritten] = field(default_factory=list)
    #: Each registration number the papers name outside their reference lists
    #: (`auditing.registration.Named`), and, with `--lookup`, what their registries hold
    #: (`auditing.registration.RegistrationRun`); None where nothing was asked.
    registered: list = field(default_factory=list)
    registration: object = None
    #: How much of each kind the audit read, for the report draft's checks that found
    #: nothing: "tables", "headings", "tests", "intervals" and "shares".
    read: dict = field(default_factory=dict)

    @property
    def placers(self) -> dict:
        """What says each place of a paper whose lines are not the reader's: a PDF's page
        and line, a .docx's section and paragraph, by the paper's path."""
        return {**self.places, **self.pdfs}

    @property
    def examined(self) -> int:
        return (
            len(self.matched) + len(self.rounded) + len(self.as_percentage)
            + len(self.unmatched) + len(self.reference_like) + len(self.names)
            + self.classified + self.uncompared
        )


#: How many characters of its line a number's quote holds on each side of it, at most.
AROUND = 60
#: The word a quote opens with, and the one it ends with, where another stands beside it.
_FIRST_WORD = re.compile(r"\s*\S+\s+(?=\S)")
_LAST_WORD = re.compile(r"\S(\s+\S+\s*)\Z")


def around(atom: Atom, width: int = AROUND) -> str:
    """The words around a number on its line, as the report quotes them: up to `width`
    characters each side, cut at a space, "..." where the line goes on. The line's first
    140 characters were quoted, and a number past them was not in its own quote (the
    author's audit, 2026-11-10: the Abstract, a paragraph to a line in a .docx)."""
    line = atom.line_text
    start, end = atom.start - atom.line_start, atom.end - atom.line_start
    first, last = max(0, start - width), min(len(line), end + width)
    if first and (word := _FIRST_WORD.match(line, first, start)):
        first = word.end()
    if last < len(line) and (word := _LAST_WORD.search(line, end, last)):
        last = word.start(1)
    return on_one_line(("..." if start > width else "") + cut(line, last, first)
                       + ("..." if end + width < len(line) else ""))  # fmt: skip


def normalise_number(text: str) -> str:
    """A comparable form: no thousands separators, no trailing zeros, no sign noise.

    Sign noise is how a sign is spelled — U+2212, a hyphen or a leading en dash, `+0.51`,
    `-0.00` — and never the sign itself. -0.51 and 0.51 are different numbers, and a paper
    printing one for the other is exactly what an audit is for.
    """
    cleaned = east_asian.folded(text).replace(",", "").replace(" ", "")
    cleaned = cleaned.replace("\xa0", "").replace("−", "-").rstrip("%")
    cleaned = re.sub(r"^\u2013(?=\.?\d)", "-", cleaned)
    if len(cleaned) > _MAX_DIGITS:
        return cleaned
    try:
        value = float(cleaned)
    except (ValueError, OverflowError):
        return cleaned
    if not math.isfinite(value):
        return cleaned
    if value == int(value) and abs(value) < 1e15:
        return str(int(value))
    return repr(round(value, 10)).rstrip("0").rstrip(".")


#: An atom made of numbers and the characters that join them: "0.72–0.82", "2000-3999",
#: "77/412", "1.2 ± 0.3". Deliberately not general — an atom carrying any letter but the `x`
#: that joins two numbers and those of `_FOLD` and `_TO` is left alone, because splitting one
#: would let an email address or a model name match on whatever digit it happens to contain,
#: and a false match is worse than an unexplained number.
#:
#: A short statistical label closed up against its own number — "n=8,393", "p=0.03", "df=2" —
#: is stripped first. Written with spaces it is already two tokens and reads correctly;
#: written closed up it is one atom that no longer looks like a number at all, and on a real
#: paper's supplements thirty numbers were reported unexplained for that reason alone.
#: Bounded to three letters, so it strips a label and never a word.
#:
#: Either bound may carry a sign, "−0.72–−0.30" or "-0.72–0.30", and `_NUMBER` reads a minus
#: as a sign only where it cannot be the separator.
#:
#: Each segment's first digit has one place it can match: no digits before it. Written as
#: `[\d…]*\d[\d…]*`, the required digit could sit anywhere in a run, and the work multiplied
#: per segment: 100 s for a 72-character hyphenated token.
_LABELLED = re.compile(r"^[A-Za-z]{1,3}\s*=\s*")
_COMPOUND = re.compile(
    r"^[-−–]?[.,%\s\xa0]*\d[\d.,%\s\xa0]*"
    r"(?:[-–—/\xb1:x\xd7][-−]?[.,%\s\xa0]*\d[\d.,%\s\xa0]*)+$"
)

#: What a paper writes around a value and is no part of it (#888): the sign of a half-width
#: or of an approximation in front, "±0.51" and "≈3.42", and behind it the times sign of a
#: ratio, "3.4×", or a footnote's mark, "**3.42**†", with the emphasis, the bracket, "(3.4)†",
#: the comma of two marks or the emphasis before a percent sign, "**38**%", between. Taken off
#: only where a number is looked for in the outputs. Trimmed from every atom (`text.tokens`)
#: they moved `check`: the "3×" of "in grade 3× more often" was filed as the label "grade 3".
_MARK_BEFORE = "±≈≃*_(["
_MARK_AFTER = "×†‡§¶*_^)],%"
#: "a 3.4-fold rise": the unit a ratio is expressed in, as `%` is a share's.
_FOLD = re.compile(r"(?i)[-\u2010\u2011–]?folds?$")
#: "0.27-to-1.00": the bounds of a range, its word hyphened to both. Closed up without the
#: hyphens, "2to3" is a name as often as a range.
_TO = re.compile(r"(?i)(?<=[\d%])[-\u2010\u2011–](?:to|through)[-\u2010\u2011–](?=[-−]?\.?\d)")


def parts_of(text: str) -> list[str]:
    """The numbers an atom carries, normalised. One for a plain number, two for an interval.

    A confidence interval written as a range is one atom — "0.72–0.82" — and matching it as
    a single string matched nothing, so an interval whose two bounds were both sitting in the
    analysis outputs was reported as not found. On a real paper that was 29 of 232, and they
    are the paper's actual results rather than incidental numbers: the ones an audit exists
    to check are the ones it was worst at.
    """
    return [normalise_number(part) for part in _as_printed(text)]


def _as_printed(text: str) -> list[str]:
    """`parts_of` before it normalises them: a printed zero is a place of the number's, which
    a rounding of the outputs is held to."""
    plain = east_asian.numerals(text)
    stripped = _FOLD.sub("", _LABELLED.sub("", plain.strip().strip("()[]"), count=1))
    stripped = stripped.lstrip(_MARK_BEFORE).rstrip(_MARK_AFTER)
    stripped = _TO.sub("–", _FOLD.sub("", stripped))
    if not _COMPOUND.match(stripped):
        return [stripped]
    return [part.group(0) for part in _NUMBER.finditer(stripped)] or [stripped]


def _numbers_in(text: str) -> set[str]:
    plain = east_asian.numerals(text)
    shown = _IDENTIFIER_OR_DECIMAL.sub(lambda found: found["decimal"] or " ", plain)
    return {normalise_number(m.group(0)) for m in _NUMBER.finditer(shown)}


def _json_values(node: object) -> list[str]:
    """Every key, string and number in a parsed JSON document, as text.

    Not a re-serialisation. `json.dumps` escaped "β" as "\\u03b2", which put 3 and 2 in the
    backing set, and wrote a tab inside a string as the two characters "\\t", so the "t"
    before "-0.51" stopped the minus being read as a sign and 0.51 in a paper matched.
    """
    if isinstance(node, dict):
        return [part for key, value in node.items() for part in [str(key), *_json_values(value)]]
    if isinstance(node, list):
        return [part for item in node for part in _json_values(item)]
    if isinstance(node, bool) or node is None:
        return []
    return [str(node)]


class UnreadableText(ValueError):
    """A file that holds text in no encoding the audit can name."""


# Longest first: the UTF-32 little-endian mark begins with the UTF-16 one.
_BOMS = (
    (codecs.BOM_UTF32_LE, "utf-32"),
    (codecs.BOM_UTF32_BE, "utf-32"),
    (codecs.BOM_UTF8, "utf-8-sig"),
    (codecs.BOM_UTF16_LE, "utf-16"),
    (codecs.BOM_UTF16_BE, "utf-16"),
)


def read_text(path: Path, encoding: str | None = None) -> str:
    """A paper's or an output's text, in the encoding its byte-order mark names, else in
    `encoding` where it is given, a LaTeX folder's declared one (`text.latex.encodings`), else
    UTF-8.

    Windows writes these marks: PowerShell 5.1's `Out-File -Encoding utf8` a UTF-8 one, and
    its `>` and default `Out-File` UTF-16. Read as UTF-8, a UTF-8 mark stopped a .json
    parsing, and UTF-16 put a NUL after every character, so "8393,3.84" went into the
    backing set as 8, 3, 9 and 4 — and a paper printing 3 for anything matched. NUL bytes
    with no mark could be UTF-16 or binary, so they are refused rather than guessed at. A
    Word 97-2003 document is one such binary, and is named as one: the advice to save it as
    UTF-8 was wrong for it.
    """
    data = path.read_bytes()
    if is_compound_file(data):
        raise UnreadableText(compound_file_said(path.name, data))
    marked = next((name for bom, name in _BOMS if data.startswith(bom)), None)
    if marked is None and b"\x00" in data:
        raise UnreadableText(
            f"{path.name}: NUL bytes and no byte-order mark, so not read; if it is UTF-16, "
            f"save it as UTF-8"
        )
    # Decoding bytes skips the newline translation `read_text` did, and a setext underline
    # followed by "\r" is not an underline: a CRLF paper lost the heading that ends its
    # reference list.
    text = data.decode(marked or encoding or "utf-8", errors="replace")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _one_file(path: Path) -> tuple[int, int] | str:
    """The file `path` leads to, the same however it is written: through a link, a short name
    or other capitals. Its real path tells it where the disk numbers no file."""
    return file_identity(path) or os.path.normcase(os.path.realpath(path))


def load_backing(
    paths: list[Path], papers: Sequence[Path] = (), found: Sequence[Path] = ()
) -> tuple[set[str], list[Path], list[str]]:
    """Every number appearing anywhere in the supplied outputs, and what could not be used.

    `papers` are the files audited, none of which is an output, found in a folder or named:
    `audit paper.md --against .` found every number of the paper in the paper. Of one `found`
    in a folder given as the paper, which may be an output for all its name tells, how to give
    it as one is said. A report this tool wrote of a paper is none either: it repeats the
    paper's numbers, and an audit kept among the outputs backed them in the next
    (`auditing.own_reports`).

    Nothing is passed over in silence. A path that does not exist, a spreadsheet or an .rds
    among the outputs, a .json that is not one JSON document: each used to vanish, and every
    number it held was then reported as missing from the *paper*, with nothing to say the
    audit had never looked. A typo in --against produced "0 output file(s)", a paper full of
    findings, and exit 0.
    """
    values: set[str] = set()
    used: list[Path] = []
    skipped: list[str] = []
    readable = sorted(BACKING_SUFFIXES)
    audited = {_one_file(paper): paper in found for paper in papers}

    def take(path: Path) -> None:
        in_a_folder = audited.get(_one_file(path))
        if in_a_folder is not None:
            skipped.append(say(
                "{file}: audited as the paper, so not read as one of its outputs; if it is an "
                "output, give the paper as a file and not as its folder" if in_a_folder else
                "{file}: audited as the paper, so not read as one of its outputs",
                file=path.name))  # fmt: skip
            return
        suffix = path.suffix.lower()
        try:
            raw = read_text(path)
            if command := written_by(raw):
                skipped.append(say("{file}: holds a report manuscript-guard wrote ({command}), "
                                   "so not read as an output",
                                   file=path.name, command=command))  # fmt: skip
                return
            if suffix == ".json":
                try:
                    text = "\n".join(_json_values(json.loads(raw)))
                except ValueError:
                    # JSON Lines is the usual reason, and its numbers are all there as text.
                    text = raw
                    skipped.append(say("{file}: not valid JSON, so it was read as plain text",
                                       file=path.name))  # fmt: skip
            elif suffix in {".csv", ".tsv"}:
                delimiter = "\t" if suffix == ".tsv" else ","
                rows = csv.reader(io.StringIO(raw, newline=""), delimiter=delimiter)
                text = " ".join(" ".join(row) for row in rows)
            else:
                text = raw
        except UnreadableText as exc:
            skipped.append(str(exc))
            return
        except (OSError, csv.Error) as exc:
            skipped.append(say("{file}: could not be read ({error})", file=path.name,
                               error=str(exc)))  # fmt: skip
            return
        values.update(_numbers_in(text))
        used.append(path)

    for given in paths:
        if given.is_dir():
            unread: dict[str, int] = {}
            for path in sorted(given.rglob("*")):
                if not path.is_file():
                    continue
                if path.suffix.lower() in BACKING_SUFFIXES:
                    take(path)
                else:
                    kind = path.suffix.lower() or say("no extension")
                    unread[kind] = unread.get(kind, 0) + 1
            if unread:
                skipped.append(say(
                    "{folder}/: {count} file(s) in formats the audit does not read: {kinds}",
                    folder=given.name, count=sum(unread.values()),
                    kinds=[say("{kind} ({count})", kind=kind, count=n)
                           for kind, n in sorted(unread.items())],
                ))  # fmt: skip
        elif given.is_file():
            if given.suffix.lower() in BACKING_SUFFIXES:
                take(given)
            else:
                kind = given.suffix.lower() or say("a file with no extension")
                skipped.append(say("{file}: {kind} is not a format the audit reads ({readable})",
                                   file=given.name, kind=kind, readable=readable))  # fmt: skip
        else:
            skipped.append(say("{path}: does not exist", path=str(given)))

    return values, used, skipped


# A reference-list entry, recognised by its shape rather than by a heading. citeproc appends
# the bibliography with no heading of its own, so there is often nothing to cut at, and every
# volume number and page range in it would otherwise be reported as an unexplained figure.
#
# It was "a capitalised word, a comma, a capitalised word, a year within 200 characters", and
# in a .docx a line is a paragraph: "Overall, Japanese patients accounted for 412 of 8,393
# cases between 2010 and 2019." was a reference, and every number in it was counted among
# the references and compared with nothing. So each part now has to look like a reference
# and not merely like a sentence. The name after the comma is initials or given names that
# the author list goes on from. Between it and the year there is nothing but more names:
# capitalised words, initials, "and", "&", "et al.", a particle such as "van". The year is
# the one an entry carries, "(2019)." or "(2019, March 5)." closing the author list, or
# ". 2021." standing between author and title. "Notably, Japan and Korea contributed 413 …,
# in line with Smith (2019)." has the signature, and a lower-case word before it.
#
# Each token of the author list is unambiguous, one separator character or one whole word,
# so a line that fails costs a single pass rather than a backtracking search.
# Capitals from the Latin script, not only ASCII: "Østergaard", "Éric". Latin Extended-A
# mixes both cases, so a word starting with one of its small letters also counts, which at
# worst accepts a name.
_CAPITAL = "A-Z\u00c0-\u00d6\u00d8-\u00de\u0100-\u017e"
_AUTHOR_LIST = (
    r"(?:[\s,.&]"
    rf"|[{_CAPITAL}][\w'’-]*(?![\w'’-])"
    r"|(?:and|et\s+al|van|von|der|den|de|du|da|das|di|do|dos|del|la|le)(?![\w'’-])"
    rf"|d['’](?=[{_CAPITAL}]))*?"
)
_REFERENCE_ENTRY = re.compile(
    rf"^\s*[{_CAPITAL}][\w'’-]+,\s+"                                 # "Fictional,"
    rf"(?:[{_CAPITAL}]\.(?:\s?-?[{_CAPITAL}]\.)*"
    r"(?=\s*[,&(]|\s+and\s|\s+et\s+al\b|\s+(?:19|20)\d{2})"
    rf"|[{_CAPITAL}][\w'’-]+(?:\s+[{_CAPITAL}][\w'’-]+)*(?=\s*[,.&]|\s+and\s))"
    + _AUTHOR_LIST
    # "(2019)." closing the author list, or "(2019)" before a title in capitals or quoted,
    # as Harvard writes it with no full stop: "(2019) found ..." is a sentence.
    + r"(?:\((?:19|20)\d{2}[a-z]?(?:,[^)]{0,20})?\)"
    + rf"(?:\.|(?=\s+[{_CAPITAL}'‘\"“]))"
    + r"|(?:\.|(?<=\.))\s+(?:19|20)\d{2}[a-z]?\.)",
)

# The numbered styles — Vancouver, AMA, ICMJE — put the surname before the initials with no
# comma, "Smith J, Jones K.", which the author-year shape never matched. What a caption or a
# sentence does not share is the journal signature "2019;393:100", year, volume, page:
# "Figure A. Reports by year, 2015 to 2019" starts the same way and has none. "Stage III,
# diagnosed in 2010-2020; 45 excluded" has a year and a semicolon, which is why the volume
# must run on to its page, and the initials on to another author or the title. "Figure A.
# Case-control design, 2010 to 2019; 1:4 matching" has all of that, which is why the year
# must follow the full stop that ends a journal's name, "Lancet. 2019;393", and why the
# entry must end at its pages. "Figure A. Enrolment to Dec. 2019; 2:1 randomisation. Events
# 413 …" has a full stop before its year too, and then goes on, as a caption does and an
# entry does not. After the pages only a DOI, a PMID, an Epub or availability note may
# follow.
#
# The BMJ's own style puts no full stop before the year, "BMJ 2021;372:n71", and neither does
# a journal's name abbreviated without stops, "N Engl J Med 2019;380:100-10". There the
# year follows a capitalised word that is no month's, "Dec 2019;2:1" being a caption's, and
# the entry still ends at its pages. An article online first has no volume: the year, or
# "Published online" and a date, after the journal's full stop, and then a DOI, a PMID or an
# Epub note, which a caption does not end with. A book ends with "Place: Publisher; 2019.",
# and perhaps its pages, "p. 100-10.".
#
# Each whitespace run has one quantifier that can take it: two side by side made every
# unclassified number on an indented line quadratic.
_NOT_A_MONTH_BEFORE = (
    r"(?<!Jan)(?<!Feb)(?<!Mar)(?<!Apr)(?<!Jun)(?<!Jul)(?<!Aug)(?<!Sep)(?<!Sept)"
    r"(?<!Oct)(?<!Nov)(?<!Dec)(?<!vs)"
)
_YEAR_AND_DATE = r"(?:19|20)\d{2}[a-z]?(?:\s+[A-Z][a-z]{2}(?:\s+\d{1,2})?)?"  # "2019 Mar 5"
_VOLUME_AND_PAGES = (
    r";\s?\d+(?:\([^)]{1,20}\))?:\s?"                     # ";393:", ";42(3):", ";393(Suppl 1):"
    r"[A-Za-z]{0,2}\d+(?:[-–][A-Za-z]{0,2}\d+)?"          # "100-10", "e0213", "n71", "S1-S10"
)
#: What may follow an entry's last part: a DOI, a PMID, an Epub or availability note.
_NOTE_KEYWORD = r"(?i:doi\b|https?://|pubmed\b|pmid\b|pmcid\b|epub\b|available\b|published\b)"
_TRAILING_NOTE = rf"(?:\s+(?:{_NOTE_KEYWORD}|\[)[^\n]*)?\s*$"
_VANCOUVER_ENTRY = re.compile(
    r"^\s*(?:(?:\[\d{1,4}\]|\d{1,4}[.)])\s*)?"            # "12." / "[12]" / "12)"
    rf"(?:[a-z]{{1,3}}\s+){{0,2}}[{_CAPITAL}][\w'’-]+\s+[{_CAPITAL}](?:-?[{_CAPITAL}]){{0,3}}"
    rf"[,.](?=\s+(?:[{_CAPITAL}]|et\s+al\b))"             # ... then an author or the title
    r".{0,400}?(?:"
    # The full stop that ends a journal's name, and not one ending "Dec." or "vs.".
    rf"{_NOT_A_MONTH_BEFORE}\.\s+{_YEAR_AND_DATE}{_VOLUME_AND_PAGES}\.?{_TRAILING_NOTE}"
    # Or a capitalised word that is no month's: "BMJ 2021;372:n71".
    r"|\s(?!(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\b)[A-Z][A-Za-z]{0,30}\s+"
    rf"{_YEAR_AND_DATE}{_VOLUME_AND_PAGES}\.?{_TRAILING_NOTE}"
    # Online first: "Drug Saf. 2019. doi:...", "Drug Saf. Published online March 5, 2019."
    rf"|{_NOT_A_MONTH_BEFORE}\.\s+(?:{_YEAR_AND_DATE}|Published\s+online\s+[A-Z][a-z]+\.?"
    r"\s+\d{1,2},?\s+(?:19|20)\d{2})\.\s+(?i:doi\b|https?://|pmid\b|epub\b)[^\n]*$"
    # A book: "London: Example Press; 2019." and perhaps "p. 100-10.".
    rf"|:\s?[{_CAPITAL}][^;:\n]{{0,100}};\s?(?:19|20)\d{{2}}[a-z]?\."
    rf"(?:\s+pp?\.\s?\d+(?:[-–]\d+)?\.)?{_TRAILING_NOTE})"
)

# A web page, in the numbered styles and in Harvard's: an entry whose author may be an
# organisation, "Example Agency.", so it is known by what only a web page's entry has, and
# ends with: "[Internet]" or "[cited 2021 Mar 5]", "Accessed March 5, 2021." and the address,
# or "Available at:" and the address, perhaps with the date it was read. The line has a year.
_WEB_ENTRY = re.compile(
    rf"^\s*(?:(?:\[\d{{1,4}}\]|\d{{1,4}}[.)])\s*)?[{_CAPITAL}]"
    r"(?=[^\n]{0,800}?\b(?:19|20)\d{2}\b)"
    r"[^\n]{0,600}?(?:"
    r"\[Internet\]|\[(?:cited|accessed)\s[^\]\n]{0,40}\]"
    r"|\bAccessed\s[A-Z][a-z]+\.?\s\d{1,2},\s(?:19|20)\d{2}\."
    r"(?:\s+<?(?:https?://|www\.)\S+)?\s*$"
    r"|\bAvailable\s(?:from|at):?\s*<?(?:https?://|www\.)\S+?>?\.?"
    r"(?:\s+\((?:Accessed|cited):?\s[^)\n]{0,40}\)\.?)?\s*$)"
)

# A Markdown footnote definition. It can sit after the bibliography heading, and it is the
# author's text, not a reference.
_FOOTNOTE = re.compile(r"^\s{0,3}\[\^[^\]]+\]:")


def looks_like_reference(line: str) -> bool:
    """Whether a line has the shape of a reference entry. A shape can be wrong, and every
    number on a line it accepts goes uncompared, so the audit names the lines it accepted."""
    return bool(
        _REFERENCE_ENTRY.match(line) or _VANCOUVER_ENTRY.match(line) or _WEB_ENTRY.match(line)
    )


def _markdown_heading_lines(text: str) -> frozenset[int]:
    # The headings pandoc prints: a line it prints as text starts no reference list. The ones
    # G2 calls printed, not every heading the walk places: under a stray `</script>` the walk
    # can place `####### References`, which pandoc prints as text, and the cut after it hid
    # every number below from the comparison.
    return frozenset(
        text.count("\n", 0, found.start)
        for found in section_breaks(text)
        if type(found.title) is not Unprinted
    )


#: A Markdown thematic break: three or more of one of `-`, `*` and `_`, spaces between them
#: allowed, indented three spaces at most (four is code), and nothing else on the line.
_THEMATIC_BREAK = re.compile(r" {0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*")


def thematic_breaks(lines: list[str]) -> set[int]:
    """The lines that are Markdown thematic breaks, `---`, `***` or `___`. One ends a
    reference list as a heading does: a block under it, a note on where the numbers came
    from, was read as one more entry with no number, so the list was "not numbered" and no
    citation was held to it.

    A line of dashes directly under a line of text is that line's setext underline, as in
    CommonMark, and no break: read as one, the dashes under a setext `References` ended the
    list they open (review of #553). Where the line above is an entry, `heading_shaped` has
    already ended the list there. Stars and underscores underline nothing."""
    breaks = set()
    for number, line in enumerate(lines):
        rule = _THEMATIC_BREAK.fullmatch(line.rstrip("\r"))
        if rule is None:
            continue
        above = lines[number - 1] if number else ""
        if rule[1] == "-" and above.strip():
            continue
        breaks.add(number)
    return breaks


def bibliography_spans(
    text: str,
    headings: frozenset[int] | None = None,
    cells: frozenset[int] = frozenset(),
    displays: frozenset[int] | None = None,
    titles: frozenset[int] = frozenset(),
) -> list[tuple[int, int]]:
    """Where the reference lists are, as 0-based lines `[start, end)`.

    Each runs from a bibliography heading to the next heading of another kind, in Markdown
    or a thematic break (`thematic_breaks`), or to the end if there is none. The first
    version ran to the end regardless, so an appendix after the references was never
    audited, and it used only the first heading, so an appendix's own reference list was
    read as prose. Once it holds an entry it ends sooner, at a display: a table, a caption
    or an image (`_end_at_a_display`). A paper with no heading after its references ran
    the list on over the figures' captions and the supplementary tables after it, every
    number in them hidden as a reference's (docx-sport-A3 and docx-socio-B2 of the corpus
    run of 2026-11-13; Basile, 2026-11-14).

    `headings` says which lines are headings when the text cannot: a .docx read as plain text
    knows them only from paragraph styles. Omitted, they are read as Markdown, and a line in
    a fenced block, an HTML comment or the front matter does not start a list, whatever it
    says: it is code, a note or metadata. `cells` are lines inside a table, where
    "References" is a column header and not a heading. Given `headings`, the marks are not
    Markdown's, so a heading keeps any `#` it prints. `displays` are a .docx's lines that
    open a display, each table's first and each paragraph in a caption style
    (`docx_displays`); given, a list ends there and at a caption typed. A PDF gives none,
    and its list ends at its headings alone.

    A .docx's paragraph in a heading style, or a PDF's line read as a heading, that is an
    entry of the list, numbered in brackets after the entry above it or shaped as one, ends
    nothing (`_entry_styled_as_a_heading`): a Word paper styled two of its entries as
    headings (window C of the real-paper corpus). A Markdown heading ends the list whatever
    it says.

    `titles` are the lines a .docx whose sections are not read from its heading styles has
    them read from, the typed titles `text.docx.typed_heading_levels` places
    (`docx_bibliography_spans`): one with no heading style, one whose only paragraphs in a
    heading style are in tables' cells, or one whose styles are set aside
    (`text.docx.styles_set_aside`). A
    list ends at the first after its start that is no bibliography heading, as a PDF's ends
    at its next heading line and a Markdown one at its next heading: docx-psych-B2's cover
    lists its contents, "References" among them in plain type, and the list read from that
    line ran over the Abstract and the whole paper, every number in them hidden (Basile,
    2026-11-15). They are not `headings`: a list under a typed "References" would then be
    under a heading, and no longer end where one under no heading does
    (`_end_under_no_heading`).
    """
    lines = text.split("\n")
    markdown = headings is None
    if headings is None:
        headings = _markdown_heading_lines(text)
        # Blanked in place, so the lines still count the same.
        lines = scannable(text).split("\n")
        # A heading continuing a paragraph is printed as text, so it starts no list. It
        # still ends one: `# Appendix`, or `Appendix` underlined, directly under the last
        # entry has no heading in the printed paper, and running the cut on past it would
        # hide the appendix as more references. An early end costs a false alarm; a late
        # one hides numbers.
        ends = headings | heading_shaped(lines) | thematic_breaks(lines)
    else:
        ends = headings
    # A final newline ends the last line; it does not start another.
    last = len(lines) - text.endswith("\n")
    spans: list[tuple[int, int]] = []
    for start, line in enumerate(lines):
        if start in cells or not is_bibliography_heading(
            line, marked=start in headings, markdown=markdown
        ) or _reference_lists.literature_over_prose(
            line, lines, start, marked=start in headings, markdown=markdown):  # fmt: skip
            continue
        if spans and start < spans[-1][1]:
            continue
        after = (
            i
            for i in sorted(ends)
            if i > start
            and not is_bibliography_heading(lines[i], marked=True, markdown=markdown)
            and (markdown or not _entry_styled_as_a_heading(lines, start, i))
        )
        end = next(after, last)
        end = next((i for i in sorted(titles) if start < i < end and not is_bibliography_heading(
            lines[i], marked=True, markdown=markdown)), end)  # fmt: skip
        if markdown or displays is not None:
            end = _end_at_a_display(lines, start, end, cells, displays)
        if not markdown and start not in headings:
            end = _end_under_no_heading(lines, start, end)
        spans.append((start, end))
    return spans


#: An entry's number in brackets, as a .docx's list types it: "[12]".
_BRACKETED_ENTRY = re.compile(r"\s*\[(\d{1,4})\]\s")


def _entry_styled_as_a_heading(lines: list[str], start: int, at: int) -> bool:
    """Whether the paragraph at `at`, in a heading style, is an entry of the reference list
    from `start` and not the title of the section after it. Word papers style an entry as
    a heading by mistake, and the list ended there: every entry after it was read as text,
    its number a citation of an entry the list did not hold (window C of the real-paper
    corpus, eight false findings in one paper). It is one where it is numbered in brackets
    after the entry above it (`_bracketed_after_the_entry_above`), or has an entry's shape
    as an entry above it has (`_shaped_as_an_entry_above`). Any other heading ends the
    list, one numbered "5." among them, as a numbered section's title is written (DESIGN.md,
    Known gaps)."""
    return _bracketed_after_the_entry_above(lines, start, at) or _shaped_as_an_entry_above(
        lines, start, at
    )


def _bracketed_after_the_entry_above(lines: list[str], start: int, at: int) -> bool:
    """Whether the line at `at` opens with the number after the last entry's above it in the
    list from `start`, both in brackets: "[2]" after "[1]". No section's title is numbered
    so."""
    here = _BRACKETED_ENTRY.match(lines[at])
    above = next((found for found in map(_BRACKETED_ENTRY.match, reversed(lines[start + 1 : at]))
                  if found), None)  # fmt: skip
    return here is not None and above is not None and int(above[1]) + 1 == int(here[1])


def _shaped_as_an_entry_above(lines: list[str], start: int, at: int) -> bool:
    """Whether the line at `at` has a reference entry's shape (`looks_like_reference`), as a
    line above it in the list from `start` has: its authors, its year, its journal and
    pages, which no section's title has."""
    return looks_like_reference(lines[at]) and any(
        looks_like_reference(line) for line in lines[start + 1 : at]
    )


def _end_at_a_display(
    lines: list[str], start: int, end: int, cells: frozenset[int],
    displays: frozenset[int] | None, *, held: bool = False,
) -> int:  # fmt: skip
    """Where a list from `start` ends at a display, before `end`, once it holds an entry: a
    .docx's table or paragraph in a caption style (`displays`), and in either reader a line
    by its shape no entry (`is_no_entry`), "Fig 1.", "S4 Table.", "Supplementary Table 3",
    "Table A1.", in Markdown a pipe or a grid table's line or an image too. In Markdown such
    a line opens a paragraph; in a .docx it is outside a table, and not the line ` | ` a
    table's row opens with.

    An entry is a line outside a table with a reference's shape (`looks_like_reference`), in
    Markdown as pandoc prints its escapes, `82\\.`. So a list laid out as a table, right
    under its heading or under a caption or a note, or as tables of one cell with
    paragraphs between, holds no entry and reads on to its end as before: a note above the
    table ended the list at its own first row (round 1 of #681). A list none of whose
    entries has a reference's shape is not ended here either. `held` says that the line at
    `start` is an entry already, as a list the Abstract against Results resumes at its next
    entry number opens with one (`resumed_lists`)."""
    for at in range(start + 1, end):
        line = lines[at]
        if held and (
            (at in displays or (at not in cells and line.strip() != "|" and is_no_entry(line)))
            if displays is not None
            else not lines[at - 1].strip() and is_no_entry(line)
        ):
            return at
        if not held and at not in cells:
            held = looks_like_reference(_ESCAPED.sub(r"\1", line) if displays is None else line)
    return end


#: A character Markdown escapes with a backslash, as pandoc writes "82\." of a Word list.
_ESCAPED = re.compile(r"\\([^\w\s])")


def docx_displays(document) -> frozenset[int]:
    """The 0-based lines of a .docx's body that open a display, as `bibliography_spans`
    ends a list at one: each table's first, the line ` | ` its first row opens with where
    there is one, and each paragraph in a caption style (`DocxText.captions`)."""
    lines = document.body.split("\n")
    opens = set(document.captions)
    for table in document.tables:
        if not table or not table[0]:
            continue
        first = table[0][0].line - 1
        if first and first - 1 not in document.cells and lines[first - 1].strip() == "|":
            first -= 1
        opens.add(first)
    return frozenset(opens)


def docx_bibliography_spans(document) -> list[tuple[int, int]]:
    """`bibliography_spans` of a .docx read (`text.docx.read_docx_text`), each list ended
    too at the next typed title its sections are read from (`typed_heading_levels`): none
    where its sections are read from its heading styles, or where its titles cannot be
    placed. Its paragraphs in a heading style still end a list where the styles are set
    aside or in tables' cells, as `headings`.

    And each run of lines a reference manager's field or style marks as its list
    (`DocxText.listed`), where no heading's list holds it (`with_marked_lists`): a Zotero
    bibliography around entries in the style "Bibliography", with no heading over it, was
    read as the Methods' text, and its authors' initials asked about as short forms (the
    bibr comparison, Basile, 2026-12-14)."""
    titles = frozenset(at for at, _level in typed_heading_levels(document) or ())
    spans = bibliography_spans(document.body, document.headings, document.cells,
                               docx_displays(document), titles)  # fmt: skip
    return with_marked_lists(spans, document.listed)


def with_marked_lists(
    spans: list[tuple[int, int]], runs: Sequence[tuple[int, int, str]]
) -> list[tuple[int, int]]:
    """`spans`, the lists the headings place, with each part of `runs`, the lines a field or
    a style marks as a list, `[start, end)` and what marks it, that none of them holds: a
    part that starts where a heading's list ends carries that list on to its own end, and
    any other is a list of its own, with no heading over it (`Listed`). A heading's list
    stays as it was (Basile, 2026-12-14: the heading stands); the field's end is the list's
    end, with no other cut (the exact end)."""
    found: list[tuple[int, int]] = list(spans)
    for start, end, by in runs:
        for part_start, part_end in _outside(start, end, found):
            at = next((i for i, span in enumerate(found) if span[1] == part_start), None)
            if at is None:
                found.append(Listed(part_start, part_end, by, False))
            else:
                opened = found[at]
                found[at] = Listed(opened[0], part_end, by,
                                   not isinstance(opened, Listed) or opened.headed)  # fmt: skip
    return sorted(found)


def _outside(start: int, end: int, spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """The parts of the lines `[start, end)` that no span of `spans` holds."""
    parts: list[tuple[int, int]] = []
    at = start
    for span_start, span_end in sorted(spans):
        if span_end <= at or span_start >= end:
            continue
        if span_start > at:
            parts.append((at, span_start))
        at = max(at, span_end)
    if at < end:
        parts.append((at, end))
    return parts


def _end_under_no_heading(lines: list[str], start: int, end: int) -> int:
    """Where a .docx's list under a paragraph that is no heading ends, before `end`: at a
    paragraph that ends a list under no heading in Markdown for `check`
    (`ends_a_list_alone`), a caption, a back-matter title or a table, whose rows the reader
    opens with a line of their own, ` | `, which is a pipe table's shape. With no heading
    styles in the document the cut ran to the end of the body, and what came after the list
    was never audited. A list under a styled heading runs on to the next or to a display
    (`_end_at_a_display`), as one under `# References` does in Markdown."""
    return next((i for i in range(start + 1, end) if ends_a_list_alone(lines[i])), end)


def _list_said(file: str, lines: str, span: tuple[int, int]) -> str:
    """The note on the lines read as the reference list. Of a list a reference manager's
    field or style marks, it says what marks it, or that a heading's list goes on to where
    it ends; of any other list, neither."""
    marked = isinstance(span, Listed)
    return say(
        "{file}: {lines}, read as the reference list" if not marked
        else "{file}: {lines}, read as the reference list {by} marks" if not span.headed
        else "{file}: {lines}, read as the reference list, on to where {by} ends it",
        file=file, lines=lines, by=span.by if marked else None)  # fmt: skip


def strip_bibliography(
    text: str,
    headings: frozenset[int] | None = None,
    cells: frozenset[int] = frozenset(),
) -> str:
    """`text` with its reference lists blanked, line for line, so line numbers still hold."""
    return _blank(text, bibliography_spans(text, headings, cells))


def footnote_lines(text: str) -> frozenset[int]:
    """The 1-based lines of a Markdown text's footnote definitions, "[^1]: ...", each with
    the blank and indented lines that go on with it, as `_blank` keeps them."""
    found: set[int] = set()
    in_note = False
    for number, line in enumerate(text.split("\n"), 1):
        if _FOOTNOTE.match(line):
            in_note = True
        elif not (in_note and (not line.strip() or line.startswith(("    ", "\t")))):
            in_note = False
        if in_note:
            found.add(number)
    return frozenset(found)


def _blank(text: str, spans: list[tuple[int, int]]) -> str:
    """`text` with the lines in `spans` emptied, except the footnote definitions among them."""
    lines = text.split("\n")
    for start, end in spans:
        in_note = False
        for index in range(start, end):
            line = lines[index]
            if _FOOTNOTE.match(line):
                in_note = True
                continue
            if in_note and (not line.strip() or line.startswith(("    ", "\t"))):
                continue
            in_note = False
            lines[index] = ""
    return "\n".join(lines)


def read_paper(
    path: Path, document=None,
) -> tuple[str, list[tuple[int, int]], list[Table], str, dict[int, tuple[str, bool, int]]]:
    """The paper's text with its reference lists blanked, which lines those were, its
    tables outside them as rows of cells (`text.tables`), the text before the cut, whose
    lists G7's census reads (`auditing.references`), and the lines Word numbers in a .docx
    (`text.docx.DocxText.numbering`).

    A .docx's footnotes and endnotes follow its body, and are read after the cut rather than
    through it: they were being dropped along with the bibliography. `document` is a .docx
    already read (`read_docx_text`), which is not read again.
    """
    if not is_docx(path):
        text = read_text(path)
        spans = bibliography_spans(text)
        blanked = _blank(text, spans)
        return blanked, spans, markdown_tables(blanked), text, {}
    document = document or read_docx_text(path)
    spans = docx_bibliography_spans(document)
    body = _blank(document.body, spans)
    tables = [
        table for table in document.tables
        if not any(start < cell.line <= end for row in table for cell in row
                   for start, end in spans)
    ]  # fmt: skip
    numbering = {line: (count, from_one, place)
                 for line, count, from_one, place in document.numbering}  # fmt: skip
    return ((f"{body}\n{document.notes}" if document.notes else body), spans, tables,
            document.body, numbering)  # fmt: skip


def census_of_markdown(path: Path, text: str):
    """G7's census of a Markdown or text paper, read as `audit` reads it: its lists cut
    where `bibliography_spans` finds them, its citations in what is left, masked, with each
    interval after its value set aside (`auditing.references`)."""
    from manuscript_guard.auditing.references import census_of_text

    spans = bibliography_spans(text)
    blanked = _blank(text, spans)
    # Its markers counted on the paper's lines: no marker runs across a comment, whose
    # opening is masked, so they are those of the text a comment's breaks are hidden in.
    hidden = kept_breaks(blanked, _masked(blanked, printed_as_typed=False))
    return census_of_text(path, text, spans, hidden, _intervals(blanked), docx=False,
                          typed=blanked)  # fmt: skip


def cited_in_word(document) -> dict:
    """What a .docx's reader knows of its citations beside its text, for G7's census: the
    0-based lines of the text `read_paper` gives, its body then its notes, where a digit is
    raised as superscript, and whether it holds a citation field (`text.docx.DocxText`).
    Nothing for a paper that is no .docx."""
    if document is None:
        return {}
    after = document.body.count("\n") + 1
    return {"raised": document.raised | {after + line for line in document.notes_raised},
            "fields": document.cited_by_field}  # fmt: skip


@dataclass(frozen=True)
class _Source:
    """One text the audit reads numbers in. `text` is what an atom is reported from;
    `hidden` what is read, masked; `scanned` what the classifier's rules read; `plain` what
    an interval after a value is looked for in. A LaTeX file's are its views at the same
    offsets (`auditing.latex`), and its headings and items are commands (`blocks` False)."""

    path: Path
    text: str
    hidden: str
    scanned: str
    plain: str
    tables: tuple[Table, ...]
    by_shape: bool
    lines_are_blocks: bool
    blocks: bool = True
    layout: tuple[tuple[int, int], ...] = ()
    #: Where each line stands for the Abstract against Results, None in a file with no
    #: headings, and whether the file's document has an Abstract and a Results heading
    #: (`auditing.abstract`); the lines in a table; the lists a flow is read from
    #: (`stats.flows`); and how many counts its text boxes give.
    place: Callable[[int], object] | None = None
    abstract: bool = False
    results: bool = False
    table_lines: frozenset[int] = frozenset()
    lists: tuple = ()
    boxed: int = 0
    #: Where each line stands for the reader options that read sentences, None in a file
    #: with no headings (`auditing.sentences.placing`), and a LaTeX file's `Source`.
    part: Callable[[int], object] | None = None
    latex: object = None
    #: The lines of a Markdown or a Word paper's headings, which are no sentences.
    heading_lines: frozenset[int] = frozenset()
    #: Each title `--results` gives that a heading of its document has, and how its headings
    #: were read (`auditing.abstract.placed`).
    named: tuple[tuple[str, str], ...] = ()
    #: Whether its lines are lines of paragraphs, wrapped as a PDF sets them, though not
    #: Markdown: a sentence goes on from one to the next (`auditing.pdf`).
    wrapped: bool = False

    def scan(self, classifier: Classifier):
        return classifier.scan(self.scanned, lines_are_blocks=self.lines_are_blocks,
                               blocks=self.blocks, layout=self.layout)  # fmt: skip


def _read_sources(
    report: AuditReport, papers: list[Path], found_tex: list[Path]
) -> list[_Source]:
    """Every paper given, read, and G7's census of each taken (`auditing.references`)."""
    from manuscript_guard.auditing.latex import read_latex
    from manuscript_guard.auditing.references import census_of_latex, census_of_text

    sources: list[_Source] = []
    entries = [path for path in papers if path.suffix.lower() == ".tex"]
    for path in papers:
        if path in entries:
            continue
        if path.suffix.lower() == ".pdf":
            _read_pdf(report, sources, path)
            continue
        try:
            document = read_docx_text(path) if is_docx(path) else None
            text, spans, tables, original, numbering = read_paper(path, document)
        except (NotADocx, OSError, UnreadableText) as exc:
            report.unreadable.append(str(exc))
            continue
        docx = is_docx(path)
        hidden = _masked(text, printed_as_typed=docx)
        source = _Source(path, text, hidden, text, text, tuple(tables), not spans, docx)
        structure = _structure(text, hidden, tables, document, spans, original,
                               report.results_named)  # fmt: skip
        sources.append(replace(source, **structure))
        said = _headings_said(path, document, bool(structure["heading_lines"]))
        if said:
            report.headings.append(Notice(said, path.name))
        if document is not None:
            from manuscript_guard.auditing.paragraphs import of_docx

            # Its own text, not the one blanked: the reference list's lines are placed too.
            notes = f"\n{document.notes}" if document.notes else ""
            report.places[path] = of_docx(document, f"{document.body}{notes}", spans)
        place = report.places.get(path)
        report.not_audited += [
            Notice(_list_said(path.name, place.stretch(start + 1, end) if place else
                              say("lines {first}-{last}", first=start + 1, last=end), span),
                   f"{path.name} reference list {at}")
            for at, span in enumerate(spans, 1) for start, end in [span]
        ]
        if not docx:
            report.unreadable += unread_shapes(path, text)
        report.references.append(
            census_of_text(path, original, spans, kept_breaks(text, hidden), _intervals(text),
                           docx=docx, numbering=numbering, typed=text,
                           **cited_in_word(document))  # fmt: skip
        )
    if entries or found_tex:
        latex = read_latex(entries, found_tex)
        report.unreadable += latex.unreadable
        report.passed_over += latex.passed_over
        report.not_audited += latex.not_audited
        structures = _latex_structure(latex, report.results_named)
        for file in latex.files:
            plain = file.hidden.replace(NUL, " ")
            sources.append(_Source(file.path, file.source.text, file.hidden, file.hidden,
                                   plain, file.tables, False, False, blocks=False,
                                   layout=file.layout, latex=file.source,
                                   **structures.get(file.path, {})))  # fmt: skip
        report.trees += latex.trees
        report.references += [census_of_latex(tree.entry, list(tree.files))
                              for tree in latex.trees]  # fmt: skip
    return sources


def _read_pdf(report: AuditReport, sources: list[_Source], path: Path) -> None:
    """A PDF read as `auditing.pdf` reads one: its text a line of the PDF to a line, each line
    a block to the classifier, as a .docx's paragraph is, and a line of a paragraph to the
    sentences; its reference list found by its heading, as in a .docx, and ended where a
    list under no heading ends (`_end_under_no_heading`), at a caption or back matter; and
    what it is not read for said."""
    from manuscript_guard.auditing.pdf import UnreadablePdf, described, read_pdf
    from manuscript_guard.auditing.references import census_of_printed

    try:
        pdf = read_pdf(path)
    except UnreadablePdf as exc:
        report.unreadable.append(str(exc))
        return
    report.pdfs[path] = pdf
    text = pdf.text
    spans = pdf_spans(pdf)
    blanked = _blank(text, spans)
    hidden = _masked(blanked, printed_as_typed=True)
    source = _Source(path, blanked, hidden, blanked, blanked, (), not spans, True, wrapped=True)
    sources.append(replace(source, **_pdf_structure(report, pdf, spans)))
    report.not_audited += [Notice(described(pdf), path.name), *(
        Notice(_list_said(path.name, pdf.stretch(start + 1, end), (start, end)),
               f"{path.name} reference list {at}")
        for at, (start, end) in enumerate(spans, 1)), *(
        Notice(say("{file}: {what}", file=path.name, what=what), f"{path.name} pdf {at}")
        for at, what in enumerate(PDF_NOT_READ, 1))]
    report.references.append(census_of_printed(path, text, spans, hidden, _intervals(blanked),
                                               lambda: _set_at(pdf, spans)))  # fmt: skip


def _set_at(pdf, spans: list[tuple[int, int]]) -> list | None:
    """Where each line of a PDF's text is set, for the lines of its reference lists
    (`auditing.unnumbered.placed`), None for each other line; None where poppler gives no
    word's place of it (`pdf_layout.NotRebuilt`). What a list with no number is told into
    entries by, and asked only for one."""
    from manuscript_guard.auditing import pdf_layout
    from manuscript_guard.auditing.unnumbered import placed

    try:
        marked, _name = pdf_layout.markup(pdf.path)
    except pdf_layout.NotRebuilt:
        return None
    lines = pdf.text.split("\n")
    listed = [at for start, end in spans for at in range(start + 1, min(end, len(lines)))]
    found = placed(marked, [lines[at] for at in listed],
                   [pdf.places[at].page for at in listed])  # fmt: skip
    at_line: list = [None] * len(lines)
    for at, where in zip(listed, found, strict=True):
        at_line[at] = where
    return at_line


def pdf_spans(pdf) -> list[tuple[int, int]]:
    """Where a PDF's reference lists are in its text (`auditing.pdf.PdfText`), as 0-based
    lines `[start, end)`: each from its heading, as in a .docx, to the next heading or to
    where a list under no heading ends (`_end_under_no_heading`), at a caption or a title of
    back matter, since a PDF marks no heading but the lines `auditing.pdf` reads as one; and
    before the pages after its last entry's (`_end_at_a_page_with_no_entry`). A
    heading is read by its title, so a list under "References for the supplementary tables"
    is one under "References" (`auditing.pdf._list_named`)."""
    lines = pdf.text.split("\n")
    return [(start, _end_at_a_page_with_no_entry(pdf, lines, start,
                                                 _end_under_no_heading(lines, start, end)))
            for start, end in bibliography_spans(_titled(pdf), pdf.heading_lines)]  # fmt: skip


def _titled(pdf) -> str:
    """A PDF's text with each line read as the reference list's heading written as its title,
    "References for the supplementary tables" as "References" (`auditing.pdf._list_named`),
    so that the list is read from it as from a line that holds the name alone."""
    from manuscript_guard.text.sections import Section

    lines = pdf.text.split("\n")
    for line, title in pdf.headings:
        if Section(title, 1, "", 0).is_references:
            lines[line - 1] = title
    return "\n".join(lines)


def _end_at_a_page_with_no_entry(pdf, lines: list[str], start: int, end: int) -> int:
    """Where a PDF's list from `start` ends before `end`: at the first line of the first page
    after the last one on which a line of the list opens an entry (`_opens_an_entry`). A list
    ends with its last entry, and a page after it with none, a figure's set alone, its words
    over its legend, is no more of it (a paper reviewed on 2026-12-16: its list ran on to the
    end of the next figure's page, the figure's legend and its words unaudited). A page with
    no entry between two that hold some, a figure set amid the list, stays in it."""
    pages: dict[int, list[int]] = {}
    for at in range(start + 1, end):
        pages.setdefault(pdf.places[at].page, []).append(at)
    held = [page for page, at in pages.items() if any(_opens_an_entry(lines, one) for one in at)]
    after = sorted(page for page in pages if held and page > max(held))
    return pages[after[0]][0] if after else end


#: A line that opens on an author list as a reference list's entry does: a surname, then
#: initials and a comma or a stop, "Smith AB,", or initials each with its stop set close,
#: "Smith J.A.," (round 1 of #1138), or a comma and initials, each with its stop, set close
#: or apart, "Smith, A. B.", "Menzel, D.W.,", "Graham, W.,", in whichever style the rest
#: is set, "Smith AB, Lee CD (2019) Falls. J Things 12:345-56" among them, which no shape
#: `looks_like_reference` knows reads whole (pdf-multi-C3 of the real-paper corpus).
_AUTHOR_OPENING = re.compile(
    rf"\s*[{_CAPITAL}][\w'’-]+(?:\s+[{_CAPITAL}]{{1,4}}[,.]"
    rf"|\s+[{_CAPITAL}]\.(?:-?[{_CAPITAL}]\.){{1,3}},?"
    rf"|,\s+[{_CAPITAL}]\.(?:[\s-]?[{_CAPITAL}]\.){{0,3}})(?:[\s,;]|$)"
)


#: A line that opens on an author list with the first person's given name in full, as
#: Chicago and MLA set it: a surname, a comma, a given name, then its initials, a comma, a
#: stop or "and", "Bursztyn, Leonardo, Aakaash Rao,", "Groves, Robert M., and Lars Lyberg.",
#: "Ferguson, Neil. "Capturing" (pdf-med-A1 of the real-paper corpus). A given name is a
#: capital and small letters, "Carl-Erik" too, so a list of genes, "Skipping, NTRK, ALK",
#: opens none. A line of prose that opens so, "However, Smith and Lee", keeps a list running
#: over its page, as before.
_GIVEN = rf"[{_CAPITAL}][^\W\d_{_CAPITAL}]+"
_NAMES_OPENING = re.compile(
    rf"\s*[{_CAPITAL}][\w'’-]+,\s+{_GIVEN}(?:-{_GIVEN})?"
    rf"(?:(?:\s+[{_CAPITAL}]\.)+|,|\.(?=\s|$)|\s+and\s)"
)


#: An entry's number printed bare before its author list, "198 Cohen YC, Zada M," (a paper
#: of the reading measure, pmc-PMC11497354, whose last three entries were left out of its
#: list under a first try).
_BARE_NUMBER = re.compile(rf"\s*\d{{1,4}}\s+(?=[{_CAPITAL}])")


#: An entry's number in parentheses, or before one, and a capital, "(12) Smith, J. A.;" as
#: ACS numbers its entries, "12) Smith J": an entry, as one numbered "12." or "[12]" is
#: (`auditing.pdf._NUMBERED_ENTRY`), whatever style follows (round 1 of #1138: a list so
#: numbered ended at the last page where a line its entries wrapped to opened on authors).
_PARENTHESISED_ENTRY = re.compile(rf"\s*\(?\d{{1,4}}\)\s+[{_CAPITAL}]")


def _opens_an_entry(lines: list[str], at: int) -> bool:
    """Whether line `at` of a PDF's text opens a reference list's entry: on an entry's number
    and a capital, the number in parentheses or not (`_PARENTHESISED_ENTRY`), on an author
    list (`_AUTHOR_OPENING`, `_NAMES_OPENING`), after a bare number (`_BARE_NUMBER`) or not,
    or with an entry's shape (`looks_like_reference`), alone or with the line after it."""
    from manuscript_guard.auditing.pdf import _NUMBERED_ENTRY

    line = lines[at]
    bare = _BARE_NUMBER.match(line)
    authors = line[bare.end():] if bare else line
    return bool(_NUMBERED_ENTRY.match(line) or _PARENTHESISED_ENTRY.match(line)
                or _AUTHOR_OPENING.match(authors)
                or _NAMES_OPENING.match(authors) or looks_like_reference(line)
                or looks_like_reference(" ".join(lines[at : at + 2])))  # fmt: skip


#: The number a reference list's entry opens with, in the form the list numbers it: "3.",
#: "3)" or "[3]", then a space.
_ENTRY_NUMBER = re.compile(r"[ ]{0,3}(?:\[(?P<bracket>\d{1,4})\]|(?P<number>\d{1,4})(?P<mark>[.)]))"
                           r"(?=\s)")


def entry_number(line: str) -> tuple[int, str] | None:
    """The number an entry's line opens with and its form, "[]", "." or ")": `(3, ".")` of
    "3. Brown T", None of a line that opens with none."""
    found = _ENTRY_NUMBER.match(line)
    if found is None:
        return None
    if found["bracket"]:
        return int(found["bracket"]), "[]"
    return int(found["number"]), found["mark"]


def resumed_lists(
    spans: list[tuple[int, int]], heads: frozenset[int], lines: list[str],
    entry: Callable[[int], bool], resume: Callable[[int, int, int], int],
) -> tuple[tuple[int, int], ...]:  # fmt: skip
    """The reference lists as the Abstract against Results reads them, as 0-based lines
    `[start, end)`: the audit's `spans`, and after each, before the next of `heads` (the
    headings the section reading places by) or the end of `lines`, the list resumed at each
    line `entry` takes, one with a reference's shape outside a table, as `_end_at_a_display`
    reads an entry, or one that opens with the list's next entry number in its own form, the
    last number read from the list's own lines, the cut's and those resumed before it
    (`entry_number`): "3." after "2.", "[3]" after "[2]", never any other number. Each runs to
    where `resume(start, at, stop)` ends it by the reader's own rule. A list ends at a
    caption, so with a float or a caption between its entries those after it stood past the
    list and were searched, and an entry's volume was the Abstract's number found (round 1
    of #692); a PDF's entry wrapped over two lines has a reference's shape on neither
    (Basile, 2026-11-15, round 2). The audit's cut, which G2, G14 and the report read, stays
    as it is."""
    found: list[tuple[int, int]] = []

    def last_number(start: int, end: int, known: tuple[int, str] | None):
        for at in range(start, end):
            known = entry_number(lines[at]) or known
        return known

    for span in spans:
        start, end = span
        found.append((start, end))
        # From the line after the heading: "7. References" numbers no entry. A list a field
        # marks with no heading over it, from its first line (`entries_from`).
        known = last_number(entries_from(span), end, None)
        stop = min((head for head in heads if head >= end), default=len(lines))
        at = end
        while at < stop:
            numbered = entry_number(lines[at])
            following = (known is not None and numbered is not None
                         and numbered == (known[0] + 1, known[1]))  # fmt: skip
            if not (following or entry(at)):
                at += 1
                continue
            ended = max(resume(start, at, stop), at + 1)
            found.append((at, ended))
            known = last_number(at, ended, known)
            at = ended
    return tuple(found)


def markdown_compared(text: str, spans: list[tuple[int, int]],
                      heads: frozenset[int]) -> tuple[tuple[int, int], ...]:  # fmt: skip
    """`resumed_lists` of a Markdown paper, its text before the cut, as `bibliography_spans`
    reads it: a line as pandoc prints its escapes, and a list ended at a heading, a
    heading-shaped line, a thematic break or a display."""
    scanned = scannable(text).split("\n")
    lines = [_ESCAPED.sub(r"\1", line) for line in scanned]
    ends = sorted(_markdown_heading_lines(text) | heading_shaped(scanned)
                  | thematic_breaks(scanned))  # fmt: skip

    def resume(_start: int, at: int, stop: int) -> int:
        bound = min((line for line in ends if line > at), default=stop)
        return _end_at_a_display(scanned, at, min(bound, stop), frozenset(), None, held=True)

    return resumed_lists(spans, heads, lines, lambda at: looks_like_reference(lines[at]),
                         resume)  # fmt: skip


def docx_compared(document, spans: list[tuple[int, int]],
                  heads: frozenset[int]) -> tuple[tuple[int, int], ...]:  # fmt: skip
    """`resumed_lists` of a .docx, as `docx_bibliography_spans` reads it: an entry outside a
    table, and a list ended at a heading style or a display, and under no heading where a
    list under no heading ends (`_end_under_no_heading`)."""
    lines = document.body.split("\n")
    displays = docx_displays(document)

    def resume(start: int, at: int, stop: int) -> int:
        bound = min((line for line in document.headings if line > at), default=stop)
        ended = _end_at_a_display(lines, at, min(bound, stop), document.cells, displays,
                                  held=True)  # fmt: skip
        return ended if start in document.headings else _end_under_no_heading(lines, at, ended)

    outside = [line if at not in document.cells else "" for at, line in enumerate(lines)]
    return resumed_lists(spans, heads, outside, lambda at: looks_like_reference(outside[at]),
                         resume)  # fmt: skip


def pdf_compared(pdf, spans: list[tuple[int, int]],
                 heads: frozenset[int]) -> tuple[tuple[int, int], ...]:  # fmt: skip
    """`resumed_lists` of a PDF, as `pdf_spans` reads it: a list ended at a heading line or
    where a list under no heading ends (`_end_under_no_heading`)."""
    lines = pdf.text.split("\n")

    def resume(_start: int, at: int, stop: int) -> int:
        bound = min((line for line in pdf.heading_lines if line > at), default=stop)
        return _end_under_no_heading(lines, at, min(bound, stop))

    return resumed_lists(spans, heads, lines, lambda at: looks_like_reference(lines[at]),
                         resume)  # fmt: skip


#: What a PDF's text is not read for, said of each PDF audited.
PDF_NOT_READ = (
    say("its tables are lines of text, not rows of cells, so no table's totals, shares, means "
        "or counts held back are checked in it; the numbers in them are read as the text's"),
    say("its lists are lines of text, so no flow is read in it"),
    say("a line of it is read as a heading only where it holds a section's name and nothing else "
        "(Abstract, Methods, Results, Discussion, References and the like), opens on a study's "
        "number and a colon (\"Experiment 2:\", \"Study II:\"), or, before the first, on a run-in "
        "\"Abstract:\", so a section under any other title is read as the one before it"),
)


def _pdf_structure(report: AuditReport, pdf,
                   spans: list[tuple[int, int]] | tuple = ()) -> dict:  # fmt: skip
    """Where each line of a PDF stands, from the lines that hold a section's name alone
    (`auditing.pdf.heading_title`), a structured abstract's under its Abstract
    (`PdfText.placed`), the lines after its reference lists `spans` before the next heading
    searched (`auditing.abstract._past_the_lists`); placed nowhere where they cannot be
    placed exactly, which is said."""
    from manuscript_guard.auditing.abstract import placed
    from manuscript_guard.auditing.pdf import UNPLACED
    from manuscript_guard.text.sections import Section

    # A run-in label's line is the Abstract's text too, whose sentences are read.
    heading_lines = frozenset(line for line, _title in pdf.headings) - pdf.run_in
    if not pdf.headings:
        # Said as a .docx with no heading is (`_headings_said`): with none read, it places
        # none, and is read as one text (Basile, 2026-11-11, after 2509.01351's small
        # capitals were said nothing of).
        report.headings.append(Notice(say(
            "{file}: no line of it holds a section's name alone, the only lines a PDF's "
            "headings are read from, {read}; audit its source, the .docx, .tex or Markdown "
            "file, to have its sections read", file=pdf.path.name, read=_ONE_TEXT),
            pdf.path.name))  # fmt: skip
    levels = pdf.placed
    if levels is None:
        report.not_audited.append(Notice(
            say("{file}: its lines were placed in no section: {why}", file=pdf.path.name,
                why=UNPLACED), f"{pdf.path.name} unplaced"))  # fmt: skip
        return {"heading_lines": heading_lines}
    sections = [Section(title, level, "", line) for line, title, level in levels]
    heads = frozenset(section.line - 1 for section in sections)
    lists = pdf_compared(pdf, list(spans), heads)
    place, abstract, results, named = (placed(sections, lists=lists,
                                              named=report.results_named)
                                       if sections else (None, False, False, ()))  # fmt: skip
    return {"place": place, "abstract": abstract, "results": results, "named": named,
            "part": _parts(sections, None), "heading_lines": heading_lines}  # fmt: skip


#: What a paper read as one text is not read for, and how to give it headings.
_ONE_TEXT = say(
    "so it was read as one text: its Abstract is not compared with its Results, and G6 and G14 "
    "read its title page, a glossary, its statements and its reference list as prose where "
    "nothing else sets them apart")


def _headings_said(path: Path, document, headed: bool) -> str | None:
    """How a .docx's or a Markdown paper's headings were read, where they were not read
    from Word's heading styles or Markdown's headings: from its titles typed as lines of
    their own, by name (`text.docx.typed_heading_levels`), or not at all. Said once, with
    what to do, since a paper read as one text has every check that reads a section by its
    name done on the whole of it (Basile, 2026-11-09: the report is to say so)."""
    from manuscript_guard.text.docx import typed_titles

    if document is None:
        return None if headed else say(
            "{file}: it has no heading, {read}; give each section a Markdown heading, `# Methods`",
            file=path.name, read=_ONE_TEXT)  # fmt: skip
    if document.heading_levels:
        return None
    styles = say("give its section titles Word's heading styles")
    # A table's cells, where they are the only paragraphs in one, place nothing (round 1 of
    # #678: the author was told there were none).
    none = (say("no paragraph is in a heading style") if not document.headings
            else say("no paragraph outside a table is in a heading style")
            if document.headings <= document.cells else _set_aside(document))  # fmt: skip
    titles = typed_titles(document)
    if not titles:
        return say("{file}: {none}, and none on a line of its own names a section, {read}; "
                   "{styles}", file=path.name, none=none, read=_ONE_TEXT,
                   styles=styles)  # fmt: skip
    levels = typed_heading_levels(document)
    if levels is not None:
        placed = {at for at, _level in levels}
        titles = [(at, title) for at, title in titles if at in placed]
    one = len(titles) == 1
    named = say("the paragraph that names a section alone ({titles})" if one else
                "the {count} paragraphs that name a section alone ({titles})",
                count=len(titles), titles=[title for _at, title in titles])  # fmt: skip
    if levels is None:
        from manuscript_guard.auditing.pdf import UNPLACED

        return say("{file}: {none}, and {named} could not be placed: {why}; its lines were "
                   "placed in no section; {styles}", file=path.name, none=none, named=named,
                   why=UNPLACED, styles=styles)  # fmt: skip
    return say(
        "{file}: {none}, so {named} was read as a heading, in bold or not, as `init --from` "
        "makes them; a title that names no section is read as text; {styles} for a reading "
        "that rests on no list of names" if one else
        "{file}: {none}, so {named} were read as its headings, in bold or not, as `init --from` "
        "makes them; a title that names no section is read as text; {styles} for a reading "
        "that rests on no list of names",
        file=path.name, none=none, named=named, styles=styles)  # fmt: skip


def _set_aside(document) -> str:
    """Why a .docx's heading styles were set aside (`text.docx.styles_set_aside`)."""
    count = len(document.headings)
    return say("its one paragraph in a heading style names no section alone, and its typed "
               "titles name an Abstract and a Results" if count == 1 else
               "none of its {count} paragraphs in a heading style names a section alone, and its "
               "typed titles name an Abstract and a Results", count=count)  # fmt: skip


def _structure(text: str, hidden: str, tables: list[Table], document,
               spans: list[tuple[int, int]], original: str,
               named: tuple[str, ...] = ()) -> dict:  # fmt: skip
    """What a Markdown or a .docx paper's Abstract against Results and its flows are read
    from: where each line stands under its own headings, a Word document's by their styles;
    the lines in a table; its lists, a Word document's by their levels; and the counts in
    its text boxes. The lines after its reference lists `spans` and before the next heading
    are searched (`auditing.abstract._past_the_lists`), a list resumed there read in its
    `original` text, before the cut (`resumed_lists`). Each file is placed alone: a file
    with no Abstract is reported whole (round 2 of #472, DESIGN.md, "Known gaps"). `named`
    are the titles `--results` gives (`auditing.abstract.placed`)."""
    from manuscript_guard.auditing.abstract import placed
    from manuscript_guard.stats.flows import boxed_counts, docx_lists, markdown_lists
    from manuscript_guard.text.sections import Section, scannable, split_sections

    if document is None:
        sections = [s for s in split_sections(scannable(text)) if s.level]
        lines = frozenset(cell.line for table in tables for row in table for cell in row)
        lists = markdown_lists(text, hidden)
        boxed = 0
        notes = footnote_lines(text)
        run_in: frozenset[int] = frozenset()
    else:
        from manuscript_guard.text.docx_abstract import placed_headings

        body = document.body.split("\n")
        # A document with no heading style is placed by its typed titles, where they name
        # its sections and can be placed (`text.docx.typed_heading_levels`); and either by
        # its Abstract's run-in label or the line naming it alone where no heading names it.
        headings = placed_headings(document)
        sections = [Section(one.title, one.level, "", one.line + 1) for one in headings]
        # A run-in label's line is a paragraph's too, whose sentences are read.
        run_in = frozenset(one.line + 1 for one in headings if one.run_in)
        lines = frozenset(at + 1 for at in document.cells)
        lists = docx_lists(body, dict(document.levels), {one.line + 1: one.level
                                                          for one in headings})  # fmt: skip
        boxed = boxed_counts(document.boxed)
        # The notes, read after the body, under its last heading (`read_paper`).
        last = document.body.count("\n") + 1
        notes = frozenset(range(last + 1, text.count("\n") + 2)) if document.notes else frozenset()
    heads = frozenset(section.line - 1 for section in sections)
    compared = (markdown_compared(original, spans, heads) if document is None
                else docx_compared(document, spans, heads))  # fmt: skip
    place, abstract, results, found = (placed(sections, notes, compared, named) if sections
                                       else (None, False, False, ()))  # fmt: skip
    return {"place": place, "abstract": abstract, "results": results, "named": found,
            "table_lines": lines,
            "lists": tuple(lists), "boxed": boxed,
            "part": _parts(sections, document), "heading_lines": _heading_lines(
                text, sections) - run_in}  # fmt: skip


def _parts(sections: list, document) -> Callable[[int], object] | None:
    """Where each line stands for the reader options that read sentences
    (`auditing.sentences.placing`); a Word document's footnotes and endnotes, read after its
    body, in no part, and not under its last heading (round 2 of #482)."""
    from manuscript_guard.auditing.sentences import Place, placing

    if not sections:
        return None
    place = placing(sections)
    if document is None or not document.notes:
        return place
    last = document.body.count("\n") + 1
    return lambda line: place(line) if line <= last else Place()


def _heading_lines(text: str, sections: list) -> frozenset[int]:
    """The lines a paper's headings stand on, a setext heading's underline among them."""
    lines = text.split("\n")
    found = set()
    for section in sections:
        found.add(section.line)
        below = lines[section.line] if section.line < len(lines) else ""
        if re.fullmatch(r"[ ]{0,3}(?:=+|-+)[ \t]*", below):
            found.add(section.line + 1)
    return frozenset(found)


def _latex_structure(latex, named: tuple[str, ...] = ()) -> dict[Path, dict]:
    """What each LaTeX file's Abstract against Results and flows are read from: where each
    of its lines stands under the headings its document prints over it (`printed`, read
    back to the `.tex` line by `place_line`), the lines of its tables, and its lists. `named`
    are the titles `--results` gives (`auditing.abstract.placed`)."""
    from manuscript_guard.auditing import abstract as placing
    from manuscript_guard.auditing import sentences
    from manuscript_guard.auditing.sentences import place_tex_lines
    from manuscript_guard.stats.flows import latex_lists
    from manuscript_guard.text.latex.printed import printed
    from manuscript_guard.text.sections import scannable, split_sections

    hidden = {file.path: file.hidden for file in latex.files}
    found: dict[Path, dict] = {}
    for tree in latex.trees:
        sources = [source for _path, source in tree.files
                   if not source.path.lower().endswith(".sty")]  # fmt: skip
        view = printed(sources)
        sections = [s for s in split_sections(scannable(view.text)) if s.level]
        place, abstract, results, found_named = (
            placing.placed(sections, named=named) if sections
            else (None, False, False, ()))  # fmt: skip
        by_line = placing.place_lines(view, place) if place is not None else {}
        parts = (place_tex_lines(view, sentences.placing(sections)) if sections
                 else {})  # fmt: skip
        for path, source in tree.files:
            if path in found or path not in hidden:
                continue
            at = _at_line(by_line.get(source.path, {}), None)
            part = _at_line(parts.get(source.path, {}), sentences.Place())
            text = source.text
            lines = frozenset(line for start, end in source.reading.tables
                              for line in range(text.count("\n", 0, start) + 1,
                                                text.count("\n", 0, end) + 2))  # fmt: skip
            found[path] = {"place": at if place is not None else None, "abstract": abstract,
                           "results": results, "named": found_named, "table_lines": lines,
                           "lists": tuple(latex_lists(source, hidden[path])),
                           "part": part if sections else None}  # fmt: skip
    return found


def _at_line(mapped: dict[int, object], before: object) -> Callable[[int], object]:
    """Where a line of a LaTeX file stands: as the last line mapped at or before it stands,
    or `before` above the first."""
    from bisect import bisect_right

    ordered = sorted(mapped)

    def at(line: int) -> object:
        index = bisect_right(ordered, line) - 1
        return mapped[ordered[index]] if index >= 0 else before

    return at


def unread_shapes(path: Path, text: str) -> list[str]:
    """The lines of a Markdown paper that `check` and the build refuse, since the audit reads
    them as they do and pandoc may not: a line of backticks or tildes that is not a plain
    listing's (`fences.unclear_fence_lines`), and a comment opened in a list item or the
    like that pandoc ends with the item (`comments.unclear_comment_lines`). Around either
    the audit read code or a comment where pandoc printed prose, reported no numbers, and
    `--strict` passed."""
    return [
        *(
            say("{file}: line {line} is a line of backticks or tildes that is not a plain fenced "
                "listing, so what pandoc prints around it may not be what was audited",
                file=path.name, line=line)
            for line in unclear_fence_lines(text, front_matter_end(text))
        ),
        *(
            say("{file}: line {line} opens an HTML comment in a list item, a quotation, a "
                "definition, a footnote or a line block, which pandoc may print as text where it "
                "was not audited", file=path.name, line=line)
            for line in unclear_comment_lines(text)
        ),
    ]  # fmt: skip


def read_figure(path: Path) -> str | None:
    from manuscript_guard.gates.figures import _extract_text

    return _extract_text(path)


#: A numbered citation marker ending an atom, as the atom has it: its closing `]` trimmed.
_MARKER_AT_END = re.compile(r"\[\s*\d{1,3}(?:\s*[,;]\s*\d{1,3}|\s*[-–—]\s*\d{1,3})*\s*\]?$")


#: The runs the marker rule took whole before its prefix was narrowed: letters, digits and
#: `.%)`, then the marker, as the atom has it.
_ONCE_TAKEN = re.compile(r"[\w.%)]*\[\s*\d{1,3}(?:\s*[,;]\s*\d{1,3}|\s*[-–—]\s*\d{1,3})*\s*\]?")
#: The marker whole, from its `[` in the source: the rule required its `]`, and the atom may
#: stop before it, at the first number of a spaced list, `[1, 2]`.
_WHOLE_MARKER = re.compile(r"\[\s*\d{1,3}(?:\s*[,;]\s*\d{1,3}|\s*[-–—]\s*\d{1,3})*\s*\]")


def _apart(atom: Atom) -> list[tuple[Atom, bool]]:
    """An atom with a citation marker glued to a number, as the number and the marker, each
    with whether it is the number read apart.

    An atom runs to the next space, so `(95% CI 1.20, 9.99)[12]` arrives as `9.99)[12`, and
    the marker rule, spanning the word before a marker, filed the bound with the citation: it
    was never compared with the outputs. Read apart, the value is audited like any other and
    the marker is still a citation. A word before a marker has no digit, and stays whole.

    Only a run the rule took whole is read apart. That rule hid every number in it, so
    reading one apart can only add to what is compared. A run it did not take was listed
    whole, and splitting one handed its bracket to the marker rule: in `OR=3[1,20-9,99]` or
    `(Q1–Q3)[55–72]` an interval's bounds were filed as a citation.
    """
    marker = _MARKER_AT_END.search(atom.text)
    value = atom.text[: marker.start()] if marker else ""
    if marker is None or not DIGIT.search(value) or not _ONCE_TAKEN.fullmatch(atom.text):
        return [(atom, False)]
    if not _WHOLE_MARKER.match(atom.source, atom.start + marker.start()):
        return [(atom, False)]
    pieces: list[tuple[Atom, bool]] = []
    for raw, offset in ((value, 0), (marker.group(0), marker.start())):
        text, start = trim(raw, atom.start + offset)
        if text and DIGIT.search(text):
            end, col = start + len(text), atom.col + start - atom.start
            pieces.append((replace(atom, text=text, start=start, end=end, col=col), offset == 0))
    return pieces


#: A year on its own, which a number read apart from a marker may be: `(2019)[4]`.
_YEAR = re.compile(r"(?:19|20)\d{2}[a-z]?")


#: A bracketed range or pair of whole numbers after a value, `64 [55-72]` or `7 [4, 12]`.
#: The value may have a decimal point or a decimal comma, `12,5 [10-15]`, and a percent sign
#: spaced or not, `45 % [40-50]`. A value grouped in thousands, `1,204 [1,100-1,300]`, is
#: read first and as such, and its bounds may be grouped too: read as a decimal comma, `1,204
#: [1-3]` would enclose 1.204. The bounds are otherwise whole numbers of a citation's size,
#: which are what the marker rule takes: a bound with a decimal comma would make a citation
#: of `[4,12-15]` an interval from 4.12. Its brackets may be escaped, `64 \\[55-72\\]`, as
#: pandoc writes them, since the marker rule reads a citation so escaped (round 2 of #463).
_GROUPED = r"[1-9]\d{0,2}(?:,\d{3})+"
_AFTER_A_VALUE = re.compile(
    r"(?<![\w.,\[])"
    rf"(?:(?P<grouped>{_GROUPED})\s*"
    r"\\?\[\s*(?P<grouped_low>\d{1,3}(?:,\d{3})*)\s*(?:[,;]|[-–—])\s*"
    r"(?P<grouped_high>\d{1,3}(?:,\d{3})*)\s*\\?\]"
    r"|(?P<value>\d+(?:[.,]\d+)?)(?:\s?%)?\s*"
    r"\\?\[\s*(?P<low>\d{1,3})\s*(?:[,;]|[-–—])\s*(?P<high>\d{1,3})\s*\\?\])"
)


def _encloses(match: re.Match[str]) -> bool:
    """Whether the bounds `_AFTER_A_VALUE` found enclose the value written before them."""
    if match["grouped"]:
        low, value, high = (
            int(match[name].replace(",", "")) for name in ("grouped_low", "grouped", "grouped_high")
        )
        return low <= value <= high
    return int(match["low"]) <= float(match["value"].replace(",", ".")) <= int(match["high"])


def _within(spans: list[tuple[int, int]], starts: list[int], atom: Atom) -> bool:
    """Whether `atom` lies inside one of `spans`, which are sorted and do not overlap."""
    index = bisect.bisect_right(starts, atom.start) - 1
    return index >= 0 and atom.end <= spans[index][1]


def _intervals(text: str) -> list[tuple[int, int]]:
    """Where a bracketed run of whole numbers is an interval rather than a citation marker.

    Both are written `[55-72]`, and the marker rule took every one for a citation, so the
    bounds of a median [IQR] or a range were never audited. An interval encloses the value
    written before it, `64 [55-72]`; a citation range does not, `12% [4-6]`. A citation that
    happens to enclose a number before it, `found 2 [1,3]`, is read as an interval and listed;
    the reference census counts its entries as cited all the same (`references.enclosed_in`).
    """
    return [
        (match.end("grouped") if match["grouped"] else match.end("value"), match.end())
        for match in _AFTER_A_VALUE.finditer(text)
        if _encloses(match)
    ]


def _masked(text: str, printed_as_typed: bool) -> str:
    """`text` masked, as `mask` does for Markdown, or, where `printed_as_typed`, with no HTML
    comment: a .docx and a figure print `<!--` as typed, and their text went through the
    same mask as Markdown, so a paragraph that mentions both markers hid everything between
    them. There each `<!--` is masked with its last hyphen made another character, so that
    it opens nothing and every other region is masked as before, and the hyphen is put back
    wherever it was left readable.

    A comment's line breaks are hidden with it, as `mask` hides them, so that no sentence
    read here ends at a blank line inside one. Its lines are counted in `_lined`."""
    if not printed_as_typed:
        return mask(text)
    opens_nothing = mask(text.replace("<!--", "<!-\N{HYPHEN}"))
    kept = zip(opens_nothing, text, strict=True)
    return "".join(NUL if hidden == NUL else typed for hidden, typed in kept)


def _lined(source: _Source) -> str:
    """What a source's lines are counted in: its masked text with every line break of its
    text where the text has it (`kept_breaks`), a comment's too, which `hidden` hides. The
    audit takes lines from it beside the sections placed on the file's own lines, and a
    comment of several lines put every number after it as many lines too early, in the
    section above, where they were counted in `hidden`. "" for a LaTeX file, whose view
    holds its lines already."""
    return "" if source.latex is not None else kept_breaks(source.text, source.hidden)


def doc_passed_over(path: Path) -> str:
    """What the report says of a .doc found in a folder given as a paper: the advice a .doc
    named on its own is refused with, under the path it was found at, where it is a compound
    file. A file named .doc that is none, Rich Text or a web page saved under that name, is
    not called a Word 97-2003 document."""
    try:
        with path.open("rb") as handle:
            opening = handle.read(len(COMPOUND_FILE))
    except OSError as exc:
        return say("{file} could not be read ({why}), and was not audited",
                   file=path.as_posix(), why=str(exc))  # fmt: skip
    if is_compound_file(opening):
        return compound_file_said(path.as_posix(), path)
    return say("{file} is named .doc but is no Word 97-2003 document, and is not read: open it "
               "in Word and save it as a Word document (.docx)", file=path.as_posix())  # fmt: skip


def is_lock_file(path: Path) -> bool:
    """Whether `path` is the file Word keeps beside a document while it is open, "~$" and
    the rest of the document's name, which holds no paper."""
    return path.name.startswith("~$")


@texts_once()
def audit(
    papers: list[Path],
    backing: list[Path] | None,
    *,
    figures: list[Path] | None = None,
    classifier: Classifier | None = None,
    whole_numbers: tuple[str, ...] = (),
    binary: tuple[str, ...] = (),
    non_negative: tuple[str, ...] = (),
    passed_over: list[Path] | None = None,
    found_tex: list[Path] | None = None,
    minimum: int | None = None,
    design: str | None = None,
    cited: bool = False,
    answers=None,
    known: tuple[str, ...] = (),
    found: Sequence[Path] = (),
) -> AuditReport:
    """`whole_numbers` names the rows of the papers' tables whose cells are means of whole
    numbers, which are held to their column's n (`stats/granularity.py`), and `binary` those
    whose cells are means and SDs of numbers each 0 or 1 (`auditing.spreads`). `passed_over` is
    each .doc a folder given as a paper held, which is named in the report and not read.
    `backing` None is no outputs given: every number is read and classified, and none is
    compared. A `.tex` among `papers` is an entry (`auditing.latex`); `found_tex` are the
    other `.tex` files of a folder given, read where an entry inputs them. `minimum` is the
    data custodian's, below which a count held back that a total gives away is said.
    `design` is the study's design the reader declares: an observational study's causal
    words are read (`auditing.causal`), and a trial's tables of baseline characteristics
    (`auditing.baseline`); `cited` asks for each citation beside its sentence
    (`auditing.cited`). `answers` are the author's to the Abstract against Results'
    questions (`auditing.abstract.Answers`), None where none was given. `known` are
    the reader's own words: a number printed exactly as one is a name (`auditing.names`).
    `found` are the papers found in a folder given and not named (`load_backing`)."""
    from manuscript_guard.auditing.progress import step

    step("read")
    # `rendered=True`: an existing paper has been through citeproc, so its citations are
    # "(Smith 2019)" rather than [@key]. That is the one place the audit-only rules apply.
    classifier = classifier or Classifier.load(rendered=True)
    values, used, skipped = (load_backing(backing, papers, found) if backing is not None
                             else (set(), [], []))  # fmt: skip
    report = AuditReport(
        backing_values=values, backing_files=tuple(used), skipped=skipped,
        whole_numbers=whole_numbers, whole_numbers_unfound=list(whole_numbers),
        binary=binary, binary_unfound=list(binary),
        non_negative=non_negative, non_negative_unfound=list(non_negative),
        passed_over=[Notice(doc_passed_over(path), path.name) for path in passed_over or []],
        compared=backing is not None, minimum=minimum,
        results_named=tuple(answers.results) if answers is not None else (),
    )  # fmt: skip

    # Each source, whether a line may be taken for a reference entry by its shape, and
    # whether each of its lines is a block of its own. The shape only counts where no
    # heading said where the reference list is: once one has, the shape can only ever be
    # wrong, and in Markdown a line is a physical line, so a wrapped paragraph can open on
    # anything. A .docx and a figure are read a paragraph or an element per line; Markdown
    # and plain text are read as pandoc reads them.
    sources = _read_sources(report, papers, found_tex or [])
    from manuscript_guard.auditing.references import held_across

    # A list whose own file cites nothing is held to every file read (round 2 of #790).
    report.references = held_across(report.references)
    step("numbers")
    read = len(sources)
    for path in figures or []:
        text = read_figure(path)
        if text is None:
            report.unreadable.append(
                say("{file}: no text layer, so its numbers cannot be audited", file=path.name)
            )
            continue
        if not text.strip():
            # matplotlib's default draws every label as outlines, so a figure full of numbers
            # reads as empty — and was listed as audited, with nothing unmatched in it.
            report.unreadable.append(say(
                "{file}: no text at all, so nothing in it was audited; labels drawn as outlines "
                "look like this (matplotlib: rcParams['svg.fonttype'] = 'none')", file=path.name,
            ))  # fmt: skip
            continue
        # A figure prints `<!--`, as a .docx does.
        hidden = _masked(text, printed_as_typed=True)
        sources.append(_Source(path, text, hidden, text, text, (), False, True))

    report.papers = tuple(source.path for source in sources)
    from manuscript_guard.stats.adjusted import adjustment
    from manuscript_guard.stats.one_sided import one_sided_tests

    adjusted = _said(report, sources[:read], adjustment)
    one_sided = _said(report, sources[:read], one_sided_tests)
    from manuscript_guard.auditing.registration import named_in

    # The papers' own registration numbers, asked of their registries only under --lookup.
    for source in sources[:read]:
        report.registered += named_in(source.path, source.hidden, source.text)
    pieces = []
    if report.compared:
        from manuscript_guard.auditing.percentages import Percentages
        from manuscript_guard.auditing.roundings import Roundings

        report.roundings = Roundings.of(values)
        report.percentages = Percentages.of(values)
    for source in sources:
        report.read["tables"] = report.read.get("tables", 0) + len(source.tables)
        report.read["headings"] = report.read.get("headings", 0) + len(source.heading_lines)
        atoms = _read_numbers(report, source, classifier, values, adjusted.get(source.path),
                              known, one_sided.get(source.path))  # fmt: skip
        _flows(report, source)
        pieces.append(_piece(source, atoms))
    from manuscript_guard.auditing.abstract import against_results

    report.abstract = against_results(pieces, answers, _named(sources))
    # A share of the Abstract its counts beside it do not give is a number that does not fit
    # the ones beside it, and so is one written anywhere else in a paper's sentences, listed
    # with the rest, by paper in the order read and by line.
    report.read["shares"] = report.read.get("shares", 0) + report.abstract.shares
    elsewhere = _written_shares(report, sources[:read], pieces[:read])
    if report.abstract.arithmetic or elsewhere:
        order = {path: at for at, path in enumerate(report.papers)}
        report.disagreements = sorted(
            [*report.disagreements, *report.abstract.arithmetic, *elsewhere],
            key=lambda d: (order.get(d.source, len(order)), d.line))  # fmt: skip
    from manuscript_guard.auditing import baseline, causal

    if design in causal.DESIGNS or cited:
        # The papers' sentences, not the figures': a PDF may be either (`auditing.pdf`).
        _read_sentences(report, sources[:read], papers, design, cited)
    if design in baseline.DESIGNS:
        # The papers' tables, not the figures'.
        report.baseline = baseline.baseline_tables(sources[:read], design)
    return report


def _said(report: AuditReport, sources: list[_Source], read) -> dict[Path, object]:
    """Each paper's file, a LaTeX paper's every file, by its path, with the first statement
    `read` finds in the paper (`auditing.adjusted.statement`), that its P values are adjusted
    for multiple comparisons or its tests one-sided, where it makes one: its files read in
    order, outside its reference list."""
    from manuscript_guard.auditing import sentences
    from manuscript_guard.auditing.adjusted import statement

    paper_of = {path: tree.entry for tree in report.trees for path, _source in tree.files}
    first: dict[Path, object] = {}
    for source in sources:
        paper = paper_of.get(source.path, source.path)
        if paper in first:
            continue
        # A heading ends the sentence before it and opens none: "Methods" is no part of the
        # statement under it.
        cuts = (sentences.latex_cuts(source.latex) if source.latex is not None else tuple(
            at for span in sentences.line_spans(source.text, source.heading_lines)
            for at in span))  # fmt: skip
        found = statement(source.path, source.hidden, _lined(source) or source.hidden,
                          lines=source.lines_are_blocks and not source.wrapped,
                          cuts=tuple(cuts), read=read)  # fmt: skip
        if found is not None:
            first[paper] = found
    return {source.path: first[paper_of.get(source.path, source.path)] for source in sources
            if paper_of.get(source.path, source.path) in first}  # fmt: skip


def _in_order(report: AuditReport, sources: list[_Source], papers: list[Path]) -> list:
    """The sources in the order the papers were given, a LaTeX file at its entry's place:
    the Markdown and Word papers are read before the LaTeX ones (round 2 of #482)."""
    entry_of = {path: tree.entry for tree in report.trees for path, _source in tree.files}
    given = {path: at for at, path in enumerate(papers)}

    def at(source: _Source) -> int:
        return given.get(entry_of.get(source.path, source.path), len(given))

    return sorted(sources, key=at)


def _read_sentences(report: AuditReport, sources: list[_Source], papers: list[Path],
                    design: str | None, cited: bool) -> None:  # fmt: skip
    """The causal words of `design`, and the cited sentences, of every paper read."""
    from manuscript_guard.auditing.causal import DESIGNS, causal_words
    from manuscript_guard.auditing.cited import cited_sentences

    views = [view for source in _in_order(report, sources, papers)
             for view in _views(source)]
    if design in DESIGNS:
        report.causal = causal_words(views, design)
    if cited:
        report.cited = cited_sentences(views, _lists(report))


#: What is said of a front matter's abstract that is no plain text.
UNREAD_FRONT_MATTER = say("its front matter's abstract is a list or a mapping, not a plain "
                          "string, so its sentences were not read")


def _views(source: _Source) -> list:
    """One paper as its sentences are read (`auditing.sentences`): a Markdown file as
    pandoc prints it, a Word document a paragraph a line, a LaTeX file what it prints, each
    with its citations. A Markdown file's front matter is no body text: its abstract, where
    it is a plain string, is read as a text of its own, as the Abstract, at its key's line
    (round 1 of #482), and any other abstract there is said not to be read."""
    from manuscript_guard.auditing import sentences
    from manuscript_guard.claims import readable
    from manuscript_guard.text.masking import front_matter_abstract

    if source.latex is not None:
        read = source.hidden.replace("\N{RIGHT SINGLE QUOTATION MARK}", "'")
        return [sentences.View(source.path, source.text, read, place=source.part,
                               cuts=sentences.latex_cuts(source.latex),
                               cites=tuple(sentences.latex_cites(source.latex, read)),
                               headings=sentences.latex_headings(source.latex),
                               markdown=False)]  # fmt: skip
    # A .docx a paragraph a line, a PDF a line of a paragraph a line: neither is Markdown.
    typed = source.lines_are_blocks
    docx = typed and not source.wrapped
    read = (source.hidden.replace("\N{RIGHT SINGLE QUOTATION MARK}", "'") if typed
            else readable(source.text))  # fmt: skip
    cites = sentences.cites_in_text(source.text, source.hidden, _intervals(source.plain))
    head = 0 if typed else front_matter_end(source.text)
    found = front_matter_abstract(source.text) if head else None
    views, notes = [], ()
    if head:
        read = "".join(char if char == "\n" else NUL for char in read[:head]) + read[head:]
        cites = [cite for cite in cites if cite.start >= head]
    if found is not None and found[1]:
        line, value = found
        views.append(sentences.View(
            source.path, value, readable(value), line_offset=line - 1,
            place=lambda _line: sentences.Place(sentences.ABSTRACT, sentences.ABSTRACT),
            cites=tuple(sentences.cites_in_text(value, _masked(value, printed_as_typed=False),
                                                _intervals(value))),
        ))  # fmt: skip
    elif found is not None:
        notes = (UNREAD_FRONT_MATTER,)
    # A front matter's abstract first: it stands before the body (round 2 of #482).
    return [*views, sentences.View(
        source.path, source.text, read, lines=docx, place=source.part, cites=tuple(cites),
        notes=notes, headings=sentences.line_spans(source.text, source.heading_lines),
        markdown=not typed)]


def _lists(report: AuditReport) -> dict[Path, object]:
    """Each file's reference list: a Markdown or Word paper's own, and for each file of a
    LaTeX tree its document's."""
    found: dict[Path, object] = {}
    trees = {tree.entry: tree for tree in report.trees}
    for census in report.references:
        tree = trees.get(census.path)
        for path in ([path for path, _source in tree.files] if tree else [census.path]):
            found.setdefault(path, census)
    return found


def _written_shares(report: AuditReport, sources: list[_Source],
                    pieces: list) -> list[Disagreement]:  # fmt: skip
    """Each share a paper writes in a sentence beside both its counts (`shares.written_shares`)
    that they do not give, by the heading it stands under (Basile, 2026-11-13, after #664).
    Not a table's, which `_disagreements` reads as a table, nor one of an Abstract the
    Abstract against Results compared, which holds its own (`auditing.abstract`). A share
    that fits says nothing."""
    from manuscript_guard.auditing.abstract import _around, _kept, where
    from manuscript_guard.stats import shares

    found = []
    for source, piece in zip(sources, pieces, strict=True):
        def read(line: int, source=source, piece=piece) -> bool:
            if line in source.table_lines:
                return False
            return not (report.abstract.compared and where(piece, line) == "abstract")

        text = _kept(source.hidden, read, piece.lined)
        for share, at in shares.written_shares(text):
            report.read["shares"] = report.read.get("shares", 0) + 1
            if not shares.off(share):
                continue
            line = piece.line(at)
            # Keyed by the share as typed, in its sentence (`keys`).
            found.append(Disagreement(source.path, line,
                                      _under(report, source, piece, line, share),
                                      _around(text, at, share), subject=share.printed,
                                      sentence=placed(source.hidden, at), at=at))  # fmt: skip
    return found


def _under(report: AuditReport, source: _Source, piece, line: int, share) -> str:
    """What is said of a share, opened with where it stands: "in the Abstract, " in the
    Abstract, "in Results, " under any other heading, the title in quotes where a comma is
    in it; nothing under none, nor in a .docx, whose place in the report names its section
    already, "Results, paragraph 3" (the coordinator's choice on round 1 of #668)."""
    from manuscript_guard.auditing.abstract import where

    said = described_share(share)
    if source.path in report.places:
        return said
    if where(piece, line) == "abstract":
        return say("in the Abstract, {share}", share=said)
    title = source.part(line).title if source.part is not None else ""
    if not title:
        return said
    return say('in "{section}", {share}' if "," in title else "in {section}, {share}",
               section=title, share=said)  # fmt: skip


def _named(sources: list[_Source]) -> dict[str, str]:
    """Each title `--results` gives that a heading of a paper has, as
    `auditing.abstract.given_title` gives it, and how its headings were read, over all of
    them (`auditing.abstract.merged`)."""
    from manuscript_guard.auditing.abstract import merged

    return merged([one for source in sources for one in source.named])


def _piece(source: _Source, atoms: list[Atom]):
    """One source as the Abstract against Results reads it (`auditing.abstract`)."""
    from manuscript_guard.auditing.abstract import Piece

    return Piece(source.path, source.hidden, source.place, source.table_lines, source.abstract,
                 source.results, tuple(atoms), _lined(source), source.text)  # fmt: skip


def _flows(report: AuditReport, source: _Source) -> None:
    """Each list of one source read as a flow and held to its arithmetic (`stats/flows.py`),
    and a note where its text boxes give the counts a flow drawn in boxes would. A broken
    flow is counted where a heading over it, or the caption or paragraph before it, names a
    flow; under none it is a note, since a list of subgroups has the same shape (Basile,
    2026-10-29)."""
    from manuscript_guard.stats.flows import flows_in

    for flow in flows_in(list(source.lists)):
        report.flows_read += flow.read
        report.flows_named += flow.read and flow.named
        if flow.named:
            report.flows_broken += [Disagreement(source.path, flow.line, problem, flow.context)
                                    for problem in flow.problems]  # fmt: skip
        else:
            report.flow_notes += [
                Disagreement(source.path, flow.line,
                             say("{problem}; no heading over the list, nor the caption or "
                                 "paragraph before it, names a flow, so it is not counted",
                                 problem=problem), flow.context)
                for problem in flow.problems
            ]  # fmt: skip
        report.flow_notes += [Disagreement(source.path, flow.line, note, flow.context)
                              for note in flow.notes]  # fmt: skip
    if source.boxed >= 2:
        report.flow_notes.append(Disagreement(
            source.path, 0,
            say("its text boxes give {count} counts (n = N), as a flow drawn in boxes does: a "
                "drawing is not read as a flow, a list is", count=source.boxed), ""))  # fmt: skip


def _read_numbers(
    report: AuditReport, source: _Source, classifier: Classifier, values: set[str],
    adjusted: object = None, known: tuple[str, ...] = (), one_sided: object = None,
) -> list[Atom]:
    """Every number of one source, classified and, where outputs were given, compared; the
    numbers the classifier left unexplained are returned, for the Abstract against Results.
    `adjusted` is where its paper says its P values are adjusted, `one_sided` where it says
    its tests are one-sided, None where it does not. A number not found that is a name with a
    digit in it, one of `known` among them, is listed apart (`auditing.names`)."""
    from manuscript_guard.auditing.names import is_known, is_name

    rendered_only = {
        rule.id for rule in (*classifier.structural, *classifier.conventions) if rule.audit_only
    }
    # The same rules less those, for a number read apart from its marker: not part of a
    # citation, bar a year, but perhaps a page (`(Smith 2019, p. 12)[5]`) or a version.
    source_rules = replace(
        classifier,
        conventions=tuple(r for r in classifier.conventions if not r.audit_only),
        structural=tuple(r for r in classifier.structural if not r.audit_only),
        _memo={},
    )
    path, text, hidden = source.path, source.text, source.hidden
    found, asked = _disagreements(path, hidden, list(source.tables), report.read, _lined(source),
                                  _Asking(adjusted, _weighted(source), report.placers,
                                          one_sided))  # fmt: skip
    report.arithmetic_asked += asked
    if report.whole_numbers:
        found = sorted(found + _whole_number_means(report, path, list(source.tables)),
                       key=lambda d: d.line)  # fmt: skip
    if report.non_negative:
        from manuscript_guard.auditing.skew import non_negative_means

        found = sorted(found + non_negative_means(report, path, list(source.tables), text),
                       key=lambda d: d.line)  # fmt: skip
    report.disagreements += found
    if report.binary:
        binary_means(report, path, list(source.tables))
    _margins(report, path, list(source.tables))
    scan = source.scan(classifier)
    source_scan = None
    intervals = _intervals(source.plain)
    starts = [start for start, _end in intervals]
    pieces = [piece for atom in find_atoms(text, hidden) for piece in _apart(atom)]
    unexplained: list[Atom] = []
    for atom, read_apart in pieces:
        if not _within(intervals, starts, atom):
            verdict = classifier.classify(atom, None, scan)
            # A number read apart from its marker may be a label, `Table 2[3]`, but not
            # part of a citation, bar a year: the author-year rule took the `9.99` of
            # `(2019; 95% CI 1.20, 9.99)[12]` for one.
            if read_apart and verdict.rule in rendered_only and not _YEAR.fullmatch(atom.text):
                if source_scan is None:
                    source_scan = source.scan(source_rules)
                verdict = source_rules.classify(atom, None, source_scan)
            if verdict.kind != UNCLASSIFIED:
                report.classified += 1
                continue
        unexplained.append(atom)
        if not report.compared:
            report.uncompared += 1
            continue
        candidate = Candidate(
            text=atom.text,
            normalised=normalise_number(atom.text),
            source=path,
            line=atom.line,
            context=around(atom),
            at=atom.start,
            sentence=placed(text, atom.start),
        )
        # Every number the atom carries has to be in the outputs, not just one of them:
        # an interval is accounted for when both its bounds are, and "0.72-0.99" with
        # only 0.72 published is exactly the discrepancy this command is for.
        parts = _as_printed(atom.text)
        stored = [normalise_number(part) in values for part in parts]
        matched = all(stored)
        # A number found only as a rounding counts apart from a match and outside --strict, as
        # the Abstract against Results counts the same relation (#839): each part that is not
        # in the outputs as it stands is a rounding of a number there.
        rounded = not matched and all(
            found or report.roundings.holds(part)
            for part, found in zip(parts, stored, strict=True)
        )
        proportions = [] if matched or rounded else _proportions(
            report, atom, parts, source)  # fmt: skip
        # A line shaped like a reference entry is compared like any other. Its numbers
        # are most likely a volume, a page and a year, so a miss is listed apart from
        # the findings rather than among them, and so is a rounding, which a volume and a
        # page nearly always are of some number; a hit counts as a reference. The shape
        # used to decide instead, and a caption it accepted hid every number it held.
        if source.by_shape and looks_like_reference(atom.line_text):
            if matched:
                report.classified += 1
            else:
                report.reference_like.append(candidate)
        elif matched:
            report.matched.append(candidate)
        elif is_name(atom.text, known) or (
            known and any(is_known(one, known) for one in written(atom, hidden))
        ):
            # Before a rounding: no digit of a name is a quantity the outputs could round.
            report.names.append(candidate)
        elif rounded:
            report.rounded.append(candidate)
        elif proportions:
            report.as_percentage.append((candidate, " and ".join(proportions)))
        else:
            report.unmatched.append(candidate)
    return unexplained


def _proportions(
    report: AuditReport, atom: Atom, parts: list[str], source: _Source
) -> list[str]:
    """The proportions of the outputs the numbers of an atom typed with a percent sign are
    percentages of, or nothing where one of them is of none: each bound of "72-82%"."""
    from manuscript_guard.auditing.percentages import stands_alone, typed_after

    if not typed_after(atom.text, source.hidden, atom.end) or not stands_alone(
        source.text, source.hidden, atom.start, source.latex is not None
    ):
        return []
    found = [report.percentages.proportion(part) for part in parts]
    return [one for one in found if one] if all(found) else []


def _whole_number_means(report: AuditReport, path: Path, tables: list[Table]) -> list[Disagreement]:
    """Each mean in a row --whole-numbers named, held to its column's n: returned where no
    whole total gives it, and listed apart where its n is too large to tell. A label under
    which a mean is read is taken off the labels that read nothing."""
    found = []
    for table in tables:
        for mean in table_means(table, report.whole_numbers):
            report.means_read += 1
            report.whole_numbers_unfound = [
                label for label in report.whole_numbers_unfound if not names(label, mean.label)
            ]
            verdict = possible(mean.mean, mean.n)
            if verdict is not False:
                whole_number_sd(report, path, mean)
            if verdict is True:
                continue
            if verdict is None:
                report.means_not_assessable.append(_not_assessable(path, mean))
                continue
            said = described_mean(mean.mean, mean.n)
            if mean.uncertain:
                said = say("{said} (uncertain: {why})", said=said, why=mean.uncertain)
            # Keyed by the mean, its n and its column, in its row of its table (`keys`).
            found.append(Disagreement(path, mean.line, said, mean.context,
                                      subject=f"{mean.mean}/n={mean.n}@{_header_of(table, mean)}",
                                      sentence=in_table(table[0], mean.context)))  # fmt: skip
    return found


#: What a cell of data opens on, its emphasis aside: a figure, after a currency sign, a
#: bracket, a sign or a comparison; or what a cell holds where a datum is not reported, a
#: dash alone, "NR", "NA".
_DATUM = re.compile("\\s*[$(\\[]*\\s*[-+\u2212\u2013\u2014\u00b1<>\u2264\u2265]?\\s*\\d"
                    "|\\s*(?:[-\u2013\u2014]|NR|NA|n/a)\\s*\\Z")


def _not_assessable(path: Path, mean) -> Disagreement:
    """A mean whose n is too large to tell: a note whose item names its own code,
    `mean-not-assessable`, on the fallback (`tests/test_finding_keys_source.py`)."""
    said = say("{mean} of n = {n}", mean=mean.printed, n=mean.n)
    if mean.uncertain:
        said = say("{said} (uncertain: {why})", said=said, why=mean.uncertain)
    return Disagreement(path, mean.line, said, mean.context)


def _header_of(table: Table, mean) -> str:
    """The header cells over a mean's column, joined: in each header row, the first always,
    the cell whose span covers the column, "Treatment (n = 20) / Week 12". The header ends at
    the first row with a cell, after its first, that opens on a figure or a sign, a row of
    data: "45 [30-60]", "12 (60.0%)", "3.1 (1.0), n = 25". "" where none is."""
    from manuscript_guard.stats.shares import _clean, _columns

    def of_data(row) -> bool:
        return any(_DATUM.match(_clean(cell.text)[0].lstrip("*_ ")) for cell in row[1:])

    said = []
    for at, row in enumerate(table[: max(mean.row, 1)]):
        if not row:
            continue
        # A row with no label of its own is a header's, as `stats/margins.py` reads it.
        if at and row[0].text.strip() and of_data(row):
            break
        cell = next((cell for start, cell in _columns(row)
                     if start <= mean.column < start + max(cell.span, 1)), None)  # fmt: skip
        text = " ".join(cell.text.split()) if cell is not None else ""
        if text and text not in said:
            said.append(text)
    return " / ".join(said)


def _margins(report: AuditReport, path: Path, tables: list[Table]) -> None:
    """Each table's totals held to their counts, its characteristics to their column's n,
    and each count it holds back that a total gives away (`stats/margins.py`)."""
    from manuscript_guard.gates.custodian import recoverable

    for table in tables:
        report.sums_off += [Disagreement(path, line.total.count.line, wrong, line.context)
                            for line, wrong in sums_off(table)]  # fmt: skip
        for found in over_n(table):
            listed = report.over_n_rounding if found.rounding else report.over_n
            listed.append(Disagreement(path, found.line, found.message, found.context))
        for found in recoverable(table, report.minimum):
            listed = report.recovered if found.line.explicit else report.recovered_by_n
            listed.append(Disagreement(path, found.member.count.line, said_recovered(found),
                                       found.member.context or found.line.context))  # fmt: skip


@dataclass(frozen=True)
class _Asking:
    """What lets a number that does not fit be asked about instead (`auditing.adjusted`):
    where the paper says its P values are adjusted, None where it does not; for each table,
    what says its shares are weighted, or None; what places a line of each paper; and where
    the paper says its tests are one-sided, or None."""

    adjusted: object = None
    weighted: tuple = ()
    placers: dict = field(default_factory=dict)
    one_sided: object = None


def _weighted(source: _Source) -> tuple:
    """For each table of `source`, what says its shares are weighted, or None
    (`auditing.adjusted.weighted_tables`). A PDF has none read as cells."""
    from manuscript_guard.auditing.adjusted import weighted_tables

    if not source.tables:
        return ()
    docx = "docx" if is_docx(source.path) else "markdown"
    kind = "latex" if source.latex is not None else docx
    return tuple(weighted_tables(list(source.tables), text=source.text, kind=kind,
                                 latex=source.latex, masked=_legend_mask(source)))  # fmt: skip


def _legend_mask(source: _Source) -> str:
    """What a source's legends are looked for in: its masked text with every line break of
    its text kept (`_lined`), so that a comment of several lines above a legend leaves its
    lines where the text has them (round 3 of #703: `hidden` shifted every later line, and a
    legend read on one line took its words from another)."""
    return _lined(source) or source.hidden


def _disagreements(path: Path, hidden: str, tables: list[Table], read: dict | None = None,
                   lined: str = "", asking: _Asking | None = None,
                   ) -> tuple[list[Disagreement], list]:  # fmt: skip
    """The tests in a paper whose P does not follow from the statistic beside it, the
    estimates whose interval or P does not fit them, and the n (%) in its tables whose share
    is not what the count gives of its denominator, read in its text as masked (`_masked`);
    and apart, those `asking` lets be asked of the author instead (`auditing.adjusted`): a P
    larger than its statistic gives, where the paper says its P values are adjusted, a P a
    one-sided test gives, where the paper says its tests are one-sided, and a share in a
    table that says it is weighted. An interval's P is never asked about: an
    adjustment may widen the interval too, or not. `read` counts the tests judged, the
    intervals and the shares read. Each is said at its line in `lined`, `hidden` with every
    line break of the file (`_lined`), where it is given."""
    from manuscript_guard.auditing.adjusted import asked_one_sided, asked_p, asked_share
    from manuscript_guard.stats.adjusted import larger
    from manuscript_guard.stats.one_sided import fits

    read = {} if read is None else read
    lines = lined or hidden
    asking = asking or _Asking()

    def counted(kind: str) -> None:
        read[kind] = read.get(kind, 0) + 1

    found, asked = [], []
    for test in reported_tests(hidden):
        verdict = judge(test)
        if verdict is not None:
            counted("tests")
        if verdict is None or not verdict.inconsistent:
            continue
        context = " ".join(hidden[test.start : test.end].replace("\x00", " ").split())
        line, said = lines.count("\n", 0, test.start) + 1, described(test, verdict)
        keyed = {"subject": context, "sentence": placed(hidden, test.start), "at": test.start}
        if asking.adjusted is not None and larger(verdict):
            asked.append(replace(asked_p(test, verdict, asking.adjusted, path, asking.placers,
                                         said, context, line), **keyed))  # fmt: skip
            continue
        if asking.one_sided is not None and fits(test, verdict):
            asked.append(replace(asked_one_sided(test, verdict, asking.one_sided, path,
                                                 asking.placers, said, context, line),
                                 **keyed))  # fmt: skip
            continue
        found.append(Disagreement(path, line, said, context, **keyed))
    # And each estimate whose interval, or whose P, does not fit it (`stats/intervals.py`).
    for interval in reported_intervals(hidden):
        counted("intervals")
        context = " ".join(hidden[interval.start : interval.end].replace("\x00", " ").split())
        line = lines.count("\n", 0, interval.start) + 1
        sentence = placed(hidden, interval.start)

        def wrong_in(way: str, interval=interval, context=context, sentence=sentence) -> dict:
            # One estimate is wrong in up to three ways, each a finding of its own.
            return {"subject": f"{context}/{way}", "sentence": sentence, "at": interval.start}

        if outside_interval(interval):
            found.append(Disagreement(path, line, described_outside(interval), context,
                                      **wrong_in("outside")))  # fmt: skip
        share = asymmetry(interval)
        if share is not None and share > ASYMMETRY:
            found.append(Disagreement(path, line, described_asymmetry(interval, share), context,
                                      **wrong_in("asymmetric")))  # fmt: skip
        verdict = p_against(interval)
        if verdict is not None:
            found.append(Disagreement(path, line, described_against(interval, verdict), context,
                                      **wrong_in("p")))  # fmt: skip
    # And each n (%) in a table against its denominator (`stats/shares.py`).
    for at, table in enumerate(tables):
        weighted = asking.weighted[at] if at < len(asking.weighted) else None
        for share in table_shares(table):
            counted("shares")
            if not off(share):
                continue
            # A word in a column's header lets off that column alone, and a row's label that
            # row (rounds 1 and 2 of #703).
            by = weighted.of(share.column, share.line) if weighted is not None else None
            # A cell is keyed by its row, the line it stands on, as its sentence, and by its
            # table's header row, so that a row of another table is no row of this one.
            rows = lines.split("\n")
            row = rows[share.line - 1] if 0 < share.line <= len(rows) else share.context
            header = " | ".join(cell.text for cell in table[0]) if table else ""
            keyed = {"subject": share.printed, "sentence": digest(MAIN, f"{header}\n{row}")}
            if by is not None:
                asked.append(replace(asked_share(share, by, path, described_share(share)),
                                     **keyed))  # fmt: skip
                continue
            found.append(Disagreement(path, share.line, described_share(share), share.context,
                                      **keyed))  # fmt: skip
    return sorted(found, key=lambda d: d.line), sorted(asked, key=lambda d: d.line)


# --------------------------------------------------------------------------- discrimination


@dataclass(frozen=True)
class Discrimination:
    """How much a match is worth, measured against the backing set actually supplied."""

    small_integers: float
    medium_integers: float
    two_decimals: float

    def verdict(self) -> str:
        if self.small_integers > 0.5:
            return (
                "A match on a small integer means almost nothing here. Check those by hand."
            )
        if self.small_integers > 0.2:
            return "Matches on small integers are weak evidence."
        return "Matches carry real information in this project."


def measure_discrimination(values: set[str], roundings: object = None) -> Discrimination:
    """What fraction of arbitrary numbers would match this backing set by chance, or be a
    rounding of a number there where `roundings` is given.

    Reported alongside every audit because the alternative is a clean report that means
    nothing. The predecessor project measured 100% of integers up to 100 as already
    "backed"; a check with that property will tell you a paper is fine no matter what is
    in it.
    """

    def found(printed: str) -> bool:
        return normalise_number(printed) in values or (
            roundings is not None and roundings.holds(printed)
        )

    small = sum(1 for n in range(1, 101) if found(str(n))) / 100
    medium = sum(1 for n in range(1, 1001) if found(str(n))) / 1000
    sample = [f"{n / 100:.2f}" for n in range(100, 1000, 7)]
    decimals = sum(1 for s in sample if found(s)) / len(sample)
    return Discrimination(small_integers=small, medium_integers=medium, two_decimals=decimals)


def render(
    report: AuditReport,
    discrimination: Discrimination | None,
    root: Path | None = None,
    *,
    details: bool = False,
) -> str:
    """The report in its sections (`auditing.report`), every one in full with `details`."""
    from manuscript_guard.auditing.report import render as sections

    return sections(report, discrimination, root, details=details)
