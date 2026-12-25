"""Every program the tool starts that can run long ends when the tool does (`process_tree`).

Inside the desktop app's package Windows starts a program that is not the package's outside it,
and takes it out of every job its parent was in: Stop ended the command's Python and said so,
while R went on writing in the paper's folder (Basile, 2026-12-24: "fix the engine"). None of
these tests needs a package: outside one, a program whose parent is ended by force goes on in
the same way.

Each test starts its programs itself and watches them by a handle, which stays theirs where
Windows gives their number to another; what still runs when a test ends is stopped by it.
"""

from __future__ import annotations

import io
import os
import signal
import subprocess
import sys
import time
from argparse import Namespace
from collections.abc import Callable, Iterator
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

import manuscript_guard
from manuscript_guard import process_tree

pytestmark = pytest.mark.skipif(
    sys.platform != "win32", reason="elsewhere the tool starts a program as it always has"
)

#: Seconds a program is given to start, and to have ended.
STARTS, ENDS = 90, 20
#: Seconds after which a program that is to go on is taken to have been left alone.
GOES_ON = 2

#: Says its process and that of a program it starts, then runs on.
RUNS = """import os, subprocess, sys, time
quiet = {{"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}}
below = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"], **quiet)
with open({said!r} + ".new", "w") as out:
    out.write(f"{{os.getpid()}} {{below.pid}}")
os.replace({said!r} + ".new", {said!r})
time.sleep(600)
"""
#: As `RUNS`, but it ends once it has said the program it leaves running.
LEAVES = RUNS.replace("{{os.getpid()}} ", "").replace("time.sleep(600)\n", "")

#: Starts a program that asks to leave the job, says its process or that it was refused, and stays.
ASKS_TO_LEAVE = """import os, subprocess, sys, time
try:
    said = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"],
                            creationflags=subprocess.CREATE_BREAKAWAY_FROM_JOB).pid
except PermissionError:
    said = "refused"
with open({said!r} + ".new", "w") as out:
    out.write(str(said))
os.replace({said!r} + ".new", {said!r})
time.sleep(600)
"""

#: Writes one large piece after another to the file it is given, and says its process in a file
#: beside it once it has begun.
WRITES = """import os, sys
held = bytes(128 << 20)
out = os.open(sys.argv[1], os.O_WRONLY | os.O_CREAT | os.O_BINARY)
os.write(out, held)
with open(sys.argv[1] + ".new", "w") as said:
    said.write(str(os.getpid()))
os.replace(sys.argv[1] + ".new", sys.argv[1] + ".pid")
while True:
    os.lseek(out, 0, 0)
    os.write(out, held)
"""


# ---------------------------------------------------------------- the places that start one


def _verify(script: Path, folder: Path) -> int:
    from manuscript_guard.verify import _run

    return _run(script, folder, None).returncode


def _vault(script: Path, folder: Path) -> int:
    from manuscript_guard.vault.run import execute

    command = [sys.executable, str(script)]
    return execute(command, folder, dict(os.environ), io.BytesIO())[0]


def _latex(script: Path, folder: Path) -> int:
    from manuscript_guard.build.latex import _run

    stopped, _said = _run([sys.executable, str(script)], folder, dict(os.environ))
    return int(stopped)


def _install(script: Path, folder: Path) -> int:
    from manuscript_guard.doctor.install import install
    from manuscript_guard.doctor.planning import Plan

    plan = Plan("Windows", "winget", commands=((sys.executable, str(script)),))
    return install(plan, home=folder, find_rscript=lambda: None, agreed=True)


SITES: dict[str, Callable[[Path, Path], int]] = {
    "verify": _verify, "vault": _vault, "latex": _latex, "install": _install,
}  # fmt: skip
#: Those that leave alone what a program left running when it ended; the LaTeX build ends it.
LEAVING = ("verify", "vault", "install")


def _browser(script: Path, folder: Path) -> None:
    """The page `report-issue` opens for the person, in a browser that is `script`."""
    from manuscript_guard import cli_setup
    from manuscript_guard.diagnostics import issue

    os.environ["BROWSER"] = f'"{Path(sys.executable).as_posix()}" "{script.as_posix()}" %s &'
    page = SimpleNamespace(search=None, shortened=False, new="https://example.org", short="")
    issue.links = lambda *_given: page
    cli_setup._say_report(SimpleNamespace(title="A fault", body="Said."), None, True)


