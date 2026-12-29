"""What the app's assistant writes, through `serve`: the record of a conversation, and the changes a
person takes (E11 and E15, wired).

As in `test_serve_assistant`, `serve` is a process, and the provider a stand-in on this computer. No
provider is called, and the key is made up.
"""

# ruff: noqa: F811 - the fixtures come from `test_serve_assistant`
from __future__ import annotations

import asyncio
import sys
import threading
import time
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from held_json import validator

pytest.importorskip("pygls")

sys.path.insert(0, str(Path(__file__).resolve().parent))
from assistant_model import KEY, Says  # noqa: E402
from test_serve import Serve  # noqa: E402
from test_serve_assistant import (  # noqa: E402, F401
    METHODS,
    VARIABLE,
    App,
    Lab,
    lab,
    paper,
    refused,
    result,
)
from test_serve_text import MAIN, holding  # noqa: E402

from manuscript_guard import ai_use_record, hold  # noqa: E402
from manuscript_guard.serve import assistant_writes, texts  # noqa: E402
from manuscript_guard.serve.proposals import NOT_TAKEN  # noqa: E402

LINE = "A signal was defined by the classical criterion"
BETTER = "The classical criterion defined a signal, as is usual"
CHANGE = {"file": MAIN, "passage": LINE, "words": BETTER, "why": "It is shorter.",
          "purpose": "editing"}  # fmt: skip


@pytest.fixture(scope="module")
def served(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Serve]:
    folder = str(tmp_path_factory.mktemp("holds"))
    with pytest.MonkeyPatch.context() as patch:
        # The tests ask which computer this is, as `serve` does.
        patch.setenv(hold.FOLDER, folder)
        server = Serve()
        yield server
        server.end()


def on_disk(root: Path) -> str:
    return (root / MAIN).read_text(encoding="utf-8")


def record(root: Path) -> ai_use_record.Found:
    (one,) = ai_use_record.records(root)
    assert not one.why, one.why
    return one


def proposed(app: App) -> dict[str, Any]:
    """The change the last turn proposed, as the window is told of it."""
    (one,) = [event for event in app.told() if event["event"] == "tool-answered"
              and event["proposal"]]  # fmt: skip
    assert not list(validator("assistant-proposal").iter_errors(one["proposal"]))
    return one["proposal"]


def proposing(served: Serve, root: Path, lab: Lab, words: str = BETTER
              ) -> tuple[App, dict[str, Any]]:  # fmt: skip
    lab.answers(Says(calls=[("propose_edit", {**CHANGE, "words": words})], model="some-model-2026"),
                Says(["See above."], model="some-model-2026"))  # fmt: skip
    app = App(served, root)
    assert app.says("Make this shorter.")["how"] == "answered"
    return app, proposed(app)


def accepts(served: Serve, root: Path, one: dict[str, Any], **more: Any) -> dict[str, Any]:
    return served.ask("assistant/accept", **{
        "proposal": one["proposal"], "text": on_disk(root), "digest": one["digest"], **more})


# ------------------------------------------------------------------------------ the record


def test_the_record_is_there_before_anything_is_sent(served: Serve, paper: Path, lab: Lab) -> None:
    found: list[dict[str, Any]] = []

    def looks(_request: Any, _stop: Any) -> Says:
        found.append(dict(record(paper).holds))
        return Says(["They are ", "short."], model="some-model-2026")

    lab.answers(looks)
    app = App(served, paper)
    assert not ai_use_record.records(paper), "a conversation nothing was said in leaves none"
    app.says()
    (before,) = found
    assert (before["provider"], before["model"], before["answered"]) == ("lab", "some-model", [])
    after = record(paper).holds
    assert after["answered"] == ["some-model-2026"] and after["changes"] == []


def test_a_turn_that_is_refused_leaves_no_record(served: Serve, paper: Path, lab: Lab) -> None:
    app = App(served, paper)
    assert app.says(agreed=None)["how"] == "refused"
    assert not lab.asked and not ai_use_record.records(paper)


