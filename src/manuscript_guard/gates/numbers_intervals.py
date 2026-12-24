"""G2 of an interval: quoted whole, in order, and the estimate inside it.

An interval the analysis publishes is an estimate and two bounds. The text quotes all
three or says why not (`quoted_whole`), the lower before the upper (`_interval_order`),
and what the analysis declared holds together (`_declared_intervals`): each bound names an
estimate there is, once, lower below upper, the estimate between them. `numbers.py` has the
gate that calls these (`check_numbers`).
"""

from __future__ import annotations

from bisect import bisect_left
from dataclasses import replace
from pathlib import Path

from manuscript_guard.contracts.values import Value
from manuscript_guard.findings import WARN, Finding, Report
from manuscript_guard.gates.labels import sentence_stops
from manuscript_guard.gates.numbers_said import GATE
from manuscript_guard.keys import NONE, in_supplement, placed
from manuscript_guard.said import say
from manuscript_guard.text.masking import blank_comments

#: A sentence, for judging whether two bindings are quoted as one interval. Line breaks do
#: not end one: every manuscript here is hard-wrapped.
_STOPS = ".!?"


def _sentence(text: str, ends: list[int], start: int) -> int:
    """Which sentence of `text` the binding at `start` is in: how many end before it.

    `ends` is where the sentences of the whole text end, found once for the file. The count
    was a search from the top of the file for every bound, stopped at the binding: quadratic
    in the bounds of a file, 186 s for 20,000 of them. Stopped there, the search took the
    binding for the end of the text, so a stop typed against a binding ended a sentence
    with no white space after it. It still does, for that binding alone, which is what the
    last line adds: the bounds are grouped as they were, and DESIGN.md has the limit under
    Known gaps.
    """
    before = bisect_left(ends, start - 1)
    return before + 1 if start and text[start - 1] in _STOPS else before


def _interval_order(placeholders, namespace: dict[str, Value], path: Path, text: str) -> Report:
    """The bounds of one interval must be quoted low first.

    `{{results.ror.ci_high}} to {{results.ror.ci_low}}` resolves cleanly: both keys exist,
    neither is a literal, every gate passes — and the paper prints "3.84 (95% CI 7.02 to
    2.10)". Three keys named point, ci_low and ci_high are three unrelated numbers as far as
    any check is concerned, which is why `interval()` records which end each bound is.

    The table path has refused a typed composite cell since round two, on the grounds that
    "a point estimate and its bounds can be transposed and still pass". Prose is where that
    sentence actually gets written.

    Judged per sentence, because two intervals quoted in successive sentences say nothing
    about each other, and a paper may legitimately give the upper bound alone. And per level
    within a sentence, because "3.84 (95% CI 2.10 to 7.02; 90% CI 2.51 to 5.87)" is one
    sentence carrying two intervals, and the 90% lower bound follows the 95% upper one
    perfectly correctly.
    """
    report = Report()
    quoted = [
        (placeholder, namespace[placeholder.ref])
        for placeholder in placeholders
        if placeholder.is_value and placeholder.ref in namespace
    ]
    bounds = [(placeholder, value) for placeholder, value in quoted if value.bounds]
    if not bounds:
        return report
    # The sentences are read where `parse` read the bindings: with each HTML comment
    # blanked. Pandoc drops a comment. Read as typed, a stop inside one ended a sentence
    # between two bounds, and a reversal there passed and was printed; and a stop with a
    # comment typed against it ended none, so the bounds of two sentences were compared.
    read = blank_comments(text) if "<!--" in text else text
    ends = sentence_stops(read)
    by_sentence: dict[int, list] = {}
    for placeholder, value in bounds:
        sentence = _sentence(read, ends, placeholder.start)
        by_sentence.setdefault(sentence, []).append((placeholder, value))

    for group in by_sentence.values():
        seen: dict[str, int] = {}
        for placeholder, value in group:
            if value.bound is None:
                continue
            # First mention wins. The guard used to read `value.bound in seen` while the keys
            # were `"{bounds}:{bound}"`, so it never matched and every later mention
            # overwrote the position. That cut both ways: a correctly ordered interval whose
            # lower bound is restated later in the same sentence — "2.10 to 7.02, and the
            # lower bound of 2.10 excludes unity" — was reported as reversed, and a genuinely
            # reversed one restated the other way round went unreported.
            seen.setdefault(f"{value.bounds}@{value.level or ''}:{value.bound}", placeholder.start)
        # In the order each interval is first quoted. They were walked as a set, whose order
        # the hash seed of the process decides: two intervals reversed on one line changed
        # places in the report from one run of `check` to the next.
        intervals = dict.fromkeys((value.bounds, value.level or "") for _p, value in group)
        for estimate, level in intervals:
            low = seen.get(f"{estimate}@{level}:low")
            high = seen.get(f"{estimate}@{level}:high")
            if low is None or high is None or low < high:
                continue
            named = say("the {level} interval", level=level) if level else say("the interval")
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="interval-reversed",
                    message=say(
                        "{named} around {estimate} is quoted upper bound first, "
                        "so it will print backwards",
                        named=named,
                        estimate=estimate,
                    ),
                    path=path,
                    line=text.count("\n", 0, high) + 1,
                    hint="write the lower bound first; both bindings resolve either way, "
                    "which is why nothing else catches this",
                    subject=f"{estimate}@{level}", at=high,
                    sentence=placed(text, high, in_supplement(path)),
                )
            )
    return report


