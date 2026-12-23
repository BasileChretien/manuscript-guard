"""G7L — the literature chain, verified rather than trusted.

Every ledger entry carries a verbatim quote and the value it supports. Two questions follow
and both have machine-checkable answers:

1. **Is the quote actually in the stored source?** If not, either the source was replaced
   or the quote was reconstructed from memory. Both are how a number that no paper contains
   ends up cited to a paper.
2. **Is the value actually in the quote?** A quote that does not contain the number it is
   offered as evidence for is not evidence for it.

Together these verify the chain from manuscript to published sentence without anyone
re-reading the paper. That is the strongest thing this toolkit can say about a number it
did not compute.

Attestations are held to a different and stricter rule. An entry in `attested.yaml` says a
*person* read something the toolkit could not, and takes responsibility for it. A language
model cannot do that, so it may not sign one.
"""

from __future__ import annotations

import re

from manuscript_guard.contracts.literature import ABSTRACT_ONLY, ATTESTED, Literature
from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import INFO, WARN, Finding, Report
from manuscript_guard.literature.placement import why_not_found
from manuscript_guard.literature.sources import (
    WORDS_BESIDE,
    UnreadableSource,
    contains,
    normalise,
    quote_found,
    read_unfolded,
    states_value,
    times_stated,
    words_beside,
)
from manuscript_guard.said import say
from manuscript_guard.stats.granularity import (
    as_mean,
    as_spread,
    binary_described,
    binary_possible,
    places,
    possible,
    sd_described,
    sd_possible,
    sd_unassessed,
)
from manuscript_guard.stats.granularity import described as described_mean
from manuscript_guard.stats.intervals import (
    ASYMMETRY,
    asymmetry,
    described_against,
    described_asymmetry,
    described_outside,
    outside_interval,
    p_against,
    reported_intervals,
)
from manuscript_guard.stats.reported import described, judge, reported_tests

GATE = "G7"

# A model may draft an attestation for a person to sign; it may not be the signatory.
#
# `ai\b` used to be on this list, and it refuses `attested_by: "Ai Tanaka"` — a common
# Japanese given name, and this toolkit is written at a Japanese university. Refusing a real
# co-author's signature is a worse failure than the one the entry was guarding against: the
# names it would have caught ("AI", "AI assistant") are covered by the standalone forms
# below, and anyone setting out to sign as a model can write any name at all. The
# list is a guard against the careless case, not the determined one, and it should not
# insult people to do that job.
_MODEL_NAME = re.compile(
    # The agent tools the plugin runs in, and the models they run (round 1 of #374).
    r"\b(claude|gpt|chatgpt|o[1-4]\b|gemini|llama|mistral|copilot|codex|sonnet|opus|haiku|"
    r"anthropic|openai|deepseek|qwen|grok|llm)\b"
    # Standalone words only: "an AI", "a bot", "assistant". Never as part of a name.
    r"|(?<![\w-])(?:bot|assistant|artificial\s+intelligence)(?![\w-])"
    # The acronym is case-sensitive, which is the whole point: AI is a machine, Ai is a name.
    r"|(?-i:(?<![\w-])A\.?I\.?(?![\w.-]))",
    re.IGNORECASE,
)


