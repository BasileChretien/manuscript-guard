"""The gates that hold the manuscript to its own records keep the pattern and the values of
what they say (`said`): G7 on the references, the quotations, the searches and the authors'
earlier outputs, G11 on the comments, G13 on the letter, G1 on the harvested results and G4
on the citation style. `tests/test_said_text.py` holds the gates that read the prose alone."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from manuscript_guard import filed_comments, journal_style
from manuscript_guard.contracts import load_project
from manuscript_guard.contracts._schema import load_schema
from manuscript_guard.contracts.literature import _add
from manuscript_guard.currency.novelty import BINDING, Claim
from manuscript_guard.currency.records import Entry
from manuscript_guard.findings import Finding, Report
from manuscript_guard.gates import (
    citation_style,
    comments,
    harvested,
    identifier_confirmation,
    identifiers,
    novelty,
    quotations,
    recycling,
    revision,
    weak_sources,
)
from manuscript_guard.literature.related import Output
from manuscript_guard.said import Said, filled, made_of


def _pattern(said: str | None) -> str:
    """The pattern of what a finding says, which its values fill again to the same text."""
    assert isinstance(said, Said) and filled(said.pattern, said.values) == said
    return said.pattern


def _values(said: str | None) -> dict:
    made = made_of(said)
    assert made is not None
    return made["values"]


# ------------------------------------------------------------------------- earlier outputs


def _passage(kind: str, first: int = 3, last: int = 3, quoted: int = 0,
             cited: bool = False) -> recycling.Recycled:  # fmt: skip
    return recycling.Recycled(first, last, 0, 9, 60, quoted, kind, cited, 0, "the words")


def _recycled(passage: recycling.Recycled, *, due: bool = True, policy: str | None = None,
              copy: str = "smith2020.txt") -> Finding:  # fmt: skip
    return recycling._finding(Path("main.md"), "smith2020", Path(copy), "text", passage, due,
                              policy)  # fmt: skip


def test_a_repeated_passage_gives_its_lines_and_the_place_in_the_copy() -> None:
    one = _recycled(_passage(recycling.RESULTS))
    assert one.message == (
        "line 3 repeat 60 words of @smith2020 (line 1 of smith2020.txt), in the Results: "
        "'the words'")
    assert _pattern(one.message) == "{repeats}, in {part}: {passage}"
    values = _values(one.message)
    assert values["part"] == {"pattern": "the Results", "values": {}}
    assert values["repeats"]["values"] == {
        "first": 3, "words": 60, "key": "smith2020",
        "place": {"pattern": "line {line} of {file}",
                  "values": {"line": 1, "file": "smith2020.txt"}}}  # fmt: skip
    several = _recycled(_passage(recycling.RESULTS, last=9), copy="smith2020.pdf")
    repeats = _values(several.message)["repeats"]
    assert repeats["pattern"].startswith("lines {first}-{last} repeat")
    assert repeats["values"]["place"]["pattern"] == "page {page} of {file}"


def test_the_journals_policy_is_a_value_after_the_advice() -> None:
    policy = "Say so in the Methods"
    for passage in (_passage(recycling.METHODS), _passage(recycling.METHODS, cited=True)):
        hint = _recycled(passage, policy=policy).hint
        assert _pattern(hint) == "{advice} The journal's policy: {policy}."
        assert _values(hint)["policy"] == "'Say so in the Methods'"
    early = _recycled(_passage(recycling.METHODS), due=False, policy=policy).hint
    assert _pattern(early) == "{advice} A warning from internal-review."
    assert _values(early)["advice"]["pattern"] == "{advice} The journal's policy: {policy}."


def _output(kind: str = "preprint", key: str | None = "smith2020") -> Output:
    return Output("o1", kind, key, "A title", (), None, None, (), None, (), (), (), None, 4)


@pytest.mark.parametrize(("count", "opens"), [(1, "{count} passage, "), (2, "{count} passages, ")])
def test_an_earlier_version_repeated_has_a_pattern_for_one_and_for_several(
    count: int, opens: str
) -> None:
    copy = Path("smith2020.txt")
    finding = recycling._repeats_a_version(
        Path("related.yaml"), _output(), [(Path("main.md"), copy, _passage("x"))] * count,
        {copy: "text"})  # fmt: skip
    assert _pattern(finding.message).startswith(opens)
    values = _values(finding.message)
    assert (values["count"], values["words"]) == (count, 60 * count)
    assert values["kind"] == {"pattern": "preprint", "values": {}}


def test_every_kind_of_earlier_output_has_its_word() -> None:
    """The kinds are the schema's: one it gains without its word here would go untranslated."""
    kinds = load_schema("related")["$defs"]["output"]["properties"]["kind"]["enum"]
    assert {kind: str(said) for kind, said in recycling._KIND_SAID.items()} == {
        kind: kind for kind in kinds}  # fmt: skip


