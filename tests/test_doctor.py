"""`manuscript-guard doctor`: what it finds, what it says the project needs, the one command it
gives for each system, and what `--install` does once, and only once, the person types yes.

Every test hands in its own machine (`probe.Machine`): its PATH, the programs on it and what
each prints, Zotero's answers and the files that exist. Nothing here runs a real program,
opens a connection or installs anything.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from manuscript_guard import doctor, pdf_program
from manuscript_guard.cli import main
from manuscript_guard.contracts._schema import load_schema
from manuscript_guard.doctor import install as installing
from manuscript_guard.doctor import pieces, planning, probe, quarto, say
from manuscript_guard.lookup.http import Response
from manuscript_guard.zotero import client

ROOT = Path(__file__).resolve().parent.parent
POPPLER_SAYS = "pdftotext version 26.09.0\nCopyright 2005-2026 The Poppler Developers\n"
XPDF_SAYS = "pdftotext version 4.00\nCopyright 1996-2017 Glyph & Cog, LLC\n"


class Ran:
    """A `subprocess.run` that answers from a table and records every call."""

    def __init__(self, answers: dict[str, str] | None = None, *, code: int = 0):
        self.answers = answers or {}
        self.code = code
        self.calls: list[list[str]] = []

    def __call__(self, argv, **kwargs):
        assert "timeout" in kwargs, f"{argv[0]} was run without a time limit"
        self.calls.append(list(argv))
        said = next((text for key, text in self.answers.items() if key in argv[0]), "")
        return subprocess.CompletedProcess(argv, self.code, stdout=said, stderr="")


def _machine(tmp_path: Path, *, system: str = probe.LINUX, programs: dict | None = None,
             answers: dict | None = None, env: dict | None = None, files=(),
             ping: bool = False, bbt: str = client.READY, modules=(), run=None) -> probe.Machine:
    programs = dict(programs or {})
    files = {Path(path) for path in files}

    def exists(path: Path) -> bool:
        return Path(path) in files or (str(path).startswith(str(tmp_path)) and path.exists())

    return probe.Machine(
        system=system, which=programs.get, run=run or Ran(answers), env=dict(env or {}),
        home=tmp_path / "home", exists=exists, zotero_ping=lambda: ping,
        better_bibtex=lambda: bbt, has_module=lambda name: name in modules,
    )


def _never(*_args, **_kwargs):
    raise AssertionError("a program was run")


# ---------------------------------------------------------------------------- the pieces


def test_every_piece_says_what_it_unlocks_and_where_it_comes_from() -> None:
    for piece in pieces.PIECES:
        assert piece.unlocks and piece.without and piece.page.startswith("https://"), piece.key
        assert piece.when in pieces.CONDITIONS, piece.key
        installable = piece.winget or piece.brew or piece.cask or piece.apt or piece.by_hand
        assert installable or piece.key == "r-packages", piece.key
        assert all(name.count(".") >= 1 for name in piece.winget), piece.key
        # `next` lists the short names, one after another, in a sentence.
        assert not any(mark in piece.label for mark in (":", ",", " and ")), piece.key


def test_install_md_prints_the_table_of_every_piece() -> None:
    """The commands per system are the tool's own list, so the page cannot drift from it."""
    page = (ROOT / "docs" / "install.md").read_text(encoding="utf-8")
    assert pieces.markdown_table() in page, (
        "docs/install.md must hold manuscript_guard.doctor.pieces.markdown_table() as it is; "
        "paste it again:\n" + pieces.markdown_table())


def test_the_readme_says_to_run_doctor_after_installing() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    install = readme.split("## Install", 1)[1].split("\n## ", 1)[0]
    assert "manuscript-guard doctor" in install


# ---------------------------------------------------------------------------- finding


def test_pandoc_is_found_with_its_version_and_missing_without_it(tmp_path) -> None:
    found = probe._which(_machine(tmp_path, programs={"pandoc": "/bin/pandoc"},
                                  answers={"pandoc": "pandoc 3.14\nFeatures: +lua\n"}),
                         "pandoc", "pandoc", quick=False)  # fmt: skip
    assert (found.state, found.said) == (probe.FOUND, "pandoc 3.14 at /bin/pandoc")
    assert probe._which(_machine(tmp_path), "pandoc", "pandoc", False).state == probe.MISSING


def test_latex_wants_latexmk_and_pdflatex(tmp_path) -> None:
    partial = probe._latex(_machine(tmp_path, programs={"pdflatex": "/tex/pdflatex"}))
    assert partial.state == probe.PARTIAL and "latexmk" in partial.said
    both = probe._latex(_machine(tmp_path, programs={"pdflatex": "/p", "latexmk": "/l"}))
    assert both.state == probe.FOUND


@pytest.mark.parametrize(("state", "expected"), [
    (client.READY, probe.FOUND), (client.KEYS_MISSING, probe.FOUND),
    (client.BUSY, probe.FOUND), (client.NO_BETTER_BIBTEX, probe.MISSING),
])  # fmt: skip
def test_a_running_zotero_is_asked_whether_better_bibtex_answers(tmp_path, state, expected):
    zotero, bbt = probe._zotero(_machine(tmp_path, ping=True, bbt=state))
    assert zotero.state == probe.FOUND and bbt.state == expected


def test_a_closed_zotero_is_found_where_it_is_installed_and_better_bibtex_in_its_profile(
        tmp_path) -> None:  # fmt: skip
    programs = tmp_path / "Program Files"
    roaming = tmp_path / "Roaming"
    extension = roaming / "Zotero" / "Zotero" / "Profiles" / "ab12.default" / "extensions"
    extension.mkdir(parents=True)
    (extension / f"{probe.BETTER_BIBTEX_ID}.xpi").write_bytes(b"PK\x03\x04")
    machine = _machine(tmp_path, system=probe.WINDOWS,
                       env={"PROGRAMFILES": str(programs), "APPDATA": str(roaming)},
                       files=[programs / "Zotero" / "zotero.exe"])  # fmt: skip
    zotero, bbt = probe._zotero(machine)
    assert zotero.state == probe.FOUND and "not running" in zotero.said
    assert bbt.state == probe.FOUND
    (extension / f"{probe.BETTER_BIBTEX_ID}.xpi").unlink()
    assert probe._zotero(machine)[1].state == probe.MISSING


