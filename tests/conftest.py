"""Shared fixtures: a working copy of the example project, and a check that a scan is linear.

The example is built once per test session and then copied, rather than re-running the
analysis and a matplotlib render for every test. Tests mutate their copy freely, so the
copy has to be per test; only the expensive part is shared.
"""

from __future__ import annotations

import atexit
import faulthandler
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zlib
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from typing import Any

import pytest

REPO = Path(__file__).resolve().parent.parent
EXAMPLE = REPO / "example"

SCRIPTS = (
    "analysis/00_simulate.py",
    "analysis/01_disproportionality.py",
    "figures/forest.py",
)

IGNORE = shutil.ignore_patterns("build", "__pycache__", ".pytest_cache")

#: Set by CI to the pandoc version it installs. Every test that needs pandoc skips without
#: it, which is right on a contributor's machine and was wrong on CI: no test job had
#: pandoc, and none failed for want of it.
REQUIRE_PANDOC = "MANUSCRIPT_GUARD_REQUIRE_PANDOC"

#: Set by CI's `latex` job to the TeX Live it installs, as it is named on the first line
#: `pdflatex --version` prints ("TeX Live 2023"). The tests that compile skip without LaTeX,
#: which is right on a contributor's machine; with this set, the suite refuses to start
#: unless latexmk is on PATH and pdfLaTeX is that TeX Live (step 9).
REQUIRE_LATEX = "MANUSCRIPT_GUARD_REQUIRE_LATEX"

#: Set by CI to the poppler it installs, as `pdftotext -v` names its version ("24.04.0").
#: The tests that rebuild a PDF's paragraphs from where each word is set skip where the
#: pdftotext asked for each word's place (`pdf_program.places_program`: the one
#: `MANUSCRIPT_GUARD_POPPLER` names, else the first poppler on PATH that reads a PDF) is not
#: poppler's; with this set, the suite refuses to start unless it is that poppler's.
REQUIRE_POPPLER = "MANUSCRIPT_GUARD_REQUIRE_POPPLER"

#: The version on the line that names the program, wherever that line falls in the output.
#: pandoc 3.8 and later print "pandoc"; earlier releases print the name they were started
#: by, which on Windows ends in ".exe", in whatever case `shutil.which` gave the path.
PANDOC_VERSION_LINE = re.compile(r"^pandoc(?i:\.exe)?\s+(\S+)", re.MULTILINE)


#: `check` and `build` say when a copy of the skills in the user's home is from another
#: release. Whoever runs the suite may have such a copy, and the tests that read stderr must
#: not depend on it, in this process or in one they start. So the suite looks in a folder
#: that is not there: one under a directory made for this run and removed after it, so that
#: a test that wrote there by mistake leaves nothing for the next run to read.
_FOR_THIS_RUN = Path(tempfile.mkdtemp(prefix="manuscript-guard-tests-"))
atexit.register(shutil.rmtree, _FOR_THIS_RUN, ignore_errors=True)
os.environ["MANUSCRIPT_GUARD_USER_SKILLS"] = str(_FOR_THIS_RUN / "no-user-skills")

#: A failure the tool did not expect is recorded in a folder of the user's
#: (`diagnostics.crashes`). The suite records nothing, so that a test that makes a gate or a
#: hook fail on purpose neither writes into the folder of whoever runs it nor puts a line into
#: another test's session start; and where a test lifts that, the folder is this run's. The
#: tests of the record turn it on, in a folder of their own.
os.environ["MANUSCRIPT_GUARD_NO_REPORTS"] = "1"
os.environ["MANUSCRIPT_GUARD_REPORTS"] = str(_FOR_THIS_RUN / "reports")
#: And so are the locks that hold a paper while a command runs in it (`hold`).
os.environ["MANUSCRIPT_GUARD_HOLDS"] = str(_FOR_THIS_RUN / "holds")
#: And an error the tool did not expect is let through as a traceback, as before `main` said
#: it in one sentence (#477): a test that knows a fault by its exception or its traceback
#: would otherwise pass on the sentence. Off a CI runner it passed so: the property of
#: tests/test_generated_sessions.py took an import that raised for one that wrote nothing.
#: The tests of the sentence and the record lift it.
os.environ["MANUSCRIPT_GUARD_DEBUG"] = "1"
#: And no test asks the Zotero of the machine it runs on, in this process or in one it
#: starts: with Zotero open, G7's ping and lookup in every `check` and the probe of every
#: build read the real library (round 2 of #811). A test marked `real_zotero` is let
#: through (`zotero_kept_away`), and a test that fakes the transport lifts it in the test.
os.environ["MANUSCRIPT_GUARD_NO_ZOTERO"] = "1"

