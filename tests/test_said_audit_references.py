"""What the audit says of a paper's references, of its document and its journal, what `compare` says
of a claim and what a reviewer's report is told of the works it cites keep their pattern and their
values (`said`), as a finding of `check` does: each sentence here is held to the English it was,
and to what it is made of. `tests/test_said.py` holds the rest of the package."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from manuscript_guard import claims
from manuscript_guard.auditing import (
    abstract,
    by_title,
    cited,
    document,
    journal,
    latex,
    references,
    selfcite,
    unnumbered,
    unsorted,
)
from manuscript_guard.auditing.gates import _putting_back
from manuscript_guard.auditing.references import Entry
from manuscript_guard.cli import main
from manuscript_guard.findings import Finding
from manuscript_guard.gates.lookups import _standing
from manuscript_guard.reviewer_report import check as report_check
from manuscript_guard.reviewer_report import passages
from manuscript_guard.said import Said, made_of, say

HERE = Path("paper.md")


def _says(said: str, text: str, pattern: str, /, **values: object) -> None:
    """`said` is `text` in English, made of `pattern` and `values`; a value given as a text is
    held to the text it is shown as, whether it is a sentence of its own or not."""
    assert said == text
    assert isinstance(said, Said) and said.pattern == pattern
    assert dict(said.values) == values


# --- the list and its citations


def _list(*numbers: int) -> list[Entry]:
    return [Entry(references._labelled(n, n), n + 10, number=n) for n in numbers]


@pytest.mark.parametrize(("cites", "shown", "pattern", "values"), [
    ([4], "entry 4", "{citation} cites entry {first}, which the reference list does not hold: "
     "it has {held}", {"first": 4}),
    ([4, 6], "entries 4, 6", "{citation} cites entries {numbers}, which the reference list does "
     "not hold: it has {held}", {"numbers": [4, 6]}),
    ([4, 5, 6, 7], "entries 4 to 7", "{citation} cites entries {first} to {last}, which the "
     "reference list does not hold: it has {held}", {"first": 4, "last": 7}),
])  # fmt: skip
def test_a_citation_past_the_list_has_a_pattern_for_one_for_a_few_and_for_a_run(
    cites: list[int], shown: str, pattern: str, values: dict
) -> None:
    (one,) = [p for p in references._held_to_numbers(HERE, _list(1, 2, 3), [(5, "[x]", cites)])
              if p.code == "citation-beyond-list"]  # fmt: skip
    _says(one.message, f"[x] cites {shown}, which the reference list does not hold: it has 3 "
          "entries, the last 3", pattern, citation="[x]", held="3 entries, the last 3",
          **values)  # fmt: skip
    assert one.message.values["held"].values == {"count": 3, "last": 3}


def test_an_entry_never_cited_gives_the_entry_as_a_sentence_of_its_own() -> None:
    found = references._held_to_numbers(HERE, _list(1, 2), [(5, "[1]", [1])])
    _says(found[0].message, "entry 2 of the reference list is cited nowhere in the text",
          "{entry} of the reference list is cited nowhere in the text", entry="entry 2")
    assert found[0].message.values["entry"].values == {"number": 2}
    (uncited,) = references._held_to_numbers(HERE, _list(1), [], uncited=True)
    assert uncited.message.startswith("entry 1 of the reference list is cited nowhere in the text, "
                                      "which cites nothing by number: no number in brackets")
    assert set(uncited.message.values) == {"entry"}
    _says(references._labelled(None, 4), "entry 4 of the list", "entry {place} of the list",
          place=4)  # fmt: skip


#: Every way a cited work's standing is said (`gates.lookups._standing`).
STANDINGS = {
    "reference-retracted": {"crossref": {"status": "found", "updated_by": [
        {"type": "retraction", "doi": "10.5555/r", "date": "2020-01-02"}]}},
    "preprint-withdrawn": {"crossref": {"status": "found", "type": "posted-content", "updated_by": [
        {"type": "withdrawal"}]}},
    "reference-under-concern": {"crossref": {"status": "found", "updated_by": [
        {"type": "expression_of_concern"}]}},
    "preprint-published": {"crossref": {"status": "found", "type": "posted-content",
                                        "preprint_of": ["10.5555/p"]}},
}  # fmt: skip


@pytest.mark.parametrize("code", STANDINGS)
def test_a_work_s_standing_is_said_of_an_entry_as_g7_says_it_of_a_key(code: str) -> None:
    label = references._labelled(3, 3)
    found = {f.code: f for f in _standing(label, {}, STANDINGS[code], HERE, None)}
    assert code in found, sorted(found)
    said = references._of_an_entry(found[code])
    assert f"@{said}" == found[code].message
    assert isinstance(said, Said) and f"@{said.pattern}" == found[code].message.pattern.replace(
        "{citekey}", "{entry}")  # fmt: skip
    assert said.values["entry"] == label and isinstance(said.values["entry"], Said)
    on = references._may_run_on(said)
    assert on == (f"{said}; it ends a line, with more of the list after it, and may run on to the "
                  "next, so the registry may have been asked about part of it")  # fmt: skip
    assert on.values == {"said": said}


def test_a_standing_of_another_code_keeps_its_text_alone() -> None:
    said = references._of_an_entry(Finding("G7", "another", say("@{citekey} is new", citekey="e")))
    assert said == "e is new" and not isinstance(said, Said)


def test_an_identifier_no_registry_knows_keeps_the_entry_and_the_identifier() -> None:
    entry = Entry(references._labelled(3, 3), 9, dois=("10.5555/a",), pmids=("77",))
    absent = {name: {"status": "absent"} for name in ("crossref", "datacite", "doi_org", "pubmed")}
    doi, pmid = references._unknown(entry, absent, HERE)
    _says(doi.message, "entry 3: no registry has the DOI 10.5555/a: not Crossref, not DataCite, "
          "not doi.org, so nothing was checked of the work",
          "{entry}: no registry has the DOI {doi}: not Crossref, not DataCite, not doi.org, so "
          "nothing was checked of the work", entry="entry 3", doi="10.5555/a")  # fmt: skip
    assert pmid.message.values == {"entry": "entry 3", "pmid": "77"}
    cut_doi, cut_pmid = references._unknown(replace(entry, ends_line=True), absent, HERE)
    assert cut_doi.message.startswith("entry 3: no registry has the DOI 10.5555/a as printed; it "
                                      "ends a line,")  # fmt: skip
    assert cut_doi.message.values["said"].values == {"entry": "entry 3", "doi": "10.5555/a"}
    assert cut_pmid.message.values["said"].values == {"entry": "entry 3", "pmid": "77"}


def test_what_is_asked_of_the_registries_is_said_in_turn() -> None:
    entry = Entry("entry 3", 9, dois=("10.5555/a",), pmids=("77",))
    asked = references._asked(entry)
    assert asked == ("Crossref and OpenAlex, then DataCite and doi.org where Crossref has no "
                     "record, for doi:10.5555/a; PubMed for PMID 77")  # fmt: skip
    assert asked.values["first"].values["doi"] == "10.5555/a"
    assert asked.values["rest"].values == {"pmid": "77"}
    record = {"sources": {"crossref": {"status": "unresolvable", "why": "HTTP 500"},
                          "pubmed": {"status": "unresolvable"}}}  # fmt: skip
    (_name, why), (_other, none) = references._unanswered(record)
    assert (why, none) == ("HTTP 500", "no reason given") and isinstance(none, Said)


def test_why_a_list_is_not_told_into_entries_is_a_sentence_in_the_one_said() -> None:
    lines = ["Zeta A. A title. Journal. 2001;1:1.", "Alpha B. Another. Journal. 2002;2:2."]
    why = unnumbered.split(lines, None)
    assert isinstance(why, Said) and why.pattern.startswith("and its lines told into entries by ")
    assert why.values["way"] == "how each line opens"


# --- the entries with no DOI and no PMID


def test_what_is_asked_by_a_title_gives_its_parts() -> None:
    read = by_title.cited("Dong ZC, Chen Y. Transcriptomics: advances and nephropa- thy. "
                          "J Test. 2013;56(1):960-967.")  # fmt: skip
    said = by_title.asked_said(read, by_title.CONFERENCE)
    assert said == ('Crossref for the title "Transcriptomics: advances and nephropa- thy" '
                    '(searched as printed and with "nephropa- thy" joined, where a line\'s end may '
                    "have cut a word), first author Dong, 2013, and OpenAlex for the title where "
                    "Crossref has none")  # fmt: skip
    assert said.values["cuts"] == ['"nephropa- thy"'] and said.values["year"] == ", 2013"
    assert said.values["author"].values == {"family": "Dong"}
    whole = replace(read, title="Transcriptomics: advances", family="", year=None)
    _says(by_title.asked_said(whole), 'Crossref for the title "Transcriptomics: advances"',
          'Crossref for the title "{title}"{author}{year}{also}',
          title="Transcriptomics: advances", author="", year="", also="")  # fmt: skip


def _searched(kind: str, **more) -> by_title.Searched:
    return by_title.Searched(HERE, Entry("entry 3", 9), by_title.Sorted(kind), None, came="asked",
                             **more)  # fmt: skip


CHECK = "check it by hand"
IN_CROSSREF = " in Crossref, which does not hold every conference's proceedings"


@pytest.mark.parametrize(("one", "text"), [
    (_searched(by_title.OTHER), f"{by_title.UNSORTED_SAID}: {CHECK}"),
    (_searched(by_title.ARTICLE, unsearched="its title is short"),
     f"an article with no DOI given, not looked up by its title, as its title is short: {CHECK}"),
    (_searched(by_title.BOOK, unanswered="HTTP 500"),
     "a book with no DOI given; Crossref did not answer (HTTP 500), so it was not looked up by its "
     f"title: {CHECK}"),
    (_searched(by_title.ARTICLE, dois=("10.1/a", "10.1/b")),
     "an article with no DOI given; Crossref has 2 works of its title, first author and year "
     f"(doi:10.1/a, doi:10.1/b): {CHECK}"),
    (_searched(by_title.VENUE, openalex=by_title.ANSWERED, undoied=({}, {}, {})),
     "an article or a conference paper with no DOI given; OpenAlex has 3 works of its title, first "
     f"author and year, none with a DOI: {CHECK}"),
    (_searched(by_title.CHAPTER),
     f"a chapter of a book with no DOI given, and none found by its title: {CHECK}"),
    (_searched(by_title.CONFERENCE, openalex=by_title.ANSWERED),
     "a conference paper with no DOI given, and none found by its title in Crossref or OpenAlex, "
     f"which do not hold every conference's proceedings: {CHECK}"),
    (_searched(by_title.CONFERENCE),
     f"a conference paper with no DOI given, and none found by its title{IN_CROSSREF}: {CHECK}"),
    (_searched(by_title.CONFERENCE, openalex="HTTP 503"),
     f"a conference paper with no DOI given, and none found by its title{IN_CROSSREF}; OpenAlex "
     f"did not answer (HTTP 503): {CHECK}"),
    (_searched(by_title.CONFERENCE, openalex=by_title.SPENT),
     f"a conference paper with no DOI given, and none found by its title{IN_CROSSREF}; OpenAlex "
     "was not asked: its free daily allowance is spent, or it refused an earlier search (HTTP "
     f"429): {CHECK}"),
])  # fmt: skip
def test_each_entry_to_check_by_hand_is_said_with_its_pattern(
    one: by_title.Searched, text: str
) -> None:
    """Every entry of `REASONS`, the ones a finding is made of."""
    assert by_title.reason(one, True) in by_title.REASONS
    said = by_title.said(one, True)
    assert said == text and isinstance(said, Said)
    assert "{" in said.pattern and said.pattern.endswith(": check it by hand")
    kind = said.values.get("kind")
    assert kind is None or isinstance(kind, Said)


def _note(label: str, line: int | None = 9):
    from manuscript_guard.auditing.report import INFO, REFERENCES, Item

    message = say("{label}: {note}", label=label,
                  note=by_title.said(_searched(by_title.OTHER), False))  # fmt: skip
    return Item(REFERENCES, "G7", unsorted.CODE, message, INFO, False, HERE, line)


def test_the_entries_not_sorted_are_one_note_that_keeps_why_and_which() -> None:
    (one,) = unsorted.one_finding([_note("entry 2", 8), _note("entry 2", 13), _note("entry 5"),
                                   _note("entry 7 of the list"), _note("\\bibitem{a}")])
    why = by_title.UNSORTED_SAID
    assert one.message == (f"5 entries {why}: entries 2 (line 8), 2 (line 13) and 5, then entry 7 "
                           "of the list, then \\bibitem{a}; check them by hand")  # fmt: skip
    assert one.message.pattern == "{count} entries {reasons}; check them by hand"
    reasons = one.message.values["reasons"]
    assert reasons.pattern == "{why}: {entries}" and reasons.values["why"] is why
    runs = reasons.values["entries"]
    assert runs.pattern == "{first}, then {rest}"
    numbered = runs.values["first"].values["entries"]
    assert numbered.values["last"] == "5"
    assert numbered.values["first"][0].values["place"].values == {"line": 8}
    (single,) = unsorted.one_finding([_note("entry 4 of the list")])
    assert single.message == f"1 entry {why}: entry 4 of the list; check it by hand"


# --- the document, the journal, the cited sentences


def test_what_a_document_holds_is_a_sentence_for_each_count() -> None:
    facts = document.DocumentFacts(Path("p.docx"), insertions=1, comments=3, hidden=2, unseen=1,
                                   zero_width=2, to_a_model=1, parts_unread=("a: b", "c"))
    said = document.described(facts)
    assert said == ("p.docx: 1 tracked insertion, 0 tracked deletions, 0 tracked moves, 3 "
                    "comments, 2 runs of hidden text, 1 run of text too faint or too small to "
                    "read, 2 words with zero-width characters in them, 1 place with words to a "
                    "model; not read for hidden text: a: b; c")  # fmt: skip
    assert [one.values["count"] for one in said.values["held"]] == [1, 0, 0, 3, 2, 1, 2, 1]
    assert document.described(document.DocumentFacts(Path("p.docx"), hidden=1)).endswith(
        "0 comments, 1 run of hidden text")  # fmt: skip
    pdf = document.DocumentFacts(Path("p.pdf"), pdf=True)
    assert document.described(pdf).endswith("are not read, nor its annotations")
    unread = document.described(replace(pdf, unread="pdfinfo is not installed"))
    assert unread.endswith("; its Author field was not read: pdfinfo is not installed")
    assert unread.values == {"file": "p.pdf", "why": "pdfinfo is not installed"}


@pytest.mark.parametrize(("blinding", "authors", "text"), [
    ("open", {}, "the profile says the journal's review is open, so the authors were not looked "
     "for"),
    (None, {}, "the profile says the journal's review is not blind, so the authors were not looked "
     "for"),
    ("double", None, "the journal's review is double-blind, and the authors were not looked for: "
     "--authors names them; the names Word keeps are listed in the Document section"),
])  # fmt: skip
def test_why_the_authors_were_not_looked_for_keeps_its_pattern(
    blinding: str | None, authors: dict | None, text: str
) -> None:
    run = journal.JournalRun(HERE, Path("journal.yaml"))
    journal.look_for_authors(run, [], {"blinding": blinding}, authors)
    assert run.blind_note == text and isinstance(run.blind_note, Said)
    assert run.blind_note.values == ({"kind": blinding} if blinding else {})


def test_what_is_not_counted_or_not_listed_is_a_sentence_to_translate() -> None:
    for said in (selfcite.NOT_LOOKED_UP, selfcite.DRY_RUN, selfcite.UNREACHED, selfcite.NO_AUTHORS,
                 journal.GRAPHICAL, journal.UNCITED, journal.HTML_TABLES, journal.INDENTED_TABLES,
                 journal.PDF_DISPLAYS, journal.PDF_UNPLACED_WORDS):  # fmt: skip
        assert isinstance(said, Said) and said == said.pattern
    said = abstract.referee_background("12%")
    assert said.startswith("12% in the Abstract's Background is given nowhere in the paper: the "
                           "author is asked whether it is from the literature")  # fmt: skip
    assert said.pattern.startswith("{number} in the") and said.values == {"number": "12%"}
    one, many = cited._unlisted(None, 1), cited._unlisted(None, 2)
    assert one.startswith("1 number in brackets not listed: no reference list was found")
    assert many.values["numbers"].values == {"count": 2}
    _says(cited._asked(Entry("entry 1", 1, dois=("10.1/a",))), "Europe PMC for doi:10.1/a",
          "Europe PMC for doi:{doi}", doi="10.1/a")  # fmt: skip


def test_a_block_a_latex_reader_skipped_is_said_with_its_lines_apart() -> None:
    text = "a\nb\nc\nd\n"
    assert latex._lines(text, SimpleNamespace(offset=2, end=3)) == "line 2"
    _says(latex._lines(text, SimpleNamespace(offset=2, end=7)), "lines 2-4",
          "lines {first}-{last}", first=2, last=4)  # fmt: skip


def test_a_phrasing_is_said_with_no_rule_s_name_and_another_finding_keeps_its_pattern(
    tmp_path: Path,
) -> None:
    put_back = _putting_back(tmp_path, {})
    phrasing = Finding("G6", "ai-phrasing", say("{rule}: {why}", rule="importance-tail",
                                                why="it says it matters"))  # fmt: skip
    assert put_back(phrasing).message == "it says it matters"
    assert put_back(replace(phrasing, message="importance-tail: it says so")).message == (
        "it says so")  # fmt: skip
    other = Finding("G6", "vague-attribution", say("{found} with no citation nearby", found="'x'"))
    assert put_back(other).message.pattern == "{found} with no citation nearby"


# --- a claim, in one text and between two versions


@pytest.mark.parametrize(("was", "now", "lead", "moved"), [
    ("The drug may reduce mortality.", "The drug reduces mortality.",
     "this sentence claims more than it did before the edit", "'may' is gone"),
    ("The drug reduces mortality.", "The drug may possibly reduce mortality.",
     "this sentence claims less than it did before the edit", "'may' and 'possibly' are new"),
    ("The drug did not reduce mortality.", "The drug did reduce mortality.",
     "this sentence may now say the opposite of what it said before the edit", "'not' is gone"),
])  # fmt: skip
def test_a_claim_moved_gives_which_way_and_the_words_apart(
    was: str, now: str, lead: str, moved: str
) -> None:
    (one,) = claims.moved(was, now)
    _says(one.message, f"{lead}: {moved}", "{lead}: {moved}", lead=lead, moved=moved)
    assert isinstance(one.message.values["lead"], Said)
    assert isinstance(one.message.values["moved"], Said)
    (other,) = claims.moved(was, now, versions=True)
    assert other.message == one.message.replace("before the edit", "in v1")
    assert other.message.values["lead"].pattern == lead.replace("before the edit", "in v1")


@pytest.mark.parametrize("code", [claims.STRONGER, claims.WEAKER, claims.NEGATION, claims.MOVED])
@pytest.mark.parametrize("one", [True, False])
def test_every_way_a_claim_moves_is_said_of_versions_as_of_an_edit(code: str, one: bool) -> None:
    edit, versions = claims._lead(code, one, False), claims._lead(code, one, True)
    assert versions == edit.replace("before the edit", "in v1")
    assert (versions == edit) is (code == claims.MOVED)
    assert ("this sentence" in edit) is one and ("these sentences" in edit) is not one


def test_the_words_of_a_claim_are_a_list_with_its_last_apart() -> None:
    _says(claims._change(["'a'"], ["'b'", "'c'", "'d'"]), "'a' is now 'b', 'c' and 'd'",
          "{gone} is now {new}", gone="'a'", new="'b', 'c' and 'd'")  # fmt: skip
    said = claims._change(["'a'", "'e'"], [])
    assert said == "'a' and 'e' are gone" and said.pattern == "{words} are gone"
    assert claims._change(["'a'", "'e'"], ["'b'"]).pattern == "{gone} are now {new}"
    assert claims._change([], ["'b'"]) == "'b' is new"


# --- the works a reviewer's report cites


def _citing(**more) -> passages.Citing:
    given = {"sentence": "The drug reduces mortality [3].", "number": 3, "path": HERE, "line": 4,
             "abstract": "The drug may reduce mortality in adults."}  # fmt: skip
    return passages.Citing(**{**given, **more})


def _passage(**more) -> passages.Passage:
    given = {"sentence": "The drug reduces mortality [3].", "cites": 3, "source": "abstract",
             "passage": "The drug may reduce mortality"}  # fmt: skip
    return passages.Passage(**{**given, **more})


@pytest.mark.parametrize(("citing", "passage", "code", "text"), [
    ({}, None, "report-passage-missing", "entry 3: no passage in p.yaml for this sentence"),
    ({}, {"source": "record", "why": "no copy"}, "report-passage-record-only",
     "entry 3: only the bibliographic record could be checked: no copy"),
    ({"abstract": None}, {}, "report-passage-unchecked",
     "entry 3: the passage could not be checked: its abstract was not asked for (no --lookup)"),
    ({"abstract": ""}, {}, "report-passage-unchecked",
     "entry 3: the passage could not be checked: Europe PMC holds no abstract of the work"),
    ({}, {"source": "gone.txt"}, "report-passage-unchecked",
     "entry 3: the passage could not be checked: gone.txt is not there"),
    ({}, {"passage": "The drug"}, "report-passage-too-short",
     "entry 3: the passage holds 2 word(s), which shows only that they are somewhere in the work"),
    ({}, {"passage": "words that are not there"}, "report-passage-not-in-source",
     "entry 3: the passage is not in the abstract Europe PMC holds"),
    ({}, {}, "report-passage-claim-stronger",
     "entry 3: the sentence claims more than the passage does: 'may' is gone"),
    ({}, {"support": "does-not", "judged_by": "Ann Reader"}, "report-passage-does-not-support",
     "entry 3: Ann Reader judged that the passage does not support the sentence"),
    ({}, {"support": "partly", "judged_by": "Ann Reader"}, "report-passage-partly-supports",
     "entry 3: Ann Reader judged that the passage supports the sentence in part"),
    ({}, {"support": "partly", "judged_by": "gpt-4"}, "report-judgement-not-human",
     "entry 3: 'gpt-4' cannot judge a passage: only a person can"),
    ({}, {"cites": 9}, "report-passage-stale",
     "p.yaml, passage 1 (entry 9): no sentence of the report that cites the entry has these words "
     "now"),
])  # fmt: skip
def test_each_finding_on_a_passage_gives_the_entry_and_what_is_wrong(
    citing: dict, passage: dict | None, code: str, text: str
) -> None:
    given = [] if passage is None else [_passage(**passage)]
    found = {f.code: f for f in passages.check([_citing(**citing)], given, Path("p.yaml"))}
    assert code in found, sorted(found)
    said = found[code].message
    assert said == text and isinstance(said, Said)
    assert said.values["number"] == (9 if passage and passage.get("cites") == 9 else 3)
    if code == "report-passage-claim-stronger":
        assert said.values["moved"].pattern == "{words} is gone"
        assert isinstance(said.values["lead"], Said)


def test_a_passages_file_that_cannot_be_read_names_the_file_apart(tmp_path: Path) -> None:
    file = tmp_path / "p.yaml"
    file.write_text("passages: 3\n", encoding="utf-8")
    _none, found = passages.read_passages(file)
    assert found and all(one.message.pattern == "{file}: {why}" for one in found)
    assert found[0].message.values["file"] == "p.yaml"


def test_why_a_cited_entry_was_not_looked_up_keeps_each_answer() -> None:
    entry = Entry(references._labelled(3, 3), 9, dois=("10.5555/a",))
    why = report_check._not_looked_up(None, None, say("a dry run sends nothing"))
    _says(why, "not looked up: a dry run sends nothing", "not looked up: {why}",
          why="a dry run sends nothing")  # fmt: skip
    problem = references.Problem("lookup-unanswered", say(
        "{entry}: {registry} did not answer ({why})", entry=entry.label, registry="crossref",
        why="HTTP 500"))  # fmt: skip
    looked = references.Looked(HERE, entry, references._asked(entry), (problem,), "asked")
    why = report_check._not_looked_up(looked, None, "")
    assert why == ("the registries did not answer: entry 3: crossref did not answer (HTTP 500)")
    assert why.values["registries"].values["registry"] == "crossref"
    unknown = report_check._not_looked_up(replace(looked, problems=()), None, "")
    assert unknown.values["asked"].values["doi"] == "10.5555/a"
    untitled = report_check._not_looked_up(None, _searched(by_title.CHAPTER), "")
    assert untitled.endswith("was not matched to one work (none found by its title)")
    assert isinstance(untitled.values["why"], Said)
    (one,) = report_check._references(HERE, [entry], [replace(looked, known=True)], [], "")
    assert one.message.startswith("entry 3: entry 3: crossref did not answer (HTTP 500); another "
                                  "registry knows the work,")  # fmt: skip
    assert one.message.values["problem"] is problem.message


# --- the commands


REPORT = """# Report

