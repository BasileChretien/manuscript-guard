"""The app's assistant through `serve`: a conversation, its turns, a stop and its end (E7).

These tests start `serve` as a process and speak to it as the desktop app will. The model's provider
is a stand-in on this computer (`assistant_model`), which the paper adds under `review: providers`:
it answers as a provider that speaks the chat API does, and refuses what one refuses. No provider is
called, and the key is made up.
"""

from __future__ import annotations

import json
import shutil
import sys
import threading
import time
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
import yaml
from jsonschema import Draft202012Validator

pytest.importorskip("pygls")

sys.path.insert(0, str(Path(__file__).resolve().parent))
from assistant_model import KEY, Says, StandIn, Stream, chat, streamed  # noqa: E402
from held_json import validator  # noqa: E402
from test_assistant_agreement import restrict, signs  # noqa: E402
from test_serve import LIMIT, Serve  # noqa: E402

from manuscript_guard.contracts._schema import load_schema  # noqa: E402
from manuscript_guard.panel.assistant.turn import STEPS  # noqa: E402
from manuscript_guard.serve import jobs  # noqa: E402
from manuscript_guard.serve.assistant import EVENT  # noqa: E402

MODEL, VARIABLE = "lab/some-model", "LAB_API_KEY"
#: What the environment holds under the same name, which no turn is to use.
OTHER_KEY = "sk-of-the-environment-and-not-of-the-person"
METHODS = ("read_text", {"section": "Methods"})


class Lab(StandIn):
    """The stand-in behind an address of this computer."""

    def __init__(self) -> None:
        super().__init__("chat", [])
        #: The headers of each request, and what a request the stand-in would refuse is refused for.
        self.headers: list[dict[str, str]] = []
        self.wrong: list[str] = []
        stand_in = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802 - http.server's name
                body = self.rfile.read(int(self.headers["Content-Length"]))
                stand_in.headers.append(dict(self.headers.items()))
                try:
                    stream = stand_in(_Request(body), 0, None)
                except AssertionError as wrong:
                    stand_in.wrong.append(str(wrong))
                    self.send_error(400)
                    return
                self.send_response(stream.status)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                try:
                    for piece in stream.pieces:
                        self.wfile.write(piece)
                        self.wfile.flush()
                except OSError:
                    """The person stopped it."""

            def log_message(self, *_args: object) -> None: ...

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.address = f"http://127.0.0.1:{self.server.server_port}/v1"
        threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True).start()

    def answers(self, *replies: Any) -> None:
        self.replies[:] = replies

    def tools_said(self, at: int = -1) -> list[str]:
        """What the tools had answered in one of the requests."""
        return [one["content"] for one in self.bodies[at]["messages"] if one["role"] == "tool"]


class _Request:
    def __init__(self, body: bytes) -> None:
        self.body = body


@pytest.fixture
def lab() -> Iterator[Lab]:
    made = Lab()
    yield made
    made.server.shutdown()
    made.server.server_close()
    assert not made.wrong


@pytest.fixture(scope="module")
def served() -> Iterator[Serve]:
    server = Serve({VARIABLE: OTHER_KEY})
    yield server
    server.end()


@pytest.fixture
def paper(project: Path, lab: Lab) -> Path:
    """The example, whose authors use a model at the lab's own address."""
    adds(project, review={"providers": {"lab": {"base_url": lab.address, "key_env": VARIABLE}}})
    return project


def adds(root: Path, **settings: Any) -> None:
    path = root / "paper.yaml"
    held = yaml.safe_load(path.read_text(encoding="utf-8"))
    path.write_text(yaml.safe_dump({**held, **settings}, allow_unicode=True), encoding="utf-8")


def a_round(root: Path) -> None:
    path = root / "revision" / "round-1.yaml"
    path.parent.mkdir()
    path.write_text("reviewers: []\n", encoding="utf-8")


