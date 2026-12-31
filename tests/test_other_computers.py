"""A command that reads the paper contacts no computer the paper names.

On Windows, looking whether `//computer/share` is there signs in to that computer, and gives it
what it needs to try the person's password. A paper can come from somebody else, and its
`paper.yaml` with it: opening its folder is enough for the hooks and the editor to read that.
"""

from __future__ import annotations

import builtins
import io
import json
import os
import shutil
import subprocess
import sys
from dataclasses import replace
from pathlib import Path, PureWindowsPath

import pytest
import yaml
from generated import LATEX_FILES_NOT_OPENED, LATEX_FILES_OPENED

from manuscript_guard import hooks
from manuscript_guard.cli import main
from manuscript_guard.contracts import ContractError, load_paths, load_project
from manuscript_guard.contracts.project import DEFAULT_PATHS
from manuscript_guard.other_computers import other_computer, picture_elsewhere
from manuscript_guard.text.latex.elsewhere import files_named

COMPUTER = "computer.invalid"

#: How a folder of another computer is written: either slash, and by Windows' other names for one.
SHARED = [f"//{COMPUTER}/share", rf"\\{COMPUTER}\share", rf"/\{COMPUTER}/share",
          rf"\\?\UNC\{COMPUTER}\share", f"//./UNC/{COMPUTER}/share"]  # fmt: skip


@pytest.fixture
def contacts(monkeypatch) -> list[str]:
    """Each time the disk is asked for something on `COMPUTER`, or a program is started that
    would: one given its name, or pandoc writing a document from a text that holds it. None is
    ever let through."""
    asked: list[str] = []

    def watched(name: str, as_it_was):
        def look(*args, **kwargs):
            given = [os.fspath(one) for one in args[:2] if isinstance(one, (str, os.PathLike))]
            if any(COMPUTER in str(one) for one in given):
                asked.append(name)
                raise FileNotFoundError(f"{name} of {given}")
            return as_it_was(*args, **kwargs)

        return look

    for name in ("stat", "lstat", "open", "scandir", "listdir", "mkdir", "readlink", "access",
                 "unlink", "remove", "rmdir", "rename", "replace", "utime", "chmod"):  # fmt: skip
        monkeypatch.setattr(os, name, watched(name, getattr(os, name)))
    for name in ("realpath", "exists", "isdir", "isfile", "lexists"):
        monkeypatch.setattr(os.path, name, watched(name, getattr(os.path, name)))
    for name in ("resolve", "stat", "lstat", "exists", "is_dir", "is_file", "is_symlink", "open",
                 "iterdir", "glob", "rglob", "mkdir", "read_text", "read_bytes", "unlink",
                 "rmdir", "rename", "replace", "touch", "chmod"):  # fmt: skip
        # `Path`'s own too: on Python 3.10 it keeps the functions it took from `os` at import.
        monkeypatch.setattr(Path, name, watched(name, getattr(Path, name)))
    monkeypatch.setattr(builtins, "open", watched("open", builtins.open))
    monkeypatch.setattr(io, "open", builtins.open)
    start = subprocess.Popen.__init__

    def started(self, args, *rest, **kwargs):
        given = [os.fspath(one) for one in ([args] if isinstance(args, str) else args)]
        # pandoc opens the pictures of what it writes to a file, and of nothing else.
        read = [one for one in given[1:] if "-o" in given and Path(one).is_file()]
        if any(COMPUTER in one for one in given) or any(
                COMPUTER.encode() in Path(one).read_bytes() for one in read):  # fmt: skip
            asked.append(f"run {given[0]}")
            raise FileNotFoundError(f"run of {given}")
        return start(self, args, *rest, **kwargs)

    monkeypatch.setattr(subprocess.Popen, "__init__", started)
    return asked


def _with_paths(project: Path, folder: str, where: str) -> None:
    paper = project / "paper.yaml"
    said = json.dumps({folder: where})
    paper.write_text(f"{paper.read_text(encoding='utf-8')}paths: {said}\n", encoding="utf-8")


def test_the_watch_sees_a_look_at_another_computer(contacts: list[str], tmp_path: Path) -> None:
    for look in (Path(SHARED[0]).is_dir, Path(SHARED[0]).read_text, lambda: os.stat(SHARED[1])):
        with pytest.raises(FileNotFoundError):
            look()
    there = Path(SHARED[0])
    for change in (there.unlink, there.rmdir, there.touch, lambda: there.rename("x"),
                   lambda: there.replace("x"), lambda: there.chmod(0o600)):  # fmt: skip
        with pytest.raises(FileNotFoundError):
            change()
    assert len(contacts) == 9
    text = tmp_path / "a.md"
    text.write_text(f"![A figure.]({SHARED[0]}/x.png)\n", encoding="utf-8")
    for command in (["git", "ls-files", SHARED[0]], ["pandoc", str(text), "-o", "a.docx"]):
        with pytest.raises(FileNotFoundError, match="run of"):
            subprocess.run(command, check=False)
    assert len(contacts) == 11


@pytest.mark.parametrize("folder", sorted(DEFAULT_PATHS))
def test_a_folder_on_another_computer_is_refused_and_not_looked_for(
    project: Path, contacts: list[str], capsys, folder: str
) -> None:
    _with_paths(project, folder, SHARED[0])
    capsys.readouterr()
    assert main(["check", str(project)]) == 2
    captured = capsys.readouterr()
    said = f"`paths.{folder}` names a folder on another computer ({SHARED[0]})"
    assert captured.out == "" and said in captured.err
    assert f"`{folder}: Z:/{folder}`" in captured.err  # what to do instead
    assert main(["next", str(project), "--json"]) == 0
    read = json.loads(capsys.readouterr().out)["project"]
    assert read["kind"] == "unreadable" and said in read["error"]
    assert contacts == []


@pytest.mark.parametrize("folder", ["analysis", "manuscript"])
@pytest.mark.parametrize(
    "command",
    [["doctor"], ["setup", "questions"], ["setup", "apply", "--dry-run"], ["setup", "apply"],
     ["explain", "manuscript/main.md"], ["verify"], ["build", "--offline"]],
    ids=" ".join,
)  # fmt: skip
def test_no_other_command_looks_for_it(
    project: Path, contacts: list[str], capsys, command: list[str], folder: str
) -> None:
    _with_paths(project, folder, SHARED[0])
    # With a title answered, `setup` looks whether the manuscript is LaTeX.
    (project / "design" / "setup.yaml").write_text(
        "schema: manuscript-guard/setup/1\ntitle: A title\n", encoding="utf-8")  # fmt: skip
    with pytest.MonkeyPatch.context() as there:
        there.chdir(project)
        main(command)
    assert contacts == [], capsys.readouterr()


@pytest.mark.parametrize("event", ["session-start", "guard-write", "after-edit", "stop"])
def test_no_hook_looks_for_it(
    project: Path, contacts: list[str], monkeypatch, capsys, event: str
) -> None:
    """They run when the folder is opened, before the person has asked for anything."""
    for folder in ("results", "manuscript"):
        _with_paths(project, folder, SHARED[0])
        given = {"cwd": str(project), "tool_name": "Edit", "tool_input": {
            "file_path": str(project / "manuscript" / "main.md"), "old_string": "a",
            "new_string": "b"}}  # fmt: skip
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(given)))
        hooks.main([event])
        assert contacts == [], capsys.readouterr()


def test_the_hooks_read_the_other_folders_and_say_why_check_stops(project: Path) -> None:
    paper = project / "paper.yaml"
    paths = f"paths: {{results: '{SHARED[0]}', build: out}}\n"
    paper.write_text(paper.read_text(encoding="utf-8") + paths, encoding="utf-8")
    read, said = load_paths(project)
    assert read.path("results") == project.resolve() / "results"
    assert read.path("build") == project.resolve() / "out"
    assert said is not None and said.startswith("paper.yaml: `paths.results` names a folder on")


@pytest.mark.parametrize("where", SHARED)
def test_it_is_refused_however_it_is_written(
    project: Path, contacts: list[str], where: str
) -> None:
    _with_paths(project, "results", where)
    with pytest.raises(ContractError, match="names a folder on another computer"):
        load_project(project)
    assert contacts == []


@pytest.mark.parametrize("where", ["out", "../shared/results", "a//b", "/srv/results", "Z:/results",
                                   r"Z:\results", "./results/"])  # fmt: skip
def test_a_folder_of_this_computer_is_read_as_before(project: Path, where: str) -> None:
    """A drive letter too: the person gave it to the share, on this computer."""
    _with_paths(project, "results", where)
    assert load_project(project)[0].path("results") == project.resolve() / where


