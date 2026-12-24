"""G3 — each figure says what it shows to a reader who cannot see it.

A screen reader reads a picture's alternative text, and nothing else of it. More journals
ask for one with each figure, in the manuscript's own file or in a box of the portal, and
Word and PDF carry it with the picture. The build placed every figure as `![](path)`, so
every document went out with none.

A figure's alternative text is written once, in its `<name>.guard.yaml` under `alt:`, beside
its print width and kind. It may quote values by binding, `{{results.ror.point}}`, as prose
does, and the build writes it as the picture's description in Word. A number typed into it
is held as prose's is: one that is a result, typed, is stale in waiting.

A figure the manuscript places the ordinary way (`placed_figures.py`) is held the same,
its text in the `<name>.guard.yaml` beside its file.

* `figure-alt-missing`: a figure the manuscript places has no alternative text. A note while
  drafting, a warning from internal review, and a failure at submission where the journal's
  profile says it requires one (`figures.alt_text: required`); a note at every stage where
  the profile applies its artwork rules from acceptance.
* `figure-alt-long`: the text is longer than the journal takes (`alt_text_max_chars`), counted
  as the build prints it, with each binding's display. A note while drafting, then a
  warning; a note at every stage where the profile applies its rules from acceptance.
* `figure-alt-number`: a number in it is bound to nothing and is not a convention, a label or
  a declared term, as G2 would say of it in prose; or it types a parameter, a software
  version or a dictionary's release the analysis declares.
* `figure-alt-binding`: a binding in it names a value nothing emits, or is a table, a figure
  or an anchor, which print no words.

An HTML comment in the text is printed by the build, and its bindings and numbers are read
like the rest. The prose's mask still hides a link's target, a URL, a citation key and
attributes in it, which the build prints as written. Whether
the text says what the figure shows is not checked: that is the figure review's, and a
person's (`readable-and-accessible`).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import NamedTuple

from manuscript_guard.classify import UNCLASSIFIED, Classifier
from manuscript_guard.contracts.project import Project
from manuscript_guard.contracts.values import Value
from manuscript_guard.findings import FAIL, INFO, WARN, Finding, Report, cut
from manuscript_guard.said import say
from manuscript_guard.text.masking import mask
from manuscript_guard.text.placeholders import parse
from manuscript_guard.text.tokens import find_atoms

GATE = "G3"
#: What a figure's sidecar calls its alternative text.
KEY = "alt"
#: Every ASCII punctuation character, each of which pandoc's Markdown reads as itself after
#: a backslash (its `all_symbols_escapable`), and some of which it reads as markup without
#: one: `*` as emphasis, `[` as a link, `@` as a citation, `$` as maths, `"` as a quotation
#: mark it curls.
_PUNCTUATION = re.compile(r"([!-/:-@\[-`{-~])")
#: The white space folded to one space: ASCII's alone. A no-break space the author typed,
#: "10 mg", is printed as typed.
_SPACE = re.compile(r"[ \t\r\n\f\v]+")
#: What stands for the `<` that opens a comment while the text is read, so that no comment
#: is read in it: the build prints one as written. One character for one, so every offset
#: holds, and a `<` that opens no comment, `p < 0.05`, is left as it is.
_NOT_A_COMMENT = "\N{SINGLE LEFT-POINTING ANGLE QUOTATION MARK}"


def sidecar_of(project: Project, name: str) -> Path:
    return project.path("figures") / f"{name}.guard.yaml"


def raw_alt(project: Project, name: str) -> str | None:
    """The alternative text a figure's sidecar gives, as written; None where it gives none,
    or something that is not text."""
    return alt_in(sidecar_of(project, name))


def alt_in(sidecar: Path) -> str | None:
    """The alternative text the sidecar at `sidecar` gives, as written; None where it gives
    none, or something that is not text."""
    from manuscript_guard.gates.figure_files import _sidecar

    said = _sidecar(sidecar).get(KEY)
    return said if isinstance(said, str) and said.strip() else None


class Shown(NamedTuple):
    """A figure the manuscript places."""

    name: str
    #: Whether only the supplement places it.
    supplementary: bool
    #: Where its alternative text is written.
    sidecar: Path
    #: Whether it is bound, `{{figure.key}}` or `\\mg{figure.key}`, so that the build writes
    #: its alternative text into its picture; a figure placed the ordinary way gets none
    #: there.
    bound: bool


def figures_placed(project: Project) -> list[Shown]:
    """Each figure the manuscript places: each it binds, by its key, with its sidecar in
    `figures/`, then each file it places by `\\includegraphics` or as an image
    (`placed_figures.py`), by its path from the project's root, with its sidecar beside it.
    One sidecar is one figure."""
    from manuscript_guard.gates.figure_files import _placed
    from manuscript_guard.gates.placed_figures import placed_files

    found = [Shown(name, supplementary, sidecar_of(project, name), True)
             for name, supplementary in _placed(project)]  # fmt: skip
    seen = {shown.sidecar.resolve() for shown in found}
    for placed in placed_files(project):
        if placed.sidecar.resolve() not in seen:
            seen.add(placed.sidecar.resolve())
            found.append(Shown(placed.name, placed.supplementary, placed.sidecar, False))
    return found


def alt_texts(project: Project, *, bound_only: bool = False) -> list[tuple[str, Path, str]]:
    """Each figure the manuscript places that has alternative text: its name, its sidecar
    and the text as written. For the checks that read what is printed from it: the build
    prints a bound figure's into its picture, and `submit` every figure's into `alt-text.md`.
    With `bound_only`, those the build prints into the document alone."""
    found = []
    for shown in figures_placed(project):
        raw = alt_in(shown.sidecar) if shown.bound or not bound_only else None
        if raw is not None:
            found.append((shown.name, shown.sidecar, raw))
    return found


def literal(raw: str) -> str:
    """`raw` as the checks read it: the `<` of each `<!` replaced by a character that opens
    nothing, so that a comment's bindings and numbers are read, as the build prints them."""
    return raw.replace("<!", _NOT_A_COMMENT + "!")


