"""The paper's text is written only where it is still the text that was read.

`bind --apply`, `import --apply` and `setup --apply` read a file of the text, work, and write
it. An author who saves the file in between keeps what was saved: `bind` and `import` once
wrote at the places they had taken before, into the file as it then was, and a line was cut
in two; `setup` wrote its own copy over it.
"""

from __future__ import annotations

import os
import shutil
import stat
from collections.abc import Callable
from pathlib import Path

import pytest

from manuscript_guard.cli import main
from manuscript_guard.contracts import load_project
from manuscript_guard.text_files import TextChangedError, TextFiles, TextNotWrittenError

needs_pandoc = pytest.mark.skipif(shutil.which("pandoc") is None, reason="pandoc is not installed")
#: What the author saves while the command runs: a line above all that is written, so that
#: every place taken before it is off.
SAVED = "A line the author saved while the command ran.\n\n"


def save(path: Path) -> Callable[[], None]:
    """The author's save of `path`, with a line added under its header."""

    def now() -> None:
        head, mark, body = path.read_text(encoding="utf-8").partition("\n---\n")
        path.write_text(head + mark + "\n" + SAVED + body, encoding="utf-8")

    return now


def first(module, name: str, then: Callable[[], None], patch: pytest.MonkeyPatch) -> None:
    """`then`, each time `module.name` is called and before it runs."""
    real = getattr(module, name)

    def called(*given, **named):
        then()
        return real(*given, **named)

    patch.setattr(module, name, called)


def refused(project: Path, command: list[str], paths: list[Path], capsys) -> None:
    """`command` ends with 2 and names the file that changed; the text is what the author saved
    and nothing of the command's, and no file of its own is left."""
    assert main(command) == 2
    said = capsys.readouterr()
    assert "manuscript/main.md changed while the command ran" in said.err.replace(".tex", ".md")
    assert "nothing was written to the text" in said.err
    assert SAVED in paths[0].read_text(encoding="utf-8")
    assert not list(project.rglob("*.tmp"))
    assert "replaced" not in said.out and "merg" not in said.out


# ------------------------------------------------------------------------- the commands


def test_a_line_saved_while_bind_runs_is_not_cut_in_two(
    project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from manuscript_guard import binding

    path = project / "manuscript" / "main.md"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("{{results.ror.point}} (95% CI", "3.84 (95% CI", 1), "utf-8")
    kept = path.read_text(encoding="utf-8")
    first(binding, "select", save(path), monkeypatch)
    refused(project, ["bind", str(project), "--apply"], [path], capsys)
    assert path.read_text(encoding="utf-8").replace("\n" + SAVED, "", 1) == kept
    # Run again with nobody at work, it does what it was asked.
    monkeypatch.undo()
    main(["bind", str(project), "--apply"])
    assert "{{results.ror.point}} (95% CI" in path.read_text(encoding="utf-8")
    assert SAVED in path.read_text(encoding="utf-8")