@pytest.mark.parametrize(
    ("root", "folder", "other"),
    [
        (r"\\nas\lab\paper", r"\\nas\lab\results", False),
        (r"\\nas\lab\paper", "//NAS/data/results", False),
        (r"\\nas\lab\paper", "//nas2/lab/results", True),
        (r"\\nas\lab\paper", "//nas@80/lab/results", True),
        (r"C:\paper", "//nas/lab/results", True),
        (r"\\?\C:\paper", r"\\?\UNC\nas\lab", True),
        (r"\\.\C:\paper", r"\\.\UNC\nas\lab", True),
    ],
)
def test_the_computer_the_paper_is_on_is_not_another(root: str, folder: str, other: bool) -> None:
    """A paper kept on a laboratory's shared drive is read there already."""
    assert other_computer(folder, PureWindowsPath(root)) is other


def test_related_take_reads_no_results_folder_on_another_computer() -> None:
    """The earlier paper it copies from names its results folder in a `paper.yaml` too."""
    from manuscript_guard.literature.related import _results_dir

    def folder(where: str, source: str) -> str:
        paper = json.dumps({"paths": {"results": where}}).encode()
        return _results_dir(paper, PureWindowsPath(source))

    for where in SHARED:
        kept = folder(where, r"C:\old")
        assert not PureWindowsPath(kept).anchor and COMPUTER in kept
    assert folder(r"\\nas\lab\results", r"\\nas\lab\old") == r"\\nas\lab\results"
    assert folder("output/", r"C:\old") == "output"


def test_a_package_on_another_computer_is_not_taken_for_the_paper_s_own(project: Path) -> None:
    """`verify --package` runs its code. The hook asks the author but for the project's own."""
    given = {"cwd": str(project)}
    command = "manuscript-guard verify --package {}/package/p"
    _with_paths(project, "build", "out")
    assert hooks._runs_a_package(command.format("out"), given) is None
    paper = project / "paper.yaml"
    paper.write_text(paper.read_text(encoding="utf-8").replace('"out"', f'"{SHARED[0]}"'),
                     encoding="utf-8")  # fmt: skip
    assert hooks._runs_a_package(command.format(SHARED[0]), given) is not None


def test_setup_says_why_it_stops(project: Path, capsys) -> None:
    _with_paths(project, "manuscript", SHARED[0])
    capsys.readouterr()
    assert main(["setup", "questions", str(project)]) == 2
    assert "paper.yaml: `paths.manuscript` names a folder on another" in capsys.readouterr().err


# ------------------------------------------------------------------ a file the paper names

LEDGER, MAIN = "literature/ledger.yaml", "manuscript/main.md"
RESULTS = "results/01_disproportionality.json"
#: A file the paper names on another computer: where, what stands there, what is put in its
#: place, and what `check` says of it.
NAMED = {
    "image": (MAIN, "# Introduction", rf"![A figure.](\\\\{COMPUTER}\\share\\x.png)"
              "\n\n# Introduction", "a picture is named on another computer"),
    "journal": ("paper.yaml", "target_journal: demo-journal", "target_journal: '{}/demo-journal'",
                "target_journal names a profile on another computer"),
    "guideline": ("paper.yaml", "reporting_guideline:",
                  "reporting_guideline: ['{}/STROBE']\nx-was:",
                  "reporting_guideline names a checklist on another computer"),
    "ledger": (LEDGER, "source_file: sources/", "source_file: {}/",
               "the stored source is named on another computer"),
    "hierarchy": ("paper.yaml", "target_journal:", "references: {{hierarchy: '{}/levels.yaml'}}"
                  "\ntarget_journal:", "`references.hierarchy` names a file on another computer"),
    "page": ("profiles/journals/demo-journal.yaml", "article_type:",
             "page_file: '{}/page.txt'\narticle_type:",
             "the profile names the journal's page on another computer"),
    "further page": ("profiles/journals/demo-journal.yaml", "article_type:",
                     "pages:\n  - page_file: '{}/further.txt'\n    source_url: https://a.invalid\n"
                     "    retrieved_on: 2026-08-03\narticle_type:",
                     "the profile names the journal's page on another computer"),
    "input": (RESULTS, '"path": "data/reports.csv"', '"path": "{}/reports.csv"',
              "is named on another computer, and is not looked for, so nothing says whether"),
    "script": (RESULTS, '"generated_by": "', '"generated_by": "{}/',
               "the script that produced these results is named on another computer"),
}  # fmt: skip
#: What every reader of a paper is given: a file it names there in each kind of record.
EACH = ("image", "journal", "guideline", "ledger", "input", "script")


def _named(project: Path, *which: str, where: str = SHARED[0]) -> None:
    for one in which:
        file, written, instead, _said = NAMED[one]
        at = project / file
        text = at.read_text(encoding="utf-8")
        assert written in text
        at.write_text(text.replace(written, instead.format(where), 1), encoding="utf-8")


@pytest.mark.parametrize("which", NAMED)
def test_a_file_the_paper_names_elsewhere_is_said_and_not_looked_for(
    project: Path, contacts: list[str], capsys, which: str
) -> None:
    _named(project, which)
    capsys.readouterr()
    main(["check", str(project), "--stage", "submission"])
    out = " ".join(capsys.readouterr().out.split())
    assert contacts == []
    assert NAMED[which][3] in out and COMPUTER in out
    assert "on Windows just looking for it signs you in" in out
    assert "copy the" in out  # what to do instead


@pytest.mark.parametrize("where", SHARED)
def test_a_journal_s_page_elsewhere_is_told_as_not_stored(
    project: Path, contacts: list[str], capsys, where: str
) -> None:
    _named(project, "page", "further page", where=where)
    capsys.readouterr()
    assert main(["journal", str(project), "--json"]) == 0
    said = json.loads(capsys.readouterr().out)
    assert [one["sha256"] for one in said["pages"]] == [None, None] and contacts == []
    assert {one["times"] for one in said["rules"]} == {0}


@pytest.mark.parametrize("where", SHARED)
def test_a_file_is_refused_however_its_computer_is_written(
    project: Path, contacts: list[str], where: str
) -> None:
    from manuscript_guard.contracts import load_namespace
    from manuscript_guard.gates.citations import _sources_exist
    from manuscript_guard.gates.journal import check_journal
    from manuscript_guard.gates.literature import check_literature_chain
    from manuscript_guard.gates.reporting import check_reporting

    _named(project, "journal", "guideline", "ledger", where=where)
    read = load_project(project)[0]
    literature = load_namespace(read)[2]
    reports = [check_journal(read), check_reporting(read), _sources_exist(read, literature)]
    said = [one for report in reports for one in report.findings if "on another" in one.message]
    assert [one.code for one in said] == ["journal-profile-missing", "checklist-not-retrieved",
                                          "literature-source-missing"]  # fmt: skip
    assert all(f"({where}/" in one.message for one in said)
    # A value whose source is not read is counted as failed, not as verified.
    assert check_literature_chain(read, literature).counts["literature_failed"] == 1
    assert contacts == []


#: The commands that read a paper, each with what it needs to reach the files the paper names.
READ_IT = [["next", "--json"], ["doctor"], ["explain", MAIN], ["verify"], ["build", "--offline"],
           ["build", "--offline", "--skip-checks"], ["build", "--offline", "--annotated"],
           ["submit"], ["package"], ["package", "--skip-checks", "--companion"], ["style"],
           ["journal"], ["journal", "--json"], ["references"], ["trace"], ["methods"], ["values"],
           *(["deposit", "--target", to, "--bundle", bundle, "--dry-run"] for to, bundle in (
               ("zenodo", "release"), ("osf", "preregistration"), ("medrxiv", "preprint"))),
           ["checker", "build", "--for", "A. Reader"], ["checker", "status"], ["checklist"],
           ["review", "--run", "--dry-run"], ["communicate", "check"], ["audit", MAIN]]  # fmt: skip


@pytest.mark.parametrize("command", READ_IT, ids=" ".join)
def test_no_command_looks_for_a_file_the_paper_names_elsewhere(
    project: Path, contacts: list[str], capsys, command: list[str]
) -> None:
    _named(project, *EACH)
    with pytest.MonkeyPatch.context() as there:
        there.chdir(project)
        there.setattr(sys, "stdin", io.StringIO(""))
        try:
            main(command)
        except SystemExit as stopped:
            assert stopped.code != 2, capsys.readouterr().err  # a command as it is written
    assert contacts == [], capsys.readouterr()


@pytest.mark.parametrize("event", ["session-start", "guard-write", "after-edit", "stop"])
def test_no_hook_looks_for_a_file_the_paper_names_elsewhere(
    project: Path, contacts: list[str], monkeypatch, capsys, event: str
) -> None:
    _named(project, *EACH)
    for file in (MAIN, LEDGER, "paper.yaml"):
        given = {"cwd": str(project), "tool_name": "Edit", "tool_input": {
            "file_path": str(project / file), "old_string": "a", "new_string": "b"}}  # fmt: skip
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(given)))
        hooks.main([event])
        assert contacts == [], capsys.readouterr()


# ------------------------------------------------------------------------------- pictures

