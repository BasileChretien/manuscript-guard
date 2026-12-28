"""Links from each table, figure and value to the script that made it (`build/code_links.py`).

Each repository here is a folder with a bare repository beside it as origin: the build reads
origin's branches as the last fetch saw them, and the address it writes is then set to one on
github.com that nothing ever opens. No test goes on the network.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from manuscript_guard.build.code_links import (
    Link,
    Repository,
    linker,
    made_by_the_build,
    repository_of,
)
from manuscript_guard.digests import source_bytes_match, source_digest
from manuscript_guard.docxtext import Block

PANDOC = shutil.which("pandoc") is not None
needs_pandoc = pytest.mark.skipif(not PANDOC, reason="pandoc is not installed")
#: The address origin is given once its branches are fetched: a user name and a token in it,
#: neither of which may reach anything the build writes.
REMOTE = "https://someone:t0ken-not-to-print@github.com/owner/paper.git"
SECRETS = ("someone", "t0ken-not-to-print")


@pytest.fixture(autouse=True)
def own_git(monkeypatch: pytest.MonkeyPatch) -> None:
    """git in each test's own folder, whatever repository the environment names: a hook
    running the suite sets GIT_DIR to its own. The suite's settings, which keep git from the
    file system monitor, stay (tests/conftest.py)."""
    for name in list(os.environ):
        if name.startswith("GIT_") and name != "GIT_CONFIG_GLOBAL":
            monkeypatch.delenv(name)


def git(root: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-c", "core.fsmonitor=false", "-c", "user.name=T", "-c",
         "user.email=t@example.org", "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false",
         *args],
        cwd=root, capture_output=True, text=True, check=True,
    )  # fmt: skip
    return done.stdout.strip()


def pushed(root: Path) -> str:
    """`root` made a repository, its files committed and pushed to a bare origin beside it,
    and origin's address then set to `REMOTE`; the commit."""
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "first")
    bare = root.parent / f"{root.name}-origin.git"
    git(root.parent, "init", "-q", "--bare", str(bare))
    git(root, "remote", "add", "origin", str(bare))
    git(root, "push", "-q", "origin", "main")
    git(root, "fetch", "-q", "origin")
    git(root, "remote", "set-url", "origin", REMOTE)
    return git(root, "rev-parse", "HEAD")


# ------------------------------------------------------------------------ the address


@pytest.mark.parametrize(
    ("remote", "host", "path"),
    [
        ("https://github.com/owner/paper.git", "github.com", "owner/paper"),
        ("https://github.com/owner/paper", "github.com", "owner/paper"),
        ("https://github.com/owner/paper.git/", "github.com", "owner/paper"),
        ("https://user:secret@github.com/owner/paper.git", "github.com", "owner/paper"),
        ("https://GitHub.com:443/owner/paper.git?x=1#y", "github.com", "owner/paper"),
        ("ssh://git@github.com/owner/paper.git", "github.com", "owner/paper"),
        ("ssh://git@github.com:22/owner/paper.git", "github.com", "owner/paper"),
        ("git@github.com:owner/paper.git", "github.com", "owner/paper"),
        ("git@gitlab.com:group/sub/paper.git", "gitlab.com", "group/sub/paper"),
        ("https://codeberg.org/owner/paper.git", "codeberg.org", "owner/paper"),
    ],
)
def test_a_remote_gives_the_host_and_the_path_and_nothing_else(remote, host, path) -> None:
    repository = repository_of(remote)
    assert repository == Repository(host, path)
    assert "secret" not in repository.address and "user" not in repository.address
    assert repository.address == f"https://{host}/{path}"


@pytest.mark.parametrize(
    "remote",
    [
        "https://example.org/owner/paper.git",  # another host
        "https://github.com/owner",  # no repository
        "https://github.com/owner/group/paper",  # GitHub nests nothing
        "https://github.com/owner/../paper",
        "https://github.com/owner/pa%20per",
        "file:///srv/paper.git",
        "/srv/paper.git",
        "C:/paper.git",
        "",
    ],
)
def test_a_remote_the_build_cannot_read_gives_no_repository(remote) -> None:
    assert repository_of(remote) is None


