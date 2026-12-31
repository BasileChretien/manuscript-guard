"""Names with a digit in them, which the audit of numbers against outputs lists apart (#887).

`GPT-4`, `ResNet50` and `TREM2` name a thing, and no output holds them. A letter first does
not say so by itself: `n=412`, `beta2.5` and a PDF's "≤8" printed as `B8` start with one, and
are values. So a name is one of four exact shapes, each counted on real papers with no value
among what it took, or a token the reader names with `--known`, exactly as printed: a
letter first (Basile, 2026-11-30), or one over a variable, `1/G` (Basile, 2026-12-02). A name
is still compared with the outputs; not found there, it is listed apart from the findings and
`--strict` does not count it. `check` is not changed: there an author lists a name under
`terms:` in paper.yaml.
"""

from __future__ import annotations

import re
from collections.abc import Iterable


def _words(listed: str) -> frozenset[str]:
    return frozenset(listed.split())


#: A hyphen is a hyphen, never a dash or a minus sign, which a value's range or sign may be.
_HYPHENS = str.maketrans({"\N{HYPHEN}": "-", "\N{NON-BREAKING HYPHEN}": "-"})
_POSSESSIVE = re.compile("['\N{RIGHT SINGLE QUOTATION MARK}]s$")

#: Two or more capitals, a hyphen and a whole number: "GPT-4", "ZSM-5", "BMS-754807".
_HYPHENATED = re.compile(r"(?P<letters>[A-Z]{2,10})-[0-9]{1,10}")
#: A capital inside the word, after a small letter, and a whole number: "LLaMA-2",
#: "ResNet50", "MgCl2".
_CAPITAL_INSIDE = re.compile(
    r"(?=[A-Za-z]{0,30}[a-z][A-Z])(?P<letters>[A-Za-z]{3,30})-?[0-9]{1,10}"
)
#: A code and words after it, "BM25-only". One capital and a digit may be a sign a PDF
#: printed as a letter, "B8-point" for "≤8-point", so of those only the F1 score is a name.
_WORD_AFTER = re.compile(
    r"(?P<letters>[A-Z]{2,10})[0-9]{1,10}-(?P<word>[a-z]{1,30})(?:-[a-z]{1,30}){0,4}"
    r"|F1-[Ss]cores?"
)
#: Two or more capitals and one digit, "TREM2"; with more digits the classifier takes it.
_ONE_DIGIT = re.compile(r"(?P<letters>[A-Z]{2,10})[0-9]")

#: One over a variable, "1/G", which holds no result: of more than one, "412/N", the number
#: may be a count, and of a unit, "1/day", a rate. A name to `--known` alone.
_ONE_OVER = re.compile(r"1/(?P<letters>[A-Za-z]{1,10})")