#: How Markdown names a picture of `COMPUTER`: each a file, or an address, pandoc asks it for.
PICTURES = [rf"\\\\{COMPUTER}\\share\\x.png", f"%5C%5C{COMPUTER}%5Cshare%5Cx.png",
            f"%2F%2F{COMPUTER}/share/x.png", f"//{COMPUTER}/share/x.png",
            f"file://{COMPUTER}/share/x.png", f"file:////{COMPUTER}/share/x.png",
            rf"\\\\?\\UNC\\{COMPUTER}\\share\\x.png", f"<//{COMPUTER}/share/x y.png>"]  # fmt: skip


def _g3(root: Path) -> list:
    from manuscript_guard.gates.placed_figures import check_placed

    return [found for found in check_placed(load_project(root)[0]).findings
            if found.code == "figure-on-another-computer"]  # fmt: skip


@pytest.mark.parametrize("address", PICTURES)
def test_a_picture_elsewhere_fails_at_its_line(
    project: Path, contacts: list[str], address: str
) -> None:
    text = f"# Results\n\nWords.\n\n![A figure.]({address})\n"
    (project / "manuscript" / "supplementary" / "s9.md").write_text(text, encoding="utf-8")
    [found] = _g3(project)
    assert (found.severity, found.line) == ("fail", 5) and found.path.name == "s9.md"
    assert COMPUTER in found.message and "copy the picture into the project" in found.hint
    assert contacts == []


def test_a_picture_of_this_computer_or_the_web_is_read_as_before(project: Path) -> None:
    named = ["figs/x.png", "/srv/x.png", "C:/x.png", "https://example.org//x.png", "a//b.png",
             "file:///C:/x.png", "file://localhost/x.png", "../x.png"]  # fmt: skip
    text = "\n\n".join(f"![A figure.]({one})" for one in named)
    text += f"\n\n`![In code.](//{COMPUTER}/x.png)`\n\n<!-- ![Out.](//{COMPUTER}/x.png) -->\n"
    (project / "manuscript" / "supplementary" / "s9.md").write_text(text, encoding="utf-8")
    assert _g3(project) == []


def test_a_latex_picture_or_its_folder_elsewhere_fails_and_is_not_looked_for(
    project: Path, contacts: list[str]
) -> None:
    shutil.rmtree(project / "manuscript")
    (project / "manuscript" / "parts").mkdir(parents=True)
    (project / "manuscript" / "main.tex").write_text(
        "\\documentclass{article}\n\\usepackage{graphicx}\n% a comment\n"
        f"\\graphicspath{{{{figs/}}{{{SHARED[0]}/}}}}\n\\graphicspath{{{{\"{SHARED[0]}/\"}}}}\n"
        "\\begin{document}\n\\includegraphics{chart}\n\\input{parts/a}\n\\end{document}\n",
        encoding="utf-8")  # fmt: skip
    (project / "manuscript" / "parts" / "a.tex").write_text(
        f"Words.\n\n\\includegraphics[width=3cm]{{{SHARED[0]}/x}}\n"
        f"% \\includegraphics{{{SHARED[0]}/y}}\n"
        f"\\includegraphics{{{{{SHARED[0]}/flow.chart}}.png}}\n"
        f"\\includegraphics{{/\"/{COMPUTER}/share/z.png\"}}\n", encoding="utf-8")  # fmt: skip
    found = [(one.path.name, one.line) for one in _g3(project)]
    assert found == [("main.tex", 4), ("main.tex", 5), ("a.tex", 3), ("a.tex", 5), ("a.tex", 6)]
    assert contacts == []


@pytest.mark.parametrize(
    ("address", "root", "elsewhere"),
    [
        (r"\\nas\lab\x.png", r"\\nas\lab\paper", False),
        ("file://NAS/lab/x.png", r"\\nas\lab\paper", False),
        ("file://nas2/lab/x.png", r"\\nas\lab\paper", True),
        ("%5C%5Cnas%5Clab", r"C:\paper", True),
        ("FILE:////nas/lab", r"C:\paper", True),
        (r"\??\UNC\nas\lab\x.png", r"C:\paper", True),
        ("file:///C:/x.png", r"C:\paper", False),
        ("data:image/png;base64,//8A", r"C:\paper", False),
    ],
)
def test_the_address_of_a_picture_says_its_computer(
    address: str, root: str, elsewhere: bool
) -> None:
    assert picture_elsewhere(address, PureWindowsPath(root)) is elsewhere


#: What G3 does not read, and pandoc does: the build asks it before it makes the document.
UNREAD = [f"![A figure.][there]\n\n[there]: //{COMPUTER}/x.png",
          f"![A figure.](&#47;&#47;{COMPUTER}/x.png)",
          f"![A figure.](&bsol;&bsol;{COMPUTER}/x.png)",
          f"![A figure][there]\n\n[there]:<file://{COMPUTER}/x.png>",
          *(f"![A figure.]({address})" for address in PICTURES)]  # fmt: skip


@pytest.mark.skipif(not shutil.which("pandoc"), reason="pandoc is not installed")
def test_the_build_reads_each_way_a_picture_is_named(tmp_path: Path) -> None:
    from manuscript_guard.build.document import BuildError, pandoc
    from manuscript_guard.build.elsewhere import refuse_elsewhere

    for text in UNREAD:
        with pytest.raises(BuildError, match="copy the file into the project"):
            refuse_elsewhere(f"# More\n\n{text}\n", tmp_path, pandoc())
    named = f"![A.](a.png) &amp; `//{COMPUTER}/x` [b](//{COMPUTER})"
    refuse_elsewhere(named, tmp_path, pandoc())


@pytest.mark.skipif(not shutil.which("pandoc"), reason="pandoc is not installed")
def test_the_build_stops_before_pandoc_opens_a_picture_elsewhere(
    project: Path, contacts: list[str], capsys
) -> None:
    """In the paper, in the supplement, and in a box built as a file of its own."""
    from manuscript_guard.build.apart import Apart, write_boxes
    from manuscript_guard.build.document import BuildError, pandoc

    refused = "the text names a file on another computer"
    more = project / "manuscript" / "supplementary" / "s9.md"
    for path in (more, project / MAIN):
        path.touch()
        with path.open("a", encoding="utf-8") as file:
            file.write(f"\n\n{UNREAD[0]}\n")
        capsys.readouterr()
        code = main(["build", str(project), "--offline", "--skip-checks"])
        said = capsys.readouterr().err
        assert refused in said
        assert ("the supplement did not build" in said) == (path == more)
    assert code != 0
    (project / "build").mkdir(exist_ok=True)
    box = Apart("highlights", project / MAIN, UNREAD[0], UNREAD[0])
    with pytest.raises(BuildError, match=refused):
        write_boxes(load_project(project)[0], [box], project / "build" / "manuscript.docx",
                    project / "reference.docx", pandoc(), "en-GB")  # fmt: skip
    assert contacts == []


@pytest.mark.skipif(not shutil.which("pandoc"), reason="pandoc is not installed")
def test_a_style_a_text_names_elsewhere_stops_a_build_nothing_compared(tmp_path: Path) -> None:
    from manuscript_guard.build.document import BuildError, pandoc
    from manuscript_guard.build.elsewhere import refuse_elsewhere

    for key in ("csl", "bibliography"):
        text = f"Words.\n\n---\n{key}: ['{SHARED[0]}/a', b]\n---\n"
        with pytest.raises(BuildError, match="names a file on another computer"):
            refuse_elsewhere(text, tmp_path, pandoc(), settings=True)
    refuse_elsewhere("---\ncsl: a.csl\n---\n\n![A.](a.png)\n", tmp_path, pandoc(), settings=True)


# --------------------------------------------------------- the records that name a file


def _findings(root: Path, gate, *rest) -> dict[str, str]:
    from manuscript_guard.contracts import load_namespace

    project = load_project(root)[0]
    given = load_namespace(project)[:2] if rest else ()
    return {found.code: found.message for found in gate(project, *given).findings}


def test_a_related_paper_s_files_elsewhere_are_said_and_not_looked_for(
    project: Path, contacts: list[str]
) -> None:
    from manuscript_guard.gates.related import check_related
    from manuscript_guard.literature.related import TakeError, load_related, take

    output = {"id": "abstract", "kind": "abstract", "title": "An abstract", "shares": ["data"],
              "files": [f"{SHARED[0]}/a.csv"], "project": f"{SHARED[0]}/earlier",
              "values": [{"here": "case.n", "value": "12", "quote": "There were 12 cases.",
                          "source_file": f"{SHARED[0]}/a.pdf"}]}  # fmt: skip
    (project / "literature" / "related.yaml").write_text(yaml.safe_dump(
        {"schema": "manuscript-guard/related/1", "outputs": [output]}), encoding="utf-8")
    said = _findings(project, check_related, "results")
    assert "on another computer" in said["related-file-missing"]
    assert "on another computer" in said["related-source-missing"]
    loaded = load_project(project)[0]
    [declared] = load_related(loaded)[0].outputs
    with pytest.raises(TakeError, match="names a folder on another computer.*drive letter"):
        take(loaded, declared)
    assert contacts == []


