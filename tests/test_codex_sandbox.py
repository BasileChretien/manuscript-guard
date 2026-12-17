"""Codex's own agent, run with a stand-in for its model, tells a command whether it has a network.

`lookup` stops at its first unreached request where `CODEX_SANDBOX_NETWORK_DISABLED=1`
(`lookup.http.network_off`, #1110), and its message tells the person to give Codex network
access for the turn. That advice is right only if Codex sets the variable in a command run
with the network off, and leaves it out of one run in a turn given the network. The tests in
tests/test_lookup.py set the variable themselves; this one has Codex set it, and holds it to
the grant: set in a command run before Codex is granted the network for the turn, unset in one
run after, set again in the next turn. Whether the command then reaches a host is the
sandbox's business, and not looked at here.

`codex app-server` is the program the Codex desktop app talks to. Here the test plays the app:
it starts a thread in the `workspace-write` sandbox, whose network is off until granted, sends
two turns, and grants the network for the first of them when asked, as a person does. The model
is a stand-in on a loopback port that answers with tool calls, so no login is needed. The probe
asks only a loopback port that refuses. Codex's own connections elsewhere (chatgpt.com,
github.com and api.github.com, as it starts) are sent by the proxy variables to another
loopback port that refuses them: Codex 0.160.0 and 0.178.0 were seen to send them there, though
nothing here holds a later Codex to it.

Skipped where Codex is not installed; CI's codex-plugin job installs two versions of it and
runs this file. Skipped on Windows, whose Codex sandbox needs a one-time setup on the machine
(its own Windows accounts) that an empty CODEX_HOME lacks.
"""

from __future__ import annotations

import contextlib
import json
import os
import queue
import shlex
import shutil
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

import manuscript_guard
from manuscript_guard.lookup import http

CODEX = shutil.which("codex")
pytestmark = [
    pytest.mark.skipif(CODEX is None, reason="Codex is not installed"),
    pytest.mark.skipif(
        sys.platform == "win32",
        reason="Codex's Windows sandbox needs a one-time setup that an empty CODEX_HOME lacks",
    ),
]

#: Marks each turn's prompt, so that the stand-in knows which turn a request belongs to.
TURN = "PROBE-TURN-"
#: How long the whole exchange with Codex may take, well inside CI's limit for the job, so that
#: a stall fails here with Codex's own last words. Healthy, it takes some twenty seconds.
SECONDS = 150
#: The request by which Codex asks the person for more permissions.
PERMISSIONS = "item/permissions/requestApproval"

PROBE = """\
import os
import sys

sys.path.insert(0, {src!r})
from manuscript_guard.lookup import http

print("variable:", repr(os.environ.get(http.NETWORK_OFF)))
try:
    http.Watch(http.default_transport)(http.Request({url!r}), 5.0)
except http.OfflineError as exc:
    print("stopped:", exc)
except http.NotReached:
    print("not stopped")
"""

GRANT = {"permissions": {"network": {"enabled": True}}, "reason": "to look up the references"}


def refusing_port() -> socket.socket:
    """A loopback port bound and not listening: a connection to it is refused. Held open
    for the test, so that nothing else takes the port."""
    held = socket.socket()
    held.bind(("127.0.0.1", 0))
    return held


def tools_named(tools: list[dict]) -> dict[str, str | None]:
    """Each tool Codex offers, with the namespace it is declared in: Codex 0.178 puts
    request_permissions in one named permissions."""
    named: dict[str, str | None] = {}
    for tool in tools:
        if tool.get("type") == "namespace":
            named.update({inner.get("name"): tool.get("name") for inner in tool.get("tools", [])})
        elif tool.get("name"):
            named[tool["name"]] = None
    return named


def shell_call(named: dict[str, str | None], argv: list[str]) -> tuple[str, dict]:
    """A call of whichever shell tool this Codex offers, to run `argv`."""
    if "exec_command" in named:
        return "exec_command", {"cmd": shlex.join(argv), "yield_time_ms": 60000}
    if "shell_command" in named:
        return "shell_command", {"command": shlex.join(argv), "timeout_ms": 60000}
    if "shell" in named:
        return "shell", {"command": argv, "timeout_ms": 60000}
    raise AssertionError(f"no shell tool among {sorted(named)}")


