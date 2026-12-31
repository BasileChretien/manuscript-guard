"""A command run through `serve` as a job: the command line the terminal would run, in a process
of its own.

`run` takes a command's name and the values a person filled in on its screen, writes the command
line from them as `arguments.command_line` does, and runs `<serve's Python> -m manuscript_guard
<line>` in the folder the request names (`interpreter`), in serve's own environment
(`_environment`). One request is one job (Basile, 2026-12-19): the answer comes when the command
ends, with its exit status, the line it ran and, where it was given `--json`, what it printed,
parsed. As it runs, what it prints comes in `job/output` notifications, and the steps `audit`
and `compare` say (`auditing.progress`) in `job/step` notifications, each naming the request by
its `id`.

Its standard input is closed: nobody is at a prompt, as under a script, so a command that would
ask the person refuses or takes no, and names the flag that says yes. The front end asks the
person on its own screen and gives the flag only on their yes (Basile, 2026-12-19).

`keys` gives one job the keys it needs, each by the variable it is read from at the terminal
and the address it may be sent to. They go to that job alone, over its standard input, which is
then closed: not in the environment, which an analysis `verify` runs inherits and another
program of the person's can read, nor on the command line (`job_keys`). Outside Windows that
input is a socket, since on Linux another program can open a pipe that waits to be read
(`_start`). They are taken only for a run the document says is done under a key
(`declared.Effect.keys`), and taken out of whatever the job prints.

A job in a folder where another is running is refused with `BUSY`, naming the one that runs
(Basile, 2026-12-19): two commands in one project can write the same files. So is one in a paper
where another `serve` runs a job. Where a tool that `mcp` gives an agent is running, the job waits
for that tool alone, saying so (`WAITING`), and goes before every other (`hold`). Jobs in
different folders run side by side.

The folder is looked for in a thread (`placed`): where it is on a computer that is off, Windows
takes most of a minute to say so, and no other request, a Stop least of all, waits for that.

`$/cancelRequest` stops the command and every program it started at once, as `build.latex` stops
LaTeX: a job object on Windows, a process group elsewhere, and there every process below the
command as well (`process_tree`). Inside the desktop app's package the job object does not hold
a program that is not the package's: the command holds each that can run long in one of its own
(`process_tree.start`), which ends with it. The answer is JSON-RPC's error -32800, once the
command has ended and, on Windows, all that its job object held when it was stopped, waiting
`ENDING` seconds at most for each of the two. A job runs for `LIMIT` seconds unless the request
gives its own `limit`; past it, it is stopped as a cancel stops it, and answered with `OVERRAN`.
A command ended so may leave a file it was writing half written, as one stopped at the terminal
does. Programs a command left running after it ended on its own are left as the terminal leaves
them.
"""

from __future__ import annotations

import asyncio
import codecs
import contextlib
import io
import json
import os
import signal
import socket
import stat
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from pygls.exceptions import JsonRpcException, JsonRpcInvalidParams

from manuscript_guard import job_keys, process_tree, streams
from manuscript_guard.auditing import progress
from manuscript_guard.doctor.daily import path_now
from manuscript_guard.serve import arguments

