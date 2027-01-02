"""`--report-draft FILE.docx`: the start of a referee's report as a Word file.

It says what the Markdown draft says, in the same order and to the word: both are written from one
list of paragraphs. What the paper's own words hold is set as it was typed, since Word reads no
Markdown and the file is the referee's to finish. It is made without pandoc, holds no date and no
name, and asks Word to keep the referee's name out of it, since a journal may promise that nobody
is told who they are. When the revision comes, the finished report is named as the referee's
comments, and the lines the draft wrote are none of them.
"""

from __future__ import annotations

import copy
import json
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


def finished(path: Path, *typed: str, changed: tuple[str, str] | None = None) -> None:
    """The draft as a referee leaves it: these typed in it, the first two among its points and in
    their style, as Word gives a new line that of the one before; and one line changed."""
    with zipfile.ZipFile(path) as archive:
        parts = {name: archive.read(name) for name in archive.namelist()}
    body = ET.fromstring(parts["word/document.xml"])
    listed = next(at for at, one in enumerate(body[0])
                  if "ListBullet" in ET.tostring(one, "unicode"))  # fmt: skip
    for at, words in enumerate(typed):
        said = copy.deepcopy(body[0][listed])
        for run in said.findall(f"{W}r")[1:]:
            said.remove(run)
        said.find(f"{W}r/{W}t").text = words
        body[0].insert(listed + 1 + at if at < 2 else len(body[0]), said)
    if changed:
        node = next(one for one in body.iter(f"{W}t") if one.text == changed[0])
        node.text = changed[1]
    parts["word/document.xml"] = ET.tostring(body, encoding="utf-8")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in parts.items():
            archive.writestr(name, data)


def compared(capsys, *more: str) -> dict[str, list[str]]:
    """What a comparison says of the finished report, by section."""
    capsys.readouterr()
    assert main(["compare", "v1.md", "v2.md", "--comments", "report.docx", *more, "--json"]) == 0
    said: dict[str, list[str]] = {}
    for one in json.loads(capsys.readouterr().out)["findings"]:
        said.setdefault(one["section"], []).append(one["message"])
    return said


POINTS = ("Table 1: the rows do not add up to the total.",
          "\u201cThe treatment prevents falls\u201d is too strong.",
          "The dose is given nowhere.")  # fmt: skip


@pytest.mark.parametrize("numbered", [False, True], ids=["a paragraph each", "numbered"])
def test_the_finished_report_is_read_as_the_comments_on_the_next_version(
    paper: Path, numbered: bool, capsys
) -> None:
    """The referee types their points in the draft an audit wrote, and names it when the revision
    comes: the draft's own lines are no comment of theirs."""
    assert main(["audit", "v1.md", "--report-draft", "report.docx"]) == 0
    drafted = len(paragraphs(paper / "report.docx"))
    typed = [f"{at}. {said}" for at, said in enumerate(POINTS, 1)] if numbered else POINTS
    finished(paper / "report.docx", *typed)
    said = compared(capsys)
    mine = said["Your comments"]
    assert len(mine) == 3
    assert "it names Table 1" in mine[0] and "the passage it quotes" in mine[1]
    assert "not matched" in mine[2]
    if numbered:
        assert [one.split(":")[0] for one in mine] == ["comment 1", "comment 2", "comment 3"]
    assert any(f"without the {drafted} line(s)" in one for one in said["Versions"])


def test_the_draft_made_from_the_folder_of_a_paper_sent_is_the_comments_on_the_next_version(
    paper: Path, capsys
) -> None:
    """The whole way in the folder a journal's paper is kept in: `audit` of the folder writes the
    draft, the finished report is added with the next version, and `compare` finds all three."""
    assert main(["confidential", "start", "kept", "v1.md"]) == 0
    assert main(["audit", "kept", "--report-draft", "kept/report.docx"]) == 0
    drafted = len(paragraphs(paper / "kept" / "report.docx"))
    finished(paper / "kept" / "report.docx", *POINTS)
    assert main(["confidential", "add", "kept", "--version", "v2.md",
                 "--comments", "kept/report.docx"]) == 0  # fmt: skip
    capsys.readouterr()
    assert main(["compare", "kept", "--report-draft", "kept/second.docx", "--json"]) == 0
    printed = capsys.readouterr()
    assert "with report.docx" in printed.err and "has no mark" not in printed.err
    said = [(one["section"], one["message"]) for one in json.loads(printed.out)["findings"]]
    assert len([one for section, one in said if section == "Your comments"]) == 3
    assert any(f"without the {drafted} line(s)" in one for _, one in said)
    assert (paper / "kept" / "second.docx").is_file()


def test_a_line_of_the_draft_that_was_changed_is_the_referee_s(paper: Path, capsys) -> None:
    assert main(["audit", "v1.md", "--report-draft", "report.docx"]) == 0
    was = next(words for style, words in paragraphs(paper / "report.docx") if style == "heading 1")
    finished(paper / "report.docx", changed=(was, f"{was}: not all of Table 1"))
    assert ["it names Table 1" in one for one in compared(capsys)["Your comments"]] == [True]


