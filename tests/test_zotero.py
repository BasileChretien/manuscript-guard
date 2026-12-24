"""The Zotero client and G7 against a fake Better BibTeX.

Every test here runs without Zotero. The fake answers the three JSON-RPC calls G7 makes in
the shapes Better BibTeX 9.0.64 (Zotero 9.0.6) returned when probed on a real library of
4,688 items: `item.pandoc_filter` reports an unresolvable key with the number of items that
carry it, `item.search` with a condition returns only the matching items, and a pinned key
comes back in `note` spelled `citation-key: xyz`, not `Citation Key: xyz` as it is typed in
Extra.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from pathlib import Path

import pytest
from listening import listening

from manuscript_guard.contracts import load_namespace, load_project
from manuscript_guard.gates import check_citations
from manuscript_guard.zotero import (
    Lookup,
    Reference,
    ZoteroRefused,
    ZoteroUnavailable,
    client,
    find_citations,
    lookup,
    reset_cache,
)

HEPATIC = "fictionalHepaticCohort2021"
CLASS = "fictionalClassSignal2019"


def csl(key: str, pinned: bool, library: int = 1) -> dict:
    item = {"citation-key": key, "title": key, "type": "article-journal", "library": library}
    if pinned:
        item["note"] = f"citation-key: {key}"
    return item


class FakeBBT:
    """Answers `rpc(method, params, timeout)` like Better BibTeX, from a list of items.

    Library 1 is the user's own library; any other number is a group library.
    """

    def __init__(
        self,
        items: list[dict],
        refuse: set[str] = frozenset(),
        better_bibtex: str = "6.7.140",
        reset_key_on_change: bool = False,
    ) -> None:
        self.items = items
        self.refuse = refuse
        self.better_bibtex = better_bibtex
        self.reset_key_on_change = reset_key_on_change
        self.calls: list[tuple[str, object]] = []

    def __call__(self, method: str, params, timeout: int = 20):
        self.calls.append((method, params))
        if method in self.refuse:
            raise ZoteroRefused(f"Better BibTeX refused {method}: method not found")
        if method == "api.ready":
            # As Zotero 9.0.6 with 9.0.77 answered, and Zotero 6 with a Better BibTeX of 6.
            zotero = "9.0.6" if not self.better_bibtex.startswith(("6.", "7.")) else "6.0.30"
            return {"zotero": zotero, "betterbibtex": self.better_bibtex}
        if method == "item.export" and params[1] == "BetterBibTeX JSON":
            # Asked of the user's library, as an export with no library is, or of the one
            # it names; an item may say its library by name, as Zotero's do.
            asked = params[2] if len(params) > 2 else 1
            mine = {i["citation-key"] for i in self.items
                    if i["library"] in (asked, f"Group {asked}")}  # fmt: skip
            if not set(params[0]) <= mine:
                raise ZoteroRefused("Better BibTeX refused item.export: key not found")
            preferences = {"citekeyFormat": "auth.lower + shorttitle(3, 3) + year",
                           "resetKeyOnChange": self.reset_key_on_change}  # fmt: skip
            return json.dumps({"config": {"preferences": preferences}, "items": []})
        if method == "user.groups":
            ids = sorted({1} | {int(str(i["library"]).removeprefix("Group "))
                                for i in self.items})  # fmt: skip
            return [{"id": i, "name": "My Library" if i == 1 else f"Group {i}"} for i in ids]
        if method == "item.pandoc_filter":
            keys = params[0]
            library = params[2] if len(params) > 2 else 1
            result = {"errors": {}, "items": {}}
            for key in keys:
                carrying = [
                    i for i in self.items if i["citation-key"] == key and i["library"] == library
                ]
                if len(carrying) == 1:
                    result["items"][key] = dict(carrying[0], id=key)
                else:
                    result["errors"][key] = len(carrying)
            return result
        if method == "item.search":
            query = params[0]
            if query == "":
                return list(self.items)
            if isinstance(query, list):  # the pinned-items condition
                return [i for i in self.items if Reference(i["citation-key"], i).pinned]
            return [i for i in self.items if query in i["citation-key"]]
        raise AssertionError(f"unexpected call {method}")


@pytest.fixture(autouse=True)
def fresh_cache():
    reset_cache()
    yield
    reset_cache()


def online(monkeypatch, fake: FakeBBT) -> FakeBBT:
    monkeypatch.setattr(client, "rpc", fake)
    monkeypatch.setattr("manuscript_guard.gates.citations.available", lambda: True)
    return fake


def g7(root: Path):
    project, _ = load_project(root)
    _namespace, _results, literature, _ = load_namespace(project)
    return check_citations(project, literature)


def failure_codes(report) -> set[str]:
    return {f.code for f in report.failures}


def all_codes(report) -> set[str]:
    return {f.code for f in report.findings}


# ---------------------------------------------------------------- what counts as pinned


@pytest.mark.parametrize(
    "note",
    [
        "citation-key: wadaHistoryCurrentState2011",  # what Better BibTeX returns
        "Citation Key: wadaHistoryCurrentState2011",  # what the author types in Extra
        "PMID: 1\ncitation-key: wadaHistoryCurrentState2011",
        "  CITATION KEY:wadaHistoryCurrentState2011",
    ],
)
def test_a_pin_is_recognised_in_either_spelling(note: str) -> None:
    assert Reference("wadaHistoryCurrentState2011", {"note": note}).pinned


@pytest.mark.parametrize(
    "note",
    ["", "Japanese title: 犯罪白書", "the citation-key: field is empty", "citation-key:"],
)
def test_a_note_without_a_pin_line_is_not_a_pin(note: str) -> None:
    assert not Reference("k", {"note": note}).pinned


# ---------------------------------------------------------------- lookup


def test_lookup_asks_about_the_cited_keys_only(monkeypatch) -> None:
    fake = FakeBBT([csl("a", True), csl("b", False), csl("d", True), csl("d", False)])
    monkeypatch.setattr(client, "rpc", fake)

    found = lookup(("a", "b", "c", "d"))

    assert found.found == {"a", "b"}
    assert found.pinned == {"a"}
    assert found.unpinned == {"b"}
    assert found.missing == {"c"}
    assert found.ambiguous == {"d": 2}
    assert ("item.search", [""]) not in fake.calls


def test_a_key_held_by_a_group_library_is_found_there(monkeypatch) -> None:
    fake = FakeBBT([csl("mineKey2019", True), csl("groupKey2020", True, library=7)])
    monkeypatch.setattr(client, "rpc", fake)
    result = lookup(("groupKey2020", "mineKey2019"))
    assert result.found == {"groupKey2020", "mineKey2019"}
    assert result.pinned == result.found
    assert not result.missing
    assert ("item.pandoc_filter", [["groupKey2020"], True, 7]) in fake.calls


def test_the_number_of_calls_does_not_grow_with_the_number_of_keys(monkeypatch) -> None:
    """A first version searched once per unresolved key: 3,000 cited keys Zotero did not hold
    (tests/test_robustness.py) kept a check waiting on Zotero for twenty minutes."""
    fake = FakeBBT([csl("a", True), csl("g", True, library=7)])
    monkeypatch.setattr(client, "rpc", fake)
    result = lookup(tuple(f"missingKey{i}" for i in range(3000)) + ("a",))
    assert len(result.missing) == 3000 and result.found == {"a"}
    # the user library, the list of libraries, the one group library, Better BibTeX's
    # version, the pinned search
    assert len(fake.calls) == 5


@pytest.mark.parametrize(("better_bibtex", "pinned"), [("8.0.0", True), ("9.0.77", True),
                                                       ("7.0.5", False), ("6.7.140", False)])
def test_from_better_bibtex_8_every_key_is_pinned(
    monkeypatch, better_bibtex: str, pinned: bool
) -> None:
    """Better BibTeX 8 moved every key into Zotero's own Citation Key field, where it is not
    regenerated, and wrote no `Citation Key:` line in Extra: "keys are always pinned now"
    (its 8.0.0 changelog). Its pin, on Zotero 9 with 9.0.77, left Extra empty, so every key
    of the athlete-leakage study read as unpinned and the build was refused for good."""
    fake = FakeBBT([csl("a", False), csl("b", False)], better_bibtex=better_bibtex)
    monkeypatch.setattr(client, "rpc", fake)
    result = lookup(("a", "b"))
    assert result.found == {"a", "b"}
    assert result.pinned == (result.found if pinned else frozenset())


def test_a_better_bibtex_that_gives_no_version_is_held_to_extra(monkeypatch) -> None:
    fake = FakeBBT([csl("a", True), csl("b", False)], refuse={"api.ready"})
    monkeypatch.setattr(client, "rpc", fake)
    assert lookup(("a", "b")).unpinned == {"b"}


def test_a_better_bibtex_8_that_renews_keys_or_gives_no_preferences_is_held_to_extra(
    monkeypatch,
) -> None:
    """Round 1 of #540: Better BibTeX 9.0.77 lists `resetKeyOnChange` among the preferences
    its JSON export carries, and with it on, a key changes with its item. Then, or where the
    export gives no preferences, a key is pinned only by Extra."""
    fake = FakeBBT([csl("a", True), csl("b", False)], better_bibtex="9.0.77",
                   reset_key_on_change=True)  # fmt: skip
    monkeypatch.setattr(client, "rpc", fake)
    assert lookup(("a", "b")).unpinned == {"b"}
    reset_cache()
    fake = FakeBBT([csl("a", True), csl("b", False)], better_bibtex="9.0.77",
                   refuse={"item.export"})  # fmt: skip
    monkeypatch.setattr(client, "rpc", fake)
    assert lookup(("a", "b")).unpinned == {"b"}


def test_the_preferences_are_read_by_a_key_of_the_users_library(monkeypatch) -> None:
    """Round 2 of #540: the first key in order was a group library's, the export asked the
    user's library for it, and every key was held to Extra again."""
    fake = FakeBBT([csl("mineKey2019", False), csl("aGroupKey2020", False, library=7)],
                   better_bibtex="9.0.77")  # fmt: skip
    monkeypatch.setattr(client, "rpc", fake)
    result = lookup(("aGroupKey2020", "mineKey2019"))
    assert result.found == result.pinned == {"aGroupKey2020", "mineKey2019"}
    assert ("item.export", [["mineKey2019"], "BetterBibTeX JSON"]) in fake.calls