The drug reduces mortality [1]. It did so in adults [4].

## References

1. Brown L. A title of a work on mortality. J Test. 2010;1(2):3-9.
2. Green P. Another title of another work. J Test. 2011;1(2):3-9.
"""


def test_an_audit_s_json_gives_what_each_note_on_the_references_is_made_of(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    paper = tmp_path / "paper.md"
    paper.write_text(REPORT, encoding="utf-8")
    main(["audit", str(paper), "--json"])
    found = {one["code"]: one for one in json.loads(capsys.readouterr().out)["findings"]}
    beyond = found["citation-beyond-list"]["said"]["message"]
    assert beyond["values"]["held"] == {"pattern": "{count} entries, the last {last}",
                                        "values": {"count": 2, "last": 2}}  # fmt: skip
    assert found["entry-never-cited"]["said"]["message"]["values"]["entry"] == {
        "pattern": "entry {number}", "values": {"number": 2}}  # fmt: skip


def test_what_a_report_check_prints_is_the_english_it_was(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    report = tmp_path / "report.md"
    report.write_text(REPORT, encoding="utf-8")
    assert main(["review", "--report-check", str(report)]) == 1
    out = capsys.readouterr().out
    assert "report-citation-no-entry: [4]: the reference list holds no entry 4" in out
    assert ("report-reference-not-looked-up: entry 1: not looked up: the check ran without "
            "--lookup") in out  # fmt: skip
    assert "report-passage-missing: entry 1: no passage in report.passages.yaml" in out
    assert made_of(say("not looked up: {why}", why=say("x"))) is not None
