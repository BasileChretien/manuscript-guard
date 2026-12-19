"""A program the tool starts and every program it starts in turn, stopped together.

A program stopped alone can leave its own children running, and they hold open the pipes its
output is read through: latexmk stopped alone left its engine running (step 9 of the LaTeX
build). So such a program runs, on Windows, in a job object, which ends every process in it at
once, and elsewhere in a process group of its own (`start_new_session`), which `os.killpg`
ends. `Job` is the Windows half; `build.latex` and `serve`'s jobs use it. A group holds only
the programs that did not start a group of their own, so `serve`'s jobs also stop every process
`descendants` finds below the command.
"""

from __future__ import annotations

import contextlib
import subprocess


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
            ("CloseHandle", [wintypes.HANDLE], wintypes.BOOL),
        ):  # fmt: skip
            getattr(kernel, name).argtypes = arguments
            getattr(kernel, name).restype = returned
        self._handle = kernel.CreateJobObjectW(None, None)
        self._taken = False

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
        limits.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        # 9 is JobObjectExtendedLimitInformation.
        if (
            self._handle
            and kill_on_close
            and not kernel.SetInformationJobObject(
                self._handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)
            )
        ):
            kernel.CloseHandle(self._handle)
            self._handle = None

    def take(self, process: subprocess.Popen) -> None:
        self._taken = bool(self._handle) and bool(
            self._kernel.AssignProcessToJobObject(self._handle, int(process._handle))
        )

    def end(self, process: subprocess.Popen) -> None:
        if not (self._taken and self._kernel.TerminateJobObject(self._handle, 1)):
            # What taskkill leaves running, the caller names (round 3 of step 9).
            with contextlib.suppress(subprocess.TimeoutExpired, OSError):
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)],
                               capture_output=True, timeout=60, check=False)  # fmt: skip

    def close(self) -> None:
        if self._handle:
            self._kernel.CloseHandle(self._handle)
            self._handle = None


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
