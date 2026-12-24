"""pandoc run to its end, and what it printed read in the encoding it was written in.

pandoc writes its own messages in UTF-8 on every system. An error its runtime raises, a file
that is not there or that Word holds open, it writes on Windows in the console's code page,
without the characters that page lacks. Read in the system's code page, as Python reads a
program's text where no encoding is named, a warning naming a picture `解析.png` stopped the
build and `données.png` was misread. Read as UTF-8 alone, an error naming `données.docx`, held
open in Word, would not be known for the document being built.
"""

from __future__ import annotations

import locale
import subprocess
import sys


def run(command: list[str], **options) -> subprocess.CompletedProcess[str]:
    """`subprocess.run(command, **options)`, its output captured and read as text."""
    done = subprocess.run(command, capture_output=True, **options)
    return subprocess.CompletedProcess(
        done.args, done.returncode, as_text(done.stdout), as_text(done.stderr)
    )


def as_text(printed: bytes) -> str:
    """What pandoc printed, each line by itself: one run can print both encodings."""
    lines = []
    for line in printed.splitlines(keepends=True):
        try:
            lines.append(line.decode("utf-8"))
        except UnicodeDecodeError:
            lines.append(_from_the_runtime(line))
    return "".join(lines).replace("\r\n", "\n")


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