#: Nor does the review panel ask the Ollama of the machine the suite runs on where its models
#: run: none is known to run here unless the test says it (`local_ollama`), or asks a server
#: that stands in for Ollama (tests/test_review_ollama.py).
os.environ["MANUSCRIPT_GUARD_NO_OLLAMA"] = "1"

#: Nor does `next` look for the programs of the machine the suite runs on: what it would say
#: would differ from one machine to the next. A test of that step hands in its own.
os.environ["MANUSCRIPT_GUARD_NO_PROGRAMS"] = "1"
#: No command run by a test starts the daily update of the programs on the machine that
#: runs the suite (`doctor.daily`).
os.environ["MANUSCRIPT_GUARD_NO_UPDATES"] = "1"
#: Run in Codex's sandbox, the suite is run as anywhere else: the variable by which Codex
#: says its network is off stops a lookup at its first unreached host (`lookup.http.watched`),
#: and the tests of that set it themselves.
os.environ.pop("CODEX_SANDBOX_NETWORK_DISABLED", None)
#: And run by an agent, it is run as by a person: these say that a model reads what a command
#: prints, which a folder of somebody else's paper then refuses (`confidential.AGENTS`).
os.environ.pop("CLAUDECODE", None)
os.environ.pop("AI_AGENT", None)

#: An older copy of the R package `manuscriptguard` on the machine the suite runs on would be a
#: warning in every project of a test with an R script (`r_package`): no library is looked in. A
#: test of the search names its own.
os.environ["MANUSCRIPT_GUARD_R_LIBRARIES"] = ""

#: `communicate publish --post` and `communicate orcid` send nothing while this is set: a test
#: that forgot to give its own transport fails rather than posting under somebody's name. A
#: loopback test gives the transport that sends. And no credential of whoever runs the suite
#: reaches a test.
os.environ["MANUSCRIPT_GUARD_NO_NETWORK"] = "1"
for _credential in ("BLUESKY_HANDLE", "BLUESKY_APP_PASSWORD", "BLUESKY_SERVICE",
                    "MASTODON_BASE_URL", "MASTODON_TOKEN"):  # fmt: skip
    os.environ.pop(_credential, None)

#: From Python 3.14 argparse colours its help where one of these is set, even into a pipe or
#: a capture, and a test that reads a usage line or measures a line then fails on the escape
#: codes with nothing wrong. Whoever runs the suite may have set them for another tool.
for _colour in ("FORCE_COLOR", "PYTHON_COLORS"):
    os.environ.pop(_colour, None)


def git_settings(environ: Mapping[str, str]) -> str:
    """The settings git reads as the user's in this run: those of whoever runs the suite, and
    after them the file system monitor turned off. With it on for the machine, git waits for
    the watcher it starts in a repository a test has just made, now and then for ever.

    As the user's and not in `GIT_CONFIG_COUNT`: these win over the machine's settings, and a
    repository's own win over these, which the tests that turn the monitor on in theirs, to
    see that the product does not ask it, depend on (tests/test_git_watcher.py)."""
    named = environ.get("GIT_CONFIG_GLOBAL")
    if named is not None:
        own = [named] if named not in ("", os.devnull) else []
    elif os.name == "nt" or environ.get("HOME"):
        own = [f"{environ.get('XDG_CONFIG_HOME') or '~/.config'}/git/config", "~/.gitconfig"]
    else:  # git stops at a `~` it cannot expand
        own = []
    quoted = [path.replace("\\", "\\\\").replace('"', '\\"') for path in own]
    read = "".join(f'[include]\n\tpath = "{path}"\n' for path in quoted)
    return f"{read}[core]\n\tfsmonitor = false\n"


