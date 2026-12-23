"""One GET, and its answer as it came: what `lookup` asks the registries with.

What this is careful about:

* **A key or an address travels and is never kept.** NCBI's key, OpenAlex's key and the
  contact address Crossref and NCBI ask for go in the query string. The request keeps them
  apart from the URL that is printed or recorded (`Request.shown`), and no message built here
  quotes the URL that was sent.
* **Redirects are not followed.** One would carry the key to a host nobody chose; the 3xx
  comes back as the answer, and an answer of that kind is no answer.
* **https only,** except to this machine, which is how the tests answer: a loopback server
  stands in for every registry, and no test opens a connection to one.

The transport is an argument, so a test can answer from a table or from a server on a
loopback port.

A computer with no network, or an agent's sandbox with the network off, reaches no host at
all. `watched` stops a run then, before anything has been answered, with one sentence that
says so and what to do (`OfflineError`), rather than one "no connection" for each registry
and each reference, which an agent read as the registries' answer and went on without them.
"""

from __future__ import annotations

import http.client
import os
import sys
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from urllib.parse import urlencode, urlsplit

from manuscript_guard import __version__
from manuscript_guard.said import say

TIMEOUT_SECONDS = 30.0
MAX_BYTES = 4 * 1024 * 1024
LOOPBACK = frozenset({"localhost", "127.0.0.1", "::1"})
#: What Codex sets to "1" in each command it runs with the network off (codex-rs,
#: `core/src/sandboxing`). A grant of network access lasts one turn there, and a person's
#: yes to what a command sends is not one.
NETWORK_OFF = "CODEX_SANDBOX_NETWORK_DISABLED"
#: How many requests at the start of a run may reach no host, none answered, before it stops.
UNREACHED_AT_THE_START = 3


@dataclass(frozen=True)
class Request:
    """A GET: the URL without its query, the query's open part, and its secret part."""

    base: str
    params: Mapping[str, str] = field(default_factory=dict)
    #: The key and the contact address: sent, never printed, never recorded.
    secret: Mapping[str, str] = field(default_factory=dict, repr=False)
    headers: Mapping[str, str] = field(default_factory=dict, repr=False)

    @property
    def url(self) -> str:
        query = {**self.params, **{k: v for k, v in self.secret.items() if v}}
        return f"{self.base}?{urlencode(query)}" if query else self.base

    @property
    def shown(self) -> str:
        """What may be printed of it: the URL and its open part only."""
        return f"{self.base}?{urlencode(self.params)}" if self.params else self.base


@dataclass(frozen=True)
class Response:
    status: int
    headers: Mapping[str, str]
    body: bytes


class NoAnswer(Exception):
    """No answer came back. The message is ours, and quotes no URL."""


class NotReached(NoAnswer):
    """No connection was made to `host`, or none answered in the time allowed: what every
    host gives a computer with no network."""

    def __init__(self, message: str, host: str) -> None:
        super().__init__(message)
        self.host = host


class OfflineError(Exception):
    """A run stopped before anything was answered, every request it had sent having reached
    no host: one sentence, with what to do. `main` says it and exits 2."""


Transport = Callable[[Request, float], Response]


def network_off() -> bool:
    """Whether Codex runs this command with its network off, as it says in the environment."""
    return os.environ.get(NETWORK_OFF, "").strip() == "1"


def offline_said(hosts: list[str]) -> str:
    """Why a run stopped (`watched`), and what to do: under Codex's sandbox, give it network
    access; elsewhere, run it again once this computer reaches the network."""
    named = list(dict.fromkeys(hosts))
    listed = named[0] if len(named) == 1 else say(
        "{some} or {last}", some=named[:-1], last=named[-1])  # fmt: skip
    if network_off():
        return say("no connection to {hosts}, and nothing was answered. Codex runs this command "
                   "with its network off ({variable}=1): give it network access for this turn "
                   "and run the command again, or run it in a terminal of your own",
                   hosts=listed, variable=NETWORK_OFF)  # fmt: skip
    return say("no connection to {hosts}, and nothing was answered. This computer reached none "
               "of them: run the command again once it does", hosts=listed)  # fmt: skip


#: Why a request was not sent, once no host has been reached (`Watch`).
NOT_ASKED = "not asked, no registry having been reached"