def test_an_earlier_output_not_compared_says_why_as_a_sentence() -> None:
    def why(key: str | None, unread: list[str], elsewhere: list[str]) -> dict:
        finding = recycling._not_compared(Path("related.yaml"), _output(key=key), unread, elsewhere)
        assert isinstance(finding.hint, Said)
        return _values(finding.message)["why"]

    assert why(None, [], [])["pattern"].startswith("it has no citation key")
    assert why("k", [], ["k.pdf", "k.txt"])["values"] == {"copies": ["k.pdf", "k.txt"]}
    assert why("k", [], [])["values"] == {"key": "k"}
    assert why("k", ["one", "two"], [])["values"] == {"first": "one", "rest": "two"}


# ------------------------------------------------------------------------------ the letter


def _checked(project: Path, seen: dict | None = None, **point: object) -> Finding:
    answer, claims, ok, _unsure = revision._check_point(
        load_project(project)[0], 2, "Reviewer 1", {"id": 3, "comment": "Why?", **point},
        {"submitted_files": {"a.md": "1"}, "submitted_paragraphs": {"p1": "old"}}, {"a.md": "1"},
        "warn", seen or {})  # fmt: skip
    assert not ok
    (finding,) = [found for report in (answer, *claims) for found in report.findings]
    return finding


def test_every_finding_on_a_point_names_it_as_a_value(project: Path) -> None:
    named = {"pattern": "round {round}, {reviewer} point {point}",
             "values": {"round": 2, "reviewer": "Reviewer 1", "point": 3}}  # fmt: skip
    revised = [{"kind": "manuscript", "name": "a.md"}]
    for finding, pattern in (
        (_checked(project), "{point} has no response"),
        (_checked(project, response="We did."),
         "{point} answers without naming a change or a reason for none"),
        (_checked(project, response="We did.", changed=revised), "{point}: {why}"),
    ):  # fmt: skip
        assert _pattern(finding.message) == pattern
        assert _values(finding.message)["point"] == named


def test_why_a_claimed_change_is_not_confirmed_is_a_sentence_of_its_own(project: Path) -> None:
    def why(kind: str, name: str) -> dict:
        finding = _checked(project, response="We did.", changed=[{"kind": kind, "name": name}])
        return _values(finding.message)["why"]

    assert why("manuscript", "b.md")["values"] == {"file": "b.md"}
    assert why("results", "no.key")["values"] == {"key": "no.key"}
    absent = why("figure", "no.png")
    assert absent["pattern"] == "the response names {kind} {file}, which does not exist"
    assert absent["values"] == {"kind": {"pattern": "figure", "values": {}}, "file": "no.png"}
    assert why("analysis", "../x")["values"]["folder"] == "analysis"


def test_a_section_a_quote_is_not_in_is_a_value(project: Path) -> None:
    seen = {"displays": {}, "rendered": "# Results\n\nThe risk of harm was high here.\n"}
    changed = [{"kind": "text", "quote": "The risk of harm was high here.", "section": "Methods"}]
    finding = _checked(project, seen, response="We did.", changed=changed)
    assert finding.code == "quoted-text-elsewhere"
    assert _values(finding.message)["section"] == "Methods"