(_FOR_THIS_RUN / "gitconfig").write_text(git_settings(os.environ), encoding="utf-8")
os.environ["GIT_CONFIG_GLOBAL"] = str(_FOR_THIS_RUN / "gitconfig")


#: How long one generated test may take before the run is stopped, in seconds. Such a test
#: takes seconds, and half a minute on a machine busy with other suites. See
#: `stopped_if_stuck`.
STUCK_AFTER = 900

#: The terminal's own standard error, kept from the one moment pytest is not capturing it.
_TERMINAL: int | None = None

#: The mark of a test that reads a clock. See `pytest_collection_modifyitems`.
TIMING = "timing"
#: The mark of a test that asks the Zotero running on this machine. See `zotero_kept_away`.
REAL_ZOTERO = "real_zotero"
#: The mark of a test whose checker pages show the paper. See `paper_view_left_out`.
PAPER_VIEW = "paper_view"


#: The option that runs one part of the suite. See `part_of`.
PART = "--part"


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        PART,
        default=None,
        metavar="K/N",
        help="run the tests of part K of N only; the N parts together are the whole suite",
    )


def part_wanted(text: str) -> tuple[int, int]:
    """`--part`'s value, `2/4`, as the part and how many there are. Anything else is refused:
    a part misread as no part, or as one that holds no test, would pass having run nothing."""
    found = re.fullmatch(r"([1-9][0-9]*)/([1-9][0-9]*)", text.strip())
    if found is None or int(found.group(1)) > int(found.group(2)):
        raise pytest.UsageError(f"{PART} {text!r}: not a part K of N, as in `{PART} 2/4`")
    return int(found.group(1)), int(found.group(2))


def part_of(nodeid: str, parts: int) -> int:
    """Which of `parts` parts a test stands in, from 1.

    CI runs the suite on each system as several jobs side by side, each with `--part K/N`,
    and answers in that fraction of the time (.github/workflows/ci.yml). A test's part comes
    from its name alone, so that every runner and every parallel worker draws the same line,
    a test stands in exactly one part, and adding a test moves no other. CRC-32 and not
    `hash`, which Python seeds anew in each process.

    The parts are even because the tests are many: main's 31,000, cut in four on 7 December
    2026, came to parts within a tenth of each other in the time they took.
    """
    return zlib.crc32(nodeid.encode("utf-8")) % parts + 1


