"""The one HTTP client: a request in the provider's shape, and its answer read back.

Two shapes cover every provider. Most speak the chat API OpenAI defined
(`POST <base>/chat/completions`, `Authorization: Bearer`); Anthropic speaks its own
(`POST <base>/messages`, `x-api-key`). Built on `urllib`, so the package gains no dependency.

What this module is careful about:

* **The key** goes into one header and nowhere else. It is not in the body, so the body can
  be printed by the dry run and digested into the record. Every message built from something
  a provider said is scrubbed of it, and a rejected key gets a message of our own, because a
  provider's message for a bad key can quote part of it.
* **Redirects are not followed.** One would carry the key and the manuscript to a host the
  author never agreed to.
* **Nothing is asked twice without a reason.** A rate limit or an overloaded server is
  retried, because no reply was produced. A timeout is not: the provider may have run the
  request and billed for it.
* **Only a finished reply is a reply.** One cut short by a token limit, refused, or stopped
  for any reason other than having finished is a failure, even when its text happens to
  parse.

The transport is an argument, so the tests answer from a list and never open a connection.
"""

from __future__ import annotations

import http.client
import json
import math
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from manuscript_guard import __version__, confidential
from manuscript_guard.panel.providers import (
    ANTHROPIC,
    LOOPBACK,
    OPENAI,
    Model,
    Provider,
    in_context_window,
    of_ollama,
    usable_key,
)
from manuscript_guard.panel.reply import SCHEMA, sent_schema

ANTHROPIC_VERSION = "2023-06-01"
#: Anthropic's API requires a cap. This one leaves room for a long review and is within what
#: its current models allow; `review.max_output_tokens` in paper.yaml replaces it.
ANTHROPIC_DEFAULT_MAX_TOKENS = 8192

#: A review of a whole manuscript by a model that reasons first can take minutes.
TIMEOUT_SECONDS = 600
RETRIES = 2
DEFAULT_WAIT_SECONDS = 10.0
MAX_WAIT_SECONDS = 60.0
#: No rate limit is worth waiting on for longer; the author can run the command again.
BUSY = frozenset({429, 503, 529})
MAX_BYTES = 8 * 1024 * 1024
SHOWN = 300
#: As few characters of a key in a row as are taken out of anything printed. A
#: provider's message for a bad key can quote its first and last few.
KEY_PART = 4


@dataclass(frozen=True)
class HttpRequest:
    url: str
    #: Holds the key, so it is left out of the request's printed form.
    headers: dict[str, str] = field(repr=False)
    body: bytes = field(repr=False, default=b"")
    method: str = "POST"


@dataclass(frozen=True)
class HttpResponse:
    status: int
    headers: dict[str, str]
    body: bytes


Transport = Callable[[HttpRequest, float], HttpResponse]


class TransportError(Exception):
    """No answer came back: `kind` is "timeout" or "network"."""

    def __init__(self, kind: str, message: str) -> None:
        super().__init__(message)
        self.kind = kind


class CallFailed(Exception):
    """One call produced nothing that can be filed.

    `kind` says why, in a word a caller can branch on. `text` is what the model did write,
    where it wrote anything, so the author can read a reply that was refused. `usage` is the
    provider's count of the tokens it used, and `reasoning` the length in characters of any
    reasoning the API returned beside the reply, where a reply came back: they say where a
    reply stopped (Drug_Japan D45).
    """

    def __init__(
        self,
        kind: str,
        message: str,
        text: str = "",
        *,
        usage: dict[str, int] | None = None,
        reasoning: int | None = None,
    ) -> None:
        super().__init__(message)
        self.kind = kind
        self.text = text
        self.usage = usage or {}
        self.reasoning = reasoning


@dataclass(frozen=True)
class Reply:
    text: str
    #: The provider's identifier for this response, where it gives one.
    response_id: str | None
    #: The model as the provider names it, which may be more exact than what was asked for.
    model: str | None
    finish: str
    input_tokens: int | None
    output_tokens: int | None