def in_sentences(placeholders, text: str) -> list:
    """Each value binding of a file, with the sentence it stands in, as `_interval_order`
    reads sentences: each HTML comment blanked, a line break no end of one, and the stop of
    "s.d.", "s.e." or "s.e.m." none where the sentence goes on, as `labels` reads them
    (round 2 of #327: a P value after "s.e." was cut from its estimate)."""
    read = blank_comments(text) if "<!--" in text else text
    ends = sentence_stops(read)
    return [
        (placeholder, _sentence(read, ends, placeholder.start))
        for placeholder in placeholders
        if placeholder.is_value
    ]


def _intervals(namespace: dict[str, Value]) -> dict[tuple[str, str], dict[str, str]]:
    """Each interval the results declare, whole: (estimate, level) to the binding of each end."""
    found: dict[tuple[str, str], dict[str, str]] = {}
    for value in namespace.values():
        if value.bounds and value.bound in ("low", "high"):
            estimate = f"{value.namespace}.{value.bounds}"
            ends = found.setdefault((estimate, value.level or ""), {})
            ends[value.bound] = f"{value.namespace}.{value.key}"
    return {interval: ends for interval, ends in found.items() if len(ends) == 2}


def quoted_whole(files: list[tuple[Path, str, list]], namespace: dict[str, Value]) -> Report:
    """A statistic quoted with what it belongs to, and an interval quoted whole somewhere.

    Which bindings sit together in a sentence, and nothing else: the text is not read for
    what it says. A p value that names its estimate (`of`) is quoted in a sentence that
    binds the estimate; a share that names its counts (`of`, `over`) in one that binds
    either count, "n/N (%)" and not a percentage alone. And an estimate emitted with an
    interval is quoted with both its bounds in one sentence at least once. Warnings: a
    sentence may rightly give a p value again a line after its estimate.
    """
    report = Report()
    intervals = _intervals(namespace)
    whole: set[tuple[str, str]] = set()
    first: dict[tuple[str, str], tuple[Path, int]] = {}
    for path, text, located in files:
        by_sentence: dict[int, set[str]] = {}
        for placeholder, sentence in located:
            by_sentence.setdefault(sentence, set()).add(placeholder.ref)
        for placeholder, sentence in located:
            value = namespace.get(placeholder.ref)
            # The binding's own line: counting from the top for each was quadratic (round 1
            # of #267).
            line = placeholder.line
            for interval, ends in intervals.items():
                if placeholder.ref in (interval[0], *ends.values()):
                    first.setdefault(interval, (path, line))
            # A spread names what it is of too, and is no p value: its label is read by
            # `labels`, and an SD in a sentence of its own is not quoted alone (#327).
            if value is None or not value.of or value.spread:
                continue
            belongs = [f"{value.namespace}.{name}" for name in (value.of, value.over) if name]
            # A name nothing emits is said whatever the sentence holds: a share whose `of` is
            # misspelt, quoted beside its `over`, passed (round 1 of #343). One the sentence
            # binds is an unresolved binding already, and said once (round 2).
            missing = [name for name in belongs
                       if name not in namespace and name not in by_sentence[sentence]]  # fmt: skip
            if not missing and set(belongs) & by_sentence[sentence]:
                continue
            report = report.with_findings(replace(
                _alone(value, belongs, missing, path, line), at=placeholder.start,
                sentence=placed(text, placeholder.start, in_supplement(path))))  # fmt: skip
        for interval, ends in intervals.items():
            if any(set(ends.values()) <= refs for refs in by_sentence.values()):
                whole.add(interval)
    for (estimate, level), (path, line) in sorted(first.items()):
        if (estimate, level) in whole:
            continue
        named = say("its {level} interval", level=level) if level else say("its interval")
        report = report.with_findings(
            Finding(
                gate=GATE,
                code="interval-not-quoted-whole",
                severity=WARN,
                message=say(
                    "{estimate} is quoted, and no sentence quotes both bounds of {named}",
                    estimate=estimate,
                    named=named,
                ),
                path=path,
                line=line,
                hint="quote the estimate with both bounds in one sentence at least once: "
                "{{results.<key>.point}} (95% CI {{results.<key>.ci_low}} to "
                "{{results.<key>.ci_high}})",
                # One for the paper: no sentence quotes it whole.
                subject=f"{estimate}@{level}", sentence=NONE,
            )
        )
    return report


