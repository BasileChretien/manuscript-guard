"""Every gate and every command says what it does when it reads nothing.

A check that read nothing and passed is the failure this toolkit exists to prevent, and it
has happened here more than once: `audit --strict` of an empty paper printed "0 numeric
tokens" and exited 0; `bind` said "every number in the manuscript is accounted for" of a
folder that held no Markdown; a manuscript in `.qmd` failed `check` only through the
results it left unquoted. So each gate and each subcommand is in a table here, with what it
reads and what it does when that is nothing: a finding it reports, an exit code, or a
written reason why reading nothing is fine. One missing from the table fails the test, so a
new gate or command needs that decision before it is merged.

Where the table names a finding or an exit code, it is checked on a project with no
manuscript, no results and no figures: what `init` makes, less its `main.md`.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path

import pytest

from manuscript_guard import cli, running
from manuscript_guard.cli import build_parser, main


@dataclass(frozen=True)
class Zero:
    """What a gate or a command reads, and what it does when that is nothing."""

    reads: str
    #: For a gate, the key in `Report.counts` that says how much it read.
    count: str | None = None
    #: The finding reported when it read nothing, on a project with nothing in it.
    finding: str | None = None
    #: A command's exit code when it read nothing, and how it is run to show that.
    exits: int | None = None
    argv: tuple[str, ...] = ()
    #: Why reading nothing is fine, where it says nothing.
    why: str = ""


_NO_MANUSCRIPT = "the manuscript is empty, and G2 says so (`manuscript-empty`)"

GATES = {
    "G1": Zero("each results fragment, its script and its inputs", "fragments_checked",
               finding="no-results"),
    "G2": Zero("every number in the manuscript", "numeric_atoms", finding="manuscript-empty"),
    "G3": Zero("each figure, its script and its render", "figures_checked",
               why="a paper may have no figure"),
    "G4": Zero("the journal's profile and the main text", None, finding="no-journal-chosen"),
    "G6": Zero("the manuscript's prose", "prose_words", why=_NO_MANUSCRIPT),
    "G7": Zero("the citations, and the literature ledger", "citations",
               why="a paper may cite nothing and quote no number from the literature"),
    "G8": Zero("the quoted results that carry a number", "value_collisions",
               why="no results is G0's `no-results`"),
    "G8r": Zero("the reporting checklists the paper declares", "checklists",
                why="a paper may declare no reporting guideline; the reporting-checklist "
                "skill asks for one"),
    "G9": Zero("the analysis files, and the Methods paired with their steps", "analysis_files",
               why="with no analysis code there is nothing to read the Methods against"),
    "G10": Zero("the review of each figure", "figures_reviewed", why="no figure, no review"),
    "G11": Zero("the review panels and their readings", "review_rounds", finding="no-review"),
    "G12": Zero("the analysis plan, and the registrations paper.yaml lists", "design_sections",
                why="with no analysis code no plan is asked for; with code and no plan it "
                "is `no-analysis-plan`; a paper may list no registration, and a trial that "
                "lists none is `registration-missing`"),
    "G13": Zero("the rounds of revision", "revision_rounds",
                why="before a journal has answered there is nothing to respond to"),
    "G14": Zero("the manuscript's words", "abbreviations_read", why=_NO_MANUSCRIPT),
    "G15": Zero("the models the analysis fitted", "models",
                why="an analysis may fit no model"),
    "G16": Zero("the data dictionary, and the counts its checks made", None,
                why="a project keeps a data dictionary where it plans or reads data; with "
                "none, nothing is asked of the data"),
    "BUILD": Zero("each document as pandoc reads it", "documents_read_for_tex",
                  why=_NO_MANUSCRIPT),
}

#: `{project}` is the empty project; `{empty}` an empty Markdown file beside it.
COMMANDS = {
    "approve": Zero("the authors in authors.yaml", exits=2,
                    argv=("approve", "{project}", "--as", "Nobody Listed")),
    "audit": Zero("the papers and figures given, a PDF's text among them, against the "
                  "outputs given",
                  why="exits 1 under --strict when it read no number "
                  "(tests/test_cli.py, `test_audit_strict_fails_a_paper_with_no_number_in_it`); "
                  "a PDF that gives no text, or none pdftotext is there to read, is refused, "
                  "exit 2 (tests/test_audit_pdf.py); "
                  "and an empty project holds no paper to give it"),
    "screen": Zero("the files it is given", exits=2,
                   argv=("screen", "{project}/no-such-letter.pdf")),
    # A version that is not there, or holds no words, is refused: there is nothing to set
    # beside the other; so is a PDF with no text, or with no pdftotext to read it.
    "compare": Zero("two versions of a paper, a PDF's text among them, and the letter and the "
                    "comments given",
                    exits=2, argv=("compare", "{project}/v1.md", "{project}/v2.md")),
    "confidential": Zero("the mark of a folder that holds somebody else's paper, and its files",
                         exits=2, argv=("confidential", "show", "{project}")),
    "bind": Zero("every unbound number in the manuscript", exits=2, argv=("bind", "{project}")),
    "build": Zero("the manuscript, once the gates pass",
                  why="the gates run first, and an empty manuscript fails them from the drafting "
                      "stage"),
    "check": Zero("every gate", exits=1, argv=("check", "{project}", "--stage", "drafting")),
    "checker": Zero("the items a co-author is asked to check", exits=2,
                    argv=("checker", "build", "{project}")),
    "checklist": Zero("the reporting guidelines the paper declares", exits=2,
                      argv=("checklist", "{project}")),
    # Off unless paper.yaml turns it on, and a project with nothing in it does not: each verb
    # refuses, saying how to turn it on.
    "communicate": Zero("the brief, the texts and the graphical abstract under communication/",
                        exits=2, argv=("communicate", "check", "{project}")),
    "dictionary": Zero("the data dictionary", exits=2,
                       argv=("dictionary", "{project}", "--csv", "{project}/out.csv")),
    "explain": Zero("the numbers of the file it is given, and its sentences that claim on "
                    "neither a result nor a citation",
                    why="it explains one file and says when that file holds no number; a "
                    "file with no such sentence lists none, as `check` notes none"),
    "fetch": Zero("a reporting guideline's published checklist",
                  why="it downloads what it is named, and refuses a name it does not know"),
    "hook": Zero("an agent tool's event", why="a hook never stops the tool that called it"),
    "impact": Zero("the records the gates read, for each file named or changed",
                   why="it says so when nothing has changed, and when nothing the gates "
                   "record depends on a file"),
    "import": Zero("a co-author's returned .docx",
                   why="a document it cannot read back is refused (exit 1)"),
    "init": Zero("nothing: it writes a project", why="it makes the files the others read"),
    "doctor": Zero("this machine's programs, and whether the folder is a project and in what",
                   why="it is about the machine: it names each program, found or not, inside "
                   "a project or outside one"),
    "install-skills": Zero("the plugin's skills", why="it refuses when it finds none (exit 2)"),
    "journal": Zero("the journal profiles", why="it lists what there is, none included"),
    "lsp": Zero("the editor's messages, and the project of each document it is sent",
                why="it is a server and waits on its input, so it is not run here; a file "
                "in no project gets no diagnostics, and its log says so"),
    "mcp": Zero("an agent's calls, each of them one of the commands listed here",
                why="it is a server and waits on its input, so it is not run here; what a "
                "command says of a folder with nothing to read is the tool's answer"),
    "serve": Zero("a front end's requests: what the engine can do, and its map",
                  why="it is a server and waits on its input, so it is not run here; it reads "
                  "no project, and a map of another shape is refused with an error"),
    "lookup": Zero("the DOIs and PMIDs of the cited references", exits=2,
                   argv=("lookup", "{project}")),
    "methods": Zero("the analysis files", why="it prints `analysis_files`, 0 included"),
    "models": Zero("the models the analysis fitted", why="it says when there are none"),
    # Its exit says it decided, not what it found: that is check's.
    "next": Zero("every gate, as check runs them, and what the project has chosen", exits=0,
                 argv=("next", "{project}")),
    "palettes": Zero("the palettes shipped with the toolkit, nothing of a project",
                     why="it lists them all, and says so when a filter leaves none (exit 1)"),
    "record": Zero("the stored copy of the work it is given, and for a passage the sentence",
                   exits=2, argv=("record", "passage", "{project}", "--citekey", "a2020",
                                  "--locator", "p. 1", "--sentence", "It rose.",
                                  "--passage", "The rate rose in each year")),
    "passages": Zero("the sentences that cite, and the passages recorded for them",
                     why="it prints how many cited statements carry a passage, 0 of 0 "
                     "included"),
    "read": Zero("a part of the paper as an agent is given it: its text, its results, its "
                 "references or its analysis scripts",
                 why="it lists what there is, nothing included; a file or a section there is "
                 "none of is refused (exit 2)"),
    "references": Zero("the sentences that cite, the claims of novelty or absence, and "
                       "literature/currency.yaml; with --search or --replay, one entry and "
                       "its recorded searches",
                       why="it prints how many claims are in scope, 0 included; --search and "
                       "--replay refuse an entry there is none of (exit 2)"),
    "related": Zero("the earlier outputs in literature/related.yaml", exits=2,
                    argv=("related", "{project}")),
    "render": Zero("the manuscript", why="it says how many files it rendered, 0 included"),
    "values": Zero("the results, for a LaTeX manuscript's values file", exits=2,
                   argv=("values", "{project}")),
    # A mismatch at a place is what fails it; a manuscript that binds nothing has none.
    "trace": Zero("each results and literature value the manuscript binds, and the place in "
                  "an input each names",
                  why="it says the manuscript binds no value, so nothing is traced "
                  "(tests/test_trace.py, `test_an_empty_project_has_nothing_to_trace`)"),
    "respond": Zero("the rounds of revision", exits=1, argv=("respond", "{project}")),
    "review": Zero("the review panels", why="it says there are none, and G11 says `no-review`"),
    "reworded": Zero("the manuscript now and as it was",
                     why="it prints how many files it compared, 0 included"),
    "sign": Zero("the findings a named person may sign off", exits=2,
                 argv=("sign", "{project}", "--as", "Nobody Listed", "--finding", "G15/x/y")),
    "declare": Zero("authors.yaml, for the author who declares and what it declares already",
                    exits=2, argv=("declare", "ai-use", "{project}", "--as", "Nobody Listed",
                                   "--none")),
    "search": Zero("the query it is given, then the registries' answers", exits=2,
                   argv=("search", "")),
    # The empty project's stage is already `design`, which `set stage design` leaves with
    # exit 0; a journal, where the project has no profile and no shortlist, is refused.
    # A project with nothing answered in design/setup.yaml is asked every question still
    # blank, and `apply` refuses to write while one is open.
    "setup": Zero("design/setup.yaml, the answers, and what paper.yaml and authors.yaml hold",
                  exits=1, argv=("setup", "apply", "{project}")),
    "set": Zero("paper.yaml, and for target_journal the journal profiles and the shortlist",
                exits=2, argv=("set", "target_journal", "any-journal", "--path", "{project}")),
    "stages": Zero("nothing: it prints the stages", why="it reads the policy table only"),
    # With nothing recorded it says so and exits 1; the suite records nothing (conftest).
    "report-issue": Zero("the failures recorded on this machine, or the title or snippet given",
                         exits=1, argv=("report-issue",)),
    "style": Zero("the citation style the journal's profile names", exits=2,
                  argv=("style", "{project}")),
    "proof": Zero("the proof given, against the document in the submission pack", exits=2,
                  argv=("proof", "{project}/paper.yaml", "{project}")),
    "covering-letter": Zero("the covering letter to the journal", exits=1,
                            argv=("covering-letter", "{project}")),
    "submit": Zero("every gate at the submission stage, then the build", exits=1,
                   argv=("submit", "{project}")),
    "cite": Zero("nothing: it prints the toolkit's own entry", why="it reads the package only"),
    "sync-bib": Zero("the citations in the manuscript", exits=2, argv=("sync-bib", "{project}")),
    "sync-sources": Zero("the citations in the manuscript", exits=2,
                         argv=("sync-sources", "{project}")),
    "transcribe": Zero("the reporting guidelines' sources",
                       why="a recipe whose source is missing is counted as failed (exit 1)"),
    "verify": Zero("the results fragments, re-run", exits=2, argv=("verify", "{project}")),
    # Nothing in harvest.yaml, or no file, is said, and nothing is written.
    "harvest": Zero("the outputs harvest.yaml names", exits=2,
                    argv=("harvest", "--path", "{project}")),
    # No vault registered on this machine: it says so, and exits 2.
    "vault": Zero("the vault this machine registers: its folder listed, each file opened",
                  exits=2, argv=("vault", "check", "--path", "{project}")),
    "package": Zero("the results fragments, and the files that made them", exits=2,
                    argv=("package", "{project}")),
    # A plan's deposit with no plan is refused; a release with no results fails its check.
    "deposit": Zero("the analysis plan, the package or the manuscript, as the bundle holds",
                    exits=2, argv=("deposit", "{project}", "--target", "zenodo", "--bundle",
                                   "preregistration")),
}


def _subcommands() -> set[str]:
    parser = build_parser()
    (found,) = [a for a in parser._actions if isinstance(a, argparse._SubParsersAction)]
    return set(found.choices)


def _gates_run(root: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[set[str], object]:
    """The names `check` runs its gates under, and its report."""
    names: set[str] = set()
    guarded = running.guarded

    def recording(name, gate, unreadable=()):
        names.add(name)
        return guarded(name, gate, unreadable)

    monkeypatch.setattr(running, "guarded", recording)
    report, _project, _stage, _deferred = running.run_all(root, stage="drafting")
    return names, report


@pytest.fixture
def empty(tmp_path: Path) -> Path:
    """What `init` makes, with no manuscript and no plan: no results, no figures, no panel."""
    root = tmp_path / "paper"
    assert main(["init", str(root)]) == 0
    for path in (*(root / "manuscript").rglob("*.md"), root / "design" / "plan.md"):
        path.unlink()
    return root


def test_every_command_is_in_the_table() -> None:
    assert set(COMMANDS) == _subcommands()


def test_every_gate_is_in_the_table(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    names, report = _gates_run(project, monkeypatch)
    assert set(GATES) == names
    missing = {
        name: zero.count
        for name, zero in GATES.items()
        if zero.count is not None and zero.count not in report.counts
    }
    assert not missing, f"counts no gate reports on the example: {missing}"


def test_each_entry_says_what_happens_when_nothing_is_read() -> None:
    for name, zero in {**GATES, **COMMANDS}.items():
        said = [zero.finding, zero.exits, zero.why.strip() or None]
        assert sum(part is not None for part in said) == 1, name
        assert zero.reads, name
        assert zero.exits is None or zero.argv, name


def test_a_gate_that_reads_nothing_says_what_the_table_says(
    empty: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _names, report = _gates_run(empty, monkeypatch)
    codes = {finding.code for finding in report.findings}
    for name, zero in GATES.items():
        if zero.count is not None:
            assert not report.counts.get(zero.count), (name, "the empty project is not empty")
        if zero.finding is not None:
            assert zero.finding in codes, (name, zero.finding, sorted(codes))


@pytest.mark.parametrize("name", sorted(n for n, z in COMMANDS.items() if z.exits is not None))
def test_a_command_that_reads_nothing_exits_as_the_table_says(
    empty: Path, name: str, capsys: pytest.CaptureFixture[str]
) -> None:
    zero = COMMANDS[name]
    argv = [part.format(project=empty) for part in zero.argv]
    assert main(argv) == zero.exits, capsys.readouterr()


# ---------------------------------------------------------------------------- LaTeX

#: What each command does with a LaTeX manuscript (DESIGN.md, "LaTeX manuscripts", step 1),
#: and how it is run to show it. A command that reads the manuscript only as Markdown read
#: nothing of one and said it found nothing, "rendered 0 files" or "cites nothing", or read the
#: `.tex` as Markdown: it refuses with a sentence and exits 2. One that reads it does so
#: through the reader, `check` with `not-read-in-latex` for each check not taught LaTeX yet.
#: `{tex}` is the project's `main.tex`. A command leaves "refuses" in the step that teaches it.
LATEX = {
    "approve": ("reads", ("approve", "{project}", "--as", "Nobody Listed")),
    # It reads a `.tex` named with the files it inputs, as G2 reads them (Task 3, PR 1).
    "audit": ("reads", ("audit", "{tex}", "--against", "{project}/results")),
    # It reads the files it is given, whatever the manuscript is written in.
    "screen": ("no manuscript", ("screen", "{tex}")),
    # It reads a `.tex` named with the files it inputs, as the Markdown its document prints.
    "compare": ("reads", ("compare", "{tex}", "{tex}")),
    # It copies and lists files, and reads none.
    "confidential": ("no manuscript", ("confidential", "show", "{project}")),
    # It reads each file as G2 does and offers `\\mg{...}` (step 12).
    "bind": ("reads", ("bind", "{project}")),
    # It compiles the PDF with latexmk (step 9).
    "build": ("reads", ("build", "{project}")),
    "check": ("reads", ("check", "{project}")),
    "checker": ("refuses", ("checker", "build", "{project}")),
    "checklist": ("no manuscript", ("checklist", "{project}")),
    # The brief quotes a LaTeX manuscript's printed view, and its quotes are held to that.
    "communicate": ("reads", ("communicate", "check", "{project}")),
    "dictionary": ("no manuscript", ("dictionary", "{project}")),
    "explain": ("reads", ("explain", "{tex}")),
    "fetch": ("no manuscript", ("fetch", "STROBE")),
    "hook": ("reads", ("hook", "session-start")),
    # Each save runs `check`, which reads it, and what is typed is read in its document.
    "lsp": ("reads", ("lsp",)),
    # Each of its tools runs a command of this table.
    "mcp": ("reads", ("mcp", "{project}")),
    # It describes the engine and reads no project.
    "serve": ("no manuscript", ("serve",)),
    "impact": ("refuses", ("impact", "{project}/paper.yaml")),
    "import": ("refuses", ("import", "{project}/returned.docx", "{project}")),
    # Without `--latex` it would put `main.md` beside `main.tex` (step 12).
    "init": ("refuses", ("init", "{project}")),
    "install-skills": ("no manuscript", ("install-skills",)),
    # It reads whether the manuscript is LaTeX, to say whether pandoc or LaTeX is needed.
    "doctor": ("reads", ("doctor", "{project}")),
    "journal": ("no manuscript", ("journal",)),
    # They find the citations through the reader's `citation_uses` (step 5).
    "lookup": ("reads", ("lookup", "{project}", "--dry-run")),
    # G9, G15, G7's passages, G8's earlier outputs and G13 read LaTeX from step 8.
    "methods": ("reads", ("methods", "{project}")),
    "models": ("reads", ("models", "{project}")),
    # It runs the gates as check does; the co-author checker is left out, with a note.
    "next": ("reads", ("next", "{project}")),
    # It packages the results, the scripts and the inputs whatever the format, and the `.tex`
    # sources with `--with-manuscript`; BOUND.md reads LaTeX's bindings (`deposit/bound.py`).
    "package": ("reads", ("package", "{project}")),
    # The arXiv bundle is the submission folder `submit` writes of the LaTeX source.
    "deposit": ("reads", ("deposit", "{project}", "--target", "arxiv", "--bundle", "preprint")),
    "palettes": ("no manuscript", ("palettes",)),
    "passages": ("reads", ("passages", "{project}")),
    # A section is given in LaTeX, and its headings are found in the Markdown view.
    "read": ("reads", ("read", "text", "{project}")),
    # It finds the citing sentence as `passages` does.
    "record": ("reads", ("record", "passage", "{project}", "--citekey", "a2020", "--locator",
                         "p. 1", "--sentence", "It rose.", "--passage", "The rate rose")),
    "proof": ("refuses", ("proof", "{project}/proof.pdf", "{project}")),
    # Its claims are G7's cited sentences, which read LaTeX from step 8; its proposals as
    # Word comments are written into a Markdown manuscript's build, as `review --suggestions`'
    # edits are.
    "references": ("refuses", ("references", "{project}", "--comments")),
    "related": ("reads", ("related", "{project}")),
    "render": ("refuses", ("render", "{project}")),
    "respond": ("refuses", ("respond", "{project}", "--from", "{project}/returned.docx")),
    # A panel is sent the documents as the submission folder writes them (step 12); the
    # edits its readings suggest are written into a Word copy, which is Markdown's.
    "review": ("refuses", ("review", "{project}", "--suggestions", "--round", "1")),
    "reworded": ("refuses", ("reworded", "{project}")),
    "search": ("no manuscript", ("search", "hepatic injury")),
    "sign": ("reads", ("sign", "{project}", "--as", "Nobody Listed", "--finding", "G15/x/y")),
    # Where the statement is placed, and how a binding is written there.
    "declare": ("reads", ("declare", "ai-use", "{project}", "--as", "Nobody Listed", "--none")),
    "set": ("no manuscript", ("set", "stage", "design", "--path", "{project}")),
    "setup": ("no manuscript", ("setup", "questions", "{project}")),
    "stages": ("no manuscript", ("stages",)),
    "report-issue": ("no manuscript", ("report-issue", "--list")),
    "style": ("no manuscript", ("style", "{project}")),
    # It packs the source as one folder that compiles alone (step 10).
    # The letter is Markdown, whatever the manuscript is written in.
    "covering-letter": ("no manuscript", ("covering-letter", "{project}")),
    "submit": ("reads", ("submit", "{project}")),
    "cite": ("no manuscript", ("cite",)),
    "sync-bib": ("reads", ("sync-bib", "{project}")),
    "sync-sources": ("reads", ("sync-sources", "{project}")),
    "transcribe": ("no manuscript", ("transcribe",)),
    "values": ("reads", ("values", "{project}")),
    # It lists the bindings BOUND.md lists, of a LaTeX manuscript too (`deposit/bound.py`).
    "trace": ("reads", ("trace", "{project}")),
    "verify": ("no manuscript", ("verify", "{project}")),
    "harvest": ("no manuscript", ("harvest", "--path", "{project}")),
    "vault": ("no manuscript", ("vault", "check", "--path", "{project}")),
}


@pytest.fixture
def latex(empty: Path) -> Path:
    """The empty project with a LaTeX manuscript in it."""
    (empty / "manuscript" / "main.tex").write_text(
        "\\documentclass{article}\n\\begin{document}\nOf 4100 reports.\n\\end{document}\n",
        encoding="utf-8",
    )
    return empty


def _parsed(argv: tuple[str, ...], root: Path):
    tex = root / "manuscript" / "main.tex"
    return build_parser().parse_args([part.format(project=root, tex=tex) for part in argv])


def test_every_command_says_what_it_does_with_latex() -> None:
    assert set(LATEX) == _subcommands()
    # The table says what the code does: the refusing ones are those the guard holds.
    refusing = {name for name, (kind, _argv) in LATEX.items() if kind == "refuses"}
    assert refusing == set(cli._MARKDOWN_COMMANDS)


@pytest.mark.parametrize("name", sorted(n for n, (kind, _) in LATEX.items() if kind == "refuses"))
def test_a_command_that_reads_only_markdown_refuses_a_latex_manuscript(
    latex: Path, name: str, capsys: pytest.CaptureFixture[str]
) -> None:
    _kind, argv = LATEX[name]
    tex = latex / "manuscript" / "main.tex"
    assert main([part.format(project=latex, tex=tex) for part in argv]) == 2
    said = capsys.readouterr().err
    assert "LaTeX" in said and said.count("\n") == 1, said
    assert not (latex / "manuscript" / "main.md").exists()


@pytest.mark.parametrize("name", sorted(n for n, (kind, _) in LATEX.items() if kind != "refuses"))
def test_a_command_that_reads_latex_or_no_manuscript_is_not_refused(latex: Path, name: str) -> None:
    _kind, argv = LATEX[name]
    assert cli._refused_for_latex(_parsed(argv, latex)) is None


def test_the_refusal_is_for_a_latex_manuscript_only(empty: Path) -> None:
    """A Markdown manuscript, a review that only shows where it stands, and lookup's journals
    are read as before."""
    (empty / "manuscript" / "main.md").write_text("# Results\n", encoding="utf-8")
    for argv in (("render", "{project}"), ("bind", "{project}"), ("init", "{project}")):
        assert cli._refused_for_latex(_parsed(argv, empty)) is None, argv
    # A header pandoc includes, named `main.tex` and declaring no class, beside it, and a
    # `.tex` named to `impact`, which follows the records of any file (round 1 of #404).
    (empty / "manuscript" / "main.tex").write_text("\\usepackage{booktabs}\n", "utf-8")
    for argv in (("render", "{project}"), ("impact", "{tex}")):
        assert cli._refused_for_latex(_parsed(argv, empty)) is None, argv
    (empty / "manuscript" / "main.md").unlink()
    (empty / "manuscript" / "main.tex").write_text("\\documentclass{article}\n", "utf-8")
    for argv in (
        ("review", "{project}"), ("lookup", "{project}", "--journals"),
        # The RRIDs a LaTeX manuscript types are read as G7 reads them.
        ("lookup", "{project}", "--resources"),
        # A design round reads the plan, and a design override is no G15 finding (round 1 of
        # #404).
        ("review", "{project}", "--design", "--run"),
        ("sign", "{project}", "--as", "A", "--finding", "G12/design-override/1/x"),
        # Taking an earlier output's copy reads no manuscript.
        ("related", "{project}", "--take"),
        # `--files` is a flag here, no list of files (main's `review --files`).
        ("review", "{project}", "--files"),
        # What the records show of a model's work reads no manuscript.
        ("review", "{project}", "--ai-use"),
        # A round opened, and one checked, read a LaTeX manuscript (step 8).
        ("respond", "{project}", "--open"), ("respond", "{project}"),
        # The claims of reference currency, and a reply in Word read, read a LaTeX manuscript.
        ("references", "{project}"),
        ("references", "{project}", "--assess", "c1", "--reply", "1", "--says", "agrees",
         "--quote", "x", "--as", "A"),
    ):  # fmt: skip
        assert cli._refused_for_latex(_parsed(argv, empty)) is None, argv
