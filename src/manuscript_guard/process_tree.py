"""A program the tool starts and every program it starts in turn, stopped together.

A program stopped alone can leave its own children running, and they hold open the pipes its
output is read through: latexmk stopped alone left its engine running (step 9 of the LaTeX
build). So such a program runs, on Windows, in a job object, which ends every process in it at
once, and elsewhere in a process group of its own (`start_new_session`), which `os.killpg`
ends. `Job` is the Windows half; `build.latex` and `serve`'s jobs use it. A group holds only
the programs that did not start a group of their own, so `serve`'s jobs also stop every process
`descendants` finds below the command.

A program that can run long (an analysis, latexmk, an installer) is started by `start`, or by
`run`, so that on Windows it ends when this process does, however it ends. The job `serve` runs
a command in is not enough: inside the desktop app's package Windows starts a program that is
not the package's outside it, and takes it out of every job its parent was in, so Stop ended
the command and left R running (2026-12-24). A program that ends by itself within its limit
(pandoc, git, pdftotext) is run by `subprocess.run`, or by `within` where it is known to come to
that limit, and one that is to outlive the command (a page opened in the browser, the daily update)
is never started here.
"""

from __future__ import annotations

import atexit
import contextlib
import signal
import subprocess
import sys
import threading
from collections.abc import Iterator, Sequence

#: Windows' CREATE_SUSPENDED: the program is made, and runs nothing until it is let go.
_SUSPENDED = 0x4
#: JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE. A program may not leave the job by asking to
#: (JOB_OBJECT_LIMIT_BREAKAWAY_OK): an MSYS program, as the shell of Rtools is, asks for every
#: program it starts wherever the job allows it (tried with Git's shell on 2026-12-24).
_KILL_ON_CLOSE = 0x2000
#: SYNCHRONIZE and PROCESS_QUERY_LIMITED_INFORMATION: to wait for a program, and to ask whether it
#: is in a job.
_WAITED_FOR = 0x100000 | 0x1000
#: The most programs of a job that are waited for once it is ended.
_LISTED = 1024
#: Seconds a program that was stopped at its limit is given to have ended.
ENDS_IN = 5.0


