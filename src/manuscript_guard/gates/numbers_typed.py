"""G2 of a number an author may type because the analysis chose it.

A threshold, a parameter or a dictionary's release is typed in the Methods as a choice, and
is held to what the analysis declared: one typed that the analysis declares another value
for, one the analysis never read, a release other than the one used. `numbers.py` has the
gate that calls these (`check_numbers`).
"""

from __future__ import annotations

import re
from bisect import bisect_right
from pathlib import Path

from manuscript_guard.classify import CONVENTION, STRUCTURAL, Classifier, Verdict
from manuscript_guard.contracts.values import Value, number_in
from manuscript_guard.findings import WARN, Finding, Report, cut
from manuscript_guard.gates.numbers_said import GATE, _keyed
from manuscript_guard.said import say

# A figure in an atom, to its last digit: `P<0.05` is one atom, and `.05` has no nought.
_FIGURE = re.compile(r"\d[\d.,]*|\.\d+")


def own_figure(text: str) -> str | None:
    """An atom from the first figure it states, or None where it states none of its own.

    A figure typed against a letter is part of a name, in any alphabet: the 2 of `I2` and
    `X2`, the 025 of `IC025` and `Ω025`. The convention that accepts "I2 > 50%" covers the
    name with the threshold, and read from its first digit the name stated 2: a parameter
    equal to 2 made it a typed copy to bind. A figure after anything else is the atom's
    own, wherever it stands in it: `P<0.05`, `n=3`, the 50 of `I2>50%`.
    """
    for figure in _FIGURE.finditer(text):
        if not text[: figure.start()][-1:].isalpha():
            return text[figure.start() :]
    return None


def stated_number(text: str) -> float | None:
    """The number an atom states, read past what is typed before its figure: `P<0.05` and
    `p<.05` state 0.05, and `I2` states none. A sign is not read; a threshold has none."""
    figure = own_figure(text)
    if figure is None:
        return None
    return number_in("0" + figure if figure.startswith(".") else figure)


def chosen_rules(classifier: Classifier) -> frozenset[str]:
    """The conventions that hold only in the Methods: the thresholds an author chooses in
    advance, which are the ones an analysis can declare as parameters."""
    return frozenset(rule.id for rule in classifier.conventions if rule.methods_only)


def typed_threshold(text: str, verdict: Verdict, chosen: frozenset[str]) -> bool:
    """Whether an atom is a threshold typed in the Methods: a Methods-only convention
    accepts it, and it states a figure of its own. The name of the statistic a threshold
    is held against is accepted with it and is no threshold."""
    return (
        verdict.kind == CONVENTION and verdict.rule in chosen and own_figure(text) is not None
    )


def typed_choice(
    text: str, verdict: Verdict, choices: list[Value], chosen: frozenset[str]
) -> Value | None:
    """The declared parameter or software version a typed number states, if it states one.

    A threshold typed in the Methods passes as a convention, and a version as the name of a
    thing. Once the analysis declares the value it ran with, a typed copy is the one that
    stays behind when the code changes, so it has to be bound. Only the Methods-only
    conventions are read for a parameter: "2" in "a 2 x 2 table" is the name of a structure
    whatever a parameter equals. A parameter is compared by the number it states, a version
    by its text.
    """
    if typed_threshold(text, verdict, chosen):
        stated = stated_number(text)
        if stated is None:
            return None
        for value in choices:
            if value.role == "parameter" and number_in(value.display) == stated:
                return value
    elif verdict.kind == STRUCTURAL and verdict.rule == "software-version":
        for value in choices:
            if value.role == "software" and value.display == text:
                return value
    return None


#: How far before a typed release, on its line, the dictionary's name is looked for.
NAMED_WITHIN = 60


