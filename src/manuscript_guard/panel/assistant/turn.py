"""One turn of a conversation: the person says something, and the model reads and answers.

`take_turn` is handed all it needs: what the person agreed to, the tools' one function, the key, and
whom to tell of what comes. It starts by holding the yes to what it would now send
(`agreement.refusal`), so nothing leaves without it. Then it asks the provider, runs what the model
asks for, one tool at a time, gives it the answers and asks again, until the model has answered, the
person stops it, or it has taken `steps` steps: whether to go on is then theirs to say.

**The key** is an argument of the turn. It goes into one header of each request and is kept nowhere:
not in the conversation, nor in what is told of it (`without_key`).

**What the person did not agree to is not read.** A tool says what kinds of things it can give, and
which of them it can leave out. It is told what was agreed to. One that gives another kind and
cannot leave it out is not run, and the model is told so. It is described all the same, since a
provider that signs its model's reasoning refuses a conversation whose tools changed.
Each request holds the whole conversation, so one that has read the code, or a journal's letter,
goes on only under a yes to it.

**A conversation can always go on.** Whatever ends a turn, what is kept is what the provider takes:
each call has its answer, and a message of the person's follows an answer. A turn that was stopped
or broke off can be taken up where it was, with nothing said.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import InitVar, dataclass, field, replace
from pathlib import Path
from typing import Any

from manuscript_guard.panel import client
from manuscript_guard.panel.assistant.agreement import (
    KINDS,
    LETTER,
    Agreement,
    LetterAgreement,
    no_tools,
    refusal,
)
from manuscript_guard.panel.assistant.asking import NO_TOOLS, Asking, Failed
from manuscript_guard.panel.assistant.chat import Chat
from manuscript_guard.panel.assistant.messages import Messages
from manuscript_guard.panel.assistant.responses import Responses
from manuscript_guard.panel.assistant.shape import (
    ANSWERED,
    CUT_SHORT,
    DECLINED,
    TOOLS,
    Answer,
    Call,
    Reply,
    Shape,
    Tool,
)
from manuscript_guard.panel.assistant.streaming import Stopped, StreamTransport, default_stream
from manuscript_guard.panel.assistant.without_key import WithoutKey
from manuscript_guard.panel.providers import ANTHROPIC, Model, Provider, passed_to, usable_key

#: How many times the model may ask for tools before the person is asked whether it goes on. Each
#: step sends the conversation again, with all that was read.
STEPS = 12

#: How a turn ends, beside the ways a reply does.
STOPPED, STEPS_TAKEN, REFUSED, FAILED = "stopped", "steps", "refused", "failed"

_NO_ANSWER = "[No answer: it was interrupted.]"
_CUT = "[Cut short: the reply reached its limit.]"
_DECLINED = "[Declined to answer.]"


# ------------------------------------------------------------------------------- what is told


@dataclass(frozen=True)
class Words:
    """Words of the model's, as they come."""

    text: str


@dataclass(frozen=True)
class ToolAsked:
    """The model asks for a tool. `given` is None where what it gives it cannot be read."""

    id: str
    name: str
    given: Mapping[str, Any] | None


@dataclass(frozen=True)
class ToolAnswered:
    """What a tool answered. All of the answer's text goes to the provider."""

    id: str
    name: str
    answer: Answer


@dataclass(frozen=True)
class Counted:
    """The tokens of one request and of its reply, as the provider counts them, or None."""

    sent: int | None
    received: int | None


Event = Words | ToolAsked | ToolAnswered | Counted
Tell = Callable[[Event], None]
#: Runs the tool of this name with what it is given. It is told what may go: the kinds agreed to,
#: and the number of each round whose letter is. The event is set where the person stops the turn: a
#: tool that waits for its place should then stop waiting.
Run = Callable[[str, dict[str, Any], frozenset[str | int], threading.Event], Answer]
#: Told of each answer that comes, before any word of it, which model gives it, as the provider
#: names it, or an empty text. It may raise `Failed`: then the turn ends there.
Answered = Callable[[str], None]
#: The question about a round's letter, and the yes given to it.
Letters = Sequence[tuple[LetterAgreement, str | None]]