def test_each_host_writes_a_file_and_a_commit_its_own_way() -> None:
    sha = "a" * 40
    assert Repository("github.com", "o/r").file(sha, "analysis/fit model.py") == (
        f"https://github.com/o/r/blob/{sha}/analysis/fit%20model.py")  # fmt: skip
    assert Repository("gitlab.com", "g/s/r").file(sha, "a.R") == (
        f"https://gitlab.com/g/s/r/-/blob/{sha}/a.R")  # fmt: skip
    assert Repository("codeberg.org", "o/r").file(sha, "a.R") == (
        f"https://codeberg.org/o/r/src/commit/{sha}/a.R")  # fmt: skip
    assert Repository("gitlab.com", "g/r").commit(sha) == f"https://gitlab.com/g/r/-/commit/{sha}"


def test_a_script_held_with_other_line_endings_is_the_one_that_ran() -> None:
    lf = b"x = 1\nprint(x)\n"
    recorded = hashlib.sha256(lf).hexdigest()
    assert source_bytes_match("a.py", lf.replace(b"\n", b"\r\n"), recorded)
    assert not source_bytes_match("a.py", b"x = 2\nprint(x)\n", recorded)
    # A file whose line endings are content is compared as it is.
    assert not source_bytes_match("a.png", lf.replace(b"\n", b"\r\n"), recorded)


# ------------------------------------------------------------------------ which commit


def _scripted(tmp_path: Path) -> tuple[Path, str]:
    root = tmp_path / "work"
    (root / "analysis").mkdir(parents=True)
    (root / "analysis" / "fit.py").write_bytes(b"print('fit')\n")
    return root, pushed(root)


def test_a_script_is_linked_at_the_commit_it_ran_at(tmp_path: Path) -> None:
    root, sha = _scripted(tmp_path)
    digest = source_digest(root / "analysis" / "fit.py")
    link = linker(root).link("analysis/fit.py", digest, sha)
    assert link == Link("analysis/fit.py", sha,
                        f"https://github.com/owner/paper/blob/{sha}/analysis/fit.py",
                        f"https://github.com/owner/paper/commit/{sha}")  # fmt: skip


def test_an_unknown_or_unpushed_commit_falls_back_to_head(tmp_path: Path) -> None:
    root, sha = _scripted(tmp_path)
    digest = source_digest(root / "analysis" / "fit.py")
    unknown = "f" * 40
    assert linker(root).link("analysis/fit.py", digest, unknown).sha == sha
    # A commit made and never pushed, which holds the same script, is passed over for HEAD
    # only once HEAD is pushed; here HEAD is that commit, so there is no link.
    (root / "notes.txt").write_text("n\n", encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "local")
    local = git(root, "rev-parse", "HEAD")
    said = linker(root).link("analysis/fit.py", digest, local)
    assert said == f"commit {local[:9]} is on no branch of origin"


def test_a_script_run_before_its_commit_is_linked_at_head(tmp_path: Path) -> None:
    """Edited, run, and committed after: the commit recorded when it ran holds the older
    script, and HEAD the one that ran."""
    root, sha = _scripted(tmp_path)
    script = root / "analysis" / "fit.py"
    script.write_bytes(b"print('fit, changed')\n")
    digest = source_digest(script)
    git(root, "commit", "-q", "-am", "the script as it ran")
    git(root, "push", "-q", str(root.parent / "work-origin.git"), "main")
    git(root, "fetch", "-q", str(root.parent / "work-origin.git"), "+main:refs/remotes/origin/main")
    head = git(root, "rev-parse", "HEAD")
    assert linker(root).link("analysis/fit.py", digest, sha).sha == head


def test_a_script_changed_after_it_ran_gets_no_link(tmp_path: Path) -> None:
    """What ran was edited, run, and never committed: no commit holds it, so neither the
    recorded commit nor HEAD is linked, and the reason names both."""
    root, sha = _scripted(tmp_path)
    script = root / "analysis" / "fit.py"
    script.write_bytes(b"print('fit, changed')\n")
    said = linker(root).link("analysis/fit.py", source_digest(script), sha)
    assert said == f"at commit {sha[:9]} the script is not the one that ran"


def test_no_link_without_a_digest_a_remote_or_a_path_the_build_follows(tmp_path: Path) -> None:
    root, sha = _scripted(tmp_path)
    digest = source_digest(root / "analysis" / "fit.py")
    assert "digested" in linker(root).link("analysis/fit.py", None, sha)
    assert "does not follow" in linker(root).link("../fit.py", digest, sha)
    git(root, "remote", "set-url", "origin", "https://example.org/owner/paper.git")
    assert "github.com, gitlab.com or codeberg.org" in linker(root).link(
        "analysis/fit.py", digest, sha)  # fmt: skip
    git(root, "remote", "remove", "origin")
    assert "no remote named origin" in linker(root).link("analysis/fit.py", digest, sha)