class App:
    """What the desktop app does: asks the person once, and gives their yes with each turn."""

    def __init__(self, served: Serve, paper: Path, model: str = MODEL, **asks: Any) -> None:
        self.served, self.paper, self.model = served, paper, model
        self.leaves = asks
        self.agreed = self.asks()["fingerprint"]
        self.conversation = result(served.ask("assistant/begin", folder=str(paper), model=model)
                                   )["conversation"]  # fmt: skip

    def asks(self) -> dict[str, Any]:
        return result(self.served.ask("assistant/ask", folder=str(self.paper), model=self.model,
                                      **self.leaves))  # fmt: skip

    def starts(self, said: str | None = "What is wrong?", **more: Any) -> int:
        address = more.pop("address", None) or self.asks()["to"]["base_url"]
        given = {"conversation": self.conversation, "model": self.model, "agreed": self.agreed,
                 "said": said, **self.leaves,
                 "keys": [{"variable": VARIABLE, "address": address, "key": KEY}], **more}
        return self.served.start("assistant/turn", **given)

    def says(self, said: str | None = "What is wrong?", **more: Any) -> dict[str, Any]:
        self.turn = self.starts(said, **more)
        ended = result(self.served.answer(self.turn))
        assert not list(Draft202012Validator(load_schema("assistant-turn")).iter_errors(ended))
        return ended

    def told(self, turn: int | None = None) -> list[dict[str, Any]]:
        """The events of a turn, each held to its schema."""
        events = self.served.notes_of(self.turn if turn is None else turn, EVENT)
        for event in events:
            validator("assistant-event").validate(event)
        return events

    def heard(self, turn: int | None = None) -> str:
        return "".join(one["text"] for one in self.told(turn) if one["event"] == "words")


def result(answer: dict[str, Any]) -> Any:
    assert "result" in answer, answer
    return answer["result"]


def refused(answer: dict[str, Any], code: int = -32602) -> str:
    assert answer["error"]["code"] == code, answer
    return answer["error"]["message"]


# ------------------------------------------------------------------------ a conversation


def test_a_model_reads_the_paper_and_answers(served: Serve, paper: Path, lab: Lab) -> None:
    lab.answers(Says(["I will ", "look. "], [METHODS]), Says(["The Methods ", "are short."]))
    app = App(served, paper)
    ended = app.says("Are the Methods complete?")
    assert ended == {"how": "answered", "why": "", "kind": "", "steps": 2, "sent": 200,
                     "received": 40, "waits": False}  # fmt: skip
    assert app.heard() == "I will look. The Methods are short."
    kinds = [one["event"] for one in app.told()]
    assert kinds == ["words", "words", "counted", "tool-asked", "tool-answered", "words", "words",
                     "counted"]  # fmt: skip
    asked, answered = app.told()[3:5]
    assert (asked["tool"], asked["given"]) == METHODS and asked["call"] == answered["call"]
    assert answered["line"] == {"text": "Methods", "said": None} and not answered["failed"]
    # What the person can open is what the provider was sent, to the letter.
    assert answered["text"] == lab.tools_said()[0] and "Methods" in answered["text"]
    first, second = lab.bodies
    assert first["messages"][-1]["content"] == "Are the Methods complete?"
    assert "manuscript-guard" in first["messages"][0]["content"]
    assert "check" in {one["function"]["name"] for one in first["tools"]}


def test_what_was_read_is_said_with_its_values(served: Serve, paper: Path, lab: Lab) -> None:
    """For an app in another language, which has its own words for the pattern."""
    lab.answers(Says(calls=[("list_results", {}), ("no_such_tool", {})]), Says(["Fine."]))
    app = App(served, paper)
    app.says()
    results, none = (one for one in app.told() if one["event"] == "tool-answered")
    count = results["line"]["said"]["values"]["count"]
    assert results["line"] == {"text": f"{count} results", "said": {
        "pattern": "{count} results", "values": {"count": count}}} and count > 1  # fmt: skip
    assert none["failed"] and none["line"] is None and none["found"] == []


def test_a_second_turn_goes_on_from_the_first(served: Serve, paper: Path, lab: Lab) -> None:
    lab.answers(Says(calls=[METHODS]), Says(["Short."]), Says(["Longer."]))
    app = App(served, paper)
    app.says("Are the Methods complete?")
    assert app.says("What would you add?")["how"] == "answered"
    said = [one["content"] for one in lab.bodies[-1]["messages"] if one["role"] in
            ("user", "assistant") and one.get("content")]  # fmt: skip
    assert said == ["Are the Methods complete?", "Short.", "What would you add?"]
    assert len(lab.tools_said()) == 1  # What was read is sent again, as the person is told.


