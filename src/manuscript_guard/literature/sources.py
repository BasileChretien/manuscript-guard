"""Reading the text of a stored source, whatever format it arrived in.

The ledger records a verbatim quote for every value taken from the literature. That field
is not decoration: it is the one part of a literature claim a machine can check. If the
quote is really in the source, and the value is really in the quote, then the chain from
manuscript to published sentence is verified end to end without anyone re-reading the
paper.

So this module exists to turn whatever the author saved — a PDF, a saved page, a pasted
abstract — into text that check can run against.
"""

from __future__ import annotations

import itertools
import re
import subprocess
import unicodedata
from pathlib import Path

from manuscript_guard import pdf_program
from manuscript_guard.character_references import shortened, unescaped
from manuscript_guard.literature.jats import is_jats, jats_text
from manuscript_guard.safexml import UnsafeDocument

TEXT_SUFFIXES = {".txt", ".md", ".rst", ".csv", ".json", ".xml", ".bib", ".nbib", ".ris"}
HTML_SUFFIXES = {".html", ".htm", ".xhtml"}
PDF_SUFFIXES = {".pdf"}

_TAG = re.compile(r"<[^>]+>")
_SCRIPT = re.compile(r"<(script|style)\b.*?</\1>", re.DOTALL | re.IGNORECASE)
_WHITESPACE = re.compile(r"\s+")
#: A hyphen between two letters, or one that ends a line before the next line's letters,
#: with the spaces either side of that line's end: dropped, from the quote and from the
#: source alike, where a quote is looked for a last time (Drug_Japan D7). A typesetter breaks
#: "cannabis-related" as "cannabis-" and "related" on the next line, and a word it breaks
#: that has no hyphen of its own as "canna-" and "bis"; read so, either is one word.
_JOINED = re.compile(
    r"(?<=[^\W\d_])[-\N{HYPHEN}\N{NON-BREAKING HYPHEN}\N{SOFT HYPHEN}]"
    r"(?:[ \t]*\r?\n[ \t]*)?(?=[^\W\d_])"
)

# Typographic substitutions a publisher's HTML makes and a person copying a quote does not.
_EQUIVALENT = {
    "‘": "'",
    "’": "'",
    "“": '"',
    "”": '"',
    "–": "-",
    "—": "-",
    "−": "-",
    " ": " ",
    " ": " ",
    " ": " ",
    "ﬁ": "fi",
    "ﬂ": "fl",
    # What the pdftotext of Xpdf spelt out itself while it wrote Latin-1. Asked for UTF-8 it
    # hands them over as they are, and so does poppler for a ligature a font names through
    # its ToUnicode map. Without these a typed "effect" is not found in a source that says it.
    "\N{LATIN SMALL LIGATURE FF}": "ff",
    "\N{LATIN SMALL LIGATURE FFI}": "ffi",
    "\N{LATIN SMALL LIGATURE FFL}": "ffl",
    "\N{HYPHEN}": "-",
    "\N{NON-BREAKING HYPHEN}": "-",
    "\N{HORIZONTAL ELLIPSIS}": "...",
}

#: The full-width forms of ASCII's printable characters (U+FF01 to U+FF5E), each as the one
#: it is the width of: a Japanese, Chinese or Korean text sets "５年" and "（９５％" in them,
#: and a person types 5 and (95%. One for one, so that nothing else of the text moves; only
#: these, not NFKC, which also reads "10²" as 102 and "①" as 1.
_WIDE = {code: code - 0xFEE0 for code in range(0xFF01, 0xFF5F)}


class UnreadableSource(Exception):
    """The source exists but its text could not be extracted."""


def normalise(text: str) -> str:
    """Fold the differences that make a true quote look false.

    A quote copied from a rendered page and the same sentence extracted from a PDF differ
    in curly quotes, dash width, ligatures and line wrapping, none of which change what was
    written; a source set in East Asian type differs from what is typed in the width of its
    digits, letters and stops as well (`_WIDE`). Comparing without folding them produces
    failures that are all noise, and a check whose failures are noise gets switched off.
    """
    text = text.translate(_WIDE)
    for source, target in _EQUIVALENT.items():
        text = text.replace(source, target)
    return _WHITESPACE.sub(" ", text).strip()


def read_source(path: Path) -> str:
    """Text of a stored source, normalised. Raises UnreadableSource when it cannot."""
    return normalise(read_unfolded(path))