def test_a_line_saved_while_bind_binds_the_pointers_is_not_cut_in_two(
    project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The example's typed pointers stand in two files, and a save of one leaves both."""
    from manuscript_guard import binding

    path = project / "manuscript" / "main.md"
    supplement = project / "manuscript" / "supplementary" / "S1_code_lists.md"
    before = supplement.read_bytes()
    first(binding, "select", save(path), monkeypatch)
    refused(project, ["bind", str(project), "--pointers", "--apply"], [path], capsys)
    assert supplement.read_bytes() == before


def test_a_line_saved_while_bind_reads_latex_is_not_cut_in_two(
    project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from manuscript_guard import binding

    twin = Path(__file__).parent / "data" / "latex" / "manuscript"
    shutil.rmtree(project / "manuscript")
    shutil.copytree(twin, project / "manuscript")
    path = project / "manuscript" / "main.tex"
    text = path.read_text(encoding="utf-8")
    assert text.count(r"\mg{results.ror.point}") >= 1
    path.write_text(text.replace(r"\mg{results.ror.point}", "3.84", 1), encoding="utf-8")

    def saved() -> None:
        path.write_text(SAVED + path.read_text(encoding="utf-8"), encoding="utf-8")

    first(binding, "select", saved, monkeypatch)
    refused(project, ["bind", str(project), "--apply"], [path], capsys)


@needs_pandoc
@pytest.mark.parametrize("when", ["the places are taken", "the merge is planned"])
def test_a_line_saved_while_import_runs_is_not_cut_in_two(
    project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str], when: str,
) -> None:  # fmt: skip
    """Nor is anything else of the import kept: no comment is filed and nothing is said to be
    merged. A save made before the places are taken, and after the document was matched with
    the text, is seen too."""
    from test_corruption import _ALPHA, _BRAVO, _UNCHECKED, _paper, _sent_back

    from manuscript_guard import merge, roundtrip

    path = _paper(project, "# Methods", _ALPHA, _BRAVO)
    assert main(["build", str(project), "--offline", "--skip-checks"]) == 0
    back = _sent_back(project, tmp_path, lambda xml: xml.replace("window", "period", 1),
                      document=_UNCHECKED)  # fmt: skip
    capsys.readouterr()
    module, name = {"the places are taken": (roundtrip, "tagged_paragraphs"),
                    "the merge is planned": (merge, "plan_import")}[when]  # fmt: skip
    with monkeypatch.context() as patch:
        once = iter([save(path)])
        first(module, name, lambda: next(once, lambda: None)(), patch)
        refused(project, ["import", str(back), str(project), "--apply"], [path], capsys)
    assert _BRAVO in path.read_text(encoding="utf-8")
    assert not (project / "review" / "comments").exists()


@pytest.mark.parametrize("name", ["manuscript/main.md", "authors.yaml"])
def test_a_line_saved_while_setup_runs_is_not_written_over(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    """`setup` asks the machine for its tools between the plan and the write, which takes
    seconds. Refused before anything is written, `paper.yaml` included, so that the title is
    in both or in neither."""
    from test_setup import ANSWERS, answered, no_git

    from manuscript_guard.setup import apply

    root = no_git(tmp_path / "paper")
    assert main(["init", str(root)]) == 0
    answered(root, ANSWERS)
    path, settings = root / name, root / "paper.yaml"
    before, mark = settings.read_bytes(), f"# {SAVED}"

    def saved() -> None:
        path.write_text(path.read_text(encoding="utf-8") + mark, encoding="utf-8")

    first(apply, "prerequisites", saved, monkeypatch)
    done = apply.apply_answers(root)
    assert not done.ok and f"{name} changed while the command ran" in done.refused
    assert done.refused.endswith("written before it: nothing")
    assert path.read_text(encoding="utf-8").endswith(mark)
    assert settings.read_bytes() == before
    monkeypatch.undo()
    assert apply.apply_answers(root).ok
    text = (root / "manuscript" / "main.md").read_text(encoding="utf-8")
    assert str(ANSWERS["title"]) in text and (name == "authors.yaml" or text.endswith(mark))


# --------------------------------------------------------------------- the files themselves


@pytest.fixture
def texts(tmp_path: Path) -> tuple[Path, Path]:
    one, two = tmp_path / "one.md", tmp_path / "two.md"
    one.write_bytes(b"One.\r\n")
    two.write_bytes(b"Two.\n")
    return one, two


def left(folder: Path) -> list[str]:
    return sorted(path.name for path in folder.iterdir())


def test_every_file_is_written_or_none(tmp_path: Path, texts: tuple[Path, Path]) -> None:
    one, two = texts
    found = TextFiles.at(texts, tmp_path)
    found.write({one: b"1", two: b"2"})
    assert (one.read_bytes(), two.read_bytes()) == (b"1", b"2")
    # What it wrote is not what it found: a second write starts from a new reading.
    with pytest.raises(TextChangedError, match=r"one\.md, two\.md changed"):
        found.write({one: b"3"})
    assert left(tmp_path) == ["one.md", "two.md"]


@pytest.mark.parametrize("gone", [False, True], ids=["changed", "gone"])
def test_a_file_that_was_read_and_is_not_written_counts_too(
    tmp_path: Path, texts: tuple[Path, Path], gone: bool
) -> None:
    one, two = texts
    found = TextFiles.at(texts, tmp_path)
    two.unlink() if gone else two.write_bytes(b"Two, saved.\n")
    with pytest.raises(TextChangedError, match=r"^two\.md changed"):
        found.write({one: b"1"})
    assert one.read_bytes() == b"One.\r\n"


def test_a_file_that_was_not_found_is_not_written(
    tmp_path: Path, texts: tuple[Path, Path]
) -> None:
    one, two = texts
    with pytest.raises(TextChangedError, match=r"^two\.md changed"):
        TextFiles.at([one], tmp_path).write({two: b"2"})


def _held(patch: pytest.MonkeyPatch, name: str, times: int, then=lambda: None) -> list[Path]:
    """`os.replace` as it is while another program holds the file `name`: it fails `times`
    times for it. Gives what was put in each place, as it was when it was put there."""
    real, tried, put = os.replace, [], []

    def replace(made, place) -> None:
        if Path(place).name == name and len(tried) < times:
            tried.append(place)
            then()
            raise PermissionError(13, "Permission denied")
        assert Path(made).parent == Path(place).parent, "not beside the file"
        assert Path(made).name.startswith("."), "a reader of the folder would take it for text"
        put.append(Path(place))
        real(made, place)

    patch.setattr(os, "replace", replace)
    return put


def test_a_file_held_for_a_moment_is_written(
    tmp_path: Path, texts: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    one, two = texts
    found = TextFiles.at(texts, tmp_path)
    assert _held(monkeypatch, "two.md", 2) == []
    found.write({one: b"1", two: b"2"})
    assert (one.read_bytes(), two.read_bytes()) == (b"1", b"2")


def test_a_file_held_for_good_leaves_every_file_as_it_was(
    tmp_path: Path, texts: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    one, two = texts
    found = TextFiles.at(texts, tmp_path)
    put = _held(monkeypatch, "two.md", 1000)
    with pytest.raises(TextNotWrittenError, match=r"two\.md could not be written \(Permission "
                                                  r"denied\), so nothing was written"):  # fmt: skip
        found.write({one: b"1", two: b"2"})
    assert put == [one, one], "written, and put back"
    assert (one.read_bytes(), two.read_bytes()) == (b"One.\r\n", b"Two.\n")
    assert left(tmp_path) == ["one.md", "two.md"]


def test_a_file_saved_while_it_is_waited_for_is_not_written_over(
    tmp_path: Path, texts: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The program that held the file was the author's editor, saving it."""
    one, two = texts
    found = TextFiles.at(texts, tmp_path)
    _held(monkeypatch, "two.md", 1, then=lambda: two.write_bytes(b"Two, saved.\n"))
    with pytest.raises(TextChangedError, match=r"^two\.md changed"):
        found.write({one: b"1", two: b"2"})
    assert (one.read_bytes(), two.read_bytes()) == (b"One.\r\n", b"Two, saved.\n")


@pytest.mark.parametrize(("saved_too", "why"), [(False, "Permission denied"), (True, "it changed")])
def test_a_file_that_cannot_be_put_back_is_named(
    tmp_path: Path, texts: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch,
    saved_too: bool, why: str,
) -> None:  # fmt: skip
    """The first file is written, the author saves over it, and the second is held: the
    author's save stays, and what was written is not passed over in silence."""
    one, two = texts
    found = TextFiles.at(texts, tmp_path)

    def saves() -> None:
        one.write_bytes(b"1, and more.\n")
        if saved_too:
            two.write_bytes(b"Two, saved.\n")

    _held(monkeypatch, "two.md", 1000, then=saves)
    said = rf"^two\.md could not be written \({why}\), and one\.md was written before it and"
    with pytest.raises(TextNotWrittenError, match=said):
        found.write({one: b"1", two: b"2"})
    assert one.read_bytes() == b"1, and more.\n"
    assert two.read_bytes() == (b"Two, saved.\n" if saved_too else b"Two.\n")


def test_a_read_only_file_is_refused_in_words(tmp_path: Path, texts: tuple[Path, Path]) -> None:
    one, two = texts
    found = TextFiles.at(texts, tmp_path)
    two.chmod(stat.S_IREAD)
    try:
        if os.access(two, os.W_OK):
            pytest.skip("this user writes read-only files")
        with pytest.raises(TextNotWrittenError, match=r"^two\.md is read-only, so nothing"):
            found.write({one: b"1", two: b"2"})
        assert (one.read_bytes(), two.read_bytes()) == (b"One.\r\n", b"Two.\n")
        assert left(tmp_path) == ["one.md", "two.md"]
    finally:
        two.chmod(stat.S_IREAD | stat.S_IWRITE)


def test_a_file_with_a_second_name_is_refused_in_words(
    tmp_path: Path, texts: tuple[Path, Path]
) -> None:
    one, _two = texts
    try:
        os.link(one, tmp_path / "other.md")
    except OSError:
        pytest.skip("no hard links here")
    with pytest.raises(TextNotWrittenError, match=r"^one\.md has a second name on the disk"):
        TextFiles.at(texts, tmp_path).write({one: b"1"})
    assert one.read_bytes() == (tmp_path / "other.md").read_bytes() == b"One.\r\n"


def test_a_link_stays_a_link_and_its_file_is_written(tmp_path: Path) -> None:
    folder = tmp_path / "shared"
    folder.mkdir()
    (folder / "one.md").write_bytes(b"One.\n")
    link = tmp_path / "one.md"
    try:
        link.symlink_to(folder / "one.md")
    except OSError:
        pytest.skip("symbolic links are not allowed here")
    TextFiles.at([link], tmp_path).write({link: b"1"})
    assert link.is_symlink() and (folder / "one.md").read_bytes() == b"1"


@pytest.mark.skipif(os.name == "nt", reason="Windows keeps no mode of this kind")
def test_the_mode_of_the_file_is_kept(tmp_path: Path, texts: tuple[Path, Path]) -> None:
    one, _two = texts
    one.chmod(0o664)
    TextFiles.at(texts, tmp_path).write({one: b"1"})
    assert stat.S_IMODE(one.stat().st_mode) == 0o664


def test_the_files_of_the_text_are_those_the_gates_read(project: Path) -> None:
    """The supplement's with the paper's, and none of what is set aside; for a LaTeX paper the
    author's own packages and classes too, which its reader reads."""
    manuscript = project / "manuscript"
    (manuscript / "_drafts").mkdir()
    (manuscript / "_drafts" / "old.md").write_text("Old.\n", encoding="utf-8")

    def names() -> set[str]:
        held = TextFiles.of(load_project(project)[0]).held
        return {path.relative_to(manuscript).as_posix() for path in held}

    assert {"main.md", "supplementary/S1_code_lists.md"} <= names()
    assert not any(name.startswith("_") for name in names())
    shutil.rmtree(manuscript)
    manuscript.mkdir()
    for name in ("main.tex", "macros.sty", "own.cls", "part.tex"):
        (manuscript / name).write_text("\\documentclass{article}\n", encoding="utf-8")
    assert names() == {"main.tex", "macros.sty", "own.cls", "part.tex"}