def test_what_must_not_reach_the_journal_gives_the_field_and_the_words(project: Path) -> None:
    point = {"id": 3, "comment": "Why?", "response": "[AUTHOR: say why] See main.md:34."}
    placeholder, leak = revision._reply(
        load_project(project)[0], Path("r.yaml"), 1, "Reviewer 2", point, "warn", {}).findings
    assert _pattern(placeholder.message) == "{point}, `{field}`: {text} - {why}"
    values = _values(placeholder.message)
    assert (values["field"], values["text"]) == ("response", "'[AUTHOR: say why]'")
    assert values["why"]["pattern"] == "a place the author still has to write"
    assert _values(leak.message)["why"]["pattern"].startswith("a place in the source files")


# --------------------------------------------------------------------- harvested results


def test_a_harvested_fragment_gives_its_output_and_its_site(project: Path) -> None:
    fragment = SimpleNamespace(
        path=Path("est.json"), generated_by="analysis/est.py",
        harvested={"output": "out/est.csv"})  # fmt: skip
    loaded = load_project(project)[0]
    missing, declared = harvested.check_harvested(loaded, fragment).findings
    assert _values(missing.message) == {"output": "out/est.csv", "fragment": "est.json"}
    assert _values(declared.message)["script"] == "analysis/est.py"
    # A receipt that names no site: "the site" is a word to translate, a name is not.
    fragment.harvested["receipt"] = {"path": "receipts/caen.json"}
    _missing, receipt = harvested.check_harvested(loaded, fragment).findings
    assert _pattern(receipt.message) == (
        "the receipt of {site}, {file}, is gone since {fragment} was harvested")
    assert _values(receipt.message)["site"] == {"pattern": "the site", "values": {}}
    fragment.harvested["receipt"]["site"] = "Caen"
    held = harvested.input_at_site(fragment, {"path": "data/in.csv"})
    assert _values(held.message) == {"file": "data/in.csv", "site": "Caen"}


# ------------------------------------------------------------------------ claims of novelty


def test_how_far_a_search_got_is_a_sentence_of_its_own() -> None:
    entry = Entry(id="C3", sentence="The first study.", citekey=None, kind="novelty")
    claim = Claim(Path("main.md"), 3, "The first study.", sorted(BINDING)[0], "r", "the first")
    states = [novelty.searched(entry, [])]
    unsearched = novelty._said(claim, states, None, "drafting", Path("currency.yaml"))
    assert _values(unsearched.message) == {
        "words": "'the first'",
        "why": {"pattern": "{entry} is marked, not searched", "values": {"entry": "C3"}}}
    none = novelty._said(claim, [], None, "drafting", Path("currency.yaml"))
    assert _values(none.message)["why"]["pattern"] == "no entry in literature/currency.yaml"
    stale = novelty._said(claim, states, date(2026, 1, 2), "drafting", Path("currency.yaml"))
    assert _values(stale.message) == {"words": "'the first'", "day": "2026-01-02", "months": 6}


def test_an_entry_no_claim_has_gives_its_sentence_and_its_id() -> None:
    entry = Entry(id="C3", sentence="The first\nstudy.", citekey=None, kind="novelty")
    (finding,) = novelty._of_entry(
        entry, SimpleNamespace(searches={}, readings={}), Path("currency.yaml"), set())  # fmt: skip
    assert _values(finding.message)["sentence"] == "'The first study.'"
    assert _values(finding.hint) == {"entry": "C3"}


# ------------------------------------------------------------------------ the journal's style


def _style(monkeypatch: pytest.MonkeyPatch, project: Path, record: dict | None,
           references: dict) -> list[Finding]:  # fmt: skip
    monkeypatch.setattr(citation_style, "read_record", lambda *_: record)
    loaded = load_project(project)[0]
    return list(citation_style.check_style(
        loaded, {"references": references}, Path("j.yaml")).findings)  # fmt: skip