def test_a_project_in_a_folder_of_the_repository_is_linked_by_the_whole_path(
    tmp_path: Path,
) -> None:
    root = tmp_path / "work"
    paper = root / "papers" / "first"
    (paper / "analysis").mkdir(parents=True)
    (paper / "analysis" / "fit.py").write_bytes(b"print('fit')\n")
    sha = pushed(root)
    link = linker(paper).link("analysis/fit.py", source_digest(paper / "analysis" / "fit.py"),
                              sha)  # fmt: skip
    assert link.url.endswith(f"/blob/{sha}/papers/first/analysis/fit.py")


def test_a_figure_with_no_record_of_drawing_gets_no_link(tmp_path: Path) -> None:
    from types import SimpleNamespace

    from manuscript_guard.build.code_links import CodeLinks

    root, _sha = _scripted(tmp_path)
    figure = root / "figures" / "plot.png"
    figure.parent.mkdir()
    figure.write_bytes(b"not drawn by a script that said so")
    links = CodeLinks(SimpleNamespace(root=root), SimpleNamespace(), linker(root))
    assert links.figure("plot", figure, "main.md", 3, False) is None
    assert links.items[0].link == "no record of what drew it (render.record or mg_record)"


def test_import_leaves_out_only_the_build_s_own_link_paragraph() -> None:
    assert made_by_the_build(Block(text="Code", style="code link"))
    assert not made_by_the_build(Block(text="Code, and a sentence", style="code link"))
    assert not made_by_the_build(Block(text="Code", style="body text"))
    assert not made_by_the_build(Block(names=("mg-p-x",), text="Code", style="code link"))


# ------------------------------------------------------------------------ the build


def _linked(project: Path) -> str:
    with (project / "paper.yaml").open("a", encoding="utf-8") as paper:
        paper.write("\ncode_links: true\n")
    return pushed(project)


def _document(path: Path) -> tuple[str, str]:
    with zipfile.ZipFile(path) as docx:
        return (docx.read("word/document.xml").decode("utf-8"),
                docx.read("word/_rels/document.xml.rels").decode("utf-8"))  # fmt: skip


def _code_paragraphs(xml: str) -> int:
    return len(re.findall(r'<w:pStyle w:val="CodeLink"\s*/>', xml))


@needs_pandoc
def test_the_build_links_each_table_and_figure_and_writes_the_page(project: Path,
                                                                   capsys) -> None:  # fmt: skip
    from manuscript_guard.cli import main

    sha = _linked(project)
    assert main(["build", str(project), "--offline"]) == 0
    said = capsys.readouterr().out
    assert "follow the links only once https://github.com/owner/paper is public" in said
    xml, rels = _document(project / "build" / "manuscript.docx")
    with zipfile.ZipFile(project / "build" / "manuscript.docx") as docx:
        styles = docx.read("word/styles.xml").decode("utf-8")
    assert styles.count('w:styleId="CodeLink"') == 1
    # Round 1 of #1116: Enter after a link starts body text, not another link.
    style = styles[styles.index('w:styleId="CodeLink"'):]
    assert re.search(r'<w:next w:val="BodyText"\s*/>', style[: style.index("</w:style>")])
    # The example places two tables and a figure in the main text.
    assert _code_paragraphs(xml) == 3
    assert f"https://github.com/owner/paper/blob/{sha}/figures/forest.py" in rels
    assert f"https://github.com/owner/paper/blob/{sha}/analysis/01_disproportionality.py" in rels
    supplement, _ = _document(project / "build" / "supplementary.docx")
    assert _code_paragraphs(supplement) >= 1
    page = (project / "build" / "code-links.html").read_text(encoding="utf-8")
    assert "<script" not in page
    assert f">{sha[:9]}<" in page
    assert "(synthetic)" in page
    for secret in SECRETS:
        assert secret not in page and secret not in xml and secret not in rels
    # Every value bound in the text has its row: the page's count is the namespace's.
    rows = re.findall(r"<tr><td>(Value|Table|Figure) ", page)
    assert rows.count("Figure") == 1 and rows.count("Table") >= 3 and rows.count("Value") > 20


