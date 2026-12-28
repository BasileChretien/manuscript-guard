"""`import --json`: what a returned document changes, for a program that shows it before it is
written.

It says what the import prints and decides nothing: `tests/held_json.py` holds every import the
suite runs, asked for `--json` or not, to the schema and to its own sentences. Here is what a
program does with it: the text it shows is the one `--apply` writes, or the one it saves itself.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from pathlib import Path

import pytest

from manuscript_guard.cli import main

needs_pandoc = pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not installed")

ALPHA = "Alpha paragraph talks about the cohort of patients."
PAPA = "Papa paragraph reports that several reports were excluded for missing dates."
BOUND = "Romeo paragraph counts {{results.cohort.n_reports}} reports before the analysis."
BRAVO = "Bravo paragraph describes the exposure window."
MAIN = "manuscript/main.md"


def _sent(project: Path, *blocks: str) -> Path:
    """The paper cut down to `blocks`, built; its text."""
    from test_corruption import _paper

    path = _paper(project, *blocks)
    assert main(["build", str(project), "--offline", "--skip-checks"]) == 0
    return path


def _back(project: Path, tmp_path: Path, change) -> Path:
    from test_corruption import _UNCHECKED, _sent_back

    return _sent_back(project, tmp_path, change, document=_UNCHECKED)


def _swapped(xml: str, first: str, second: str) -> str:
    """The paragraphs that begin so, each in the other's place."""
    from test_corruption import _word_paragraph

    one, two = _word_paragraph(xml, first), _word_paragraph(xml, second)
    return xml.replace(one, "@@", 1).replace(two, one, 1).replace("@@", two, 1)


def _said(capsys, document: Path, project: Path, *options: str) -> tuple[int, dict]:
    capsys.readouterr()
    status = main(["import", str(document), str(project), "--json", *options])
    return status, json.loads(capsys.readouterr().out)


def _kinds(said: dict) -> list[str]:
    return [one["kind"] for one in said["left"]]