def check_literature_chain(project: Project, literature: Literature) -> Report:
    """Each value ends in one verdict: verified, unverifiable or failed, or it is attested.

    The counts say which, and `literature_verified + literature_unverifiable +
    literature_failed + literature_attested` is `literature_values`. A value with no stored
    source to read used to be passed over: it was counted in none of these, reported by
    nothing, and the run said everything it had checked was verified.
    """
    from manuscript_guard.literature.away import away

    report = Report()
    root = project.path("literature")
    kept = away(project)
    verified = 0
    unverifiable = 0
    failed = 0
    # A quote two values rest on is the same sentence of the source: its numbers are judged
    # once, under the first key (round 1 of #285).
    judged: set[str] = set()

    for key, value in sorted(literature.values.items()):
        detail = value.detail or {}

        if value.origin == ATTESTED:
            report = report.merge(_check_attestation(key, value, detail))
            continue

        source_file = str(detail.get("source_file") or "").strip()
        quote = detail.get("quote", "")
        path = root / source_file
        # A recorded copy git ignores, not on this computer: `_sources_exist` notes it
        # (literature-source-not-here). Only the quote's being in the copy waits for it; what
        # reads the ledger alone runs here too.
        here = not (source_file and not path.exists() and kept.holds(source_file))
        if here and (not source_file or not path.exists()):
            # `_sources_exist` reports both as literature-source-missing; one finding is
            # enough. The value was checked against nothing, so it is not verified.
            failed += 1
            continue

        try:
            text = read_unfolded(path) if here else ""
        except UnreadableSource as exc:
            unverifiable += 1
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="source-unreadable",
                    severity=WARN,
                    message=say("{key}: {why}", key=key, why=str(exc)),
                    path=value.source,
                    hint="the quote cannot be verified against a source nothing can read",
                )
            )
            continue

        if here and not quote_found(path, quote, text):
            failed += 1
            # What the source holds of the quote, and what stands in the way: said, and
            # deciding nothing (`literature/placement.py`).
            why = why_not_found(path, quote)
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="quote-not-in-source",
                    message=say(
                        "{key}: the recorded quote does not appear in {file}; {why}" if why
                        else "{key}: the recorded quote does not appear in {file}",
                        key=key, file=source_file, why=why,
                    ),  # fmt: skip
                    path=value.source,
                    context=quote[:140],
                    hint="copy the sentence from the source rather than retyping it; if the "
                    "source was replaced, re-extract the value",
                )
            )
            continue

        if not states_value(quote, value.display, detail.get("calendar")):
            failed += 1
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="value-not-in-quote",
                    message=say(
                        "{key}: {display} does not appear in the quote that is "
                        "offered as evidence for it",
                        key=key,
                        display=repr(value.display),
                    ),
                    path=value.source,
                    context=quote[:140],
                    hint="quote the sentence that states the value, or record the value as "
                    "the source writes it",
                )
            )
            continue

        table = _table_row(key, value, detail, quote, text if here else None)
        if table.findings:
            failed += 1
            report = report.merge(table)
            continue

        if here:
            verified += 1
        else:
            unverifiable += 1
        if quote not in judged:
            judged.add(quote)
            report = report.merge(_tests_in_quote(key, value, quote))
        report = report.merge(_whole_number_mean(key, value, detail))
        report = report.merge(_whole_number_sd(key, value, detail))
        report = report.merge(_binary_mean(key, value, detail))
        beside = _words_shown(quote, value.display, detail)
        report = report.merge(_stated_once(key, value, detail, quote))
        if len(beside) < WORDS_BESIDE:
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="quote-too-short",
                    severity=WARN,
                    message=say(
                        "{key}: the quote holds {count} word(s) beside "
                        "{display}, which shows only that the value is in the source",
                        key=key,
                        count=len(beside),
                        display=repr(value.display),
                    ),
                    path=value.source,
                    context=quote[:140],
                    hint="quote the sentence that says what the value is of: the measure, the "
                    "population and the outcome; where the quote is a table's row, record its "
                    "label as `row:` and its column's heading as `column:`, as the source "
                    "prints them",
                )
            )
        if detail.get("depth") == ABSTRACT_ONLY:
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="value-from-abstract",
                    severity=INFO,
                    message=say("{key} comes from an abstract, not a full text", key=key),
                    path=value.source,
                    hint="fine to keep; worth knowing before it is quoted precisely in the "
                    "Discussion",
                )
            )

    return report.with_counts(
        literature_verified=verified,
        literature_unverifiable=unverifiable,
        literature_failed=failed,
    )