# ------------------------------------------------------------------------------ the request


def build_body(
    model: Model,
    system: str,
    user: str,
    *,
    max_output_tokens: int | None = None,
    reply: tuple[str, dict] | None = None,
    reasons: bool = True,
) -> bytes:
    """The request body, as the bytes that are sent. It never holds the key.

    Nothing is set that the author did not ask for: no temperature, which some models
    refuse, and no streaming. A provider whose API takes a JSON schema is sent the one the
    reply is validated against, less its `$schema` and `$id` annotations and not strict, for
    its server to hold the reply to (Drug_Japan D43); one that takes only JSON mode is asked
    for a JSON object. Either way the reply is
    validated when it comes back, and refused if it does not fit.

    `reply` is the name and the schema of another answer than a review's. Without `reasons`, a
    model of Ollama's is asked to answer at once: one that reasons filled its context window
    and answered nothing (R11). Another provider's has no such switch they all take.
    """
    provider = model.provider
    named, schema = reply if reply is not None else (SCHEMA, sent_schema())
    if provider.api == ANTHROPIC:
        body: dict = {
            "model": model.name,
            "max_tokens": max_output_tokens or ANTHROPIC_DEFAULT_MAX_TOKENS,
            "system": system,
            "messages": [{"role": "user", "content": user}],
        }
    else:
        body = {
            "model": model.name,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        if provider.json_schema:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": named, "schema": schema, "strict": False},
            }
        elif provider.json_mode:
            body["response_format"] = {"type": "json_object"}
        if max_output_tokens and provider.max_tokens_field:
            body[provider.max_tokens_field] = max_output_tokens
        if not reasons and of_ollama(model):
            body["reasoning_effort"] = "none"
    return json.dumps(body, ensure_ascii=False, indent=2).encode("utf-8")


def endpoint(model: Model) -> str:
    path = "/messages" if model.provider.api == ANTHROPIC else "/chat/completions"
    return model.provider.base_url + path


def headers_for(provider: Provider, key: str | None) -> dict[str, str]:
    """The headers of a request to a provider, the key in the one that its API takes it in."""
    headers = {
        "Content-Type": "application/json",
        "User-Agent": f"manuscript-guard/{__version__}",
    }
    if provider.api == ANTHROPIC:
        headers["anthropic-version"] = ANTHROPIC_VERSION
        if key:
            headers["x-api-key"] = key
    elif key:
        headers["Authorization"] = f"Bearer {key}"
    return headers


def build_request(model: Model, body: bytes, *, key: str | None) -> HttpRequest:
    return HttpRequest(endpoint(model), headers_for(model.provider, key), body)


# ---------------------------------------------------------------------------- the transport


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse every redirect, so the 3xx comes back as the answer."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ARG002
        return None


def _timed_out(exc: BaseException) -> bool:
    reason = getattr(exc, "reason", exc)
    return isinstance(reason, TimeoutError) or "timed out" in str(reason)


def opener_for(
    url: str, *handlers: urllib.request.BaseHandler
) -> urllib.request.OpenerDirector:
    """What opens `url`, with `handlers` for the connection, where a caller has its own.

    A request to this machine goes to this machine: the proxy that `http_proxy` names in
    the environment is not used for it. With one set, as on many institutional networks,
    urllib handed a request for `http://localhost` to the proxy, body and all, while the
    author had been told that nothing leaves the machine.
    """
    direct = [urllib.request.ProxyHandler({})] if urlsplit(url).hostname in LOOPBACK else []
    return urllib.request.build_opener(NoRedirect, *direct, *handlers)


@contextmanager
def transport_errors(timeout: float) -> Iterator[None]:
    """Whatever goes wrong with a connection, as a `TransportError`, never in words that quote
    the request."""
    try:
        yield
    except http.client.HTTPException as exc:
        # An answer cut off part way, or one that is not HTTP. Not an OSError.
        raise TransportError(
            "network", f"the answer could not be read ({type(exc).__name__})"
        ) from None
    except ValueError:
        # Raised while the request is built, and its words quote what it was built from:
        # for a header `http.client` will not send, the header, key and all. Never repeated.
        raise TransportError("network", "the request could not be made as written") from None
    except (urllib.error.URLError, OSError) as exc:
        if _timed_out(exc):
            raise TransportError("timeout", f"no answer within {timeout:g} s") from None
        raise TransportError("network", str(getattr(exc, "reason", exc))) from None


