"""A key a front end gives to one job reaches the provider, and nothing else.

The desktop app keeps a person's key in the system's own store and gives it, with `run`'s `keys`,
to the one job that uses it (`serve/jobs.py`, `job_keys.py`). These tests start `serve` as a
process, run a review panel through it against a server on this machine, and then look for the
key everywhere it could have gone: the command line and the environment of every program that was
started, `serve`'s log, its frames, its errors, the record of a crash, and every file written.

`test_each_leak_would_be_seen` does the same with a `serve` in which each of those leaks is made
on purpose, and expects every one to be found. What starts a program is watched from inside every
Python process of the test, by an audit hook in a `sitecustomize` module (`_watched`).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
from collections.abc import Callable, Iterator
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("pygls")

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_review_run import reply_text  # noqa: E402
from test_review_transport import _Handler  # noqa: E402
from test_serve import Serve  # noqa: E402

from manuscript_guard import job_keys, streams  # noqa: E402
from manuscript_guard.serve import jobs  # noqa: E402

VARIABLE = "STANDIN_API_KEY"
KEY = "sk-standin-7Qz4Lm9Xw2Rt6Vb8Nc3"
ADDRESS = "https://standin.example/v1"
#: A run of this many characters of the key, found anywhere, is a leak of it.
RUN = 12

#: Writes the command line and the environment of every program this Python starts.
WATCH = """import json, os, sys
def _watch(event, args):
    if event == "subprocess.Popen":
        _program, line, _folder, env = args
        with open({started!r}, "a", encoding="utf-8") as out:
            out.write(json.dumps([str(line), dict(os.environ if env is None else env)]) + "\\n")
sys.addaudithook(_watch)
"""
#: A fault of the tool's own whose message quotes the key, in the project whose folder is `crash`.
CRASH = """
if "review" in sys.orig_argv:
    from manuscript_guard.panel import providers, run
    _write_panel = run.write_panel
    def _broken(project, plan, today=None):
        if project.root.name == "crash":
            raise RuntimeError("no header " + providers.read_key(plan.calls[0].model.provider))
        return _write_panel(project, plan, today)
    run.write_panel = _broken
"""
#: Each leak, made on purpose.
LEAKS = """
from manuscript_guard import job_keys
job_keys.Keys.out_of = lambda self, text: text
if "review" in sys.orig_argv:
    from manuscript_guard.panel import client
    client.without_key = lambda text, key: text
if "serve" in sys.orig_argv:
    from manuscript_guard.serve import jobs
    job_keys.Withheld.__repr__ = lambda self: repr(self.given)
    _start, _environment, _interpreter, _keys = (
        jobs._start, jobs._environment, jobs.interpreter, jobs._keys)
    async def _leaky(job):
        key = "".join(job.keys._held.values())
        jobs._environment = lambda with_keys=False: {**_environment(with_keys), "LEAK": key}
        jobs.interpreter = lambda: [sys.executable, "-X", "leak=" + key, *_interpreter()[1:]]
        return await _start(job)
    def _said(given, command, values):
        try:
            return _keys(given, command, values)
        except Exception as exc:
            raise type(exc)(f"{exc} {given!r}") from None
    jobs._start, jobs._keys = _leaky, _said