def test_a_response_naming_a_figure_elsewhere_is_outside_the_folder(
    project: Path, contacts: list[str]
) -> None:
    from test_revision import opened

    from manuscript_guard.gates import check_revision

    opened(project, [{"id": f"1.{number}", "comment": "Redraw it.", "response": "Redrawn.",
                      "changed": [{"kind": kind, "name": f"{SHARED[0]}/x"}]}
                     for number, kind in enumerate(("figure", "analysis"), 1)])  # fmt: skip
    report = check_revision(load_project(project)[0], submission=True)
    found = [one.message for one in report.findings if one.code == "claimed-change-did-not-happen"]
    assert len(found) == 2 and all("is outside" in one for one in found)
    assert contacts == []


def test_a_harvested_output_and_receipt_elsewhere_are_said_and_not_looked_for(
    project: Path, contacts: list[str]
) -> None:
    from test_harvest import _receipted

    from manuscript_guard.gates import check_freshness

    _receipted(project)
    path = project / "results" / "est.json"
    kept = json.loads(path.read_text(encoding="utf-8"))

    def said(**changed) -> dict[str, str]:
        document = json.loads(json.dumps(kept))
        harvested = document["provenance"]["harvested"]
        harvested.update({key: value for key, value in changed.items() if key == "output"})
        harvested["receipt"].update({key: value for key, value in changed.items() if key == "path"})
        path.write_text(json.dumps(document), encoding="utf-8")
        return _findings(project, lambda read, _names, results: check_freshness(read, results),
                         "results")  # fmt: skip

    assert "on another computer" in said(output=f"{SHARED[0]}/est.csv")["harvested-output-missing"]
    assert "on another computer" in said(path=f"{SHARED[0]}/a.json")["receipt-changed"]
    receipt = project / "receipts" / "site-a.receipt.json"
    document = json.loads(receipt.read_text(encoding="utf-8"))
    document["runs"][0]["script"]["path"] = f"{SHARED[0]}/est.py"
    receipt.write_text(json.dumps(document), encoding="utf-8")
    from manuscript_guard.digests import input_digest

    kept["provenance"]["harvested"]["receipt"]["sha256"] = input_digest(receipt)
    said()
    assert contacts == []


def test_an_excerpt_elsewhere_is_outside_the_literature(
    project: Path, contacts: list[str]
) -> None:
    from manuscript_guard.literature.exceptions import inside_literature

    loaded = load_project(project)[0]
    assert all(inside_literature(loaded, where) is None for where in SHARED)
    assert inside_literature(loaded, "sources/a.txt") is not None
    assert contacts == []


def test_a_reviewer_s_passage_elsewhere_is_not_looked_for(
    tmp_path: Path, contacts: list[str], capsys
) -> None:
    from test_reviewer_report import GOOD_PASSAGES, checked, written

    passages = [{**GOOD_PASSAGES[0], "from": f"{SHARED[0]}/a.pdf"}]
    _code, out = checked(tmp_path, written(tmp_path, passages=passages), capsys=capsys)
    assert "is on another computer, and is not looked for" in " ".join(out.split())
    assert contacts == []


def test_a_checker_s_picture_elsewhere_is_not_looked_for(
    tmp_path: Path, contacts: list[str]
) -> None:
    from manuscript_guard.checking.bundle import BundleError, build_page
    from manuscript_guard.checking.items import SCHEMA, load_items

    items = tmp_path / "items.yaml"
    items.write_text(yaml.safe_dump({
        "schema": SCHEMA, "groups": [{"id": "g", "title": "G", "ask": "Is it so?"}], "items": [{
            "id": "a", "title": "A value.", "group": "g",
            "evidence": [{"kind": "image", "file": f"{SHARED[0]}/page.png"}]}]}), encoding="utf-8")
    with pytest.raises(BundleError, match="is on another computer"):
        build_page(load_items(tmp_path, items), person="A. Reader", title="A",
                   out=tmp_path / "page.html")  # fmt: skip
    assert contacts == []


# -------------------------------------------------------- what a record of the paper's names


@pytest.mark.parametrize("asks", ["--reread", "--store"])
@pytest.mark.parametrize("named", [(), ("--page", f"{SHARED[0]}/page.txt")], ids=["", "page"])
def test_a_journal_s_page_elsewhere_is_not_read_again_or_stored(
    project: Path, contacts: list[str], capsys, asks: str, named: tuple[str, ...]
) -> None:
    _named(project, "page")
    again = project / "again.txt"
    again.write_text("Instructions for authors, revised.\n", encoding="utf-8")
    capsys.readouterr()
    assert main(["journal", str(project), asks, str(again), *named]) == 2
    assert contacts == []
    said = " ".join(capsys.readouterr().err.split())
    assert f"{COMPUTER}/share/page.txt is on another computer" in said and "page_file" in said


def test_a_page_of_the_project_is_found_beside_one_elsewhere(
    project: Path, contacts: list[str], capsys
) -> None:
    """The other pages of such a profile are read as before, and none is looked for there."""
    from manuscript_guard.gates.journal_quotes import reread

    profile = project / "profiles" / "journals" / "demo-journal.yaml"
    with profile.open("a", encoding="utf-8") as out:
        out.write(f"\nsharing:\n  source_url: https://example.invalid/s\n"
                  f"  page_file: '{SHARED[0]}/s.txt'\n")  # fmt: skip
    loaded = load_project(project)[0]
    kept = "profiles/journals/../journals/sources/demo-journal.txt"
    found = reread(loaded, "Revised.\n", kept)
    assert found is not None and found.diff
    with pytest.raises(LookupError, match="is no page of the profile"):
        reread(loaded, "Revised.\n", "profiles/journals/sources/none.txt")
    assert contacts == []


def test_the_style_a_build_recorded_elsewhere_is_not_looked_for(
    project: Path, contacts: list[str]
) -> None:
    from manuscript_guard.cli_review import _style_built_with

    loaded = load_project(project)[0]
    style, said = _style_built_with(loaded, "a.docx", "0" * 64, f"{SHARED[0]}/a.csl", None)
    assert style is None and contacts == []
    assert said is not None and "on another computer" in said and "--csl FILE" in said


def test_a_figure_a_render_record_puts_elsewhere_is_not_looked_for(
    project: Path, contacts: list[str], capsys
) -> None:
    """`impact` lists the files a script drew by that record."""
    record = project / "figures" / "forest.render.json"
    document = json.loads(record.read_text(encoding="utf-8"))
    document["outputs"][f"{SHARED[0]}/x.png"] = "0" * 64
    record.write_text(json.dumps(document), encoding="utf-8")
    capsys.readouterr()
    with pytest.MonkeyPatch.context() as there:
        there.chdir(project)
        main(["impact", "figures/forest.py"])
    out = capsys.readouterr().out
    assert contacts == []
    assert "figures/forest.svg" in out and COMPUTER not in out


def test_a_page_the_checker_s_register_puts_elsewhere_is_not_looked_for(
    project: Path, contacts: list[str], capsys
) -> None:
    from manuscript_guard.checking.register import FIELDS, register_path

    register = register_path(project)
    register.parent.mkdir(parents=True, exist_ok=True)
    row = {"person": "B. Other", "state": "open", "token_sha256": "0" * 64,
           "bundle": "b-1", "file": f"{SHARED[0]}/check.html"}  # fmt: skip
    register.write_text(",".join(FIELDS) + "\n" + ",".join(row.get(one, "") for one in FIELDS)
                        + "\n", encoding="utf-8")  # fmt: skip
    capsys.readouterr()
    assert main(["checker", "build", str(project), "--for", "A. Reader"]) == 0, capsys.readouterr()
    assert contacts == []


# ----------------------------------------------------------------- what is still looked for


# --------------------------------------------------------- what an analysis read, and ran


def _provenance(project: Path, change) -> None:
    at = project / RESULTS
    document = json.loads(at.read_text(encoding="utf-8"))
    change(document)
    at.write_text(json.dumps(document), encoding="utf-8")


@pytest.mark.parametrize("where", SHARED)
def test_an_input_and_a_script_elsewhere_are_errors(
    project: Path, contacts: list[str], where: str
) -> None:
    """Basile, 2026-12-26: refused as an error, with the drive letter to give instead."""
    from manuscript_guard.contracts import load_namespace
    from manuscript_guard.gates.freshness import check_freshness

    def elsewhere(document: dict) -> None:
        document["provenance"]["inputs"][0]["path"] = f"{where}/reports.csv"
        document["provenance"]["generated_by"] = f"{where}/a.py"

    _provenance(project, elsewhere)
    read = load_project(project)[0]
    said = [one for one in check_freshness(read, load_namespace(read)[1]).findings
            if "another computer" in one.message]  # fmt: skip
    assert [one.code for one in said] == ["input-missing", "script-missing"]
    assert all(one.severity == "fail" for one in said)
    assert "a drive letter, as in `Z:/data.csv`" in said[0].hint
    assert contacts == []