def test_a_flatpak_zotero_s_profile_is_looked_in_too(tmp_path) -> None:
    profiles = tmp_path / "home" / ".var" / "app" / "org.zotero.Zotero" / ".zotero" / "zotero"
    extension = profiles / "ab12.default" / "extensions"
    extension.mkdir(parents=True)
    (extension / f"{probe.BETTER_BIBTEX_ID}.xpi").write_bytes(b"PK\x03\x04")
    machine = _machine(tmp_path, files=[Path("/var/lib/flatpak/app/org.zotero.Zotero")])
    zotero, bbt = probe._zotero(machine)
    assert zotero.state == bbt.state == probe.FOUND
    (extension / f"{probe.BETTER_BIBTEX_ID}.xpi").unlink()
    assert ".var" in probe._zotero(machine)[1].said


def test_no_zotero_anywhere_is_missing_with_better_bibtex(tmp_path) -> None:
    zotero, bbt = probe._zotero(_machine(tmp_path))
    assert (zotero.state, bbt.state) == (probe.MISSING, probe.MISSING)
    assert "Zotero first" in bbt.said


def test_a_poppler_after_xpdf_on_path_is_the_one_asked_for_each_word_s_place(tmp_path) -> None:
    """Git for Windows puts Xpdf's pdftotext first in its shell; the tool asks a poppler later
    on PATH for each word's place (`pdf_program.placing`), so doctor names it and asks nothing
    to be set."""
    xpdf, poppler = tmp_path / "git" / "pdftotext.exe", tmp_path / "miktex" / "pdftotext.exe"
    machine = _machine(
        tmp_path, system=probe.WINDOWS, programs={"pdftotext": str(xpdf)},
        answers={str(xpdf): XPDF_SAYS, str(poppler): POPPLER_SAYS},
        env={"PATH": os.pathsep.join([str(xpdf.parent), str(poppler.parent)])},
        files=[xpdf, poppler, poppler.parent / "pdftoppm.exe", poppler.parent / "pdfinfo.exe"],
    )
    seen = probe._poppler(machine, quick=False)
    assert (seen.state, seen.path, seen.fix) == (probe.FOUND, str(poppler), None)


def test_quick_doctor_names_no_pdftotext_as_the_one_used_among_several(tmp_path) -> None:
    """Quick, doctor runs nothing, so it cannot say which of several the tool reads with."""
    xpdf, poppler = tmp_path / "git" / "pdftotext.exe", tmp_path / "miktex" / "pdftotext.exe"
    machine = _machine(tmp_path, system=probe.WINDOWS, programs={"pdftotext": str(xpdf)},
                       env={"PATH": os.pathsep.join([str(xpdf.parent), str(poppler.parent)])},
                       files=[xpdf, poppler], run=_never)  # fmt: skip
    seen = probe._poppler(machine, quick=True)
    assert seen.state == probe.FOUND
    assert seen.said == (f"pdftotext found at {xpdf}, and 1 more; which reads PDFs is asked of "
                         "each when one is read")  # fmt: skip


class Failing(Ran):
    """`Ran`, but the programs named by `failing` cannot read a PDF: each fails as given."""

    def __init__(self, answers: dict[str, str], failing: dict[str, int | Exception]):
        super().__init__(answers)
        self.failing = failing

    def __call__(self, argv, **kwargs):
        done = super().__call__(argv, **kwargs)
        how = next((how for key, how in self.failing.items() if key in argv[0]), None)
        if how is None or argv[1:] == ["-v"]:
            return done
        if isinstance(how, Exception):
            raise how
        return subprocess.CompletedProcess(argv, how, stdout="", stderr="fresh TeX installation")


def test_a_pdftotext_that_does_not_run_here_is_said_and_poppler_is_installed(tmp_path) -> None:
    """Under Codex's Windows sandbox Windows would not start Git's pdftotext: it is on PATH,
    and doctor says it does not run rather than that it is there."""
    run = Failing({"pdftotext": XPDF_SAYS}, {"pdftotext": OSError("Access is denied")})
    machine = _machine(tmp_path, programs={"pdftotext": "/usr/bin/pdftotext"},
                       env={"PATH": "/usr/bin"}, run=run)  # fmt: skip
    seen = probe._poppler(machine, quick=False)
    assert seen.state == probe.MISSING and seen.fix is None and planning._lacking(seen)
    assert seen.said.startswith("no pdftotext here reads a PDF; passed over the one at "
                                "/usr/bin/pdftotext: it could not be started (Access is denied)")


def test_the_first_on_path_that_does_not_run_is_passed_over_for_the_next(tmp_path) -> None:
    """MiKTeX's, installed for another user, stops; Git's after it reads, and is Xpdf's."""
    miktex, git = tmp_path / "miktex" / "pdftotext.exe", tmp_path / "git" / "pdftotext.exe"
    run = Failing({str(miktex): POPPLER_SAYS, str(git): XPDF_SAYS}, {str(miktex): 1})
    machine = _machine(tmp_path, system=probe.WINDOWS, programs={"pdftotext": str(miktex)},
                       env={"PATH": os.pathsep.join([str(miktex.parent), str(git.parent)])},
                       files=[miktex, git], run=run)  # fmt: skip
    seen = probe._poppler(machine, quick=False)
    assert seen.state == probe.PARTIAL and seen.path == str(git)
    assert f"passed over the one at {miktex}: it stopped with exit 1: fresh TeX" in seen.said


def test_a_variable_naming_a_program_that_does_not_run_is_put_right(tmp_path) -> None:
    named = tmp_path / "broken" / "pdftotext"
    run = Failing({"pdftotext": POPPLER_SAYS}, {str(named): 1})
    machine = _machine(tmp_path, env={probe.POPPLER: str(named), "PATH": "/bin"},
                       programs={"pdftotext": "/bin/pdftotext", "pdftoppm": "/bin/a",
                                 "pdfinfo": "/bin/b"}, files=[named], run=run)  # fmt: skip
    seen = probe._poppler(machine, quick=False)
    assert seen.state == probe.PARTIAL and seen.path == "/bin/pdftotext"
    assert seen.fix == f"correct {probe.POPPLER} or remove it: {named} does not run here"


def test_xpdf_alone_is_partly_there_and_poppler_is_installed(tmp_path) -> None:
    machine = _machine(tmp_path, programs={"pdftotext": "/usr/bin/pdftotext"},
                       answers={"pdftotext": XPDF_SAYS}, env={"PATH": "/usr/bin"})  # fmt: skip
    seen = probe._poppler(machine, quick=False)
    assert seen.state == probe.PARTIAL and seen.fix is None
    assert planning._lacking(seen)