def _daily(script: Path, folder: Path) -> None:
    """The day's update, in a Python that is `script`."""
    from manuscript_guard.doctor import daily

    python = folder / "python.bat"
    python.write_text(f'@"{sys.executable}" "{script}"\n', encoding="utf-8")
    sys.executable = str(python)
    environ = {daily.FOLDER: str(folder / "updates")}
    assert daily.start("check", Namespace(), folder, environ=environ, today=date(2026, 12, 24))


def _started_only(script: Path, folder: Path) -> None:
    """A program not waited for: it still runs when this process ends, which is once the test
    watches it. Ended before, it would have no process left to open."""
    process = process_tree.start([sys.executable, str(script)], cwd=folder)
    while not (folder / "watched").exists() and process.poll() is None:
        time.sleep(0.05)


OTHERS = {"browser": _browser, "daily": _daily, "started": _started_only}


def _engine() -> None:
    """What stands in for the tool's process: it starts `script` from one of the places above,
    then ends, or stays until it is ended."""
    place, then, script, folder = sys.argv[1:]
    {**SITES, **OTHERS}[place](Path(script), Path(folder))
    Path(folder, "came-back").touch()
    if then == "stays":
        time.sleep(600)


# ---------------------------------------------------------------- watching them


class Watched:
    """A program, by a handle to it."""

    def __init__(self, pid: int) -> None:
        import _winapi

        self._winapi = _winapi
        # SYNCHRONIZE and PROCESS_TERMINATE.
        self._handle = _winapi.OpenProcess(0x100000 | 0x1, False, pid)

    def ended(self, within: float) -> bool:
        waited = self._winapi.WaitForSingleObject(self._handle, int(within * 1000))
        return waited == self._winapi.WAIT_OBJECT_0

    def stop(self) -> None:
        if not self.ended(0):
            self._winapi.TerminateProcess(self._handle, 1)
        self._winapi.CloseHandle(self._handle)


class Scene:
    """A folder with a script in it, the tool's process that runs it, and what it started."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.watched: list[Watched] = []
        self.engine: subprocess.Popen | None = None

    def script(self, text: str) -> Path:
        script = self.folder / "script.py"
        script.write_text(text.format(said=str(self.folder / "said")), encoding="utf-8")
        return script

    def play(self, place: str, then: str, text: str) -> None:
        """Start the tool's process, and wait until the script has said what runs."""
        package = Path(manuscript_guard.__file__).resolve().parents[1]
        here = Path(__file__).resolve().parent
        self.engine = subprocess.Popen(
            [sys.executable, "-c", "from test_process_tree import _engine; _engine()",
             place, then, str(self.script(text)), str(self.folder)],
            env={**os.environ, "PYTHONPATH": os.pathsep.join([str(package), str(here)])},
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
        )  # fmt: skip
        self.wait_for("said")
        said = (self.folder / "said").read_text(encoding="utf-8")
        self.watched = [Watched(int(pid)) for pid in said.split()]
        (self.folder / "watched").touch()

    def wait_for(self, name: str) -> None:
        until = time.monotonic() + STARTS
        assert self.engine is not None
        while not (self.folder / name).exists():
            gone = self.engine.poll()
            # Asked again: it may have been written just before the process ended.
            assert gone is None or (self.folder / name).exists(), f"ended ({gone}), no {name}"
            assert time.monotonic() < until, f"no {name} after {STARTS} s"
            time.sleep(0.05)

    def end_by_force(self) -> None:
        """As the app's Stop ends the command, and as a crash does: `TerminateProcess`."""
        assert self.engine is not None and self.engine.poll() is None
        self.engine.kill()
        self.engine.wait(ENDS)


@pytest.fixture
def scene(tmp_path: Path) -> Iterator[Scene]:
    made = Scene(tmp_path)
    yield made
    if made.engine is not None:
        made.engine.kill()
        made.engine.wait(ENDS)
    for one in made.watched:
        one.stop()


# ---------------------------------------------------------------- the tool's process ended


@pytest.mark.parametrize("place", SITES)
def test_a_program_and_what_it_started_end_with_the_process_ended_by_force(
    scene: Scene, place: str
) -> None:
    scene.play(place, "ends", RUNS)
    assert not any(one.ended(0) for one in scene.watched)
    scene.end_by_force()
    assert [one.ended(ENDS) for one in scene.watched] == [True, True]


def test_a_program_still_running_ends_with_a_process_that_ends_by_itself(scene: Scene) -> None:
    """As where Ctrl+C ends `verify` while a script of its runs."""
    scene.play("started", "ends", RUNS)
    assert [one.ended(ENDS) for one in scene.watched] == [True, True]


