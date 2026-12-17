"""Where G7's findings point, and the parts of G7 no other test reached.

A mutation run on `gates/citations.py` (December 2026) changed these lines and every test
still passed: a warning's gate, severity, path or line dropped; a second missing source, or a
citation after the toolkit's, never read; the counts of the sources missing and not here
never asserted. Each test here fails on such a change."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from kept_away import keep_away
from test_statement import declare, place

from manuscript_guard import software
from manuscript_guard.contracts import load_namespace, load_project
from manuscript_guard.findings import INFO, WARN
from manuscript_guard.gates import citations
from manuscript_guard.gates.citations import _sources_exist, check_citations
from manuscript_guard.zotero import Lookup, ZoteroUnavailable

KEY = software.KEY


def _g7(root: Path):
    project, _report = load_project(root)
    _namespace, _results, literature, _loaded = load_namespace(project)
    return check_citations(project, literature)


def _append(path: Path, text: str) -> None:
    path.write_text(path.read_text(encoding="utf-8") + text, encoding="utf-8")


def _one(report, code: str):
    [found] = [f for f in report.findings if f.code == code]
    return found


def _bib(root: Path) -> Path:
    return root / "literature" / "references.bib"


def _zotero_answers(monkeypatch: pytest.MonkeyPatch, answer) -> None:
    """Zotero running, and answering `answer`: a Lookup, or an exception it raises."""

    def asked(keys):
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(citations, "available", lambda: True)
    monkeypatch.setattr(citations, "lookup", asked)


# ----------------------------------------------------------------- the stored sources


#: A ledger entry whose stored source is named, and gone.
_GONE = """
  - key: background.gone_{n}
    value: 2.{n}
    display: "2.{n}"
    citekey: fictionalClassSignal2019
    depth: abstract-only
    source_file: sources/gone_{n}.txt
    locator: "Abstract, Results"
    quote: "A signal was detected for the class as a whole (ROR 2.6, 95% CI 2.{n}-3.2)."
    verified_on: 2026-08-03