def test_keys_of_a_group_library_alone_are_pinned_under_better_bibtex_8(
    monkeypatch,
) -> None:
    """F02 of the Known-gaps triage: the preferences were read by an export that names no
    library, so a group's key alone read none and was held to Extra, which Better BibTeX 8
    leaves empty. The export is asked of the library that holds the key (9.0.77 takes it as
    a third parameter): a group's key alone is pinned, a key of the user's library is still
    the one asked where there is one, and the whole-library fallback asks with a key of the
    user's library, or of a group with its number, whether an item says its library by
    number or by name."""
    alone = FakeBBT([csl("g", False, library=7)], better_bibtex="9.0.77")
    monkeypatch.setattr(client, "rpc", alone)
    assert lookup(("g",)).pinned == {"g"}
    assert ("item.export", [["g"], "BetterBibTeX JSON", 7]) in alone.calls
    reset_cache()
    both = FakeBBT([csl("g", False, library=7), csl("m", False)], better_bibtex="9.0.77")
    monkeypatch.setattr(client, "rpc", both)
    assert lookup(("g", "m")).pinned == {"g", "m"}
    assert ("item.export", [["m"], "BetterBibTeX JSON"]) in both.calls
    reset_cache()
    fallback = FakeBBT([csl("aGroup", False, library=7), csl("zMine", False)],
                       better_bibtex="9.0.77", refuse={"item.pandoc_filter"})  # fmt: skip
    monkeypatch.setattr(client, "rpc", fallback)
    result = lookup(("aGroup", "zMine"))
    assert result.found == {"aGroup", "zMine"} and result.pinned == {"aGroup", "zMine"}
    assert ("item.export", [["zMine"], "BetterBibTeX JSON"]) in fallback.calls
    reset_cache()
    # A group alone in the fallback, its items naming their library as Zotero's do.
    named = FakeBBT([dict(csl("aGroup", False, library=7), library="Group 7")],
                    better_bibtex="9.0.77", refuse={"item.pandoc_filter"})  # fmt: skip
    monkeypatch.setattr(client, "rpc", named)
    assert lookup(("aGroup",)).pinned == {"aGroup"}
    assert ("item.export", [["aGroup"], "BetterBibTeX JSON", 7]) in named.calls
    reset_cache()
    # The other side: set to give a key anew when its item changes, a group's key is held
    # to Extra, as one of the user's library is.
    resetting = FakeBBT([csl("g", False, library=7)], better_bibtex="9.0.77",
                        reset_key_on_change=True)  # fmt: skip
    monkeypatch.setattr(client, "rpc", resetting)
    assert lookup(("g",)).pinned == frozenset()