def _table_row(key: str, value, detail: dict, quote: str, text: str | None) -> Report:
    """A quote recorded as a table's row (`row:`, `column:`): its label is in the quote, and
    its column's heading in the source, where the source is here to read. A row of a table
    holds a label and its numbers, and no four words beside one could ever be found in it
    (HTA B3)."""
    row, column = str(detail.get("row") or ""), str(detail.get("column") or "")
    findings = []
    if row and not contains(quote, row):
        findings.append(Finding(
            gate=GATE, code="row-not-in-quote",
            message=say("{key}: the row's label {label} is not in the quote", key=key,
                        label=repr(row)),
            path=value.source, context=quote[:140],
            hint="quote the row from its label, or record the label as the source prints it",
        ))  # fmt: skip
    if column and text is not None and not contains(text, column):
        findings.append(Finding(
            gate=GATE, code="column-not-in-source",
            message=say(
                "{key}: the column's heading {heading} is not in the source",
                key=key,
                heading=repr(column),
            ),
            path=value.source, context=column[:140],
            hint="copy the heading from the source, as its text gives it, rather than retyping it",
        ))  # fmt: skip
    return Report().with_findings(*findings) if findings else Report()


def _words_shown(quote: str, display: str, detail: dict) -> list[str]:
    """The words that show what a value is of: its quote's beside it, and the heading of its
    column where the quote is a table's row (HTA B3)."""
    return (words_beside(quote, display, detail.get("calendar"))
            + words_beside(str(detail.get("column") or ""), ""))  # fmt: skip


def _stated_once(key: str, value, detail: dict, quote: str) -> Report:
    """A table's row that states its value more than once: which column the value is from,
    the row alone does not say (HTA B3)."""
    if not (detail.get("row") or detail.get("column")):
        return Report()
    cells = _cells_of(quote, str(detail.get("row") or ""))
    times = times_stated(cells, value.display, detail.get("calendar"))
    if times < 2:
        return Report()
    return Report().with_findings(Finding(
        gate=GATE, code="value-twice-in-row", severity=WARN,
        message=say(
            "{key}: the row quoted states {display} {times} times, and which "
            "column the value is from it does not show",
            key=key,
            display=repr(value.display),
            times=times,
        ),
        path=value.source, context=quote[:140],
        hint="say which column it is in `column:`, and check the value is the cell under it",
    ))  # fmt: skip


def _cells_of(quote: str, row: str) -> str:
    """A table's row without its label, whose own number, "Grade 3 neutropenia" or
    "COVID-19", is no cell of the row (review round 1 of #1057); the quote whole where the
    label is not in it."""
    text, label = normalise(quote), normalise(row)
    found = re.search(re.escape(label), text, re.IGNORECASE) if label else None
    if found is None:
        return quote
    return text[: found.start()] + " " + text[found.end() :]


def _tests_in_quote(key: str, value, quote: str) -> Report:
    """A quote whose statistic and P disagree: the source's own numbers do not agree with
    each other, and the value taken from them may be the wrong one of the two."""
    findings = []
    for test in reported_tests(quote):
        verdict = judge(test)
        if verdict is None or not verdict.inconsistent:
            continue
        findings.append(
            Finding(
                gate=GATE,
                code="quote-p-inconsistent",
                severity=WARN,
                message=say(
                    "{key}: in the source, {said}",
                    key=key,
                    said=described(test, verdict),
                ),
                path=value.source,
                context=quote[:140],
                hint="the source may carry a misprint; read its tables before citing a value "
                "this sentence supports",
            )
        )
    for interval in reported_intervals(quote):
        share = asymmetry(interval)
        verdict = p_against(interval)
        said = []
        if outside_interval(interval):
            said.append(("quote-interval-excludes-estimate", described_outside(interval)))
        if share is not None and share > ASYMMETRY:
            said.append(("quote-interval-asymmetric", described_asymmetry(interval, share)))
        if verdict is not None:
            said.append(("quote-p-against-interval", described_against(interval, verdict)))
        findings += [
            Finding(
                gate=GATE,
                code=code,
                severity=WARN,
                message=say("{key}: in the source, {said}", key=key, said=message),
                path=value.source,
                context=quote[:140],
                hint="the source may carry a misprint; read its tables before citing a value "
                "this sentence supports",
            )
            for code, message in said
        ]
    return Report(tuple(findings))