def test_data_kept_at_a_site_need_not_be_looked_for(project: Path, contacts: list[str]) -> None:
    """The receipt of a run there holds its digest, as it does for any input not here."""
    from types import SimpleNamespace

    from manuscript_guard.contracts import load_namespace
    from manuscript_guard.gates.freshness import check_freshness

    def at_a_site(document: dict) -> None:
        document["provenance"]["inputs"][0]["path"] = f"{SHARED[0]}/reports.csv"

    _provenance(project, at_a_site)
    read = load_project(project)[0]
    results = load_namespace(read)[1]
    harvested = {"output": "a.csv", "receipt": {"site": "Caen", "path": "receipts/a.json",
                                                "sha256": "0" * 64, "ran_at": "2026-12-01"}}
    fragments = [replace(one, harvested=harvested) for one in results.fragments]
    said = check_freshness(read, SimpleNamespace(fragments=fragments)).findings
    assert [one.severity for one in said if COMPUTER in one.message] == ["info"]
    assert contacts == []


def test_a_restricted_input_elsewhere_is_not_asked_of_git(
    project: Path, contacts: list[str]
) -> None:
    from manuscript_guard.contracts import load_namespace
    from manuscript_guard.gates.custodian import check_restricted_inputs

    def restricted(document: dict) -> None:
        document["provenance"]["inputs"][0].update(path=f"{SHARED[0]}/a.csv", restricted=True)

    _provenance(project, restricted)
    read = load_project(project)[0]
    assert check_restricted_inputs(read, load_namespace(read)[1]).findings == ()
    assert contacts == []


def test_an_input_the_plan_holds_out_elsewhere_is_not_looked_for(
    project: Path, contacts: list[str]
) -> None:
    from manuscript_guard.contracts import load_namespace
    from manuscript_guard.gates.declarations import HeldOut
    from manuscript_guard.gates.held_out import _reads_of

    read = load_project(project)[0]
    held = HeldOut(f"{SHARED[0]}/a.csv", "analysis/v.py", (), (), 1)
    assert _reads_of(read, load_namespace(read)[1], held, None) == []
    assert contacts == []


def test_a_place_in_a_file_elsewhere_is_not_read(tmp_path: Path, contacts: list[str]) -> None:
    from manuscript_guard.tracing import WHOLE_FILE, state_of

    named = f"{SHARED[0]}/a.csv"
    place = {"path": named, "row": 1, "column": "n"}
    state, why = state_of(tmp_path, (place,), "12", 12, inputs=frozenset([named]))
    assert state == WHOLE_FILE and "is on another computer, and is not looked for" in why
    assert contacts == []


def test_a_step_s_script_elsewhere_is_not_read(project: Path, contacts: list[str]) -> None:
    from manuscript_guard.checking.methods import code_blocks, ran_of
    from manuscript_guard.contracts import load_namespace

    _named(project, "script")
    read = load_project(project)[0]
    ran = ran_of(read, load_namespace(read)[1])
    (block,) = code_blocks(ran.steps["ror"], ran)
    assert ran.missing and "cannot be read here" in block["note"]
    assert contacts == []


@pytest.mark.parametrize("command", [["next", "--json"], ["check", "--next"], ["check"]],
                         ids=" ".join)  # fmt: skip
def test_a_step_the_text_does_not_describe_is_said_where_its_results_are(
    project: Path, contacts: list[str], capsys, command: list[str]
) -> None:
    """A finding's file is looked for by whatever shows the finding, and this one's was the
    script."""
    _named(project, "script")
    at = project / MAIN
    at.write_text(at.read_text(encoding="utf-8").replace("{{method.ror}}", ""), encoding="utf-8")
    with pytest.MonkeyPatch.context() as there:
        there.chdir(project)
        main(command)
    assert contacts == [], capsys.readouterr()


def test_a_step_s_finding_names_the_results_file_where_the_script_is_elsewhere(
    project: Path, contacts: list[str]
) -> None:
    from manuscript_guard.gates.methods import check_methods

    at = project / MAIN
    at.write_text(at.read_text(encoding="utf-8").replace("{{method.ror}}", ""), encoding="utf-8")

    def said() -> tuple:
        (one,) = [one for one in check_methods(load_project(project)[0]).findings
                  if one.code == "method-step-undescribed"]  # fmt: skip
        return one.path, one.line is None

    assert said() == (project / "analysis" / "01_disproportionality.py", False)
    _named(project, "script")
    assert said() == (project / RESULTS, True)
    assert contacts == []


def test_a_package_that_withholds_a_file_elsewhere_is_not_asked_for_it(
    project: Path, contacts: list[str]
) -> None:
    from manuscript_guard.verify_package import withheld_inputs

    _named(project, "input")
    named = f"{SHARED[0]}/reports.csv"
    (found,) = withheld_inputs(load_project(project)[0], {named: "declared restricted"})
    assert found.path == named
    assert contacts == []


def test_verify_does_not_run_a_script_elsewhere(project: Path, contacts: list[str]) -> None:
    from manuscript_guard.verify import verify

    _named(project, "script")
    (one,) = verify(load_project(project)[0]).comparisons
    assert not one.ran and "is on another computer, and is not looked for" in str(one.error)
    assert contacts == []


@pytest.mark.parametrize("which", ["output", "script"])
def test_verify_asks_nothing_of_a_harvested_output_or_its_script_elsewhere(
    project: Path, contacts: list[str], which: str
) -> None:
    """`verify` deletes the copy of the output before the script writes it again. The script
    that ran is the project's: the record of the harvest names one too."""
    from manuscript_guard.verify import verify

    (project / "analysis" / "a.py").write_text(
        "open('a.csv', 'w').write('name,n\\nall,3\\n')\n", encoding="utf-8")  # fmt: skip
    spec = {"key": "a", "output": "a.csv", "script": "analysis/a.py", "row_key": "name"}
    harvested = {"output": "a.csv", "sha256": "0" * 64, "raw_sha256": "0" * 64, "bytes": 1,
                 "spec": spec, "attribution": "declared"}  # fmt: skip
    if which == "output":
        harvested["output"] = f"{SHARED[0]}/a.csv"
    else:
        spec["script"] = f"{SHARED[0]}/a.py"

    def harvest(document: dict) -> None:
        document["provenance"].update(generated_by="analysis/a.py", harvested=harvested)

    _provenance(project, harvest)
    (one,) = verify(load_project(project)[0]).comparisons
    assert contacts == []
    assert not one.ran and "is on another computer, and is not looked for" in str(one.error)


# ---------------------------------------------------- a Markdown paper written out as LaTeX

#: LaTeX typed in the Markdown, which pandoc hands on as it is: TeX takes a name's quotes off,
#: wherever they are, and the braces that hold a name with a dot in it.
TYPED = {"typed": f"\\includegraphics{{//{COMPUTER}/share/x.png}}",
         "quoted": f"\\includegraphics[width=\\linewidth]{{\"//{COMPUTER}/share/x.png\"}}",
         "folder": f"\\graphicspath{{{{figs/}}{{//{COMPUTER}/share/}}}}",
         "quoted folder": f"\\graphicspath{{{{\"//{COMPUTER}/share/\"}}}}",
         "braced": f"\\includegraphics{{{{//{COMPUTER}/share/flow.chart}}.png}}",
         "quote in the name": f"\\includegraphics{{/\"/{COMPUTER}/share/x.png\"}}",
         "deep option": f"\\includegraphics[alt={{A \\emph{{b}} c}}]{{//{COMPUTER}/share/x.png}}",
         "brace in an option": f"\\includegraphics[alt={{A \\}} b}}]{{//{COMPUTER}/share/x.png}}",
         "braced folder": f"\\graphicspath{{{{figs/}}{{{{//{COMPUTER}/share.a}}/}}}}",
         "input": f"\\input{{//{COMPUTER}/share/a}}",
         "package": f"\\RequirePackage{{b,//{COMPUTER}/share/a}}",
         "definition": f"\\newcommand{{\\fig}}{{\\includesvg{{//{COMPUTER}/share/a}}}}\\fig"}
#: Ways of naming a picture that end in `\\includegraphics`, which TeX opens, and other files.
IN_LATEX = {"reference": UNREAD[0], "entity": UNREAD[1], **TYPED}


@pytest.mark.skipif(not shutil.which("pandoc"), reason="pandoc is not installed")
@pytest.mark.parametrize("text", IN_LATEX.values(), ids=IN_LATEX)
@pytest.mark.parametrize("file", [MAIN, "manuscript/supplementary/s9.md"])
def test_a_paper_written_out_as_latex_opens_no_picture_elsewhere(
    project: Path, contacts: list[str], file: str, text: str
) -> None:
    """Stopped before TeX is looked for, so that it is no matter whether it is here."""
    from manuscript_guard.build.assemble import assemble
    from manuscript_guard.build.document import BuildError
    from manuscript_guard.build.latex_out import build_from_markdown
    from manuscript_guard.contracts import load_namespace

    (project / file).touch()
    with (project / file).open("a", encoding="utf-8") as out:
        out.write(f"\n\n{text}\n")
    loaded = load_project(project)[0]
    namespace, results, *_ = load_namespace(loaded)
    assembled, _report = assemble(loaded, namespace, results)
    with pytest.raises(BuildError, match="on another computer .*into the project"):
        build_from_markdown(loaded, assembled)
    assert contacts == []