@pytest.mark.parametrize("now", ["P > 0.05 in Table 1", "p < 0.05 in Table 1", "P < 0.05: no"])
def test_one_sign_changed_in_a_line_makes_it_the_referee_s(tmp_path: Path, now: str) -> None:
    from manuscript_guard.auditing.draft_word import not_the_draft_s
    from manuscript_guard.comparing.letters import read_text_of

    was = "P < 0.05 in Table 1"
    path = tmp_path / "report.docx"
    draft.write(path, Draft([Block(draft.SAID, "Kept."), Block(draft.POINT, was, own=False)]))
    assert not_the_draft_s(path, read_text_of(path, "it"))[0].strip() == ""
    finished(path, changed=(was, now))
    kept, left_out = not_the_draft_s(path, read_text_of(path, "it"))
    assert (kept.strip(), left_out) == (now, 1)


@pytest.mark.parametrize("words", [
    *AWKWARD, "| a | b |", "1. a point with a number", "- a point", "Table 1. Falls by arm.",
    "one\ntwo\r\nthree", "a\x00b\ufffe \ud800c", "a\u00a0b \u200bc", "10\u207b\u00b3 \u2212 0.5",
    "References", "[1]",
])  # fmt: skip
def test_whatever_a_line_of_the_draft_holds_it_is_known_again(tmp_path: Path, words: str) -> None:
    from manuscript_guard.auditing.draft_word import not_the_draft_s
    from manuscript_guard.comparing.letters import read_text_of

    path = tmp_path / "report.docx"
    kinds = ("note", "heading", "under", "said", "point", "more", "quoted", "model")
    draft.write(path, Draft([Block(kind, words, own=own) for kind in kinds
                             for own in (True, False)]))  # fmt: skip
    kept, left_out = not_the_draft_s(path, read_text_of(path, "it"))
    assert (kept.strip(), left_out) == ("", 16)


def test_what_the_letter_quotes_of_the_draft_is_still_the_referee_s_report(
    paper: Path, capsys
) -> None:
    """A line of the draft left in the report was sent to the authors, who may answer it."""
    assert main(["audit", "v1.md", "--report-draft", "report.docx"]) == 0
    left = next(words for style, words in paragraphs(paper / "report.docx")
                if style == "List Bullet" and "headings" in words)  # fmt: skip
    (paper / "letter.md").write_text(f'You wrote: "{left}".\n', encoding="utf-8")
    said = compared(capsys, "--response", "letter.md")
    assert any("quotes your comments" in one for one in said["Response letter"])


def test_a_draft_that_lost_its_mark_is_read_whole(paper: Path) -> None:
    """A known limit: a program that keeps no document variable, and a report that is no draft."""
    from manuscript_guard.auditing.draft_word import MARK, not_the_draft_s
    from manuscript_guard.comparing.letters import read_text_of

    assert main(["audit", "v1.md", "--report-draft", "report.docx"]) == 0
    path = paper / "report.docx"
    text = read_text_of(path, "the comments")
    kept, left_out = not_the_draft_s(path, text)
    assert (kept.strip(), left_out) == ("", len(paragraphs(path)))
    # Each line keeps its place.
    assert kept.count("\n") == text.count("\n")
    with zipfile.ZipFile(path) as archive:
        parts = {name: archive.read(name) for name in archive.namelist()}
    for settings in (parts["word/settings.xml"].replace(MARK.encode(), b"another"), None):
        with zipfile.ZipFile(path, "w") as archive:
            for name, data in {**parts, "word/settings.xml": settings}.items():
                if data is not None:
                    archive.writestr(name, data)
        assert not_the_draft_s(path, text) == (text, 0)
    assert not_the_draft_s(paper / "mine.txt", "1. Mine.") == ("1. Mine.", 0)


def test_the_mark_of_a_long_draft_is_one_word_can_read(tmp_path: Path) -> None:
    """Word reads no document variable of more than 65,280 characters."""
    from manuscript_guard.auditing.draft_word import not_the_draft_s
    from manuscript_guard.comparing.letters import read_text_of

    path = tmp_path / "long.docx"
    said = [Block(draft.POINT, f"line {at}: P is\tabove 0.05\nand said twice", own=False)
            for at in range(9001)]  # fmt: skip
    draft.write(path, Draft([Block(draft.NOTE, "---"), *said]))
    with zipfile.ZipFile(path) as archive:
        settings = ET.fromstring(archive.read("word/settings.xml"))
    held = [one.get(f"{W}val") for one in settings.iter(f"{W}docVar")]
    assert len(held) == 3 and max(map(len, held)) <= 65_280
    kept, left_out = not_the_draft_s(path, read_text_of(path, "the comments"))
    assert (kept.strip(), left_out) == ("", 9002)
