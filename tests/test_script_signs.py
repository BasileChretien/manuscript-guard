"""Names and units written with pandoc's subscript and superscript signs, as G2 reads them.

`HbA~1c~` is how pandoc is told to print a subscript, and `kg/m^2^` a superscript. G2 cut
`CO~2~` to the atom `CO~2`, which no term matched: `HbA1c` is a built-in term and `HbA~1c~`
was an unbound number, a declared `CO2` did not cover `CO~2~`, and every square metre
written `m^2^` was reported where `m²` never was. An author had to declare `CO~2`, with
the sign in it, or type the character.

A name is now matched against the terms with its signs taken out, and an exponent on a
unit is read as the superscript character is: as typography. A number is still a number:
`10^6^` is reported, and so is one typed between the signs.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from manuscript_guard.classify import UNCLASSIFIED, Classifier
from manuscript_guard.cli import main
from manuscript_guard.text.masking import mask
from manuscript_guard.text.tokens import Atom, find_atoms

N = chr(10)


def atoms(text: str) -> list[str]:
    return [atom.text for atom in find_atoms(text, mask(text))]


def unbound(text: str, terms: tuple[str, ...] = ()) -> list[str]:
    """The atoms of `text` that nothing classifies, with `terms` declared by the project."""
    classifier = Classifier.load(extra_terms=terms)
    return [
        atom.text
        for atom in find_atoms(text, mask(text))
        if classifier.classify(atom).kind == UNCLASSIFIED
    ]


# ------------------------------------------------------------------------------------- names

#: A name with a subscript or a superscript, and the terms the project declares.
NAMES = {
    "a built-in name": ("HbA~1c~ was measured at baseline.", ()),
    "three more": ("PaCO~2~ and SpO~2~ fell, and FEV~1~ with them.", ()),
    "a built-in name with a superscript after it": ("CD4^+^ cells were counted.", ()),
    "a declared name": ("End-tidal CO~2~ was recorded.", ("CO2",)),
    "a declared name, in brackets and before a comma": (
        "Nitrous oxide (N~2~O), CO~2~, and air.",
        ("N2O", "CO2"),
    ),
    "a declared name with a slash in its subscript": (
        "A half-life t~1/2~ was estimated.",
        ("t1/2",),
    ),
    "a declared ion": ("Ca^2+^ was measured.", ("Ca2+",)),
    "a declared isotope": ("^99m^Tc was the tracer.", ("99mTc",)),
    "a name declared with its sign, as it had to be": (
        "End-tidal CO~2~ was recorded.",
        ("CO~2",),
    ),
    "a name declared without signs and written without": (
        "End-tidal CO2 was recorded.",
        ("CO2",),
    ),
    "two built-in names with a slash between": ("A PaO~2~/FiO~2~ ratio was taken.", ()),
    "a built-in name before a slash, a sign, a hyphen": (
        "FEV~1~/FVC, SpO~2~% and HbA~1c~-guided care.",
        (),
    ),
    "a built-in name in emphasis and in brackets": ("**HbA~1c~** (*HbA~1c~*) was used.", ()),
    "a symbol with a subscript that is a term": ("Vitamin B~12~ was given.", ()),
    # An isotope's mass stands in a superscript before its element's letter, and is part of
    # the name: it is declared by its mass and its element.
    "isotopes, declared": (
        "Uptake of ^18^F-FDG was measured, with ^131^I and ^14^C as tracers.",
        ("18F", "131I", "14C"),
    ),
    "anions, declared": (
        "Neither sulfate (SO~4~^2-^) nor phosphate (PO~4~^3-^) was reported.",
        ("SO42-", "PO43-"),
    ),
    "a symbol with a subscript and an exponent, declared": (
        "An adjusted R~adj~^2^ and an effect size η~p~^2^ were not reported.",
        ("Radj2", "ηp2"),
    ),
    "a unit with an exponent on a longer word, declared": (
        "A rate in year^-1^ and in mmHg^-1^.",
        ("year-1", "mmHg-1"),
    ),
    "an isotope with its mass after the element, declared": (
        "Labelled with I^131^ or F^18^-FDG.",
        ("I131", "F18"),
    ),
    # Two names with nothing between: the second opens where the first ends, in either
    # order of the terms. `fio2` comes before `pao2`.
    "two built-in names with nothing between, the first by its letters first": (
        "A ratio FiO~2~PaO~2~ was taken.",
        (),
    ),
    "two built-in names with nothing between, the second by its letters first": (
        "A ratio PaO~2~FiO~2~ was taken.",
        (),
    ),
    # A capital after a lower-case letter opens a name: a prefix in lower case before it.
    "a declared name after a lower-case prefix": ("An EtCO~2~ and a pCO~2~ reading.", ("CO2",)),
    "a declared name inside a longer word, at its capital": ("A preCO~2~ reading.", ("CO2",)),
    "a term twice with a sign between": ("A ratio H~2~/H~2~ and B~12~-B~12~.", ()),
    "a term twice with nothing between": ("A dimer H~2~H~2~ was seen.", ()),
}


@pytest.mark.parametrize("case", list(NAMES))
def test_a_name_is_matched_against_the_terms_with_its_signs_taken_out(case: str) -> None:
    text, terms = NAMES[case]
    assert unbound(text, terms) == []


#: A name nobody declared, and a number beside a name: each is still reported.
NOT_NAMES = {
    "a name that is not declared": ("End-tidal CO~2~ was recorded.", (), ["CO~2"]),
    "another": ("Nitrous oxide, N~2~O, was given.", ("CO2",), ["N~2~O"]),
    "a number after a declared name": ("A CO~2~7.2 reading.", ("CO2",), ["CO~2~7.2"]),
    "a number after a built-in name": ("An HbA~1c~7.2 reading.", (), ["HbA~1c~7.2"]),
    "a number with a subscript": ("There were 412~patients~ in all.", (), ["412~patients"]),
    "a number with a unit in a subscript": ("A dose of 5~mg~ was given.", (), ["5~mg"]),
    "a number between the signs": ("There were ^412^ patients.", (), ["^412^"]),
    "a range written with a tilde": ("Between 5~10 mg were given.", (), ["5~10"]),
    # A tilde nothing closes is no subscript, and pandoc prints it: it stands for "about"
    # or for a range. With every sign taken out, the number after it joined the letters
    # before it, and `pH~2` was `ph2`, which holds the built-in term `h2`.
    "a number after a tilde, and a word a term ends": (
        "An effect of about HR~2 at pH~2 was sought.",
        (),
        ["HR~2", "pH~2"],
    ),
    "the same in brackets": ("A median of 3 (IQR~2) and an OR~2.", (), ["3", "IQR~2", "OR~2"]),
    "a deviation": ("With an SD~3 overall.", (), ["SD~3"]),
    "a fold change and a share": (
        "Reporting increased~2-fold, to around~3% of reports.",
        (),
        ["increased~2-fold", "around~3%"],
    ),
    "the upper end of a range": (
        "From 1 week~2 weeks and 1 h~2 h.",
        (),
        ["1", "week~2", "1", "h~2"],
    ),
    "a letter and a number that make a term": (
        "The slope was b~1 with d~2 and k~2 clusters.",
        (),
        ["b~1", "d~2", "k~2"],
    ),
    "a declared name whose tilde nothing closes": ("A CO~2 reading.", ("CO2",), ["CO~2"]),
    # A closed sign is one, and a term still has to open a word: the 1 of `risk^1^` is a
    # citation's number, and `risk1` holds the term `k1`.
    "a citation's number after a word a term ends": (
        "As for risk^1^, cancer^2^ and death^1^ before.",
        (),
        ["risk^1^", "cancer^2^", "death^1^"],
    ),
    "the same after a drug's name": (
        "With nivolumab^6^ or pembrolizumab^12^.",
        (),
        ["nivolumab^6^", "pembrolizumab^12^"],
    ),
    "a subscript after a word a term ends": ("At week~2~ and month~2~.", (), ["week~2", "month~2"]),
    "a citation's number after a name with a subscript": (
        "End-tidal CO~2~^3^ was recorded.",
        ("CO2",),
        ["CO~2~^3^"],
    ),
    "a declared name inside a longer word, in lower case": (
        "A preco~2~ reading.",
        ("CO2",),
        ["preco~2"],
    ),
}


@pytest.mark.parametrize("case", list(NOT_NAMES))
def test_what_no_term_covers_is_still_reported(case: str) -> None:
    text, terms, reported = NOT_NAMES[case]
    assert unbound(text, terms) == reported


#: Pinned, and in DESIGN.md's Known gaps: read as names, and none. Digits in a superscript
#: after a word that is the whole of a term's letters make the term, so a citation's
#: number typed there passes. Leaving digits alone in a superscript in their signs was
#: tried, and it took declared names with it: an anion, `SO~4~^2-^` as `SO42-`, and a
#: symbol with a subscript and an exponent, `R~adj~^2^` as `Radj2`.
LIMITS = [
    "In hepatitis B^12^, in CD^19^ cells and in BRCA^1^ carriers.",
    "A PaCO^2^ and a log^10^ scale.",
    "A value ^b^12 was given.",
    "A lag of h~2/d~3 was seen.",
]


@pytest.mark.parametrize("text", LIMITS)
def test_what_is_read_as_a_name_and_is_none(text: str) -> None:
    assert unbound(text) == []


def test_a_name_matched_without_its_signs_is_counted_as_the_projects_own() -> None:
    """A run says how much of its clean bill it owes to the project's own allowlist, and a
    name matched with its signs taken out is on that list like any other."""
    classifier = Classifier.load(extra_terms=("CO2",))
    text = "End-tidal CO~2~ was recorded."
    [atom] = find_atoms(text, mask(text))

    verdict = classifier.classify(atom)

    assert verdict.kind == "term"
    assert classifier.is_project_exemption(verdict)


def test_a_declared_name_that_holds_a_comma_is_counted_as_the_projects_own() -> None:
    """The hint for `IL~1,2~` says `terms: ["IL1,2"]`. What the verdict used was told from
    a list joined by commas, so that name was a term and was counted for nobody."""
    classifier = Classifier.load(extra_terms=("IL1,2", "1,3-BDG"))
    for text in ("Then IL~1,2~ rose.", "Then 1,3-BDG rose."):
        [atom] = find_atoms(text, mask(text))
        verdict = classifier.classify(atom)
        assert verdict.kind == "term", text
        assert classifier.is_project_exemption(verdict), text


# ------------------------------------------------------------------------------------- units

#: An exponent on a unit, or on the letter of a statistic: no number, as `m²` is none.
EXPONENTS = [
    "A body mass index in kg/m^2^, as usual.",
    "In (kg/m^2^).",
    "Cells per mm^3^ were counted.",
    "A rate in s^-1^ was fitted.",
    "Given in mg·kg^-1^·day^-1^.",
    "Per µL^-1^ of blood.",
    "In mol^-1^ and in mL^+1^.",
    "The fit was good (R^2^ and I^2^).",
    "A χ^2^ test was used.",
    "An area in m^2^.",
    # A statistic's letter in italics, as journals set it.
    "A fit of *R*^2^ and heterogeneity of *I*^2^.",
    "With _R_^2^ and **R**^2^ and *χ*^2^.",
    "With a minus sign of its own, s^−1^.",
]


@pytest.mark.parametrize("text", EXPONENTS)
def test_an_exponent_on_a_unit_is_no_number(text: str) -> None:
    assert atoms(text) == []


def test_it_is_read_as_the_superscript_character_is() -> None:
    assert atoms("In kg/m², as usual.") == atoms("In kg/m^2^, as usual.") == []


#: What is still a number: a power of ten, an exponent that is no single digit, one on a
#: word, one that is not closed, and the number beside the unit.
NUMBERS = {
    "a power of ten": ("A count of 10^6^ cells.", ["10^6^"]),
    "a power of ten with a sign": ("About 1.5 × 10^-3^ of them.", ["1.5", "10^-3^"]),
    "a number of two digits on a unit": ("An area of m^25^.", ["m^25^"]),
    "a number of three digits on a letter": ("Of n^412^ patients.", ["n^412^"]),
    "a citation's number typed after a word": ("As shown^2^ before.", ["shown^2^"]),
    "the same in two digits": ("As shown^12^ before.", ["shown^12^"]),
    "an exponent on a word of four letters": ("A rate in year^-1^.", ["year^-1^"]),
    "an exponent that is not closed": ("An area in m^2 was given.", ["m^2"]),
    "a digit and a sign in the wrong order": ("A charge of Ca^2+^.", ["Ca^2+^"]),
    "the number before the unit": ("Over 30 kg/m^2^ was an exclusion.", ["30"]),
    "a number hard against the unit": ("Over 30kg/m^2^ was an exclusion.", ["30kg/m^2^"]),
    "a value after the statistic": ("With R^2^=0.85 overall.", ["R^2^=0.85"]),
}


@pytest.mark.parametrize("case", list(NUMBERS))
def test_a_number_written_with_the_signs_is_still_one(case: str) -> None:
    text, found = NUMBERS[case]
    assert atoms(text) == found
    assert unbound(text) == found


def test_the_terms_come_in_one_order_on_every_run() -> None:
    """Terms of one length came in the order of a set, which changes from one run to the
    next, and a term directly after another counts only where that one was taken out
    before it: `PaO~2~FiO~2~` was two terms on one run and an unbound number on the next.
    The order is fixed, longest first and then by their letters."""
    from manuscript_guard.classify import _names_covering

    loaded = Classifier.load(extra_terms=("CO2", "N2O")).terms
    assert list(loaded) == sorted(loaded, key=lambda term: (-len(term), term))

    # Two names with nothing between are two names, in whichever order the terms come:
    # the second counts where the first ends.
    unraised = frozenset[int]()
    assert _names_covering("pao2fio2", unraised, ("pao2", "fio2")) == ["pao2", "fio2"]
    assert _names_covering("pao2fio2", unraised, ("fio2", "pao2")) == ["fio2", "pao2"]
    assert _names_covering("frisk1", unraised, ("k1", "risk")) is None, "terms inside a word"

    # The order settles an atom with no sign in it as well, where two terms of one length
    # overlap in it: each of these was a term on one run and an unbound number on the next.
    assert unbound("It was read on April-1 again.") == ["April-1"], "`apri` before `il-1`"
    assert unbound("One case of MERS-COVID-19 was seen.") == [], "`covid-19` before `mers-cov`"


def test_a_term_counts_where_it_opens_a_word_in_the_atom_as_written() -> None:
    """With `il-12` among the terms, "April-12" was a term, found inside the word."""
    from manuscript_guard.classify import _terms_covering

    assert _terms_covering("april-12", ("il-12",)) is None
    assert _terms_covering("brazil-3", ("il-3",)) is None
    assert _terms_covering("il-4/il-13", ("il-13", "il-4")) == ["il-13", "il-4"]
    assert _terms_covering("anti-il-6", ("il-6",)) == ["il-6"]
    assert _terms_covering("cd4+cd8+", ("cd4", "cd8")) == ["cd4", "cd8"]
    assert _terms_covering("pao2fio2", ("pao2", "fio2")) == ["pao2", "fio2"]


def test_a_term_after_a_lower_case_prefix_counts_from_its_capital() -> None:
    """Held to a word's start, "sIL-2R", "rhIL-2", "sPD-L1", "ppFEV1", and with CO2
    declared "pCO2" and "EtCO2", were numbers, where main had them as terms. A term counts
    where its first letter, as written, is a capital after a lower-case letter; "April-12"
    has no such boundary, and stays a number. After a capital a term counts as well, so
    "BRAZIL-3", written in capitals, is read as "CCR2" is (Known gaps)."""
    from manuscript_guard.classify import _terms_covering

    assert _terms_covering("sIL-2R", ("il-2",)) == ["il-2"]
    assert _terms_covering("rhIL-2", ("il-2",)) == ["il-2"]
    assert _terms_covering("sPD-L1", ("pd-l1",)) == ["pd-l1"]
    assert _terms_covering("ppFEV1", ("fev1",)) == ["fev1"]
    assert _terms_covering("pCO2", ("co2",)) == ["co2"]
    assert _terms_covering("EtCO2", ("co2",)) == ["co2"]
    assert _terms_covering("April-12", ("il-12",)) is None
    assert _terms_covering("BRAZIL-3", ("il-3",)) == ["il-3"]
    assert _terms_covering("sil-2r", ("il-2",)) is None
    assert _terms_covering("Until-15", ("il-15",)) is None


def test_a_term_after_a_capital_counts() -> None:
    """Held to a word's start, a capital after a lower-case letter or another term, a
    shipped term after a capital was a number, where main had it as a term: "CD3+",
    "Th1/Th2", "CCR2", "TNFR2", "FGFR2" and "HLA-DRB1" were reported in an immunology
    paper. A lower-case letter after a lower-case one, and anything after a digit, opens
    no term still."""
    from manuscript_guard.classify import _terms_covering

    assert _terms_covering("CD3+", ("d3",)) == ["d3"]
    assert _terms_covering("Th1/Th2", ("h1", "h2")) == ["h1", "h2"]
    assert _terms_covering("CCR2", ("r2",)) == ["r2"]
    assert _terms_covering("HLA-DRB1", ("b1",)) == ["b1"]
    assert _terms_covering("frisk1", ("k1",)) is None
    assert _terms_covering("Brazil-3", ("il-3",)) is None
    assert _terms_covering("2d3", ("d3",)) is None
    assert unbound("CD3+ T cells, a Th1/Th2 ratio, CCR2, TNFR2, FGFR2 and HLA-DRB1.") == []


def test_two_terms_with_nothing_between_count_in_either_order() -> None:
    """A term directly after another counted only where the other came first among the
    terms: "PaO2FiO2" and "CD8CD4", terms on main, were numbers."""
    from manuscript_guard.classify import _terms_covering

    assert _terms_covering("PaO2FiO2", ("fio2", "pao2")) == ["fio2", "pao2"]
    assert _terms_covering("PaO2FiO2", ("pao2", "fio2")) == ["pao2", "fio2"]
    assert _terms_covering("CD8CD4", ("cd4", "cd8")) == ["cd4", "cd8"]
    assert _terms_covering("MERS-COVID-19", ("covid-19", "mers-cov")) == ["covid-19"]
    assert _terms_covering("MERS-COVID-19", ("mers-cov", "covid-19")) == ["covid-19"]


def test_a_term_counts_directly_after_one_with_no_digit() -> None:
    """A known gap (DESIGN.md, Known gaps, "A term counts directly after any other"): with
    MeSH among the shipped terms, "meshd2" is `mesh` and `d2`, the second counting where the
    first ends, though `mesh` holds no digit; and "MESHD2" is `d2` after a capital in any
    case, as "CCR2" is `r2`."""
    from manuscript_guard.classify import _terms_covering

    assert {"mesh", "d2", "r2"} <= set(Classifier.load().terms)
    assert _terms_covering("meshd2", ("mesh", "d2")) == ["mesh", "d2"]
    assert _terms_covering("MESHD2", ("d2",)) == ["d2"]
    assert _terms_covering("CCR2", ("r2",)) == ["r2"]
    # The other side: after a word that is no term, `d2` opens nothing.
    assert _terms_covering("freshd2", ("mesh", "d2")) is None
    assert unbound("The meshd2, MESHD2 and freshd2 terms.") == ["freshd2"]


def _atom_of(text: str, word: str) -> Atom:
    """The atom `word` of `text`, built over its span as the tokenizer builds one."""
    start = text.index(word)
    return Atom(word, start, start + len(word), 1, start + 1, 0, len(text), source=text)


def test_a_superscript_after_a_capital_inside_a_word_makes_no_term() -> None:
    """A term opened at a capital after a lower-case letter in the name read without its
    signs too, so a citation's number typed after such a word joined the capital: "pH^2^"
    was `h2`, "IgM^1^" `m1`, "PharmD^2^" `d2` and "ApoB^12^" `b12`, where main reported the
    number. A term holding a superscript's place counts only where it opens a word."""
    classifier = Classifier.load()
    text = "A lower pH^2^ and raised IgM^1^."
    # The tokenizer reads one digit after a short word as an exponent; the classifier is
    # asked of them all the same, as a caller with its own atoms would ask.
    for word in ("pH^2^", "IgM^1^"):
        assert classifier.classify(_atom_of(text, word)).kind == UNCLASSIFIED, word
    for word in ("IgM^3^", "IgD^2^", "PhD^3^", "dB^1^"):
        assert classifier.classify(_atom_of(f"In {word} here.", word)).kind == UNCLASSIFIED

    # Where the tokenizer finds the atom, G2 reports it.
    for written in ("Jane Roe, PharmD^2^, wrote it.", "Raised ApoB^12^ and dB^12^ again."):
        assert unbound(written) == [w for w in atoms(written) if "^" in w], written
        assert unbound(written), written

    # What opens a word, and a subscript, are names still.
    assert unbound("Treated with I^131^ alone.", ("I131",)) == []
    assert unbound("A raised pCO~2~ and EtCO~2~ were seen.", ("CO2",)) == []
    assert unbound("A raised pCO2 and EtCO2 were seen.", ("CO2",)) == []
    assert unbound("Soluble sIL-2R, rhIL-2, sPD-L1 and ppFEV1 fell.") == []
    assert unbound("In April-12 and Brazil-3 alike.") == ["April-12", "Brazil-3"]


