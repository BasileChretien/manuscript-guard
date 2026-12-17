"""The audit's report at a glance: what each check found, in a line, before the sections; and
G6's and G14's findings grouped by kind, a line to a place, each kind's advice once.

Asked for by Basile on 2026-11-09 after auditing one of his own papers through the web page:
"no one will read the current output". Its 103 findings on the words took three lines each,
the same advice repeated under every one of 90 abbreviations, and the sections that found
nothing came first. Every place of every finding, with its context and its advice, is still
printed with `--details`, and `--json` holds all of it.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from manuscript_guard.findings import FAIL, Finding

#: How many places of one kind are listed before only a count of the rest.
PLACES = 8

#: What each kind of finding on the words is, in a few words, by its code. A code that is
#: not here is named by itself.
KINDS = {
    "abbreviation-undefined": "Abbreviations used and not defined",
    "abbreviation-used-before-defined": "Abbreviations used before they are defined",
    "abbreviation-redefined": "Abbreviations defined more than once",
    "abbreviation-unused": "Abbreviations defined and not used again",
    "abbreviations-passed-over": "Short forms passed over, being on the list",
    "spelling-variant": "Words in the other English",
    "spelling-mixed": "British and American spelling mixed",
    "spelling-not-as-declared": "Words not in the English chosen for the paper",
    "notation-interval": "Intervals written two ways",
    "notation-sign-spacing": "Signs spaced two ways",
    "notation-p-symbol": "P values written two ways",
    "notation-percent": "Percentages written two ways",
    "notation-unit": "Numbers run into their units",
    "notation-space-missing": "Numbers and words run together",
    "term-avoided": "Terms the field avoids",
    "vocabulary-conflict": "One thing named two ways",
    "code-name-in-prose": "Names from the code in the text",
    "ai-phrasing": "Phrasing to look at",
    "ai-cadence": "Habits more frequent than in papers by people",
    "vague-attribution": "Claims attributed to no one",
    "revision-residue": "Words left from a revision",
    "placeholder-template": "Instructions left from a template",
    "model-artefact": "Words left by a language model",
    "no-headings": "No headings",
}


def kinds_of(found: list[Finding]) -> dict[tuple[str, str], list[Finding]]:
    """`found` by gate and code, in the order each kind is first met; a question to the author
    of G14's is no kind of finding, and is said apart with the other questions
    (`report.asked_of_words`)."""
    kinds: dict[tuple[str, str], list[Finding]] = {}
    for finding in found:
        if not finding.question:
            kinds.setdefault((finding.gate, finding.code), []).append(finding)
    return kinds


def counted(found: list[Finding]) -> int:
    """How many things a kind's findings report: a finding each, but the one on the short
    forms used and not defined and the one on the names from the code, which count their
    words (`auditing.undefined`, `auditing.code_names`), and a question to the author, which
    is no finding to look at (round 1 of #877)."""
    return sum(0 if finding.question else getattr(finding, "counted", 1) for finding in found)


def shown(found: list[Finding]) -> int:
    """What a kind's line counts: as `counted`, and for the note on short forms passed over,
    which counts for nothing, the forms it names."""
    return counted(found) or sum(len(getattr(f, "passed_over", ())) for f in found)


def grouped(found: list[Finding], at: Callable[[Path | None, int | None], str]) -> list[str]:
    """G6's and G14's findings by kind, the kinds with most first: a title and a count, a
    line to each of its first `PLACES` places, and its advice once. `at` says a place: a
    line, or a PDF's page and line."""
    lines: list[str] = []
    # By what each kind's line counts: the short forms, not the one finding on them.
    ordered = sorted(kinds_of(found).items(), key=lambda kind: -counted(kind[1]))
    for (gate, code), unordered in ordered:
        mine = sorted(unordered, key=lambda one: (str(one.path), one.line or 0))
        lines += ["", f"  {KINDS.get(code, code)} ({gate}, {shown(mine)})"]
        # One hint for the kind where its places share it, as G14's do; each its own where
        # they differ, as G6's rates do.
        shared = len({finding.hint for finding in mine}) == 1
        for finding in mine[:PLACES]:
            where = at(finding.path, finding.line) if finding.line else "the paper"
            failing = "FAIL: " if finding.severity == FAIL else ""
            lines.append(f"    {where}: {failing}{finding.message}")
            if finding.context and gate in QUOTING:
                lines.append(f"      > {finding.context}")
            if finding.hint and not shared:
                lines.append(f"      Hint: {finding.hint}")
        if len(mine) > PLACES:
            lines.append(f"    and {len(mine) - PLACES} more: {DETAILS} lists every place")
        if mine[0].hint and shared:
            lines.append(f"    Hint: {mine[0].hint}")
    return lines


#: The gates whose messages name a rule, not the words it matched, so that the words are
#: shown beside each place: G6's phrasing, "importance-tail: An '-ing' tail ...", says what
#: kind of phrase it found and not which (round 1 of #600). G14's quote the word.
QUOTING = frozenset({"G6"})
#: How the report names the option that lists every place, on the command line and on the
#: web page, which shows the same text.
#: Where every place of every finding is: the page shows the PDF, which lists them all
#: (2026-11-12: the page draws no text report, and has no box for it).
DETAILS = "--details (on the web page, the PDF of the report)"


def _n(count: int, one: str, many: str | None = None) -> str:
    return f"{count} {one if count == 1 else (many or one + 's')}"


def _membership(report) -> str:
    if not report.compared:
        return "not run: no outputs were given to compare the numbers with (--against)"
    said = (f"{_n(len(report.matched), 'number')} found in the outputs, "
            f"{len(report.unmatched)} not found")  # fmt: skip
    # A rounding is a match, and a weaker one, and a percentage of a proportion weaker still:
    # said apart, as the Abstract's roundings are.
    apart = [f"{len(listed)} only as a {name}, " for listed, name in (
        (report.rounded, "rounding"), (report.as_percentage, "percentage")) if listed]  # fmt: skip
    if apart:
        said = (f"{_n(len(report.matched), 'number')} found in the outputs, {''.join(apart)}"
                f"{len(report.unmatched)} not found")  # fmt: skip
    said += " (counted by --strict)" if report.unmatched else ""
    return said + (f", {len(report.names)} more read as names with a digit" if report.names else "")


def _arithmetic(report) -> str:
    counted = [_n(len(report.sums_off), "total") + " off its counts" if report.sums_off else "",
               _n(len(report.over_n), "column") + " over its n" if report.over_n else "",
               _n(len(report.flows_broken), "flow") + " that does not add up"
               if report.flows_broken else ""]  # fmt: skip
    counted = [part for part in counted if part]
    said = "; ".join(counted) + (" (counted by --strict)" if counted else "")
    if report.over_n_rounding:
        said += ("; " if said else "") + (
            _n(len(report.over_n_rounding), "column") + " over its n by no more than rounding")
    if report.disagreements:
        said += ("; " if said else "") + (
            f"{_n(len(report.disagreements), 'number')} that may not fit the ones beside it")
    if asked := arithmetic_asked(report):
        said += ("; " if said else "") + _questions(asked)
    if off := len(report.sds_off):
        said += ("; " if said else "") + _n(off, "SD") + (
            " that cannot go with its mean and n" if off == 1 else
            " that cannot go with their means and n")  # fmt: skip
    if off := len(report.binary_off):
        said += ("; " if said else "") + _n(off, "mean and SD", "means and SDs") + (
            " of numbers each 0 or 1 that cannot go together with "
            + ("its n" if off == 1 else "their n"))  # fmt: skip
    return said or "nothing disagrees with the numbers beside it"


def questions_open(read) -> int:
    """How many questions the Abstract against Results asks the author: one of each number
    found only where the paper reports nothing or of a Background figure given nowhere, once
    compared; else the one asked of its Abstract or its Results, where one is."""
    if read is None:
        return 0
    if not read.compared:
        return 1 if getattr(read, "question", "") else 0
    return len(getattr(read, "only_in", [])) + len(getattr(read, "unsourced", []))


def _questions(count: int) -> str:
    """"2 questions for the author (not counted by --strict)": what the summary says of the
    questions open (Basile, 2026-11-17, "Show the questions")."""
    return f"{_n(count, 'question')} for the author (not counted by --strict)"


def _abstract(read) -> str:
    if not read.compared:
        asked = questions_open(read)
        return f"not compared: {read.why_not}" + (f"; {_questions(asked)}" if asked else "")
    said = (f"{_n(read.numbers, 'number')}: {read.matched} found where the paper reports its "
            f"results, {len(read.rounded)} only as a rounding, "
            + (f"{len(read.from_counts)} given by the counts beside them, "
               if read.from_counts else "")
            + f"{len(read.not_found)} not found")  # fmt: skip
    asked = questions_open(read)
    if asked:
        said += f"; {_questions(asked)}"
    if read.off_counts:
        said += f"; {_n(len(read.off_counts), 'percentage')} that the counts beside " + (
            "it do not give" if len(read.off_counts) == 1 else "them do not give")
    if read.conflicts:
        said += f"; {_n(len(read.conflicts), 'interval or test', 'intervals or tests')} that " \
                "differ (counted by --strict)"  # fmt: skip
    return said


def _small_cells(report) -> str:
    if report.recovered:
        return (f"{_n(len(report.recovered), 'count')} held back that a total gives away "
                "(counted by --strict)")
    if report.recovered_by_n:
        return (f"{_n(len(report.recovered_by_n), 'count')} held back that a column's n may "
                "give away")
    return "no count held back can be worked out"


#: The summary's row for G2's tables and figures (`auditing.displays`).
DISPLAYS_ROW = "Tables and figures"


def _displays(report) -> str:
    """G2's findings on the tables and figures counted, or why none was checked."""
    from manuscript_guard.auditing.report import display_items, displays_counted
    from manuscript_guard.findings import INFO

    said = display_items(report)
    loud = sum(1 for item in said if item.severity != INFO)
    if loud:
        return f"{_n(loud, 'finding')} to look at (not counted by --strict)"
    if displays_counted(report):
        return "each counted from its legends is cited, and in the order of its number"
    if not said:
        return "no table or figure is numbered by a legend or pointed at"
    return "not counted from their legends: see below"


def _words(report) -> str:
    """G6's and G14's findings counted, and each paper they did not run on said: one
    unread paper beside another's findings is not a paper checked (round 1 of #600)."""
    from manuscript_guard.gates.language import UNDEFINED

    unread = [run for run in report.gates if run.note]
    found = [finding for run in report.gates for finding in (*run.writing, *run.language)]
    # The kinds of finding, not the note on forms passed over (the final check of #640).
    many = sum(1 for kind in kinds_of(found).values() if counted(kind))
    said = (f"{_n(counted(found), 'finding')} to look at, in {_n(many, 'kind')} "
            "(not counted by --strict)" if counted(found) else "")  # fmt: skip
    # G14's questions, on the short forms used and never defined and on those defined, which
    # are no findings to look at and are said with the other questions (decision 30).
    undefined = sum(1 for finding in found if finding.question and finding.code == UNDEFINED)
    defined = sum(1 for finding in found if finding.question) - undefined
    asked = " and ".join(
        f"{_n(many, 'question')} for the author on {of}" for many, of in (
            (undefined, "the short forms never defined"), (defined, "short forms defined"))
        if many)  # fmt: skip
    if asked:
        said += ("; " if said else "") + f"{asked} (not counted by --strict)"
    if unread:
        names = ", ".join(run.paper.name for run in unread)
        said += ("; " if said else "") + f"not run on {names}: see below"
    # A LaTeX file the reader stopped in was read only to there (Basile, 2026-11-11: "nothing
    # reported" was said of a paper read to its preamble).
    from manuscript_guard.auditing.latex import skipped, stopped

    # So is one whose block it skipped, read on past it (2026-11-13).
    files = [*(f"{lines} of {where} skipped" for where, lines in skipped(report.trees)),
             *(f"not read past line {line} of {where}" for where, line in stopped(report.trees))]
    if files:
        said = (said or "nothing reported in what was read") + "; " + ", ".join(files)
    return said or "nothing reported"


def _references(report) -> str:
    """The reference lists counted: the entries of those told apart, the identifiers of
    those whose entries were not, and a paper in which no list was read, each as it is
    (round 1 of #600: one list not told apart stood for all, and PMIDs went unsaid)."""
    from manuscript_guard.auditing.references import UNTOLD

    told = [census for census in report.references if not census.note and census.style != UNTOLD]
    untold = [census for census in report.references if census.style == UNTOLD]
    parts = []
    if told:
        parts.append(f"{_n(sum(len(c.entries) for c in told), 'entry', 'entries')} read, "
                     f"{sum(c.dois for c in told)} with a DOI")  # fmt: skip
    if untold:
        parts.append(f"{_n(sum(c.dois for c in untold), 'DOI')} and "
                     f"{_n(sum(c.pmids for c in untold), 'PMID')} read in a list whose "
                     "entries were not told apart")  # fmt: skip
    noted = [census for census in report.references if census.note]
    if noted:
        parts.append(f"{_n(len(noted), 'paper')} with no list read: see below")
    said = "; ".join(parts) or "no reference list read"
    # The entries with no DOI and no PMID, sorted, said rather than left out of the count
    # (the author's audit, 2026-11-11: "we need to check all references, or say which ones
    # were not checked and why"; his decision of 2026-11-12); the section names each.
    from manuscript_guard.auditing import by_title

    looked_up = report.lookups is not None
    titles = by_title.without_identifier(report)
    reasons = _unidentified_said([by_title.reason(one, looked_up) for one in titles])
    if not looked_up:
        unsorted = (f"; of the {_n(len(titles), 'entry', 'entries')} with no DOI or PMID, "
                    f"{_listed(reasons)}: see below") if titles else ""  # fmt: skip
        why = ", none of which could be reached" if getattr(report, "unreached", "") \
            else " (--lookup)"  # fmt: skip
        return said + "; none looked up in the registries" + why + unsorted
    entries = [entry for census in told for entry in census.entries]
    # And those whose identifier was held back, the section's "not looked up: it may
    # continue on the next line" (round 2 of #632).
    held = sum(1 for entry in entries if entry.held_back and not entry.dois and not entry.pmids)
    looked = f"; {_n(len(report.lookups), 'work')} looked up"
    by_its_title = sum(1 for one in report.lookups if getattr(one, "by_title", False))
    if by_its_title:
        looked += f", {by_its_title} of them found by title"
    if held:
        reasons.append(f"{_n(held, 'entry', 'entries')} not looked up, "
                       f"{'its' if held == 1 else 'their'} DOI or PMID perhaps running on to the "
                       "next line")  # fmt: skip
    if reasons:
        looked += "; " + _listed(reasons) + ": see below"
    return said + looked


def _unidentified_said(reasons: list[str]) -> list[str]:
    """The entries with no DOI and no PMID counted by what came of each (`by_title.reason`),
    each reason to check one by hand said as it is (round 1 of #650)."""
    from manuscript_guard.auditing import by_title

    said = [(by_title.PENDING, "to be looked up by title"),
            (by_title.EXPECTED, "with no DOI expected")]  # fmt: skip
    said += [(why, f"to check by hand ({why})") for why in by_title.REASONS]
    return [f"{_n(reasons.count(kind), 'entry', 'entries')} {what}"
            for kind, what in said if reasons.count(kind)]  # fmt: skip


def _listed(parts: list[str]) -> str:
    """"a", "a and b", "a, b and c"."""
    return ", ".join(parts[:-1]) + " and " + parts[-1] if len(parts) > 1 else "".join(parts)


#: What `--strict` fails on, said once under the checks, so that "not counted by --strict"
#: means something to a reader who will never pass it (the author's audit, 2026-11-10).
STRICT = ("--strict, for a script, fails on what the audit counts, among it a number in no "
          "output, arithmetic that does not hold and a paper that could not be read. What is "
          "marked \"not counted by --strict\" is for a reader to look at.")


def checks(report) -> list[str]:
    """What each check found, a line each, in the order of the sections below, then what
    `--strict` counts (`STRICT`)."""
    found = rows(report)
    width = max(len(name) for name, _said in found)
    return [*(f"  {name.ljust(width)}  {said}" for name, said in found), "", STRICT]


def kinds(found: list[Finding], at: Callable[[Path | None, int | None], str], *,
          details: bool = False) -> list[dict]:  # fmt: skip
    """G6's and G14's findings by kind, as `grouped` orders them, each with every place: a
    title, its gate and code, a count, the hint the places share or None, and each place,
    where it is, what it says, its context and its own hint. What the page draws, a kind to
    a fold, every place inside it. With `details` every context, as the text gives them."""
    out = []
    ordered = sorted(kinds_of(found).items(), key=lambda kind: -counted(kind[1]))
    for (gate, code), unordered in ordered:
        mine = sorted(unordered, key=lambda one: (str(one.path), one.line or 0))
        shared = len({finding.hint for finding in mine}) == 1
        out.append({
            "title": KINDS.get(code, code), "gate": gate, "code": code, "count": shown(mine),
            "hint": mine[0].hint if shared else None,
            "places": [{"where": at(finding.path, finding.line) if finding.line else "the paper",
                        "message": finding.message,
                        # The words matched, where the message does not say them, as the
                        # text shows them (`QUOTING`); every context with `details`.
                        "context": finding.context if details or gate in QUOTING else None,
                        "failing": finding.severity == FAIL,
                        "hint": None if shared else finding.hint} for finding in mine],
        })  # fmt: skip
    return out


def rows(report) -> list[tuple[str, str]]:
    """What each check found, by check, in the order of the sections."""
    from manuscript_guard.auditing.report import MEMBERSHIP

    rows = [(MEMBERSHIP, _membership(report)), ("Arithmetic", _arithmetic(report))]
    if report.abstract is not None:
        rows.append(("Abstract against Results", _abstract(report.abstract)))
    rows.append(("Small cells", _small_cells(report)))
    if report.gates:
        rows.append(("Writing and language", _words(report)))
    # Said only where there is a note: a paper whose statements say nothing amiss reads as it
    # did before they were read.
    noted = sum(len(getattr(run, "statements", None) or []) for run in report.gates or [])
    if noted:
        rows.append(("Statements", f"{noted} note{'s' if noted != 1 else ''}, not counted by "
                     "--strict; see its section below"))
    if any(getattr(run, "displays", None) is not None for run in report.gates or []):
        rows.append((DISPLAYS_ROW, _displays(report)))
    if report.references:
        rows.append(("References", _references(report)))
    for name, present in (("Journal", report.journal), ("Causal words", report.causal),
                          ("Baseline tables", report.baseline),
                          ("Cited sentences", report.cited),
                          ("Self-citation", report.self_citation),
                          ("Registration", getattr(report, "registration", None)),
                          ("Package", report.package)):  # fmt: skip
        if present is not None:
            rows.append((name, "see its section below"))
    return rows


#: Where each check stands, as the PDF's summary colours it: nothing found, something for a
#: reader to look at, something `--strict` counts, or not run; and questions to the author
#: open where nothing else is to say, which never fail and never count (Basile, 2026-11-17:
#: "The summary says how many questions are open ("2 questions") instead of "clear"").
CLEAR, LOOK, COUNTED, NOT_RUN = "clear", "look", "counted", "not run"
ASKED = "asked"


def asked(report) -> dict[str, int]:
    """How many questions each check of `rows` asks the author, where it asks any: what the
    tile of one that stands `ASKED` says."""
    counts = {"Arithmetic": arithmetic_asked(report),
              "Abstract against Results": questions_open(report.abstract),
              "Writing and language": words_asked(report)}
    return {name: count for name, count in counts.items() if count}


def arithmetic_asked(report) -> int:
    """How many questions the arithmetic asks the author: one for each P a paper's adjustment
    for multiple comparisons may explain, and each share its table's weighting may (decision
    31)."""
    return len(getattr(report, "arithmetic_asked", None) or [])


def words_asked(report) -> int:
    """How many questions G14 asks the author of the papers' words: one for each paper whose
    short forms are used and never defined (decision 30), and one for each short form with a
    digit defined and not used again, or given another meaning in a display."""
    return sum(1 for run in report.gates or [] for finding in run.language if finding.question)


def standings(report) -> dict[str, str]:
    """Where each check of `rows` stands (`CLEAR`, `LOOK`, `COUNTED`, `NOT_RUN` or, with
    questions open and nothing else to say, `ASKED`), from what it found, not from its
    line's words: the PDF's summary draws each check in its colour."""
    from manuscript_guard.auditing.report import MEMBERSHIP

    # A paper that could not be read, or one that gave no number, leaves the checks of its
    # numbers nothing to say "nothing found" of: not run where no number was read, and never
    # clear where a file was not (round 1 of #635).
    unread = bool(report.unreadable)
    read_none = not report.examined

    def of(counted: bool, looked: bool, *, numbers: bool = False) -> str:
        if numbers and read_none:
            return NOT_RUN
        said = COUNTED if counted else LOOK if looked else CLEAR
        return LOOK if numbers and unread and said == CLEAR else said

    out = {MEMBERSHIP: NOT_RUN if not report.compared else of(
               bool(report.unmatched), bool(report.reference_like or report.rounded
                                            or report.as_percentage or report.names),
               numbers=True),
           "Arithmetic": of(bool(report.sums_off or report.over_n or report.flows_broken),
                            bool(report.over_n_rounding or report.disagreements
                                 or report.sds_off or report.binary_off), numbers=True),
           "Small cells": of(bool(report.recovered), bool(report.recovered_by_n),
                             numbers=True)}  # fmt: skip
    # Its questions open where nothing else is to say (decision 31, "Show the questions").
    if arithmetic_asked(report) and out["Arithmetic"] == CLEAR:
        out["Arithmetic"] = ASKED
    read = report.abstract
    if read is not None:
        out["Abstract against Results"] = (NOT_RUN if not read.compared else of(
            bool(read.conflicts), bool(read.not_found or read.rounded), numbers=True))
        if questions_open(read) and out["Abstract against Results"] in (CLEAR, NOT_RUN):
            out["Abstract against Results"] = ASKED
    if report.gates:
        ran = [run for run in report.gates if not (run.note and not run.writing
                                                   and not run.language)]  # fmt: skip
        # As `counted`, which a name below hides here: the note on forms passed over is none.
        found = (any(0 if f.question else getattr(f, "counted", 1)
                     for run in ran for f in (*run.writing, *run.language))
                 or len(ran) < len(report.gates))  # fmt: skip
        out["Writing and language"] = NOT_RUN if not ran else of(False, found)
        # G14's question open where nothing else is to say ("Show the questions").
        if words_asked(report) and out["Writing and language"] == CLEAR:
            out["Writing and language"] = ASKED
    if any(getattr(run, "displays", None) is not None for run in report.gates or []):
        from manuscript_guard.auditing.report import display_items, displays_counted
        from manuscript_guard.findings import INFO

        said = display_items(report)
        loud = any(item.severity != INFO for item in said)
        # Nothing numbered and nothing pointed at is nothing to find, not a check not run.
        out[DISPLAYS_ROW] = (NOT_RUN if said and not loud and not displays_counted(report)
                             else of(False, loud))  # fmt: skip
    if report.references:
        counted = [census for census in report.references if not census.note]
        problems = any(census.problems or census.unsent for census in counted)
        looked = any(one.problems for one in report.lookups or [])
        # An article or a book with no DOI given and none found by its title, or a work not
        # sorted, is for a reader to check by hand (the author's decision of 2026-11-12).
        from manuscript_guard.auditing import by_title

        # With --lookup or without it, as the notes say each (round 1 of #650).
        looked = looked or any(
            by_title.outcome(one, report.lookups is not None) == by_title.TO_CHECK
            for one in by_title.without_identifier(report))  # fmt: skip
        out["References"] = NOT_RUN if not counted else of(
            False, problems or looked or len(counted) < len(report.references))
    # The sections a flag adds, by what the report says in them (round 1 of #635).
    from manuscript_guard.auditing import report as sections
    from manuscript_guard.auditing.baseline import SECTION as BASELINE
    from manuscript_guard.auditing.registration import SECTION as REGISTRATION
    from manuscript_guard.auditing.report import items

    said = None
    for name, section, present in (
            ("Journal", sections.JOURNAL, report.journal), ("Causal words", sections.CAUSAL,
            report.causal), ("Baseline tables", BASELINE, report.baseline),
            ("Cited sentences", sections.CITED, report.cited),
            ("Self-citation", sections.SELF_CITATION, report.self_citation),
            ("Registration", REGISTRATION, getattr(report, "registration", None)),
            ("Package", sections.PACKAGE, report.package)):  # fmt: skip
        if present is not None:
            said = items(report) if said is None else said
            out[name] = _flagged(name, present, [item for item in said
                                                 if item.section == section])  # fmt: skip
    return out


#: The notes of a flag's section that leave a reader something to look at: what G4 did not
#: check, a rule to check by hand, a file or part not read, and what a dry run would ask.
#: A registry's record of the paper's trial is an INFO for the editor to set beside the paper.
_TO_LOOK_AT = frozenset({"journal-not-checked", "journal-manual-rule", "causal-words-not-read",
                         "cited-not-listed", "would-ask", "baseline-tables-not-read",
                         "registration-record", "registration-by-hand"})  # fmt: skip


def _flagged(name: str, present, mine: list) -> str:
    """Where a flag's section stands: counted where it counts something, not run where it
    did not run or read nothing, to look at where it lists something for a reader, and clear
    only where it found nothing (round 2 of #635)."""
    from manuscript_guard.findings import INFO

    # An author named where the journal reviews blind is filed under the documents, and
    # counted: the Journal tile shows it.
    if any(item.counted for item in mine) or getattr(present, "named", None):
        return COUNTED
    # G4 could not run, or no self-citation was counted; or no sentence of an Abstract, a
    # Discussion or a Conclusion was read for causal words.
    if getattr(present, "note", None) or (name == "Causal words" and not present.read):
        return NOT_RUN
    # No table was read for its caption and its header.
    if name == "Baseline tables" and not present.tables:
        return NOT_RUN
    looked = any(item.severity != INFO or item.code in _TO_LOOK_AT for item in mine)
    if name == "Journal":
        # A blind review, and a document nobody searched for the authors' names (round 3).
        looked = looked or present.unsearched
    elif name == "Cited sentences":
        # Its file of rows, one for each work cited, is for a reader to go through; and the
        # citations by author and year, or by pandoc key, are listed nowhere (round 3).
        looked = looked or bool(present.rows or present.author_year or present.pandoc)
    elif name == "Self-citation":
        # Entries no registry gave an author list or a journal for count for nobody (round 3).
        looked = bool(present.authors_note or present.unlooked or present.in_journal
                      or present.no_people or (present.journal and present.no_journal)
                      or any(listed for _author, listed in present.authors))  # fmt: skip
    return LOOK if looked else CLEAR


__all__ = ["ASKED", "CLEAR", "COUNTED", "KINDS", "LOOK", "NOT_RUN", "PLACES", "arithmetic_asked",
           "asked", "checks",
           "counted", "shown", "grouped", "kinds", "kinds_of", "questions_open", "rows",
           "standings", "words_asked"]  # fmt: skip
