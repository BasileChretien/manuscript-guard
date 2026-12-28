"""OpenAI's Responses API, with tools, streamed.

OpenAI's current models take tools only here, or in the chat API with their reasoning switched off
(its function-calling guide, read 2026-12-28), and every model of its is served here. The review
panel uses no tool and stays with the chat API.

`store` is false: OpenAI would otherwise keep each answer for 30 days, to be asked for again. The
reasoning then comes encrypted with the answer, and goes back with it.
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

_CUT = {"max_output_tokens": CUT_SHORT, "content_filter": DECLINED}


class ResponsesReader:
    def __init__(self) -> None:
        self._items: dict[int, dict[str, Any]] = {}
        self._ended: dict[str, Any] | None = None

    def take(self, event: dict[str, Any]) -> str:
        kind = text(event.get("type"))
        if kind == "error":
            raise ProviderSaid(error_said(event.get("error") or event))
        if kind == "response.output_text.delta":
            return text(event.get("delta"))
        if kind == "response.output_item.done" and isinstance(event.get("item"), dict):
            at = event.get("output_index")
            self._items[at if isinstance(at, int) else len(self._items)] = event["item"]
        if kind in ("response.completed", "response.incomplete", "response.failed"):
            ended = event.get("response")
            if not isinstance(ended, dict):
                raise NotAsDocumented(f"{kind} holds no response")
            if kind == "response.failed":
                raise ProviderSaid(error_said(ended.get("error")))
            self._ended = ended
        return ""

    def reply(self) -> Reply:
        if self._ended is None:
            raise NotAsDocumented("it ended without saying why")
        whole = self._ended.get("output")
        items = [one for one in whole if isinstance(one, dict)] if isinstance(whole, list) else []
        items = items or [self._items[at] for at in sorted(self._items)]
        calls = tuple(
            Call(text(one.get("call_id")), text(one.get("name")), given(text(one.get("arguments"))))
            for one in items if one.get("type") == "function_call"
        )  # fmt: skip
        details = self._ended.get("incomplete_details")
        cut = text(details.get("reason")) if isinstance(details, dict) else ""
        parts = [part for one in items if isinstance(one.get("content"), list)
                 for part in one["content"] if isinstance(part, dict)]  # fmt: skip
        refusal = " ".join(text(part.get("refusal")) for part in parts).strip()
        if refusal:
            end: str | None = DECLINED
        elif cut or self._ended.get("status") == "incomplete":
            end = _CUT.get(cut)
        else:
            end = TOOLS if calls else ANSWERED
        usage = self._ended.get("usage")
        return Reply(end, refusal or cut or text(self._ended.get("status")), calls,
                     tuple(map(_readable, items)), count(usage, "input_tokens"),
                     count(usage, "output_tokens"))  # fmt: skip


def _readable(item: dict[str, Any]) -> dict[str, Any]:
    """An item as it goes back: as it came, unless it names a tool as no provider takes it, or
    what it gives it is no JSON object, which the next request would be refused for."""
    if item.get("type") != "function_call":
        return item
    written = text(item.get("arguments"))
    return {**item, "name": named(text(item.get("name"))),
            "arguments": written if given(written) else "{}"}  # fmt: skip


class Responses:
    path = "/responses"

    def body(self, model: Model, system: str, tools: Sequence[Tool],
             history: Sequence[dict[str, Any]]) -> dict[str, Any]:  # fmt: skip
        body: dict[str, Any] = {
            "model": model.name,
            "instructions": system,
            "input": list(history),
            "store": False,
            "stream": True,
        }
        if tools:
            # Not strict, which would refuse a schema with a field that may be left out.
            body["tools"] = [{"type": "function", "name": tool.name, "strict": False,
                              "description": tool.description, "parameters": dict(tool.schema)}
                             for tool in tools]  # fmt: skip
        return body

    def reader(self) -> ResponsesReader:
        return ResponsesReader()

    def person(self, said: str) -> dict[str, Any]:
        return {"role": "user", "content": said}

    def answers(self, answered: Sequence[tuple[Call, Answer]]) -> list[dict[str, Any]]:
        return [{"type": "function_call_output", "call_id": call.id,
                 "output": f"Error: {answer.text}" if answer.failed else answer.text}
                for call, answer in answered]  # fmt: skip

    def closing(self, said: str) -> dict[str, Any]:
        return {"role": "assistant", "content": said}


__all__ = ["Responses", "ResponsesReader"]