@needs_pandoc
def test_the_page_lists_the_files_in_the_order_the_document_prints_them(project: Path) -> None:
    """Round 1 of #1116: the page took the files in the order of their paths, so a file named
    `01_intro.md` came before `main.md`, which the document prints first."""
    from manuscript_guard.cli import main

    _linked(project)
    (project / "manuscript" / "01_intro.md").write_text(
        "# Introduction\n\nThe cohort held {{results.cohort.n_reports}} reports.\n",
        encoding="utf-8")  # fmt: skip
    main(["build", str(project), "--offline", "--skip-checks"])
    page = (project / "build" / "code-links.html").read_text(encoding="utf-8")
    assert "<code>01_intro.md:" in page
    assert page.index("<code>main.md:") < page.index("<code>01_intro.md:")


def test_git_fetches_nothing_and_asks_nothing(tmp_path: Path, monkeypatch) -> None:
    """Round 1 of #1116: in a partial clone, `cat-file` fetched a missing object from the
    remote, and a prompt for a password held the build until git's limit. Git runs with
    lazy fetching off, no terminal prompt and nothing on its standard input."""
    from manuscript_guard.build import code_links

    seen = {}

    def run(arguments, **options):
        seen.update(options)
        return subprocess.CompletedProcess(arguments, 0, b"", b"")

    monkeypatch.setattr(code_links.subprocess, "run", run)
    code_links.Git(tmp_path)._run("rev-parse", "HEAD")
    assert seen["stdin"] is subprocess.DEVNULL
    assert seen["env"]["GIT_NO_LAZY_FETCH"] == "1"
    assert seen["env"]["GIT_TERMINAL_PROMPT"] == "0"
    assert seen["timeout"] == code_links.GIT_SECONDS


@needs_pandoc
def test_the_page_is_the_same_bytes_on_a_second_build(project: Path) -> None:
    from manuscript_guard.cli import main

    _linked(project)
    assert main(["build", str(project), "--offline"]) == 0
    first = (project / "build" / "code-links.html").read_bytes()
    assert main(["build", str(project), "--offline"]) == 0
    assert (project / "build" / "code-links.html").read_bytes() == first


@needs_pandoc
def test_a_script_run_with_changes_never_committed_gets_no_link(project: Path) -> None:
    """The analysis edited and run again, the edit committed nowhere: what it wrote is linked
    to nothing, and the page says why. The figure, drawn by its own script, keeps its link."""
    from manuscript_guard.cli import main

    sha = _linked(project)
    script = project / "analysis" / "01_disproportionality.py"
    script.write_text(script.read_text(encoding="utf-8") + "\n# run once more\n",
                      encoding="utf-8")  # fmt: skip
    done = subprocess.run([sys.executable, str(script)], cwd=project, capture_output=True,
                          text=True, check=False)  # fmt: skip
    assert done.returncode == 0, done.stderr
    assert main(["build", str(project), "--offline"]) == 0
    xml, rels = _document(project / "build" / "manuscript.docx")
    assert "01_disproportionality.py" not in rels
    assert _code_paragraphs(xml) == 1  # the figure's
    page = (project / "build" / "code-links.html").read_text(encoding="utf-8")
    assert f"at commit {sha[:9]} the script is not the one that ran" in page


@needs_pandoc
def test_a_program_is_told_the_links_open_only_once_the_repository_is_public(
    project: Path, capsys
) -> None:
    """`build --json`: the page is among what was built, and the sentence among what comes
    before the paper is sent."""
    import json

    from manuscript_guard.cli import main

    _linked(project)
    assert main(["build", str(project), "--offline", "--json"]) == 0
    said = json.loads(capsys.readouterr().out)
    assert said["sendable"] and "code-links" in [one["kind"] for one in said["built"]]
    (before,) = said["before_sending"]
    assert before["code"] == "repository-public"
    assert "only once https://github.com/owner/paper is public" in before["says"]
    assert not [secret for secret in SECRETS if secret in json.dumps(said)]


