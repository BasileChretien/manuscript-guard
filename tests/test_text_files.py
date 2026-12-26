"""The paper's text is written only where it is still the text that was read.

`bind --apply`, `import --apply` and `setup apply` read a file of the text, work, and write
it. An author who saves the file in between keeps what was saved: `bind` and `import` once
wrote at the places they had taken before, into the file as it then was, and a line was cut
in two; `setup` wrote its own copy over it.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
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


@pytest.mark.parametrize("when", ["unbound", "select"])
def test_a_line_saved_while_bind_runs_is_not_cut_in_two(
    project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], when: str
) -> None:
    from manuscript_guard import binding

    path = project / "manuscript" / "main.md"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("{{results.ror.point}} (95% CI", "3.84 (95% CI", 1), "utf-8")
    kept = path.read_text(encoding="utf-8")
    once = iter([save(path)])
    first(binding, when, lambda: next(once, lambda: None)(), monkeypatch)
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


def _set_up(folder: Path, **more) -> Path:
    """A project `init` has just made, with the answers it is to be written from."""
    from test_setup import ANSWERS, answered

    folder.mkdir()
    # A `.git` that is no repository keeps `git` from being asked, but where the test makes one.
    if "repository" not in more:
        (folder / ".git").write_text("gitdir: nowhere\n", encoding="utf-8")
    assert main(["init", str(folder)]) == 0
    answered(folder, {**ANSWERS, **more})
    return folder


def _title_in(root: Path) -> list[str]:
    from test_setup import ANSWERS

    return [name for name in ("manuscript/main.md", "paper.yaml")
            if str(ANSWERS["title"]) in (root / name).read_text(encoding="utf-8")]  # fmt: skip


@pytest.mark.parametrize("when", ["ask", "prerequisites", "_git_init"])
@pytest.mark.parametrize("name", ["manuscript/main.md", "authors.yaml", "paper.yaml"])
def test_a_line_saved_while_setup_runs_is_not_written_over(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str, when: str
) -> None:
    """Not where it is saved right after the folder was read, nor while `setup` asks the machine
    for its tools, which takes seconds. Neither of the other two is written, so that the title is
    in both or in neither. `git`, which takes seconds too, is waited for once all three are
    written, and a save goes on top of them."""
    from manuscript_guard.setup import apply

    root = _set_up(tmp_path / "paper", repository={"git": True, "visibility": "none"})
    path, mark = root / name, f"# {SAVED}"
    others = {root / one for one in ("manuscript/main.md", "authors.yaml", "paper.yaml")} - {path}
    before = {one: one.read_bytes() for one in others}

    def saved(*_given) -> None:
        path.write_text(path.read_text(encoding="utf-8") + mark, encoding="utf-8")

    with monkeypatch.context() as patch:
        if when == "_git_init":
            patch.setattr(apply, when, saved)
        else:
            first(apply, when, saved, patch)
        done = apply.apply_answers(root)
    assert path.read_text(encoding="utf-8").endswith(mark)
    if (name, when) == ("manuscript/main.md", "ask"):
        assert done.ok, "the manuscript is read after that, with what was saved"
        return
    if when == "_git_init":
        assert done.ok and all(one.read_bytes() != before[one] for one in others)
        assert _title_in(root) == ["manuscript/main.md", "paper.yaml"]
        return
    assert not done.ok and f"{name} changed while the command ran" in done.refused
    assert done.refused.endswith("written before it: nothing")
    assert {one: one.read_bytes() for one in others} == before
    assert apply.apply_answers(root).ok
    assert _title_in(root) == ["manuscript/main.md", "paper.yaml"]
    # The authors are written over a placeholder, and the settings into the file as it is.
    assert name == "authors.yaml" or path.read_text(encoding="utf-8").count(SAVED) == 1


def test_authors_filled_in_while_setup_runs_are_the_ones_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The file was judged blank before: written over, the authors just saved were gone, and
    setup said that all was well."""
    from manuscript_guard.setup import apply

    root = _set_up(tmp_path / "paper")
    people = root / "authors.yaml"
    theirs = people.read_text(encoding="utf-8").replace("given: ", "given: Saved ", 1)
    assert "Saved" in theirs
    with monkeypatch.context() as patch:
        first(apply, "ask", lambda: people.write_text(theirs, encoding="utf-8"), patch)
        assert not apply.apply_answers(root).ok
    assert apply.apply_answers(root).ok
    assert people.read_text(encoding="utf-8") == theirs