def fold(text: str) -> str:
    return _SPACE.sub(" ", text).strip(" \t\r\n\f\v")


def printed_alt(raw: str, namespace: dict[str, Value]) -> str:
    """The text as the build prints it: each value binding its display, an anchor nothing,
    anything else left as written, and its ASCII white space folded to single spaces."""
    placeholders, _ = parse(literal(raw))
    out = raw
    for placeholder in sorted(placeholders, key=lambda p: p.start, reverse=True):
        if placeholder.is_anchor:
            replacement = ""
        elif placeholder.is_value and placeholder.ref in namespace:
            replacement = namespace[placeholder.ref].display
        else:
            continue
        out = out[: placeholder.start] + replacement + out[placeholder.end :]
    return fold(out)


def as_markdown(text: str) -> str:
    """`text` written so that pandoc reads it back as exactly that text: every ASCII
    punctuation character escaped, and its white space folded to single spaces, since a
    picture's description is one line."""
    return _PUNCTUATION.sub(r"\\\1", fold(text))


def alt_markdown(project: Project, name: str, namespace: dict[str, Value]) -> str | None:
    """The figure's alternative text as the build writes it into the image's description,
    or None where it has none."""
    raw = raw_alt(project, name)
    return None if raw is None else as_markdown(printed_alt(raw, namespace))


def check_figure_alt(project: Project, namespace: dict[str, Value], stage: str) -> Report:
    """Each figure the manuscript places, for its alternative text."""
    from manuscript_guard.gates.journal import figure_rules
    from manuscript_guard.policy import INTERNAL_REVIEW, SUBMISSION, stage_index

    rules = figure_rules(project)
    # Where the journal applies its artwork rules once the paper is accepted, as G4 reads it.
    early = (stage_index(stage) < stage_index(INTERNAL_REVIEW)
             or rules.get("applies_from") == "acceptance")  # fmt: skip
    classifier = Classifier.load(project.extra_conventions, project.extra_terms)
    findings: list[Finding] = []
    placed = figures_placed(project)
    for name, supplementary, sidecar, _bound in placed:
        own = rules.get("supplementary") if supplementary else None
        held = {**rules, **own} if isinstance(own, dict) else rules
        raw = alt_in(sidecar)
        if raw is None:
            required = held.get("alt_text") == "required"
            severity = INFO if early else FAIL if required and stage == SUBMISSION else WARN
            findings.append(_missing(name, sidecar, severity, required))
            continue
        findings += _bindings(name, raw, sidecar, namespace)
        findings += _numbers(name, raw, sidecar, classifier, namespace)
        longest = held.get("alt_text_max_chars")
        printed = printed_alt(raw, namespace)
        if isinstance(longest, int) and not isinstance(longest, bool) and len(printed) > longest:
            findings.append(
                Finding(
                    gate=GATE,
                    code="figure-alt-long",
                    severity=INFO if early else WARN,
                    message=say(
                        "the alternative text of figure {name} is {count} "
                        "characters, and the journal takes {longest}",
                        name=repr(name),
                        count=len(printed),
                        longest=longest,
                    ),
                    path=sidecar,
                    context=cut(printed, 120),
                    hint="say what the figure shows and its main message, and leave the "
                    "detail to the legend and the text",
                )
            )
    report = Report(tuple(findings))
    if not placed:
        return report
    return report.with_counts(
        figures_with_alt=sum(1 for _name, _supplementary, sidecar, _bound in placed
                             if alt_in(sidecar) is not None)  # fmt: skip
    )


