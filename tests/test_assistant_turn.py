"""One turn of the app's assistant with a provider (E7, the client's half).

The turn is handed what the person agreed to, the tools' one function and the key. Each test runs
against a stand-in for the provider that answers as its pages document and refuses what they say it
refuses (`assistant_model`), in each of the three shapes a provider can speak. No connection is
opened: the real transport is `test_assistant_stream.py`'s.
"""

from __future__ import annotations

import json
import sys
import threading
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from generated import generated
from hypothesis import given
from hypothesis import strategies as st

sys.path.insert(0, str(Path(__file__).resolve().parent))
from assistant_model import KEY, SHAPES, SPEAKS, Says, StandIn, status  # noqa: E402
from test_assistant_agreement import asked, project, signs  # noqa: E402, F401
from test_review_ollama import restrict  # noqa: E402

from manuscript_guard.panel.assistant import streaming, turn  # noqa: E402
from manuscript_guard.panel.assistant.agreement import (  # noqa: E402
    KINDS,
    Agreement,
    LetterAgreement,
)
from manuscript_guard.panel.assistant.asking import Failed  # noqa: E402
from manuscript_guard.panel.assistant.shape import Answer, Tool  # noqa: E402
from manuscript_guard.panel.client import TransportError  # noqa: E402
from manuscript_guard.panel.providers import Place, known_providers, named_model  # noqa: E402
from manuscript_guard.panel.terms import terms_for  # noqa: E402

NOTHING = {"type": "object", "properties": {}, "additionalProperties": False}
SECTION = {"type": "object", "properties": {"section": {"type": "string"}}, "required": ["section"]}
READ = Tool("read_section", "Reads one section of the paper.", SECTION, {"paper"})
CODE = Tool("read_script", "Reads one analysis script.", NOTHING, {"code"})
ROUND = Tool("read_round", "Reads the journal's comments.", NOTHING, {"letter"})
TOOLS = (READ, CODE, ROUND)
CHECK = Tool("check", "Says what is wrong with the paper.", NOTHING,
             {"paper", "code", "letter"}, {"code", "letter"})  # fmt: skip
SYSTEM = "You help with one paper."
METHODS = ("read_section", {"section": "Methods"})


@pytest.fixture(autouse=True)
def nothing_is_sent(monkeypatch) -> None:
    def refuse(*_args: Any, **_kwargs: Any) -> None:
        raise AssertionError("a connection was asked for")

    monkeypatch.setattr(turn, "default_stream", refuse)
    monkeypatch.setattr(streaming, "default_stream", refuse)


@pytest.fixture(params=SHAPES)
def shape(request) -> str:
    return request.param


def may_send(provider: str, *, without: tuple[str, ...] = (), paper: dict | None = None,
             name: str = "some-model") -> Agreement:  # fmt: skip
    model = named_model(f"{provider}/{name}", known_providers(paper or {}))
    kinds = tuple(kind for kind in KINDS if kind not in without)
    return Agreement(Path("paper"), model, terms_for(model), kinds)


class Talk:
    """A conversation with a stand-in, and all that was told of it."""

    def __init__(self, speaks: str, *replies: Any, provider: str = "", tools=TOOLS, **kinds: Any):
        self.now = may_send(provider or SHAPES[speaks], **kinds)
        self.model = StandIn(speaks, list(replies))
        self.conversation = turn.Conversation(self.now.root, self.now.model, SYSTEM, tools)
        self.told: list[Any] = []
        self.ran: list[tuple[str, dict[str, Any]]] = []
        self.answers: dict[str, Any] = {}
        #: What each tool that ran was told the person agreed to.
        self.may: list[frozenset[str | int]] = []
        self.stop = threading.Event()

    def run(self, name: str, given: dict[str, Any], may: frozenset[str | int],
            stop: threading.Event) -> Answer:  # fmt: skip
        assert stop is self.stop
        self.may.append(may)
        self.ran.append((name, given))
        answer = self.answers.get(name, Answer(f"{name} read", shown=f"Read: {name}"))
        if isinstance(answer, BaseException):
            raise answer
        return answer(given) if callable(answer) else answer

    def say(self, said: str | None = "What is wrong?", **more: Any) -> turn.Ended:
        given = {"now": self.now, "agreed": self.now.fingerprint, "run": self.run, "key": KEY,
                 "tell": self.told.append, "stop": self.stop, "transport": self.model, **more}
        return turn.take_turn(self.conversation, said, **given)

    @property
    def words(self) -> list[str]:
        return [event.text for event in self.told if isinstance(event, turn.Words)]

    def of(self, kind: type) -> list[Any]:
        return [event for event in self.told if isinstance(event, kind)]


def everything(talk: Talk, *more: Any) -> str:
    """All that a turn leaves or says, as one text to look for the key in."""
    kept = {k: v for k, v in vars(talk.conversation).items() if not k.startswith("_one")}
    bodies = [request.body.decode() for request in talk.model.asked]
    urls = [request.url for request in talk.model.asked]
    return repr([kept, vars(talk.conversation.shape), talk.conversation, talk.told, talk.ran,
                 bodies, urls, talk.model.asked, *more])  # fmt: skip


# ----------------------------------------------------------------------------------- the yes


def test_nothing_reaches_the_provider_before_the_yes_and_one_request_after_it(shape: str) -> None:
    talk = Talk(shape, Says(["Nothing."]))
    refused = talk.say(agreed=None)
    assert (refused.how, refused.kind, refused.steps) == ("refused", "not-agreed", 0)
    assert talk.model.asked == [] and talk.told == [] and talk.conversation.history == []
    assert talk.say().how == "answered"
    assert len(talk.model.asked) == 1


@pytest.mark.parametrize("changed", ["model", "terms", "kinds", "stops"])
def test_a_yes_to_something_else_sends_nothing(shape: str, changed: str) -> None:
    talk = Talk(shape, Says(["Hello."]))
    agreed = talk.now.fingerprint
    now = {
        "model": replace(talk.now, model=replace(talk.now.model, name="another-model")),
        "terms": replace(talk.now, terms={**(talk.now.terms or {}), "kept": "for ever"}),
        "kinds": replace(talk.now, kinds=talk.now.kinds[:-1]),
        "stops": replace(talk.now, stops=("The data custodian took it back.",)),
    }[changed]
    refused = talk.say(now=now, agreed=agreed)
    assert refused.how == "refused" and refused.why.startswith("nothing was sent")
    assert talk.model.asked == [] and not talk.conversation.waits


@pytest.mark.parametrize("other", ["another provider", "another address"])
def test_another_provider_or_address_is_another_conversation(other: str) -> None:
    settings_of = {"review": {"providers": {"lab": {"base_url": "https://one.example/v1"}}}}
    moved = {"review": {"providers": {"lab": {"base_url": "https://two.example/v1"}}}}
    talk = Talk("chat", Says(["Hello."]), Says(["Again."]), provider="lab", paper=settings_of)
    assert talk.say().how == "answered"
    now = may_send("mistral") if other == "another provider" else may_send("lab", paper=moved)
    refused = talk.say("And now?", now=now, agreed=now.fingerprint)
    assert (refused.how, refused.kind) == ("refused", "another-provider")
    assert "starts a new one" in refused.why and len(talk.model.asked) == 1
    assert talk.say("And now?").how == "answered"