@needs_pandoc
def test_a_blind_review_gets_no_link_and_no_page(project: Path, capsys) -> None:
    from manuscript_guard.cli import main

    _linked(project)
    assert main(["build", str(project), "--offline"]) == 0
    assert (project / "build" / "code-links.html").is_file()
    profile = project / "profiles" / "journals" / "demo-journal.yaml"
    profile.write_text(profile.read_text(encoding="utf-8") + "\nblinding: double\n",
                       encoding="utf-8")  # fmt: skip
    capsys.readouterr()
    main(["build", str(project), "--offline"])  # the blind check has its own say
    said = capsys.readouterr().out
    xml, rels = _document(project / "build" / "manuscript.docx")
    assert _code_paragraphs(xml) == 0 and "github.com/owner" not in rels
    assert not (project / "build" / "code-links.html").exists()
    assert "no code links: the journal's review is blind" in said


@needs_pandoc
@pytest.mark.parametrize("writes_none", ["submit --document", "build --annotated",
                                         "build --latex"])  # fmt: skip
def test_a_build_that_writes_no_page_removes_one_where_the_review_is_blind(
    project: Path, monkeypatch, writes_none: str
) -> None:
    """Rounds 1 and 2 of #1116: a build that writes no page, `submit --document`, the
    annotated build and the LaTeX output, left the page an earlier build wrote, naming the
    repository, once the review had become blind."""
    import shutil

    from manuscript_guard import cli
    from manuscript_guard.cli import main

    _linked(project)
    assert main(["build", str(project), "--offline"]) == 0
    page = project / "build" / "code-links.html"
    assert page.is_file()
    returned = project / "returned.docx"
    shutil.copyfile(project / "build" / "manuscript.docx", returned)
    profile = project / "profiles" / "journals" / "demo-journal.yaml"
    profile.write_text(profile.read_text(encoding="utf-8") + "\nblinding: double\n",
                       encoding="utf-8")  # fmt: skip
    # What the LaTeX output compiles is not what this holds to; the page goes before it.
    monkeypatch.setattr(cli, "_build_markdown_latex", lambda *arguments: 0)
    command, option = writes_none.split()
    extra = ["--document", str(returned)] if option == "--document" else [option]
    main([command, str(project), "--offline", "--skip-checks", *extra])
    assert not page.exists()


@needs_pandoc
def test_the_submission_pack_and_the_preprint_carry_the_links(project: Path) -> None:
    """Basile, 2026-12-16: the journal's pack and the preprint are linked as the build is,
    and `submit` writes the page too."""
    from manuscript_guard.cli import main

    sha = _linked(project)
    assert main(["submit", str(project), "--offline"]) == 0
    xml, rels = _document(project / "build" / "submission" / "manuscript.docx")
    assert _code_paragraphs(xml) == 3
    assert f"https://github.com/owner/paper/blob/{sha}/figures/forest.py" in rels
    assert (project / "build" / "code-links.html").is_file()
    supplement, _ = _document(project / "build" / "submission" / "supplementary.docx")
    assert _code_paragraphs(supplement) >= 1

    (project / "build" / "code-links.html").unlink()
    assert main(["deposit", str(project), "--target", "medrxiv", "--bundle", "preprint"]) == 0
    bundle = project / "build" / "deposit" / "medrxiv-preprint" / "manuscript.docx"
    xml, rels = _document(bundle)
    assert _code_paragraphs(xml) == 3
    assert f"https://github.com/owner/paper/blob/{sha}/figures/forest.py" in rels
    assert (project / "build" / "code-links.html").is_file()


@needs_pandoc
def test_without_the_setting_the_build_writes_no_link(project: Path) -> None:
    from manuscript_guard.cli import main

    pushed(project)
    assert main(["build", str(project), "--offline"]) == 0
    xml, rels = _document(project / "build" / "manuscript.docx")
    assert _code_paragraphs(xml) == 0 and "github.com" not in rels
    assert not (project / "build" / "code-links.html").exists()
    # Nor the style of one: the document is the one built before there were links.
    with zipfile.ZipFile(project / "build" / "manuscript.docx") as docx:
        assert "CodeLink" not in docx.read("word/styles.xml").decode("utf-8")


