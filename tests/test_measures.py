"""The measures a sentence gives (`text/measures`): each number with its unit, its side and its
axis. The sentences are in the ways journals write theirs, and are nobody's own."""

from __future__ import annotations

import pytest

from manuscript_guard.gates.journal_quotes import says_number
from manuscript_guard.text.measures import (
    CHARACTERS,
    DPI,
    HEIGHT,
    ITEMS,
    LEAST,
    MB,
    MM,
    MOST,
    PIXELS,
    POINTS,
    WIDTH,
    WORDS,
    measures,
)


@pytest.mark.parametrize(
    ("words", "says"),
    [
        ("three to five bullet points", [(3, ITEMS, LEAST, None), (5, ITEMS, MOST, None)]),
        (
            "Give 3 to 5 highlights (at most 85 characters each, with spaces)",
            [(3, ITEMS, LEAST, None), (5, ITEMS, MOST, None), (85, CHARACTERS, MOST, None)],
        ),
        ("85 characters or fewer, including spaces", [(85, CHARACTERS, MOST, None)]),
        (
            "a minimum of 1328 x 531 pixels (w x h)",
            [(1328, PIXELS, LEAST, WIDTH), (531, PIXELS, LEAST, HEIGHT)],
        ),
        ("531 × 1328 pixels (h × w)", [(531, PIXELS, None, HEIGHT), (1328, PIXELS, None, WIDTH)]),
        ("500 wide x 200 high", [(500, None, None, WIDTH), (200, None, None, HEIGHT)]),
        (
            "Draw it 1,200 pixels wide and 675 pixels high.",
            [(1200, PIXELS, None, WIDTH), (675, PIXELS, None, HEIGHT)],
        ),
        (
            "300 DPI for halftone images; 500 DPI for combination art",
            [(300, DPI, None, None), (500, DPI, None, None)],
        ),
        ("Line illustrations: 1000 dpi", [(1000, DPI, None, None)]),
        ("300 dpi or greater", [(300, DPI, LEAST, None)]),
        ("≥350 ppi", [(350, DPI, LEAST, None)]),
        ("no larger than 10 000 KB", [(10, MB, MOST, None)]),
        ("at least 2 300 pixels wide", [(2300, PIXELS, LEAST, WIDTH)]),
        ("300 dots per inch", [(300, DPI, None, None)]),
        ("300 dots/inch", [(300, DPI, None, None)]),
        ("<10 MB", [(10, MB, MOST, None)]),
        ("10 MB or less", [(10, MB, MOST, None)]),
        ("789 – 2250 pixels", [(789, PIXELS, LEAST, None), (2250, PIXELS, MOST, None)]),
        (
            "Height maximum: 2625 pixels (at 300 dpi)",
            [(2625, PIXELS, MOST, HEIGHT), (300, DPI, None, None)],
        ),
        ("no greater than 300-600 dpi", [(300, DPI, MOST, None), (600, DPI, MOST, None)]),
        ("between 0.5 and 1 pt", [(0.5, POINTS, LEAST, None), (1, POINTS, MOST, None)]),
        ("8-12 point", [(8, POINTS, LEAST, None), (12, POINTS, MOST, None)]),
        ("no smaller than 6 pt", [(6, POINTS, LEAST, None)]),
        ("do not use line weights less than 0.3 pt", [(0.3, POINTS, LEAST, None)]),
        ("Key Points (75-100 words)", [(75, WORDS, LEAST, None), (100, WORDS, MOST, None)]),
        ("3 Key Points is required", [(3, ITEMS, None, None)]),
        (
            "up to five key points, each no longer than 20 words",
            [(5, ITEMS, MOST, None), (20, WORDS, MOST, None)],
        ),
        (
            "one column is 8.5 cm wide and two are 17.5 cm",
            [
                (1, None, None, WIDTH),
                (85, MM, None, WIDTH),
                (2, None, None, None),
                (175, MM, None, None),
            ],
        ),
        ("widths of 3.5 or 7 inches", [(88.9, MM, None, WIDTH), (177.8, MM, None, WIDTH)]),
        ("A file is of 500 KB at most.", [(0.5, MB, MOST, None)]),
        ("its sides are as 16:9", []),
        ("at least 300 dots per inch", [(300, DPI, LEAST, None)]),
        ("The maximum height is 230 mm.", [(230, MM, MOST, HEIGHT)]),
        ("no more than 2,400 dpi", [(2400, DPI, MOST, None)]),
        ("Legends must not exceed 300 words.", [(300, WORDS, MOST, None)]),
        ("a maximum size of 180 x 230 mm", [(180, MM, MOST, WIDTH), (230, MM, MOST, HEIGHT)]),
        (
            "figures 85 mm, 120 mm or 180 mm wide",
            [(85, MM, None, WIDTH), (120, MM, None, WIDTH), (180, MM, None, WIDTH)],
        ),
        (
            "Lettering of 7 points or more, lines of 0.5 points or more",
            [(7, POINTS, LEAST, None), (0.5, POINTS, LEAST, None)],
        ),
        ("300 dpi or more, 10 MB", [(300, DPI, LEAST, None), (10, MB, None, None)]),
        (
            "3 bullets, maximum 85 characters",
            [(3, ITEMS, None, None), (85, CHARACTERS, MOST, None)],
        ),
        (
            "a maximum of 3 bullets with a maximum of 85 characters",
            [(3, ITEMS, MOST, None), (85, CHARACTERS, MOST, None)],
        ),
        ("Files larger than 10 MB are not accepted", [(10, MB, MOST, None)]),
        (
            "do not use fonts smaller than 6 pt or larger than 12 pt",
            [(6, POINTS, LEAST, None), (12, POINTS, MOST, None)],
        ),
        (
            "Halftone\n300 dpi\nLine art\n1200 dpi",
            [(300, DPI, None, None), (1200, DPI, None, None)],
        ),
        (
            "300 500 1000 dpi",
            [(300, None, None, None), (500, None, None, None), (1000, DPI, None, None)],
        ),
        ("1\u00a0328 pixels wide", [(1328, PIXELS, None, WIDTH)]),
        ("85 mm wide, 230 mm", [(85, MM, None, WIDTH), (230, MM, None, None)]),
        ("widths of 85 mm and heights of 230 mm", [(85, MM, None, WIDTH), (230, MM, None, HEIGHT)]),
        ("a file under 10 MB", [(10, MB, MOST, None)]),
        ("The listing below has 300 dpi", [(300, DPI, None, None)]),
        ("85 characters maximum", [(85, CHARACTERS, MOST, None)]),
        ("10 MB maximum at 300 dpi", [(10, MB, MOST, None), (300, DPI, None, None)]),
        ("a line of 0.125 pt", [(0.125, POINTS, None, None)]),
        ("3.5in each, 7 in wide", [(88.9, MM, None, None), (177.8, MM, None, WIDTH)]),
        ("no more than 250 words, not including references", [(250, WORDS, MOST, None)]),
        ("The limit is 10 MB", [(10, MB, MOST, None)]),
        (
            "figures 8.5cm or 17.5cm wide, at most 23cm high",
            [(85, MM, None, WIDTH), (175, MM, None, WIDTH), (230, MM, MOST, HEIGHT)],
        ),
    ],
)
def test_each_number_has_its_unit_its_side_and_its_axis(words, says) -> None:
    found = [(round(one.value, 3), one.unit, one.side, one.axis) for one in measures(words)]
    assert found == [(float(value), *rest) for value, *rest in says]


def test_an_inch_is_near_the_millimetres_a_journal_gives_for_it() -> None:
    (one,) = measures("a figure is 3.5 inches wide")
    assert one.is_(89) and not one.is_(90)
    (other,) = measures("a figure is 89 mm wide")
    assert other.is_(89) and not other.is_(88.9)


@pytest.mark.parametrize(
    ("words", "width"),
    [("3 1/2 inches", 89), ("3-1/2 inches", 89), ("3\u00bd inches", 89), ("39 picas", 165),
     ("21 picas", 89), ("8.9 cm", 89)],
)  # fmt: skip
def test_what_a_model_proposes_and_what_a_person_quotes_are_read_alike(words, width) -> None:
    (one,) = measures(f"Figures are {words} wide")
    assert one.unit == MM and one.is_(width) and not one.is_(width + 1)
    for value in (width, width + 1):
        said = says_number("figures.single_column_mm", f"Figures are {words} wide", value)
        assert said is one.is_(value)


def test_dots_to_a_centimetre_are_dots_to_an_inch() -> None:
    (one,) = measures("120 dots per cm")
    assert one.unit == DPI and one.is_(305) and not one.is_(300)
