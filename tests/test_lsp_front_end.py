"""`lsp` for a front end that runs the check itself, as the desktop app does after each save.

With `wholeCheck` off the server starts no check and no spare process, so that one save has one
check. It gives of each Markdown file open what G2's pass says of the text as it is, from the
open on, with the version of the text it read.
"""

from __future__ import annotations

import asyncio
import json
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("pygls")

from lsp_client import Client, uri  # noqa: E402

from manuscript_guard.editor import runs, server, unsaved  # noqa: E402

TYPED = "We saw 7.77 of them."


def _numbers(found: list[dict]) -> list[str]:
    return [one["message"] for one in found if one["code"] == "unclassified-number"]


def test_a_front_end_that_checks_itself_is_given_the_reading_of_the_text_and_no_check(
    project: Path,
) -> None:
    main = project / "manuscript" / "main.md"
    text = main.read_text(encoding="utf-8")
    typed = text.replace("# Results\n", f"# Results\n\n{TYPED}\n", 1)
    main.write_text(typed, encoding="utf-8", newline="\n")
    client = Client(project, options={"wholeCheck": False})
    try:
        # On the open, with nothing typed since: the number the file holds is said at once.
        client.open(main)
        found = client.until(lambda: _numbers(client.of(main)), 60, "the reading of the open file")
        assert len(found) == 1 and "'7.77'" in found[0]
        (mark,) = [one for one in client.of(main) if one["code"] == "unclassified-number"]
        line = typed[: typed.index("7.77")].count("\n")
        assert mark["range"] == {"start": {"line": line, "character": 7},
                                 "end": {"line": line, "character": 11}}  # fmt: skip
        assert mark["data"]["route"]["skill"] and mark["data"]["gate"] == "G2"
        assert _watched(client) == {"paper.yaml", "**/*", "authors.yaml", "*"}
        assert client.published[-1][1] == 1, "the version of the text it read"

        # Saved, it is read still, and nothing is checked.
        client.save(main, typed.replace("7.77", "8.88", 1))
        client.until(lambda: "'8.88'" in "".join(_numbers(client.of(main))), 60, "the next reading")
        assert client.published[-1][1] == 2
        assert not [one for one in _numbers(client.of(main)) if "'7.77'" in one]

        _lists_what_the_text_can_use(client, main)

        # A result renamed by the analysis: the front end says so, and the text is read again.
        results = project / "results" / "01_disproportionality.json"
        document = json.loads(results.read_text(encoding="utf-8"))
        document["values"]["ror.renamed"] = document["values"].pop("ror.point")
        results.write_text(json.dumps(document), encoding="utf-8")
        client.changed_on_disk(results)
        client.until(lambda: "unresolved-binding" in {one["code"] for one in client.of(main)},
                     60, "the reading of the new results")  # fmt: skip

        client.request("workspace/executeCommand", {
            "command": server.CHECK, "arguments": [uri(main)]})  # fmt: skip
        client.until(lambda: "left to the front end" in client.logged[-1], 60, "the refusal")
        assert client.runs_begun() == 0
        # Nothing of a file that is not open, which the front end's own check says.
        assert {path for path, _version, _found in client.published} == {
            path for path, _version, _found in client.published[:1]}  # fmt: skip
    finally:
        client.close()


def _watched(client: Client) -> set[str]:
    """The files the server last asked to be told of, by pattern."""
    options = client.registered[-1]["registrations"][0]["registerOptions"]
    return {one["globPattern"]["pattern"] for one in options["watchers"]}