#: The notification of what a job printed: `{"id", "stream", "text"}`, a line at a time.
OUTPUT = "job/output"
#: The notification of a step a job says: `{"id", "step", "done", "total"}`.
STEP = "job/step"
#: The notification that a job waits for an agent's tool to end: `{"id", "command"}`.
WAITING = "job/waiting"
#: The notification that a job that waited has begun: `{"id"}`. One that did not wait says nothing.
BEGUN = "job/begun"
#: Seconds a job may run where the request gives no `limit`: no program the tool starts runs
#: without one. A job past it is stopped.
LIMIT = 6 * 3600
#: The most a request may give, as `verify --timeout` allows a script: well inside the 49 days
#: Windows can wait for a program.
MOST = 7 * 24 * 3600
#: The error a job in a folder where another runs is answered with.
BUSY = -32001
#: The error a job stopped at its limit is answered with.
OVERRAN = -32002
#: The error a request for a model is answered with where the folder is somebody else's paper
#: (`confidential`): the assistant's, for whatever model.
CONFIDENTIAL = -32006
#: The most characters a key may have: the longest a provider gives are a few hundred.
LONGEST_KEY = 4096
#: What a request gives for each key.
KEY_PARTS = {"variable", "address", "key"}
#: The first Python that has `-P` (`interpreter`). Before it a job takes a module from the paper's
#: folder before its own, and a `json.py` there would run in the process that holds the key.
KEYS_PYTHON = (3, 11)
#: How much of a stream is read at once; a longer line is passed on in pieces this long.
CHUNK = 1 << 16
#: Seconds the output of a job that has ended is still read: a program it left running may hold
#: its pipes open.
DRAIN = 5.0
#: Seconds a stopped job's programs are waited for, and then its command. Each has been told to
#: end, and ends as soon as what it asked of the system is done.
ENDING = 60.0


class Refused(JsonRpcException):
    """What serve refuses with a code of its own: a job it does not start (`BUSY`) or stopped at
    its limit (`OVERRAN`), or a save (`serve.texts`)."""


@dataclass(frozen=True)
class Found:
    """A folder that was looked for, and the paper it is in: the folder that holds `paper.yaml`,
    or itself where it is in none. Two folders of one paper have one text."""

    folder: Path
    paper: Path


#: The folders being looked for, each by the name a request gives it (`placed`).
_LOOKED_FOR: dict[Path, asyncio.Future[Found | Exception]] = {}


@dataclass(frozen=True)
class Asked:
    """A job as the request asks for it. `asked` leaves its folder as given, None where it is
    left out, and `placed` looks for it."""

    command: str
    line: list[str]
    folder: Path | None
    limit: float
    json: bool
    keys: job_keys.Keys = field(default_factory=job_keys.Keys)
    writes_text: bool = False
    paper: Path | None = None
    #: What the command prints goes to a model (`streams.FOR_A_MODEL`).
    for_a_model: bool = False


def _command(command: Any) -> dict[str, Any]:
    from manuscript_guard.serve import capabilities

    named = {one["name"]: one for one in capabilities.document()["commands"]}
    if not isinstance(command, str) or command not in named:
        raise JsonRpcInvalidParams(f"no command is named {command!r}")
    return named[command]


def _values(schema: dict[str, Any], values: Any) -> dict[str, Any]:
    from jsonschema import Draft202012Validator

    values = {} if values is None else values
    error = next(iter(Draft202012Validator(schema).iter_errors(values)), None)
    if error is not None:
        where = "/".join(str(part) for part in error.absolute_path) or "values"
        raise JsonRpcInvalidParams(f"{where}: {error.message}")
    return values


def _read_as_asked(line: list[str], schema: dict[str, Any], values: dict[str, Any]) -> None:
    """Refuse a value the parser would read as an option: `--lookup` among `--against`'s had an
    audit send the references of a paper, where nobody had been asked. The parser itself is
    asked, since `- Female`, a row's label, and `-0.5` are values to it and `--lookup` is not."""
    from manuscript_guard.cli import build_parser

    several = {dest: value for dest, value in values.items()
               if value and "option" in schema["properties"][dest]["x-argv"]
               and schema["properties"][dest]["type"] == "array"}  # fmt: skip
    opening = [f"{dest}: {one!r}" for dest, value in several.items() for one in value
               if str(one).startswith("-")]  # fmt: skip
    if not opening:
        return
    try:
        # `-h` among the values prints the help, and standard output is the front end's.
        unseen = io.StringIO()
        with contextlib.redirect_stdout(unseen), contextlib.redirect_stderr(unseen):
            read = vars(build_parser().parse_args(line))
        if all(len(read[dest]) == len(value) for dest, value in several.items()):
            return
    except SystemExit:
        pass
    raise JsonRpcInvalidParams(f"{', '.join(opening)} would be read as an option")