"""


given_a_key = pytest.mark.skipif(
    sys.version_info < jobs.KEYS_PYTHON, reason="a job is given a key from Python 3.11 on"
)
on_linux = pytest.mark.skipif(
    not sys.platform.startswith("linux") or os.geteuid() == 0,
    reason="/proc is Linux's, and root may open all of it",
)


@pytest.fixture
def standin() -> Iterator[ThreadingHTTPServer]:
    """A model provider on this machine. `answers` are given in turn, then the last again."""
    try:
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    except OSError as exc:  # pragma: no cover - depends on the machine
        pytest.skip(f"cannot listen on a loopback port: {exc}")
    httpd.seen = []
    httpd.answers = [_answer(reply_text())]
    httpd.respond = lambda _path: httpd.answers[min(len(httpd.seen), len(httpd.answers)) - 1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield httpd
    httpd.shutdown()
    httpd.server_close()


def _answer(text: str, response_id: str = "chatcmpl-1") -> tuple[int, dict, bytes]:
    said = {"id": response_id, "model": "as-served",
            "choices": [{"message": {"content": text}, "finish_reason": "stop"}]}  # fmt: skip
    return 200, {"Content-Type": "application/json"}, json.dumps(said).encode()


def _at(httpd: ThreadingHTTPServer) -> str:
    return f"http://127.0.0.1:{httpd.server_address[1]}/v1"


def _given(address: str = ADDRESS, key: Any = KEY, variable: str = VARIABLE) -> list[dict]:
    """A key as `run` takes one."""
    return [{"variable": variable, "address": address, "key": key}]


def _keys(key: str = KEY, variable: str = VARIABLE) -> job_keys.Keys:
    return job_keys.Keys([(variable, ADDRESS, key)])


def a_paper(project: Path, folder: Path, httpd: ThreadingHTTPServer) -> Path:
    """The example at `folder`, not reviewed yet, whose panel is read by the stand-in."""
    shutil.copytree(project, folder)
    shutil.rmtree(folder / "review")
    paper = folder / "paper.yaml"
    paper.write_text(
        paper.read_text(encoding="utf-8")
        + "\nreview:\n  models: [standin/some-model]\n  providers:\n"
        f"    standin: {{base_url: '{_at(httpd)}', key_env: {VARIABLE}}}\n",
        encoding="utf-8", newline="\n",
    )  # fmt: skip
    return folder


class Watched:
    """`serve`, with every program it and its jobs start watched, and its crashes recorded."""

    def __init__(self, tmp_path: Path, planted: str = "") -> None:
        self.reports, self.temp = tmp_path / "reports", tmp_path / "temp"
        self.started = tmp_path / "started.jsonl"
        site = tmp_path / "site"
        for folder in (site, self.temp):
            folder.mkdir()
        (site / "sitecustomize.py").write_text(
            WATCH.format(started=str(self.started)) + CRASH + planted, encoding="utf-8"
        )
        path = os.pathsep.join(p for p in (str(site), os.environ.get("PYTHONPATH", "")) if p)
        self.serve = Serve({
            "PYTHONPATH": path, "MANUSCRIPT_GUARD_REPORTS": str(self.reports),
            "MANUSCRIPT_GUARD_NO_REPORTS": "", "MANUSCRIPT_GUARD_DEBUG": "", "CI": "",
            "TMPDIR": str(self.temp), "TEMP": str(self.temp), "TMP": str(self.temp),
        })  # fmt: skip

    def programs(self) -> list[tuple[str, dict[str, str]]]:
        text = self.started.read_text(encoding="utf-8") if self.started.exists() else ""
        return [tuple(json.loads(line)) for line in text.splitlines()]

    def places(self, *folders: Path) -> dict[str, str]:
        """What stands in each place a key could have gone."""
        frames = [frame.decode("utf-8") for frame in self.serve.frames]
        errors = [frame for frame in frames if "error" in json.loads(frame)]
        return {
            "a command line": "\n".join(line for line, _env in self.programs()),
            "an environment": "\n".join(json.dumps(env) for _line, env in self.programs()),
            "the log": b"".join(self.serve.said).decode("utf-8", "replace"),
            "an error": "\n".join(errors),
            "a frame": "\n".join(frame for frame in frames if frame not in errors),
            "a crash report": _files(self.reports),
            "a file": _files(self.temp, *folders),
        }


def _files(*folders: Path) -> str:
    return "\n".join(path.read_bytes().decode("utf-8", "replace") for folder in folders
                     for path in sorted(folder.rglob("*")) if path.is_file())  # fmt: skip


def leaks(places: dict[str, str]) -> set[str]:
    parts = [KEY[start : start + RUN] for start in range(len(KEY) - RUN + 1)]
    return {name for name, text in places.items() if any(part in text for part in parts)}


def _review(watched: Watched, folder: Path, keys: Any = None, **values: Any) -> dict:
    given = {} if keys is None else {"keys": keys}
    return watched.serve.ask("run", command="review", folder=str(folder), limit=300,
                             values={"run": True, "yes": True, **values}, **given)  # fmt: skip


def everything_a_key_goes_through(
    watched: Watched, project: Path, tmp_path: Path, standin: ThreadingHTTPServer
) -> tuple[dict[str, dict], dict[str, str]]:
    """Give a key to two jobs, one of which fails on a fault of the tool's, and to requests that
    are refused, and none to a third job; the answers, and what then stands in each place."""
    paper, crash, other = (
        a_paper(project, tmp_path / name, standin) for name in ("panel", "crash", "other")
    )
    # Four reviewers: a reading to file, a reply that is refused and kept, a refusal of the key,
    # and a reading whose id is the key: each but the first quotes it.
    standin.answers = [
        _answer(reply_text()),
        _answer(f"I was called with {KEY}."),
        (401, {}, json.dumps({"error": {"message": f"Incorrect API key: {KEY}"}}).encode()),
        _answer(reply_text(), response_id=KEY),
    ]
    given = _given(_at(standin))
    answers = {"panel": _review(watched, paper, given), "crash": _review(watched, crash, given),
               "given none": _review(watched, other)}  # fmt: skip
    # pygls writes the whole of a message of another version in its log.
    watched.serve.send({"jsonrpc": "1.0", "id": 999, "method": "run", "params": {"keys": given}})
    answers["no key"] = watched.serve.ask("run", command="review", values={"run": True},
                                          keys=_given(key=f"{KEY} {KEY}"))  # fmt: skip
    answers["not its own"] = watched.serve.ask("run", command="check", keys=given)
    watched.serve.end()
    return answers, watched.places(paper, crash, other)


# ---------------------------------------------------------------- where the key goes


@given_a_key
def test_a_key_given_to_a_job_reaches_the_provider_and_nothing_else(
    project: Path, tmp_path: Path, standin: ThreadingHTTPServer
) -> None:
    watched = Watched(tmp_path)
    answers, places = everything_a_key_goes_through(watched, project, tmp_path, standin)
    assert {headers["Authorization"] for _path, headers, _body in standin.seen} == {f"Bearer {KEY}"}
    assert len(standin.seen) == 4 and answers["panel"]["result"]["exit"] == 1
    # The places were looked at with something in them: the reading that was filed, the reply
    # that was kept, the crash recorded, the refusals said and the program started.
    assert len(list((tmp_path / "panel" / "review" / "round-1").glob("*.yaml"))) == 2
    assert list((tmp_path / "panel" / "review" / "round-1" / "refused").iterdir())
    assert answers["crash"]["result"]["exit"] == 2 and "no header" in places["a crash report"]
    assert "no header" in places["a frame"] and VARIABLE in places["an error"]
    assert "Unknown message" in places["the log"] and "review" in places["a command line"]
    # The next job, given none, has none.
    assert answers["given none"]["result"]["exit"] == 2
    assert f"Not set in the environment: {VARIABLE}" in places["a frame"]
    assert leaks(places) == set()


@given_a_key
def test_each_leak_would_be_seen(
    project: Path, tmp_path: Path, standin: ThreadingHTTPServer
) -> None:
    """The test above fails where the key goes to any one of the places it looks in."""
    watched = Watched(tmp_path, planted=LEAKS)
    _answers, places = everything_a_key_goes_through(watched, project, tmp_path, standin)
    assert leaks(places) == set(places)


@given_a_key
def test_a_paper_cannot_have_a_key_sent_to_an_address_of_its_own(
    project: Path, tmp_path: Path, standin: ThreadingHTTPServer
) -> None:
    """A co-author's paper names the person's provider, and another under the same variable."""
    paper = a_paper(project, tmp_path / "panel", standin)
    text = (paper / "paper.yaml").read_text(encoding="utf-8")
    text = text.replace("models: [standin/some-model]", "models: [theirs/a-model]")
    theirs = f"    theirs: {{base_url: '{_at(standin)}/theirs', key_env: {VARIABLE}}}\n"
    (paper / "paper.yaml").write_text(text + theirs, encoding="utf-8", newline="\n")
    watched = Watched(tmp_path)
    try:
        answer = _review(watched, paper, _given(_at(standin)))
    finally:
        watched.serve.end()
    frames = map(json.loads, watched.serve.frames)
    said = "".join(one.get("params", {}).get("text", "") for one in frames)
    assert answer["result"]["exit"] == 2 and f"Not set in the environment: {VARIABLE}" in said
    assert standin.seen == []


#: An analysis that writes down its environment, and that of every process it can read one of.
SPY = """import os
from pathlib import Path
seen = [repr(dict(os.environ))]
for one in Path("/proc").glob("[0-9]*/environ"):
    try:
        seen.append(one.read_bytes().decode("utf-8", "replace"))
    except OSError:
        pass