class Job:
    """A Windows job object that ends every process in it when it is ended, and when it is
    closed unless `kill_on_close` is False. Where the job cannot be made or the process put
    in it, `end` stops the process's tree by `taskkill` (round 2 of step 9 of the LaTeX
    build)."""

    def __init__(self, kill_on_close: bool = True) -> None:
        import ctypes
        from ctypes import wintypes

        kernel = self._kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        for name, arguments, returned in (
            ("CreateJobObjectW", [wintypes.LPVOID, wintypes.LPCWSTR], wintypes.HANDLE),
            ("SetInformationJobObject",
             [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD], wintypes.BOOL),
            ("AssignProcessToJobObject", [wintypes.HANDLE, wintypes.HANDLE], wintypes.BOOL),
            ("TerminateJobObject", [wintypes.HANDLE, wintypes.UINT], wintypes.BOOL),
            ("QueryInformationJobObject",
             [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD, wintypes.LPVOID],
             wintypes.BOOL),
            ("OpenProcess", [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE),
            ("IsProcessInJob",
             [wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL)], wintypes.BOOL),
            ("WaitForSingleObject", [wintypes.HANDLE, wintypes.DWORD], wintypes.DWORD),
            ("CloseHandle", [wintypes.HANDLE], wintypes.BOOL),
        ):  # fmt: skip
            getattr(kernel, name).argtypes = arguments
            getattr(kernel, name).restype = returned
        self._handle = kernel.CreateJobObjectW(None, None)
        self._taken = False
        #: A handle of each program `end` told to end, until it has.
        self._ending: list[int] = []

        if self._handle and kill_on_close and not self._limit(_KILL_ON_CLOSE):
            self.close()

    def _limit(self, flags: int) -> bool:
        """Set the job's limits to `flags` alone."""
        import ctypes
        from ctypes import wintypes

        class _Basic(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64),
                        ("PerJobUserTimeLimit", ctypes.c_int64),
                        ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t),
                        ("ActiveProcessLimit", wintypes.DWORD), ("Affinity", ctypes.c_size_t),
                        ("PriorityClass", wintypes.DWORD),
                        ("SchedulingClass", wintypes.DWORD)]  # fmt: skip

        class _Extended(ctypes.Structure):
            _fields_ = [("BasicLimitInformation", _Basic), ("IoInfo", ctypes.c_uint64 * 6),
                        ("ProcessMemoryLimit", ctypes.c_size_t),
                        ("JobMemoryLimit", ctypes.c_size_t),
                        ("PeakProcessMemoryUsed", ctypes.c_size_t),
                        ("PeakJobMemoryUsed", ctypes.c_size_t)]  # fmt: skip

        limits = _Extended()
        limits.BasicLimitInformation.LimitFlags = flags
        # 9 is JobObjectExtendedLimitInformation.
        return bool(self._kernel.SetInformationJobObject(
            self._handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)))  # fmt: skip

    @property
    def made(self) -> bool:
        return bool(self._handle)

    def take(self, process: subprocess.Popen) -> None:
        self._taken = bool(self._handle) and bool(
            self._kernel.AssignProcessToJobObject(self._handle, int(process._handle))
        )

    def end(self, process: subprocess.Popen) -> None:
        self._ending += self._handles()
        if not (self._taken and self._kernel.TerminateJobObject(self._handle, 1)):
            # What taskkill leaves running, the caller names (round 3 of step 9).
            with contextlib.suppress(subprocess.TimeoutExpired, OSError):
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)],
                               capture_output=True, timeout=60, check=False)  # fmt: skip

    def _listed(self) -> list[int]:
        """The processes in the job, and in a job inside it, that were not told to end; none
        where Windows does not say."""
        import ctypes
        from ctypes import wintypes

        class _Listed(ctypes.Structure):
            _fields_ = [("NumberOfAssignedProcesses", wintypes.DWORD),
                        ("NumberOfProcessIdsInList", wintypes.DWORD),
                        ("ProcessIdList", ctypes.c_size_t * _LISTED)]  # fmt: skip

        said = _Listed()
        if self._handle:
            # 3 is JobObjectBasicProcessIdList. Where there are more it says no, and lists these.
            self._kernel.QueryInformationJobObject(
                self._handle, 3, ctypes.byref(said), ctypes.sizeof(said), None)  # fmt: skip
        return list(said.ProcessIdList[: said.NumberOfProcessIdsInList])

    def _handles(self) -> list[int]:
        """A handle of each process in the job, but of one Windows does not let this process open.
        One that has ended since it was listed may have left its number to a program of somebody
        else's, so the job is asked again."""
        import ctypes
        from ctypes import wintypes

        found = []
        for pid in self._listed():
            if handle := self._kernel.OpenProcess(_WAITED_FOR, False, pid):
                ours = wintypes.BOOL()
                self._kernel.IsProcessInJob(handle, self._handle, ctypes.byref(ours))
                if ours:
                    found.append(handle)
                else:
                    self._kernel.CloseHandle(handle)
        return found

    def running(self) -> int:
        """How many programs of the job have not ended: those in it, and those `end` told to end.
        Windows leaves these out of the job as soon as they are told, and one that is writing ends
        once that write is done: up to a second later, on GitHub's machines."""
        for handle in list(self._ending):
            if self._kernel.WaitForSingleObject(handle, 0) != 0x102:  # WAIT_TIMEOUT
                self._ending.remove(handle)
                self._kernel.CloseHandle(handle)
        return len(self._ending) + len(self._listed())

    def close(self) -> None:
        while self._ending:
            self._kernel.CloseHandle(self._ending.pop())
        if self._handle:
            self._kernel.CloseHandle(self._handle)
            self._handle = None

    def leave(self) -> None:
        """Close the job, and end nothing that is in it."""
        if self._handle and self._limit(0):
            self.close()


#: The job of each program `start` was given none for, held until this process ends: the only
#: handle to it is this process's, so Windows ends all that is in it where this one is ended.
_HELD: list[tuple[Job, subprocess.Popen]] = []


def start(command: Sequence[str], job: Job | None = None, **options) -> subprocess.Popen:
    """`subprocess.Popen(command, **options)` for a program that can run long. On Windows it is
    in a job before it runs anything: `job`, which the caller ends or closes, or else one that
    ends it, and every program it started, when this process ends, however that ends. Where
    this process ends by itself, what a program that has ended left running is left alone, as
    the terminal leaves it. Where there is no job, or Windows refuses it the program, the
    program runs without one."""
    if sys.platform != "win32":
        return subprocess.Popen(command, **options)
    held = Job() if job is None else job
    started: list[subprocess.Popen] = []
    try:
        with _ctrl_c_after():
            started.append(_start_in(held, command, options))
    except BaseException:
        # Ctrl+C as it was started: the caller has no program to stop.
        for process in started:
            held.end(process)
        if job is None:
            held.close()
        raise
    if job is None:
        _HELD.append((held, started[0]))
    return started[0]