def test_what_was_said_to_a_model_here_does_not_follow_to_one_that_is_passed_on() -> None:
    """The Ollama of this computer serves both at one address. A person who began with the model
    that runs here has told its next reader nothing."""
    talk = Talk("chat", Says(["Hello."]), Says(["Again."]), Says(["And again."]), provider="ollama")

    def on(place: Place) -> Agreement:
        return replace(talk.now, model=replace(talk.now.model, place=place))

    here, letter = on(Place()), LetterAgreement(Path("paper"), on(Place()).model, None, 1)
    talk.conversation = turn.Conversation(here.root, here.model, SYSTEM, TOOLS)
    assert talk.say(now=here, agreed=here.fingerprint, key=None).how == "answered"
    for host in ("ollama.com", "models.example"):
        now = on(Place(passed_to=host))
        refused = talk.say("And now?", now=now, agreed=now.fingerprint, key=None)
        assert (refused.how, refused.kind) == ("refused", "another-provider"), host
        assert host in refused.why and "starts a new one" in refused.why
        # Nor is a yes for the letter, given where the model ran here, one for there.
        assert turn.rounds_agreed([(letter, letter.fingerprint)], now) == frozenset()
    assert turn.rounds_agreed([(letter, letter.fingerprint)], here) == {1}
    assert talk.say("And now?", now=here, agreed=here.fingerprint, key=None).how == "answered"
    assert len(talk.model.asked) == 2


def test_another_paper_is_another_conversation(shape: str) -> None:
    talk = Talk(shape, Says(["Hello."]))
    talk.say()
    now = replace(talk.now, root=Path("another"))
    refused = talk.say("And now?", now=now, agreed=now.fingerprint)
    assert (refused.how, refused.kind) == ("refused", "another-paper")
    assert len(talk.model.asked) == 1


def test_what_was_read_before_is_not_sent_under_a_yes_that_leaves_it_out(shape: str) -> None:
    """Every request holds the whole conversation, so the code read under the first yes would go
    again under a second one that is not to the code."""
    talk = Talk(shape, Says([], [("read_script", {})]), Says(["A Cox model."]), Says(["Yes."]))
    assert talk.say().how == "answered"
    without = replace(talk.now, kinds=talk.now.kinds[:-1])
    refused = talk.say("Sure?", now=without, agreed=without.fingerprint)
    assert (refused.how, refused.kind) == ("refused", "read-before")
    assert "the analysis code" in refused.why and "new one" in refused.why
    assert len(talk.model.asked) == 2
    assert talk.say("Sure?").how == "answered"
    # Where it was never read, leaving it out changes nothing of what was said.
    other = Talk(shape, Says([], [METHODS]), Says(["None."]), Says(["Yes."]))
    other.say()
    assert other.say("Sure?", now=without, agreed=without.fingerprint).how == "answered"


def test_a_letter_read_before_needs_its_yes_at_every_turn(shape: str) -> None:
    talk = Talk(shape, Says([], [("read_round", {})]), Says(["Two points."]), Says(["Yes."]))
    letter = LetterAgreement(Path("paper"), talk.now.model, talk.now.terms, 1)
    yes, second = (letter, letter.fingerprint), replace(letter, round=2)
    assert talk.say(letters=[yes]).how == "answered" and talk.ran == [("read_round", {})]
    for letters in ([], [(letter, None)], [(second, second.fingerprint)]):
        refused = talk.say("Sure?", letters=letters)
        assert (refused.how, refused.kind) == ("refused", "read-before"), letters
        assert "the journal's letter of round 1" in refused.why
    assert len(talk.model.asked) == 2
    assert talk.say("Sure?", letters=[yes, (second, None)]).how == "answered"


def test_a_yes_to_another_paper_s_letter_is_none_to_this_one_s(shape: str) -> None:
    talk = Talk(shape, Says([], [("read_round", {})]), Says(["I cannot read it."]))
    other = LetterAgreement(Path("another"), talk.now.model, talk.now.terms, 1)
    talk.say(letters=[(other, other.fingerprint)])
    assert talk.ran == []


def test_what_a_turn_that_has_just_ended_read_is_looked_at(shape: str) -> None:
    """Two windows on one conversation: the first turn read the code, and ended between the call
    of the second one and its turn to run."""
    talk = Talk(shape, Says(["Hello."]))
    conversation = talk.conversation

    class EndsJustThen:
        def acquire(self, blocking: bool) -> bool:
            conversation.read |= {"code"}
            return True

        def release(self) -> None:
            pass

    conversation._one_at_a_time = EndsJustThen()
    without = replace(talk.now, kinds=talk.now.kinds[:-1])
    refused = talk.say(now=without, agreed=without.fingerprint)
    assert (refused.how, refused.kind) == ("refused", "read-before") and talk.model.asked == []


def test_another_model_of_the_provider_goes_on_with_the_conversation(shape: str) -> None:
    talk = Talk(shape, Says(["One."]), Says(["Two."]))
    talk.say()
    now = replace(talk.now, model=replace(talk.now.model, name="another-model"))
    assert talk.say("And now?", now=now, agreed=now.fingerprint).how == "answered"
    assert [body["model"] for body in talk.model.bodies] == ["some-model", "another-model"]


# --------------------------------------------------------------------------------- one answer


def test_the_words_are_told_as_they_come_and_the_tokens_as_the_provider_counts(shape: str) -> None:
    talk = Talk(shape, Says(["The Methods ", "say ", "nothing of it."], sent=1234, received=56))
    ended = talk.say()
    assert talk.words == ["The Methods ", "say ", "nothing of it."]
    assert talk.of(turn.Counted) == [turn.Counted(1234, 56)]
    assert ended == turn.Ended("answered", steps=1, sent=1234, received=56)
    assert not talk.conversation.waits


def test_a_provider_that_counts_nothing_is_not_counted_for() -> None:
    events = [{"choices": [{"delta": {"content": "Yes."}, "finish_reason": "stop"}]}]
    talk = Talk("chat", iter(events))
    ended = talk.say()
    assert (ended.how, ended.sent, ended.received) == ("answered", None, None)