@pytest.mark.parametrize("name", ["manuscript/main.md", "authors.yaml"])
def test_a_title_is_in_the_header_and_the_settings_or_in_neither(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    """A title in `paper.yaml` alone is one the next run takes as given, and the manuscript
    kept its placeholder for good. No repository is made before a file that is held is refused."""
    from manuscript_guard.setup import apply

    root = _set_up(tmp_path / "paper", repository={"git": True, "visibility": "none"})
    with monkeypatch.context() as patch:
        _held(patch, Path(name).name, 1000)
        patch.setattr(apply, "_git_init", lambda *_given: pytest.fail("a repository was made"))
        done = apply.apply_answers(root)
    assert not done.ok and f"{name} could not be written (Permission denied)" in done.refused
    assert done.refused.endswith("written before it: nothing")
    assert _title_in(root) == []
    assert apply.apply_answers(root).ok
    assert _title_in(root) == ["manuscript/main.md", "paper.yaml"]


@pytest.mark.parametrize("dry_run", [True, False])
def test_a_manuscript_setup_cannot_write_is_refused_before_anything_is_done(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, dry_run: bool
) -> None:
    from manuscript_guard.setup import apply

    root = _set_up(tmp_path / "paper", repository={"git": True, "visibility": "none"})
    other = tmp_path / "other.md"
    try:
        os.link(root / "manuscript" / "main.md", other)
    except OSError:
        pytest.skip("no hard links here")
    with monkeypatch.context() as patch:
        patch.setattr(apply, "_git_init", lambda *_given: pytest.fail("a repository was made"))
        done = apply.apply_answers(root, dry_run=dry_run)
    assert not done.ok and "main.md has a second name on the disk" in done.refused
    assert _title_in(root) == []
    other.unlink()
    assert apply.apply_answers(root).ok
    assert _title_in(root) == ["manuscript/main.md", "paper.yaml"]


def test_setup_makes_the_authors_file_where_the_project_has_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from manuscript_guard.setup import apply

    root = _set_up(tmp_path / "paper")
    people = root / "authors.yaml"
    people.unlink()
    with monkeypatch.context() as patch:
        first(apply, "prerequisites", lambda: people.write_text("theirs", encoding="utf-8"), patch)
        assert "authors.yaml changed while" in apply.apply_answers(root).refused
    assert people.read_text(encoding="utf-8") == "theirs"
    people.unlink()
    assert apply.apply_answers(root).ok
    assert "Byron" in people.read_text(encoding="utf-8")


def test_a_repository_that_cannot_be_made_leaves_a_run_that_finishes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`git` comes after all that is written from the answers, so that the next run, which takes
    the journal as given, has no template of it to make."""
    from manuscript_guard.setup import apply

    root = _set_up(tmp_path / "paper", repository={"git": True, "visibility": "none"})
    with monkeypatch.context() as patch:

        def missing(*_given) -> None:
            raise OSError("no git here")

        patch.setattr(apply, "_git_init", missing)
        done = apply.apply_answers(root)
    assert not done.ok and "no git here" in done.refused and "paper.yaml" in done.refused
    assert _title_in(root) == ["manuscript/main.md", "paper.yaml"]
    asked: list[Path] = []
    with monkeypatch.context() as patch:
        patch.setattr(apply, "_git_init", lambda folder, _run: asked.append(folder))
        assert apply.apply_answers(root).ok
    assert asked == [root]
    whole = _set_up(tmp_path / "whole", repository={"git": False, "visibility": "none"})
    assert apply.apply_answers(whole).ok

    def made(folder: Path) -> dict[str, bytes]:
        return {path.relative_to(folder).as_posix(): path.read_bytes()
                for path in folder.rglob("*")
                if path.is_file() and path.name not in (".git", "setup.yaml")}  # fmt: skip

    assert made(root) == made(whole)


# ------------------------------------------------------------------------- a new project


def _new(folder: Path, start: str) -> Path:
    """A folder with no project and the answers to make one of, from a Word paper where `start`
    is one. Its byline has two names: a single one is written as `init`'s own placeholder is."""
    from test_setup import ANSWERS, answered, no_git

    root, more = no_git(folder), {}
    if start.endswith(".docx"):
        if shutil.which("pandoc") is None:
            pytest.skip("pandoc is not installed")
        written = ("---\ntitle: From Word\nauthor: [Ada Byron, Shane Neil]\n---\n\n"
                   "# Introduction\n\nText.\n")  # fmt: skip
        subprocess.run(["pandoc", "-o", start], input=written, encoding="utf-8", cwd=root,
                       check=True, timeout=120)  # fmt: skip
        more = {"stage": "drafting"}
    answered(root, {**ANSWERS, "start": start, **more})
    return root


STARTS = ["markdown", "latex", "paper.docx"]


@pytest.mark.parametrize("start", STARTS)
@pytest.mark.parametrize("name", ["authors.yaml", "paper.yaml"])
def test_a_file_made_before_init_is_not_taken_for_its_own(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str, start: str
) -> None:
    """`init` keeps a file that is there, and setup wrote over it as over one `init` had made.
    For a Word paper pandoc's seconds are in between."""
    from manuscript_guard import scaffold
    from manuscript_guard.setup.apply import apply_answers

    root = _new(tmp_path / "paper", start)
    template = {"authors.yaml": scaffold.AUTHORS.replace('given: ""', 'given: "Saved"'),
                "paper.yaml": scaffold.paper_text("Saved, by hand")}[name]  # fmt: skip
    path = root / name
    with monkeypatch.context() as patch:
        first(scaffold, "init_project", lambda: path.write_text(template, encoding="utf-8"), patch)
        done = apply_answers(root)
    assert not done.ok and f"{name} changed while the command ran" in done.refused
    assert done.refused.endswith("written before it: the project")
    assert path.read_text(encoding="utf-8") == template
    assert apply_answers(root).ok
    assert "Saved" in path.read_text(encoding="utf-8")


@pytest.mark.parametrize("start", STARTS)
def test_the_authors_answered_are_in_a_new_project_whatever_comes_after(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, start: str
) -> None:
    """The names of a Word paper's byline were written first, each empty, and the answers over
    them later: where a save of `paper.yaml` stopped setup in between, the next run found the
    authors begun, wrote none of the answers and said that all was well."""
    from test_setup import settings

    from manuscript_guard import paper_edit
    from manuscript_guard.setup.apply import apply_answers

    root = _new(tmp_path / "paper", start)
    path, people = root / "paper.yaml", root / "authors.yaml"

    def saved() -> None:
        path.write_text(path.read_text(encoding="utf-8") + f"# {SAVED}", encoding="utf-8")

    with monkeypatch.context() as patch:
        first(paper_edit, "read", saved, patch)
        done = apply_answers(root)
    assert not done.ok and "paper.yaml changed while the command ran" in done.refused
    assert "Byron" in people.read_text(encoding="utf-8")
    assert apply_answers(root).ok
    whole = _new(tmp_path / "whole", start)
    assert apply_answers(whole).ok
    assert people.read_bytes() == (whole / "authors.yaml").read_bytes()
    assert settings(root) == settings(whole) and SAVED in path.read_text(encoding="utf-8")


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


def test_a_file_that_cannot_be_read_for_a_moment_is_no_changed_file(
    tmp_path: Path, texts: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    one, two = texts
    found, real, tried = TextFiles.at(texts, tmp_path), Path.read_bytes, []

    def read(path: Path) -> bytes:
        if path == two and len(tried) < 2:
            tried.append(path)
            raise PermissionError(13, "Permission denied")
        return real(path)

    monkeypatch.setattr(Path, "read_bytes", read)
    found.write({one: b"1"})
    assert len(tried) == 2 and real(one) == b"1"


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
