"""G3s — the same rules, applied to figure source code.

Checking rendered output alone leaves a hole that is easy to fall into and impossible to
see: a script that reads the results file *and also* types one annotation by hand passes
both the output check, because the typed number happens to equal the right value today,
and the script check, because the script does read the results. Tomorrow the analysis
changes and the annotation does not.

So the classifier runs over the script itself, with two rules:

* **Numbers inside string literals are judged exactly as prose.** A string in a figure
  script is usually text that will be drawn, so it gets the shipped conventions, structural
  patterns and terms — "95% CI" and "per 100 000 person-years" pass, a bare 3.42 does not.
* **Numbers in code are judged by their syntactic position.** A number sitting under a
  presentation parameter or inside a plotting call is layout; anything else is a candidate
  claim and has to be justified.

Escape hatches are per figure and written down: `<name>.guard.yaml` carries an
`allow_source` list, each entry with a reason.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from manuscript_guard.classify import UNCLASSIFIED, Classifier
from manuscript_guard.findings import WARN, Finding, Report, cut
from manuscript_guard.said import say
from manuscript_guard.shipped import shipped_yaml
from manuscript_guard.text.code import (
    PYTHON,
    Argument,
    CodeNumber,
    R,
    code_by_language,
    language_of,
    language_of_tag,
    numbers_in,
)
from manuscript_guard.text.masking import mask
from manuscript_guard.text.tokens import find_atoms

GATE = "G3"
DATA_DIR = Path(__file__).parent.parent / "data"

# Numeric content in a string that is plainly machinery rather than a claim.
_MACHINERY = re.compile(
    r"""
    %[-+ #0-9.]*[a-zA-Z]           # printf: %.2f, %05d
    | \{[^}]*:[^}]*\}              # format spec: {:.1f}, {value:>3}
    | \{\d+\}                      # positional format: {0}
    | \#[0-9a-fA-F]{3,8}\b         # colour: #1f77b4
    | \b\d+(?:\.\d+)?(?:px|pt|em|rem|in|cm|mm|%)\b   # CSS-ish length
    | \b[\w./\\-]+\.[a-z]{2,4}\b   # a filename or path
    | \bversion\s*[\d.]+           # a version string
    """,
    re.VERBOSE,
)
#: The calls that make a vector a regular expression's call may take in its pattern's place,
#: where a name is a pattern and the value passed under it a replacement: stringr's
#: `str_replace_all(string, c(pattern = replacement))` (round 1 of #1021).
_NAMED_VECTORS = frozenset({"c"})
#: R's line type written as a dash pattern: 2, 4, 6 or 8 hexadecimal digits (`?par`, "lty").
_DASH = re.compile(r"(?:[0-9A-Fa-f]{2}){1,4}")


@dataclass(frozen=True)
class PlotVocabulary:
    parameters: frozenset[str]
    function_patterns: tuple[re.Pattern[str], ...]
    data_constructors: frozenset[str]
    machinery_parameters: frozenset[str]
    tick_label_functions: frozenset[str]
    #: R's colour names with digits in them, `grey0` to `steelblue4`, in lower case.
    r_colours: frozenset[str] = frozenset()
    #: matplotlib's colours of its cycle, `C0`, `C1`, ...
    python_colours: re.Pattern[str] | None = None
    #: A data constructor's columns that are layout: `hjust`, `vjust`, ...
    layout_columns: frozenset[str] = frozenset()
    #: By language, the calls whose pattern is a regular expression, each with its formals
    #: up to its pattern's, which is the last.
    regular_expressions: dict[str, dict[str, tuple[str, ...]]] | None = None
    #: The parameters an R dash pattern is passed under, and the scales it is a value of.
    dash_parameters: frozenset[str] = frozenset()
    dash_scales: re.Pattern[str] | None = None
    #: The data constructors called by their module, `pd.DataFrame`, `polars.Series`.
    qualified_constructors: frozenset[str] = frozenset()

    def constructor(self, name: str | None) -> bool:
        """Whether a call's name is a data constructor's, bare or by its module."""
        return name in self.data_constructors or name in self.qualified_constructors

    def pattern(self, arguments: tuple[Argument, ...], language: str | None) -> bool:
        """Whether a literal sits in the pattern of a regular expression's call, at any
        depth: the `[0-9]` of `grep(paste0("^", key, "[0-9]+$"), x)`, never the replacement
        of `sub("x", "5 cases", s)`, nor of `str_replace_all(s, c("x" = "5 cases"))`, a value
        passed under a name in a vector of `_NAMED_VECTORS` in the pattern's place."""
        calls = (self.regular_expressions or {}).get(language or "", {})
        for depth, argument in enumerate(arguments):
            formals = calls.get(argument.call or "")
            if not formals or argument.formal(formals) != formals[-1]:
                continue
            inner = arguments[depth + 1 : depth + 2]
            if not (inner and inner[0].call in _NAMED_VECTORS
                    and (inner[0].name is not None or inner[0].keyed)):  # fmt: skip
                return True
        return False

    def dash_pattern(self, number: CodeNumber, language: str | None) -> bool:
        """Whether a string is, whole, an R line type's dash pattern ("22", "4212") passed
        under `linetype =` or among the `values` of a `scale_linetype_*()` call."""
        if language != R or number.string is None or not _DASH.fullmatch(number.string):
            return False
        return any(
            argument.name in self.dash_parameters
            or (argument.name == "values" and self.dash_scales is not None
                and self.dash_scales.search(argument.call or "") is not None)
            for argument in number.arguments
        )  # fmt: skip

    def layout_column(self, arguments: tuple[Argument, ...]) -> bool:
        """Whether a number in a data constructor is in a column of layout, `hjust = -0.05`
        of `data.frame(x = at, hjust = -0.05)`: an argument so named between the number and
        the nearest data constructor around it, that constructor's own included."""
        for argument in reversed(arguments):
            if argument.name in self.layout_columns:
                return True
            if self.constructor(argument.call):
                return False
        return False

    def colour(self, string: str | None, language: str | None) -> bool:
        """Whether a string literal is, whole, a colour's name with digits in it, in the
        script's language: R's in R (in any case, as R reads them), matplotlib's in Python."""
        if string is None:
            return False
        if language == R:
            return string.lower() in self.r_colours
        if language == PYTHON and self.python_colours is not None:
            return self.python_colours.fullmatch(string) is not None
        return False

    def machinery(self, names: tuple[str, ...]) -> bool:
        return any(name in self.machinery_parameters for name in names)

    def tick_label(self, names: tuple[str, ...]) -> bool:
        return any(
            name in self.tick_label_functions or name.split(".")[-1] in self.tick_label_functions
            for name in names
        )

    def presentation(self, names: tuple[str, ...]) -> str | None:
        for name in names:
            if name in self.parameters:
                return name
            for pattern in self.function_patterns:
                if pattern.search(name):
                    return name
        return None

    def data_constructor(self, names: tuple[str, ...]) -> str | None:
        for name in names:
            if self.constructor(name):
                return name
        return None