def test_a_request_holds_what_its_provider_documents(shape: str) -> None:
    talk = Talk(shape, Says(["Hello."]))
    talk.say()
    [request], [body] = talk.model.asked, talk.model.bodies
    assert body["model"] == "some-model" and body["stream"] is True
    where = {"chat": "https://api.mistral.ai/v1/chat/completions",
             "responses": "https://api.openai.com/v1/responses",
             "messages": "https://api.anthropic.com/v1/messages"}  # fmt: skip
    assert request.url == where[shape] and request.method == "POST"
    if shape == "chat":
        assert body["messages"] == [{"role": "system", "content": SYSTEM},
                                    {"role": "user", "content": "What is wrong?"}]  # fmt: skip
        assert body["tools"][0] == {"type": "function", "function": {
            "name": READ.name, "description": READ.description, "parameters": SECTION}}  # fmt: skip
        assert "stream_options" not in body
    elif shape == "responses":
        assert body["store"] is False and body["instructions"] == SYSTEM
        assert body["tools"][0] == {
            "type": "function", "name": READ.name, "description": READ.description,
            "parameters": SECTION, "strict": False}  # fmt: skip
    else:
        assert body["system"] == SYSTEM and body["max_tokens"] >= 8192
        assert body["cache_control"] == {"type": "ephemeral"}
        assert body["tools"][0] == {"name": READ.name, "description": READ.description,
                                    "input_schema": SECTION}  # fmt: skip
        assert request.headers["anthropic-version"] == "2023-06-01"


@pytest.mark.parametrize(("provider", "counts"), [
    ("deepseek", True), ("gemini", True), ("moonshot", True), ("ollama", True),
    ("mistral", False), ("openrouter", False), ("lab", False)])  # fmt: skip
def test_the_count_is_asked_for_only_where_it_has_to_be(provider: str, counts: bool) -> None:
    lab = {"review": {"providers": {"lab": {"base_url": "https://llm.example/v1"}}}}
    talk = Talk("chat", Says(["Hello."]), provider=provider, paper=lab)
    assert talk.say().how == "answered"
    [body] = talk.model.bodies
    assert body.get("stream_options") == ({"include_usage": True} if counts else None)
    assert body.get("provider") == ({"require_parameters": True} if provider == "openrouter"
                                    else None)  # fmt: skip


# ---------------------------------------------------------------------------------- the tools


def test_a_tool_is_run_and_its_answer_goes_back(shape: str) -> None:
    talk = Talk(shape, Says(["Let me read. "], [METHODS]), Says(["It names no software."]))
    ended = talk.say()
    assert talk.ran == [("read_section", {"section": "Methods"})]
    assert (ended.how, ended.steps, ended.sent, ended.received) == ("answered", 2, 200, 40)
    [asked], [answered] = talk.of(turn.ToolAsked), talk.of(turn.ToolAnswered)
    assert (asked.name, asked.given) == ("read_section", {"section": "Methods"})
    assert answered.id == asked.id and answered.answer.shown == "Read: read_section"
    names = [type(event).__name__ for event in talk.told]
    assert names == ["Words", "Counted", "ToolAsked", "ToolAnswered", "Words", "Counted"]
    assert "read_section read" in talk.model.asked[1].body.decode()


def test_what_the_provider_signed_goes_back_as_it_came(shape: str) -> None:
    talk = Talk(shape, Says(["Let me read. "], [METHODS]), Says(["It names none."]))
    talk.say()
    second = talk.model.bodies[1]
    if shape == "messages":
        assert second["messages"][1]["content"] == [
            {"type": "thinking", "thinking": "", "signature": "EqQ1"},
            {"type": "text", "text": "Let me read. "},
            {"type": "tool_use", "id": "toolu_1_0", "name": "read_section",
             "input": {"section": "Methods"}}]  # fmt: skip
    elif shape == "responses":
        reasoning, message, call = second["input"][1:4]
        assert reasoning["encrypted_content"] == "gAAA==" and message["id"] == "msg_1"
        assert call["call_id"] == "call_1_0" and json.loads(call["arguments"]) == METHODS[1]
    else:
        assert second["messages"][2]["content"] == "Let me read. "


def test_several_tools_are_run_one_at_a_time_in_the_order_asked(shape: str) -> None:
    calls = [("read_section", {"section": name}) for name in ("Methods", "Results", "Discussion")]
    talk = Talk(shape, Says([], calls), Says(["Done."]))
    assert talk.say().how == "answered"
    assert [given["section"] for _name, given in talk.ran] == ["Methods", "Results", "Discussion"]
    names = [type(event).__name__ for event in talk.told]
    assert names == ["Counted", *["ToolAsked", "ToolAnswered"] * 3, "Words", "Counted"]


def test_a_tool_that_gives_what_was_not_agreed_to_is_not_run(shape: str) -> None:
    talk = Talk(shape, Says([], [("read_script", {}), METHODS]), Says(["Without it, then."]),
                without=("code",))  # fmt: skip
    assert talk.say().how == "answered"
    assert [name for name, _given in talk.ran] == ["read_section"]
    refused = talk.of(turn.ToolAnswered)[0].answer
    assert refused.failed and "has not agreed to send you the analysis code" in refused.text
    # The model is told of it all the same: its tools cannot change within a conversation.
    assert "read_script" in json.dumps(talk.model.bodies[0]["tools"])


def test_a_tool_that_can_leave_a_kind_out_is_run_and_told_what_was_agreed_to(shape: str) -> None:
    """The check of a paper can quote its scripts and the letter. Without a yes to them it is run
    all the same, and leaves those findings out."""
    asks = [Says([], [("check", {})]), Says(["One thing."])]
    talk = Talk(shape, *asks, *asks, Says(["Yes."]), without=("code",), tools=(CHECK,))
    letter = LetterAgreement(Path("paper"), talk.now.model, talk.now.terms, 2)
    yes = [(letter, letter.fingerprint)]
    assert talk.say().how == "answered" and talk.ran == [("check", {})]
    assert talk.may == [frozenset(talk.now.kinds)] and "code" not in talk.may[0]
    # What was left out was not read, so nothing hangs on a yes to it.
    assert talk.conversation.read == {"paper"}
    # With a yes to each it leaves out nothing, and all it may have given counts as read.
    whole = replace(talk.now, kinds=tuple(KINDS))
    assert talk.say(now=whole, agreed=whole.fingerprint, letters=yes).how == "answered"
    assert talk.may[1] == {*KINDS, 2} and talk.conversation.read == {"paper", "code", 2}
    assert talk.say("Sure?", letters=yes).kind == "read-before"
    assert talk.say("Sure?", now=whole, agreed=whole.fingerprint).kind == "read-before"


def test_a_tool_is_refused_for_the_kind_it_cannot_leave_out_alone(shape: str) -> None:
    talk = Talk(shape, Says([], [("check", {})]), Says(["Without it, then."]), without=("code",),
                tools=(replace(CHECK, can_leave_out={"letter"}),))  # fmt: skip
    assert talk.say().how == "answered" and talk.ran == [] and not talk.conversation.read
    refused = talk.of(turn.ToolAnswered)[0].answer.text
    assert "the analysis code" in refused and "letter" not in refused