def test_poppler_wants_pdftoppm_and_pdfinfo_beside_pdftotext(tmp_path) -> None:
    alone = _machine(tmp_path, programs={"pdftotext": "/bin/pdftotext"},
                     answers={"pdftotext": POPPLER_SAYS})  # fmt: skip
    assert probe._poppler(alone, quick=False).state == probe.PARTIAL
    whole = _machine(tmp_path, programs={"pdftotext": "/bin/pdftotext", "pdftoppm": "/bin/a",
                                         "pdfinfo": "/bin/b"}, answers={"pdftotext": POPPLER_SAYS})
    assert probe._poppler(whole, quick=False).state == probe.FOUND


def test_the_variable_names_a_poppler_whose_neighbours_are_looked_for_beside_it(tmp_path):
    named = tmp_path / "poppler" / "bin" / "pdftotext"
    machine = _machine(tmp_path, env={probe.POPPLER: str(named)},
                       answers={"pdftotext": POPPLER_SAYS},
                       files=[named, named.parent / "pdftoppm", named.parent / "pdfinfo"])
    assert probe._poppler(machine, quick=False).state == probe.FOUND


def test_a_variable_naming_no_file_is_put_right_not_overridden_by_an_install(tmp_path):
    """Installing poppler would not help while MANUSCRIPT_GUARD_POPPLER names a file that is not
    there, since the variable wins (review of #1043): the variable is what to put right."""
    named = str(tmp_path / "gone" / "pdftotext")
    on_path = _machine(tmp_path, env={probe.POPPLER: named},
                       programs={"pdftotext": "/usr/bin/pdftotext"}, run=_never)  # fmt: skip
    seen = probe._poppler(on_path, quick=False)
    assert seen.state == probe.PARTIAL and named in seen.fix and probe.POPPLER in seen.fix
    assert not planning._lacking(seen)
    seen = probe._poppler(_machine(tmp_path, env={probe.POPPLER: named}, run=_never), quick=True)
    assert seen.state == probe.MISSING and named in seen.fix
    made = planning.plan({**_seen(), "poppler": seen}, planning.Project(), probe.LINUX,
                         {"apt-get": "a"}.get)  # fmt: skip
    assert made.installs == ("poppler",) and made.fixes == (("poppler", seen.fix),)


def test_on_windows_a_variable_without_exe_names_the_program_windows_runs(tmp_path) -> None:
    """Windows runs `...\\pdftotext` as `pdftotext.exe`, and so does the tool (round 2 of the
    review of #1043): the variable names a program that is there."""
    folder = tmp_path / "poppler" / "bin"
    named = str(folder / "pdftotext")
    files = [folder / "pdftotext.exe", folder / "pdftoppm.exe", folder / "pdfinfo.exe"]
    machine = _machine(tmp_path, system=probe.WINDOWS, env={probe.POPPLER: named},
                       answers={"pdftotext": POPPLER_SAYS}, files=files)  # fmt: skip
    seen = probe._poppler(machine, quick=False)
    assert seen.state == probe.FOUND and seen.fix is None
    # Elsewhere a program's name is its file's whole name.
    linux = _machine(tmp_path, env={probe.POPPLER: named}, files=files, run=_never)
    assert probe._poppler(linux, quick=True).fix


def test_poppler_off_path_is_found_where_winget_puts_it(tmp_path) -> None:
    """Installed by the person while Codex was open, poppler is in winget's packages folder,
    on the PATH of a new terminal but not of the app's sandbox (2026-12-16)."""
    folder = (tmp_path / "local" / "Microsoft" / "WinGet" / "Packages"
              / f"{pdf_program.WINGET_ID}_Microsoft.Winget.Source_8wekyb3d8bbwe"
              / "poppler-26.09.0" / "Library" / "bin")  # fmt: skip
    folder.mkdir(parents=True)
    for name in ("pdftotext.exe", "pdftoppm.exe", "pdfinfo.exe"):
        (folder / name).write_bytes(b"")
    env = {"PATH": "", "PATHEXT": ".EXE", "LOCALAPPDATA": str(tmp_path / "local")}
    machine = _machine(tmp_path, system=probe.WINDOWS, env=env,
                       answers={"pdftotext": POPPLER_SAYS})  # fmt: skip
    seen = probe._poppler(machine, quick=False)
    assert seen.state == probe.FOUND and seen.path == str(folder / "pdftotext.exe"), seen
    seen = probe._poppler(_machine(tmp_path, system=probe.WINDOWS, env=env, run=_never), True)
    assert seen.state == probe.FOUND and seen.path == str(folder / "pdftotext.exe"), seen


def test_poppler_off_path_is_found_where_homebrew_puts_it(tmp_path) -> None:
    """An app opened from the Dock has no /opt/homebrew/bin on its PATH."""
    files = [Path("/opt/homebrew/bin") / name for name in ("pdftotext", "pdftoppm", "pdfinfo")]
    machine = _machine(tmp_path, system=probe.MACOS, env={"PATH": "/usr/bin:/bin"},
                       answers={"pdftotext": POPPLER_SAYS}, files=files)  # fmt: skip
    seen = probe._poppler(machine, quick=False)
    assert seen.state == probe.FOUND and seen.path == str(files[0]), seen


def test_none_found_says_where_it_was_looked_for(tmp_path) -> None:
    windows = _machine(tmp_path, system=probe.WINDOWS, env={"PATH": ""}, run=_never)
    assert probe._poppler(windows, quick=False).said == (
        "no pdftotext is on PATH, nor where winget puts poppler")
    mac = _machine(tmp_path, system=probe.MACOS, env={"PATH": ""}, run=_never)
    assert probe._poppler(mac, quick=False).said == (
        "no pdftotext is on PATH, nor where Homebrew puts poppler")
    linux = _machine(tmp_path, env={"PATH": ""}, run=_never)
    assert probe._poppler(linux, quick=False).said == "no pdftotext is on PATH"


def test_r_off_path_on_windows_is_found_where_cran_installs_it_the_newest_first(tmp_path):
    base = tmp_path / "pf" / "R"
    for version in ("R-4.9.1", "R-4.10.0"):
        (base / version / "bin").mkdir(parents=True)
        (base / version / "bin" / "Rscript.exe").write_bytes(b"")
    newest = base / "R-4.10.0" / "bin" / "Rscript.exe"
    machine = _machine(tmp_path, system=probe.WINDOWS, env={"PROGRAMFILES": str(tmp_path / "pf")},
                       answers={"Rscript": "4 10.0 TRUE TRUE FALSE"})  # fmt: skip
    r, packages = probe._r(machine, quick=False)
    assert r.state == probe.PARTIAL and r.path == str(newest)
    assert r.fix == f'setx MANUSCRIPT_GUARD_RSCRIPT "{newest}"'
    assert packages.state == probe.MISSING and packages.lacks == ("manuscriptguard",)