def alt_text_findings(
    name: str, raw: str, path: Path, classifier: Classifier, namespace: dict[str, Value]
) -> list[Finding]:
    """What G3 says of an alternative text written outside a figure's sidecar, in `path`:
    the graphical abstract's `alt-text.md`, which `communicate check` reads. Each binding
    that prints no value, and each number G2 would not pass in prose."""
    return _bindings(name, raw, path, namespace) + _numbers(name, raw, path, classifier, namespace)


def _missing(name: str, sidecar: Path, severity: str, required: bool) -> Finding:
    asks = say("the journal requires one") if required else say(
        "a screen reader reads nothing else"
    )
    return Finding(
        gate=GATE,
        code="figure-alt-missing",
        severity=severity,
        message=say(
            "figure {name} has no alternative text, and {asks}", name=repr(name), asks=asks
        ),
        path=sidecar,
        hint=say(
            "write it in {file} under `alt:`: what the figure shows and its main message, in "
            "a sentence or two, not 'a figure'; quote a result by binding, "
            "{{{{results.key}}}}; the figure-review skill has a note on writing it",
            file=sidecar.name,
        ),
    )


def _bindings(name: str, raw: str, sidecar: Path, namespace: dict[str, Value]) -> list[Finding]:
    placeholders, malformed = parse(literal(raw))
    found = []
    for placeholder in placeholders:
        if placeholder.is_value and placeholder.ref in namespace:
            continue
        if placeholder.is_value:
            why = say("names a value nothing emits")
        else:
            why = say("prints no words: a table, a figure or an anchor has no place in it")
        found.append(_binding(name, placeholder.raw, why, sidecar))
    found += [_binding(name, text, say("is not a binding pandoc's build reads"), sidecar)
              for text, _start, _line in malformed]  # fmt: skip
    return found


def _binding(name: str, text: str, why: str, sidecar: Path) -> Finding:
    return Finding(
        gate=GATE,
        code="figure-alt-binding",
        message=say(
            "in the alternative text of figure {name}, {text} {why}",
            name=repr(name),
            text=text,
            why=why,
        ),
        path=sidecar,
        context=text,
        hint="quote a value the analysis emits, {{results.key}} or {{lit.key}}; "
        "`manuscript-guard bind` lists the keys",
    )


def _numbers(
    name: str, raw: str, sidecar: Path, classifier: Classifier, namespace: dict[str, Value]
) -> list[Finding]:
    """Each number typed into the text that G2 would not pass in prose: one bound to nothing
    that no rule accepts, and one that types a declared parameter, a software version or a
    dictionary's release (`gates/numbers.py`). Bindings are taken out by the mask before the
    numbers are looked for."""
    from manuscript_guard.gates.numbers_typed import chosen_rules, typed_choice, typed_releases

    choices = [value for value in namespace.values() if value.role]
    dictionaries = [value for value in choices if value.role == "dictionary"]
    chosen = chosen_rules(classifier)
    text = literal(raw)
    releases = typed_releases(text, dictionaries)
    context = cut(fold(raw), 120)
    found = []
    for atom in find_atoms(text, mask(text)):
        release = next((value for start, end, value in releases
                        if start <= atom.start < end), None)  # fmt: skip
        verdict = classifier.classify(atom)
        typed = release or (
            None if verdict.kind == UNCLASSIFIED
            else typed_choice(atom.text, verdict, choices, chosen)
        )
        if typed is not None:
            why = say("types {key}, which the analysis declares", key=typed.key)
            hint = say(
                "quote it by binding, {reference}, so the text follows the analysis",
                reference=typed.reference,
            )
        elif verdict.kind == UNCLASSIFIED:
            why = say("is bound to nothing")
            hint = ("quote the result by binding, {{results.key}}, so the text cannot disagree "
                    "with the analysis; a number that is no result is declared in paper.yaml, "
                    "as prose's are")  # fmt: skip
        else:
            continue
        found.append(
            Finding(
                gate=GATE,
                code="figure-alt-number",
                message=say(
                    "{text} in the alternative text of figure {name} {why}",
                    text=repr(atom.text),
                    name=repr(name),
                    why=why,
                ),
                path=sidecar,
                context=context,
                hint=hint,
            )
        )
    return found