def test_a_custodian_who_signed_for_the_paper_alone_keeps_the_code_here(
    project: Path,  # noqa: F811
) -> None:
    restrict(project)
    assert signs(project, "G11/custodian/send-to/mistral")
    talk = Talk("chat", Says([], [METHODS, ("read_script", {})]), Says(["Without it, then."]))
    talk.now = asked(project, "mistral/some-model")
    talk.conversation.root = project
    assert talk.say().how == "answered" and talk.ran == [METHODS]
    assert "the analysis code" in talk.of(turn.ToolAnswered)[1].answer.text
    # Once they sign for the code too, the yes is to something else, and is asked for again.
    assert signs(project, "G11/custodian/send-code-to/mistral")
    now = asked(project, "mistral/some-model")
    assert talk.say("And now?", now=now, agreed=talk.now.fingerprint).kind == "not-agreed"
    talk.model.replies += [Says([], [("read_script", {})]), Says(["It fits a Cox model."])]
    assert talk.say("And now?", now=now, agreed=now.fingerprint).how == "answered"
    assert talk.ran[-1] == ("read_script", {})


def test_the_letter_has_to_be_agreed_to_on_its_own(shape: str) -> None:
    replies = [Says([], [("read_round", {})]), Says(["I cannot read it."])]
    talk = Talk(shape, *replies, *replies, *replies)
    letter = LetterAgreement(Path("paper"), talk.now.model, talk.now.terms, 1)
    assert talk.say().how == "answered" and talk.ran == []
    assert "the journal's letter" in talk.of(turn.ToolAnswered)[0].answer.text
    assert talk.say("Now?", letters=[(letter, None)]).how == "answered" and talk.ran == []
    talk.say("Now?", letters=[(letter, letter.fingerprint)])
    assert talk.ran == [("read_round", {})]
    second = replace(letter, round=2)
    both = [(letter, letter.fingerprint), (second, letter.fingerprint)]
    assert turn.rounds_agreed(both, talk.now) == {1}


def test_a_call_that_cannot_be_run_is_answered_with_why(shape: str) -> None:
    calls = [("read_section", '{"section": "Meth'), ("read_section", '["Methods"]'),
             ("delete_paper", {}), ("read_script", "")]  # fmt: skip
    talk = Talk(shape, Says([], calls), Says(["Sorry."]))
    assert talk.say().how == "answered"
    broken, no_object, unknown, empty = (e.answer for e in talk.of(turn.ToolAnswered))
    assert broken.failed and "not a JSON object" in broken.text and no_object == broken
    assert unknown.failed and "read_section, read_script, read_round" in unknown.text
    assert not empty.failed and talk.ran == [("read_script", {})]


@pytest.mark.parametrize("name", ["functions.read_section", "read section", "", "1st", "x" * 65])
def test_a_name_the_model_made_up_does_not_end_the_conversation(shape: str, name: str) -> None:
    """The person sees what was asked for. What goes back is a name that the provider takes."""
    talk = Talk(shape, Says([], [(name, {}), METHODS]), Says(["Sorry."]), Says(["Yes?"]))
    assert talk.say().how == "answered"
    assert [event.name for event in talk.of(turn.ToolAsked)] == [name, "read_section"]
    unknown, read = (event.answer for event in talk.of(turn.ToolAnswered))
    assert unknown.failed and "There is no such tool" in unknown.text
    assert not read.failed and talk.ran == [METHODS]
    assert talk.say("And?").how == "answered"
    sent = talk.model.asked[-1].body.decode()
    assert "unknown_tool" in sent and '"read_section"' in sent


@pytest.mark.parametrize(("written", "runs"), [
    pytest.param(" ", True, id="a space"),
    pytest.param("\n", True, id="a line"),
    pytest.param('{"section": NaN}', False, id="NaN"),
    pytest.param('{"section": 1e999}', False, id="too large"),
    pytest.param(r'{"section": "\ud83d"}', False, id="half a character"),
    pytest.param('{"section": ' + "[" * 1500 + "]" * 1500 + "}", False, id="deep"),
    pytest.param("[" * 100_000, False, id="too deep to read"),
])  # fmt: skip
def test_what_no_provider_reads_back_does_not_end_the_talk(
    shape: str, written: str, runs: bool
) -> None:
    talk = Talk(shape, Says([], [("read_script", written)]), Says(["Sorry."]), Says(["Yes?"]))
    assert talk.say().how == "answered"
    [answered] = talk.of(turn.ToolAnswered)
    assert answered.answer.failed is not runs and talk.ran == ([("read_script", {})] * runs)
    assert runs or "not a JSON object" in answered.answer.text
    assert talk.say("And?").how == "answered"


def test_a_blank_line_before_a_call_does_not_end_the_conversation(shape: str) -> None:
    talk = Talk(shape, Says(["\n\n"], [METHODS]), Says(["Yes."]))
    assert talk.say().how == "answered" and talk.ran == [METHODS]


def test_a_tool_that_breaks_answers_that_it_did(shape: str) -> None:
    talk = Talk(shape, Says([], [METHODS]), Says(["I could not read it."]))
    talk.answers["read_section"] = KeyError("C:/Users/somebody/paper")
    assert talk.say().how == "answered"
    [answered] = talk.of(turn.ToolAnswered)
    assert answered.answer.failed and "KeyError" in answered.answer.text
    assert "somebody" not in everything(talk)


def test_the_provider_is_told_that_a_tool_failed(shape: str) -> None:
    talk = Talk(shape, Says([], [METHODS]), Says(["Too bad."]))
    talk.answers["read_section"] = Answer("There is no such section.", failed=True)
    talk.say()
    sent = talk.model.asked[1].body.decode()
    assert '"is_error": true' in sent if shape == "messages" else "Error: There is no such" in sent


def test_a_tool_has_a_name_every_provider_takes_and_gives_what_is_asked_about() -> None:
    for name in ("read.section", "1st", "x" * 65, ""):
        with pytest.raises(ValueError, match="no tool's name"):
            Tool(name, "", NOTHING)
    with pytest.raises(ValueError, match="nobody is asked about"):
        Tool("read_data", "", NOTHING, {"data"})
    with pytest.raises(ValueError, match="does not give"):
        Tool("read_section", "", NOTHING, {"paper"}, {"code"})
    with pytest.raises(ValueError, match="not an object"):
        Tool("read_data", "", {"type": "string"})
    with pytest.raises(ValueError, match="one name"):
        turn.Conversation(Path("paper"), may_send("openai").model, SYSTEM, (READ, READ))


# ------------------------------------------------------------------------------ the steps


def test_a_turn_stops_at_its_limit_and_goes_on_when_told(shape: str) -> None:
    talk = Talk(shape, *[Says([], [METHODS])] * 3, Says(["At last."]))
    ended = talk.say(steps=3)
    assert (ended.how, ended.steps) == ("steps", 3) and "3 times" in ended.why
    assert len(talk.model.asked) == 3 and len(talk.ran) == 3 and talk.conversation.waits
    ended = talk.say(None, steps=3)
    assert (ended.how, ended.steps) == ("answered", 1)
    # It went on from what it had read, with nothing put in between.
    said = {"chat": "messages", "responses": "input", "messages": "messages"}[shape]
    assert "interrupted" not in json.dumps(talk.model.bodies[3][said])


