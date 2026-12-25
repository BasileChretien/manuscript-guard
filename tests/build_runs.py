"""The ways a build ends, each as a project made ready, the options `build` is given and what
`--json` says of it: one that is refused, one that stops half way, one that cannot be sent, and
what each kind of file comes from. `tests/test_build_json.py` runs them, and
`tests/test_latex_build.py` those that need LaTeX.

`data/build_says.json` holds what each printed before `build` had `--json`, written by the code
of 0.2.573 (`plain`), so that the sentences stay as they were."""

from __future__ import annotations

import contextlib
import json
import re
import shutil
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
import yaml

DATA = Path(__file__).parent / "data"
TWIN = DATA / "latex" / "manuscript"
#: The profile of the journal the example names.
PROFILE = Path("profiles") / "journals" / "demo-journal.yaml"
#: Raw OpenXML the build writes as it is: a word its reader does not see.
HIDDEN = "`<w:r><w:rPr><w:vanish/></w:rPr><w:t>unseen</w:t></w:r>`{=openxml}"
#: TeX that prints in a PDF and that the Word writer would leave out.
TEX = "\\textit{a priori}"
#: What a PDF is made with, both named where neither is here, as on most machines of the CI.
LATEX = ("latexmk", "pdflatex")

Prepared = Callable[[Path, pytest.MonkeyPatch], None]


@dataclass(frozen=True)
class Then:
    """What `--json` says of a build: the kinds of file it made, in order; how the citations are
    written; the codes of why it is not to be sent, and of what is to be done before it is; and
    why it stopped, with what would work instead. Each list is one of words."""

    built: str = ""
    mode: str | None = None
    against: str = ""
    before: str = ""
    error: str | None = None
    instead: dict[str, Any] = field(default_factory=dict)
    #: Whether the engine chose the mode itself, and says why.
    chose: bool = False


@dataclass(frozen=True)
class Run:
    """A build: the options it is given, its exit, what `--json` says of it, and what is done to
    the example first."""

    name: str
    options: tuple[str, ...]
    exit: int
    then: Then
    prepare: Prepared = lambda project, patch: None
    #: Whether it needs LaTeX on this machine, besides pandoc.
    latex: bool = False


def main_text(project: Path) -> Path:
    return project / "manuscript" / "main.md"


def add(path: Path, text: str) -> None:
    path.write_text(f"{path.read_text(encoding='utf-8')}\n{text}\n", encoding="utf-8")


