"""Values shaped like a direct identifier: an e-mail address, an IP address, a national
number with its check, a card number with its issuer and its check.

Each kind is one test of one value. A **strong** kind is unlikely to be anything else, and
one value of it is said wherever it stands in a cell: an e-mail address, a national number
whose check one value in ninety-seven or fewer passes (France's, Norway's two of modulus 11),
or that is written in groups of its own (Belgium's, Switzerland's, a CPF's), a card number
written in its groups. A **weak** kind is a check that one number in ten to thirty-one passes
by chance, or a shape with no check at all; it is said only of a column whose values are
mostly of it (`identifiers.WEAK_SHARE`), and only of a whole cell. On 1,502 CSV files of real
projects a column of record numbers had 34 of its 350 values pass the NHS number's check, at
the rate chance gives. A date before the check does not make a kind strong: one time stamp
written `20240115-1432` in ten passes the Swedish check, one `150124-1432` in thirty-one the
Finnish, one code of eight digits and a letter in twenty-three the Spanish, and one long
record identifier in some hundreds the Chinese date and check (round 1 of #937).

The checks are the issuers': the NHS's modulus 11, the Dutch eleven test, the Luhn
formula of a Canadian SIN and of a card, the French NIR's key of 97 less the number modulo
97, the Belgian and Swiss ones, the Spanish DNI's and NIE's letter, the Swedish, Norwegian
and Finnish personal numbers with their dates, Brazil's CPF, China's resident identity
number (ISO 7064 MOD 11-2), Japan's My Number, India's Aadhaar (Verhoeff), Poland's PESEL,
Turkey's identity number, and an American Social Security number by the shape its
Administration never issues outside.
"""

from __future__ import annotations

import ipaddress
import re
from collections.abc import Callable
from datetime import date

#: An e-mail address, as one is written in a cell or a sentence.
_EMAIL = re.compile(r"(?i)(?<![\w.%+-])[a-z0-9][a-z0-9._%+-]{0,63}@(?:[a-z0-9-]{1,63}\.)+"
                    r"[a-z]{2,24}(?![\w-])")  # fmt: skip
#: The domains nobody holds, RFC 2606 and 6761's, which a made-up address uses.
_NOBODYS = re.compile(r"(?i)@(?:[\w-]+\.)*(?:example\.(?:com|net|org)|example|test|invalid|"
                      r"localhost)$")  # fmt: skip


def _digits(text: str) -> str:
    return re.sub(r"[\s.-]", "", text)


def _luhn(number: str) -> bool:
    total = 0
    for at, char in enumerate(reversed(number)):
        digit = int(char)
        if at % 2:
            digit = digit * 2 - 9 * (digit > 4)
        total += digit
    return total % 10 == 0


def _a_day(year: int, month: int, day: int) -> bool:
    try:
        date(year, month, day)
    except ValueError:
        return False
    return True


def email(cell: str) -> int:
    """How many addresses a cell holds that someone may hold."""
    return sum(not _NOBODYS.search(m[0]) for m in _EMAIL.finditer(cell)) if "@" in cell else 0


def ip_address(cell: str) -> bool:
    """A whole cell that is an address on the internet: a private, reserved or
    documentation address names nobody outside its network."""
    if not re.fullmatch(r"[0-9.]{7,15}|[0-9A-Fa-f:]{2,39}", cell) or cell.count(":") == 1:
        return False
    try:
        return ipaddress.ip_address(cell).is_global
    except ValueError:
        return False


# -- strong kinds: searched for in a cell -------------------------------------------------


def nir(text: str) -> bool:
    """France's NIR: sex, year, month, place, order and the key, 97 less the first thirteen
    digits modulo 97, with Corsica's 2A as 19 and 2B as 18."""
    number = re.sub(r"\s", "", text).upper()
    found = re.fullmatch(r"([1278])(\d\d)(0[1-9]|1[0-2]|[2-9]\d)(\d\d|2A|2B)(\d{6})(\d\d)", number)
    if found is None:
        return False
    body = number[:13].replace("2A", "19").replace("2B", "18")
    return 97 - int(body) % 97 == int(found[6])


def _belgian(number: str) -> bool:
    """Eleven digits: a birth date (a month 20 or 40 more for a number given to someone not
    registered, 00 where the date is not known), an order and a check of 97 less the number
    modulo 97, with a 2 before it for those born from 2000."""
    month, day = int(number[2:4]) % 20, int(number[4:6])
    if month > 12 or day > 31:
        return False
    body, check = int(number[:9]), int(number[9:])
    return check in (97 - body % 97, 97 - int("2" + number[:9]) % 97)