def test_a_person_can_say_something_else_at_the_limit(shape: str) -> None:
    talk = Talk(shape, Says([], [METHODS]), Says(["As you like."]))
    assert talk.say(steps=1).how == "steps"
    assert talk.say("Leave it.").how == "answered"


def test_there_has_to_be_something_to_answer(shape: str) -> None:
    talk = Talk(shape, Says(["Hello."]))
    for nothing in (None, "", " \n"):
        with pytest.raises(ValueError, match="waits for an answer"):
            talk.say(nothing)
    talk.say()
    with pytest.raises(ValueError, match="waits for an answer"):
        talk.say(None)


# --------------------------------------------------------------------------------- stopping


def pieces_until(talk: Talk, says: Says, after: int):
    """The events of a reply, with the stop set once `after` of them were read."""
    def reply(_request: Any, stop: threading.Event):
        def events():
            for at, event in enumerate(SPEAKS[talk.model.speaks](says, len(talk.model.asked))):
                if at == after:
                    stop.set()
                yield event

        return events()

    return reply


def test_a_turn_is_stopped_in_the_middle_of_its_words(shape: str) -> None:
    talk = Talk(shape)
    long = Says([f"word{n} " for n in range(50)])
    talk.model.replies += [pieces_until(talk, long, 12), Says(["Yes?"])]
    ended = talk.say()
    assert ended.how == "stopped" and 0 < len(talk.words) < 20
    talk.stop.clear()
    assert talk.say("Something else.").how == "answered"
    # The model is given what the person saw of its answer.
    sent = talk.model.asked[1].body.decode()
    assert "word0 word1" in sent and "interrupted" in sent


def test_a_stopped_turn_can_be_taken_up_where_it_was(shape: str) -> None:
    talk = Talk(shape)
    talk.model.replies += [pieces_until(talk, Says(["Well, "] * 20), 6), Says(["All of it."])]
    assert talk.say().how == "stopped"
    talk.stop.clear()
    assert talk.say(None).how == "answered"
    assert talk.model.asked[0].body == talk.model.asked[1].body


def test_a_stop_between_two_tools_runs_no_more(shape: str) -> None:
    talk = Talk(shape, Says([], [METHODS, METHODS, METHODS]), Says(["Fine."]))

    def stops(_given: dict[str, Any]) -> Answer:
        talk.stop.set()
        return Answer("read")

    talk.answers["read_section"] = stops
    # In the last step it may take too: a person who stopped it is not asked whether it goes on.
    assert talk.say(steps=1).how == "stopped" and len(talk.model.asked) == 1
    assert [e.answer.failed for e in talk.of(turn.ToolAnswered)] == [False, True, True]
    talk.stop.clear()
    assert talk.say(None).how == "answered" and len(talk.ran) == 1


def test_a_stop_while_a_busy_provider_is_waited_for(shape: str) -> None:
    talk = Talk(shape)

    def busy(_request: Any, stop: threading.Event):
        stop.set()
        return status(429, **{"Retry-After": "60"})

    talk.model.replies += [busy]
    assert talk.say().how == "stopped" and len(talk.model.asked) == 1


def test_a_turn_stopped_before_it_began_sends_nothing(shape: str) -> None:
    talk = Talk(shape)
    talk.stop.set()
    ended = talk.say()
    assert ended.how == "stopped" and talk.model.asked == []
    # The step was begun, which is what the front end's schema says is counted.
    assert ended.steps == 1


def test_one_turn_at_a_time() -> None:
    talk = Talk("chat", Says([], [METHODS]), Says(["Done."]))
    refused: list[str] = []

    def again(_given: dict[str, Any]) -> Answer:
        with pytest.raises(RuntimeError, match="a turn under way") as caught:
            talk.say("Meanwhile?")
        refused.append(str(caught.value))
        return Answer("read")

    talk.answers["read_section"] = again
    assert talk.say().how == "answered" and len(refused) == 1


# ---------------------------------------------------------------------------------- the key


def test_the_key_is_in_one_header_and_nowhere_else(shape: str) -> None:
    talk = Talk(shape, Says(["Let me read. "], [METHODS]), Says(["Done."]))
    ended = talk.say()
    header = {"messages": "x-api-key"}.get(shape, "Authorization")
    for request in talk.model.asked:
        assert KEY in request.headers[header]
        assert [name for name, value in request.headers.items() if KEY in value] == [header]
    assert KEY not in everything(talk, ended)


def test_a_key_that_comes_back_is_taken_out_wherever_it_comes(shape: str) -> None:
    half, other = KEY[:20], KEY[20:]
    given = {"section": f"Methods {KEY}"}
    talk = Talk(shape, Says(["It is ", half, other, ", I think. "], [("read_section", given)]),
                Says([f"{KEY[3:21]}!"]))  # fmt: skip
    talk.answers["read_section"] = Answer(f"key = '{KEY}'", shown=f"Read: {KEY}")
    ended = talk.say(f"My key is {KEY}")
    assert ended.how == "answered"
    assert "".join(talk.words) == "It is [key], I think. [key]!"
    assert talk.ran == [("read_section", {"section": "Methods [key]"})]
    left = everything(talk, ended)
    assert not any(KEY[at : at + 12] in left for at in range(len(KEY) - 11))
    # The word that stands for it is said, so that nobody wonders what is missing.
    assert left.count("[key]") >= 6


@pytest.mark.parametrize("size", range(1, 13))
def test_a_key_is_taken_out_however_it_is_cut_up(size: int) -> None:
    text = f"before {KEY} and {KEY[5:18]} after {KEY[:8]}"
    talk = Talk("chat", Says([text[at : at + size] for at in range(0, len(text), size)]))
    talk.say()
    assert "".join(talk.words) == f"before [key] and [key] after {KEY[:8]}"


def test_a_key_written_another_way_is_not_seen() -> None:
    """What is taken out is a run of the key's own characters (Known gaps)."""
    spaced = " ".join([KEY[:11], KEY[11:22], KEY[22:]])
    talk = Talk("chat", Says([f"It is {spaced}, or {KEY[::-1]}."]))
    talk.say()
    assert "".join(talk.words) == f"It is {spaced}, or {KEY[::-1]}."
    # A word that stands in for a key on a server that asks for none is no secret.
    short = Talk("chat", Says(["A none is a none."]), provider="ollama")
    short.say(key="none")
    assert short.words == ["A none is a none."]


def test_an_error_does_not_quote_the_key(shape: str) -> None:
    body = {"error": {"message": f"Incorrect API key provided: {KEY[:8]}***{KEY[-4:]}"}}
    for number in (400, 401, 500):
        talk = Talk(shape, status(number, body))
        ended = talk.say()
        assert ended.how == "failed" and ended.kind == ("auth" if number == 401 else "rejected")
        assert KEY[:8] not in ended.why and KEY[-4:] not in ended.why