def _lists_what_the_text_can_use(client: Client, main: Path) -> None:
    """The list a front end asks for, and the same offered where `{{` and `[@` are typed."""
    asked = {"textDocument": {"uri": uri(main)}}
    listed = client.request(server.USABLE, asked)
    assert listed["why"] is None and len(listed["results"]) > 40 and len(listed["works"]) == 3
    odds = {one["name"]: one["shown"] for one in listed["results"]}["results.ror.point"]
    apart = client.request(server.USABLE, {"textDocument": {"uri": uri(main.parents[2] / "a.md")}})
    assert apart["results"] == [] and "paper.yaml" in apart["why"]

    assert client.initialized["capabilities"]["completionProvider"]["triggerCharacters"] == [
        "{", "@"]  # fmt: skip
    text = main.read_text(encoding="utf-8") + "\nOdds {{ror}} and [@fic].\n"
    client.change(main, text)
    line, typed = text.count("\n") - 1, "Odds {{ror}} and [@fic]."

    def offered(after: str) -> list[dict]:
        at = {"line": line, "character": typed.index(after) + len(after)}
        return client.request("textDocument/completion", {**asked, "position": at})["items"]

    (point,) = [one for one in offered("{{ror") if one["label"] == "results.ror.point"]
    assert point["labelDetails"] == {"description": odds} and odds in point["filterText"]
    assert "analysis/01_disproportionality.py" in point["documentation"]
    assert point["textEdit"] == {
        "newText": "results.ror.point}}",
        "range": {"start": {"line": line, "character": 7}, "end": {"line": line, "character": 12}},
    }
    works = offered("[@fic")
    assert [one["label"] for one in works] == [one["name"] for one in listed["works"]]
    assert "Fictional and Fictional, 2021" in works[0]["filterText"]
    at = {"line": line, "character": 4}
    assert client.request("textDocument/completion", {**asked, "position": at}) is None


class Text:
    """One open document, as pygls keeps it."""

    version, source = 1, "One line.\n"


class Speaks:
    """What `Editor` asks of pygls, kept."""

    def __init__(self) -> None:
        self.published: list = []
        self.messages: dict[str, list[str]] = {}
        #: What it is told besides, and each list, in the order they are sent.
        self.sent: list = []
        self.protocol = SimpleNamespace(notify=lambda *said: self.sent.append(said))
        self.workspace = SimpleNamespace(position_encoding="utf-16",
                                         get_text_document=lambda _uri: Text)  # fmt: skip

    def text_document_publish_diagnostics(self, params) -> None:
        self.published.append((Path(params.uri).name, len(params.diagnostics)))
        self.sent.append((params.uri, params.version, len(params.diagnostics)))
        self.messages[Path(params.uri).name] = [one.message for one in params.diagnostics]

    def window_log_message(self, params) -> None:
        pass


@pytest.fixture
def counted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """An editor of a small project, with each check and each spare it starts counted. A check
    finds one thing in the open file and one in another."""
    (tmp_path / "manuscript").mkdir()
    (tmp_path / "paper.yaml").write_text("title: A paper\nstage: drafting\n", encoding="utf-8")
    paths = [tmp_path / "manuscript" / "main.md", tmp_path / "manuscript" / "other.md"]
    for path in paths:
        path.write_text(Text.source, encoding="utf-8")
    started: list[str] = []
    found = [{"gate": "G4", "code": "a-code", "severity": "fail", "message": "said", "line": 1,
              "col": 1, "last_col": 3, "path": str(path)} for path in paths]  # fmt: skip

    async def run_check(_root: Path, **_given) -> runs.Outcome:
        started.append("check")
        await asyncio.sleep(0)
        return runs.Outcome({"findings": found, "counts": {}}, "", "")

    async def start_spare(_root: Path) -> SimpleNamespace:
        started.append("spare")
        return SimpleNamespace()

    async def end(_spare) -> None:
        started.append("spare ended")

    monkeypatch.setattr(runs, "run_check", run_check)
    monkeypatch.setattr(runs, "start_spare", start_spare)
    monkeypatch.setattr(runs, "take", lambda waiting: (None, waiting))
    monkeypatch.setattr(runs, "end", end)
    monkeypatch.setattr(runs, "summary", lambda _report: "")
    return server.Editor(Speaks()), paths[0], started


async def _still(editor: server.Editor) -> None:
    """Until no run and no reading is under way."""
    for _ in range(2000):
        await asyncio.sleep(0.005)
        reading = [one.waiting for one in editor.opened.values()]
        if not any(one.runs.running for one in editor.projects.values()) and not any(
            one is not None and not one.done() for one in reading
        ):
            return
    raise AssertionError("something is still running")


def _params(path: Path, **more) -> SimpleNamespace:
    return SimpleNamespace(text_document=SimpleNamespace(uri=path.as_uri(), **more))


