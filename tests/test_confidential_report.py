"""The beginning of a report from one reading by a model on this computer (`confidential read
--report-draft`): each paragraph of the model's is marked, and what is the reviewer's is empty."""

from __future__ import annotations

import copy
import json
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest
from test_audit_draft_word import W, paragraphs
from test_confidential_read import (  # noqa: F401
    GOOD,
    WORD,
    Runner,
    _agreed,
    _holding,
    _point,
    _read,
    _shown,
    _told,
    folder,
    runner,
)

from manuscript_guard.auditing.draft import MODEL_S
from manuscript_guard.cli import main

EMPTY = ("Whether the paper should be published", "For the editor alone")
WITH_ALL = {"summary": GOOD["summary"], "points": [
    *GOOD["points"], _point("the ratio was 1.4 in all", "No interval is given.", "minor"),
    _point("Adults were asked twice about falls", "This was never said."),
    _point("Of 412 adults, 61 fell", "The paper should be rejected for this."),
]}  # fmt: skip


@pytest.fixture
def read_once(
    folder: Path, runner: Runner, capsys: pytest.CaptureFixture[str]  # noqa: F811
) -> Path:  # fmt: skip
    runner.turns = [WITH_ALL]
    assert _agreed(folder, capsys)[0] == 0
    return folder


def _drafted(folder: Path, name: str, *given: str) -> Path:  # noqa: F811
    at = folder / name
    assert _read(folder, "--report-draft", str(at), *given) == 0
    return at


@pytest.mark.parametrize("ending", [".docx", ".md"])
def test_each_paragraph_of_the_model_s_is_marked_and_no_other(
    read_once: Path, ending: str, capsys: pytest.CaptureFixture[str]
) -> None:
    at = _drafted(read_once, f"report{ending}")
    said = ([words for _style, words in paragraphs(at)] if ending == ".docx" else
            at.read_text(encoding="utf-8").splitlines())  # fmt: skip
    marked = [one for one in said if one.startswith(MODEL_S)]
    assert marked == [
        f"{MODEL_S} {GOOD['summary']}",
        f"{MODEL_S} Major: What was adjusted for is not said.",
        f"{MODEL_S} Minor: One question about a whole year misses falls.",
        f"{MODEL_S} Major: The design cannot support this advice.",
        f"{MODEL_S} Minor: No interval is given.",
    ]
    theirs = [GOOD["summary"], *(one["point"] for one in WITH_ALL["points"])]
    assert not [one for one in said for words in theirs if words in one and one not in marked]


