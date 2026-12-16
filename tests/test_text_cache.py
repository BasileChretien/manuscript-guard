"""The text of a stored source PDF, kept between runs of `check` (athlete-leakage-study A9).

G7 had pdftotext read each stored PDF on every run: 36 of them took 32 s of a session start
whose gates have 45. A run that may answer from what was kept reads a PDF whose bytes and
reader are as they were from the text kept for it; everything a paper is sent on reads it
again.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from manuscript_guard import pdf_program, text_cache
from manuscript_guard.literature import sources
from manuscript_guard.running import gate_run
from manuscript_guard.text_cache import PLACE, texts_kept

SOURCE = "fictionalHepaticCohort2021"


@pytest.fixture(autouse=True)
def outside_ci(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CI", raising=False)


class Reader:
    """A reader that gives a file's text as its bytes say, and counts what it was asked."""

    def __init__(self, first: bool = True) -> None:
        self.asked: list[tuple[str, bool]] = []
        self.first = first

    def __call__(self, path: Path, layout: bool) -> tuple[str, bool]:
        self.asked.append((path.name, layout))
        return path.read_text(encoding="utf-8"), self.first


def pdf(folder: Path, text: str = "The crude incidence was 14.") -> Path:
    path = folder / "paper.pdf"
    path.write_text(text, encoding="utf-8")
    return path


def test_a_pdf_read_before_is_taken_from_the_text_kept(tmp_path: Path) -> None:
    path, reader = pdf(tmp_path), Reader()
    for _run in range(3):
        with texts_kept(tmp_path / "build"):
            assert text_cache.read(path, True, reader) == "The crude incidence was 14."
    assert reader.asked == [("paper.pdf", True)]

    with texts_kept(tmp_path / "build"):
        text_cache.read(path, False, reader)
    assert reader.asked[1:] == [("paper.pdf", False)], "read in order, it is another text"


def test_a_pdf_whose_bytes_changed_is_read_again(tmp_path: Path) -> None:
    path, reader = pdf(tmp_path), Reader()
    with texts_kept(tmp_path / "build"):
        text_cache.read(path, True, reader)
    pdf(tmp_path, "The crude incidence was 41.")
    with texts_kept(tmp_path / "build"):
        assert text_cache.read(path, True, reader) == "The crude incidence was 41."
    assert len(reader.asked) == 2