@pytest.mark.parametrize(("whole", "checks"), [(True, 2), (False, 0)])
def test_one_save_has_one_check_the_front_end_s(counted, whole: bool, checks: int) -> None:
    editor, main, started = counted
    editor._configure({"wholeCheck": whole})

    async def session() -> None:
        await editor.did_open(_params(main, text=Text.source))
        await _still(editor)
        await editor.did_save(_params(main))
        await _still(editor)

    asyncio.run(session())
    assert started.count("check") == checks
    assert ("spare" in started) == whole


def test_the_check_is_handed_over_and_taken_back_while_the_editor_is_open(counted) -> None:
    editor, main, started = counted
    said = editor.server.published

    def settings(whole: bool) -> SimpleNamespace:
        return SimpleNamespace(settings={server.SECTION: {"wholeCheck": whole}})

    async def session() -> None:
        await editor.did_open(_params(main, text=Text.source))
        await _still(editor)
        assert dict(said) == {"main.md": 1, "other.md": 1}
        await editor.configure(settings(False))
        await _still(editor)
        assert dict(said) == {"main.md": 0, "other.md": 0}, "what the check said is taken away"
        assert started == ["spare", "check", "spare ended"]
        await editor.did_save(_params(main))
        await _still(editor)
        assert started.count("check") == 1
        # Handed over while a run is under way, with another waiting: neither shows anything.
        await editor.configure(settings(True))
        editor.check(editor.projects[unsaved.key(main.parent.parent)])
        await editor.configure(settings(False))
        await _still(editor)
        assert started.count("check") == 2 and dict(said) == {"main.md": 0, "other.md": 0}
        await editor.configure(settings(True))
        await _still(editor)
        assert started.count("check") == 3 and dict(said) == {"main.md": 1, "other.md": 1}

    asyncio.run(session())


def _told(editor: server.Editor, path: Path) -> list[dict]:
    """What is said of the reading before each list of `path`: one for each, right before it."""
    sent, uri_ = editor.server.sent, path.as_uri()
    said = [at for at, one in enumerate(sent) if one[0] == server.READING]
    assert said == [at - 1 for at, one in enumerate(sent) if one[0] == uri_]
    for at in said:
        assert sent[at][1]["textDocument"] == {"uri": uri_, "version": sent[at + 1][1]}
        assert sent[at][1]["read"] or sent[at + 1][2] == 0, "nothing is found in a text not read"
    return [{name: value for name, value in sent[at][1].items() if name != "textDocument"}
            for at in said]  # fmt: skip


@pytest.mark.parametrize(("name", "paper", "settings", "reason", "why"), [
    ("manuscript/main.md", "", {}, None, None),
    ("manuscript/main.md", "stage: [\n", {}, "project", "paper.yaml"),
    ("manuscript/main.md", "stage: soon\n", {}, "project", "soon"),
    ("manuscript/main.tex", "", {}, "file", "main.tex"),
    ("notes/a.md", "", {}, "file", "a.md"),
    ("manuscript/main.md", "", {"checkWhileTyping": False}, "off", "checkWhileTyping"),
], ids=["read", "paper.yaml with a mistake", "a stage it does not know",
        "LaTeX beside Markdown", "a file that is not the paper's", "turned off"])  # fmt: skip
def test_a_front_end_is_told_whether_the_text_was_read_before_each_list(
    counted, name: str, paper: str, settings: dict, reason: str | None, why: str | None
) -> None:
    """An empty list was given of a text with nothing to find and of one that was not read."""
    editor, main, _started = counted
    root = main.parent.parent
    path = root / name
    path.parent.mkdir(exist_ok=True)
    path.write_text(Text.source, encoding="utf-8")
    if paper:
        (root / "paper.yaml").write_text(f"title: A paper\n{paper}", encoding="utf-8")
    editor._configure({"wholeCheck": False, **settings})

    async def session() -> None:
        await editor.did_open(_params(path, text=Text.source))
        await _still(editor)

    asyncio.run(session())
    told = _told(editor, path)
    assert told and {(one["read"], one["reason"]) for one in told} == {(reason is None, reason)}
    assert all(one["why"] is None if why is None else why in one["why"] for one in told)