@pytest.mark.parametrize("place", LEAVING)
def test_what_a_program_left_running_ends_with_the_process_ended_by_force(
    scene: Scene, place: str
) -> None:
    scene.play(place, "stays", LEAVES)
    scene.wait_for("came-back")
    assert not scene.watched[0].ended(0)
    scene.end_by_force()
    assert scene.watched[0].ended(ENDS)


@pytest.mark.parametrize("place", LEAVING)
def test_what_a_program_left_running_is_left_where_the_process_ends_by_itself(
    scene: Scene, place: str
) -> None:
    """As the terminal leaves it: an update that finishes once the program it replaces has
    ended, for one."""
    scene.play(place, "ends", LEAVES)
    assert scene.engine is not None and scene.engine.wait(STARTS) == 0
    assert not scene.watched[0].ended(GOES_ON)


@pytest.mark.parametrize("place", ["browser", "daily"])
def test_what_is_opened_for_the_person_goes_on_after_the_process_is_ended(
    scene: Scene, place: str
) -> None:
    """A page in the browser, and the day's update: neither is a step of the command."""
    scene.play(place, "stays", RUNS)
    scene.wait_for("came-back")
    scene.end_by_force()
    assert not scene.watched[0].ended(GOES_ON)


def test_a_job_counts_the_programs_of_a_job_inside_it(scene: Scene, tmp_path: Path) -> None:
    """The command `serve` runs, and the script `verify` runs with a job of its own."""
    code = "from test_process_tree import _verify; from pathlib import Path; import sys; "
    code += "_verify(Path(sys.argv[1]), Path(sys.argv[2]))"
    here = os.pathsep.join([str(Path(manuscript_guard.__file__).resolve().parents[1]),
                            str(Path(__file__).resolve().parent)])  # fmt: skip
    job = process_tree.Job()
    assert job.running() == 0
    scene.engine = process_tree.start(
        [sys.executable, "-c", code, str(scene.script(RUNS)), str(tmp_path)], job,
        env={**os.environ, "PYTHONPATH": here},
    )  # fmt: skip
    scene.wait_for("said")
    said = [int(pid) for pid in (tmp_path / "said").read_text(encoding="utf-8").split()]
    assert {scene.engine.pid, *said} <= set(job._listed())
    # A virtual environment's Python is two processes, and a console is one more.
    assert job.running() >= 3
    scene.watched = [Watched(pid) for pid in said]
    assert _ended(job, scene.engine) and all(one.ended(0) for one in scene.watched)
    job.close()
    assert job.running() == 0


def _ended(job: process_tree.Job, process: subprocess.Popen) -> bool:
    """End the job, and wait until it says that nothing of it runs: as long as a slow disk takes
    for one write."""
    job.end(process)
    until = time.monotonic() + STARTS
    while job.running() and time.monotonic() < until:
        pass
    return not job.running()


def test_a_program_that_is_writing_is_counted_until_it_has_ended(
    scene: Scene, tmp_path: Path
) -> None:
    """Windows ends a program inside a write once that write is done, and counts it out of the
    job as soon as it is told to end: `serve` answered a cancel while the file still changed."""
    job = process_tree.Job()
    scene.engine = process_tree.start(
        [sys.executable, "-c", WRITES, str(tmp_path / "written")], job)  # fmt: skip
    scene.wait_for("written.pid")
    scene.watched = [Watched(pid) for pid in job._listed()]
    assert _ended(job, scene.engine)
    assert scene.watched and all(one.ended(0) for one in scene.watched)


# ---------------------------------------------------------------- before its first instruction


