"""Which pdftotext reads a PDF (`pdf_program`): its lines, the first on PATH that reads, else
the variable's; each word's place, the variable's where it reads, else the first poppler that
reads, else the first program that reads.

A program can be on PATH and not run: under Codex's Windows sandbox MiKTeX's pdftotext found no
setup for the sandbox's user and Windows would not start Git's (2026-12-15). The choice among
programs is held here with programs that answer from a table; the end-to-end tests put a
program that cannot read before a real pdftotext on PATH, and skip where there is none.
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from manuscript_guard import pdf_program
from manuscript_guard.auditing import pdf as reading
from manuscript_guard.cli import main

sys.path.insert(0, str(Path(__file__).parent))
from proof_pdf import typeset  # noqa: E402

POPPLER_SAYS = "pdftotext version 24.04.0\nCopyright 2005-2024 The Poppler Developers\n"
XPDF_SAYS = "pdftotext version 4.00\nCopyright 1996-2017 Glyph & Cog, LLC\n"
WINDOWS = os.name == "nt"


class Programs:
    """A `subprocess.run` for programs that answer from a table: each program, by its path,
    says its version (`-v`) and reads a PDF or fails as its entry says. Every call is
    recorded, and every one carries a time limit."""

    def __init__(self, **programs: tuple[str, str | Exception | int]):
        self.programs = programs
        self.calls: list[list[str]] = []

    def __call__(self, argv, **options):
        assert options.get("timeout"), f"{argv[0]} was run without a time limit"
        self.calls.append(list(argv))
        says, reads = self.programs[argv[0]]
        if argv[1:] == ["-v"]:
            return subprocess.CompletedProcess(argv, 99, stdout="", stderr=says)
        if isinstance(reads, Exception):
            raise reads
        if isinstance(reads, int):
            return subprocess.CompletedProcess(argv, reads, stdout="",
                                               stderr="major issue: fresh TeX installation")
        return subprocess.CompletedProcess(argv, 0, stdout=reads, stderr="")


def test_one_program_is_taken_without_being_run() -> None:
    def never(*_args, **_kwargs):
        raise AssertionError("a program was run")

    assert pdf_program.choose(["a"], run=never) == pdf_program.Choice("a")
    assert pdf_program.choose([], run=never) == pdf_program.Choice(None)


def test_a_program_that_cannot_read_is_passed_over_for_the_next() -> None:
    """The case of Codex's sandbox: the first on PATH stops at once, the second reads."""
    run = Programs(miktex=(POPPLER_SAYS, 1), git=(XPDF_SAYS, pdf_program.WORDS))
    chosen = pdf_program.choose(["miktex", "git"], run=run)
    assert chosen.program == "git"
    (skipped,) = chosen.passed_over
    assert skipped.program == "miktex" and skipped.family == "poppler"
    assert skipped.failed == "it stopped with exit 1: major issue: fresh TeX installation"


def test_a_program_windows_will_not_start_is_passed_over() -> None:
    run = Programs(git=(XPDF_SAYS, OSError("Illegal System DLL Relocation")),
                   other=(XPDF_SAYS, pdf_program.WORDS))  # fmt: skip
    chosen = pdf_program.choose(["git", "other"], run=run)
    assert chosen.program == "other"
    assert chosen.passed_over[0].failed == (
        "it could not be started (Illegal System DLL Relocation)")


def test_a_program_that_does_not_answer_is_passed_over() -> None:
    run = Programs(slow=(POPPLER_SAYS, subprocess.TimeoutExpired("slow", 30)),
                   quick=(POPPLER_SAYS, pdf_program.WORDS))  # fmt: skip
    chosen = pdf_program.choose(["slow", "quick"], run=run)
    assert chosen.program == "quick"
    assert chosen.passed_over[0].failed == "it did not answer within 30 seconds"


def test_a_program_that_reads_no_text_is_passed_over() -> None:
    run = Programs(empty=(POPPLER_SAYS, "  \n"), full=(POPPLER_SAYS, pdf_program.WORDS))
    chosen = pdf_program.choose(["empty", "full"], run=run)
    assert chosen.program == "full"
    assert chosen.passed_over[0].failed == "it gave no text for a page that holds a line"


def test_poppler_comes_before_xpdf_found_first_on_path() -> None:
    """Git for Windows puts Xpdf's first on PATH in its shell; a poppler after it is the one
    asked for each word's place, since only poppler's gives it."""
    run = Programs(xpdf=(XPDF_SAYS, pdf_program.WORDS), poppler=(POPPLER_SAYS, pdf_program.WORDS))
    chosen = pdf_program.choose(["xpdf", "poppler"], run=run)
    assert chosen.program == "poppler" and not chosen.passed_over