@needs_pandoc
def test_import_reads_the_links_as_the_build_s_and_not_as_edits(project: Path, capsys) -> None:
    """A document sent back as it was, and one with a link deleted: import has nothing to
    say of either. Text written in the link's paragraph is still read as an edit."""
    from manuscript_guard.cli import main

    _linked(project)
    assert main(["build", str(project), "--offline"]) == 0
    built = project / "build" / "manuscript.docx"
    returned = project.parent / "returned.docx"
    shutil.copy(built, returned)
    capsys.readouterr()
    main(["import", str(returned), str(project)])
    assert "+ Code" not in capsys.readouterr().out

    deleted = project.parent / "deleted.docx"
    _rewritten(built, deleted, lambda xml: re.sub(
        r'<w:p><w:pPr><w:pStyle w:val="CodeLink"\s*/>.*?</w:p>', "", xml, count=1,
        flags=re.S))  # fmt: skip
    capsys.readouterr()
    main(["import", str(deleted), str(project)])
    said = capsys.readouterr().out
    assert "Code" not in re.findall(r"^\s+[-+] (.*)$", said, re.M)

    typed = project.parent / "typed.docx"
    _rewritten(built, typed, lambda xml: xml.replace(">Code<", ">Code, see also<", 1))
    capsys.readouterr()
    main(["import", str(typed), str(project)])
    assert "+ Code, see also" in capsys.readouterr().out


def _rewritten(source: Path, target: Path, change) -> None:
    with zipfile.ZipFile(source) as zin, zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "word/document.xml":
                data = change(data.decode("utf-8")).encode("utf-8")
            zout.writestr(item, data)


_LATEX = shutil.which("latexmk") and shutil.which("pdflatex")


def _uncompiled(monkeypatch) -> None:
    """LaTeX left out: each document "compiled" to the PDF the folder would hold."""
    from manuscript_guard import cli
    from manuscript_guard.build import latex_pack
    from manuscript_guard.build.latex import Compiled

    monkeypatch.setattr(latex_pack, "_alone", lambda project, folder, written, *rest, **named:
                        [Compiled(folder / f"{name}.pdf") for name in written])  # fmt: skip
    monkeypatch.setattr(cli, "_pdfs_built", lambda *arguments: 0)


def _captioned(project: Path) -> None:
    """The example's figure given a caption, a paragraph after it."""
    manuscript = project / "manuscript" / "main.md"
    text = manuscript.read_text(encoding="utf-8")
    assert text.count("{{figure.forest}}\n") == 1
    manuscript.write_text(text.replace("{{figure.forest}}\n", "{{figure.forest}}\n\n"
                                       "Figure 1. The estimate and its interval.\n"),
                          encoding="utf-8")  # fmt: skip


@needs_pandoc
def test_the_latex_output_of_a_markdown_manuscript_carries_the_links(
    project: Path, monkeypatch
) -> None:
    """`build --latex` writes each link as pandoc's `\\href`, a figure's after its caption,
    and the page; the check that pandoc's LaTeX prints the Markdown's digits passes, though
    the name of a commit holds digits and a figure's address stands beside its alternative
    text (`_FIGURE`)."""
    from manuscript_guard.cli import main

    _captioned(project)
    sha = _linked(project)
    _uncompiled(monkeypatch)
    assert main(["build", str(project), "--latex", "--skip-checks"]) == 0
    written = (project / "build" / "latex" / "submission" / "manuscript.tex").read_text(
        encoding="utf-8")  # fmt: skip
    figure = f"\\href{{https://github.com/owner/paper/blob/{sha}/figures/forest.py}}{{Code}}"
    table = (f"\\href{{https://github.com/owner/paper/blob/{sha}/analysis/"
             "01_disproportionality.py}{Code}")  # fmt: skip
    assert written.count(figure) == 1 and written.count(table) >= 1
    assert "mg-code" not in written
    # After the caption, which follows the figure, and before what follows it; the caption
    # opens with the label the build gives each paragraph.
    assert re.search(r"\\includegraphics[^\n]*\n\n[^\n]*Figure 1\. The estimate and its "
                     r"interval\.\n\n" + re.escape(figure) + "\n", written)  # fmt: skip
    supplement = (project / "build" / "latex" / "submission" / "supplementary.tex").read_text(
        encoding="utf-8")  # fmt: skip
    assert "\\href{https://github.com/owner/paper/blob/" in supplement
    page = (project / "build" / "code-links.html").read_text(encoding="utf-8")
    assert f">{sha[:9]}<" in page


