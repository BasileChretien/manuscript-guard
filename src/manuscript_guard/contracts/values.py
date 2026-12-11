"""The one value type every source of numbers resolves to.

Results, the literature ledger and author attestations all produce `Value` objects in a
single namespace-qualified space, so the substitution engine and the classifier never need
to know where a number came from — only the reporting does.
"""

from __future__ import annotations

import math
import numbers
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from manuscript_guard.dates import display_problem, parse_iso

RESULTS = "results"
LITERATURE = "literature"
#: What the build writes from the project's records: the AI-use statement (`statement.py`).
STATEMENT = "statement"
ATTESTED = "attested"
#: What a date the analysis emits may be declared a date of, `dates="event"`: an event in the
#: world, the day a law took effect, and not the data (Drug_Japan D38). G2 warns of a date of
#: the data emitted as a string, and not of one so declared.
EVENT = "event"
DATES = (EVENT,)


class DisplayError(Exception):
    """A value cannot be rendered without the author deciding how."""


class MissingValueError(DisplayError):
    """A value that is no number to print: NaN, infinite, or missing with no display."""


#: Displays that spell a missing value rather than say what the paper prints in its place,
#: compared without case and untrimmed, as the R emitter compares them. Not "NA": not
#: applicable is something papers print (round 2 of #812).
MISSING_SPELLINGS = frozenset({"nan", "inf", "-inf", "null", "none"})
INFINITE = "is infinite"


def _absent(value: object) -> str | None:
    """"is None" for None; "is NA" for pandas' NA and NaT and NumPy's NaT, which json cannot
    write; None for anything else."""
    if value is None:
        return "is None"
    pandas = sys.modules.get("pandas")
    if pandas is not None and any(value is getattr(pandas, name, None) for name in ("NA", "NaT")):
        return "is NA"
    numpy = sys.modules.get("numpy")
    if numpy is not None and isinstance(value, (numpy.datetime64, numpy.timedelta64)):
        return "is NA" if bool(numpy.isnat(value)) else None
    return None


def missing_problem(value: object, display: str | None = None) -> str | None:
    """What makes `value` no number to print, as a refusal says it; None for a value that
    is one. The R emitter's `mg_missing_problem` is the same rule.

    - "is NaN", whatever the display, since none renders it.
    - "is infinite" with no display. With one, the display's own check decides: an unbounded
      limit printed as a comparator (">100") was taken before, and is.
    - "is NA" for pandas' and NumPy's missing values, whatever the display: json cannot
      write them, as R refuses `NA_integer_` with one.

    None with a display is the author saying what is printed where there is no number ("not
    estimable"), taken before; with none, `derive_display` refuses it as a value of no type
    it formats. A display that spells a missing value is the emitters' to refuse
    (`spelled_missing`), and not this, which `check` reads files written before through.

    Found writing a real paper (2026-11-26): R stopped on `NaN` with `digits` in its own
    words, "missing value where TRUE/FALSE needed", in the session's language and naming no
    key, and this emitter printed "nan".
    """
    if isinstance(value, numbers.Real) and not isinstance(value, numbers.Integral):
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            return None
        if math.isnan(number):
            return "is NaN"
        if math.isinf(number) and display is None:
            return INFINITE
        return None
    return "is NA" if _absent(value) == "is NA" else None


def spelled_missing(value: object, display: str | None) -> str | None:
    """Where a missing value's display spells a missing value ("nan", "NULL", "None"), what
    the emitters' refusal says of it; None otherwise. At emit time only, never as `check`
    reads a fragment or the ledger written before (round 2 of #812)."""
    if display is None or _absent(value) != "is None":
        return None
    if str(display).lower() in MISSING_SPELLINGS:
        return f"is None, and its display {display!r} spells a missing value"
    return None