def test_what_was_set_apart_is_in_no_draft(
    read_once: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    said = _drafted(read_once, "report.md").read_text(encoding="utf-8")
    assert "never said" not in said and "rejected" not in said and "asked twice" not in said
    assert "Left out: 2 of its points" in said


def test_a_summary_with_a_verdict_is_left_out(
    folder: Path, runner: Runner, capsys: pytest.CaptureFixture[str]  # noqa: F811
) -> None:  # fmt: skip
    runner.turns = [{"summary": "A study of falls that is not suitable for publication.",
                     "points": []}]  # fmt: skip
    assert _agreed(folder, capsys)[0] == 0
    said = _drafted(folder, "report.md").read_text(encoding="utf-8")
    assert "suitable for publication" not in said and "summary is left out" in said
    assert "No point of the model's can be used" in said and f"\n{MODEL_S}" not in said


def test_the_places_of_the_reviewer_are_empty(
    read_once: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    said = paragraphs(_drafted(read_once, "report.docx"))
    for heading in EMPTY:
        at = said.index(("heading 1", heading))
        assert said[at + 1 : at + 2] in ([], [("heading 1", "How this report was written")])
    assert said[-1] == ("heading 1", EMPTY[1])


def test_the_line_for_the_journal_names_the_model_and_says_nothing_of_the_reviewer(
    read_once: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    said = [words for _style, words in paragraphs(_drafted(read_once, "report.docx"))]
    line = said[said.index("How this report was written") + 1]
    assert line == ("The language model gemma4:26b, run with Ollama on the reviewer's own "
                    "computer, read the text of the paper and wrote a first version of parts of "
                    "this report.")  # fmt: skip


def test_a_point_on_the_supplement_is_under_its_own_file(
    read_once: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    said = paragraphs(_drafted(read_once, "report.docx"))
    under = [words for style, words in said if style == "heading 2"]
    assert under == ["Methods (version-1/paper.md)", "Discussion (version-1/paper.md)",
                     "Sensitivity analysis (version-1/more.md)"]  # fmt: skip


def test_both_files_say_the_same(read_once: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from test_audit_draft_word import as_markdown

    word = as_markdown(paragraphs(_drafted(read_once, "report.docx")))
    text = _drafted(read_once, "report.md").read_text(encoding="utf-8").splitlines()
    assert word == [one for one in text if one]


def test_only_the_mark_has_a_face_of_its_own(
    read_once: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Whoever deletes the mark has a paragraph like the others."""
    at = _drafted(read_once, "report.docx")
    with zipfile.ZipFile(at) as archive:
        body = ET.fromstring(archive.read("word/document.xml"))
    faces = [(node.find(f"{W}rPr/{W}rStyle").get(f"{W}val"), "".join(node.itertext()))
             for node in body.iter(f"{W}r") if node.find(f"{W}rPr") is not None]  # fmt: skip
    assert faces == [("ModelMark", MODEL_S)] * 5


def test_a_draft_that_no_model_wrote_in_names_none(
    read_once: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A journal may look at the styles of a report: `audit`'s has none of a model's."""
    audited = read_once / "audit.docx"
    assert main(["audit", str(read_once), "--report-draft", str(audited)]) == 0
    held = []
    for at in (audited, _drafted(read_once, "report.docx")):
        with zipfile.ZipFile(at) as archive:
            held.append(b"".join(archive.read(name) for name in archive.namelist()))
    assert b"Model" not in held[0] and b'w:styleId="ModelMark"' in held[1]


def test_no_model_is_asked_for_a_draft_of_what_is_kept(
    read_once: Path, runner: Runner, capsys: pytest.CaptureFixture[str]  # noqa: F811
) -> None:  # fmt: skip
    capsys.readouterr()
    before = len(runner.httpd.seen)
    at = read_once / "report.docx"
    assert _read(read_once, "--report-draft", str(at), "--json") == 0
    told = _told(capsys)
    assert told["draft"] == str(at) and told["kept"] == "readings/1.json" and not told["failed"]
    assert len(runner.httpd.seen) == before


def test_the_draft_is_of_the_newest_reading(
    folder: Path, runner: Runner, capsys: pytest.CaptureFixture[str]  # noqa: F811
) -> None:  # fmt: skip
    for number in range(1, 12):  # by its number, so that 11 is after 9
        runner.turns = [{**GOOD, "summary": f"Reading {number}."}]
        assert _agreed(folder, capsys)[0] == 0
    assert "Reading 11." in _drafted(folder, "report.md").read_text(encoding="utf-8")


def test_a_reading_and_its_draft_in_one_go(
    folder: Path, runner: Runner, capsys: pytest.CaptureFixture[str]  # noqa: F811
) -> None:  # fmt: skip
    yes = _shown(folder, capsys)["fingerprint"]
    at = folder / "report.docx"
    given = ["--model", "gemma4:26b", "--agreed", yes, "--json", "--report-draft", str(at)]
    assert _read(folder, *given) == 0
    told = _told(capsys)
    assert told["draft"] == str(at) and at.is_file() and told["kept"] == "readings/1.json"
    assert _holding(folder.parent, WORD) >= {"2027-a/version-1/paper.md"}


def test_nothing_is_read_where_the_draft_could_not_be_written(
    folder: Path, runner: Runner, capsys: pytest.CaptureFixture[str]  # noqa: F811
) -> None:  # fmt: skip
    """Better before an hour of reading than after it."""
    yes = _shown(folder, capsys)["fingerprint"]
    (folder / "report.docx").write_bytes(b"mine")
    for name in ("report.docx", "report.pdf", "no-folder/report.docx"):
        given = ["--model", "gemma4:26b", "--agreed", yes, "--report-draft", str(folder / name)]
        assert _read(folder, *given) == 2
        assert "Nothing was read" in capsys.readouterr().err
    assert not runner.sent and (folder / "report.docx").read_bytes() == b"mine"


def test_a_draft_that_could_not_be_written_leaves_the_reading(
    folder: Path, runner: Runner, capsys: pytest.CaptureFixture[str], monkeypatch  # noqa: F811
) -> None:  # fmt: skip
    from manuscript_guard.auditing import draft

    def no_room(*_: object) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(draft, "write", no_room)
    yes = _shown(folder, capsys)["fingerprint"]
    given = ["--model", "gemma4:26b", "--agreed", yes, "--json",
             "--report-draft", str(folder / "report.docx")]  # fmt: skip
    assert _read(folder, *given) == 1
    told = _told(capsys)
    assert told["failed"]["why"] == "no-draft" and told["draft"] is None
    assert told["kept"] == "readings/1.json" and told["reading"]["summary"] == GOOD["summary"]


@pytest.mark.parametrize("given, said", [
    (["--dry-run"], "give one of them"),
    (["--minutes", "5"], "goes with --model"),
    (["--agreed", "0123456789abcdef"], "goes with --model"),
])  # fmt: skip
def test_what_goes_with_no_draft_is_refused(
    read_once: Path, given: list[str], said: str, capsys: pytest.CaptureFixture[str]
) -> None:
    at = read_once / "report.md"
    assert _read(read_once, "--report-draft", str(at), *given) == 2
    assert said in capsys.readouterr().err and not at.exists()


def test_with_no_reading_there_is_no_draft(
    folder: Path, runner: Runner, capsys: pytest.CaptureFixture[str]  # noqa: F811
) -> None:  # fmt: skip
    assert _read(folder, "--report-draft", str(folder / "report.md")) == 2
    assert "holds no reading by a model" in capsys.readouterr().err


@pytest.mark.parametrize("held", [
    "{", "[]", '{"schema": "manuscript-guard/confidential-reading/1"}'])  # fmt: skip
def test_a_reading_that_somebody_changed_makes_no_draft(
    read_once: Path, held: str, capsys: pytest.CaptureFixture[str]
) -> None:
    (read_once / "readings" / "1.json").write_text(held, encoding="utf-8")
    assert _read(read_once, "--report-draft", str(read_once / "report.md")) == 2
    assert "Nothing was written" in capsys.readouterr().err


def test_a_draft_outside_the_folder_is_said_to_stay(
    read_once: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _read(read_once, "--report-draft", str(tmp_path / "report.docx")) == 0
    assert "stays when the folder is deleted" in capsys.readouterr().out
    _drafted(read_once, "report.docx")
    assert "is deleted with the folder" in capsys.readouterr().out


def test_an_older_version_and_words_to_a_model_are_said_in_the_draft(
    read_once: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "v2.md").write_text("# Falls\n\nAll changed.\n", encoding="utf-8")
    assert main(["confidential", "add", str(read_once), "--version", str(tmp_path / "v2.md")]) == 0
    kept = read_once / "readings" / "1.json"
    kept.write_text(json.dumps({**json.loads(kept.read_bytes()), "to_a_model": 2}),
                    encoding="utf-8")  # fmt: skip
    said = _drafted(read_once, "report.md").read_text(encoding="utf-8")
    assert "The newest version in the folder is 2" in said and "in 2 places of the paper" in said


def test_a_path_in_what_was_not_read_is_as_it_is(read_once: Path) -> None:
    """`Version-1/paper.docx` is no file where the system tells capitals apart."""
    kept = read_once / "readings" / "1.json"
    notes = ["No figure is read.", "version-1/paper.docx: 2 equations made in Word"]
    kept.write_text(json.dumps({**json.loads(kept.read_bytes()), "notes": notes}),
                    encoding="utf-8")  # fmt: skip
    said = _drafted(read_once, "report.md").read_text(encoding="utf-8")
    assert "No figure is read." in said and "No figure is read.." not in said
    assert "version-1/paper.docx: 2 equations made in Word." in said and "Version-1" not in said


def test_what_the_reviewer_leaves_as_the_model_wrote_it_is_no_comment_of_theirs(
    read_once: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """`compare --comments`, when the revision comes: a paragraph with its mark is the draft's, and
    one whose mark was deleted is the reviewer's."""
    at = _drafted(read_once, "report.docx")
    all_of_it = len(paragraphs(at))
    with zipfile.ZipFile(at) as archive:
        parts = {name: archive.read(name) for name in archive.namelist()}
    body = ET.fromstring(parts["word/document.xml"])
    taken = next(one for one in body.iter(f"{W}p")
                 if "What was adjusted for" in "".join(one.itertext()))  # fmt: skip
    taken.remove(taken.find(f"{W}r"))
    text = taken.find(f"{W}r/{W}t")
    text.text = text.text.strip()
    parts["word/document.xml"] = ET.tostring(copy.deepcopy(body), encoding="utf-8")
    with zipfile.ZipFile(at, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in parts.items():
            archive.writestr(name, data)
    (tmp_path / "v2.md").write_text("# Falls\n\nAll changed.\n", encoding="utf-8")
    assert main(["confidential", "add", str(read_once), "--version", str(tmp_path / "v2.md"),
                 "--comments", str(at)]) == 0  # fmt: skip
    capsys.readouterr()
    assert main(["compare", str(read_once), "--json"]) == 0
    said = [(one["section"], one["message"])
            for one in json.loads(capsys.readouterr().out)["findings"]]
    assert any(f"without the {all_of_it - 1} line(s)" in one for _, one in said)
    mine = [one for section, one in said if section == "Your comments"]
    assert [one.split(":")[0] for one in mine] == ["paragraph 1"]