@needs_pandoc
def test_the_latex_output_without_the_setting_is_the_one_built_before(
    project: Path, monkeypatch
) -> None:
    """The filter `build --latex` now runs places links and changes nothing else: a caption
    after a figure, which it wraps for Word's style, among it (round 1 of #1121)."""
    from manuscript_guard.build import latex_out
    from manuscript_guard.build.document import FIGURE_CAPTION_LUA
    from manuscript_guard.cli import main

    _captioned(project)
    _uncompiled(monkeypatch)
    assert main(["build", str(project), "--latex", "--skip-checks"]) == 0
    folder = project / "build" / "latex" / "submission"
    with_filter = {name: (folder / name).read_text(encoding="utf-8")
                   for name in ("manuscript.tex", "supplementary.tex")}  # fmt: skip
    # The same build, its pandoc calls given without the filter: a stand-in for subprocess's
    # `run`, which the module calls by its module's name.
    filtered, real, seen = f"--lua-filter={FIGURE_CAPTION_LUA.resolve()}", subprocess.run, []

    def run(command, *arguments, **named):
        if isinstance(command, list) and command[1:5] == ["-f", "markdown", "-t", "latex"]:
            seen.append(filtered in command)
            command = [one for one in command if one != filtered]
        return real(command, *arguments, **named)

    monkeypatch.setattr(latex_out.subprocess, "run", run)
    assert main(["build", str(project), "--latex", "--skip-checks"]) == 0
    assert seen and all(seen)
    for name, text in with_filter.items():
        assert (folder / name).read_text(encoding="utf-8") == text
    assert not (project / "build" / "code-links.html").exists()


def _latex_manuscript(project: Path) -> None:
    shutil.rmtree(project / "manuscript")
    shutil.copytree(Path(__file__).parent / "data" / "latex" / "manuscript",
                    project / "manuscript")  # fmt: skip