def missing_refusal(key: str, problem: str, *, point: str | None = None) -> MissingValueError:
    """The refusal of a value that is no number to print, naming its key: the same words as
    the R emitter's, ending in what to do for that problem. A part of an interval whose
    estimate is `point` is told how to emit an open end with `value()`, since `interval()`
    and `control()` take no display, and that a control cannot have one (round 3 of #812)."""
    if problem == INFINITE and point is not None:
        end = "low" if key.endswith("_low") else "high"
        shown = "<-100" if end == "low" else ">100"
        bound = key if key != point else f"{point.removesuffix('.point')}.ci_high"
        then = ("so there is no number to print. interval() and control() take no display: "
                f'emit the estimate as value("{point}", ...) and each end as value("{bound}", '
                f'..., display="{shown}", bounds="{point}", bound="{end}"), an open end with a '
                "comparator on its side. A control cannot have an open end")  # fmt: skip
    elif problem == INFINITE:
        then = ("so there is no number to print. Say with `display` what the paper prints in "
                'its place, a comparator such as ">100" for an unbounded limit, or emit the '
                "key only where there is a value")  # fmt: skip
    elif problem.endswith("spells a missing value"):
        then = ("which is no number to print. Say with `display` what the paper prints in its "
                'place ("not estimable"), or emit the key only where there is a value')  # fmt: skip
    else:
        then = ("so there is no number to print. Find out why the analysis computed none (a "
                "model that did not converge, a share whose denominator is 0) and emit the "
                "key only where there is a value")  # fmt: skip
    return MissingValueError(f"{key}: the value {problem}, {then}")


@dataclass(frozen=True)
class Value:
    key: str
    value: object
    display: str
    origin: str
    source: Path | None = None
    unit: str | None = None
    quoted: bool = True
    detail: dict | None = None
    # The author saying "this string is a name or a period, not a measurement". Carried
    # through to the reader, because the annotated copy paints a bound value green — "traced
    # to a results value" — and a sentence published through the results file is prose that
    # nothing verified, wearing the strongest reassurance the document offers.
    label: bool = False
    # Another key this one is the same quantity as. G8 catches two keys holding the *same*
    # value with different displays, and goes quiet once they have actually diverged —
    # which is when it matters. Nothing in the file recorded that two keys were meant to
    # agree, so this is the author saying so.
    same_as: str | None = None
    # The estimate this value bounds, and which end it is. Three keys that happen to be
    # named ci_low, ci_high and point are three unrelated numbers as far as any check is
    # concerned — so `{{results.ror.ci_high}} to {{results.ror.ci_low}}` resolved cleanly
    # and printed the interval backwards. The table path has refused a typed composite cell
    # for exactly this reason since round two; prose had no equivalent.
    bounds: str | None = None
    bound: str | None = None
    # Which interval this bound belongs to, when one estimate carries more than one: "90%"
    # beside a 95% CI, or a credibility interval beside a frequentist one. Bounds are
    # compared within a level and never across, because a 90% interval nested inside a 95%
    # one is correct rather than a contradiction.
    level: str | None = None
    # "parameter" for a choice the analysis made (`em.parameter`), "software" for the
    # version of what it ran on (`em.software`), "dictionary" for the release of a coding
    # dictionary it coded with (`em.dictionary`). Each is a thing the text states and
    # would otherwise type, and G2 fails it typed where it should be bound.
    role: str | None = None
    # For a parameter, whether the script reads the value handed back; None when the
    # emitter could not tell. Declared is not used, and G2 fails one never read.
    read: bool | None = None
    # What a statistic that means nothing alone belongs to: a p value's estimate (`of`), a
    # share's numerator and denominator (`of`, `over`), and the family of tests a p value is
    # one of. Keys in the same namespace. G2 warns on a sentence that quotes it without them.
    of: str | None = None
    over: str | None = None
    family: str | None = None
    # A dispersion's kind, "sd" or "se", where the analysis says: G2 warns where the text
    # labels it the other.
    spread: str | None = None
    # False where the analysis says this whole number is no count of people or records:
    # `harvest` writes it for a cell outside its entry's `counts`, and G2's custodian check
    # passes it over. True where it says a value G2 would not read as a count is one: a
    # harvested count held back ("<2") or written "3.0", whose display G2 then holds.
    count: bool | None = None
    # The variable of the data dictionary a mean is of, and the reason the author gives for
    # reporting it with its SD though the data are skewed. G15 holds a mean and its SD to the
    # variable's floor, `range.min`, and the reason stands that down: a sentence, not a blank.
    variable: str | None = None
    skewed_ok: str | None = None
    # "event" where the analysis declares a date one of an event in the world rather than
    # of the data (`EVENT`): G2 does not take it for the data's date, whatever its sentence
    # says (Drug_Japan D38).
    dates: str | None = None
    # Where in the inputs the value was read, each place as the fragment records it
    # (`places.py`): what `trace` lists and checks. No gate reads it (Drug_Japan D30). Left
    # out of the hash, since a place is a mapping, so a value is hashed as it was before.
    at: tuple[dict, ...] = field(default=(), hash=False)

    @property
    def namespace(self) -> str:
        if self.origin == STATEMENT:
            return "statement"
        return "results" if self.origin == RESULTS else "lit"

    @property
    def reference(self) -> str:
        """How this value is written in manuscript source."""
        return f"{{{{{self.namespace}.{self.key}}}}}"