def default_transport(request: HttpRequest, timeout: float) -> HttpResponse:
    """Send one request with `urllib`. A status that is not 2xx is an answer, not an error."""
    with transport_errors(timeout):
        outgoing = urllib.request.Request(
            request.url, data=request.body or None, headers=request.headers,
            method=request.method,
        )
        try:
            with opener_for(request.url).open(outgoing, timeout=timeout) as response:
                body = response.read(MAX_BYTES + 1)
                # Reading a set number of bytes returns what arrived and says nothing when
                # the connection closed early, so the length the server declared is checked.
                declared = response.headers.get("Content-Length", "")
                if declared.isdigit() and len(body) < min(int(declared), MAX_BYTES + 1):
                    raise TransportError("network", "the answer was cut off part way")
                return HttpResponse(response.status, dict(response.headers.items()), body)
        except urllib.error.HTTPError as exc:
            headers = dict(exc.headers.items()) if exc.headers else {}
            return HttpResponse(exc.code, headers, exc.read(MAX_BYTES + 1))


# ------------------------------------------------------------------------------- the answer


def without_key(text: str, key: str | None) -> str:
    """`text` with the key taken out, whole or in part.

    Any run of the key's characters, four or more in a row, becomes `[key]`: a provider's
    message for a bad key can quote the first and last few. A word that happens to share
    four characters with the key goes too, which costs a word of somebody else's message.
    """
    if not key:
        return text
    if len(key) < KEY_PART:
        return text.replace(key, "[key]")
    parts = {key[i : i + KEY_PART] for i in range(len(key) - KEY_PART + 1)}
    hidden = [False] * len(text)
    for start in range(len(text) - KEY_PART + 1):
        if text[start : start + KEY_PART] in parts:
            hidden[start : start + KEY_PART] = [True] * KEY_PART
    out: list[str] = []
    for index, char in enumerate(text):
        if not hidden[index]:
            out.append(char)
        elif index == 0 or not hidden[index - 1]:
            out.append("[key]")
    return "".join(out)


def scrub(text: str, key: str | None) -> str:
    """Somebody else's words, fit to print: without the key or any part of it, without
    characters a terminal would act on, and not at length."""
    text = "".join(char if char.isprintable() else " " for char in without_key(text, key))
    text = " ".join(text.split())
    return text if len(text) <= SHOWN else text[:SHOWN] + "..."


def _header(response: HttpResponse, name: str) -> str | None:
    for found, value in response.headers.items():
        if found.lower() == name.lower():
            return value
    return None


def asked_to_wait(response: HttpResponse) -> float:
    try:
        asked = float(_header(response, "Retry-After") or "")
    except ValueError:
        return DEFAULT_WAIT_SECONDS
    if not math.isfinite(asked):
        return DEFAULT_WAIT_SECONDS
    return min(max(asked, 0.0), MAX_WAIT_SECONDS)


def words_of_error(response: HttpResponse) -> str:
    """The provider's own account of an error, from wherever its body keeps one."""
    text = response.body[:4096].decode("utf-8", errors="replace")
    try:
        document = json.loads(response.body)
    except (ValueError, RecursionError):
        return text
    if isinstance(document, dict):
        error = document.get("error")
        for found in (
            error.get("message") if isinstance(error, dict) else error,
            document.get("message"),
            document.get("detail"),
        ):
            if isinstance(found, str) and found.strip():
                return found
    return text