def test_an_export_given_as_a_list_is_read(monkeypatch) -> None:
    """Round 2 of #540: `export` reads a result that is a list holding the text; so does the
    reading of the preferences."""
    fake = FakeBBT([csl("a", False)], better_bibtex="9.0.77")

    def as_a_list(method: str, params, timeout: int = 20):
        answer = fake(method, params, timeout)
        return [answer] if method == "item.export" else answer

    monkeypatch.setattr(client, "rpc", as_a_list)
    assert lookup(("a",)).pinned == {"a"}


def test_sync_bib_writes_zoteros_export_of_the_cited_keys(project: Path, monkeypatch) -> None:
    """`sync-bib` writes references.bib as Better BibTeX exports the keys the text cites, in
    the example as it stood before `lookup` wrote an entry there, which sync-bib keeps (A1)."""
    from conftest import before_the_example_cited_a_doi

    from manuscript_guard.gates.citations import sync_bib
    from manuscript_guard.text.reader import citation_uses

    loaded = load_project(before_the_example_cited_a_doi(project))[0]
    keys = sorted({use.citekey for use in citation_uses(loaded, whole=True)})
    calls = []
    monkeypatch.setattr(client, "rpc", lambda *call, **_: calls.append(call) or "@misc{k}\n")
    path, count = sync_bib(loaded)
    assert path.read_text(encoding="utf-8") == "@misc{k}\n"
    assert calls == [("item.export", [keys, "biblatex"])] and count == len(keys) > 0