def derive_display(key: str, value: object, display: str | None, digits: int | None) -> str:
    """Work out the prose form of a value, or refuse.

    A float with neither an explicit display string nor a digit count is rejected rather
    than formatted with some default. Implicit rounding is exactly how the same quantity
    comes to be written 4.3 in the abstract and 4.28 in a table, and no downstream check
    can recover the author's intent once it is lost.

    A value that is no number to print is refused first (`missing_problem`).
    """
    problem = missing_problem(value, display)
    if problem is not None:
        raise missing_refusal(key, problem)
    if display is not None:
        _check_display_matches(key, value, display)
        return display
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if digits is None:
            raise DisplayError(
                f"{key}: a float needs `display` or `digits` so that every place it is "
                f"quoted rounds it identically"
            )
        shown = f"{value:.{digits}f}"
        # A rounding that turns a real number into zero is not a rounding of it. A p-value of
        # 3.2e-9 emitted with digits=2 was published as "0.00": the emitter printing a number
        # that is not the number, silently, in the field a reader looks at first. An explicit
        # `display` is checked against its value, and a *derived* one was checked against
        # nothing at all.
        if float(value) != 0.0 and float(shown) == 0.0:
            raise DisplayError(
                f"{key}: rounding {value!r} to {digits} decimal place(s) gives {shown!r}, "
                f"which is not this number. Say what the paper should print: "
                f'display="<0.001" for a value too small to state, or display="3.2 × 10⁻⁹" '
                f"for one worth stating precisely — both are checked against the value"
            )
        return shown
    if isinstance(value, str):
        return value
    raise DisplayError(f"{key}: values of type {type(value).__name__} need an explicit `display`")


# A string value is its own display, and nothing checked what was in it. So the hole closed
# on the `display=` route stayed wide open one line away:
#
#     em.value("ror.headline", "12.34 (95% CI 8.00 to 19.00)")
#
# published a fabricated estimate and a fabricated interval, quoted through an ordinary
# binding, with every gate green. `_cell` already refused a numeric string in a table for
# exactly this reason; `value()` did not.
#
# Strings carrying digits are still wanted — "2015-2024" is a study period, "CYP2C19" a
# genotype — so the rule is an opt-in rather than a ban: say it is a label and it is one.
_LABELLIKE = re.compile(
    r"^\s*(?:"
    r"(?:19|20)\d{2}\s*[-–—/]\s*(?:19|20)?\d{2}"  # a period: 2015-2024, 2015-24
    r"|(?:19|20)\d{2}"  # a single year
    r")\s*$"
)


