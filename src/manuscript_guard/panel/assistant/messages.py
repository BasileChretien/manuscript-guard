"""Anthropic's Messages API, with tools, streamed.

Its current models check that nothing before their thinking has changed: the instructions, the
tools and every earlier message have to come back as they were, signatures and all, or the request
is refused. So a reply is kept block by block and goes back whole.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from manuscript_guard.panel.assistant.shape import (
    ANSWERED,
    CUT_SHORT,
    DECLINED,
    TOOLS,
    Answer,
    Call,
    NotAsDocumented,
    ProviderSaid,
    Reply,
    Tool,
    count,
    error_said,
    given,
    named,
    text,
)
from manuscript_guard.panel.providers import Model

#: The API requires a cap. The thinking a model does before it answers counts in it.
MAX_TOKENS = 16_000
_ENDS = {
    "end_turn": ANSWERED,
    "stop_sequence": ANSWERED,
    "tool_use": TOOLS,
    "max_tokens": CUT_SHORT,
    "model_context_window_exceeded": CUT_SHORT,
    "refusal": DECLINED,
}
#: The field of a block that each kind of piece adds to.
_ADDS = {"text_delta": "text", "thinking_delta": "thinking", "signature_delta": "signature"}
_SENT = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")


class MessagesReader:
    def __init__(self) -> None:
        self._blocks: dict[int, dict[str, Any]] = {}
        self._written: dict[int, list[str]] = {}
        self._stop = ""
        self._over = False
        self._usage: dict[str, Any] = {}

    def take(self, event: dict[str, Any]) -> str:
        kind = event.get("type")
        if kind == "error":
            error = event.get("error")
            busy = isinstance(error, dict) and error.get("type") in (
                "overloaded_error", "rate_limit_error")  # fmt: skip
            raise ProviderSaid(error_said(error), busy=busy)
        if kind == "message_start":
            message = event.get("message")
            self._count(message.get("usage") if isinstance(message, dict) else None)
        elif kind == "message_delta":
            delta = event.get("delta")
            self._stop = text(delta.get("stop_reason")) if isinstance(delta, dict) else self._stop
            self._count(event.get("usage"))
        elif kind == "message_stop":
            self._over = True
        elif kind == "content_block_start":
            at, block = event.get("index"), event.get("content_block")
            if not isinstance(at, int) or not isinstance(block, dict):
                raise NotAsDocumented("a content block has no place or is no object")
            self._blocks[at] = dict(block)
            return text(block.get("text")) if block.get("type") == "text" else ""
        elif kind == "content_block_delta":
            return self._add(event.get("index"), event.get("delta"))
        return ""

    def _count(self, usage: object) -> None:
        # The counts of a later event are of the whole reply, and take the place of the first.
        if isinstance(usage, dict):
            self._usage.update({name: n for name, n in usage.items() if n is not None})

    def _add(self, at: object, delta: object) -> str:
        if not isinstance(at, int) or at not in self._blocks or not isinstance(delta, dict):
            raise NotAsDocumented("a piece belongs to no content block")
        kind = delta.get("type")
        if kind == "input_json_delta":
            self._written.setdefault(at, []).append(text(delta.get("partial_json")))
        field = _ADDS.get(kind) if isinstance(kind, str) else None
        if field is None:
            return ""
        block, piece = self._blocks[at], text(delta.get(field))
        block[field] = text(block.get(field)) + piece
        return piece if field == "text" else ""

    def reply(self) -> Reply:
        if not self._over or not self._stop:
            raise NotAsDocumented("it ended without saying why")
        calls, blocks = [], []
        for at in sorted(self._blocks):
            block = self._blocks[at]
            if block.get("type") == "tool_use":
                asked = given("".join(self._written.get(at, [])))
                calls.append(Call(text(block.get("id")), text(block.get("name")), asked))
                block = {**block, "name": named(text(block.get("name"))),
                         "input": asked or block.get("input") or {}}  # fmt: skip
            # The API refuses a text block with no text in it, or a blank one.
            if block.get("type") != "text" or text(block.get("text")).strip():
                blocks.append(block)
        end = _ENDS.get(self._stop)
        if end == ANSWERED and calls:
            raise NotAsDocumented("it asks for a tool, and says that it is done")
        if end == TOOLS and not calls:
            raise NotAsDocumented("it says that it asks for a tool, and asks for none")
        back = ({"role": "assistant", "content": blocks},) if blocks else ()
        return Reply(end, self._stop, tuple(calls), back, count(self._usage, *_SENT),
                     count(self._usage, "output_tokens"))  # fmt: skip


class Messages:
    path = "/messages"

    def body(self, model: Model, system: str, tools: Sequence[Tool],
             history: Sequence[dict[str, Any]]) -> dict[str, Any]:  # fmt: skip
        body: dict[str, Any] = {
            "model": model.name,
            "max_tokens": MAX_TOKENS,
            "system": system,
            "messages": list(history),
            "stream": True,
        }
        if tools:
            body["tools"] = [{"name": tool.name, "description": tool.description,
                              "input_schema": dict(tool.schema)} for tool in tools]  # fmt: skip
        if model.provider.builtin:
            # Each step sends the conversation again, the paper with it: what was sent before is
            # then read from the provider's cache, at a tenth of the price.
            body["cache_control"] = {"type": "ephemeral"}
        return body

    def reader(self) -> MessagesReader:
        return MessagesReader()

    def person(self, said: str) -> dict[str, Any]:
        return {"role": "user", "content": said}

    def answers(self, answered: Sequence[tuple[Call, Answer]]) -> list[dict[str, Any]]:
        return [{"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": call.id, "content": answer.text,
             **({"is_error": True} if answer.failed else {})}
            for call, answer in answered]}]  # fmt: skip

    def closing(self, said: str) -> dict[str, Any]:
        return {"role": "assistant", "content": said}


__all__ = ["MAX_TOKENS", "Messages", "MessagesReader"]