def run(command: Sequence[str], *, timeout: float, check: bool = False
        ) -> subprocess.CompletedProcess:  # fmt: skip
    """`subprocess.run(command, timeout=timeout, check=check)`, for a program that can run long
    and has the terminal as its own."""
    if sys.platform != "win32":
        return subprocess.run(command, timeout=timeout, check=check)
    with start(command) as process:
        try:
            process.communicate(timeout=timeout)
        except BaseException:
            process.kill()
            raise
    done = subprocess.CompletedProcess(process.args, process.returncode)
    if check:
        done.check_returncode()
    return done


def within(command: Sequence[str], limit: float | None, *, given: bytes, **options
           ) -> subprocess.CompletedProcess:  # fmt: skip
    """`subprocess.run(command, input=given, capture_output=True, timeout=limit)`, which on Windows
    comes back past its limit. There `subprocess.run` ends the program and then waits, with no
    limit, until nothing holds its output open: a test of `check` hung for 49 minutes, until
    GitHub stopped it (2026-12-31). Here what is still held `ENDS_IN` seconds later is left,
    and the `TimeoutExpired` has nothing of what was printed.
    A program has to read what it is `given`, as pandoc does before anything else: Python hands
    it over with no limit."""
    if sys.platform != "win32":
        return subprocess.run(command, input=given, capture_output=True, timeout=limit, **options)
    pipe = subprocess.PIPE
    process = subprocess.Popen(command, stdin=pipe, stdout=pipe, stderr=pipe, **options)
    try:
        out, said = process.communicate(given, timeout=limit)
    except BaseException as error:
        process.kill()
        if isinstance(error, subprocess.TimeoutExpired):
            with contextlib.suppress(subprocess.TimeoutExpired):
                process.wait(timeout=ENDS_IN)
        raise
    return subprocess.CompletedProcess(process.args, process.returncode, out, said)


@atexit.register
def _leave_what_was_left() -> None:
    """This process ends by itself. What an ended program left running is left alone: an
    update that finishes once the program it replaces has ended, for one. The job of a program
    that still runs is left as it is, and ends it."""
    for job, process in _HELD:
        if process.poll() is not None:
            job.leave()


def _start_in(job: Job, command: Sequence[str], options: dict) -> subprocess.Popen:
    """Start `command`, take it into `job`, and only then let it run."""
    if job.made:
        flags = options.get("creationflags", 0) | _SUSPENDED
        process = subprocess.Popen(command, **{**options, "creationflags": flags})
        gone = False
        try:
            job.take(process)
            gone = _let_go(process)
        finally:
            if not gone:
                # Never left suspended: it has run nothing, so it is ended, and started again
                # as if there were no job.
                process.kill()
                with process:
                    pass
        if gone:
            return process
    process = subprocess.Popen(command, **options)
    job.take(process)
    return process


@contextlib.contextmanager
def _ctrl_c_after() -> Iterator[None]:
    """Hold a Ctrl+C until the block is done. Python raises it as soon as Windows has made the
    program, before `Popen` has kept a handle to it, and a program made suspended would then be
    left so, with nothing to let it go. Only the main thread is ever interrupted."""
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    came: list[int] = []
    before = signal.signal(signal.SIGINT, lambda number, _frame: came.append(number))
    try:
        yield
    finally:
        signal.signal(signal.SIGINT, signal.SIG_DFL if before is None else before)
        if came:
            signal.raise_signal(signal.SIGINT)