def belgian(text: str) -> bool:
    """Belgium's national number as it is written, `85.07.30-033.28`: a decimal or an ISBN
    holds as many digits and none of the points and the dash where these stand."""
    return bool(re.fullmatch(r"\d\d\.\d\d\.\d\d-\d{3}\.\d\d", text)) and _belgian(_digits(text))


def plain_belgian(text: str) -> bool:
    """Belgium's national number as eleven digits alone."""
    return bool(re.fullmatch(r"\d{11}", text)) and _belgian(text)


def swiss(text: str) -> bool:
    """Switzerland's AHV number, 756 and ten digits, its last an EAN-13 check."""
    if not re.fullmatch(r"756\.\d{4}\.\d{4}\.\d{2}", text):
        return False
    number = _digits(text)
    total = sum(int(c) * (3 if at % 2 else 1) for at, c in enumerate(number[:12]))
    return (10 - total % 10) % 10 == int(number[12])


def spanish(text: str) -> bool:
    """Spain's DNI and NIE: eight digits, or X, Y or Z and seven, and the letter of the
    number modulo 23."""
    found = re.fullmatch(r"([XYZ]?)(\d{7,8})-?([A-Z])", text.upper())
    if found is None or len(found[1] + found[2]) != 8:
        return False
    number = int(str("XYZ".index(found[1])) + found[2] if found[1] else found[2])
    return "TRWAGMYFPDXBNJZSQVHLCKE"[number % 23] == found[3]


def swedish(text: str) -> bool:
    """Sweden's personal number, the date, a dash or a plus and four digits whose last is
    the Luhn check of the ten; a coordination number's day is 60 more."""
    found = re.fullmatch(r"(?:\d\d)?(\d\d)(\d\d)(\d\d)[-+](\d{4})", text)
    if found is None:
        return False
    day = int(found[3]) - 60 * (int(found[3]) > 60)
    return _a_day(2000, int(found[2]), day) and _luhn("".join(found.groups()))


def norwegian(text: str) -> bool:
    """Norway's birth number: the date (a D-number's day 40 more) and five digits, two of
    them checks of modulus 11."""
    number = _digits(text)
    if not re.fullmatch(r"\d{11}", number):
        return False
    digits = [int(c) for c in number]
    day = digits[0] * 10 + digits[1]
    if not _a_day(2000, digits[2] * 10 + digits[3], day - 40 * (day > 40)):
        return False
    weights = (3, 7, 6, 1, 8, 9, 4, 5, 2)
    first = 11 - sum(d * w for d, w in zip(digits[:9], weights, strict=True)) % 11
    second = 11 - sum(d * w for d, w in zip(digits[:10], (5, 4, 3, 2, 7, 6, 5, 4, 3, 2),
                                              strict=True)) % 11
    return (first % 11, second % 11) == (digits[9], digits[10]) and first != 10 and second != 10


def finnish(text: str) -> bool:
    """Finland's personal identity code: the date, the century's sign, three digits and a
    check, the nine digits modulo 31 in its table."""
    found = re.fullmatch(r"(\d\d)(\d\d)(\d\d)([-+ABCDEFUVWXY])(\d{3})([0-9A-Y])", text.upper())
    if found is None or not _a_day(2000, int(found[2]), int(found[1])):
        return False
    number = int(found[1] + found[2] + found[3] + found[5])
    return "0123456789ABCDEFHJKLMNPRSTUVWXY"[number % 31] == found[6]


def chinese(text: str) -> bool:
    """China's resident identity number: place, birth date, order and an ISO 7064 MOD 11-2
    check, X for ten."""
    found = re.fullmatch(r"\d{6}(\d{4})(\d\d)(\d\d)\d{3}[\dXx]", text)
    if found is None or not _a_day(int(found[1]), int(found[2]), int(found[3])):
        return False
    weights = (7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2)
    total = sum(int(c) * w for c, w in zip(text[:17], weights, strict=True))
    return "10X98765432"[total % 11] == text[17].upper()


def brazilian(text: str) -> bool:
    """Brazil's CPF, written in its groups: nine digits and two checks of modulus 11."""
    if not re.fullmatch(r"\d{3}\.\d{3}\.\d{3}-\d{2}", text):
        return False
    return _cpf(_digits(text))


def _cpf(number: str) -> bool:
    if len(set(number)) == 1:
        return False
    digits = [int(c) for c in number]
    for size in (9, 10):
        weighted = zip(digits[:size], range(size + 1, 1, -1), strict=True)
        check = sum(d * w for d, w in weighted) * 10 % 11 % 10
        if check != digits[size]:
            return False
    return True