def test_the_whole_library_fallback_takes_a_better_bibtex_8_key_as_pinned(monkeypatch) -> None:
    """Round 1 of #540: the fallback for a Better BibTeX without the fast calls reads the
    version too."""
    fake = FakeBBT([csl("a", False), csl("b", False)], better_bibtex="9.0.77",
                   refuse={"item.pandoc_filter"})  # fmt: skip
    monkeypatch.setattr(client, "rpc", fake)
    assert lookup(("a", "b")).pinned == {"a", "b"}


def test_a_better_bibtex_without_the_fast_calls_falls_back_to_the_library(monkeypatch) -> None:
    fake = FakeBBT([csl("a", True), csl("b", False)], refuse={"item.pandoc_filter"})
    monkeypatch.setattr(client, "rpc", fake)
    result = lookup(("a", "b", "c"))
    assert result == Lookup(found=frozenset("ab"), pinned=frozenset("a"), missing=frozenset("c"))
    assert ("item.search", [""]) in fake.calls


def test_a_timeout_says_zotero_is_busy_not_that_it_is_not_running(monkeypatch) -> None:
    def slow(*_args, **_kwargs):
        raise urllib.error.URLError(TimeoutError("timed out"))

    monkeypatch.delenv(client.NO_ZOTERO, raising=False)  # the transport is a fake
    monkeypatch.setattr(client, "_open_here", slow)
    with pytest.raises(ZoteroUnavailable) as caught:
        client.rpc("item.search", [""], timeout=1)
    assert "did not answer" in str(caught.value)
    assert "Is Zotero running" not in str(caught.value)


def test_a_refused_connection_asks_whether_zotero_is_running(monkeypatch) -> None:
    asked: list[object] = []

    def refused(target, *_args, **_kwargs):
        asked.append(target)
        raise urllib.error.URLError(ConnectionRefusedError(10061, "refused"))

    monkeypatch.delenv(client.NO_ZOTERO, raising=False)  # the transport is a fake
    monkeypatch.setattr(client, "_open_here", refused)
    with pytest.raises(ZoteroUnavailable) as caught:
        client.rpc("item.search", [""], timeout=1)
    assert "Is Zotero running" in str(caught.value)
    assert len(asked) == 1, "the refusal came from the fake, not from the switch"


