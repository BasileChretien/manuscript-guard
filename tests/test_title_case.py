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


def test_a_title_braced_whole_is_read_by_its_words_in_small_letters() -> None:
    """Round 1 of #1059: a title braced whole, as a .bib written by hand or the astrophysics
    data system (ADS) writes one, is in sentence case where a word of its own is in small
    letters, in English or in another language; braced whole in Title Case, it is locked."""
    assert locked_words("{Effects of the World Health Organization guidelines on mortality}") == ()
    assert locked_words("{Die Wirkung neuer Arzneimittel bei Kindern und Jugendlichen}") == ()
    assert locked_words("{{Bacillus thuringiensis}} in {{Crop}} {{Yield}} and {{Pest}} "
                        "{{Control}}") == ()  # fmt: skip
    assert locked_words("{Effects of Exercise on Injury Risk in Young Athletes}") == (
        "Exercise", "Injury", "Risk", "Young", "Athletes")


def test_a_title_in_sentence_case_braced_whole_whose_words_are_names_is_read_as_locked() -> None:
    """Known gaps: braced whole, as ADS writes every title, a title in sentence case whose
    words in capitals are all names has no word of its own in small letters to tell it from
    one in Title Case (round 1 of #1059)."""
    title = "{Observations of the Large Magellanic Cloud with the Hubble Space Telescope}"
    assert locked_words(title) == ("Large", "Magellanic", "Cloud", "Hubble", "Space", "Telescope")


def test_a_subtitle_after_an_en_dash_or_tex_s_dashes_is_held_to_the_rule() -> None:
    """Known gaps: only the em dash opens a subtitle, so a locked title whose subtitle after
    an en dash or TeX's `--` or `---` opens with a word not locked is read as open."""
    for dash in ("\u2013", "--", "---"):
        title = "{{Accuracy}} of {{Sentiment}} {{Analysis}} %s Speech in {{Tennis}}"
        assert locked_words(title % dash) == (), dash
    assert locked_words(title % "\u2014") == ("Sentiment", "Analysis", "Tennis")


def test_a_longer_preposition_in_small_letters_is_read_as_sentence_case() -> None:
    """Known gaps: `SMALL` holds the short prepositions, so a title in Chicago's Title Case,
    which keeps "between" or "through" in small letters, is read as sentence case."""
    title = "{{Differences}} between {{Men}} and {{Women}} in {{Injury}} {{Risk}}"
    assert locked_words(title) == ()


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