def test_a_subscript_after_a_capital_makes_no_term() -> None:
    """A term holding a subscript's place counted wherever any term does, after a capital
    among them, so an index set below the line after an abbreviation was a name: "HR~2~"
    and "OR~2~" read as `r2` and their numbers went unchecked. Such a term counts where a
    word opens, where a capital follows a lower-case letter, or directly after another
    term."""
    from manuscript_guard.classify import _names_covering

    assert unbound("An HR~2~ and an OR~2~ were sought.") == ["HR~2", "OR~2"]
    assert _names_covering("HR2", frozenset(), ("r2",)) == ["r2"], "typed, it is CCR2's"
    assert _names_covering("HR2", frozenset(), ("r2",), sunk=frozenset({2})) is None
    # A subscript is part of the name it is typed in.
    assert unbound("A raised pCO~2~, EtCO~2~, CO~2~ and pO~2~.", ("CO2", "O2")) == []
    assert unbound("HbA~1c~, ppFEV~1~, FEV~1~ and PaO~2~FiO~2~ fell.") == []
    assert _names_covering("pao2fio2", frozenset(), ("pao2", "fio2"),
                           sunk=frozenset({3, 7})) == ["pao2", "fio2"]  # fmt: skip


def test_a_declared_term_with_a_subscript_after_capitals_is_a_name() -> None:
    """Held to a word's start or a capital after a lower-case letter, a declared term with a
    subscript lost the names that put capitals before it: with CO2 declared, "ETCO~2~",
    "PCO~2~" and "VCO~2~" each gave an unbound 2. A term the project declares counts after
    capitals that open its word; a built-in term does not, nor a declared one after a
    capital in a word with a lower-case letter before it."""
    from manuscript_guard.classify import _names_covering

    assert unbound("ETCO~2~, PCO~2~, VCO~2~ and P~ET~CO~2~ rose.", ("CO2",)) == []
    assert unbound("A VO~2~ max and a DO~2~ fell.", ("O2",)) == []
    # Built in, `r2` is no name after a capital.
    assert unbound("An HR~2~ and an OR~2~ were sought.", ("CO2",)) == ["HR~2", "OR~2"]
    sunk = frozenset({2})
    assert _names_covering("HR2", frozenset(), ("r2",), sunk=sunk) is None
    assert _names_covering("HR2", frozenset(), ("r2",), sunk=sunk, declared=frozenset({"r2"}))
    assert _names_covering("aBR2", frozenset(), ("r2",), sunk=frozenset({3}),
                           declared=frozenset({"r2"})) is None  # fmt: skip