def test_r_that_does_not_answer_is_said_so(tmp_path) -> None:
    def slow(argv, **kwargs):
        raise subprocess.TimeoutExpired(argv, kwargs["timeout"])

    r, packages = probe._r(_machine(tmp_path, programs={"Rscript": "/bin/Rscript"}, run=slow),
                           quick=False)  # fmt: skip
    assert r.state == probe.PARTIAL and "did not answer" in r.said
    assert packages.state == probe.UNSEEN


def test_quick_runs_no_program_and_asks_zotero_only_its_ping(tmp_path) -> None:
    asked = []
    machine = _machine(tmp_path, programs={"pandoc": "/p", "pdftotext": "/t", "Rscript": "/r"},
                       ping=True, run=_never)  # fmt: skip
    machine = probe.Machine(**{**machine.__dict__,
                               "better_bibtex": lambda: asked.append(1) or client.READY})
    seen = probe.look(machine, quick=True)
    assert not asked
    assert seen["pandoc"].state == seen["poppler"].state == seen["r"].state == probe.FOUND
    assert seen["better-bibtex"].state == seen["r-packages"].state == probe.UNSEEN


def test_the_connector_is_always_unseen(tmp_path) -> None:
    """A browser extension cannot be read from outside the browser (Known gaps)."""
    for ping in (True, False):
        seen = probe.look(_machine(tmp_path, ping=ping, programs={"pandoc": "/p"}))
        assert seen["connector"].state == probe.UNSEEN


def test_a_providers_key_is_named_and_its_value_never_said(tmp_path) -> None:
    seen = probe._model(_machine(tmp_path, env={"OPENAI_API_KEY": "sk-secret"}))
    assert seen.state == probe.FOUND and "OPENAI_API_KEY" in seen.said
    assert "sk-secret" not in seen.said


# ---------------------------------------------------------------------------- needing


def _project(tmp_path: Path, *, latex: bool = False, analysis: str = "") -> Path:
    root = tmp_path / "paper"
    (root / "manuscript").mkdir(parents=True)
    (root / "paper.yaml").write_text("title: A paper\nstage: drafting\n", encoding="utf-8")
    if latex:
        (root / "manuscript" / "main.tex").write_text("\\documentclass{article}\n", "utf-8")
    else:
        (root / "manuscript" / "main.md").write_text("# Results\n", encoding="utf-8")
    if analysis:
        (root / "analysis").mkdir()
        (root / "analysis" / analysis).write_text("x <- 1\n", encoding="utf-8")
    return root


def test_a_markdown_project_in_python_needs_pandoc_and_not_latex_or_r(tmp_path) -> None:
    project = planning.read_project(_project(tmp_path, analysis="01.py") / "manuscript")
    needs = {piece.key: planning.need(piece, project) for piece in pieces.PIECES}
    assert needs["pandoc"] == needs["zotero"] == needs["poppler"] == planning.NEEDED
    assert needs["latex"] == needs["r"] == needs["quarto"] == planning.NOT_NEEDED
    assert needs["pypdf"] == pieces.OPTIONAL


def test_a_latex_project_in_r_needs_latex_perl_and_r_and_not_pandoc(tmp_path) -> None:
    project = planning.read_project(_project(tmp_path, latex=True, analysis="01.R"))
    needs = {piece.key: planning.need(piece, project) for piece in pieces.PIECES}
    assert needs["latex"] == needs["perl"] == needs["r"] == needs["r-packages"] == planning.NEEDED
    assert needs["pandoc"] == planning.NOT_NEEDED


TITLED = "---\ntitle: A\n---\n\n"
PYTHON = "```{python}\nx = 1\n```\n"
R_CHUNK = "```{r}\nx <- 1\n```\n"