def read_unfolded(path: Path) -> str:
    """The text `read_source` normalises: its lines as the source has them, a PDF's as
    `pdftotext -layout` sets them. Raises UnreadableSource when it cannot."""
    suffix = path.suffix.lower()

    if suffix == ".xml" and is_jats(path):
        return normalise(read_jats(path))

    if suffix in TEXT_SUFFIXES or suffix == "":
        return path.read_text(encoding="utf-8", errors="replace")

    if suffix in HTML_SUFFIXES:
        return _page_shown(path)

    if suffix in PDF_SUFFIXES:
        return _read_pdf(path)

    raise UnreadableSource(
        f"{path.name}: no reader for {suffix or 'a file with no extension'}; "
        f"save the passage as .txt alongside it"
    )


def read_in_reading_order(path: Path) -> str:
    """The text of a stored source as a reader reads it, a PDF's pages parted by a form feed,
    nothing folded: for comparing runs of words with a manuscript, not for finding a quote.

    `pdftotext` is asked for the reading order, without `-layout`. Laid out, each line of a
    page of two columns holds a line of each, and a sentence of the left column is cut by
    every line of the right; in reading order one column is read after the other. An HTML
    page loses its tags and keeps its lines, so that a line it gives is the page's; a JATS
    full text is read as `read_jats` reads it, a line to each of its blocks."""
    suffix = path.suffix.lower()
    if suffix == ".xml" and is_jats(path):
        return read_jats(path)
    if suffix in TEXT_SUFFIXES or suffix == "":
        return path.read_text(encoding="utf-8", errors="replace")
    if suffix in HTML_SUFFIXES:
        from manuscript_guard.gates.journal_quotes import _decoded

        raw = _decoded(path.read_bytes())

        def kept(found: re.Match[str]) -> str:
            return " " + "\n" * found.group().count("\n")

        return unescaped(_TAG.sub(kept, _SCRIPT.sub(kept, raw)))
    if suffix in PDF_SUFFIXES:
        return _read_pdf(path, layout=False)
    raise UnreadableSource(
        f"{path.name}: no reader for {suffix or 'a file with no extension'}; "
        f"save its text as .txt alongside it"
    )


def read_jats(path: Path) -> str:
    """The text of a JATS full text, a line to each of its blocks (`literature.jats`); read as
    text, its markup was searched for the quote (HTA B4). Raises UnreadableSource where the
    document is not one that is parsed safely."""
    try:
        return jats_text(path)
    except UnsafeDocument as exc:
        raise UnreadableSource(f"{exc}; save the passage as .txt alongside it") from exc


#: What a stored page holds that is not its text: what it runs and styles with. The rest is
#: read, a `<title>`, a `<template>` and a `<noscript>` among it, as it always was: a quote
#: found in a page stays found in it.
_UNREAD = frozenset({"script", "style"})
#: The inline elements that stay apart from a digit beside them: `13.4<sup>2</sup>` is 13.4
#: and an exponent, never 13.42, and `10<sup>5</sup>` never 105 (round 1 of #1019); so is a
#: subscript's digit from the letters beside it, `H<sub>2</sub>O` read as "H 2 O", as the base
#: read every tag. Between letters they join, as any inline element does: `E<sub>max</sub>`.
_APART = frozenset({"sup", "sub"})
#: Where an element of `_APART` opens or closes, in the page's text until it is read: a NUL,
#: which no page's text keeps.
_EDGE = "\x00"
#: Where any other element opens or closes, or a comment stands: a digit on each side of it
#: stays apart from the other, `13.4<span>2</span>` read as "13.4 2" as it was before the
#: reading joined inline elements, since a raised `<span>`, a link or `<i>` sets a reference
#: mark or an exponent as `<sup>` does (round 2 of #1019). Letters and a digit join across it.
_SEAM = "\x01"
#: A run of the marks where elements open or close.
_MARKS = re.compile(r"[\x00\x01]+")


def _parted(text: str) -> str:
    """`text` with each run of `_MARKS` read: a space between two digits, or beside a digit
    where an element of `_APART` opens or closes in it, and nothing otherwise."""

    def read(run: re.Match[str]) -> str:
        digits = (text[run.start() - 1 : run.start()].isdecimal(),
                  text[run.end() : run.end() + 1].isdecimal())  # fmt: skip
        return " " if all(digits) or (_EDGE in run.group() and any(digits)) else ""

    return _MARKS.sub(read, text)