def pytest_configure(config: pytest.Config) -> None:
    """Where pandoc is required, refuse to start without it rather than skip every test that
    needs it. Unset, a missing pandoc still skips them."""
    global _TERMINAL
    config.addinivalue_line("markers", f"{TIMING}: reads a clock; CI runs it apart, in one process")
    config.addinivalue_line("markers", f"{REAL_ZOTERO}: asks the Zotero running on this machine")
    config.addinivalue_line("markers", f"{PAPER_VIEW}: its checker pages show the paper")
    try:
        _TERMINAL = os.dup(sys.stderr.fileno())
    except (AttributeError, OSError, ValueError):
        _TERMINAL = None
    _require_latex()
    _look_nowhere_past_path()
    _require_poppler()
    wanted = os.environ.get(REQUIRE_PANDOC, "").strip()
    if not wanted:
        return
    found = shutil.which("pandoc")
    if found is None:
        raise pytest.UsageError(f"{REQUIRE_PANDOC}={wanted}, but pandoc is not on PATH")
    try:
        printed = subprocess.run(
            [found, "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        ).stdout
    except OSError as exc:
        raise pytest.UsageError(
            f"{REQUIRE_PANDOC}={wanted}, but {found} did not run: {exc}"
        ) from exc
    line = PANDOC_VERSION_LINE.search(printed)
    version = line.group(1) if line else "unreadable"
    if version != wanted:
        raise pytest.UsageError(f"{REQUIRE_PANDOC}={wanted}, but pandoc on PATH is {version}")


@pytest.fixture(autouse=True)
def paper_view_left_out(request: pytest.FixtureRequest):
    """A checker page is built without the paper, unless the test is marked `paper_view`.
    Putting the paper in takes pandoc seconds a build (`checking/reading.py`), and a hundred
    tests build pages to ask of something else; tests/test_reading_view.py holds the view.
    With a patch of its own, as `zotero_kept_away` has, for the reason it gives."""
    if request.node.get_closest_marker(PAPER_VIEW) is not None:
        yield
        return
    from manuscript_guard import cli

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(cli, "_paper_for_pages", lambda project, items=(): (None, []))
        yield


@pytest.fixture(autouse=True)
def zotero_kept_away(request: pytest.FixtureRequest):
    """No test asks the Zotero of the machine it runs on (MANUSCRIPT_GUARD_NO_ZOTERO, set
    above), unless the test is marked `real_zotero`: for it the switch is lifted. A test that
    wants Zotero to answer otherwise patches it in its own way.

    With a patch of its own, not the `monkeypatch` fixture: an autouse fixture that asks for
    `monkeypatch` sets it up before every other fixture of every test, so it is undone after
    them, and a test's own patch of `os.open` was still in place while `tmp_path` was removed
    (`shutil.rmtree` calls `os.open(..., dir_fd=...)` on Linux; CI of #811)."""
    if request.node.get_closest_marker(REAL_ZOTERO) is None:
        yield
        return
    with pytest.MonkeyPatch.context() as patch:
        patch.delenv("MANUSCRIPT_GUARD_NO_ZOTERO", raising=False)
        yield


@pytest.fixture(autouse=True)
def json_held_to_its_schema(request: pytest.FixtureRequest):
    """What a test has `check`, `audit` or `compare` write as `--json` is what the schema of it
    says (tests/held_json.py), unless the test is timed. With a patch of its own, as
    `zotero_kept_away` has, for the reason it gives."""
    if request.node.get_closest_marker(TIMING) is not None:
        yield
        return
    from held_json import hold

    with pytest.MonkeyPatch.context() as patch:
        hold(patch)
        yield


@pytest.fixture(autouse=True)
def pdftotext_chosen_afresh():
    """Each test chooses its pdftotext afresh and runs it afresh (`pdf_program.forget`,
    `pdf_layout.forget`). The choice, what each program says of itself and the markup it
    wrote of a PDF are kept for a process, so a test that changes PATH, the variable or
    `subprocess.run` would otherwise find what an earlier test was told, or leave its own to a
    later one."""
    from manuscript_guard import pdf_program
    from manuscript_guard.auditing import pdf_layout

    pdf_program.forget()
    pdf_layout.forget()
    yield
    pdf_program.forget()
    pdf_layout.forget()


def _require_latex() -> None:
    """Where LaTeX is required, refuse to start without the TeX Live named."""
    wanted = os.environ.get(REQUIRE_LATEX, "").strip()
    if not wanted:
        return
    # LuaLaTeX for the agreement test, which would otherwise skip (round 2 of step 9).
    found = {name: shutil.which(name) for name in ("latexmk", "pdflatex", "lualatex")}
    absent = [name for name, path in found.items() if path is None]
    if absent:
        raise pytest.UsageError(f"{REQUIRE_LATEX}={wanted}, but {', '.join(absent)} not on PATH")
    printed = subprocess.run([found["pdflatex"], "--version"], capture_output=True, text=True,
                             encoding="utf-8", errors="replace", check=False).stdout  # fmt: skip
    first = printed.splitlines()[0] if printed else "nothing"
    if wanted not in first:
        raise pytest.UsageError(f"{REQUIRE_LATEX}={wanted}, but pdflatex on PATH is {first}")


def _look_nowhere_past_path() -> None:
    """A test that empties PATH means that no pdftotext is here, but the machine running the
    suite may have poppler where winget or Homebrew put it, which the tool looks in past PATH
    (`pdf_program.installed_here`). The suite looks nowhere past PATH and the variable, in
    this process and in a pytest a test starts; a test of those folders hands in its own."""
    from manuscript_guard import pdf_program

    pdf_program.installed_here = list


def _require_poppler() -> None:
    """Where poppler is required, refuse to start unless the pdftotext the audit rebuilds a
    PDF's paragraphs with is that poppler's."""
    wanted = os.environ.get(REQUIRE_POPPLER, "").strip()
    if not wanted:
        return
    from manuscript_guard.auditing.pdf_layout import POPPLER, program

    found = program()
    if found is None:
        raise pytest.UsageError(f"{REQUIRE_POPPLER}={wanted}, but no pdftotext is on PATH "
                                f"and {POPPLER} names none")  # fmt: skip
    try:
        done = subprocess.run([found, "-v"], capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=60, check=False)  # fmt: skip
    except (OSError, subprocess.SubprocessError) as exc:
        raise pytest.UsageError(f"{REQUIRE_POPPLER}={wanted}, but {found} did not run: {exc}") \
            from exc
    said = f"{done.stdout}\n{done.stderr}"
    version = re.search(r"pdftotext version (\S+)", said)
    found_version = version.group(1) if version else "unreadable"
    if "Poppler" not in said or found_version != wanted:
        raise pytest.UsageError(f"{REQUIRE_POPPLER}={wanted}, but {found} is pdftotext "
                                f"{found_version}{'' if 'Poppler' in said else ', not poppler'}")


def pytest_unconfigure(config: pytest.Config) -> None:
    global _TERMINAL
    if _TERMINAL is not None:
        os.close(_TERMINAL)
        _TERMINAL = None


def budgets() -> dict[str, set[str]]:
    """What `tests/data/timing_budgets.yaml` lists as a budget: by file, the names of the
    tests, or of the helpers the tests call, that hold one."""
    import yaml

    listed = yaml.safe_load((REPO / "tests" / "data" / "timing_budgets.yaml").read_text(
        encoding="utf-8"))["reads"]  # fmt: skip
    found: dict[str, set[str]] = {}
    for entry in listed:
        if entry.get("kind") == "budget":
            path, _, name = entry["where"].partition("::")
            found.setdefault(path, set()).add(name)
    return found


def _names(code: Any) -> set[str]:
    """The names a function's code uses, with those of the code nested in it: a generator
    expression, a lambda, an inner function, and before Python 3.12 a comprehension (round 2
    of #359)."""
    found = set(code.co_names)
    for constant in code.co_consts:
        if isinstance(constant, type(code)):
            found |= _names(constant)
    return found


def clocked(module: Any, names: set[str]) -> set[str]:
    """`names`, and each function of `module` that calls one of them, at any depth: a budget
    may be held by a helper the tests call (`check_overhead` in test_robustness.py)."""
    import inspect

    calls = {
        name: _names(inspect.unwrap(value).__code__)
        for name, value in vars(module).items()
        if inspect.isfunction(inspect.unwrap(value))
    }
    found = set(names)
    while more := {name for name, called in calls.items() if name not in found and called & found}:
        found |= more
    return found


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Mark `timing` each test that times a scan with `assert_linear`, and each that holds a
    budget `tests/data/timing_budgets.yaml` lists, itself or through a helper it calls. CI
    runs the rest on parallel workers (`-n auto -m "not timing"`) and these after them in one
    process (`-m timing`): a worker running beside a timed test takes some of the time it
    measures. Round 1 of #359: two budgets are held by helpers, and their fourteen callers
    were left to the workers."""
    listed, seen = budgets(), {}
    for item in items:
        path, _, name = item.nodeid.split("[", 1)[0].partition("::")
        function = getattr(item, "function", None)
        timed = "assert_linear" in getattr(item, "fixturenames", ()) or name in listed.get(path, ())
        if not timed and path in listed and function is not None:
            if path not in seen:
                seen[path] = clocked(item.module, listed[path])
            timed = bool(seen[path] & ({function.__name__} | _names(function.__code__)))
        if timed:
            item.add_marker(TIMING)
    wanted = config.getoption(PART)
    if wanted is not None:
        part, parts = part_wanted(wanted)
        left_out = [item for item in items if part_of(item.nodeid, parts) != part]
        if left_out:
            items[:] = [item for item in items if part_of(item.nodeid, parts) == part]
            config.hook.pytest_deselected(items=left_out)


@pytest.fixture
def stopped_if_stuck() -> Iterator[None]:
    """Stop this test's process if the test is still going after `STUCK_AFTER` seconds, and
    say where it was: the whole run in one process; on parallel workers, the worker, which
    xdist replaces, reporting the test as failed.

    A generated input is one nobody chose, and now and then it is the one a pattern
    backtracks on for ever. A test stuck there holds its runner until the job's own limit,
    an hour or more, and says nothing about which input it was. Nothing in Python can
    interrupt it: the matching is done in C with the interpreter held, so a timer thread
    never gets to run. `faulthandler` watches from a thread of its own, prints where every
    thread stands and ends the process. It prints to the terminal's standard error as it was
    before pytest began capturing: to the captured one, the report would go with the process.

    The limit is no measure of anything, which is why it is long: it is for a hang, and
    `check_linear` below is for a scan that has slowed.
    """
    from generated import times

    faulthandler.dump_traceback_later(
        STUCK_AFTER * times(), exit=True, file=sys.__stderr__ if _TERMINAL is None else _TERMINAL
    )
    try:
        yield
    finally:
        faulthandler.cancel_dump_traceback_later()


def run_analysis(root: Path) -> None:
    for script in SCRIPTS:
        out = subprocess.run(
            [sys.executable, str(root / script)], capture_output=True, text=True, cwd=root
        )
        assert out.returncode == 0, f"{script} failed:\n{out.stdout}\n{out.stderr}"


def restamp_figure_review(root: Path) -> None:
    """Re-stamp the figure review after the fixture re-renders the figure.

    The digest ignores render timestamps and generated element ids, but not the path data
    itself, and a different matplotlib or font stack draws the same figure differently. So a
    review committed against one machine's render reads as stale on another — correctly, in
    the sense that the bytes really did change, but uselessly here: this fixture re-renders
    the figure as part of building itself, which is exactly the moment a real author would
    re-stamp the review.

    Deliberately not a general escape hatch. The staleness tests edit the SVG directly and
    still fail as they should.
    """
    import yaml

    from manuscript_guard.gates import content_digest, review_path

    svg = root / "figures" / "forest.svg"
    path = review_path(svg)
    if not (svg.exists() and path.exists()):
        return
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    document["content_sha256"] = content_digest(svg)
    path.write_text(yaml.safe_dump(document, sort_keys=False, allow_unicode=True), encoding="utf-8")


@pytest.fixture(scope="session")
def built_example(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The example with its analysis run once. Never mutated; copied by `project`."""
    root = tmp_path_factory.mktemp("built") / "paper"
    shutil.copytree(EXAMPLE, root, ignore=IGNORE)
    for stale in (root / "results").glob("*"):
        stale.unlink()
    # The example commits the plan its first results kept, as a project does. The run here is
    # a first run, so the copy the tests read is the one the emitter keeps on it.
    (root / "design" / "plan.frozen.yaml").unlink(missing_ok=True)
    run_analysis(root)
    restamp_figure_review(root)
    return root


@pytest.fixture
def project(built_example: Path, tmp_path: Path) -> Path:
    """A fresh, mutable copy of the built example."""
    root = tmp_path / "paper"
    shutil.copytree(built_example, root, ignore=IGNORE)
    return root


def ollama_runs_them_here(monkeypatch: pytest.MonkeyPatch) -> None:
    """Has the Ollama of this machine say, without one, that it runs here whatever model it is
    asked about. What it says of others is tested in tests/test_review_ollama.py."""
    from manuscript_guard.panel import ollama
    from manuscript_guard.panel.providers import Place

    class Whatever(dict):
        def get(self, name: str, default: object = None) -> Place:
            return Place()

    monkeypatch.setattr(ollama, "listed", Whatever)


@pytest.fixture
def local_ollama(monkeypatch: pytest.MonkeyPatch) -> None:
    ollama_runs_them_here(monkeypatch)


#: The one work the example cites by its identifier, its DOI, with its record, its written
#: entry and its passage committed (A1). A paper that cites a work by its identifier is built
#: by citeproc, as `build --offline` builds it, and asks Zotero nothing.
EXAMPLE_DOI_KEY = "doi:10.3389/fphar.2024.1488725"
EXAMPLE_DOI_CITED = f" [@{EXAMPLE_DOI_KEY}]"


def cited_from_zotero_alone(root: Path) -> Path:
    """The example at `root` with its citation by DOI taken out, so that every work it cites is
    Zotero's and a build asked live goes to Zotero: what a test of Zotero's fields needs. The
    block `lookup` writes in references.bib is emptied, as `lookup` would leave it, since G7
    fails an entry there that is no longer cited."""
    from manuscript_guard.literature import written

    main = root / "manuscript" / "main.md"
    text = main.read_text(encoding="utf-8")
    assert text.count(EXAMPLE_DOI_CITED) == 1, "the example no longer cites its DOI so"
    main.write_text(text.replace(EXAMPLE_DOI_CITED, ""), encoding="utf-8")
    bib = root / "literature" / "references.bib"
    bib.write_bytes(written.with_block(bib.read_text(encoding="utf-8"), "").encode("utf-8"))
    return root


#: The paragraph of the example's Discussion that cites a real work by its DOI (A1).
EXAMPLE_DOI_PARAGRAPH = (
    "The number of published disproportionality analyses has risen quickly in recent years, and\n"
    "with it concern about a lack of transparency and about results being\n"
    f"misread [@{EXAMPLE_DOI_KEY}].\n\n"
)


def before_the_example_cited_a_doi(root: Path) -> Path:
    """The example at `root` as it stood before it cited a work by its DOI (A1): the paragraph
    that cites it, the block `lookup` wrote in references.bib, the lookup record, the passage,
    the stored copy and review round 14, which read the paragraph, all taken out. For a test
    whose fixture was made from the example before, such as a document saved in Word, or that
    counts the example's references, lookups, passages or items to check."""
    import shutil

    from manuscript_guard.literature import written

    main = root / "manuscript" / "main.md"
    text = main.read_text(encoding="utf-8")
    assert text.count(EXAMPLE_DOI_PARAGRAPH) == 1, "the example's paragraph citing its DOI moved"
    main.write_bytes(text.replace(EXAMPLE_DOI_PARAGRAPH, "").encode("utf-8"))
    literature = root / "literature"
    bib = literature / "references.bib"
    found = written.parts(bib.read_text(encoding="utf-8"))
    bib.write_bytes((found.before.rstrip("\n") + "\n" + found.after).encode("utf-8"))
    passages = literature / "passages.yaml"
    text = passages.read_text(encoding="utf-8")
    start = text.index(f'\n  - sentence: >-\n      {EXAMPLE_DOI_PARAGRAPH.split(" ")[0]} number')
    end = text.find("\n  - ", start + 1)
    text = (text[:start] + (text[end:] if end != -1 else "")).replace(
        "as the ledger says, but for one. The article cited by its DOI is\n# real and open access "
        "(CC BY 4.0): its text is stored as Europe PMC serves it, and its\n# record and its entry "
        "are the ones `manuscript-guard lookup` wrote.\n", "as the ledger says.\n")
    passages.write_bytes(text.encode("utf-8"))
    (literature / "lookups" / "doi%3a10.3389%2ffphar.2024.1488725.yaml").unlink()
    if not any((literature / "lookups").iterdir()):
        (literature / "lookups").rmdir()
    (literature / "sources" / "doi_10.3389_fphar.2024.1488725.txt").unlink()
    (root / "review" / "panel-14.yaml").unlink()
    shutil.rmtree(root / "review" / "round-14")
    return root


# ---------------------------------------------------------------------------- linear time

#: A linear scan takes 8 times as long on 8 times the input, and a quadratic one 64 times.
#: The bound is twice linear and a quarter of quadratic: a scan whose quadratic part is a
#: seventh of its time on the smaller input reads 8 + 56/7 = 16, and fails. It is a check
#: for scans, not for n log n, which comes close: sorting shuffled integers read 10.5 to 13.6.
LINEAR_FACTOR = 8
LINEAR_BOUND = 16.0
#: Below this, one preemption decides the ratio. The input is doubled until the smaller
#: case's best time reaches this, so a fast machine measures what a slow one does. The size
#: a test starts from is the smallest it times. Too large, and a quadratic that has come back
#: is timed at eight times a slow case, for minutes; too small, and a quadratic that runs at
#: C speed can hide under the per-item work. Where no one start sees both, a scan is checked
#: from two, as paragraph tagging is: small first, where one in Python fails in seconds, then
#: from where one at C speed shows.
LINEAR_FLOOR_SECONDS = 0.02
#: Growth costs nothing unless a test never reaches the floor, so the cap only has to be far
#: past where the fastest runner gets there: CI's were up to about four times this machine.
LINEAR_MAX_GROWTH = 4096
#: Every time is a best of three: interference only ever adds time, so one slow sample says
#: nothing. A ratio between the bound and twice it is measured five times more before it
#: fails; a linear scan does not read twice the bound on its best runs.
LINEAR_REPEATS = 3
LINEAR_CONFIRM = 5

Clock = Callable[[], float]


def _seconds(work: Callable[[Any], object], given: Any, clock: Clock) -> float:
    """One timing, with the garbage collector off while it runs, as `timeit` does: a full
    collection falls on whichever sample happens to trigger it."""
    # Imported here, not at the top, to keep clear of the import block other branches edit.
    import gc

    collecting = gc.isenabled()
    gc.disable()
    try:
        started = clock()
        work(given)
        return clock() - started
    finally:
        if collecting:
            gc.enable()


def _best_ratio(
    work: Callable[[Any], object],
    small: Any,
    large: Any,
    times: tuple[list, list],
    repeats: int,
    clock: Clock,
) -> float:
    """Measure the two sizes in alternation, so a slow spell falls on both, and keep each
    size's best."""
    for _ in range(repeats):
        times[0].append(_seconds(work, small, clock))
        times[1].append(_seconds(work, large, clock))
    return min(times[1]) / min(times[0])


def check_linear(
    build: Callable[[int], Any],
    work: Callable[[Any], object],
    size: int,
    what: str,
    *,
    clock: Clock = time.perf_counter,
) -> None:
    """Fail unless `work(build(8 * n))` takes under 16 times as long as `work(build(n))`.

    Each of these tests once rested on a single timing per size (one on a best of three, one
    size after the other), or on a budget, and a busy runner decided the fence scanner's few
    milliseconds: at four times the input, a macOS job read 13.5 for a scan that is linear,
    against a bound of 12. So inputs are built off the clock; `n` starts at `size` and
    doubles until the smaller case's best of three takes 20 ms; the sizes are measured in
    alternation, and each keeps its best; and a ratio just over the bound is measured again
    before it fails. `clock` is for testing this function.
    """
    for growth in (2**step for step in range(LINEAR_MAX_GROWTH.bit_length())):
        count = size * growth
        small = build(count)
        work(small)  # imports, caches and compiled patterns, off the clock
        best = min(_seconds(work, small, clock) for _ in range(LINEAR_REPEATS))
        if best >= LINEAR_FLOOR_SECONDS:
            break
    else:
        raise ValueError(
            f"{what}: {count} items took under {LINEAR_FLOOR_SECONDS}s, too little to time;"
            " start from a larger size"
        )
    large = build(count * LINEAR_FACTOR)
    times: tuple[list, list] = ([], [])
    ratio = _best_ratio(work, small, large, times, LINEAR_REPEATS, clock)
    if LINEAR_BOUND <= ratio < 2 * LINEAR_BOUND:
        ratio = _best_ratio(work, small, large, times, LINEAR_CONFIRM, clock)
    assert ratio < LINEAR_BOUND, (
        f"{what}: {LINEAR_FACTOR}x the input ({count} to {count * LINEAR_FACTOR}) took"
        f" {ratio:.1f}x the time; linear is {LINEAR_FACTOR}, quadratic {LINEAR_FACTOR ** 2}"
    )


@pytest.fixture
def assert_linear() -> Callable[..., None]:
    """`check_linear`, for a test to call."""
    return check_linear