class _Model(BaseHTTPRequestHandler):
    """The stand-in for the model, Codex's Responses API on loopback. Turn k's steps are
    `server.turns[k]`; a request carrying n tool outputs since turn k's prompt gets step n,
    and one past the last step gets a closing message. A request Codex makes for any other
    purpose so never moves the script on."""

    def log_message(self, *args) -> None:
        pass

    def do_GET(self) -> None:  # noqa: N802 - the name http.server looks for
        self._send("application/json", json.dumps({"models": []}).encode())

    def do_POST(self) -> None:  # noqa: N802 - the name http.server looks for
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
        items = [item for item in body.get("input") or [] if isinstance(item, dict)]
        turn, start = 0, 0
        for index, item in enumerate(items):
            said = json.dumps(item.get("content")) if item.get("role") == "user" else ""
            if TURN in said:
                turn, start = int(said[said.index(TURN) + len(TURN)]), index
        done = sum(1 for item in items[start:] if item.get("type", "").endswith("_output"))
        steps = self.server.turns[turn]
        named = tools_named(body.get("tools") or [])
        if done < len(steps):
            step = steps[done]
            if "shell" in step:
                name, arguments = shell_call(named, step["shell"])
            else:
                name, arguments = step["tool"], step["args"]
            item = {"type": "function_call", "call_id": f"call_{turn}_{done}", "name": name,
                    "arguments": json.dumps(arguments)}  # fmt: skip
            if named.get(name):
                item["namespace"] = named[name]
        else:
            item = {"type": "message", "role": "assistant", "id": f"msg_{turn}",
                    "content": [{"type": "output_text", "text": "done"}]}  # fmt: skip
        events = [
            {"type": "response.created", "response": {"id": "resp"}},
            {"type": "response.output_item.done", "item": item},
            {"type": "response.completed", "response": {"id": "resp", "usage": {
                "input_tokens": 0, "input_tokens_details": None, "output_tokens": 0,
                "output_tokens_details": None, "total_tokens": 0}}},
        ]  # fmt: skip
        stream = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)
        self._send("text/event-stream", stream.encode())

    def _send(self, kind: str, payload: bytes) -> None:
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


class _AppServer:
    """`codex app-server` over its standard streams, answered as the desktop app answers."""

    def __init__(self, home: Path, model: str, proxy: str) -> None:
        settings = {
            "model_provider": '"stand-in"',
            "model_providers.stand-in.name": '"stand-in"',
            "model_providers.stand-in.base_url": f'"{model}/v1"',
            "model_providers.stand-in.wire_api": '"responses"',
        }
        argv = [CODEX, "app-server", "--enable", "request_permissions_tool"]
        for key, value in settings.items():
            argv += ["-c", f"{key}={value}"]
        names = ("HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY")
        env = {**os.environ, "CODEX_HOME": str(home)}
        env.update({n: proxy for n in names} | {n.lower(): proxy for n in names})
        env.update(NO_PROXY="127.0.0.1,localhost", no_proxy="127.0.0.1,localhost")
        env.pop(http.NETWORK_OFF, None)
        self.process = subprocess.Popen(
            argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace", env=env,
        )  # fmt: skip
        self.until = time.monotonic() + SECONDS
        self.inbox: queue.Queue = queue.Queue()
        #: What came while `call` waited for its answer, for `turn` to read first.
        self.pending: list[dict] = []
        self.errors: list[str] = []
        threading.Thread(target=self._read, daemon=True).start()
        errors = threading.Thread(target=self.errors.extend, args=(self.process.stderr,))
        errors.daemon = True
        errors.start()
        self.ids = iter(range(1, 1000))

    def _read(self) -> None:
        for line in self.process.stdout:
            with contextlib.suppress(ValueError):
                self.inbox.put(json.loads(line))
        self.inbox.put(None)

    def _send(self, message: dict) -> None:
        self.process.stdin.write(json.dumps(message) + "\n")
        self.process.stdin.flush()

    def _get(self, waiting: str) -> dict:
        """The next message, read against the one deadline however many keep coming."""
        message, left = None, self.until - time.monotonic()
        if left > 0:
            with contextlib.suppress(queue.Empty):
                message = self.inbox.get(timeout=left)
        assert message is not None, (
            f"{waiting}: codex app-server stopped, or took over {SECONDS} s; it said:\n"
            + "".join(self.errors[-40:])
        )
        return message

    def call(self, method: str, params: dict) -> dict:
        key = next(self.ids)
        self._send({"id": key, "method": method, "params": params})
        while True:
            message = self._get(method)
            if message.get("id") == key and "method" not in message:
                assert "error" not in message, f"{method}: {message['error']}"
                return message["result"]
            self.pending.append(message)

    def notify(self, method: str) -> None:
        self._send({"method": method})

    def turn(self, thread: str, k: int) -> list[tuple]:
        """Run turn k: the permissions granted, each other request refused, and what each
        command printed, in order."""
        prompt = [{"type": "text", "text": f"{TURN}{k}"}]
        self.call("turn/start", {"threadId": thread, "input": prompt})
        seen: list[tuple] = []
        while True:
            message = self.pending.pop(0) if self.pending else self._get(f"turn {k}")
            method, params = message.get("method"), message.get("params") or {}
            if method and "id" in message:
                if method == PERMISSIONS:
                    seen.append(("granted", params.get("permissions")))
                    answer = {"result": {"permissions": params.get("permissions"), "scope": "turn"}}
                else:
                    seen.append(("refused", method))
                    answer = {"error": {"code": -32601, "message": "not answered in this test"}}
                self._send({"id": message["id"], **answer})
            elif method == "item/completed" and params["item"].get("type") == "commandExecution":
                seen.append(("ran", params["item"].get("aggregatedOutput") or ""))
            elif method == "turn/completed":
                return seen

    def close(self) -> None:
        self.process.kill()
        self.process.wait(timeout=30)


