"""`submit --made` (`pack_told.py`): which pack stands in `build/submission`, whether it was
finished, passed the checks and is of the paper as it is, and what became of its files.

A page that shows the pack went by its own last run, and said "done" of a pack that had been
deleted since, or made again at a terminal without its checks (2027-01-01). Every look of the suite
is held to its schema by tests/held_json.py."""

from __future__ import annotations

import argparse
import json
import os
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml
from build_runs import PROFILE
from test_pack_stale import _given, _pack, _word_changed, _word_file

from manuscript_guard import cli, pack_told, submit_told
from manuscript_guard.build import SubmissionError
from manuscript_guard.cli import main
from manuscript_guard.contracts._schema import load_schema

pandoc = pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not installed")

Look = Callable[[], dict[str, Any]]


@pytest.fixture
def look(project: Path, capsys: pytest.CaptureFixture[str]) -> Look:
    """`submit --made --json`, which ends with 0 and leaves every file as it was."""

    def run() -> dict[str, Any]:
        before = _files_of(project)
        capsys.readouterr()
        assert main(["submit", str(project), "--made", "--json"]) == 0
        out, err = capsys.readouterr()
        assert err == "" and _files_of(project) == before
        return json.loads(out)

    return run


def _files_of(root: Path) -> dict[str, bytes]:
    return {path.relative_to(root).as_posix(): path.read_bytes()
            for path in root.rglob("*") if path.is_file()}  # fmt: skip


def _folder(root: Path) -> Path:
    return root / "build" / "submission"


def _list_of(root: Path, change: Callable[[dict[str, Any]], None]) -> None:
    path = _folder(root) / "MANIFEST.yaml"
    held = yaml.safe_load(path.read_text(encoding="utf-8"))
    change(held)
    path.write_text(yaml.safe_dump(held, sort_keys=False, allow_unicode=True), encoding="utf-8")


def _said(root: Path, capsys: pytest.CaptureFixture[str]) -> str:
    capsys.readouterr()
    assert main(["submit", str(root), "--made"]) == 0
    return capsys.readouterr().out


def test_where_there_is_no_pack_it_says_so(project: Path, look: Look, capsys) -> None:
    shutil.rmtree(project / "build", ignore_errors=True)
    said = look()
    assert said["state"] == "none" and said["pack"] is None and said["unlisted"] == []
    assert said["folder"] == str(_folder(project))
    _folder(project).mkdir(parents=True)
    assert look()["state"] == "none"
    assert "There is no submission pack" in _said(project, capsys)


@pandoc
def test_a_pack_just_made_is_the_one_submit_said(project: Path, look: Look, capsys) -> None:
    capsys.readouterr()
    assert main(["submit", str(project), "--offline", "--json"]) == 0
    made = json.loads(capsys.readouterr().out)["pack"]
    said = look()
    pack = said["pack"]
    assert said["state"] == "made" and said["folder"] == made["folder"]
    assert (pack["version"], pack["changed"], pack["not_compared"]) == ("current", [], [])
    assert pack["checked"] is True and pack["this_submission"] and said["unlisted"] == []
    assert {one.pop("since") for one in pack["files"]} == {"as-made"}
    assert pack["files"] == made["files"]
    assert pack["journal"] == "demo-journal" and len(pack["made_on"]) == 10
    printed = _said(project, capsys)
    assert "Nothing of the paper has changed since." in printed and "--skip-checks" not in printed
    assert "makes it again" not in printed


def test_a_pack_of_an_earlier_version_names_what_changed(
    project: Path, look: Look, capsys
) -> None:
    _pack(project)
    assert look()["pack"]["version"] == "current"
    _word_changed(project)
    said = look()
    assert said["pack"]["version"] == "earlier"
    assert said["pack"]["changed"] == ["the manuscript's text"]
    assert [one["code"] for one in said["findings"]] == ["pack-stale"]
    assert said["pack"]["again"]["values"] == {}
    # What became of the pack's own files is another thing: none of them changed.
    assert {one["since"] for one in said["pack"]["files"]} == {"as-made"}
    printed = _said(project, capsys)
    assert "what has changed since is the manuscript's text." in printed
    assert "`manuscript-guard submit` makes it again" in printed


