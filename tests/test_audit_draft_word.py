"""`--report-draft FILE.docx`: the start of a referee's report as a Word file.

It says what the Markdown draft says, in the same order and to the word: both are written from one
list of paragraphs. What the paper's own words hold is set as it was typed, since Word reads no
Markdown and the file is the referee's to finish. It is made without pandoc, holds no date and no
name, and asks Word to keep the referee's name out of it, since a journal may promise that nobody
is told who they are.
"""

from __future__ import annotations

import subprocess
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from manuscript_guard.auditing import draft
from manuscript_guard.auditing.document import document_facts
from manuscript_guard.auditing.draft import FIRST, Block, Draft
from manuscript_guard.cli import main
from manuscript_guard.hidden import read_hidden
from manuscript_guard.text.docx import read_docx_text

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
V1 = (
    "# Abstract\n\nOf 120 participants, 45 fell.\n\n# Methods\n\nFalls were counted by a nurse.\n\n"
    "# Results\n\nOf 120 participants, 45 fell (Table 1).\n\nTable 1. Falls by arm.\n\n"
    "| Arm | Falls |\n|---|---|\n| Treated | 21 |\n| Others | 24 |\n| Total | 45 |\n\n"
    "# Discussion\n\nThe treatment prevents falls.\n"
)
V2 = V1.replace("| Others | 24 |", "| Others | 25 |").replace("prevents", "may prevent")


