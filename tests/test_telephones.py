"""A telephone number in a covering letter is the letter's own, and a result beside the word for one
is not (`text/telephones.py`). Each line that is wrong here was read wrong once, or was named by a
review of #1365."""

from __future__ import annotations

import re

import pytest

from manuscript_guard.classify import Classifier
from manuscript_guard.gates.covering_letter import typed_numbers
from manuscript_guard.text.telephones import follows_a_word, telephones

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
    # Named by round 4.
    "Tel. 06.12345678", "Tel. +39 06.12345678", "Tel. +33.2 31 06 46 70", "Tel.: 030 / 1234567",
    "Tel.: +49 551 / 391234", "Tel: + 33 2 31 06 46 70", "Tel: (+33) (0)2 31 06 46 70",
    "Tel: 00 33 (0)2 31 06 46 70", "Phone: 555-123-4567x89", "Phone: (555) 123-4567x89",
    "__Telephone:__ 02 31 06 46 70", "_Tel: +33 2 31 06 46 70_", "Cell: 082 123 4567",
    "Direct line: 020 7946 0958", "Contact number: 080-1234-5678", "Office: 02 31 06 46 70",
    "Tél. portable : 06 12 34 56 78", "Office phone: 912 345 678", "Telephone and fax: 6516 8888",
    "Mobile No.- 9876543210", "Phone - 912 345 678", "Tel: 02 31 06 46 70/02 31 06 46 71",
    "Tel: 02 31 06 46 70 / 71", "Tel: 912 345 678 (office), 912 345 679 (home)",
    "Tel. +43/1/40400-1234", "T 020 7946 0958", "Tel. +39 06.49911234", "Tel. 06.49911234",
    "Tel.: +49 (0)30 / 1234567", "Tel. +49 (0)30 / 123 45 67", "Tel: +39 02.12345678",
    "Tel: [02 31 06 46 70](tel:+33231064670)",
    # And others of the same kinds.
    "Tel. 912 345 678 fax 912 345 679", "Tel. 912 345 678 e-mail: a.b@example.org",
    "Tel. 02 31 06 46 70 - 14000 Caen", "Tel: 6516 8888x12", "Tel: 912 345 678x12",
    "Phone: 514-934-1934 #34567", "Tel: +82-2-2072-2114",
    "You can reach me by telephone at 912 345 678 if you need more.", "My mobile is 912 345 678.",
    "You can reach me at 02 31 06 46 70.", "T: 912 345 678 | M: 912 345 679",
    "Tel: [912 345 678](tel:+34912345678)", "Ada Lovelace (telephone: 912 345 678)",
    "Nagoya, Japan, fax 6516-8888", "phone: 555-1234", "Phone: 617/726-2000",
    # Named by round 5, and others of the same kinds.
    "My mobile is 912 345 678.", "In the day my direct line is 912 345 678.",
    "Please call my mobile on 912 345 678.",
    "I am reached by telephone at 912 345 678\nbefore noon.",
    "Tel: 912 345 678\norcid.org", "Tel: 912 345 678\nrue des Lilas", "Call me on 212-555-1234.",
    "Call me on 02 31 06 46 70 mornings only.",
    # Recorded by rounds 5 and 6 of #1365, and others of the same kinds.
    "Tel: +44 1865 270000 / 270001", "Tel. +33 2 31 06 46 70 - 14000 Caen",
    "My secretary's telephone is 912 345 678.", "Dr Smith\u2019s direct line is 912 345 678.",
    "The corresponding author's mobile is 912 345 678.", "The telephone number is 912 345 678.",
    "WhatsApp is 912 345 678.",
    "My telephone number is 912 345 678\norcid.org/x", "Tel: +1.6177262000",
    "You can reach me by telephone at 912 345 678\norcid.org/x",
    "My telephone number is 912 345 678\nmy address is new.", "by telephone: 0-212-605-3344",
    "Call +49 221 / 654321 mornings only.",
    "Call +46 123-456 789 mornings only.",
    # Lost by the first version of what answers those rounds, as its review said.
    "My office is closed on Mondays. WhatsApp is 912 345 678.",
    "My e-mail is above and WhatsApp is 912 345 678.", "One telephone number is 912 345 678.",
    "This telephone number is 912 345 678.", "Tel: +972-3.6407000", "Tel: 2.31064670",
    "Tel: +32-2.6290211", "Please note that Dr. Smith's mobile is 912 345 678.",
    "Call +420 602-712 345 mornings only.",
    # And by the second.
    "My number on WhatsApp is 912 345 678.", "The number for WhatsApp is 912 345 678.",
    "The number of the secretary's WhatsApp is 912 345 678.",
    "The number of tables is small, and my mobile is 912 345 678.",
    "We have reduced the number of figures and my mobile is 912 345 678.",
    "For urgent matters a mobile number is 912 345 678.", "by telephone: 0-44-234-1344",
    "You can reach me on +49 (0)6221 / 123 456 in the morning.",
    "You can reach me on +49 (0)6221 / 123 456 mornings only.",
    # And by the third.
    "There are a number of ways to reach me \u2013 my mobile is 912 345 678.",
    "I can reduce the number of tables if you prefer \u2013 my mobile is 912 345 678.",
    "I can reduce the number of tables if you prefer (my mobile is 91234567).",
    "Please ask about the number of patients Dr Smith whose telephone number is 912 345 678.",
    "The number of tables fits your limits\n\nMy mobile is 912 345 678.",
    "You can reach me on +43 512-50400 most mornings.", "Call +49 221-65432 mornings only.",
    "I am reached by telephone: 0/221 654 321.",
    # And by the fourth: a dash as Markdown has it.
    "The number of tables fits your limits -- my mobile is 912 345 678.",
    "The number of tables fits your limits---my mobile is 912 345 678.",
    "The number of tables fits your limits\nWhatsApp is 912 345 678.",
)  # fmt: skip