def test_two_conversations_know_nothing_of_each_other(served: Serve, paper: Path, lab: Lab
                                                      ) -> None:  # fmt: skip
    lab.answers(Says(["One."]))
    first, second = App(served, paper), App(served, paper)
    first.says("The first.")
    lab.asked.clear()
    lab.answers(Says(["Two."]))
    second.says("The second.")
    assert "The first." not in json.dumps(lab.bodies)


def test_a_turn_that_took_all_its_steps_goes_on_where_it_was(
    served: Serve, paper: Path, lab: Lab
) -> None:
    lab.answers(*[Says(calls=[("read_guide", {"name": "guide"})])] * STEPS)
    app = App(served, paper)
    ended = app.says()
    assert (ended["how"], ended["steps"], ended["waits"]) == ("steps", STEPS, True)
    lab.answers(Says(["Done."]))
    assert app.says(None)["how"] == "answered" and app.heard() == "Done."
    assert "waits for an answer" in refused(served.answer(app.starts(None)))


# ---------------------------------------------------------------------------- the yes


def test_nothing_is_sent_without_the_yes_to_what_would_go(
    served: Serve, paper: Path, lab: Lab
) -> None:
    app = App(served, paper)
    for agreed in (None, "", "0" * 64):
        ended = app.says(agreed=agreed)
        assert (ended["how"], ended["kind"], ended["steps"]) == ("refused", "not-agreed", 0)
    # The code was left out where the person was asked, and is not where the turn is.
    assert app.says(leave_out=["code"])["kind"] == "not-agreed"
    assert not lab.asked and app.told() == []
    lab.answers(Says(["Yes."]))
    assert app.says()["how"] == "answered" and len(lab.asked) == 1


def test_a_provider_pointed_elsewhere_is_sent_nothing(served: Serve, paper: Path, lab: Lab
                                                      ) -> None:  # fmt: skip
    app = App(served, paper)
    other = Lab()
    adds(paper, review={"providers": {"lab": {"base_url": other.address, "key_env": VARIABLE}}})
    assert app.says(address=lab.address)["kind"] == "not-agreed"
    # Nor with a yes to the new address, in the old conversation.
    ended = app.says(agreed=app.asks()["fingerprint"])
    assert ended["kind"] == "another-provider"
    assert not lab.asked and not other.asked
    other.server.shutdown()
    other.server.server_close()


def test_the_code_left_out_is_not_read(served: Serve, paper: Path, lab: Lab) -> None:
    calls = [("read_code", {}), ("read_text", {}), ("check", {})]
    lab.answers(Says(calls=calls), Says(["Fine."]))
    app = App(served, paper, leave_out=["code"])
    assert app.says()["how"] == "answered"
    code, text, check = lab.tools_said()
    assert "not agreed" in code and "00_simulate" not in code and "manuscript/main.md" in text
    # The check is made all the same, and counts what quotes a script.
    assert set(json.loads(check)["report"]["left_out"]) == {"code", "letter"}


def test_the_code_is_read_where_the_custodian_signed_for_it(
    served: Serve, paper: Path, lab: Lab
) -> None:
    restrict(paper)
    assert signs(paper, "G11/custodian/send-to/lab")
    code = Says(calls=[("read_code", {})])
    lab.answers(code, Says(["No."]))
    assert App(served, paper).says()["how"] == "answered"
    assert "not agreed" in lab.tools_said()[0]
    assert signs(paper, "G11/custodian/send-code-to/lab")
    lab.asked.clear()
    lab.answers(code, Says(["Yes."]))
    assert App(served, paper).says()["how"] == "answered"
    assert "01_disproportionality.py" in lab.tools_said()[0]