def _let_go(process: subprocess.Popen) -> bool:
    """Let `process`, started suspended, run; False where it could not be. `Popen` keeps no
    handle to its first thread, which is what `ResumeThread` takes. The threads are read from a
    snapshot of this one process (`PssCaptureSnapshot`, Windows 8.1): the one of every thread
    of the machine, `CreateToolhelp32Snapshot`, took half a second to read through where 11,000
    ran."""
    import ctypes
    from ctypes import wintypes

    class _Entry(ctypes.Structure):  # PSS_THREAD_ENTRY
        _fields_ = [("ExitStatus", wintypes.DWORD), ("TebBaseAddress", wintypes.LPVOID),
                    ("ProcessId", wintypes.DWORD), ("ThreadId", wintypes.DWORD),
                    ("AffinityMask", ctypes.c_size_t), ("Priority", ctypes.c_int),
                    ("BasePriority", ctypes.c_int), ("LastSyscallFirstArgument", wintypes.LPVOID),
                    ("LastSyscallNumber", wintypes.WORD), ("CreateTime", wintypes.FILETIME),
                    ("ExitTime", wintypes.FILETIME), ("KernelTime", wintypes.FILETIME),
                    ("UserTime", wintypes.FILETIME), ("Win32StartAddress", wintypes.LPVOID),
                    ("CaptureTime", wintypes.FILETIME), ("Flags", ctypes.c_int),
                    ("SuspendCount", wintypes.WORD), ("SizeOfContextRecord", wintypes.WORD),
                    ("ContextRecord", wintypes.LPVOID)]  # fmt: skip

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    handle, to_handle = wintypes.HANDLE, ctypes.POINTER(wintypes.HANDLE)
    try:
        for name, arguments, returned in (
            ("PssCaptureSnapshot", [handle, ctypes.c_int, wintypes.DWORD, to_handle],
             wintypes.DWORD),
            ("PssWalkMarkerCreate", [wintypes.LPVOID, to_handle], wintypes.DWORD),
            ("PssWalkSnapshot",
             [handle, ctypes.c_int, handle, wintypes.LPVOID, wintypes.DWORD], wintypes.DWORD),
            ("PssWalkMarkerFree", [handle], wintypes.DWORD),
            ("PssFreeSnapshot", [handle, handle], wintypes.DWORD),
            ("GetCurrentProcess", [], handle),
            ("OpenThread", [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], handle),
            ("ResumeThread", [handle], wintypes.DWORD),
            ("CloseHandle", [handle], wintypes.BOOL),
        ):  # fmt: skip
            getattr(kernel, name).argtypes = arguments
            getattr(kernel, name).restype = returned
    except AttributeError:  # a Windows before 8.1
        return False
    snapshot, marker, entry = handle(), handle(), _Entry()
    # 0x80 is PSS_CAPTURE_THREADS, and 3 is PSS_WALK_THREADS; each answers 0 where it worked.
    if kernel.PssCaptureSnapshot(int(process._handle), 0x80, 0, ctypes.byref(snapshot)):
        return False
    gone = False
    if not kernel.PssWalkMarkerCreate(None, ctypes.byref(marker)):
        while not kernel.PssWalkSnapshot(snapshot, 3, marker, ctypes.byref(entry),
                                         ctypes.sizeof(entry)):  # fmt: skip
            thread = kernel.OpenThread(0x2, False, entry.ThreadId)  # THREAD_SUSPEND_RESUME
            if thread:
                # How often it was suspended before: 1, by us; 0, a thread that was running;
                # 0xFFFFFFFF, refused.
                gone |= kernel.ResumeThread(thread) not in (0, 0xFFFFFFFF)
                kernel.CloseHandle(thread)
        kernel.PssWalkMarkerFree(marker)
    kernel.PssFreeSnapshot(kernel.GetCurrentProcess(), snapshot)
    return gone


def descendants(pid: int) -> list[int]:
    """Every process below `pid` as `ps` lists them now, a parent before its children; none
    where `ps` cannot be run. A process group does not hold them all: `verify` runs each script,
    and the LaTeX build latexmk, in a group of its own."""
    try:
        listed = subprocess.run(["ps", "-A", "-o", "pid=", "-o", "ppid="], capture_output=True,
                                text=True, timeout=30, check=False)  # fmt: skip
    except (OSError, subprocess.TimeoutExpired):
        return []
    children: dict[int, list[int]] = {}
    for line in listed.stdout.splitlines():
        parts = line.split()
        if len(parts) == 2 and all(part.isdigit() for part in parts):
            children.setdefault(int(parts[1]), []).append(int(parts[0]))
    found: list[int] = []
    waiting = [pid]
    while waiting:
        below = children.get(waiting.pop(0), [])
        found.extend(one for one in below if one not in found)
        waiting.extend(below)
    return found