#: Numbers as they are printed where the generator (`tests/generated.py`) has no shape for them.
ELSEWHERE = """
011 4959-0200, (011) 4959-0200, +54 9 11 2345-6789, 0261 15-444-5678, +56 2 2354 3000, 9 6123 4567
+57 601 316 5000, (601) 316 5000, 55 5622 1234, +52 (55) 5622-1234, (01) 619-7000, 2487 1515
0212-605 3344, 7 878 1234, 02 297 6300, 2 244 1234, 02 2368 9711, 05 37 77 27 45, 71 578 000
33 824 69 81, 27 22 48 10 00, 2 22 23 45 67, 0803 123 4567, 01-545 4400, 030 266 5401, 0722 123456
0211 252641, (021) 406-6911, 02-6777111, 050-123-4567, 01 350 000, 021 6649 1070, (0212) 414 20 00
2498 5000, 011-2658 8500, 098765 43210, +91-9876543210, 0300-1234567, 01711-123456, 02 419 7000
024 3852 3798, 03-7949 4422, 021-31930373, 0812-3456-7890, (02) 8554 8400, 0571-87236114
138 0013 8000, 13800138000, 400-810-8888, (02) 2312-3456, 0912-345-678, 0422-33-1234, 0120-123-456
031-787-7114, 1588-5700, 1800 123 456, 331 1700, 01 40400-12345, 0664 1234567, 0475 12 34 56
01 2388 888, 22 892 000, 224 961 111, 737 5111, 0761 270-0, (0761) 270 12345, 030-450-500000
+49 (0)6221 56-8611, 210 746 2000, (06-1) 459-1500, 06-20-123-4567, 525 4000, 01 896 1000
02 5503 1234, 02-23901, 06.30151, 347 123 4567, 347.1234567, 67 061 000, (8 5) 236 5000, 2545 0000
06-12345678, 911 23 456, (22) 572-03-02, 501 234 567, 21 780 50 00, 8-495-622-61-28, (044) 234-13-44
93.227.54.00, 08-517 700 00, 0920-43 80 00, 031/632 21 11, 01865 270000, 0161-306-6000
617.726.2000, 617 726 2000, 1 617 726 2000, 617/726-2000, 1 (617) 726.2000, 1(617)726-2000
""".replace("\n", ", ").strip(", ").split(", ")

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
    # Named by round 4.
    "Energy intake differed by sex (M: 2200-2500 kcal, F: 1800-2000 kcal).",
    "The records were M: 1 234 567, F: 1 345 678.", "By post, telephone: 1200-1500 calls.",
    "They were reached by\ntelephone: 1 234 567 calls.",
    "More of them answered (telephone: 312/1204; post: 298/1198).", "(M: 1234/2456; F: 1345/2301)",
    "They were reached by\ntelephone: 312/1204 answered.",
    "Follow-up was mostly remote (phone: 1200-1500 calls).",
    "Answers came by post, telephone: 1200-1500 a month.",
    # And others of the same kinds.
    "More of them answered (telephone: 1200-1500; post: 300-400).", "Telephone: 312/1204",
    "Energy intake (M: 2200-2500; F: 1800-2000).", "GSM: 1800-1900 MHz",
    "CD4 Cell: 1200-1500/\u00b5L", "Doses by telephone: 100-200-300 mg.",
    "By telephone: 12.5/100000 a year.",
    "By telephone: 01/02/2020-03/04/2021.", "By telephone: 01/02/20-03/04/20.",
    "By telephone: 2019/2020/2021.", "Telephone: 1 234 567 to 2 345 678 calls",
    "Telephone: 1 234 567 - 2 345 678 calls", "Telephone: 1 234 567 (20.5%)",
    "By telephone: 9 061 009-3 713 518.", "Telephone: 2019-2023",
    "The change was +123 456 789 cells.",
    # Named by round 5.
    "The number of patients reached by telephone is 1 234 567.",
    "The number of copies per cell is 1 234 567.", "Those who gave their mobile is 1 234 567.",
    "They were reached by telephone at 1200-1500\nsites.",
    "They were reached by telephone at **1200-1500**\nsites.", "Telephone: **1 234 567** calls",
    "Doses of 05 10 15 20 25 mg were given.", "Follow-up was at 03 06 09 12 18 24 months.",
    "The arms had 100-200-3000 patients.",
    # Recorded by rounds 5 and 6.
    "They were reached by telephone at 0-6-12-24-36 months.", "Answers by telephone: 0/1234567",
    "Enrolment: 03.2019-09.2023", "Telephone: 03.2019-09.2023", "The effect was +3.521234567.",
    "The gain was +10 000-15 000 steps.", "The change was +1234567890.",
    "The change was +123 456 789 in both arms.",
    "The number of patients reached by WhatsApp is 1 234 567.",
    # Hidden by its first version.
    "The number of calls to our telephone number is 1 234 567 a year.",
    "The capacity of our electrochemical cell is 1200-1500 mAh.",
    "The number of transcripts per Parkinson's cell is 1 234 567.",
    "The number of calls to the coordinator's telephone is 1 234 567.",
    "CD4 Cell: 1200-1500 cells.mm-3", "Cell: 1200-1500 mg.kg-1",
    "The number of calls to our mobile is 5 947 270\npatients.",
    "Tel: +33 2 31 06 46 70 - 0.6836 (0.5397-0.8648)",
    # Hidden by the second.
    "The number of calls to\nthe coordinator's telephone is 1 234 567.",
    "The number of calls to the clinic and the coordinator's telephone is 1 234 567.",
    "The number of calls to Dr. Smith's telephone is 1 234 567.",
    "The number of calls to our telephone is 1 234 567 every year.",
    "They were reached by telephone at 1200-1500 every month.",
    "Doses of 05 10 15 20 25 every morning.",
    # Hidden by the third.
    "The number of patients who were reached by our clinic's telephone is 1 234 567.",
    "The number of patients and relatives who called our clinic's telephone is 1 234 567.",
    "The number reached by our centre's telephone is 1 234 567.",
    "The number of follow-up calls to our out-patients telephone number is 1 234 567.",
    "The number of patients with a telephone number is 1 234 567.",
    "The number of calls to each patient's mobile is 1 234 567.",
    "Tel: 02 31 06 46 70 - 312 patients took part.", "By telephone: 1 234 567.5 euros.",
)  # fmt: skip