def test_the_letter_waits_for_a_yes_of_its_own(served: Serve, paper: Path, lab: Lab) -> None:
    a_round(paper)
    broken = "reviewers:\n  - Zletterish: [\n    Zletterish : : }\n"  # The error shows its line.
    (paper / "revision" / "round-1.yaml").write_text(broken, encoding="utf-8")
    check = Says(calls=[("check", {})])
    lab.answers(check, Says(["No."]), check, Says(["Yes."]))
    app = App(served, paper)
    app.says()
    without = lab.tools_said()[0]
    assert "Zletterish" not in without and json.loads(without)["report"]["left_out"]["letter"]
    letter = result(served.ask("assistant/ask-letter", folder=str(paper), model=MODEL, round=1))
    assert letter["schema"] == "manuscript-guard/assistant-letter/1" and letter["round"] == 1
    yes = [{"round": 1, "agreed": letter["fingerprint"]}]
    app.says("And now?", letters=yes)
    assert "Zletterish" in lab.tools_said()[-1]
    # What was read is sent again with each message, so the yes goes with each.
    assert app.says("More?")["kind"] == "read-before"


# ------------------------------------------------------------------------------ the key


def test_the_key_is_for_one_turn_and_is_nowhere_else(served: Serve, paper: Path, lab: Lab
                                                     ) -> None:  # fmt: skip
    before = {path: path.read_bytes() for path in paper.rglob("*") if path.is_file()}
    lab.answers(Says([f"Your key is {KEY}."], [METHODS]), Says(["Done."]))
    app = App(served, paper)
    frames = len(served.frames)
    assert app.says()["how"] == "answered"
    assert [one["Authorization"] for one in lab.headers] == [f"Bearer {KEY}"] * 2
    for text in (*served.frames[frames:], *served.said, *(one.body for one in lab.asked)):
        assert KEY.encode() not in text and KEY[:16].encode() not in text
    assert "Your key is [key]." in app.heard()
    for path in paper.rglob("*"):
        assert not path.is_file() or path in before or KEY.encode() not in path.read_bytes()
    # The next turn has none, though the last one had.
    lab.answers(Says(["More."]))
    ended = app.says(keys=None)
    assert (ended["how"], ended["kind"]) == ("refused", "auth")
    assert "no key was given" in ended["why"]
    # And a key for another address is not this provider's.
    assert app.says(address="https://elsewhere.example/v1")["kind"] == "auth"


def test_what_is_wrong_with_a_key_does_not_say_it(served: Serve, paper: Path) -> None:
    app = App(served, paper)
    said = refused(served.answer(app.starts(keys=[{"variable": VARIABLE, "address": "x",
                                                   "key": f"{KEY} {KEY}"}])))  # fmt: skip
    assert VARIABLE in said and KEY not in said
    for text in (*served.frames, *served.said):
        assert KEY.encode() not in text


# ----------------------------------------------------------------------------- the stop


def endless(started: threading.Event) -> Callable[..., Stream]:
    def pieces() -> Iterator[Any]:
        events = chat(Says(["on and "] * 100_000), 1)
        for event in events:
            yield event
            started.set()
            time.sleep(0.01)

    return lambda _request, _stop: streamed(pieces())


def test_a_stop_ends_the_model_s_answer(served: Serve, paper: Path, lab: Lab) -> None:
    started = threading.Event()
    lab.answers(endless(started))
    app = App(served, paper)
    app.turn = app.starts()
    assert started.wait(LIMIT)
    assert result(served.ask("assistant/stop", conversation=app.conversation)) is None
    ended = result(served.answer(app.turn))
    assert (ended["how"], ended["waits"]) == ("stopped", True)
    # What was said before the stop is kept, and the conversation goes on.
    lab.answers(Says(["Well."]))
    assert app.says("Never mind.")["how"] == "answered"
    assert result(served.ask("assistant/stop", conversation=app.conversation)) is None


def test_a_cancel_stops_a_turn_as_it_stops_a_job(served: Serve, paper: Path, lab: Lab) -> None:
    started = threading.Event()
    lab.answers(endless(started))
    app = App(served, paper)
    turn = app.starts()
    assert started.wait(LIMIT)
    served.cancel(turn)
    refused(served.answer(turn), -32800)
    lab.answers(Says(["Well."]))
    assert app.says(None)["how"] == "answered"


def runs(paper: Path, command: str) -> bool:
    """Whether `command` holds the paper now, as the system's lock says it."""
    from manuscript_guard import hold

    locks = hold._locks(jobs.folder_key(paper.resolve()))
    assert locks is not None
    return locks[0].holder().command == command