@pytest.mark.parametrize("place", SITES)
def test_a_program_runs_nothing_before_it_is_in_its_job(
    tmp_path: Path, place: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What a program starts before it is taken into the job is not in it. The LaTeX build took
    latexmk once it had started."""
    ran = tmp_path / "ran"
    script = tmp_path / "script.py"
    script.write_text(f"open({str(ran)!r}, 'w').close()\n", encoding="utf-8")
    before: list[bool] = []
    take = process_tree.Job.take

    def slowly(job, process) -> None:
        time.sleep(1.5)
        before.append(ran.exists())
        take(job, process)

    monkeypatch.setattr(process_tree.Job, "take", slowly)
    assert SITES[place](script, tmp_path) == 0
    assert before == [False] and ran.exists()


def _no_job(monkeypatch: pytest.MonkeyPatch) -> None:
    made = process_tree.Job.__init__

    def without(job, *given, **named) -> None:
        made(job, *given, **named)
        job.close()

    monkeypatch.setattr(process_tree.Job, "__init__", without)


def _not_taken(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(process_tree.Job, "take", lambda _job, _process: None)


def _not_let_go(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(process_tree, "_let_go", lambda _process: False)


@pytest.mark.parametrize("fails", [_no_job, _not_taken, _not_let_go])
@pytest.mark.parametrize("place", ["verify", "vault"])
def test_a_program_runs_once_where_a_step_of_its_start_fails(
    tmp_path: Path, place: str, fails: Callable, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Where the job cannot be made, or the program not taken into it or not let go, it still
    runs, once, and its exit status is its own: it is never left suspended."""
    ran = tmp_path / "ran"
    script = tmp_path / "script.py"
    script.write_text(f"open({str(ran)!r}, 'a').write('once.')\nraise SystemExit(7)\n",
                      encoding="utf-8")  # fmt: skip
    fails(monkeypatch)
    assert SITES[place](script, tmp_path) == 7
    assert ran.read_text(encoding="utf-8") == "once."


def test_a_ctrl_c_while_a_program_is_started_leaves_none_suspended(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Python raises it as soon as Windows has made the program, before anything holds it. It
    waits until the program is let go, and then ends it."""
    made: list[subprocess.Popen] = []

    class Interrupted(subprocess.Popen):
        def __init__(self, *given, **named) -> None:
            super().__init__(*given, **named)
            made.append(self)
            signal.raise_signal(signal.SIGINT)

    script = tmp_path / "script.py"
    script.write_text("import time\ntime.sleep(600)\n", encoding="utf-8")
    handler = signal.getsignal(signal.SIGINT)
    monkeypatch.setattr(subprocess, "Popen", Interrupted)
    try:
        with pytest.raises(KeyboardInterrupt):
            _verify(script, tmp_path)
        assert signal.getsignal(signal.SIGINT) is handler
        assert len(made) == 1 and made[0].wait(ENDS) is not None
    finally:
        for process in made:
            process.kill()


@pytest.mark.parametrize("python", [sys.executable, getattr(sys, "_base_executable", "")],
                         ids=["this Python", "the one it was made from"])  # fmt: skip
def test_a_program_cannot_leave_its_job(scene: Scene, python: str) -> None:
    """One that asks to (CREATE_BREAKAWAY_FROM_JOB) is refused. An MSYS program, as the shell of
    Rtools is, asks for each program it starts wherever the job allows it, and what R compiles a
    package with would leave the job. A virtual environment's Python runs the other in a job of
    its own that does allow it: the program is then started, leaves that one, and stays in ours."""
    job = process_tree.Job()
    scene.engine = process_tree.start([python, str(scene.script(ASKS_TO_LEAVE))], job)
    scene.wait_for("said")
    said = (scene.folder / "said").read_text(encoding="utf-8")
    if said != "refused":
        scene.watched = [Watched(int(said))]
        assert python == sys.executable and sys.prefix != sys.base_prefix
        assert int(said) in job._listed()
    assert _ended(job, scene.engine) and all(one.ended(0) for one in scene.watched)


def test_no_program_can_hold_the_job_open(tmp_path: Path) -> None:
    """A program that inherited the job's handle would keep the job, and itself, going."""
    process = process_tree.start([sys.executable, "-c", "pass"], close_fds=False)
    assert process.wait(ENDS) == 0
    job, held = process_tree._HELD[-1]
    assert held is process and not os.get_handle_inheritable(job._handle)


# ---------------------------------------------------------------- run as `subprocess.run` does


def test_an_installer_is_run_as_subprocess_run_does(tmp_path: Path) -> None:
    said = [sys.executable, "-c", "raise SystemExit(3)"]
    assert process_tree.run(said, timeout=STARTS).returncode == 3
    with pytest.raises(subprocess.CalledProcessError):
        process_tree.run(said, timeout=STARTS, check=True)
    with pytest.raises(FileNotFoundError):
        process_tree.run([str(tmp_path / "none.exe")], timeout=STARTS)


def test_an_installer_past_its_limit_is_stopped(scene: Scene) -> None:
    script = scene.script(RUNS.replace("subprocess.Popen", "0 and subprocess.Popen")
                          .replace("{{below.pid}}", ""))  # fmt: skip
    with pytest.raises(subprocess.TimeoutExpired) as late:
        process_tree.run([sys.executable, str(script)], timeout=3)
    assert late.value.timeout == 3
    ran = [process for _job, process in process_tree._HELD if str(script) in process.args]
    assert [process.poll() is not None for process in ran] == [True]