def folder_of(given: Any) -> Path | None:
    """The folder a request names, still to be looked for, or None where it names none."""
    if given is not None and not isinstance(given, str):
        raise JsonRpcInvalidParams(f"the folder {given!r} is not a folder")
    return None if given is None else Path(given)


def _look(folder: Path) -> Path | Exception:
    """Where `folder` is, or what to say to a request that no job can run there."""
    none = JsonRpcInvalidParams(f"the folder {str(folder)!r} is not a folder")
    try:
        # Not `is_dir`, which says no from Python 3.14 on, whatever the system says.
        return folder.resolve() if stat.S_ISDIR(folder.stat().st_mode) else none
    except (FileNotFoundError, NotADirectoryError, ValueError):
        return none
    except OSError as error:  # a network that is down, or a computer that takes no sign-in
        said = error.strerror or str(error)
        return JsonRpcInvalidParams(f"the folder {str(folder)!r} cannot be reached: {said}")
    except Exception as error:  # said to the request, which would otherwise wait for ever
        return error


def _in_paper(folder: Path) -> Found:
    """`folder`, with the paper it is in."""
    from manuscript_guard.contracts._schema import ContractError
    from manuscript_guard.contracts.project import find_root

    try:
        return Found(folder, find_root(folder))
    except (ContractError, OSError, RuntimeError, ValueError):
        return Found(folder, folder)


def _looked_for(folder: Path) -> asyncio.Future[Found | Exception]:
    """`folder` being looked for, in a thread. The thread is no executor's: Python waits for
    those before it ends. The look ends on the loop, so that no request comes between. What is
    wrong is given as a result: asyncio logs an error where each who waited was cancelled."""
    loop = asyncio.get_running_loop()
    found: asyncio.Future[Found | Exception] = loop.create_future()

    def end(where: Found | Exception) -> None:
        del _LOOKED_FOR[folder]  # the next request looks again, for what may have changed
        found.set_result(where)

    def look() -> None:
        looked = _look(folder)
        where = looked if isinstance(looked, Exception) else _in_paper(looked)
        with contextlib.suppress(RuntimeError):  # `serve` has ended meanwhile
            loop.call_soon_threadsafe(end, where)

    threading.Thread(target=look, daemon=True).start()
    _LOOKED_FOR[folder] = found  # once the thread has started: the system can refuse one
    return found


async def placed(job: Asked) -> Asked:
    """`job` with its folder found (`found`)."""
    where = await found(job.folder)
    return replace(job, folder=where.folder, paper=where.paper)


async def found(folder: Path | None) -> Found:
    """Where `folder` is, or `JsonRpcInvalidParams` where it is none. A folder left out is the
    one `serve` was started in, as it is. A cancel ends the wait, not the look, which nothing can
    stop: a folder that is still being looked for is not looked for again, and those who wait for
    it are answered in the order they asked."""
    if folder is None:
        return _in_paper(Path.cwd())
    where = await asyncio.shield(_LOOKED_FOR.get(folder) or _looked_for(folder))
    if isinstance(where, Exception):
        raise where
    return where


def _limit(given: Any) -> float:
    if given is None:
        return LIMIT
    if isinstance(given, bool) or not isinstance(given, (int, float)) or not 0 < given <= MOST:
        raise JsonRpcInvalidParams(f"the limit {given!r} is no number of seconds up to {MOST}")
    return float(given)