def test_a_pack_made_without_its_checks_is_not_one_to_send(
    project: Path, look: Look, capsys
) -> None:
    _pack(project, checked=False)
    assert look()["pack"]["checked"] is False
    assert "it is not one to send" in _said(project, capsys)
    _list_of(project, lambda held: held.pop("checks"))
    assert look()["pack"]["checked"] is None
    assert "does not say whether its checks passed" in _said(project, capsys)


def test_what_became_of_its_files_is_said_of_each(project: Path, look: Look, capsys) -> None:
    _pack(project)
    folder = _folder(project)
    (folder / "manuscript.docx").write_bytes(b"PK\x03\x04 saved by Word")
    (folder / "title-page.md").unlink()
    (folder / "figures" / "notes.txt").write_text("mine", encoding="utf-8")
    # Word's own file beside a document it has open, and what a system keeps in every folder.
    (folder / "~$nuscript.docx").write_bytes(b"x")
    (folder / "Thumbs.db").write_bytes(b"x")
    said = look()
    since = {one["name"]: one["since"] for one in said["pack"]["files"]}
    assert since.pop("manuscript.docx") == "changed" and since.pop("title-page.md") == "missing"
    assert set(since.values()) == {"as-made"} and said["unlisted"] == ["figures/notes.txt"]
    # The paper has not changed for it.
    assert said["pack"]["version"] == "current"
    printed = _said(project, capsys)
    assert "  manuscript.docx (changed since the pack was made)\n" in printed
    assert "  title-page.md (gone)\n" in printed
    assert "  figures/notes.txt (not put there by `submit`)\n" in printed