def test_declaring_r2_makes_a_ratio_with_a_subscript_a_term() -> None:
    """A known gap (DESIGN.md, Known gaps, "Left by round 2 of #452"): declaring R2 makes
    "HR~2~" and "OR~2~" terms, as on main, where with `r2` built in alone their numbers are
    reported."""
    text = "An HR~2~ and an OR~2~ were sought."
    assert unbound(text) == ["HR~2", "OR~2"]
    assert unbound(text, ("R2",)) == []


#: What the child process of the test below runs: the atoms of its first argument that
#: nothing classifies, with a term of one space declared, as `unbound` gives them.
READ_WITH_A_SPACE_DECLARED = N.join(
    [
        "import json, sys",
        "from manuscript_guard.classify import UNCLASSIFIED, Classifier",
        "from manuscript_guard.text.masking import mask",
        "from manuscript_guard.text.tokens import find_atoms",
        "text = sys.argv[1]",
        'classifier = Classifier.load(extra_terms=(" ",))',
        "atoms = find_atoms(text, mask(text))",
        "loose = [atom.text for atom in atoms if classifier.classify(atom).kind == UNCLASSIFIED]",
        "print(json.dumps(loose))",
    ]
)
#: How long that process is given. It needs under a second, most of it to start,
#: and took sixteen with twice as many busy processes as the machine has cores.
CHILD_SECONDS = 120


