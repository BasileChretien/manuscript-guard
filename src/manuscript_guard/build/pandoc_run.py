"""pandoc run to its end, and what it printed read in the encoding it was written in.

pandoc writes its own messages in UTF-8 on every system. An error its runtime raises, a file
that is not there or that Word holds open, is written on Windows in the console's code page,
without the characters that page lacks, and opens on the name pandoc was called by. None of
its own messages does, in the seventeen kinds tried (pandoc 3.9.0.2, 2026-12-24).

Read in the system's code page, as Python reads a program's text where no encoding is named, a
warning naming a picture `解析.png` stopped the build and `données.png` was misread. Read as
UTF-8 alone, an error naming `données.docx`, held open in Word, would not be known for the
document being built.
"""

from __future__ import annotations

import locale
import subprocess
import sys
from pathlib import Path


def run(command: list[str], **options) -> subprocess.CompletedProcess[str]:
    """`subprocess.run(command, **options)`, its output captured and read as text."""
    done = subprocess.run(command, capture_output=True, **options)
    program = Path(command[0]).name
    return subprocess.CompletedProcess(
        done.args, done.returncode, as_text(done.stdout, program), as_text(done.stderr, program)
    )


def as_text(printed: bytes, program: str) -> str:
    """What pandoc, called as `program`, printed. A line is told by how it opens and not by
    whether it is valid UTF-8, as some words of a Chinese page are."""
    name = program.lower().removesuffix(".exe").encode("utf-8", errors="replace")
    runtime_s = (name + b": ", name + b".exe: ")
    return "".join(
        _from_the_runtime(line) if line.lower().startswith(runtime_s)
        else line.decode("utf-8", errors="replace")
        for line in printed.splitlines(keepends=True)
    ).replace("\r\n", "\n")  # fmt: skip


def _from_the_runtime(line: bytes) -> str:
    """A line in the encoding pandoc's runtime writes in: on Windows the code page of the
    console it shares with this process, or, where this one has none, of the console Windows
    opens for it; elsewhere the locale's."""
    if sys.platform != "win32":
        return line.decode(locale.getpreferredencoding(False), errors="replace")
    import codecs
    import ctypes

    kernel = ctypes.windll.kernel32
    page = kernel.GetConsoleCP() or kernel.GetOEMCP()
    return codecs.code_page_decode(page, line, "replace", True)[0]