# -- weak kinds: a whole cell, in a column mostly of them ----------------------------------


def nhs(text: str) -> bool:
    """The UK's NHS number: ten digits, the last a check of modulus 11."""
    if not re.fullmatch(r"\d{3}[ -]?\d{3}[ -]?\d{4}", text):
        return False
    digits = [int(c) for c in _digits(text)]
    check = 11 - sum(d * (10 - at) for at, d in enumerate(digits[:9])) % 11
    return check != 10 and check % 11 == digits[9]


def dutch(text: str) -> bool:
    """The Netherlands' BSN: nine digits that pass the eleven test."""
    if not re.fullmatch(r"\d{9}", text) or text == "0" * 9:
        return False
    digits = [int(c) for c in text]
    return (sum(d * (9 - at) for at, d in enumerate(digits[:8])) - digits[8]) % 11 == 0


def canadian(text: str) -> bool:
    """Canada's SIN: nine digits, not first 0 or 8, passing the Luhn formula."""
    number = _digits(text)
    return bool(re.fullmatch(r"[1-79]\d{8}", number)) and \
        bool(re.fullmatch(r"\d{3}[ -]?\d{3}[ -]?\d{3}", text)) and _luhn(number)  # fmt: skip


def american(text: str) -> bool:
    """A US Social Security number, written with its dashes, in the ranges the SSA issues:
    no 000, 666 or 9xx area, no 00 group, no 0000 serial."""
    return bool(re.fullmatch(r"(?!000|666|9)\d{3}-(?!00)\d{2}-(?!0000)\d{4}", text))


def japanese(text: str) -> bool:
    """Japan's My Number: twelve digits, the last a check of modulus 11."""
    number = _digits(text)
    if not re.fullmatch(r"\d{12}", number):
        return False
    digits = [int(c) for c in reversed(number[:11])]
    total = sum(d * (n + 1 if n <= 6 else n - 5) for n, d in enumerate(digits, 1))
    remainder = total % 11
    return (0 if remainder <= 1 else 11 - remainder) == int(number[11])


_VERHOEFF_D = ("0123456789", "1234067895", "2340178956", "3401289567", "4012395678",
               "5987604321", "6598710432", "7659821043", "8765932104", "9876543210")
_VERHOEFF_P = ("0123456789", "1576283094", "5803796142", "8916043527", "9453126870",
               "4286573901", "2793806415", "7046913258")  # fmt: skip


def indian(text: str) -> bool:
    """India's Aadhaar: twelve digits, not first 0 or 1, with a Verhoeff check."""
    number = _digits(text)
    if not re.fullmatch(r"[2-9]\d{11}", number):
        return False
    check = 0
    for at, char in enumerate(reversed(number)):
        check = int(_VERHOEFF_D[check][int(_VERHOEFF_P[at % 8][int(char)])])
    return check == 0


def polish(text: str) -> bool:
    """Poland's PESEL: a birth date, its century in the month, an order and a check."""
    if not re.fullmatch(r"\d{11}", text):
        return False
    digits = [int(c) for c in text]
    month = (digits[2] * 10 + digits[3]) % 20
    if not _a_day(2000, month, digits[4] * 10 + digits[5]):
        return False
    total = sum(d * w for d, w in zip(digits[:10], (1, 3, 7, 9, 1, 3, 7, 9, 1, 3), strict=True))
    return (10 - total % 10) % 10 == digits[10]


def turkish(text: str) -> bool:
    """Turkey's identity number: eleven digits, not first 0, with its two checks."""
    if not re.fullmatch(r"[1-9]\d{10}", text):
        return False
    d = [int(c) for c in text]
    tenth = ((d[0] + d[2] + d[4] + d[6] + d[8]) * 7 - (d[1] + d[3] + d[5] + d[7])) % 10
    return tenth == d[9] and sum(d[:10]) % 10 == d[10]


def plain_cpf(text: str) -> bool:
    """Brazil's CPF as eleven digits, with no groups to say what it is."""
    return bool(re.fullmatch(r"\d{11}", text)) and _cpf(text)


# -- cards ------------------------------------------------------------------------------

#: Each card network's first digits, as its issuer numbers begin.
_ISSUERS = re.compile(r"4|5[1-5]|2(?:22[1-9]|2[3-9]\d|[3-6]\d\d|7[01]\d|720)|3[47]|6011|65|"
                      r"64[4-9]|35(?:2[89]|[3-8]\d)|3(?:0[0-5]|[689])|62")  # fmt: skip