def test_the_page_of_a_latex_manuscript_lists_what_tex_prints_in_its_order(project: Path) -> None:
    """A manuscript written in LaTeX gets the page, its rows in the order TeX prints them: a
    file it inputs between the lines before the `\\input` and those after, once, where TeX
    first reads it, as a later `\\input` may reach it, the author's package where it is loaded,
    in the supplement too, and nothing in a comment, in a `verbatim` block, which TeX prints as
    it is written, after the `\\endinput` a file stops at, or in a file only an `\\input` past
    it reaches (rounds 1 to 4 of #1121). Its documents carry no link (Known gaps)."""
    from manuscript_guard.build.code_links import latex_code_links
    from manuscript_guard.contracts import load_namespace, load_project

    _latex_manuscript(project)
    main_tex = project / "manuscript" / "main.tex"
    text = main_tex.read_text(encoding="utf-8")
    at = text.index("The reporting odds ratio was")
    unprinted = ("\\input{between}\n\\mg{results.case.n_cases}\n\\input{late}\n\\input{twice}\n"
                 "% \\mg{results.ror.ci_low}\n"
                 "\\begin{verbatim}\n\\mg{results.ror.ci_low}\n\\end{verbatim}\n")
    main_tex.write_text(text[:at] + unprinted + text[at:], encoding="utf-8", newline="")
    (project / "manuscript" / "between.tex").write_text(
        "Over \\mg{results.cohort.n_years} years.\n\\endinput\n\\mg{results.ror.ci_low}\n"
        "\\input{past}\n\\input{twice}\n", encoding="utf-8")  # fmt: skip
    (project / "manuscript" / "past.tex").write_text("\\mg{results.ror.point}\n", encoding="utf-8")
    # Reached by `late.tex`, which the tree reads after `between.tex` stopped before it.
    (project / "manuscript" / "late.tex").write_text("\\input{twice}\n", encoding="utf-8")
    (project / "manuscript" / "twice.tex").write_text("\\mg{results.case.n_cases}\n",
                                                      encoding="utf-8")  # fmt: skip
    (project / "manuscript" / "unused.sty").write_text("\\mg{results.ror.point}\n",
                                                       encoding="utf-8")  # fmt: skip
    # Its binding past where the text's first stands in main.tex: placed by its own offset,
    # it would come after it.
    (project / "manuscript" / "mine.sty").write_text(
        "%" * 4000 + "\n\\newcommand{\\cohortyears}{\\mg{results.cohort.n_years}}\n",
        encoding="utf-8")  # fmt: skip
    text_with_package = main_tex.read_text(encoding="utf-8").replace(
        "\\usepackage{mgvalues}", "\\usepackage{mgvalues}\n\\usepackage{mine}", 1)
    main_tex.write_text(text_with_package, encoding="utf-8", newline="")
    between = text_with_package[: text_with_package.index(unprinted)].count("\n") + 2
    supplement_tex = project / "manuscript" / "supplementary" / "main.tex"
    (project / "manuscript" / "supplementary" / "extra.sty").write_text(
        "\\newcommand{\\years}{\\mg{results.cohort.n_years}}\n", encoding="utf-8")
    supplement_tex.write_text(supplement_tex.read_text(encoding="utf-8").replace(
        "\\usepackage{mgvalues}", "\\usepackage{mgvalues}\n\\usepackage{extra}\n"
        "\\usepackage{extra}", 1),
        encoding="utf-8", newline="")  # fmt: skip
    sha = _linked(project)
    loaded, _report = load_project(project)
    _namespace, results, _literature, _ = load_namespace(loaded)
    links = latex_code_links(loaded, results)
    assert links is not None and links.in_order
    main = [(item.kind, item.key, item.file) for item in links.items if not item.supplementary]
    assert main.index(("value", "case.n_cases", "main.tex")) \
        < main.index(("value", "cohort.n_years", "between.tex")) \
        < main.index(("value", "ror.point", "main.tex"))  # fmt: skip
    assert ("figure", "forest", "main.tex") in main
    files = {file for _kind, _key, file in main}
    assert "past.tex" not in files and "unused.sty" not in files
    # Where `late.tex` inputs it, after what stands between the two inputs, and once, though
    # main.tex inputs it again.
    rows = [(item.key, item.file, item.line) for item in links.items if not item.supplementary]
    twice = rows.index(("case.n_cases", "twice.tex", 1))
    assert rows[twice - 2 : twice] == [("cohort.n_years", "between.tex", 1),
                                       ("case.n_cases", "main.tex", between)]  # fmt: skip
    assert sum(file == "twice.tex" for _key, file, _line in rows) == 1
    # The package's binding where `\\usepackage` loads it, before the text.
    assert main[0] == ("value", "cohort.n_years", "mine.sty")
    assert [key for _kind, key, file in main if file == "between.tex"] == ["cohort.n_years"]
    assert ("table", "baseline", "main.tex") in main
    # Neither the comment's binding nor the verbatim block's is a row; those TeX prints are.
    assert sum(key == "ror.ci_low" for _kind, key, _file in main) \
        == text.count("\\mg{results.ror.ci_low}") > 0  # fmt: skip
    supplement = [(item.kind, item.key, item.file) for item in links.items if item.supplementary]
    assert ("table", "outcome_codes", "supplementary/main.tex") in supplement
    # Loaded twice, which LaTeX loads once.
    assert supplement[0] == ("value", "cohort.n_years", "supplementary/extra.sty")
    assert sum(file == "supplementary/extra.sty" for _kind, _key, file in supplement) == 1
    assert links.linked() == len([item for item in links.items if item.link is not None
                                  and not isinstance(item.link, str)])  # fmt: skip
    assert any(sha in getattr(item.link, "url", "") for item in links.items)
    # The page keeps that order, where it sorts a Markdown build's files by name.
    from manuscript_guard.build.code_links_page import page

    written = page(links, None)
    inputs = written.index("<code>between.tex:")
    assert written.index("<code>main.tex:") < inputs < written.rindex("<code>main.tex:")


def test_the_build_and_the_submission_of_a_latex_manuscript_write_the_page(
    project: Path, monkeypatch
) -> None:
    from types import SimpleNamespace

    from manuscript_guard import cli
    from manuscript_guard.build import latex, latex_pack
    from manuscript_guard.cli import main

    _latex_manuscript(project)
    sha = _linked(project)
    page = project / "build" / "code-links.html"
    monkeypatch.setattr(latex, "build_latex", lambda *arguments, **named: [])
    monkeypatch.setattr(cli, "_pdfs_built", lambda *arguments: 0)
    assert main(["build", str(project), "--skip-checks"]) == 0
    assert f">{sha[:9]}<" in page.read_text(encoding="utf-8")
    page.unlink()
    # The pack refused for what LaTeX left undefined, which this stand-in says it left.
    monkeypatch.setattr(latex_pack, "pack_latex", lambda *arguments, **named:
                        SimpleNamespace(undefined=("citation x",), files=()))  # fmt: skip
    main(["submit", str(project), "--skip-checks"])
    assert f">{sha[:9]}<" in page.read_text(encoding="utf-8")