def _page_shown(path: Path) -> str:
    """The text of a stored web page as a browser shows it: in the character set it is written
    in (a byte-order mark, then UTF-8, then what it declares in a `<meta>` or an XML
    declaration, `journal_quotes._decoded`), an entity read as the character it names
    (`&Delta;` as Δ, `&nbsp;` as a space), and an element inline in a sentence joining its
    words, `<strong>` and `<a>` among them, where a block starts a line (`journal_quotes._Shown`).
    A government's page in Shift_JIS read as UTF-8 held no Japanese sentence, an entity was
    left as typed, and a tag set a space inside a Japanese sentence, so a true quote was refused
    (Drug_Japan D24 and D27). A superscript or a subscript beside a digit is set apart from
    it by a space (`_APART`), and so is a digit from a digit on the other side of any
    element's start or end (`_SEAM`)."""
    from manuscript_guard.gates.journal_quotes import _decoded, _Shown

    shown = _Shown(_UNREAD, edged=_APART, edge=_EDGE, seam=_SEAM)
    shown.feed(shortened(_MARKS.sub("", _decoded(path.read_bytes()))))
    shown.close()
    return _parted("".join(shown.parts))


def _read_pdf(path: Path, *, layout: bool = True) -> str:
    """Poppler first, pypdf second, an honest failure third.

    Neither is a hard dependency. A toolkit that refuses to install without a PDF stack is
    a toolkit people do not install. Out of layout, pypdf's pages are parted by a form feed,
    as pdftotext parts them. A run that may answer from the texts kept between runs reads a
    PDF it read before from there (`text_cache`).
    """
    from manuscript_guard import text_cache

    return text_cache.read(path, layout, _extracted)


def _extracted(path: Path, layout: bool) -> tuple[str, bool]:
    """The text of the PDF as `_read_pdf` gives it, and whether the first reader there is gave
    it: the `pdftotext` every reading of a PDF uses (`pdf_program`), else pypdf."""
    text = _pdftotext(path, layout=layout)
    if text is not None:
        return text, True

    try:
        import pypdf
    except ImportError as exc:
        raise UnreadableSource(
            f"{path.name}: cannot read PDFs. Install poppler's pdftotext, or "
            f"`pip install pypdf`, or save the passage as .txt alongside the PDF"
        ) from exc

    try:
        reader = pypdf.PdfReader(str(path))
        between = "\n" if layout else "\f"
        text = between.join(page.extract_text() or "" for page in reader.pages)
    except Exception as exc:  # noqa: BLE001 - pypdf raises a wide variety
        raise UnreadableSource(f"{path.name}: pypdf could not read it: {exc}") from exc
    # Where pdftotext is there and gave nothing to use, the next run asks it again.
    return text, pdf_program.program() is None