def _whole_number_mean(key: str, value, detail: dict) -> Report:
    """A value the ledger says is a mean of whole numbers, held to the n it gives: a mean
    no whole total over n gives is a misprint in the source, or n is not what it says
    (`stats/granularity.py`)."""
    declared = detail.get("mean_of_whole_numbers")
    if not isinstance(declared, dict):
        return Report()
    # Whole counts, though YAML may give "28.0", which the schema takes for an integer
    # (round 1 of #331: the float reached the arithmetic and raised).
    n, items = int(declared["n"]), int(declared.get("items", 1))
    mean = as_mean(value.display)
    verdict = None if mean is None else possible(mean, n, items)
    if verdict is True:
        return Report()
    if verdict is False:
        return Report((
            Finding(
                gate=GATE,
                code="quote-mean-not-possible",
                severity=WARN,
                message=say(
                    "{key}: in the source, {said}",
                    key=key,
                    said=described_mean(mean, n, items),
                ),
                path=value.source,
                context=str(detail.get("quote", ""))[:140],
                hint="the source may carry a misprint, or the mean may be of fewer people "
                "than its n (those with data); read its tables before citing it",
            ),
        ))  # fmt: skip
    if mean is None:
        why = say("{display} is not printed as a decimal number", display=repr(value.display))
        # The mean can be tested, written alone (round 1 of #331: the hint said there was
        # nothing to do).
        hint = "record the mean alone as the value's display, \"3.47\", to have it tested"
    else:
        shown = places(mean)
        why = say(
            "any mean printed to {places} place can be one of {n} whole numbers" if shown == 1
            else "any mean printed to {places} places can be one of {n} whole numbers",
            places=shown, n=n * items,
        )  # fmt: skip
        hint = "nothing to do; the test has power only where some mean printed to those " \
            "places is no whole total over n, which needs fewer numbers than 10 to the power " \
            "of the places"  # fmt: skip
    return Report((
        Finding(
            gate=GATE,
            code="quote-mean-not-assessable",
            severity=INFO,
            message=say(
                "{key}: whether it can be a mean of whole numbers is not assessable: {why}",
                key=key,
                why=why,
            ),
            path=value.source,
            hint=hint,
        ),
    ))  # fmt: skip


def _whole_number_sd(key: str, value, detail: dict) -> Report:
    """The SD a `mean_of_whole_numbers` detail gives beside its n, held to the value as its
    mean by GRIMMER (`stats/granularity.py`). Not where GRIM finds the mean impossible,
    which `_whole_number_mean` says, nor where the value is not a decimal, which it says
    too."""
    declared = detail.get("mean_of_whole_numbers")
    if not isinstance(declared, dict) or declared.get("sd") is None:
        return Report()
    n, items = int(declared["n"]), int(declared.get("items", 1))
    mean, sd = as_mean(value.display), as_spread(str(declared["sd"]))
    if mean is None or possible(mean, n, items) is False:
        return Report()
    quote = str(detail.get("quote", ""))
    why = _spread_unread(sd, quote, "mean_of_whole_numbers")
    verdict = None if why else sd_possible(mean, sd, n, items)
    if verdict is True:
        return Report()
    if verdict is False:
        return _quote_finding(key, value, quote, "quote-sd-not-possible",
                              say("in the source, {said}",
                                  said=sd_described(mean, sd, n, items)))  # fmt: skip
    return _quote_note(key, value, "quote-sd-not-assessable",
                       say("whether its SD can go with it for whole numbers is not assessable: "
                           "{why}", why=why or sd_unassessed(mean, n, items)))  # fmt: skip


