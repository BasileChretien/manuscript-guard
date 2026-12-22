"""A Codex patch applied to a copy of the file, as Codex applies it (`hooks_patch.py`).

The rule on a list of topics compares the list before and after an edit. What is here is that the
text after is the one Codex leaves: the cases of its own tests (codex-rs/apply-patch, `lib.rs`,
read 2026-12-21) with other words, and the patches it refuses.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from manuscript_guard.hooks_patch import text_after

FILE = "one\ntwo\nthree\nfour\nfive\nsix\n"


def after(tmp_path: Path, *lines: str, text: str = FILE, name: str = "list.yaml") -> str | None:
    (tmp_path / "list.yaml").write_bytes(text.encode("utf-8"))
    patch = "\n".join(["*** Begin Patch", *lines, "*** End Patch"])
    return text_after(patch, tmp_path / name, tmp_path)


@pytest.mark.parametrize(
    ("lines", "left"),
    [
        (["@@", " one", "-two", "+2"], "one\n2\nthree\nfour\nfive\nsix\n"),
        (["-two", "+2"], "one\n2\nthree\nfour\nfive\nsix\n"),
        # Several chunks, each looked for after the one before it.
        (["@@", "-two", "+2", "@@", " four", "-five", "+5"], "one\n2\nthree\nfour\n5\nsix\n"),
        # Changes between lines that stay, and a line written at the end.
        (["@@", " one", "-two", "+2", " three", " four", "-five", "+5", " six", "+seven"],
         "one\n2\nthree\nfour\n5\nsix\nseven\n"),
        # A chunk that names no line is written at the end, whatever a later one takes away.
        (["@@", "+seven", "+eight", "@@", " one", "-two"],
         "one\nthree\nfour\nfive\nsix\nseven\neight\n"),
        # A line to look after, and the end of the file.
        (["@@ three", "-four", "+4"], "one\ntwo\nthree\n4\nfive\nsix\n"),
        (["@@", "-six", "+6", "*** End of File"], "one\ntwo\nthree\nfour\nfive\n6\n"),
        # An empty last line stands for the file's own end, and before a line added is a line.
        (["@@", " five", "-six", "+6", ""], "one\ntwo\nthree\nfour\nfive\n6\n"),
        (["@@", " five", " six", "", "+seven"], FILE + "\nseven\n"),
        # The space around a line, and typographic marks, are no difference.
        (["@@", "-  two  ", "+2"], "one\n2\nthree\nfour\nfive\nsix\n"),
    ],
)  # fmt: skip
def test_a_patch_leaves_what_codex_leaves(tmp_path: Path, lines: list[str], left: str) -> None:
    assert after(tmp_path, "*** Update File: list.yaml", *lines) == left


def test_the_line_found_is_the_one_after_the_context(tmp_path: Path) -> None:
    text = "- id: a\n  why: x\n- id: b\n  why: x\n"
    lines = ("*** Update File: list.yaml", "@@ - id: b", "-  why: x", "+  why: y")
    assert after(tmp_path, *lines, text=text) == "- id: a\n  why: x\n- id: b\n  why: y\n"


def test_typographic_marks_in_the_file_are_found_by_plain_ones(tmp_path: Path) -> None:
    text = "a \N{EN DASH} b \N{RIGHT SINGLE QUOTATION MARK}c\N{RIGHT SINGLE QUOTATION MARK}\n"
    lines = ("*** Update File: list.yaml", "-a - b 'c'", "+d")
    assert after(tmp_path, *lines, text=text) == "d\n"


def test_a_file_written_deleted_or_moved(tmp_path: Path) -> None:
    assert after(tmp_path, "*** Add File: list.yaml", "+new", "+", "+er") == "new\n\ner\n"
    assert after(tmp_path, "*** Delete File: list.yaml") == ""
    moving = ("*** Update File: list.yaml", "*** Move to: other.yaml", "@@", "-one", "+1")
    assert after(tmp_path, *moving) == ""
    assert after(tmp_path, *moving, name="other.yaml") == FILE.replace("one", "1")
    # Two changes to one file, the second to what the first left.
    twice = ("*** Update File: list.yaml", "-one", "+1", "*** Update File: ./list.yaml", "-1", "+I")
    assert after(tmp_path, *twice) == FILE.replace("one", "I")


def test_a_patch_wrapped_in_a_here_document_and_one_with_windows_line_ends(tmp_path: Path) -> None:
    (tmp_path / "list.yaml").write_bytes(FILE.replace("\n", "\r\n").encode("utf-8"))
    patch = "<<'EOF'\n*** Begin Patch\n*** Update File: list.yaml\n-one\n+1\n*** End Patch\nEOF"
    for given in (patch, patch.replace("\n", "\r\n")):
        assert text_after(given, tmp_path / "list.yaml", tmp_path) == FILE.replace("one", "1")


@pytest.mark.parametrize(
    "lines",
    [
        ["*** Update File: list.yaml", "-nine", "+9"],
        ["*** Update File: list.yaml", "@@ nine", "-one", "+1"],
        ["*** Update File: list.yaml", "@@", "-two", "+2", "@@", "-one", "+1"],
        ["*** Update File: list.yaml", "one", "+1"],
        ["*** Add File: list.yaml", "new"],
        ["*** Update File: another.yaml", "-one", "+1"],
        ["nothing of a patch"],
    ],
)  # fmt: skip
def test_a_patch_that_does_not_fit_leaves_nothing_to_compare(
    tmp_path: Path, lines: list[str]
) -> None:
    """Codex refuses it; the last but one is of another file."""
    assert after(tmp_path, *lines) is None


def test_a_text_that_is_no_patch_is_none(tmp_path: Path) -> None:
    for text in ("", "ls", "*** Begin Patch\n*** Update File: list.yaml\n-one\n+1"):
        assert text_after(text, tmp_path / "list.yaml", tmp_path) is None, text