def _typed(line: str) -> list[str]:
    return [one.text for one in typed_numbers(line, Classifier.load([], []), ())]


@pytest.mark.parametrize("line", OWN)
def test_a_telephone_number_is_the_letters_own(line: str) -> None:
    assert _typed(line) == []


@pytest.mark.parametrize("line", TO_BIND)
def test_a_result_beside_the_word_for_a_telephone_is_a_number_typed(line: str) -> None:
    assert _typed(line)


@pytest.mark.parametrize("line", (
    "Tel: {}", "**Tel.** {}, Fax {}", "Phone: {} | E-mail: a.b@example.org", "Phone: {} (office)",
    "You can reach me by telephone at {}.",
))  # fmt: skip
def test_a_telephone_number_is_one_wherever_it_is_from(line: str) -> None:
    for number in ELSEWHERE:
        said = line.replace("{}", number)
        held = {at for start, end in telephones(said) for at in range(start, end)}
        assert {at for at, one in enumerate(said) if one.isdigit()} <= held, said


def test_a_long_row_of_numbers_with_slashes_between_is_read_to_its_end() -> None:
    """The first reader to look past a slash looked past each one from the one before it, and ended
    in a RecursionError here."""
    assert list(telephones("Tel: " + "02 / " * 5_000))
    assert list(telephones("Tel: 912 345 678" + " / 912 345 678" * 5_000))[-1][1] == 16 + 14 * 5_000