def _alone(
    value: Value, belongs: list[str], missing: list[str], path: Path, line: int
) -> Finding:
    """A statistic quoted in a sentence that binds nothing it belongs to; or, where what it
    names is nothing the analysis emits, that (round 1 of #267: it was said to be quoted
    alone on every quote, whatever the sentence held)."""
    if missing:
        said = say(
            "{key} names {missing} as what it belongs to, which nothing emits",
            key=f"{value.namespace}.{value.key}",
            missing=missing,
        )
        hint = "name in `of` and `over` keys the analysis emits, or emit them"
    elif value.over:
        said = say(
            "the share {key} is quoted with neither of its counts",
            key=f"{value.namespace}.{value.key}",
        )
        hint = "quote the counts beside it, n/N (%), each bound"
    else:
        said = say(
            "{key} is quoted without {tested}, which it tests",
            key=f"{value.namespace}.{value.key}",
            tested=belongs[0],
        )
        hint = "quote the estimate in the same sentence, bound"
    return Finding(
        gate=GATE,
        code="quoted-alone",
        severity=WARN,
        message=said,
        path=path,
        line=line,
        context=", ".join(belongs),
        hint=hint,
        # The value quoted alone; its caller gives the sentence it is quoted in.
        subject=f"{value.namespace}.{value.key}",
    )