def test_a_missing_or_unusable_key_is_said_and_nothing_is_sent(shape: str) -> None:
    talk = Talk(shape)
    for key, why in ((None, "no key was given"), ("sk-one two", "a space"),
                     ("clé-0123456", "ASCII")):  # fmt: skip
        ended = talk.say(key=key)
        assert (ended.how, ended.kind) == ("refused", "auth") and why in ended.why
        assert key is None or key not in ended.why
    assert talk.model.asked == [] and not talk.conversation.waits


def test_a_model_here_needs_no_key() -> None:
    talk = Talk("chat", Says(["Hello."]), provider="ollama")
    assert talk.say(key=None).how == "answered"
    assert "Authorization" not in talk.model.asked[0].headers


# ----------------------------------------------------------------- a model without tools


@pytest.mark.parametrize(("provider", "number", "said"), [
    ("ollama", 400, "registry.ollama.ai/library/gemma:2b does not support tools"),
    ("openrouter", 404, "No endpoints found that support tool use. To learn more, visit x"),
    ("deepseek", 400, "deepseek-reasoner does not support Function Calling"),
    ("mistral", 400, "Function calling is not enabled for this model"),
    # Two servers an institution may run its own models on, started without what tools need.
    ("mistral", 400, '"auto" tool choice requires --enable-auto-tool-choice and '
                     "--tool-call-parser to be set"),
    ("mistral", 500, "tools param requires --jinja flag"),
])  # fmt: skip
def test_a_model_that_cannot_use_tools_is_said_to_be_so(
    provider: str, number: int, said: str
) -> None:
    talk = Talk("chat", status(number, {"error": {"message": said}}), provider=provider)
    ended = talk.say(key=None if provider == "ollama" else KEY)
    assert (ended.how, ended.kind) == ("no-tools", "no-tools")
    assert ended.why.startswith("some-model cannot use tools") and "Choose another" in ended.why


@pytest.mark.parametrize("said", [
    "Invalid schema for function 'read_section': 'oneOf' is not supported",
    "tools.0.input_schema: this property is not supported",
    "This model does not support temperature",
    "tool_use ids were found without tool_result blocks",
])  # fmt: skip
def test_another_error_is_not_taken_for_a_model_without_tools(said: str) -> None:
    ended = Talk("chat", status(400, {"error": {"message": said}})).say()
    assert (ended.how, ended.kind) == ("failed", "rejected") and said[:40] in ended.why


# -------------------------------------------------------------------------- what goes wrong


def test_a_busy_provider_is_asked_again_and_another_is_not(shape: str, monkeypatch) -> None:
    monkeypatch.setattr(turn.client, "DEFAULT_WAIT_SECONDS", 0)
    talk = Talk(shape, status(429), status(503), Says(["Hello."]))
    assert talk.say().how == "answered" and len(talk.model.asked) == 3
    talk = Talk(shape, *[status(529)] * 3)
    ended = talk.say()
    assert (ended.how, ended.kind) == ("failed", "busy") and "3 attempts" in ended.why
    talk = Talk(shape, status(500))
    assert (talk.say().kind, len(talk.model.asked)) == ("rejected", 1)


def test_a_conversation_too_long_for_the_model_is_the_provider_s_error(shape: str) -> None:
    """Nothing is dropped or summarised to make room (Known gaps)."""
    said = "prompt is too long: 210000 tokens > 200000 maximum"
    talk = Talk(shape, Says(["Yes."]), status(400, {"error": {"message": said}}))
    talk.say()
    ended = talk.say("And?")
    assert (ended.how, ended.kind) == ("failed", "rejected") and said in ended.why
    assert "What is wrong?" in talk.model.asked[1].body.decode()


#: Where in the events of a reply a call is half written.
HALF_WAY = {"chat": 5, "responses": 5, "messages": 12}


def breaks_off(talk: Talk, error: Exception | None = None):
    def events():
        says = Says(["One ", "two ", "three."], [METHODS])
        for at, event in enumerate(SPEAKS[talk.model.speaks](says, 1)):
            if at == HALF_WAY[talk.model.speaks]:
                if error is not None:
                    raise error
                return
            yield event

    return events()


def test_an_answer_that_breaks_off_is_not_asked_for_again(shape: str) -> None:
    talk = Talk(shape)
    talk.model.replies += [breaks_off(talk, TransportError("network", "reset by peer")),
                           Says(["All of it."])]  # fmt: skip
    ended = talk.say()
    assert (ended.how, ended.kind) == ("failed", "network") and "reset by peer" in ended.why
    assert len(talk.model.asked) == 1 and talk.words and talk.ran == []
    assert talk.say(None).how == "answered"


REFUSED = {"error": {"message": "no"}}


#: What going on brings where it brings no words, by how it ends.
NO_WORDS = {
    "refused": lambda: [status(400, REFUSED)], "stopped": list, "empty": lambda: [Says([])],
    "blank": lambda: [Says([" \n"])], "cut-short": lambda: [Says([], end="cut-short")],
    "declined": lambda: [Says(["\n"], end="declined")],
}  # fmt: skip


@pytest.mark.parametrize("again", NO_WORDS)
def test_what_was_seen_is_kept_where_going_on_brought_nothing(shape: str, again: str) -> None:
    talk = Talk(shape)
    talk.model.replies += [breaks_off(talk, TransportError("network", "reset"))]
    assert talk.say().how == "failed"
    seen = "".join(talk.words)
    assert seen.startswith("One two")
    talk.model.replies += NO_WORDS[again]()
    if again == "stopped":
        talk.stop.set()
    ended = talk.say(None)
    assert ended.how == (again if again in ("stopped", "cut-short", "declined") else "failed")
    assert again not in ("empty", "blank") or ended.kind == "empty", (
        "the words of before are no answer of now")  # fmt: skip
    talk.stop.clear()
    talk.model.replies += [Says(["Yes?"])]
    assert talk.say("Something else.").how == "answered"
    sent = talk.model.asked[-1].body.decode()
    marks = {"cut-short": "Cut short", "declined": "Declined"}
    assert seen.strip() in sent and marks.get(again, "interrupted") in sent


def test_going_on_begins_the_answer_again(shape: str) -> None:
    """New words are of a new answer, and the half one before them is let go."""
    talk = Talk(shape)
    talk.model.replies += [breaks_off(talk, TransportError("network", "reset"))]
    talk.say()
    talk.model.replies += [Says(["\n", "Four."], end="cut-short"), Says(["Yes?"])]
    assert talk.say(None).how == "cut-short"
    talk.say("Something else.")
    sent = talk.model.asked[-1].body.decode()
    assert "Four." in sent and "One two" not in sent


def test_words_of_before_do_not_follow_a_tool_that_was_read_since(shape: str) -> None:
    """The model began again, and asked for a tool: what broke off is no part of that."""
    talk = Talk(shape)
    talk.model.replies += [breaks_off(talk, TransportError("network", "reset")),
                           Says([], [METHODS]), status(400, REFUSED), Says(["Yes?"])]  # fmt: skip
    assert talk.say().how == "failed" and talk.say(None).how == "failed"
    assert talk.say("Something else.").how == "answered"
    sent = talk.model.asked[-1].body.decode()
    assert "interrupted" in sent and "One two" not in sent