def test_a_proxy_the_environment_names_is_never_asked_for_zotero(monkeypatch) -> None:
    """Zotero is on this computer. With `http_proxy` set, as on a hospital's network, `urllib`
    sent the citation keys and the searches of the library to the proxy, and an open Zotero was
    said to be closed."""
    here, proxy = [], []
    with listening(here, b'{"result": "ready"}') as zotero, listening(proxy) as elsewhere:
        monkeypatch.delenv(client.NO_ZOTERO, raising=False)  # its address is a stand-in's
        for name in ("no_proxy", "NO_PROXY"):
            monkeypatch.delenv(name, raising=False)
        monkeypatch.setenv("http_proxy", elsewhere)
        # `urlopen` keeps the first opener it made: this is the first call of a process.
        monkeypatch.setattr(urllib.request, "_opener", None)
        monkeypatch.setattr(client, "PING", f"{zotero}/connector/ping")
        monkeypatch.setattr(client, "ENDPOINT", f"{zotero}/better-bibtex/json-rpc")
        assert client._ping(5)
        assert client.rpc("api.ready", [], timeout=5) == "ready"
    assert here == ["/connector/ping", "/better-bibtex/json-rpc"]
    assert proxy == []


# ---------------------------------------------------------------- G7 with Zotero running


def test_pins_spelled_as_better_bibtex_spells_them_pass(project: Path, monkeypatch) -> None:
    """The false positive that failed all 57 citations of a real paper, every one pinned."""
    online(monkeypatch, FakeBBT([csl(HEPATIC, True), csl(CLASS, True)]))
    report = g7(project)
    assert not failure_codes(report)
    assert "pinning-unchecked" not in all_codes(report)


def test_g7_asks_zotero_about_the_cited_keys_only(project: Path, monkeypatch) -> None:
    fake = online(monkeypatch, FakeBBT([csl(HEPATIC, True), csl(CLASS, True)]))
    g7(project)
    assert ("item.search", [""]) not in fake.calls
    assert ("item.pandoc_filter", [[CLASS, HEPATIC], True]) in fake.calls


def test_a_zotero_that_cannot_be_read_is_not_called_absent(project: Path, monkeypatch) -> None:
    def busy(*_args, **_kwargs):
        raise ZoteroUnavailable("Better BibTeX did not answer item.pandoc_filter within 20 s")

    monkeypatch.setattr(client, "rpc", busy)
    monkeypatch.setattr("manuscript_guard.gates.citations.available", lambda: True)
    report = g7(project)
    messages = " ".join(f.message for f in report.findings)
    assert "zotero-unreadable" in all_codes(report)
    assert "could not be read" in messages
    assert "not running" not in messages


def test_g7_passes_the_keys_of_a_group_library_under_better_bibtex_8(
    project: Path, monkeypatch
) -> None:
    """F02 of the Known-gaps triage: a manuscript citing only a group library's works
    failed each as `citation-key-unpinned`; it passes. Where a key is unpinned, the hint
    names Better BibTeX's preferences, which read as the key's. A known gap still (DESIGN.md,
    Known gaps, "From Better BibTeX 8, a timeout reading the preferences skips G7's Zotero
    side"): a timeout in the export skips it as `zotero-unreadable`."""
    group = [csl(HEPATIC, False, library=7), csl(CLASS, False, library=7)]
    online(monkeypatch, FakeBBT(group, better_bibtex="9.0.77"))
    assert "citation-key-unpinned" not in all_codes(g7(project))
    reset_cache()
    online(monkeypatch, FakeBBT(group, better_bibtex="9.0.77", reset_key_on_change=True))
    unpinned = [f for f in g7(project).failures if f.code == "citation-key-unpinned"]
    assert sorted(f.message for f in unpinned) == [
        f"@{CLASS} is not pinned in Zotero", f"@{HEPATIC} is not pinned in Zotero"]
    assert all("is taken as pinned where Better BibTeX's preferences can be read" in f.hint
               for f in unpinned)  # fmt: skip
    reset_cache()

    class SlowExport(FakeBBT):
        def __call__(self, method: str, params, timeout: int = 20):
            if method == "item.export":
                raise ZoteroUnavailable("Better BibTeX did not answer item.export within 20 s")
            return super().__call__(method, params, timeout)

    online(monkeypatch, SlowExport([csl(HEPATIC, False), csl(CLASS, False)],
                                   better_bibtex="9.0.77"))  # fmt: skip
    report = g7(project)
    assert "zotero-unreadable" in all_codes(report)
    assert "citation-key-unpinned" not in failure_codes(report)