@dataclass(frozen=True)
class Ended:
    """How a turn ended: `answered`, `stopped`, `steps`, `cut-short`, `declined`, `no-tools`,
    `refused` (nothing was sent) or `failed`. `why` says it in words, and `kind` which failure."""

    how: str
    why: str = ""
    kind: str = ""
    #: The steps begun, each a request with the tools that its reply asked for, and the tokens of
    #: all of them, as far as the provider counts them.
    steps: int = 0
    sent: int | None = None
    received: int | None = None


# ------------------------------------------------------------------------- the conversation


def shape_of(provider: Provider) -> Shape:
    if provider.api == ANTHROPIC:
        return Messages()
    return Responses() if provider.builtin and provider.name == "openai" else Chat()


def _with(model: Model) -> tuple[Provider, str | None]:
    """Who is sent what `model` is: its provider, and whom the Ollama here passes it on to."""
    return model.provider, passed_to(model)


@dataclass
class Conversation:
    """What was said so far, as its provider takes it: held in memory, and nowhere else.

    It is about one paper, with one provider at one address, and with whom the Ollama here passes
    `model` on to. Another is another conversation, since all that is kept here was said to this
    one. Another model of theirs is not. The instructions and the tools stay as they are while it
    lasts."""

    root: Path
    model: InitVar[Model]
    system: str
    tools: Sequence[Tool]
    provider: Provider = field(init=False)
    passed_to: str | None = field(init=False)
    history: list[dict[str, Any]] = field(default_factory=list, repr=False)
    #: What the person saw of an answer that broke off, and the words of the one that comes now.
    seen: str = field(default="", repr=False)
    coming: str = field(default="", repr=False)
    #: Whether something was said that has no answer yet: a turn can then go on with nothing more
    #: said.
    waits: bool = False
    #: The kinds of things that were read so far, and the rounds whose letter was: every request
    #: sends them again.
    read: frozenset[str | int] = frozenset()
    _one_at_a_time: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def __post_init__(self, model: Model) -> None:
        self.provider, self.passed_to = _with(model)
        self.tools = tuple(self.tools)
        self.shape = shape_of(self.provider)
        if len({tool.name for tool in self.tools}) < len(self.tools):
            raise ValueError("two tools have one name")

    def say(self, said: str) -> None:
        if self.waits:
            self.close(_NO_ANSWER)
        self.history.append(self.shape.person(said))
        self.waits = True

    def hears(self, words: str) -> None:
        """Words of an answer. The model begins it again where a turn goes on, so what was seen of
        the last one is let go, and not before a word of the new one is there."""
        self.coming += words
        if self.coming.strip():
            self.seen = self.coming

    def close(self, why: str = "") -> None:
        """Ends what waits with what the person saw of an answer, and why there is no more."""
        self.history.append(self.shape.closing("\n\n".join(filter(None, (self.seen, why)))))
        self.seen, self.waits = "", False

    def keep(self, reply: Reply, answered: Sequence[tuple[Call, Answer]] = ()) -> None:
        """Keeps a reply, with the answer to each tool it asked for: without one of them the next
        request would be refused."""
        self.history.extend(reply.back)
        if answered:
            self.history.extend(self.shape.answers(answered))
        self.seen, self.waits = "", bool(answered)


# ----------------------------------------------------------------------------------- the turn


def rounds_agreed(letters: Letters, now: Agreement) -> frozenset[int]:
    """The rounds of this paper whose letter this provider may be given. A tool that reads one is
    told of them, and holds what it is asked for to it: which round that is, only it knows."""
    return frozenset(
        one.round for one, agreed in letters
        if (one.root, _with(one.model)) == (now.root, _with(now.model))
        and refusal(one, agreed) is None
    )  # fmt: skip


def _unusable(provider: Provider, key: str | None) -> str | None:
    if provider.key_env and not key:
        return f"no key was given for {provider.name}, so it was not asked"
    if key and not usable_key(key):
        return (f"the key given for {provider.name} holds a space, a line break or a character "
                "outside ASCII, which no key has, so it was not asked")  # fmt: skip
    return None


def _named(kinds: Iterable[str | int]) -> str:
    """Kinds as the person knows them, each round's letter by its number."""
    kinds = set(kinds)
    letters = [f"the journal's letter of round {n}"
               for n in sorted(one for one in kinds if isinstance(one, int))]  # fmt: skip
    found = [says for kind, says in KINDS.items() if kind in kinds]
    return " or ".join([*found, *(["the journal's letter"] if LETTER in kinds else letters)])