@pytest.mark.parametrize(("document", "engine"), [
    (TITLED + PYTHON, "jupyter"),
    (TITLED + R_CHUNK, "knitr"),
    (TITLED + "``` {r, echo=FALSE}\n1\n```\n", "knitr"),
    ("> ```{r}\n> 1\n> ```\n", "knitr"),
    (TITLED + "Text about {r} and ```{rust}.\n", "markdown"),
    (TITLED + "```{.r}\nx\n```\n```{{r}}\nx\n```\n", "markdown"),
    # Options holding a brace: Quarto finds no language (round 1 of the review of #1062).
    (TITLED + '```{r, fig.cap="Group {A} by year"}\nx <- 1\n```\n', "markdown"),
    # ojs and a diagram's language bind the markdown engine, any other language Jupyter.
    (TITLED + "```{ojs}\n1\n```\n```{mermaid}\ngraph TD\n```\n", "markdown"),
    (TITLED + "```{dot}\ndigraph {}\n```\n" + PYTHON, "jupyter"),
    (TITLED + "Call `run()` with `x`.\n", "markdown"),
    # Inline code binds no engine: the markdown engine runs none of it.
    (TITLED + "The mean was `r mean(x)`.\n", "markdown"),
    (TITLED + "The mean was `{r} mean(x)`.\n", "markdown"),
    # knitr claims R alone, so a chunk in an engine knitr runs from R binds Jupyter.
    (TITLED + "```{Rcpp}\nint f() { return 1; }\n```\n", "jupyter"),
    (TITLED + "```{sql, connection=db}\nSELECT 1\n```\n", "jupyter"),
    (TITLED + "```{stan, output.var='m'}\nparameters {}\n```\n", "jupyter"),
    # The first chunk an engine claims decides; the julia engine claims Julia, none Python.
    (TITLED + PYTHON + R_CHUNK, "knitr"),
    (TITLED + "```{julia}\n1\n```\n" + R_CHUNK, "julia"),
    (TITLED + R_CHUNK + "```{julia}\n1\n```\n", "knitr"),
    # The front matter decides before any chunk, julia asked about first, then knitr.
    ("---\nengine: knitr\n---\nText only.\n", "knitr"),
    ('---\nengine: "knitr"\n---\n' + PYTHON + "The mean was `r mean(x)`.\n", "knitr"),
    ("---\nexecute:\n  engine: knitr\n---\n" + PYTHON, "knitr"),
    ("---\nknitr:\n  opts_chunk:\n    echo: false\n---\n" + PYTHON, "knitr"),
    ("---\nknitr: {}\n---\n" + PYTHON, "knitr"),
    ("---\nknitr: false\n---\n" + PYTHON, "jupyter"),
    ("---\njupyter: python3\n---\n" + R_CHUNK, "jupyter"),
    ("---\nengine: jupyter\n---\n" + R_CHUNK, "jupyter"),
    ("---\nengine: markdown\n---\n" + R_CHUNK, "markdown"),
    ("---\nengine: julia\n---\n" + R_CHUNK, "julia"),
    ("---\njulia:\n  exeflags: []\n---\n" + R_CHUNK, "julia"),
    ("---\njulia:\n  exeflags: []\nknitr: true\n---\n" + R_CHUNK, "julia"),
    ("---\nknitr: true\njulia:\n  exeflags: []\n---\n" + R_CHUNK, "julia"),
    ("---\nengine: knitr\njulia:\n  exeflags: []\n---\n" + R_CHUNK, "julia"),
    ("---\nknitr: true\nengine: julia\n---\n" + R_CHUNK, "julia"),
    ("---\nknitr: true\nexecute:\n  engine: julia\n---\n" + R_CHUNK, "julia"),
    ("---\njupyter: python3\njulia:\n  exeflags: []\n---\n" + R_CHUNK, "julia"),
    ("---\nengine: knitr\nexecute:\n  engine: jupyter\n---\n" + R_CHUNK, "jupyter"),
    ("---\njupyter: python3\nknitr: true\n---\n" + PYTHON, "knitr"),
    ("\n\n---\nengine: knitr\n---\nText only.\n", "knitr"),
    # A date that cannot be is text, as in Quarto, and `!expr` is Quarto's own tag, so the
    # rest still reads (rounds 1 and 2 of the review of #1062).
    ("---\ntitle: A\ndate: 2024-02-30\n---\n\n" + R_CHUNK, "knitr"),
    ("---\ntitle: A\ndate: 2024-02-30\nengine: knitr\n---\n\nText only.\n", "knitr"),
    ("---\nengine: knitr\nparams:\n  d: !expr Sys.Date()\n---\n\nOn `r params$d`.\n",
     "knitr"),
    ("---\nparams:\n  d: !expr Sys.Date()\n---\n\n" + R_CHUNK, "knitr"),
    # Front matter that does not read binds nothing, and nothing crashes: Quarto refuses
    # these documents, `!expr` naming only text (round 1 of the review of #1065).
    ("---\ntitle: A\nn: !!int ''\n---\n\n" + R_CHUNK, "knitr"),
    ("---\nengine: knitr\nd: !expr [1, 2]\n---\n\nText only.\n", "markdown"),
    ("---\nengine: knitr\nd: !expr {a: 1}\n---\n\n" + PYTHON, "jupyter"),
    # Only the front matter is read: a later block, or one after a blank line, is not.
    (TITLED + "---\nengine: knitr\n---\nText only.\n", "markdown"),
    ("---\n\nengine: knitr\n---\nText only.\n", "markdown"),
])  # fmt: skip
def test_a_quarto_document_needs_r_where_quarto_renders_it_with_knitr(
    tmp_path, document, engine
) -> None:
    """A Quarto document runs Python as well as R (review of #1043): R is needed for one only
    where Quarto binds it to knitr, as quarto-cli's `markdownExecutionEngine` does (review of
    #1056). Each engine is the one `quarto inspect` names under Quarto 1.10.18 (round 2 of
    the review of #1062), but for the three documents Quarto refuses."""
    assert quarto.engine(document) == engine
    root = _project(tmp_path, analysis="01.py")
    (root / "analysis" / "report.qmd").write_text(document, "utf-8")
    project = planning.read_project(root)
    assert project.quarto and ("r" in project.languages) is (engine == "knitr")


def test_a_quarto_document_that_cannot_be_read_counts_as_r_as_its_suffix_did(
    tmp_path, monkeypatch
) -> None:
    root = _project(tmp_path, analysis="01.py")
    report = root / "analysis" / "report.qmd"
    report.write_text("```{python}\n1\n```\n", encoding="utf-8")
    real = Path.read_text

    def locked(self, *args, **kwargs):
        if self == report:
            raise PermissionError(13, "locked", str(self))
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", locked)
    assert "r" in planning.read_project(root).languages


def test_an_renv_project_s_r_packages_are_left_to_renv(tmp_path) -> None:
    """renv keeps a project's R packages in a library of its own, which doctor does not look in:
    installed in the user's, they would be said found and still be missing there (review of
    #1043)."""
    root = _project(tmp_path, analysis="01.R")
    (root / "renv.lock").write_text("{}", encoding="utf-8")
    project = planning.read_project(root)
    assert project.renv
    found = {**_seen(), "r-packages": probe.Seen("r-packages", probe.FOUND, "jsonlite, digest")}
    here = planning.in_project(found, project)
    assert here["r-packages"].state == probe.UNSEEN and "renv::install" in here["r-packages"].said
    lacking = {**_seen(), "r-packages": probe.Seen("r-packages", probe.MISSING, "said",
                                                   lacks=("digest",))}  # fmt: skip
    made = planning.plan(planning.in_project(lacking, project), project, probe.LINUX,
                         {"apt-get": "a"}.get)  # fmt: skip
    assert made.r_code is None
    plain = planning.read_project(_project(tmp_path / "plain", analysis="01.R"))
    assert not plain.renv and planning.in_project(lacking, plain) == lacking


#: The emitter as renv.lock records it once installed from GitHub.
FROM_GITHUB = {"Package": "manuscriptguard", "Source": "GitHub", "RemoteType": "github",
               "RemoteUsername": "BasileChretien", "RemoteRepo": "manuscript-guard",
               "RemoteSubdir": "r/manuscriptguard"}  # fmt: skip
REPO = "https://github.com/BasileChretien/manuscript-guard.git"