def test_a_conversation_has_one_record(served: Serve, paper: Path, lab: Lab) -> None:
    lab.answers(Says(["One."], model="a"), Says(["Two."], model="b"), Says(["Three."], model="a"))
    app = App(served, paper)
    for said in ("First.", "Second.", "Third."):
        app.says(said)
    assert record(paper).holds["answered"] == ["a", "b"]


def test_a_model_its_provider_does_not_name_is_recorded_as_it_was_asked_for(
    served: Serve, paper: Path, lab: Lab
) -> None:
    lab.answers(Says(["One."]))
    App(served, paper).says()
    assert record(paper).holds["answered"] == ["some-model"]


def test_nothing_is_sent_where_no_record_can_be_begun(served: Serve, paper: Path, lab: Lab) -> None:
    (paper / ai_use_record.FOLDER).write_text("A file of the author's.\n", encoding="utf-8")
    ended = App(served, paper).says()
    assert (ended["how"], ended["kind"]) == ("failed", "record")
    assert "nothing was sent" in ended["why"].lower() and not lab.asked


def test_nothing_more_is_sent_once_its_record_is_gone(served: Serve, paper: Path, lab: Lab) -> None:
    lab.answers(Says(["One."]), Says(["Two."]))
    app = App(served, paper)
    app.says()
    record(paper).path.unlink()
    ended = app.says("And now?")
    assert (ended["how"], ended["kind"]) == ("failed", "record")
    assert "Nothing more was sent" in ended["why"] and "another conversation" in ended["why"]
    assert len(lab.asked) == 1
    assert not ai_use_record.records(paper)


# --------------------------------------------------------------------------- one proposed


def test_a_change_is_shown_to_the_person_and_written_nowhere(served: Serve, paper: Path,
                                                            lab: Lab) -> None:
    was = on_disk(paper)
    app, one = proposing(served, paper, lab)
    assert (one["file"], one["section"], one["passage"], one["words"]) == (
        MAIN, "Methods", LINE, BETTER)  # fmt: skip
    assert "until" in lab.tools_said()[0] and "accept" in lab.tools_said()[0]
    assert on_disk(paper) == was and record(paper).holds["changes"] == []
    asked, answered = [event for event in app.told() if event["event"].startswith("tool-")]
    assert asked["tool"] == "propose_edit" and answered["line"]["said"]["values"] == {"file": MAIN}


def test_a_tool_that_proposes_nothing_says_so(served: Serve, paper: Path, lab: Lab) -> None:
    lab.answers(Says(calls=[METHODS]), Says(["Fine."]))
    app = App(served, paper)
    app.says()
    (answered,) = [event for event in app.told() if event["event"] == "tool-answered"]
    assert answered["proposal"] is None


def test_a_change_that_may_not_be_is_said_to_the_model_alone(served: Serve, paper: Path,
                                                            lab: Lab) -> None:
    elsewhere = {**CHANGE, "file": "paper.yaml", "passage": "title", "words": "Title"}
    lab.answers(Says(calls=[("propose_edit", elsewhere), ("propose_edit", {"file": MAIN})]),
                Says(["I cannot."]))  # fmt: skip
    app = App(served, paper)
    app.says()
    answers = [event for event in app.told() if event["event"] == "tool-answered"]
    assert [(one["failed"], one["proposal"]) for one in answers] == [(True, None)] * 2
    of_the_paper, malformed = lab.tools_said()
    assert "nothing else" in of_the_paper and "propose_edit takes" in malformed
    assert str(paper) not in of_the_paper


def test_the_model_is_told_it_can_propose_and_not_write(
    served: Serve, paper: Path, lab: Lab
) -> None:
    lab.answers(Says(["Fine."]))
    App(served, paper).says()
    system = lab.bodies[0]["messages"][0]["content"]
    assert "propose_edit" in system and "you change nothing" not in system


# ------------------------------------------------------------------------------ one taken


