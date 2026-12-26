"""G2 — a date of the data emitted as a string, where `dataset()` would have pinned it.

A date typed in the text fails G2 like any number. The way out G2 offered, a string emitted
with its display, `em.value("extracted", "2024-03-01", display="1 March 2024")`, ties the
date to nothing: data extracted again and run again went out under the old date, with every
gate green. `dataset()` pins it to the files it describes. So a sentence that says the data
were extracted, downloaded or retrieved, or what period they cover, and binds a date that
`dataset()` did not declare, is warned of (`data-date-not-declared`).

Which bindings stand in one sentence is `in_sentences`'s, and a sentence is read as `labels`
reads one. Its words are read with every binding and comment in it blanked, so that a key
named `extracted` says nothing. A date is a string value that is an ISO date, or whose
display reads as one (`dates.read_written`). A parameter is a choice the analysis made, a
study period it set, and is not warned of; nor is a number, which the analysis may well have
computed from the data, as the example computes its first and last year. What is known of a
date warned of is that it was emitted as a string, typed into the script or computed and
then made text, and the hint says so: a year computed from the data is emitted as a number.

And one warning that reads no text: a dataset's date printed in another English than the one
`paper.yaml` declares now, which the emitter read when the analysis ran
(`dataset-date-english`).
"""

from __future__ import annotations

import re
from bisect import bisect_left
from pathlib import Path

from manuscript_guard.contracts.values import EVENT, Value
from manuscript_guard.datasets import DATE_PARTS
from manuscript_guard.dates import parse_iso, read_written, written
from manuscript_guard.findings import WARN, Finding, Report
from manuscript_guard.gates.labels import sentence_stops
from manuscript_guard.said import say
from manuscript_guard.text.citekeys import BRACED
from manuscript_guard.text.masking import blank_comments

GATE = "G2"

#: What a sentence about the data says of them: that they were taken from their source on
#: a date, or what period they cover.
_SAYS = re.compile(
    r"(?i)\b(?:extract(?:s|ed|ing|ion|ions)?|download(?:s|ed|ing)?|"
    r"retriev(?:e|es|ed|ing|al)|snapshots?|quer(?:y|ies|ied|ying)|access(?:es|ed|ing)?|"
    r"obtain(?:s|ed|ing)?|lock(?:s|ed|ing)?|cut[- ]?offs?|frozen|froze|freez(?:e|es|ing)|"
    r"cover(?:s|ed|ing|age)?|span(?:s|ned|ning)?|until|through|up\s+to)\b"
)

#: What else a sentence holds that is no word of it: another binding, a table's, a figure's
#: or a step's, and a citation's key, which is a name ("extracted2020"). The words around the
#: key in its brackets are the sentence's (round 2 of #392).
_NOT_WORDS = re.compile(rf"\{{\{{[^{{}}]*\}}\}}|(?<![\w.])@(?:{BRACED}|[\w:.#$%&+?<>~/-]+)")

#: The roles a date is emitted under by a call that declares what it is: the data's date
#: (`dataset`), a choice the analysis made (`parameter`), the version of software it ran on
#: and the release of a dictionary it coded with, which a year can be ("ICD-10 2019").
_DECLARED = frozenset({"dataset", "parameter", "software", "dictionary"})


def is_typed_date(value: Value) -> bool:
    """Whether `value` is a date of the data emitted as a string rather than declared with
    `dataset()`: typed, or computed and then made text, which the gate cannot tell apart.

    A date the analysis declares one of an event in the world, `dates="event"`, the day a law
    took effect, is no date of the data, whatever its sentence says of them: the words of the
    sentence were all the gate had, and "which then covered 6 ingredients" made the date a
    law was widened on the data's (Drug_Japan D38)."""
    if value.role in _DECLARED or value.dates == EVENT or not isinstance(value.value, str):
        return False
    return parse_iso(value.value) is not None or read_written(value.display) is not None


