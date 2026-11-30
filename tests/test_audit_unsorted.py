"""`audit` says a paper's references it could not sort in one note (`auditing.unsorted`).

The corpus run on main at 710326696 audited 52 real preprints and gave 1,405
`reference-not-sorted` notes on 22 papers, one for each entry: 598 on docx-sport-A3, 579 on
docx-socio-B2, 65 on docx-psych-B2, 40 on docx-educ-A2. The author decided on one note per
paper listing the entries (decision 16, 2026-11-14), as the audit says the short forms left
undefined (#640) and the names from the code (#673). The other notes on an entry with no DOI
and no PMID stay one for each entry.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from manuscript_guard.audit import audit
from manuscript_guard.auditing import by_title, unsorted
from manuscript_guard.auditing.report import REFERENCES, Item
from manuscript_guard.cli import main
from manuscript_guard.findings import INFO

#: The shape docx-educ-A2 and docx-socio-A1 have: a list by author and year with no numbers,
#: in which entries the audit cannot sort stand among articles it can.
UNNUMBERED = (
    "# Results\n\nIt rose (Ross, 2019).\n\n# References\n\n"
    "Adams, J. (2018). Field notes from the archive.\n\n"
    "Ross, K. L. (2019). Ghosts in the classroom: passive disengagement and its implications "
    "for teachers. Teachers and Teaching, 25(3), 312-325.\n\n"
    "Brown, L. (2020). Personal communication.\n\n"
    "Clark, M. (2021). Interview transcripts of the second wave.\n"
)
#: A numbered list with one entry not sorted, and two articles whose titles are too short to
#: look up, each a note of its own.
NUMBERED = (
    "# Results\n\nIt rose [1-3].\n\n# References\n\n"
    "1. Ross KL. Ghosts. Teach Teach. 2019;25(3):312-25.\n"
    "2. Adams J. Field notes from the archive. 2018.\n"
    "3. Clark M. Ghosts. Teach Teach. 2019;25(3):312-25.\n"
)
WHY = ("not looked up: the type of work could not be read from the entry (by its shape neither "
       "an article, a book, a conference paper, a web page nor a legal text)")  # fmt: skip


def _paper(folder: Path, text: str = UNNUMBERED, name: str = "paper.md") -> Path:
    paper = folder / name
    paper.write_text(text, encoding="utf-8")
    return paper


def _found(capsys, *arguments: str) -> list[dict]:
    assert main(["audit", *arguments, "--json"]) == 0
    return json.loads(capsys.readouterr().out)["findings"]


def _unsorted(found: list[dict]) -> list[dict]:
    return [f for f in found if f["code"] == unsorted.CODE]


def test_a_paper_s_entries_not_sorted_are_one_note_at_the_first(tmp_path: Path, capsys) -> None:
    """One note where there were three: the entries in the list's order, at the first one's
    place, the reason said once in its words, each entry under it with the note it had."""
    paper = _paper(tmp_path)
    (one,) = _unsorted(_found(capsys, str(paper)))
    assert one["message"] == (f"3 entries {WHY}: entries 1, 3 and 4 of the list; check them by "
                              "hand"), one["message"]  # fmt: skip
    # With forward slashes on every system, as audit names a file (Basile, 2026-11-25).
    assert (one["path"], one["line"]) == (paper.as_posix(), 7)
    assert (one["severity"], one["counted"], one["section"]) == (INFO, False, REFERENCES)
    assert [(e["entry"], e["line"]) for e in one["entries"]] == [
        ("entry 1 of the list", 7), ("entry 3 of the list", 11), ("entry 4 of the list", 13)]
    assert one["entries"][0]["message"] == (f"entry 1 of the list: {WHY}: check it by hand")


def test_one_entry_not_sorted_is_still_one_note(tmp_path: Path, capsys) -> None:
    """A paper with a single entry not sorted has one note, said in the singular; the notes
    on the titles too short to look up stay one for each entry."""
    found = _found(capsys, str(_paper(tmp_path, NUMBERED)))
    (one,) = _unsorted(found)
    assert one["message"] == f"1 entry {WHY}: entry 2; check it by hand", one["message"]
    assert one["line"] == 8 and [e["entry"] for e in one["entries"]] == ["entry 2"]
    short = [f for f in found if f["code"] == by_title.CODES[by_title.UNSEARCHED]]
    assert [f["line"] for f in short] == [7, 9], short


def test_each_paper_audited_has_a_note_of_its_own(tmp_path: Path, capsys) -> None:
    """Two papers audited at once: a note for each, at its own first entry."""
    first = _paper(tmp_path, UNNUMBERED, "first.md")
    second = _paper(tmp_path, NUMBERED, "second.md")
    found = _unsorted(_found(capsys, str(first), str(second)))
    assert [(f["path"], f["line"], len(f["entries"])) for f in found] == [
        (first.as_posix(), 7, 3), (second.as_posix(), 8, 1)], found


def test_the_summary_and_the_tile_still_count_the_entries(tmp_path: Path, capsys) -> None:
    """The References line counts the entries to check by hand, not the one note, and the
    tile is still "to look at"."""
    from manuscript_guard.auditing.summary import LOOK, standings

    paper = _paper(tmp_path)
    assert main(["audit", str(paper)]) == 0
    said = capsys.readouterr().out
    assert "3 entries to check by hand (type of work not read): see below" in said, said
    # "Not sorted" read as a list in the wrong order (issue #890): said nowhere.
    assert "not sorted" not in said, said
    assert standings(audit([paper], None))["References"] == LOOK


def test_the_commented_copy_and_the_draft_say_it_once(tmp_path: Path, capsys) -> None:
    """The copy with comments lists one note for the entries, and the referee draft's
    further findings one bullet."""
    from manuscript_guard.auditing.commented import notes_of

    paper = _paper(tmp_path)
    notes = [note for note in notes_of(audit([paper], None), paper) if note.code == unsorted.CODE]
    assert len(notes) == 1 and "entries 1, 3 and 4 of the list" in notes[0].comment, notes
    target = tmp_path / "draft.md"
    assert main(["audit", str(paper), "--report-draft", str(target)]) == 0
    capsys.readouterr()
    further = target.read_text(encoding="utf-8").split("## Further findings")[1]
    assert further.count("the type of work could not be read") == 1, further


def _note(label: str, why: str, line: int) -> Item:
    return Item(REFERENCES, "G7", unsorted.CODE, f"{label}: {why}: check it by hand", INFO,
                False, Path("paper.md"), line)  # fmt: skip


def test_each_reason_is_said_once_with_its_entries() -> None:
    """Entries left unsorted for two reasons: each reason once, with its entries, in the
    order each is first met; the note stands at the first entry. Any other item is left as
    it was."""
    other = Item(REFERENCES, "G7", "would-ask", "entry 9: would ask Crossref", INFO, False,
                 Path("paper.md"), 2)  # fmt: skip
    found = [other, _note("entry 3", WHY, 5), _note("\\bibitem{a}", "not looked up: another way",
                                                    6), _note("entry 7", WHY, 9)]  # fmt: skip
    audited = unsorted.one_finding(found)
    assert audited[0] is other and len(audited) == 2
    one = audited[1]
    assert one.message == (f"3 entries {WHY}: entries 3 and 7; not looked up: another way: "
                           "\\bibitem{a}; check them by hand"), one.message  # fmt: skip
    assert (one.path, one.line, one.severity, one.counted) == (Path("paper.md"), 5, INFO, False)
    assert unsorted.one_finding([other]) == [other]


def test_entries_of_each_kind_are_named_in_runs() -> None:
    """A LaTeX list's entries are named by their keys; where a list is read in part as
    numbered and in part as not, as docx-psych-B2's was, each run of one kind is said once,
    in the list's order."""
    labels = ["\\bibitem{a}", "\\bibitem{b}", "entry 3", "entry 1 of the list",
              "entry 2 of the list", "entry 34", "entry 38"]  # fmt: skip
    (one,) = unsorted.one_finding([_note(label, WHY, at) for at, label in enumerate(labels, 3)])
    assert one.message.endswith(
        ": \\bibitem{a} and \\bibitem{b}, then entry 3, then entries 1 and 2 of the list, then "
        "entries 34 and 38; check them by hand"), one.message  # fmt: skip
    assert one.message.startswith("7 entries not looked up: ") and one.line == 3