def _place(whom: tuple[Provider, str | None]) -> str:
    provider, on_to = whom
    return f"{provider.name} ({provider.base_url}{f', passed on to {on_to}' if on_to else ''})"


def _refused(conversation: Conversation, now: Agreement, agreed: str | None,
             may: frozenset[str | int], key: str | None) -> Ended | None:  # fmt: skip
    """Why nothing may be sent, before anything is."""
    if why := refusal(now, agreed):
        return Ended(REFUSED, why, "not-agreed")
    if now.root != conversation.root:
        return Ended(REFUSED, "nothing was sent: this conversation is about another paper "
                     f"({conversation.root}), and this one starts its own", "another-paper")
    if _with(now.model) != (conversation.provider, conversation.passed_to):
        held = _place((conversation.provider, conversation.passed_to))
        return Ended(REFUSED, f"nothing was sent: this conversation is with {held}, and another "
                     f"provider or address, such as {_place(_with(now.model))}, starts a new one",
                     "another-provider")  # fmt: skip
    if before := conversation.read - may:
        return Ended(REFUSED, f"nothing was sent: this conversation has read {_named(before)}, "
                     "which the person has not agreed to send now, and all of it is sent again "
                     "with each message. Start a new one", "read-before")  # fmt: skip
    if why := _unusable(conversation.provider, key):
        return Ended(REFUSED, why, "auth")
    return None


@dataclass(frozen=True)
class _Tools:
    """The tools of a turn, each run only where the person agreed to all that it has to give."""

    conversation: Conversation
    #: The kinds agreed to, and the rounds whose letter is.
    may: frozenset[str | int]
    run: Run
    stop: threading.Event

    def answer(self, call: Call) -> Answer:
        if self.stop.is_set():
            return Answer("Not run: the person stopped it.", failed=True)
        tools = {tool.name: tool for tool in self.conversation.tools}
        tool = tools.get(call.name)
        if tool is None:
            there_are = ", ".join(tools)
            return Answer(f"There is no such tool. There are: {there_are}.", failed=True)
        if call.given is None:
            return Answer("What the tool was given is not a JSON object.", failed=True)
        # Of a letter, which round is asked for only the tool knows: it is run where there is one
        # that may go, and any of these may then have been read.
        letter = LETTER in tool.gives
        rounds = {one for one in self.may if letter and isinstance(one, int)}
        outside = set(tool.gives) - self.may - ({LETTER} if rounds else set())
        if outside := outside - set(tool.can_leave_out):
            return Answer(f"Not run: the person has not agreed to send you {_named(outside)}.",
                          failed=True)  # fmt: skip
        self.conversation.read |= (set(tool.gives) & self.may) | rounds
        try:
            return self.run(tool.name, call.given, self.may, self.stop)
        except Exception as exc:  # noqa: BLE001 - the call needs its answer, or nothing goes on
            return Answer(f"{tool.name} failed inside manuscript-guard ({type(exc).__name__}).",
                          failed=True)  # fmt: skip


def take_turn(conversation: Conversation, said: str | None, *, now: Agreement, agreed: str | None,
              run: Run, key: str | None = None, letters: Letters = (),
              tell: Tell = lambda _event: None, answered: Answered = lambda _model: None,
              stop: threading.Event | None = None,
              steps: int = STEPS, transport: StreamTransport | None = None,
              timeout: float = client.TIMEOUT_SECONDS) -> Ended:  # fmt: skip
    """Say `said`, or with None go on where the last turn ended, and tell what comes of it.

    `now` is what the conversation may send, worked out for this turn, and `agreed` the yes the
    person gave. Never raises for what a provider or a tool does; one turn at a time."""
    if not conversation._one_at_a_time.acquire(blocking=False):
        raise RuntimeError("this conversation has a turn under way")
    # What was read, and what waits, is looked at once no other turn can add to it.
    try:
        may = frozenset(now.kinds) | rounds_agreed(letters, now)
        if refused := _refused(conversation, now, agreed, may, key):
            return refused
        if not said.strip() if said is not None else not conversation.waits:
            raise ValueError("nothing was said that waits for an answer")
        stop = stop or threading.Event()
        return _turn(conversation, said, now, _Tools(conversation, may, run, stop), key,
                     tell, answered, stop, steps, transport or default_stream, timeout)  # fmt: skip
    finally:
        conversation._one_at_a_time.release()