def test_the_lines_are_read_by_the_first_that_reads_a_poppler_after_it_or_not() -> None:
    """The lines are read by the first on PATH that reads a PDF, Xpdf's in Git Bash, as they
    were before the choice: with poppler's, 13 of the corpus's 55 PDFs had their reference
    list no longer told into entries (2026-12-15). Nothing after it is run."""
    run = Programs(xpdf=(XPDF_SAYS, pdf_program.WORDS), poppler=(POPPLER_SAYS, pdf_program.WORDS))
    chosen = pdf_program.choose(["xpdf", "poppler"], run=run, places=False)
    assert chosen.program == "xpdf" and not chosen.passed_over
    assert {call[0] for call in run.calls} == {"xpdf"}, run.calls
    run = Programs(miktex=(POPPLER_SAYS, 1), xpdf=(XPDF_SAYS, pdf_program.WORDS))
    assert pdf_program.choose(["miktex", "xpdf"], run=run, places=False).program == "xpdf"


def test_xpdf_is_chosen_where_no_poppler_reads() -> None:
    run = Programs(xpdf=(XPDF_SAYS, pdf_program.WORDS), poppler=(POPPLER_SAYS, 1))
    assert pdf_program.choose(["xpdf", "poppler"], run=run).program == "xpdf"


def test_the_variable_s_program_is_chosen_where_it_reads_whatever_it_is() -> None:
    run = Programs(named=(XPDF_SAYS, pdf_program.WORDS), poppler=(POPPLER_SAYS, pdf_program.WORDS))
    chosen = pdf_program.choose(["named", "poppler"], named=True, run=run)
    assert chosen.program == "named"
    assert run.calls == [["named", "-v"], run.calls[1]], run.calls
    # The variable's that does not read is passed over like any other.
    run = Programs(named=(POPPLER_SAYS, 1), poppler=(POPPLER_SAYS, pdf_program.WORDS))
    assert pdf_program.choose(["named", "poppler"], named=True, run=run).program == "poppler"


def test_none_that_reads_is_none_chosen_and_each_is_said() -> None:
    run = Programs(miktex=(POPPLER_SAYS, 1), git=(XPDF_SAYS, OSError("Access is denied")))
    chosen = pdf_program.choose(["miktex", "git"], run=run)
    assert chosen.program is None
    said = pdf_program.unusable(chosen)
    assert "no pdftotext here reads a PDF: the one at miktex: it stopped with exit 1" in said
    assert "the one at git: it could not be started (Access is denied)" in said
    assert "manuscript-guard doctor" in said and pdf_program.POPPLER in said


def test_alone_asks_the_only_program_too() -> None:
    run = Programs(only=(POPPLER_SAYS, 1))
    chosen = pdf_program.choose(["only"], run=run, alone=True)
    assert chosen.program is None and chosen.passed_over[0].program == "only"


def test_a_windows_status_is_named_as_windows_names_it() -> None:
    assert pdf_program._code(3221226089) == "exit 0xC0000269"
    assert pdf_program._code(2) == "exit 2"


def test_the_candidates_are_the_variable_s_then_path_s_each_once(tmp_path: Path) -> None:
    files = {tmp_path / "named" / "pdftotext", tmp_path / "a" / "pdftotext",
             tmp_path / "b" / "pdftotext"}  # fmt: skip
    path = os.pathsep.join(str(tmp_path / name) for name in ("a", "none", "b", "a"))
    env = {pdf_program.POPPLER: str(tmp_path / "named" / "pdftotext"), "PATH": path}
    found = pdf_program.candidates(env, lambda _name: str(tmp_path / "a" / "pdftotext"),
                                   lambda file: file in files, windows=False)  # fmt: skip
    assert found == [str(tmp_path / name / "pdftotext") for name in ("named", "a", "b")]
    # For the lines, the variable's comes after PATH's.
    found = pdf_program.candidates(env, lambda _name: str(tmp_path / "a" / "pdftotext"),
                                   lambda file: file in files, windows=False,
                                   named_first=False)  # fmt: skip
    assert found == [str(tmp_path / name / "pdftotext") for name in ("a", "b", "named")]


def test_no_pdftotext_found_by_which_is_none_on_path(tmp_path: Path) -> None:
    """`which` is asked first: where it finds none, PATH's folders are not read."""
    env = {"PATH": str(tmp_path)}
    assert pdf_program.candidates(env, lambda _name: None, lambda _file: True, False) == []