_GROUPED = re.compile(r"\d{4}([ -])\d{4}\1\d{4}\1\d{4}(?:\1\d{1,3})?|3[47]\d\d([ -])\d{6}\2\d{5}")


def _card(number: str) -> bool:
    return 13 <= len(number) <= 19 and bool(_ISSUERS.match(number)) and _luhn(number)


def grouped_card(text: str) -> bool:
    """A card number written in its groups, its issuer's first digits and its check: an
    ORCID iD, written so too, has none of their first digits."""
    return bool(_GROUPED.fullmatch(text)) and _card(_digits(text))


def card(text: str) -> bool:
    """A card number written as its digits alone."""
    return bool(re.fullmatch(r"\d{13,19}", text)) and _card(text)


#: The strong kinds, each with the test of a token of a cell.
STRONG: dict[str, Callable[[str], bool]] = {
    "French NIR": nir, "Belgian national number": belgian, "Swiss AHV number": swiss,
    "Norwegian birth number": norwegian, "Brazilian CPF": brazilian,
    "card number": grouped_card,
}  # fmt: skip
#: The weak kinds, each with the test of a whole cell.
WEAK: dict[str, Callable[[str], bool]] = {
    "IP address": ip_address, "NHS number": nhs, "Dutch BSN": dutch, "Canadian SIN": canadian,
    "US Social Security number": american, "Japanese My Number": japanese,
    "Aadhaar number": indian, "Polish PESEL": polish, "Turkish identity number": turkish,
    "Brazilian CPF": plain_cpf, "Belgian national number": plain_belgian,
    "card number": card, "Spanish DNI or NIE": spanish, "Swedish personal number": swedish,
    "Finnish personal identity code": finnish, "Chinese resident identity number": chinese,
}  # fmt: skip
#: Which weak kinds a cell of so many digits can be, so that each cell is tried for few.
_BY_DIGITS = {9: ("Dutch BSN", "Canadian SIN", "US Social Security number"),
              10: ("NHS number",),
              11: ("Polish PESEL", "Turkish identity number", "Brazilian CPF",
                   "Belgian national number"),
              12: ("Japanese My Number", "Aadhaar number")}  # fmt: skip
_NUMBER_SHAPE = re.compile(r"\d[\d .-]{6,22}\d")
#: The weak kinds written in a shape of their own, a date and its sign, a letter, an X: tried
#: first, before the kinds a cell's count of digits gives.
_SHAPED = ("Swedish personal number", "Finnish personal identity code", "Spanish DNI or NIE",
           "Chinese resident identity number")
_SHAPED_CELL = re.compile(r"[0-9XYZxyz][0-9A-Za-z+-]{7,17}")
_IP_SHAPE = re.compile(r"[0-9.]{7,15}|[0-9A-Fa-f]{0,4}:[0-9A-Fa-f:.]{1,40}")
#: Where a strong kind is looked for in a cell: a run of what its numbers are written with.
#: Not after or before a point or a comma, so that the decimals of "0,846888708777009" are
#: no number of their own.
_TOKEN = re.compile(r"(?<![\w.,/-])[0-9A-Za-z][0-9A-Za-z .+-]{7,22}[0-9A-Za-z](?![\w.,/-])")


def strong_in(cell: str) -> set[str]:
    """The strong kinds a cell holds."""
    found = set()
    candidates = {cell} | {m[0] for m in _TOKEN.finditer(cell)} | set(cell.split())
    for candidate in candidates:
        if sum(c.isdigit() for c in candidate) < 7:
            continue
        for kind, test in STRONG.items():
            if test(candidate.strip()):
                found.add(kind)
                break
    return found


def weak_of(cell: str) -> str | None:
    """The weak kind a whole cell is, or None."""
    if _IP_SHAPE.fullmatch(cell) and ip_address(cell):
        return "IP address"
    if _SHAPED_CELL.fullmatch(cell) and sum(c.isdigit() for c in cell) >= 7:
        shaped = next((kind for kind in _SHAPED if WEAK[kind](cell)), None)
        if shaped is not None:
            return shaped
    if not _NUMBER_SHAPE.fullmatch(cell):
        return None
    size = len(_digits(cell))
    kinds = _BY_DIGITS.get(size, ("card number",) if 13 <= size <= 19 else ())
    return next((kind for kind in kinds if WEAK[kind](cell)), None)


__all__ = ["STRONG", "WEAK", "email", "strong_in", "weak_of"]