def test_a_declared_term_of_one_space_does_not_stop_the_check() -> None:
    """Gone through again for as long as a term was taken out, the terms were gone through
    for ever where one of them was a space: it was taken out of the space the last one
    left, and the text stayed as it was.

    The sentence is read in a process of its own, which is stopped at the limit, so a loop
    that does not end fails this test and leaves nothing running. Read in a thread, it
    went on beside every test after this one until the session ended, and this file took
    four times as long."""
    import os
    import subprocess
    import sys

    import manuscript_guard

    sentence = "Hydrogen peroxide (H~2~O~2~) was not reported."
    # The source this session tests, wherever it was found: a worktree's, not an installed one.
    source = str(Path(manuscript_guard.__file__).resolve().parent.parent)
    path = os.pathsep.join(filter(None, [source, os.environ.get("PYTHONPATH")]))
    try:
        read = subprocess.run(
            [sys.executable, "-c", READ_WITH_A_SPACE_DECLARED, sentence],
            capture_output=True,
            env={**os.environ, "PYTHONPATH": path},
            timeout=CHILD_SECONDS,
        )
    except subprocess.TimeoutExpired:
        pytest.fail(f"the terms were still being gone through after {CHILD_SECONDS} s")

    assert read.returncode == 0, read.stderr.decode("utf-8", errors="replace")
    assert json.loads(read.stdout) == ["H~2~O~2"]