def test_a_change_is_in_the_text_and_in_the_record_once_it_is_taken(
    served: Serve, paper: Path, lab: Lab
) -> None:
    app, one = proposing(served, paper, lab)
    was = on_disk(paper)
    # What the person had typed and not saved goes with it.
    took = result(accepts(served, paper, one, text=was + "\nTyped.\n"))
    assert not list(validator("assistant-accepted").iter_errors(took))
    assert on_disk(paper) == was.replace(LINE, BETTER) + "\nTyped.\n" == took["text"]
    assert took["taken"] == "as proposed"
    (change,) = record(paper).holds["changes"]
    assert (change["proposed"], change["answered"]) == (BETTER, "some-model-2026")
    assert "unfinished" not in change
    again = accepts(served, paper, one, digest=took["digest"])
    assert "answered already" in refused(again, NOT_TAKEN)
    assert again["error"]["data"] == {"why": "gone", "report": None}
    # The model was told of nothing by that: the person says what they want to.
    lab.answers(Says(["Good."]))
    app.says("I took it.")
    assert "Good." in app.heard()


def test_a_part_of_a_change_is_taken_in_the_person_s_words(
    served: Serve, paper: Path, lab: Lab
) -> None:
    whole = "A signal was always defined by the usual criterion"
    _app, one = proposing(served, paper, lab, whole)
    # What the window makes of a change of which the first difference is left.
    differs = [part for part in one["parts"] if part["was"] != part["now"]]
    part = "".join(cut["was"] if cut == differs[0] else cut["now"] for cut in one["parts"])
    assert part == "A signal was defined by the usual criterion"
    took = result(accepts(served, paper, one, words=part, purpose="drafting"))
    assert took["taken"] == "in part" and part in on_disk(paper) and whole not in on_disk(paper)
    (change,) = record(paper).holds["changes"]
    assert (change["purpose"], change["proposed"]) == ("drafting", whole)


def test_words_that_may_not_be_taken_leave_the_change_to_be_answered(
    served: Serve, paper: Path, lab: Lab
) -> None:
    _app, one = proposing(served, paper, lab)
    was = on_disk(paper)
    no = accepts(served, paper, one, words=f"{LINE} in 41 of 97 reports")
    refused(no, NOT_TAKEN)
    assert no["error"]["data"]["why"] == "facts" and no["error"]["data"]["report"]["findings"]
    assert on_disk(paper) == was and record(paper).holds["changes"] == []
    assert "result" in accepts(served, paper, one)


def test_a_file_that_changed_outside_is_not_written_over(
    served: Serve, paper: Path, lab: Lab
) -> None:
    _app, one = proposing(served, paper, lab)
    text = on_disk(paper)
    (paper / MAIN).write_text(text + "\nIn Word.\n", encoding="utf-8")
    refused(accepts(served, paper, one, text=text), texts.CHANGED)
    assert on_disk(paper).endswith("\nIn Word.\n") and record(paper).holds["changes"] == []


def test_a_change_that_is_refused_is_counted_and_no_more(
    served: Serve, paper: Path, lab: Lab
) -> None:
    _app, one = proposing(served, paper, lab)
    assert result(served.ask("assistant/refuse", proposal=one["proposal"])) is None
    held = record(paper)
    assert held.holds["refused"] == 1 and BETTER not in held.path.read_text(encoding="utf-8")
    refused(served.ask("assistant/refuse", proposal=one["proposal"]), NOT_TAKEN)
    refused(accepts(served, paper, one), NOT_TAKEN)


def test_the_end_of_a_conversation_ends_what_it_proposed(
    served: Serve, paper: Path, lab: Lab
) -> None:
    app, one = proposing(served, paper, lab)
    lab.asked.clear()  # the stand-in holds one conversation at a time
    other_app, other = proposing(served, paper, lab)
    result(served.ask("assistant/end", conversation=app.conversation))
    refused(accepts(served, paper, one), NOT_TAKEN)
    assert result(accepts(served, paper, other))["taken"] == "as proposed"
    result(served.ask("assistant/end", conversation=other_app.conversation))


