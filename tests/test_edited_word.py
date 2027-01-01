"""A Word file someone changed since it was built is never lost to a build (`build/kept.py`).

A sentence or a comment typed in `build/manuscript.docx` was gone at the next build, exit 0, with
no word of it, in every version to 0.2.574. The build now keeps the changed file under a name of
its own before it writes over it or takes it away, says so, and goes on (Basile, 2026-12-25). It
holds for each Word file a build writes, and for each command that writes one."""

from __future__ import annotations

import contextlib
import json
import re
import shutil
import zipfile
from collections.abc import Callable
from io import StringIO
from pathlib import Path

import build_runs
import pytest
import word_edits

from manuscript_guard.build import document, kept
from manuscript_guard.cli import main
from manuscript_guard.contracts.project import load_project
from manuscript_guard.digests import sha256_of

pytestmark = pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not installed")

FUNDING = "This work received no funding."
MORE = "This work received no external funding."
OFFLINE = ("--offline", "--skip-checks")


def run(*argv: str) -> tuple[int, str]:
    """A command's exit, and all it printed."""
    printed = StringIO()
    with contextlib.redirect_stdout(printed), contextlib.redirect_stderr(printed):
        code = main(list(argv))
    return code, printed.getvalue()


def build(project: Path, *options: str) -> str:
    code, said = run("build", str(project), *OFFLINE, *options)
    assert code == 0, said
    return said


def saved_in_word(path: Path, was: str = "", now: str = "") -> bytes:
    """`path` as Word saves it, every member of the archive written anew, with `was` changed to
    `now` in its text. What it then holds."""
    with zipfile.ZipFile(path) as archive:
        parts = [(name, archive.read(name)) for name in archive.namelist()]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as out:
        for name, data in parts:
            if name == "word/document.xml" and was:
                assert was.encode() in data, was
                data = data.replace(was.encode(), now.encode(), 1)
            info = zipfile.ZipInfo(name)
            info.compress_type, info.create_system = zipfile.ZIP_DEFLATED, 0
            out.writestr(info, data)
    return path.read_bytes()


def edited(path: Path) -> bytes:
    """`path` changed in Word, whatever it says: a word is added to its first run of text."""
    with zipfile.ZipFile(path) as archive:
        text = archive.read("word/document.xml").decode("utf-8")
    first = re.search(r"<w:t(?: [^>]*)?>[^<]+", text)
    assert first is not None
    return saved_in_word(path, first[0], f"{first[0]} EDITED")


def copies(folder: Path) -> list[Path]:
    return sorted(p for p in folder.rglob("*.docx") if kept.is_kept_copy(p.name))


def text_of(path: Path) -> str:
    with zipfile.ZipFile(path) as archive:
        return archive.read("word/document.xml").decode("utf-8")


def the_copy(folder: Path, stem: str, holds: bytes) -> Path:
    """The one copy in `folder`: named after `stem`, dated, and what was edited to the byte."""
    found = copies(folder)
    assert len(found) == 1, found
    assert re.fullmatch(re.escape(stem) + r"\.edited-\d{4}-\d\d-\d\d\.docx", found[0].name)
    assert found[0].read_bytes() == holds
    return found[0]


# ------------------------------------------------------------------------- the paper itself


def test_a_sentence_and_a_comment_typed_in_the_built_file_are_kept_and_said(
    project: Path, tmp_path: Path
) -> None:
    built = project / "build" / "manuscript.docx"
    assert "kept " not in build(project)
    commented = word_edits.comment_on(built, tmp_path / "c.docx", FUNDING, "Is that so?")
    shutil.copy(commented, built)
    holds = saved_in_word(built, FUNDING, MORE)
    said = build(project)
    copy = the_copy(built.parent, "manuscript", holds)
    assert MORE in text_of(copy) and "Is that so?" in zipfile.ZipFile(copy).read(
        "word/comments.xml").decode("utf-8")  # fmt: skip
    assert FUNDING in text_of(built) and MORE not in text_of(built)
    shown = f"build/{copy.name}"
    assert f"kept {shown}: build/manuscript.docx had changed since it was built" in said
    assert "Zotero" in said and f"`manuscript-guard import {shown}`" in said