@lru_cache(maxsize=1)
def load_vocabulary() -> PlotVocabulary:
    document = shipped_yaml(DATA_DIR / "plot_params.yaml")
    colours = document["colour_names"]
    r_colours = {f"{grey}{level}" for grey in colours["r_grey"] for level in range(101)}
    r_colours |= {f"{name}{shade}" for name in colours["r_numbered"] for shade in range(1, 5)}
    return PlotVocabulary(
        parameters=frozenset(document["parameters"]),
        function_patterns=tuple(re.compile(p) for p in document["function_patterns"]),
        data_constructors=frozenset(document["data_constructors"]),
        machinery_parameters=frozenset(document["machinery_parameters"]),
        tick_label_functions=frozenset(document["tick_label_functions"]),
        r_colours=frozenset(r_colours),
        python_colours=re.compile(colours["python_cycle"]),
        layout_columns=frozenset(document["layout_columns"]),
        regular_expressions={
            language: {call: tuple(formals) for call, formals in calls.items()}
            for language, calls in document["regular_expressions"].items()
        },
        dash_parameters=frozenset(document["dash_patterns"]["parameters"]),
        dash_scales=re.compile(document["dash_patterns"]["scales"]),
        qualified_constructors=frozenset(
            f"{module}.{name}"
            for module, names in document["qualified_constructors"].items()
            for name in names
        ),
    )