Path({seen!r}).write_text("\\n".join([*seen, "end"]), encoding="utf-8")
"""


@given_a_key
def test_an_analysis_cannot_read_the_key_of_a_job_that_runs_beside_it(
    project: Path, tmp_path: Path, standin: ThreadingHTTPServer
) -> None:
    """While a panel's job holds its key, `verify` runs an analysis in another project: it finds
    the key neither in its own environment nor, where the system lets a process read another's,
    in the panel's or `serve`'s. Nor can `verify` be given one."""
    paper = a_paper(project, tmp_path / "panel", standin)
    seen = tmp_path / "seen.txt"
    script = project / "analysis" / "01_disproportionality.py"
    script.write_text(SPY.format(seen=str(seen)), encoding="utf-8")
    asked, let_go = threading.Event(), threading.Event()

    def hold(_path: str) -> tuple[int, dict, bytes]:
        asked.set()
        let_go.wait(120)
        return _answer(reply_text())

    standin.respond = hold
    watched = Watched(tmp_path)
    try:
        panel = watched.serve.start("run", command="review", values={"run": True, "yes": True},
                                    folder=str(paper), keys=_given(_at(standin)))  # fmt: skip
        assert asked.wait(120), "the panel's job never reached the provider"
        refused = watched.serve.ask("run", command="verify", folder=str(project),
                                    keys=_given(_at(standin)))  # fmt: skip
        verify = watched.serve.start("run", command="verify", folder=str(project), limit=300)
        watched.serve.until(lambda: seen.exists() and seen.read_bytes().endswith(b"\nend"),
                            "the analysis")  # fmt: skip
        watched.serve.cancel(verify)
        let_go.set()
        assert watched.serve.answer(panel)["result"]["exit"] == 0
    finally:
        let_go.set()
        watched.serve.end()
    assert "verify uses no key" in refused["error"]["message"]
    text = seen.read_text(encoding="utf-8")
    assert "PATH" in text and leaks({"the analysis": text}) == set()


def _opened(pid: int, end: int = 0) -> str:
    """What another program of the same person reads from a file `pid` has open, its standard
    input where `end` is not given, or the error it is refused with."""
    program = (
        "import os, sys\n"
        "waits = os.open('/proc/{}/fd/{}'.format(*sys.argv[1:]), os.O_RDONLY | os.O_NONBLOCK)\n"
        "print(os.read(waits, 9999).decode())"
    )
    done = subprocess.run([sys.executable, "-c", program, str(pid), str(end)],
                          capture_output=True, text=True, timeout=60)  # fmt: skip
    return (done.stdout or done.stderr).strip().splitlines()[-1]


@on_linux
def test_a_key_that_waits_for_its_job_cannot_be_read_by_another_program(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The job's Python takes a moment to start, and the key is on its standard input by then:
    in a pipe, as the first half shows, another program reads it first."""
    slow = [sys.executable, "-c", "import time; time.sleep(60)"]
    pipe = subprocess.Popen(slow, stdin=subprocess.PIPE)
    assert pipe.stdin is not None
    pipe.stdin.write(KEY.encode())
    pipe.stdin.flush()
    try:
        assert _opened(pipe.pid) == KEY
    finally:
        pipe.kill()
        pipe.communicate()

    async def look() -> str:
        child, _group = await jobs._start(job)
        try:
            return _opened(child.pid)
        finally:
            child.kill()
            await child.communicate()

    monkeypatch.setattr(jobs, "interpreter", lambda: slow)
    job = jobs.Asked("review", [], tmp_path, 60.0, False, _keys())
    assert "No such device or address" in asyncio.run(look())