def test_the_renv_step_says_what_the_lock_holds_and_restores_only_what_it_can_fetch(
    tmp_path,
) -> None:
    """Round 3 of the review of #1043: no lock yet, a lock with a byte-order mark or no
    packages, and an emitter recorded from somewhere renv::restore() cannot fetch it."""
    root = _project(tmp_path, analysis="01.R")

    def said() -> str:
        return planning.in_project(_seen(), planning.read_project(root))["r-packages"].said

    (root / "renv").mkdir()
    (root / "renv" / "activate.R").write_text("source('renv')\n", encoding="utf-8")
    assert "has no renv.lock yet" in said() and "does not record" not in said()
    lock = root / "renv.lock"
    lock.write_bytes(b"\xef\xbb\xbf" + json.dumps({"Packages": {"jsonlite": {}, "digest": {}}})
                     .encode("utf-8"))  # fmt: skip
    assert "cannot be read" not in said() and "does not record manuscriptguard:" in said()
    lock.write_text(json.dumps({"R": {"Version": "4.5.0"}}), encoding="utf-8")
    assert "does not record jsonlite, digest and manuscriptguard:" in said()
    for elsewhere in ({"Source": "Repository", "Repository": "CRAN"},
                      {"Source": "Local", "RemoteType": "local"}, {}, {"Repository": "CRAN"},
                      {"RemoteType": "github"}, {"Source": "CRAN"}):  # fmt: skip
        lock.write_text(json.dumps({"Packages": {"jsonlite": {}, "digest": {},
                                                 "manuscriptguard": elsewhere}}), encoding="utf-8")
        assert "does not record manuscriptguard from GitHub" in said()
        assert 'renv::install("BasileChretien/manuscript-guard/r/manuscriptguard")' in said()
        assert "renv::restore()" not in said()
    # Where renv reads a source it fetches from (review of #1056): through git, GitLab,
    # Bitbucket or a URL as well as GitHub, `git2r` and `xgit` being git.
    for fetched in (FROM_GITHUB, {"Source": "git", "RemoteType": "git2r", "RemoteUrl": REPO},
                    {"Source": "git", "RemoteType": "xgit", "RemoteUrl": REPO},
                    {"Source": "git2r", "RemoteUrl": REPO}, {"Source": "GitLab"},
                    {"Source": "Bitbucket"}, {"Source": "URL", "RemoteUrl": REPO}):  # fmt: skip
        lock.write_text(json.dumps({"Packages": {"jsonlite": {}, "digest": {},
                                                 "manuscriptguard": fetched}}), encoding="utf-8")
        assert "renv::restore()" in said() and "renv::install" not in said(), fetched
    for unread in ("[]", "null", '{"Packages": []}'):
        lock.write_text(unread, encoding="utf-8")
        assert "cannot be read" in said()


def test_an_renv_project_is_told_what_renv_lock_lacks_and_where_the_emitter_comes_from(
    tmp_path,
) -> None:
    """manuscriptguard is not on CRAN, so `renv::install("manuscriptguard")` would fail; and
    where renv.lock records all three, nothing is to be installed (round 2 of the review)."""
    root = _project(tmp_path, analysis="01.R")
    lock = root / "renv.lock"
    lock.write_text(json.dumps({"Packages": {"jsonlite": {}, "digest": {}}}), encoding="utf-8")
    said = planning.in_project(_seen(), planning.read_project(root))["r-packages"].said
    assert 'renv::install("BasileChretien/manuscript-guard/r/manuscriptguard")' in said
    assert "renv::snapshot()" in said and "jsonlite" not in said.split("does not record")[1]
    lock.write_text(json.dumps({"Packages": {"jsonlite": {}, "digest": {},
                                             "manuscriptguard": FROM_GITHUB}}), encoding="utf-8")
    said = planning.in_project(_seen(), planning.read_project(root))["r-packages"].said
    assert "renv::restore()" in said and "renv::install" not in said
    lock.write_text("{ not json", encoding="utf-8")
    said = planning.in_project(_seen(), planning.read_project(root))["r-packages"].said
    assert "renv::install(c(\"jsonlite\", \"digest\"))" in said


def test_outside_a_project_each_piece_some_projects_need_is_said_with_its_condition(tmp_path):
    project = planning.read_project(tmp_path)
    assert project.root is None
    needs = {piece.key: planning.need(piece, project) for piece in pieces.PIECES}
    assert needs["pandoc"] == needs["zotero"] == planning.NEEDED
    assert needs["latex"] == needs["r"] == needs["git"] == planning.IF


def test_a_project_is_told_what_it_does_not_need_and_how_to_add_the_rest(tmp_path) -> None:
    project = planning.read_project(_project(tmp_path, analysis="01.py"))
    seen = _seen(**{"r": probe.MISSING, "r-packages": probe.MISSING, "pypdf": probe.MISSING})
    made = planning.plan(seen, project, probe.LINUX, {"apt-get": "a"}.get)
    out = say.text(seen, project, made)
    assert "Not needed by this project:" in out and "R packages" in out.split("Not needed")[1]
    assert "to add it: `pip install pypdf`" not in out
    assert "to add it: python -m pip install pypdf" in out
    # R and pypdf are not needed here, and the Connector cannot be seen.
    assert "Everything needed here that doctor can see is installed." in out


# ---------------------------------------------------------------------------- the plan


def _seen(**states) -> dict[str, probe.Seen]:
    """Every piece found, but those named, which are in the state given."""
    return {piece.key: probe.Seen(piece.key, states.get(piece.key, probe.FOUND), "said")
            for piece in pieces.PIECES}  # fmt: skip


def test_one_winget_command_installs_every_missing_piece_needed(tmp_path) -> None:
    seen = _seen(pandoc=probe.MISSING, zotero=probe.MISSING, poppler=probe.MISSING,
                 r=probe.MISSING)  # fmt: skip
    made = planning.plan(seen, planning.Project(), probe.WINDOWS, {"winget": "w"}.get)
    assert made.commands == (("winget", "install", "--exact", "--source", "winget",
                              "--accept-package-agreements", "--accept-source-agreements",
                              "JohnMacFarlane.Pandoc", "DigitalScholar.Zotero",
                              "oschwartz10612.Poppler"),)  # fmt: skip
    assert "RProject.R" not in made.line, "R is not needed outside a project"


def test_homebrew_installs_formulae_then_casks_and_apt_updates_first() -> None:
    seen = _seen(pandoc=probe.MISSING, zotero=probe.MISSING)
    brew = planning.plan(seen, planning.Project(), probe.MACOS, {"brew": "b"}.get)
    assert brew.commands == (("brew", "install", "pandoc"),
                             ("brew", "install", "--cask", "zotero"))  # fmt: skip
    assert brew.line == "brew install pandoc && brew install --cask zotero"
    apt = planning.plan(seen, planning.Project(), probe.LINUX, {"apt-get": "a"}.get)
    assert apt.commands == (("sudo", "apt-get", "update"),
                            ("sudo", "apt-get", "install", "-y", "pandoc"))  # fmt: skip
    assert any("zotero.org" in said for key, said in apt.by_hand if key == "zotero")


def test_without_a_package_manager_each_piece_gets_its_page() -> None:
    made = planning.plan(_seen(pandoc=probe.MISSING), planning.Project(), probe.WINDOWS, {}.get)
    assert made.commands == () and "App Installer" in made.no_manager
    assert ("pandoc", "pandoc: https://pandoc.org/installing.html") in made.by_hand


def test_better_bibtex_and_the_connector_are_steps_for_the_person() -> None:
    made = planning.plan(_seen(**{"better-bibtex": probe.MISSING}), planning.Project(), probe.MACOS,
                     {"brew": "b"}.get)  # fmt: skip
    assert made.better_bibtex and made.commands == ()
    connector = [said for key, said in made.by_hand if key == "connector"]
    assert any(said.startswith("Safari") for said in connector)
    assert any(pieces.CHROME_CONNECTOR in said for said in connector)