def test_a_long_atom_of_names_takes_time_in_proportion(assert_linear) -> None:
    """A term that opens a word many times in one atom was taken out one occurrence at a
    time, each making the text anew: 800,000 characters of `h~2~/` took seven seconds.

    The function is timed alone first, and from a text long enough that the square shows
    at the first size. Through the tokenizer and the classifier, whose own time is in
    proportion, and from a short text, the old function read under the bound on a busy
    machine: this test passed against it six runs of seven. Those timings stay, after the
    others, for the rest of the way a name with its signs goes: with them gone, a square
    in the taking out of the signs passed every test."""
    from manuscript_guard.classify import _names_covering

    classifier = Classifier.load()

    def judged(text: str) -> list[str]:
        return [classifier.classify(atom).kind for atom in find_atoms(text, mask(text))]

    def covered(text: str) -> list[str] | None:
        return _names_covering(text, frozenset(), classifier.terms)

    def raised(text: str) -> list[str] | None:
        return _names_covering(text, frozenset(range(1, len(text), 3)), classifier.terms)

    assert covered("h2/" * 50) == covered("h2" * 50) == ["h2"]
    assert covered("pao2/fio2/" * 50) == ["fio2", "pao2"]
    assert_linear(lambda n: "h2/" * n, covered, 16_000, "one term many times in an atom")
    assert_linear(lambda n: "pao2/fio2/" * n, covered, 4_000, "two terms many times in an atom")
    # With nothing between, each stands directly after the one before.
    assert_linear(lambda n: "h2" * n, covered, 16_000, "one term many times, nothing between")
    # Two terms by turns with nothing between are two names each time. Gone through again
    # for as long as one was taken out, the terms took the square of this one: from a small
    # size, where that fails in seconds.
    assert_linear(lambda n: "h2d3" * n, covered, 100, "two terms by turns, nothing between")
    # And with every digit a superscript's, which a term holds only where a word opens.
    assert raised("h2/" * 50) == ["h2"]
    assert_linear(lambda n: "h2/" * n, raised, 16_000, "one term many times, raised")

    # The same three names as they are typed, through the tokenizer and the classifier.
    assert judged("h~2~/" * 50) == judged("PaO~2~/FiO~2~/" * 50) == judged("h~2~" * 50) == ["term"]
    assert_linear(lambda n: "h~2~/" * n, judged, 2000, "one name with its signs, many times")
    assert_linear(
        lambda n: "PaO~2~/FiO~2~/" * n, judged, 1000, "two names with their signs, many times"
    )
    assert_linear(lambda n: "h~2~" * n, judged, 2000, "one name with its signs, nothing between")