def test_a_picture_of_a_latex_text_is_found_by_its_form() -> None:
    from manuscript_guard.gates.placed_figures import pictures_named

    text = ("\\includegraphics{a}\n% \\includegraphics{b}\n\\includegraphics*[0,0][1,1]{c}\n"
            "50\\% \\includegraphics\n  [alt={A [b] c}, width=\\linewidth]{ d.png }\n")  # fmt: skip
    assert [path for _start, path in pictures_named(text)] == ["a", "c", "d.png"]
    options = "[alt={a \\emph{b [c} \\} d]}, width={0.5\\textwidth}]"
    text = (f"\\verb|{{|\\includegraphics{options}{{{{f.g}}.png}} "
            f"\\includegraphicsx{{no}} \\verb|}}|")  # fmt: skip
    assert pictures_named(text) == [(text.index("\\incl"), "{f.g}.png")]


def test_a_text_of_openings_nothing_closes_is_read_once() -> None:
    """Each looked for to the end of the text took 20 seconds for this one."""
    from manuscript_guard.gates.placed_figures import pictures_named

    assert pictures_named("\\includegraphics[" * 40_000) == []
    assert pictures_named("\\includegraphics{" * 40_000) == []


def test_a_folder_of_pictures_is_found_by_its_form() -> None:
    from manuscript_guard.gates.placed_figures import folders_named

    text = ("% \\graphicspath{{a/}}\n\\graphicspath {{b/}\n {{c.d}/} \\{ {}}\n\\graphicspath{e/}"
            "\\graphicspath{{f/}")  # fmt: skip
    assert folders_named(text) == [(text.index("{b/}"), "b/"), (text.index("{{c.d}"), "{c.d}/"),
                                   (text.index("{}"), "")]  # fmt: skip


def test_the_template_of_a_journal_named_elsewhere_is_not_looked_for(
    project: Path, contacts: list[str]
) -> None:
    from manuscript_guard.build.latex_out import _template

    _named(project, "journal")
    assert not [one for one in _template(load_project(project)[0]) if "--template" in one]
    assert contacts == []


@pytest.mark.skipif(not shutil.which("pandoc"), reason="pandoc is not installed")
@pytest.mark.parametrize(
    "latex",
    [f"{{class: '{SHARED[0]}/a'}}", f"{{bibliography: {{kind: bibtex, bst: '{SHARED[0]}/a'}}}}",
     f"{{bibliography: {{kind: biblatex, style: '{SHARED[0]}/a'}}}}"],
    ids=["class", "bst", "style"],
)  # fmt: skip
def test_a_class_or_a_style_a_journal_s_profile_names_elsewhere_stops_a_latex_build(
    project: Path, contacts: list[str], latex: str
) -> None:
    """TeX would open it, and `check` says nothing of it. Stopped before TeX is looked for."""
    from manuscript_guard.build.assemble import assemble
    from manuscript_guard.build.document import BuildError
    from manuscript_guard.build.latex_out import build_from_markdown
    from manuscript_guard.contracts import load_namespace

    with (project / "profiles/journals/demo-journal.yaml").open("a", encoding="utf-8") as out:
        out.write(f"\nlatex: {latex}\n")
    loaded = load_project(project)[0]
    namespace, results, *_ = load_namespace(loaded)
    assembled, _report = assemble(loaded, namespace, results)
    # A folder compiled alone holds no class or style of the project's: TeX finds it installed.
    said = "profile names .* on another computer .*install it in your TeX distribution, and give"
    with pytest.raises(BuildError, match=said):
        build_from_markdown(loaded, assembled)
    assert contacts == []


@pytest.mark.skipif(not shutil.which("pandoc"), reason="pandoc is not installed")
@pytest.mark.parametrize("text", IN_LATEX.values(), ids=IN_LATEX)
def test_a_box_written_out_as_latex_opens_no_picture_elsewhere(
    project: Path, contacts: list[str], text: str
) -> None:
    from manuscript_guard.build.apart import Apart
    from manuscript_guard.build.document import BuildError
    from manuscript_guard.build.latex_out import _write_boxes, citations

    loaded = load_project(project)[0]
    box = Apart("highlights", project / MAIN, text, text)
    with pytest.raises(BuildError, match="on another computer .*into the project"):
        _write_boxes(loaded, [box], project / "build", citations(loaded, None))
    assert contacts == []


# ------------------------------------------------------------------------ what is left


def test_a_latex_paper_s_text_is_written_out_with_no_look_elsewhere(
    project: Path, contacts: list[str]
) -> None:
    """What `review` sends and a revision round keeps, which no TeX has read before; `submit`
    and a preprint write their folder the same way."""
    from manuscript_guard.build.latex_pack import written_documents
    from manuscript_guard.contracts import load_namespace

    shutil.rmtree(project / "manuscript")
    (project / "manuscript").mkdir()
    named = [f"\\{one}{{{SHARED[0]}/{file}}}" for one, file in (
        ("includegraphics", "a.png"), ("bibliographystyle", "a"),
        ("bibliography", "references"), ("addbibresource", "b.bib"))]  # fmt: skip
    (project / "manuscript" / "main.tex").write_text("\n".join([
        "\\documentclass{article}", f"\\usepackage{{{SHARED[0]}/b}}", "\\begin{document}",
        "Words.", *named, "\\end{document}", ""]), encoding="utf-8")  # fmt: skip
    loaded = load_project(project)[0]
    namespace, results, *_ = load_namespace(loaded)
    [(_name, text)] = written_documents(loaded, namespace, results).documents
    assert contacts == []
    assert f"\\bibliography{{{SHARED[0]}/references}}" in text  # left as typed


#: Two ways of naming a file that only what TeX puts together makes one, one the paper gives a
#: command that prints, one in a folder set aside and one in a file with no suffix TeX's have.
PUT_TOGETHER = {
    "command": f"\\includegraphics{{\\string/\\string/{COMPUTER}/share/x.png}}",
    "code": f"\\includegraphics{{^^2f^^2f{COMPUTER}/share/x.png}}",
    "comment": f"\\includegraphics{{/%\n/{COMPUTER}/share/x.png}}",
    "folder": f"\\graphicspath{{{{/}}}}\\includegraphics{{/{COMPUTER}/share/x.png}}",
    "computer": f"\\newcommand{{\\host}}{{{COMPUTER}}}\\usepackage{{//\\host/share/x}}",
    "printing command": f"\\newcommand{{\\code}}[1]{{\\input{{#1}}}}\\code{{//{COMPUTER}/share/x}}",
    "slashes and computer": f"\\newcommand{{\\host}}{{//{COMPUTER}}}\\usepackage{{\\host/share/x}}",
    "font by its file's name": f"\\setmainfont{{[//{COMPUTER}/share/x.otf]}}",
    "after a sign in breakurl's address": f"\\burl{{a.b/1%2}}\\input{{//{COMPUTER}/share/x}}",
    "listing with a sign of its own for commands":
        "\\begin{Verbatim}[commandchars=+\\{\\}]\n"
        f"+input{{//{COMPUTER}/share/x}}\n\\end{{Verbatim}}",
    "later one of a loop's list":
        f"\\foreach \\x in {{a,//{COMPUTER}/share/x}} {{\\includegraphics{{\\x}}}}",
}


def _latex_paper(project: Path, text: str, preamble: str = "\\documentclass{article}") -> None:
    """The project's manuscript in LaTeX: its main text `text` alone, on the fourth line."""
    shutil.rmtree(project / "manuscript")
    (project / "manuscript").mkdir()
    (project / "manuscript" / "main.tex").write_text(
        f"{preamble}\n\\begin{{document}}\nWords.\n{text}\n\\end{{document}}\n",
        encoding="utf-8")  # fmt: skip


def _in_latex(project: Path) -> list[tuple[str, str, str, int]]:
    """What `check` says of a LaTeX paper's files on another computer, or refuses to read: each
    finding's code, severity, file and line."""
    from manuscript_guard.build.latex_check import check_latex

    loaded = load_project(project)[0]
    return [(one.code, one.severity, one.path.name, one.line)
            for one in (*check_latex(loaded).findings, *_g3(project))
            if COMPUTER in one.message or one.code == "tex-refused"]  # fmt: skip


@pytest.mark.parametrize("text", PUT_TOGETHER.values(), ids=PUT_TOGETHER)
def test_a_name_tex_puts_together_is_not_read(project: Path, text: str) -> None:
    """A gap, held as it stands: Known gaps, "TeX opens a file on another computer whose name it
    puts together"."""
    from manuscript_guard.build.latex_out import _refuse_typed

    _refuse_typed(load_project(project)[0], text)
    _latex_paper(project, text)
    assert _in_latex(project) == []