def test_nothing_cited_means_nothing_to_warn_about(project: Path, monkeypatch) -> None:
    """An empty references.bib in a new project is not a problem until something is cited."""
    main = project / "manuscript" / "main.md"
    main.write_text(main.read_text(encoding="utf-8").replace("@", "at-"), encoding="utf-8")
    (project / "literature" / "references.bib").write_text("", encoding="utf-8")
    monkeypatch.setattr("manuscript_guard.gates.citations.available", lambda: False)
    assert "no-reference-source" not in all_codes(g7(project))


def test_an_empty_bib_is_called_empty_not_absent(project: Path, monkeypatch) -> None:
    (project / "literature" / "references.bib").write_text("", encoding="utf-8")
    monkeypatch.setattr("manuscript_guard.gates.citations.available", lambda: False)
    report = g7(project)
    [finding] = [f for f in report.findings if f.code == "no-reference-source"]
    assert finding.message.startswith("references.bib is empty")


# ---------------------------------------------------------------- citations in source


def test_a_citation_group_wrapped_onto_a_new_line_keeps_its_first_key() -> None:
    """The first key of a wrapped group used to be found by neither pattern."""
    text = "x [@alphaKey2022;\n@betaKey2023]. y [@gammaKey2019; @deltaKey2020].\n"
    uses = find_citations(text, Path("m.md"))
    expected = {"alphaKey2022", "betaKey2023", "gammaKey2019", "deltaKey2020"}
    assert {u.citekey for u in uses} == expected
    assert not any(u.narrative for u in uses)
    assert {u.citekey: u.line for u in uses}["betaKey2023"] == 2


def test_a_blank_line_ends_a_citation_group() -> None:
    """A stray "[" must not swallow the next paragraph's citations into a group."""
    text = "see [the note\n\nAs @jonesKey2021 showed [@smithKey2020].\n"
    uses = {u.citekey: u.narrative for u in find_citations(text, Path("m.md"))}
    assert uses == {"jonesKey2021": True, "smithKey2020": False}


def run_of_brackets(count: int) -> str:
    """Opening brackets around a number, none holding an `@`."""
    return "[" * count + "9.99" + "]" * count + "\n"


def test_a_run_of_brackets_is_read_in_linear_time(assert_linear) -> None:
    """`BRACKETED.finditer` opened a group at every `[` and read on to the next `]` or blank
    line before it found no `@` there: 5,000 brackets took three seconds a call, and `check`
    makes two on each file, one in G7 and one in the writing gate."""

    def cite(text: str) -> None:
        find_citations(text, Path("m.md"))

    assert_linear(run_of_brackets, cite, 250, "citations in a run of brackets")


def brackets_over_a_blank_line(count: int) -> str:
    """Opening brackets, a blank line, and only then an `@` and a `]`."""
    return "[" * count + "\n\n@k]\n"


def test_brackets_over_a_blank_line_are_read_in_linear_time(assert_linear) -> None:
    """A blank line ends a group, so none of these brackets opens one, though an `@` and a
    `]` come after them. Only the stop at the blank line tells them apart from brackets
    that do: read without it, each is tried against the pattern, which reads on to the
    blank line and fails, and the run takes time in its square again."""

    def cite(text: str) -> None:
        find_citations(text, Path("m.md"))

    assert_linear(brackets_over_a_blank_line, cite, 500, "brackets over a blank line")


def citing_lines(count: int) -> str:
    """`count` lines, each with two narrative citations and a group of two."""
    return "".join(f"As @n{i} found [@b{i}; @c{i}], and so did @m{i}.\n" for i in range(count))