def test_a_file_another_program_holds_is_not_called_changed(
    project: Path, look: Look, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Word keeps a document to itself while it is open: the look says so, and does not stop."""
    _pack(project)
    real = pack_told.sha256_of

    def held_open(path: Path) -> str:
        if path.name == "manuscript.docx":
            raise PermissionError(13, "in use", str(path))
        return real(path)

    monkeypatch.setattr(pack_told, "sha256_of", held_open)
    since = {one["name"]: one["since"] for one in look()["pack"]["files"]}
    assert since.pop("manuscript.docx") == "unreadable" and set(since.values()) == {"as-made"}
    assert "another program may have it open" in _said(project, capsys)


def test_files_and_no_list_of_them_are_a_part_of_a_pack(project: Path, look: Look) -> None:
    _pack(project)
    (_folder(project) / "MANIFEST.yaml").unlink()
    said = look()
    assert said["state"] == "part" and said["pack"] is None and said["findings"] == []
    assert {"manuscript.docx", "title-page.md"} <= set(said["unlisted"])


@pytest.mark.skipif(os.name == "nt", reason="Windows takes no read-only file away")
def test_a_read_only_document_in_the_pack_is_not_one_that_is_open(project: Path) -> None:
    """One given to be packed keeps its mode, and was nobody's to close."""
    _pack(project)
    (_folder(project) / "manuscript.docx").chmod(0o444)
    _pack(project)


def _submit(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, dict[str, Any], str]:
    capsys.readouterr()
    code = main(["submit", str(root), "--offline", "--json"])
    out, err = capsys.readouterr()
    return code, json.loads(out), err


@pandoc
def test_a_box_that_no_build_writes_again_stops_the_pack_while_it_is_old(
    project: Path, look: Look, capsys
) -> None:
    """Its staleness is set aside as each box's is, and the pack takes each box that is there. What
    the build takes away is what its record names, which a cache that was cleared has lost (round 1
    of #1394)."""
    from test_journal_boxes import HIGHLIGHTS, _asks

    from manuscript_guard.build.document import SOURCE_STAMP

    _asks(project, boxes=[{**HIGHLIGHTS, "required": False, "file": "separate"}])
    (project / "build").mkdir(exist_ok=True)
    box = _word_file(project / "build" / "highlights.docx", None)
    record = box.with_name(box.name + SOURCE_STAMP)
    record.write_text("0" * 64 + "\n", encoding="utf-8")
    code, said, err = _submit(project, capsys)
    assert code == 1 and said["pack"] is None, err
    assert said["error"]["code"] == "checks-failing"
    assert "highlights.docx was built from a different manuscript" in err
    # Where the person has it packed all the same, the pack says that its checks did not pass.
    capsys.readouterr()
    assert main(["submit", str(project), "--offline", "--skip-checks"]) == 0
    assert "SKIPPED" in (_folder(project) / "MANIFEST.yaml").read_text(encoding="utf-8")
    pack = look()["pack"]
    assert (pack["version"], pack["changed"], pack["checked"]) == (
        "earlier", ["what highlights.docx was built from"], False)  # fmt: skip
    for one in (box, record):
        one.unlink()
    code, said, err = _submit(project, capsys)
    assert code == 0, err


@pandoc
def test_a_pack_stopped_half_way_is_a_part_of_one(
    project: Path, look: Look, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The earlier pack is gone by then, and neither `submit` nor its folder said so."""
    from manuscript_guard.build import submission

    def no_title_page(_project: object) -> str:
        raise SubmissionError("authors.yaml names no corresponding author")

    monkeypatch.setattr(submission, "title_page", no_title_page)
    code, said, err = _submit(project, capsys)
    assert code == 2 and said["pack"] is None
    # There was none before: nothing was taken away.
    assert said["emptied"] is False and submit_told.EMPTIED not in err
    assert look()["state"] == "part"

    monkeypatch.undo()
    assert _submit(project, capsys)[0] == 0 and look()["state"] == "made"
    monkeypatch.setattr(submission, "title_page", no_title_page)
    code, said, err = _submit(project, capsys)
    assert code == 2 and said["emptied"] is True and said["earlier_pack"] is None
    assert f"{submit_told.EMPTIED} build/submission is a part of one." in err
    there = look()
    assert there["state"] == "part" and there["pack"] is None and there["findings"] == []
    assert there["unlisted"] == ["manuscript.docx"]
    assert "a pack that was not finished" in _said(project, capsys)


def test_files_without_their_list_are_no_pack_of_an_earlier_run(project: Path) -> None:
    from manuscript_guard.cli_build import _earlier_pack
    from manuscript_guard.contracts import load_project

    folder = project / "build" / "submission"
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    (folder / "title-page.md").write_text("# A paper\n", encoding="utf-8")
    assert _earlier_pack(load_project(project)[0]) == ""
    (folder / "MANIFEST.yaml").write_text("files: []\n", encoding="utf-8")
    assert "holds the pack of an earlier run" in _earlier_pack(load_project(project)[0])


@pandoc
def test_a_document_of_the_pack_open_in_word_leaves_the_pack_whole(
    project: Path, look: Look, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Windows takes no file away that Word has open, and stopped with the others gone."""
    from manuscript_guard.build import document

    assert _submit(project, capsys)[0] == 0
    before = _files_of(_folder(project))
    real = Path.open

    def held_open(path: Path, mode: str = "r", *args: Any, **more: Any) -> Any:
        if path == _folder(project) / "manuscript.docx" and "+" in mode:
            raise PermissionError(13, "in use", str(path))
        return real(path, mode, *args, **more)

    monkeypatch.setattr(document.Path, "open", held_open)
    code, said, err = _submit(project, capsys)
    monkeypatch.undo()
    assert code == 2 and said["error"]["code"] == "held-open" and said["pack"] is None
    assert said["emptied"] is False and submit_told.EMPTIED not in err
    assert said["earlier_pack"] == str(_folder(project))
    assert _files_of(_folder(project)) == before and look()["state"] == "made"


@pandoc
def test_a_folder_that_cannot_be_emptied_is_a_part_of_a_pack(
    project: Path, look: Look, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    from manuscript_guard.build import submission

    assert _submit(project, capsys)[0] == 0

    def stopped(folder: Path) -> None:
        (folder / "title-page.md").unlink()
        raise PermissionError(13, "in use", str(folder / "figures"))

    monkeypatch.setattr(submission.shutil, "rmtree", stopped)
    capsys.readouterr()
    with pytest.raises(PermissionError):
        cli.cmd_submit(cli.build_parser().parse_args(
            ["submit", str(project), "--offline", "--json"]))  # fmt: skip
    out, err = capsys.readouterr()
    said = json.loads(out)
    assert said["emptied"] is True and said["error"]["code"] == "unexpected"
    assert said["earlier_pack"] is None and submit_told.EMPTIED in err
    there = look()
    assert there["state"] == "part" and "manuscript.docx" in there["unlisted"]


@pandoc
def test_a_pack_stopped_before_the_folder_is_touched_leaves_the_earlier_one(
    project: Path, look: Look, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    from manuscript_guard.build import submission

    assert _submit(project, capsys)[0] == 0

    def no_abstract(_project: object) -> None:
        raise SubmissionError("pandoc stopped")

    monkeypatch.setattr(submission, "abstract_text", no_abstract)
    code, said, err = _submit(project, capsys)
    assert code == 2 and said["emptied"] is False and submit_told.EMPTIED not in err
    assert said["earlier_pack"] == str(_folder(project))
    assert look()["state"] == "made"


@pytest.mark.parametrize(
    "held",
    [
        "files: [unclosed\n",
        "- a list\n",
        "title: no files\n",
        "files: []\n",
        "files: [manuscript.docx]\n",
        "files: [{file: manuscript.docx}]\n",
        "files: [{sha256: abc}]\n",
        "files: [{file: ../../paper.yaml, sha256: abc}]\n",
        "files: [{file: /etc/passwd, sha256: abc}]\n",
        'files: [{file: "a\\0b", sha256: abc}]\n',
    ],
)
def test_a_list_submit_did_not_write_says_nothing_of_the_pack(
    project: Path, look: Look, capsys, held: str
) -> None:
    """A file named outside the folder is not read, nor given to a program to open."""
    _pack(project)
    (_folder(project) / "MANIFEST.yaml").write_text(held, encoding="utf-8")
    said = look()
    assert said["state"] == "unread" and said["pack"] is None and said["findings"] == []
    assert "manuscript.docx" in said["unlisted"] and "MANIFEST.yaml" not in said["unlisted"]
    assert "cannot be read" in _said(project, capsys)


def test_a_pack_whose_list_says_less_is_not_called_current(
    project: Path, look: Look, capsys
) -> None:
    """One made before the list gave what the pack is of, and before it gave what each file is."""
    _pack(project)

    def older(held: dict[str, Any]) -> None:
        for name in ("text_sha256", "values_sha256", "references_sha256",
                     "alternative_texts_sha256", "front_sha256", "pictures"):  # fmt: skip
            held.pop(name)
        for one in held["files"]:
            one.pop("kind")

    _list_of(project, older)
    pack = look()["pack"]
    assert pack["version"] == "unknown" and pack["changed"] == []
    # The text's own digest is older than the others, and is held to.
    assert pack["not_compared"] == [
        "the values it prints", "the works it cites, as references.bib has them",
        "the figures' alternative texts",
        "the title page, the CRediT statement or the declarations",
        "the pictures its documents hold"]  # fmt: skip
    assert {one["kind"] for one in pack["files"]} == {None, "manifest"}
    assert "Nothing says whether the paper has changed since, in the values" in _said(
        project, capsys)  # fmt: skip
    _word_changed(project)
    assert look()["pack"]["version"] == "earlier"


def test_nothing_is_said_of_the_files_of_a_list_that_names_none(project: Path) -> None:
    from manuscript_guard.contracts import load_project
    from manuscript_guard.gates.pack import held_to

    assert "the files it holds" in held_to(load_project(project)[0], {}).untold


def test_what_cannot_be_read_now_is_not_called_unchanged(project: Path, look: Look) -> None:
    _pack(project)
    fragment = next((project / "results").glob("*.json"))
    fragment.write_text("{", encoding="utf-8")
    pack = look()["pack"]
    assert pack["version"] != "current"
    assert "the values it prints" in [*pack["not_compared"], *pack["changed"]]


def test_the_pack_the_journal_has_is_said_to_be_of_a_submission_before(
    project: Path, look: Look, capsys
) -> None:
    _pack(project)
    assert look()["pack"]["this_submission"] is True
    assert main(["respond", str(project), "--open"]) == 0
    _word_changed(project)
    said = look()
    assert said["pack"]["this_submission"] is False
    assert [one["severity"] for one in said["findings"] if one["code"] == "pack-stale"] == ["info"]
    assert "for a submission before this one" in _said(project, capsys)


def test_the_journal_it_was_made_for_is_named(project: Path, look: Look, capsys) -> None:
    _pack(project)
    _list_of(project, lambda held: held.update(journal="another-journal"))
    pack = look()["pack"]
    assert pack["journal"] == "another-journal" and pack["changed"] == ["the target journal"]
    _list_of(project, lambda held: held.update(journal="(none chosen)"))
    assert look()["pack"]["journal"] is None
    assert "for no journal" in _said(project, capsys)


def test_how_it_is_made_again_is_how_it_was_made(project: Path, look: Look) -> None:
    source = project / "build" / "main.tex"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text("x", encoding="utf-8")
    _pack(project, extra=[(source, "latex/main.tex")])
    assert look()["pack"]["again"]["values"] == {"latex": True}
    # A co-author's document that was given, built from an earlier text: `submit` alone makes
    # another.
    _list_of(project, lambda held: held.update(built_from_sha256="0" * 64))
    again = look()["pack"]["again"]
    assert again["values"] is None and "`manuscript-guard import`" in again["says"]


def test_a_document_that_was_given_is_not_taken_for_one_that_was_built(
    project: Path, look: Look, tmp_path: Path
) -> None:
    """Nobody knows what a document with no record of its source is of, and a plain `submit` puts
    another in its place, without what was written in it (round 1 of #1394)."""
    from manuscript_guard.contracts import load_project
    from manuscript_guard.gates.review import document_digest

    _given(project, _word_file(tmp_path / "typed.docx", None))
    pack = look()["pack"]
    assert (pack["version"], pack["changed"]) == ("unknown", [])
    assert pack["not_compared"] == ["what typed.docx was built from"]
    assert pack["again"]["values"] is None and "--document" in pack["again"]["says"]
    _word_changed(project)
    # To pack it again would call it a pack of the paper as it is now, and it is not.
    pack = look()["pack"]
    assert pack["version"] == "earlier" and pack["again"]["values"] is None
    assert "--document" not in pack["again"]["says"]
    assert "into the manuscript" in pack["again"]["says"]
    (finding,) = look()["findings"]
    assert finding["hint"] == pack["again"]["says"]
    # One that says so, with a co-author's edits in it.
    stamp = document_digest(load_project(project)[0])
    _given(project, _word_file(tmp_path / "edited.docx", stamp))
    pack = look()["pack"]
    assert (pack["version"], pack["not_compared"]) == ("current", [])
    assert pack["again"]["values"] is None and "--document" in pack["again"]["says"]


def _stamp(root: Path, **options: bool) -> str:
    from manuscript_guard.contracts import load_project
    from manuscript_guard.gates.review import document_digest

    return document_digest(load_project(root)[0], **options)


SUPPLEMENT = "what supplementary.docx was built from"


@pandoc
def test_an_old_supplement_beside_a_document_that_was_given_is_named(
    project: Path, look: Look, tmp_path: Path, capsys
) -> None:
    """Both were built and copied out, the supplement was written on and both built again, and the
    manuscript alone was copied out anew. The pack held the old supplement and was called current
    (the full review of #1394)."""
    build = ["build", str(project), "--offline"]
    final, text = tmp_path / "final", project / "manuscript" / "supplementary" / "S2_controls.md"
    final.mkdir()
    assert main(build) == 0
    shutil.copy2(project / "build" / "supplementary.docx", final)
    text.write_bytes(text.read_bytes() + b"\nA sentence that was added later.\n")
    assert main(build) == 0
    document = Path(shutil.copy2(project / "build" / "manuscript.docx", final))
    _given(project, document)
    pack = look()["pack"]
    assert (pack["version"], pack["changed"], pack["not_compared"]) == ("earlier", [SUPPLEMENT], [])
    assert SUPPLEMENT in _said(project, capsys)
    (finding,) = look()["findings"]
    assert finding["code"] == "pack-stale" and finding["hint"] == pack["again"]["says"]
    # What it says to do is what makes the pack one of the paper as it is.
    assert pack["again"]["values"] is None
    assert "supplementary.docx" in pack["again"]["says"]
    assert "`manuscript-guard submit --document`" in pack["again"]["says"]
    shutil.copy2(project / "build" / "supplementary.docx", final)
    _given(project, document)
    pack = look()["pack"]
    assert (pack["version"], pack["changed"], pack["not_compared"]) == ("current", [], [])
    assert look()["findings"] == []


@pytest.mark.parametrize(("stamp", "version", "changed", "untold"), [
    (_stamp, "current", [], []),
    (lambda _root: "0" * 64, "earlier", [SUPPLEMENT], []),
    (lambda _root: None, "unknown", [], [SUPPLEMENT]),
    # As each one built before the values a person attests were in it.
    (lambda root: _stamp(root, attested=False), "current", [], [])])  # fmt: skip
def test_a_supplement_packed_with_a_document_is_held_to_what_it_was_built_from(
    project: Path, look: Look, tmp_path: Path, stamp, version: str, changed: list[str],
    untold: list[str],
) -> None:  # fmt: skip
    assert _stamp(project) != _stamp(project, attested=False)
    _word_file(tmp_path / "supplementary.docx", stamp(project))
    _given(project, _word_file(tmp_path / "edited.docx", _stamp(project)))
    pack = look()["pack"]
    assert (pack["version"], pack["changed"], pack["not_compared"]) == (version, changed, untold)
    assert "`manuscript-guard submit --document`" in pack["again"]["says"]
    # Where the paper has changed since, putting another supplement beside the document is not
    # enough, and it is not what is said.
    _word_changed(project)
    pack = look()["pack"]
    assert pack["version"] == "earlier" and "the manuscript's text" in pack["changed"]
    assert "--document" not in pack["again"]["says"]


@pytest.mark.parametrize("attested", [True, False])
def test_each_document_is_of_its_own_text(
    project: Path, look: Look, tmp_path: Path, attested: bool
) -> None:
    """The document given is of the text before, and the supplement beside it of the text there is:
    the text put back makes the first one right and the second one wrong."""
    main_text = project / "manuscript" / "main.md"
    before, stamp = main_text.read_bytes(), _stamp(project)
    edited = _word_file(tmp_path / "edited.docx", stamp)
    _word_changed(project)
    _word_file(tmp_path / "supplementary.docx", _stamp(project, attested=attested))
    _given(project, edited)
    assert look()["pack"]["changed"] == ["what edited.docx was built from"]
    main_text.write_bytes(before)
    assert look()["pack"]["changed"] == [SUPPLEMENT]
    # Both of the text before: both are named, and with the text put back neither is.
    _word_changed(project)
    _word_file(tmp_path / "supplementary.docx", stamp)
    _given(project, edited)
    pack = look()["pack"]
    assert pack["changed"] == ["what edited.docx was built from", SUPPLEMENT]
    assert "into the manuscript" in pack["again"]["says"]
    main_text.write_bytes(before)
    pack = look()["pack"]
    assert pack["changed"] == [] and "--document" in pack["again"]["says"]


def test_a_box_no_build_wrote_again_is_to_be_moved_out(project: Path, look: Look) -> None:
    """In a pack whose document was built, with no document of anybody's to put it beside."""
    from test_journal_boxes import HIGHLIGHTS, _asks

    from manuscript_guard.build.document import SOURCE_STAMP

    _asks(project, boxes=[{**HIGHLIGHTS, "required": False, "file": "separate"}])
    (project / "build").mkdir(exist_ok=True)
    box = _word_file(project / "build" / "highlights.docx", None)
    box.with_name(box.name + SOURCE_STAMP).write_text("0" * 64, encoding="utf-8")
    _pack(project)
    again = look()["pack"]["again"]
    assert again["values"] is None and "out of the build folder" in again["says"]


def test_a_pdf_made_as_the_pack_is_needs_no_record(project: Path, look: Look) -> None:
    """LaTeX's compile makes it, and a PDF has no place for one."""
    supplement = project / "build" / "supplementary.pdf"
    supplement.parent.mkdir(exist_ok=True)
    supplement.write_bytes(b"%PDF-1.7")
    _pack(project, supplements=[supplement])
    assert (look()["pack"]["version"], look()["pack"]["not_compared"]) == ("current", [])


@pytest.mark.parametrize(("record", "version"), [
    (_stamp, "current"), (lambda _root: "0" * 64, "earlier"), (lambda _root: "", "unknown"),
    (None, "unknown")])  # fmt: skip
def test_a_box_is_held_to_the_record_beside_it(
    project: Path, look: Look, tmp_path: Path, record, version: str
) -> None:
    """A box's document says nothing of its source itself: the build writes it in a file beside."""
    from test_journal_boxes import HIGHLIGHTS, _asks

    from manuscript_guard.build.document import SOURCE_STAMP

    _asks(project, boxes=[{**HIGHLIGHTS, "required": False, "file": "separate"}])
    _word_file(tmp_path / "supplementary.docx", _stamp(project))
    box = _word_file(tmp_path / "highlights.docx", None)
    if record is not None:
        said = f"{record(project)}  {box.name}\n" if record(project) else ""
        box.with_name(box.name + SOURCE_STAMP).write_text(said, encoding="utf-8")
    _given(project, _word_file(tmp_path / "edited.docx", _stamp(project)))
    pack = look()["pack"]
    assert pack["version"] == version
    named = ["what highlights.docx was built from"]
    assert pack["changed"] == (named if version == "earlier" else [])
    assert pack["not_compared"] == (named if version == "unknown" else [])


def test_what_is_said_of_an_old_box_makes_the_pack_current_once_it_is_done(
    project: Path, look: Look, tmp_path: Path
) -> None:
    """The record beside a box tells what it was built from. A new box beside the old record was
    taken for the old one, each time the pack was made again as it was said (round 2 of #1394)."""
    from test_journal_boxes import HIGHLIGHTS, _asks

    from manuscript_guard.build.document import SOURCE_STAMP

    _asks(project, boxes=[{**HIGHLIGHTS, "required": False, "file": "separate"}])
    _word_file(tmp_path / "supplementary.docx", _stamp(project))
    box = _word_file(tmp_path / "highlights.docx", None)
    record = box.with_name(box.name + SOURCE_STAMP)
    record.write_text(f"{'0' * 64}  {box.name}\n", encoding="utf-8")
    _given(project, _word_file(tmp_path / "edited.docx", _stamp(project)))
    said = look()["pack"]["again"]["says"]
    made = {box: None, record: f"{_stamp(project)}  {box.name}\n"}
    for file, text in made.items():  # what `build` makes, as far as it is named
        if file.name in said and text is not None:
            file.write_text(text, encoding="utf-8")
    _given(project, tmp_path / "edited.docx")
    assert look()["pack"]["version"] == "current", said


def test_a_list_that_does_not_say_whether_its_document_was_given_is_not_called_current(
    project: Path, look: Look, tmp_path: Path
) -> None:
    """As each pack of 0.2.583 and before."""
    _pack(project)
    _list_of(project, lambda held: held.pop("document"))
    pack = look()["pack"]
    assert pack["version"] == "unknown" and pack["again"]["values"] == {}
    assert pack["not_compared"] == ["what manuscript.docx was built from"]
    # Its name can tell: no build writes this one.
    _given(project, _word_file(tmp_path / "typed.docx", None))
    _list_of(project, lambda held: held.pop("document"))
    assert look()["pack"]["again"]["values"] is None


def test_that_the_journal_does_not_take_the_document_is_said_of_a_pack_alone(
    project: Path, look: Look
) -> None:
    """G4 foresees the document where there is no pack: a look says nothing of one to come."""
    profile = project / PROFILE
    held = yaml.safe_load(profile.read_text(encoding="utf-8"))
    held["submission"] = {"main_document": ["pdf"]}
    profile.write_text(yaml.safe_dump(held, sort_keys=False, allow_unicode=True), encoding="utf-8")
    shutil.rmtree(project / "build", ignore_errors=True)
    assert look()["findings"] == []
    _pack(project)
    assert "main-document-format" in [one["code"] for one in look()["findings"]]
    # Nor of the one a pack for this journal would hold, where the one there is for another.
    _list_of(project, lambda held: held.update(journal="another-journal"))
    assert [one["code"] for one in look()["findings"]] == ["pack-stale"]


def _submit_s_options() -> set[str]:
    """The arguments of `submit`, as the command line takes them."""
    parser = cli.build_parser()
    (sub,) = (one for one in parser._actions if isinstance(one, argparse._SubParsersAction))
    return {one.dest for one in sub.choices["submit"]._actions} - {"help", "path", "json", "made"}


def test_an_option_that_makes_a_pack_does_not_go_with_it(project: Path, capsys) -> None:
    assert set(pack_told._TO_MAKE_ONE) == _submit_s_options()
    for option in ("--offline", "--latex", "--skip-checks", "--highlight", "--csl x.csl",
                   "--document x.docx"):  # fmt: skip
        capsys.readouterr()
        assert main(["submit", str(project), "--made", "--json", *option.split()]) == 2
        out, err = capsys.readouterr()
        assert out == "" and f"it goes without {option.split()[0]}" in err


def test_nothing_is_said_of_somebody_else_s_paper(tmp_path: Path, capsys) -> None:
    from manuscript_guard import confidential

    (tmp_path / confidential.MARK).write_text("", encoding="utf-8")
    assert main(["submit", str(tmp_path), "--made", "--json"]) == 2
    assert capsys.readouterr().out == ""


def test_the_fixed_lists_are_the_engine_s_and_each_is_described() -> None:
    schema = load_schema("submit-made")
    file, pack = (schema["$defs"][one]["properties"] for one in ("file", "pack"))
    for listed, given in ((schema["properties"]["state"], pack_told.STATES),
                          (pack["version"], pack_told.VERSIONS),
                          (file["since"], pack_told.SINCE)):  # fmt: skip
        assert tuple(listed["enum"]) == given
        assert all(f"{one}: " in listed["description"] for one in given)
    assert tuple(file["kind"]["oneOf"][1]["enum"]) == submit_told.KINDS


def _of_another_text(document: Path) -> None:
    """The document says that it was built from another manuscript, as after a change to it."""
    from manuscript_guard.build.document import SOURCE_STAMP

    document.with_name(document.name + SOURCE_STAMP).write_text("0" * 64 + "\n", encoding="utf-8")


@pandoc
def test_a_change_to_the_paper_does_not_have_it_built_twice(
    project: Path, look: Look, capsys
) -> None:
    """`submit` writes the Word documents anew, and was stopped by those of the last build. One it
    does not write stops it as before: another program's, or the one it is given to pack."""
    assert main(["build", str(project), "--offline"]) == 0
    build = project / "build"
    other, unchecked = build / "x.docx", build / "manuscript.UNCHECKED.docx"
    for copy in (other, unchecked):
        shutil.copy2(build / "manuscript.docx", copy)
    of_ours = {"manuscript.docx", "supplementary.docx", unchecked.name}
    for name in (*of_ours, other.name):
        _of_another_text(build / name)
    assert set(_stale(project, capsys)) == {*of_ours, other.name}

    code, said, _err = _submit(project, capsys)
    assert code == 1 and said["error"]["code"] == "checks-failing"
    assert _named_stale(said) == [other.name]
    for path in build.glob(f"{other.name}*"):
        path.unlink()
    capsys.readouterr()
    assert main(["submit", str(project), "--offline", "--json", "--document",
                 str(build / "manuscript.docx")]) == 1  # fmt: skip
    assert set(_named_stale(json.loads(capsys.readouterr().out))) == of_ours

    code, said, err = _submit(project, capsys)
    assert code == 0 and said["pack"]["checked"] is True, err
    assert _named_stale(said) == [] and not unchecked.exists()
    assert look()["pack"]["version"] == "current" and _stale(project, capsys) == {}


def _named_stale(said: dict[str, Any]) -> list[str]:
    return [Path(one["path"]).name for one in said["findings"]
            if one["code"] == "document-stale"]  # fmt: skip


@pandoc
def test_a_supplement_taken_out_says_how_its_document_is_cleared(project: Path, capsys) -> None:
    """No build writes it again, and the finding said to build again."""
    assert main(["build", str(project), "--offline"]) == 0
    _word_changed(project)
    stale = _stale(project, capsys)
    assert "rebuild with" in stale["supplementary.docx"]
    shutil.rmtree(project / "manuscript" / "supplementary")
    stale = _stale(project, capsys)
    assert "no build writes supplementary.docx from the paper as it is" in (
        stale["supplementary.docx"])  # fmt: skip
    assert "rebuild with" in stale["manuscript.docx"]


def _stale(root: Path, capsys: pytest.CaptureFixture[str]) -> dict[str, str]:
    capsys.readouterr()
    main(["check", str(root), "--stage", "submission", "--json"])
    found = json.loads(capsys.readouterr().out)["findings"]
    return {Path(one["path"]).name: one["hint"] for one in found
            if one["code"] == "document-stale"}  # fmt: skip