def test_a_reading_that_fails_is_said_to_and_the_next_one_is_read(
    counted, monkeypatch: pytest.MonkeyPatch
) -> None:
    editor, main, _started = counted
    editor._configure({"wholeCheck": False})
    reads = unsaved.read_unsaved

    def fails(*_given) -> list[dict]:
        raise RuntimeError("no such luck")

    async def session() -> None:
        for reading in (fails, reads):
            monkeypatch.setattr(unsaved, "read_unsaved", reading)
            if reading is fails:
                await editor.did_open(_params(main, text=Text.source))
            else:
                editor.did_change(_params(main))
            await _still(editor)

    asyncio.run(session())
    told = _told(editor, main)
    assert [one["reason"] for one in told][-1] is None and told[0]["reason"] == "failed"
    assert told[0]["why"] == "RuntimeError: no such luck"


def test_what_is_typed_before_the_project_was_read_is_read_after_it(
    counted, monkeypatch: pytest.MonkeyPatch
) -> None:
    """And is not said, for that moment, to be a text that is not read."""
    editor, main, _started = counted
    editor._configure({"wholeCheck": False})
    monkeypatch.setattr(server, "DEBOUNCE", 0)
    loads, typed = unsaved.load, threading.Event()

    def slowly(root: Path) -> unsaved.Settings:
        assert typed.wait(30)
        return loads(root)

    monkeypatch.setattr(unsaved, "load", slowly)

    async def session() -> None:
        opening = asyncio.ensure_future(editor.did_open(_params(main, text=Text.source)))
        await asyncio.sleep(0)
        editor.did_change(_params(main))
        await editor.opened[unsaved.key(main)].waiting
        assert editor.server.sent == []
        typed.set()
        await opening
        await _still(editor)

    asyncio.run(session())
    told = _told(editor, main)
    assert told and all(one["read"] for one in told)