def test_an_answer_that_ends_early_is_no_answer(shape: str) -> None:
    """The connection closed as if all were well: a call or an answer half written is not one."""
    talk = Talk(shape)
    talk.model.replies += [breaks_off(talk), Says(["All of it."])]
    ended = talk.say()
    assert (ended.how, ended.kind) == ("failed", "unreadable") and talk.ran == []
    assert talk.say("Again?").how == "answered"


def test_a_timeout_says_that_it_may_have_been_billed(shape: str) -> None:
    ended = Talk(shape, TransportError("timeout", "no answer within 600 s")).say()
    assert (ended.how, ended.kind) == ("failed", "timeout") and "billed" in ended.why


def test_a_provider_that_ends_with_an_error_is_quoted(shape: str) -> None:
    said = {"chat": {"error": {"code": 502, "message": "Provider disconnected"}, "choices": [
                {"delta": {"content": ""}, "finish_reason": "error"}]},
            "responses": {"type": "response.failed", "response": {
                "status": "failed", "error": {"code": "server_error",
                                              "message": "Provider disconnected"}}},
            "messages": {"type": "error", "error": {
                "type": "api_error", "message": "Provider disconnected"}}}  # fmt: skip
    talk = Talk(shape, iter([said[shape]]), Says(["Hello."]))
    ended = talk.say()
    assert (ended.how, ended.kind) == ("failed", "rejected")
    assert "Provider disconnected" in ended.why
    assert talk.say("Hello?").how == "answered"


def test_a_provider_that_says_it_is_overloaded_in_its_stream_is_busy() -> None:
    error = {"type": "error", "error": {"type": "overloaded_error", "message": "Overloaded"}}
    assert Talk("messages", iter([error])).say().kind == "busy"


@pytest.mark.parametrize("end", ["cut-short", "declined"])
def test_a_reply_that_is_no_answer_is_said_and_the_talk_goes_on(shape: str, end: str) -> None:
    talk = Talk(shape, Says(["The Methods "], end=end), Says(["Sorry."]))
    ended = talk.say()
    assert ended.how == end and ended.why and not talk.conversation.waits
    assert talk.say("And?").how == "answered"
    assert "The Methods" in talk.model.asked[1].body.decode()


def test_a_call_that_was_cut_short_is_not_run(shape: str) -> None:
    talk = Talk(shape, Says([], [("read_section", '{"section": "Me')], end="cut-short"),
                Says(["Sorry."]))  # fmt: skip
    assert talk.say().how == "cut-short" and talk.ran == []
    assert talk.say("And?").how == "answered"


def test_a_reply_with_no_words_is_no_answer(shape: str) -> None:
    talk = Talk(shape, Says([]), Says(["Hello."]))
    ended = talk.say()
    assert (ended.how, ended.kind) == ("failed", "empty") and talk.conversation.waits
    assert talk.say(None).how == "answered"


@pytest.mark.parametrize("sent", [
    b"data: {not json}\n\n", b"data: [1]\n\n", b"<html>busy</html>", b"",
    b"data: " + b"[" * 100_000 + b"\n\n",
], ids=["not json", "no object", "a page", "nothing", "too deep"])  # fmt: skip
def test_what_is_not_the_documented_shape_is_refused(shape: str, sent: bytes) -> None:
    ended = Talk(shape, streaming.Stream(200, {}, iter([sent]))).say()
    assert (ended.how, ended.kind) == ("failed", "unreadable")


# ----------------------------------------------------------- what one provider does differently


def chunks(*deltas: dict[str, Any], finish: str = "stop", **last: Any):
    for delta in deltas:
        yield {"choices": [{"index": 0, "delta": delta, "finish_reason": None}]}
    yield {"choices": [{"index": 0, "delta": {}, "finish_reason": finish, **last}]}


def a_call(**more: Any) -> dict[str, Any]:
    return {"index": 0, "id": "c1", "type": "function",
            "function": {"name": "read_section", "arguments": '{"section": "Methods"}'}, **more}


def test_deepseek_is_given_its_reasoning_back() -> None:
    first = chunks({"reasoning_content": "I should "}, {"reasoning_content": "read."},
                   {"content": None, "tool_calls": [a_call()]}, finish="tool_calls")  # fmt: skip
    talk = Talk("chat", first, Says(["Done."]), Says(["Yes."]), provider="deepseek")
    talk.say()
    talk.say("Sure?")
    for body in talk.model.bodies[1:]:
        assert body["messages"][2]["reasoning_content"] == "I should read."
        assert body["messages"][2]["content"] is None
    # What the model thought is not what it said.
    assert talk.words == ["Done.", "Yes."]


def test_gemini_is_given_its_signature_back() -> None:
    signed = {"google": {"thought_signature": "CiQB=="}}
    first = chunks({"tool_calls": [a_call(extra_content=signed)]}, finish="tool_calls")
    talk = Talk("chat", first, Says(["Done."]), provider="gemini")
    talk.say()
    assert talk.model.bodies[1]["messages"][2]["tool_calls"][0]["extra_content"] == signed


def test_openrouter_is_given_its_reasoning_back_joined() -> None:
    first = chunks(
        {"reasoning_details": [{"type": "reasoning.text", "text": "I should ", "index": 0,
                                "id": "r1", "signature": None}]},
        {"reasoning_details": [{"type": "reasoning.text", "text": "read.", "index": 0,
                                "signature": "sha256:abc"}]},
        {"reasoning_details": [{"type": "reasoning.encrypted", "data": "eyJ=", "index": 1}]},
        {"tool_calls": [a_call()]}, finish="tool_calls")  # fmt: skip
    talk = Talk("chat", first, Says(["Done."]), provider="openrouter")
    talk.say()
    assert talk.model.bodies[1]["messages"][2]["reasoning_details"] == [
        {"type": "reasoning.text", "text": "I should read.", "index": 0, "id": "r1",
         "signature": "sha256:abc"},
        {"type": "reasoning.encrypted", "data": "eyJ=", "index": 1}]  # fmt: skip


def test_what_a_server_adds_is_not_kept_where_it_is_nested_too_deep() -> None:
    """It would go back as it came, and nothing here could write it."""
    deep: Any = "end"
    for _ in range(100):
        deep = [deep]
    talk = Talk("chat", chunks({"tool_calls": [a_call(more=deep)]}, finish="tool_calls"),
                Says(["Yes."]))  # fmt: skip
    ended = talk.say()
    assert (ended.how, ended.kind) == ("failed", "unreadable") and "too deep" in ended.why
    assert talk.say(None).how == "answered"


def test_moonshot_counts_beside_the_choice() -> None:
    usage = {"prompt_tokens": 7, "completion_tokens": 3}
    talk = Talk("chat", chunks({"content": "Yes."}, usage=usage), provider="moonshot")
    assert talk.say().sent == 7


