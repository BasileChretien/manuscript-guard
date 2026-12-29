"""A model that answers as its provider documents, for the tests of the app's assistant.

`Says` is a reply, and `SPEAKS` writes it as each of the three APIs streams it. `StandIn` is the
provider: it gives the next reply to each request, keeps what it was asked, and holds each request
to what the provider's own pages say it refuses (read 2026-12-28), so that every test of a turn is
also one of what the turn leaves behind.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from typing import Any

from manuscript_guard.panel.assistant.shape import NAME
from manuscript_guard.panel.assistant.streaming import Stream
from manuscript_guard.panel.client import HttpRequest

#: A provider that speaks each of the three shapes.
SHAPES = {"chat": "mistral", "responses": "openai", "messages": "anthropic"}
KEY = "sk-test-0Q9zX7mVbR4tLkW2pN8sYcJ6"


@dataclass(frozen=True)
class Says:
    """One reply: its words, in the pieces they come in, and the tools it asks for, each with what
    it gives it, or the text it wrote where that is no JSON."""

    words: Sequence[str] = ()
    calls: Sequence[tuple[str, Any]] = ()
    #: `cut-short` or `declined`, where the reply is neither an answer nor a call.
    end: str = ""
    sent: int = 100
    received: int = 20
    #: The model that answers, as the provider names it, where it does.
    model: str = ""

    @property
    def by(self) -> dict[str, str]:
        return {"model": self.model} if self.model else {}


def _written(given: Any) -> str:
    return given if isinstance(given, str) else json.dumps(given)


def _halves(text: str) -> tuple[str, str]:
    return text[: len(text) // 2], text[len(text) // 2 :]


def chat(says: Says, number: int) -> Iterator[Any]:
    def chunk(delta: dict[str, Any], finish: str | None = None, **more: Any) -> dict[str, Any]:
        return {"id": f"cmpl-{number}", "object": "chat.completion.chunk",
                "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
                **says.by, **more}  # fmt: skip

    yield chunk({"role": "assistant", "content": ""})
    for piece in says.words:
        yield chunk({"content": piece})
    for at, (name, given) in enumerate(says.calls):
        first, second = _halves(_written(given))
        yield chunk({"tool_calls": [{
            "index": at, "id": f"c{number:04d}{at:04d}", "type": "function",
            "function": {"name": name, "arguments": first}}]})  # fmt: skip
        yield chunk({"tool_calls": [{"index": at, "function": {"arguments": second}}]})
    ends = {"cut-short": "length", "declined": "content_filter"}
    finish = ends.get(says.end) or ("tool_calls" if says.calls else "stop")
    yield chunk({}, finish, usage={"prompt_tokens": says.sent, "completion_tokens": says.received})
    yield "[DONE]"


def responses(says: Says, number: int) -> Iterator[Any]:
    output: list[dict[str, Any]] = [
        {"id": f"rs_{number}", "type": "reasoning", "summary": [], "encrypted_content": "gAAA=="}
    ]
    yield {"type": "response.created", "response": {"id": f"resp_{number}", "output": [],
                                                   **says.by}}  # fmt: skip
    if says.words:
        part = {"type": "output_text", "text": "".join(says.words), "annotations": []}
        output.append({"id": f"msg_{number}", "type": "message", "role": "assistant",
                       "status": "completed", "content": [part]})  # fmt: skip
        for piece in says.words:
            yield {"type": "response.output_text.delta", "output_index": 1, "delta": piece}
    for at, (name, given) in enumerate(says.calls):
        item = {"id": f"fc_{number}_{at}", "type": "function_call", "status": "completed",
                "call_id": f"call_{number}_{at}", "name": name,
                "arguments": _written(given)}  # fmt: skip
        yield {"type": "response.function_call_arguments.delta", "output_index": len(output),
               "delta": item["arguments"]}  # fmt: skip
        yield {"type": "response.output_item.done", "output_index": len(output), "item": item}
        output.append(item)
    response: dict[str, Any] = {"id": f"resp_{number}", "status": "completed", "output": output,
                                **says.by,
                                "usage": {"input_tokens": says.sent,
                                          "output_tokens": says.received}}  # fmt: skip
    if says.end == "cut-short":
        response |= {"status": "incomplete", "incomplete_details": {"reason": "max_output_tokens"}}
    if says.end == "declined":
        response |= {"status": "incomplete", "incomplete_details": {"reason": "content_filter"}}
    yield {"type": f"response.{response['status']}", "response": response}


def messages(says: Says, number: int) -> Iterator[Any]:
    yield {"type": "message_start", "message": {
        "id": f"msg_{number}", "role": "assistant", "content": [], **says.by,
        "usage": {"input_tokens": says.sent - 40, "cache_read_input_tokens": 30,
                  "cache_creation_input_tokens": 10, "output_tokens": 1}}}  # fmt: skip
    yield {"type": "ping"}
    blocks = [({"type": "thinking", "thinking": "", "signature": ""},
               [{"type": "signature_delta", "signature": f"EqQ{number}"}])]  # fmt: skip
    if says.words:
        blocks.append(({"type": "text", "text": ""},
                       [{"type": "text_delta", "text": piece} for piece in says.words]))
    for at, (name, given) in enumerate(says.calls):
        blocks.append(({"type": "tool_use", "id": f"toolu_{number}_{at}", "name": name,
                        "input": {}},
                       [{"type": "input_json_delta", "partial_json": piece}
                        for piece in ("", *_halves(_written(given)))]))  # fmt: skip
    for at, (block, pieces) in enumerate(blocks):
        yield {"type": "content_block_start", "index": at, "content_block": block}
        for piece in pieces:
            yield {"type": "content_block_delta", "index": at, "delta": piece}
        yield {"type": "content_block_stop", "index": at}
    ends = {"cut-short": "max_tokens", "declined": "refusal"}
    stop = ends.get(says.end) or ("tool_use" if says.calls else "end_turn")
    yield {"type": "message_delta", "delta": {"stop_reason": stop},
           "usage": {"output_tokens": says.received}}  # fmt: skip
    yield {"type": "message_stop"}


SPEAKS: dict[str, Callable[[Says, int], Iterator[Any]]] = {
    "chat": chat,
    "responses": responses,
    "messages": messages,
}


def as_sent(events: Iterator[Any]) -> Iterator[bytes]:
    """The bytes of a server's stream."""
    for event in events:
        name = f"event: {event['type']}\n" if isinstance(event, dict) and "type" in event else ""
        data = event if isinstance(event, str) else json.dumps(event)
        yield f"{name}data: {data}\n\n".encode()


