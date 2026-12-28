"""The chat API that OpenAI defined, with tools, streamed: what most providers and Ollama speak.

The providers agree on the request and differ in what comes back. Each difference read here is one
that a provider's own pages document (read 2026-12-28): Mistral sends a reply's text as typed parts;
Ollama sends a whole call at once, and may give it no id; Moonshot puts the count of tokens beside
the choice; OpenRouter ends an answer with an error inside the stream. DeepSeek, Moonshot, Gemini
and OpenRouter each add a field that has to come back with the message, or the next request is
refused.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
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
    text,
)
from manuscript_guard.panel.providers import Model

#: The built-in providers that document `stream_options`, and count nothing in a stream without it.
#: The others count unasked, and one the author adds may refuse a field it does not know.
_COUNTS_WHEN_ASKED = frozenset({"moonshot", "kimi", "moonshot-cn", "deepseek", "gemini", "ollama"})
_ENDS = {
    "stop": ANSWERED,
    "tool_calls": TOOLS,
    "length": CUT_SHORT,
    "model_length": CUT_SHORT,
    "content_filter": DECLINED,
}
#: Reasoning that comes as pieces of one text, and goes back beside the message.
_REASONING = ("reasoning_content", "reasoning")
_DETAILS = "reasoning_details"
#: What a piece of a call or of its function holds that is read here. All else goes back as it came.
_OF_A_CALL = frozenset({"index", "id", "type", "function"})


class _Asked:
    """A call as its pieces come."""

    def __init__(self, at: object) -> None:
        self.at = at
        self.id = ""
        self.name = ""
        self.written: list[str] = []
        self.more: dict[str, Any] = {}

    def take(self, piece: dict[str, Any]) -> None:
        function = piece.get("function")
        function = function if isinstance(function, dict) else {}
        self.id = self.id or text(piece.get("id"))
        self.name = self.name or text(function.get("name"))
        written = function.get("arguments")
        # The API says a text of JSON. A server that sends the object means the same.
        self.written.append(json.dumps(written) if isinstance(written, dict) else text(written))
        self.more.update({k: v for k, v in piece.items() if k not in _OF_A_CALL})


class ChatReader:
    def __init__(self, named: Callable[[str], str]) -> None:
        self._named = named
        self._words: list[str] = []
        self._had_content = False
        self._refusal: list[str] = []
        self._reasoning: dict[str, list[str]] = {}
        self._details: list[dict[str, Any]] = []
        self._calls: list[_Asked] = []
        self._finish = ""
        self._usage: object = None

    def take(self, event: dict[str, Any]) -> str:
        if event.get("error"):
            raise ProviderSaid(error_said(event["error"]))
        choices = event.get("choices")
        choice = choices[0] if isinstance(choices, list) and choices else {}
        if not isinstance(choice, dict):
            raise NotAsDocumented("choices[0] is no object")
        self._usage = event.get("usage") or choice.get("usage") or self._usage
        self._finish = text(choice.get("finish_reason")) or self._finish
        # A server that does not stream answers with the whole message.
        delta = choice.get("delta") or choice.get("message") or {}
        if not isinstance(delta, dict):
            raise NotAsDocumented("choices[0].delta is no object")
        for name in _REASONING:
            if isinstance(delta.get(name), str):
                self._reasoning.setdefault(name, []).append(delta[name])
        for piece in _objects(delta.get(_DETAILS)):
            self._detail(piece)
        for piece in _objects(delta.get("tool_calls")):
            self._call_of(piece).take(piece)
        self._refusal.append(text(delta.get("refusal")))
        content = delta.get("content")
        self._had_content = self._had_content or content is not None
        words = content if isinstance(content, str) else "".join(
            text(part.get("text")) for part in _objects(content) if part.get("type") == "text")
        self._words.append(words)
        return words

    def _call_of(self, piece: dict[str, Any]) -> _Asked:
        """The call a piece belongs to: the last at its index, unless it comes with another id,
        or names a tool again with no id to say that it is the same."""
        at, given_id, function = piece.get("index"), text(piece.get("id")), piece.get("function")
        name = text(function.get("name")) if isinstance(function, dict) else ""
        found = [one for one in self._calls if one.at == at] if at is not None else self._calls
        if found:
            last = found[-1]
            same = last.id == given_id if last.id and given_id else not (last.name and name)
            if same:
                return last
        self._calls.append(_Asked(at))
        return self._calls[-1]

    def _detail(self, piece: dict[str, Any]) -> None:
        """OpenRouter's reasoning comes as pieces of its parts, which go back joined."""
        of = (piece.get("index"), piece.get("type"))
        same = [one for one in self._details
                if of[0] is not None and (one.get("index"), one.get("type")) == of]  # fmt: skip
        if not same:
            self._details.append(dict(piece))
            return
        for name, value in piece.items():
            if name in ("text", "summary", "data"):
                same[-1][name] = text(same[-1].get(name)) + text(value)
            elif value is not None:
                same[-1][name] = value

    def reply(self) -> Reply:
        if not self._finish:
            raise NotAsDocumented("it ended without saying why")
        end = _ENDS.get(self._finish)
        refusal = "".join(self._refusal).strip()
        # Some servers say `stop` of a reply that asks for tools.
        if end == ANSWERED and self._calls:
            end = TOOLS
        if end == TOOLS and not self._calls:
            raise NotAsDocumented("it says that it asks for a tool, and asks for none")
        if refusal:
            end = DECLINED
        calls = tuple(Call(self._named(one.id), one.name, given("".join(one.written)))
                      for one in self._calls)  # fmt: skip
        return Reply(end, refusal or self._finish, calls, (self._back(calls),),
                     count(self._usage, "prompt_tokens"),
                     count(self._usage, "completion_tokens"))  # fmt: skip

    def _back(self, calls: Sequence[Call]) -> dict[str, Any]:
        words = "".join(self._words)
        message: dict[str, Any] = {"role": "assistant",
                                   "content": words if self._had_content or not calls else None}
        message.update({name: "".join(pieces) for name, pieces in self._reasoning.items()})
        if self._details:
            message[_DETAILS] = self._details
        if calls:
            message["tool_calls"] = [
                {**asked.more, "id": call.id, "type": "function",
                 "function": {"name": call.name,
                              "arguments": "{}" if call.given is None else
                              "".join(asked.written) or "{}"}}
                for asked, call in zip(self._calls, calls, strict=True)
            ]  # fmt: skip
        return message


