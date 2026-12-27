"""A small client of `manuscript-guard lsp`, for the tests: it speaks to the server as an editor
does, over the server's standard input and output in Content-Length frames, so a test sees what
an editor receives.

It answers what the server asks of it (watching files, a progress token) and keeps the last
diagnostics published for each file, every progress report, and every message shown or logged.
"""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse
from urllib.request import url2pathname

#: How long a test waits for what a check run publishes: a whole `check` of the example takes
#: about 20 seconds, and much longer on a loaded machine.
RUN_LIMIT = 600.0


def uri(path: Path) -> str:
    """A file's URI as an editor gives it: as the file was opened, through a link if it was."""
    return path.absolute().as_uri()


def link_folder(link: Path, target: Path) -> None:
    """`link` made a link to the folder `target`: a junction on Windows, which needs no right
    to make, and a symbolic link elsewhere."""
    if sys.platform == "win32":
        import _winapi

        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


def same_file(uri_: str) -> str:
    """One spelling of the file a URI names, however the server or the client wrote it."""
    parsed = urlparse(uri_)
    return os.path.normcase(os.path.abspath(url2pathname(unquote(parsed.path))))


class Client:
    def __init__(
        self, cwd: Path, *, options: dict | None = None,
        encodings: tuple[str, ...] = ("utf-16",), progress: bool = True,
    ) -> None:  # fmt: skip
        env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        self.process = subprocess.Popen(
            [sys.executable, "-m", "manuscript_guard", "lsp", "--stdio"],
            cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )  # fmt: skip
        self.next_id = 0
        self.answers: dict[int, Any] = {}
        self.notes: queue.Queue = queue.Queue()
        self.diagnostics: dict[str, list[dict]] = {}
        self.published: list[tuple[str, int | None, list[dict]]] = []
        self.readings: list[dict] = []
        self.progress: list[dict] = []
        self.shown: list[str] = []
        self.logged: list[str] = []
        self.registered: list[dict] = []
        self.lock = threading.Condition()
        self.versions: dict[str, int] = {}
        self.stderr: list[bytes] = []
        threading.Thread(target=self._read, daemon=True).start()
        self.draining = threading.Thread(target=self._drain, daemon=True)
        self.draining.start()
        capabilities = {
            "general": {"positionEncodings": list(encodings)},
            "window": {"workDoneProgress": progress},
            "workspace": {"didChangeWatchedFiles": {"dynamicRegistration": True,
                                                    "relativePatternSupport": True}},
            "textDocument": {"synchronization": {"didSave": True}},
        }  # fmt: skip
        self.initialized = self.request("initialize", {
            "processId": os.getpid(), "rootUri": uri(cwd), "capabilities": capabilities,
            "initializationOptions": options or {},
        })  # fmt: skip
        self.notify("initialized", {})

    # ------------------------------------------------------------------------- frames

    def _send(self, message: dict) -> None:
        body = json.dumps(message).encode("utf-8")
        assert self.process.stdin is not None
        self.process.stdin.write(b"Content-Length: %d\r\n\r\n" % len(body) + body)
        self.process.stdin.flush()

    def _read(self) -> None:
        out = self.process.stdout
        assert out is not None
        while True:
            length = None
            while True:
                line = out.readline()
                if not line:
                    return
                if line in (b"\r\n", b"\n"):
                    break
                name, _, value = line.decode("ascii").partition(":")
                if name.lower() == "content-length":
                    length = int(value.strip())
            if length is None:
                continue
            self._receive(json.loads(out.read(length).decode("utf-8")))

    def _drain(self) -> None:
        assert self.process.stderr is not None
        for line in self.process.stderr:
            self.stderr.append(line)

    def _receive(self, message: dict) -> None:
        method = message.get("method")
        if method is not None and "id" in message:
            if method == "client/registerCapability":
                with self.lock:
                    self.registered.append(message["params"])
            self._send({"jsonrpc": "2.0", "id": message["id"], "result": None})
            return
        with self.lock:
            if method is None:
                self.answers[message["id"]] = message
            elif method == "textDocument/publishDiagnostics":
                params = message["params"]
                self.diagnostics[same_file(params["uri"])] = params["diagnostics"]
                self.published.append((same_file(params["uri"]), params.get("version"),
                                       params["diagnostics"]))  # fmt: skip
            elif method == "$/manuscript-guard/reading":
                self.readings.append({**message["params"], "lists before": len(self.published)})
            elif method == "$/progress":
                self.progress.append(message["params"]["value"])
            elif method == "window/showMessage":
                self.shown.append(message["params"]["message"])
            elif method == "window/logMessage":
                self.logged.append(message["params"]["message"])
            self.lock.notify_all()

    # ------------------------------------------------------------------------ talking

    def request(self, method: str, params: Any, limit: float = 60) -> Any:
        self.next_id += 1
        asked = self.next_id
        self._send({"jsonrpc": "2.0", "id": asked, "method": method, "params": params})
        answer = self.until(lambda: self.answers.get(asked), limit, f"an answer to {method}")
        if "error" in answer:
            raise AssertionError(f"{method}: {answer['error']}")
        return answer.get("result")

    def notify(self, method: str, params: Any) -> None:
        self._send({"jsonrpc": "2.0", "method": method, "params": params})

    def until(self, found: Callable[[], Any], limit: float, what: str) -> Any:
        """What `found` gives once it gives something, waiting at most `limit` seconds."""
        end = time.monotonic() + limit
        with self.lock:
            while True:
                got = found()
                if got:
                    return got
                left = end - time.monotonic()
                if left <= 0 or self.process.poll() is not None:
                    said = b"".join(self.stderr).decode("utf-8", errors="replace")[-3000:]
                    raise AssertionError(
                        f"no {what} in {limit} s; the server showed {self.shown[-3:]}, logged "
                        f"{self.logged[-5:]}, and wrote to standard error:\n{said}")
                self.lock.wait(min(left, 1.0))

    # ---------------------------------------------------------------------- documents

    def open(self, path: Path, language: str = "markdown") -> None:
        text = path.read_bytes().decode("utf-8").removeprefix("﻿")
        self.versions[uri(path)] = 1
        self.notify("textDocument/didOpen", {"textDocument": {
            "uri": uri(path), "languageId": language, "version": 1, "text": text}})  # fmt: skip

    def change(self, path: Path, text: str) -> int:
        """The whole document replaced by `text`, unsaved; the new version."""
        version = self.versions[uri(path)] = self.versions[uri(path)] + 1
        self.notify("textDocument/didChange", {
            "textDocument": {"uri": uri(path), "version": version},
            "contentChanges": [{"text": text}]})  # fmt: skip
        return version

    def save(self, path: Path, text: str) -> None:
        """The document changed to `text`, written to disk and saved, as an editor saves."""
        self.change(path, text)
        path.write_bytes(text.encode("utf-8"))
        self.notify("textDocument/didSave", {"textDocument": {"uri": uri(path)}})

    def changed_on_disk(self, path: Path) -> None:
        self.notify("workspace/didChangeWatchedFiles",
                    {"changes": [{"uri": uri(path), "type": 2}]})  # fmt: skip

    def of(self, path: Path) -> list[dict]:
        with self.lock:
            return list(self.diagnostics.get(same_file(uri(path)), []))

    def runs_ended(self) -> int:
        with self.lock:
            return sum(1 for value in self.progress if value.get("kind") == "end")

    def runs_begun(self) -> int:
        with self.lock:
            return sum(1 for value in self.progress if value.get("kind") == "begin")

    def wait_run(self, after: int, limit: float = RUN_LIMIT) -> None:
        """Until a run that began after `after` runs had ended has ended too."""
        self.until(lambda: self.runs_ended() > after, limit, "end of a check run")

    def close(self) -> None:
        try:
            self.request("shutdown", None, limit=30)
            self.notify("exit", None)
            self.process.wait(timeout=30)
        except Exception:
            self.process.kill()
            self.process.wait(timeout=30)
        # All the server wrote to its standard error, for a test to read.
        self.draining.join(timeout=30)