def test_a_style_not_stored_has_a_pattern_for_a_files_name(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (file,) = _style(monkeypatch, project, None, {"csl": "lancet.csl"})
    assert "a name with `.csl` is a file's" in _pattern(file.message)
    (name,) = _style(monkeypatch, project, None, {"csl": "The Lancet"})
    assert ".csl" not in _pattern(name.message)
    assert _values(name.message) == {"style": "'The Lancet'"}


def test_a_changed_style_lists_its_files_and_the_format_is_a_word(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = journal_style.files_of(load_project(project)[0], "the-lancet")
    folder.mkdir(parents=True)
    (folder / "parent.csl").write_bytes(b"other")
    record = {"style": "the-lancet", "file": "the-lancet.csl", "sha256": "0",
              "parent": {"file": "parent.csl", "sha256": "0"}, "retrieved_on": "2026-01-02",
              "citation_format": "author-date"}  # fmt: skip
    changed, format_ = _style(monkeypatch, project, record, {"csl": "the-lancet",
                                                             "numbered": True})  # fmt: skip
    assert _values(changed.message)["files"] == [
        {"pattern": "{file} (missing)", "values": {"file": "the-lancet.csl"}}, "parent.csl"]
    assert _pattern(format_.message).startswith("the profile says citations are numbered,")
    assert _values(format_.message)["format"] == {"pattern": "author-date", "values": {}}


# --------------------------------------------------------------------------------- comments


def test_every_block_a_comment_is_made_on_has_its_words() -> None:
    """The blocks are the schema's: one it gains without its words here goes untranslated."""
    finding = load_schema("comments")["properties"]["findings"]["items"]["properties"]
    blocks = finding["block"]["enum"]
    assert set(filed_comments._MADE_ON) == set(blocks)
    assert str(filed_comments.made_on("list item")) == "on a list item"


def _comment(place: tuple[str, int] | None, **finding: object) -> Finding:
    return comments._unanswered(
        Path("comments/v1/a.yaml"), {"commenter": "A. Reader", "document": "manuscript"},
        {"id": "C1", "block": "heading", "finding": "Why?", **finding}, set(), "warn",
        SimpleNamespace(of=lambda *_: place))  # fmt: skip


def test_a_comment_gives_its_place_its_words_and_its_notes() -> None:
    plain = _comment(None)
    assert _pattern(plain.message) == "{commenter} ({record}) {comment}, {place}: {words}"
    assert _values(plain.message) == {
        "commenter": "A. Reader", "record": "v1", "comment": "C1",
        "place": {"pattern": "on a heading", "values": {}}, "words": "Why?"}  # fmt: skip
    placed = _comment(("manuscript/main.md", 34), anchored="the words", unmatched=True,
                      resolved_in_word=True)  # fmt: skip
    values = _values(placed.message)
    assert values["place"]["pattern"] == "{block} in {file}, line {line}"
    assert values["notes"]["values"]["rest"] == {"pattern": "resolved in Word", "values": {}}
    quoted = _values(_comment(None, anchored="the words [...]", finding="").message)
    assert quoted["place"]["values"]["words"] == "the words"
    assert quoted["words"] == {"pattern": str(comments.NO_WORDS), "values": {}}


# ------------------------------------------------------------------- quotations, references


def test_a_quotation_lists_the_works_as_the_manuscript_cites_them() -> None:
    quotation = quotations.Quotation(4, "four words or more", ("a1", "b2"))
    here = quotations._not_here(Path("main.md"), quotation, ["a1", "b2"], False)
    assert _values(here.message) == {"quotation": "'four words or more'", "works": ["@a1", "@b2"]}
    for abstract_only, part in ((True, "only its abstract is stored"), (False, "no stored source")):
        unread = quotations._unchecked(Path("main.tex"), quotation, True, abstract_only)
        assert part in _pattern(unread.message)
        assert _values(unread.message)["works"] == [r"\cite{a1}", r"\cite{b2}"]


def test_what_is_wrong_with_an_entry_has_a_pattern_for_each_identifier() -> None:
    for fields, opens in (
        ({"doi": "11.1/x"}, "@{key}: the DOI {value}"), ({"pmid": "x"}, "@{key}: the PMID {value}"),
        ({"pmcid": "1"}, "@{key}: the PMCID {value}"),
        ({"eprint": "1", "eprinttype": "arxiv"}, "@{key}: the arXiv identifier {value}"),
        ({"isbn": "9783161484101"}, "@{key}: the ISBN {value} has a check digit"),
        ({"isbn": "online"}, "@{key}: the ISBN {value} holds no ISBN"),
    ):  # fmt: skip
        ((_code, message),) = identifiers.problems("a1", fields)
        assert _pattern(message).startswith(opens) and _values(message)["key"] == "a1"
    needs = dict(identifiers.problems("a1", {"type": "article"}))["reference-field-missing"]
    assert _pattern(needs) == "@{key}: an @{type} entry needs its {fields}, and has none"
    ((_code, undated),) = identifiers.undated("a1", {"type": "misc"})
    assert _values(undated) == {"key": "a1", "type": "misc"}


def test_locked_titles_have_a_pattern_for_one_and_for_several() -> None:
    title = {"title": "{Effects} of {Aspirin} on {Bleeding} {Risk} in {Adults}"}
    ((_code, one, _keys),) = identifiers.titles_locked({"a1": title})
    assert _values(one) == {"key": "a1", "words": ['"Aspirin"', '"Bleeding"', '"Risk"', "..."]}
    ((_code, four, _keys),) = identifiers.titles_locked({f"a{n}": title for n in range(4)})
    assert _values(four) == {"count": 4, "works": ["@a0", "@a1", "@a2", "..."]}


def test_an_identifier_key_gives_the_work_it_names() -> None:
    use = SimpleNamespace(citekey="arxiv:2101.01234", raw="", path=Path("main.md"), line=3,
                          span=None)  # fmt: skip
    work = identifier_confirmation.Work("", "Smith", "2020")
    values = _values(identifier_confirmation._finding(use, work).message)
    assert values["kind"] == {"pattern": "arXiv identifier", "values": {}}
    assert values["work"] == {"pattern": '"{title}" ({who})', "values": {
        "title": {"pattern": "a work with no title", "values": {}},
        "who": "Smith, 2020"}}  # fmt: skip


def test_an_effect_claimed_of_a_weak_source_gives_its_words_and_its_works() -> None:
    assert set(weak_sources._RUNG_SAID) == set(weak_sources.RUNGS)
    typed = weak_sources.Typed(("Letter", "Comment"), "2026-01-02")
    claim = weak_sources.WeakClaim(
        Path("main.md"), 3, "It causes it.", (("causes", "causation"), ("affects", "effect")),
        (("a1", typed),))  # fmt: skip
    values = _values(weak_sources.finding(claim).message)
    assert values["words"]["values"]["first"]["values"]["rung"] == {"pattern": "causation",
                                                                    "values": {}}  # fmt: skip
    assert values["works"] == {"pattern": "@{key} ({types}; looked up on {day})", "values": {
        "key": "a1", "types": ["Letter", "Comment"], "day": "2026-01-02"}}  # fmt: skip


def test_a_literature_key_defined_twice_is_a_value() -> None:
    reports: list[Report] = []
    for _ in range(2):
        _add({}, {"a.b": Path("ledger.yaml")}, {"key": "a.b", "value": 1}, "literature",
             "ledger", Path("attested.yaml"), reports)  # fmt: skip
    (finding,) = reports[0].findings
    assert _pattern(finding.message) == "literature key {key} is defined twice"
    assert _values(finding.message) == {"key": "'a.b'"}