def test_mistral_can_give_a_text_as_parts() -> None:
    parts = [{"type": "thinking", "thinking": [{"type": "text", "text": "Hm."}]},
             {"type": "text", "text": "Yes."}]  # fmt: skip
    talk = Talk("chat", chunks({"content": parts}))
    assert talk.say().how == "answered" and talk.words == ["Yes."]


@pytest.mark.parametrize(("ids", "at"), [
    *((ids, at) for ids in (("", ""), (None, None), ("one", "two"))
      for at in ((0, 1), (0, 0), (None, None))),
    (("same", "same"), (0, 1)),
])  # fmt: skip
def test_each_call_has_an_id_of_its_own_whatever_the_server_gives(ids: tuple, at: tuple) -> None:
    calls = [{**a_call(), "id": one, "index": index} for one, index in zip(ids, at, strict=True)]
    replies = [chunks(*({"tool_calls": [call]} for call in calls), finish="tool_calls")
               for _ in range(2)]  # fmt: skip
    talk = Talk("chat", *replies, Says(["Done."]), provider="ollama")
    assert talk.say().how == "answered"
    assert talk.ran == [METHODS] * 4
    assert len({asked.id for asked in talk.of(turn.ToolAsked)}) == 4


def test_a_server_that_does_not_stream_is_read_all_the_same() -> None:
    call = a_call()
    del call["index"]
    first = {"choices": [{"message": {"role": "assistant", "content": None, "tool_calls": [call]},
                          "finish_reason": "stop"}], "usage": {"prompt_tokens": 9}}  # fmt: skip
    second = {"choices": [{"message": {"role": "assistant", "content": "Done."},
                           "finish_reason": "stop"}]}  # fmt: skip
    talk = Talk("chat", status(200, first), status(200, second), provider="ollama")
    ended = talk.say()
    assert ended.how == "answered" and talk.words == ["Done."] and ended.sent == 9
    assert talk.ran == [METHODS]


# ----------------------------------------------------------------- a conversation always goes on

ENDS = ("answered", "tool", "two tools", "broken tool", "made-up tool", "cut-short", "declined",
        "empty", "breaks", "ends early", "refused", "stopped", "stopped at a tool")  # fmt: skip


@generated(60)
@given(speaks=st.sampled_from(sorted(SHAPES)),
       ends=st.lists(st.sampled_from(ENDS), min_size=1, max_size=8),
       says=st.lists(st.booleans(), min_size=20, max_size=20))  # fmt: skip
def test_whatever_ends_a_turn_the_provider_takes_the_next(
    speaks: str, ends: list[str], says: list[bool]
) -> None:
    """The stand-in refuses what the provider would refuse, and anything changed in what was sent
    before, so a history left wrong by any of these fails at the next request."""
    talk = Talk(speaks)

    def stop_at_tool(_given: dict[str, Any]) -> Answer:
        talk.stop.set()
        return Answer("read")

    made = {
        "answered": lambda: Says(["Yes."]),
        "tool": lambda: Says(["Let me see. "], [METHODS]),
        "two tools": lambda: Says([], [METHODS, ("read_script", {})]),
        "broken tool": lambda: Says([], [("read_section", '{"sec'), ("no_such_tool", {})]),
        "made-up tool": lambda: Says([], [("functions.read_section", " "), ("", '{"n": NaN}'),
                                          ("read_script", " ")]),
        "cut-short": lambda: Says(["Well, "], [("read_section", '{"sec')], end="cut-short"),
        "declined": lambda: Says([], end="declined"),
        "empty": lambda: Says([]),
        "breaks": lambda: breaks_off(talk, TransportError("network", "reset")),
        "ends early": lambda: breaks_off(talk),
        "refused": lambda: status(400, REFUSED),
        "stopped": lambda: pieces_until(talk, Says(["Well, "] * 9), 5),
        "stopped at a tool": lambda: Says([], [METHODS, METHODS]),
    }
    waiting = list(ends)
    for speaking in says:
        if not waiting:
            break
        # A turn takes replies until one of them ends it; the rest wait for the next turn.
        talk.stop.clear()
        talk.model.replies[:] = [made[end]() for end in waiting] + [Says(["At last."])]
        before = len(talk.model.asked)
        talk.answers = {"read_section": stop_at_tool} if waiting[0] == "stopped at a tool" else {}
        talk.say("And?" if speaking or not talk.conversation.waits else None, steps=1)
        waiting = waiting[len(talk.model.asked) - before :]
    talk.stop.clear()
    talk.answers, talk.model.replies[:] = {}, [Says(["At last."])]
    assert talk.say("And now?").how == "answered"
    assert KEY not in everything(talk)


# ------------------------------------------------------------------------------ who answered


@pytest.mark.parametrize("reply", [
    Says(["He", "llo."], model="some-model-2026"),
    Says(["Let me see."], [METHODS], model="some-model-2026"),
    Says(calls=[METHODS], model="some-model-2026"),
    Says(["No."], end="declined", model="some-model-2026"),
])  # fmt: skip
def test_who_answered_is_told_once_and_before_any_word_of_it(shape: str, reply: Says) -> None:
    """The record names a model before the person has read a word of what it says."""
    talk = Talk(shape, reply, Says(["Done."], model="another"))
    talk.say(answered=lambda name: talk.told.append(name))
    names = [one for one in talk.told if isinstance(one, str)]
    assert talk.told[0] == "some-model-2026"
    assert names == ["some-model-2026", *(["another"] if reply.calls else [])]


def test_a_provider_that_does_not_name_it_is_told_of_as_that(shape: str) -> None:
    talk = Talk(shape, Says(["Hello."]))
    assert talk.say(answered=lambda name: talk.told.append(name)).how == "answered"
    assert talk.told[0] == ""


@pytest.mark.parametrize("reply", [status(401), status(503), TransportError("network", "gone")])
def test_nobody_answered_where_nothing_came(shape: str, reply: Any, monkeypatch) -> None:
    monkeypatch.setattr("manuscript_guard.panel.client.RETRIES", 0)
    talk, named = Talk(shape, reply), []
    assert talk.say(answered=named.append).how == "failed"
    assert named == []


def test_a_key_in_the_model_s_name_is_not_told(shape: str) -> None:
    talk, named = Talk(shape, Says(["Hello."], model=f"some-model {KEY}")), []
    talk.say(answered=named.append)
    assert named and KEY not in named[0]


def test_what_cannot_be_recorded_ends_the_turn_before_a_word_is_shown(shape: str) -> None:
    talk = Talk(shape, Says(["Hello."], model="some-model"), Says(["Hello again."]))

    def cannot(_name: str) -> None:
        raise Failed("record", "the record is not there any more")

    ended = talk.say(answered=cannot)
    assert (ended.how, ended.kind) == ("failed", "record") and "not there" in ended.why
    assert talk.words == [] and talk.conversation.waits
    assert talk.say(None).how == "answered"
