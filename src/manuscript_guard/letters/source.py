"""A journal's letter as text: from a Word document, a PDF or a text file, or as it was pasted.

The letter was written by others. It is screened first, as `screen` reads any file that came
from someone else, for what it hides and for words to a model. It is confidential too: nothing
of it is kept, printed in an error, or sent anywhere.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from manuscript_guard.audit import UnreadableText, read_text
from manuscript_guard.hidden.screen import MARKDOWN, MAX_TEXT_BYTES, PDF, WORD, pdf_text, screen
from manuscript_guard.hidden.word import Reading
from manuscript_guard.letters.division import Division, Doubt, divide
from manuscript_guard.safexml import UnsafeDocument

PLAIN = frozenset({"", ".txt", ".text", ".log"})
#: Past this many lines it is no letter, and dividing one would take a minute.
MAX_LINES = 50_000
#: What ends a line, in a file of any system, and a page.
_ENDS = re.compile("\r\n|[\r\x0b\x0c\x85\N{LINE SEPARATOR}\N{PARAGRAPH SEPARATOR}]")


class LetterUnreadable(Exception):
    """The letter cannot be read, or not for sure; the message says what to do."""


@dataclass(frozen=True)
class Letter:
    """A letter divided, what form it came in, and what its screening found, where it is a
    file."""

    form: str
    division: Division
    screened: Reading


def of_file(path: Path) -> Letter:
    suffix = path.suffix.casefold()
    if suffix not in WORD | PDF | MARKDOWN | PLAIN:
        raise LetterUnreadable(
            f"{path.name}: a letter is read from a Word document, a PDF or a text file. Save it "
            "as one of these, or paste its text into a .txt file"
        )
    try:
        screened = screen(path)
        if suffix in WORD:
            from manuscript_guard.letters import word

            read = word.read(path)
            return _divided("word", read.text, read.doubts, screened, by_line=True)
        if suffix in PDF:
            # As its page is laid out: Xpdf's pdftotext gives a paragraph in reading order as one
            # line, and the numbers that begin a line are then inside one.
            text, cut = pdf_text(path, layout=True)
            return _divided("pdf", text, ("cut",) if cut else (), screened)
        text = read_text(path)
    except (UnsafeDocument, UnreadableText) as exc:
        raise LetterUnreadable(str(exc)) from exc
    except OSError as exc:
        raise LetterUnreadable(f"{path.name}: cannot be read ({exc.strerror or exc})") from exc
    if "\N{REPLACEMENT CHARACTER}" in text:
        # In another encoding, its accents would be lost from the reviewers' own words.
        raise LetterUnreadable(f"{path.name} is not UTF-8 text; save it as UTF-8 and try again")
    return _divided("text", text, (), screened)


def of_text(text: str) -> Letter:
    """The letter a person pasted."""
    from manuscript_guard.hidden.screen import text_items

    if len(text.encode("utf-8", "surrogatepass")) > MAX_TEXT_BYTES:
        raise LetterUnreadable("the text is longer than any letter, past 4 MB, so it was not read")
    text = _lines(text)
    screened = Reading(Path("pasted"), tuple(text_items(text, "pasted", "the text")))
    return _divided("pasted", text, (), screened)


def _lines(text: str) -> str:
    return _ENDS.sub("\n", text)


def _divided(form: str, text: str, doubts: tuple[str, ...], screened: Reading, *,
             by_line: bool = False) -> Letter:  # fmt: skip
    text = _lines(text)
    if text.count("\n") > MAX_LINES:
        raise LetterUnreadable(f"the letter has more than {MAX_LINES:,} lines, which is no letter, "
                               "so it was not divided")  # fmt: skip
    return Letter(form, divide(text, by_line=by_line, doubts=[*map(Doubt.of, doubts)]), screened)