def test_a_change_waits_for_a_job_that_writes_the_text(paper: Path, lab: Lab, tmp_path: Path
                                                       ) -> None:  # fmt: skip
    """The command has read the file and is about to put its own in place: a change made now would
    be answered as written, and written over."""
    text = on_disk(paper).replace("{{results.ror.point}} (95% CI", "3.84 (95% CI", 1)
    (paper / MAIN).write_text(text, encoding="utf-8", newline="\n")
    server, mark = holding(tmp_path, "bind")
    try:
        _app, one = proposing(server, paper, lab)
        job = server.start("run", command="bind", values={"apply": True}, folder=str(paper))
        server.until(mark.exists, "bind being about to write")
        waits = server.start("assistant/accept", proposal=one["proposal"], text=text,
                             digest=one["digest"])  # fmt: skip
        asks = server.start("assistant/unfinished", folder=str(paper))
        says = server.start("assistant/settle", folder=str(paper), change="x", is_in=True)
        time.sleep(0.5)  # longer than it takes where it waits for nothing
        assert not {waits, asks, says} & set(server.answers)
        mark.unlink()
        assert server.answer(job)["result"]["exit"] == 0
        refused(server.answer(waits), texts.CHANGED)
        assert "result" in server.answer(asks)
        refused(server.answer(says), NOT_TAKEN)
        assert BETTER not in on_disk(paper) and record(paper).holds["changes"] == []
    finally:
        mark.unlink(missing_ok=True)
        server.end()


class Noted:
    """Stands for the proposals: notes what it is asked to do, and does nothing."""

    def __init__(self, noted: list[object], root: Path) -> None:
        self.held = {"one": SimpleNamespace(folder=root)}
        self._noted = noted

    def __getattr__(self, name: str) -> Callable[..., None]:
        return lambda *_given, **_more: self._noted.append(name)


@pytest.mark.parametrize(("asked", "given"), [
    ("accept", {"proposal": "one", "text": "", "digest": ""}), ("unfinished", {}),
    ("settle", {"change": "x", "is_in": True}),
])  # fmt: skip
def test_what_writes_is_done_while_nothing_else_may_write(
    paper: Path, monkeypatch: pytest.MonkeyPatch, asked: str, given: dict[str, Any]
) -> None:
    """The test before this one waits half a second, and where the computer is busy a change that
    waits for nothing takes longer. This one has no clock."""
    noted: list[object] = []

    @asynccontextmanager
    async def alone(root: Path) -> AsyncIterator[None]:
        noted.append(root)
        yield
        noted.append("let go")

    monkeypatch.setattr(assistant_writes, "Proposals", lambda: Noted(noted, paper))
    written = assistant_writes.Written(alone)
    asyncio.run(getattr(written, asked)({"folder": str(paper), **given}))
    root, *rest = noted
    assert isinstance(root, Path) and root.samefile(paper)
    assert rest == [asked, "let go"]


def test_a_change_being_written_is_written_though_serve_is_told_to_end(
    paper: Path, lab: Lab, tmp_path: Path
) -> None:
    server, mark = holding(tmp_path, "serve")
    seen = mark.with_suffix(".seen")
    seen.touch()  # nothing is held before the change is
    _app, one = proposing(server, paper, lab)
    seen.unlink()
    server.start("assistant/accept", proposal=one["proposal"], text=on_disk(paper),
                 digest=one["digest"])  # fmt: skip
    server.until(mark.exists, "the record being about to be written")
    assert BETTER not in on_disk(paper), "the record is written before the text"
    threading.Timer(1, mark.unlink).start()
    assert server.end() == 0
    assert BETTER in on_disk(paper)
    (change,) = record(paper).holds["changes"]
    assert "unfinished" not in change


# ------------------------------------------------------------------------- what was left


def left(root: Path, *, after: str) -> None:
    """A change whose engine stopped before it had said that the text is written."""
    was = texts.read(texts.Asked(root, MAIN))
    mark = ai_use_record.Unfinished(was["digest"], after, hold.computer(), LINE, BETTER)
    one = ai_use_record.begin(root, provider="lab", model="some-model")
    ai_use_record.accepted(one, ai_use_record.Change(
        "editing", MAIN, "Methods", BETTER, ai_use_record.WHOLE, "some-model", mark))  # fmt: skip