def test_a_stop_ends_the_tool_that_runs(served: Serve, paper: Path, lab: Lab) -> None:
    lab.answers(Says(calls=[("check", {}), METHODS]))
    app = App(served, paper)
    app.turn = app.starts()
    served.until(lambda: runs(paper, "check"), "the check")
    served.ask("assistant/stop", conversation=app.conversation)
    ended = result(served.answer(app.turn))
    assert (ended["how"], ended["steps"], ended["waits"]) == ("stopped", 1, True)
    checked, read = (one for one in app.told() if one["event"] == "tool-answered")
    assert "the person stopped it" in checked["text"] and "the person stopped it" in read["text"]
    assert len(lab.asked) == 1 and not runs(paper, "check")
    # Taken up again, each call has its answer, or the stand-in would refuse it.
    lab.answers(Says(["Well."]))
    assert app.says(None)["how"] == "answered"


def test_the_end_of_a_conversation_ends_its_turn_and_forgets_it(
    served: Serve, paper: Path, lab: Lab
) -> None:
    started = threading.Event()
    lab.answers(endless(started))
    app = App(served, paper)
    turn = app.starts()
    assert started.wait(LIMIT)
    assert result(served.ask("assistant/end", conversation=app.conversation)) is None
    assert result(served.answer(turn))["how"] == "stopped"
    for request in ("assistant/end", "assistant/stop"):
        assert "no conversation" in refused(served.ask(request, conversation=app.conversation))
    assert "no conversation" in refused(served.answer(app.starts()))


def test_one_turn_at_a_time(served: Serve, paper: Path, lab: Lab) -> None:
    started = threading.Event()
    lab.answers(endless(started))
    app = App(served, paper)
    turn = app.starts()
    assert started.wait(LIMIT)
    second = served.answer(app.starts("And?"))
    assert "under way" in refused(second, jobs.BUSY)
    assert second["error"]["data"] == {"id": turn, "conversation": app.conversation}
    served.ask("assistant/stop", conversation=app.conversation)
    assert result(served.answer(turn))["how"] == "stopped"


def test_serve_ends_while_a_turn_is_under_way(paper: Path, lab: Lab) -> None:
    server = Serve({VARIABLE: OTHER_KEY})
    lab.answers(Says(calls=[("check", {})]), Says(["Never asked for."]))
    app = App(server, paper)
    app.starts()
    server.until(lambda: runs(paper, "check"), "the check")
    assert server.end(shutdown=False) == 1
    assert len(lab.asked) == 1 and not runs(paper, "check")


# --------------------------------------------------------------- the person's own commands


def test_the_person_s_command_goes_between_two_tools(served: Serve, paper: Path, lab: Lab
                                                     ) -> None:  # fmt: skip
    lab.answers(Says(calls=[("check", {}), ("list_references", {})]), Says(["Fine."]))
    app = App(served, paper)
    app.turn = app.starts()
    served.until(lambda: runs(paper, "check"), "the assistant's check")
    persons = served.start("run", command="trace", values={"json": True}, folder=str(paper))
    assert result(served.answer(persons))["exit"] == 0
    assert result(served.answer(app.turn))["how"] == "answered"
    # The person's command waited for the tool that ran, and the assistant's next for the person's.
    assert served.notes_of(persons, jobs.WAITING) == [{"id": persons, "command": "check"}]
    kinds = [(one["event"], one.get("command")) for one in app.told()
             if one["event"].startswith("tool-")]  # fmt: skip
    assert kinds == [("tool-asked", None), ("tool-answered", None), ("tool-asked", None),
                     ("tool-waits", "trace"), ("tool-begins", None),
                     ("tool-answered", None)]  # fmt: skip
    calls = [one["call"] for one in app.told() if one["event"].startswith("tool-")]
    assert calls[0] == calls[1] != calls[2] and len(set(calls[2:])) == 1


# ------------------------------------------------------------------------- what is refused