def test_codex_sets_its_network_variable_until_the_network_is_granted_for_the_turn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Turn 0 runs the probe, is granted the network, and runs it again; turn 1 runs it once
    more, its grant gone with turn 0, as in the run that #1110 answers. The probe sends one
    request through `lookup.http.Watch`: with the variable it stops there, with the advice
    to give Codex network access; without it, one unreached request stops nothing."""
    refused, proxy = refusing_port(), refusing_port()
    work, home = tmp_path / "w", tmp_path / "h"
    work.mkdir()
    home.mkdir()
    url = f"http://127.0.0.1:{refused.getsockname()[1]}/works"
    src = str(Path(manuscript_guard.__file__).resolve().parent.parent)
    probe = work / "probe.py"
    probe.write_text(PROBE.format(src=src, url=url), encoding="utf-8")
    run = {"shell": [sys.executable, str(probe)]}
    model = ThreadingHTTPServer(("127.0.0.1", 0), _Model)
    model.turns = [[run, {"tool": "request_permissions", "args": GRANT}, run], [run]]
    threading.Thread(target=model.serve_forever, daemon=True).start()
    codex = _AppServer(home, f"http://127.0.0.1:{model.server_address[1]}",
                       f"http://127.0.0.1:{proxy.getsockname()[1]}")  # fmt: skip
    try:
        codex.call("initialize", {"clientInfo": {"name": "manuscript-guard-tests",
                                                 "version": "0"},
                                  "capabilities": {"experimentalApi": True}})  # fmt: skip
        codex.notify("initialized")
        thread = codex.call("thread/start", {
            "cwd": str(work), "ephemeral": True, "sandbox": "workspace-write",
            "model": "stand-in", "modelProvider": "stand-in",
            "approvalPolicy": {"granular": {"sandbox_approval": False, "rules": False,
                                            "skill_approval": False, "request_permissions": True,
                                            "mcp_elicitations": False}},
        })["thread"]["id"]  # fmt: skip
        turns = [codex.turn(thread, 0), codex.turn(thread, 1)]
    finally:
        codex.close()
        model.shutdown()
        model.server_close()
        refused.close()
        proxy.close()

    monkeypatch.setenv(http.NETWORK_OFF, "1")
    advice = http.offline_said(["127.0.0.1"])
    assert "give it network access for this turn" in advice
    # Any other request Codex makes of the person is refused and let be.
    turns = [[event for event in turn if event[0] != "refused"] for turn in turns]
    assert [[event[0] for event in turn] for turn in turns] == [["ran", "granted", "ran"], ["ran"]]
    (_, before), (_, granted), (_, after) = turns[0]
    network = granted.get("network") if isinstance(granted, dict) else None
    assert isinstance(network, dict) and network.get("enabled") is True, turns
    for output in (before, turns[1][0][1]):
        assert "variable: '1'" in output, turns
        assert f"stopped: {advice}" in output, turns
    assert "variable: None" in after, turns
    assert "not stopped" in after, turns
