"""The encoding the two entry points write in when their output is not a console.

Imported by `manuscript-guard-hook` before it knows whether it has work to do, so it imports
nothing beyond the standard library.
"""

from __future__ import annotations

import codecs
import contextlib
import io
import os
import sys

#: What a person sets to choose the encoding of standard output. Either one, set to any value
#: but an empty one, is followed as Python reads it, and nothing here overrides it.
_SAID_BY_THE_USER = ("PYTHONIOENCODING", "PYTHONUTF8")

#: Set by `serve` for a command it runs as a job (`serve.jobs`). `serve` reads what the command
#: prints as UTF-8, so the command then writes UTF-8 to a pipe whatever the two variables above
#: say, and says its steps on standard error (`auditing.progress`). `utf8_when_piped`, the first
#: thing either entry point does, takes it out of the environment: no program the command
#: starts sees it, and an analysis `verify` runs sees the environment `serve` was started in,
#: as it would at the terminal (round 3 of #1192). Its value is `WITH_KEYS` where the job's
#: keys are on its standard input, which are read there at once (`job_keys`), and `FOR_A_MODEL`
#: where what it prints goes to a model: a tool of `mcp`'s or of the app's assistant
#: (`confidential.read_by_a_model`).
JOB = "MANUSCRIPT_GUARD_JOB"
WITH_KEYS = "keys"
FOR_A_MODEL = "model"
_job = ""


def job() -> str:
    """What `serve` or `mcp` said of this command as it started it, or nothing where neither did."""
    return _job


def in_a_job() -> bool:
    """Whether `serve` runs this command as a job: `JOB` was set when it started."""
    return bool(_job)


def utf8_when_piped() -> None:
    """Write UTF-8 to a standard output or error that is a pipe or a file.

    Python opens a pipe in the locale's code page on Windows, cp1252 for most, and every
    character outside it was written as `?`: a Japanese quote in a finding's context came out
    as "?????", and the `é` of an author's name as the single byte 0xE9, which no reader of
    UTF-8 can decode. An agent's tool, `> file` and a CI log all read the output through a
    pipe, and read it as UTF-8.

    A console is left as Python opened it: on Windows Python writes to it as UTF-16 whatever
    the code page, and elsewhere it is in the terminal's own encoding. So is every stream when
    `PYTHONIOENCODING` or `PYTHONUTF8` is set to a value, whatever it is (an empty one counts
    as unset, as it does to Python), or Python runs with `-X utf8`; but not in a command `serve`
    runs as a job (`JOB`), whose pipes are made UTF-8 whatever those say. A stream that cannot
    be reconfigured (one a host or a test put in place) is left as it is.

    In a job each line also goes out as it is printed. Python writes to a pipe in blocks, so a
    front end saw a command's lines when it ended, after those of every program it had started.
    """
    global _job
    said = os.environ.pop(JOB, "")
    _job = said
    if said == WITH_KEYS:
        from manuscript_guard import job_keys

        job_keys.close_to_others()
        job_keys.take(getattr(sys.stdin, "buffer", None))
    if not _job and any(os.environ.get(name) for name in _SAID_BY_THE_USER):
        return
    if not _job and "utf8" in getattr(sys, "_xoptions", {}):
        return
    for stream in (sys.stdout, sys.stderr):
        if stream is None:
            continue
        try:
            if stream.isatty():
                continue
        except (AttributeError, ValueError):  # no isatty, or closed
            continue
        if _job:
            with contextlib.suppress(AttributeError, ValueError, OSError):
                stream.reconfigure(line_buffering=True)
        encoding = getattr(stream, "encoding", None) or "utf-8"
        with contextlib.suppress(LookupError):
            if codecs.lookup(encoding).name == "utf-8":
                continue
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        # Its own error handler kept: `reconfigure` puts back `strict` when given an encoding
        # and no handler, and standard error would then raise on a lone surrogate in the
        # message it was writing, which `backslashreplace` writes as `\udcxx`.
        errors = getattr(stream, "errors", None) or "strict"
        with contextlib.suppress(ValueError, OSError, io.UnsupportedOperation):
            reconfigure(encoding="utf-8", errors=errors)