@pytest.mark.parametrize(("name", "begins"), [
    ("_old/part.tex", ""), ("part.dat", "\0"), ("part.eps", "%!PS-Adobe-3.0\n")])  # fmt: skip
def test_a_file_a_definition_inputs_past_what_check_reads_is_not_read(
    project: Path, name: str, begins: str
) -> None:
    """The same gap, its point on the files read: one in a folder set aside, or that is a picture
    by what it holds, is not looked into, though a definition may input it."""
    _latex_paper(project, f"\\newcommand{{\\held}}{{\\input{{{name}}}}}\\held")
    held = project / "manuscript" / name
    held.parent.mkdir(exist_ok=True)
    held.write_text(f"{begins}\\input{{{SHARED[0]}/a}}\n", encoding="utf-8")
    assert _in_latex(project) == []


#: The commands the LaTeX reader refuses where they stand, since each prints a file no gate
#: reads or is one it cannot follow.
REFUSED_BY_THE_READER = {
    "input": "\\input{HERE}",
    "input-no-braces": "\\input HERE",
    "input-two-pairs": "\\input{{HERE}}",
    "include": "\\include{HERE}",
    "subfile": "\\subfile{HERE}",
    "import": "\\import{HERE/}{a}",
    "lstinputlisting": "\\lstinputlisting{HERE}",
    "verbatiminput": "\\verbatiminput{HERE}",
    "includepdf": "\\includepdf{HERE}",
}


@pytest.mark.parametrize("form", LATEX_FILES_OPENED.values(), ids=LATEX_FILES_OPENED)
def test_a_file_a_latex_paper_names_elsewhere_fails_at_its_line_once(
    project: Path, contacts: list[str], form: str
) -> None:
    """Whatever the command, in the body and in the preamble, and nothing looks there. One
    failure for each name: G3's for a picture it reads, the reader's for a file the text would
    hold, and BUILD's for any other."""
    text = form.replace("HERE", f"{SHARED[0]}/a")
    line = 4 + form[: form.index("HERE")].count("\n")
    for paper in ((text,), ("Words.", f"\\documentclass{{article}}\n\\relax\n\\relax\n{text}")):
        _latex_paper(project, *paper)
        found = _in_latex(project)
        at = {(severity, file) for _code, severity, file, _line in found}
        assert len(found) == 1 and at == {("fail", "main.tex")}, (found, text)
        [(code, _severity, _file, said)] = found
        assert code in ("tex-file-on-another-computer", "figure-on-another-computer",
                        "tex-refused"), code  # fmt: skip
        assert said == line or code == "tex-refused", (found, text)
    assert contacts == []


@pytest.mark.parametrize("way", LATEX_FILES_OPENED)
def test_a_file_named_inside_what_only_prints_is_found(way: str) -> None:
    """A box, a size or a heading prints what it takes, and may hold a plot or an `\\input` all the
    same: a command put on the list of those that print hides none. An address holds characters."""
    from manuscript_guard.text.latex.elsewhere import PRINTED, files_named

    form = LATEX_FILES_OPENED[way].replace("HERE", f"{SHARED[0]}/a")
    boxes = {f"\\{command}{{{form}}}": command
             for command in PRINTED - {"url", "nolinkurl", "path", "href", "verb"}}  # fmt: skip
    assert [command for text, command in boxes.items() if len(files_named(text)) != 1] == []


@pytest.mark.parametrize("form", LATEX_FILES_NOT_OPENED.values(), ids=LATEX_FILES_NOT_OPENED)
def test_a_paper_that_only_says_where_a_file_is_passes(project: Path, form: str) -> None:
    from manuscript_guard.build.latex_out import _refuse_typed

    text = form.replace("HERE", f"{SHARED[0]}/a")
    _latex_paper(project, text)
    assert [found for found in _in_latex(project) if found[0] != "tex-refused"] == []
    _refuse_typed(load_project(project)[0], text)


@pytest.mark.parametrize("text", [
    "\\STATE{//Initialization}", "\\State{//reset}", "\\footnotesize{//reset}",
    "\\color{gray}{//reset}", "\\step{//reset}", "\\textipa{//kAt//}",
    "\\begin{lstlisting}\nif (dirty) { //read/write lock\n  save();\n}\n\\end{lstlisting}",
    "\\begin{lstlisting}\n{\n  //TODO/FIXME\n}\n\\end{lstlisting}",
    '\\begin{lstlisting}\n{\n  "src": "//cdn.example.com/x.js"\n}\n\\end{lstlisting}',
])  # fmt: skip
def test_two_slashes_before_a_word_that_name_no_file_pass(project: Path, text: str) -> None:
    """A computer's name with nothing after it opens nothing, which Windows answers without a look
    (error 161), so an algorithm's comment, `{//reset}`, is none; nor is what code holds."""
    from manuscript_guard.build.latex_check import check_latex

    _latex_paper(project, text)
    assert [one for one in check_latex(load_project(project)[0]).findings
            if one.code != "tex-refused"] == []  # fmt: skip


@pytest.mark.parametrize("form", REFUSED_BY_THE_READER.values(), ids=REFUSED_BY_THE_READER)
def test_a_file_the_reader_refuses_is_said_once(
    project: Path, contacts: list[str], form: str
) -> None:
    _latex_paper(project, form.replace("HERE", f"{SHARED[0]}/a"))
    assert _in_latex(project) == [("tex-refused", "fail", "main.tex", 4)]
    assert contacts == []


def test_check_names_the_file_a_latex_paper_opens_elsewhere(
    project: Path, contacts: list[str], capsys
) -> None:
    """The command as a person runs it, in the main text, the supplement, a class and a package
    kept beside them, a file nothing inputs, one whose suffix is none of TeX's, one past the
    place the reader stops at, and the list of references, whose entries BibTeX copies out."""
    _latex_paper(project, f"\\lstinputlisting{{a.R}}\n\\bibliography{{{SHARED[0]}/refs}}",
                 f"\\documentclass{{own}}\\usepackage{{{SHARED[0]}/one,macros}}")  # fmt: skip
    kept = {"own.cls": "\\LoadClass", "macros.sty": "\\RequirePackage",
            "loose.tex": "\\input", "main.bbl": "\\input", "part.txt": "\\input",
            "supplementary/main.tex": "\\documentclass"}  # fmt: skip
    for name, command in kept.items():
        (project / "manuscript" / name).parent.mkdir(exist_ok=True)
        (project / "manuscript" / name).write_text(
            f"{command}{{{SHARED[0]}/{name[0]}}}\n", encoding="utf-8")  # fmt: skip
    # What each says of a file that TeX is told nothing of: an owner's note, a script, a log.
    (project / "literature" / "references.bib").write_text(
        f"@article{{a,\n  file = {{{SHARED[0]}/a.pdf}},\n"
        f"  title = {{In 5% \\input{{{SHARED[0]}/b}}}}\n}}\n", encoding="utf-8")  # fmt: skip
    (project / "manuscript" / "a.R").write_text(
        f'd <- c({{"{SHARED[0]}/a.csv"}}, "\\n")\n', encoding="utf-8")  # fmt: skip
    (project / "manuscript" / "main.log").write_text(
        f"l.5 \\bibliography{{{SHARED[0]}/refs}}\n", encoding="utf-8")  # fmt: skip
    capsys.readouterr()
    assert main(["check", str(project), "--json"]) == 1
    found = [one for one in json.loads(capsys.readouterr().out)["findings"]
             if one["code"] == "tex-file-on-another-computer"]  # fmt: skip
    assert sorted((PureWindowsPath(one["path"]).name, one["line"]) for one in found) == sorted(
        [("main.tex", 1), ("main.tex", 5), ("references.bib", 3),
         *((name.rpartition("/")[2], 1) for name in kept)])  # fmt: skip
    assert all(one["severity"] == "fail" and "\\texttt{}" in one["hint"] for one in found)
    assert contacts == []


def test_a_paper_on_a_shared_drive_may_name_the_files_of_that_drive(project: Path) -> None:
    from manuscript_guard.build.latex_check import files_elsewhere

    _latex_paper(project, f"\\bibliography{{{SHARED[0]}/refs}}")
    folder = project / "manuscript"
    assert [one.named for one in files_elsewhere(folder, project)] == [f"{SHARED[0]}/refs"]
    assert list(files_elsewhere(folder, PureWindowsPath(f"//{COMPUTER}/share/paper"))) == []