def test_many_exponents_on_one_line_take_time_in_proportion(assert_linear) -> None:
    assert_linear(lambda n: "kg/m^2^ " * n, atoms, 2000, "exponents on units")
    assert_linear(lambda n: "m^2" * n + " 1", atoms, 2000, "carets that close nothing")


# ----------------------------------------------------------------------- through `check`


def checked(project: Path, capsys) -> tuple[int, list[dict]]:
    """`check --json`: its exit code and the findings of an unbound number."""
    capsys.readouterr()
    code = main(["check", str(project), "--json"])
    report = json.loads(capsys.readouterr().out)
    return code, [f for f in report["findings"] if f["code"] == "unclassified-number"]


def set_title(project: Path, title: str, *more: str) -> None:
    paper = project / "paper.yaml"
    lines = paper.read_bytes().decode("utf-8").split(N)
    [at] = [index for index, line in enumerate(lines) if line.startswith("title:")]
    lines[at] = "title: " + json.dumps(title)
    paper.write_bytes(N.join([*lines, *more]).encode("utf-8"))


def add_to_results(project: Path, sentence: str) -> None:
    source = project / "manuscript" / "main.md"
    text = source.read_bytes().decode("utf-8")
    held = "The database contained {{results.cohort.n_reports}} reports, of which"
    assert text.count(held) == 1
    source.write_bytes(text.replace(held, sentence + N + N + held).encode("utf-8"))