#: What a value is printed after. A space lost, "OR-2", "HR2" or "AGE-65" is the value typed
#: against its label: statistics, measures and scores, and words set in capitals.
LABELS = _words(
    """
    OR AOR ROR HR AHR SHR RR ARR IRR SMR SIR PR PRR RD ARD MD SMD WMD SD SE SEM CI CRI LCI UCI
    UCL LCL IQR IC EB DF NNT NNH AUC AUROC AUPRC ROC ICC AIC BIC DIC WAIC CFI TLI GFI RMSEA SRMR
    RMSE MAE MSE MAPE PPV NPV LR LRT VIF ANOVA MANOVA LOD CV GM GMR GMD GMT PV QALY DALY
    BMI GFR EGFR BP SBP DBP MAP LDL HDL TG CRP ESR WBC RBC HB HCT PLT INR ALT AST ALP LVEF FEV
    GCS NIHSS ECOG ASA NYHA VAS NRS MMSE MOCA APGAR APACHE SOFA
    MIN MAX MEAN MEDIAN MODE TOTAL SUM COUNT RATE RATIO RISK SCORE RANGE VALUE NUMBER NR
    AGE AGED AGES YEAR YEARS FY MONTH MONTHS WEEK WEEKS DAY DAYS HOUR HOURS TIME DATE
    JAN FEB MAR APR MAY JUN JUL AUG SEP SEPT OCT NOV DEC JANUARY FEBRUARY MARCH APRIL JUNE JULY
    AUGUST SEPTEMBER OCTOBER NOVEMBER DECEMBER
    MEN WOMEN MALE MALES FEMALE FEMALES PATIENTS CASES CONTROLS EVENTS DEATHS PARTICIPANTS
    SUBJECTS REPORTS COHORT COHORTS SAMPLE SAMPLES POPULATION PATIENT CASE CONTROL
    GROUP GROUPS ARM TABLE TABLES FIGURE FIGURES FIG FIGS PAGE PAGES
    TO BY FROM OF IN AT AND FOR WITH THAN VS UP DOWN OVER UNDER ABOUT ONLY WAS WERE IS ARE
    PLUS MINUS LESS MORE LEAST MOST ALL BOTH THE
    USD EUR GBP JPY
    """
)
#: Labels a capital stands inside of, as printed, alone or at a word's end, "meanIoU".
_MEASURED = tuple(_words(
    """
    eGFR mmHg kPa MPa GPa kHz MHz GHz LDLc HDLc hsCRP proBNP NTproBNP mIoU IoU mAP nDCG pCR
    tPSA fPSA cTnI cTnT hsTnT hsTnI
    """
))  # fmt: skip
#: The stems of measures whose own name ends in 2: "SaO2" is the name, and "SaO295" the value
#: 95 against it, a space lost.
_ENDS_IN_2 = tuple(_words("PaO PaCO SpO SaO SvO FiO PvO PtO EtCO pCO"))
#: What a number is counted in: "QZ2-fold" is a number, whatever stands before it.
_UNITS = _words(
    """
    mmol nmol umol pmol mol ng pg ug nm um ppm ppb kcal cal kj kb bp wk wks yr yrs
    person persons people
    fold folds point points year years month months week weeks day days hour hours hr hrs min
    mins minute minutes second seconds sec times time item items percent mg kg g ml l mm cm m
    km unit units degree degrees dose doses patient patients case cases
    """
)
#: What a rate is written per beside `_UNITS`, in its own case: "1/h", "1/s", "1/L", "1/mL".
_PER = _words("h s d L mL dL uL nL Gy Bq")
#: The words of one written with capitals inside: "ResNet" is "Res" and "Net".
_PARTS = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+")


def is_name(text: str, known: Iterable[str] = ()) -> bool:
    """Whether a number's `text`, as the audit reads it, is a name with a digit in it: one of
    the shapes above, or one of `known` exactly. `known` is the reader's, for what no shape
    can tell from a value: "e5", "Robust04", "top-50", "recall@5", "1/G"."""
    printed = text.translate(_HYPHENS)
    plain = _POSSESSIVE.sub("", printed)
    return is_known(text, known) or any(
        _named(shape.fullmatch(plain))
        for shape in (_HYPHENATED, _CAPITAL_INSIDE, _WORD_AFTER, _ONE_DIGIT)
    )


def is_known(text: str, known: Iterable[str]) -> bool:
    """Whether a number's `text` is one of `known` exactly, as printed or in the possessive."""
    printed = text.translate(_HYPHENS)
    plain = _POSSESSIVE.sub("", printed)
    named = {word.translate(_HYPHENS) for word in known}
    return _may_be_known(plain) and not named.isdisjoint((printed, plain))


def _may_be_known(plain: str) -> bool:
    """Whether the reader's word makes it a name: a letter first and no "=", or one over a
    variable, which no unit is (`_per_unit`)."""
    over = _ONE_OVER.fullmatch(plain)
    if over is not None:
        return not _per_unit(over["letters"])
    return plain[:1].isalpha() and "=" not in plain


def _per_unit(letters: str) -> bool:
    """Whether one over these letters is a rate: a unit of `_UNITS` or `_PER` in any case,
    "1/day", "1/Day", "1/KG", "1/h", "1/mL", "1/dl", "1/GY". A capital alone is a variable,
    "1/G" no gram and "1/H" no hour, but where `_PER` writes the unit so: "1/L", a litre."""
    if letters in _PER:
        return True
    if len(letters) == 1 and letters.isupper():
        return False
    return letters.lower() in _UNITS or letters.lower() in {unit.lower() for unit in _PER}


def _named(found: re.Match[str] | None) -> bool:
    if found is None:
        return False
    letters = found["letters"]
    if letters is None:
        return True  # "F1-score", the one name written out
    if letters.endswith(_ENDS_IN_2):
        return found[0] in {f"{stem}2" for stem in _ENDS_IN_2}
    unit = found.groupdict().get("word") in _UNITS
    return not (unit or letters.endswith(_MEASURED) or _labelled(letters))


def _labelled(letters: str) -> bool:
    """Whether the letters are a label, or end in one, "meanAge" and "totalOR"."""
    return _PARTS.findall(letters)[-1].upper() in LABELS