def _objects(value: object) -> list[dict[str, Any]]:
    return [one for one in value if isinstance(one, dict)] if isinstance(value, list) else []


class Chat:
    path = "/chat/completions"

    def __init__(self) -> None:
        self._ids: set[str] = set()

    def _named(self, given_id: str) -> str:
        """The id a call is answered by: the provider's own, or where it gave none, or one that
        there is already, one of nine letters and digits, which is what Mistral takes."""
        count_of = len(self._ids)
        while not given_id or given_id in self._ids:
            given_id, count_of = f"call{count_of:05d}", count_of + 1
        self._ids.add(given_id)
        return given_id

    def body(self, model: Model, system: str, tools: Sequence[Tool],
             history: Sequence[dict[str, Any]]) -> dict[str, Any]:  # fmt: skip
        provider = model.provider
        body: dict[str, Any] = {
            "model": model.name,
            "messages": [{"role": "system", "content": system}, *history],
            "stream": True,
        }
        if tools:
            body["tools"] = [
                {"type": "function", "function": {
                    "name": tool.name, "description": tool.description,
                    "parameters": dict(tool.schema)}}
                for tool in tools
            ]  # fmt: skip
        if provider.builtin and provider.name in _COUNTS_WHEN_ASKED:
            body["stream_options"] = {"include_usage": True}
        if tools and provider.builtin and provider.name == "openrouter":
            # Without it a model that cannot use tools is asked all the same, and answers as if it
            # had been given none.
            body["provider"] = {"require_parameters": True}
        return body

    def reader(self) -> ChatReader:
        return ChatReader(self._named)

    def person(self, said: str) -> dict[str, Any]:
        return {"role": "user", "content": said}

    def answers(self, answered: Sequence[tuple[Call, Answer]]) -> list[dict[str, Any]]:
        # The shape has no field that says a tool failed.
        return [{"role": "tool", "tool_call_id": call.id,
                 "content": f"Error: {answer.text}" if answer.failed else answer.text}
                for call, answer in answered]  # fmt: skip

    def closing(self, said: str) -> dict[str, Any]:
        return {"role": "assistant", "content": said}


__all__ = ["Chat", "ChatReader"]