def _pdftotext(path: Path, *, layout: bool = True) -> str | None:
    """What `pdftotext` reads from the PDF, or None when it gave nothing to use: laid out as
    the page is, or in reading order where `layout` is false.

    The encoding is stated at both ends. Left unstated, poppler writes UTF-8, the pdftotext
    of Xpdf writes Latin-1, and Python decodes with the locale, which on Windows is cp1252.
    A closing curly quote is E2 80 9D in UTF-8 and 9D is unassigned in cp1252, so the
    decode failed in the thread `subprocess` reads with, `stdout` came back as None, and
    `.strip()` on it raised AttributeError past the `except` here. The literature chain
    was reported as `gate-errored` and pypdf was never asked.

    None when pdftotext is absent, fails, times out or gives nothing, so that the caller
    goes on to pypdf. Output that is not UTF-8 although it was asked for is kept, with each
    byte that cannot be read replaced: a quote the damage does not touch still verifies.
    """
    program = pdf_program.program()
    if not program:
        return None
    try:
        finished = subprocess.run(
            [program, *(["-layout"] if layout else []), "-enc", "UTF-8", str(path), "-"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if finished.returncode != 0 or not (finished.stdout or "").strip():
        return None
    return finished.stdout


def contains(haystack: str, needle: str) -> bool:
    """Whether a quote appears in a source, ignoring differences that are not differences."""
    return normalise(needle).lower() in normalise(haystack).lower()


def unhyphenated(text: str) -> str:
    """`text` with each hyphen between two letters dropped, and each that ends a line before
    a letter dropped with that line's end (`_JOINED`)."""
    return _JOINED.sub("", text)


def quote_found(path: Path, quote: str, laid_out: str) -> bool:
    """Whether `quote` is in the stored source at `path`, whose text `read_unfolded` gave as
    `laid_out` (Drug_Japan D7).

    Looked for in that text first, then, for a PDF, in the order a reader reads its pages,
    and then in each of these with its hyphens dropped from the quote and from the source
    alike (`unhyphenated`). Laid out, a page of two columns gives a line of each side by
    side, and a sentence of the left column longer than a line is cut by every line of the
    right; in reading order one column is read after the other. A word a typesetter broke at
    a line's end is one word again once its hyphen goes, and so is the same word in a quote
    copied from the web page that never broke it. What this costs: a quote that writes
    "cooperation" is found in a source that writes "co-operation", and the other way about.
    """
    if contains(laid_out, quote):
        return True
    texts = [laid_out]
    if path.suffix.lower() in PDF_SUFFIXES:
        try:
            in_order = _read_pdf(path, layout=False)
        except UnreadableSource:
            in_order = ""
        if contains(in_order, quote):
            return True
        texts.append(in_order)
    joined = unhyphenated(quote)
    return any(contains(unhyphenated(text), joined) for text in texts)


#: A number as a display prints it, grouped in threes by commas or by spaces ("1,041",
#: "41 200") or not grouped at all ("1041"), with its sign and its decimals.
_PLAIN_NUMBER = re.compile(
    r"(?P<sign>[-+]?)(?P<whole>\d{1,3}(?:(?P<mark>[, ])\d{3})+|\d+)(?P<decimals>\.\d+)?"
)

#: The calendars a ledger entry may name (`calendar:`), each as its eras: the name of an era,
#: and the Western year before its first. An era's year N is the Western year of the era's
#: start plus N less one, its first year written 元年 as well as 1年. Read only for an entry
#: that names its calendar: "令和８年" then states 2026 (Drug_Japan D28).
CALENDARS: dict[str, dict[str, int]] = {
    "japanese": {"明治": 1867, "大正": 1911, "昭和": 1925, "平成": 1988, "令和": 2018},
}
#: How an era's first year is written in words: 元年.
_FIRST_YEAR = "元"
#: A further group of three after a number grouped in threes by `{mark}`, the same mark:
#: "1,041" does not end in "1,041,500", and does in "1,041 500", which is no one number.
_FURTHER_GROUP = r"{mark}[0-9]{{3}}(?![0-9])"
#: An earlier group before a number grouped by `{mark}`: "999 999" does not start in
#: "999 999 999", whose last two groups it is.
_EARLIER_GROUP = r"(?<![0-9]{mark})"
#: What may not come before a number for the quote to state it whole: a digit; a point or a
#: comma after a digit, "13.42" and "1,012"; and a point after anything but a letter, the
#: ".12" of "P = .12". A comma or a stop after a word is punctuation, the "，" of "男性，12名"
#: and the "．" of "であった．65歳" once folded (round 1 of #1019): the base's edge, any point
#: or comma, refused the quotes of the very sources full-width forms are folded for.
_NOT_BEFORE = r"(?<![0-9])(?<![0-9][.,])(?<!(?<![^\W\d_])\.)"


def _western_years(text: str, calendar: str | None) -> str:
    """`text` (normalised) with each year of an era of `calendar` written as its Western year,
    "令和8年" as "2026年" and "平成元年" as "1989年": the era's name, its year in digits or as
    元, then 年 (which "年度", a fiscal year, opens too). Unchanged where no calendar is named."""
    eras = CALENDARS.get(calendar or "")
    if not eras:
        return text
    era = re.compile("(" + "|".join(eras) + rf") ?({_FIRST_YEAR}|\d+) ?年")
    return era.sub(lambda found: str(eras[found.group(1)] + (
        1 if found.group(2) == _FIRST_YEAR else int(found.group(2)))) + "年", text)  # fmt: skip


def _printed_forms(value: str) -> list[str]:
    """The ways a source may print the number `value` prints: as it is, and, where it is a plain
    number of four digits or more before its point, grouped in threes by a comma, by a space,
    or not grouped. "1,041" is also 1041 and "1 041"; never "1.041", which is another number in
    English. A value that is not a plain number is printed one way, its own."""
    found = _PLAIN_NUMBER.fullmatch(value)
    if not found:
        return [value]
    digits = found.group("whole").replace(",", "").replace(" ", "")
    if len(digits) < 4:
        return [value]
    groups = [digits[max(0, end - 3) : end] for end in range(len(digits), 0, -3)][::-1]
    sign, decimals = found.group("sign"), found.group("decimals") or ""
    forms = [value] + [sign + mark.join(groups) + decimals for mark in ("", ",", " ")]
    return list(dict.fromkeys(forms))


def _value_in(text: str, value: str) -> re.Match[str] | None:
    """Where `text` (normalised) states `value` (normalised) as a whole, in any case, as
    `states_value` says: the first of its printed forms (`_printed_forms`) with no digit before
    it, nor a point or a comma after a digit, nor a point after anything but a letter
    (`_NOT_BEFORE`), and no digit after it; nor, around a form grouped in threes, a
    further group or an earlier one by the same mark, so that "1,041" is not stated by
    "1,041,500" nor "999 999" by "999 999 999". A value with no digit is found as its
    characters."""
    if not any(ch.isdigit() for ch in value):
        return re.search(re.escape(value), text, re.IGNORECASE)
    for form in _printed_forms(value):
        plain = _PLAIN_NUMBER.fullmatch(form)
        mark = plain.group("mark") if plain else None
        # An ellipsis before a value hides none of it: "...14 per 100 000", as an elided
        # quote is typed, states 14 (F02 of the Known-gaps triage).
        before, after = "(?:" + _NOT_BEFORE + r"|(?<=\.\.))", r"(?![0-9])"
        if mark:
            before += _EARLIER_GROUP.format(mark=re.escape(mark))
            after = r"(?![0-9]|" + _FURTHER_GROUP.format(mark=re.escape(mark)) + ")"
        found = re.search(before + re.escape(form) + after, text, re.IGNORECASE)
        if found:
            return found
    return None


def states_value(quote: str, display: str, calendar: str | None = None) -> bool:
    """Whether the quote states this value, as a whole number rather than as characters.

    `contains` is the right test for prose — a sentence either appears in the source or it
    does not. It is the wrong test for a value, because a short number is a substring of a
    longer one. A ledger entry of `3.4` was accepted against the verbatim quote

        "the reporting odds ratio for hepatic events was 13.42 (95% CI 9.10 to 19.80)"

    since "3.4" sits inside "13.42". Both checks passed and the manuscript went on to
    attribute an ROR of 3.4 to a paper reporting 13.42 — a misquotation of a real source,
    which is worse than an unsourced number because it looks checked. Digits adjacent to
    the match on either side, and a decimal separator or comma before it, now disqualify it.

    An ellipsis before it does not: "…14 per 100 000", as an elided quote is typed, states
    14. The ellipsis is three full stops once folded, and the stop before the value read as
    a decimal's.

    A number is stated however the source groups its thousands: a display "1,041" by a
    source's "1041", and "1041" by "1 041" (`_printed_forms`), so that the manuscript prints
    the journal's style beside a source that prints none (Drug_Japan D25). And where the
    entry names its `calendar`, an era's year in the quote states its Western year
    (`_western_years`, D28).
    """
    value = normalise(display)
    if not value:
        return False
    return _value_in(_western_years(normalise(quote), calendar), value) is not None


#: The fewest words a quote holds beside its value for it to show what the value is of.
WORDS_BESIDE = 4

#: The scripts written without spaces between words, each as the letters in a row that count
#: as one word and the blocks of code points that hold it. Han, Hiragana and Katakana, two:
#: the segmented corpora of Chinese average 1.6 to 1.7 characters a word (SIGHAN 2005: PKU
#: 1.83 million characters in 1.11 million words, MSR 4.05 million in 2.37 million), and
#: Japanese, whose particles (の, は, が) are words of one letter, has words as short. Thai,
#: four: the BEST 2009 corpus holds 20.9 million characters in 5.8 million words, 3.6 a
#: word, its vowel and tone marks being characters of their own. Lao, Khmer and Myanmar are
#: written as Thai is and counted as it is; no corpus of them was measured. Each size is
#: rounded up and each count down, so that a quote of average words is counted no longer
#: than a person would count it and a short one is still warned of; one of long words, a
#: long Katakana loanword or a Thai compound, counts longer (DESIGN.md, Known gaps). A run
#: between spaces that holds a letter is one word at the least, rounded down or not, as
#: every such run was before these scripts were counted by their letters.
UNSPACED: tuple[tuple[int, tuple[tuple[int, int], ...]], ...] = (
    (
        2,
        (
            (0x3005, 0x3007),  # 々, 〆, 〇
            (0x3040, 0x30FF),  # Hiragana, Katakana
            (0x31F0, 0x31FF),  # small Katakana for Ainu
            (0x3400, 0x4DBF),  # CJK Unified Ideographs Extension A
            (0x4E00, 0x9FFF),  # CJK Unified Ideographs
            (0xF900, 0xFAFF),  # CJK Compatibility Ideographs
            (0xFF66, 0xFF9F),  # half-width Katakana
            (0x20000, 0x323AF),  # CJK Unified Ideographs Extensions B to H
        ),
    ),
    (4, ((0x0E00, 0x0EFF), (0x1000, 0x109F), (0x1780, 0x17FF))),  # Thai, Lao; Myanmar; Khmer
)


def _letters_to_a_word(ch: str) -> int:
    """How many letters of `ch`'s script in a row count as a word, 0 where words are spaced.
    Only a letter or a mark counts: a stop, a bracket or a digit of these scripts does not."""
    if unicodedata.category(ch)[0] not in "LM":
        return 0
    code = ord(ch)
    for size, blocks in UNSPACED:
        if any(low <= code <= high for low, high in blocks):
            return size
    return 0


def _words_of(piece: str) -> list[str]:
    """The words of a run between spaces. A run in it of a script written without spaces is
    cut into words of its size, a shorter piece left at its end counting for none; what
    stands between such runs is a word if it holds a letter, as a run between spaces is.
    A run between spaces that holds a letter is a word at the least, as it always was, so
    that Chinese set with spaces around its numbers ("纳入 120 例") counts no fewer words
    than before (round 1 of #505)."""
    words = []
    for size, letters in itertools.groupby(piece, _letters_to_a_word):
        run = "".join(letters)
        if size:
            words.extend(run[at : at + size] for at in range(0, len(run) - size + 1, size))
        elif any(ch.isalpha() for ch in run):
            words.append(run)
    if not words and any(ch.isalpha() for ch in piece):
        return [piece]
    return words


def times_stated(quote: str, display: str, calendar: str | None = None) -> int:
    """How many times a quote states a value, each as `states_value` finds it: a table's row
    that prints the value in two of its columns states it twice, and the row alone does not
    say which column it is from (HTA B3)."""
    text = _western_years(normalise(quote), calendar)
    value = normalise(display)
    count = 0
    while value:
        found = _value_in(text, value)
        if found is None:
            break
        count += 1
        text = text[: found.start()] + " " + text[found.end() :]
    return count


def words_beside(quote: str, display: str, calendar: str | None = None) -> list[str]:
    """The words of a quote once the value is taken out of it, as `states_value` finds it: a
    word is a run between spaces that holds a letter. "2.6" quoted alone proves only that
    those digits are somewhere in the source; "ROR 2.6" says little more.

    Chinese, Japanese and Thai put no space between words, and a whole sentence of them was
    a word or two. In those scripts a word is counted for every two letters in a row of Han,
    Hiragana or Katakana and every four of Thai, Lao, Khmer or Myanmar, rounded down (see
    `UNSPACED` for why), and Latin words and digits among them are counted as before:
    "薬剤群全体のROR 2.6" holds four words beside 2.6, "報告オッズ比2.6" three."""
    text = _western_years(normalise(quote), calendar)
    value = normalise(display)
    if value:
        found = _value_in(text, value)
        if found:
            text = text[: found.start()] + " " + text[found.end() :]
    return [word for piece in text.split() for word in _words_of(piece)]


def filed_name(citekey: str, suffix: str) -> str:
    """The name a stored source should have: keyed to the citation, not to the download."""
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", citekey)
    return f"{safe}{suffix if suffix.startswith('.') else '.' + suffix}"


def is_abstract(path: Path) -> bool:
    """Whether a stored file is a work's abstract, `<key>.abstract.<suffix>`: a part of the
    work, which verifies what it holds and cannot show that the rest is not in the work."""
    return ".abstract." in path.name


def stored_files(sources: Path, citekey: str) -> list[Path]:
    """Every stored file of a work: its full text in each form kept, and its abstract,
    `<key>.abstract.txt` as the literature skill names it (round 1 of #282: the first file
    alone was read, so a quotation of a PDF beside an HTML abstract was said to be absent,
    and an abstract so named was never found)."""
    suffixes = sorted(TEXT_SUFFIXES | HTML_SUFFIXES | PDF_SUFFIXES)
    names = [filed_name(citekey, s) for s in suffixes] + [filed_name(citekey, ".abstract" + s)
                                                           for s in suffixes]  # fmt: skip
    return [sources / name for name in names if (sources / name).is_file()]