# ------------------------------------------------------------ round 1 of the review of #679

_ARTICLE = ("Ross KL. Ghosts in the classroom: passive disengagement. Teach Teach. "
            "2019;25(3):312-25.")  # fmt: skip
_NOT_SORTED = "Adams J. Field notes from the archive. 2018."


def _typed(count: int) -> str:
    """A list whose numbers are typed with the stop escaped, as Markdown keeps a number from
    starting a list, entry 2 the one not sorted."""
    escaped = chr(92) + "."
    return "\n\n".join(f"{at}{escaped} {_NOT_SORTED if at == 2 else _ARTICLE}"
                       for at in range(1, count + 1))  # fmt: skip


#: One section whose typed numbers start again at 1: one census, two entries labelled
#: "entry 2".
RESTARTED = ("# Results\n\nIt rose [1-5].\n\n# References\n\n" + _typed(5) + "\n\n" + _typed(3)
             + "\n")  # fmt: skip


def test_two_entries_of_one_label_are_told_apart_by_their_places(tmp_path: Path,
                                                                 capsys) -> None:  # fmt: skip
    """A list whose numbering starts again holds two entries named "entry 2": each is said
    with the line it stands at, and an entry whose label is its own is said as before."""
    (one,) = _unsorted(_found(capsys, str(_paper(tmp_path, RESTARTED))))
    lines = [entry["line"] for entry in one["entries"]]
    assert [entry["entry"] for entry in one["entries"]] == ["entry 2", "entry 2"]
    assert one["message"] == (f"2 entries {WHY}: entries 2 (line {lines[0]}) and 2 (line "
                              f"{lines[1]}); check them by hand"), one["message"]  # fmt: skip