def refuse_status(model: Model, response: HttpResponse, key: str | None) -> CallFailed:
    provider = model.provider
    status = response.status
    if status in (401, 403):
        # Our words, not the provider's: its message for a bad key can quote part of the key.
        held = (
            f"the key in {provider.key_env}" if provider.key_env else "a request with no key"
        )
        return CallFailed(
            "auth", f"{provider.name} refused {held} (HTTP {status}) for {model.name}"
        )
    if 300 <= status < 400:
        return CallFailed(
            "rejected",
            f"{provider.host} answered with a redirect (HTTP {status}), which is not "
            "followed: it would carry the key and what was sent to another host",
        )
    said = scrub(words_of_error(response), key)
    return CallFailed("rejected", f"{provider.name} answered HTTP {status}: {said}")


def _count(usage: object, name: str) -> int | None:
    value = usage.get(name) if isinstance(usage, dict) else None
    # A count below zero is not a count, and the record's schema would refuse the reading.
    counted = isinstance(value, int) and not isinstance(value, bool) and value >= 0
    return value if counted else None


#: The longest name of a count of a provider's `usage` that is kept with a refused reply.
_USAGE_NAME = 60


def usage_kept(usage: object) -> dict[str, int]:
    """The counts of a provider's `usage`, by name, one level of nesting written as
    `completion_tokens_details.reasoning_tokens`: what is kept with a refused reply, for the
    author to see where it stopped (Drug_Japan D45). Only counts, under names of letters,
    digits and `_.`, are kept: the rest is the provider's words, and goes into no file."""
    kept: dict[str, int] = {}
    if not isinstance(usage, dict):
        return kept
    for name, value in usage.items():
        inner = value.items() if isinstance(value, dict) else ()
        for full, count in [(name, value), *((f"{name}.{key}", one) for key, one in inner)]:
            plain = isinstance(full, str) and len(full) <= _USAGE_NAME and all(
                char.isascii() and (char.isalnum() or char in "_.") for char in full)
            if plain and isinstance(count, int) and not isinstance(count, bool) and count >= 0:
                kept[full] = count
    return kept


def _reasoning(document: object, keys: tuple[str, ...]) -> int | None:
    """How many characters of reasoning a message or a content block holds under `keys`,
    where it holds any as text."""
    if not isinstance(document, dict):
        return None
    found = [document.get(key) for key in keys]
    texts = [text for text in found if isinstance(text, str) and text]
    return sum(map(len, texts)) if texts else None


def _text_parts(content: object) -> str | None:
    """A reply's text, whether given as a string or as typed parts. None when it is neither.

    Parts that are not text (a reasoning model's thinking) are not the reply.
    """
    if isinstance(content, str):
        return content
    if isinstance(content, list) and all(isinstance(part, dict) for part in content):
        parts = [part.get("text") for part in content if part.get("type") == "text"]
        texts = [part for part in parts if isinstance(part, str)]
        if len(texts) == len(parts):
            return "".join(texts)
    return None


def _unreadable(model: Model, why: str) -> CallFailed:
    return CallFailed(
        "unreadable", f"{model.provider.name} answered, but not in the documented shape: {why}"
    )


def _read_openai(
    model: Model, document: dict
) -> tuple[str, str | None, str | None, object, int | None]:
    """The text, how the reply ended, a refusal if there was one, the usage, and how many
    characters of reasoning came beside the text: DeepSeek's `reasoning_content`, and the
    `reasoning` of Ollama and OpenRouter."""
    choices = document.get("choices")
    choice = choices[0] if isinstance(choices, list) and choices else None
    message = choice.get("message") if isinstance(choice, dict) else None
    if not isinstance(choice, dict) or not isinstance(message, dict):
        raise _unreadable(model, "no choices[0].message")
    content = message.get("content")
    text = "" if content is None else _text_parts(content)
    if text is None:
        raise _unreadable(model, "choices[0].message.content is neither text nor text parts")
    refusal = message.get("refusal")
    finish = choice.get("finish_reason")
    return (
        text,
        finish if isinstance(finish, str) else None,
        refusal if isinstance(refusal, str) and refusal.strip() else None,
        document.get("usage"),
        _reasoning(message, ("reasoning_content", "reasoning")),
    )