def test_a_file_nobody_changed_makes_no_copy_however_often_it_is_built(project: Path) -> None:
    for _again in range(3):
        assert "kept " not in build(project)
    assert not copies(project)


def test_a_second_edit_of_a_day_has_a_name_of_its_own(project: Path) -> None:
    built = project / "build" / "manuscript.docx"
    held = []
    for now in ("One more word.", "Two more words.", "Three more words."):
        build(project)
        held.append(saved_in_word(built, FUNDING, now))
    build(project)
    found = copies(built.parent)
    assert {p.read_bytes() for p in found} == set(held) and len(found) == 3
    assert sorted(re.sub(r".*\d{4}-\d\d-\d\d", "", p.stem) for p in found) == ["", "-2", "-3"]


@pytest.mark.parametrize("word_saved_it", [True, False])
def test_a_file_whose_build_left_no_record_is_kept_unless_no_program_saved_it_since(
    project: Path, word_saved_it: bool
) -> None:
    """A file an older version built. Saved in Word it is kept, and the build says it cannot
    tell whether it changed; as the build wrote it, and no other program, it is not."""
    built = project / "build" / "manuscript.docx"
    build(project)
    shutil.rmtree(built.parent / ".cache")
    holds = saved_in_word(built) if word_saved_it else built.read_bytes()
    said = build(project)
    if word_saved_it:
        copy = the_copy(built.parent, "manuscript", holds)
        assert f"kept build/{copy.name}: nothing here says whether build/manuscript.docx" in said
        assert "had changed since" not in said
    else:
        assert "kept " not in said and not copies(project)
    # Once: the build that kept it wrote the record.
    assert "kept " not in build(project)


def test_a_build_stopped_while_it_wrote_says_that_it_cannot_tell(project: Path) -> None:
    """The file is neither what the last build wrote nor, for sure, what a person made of it."""
    build(project)
    built = project / "build" / "manuscript.docx"
    with kept.recorded(load_project(project)[0]) as record:
        for entry in record.values():
            entry["writing"] = True
    holds = saved_in_word(built)
    assert "nothing here says whether" in build(project)
    the_copy(built.parent, "manuscript", holds)


# ------------------------------------------------------------------- a build that stops


def _pandoc_fails(patch: pytest.MonkeyPatch) -> None:
    from manuscript_guard.build import pandoc_run

    ran = pandoc_run.run

    def fails(command: list[str], **named: object) -> object:
        if "--standalone" in command and str(command[command.index("-o") + 1]).endswith(".docx"):
            command = [command[0], "--no-such-option"]
        return ran(command, **named)

    patch.setattr(pandoc_run, "run", fails)