@needs_pandoc
def test_the_text_it_gives_is_the_one_apply_writes(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = _sent(project, "# Methods", ALPHA, PAPA, BOUND, BRAVO)
    before = path.read_bytes()
    back = _back(project, tmp_path, lambda xml: _swapped(
        xml.replace("Alpha paragraph talks", "Alpha paragraph speaks", 1),
        "Papa paragraph", "Romeo paragraph"))  # fmt: skip
    status, said = _said(capsys, back, project)
    assert status == 1 and not said["ok"] and not said["applied"], said
    assert path.read_bytes() == before, "nothing is written without --apply"
    assert (said["document"], said["part"], said["refused"]) == ("back.docx", "main", None)
    (file,) = said["files"]
    assert (file["file"], file["digest"]) == (MAIN, hashlib.sha256(before).hexdigest())

    reworded = [one for one in said["changes"] if not one["moved"]]
    moved = [one for one in said["changes"] if one["moved"]]
    assert [(one["was"], one["now"], one["file"], one["line"]) for one in reworded] == [
        (ALPHA, ALPHA.replace("talks", "speaks"), MAIN,
         before.decode("utf-8").splitlines().index(ALPHA) + 1)]  # fmt: skip
    # Of two that changed places, one is said to have moved past the other.
    assert len(moved) == 1 and moved[0]["was"] == moved[0]["now"] in (PAPA, BOUND)
    assert said["left"] == []

    status, done = _said(capsys, back, project, "--apply")
    assert status == 0 and done["ok"] and done["applied"], done
    assert path.read_text(encoding="utf-8") == file["text"]
    assert (done["files"], done["changes"]) == (said["files"], said["changes"])
    assert file["text"].index("Romeo") < file["text"].index("Papa")


@needs_pandoc
def test_a_program_can_save_that_text_itself(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The digest and the text are what `text/save` takes, of a file with a mark at its start and
    with Windows line endings too, which stay."""
    pytest.importorskip("pygls")
    from manuscript_guard.serve import texts

    path = _sent(project, "# Methods", ALPHA, BRAVO)
    mark = chr(0xFEFF).encode("utf-8")
    path.write_bytes(mark + path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    assert main(["build", str(project), "--offline", "--skip-checks"]) == 0
    before = path.read_bytes()
    back = _back(project, tmp_path, lambda xml: xml.replace("window", "period", 1))
    _status, said = _said(capsys, back, project)
    (file,) = said["files"]
    assert "\r" not in file["text"] and not file["text"].startswith(chr(0xFEFF))
    texts.save(texts.asked({"folder": str(project), **file}, "text/save"))
    assert path.read_bytes() == before.replace(b"window", b"period")


@needs_pandoc
def test_what_is_left_says_which_paragraph_and_why(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A number changed in Word and a paragraph deleted: neither is written, and each is there
    with where it stands, what it was and what came back."""
    from test_corruption import _word_paragraph
    from test_roundtrip import _word_delete

    path = _sent(project, "# Methods", ALPHA, BOUND, BRAVO, PAPA)
    printed = re.search(r"counts (\S+) reports", _shown_in(project, "Romeo paragraph"))
    assert printed

    def change(xml: str) -> str:
        romeo = _word_paragraph(xml, "Romeo paragraph")
        changed = romeo.replace(printed.group(1), "999", 1)
        assert changed != romeo
        xml = xml.replace(romeo, changed, 1)
        return _word_delete(xml, _word_paragraph(xml, "Bravo paragraph"))

    status, said = _said(capsys, _back(project, tmp_path, change), project)
    assert status == 1 and said["files"] == [] and said["changes"] == []
    assert _kinds(said) == ["reworded", "deleted"], said["left"]
    number, deleted = said["left"]
    (one,) = number["items"]
    lines = path.read_text(encoding="utf-8").split("\n")
    assert (one["file"], one["line"], one["what"]) == (MAIN, lines.index(BOUND) + 1, "paragraph")
    assert one["was"] == BOUND.replace("{{results.cohort.n_reports}}", printed.group(1))
    assert "999" in one["now"] and number["why"]
    (gone,) = deleted["items"]
    assert (gone["was"], gone["now"], gone["line"]) == (BRAVO, None, lines.index(BRAVO) + 1)
    assert "delete it in the .md yourself" in deleted["why"][0]


def _shown_in(project: Path, begins: str) -> str:
    from test_corruption import _UNCHECKED

    from manuscript_guard.roundtrip import read_blocks

    return next(block.text for block in read_blocks(project / "build" / _UNCHECKED)
                if block.text.startswith(begins))  # fmt: skip


@needs_pandoc
def test_text_with_no_identifier_and_a_paragraph_no_longer_named_are_left(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A heading changed in Word; and, with `--force`, a paragraph whose source changed since the
    build. The first has no place to give, and neither has the second."""
    path = _sent(project, "# Methods", ALPHA, "## Data", BRAVO, PAPA)
    back = _back(project, tmp_path, lambda xml: xml.replace(">Data<", ">Sources<", 1)
                 .replace("window", "period", 1))  # fmt: skip
    path.write_text(path.read_text(encoding="utf-8").replace(BRAVO, "Another text."), "utf-8")
    status, said = _said(capsys, back, project)
    assert status == 1 and said["refused"]["code"] == "older-source"
    assert said["refused"]["force"] and "\n" not in said["refused"]["says"]
    assert (said["part"], said["files"], said["left"]) == (None, [], [])

    _status, said = _said(capsys, back, project, "--force")
    assert said["refused"] is None and said["part"] == "main"
    left = {one["kind"]: one for one in said["left"]}
    assert {(one["was"], one["now"], one["file"]) for one in left["other-text"]["items"]} == {
        ("Data", None, None), (None, "Sources", None)}  # fmt: skip
    (unnamed,) = left["not-compared"]["items"]
    assert "period" in unnamed["now"] and unnamed["line"] is None and unnamed["paragraph"]


@needs_pandoc
def test_each_comment_is_there_with_its_paragraph_and_the_record_it_goes_in(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from test_filed_comments import built, commented, records

    words = "This analysis asks whether"
    back = commented(built(project), tmp_path / "back.docx", [
        {"on": words, "text": "Which signal?", "author": "Ann Coauthor"},
        {"reply_to": 0, "text": "The one of 2019.", "author": "Ben Second"},
    ])  # fmt: skip
    status, said = _said(capsys, back, project)
    assert status == 0 and said["files"] == said["changes"] == said["left"] == []
    (one,) = said["comments"]
    text = (project / MAIN).read_text(encoding="utf-8")
    assert (one["by"], one["text"], one["on"]) == ("Ann Coauthor", "Which signal?", "paragraph")
    assert (one["file"], one["line"]) == (MAIN, text[: text.index(words)].count("\n") + 1)
    assert [(reply["by"], reply["text"]) for reply in one["replies"]] == [
        ("Ben Second", "The one of 2019.")]  # fmt: skip
    (record,) = said["records"]
    assert len(record["new"]) == 1 and record["refused"] is None
    assert not (project / record["file"]).exists() and records(project) == {}
    # Comments alone are no failure: `ok` says nothing of them, and `records` does.
    assert said["ok"] and not said["applied"]

    _status, said = _said(capsys, back, project, "--apply")
    assert (project / record["file"]).is_file() and said["records"] == [record]
    _status, again = _said(capsys, back, project, "--apply")
    assert [(one["new"], one["kept"]) for one in again["records"]] == [([], 1)]


@needs_pandoc
@pytest.mark.parametrize("code", ["which-document", "older-source"])
def test_comments_with_no_document_to_be_filed_with_are_said_not_to_be_filed(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], code: str
) -> None:
    """A document whose paragraphs carry no identifier: nothing says whether it is the paper or
    the supplement, and its comments have no record to go in. Refused for another reason first,
    it is no different."""
    from test_filed_comments import commented

    path = _sent(project, "# Methods", ALPHA, BRAVO)
    back = _back(project, tmp_path, lambda xml: xml.replace('w:name="mg-p-', 'w:name="other-'))
    back = commented(back, tmp_path / "noted.docx",
                     [{"on": "Alpha paragraph", "text": "Which one?", "author": "Ann Coauthor"}])
    if code == "older-source":
        path.write_text(path.read_text(encoding="utf-8") + "\nMore text.\n", encoding="utf-8")
    status, said = _said(capsys, back, project, "--apply")
    assert status == 1 and said["refused"]["code"] == code
    assert [one["text"] for one in said["comments"]] == ["Which one?"]
    assert said["records"] == [] and not (project / "review" / "comments").exists()
    assert any("The comments are not filed" in one for one in said["notes"]), said["notes"]


@needs_pandoc
def test_a_part_saved_by_the_program_leaves_the_comments_to_file(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A person takes one change of two, and the program saves the text with it. The import then
    has a text the document was not built from: it refuses the edits and files the comment."""
    from test_filed_comments import commented

    path = _sent(project, "# Methods", ALPHA, BRAVO, PAPA)
    back = _back(project, tmp_path, lambda xml: xml.replace("window", "period", 1)
                 .replace("missing dates", "absent dates", 1))  # fmt: skip
    back = commented(back, tmp_path / "noted.docx",
                     [{"on": "Alpha paragraph", "text": "Which one?", "author": "Ann Coauthor"}])
    _status, said = _said(capsys, back, project)
    assert len(said["changes"]) == 2
    path.write_text(path.read_text(encoding="utf-8").replace("window", "period"), "utf-8")
    status, said = _said(capsys, back, project, "--apply")
    assert status == 1 and said["refused"]["code"] == "older-source" and said["files"] == []
    assert "missing dates" in path.read_text(encoding="utf-8")
    (record,) = said["records"]
    assert record["refused"] is None and (project / record["file"]).is_file()


@needs_pandoc
def test_a_suggested_edit_and_the_answer_its_finding_gets(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from test_suggestions import offered_round
    from word_edits import decide

    document = offered_round(project)
    back = decide(document, tmp_path / "back.docx", {1: "accept", 2: "reject", 3: "reject"},
                  replies={3: "The aim reads as a question already."})  # fmt: skip
    _status, said = _said(capsys, back, project)
    assert [one["state"] for one in said["suggestions"]] == ["accepted", "refused", "refused"]
    assert said["comments"] == [], "a panel's own comments are not a co-author's"
    assert said["suggestions"][2]["replies"][0]["text"] == "The aim reads as a question already."
    closes = [one["closes"] for one in said["answers"]]
    assert True in closes and all((project / one["file"]).is_file() for one in said["answers"])
    _status, done = _said(capsys, back, project, "--apply")
    assert [one["closes"] for one in done["answers"]] == closes


@needs_pandoc
def test_a_line_saved_while_it_runs_gives_no_text(
    project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    """The text would hold the line and the digest would not be its file's. Without `--json`
    nothing is read of the file for a program, and the import says what it would do."""
    from test_text_files import first, save

    from manuscript_guard import merge

    path = _sent(project, "# Methods", ALPHA, BRAVO)
    back = _back(project, tmp_path, lambda xml: xml.replace("window", "period", 1))
    once = iter([save(path)])
    first(merge, "plan_import", lambda: next(once, lambda: None)(), monkeypatch)
    capsys.readouterr()
    assert main(["import", str(back), str(project), "--json"]) == 2
    printed = capsys.readouterr()
    assert printed.out == "" and f"{MAIN} changed while the command ran" in printed.err


def test_an_import_that_cannot_be_made_prints_no_object(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    capsys.readouterr()
    assert main(["import", str(tmp_path / "none.docx"), str(project), "--json"]) == 2
    printed = capsys.readouterr()
    assert printed.out == "" and "does not exist" in printed.err


def test_a_document_no_build_made_is_refused_as_data(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    import zipfile

    plain = tmp_path / "stranger.docx"
    with zipfile.ZipFile(plain, "w") as archive:
        archive.writestr("word/document.xml", "<w:document/>")
    status, said = _said(capsys, plain, project)
    assert status == 1 and said["refused"]["code"] == "no-record" and not said["refused"]["force"]


def test_each_kind_it_can_say_is_in_the_schema() -> None:
    from manuscript_guard import import_told
    from manuscript_guard.contracts._schema import load_schema

    said = load_schema("import")["properties"]
    refused = next(one for one in said["refused"]["oneOf"] if one.get("type") == "object")
    assert tuple(refused["properties"]["code"]["enum"]) == import_told.REFUSALS
    kinds = said["left"]["items"]["properties"]["kind"]
    assert tuple(kinds["enum"]) == import_told.LEFT
    # A front end shows its own words for each, and learns here what each is.
    for kind in (*import_told.LEFT,):
        assert re.search(rf"\b{kind}[.:]", kinds["description"]), kind