def test_a_file_made_since_the_project_was_read_is_read_as_one_of_the_paper_s(
    counted, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It was said to be none of the paper's until a save (round 1 of #1304), and would be for
    a moment where it is typed in while the project is read again for it."""
    editor, main, _started = counted
    editor._configure({"wholeCheck": False})
    monkeypatch.setattr(server, "DEBOUNCE", 0)
    monkeypatch.setattr(Text, "source", f"{TYPED}\n")
    loads, typed = unsaved.load, threading.Event()
    new = main.with_name("new.md")

    def slowly(root: Path) -> unsaved.Settings:
        assert typed.wait(30)
        return loads(root)

    async def session() -> None:
        await editor.did_open(_params(main, text=Text.source))
        await _still(editor)
        monkeypatch.setattr(unsaved, "load", slowly)
        new.write_text(Text.source, encoding="utf-8")
        opening = asyncio.ensure_future(editor.did_open(_params(new, text=Text.source)))
        await asyncio.sleep(0)
        editor.did_change(_params(new))
        await editor.opened[unsaved.key(new)].waiting
        typed.set()
        await opening
        await _still(editor)
        editor.did_change(_params(new))
        await _still(editor)

    asyncio.run(session())
    sent = [one[1] for one in editor.server.sent if one[0] == server.READING
            and one[1]["textDocument"]["uri"] == new.as_uri()]  # fmt: skip
    assert sent and all(one["read"] for one in sent), sent
    assert "'7.77'" in "\n".join(editor.server.messages["new.md"])


def test_a_project_whose_reading_fails_is_said_to_and_is_read_again_at_a_save(
    counted, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The text was given no list and no reason (round 1 of #1304)."""
    editor, main, _started = counted
    editor._configure({"wholeCheck": False})
    loads = unsaved.load

    def fails(_root: Path) -> unsaved.Settings:
        raise RuntimeError("no such luck")

    async def session() -> None:
        monkeypatch.setattr(unsaved, "load", fails)
        await editor.did_open(_params(main, text=Text.source))
        await _still(editor)
        monkeypatch.setattr(unsaved, "load", loads)
        await editor.did_save(_params(main))
        await _still(editor)

    asyncio.run(session())
    first, *_, last = _told(editor, main)
    assert first == {"read": False, "reason": "project", "why": "RuntimeError: no such luck"}
    assert last["read"]


def test_an_editor_that_leaves_the_check_to_the_server_is_told_no_more_than_before(counted) -> None:
    editor, main, _started = counted

    async def session() -> None:
        await editor.did_open(_params(main, text=Text.source))
        await _still(editor)

    asyncio.run(session())
    assert editor.server.published and not [
        one for one in editor.server.sent if one[0] == server.READING]  # fmt: skip


def test_a_front_end_hears_that_paper_yaml_keeps_the_text_from_being_read_until_it_is_put_right(
    project: Path,
) -> None:
    main, paper = project / "manuscript" / "main.md", project / "paper.yaml"
    was = paper.read_text(encoding="utf-8")
    text = main.read_text(encoding="utf-8") + f"\n{TYPED}\n"
    main.write_text(text, encoding="utf-8", newline="\n")
    client = Client(project, options={"wholeCheck": False})

    def last(read: bool) -> dict | None:
        """What was said last, once it says this and its list is there."""
        said = client.readings[-1:]
        here = [one for one in said if one["read"] is read
                and len(client.published) > one["lists before"]]  # fmt: skip
        return here[0] if here else None

    try:
        client.open(main)
        said = client.until(lambda: last(True), 60, "a text that is read")
        assert said["textDocument"] == {"uri": uri(main), "version": 1}
        assert (said["reason"], said["why"]) == (None, None) and _numbers(client.of(main))
        paper.write_text(was + "\nstage: [\n", encoding="utf-8", newline="\n")
        client.changed_on_disk(paper)
        said = client.until(lambda: last(False), 60, "a text that is not read")
        assert said["reason"] == "project" and "paper.yaml" in said["why"]
        assert client.of(main) == []
        paper.write_text(was, encoding="utf-8", newline="\n")
        client.changed_on_disk(paper)
        client.until(lambda: last(True), 60, "a text that is read again")
        assert _numbers(client.of(main))
        # A file made since, which `check` reads: it is one of the paper's.
        new = main.with_name("zz-new.md")
        new.write_text(f"{TYPED}\n", encoding="utf-8")
        client.open(new)
        client.until(lambda: _numbers(client.of(new)), 60, "the reading of the new file")
        assert [one["read"] for one in client.readings
                if one["textDocument"]["uri"] == uri(new)] == [True]  # fmt: skip
    finally:
        client.close()


CITED = "The class gave {{lit.class_ror}}, as Evans et al. (2001) found.\n"
LEDGER = """schema: manuscript-guard/ledger/1
entries:
  - key: class_ror
    value: 2.6
    display: "2.6"
    citekey: evans2001
    depth: abstract-only
    source_file: sources/evans2001.txt
    locator: Abstract
    quote: "A signal was detected for the class (ROR 2.6)."
    verified_on: 2026-08-03
"""
WORK = "@article{evans2001, author = {Evans, S. and Waller, P.}, year = {2001}, title = {A}}\n"


@pytest.mark.parametrize("told", [False, True], ids=["saved in the editor", "changed on disk"])
@pytest.mark.parametrize(("name", "written", "before", "after"), [
    ("ledger.yaml", LEDGER, "lit.class_ror", ""),
    ("references.bib", WORK, "", "@evans2001"),
], ids=["the ledger", "the reference list"])  # fmt: skip
def test_the_literature_is_read_again_where_no_run_of_the_server_s_does_it(
    counted, monkeypatch: pytest.MonkeyPatch, name: str, written: str, before: str, after: str,
    told: bool,
) -> None:  # fmt: skip
    """A value just recorded was still said to be missing more than a minute later: the settings
    were read again after a run alone, and here there is none (round 1 of #1292)."""
    editor, main, started = counted
    monkeypatch.setattr(Text, "source", CITED)
    main.write_text(CITED, encoding="utf-8", newline="\n")
    changed = main.parent.parent / "literature" / name
    editor._configure({"wholeCheck": False})

    def said() -> str:
        return "\n".join(editor.server.messages["main.md"])

    async def session() -> None:
        await editor.did_open(_params(main, text=CITED))
        await _still(editor)
        assert before in said() and not (after and after in said())
        changed.parent.mkdir()
        changed.write_text(written, encoding="utf-8")
        if told:
            await editor.files_changed(
                SimpleNamespace(changes=[SimpleNamespace(uri=changed.as_uri())]))
        else:
            await editor.did_save(_params(changed))
        await _still(editor)

    asyncio.run(session())
    assert after in said() and not (before and before in said())
    assert started == []