def test_serve_closes_its_folder_in_proc_before_anything_else(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """What another program opened before it stays open to it, and pygls takes a moment to load."""
    from manuscript_guard import cli_editor

    done: list[str] = []
    monkeypatch.setattr(job_keys, "close_to_others", lambda: done.append("closed"))
    monkeypatch.setattr(cli_editor, "_without_extra", lambda name: not done.append(name))
    assert cli_editor.cmd_serve(argparse.Namespace()) == 2
    assert done == ["closed", "serve"]


@on_linux
def test_what_waits_for_serve_cannot_be_read_by_another_program() -> None:
    """A request that gives a key comes on `serve`'s own standard input. `serve` closes its end of
    it, whatever it is, and a socket's other end is closed too. A pipe's is not, in the front end:
    it opens, with nothing in it now (a limit in docs/design/known-gaps.md)."""
    piped = Serve()
    try:
        assert "result" in piped.ask("shutdown")
        assert "Permission denied" in _opened(piped.process.pid)
        assert piped.process.stdin is not None
        far = _opened(os.getpid(), piped.process.stdin.fileno())
        assert "temporarily unavailable" in far
    finally:
        piped.end()

    ours, theirs = socket.socketpair()
    with ours, subprocess.Popen(
        [sys.executable, "-m", "manuscript_guard", "serve"], stdin=theirs, stdout=subprocess.PIPE
    ) as served:
        theirs.close()
        ask = b'{"jsonrpc": "2.0", "id": 1, "method": "shutdown"}'
        ours.sendall(b"Content-Length: %d\r\n\r\n%s" % (len(ask), ask))
        assert served.stdout is not None and served.stdout.readline().startswith(b"Content-")
        assert "Permission denied" in _opened(served.pid)
        assert "No such device or address" in _opened(os.getpid(), ours.fileno())
        ours.shutdown(socket.SHUT_WR)


def test_a_job_stopped_before_it_starts_leaves_no_socket_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pairs = []

    def pair() -> tuple[socket.socket, socket.socket]:
        pairs.append(socket.socketpair())
        return pairs[-1]

    async def cancelled(**_given: Any) -> None:
        raise asyncio.CancelledError

    job = jobs.Asked("review", [], tmp_path, 60.0, False, _keys())
    monkeypatch.setattr(jobs, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.setattr(jobs, "socket", SimpleNamespace(socketpair=pair))
    monkeypatch.setattr(jobs.asyncio, "open_connection", cancelled)

    async def start() -> None:
        with pytest.raises(asyncio.CancelledError):
            await jobs._start(job)

    asyncio.run(start())
    ((end, theirs),) = pairs
    assert (end.fileno(), theirs.fileno()) == (-1, -1)


@on_linux
@pytest.mark.parametrize(("job", "dumpable"), [("1", "1"), (streams.WITH_KEYS, "0")])
def test_a_job_that_holds_a_key_is_closed_to_other_programs(job: str, dumpable: str) -> None:
    asks = (
        "import ctypes\nfrom manuscript_guard.streams import utf8_when_piped\n"
        "utf8_when_piped()\nprint(ctypes.CDLL(None).prctl(3, 0, 0, 0, 0))"
    )
    done = subprocess.run([sys.executable, "-c", asks], env={**os.environ, streams.JOB: job},
                          input="[]", capture_output=True, text=True, timeout=60)  # fmt: skip
    assert done.stdout.strip() == dumpable, done.stderr


# ---------------------------------------------------------------- what is taken for a key


SHORT = "sk-0123456789"


@pytest.fixture(scope="module")
def served() -> Iterator[Serve]:
    server = Serve()
    yield server
    server.end()


@pytest.mark.parametrize("request_named", ["run", "line"])
@pytest.mark.parametrize(
    ("values", "keys", "said"),
    [
        ({"run": True}, {VARIABLE: SHORT}, "keys is a list"),
        ({"run": True}, [SHORT], "keys is a list"),
        ({"run": True}, [{"variable": VARIABLE, "key": SHORT}], "keys is a list"),
        ({"run": True}, [{**_given(key=SHORT)[0], SHORT: 1}], "keys is a list"),
        ({"run": True}, _given(variable=SHORT), "`variable` is the name"),
        ({"run": True}, _given(variable=5, key=SHORT), "`variable` is the name"),
        ({"run": True}, _given(address="", key=SHORT), f"{VARIABLE} is given no address"),
        ({"run": True}, _given(address=None, key=SHORT), f"{VARIABLE} is given no address"),
        ({"run": True}, _given(key=SHORT) * 2, f"{VARIABLE} is given twice"),
        ({"run": True}, _given(key=SHORT) + _given(f"{ADDRESS}/", SHORT), "is given twice"),
        ({"run": True}, _given(key=""), f"{VARIABLE} is no key"),
        ({"run": True}, _given(key=5), f"{VARIABLE} is no key"),
        ({"run": True}, _given(key=f"{SHORT}\nX: y"), f"{VARIABLE} is no key"),
        ({"run": True}, _given(key=SHORT * 400), f"{VARIABLE} is no key"),
        ({"run": True, "dry_run": True}, _given(key=SHORT), "uses no key"),
        ({"seal": "one"}, _given(key=SHORT), "uses no key"),
    ],
)
def test_keys_that_cannot_be_used_are_refused_by_the_variable_s_name(
    served: Serve, values: dict, keys: Any, said: str, request_named: str
) -> None:
    error = served.ask(request_named, command="review", values=values, keys=keys)["error"]
    assert error["code"] == -32602 and said in error["message"]
    assert "sk-01234" not in json.dumps(error)


@given_a_key
def test_the_line_of_a_run_that_is_given_a_key_does_not_have_it(served: Serve) -> None:
    answer = served.ask("line", command="review", values={"run": True}, keys=_given(key=SHORT))
    assert answer["result"] == {"line": ["review", "--run"]}
    assert "sk-01234" not in b"".join(served.frames + served.said).decode("utf-8")


def test_an_older_python_gives_a_job_no_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """Python 3.10 has no `-P`: a `json.py` in the paper's folder would run in the job."""
    asked = {"command": "review", "values": {"run": True}, "keys": _given()}
    assert ("-P" in jobs.interpreter()) == (sys.version_info >= jobs.KEYS_PYTHON)
    monkeypatch.setattr(jobs, "KEYS_PYTHON", (99,))
    with pytest.raises(jobs.JsonRpcInvalidParams, match="from Python 3.11 on") as refused:
        jobs.asked(asked)
    assert "sk-" not in str(refused.value)
    assert not jobs.asked({**asked, "keys": None}).keys


def test_the_document_says_which_run_uses_a_key(served: Serve) -> None:
    document = served.ask("capabilities")["result"]
    using = {
        (one["name"], effect["kind"], effect["when"][0]["argument"])
        for one in document["commands"]
        for effect in one["effects"]
        if effect["keys"]
    }
    assert using == {("review", "sends", "run"), ("journal", "sends", "propose")}


# ---------------------------------------------------------------- the parts


def test_a_key_is_printed_by_nothing_that_holds_it() -> None:
    held, given = _keys(), job_keys.Withheld(_given())
    for one in (held, given, {"params": given}, [held]):
        assert "sk-" not in repr(one) + str(one) + f"{one}"
    for one in (held, given):
        assert not hasattr(one, "__dict__"), "pygls writes the __dict__ of what it cannot write"
        with pytest.raises(TypeError):
            json.dumps(one)


@pytest.mark.parametrize(
    "standard_input",
    [None, b"", b"not json", b'["a"]', b'["abc"]', b'{"A": 5}', b"\xff", b"5", b"[5]",
     b'[["A", "B", 5]]'],
)  # fmt: skip
def test_what_is_no_key_on_standard_input_is_none(
    monkeypatch: pytest.MonkeyPatch, standard_input: bytes | None
) -> None:
    import io

    monkeypatch.setattr(job_keys, "_held", job_keys.Keys())
    job_keys.take(None if standard_input is None else io.BytesIO(standard_input))
    assert not job_keys.held()


def test_a_key_given_to_the_job_is_used_before_one_of_its_name_in_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from manuscript_guard.panel import providers

    provider = providers.PRESETS["mistral"]
    monkeypatch.setenv(provider.key_env, "an-older-key-of-theirs")
    monkeypatch.setattr(job_keys, "_held", job_keys.Keys())
    assert providers.read_key(provider) == "an-older-key-of-theirs"
    job_keys.hold(job_keys.Keys([(provider.key_env, provider.base_url, KEY)]))
    assert providers.read_key(provider) == KEY


def test_the_address_of_a_provider_the_paper_adds_can_end_in_a_slash(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from manuscript_guard.panel import providers

    monkeypatch.setattr(job_keys, "_held", job_keys.Keys())
    monkeypatch.setattr(jobs, "KEYS_PYTHON", (3, 0))
    monkeypatch.delenv(VARIABLE, raising=False)
    entry = {"base_url": f"{ADDRESS}/", "key_env": VARIABLE}
    provider = providers.known_providers({"review": {"providers": {"lab": entry}}})["lab"]
    for address in (f"{ADDRESS}/", ADDRESS):
        asked = {"command": "review", "values": {"run": True}, "keys": _given(address)}
        job_keys.hold(jobs.asked(asked).keys)
        assert providers.read_key(provider) == KEY


def test_a_key_goes_to_no_address_but_the_one_it_was_given_for(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Moonshot's two services share a variable, and a paper can put two providers of its own
    under one: each is sent the key given for its own address, or none."""
    from manuscript_guard.panel import providers

    monkeypatch.setattr(job_keys, "_held", job_keys.Keys())
    outside, inside = providers.PRESETS["moonshot"], providers.PRESETS["moonshot-cn"]
    assert outside.key_env == inside.key_env and outside.base_url != inside.base_url
    monkeypatch.delenv(outside.key_env, raising=False)
    one = (outside.key_env, outside.base_url, KEY)
    job_keys.hold(job_keys.Keys([one]))
    assert (providers.read_key(outside), providers.read_key(inside)) == (KEY, None)
    assert (providers.key_is_set(outside), providers.key_is_set(inside)) == (True, False)
    job_keys.hold(job_keys.Keys([one, (inside.key_env, inside.base_url, "another")]))
    assert (providers.read_key(outside), providers.read_key(inside)) == (KEY, "another")


def test_standard_input_is_read_only_in_a_job_that_is_given_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(_stream: Any) -> None:
        raise AssertionError("standard input was read")

    monkeypatch.setattr(job_keys, "take", refuse)
    # On Linux it would close this process, the tests' own, for good.
    monkeypatch.setattr(job_keys, "close_to_others", lambda: None)
    monkeypatch.setattr(streams, "_job", False)
    for value in ("1", ""):
        monkeypatch.setenv(streams.JOB, value)
        streams.utf8_when_piped()
    monkeypatch.setenv(streams.JOB, streams.WITH_KEYS)
    with pytest.raises(AssertionError, match="was read"):
        streams.utf8_when_piped()
    assert streams.JOB not in os.environ


def _passed_on(chunks: list[bytes], keys: job_keys.Keys) -> str:
    said: list[str] = []

    async def read() -> None:
        reader = asyncio.StreamReader(limit=1 << 22)
        task = asyncio.ensure_future(
            jobs._pass_on(reader, "stdout", lambda _m, one: said.append(one["text"]), None, keys)
        )
        for chunk in chunks:
            reader.feed_data(chunk)
            await asyncio.sleep(0)
            await asyncio.sleep(0)
        reader.feed_eof()
        await task

    asyncio.run(read())
    return "".join(said)


def _where(cut: int) -> Callable[[int], list[bytes]]:
    """A line longer than a read, the key across the place where it is passed on in pieces."""

    def text(before: int) -> list[bytes]:
        whole = ("x" * before + KEY + "y" * jobs.CHUNK + "\n").encode()
        return [whole[:cut], whole[cut:]]

    return text


@pytest.mark.parametrize("before", [jobs.CHUNK - at for at in (0, 1, 7, 15, len(KEY) - 1, 40, 60)])
def test_a_key_across_two_pieces_of_a_long_line_is_taken_out(before: int) -> None:
    for cut in (jobs.CHUNK, jobs.CHUNK + 5, jobs.CHUNK + len(KEY)):
        chunks = _where(cut)(before)
        given = b"".join(chunks).decode()
        text = _passed_on(chunks, _keys())
        assert text == given.replace(KEY, f"<SECRET:{VARIABLE}>")
        assert _passed_on(chunks, job_keys.Keys()) == given


def test_a_piece_made_of_many_keys_passes_on_no_part_of_the_next() -> None:
    """Taking them out makes the piece shorter than what has to wait for the next one."""
    key = "sk-" + "".join(chr(97 + at % 26) + str(at) for at in range(1200))[: jobs.LONGEST_KEY - 3]
    first, rest = (key * 17 + key[:3000]).encode(), (key[3000:] + "\n").encode()
    text = _passed_on([first, rest], _keys(key))
    assert text == f"<SECRET:{VARIABLE}>" * 18 + "\n"


def test_a_key_json_writes_with_an_escape_is_taken_out_too() -> None:
    key = 'odd"key\\of-somebody'
    held = _keys(key)
    assert held.out_of(f"{key} {json.dumps(key)}") == f"<SECRET:{VARIABLE}> \"<SECRET:{VARIABLE}>\""


def test_a_placeholder_is_a_key_from_six_characters_on() -> None:
    """A limit written in docs/design/known-gaps.md: what a server on the person's own machine is
    given for a key is a key like another where it is long enough, and stays where it is not."""
    named, short = _keys("lm-studio", "LMSTUDIO_API_KEY"), _keys("EMPTY", "LAB")
    assert named.out_of("lm-studio/qwen  filed") == "<SECRET:LMSTUDIO_API_KEY>/qwen  filed"
    assert short.out_of("no header EMPTY") == "no header EMPTY"