def data_dates(files: list[tuple[Path, str, list]], namespace: dict[str, Value]) -> Report:
    """Each binding of a typed date in a sentence that says the data were extracted, or what
    period they cover."""
    report = Report()
    for path, text, located in files:
        read = blank_comments(text) if "<!--" in text else text
        stops = sentence_stops(read)
        by_sentence: dict[int, list] = {}
        for placeholder, sentence in located:
            by_sentence.setdefault(sentence, []).append(placeholder)
        for placeholders in by_sentence.values():
            typed = [p for p in placeholders
                     if (v := namespace.get(p.ref)) is not None and is_typed_date(v)]  # fmt: skip
            says = _SAYS.search(_words(read, stops, placeholders)) if typed else None
            if says is None:
                continue
            for placeholder in typed:
                report = report.with_findings(
                    _typed(placeholder, namespace[placeholder.ref], path, says.group())
                )
    return report


def _words(read: str, stops: list[int], placeholders: list) -> str:
    """The words of the sentence the bindings stand in, with each binding blanked, every
    other binding in it, and each citation's key. The words around a key in its brackets are
    kept, and a braced key, `@{...}`, is not blanked (DESIGN.md, Known gaps)."""
    first = min(p.start for p in placeholders)
    last = max(p.end for p in placeholders)
    before = bisect_left(stops, first)
    opens = stops[before - 1] + 1 if before else 0
    after = bisect_left(stops, last)
    closes = stops[after] + 1 if after < len(stops) else len(read)
    pieces, at = [], opens
    for placeholder in sorted(placeholders, key=lambda p: p.start):
        pieces.append(read[at : placeholder.start])
        at = placeholder.end
    pieces.append(read[at:closes])
    return _NOT_WORDS.sub(" ", " ".join(pieces))


def _typed(placeholder, value: Value, path: Path, word: str) -> Finding:
    """The warning, naming the word of the sentence that read the date as the data's: the
    author who saw only the warning reworded a correct sentence until it went (Drug_Japan
    D38)."""
    return Finding(
        gate=GATE,
        code="data-date-not-declared",
        severity=WARN,
        message=say(
            "{raw} is a date of the data emitted as a string, "
            "{display}, and nothing ties it to the data it dates: its sentence says "
            "{word}",
            raw=placeholder.raw,
            display=repr(value.display),
            word=repr(" ".join(word.split())),
        ),
        path=path,
        line=placeholder.line,
        col=placeholder.col,
        span=(placeholder.start, placeholder.end),
        hint='declare the data with em.dataset("<name>", "<file>", extracted="2024-03-01", '
        'covers=(...), fingerprint=...) and bind {{results.dataset.<name>.extracted}}: the '
        "date is then pinned to the file, and data extracted again need a date of their own. "
        "A year computed from the data is emitted as a number, em.value(key, int(...)) in "
        "Python or em$value(key, min(d$year)) in R, which prints it with no separator and is "
        "not warned of. A date the study chose rather than one of the data is a parameter, "
        "em.parameter(). A date of an event in the world, the day a law took effect, is "
        'declared so where it is emitted, em.value(key, "2023-04-01", display="1 April '
        '2023", dates="event") in Python or em$value(..., dates = "event") in R, and is not '
        "warned of",
    )


def dates_in_english(namespace: dict[str, Value], english: str | None) -> Report:
    """Each dataset date printed otherwise than the English the paper declares prints it. A
    paper that declares none prints day, month, year (Basile, 2026-10-23)."""
    # `str`: a list typed there, which the schema refuses, is said as it was typed.
    declares = (say("declares {english}", english=str(english)) if english
                else say("declares no English"))  # fmt: skip
    report = Report()
    for value in namespace.values():
        is_date = value.role == "dataset" and value.key.rsplit(".", 1)[-1] in DATE_PARTS
        dated = parse_iso(value.value) if is_date else None
        if dated is None or value.display == written(dated, english):
            continue
        source = value.source.name if value.source else say("the results")
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="dataset-date-english",
                severity=WARN,
                message=say(
                    "results.{key} is printed {display}, and paper.yaml "
                    "{declares}, which prints {written}",
                    key=value.key,
                    display=repr(value.display),
                    declares=declares,
                    written=repr(written(dated, english)),
                ),
                path=value.source,
                hint=say(
                    "run again the analysis that wrote {source}: the emitter reads the "
                    "English when it runs",
                    source=source,
                ),
            )
        )
    return report
