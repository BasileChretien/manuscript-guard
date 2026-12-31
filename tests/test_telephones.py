"""A telephone number in a covering letter is the letter's own, and a result beside the word for one
is not (`text/telephones.py`). Each line that is wrong here was read wrong once, or was named by a
review of #1365."""

from __future__ import annotations

import pytest

from manuscript_guard.classify import Classifier
from manuscript_guard.gates.covering_letter import typed_numbers
from manuscript_guard.text.telephones import telephones

OWN = (
    # From "+", with or without a word for one.
    "Tel. +81 52 744 2111", "Tel.: +81 52 744 2111", "**Telephone:** +33 2 31 06 46 70",
    "Tel. (+33) 2 31 06 46 70", "Ph: +81 52 744 2111", "Mobile +44 (0)20 7946 0958",
    "Tel.: +49 (0) 30 1234567", "Tel. +49 30/1234567", "Phone: +81-(0)52-744-2111",
    "Caen, France, +33231064670", "Please call me on +33 2 31 06 46 70.",
    "Phone: +1 (555) 123-4567", "Phone: +1.555.123.4567", "T +41 44 123 45 67",
    "Tel.: +33 2 31 06 46 70 / +33 2 31 06 46 73", "WhatsApp: +55 11 91234-5678",
    # As one is written in a country.
    "Phone: (02) 31 06 31 06", "Fax 02 31 06 46 73", "Tel. 02.31.06.46.70",
    "Phone number: 052-744-2111", "Tel: 0033 2 31 06 46 70", "Tel: 912 345 678",
    "Tel: 6516 8888", "Tel: 6516-8888", "Tel: 86-21-64041990", "Tel.: 030/1234567",
    "Tel.: 02/123 45 67", "Phone: 5551234567", "Phone: (555)123-4567", "Phone: (555) 123-4567",
    "Phone: 1-800-555-1234", "Phone: 1 (800) 555-1234", "Cell: 555-123-4567", "O: 555.123.4567",
    "T\u00e9l. 02 31 06 46 70", "Tel./Fax: 052 744 2111", "Tel (office): 6516 8888",
    "Phone:\u00a0912\u00a0345\u00a0678", "Department of Pharmacology, tel. 912 345 678, Madrid",
    "| Phone | 912 345 678 |", "- Tel: 555-1234", "TEL: 052-744-2111 FAX: 052-744-2112",
    "Tel: 052 (744) 2111", "Tel +33.(0)2.31.06.46.70", "Tel. No.: 6516 8888", "T: 6516 8888",
    "Tel: 02 31 06 46 70\\\nFax: 02 31 06 46 73", "Nagoya, Japan. Tel: 6516 8888",
    # In a sentence.
    "My telephone number is 912 345 678.", "You can reach me by phone at 5551234567.",
    "You can reach me by telephone on 02 31 06 46 70.", "I am reached by phone (02 31 06 46 70).",
    "My telephone number is\n02 31 06 46 70.", "You can reach me by telephone\nat 555 123 4567.",
    # With what follows one.
    "Phone: +1 555 123 4567 ext. 89", "Phone: 555-123-4567, extension 4521",
    "Phone: 555-123-4567 x89", "Tel. +81 52 744 2111 (ext. 2345)",
    "Tel: 02 31 06 46 70 or 02 31 06 46 71", "Tel: 02 31 06 46 70, fax: 02 31 06 46 73",
)  # fmt: skip

TO_BIND = (
    "They were followed up by telephone. 312 (78.4%) answered.",
    "Answers by telephone: 312 (41.5%).", "By phone: 0.87 (0.51-1.20).",
    "By phone: 312 (0.51-1.20).", "By phone: 41 answers", "By telephone 555 of 1,234 answered",
    "They were asked by telephone (2019-2023).", "They were asked by telephone: 2019-2023.",
    "The score rose most in those followed by telephone: +3.52 (1.21-5.83).",
    "The score rose most in those followed by telephone: +3.52, 1.21 to 5.83.",
    "The score rose in those followed by telephone: +3.52 1.21-5.83.",
    "The interval was, by telephone: 12.51-13.20.", "By telephone: 1200-1500 calls a month.",
    "By telephone: 1 234 567 calls.", "Group P: 1200-1500 calls",
    "They were reached by telephone.\n\n1234567 calls were made.",
    "By mobile phone: 12 345 678 records.",
    "Telephone: 1200 (450)", "Telephone: 1,234,567 calls", "By telephone: 0.5123456",
    "Those with a mobile: 1234567", "By telephone, 01/2019-12/2023", "By phone: 98765432 calls",
    "The change was +12 345 678 cells.", "The effect was +3.5212345.", "p: 0.00012345",
    "Tel: 02 31 06 46 70. 312 patients took part.", "Phone: 555-123-4567, with 312 patients",
    "Tel: 912 345 678.\n\n312 patients took part.", "Of 312-415 calls, 1200 were answered.",
)  # fmt: skip


def _typed(line: str) -> list[str]:
    return [one.text for one in typed_numbers(line, Classifier.load([], []), ())]


@pytest.mark.parametrize("line", OWN)
def test_a_telephone_number_is_the_letters_own(line: str) -> None:
    assert _typed(line) == []


@pytest.mark.parametrize("line", TO_BIND)
def test_a_result_beside_the_word_for_a_telephone_is_a_number_typed(line: str) -> None:
    assert _typed(line)


def test_a_count_with_points_between_its_thousands_is_no_telephone_number() -> None:
    """Asked of the reader itself, since the letter's numbers have "1.234.567" for a version."""
    assert list(telephones("By phone: 1.234.567 calls")) == []


def test_only_the_telephone_number_of_a_line_is_the_letters() -> None:
    assert _typed("Tel: 02 31 06 46 70. 312 patients took part.") == ["312"]
    assert _typed("Phone: 555-123-4567, with 312 patients") == ["312"]


def test_what_the_reader_of_telephone_numbers_does_not_tell() -> None:
    """The limits written in `docs/design/known-gaps.md`."""
    for line in ("I am reached on +33 2 31\n06 46 70.", "Tel: 13 12 13",
                 "I am reached by telephone: 912 345 678."):  # fmt: skip
        assert _typed(line), line
    assert _typed("Telephone: 1 234 567 calls") == []
