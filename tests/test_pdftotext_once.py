"""pdftotext is run once for what it says of a PDF and of itself: `pdf_layout.markup` keeps
what it wrote of a PDF with each word's place, and `pdf_program` what each program's `-v`
said, for the process, until `forget`."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from manuscript_guard import pdf_program
from manuscript_guard.auditing import pdf_layout

VERSION = "pdftotext version 24.02.0\nCopyright 2005-2024 The Poppler Developers\n"
MARKUP = ('<doc><page width="612" height="792"><flow><block xMin="72" yMin="72" xMax="300" '
          'yMax="84"><line xMin="72" yMin="72" xMax="300" yMax="84"><word xMin="72" yMin="72" '
          'xMax="120" yMax="84">Results</word></line></block></flow></page></doc>\n')  # fmt: skip


def _ran(monkeypatch: pytest.MonkeyPatch, failing: bool = False) -> list[list[str]]:
    """Every program run from here on, each answered as poppler's pdftotext answers: its
    version for `-v`, a page's markup for `-bbox-layout`, or a failure where `failing`."""
    ran: list[list[str]] = []

    def run(args, **kwargs):
        ran.append([str(arg) for arg in args])
        text = kwargs.get("text") or kwargs.get("encoding")
        if "-v" in args:
            said = VERSION if text else VERSION.encode()
            return subprocess.CompletedProcess(args, 0, "" if text else b"", said)
        if failing:
            return subprocess.CompletedProcess(args, 1, b"", b"Syntax Error: broken")
        return subprocess.CompletedProcess(args, 0, MARKUP.encode(), b"")

    monkeypatch.setattr(subprocess, "run", run)
    return ran


def _program(folder: Path, name: str = "pdftotext") -> str:
    """A file standing for a program, which the stand-in for `subprocess.run` answers for."""
    path = folder / name
    path.write_bytes(b"a program")
    return str(path)


def _layouts(ran: list[list[str]]) -> int:
    return sum("-bbox-layout" in args for args in ran)


def _versions(ran: list[list[str]]) -> int:
    return sum("-v" in args for args in ran)


def _paper(folder: Path, said: bytes = b"%PDF-1.4 one page") -> Path:
    path = folder / "paper.pdf"
    path.write_bytes(said)
    return path


def test_a_pdf_s_markup_is_written_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ran = _ran(monkeypatch)
    program, paper = _program(tmp_path), _paper(tmp_path)
    first = pdf_layout.markup(paper, program)
    assert pdf_layout.markup(paper, program) == first
    assert first[0] == MARKUP
    assert _layouts(ran) == 1


def test_a_changed_pdf_is_read_again(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ran = _ran(monkeypatch)
    program, paper = _program(tmp_path), _paper(tmp_path)
    pdf_layout.markup(paper, program)
    _paper(tmp_path, b"%PDF-1.4 two pages")
    pdf_layout.markup(paper, program)
    assert _layouts(ran) == 2


def test_another_program_or_one_replaced_reads_it_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = _ran(monkeypatch)
    first, other, paper = _program(tmp_path), _program(tmp_path, "other"), _paper(tmp_path)
    pdf_layout.markup(paper, first)
    pdf_layout.markup(paper, other)
    assert _layouts(ran) == 2
    Path(first).write_bytes(b"a newer program, longer")
    pdf_layout.markup(paper, first)
    assert _layouts(ran) == 3


def test_why_a_pdf_was_not_marked_is_kept_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = _ran(monkeypatch, failing=True)
    program, paper = _program(tmp_path), _paper(tmp_path)
    said = []
    for _ in range(2):
        with pytest.raises(pdf_layout.NotRebuilt) as raised:
            pdf_layout.markup(paper, program)
        said.append(str(raised.value))
    assert said[0] == said[1] and "exit 1" in said[0] and "broken" in said[0]
    assert _layouts(ran) == 1


@pytest.mark.parametrize("stopped", [subprocess.TimeoutExpired("pdftotext", 1), OSError("locked")],
                         ids=["timed out", "not started"])
def test_a_program_that_did_not_answer_is_run_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stopped: Exception
) -> None:
    """A pdftotext that did not answer in time, or did not start, is run again at the next
    asking, as main ran it again: only an answer it gave is kept."""
    ran = _ran(monkeypatch)
    answer = subprocess.run
    tries: list[int] = []

    def once_stopped(args, **kwargs):
        if "-bbox-layout" in args and not tries:
            tries.append(1)
            raise stopped
        return answer(args, **kwargs)

    monkeypatch.setattr(subprocess, "run", once_stopped)
    program, paper = _program(tmp_path), _paper(tmp_path)
    with pytest.raises(pdf_layout.NotRebuilt):
        pdf_layout.markup(paper, program)
    assert pdf_layout.markup(paper, program)[0] == MARKUP
    assert _layouts(ran) == 1


def test_forgetting_runs_it_again(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ran = _ran(monkeypatch)
    program, paper = _program(tmp_path), _paper(tmp_path)
    pdf_layout.markup(paper, program)
    pdf_layout.forget()
    pdf_layout.markup(paper, program)
    assert _layouts(ran) == 2


def test_a_program_is_asked_its_version_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = _ran(monkeypatch)
    program = _program(tmp_path)
    assert pdf_program.identify(program) == ("poppler", "24.02.0")
    assert pdf_program.identify(program) == ("poppler", "24.02.0")
    assert _versions(ran) == 1
    Path(program).write_bytes(b"a newer program, longer")
    pdf_program.identify(program)
    assert _versions(ran) == 2
    pdf_program.forget()
    pdf_program.identify(program)
    assert _versions(ran) == 3


def test_a_version_asked_through_a_given_run_is_asked_each_time(tmp_path: Path) -> None:
    asked: list[list[str]] = []

    def run(args, **kwargs):
        asked.append(list(args))
        return subprocess.CompletedProcess(args, 0, VERSION, "")

    program = _program(tmp_path)
    pdf_program.identify(program, run)
    pdf_program.identify(program, run)
    assert len(asked) == 2


def test_a_program_that_did_not_start_is_asked_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tried: list[str] = []

    def run(args, **kwargs):
        tried.append(args[0])
        raise OSError("not a program")

    monkeypatch.setattr(subprocess, "run", run)
    program = _program(tmp_path)
    assert pdf_program.identify(program) == ("", "")
    assert pdf_program.identify(program) == ("", "")
    assert len(tried) == 2