def _read_anthropic(
    model: Model, document: dict
) -> tuple[str, str | None, str | None, object, int | None]:
    content = document.get("content")
    text = _text_parts(content) if isinstance(content, list) else None
    if text is None:
        raise _unreadable(model, "no content blocks")
    stop = document.get("stop_reason")
    thought = [_reasoning(block, ("thinking",)) for block in content
               if isinstance(block, dict) and block.get("type") == "thinking"]  # fmt: skip
    counted = [count for count in thought if count is not None]
    reasoning = sum(counted) if counted else None
    return text, stop if isinstance(stop, str) else None, None, document.get("usage"), reasoning


#: How each API says a reply finished, was cut short, or was refused. Anything else (a tool
#: call, an abort, a reason this code has not met) is not a finished reply.
_ENDINGS = {
    OPENAI: ({"stop"}, {"length"}, {"content_filter"}, ("prompt_tokens", "completion_tokens")),
    ANTHROPIC: (
        {"end_turn"},
        {"max_tokens", "model_context_window_exceeded"},
        {"refusal"},
        ("input_tokens", "output_tokens"),
    ),
}


def read_reply(
    model: Model,
    response: HttpResponse,
    key: str | None = None,
    *,
    max_output_tokens: int | None = None,
) -> Reply:
    """Turn a 2xx answer into a `Reply`, or say why it is not one. `max_output_tokens` is
    the cap the request set, which says what a reply cut short ran into."""
    if len(response.body) > MAX_BYTES:
        raise _unreadable(model, f"more than {MAX_BYTES} bytes")
    try:
        document = json.loads(response.body)
    except (ValueError, RecursionError):
        raise _unreadable(model, "the body is not JSON") from None
    if not isinstance(document, dict):
        raise _unreadable(model, "the body is not an object")

    anthropic = model.provider.api == ANTHROPIC
    read = _read_anthropic if anthropic else _read_openai
    text, finish, refusal, usage, reasoning = read(model, document)
    finished, cut, refused, (tokens_in, tokens_out) = _ENDINGS[ANTHROPIC if anthropic else OPENAI]
    # Kept with the reply where it is refused, to show where it stopped (Drug_Japan D45).
    spent = {"usage": usage_kept(usage), "reasoning": reasoning}

    who = model.reader
    if refusal or finish in refused:
        said = f": {scrub(refusal, key)}" if refusal else ""
        raise CallFailed("refused", f"{who} declined to answer{said}", text, **spent)
    if finish in cut:
        raise CallFailed("truncated", _cut_short(model, finish, max_output_tokens,
                                                 _count(usage, tokens_in)), text, **spent)
    if finish not in finished:
        raise CallFailed(
            "incomplete",
            f"{who} did not finish its reply (it stopped with "
            f"{scrub(str(finish), key)[:80]!r})",
            text,
            **spent,
        )
    if not text.strip():
        raise CallFailed("empty", f"{who} answered with no text", **spent)

    response_id = document.get("id")
    named = document.get("model")
    return Reply(
        text=text,
        response_id=response_id if isinstance(response_id, str) else None,
        model=named if isinstance(named, str) else None,
        finish=finish,
        input_tokens=_count(usage, tokens_in),
        output_tokens=_count(usage, tokens_out),
    )


def _cut_short(model: Model, finish: str, cap: int | None, prompt: int | None) -> str:
    """Why a reply was cut short, and what gives it more room. A model Ollama runs here with
    no cap set filled its context window, which holds the prompt and the reply together:
    the advice named review.max_output_tokens, which was not set (Drug_Japan D45)."""
    who = model.reader
    if cap is None and in_context_window(model):
        took = (f"the prompt took {prompt:,} tokens of it" if prompt is not None
                else "the reply does not say how many tokens the prompt took")  # fmt: skip
        return (
            f"{who} stopped at the end of its context window ({finish}): Ollama's num_ctx "
            f"holds the prompt and the reply together, and {took}, leaving the rest for the "
            "reply and any reasoning before it. A reply cut short is not filed. Use a model "
            "with a larger context, or raise num_ctx in the model's Modelfile"
        )
    return (
        f"{who} stopped at its output limit ({finish}); a reply cut short is not filed. "
        "Raise review.max_output_tokens in paper.yaml, or use a model with more room"
    )