@pytest.mark.parametrize(("request_", "given", "says"), [
    ("assistant/ask", {}, "takes `model`"),
    ("assistant/ask", {"model": "nobody/x"}, "nobody"),
    ("assistant/ask", {"model": MODEL, "leave_out": ["paper"]}, "cannot be left out"),
    ("assistant/ask", {"model": MODEL, "leave_out": "code"}, "`leave_out`"),
    ("assistant/ask-letter", {"model": MODEL}, "`round`"),
    ("assistant/begin", {}, "takes `model`"),
    ("assistant/turn", {"conversation": "none", "model": MODEL}, "no conversation"),
    ("assistant/stop", {}, "takes `conversation`"),
])  # fmt: skip
def test_a_request_that_cannot_be_read_says_why(
    served: Serve, paper: Path, request_: str, given: dict[str, Any], says: str
) -> None:
    assert says in refused(served.ask(request_, folder=str(paper), **given))


@pytest.mark.parametrize("given", [
    {"said": ["Hello"]}, {"said": "  "}, {"letters": [{"round": "1"}]}, {"letters": {}},
])  # fmt: skip
def test_a_turn_that_cannot_be_read_is_not_one(
    served: Serve, paper: Path, lab: Lab, given: dict[str, Any]
) -> None:
    app = App(served, paper)
    refused(served.answer(app.starts(**given)))
    assert not lab.asked and b"Hello" not in b"".join(served.said)


def test_a_paper_that_cannot_be_read_says_so(served: Serve, paper: Path, tmp_path: Path) -> None:
    app = App(served, paper)
    assert "paper.yaml" in refused(served.ask("assistant/ask", folder=str(tmp_path), model=MODEL))
    (paper / "paper.yaml").write_text("title: [", encoding="utf-8")
    assert "paper.yaml" in refused(served.answer(app.starts(address="x")))


def test_no_conversation_is_begun_with_a_model_nothing_may_go_to(
    served: Serve, paper: Path
) -> None:
    adds(paper, custodian={"restricts_sending": True, "name": "The registry"})
    question = result(served.ask("assistant/ask", folder=str(paper), model=MODEL))
    assert question["fingerprint"] is None and question["stops"]
    said = refused(served.ask("assistant/begin", folder=str(paper), model=MODEL))
    assert said == " ".join(question["stops"])


# -------------------------------------------------------------------- the document says it


def test_the_document_says_what_the_assistant_is(served: Serve) -> None:
    said = result(served.ask("capabilities"))
    assistant = said["assistant"]
    assert assistant["requests"] == ["assistant/ask", "assistant/ask-letter", "assistant/begin",
                                     "assistant/turn", "assistant/stop", "assistant/end",
                                     "assistant/accept", "assistant/refuse",
                                     "assistant/unfinished", "assistant/settle",
                                     "review/suggestions"]
    assert assistant["event"] == EVENT and assistant["steps"] == STEPS
    effect, takes = assistant["effects"]
    assert takes["kind"] == "act" and "Only that person" in takes["says"]
    assert effect["kind"] == "sends" and effect["keys"] and effect["yes"] == "agreed"
    listed = {one["name"]: one for one in said["tools"]}
    for tool in assistant["tools"]:
        if tool["name"] in listed:
            assert tool["title"] == listed[tool["name"]]["title"]
            assert not listed[tool["name"]]["writes"]
    own = [one["name"] for one in assistant["tools"] if one["name"] not in listed]
    assert own == ["read_guide", "propose_edit"]
    assert len(assistant["schemas"]) == 8
    assert set(assistant["schemas"]) <= set(said["output_schemas"])


def test_a_conversation_leaves_its_record_and_no_word_of_it(
    served: Serve, paper: Path, lab: Lab
) -> None:
    """It is held in memory: that it took place is in the paper, and nothing else is."""
    before = {path for path in paper.rglob("*") if path.is_file()}
    lab.answers(Says(calls=[METHODS, ("list_results", {})]), Says(["Zanswerish"]))
    App(served, paper).says("Zaskedish")
    (added,) = {path for path in paper.rglob("*") if path.is_file()} - before
    assert added.parent.name == "ai-use"
    held = added.read_text(encoding="utf-8")
    assert "Zanswerish" not in held and "Zaskedish" not in held
    shutil.rmtree(paper)