def _turn(conversation: Conversation, said: str | None, now: Agreement, tools: _Tools,
          key: str | None, tell: Tell, answered: Answered, stop: threading.Event, steps: int,
          transport: StreamTransport, timeout: float) -> Ended:  # fmt: skip
    clean = WithoutKey(key)

    def told(words: str) -> None:
        conversation.hears(words)
        tell(Words(words))

    asking = Asking(now.model, conversation.shape, conversation.system, conversation.tools, told,
                    answered, stop, transport, timeout, (now.root, *now.folders), key)  # fmt: skip
    if said is not None:
        conversation.say(clean.out_of(said))
    return _steps(conversation, asking, tools, clean, tell, steps)


def _steps(conversation: Conversation, asking: Asking, tools: _Tools, clean: WithoutKey,
           tell: Tell, steps: int) -> Ended:  # fmt: skip
    ended = Ended(STEPS_TAKEN)
    for step in range(1, steps + 1):
        ended = replace(ended, steps=step)
        conversation.coming = ""
        try:
            reply = asking.once(conversation.history)
        except Stopped:
            return replace(ended, how=STOPPED)
        except Failed as failed:
            how = NO_TOOLS if failed.kind == NO_TOOLS else FAILED
            first = f"{no_tools(asking.model)} " if how == NO_TOOLS else ""
            return replace(ended, how=how, why=f"{first}{failed}", kind=failed.kind)
        reply = replace(reply, back=tuple(map(clean.out_of_all, reply.back)))
        tell(Counted(reply.sent, reply.received))
        ended = replace(ended, sent=_sum(ended.sent, reply.sent),
                        received=_sum(ended.received, reply.received))  # fmt: skip
        if reply.end != TOOLS:
            return _over(conversation, asking.model, reply, ended, clean)
        _use(conversation, reply, tools, clean, tell)
        if tools.stop.is_set():
            return replace(ended, how=STOPPED)
    return replace(ended, why=f"the model asked for tools {steps} times and has not answered yet")


def _use(conversation: Conversation, reply: Reply, tools: _Tools, clean: WithoutKey, tell: Tell
         ) -> None:  # fmt: skip
    """Run what a reply asks for, in its order, and keep the reply with an answer to each."""
    answered = []
    for call in reply.calls:
        call = Call(clean.out_of(call.id), clean.out_of(call.name), clean.out_of_all(call.given))
        tell(ToolAsked(call.id, call.name, call.given))
        answer = tools.answer(call)
        answer = replace(answer, text=clean.out_of(answer.text), shown=clean.out_of(answer.shown))
        tell(ToolAnswered(call.id, call.name, answer))
        answered.append((call, answer))
    conversation.keep(reply, answered)


def _over(conversation: Conversation, model: Model, reply: Reply, ended: Ended,
          clean: WithoutKey) -> Ended:  # fmt: skip
    """What becomes of a reply that asks for no tool. One that did not finish is kept as the words
    the person saw: the rest of it, a call half written for instance, is nothing to go on from."""
    who, said = model.reader, client.scrub(clean.out_of(reply.said), None)
    if reply.end == ANSWERED and conversation.coming.strip():
        conversation.keep(reply)
        return replace(ended, how=ANSWERED)
    if reply.end == ANSWERED:
        return replace(ended, how=FAILED, why=f"{who} answered with no words", kind="empty")
    if reply.end == CUT_SHORT:
        conversation.close(_CUT)
        return replace(ended, how=CUT_SHORT, why=f"{who} reached the limit of a reply ({said})")
    if reply.end == DECLINED:
        conversation.close(_DECLINED)
        return replace(ended, how=DECLINED, why=f"{who} declined to answer ({said})")
    return replace(ended, how=FAILED, why=f"{who} did not finish its answer (it stopped with "
                                          f"{said!r})", kind="incomplete")  # fmt: skip


def _sum(so_far: int | None, more: int | None) -> int | None:
    return so_far if more is None else (so_far or 0) + more


__all__ = [
    "STEPS",
    "Conversation",
    "Counted",
    "Ended",
    "ToolAnswered",
    "ToolAsked",
    "Words",
    "rounds_agreed",
    "shape_of",
    "take_turn",
]