def test_a_count_with_points_between_its_thousands_is_no_telephone_number() -> None:
    """Asked of the reader itself, since the letter's numbers have "1.234.567" for a version."""
    assert list(telephones("By phone: 1.234.567 calls")) == []


def test_a_row_of_area_codes_in_brackets_is_read_in_step_with_its_length() -> None:
    """Each start read to the end of the row where what follows a slash is no number."""
    row = "(0123)(0123) / "
    assert list(telephones(row * 5_000)) == []


def test_blank_lines_before_the_word_are_read_in_step_with_their_number() -> None:
    """Each took a quarter of a second, from every blank line to every other."""
    said = "\n" * 150 + "telephone is 912 345 678"
    assert len(list(telephones(said * 200))) == 200


def test_only_the_telephone_number_of_a_line_is_the_letters() -> None:
    assert _typed("Tel: +33 2 31 06 46 70 - 12 500 patients took part.") == ["12", "500"]
    assert _typed("Tel: 02 31 06 46 70. 312 patients took part.") == ["312"]
    assert _typed("Phone: 555-123-4567, with 312 patients") == ["312"]


def test_what_the_reader_of_telephone_numbers_does_not_tell() -> None:
    """The limits written in `docs/design/known-gaps.md`."""
    for line in ("I am reached on +33 2 31\n06 46 70.", "Tel: 13 12 13",
                 "I am reached by telephone: 912 345 678.", "Office: 912 345 678",
                 "T 912 345 678", "T: 6516-8888", "(telephone: 6516-8888)",
                 "You can reach me by telephone at 912 345 678 every morning.",
                 "You can reach me by telephone: 0-1-42-56-78-90.",
                 "The number of Dr Smith's direct line is 912 345 678."):  # fmt: skip
        assert _typed(line), line
    for line in ("Telephone: 1 234 567.", "Telephone: 1200-1500.", "Telephone: 3120/12045",
                 "The change was +34 567 890 123 cells.", "The change was +234 567 890.",
                 "The gain was +20 000-35 000 steps.",
                 "The number of patients who were reached by WhatsApp is 1 234 567.",
                 "The number of men and women reached by WhatsApp is 1 234 567.",
                 "- The number of patients reached by WhatsApp is 1 234 567.",
                 "Those with a telephone number is 1 234 567.",
                 "They were reached by telephone at 1 234 567 in each country.",
                 "It is in the catalogue as 04693132001."):  # fmt: skip
        assert _typed(line) == [], line


@pytest.mark.parametrize(("text", "told"), [
    ("I am reached by telephone: 912 345 678.", [True, True, True]),
    ("Fax and\ntelephone (office): 6516-8888", [True, True]),
    ("The stem cell graft survived in 312 patients.", [False]),
    ("The pH was 7.4 in 312.", [False, False]),
    ("A mobile clinic saw 1204 of them.", [False]), ("By telephone: 312 (78.4%)", [False, False]),
    ("Tel: 13 12 13", [True, True, True]), ("By telephone: 1204 (78.4%)", [False, False]),
    ("912 345 678 is my telephone", [False, False, False]), ("By sex, M: 912 345 678", [False] * 3),
])  # fmt: skip
def test_a_number_is_told_how_a_telephone_number_is_written_right_after_the_word_for_one(
    text: str, told: list[bool]
) -> None:
    """The line was looked at whole, and "stem cell" is on many (round 5 of #1365)."""
    numbers = [found.start() for found in re.finditer(r"\d+(?:\.\d+)?", text)]
    assert [follows_a_word(text, at) for at in numbers] == told


def test_a_number_from_plus_passes_whatever_word_follows_it() -> None:
    """The finding on a telephone number says to write it so."""
    for line in ("I am reached by telephone: +34 912 345 678.", "Office: +34 912 345 678",
                 "T +34 912 345 678", "T: +65 6516-8888", "Tel: +61 13 12 13",
                 "You can reach me on +34 912 345 678 in the morning.",
                 "Please call me on +34 912 345 678 at any time.",
                 "by telephone: +48 123 456 789 on weekdays", "Tel: +420 123 456 789\norcid.org/x",
                 "My number is +351 912 345 678 should you need it.",
                 "Je suis joignable au +34 912 345 678 le matin."):  # fmt: skip
        assert _typed(line) == [], line