def streamed(events: Iterator[Any]) -> Stream:
    return Stream(200, {"Content-Type": "text/event-stream; charset=utf-8"}, as_sent(events))


def status(number: int, body: Any = None, **headers: str) -> Stream:
    """An answer that is an error, or one that is not streamed."""
    return Stream(number, {"Content-Type": "application/json", **headers},
                  iter([json.dumps(body or {}).encode()]))  # fmt: skip


# ------------------------------------------------------------------ what a provider refuses


def strictly(text: str | bytes) -> Any:
    """JSON as a provider reads it: Python takes NaN and Infinity too, which are none."""
    def none(constant: str) -> None:
        raise ValueError(f"{constant} is no JSON")

    return json.loads(text, parse_constant=none)


def _call_refused(name: str, arguments: str) -> str | None:
    if not NAME.fullmatch(name):
        return f"{name!r} is no tool's name"
    try:
        given = strictly(arguments)
        # Half a character, written as an escape, is refused too.
        json.dumps(given, ensure_ascii=False).encode()
    except ValueError as why:
        return f"arguments that are no JSON ({why})"
    return None if isinstance(given, dict) else "arguments that are no object"


def _chat_refuses(body: dict[str, Any]) -> str | None:
    waiting: list[str] = []
    before = "system"
    if body["messages"][0]["role"] != "system":
        return "the instructions do not come first"
    for message in body["messages"][1:]:
        role = message["role"]
        if role == "tool":
            if message["tool_call_id"] not in waiting:
                return "an answer to no call"
            waiting.remove(message["tool_call_id"])
        elif waiting:
            return "a call without its answer"
        elif role == "user" and before not in ("system", "assistant"):
            return f"a message of the person's after {before}"
        elif role == "assistant":
            calls = message.get("tool_calls", [])
            if before not in ("user", "tool") or not (message.get("content") or calls):
                return "an assistant's message out of place, or with nothing in it"
            waiting = [call["id"] for call in calls]
            if len({*waiting}) < len(waiting) or "" in waiting:
                return "two calls with one id, or one with none"
            for call in calls:
                if why := _call_refused(**call["function"]):
                    return why
        before = role
    return "a call without its answer" if waiting or before not in ("user", "tool") else None


