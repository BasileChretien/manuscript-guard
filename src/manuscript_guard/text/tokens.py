"""Finding the things in a manuscript that might be numbers.

The unit is an *atom*: a maximal run of non-whitespace containing at least one digit, with
surrounding punctuation trimmed. Atoms rather than bare numbers, because splitting on
digits alone turns CYP3A4 into "3" and "4" and COVID-19 into "19", and a checker that
reports those has to be silenced to be usable.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from manuscript_guard.text import east_asian

# `\d` is Unicode Nd, which is the right default and misses two families of character that
# render as numbers and read as numbers. A manuscript writing "½ of the cohort" or "④ events"
# said something numeric that no gate saw, because no Nd digit was present anywhere in the
# atom. Both families are listed explicitly rather than taken as the whole of Unicode N:
#
#   Superscripts are deliberately excluded. `m²`, `cm³`, `R²` and `χ²` are units and names,
#   not claims, and admitting them would report every square metre in the paper. `10⁶` is
#   already caught by its `10`.
#   Roman numerals (Nl) are excluded for the same reason: "phase Ⅲ" is a label.
_FRACTIONS = "¼½¾⅐⅑⅒⅓⅔⅕⅖⅗⅘⅙⅚⅛⅜⅝⅞↉"
_ENCLOSED = "①-⒛⓪⓵-⓾❶-➓"
DIGIT = re.compile(f"[\\d{_FRACTIONS}{_ENCLOSED}]")
# The same exponent as pandoc is told to print it, `m^2^`, `mm^3^`, `s^-1^`, and on the
# letter of a statistic, `R^2^`. It was a number: every square metre typed with the signs
# was reported, where `m²` never was. It is read as the character is, and narrowly: one
# digit, with a sign or none, between carets directly after a run of one to three letters,
# which may be in italics as journals set a statistic's letter, `*R*^2^`.
# A power of ten stands after a digit and stays a number, as `10⁶` does by its `10`. More
# than one digit stays one, and so does an exponent on a longer word: `shown^12^` is a
# citation's number typed by hand, and `n^412^` a count.
_UNIT_EXPONENT = re.compile(r"((?<![^\W\d_])[^\W\d_]{1,3}[*_]{0,3})\^[-+−]?\d\^")
# An atom is bounded by whitespace *or* by a masked region. Both boundaries matter, and the
# second one is easy to get wrong: `mask()` preserves offsets by writing NUL, which is not
# whitespace, so a run of `\S+` reaches straight through a mask boundary. Written that way,
# `3.84[@smith2020]` is one atom, that atom contains NUL, and the whole run — the visible
# 3.84 included — was discarded before it was ever classified. Any value written hard against
# a citation, a footnote marker, inline code or a pandoc attribute disappeared from the gate
# that carries the core invariant. Splitting at the mask boundary instead keeps the claim and
# drops only the masked part, which is what masking was always supposed to mean.
# A third boundary is a character of Chinese, Japanese or Korean, which put no space round a
# number: read to the next space, "在120名参与者中，46名好转" was one number (`text.east_asian`).
# What is declared or published with one, "2019年", is held to the run (`written`).
_ATOM = re.compile(rf"(?:[^\s\x00{east_asian.BESIDE}]|{east_asian.KEPT})+")

# Characters of context kept either side of an atom for rule matching. Generous enough for
# the longest shipped pattern and its keyword; small enough that cost is linear in the text.
WINDOW = 160

# Trimmed from either end. Percent, degree and prime are kept: they belong to the value.
# Backticks are delimiters like any other now that inline code is read rather than masked:
# `3.84` is the value 3.84 wrapped in punctuation, and must compare equal to it.
_LEAD = "([{<\"'“‘«¡¿*_~|>#+`"
# `[` trails now that citation *keys* are masked rather than whole brackets: `3.84[@key]`
# leaves the digits hard against an opening bracket, and an atom of `3.84[` matches no
# results display and reads badly in a finding.
_TRAIL = ")]}>\"'”’»,;:!?*_~|.…`["


@dataclass(frozen=True)
class Atom:
    """One candidate number, with everything a classifier needs to judge it."""

    text: str
    start: int
    end: int
    line: int
    col: int
    line_start: int
    line_end: int
    # The document this atom came from, held by reference. `line_text` and `window` used to
    # be materialised strings on every atom, which meant one copy of the enclosing line per
    # number: a paragraph written on a single 80 KB line with 20,000 numbers copied 1.6 GB
    # of substrings before any rule ran. Slices on demand instead.
    source: str = ""

    @property
    def line_text(self) -> str:
        return self.source[self.line_start : self.line_end]

    @property
    def window_start(self) -> int:
        return max(0, self.start - WINDOW)

    @property
    def window(self) -> str:
        """A bounded slice of surrounding text with line breaks flattened to spaces.

        Rules are matched against this rather than against the atom's own line, for two
        reasons, and the first is the one that matters.

        Matching a line meant a rule broke wherever the author's editor happened to wrap:
        "a 95% confidence interval" classified, and the identical phrase split as
        "a 95%\nconfidence interval" did not. Every manuscript here is hard-wrapped, so
        roughly one convention in ten failed for a reason invisible in the error message —
        which makes the gate look random rather than strict, and that is how an author
        learns to stop reading it.

        The second is cost: a rule ran against the entire line once per atom, so a long
        line was quadratic. A paragraph written on one 80 KB line took minutes.
        """
        end = self.end + WINDOW
        return self.source[self.window_start : end].replace("\r", " ").replace("\n", " ")

    @property
    def in_line(self) -> tuple[int, int]:
        """Span of this atom within its own line."""
        return self.start - self.line_start, self.end - self.line_start

    @property
    def in_window(self) -> tuple[int, int]:
        return self.start - self.window_start, self.end - self.window_start


def _pieces(raw: str, start: int) -> list[tuple[str, int]]:
    """A run cut after each `]` that closes a bracket opened before the run began.

    That `]` ends a citation, and what follows it is not part of the locator: `[p. 3]/5 mg`
    is the locator 3 and the value 5. Read as one run, `3]/` matched no locator rule and G2
    failed an honest paragraph, and `3]/5` hid the value inside the locator. A bracket opened
    within the run is the run's own, and keeps it whole: `x[2]y`.
    """
    pieces: list[tuple[str, int]] = []
    depth = cut = 0
    for index, char in enumerate(raw):
        if char == "[":
            depth += 1
        elif char == "]":
            if depth:
                depth -= 1
            else:
                pieces.append((raw[cut : index + 1], start + cut))
                cut = index + 1
    if cut < len(raw):
        pieces.append((raw[cut:], start + cut))
    return pieces


def trim(text: str, start: int) -> tuple[str, int]:
    """`text` without the punctuation around it, and where it now starts."""
    lead = 0
    while lead < len(text) and text[lead] in _LEAD:
        lead += 1
    trail = len(text)
    while trail > lead and text[trail - 1] in _TRAIL:
        trail -= 1
    return text[lead:trail], start + lead


#: The longest run of a text a label is looked for in, on each side of its number.
_LABEL = 80
_RUN_BEFORE, _RUN_AFTER = re.compile(r"[^\s\x00]*\Z"), re.compile(r"[^\s\x00]*")


def written(atom: Atom, masked: str) -> tuple[str, ...]:
    """The number with what is typed against it in Chinese, Japanese or Korean, "2019年": what a
    label or a display is declared or published as, where the number alone is cut from the
    characters beside it. The run of `masked` between two spaces as it stands, trimmed as an atom
    is, and of its full-width marks too: "对照组（n=60）" is declared with its last bracket, and
    "2019年" without the comma after it. `atom.text` where it holds none of these characters."""
    before = _RUN_BEFORE.search(masked, max(0, atom.start - _LABEL), atom.start)
    after = _RUN_AFTER.match(masked, atom.end, atom.end + _LABEL)
    low, high = before.start(), after.end()
    run = masked[low:high]
    if not east_asian.holds(run):
        return (atom.text,)
    for piece, at in _pieces(run, low):
        if at <= atom.start < at + len(piece):
            shown, start = trim(east_asian.folded(piece), at)
            return piece, trim(piece, at)[0], masked[start : start + len(shown)]
    return (atom.text,)


def find_atoms(original: str, masked: str) -> list[Atom]:
    """Atoms present in `masked`, reported with positions and context from `original`.

    Both strings are required and must be the same length: the mask decides *whether* a
    region counts, while the original supplies the readable context for the report.
    """
    if len(original) != len(masked):
        raise ValueError("masked text must be the same length as the original")

    atoms: list[Atom] = []
    # Line numbers counted incrementally. `original.count("\n", 0, start)` per atom is a
    # full scan per number, so a document with many numbers was quadratic in its own length
    # — 20,000 atoms in an 80 KB file meant 1.6 billion character comparisons just to
    # number the lines. Atoms arrive in document order, so only the gap needs counting.
    seen_upto = 0
    seen_lines = 0

    for match in _ATOM.finditer(masked):
        if not DIGIT.search(match.group(0)):
            continue
        for raw, at in _pieces(match.group(0), match.start()):
            if atom := _atom(original, raw, at, seen_upto, seen_lines):
                seen_lines += original.count("\n", seen_upto, atom.start)
                seen_upto = atom.start
                atoms.append(atom)
    return atoms


def _atom(original: str, raw: str, at: int, seen_upto: int, seen_lines: int) -> Atom | None:
    """One piece of a run as an atom, if a digit is left once its punctuation is trimmed.

    `seen_lines` is the number of line breaks before `seen_upto`, so only the gap from there
    is counted.
    """
    text, start = trim(raw, at)
    if not text or not DIGIT.search(_UNIT_EXPONENT.sub(r"\1", text)):
        return None
    line_start = original.rfind("\n", 0, start) + 1
    found_end = original.find("\n", start)
    return Atom(
        text=text,
        start=start,
        end=start + len(text),
        line=seen_lines + original.count("\n", seen_upto, start) + 1,
        col=start - line_start + 1,
        line_start=line_start,
        line_end=len(original) if found_end == -1 else found_end,
        source=original,
    )