def typed_releases(text: str, dictionaries: list[Value]) -> list[tuple[int, int, Value]]:
    """Each place a declared dictionary's release is typed, with the dictionary named in
    the words before it on its line: "coded with MedDRA version 26.1". The release alone is
    not enough: "2019" is the release of ICD-10 and the year of many other things. The name
    is the one the key carries, so "ICD-10" is found as `icd_10`."""
    found = []
    for value in dictionaries:
        name = value.key.removeprefix("dictionary.")
        # With a "v" before it or not: "MedDRA v26.1" (round 1 of #287).
        pattern = re.compile(
            r"(?<![\w.])(?:[vV](?=\d))?" + re.escape(value.display) + r"(?!\w|\.\d)"
        )
        for match in pattern.finditer(text):
            line = text.rfind("\n", 0, match.start()) + 1
            if _named_in(text[max(line, match.start() - NAMED_WITHIN) : match.start()], name):
                found.append((match.start(), match.end(), value))
    return sorted(found, key=lambda place: place[0])


def _named_in(words: str, name: str) -> bool:
    """Whether `words` name the dictionary whose key ends in `name`, as words of their own:
    "ICD-10" names `icd_10`, and "matched" does not name `atc`."""
    return f"_{name}_" in "_" + re.sub(r"[^a-z0-9]+", "_", words.lower()) + "_"


def _within(releases: list[tuple[int, int, Value]], atom) -> tuple[int, Value] | None:
    """The typed release an atom is part of, if it is part of one."""
    index = bisect_right([start for start, _end, _value in releases], atom.start) - 1
    if index >= 0 and atom.end <= releases[index][1]:
        return releases[index][0], releases[index][2]
    return None


def _typed_finding(value: Value, atom, path: Path, text: str) -> Finding:
    typed = atom.text
    if value.role == "software":
        code = "typed-software-version"
        what = say(
            "the version of {key} this analysis ran with", key=value.key.removeprefix("software.")
        )
    elif value.role == "dictionary":
        code = "typed-dictionary-release"
        what = say(
            "the release of {key} the analysis coded with",
            key=value.key.removeprefix("dictionary."),
        )
        typed = value.display
    else:
        code = "typed-parameter"
        what = say("the analysis parameter {key}", key=value.key)
    return Finding(
        gate=GATE,
        code=code,
        message=say("{typed} is {what}, typed rather than bound", typed=repr(typed), what=what),
        path=path,
        line=atom.line,
        col=atom.col,
        context=cut(atom.line_text.strip(), 160),
        hint=say(
            "write {reference}: the analysis declares the value it ran with, and a "
            "typed copy is what stays behind when the code changes",
            reference=value.reference,
        ),
        **_keyed(atom, text, path),
    )


def _undeclared_threshold(atom, path: Path, text: str) -> Finding:
    """A threshold typed in the Methods of an analysis that declares its parameters, and
    equal to none of them. Either the code chose it and does not say so, or the code chose
    another value and this is the copy left behind: the typed-parameter rule finds a copy
    only while it still agrees."""
    return Finding(
        gate=GATE,
        code="threshold-undeclared",
        severity=WARN,
        message=say(
            "{text} is a threshold typed in the Methods, and no parameter the "
            "analysis declares has this value",
            text=repr(atom.text),
        ),
        path=path,
        line=atom.line,
        col=atom.col,
        context=cut(atom.line_text.strip(), 160),
        hint="if the code applies it, declare it with parameter() and bind it; if the code "
        "applies another value, the Methods and the code disagree",
        **_keyed(atom, text, path),
    )


def _unread_parameters(namespace: dict[str, Value]) -> Report:
    """A parameter the script declares and never reads describes a method it did not run.

    Binding it in the Methods would print the right number for a step that is not there:
    the example's signal criterion, at least 3 cases, was stated and never applied. What the
    emitter records is only whether the value handed back is read again, so this finds the
    parameter declared and forgotten, and not one read and then ignored.
    """
    report = Report()
    for value in namespace.values():
        if value.role == "parameter" and value.read is False:
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="parameter-unread",
                    message=say(
                        "{key} is declared, and the analysis never reads the value "
                        "parameter() handed back",
                        key=value.key,
                    ),
                    path=value.source,
                    hint="use the returned value in the step it stands for, or remove the "
                    "parameter: the Methods would state a choice the code never applied",
                )
            )
    return report