needs_pandoc = pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not installed")


def _docx(folder: Path, text: str) -> Path:
    _paper(folder, text)
    subprocess.run(["pandoc", "paper.md", "-o", "paper.docx"], cwd=folder, check=True,
                   timeout=120)  # fmt: skip
    return folder / "paper.docx"


@needs_pandoc
def test_a_docx_s_two_entries_of_one_label_are_told_apart_by_their_paragraphs(
    tmp_path: Path, capsys
) -> None:
    """In a .docx each is said by its heading and paragraph, as the audit places things
    there."""
    (one,) = _unsorted(_found(capsys, str(_docx(tmp_path, RESTARTED))))
    assert one["message"].endswith(": entries 2 (References, paragraph 2) and 2 (References, "
                                   "paragraph 7); check them by hand"), one["message"]


@needs_pandoc
def test_a_list_under_a_heading_of_its_own_is_not_in_the_census(tmp_path: Path,
                                                                capsys) -> None:  # fmt: skip
    """Round 1 of #679 asked whether two lists numbered from 1, "References" and
    "Supplementary references" under headings of their own, make one census: here they do
    not, as "Supplementary references" is not read as a bibliography's heading, so the
    census ends there and no label is repeated. Two "References" headings with another
    between do make one census (DESIGN.md, Known gaps)."""
    text = ("# Results\n\nIt rose [1-5].\n\n# References\n\n" + _typed(5)
            + "\n\n# Supplementary references\n\n" + _typed(3) + "\n")  # fmt: skip
    (one,) = _unsorted(_found(capsys, str(_docx(tmp_path, text))))
    assert one["message"] == f"1 entry {WHY}: entry 2; check it by hand", one["message"]