def test_a_build_that_fails_leaves_the_edited_file_and_one_copy_however_often_it_is_run(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built = project / "build" / "manuscript.docx"
    build(project)
    holds = saved_in_word(built, FUNDING, MORE)
    with monkeypatch.context() as patch:
        _pandoc_fails(patch)
        for _again in range(2):
            code, said = run("build", str(project), *OFFLINE)
            assert code == 2 and "pandoc failed" in said, said
            assert built.read_bytes() == holds
            the_copy(built.parent, "manuscript", holds)
    build(project)
    the_copy(built.parent, "manuscript", holds)


def test_a_build_that_fails_over_an_unchanged_file_keeps_nothing(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    build(project)
    with monkeypatch.context() as patch:
        _pandoc_fails(patch)
        assert run("build", str(project), *OFFLINE)[0] == 2
    assert "kept " not in build(project) and not copies(project)


def test_a_file_open_in_word_stops_the_build_and_leaves_no_copy(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built = project / "build" / "manuscript.docx"
    build(project)
    holds = edited(built)
    build_runs._held_open("manuscript.docx")(project, monkeypatch)
    code, said = run("build", str(project), *OFFLINE)
    assert code == 2 and "probably open in Word" in said
    assert built.read_bytes() == holds and not copies(project)


def test_a_box_open_in_word_stops_the_build_before_the_paper_is_touched(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    build_runs._box(project, monkeypatch)
    build(project)
    holds = {name: edited(project / "build" / name) for name in ("manuscript.docx",
                                                                 "highlights.docx")}  # fmt: skip
    build_runs._held_open("highlights.docx")(project, monkeypatch)
    code, said = run("build", str(project), *OFFLINE)
    assert code == 2 and "highlights.docx cannot be written: it is probably open in Word" in said
    assert {name: (project / "build" / name).read_bytes() for name in holds} == holds
    assert not copies(project)


def test_a_copy_that_cannot_be_made_stops_the_build_and_nothing_is_written_over(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built = project / "build" / "manuscript.docx"
    build(project)
    holds = saved_in_word(built, FUNDING, MORE)

    def full(source: object, target: object, *rest: object) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(kept.shutil, "copyfileobj", full)
    code, said = run("build", str(project), *OFFLINE, "--json")
    assert code == 2 and "build/manuscript.docx was changed" in said
    assert "No space left on device" in said and "nothing was written over it" in said
    assert built.read_bytes() == holds and not copies(project)
    assert json.loads(said[said.index("{\n"):])["error"]["code"] == "not-written"


def test_a_supplement_that_cannot_be_copied_stops_the_build_and_the_pack(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The paper is made by then. The supplement on disk is not this build's, and `submit` would
    have packed it: a failed supplement is said and passed over (round 1 of #1278)."""
    supplement = project / "build" / "supplementary.docx"
    build(project)
    holds = edited(supplement)

    def full(source: object, target: object, *rest: object) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(kept.shutil, "copyfileobj", full)
    code, said = run("build", str(project), *OFFLINE, "--json")
    told, _end = json.JSONDecoder().raw_decode(said[said.index("{\n"):])
    assert code == 2 and told["error"]["code"] == "not-written" and not told["sendable"]
    assert [one["kind"] for one in told["built"]] == ["manuscript"]
    code, said = run("submit", str(project), *OFFLINE)
    assert code == 2 and "build/supplementary.docx was changed" in said, said
    assert not (project / "build" / "submission").exists()
    assert supplement.read_bytes() == holds


def test_no_pack_is_made_where_the_supplement_does_not_build(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`submit --skip-checks` said that the supplement did not build, as where it is open in Word,
    and packed the one the build before made, of another text, with exit 0. With the checks it
    packs nothing either: that the file is of another text is set aside, since this is to write
    it again, and it is not written."""
    from manuscript_guard.build.document import SOURCE_STAMP

    build(project)
    supplement = project / "build" / "supplementary.docx"
    supplement.with_name(supplement.name + SOURCE_STAMP).write_text("0" * 64 + "\n", "utf-8")
    with monkeypatch.context() as held:
        build_runs._held_open(supplement.name)(project, held)
        code, said = run("submit", str(project), "--offline")
    assert code == 2 and "the supplement did not build" in said, said
    assert not (project / "build" / "submission").exists()
    was = supplement.read_bytes()
    build_runs.add(build_runs._supplement(project), "A sentence added since.")
    build_runs._held_open(supplement.name)(project, monkeypatch)
    code, said = run("submit", str(project), *OFFLINE)
    assert code == 2 and "the supplement did not build" in said, said
    assert "probably open in Word" in said and "The pack is not assembled." in said, said
    assert "an earlier run" not in said and "submission pack:" not in said, said
    assert not (project / "build" / "submission").exists() and supplement.read_bytes() == was


def test_an_earlier_pack_is_said_to_be_one_where_the_supplement_does_not_build(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It stays as it was, as it does wherever `submit` stops, and looks like the one asked for."""
    code, said = run("submit", str(project), *OFFLINE)
    assert code == 0, said
    pack = project / "build" / "submission"
    holds = {path: path.read_bytes() for path in pack.rglob("*") if path.is_file()}
    build_runs.add(build_runs._supplement(project), "A sentence added since.")
    build_runs._held_open("supplementary.docx")(project, monkeypatch)
    code, said = run("submit", str(project), *OFFLINE)
    assert code == 2 and "build/submission holds the pack of an earlier run" in said, said
    assert {path: path.read_bytes() for path in pack.rglob("*") if path.is_file()} == holds


def test_a_pack_of_a_document_given_takes_the_supplement_last_built(project: Path) -> None:
    """The limit in Known gaps: with `--document` nothing is built, and that the supplement in
    `build/` is of an older text is what the checks say, which were skipped."""
    build(project)
    supplement = project / "build" / "supplementary.docx"
    was = supplement.read_bytes()
    (project / "final").mkdir()
    given = Path(shutil.copy2(project / "build" / "manuscript.docx", project / "final"))
    build_runs.add(build_runs._supplement(project), "A sentence added since.")
    code, said = run("submit", str(project), *OFFLINE, "--document", str(given))
    pack = project / "build" / "submission"
    assert code == 0 and (pack / supplement.name).read_bytes() == was, said
    manifest = (pack / "MANIFEST.yaml").read_text(encoding="utf-8")
    assert "checks: SKIPPED" in manifest and "beside:\n- file: supplementary.docx" in manifest
    code, said = run("submit", str(project), "--offline", "--document", str(given))
    assert code == 1 and f"{supplement.name} was built from a different manuscript" in said, said


def test_no_preprint_is_staged_where_the_supplement_does_not_build(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The bundle for medRxiv was staged without its supplement, and with exit 0."""
    build_runs._held_open("supplementary.docx")(project, monkeypatch)
    code, said = run("deposit", str(project), "--target", "medrxiv", "--bundle", "preprint")
    assert code == 2 and "the supplement did not build" in said, said
    assert "probably open in Word" in said and not (project / "build" / "deposit").exists(), said


def test_a_save_made_while_the_boxes_are_built_stops_the_build_and_is_kept_by_the_next(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Outside Windows nothing holds a document that Word has open. The file was read again to be
    stamped, and recorded as the build's own with the old text and the edit in it: the paper was
    not the current one, though it said so, and the next build wrote over the edit and said nothing
    (rounds 1 and 2 of #1278)."""
    from manuscript_guard.build import apart

    build_runs._box(project, monkeypatch)
    build(project)
    built, was, held = project / "build" / "manuscript.docx", apart.write_boxes, []

    def slowly(*given: object, **named: object) -> list[Path]:
        if not held:
            held.append(saved_in_word(built, FUNDING, MORE))
        return was(*given, **named)

    monkeypatch.setattr(apart, "write_boxes", slowly)
    build_runs.add(build_runs.main_text(project), "A sentence added since.")
    out_of_date = "manuscript.docx was built from a different manuscript"
    assert out_of_date in run("check", str(project))[1]
    code, said = run("build", str(project), *OFFLINE)
    assert code == 2 and "build/manuscript.docx was saved by another program while" in said, said
    assert built.read_bytes() == held[0] and not copies(project)
    # It holds the old text: the build that stopped has not said it is of the present sources.
    assert out_of_date in run("check", str(project))[1]
    assert "build/manuscript.docx had changed since it was built" in build(project)
    the_copy(built.parent, "manuscript", held[0])
    assert MORE not in text_of(built)


def test_a_record_that_cannot_be_written_makes_no_copy_of_an_unchanged_paper(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A scanner or a sync client holds it. The paper as pandoc left it, not yet stamped, was
    compared with the record, and taken for one that someone had changed (round 2 of #1278)."""

    replace = kept.os.replace

    def held(source: Path, target: Path) -> None:
        if Path(target).name == kept.RECORD:
            raise PermissionError(13, "in use")
        replace(source, target)

    monkeypatch.setattr(kept.os, "replace", held)
    for _time in range(2):
        assert "kept " not in build(project)
    assert not copies(project)
    assert not (project / "build" / ".cache" / kept.RECORD).exists()


# ------------------------------------------------------- each Word file a build writes


def _box_gone(project: Path, patch: pytest.MonkeyPatch) -> None:
    text = build_runs.main_text(project).read_text(encoding="utf-8")
    start, end = text.index("# Highlights"), text.index("# Abstract")
    build_runs.main_text(project).write_text(text[:start] + text[end:], encoding="utf-8")


def _nothing(project: Path, patch: pytest.MonkeyPatch) -> None:
    pass


Prepare = Callable[[Path, pytest.MonkeyPatch], None]


@pytest.mark.parametrize(
    ("name", "options", "before", "between", "imports"),
    [
        ("supplementary.docx", (), _nothing, _nothing, True),
        ("supplementary.docx", (), _nothing, build_runs._supplement_misread, True),
        ("manuscript.UNCHECKED.docx", (), build_runs._unbound, build_runs._misread, True),
        ("highlights.docx", (), build_runs._box, _nothing, False),
        ("highlights.docx", (), build_runs._box, _box_gone, False),
        ("manuscript.annotated.docx", ("--annotated",), _nothing, _nothing, False),
    ],
    ids=["supplement", "supplement misread", "paper misread", "box", "box gone", "annotated"],
)  # fmt: skip
def test_each_word_file_a_build_writes_or_takes_away_is_kept_where_it_changed(
    project: Path, monkeypatch: pytest.MonkeyPatch, name: str, options: tuple[str, ...],
    before: Prepare, between: Prepare, imports: bool,
) -> None:  # fmt: skip
    before(project, monkeypatch)
    build(project, *options)
    assert "kept " not in build(project, *options), "an unchanged one is not kept"
    holds = edited(project / "build" / name)
    between(project, monkeypatch)
    _code, said = run("build", str(project), *OFFLINE, *options)
    copy = the_copy(project / "build", Path(name).stem, holds)
    assert f"kept build/{copy.name}: build/{name} had changed since it was built" in said
    # Where `import` reads the copy, the sentence says so; where it refuses it, it does not.
    code, reads = run("import", str(copy), str(project), "--force")
    assert (f"`manuscript-guard import build/{copy.name}" in said) is imports, said
    assert ("`import` does not read this one" in said) is not imports
    assert ("carries no record of the source" in reads) is not imports, reads


def test_an_unchecked_copy_edited_is_kept_when_a_checked_build_takes_its_place(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    text = build_runs.main_text(project).read_text(encoding="utf-8")
    build_runs._unbound(project, monkeypatch)
    build(project)
    unchecked = project / "build" / "manuscript.UNCHECKED.docx"
    holds = edited(unchecked)
    build_runs.main_text(project).write_text(text, encoding="utf-8")
    code, said = run("build", str(project), "--offline")
    assert code == 0 and "UNCHECKED.edited-" in said, said
    assert not unchecked.exists()
    the_copy(project / "build", "manuscript.UNCHECKED", holds)


def test_a_marked_up_copy_edited_is_kept_once_and_an_unchanged_one_is_not(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    build_runs._sent(project, monkeypatch)
    asked = ("--marked-up", "--since", "sent-manuscript.docx",
             "--since-supplement", "sent-supplementary.docx")  # fmt: skip
    build(project, *asked)
    assert "kept " not in build(project, *asked)
    folder = project / "build" / "marked-up"
    marked = next(p for p in sorted(folder.glob("*.docx")) if "manuscript" in p.name)
    holds = edited(marked)
    said = build(project, *asked)
    copy = the_copy(folder, marked.stem, holds)
    assert f"kept build/marked-up/{copy.name}: " in said
    assert "`import` does not read this one" in said
    # The copy says it is a marked-up copy as the file did, and is not taken for one to clear.
    assert "kept " not in build(project, *asked)
    the_copy(folder, marked.stem, holds)


@pytest.mark.parametrize("ours", [True, False], ids=["built before", "never built"])
def test_a_file_named_with_output_is_kept_where_it_is(
    project: Path, tmp_path: Path, ours: bool
) -> None:
    """In another folder, and one this project never built: the build cannot tell what is in it,
    and it is written over all the same."""
    folder = tmp_path / "to send"
    folder.mkdir()
    named = folder / "paper.docx"
    if ours:
        build(project, "-o", str(named))
        assert "kept " not in build(project, "-o", str(named))
        holds = edited(named)
    else:
        with zipfile.ZipFile(named, "w") as archive:
            archive.writestr("word/document.xml", "<w:document/>")
        holds = named.read_bytes()
    said = build(project, "-o", str(named))
    copy = the_copy(folder, "paper", holds)
    assert not copies(project), "nothing is kept in build/"
    assert f"kept {copy}: " in said
    if ours:
        assert f'`manuscript-guard import "{copy}"`' in said
    else:
        assert "nothing here says whether" in said and "`import` does not read this one" in said


def test_what_a_link_leads_to_is_kept_beside_the_link(project: Path, tmp_path: Path) -> None:
    """`build/manuscript.docx` linked into a shared folder, and edited there. A build writes
    through the link and then puts a file in its place, as it did before."""
    link = project / "build" / "manuscript.docx"
    build(project)
    shared = Path(shutil.move(link, tmp_path / "shared.docx"))
    try:
        link.symlink_to(shared)
    except OSError:
        pytest.skip("no right to make a link here")
    holds = edited(shared)
    said = build(project)
    the_copy(link.parent, "manuscript", holds)
    assert ": build/manuscript.docx had changed since it was built" in said
    assert "kept " not in build(project)


# --------------------------------------------------------- the other commands that write one


def test_submit_keeps_what_build_keeps(project: Path) -> None:
    """`submit` builds the same two files, and what it writes is on record for `build`."""
    build(project)
    holds = {name: edited(project / "build" / f"{name}.docx")
             for name in ("manuscript", "supplementary")}  # fmt: skip
    _code, said = run("submit", str(project), *OFFLINE)
    found = {p.name.split(".edited-")[0]: p.read_bytes() for p in copies(project / "build")}
    assert found == holds, said
    assert said.count("had changed since it was built") == 2
    assert "kept " not in build(project)


def test_the_pack_is_made_afresh_whatever_was_edited_in_it(project: Path) -> None:
    """The limit in Known gaps: `submit` empties `build/submission` before it fills it."""
    assert run("submit", str(project), *OFFLINE)[0] == 0
    packed = project / "build" / "submission" / "manuscript.docx"
    holds = edited(packed)
    _code, said = run("submit", str(project), *OFFLINE)
    assert packed.read_bytes() != holds and "kept " not in said
    assert copies(project) == []


def test_a_preprint_s_bundle_keeps_what_build_keeps(project: Path) -> None:
    from manuscript_guard.deposit.preprint import _word

    build(project)
    holds = edited(project / "build" / "manuscript.docx")
    with contextlib.redirect_stdout(StringIO()) as said:
        _word(load_project(project)[0])
    copy = the_copy(project / "build", "manuscript", holds)
    assert copy.name in said.getvalue()


def test_an_import_keeps_nothing_and_leaves_no_record(project: Path) -> None:
    """It builds in a folder of its own, to compare with."""
    build(project)
    record = project / "build" / ".cache" / kept.RECORD
    was = record.read_bytes()
    built = project / "build" / "manuscript.docx"
    saved_in_word(built, FUNDING, MORE)
    code, said = run("import", str(built), str(project))
    assert "would merge" in said, (code, said)
    assert record.read_bytes() == was and not copies(project)


# ------------------------------------------------------------ what the copy is good for


@pytest.mark.parametrize("name", ["manuscript.docx", "supplementary.docx"])
@pytest.mark.parametrize("source_changed", [False, True], ids=["", "source changed since"])
def test_the_copy_is_imported_against_the_text_it_was_made_on(
    project: Path, tmp_path: Path, name: str, source_changed: bool
) -> None:
    """The whole loop: built, edited and commented on, built again, and the copy imported. The
    edit is offered for the paragraph it was made in, where the source has changed elsewhere in
    between too, and the comment is filed."""
    source = build_runs.main_text(project)
    was, now = FUNDING, MORE
    if name.startswith("supplementary"):
        source = build_runs._supplement(project)
        was, now = "A sentence of the supplement.", "A clearer sentence of the supplement."
        build_runs.add(source, was)
    build(project)
    built = project / "build" / name
    commented = word_edits.comment_on(built, tmp_path / "c.docx", was, "Please check this.")
    shutil.copy(commented, built)
    saved_in_word(built, was, now)
    if source_changed:
        elsewhere = ("This analysis asks whether", "This analysis asks again whether")
        build_runs.change(build_runs.main_text(project), *elsewhere)
    said = build(project)
    copy, = copies(project / "build")
    # As the build says to: with `--force` where the text has changed since, and not elsewhere.
    asked = re.search(r"`manuscript-guard import (\S+)( --force)?`", said)
    assert asked is not None and project / asked[1] == copy
    assert (asked[2] is not None) is source_changed, said
    force = ("--force",) if source_changed else ()
    _code, said = run("import", str(copy), str(project), *force)
    assert "would merge into" in said and now.split()[-2] in said, said
    assert "Please check this." in said
    code, said = run("import", str(copy), str(project), "--apply", *force)
    assert now in source.read_text(encoding="utf-8"), (code, said)
    if source_changed:
        assert "asks again whether" in build_runs.main_text(project).read_text(encoding="utf-8")
    assert any("Please check this." in p.read_text(encoding="utf-8")
               for p in (project / "review" / "comments").rglob("*.yaml"))  # fmt: skip


def test_check_says_nothing_of_a_kept_copy_and_still_of_any_other_file(project: Path) -> None:
    build(project)
    edited(project / "build" / "manuscript.docx")
    build(project)
    copy, = copies(project / "build")
    code, said = run("check", str(project))
    assert copy.name not in said and "document-unstamped" not in said, said
    shutil.copy(copy, project / "build" / "final.docx")
    assert "final.docx carries no record" in run("check", str(project))[1]


@pytest.mark.parametrize(
    ("name", "is_one"),
    [
        ("manuscript.edited-2026-12-25.docx", True),
        ("manuscript.UNCHECKED.edited-2026-12-25-12.docx", True),
        ("my paper.edited-2026-12-25.DOCX", True),
        ("manuscript.edited.docx", False),
        ("manuscript.edited-2026-12-25.final.docx", False),
        ("manuscript-edited-2026-12-25.docx", False),
        (".edited-2026-12-25.docx", False),
        ("manuscript.edited-2026-12-25.pdf", False),
    ],
)
def test_a_kept_copy_is_known_by_its_whole_name(name: str, is_one: bool) -> None:
    assert kept.is_kept_copy(name) is is_one


@pytest.mark.parametrize("holds", [
    "", "{", "[]", "3", '{"build/a.docx": 3}', '{"build/a.docx": {}}',
    '{"build/a.docx": {"sha256": 3}}',
])  # fmt: skip
def test_a_record_that_cannot_be_read_says_nothing_and_is_written_anew(
    project: Path, holds: str
) -> None:
    loaded = load_project(project)[0]
    record = project / "build" / ".cache" / kept.RECORD
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text(holds, encoding="utf-8")
    document = project / "build" / "a.docx"
    document.write_bytes(b"whole")
    with kept.recorded(loaded) as read:
        assert read == {}
    kept.written(loaded, document)
    assert json.loads(record.read_text(encoding="utf-8")) == {
        "build/a.docx": {"sha256": sha256_of(document)}}  # fmt: skip


# ------------------------------------------------------------------- `build --json`


def test_json_lists_each_copy_with_the_file_and_whether_the_change_is_known(
    project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    build_runs._box(project, monkeypatch)
    build(project)
    folder = project / "build"
    edited(folder / "supplementary.docx")
    edited(folder / "highlights.docx")
    with kept.recorded(load_project(project)[0]) as record:
        del record["build/highlights.docx"]
    capsys.readouterr()
    assert main(["build", str(project), *OFFLINE, "--json"]) == 0
    printed = capsys.readouterr()
    said = json.loads(printed.out)["kept"]
    assert [(Path(one["file"]).name, one["known"], one["importable"], one["force"])
            for one in said] == [("highlights.docx", False, False, False),
                                 ("supplementary.docx", True, True, False)]  # fmt: skip
    for one in said:
        assert Path(one["copy"]).is_file() and Path(one["file"]).is_file()
        assert one["says"] in printed.err
    assert main(["build", str(project), *OFFLINE, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["kept"] == []


def test_the_record_is_of_the_file_as_the_build_left_it(project: Path) -> None:
    """Written after the last step that touches each file, so that the next build sees it is the
    same: the paper and its supplement stamped, the annotated copy's hovers put in."""
    build(project)
    build(project, "--annotated")
    with kept.recorded(load_project(project)[0]) as record:
        said = {key: entry["sha256"] for key, entry in record.items()}
    folder = project / "build"
    assert said == {f"build/{p.name}": sha256_of(p) for p in folder.glob("*.docx")}
    assert set(said) == {f"build/{name}" for name in ("manuscript.docx", "supplementary.docx",
                                                     document.ANNOTATED)}  # fmt: skip