def change(path: Path, was: str, now: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert was in text, was
    path.write_text(text.replace(was, now, 1), encoding="utf-8")


def _profile(project: Path, **more: object) -> None:
    path = project / PROFILE
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    path.write_text(yaml.safe_dump({**document, **more}, sort_keys=False), encoding="utf-8")


def _unbound(project: Path, patch: pytest.MonkeyPatch) -> None:
    add(main_text(project), "A stray 7.31 level.")


def _no_such_figure(project: Path, patch: pytest.MonkeyPatch) -> None:
    add(main_text(project), "{{figure.nothing}}")


def _named(project: Path, patch: pytest.MonkeyPatch) -> None:
    _unbound(project, patch)
    (project / "copy").mkdir()
    patch.chdir(project)


def _zotero_keys_alone(project: Path, patch: pytest.MonkeyPatch) -> None:
    from conftest import cited_from_zotero_alone

    cited_from_zotero_alone(project)


def _live(project: Path, patch: pytest.MonkeyPatch) -> None:
    """Zotero holds every key and its filter is here, as far as the build can tell: pandoc runs
    without the filter, and the fields are counted as though it had made them."""
    from manuscript_guard.build import document
    from manuscript_guard.findings import Report

    _zotero_keys_alone(project, patch)
    nothing = project / "nothing.lua"
    nothing.write_text("return {}\n", encoding="utf-8")
    patch.setattr(document, "_require_zotero", lambda keys: Report())
    patch.setattr(document, "ensure_zotero_lua", lambda cache: nothing)
    patch.setattr(document, "_verify_live_fields",
                  lambda docx, citations=1: Report(counts={"zotero_fields": citations}))


def _live_supplement(project: Path, patch: pytest.MonkeyPatch) -> None:
    """Only the supplement cites a work that Zotero has."""
    from manuscript_guard.build import document
    from manuscript_guard.findings import Report

    _live(project, patch)
    add(_supplement(project), "The codes are an earlier cohort's [@fictionalClassSignal2019].")
    patch.setattr(document, "_verify_live_fields", lambda docx, citations=1: Report(counts={
        "zotero_fields": citations if docx.name.startswith("supplementary") else 0}))  # fmt: skip


def _no_filter(project: Path, patch: pytest.MonkeyPatch) -> None:
    """Zotero answers, and its filter for pandoc cannot be fetched."""
    import urllib.error
    import urllib.request

    from manuscript_guard.build import document

    def refuse(*args: Any, **named: Any) -> Any:
        raise urllib.error.URLError("no network")

    fetch = document.ensure_zotero_lua
    _live(project, patch)
    patch.setattr(document, "ensure_zotero_lua", fetch)
    patch.setattr(document, "LUA_URL", "https://example.org/zotero.lua")
    patch.setattr(urllib.request, "urlopen", refuse)


def _misread(project: Path, patch: pytest.MonkeyPatch) -> None:
    add(main_text(project), f"Codes were matched {TEX} only.")


def _supplement(project: Path) -> Path:
    return project / "manuscript" / "supplementary" / "S1_code_lists.md"


def _supplement_misread(project: Path, patch: pytest.MonkeyPatch) -> None:
    add(_supplement(project), f"Codes were matched {TEX} only.")


def _held_open(*names: str) -> Prepared:
    def prepare(project: Path, patch: pytest.MonkeyPatch) -> None:
        from manuscript_guard.build import document

        asked = document.refuse_held_open

        def refuse(output: Path) -> None:
            if output.name in names:
                raise document.DocumentHeldOpen(document.held_open(output))
            asked(output)

        patch.setattr(document, "refuse_held_open", refuse)

    return prepare


def _taken_away(project: Path, patch: pytest.MonkeyPatch) -> None:
    """The paper is moved or deleted while the build goes on to its supplement."""
    from manuscript_guard import cli

    supplement = cli._build_supplement

    def build(*args: Any, **named: Any) -> Path | None:
        (project / "build" / "manuscript.docx").unlink()
        return supplement(*args, **named)

    patch.setattr(cli, "_build_supplement", build)


def _without(*programs: str) -> Prepared:
    def prepare(project: Path, patch: pytest.MonkeyPatch) -> None:
        which = shutil.which
        patch.setattr(shutil, "which", lambda name, *more, **named: None if name in programs
                      else which(name, *more, **named))  # fmt: skip

    return prepare


def _blind(project: Path, patch: pytest.MonkeyPatch) -> None:
    """A journal that reviews blind, and a sentence that names an author."""
    _profile(project, blinding="double")
    change(project / "authors.yaml", "given: Ada\n    family: Example",
           "given: Anne\n    family: Fictional")  # fmt: skip
    change(main_text(project), "# Discussion\n\n",
           "# Discussion\n\nAs Anne Fictional showed before, this holds.\n\n")  # fmt: skip


def _blind_supplement(project: Path, patch: pytest.MonkeyPatch) -> None:
    _profile(project, blinding="double")
    change(project / "authors.yaml", "given: Ada\n    family: Example",
           "given: Anne\n    family: Fictional")  # fmt: skip
    add(_supplement(project), "Anne Fictional checked these codes.")


def _hidden(project: Path, patch: pytest.MonkeyPatch) -> None:
    add(main_text(project), f"A word {HIDDEN} here.")


def _hidden_in_the_supplement(project: Path, patch: pytest.MonkeyPatch) -> None:
    add(_supplement(project), f"A word {HIDDEN} here.")


def _unopened(project: Path, patch: pytest.MonkeyPatch) -> None:
    """The document built cannot be opened again to look for its live fields."""
    from manuscript_guard.build import document
    from manuscript_guard.findings import Finding, Report

    _live(project, patch)
    patch.setattr(document, "_verify_live_fields", lambda docx, citations=1: Report((Finding(
        gate="BUILD", code="docx-unreadable", path=docx,
        message="could not inspect the built document: it is no zip file"),)))  # fmt: skip


def _box(project: Path, patch: pytest.MonkeyPatch) -> None:
    _profile(project, boxes=[{"id": "highlights", "heading": "^highlights$", "file": "separate"}])
    change(main_text(project), "# Abstract\n",
           "# Highlights\n\n- The signal held at {{results.ror.point}}.\n\n# Abstract\n")


def _box_with(text: str) -> Prepared:
    def prepare(project: Path, patch: pytest.MonkeyPatch) -> None:
        _box(project, patch)
        change(main_text(project), "- The signal held at", f"- {text}\n- The signal held at")

    return prepare


def _live_box_with_a_picture(project: Path, patch: pytest.MonkeyPatch) -> None:
    _live(project, patch)
    _box_with("![A picture](figures/forest.png)")(project, patch)


def _box_and_a_supplement_misread(project: Path, patch: pytest.MonkeyPatch) -> None:
    _box(project, patch)
    _supplement_misread(project, patch)


def _code_links(project: Path, patch: pytest.MonkeyPatch) -> None:
    add(project / "paper.yaml", "code_links: true")


def _round_begun(project: Path, patch: pytest.MonkeyPatch) -> None:
    """The co-authors' pages go with the paper once a round has begun, but never in CI."""
    patch.delenv("CI", raising=False)
    (project / "checks").mkdir(exist_ok=True)


def _sent(project: Path, patch: pytest.MonkeyPatch) -> None:
    """A paper that was built and sent, and changed since."""
    from manuscript_guard.cli import main

    assert main(["build", str(project), "--offline", "--skip-checks"]) == 0
    for name in ("manuscript", "supplementary"):
        shutil.copy2(project / "build" / f"{name}.docx", project / f"sent-{name}.docx")
    shutil.rmtree(project / "build")
    change(main_text(project), "This analysis asks whether", "This analysis asks again whether")
    patch.chdir(project)


def _no_project(project: Path, patch: pytest.MonkeyPatch) -> None:
    (project / "paper.yaml").unlink()


def _twin(project: Path, patch: pytest.MonkeyPatch) -> None:
    """The example with a LaTeX manuscript."""
    shutil.rmtree(project / "manuscript")
    shutil.copytree(TWIN, project / "manuscript")


def _twin_with(typed: str) -> Prepared:
    def prepare(project: Path, patch: pytest.MonkeyPatch) -> None:
        _twin(project, patch)
        anchor = "\\section{Discussion}"
        change(project / "manuscript" / "main.tex", anchor, f"{typed}\n{anchor}")

    return prepare


def _twin_with_a_box(project: Path, patch: pytest.MonkeyPatch) -> None:
    """The example in LaTeX with a box that is a file of its own, where a command of the author's
    own refers to a table that is not in it."""
    _twin(project, patch)
    _profile(project, boxes=[{"id": "highlights", "heading": "^highlights$", "file": "separate"}])
    main = project / "manuscript" / "main.tex"
    change(main, "\\begin{document}",
           "\\newcommand{\\tabref}[1]{Table~\\ref{#1}}\n\\begin{document}")
    change(main, "\\section{Introduction}",
           "\\section*{Highlights}\nThe signal held (\\tabref{tab:nowhere}).\n\n"
           "\\section{Introduction}")  # fmt: skip


def _pdf_not_written(name: str, ready: Prepared) -> Prepared:
    """`build/<name>` cannot be written, as a reader that locks it keeps it."""

    def prepare(project: Path, patch: pytest.MonkeyPatch) -> None:
        ready(project, patch)
        write = Path.write_bytes

        def refused(path: Path, data: bytes) -> int:
            if path.name == name and path.parent.name == "build":
                raise PermissionError(13, "Permission denied", str(path))
            return write(path, data)

        patch.setattr(Path, "write_bytes", refused)

    return prepare


OFFLINE = ("--offline",)
UNCHECKED = ("--offline", "--skip-checks")
UNDEFINED = "See Table~\\ref{tab:nowhere}.\n"
SINCE = ("--marked-up", "--since", "sent-manuscript.docx")

BOTH = "manuscript supplement"
STOPPED = "stopped"


def _stopped(error: str, mode: str | None = None, built: str = "", *, chose: bool = False,
             **instead: Any) -> Then:  # fmt: skip
    return Then(built, mode, STOPPED, error=error, instead=instead, chose=chose)


RUNS = (
    Run("checked", OFFLINE, 0, Then(BOTH, "offline")),
    Run("checked as it is cited", (), 0, Then(BOTH, "offline", chose=True)),
    Run("refused by the checks", OFFLINE, 1, _stopped("checks-failing", skip_checks=True),
        _unbound),
    Run("unchecked", UNCHECKED, 0, Then(BOTH, "offline", "unchecked"), _unbound),
    Run("unchecked and named", (*UNCHECKED, "-o", "copy/count.docx"), 0,
        Then(BOTH, "offline", "unchecked"), _named),
    Run("not put together", UNCHECKED, 1, _stopped("build"), _no_such_figure),
    Run("live", (), 0, Then(BOTH, "live", before="refresh-in-word"), _live),
    Run("live, and Zotero is not there", (), 2,
        _stopped("zotero-not-ready", "live", offline=True), _zotero_keys_alone),
    Run("live, the supplement alone", ("--skip-checks",), 0,
        Then(BOTH, "live", before="refresh-in-word"), _live_supplement),
    Run("live, without Zotero's filter", (), 2, _stopped("build", "live", offline=True),
        _no_filter),
    Run("live, a box that cannot be apart", ("--skip-checks",), 2,
        _stopped("build", "live"), _live_box_with_a_picture),
    Run("live, and the document cannot be opened", (), 1, Then(BOTH, "live", "unreadable"),
        _unopened),
    Run("annotated", (*OFFLINE, "--annotated"), 0,
        Then("annotated", "offline", "annotated-copy")),
    Run("annotated and unchecked", (*UNCHECKED, "--annotated"), 0,
        Then("annotated", "offline", "annotated-copy"), _unbound),
    Run("annotated and marked up", (*OFFLINE, "--annotated", "--marked-up"), 2,
        _stopped("options")),
    Run("since, and not marked up", (*OFFLINE, "--since", "x.docx"), 2,
        _stopped("options", marked_up=True)),
    Run("annotated, since, and not marked up", (*OFFLINE, "--annotated", "--since", "x.docx"), 2,
        _stopped("options")),
    Run("misread", UNCHECKED, 1, _stopped("misread", "offline"), _misread),
    Run("supplement misread", UNCHECKED, 1,
        Then("manuscript", "offline", "unchecked stopped", error="misread"),
        _supplement_misread),
    Run("open in Word", OFFLINE, 2, _stopped("held-open", "offline"),
        _held_open("manuscript.docx")),
    Run("supplement open in Word", OFFLINE, 0,
        Then("manuscript", "offline", "supplement-not-built"), _held_open("supplementary.docx")),
    Run("the paper taken away", OFFLINE, 0, Then("supplement", "offline", "no-paper"),
        _taken_away),
    Run("no pandoc", OFFLINE, 2, _stopped("pandoc-missing", "offline"), _without("pandoc")),
    Run("names an author", UNCHECKED, 1, Then(BOTH, "offline", "names-author"), _blind),
    Run("supplement names an author", UNCHECKED, 1, Then(BOTH, "offline", "names-author"),
        _blind_supplement),
    Run("hides text", UNCHECKED, 1, Then(BOTH, "offline", "hides-text"), _hidden),
    Run("supplement hides text", UNCHECKED, 1, Then(BOTH, "offline", "hides-text"),
        _hidden_in_the_supplement),
    Run("a box apart", UNCHECKED, 0, Then("manuscript box supplement", "offline"), _box),
    Run("a box apart, and the supplement misread", UNCHECKED, 1,
        Then("manuscript box", "offline", "unchecked stopped", error="misread"),
        _box_and_a_supplement_misread),
    Run("code links", OFFLINE, 0, Then(f"{BOTH} code-links", "offline"), _code_links),
    Run("a round begun", OFFLINE, 0, Then(f"{BOTH} checker-page checker-page", "offline"),
        _round_begun),
    Run("marked up", (*UNCHECKED, *SINCE, "--since-supplement", "sent-supplementary.docx"), 0,
        Then(f"{BOTH} marked-up marked-up", "offline"), _sent),
    Run("marked up, the supplement not", (*UNCHECKED, *SINCE), 0,
        Then(f"{BOTH} marked-up", "offline", before="marked-up-copy"), _sent),
    Run("marked up, nothing sent", (*OFFLINE, "--marked-up"), 1,
        _stopped("marked-up", "offline", BOTH)),
    Run("marked up, no such document", (*OFFLINE, "--marked-up", "--since", "no.docx"), 1,
        _stopped("marked-up")),
    Run("no project", OFFLINE, 2, _stopped("project"), _no_project),
    Run("LaTeX", ("--skip-checks",), 0, Then(BOTH, "offline", "unchecked", chose=True), _twin,
        latex=True),
    Run("LaTeX, reviewed blind", ("--skip-checks",), 0,
        Then(BOTH, "offline", "unchecked", "names-not-read", chose=True),
        lambda project, patch: (_twin(project, patch), _profile(project, blinding="double"))[0],
        latex=True),
    Run("LaTeX, undefined", ("--skip-checks",), 0,
        Then(BOTH, "offline", "undefined-reference unchecked", chose=True),
        _twin_with(UNDEFINED), latex=True),
    Run("LaTeX, undefined at submission", ("--skip-checks", "--submission"), 1,
        Then(BOTH, "offline", "undefined-reference unchecked", chose=True),
        _twin_with(UNDEFINED), latex=True),
    # Two limits known-gaps.md has: the box's PDF prints `?`, and nothing says so; and the
    # marked-up copy is offered where a LaTeX manuscript has none.
    Run("LaTeX, undefined in a box", ("--skip-checks",), 0,
        Then("manuscript box supplement", "offline", "unchecked", chose=True),
        _twin_with_a_box, latex=True),
    Run("LaTeX, since, and not marked up", ("--since", "x.docx"), 2,
        _stopped("options", marked_up=True), _twin),
    Run("LaTeX, an error", ("--skip-checks",), 1, _stopped("latex", "offline", chose=True),
        _twin_with("\\undefinedcommandhere"), latex=True),
    Run("LaTeX, the supplement not written", ("--skip-checks",), 2,
        _stopped("not-written", "offline", "manuscript", chose=True),
        _pdf_not_written("supplementary.UNCHECKED.pdf", _twin), latex=True),
    Run("LaTeX, not installed", ("--skip-checks",), 2,
        _stopped("latex-missing", "offline", chose=True),
        lambda project, patch: (_twin(project, patch), _without(*LATEX)(project, patch))[0]),
    Run("LaTeX, annotated", ("--annotated",), 2, _stopped("options"), _twin),
    Run("LaTeX from Markdown", ("--latex", "--skip-checks"), 0,
        Then("latex-source manuscript box supplement", "offline", chose=True), _box, latex=True),
    Run("LaTeX from Markdown, undefined in a box", ("--latex", "--skip-checks"), 0,
        Then("latex-source manuscript box supplement", "offline", "undefined-reference",
             chose=True), _box_with("See `\\ref{tab:nowhere}`{=latex}."), latex=True),
    Run("LaTeX from Markdown, not installed", ("--latex", "--skip-checks"), 2,
        _stopped("latex-missing", "offline", chose=True, latex=False), _without(*LATEX)),
    Run("LaTeX from Markdown, refused", ("--latex",), 1,
        _stopped("checks-failing", skip_checks=True), _unbound),
    Run("LaTeX from Markdown, marked up", ("--latex", "--marked-up"), 2,
        _stopped("options", latex=False)),
)  # fmt: skip


SAYS = DATA / "build_says.json"


def plain(text: str, project: Path) -> str:
    """What a build printed, as it reads on any machine: the project's folder by one name, a
    path with forward slashes, and each number as `#`, which the example's own changes move."""
    text = text.replace(chr(92) * 2, chr(92)).replace(str(project), "<paper>").replace(chr(92), "/")
    return re.sub(r"[0-9]+", "#", text.replace(project.as_posix(), "<paper>"))


def said_of(run: Run, project: Path, patch: pytest.MonkeyPatch, capsys: Any,
            *more: str) -> tuple[int, str, str]:  # fmt: skip
    """`run`, on `project`, with `more` options: its exit, and the two streams. What it found
    is said as `<findings>`, whose sentences are the gates' own."""
    from manuscript_guard.cli import main
    from manuscript_guard.findings import Report

    run.prepare(project, patch)
    patch.setattr(Report, "render", lambda *args, **named: "<findings>")
    capsys.readouterr()
    code = main(["build", str(project), *run.options, *more])
    return code, *capsys.readouterr()


def before(run: Run) -> dict[str, Any]:
    """What `run` printed before `build` had `--json`, and its exit."""
    return json.loads(SAYS.read_text(encoding="utf-8"))[run.name]


def holds(run: Run, project: Path, patch: pytest.MonkeyPatch, capsys: Any) -> None:
    """`run`, asked for nothing more: what it printed is what it printed before `build` had
    `--json`; and what `--json` prints of the same build is what `run` says of it."""
    from held_json import held

    from manuscript_guard import build_told

    kept, recording = [], build_told.recording

    @contextlib.contextmanager
    def keeping() -> Iterator[Any]:
        with recording() as told:
            kept.append(told)
            yield told

    patch.setattr(build_told, "recording", keeping)
    code, out, err = said_of(run, project, patch, capsys)
    was = before(run)
    assert (plain(out, project).splitlines(), plain(err, project).splitlines()) == (
        was["out"], was["err"])  # fmt: skip
    assert code == run.exit == was["exit"]
    said = held("build", build_told.as_json(kept[-1]))
    then = run.then

    def each(codes: list[str]) -> str:
        return " ".join(dict.fromkeys(codes))

    assert " ".join(one["kind"] for one in said["built"]) == then.built
    assert (said["mode"], said["mode_why"] is not None) == (then.mode, then.chose)
    assert each([one["code"] for one in said["not_sendable"]]) == then.against
    assert each([one["code"] for one in said["before_sending"]]) == then.before
    assert said["sendable"] == (not then.against) and said["ok"] == (run.exit == 0)
    error = said["error"] or {"code": None, "instead": []}
    assert error["code"] == then.error
    assert [one["values"] for one in error["instead"]] == ([then.instead] if then.instead else [])
    for one in said["built"]:
        assert one["checked"] == ("unchecked" not in then.against and "UNCHECKED" not in one["path"]
                                  and run.name != "annotated and unchecked")  # fmt: skip