def source_allowlist(script: Path) -> dict[str, str]:
    """Declared exemptions for this script, from `<stem>.guard.yaml`.

    An entry with no `why` is ignored. The reason was optional in the code and mandatory in
    every message this gate prints, so a bare `- value: '1'` exempted a number with no
    argument recorded anywhere — the shape of allowlist the design exists to avoid.
    """
    from manuscript_guard.gates.figures import _declared

    sidecar = script.with_name(f"{script.stem}.guard.yaml")
    return dict(_declared(sidecar, "allow_source"))


def judge_code_numbers(
    body: str,
    language: str,
    *,
    path: Path,
    line_offset: int,
    gate: str,
    classifier: Classifier,
    what: str,
    section=None,
) -> Report:
    """Numbers in a code listing embedded in prose, judged as code.

    Narrower than `check_figure_source`, deliberately. A figure script is checked for
    hardcoded *data* as well, because its job is to draw the results and typing them in
    defeats that. A listing in a manuscript is quoted code: its loop bounds, indices and
    arguments are part of what is being shown, and reporting them is friction on correct
    writing. What still matters is a number inside a **string literal** — that is text the
    listing prints, and printing a result is publishing it.

    A language the lexer does not know is reported as unread rather than passed over, for
    the same reason a `.jl` figure script is.
    """
    known = language_of_tag(language) if language else None
    if known is None:
        if not any(ch.isdigit() for ch in body):
            return Report()
        return Report(
            (
                Finding(
                    gate=gate,
                    code="code-block-unread",
                    severity=WARN,
                    message=say(
                        "{what} contains numbers but its language "
                        "({language}) has no lexer, so they were not judged",
                        what=what,
                        language=language or say("unspecified"),
                    ),
                    path=path,
                    line=line_offset + 1,
                    hint="tag the fence with a language the toolkit reads (python, r), or "
                    "check the block yourself — it renders in the document",
                ),
            )
        )

    report = Report()
    for number in numbers_in(body, known):
        if not number.in_string:
            continue
        if _judge_string_number(number, classifier, section) is None:
            continue
        report = report.with_findings(
            Finding(
                gate=gate,
                code="code-block-text-number",
                message=say(
                    "{text} is written into text that this code prints", text=repr(number.text)
                ),
                path=path,
                line=line_offset + number.line,
                context=cut(number.line_text.strip(), 160),
                hint="a listing may show code; a number it prints is a claim like any "
                "other, so bind it or take it out of the example",
            )
        )
    return report


def check_figure_source(script: Path, classifier: Classifier) -> Report:
    language = language_of(script.suffix)
    if language is None:
        # `.jl` is a figure script as far as G3 is concerned, but the lexer has no Julia
        # entry, so this returned an empty report — indistinguishable, in the output, from
        # a script that was read and found clean. Saying so is the difference between
        # "checked" and "nobody looked".
        return Report(
            (
                Finding(
                    gate=GATE,
                    code="figure-source-unread",
                    severity=WARN,
                    message=say(
                        "{name} is a figure script, but its source cannot be read "
                        "for hardcoded numbers: no lexer for {suffix}",
                        name=script.name,
                        suffix=script.suffix,
                    ),
                    path=script,
                    hint="the figure's rendered text is still checked; the script itself is "
                    "not, so read it yourself before trusting it",
                ),
            )
        )

    text = script.read_text(encoding="utf-8", errors="replace")
    report = Report()
    counts = {"checked": 0, "presentation": 0, "declared": 0, "string_ok": 0}
    # An R Markdown or Quarto file is read by its chunks, each in its own language, with its
    # prose, its inline code and the blocks it only shows left out (Basile, 2026-12-14).
    for language, code in code_by_language(script.suffix, text).items():
        report = report.merge(_judge_source(script, code, language, classifier, counts))

    from manuscript_guard.gates.figure_bars import check_figure_bars
    from manuscript_guard.gates.figure_estimates import check_figure_estimates
    from manuscript_guard.gates.figures import _declared

    allowed = dict(_declared(script.with_name(f"{script.stem}.guard.yaml"), "allow_estimates"))
    for language, code in code_by_language(script.suffix, text).items():
        report = report.merge(check_figure_estimates(script, code, language, allowed))
        report = report.merge(check_figure_bars(script, code, language))
    return report.with_counts(
        figure_source_numbers=counts["checked"],
        figure_source_presentation=counts["presentation"],
        figure_source_declared=counts["declared"],
    )


