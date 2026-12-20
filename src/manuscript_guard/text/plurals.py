"""A word in the other number: the plural of a singular, and the singular of a plural.

For a reader that looks for a word somebody wrote down, in a text that may say one or several.
Every word is read as `folded` text has it, in small letters and without its accents.

A plural that only adds to the word ("inhibitors", "noyaux", "Mittels") needs none of this where
the reader allows any ending. What is here is the plural that changes the word's last letters,
"remedies", "diagnoses", "antiviraux", and the way back from any plural. It knows English's, with
the Latin and Greek ones its medicine keeps, French's, and those of Spanish and Portuguese that no
word of the others is mistaken for. Italian's, "farmaco" and "farmaci", would take "pasta" for
"paste", and a language that declines its nouns changes more than a number: their forms are the
author's to write (DESIGN.md, Known gaps).
"""

from __future__ import annotations

#: One, and several: the letters a word of the one ends in, and what the other puts in their
#: place, a letter or more standing before them: "EU" has no plural "eux". Those in
#: "ves" are named by the letters before, since "GIF" has no plural "gives".
_ENDINGS = (
    ("y", "ies"), ("lf", "lves"), ("eaf", "eaves"),          # remedy, calf, leaf
    ("arf", "arves"), ("oof", "ooves"), ("ife", "ives"),     # scarf, hoof, midwife
    ("yau", "yaux"), ("eu", "eux"), ("ou", "oux"),           # noyau, cheveu, genou
)  # fmt: skip
#: The same, for a word longer than a short form: "data" has no plural "datae".
_LONG_ENDINGS = (
    ("is", "es"), ("is", "ides"), ("us", "i"), ("um", "a"),  # diagnosis, arthritis, fungus
    ("ion", "ia"), ("non", "na"), ("zoon", "zoa"),           # ganglion, phenomenon, protozoon
    ("a", "ae"), ("a", "ata"), ("men", "mina"),              # vertebra, carcinoma, foramen
    ("ix", "ices"), ("ex", "ices"), ("yx", "yces"),          # matrix, cortex, calyx
    ("nx", "nges"),                                          # larynx
    ("al", "aux"), ("ail", "aux"),                           # antiviral, travail
    ("z", "ces"),                                            # lombriz
    ("ao", "oes"), ("ao", "aes"), ("em", "ens"),             # infecção, imagem
    ("al", "ais"), ("el", "eis"), ("ol", "ois"),             # renal, papel, lençol
)  # fmt: skip
#: Those of them a word of four letters has, two letters before the ending: "oral", "oraux";
#: "item", "itens"; "apex", "apices". Not the others: "mini" has no singular "minus".
_FOUR_ENDINGS = (
    ("al", "aux"), ("al", "ais"), ("el", "eis"), ("em", "ens"), ("ex", "ices"), ("ix", "ices"),
    ("is", "ides"),
)  # fmt: skip
#: Those no rule gives, as the end of a word too, "woman", "dormouse", and French's of three
#: letters: a rule for them would make "taux", a rate, of the protein tau.
_IRREGULAR = (
    ("man", "men"), ("foot", "feet"), ("tooth", "teeth"), ("mouse", "mice"), ("louse", "lice"),
    ("child", "children"), ("person", "people"), ("ovum", "ova"), ("axis", "axes"),
    ("corpus", "corpora"), ("genus", "genera"), ("viscus", "viscera"),
    ("mal", "maux"), ("oeil", "yeux"), ("eau", "eaux"), ("feu", "feux"), ("jeu", "jeux"),
    ("pou", "poux"), ("gas", "gases"),
)  # fmt: skip
#: What a word ends in that takes "es" for an "s": "rash", "virus", "abscess".
_HISSING = ("s", "x", "z", "ch", "sh")
#: The same in Spanish and Portuguese, "inhibidores" and "renais" aside.
_SOUNDED = ("l", "n", "r", "d")
#: Those of them after which a word of four letters takes "es": "orales", "edades". Not "r":
#: "scar" has no plural "scares"; nor a double "l": "cell" has none "celles", French's "those".
_SOUNDED_SHORT = ("l", "d")
#: Endings in "s" that are no plural's: "virus", "diagnosis", "abscess".
_NOT_PLURAL = ("us", "is", "ss")
#: A word this short may be a short form, "AIDS", whose last "s" is no plural's.
_SHORT = 4


def other_number(word: str) -> tuple[str, ...]:
    """The forms `word` may have in the other number, each a whole word: "remedies" for "remedy",
    "remedy" for "remedies". Some are a word of no language, "lesia" for "lesion", and so stand in
    no text."""
    forms = set(_swapped(word, _IRREGULAR, 0)) | set(_swapped(word, _ENDINGS, 1))
    if word.endswith(_HISSING):
        forms.add(word + "es")
    if len(word) == _SHORT:
        forms |= set(_swapped(word, _FOUR_ENDINGS, 2))
        if word.endswith(_SOUNDED_SHORT) and not word.endswith("ll"):
            forms.add(word + "es")
    if len(word) > _SHORT:
        forms |= set(_swapped(word, _LONG_ENDINGS, 2))
        if word.endswith("s") and not word.endswith(_NOT_PLURAL):
            forms.add(word[:-1])
        # Not "dos" of "doses", nor "cas" of "cases".
        if len(word) > _SHORT + 1 and word.endswith(tuple(
                f"{one}es" for one in (*_HISSING, *_SOUNDED))):  # fmt: skip
            forms.add(word[:-2])
    return tuple(sorted(forms - {word}))


def _swapped(word: str, pairs: tuple[tuple[str, str], ...], least: int) -> list[str]:
    """`word` with each ending of `pairs` it has put into the other number, either way, where at
    least `least` letters stand before it."""
    return [
        word[: len(word) - len(given)] + other
        for pair in pairs for given, other in (pair, pair[::-1])
        if word.endswith(given) and len(word) - len(given) >= least
    ]  # fmt: skip


__all__ = ["other_number"]