"""


def test_sources_gone_and_sources_kept_elsewhere_are_each_said_and_counted(
    project: Path,
) -> None:
    """Two copies kept out of git and two that are simply gone: four findings at the ledger,
    each counted. The record is one `sync-sources` wrote, so the hint of a gone copy does not
    say the record vouches for nothing."""
    keep_away(project, "fictionalHepaticCohort2021.txt", "fictionalHepaticCohort2021")
    keep_away(project, "fictionalClassSignal2019.txt", "fictionalClassSignal2019")
    ledger = project / "literature" / "ledger.yaml"
    _append(ledger, _GONE.format(n=1) + _GONE.format(n=2))
    report = _g7(project)
    assert (report.counts["literature_sources_missing"],
            report.counts["literature_sources_not_here"]) == (2, 2)  # fmt: skip
    here = [f for f in report.findings if f.code == "literature-source-not-here"]
    gone = [f for f in report.findings if f.code == "literature-source-missing"]
    assert [(f.gate, f.path) for f in here + gone] == [("G7", ledger)] * 4
    assert [f.message for f in gone] == [
        f"background.gone_{n}: the stored source sources/gone_{n}.txt is gone" for n in (1, 2)]
    assert all(f.hint.endswith("as in CI") for f in gone), gone[0].hint


def test_entries_that_name_no_source_are_each_missing(project: Path) -> None:
    """The ledger's schema refuses a blank `source_file` or none; one that reaches the gate
    all the same is a value with no source, and the next one is read too."""
    loaded, _report = load_project(project)
    _namespace, _results, literature, _loaded = load_namespace(loaded)
    first = next(iter(literature.values.values()))
    named = {key: value for key, value in (first.detail or {}).items() if key != "source_file"}
    blank = {"a.blank_1": replace(first, key="a.blank_1", detail={**named, "source_file": " "}),
             "a.blank_2": replace(first, key="a.blank_2", detail=named)}  # fmt: skip
    report = _sources_exist(loaded, replace(literature, values={**blank, **literature.values}))
    assert report.counts["literature_sources_missing"] == 2
    assert [(f.gate, f.code, f.message, f.path) for f in report.findings] == [
        ("G7", "literature-source-missing", f"a.blank_{n}: no stored source is named",
         first.source) for n in (1, 2)]  # fmt: skip


# ------------------------------------------------------------------- Zotero and the .bib


def test_no_reference_source_is_a_warning_at_the_bib(project: Path) -> None:
    bib = _bib(project)
    bib.unlink()
    report = _g7(project)
    found = _one(report, "no-reference-source")
    assert (found.gate, found.severity, found.path) == ("G7", WARN, bib)
    assert found.message == ("there is no references.bib and Zotero is not running, so "
                             "citations are unchecked")  # fmt: skip
    pinning = _one(report, "pinning-unchecked")
    assert (pinning.severity, pinning.message) == (
        WARN, "Zotero is not running, so citation keys were not checked for pinning")


def test_zotero_that_cannot_be_read_is_said_apart_from_zotero_not_running(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _bib(project).write_text("", encoding="utf-8")
    _zotero_answers(monkeypatch, ZoteroUnavailable("Zotero answered nothing"))
    report = _g7(project)
    unreadable = _one(report, "zotero-unreadable")
    assert (unreadable.gate, unreadable.severity, unreadable.message) == (
        "G7", WARN, "Zotero answered nothing")
    assert _one(report, "no-reference-source").message == (
        "references.bib is empty and Zotero could not be read, so citations are unchecked")
    pinning = _one(report, "pinning-unchecked")
    assert (pinning.severity, pinning.message) == (
        WARN, "Zotero could not be read, so citation keys were not checked for pinning")


def test_keys_zotero_holds_twice_or_unpinned_are_g7s(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _zotero_answers(monkeypatch, Lookup(found=frozenset({"fictionalHepaticCohort2021"}),
                                        ambiguous={"fictionalClassSignal2019": 2}))  # fmt: skip
    report = _g7(project)
    assert _one(report, "citation-key-ambiguous").gate == "G7"
    assert _one(report, "citation-key-unpinned").gate == "G7"


# ------------------------------------------------------------------- the toolkit's entry


def test_the_toolkits_citation_is_said_at_its_line_and_the_key_after_it_is_read(
    project: Path,
) -> None:
    """The toolkit's key is passed over among the citations, and the key cited after it in
    the same brackets is still read."""
    main = project / "manuscript" / "main.md"
    _append(main, f"\n\nThe text was checked with a tool [@{KEY}; @nokey2020].\n")
    text = main.read_text(encoding="utf-8")
    line = text[: text.index(f"[@{KEY}")].count("\n") + 1
    report = _g7(project)
    missing = _one(report, "toolkit-entry-missing")
    assert (missing.gate, missing.path, missing.line) == ("G7", main, line)
    unresolved = _one(report, "citation-unresolved")
    assert (unresolved.gate, unresolved.path, unresolved.line) == ("G7", main, line)
    assert "nokey2020" in unresolved.message


def test_an_entry_of_another_version_is_g7s_at_the_bib(project: Path) -> None:
    declare(project)
    bib = _bib(project)
    _append(bib, "\n" + software.bibtex().replace(software.VERSION, "0.1.0"))
    place(project)
    found = _one(_g7(project), "toolkit-entry-outdated")
    assert (found.gate, found.path) == ("G7", bib)


# --------------------------------------------------------------- entries nothing cites

_LONELY = """
@article{lonelyStudy2020,
  title   = {An invented study that nothing in the text cites},
  author  = {Invented, Ivy},
  journal = {Journal of Nothing},
  year    = {2020}
}
"""


def test_an_entry_nothing_cites_is_a_warning_at_the_bib_where_every_entry_is_printed(
    project: Path,
) -> None:
    main = project / "manuscript" / "main.md"
    main.write_text(main.read_text(encoding="utf-8").replace("---\n", '---\nnocite: "@*"\n', 1),
                    encoding="utf-8")  # fmt: skip
    bib = _bib(project)
    _append(bib, _LONELY)
    found = _one(_g7(project), "reference-uncited")
    assert (found.gate, found.severity, found.path) == ("G7", WARN, bib)
    assert found.message == "references.bib holds @lonelyStudy2020, which nothing cites"


@pytest.mark.parametrize(("kept", "some"), [
    ("", "The one entry of references.bib is"),
    ("fictionalHepaticCohort2021", "1 of the 2 entries of references.bib is"),
])  # fmt: skip
def test_the_note_on_uncited_entries_counts_the_entries_held(
    project: Path, kept: str, some: str
) -> None:
    from manuscript_guard.literature.bibfile import read_entries

    bib = _bib(project)
    held = read_entries(bib)
    text = bib.read_text(encoding="utf-8")
    if not kept:
        bib.write_text(_LONELY, encoding="utf-8")
    else:
        dropped = [key for key in held if key != kept]
        for key in dropped:
            start = text.index(f"@article{{{key},")
            text = text[:start] + text[text.index("\n}\n", start) + 3:]
        bib.write_text(text + _LONELY, encoding="utf-8")
    found = _one(_g7(project), "bib-entries-uncited")
    assert (found.gate, found.severity, found.path) == ("G7", INFO, bib)
    assert found.message == (f"{some} cited nowhere, and the bibliography prints only the "
                             "works cited, so it does not reach the paper: @lonelyStudy2020")


def test_a_bib_holding_bytes_that_are_not_utf8_is_read_all_the_same(project: Path) -> None:
    """A byte Latin-1 wrote, in an entry nothing cites: the keys are read, and the entry is
    still the one the note names."""
    bib = _bib(project)
    bib.write_bytes(bib.read_bytes() + _LONELY.replace("invented", "inv\xe9nted").encode(
        "latin-1"))  # fmt: skip
    report = _g7(project)
    assert not [f for f in report.findings if f.code == "citation-unresolved"]
    assert _one(report, "bib-entries-uncited").message.endswith(": @lonelyStudy2020")


def test_a_narrative_citation_is_counted_as_one(project: Path) -> None:
    before = _g7(project).counts
    _append(project / "manuscript" / "main.md",
            "\n\n@fictionalHepaticCohort2021 reported it first.\n")  # fmt: skip
    after = _g7(project).counts
    assert (after["citations"], after["citations_narrative"]) == (
        before["citations"] + 1, before["citations_narrative"] + 1)


def test_an_unknown_key_is_offered_the_three_nearest(project: Path) -> None:
    bib = _bib(project)
    _append(bib, "".join(_LONELY.replace("lonelyStudy2020", f"smith2020{letter}")
                         for letter in "abcd"))  # fmt: skip
    main = project / "manuscript" / "main.md"
    _append(main, "\n\nAs was shown before [@smith2020; @smith2020a; @smith2020b; @smith2020c; "
            "@smith2020d].\n")  # fmt: skip
    [found] = [f for f in _g7(project).findings
               if f.code == "citation-unresolved" and "smith2020 " in f.message + " "]
    assert found.hint.startswith("did you mean @smith2020") and found.hint.endswith("?")
    assert len(found.hint.removeprefix("did you mean ").split(", ")) == 3