def _judge_source(script: Path, text: str, language: str, classifier: Classifier,
                  counts: dict[str, int]) -> Report:  # fmt: skip
    """The findings of the numbers of one language's code of a figure's script, each
    counted in `counts` as it is judged."""
    vocabulary = load_vocabulary()
    declared = source_allowlist(script)
    report = Report()
    for number in numbers_in(text, language):
        counts["checked"] += 1

        if number.text in declared:
            counts["declared"] += 1
            continue

        if number.in_string:
            # A colour named with digits, `colour = "grey50"`, names the colour it draws in; a
            # regular expression's pattern and a line type's dashes draw no text either.
            if (vocabulary.machinery(number.names) or vocabulary.tick_label(number.names)
                    or vocabulary.colour(number.string, language)
                    or vocabulary.pattern(number.arguments, language)
                    or vocabulary.dash_pattern(number, language)):  # fmt: skip
                counts["string_ok"] += 1
                continue
            verdict = _judge_string_number(number, classifier)
            if verdict is None:
                counts["string_ok"] += 1
                continue
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="figure-source-text-number",
                    message=say(
                        "{text} is written into text that the figure draws", text=repr(number.text)
                    ),
                    path=script,
                    line=number.line,
                    context=cut(number.line_text.strip(), 160),
                    hint="read the value from the results file and format it into the "
                    "label, so the figure cannot disagree with the manuscript",
                )
            )
            continue

        # An index into what the script read (`edges[1]`), and the zero a process's exit
        # status is compared with (`if (status != 0) stop()`), are neither drawn nor data.
        if number.subscript or number.exit_status:
            continue

        constructor = vocabulary.data_constructor(number.names)
        # A column of layout, `hjust = -0.05`, is where a label sits, as it is passed to a geom
        # (Drug_Japan D42); the `2` of `x = (a + b) / 2` is still data.
        if constructor is not None and vocabulary.layout_column(number.arguments):
            counts["presentation"] += 1
            continue
        if constructor is not None:
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="figure-source-hardcoded-data",
                    message=say(
                        "{text} is data typed into {constructor}(…)",
                        text=repr(number.text),
                        constructor=constructor,
                    ),
                    path=script,
                    line=number.line,
                    context=cut(number.line_text.strip(), 160),
                    hint="a figure script may read results/ and the raw data; it may not "
                    "contain the data",
                )
            )
            continue

        if vocabulary.presentation(number.names) is not None:
            counts["presentation"] += 1
            continue

        where = f"in {number.context}: "
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="figure-source-unclassified-number",
                message=say(
                    "{text} is not obviously layout, and is bound to nothing",
                    text=repr(number.text),
                ),
                path=script,
                line=number.line,
                context=cut(where + number.line_text.strip(), len(where) + 120),
                hint=say(
                    "read it from the results file, or declare it in "
                    "{stem}.guard.yaml under allow_source with a reason",
                    stem=script.stem,
                ),
            )
        )
    return report


def _judge_string_number(number: CodeNumber, classifier: Classifier, section=None) -> str | None:
    """None when the number in this string is acceptable, otherwise the reason it is not.

    The string's content is run through the prose classifier, because a string in a figure
    script is usually an axis title, a legend entry or an annotation, and the rules that
    govern those in the manuscript should govern them here too.

    Everything here is decided by *position* in the line, never by matching the digit
    string. Matched by text, a line like

        ax.annotate("OR 3", xy=(1, 2))  # cf. Table 3 for the full comparison

    offered two candidates containing "3", and the trailing comment's "Table 3" classified
    as structural — which cleared the hardcoded annotation. Any unrelated digit anywhere on
    the line could excuse a real claim.
    """
    fragment = number.line_text
    if _MACHINERY.search(fragment):
        # Machinery may sit on the same line as a claim, so only forgive the exact span.
        for match in _MACHINERY.finditer(fragment):
            if match.start() <= number.col < match.end():
                return None
    covering = [
        a for a in find_atoms(fragment, mask(fragment)) if a.start <= number.col < a.end
    ]
    if not covering:
        # The literal sits inside something masking removed — a DOI, a URL, inline code.
        # Those are not claims, and reporting them is how a figure gate gets switched off.
        return None
    if all(classifier.classify(atom, section).kind == UNCLASSIFIED for atom in covering):
        return "unclassified"
    return None