def _binary_mean(key: str, value, detail: dict) -> Report:
    """A value the ledger says is the mean of numbers each 0 or 1 (`mean_of_binary_data`),
    held with the SD it gives to each other and to its n by DEBIT
    (`stats/granularity.py`): a pair no count of ones gives is a misprint in the source,
    or n is not what it says."""
    declared = detail.get("mean_of_binary_data")
    if not isinstance(declared, dict):
        return Report()
    n = int(declared["n"])
    mean, sd = as_mean(value.display), as_spread(str(declared.get("sd", "")))
    quote = str(detail.get("quote", ""))
    why = (say("{display} is not printed as a decimal number", display=repr(value.display))
           if mean is None
           else _spread_unread(sd, quote, "mean_of_binary_data"))  # fmt: skip
    verdict = None if why else binary_possible(mean, sd, n)
    if verdict is True:
        return Report()
    if verdict is False:
        return _quote_finding(key, value, quote, "quote-binary-not-possible",
                              say("in the source, {said}",
                                  said=binary_described(mean, sd, n)))  # fmt: skip
    return _quote_note(key, value, "quote-binary-not-assessable",
                       say("whether it and its SD can be those of numbers each 0 or 1 is not "
                           "assessable: {why}", why=why or _MANY_ONES))  # fmt: skip


#: Why DEBIT says nothing where it would try more than 100,000 counts of ones.
_MANY_ONES = say("more than 100,000 counts of ones would be tried")


def _spread_unread(sd: str | None, quote: str, detail: str) -> str | None:
    """Why an SD a detail gives cannot be held to anything: it is not printed as a decimal,
    or the quote does not print it, so it is not the source's; None where it can."""
    if sd is None:
        return say('the SD {detail} gives is not printed as a decimal, "1.20" in quotes',
                   detail=detail)  # fmt: skip
    if not re.search(rf"(?<![\d.]){re.escape(sd)}(?![\d])", quote):
        return say("the SD {detail} gives, {sd}, is not in the quote", detail=detail, sd=sd)
    return None


def _quote_finding(key: str, value, quote: str, code: str, said: str) -> Report:
    return Report((
        Finding(
            gate=GATE, code=code, severity=WARN,
            message=say("{key}: {said}", key=key, said=said), path=value.source,
            context=quote[:140],
            hint="the source may carry a misprint, or the mean may be of fewer people than "
            "its n (those with data); read its tables before citing it",
        ),
    ))  # fmt: skip


def _quote_note(key: str, value, code: str, said: str) -> Report:
    return Report((
        Finding(
            gate=GATE, code=code, severity=INFO,
            message=say("{key}: {said}", key=key, said=said), path=value.source,
            hint="record the mean alone as the value's display, and the SD as the quote "
            "prints it, in quotes (sd: \"1.20\"), to have them tested",
        ),
    ))  # fmt: skip


def _check_attestation(key: str, value, detail: dict) -> Report:
    """An attestation must be signed by a person, and say something."""
    report = Report()
    attester = str(detail.get("attested_by") or "").strip()

    if not attester:
        # As the literature-verify skill leaves an entry it drafts: the value is read, so the
        # paper reads as it will, and this one finding stands until the person signs it. It
        # was refused by the schema, twice, and every binding to the file failed as a key
        # that does not exist (HTA B1 and B2).
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="attestation-unsigned",
                message=say(
                    "{key}: nobody has signed this attestation in {file}: attested_by is empty",
                    key=key,
                    file=value.source.name,
                ),
                path=value.source,
                hint="the person who read the source confirms the entry and writes their own "
                "name in attested_by; a model may draft it, and name itself in entered_by, "
                "but may not sign it",
            )
        )
    elif _MODEL_NAME.search(attester):
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="attestation-not-human",
                message=say(
                    "{key}: {name} cannot sign an attestation",
                    key=key,
                    name=repr(attester),
                ),
                path=value.source,
                hint="attested.yaml records that a person read a source the toolkit could "
                "not retrieve, and takes responsibility for the value. A model may draft "
                "the entry; a named person must sign it",
            )
        )

    statement = str(detail.get("statement", "")).strip()
    if len(statement.split()) < 8:
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="attestation-thin",
                severity=WARN,
                message=say("{key}: the attestation says very little", key=key),
                path=value.source,
                context=statement[:120],
                hint="say what was read and why it could not be stored, so a reader in two "
                "years can judge the value without asking you",
            )
        )

    return report