def test_a_variable_naming_no_file_is_not_a_candidate_and_is_said(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gone = str(tmp_path / "gone" / "pdftotext")
    assert pdf_program.candidates({pdf_program.POPPLER: gone}, lambda _name: None,
                                  lambda _file: False, False) == []  # fmt: skip
    monkeypatch.setenv(pdf_program.POPPLER, gone)
    monkeypatch.setenv("PATH", "")
    assert pdf_program.unusable().startswith(f"{pdf_program.POPPLER} names {gone}, which is not "
                                             "there; no pdftotext is installed here")  # fmt: skip


def test_on_windows_the_variable_names_the_exe_windows_runs(tmp_path: Path) -> None:
    named = tmp_path / "bin" / "pdftotext"
    exe = named.with_name("pdftotext.exe")
    found = pdf_program.candidates({pdf_program.POPPLER: str(named)}, lambda _name: None,
                                   lambda file: file == exe, windows=True)  # fmt: skip
    assert found == [str(exe)]


# ------------------------------------------------------------------ with real programs


def _real() -> str | None:
    return pdf_program.program()


needs_pdftotext = pytest.mark.skipif(shutil.which("pdftotext") is None
                                     and not os.environ.get(pdf_program.POPPLER),
                                     reason="pdftotext is not installed")  # fmt: skip


def _broken(folder: Path) -> Path:
    """A pdftotext that cannot read a PDF, in `folder`: on Windows a file Windows will not
    start, elsewhere a script that stops as MiKTeX's did for a user it was not set up for."""
    folder.mkdir(parents=True)
    if WINDOWS:
        program = folder / "pdftotext.exe"
        program.write_bytes(b"not a program\n")
        return program
    program = folder / "pdftotext"
    program.write_text("#!/bin/sh\necho 'major issue: fresh TeX installation' >&2\nexit 1\n",
                       encoding="utf-8")  # fmt: skip
    program.chmod(program.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return program


def _same(path: Path | str, said: str) -> bool:
    """Whether `said` names `path`, in the case `which` gives it (Windows' ".EXE")."""
    return os.path.normcase(str(path)) in os.path.normcase(said)


@needs_pdftotext
def test_the_probe_pdf_is_read_by_the_pdftotext_here(tmp_path: Path) -> None:
    real = _real()
    assert real is not None
    assert pdf_program.reads(real) == ""
    page = tmp_path / "probe.pdf"
    page.write_bytes(pdf_program.PROBE)
    done = subprocess.run([real, "-enc", "UTF-8", str(page), "-"], capture_output=True,
                          timeout=60, check=False)  # fmt: skip
    assert pdf_program.WORDS in done.stdout.decode("utf-8")


@needs_pdftotext
def test_a_pdf_is_audited_where_the_first_pdftotext_on_path_cannot_read(
    tmp_path: Path, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    """End to end, the case of Codex's sandbox: the pdftotext first on PATH does not read,
    the next does, and the audit reads the PDF with it as though the first were not there."""
    real = _real()
    assert real is not None
    broken = _broken(tmp_path / "broken")
    monkeypatch.delenv(pdf_program.POPPLER, raising=False)
    monkeypatch.setenv("PATH", os.pathsep.join([str(broken.parent), str(Path(real).parent),
                                                os.environ.get("PATH", "")]))  # fmt: skip
    paper = tmp_path / "paper.pdf"
    paper.write_bytes(typeset(["Results", "Of 412 patients, 77 (18.7%) had the event."],
                              columns=1))  # fmt: skip
    assert not _same(broken, pdf_program.program() or "")
    assert main(["audit", str(paper), "--json"]) != 2, capsys.readouterr().err
    report = json.loads(capsys.readouterr().out)
    assert "findings" in report
    assert _same(broken, pdf_program.choice().passed_over[0].program)


def test_a_pdf_none_of_whose_pdftotexts_reads_is_refused_naming_each(
    tmp_path: Path, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    first, second = _broken(tmp_path / "one"), _broken(tmp_path / "two")
    monkeypatch.delenv(pdf_program.POPPLER, raising=False)
    monkeypatch.setenv("PATH", os.pathsep.join([str(first.parent), str(second.parent)]))
    paper = tmp_path / "paper.pdf"
    paper.write_bytes(typeset(["Results", "Of 412 patients."], columns=1))
    assert main(["audit", str(paper)]) == 2
    err = " ".join(capsys.readouterr().err.split())
    assert "paper.pdf is a PDF, and no pdftotext here reads a PDF" in err, err
    assert _same(f"the one at {first}: it", err) and _same(f"the one at {second}: it", err), err
    assert "manuscript-guard doctor" in err, err
    with pytest.raises(reading.UnreadablePdf, match="no pdftotext here reads a PDF"):
        reading.read_pdf(paper)


def test_the_only_pdftotext_failing_on_a_pdf_is_said_to_be_at_fault_where_it_reads_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One program is taken untried; where it fails on the PDF, it is then given the probe,
    and where that fails too, the program is said to be at fault rather than the PDF."""
    only = _broken(tmp_path / "only")
    monkeypatch.delenv(pdf_program.POPPLER, raising=False)
    monkeypatch.setenv("PATH", str(only.parent))
    paper = tmp_path / "paper.pdf"
    paper.write_bytes(typeset(["Results"], columns=1))
    with pytest.raises(reading.UnreadablePdf) as raised:
        reading.read_pdf(paper)
    said = " ".join(str(raised.value).split())
    assert _same(f"the pdftotext at {only}, the only one here, does not read a PDF", said), said
    assert "manuscript-guard doctor" in said


def test_pdfinfo_is_taken_from_beside_the_pdftotext_chosen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "poppler"
    folder.mkdir()
    name = "pdfinfo.exe" if WINDOWS else "pdfinfo"
    (folder / name).write_bytes(b"")
    (folder / ("pdftotext.exe" if WINDOWS else "pdftotext")).write_bytes(b"")
    monkeypatch.setattr(pdf_program, "places_program",
                        lambda: str(folder / ("pdftotext.exe" if WINDOWS else "pdftotext")))
    assert pdf_program.beside("pdfinfo") == str(folder / name)


def test_the_choice_is_made_again_where_path_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first, second = _broken(tmp_path / "one"), _broken(tmp_path / "two")
    monkeypatch.delenv(pdf_program.POPPLER, raising=False)
    monkeypatch.setenv("PATH", str(first.parent))
    assert _same(first, pdf_program.program() or "")
    monkeypatch.setenv("PATH", str(second.parent))
    assert _same(second, pdf_program.program() or "")


# ------------------------------------------------------------- round 1 of #1093's review


def test_where_no_page_can_be_written_a_program_that_does_not_start_is_passed_over(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A sandbox may let nothing be written to the temporary folder: the program that does
    not start is still passed over, asked only to say its version."""
    def no_folder(*_args, **_kwargs):
        raise OSError("read-only file system")

    calls: list[list[str]] = []

    def run(argv, **options):
        assert options.get("timeout"), argv
        calls.append(list(argv))
        if argv[0] == "miktex":
            raise OSError("Access is denied")
        return subprocess.CompletedProcess(argv, 99, stdout="", stderr=XPDF_SAYS)

    monkeypatch.setattr(pdf_program.tempfile, "mkdtemp", no_folder)
    chosen = pdf_program.choose(["miktex", "git"], run=run)
    assert chosen.program == "git"
    assert chosen.passed_over[0].failed == "it could not be started (Access is denied)"
    # Each is asked its version once (round 2 of #1093's review), and none is given a page.
    assert calls == [["miktex", "-v"], ["git", "-v"]], calls


def test_the_only_pdftotext_giving_no_text_is_said_to_be_at_fault_where_it_reads_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One program, taken untried, that ends with 0 and gives no text, as one with no setup
    for its user may: the PDF is not called a scan where the program reads no page at all."""
    def run(argv, **_options):
        return subprocess.CompletedProcess(argv, 0, stdout="",
                                           stderr="major issue: fresh TeX installation")

    monkeypatch.setattr(pdf_program, "choice", lambda: pdf_program.Choice("/bin/pdftotext"))
    monkeypatch.setattr(subprocess, "run", run)
    paper = tmp_path / "paper.pdf"
    paper.write_bytes(typeset(["Results"], columns=1))
    with pytest.raises(reading.UnreadablePdf) as raised:
        reading._read(paper)
    said = " ".join(str(raised.value).split())
    assert said.startswith("paper.pdf could not be read: the pdftotext at /bin/pdftotext, the "
                           "only one here, does not read a PDF: it gave no text"), said
    assert "scanned image" not in said


def test_no_pdftotext_is_chosen_where_no_pdf_is_read(
    tmp_path: Path, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Choosing among several runs each, so a run that reads no PDF chooses none: an audit of
    a Markdown paper, and a check's kept texts when none is looked up."""
    from manuscript_guard.text_cache import texts_kept

    def never():
        raise AssertionError("a pdftotext was chosen")

    monkeypatch.setattr(pdf_program, "choice", never)
    paper = tmp_path / "paper.md"
    paper.write_text("# Results\n\nOf 412 patients, 77 had the event.\n", encoding="utf-8")
    assert main(["audit", str(paper)]) in (0, 1), capsys.readouterr().err
    with texts_kept(tmp_path / "build"):
        pass


def test_a_poppler_chosen_reads_the_words_of_a_page_drawn_by_another_folder_s_pdftoppm(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Where the poppler chosen has no pdftoppm beside it, the pages are drawn by PATH's, and
    the words are still read by the poppler that ran, not by the untried one beside that
    pdftoppm; an Xpdf chosen gives way to the one beside it, which gives each word's place."""
    from manuscript_guard.checking import pages

    exe = ".exe" if WINDOWS else ""
    chosen, other = tmp_path / "chosen", tmp_path / "other"
    for folder in (chosen, other):
        folder.mkdir()
        (folder / f"pdftotext{exe}").write_bytes(b"")
    (other / f"pdftoppm{exe}").write_bytes(b"")
    program = str(chosen / f"pdftotext{exe}")
    for family, wanted in (("poppler", program), ("Xpdf", str(other / f"pdftotext{exe}"))):
        tried = (pdf_program.Tried(program, family, "1", ""),)
        monkeypatch.setattr(pdf_program, "placing", lambda tried=tried: pdf_program.Choice(
            program, tried))  # fmt: skip
        assert pages.word_reader(str(other / f"pdftoppm{exe}")) == wanted, family


def test_on_windows_a_pdftotext_with_no_extension_is_no_candidate(tmp_path: Path) -> None:
    """Windows starts only a file whose extension PATHEXT lists: a script named `pdftotext`
    on PATH is not one, and is not tried."""
    bare, exe = tmp_path / "a" / "pdftotext", tmp_path / "b" / "pdftotext.exe"
    env = {"PATH": os.pathsep.join([str(bare.parent), str(exe.parent)]),
           "PATHEXT": os.pathsep.join([".COM", ".EXE", ".BAT", ".CMD"])}  # fmt: skip
    found = pdf_program.candidates(env, lambda _name: str(bare), lambda file: file in {bare, exe},
                                   windows=True)  # fmt: skip
    assert found == [str(exe)]


# ------------------------------------------------------- the lines and each word's place


def _executable(*programs: Path) -> None:
    """Empty files `shutil.which` finds: on Linux and macOS it takes only one that may be run
    (review round 3 of #1093)."""
    for program in programs:
        program.parent.mkdir(parents=True)
        program.write_bytes(b"")
        program.chmod(program.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def test_the_lines_and_each_word_s_place_are_chosen_apart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Git Bash: Xpdf's first on PATH, a poppler after it, and the variable naming another
    poppler. The lines are read by Xpdf's, as they were before the choice (corpus run of
    2026-12-15); each word's place is asked of the variable's, else of the poppler on PATH."""
    exe = ".exe" if WINDOWS else ""
    xpdf, poppler, named = (tmp_path / name / f"pdftotext{exe}"
                            for name in ("git", "miktex", "named"))  # fmt: skip
    _executable(xpdf, poppler, named)
    says = {os.path.normcase(str(program)): said for program, said in (
        (xpdf, XPDF_SAYS), (poppler, POPPLER_SAYS), (named, POPPLER_SAYS))}  # fmt: skip

    def run(argv, **options):
        assert options.get("timeout"), argv
        said = says[os.path.normcase(argv[0])]
        if argv[1:] == ["-v"]:
            return subprocess.CompletedProcess(argv, 99, stdout="", stderr=said)
        return subprocess.CompletedProcess(argv, 0, stdout=pdf_program.WORDS, stderr="")

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setenv("PATH", os.pathsep.join([str(xpdf.parent), str(poppler.parent)]))
    monkeypatch.setenv("PATHEXT", ".EXE")
    monkeypatch.setenv(pdf_program.POPPLER, str(named))
    assert _same(xpdf, pdf_program.program() or "")
    assert _same(named, pdf_program.places_program() or "")
    assert pdf_program.family(pdf_program.places_program() or "") == "poppler"
    monkeypatch.delenv(pdf_program.POPPLER)
    assert _same(xpdf, pdf_program.program() or "")
    assert _same(poppler, pdf_program.places_program() or "")


def test_the_variable_s_program_reads_the_lines_where_none_on_path_does(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The variable's program comes after PATH's for the lines: it reads them only where none
    on PATH reads a PDF, as under a sandbox where MiKTeX's and Git's do not run."""
    exe = ".exe" if WINDOWS else ""
    first, named = tmp_path / "miktex" / f"pdftotext{exe}", tmp_path / "named" / f"pdftotext{exe}"
    _executable(first, named)

    def run(argv, **options):
        assert options.get("timeout"), argv
        if argv[1:] == ["-v"]:
            return subprocess.CompletedProcess(argv, 99, stdout="", stderr=POPPLER_SAYS)
        if os.path.normcase(argv[0]) == os.path.normcase(str(first)):
            return subprocess.CompletedProcess(argv, 1, stdout="", stderr="fresh TeX installation")
        return subprocess.CompletedProcess(argv, 0, stdout=pdf_program.WORDS, stderr="")

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setenv("PATH", str(first.parent))
    monkeypatch.setenv("PATHEXT", ".EXE")
    monkeypatch.setenv(pdf_program.POPPLER, str(named))
    assert _same(named, pdf_program.program() or "")
    assert _same(first, pdf_program.choice().passed_over[0].program)


def test_a_traced_page_is_read_by_the_program_that_reads_a_pdf_s_lines(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`trace` reads a page of a PDF as its text is read elsewhere, so with the program that
    reads a PDF's lines: in Git Bash, Xpdf's first on PATH, not the poppler after it that the
    paragraphs ask for each word's place (review round 3 of #1093)."""
    from manuscript_guard import tracing

    exe = ".exe" if WINDOWS else ""
    xpdf, poppler = (tmp_path / name / f"pdftotext{exe}" for name in ("git", "miktex"))
    _executable(xpdf, poppler)
    says = {os.path.normcase(str(xpdf)): XPDF_SAYS, os.path.normcase(str(poppler)): POPPLER_SAYS}
    read_with: list[str] = []

    def run(argv, **options):
        assert options.get("timeout"), argv
        said = says[os.path.normcase(argv[0])]
        if argv[1:] == ["-v"]:
            return subprocess.CompletedProcess(argv, 99, stdout="", stderr=said)
        if "-layout" in argv:
            read_with.append(argv[0])
        if options.get("text"):
            return subprocess.CompletedProcess(argv, 0, stdout=pdf_program.WORDS, stderr="")
        return subprocess.CompletedProcess(argv, 0, stdout=pdf_program.WORDS.encode(), stderr=b"")

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setenv("PATH", os.pathsep.join([str(xpdf.parent), str(poppler.parent)]))
    monkeypatch.setenv("PATHEXT", ".EXE")
    monkeypatch.delenv(pdf_program.POPPLER, raising=False)
    assert tracing._page(tmp_path / "output.pdf", 1).strip() == pdf_program.WORDS
    assert len(read_with) == 1 and _same(xpdf, read_with[0]), read_with


# ------------------------------------------- where its installer put it (Codex, 2026-12-16)
#
# Under Codex's Windows sandbox the only pdftotext on PATH was MiKTeX's, which found no setup
# for the sandbox's user, and the agent could not install poppler: winget would not start and
# no address resolved. Installed by the person, poppler went where winget puts it, which an
# app started before has not on its PATH.


def _winget(root: Path, *versions: str) -> list[Path]:
    """winget's folder of each version of poppler, under the package root `root`."""
    folders = [root / f"{pdf_program.WINGET_ID}_Microsoft.Winget.Source_8wekyb3d8bbwe"
               / f"poppler-{version}" / "Library" / "bin" for version in versions]  # fmt: skip
    for folder in folders:
        folder.mkdir(parents=True)
    return folders


def test_winget_s_poppler_is_looked_for_where_winget_puts_it_newest_first(tmp_path: Path) -> None:
    """As `winget --info` names them: for the user, then the machine, the links folder and
    the packages folder, then the machine's 32-bit packages folder (which has no links)."""
    user, machine, x86 = tmp_path / "local", tmp_path / "pf", tmp_path / "pf86"
    old, new = _winget(user / "Microsoft" / "WinGet" / "Packages", "24.08.0", "26.09.0")
    (other,) = _winget(machine / "WinGet" / "Packages", "25.12.0")
    (bits,) = _winget(x86 / "WinGet" / "Packages", "25.07.0")
    (user / "Microsoft" / "WinGet" / "Packages" / "Other.Tool_x" / "poppler-1" / "Library"
     / "bin").mkdir(parents=True)  # fmt: skip
    env = {"LOCALAPPDATA": str(user), "PROGRAMFILES": str(machine),
           "PROGRAMFILES(X86)": str(x86)}  # fmt: skip
    assert pdf_program.install_folders(env, windows=True, mac=False) == [
        user / "Microsoft" / "WinGet" / "Links", new, old,
        machine / "WinGet" / "Links", other, bits]  # fmt: skip
    assert pdf_program.install_folders({}, windows=True, mac=False) == []


def test_homebrew_s_folders_are_looked_in_on_a_mac_and_none_on_linux() -> None:
    """An app opened from the Dock has no /opt/homebrew/bin on its PATH."""
    assert pdf_program.install_folders({}, windows=False, mac=True) == [
        Path("/opt/homebrew/bin"), Path("/usr/local/bin")]
    assert pdf_program.install_folders({}, windows=False, mac=False) == []


def test_a_pdftotext_off_path_comes_after_path_s_and_the_variable_s_each_once(
    tmp_path: Path,
) -> None:
    """The readings of a terminal opened after the install are kept: the folder winget adds
    to PATH comes last on it, so what is found there comes after PATH's and the variable's.
    One reached both ways is counted once, where it comes first."""
    files = {tmp_path / name / "pdftotext" for name in ("named", "a", "winget", "brew")}
    env = {pdf_program.POPPLER: str(tmp_path / "named" / "pdftotext"),
           "PATH": str(tmp_path / "a")}  # fmt: skip
    installed = [tmp_path / "none", tmp_path / "winget", tmp_path / "a", tmp_path / "brew"]

    def found(named_first: bool) -> list[str]:
        return pdf_program.candidates(env, lambda _name: str(tmp_path / "a" / "pdftotext"),
                                      lambda file: file in files, windows=False,
                                      named_first=named_first, installed=installed)  # fmt: skip

    assert found(True) == [str(tmp_path / name / "pdftotext")
                           for name in ("named", "a", "winget", "brew")]  # fmt: skip
    assert found(False) == [str(tmp_path / name / "pdftotext")
                            for name in ("a", "named", "winget", "brew")]  # fmt: skip
    # With none on PATH, those where it was installed are still candidates.
    assert pdf_program.candidates({"PATH": ""}, lambda _name: None, lambda file: file in files,
                                  windows=False, installed=installed) == [  # fmt: skip
        str(tmp_path / name / "pdftotext") for name in ("winget", "a", "brew")]


def test_on_windows_what_winget_put_is_found_as_windows_runs_it(tmp_path: Path) -> None:
    (folder,) = _winget(tmp_path, "26.09.0")
    exe = folder / "pdftotext.exe"
    env = {"PATH": "", "PATHEXT": os.pathsep.join([".COM", ".EXE"])}
    found = pdf_program.candidates(env, lambda _name: None,
                                   lambda file: file == exe, windows=True,
                                   installed=[folder])  # fmt: skip
    assert found == [str(exe)]


def test_the_suite_looks_nowhere_past_path_and_the_variable() -> None:
    """A test that empties PATH means that no pdftotext is here: the machine running the
    suite may have poppler where winget or Homebrew put it (tests/conftest.py)."""
    assert pdf_program.installed_here() == []


@needs_pdftotext
def test_a_pdf_is_audited_where_path_has_none_that_runs_and_poppler_is_where_it_was_installed(
    tmp_path: Path, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    """End to end, the case of Codex's sandbox after the person installed poppler: PATH holds
    only a pdftotext that does not run, and the one that does is where its installer put it."""
    real = _real()
    assert real is not None
    broken = _broken(tmp_path / "broken")
    monkeypatch.delenv(pdf_program.POPPLER, raising=False)
    monkeypatch.setenv("PATH", str(broken.parent))
    monkeypatch.setattr(pdf_program, "installed_here", lambda: [Path(real).parent])
    paper = tmp_path / "paper.pdf"
    paper.write_bytes(typeset(["Results", "Of 412 patients, 77 (18.7%) had the event."],
                              columns=1))  # fmt: skip
    assert _same(real, pdf_program.program() or "")
    assert main(["audit", str(paper), "--json"]) != 2, capsys.readouterr().err
    assert "findings" in json.loads(capsys.readouterr().out)
    assert _same(broken, pdf_program.choice().passed_over[0].program)


@pytest.mark.parametrize("system", ["windows", "macos", "linux"])
def test_where_none_reads_the_person_is_given_the_command_to_run_in_a_terminal_of_their_own(
    system: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The agent tried winget and a download from its sandbox, and both failed; it then asked
    the person to make pdftotext "available to this environment". The refusal names the
    command doctor gives for this system, for the person to run."""
    from manuscript_guard.doctor import pieces, planning

    command = planning.alone(pieces.BY_KEY["poppler"], system)
    assert command and pieces.BY_KEY["poppler"].winget[0] == pdf_program.WINGET_ID
    monkeypatch.setattr(pdf_program, "_system", lambda: system)
    monkeypatch.setattr(shutil, "which", lambda name: f"/bin/{name}")
    monkeypatch.delenv(pdf_program.POPPLER, raising=False)
    run = Programs(miktex=(POPPLER_SAYS, 1), git=(XPDF_SAYS, OSError("Access is denied")))
    for said in (pdf_program.unusable(pdf_program.choose(["miktex", "git"], run=run)),
                 pdf_program.unusable(pdf_program.Choice(None))):  # fmt: skip
        said = " ".join(said.split())
        assert f"the person runs `{command}` in a terminal of their own" in said, said
        assert "an agent's sandbox may not run an installer or reach the network" in said, said
        assert "manuscript-guard doctor" in said, said


def test_where_no_package_manager_is_here_no_command_is_named(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A Fedora with no apt-get, or a Mac with no Homebrew: doctor checks for the manager
    first, and so does the refusal (round 1 of #1105's review)."""
    monkeypatch.setattr(pdf_program, "_system", lambda: "linux")
    monkeypatch.setattr(shutil, "which", lambda _name: None)
    said = pdf_program.fix()
    assert "apt-get" not in said and "the person runs" not in said, said
    assert said.startswith("install poppler's pdftotext: `manuscript-guard doctor` says how;")


def test_a_pdf_with_no_pdftotext_anywhere_is_refused_with_what_to_run(
    tmp_path: Path, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    """None on PATH, none named, none where it is installed: the audit's refusal ends with
    what to do, the command among it (round 1 of #1105's review)."""
    monkeypatch.delenv(pdf_program.POPPLER, raising=False)
    monkeypatch.setenv("PATH", str(tmp_path))
    paper = tmp_path / "paper.pdf"
    paper.write_bytes(typeset(["Results", "Of 412 patients."], columns=1))
    assert main(["audit", str(paper)]) == 2
    err = " ".join(capsys.readouterr().err.split())
    assert "paper.pdf is a PDF, and a PDF is read by pdftotext, which is not installed here: " \
        f"{' '.join(pdf_program.fix().split())}" in err, err


# ------------------------------------------------------------- round 2 of #1093's review


def _silent(folder: Path) -> Path:
    """A pdftotext that ends with 0 and gives no text, as one with no setup for its user may:
    on Windows a batch file, which Windows starts, elsewhere a script."""
    folder.mkdir(parents=True)
    if WINDOWS:
        program = folder / "pdftotext.bat"
        program.write_text("@echo fresh TeX installation 1>&2\r\n@exit /b 0\r\n",
                           encoding="ascii")  # fmt: skip
        return program
    program = folder / "pdftotext"
    program.write_text("#!/bin/sh\necho 'fresh TeX installation' >&2\nexit 0\n",
                       encoding="utf-8")  # fmt: skip
    program.chmod(program.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return program


@pytest.mark.parametrize("reader", ["audit", "proof", "hidden text"])
def test_the_only_pdftotext_giving_no_text_is_at_fault_for_each_reader_of_a_pdf(
    reader: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The audit, `proof` and the screen for hidden text each say the program is at fault,
    not the PDF a scan, where the only pdftotext ends with 0 and gives no text for any page."""
    from manuscript_guard.hidden.screen import UnsafeDocument, _pdf
    from manuscript_guard.proof.reading import UnreadableProof, readings

    only = _silent(tmp_path / "only")
    monkeypatch.delenv(pdf_program.POPPLER, raising=False)
    monkeypatch.setenv("PATH", str(only.parent))
    monkeypatch.setitem(sys.modules, "pypdf", None)
    paper = tmp_path / "paper.pdf"
    paper.write_bytes(typeset(["Results", "Of 412 patients."], columns=1))
    read, refused = {"audit": (reading._read, reading.UnreadablePdf),
                     "proof": (readings, UnreadableProof),
                     "hidden text": (_pdf, UnsafeDocument)}[reader]  # fmt: skip
    with pytest.raises(refused) as raised:
        read(paper)
    said = " ".join(str(raised.value).split())
    assert _same(f"paper.pdf could not be read: the pdftotext at {only}, the only one here, "
                 "does not read a PDF: it gave no text", said), said


def test_a_word_reader_taken_untried_is_not_asked_whose_it_is(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The only pdftotext found, taken untried for each word's place, reads a page's words
    with no `-v` run: none other is beside PATH's pdftoppm to be had."""
    from manuscript_guard.checking import pages

    def asked(*_args, **_kwargs):
        raise AssertionError("a program was run")

    only = str(tmp_path / "named" / "pdftotext")
    monkeypatch.setattr(pdf_program, "placing", lambda: pdf_program.Choice(only))
    monkeypatch.setattr(subprocess, "run", asked)
    assert pages.word_reader(str(tmp_path / "other" / "pdftoppm")) == only


def test_on_windows_the_variable_s_name_runs_as_its_exe_before_a_file_with_no_extension(
    tmp_path: Path,
) -> None:
    bare, exe = tmp_path / "pdftotext", tmp_path / "pdftotext.exe"
    env = {"PATHEXT": os.pathsep.join([".COM", ".EXE"])}
    assert pdf_program._named(str(bare), lambda file: file in {bare, exe}, True, env) == str(exe)
    assert pdf_program._named(str(bare), lambda file: file == bare, True, env) == str(bare)


def test_a_program_that_does_not_start_is_asked_its_version_once_and_given_no_page() -> None:
    """Windows refusing Git's pdftotext ("Illegal System DLL Relocation") refuses it for the
    page too: it is run once, for `-v`, and said not to start, the next one chosen."""
    runs: list[list[str]] = []

    def run(argv, **options):
        runs.append(argv)
        if argv[0] == "refused":
            raise OSError(22, "Illegal System DLL Relocation")
        if argv[1:] == ["-v"]:
            return subprocess.CompletedProcess(argv, 0, stdout="", stderr=POPPLER_SAYS)
        return subprocess.CompletedProcess(argv, 0, stdout=pdf_program.WORDS, stderr="")

    chosen = pdf_program.choose(["refused", "runs"], run=run, places=False)
    assert chosen.program == "runs"
    assert [argv for argv in runs if argv[0] == "refused"] == [["refused", "-v"]]
    assert chosen.passed_over[0].failed == (
        "it could not be started (Illegal System DLL Relocation)")