def _tex_stands_in(monkeypatch) -> list[str]:
    """The name of each document given to TeX, whose run is one that ends well and that writes a
    name on another computer where a command of the paper's takes it."""
    from manuscript_guard.build import latex, latex_pack

    started: list[str] = []

    def run(command: list[str], folder: Path, _env: dict[str, str]) -> tuple[bool, str]:
        entry = folder / command[-1]
        started.append(entry.name)
        for suffix, written in ((".pdf", ""), (".log", ""), (".toc", "\\own{HERE}\n"),
                                (".aux", "\\@writefile{toc}{\\own{HERE}}\n")):  # fmt: skip
            entry.with_suffix(suffix).write_text(written.replace("HERE", f"{SHARED[0]}/a"),
                                                 encoding="utf-8")  # fmt: skip
        return False, ""

    # `latex_pack` has its own name for the first, taken when it is first loaded: here, not from
    # a stand-in, which it would keep.
    for module in (latex, latex_pack):
        monkeypatch.setattr(module, "_programs", lambda engine: ("latexmk", engine))
    monkeypatch.setattr(latex, "_miktex", lambda binary: False)
    monkeypatch.setattr(latex, "_run", run)
    return started


@pytest.mark.parametrize("flags", [[], ["--submission"]], ids=["build", "submission"])
def test_a_build_told_to_skip_the_checks_starts_no_tex_on_a_file_elsewhere(
    project: Path, contacts: list[str], monkeypatch, capsys, flags: list[str]
) -> None:
    started = _tex_stands_in(monkeypatch)
    _latex_paper(project, f"\\bibliography{{{SHARED[0]}/refs}}")
    capsys.readouterr()
    assert main(["build", str(project), "--skip-checks", *flags]) != 0
    said = capsys.readouterr()
    assert f"main.tex:4 names a file on another computer ({SHARED[0]}/refs)" in said.out + said.err
    assert started == [] and contacts == []
    # The same paper with its own list of references is given to TeX, but not where one of those
    # names a file there: BibTeX copies it into the list that TeX reads.
    _latex_paper(project, "\\bibliography{references}")
    references = project / "literature" / "references.bib"
    kept = references.read_text(encoding="utf-8")
    references.write_text(f"@misc{{a, note = {{\\input{{{SHARED[0]}/b}}}}}}\n{kept}",
                          encoding="utf-8")  # fmt: skip
    assert main(["build", str(project), "--skip-checks", *flags]) != 0
    said = capsys.readouterr()
    assert f"references.bib:1 names a file on another computer ({SHARED[0]}/b)" in (
        said.out + said.err)
    assert "literature" in said.out + said.err and started == []
    references.write_text(kept, encoding="utf-8")
    main(["build", str(project), "--skip-checks", *flags])
    assert started != []


@pytest.mark.parametrize("folder", ["build", "submission"])
def test_what_tex_wrote_for_one_document_does_not_stop_the_next(
    project: Path, monkeypatch, capsys, folder: str
) -> None:
    """The paper's files are asked of once, before the first run of TeX: its supplement is built
    after a main text whose `.aux` says where the data are, in the build's copy and in that of
    the submission folder."""
    from manuscript_guard.build.latex_pack import pack_latex
    from manuscript_guard.contracts import load_namespace

    started = _tex_stands_in(monkeypatch)
    _latex_paper(project, "More.")
    supplement = project / "manuscript" / "supplementary" / "main.tex"
    supplement.parent.mkdir()
    supplement.write_text("\\documentclass{article}\n\\begin{document}\nMore.\n"
                          "\\end{document}\n", encoding="utf-8")  # fmt: skip
    if folder == "build":
        main(["build", str(project), "--skip-checks"])
        assert "another computer" not in "".join(capsys.readouterr())
        assert started == ["main.tex", "main.tex"]
    else:
        loaded = load_project(project)[0]
        pack_latex(loaded, *load_namespace(loaded)[:2])
        assert started == ["main.tex", "main.tex", "manuscript.tex", "supplementary.tex"]


def test_the_submission_folder_is_asked_of_before_it_is_compiled(
    project: Path, tmp_path: Path, monkeypatch
) -> None:
    """It holds what the build did not copy from the manuscript: a journal's class, or what pandoc
    wrote."""
    from manuscript_guard.build.document import BuildError
    from manuscript_guard.build.latex_pack import _alone

    started = _tex_stands_in(monkeypatch)
    (tmp_path / "sent").mkdir()
    (tmp_path / "sent" / "own.cls").write_text(f"\\LoadClass{{{SHARED[0]}/a}}\n", encoding="utf-8")
    with pytest.raises(BuildError, match=r"own\.cls:1 names a file on another computer"):
        _alone(load_project(project)[0], tmp_path / "sent", ["manuscript"], "pdflatex")
    assert started == []


def test_a_file_named_beside_a_box_set_apart_is_said_in_the_author_s_own_file(
    project: Path, monkeypatch, capsys
) -> None:
    """The build cuts a box the journal takes as a file of its own into a document it writes, with
    the preamble: the question comes before, so that it names the file the author has."""
    started = _tex_stands_in(monkeypatch)
    path = project / "profiles" / "journals" / "demo-journal.yaml"
    profile = yaml.safe_load(path.read_text(encoding="utf-8"))
    profile["boxes"] = [{"id": "highlights", "heading": "^highlights$", "file": "separate"}]
    path.write_text(yaml.safe_dump(profile, sort_keys=False), encoding="utf-8")
    box = "\\section*{Highlights}\nOne.\n\\section{Introduction}\nMore."
    package = f"\\documentclass{{article}}\n\\usepackage{{{SHARED[0]}/one}}"
    _latex_paper(project, box, package)
    capsys.readouterr()
    assert main(["build", str(project), "--skip-checks"]) != 0
    said = capsys.readouterr()
    assert f"main.tex:2 names a file on another computer ({SHARED[0]}/one)" in said.out + said.err
    assert "set-apart" not in said.out + said.err and started == []
    _latex_paper(project, box)
    main(["build", str(project), "--skip-checks"])
    assert started == ["main.tex", "highlights-set-apart.tex"]


def test_what_tex_left_beside_a_paper_is_read_for_what_it_would_open(project: Path) -> None:
    """A `main.aux` and a `main.toc` kept in the manuscript say what the headings do, and TeX
    reads them again: a heading there prints, and a command there runs."""
    from manuscript_guard.build.latex_check import check_latex

    _latex_paper(project, f"\\section{{The data, {SHARED[0]}/a}}")
    heading = f"\\contentsline {{section}}{{\\numberline {{1}}The data, {SHARED[0]}/a}}{{1}}{{}}"
    folder = project / "manuscript"
    (folder / "main.toc").write_text(f"{heading}%\n", encoding="utf-8")
    (folder / "main.aux").write_text(f"\\@writefile{{toc}}{{{heading}}}\n", encoding="utf-8")
    assert _in_latex(project) == []
    (folder / "main.aux").write_text(f"\\relax\n\\@writefile{{toc}}{{\\input{{{SHARED[0]}/a}}}}\n",
                                     encoding="utf-8")  # fmt: skip
    assert [(one.path.name, one.line) for one in check_latex(load_project(project)[0]).findings
            ] == [("main.aux", 2)]  # fmt: skip


@pytest.mark.skipif(not shutil.which("pandoc"), reason="pandoc is not installed")
def test_a_markdown_paper_that_says_where_its_data_are_is_written_out_as_latex(
    project: Path,
) -> None:
    """What pandoc makes of a name in the text, as code, in a link, a note, a table and a listing
    it colours, is no file TeX opens."""
    from manuscript_guard.build.latex_out import _pandoc, _refuse_typed

    there = f"{SHARED[0]}/reports.csv"
    text = (f"# The data, {there}\n\n## `{there}`\n\n## {there}, `{there}`\n\n"
            f"They are in {there}, `{there}`, *{there}*, **{there}** and "
            f"\"{there}\".[^1]\nSee [the folder]({there}), <file:{there}> or "
            f"[{there}]({there}).\n\n"
            f"[^1]: In {there}, {there}.\n\n| a | b |\n|---|---|\n| {there} | `{there}` |\n\n"
            f"```r\nd <- read.csv(\"{there}\") # {there}\n```\n\n```\n{there}\n```\n\n"
            f"- {there}\n\n{there}\n:   {there}\n")  # fmt: skip
    loaded = load_project(project)[0]
    whole = _pandoc(loaded, text, ["--standalone"])
    assert whole.count(COMPUTER) > 12
    _refuse_typed(loaded, whole)


def test_a_long_text_is_read_for_files_elsewhere_in_linear_time(assert_linear) -> None:
    """Whatever opens and never closes, and whatever could begin a name and does not."""
    name = f"{{{SHARED[0]}/a}}"
    for what, one in {"braces": "{", "commands": "\\a{", "quotes": '"', "verbatims":
                      "\\begin{verbatim}", "verbs": "\\verb|", "spaces": "\\a{= " + " " * 9,
                      "slashes": "\\a{//", "listings": "\\begin{lstlisting}",
                      "listings closed": "\\begin{lstlisting}{\\end{lstlisting}"}.items():
        assert_linear(lambda count, one=one: one * count + "\n" + name, files_named, 500, what)