def test_r_packages_are_installed_by_r_into_the_users_library(tmp_path) -> None:
    project = planning.read_project(_project(tmp_path, analysis="01.R"))
    seen = _seen()
    seen["r-packages"] = probe.Seen("r-packages", probe.MISSING, "said",
                                    lacks=("digest", "manuscriptguard"))  # fmt: skip
    made = planning.plan(seen, project, probe.LINUX, {"apt-get": "a"}.get)
    assert "R_LIBS_USER" in made.r_code and "install.packages(c('digest')" in made.r_code
    assert "jsonlite" not in made.r_code
    assert 'subdir = "r/manuscriptguard"' in made.r_code


def test_a_plan_that_may_not_install_holds_no_install(tmp_path) -> None:
    # The daily update outside a project asks for the updates alone (round 1 of #1070).
    project = planning.read_project(_project(tmp_path, analysis="01.R"))
    seen = _seen(pandoc=probe.MISSING, **{"better-bibtex": probe.MISSING})
    seen["r-packages"] = probe.Seen("r-packages", probe.MISSING, "said", lacks=("digest",))
    which = {"apt-get": "a"}.get
    made = planning.plan(seen, project, probe.LINUX, which)
    assert made.commands and made.r_code and made.better_bibtex, "the yes would install them"
    made = planning.plan(seen, project, probe.LINUX, which, install=False)
    assert made.commands == () and made.installs == ()
    assert made.r_code is None and not made.better_bibtex


def test_a_program_there_but_not_on_path_is_put_right_with_a_variable_not_installed() -> None:
    seen = _seen()
    seen["poppler"] = probe.Seen("poppler", probe.PARTIAL, "said", fix='setx X "y"')
    made = planning.plan(seen, planning.Project(), probe.WINDOWS, {"winget": "w"}.get)
    assert made.commands == () and made.fixes == (("poppler", 'setx X "y"'),)


def test_with_all_but_the_connector_there_it_says_so_and_gives_the_connector_s_step() -> None:
    """The Connector cannot be seen, so it is a step every time; that is no reason never to say
    that everything else is there (review of #1043)."""
    seen = {**_seen(), "connector": probe.Seen("connector", probe.UNSEEN, "cannot be seen")}
    made = planning.plan(seen, planning.Project(), probe.WINDOWS, {"winget": "w"}.get)
    said = say.text(seen, planning.Project(), made)
    assert "Everything needed here that doctor can see is installed." in said
    assert "Zotero Connector" in said.split("Everything needed here", 1)[1]
    missing = {**seen, "pandoc": probe.Seen("pandoc", probe.MISSING, "not on PATH")}
    made = planning.plan(missing, planning.Project(), probe.WINDOWS, {"winget": "w"}.get)
    assert "Everything needed here" not in say.text(missing, planning.Project(), made)


# ---------------------------------------------------------------------------- installing


def _plan(**kwargs) -> planning.Plan:
    return planning.Plan(probe.WINDOWS, "winget", commands=(("winget", "install", "A.B"),),
                     **kwargs)  # fmt: skip


def test_no_terminal_installs_nothing(tmp_path, capsys) -> None:
    code = installing.install(_plan(), home=tmp_path, terminal=lambda: False, run=_never,
                              ask=_never, find_rscript=_never)  # fmt: skip
    assert code == 2 and "type yes" in capsys.readouterr().err


@pytest.mark.parametrize("answer", ["", "n", "no", "yes please", "install"])
def test_anything_but_yes_installs_nothing(tmp_path, answer) -> None:
    code = installing.install(_plan(), home=tmp_path, terminal=lambda: True, run=_never,
                              ask=lambda _prompt: answer, find_rscript=_never)  # fmt: skip
    assert code == 1


@pytest.mark.parametrize("stop", [EOFError, KeyboardInterrupt])
def test_nothing_to_answer_the_question_installs_nothing(tmp_path, capsys, stop) -> None:
    """Windows calls NUL a terminal, and the question then meets the end of the input (review of
    #1043): a refusal, as where no terminal is attached, and not a traceback."""

    def ask(_prompt):
        raise stop

    code = installing.install(_plan(), home=tmp_path, terminal=lambda: True, run=_never,
                              ask=ask, find_rscript=_never)  # fmt: skip
    assert code == 2 and "Nothing was installed" in capsys.readouterr().out


def test_yes_runs_the_commands_with_a_limit_then_r_finds_its_rscript(tmp_path) -> None:
    ran = Ran()
    made = _plan(r_code="install.packages('digest')")
    code = installing.install(made, home=tmp_path, terminal=lambda: True, run=ran,
                              ask=lambda _prompt: "Yes", find_rscript=lambda: "/r/Rscript")
    assert code == 0
    assert ran.calls == [
        ["winget", "install", "A.B"],
        ["/r/Rscript", "--vanilla", "-e", "install.packages('digest')"],
    ]


def test_a_command_that_fails_or_r_not_found_yet_says_so(tmp_path, capsys) -> None:
    code = installing.install(_plan(r_code="x"), home=tmp_path, terminal=lambda: True,
                              run=Ran(code=3), ask=lambda _p: "y", find_rscript=lambda: None)
    out = capsys.readouterr().out
    assert code == 1 and "winget exited 3" in out and "R is not found yet" in out


def test_a_package_manager_that_cannot_start_is_left_to_the_person_s_own_terminal(
    tmp_path, capsys
) -> None:
    """Under Codex's sandbox winget would not start ("The file cannot be accessed by the
    system"), and the agent was told only to open a new terminal (2026-12-16)."""

    def refused(argv, **_kwargs):
        raise OSError(1920, "The file cannot be accessed by the system")

    code = installing.install(_plan(), home=tmp_path, terminal=lambda: True, run=refused,
                              ask=lambda _p: "yes", find_rscript=_never)  # fmt: skip
    out = " ".join(capsys.readouterr().out.split())
    assert code == 1
    assert ("winget could not be run: The file cannot be accessed by the system: winget "
            "install A.B. An agent's sandbox may not start it: run it in a terminal of your "
            "own") in out, out


def _release(assets: list[dict]) -> Response:
    return Response(200, {"Content-Type": "application/json"},
                    json.dumps({"assets": assets}).encode())  # fmt: skip


XPI_URL = f"{installing.RELEASE_FOLDER}v9.0.77/zotero-better-bibtex-9.0.77.xpi"


XPI_NAME = "zotero-better-bibtex-9.0.77.xpi"
PLUGIN = b"PK\x03\x04 the plugin"