def _declared_intervals(namespace: dict[str, Value]) -> Report:
    """A bound must bracket the estimate it says it bounds.

    `interval()` already refuses `low <= point <= high` when it fails — but only there, and
    the results fragment is a contract with three other writers: `value(bounds=…)` called
    directly, the R emitter, and a hand-edited JSON file. Any of them could publish

        ror.point 12.00, ror.ci_low 2.10, ror.ci_high 7.02

    and `check` was silent, because the bracketing lived in one Python helper rather than in
    the file every gate reads. A point estimate outside its own confidence interval is the
    single most visible arithmetic error a reader can catch in a disproportionality paper.

    Checked here rather than at load time so it reads as a finding an author can see beside
    the others, and so one broken interval does not stop the rest of the run.

    Grouped by `(estimate, level)`, so an estimate carrying a 90% interval beside its 95% one
    has two intervals checked rather than one interval with four ends. Both must bracket the
    estimate; neither is compared with the other, because a 90% interval nested inside a 95%
    one is correct.
    """
    report = Report()
    intervals: dict[tuple[str, str], dict[str, Value]] = {}
    for value in namespace.values():
        if not value.bounds or not value.bound:
            continue
        target = f"{value.namespace}.{value.bounds}"
        if target not in namespace:
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="bound-dangling",
                    message=say(
                        "{key} declares itself a bound of {bounds}, which no source publishes",
                        key=repr(value.key),
                        bounds=repr(value.bounds),
                    ),
                    path=value.source,
                    hint="emit the estimate and its interval together with interval(), which "
                    "writes all three keys and cannot get this wrong",
                    # Of the results, not of a sentence: keyed by the value (`keys`).
                    subject=f"{value.namespace}.{value.key}", sentence=NONE,
                )
            )
            continue
        ends = intervals.setdefault((target, value.level or ""), {})
        if value.bound in ends:
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="bound-duplicated",
                    message=say(
                        "{first} and {second} both declare themselves the {level} {bound} bound "
                        "of {bounds}"
                        if value.level
                        else "{first} and {second} both declare themselves the {bound} bound of "
                        "{bounds}",
                        first=repr(ends[value.bound].key),
                        second=repr(value.key),
                        level=value.level,
                        bound=value.bound,
                        bounds=repr(value.bounds),
                    ),
                    path=value.source,
                    hint="one of the two is the other end; an interval has one of each. A "
                    "second interval on the same estimate needs its own `level=`",
                    subject=f"{value.namespace}.{value.key}", sentence=NONE,
                )
            )
            continue
        ends[value.bound] = value

    for (target, level), ends in sorted(intervals.items()):
        point = namespace[target]
        about = say(
            "the {level} interval around {key}" if level else "the interval around {key}",
            level=level,
            key=repr(point.key),
        )
        low, high = ends.get("low"), ends.get("high")
        declared = [v for v in (point, low, high) if v is not None]
        # A bound of something that is not a number cannot be compared, and saying nothing
        # would make that indistinguishable from having compared it — the failure this whole
        # section exists to remove one level down.
        unusable = [
            v.key
            for v in declared
            if isinstance(v.value, bool) or not isinstance(v.value, (int, float))
        ]
        if unusable:
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="bound-uncheckable",
                    message=say(
                        "{interval} cannot be checked: {unusable} is not a number",
                        interval=about,
                        unusable=sorted(unusable),
                    ),
                    path=point.source,
                    hint="emit the estimate and its bounds as numbers with `digits=`; a value "
                    "already rendered as a string cannot be compared with anything",
                    subject=f"{target}@{level}", sentence=NONE,
                )
            )
            continue
        if low is not None and high is not None and float(low.value) > float(high.value):
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="interval-inverted",
                    message=say(
                        "{interval} runs {low} to {high}: its lower bound is above its upper "
                        "bound",
                        interval=about,
                        low=low.display,
                        high=high.display,
                    ),
                    path=low.source or point.source,
                    hint="the two are swapped at the point they are computed; naming them "
                    "low and high in the analysis does not make them so",
                    subject=f"{target}@{level}", sentence=NONE,
                )
            )
            continue
        for end, value in ((say("low"), low), (say("high", "an interval's upper end"), high)):
            if value is None:
                continue
            outside = (
                float(value.value) > float(point.value)
                if end == "low"
                else float(value.value) < float(point.value)
            )
            if not outside:
                continue
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="estimate-outside-interval",
                    message=say(
                        "{key} is {estimate}, outside its {level} interval: the {end} bound is "
                        "{bound}"
                        if level
                        else "{key} is {estimate}, outside its own interval: the {end} bound is "
                        "{bound}",
                        key=point.key,
                        estimate=point.display,
                        level=level,
                        end=end,
                        bound=value.display,
                    ),
                    path=point.source,
                    hint="a reader checks this one by eye in the first sentence of the "
                    "Results; interval() refuses it, so this was written some other way",
                    subject=f"{target}@{level}/{end}", sentence=NONE,
                )
            )
    return report.with_counts(intervals_checked=len(intervals))