# --------------------------------------------------------------------------------- the call


def call(
    model: Model,
    body: bytes,
    *,
    of: Iterable[Path],
    key: str | None,
    transport: Transport | None = None,
    sleep: Callable[[float], None] = time.sleep,
    retries: int = RETRIES,
    timeout: float = TIMEOUT_SECONDS,
    max_output_tokens: int | None = None,
) -> Reply:
    """Send one request and return its finished reply, or raise `CallFailed`. `of` are the folders
    what is sent was read from: nothing goes where one is somebody else's paper by now.
    `max_output_tokens` is the cap the body sets, which says what a reply cut short ran
    into."""
    provider = model.provider
    if provider.key_env and not key:
        # The caller checks this before a run. Here it is the last place to stop a request
        # that would disclose the manuscript and be refused.
        raise CallFailed(
            "auth", f"{provider.key_env} is not set, so {provider.name} was not asked"
        )
    if key and not usable_key(key):
        held = f"the key in {provider.key_env}" if provider.key_env else "the key given"
        raise CallFailed(
            "auth",
            f"{held} holds a space, a line break or a character outside ASCII, which no "
            f"key has; {provider.name} was not asked",
        )
    send = transport or default_transport
    request = build_request(model, body, key=key)
    of = tuple(of)
    for attempt in range(retries + 1):
        try:
            confidential.stop_if_marked(of)
        except confidential.Confidential as stopped:
            raise CallFailed("confidential", f"{stopped}, and {provider.name} was not "
                             "asked") from None  # fmt: skip
        try:
            response = send(request, timeout)
        except TransportError as exc:
            where = f"{model.provider.name} ({model.provider.host})"
            if exc.kind == "timeout" and in_context_window(model):
                # A model Ollama runs on this machine bills nothing, and may need longer for a
                # whole manuscript (an author's panel, 2026-12-15).
                raise CallFailed(
                    "timeout",
                    f"{where}: {scrub(str(exc), key)}. Not asked again: a model this machine "
                    "runs may need longer for a long text, and review.timeout_seconds in "
                    "paper.yaml sets how long a call is waited for",
                ) from None
            if exc.kind == "timeout":
                raise CallFailed(
                    "timeout",
                    f"{where}: {scrub(str(exc), key)}. Not asked again: the request may "
                    "have run and been billed",
                ) from None
            raise CallFailed(
                "network", f"could not reach {where}: {scrub(str(exc), key)}"
            ) from None

        if response.status in BUSY:
            if attempt < retries:
                sleep(asked_to_wait(response))
                continue
            raise CallFailed(
                "busy",
                f"{model.provider.name} was rate-limited or overloaded (HTTP "
                f"{response.status}) on {retries + 1} attempts",
            )
        if not 200 <= response.status < 300:
            raise refuse_status(model, response, key)
        return read_reply(model, response, key, max_output_tokens=max_output_tokens)
    raise AssertionError("unreachable: the loop returns or raises")  # pragma: no cover


__all__ = [
    "ANTHROPIC_DEFAULT_MAX_TOKENS",
    "ANTHROPIC_VERSION",
    "DEFAULT_WAIT_SECONDS",
    "MAX_WAIT_SECONDS",
    "CallFailed",
    "HttpRequest",
    "HttpResponse",
    "NoRedirect",
    "Reply",
    "TransportError",
    "asked_to_wait",
    "build_body",
    "build_request",
    "call",
    "default_transport",
    "endpoint",
    "headers_for",
    "opener_for",
    "read_reply",
    "refuse_status",
    "scrub",
    "transport_errors",
    "usage_kept",
    "without_key",
    "words_of_error",
]