TITLE = "Hepatic injury, HbA~1c~ and end-tidal CO~2~ by body mass index in kg/m^2^"
SENTENCE = (
    "Neither HbA~1c~ nor PaCO~2~ was reported, nor end-tidal CO~2~, nor a body mass index "
    "in kg/m^2^."
)


def test_the_example_with_such_names_in_its_title_and_its_text_passes_check(
    project: Path, capsys
) -> None:
    """`HbA1c` and `PaCO2` are built in, `CO2` is declared, and `m^2^` is `m²`."""
    paper = project / "paper.yaml"
    written = paper.read_bytes().decode("utf-8")
    assert written.count(N + "terms:" + N) == 1
    declared = written.replace(N + "terms:" + N, N + "terms:" + N + "  - CO2" + N)
    paper.write_bytes(declared.encode("utf-8"))
    set_title(project, TITLE)
    add_to_results(project, SENTENCE)

    code, loose = checked(project, capsys)

    assert loose == []
    assert code == 0


def test_an_undeclared_name_is_reported_and_the_hint_says_how_to_declare_it(
    project: Path, capsys
) -> None:
    set_title(project, TITLE)
    add_to_results(project, SENTENCE)

    code, loose = checked(project, capsys)

    assert code == 1
    in_text, in_title = sorted(loose, key=lambda finding: finding["path"])
    assert in_text["message"] == "'CO~2' is not bound to any source"
    assert Path(in_text["path"]).name == "main.md"
    assert in_title["message"] == "'CO~2' in paper.yaml `title` is not bound to any source"
    for finding in (in_text, in_title):
        assert "`terms: [CO2]`" in finding["hint"], finding["hint"]
        assert "without its subscript and superscript signs" in finding["hint"]