def test_another_reader_reads_it_again(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path, reader = pdf(tmp_path), Reader()
    with texts_kept(tmp_path / "build"):
        text_cache.read(path, True, reader)
    monkeypatch.setattr(text_cache, "_reader", lambda: "pdftotext elsewhere 1 2")
    with texts_kept(tmp_path / "build"):
        text_cache.read(path, True, reader)
    assert len(reader.asked) == 2


def test_a_pdftotext_replaced_by_another_of_its_size_and_time_is_taken_for_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Known gaps: the reader is known by its path, size and time, so another `pdftotext` put
    at the same path with both kept is taken for the one that read (round 1 of #1060).

    It is the only pdftotext found: one `MANUSCRIPT_GUARD_POPPLER` names, as on CI's Windows,
    would be a second, chosen to read where this one, no program, does not run."""
    folder = tmp_path / "bin"
    folder.mkdir()
    tool = folder / ("pdftotext.exe" if os.name == "nt" else "pdftotext")
    tool.write_bytes(b"the first reader")
    tool.chmod(0o755)
    monkeypatch.setenv("PATH", str(folder))
    monkeypatch.delenv(pdf_program.POPPLER, raising=False)
    stamp = tool.stat().st_mtime_ns
    path, reader = pdf(tmp_path), Reader()
    with texts_kept(tmp_path / "build"):
        text_cache.read(path, True, reader)

    tool.write_bytes(b"another reader!!")
    os.utime(tool, ns=(stamp, stamp))
    with texts_kept(tmp_path / "build"):
        text_cache.read(path, True, reader)
    assert len(reader.asked) == 1, "taken for the one that read"

    os.utime(tool, ns=(stamp + 10**9, stamp + 10**9))
    with texts_kept(tmp_path / "build"):
        text_cache.read(path, True, reader)
    assert len(reader.asked) == 2, "another time is another reader"


def test_only_check_next_and_the_hooks_line_answer_from_the_texts_kept() -> None:
    """Known gaps: `build`, `submit`, `package`, `verify` and every other command read the PDF.
    Only these three ask `gate_run` for the texts kept, and only `gate_run` keeps them; a run
    that does not ask reads the PDF (`test_check_reads_a_source_pdf_once_and_reads_it_again_at_
    submission`) (round 1 of #1060)."""
    import ast

    import manuscript_guard

    root = Path(manuscript_guard.__file__).parent
    asking, keeping = set(), set()
    for file in sorted(root.rglob("*.py")):
        tree = ast.parse(file.read_text(encoding="utf-8"))
        for function in ast.walk(tree):
            if not isinstance(function, ast.FunctionDef | ast.AsyncFunctionDef):
                continue
            where = f"{file.relative_to(root).as_posix()}::{function.name}"
            for call in ast.walk(function):
                if not isinstance(call, ast.Call):
                    continue
                if any(word.arg == "cached" and isinstance(word.value, ast.Constant)
                       and word.value.value is True for word in call.keywords):  # fmt: skip
                    asking.add(where)
                named = getattr(call.func, "id", None) or getattr(call.func, "attr", None)
                if named == "texts_kept":
                    keeping.add(where)
    assert asking == {
        "cli_checking.py::cmd_check",
        "guide/reading.py::inspect",
        "hooks.py::_status_of",
    }
    assert keeping == {"running.py::gate_run"}


def test_nothing_is_kept_outside_a_run_that_asks_for_it(tmp_path: Path) -> None:
    path, reader = pdf(tmp_path), Reader()
    text_cache.read(path, True, reader)
    text_cache.read(path, True, reader)
    assert len(reader.asked) == 2
    assert not (tmp_path / "build").exists()


def test_a_text_the_second_reader_gave_is_not_kept(tmp_path: Path) -> None:
    """pdftotext there and failing, pypdf's text is used and the next run asks pdftotext
    again."""
    path, reader = pdf(tmp_path), Reader(first=False)
    for _run in range(2):
        with texts_kept(tmp_path / "build"):
            text_cache.read(path, True, reader)
    assert len(reader.asked) == 2


def test_a_kept_text_that_does_not_read_is_as_none(tmp_path: Path) -> None:
    path, reader = pdf(tmp_path), Reader()
    with texts_kept(tmp_path / "build"):
        text_cache.read(path, True, reader)
    (kept,) = (tmp_path / "build" / PLACE).iterdir()
    for broken in ("{", "[]", json.dumps({**json.loads(kept.read_text("utf-8")), "text": 3}),
                   json.dumps({**json.loads(kept.read_text("utf-8")), "version": "0.0.1"})):
        kept.write_text(broken, encoding="utf-8")
        with texts_kept(tmp_path / "build"):
            assert text_cache.read(path, True, reader) == "The crude incidence was 14."
    assert len(reader.asked) == 5


def test_a_run_that_ends_keeps_only_the_texts_it_asked_for(tmp_path: Path) -> None:
    folder = tmp_path / "build" / PLACE
    path, reader = pdf(tmp_path), Reader()
    with texts_kept(tmp_path / "build"):
        text_cache.read(path, True, reader)
    (own,) = (file.name for file in folder.iterdir())
    gone = folder / f"{'0' * 64}.layout.json"
    left = folder / f"{'1' * 64}.order.json.4242.part"
    mine = folder / "notes.txt"
    for file in (gone, left, mine):
        file.write_text("{}", encoding="utf-8")
    with texts_kept(tmp_path / "build"):
        text_cache.read(path, True, reader)
    assert sorted(file.name for file in folder.iterdir()) == sorted([own, mine.name])
    assert len(reader.asked) == 1


def test_a_run_stopped_midway_keeps_what_it_read(tmp_path: Path) -> None:
    """A hook is stopped at its limit: what it read is there for the next one."""
    path, reader = pdf(tmp_path), Reader()
    with pytest.raises(KeyboardInterrupt), texts_kept(tmp_path / "build"):
        text_cache.read(path, True, reader)
        raise KeyboardInterrupt
    with texts_kept(tmp_path / "build"):
        text_cache.read(path, True, reader)
    assert len(reader.asked) == 1


def _as_pdf(project: Path) -> Path:
    """The example's stored source of `SOURCE` as a PDF, which G7 reads with `_read_pdf`."""
    stored = project / "literature" / "sources"
    (stored / f"{SOURCE}.txt").rename(stored / f"{SOURCE}.pdf")
    for name in ("ledger.yaml", "passages.yaml"):
        file = project / "literature" / name
        text = file.read_text(encoding="utf-8")
        file.write_text(text.replace(f"{SOURCE}.txt", f"{SOURCE}.pdf"), encoding="utf-8")
    return stored / f"{SOURCE}.pdf"


def test_check_reads_a_source_pdf_once_and_reads_it_again_at_submission(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _as_pdf(project)
    reader = Reader()
    monkeypatch.setattr(sources, "_extracted", reader)

    first, *_rest = gate_run(project, cached=True)
    read_once = len(reader.asked)
    assert read_once, "G7 reads the stored PDF"
    again, *_rest = gate_run(project, cached=True)
    assert len(reader.asked) == read_once, "a second check reads none of it again"
    assert [one.code for one in again.findings] == [one.code for one in first.findings]

    # At submission one more check reads it: each run is only asked to read it again.
    for why, run in (
        ("at submission", lambda: gate_run(project, cached=True, submission=True)),
        ("viewed at submission", lambda: gate_run(project, cached=True, stage="submission")),
        ("by whatever does not ask for the cache", lambda: gate_run(project)),
        ("in CI", lambda: (monkeypatch.setenv("CI", "true"), gate_run(project, cached=True))),
    ):
        before = len(reader.asked)
        run()
        assert len(reader.asked) > before, f"the source is read {why}"


def test_a_kept_text_edited_by_hand_is_found_at_submission_only(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Known gaps: the text kept is trusted until submission, an edit of it included. G7 looks
    for a quote in a PDF's reading order where its layout lacks it (#1020), so both texts are
    kept, and both edited."""
    stored = _as_pdf(project)
    monkeypatch.setattr(sources, "_extracted", Reader())
    clean, *_rest = gate_run(project, cached=True)
    with texts_kept(project / "build"):  # a run keeps only the texts it read
        for layout in (True, False):
            text_cache.read(stored, layout, Reader())
    assert len(list((project / "build" / PLACE).iterdir())) == 2
    for kept in (project / "build" / PLACE).iterdir():
        entry = json.loads(kept.read_text(encoding="utf-8"))
        entry["text"] = "Nothing of the kind is said here."
        kept.write_text(json.dumps(entry), encoding="utf-8")

    edited, *_rest = gate_run(project, cached=True)
    assert "quote-not-in-source" in codes(edited) - codes(clean)
    submitted, *_rest = gate_run(project, cached=True, submission=True)
    assert "quote-not-in-source" not in codes(submitted)


def codes(report) -> set[str]:
    return {finding.code for finding in report.findings}