def test_many_citations_are_found_in_linear_time(assert_linear) -> None:
    """Each citation's line was counted from the top of the file, and each narrative one was
    looked for among every group found before it."""

    def cite(text: str) -> None:
        find_citations(text, Path("m.md"))

    assert_linear(citing_lines, cite, 100, "many citations")


def test_a_group_is_read_as_the_pattern_reads_it() -> None:
    """What counts as a citation group is `BRACKETED`, as pandoc's syntax is written into it.
    Read in one pass, every text here gives the groups the pattern's own search gives, at the
    same places: brackets inside a group, `@` outside one, wrapped and blank lines, carriage
    returns, and groups left open."""
    import random

    from manuscript_guard.zotero.citations import BRACKETED, bracketed

    rng = random.Random(20260927)
    pieces = ["[", "]", "@", "@k", "a", " ", "\t", "\n", "\n\n", "\n \t\n", "\r\n", "\\"]
    for _ in range(20000):
        text = "".join(rng.choice(pieces) for _ in range(rng.randint(0, 24)))
        expected = [(m.span(), m.span("body")) for m in BRACKETED.finditer(text)]
        assert [(m.span(), m.span("body")) for m in bracketed(text)] == expected, repr(text)


# ---------------------------------------------------------------- what a live build would meet


def test_a_closed_zotero_is_said_as_not_running(monkeypatch) -> None:
    from manuscript_guard.zotero import NOT_RUNNING, readiness

    monkeypatch.setattr(client, "_ping", lambda timeout: False)
    monkeypatch.setattr(client, "rpc", FakeBBT([csl("a", True)]))
    assert readiness(("a",)).state == NOT_RUNNING


def test_a_zotero_without_better_bibtex_is_said_as_such(monkeypatch) -> None:
    """Zotero answers its ping, and nothing answers Better BibTeX's address: Zotero gives a
    404 there when the plugin is not installed."""
    from manuscript_guard.zotero import NO_BETTER_BIBTEX, readiness

    def not_found(*_args, **_kwargs):
        raise urllib.error.HTTPError(client.ENDPOINT, 404, "Not Found", {}, None)

    monkeypatch.setattr(client, "_ping", lambda timeout: True)
    monkeypatch.delenv(client.NO_ZOTERO, raising=False)  # the transport is a fake
    monkeypatch.setattr(client, "_open_here", not_found)
    assert readiness(("a",)).state == NO_BETTER_BIBTEX


def test_a_better_bibtex_that_does_not_answer_in_time_is_said_as_busy(monkeypatch) -> None:
    from manuscript_guard.zotero import BUSY, readiness

    def slow(*_args, **_kwargs):
        raise urllib.error.URLError(TimeoutError("timed out"))

    monkeypatch.setattr(client, "_ping", lambda timeout: True)
    monkeypatch.delenv(client.NO_ZOTERO, raising=False)  # the transport is a fake
    monkeypatch.setattr(client, "_open_here", slow)
    found = readiness(("a",))
    assert found.state == BUSY
    assert "did not answer" in found.detail


def test_keys_the_library_does_not_hold_are_named(monkeypatch) -> None:
    from manuscript_guard.zotero import KEYS_MISSING, readiness

    monkeypatch.setattr(client, "_ping", lambda timeout: True)
    monkeypatch.setattr(client, "rpc", FakeBBT([csl("a", True), csl("d", True), csl("d", False)]))
    found = readiness(("a", "b", "d", "c"))
    assert found.state == KEYS_MISSING
    assert found.missing == ("b", "c")
    assert found.ambiguous == ("d",)
    assert not found.ready


def test_a_library_holding_every_key_is_ready(monkeypatch) -> None:
    from manuscript_guard.zotero import readiness

    monkeypatch.setattr(client, "_ping", lambda timeout: True)
    monkeypatch.setattr(client, "rpc", FakeBBT([csl("a", True), csl("b", False)]))
    assert readiness(("b", "a", "a")).ready
    # A Better BibTeX too old to know api.ready still answers.
    monkeypatch.setattr(client, "rpc", FakeBBT([csl("a", True)], refuse={"api.ready"}))
    assert readiness(("a",)).ready