def keys_of(given: Any) -> job_keys.Keys:
    """The keys a request gives, each with the address it is for. What is wrong with them is said
    by the variable's name, and where that is no variable's name it is not said either: it may be
    the key."""
    from manuscript_guard.panel.providers import KEY_ENV, usable_key

    if isinstance(given, job_keys.Withheld):
        given = given.given
    if given is None:
        return job_keys.Keys()
    if not isinstance(given, list) or not all(
        isinstance(one, dict) and one.keys() == KEY_PARTS for one in given
    ):
        raise JsonRpcInvalidParams("keys is a list, each {variable, address, key}")
    held: dict[tuple[str, str], str] = {}
    for name, address, key in ((one["variable"], one["address"], one["key"]) for one in given):
        if not isinstance(name, str) or not KEY_ENV.fullmatch(name):
            raise JsonRpcInvalidParams("keys: `variable` is the name of the one the key is read "
                                       "from at the terminal: upper-case letters, digits and "
                                       "_")  # fmt: skip
        if not isinstance(address, str) or not address:
            raise JsonRpcInvalidParams(f"keys: {name} is given no address, the provider's "
                                       "`base_url`")  # fmt: skip
        address = address.rstrip("/")  # as `providers` reads a `base_url`
        if (name, address) in held:
            raise JsonRpcInvalidParams(f"keys: {name} is given twice for one address")
        if not isinstance(key, str) or not 0 < len(key) <= LONGEST_KEY or not usable_key(key):
            raise JsonRpcInvalidParams(f"keys: what is given for {name} is no key: it is empty, "
                                       "too long, or holds a space, a line break or a "
                                       "character outside ASCII")  # fmt: skip
        held[name, address] = key
    return job_keys.Keys((*place, key) for place, key in held.items())


def _keys(given: Any, command: dict[str, Any], values: dict[str, Any]) -> job_keys.Keys:
    """The keys the request gives, for a run that uses one."""
    from manuscript_guard.serve import declared

    keys = keys_of(given)
    if keys and not any(one.get("keys") for one in declared.applying(command, values)):
        raise JsonRpcInvalidParams(f"keys: this run of {command['name']} uses no key, so it is "
                                   "given none")  # fmt: skip
    if keys and sys.version_info < KEYS_PYTHON:
        raise JsonRpcInvalidParams("keys: a job is given one from Python 3.11 on, and this engine "
                                   "runs on an older one, where a file in the paper's folder can "
                                   "take the place of a module of its own")  # fmt: skip
    return keys


def asked(params: Any, request: str = "run") -> Asked:
    """The job a request asks for, by the name of the `request` (`run`, or `line`, which starts
    none), or `JsonRpcInvalidParams` saying what is wrong with it. Its folder is still to be
    looked for (`placed`)."""
    from manuscript_guard.serve import declared

    if not isinstance(params, dict):
        raise JsonRpcInvalidParams(
            f"{request} takes an object: {{command, values, folder, limit, keys}}")  # fmt: skip
    command = _command(params.get("command"))
    schema = command["arguments"]
    values = _values(schema, params.get("values"))
    line = arguments.command_line(params["command"], schema, values)
    _read_as_asked(line, schema, values)
    flag = next((dest for dest, prop in schema["properties"].items()
                 if prop["x-argv"].get("option") == "--json"), None)  # fmt: skip
    gives_json = flag is not None and values.get(flag) is True
    return Asked(params["command"], line, folder_of(params.get("folder")),
                 _limit(params.get("limit")), gives_json,
                 _keys(params.get("keys"), command, values),
                 declared.writes_text(params["command"], values))  # fmt: skip


def for_a_model(params: Any) -> Asked:
    """`asked`, for a command whose answer goes to a model. Every tool of an agent and of the
    app's assistant comes here, and no request can say it or leave it out: the command then
    reads nothing of somebody else's paper (`confidential`)."""
    return replace(asked(params), for_a_model=True)


def interpreter() -> list[str]:
    """What runs the command: serve's own Python, with `-P` from 3.11, so that `-m` does not put
    the folder first on the module path and a project's `yaml.py` is not imported for PyYAML,
    which the `manuscript-guard` script does not do either. It is an option of this
    interpreter's, not `PYTHONSAFEPATH` in the environment, which every program the command
    starts would inherit: a script `verify` runs would no longer find the module beside it."""
    safe = ["-P"] if sys.version_info >= (3, 11) else []
    return [sys.executable, *safe, "-m", "manuscript_guard"]