class Watch:
    """`transport`, watched for a run that reaches nothing: where the first requests reach no
    host and none is answered (`at_the_start` of them, to two hosts or more, or the first one
    under Codex's sandbox with the network off, `network_off`), `offline` says why, and no
    request is sent after it. With `stop`, the run stops there with `OfflineError`; without,
    each later request is `NotReached` at once, so that an audit keeps what its lookup cache
    holds (round 1 of #1110). Once anything has been answered, or a host reached, nothing is
    stopped: a registry that is down is said where it is asked, as before."""

    def __init__(self, transport: Transport, *, stop: bool = True,
                 at_the_start: int = UNREACHED_AT_THE_START) -> None:  # fmt: skip
        self.transport, self.stop, self.at_the_start = transport, stop, at_the_start
        self.unreached: list[str] = []
        self.reached = False
        self.offline = ""

    def __call__(self, request: Request, timeout: float) -> Response:
        if self.reached:
            return self.transport(request, timeout)
        if self.offline:
            if self.stop:
                raise OfflineError(self.offline)
            raise NotReached(NOT_ASKED, urlsplit(request.base).hostname or "")
        try:
            response = self.transport(request, timeout)
        except NotReached as exc:
            self.unreached.append(exc.host)
            if network_off() or (len(self.unreached) >= self.at_the_start
                                 and len(set(self.unreached)) > 1):  # fmt: skip
                self.offline = offline_said(self.unreached)
                if self.stop:
                    raise OfflineError(self.offline) from None
            raise
        except NoAnswer:
            self.reached = True  # a connection was made, and the answer was cut off or unreadable
            raise
        self.reached = True
        return response


def watched(transport: Transport, at_the_start: int = UNREACHED_AT_THE_START) -> Transport:
    """`transport` as a `Watch` that stops the run, or as it is where it is watched already:
    an audit shares one among its lookups."""
    if isinstance(transport, Watch):
        return transport
    return Watch(transport, at_the_start=at_the_start)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ARG002
        return None


def user_agent(contact: str | None) -> str:
    """Crossref asks for a contact in the User-Agent as well as in `mailto`."""
    agent = f"manuscript-guard/{__version__}"
    return f"{agent} (mailto:{contact})" if contact else agent


def default_transport(request: Request, timeout: float) -> Response:
    """Send one GET with `urllib`. A status that is not 2xx is an answer, not an error.

    In Pyodide, the in-browser audit page, there are no sockets: the GET is one
    XMLHttpRequest instead, under the page's Content-Security-Policy (`web.xhr_transport`)."""
    if sys.platform == "emscripten":
        from manuscript_guard.web import xhr_transport

        return xhr_transport(request, timeout)
    parts = urlsplit(request.base)
    local = parts.hostname in LOOPBACK
    if parts.scheme != "https" and not (parts.scheme == "http" and local):
        raise NoAnswer(f"refused to send a request to {parts.scheme}://{parts.hostname}")
    handlers: list = [_NoRedirect]
    if local:
        # The proxy that `http_proxy` names is not asked for this machine.
        handlers.append(urllib.request.ProxyHandler({}))
    opener = urllib.request.build_opener(*handlers)
    outgoing = urllib.request.Request(request.url, headers=dict(request.headers), method="GET")
    try:
        try:
            with opener.open(outgoing, timeout=timeout) as answer:
                body = answer.read(MAX_BYTES + 1)
                declared = answer.headers.get("Content-Length", "")
                if declared.isdigit() and len(body) < min(int(declared), MAX_BYTES + 1):
                    raise NoAnswer("the answer was cut off part way")
                return Response(answer.status, dict(answer.headers.items()), body)
        except urllib.error.HTTPError as exc:
            headers = dict(exc.headers.items()) if exc.headers else {}
            return Response(exc.code, headers, exc.read(MAX_BYTES + 1))
    except http.client.HTTPException as exc:
        raise NoAnswer(f"the answer could not be read ({type(exc).__name__})") from None
    except ValueError:
        raise NoAnswer("the request could not be made as written") from None
    except (urllib.error.URLError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        host = parts.hostname or ""
        if isinstance(reason, TimeoutError) or "timed out" in str(reason):
            raise NotReached(f"no answer within {timeout:g} s", host) from None
        raise NotReached(f"no connection to {host}", host) from None


__all__ = [
    "NETWORK_OFF",
    "NOT_ASKED",
    "NoAnswer",
    "NotReached",
    "OfflineError",
    "Request",
    "Response",
    "Transport",
    "Watch",
    "default_transport",
    "network_off",
    "offline_said",
    "user_agent",
    "watched",
]