def _serving(body: bytes = PLUGIN, digest: str | None = None, asked: list | None = None):
    """GitHub's description of the release, and its .xpi, with `digest` as GitHub gives it."""
    asset = {"name": XPI_NAME, "browser_download_url": XPI_URL,
             "digest": digest or f"sha256:{hashlib.sha256(body).hexdigest()}"}

    def transport(request, _timeout):
        if asked is not None:
            asked.append(request.base)
        if request.base == installing.RELEASE_API:
            return _release([asset, {"name": "notes.txt", "browser_download_url": XPI_URL}])
        return Response(200, {}, body)

    return transport


def test_better_bibtex_is_fetched_to_the_downloads_folder(tmp_path, capsys) -> None:
    asked = []
    transport = _serving(asked=asked)

    (tmp_path / "Downloads").mkdir()
    made = planning.Plan(probe.WINDOWS, "winget", better_bibtex=True)
    code = installing.install(made, home=tmp_path, terminal=lambda: True, run=_never,
                              ask=lambda _p: "yes", find_rscript=_never, transport=transport)
    saved = tmp_path / "Downloads" / "zotero-better-bibtex-9.0.77.xpi"
    assert code == 0 and saved.read_bytes().startswith(b"PK")
    assert asked == [installing.RELEASE_API, XPI_URL]
    assert "Tools > Plugins" in capsys.readouterr().out


@pytest.mark.parametrize(("assets", "body"), [
    ([{"name": "zotero-better-bibtex-9.0.77.xpi",
       "browser_download_url": "https://elsewhere.test/zotero-better-bibtex-9.0.77.xpi"}],
     b"PK\x03\x04"),
    ([{"name": "zotero-better-bibtex-9.0.77.xpi", "browser_download_url": XPI_URL}],
     b"<html>not a plugin</html>"),
    ([], b"PK\x03\x04"),
    ([{"name": "zotero-better-bibtex-9.0.77.xpi", "browser_download_url": XPI_URL,
       "digest": f"sha256:{'0' * 64}"}], b"PK\x03\x04 another file"),
])  # fmt: skip
def test_a_file_from_elsewhere_or_not_a_plugin_is_not_kept(tmp_path, assets, body) -> None:
    def transport(request, _timeout):
        return _release(assets) if request.base == installing.RELEASE_API else Response(
            200, {}, body)

    with pytest.raises(installing.NotFetched):
        installing.fetch_better_bibtex(tmp_path, transport)
    assert list(tmp_path.iterdir()) == []


def test_a_file_already_there_is_kept_and_another_of_that_name_is_not_replaced(tmp_path):
    there = tmp_path / XPI_NAME
    there.write_bytes(PLUGIN)
    assert installing.fetch_better_bibtex(tmp_path, _serving()).path == there
    there.write_bytes(b"PK\x03\x04 an older download")
    saved = installing.fetch_better_bibtex(tmp_path, _serving()).path
    assert saved == tmp_path / "zotero-better-bibtex-9.0.77 (1).xpi"
    assert saved.read_bytes() == PLUGIN
    assert there.read_bytes() == b"PK\x03\x04 an older download"


@pytest.mark.parametrize("digest", ["", "md5:0123", None])
def test_a_file_github_gives_no_sha256_for_is_checked_as_a_zip_and_that_is_said(
    tmp_path, capsys, digest
) -> None:
    def transport(request, _timeout):
        asset = {"name": XPI_NAME, "browser_download_url": XPI_URL}
        if digest is not None:
            asset["digest"] = digest
        if request.base == installing.RELEASE_API:
            return _release([asset])
        return Response(200, {}, PLUGIN)

    fetched = installing.fetch_better_bibtex(tmp_path, transport)
    assert fetched.path.read_bytes() == PLUGIN and not fetched.checked
    (tmp_path / "Downloads").mkdir()
    made = planning.Plan(probe.WINDOWS, "winget", better_bibtex=True)
    installing.install(made, home=tmp_path, terminal=lambda: True, run=_never,
                       ask=lambda _p: "yes", find_rscript=_never, transport=transport)
    out = capsys.readouterr().out
    assert "no SHA-256" in out and "a zip file" in out
    assert installing.fetch_better_bibtex(tmp_path, _serving()).checked


def test_without_a_downloads_folder_the_file_goes_home_and_that_is_said(tmp_path, capsys):
    made = planning.Plan(probe.WINDOWS, "winget", better_bibtex=True)
    code = installing.install(made, home=tmp_path, terminal=lambda: True, run=_never,
                              ask=lambda _p: "yes", find_rscript=_never, transport=_serving())
    assert code == 0 and (tmp_path / XPI_NAME).read_bytes() == PLUGIN
    assert "no Downloads folder" in capsys.readouterr().out


def test_an_empty_plan_asks_nothing(tmp_path) -> None:
    made = planning.Plan(probe.LINUX, "apt")
    assert installing.install(made, home=tmp_path, terminal=_never, run=_never, ask=_never,
                              find_rscript=_never) == 0  # fmt: skip


# ---------------------------------------------------------------------------- the command


@pytest.fixture
def this_machine(tmp_path, monkeypatch):
    """`doctor.here()` as a machine with pandoc only."""
    fake = _machine(tmp_path, programs={"pandoc": "/bin/pandoc", "winget": "w"},
                    system=probe.WINDOWS, answers={"pandoc": "pandoc 3.14"})  # fmt: skip
    monkeypatch.setattr(doctor, "here", lambda: fake)
    return fake


def test_json_follows_its_schema_and_the_exit_says_something_is_missing(
        this_machine, tmp_path, capsys) -> None:  # fmt: skip
    assert main(["doctor", str(tmp_path), "--json"]) == 1
    said = json.loads(capsys.readouterr().out)
    Draft202012Validator(load_schema("doctor")).validate(said)
    assert said["project"] is None and "zotero" in said["lacking"]
    assert "DigitalScholar.Zotero" in said["plan"]["line"]


def test_text_names_what_is_missing_and_the_command(this_machine, tmp_path, capsys) -> None:
    assert main(["doctor", str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert "MISSING  Zotero" in out and "winget install" in out
    assert "manuscript-guard doctor --install" in out


def test_install_and_json_together_are_refused(this_machine, tmp_path) -> None:
    assert main(["doctor", str(tmp_path), "--install", "--json"]) == 2


def test_install_under_a_test_runner_has_no_terminal_and_installs_nothing(
        this_machine, tmp_path, monkeypatch) -> None:  # fmt: skip
    monkeypatch.setattr("sys.stdin.isatty", lambda: False, raising=False)
    monkeypatch.setattr(subprocess, "run", _never)
    assert main(["doctor", str(tmp_path), "--install"]) == 2