def _environment(says: str = "1") -> dict[str, str]:
    # serve's own, as the terminal's would be, with `streams.JOB`: the command takes it out of
    # its environment before it starts anything, then writes UTF-8 to its pipes and says its
    # steps. Not PYTHONIOENCODING, which every program the command starts would inherit: an
    # analysis that prints a character its own encoding lacks would pass `verify` here and fail
    # it at the terminal (round 3 of #1192). On Windows PATH has what an installer has added
    # since serve started, at its end, as a terminal opened now would: an app that has just
    # installed pandoc can build with it. A key the job is given is not here: `streams.JOB` says
    # only that it comes on standard input.
    environment = {**os.environ, streams.JOB: says}
    now = path_now()
    if now is not None:
        environment["PATH"] = _with(environment.get("PATH", ""), now)
    return environment


def _with(path: str, now: str) -> str:
    """`path`, then each folder of `now` it does not have."""
    has = {os.path.normcase(folder.rstrip("\\/")) for folder in path.split(os.pathsep)}
    new = [folder for folder in now.split(os.pathsep)
           if folder and os.path.normcase(folder.rstrip("\\/")) not in has]  # fmt: skip
    return os.pathsep.join([*([path] if path else []), *new])


async def _start(job: Asked) -> tuple[asyncio.subprocess.Process, process_tree.Job | None]:
    windows = sys.platform == "win32"
    says = streams.FOR_A_MODEL if job.for_a_model else streams.WITH_KEYS if job.keys else "1"
    ours: asyncio.StreamWriter | None = None
    end: socket.socket | None = None
    theirs: socket.socket | None = None
    if job.keys and not windows:
        # Not a pipe: the keys wait in it while the job's Python starts, and on Linux any program
        # of the same person can open `/proc/<pid>/fd/0` and read them first. A socket cannot be
        # opened there (the security review of #1252).
        end, theirs = socket.socketpair()
    try:
        if end is not None:
            _reader, ours = await asyncio.open_connection(sock=end)
        child = await asyncio.create_subprocess_exec(
            *interpreter(), *job.line,
            cwd=job.folder, env=_environment(says),
            stdin=theirs or (subprocess.PIPE if job.keys else subprocess.DEVNULL),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            creationflags=subprocess.CREATE_NO_WINDOW if windows else 0,
            start_new_session=not windows,
        )  # fmt: skip
    except BaseException:
        if ours is not None:
            ours.close()
        elif end is not None:
            end.close()
        raise
    finally:
        if theirs is not None:
            theirs.close()
    _hand_over(ours or child.stdin, job.keys)
    group = None
    if windows:
        # A job object that ends nothing when it is closed: a program the command opened for
        # the person, a browser, stays open once the command has ended.
        group = process_tree.Job(kill_on_close=False)
        group.take(child._transport.get_extra_info("subprocess"))  # type: ignore[attr-defined]
    return child, group


def _hand_over(standard_input: asyncio.StreamWriter | None, keys: job_keys.Keys) -> None:
    """Write the job's keys on its standard input and close it. Nothing is waited for: a job
    that ended before it read them needs none."""
    if standard_input is not None:
        with contextlib.suppress(OSError):
            standard_input.write(keys.as_sent())
            standard_input.close()


async def _stop(child: asyncio.subprocess.Process, group: process_tree.Job | None) -> None:
    """Stop the command and every program it started, and wait until it has ended, and on
    Windows until they all have: one that was writing would write on after the answer. A command
    that has ended already is not stopped, and what it left is not waited for."""
    # What a command that has ended on its own left running, a browser for one, is left.
    if child.returncode is None:
        if group is not None:
            process = child._transport.get_extra_info("subprocess")  # type: ignore[attr-defined]
            until = time.monotonic() + ENDING
            group.end(process)
            while group.running() and time.monotonic() < until:
                await asyncio.sleep(0.02)
                # Again, for a program that was being started as the others were ended.
                group.end(process)
        else:
            # Listed and stopped with no await between: a second cancel, from `exit` after a
            # cancel, would otherwise end this stop before anything is stopped.
            below = process_tree.descendants(child.pid)
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(child.pid, signal.SIGKILL)
            for one in below:
                with contextlib.suppress(ProcessLookupError, PermissionError):
                    os.kill(one, signal.SIGKILL)
    with contextlib.suppress(asyncio.TimeoutError):
        await asyncio.wait_for(child.wait(), ENDING)