#: A sentence with one unbound atom, and the name its hint says to declare; None where the
#: hint says nothing of terms. That is a count, a name with no sign in it, which is
#: declared as it is written, and an atom with a number beside its name or after a sign
#: nothing closes: told how to declare it, an author would have exempted the number.
DECLARED_AS = {
    "End-tidal CO~2~ was recorded.": "`terms: [CO2]`",
    "Nitrous oxide, N~2~O, was given.": "`terms: [N2O]`",
    "A half-life t~1/2~ was estimated.": "`terms: [t1/2]`",
    "A level of Ca^2+^ was measured.": "`terms: [Ca2+]`",
    "Then IL~1,2~ rose.": '`terms: ["IL1,2"]`',
    "A ratio A~1:2~ was used.": '`terms: ["A1:2"]`',
    "There were 412~patients~ in all.": None,
    "There were ^412^ patients.": None,
    "A dose of 5~mg~ was given.": None,
    "A tracer, SF6, was used.": None,
    "A count of 10^6^ cells.": None,
    "With R^2^=0.85 overall.": None,
    "An HbA~1c~7.2 reading.": None,
    "Of n~412 patients.": None,
    "As shown^12^ before.": None,
    "A rate in year^-1^.": None,
    "Dissolution at pH~2 was tested.": None,
    "In hepatitis B^12^ it rose.": None,
    "Uptake of ^68^Ga-DOTATATE was measured.": None,
    "An adjusted R~adj~^2^ was not reported.": "`terms: [Radj2]`",
    "Sulfate, SO~4~^2-^, was not measured.": "`terms: [SO42-]`",
    # A limit: the same shape with a citation's number is told the same.
    "End-tidal CO~2~^3^ was recorded.": "`terms: [CO23]`",
}


@pytest.mark.parametrize("sentence", list(DECLARED_AS))
def test_how_a_name_with_the_signs_is_told_to_be_declared(sentence: str) -> None:
    from manuscript_guard.gates.numbers_said import _how_to_declare

    [atom] = find_atoms(sentence, mask(sentence))
    said = _how_to_declare(atom)
    name = DECLARED_AS[sentence]
    if name is None:
        assert said == ""
    else:
        assert name in said
        assert said.endswith("; otherwise ")


def test_the_hint_of_a_duration_is_still_the_one_about_a_design_parameter() -> None:
    """`week~12` beside "follow-up" was told how to declare a term, where it had been told
    that a follow-up window is a design parameter."""
    from manuscript_guard.gates.numbers_said import _hint_for

    sentence = "A follow-up of week~12 was planned."
    [atom] = find_atoms(sentence, mask(sentence))

    assert "design parameter" in _hint_for(atom)
    assert "terms:" not in _hint_for(atom)


def test_a_string_value_with_a_number_after_a_tilde_is_still_refused() -> None:
    """The emitter judges a string value with the same classifier."""
    from manuscript_guard.contracts.values import DisplayError, check_string_value

    with pytest.raises(DisplayError):
        check_string_value("buffer", "a buffer at pH~2", label=False)


def test_a_number_after_a_tilde_is_reported_by_check(project: Path, capsys) -> None:
    """`The study could detect an effect of about HR~2, and dissolution was tested at
    pH~2.` passed `check` and the build with the first version of this change, and the
    document printed both."""
    add_to_results(
        project,
        "The study could detect an effect of about HR~2, and dissolution was tested at pH~2.",
    )

    code, loose = checked(project, capsys)

    assert code == 1
    assert [finding["message"].split()[0] for finding in loose] == ["'HR~2'", "'pH~2'"]


def test_the_hint_for_a_number_with_the_signs_says_nothing_of_terms(
    project: Path, capsys
) -> None:
    """`412~patients~` is no name: told to declare it, an author would have exempted a
    count."""
    add_to_results(project, "There were 412~patients~ in all, and ^412^ again.")

    _code, loose = checked(project, capsys)

    assert [finding["message"].split()[0] for finding in loose] == ["'412~patients'", "'^412^'"]
    assert all("terms:" not in finding["hint"] for finding in loose)