@pytest.fixture
def paper(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    for name, text in (("v1.md", V1), ("v2.md", V2)):
        (tmp_path / name).write_text(text, encoding="utf-8")
    (tmp_path / "mine.txt").write_text(
        "1. Table 1: the rows do not add up.\n\n2. \"The treatment prevents falls\" is too "
        "strong.\n", encoding="utf-8")  # fmt: skip
    return tmp_path


def said_in(node: ET.Element) -> str:
    """The words of a `w:t` as Word shows them: spaces at its ends only where it says so."""
    kept = node.get("{http://www.w3.org/XML/1998/namespace}space") == "preserve"
    return (node.text or "") if kept else (node.text or "").strip()


def paragraphs(path: Path) -> list[tuple[str, str]]:
    """Each paragraph of a .docx: its style's name, and its words."""
    with zipfile.ZipFile(path) as archive:
        names = {style.get(f"{W}styleId"): style.find(f"{W}name").get(f"{W}val")
                 for style in ET.fromstring(archive.read("word/styles.xml")).iter(f"{W}style")}
        body = ET.fromstring(archive.read("word/document.xml"))
    found = []
    for paragraph in body.iter(f"{W}p"):
        style = paragraph.find(f"{W}pPr/{W}pStyle")
        said = {f"{W}br": "\n", f"{W}tab": "\t"}
        words = "".join(said_in(node) if node.tag == f"{W}t" else said.get(node.tag, "")
                        for node in paragraph.iter())  # fmt: skip
        found.append((names[style.get(f"{W}val")] if style is not None else "Normal", words))
    return found


#: How the Markdown draft opens a paragraph of each style, and its words with that taken off.
OPENS = {"heading 1": "## ", "heading 2": "### ", "List Bullet": "- ", "List Continue": "  ",
         "Quoted words": "  ", "Draft note": "", "Normal": ""}  # fmt: skip


def as_markdown(found: list[tuple[str, str]]) -> list[str]:
    return [OPENS[style] + (draft._code(words) if style == "Quoted words" else words)
            for style, words in found]  # fmt: skip


def bare(markdown: str) -> list[str]:
    """The Markdown draft's lines that hold words, an option's name without its backticks."""
    quoted = [line for line in markdown.split("\n") if line.strip()]
    return [line if line.startswith("  `") else line.replace("`", "") for line in quoted]


def both(asked: list[str], folder: Path) -> tuple[str, Path]:
    """What one command writes as Markdown, and the Word file it writes when asked for one."""
    for name in ("draft.md", "draft.docx"):
        assert main([*asked, "--report-draft", name]) in (0, 1)
    return (folder / "draft.md").read_text(encoding="utf-8"), folder / "draft.docx"


@pytest.mark.parametrize(
    "asked",
    [["audit", "v2.md"], ["compare", "v1.md", "v2.md", "--comments", "mine.txt"]],
    ids=["audit", "compare"],
)
def test_the_word_draft_says_what_the_markdown_one_says(paper: Path, asked: list[str]) -> None:
    markdown, word = both(asked, paper)
    found = paragraphs(word)
    assert found[0] == ("Draft note", FIRST)
    assert as_markdown(found) == bare(markdown)
    # The table's total is wrong, so there is a finding with the line it stands on.
    assert any(style == "Quoted words" for style, _words in found)


def test_the_word_draft_of_a_package_alone_says_the_same(paper: Path) -> None:
    from test_audit_package import small_package

    root = small_package(paper)
    markdown, word = both(["audit", "--package", str(root)], paper)
    assert as_markdown(paragraphs(word)) == bare(markdown)


def test_the_markdown_draft_is_laid_out_as_it_was() -> None:
    """A blank line around each heading, paragraph and list, and none inside a list."""
    made = Draft([
        Block(draft.NOTE, "First."), Block(draft.HEADING, "Read"), Block(draft.POINT, "a"),
        Block(draft.POINT, "b", own=False), Block(draft.QUOTED, "`x` y", own=False),
        Block(draft.POINT, "c"), Block(draft.MORE, "e.g. d", own=False),
        Block(draft.UNDER, "Not read"), Block(draft.SAID, "Said."), Block(draft.POINT, "e"),
    ])  # fmt: skip
    assert made == ("First.\n\n## Read\n\n- a\n- b\n  `` `x` y ``\n- c\n  e.g. d\n\n"
                    "### Not read\n\nSaid.\n\n- e\n")  # fmt: skip


def test_its_headings_are_word_s_and_its_points_a_list(paper: Path) -> None:
    """So that Word's navigation shows them, and a point the referee adds is one of the list."""
    _markdown, word = both(["audit", "v2.md"], paper)
    read = read_docx_text(word)
    lines = read.text.split("\n")
    assert {"What was read", "Exact findings", "Checks that ran and found nothing"} <= {
        lines[at] for at in read.headings}  # fmt: skip
    with zipfile.ZipFile(word) as archive:
        styles = ET.fromstring(archive.read("word/styles.xml"))
    (bullet,) = [one for one in styles.iter(f"{W}style")
                 if one.find(f"{W}name").get(f"{W}val") == "List Bullet"]  # fmt: skip
    assert bullet.find(f"{W}pPr/{W}numPr") is not None


#: What Markdown would read, what XML cannot hold, and what it holds only when escaped.
AWKWARD = ["*p*<0.05 & **no** more", "``so'' he said, ``again''", "see [12](http://x.example)",
           "a_b_c # not a heading", "<b>bold</b> $x^2$", "  two  spaces ", "論文 45 例",
           "a\ttab"]  # fmt: skip


@pytest.mark.parametrize("words", AWKWARD)
def test_what_a_finding_says_is_set_as_it_was_typed(tmp_path: Path, words: str) -> None:
    """A finding's words may be the paper's. The Markdown draft leaves them to what reads it."""
    made = Draft([Block(draft.NOTE, FIRST), Block(draft.POINT, words, own=False)])
    draft.write(tmp_path / "draft.docx", made)
    assert paragraphs(tmp_path / "draft.docx")[1] == ("List Bullet", words)


def test_what_xml_cannot_hold_is_left_out_and_a_new_line_is_kept(tmp_path: Path) -> None:
    made = Draft([Block(draft.POINT, "one\x00\x0b\x1f\ufffe\ud800\ntwo\r\nthree\rfour", own=False)])
    draft.write(tmp_path / "draft.docx", made)
    assert paragraphs(tmp_path / "draft.docx") == [("List Bullet", "one\ntwo\nthree\nfour")]


def test_an_option_the_draft_names_is_set_apart_without_its_backticks(tmp_path: Path) -> None:
    made = Draft([Block(draft.SAID, "Those `--strict` counts, and `--known` too.")])
    draft.write(tmp_path / "draft.docx", made)
    with zipfile.ZipFile(tmp_path / "draft.docx") as archive:
        body = ET.fromstring(archive.read("word/document.xml"))
    runs = [("".join(t.text for t in run.iter(f"{W}t")), run.find(f"{W}rPr/{W}rStyle") is not None)
            for run in body.iter(f"{W}r")]  # fmt: skip
    assert runs == [("Those ", False), ("--strict", True), (" counts, and ", False),
                    ("--known", True), (" too.", False)]  # fmt: skip


def test_the_same_report_gives_the_same_bytes_with_no_date_and_no_name(paper: Path) -> None:
    for name in ("one.docx", "two.docx"):
        assert main(["audit", "v2.md", "--report-draft", name]) == 0
    one = paper / "one.docx"
    assert one.read_bytes() == (paper / "two.docx").read_bytes()
    with zipfile.ZipFile(one) as archive:
        assert {info.date_time for info in archive.infolist()} == {(1980, 1, 1, 0, 0, 0)}
    facts = document_facts(one)
    assert (facts.people, facts.comments, facts.insertions, facts.note) == ([], 0, 0, "")
    assert not read_hidden(one).found


def test_word_is_asked_to_keep_the_referee_s_name_out_of_it(paper: Path) -> None:
    assert main(["audit", "v2.md", "--report-draft", "draft.docx"]) == 0
    with zipfile.ZipFile(paper / "draft.docx") as archive:
        settings = ET.fromstring(archive.read("word/settings.xml"))
    assert settings.find(f"{W}removePersonalInformation") is not None


def test_it_needs_no_other_program(paper: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A referee may have no pandoc, and the page in the browser has none."""

    def never(*args, **_kwargs):
        raise AssertionError(f"a program was run: {args}")

    monkeypatch.setattr(subprocess, "Popen", never)
    assert main(["audit", "v2.md", "--report-draft", "draft.docx"]) == 0
    assert (paper / "draft.docx").is_file()


@pytest.mark.parametrize("asked", [["audit", "v2.md"], ["compare", "v1.md", "v2.md"]])
def test_it_is_never_written_over_a_file(paper: Path, asked: list[str], capsys) -> None:
    (paper / "draft.docx").write_bytes(b"my own words")
    assert main([*asked, "--report-draft", "draft.docx"]) == 2
    assert (paper / "draft.docx").read_bytes() == b"my own words"
    assert "there already" in capsys.readouterr().err


def test_it_is_not_written_over_one_that_came_meanwhile(tmp_path: Path) -> None:
    (tmp_path / "draft.docx").write_bytes(b"my own words")
    with pytest.raises(FileExistsError):
        draft.write(tmp_path / "draft.docx", Draft([Block(draft.NOTE, FIRST)]))
    assert (tmp_path / "draft.docx").read_bytes() == b"my own words"


def test_another_ending_is_refused_and_both_are_named(paper: Path, capsys) -> None:
    assert main(["audit", "v2.md", "--report-draft", "draft.txt"]) == 2
    assert ("--report-draft writes Markdown or a Word file: name a file ending .md or .docx, not "
            "draft.txt") in capsys.readouterr().err  # fmt: skip


def test_the_letter_is_still_markdown_alone(paper: Path, capsys) -> None:
    """`--letter` and `review --report` name their file by the same rule, and write no Word."""
    assert main(["audit", "v2.md", "--letter", "letter.docx"]) == 2
    assert "--letter writes Markdown: name a file ending .md, not letter.docx" in (
        capsys.readouterr().err)  # fmt: skip
    assert not (paper / "letter.docx").exists()
    assert draft.refused(paper / "report.docx", [], "--report").startswith("--report writes Mark")


@pytest.mark.parametrize("name", ["report.md", "report.docx"])
def test_a_draft_kept_in_the_paper_s_folder_is_audited_as_a_paper(
    paper: Path, name: str, capsys
) -> None:
    """A known limit, as for any text there: the folder is the paper's, says who names it."""
    (paper / "sent").mkdir()
    (paper / "sent" / "v2.md").write_text(V2, encoding="utf-8")
    assert main(["audit", "sent/v2.md", "--report-draft", f"sent/{name}"]) == 0
    capsys.readouterr()
    assert main(["audit", "sent"]) == 0
    assert capsys.readouterr().out.startswith("Audited 2 file(s).")


def test_the_finished_report_is_read_as_the_comments_on_the_next_version(
    paper: Path, capsys
) -> None:
    """The referee types their points in it, and names it when the revision comes."""
    from manuscript_guard.comparing.letters import comment_items_of, read_text_of

    points = [Block(draft.SAID, "1. Table 1: the rows do not add up to the total."),
              Block(draft.SAID, "2. \u201cThe treatment prevents falls\u201d is too strong.")]
    draft.write(paper / "report.docx", Draft(points))
    read = comment_items_of(read_text_of(paper / "report.docx", "the comments"))
    assert [name for name, _line, _text in read] == ["comment 1", "comment 2"]
    capsys.readouterr()
    assert main(["compare", "v1.md", "v2.md", "--comments", "report.docx"]) == 0
    said = capsys.readouterr().out
    assert "comment 1: it names Table 1" in said and "comment 2: the passage it quotes" in said