def _responses_refuses(body: dict[str, Any]) -> str | None:
    waiting: list[str] = []
    last = ""
    for item in body["input"]:
        kind = item.get("type", item.get("role"))
        if kind == "function_call":
            waiting.append(item["call_id"])
            if why := _call_refused(item["name"], item["arguments"]):
                return why
        elif kind == "function_call_output":
            if item["call_id"] not in waiting:
                return "an answer to no call"
            waiting.remove(item["call_id"])
        elif waiting:
            return "a call without its answer"
        last = kind
    return "it does not end in something to answer" if waiting or last not in (
        "user", "function_call_output") else None  # fmt: skip


def _messages_refuses(body: dict[str, Any]) -> str | None:
    waiting: list[str] = []
    before = "assistant"
    for message in body["messages"]:
        role, content = message["role"], message["content"]
        if role == before:
            return f"two messages of {role}'s in a row"
        blocks = [{"type": "text", "text": content}] if isinstance(content, str) else content
        if not blocks or any(b["type"] == "text" and not b["text"].strip() for b in blocks):
            return "a message with nothing in it"
        answered = [b["tool_use_id"] for b in blocks if b["type"] == "tool_result"]
        if sorted(answered) != sorted(waiting):
            return "tool_use ids were found without tool_result blocks immediately after"
        waiting = [b["id"] for b in blocks if b["type"] == "tool_use"]
        for block in (b for b in blocks if b["type"] == "tool_use"):
            if why := _call_refused(block["name"], json.dumps(block["input"])):
                return why
        before = role
    return "it does not end with the person's" if before != "user" else None


REFUSES = {"chat": _chat_refuses, "responses": _responses_refuses, "messages": _messages_refuses}
_SAID = {"chat": "messages", "responses": "input", "messages": "messages"}


@dataclass
class StandIn:
    """The provider: the transport of a turn. A reply is a `Says`, the events of one, a `Stream`,
    an exception, or a function of the request and the stop that gives one of these."""

    speaks: str
    replies: list[Any]
    asked: list[HttpRequest] = field(default_factory=list)

    @property
    def bodies(self) -> list[dict[str, Any]]:
        return [strictly(request.body) for request in self.asked]

    def __call__(self, request: HttpRequest, timeout: float, stop: Any) -> Stream:
        before = self.bodies[-1] if self.asked else None
        self.asked.append(request)
        now = self.bodies[-1]
        why = REFUSES[self.speaks](now)
        assert why is None, f"the provider would refuse this: {why}\n{json.dumps(now, indent=1)}"
        if before is not None:
            self._only_adds(before, now)
        reply = self.replies.pop(0)
        if callable(reply) and not isinstance(reply, Stream):
            reply = reply(request, stop)
        if isinstance(reply, BaseException):
            raise reply
        if isinstance(reply, Says):
            reply = SPEAKS[self.speaks](reply, len(self.asked))
        return reply if isinstance(reply, Stream) else streamed(reply)

    def _only_adds(self, before: dict[str, Any], now: dict[str, Any]) -> None:
        """A provider that signs its model's reasoning refuses a conversation in which anything
        before it changed."""
        name = _SAID[self.speaks]
        assert now[name][: len(before[name])] == before[name], "what was sent before changed"
        same = {k: v for k, v in now.items() if k not in (name, "model")}
        assert same == {k: v for k, v in before.items() if k not in (name, "model")}