def test_a_change_that_was_never_written_is_offered_again(served: Serve, paper: Path) -> None:
    left(paper, after="0" * 64)
    said = result(served.ask("assistant/unfinished", folder=str(paper / "manuscript")))
    assert not list(validator("assistant-unfinished").iter_errors(said))
    assert (said["settled"], said["asks"], said["unread"]) == (0, [], [])
    (one,) = said["offered"]
    assert record(paper).holds["changes"] == [] and LINE in on_disk(paper)
    assert result(accepts(served, paper, one))["taken"] == "as proposed"
    assert BETTER in on_disk(paper)


@pytest.mark.parametrize(("is_in", "kept"), [(True, 1), (False, 0)])
def test_the_person_says_of_a_change_whether_it_is_in(served: Serve, paper: Path, is_in: bool,
                                                      kept: int) -> None:  # fmt: skip
    left(paper, after="0" * 64)
    (paper / MAIN).write_text(on_disk(paper) + "\nIn Word.\n", encoding="utf-8")
    said = result(served.ask("assistant/unfinished", folder=str(paper)))
    (one,) = said["asks"]
    assert (one["passage"], one["words"]) == (LINE, BETTER) and not said["offered"]
    answer = {"folder": str(paper), "change": one["change"], "is_in": is_in}
    assert result(served.ask("assistant/settle", **answer)) is None
    assert len(record(paper).holds["changes"]) == kept
    refused(served.ask("assistant/settle", **answer), NOT_TAKEN)


# ----------------------------------------------------------------- what cannot be read


@pytest.mark.parametrize(("request_", "given", "says"), [
    ("accept", {"digest": "0" * 64}, "takes `proposal`"),
    ("accept", {"proposal": "x", "digest": "0" * 64}, "takes `text`"),
    ("accept", {"proposal": "x", "text": "", "digest": 3}, "takes `digest`"),
    ("accept", {"proposal": "x", "text": "", "digest": "0", "words": 3}, "`words`"),
    ("accept", {"proposal": "x", "text": "", "digest": "0", "purpose": "fun"}, "`purpose`"),
    ("refuse", {"change": "x"}, "takes `proposal`"),
    ("settle", {"change": "x", "is_in": "yes"}, "`is_in`"),
    ("settle", {"is_in": True}, "takes `change`"),
])  # fmt: skip
def test_a_request_that_cannot_be_read_says_why(
    served: Serve, paper: Path, request_: str, given: dict[str, Any], says: str
) -> None:
    folder = {"folder": str(paper)} if request_ == "settle" else {}
    assert says in refused(served.ask(f"assistant/{request_}", **given, **folder))


def test_the_document_says_what_the_assistant_writes(served: Serve) -> None:
    said = result(served.ask("capabilities"))
    assistant = said["assistant"]
    assert {"assistant/accept", "assistant/refuse", "assistant/unfinished", "assistant/settle"} \
        <= set(assistant["requests"])  # fmt: skip
    assert "propose_edit" in {tool["name"] for tool in assistant["tools"]}
    assert [effect["kind"] for effect in assistant["effects"]] == ["sends", "act"]
    assert {"assistant-proposal.schema.json", "assistant-accepted.schema.json",
            "assistant-unfinished.schema.json"} <= set(assistant["schemas"])  # fmt: skip


def test_no_word_said_nor_key_is_in_the_record(served: Serve, paper: Path, lab: Lab) -> None:
    with_key = ("propose_edit", {**CHANGE, "words": f"{BETTER} {KEY}"})
    lab.answers(Says(["Zanswerish. "], [with_key], model=f"some-model {KEY}"),
                Says(["Zanswerish."]))  # fmt: skip
    app = App(served, paper)
    app.says("Zaskedish")
    held = record(paper).path.read_text(encoding="utf-8")
    assert "Zaskedish" not in held and "Zanswerish" not in held
    assert KEY not in held and VARIABLE not in held and KEY not in str(app.told())