def _step(text: str) -> dict[str, Any] | None:
    """The step a line of standard error holds, or None for a line of the command's own."""
    if not text.startswith(progress.MARK):
        return None
    try:
        said = json.loads(text[len(progress.MARK) :])
    except ValueError:
        return None
    if not (isinstance(said, dict) and isinstance(said.get("step"), str)):
        return None
    return {"step": said["step"], "done": said.get("done", 0), "total": said.get("total", 0)}


def _said(text: str, name: str, say, kept: list[str] | None) -> None:
    step = _step(text.rstrip("\r\n")) if name == "stderr" else None
    if step is not None:
        say(STEP, step)
        return
    say(OUTPUT, {"stream": name, "text": text})
    if kept is not None:
        kept.append(text)


async def _pass_on(stream: asyncio.StreamReader, name: str, say, kept: list[str] | None,
                   keys: job_keys.Keys | None = None) -> None:  # fmt: skip
    """Pass on what the command writes to `stream` as it comes, a line at a time, and a line
    longer than `CHUNK` in pieces, with the job's keys taken out: an error's words can quote
    one. What may be the start of a key at the end of a piece waits for the next."""
    keys = keys or job_keys.Keys()
    waits = max(keys.longest - 1, 0)
    decoder = codecs.getincrementaldecoder("utf-8")("replace")
    held = ""
    while True:
        chunk = await stream.read(CHUNK)
        held += decoder.decode(chunk, final=not chunk)
        pieces = held.split("\n")
        held = pieces.pop()
        texts = [keys.out_of(piece) + "\n" for piece in pieces]
        if held and (not chunk or len(held) >= CHUNK + waits):
            held = keys.out_of(held)
            # Taking keys out can leave less than has to wait: then nothing is passed on yet.
            end = max(len(held) - waits, 0) if chunk else len(held)
            if end:
                texts.append(held[:end])
                held = held[end:]
        for text in texts:
            _said(text, name, say, kept)
        if not chunk:
            return


async def _read_both(readers: list[asyncio.Task]) -> None:
    """Wait for the readers, for `DRAIN` seconds at most once the command has ended."""
    _done, left = await asyncio.wait(readers, timeout=DRAIN)
    for reader in left:
        reader.cancel()


async def run(job: Asked, say) -> dict[str, Any]:
    """Run `job`, passing on what it prints with `say(method, params)`, and answer when it has
    ended. A cancel stops it, and so does its limit."""
    child, group = await _start(job)
    kept: list[str] | None = [] if job.json else None
    assert child.stdout is not None and child.stderr is not None
    readers = [
        asyncio.ensure_future(_pass_on(child.stdout, "stdout", say, kept, job.keys)),
        asyncio.ensure_future(_pass_on(child.stderr, "stderr", say, None, job.keys)),
    ]
    try:
        try:
            code = await asyncio.wait_for(child.wait(), job.limit)
        except asyncio.TimeoutError:
            await _stop(child, group)
            await _read_both(readers)
            said = f"{job.command} was stopped: it had not ended after {job.limit:g} s"
            raise Refused(said, OVERRAN, {"line": job.line}) from None
        await _read_both(readers)
    except asyncio.CancelledError:
        await _stop(child, group)
        await _read_both(readers)
        raise
    finally:
        if group is not None:
            group.close()
    printed = None
    if kept is not None:
        with contextlib.suppress(ValueError):
            printed = json.loads("".join(kept))
    return {"exit": code, "line": job.line, "json": printed}


def folder_key(folder: Path) -> str:
    """The folder as two jobs in it would both name it."""
    return os.path.normcase(str(folder))