def check_string_value(key: str, value: str, *, label: bool) -> None:
    """Refuse a string value that carries an unexplained number.

    `label=True` is the author saying "this is a name or a period, not a measurement".
    Obvious period and year forms are accepted without it, because making every study period
    carry a flag would teach authors to set the flag everywhere, which is the same as not
    having it.
    """
    if label or not any(ch.isdigit() for ch in value):
        return
    if _LABELLIKE.match(value):
        return
    # A date written as ISO 8601 to a month or a day, which its display is held to
    # (`_check_display_matches`). Refused here, the call G2's own hint for a typed date
    # proposed raised. Not a year alone: "1520" read from a CSV is a count as often as a
    # year, and the years a label is (`_LABELLIKE`) are let through above (round 1 of #392).
    dated = parse_iso(value)
    if dated is not None and dated.precision != "year":
        return

    from manuscript_guard.classify import UNCLASSIFIED, Classifier
    from manuscript_guard.text.masking import mask
    from manuscript_guard.text.tokens import find_atoms

    classifier = Classifier.load()
    loose = [
        atom.text
        for atom in find_atoms(value, mask(value))
        if classifier.classify(atom, ("Value",)).kind == UNCLASSIFIED
    ]
    if loose:
        raise DisplayError(
            f"{key}: the string value {value!r} carries {', '.join(repr(t) for t in loose)}, "
            f"which no gate can trace. Emit each number as its own value so it can be quoted "
            f"and checked, or pass `label=True` if this really is a name rather than a "
            f"measurement"
        )


# Digits, one optional decimal part, optional exponent — with thousands separators and a
# leading sign allowed, and a unit or a percent sign allowed to trail. Anything else in a
# display string means it is not a rendering of this number.
_NUMERIC_DISPLAY = re.compile(
    r"""^\s*
    # A comparator, because a rounded p-value is written "<0.001" and that is the honest
    # rendering of a number too small to state. The value must still be on the stated side
    # of it, which `_check_display_matches` enforces separately.
    (?P<compare><|>|≤|≥|<=|>=)?\s*
    (?P<sign>[-+−])?
    (?P<number>\d{1,3}(?:[,    ]\d{3})+(?:\.\d+)?
              |\d+(?:\.\d+)?
    # A number without its leading zero, as APA prints a p or an r: ".661", "< .001".
    # Refused, a paper for an APA journal could bind no p-value at all. Nothing holds the
    # form to values under one: ".5e3" for 500 is accepted, and still held to its value.
              |\.\d+)
    # An exponent, in the two forms a paper is written in: 3.2e-9 as a programmer types it,
    # and "3.2 × 10⁻⁹" as a journal prints it. Without the second, a p-value worth stating
    # precisely could be written only in a notation no journal uses, and the alternative an
    # author reaches for is `digits=` — which used to round it silently to "0.00".
    (?:
        [eE](?P<exp>[-+]?\d+)
      | \s*[x×*]\s*10\s*(?:\^|\*\*)?\s*(?P<sup>[-+−]?[0-9]+|[⁻⁺]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+)
    )?
    # A unit carries no digits of its own. Without that, "(95% CI 2.10 to 7.02)" parses as
    # the unit of 3.84 and the whole interval is waved through as a rendering of one number.
    \s*(?P<unit>%|[^\s\d][^\d]*?)?
    \s*$""",
    re.VERBOSE,
)

#: Superscript digits, so "10⁻⁹" reads as an exponent rather than as a unit.
_SUPERSCRIPT = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺", "0123456789-+")


def _exponent_of(match: re.Match) -> str:
    """The exponent a display carries, whichever of the two ways it was written."""
    if match.group("exp"):
        return match.group("exp")
    written = match.group("sup")
    if not written:
        return ""
    return written.translate(_SUPERSCRIPT).replace("−", "-")


def _number_of(match: re.Match) -> tuple[str, str]:
    """The number a display carries, as Python reads one, and its exponent."""
    text = match.group("number")
    for separator in (",", " ", " ", " ", " "):
        text = text.replace(separator, "")
    if match.group("sign") in ("-", "−"):
        text = f"-{text}"
    exponent_text = _exponent_of(match)
    if exponent_text:
        text = f"{text}e{exponent_text}"
    return text, exponent_text


def number_in(display: str) -> float | None:
    """The number a display or a typed number states, read as `_check_display_matches`
    reads a display; None for anything that is not one number with at most a unit after
    it. "0.050", "5e-2" and "5 × 10⁻²" all state 0.05."""
    match = _NUMERIC_DISPLAY.match(display)
    if match is None or match.group("compare"):
        return None
    return float(_number_of(match)[0])


@dataclass(frozen=True)
class Shown:
    """What a numeric display states, read as `_check_display_matches` reads one: its number,
    how far a value it is a rounding of may lie from it (half a unit in the last place shown),
    the comparator before it and the unit text after it."""

    number: float
    half_unit: float
    compare: str | None
    unit: str


