"""A `.bib` title stored in Title Case with its words locked in braces (athlete-leakage-study A7).

The rule itself is held over generated titles in `tests/test_properties.py`; these are the
titles of the paper it came from, and the limits Known gaps writes down."""

from __future__ import annotations

import pytest

from manuscript_guard.literature.title_case import locked_words


@pytest.mark.parametrize(
    ("title", "locked"),
    [
        # As Better BibTeX wrote them from items stored in Title Case.
        (
            "More than a {{Feeling}}: {{Accuracy}} and {{Application}} of {{Sentiment Analysis}}",
            ("Feeling", "Application", "Sentiment", "Analysis"),
        ),
        (
            "{{WavLM}}: {{Large-Scale Self-Supervised Pre-Training}} for "
            "{{Full Stack Speech Processing}}",
            ("Scale", "Self", "Supervised", "Pre", "Training", "Full", "Stack", "Speech",
             "Processing"),
        ),
        # The same items stored in sentence case, as the paper has them now.
        ("More than a Feeling: Accuracy and Application of Sentiment Analysis", ()),
        ("{{WavLM}}: Large-Scale Self-Supervised Pre-Training for Full Stack Speech Processing",
         ()),
        ("{{FastScripts}} Transcripts of Tennis Press Conferences", ()),
        ("{{opensmile}}, Version 2.6.0 [{{Python}} Package]", ()),
        ("{{ATP}} Tennis 2000\N{EN DASH}2026 Daily Update ({{atp\\_tennis.csv}}) [Dataset]", ()),
    ],
)  # fmt: skip
def test_the_athlete_paper_s_titles_are_read_as_its_style_printed_them(
    title: str, locked: tuple[str, ...]
) -> None:
    """Two of the titles that printed in Title Case among titles in sentence case, and what
    the paper's references have since: a title in Title Case that is not locked, which pandoc
    lowers, and names locked as they should be."""
    assert locked_words(title) == locked


def test_a_title_of_three_names_locked_in_sentence_case_is_read_as_locked() -> None:
    """Known gaps: a title in sentence case whose words after the first are all names, three
    or more, each locked, cannot be told from one in Title Case."""
    assert locked_words("Cholera in {Paris}, {London} and {Berlin}") == ("Paris", "London",
                                                                         "Berlin")


def test_a_title_in_another_language_with_no_langid_is_read_as_english() -> None:
    """Known gaps: with no `langid`, a title in another language is read as English, as pandoc
    reads it, so one whose nouns are locked is read as locked Title Case where its words in
    small letters are all small English ones. With its own words in small letters, "von"
    and "die", it is read as sentence case."""
    title = "Die {Wirkung} in {Japan} {Behandelter} {Patienten}"
    assert locked_words(title) == ("Wirkung", "Japan", "Behandelter", "Patienten")
    assert locked_words(title, "ngerman") == ()
    assert locked_words("Die {Wirkung} von {Aspirin} auf die {Sterblichkeit}") == ()


def test_a_word_with_a_tex_accent_is_read_in_pieces() -> None:
    """Known gaps: a word written with a TeX accent is two words to the rule, so a title in
    Title Case whose words are locked and hold such accents may be read as open."""
    assert locked_words('{{Effects}} of {{M{\\"u}ller}} {{Cells}} on {{Vision}}') == ()