def shown_in(display: str) -> Shown | None:
    """What a display states as one number; None for one that is not a number. ".47",
    "0.47" and "0.470" state 0.47, to within 0.005, 0.005 and 0.0005."""
    match = _NUMERIC_DISPLAY.match(display)
    if match is None:
        return None
    text, exponent_text = _number_of(match)
    decimals = len(text.partition(".")[2].split("e")[0])
    return Shown(
        number=float(text),
        half_unit=0.5 * 10 ** (int(exponent_text or 0) - decimals),
        compare=match.group("compare"),
        unit=(match.group("unit") or "").strip(),
    )


def _check_display_matches(key: str, value: object, display: str) -> None:
    """An explicit `display` must be a rendering of its own value.

    Nothing used to compare the two, so a single call could publish a fabricated estimate
    and a fabricated interval at once:

        em.value("ror.point", 0.9487, display="3.84 (95% CI 2.10 to 7.02)")

    The manuscript then quoted `{{results.ror.point}}` and read 3.84, with every gate green,
    because the binding resolved and the number in prose was not a literal. `display` fixes
    *where* a number is formatted; this fixes that the formatting is of that number.

    Numbers are checked, and dates. A string value that is an ISO date is printed as that
    date or a coarser statement of it (`dates.display_problem`): nothing compared the two,
    and "2015-01-01" went out as "1 January 2016". Any other string value is its own
    display, and a label like "2015-2024" is a value rather than a rounding of one.
    """
    if isinstance(value, str):
        problem = display_problem(value, display)
        if problem is not None:
            raise DisplayError(f"{key}: {problem}")
        return
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return

    match = _NUMERIC_DISPLAY.match(display)
    if match is None:
        raise DisplayError(
            f"{key}: display {display!r} is not a rendering of {value!r}. A display carries "
            f"one number, optionally with a unit — an interval or a sentence belongs in "
            f"separate keys, so each part can be quoted and checked on its own"
        )

    text, exponent_text = _number_of(match)
    shown = float(text)
    compare = match.group("compare")
    if not compare and math.isinf(float(value)):
        # A number's tolerance is infinite for an infinite value, so "7.02" was taken for an
        # unbounded limit (round 2 of #812). A comparator on its side is what it prints, and
        # "100+" above, whose "+" reads as a unit (round 3).
        if float(value) > 0 and match.group("unit") == "+":
            return
        raise DisplayError(
            f"{key}: display {display!r} is a number, and the value is infinite: an "
            f'unbounded limit is printed as a comparator on its side, ">100" or "100+" above, '
            f'"<-100" below'
        )
    if compare:
        # "<0.001" is true of any value below 0.001 and false of 0.4. Checking the direction
        # rather than the distance is the whole content of a comparator display.
        below = compare in ("<", "<=", "≤")
        satisfied = float(value) <= shown if below else float(value) >= shown
        if not satisfied:
            raise DisplayError(
                f"{key}: display {display!r} says the value is "
                f"{'below' if below else 'above'} {shown!r}, but it is {value!r}"
            )
        return

    # The display is a rounding, so it need only agree to its own precision: half a unit in
    # the last place *shown*, with a little slack for binary representation.
    #
    # "In the last place shown" has to account for the exponent. Computing it from the
    # mantissa alone gave a fixed ~0.005 absolute tolerance however small the number was, so
    # for anything with a negative exponent the check stopped meaning anything: a value of
    # 1.2e-6 accepted a display of "9.99e-6", of "1e-2", and even of "-9e-6". Large values
    # were fine only because the relative term dominates there.
    exponent = int(exponent_text or 0)
    decimals = len(text.partition(".")[2].split("e")[0])
    tolerance = 0.5 * (10 ** (exponent - decimals)) + abs(float(value)) * 1e-9
    if abs(shown - float(value)) > tolerance:
        raise DisplayError(
            f"{key}: display {display!r} reads as {shown!r}, but the value is {value!r}. "
            f"Round it with `digits=` rather than writing the number twice; if the display "
            f"is in different units, emit the value in those units and name them with `unit=`"
        )
