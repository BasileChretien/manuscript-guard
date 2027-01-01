"""The hooks.

Three properties matter more than any individual behaviour, and each has a test that would
fail loudly if it stopped holding:

* a hook never breaks the session, whatever it is handed;
* a hook blocks only what is unambiguous;
* the fast paths stay fast, because they fire on every edit and every shell command.
"""

from __future__ import annotations

import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

import pytest

import manuscript_guard
from manuscript_guard import hooks, hooks_base, hooks_vault, hooks_words
from manuscript_guard.hooks import HANDLERS, dispatch, main
from manuscript_guard.hooks_base import SUBMISSION_MARKERS


@pytest.fixture(autouse=True)
def temporary_files(tmp_path_factory: pytest.TempPathFactory, monkeypatch) -> Path:
    """The folder for temporary files, one of each test's own: the stop notes a project's files
    there, for a handler run here and for a process `run_installed` starts. And no sign that
    the suite itself runs under `claude -p`, where the stop does nothing."""
    folder = tmp_path_factory.mktemp("temp")
    monkeypatch.setattr(tempfile, "tempdir", str(folder))
    for name in ("CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SESSION_ATTENDED"):
        monkeypatch.delenv(name, raising=False)
    return folder


def run(handler: str, payload: dict, capsys) -> dict | None:
    assert dispatch(handler, payload) == 0
    out = capsys.readouterr().out.strip()
    return json.loads(out) if out else None


def decision(result: dict | None) -> str | None:
    if not result:
        return None
    return result.get("hookSpecificOutput", {}).get("permissionDecision")


def context(result: dict | None) -> str:
    if not result:
        return ""
    return result.get("hookSpecificOutput", {}).get("additionalContext", "")


def reason(result: dict | None) -> str:
    if not result:
        return ""
    return result.get("hookSpecificOutput", {}).get("permissionDecisionReason", "")


# ---------------------------------------------------------------- never breaks


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"tool_input": {}},
        {"tool_input": {"file_path": ""}},
        {"tool_input": {"file_path": "/nowhere/at/all/x.md"}},
        {"tool_input": {"file_path": None}},
        {"tool_input": "not a mapping"},
        {"cwd": "/does/not/exist"},
    ],
)
@pytest.mark.parametrize("handler", sorted(HANDLERS))
def test_no_input_breaks_a_hook(handler: str, payload: dict, capsys) -> None:
    """A hook that raises in a half-configured project teaches the author to remove it."""
    assert dispatch(handler, payload) == 0


def test_an_unknown_event_is_ignored() -> None:
    assert dispatch("not-an-event", {}) == 0
    assert main(["not-an-event"]) == 0
    assert main([]) == 0


# ---------------------------------------------------------------- the event as it arrives
#
# An agent tool starts the hook as a process of its own and writes the event on its standard
# input as UTF-8, a name outside ASCII as its own bytes and not as an escape: captured from
# Claude Code on 2026-10-02, and read in Codex's source. On Windows Python reads standard
# input in the ANSI code page unless told otherwise, so the handlers above, which are handed a
# dict, never saw what these do.

#: Either would have Python read standard input as UTF-8 for the hook. An agent tool sets
#: neither, so the hook is started with neither.
ENCODING_SWITCHES = ("PYTHONUTF8", "PYTHONIOENCODING")

#: How standard input is read where nobody says: as the platform decides, which on Windows is
#: the code page, and in a code page on every platform, so that the tests fail everywhere and
#: not only on Windows if the event is decoded as anything but UTF-8 again.
READINGS = pytest.mark.parametrize(
    "environment", [{}, {"PYTHONIOENCODING": "cp1252"}], ids=["platform", "code-page"]
)


def as_sent(payload: dict) -> bytes:
    """The event as an agent tool writes it: UTF-8, nothing escaped that need not be."""
    return json.dumps(payload, ensure_ascii=False).encode("utf-8")


def run_installed(
    handler: str, event: bytes, environment: dict[str, str], cwd: Path | None = None
) -> dict | None:
    """Run the entry point as an agent tool does, and read back what it printed.

    The process is given the source these tests import, so that in a git worktree it is the
    worktree's hooks that run and not an installed copy's.
    """
    env = {key: value for key, value in os.environ.items() if key not in ENCODING_SWITCHES}
    source = str(Path(manuscript_guard.__file__).resolve().parent.parent)
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [source, env.get("PYTHONPATH")]))
    env.update(dict.fromkeys(("TMPDIR", "TEMP", "TMP"), tempfile.gettempdir()))
    env.update(environment)
    finished = subprocess.run(
        [sys.executable, "-m", "manuscript_guard.hooks", handler],
        input=event,
        capture_output=True,
        env=env,
        cwd=cwd,
        timeout=120,
    )
    assert finished.returncode == 0, finished.stderr
    assert finished.stderr == b"", "a hook has nothing to say on standard error"
    # Printed in ASCII, so whatever reads the answer reads the same in any encoding.
    assert finished.stdout.isascii(), finished.stdout
    out = finished.stdout.strip()
    return json.loads(out) if out else None


def standard_input(raw: bytes, encoding: str) -> io.TextIOWrapper:
    """A standard input holding what a tool wrote, in the encoding Python opened it with."""
    return io.TextIOWrapper(io.BytesIO(raw), encoding=encoding)


@pytest.fixture
def under_an_accent(project: Path, tmp_path: Path) -> Path:
    """The example under a folder named `thèse`: the commonest shape of a name outside ASCII.

    Nothing in the project is accented, the folder it sits in is. A home folder named after
    its owner is enough, and then every path and the `cwd` of every event carry the name.
    """
    home = tmp_path / "thèse"
    home.mkdir()
    return project.rename(home / "paper")


@READINGS
def test_a_results_file_with_an_accented_name_is_refused_under_its_name(
    project: Path, environment: dict[str, str]
) -> None:
    target = project / "results" / "données.json"
    target.touch()
    event = as_sent({"tool_name": "Write", "tool_input": {"file_path": str(target)}})
    assert "é".encode() in event, "the name goes as its own bytes, as the tools send it"

    result = run_installed("guard-write", event, environment)
    assert decision(result) == "deny"
    assert "results/données.json is generated" in reason(result)


@READINGS
def test_an_accented_manuscript_file_gets_its_note_after_an_edit(
    project: Path, environment: dict[str, str]
) -> None:
    path = project / "manuscript" / "méthodes.md"
    path.write_text("It was 3.84.\n", encoding="utf-8")
    event = as_sent({"tool_name": "Edit", "tool_input": {"file_path": str(path)}})

    result = run_installed("after-edit", event, environment)
    assert "manuscript/méthodes.md has 1 number(s) bound to nothing" in context(result)
    assert "'3.84'" in context(result)


@READINGS
def test_a_results_directory_relocated_to_an_accented_name_is_still_guarded(
    project: Path, environment: dict[str, str]
) -> None:
    import yaml

    paper = project / "paper.yaml"
    document = yaml.safe_load(paper.read_text(encoding="utf-8"))
    document["paths"] = {"results": "résultats"}
    paper.write_text(
        yaml.safe_dump(document, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )
    target = project / "résultats" / "01_disproportionality.json"
    target.parent.mkdir()
    target.touch()
    event = as_sent({"tool_name": "Write", "tool_input": {"file_path": str(target)}})

    result = run_installed("guard-write", event, environment)
    assert decision(result) == "deny"
    assert "machine-written" in reason(result)


@READINGS
def test_a_project_under_an_accented_folder_is_guarded_and_gets_its_status_line(
    under_an_accent: Path, environment: dict[str, str]
) -> None:
    target = under_an_accent / "results" / "01_disproportionality.json"
    event = as_sent({"tool_name": "Write", "tool_input": {"file_path": str(target)}})
    assert decision(run_installed("guard-write", event, environment)) == "deny"

    started = {"hook_event_name": "SessionStart", "source": "startup", "cwd": str(under_an_accent)}
    assert "manuscript-guard: paper at stage" in context(
        run_installed("session-start", as_sent(started), environment)
    )


@READINGS
def test_a_submission_from_a_project_under_an_accented_folder_is_held(
    under_an_accent: Path, environment: dict[str, str]
) -> None:
    """The submission guard reads `cwd` from the event too, and its miss costs the most."""
    import shutil

    shutil.rmtree(under_an_accent / "review")
    command = {"command": "manuscript-guard submit"}
    event = as_sent({"tool_name": "Bash", "tool_input": command, "cwd": str(under_an_accent)})

    result = run_installed("guard-submission", event, environment)
    assert decision(result) == "deny"
    assert "submission check(s) failing in paper" in reason(result)


def test_a_byte_order_mark_before_the_event_is_not_part_of_it(project: Path) -> None:
    """Windows PowerShell puts one in front of what it pipes to a program as UTF-8."""
    target = project / "results" / "hand.json"
    event = as_sent({"tool_name": "Write", "tool_input": {"file_path": str(target)}})
    assert decision(run_installed("guard-write", b"\xef\xbb\xbf" + event, {})) == "deny"


def test_an_event_that_is_not_utf8_still_guards_by_what_can_be_read(project: Path) -> None:
    """A wrapper that hands the event on in the code page, which is how main read it.

    Reading nothing from it would switch the guard off for that file. Where the code page is
    the one standard input has, the name is read whole, as it was before. Elsewhere the letter
    is lost, and the folder and the extension still say that the file is generated.
    """
    target = project / "results" / "données.json"
    target.touch()
    payload = {"tool_name": "Write", "tool_input": {"file_path": str(target)}}
    event = json.dumps(payload, ensure_ascii=False).encode("cp1252")

    result = run_installed("guard-write", event, {"PYTHONIOENCODING": "cp1252"})
    assert decision(result) == "deny"
    assert "results/données.json is generated" in reason(result)

    result = run_installed("guard-write", event, {"PYTHONIOENCODING": "utf-8"})
    assert decision(result) == "deny"
    assert "results/donn" in reason(result)
    assert "es.json is generated" in reason(result)


#: Bytes that are no event: nothing, no JSON, a code page, no text in any encoding, UTF-8 cut
#: in the middle of a letter, and JSON that is not an object.
NO_EVENT = {
    "empty": b"",
    "not-json": b"not json",
    "code-page": b'{"tool_input": {"file_path": "results/donn\xe9es.json"}}',
    "no-text": b"\xff\xfe\x00\x81",
    "cut-short": b'{"tool_input": {"file_path": "m\xc3',
    "a-list": b"[]",
    "a-string": b'"\xc3\xa9"',
}


@pytest.mark.parametrize("handler", sorted(HANDLERS))
@pytest.mark.parametrize("encoding", ["cp1252", "utf-8"])
@pytest.mark.parametrize("event", list(NO_EVENT.values()), ids=list(NO_EVENT))
def test_no_bytes_break_a_hook(
    handler: str, encoding: str, event: bytes, tmp_path: Path, monkeypatch, capsys
) -> None:
    """Whatever arrives, in whatever encoding, the hook ends with 0."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "stdin", standard_input(event, encoding))
    assert main([handler]) == 0


@pytest.mark.parametrize("name", ["not-json", "no-text", "cut-short", "a-list"])
def test_bytes_that_are_no_event_end_in_silence(name: str, tmp_path: Path) -> None:
    """The same for the process an agent tool starts: 0, and not a word on either stream."""
    assert run_installed("guard-write", NO_EVENT[name], {}, cwd=tmp_path) is None


@pytest.mark.parametrize("encoding", ["cp1252", "utf-8", "ascii", "cp932"])
def test_the_event_is_read_as_utf8_whatever_encoding_standard_input_has(
    encoding: str, monkeypatch
) -> None:
    payload = {"cwd": "C:\\Users\\Zoé\\thèse", "tool_input": {"file_path": "méthodes 日本語.md"}}
    monkeypatch.setattr(sys, "stdin", standard_input(as_sent(payload), encoding))
    assert hooks_base._read_event() == payload


def test_a_standard_input_with_no_bytes_under_it_is_read_as_text(monkeypatch) -> None:
    """What a test, or a program that calls `dispatch` itself, puts in its place."""
    payload = {"tool_input": {"file_path": "méthodes.md"}}
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload, ensure_ascii=False)))
    assert hooks_base._read_event() == payload


def test_no_standard_input_at_all_is_an_empty_event(monkeypatch) -> None:
    """Started with none, as `pythonw` starts a program, there is no event and no error."""
    monkeypatch.setattr(sys, "stdin", None)
    assert hooks_base._read_event() == {}


# ---------------------------------------------------------------- the write guard


@pytest.mark.parametrize(
    ("relative", "fragment"),
    [
        ("results/01_disproportionality.json", "machine-written"),
        ("results/01_disproportionality.json.sha256", "digest"),
        ("build/manuscript.docx", "regenerated"),
        ("profiles/reporting/STROBE.yaml", "transcribed"),
        ("checks/decisions.csv", "a decision nobody made"),
        ("checks/bundles.csv", "a page nobody built"),
        # Task 1, PR 3: the recap is made from the record, and held to it by `--check`.
        ("checks/recap.md", "a recap nobody made"),
        # Item 26: the plan as it stood when the first results were written.
        ("design/plan.frozen.yaml", "first results were written"),
        # Item 11: each script's first read of each input, added to and never rewritten.
        ("design/first_reads.yaml", "a read nobody made"),
        # What a repository answered, which G4 holds package.doi to, and every action.
        ("deposit/receipts/zenodo-release.yaml", "a deposit nobody made"),
        ("deposit/history.yaml", "never rewritten"),
        # An author's approval of a channel's text, and what a service answered a post with.
        ("communication/approvals/bluesky-thread.yaml", "an approval nobody gave"),
        ("communication/published/bluesky-thread.yaml", "a post nobody made"),
        # The copy of an earlier output's project, which G8 holds to its digests.
        ("literature/related/abstract/results/01_disproportionality.json", "related --take"),
        ("literature/related/abstract/design/plan.md", "related --take"),
        ("literature/related/abstract/snapshot.yaml", "related --take"),
        # What the journal received, which G13 holds every claimed revision to.
        ("revision/round-1/submitted/main.md", "as the journal received it"),
        ("revision/round-12/submitted/sources/main.tex", "respond --sent"),
        ("revision/round-1/submitted/manuscript.docx", "respond --open"),
        # What the writing assistant did, which the AI-use statement is made from.
        ("ai-use/2026-12-28-7ef20f5b.yaml", "a change nobody accepted"),
        ("ai-use/2026-12-28-7ef20f5b (conflicted copy).yaml", "a change nobody accepted"),
    ],
)
def test_generated_files_cannot_be_edited(
    project: Path, relative: str, fragment: str, capsys
) -> None:
    target = project / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.touch()
    result = run("guard-write", {"tool_input": {"file_path": str(target)}}, capsys)
    assert decision(result) == "deny"
    assert fragment in reason(result)
    assert relative in reason(result)


@pytest.mark.parametrize(
    "relative",
    [
        "manuscript/main.md",
        "analysis/01_disproportionality.py",
        "paper.yaml",
        "literature/ledger.yaml",
        "review/panel-1.yaml",
        "methods.lock",
        "figures/forest.py",
        # A project says what a co-author should check by writing this one.
        "checks/items.json",
        # And everything else under checks/ is the project's too: the guard named every
        # .csv there, so a source table extracted beside the evidence was refused with a
        # sentence about the record of who checked what.
        "checks/evidence/table3.csv",
        "checks/qc_ranges.csv",
        # The record of earlier outputs, and their outputs an author copies in.
        "literature/related.yaml",
        "literature/related/abstract/files/counts.csv",
        # What an author keeps beside the writing assistant's records.
        "ai-use/notes.yaml",
        "ai-use/2026-12-28-meeting.yaml",
    ],
)
def test_files_a_person_writes_are_allowed(project: Path, relative: str, capsys) -> None:
    """Only generated files are blocked. Everything an author edits stays editable."""
    result = run("guard-write", {"tool_input": {"file_path": str(project / relative)}}, capsys)
    assert result is None


def test_a_record_of_the_assistant_s_is_known_under_any_name(project: Path, capsys) -> None:
    """Its reader takes any file of the folder that says it is one, so a renamed one and one an
    agent makes up are refused as the others are; and an author's own file is not."""
    says = "schema: manuscript-guard/assistant-record/1\nchanges: []\n"
    held = project / "ai-use" / "introduction.yaml"
    held.parent.mkdir()
    held.write_text(says, encoding="utf-8")
    edit = {"file_path": str(held), "old_string": "changes: []", "new_string": "changes: [1]"}
    made_up = {"file_path": str(project / "ai-use" / "new.yaml"), "content": says}
    for tool_input in (edit, made_up):
        result = run("guard-write", {"tool_input": tool_input}, capsys)
        assert decision(result) == "deny" and "a change nobody accepted" in reason(result)
    mine = {"file_path": str(project / "ai-use" / "notes.yaml"), "content": "mine: yes\n"}
    assert run("guard-write", {"tool_input": mine}, capsys) is None


def test_a_file_outside_any_project_is_ignored(tmp_path: Path, capsys) -> None:
    loose = tmp_path / "notes.json"
    loose.touch()
    assert run("guard-write", {"tool_input": {"file_path": str(loose)}}, capsys) is None


def test_a_recipe_stays_editable(project: Path, capsys) -> None:
    """The denial message for a transcribed profile says to edit the recipe and re-run.

    The rule that produced that message denied `profiles/reporting/**.yaml` — which includes
    `profiles/reporting/recipes/*.recipe.yaml`, the exact file it was sending you to.
    """
    recipe = project / "profiles" / "reporting" / "recipes" / "LOCAL.recipe.yaml"
    recipe.parent.mkdir(parents=True, exist_ok=True)
    recipe.touch()
    assert run("guard-write", {"tool_input": {"file_path": str(recipe)}}, capsys) is None


def test_a_notebook_edit_is_guarded_too(project: Path, capsys) -> None:
    """hooks.json registers NotebookEdit, and that tool sends `notebook_path`.

    The handler read only `file_path`, so it returned None every time and the matcher was
    dead: a notebook could write straight into results/.
    """
    target = project / "results" / "hand.json"
    target.touch()
    result = run("guard-write", {"tool_input": {"notebook_path": str(target)}}, capsys)
    assert decision(result) == "deny"


def test_the_guard_follows_a_relocated_results_directory(project: Path, capsys) -> None:
    """`paths:` in paper.yaml can move results/, and the guard read the literal name."""
    import yaml

    paper = project / "paper.yaml"
    document = yaml.safe_load(paper.read_text(encoding="utf-8"))
    document["paths"] = {"results": "outputs"}
    paper.write_text(
        yaml.safe_dump(document, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )
    (project / "outputs").mkdir(exist_ok=True)
    target = project / "outputs" / "01_disproportionality.json"
    target.touch()

    result = run("guard-write", {"tool_input": {"file_path": str(target)}}, capsys)
    assert decision(result) == "deny"
    assert "machine-written" in reason(result)


# ---------------------------------------------------------------- after an edit


def test_unbound_numbers_are_reported_the_moment_they_are_written(project: Path, capsys) -> None:
    path = project / "manuscript" / "main.md"
    path.write_text("# Results\n\nThe odds ratio was 3.84 in 77 cases.\n", encoding="utf-8")
    result = run("after-edit", {"tool_input": {"file_path": str(path)}}, capsys)
    text = context(result)
    assert "2 number(s) bound to nothing" in text
    assert "'3.84'" in text
    assert "{{results." in text, "the message says what to do about it"


def test_a_name_with_digits_is_told_to_be_a_term_the_moment_it_is_written(
    project: Path, capsys
) -> None:
    """HTA B6: "MA.17R" was told, as a number is, to be bound or added to `conventions:`. A
    trial's name is declared under `terms:`, and the note says so; "grade 3 or 4" is a
    label whole."""
    path = project / "manuscript" / "main.md"
    path.write_text("# Results\n\nIn the MA.17R trial, grade 3 or 4 events were rare.\n",
                    encoding="utf-8")  # fmt: skip
    text = context(run("after-edit", {"tool_input": {"file_path": str(path)}}, capsys))
    assert "1 number(s) bound to nothing" in text, text
    assert "'MA.17R'" in text and "`terms:`" in text, text


def test_a_clean_manuscript_says_nothing(project: Path, capsys) -> None:
    path = project / "manuscript" / "main.md"
    assert run("after-edit", {"tool_input": {"file_path": str(path)}}, capsys) is None


def test_editing_an_analysis_file_warns_that_results_are_stale(project: Path, capsys) -> None:
    path = project / "analysis" / "01_disproportionality.py"
    result = run("after-edit", {"tool_input": {"file_path": str(path)}}, capsys)
    assert "stale until it is re-run" in context(result)
    assert "methods" in context(result)


def test_markdown_outside_the_manuscript_is_left_alone(project: Path, capsys) -> None:
    path = project / "design" / "plan.md"
    assert run("after-edit", {"tool_input": {"file_path": str(path)}}, capsys) is None


# ---------------------------------------------------------------- the submission guard


@pytest.mark.parametrize(
    "command",
    [
        "manuscript-guard submit",
        "cd example && manuscript-guard submit --offline",
        "FOO=1 manuscript-guard check --submission",
        "zip -r out.zip build/submission",
        "scp build/manuscript.docx server:/tmp",
    ],
)
def test_submission_shaped_commands_are_recognised(command: str) -> None:
    """Matched against the whole string: a leading assignment or `cd x &&` defeats a
    prefix rule, which is exactly how a submission slipped past the predecessor's guard."""
    assert SUBMISSION_MARKERS.search(command)


@pytest.mark.parametrize(
    "command",
    ["ls -la", "git status", "pytest -q", "python analysis/01_model.py", "manuscript-guard check"],
)
def test_ordinary_commands_are_not_touched(command: str, capsys) -> None:
    assert SUBMISSION_MARKERS.search(command) is None
    assert run("guard-submission", {"tool_input": {"command": command}}, capsys) is None


@pytest.mark.parametrize(
    "command",
    [
        r"Copy-Item build\manuscript.docx \\server\share",
        r"Move-Item build\manuscript.docx D:\out",
        r"Compress-Archive -Path build\submission -DestinationPath out.zip",
        r"Compress-Archive -Path build\manuscript.docx -DestinationPath out.zip",
        r"Send-MailMessage -To editor@journal.example -Attachments build\manuscript.docx",
        r"Invoke-WebRequest -Uri https://journal.example/upload -InFile build\manuscript.docx",
        r"Invoke-RestMethod -Uri https://journal.example/upload -InFile build\manuscript.docx",
        r"iwr https://journal.example/upload -Method Post -InFile build\manuscript.docx",
        r"Start-BitsTransfer -Source build\manuscript.docx -Destination \\server\share",
        r"robocopy build\submission \\server\share /E",
        r"xcopy build\submission \\server\share /E",
        r"Set-Location example; manuscript-guard submit --offline",
        r"$env:FOO = '1'; manuscript-guard check --submission",
    ],
)
def test_submission_shaped_powershell_commands_are_recognised(command: str) -> None:
    """On Windows an agent's shell is PowerShell, which has its own words for the verbs the
    guard knew: `Compress-Archive` for `zip`, `Send-MailMessage` for `mail`,
    `Invoke-WebRequest` for `curl`, `robocopy` for `rsync`. Only `Copy-Item` and `Move-Item`
    were held, because `copy` and `move` stand in them as whole words."""
    assert SUBMISSION_MARKERS.search(command)


@pytest.mark.parametrize(
    "command",
    [
        "Get-ChildItem build",
        r"Get-Content manuscript\main.md | Select-String submission",
        r"Invoke-WebRequest https://example.org/data.csv -OutFile data\raw.csv",
        r"robocopy data D:\backup /E",
        "Compress-Archive -Path figures -DestinationPath figures.zip",
        r"Start-Process build\manuscript.docx",
        "manuscript-guard build --offline",
    ],
)
def test_ordinary_powershell_commands_are_not_touched(
    command: str, project: Path, capsys
) -> None:
    """In a project that fails the submission check, so that a command taken for a
    submission would be refused and the second assertion can fail."""
    import shutil

    shutil.rmtree(project / "review")
    event = {"tool_name": "PowerShell", "tool_input": {"command": command}, "cwd": str(project)}
    assert SUBMISSION_MARKERS.search(command) is None
    assert run("guard-submission", event, capsys) is None


@pytest.mark.parametrize(
    "command",
    [
        "manuscript-guard import returned-IRM.docx",
        r'manuscript-guard import "C:\Users\me\Downloads\Article IRM relu.docx"',
        r"python figures\irm-volumes.py; manuscript-guard build --offline; "
        r"Start-Process build\manuscript.docx",
        "python analysis/irm.py && manuscript-guard build --offline && open build/manuscript.docx",
    ],
)
@pytest.mark.parametrize("tool", ["Bash", "PowerShell"])
def test_a_file_named_for_an_mri_is_not_a_request_to_a_server(
    tool: str, command: str, project: Path, capsys
) -> None:
    """`irm` is PowerShell's short name for `Invoke-RestMethod`, and IRM is the French for
    MRI. Taken as a verb wherever it stood, it had the guard refuse the import of a
    co-author's `returned-IRM.docx`, and a build that follows a script named `irm.py`, in a
    project that fails the submission check: commands that passed before PowerShell's verbs
    were added, under Bash too. So `irm` is not one of the verbs."""
    import shutil

    shutil.rmtree(project / "review")
    event = {"tool_name": tool, "tool_input": {"command": command}, "cwd": str(project)}
    assert SUBMISSION_MARKERS.search(command) is None
    assert run("guard-submission", event, capsys) is None


#: The words that hold the verb before the document: `-From`, `-To`, `-Subject` and `-Body`
#: written out fill the 120 characters the markers read after the verb.
_MAIL_WRITTEN_OUT = (
    "Send-MailMessage -From author@university.example -To editor@journal.example "
    "-Subject 'Our manuscript for the journal' -Body 'Please find it attached, with thanks' "
)

#: What the submission guard lets through in PowerShell, in a project that fails: an alias
#: it leaves out, a .NET call, a pipeline that names the document first, a path put in a
#: variable, a command continued before the path, and a verb whose arguments fill the 120
#: characters.
NOT_HELD_IN_POWERSHELL = [
    "cpi build" + chr(92) + "manuscript.docx D:" + chr(92) + "out",
    "mi build" + chr(92) + "manuscript.docx D:" + chr(92) + "out",
    "irm https://journal.example/upload -Method Post -InFile build" + chr(92) + "manuscript.docx",
    "[IO.Compression.ZipFile]::CreateFromDirectory('build', 'D:" + chr(92) + "submission.zip')",
    "Get-ChildItem build" + chr(92) + "*.docx | Copy-Item -Destination D:" + chr(92) + "out",
    "$doc = 'build" + chr(92) + "manuscript.docx'; Copy-Item $doc D:" + chr(92) + "out",
    "Copy-Item `\n  build" + chr(92) + "manuscript.docx D:" + chr(92) + "out",
    _MAIL_WRITTEN_OUT + "-Attachments build" + chr(92) + "manuscript.docx",
]

#: And what it refuses there that sends nothing: a journal's template saved as a `.docx`, a
#: folder whose name has the word in it, a journal's guidelines page, and the commands seen
#: refused live, the same text echoed under each tool. With the other side of the 120
#: characters: the same mail with its arguments left out.
FALSE_ALARMS_IN_EITHER_SHELL = [
    ("PowerShell", "Invoke-WebRequest https://journal.example/template.docx "
                   "-OutFile template.docx"),
    ("Bash", "curl -o template.docx https://journal.example/template.docx"),
    ("PowerShell", "robocopy D:" + chr(92) + "submission-drafts D:" + chr(92) + "backup /E"),
    ("PowerShell", "iwr https://journal.example/submission-guidelines -OutFile guidelines.html"),
    ("PowerShell", "Write-Output 'Copy-Item build" + chr(92) + "manuscript.docx elsewhere'"),
    ("Bash", "echo 'cp build/manuscript.docx elsewhere'"),
    ("PowerShell", "Send-MailMessage -To editor@journal.example -Attachments build"
                   + chr(92) + "manuscript.docx"),
]  # fmt: skip


def test_what_the_markers_miss_and_mistake_in_powershell(
    project: Path, capsys
) -> None:
    """A known gap (DESIGN.md, Known gaps, "The submission guard sees a command only through
    the tools it is registered for, and only the verbs it knows"): the document has to be
    named after a verb the guard knows, on its line and within 120 characters of it, and a
    verb before a document that is sent nowhere is refused all the same."""
    shutil.rmtree(project / "review")
    for command in NOT_HELD_IN_POWERSHELL:
        event = {"tool_name": "PowerShell", "tool_input": {"command": command},
                 "cwd": str(project)}  # fmt: skip
        assert SUBMISSION_MARKERS.search(command) is None, command
        assert run("guard-submission", event, capsys) is None, command
    for tool, command in FALSE_ALARMS_IN_EITHER_SHELL:
        event = {"tool_name": tool, "tool_input": {"command": command}, "cwd": str(project)}
        result = run("guard-submission", event, capsys)
        assert decision(result) == "deny", command
        assert "submission check" in reason(result), command


@pytest.mark.parametrize("tool", ["Bash", "PowerShell", "Monitor"])
def test_a_failing_submission_is_held_whichever_tool_runs_the_command(
    tool: str, project: Path, capsys
) -> None:
    """Claude Code runs a shell command through three tools, and each sends it in
    `tool_input.command`. The guard reads the command and not the tool's name, and has to
    go on doing so: `plugin/hooks/hooks.json` registers it for all three."""
    import shutil

    shutil.rmtree(project / "review")
    event = {
        "tool_name": tool,
        "tool_input": {"command": r"Copy-Item build\manuscript.docx D:\out"},
        "cwd": str(project),
    }
    result = run("guard-submission", event, capsys)
    assert decision(result) == "deny"
    assert "submission check" in reason(result)


def test_a_watch_on_a_websocket_runs_no_command_and_is_let_through(project: Path, capsys) -> None:
    """`Monitor` can open a WebSocket in place of running a command. There is then no
    `command` to read, and nothing for the guard to hold, in a project that fails."""
    import shutil

    shutil.rmtree(project / "review")
    event = {
        "tool_name": "Monitor",
        "tool_input": {"ws": {"url": "wss://journal.example/submission"}, "description": "x"},
        "cwd": str(project),
    }
    assert run("guard-submission", event, capsys) is None


def test_a_failing_submission_blocks_the_command(project: Path, capsys) -> None:
    shutil.rmtree(project / "review")
    result = run(
        "guard-submission",
        {"tool_input": {"command": "manuscript-guard submit"}, "cwd": str(project)},
        capsys,
    )
    assert decision(result) == "deny"
    assert "submission check" in reason(result)
    assert "check --stage submission" in reason(result)


#: The command under each name it is installed or run by, and a submission build asked for
#: by its stage. Each went through in a project that fails, where `manuscript-guard submit`
#: and `build --submission` were refused; with `--skip-checks` nothing else stopped it.
UNDER_ANOTHER_NAME = [
    "mguard submit",
    "mguard submit --offline --skip-checks",
    "MGUARD submit",
    "mguard.exe submit",
    "manuscript-guard.exe submit --skip-checks",
    "python -m manuscript_guard.cli submit",
    "python -m manuscript_guard submit",
    "python3 -m manuscript_guard.cli submit --offline --skip-checks",
    "python3 -m manuscript_guard submit --offline --skip-checks",
    "py -3 -m manuscript_guard.cli submit",
    "py -3 -m manuscript_guard submit",
    # The package under each spelling Python runs it by (round 1 of #967): its own
    # `__main__`, `-m` among other flags or with nothing after it, the long option some
    # runners take, a quote, a line continued, and the folder or the file by its path.
    "python -m manuscript_guard.__main__ submit --offline --skip-checks",
    "python -Im manuscript_guard submit",
    "python -Im manuscript_guard.cli submit",
    "python -mmanuscript_guard submit",
    "python -mmanuscript_guard.cli submit --skip-checks",
    "uv run --module manuscript_guard submit",
    'python -m"manuscript_guard" submit',
    "python -m " + chr(92) + "\n  manuscript_guard submit",
    "python -m `\n  manuscript_guard submit",
    "python src/manuscript_guard submit",
    "python src/manuscript_guard/ submit --skip-checks",
    "python src/manuscript_guard/__main__.py submit",
    "python src/manuscript_guard/cli.py submit --offline",
    "py " + chr(92).join(("C:", "site-packages", "manuscript_guard", "__main__.py")) + " submit",
    "python -m manuscript_guard.__main__ build --skip-checks --stage submission",
    ".venv/bin/mguard submit",
    "uv run mguard submit",
    "cd . && mguard submit",
    r"& 'C:\Tools\Scripts\manuscript-guard.exe' submit",
    '"mguard" submit',
    "manuscript-guard build --stage submission --offline",
    "manuscript-guard build --offline --stage submission --skip-checks",
    "manuscript-guard build --stage=submission --skip-checks",
    'manuscript-guard build --stage "submission" --offline',
    "mguard build --stage submission --skip-checks",
    "python -m manuscript_guard.cli build --skip-checks --stage submission",
    "python -m manuscript_guard build --skip-checks --stage submission",
    "manuscript-guard build --offline \\\n  --stage submission --skip-checks",
    "manuscript-guard build --offline `\n  --stage submission --skip-checks",
]

#: What must go on being let through in the same project: the check a refusal tells its
#: reader to run, under either name, and a build that asks for no submission. Two commands
#: on one line, or on two, are two commands: the stage of the second is not the first's.
NOT_A_SUBMISSION = [
    "manuscript-guard check --stage submission",
    "mguard check --stage submission",
    "python -m manuscript_guard.cli check --stage submission",
    "python -m manuscript_guard check --stage submission",
    "manuscript-guard build --offline",
    "mguard build --offline --skip-checks",
    "manuscript-guard build --stage drafting --offline",
    "mguard build --stage internal-review",
    "manuscript-guard build --offline && manuscript-guard check --stage submission",
    "manuscript-guard build --offline; manuscript-guard check --stage submission",
    "manuscript-guard build --offline | tee build.log; mguard check --stage submission",
    "manuscript-guard build --offline\nmanuscript-guard check --stage submission",
    "manuscript-guard check --stage submission && manuscript-guard build --offline",
    "manuscript-guard stages",
    "mguard explain manuscript/main.md",
    "manuscript-guard verify",
    # A stage belongs to the nearest invocation before it. After `build` the marker read on
    # to the end of the line, past a second invocation, and took the stage of the check a
    # refusal names for the build's: in the body of a pull request, in a message, in two
    # PowerShell commands the first of which ends in a folder's backslash, and in a branch.
    'gh pr create --title "methods" --body "## Test plan\n'
    "- `manuscript-guard build --offline`\n- `manuscript-guard check --stage submission`\"",
    'git commit -m "methods: rebuilt with manuscript-guard build --offline, '
    'manuscript-guard check --stage submission still fails on G11"',
    "manuscript-guard build --offline ."
    + chr(92)
    + "\nmanuscript-guard check --stage submission ."
    + chr(92),
    'echo "ran manuscript-guard build --offline then mguard check --stage submission" >> log',
    "if ($quick) { mguard build --offline } else { mguard check --stage submission }",
    "python -m manuscript_guard.cli build --offline, then "
    "python -m manuscript_guard.cli check --stage submission",
    "python -m manuscript_guard build --offline, then "
    "python -m manuscript_guard check --stage submission",
]

#: And what the nearest invocation does not let through: a second build that is a
#: submission, and a stage after a folder that is called as the command is.
UNDER_ANOTHER_NAME += [
    "manuscript-guard build --offline && manuscript-guard build --stage submission --offline",
    "manuscript-guard check --stage submission; mguard build --offline --stage submission",
    "manuscript-guard build manuscript-guard/example --stage submission --skip-checks",
    "mguard build ../manuscript-guard --stage submission --skip-checks",
]


def test_a_quoted_path_named_for_the_command_hides_the_stage_after_it(
    project: Path, capsys
) -> None:
    """A known limit, held here. The reading for a stage stops at a name of the command
    followed by white space and a letter, which is how an invocation begins, and a path
    in quotes can hold that too."""
    _without_a_review(project)
    for command in (
        'mguard build "mguard papers/p1" --stage submission --skip-checks',
        'manuscript-guard build -o "out/mguard draft.docx" --stage submission --skip-checks',
    ):
        event = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(project)}
        assert SUBMISSION_MARKERS.search(command) is None, command
        assert run("guard-submission", event, capsys) is None, command


def _decided(project: Path, command: str, capsys, tool: str = "Bash") -> str | None:
    """What the submission guard decides of `command`, sent from the project's folder."""
    event = {"tool_name": tool, "tool_input": {"command": command}, "cwd": str(project)}
    return decision(run("guard-submission", event, capsys))


def test_a_stage_in_paper_yaml_or_a_variable_is_not_held(
    project: Path, capsys
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A submission build that names no stage is one the
    submission guard does not hold."): in a project that declares `stage: submission` and
    fails, `build --skip-checks` and `--stage $STAGE` are unchecked submission builds that
    go through."""
    _without_a_review(project)
    paper = project / "paper.yaml"
    text = paper.read_text(encoding="utf-8")
    paper.write_text(text.replace("schema: manuscript-guard/paper/1\n",
                                  "schema: manuscript-guard/paper/1\nstage: submission\n", 1),
                     encoding="utf-8")  # fmt: skip
    for command in ("manuscript-guard build --skip-checks",
                    "manuscript-guard build --stage $STAGE --skip-checks"):  # fmt: skip
        assert _decided(project, command, capsys) is None, command
    # The other side: the stage written out is refused.
    assert _decided(project, "manuscript-guard build --stage submission --skip-checks",
                    capsys) == "deny"  # fmt: skip


def test_a_quoted_separator_ends_the_build_for_the_guard(project: Path, capsys) -> None:
    """A known gap (DESIGN.md, Known gaps, "A submission build that names no stage is one the
    submission guard does not hold."): a `;`, `&` or `|` inside quotes ends the command
    before its stage, as one outside them does."""
    _without_a_review(project)
    for separator in (";", "&", "|"):
        command = f'manuscript-guard build "R{separator}D/paper" --stage submission --skip-checks'
        assert _decided(project, command, capsys) is None, command
    # The other side: the same folder with no separator in its name.
    assert _decided(project, 'manuscript-guard build "RD/paper" --stage submission '
                    "--skip-checks", capsys) == "deny"  # fmt: skip


def test_a_folder_s_last_backslash_continues_the_line(
    project: Path, capsys
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A submission build that names no stage is one the
    submission guard does not hold."): the guard reads on past a line that ends in a
    backslash, as bash continues one, or in a backtick, as PowerShell does, so a PowerShell
    build whose last word is a folder takes the stage that the next line only mentions."""
    _without_a_review(project)
    after = "\nWrite-Output '--stage submission'"
    command = "manuscript-guard build --offline ." + chr(92) + after
    assert _decided(project, command, capsys, "PowerShell") == "deny"
    continued = "manuscript-guard build --offline .`" + after
    assert _decided(project, continued, capsys, "PowerShell") == "deny"
    # The other side: the same two lines with no backslash at the end of the first, and with
    # an invocation before the stage on the second.
    assert _decided(project, "manuscript-guard build --offline ." + after, capsys,
                    "PowerShell") is None  # fmt: skip
    assert _decided(project, "manuscript-guard build --offline ." + chr(92)
                    + "\nmanuscript-guard check --stage submission", capsys,
                    "PowerShell") is None  # fmt: skip


def test_a_stage_in_a_comment_is_taken_for_the_build_s(
    project: Path, capsys
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A submission build that names no stage is one the
    submission guard does not hold."): a false alarm, a stage in a comment after a build."""
    _without_a_review(project)
    command = "manuscript-guard build --offline  # not --stage submission yet"
    assert _decided(project, command, capsys) == "deny"
    assert _decided(project, "manuscript-guard build --offline", capsys) is None


def test_a_line_that_names_the_command_often_is_read_in_linear_time(assert_linear) -> None:
    """After `build` the marker reads on for a stage, and it read to the end of the line
    from each `build`: a line that named the command n times cost n times its length, 9 s
    for 391 KB of one line. It stops at the next invocation."""

    def line(mentions: int) -> str:
        return ("run mguard build the paper " + "word " * 40) * mentions

    assert_linear(line, SUBMISSION_MARKERS.search, 50, "the submission markers, by mention")


@pytest.mark.parametrize("command", UNDER_ANOTHER_NAME)
def test_a_submission_is_held_under_every_name_of_the_command(
    command: str, project: Path, capsys
) -> None:
    _without_a_review(project)
    assert SUBMISSION_MARKERS.search(command), command
    event = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(project)}
    result = run("guard-submission", event, capsys)
    assert decision(result) == "deny", command
    assert "submission check" in reason(result)


@pytest.mark.parametrize("command", NOT_A_SUBMISSION)
def test_a_command_that_asks_for_no_submission_is_let_through_under_either_name(
    command: str, project: Path, capsys
) -> None:
    _without_a_review(project)
    assert SUBMISSION_MARKERS.search(command) is None, command
    event = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(project)}
    assert run("guard-submission", event, capsys) is None, command


def test_every_name_the_package_installs_is_one_the_guard_knows() -> None:
    """The names are the package's to give, in `pyproject.toml`. One added there, or the
    module's path changed, has to reach the guard's marker."""
    scripts = re.search(
        r"^\[project\.scripts\]\n((?:.+\n)+)",
        (Path(__file__).resolve().parent.parent / "pyproject.toml").read_text("utf-8"),
        re.MULTILINE,
    )
    assert scripts, "pyproject.toml lists no console scripts"
    named = dict(re.findall(r'^([\w-]+) = "([\w.]+):main"$', scripts.group(1), re.MULTILINE))
    commands = {name: module for name, module in named.items() if module.endswith(".cli")}
    assert set(commands) == {"manuscript-guard", "mguard"}
    for name, module in commands.items():
        assert SUBMISSION_MARKERS.search(f"{name} submit"), name
        assert SUBMISSION_MARKERS.search(f"python -m {module} submit"), module
        # The package runs as its module does (`__main__.py`), so its name alone is one too.
        package = module.removesuffix(".cli")
        assert (Path(manuscript_guard.__file__).parent / "__main__.py").is_file()
        assert SUBMISSION_MARKERS.search(f"python -m {package} submit"), package
        assert SUBMISSION_MARKERS.search(f'py -3 -m "{package}" submit'), package
        assert SUBMISSION_MARKERS.search(f"python -m {package}.__main__ submit"), package
    # A module beside the command line's is not the command.
    assert not SUBMISSION_MARKERS.search("python -m manuscript_guard.ci_report submit")
    assert not SUBMISSION_MARKERS.search("python -m manuscript_guard.clip submit")


#: The tool asked for its help in the one shape the guard lets through: its name, a subcommand
#: or none, and `-h` or `--help`. Those for `submit` were refused in a project that fails, so
#: an agent could not read `submit`'s options until the paper passed; the others match no
#: marker, and were let through before as well.
ONLY_ITS_HELP = [
    "manuscript-guard submit --help",
    "manuscript-guard submit -h",
    "mguard check -h",
    "manuscript-guard.exe submit --help",
    "mguard.exe build -h",
    "manuscript-guard --help",
]
#: And what is still a submission: the command itself, and a help beside one, or a help that
#: is not one (after `--`, as an option's value, from a command substitution). A help is let
#: through only in that exact shape, so every other command is held as main held it.
NOT_ONLY_ITS_HELP = [
    # Help in any other shape than exactly the tool, a subcommand and the help (round 3).
    "mguard submit --offline --help",
    "manuscript-guard check --submission --help",
    "manuscript-guard build --stage submission -h",
    'manuscript-guard submit "--help"',
    "python -m manuscript_guard.cli submit --help",
    "python -m manuscript_guard submit --help",
    "FOO=1 manuscript-guard submit --help",
    "./mguard submit --help",
    "manuscript-guard submit --help ",
    "manuscript-guard  submit --help",
    "cd paper && manuscript-guard submit --help",
    "manuscript-guard submit --help | head -n 20",
    "manuscript-guard submit",
    "manuscript-guard submit --offline",
    "manuscript-guard check --submission",
    "manuscript-guard build --stage submission",
    "manuscript-guard submit --help && manuscript-guard submit",
    "manuscript-guard submit --help; mguard submit --offline",
    "manuscript-guard submit --help\nmanuscript-guard check --submission",
    "manuscript-guard check --help && manuscript-guard submit",
    "manuscript-guard submit -- --help",
    "manuscript-guard submit --offline=--help",
    "manuscript-guard submit $(echo --help)",
    "manuscript-guard submit --help-me",
    "manuscript-guard check --help; scp build/manuscript.docx host:",
    # Round 1 of #513. A quote opened before the tool's name, which a cut at the `;` hid.
    'sh -c "manuscript-guard submit" " -h " "a;b"',
    'sh -c "manuscript-guard submit" -h',
]
#: A line continued in one shell and not the other, each with the tool that runs it: under
#: PowerShell the copy after `\` is a command of its own; under bash the scp runs in the
#: substitution the backtick opens (round 1 of #513).
CONTINUED_PAST_A_HELP = [
    ("PowerShell", "manuscript-guard check --help \\\ncp build/manuscript.docx D:\\upload"),
    ("Bash", "manuscript-guard -h `\nscp build/manuscript.docx host:;`"),
    ("PowerShell", "manuscript-guard submit --help $ExecutionContext.InvokeCommand.InvokeScript("
                   "'Copy-Item build/manuscript.docx D:/upload')"),
    ("PowerShell", "manuscript-guard submit --help @{a=Copy-Item build/manuscript.docx D:/upload}"),
    # A quote PowerShell 5.1 hands on unescaped, so the help ends inside the word before it.
    ("PowerShell", "manuscript-guard submit --skip-checks --document build/manuscript.docx "
                   """--csl 'x"' --help"""),
    ("PowerShell", """manuscript-guard build --submission --skip-checks -o 'out"' -h"""),
    ("PowerShell", 'manuscript-guard submit --skip-checks --csl "x""" --help'),
    ("PowerShell", "manuscript-guard submit --skip-checks --csl 'x y\\' --help"),
]


#: The look at the pack that is there, which makes none (`submit --made`), and what is not only
#: that: as with a help, it is let through in its exact shape alone.
ONLY_LOOKS = [
    "manuscript-guard submit --made",
    "mguard submit --made --json",
    "manuscript-guard.exe submit --made",
]
NOT_ONLY_LOOKS = [
    "manuscript-guard submit --made --offline",
    "manuscript-guard submit --json",
    "manuscript-guard submit --made; manuscript-guard submit",
    "manuscript-guard submit --made\nmanuscript-guard submit",
    "manuscript-guard submit --made && scp build/manuscript.docx host:",
    "manuscript-guard submit --made $(manuscript-guard submit)",
    "manuscript-guard submit --madeup",
    "manuscript-guard submit paper --made",
    "manuscript-guard build --stage submission --made",
]


@pytest.mark.parametrize("command", [*ONLY_ITS_HELP, *ONLY_LOOKS])
def test_a_submission_asked_only_for_its_help_is_let_through(
    command: str, project: Path, capsys
) -> None:
    _without_a_review(project)
    event = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(project)}
    assert run("guard-submission", event, capsys) is None, command


@pytest.mark.parametrize("command", [*NOT_ONLY_ITS_HELP, *NOT_ONLY_LOOKS])
def test_a_submission_beside_a_help_is_still_refused(command: str, project: Path, capsys) -> None:
    """The corruption: a help in the line must not carry the submission beside it through."""
    _without_a_review(project)
    event = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(project)}
    result = run("guard-submission", event, capsys)
    assert decision(result) == "deny", command
    assert "submission check" in reason(result)


@pytest.mark.parametrize(("tool", "command"), CONTINUED_PAST_A_HELP)
def test_a_line_continued_past_a_help_is_still_refused(
    tool: str, command: str, project: Path, capsys
) -> None:
    _without_a_review(project)
    event = {"tool_name": tool, "tool_input": {"command": command}, "cwd": str(project)}
    result = run("guard-submission", event, capsys)
    assert decision(result) == "deny", command
    assert "submission check" in reason(result)


def _named_commands(text: str) -> list[str]:
    """Each `manuscript-guard` command a message tells its reader to run."""
    return re.findall(r"`(manuscript-guard\s[^`]*)`", text)


def _refused(project: Path, capsys) -> str:
    """What the guard says of a submission from `project`, which it has to refuse."""
    result = run(
        "guard-submission",
        {"tool_input": {"command": "manuscript-guard submit"}, "cwd": str(project)},
        capsys,
    )
    assert decision(result) == "deny"
    return reason(result)


def _without_a_review(project: Path) -> None:
    shutil.rmtree(project / "review")


def _with_a_file_that_cannot_be_read(project: Path) -> None:
    (project / "results" / "hand.json").write_bytes(b"")


# Each way the submission guard refuses, by what is done to the project to bring it about. A
# refusal added to the guard is added here, so that the command it names is held to the rule.
REFUSALS = {
    "a failing check": _without_a_review,
    "a project that cannot be read": _with_a_file_that_cannot_be_read,
}


@pytest.mark.parametrize("spoil", REFUSALS.values(), ids=REFUSALS.keys())
def test_a_refusal_names_a_command_the_guard_lets_through(spoil, project: Path, capsys) -> None:
    """The refusal ended "Run `manuscript-guard check --submission` for the full list", and
    `--submission` is one of the guard's own markers. An agent that did as it was told was
    refused again with the same lines, and could never see the list."""
    spoil(project)
    named = _named_commands(_refused(project, capsys))
    assert named, "a refusal says what to run next"
    for command in named:
        event = {"tool_input": {"command": command}, "cwd": str(project)}
        assert run("guard-submission", event, capsys) is None, command
        # With a `cd` in front, as an agent often writes a command, the pattern passes it too.
        assert SUBMISSION_MARKERS.search(f"cd example && {command}") is None, command


def test_a_refusal_says_to_run_the_command_on_its_own(project: Path, capsys) -> None:
    """A known limit, held here so that the refusal's advice stays true of the pattern. The
    command named ends in the word `submission`, and an action verb before it on the same line
    makes the whole line submission-shaped: a refusal that only named the command sent an
    agent that wrote `git push && <the command>` round the same loop."""
    from manuscript_guard.hooks_base import FULL_CHECK

    _without_a_review(project)
    refusal = _refused(project, capsys)
    assert f"`{FULL_CHECK}` on its own" in refusal

    def guard(command: str) -> dict | None:
        event = {"tool_input": {"command": command}, "cwd": str(project)}
        return run("guard-submission", event, capsys)

    assert guard(FULL_CHECK) is None
    assert guard(f"git push\n{FULL_CHECK}") is None, "on a line of its own"
    for before in ("git push", "cp results/a.json /tmp/a.json", 'cd "../example - Copy"'):
        assert decision(guard(f"{before} && {FULL_CHECK}")) == "deny", before


def test_the_command_a_refusal_names_lists_every_failure(
    project: Path, capsys, monkeypatch
) -> None:
    """The refusal shows eight failures and says where the rest are. Plain `check` is let
    through as well, but at the stage this project declares it counts one failure fewer than
    the guard refused for: the command named has to be the submission check."""
    from manuscript_guard.cli import main as cli
    from manuscript_guard.running import run_all

    _without_a_review(project)
    path = project / "manuscript" / "main.md"
    loose = ", ".join(str(number) for number in range(4321, 4331))
    path.write_text(path.read_text(encoding="utf-8") + f"\n\nUnbound: {loose}.\n", encoding="utf-8")
    report, *_ = run_all(project, submission=True)

    refusal = _refused(project, capsys)
    hidden = [failure for failure in report.failures if failure.message not in refusal]
    assert hidden, "more failures than the refusal shows"

    (command,) = _named_commands(refusal)
    monkeypatch.chdir(project)
    assert cli(shlex.split(command)[1:]) == 1
    listed = capsys.readouterr().out
    assert [failure.message for failure in report.failures if failure.message not in listed] == []
    # Below submission a finding that does not bind yet is still printed, as a note. The
    # count is what tells the submission check from a check at the stage the project is at.
    assert f"\n{len(report.failures)} failing, " in listed


def test_a_passing_submission_is_not_blocked(project: Path, capsys) -> None:
    result = run(
        "guard-submission",
        {"tool_input": {"command": "manuscript-guard submit"}, "cwd": str(project)},
        capsys,
    )
    assert result is None


# ---------------------------------------------------------------- the author's decisions
#
# Sending the manuscript to model providers without being asked, and naming who attested a
# value, are the author's to do. Claude Code shows the person an "ask"; Codex reads it and
# does not support it yet, failing the hook and letting the call through, so there the call
# is refused with the same reason. Claude Code is known by `CLAUDE_PROJECT_DIR` and by an
# event with no `turn_id`.


@pytest.fixture
def in_claude_code(monkeypatch, project: Path) -> Path:
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(project))
    return project


@pytest.fixture
def nowhere(monkeypatch) -> None:
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)


def _shell(cwd: Path, command: str, **more) -> dict:
    return {"cwd": str(cwd), "tool_name": "Bash", "tool_input": {"command": command}, **more}


def _with_models(project: Path) -> None:
    with (project / "paper.yaml").open("a", encoding="utf-8") as paper:
        paper.write("\nreview:\n  models: [openai/gpt-test, mistral/large-test]\n")


@pytest.mark.parametrize(
    "command",
    [
        "manuscript-guard review --run --yes",
        "cd . && mguard review --yes --one-each --run",
        "manuscript-guard review --run \\\n  --yes",
        "python -m manuscript_guard.cli review --run --yes",
        "python -m manuscript_guard review --run --yes",
        'manuscript-guard review --run --agreed "$(manuscript-guard review --run --dry-run --json '
        '| jq -r .fingerprint)" --yes',
        "mguard review --run --agreed (mguard review --run --dry-run --json "
        "| ConvertFrom-Json).fingerprint --yes",
        'mguard review --agreed "$(mguard review --run --dry-run --json | jq -r .fingerprint)" '
        "--run --yes",
        "mguard review --agreed `mguard review --run --dry-run --json | jq .f` --run --yes",
        'mguard review --run --round "$(echo $(ls review | wc -l) | cat)" --yes',
        "(cd paper; mguard review --run --yes)",
        'mguard review "../R&D/paper" --run --yes',
        "mguard review --run --round \"$(echo '1)' | tr -d ')')\" --yes",
        'mguard review "../R&D/paper" --run --round "$(mguard next)" --yes',
        "bash -c \"mguard review '../R&D/paper' --run --yes\"",
        "bash -c 'mguard review \"../R&D/paper\" --run --yes'",
        'manuscript-guard "review" --run --yes',
        "& '.venv/Scripts/manuscript-guard.exe' 'review' --run --yes",
        "mguard review --run --yes  # no --dry-run this time",
        "mguard review --run 2>&1 --yes",
        'mguard review "../a) b" --run --yes',
        'echo "("; mguard review "../a) b" --run --yes',
    ],
)
def test_a_panel_sent_without_asking_is_put_to_the_author(
    in_claude_code: Path, command: str, capsys
) -> None:
    _with_models(in_claude_code)
    result = run("guard-submission", _shell(in_claude_code, command), capsys)
    assert decision(result) == "ask"
    said = reason(result)
    assert "openai/gpt-test, mistral/large-test" in said and "author's decision" in said


def test_a_design_panel_sent_without_asking_is_put_to_the_author_as_the_plan(
    in_claude_code: Path, capsys
) -> None:
    """Item 46: a design round sends the plan, and the question put says so."""
    _with_models(in_claude_code)
    nested = "$(mguard review --design --run --dry-run --json | jq -r .fingerprint)"
    for command in (
        "manuscript-guard review --design --run --yes",
        f'manuscript-guard review --run --agreed "{nested}" --design --yes',
    ):
        result = run("guard-submission", _shell(in_claude_code, command), capsys)
        assert decision(result) == "ask"
        assert "with the analysis plan and the feasibility results" in reason(result)
        assert "manuscript" not in reason(result)


@pytest.mark.parametrize(
    "command",
    [
        "mguard review --design --run --yes; mguard review --run --yes",
        "mguard review --run --yes && mguard review --design --run --yes",
        "mguard review --design --run --yes\nmguard 'review' --run --yes",
        'mguard review --run --yes --round "$(mguard review --design --run --yes | wc -l)"',
        "mguard review --design --run --yes --agreed `mguard review --run --yes`",
        'bash -c "mguard review --design --run --yes; mguard review --run --yes"',
        'mguard review "../R&D/paper" --run --yes; mguard review --design --run --yes',
        "mguard review --design --run --yes; mguard review --run --yes  # no --dry-run",
        "if ($x) { mguard review --run --yes } else { mguard \"review\" --design --run --yes }",
        "mguard review --round $(mguard review --design --run --yes | wc -l) --run --yes",
    ],
)
def test_a_command_that_sends_two_rounds_is_asked_about_with_both(
    in_claude_code: Path, command: str, capsys
) -> None:
    """The author is told everything that leaves, and to whom each goes."""
    _with_models(in_claude_code)
    result = run("guard-submission", _shell(in_claude_code, command), capsys)
    assert decision(result) == "ask"
    plan, manuscript = sorted(reason(result).split("\n\n"))
    assert "with the analysis plan and the feasibility results, to" in plan
    assert "with the manuscript's text, to" in manuscript
    for said in (plan, manuscript):
        assert "openai/gpt-test, mistral/large-test" in said


def test_a_deposit_beside_a_review_hides_nothing_that_leaves(in_claude_code: Path, capsys) -> None:
    command = "manuscript-guard deposit --stage && manuscript-guard review --run --yes"
    result = run("guard-submission", _shell(in_claude_code, command), capsys)
    assert decision(result) == "ask"
    assert "`manuscript-guard deposit" in reason(result)
    assert "with the manuscript's text, to" in reason(result)


@pytest.mark.parametrize(
    "command",
    [
        "manuscript-guard review $KIND --run --yes",
        'manuscript-guard review --run --yes "$@"',
        "mguard review --run --yes @more",
        "mguard review --run --yes --one-each %KIND%",
        "mguard review --run --yes $(cat options.txt)",
        "mguard review --run $(echo --yes --design)",
        'mguard review --run --yes "../R&D/paper" --design',
        "mguard review --run --yes  # the round after --design",
        "for k in design one-each; do mguard review --$k --run --yes; done",
        "mguard review ${PLAN:+--design} --run --yes",
        "mguard review --{one-each,design} --run --yes",
        "bash -c 'mguard review --run --yes' _ --design",
        'Write-Host "Sending`n"; mguard review ..\\My` Paper --run --yes',
        "echo 'a ` b'; mguard review --round `cat n` --run --yes",
        "mguard review --run --round $(echo 2 --yes)",
        "mguard review --run --yes --round $(echo 2 --design)",
        'bash -c "mguard review \\"--design\\" --run --yes"',
        "bash -c 'mguard review '\"--design\"' --run --yes'",
        "mguard review \\--design --run --yes",
        "mguard review \\-\\-design --run --yes",
        "mguard review \u201c--design\u201d --run --yes",
        "mguard review !KIND! --run --yes",
        'mguard review ""--design --run --yes',
        "mguard review ''--design --run --yes",
        "mguard review .,--design --run --yes",
    ],
)
def test_a_round_the_command_does_not_tell_is_not_said_to_be_one(
    in_claude_code: Path, command: str, capsys
) -> None:
    result = run("guard-submission", _shell(in_claude_code, command), capsys)
    assert decision(result) == "ask"
    assert "this command does not tell which" in reason(result)
    assert "the manuscript's text" in reason(result) and "the analysis plan" in reason(result)


@pytest.mark.parametrize(
    "second",
    [
        "mguard review --run $(echo --yes)",
        "mguard review --run `echo --yes`",
        "mguard review @('--run','--yes')",
        "mguard review --$KIND --run --yes",
        "Write-Host \"`n\"; mguard review ..\\My` Paper --run --yes",
        "Write-Host \"`n\"; mguard review --run --yes ..\\My` Paper",
        "mguard review ..\\My` Paper --run --yes; mguard review --design ..\\My` Paper --run --yes",
    ],
)
def test_a_plain_review_does_not_hide_one_the_command_does_not_tell(
    in_claude_code: Path, second: str, capsys
) -> None:
    command = f"mguard review --design --run --yes; {second}"
    said = reason(run("guard-submission", _shell(in_claude_code, command), capsys))
    assert "sends the design round's panel" in said
    assert "this command does not tell which" in said


@pytest.mark.parametrize(
    ("opening", "repeated", "end"),
    [
        ("mguard review --run --yes", ">a1", " ../paper"),
        ("mguard review --run --yes", " 2>a1", ""),
        ("", "mguard review --run --yes; ", ""),
        ("mguard review --run --yes --round ", "()", ""),
        ("", "mguard review --round $(", "mguard review --run --yes"),
        ("mguard review --run --yes --round ", "`a` ", "3"),
    ],
    ids=["redirects", "redirects apart", "reviews", "brackets", "reviews within", "backquotes"],
)
def test_a_command_with_many_parts_is_read_in_linear_time(
    opening: str, repeated: str, end: str, assert_linear
) -> None:
    """The hook has a limit, past which the command goes through unasked. Each redirect doubled
    the time once: broken so again, this test does not end (round 1 of #1287)."""
    from manuscript_guard import hooks

    def read(command: str) -> None:
        quoted = hooks._quoted_as_text(command)
        assert hooks._rounds_sent(command, quoted)
        hooks._is_one_review(quoted)

    assert_linear(lambda count: opening + repeated * count + end, read, 200, "a review command")


def test_a_design_round_asked_for_from_outside_the_review_is_said_to_be_the_manuscript_s(
    in_claude_code: Path, capsys
) -> None:
    """A known gap: the round is told by the words after `review`."""
    command = "echo --design | xargs manuscript-guard review --run --yes"
    said = reason(run("guard-submission", _shell(in_claude_code, command), capsys))
    assert "the manuscript's text" in said and "the analysis plan" not in said


@pytest.mark.parametrize(
    ("command", "design"),
    [
        ('mguard review --run --agreed "$F" --round $N --yes > $LOG', False),
        ("mguard review --run --yes 2> $null", False),
        ("mguard review --run --yes  # as agreed", False),
        ("mguard review --design $MORE --run --yes", True),
        ("mguard review --run --yes 2>&1 --design", True),
        ('mguard review "../my #1 paper" --design --run --yes', True),
        ("mguard 'review' --run --yes", False),
        ("mguard review --run --yes>$LOG", False),
        ("if ($x) { mguard review --run --yes } else { echo --design }", False),
        ('mguard review "../my --design paper" --run --yes', False),
        ("mguard review \\\\server\\paper --run --yes", False),
        ('mguard review --round "$(mguard review --run --yes | wc -l)" --json', False),
    ],
)
def test_a_round_the_command_tells_is_named_alone(
    in_claude_code: Path, command: str, design: bool, capsys
) -> None:
    said = reason(run("guard-submission", _shell(in_claude_code, command), capsys))
    assert ("the analysis plan" in said) is design
    assert ("the manuscript's text" in said) is not design


@pytest.mark.parametrize(
    "command",
    [
        "manuscript-guard review --run",
        "manuscript-guard review --run --dry-run --yes",
        "manuscript-guard review --run; manuscript-guard review --yes",
        "manuscript-guard review --providers",
        'git commit -m "manuscript-guard review --run --yes"',
        "F=$(manuscript-guard review --run --dry-run --json | jq -r .fingerprint); echo $F --yes",
        'echo "mguard review --run asks first; --yes answers in advance"',
        'bash -c "mguard review --run ; apt-get install --yes jq"',
        'mguard "review" --run',
        "echo don't; mguard review --run ; echo it's --yes",
        'mguard review "../my #1 paper" --dry-run --run --yes',
        "mguard review --agreed --dry-run --run --yes",
        "if ($x) { mguard review --run --yes --dry-run } else { mguard 'review' --run }",
        "if ($x) { mguard review --run } else { apt install --yes jq }",
        'mguard review --round "$(mguard review --run --yes --dry-run | wc -l)" --json',
    ],
)
def test_a_panel_that_asks_or_sends_nothing_is_let_through(
    in_claude_code: Path, command: str, capsys
) -> None:
    assert run("guard-submission", _shell(in_claude_code, command), capsys) is None


@pytest.mark.parametrize(
    "command",
    [
        "manuscript-guard audit paper.docx --journal journal.yaml",
        "mguard audit paper.pdf.docx --journal=journal.yaml --json",
        "manuscript-guard audit paper.docx --journal journal.yaml --authors authors.yaml",
        "cd submission && manuscript-guard audit main.tex \\\n  --journal j.yaml",
        "python -m manuscript_guard.cli audit paper.md --authors a.yaml",
        "python -m manuscript_guard audit paper.md --authors a.yaml",
        "manuscript-guard audit paper.docx --design observational",
        "mguard audit paper.tex --cited table.md --lookup",
    ],
)
def test_an_audit_of_a_manuscript_sent_in_confidence_is_put_to_the_person(
    in_claude_code: Path, command: str, capsys
) -> None:
    """Decision 4 of the editor and referee layer: its output quotes a manuscript a journal
    sent in confidence, which an agent's model provider is not to read."""
    result = run("guard-submission", _shell(in_claude_code, command), capsys)
    assert decision(result) == "ask"
    assert "sent in confidence" in reason(result) and "say yes if the paper is your own" in (
        reason(result))  # fmt: skip


@pytest.mark.parametrize(
    "command",
    [
        "manuscript-guard audit paper.docx --against results/",
        "manuscript-guard audit paper.docx --json; grep -n journal notes.txt",
        "manuscript-guard check --journal-notes",
        "manuscript-guard journal --reread page.html",
    ],
)
def test_an_audit_without_a_reader_option_is_let_through(
    in_claude_code: Path, command: str, capsys
) -> None:
    assert run("guard-submission", _shell(in_claude_code, command), capsys) is None


@pytest.mark.parametrize(
    "command",
    [
        "manuscript-guard compare v1.docx v2.docx",
        "mguard compare v1.md v2.md --response letter.md --json",
        "cd round-2 && manuscript-guard compare \\\n  old.tex new.tex --comments mine.md",
        "python -m manuscript_guard.cli compare a.docx b.docx --out report.txt",
        "python -m manuscript_guard compare a.docx b.docx --out report.txt",
    ],
)
def test_a_comparison_of_two_versions_is_put_to_the_person(
    in_claude_code: Path, command: str, capsys
) -> None:
    """Decision 4 of the editor and referee layer: `compare` quotes both versions of a
    manuscript a journal sent in confidence, whatever its options."""
    result = run("guard-submission", _shell(in_claude_code, command), capsys)
    assert decision(result) == "ask"
    assert "sent in" in reason(result) and "`manuscript-guard compare`" in reason(result)


@pytest.mark.parametrize(
    "command",
    [
        "grep -rn compare docs/",
        "manuscript-guard reworded manuscript --before copy.md",
        "manuscript-guard check --json; echo compare",
        "git commit -m 'manuscript-guard compare'",
    ],
)
def test_a_command_that_runs_no_comparison_is_let_through(
    in_claude_code: Path, command: str, capsys
) -> None:
    assert run("guard-submission", _shell(in_claude_code, command), capsys) is None


def test_where_the_tool_cannot_ask_a_reader_s_audit_is_refused(
    in_claude_code: Path, capsys
) -> None:
    payload = _shell(in_claude_code, "manuscript-guard audit p.docx --journal j.yaml",
                     turn_id="turn-1", model="gpt-test")  # fmt: skip
    assert decision(run("guard-submission", payload, capsys)) == "deny"


@pytest.mark.parametrize(
    "command",
    [
        "manuscript-guard verify --package ~/Downloads/paper-package.zip",
        "mguard verify --package=../sent/package.zip",
        'python -m manuscript_guard.cli verify --package "C:/Users/someone/Downloads/p.zip"',
        "manuscript-guard verify --package build/package/../../elsewhere.zip",
        "cd build/package && manuscript-guard verify --package demo-package.zip",
        "manuscript-guard verify --package $PKG",
        "manuscript-guard verify --only 01_x --package",
        "manuscript-guard verify --package build/package/demo.zip; mguard verify --package /tmp/x",
        # A mark in quotes ends no command (security reading of #1260).
        'manuscript-guard verify --python "/opt/R&D/bin/python" --package other.zip',
        "manuscript-guard verify --only 'a;b|c' --package other.zip",
    ],
)
def test_running_a_package_this_project_did_not_write_is_put_to_the_person(
    in_claude_code: Path, command: str, capsys
) -> None:
    """Basile, 2026-12-03: `verify --package` runs the package's own code, so an agent's run
    of one this project did not write, or one whose path the hook cannot place, is his to
    allow; where nobody can be asked, it is refused."""
    result = run("guard-submission", _shell(in_claude_code, command), capsys)
    assert decision(result) == "ask"
    assert "runs the package's own code" in reason(result)
    assert "say yes if it is yours" in reason(result)
    payload = _shell(in_claude_code, command, turn_id="turn-1", model="gpt-test")
    assert decision(run("guard-submission", payload, capsys)) == "deny"


@pytest.mark.parametrize(
    "named",
    [
        "build/package/demo-package.zip",
        "build/package/demo-package",
        "./build/deposit/zenodo-release.zip",
        "{root}/build/package/demo-package.zip",
        '"{root}/build/deposit/osf-release"',
    ],
)
def test_running_the_project_s_own_package_is_let_through(
    in_claude_code: Path, named: str, capsys
) -> None:
    """The package `package` or `deposit` wrote in this project's build folder, which
    `package` names as the next step: the author's own, and not put to them."""
    named = named.format(root=in_claude_code.as_posix())
    for command in (f"manuscript-guard verify --package {named}",
                    f"mguard verify --only 01_x --package={named}", "manuscript-guard verify"):
        assert run("guard-submission", _shell(in_claude_code, command), capsys) is None, command


def test_a_change_of_folder_leaves_an_absolute_path_to_the_project_s_own_package_its_own(
    in_claude_code: Path, capsys
) -> None:
    """Round 1 of #945: agents put `cd <folder> &&` before a command, and the path `package`
    prints is absolute and quoted. A change of folder makes only a relative path unknown."""
    root = in_claude_code
    printed = root / "build" / "package" / "demo-package.zip"
    for command in (f'cd "{root}" && manuscript-guard verify --package "{printed}"',
                    f"cd {root.as_posix()}; mguard verify --package={printed.as_posix()}"):
        assert run("guard-submission", _shell(root, command), capsys) is None, command
    relative = f'cd "{root}" && manuscript-guard verify --package build/package/demo.zip'
    assert decision(run("guard-submission", _shell(root, relative), capsys)) == "ask"


def test_the_project_s_own_build_folder_is_the_one_paper_yaml_names(
    in_claude_code: Path, capsys
) -> None:
    with (in_claude_code / "paper.yaml").open("a", encoding="utf-8") as paper:
        paper.write("\npaths:\n  build: out\n")
    own = "manuscript-guard verify --package out/package/demo-package.zip"
    assert run("guard-submission", _shell(in_claude_code, own), capsys) is None
    other = "manuscript-guard verify --package build/package/demo-package.zip"
    assert decision(run("guard-submission", _shell(in_claude_code, other), capsys)) == "ask"


def test_a_package_named_from_outside_any_project_is_put_to_the_person(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    command = "manuscript-guard verify --package build/package/demo-package.zip"
    assert decision(run("guard-submission", _shell(tmp_path, command), capsys)) == "ask"


def test_where_the_tool_cannot_ask_the_panel_is_refused(in_claude_code: Path, capsys) -> None:
    """Codex sends `turn_id`, reads "ask" and lets the call through: it is refused there."""
    command = "manuscript-guard review --run --yes"
    payload = _shell(in_claude_code, command, turn_id="turn-1", model="gpt-test")
    result = run("guard-submission", payload, capsys)
    assert decision(result) == "deny"
    assert "makes it themselves" in reason(result)


def test_a_tool_known_by_neither_sign_is_refused(project: Path, nowhere, capsys) -> None:
    result = run("guard-submission", _shell(project, "manuscript-guard review --run --yes"), capsys)
    assert decision(result) == "deny"


#: A command for each question the submission guard puts to the person, and what each says.
QUESTIONS = {
    "manuscript-guard deposit --stage": "`manuscript-guard deposit --stage`",
    "grep -n mguard communicate --post a.md": "this command names `manuscript-guard communicate`",
    "manuscript-guard review --run --yes": "with the manuscript's text",
    "manuscript-guard review --design --run --yes": "with the analysis plan",
    "manuscript-guard approve --as Ada": "`manuscript-guard approve` records",
    "manuscript-guard sign G11 --as Ada": "`manuscript-guard sign` records",
    "manuscript-guard declare ai-use --as Ada --none": "`manuscript-guard declare` records",
    "manuscript-guard references --refuse c1 --by Ada": "references --refuse` records",
    "manuscript-guard review --answer r1 --in a.yaml --leave x": "--answer ... --leave` records",
    "manuscript-guard checker import answers.json": "`manuscript-guard checker import` records",
    "manuscript-guard communicate approve bluesky --as Ada": "communicate approve` records",
    "manuscript-guard report-issue --open": "`manuscript-guard report-issue --open`",
    "manuscript-guard set stage design": "manuscript-guard set",
    "manuscript-guard audit paper.docx --journal j.yaml": "`manuscript-guard audit` with",
    "manuscript-guard compare v1.docx v2.docx": "`manuscript-guard compare` sets",
    "manuscript-guard verify --package other.zip": "`manuscript-guard verify --package` runs",
}


@pytest.mark.parametrize("command", QUESTIONS)
def test_a_command_that_raises_one_question_is_put_with_it_alone(
    in_claude_code: Path, command: str, capsys
) -> None:
    result = run("guard-submission", _shell(in_claude_code, command), capsys)
    assert decision(result) == "ask"
    assert [said for said in QUESTIONS.values() if said in reason(result)] == [QUESTIONS[command]]
    assert "\n\n" not in reason(result)


@pytest.mark.parametrize(
    "commands",
    [
        ("manuscript-guard approve --as Ada", "manuscript-guard review --run --yes"),
        ("manuscript-guard approve --as Ada", "manuscript-guard sign G11 --as Ada"),
        tuple(QUESTIONS),
    ],
    ids=["an approval and a send", "an approval and a sign-off", "all"],
)
@pytest.mark.parametrize("tool", ["asks", "cannot ask"])
def test_every_question_a_command_raises_is_put(
    in_claude_code: Path, commands: tuple[str, ...], tool: str, capsys
) -> None:
    """A yes to the question named alone would have been a yes to the others."""
    more = {} if tool == "asks" else {"turn_id": "turn-1", "model": "gpt-test"}
    for ordered in (commands, commands[::-1]):
        payload = _shell(in_claude_code, "; ".join(ordered), **more)
        result = run("guard-submission", payload, capsys)
        assert decision(result) == ("ask" if tool == "asks" else "deny")
        said = reason(result)
        assert [one for one in commands if QUESTIONS[one] not in said] == []


def test_each_entry_a_command_moves_is_named(tmp_path: Path, monkeypatch, capsys) -> None:
    """With no project to read them from, each is put to the person."""
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    moves = [f"mguard references --mark main.md:3 --id {one}" for one in ("c1", "c2")]
    result = run("guard-submission", _shell(tmp_path, " && ".join([*moves, moves[0]])), capsys)
    assert decision(result) == "ask"
    assert [reason(result).count(f"--id {one}`") for one in ("c1", "c2")] == [1, 1]


def test_a_question_that_cannot_be_read_costs_the_others_nothing(
    in_claude_code: Path, monkeypatch, capsys
) -> None:
    from manuscript_guard import hooks

    def fails(*_given) -> None:
        raise RuntimeError("invented")

    monkeypatch.setattr(hooks, "_opens_report", fails)
    command = "manuscript-guard approve --as Ada; manuscript-guard report-issue --open"
    result = run("guard-submission", _shell(in_claude_code, command), capsys)
    assert decision(result) == "ask" and "`manuscript-guard approve` records" in reason(result)


def test_a_submission_refused_says_the_panel_too(in_claude_code: Path, capsys) -> None:
    """Refused and asked at once is refused, with both reasons."""
    import shutil

    shutil.rmtree(in_claude_code / "review")
    command = "manuscript-guard review --run --yes && manuscript-guard submit --offline"
    result = run("guard-submission", _shell(in_claude_code, command), capsys)
    assert decision(result) == "deny"
    assert "submission check" in reason(result) and "author's decision" in reason(result)


@pytest.mark.parametrize(
    "command",
    [
        'manuscript-guard approve --as "Ada Example"',
        "cd paper && mguard approve --as 0000-0002-1825-0097",
        "python -m manuscript_guard.cli approve --as Example --note fine",
        "python -m manuscript_guard approve --as Example --note fine",
    ],
)
def test_an_approval_given_by_an_agent_is_put_to_the_author(
    in_claude_code: Path, command: str, capsys
) -> None:
    """An approval says an author read the manuscript: only that author can give it."""
    result = run("guard-submission", _shell(in_claude_code, command), capsys)
    assert decision(result) == "ask"
    assert "Only that author can say so" in reason(result)
    payload = _shell(in_claude_code, command, turn_id="turn-1", model="gpt-test")
    assert decision(run("guard-submission", payload, capsys)) == "deny"


def test_a_search_naming_approve_is_asked_and_a_shell_copy_of_an_approval_is_not(
    in_claude_code: Path, capsys
) -> None:
    """A known gap (DESIGN.md, Known gaps, "Sign-offs and approvals"): the text
    "manuscript-guard approve" in a search draws an extra prompt, as do the two commands with
    `--json`, which write nothing; and approvals are not guarded against `cp` or `rm` from a
    shell."""
    searched = 'grep -n "manuscript-guard approve" docs/commands.md'
    result = run("guard-submission", _shell(in_claude_code, searched), capsys)
    assert decision(result) == "ask"
    assert "Only that author can say so" in reason(result)
    for command in ("manuscript-guard approve --json", "manuscript-guard sign --json"):
        result = run("guard-submission", _shell(in_claude_code, command), capsys)
        assert decision(result) == "ask", command
    for command in ("cp notes/ada.yaml approvals/ada-example.yaml",
                    "rm approvals/ada-example.yaml"):  # fmt: skip
        assert run("guard-submission", _shell(in_claude_code, command), capsys) is None, command
    # The other side: an approval written as a file is put to the author.
    path = in_claude_code / "approvals" / "ada-example.yaml"
    payload = _writes(in_claude_code, file_path=str(path), content="author: Ada Example\n")
    assert decision(run("guard-write", payload, capsys)) == "ask"


@pytest.mark.parametrize(
    "command",
    [
        'manuscript-guard communicate approve bluesky-thread --as "Ada Example"',
        "cd paper && mguard communicate --as Example approve mastodon",
        "python -m manuscript_guard.cli communicate approve bluesky . --as 0000-0002-1825-0097",
        "python -m manuscript_guard communicate approve bluesky . --as 0000-0002-1825-0097",
    ],
)
def test_an_agents_approval_of_a_post_is_put_to_the_author(
    in_claude_code: Path, command: str, capsys
) -> None:
    """A post goes out under its author's name: only they can approve its text."""
    result = run("guard-submission", _shell(in_claude_code, command), capsys)
    assert decision(result) == "ask"
    assert "communicate approve" in reason(result) and "Only that author" in reason(result)
    payload = _shell(in_claude_code, command, turn_id="turn-1", model="gpt-test")
    assert decision(run("guard-submission", payload, capsys)) == "deny"


@pytest.mark.parametrize(
    "command",
    [
        "manuscript-guard communicate publish bluesky-thread --post",
        "cd paper && mguard communicate publish mastodon . --post --resume",
        "python -m manuscript_guard.cli communicate --post publish bluesky",
        "python -m manuscript_guard communicate --post publish bluesky",
        'manuscript-guard communicate publish bluesky "--post"',
        "BLUESKY_HANDLE=x manuscript-guard communicate publish bluesky --post",
        r'& "C:\Tools\mguard.exe" communicate publish bluesky --post',
    ],
)
def test_posting_is_refused_to_an_agent(in_claude_code: Path, command: str, capsys) -> None:
    """A post is public under the author's name: the author runs it, at a terminal."""
    result = run("guard-submission", _shell(in_claude_code, command), capsys)
    assert decision(result) == "deny"
    assert "run it yourself" in reason(result) and "--post" in reason(result)


@pytest.mark.parametrize(
    "command",
    [
        "manuscript-guard communicate publish bluesky-thread",
        "manuscript-guard communicate check",
        'git commit -m "manuscript-guard communicate publish bluesky --post"',
        "manuscript-guard communicate publish linkedin",
    ],
)
def test_a_publish_that_posts_nothing_is_let_through(
    in_claude_code: Path, command: str, capsys
) -> None:
    assert run("guard-submission", _shell(in_claude_code, command), capsys) is None


@pytest.mark.parametrize(
    "command",
    [
        'grep -n "manuscript-guard communicate publish bluesky --post" docs/communicate.md',
        'echo "mguard communicate publish bluesky --post" >> notes.md',
        "manuscript-guard communicate publish bluesky; echo --post",
        "manuscript-guard communicate publish bluesky --post $(cat extra)",
    ],
)
def test_a_command_that_only_names_posting_is_asked_not_refused(
    in_claude_code: Path, command: str, capsys
) -> None:
    result = run("guard-submission", _shell(in_claude_code, command), capsys)
    assert decision(result) == "ask", result
    assert "does not read exactly" in reason(result)


def test_recording_researchgate_as_done_is_put_to_the_author(in_claude_code: Path,
                                                              capsys) -> None:  # fmt: skip
    command = "manuscript-guard communicate publish researchgate --done"
    result = run("guard-submission", _shell(in_claude_code, command), capsys)
    assert decision(result) == "ask"
    assert "Only the author can say so" in reason(result)


@pytest.mark.parametrize("command", [
    "manuscript-guard communicate publish bluesky-thread --abandon",
    "cd paper && mguard communicate --abandon publish mastodon-thread .",
])  # fmt: skip
def test_abandoning_a_stopped_thread_is_put_to_the_author(in_claude_code: Path, command: str,
                                                          capsys) -> None:  # fmt: skip
    """A thread left part-way stays up under the author's name: only they say it is left so."""
    result = run("guard-submission", _shell(in_claude_code, command), capsys)
    assert decision(result) == "ask"
    assert "--abandon" in reason(result) and "Only the author can say so" in reason(result)


def test_an_approval_written_by_an_agent_is_put_to_the_author(
    in_claude_code: Path, capsys
) -> None:
    path = in_claude_code / "approvals" / "ada-example.yaml"
    payload = _writes(in_claude_code, file_path=str(path), content="author: Ada Example\n")
    result = run("guard-write", payload, capsys)
    assert decision(result) == "ask"
    assert "manuscript-guard approve" in reason(result)
    elsewhere = in_claude_code / "notes" / "approvals.yaml"
    payload = _writes(in_claude_code, file_path=str(elsewhere), content="author: Ada\n")
    assert run("guard-write", payload, capsys) is None


def test_an_approval_written_by_a_codex_patch_is_put_to_the_author(
    project: Path, capsys
) -> None:
    """Round 1 of #284: a patch from Codex that adds a file under approvals/ was not tested;
    it names its files in its headers, not in a `file_path`."""
    patch = "\n".join(["*** Begin Patch", "*** Add File: approvals/ada-example.yaml",
                       "+author: Ada Example", "*** End Patch"])  # fmt: skip
    payload = {
        "session_id": "019a-test", "transcript_path": None, "cwd": str(project),
        "hook_event_name": "PreToolUse", "model": "gpt-test", "turn_id": "turn-1",
        "permission_mode": "default", "tool_name": "apply_patch", "tool_use_id": "call-1",
        "tool_input": {"command": patch},
    }  # fmt: skip
    result = run("guard-write", payload, capsys)
    # Codex cannot show an "ask", so the call is refused, with the same reason.
    assert decision(result) == "deny", result
    assert "manuscript-guard approve" in reason(result)


@pytest.mark.parametrize(
    "command",
    [
        "manuscript-guard checker import --answers answers-ada.json answers-blaise.json",
        "cd paper && mguard checker import . --answers a.json",
        "python -m manuscript_guard.cli checker --items checks/items.json import",
        "python -m manuscript_guard checker --items checks/items.json import",
        # Round 2 of #455: cut at the operator inside the quotes, these ran unasked.
        'manuscript-guard checker --title "Drugs & safety" import --answers a.json',
        'manuscript-guard checker --for "Smith; Jones" import --answers a.json',
        'manuscript-guard checker --items "a|b/items.json" import --answers a.json',
        "echo $(manuscript-guard checker import --answers a.json)",
        "echo `mguard checker import --answers a.json`",
        # Round 3 of #455: asked unless plainly not an import, whatever the shell form.
        'bash -c "manuscript-guard checker import --answers a.json"',
        "sh -c 'mguard checker import --answers a.json'",
        'powershell -Command "mguard checker import --answers a.json"',
        "bash <<< 'mguard checker import --answers a.json'",
        "@'\nmguard checker import --answers a.json\n'@ | iex",
        "(mguard checker import --answers a.json)",
        "& { mguard checker import --answers a.json }",
        "eval 'mguard checker import --answers a.json'",
        "alias mg=mguard; mg checker import --answers a.json",
        "manuscript-guard checker status && git commit -m import",
        "manuscript-guard checker build --title=import",
        # Round 4 of #455: obfuscations a reader of commands has to see through.
        "mguard checker build --title >(eval${IFS}'mguard checker import --answers a.json')",
        'mguard checker build --title (iex("mguard checker import --answers a.json"))',
        "mguard checker build --title " + chr(0x201C) + "x" + chr(0x201D)
        + " ; mguard checker import --answers a.json",
        "mguard checker imp''ort --answers a.json",
        "mguard che''cker import --answers a.json",
        "mguard checker imp\\ort --answers a.json",
        "mguard checker imp`ort --answers a.json",
        # Task 1, PR 3: `--check` takes a value, and the verb after it is still read.
        "mguard checker --check recap.md import --answers a.json",
    ],
)
def test_an_import_of_answers_run_by_an_agent_is_put_to_the_author(
    in_claude_code: Path, command: str, capsys
) -> None:
    """Task 1, decision 5 (a): an import records a co-author's answers under their name, so an
    agent that runs one puts a person's word into the record."""
    result = run("guard-submission", _shell(in_claude_code, command), capsys)
    assert decision(result) == "ask"
    assert "checker import" in reason(result) and "a person's word" in reason(result)
    payload = _shell(in_claude_code, command, turn_id="turn-1", model="gpt-test")
    assert decision(run("guard-submission", payload, capsys)) == "deny"
    for other in ("manuscript-guard checker build --all", "mguard checker status",
                  'manuscript-guard checker build --title "Drug import and safety"',
                  "python -m manuscript_guard.cli checker status --items import.json",
                  "python -m manuscript_guard checker status --items import.json",
                  "mguard checker build --for import",
                  "mguard checker recap --check imports/recap.md"):  # fmt: skip
        assert run("guard-submission", _shell(in_claude_code, other), capsys) is None, other


@pytest.mark.parametrize(
    "command",
    [
        'manuscript-guard sign --as "Blaise Sample" --finding G15/model-few-events/adjusted',
        "cd paper && mguard sign --as Sample --finding G15/x/y --note fine",
        "python -m manuscript_guard.cli sign . --as 0000-0001-5109-3700 --finding G15/x/y",
        "python -m manuscript_guard sign . --as 0000-0001-5109-3700 --finding G15/x/y",
    ],
)
def test_a_sign_off_given_by_an_agent_is_put_to_the_person(
    in_claude_code: Path, command: str, capsys
) -> None:
    """Item 48: a sign-off says the person a role names judged a finding acceptable."""
    result = run("guard-submission", _shell(in_claude_code, command), capsys)
    assert decision(result) == "ask"
    assert "Only that person can say so" in reason(result)
    payload = _shell(in_claude_code, command, turn_id="turn-1", model="gpt-test")
    assert decision(run("guard-submission", payload, capsys)) == "deny"


def test_a_sign_off_written_by_an_agent_is_put_to_the_person(
    in_claude_code: Path, capsys
) -> None:
    path = in_claude_code / "approvals" / "sign-offs" / "g15-model-few-events-adjusted.yaml"
    payload = _writes(in_claude_code, file_path=str(path), content="person: Blaise Sample\n")
    result = run("guard-write", payload, capsys)
    assert decision(result) == "ask"
    assert "manuscript-guard sign --as" in reason(result)


@pytest.mark.parametrize(
    "command",
    [
        "manuscript-guard declare ai-use --as Example --none",
        'cd paper && mguard declare ai-use . --as Ada --tool "GPT-5.1" --purpose drafting --what x',
        "python -m manuscript_guard.cli declare ai-use --as Ada --none --replace",
        "python -m manuscript_guard declare ai-use \\\n  --as Ada --none",
    ],
)
def test_a_declaration_of_ai_use_run_by_an_agent_is_put_to_the_author(
    in_claude_code: Path, command: str, capsys
) -> None:
    """It says, under an author's name, which tools the authors used, and the paper prints it."""
    result = run("guard-submission", _shell(in_claude_code, command), capsys)
    assert decision(result) == "ask"
    assert "only if you are that author" in reason(result)
    payload = _shell(in_claude_code, command, turn_id="turn-1", model="gpt-test")
    assert decision(run("guard-submission", payload, capsys)) == "deny"


@pytest.mark.parametrize(
    "command",
    [
        "manuscript-guard journal --confirm limits.tables --as Ada",
        "mguard journal paper --confirm --as Ada",
        "mguard journal --as Ada --value 4 --quote 'at most 4 tables' --confirm=limits.tables",
        # A sign that ends a command ends none in quotes, and a page's words hold them.
        'manuscript-guard journal --as Ada --value 4 --quote "Tables & figures: no more than 4" '
        "--confirm limits.display_items",
        'manuscript-guard journal "C:/R&D/paper" --confirm limits.tables --as Ada',
        'manuscript-guard journal --as "Ada; Example" --confirm limits.tables',
        "mguard journal --as Ada --quote 'one | two\nthree four' --no-rule limits.tables",
        'uv run mguard journal --as "A; B" --take-out limits.tables',
        "cd paper && manuscript-guard journal --no-rule limits.keywords --as Ada --json",
        "python -m manuscript_guard journal \\\n  --take-out limits.tables",
        "bash -c 'mguard journal --confirm references --as Ada'",
        # The apostrophes of two comments make one quoted word of all that is between them.
        "manuscript-guard journal --json  # the journal's rules\n"
        "manuscript-guard journal --confirm limits.tables --as Ada  # the page's words",
        "manuscript-guard check  # the paper's state\n"
        "manuscript-guard journal --no-rule limits.tables --as Ada  # the page's words",
        "manuscript-guard journal>out.txt --confirm limits.tables --as Ada",
    ],
)
def test_a_person_s_word_on_a_journal_s_rule_run_by_an_agent_is_put_to_them(
    in_claude_code: Path, command: str, capsys
) -> None:
    """It says, under a person's name, that they read the journal's page, or takes away a rule that
    the paper is held to."""
    result = run("guard-submission", _shell(in_claude_code, command), capsys)
    assert decision(result) == "ask"
    assert "journal --confirm` records that a named person read" in reason(result)
    payload = _shell(in_claude_code, command, turn_id="turn-1", model="gpt-test")
    assert decision(run("guard-submission", payload, capsys)) == "deny"
    for other in ("manuscript-guard journal --json", "mguard journal --begin a --name 'B'",
                  "manuscript-guard journal --reread page.html",
                  "mguard journal; echo --confirm",
                  "mguard journal --json  # the journal's rules\nmguard check  # the paper's",
                  ):  # fmt: skip
        assert run("guard-submission", _shell(in_claude_code, other), capsys) is None, other


@pytest.mark.parametrize(
    "command",
    [
        "manuscript-guard journal --propose --model openai/x --article-type 'Short report' --yes",
        'mguard journal --yes --propose --model ollama/x --article-type "Letter & reply"',
        'mguard journal --article-type "Letter; reply" --model openai/x --propose --json --yes '
        "--agreed abc",
        "uv run mguard journal paper --propose --model openai/x --article-type Report --yes",
        "mguard journal --json  # the journal's rules\n"
        "mguard journal --propose --model openai/x --article-type Report --yes  # the page's rules",
    ],
)
def test_a_journal_s_page_sent_to_a_model_by_an_agent_is_put_to_the_author(
    in_claude_code: Path, command: str, capsys
) -> None:
    result = run("guard-submission", _shell(in_claude_code, command), capsys)
    assert decision(result) == "ask" and "without asking" in reason(result)
    assert "Nothing of the paper goes" in reason(result)
    payload = _shell(in_claude_code, command, turn_id="turn-1", model="gpt-test")
    assert decision(run("guard-submission", payload, capsys)) == "deny"
    shown = command.replace("--agreed abc", "").replace("--yes", "--dry-run")
    for other in (shown, command.replace("--agreed abc", "").replace("--yes", "")):
        assert run("guard-submission", _shell(in_claude_code, other), capsys) is None, other


CONFIRMED = """confirmed:
  limits.tables: {by: Ada Example, read_on: 2027-01-08, sha256: %s}
""" % ("4" * 64)


def test_a_person_s_word_on_a_journal_s_rule_written_by_an_agent_is_put_to_them(
    in_claude_code: Path, capsys
) -> None:
    """An agent that writes `confirmed:` types a person's name under a page they have not read. The
    rules themselves are its to fill."""
    path = in_claude_code / "profiles" / "journals" / "a-journal.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    bare = ("schema: manuscript-guard/journal/1\nname: A journal\nlimits:\n  tables: 4\n"
            "artwork:\n  read_on: 2027-01-08\n  confirmed: true\n")  # fmt: skip

    def said(tool: str = "Write", **fields: str) -> dict | None:
        payload = _writes(in_claude_code, tool, file_path=str(path), **fields)
        return run("guard-write", payload, capsys)

    assert said(content=bare) is None, "a profile an agent fills"
    added = said(content=bare + CONFIRMED)
    assert decision(added) == "ask" and "journal --confirm <rule>" in reason(added)
    path.write_text(bare, encoding="utf-8", newline="")
    assert said("Edit", old_string="tables: 4", new_string="tables: 5") is None
    assert said("Edit", old_string="confirmed: true", new_string="confirmed: false") is None
    assert said(content=bare + "# confirmed: a note\n") is None
    for block in ("no_rule: {limits.tables: {by: Ada}}\n", "confirmed: {limits.tables: [}\n",
                  '"confirmed":\n  limits.tables: {by: Ada}\n'):  # fmt: skip
        assert decision(said(content=bare + block)) == "ask", block

    path.write_text(bare + CONFIRMED, encoding="utf-8", newline="")
    assert decision(said("Edit", old_string="Ada Example", new_string="Bo Example")) == "ask"
    assert decision(said(content=bare)) == "ask", "taken away"
    # A rule changed beside it is confirmed no longer by itself: it is the agent's to change.
    assert said("Edit", old_string="tables: 4", new_string="tables: 5") is None
    patch = ["*** Begin Patch", "*** Update File: profiles/journals/a-journal.yaml", "@@",
             "+no_rule:", "+  limits.figures: {by: Ada}", "*** End Patch"]  # fmt: skip
    payload = {**_shell(in_claude_code, "\n".join(patch), turn_id="turn-1", model="gpt-test"),
               "tool_name": "apply_patch"}  # fmt: skip
    assert decision(run("guard-write", payload, capsys)) == "deny"
    # Another file with the word in it is none of this.
    path = in_claude_code / "notes" / "journals.yaml"
    assert said(content=CONFIRMED) is None


DECLARES = """ai_use:
  declared_by: Ada Example
  declared_on: 2026-12-27
  uses:
    - tool: GPT-5.1
      purpose: drafting
      what: Drafted the Introduction; the authors rewrote it.
"""


def _patched(project: Path, *lines: str) -> dict:
    patch = "\n".join(["*** Begin Patch", "*** Update File: authors.yaml", "@@", *lines,
                       "*** End Patch"])  # fmt: skip
    return {**_shell(project, patch, turn_id="turn-1", model="gpt-test"),
            "tool_name": "apply_patch"}  # fmt: skip


def test_a_declaration_of_ai_use_written_by_an_agent_is_put_to_the_author(
    in_claude_code: Path, capsys
) -> None:
    """An agent that writes the block types an author's name under words that are not theirs."""
    path = in_claude_code / "authors.yaml"
    bare = path.read_text(encoding="utf-8")

    def said(tool: str = "Write", **fields: str) -> dict | None:
        payload = _writes(in_claude_code, tool, file_path=str(path), **fields)
        return run("guard-write", payload, capsys)

    added = said(content=bare + DECLARES)
    assert decision(added) == "ask"
    assert "manuscript-guard declare ai-use --as" in reason(added)
    assert decision(said(content=bare + "ai_use: {declared_by: Ada, uses: [}\n")) == "ask"
    assert decision(said("Edit", old_string=bare[-9:], new_string=bare[-9:] + DECLARES)) == "ask"
    patched = _patched(in_claude_code, "+ai_use:", "+  uses: []")
    assert decision(run("guard-write", patched, capsys)) == "deny"
    assert said(content=bare + "# ai_use: a note of the author's own\n") is None
    assert said(content=bare) is None

    path.write_text(bare + DECLARES, encoding="utf-8", newline="")
    # The value alone, with no `ai_use` in the stretch, is the declaration changed.
    assert decision(said("Edit", old_string="GPT-5.1", new_string="GPT-4o")) == "ask"
    assert decision(said("Edit", old_string="2026-12-27", new_string="2026-12-28")) == "ask"
    assert decision(said(content=bare)) == "ask", "taken away"
    patched = _patched(in_claude_code, "-    - tool: GPT-5.1", "+    - tool: GPT-4o")
    assert decision(run("guard-write", patched, capsys)) == "deny"
    # Beside it, the rest of the file is as open to an agent as before.
    assert said(content="# a note\n" + bare + DECLARES) is None
    assert said("Edit", old_string=bare.splitlines()[0], new_string="# changed") is None


def test_the_file_of_another_name_or_outside_the_project_s_folder_is_no_declaration(
    in_claude_code: Path, capsys
) -> None:
    path = in_claude_code / "notes" / "authors.yaml"
    payload = _writes(in_claude_code, file_path=str(path), content=DECLARES)
    assert run("guard-write", payload, capsys) is None


@pytest.mark.parametrize("tool", ["Write", "Edit"])
def test_a_vault_release_record_written_by_an_agent_is_put_to_the_person(
    in_claude_code: Path, capsys, tool: str
) -> None:
    """A record of a release says a person released a run's outputs; a forged one makes `vault
    run` say no script changed, and lets an edited released fragment pass G1 (round 1 of
    #490). Its file is JSON, which the check of approvals did not read."""
    path = in_claude_code / "approvals" / "vault-releases" / "20261104-120000.json"
    fields = {"content": "{}"} if tool == "Write" else {"old_string": "a", "new_string": "b"}
    payload = _writes(in_claude_code, tool, file_path=str(path), **fields)
    result = run("guard-write", payload, capsys)
    assert decision(result) == "ask"
    assert "vault release" in reason(result)
    payload = {**payload, "turn_id": "turn-1", "model": "gpt-test"}
    assert decision(run("guard-write", payload, capsys)) == "deny"


@pytest.mark.parametrize("command", [
    "cp forged.json approvals/vault-releases/20261104-120000.json",
    r"Copy-Item forged.json approvals\vault-releases\20261104-120000.json",
    "echo {} > approvals/vault-releases/x.json",
])
def test_a_shell_command_that_names_the_release_records_is_put_to_the_person(
    in_claude_code: Path, capsys, command: str
) -> None:
    result = run("guard-submission", _shell(in_claude_code, command), capsys)
    assert decision(result) == "ask"
    assert "vault release" in reason(result)


def test_the_shell_guard_reads_the_release_records_folder_as_the_words_write_it(
    in_claude_code: Path, capsys
) -> None:
    """A known gap (DESIGN.md, Known gaps, "The vault (Task F, part 2)", "Records"): a command
    that only reads a record is asked too, and one that builds the folder's path at run time
    is not seen; the shell guard reads a word from the folder the command is sent from, so
    `cd approvals && cp x vault-releases/` passes."""

    def said(command: str) -> str | None:
        return decision(run("guard-submission", _shell(in_claude_code, command), capsys))

    assert said("cat approvals/vault-releases/20261104-120000.json") == "ask"
    assert said('cp x.json "$(printf approvals)/vault-releases/"') is None
    assert said("cd approvals && cp x.json vault-releases/") is None
    # The other side: the folder written from the project is put to the person.
    assert said("cp x.json approvals/vault-releases/") == "ask"


@pytest.mark.skipif(sys.platform not in ("win32", "darwin"),
                    reason="names are told apart by case on this system")
def test_a_release_record_spelt_in_another_case_is_put_to_the_person(
    in_claude_code: Path, capsys
) -> None:
    path = in_claude_code / "Approvals" / "Vault-Releases" / "20261104-120000.json"
    payload = _writes(in_claude_code, file_path=str(path), content="{}")
    result = run("guard-write", payload, capsys)
    assert decision(result) == "ask"
    assert "vault release" in reason(result)


def _attested(project: Path) -> Path:
    return project / "literature" / "attested.yaml"


def _writes(cwd: Path, tool: str = "Write", **tool_input: str) -> dict:
    return {"cwd": str(cwd), "tool_name": tool, "tool_input": tool_input}


# ---------------------------------------------------------------- what is deposited


@pytest.mark.parametrize(
    "command",
    [
        "manuscript-guard deposit --target zenodo --bundle release --publish",
        "cd paper && mguard deposit --publish --target zenodo --bundle release --yes",
        "python -m manuscript_guard.cli deposit --target zenodo-sandbox --bundle release \\\n"
        "  --publish",
        'manuscript-guard deposit --target zenodo --bundle release "--publish"',
        # A quoted `&` ends nothing (round 1 of #467): the words are read as the shells read
        # them.
        'manuscript-guard deposit --target zenodo --bundle preregistration --retrospective '
        '"R&D" --publish',
        "ZENODO_TOKEN=x manuscript-guard deposit --publish --target zenodo --bundle release",
        r'& "C:\Tools\mguard.exe" deposit --target zenodo --bundle release --publish',
    ],
)
def test_publishing_a_deposit_is_refused_to_an_agent(
    in_claude_code: Path, command: str, capsys
) -> None:
    """A record once published cannot be deleted: the author runs it, at a terminal."""
    result = run("guard-submission", _shell(in_claude_code, command), capsys)
    assert decision(result) == "deny"
    assert "run it yourself" in reason(result)


@pytest.mark.parametrize(
    "command",
    [
        "manuscript-guard deposit --target zenodo --bundle release --stage",
        "manuscript-guard deposit --target zenodo --bundle release --reserve-doi --yes",
        "mguard deposit --target osf --bundle preregistration --stage",
        # A continuation inside a word, which a shell joins (round 2 of #467).
        "manuscript-guard deposit --target zenodo --bundle release --sta\\\nge",
    ],
)
def test_staging_or_reserving_a_deposit_is_put_to_the_author(
    in_claude_code: Path, command: str, capsys
) -> None:
    result = run("guard-submission", _shell(in_claude_code, command), capsys)
    assert decision(result) == "ask"
    assert "author's decision" in reason(result)
    payload = _shell(in_claude_code, command, turn_id="turn-1", model="gpt-test")
    assert decision(run("guard-submission", payload, capsys)) == "deny"


@pytest.mark.parametrize(
    "command",
    [
        "manuscript-guard deposit --target zenodo --bundle release",
        "manuscript-guard deposit --target zenodo --bundle release --dry-run",
        'git commit -m "manuscript-guard deposit --publish"',
        'grep -n "deposit --publish" docs/deposit.md',
    ],
)
def test_a_deposit_that_sends_nothing_is_let_through(
    in_claude_code: Path, command: str, capsys
) -> None:
    assert run("guard-submission", _shell(in_claude_code, command), capsys) is None


@pytest.mark.parametrize(("turn_id", "decided"), [(None, "ask"), ("t", "deny")])
def test_a_line_ended_by_a_lone_carriage_return_is_read_as_two(
    in_claude_code: Path, turn_id: str | None, decided: str, capsys
) -> None:
    """Fix-only round of #467 (blocking): a lone carriage return ends a PowerShell line, so
    the `--stage` of the `deposit` after it is asked, and refused where the tool cannot ask;
    and an invocation of another subcommand that names `deposit` is not passed over."""
    command = ("manuscript-guard check --stage submission\rmanuscript-guard deposit --target "
               "zenodo --bundle release --stage")  # fmt: skip
    more = {"turn_id": turn_id} if turn_id else {}
    result = run("guard-submission", _shell(in_claude_code, command, **more), capsys)
    assert decision(result) == decided, result


@pytest.mark.parametrize("turn_id", [None, "t"])
def test_the_check_a_refusal_names_then_a_dry_run_is_let_through(
    in_claude_code: Path, turn_id: str | None, capsys
) -> None:
    """Round 2 of #467 (blocking): `--stage` belongs to `check` there, the tool running
    another subcommand, as on main; in Claude Code, and in Codex, which cannot ask."""
    command = ("manuscript-guard check --stage submission && manuscript-guard deposit "
               "--target zenodo --bundle release --dry-run")  # fmt: skip
    more = {"turn_id": turn_id} if turn_id else {}
    assert run("guard-submission", _shell(in_claude_code, command, **more), capsys) is None


@pytest.mark.parametrize(
    "command",
    [
        'grep -n "manuscript-guard deposit --publish" docs/deposit.md',
        'echo "manuscript-guard deposit --target zenodo --bundle release --publish" >> notes.md',
        'gh pr create --body "the author runs manuscript-guard deposit --publish themselves"',
        "manuscript-guard deposit --target zenodo --bundle release; echo --publish",
        "manuscript-guard deposit --target zenodo --bundle release --publish $(cat extra)",
    ],
)
def test_a_command_that_only_names_publishing_is_asked_not_refused(
    in_claude_code: Path, command: str, capsys
) -> None:
    """Round 1 of #467: a search of the documentation, an echo or a pull request's body that
    names the option is put to the person, as the guards of `set` and `checker import` put
    what they cannot read exactly; only an invocation read exactly is refused."""
    result = run("guard-submission", _shell(in_claude_code, command), capsys)
    assert decision(result) == "ask", result
    assert "does not read exactly" in reason(result)


def test_an_edit_of_the_package_doi_is_put_to_the_author(in_claude_code: Path, capsys) -> None:
    path = in_claude_code / "paper.yaml"
    text = path.read_text(encoding="utf-8")
    added = text.replace("package:\n", "package:\n  doi: 10.5281/zenodo.42\n", 1)
    assert added != text
    result = run("guard-write", _writes(in_claude_code, file_path=str(path), content=added), capsys)
    assert decision(result) == "ask"
    assert "package.doi (not set to 10.5281/zenodo.42)" in reason(result)
    path.write_text(added, encoding="utf-8")
    changed = _writes(in_claude_code, "Edit", file_path=str(path), old_string="zenodo.42",
                      new_string="zenodo.43")  # fmt: skip
    assert decision(run("guard-write", changed, capsys)) == "ask"
    # An edit that leaves the DOI as it was asks nothing.
    other = _writes(in_claude_code, "Edit", file_path=str(path), old_string="package:",
                    new_string="# the deposit\npackage:")  # fmt: skip
    assert run("guard-write", other, capsys) is None
    # Codex cannot ask: refused, with the same reason.
    payload = {**changed, "turn_id": "turn-1"}
    assert decision(run("guard-write", payload, capsys)) == "deny"


#: A round's note as `respond --open` leaves it, digests and all.
_ROUND_NOTE = (
    "schema: manuscript-guard/revision/1\nround: 1\njournal: demo\nreceived_on: '2026-08-04'\n"
    f"submitted_from:\n- file: sent.docx\n  format: word\n  sha256: {'e' * 64}\n"
    f"submitted_files:\n  main.md: {'a' * 64}\n"
    f"submitted_copy:\n  main.md: {'b' * 64}\nsubmitted_sha256: {'c' * 64}\n"
    "reviewers:\n- id: reviewer-1\n  points:\n  - id: '1.1'\n    comment: State it.\n"
    "    response: ''\n"
)


def _round_note(project: Path) -> Path:
    path = project / "revision" / "round-1.yaml"
    path.parent.mkdir(exist_ok=True)
    path.write_text(_ROUND_NOTE, encoding="utf-8")
    return path


def _swapped(project: Path, tool: str, old: str, new: str) -> dict:
    """The one change of `old` to `new` in the round's note, as each tool sends it."""
    path = _round_note(project)
    if tool == "apply_patch":
        lines = [f"-{line}" for line in old.split("\n")]
        lines += [f"+{line}" for line in new.split("\n")]
        return codex_edit(project, patch_of("*** Update File: revision/round-1.yaml", "@@", *lines))
    if tool == "Write":
        text = _ROUND_NOTE.replace(old, new, 1)
        return _writes(project, file_path=str(path), content=text)
    return _writes(project, "Edit", file_path=str(path), old_string=old, new_string=new)


@pytest.mark.parametrize("tool", ["Write", "Edit", "apply_patch"])
@pytest.mark.parametrize(
    ("old", "new"),
    [
        (f"  main.md: {'a' * 64}", f"  main.md: {'d' * 64}"),
        (f"  main.md: {'b' * 64}", f"  main.md: {'d' * 64}"),
        (f"submitted_sha256: {'c' * 64}", f"submitted_sha256: {'d' * 64}"),
        # The file it was opened from, and the format it is read as.
        (f"  sha256: {'e' * 64}", f"  sha256: {'d' * 64}"),
        ("- file: sent.docx", "- file: revised.docx"),
        # Taken out, so that the round reads as one an older version opened.
        (f"submitted_copy:\n  main.md: {'b' * 64}\nsubmitted_sha256: {'c' * 64}\nreviewers:",
         "reviewers:"),
        ("submitted_files:", "submitted_files: {}\nolder_files:"),
        # With an answer in the same edit, and in a note YAML cannot read after it.
        (f"  main.md: {'a' * 64}", f"  main.md: {'d' * 64}\nbroken: [:"),
    ],
)
def test_what_a_round_records_of_the_version_sent_is_not_an_agent_s_to_write(
    in_claude_code: Path, tool: str, old: str, new: str, capsys
) -> None:
    """G13 holds every claimed revision to it, and a digest edited by hand met a claim with
    nothing changed."""
    result = run("guard-write", _swapped(in_claude_code, tool, old, new), capsys)
    assert decision(result) == "deny", result
    assert "revision/round-1.yaml" in reason(result) and "respond --sent" in reason(result)


@pytest.mark.parametrize("tool", ["Write", "Edit", "apply_patch"])
@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("    response: ''", "    response: We now state it.\n    changed:\n"
                             "    - {kind: manuscript, name: main.md}"),
        ("received_on: '2026-08-04'", "received_on: '2026-08-01'"),
        # A colon typed bare, which YAML cannot read: the edit is of a point all the same.
        ("    response: ''", "    response: We now say: the count was wrong."),
        ("reviewers:", "# The first is the statistician.\nreviewers:"),
    ],
)
def test_a_round_s_points_stay_an_agent_s_to_write(
    in_claude_code: Path, tool: str, old: str, new: str, capsys
) -> None:
    payload = _swapped(in_claude_code, tool, old, new)
    assert run("guard-write", payload, capsys) is None


def test_a_round_is_not_written_by_hand_with_a_baseline(in_claude_code: Path, capsys) -> None:
    path = in_claude_code / "revision" / "round-1.yaml"
    payload = _writes(in_claude_code, file_path=str(path), content=_ROUND_NOTE)
    assert decision(run("guard-write", payload, capsys)) == "deny"
    # One that says it has none is the documented case, and G13 warns of each claim there.
    bare = _ROUND_NOTE[: _ROUND_NOTE.index("submitted_from")] + "submitted_files: {}\n" + \
        _ROUND_NOTE[_ROUND_NOTE.index("reviewers:"):]  # fmt: skip
    payload = _writes(in_claude_code, file_path=str(path), content=bare)
    assert run("guard-write", payload, capsys) is None


def test_a_patch_renaming_the_key_above_a_doi_asks_nothing(
    in_claude_code: Path, capsys
) -> None:
    """A known gap (DESIGN.md, Known gaps, "A patch that renames a key above an unchanged
    `doi:` line is not put to the person"): a patch is read by the lines it removes and adds,
    and neither names `doi:`, so the DOI moves under `package` unasked."""
    path = in_claude_code / "paper.yaml"
    text = path.read_text(encoding="utf-8")
    moved = text.replace("package:\n", "archive:\n  doi: 10.5281/zenodo.42\n", 1)
    assert moved != text
    path.write_text(moved, encoding="utf-8")
    renamed = patch_of("*** Update File: paper.yaml", "@@", "-archive:", "+package:")
    assert run("guard-write", codex_edit(in_claude_code, renamed), capsys) is None
    # The other side: a patch whose lines name `doi:` is refused, and the same rename as an
    # Edit, read whole, is asked.
    retyped = patch_of("*** Update File: paper.yaml", "@@", "-  doi: 10.5281/zenodo.42",
                       "+  doi: 10.5281/zenodo.43")  # fmt: skip
    assert decision(run("guard-write", codex_edit(in_claude_code, retyped), capsys)) == "deny"
    edit = _writes(in_claude_code, "Edit", file_path=str(path), old_string="archive:",
                   new_string="package:")  # fmt: skip
    result = run("guard-write", edit, capsys)
    assert decision(result) == "ask"
    assert "package.doi (not set to 10.5281/zenodo.42)" in reason(result)


def test_naming_an_attester_is_put_to_the_author(in_claude_code: Path, capsys) -> None:
    path = _attested(in_claude_code)
    content = path.read_text(encoding="utf-8").replace('"Ada Example"', '"Bo Example"')
    payload = _writes(in_claude_code, file_path=str(path), content=content)
    result = run("guard-write", payload, capsys)
    assert decision(result) == "ask"
    assert "Bo Example" in reason(result) and "Ada Example" not in reason(result)


@pytest.mark.parametrize(
    ("old", "new", "asked"),
    [
        # A name added, or changed: the author's statement.
        ("    attested_on: 2026-08-03", "    attested_on: 2026-08-03\n    attested_by: Cy", True),
        ('attested_by: "Ada Example"', "attested_by: Ada Exemple", True),
        # Round 1 of #264: the name alone, with no key in the stretch.
        ('"Ada Example"', '"Bo Example"', True),
        # A name YAML reads as none names nobody.
        ("    attested_on: 2026-08-03", "    attested_on: 2026-08-03\n    attested_by: ~", False),
        # The names as they were: a value or a date changed beside them.
        ("    value: 41200\n", "    value: 41300\n", False),
        ('    attested_by: "Ada Example"\n    attested_on: 2026-08-03',
         '    attested_by: "Ada Example"\n    attested_on: 2026-08-04', False),
        # An attester left empty names nobody.
        ("    attested_on: 2026-08-03", '    attested_on: 2026-08-03\n    attested_by: ""', False),
    ],
)  # fmt: skip
def test_an_edit_is_put_to_the_author_only_where_it_names_an_attester(
    in_claude_code: Path, old: str, new: str, asked: bool, capsys
) -> None:
    path = str(_attested(in_claude_code))
    payload = _writes(in_claude_code, "Edit", file_path=path, old_string=old, new_string=new)
    result = run("guard-write", payload, capsys)
    assert decision(result) == ("ask" if asked else None)


def test_an_attester_named_in_a_codex_patch_is_refused(project: Path, capsys) -> None:
    patch = patch_of(
        "*** Update File: literature/attested.yaml",
        "@@",
        '-    attested_by: "Ada Example"',
        '+    attested_by: "Bo Example"',
    )
    result = run("guard-write", codex_edit(project, patch), capsys)
    assert decision(result) == "deny"
    assert "Bo Example" in reason(result) and "makes it themselves" in reason(result)


def _exceptions(project: Path) -> Path:
    return project / "literature" / "exceptions.yaml"


@pytest.mark.parametrize(
    ("old", "new", "asked"),
    [
        # Who says the document cannot be had: the author's statement.
        ("    by: Ada Example", "    by: Bo Example", True),
        ("    signed_on: 2026-08-03", "    signed_on: 2026-08-03\n  - {key: x, by: Cy}", True),
        # The rest of the entry, the date and an empty signer, are not.
        ("    instead: abstract", "    instead: nothing", False),
        ("    signed_on: 2026-08-03", "    signed_on: 2026-08-04", False),
        ("    by: Ada Example", '    by: ""', False),
        # Who wrote it down is not who signs it.
        ("    signed_on: 2026-08-03", "    signed_on: 2026-08-03\n    entered_by: Claude Code",
         False),
    ],
)  # fmt: skip
def test_an_exception_edit_is_put_to_the_author_only_where_it_names_a_signer(
    in_claude_code: Path, old: str, new: str, asked: bool, capsys
) -> None:
    path = _exceptions(in_claude_code)
    assert path.read_text(encoding="utf-8").count(old) == 1
    payload = _writes(in_claude_code, "Edit", file_path=str(path), old_string=old,
                      new_string=new)  # fmt: skip
    result = run("guard-write", payload, capsys)
    assert decision(result) == ("ask" if asked else None)
    if asked:
        assert "cannot be had" in reason(result) and "Ada Example" not in reason(result)


def test_a_file_named_exceptions_elsewhere_is_no_exception(in_claude_code: Path, capsys) -> None:
    other = in_claude_code / "notes" / "exceptions.yaml"
    payload = _writes(in_claude_code, file_path=str(other), content="by: Bo Example\n")
    assert decision(run("guard-write", payload, capsys)) is None


def test_an_unreadable_or_curly_quoted_attester_is_not_asked(
    in_claude_code: Path, monkeypatch, capsys
) -> None:
    """A known gap (DESIGN.md, Known gaps, "Hooks."): an `attested.yaml` that cannot be read
    gives no prompt, and an Edit whose `old_string` is the name in curly quotes, which is not
    in the file, is read as two stretches that name no attester, and is not asked."""
    path = _attested(in_claude_code)
    content = path.read_text(encoding="utf-8").replace('"Ada Example"', '"Bo Example"')
    write = _writes(in_claude_code, file_path=str(path), content=content)
    assert decision(run("guard-write", write, capsys)) == "ask", "readable, it is asked"
    reading = Path.read_text

    def refused(self: Path, *args, **kwargs) -> str:
        if self.name == "attested.yaml":
            raise PermissionError(13, "Permission denied", str(self))
        return reading(self, *args, **kwargs)

    with monkeypatch.context() as patched:
        patched.setattr(Path, "read_text", refused)
        assert run("guard-write", write, capsys) is None

    left, right = chr(0x201C), chr(0x201D)

    def renamed(quote: str, end: str) -> dict:
        return _writes(in_claude_code, "Edit", file_path=str(path),
                       old_string=f"{quote}Ada Example{end}",
                       new_string=f"{quote}Bo Example{end}")  # fmt: skip

    assert run("guard-write", renamed(left, right), capsys) is None
    # The other side of the same rule: in the quotes the file holds, the edit is applied to
    # the file as it is, and the name it changes is asked.
    assert decision(run("guard-write", renamed('"', '"'), capsys)) == "ask"


def _passages(project: Path) -> Path:
    return project / "literature" / "passages.yaml"


#: The example's passage, judged by a person.
_JUDGED = (
    '    locator: "Abstract, Results"\n'
    "    support: supports\n"
    '    judged_by: "Ada Example"\n'
    "    judged_on: 2026-10-20\n"
)


def _judge(project: Path) -> Path:
    """The example's passages.yaml with its one passage judged, written as the person did."""
    path = _passages(project)
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace('    locator: "Abstract, Results"\n', _JUDGED), "utf-8")
    return path


def test_judging_a_passage_is_put_to_the_person(in_claude_code: Path, capsys) -> None:
    """Basile, 2026-10-20: an agent may draft a passage; only a person judges it."""
    path = _passages(in_claude_code)
    content = path.read_text(encoding="utf-8").replace(
        '    locator: "Abstract, Results"\n', _JUDGED.replace("Ada Example", "Bo Example")
    )
    result = run("guard-write", _writes(in_claude_code, file_path=str(path), content=content),
                 capsys)  # fmt: skip
    assert decision(result) == "ask"
    assert "Bo Example" in reason(result) and "supports its sentence" in reason(result)


@pytest.mark.parametrize(
    ("old", "new", "asked"),
    [
        # The words a standing judgement is of: the passage, the sentence, the work.
        ('"A signal was detected for the class as a whole"', '"A signal was detected"', True),
        ("drug\n      class as a whole", "drug\n      class in part", True),
        ("citekey: fictionalClassSignal2019", "citekey: fictionalHepaticCohort2021", True),
        # The judgement itself, or who made it, or when.
        ("support: supports", "support: partly", True),
        ("judged_on: 2026-10-20", "judged_on: 2026-10-21", True),
        # What the judgement is not of: where the passage stands, a note, a comment.
        ('locator: "Abstract, Results"', 'locator: "Abstract, Results section"', False),
        ("    judged_on: 2026-10-20\n", "    judged_on: 2026-10-20\n    note: checked twice\n",
         False),
        ("# For a sentence", "# Each passage: for a sentence", False),
    ],
)  # fmt: skip
def test_an_edit_under_a_standing_judgement_is_put_to_the_person(
    in_claude_code: Path, old: str, new: str, asked: bool, capsys
) -> None:
    path = _judge(in_claude_code)
    assert old in path.read_text(encoding="utf-8")
    payload = _writes(in_claude_code, "Edit", file_path=str(path), old_string=old, new_string=new)
    assert decision(run("guard-write", payload, capsys)) == ("ask" if asked else None)


def test_taking_a_judgement_away_is_put_to_the_person(in_claude_code: Path, capsys) -> None:
    """Round 1 of #374: only a judgement added or changed was asked about, so an agent could
    clear `passage-does-not-support` by deleting the person's judgement."""
    path = _judge(in_claude_code)
    judged = _JUDGED.replace('    locator: "Abstract, Results"\n', "")
    assert judged in path.read_text(encoding="utf-8")
    payload = _writes(in_claude_code, "Edit", file_path=str(path), old_string=judged,
                      new_string="")  # fmt: skip
    result = run("guard-write", payload, capsys)
    assert decision(result) == "ask"
    assert "Ada Example" in reason(result)


def test_a_patch_drafting_a_passage_beside_a_commented_judgement_is_not_put_to_anyone(
    project: Path, capsys
) -> None:
    """Round 1 of #374: the example shows the judgement's fields in a comment, and a patch to
    its file was refused in Codex as though a judgement were there."""
    assert '# judged_by: "A Person"' in _passages(project).read_text(encoding="utf-8")
    patch = patch_of(
        "*** Update File: literature/passages.yaml",
        "@@",
        '-    locator: "Abstract, Results"',
        '+    locator: "Abstract, Results section"',
    )
    assert run("guard-write", codex_edit(project, patch), capsys) is None


def test_drafting_a_passage_nobody_has_judged_is_the_agents_to_do(
    in_claude_code: Path, capsys
) -> None:
    path = str(_passages(in_claude_code))
    old, new = '"A signal was detected for the class as a whole"', '"A signal was detected"'
    payload = _writes(in_claude_code, "Edit", file_path=path, old_string=old, new_string=new)
    assert run("guard-write", payload, capsys) is None


def test_a_patch_to_a_file_that_holds_a_judgement_is_refused_in_codex(
    project: Path, capsys
) -> None:
    """A patch holds only the lines it changes, so which entry a line is of is not known: one
    to a file with a judgement is put to the person, and Codex cannot ask."""
    _judge(project)
    patch = patch_of(
        "*** Update File: literature/passages.yaml",
        "@@",
        '-    locator: "Abstract, Results"',
        '+    locator: "Abstract"',
    )
    result = run("guard-write", codex_edit(project, patch), capsys)
    assert decision(result) == "deny"
    assert "supports its sentence" in reason(result)


def test_a_file_named_passages_elsewhere_holds_no_judgement(in_claude_code: Path, capsys) -> None:
    other = in_claude_code / "notes" / "passages.yaml"
    other.parent.mkdir()
    payload = _writes(in_claude_code, file_path=str(other), content="judged_by: Bo\n")
    assert run("guard-write", payload, capsys) is None


#: literature/currency.yaml with one entry, its proposal answered by a person.
_CURRENCY = """schema: manuscript-guard/currency/1
entries:
- id: c1
  sentence: A disproportionality signal has been reported for the drug class.
  citekey: fictionalClassSignal2019
  marked_by: Bo Example
  decision:
    action: replace
    candidate: doi:10.5555/class.review.2023
    rules: [K1, K2, K3, D1]
    by: rules
    decided_on: 2026-11-02
  answer:
    status: refused
    by: Ada Example
    why: the review pools another population
    answered_on: 2026-11-03
"""


def _currency(project: Path) -> Path:
    path = project / "literature" / "currency.yaml"
    path.write_text(_CURRENCY, encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("old", "new", "asked"),
    [
        # A person's answer, who gave it, why, or the sentence and work it is of.
        ("status: refused", "status: accepted", True),
        ("by: Ada Example", "by: Bo Example", True),
        ("why: the review pools another population", "why: no reason", True),
        ("drug class.", "drug class as a whole.", True),
        # The rules' decision, rewritten by a person with their name and why.
        ("    by: rules\n", "    by: Ada Example\n    why: read it myself\n", True),
        # What no person said: who marked the claim, the question.
        ("marked_by: Bo Example", "marked_by: Cy Example", False),
        ("  marked_by: Bo Example\n", "  marked_by: Bo Example\n  question: does it harm?\n",
         False),
    ],
)  # fmt: skip
def test_an_edit_of_a_persons_answer_on_a_cited_work_is_put_to_them(
    in_claude_code: Path, old: str, new: str, asked: bool, capsys
) -> None:
    """The rules decide a currency entry from its readings; only a person overrules them or
    answers a proposed change, and the hook asks before an agent's edit changes either."""
    path = _currency(in_claude_code)
    payload = _writes(in_claude_code, "Edit", file_path=str(path), old_string=old, new_string=new)
    result = run("guard-write", payload, capsys)
    assert decision(result) == ("ask" if asked else None)
    if asked:
        assert "a person's decision on a cited work" in reason(result)


def test_taking_an_answer_on_a_cited_work_away_is_put_to_the_person(
    in_claude_code: Path, capsys
) -> None:
    path = _currency(in_claude_code)
    answer = _CURRENCY[_CURRENCY.index("  answer:"):]
    payload = _writes(in_claude_code, "Edit", file_path=str(path), old_string=answer,
                      new_string="")  # fmt: skip
    result = run("guard-write", payload, capsys)
    assert decision(result) == "ask"
    assert "Ada Example" in reason(result)


def test_an_answer_signed_by_the_rules_is_put_to_the_person(in_claude_code: Path, capsys) -> None:
    """Round 1 of #499: an answer `by: rules` was left out, as the rules' decision is, and an
    agent's edit adding one to an unanswered proposal was not asked about."""
    path = in_claude_code / "literature" / "currency.yaml"
    unanswered = _CURRENCY[:_CURRENCY.index("  answer:")]
    path.write_text(unanswered, encoding="utf-8")
    added = "  answer:\n    status: accepted\n    by: rules\n    answered_on: 2026-11-03\n"
    payload = _writes(in_claude_code, file_path=str(path), content=unanswered + added)
    assert decision(run("guard-write", payload, capsys)) == "ask"


@pytest.mark.parametrize(("answered", "asked"), [(True, "ask"), (False, None)])
def test_putting_an_entry_a_person_answered_on_another_sentence_is_put_to_them(
    in_claude_code: Path, answered: bool, asked: str | None, capsys
) -> None:
    """Round 1 of #499: `references --mark ... --id` moved a person's answer to another
    sentence, where an Edit doing the same is asked."""
    path = in_claude_code / "literature" / "currency.yaml"
    path.write_text(_CURRENCY if answered else _CURRENCY[:_CURRENCY.index("  answer:")],
                    encoding="utf-8")  # fmt: skip
    command = 'manuscript-guard references --mark "a signal" @fictionalClassSignal2019 --id c1'
    result = run("guard-submission", _shell(in_claude_code, command), capsys)
    assert decision(result) == asked
    if asked:
        assert "--id c1" in reason(result)


def _proposal_unanswered(project: Path) -> None:
    """The hook tests' currency.yaml with its proposal unanswered, and the work it proposes
    in references.bib as @classReview2023."""
    text = _CURRENCY[:_CURRENCY.index("  answer:")]
    (project / "literature" / "currency.yaml").write_text(text, encoding="utf-8")
    with (project / "literature" / "references.bib").open("a", encoding="utf-8") as bib:
        bib.write("\n@article{classReview2023,\n  title = {A review},\n"
                  "  author = {Fictional, Eve},\n  journal = {Imaginary Reviews},\n"
                  "  year = {2023},\n  doi = {10.5555/class.review.2023}\n}\n")


@pytest.mark.parametrize("by", ["key", "sentence"])
def test_moving_an_unanswered_proposal_onto_the_work_it_proposes_is_put_to_the_person(
    in_claude_code: Path, by: str, capsys
) -> None:
    """Basile, 2026-11-05: an entry whose proposed change nobody answered, put by `--mark
    --id` on a sentence citing the work proposed, counts as accepting it; an agent could
    clear `currency-change-unanswered`, which is a person's, by placing it on a near copy."""
    _proposal_unanswered(in_claude_code)
    if by == "key":
        command = ('manuscript-guard references --mark "a disproportionality signal" '
                   "@classReview2023 --id c1")  # fmt: skip
    else:
        main = in_claude_code / "manuscript" / "main.md"
        text = main.read_text(encoding="utf-8")
        old = "[@fictionalClassSignal2019]. The"
        assert old in text
        main.write_text(text.replace(old, "[@fictionalClassSignal2019; @classReview2023]. The",
                                     1), encoding="utf-8")  # fmt: skip
        command = ("manuscript-guard references --mark 'disproportionality signal has been "
                   "reported' @fictionalClassSignal2019 --id=c1")  # fmt: skip
    result = run("guard-submission", _shell(in_claude_code, command), capsys)
    assert decision(result) == "ask"
    assert "counts as accepting the change" in reason(result)


@pytest.mark.parametrize("case", ["no proposal", "no --id", "not the work proposed"])
def test_a_mark_that_accepts_no_proposal_is_the_agents_to_run(
    in_claude_code: Path, case: str, capsys
) -> None:
    _proposal_unanswered(in_claude_code)
    command = ('manuscript-guard references --mark "a disproportionality signal" '
               "@classReview2023 --id c1")  # fmt: skip
    if case == "no proposal":
        path = in_claude_code / "literature" / "currency.yaml"
        text = path.read_text(encoding="utf-8")
        old = "    action: replace\n    candidate: doi:10.5555/class.review.2023\n"
        assert old in text
        path.write_text(text.replace(old, "    action: keep\n")
                        .replace("[K1, K2, K3, D1]", "[K1, K2, K3, D3]"), encoding="utf-8")
    elif case == "no --id":
        command = command.removesuffix(" --id c1")
    else:
        command = ('manuscript-guard references --mark "disproportionality signal has been '
                   'reported" @fictionalClassSignal2019 --id c1')  # fmt: skip
    assert run("guard-submission", _shell(in_claude_code, command), capsys) is None


def test_moving_a_proposal_where_the_bibliography_is_missing_is_put_to_the_person(
    in_claude_code: Path, capsys
) -> None:
    _proposal_unanswered(in_claude_code)
    (in_claude_code / "literature" / "references.bib").unlink()
    command = ('manuscript-guard references --mark "a disproportionality signal" '
               "@fictionalClassSignal2019 --id c1")  # fmt: skip
    assert decision(run("guard-submission", _shell(in_claude_code, command), capsys)) == "ask"


def test_a_file_named_currency_elsewhere_holds_no_decision(in_claude_code: Path, capsys) -> None:
    other = in_claude_code / "notes" / "currency.yaml"
    other.parent.mkdir()
    payload = _writes(in_claude_code, file_path=str(other), content=_CURRENCY)
    assert run("guard-write", payload, capsys) is None


#: literature/topics.yaml with a topic the paper covers, one left out and one open.
_TOPICS = """schema: manuscript-guard/topics/1
topics:
- id: ppi
  name: Proton pump inhibitors
  terms: {en: [proton pump inhibitor]}
  from: [{plan: Question 1}]
  covered: {where: Results}
- id: lithium
  name: Lithium
  terms: {en: [lithium]}
  from: [{review: round-1/newcomer, finding: n4}]
  left_out:
    why: the paper is on acute injury, and lithium's is chronic
    by: Ada Example
    decided_on: 2026-12-02
- id: herbal
  name: Herbal remedies
  terms: {en: [herbal]}
  from: [{field: a textbook}]
"""
_LEAVES_HERBAL_OUT = (
    "  from: [{field: a textbook}]\n  left_out: {why: too few reports, by: Ada Example, "
    "decided_on: 2026-12-03}\n"
)


@pytest.mark.parametrize(
    ("old", "new", "asked"),
    [
        # A topic left out, why one was, who said so, and one taken back.
        ("  from: [{field: a textbook}]\n", _LEAVES_HERBAL_OUT, "Herbal remedies"),
        ("lithium's is chronic", "nobody asked", "Lithium"),
        ("by: Ada Example", "by: Bo Example", "Lithium"),
        (_TOPICS[_TOPICS.index("  left_out:"):_TOPICS.index("- id: herbal")], "", "Lithium"),
        # One off the list, whatever it ended in.
        (_TOPICS[_TOPICS.index("- id: herbal"):], "", "Herbal remedies"),
        # What an agent does: a topic's words, where the paper covers it, a new topic.
        ("terms: {en: [herbal]}", "terms: {en: [herbal, aristolochic acid]}", None),
        ("where: Results", "where: [Results, Discussion]", None),
        ("  from: [{field: a textbook}]\n", "  from: [{field: a textbook}]\n- id: media\n  name: "
         "Contrast media\n  terms: {en: [contrast]}\n  from: [{plan: Question 2}]\n", None),
    ],
)  # fmt: skip
def test_an_edit_that_leaves_a_topic_out_is_put_to_the_author(
    in_claude_code: Path, old: str, new: str, asked: str | None, capsys
) -> None:
    """What the paper leaves out is its authors' to decide: an agent answered a reviewer's
    finding "Noted; not edited", and the topic was gone."""
    path = in_claude_code / "literature" / "topics.yaml"
    path.write_text(_TOPICS, encoding="utf-8")
    payload = _writes(in_claude_code, "Edit", file_path=str(path), old_string=old, new_string=new)
    result = run("guard-write", payload, capsys)
    assert decision(result) == ("ask" if asked else None)
    if asked:
        assert asked in reason(result) and "its authors' to decide" in reason(result)


@pytest.mark.parametrize(
    ("lines", "refused"),
    [
        (["-    why: the paper is on acute injury, and lithium's is chronic", "+    why: no"],
         True),
        (["-    by: Ada Example", "+    by: Bo Example"], True),
        (["+  left_out: {why: too few reports, by: Bo Example, decided_on: 2026-12-03}"], True),
        (["-- id: herbal", "-  name: Herbal remedies"], True),
        # A reason over several lines, one of them rewritten.
        (["-      and the paper is on the acute kind", "+      and nobody asked"], True),
        (["-  terms: {en: [herbal]}", "+  terms: {en: [herbal, aristolochic acid]}"], False),
        (["+- id: media", "+  name: Contrast media", "+  terms: {en: [contrast]}",
          "+  from: [{plan: Question 2}]"], False),
        # An ending of another kind has a `why` too (round 1 of #1212), in either style, put
        # where Codex puts it: at the end, or under the lines the patch finds.
        (["+  nothing_found:", "+    searches:",
          "+      - {source: PubMed, query: herbal, searched_on: 2026-11-02, records: 4}",
          "+    why: all four are on poisoning"], False),
        (["   terms: {en: [herbal]}", "-  from: [{field: a textbook}]",
          "+  from: [{field: a textbook}]", "+  nothing_found: {searches: [{source: PubMed, query: "
          "herbal, searched_on: 2026-11-02}], why: all on poisoning}"], False),
        (["-  covered: {where: Results}", "+  nothing_found:",
          "+    searches: [{source: PubMed, query: PPI, searched_on: 2026-11-02}]",
          "+    why: none on people"], False),
        # A topic written again as it was, one put in another place, and a comment on a reason.
        (["-- id: herbal", "-  name: Herbal remedies", "+- id: herbal", "+  name: Herbal medicine"],
         False),
        ([" - id: lithium", "+  # why: and by: are the authors'"], False),
        (["-    decided_on: 2026-12-02", "+    decided_on: 2026-12-04"], True),
        (["   terms: {en: [herbal]}", "   from: [{field: a textbook}]", "+  left_out:",
          "+    why: too few", "+    by: Bo Example", "+    decided_on: 2026-12-03"], True),
        # A patch that finds no such line is Codex's to refuse; what it says is read by its lines.
        (["-    why: another reason than the list's", "+    why: no"], True),
    ],
)  # fmt: skip
def test_a_patch_that_leaves_a_topic_out_is_refused_in_codex(
    project: Path, lines: list[str], refused: bool, capsys
) -> None:
    """Codex cannot ask, so a patch is refused where it changes a decision, and not for adding a
    topic, or another's ending, to a list that has one."""
    path = project / "literature" / "topics.yaml"
    folded = "    why: >-\n      Its injury is chronic,\n      and the paper is on the acute kind\n"
    path.write_text(_TOPICS.replace(
        "    why: the paper is on acute injury, and lithium's is chronic\n", folded)
        if "acute kind" in lines[0] else _TOPICS, encoding="utf-8")  # fmt: skip
    patch = patch_of("*** Update File: literature/topics.yaml", "@@", *lines)
    result = run("guard-write", codex_edit(project, patch), capsys)
    assert decision(result) == ("deny" if refused else None)


def test_a_list_codex_moves_or_writes_anew_is_read_for_the_topics_it_loses(
    project: Path, capsys
) -> None:
    """Moved out of `literature/`, the list is gone and every topic with it; a first list, whose
    topics end in searches, leaves nothing out."""
    path = project / "literature" / "topics.yaml"
    ended = _TOPICS[:_TOPICS.index("- id: lithium")] + (
        "- id: herbal\n  name: Herbal remedies\n  terms: {en: [herbal]}\n  from: [{field: a "
        "textbook}]\n  nothing_found:\n    searches: [{source: PubMed, query: herbal, "
        "searched_on: 2026-11-02}]\n    why: all on poisoning\n"
    )
    added = [f"+{line}" for line in ended.splitlines()]
    new = patch_of("*** Add File: literature/topics.yaml", *added)
    assert run("guard-write", codex_edit(project, new), capsys) is None
    added = [f"+{line}" for line in _TOPICS.splitlines()]
    new = patch_of("*** Add File: literature/topics.yaml", *added)
    assert "Lithium" in reason(run("guard-write", codex_edit(project, new), capsys))
    path.write_text(ended, encoding="utf-8")
    moved = patch_of("*** Update File: literature/topics.yaml", "*** Move to: notes/topics.yaml",
                     "@@", " - id: ppi")  # fmt: skip
    assert "Herbal remedies" in reason(run("guard-write", codex_edit(project, moved), capsys))


def test_a_codex_patch_that_deletes_the_list_of_topics_is_not_seen(project: Path, capsys) -> None:
    """Known gaps: the hook reads the files a patch writes, and a deleted one is none of them."""
    (project / "literature" / "topics.yaml").write_text(_TOPICS, encoding="utf-8")
    gone = patch_of("*** Delete File: literature/topics.yaml")
    assert run("guard-write", codex_edit(project, gone), capsys) is None


def test_a_list_of_topics_written_whole_is_asked_about_where_it_leaves_one_out(
    in_claude_code: Path, capsys
) -> None:
    path = in_claude_code / "literature" / "topics.yaml"
    whole = _writes(in_claude_code, file_path=str(path), content=_TOPICS)
    assert "Lithium" in reason(run("guard-write", whole, capsys))
    none_left_out = _TOPICS[:_TOPICS.index("- id: lithium")]
    written = _writes(in_claude_code, file_path=str(path), content=none_left_out)
    assert run("guard-write", written, capsys) is None
    # A text YAML cannot read cannot be told from one that leaves a topic out.
    path.write_text(_TOPICS, encoding="utf-8")
    broken = _writes(in_claude_code, file_path=str(path), content=_TOPICS + "  from: [\n")
    assert decision(run("guard-write", broken, capsys)) == "ask"
    other = in_claude_code / "notes" / "topics.yaml"
    other.parent.mkdir(exist_ok=True)
    elsewhere = _writes(in_claude_code, file_path=str(other), content=_TOPICS)
    assert run("guard-write", elsewhere, capsys) is None


@pytest.mark.parametrize(
    "command",
    [
        'manuscript-guard references --refuse c1 --why "another population" --as "Ada Example"',
        "cd paper && mguard references . --refuse=c1 --why x --as Ada",
    ],
)
def test_a_refusal_of_a_proposed_citation_by_an_agent_is_put_to_the_person(
    in_claude_code: Path, command: str, capsys
) -> None:
    result = run("guard-submission", _shell(in_claude_code, command), capsys)
    assert decision(result) == "ask"
    assert "references --refuse" in reason(result)
    for other in ("manuscript-guard references --explain c1",
                  'manuscript-guard references --mark "a signal" @key'):  # fmt: skip
        assert run("guard-submission", _shell(in_claude_code, other), capsys) is None, other


@pytest.mark.parametrize(
    "command",
    [
        'manuscript-guard review --answer r1 --in review/round-1/a.yaml --leave "x" --as Ada',
        "cd paper && mguard review . --leave=x --as=Ada --answer=r1 --in=review/round-1/a.yaml",
        "python -m manuscript_guard review \\\n  --answer r1 --leave x --as Ada --in a.yaml",
    ],
)
def test_a_finding_left_by_an_agent_is_put_to_the_author(
    in_claude_code: Path, command: str, capsys
) -> None:
    """It says, under an author's name, that they decided it. What was done, and an answer taken
    back, name nobody."""
    result = run("guard-submission", _shell(in_claude_code, command), capsys)
    assert decision(result) == "ask"
    assert "review --answer ... --leave" in reason(result)
    for other in ('manuscript-guard review --answer r1 --in a.yaml --done "x"',
                  "manuscript-guard review --answer r1 --in a.yaml --take-back",
                  "manuscript-guard review --json; echo --leave"):  # fmt: skip
        assert run("guard-submission", _shell(in_claude_code, other), capsys) is None, other


@pytest.mark.parametrize(
    "command",
    [
        'manuscript-guard references --assess c1 --reply 1 --says refuses --quote "x" --as A',
        "cd paper && mguard references . --says=refuses --assess=c1 --reply 1 --quote x --as A",
        "manuscript-guard references --assess c1 --reply 1 --says 'refuses' --quote x --as A",
    ],
)
def test_an_assessment_that_a_reply_refuses_is_put_to_the_person(
    in_claude_code: Path, command: str, capsys
) -> None:
    """A reply in Word read as a refusal becomes the replier's answer to a proposed change
    (`references --assess ... --says refuses`): the hook asks, as before `--refuse`."""
    result = run("guard-submission", _shell(in_claude_code, command), capsys)
    assert decision(result) == "ask"
    assert "--says refuses" in reason(result)
    for other in ("manuscript-guard references --assess c1 --reply 1 --says agrees --quote x "
                  "--as A", "manuscript-guard references --assess c1 --reply 1 --says other "
                  "--quote refuses --as A"):  # fmt: skip
        assert run("guard-submission", _shell(in_claude_code, other), capsys) is None, other


@pytest.mark.parametrize(
    "command",
    [
        'manuscript-guard references --search c1 --terms "drug class hepatic injury" --as Ada',
        "manuscript-guard references --replay c1",
        'manuscript-guard search "drug class hepatic injury"',
        "manuscript-guard lookup",
    ],
)
def test_a_recorded_search_runs_as_search_and_lookup_do(in_claude_code: Path, command: str,
                                                       capsys) -> None:  # fmt: skip
    """`references --search` and `--replay` send the terms and identifiers, as `search` and
    `lookup` do, and are let through as they are: nothing of the manuscript goes."""
    assert run("guard-submission", _shell(in_claude_code, command), capsys) is None


def test_a_file_named_attested_elsewhere_is_no_attestation(in_claude_code: Path, capsys) -> None:
    other = in_claude_code / "notes" / "attested.yaml"
    other.parent.mkdir()
    payload = _writes(in_claude_code, file_path=str(other), content="attested_by: Bo\n")
    assert run("guard-write", payload, capsys) is None


# ---------------------------------------------------------------- session start


def test_session_start_reports_the_stage_and_the_count(project: Path, capsys) -> None:
    text = context(run("session-start", {"cwd": str(project)}, capsys))
    assert "stage 'drafting'" in text
    assert "0 failing" in text


def test_the_status_line_says_what_next_puts_first_from_one_run_of_the_gates(
    project: Path, monkeypatch, capsys
) -> None:
    """The line ends with the title of `next`'s first action, decided on the report the line
    already has. A gate run is a gate called: one, however the decision reads the project."""
    from manuscript_guard import running
    from manuscript_guard.guide import decide, inspect

    runs: list[Path] = []
    gate = running.check_freshness

    def counted(*args, **kwargs):
        runs.append(args[0].root)
        return gate(*args, **kwargs)

    monkeypatch.setattr(running, "check_freshness", counted)
    monkeypatch.delenv("CLAUDE_PLUGIN_ROOT", raising=False)  # no notice after the line
    text = context(run("session-start", {"cwd": str(project)}, capsys))
    assert len(runs) == 1, runs
    monkeypatch.setattr(running, "check_freshness", gate)
    first = decide(inspect(project, cwd=project))[0].title
    assert text.endswith(f"Next: {first} (`manuscript-guard next`)."), text
    assert "0 failing" in text, "the counts come first, as they did"


def test_at_submission_the_panel_comes_first_until_a_round_is_read(
    project: Path, monkeypatch, capsys
) -> None:
    """In the example made clean at submission, the status line names the review panel
    while no round has been read, and the submission pack once one has: it named the panel
    at every session start, after the last round as before the first (F16 of the Known-gaps
    triage)."""
    import dataclasses

    from manuscript_guard import running

    paper = project / "paper.yaml"
    text = paper.read_text(encoding="utf-8")

    def declared(stage: str) -> None:
        paper.write_text(text.replace(
            "schema: manuscript-guard/paper/1\n",
            f"schema: manuscript-guard/paper/1\nstage: {stage}\nstudy_type: disproportionality\n",
            1), encoding="utf-8")  # fmt: skip

    declared("submission")
    report = running.run_all(project)[0]
    assert not [f for f in report.findings if f.gate == "G11" and f.severity == "fail"]
    gate = running.gate_run

    def clean(*args, **kwargs):
        """The gate run with nothing found: the paper as clean as the line can be told."""
        found, read, stage, _deferred, namespace = gate(*args, **kwargs)
        return dataclasses.replace(found, findings=()), read, stage, {}, namespace

    monkeypatch.setattr(running, "gate_run", clean)
    monkeypatch.delenv("CLAUDE_PLUGIN_ROOT", raising=False)  # no notice after the line
    panel = "Next: Have the review panel read the paper (`manuscript-guard next`)."
    pack = "Next: Assemble the submission pack (`manuscript-guard next`)."
    for read in (True, False):  # after the last round, then with no round at all
        if not read:
            shutil.rmtree(project / "review")
        for source in ("startup", "resume"):
            said = context(run("session-start", {"cwd": str(project), "source": source}, capsys))
            assert "stage 'submission'" in said and "0 failing, 0 warning(s)." in said, said
            assert said.endswith(pack if read else panel), said
    # The other side: a stage before submission, where moving on comes first.
    declared("internal-review")
    said = context(run("session-start", {"cwd": str(project)}, capsys))
    assert said.endswith("Next: Move on to submission (`manuscript-guard next`)."), said


def test_a_decision_that_fails_costs_the_next_part_and_not_the_line(
    project: Path, monkeypatch, capsys
) -> None:
    import manuscript_guard.guide as guide

    def broken(state):
        raise RuntimeError("a fault of the tool's own")

    monkeypatch.setattr(guide, "decide", broken)
    monkeypatch.setattr(guide.rules, "decide", broken)
    text = context(run("session-start", {"cwd": str(project)}, capsys))
    assert "stage 'drafting'" in text and "0 failing" in text
    assert "Next:" not in text


def test_the_status_line_does_not_classify_the_numbers_again(
    project: Path, monkeypatch, capsys
) -> None:
    """Round 1 of #466: with a number bound to nothing, the usual state while drafting, the
    line asked each unbound number which published value it reads as, a second
    classification of every number, at every session start. It is asked only where the first
    action is a number's source; here a choice comes before it."""
    import manuscript_guard.binding as binding

    add(project / "manuscript" / "main.md", "\nThe mean was 3.84.\n")
    asked: list[int] = []
    unbound = binding.unbound

    def counted(*args, **kwargs):
        asked.append(1)
        return unbound(*args, **kwargs)

    monkeypatch.setattr(binding, "unbound", counted)
    text = context(run("session-start", {"cwd": str(project)}, capsys))
    assert "1 failing" in text and "Next: Name the study design" in text, text
    assert asked == []


@pytest.fixture
def slow_decision(project: Path, monkeypatch):
    """Gates that answer at once with the project's real report, a decision that does not
    finish until the test lets it, and a limit of two seconds."""
    import manuscript_guard.guide as guide
    from manuscript_guard import running

    ran = running.gate_run(project)
    finish = threading.Event()

    def wait(*_args, **_kwargs):
        finish.wait(60)
        return []

    monkeypatch.setattr(running, "gate_run", lambda *_a, **_k: ran)
    monkeypatch.setattr(guide, "decide", wait)
    monkeypatch.setattr(guide.rules, "decide", wait)
    monkeypatch.setattr(hooks, "CHECK_LIMIT", 2.0)
    monkeypatch.setattr(hooks_base, "_LEFT_RUNNING", [])
    yield
    finish.set()
    for worker in hooks_base._LEFT_RUNNING:
        worker.join(60)


@pytest.mark.usefixtures("slow_decision")
def test_a_decision_that_does_not_finish_in_time_costs_the_next_part_only(
    project: Path, capsys
) -> None:
    """Round 1 of #466: the decision ran inside the gates' limit, and one that did not finish
    lost the whole line, the counts the gates had already given with it."""
    text = context(run("session-start", {"cwd": str(project)}, capsys))
    assert "stage 'drafting'" in text and "0 failing" in text, text
    assert "did not finish" not in text and "Next:" not in text
    assert hooks_base._LEFT_RUNNING, "the decision is left running, and the process ends without it"


def test_session_start_names_what_becomes_due_next(tmp_path: Path, capsys) -> None:
    from manuscript_guard.scaffold import init_project

    root = tmp_path / "fresh"
    init_project(root, title="Something new")
    (root / "paper.yaml").write_text(
        (root / "paper.yaml").read_text(encoding="utf-8") + "stage: design\n", encoding="utf-8"
    )
    text = context(run("session-start", {"cwd": str(root)}, capsys))
    assert "become due at 'drafting'" in text


# ---------------------------------------------------------------- the stop
#
# At the end of a turn that changed what the gates read, the person is shown the session
# start's line. The events are shaped as Claude Code 2.1.303 sent them on 2026-10-20, under
# `claude -p` with a hook that wrote down what it was given.


def started(cwd: Path, session: str = "session-1", source: str = "startup") -> dict:
    return {"session_id": session, "cwd": str(cwd), "hook_event_name": "SessionStart",
            "source": source}


def stopped(cwd: Path, session: str = "session-1") -> dict:
    return {
        "session_id": session,
        "transcript_path": str(cwd.parent / f"{session}.jsonl"),
        "cwd": str(cwd),
        "prompt_id": "prompt-1",
        "permission_mode": "default",
        "effort": {"level": "medium"},
        "hook_event_name": "Stop",
        "stop_hook_active": False,
        "last_assistant_message": "Done: the Results now give the odds ratio.",
        "background_tasks": [],
        "session_crons": [],
    }


def add(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as file:
        file.write(text)


@pytest.fixture
def status(monkeypatch) -> list[Path]:
    """The gates stood in for by a line that says where it was asked, so that a test of what
    the stop notices does not wait for them."""
    asked: list[Path] = []

    def line(root: Path) -> str:
        asked.append(root)
        return "STATUS"

    monkeypatch.setattr(hooks, "_status_of", line)
    return asked


def test_a_turn_that_changed_the_manuscript_ends_with_the_status_line(
    project: Path, monkeypatch
) -> None:
    monkeypatch.delenv("CLAUDE_PLUGIN_ROOT", raising=False)
    assert "drafting" in context(run_installed("session-start", as_sent(started(project)), {}))
    add(project / "manuscript" / "main.md", "\nIt was 3.84.\n")

    result = run_installed("stop", as_sent(stopped(project)), {})
    assert result is not None
    assert set(result) == {"systemMessage"}, "shown to the person, and nothing else asked"
    assert "stage 'drafting'" in result["systemMessage"]
    assert "1 failing" in result["systemMessage"]
    # The line a session started now would give, word for word.
    now = run_installed("session-start", as_sent(started(project, "session-2")), {})
    assert result["systemMessage"] == context(now)


def test_a_turn_that_changed_nothing_says_nothing_and_runs_no_gate(
    project: Path, status: list[Path], capsys
) -> None:
    run("session-start", started(project), capsys)
    status.clear()
    assert run("stop", stopped(project), capsys) is None
    # Saved again with the same bytes, later, as an editor saves a file nobody changed.
    main = project / "manuscript" / "main.md"
    main.write_bytes(main.read_bytes())
    os.utime(main, ns=(main.stat().st_atime_ns, main.stat().st_mtime_ns + 5_000_000_000))
    assert run("stop", stopped(project), capsys) is None
    assert status == [], "the gates are run only for a turn that changed something"


#: What a turn may do in a project, and whether the stop then gives the line.
TURNS = {
    "manuscript edited": (lambda p: add(p / "manuscript" / "main.md", "\nMore.\n"), True),
    "manuscript added": (lambda p: add(p / "manuscript" / "supplementary" / "S2.md", "x"), True),
    "manuscript removed": (
        lambda p: (p / "manuscript" / "supplementary" / "S1_code_lists.md").unlink(),
        True,
    ),
    "analysis edited": (lambda p: add(p / "analysis" / "01_disproportionality.py", "#\n"), True),
    "results written": (lambda p: add(p / "results" / "02_other.json", "{}"), True),
    "figure redrawn": (lambda p: add(p / "figures" / "forest.svg", "<!-- -->"), True),
    "ledger edited": (lambda p: add(p / "literature" / "ledger.yaml", "\n# read\n"), True),
    "source stored": (lambda p: add(p / "literature" / "sources" / "new.pdf", "%PDF"), True),
    "paper.yaml edited": (lambda p: add(p / "paper.yaml", "\n# a note\n"), True),
    "authors.yaml edited": (lambda p: add(p / "authors.yaml", "\n# a note\n"), True),
    "build written": (lambda p: add(p / "build" / "manuscript.docx", "x"), False),
    "review recorded": (lambda p: add(p / "review" / "round-9" / "x.yaml", "x: 1\n"), False),
    "editor's lock file": (lambda p: add(p / "manuscript" / ".~lock.main.md#", "x"), False),
    "Python's cache": (lambda p: add(p / "analysis" / "__pycache__" / "a.pyc", "x"), False),
    # What an editor or the system leaves beside a file, and no gate reads: Word's owner
    # file while the .docx is open, Emacs's auto-save and backup, and Windows' folder files.
    "Word's owner file": (lambda p: add(p / "manuscript" / "~$main.docx", "x"), False),
    "Emacs's auto-save": (lambda p: add(p / "manuscript" / "#main.md#", "x"), False),
    "an editor's backup": (lambda p: add(p / "manuscript" / "main.md~", "x"), False),
    "Windows' thumbnails": (lambda p: add(p / "figures" / "Thumbs.db", "x"), False),
    "Windows' folder settings": (lambda p: add(p / "results" / "desktop.ini", "x"), False),
    "a compiled file outside the cache": (lambda p: add(p / "analysis" / "a.pyc", "x"), False),
    # And what only looks like one: a name with a `#` or a `~` inside it is the author's.
    "a file named with a hash": (lambda p: add(p / "manuscript" / "#1 notes.md", "x"), True),
    "a file named with a tilde": (lambda p: add(p / "results" / "a~b.json", "{}"), True),
}


def test_the_stop_passes_over_every_name_a_package_leaves_out() -> None:
    """What the reproducibility package leaves out as no one's work, the stop passes over
    too, so that the two lists cannot part."""
    from manuscript_guard.deposit.plan import JUNK_DIRECTORIES, JUNK_FILES, JUNK_SUFFIXES

    for name in (*JUNK_DIRECTORIES, *JUNK_FILES, *(f"a{suffix}" for suffix in JUNK_SUFFIXES)):
        assert hooks._not_the_projects(name), name


@pytest.mark.parametrize("turn", list(TURNS))
def test_the_stop_gives_the_line_for_a_change_to_what_it_watches(
    turn: str, project: Path, status: list[Path], capsys
) -> None:
    change, shown = TURNS[turn]
    run("session-start", started(project), capsys)
    change(project)
    expected = {"systemMessage": "STATUS"} if shown else None
    assert run("stop", stopped(project), capsys) == expected
    assert run("stop", stopped(project), capsys) is None, "said once, for the turn that did it"


def test_a_folder_moved_by_paths_is_watched_where_it_now_is(
    project: Path, status: list[Path], capsys
) -> None:
    """Where `paths:` puts a folder is read again once paper.yaml has changed: the stop keeps
    the folders it last read, for as long as paper.yaml is as it was."""
    run("session-start", started(project), capsys)
    add(project / "paper.yaml", "\npaths:\n  results: output\n")
    assert run("stop", stopped(project), capsys) == {"systemMessage": "STATUS"}

    add(project / "output" / "01_disproportionality.json", "{}")
    assert run("stop", stopped(project), capsys) == {"systemMessage": "STATUS"}
    add(project / "results" / "old.json", "{}")
    assert run("stop", stopped(project), capsys) is None, "results/ is no longer the results"


def test_outside_a_project_the_stop_says_nothing_and_notes_nothing(
    tmp_path: Path, temporary_files: Path, capsys
) -> None:
    folder = tmp_path / "elsewhere"
    add(folder / "notes.md", "It was 3.84.\n")
    run("session-start", started(folder), capsys)
    add(folder / "notes.md", "And 4.2.\n")
    assert run("stop", stopped(folder), capsys) is None
    assert not (temporary_files / "manuscript-guard").exists()


def test_with_nothing_noted_the_first_stop_notes_and_the_next_compares(
    project: Path, status: list[Path], capsys
) -> None:
    """A session whose start was cut off, or was sent from a folder with no project, has
    nothing to compare with: its first stop says nothing. One with no id never compares."""
    main = project / "manuscript" / "main.md"
    add(main, "\nMore.\n")
    assert run("stop", stopped(project), capsys) is None
    add(main, "\nMore.\n")
    assert run("stop", stopped(project), capsys) == {"systemMessage": "STATUS"}

    nameless = {key: value for key, value in stopped(project).items() if key != "session_id"}
    add(main, "\nMore.\n")
    assert run("stop", nameless, capsys) is None


def test_a_session_compacted_or_resumed_keeps_the_note_its_turn_began_with(
    project: Path, status: list[Path], capsys
) -> None:
    """Compaction starts the session again in the middle of a turn, under the same id."""
    run("session-start", started(project), capsys)
    add(project / "manuscript" / "main.md", "\nMore.\n")
    run("session-start", started(project, source="compact"), capsys)
    assert run("stop", stopped(project), capsys) == {"systemMessage": "STATUS"}


def test_two_sessions_in_one_project_are_noted_apart(
    project: Path, status: list[Path], capsys
) -> None:
    run("session-start", started(project, "first"), capsys)
    run("session-start", started(project, "second"), capsys)
    add(project / "manuscript" / "main.md", "\nMore.\n")
    assert run("stop", stopped(project, "first"), capsys) == {"systemMessage": "STATUS"}
    assert run("stop", stopped(project, "second"), capsys) == {"systemMessage": "STATUS"}


#: What Claude Code 2.1.303 gave a hook on 2026-10-20, and whether anyone reads it: `claude -p`
#: started on its own, then from inside a desktop session, whose entry point it keeps; the
#: desktop app; and a tool that sets neither.
SESSIONS = {
    "claude -p": ({"CLAUDE_CODE_ENTRYPOINT": "sdk-cli", "CLAUDE_CODE_SESSION_ATTENDED": "0"},
                  False),
    "claude -p in a session": (
        {"CLAUDE_CODE_ENTRYPOINT": "claude-desktop", "CLAUDE_CODE_SESSION_ATTENDED": "0"},
        False,
    ),
    "desktop": ({"CLAUDE_CODE_ENTRYPOINT": "claude-desktop", "CLAUDE_CODE_SESSION_ATTENDED": "1"},
                True),
    "neither": ({}, True),
}


@pytest.mark.parametrize("session", list(SESSIONS))
def test_under_claude_p_the_stop_does_nothing(
    session: str, project: Path, status: list[Path], temporary_files: Path, monkeypatch, capsys
) -> None:
    """Under `claude -p` nobody reads what a hook shows, and the end of a scripted run is not
    held up for it."""
    variables, read = SESSIONS[session]
    for name, value in variables.items():
        monkeypatch.setenv(name, value)
    run("session-start", started(project), capsys)
    add(project / "manuscript" / "main.md", "\nMore.\n")
    assert run("stop", stopped(project), capsys) == ({"systemMessage": "STATUS"} if read else None)
    assert (temporary_files / "manuscript-guard").exists() is read, "nothing noted either"


def test_codex_is_answered_with_the_one_field_it_reads(
    project: Path, status: list[Path], capsys
) -> None:
    """Codex refuses a stop hook's answer that holds a field it does not know
    (`StopCommandOutputWire`, codex-rs/hooks/src/schema.rs, read 2026-10-20), and shows
    `systemMessage` as a warning. Its event, from events/stop.rs."""
    codex = {
        "session_id": "019a-test",
        "turn_id": "turn-1",
        "transcript_path": None,
        "cwd": str(project),
        "hook_event_name": "Stop",
        "model": "gpt-test",
        "permission_mode": "default",
        "stop_hook_active": False,
        "last_assistant_message": None,
    }
    run("session-start", {**codex, "hook_event_name": "SessionStart", "source": "startup"}, capsys)
    add(project / "results" / "02_other.json", "{}")
    assert run("stop", codex, capsys) == {"systemMessage": "STATUS"}


@pytest.fixture
def held(project: Path):
    """A manuscript file no other handle can read while it is held: locked on Windows, and
    elsewhere readable by nobody. Skipped where it is still read, as by root."""
    path = project / "manuscript" / "main.md"
    size, mode = path.stat().st_size, path.stat().st_mode
    if os.name == "nt":
        import msvcrt

        with path.open("r+b") as file:
            msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, size)
            try:
                if hooks._digest(path) is not None:
                    pytest.skip("the file can still be read here")
                yield path
            finally:
                file.seek(0)
                msvcrt.locking(file.fileno(), msvcrt.LK_UNLCK, size)
        return
    path.chmod(0)
    try:
        if hooks._digest(path) is not None:
            pytest.skip("the file can still be read here")
        yield path
    finally:
        path.chmod(mode)


def test_a_file_that_cannot_be_read_is_compared_by_its_size_and_time(
    project: Path, held: Path, status: list[Path], capsys
) -> None:
    """Never a traceback: the file is noted without its digest, and a turn that writes it
    is still seen, by its time."""
    hooks.session_start(started(project))
    capsys.readouterr()
    assert hooks.stop(stopped(project)) == 0
    assert capsys.readouterr().out == "", "nothing changed"
    os.utime(held, ns=(held.stat().st_atime_ns, held.stat().st_mtime_ns + 5_000_000_000))
    assert hooks.stop(stopped(project)) == 0
    assert json.loads(capsys.readouterr().out) == {"systemMessage": "STATUS"}


@pytest.mark.parametrize(
    "note",
    [b"", b"\xff\xfe\x00", b"[]", b'{"files": {"a": [1]}}', b'{"files": {}, "folders": 3}',
     b"[" * 100_000],
    ids=["empty", "not UTF-8", "a list", "an entry cut short", "folders a number", "deep"],
)
def test_a_note_that_cannot_be_used_is_noted_again(
    project: Path, note: bytes, temporary_files: Path, status: list[Path], capsys
) -> None:
    """Read by a hook started as the tool starts it: nothing on standard error, and the stop
    after the next turn compares with the note made in place of the broken one."""
    hooks._note_the_files(started(project))
    (noted,) = (temporary_files / "manuscript-guard" / "turns").glob("*.json")
    noted.write_bytes(note)
    add(project / "manuscript" / "main.md", "\nIt was 3.84.\n")
    assert run_installed("stop", as_sent(stopped(project)), {}) is None
    add(project / "manuscript" / "main.md", "\nIt was 4.2.\n")
    assert run("stop", stopped(project), capsys) == {"systemMessage": "STATUS"}


# The limit. The agent tool cuts a hook off at the timeout hooks.json gives it, and drops what
# it would have said: a check slower than that told the author nothing, not even that nothing
# had been checked.


def test_the_limit_leaves_the_hook_time_to_say_so_before_the_tool_cuts_it_off() -> None:
    config = json.loads(
        (Path(__file__).resolve().parent.parent / "plugin" / "hooks" / "hooks.json").read_text(
            encoding="utf-8"
        )
    )
    timeouts = {
        hook["command"].split()[-1]: hook["timeout"]
        for groups in config["hooks"].values()
        for group in groups
        for hook in group["hooks"]
    }
    for handler in ("session-start", "stop"):
        assert timeouts[handler] >= hooks.CHECK_LIMIT + 10, handler


@pytest.fixture
def slow_gates(monkeypatch):
    """Gates that do not finish until the test lets them, and a limit of a twentieth of a
    second."""
    finish = threading.Event()

    def wait(root: Path) -> str:
        finish.wait(60)
        return "STATUS"

    monkeypatch.setattr(hooks, "_status_of", wait)
    monkeypatch.setattr(hooks, "CHECK_LIMIT", 0.05)
    monkeypatch.setattr(hooks_base, "_LEFT_RUNNING", [])
    yield
    finish.set()
    for worker in hooks_base._LEFT_RUNNING:
        worker.join(60)


@pytest.mark.usefixtures("slow_gates")
def test_a_check_that_does_not_finish_in_time_is_said_not_to_have(
    project: Path, capsys
) -> None:
    said = context(run("session-start", started(project), capsys))
    assert f"the check of {project.name} did not finish in 0.05 s" in said
    assert "`manuscript-guard check`" in said

    add(project / "manuscript" / "main.md", "\nMore.\n")
    result = run("stop", stopped(project), capsys)
    assert result is not None and set(result) == {"systemMessage"}
    assert f"the check of {project.name} did not finish" in result["systemMessage"]
    assert len(hooks_base._LEFT_RUNNING) == 2, "left running, and not waited for"


@pytest.mark.parametrize("build", ["build", "out"])
@pytest.mark.usefixtures("slow_gates")
def test_a_check_that_does_not_finish_gives_where_the_last_that_did_left_the_project(
    project: Path, capsys, monkeypatch, build: str
) -> None:
    """athlete-leakage-study A9: its check took 94 s against the hook's 45, and the session
    started with no more than that the check did not finish. The last check that finished is
    kept in the build folder paper.yaml names, and the hook gives it with its time."""
    from manuscript_guard import running
    from manuscript_guard.cli import main

    monkeypatch.delenv("CI", raising=False)
    if build != "build":
        add(project / "paper.yaml", f"\npaths:\n  build: {build}\n")
    report, _project, stage, *_rest = running.gate_run(project, cached=True)
    # What a run of the gates finds is kept by `check`, which says it, not by the gates.
    assert not (project / build / ".cache" / "last-check.json").exists()
    main(["check", str(project)])
    capsys.readouterr()
    assert (project / build / ".cache" / "last-check.json").is_file()

    said = context(run("session-start", started(project), capsys))
    assert "so where it stands now is not known." in said
    assert (f"had it at stage '{stage}': {len(report.failures)} failing, "
            f"{len(report.warnings)} warning(s). Run `manuscript-guard check`.") in said
    assert re.search(r"The last check that finished, at \d\d:\d\d on \d{4}-\d\d-\d\d,", said)


def test_the_status_line_keeps_where_it_left_the_project(
    project: Path, capsys, monkeypatch
) -> None:
    """The hooks' own line, when its check finishes in time, is the last check that did."""
    from manuscript_guard import last_check

    monkeypatch.delenv("CI", raising=False)
    said = context(run("session-start", started(project), capsys))
    kept = last_check.read(project)
    assert kept is not None, said
    assert (f"at stage '{kept.stage}'" in said
            and f"{kept.failing} failing, {kept.warnings} warning(s)." in said), said


@pytest.mark.usefixtures("slow_gates")
def test_no_last_check_is_kept_in_ci_nor_given_where_it_does_not_read(
    project: Path, capsys, monkeypatch
) -> None:
    from manuscript_guard import last_check
    from manuscript_guard.cli import main

    kept = project / "build" / last_check.PLACE
    monkeypatch.setenv("CI", "true")
    main(["check", str(project)])
    capsys.readouterr()
    assert not kept.exists()

    sound = {"schema": last_check.SCHEMA, "stage": "drafting", "failing": 2, "warnings": 0,
             "finished": "2026-12-11T05:00:00+00:00"}  # fmt: skip
    kept.parent.mkdir(parents=True, exist_ok=True)
    kept.write_text(json.dumps(sound), encoding="utf-8")
    said = context(run("session-start", started(project), capsys))
    assert "had it at stage 'drafting': 2 failing, 0 warning(s)." in said
    for broken in ({"failing": True}, {"warnings": -1}, {"stage": "done"}, {"stage": ["x"]},
                   {"finished": "2026-12-11T05:00:00"}, {"finished": "yesterday"},
                   {"schema": "manuscript-guard/last-check/0"}):
        kept.write_text(json.dumps({**sound, **broken}), encoding="utf-8")
        said = context(run("session-start", started(project), capsys))
        assert "did not finish" in said and "The last check" not in said, broken
    kept.write_text("{", encoding="utf-8")
    assert "The last check" not in context(run("session-start", started(project), capsys))


def test_the_process_ends_without_waiting_for_the_gates_it_gave_up_on(
    project: Path, tmp_path: Path
) -> None:
    """Started as the tool starts it, with gates that would take ten minutes: the hook answers
    and its process ends, and nothing is said on standard error.

    The gates are replaced where the status line calls them, `running.gate_run`, and the hook's
    answer waits until the replacement has begun. They were replaced in `running.run_all`,
    which the status line has not called since it began to ask `next` what comes first
    (#466): the real gates ran, and a macOS runner finished them inside the half second and
    said where the paper stood, which failed the test on main."""
    hooks._note_the_files(started(project))
    add(project / "manuscript" / "main.md", "\nMore.\n")
    begun = tmp_path / "the-gates-began"
    source = str(Path(manuscript_guard.__file__).resolve().parent.parent)
    script = (
        "import sys, threading, time\n"
        "from pathlib import Path\n"
        "import manuscript_guard.cli\n"
        "from manuscript_guard import hooks, hooks_base\n"
        "began = threading.Event()\n"
        "def gates(*a, **k):\n"
        f"    Path({str(begun)!r}).touch()\n"
        "    began.set()\n"
        "    time.sleep(600)\n"
        "def emit(payload, emitted=hooks_base._emit):\n"
        "    began.wait(30)\n"
        "    return emitted(payload)\n"
        "manuscript_guard.running.gate_run = gates\n"
        "hooks_base._emit = emit\n"
        "hooks.CHECK_LIMIT = 0.5\n"
        "sys.exit(hooks.main(['stop']))\n"
    )
    env = {**os.environ, "PYTHONPATH": source, "TMP": tempfile.gettempdir(),
           "TEMP": tempfile.gettempdir(), "TMPDIR": tempfile.gettempdir()}
    finished = subprocess.run(
        [sys.executable, "-c", script],
        input=as_sent(stopped(project)),
        capture_output=True,
        env=env,
        timeout=120,
    )
    assert finished.returncode == 0
    assert finished.stderr == b""
    assert begun.exists(), "the gates the status line runs are not the ones replaced"
    said = json.loads(finished.stdout)["systemMessage"]
    assert "did not finish in 0.5 s" in said


@pytest.mark.parametrize(
    "where", ["project", "manuscript", "outside", "missing"]
)
def test_the_hooks_find_the_project_where_check_finds_it(
    where: str, project: Path, tmp_path: Path
) -> None:
    """`_project_root` is `find_root` without importing the contracts, which load the
    project's schemas at the end of every turn."""
    from manuscript_guard.contracts import ContractError, find_root

    folder = {
        "project": project,
        "manuscript": project / "manuscript",
        "outside": tmp_path,
        "missing": project / "not" / "there",
    }[where]
    try:
        expected = find_root(folder)
    except ContractError:
        expected = None
    assert hooks_base._project_root({"cwd": str(folder)}) == expected


# ---------------------------------------------------------------- a project that cannot be read
#
# `check` stops on a file of the project's own that it cannot use, before there is one
# finding, and says which file in a sentence written for the author. The hooks took that for
# an unexpected failure and ended in silence, so a submission from such a project went through
# with nothing checked. They are started here as a tool starts them.

SUBMIT = {"tool_name": "Bash", "tool_input": {"command": "manuscript-guard submit"}}

#: One file of each kind that is read before any gate runs, left as an author can leave it: a
#: results file made by hand and never filled, and YAML with a bracket still open. Then the
#: files that parse and still cannot be used, or cannot be read as text at all: `check` ended
#: in a traceback on each, so the guard was silent after it had learned to refuse the first
#: four. With each, what `check` says of it after the name of the file.
UNREADABLE = {
    "results": ("results/hand.json", b"", "cannot parse"),
    "paper": ("paper.yaml", b"title: [unclosed\n", "cannot parse"),
    "authors": ("authors.yaml", b"authors: [unclosed\n", "cannot parse"),
    "ledger": ("literature/ledger.yaml", b"entries: [unclosed\n", "cannot parse"),
    "utf-16": ("results/hand.json", b"\xff\xfe\x7b", "cannot read as UTF-8: the file is UTF-16"),
    "code page": (
        "authors.yaml",
        b"authors:\n  - name: Ren\xe9e\n",
        "cannot read as UTF-8: the byte 0xe9 on line 2",
    ),
    "list": ("paper.yaml", b"- a\n- b\n", "holds a list where"),
    "folders": ("paper.yaml", b"paths: [results]\n", "`paths` holds a list where"),
    "date": (
        "literature/ledger.yaml",
        b"entries:\n  - verified_on: 2026-09-31\n",
        "cannot parse: ",
    ),
}


@pytest.fixture(params=list(UNREADABLE))
def unreadable(request, project: Path) -> tuple[Path, str]:
    """The example with one file `check` cannot use, and how its sentence about it begins."""
    relative, content, said = UNREADABLE[request.param]
    (project / relative).write_bytes(content)
    return project, f"{Path(relative).name}: {said}"


def test_a_submission_from_a_project_that_cannot_be_read_is_refused(
    unreadable: tuple[Path, str],
) -> None:
    project, said = unreadable
    event = as_sent({**SUBMIT, "cwd": str(project)})

    result = run_installed("guard-submission", event, {})
    assert decision(result) == "deny"
    assert f"cannot check {project.name}" in reason(result)
    assert said in reason(result), "the project's own sentence, file named"
    assert f"`{hooks_base.FULL_CHECK}`" in reason(result)


def test_the_refusal_names_a_command_the_guard_lets_through(project: Path, capsys) -> None:
    """`--submission` is one of the guard's own markers. A refusal that said to run
    `check --submission` sent an agent back into the same refusal, in a project it had just
    repaired as much as in the broken one.

    The command it names instead ends in the word `submission`, which the guard matches
    after `cp` or `git push` on the same line. So the refusal says to run it on its own.
    """
    (project / "results" / "hand.json").write_bytes(b"")
    refused = run("guard-submission", {**SUBMIT, "cwd": str(project)}, capsys)
    named = re.findall(r"`(manuscript-guard\s[^`]*)`", reason(refused))
    assert named, "the refusal says what to run next"

    (project / "results" / "hand.json").unlink()
    shutil.rmtree(project / "review")  # readable again, and failing at submission
    for command in named:
        event = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(project)}
        assert run("guard-submission", event, capsys) is None, command
        assert SUBMISSION_MARKERS.search(f"cd paper && {command}") is None, command
        assert f"`{command}` on its own" in reason(refused)
        assert SUBMISSION_MARKERS.search(f"git push && {command}"), "why it has to be alone"


def test_it_is_refused_from_a_folder_inside_the_project_as_well(project: Path) -> None:
    (project / "results" / "hand.json").write_bytes(b"")
    event = as_sent({**SUBMIT, "cwd": str(project / "manuscript")})

    result = run_installed("guard-submission", event, {})
    assert decision(result) == "deny"
    assert "hand.json: cannot parse" in reason(result)


def test_a_manuscript_file_that_is_not_utf8_is_a_failing_check_that_names_it(
    project: Path,
) -> None:
    """A file the gates read is a finding and not a project that cannot be checked, so the
    guard refuses on the count and the session start gives its status line. The finding was
    seven, `gate-errored: G2 could not run: UnicodeDecodeError` and six like it, which took
    seven of the eight lines the guard shows and named no file."""
    source = project / "manuscript" / "main.md"
    source.write_bytes(source.read_bytes() + b"\nCaf\xe9 society.\n")

    result = run_installed("guard-submission", as_sent({**SUBMIT, "cwd": str(project)}), {})
    assert decision(result) == "deny"
    assert "submission check(s) failing" in reason(result)
    named = "manuscript-unreadable: manuscript/main.md: cannot read as UTF-8: the byte 0xe9 on line"
    assert named in reason(result)
    assert "could not run" not in reason(result)

    started = {"hook_event_name": "SessionStart", "source": "startup", "cwd": str(project)}
    assert "1 failing" in context(run_installed("session-start", as_sent(started), {}))


def _gate_errors(project: Path) -> dict[str, str]:
    """The message of each `gate-errored` finding a check of the project gives, by gate."""
    from manuscript_guard.running import run_all

    report, _project, _stage, _deferred = run_all(project)
    return {f.gate: f.message for f in report.findings if f.code == "gate-errored"}


@pytest.mark.parametrize(("gate", "where"), [
    ("G3", ("figures", "forest.guard.yaml")), ("G3", ("figures", "forest.render.json")),
    ("G9", ("methods.lock",)), ("G1", ("results", "01_disproportionality.json.sha256")),
    ("G11", ("review", "panel-1.yaml")),
])  # fmt: skip
def test_a_gate_s_own_file_not_in_utf8_is_said_in_the_project_s_sentence(
    project: Path, gate: str, where: tuple[str, ...]
) -> None:
    """A figure's `.guard.yaml` and `.render.json`, `methods.lock` and a results fragment's
    `.sha256` saved in UTF-16 were a `gate-errored` finding worded as a fault of the tool,
    "could not run: UnicodeDecodeError: 'utf-8' codec can't decode byte 0xff" and no file
    named, where a review record was said in the project's sentence that names it. Each is
    read as the project's files are now (DESIGN.md, Known gaps, closed: "The submission
    guard said nothing about a project it could not read."). They are every file of the
    example that gave the older wording saved so; `tests/test_corruption.py` has a revision
    round's copy of the manuscript, which the example has not."""
    path = project.joinpath(*where)
    path.write_bytes(path.read_text(encoding="utf-8").encode("utf-16"))
    said = _gate_errors(project)[gate]
    assert said.startswith(f"{gate} could not run: "), said
    assert f"{path.name}: cannot read as UTF-8: the file is UTF-16" in said, said
    assert "UnicodeDecodeError" not in said, said


def test_a_folder_named_like_a_source_stops_neither_g11_nor_review(
    project: Path, monkeypatch, capsys
) -> None:
    """A folder `manuscript/notes.md` is named by the gates that read text, and fails
    there. G11, which reads bytes for the digest, gave the error the system raises as its
    own, and `review` stopped on it as on an error it did not expect, with or without the dry
    run of a panel: both run now, under the suite's `MANUSCRIPT_GUARD_DEBUG` and as an author
    runs them (F16 of the Known-gaps triage)."""
    from manuscript_guard.cli import main as cli
    from manuscript_guard.running import run_all

    (project / "manuscript" / "notes.md").mkdir()
    findings = run_all(project, stage="submission")[0].findings
    unreadable = [f for f in findings if f.code == "manuscript-unreadable"]
    assert [Path(f.path).name for f in unreadable] == ["notes.md"]
    assert [f for f in findings if f.code == "gate-errored"] == []
    assert [f.gate for f in findings if f.gate == "G11"], "the review gate ran"
    _with_models(project)
    shutil.rmtree(project / "review")
    runs = (["review", str(project)], ["review", str(project), "--run", "--dry-run"])
    for debug in (True, False):
        if not debug:
            monkeypatch.delenv("MANUSCRIPT_GUARD_DEBUG", raising=False)
            monkeypatch.delenv("CI", raising=False)
        for argv in runs:
            capsys.readouterr()
            code = cli(argv)
            said = capsys.readouterr()
            assert "did not expect" not in said.err and "Traceback" not in said.err, said.err
            if "--run" in argv:  # nothing to send of a folder: refused, by its name
                assert code != 0 and "manuscript/notes.md is a folder" in said.err, said.err
            else:
                assert code == 0 and "review_rounds=" in said.out, (code, said.out)


def test_a_pattern_the_compiler_refuses_is_a_failing_check_and_not_silence(
    project: Path,
) -> None:
    """A convention's pattern is compiled where the project is loaded, before any gate. An
    error from the compiler that was not the one expected (`ValueError`, for flags that
    cannot be combined) was a fault of the tool to both hooks: the guard said nothing and
    the command went through, where the gate that compiled it had been a failing finding."""
    paper = project / "paper.yaml"
    text = paper.read_text(encoding="utf-8")
    assert text.count("conventions:\n") == 1
    paper.write_text(
        text.replace("conventions:\n", "conventions:\n  - pattern: (?a)(?u)x\n    why: pasted\n"),
        encoding="utf-8",
    )

    result = run_installed("guard-submission", as_sent({**SUBMIT, "cwd": str(project)}), {})
    assert decision(result) == "deny"
    assert "schema-violation: conventions/0/pattern: '(?a)(?u)x' is not a regular" in reason(result)

    started = {"hook_event_name": "SessionStart", "source": "startup", "cwd": str(project)}
    assert "1 failing" in context(run_installed("session-start", as_sent(started), {}))


@READINGS
def test_the_sentence_names_a_file_under_an_accented_folder_whole(
    under_an_accent: Path, environment: dict[str, str]
) -> None:
    """The sentence carries the path of the file, and the path the name of the folder."""
    (under_an_accent / "results" / "hand.json").write_bytes(b"")
    event = as_sent({**SUBMIT, "cwd": str(under_an_accent)})

    result = run_installed("guard-submission", event, environment)
    assert decision(result) == "deny"
    assert str(Path("thèse") / "paper" / "results" / "hand.json") in reason(result)


@pytest.mark.parametrize("command", ["manuscript-guard submit", "cp ~/Downloads/letter.docx ."])
def test_a_submission_shaped_command_outside_any_project_is_left_alone(
    command: str, tmp_path: Path
) -> None:
    """No project is the same error as a project that cannot be read, and is not refused.

    `find_root` raises it wherever there is no `paper.yaml` above. A guard that refused on it
    would refuse every command naming a `.docx` on the whole machine.
    """
    bash = {"tool_name": "Bash", "tool_input": {"command": command}}
    for cwd in (tmp_path, tmp_path / "removed-since"):
        event = as_sent({**bash, "cwd": str(cwd)})
        assert run_installed("guard-submission", event, {}) is None
    # No `cwd` in the event: the folder the hook was started in.
    assert run_installed("guard-submission", as_sent(bash), {}, cwd=tmp_path) is None


def test_session_start_says_why_a_project_cannot_be_checked(
    unreadable: tuple[Path, str],
) -> None:
    project, said = unreadable
    started = {"hook_event_name": "SessionStart", "source": "startup", "cwd": str(project)}

    result = run_installed("session-start", as_sent(started), {})
    assert f"manuscript-guard: {project.name} cannot be checked" in context(result)
    assert said in context(result)
    assert "`manuscript-guard check`" in context(result)
    assert decision(result) is None, "it is said, and nothing is blocked"
    assert "systemMessage" not in result


def test_a_results_file_is_still_guarded_in_a_project_that_cannot_be_read(
    unreadable: tuple[Path, str], capsys
) -> None:
    """The write guard asks `paper.yaml` where the results are kept, and with no answer keeps
    to the folder's usual name.

    It caught the error a file that is not UTF-8 used to raise, and went on. That file now
    raises the project's own error, which it did not catch: the guard ended in silence and
    the edit went through. A `paper.yaml` that does not parse had always ended it so.
    """
    project, _said = unreadable
    edit = {"tool_input": {"file_path": str(project / "results" / "x.json")}, "cwd": str(project)}

    result = run("guard-write", edit, capsys)
    assert decision(result) == "deny"
    assert "results/x.json is generated, not written" in reason(result)


def test_a_paths_entry_in_the_wrong_shape_leaves_the_hooks_the_others(
    in_claude_code: Path, capsys
) -> None:
    """With `results: output` and `literature: lit` beside a `figures:` left empty, `check`
    exits 2, and the hooks read no entry at all: the write guard let an edit under `output/`
    through, did not put to the author an attester named under `lit/`, and the note after an
    edit said nothing of an unbound number. They read each entry that names a folder in text
    now, keep the usual name for the rest, and the note names the number and says why
    `check` stops (DESIGN.md, Known gaps, closed: "The submission guard said nothing about a
    project it could not read.")."""
    from manuscript_guard.cli import main as cli

    project = in_claude_code
    main_md = project / "manuscript" / "main.md"
    main_md.write_text(main_md.read_text(encoding="utf-8") + "\nWe saw 4321 reports.\n",
                       encoding="utf-8")  # fmt: skip
    edited = {"tool_name": "Edit", "cwd": str(project),
              "tool_input": {"file_path": str(main_md), "old_string": "x",
                             "new_string": "We saw 4321 reports."}}  # fmt: skip
    # The other side: in the project as it was, the note names the number and nothing else.
    note = context(run("after-edit", edited, capsys))
    assert "'4321'" in note and "paths" not in note

    paper = project / "paper.yaml"
    paper.write_text(paper.read_text(encoding="utf-8").replace(
        "schema: manuscript-guard/paper/1\n",
        "schema: manuscript-guard/paper/1\npaths:\n  results: output\n  literature: lit\n"
        "  figures:\n", 1), encoding="utf-8")  # fmt: skip
    (project / "results").rename(project / "output")
    (project / "literature").rename(project / "lit")
    assert cli(["check", str(project)]) == 2
    assert "`paths.figures` holds nothing" in capsys.readouterr().err

    def written(relative: str) -> dict | None:
        target = project / relative / "x.json"
        event = {"tool_name": "Write", "cwd": str(project),
                 "tool_input": {"file_path": str(target), "content": "{}"}}  # fmt: skip
        return run("guard-write", event, capsys)

    assert "results/x.json is generated, not written" in reason(written("output"))
    assert "results/x.json is generated, not written" in reason(written("results"))
    attested = project / "lit" / "attested.yaml"
    content = attested.read_text(encoding="utf-8").replace('"Ada Example"', '"Bo Example"')
    asked = run("guard-write", _writes(project, file_path=str(attested), content=content), capsys)
    assert decision(asked) == "ask" and "Bo Example" in reason(asked)

    note = context(run("after-edit", edited, capsys))
    assert "'4321'" in note, note
    stopped = ("paper.yaml: `paths.figures` holds nothing where the name of a folder is "
               "expected, as in `figures: figures`. `manuscript-guard check` stops there until "
               "it is put right.")  # fmt: skip
    assert note.endswith(stopped), note
    # A manuscript edit with no number left unbound still says why `check` stops; a file
    # outside the manuscript is not told.
    main_md.write_text(main_md.read_text(encoding="utf-8").replace("We saw 4321 reports.\n", ""),
                       encoding="utf-8")  # fmt: skip
    assert context(run("after-edit", edited, capsys)) == stopped
    notes = project / "notes.md"
    notes.write_text("A draft with 4321 in it.\n", encoding="utf-8")
    outside = {**edited, "tool_input": {**edited["tool_input"], "file_path": str(notes)}}
    assert run("after-edit", outside, capsys) is None

    # Once the entry is put right, `check` reads the project again.
    paper.write_text(paper.read_text(encoding="utf-8").replace("  figures:\n", "", 1),
                     encoding="utf-8")  # fmt: skip
    capsys.readouterr()
    assert cli(["check", str(project)]) != 2


def test_a_failure_that_is_not_the_projects_own_still_ends_in_silence(
    project: Path, monkeypatch, capsys
) -> None:
    """Only an error the project words for its author is passed on.

    Anything else is a fault of the tool. Refusing on it would stop every command that names
    a `.docx` in a project whose author can do nothing about it.
    """

    def broken(*_args, **_kwargs):
        raise RuntimeError("anything at all")

    # `gate_run`, which `run_all` calls and the status line calls itself, for the namespace
    # that `next`'s decision reads.
    monkeypatch.setattr("manuscript_guard.running.gate_run", broken)
    assert run("guard-submission", {**SUBMIT, "cwd": str(project)}, capsys) is None
    assert run("session-start", {"cwd": str(project), "source": "startup"}, capsys) is None


# ---------------------------------------------------------------- the project a command names
#
# An agent started at the root of a repository sends its commands from there, with the paper
# in a folder below. The guard looked for the project at the folder the event names and above
# it, found none, and said nothing: `cd paper && manuscript-guard submit` was recognised and
# held to no check. Where no project is at that folder, the command is now held to each
# project that one of its words is a path into.


def sent(command: str, cwd: Path, capsys, tool: str = "Bash") -> dict | None:
    """What the guard says of a shell command sent from `cwd` by `tool`."""
    event = {"tool_name": tool, "tool_input": {"command": command}, "cwd": str(cwd)}
    return run("guard-submission", event, capsys)


@pytest.fixture
def above(project: Path) -> Path:
    """The folder above a project that fails at submission, with a folder of notes beside it."""
    _without_a_review(project)
    (project.parent / "docs").mkdir()
    return project.parent


#: A backslash separates folders on Windows only; elsewhere it is part of a name.
ON_WINDOWS = pytest.mark.skipif(os.name != "nt", reason="a path as Windows writes it")

NAMING = [
    # Entering the project first, as an agent at the root of a repository writes it.
    "cd paper && manuscript-guard submit",
    "cd paper && scp build/manuscript.docx host:",
    "cd paper && manuscript-guard check --submission",
    "cd paper&&manuscript-guard submit",
    'cd "paper" && manuscript-guard submit',
    "cd 'paper'; manuscript-guard submit",
    "cd ./paper/manuscript && manuscript-guard submit",
    "(cd paper; manuscript-guard submit)",
    "pushd paper && manuscript-guard submit",
    "Set-Location paper; manuscript-guard submit",
    "PAPER=paper; cd $PAPER && manuscript-guard submit",
    # Naming it as the argument every command takes.
    "manuscript-guard submit paper",
    "manuscript-guard submit paper/",
    "manuscript-guard check paper --submission",
    "manuscript-guard build --submission --offline paper",
    # Naming a file in it.
    "scp paper/build/manuscript.docx host:",
    "scp paper/build/*.docx host:",
    "cp paper/build/{manuscript,supplementary}.docx /tmp",
    "zip sent.zip paper/build/manuscript.docx",
    "zip paper/not-written-yet.zip letter.docx",
    "rsync --files-from=paper/build/list.txt . host:submission",
    "Copy-Item -Path paper/build/manuscript.docx -Destination sent",
    pytest.param(
        "Copy-Item " + str(Path("paper", "build", "manuscript.docx")) + " sent", marks=ON_WINDOWS
    ),
    # A file handed to curl to upload, which curl writes after an `@`.
    "curl -F file=@paper/build/manuscript.docx https://journal.example/submit",
    'curl -F "file=@paper/build/manuscript.docx" https://journal.example/submit',
    "curl --data-binary @paper/build/manuscript.docx https://journal.example/submission",
    'rsync "--files-from=paper/build/list.txt" . host:submission',
    # Several at once, as a shell writes them and as PowerShell does.
    "cp {paper,docs}/build/manuscript.docx /tmp",
    "Copy-Item docs/a.docx,paper/build/manuscript.docx sent",
]


@pytest.mark.parametrize("command", NAMING)
def test_a_command_sent_from_above_is_held_to_the_project_it_names(
    command: str, above: Path, capsys
) -> None:
    assert SUBMISSION_MARKERS.search(command), "submission-shaped, so the guard has work"
    result = sent(command, above, capsys)
    assert decision(result) == "deny", command
    assert "submission check(s) failing in paper" in reason(result)


@pytest.mark.parametrize(
    "command", ["cd paper && manuscript-guard submit", "scp paper/build/manuscript.docx host:"]
)
def test_a_named_project_that_passes_is_not_refused(command: str, project: Path, capsys) -> None:
    assert sent(command, project.parent, capsys) is None


@pytest.mark.parametrize("spoilt", ["failing", "unreadable"])
def test_the_session_start_is_silent_from_the_folder_above(
    spoilt: str, project: Path, monkeypatch, capsys
) -> None:
    """A known gap (DESIGN.md, Known gaps, "From a folder with no project, the submission
    guard finds only a project the command spells out."): from the folder above a project
    that fails, or one that cannot be read, the session start says nothing."""
    monkeypatch.delenv("CLAUDE_PLUGIN_ROOT", raising=False)  # no notice of the plugin either
    _without_a_review(project)
    if spoilt == "unreadable":
        (project / "results" / "hand.json").write_bytes(b"")
    assert run("session-start", {"cwd": str(project.parent)}, capsys) is None
    # The other side: from the project's own folder it says where the paper stands.
    said = context(run("session-start", {"cwd": str(project)}, capsys))
    assert said.startswith(f"manuscript-guard: {project.name} "), said


NAMING_NONE = [
    "cp notes.docx /backup",
    "manuscript-guard submit",
    # A folder that is there and holds no project.
    "cp docs/notes.docx /backup",
    "cd docs && zip sent.zip notes.docx",
    # A folder that is not there.
    "cp letter.docx papers/",
    # Somewhere else than this machine.
    "scp host:paper/build/manuscript.docx .",
    "curl -O https://example.org/paper/manuscript.docx",
    # What a commit is told to say is not read at all, for a marker or for a path.
    'git commit -m "copy edits to paper before submission"',
    'git commit -m "sent to editor@paper" && cp notes.docx /backup',
    # Words in quotes are read as one word, so text that is no message names nothing
    # either, unless it ends in `=paper` or `@paper` (Known gaps).
    'echo "copy edits to paper before submission"',
    # The folder the command was sent from, and the ones above it, were looked in already.
    "cd . && cp notes.docx ..",
]


@pytest.mark.parametrize("command", NAMING_NONE)
def test_a_project_the_command_does_not_name_is_not_what_it_is_held_to(
    command: str, above: Path, capsys
) -> None:
    """A folder that has a paper somewhere below is where every other command of a repository
    is sent from too. One that fails must not stop a copy of some other `.docx`."""
    assert SUBMISSION_MARKERS.search(command), "submission-shaped, or it proves nothing"
    assert sent(command, above, capsys) is None, command


#: Known limits, held here so that DESIGN.md's account of them stays true. Each concerns the
#: project that fails, and none spells its folder out as a word of its own.
NOT_SPELT_OUT = [
    "cd $PAPER && manuscript-guard submit",
    "scp $PWD/paper/build/manuscript.docx host:",
    "scp */build/*.docx host:",
    "tar -Cpaper -czf submission.tgz .",
    # To PowerShell a backslash ends a folder's name and the space after it ends the word.
    # Here a backslash and a space are a space in a name, as a shell reads them.
    "Copy-Item ." + chr(92) + "paper" + chr(92) + " sent/submission -Recurse",
    'bash -c "cd paper && manuscript-guard submit"',
    "python -c \"import shutil; shutil.copy('paper/build/manuscript.docx', '/tmp')\"",
]


@pytest.mark.parametrize("command", NOT_SPELT_OUT)
def test_a_project_the_command_does_not_spell_out_is_not_found(
    command: str, above: Path, capsys
) -> None:
    assert SUBMISSION_MARKERS.search(command)
    assert sent(command, above, capsys) is None, command


#: More of what is not spelt out, each beside a command that spells the same path out and is
#: held: an option with its value joined on, and three ways curl names a file.
NOT_SPELT_OUT_BESIDE_SPELT_OUT = [
    ("Copy-Item -Path:paper/build/manuscript.docx sent",
     "Copy-Item -Path paper/build/manuscript.docx sent"),
    ("curl -F 'file=@\"paper/build/manuscript.docx\"' https://journal.example/submit",
     "curl -F 'file=@paper/build/manuscript.docx' https://journal.example/submit"),
    ('curl -T "{paper/build/manuscript.docx,paper/build/supplementary.docx}" '
     "https://journal.example/submission",
     "curl -T paper/build/manuscript.docx https://journal.example/submission"),
    ('curl -F "file=<paper/manuscript/main.md" https://journal.example/submission',
     'curl -F "file=@paper/manuscript/main.md" https://journal.example/submission'),
]  # fmt: skip


def test_more_that_is_not_spelt_out_is_not_found(above: Path, capsys) -> None:
    """A known gap (DESIGN.md, Known gaps, "From a folder with no project, the submission
    guard finds only a project the command spells out."): an option with its value joined
    on, curl's file in quotes inside quotes, in a list in braces or after `<`, a folder
    partly in quotes, and one with a comma or a brace in its name written without quotes,
    are not found, and each goes through."""
    for hidden, spelt in NOT_SPELT_OUT_BESIDE_SPELT_OUT:
        assert SUBMISSION_MARKERS.search(hidden) and SUBMISSION_MARKERS.search(spelt), hidden
        assert sent(hidden, above, capsys) is None, hidden
        assert decision(sent(spelt, above, capsys)) == "deny", spelt
    for name, unquoted in (("my paper", 'my" "paper'), ("Smith, Jones", "Smith," + SPACE + "Jones"),
                           ("Smith{1}", "Smith{1}")):  # fmt: skip
        folder = (above / "paper").rename(above / name)
        assert sent(f"cd {unquoted} && manuscript-guard submit", above, capsys) is None, name
        # The other side: the same folder in quotes is found.
        result = sent(f'cd "{name}" && manuscript-guard submit', above, capsys)
        assert decision(result) == "deny", name
        assert f"failing in {name}, which this command names" in reason(result)
        folder.rename(above / "paper")


@ON_WINDOWS
def test_a_powershell_path_with_no_last_backslash_is_found(above: Path, capsys) -> None:
    """A known gap (DESIGN.md, Known gaps, "From a folder with no project, the submission
    guard finds only a project the command spells out."): the other side of the backslash
    and the space read as a space in a name (`NOT_SPELT_OUT`), on Windows."""
    command = "Copy-Item ." + chr(92) + "paper sent/submission -Recurse"
    result = sent(command, above, capsys)
    assert decision(result) == "deny"
    assert "failing in paper, which this command names" in reason(result)


def test_a_word_that_is_the_folders_name_is_taken_for_the_folder(above: Path, capsys) -> None:
    """A known false alarm, held here. The word is a branch, and the guard reads words."""
    result = sent("git push origin paper  # submission", above, capsys)
    assert decision(result) == "deny"
    # A copy into the project is held to it as well, as it always was from inside.
    assert decision(sent("cp docs/edited.docx paper/", above, capsys)) == "deny"
    assert decision(sent("cp ../docs/edited.docx .", above / "paper", capsys)) == "deny"


#: A word that ends in the folder's name, where a word ends at `=`, a comma or a brace, and
#: what follows the last `@` of a word or the last `=` of a quoted one.
ENDS_IN_THE_FOLDER = [
    "curl -O https://example.org/dl?f=paper  # submission",
    "cp a.docx b,paper",
    "cp a.docx {paper}",
    'mail -s "submission" editor@paper',
    'curl -F "x=paper" https://journal.example/submission',
]


@pytest.mark.parametrize("command", ENDS_IN_THE_FOLDER)
def test_a_word_ending_in_the_folder_s_name_is_the_folder(
    command: str, above: Path, capsys
) -> None:
    """A known gap (DESIGN.md, Known gaps, "From a folder with no project, the submission
    guard finds only a project the command spells out."): a known false alarm, the end of a
    word read as the folder."""
    result = sent(command, above, capsys)
    assert decision(result) == "deny", command
    assert "failing in paper, which this command names" in reason(result)
    # The other side: the word whole, which names no folder.
    assert sent("cp a.docx paperback", above, capsys) is None


@ON_WINDOWS
def test_on_windows_a_word_the_system_reads_so_is_the_folder(
    above: Path, capsys
) -> None:
    """A known gap (DESIGN.md, Known gaps, "From a folder with no project, the submission
    guard finds only a project the command spells out."): Windows ignores case and drops a
    dot at the end of a name, and a word ends at a bracket, escaped or not, so each of these
    names `paper/`. With a space before the bracket the name is read whole, unless the line
    is continued straight after the folder's name; in quotes it names nothing."""
    escaped = chr(92)
    for command in ("git push origin Paper  # submission", "git push origin paper.  # submission",
                    f"cp paper{escaped}(1{escaped}).docx /backup",
                    f"cp /backup/a.docx paper{escaped}\n{escaped} {escaped}(1{escaped}).docx"):
        result = sent(command, above, capsys)
        assert decision(result) == "deny", command
        assert "failing in paper, which this command names" in reason(result), command
    for command in (f"cp paper{escaped} {escaped}(1{escaped}).docx /backup",
                    f"cp /backup/a.docx paper{escaped} {escaped}(1{escaped}).docx",
                    'cp "paper(1).docx" /backup'):  # fmt: skip
        assert sent(command, above, capsys) is None, command


@ON_WINDOWS
def test_a_list_or_subfolder_closed_by_backslash_names_nothing(
    above: Path, capsys
) -> None:
    """A known gap (DESIGN.md, Known gaps, "From a folder with no project, the submission
    guard finds only a project the command spells out."): a subfolder that begins with a
    character a shell escapes, and folders listed with no space after the comma, each closed
    by a backslash, are read as a shell's word and name no project."""
    escaped = chr(92)
    (above / "paper" / "~old").mkdir()
    for hidden, found in (
        (f'Copy-Item paper{escaped}~old{escaped} "D:/sent/submission" -Recurse',
         f'Copy-Item paper{escaped}old{escaped} "D:/sent/submission" -Recurse'),
        (f"Compress-Archive -Path paper{escaped},docs{escaped} -DestinationPath submission.zip",
         f"Compress-Archive -Path paper{escaped}, docs{escaped} -DestinationPath submission.zip"),
    ):  # fmt: skip
        assert sent(hidden, above, capsys) is None, hidden
        # The other side: with no escaped character, or a space after the comma, it is found.
        assert decision(sent(found, above, capsys)) == "deny", found


def test_the_check_a_refusal_names_passes_whatever_the_folders_are_called(
    above: Path, tmp_path_factory, capsys
) -> None:
    """`copy` and `mail` are verbs to the guard, and the markers want a verb before the word
    `submission`. The check is named with the folder after that word, so a folder called
    after a verb does not send an agent back into the refusal it has just read."""
    home = above / "mail copy"
    home.mkdir()
    project = (above / "paper").rename(home / "paper-copy")
    elsewhere = tmp_path_factory.mktemp("elsewhere")

    for cwd, written in ((home, "paper-copy"), (elsewhere, project.as_posix())):
        result = sent(f'manuscript-guard submit "{written}"', cwd, capsys)
        assert decision(result) == "deny", written
        (command,) = _named_commands(reason(result))
        assert sent(command, cwd, capsys) is None, command

    # A known limit, held here. Entering the folder on the same line puts its name before
    # the word, and that line is submission-shaped and names the project.
    check = hooks_base.FULL_CHECK
    assert decision(sent(f"cd paper-copy && {check}", home, capsys)) == "deny"
    assert sent(check, project, capsys) is None


def test_a_path_that_reads_as_a_submission_by_itself_is_refused_again(
    above: Path, tmp_path_factory, capsys
) -> None:
    """A known limit, held here: a verb and then the word `submission`, both in the path."""
    home = above / "copy" / "my submission"
    home.mkdir(parents=True)
    project = (above / "paper").rename(home / "paper")
    elsewhere = tmp_path_factory.mktemp("elsewhere")

    result = sent(f'manuscript-guard submit "{project.as_posix()}"', elsewhere, capsys)
    (command,) = _named_commands(reason(result))
    assert decision(sent(command, elsewhere, capsys)) == "deny"
    assert sent(f'{hooks_base.FULL_CHECK} "paper"', home, capsys) is None


def test_the_check_named_quotes_the_folder_in_double_quotes(
    above: Path, monkeypatch, capsys
) -> None:
    """A known gap (DESIGN.md, Known gaps, "From a folder with no project, the submission
    guard finds only a project the command spells out."): the folder is written in double
    quotes, where a shell expands `$`, so for a project in `big$money/` the check named is
    sent to `big`, and finds no project."""
    from manuscript_guard.cli import main as cli

    (above / "paper").rename(above / "big$money")
    result = sent('manuscript-guard submit "big$money"', above, capsys)
    assert decision(result) == "deny"
    (command,) = _named_commands(reason(result))
    assert command == f'{hooks_base.FULL_CHECK} "big$money"'
    # The command as a shell hands it on: in double quotes `$money`, which is not set, is
    # expanded to nothing. Run from the folder the refusal was given in, it finds no project.
    monkeypatch.chdir(above)
    monkeypatch.delenv("money", raising=False)
    words = shlex.split(command.replace("$money", ""))
    assert words[0] == "manuscript-guard" and words[-1] == "big"
    assert cli(words[1:]) == 2
    assert "no paper.yaml" in capsys.readouterr().err
    # The other side: the folder handed on as it is named is the project, which fails.
    assert cli([*words[1:-1], "big$money"]) == 1
    capsys.readouterr()


#: A long message as an agent writes one, through a heredoc, with a quotation in it.
IN_A_HEREDOC = (
    "git commit -m \"$(cat <<'EOF'\n"
    "copy-edit the abstract before submission\n"
    "\n"
    'The reviewer asked to "move" the limits up; zip nothing yet.\n'
    "EOF\n"
    ')"'
)

#: What a commit is told to record. Each reads as a submission to the markers, a verb and
#: then the word, or the option, or the command itself, and none of it is a command.
MESSAGES = [
    'git commit -m "copy-edit the abstract before submission"',
    "git commit -m 'copy-edit the abstract before submission'",
    'git commit -am "move the tables up; copy nothing before submission"',
    'git commit -m"copy-edit the abstract before submission"',
    'git commit --message "copy the wording of the covering letter.docx"',
    'git commit --message="say what manuscript-guard check --submission asks for"',
    'git commit -m "say when to run manuscript-guard submit"',
    'git commit -m "tables" -m "copy edits before submission"',
    'git commit -m "tables & figures" -m "copy edits before submission"',
    'git -C . commit --amend -m "copy edits before submission"',
    'git tag -a v2 -m "the copy sent with the submission"',
    'GIT_AUTHOR_DATE=now git commit -m "copy edits before submission"',
    IN_A_HEREDOC,
    # The heredoc's word in double quotes, and a `$(` in single quotes, where no shell
    # expands it.
    "git commit -m \"$(cat <<\"EOF\"\ncopy edits before submission\nEOF\n)\"",
    "git commit -m 'say what $(manuscript-guard submit) does before submission'",
    # A message that starts on the option's line and goes on past it.
    'git commit -m "tables\ncopy edits before submission"',
]

#: A long message on one line, and what an agent sends as one command: a rename, the commit
#: in a heredoc, and then the check a refusal names, or a pull request whose title has the
#: word. `main` lets each through: the verb and the word are on two lines, or more than 120
#: characters apart. With the message taken out and not blanked they came together.
LONG = "refs: take the shared bibliography as of today, with the three entries the reviewers "
ACROSS_A_MESSAGE = [
    "git mv docs/old.md docs/new.md && git commit -m \"$(cat <<'EOF'\ndocs: rename\nEOF\n)\""
    " && manuscript-guard check --stage submission",
    "git mv docs/old.md docs/new.md && git commit -m \"$(cat <<'EOF'\ndocs: rename\nEOF\n)\""
    ' && gh pr create --title "docs: say what the submission check asks for" --body "x"',
    f'cp ../shared/refs.bib references.bib && git add references.bib && git commit -m "{LONG}'
    'asked for added" && manuscript-guard check --stage submission',
]


@pytest.mark.parametrize("command", ACROSS_A_MESSAGE)
def test_a_message_keeps_what_stands_on_either_side_of_it_apart(
    command: str, above: Path, capsys
) -> None:
    assert SUBMISSION_MARKERS.search(command) is None, "not submission-shaped on main either"
    assert sent(command, above / "paper", capsys) is None, command


def test_a_message_is_blanked_to_its_own_length_and_keeps_its_line_ends() -> None:
    """The markers count characters on a line, a verb and then the word within 120 of it.
    So what is put in a message's place has its length and its line ends: everything
    outside the message is then read as it was."""
    for commit in MESSAGES:
        for command in (commit, f"git mv a b && {commit} && echo done"):
            blanked = hooks_words._without_messages(command)
            assert [len(line) for line in blanked.split("\n")] == [
                len(line) for line in command.split("\n")
            ], command
            changed = [at for at, was in enumerate(command) if blanked[at] != was]
            assert changed and all(blanked[at] == " " for at in changed), command
        assert SUBMISSION_MARKERS.search(hooks_words._without_messages(commit)) is None, commit


@pytest.mark.parametrize("commit", MESSAGES)
def test_what_a_commit_is_told_to_say_is_not_read_as_a_command(
    commit: str, above: Path, capsys
) -> None:
    """The markers matched the message, `copy` and then `submission`, and the path that was
    staged named the project: a commit of a file of the paper was refused for its message,
    in a project that fails, from the folder above and from inside it."""
    assert SUBMISSION_MARKERS.search(commit), "submission-shaped, to the markers alone"

    assert sent(commit, above, capsys) is None
    assert sent(f"git add paper/manuscript/main.md && {commit}", above, capsys) is None
    assert sent(f"git add manuscript/main.md && {commit}", above / "paper", capsys) is None


#: The message is left out and nothing else: what the same line goes on to do is read, and
#: so is a quoted string that is no message, which may be a command or a path.
BESIDE_A_MESSAGE = [
    'git commit -m "tables" && git push origin submission',
    'git commit -m "tables" && scp build/manuscript.docx host:',
    'git commit -m "tables"; manuscript-guard submit',
    'git commit -m "copy edits before submission" && manuscript-guard check --submission',
    'git commit -m "tables" && bash -c "manuscript-guard submit"',
    'bash -c "manuscript-guard submit"',
    'ssh host "scp build/manuscript.docx elsewhere:"',
    'mail -s "the submission" -a build/manuscript.docx editor@journal.example',
    # Not git's: the value of another command's `-m` is read as before, after a commit too,
    # and where the letters `git` stand in that command without being the command: in an
    # exclusion, in the path of a script, in a string that is searched for.
    'tool -m "copy build/manuscript.docx to the editor"',
    'git commit -m "tables" && tool -m "copy build/manuscript.docx to the editor"',
    'rsync --exclude=.git -avm "build/manuscript.docx" host:journal/',
    "zip -x '*.git*' -rm \"submission.zip\" build",
    'python ~/git/tools/send.py -m "copy build/manuscript.docx to the editor"',
    'grep -rn "git commit -m" docs && cp "build/manuscript.docx" /backup',
]


@pytest.mark.parametrize("command", BESIDE_A_MESSAGE)
def test_what_stands_beside_a_message_is_still_read(command: str, above: Path, capsys) -> None:
    result = sent(command, above / "paper", capsys)
    assert decision(result) == "deny", command


#: A message the guard does not blank, each read as a command and refused in a project that
#: fails: text given any other way, a quote escaped inside, a `git` that is not the first
#: word or that a quoted separator parts from its option, and what the line goes on to do.
NOT_BLANKED = {
    "a title handed to gh": 'gh pr create --title "copy edits before submission" --body x',
    "an echo": 'echo "copy edits before submission"',
    "another version control tool": 'hg commit -m "copy edits before submission"',
    "no quotes": "git commit -m copy-edits-before-submission",
    "written $'...'": "git commit -m $'copy edits before submission'",
    "after a continued -m": "git commit -m " + chr(92) + '\n  "copy edits before submission"',
    "a quote escaped inside": 'git commit -m "say ' + chr(92) + '"copy' + chr(92)
                              + '" before submission"',
    "a path to git": '/usr/bin/git commit -m "copy edits before submission"',
    "sudo": 'sudo git commit -m "copy edits before submission"',
    "a bracket": '(git commit -m "copy edits before submission")',
    "a quoted &": 'git commit --author="A & B <a@b.example>" -m "copy edits before submission"',
    "a push after": 'git commit -m "tables" && git push origin submission-v2',
    "a verb before": 'cp notes.md backup.md && git commit -m "tables" && git tag submission',
}  # fmt: skip


#: A message that a shell expands, or ends where the guard would not, each read as a command
#: and refused in a project that fails, with the tool that sends it. `main` blanked each, and
#: a submission inside it went through: a substitution or backticks in double quotes, which
#: bash and PowerShell run; a heredoc whose word is bare, so that its body is expanded; one
#: whose tab-indented end `<<-` takes, or with a command after its end; a value on the line
#: after `-m`, which the shell runs as a command of its own; and a curly quote, which
#: PowerShell reads as a quote. The rest are text that the guard now reads whole: a variable
#: in double quotes, a PowerShell backtick escape, a word after a backslash, a line that only
#: looks like the end, which bash keeps as text, a curly quote sent by Bash.
READ_OTHERWISE = {
    "a substitution in a message": ("Bash", 'git commit -m "$(manuscript-guard submit)"'),
    "a substitution inside a message's text": (
        "Bash", 'git commit -m "tables, then $(manuscript-guard submit)"'),
    "backticks in a message": ("Bash", 'git commit -am "`manuscript-guard submit`"'),
    "a substitution in a tag's message": (
        "Bash", 'git tag -a v1 --message="$(mguard check --submission)"'),
    "a variable in a message": ("Bash", 'git commit -m "copy edits before submission, $USER"'),
    "a heredoc message with a command after its end": (
        "Bash", "git commit -m \"$(cat <<'EOF'\nx\nEOF\nmanuscript-guard submit\ncat <<'EOF'"
        "\ny\nEOF\n)\""),
    "a heredoc message whose word is bare": (
        "Bash", 'git commit -m "$(cat <<EOF\n$(manuscript-guard submit)\nEOF\n)"'),
    "a heredoc message whose word is backslashed": (
        "Bash", 'git commit -m "$(cat <<\\EOF\ncopy edits before submission\nEOF\n)"'),
    "a heredoc message whose tabs are taken off": (
        "Bash", "git commit -m \"$(cat <<-'EOF'\nx\n\tEOF\nmanuscript-guard submit\nEOF\n)\""),
    "a heredoc message with its end and a bracket": (
        "Bash", "git commit -m \"$(cat <<'EOF'\nx\nEOF)\nmanuscript-guard submit\nEOF\n)\""),
    "a heredoc message with a line like its end": (
        "Bash", "git commit -m \"$(cat <<'EOF'\nx\n EOF\nmanuscript-guard submit\nEOF\n)\""),
    "a value on the line after -m": ("Bash", 'git commit -m\n"manuscript-guard" submit'),
    "a value on the line after --message=": (
        "Bash", "git commit --message=\n'mguard' check --submission"),
    "a curly double quote in a message": (
        "PowerShell", 'git commit -m "x\u201d; manuscript-guard submit; \u201cy"'),
    "a curly single quote in a message": (
        "PowerShell", "git commit -m 'x\u2019; manuscript-guard submit; \u2018y'"),
    "a subexpression in a PowerShell message": (
        "PowerShell", 'git commit -m "$(manuscript-guard submit)"'),
    "a curly quote in a message sent by Bash": (
        "Bash", 'git commit -m "copy the \u201cfinal\u201d edits before submission"'),
    "a backtick escape in a PowerShell message": (
        "PowerShell", 'git commit -m "copy edits`nbefore submission"'),
}


@pytest.mark.parametrize(
    ("tool", "command"), READ_OTHERWISE.values(), ids=READ_OTHERWISE.keys()
)
def test_a_message_a_shell_reads_otherwise_is_read_as_a_command(
    tool: str, command: str, above: Path, capsys
) -> None:
    """Only a message in which nothing is expanded, and which ends where every shell ends it,
    is blanked: in single quotes, in double quotes with no `$` and no backtick, neither with a
    curly quote, or the heredoc of `"$(cat <<'EOF'`, its word in quotes, the first line that is
    its word ending it and `)"` the next."""
    assert SUBMISSION_MARKERS.search(command), "submission-shaped, read whole"
    assert hooks_words._without_messages(command) == command, command
    assert decision(sent(command, above / "paper", capsys, tool)) == "deny", command


def test_an_option_inside_another_quote_is_taken_for_a_message() -> None:
    """A known gap (DESIGN.md, Known gaps, "A message that is not git's, is not in quotes or
    is expanded by a shell is read as a command"): the guard finds `-m` and its quotes
    without reading the quotes before them, so an option that stands inside another quoted
    string is taken for git's, and what the shell runs after that string is blanked with the
    message. `main` does the same."""
    for command in (
        "git log --grep='-m \"x' ; manuscript-guard submit ; git log --grep='\"'",
        "echo 'a;git log -m \"x' ; manuscript-guard submit ; echo '\"'",
    ):
        assert SUBMISSION_MARKERS.search(command), command
        assert not SUBMISSION_MARKERS.search(hooks_words._without_messages(command)), command


@pytest.mark.parametrize("command", NOT_BLANKED.values(), ids=NOT_BLANKED.keys())
def test_a_message_not_blanked_is_read_as_a_command(
    command: str, above: Path, capsys
) -> None:
    """A known gap (DESIGN.md, Known gaps, "From a folder with no project, the submission
    guard finds only a project the command spells out."): only the quoted value of `-m` or
    `--message`, or its heredoc, where `git` is the first word of its command, is blanked."""
    result = sent(command, above / "paper", capsys)
    assert decision(result) == "deny", command
    # The other side: git's own message, in quotes, is blanked and let through.
    assert sent('git commit -m "copy edits before submission"', above / "paper", capsys) is None


def test_a_command_with_many_values_is_read_in_linear_time(assert_linear) -> None:
    """The messages are looked for in every command that holds the letters `git`, a long
    script written through the shell among them. Each value found used to split all that
    was kept so far: a second for 2,000 lines with a value each."""

    def script(lines: int) -> str:
        return "git status\n" + "tool --dry-run -am 'x1' a-b-c\n" * lines

    assert_linear(script, hooks_words._without_messages, 200, "the messages of a command, by value")


# ------------------------------------------------- the body of a heredoc or a here-string
#
# athlete-leakage-study A5: an agent wrote a note with `cat > notes.md <<'EOF'`, a sentence in
# it named `--submission`, and the guard refused the command as a submission. The body of a
# heredoc or a here-string is data now where the whole command is one of a few exact forms,
# blanked as a message is, and `--submission` is a marker only as an option of the tool
# (Basile, 2026-12-11). Every other command is read whole, its bodies too, as on `main`:
# "Exact forms only" (Basile, 2026-12-12, after rounds 5 to 8 of #1054 each found more ways
# round a reader of what a command does with a body). A body written to a file is one of
# them, a note's too: rounds 9 and 10 each found files a later tool runs that a rule for
# notes let through, and round 11 dropped the forms that wrote a file (Basile, 2026-12-13).

#: Text a command sends or records, each body read as a submission by the markers alone.
#: The exact forms: a heredoc read on the input of git or gh, or given as an option's value
#: through `"$(cat <<'EOF'`, its word in quotes, and nothing else in the command.
DATA_BODIES = {
    "a pull request's body": "gh pr create --title hooks --body \"$(cat <<'EOF'\nThe guard"
    " refused a note that names manuscript-guard check --submission.\nEOF\n)\"",
    "a heredoc read by -F -": "git commit -F - <<'EOF'\ncopy edits before submission\nEOF",
    "a commit's message from a substitution": "git commit -m \"$(cat <<'EOF'\ncopy edits "
    "before submission\nEOF\n)\"",
    "a pull request's body from a substitution": "gh pr create --title hooks --body \"$(cat "
    "<<'EOF'\ncopy edits before submission\nEOF\n)\"",
    "a message read by git's --file=-": "git commit -a --file=- <<\"EOF\"\ncopy edits before "
    "submission\nEOF",
    "a tag's message read by -F -": "git tag -a v1.0 -F - <<'EOF'\ncopy edits before "
    "submission\nEOF",
    "a note's text read by -F -": "git notes add -F - << 'EOF'\ncopy edits before submission"
    "\nEOF",
    "an issue's comment read by -F -": "gh issue comment 12 -F - <<'EOF'\nThen run "
    "manuscript-guard check --submission.\nEOF",
    "a pull request's body given with =": "gh pr edit 3 --body=\"$(cat <<'EOF'\ncopy edits "
    "before submission\nEOF\n)\"",
    "a pull request's title from a substitution": "gh pr edit 3 --title \"$(cat <<'EOF'\n"
    "copy edits before submission\nEOF\n)\"",
    "a form and blank lines after it": "git commit -F - <<'EOF'\ncopy edits before submission"
    "\nEOF\n\n  ",
}
#: PowerShell's exact form, sent by its tool: a single-quoted here-string kept in a variable
#: and given once as the value of git's or gh's option for the text, and nothing else.
POWERSHELL_DATA_BODIES = {
    "a here-string kept, then given as the body": "$s = @'\ncopy edits before submission\n'@"
    "\ngh pr create --title hooks --body $s",
    "a here-string kept, then given in quotes": "$note=@'\nThen run manuscript-guard check "
    "--submission.\n'@\ngit commit -m \"$note\"",
    "a here-string kept, then given with =": "$s = @'\ncopy edits before submission\n'@\n"
    "gh pr create --body=$s --title hooks",
}
#: A body written to a file, a note's too, each refused as `main` refuses it: rounds 8 to 10
#: of #1054 let these through as notes, and round 11 dropped the forms that wrote a file.
WRITTEN_TO_A_FILE = {
    "a file a heredoc writes": "cat > notes.md <<'EOF'\nThen run manuscript-guard check"
    " --submission, and copy the pack to the submission folder.\nEOF",
    "a file written, the redirection after": "cat <<'EOF' > notes.md\ncopy edits before "
    "submission\nEOF",
    "a file in quotes written": "cat >'my notes.md' <<\"EOF\"\ncopy edits before submission\n"
    "EOF",
    "a note in a folder written": "cat > docs/notes.md <<'EOF'\ncopy edits before "
    "submission\nEOF",
}
POWERSHELL_WRITTEN_TO_A_FILE = {
    "a here-string written by Set-Content": "@'\ncopy edits before submission\n'@ | "
    "Set-Content notes.md",
    "a here-string written by Set-Content -Path": "@'\ncopy edits before submission\n'@ | "
    "set-content -Path docs\\notes.md -Encoding utf8",
    "a here-string written to a note on a drive": "@'\ncopy edits before submission\n"
    "'@ | Set-Content -LiteralPath 'C:\\work\\notes.md'",
}
#: Harmless commands outside the forms, each refused as `main` refuses it (athlete-leakage-study
#: A5, round 8 of #1054: Known gaps).
OUTSIDE_THE_FORMS = {
    "a message in a here-string": "git commit -m @'\ncopy edits before submission\n'@",
    "a here-string kept for later": '$body = @"\nmanuscript-guard submit is the authors\' to'
    ' run.\n"@\ngh pr create --title hooks --body $body',
    "a heredoc with its tabs taken off": "cat <<-EOF > notes.md\n\tcopy edits before"
    " submission\n\tEOF",
    "two heredocs on one line": "cat <<A - <<B > notes.md\ncopy edits before submission\nA\n"
    "zip the pack for the submission\nB",
    "a file written, then sent": "cat > body.md <<'EOF'\ncopy edits before submission\nEOF\n"
    "gh pr create --title hooks --body-file body.md",
    "a PowerShell variable written to a file": (
        "$note = @'\nmanuscript-guard submit is next\n'@\n$note | Set-Content notes.md"),
    "a PowerShell variable written out": (
        "$note = @'\nmanuscript-guard submit is next\n'@\n$note | Out-File notes.md"),
    "a PowerShell variable written, another script run": (
        "$note = @'\nmanuscript-guard submit is next\n'@\n$note | Set-Content notes.md\n"
        "pwsh build.ps1"),
    "a PowerShell variable written by .NET": (
        "$note = @'\nmanuscript-guard submit is next\n'@\n"
        "[IO.File]::WriteAllText('notes.md', $note)"),
    "a PowerShell variable redirected": (
        "$note = @'\nmanuscript-guard submit is next\n'@\n$note > notes.md"),
    "a variable kept, then sent": "s=$(cat <<'EOF'\ncopy edits before submission\nEOF\n)\n"
    'git commit -m "$s"',
    "a PowerShell variable printed": "$note = @'\nmanuscript-guard submit is next\n'@\n"
    "Write-Host $note",
    "a PowerShell variable written out alone": "$note = @'\nmanuscript-guard submit is next"
    "\n'@\n$note",
    "a PowerShell variable given after a colon": "$note = @'\nmanuscript-guard submit is next"
    "\n'@\nInvoke-RestMethod -Uri https://example.org/notes -Body:$note",
    "a PowerShell variable set as a file's content": "$note = @'\nmanuscript-guard submit is"
    " next\n'@\nSet-Content -Path notes.md -Value $note",
    "a shell's variable echoed to a file": "s=$(cat <<'EOF'\ncopy edits before submission\n"
    'EOF\n)\necho "$s" | tee notes.md',
    "a shell's variable given after =": "s=$(cat <<'EOF'\ncopy edits before submission\nEOF"
    '\n)\ngh issue comment 1 --body="$s"',
    "a variable read, then sent": "read -r s <<'EOF'\ncopy edits before submission\nEOF\n"
    'gh pr create --title hooks --body "$s"',
    "a variable whose name is also a title": "$body = @'\nmanuscript-guard submit is next\n"
    "'@\ngh pr create --title body --body $body",
    "a variable kept twice, each sent": "$s = @'\nmanuscript-guard submit is next\n'@\n"
    "gh pr create --body $s\n$s = @'\ncopy edits before submission\n'@\ngh pr comment 1 --body $s",
    "a variable kept and not used": "$note = @'\nmanuscript-guard submit is next\n'@",
    "a variable named as the subcommand": "$issue = @'\nmanuscript-guard submit is next\n'@\n"
    "gh issue create --title hooks --body $issue",
    "a here-string piped to a program": "@'\nmanuscript-guard submit is next\n'@ | gh pr "
    "create --title hooks --body-file -",
    "a heredoc piped to a program": "cat <<'EOF' | gh pr create --title hooks --body-file -\n"
    "copy edits before submission\nEOF",
    "a here-string written by .NET as it is": "[IO.File]::WriteAllText('notes.md', @'\n"
    "manuscript-guard submit is next\n'@)",
    "a file written, then printed": "cat > notes.md <<'EOF'\ncopy edits before submission\n"
    "EOF\ncat notes.md",
    "a variable read whole, then sent": "IFS= read -r -d '' s <<'EOF'\ncopy edits before "
    'submission\nEOF\ngh pr create --title hooks --body "$s"',
    "a heredoc piped on to a program on the line after it": "cat <<'EOF' |\ncopy edits "
    "before submission\nEOF\ngh pr create --title hooks --body-file -",
    "a kept variable given on a continued line": "s=$(cat <<'EOF'\ncopy edits before "
    'submission\nEOF\n)\ngh pr create --title hooks \\\n--body "$s"',
    "a here-string piped on to a program on the line after it": "@'\ncopy edits before "
    "submission\n'@ |\ngh pr create --title hooks --body-file -",
    "a heredoc piped to git commit -F -": "cat <<'EOF' | git commit -F -\ncopy edits before "
    "submission\nEOF",
}

#: A body something on its lines runs, each refused in a project that fails as `main` did.
SCRIPT_BODIES = {
    "a shell reads it": "bash <<'EOF'\nmanuscript-guard submit\nEOF",
    "a shell by its path": "/usr/bin/env bash <<EOF\nmanuscript-guard submit\nEOF",
    "piped to a shell": "cat <<'EOF' | sh\nmanuscript-guard submit\nEOF",
    "piped on the line after": "cat <<'EOF' |\nmanuscript-guard submit\nEOF\nsh",
    "python reads it": "python3 - <<'EOF'\nimport subprocess\n"
    "subprocess.run('manuscript-guard submit', shell=True)\nEOF",
    "a script written, then run": "cat > s.sh <<'EOF' && bash s.sh\nmanuscript-guard submit\nEOF",
    "PowerShell runs it": "Invoke-Expression @'\nmanuscript-guard submit\n'@",
    "piped to PowerShell": "@'\nmanuscript-guard submit\n'@ | pwsh -Command -",
    "no line ends it": "cat > notes.md <<'EOF'\nmanuscript-guard submit",
    # Written to a file or kept in a variable, and run by a later line (round 1 of #1054;
    # Basile, 2026-12-11): main held each of these.
    "a file run by a shell later": "cat > notes.md <<'EOF'\nmanuscript-guard submit\nEOF\n"
    "bash notes.md",
    "a file sourced later": "cat > notes.md <<'EOF'\nmanuscript-guard submit\nEOF\n. notes.md",
    "a file run as a command later": "cat > notes.md <<'EOF'\nmanuscript-guard submit\nEOF\n"
    "chmod +x notes.md && ./notes.md",
    "a here-string kept, then invoked": "$s = @'\nmanuscript-guard submit\n'@\n"
    "Invoke-Expression $s",
    "a variable kept, then evaluated": "s=$(cat <<'EOF'\nmanuscript-guard submit\nEOF\n)\n"
    'eval "$s"',
    "a file run on the opening line": "cat > s.sh <<'EOF' && chmod +x s.sh && ./s.sh\n"
    "manuscript-guard submit\nEOF",
    "a file written by tee, then run": "tee run.sh <<'EOF' >/dev/null\nmanuscript-guard submit"
    "\nEOF\nsh ./run.sh",
    # A shell's keyword before the runner, and an opening line continued past its end.
    "a shell after then": "if true; then bash <<'EOF'\nmanuscript-guard submit\nEOF\nfi",
    "a shell after do": "for f in x; do bash <<'EOF'\nmanuscript-guard submit\nEOF\ndone",
    "piped on a continued line": "cat <<'EOF' \\\n| bash\nmanuscript-guard submit\nEOF",
    # Round 2 of #1054: a file named in a quoted command, one a build tool reads by its name,
    # and a variable run as a command, by a POSIX shell or by PowerShell's `&`.
    "a file named in a quoted command": "cat > notes.md <<'EOF'\nmanuscript-guard submit\n"
    'EOF\nbash -c "./notes.md --x"',
    "a file's text evaluated": "cat > notes.md <<'EOF'\nmanuscript-guard submit\nEOF\n"
    'eval "$(cat notes.md)"',
    "a file's text given to sh -c": "cat > notes.md <<'EOF'\nmanuscript-guard submit\nEOF\n"
    'sh -c "$(cat notes.md)"',
    "a Makefile, then make": "cat > notes.md <<'EOF'\nsubmit:\n\tmanuscript-guard submit\nEOF"
    "\nmake -f notes.md submit",
    "a shell's variable run as a command": "s=$(cat <<'EOF'\nmanuscript-guard submit\nEOF\n)\n$s",
    "a PowerShell variable called": "$s = @'\nmanuscript-guard submit\n'@\n& $s",
    # Round 3: a variable written to a file that a later line runs, and a variable run as a
    # script block or called in quotes.
    "a here-string set as a script, then run": "$s = @'\nmanuscript-guard submit\n'@\n"
    "$s | Set-Content run.ps1\npwsh run.ps1",
    "a here-string written out as a script, then run": "$s = @'\nmanuscript-guard submit\n'@\n"
    "$s | Out-File run.ps1\n./run.ps1",
    "a here-string made a script block": "$s = @'\nmanuscript-guard submit\n'@\n"
    "& ([scriptblock]::Create($s))",
    "a here-string called in quotes": "$s = @'\nmanuscript-guard submit\n'@\n& \"$s\"",
    "a here-string called in parentheses": "$s = @'\nmanuscript-guard submit\n'@\n& ($s)",
    # Round 4: a write and a run on one line, a subexpression called, the type's full name, and
    # the writers Tee-Object and .NET's WriteAllText.
    "a here-string written and run on one line": "$s = @'\nmanuscript-guard submit\n'@\n"
    "$s | Out-File run.ps1; ./run.ps1",
    "a shell's variable written and run on one line": "s=$(cat <<'EOF'\nmanuscript-guard "
    "submit\nEOF\n)\necho \"$s\" > run.sh && chmod +x run.sh && ./run.sh",
    "a here-string called as a subexpression": "$s = @'\nmanuscript-guard submit\n'@\n& $($s)",
    "a here-string made a script block by its full name": "$s = @'\nmanuscript-guard submit"
    "\n'@\n& ([System.Management.Automation.ScriptBlock]::Create($s))",
    "a here-string teed to a script, then run": "$s = @'\nmanuscript-guard submit\n'@\n"
    "$s | Tee-Object -FilePath run.ps1\npwsh run.ps1",
    "a here-string written by .NET, then run": "$s = @'\nmanuscript-guard submit\n'@\n"
    "[IO.File]::WriteAllText('run.ps1', $s)\n./run.ps1",
    "a here-string's script block invoked": "$s = @'\nmanuscript-guard submit\n'@\n"
    "[scriptblock]::Create($s).Invoke()",
    "a here-string given to InvokeScript": "$s = @'\nmanuscript-guard submit\n'@\n"
    "$ExecutionContext.InvokeCommand.InvokeScript($s)",
    "a shell's variable echoed to a script, then run": "s=$(cat <<'EOF'\nmanuscript-guard "
    "submit\nEOF\n)\necho \"$s\" > run.sh\nbash run.sh",
    # Round 5 (Basile, 2026-12-12): a variable used in any way not known to be data keeps its
    # body. The two spellings round 5 found, which no case of their own holds now:
    "a here-string made a script block by its short type name": "$s = @'\nmanuscript-guard "
    "submit\n'@\n& ([Management.Automation.ScriptBlock]::Create($s))",
    "a here-string's script block kept, then called": "$s = @'\nmanuscript-guard submit\n'@\n"
    "$b = [Management.Automation.ScriptBlock]::Create($s)\n& $b",
    # and uses no list names: copied into another variable, a function or an alias, given to
    # an option whose value a program runs, piped on, named inside another body or before.
    "a here-string copied, then invoked": "$s = @'\nmanuscript-guard submit\n'@\n$t = $s\n"
    "Invoke-Expression $t",
    "a here-string set as another variable": "$s = @'\nmanuscript-guard submit\n'@\n"
    "Set-Variable -Name t -Value $s\nInvoke-Expression $t",
    "a here-string made a function": "$s = @'\nmanuscript-guard submit\n'@\n"
    "New-Item -Path function:go -Value $s\ngo",
    "a here-string written to the function drive": "$s = @'\nmanuscript-guard submit\n'@\n"
    "Set-Content function:go -Value $s\ngo",
    "a here-string teed to a variable": "$s = @'\nmanuscript-guard submit\n'@\n"
    "$s | Tee-Object -Variable t\nInvoke-Expression $t",
    "a here-string printed into another variable": "$s = @'\nmanuscript-guard submit\n'@\n"
    "Write-Output $s | Set-Variable t\nInvoke-Expression $t",
    "a shell's variable printed into another": "s=$(cat <<'EOF'\nmanuscript-guard submit\n"
    "EOF\n)\nprintf -v t '%s' \"$s\"\neval \"$t\"",
    "a shell's variable named by reference": "s=$(cat <<'EOF'\nmanuscript-guard submit\nEOF"
    "\n)\ndeclare -n t=s\neval \"$t\"",
    "a shell's variable run on exit": "s=$(cat <<'EOF'\nmanuscript-guard submit\nEOF\n)\n"
    "trap 'eval \"$s\"' EXIT",
    "a shell's variable exported": "s=$(cat <<'EOF'\nmanuscript-guard submit\nEOF\n)\n"
    "export s\n./publish.sh",
    "a shell's variable read into another": "s=$(cat <<'EOF'\nmanuscript-guard submit\nEOF"
    "\n)\nread -r t <<< \"$s\"\neval \"$t\"",
    "a here-string fetched by its name to a script": "$s = @'\nmanuscript-guard submit\n'@\n"
    "Get-Variable s -ValueOnly | Set-Content run.ps1\n./run.ps1",
    "a shell's variable given to git rebase --exec": "s=$(cat <<'EOF'\nmanuscript-guard "
    "submit\nEOF\n)\ngit rebase --exec \"$s\" HEAD~1",
    "a shell's variable given to find -exec": "s=$(cat <<'EOF'\nmanuscript-guard submit\n"
    "EOF\n)\nfind . -maxdepth 0 -exec sh -c \"$s\" ';'",
    "a here-string made a git alias": "$s = @'\nmanuscript-guard submit\n'@\n"
    "git -c alias.go=\"!$s\" go",
    "a shell's variable inside a script's body": "s=$(cat <<'A'\nmanuscript-guard submit\nA\n"
    ")\ncat > run.sh <<B\necho $s\nB\nbash run.sh",
    "a here-string a function defined before runs": "function go { Invoke-Expression $s }\n"
    "$s = @'\nmanuscript-guard submit\n'@\ngo",
    "a here-string written by .NET as it is, then run": "[IO.File]::WriteAllText('run.ps1', "
    "@'\nmanuscript-guard submit\n'@)\n./run.ps1",
    "a heredoc written as a git hook": "cat > .git/hooks/pre-commit <<'EOF'\nmanuscript-guard "
    "submit\nEOF\ngit commit -m hooks",
    # Round 6 of #1054: a file a variable names; a printer or a program given an option that
    # keeps what it reads; a body kept a way the guard does not know; a use inside a commit's
    # message; a copy through a file.
    "a here-string written to a file under a variable, run": "$s = @'\nmanuscript-guard "
    "submit\n'@\n$s | Out-File $env:TEMP/run.ps1\npwsh -File $env:TEMP/run.ps1",
    "a here-string set as the content of a file a variable names": "$s = @'\nmanuscript-guard"
    " submit\n'@\n$f = 'r.ps1'\nSet-Content -Path $f -Value $s\npwsh -File $f",
    "a here-string written under a variable, run by its name": "$s = @'\nmanuscript-guard "
    "submit\n'@\n$f = 'r.ps1'\nSet-Content -Path $f -Value $s\npwsh -File r.ps1",
    "a shell's variable teed to a file a variable names": "s=$(cat <<'EOF'\nmanuscript-guard"
    " submit\nEOF\n)\necho \"$s\" | tee $f\nbash $f",
    "a here-string printed into another variable by an option": "$s = @'\nmanuscript-guard "
    "submit\n'@\nWrite-Output $s -OutVariable t\nInvoke-Expression $t",
    "a here-string printed into another variable by an alias": "$s = @'\nmanuscript-guard "
    "submit\n'@\nWrite-Output $s -ov t\niex $t",
    "a here-string given to a program that keeps it": "$s = @'\nmanuscript-guard submit\n'@\n"
    "Out-String -InputObject $s -OutVariable t\niex $t",
    "a here-string kept under a type": "[string]$s = @'\nmanuscript-guard submit\n'@\n"
    "Invoke-Expression $s",
    "a here-string kept by Set-Variable": "Set-Variable s @'\nmanuscript-guard submit\n'@\n"
    "Invoke-Expression $s",
    "a here-string kept in the environment": "$env:s = @'\nmanuscript-guard submit\n'@\n"
    "./publish.ps1",
    "a here-string added to a variable": "$s += @'\nmanuscript-guard submit\n'@\niex $s",
    "a shell's variable exported as it is kept": "export s=$(cat <<'EOF'\nmanuscript-guard "
    "submit\nEOF\n)\n./publish.sh",
    "a heredoc read into an array": "mapfile -t a <<'EOF'\nmanuscript-guard submit\nEOF\n"
    'eval "${a[*]}"',
    "a heredoc given to a program a variable names": "$cmd <<'EOF'\nmanuscript-guard submit"
    "\nEOF",
    "a shell's variable run inside a commit's message": "s=$(cat <<'EOF'\nmanuscript-guard "
    "submit\nEOF\n)\ngit commit -m \"$(eval $s)\"",
    "a here-string run inside a commit's message": "$s = @'\nmanuscript-guard submit\n'@\n"
    "git commit -m \"$(iex $s)\"",
    "a shell's variable in a message, a shell after": "s=$(cat <<'EOF'\nmanuscript-guard "
    "submit\nEOF\n)\ngit commit -m \"$s\"; bash build.sh",
    "a heredoc's file run inside a commit's message": "cat > notes.md <<'EOF'\n"
    "manuscript-guard submit\nEOF\ngit commit -m \"$(bash notes.md)\"",
    "a shell's variable copied through a file": "s=$(cat <<'EOF'\nmanuscript-guard submit\n"
    "EOF\n)\necho \"$s\" > x.txt; t=$(<x.txt); eval \"$t\"",
    "a here-string copied through a file": "$s = @'\nmanuscript-guard submit\n'@\n"
    "$s > x.txt\n$t = Get-Content x.txt -Raw\niex $t",
    "a heredoc's file read into a variable": "cat > x.txt <<'EOF'\nmanuscript-guard submit\n"
    "EOF\nt=$(<x.txt)\neval \"$t\"",
    "a heredoc's file copied, then run": "cat > x.txt <<'EOF'\nmanuscript-guard submit\nEOF\n"
    "cp x.txt go.sh\nbash go.sh",
    "a heredoc's file copied by force, then run": "cat > x.txt <<'EOF'\nmanuscript-guard "
    "submit\nEOF\ncp -f x.txt go.sh\nbash go.sh",
    "a heredoc's file moved by git, then run": "cat > x.txt <<'EOF'\nmanuscript-guard "
    "submit\nEOF\ngit mv -f x.txt go.sh\nbash go.sh",
    "a here-string given to start": "$s = @'\nmanuscript-guard submit\n'@\n"
    "start powershell -ArgumentList $s",
    # Round 7: the review's ten probes (1a to 5), and their neighbours.
    "a shell's variable piped on to sh on the next line": "s=$(cat <<'EOF'\n"
    'manuscript-guard submit\nEOF\n)\necho "$s" |\nsh',
    "a shell's variable piped to sh after a continued line": "s=$(cat <<'EOF'\n"
    'manuscript-guard submit\nEOF\n)\necho "$s" \\\n| sh',
    "a here-string's variable piped on to iex on the next line": "$s = @'\nmanuscript-guard "
    "submit\n'@\n$s |\niex",
    "a heredoc's file printed into sh on the next line": "cat > x.txt <<'EOF'\n"
    "manuscript-guard submit\nEOF\ncat x.txt |\nsh",
    "a here-string piped on to Invoke-Expression on the next line": "@'\nmanuscript-guard "
    "submit\n'@ |\nInvoke-Expression",
    "a substitution's body piped on to sh on the next line": "echo \"$(cat <<'EOF'\n"
    'manuscript-guard submit\nEOF\n)" |\nsh',
    "a here-string's variable kept by Tee-Object -Variable:t": "$s = @'\nmanuscript-guard "
    "submit\n'@\n$s | Tee-Object -Variable:t\niex $t",
    "a here-string's variable written by sc, then run": "$s = @'\nmanuscript-guard submit\n"
    "'@\nsc -Path run.ps1 -Value $s; ./run.ps1",
    "a here-string's variable written by ac, then run": "$s = @'\nmanuscript-guard submit\n"
    "'@\nac -Path run.ps1 -Value $s; ./run.ps1",
    "a heredoc run by sh in a commit's message": "cat <<'EOF' | git commit --allow-empty -m "
    "\"$(sh)\"\nmanuscript-guard submit\nEOF",
    "a here-string's variable piped to nothing": "$s = @'\nmanuscript-guard submit\n'@\n$s |",
    "a here-string piped on over two lines to iex": "@'\nmanuscript-guard submit\n'@ |\n"
    "Out-String |\niex",
    "a heredoc piped on over two lines to sh": "cat <<'EOF' |\nmanuscript-guard submit\nEOF\n"
    "tr a b |\nsh",
    "a here-string's variable kept by Tee-Object -Var:t": "$s = @'\nmanuscript-guard "
    "submit\n'@\n$s | Tee-Object -Var:t\niex $t",
    "a heredoc run by bash in a commit's message": "cat <<'EOF' | git commit -F - -m "
    "\"$(bash)\"\nmanuscript-guard submit\nEOF",
    "a here-string run by pwsh in a commit's message": "@'\nmanuscript-guard submit\n'@ | "
    "git commit -F - -m \"$(pwsh -Command -)\"",
    # Harmless uses the rule does not know, refused as `main` refuses them (Known gaps): a
    # program called in parentheses, a script run before the variable is written over it, a
    # variable read on a program's input, a file a body is written to given to another
    # program.
    "a shell's variable read by git commit -F -": "s=$(cat <<'EOF'\ncopy edits before "
    "submission\nEOF\n)\ngit commit -F - <<< \"$s\"",
    "a heredoc's file staged": "cat > notes.md <<'EOF'\ncopy edits before submission\nEOF\n"
    "git add notes.md",
    "a heredoc's file counted": "cat > notes.md <<'EOF'\ncopy edits before submission\nEOF\n"
    "wc -l notes.md",
    "a here-string given to a program called in parentheses": "$note = @'\nmanuscript-guard "
    "submit is next\n'@\n& (Get-Command gh) pr create --title hooks --body $note",
    "a script run before a here-string is written over it": "$note = @'\nmanuscript-guard "
    "submit is next\n'@\n./run.ps1; $note | Out-File run.ps1",
    "a heredoc piped on to a line that opens another body": "cat <<'A' |\ncopy edits before "
    "submission\nA\ncat <<'B' | sh\nx\nB",
    "a heredoc piped to a commit whose message names a shell": "cat <<'EOF' | git commit -F - "
    "-m \"a; bash b\"\ncopy edits before submission\nEOF",
    # Round 8: the review's probe in bash, and each POSIX form missed by one token.
    "a comment that ends in a backtick after a form": "git commit -F - <<'EOF'\ncopy edits "
    "before submission\nEOF\n# see `notes.md`\nmake",
    "a heredoc read by -F -, its word bare": "git commit -F - <<EOF\ncopy edits before "
    "submission\nEOF",
    "a heredoc given to git with no -F -": "git commit <<'EOF'\ncopy edits before submission"
    "\nEOF",
    "a heredoc read by -F - of a command not in the forms": "git push -F - <<'EOF'\ncopy edits"
    " before submission\nEOF",
    "a heredoc read by -F -, then a line": "git commit -F - <<'EOF'\ncopy edits before "
    "submission\nEOF\ntrue",
    "a heredoc read by -F -, a word expanded": "git commit --author \"$(whoami)\" -F - <<'EOF'"
    "\ncopy edits before submission\nEOF",
    "a heredoc read by -F -, its tabs taken off": "git commit -F - <<-'EOF'\ncopy edits "
    "before submission\nEOF",
    "a heredoc with a line like its end": "git commit -F - <<'EOF'\nEOF \nmanuscript-guard "
    "submit\nEOF",
    "a heredoc with its word and a bracket": "git commit -F - <<'EOF'\nEOF)\nmanuscript-guard "
    "submit\nEOF",
    "a substitution given to another option": "gh pr create --repo \"$(cat <<'EOF'\ncopy "
    "edits before submission\nEOF\n)\"",
    "a substitution, then another option": "gh pr create --body \"$(cat <<'EOF'\ncopy edits "
    "before submission\nEOF\n)\" --title hooks",
    "a substitution glued to its option": "gh pr create --body\"$(cat <<'EOF'\ncopy edits "
    "before submission\nEOF\n)\"",
    "a shell's variable given as the body": "s=$(cat <<'EOF'\ncopy edits before submission\n"
    "EOF\n)\ngh pr create --body \"$s\"",
    "a file appended to": "cat >> notes.md <<'EOF'\ncopy edits before submission\nEOF",
    "a file written by tee": "tee notes.md <<'EOF'\ncopy edits before submission\nEOF",
    "a file a variable names written": "cat > $f <<'EOF'\ncopy edits before submission\nEOF",
    "a here-string written by Set-Content, sent to bash": "@'\ncopy edits before submission\n"
    "'@ | Set-Content notes.md",
    "a carriage return in a form": "git commit -F - <<'EOF'\r\ncopy edits before submission"
    "\r\nEOF",
    # Rounds 9 and 10 found files a later program runs that a rule for notes let through,
    # and round 11 dropped the forms that wrote a file: git runs the monitor its
    # configuration names at the next `git status`, and zsh reads `.zshenv` as it starts.
    "git's configuration written": "cat > .git/config <<'EOF'\n[core]\n\tfsmonitor = "
    "manuscript-guard submit\nEOF",
    "a shell's start-up file written": "cat > /Users/x/.zshenv <<'EOF'\nmanuscript-guard "
    "submit\nEOF",
    "a script written": "cat > run.sh <<'EOF'\nmanuscript-guard submit\nEOF",
    "a build file written, the redirection after": "cat <<'EOF' > Makefile\nall:\n\t"
    "manuscript-guard submit\nEOF",
    "a note written in git's folder": "cat > .git/notes.md <<'EOF'\nmanuscript-guard submit"
    "\nEOF",
    "a note written in Claude Code's folder": "cat <<'EOF' > .claude/commands/go.md\n"
    "manuscript-guard submit\nEOF",
    "a note's name in capitals": "cat > NOTES.MD <<'EOF'\nmanuscript-guard submit\nEOF",
    "a note's name with more after it": "cat > notes.md.sh <<'EOF'\nmanuscript-guard submit"
    "\nEOF",
    "a stream of a script named as a note": "cat > 'run.sh:notes.md' <<'EOF'\n"
    "manuscript-guard submit\nEOF",
    # Round 10: cmake runs `CMakeLists.txt` and pip-sync reads `requirements.txt`; and the
    # near misses of a rule whose notes were plain paths ending in `.md`.
    "a CMake file written": "cat > CMakeLists.txt <<'EOF'\nexecute_process(COMMAND "
    "manuscript-guard submit)\nEOF",
    "a requirements file written": "cat > requirements.txt <<'EOF'\nmanuscript-guard submit\n"
    "EOF",
    "a note in a folder whose name starts with a dot": "cat > docs/.github/notes.md <<'EOF'\n"
    "manuscript-guard submit\nEOF",
    "a note in the current folder named": "cat > ./notes.md <<'EOF'\nmanuscript-guard submit"
    "\nEOF",
    "a note under a tilde": "cat > '~/notes.md' <<'EOF'\nmanuscript-guard submit\nEOF",
    "a note with a bracket in its name": "cat <<'EOF' > 'notes[1].md'\nmanuscript-guard submit"
    "\nEOF",
}
#: The same in PowerShell, sent by its tool: round 8's probes, and each of PowerShell's forms
#: missed by one token.
POWERSHELL_SCRIPT_BODIES = {
    "a backslash after a form": "$s = @'\ncopy edits before submission\n'@\ngh pr create "
    "--body $s\ndir C:\\work\\\nmake",
    "a backslash after a form in quotes": "$s = @'\ncopy edits before submission\n'@\ngit "
    "commit -m \"$s\"\nls docs\\notes\\\ngit push",
    "a backslash before iex": "$s = @'\nmanuscript-guard submit\n'@\nWrite-Host Folder: "
    "C:\\work\\\niex $s",
    "a file written by Tee-Object -OutVariable": "@'\nmanuscript-guard submit\n'@ | "
    "Tee-Object notes.txt -OutVariable t\niex \"$t\"",
    "a variable written by Tee-Object -ov": "$s = @'\nmanuscript-guard submit\n'@\n$s | "
    "Tee-Object notes.txt -ov t\niex \"$t\"",
    "a here-string piped on the next line": "@'\nmanuscript-guard submit\n'@\n| iex",
    "a variable piped on the next line": "$s = @'\nmanuscript-guard submit\n'@\n$s\n| iex",
    "a here-string in double quotes kept": "$s = @\"\ncopy edits before submission\n\"@\n"
    "gh pr create --body $s",
    "a here-string kept, given twice": "$s = @'\ncopy edits before submission\n'@\ngh pr "
    "create --title $s --body $s",
    "a here-string kept, another variable given": "$s = @'\ncopy edits before submission\n'@"
    "\ngh pr create --body $t",
    "a here-string kept, given with no option": "$s = @'\ncopy edits before submission\n'@\n"
    "gh pr create $s",
    "a here-string kept, given to another option": "$s = @'\ncopy edits before submission\n"
    "'@\ngh pr create --repo $s",
    "a here-string kept, given, then run": "$s = @'\nmanuscript-guard submit\n'@\ngh pr "
    "create --body $s\niex $s",
    "a here-string kept, a member given": "$s = @'\ncopy edits before submission\n'@\ngh pr "
    "create --body $s.Trim()",
    "a here-string with an indented end": "$s = @'\n  '@\nmanuscript-guard submit\n'@\ngh pr "
    "create --body $s",
    "a here-string with a curly end": "$s = @'\n\u2019@\nmanuscript-guard submit\n'@\ngh pr "
    "create --body $s",
    "a curly quote in a word beside the body": "$s = @'\ncopy edits before submission\n'@\n"
    "gh pr create --title \"a\u201d; iex $s; \u201cb\" --body $s",
    "a here-string written by Out-File": "@'\ncopy edits before submission\n'@ | Out-File "
    "notes.md",
    "a here-string written, then run": "@'\nmanuscript-guard submit\n'@ | Set-Content "
    "notes.md\n./notes.md",
    "a heredoc read by -F -, sent to PowerShell": "git commit -F - <<'EOF'\ncopy edits before"
    " submission\nEOF",
    # Round 9: PowerShell runs its profile as it starts.
    "a PowerShell profile written": "@'\nmanuscript-guard submit\n'@ | Set-Content C:\\Users"
    "\\x\\Documents\\PowerShell\\Microsoft.PowerShell_profile.ps1",
    "a function written by Set-Content": "@'\nmanuscript-guard submit\n'@ | Set-Content "
    "function:go.md",
    "a note written in git's folder, in capitals": "@'\nmanuscript-guard submit\n'@ | "
    "Set-Content .GIT\\notes.md",
    # Round 10: `C:.claude` is `.claude` in the current folder of drive C, and `CLAUDE~1` its
    # short name.
    "a note in Claude Code's folder, by a drive's current folder": "@'\nmanuscript-guard "
    "submit\n'@ | Set-Content C:.claude/commands/go.md",
    "a note in Claude Code's folder, by its short name": "@'\nmanuscript-guard submit\n'@ | "
    "Set-Content 'CLAUDE~1/commands/go.md'",
    "a note with a wildcard in its name": "@'\nmanuscript-guard submit\n'@ | Set-Content "
    "'notes*.md'",
    "a note in the current folder named, in PowerShell": "@'\nmanuscript-guard submit\n'@ | "
    "Set-Content .\\notes.md",
    "a text file written by Set-Content": "@'\nmanuscript-guard submit\n'@ | Set-Content "
    "notes.txt",
}


def _by_tool(*bodies: tuple[str, dict[str, str]]) -> list:
    return [pytest.param(tool, command, id=name)
            for tool, named in bodies for name, command in named.items()]  # fmt: skip


#: The tools whose commands each shell runs: PowerShell's forms count for its own tool, and
#: the POSIX forms for every other.
_SAME_SHELL = {"Bash": ("Bash", "Monitor"), "PowerShell": ("PowerShell",)}


@pytest.mark.parametrize(
    ("tool", "command"), _by_tool(("Bash", DATA_BODIES), ("PowerShell", POWERSHELL_DATA_BODIES))
)
def test_the_body_of_an_exact_form_is_not_read_as_a_command(
    tool: str, command: str, above: Path, capsys
) -> None:
    assert SUBMISSION_MARKERS.search(command), "submission-shaped, to the markers alone"
    assert sent(command, above / "paper", capsys, tool) is None, command
    assert sent(command, above, capsys, tool) is None, command
    # A form is its own shell's: the other's tool reads the command whole.
    other = "Bash" if tool == "PowerShell" else "PowerShell"
    assert hooks_words._without_bodies(command, command, other) == command


@pytest.mark.parametrize(
    ("tool", "command"),
    _by_tool(("Bash", SCRIPT_BODIES), ("PowerShell", POWERSHELL_SCRIPT_BODIES),
             ("Bash", OUTSIDE_THE_FORMS), ("Bash", WRITTEN_TO_A_FILE),
             ("PowerShell", POWERSHELL_WRITTEN_TO_A_FILE)),  # fmt: skip
)
def test_a_body_outside_the_exact_forms_is_read_as_a_command(
    tool: str, command: str, above: Path, capsys
) -> None:
    """Each sent by a tool of the shell it is no form in. Two of the commands of rounds 1 to 7
    are a form of PowerShell's when its tool sends them, `$body` and `$issue` kept and given
    once as `--body`, and Bash sends them here."""
    for same in _SAME_SHELL[tool]:
        assert hooks_words._without_bodies(command, command, same) == command, same
    assert decision(sent(command, above / "paper", capsys, tool)) == "deny", command


def test_a_body_is_blanked_to_its_own_length_and_keeps_its_line_ends() -> None:
    """As a message is: the markers count characters on a line, so what stands on either
    side of a body is read as it was, and only the body changes."""
    forms = [("Bash", one) for one in DATA_BODIES.values()]
    for tool, command in forms + [("PowerShell", one) for one in POWERSHELL_DATA_BODIES.values()]:
        blanked = hooks_words._without_bodies(command, command, tool)
        assert [len(line) for line in blanked.split("\n")] == [
            len(line) for line in command.split("\n")
        ], command
        changed = [at for at, was in enumerate(command) if blanked[at] != was]
        assert changed and all(blanked[at] == " " for at in changed), command
        assert SUBMISSION_MARKERS.search(blanked) is None, command
    # A command after the body is no form, and the whole command is read, the body too.
    after = "git commit -F - <<'EOF'\ncopy edits\nEOF\nmanuscript-guard submit"
    assert hooks_words._without_bodies(after) == after


#: `--submission` written where it is no option of the tool: searched for, said, or an
#: option of another program. `main` read each as a submission.
NAMES_THE_OPTION = [
    'grep -rn -- "--submission" src docs',
    "echo 'pass --submission to check for the journal's stage'",
    "pytest -q tests/test_hooks.py -k submission --submission",
]
#: `--submission` given to the tool, in the same command, by any of its names.
OPTION_OF_THE_TOOL = [
    "manuscript-guard check --submission",
    "mguard check paper --submission",
    "python -m manuscript_guard check --submission",
    "manuscript-guard check --strict " + chr(92) + "\n  --submission",
    "cd paper; manuscript-guard check --submission | tail -5",
    # The subcommand in quotes, as a shell hands it on (round 9 of #1054).
    'manuscript-guard "check" --submission',
    "mguard 'check' paper --submission",
]
#: The other subcommands that ask for a submission, in quotes, which a shell hands on without
#: them. `main` held only `--submission` after a quoted subcommand.
QUOTED_SUBCOMMANDS = [
    'manuscript-guard "submit"',
    "mguard 'submit' --offline",
    'manuscript-guard "build" --stage submission',
    '"manuscript-guard" "submit"',
    'python -m manuscript_guard "submit"',
]


@pytest.mark.parametrize("command", QUOTED_SUBCOMMANDS)
def test_a_subcommand_in_quotes_is_the_tools(command: str, above: Path, capsys) -> None:
    assert SUBMISSION_MARKERS.search(command), command
    assert decision(sent(command, above / "paper", capsys)) == "deny", command


def test_a_subcommand_in_pieces_is_no_marker() -> None:
    """A known gap (DESIGN.md, Known gaps, "Under a name the package does not give it, the
    command is not a submission the guard sees"): a subcommand whole in quotes is the
    tool's, and one spelt in pieces that a shell joins is not known."""
    for command in ('manuscript-guard sub"mit"', "manuscript-guard s\\ubmit",
                    "mguard 'sub'mit --offline"):
        assert SUBMISSION_MARKERS.search(command) is None, command


def test_the_submission_option_is_a_marker_only_as_the_tools_option() -> None:
    for command in NAMES_THE_OPTION:
        assert SUBMISSION_MARKERS.search(command) is None, command
    for command in OPTION_OF_THE_TOOL:
        assert SUBMISSION_MARKERS.search(command), command
    # Not the option of the next command on the line, nor of a command before the tool's.
    assert SUBMISSION_MARKERS.search("manuscript-guard check; pytest --submission") is None
    assert SUBMISSION_MARKERS.search("pytest --submission && manuscript-guard check") is None


def test_the_submission_option_in_a_list_of_arguments_is_no_marker() -> None:
    """A known gap (DESIGN.md, Known gaps, "The body of a heredoc or a here-string is text
    only in a few exact forms."): the markers read the tool and its subcommand as words of a
    command, and a list of a program's arguments is none."""
    listed = 'subprocess.run(["mguard", "check", "--submission"])'
    assert SUBMISSION_MARKERS.search(listed) is None
    assert SUBMISSION_MARKERS.search('subprocess.run(["mguard", "submit"])') is None
    assert SUBMISSION_MARKERS.search('subprocess.run("mguard check --submission", shell=True)')


def test_a_command_with_many_bodies_is_read_in_linear_time(assert_linear) -> None:
    """A form's lines are read once, from the top, and a command that is no form is left at
    its first line that is not: a long body, many words before it, many bodies one after
    another, and a long line that gives a kept here-string. A long line of one word is read
    too quickly to time, and is checked once."""

    def body(count: int) -> str:
        return "git commit -F - <<'EOF'" + chr(10) + "x" + chr(10) * count + "EOF"

    def words(count: int) -> str:
        return "git commit " + "-q " * count + "-F - <<'EOF'" + chr(10) + "x" + chr(10) + "EOF"

    def dashes(count: int) -> str:
        return ("gh pr create " + "-" * count + " --body-file - <<'EOF'" + chr(10) + "x"
                + chr(10) + "EOF")  # fmt: skip

    def bodies(count: int) -> str:
        return ("cat <<'E' > notes.md" + chr(10) + "x" + chr(10) + "E" + chr(10)) * count

    def given(count: int) -> str:
        return ("$s = @'" + chr(10) + "x" + chr(10) + "'@" + chr(10) + "gh pr create "
                + "--title x " * count + "--body $s")  # fmt: skip

    for make, label in ((body, "a long body"), (words, "many words before a body"),
                        (bodies, "many bodies")):  # fmt: skip
        assert_linear(make, hooks_words._without_bodies, 200, label)
    # A long word is one match of a pattern with no repetition inside another, too quick to
    # time: a million dashes are read once.
    long_word = dashes(1_000_000)
    assert hooks_words._without_bodies(long_word).split(chr(10))[1] == " "
    assert_linear(given, lambda command: hooks_words._without_bodies(command, command,
                                                                     "PowerShell"),
                  200, "a long line that gives a kept here-string")  # fmt: skip


def test_a_word_too_long_to_be_a_path_is_not_walked(above: Path) -> None:
    """Each step down a path is a look on disk at a longer one, and `..` always exists: 5000
    of them in one word took 34 s, in a hook that fires before a shell command runs."""
    assert hooks_words._spelt("../" * 3000, above) is None
    assert hooks_words._spelt("paper/../" * 3000 + "paper", above) is None
    assert hooks_words._spelt("x" * 5000, above) is None
    # Under that length it is the number of folders that stops the walk.
    assert hooks_words._spelt("../" * 200, above) is None
    assert hooks_words._spelt("paper/../" * 50 + "paper", above) is None
    walked = hooks_words._spelt("paper/../" * 49 + "paper", above)
    assert walked is not None and walked.resolve() == (above / "paper").resolve()


@ON_WINDOWS
def test_a_switch_is_not_read_as_a_drive(above: Path) -> None:
    """`/c/Users/x` is a drive as Git Bash writes one. `/s` alone is a switch, and read as a
    drive it sent the hook to look at `S:`, which may be a share that takes its time."""
    here = above.resolve()
    for switch in ("/s", "/z", "/Y"):
        assert hooks_words._spelt(switch, here).drive.lower() == here.drive.lower(), switch
    assert hooks_words._spelt(f"/{here.drive[0].lower()}/", here) == Path(here.anchor)


def test_git_told_where_to_push_from_is_not_a_command_the_markers_know() -> None:
    """A limit of the markers and not of the search: `git push` is two words side by side."""
    assert SUBMISSION_MARKERS.search("git -C paper push  # submission") is None


def test_a_document_past_120_characters_is_not_matched(
    project: Path, capsys
) -> None:
    """A known gap (DESIGN.md, Known gaps, "From a folder with no project, the submission
    guard finds only a project the command spells out."): the markers read 120 characters
    after a verb for the document, and a longer path goes through."""
    _without_a_review(project)
    far = "scp " + "a" * 120 + ".docx host:"
    near = "scp " + "a" * 119 + ".docx host:"
    assert SUBMISSION_MARKERS.search(far) is None
    assert sent(far, project, capsys) is None
    # The other side: one character nearer, it is matched and refused.
    assert SUBMISSION_MARKERS.search(near)
    assert decision(sent(near, project, capsys)) == "deny"


def test_the_refusal_names_a_check_that_finds_the_project_from_there(
    above: Path, capsys, monkeypatch
) -> None:
    """From the folder above, `manuscript-guard check --stage submission` finds no project.
    The refusal names the check with the project's folder after it, and that command is let
    through from where the refused one was sent, and lists what the guard refused for."""
    from manuscript_guard.cli import main as cli

    result = sent("cd paper && manuscript-guard submit", above, capsys)
    assert "failing in paper, which this command names" in reason(result)
    (command,) = _named_commands(reason(result))
    assert command == f'{hooks_base.FULL_CHECK} "paper"'
    assert f"`{command}` on its own" in reason(result)

    assert sent(command, above, capsys) is None
    monkeypatch.chdir(above)
    assert cli(shlex.split(command)[1:]) == 1
    assert "1 failing, " in capsys.readouterr().out


def test_a_project_elsewhere_is_named_by_its_whole_path_in_the_refusal(
    above: Path, tmp_path_factory, capsys, monkeypatch
) -> None:
    from manuscript_guard.cli import main as cli

    elsewhere = tmp_path_factory.mktemp("elsewhere")
    project = (above / "paper").resolve()
    result = sent(f"manuscript-guard submit {project.as_posix()}", elsewhere, capsys)
    (command,) = _named_commands(reason(result))
    assert command == f'{hooks_base.FULL_CHECK} "{project.as_posix()}"'

    assert sent(command, elsewhere, capsys) is None
    monkeypatch.chdir(elsewhere)
    assert cli(shlex.split(command)[1:]) == 1


def test_every_project_a_command_names_is_checked(above: Path, capsys) -> None:
    shutil.copytree(above / "paper", above / "second")

    command = "zip sent.zip paper/build/manuscript.docx second/build/manuscript.docx"
    result = sent(command, above, capsys)
    assert decision(result) == "deny"
    assert "failing in paper, which this command names" in reason(result)
    assert "failing in second, which this command names" in reason(result)


def test_a_passing_project_named_beside_a_failing_one_is_not_in_the_refusal(
    project: Path, capsys
) -> None:
    failing = project.parent / "second"
    shutil.copytree(project, failing)
    _without_a_review(failing)

    command = "zip sent.zip paper/build/manuscript.docx second/build/manuscript.docx"
    result = sent(command, project.parent, capsys)
    assert decision(result) == "deny"
    assert "failing in second, which this command names" in reason(result)
    assert "in paper" not in reason(result)


def test_a_project_named_twice_is_checked_once(above: Path, monkeypatch, capsys) -> None:
    from manuscript_guard import running

    checked: list[Path] = []
    gates = running.run_all

    def counted(start: Path, **options):
        checked.append(start)
        return gates(start, **options)

    monkeypatch.setattr(running, "run_all", counted)
    command = "cd paper && zip sent.zip ./paper/build/manuscript.docx paper/build/x.docx"
    assert decision(sent(command, above, capsys)) == "deny"
    assert checked == [(above / "paper").resolve()]


def test_a_named_project_that_cannot_be_read_is_refused_in_its_own_words(
    above: Path, capsys
) -> None:
    (above / "paper" / "results" / "hand.json").write_bytes(b"")
    result = sent("cd paper && manuscript-guard submit", above, capsys)
    assert decision(result) == "deny"
    assert "cannot check paper, which this command names" in reason(result)
    assert "hand.json: cannot parse" in reason(result)
    assert f'`{hooks_base.FULL_CHECK} "paper"` on its own' in reason(result)


@pytest.mark.parametrize(
    "written",
    ['"my paper"', "'my paper'", "my" + chr(92) + " paper", '"my paper/build/manuscript.docx"'],
    ids=["double-quoted", "single-quoted", "space-escaped", "a-file-in-it"],
)
def test_a_folder_with_a_space_in_its_name_is_read_whole(
    written: str, above: Path, capsys
) -> None:
    (above / "paper").rename(above / "my paper")
    (above / "my").mkdir()  # what half the name would point at
    result = sent(f"scp {written} host:submission", above, capsys)
    assert decision(result) == "deny", written
    assert "failing in my paper" in reason(result)


SPACE = chr(92) + " "  # a space in a name, as a shell escapes one

ESCAPED_NAMES = [
    f"cp paper{SPACE}draft.docx /backup",
    f"cp Edited{SPACE}paper{SPACE}JD.docx /backup",
    f"mv ~/Downloads/Reviewer{SPACE}comments{SPACE}paper{SPACE}v2.docx docs/",
    f"cp docs/Final{SPACE}paper{SPACE}v3.docx /backup",
    f"cd paper{SPACE}v2 && manuscript-guard submit",
    f"scp paper{SPACE}v2/build/manuscript.docx host:",
    # With another escape beside the spaces, as Git Bash writes `paper draft (1).docx`.
    f"cp paper{SPACE}draft{SPACE}{chr(92)}(1{chr(92)}).docx /backup",
    f"cp Edited{SPACE}paper{SPACE}{chr(92)}(JD{chr(92)}).docx /backup",
    f"cp paper{SPACE}R{chr(92)}&R.docx /backup",
    f"cp paper{SPACE}v2/build/manuscript{SPACE}{chr(92)}(1{chr(92)}).docx /backup",
    f"cp paper{SPACE}-{SPACE}editor{chr(92)}'s{SPACE}copy.docx /backup",
]


@pytest.mark.parametrize("command", ESCAPED_NAMES)
def test_a_name_with_escaped_spaces_is_one_name_and_not_its_pieces(
    command: str, project: Path, capsys
) -> None:
    """`paper\\ draft.docx` is a file called `paper draft.docx`. Read piece by piece as well,
    for the sake of a path as PowerShell writes one, the piece `paper` named the project
    beside it: a copy of an unrelated document was refused for that project's failures, and
    so was a submission from `paper v2`, which passes. Narrowed to Windows and to a run that
    holds another backslash, it still did so for a name with a bracket in it. The pieces are
    not read."""
    above = project.parent
    shutil.copytree(project, above / "paper v2")
    (above / "docs").mkdir()
    (above / "paper draft.docx").write_bytes(b"")
    _without_a_review(project)

    assert SUBMISSION_MARKERS.search(command)
    assert sent(command, above, capsys) is None, command


ESCAPE = chr(92)  # before a character a shell would read otherwise, it makes it that character

#: A file beside the project whose name is the folder's, a space, and a bracket or an `&`.
#: A word ended at the bracket, escaped or not, and Windows drops the space then left at the
#: end of `paper `: the copy of `paper (1).docx` was held to `paper/`.
BESIDE_THE_FOLDER = [
    f"cp paper{SPACE}{ESCAPE}(1{ESCAPE}).docx /backup",
    f"cp paper{SPACE}{ESCAPE}[1{ESCAPE}].docx /backup",
    f"cp paper{SPACE}{ESCAPE}&{SPACE}co.docx /backup",
    f"mv paper{SPACE}{ESCAPE}(final{ESCAPE}){SPACE}{ESCAPE}(2{ESCAPE}).docx docs/",
    f"cp paper{SPACE}{ESCAPE}(1{ESCAPE}).docx paper{SPACE}{ESCAPE}(2{ESCAPE}).docx /backup",
    'cp "paper (1).docx" /backup',
]


@pytest.mark.parametrize("command", BESIDE_THE_FOLDER)
def test_a_name_that_is_the_folders_and_an_escaped_bracket_is_not_the_folder(
    command: str, above: Path, capsys
) -> None:
    assert SUBMISSION_MARKERS.search(command)
    assert sent(command, above, capsys) is None, command


#: A word with an escaped space and another escape is one name, as a shell reads it, and
#: where that name is a path into the project the command is held to it.
ESCAPED_INTO_THE_PROJECT = [
    f"scp paper/build/Table{SPACE}{ESCAPE}(1{ESCAPE}).docx host:",
    f"cp paper/build/R{ESCAPE}&D{SPACE}notes.docx /backup",
    f"zip sent.zip paper/build/manuscript.docx other{SPACE}{ESCAPE}(1{ESCAPE}).docx",
]


@pytest.mark.parametrize("command", ESCAPED_INTO_THE_PROJECT)
def test_an_escaped_name_inside_the_project_still_names_it(
    command: str, above: Path, capsys
) -> None:
    result = sent(command, above, capsys)
    assert decision(result) == "deny", command
    assert "failing in paper, which this command names" in reason(result)


#: A backslash before a character no shell escapes is where Windows ends a folder's name,
#: and a word that holds one is read as before, whatever else is escaped in it.
AS_WINDOWS_WRITES_IT = [
    "cd ." + ESCAPE + "paper" + ESCAPE + "; manuscript-guard submit",
    "Copy-Item ." + ESCAPE + "paper" + ESCAPE + "build" + ESCAPE + "manuscript.docx sent",
    "Copy-Item (Join-Path ." + ESCAPE + "paper" + ESCAPE + ") sent" + ESCAPE + "manuscript.docx",
]


@ON_WINDOWS
@pytest.mark.parametrize("command", AS_WINDOWS_WRITES_IT)
def test_a_path_as_windows_writes_it_is_read_as_before(command: str, above: Path, capsys) -> None:
    result = sent(command, above, capsys)
    assert decision(result) == "deny", command
    assert "failing in paper, which this command names" in reason(result)


#: A folder's name as its author writes it: in English, with an accent, with an underscore
#: in front, in another script, and beginning with a mark: a bracket of Japanese, as in a
#: folder labelled for a submission, a dot, a plus. None begins with a character a shell
#: escapes.
FOLDERS = {
    "plain": "paper",
    "accented": chr(233) + "tudes",
    "underscore": "_paper",
    "kanji": chr(35542) + chr(25991),
    "bracketed": chr(12304) + chr(25237) + chr(31295) + chr(12305) + chr(35542) + chr(25991),
    "dotted": ".drafts",
    "plus": "+paper",
    "hyphen": "-paper-",
}


@ON_WINDOWS
@pytest.mark.parametrize("folder", FOLDERS.values(), ids=FOLDERS.keys())
def test_a_folder_ends_at_its_backslash_whatever_script_its_name_is_in(
    folder: str, above: Path, capsys
) -> None:
    """A path that ends in a backslash, a space after it, and no backslash before a letter
    of English: the two shapes PowerShell's completion writes. Read as a shell's word, with
    every backslash taken off, the folder was not found and the copy went through."""
    (above / "paper").rename(above / folder)
    at = "." + ESCAPE + folder + ESCAPE
    for command in (
        f"Get-ChildItem {at} | Compress-Archive -DestinationPath submission.zip",
        f'Copy-Item {at} "D:/sent/submission" -Recurse',
    ):
        result = sent(command, above, capsys)
        assert decision(result) == "deny", command
        assert f"failing in {folder}, which this command names" in reason(result)


@ON_WINDOWS
@pytest.mark.parametrize("folder", ["#1-paper", "~paper", "[old]", "@paper"])
def test_a_folder_that_begins_with_a_character_a_shell_escapes_is_not_told_apart(
    folder: str, above: Path, capsys
) -> None:
    """A known limit, held here. `.\\#1-paper\\ ` is a folder and a space to PowerShell and
    the name `.#1-paper ` to a shell, and the word alone does not say which wrote it. It is
    read as the shell's, which is what lets `paper\\ \\(1\\).docx` be one name."""
    (above / "paper").rename(above / folder)
    command = f'Copy-Item .{ESCAPE}{folder}{ESCAPE} "D:/sent/submission" -Recurse'
    assert sent(command, above, capsys) is None, command
    # Without the space after it, in quotes or not, the folder is found.
    at = f".{ESCAPE}{folder}{ESCAPE}build{ESCAPE}manuscript.docx"
    for found in (f"Copy-Item {at} sent", f"Copy-Item '{at}' sent", f'Copy-Item "{at}" sent'):
        assert decision(sent(found, above, capsys)) == "deny", found


@ON_WINDOWS
@pytest.mark.parametrize("folder", ["!paper", "$paper", "^paper", "]paper", "(old)paper"])
def test_each_shell_escape_in_front_of_a_folder_loses_it(
    folder: str, above: Path, capsys
) -> None:
    """A known gap (DESIGN.md, Known gaps, "From a folder with no project, the submission
    guard finds only a project the command spells out."): the rest of the characters named,
    `!`, `$`, `^` and the closing square bracket, lose the folder before a backslash and a
    space, and a round bracket ends the word, with no space after the backslash as well. In
    quotes, each is found."""
    (above / "paper").rename(above / folder)
    command = f'Copy-Item .{ESCAPE}{folder}{ESCAPE} "D:/sent/submission" -Recurse'
    assert sent(command, above, capsys) is None, command
    at = f".{ESCAPE}{folder}{ESCAPE}build{ESCAPE}manuscript.docx"
    inside = f"Copy-Item {at} sent"
    if folder.startswith("("):
        assert sent(inside, above, capsys) is None, inside
    else:
        # The other side: with no space after the backslash, the folder is found.
        assert decision(sent(inside, above, capsys)) == "deny", inside
    # And in quotes, the folder alone or a file in it, it is found.
    for quoted in (f"Copy-Item '{at}' sent", f'Copy-Item "{at}" sent',
                   f"Copy-Item '.{ESCAPE}{folder}{ESCAPE}' 'D:/sent/submission' -Recurse"):
        assert decision(sent(quoted, above, capsys)) == "deny", quoted


def test_a_project_named_by_its_whole_path_is_found_from_anywhere(
    above: Path, tmp_path_factory, capsys
) -> None:
    elsewhere = tmp_path_factory.mktemp("elsewhere")
    document = (above / "paper" / "build" / "manuscript.docx").as_posix()
    # Not `scp <document> host:`. The markers look for `.docx` within 120 characters of the
    # verb, and a whole path is often longer than that: a limit of theirs, in any folder.
    result = sent(f"manuscript-guard submit --document {document}", elsewhere, capsys)
    assert decision(result) == "deny"
    assert "failing in paper" in reason(result)
    # A sibling, reached by going up.
    beside = sent("cd ../paper && manuscript-guard submit", above / "docs", capsys)
    assert decision(beside) == "deny"


def test_a_path_under_the_home_folder_is_read_as_the_shell_reads_it(
    above: Path, tmp_path_factory, monkeypatch, capsys
) -> None:
    for variable in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(variable, str(above))
    elsewhere = tmp_path_factory.mktemp("elsewhere")
    assert decision(sent("scp ~/paper/build/manuscript.docx host:", elsewhere, capsys)) == "deny"


@ON_WINDOWS
def test_a_drive_written_as_git_bash_writes_it_is_read(
    above: Path, tmp_path_factory, capsys
) -> None:
    """Claude Code runs its commands in Git Bash on Windows, where `C:/x` is `/c/x`."""
    elsewhere = tmp_path_factory.mktemp("elsewhere")
    project = (above / "paper").resolve()
    written = f"/{project.drive[0].lower()}{project.as_posix()[2:]}"
    assert written.startswith(f"/{project.drive[0].lower()}/")
    result = sent(f"cd {written} && manuscript-guard submit", elsewhere, capsys)
    assert decision(result) == "deny"


def test_a_word_that_cannot_be_a_path_does_not_cost_the_others(above: Path, capsys) -> None:
    for word in ("x" * 5000, "a/" * 3000 + "b", "nul" + chr(0) + "byte", "a*b?c:d", "::::"):
        command = f"manuscript-guard submit {word} paper {word}"
        assert decision(sent(command, above, capsys)) == "deny", word[:20]


def test_inside_a_project_a_second_one_the_command_names_is_held_too(
    project: Path, capsys
) -> None:
    """Where the folder the command is sent from is in a project, that project was the one
    checked and the words were not read: from a project that passes, a command that entered
    a second one and submitted from it went through, though the second fails."""
    failing = project.parent / "second"
    shutil.copytree(project, failing)
    _without_a_review(failing)

    for command, cwd in [
        ("cd ../second && manuscript-guard submit", project),
        ("scp ../../second/build/manuscript.docx host:", project / "manuscript"),
        (f"manuscript-guard submit {failing.as_posix()}", project),
        ("zip sent.zip build/manuscript.docx ../second/build/manuscript.docx", project),
        # A copy out of the second project is held to it, as it is from the folder above.
        ("cp ../second/notes.docx .", project),
    ]:
        result = sent(command, cwd, capsys)
        assert decision(result) == "deny", command
        assert "failing in second, which this command names" in reason(result), command
        # The project the command was sent from passes, and is not in the refusal.
        assert "in paper" not in reason(result), command
        # The check the refusal names finds the second project from there, and is let through.
        (named,) = _named_commands(reason(result))
        assert sent(named, cwd, capsys) is None, named


def test_inside_a_project_that_fails_a_second_one_that_fails_is_named_beside_it(
    project: Path, capsys
) -> None:
    failing = project.parent / "second"
    shutil.copytree(project, failing)
    _without_a_review(failing)
    _without_a_review(project)

    result = sent("cd ../second && manuscript-guard submit", project, capsys)
    assert decision(result) == "deny"
    said = reason(result)
    # The project the command was sent from first, as before, then the one it names.
    assert "submission check(s) failing in paper:" in said
    assert "failing in second, which this command names" in said
    assert said.index("failing in paper:") < said.index("failing in second,")


def test_a_failing_project_is_held_for_a_passing_one_sent(
    project: Path, capsys
) -> None:
    """A known gap (DESIGN.md, Known gaps, "From a folder with no project, the submission
    guard finds only a project the command spells out."): the project the agent's folder is
    in is held whatever the command submits, so a submission of a second project that
    passes is refused for the first."""
    passing = project.parent / "second"
    shutil.copytree(project, passing)
    _without_a_review(project)

    result = sent("cd ../second && manuscript-guard submit", project, capsys)
    assert decision(result) == "deny"
    assert "submission check(s) failing in paper:" in reason(result)
    assert "second" not in reason(result)
    # The other side: the same submission sent from the second project goes through.
    assert sent("manuscript-guard submit", passing, capsys) is None


def test_inside_a_project_a_path_into_that_project_names_no_second_one(
    project: Path, monkeypatch, capsys
) -> None:
    """The project a command is sent from is checked once, however the command spells a
    path into it, and a path into no project names nothing.

    The folder `build/` has to be there: the fixture's project has none, and without it
    each path stops at a folder that was looked in already, so that the comparison with
    the project the command was sent from is never reached and the test passes with it
    taken out."""
    from manuscript_guard import running

    checked: list[Path] = []
    real = running.run_all

    def counting(root: Path, **kwargs):
        checked.append(Path(root).resolve())
        return real(root, **kwargs)

    monkeypatch.setattr(running, "run_all", counting)
    _without_a_review(project)
    (project.parent / "sent").mkdir()
    (project / "build").mkdir()
    named = hooks_words._named_projects("cp ../paper/build/x.docx /tmp", project)
    assert named == [project.resolve()]

    command = (
        f"zip ../sent/all.zip build/manuscript.docx ../paper/build/supplementary.docx "
        f"{(project / 'build').as_posix()}/manuscript.docx"
    )
    for cwd in (project, project / "manuscript"):
        checked.clear()
        result = sent(command, cwd, capsys)
        assert decision(result) == "deny"
        assert checked == [project.resolve()], cwd
        assert "which this command names" not in reason(result)


def test_a_search_for_named_projects_that_fails_costs_the_first_project_nothing(
    project: Path, monkeypatch, capsys
) -> None:
    """Left to the hook's last resort, an error in the search ended in silence, and the
    project the command was sent from lost a refusal it had before the words were read."""

    def broken(*_args):
        raise RuntimeError("anything at all")

    _without_a_review(project)
    monkeypatch.setattr(hooks_words, "_named_projects", broken)
    result = sent("cd ../second && manuscript-guard submit", project, capsys)
    assert decision(result) == "deny"
    assert "submission check(s) failing in paper:" in reason(result)


def test_inside_a_project_that_passes_a_second_one_that_passes_changes_nothing(
    project: Path, capsys
) -> None:
    shutil.copytree(project, project.parent / "second")
    assert sent("cd ../second && manuscript-guard submit", project, capsys) is None
    assert sent("scp ../second/build/manuscript.docx host:", project, capsys) is None


def test_a_command_from_above_is_held_as_a_tool_sends_it(above: Path) -> None:
    """Started as a process, on an event as Claude Code and as Codex write one."""
    command = "cd paper && scp build/manuscript.docx host:"
    claude = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(above)}
    codex = codex_edit(above, "") | {"tool_name": "Bash", "tool_input": {"command": command}}
    for event in (claude, codex):
        result = run_installed("guard-submission", as_sent(event), {})
        assert decision(result) == "deny"
        assert "failing in paper, which this command names" in reason(result)


def test_a_search_for_named_projects_is_made_only_for_a_submission(
    above: Path, monkeypatch, capsys
) -> None:
    """The guard fires on every shell command. One that is not submission-shaped is let
    through before any folder is looked at."""

    looked: list[str] = []
    monkeypatch.setattr(hooks_words, "_named_projects", lambda *_: looked.append("named") or [])
    monkeypatch.setattr(hooks_base, "_project_root", lambda *_: looked.append("at the folder"))
    assert sent("cd paper && ls build", above, capsys) is None
    assert looked == []
    # A word with a slash may name the vault's folder, outside the project: the project at the
    # folder is looked for, for a vault registered there, and no other.
    assert sent("ls build/", above, capsys) is None
    assert looked == ["at the folder"]
    looked.clear()
    # And for one that is, the folder first, then the words.
    assert sent("cd paper && manuscript-guard submit", above, capsys) is None
    assert looked == ["at the folder", "named"]


# ------------------------------------------------- a CLI and its plugin at different releases

UPGRADE_PIP = "pip install --upgrade manuscript-guard"
#: The two commands that take one release by its number, which is the plugin's.
PIN_PIP = "pip install manuscript-guard=={}"
PIN_PIPX = "pipx install --force manuscript-guard=={}"
#: The commands docs/agent-tools.md gives for taking a new release of the plugin.
UPDATE_CLAUDE = (
    "claude plugin marketplace update manuscript-guard",
    "claude plugin update manuscript-guard@manuscript-guard",
)
UPDATE_CODEX = "codex plugin marketplace upgrade manuscript-guard"


def plugin_at(root: Path, version: object) -> Path:
    """A plugin directory as Claude Code's cache holds one, at the given version."""
    (root / ".claude-plugin").mkdir(parents=True)
    (root / ".claude-plugin" / "plugin.json").write_text(
        json.dumps({"name": "manuscript-guard", "version": version}), encoding="utf-8"
    )
    return root


def test_a_plugin_newer_than_the_cli_says_so_with_the_upgrade_command(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    from manuscript_guard import __version__

    monkeypatch.setenv("CLAUDE_PLUGIN_ROOT", str(plugin_at(tmp_path / "cache", "99.0.0")))
    result = run("session-start", {"cwd": str(tmp_path), "source": "startup"}, capsys)
    assert result is not None
    shown = result["systemMessage"]
    # Both versions and both commands. Each takes from PyPI the release the plugin is at, by
    # its number, and neither names the repository: `pipx upgrade` would leave a copy that
    # was installed from git where it is.
    for needle in ("99.0.0", __version__, PIN_PIP.format("99.0.0"), PIN_PIPX.format("99.0.0")):
        assert needle in shown, needle
    # The latest release is not asked for: a plugin kept on the named release is behind it,
    # and a tool taken past the plugin would have the other notice the next morning.
    assert UPGRADE_PIP not in shown and "--upgrade" not in shown, shown
    # A number is on `main`, and so in a plugin taken from there, an hour and a half or more
    # before PyPI has it. The command then fails where an upgrade did nothing, so the notice
    # says what the failure means.
    assert "not on PyPI yet" in shown and "run it again later" in shown, shown
    assert "git+" not in shown, shown
    assert shown in context(result), "the model is told as well as the person"
    assert decision(result) is None, "a stale CLI blocks nothing"


def test_the_notice_comes_alongside_the_status_line_in_a_project(
    project: Path, monkeypatch, tmp_path: Path, capsys
) -> None:
    monkeypatch.setenv("CLAUDE_PLUGIN_ROOT", str(plugin_at(tmp_path / "cache", "99.0.0")))
    text = context(run("session-start", {"cwd": str(project), "source": "startup"}, capsys))
    assert "stage 'drafting'" in text
    assert "99.0.0" in text


def test_the_notice_comes_alongside_the_reason_a_project_cannot_be_checked(
    project: Path, monkeypatch, tmp_path: Path, capsys
) -> None:
    (project / "results" / "hand.json").write_bytes(b"")
    monkeypatch.setenv("CLAUDE_PLUGIN_ROOT", str(plugin_at(tmp_path / "cache", "99.0.0")))
    result = run("session-start", {"cwd": str(project), "source": "startup"}, capsys)
    assert "hand.json: cannot parse" in context(result)
    assert "99.0.0" in context(result)
    assert "cannot parse" not in result["systemMessage"], "the notice alone is shown"


def test_a_plugin_older_than_the_cli_says_so_with_the_update_command(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """A plugin installed once and never updated stayed many releases behind the tool, its
    skills without the commands and skills the tool and the project's AGENTS.md name, and
    nothing said so."""
    from manuscript_guard import __version__

    monkeypatch.setenv("CLAUDE_PLUGIN_ROOT", str(plugin_at(tmp_path / "cache", "0.0.1")))
    result = run("session-start", {"cwd": str(tmp_path), "source": "startup"}, capsys)
    assert result is not None
    shown = result["systemMessage"]
    for needle in ("0.0.1", __version__, *UPDATE_CLAUDE, UPDATE_CODEX):
        assert needle in shown, needle
    assert UPGRADE_PIP not in shown, "the tool is the newer of the two"
    # A plugin kept on the named release has nothing newer to take: the other way to bring
    # the two together is the tool at the plugin's number.
    assert PIN_PIP.format("0.0.1") in shown and PIN_PIPX.format("0.0.1") in shown, shown
    assert "not on PyPI yet" not in shown, "an older plugin's number was released long ago"
    assert shown.index(UPDATE_CLAUDE[0]) < shown.index(PIN_PIP.format("0.0.1")), shown
    assert shown in context(result), "the model is told as well as the person"
    assert decision(result) is None, "a stale plugin blocks nothing"


def test_a_cli_at_the_plugin_s_version_says_nothing(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    from manuscript_guard import __version__

    monkeypatch.setenv("CLAUDE_PLUGIN_ROOT", str(plugin_at(tmp_path / "cache", __version__)))
    assert run("session-start", {"cwd": str(tmp_path), "source": "startup"}, capsys) is None


def test_without_a_plugin_root_it_stays_silent(tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.delenv("CLAUDE_PLUGIN_ROOT", raising=False)
    assert run("session-start", {"cwd": str(tmp_path), "source": "startup"}, capsys) is None


@pytest.mark.parametrize(
    "broken",
    [
        "no-such-directory", "empty", "not-json", "list", "no-version", "number", "prerelease",
        "old-prerelease",
    ],
)
def test_a_plugin_root_it_cannot_read_stays_silent(
    broken: str, tmp_path: Path, monkeypatch, capsys
) -> None:
    root = tmp_path / "cache"
    if broken != "no-such-directory":
        (root / ".claude-plugin").mkdir(parents=True)
        body = {
            "empty": "",
            "not-json": "{",
            "list": "[]",
            "no-version": '{"name": "manuscript-guard"}',
            "number": '{"version": 99}',
            "prerelease": '{"version": "99.0.0-rc1"}',
            "old-prerelease": '{"version": "0.0.1-rc1"}',
        }[broken]
        (root / ".claude-plugin" / "plugin.json").write_text(body, encoding="utf-8")
    monkeypatch.setenv("CLAUDE_PLUGIN_ROOT", str(root))
    assert run("session-start", {"cwd": str(tmp_path), "source": "startup"}, capsys) is None


@pytest.mark.parametrize("plugin", ["99.0.0", "0.0.1"], ids=["newer", "older"])
@pytest.mark.parametrize("source", ["clear", "compact"])
def test_it_is_said_once_per_session_not_again_after_a_clear_or_a_compact(
    source: str, plugin: str, tmp_path: Path, monkeypatch, capsys
) -> None:
    monkeypatch.setenv("CLAUDE_PLUGIN_ROOT", str(plugin_at(tmp_path / "cache", plugin)))
    assert run("session-start", {"cwd": str(tmp_path), "source": source}, capsys) is None


@pytest.mark.parametrize(
    ("plugin", "newer"),
    [
        ("0.2.99", "tool"),  # older: 99 < 260, though "99" sorts after "260" as text
        ("0.2.9", "tool"),
        ("0.2.260", None),
        ("0.2.259", "tool"),
        ("0.2.261", "plugin"),
        ("0.10.0", "plugin"),  # newer: 10 > 2, though "10" sorts before "2" as text
        ("0.2.1000", "plugin"),  # newer: 1000 > 260, though "1000" sorts before "260" as text
        ("0.2.260.1", "plugin"),
        ("1.0", "plugin"),
    ],
)
def test_versions_are_compared_as_numbers_not_as_text(
    plugin: str, newer: str | None, tmp_path: Path, monkeypatch, capsys
) -> None:
    """A comparison of the strings gets 0.2.99 against 0.2.260 and 0.10.0 against 0.2.260
    the wrong way round, and every other test here would still pass."""
    monkeypatch.setattr("manuscript_guard.__version__", "0.2.260")
    monkeypatch.setenv("CLAUDE_PLUGIN_ROOT", str(plugin_at(tmp_path / "cache", plugin)))
    result = run("session-start", {"cwd": str(tmp_path), "source": "startup"}, capsys)
    said = None if result is None else result["systemMessage"]
    if newer is None:
        assert said is None
    elif newer == "plugin":
        assert PIN_PIP.format(plugin) in said and UPDATE_CLAUDE[1] not in said, said
    else:
        assert UPDATE_CLAUDE[1] in said and UPGRADE_PIP not in said, said


def test_the_notice_names_the_version_without_the_spaces_around_it(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    monkeypatch.setenv("CLAUDE_PLUGIN_ROOT", str(plugin_at(tmp_path / "cache", " 99.0.0 ")))
    result = run("session-start", {"cwd": str(tmp_path), "source": "startup"}, capsys)
    assert result is not None
    assert "at 99.0.0 but" in result["systemMessage"]


def absurd_plugin_root(kind: str, root: Path) -> Path:
    (root / ".claude-plugin").mkdir(parents=True)
    body = {
        # int() refuses more than 4300 digits, and json.loads gives up on deep nesting.
        "endless-version": json.dumps({"version": "9" * 5000}),
        "deep-nesting": "[" * 100_000 + "]" * 100_000,
    }[kind]
    (root / ".claude-plugin" / "plugin.json").write_text(body, encoding="utf-8")
    return root


@pytest.mark.parametrize("kind", ["endless-version", "deep-nesting"])
def test_an_absurd_plugin_manifest_never_costs_the_status_line(
    kind: str, project: Path, tmp_path: Path, monkeypatch, capsys
) -> None:
    monkeypatch.setenv("CLAUDE_PLUGIN_ROOT", str(absurd_plugin_root(kind, tmp_path / "cache")))
    result = run("session-start", {"cwd": str(project), "source": "startup"}, capsys)
    assert "stage 'drafting'" in context(result)
    assert "systemMessage" not in result


def test_a_failing_check_for_the_notice_never_costs_the_status_line(
    project: Path, monkeypatch, capsys
) -> None:
    """Whatever the check does, the line about the project is still said."""

    def broken() -> str:
        raise RuntimeError("anything at all")

    monkeypatch.setattr("manuscript_guard.hooks.stale_cli_notice", broken)
    monkeypatch.setattr("manuscript_guard.hooks.stale_plugin_notice", broken, raising=False)
    result = run("session-start", {"cwd": str(project), "source": "startup"}, capsys)
    assert "stage 'drafting'" in context(result)


@pytest.mark.parametrize("plugin", ["99.0.0", "0.0.1"], ids=["newer", "older"])
@pytest.mark.parametrize("handler", sorted(set(HANDLERS) - {"session-start"}))
def test_no_other_hook_repeats_it(
    handler: str, plugin: str, tmp_path: Path, monkeypatch, capsys
) -> None:
    """These fire on every edit and every shell command; the notice is for the start."""
    monkeypatch.setenv("CLAUDE_PLUGIN_ROOT", str(plugin_at(tmp_path / "cache", plugin)))
    payload = {"cwd": str(tmp_path), "tool_input": {"command": "ls", "file_path": ""}}
    assert run(handler, payload, capsys) is None


# ---------------------------------------------------------------- Codex's input
#
# Codex runs the same hooks, with the same event names and the same output. One input differs:
# it edits files with a tool named `apply_patch`, and what the hook receives is the patch's
# text in `tool_input.command`, with no `file_path`. The files are named in the patch's
# headers, relative to `cwd`. The payloads below are shaped as Codex builds them
# (codex-rs/core/src/tools/handlers/apply_patch.rs), and the patches follow the grammar at the
# top of codex-rs/apply-patch/src/parser.rs, read on 2026-10-02.


def patch_of(*hunks: str) -> str:
    return "\n".join(["*** Begin Patch", *hunks, "*** End Patch"])


def codex_edit(cwd: Path, patch: str, event: str = "PreToolUse") -> dict:
    return {
        "session_id": "019a-test",
        "transcript_path": None,
        "cwd": str(cwd),
        "hook_event_name": event,
        "model": "gpt-test",
        "turn_id": "turn-1",
        "permission_mode": "default",
        "tool_name": "apply_patch",
        "tool_use_id": "call-1",
        "tool_input": {"command": patch},
    }


@pytest.mark.parametrize(
    ("patch", "expected"),
    [
        (patch_of("*** Add File: a/new.md", "+one", "+two"), ["a/new.md"]),
        (patch_of("*** Update File: a/old.md", "@@", "-one", "+two"), ["a/old.md"]),
        # A file moved is written at both ends: its text changes where it was, and it lands
        # where it goes.
        (
            patch_of("*** Update File: a/old.md", "*** Move to: b/new.md", "@@", "-one", "+two"),
            ["a/old.md", "b/new.md"],
        ),
        # Deleting is not writing.
        (patch_of("*** Delete File: a/gone.md"), []),
        (
            patch_of(
                "*** Add File: one.md",
                "+x",
                "*** Delete File: two.md",
                "*** Update File: three.md",
                "@@ def f():",
                " kept",
                "+added",
                "*** End of File",
            ),
            ["one.md", "three.md"],
        ),
        # What Codex's parser lets through: space around a marker, CRLF, the here-document
        # an older model wraps the patch in.
        ("  *** Begin Patch\r\n *** Add File: a.md \r\n+x\r\n*** End Patch\r\n", ["a.md"]),
        ("<<'EOF'\n*** Begin Patch\n*** Add File: a.md\n+x\n*** End Patch\nEOF\n", ["a.md"]),
        # A header is a line of the patch, never a line of a file's text.
        (
            patch_of(
                "*** Add File: notes.md",
                "+*** Add File: results/x.json",
                "+*** Update File: results/y.json",
            ),
            ["notes.md"],
        ),
        (
            patch_of(
                "*** Update File: notes.md",
                "@@",
                " *** Add File: results/x.json",
                "-*** Update File: results/y.json",
                "+*** Move to: results/z.json",
            ),
            ["notes.md"],
        ),
        # `Move to` is read only before the first change to the file it moves.
        (
            patch_of("*** Update File: a.md", "@@", "-one", "*** Move to: results/z.json"),
            ["a.md"],
        ),
        # `*** End of File` there makes no change, so Codex still takes a move after it.
        (
            patch_of(
                "*** Update File: analysis/hand.json",
                "*** End of File",
                "*** End of File",
                "*** Move to: results/hand.json",
                "@@",
                "-a",
                "+b",
            ),
            ["analysis/hand.json", "results/hand.json"],
        ),
        # A file is moved once.
        (
            patch_of("*** Update File: a.md", "*** Move to: b.md", "*** Move to: results/c.md"),
            ["a.md", "b.md"],
        ),
        # After a file is added or deleted the next header may be indented again, which
        # inside an update it may not.
        (
            patch_of(
                "*** Update File: a.md",
                "@@",
                "+x",
                "*** Add File: b.md",
                "+y",
                " *** Add File: results/c.json",
                "+z",
            ),
            ["a.md", "b.md", "results/c.json"],
        ),
        (
            patch_of(
                "*** Update File: a.md",
                "@@",
                "+x",
                "*** Delete File: b.md",
                " *** Add File: results/c.json",
                "+z",
            ),
            ["a.md", "results/c.json"],
        ),
        # Nothing counts before `*** Begin Patch`, or after `*** End Patch`.
        ("junk\n*** Add File: results/x.json\n+x\n*** End Patch", []),
        (patch_of("*** Add File: a.md", "+x") + "\n*** Add File: results/x.json\n+x", ["a.md"]),
        # The here-document with the line endings of Windows.
        (
            "<<'EOF'\r\n*** Begin Patch\r\n*** Add File: a.md\r\n+x\r\n*** End Patch\r\nEOF\r\n",
            ["a.md"],
        ),
        # A file named by two hunks is one file.
        (
            patch_of("*** Update File: a.md", "@@", "+x", "*** Update File: a.md", "@@", "+y"),
            ["a.md"],
        ),
        ("", []),
        ("not a patch at all", []),
        ("*** Add File: results/x.json\n+x\n", []),  # no `*** Begin Patch`: Codex refuses it
    ],
)
def test_the_files_a_patch_writes_are_read_as_codex_reads_them(patch: str, expected: list) -> None:
    from manuscript_guard.hooks_base import patch_paths

    assert patch_paths(patch) == expected


@pytest.mark.parametrize("verb", ["Add", "Update"])
@pytest.mark.parametrize(
    ("relative", "fragment"),
    [
        ("results/01_disproportionality.json", "machine-written"),
        ("results/01_disproportionality.json.sha256", "digest"),
        ("build/manuscript.md", "regenerated"),
        ("profiles/reporting/STROBE.yaml", "transcribed"),
    ],
)
def test_a_patch_cannot_write_a_generated_file(
    project: Path, verb: str, relative: str, fragment: str, capsys
) -> None:
    body = ["+{}"] if verb == "Add" else ["@@", "-{}", '+{"edited": true}']
    patch = patch_of(f"*** {verb} File: {relative}", *body)
    result = run("guard-write", codex_edit(project, patch), capsys)
    assert decision(result) == "deny"
    assert fragment in reason(result)
    assert relative in reason(result)
    assert result["hookSpecificOutput"]["hookEventName"] == "PreToolUse"


def test_a_patch_cannot_move_a_file_into_results(project: Path, capsys) -> None:
    patch = patch_of(
        "*** Update File: analysis/hand.json", "*** Move to: results/hand.json", "@@", "-a", "+b"
    )
    result = run("guard-write", codex_edit(project, patch), capsys)
    assert decision(result) == "deny"
    assert "results/hand.json" in reason(result)


def test_one_generated_file_among_several_refuses_the_patch_and_is_the_one_named(
    project: Path, capsys
) -> None:
    """A patch is applied whole, so it is refused whole. The reason names what was wrong."""
    patch = patch_of(
        "*** Update File: manuscript/main.md",
        "@@",
        "-old",
        "+new",
        "*** Add File: results/hand.json",
        "+{}",
        "*** Update File: analysis/01_disproportionality.py",
        "@@",
        "-old",
        "+new",
        "*** Add File: build/notes.md",
        "+x",
    )
    result = run("guard-write", codex_edit(project, patch), capsys)
    assert decision(result) == "deny"
    said = reason(result)
    assert "results/hand.json" in said and "build/notes.md" in said
    assert "main.md" not in said and "01_disproportionality.py" not in said


@pytest.mark.parametrize(
    "hunks",
    [
        ("*** Update File: manuscript/main.md", "@@", "-old", "+new"),
        ("*** Add File: analysis/02_model.py", "+print(1)"),
        ("*** Update File: paper.yaml", "@@", "-stage: drafting", "+stage: submission"),
        ("*** Update File: profiles/reporting/recipes/LOCAL.recipe.yaml", "@@", "-a", "+b"),
        # Removing a fragment whose script is gone is a person's decision, and `check` reports
        # every binding that pointed at it.
        ("*** Delete File: results/01_disproportionality.json",),
        # The text of a manuscript may quote a patch.
        ("*** Update File: manuscript/main.md", "@@", "+*** Add File: results/x.json"),
    ],
)
def test_a_patch_to_files_a_person_writes_is_allowed(project: Path, hunks: tuple, capsys) -> None:
    assert run("guard-write", codex_edit(project, patch_of(*hunks)), capsys) is None


def test_a_patch_is_read_from_the_directory_codex_is_in(project: Path, capsys) -> None:
    patch = patch_of("*** Add File: ../results/hand.json", "+{}")
    result = run("guard-write", codex_edit(project / "manuscript", patch), capsys)
    assert decision(result) == "deny"
    assert "results/hand.json" in reason(result)


def test_a_patch_naming_a_whole_path_is_read_too(project: Path, capsys) -> None:
    patch = patch_of(f"*** Add File: {project / 'results' / 'hand.json'}", "+{}")
    result = run("guard-write", codex_edit(project.parent, patch), capsys)
    assert decision(result) == "deny"


def test_a_patch_outside_any_project_is_ignored(tmp_path: Path, capsys) -> None:
    patch = patch_of("*** Add File: results/x.json", "+{}")
    assert run("guard-write", codex_edit(tmp_path, patch), capsys) is None


def test_a_file_that_cannot_be_read_does_not_cost_the_others_their_refusal(
    project: Path, capsys
) -> None:
    """A name no file system takes stops the reading of that one file, and only that one.

    The NUL is in a directory's name on purpose. In the file's own name it is caught where
    the path is resolved, and the test then passes whether or not one file's error is kept
    from the others."""
    patch = patch_of(
        "*** Add File: bad\x00dir/x.json", "+{}", "*** Add File: build/y.md", "+y"
    )
    result = run("guard-write", codex_edit(project, patch), capsys)
    assert decision(result) == "deny"
    assert "build/y.md" in reason(result)

    noted = patch_of(
        "*** Add File: bad\x00dir/x.py",
        "+x",
        "*** Update File: analysis/01_disproportionality.py",
        "@@",
        "+x",
    )
    text = context(run("after-edit", codex_edit(project, noted, "PostToolUse"), capsys))
    assert "analysis/01_disproportionality.py changed" in text


def test_a_generated_file_a_patch_moves_away_is_refused_where_it_is(project: Path, capsys) -> None:
    """The file is rewritten where it stands before it is moved, so the guard reads the patch
    as it will be applied, both ends of a move, and not as the project is left afterwards."""
    patch = patch_of(
        "*** Update File: results/01_disproportionality.json",
        "*** Move to: analysis/hand.json",
        "@@",
        "-a",
        "+b",
    )
    result = run("guard-write", codex_edit(project, patch), capsys)
    assert decision(result) == "deny"
    assert "results/01_disproportionality.json" in reason(result)


@pytest.mark.parametrize(
    ("name", "body"),
    [
        ("authors.yaml", "- name: Zoë\n".encode("cp1252")),
        ("paper.yaml", "title: Étude\n".encode("cp1252")),
        ("authors.yaml", "authors: []\n".encode("utf-16")),
    ],
)
@pytest.mark.parametrize("shape", ["a path", "a patch"])
def test_a_project_file_in_another_encoding_does_not_turn_the_guard_off(
    project: Path, name: str, body: bytes, shape: str, capsys
) -> None:
    """Where the project keeps `results/` is read from the project. When it cannot be read,
    `results/` is where it is by default, and the guard still stands: a file saved in the
    code page of Windows, or as UTF-16 by a shell redirect, is the half-configured project a
    hook has to survive. Asking the project once for a whole patch had moved that question
    out of the place that caught its failure."""
    (project / name).write_bytes(body)
    target = project / "results" / "01_disproportionality.json"
    if shape == "a path":
        payload = {"tool_input": {"file_path": str(target)}}
    else:
        payload = codex_edit(
            project, patch_of("*** Update File: results/01_disproportionality.json", "@@", "+x")
        )
    result = run("guard-write", payload, capsys)
    assert decision(result) == "deny"
    assert "machine-written" in reason(result)


def test_only_the_tool_that_applies_patches_has_its_input_read_as_one(
    project: Path, capsys
) -> None:
    """A shell command may hold the text of a patch, in a here-document or an `echo`. What it
    does with it is the shell's business, and the write guard does not claim to know."""
    patch = patch_of("*** Add File: results/hand.json", "+{}")
    payload = codex_edit(project, patch) | {"tool_name": "Bash"}
    assert run("guard-write", payload, capsys) is None


def test_a_file_named_twice_in_a_patch_is_refused_and_noted_once(project: Path, capsys) -> None:
    twice = ("*** Update File: {0}", "@@", "+x", "*** Update File: {0}", "@@", "+y")
    refused = patch_of(*(line.format("results/hand.json") for line in twice))
    said = reason(run("guard-write", codex_edit(project, refused), capsys))
    assert said.count("results/hand.json") == 1, said

    (project / "manuscript" / "main.md").write_text("It was 3.84.\n", encoding="utf-8")
    noted = patch_of(*(line.format("manuscript/main.md") for line in twice))
    text = context(run("after-edit", codex_edit(project, noted, "PostToolUse"), capsys))
    assert text.count("bound to nothing") == 1, text


def test_the_project_is_read_once_for_a_patch_of_many_files(
    project: Path, monkeypatch, capsys
) -> None:
    """Where `results/` and `build/` are is a question about the project, not about each
    file. Asked per file it took eight seconds for five hundred, of a fifteen-second limit.
    The hooks ask it of `load_paths`, which reads each entry of `paths` it can."""
    import manuscript_guard.contracts as contracts

    loaded = []
    real = contracts.load_paths

    def counted(*arguments, **named):
        loaded.append(arguments)
        return real(*arguments, **named)

    monkeypatch.setattr(contracts, "load_paths", counted)
    hunks = [line for n in range(40) for line in (f"*** Add File: results/{n}.json", "+{}")]
    result = run("guard-write", codex_edit(project, patch_of(*hunks)), capsys)
    assert decision(result) == "deny" and reason(result).count("\n") == 39
    assert len(loaded) == 1, len(loaded)


def test_unbound_numbers_are_reported_after_a_patch(project: Path, capsys) -> None:
    path = project / "manuscript" / "main.md"
    path.write_text("# Results\n\nThe odds ratio was 3.84 in 77 cases.\n", encoding="utf-8")
    patch = patch_of("*** Update File: manuscript/main.md", "@@", "+The odds ratio was 3.84.")
    result = run("after-edit", codex_edit(project, patch, "PostToolUse"), capsys)
    text = context(result)
    assert "manuscript/main.md has 2 number(s) bound to nothing" in text
    assert "'3.84'" in text
    assert result["hookSpecificOutput"]["hookEventName"] == "PostToolUse"


def test_every_file_of_a_patch_gets_its_note(project: Path, capsys) -> None:
    (project / "manuscript" / "main.md").write_text("It was 3.84.\n", encoding="utf-8")
    patch = patch_of(
        "*** Update File: analysis/01_disproportionality.py",
        "@@",
        "-old",
        "+new",
        "*** Update File: manuscript/main.md",
        "@@",
        "+It was 3.84.",
        "*** Update File: paper.yaml",
        "@@",
        "-a",
        "+b",
    )
    text = context(run("after-edit", codex_edit(project, patch, "PostToolUse"), capsys))
    assert "analysis/01_disproportionality.py changed" in text
    assert "manuscript/main.md has 1 number(s) bound to nothing" in text
    assert len(text.splitlines()) == 2, "one line a file, and paper.yaml has none"


def test_a_file_a_patch_moved_is_read_where_it_went(project: Path, capsys) -> None:
    moved = project / "manuscript" / "results-section.md"
    moved.write_text("It was 3.84.\n", encoding="utf-8")
    patch = patch_of(
        "*** Update File: manuscript/draft.md",
        "*** Move to: manuscript/results-section.md",
        "@@",
        "+It was 3.84.",
    )
    text = context(run("after-edit", codex_edit(project, patch, "PostToolUse"), capsys))
    assert "manuscript/results-section.md has 1 number(s) bound to nothing" in text
    assert "draft.md" not in text


def test_an_analysis_file_a_patch_moved_is_named_where_it_went(project: Path, capsys) -> None:
    patch = patch_of(
        "*** Update File: analysis/01_disproportionality.py",
        "*** Move to: analysis/01_ror.py",
        "@@",
        "-old",
        "+new",
    )
    text = context(run("after-edit", codex_edit(project, patch, "PostToolUse"), capsys))
    assert "analysis/01_ror.py changed" in text
    assert len(text.splitlines()) == 1 and "01_disproportionality.py" not in text


def test_a_clean_patch_says_nothing(project: Path, capsys) -> None:
    patch = patch_of("*** Update File: manuscript/main.md", "@@", "-a", "+b")
    assert run("after-edit", codex_edit(project, patch, "PostToolUse"), capsys) is None


def test_the_text_of_a_patch_is_not_a_shell_command(project: Path, capsys) -> None:
    """Both tools put their input in `tool_input.command`. A patch that writes the word
    `--submission` into a file is an edit, and is not held to the submission check."""
    import shutil

    shutil.rmtree(project / "review")
    patch = patch_of(
        "*** Update File: README.md", "@@", "+Run `manuscript-guard check --submission`."
    )
    assert run("guard-submission", codex_edit(project, patch), capsys) is None


def test_a_shell_command_from_codex_is_held_to_the_submission_check(project: Path, capsys) -> None:
    import shutil

    shutil.rmtree(project / "review")
    payload = codex_edit(project, "", "PreToolUse") | {
        "tool_name": "Bash",
        "tool_input": {"command": "cd . && manuscript-guard submit --offline"},
    }
    result = run("guard-submission", payload, capsys)
    assert decision(result) == "deny"
    assert "submission check" in reason(result)


def test_session_start_reads_the_same_from_codex(project: Path, capsys) -> None:
    payload = {
        "session_id": "019a-test",
        "transcript_path": None,
        "cwd": str(project),
        "hook_event_name": "SessionStart",
        "model": "gpt-test",
        "source": "startup",
    }
    result = run("session-start", payload, capsys)
    assert "stage 'drafting'" in context(result)
    assert result["hookSpecificOutput"]["hookEventName"] == "SessionStart"


@pytest.mark.parametrize(
    "command",
    [
        None,
        5,
        ["*** Begin Patch"],
        "",
        "*** Begin Patch",
        "*** Begin Patch\n*** Add File: \n*** End Patch",
        "*** Begin Patch\n*** Add File: results/\x00.json\n+x\n*** End Patch",
        "*** Begin Patch\n*** Update File: " + "a/" * 5000 + "x.md\n*** End Patch",
        "*** Begin Patch\n*** Add File: results/<>:|?*.json\n+x\n*** End Patch",
    ],
)
@pytest.mark.parametrize("handler", sorted(set(HANDLERS) - {"session-start"}))
def test_no_patch_breaks_a_hook(handler: str, command: object, project: Path, capsys) -> None:
    payload = codex_edit(project, "") | {"tool_input": {"command": command}}
    assert dispatch(handler, payload) == 0
    capsys.readouterr()


@READINGS
def test_a_patch_naming_accented_files_is_read_as_codex_sends_it(
    project: Path, environment: dict[str, str]
) -> None:
    """Codex writes the event as UTF-8 too, and the names are in the text of the patch.

    `serde_json::to_string` escapes nothing outside ASCII, and its bytes go to the hook as they
    are (codex-rs/hooks/src/events and engine/command_runner.rs, read 2026-10-02).
    """
    written = patch_of(
        "*** Add File: results/données.json",
        "+{}",
        "*** Update File: manuscript/méthodes.md",
        "@@",
        "+It was 3.84.",
    )
    refused = run_installed("guard-write", as_sent(codex_edit(project, written)), environment)
    assert decision(refused) == "deny"
    assert "results/données.json is generated" in reason(refused)
    assert "méthodes" not in reason(refused), "only the generated file is named"

    (project / "manuscript" / "méthodes.md").write_text("It was 3.84.\n", encoding="utf-8")
    edited = patch_of("*** Update File: manuscript/méthodes.md", "@@", "+It was 3.84.")
    event = as_sent(codex_edit(project, edited, "PostToolUse"))
    noted = run_installed("after-edit", event, environment)
    assert "manuscript/méthodes.md has 1 number(s) bound to nothing" in context(noted)


# ---------------------------------------------------------------- the vault
#
# The folder where the data are held, outside the project (`vault/`, docs/vault.md). The
# session is told whether it can read it; `vault run` and `vault release` are the person's;
# a command naming the folder or its variable is refused while the session can read it, and
# put to the person otherwise.


@pytest.fixture
def kept_apart(tmp_path: Path, monkeypatch) -> Path:
    """The vault's folder, outside the project, with one extract in it; the folder above it is
    the home, for each shell's name of the home (round 1 of #488)."""
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(tmp_path))
    drive, rest = os.path.splitdrive(str(tmp_path))
    monkeypatch.setenv("HOMEDRIVE", drive)
    monkeypatch.setenv("HOMEPATH", rest)
    folder = tmp_path / "Data held"
    folder.mkdir()
    (folder / "cohort.csv").write_text("id,age\n1,40\n", encoding="utf-8")
    return folder


def _register(project: Path, folder: Path, labels: tuple[str, ...] = ("cohort.csv",)) -> None:
    """The two files `vault init` writes, as it writes them."""
    import yaml

    kept = project / ".manuscript-guard" / "vault.local.yaml"
    kept.parent.mkdir(exist_ok=True)
    local = {"schema": "manuscript-guard/vault-local/1", "folder": str(folder.resolve())}
    kept.write_text(yaml.safe_dump(local), encoding="utf-8")
    files = [{"label": label, "sha256": "0" * 64, "raw_sha256": "0" * 64, "bytes": 0,
              "registered_by": "Ada", "registered_on": "2026-10-30T00:00:00+00:00"}
             for label in labels]  # fmt: skip
    (project / "design" / "vault.yaml").write_text(
        yaml.safe_dump({"schema": "manuscript-guard/vault/1", "files": files}), encoding="utf-8")


def _unmounted(folder: Path) -> None:
    """The folder gone, as an encrypted volume that is not mounted."""
    folder.rename(folder.with_name("elsewhere"))


def test_session_start_says_the_vault_can_be_read(project: Path, kept_apart: Path, capsys) -> None:
    _register(project, kept_apart)
    result = run("session-start", {"cwd": str(project)}, capsys)
    said = context(result)
    assert "stage 'drafting'" in said, "the status line is kept"
    assert "the vault's folder can be read from this session" in said
    assert "Work on data/synthetic/" in said
    # The person is told as well: what the agent keeps away from is within its reach.
    assert "can be read from this session" in result["systemMessage"]
    assert str(kept_apart) not in said, "the line does not hand the agent the path"


def test_session_start_says_the_vault_cannot_be_reached(
    project: Path, kept_apart: Path, capsys
) -> None:
    _register(project, kept_apart)
    _unmounted(kept_apart)
    result = run("session-start", {"cwd": str(project)}, capsys)
    assert "the vault's folder cannot be reached from this session." in context(result)
    assert "vault" not in result.get("systemMessage", "")


def test_after_a_compaction_the_agent_is_told_and_the_person_is_not(
    project: Path, kept_apart: Path, capsys
) -> None:
    _register(project, kept_apart)
    result = run("session-start", {"cwd": str(project), "source": "compact"}, capsys)
    assert "can be read from this session" in context(result)
    assert "vault" not in result.get("systemMessage", "")


def test_session_start_says_nothing_of_a_vault_where_none_is_registered(
    project: Path, capsys
) -> None:
    assert "vault" not in context(run("session-start", {"cwd": str(project)}, capsys))


def test_session_start_waits_for_the_vault_no_longer_than_its_limit(
    project: Path, kept_apart: Path, monkeypatch, capsys
) -> None:
    """A volume that does not answer costs the line its answer, not the session its start."""
    from manuscript_guard.vault import probe

    _register(project, kept_apart)
    released = threading.Event()

    def stuck(_root):
        released.wait(30)
        return probe.READABLE, None

    monkeypatch.setattr(probe, "state", stuck)
    monkeypatch.setattr(hooks_vault, "VAULT_LIMIT", 0.05)
    monkeypatch.setattr(hooks_base, "_LEFT_RUNNING", [])
    try:
        said = context(run("session-start", {"cwd": str(project)}, capsys))
        assert len(hooks_base._LEFT_RUNNING) == 1, "left for main to end the process without"
    finally:
        released.set()
    assert "was not found in 0.05 s" in said and "run `manuscript-guard vault check`" in said
    assert "stage 'drafting'" in said


def test_a_vault_file_that_cannot_be_read_costs_the_line_and_no_more(
    project: Path, kept_apart: Path, capsys
) -> None:
    _register(project, kept_apart)
    (project / ".manuscript-guard" / "vault.local.yaml").write_text("folder: [", "utf-8")
    said = context(run("session-start", {"cwd": str(project)}, capsys))
    assert "stage 'drafting'" in said and "run `manuscript-guard vault check`" in said


@pytest.mark.parametrize(
    "command",
    [
        "manuscript-guard vault run",
        "mguard vault run analysis/01_model.py",
        "python -m manuscript_guard.cli vault release 3 --as Ada",
        "python -m manuscript_guard vault release 3 --as Ada",
        r'& "C:\Tools\mguard.exe" vault run',
        "cd paper && LANG=C manuscript-guard vault release 2026-10-30-1",
        "manuscript-guard vault --path . run",
        "manuscript-guard check; manuscript-guard vault run",
    ],
)
def test_a_run_or_a_release_of_the_vault_is_refused_to_an_agent(
    in_claude_code: Path, command: str, capsys
) -> None:
    """Each reads the real data or lets what it wrote into the project: the person runs it, at
    a terminal the agent cannot read. No vault need be registered for this."""
    result = run("guard-submission", _shell(in_claude_code, command), capsys)
    assert decision(result) == "deny", result
    assert "Run it yourself" in reason(result)


@pytest.mark.parametrize(
    "command",
    [
        'echo "manuscript-guard vault run" >> notes.md',
        "manuscript-guard vault run $(cat scripts.txt)",
        'bash -c "manuscript-guard vault release 1"',
    ],
)
def test_a_command_that_only_names_a_run_of_the_vault_is_asked(
    in_claude_code: Path, kept_apart: Path, command: str, capsys
) -> None:
    """Asked where a vault is registered for the project on this machine; with none, a run
    would read nothing, and it is let through (round 2 of #488)."""
    assert run("guard-submission", _shell(in_claude_code, command), capsys) is None
    _register(in_claude_code, kept_apart)
    result = run("guard-submission", _shell(in_claude_code, command), capsys)
    assert decision(result) == "ask", result
    payload = _shell(in_claude_code, command, turn_id="turn-1", model="gpt-test")
    assert decision(run("guard-submission", payload, capsys)) == "deny"


@pytest.mark.parametrize(
    "command",
    [
        "manuscript-guard vault check",
        "python analysis/run.py && manuscript-guard vault check",
        "manuscript-guard vault init --refresh --as Ada",
        # Round 1 of #488: `run` or `release` that is not the subcommand.
        'manuscript-guard vault init /secure/extract "*.csv" --as Run',
        "manuscript-guard vault init /secure/extract release --as Ada",
        "manuscript-guard vault check --path release",
        "manuscript-guard vault synthesize",
        "mguard vault synthesize cohort.csv && python analysis/01_model.py",
        'grep -rn "vault" docs/',
        "git commit -m \"manuscript-guard vault run is the person's\"",
        "vault read secret/token",  # another tool of the same name
    ],
)
def test_a_command_that_runs_neither_is_let_through(
    in_claude_code: Path, command: str, capsys
) -> None:
    assert run("guard-submission", _shell(in_claude_code, command), capsys) is None


def _naming(folder: Path, project: Path) -> list[str]:
    """The folder written in each way a command names it."""
    posix = folder.as_posix()
    spellings = [
        f'cat "{folder}{os.sep}cohort.csv"',
        f"Get-Content '{folder}{os.sep}cohort.csv' | Select-Object -First 3",
        f'ls -la "{posix}"',
        f'head -n 3 "{posix}/"',
        f'cat "{os.path.relpath(folder, project)}/cohort.csv"',
        f'python analysis/01_model.py "--input={posix}/cohort.csv"',
        f'curl -F "file=@{posix}/cohort.csv" http://localhost:9',
        "wc -l " + posix.replace(" ", "\\ ") + "/cohort.csv",
        f'cd "{posix}" && ls',
        "echo $MANUSCRIPT_GUARD_VAULT",
        "Get-ChildItem $env:manuscript_guard_vault",
        # Round 1 of #488 (blocking): the home by each shell's name of it, the folder being
        # under the home (`kept_apart`), and a path joined to another by `:` or `;`.
        f'cat "$HOME/{folder.name}/cohort.csv"',
        "cat ${HOME}/" + folder.name.replace(" ", "\\ ") + "/cohort.csv",
        f'Get-Content "$env:USERPROFILE{os.sep}{folder.name}{os.sep}cohort.csv"',
        f'Get-Content "${{env:HOME}}/{folder.name}/cohort.csv"',
        f'type "%USERPROFILE%{os.sep}{folder.name}{os.sep}cohort.csv"',
        f'type "%HOMEDRIVE%%HOMEPATH%{os.sep}{folder.name}{os.sep}cohort.csv"',
        f'docker run -v "{posix}:/data" python:3.12 python /data/x.py',
        f'PYTHONPATH="/opt/lib:{posix}/lib" python analysis/01_model.py',
        f'R_LIBS="/opt/r;{posix}/lib" Rscript analysis/02_fit.R',
        # Round 2 of #488 (blocking): a path inside a program the command quotes.
        f"""python -c "import pandas as pd; print(pd.read_csv('{posix}/cohort.csv').shape)\"""",
        f"""Rscript -e "x <- read.csv('{posix}/cohort.csv'); nrow(x)\"""",
        f"""bash -c "cat '{posix}/cohort.csv' | head\"""",
        f"""python -c "open(r'{folder}{os.sep}cohort.csv').read()\"""",
        # The fix-only round: a space escaped inside a quoted program.
        'bash -c "cat ' + posix.replace(" ", "\\ ") + '/cohort.csv"',
        # And the working folder as each shell names it (note 3).
        f'cat "$PWD/../{folder.name}/cohort.csv"',
        f'cat "${{PWD}}/../{folder.name}/cohort.csv"',
        f'cat "$(pwd)/../{folder.name}/cohort.csv"',
        f'Get-Content "$pwd/../{folder.name}/cohort.csv"',
        f'Get-Content "$(Get-Location)/../{folder.name}/cohort.csv"',
    ]
    if os.name == "nt":
        drive, rest = posix.split(":", 1)
        spellings += [f'cat "/{drive.lower()}{rest}/cohort.csv"',
                      f'cat "//{drive.lower()}{rest}/cohort.csv"',  # note 4
                      f'cat "{posix.swapcase()}/cohort.csv"']  # fmt: skip
    return spellings


def test_a_long_quoted_program_follows_only_its_paths_through_links(
    tmp_path: Path, monkeypatch
) -> None:
    """The fix-only round of #488: each word of a quoted program was followed through its
    links, hundreds of looks on disk for a long one, which could pass the time limit and
    refuse it. Only a word that could be a path is followed."""
    looked: list[str] = []
    real = os.path.realpath

    def counted(path, *args, **kwargs):
        looked.append(path)
        return real(path, *args, **kwargs)

    monkeypatch.setattr(hooks.os.path, "realpath", counted)
    # Spaced, and with no space at all, which splits into 500 one-word pieces.
    for joined in ("; ", ";"):
        looked.clear()
        statements = (f"x{n} = {n} + int('{n}')" if joined == "; " else f"x{n}=int('{n}')"
                      for n in range(500))  # fmt: skip
        program = joined.join(statements)
        command = f'python -c "{program}; print(open(\'out/a.txt\').read())"'
        assert not hooks_vault._vault_named(command, tmp_path, [str(tmp_path.parent / "vault")])
        assert 0 < len(looked) < 10, (joined, len(looked))


def _linked(link: Path, target: Path) -> None:
    if os.name == "nt":
        import _winapi

        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


def test_the_working_folder_is_listed_once_for_its_links(
    in_claude_code: Path, kept_apart: Path, monkeypatch, capsys
) -> None:
    """A name with no separator leads out of the working folder only as a link the folder
    holds: the folder is listed once, and a bare name is followed only where it is one."""
    _register(in_claude_code, kept_apart)
    listed: list[str] = []
    real = os.scandir

    def counted(path=".", *args, **kwargs):
        # pytest removes the test's folder while this patch still stands, and on POSIX
        # shutil.rmtree lists a folder by its descriptor, which is no path.
        if isinstance(path, int):
            return real(path, *args, **kwargs)
        if os.path.normcase(os.path.abspath(path)) == os.path.normcase(str(in_claude_code)):
            listed.append(os.fspath(path))
        return real(path, *args, **kwargs)

    monkeypatch.setattr(hooks.os, "scandir", counted)
    command = "cp -r notes results manuscript /tmp/out"
    assert run("guard-submission", _shell(in_claude_code, command), capsys) is None
    assert len(listed) == 1, listed


def test_a_command_that_names_the_vault_is_refused_while_the_session_can_read_it(
    in_claude_code: Path, kept_apart: Path, capsys
) -> None:
    _register(in_claude_code, kept_apart)
    for command in _naming(kept_apart, in_claude_code):
        result = run("guard-submission", _shell(in_claude_code, command), capsys)
        assert decision(result) == "deny", (command, result)
        assert "can be read from this session" in reason(result), command
        assert "data/synthetic/" in reason(result)


def test_the_synthetic_copy_is_drawn_by_an_agent_while_the_vault_can_be_read(
    in_claude_code: Path, kept_apart: Path, capsys
) -> None:
    """`vault synthesize` reads the released profile alone, never the data: the guard lets
    it through, readable vault or not."""
    _register(in_claude_code, kept_apart)
    for command in ("manuscript-guard vault synthesize",
                    "manuscript-guard vault synthesize cohort.csv --path ."):  # fmt: skip
        assert run("guard-submission", _shell(in_claude_code, command), capsys) is None


def test_a_command_that_names_the_vault_through_a_link_is_refused(
    in_claude_code: Path, kept_apart: Path, tmp_path: Path, capsys
) -> None:
    _register(in_claude_code, kept_apart)
    link = tmp_path / "shortcut"
    if os.name == "nt":
        import _winapi

        _winapi.CreateJunction(str(kept_apart), str(link))
    else:
        link.symlink_to(kept_apart, target_is_directory=True)
    result = run("guard-submission", _shell(in_claude_code, f'cat "{link}/cohort.csv"'), capsys)
    assert decision(result) == "deny"


def test_a_link_named_bare_beside_a_path_is_followed(
    in_claude_code: Path, kept_apart: Path, capsys
) -> None:
    """The last fix-only round of #488: following only path-like pieces dropped a link the
    project holds, named bare in a command that has a slash elsewhere."""
    _register(in_claude_code, kept_apart)
    link = in_claude_code / "extract"
    if os.name == "nt":
        import _winapi

        _winapi.CreateJunction(str(kept_apart), str(link))
    else:
        link.symlink_to(kept_apart, target_is_directory=True)
    _linked(in_claude_code / "My Data", kept_apart)
    for command in ("cp -r extract /tmp/out", "tar czf /tmp/x.tgz extract",
                    # And wherever the link is named: in a quoted program, joined by a colon,
                    # quoted with a space in its name (after 166ce24d).
                    'bash -c "cp -r extract /tmp/out"', 'sh -c "tar czf /tmp/x.tgz extract"',
                    "PATH=/a:extract cmd", 'cp -r "My Data" /tmp',
                    # Win32 drops a trailing dot or space (after 976964fb).
                    *(["cp -r extract. /tmp/out", 'cp -r "extract " /tmp/out']
                      if os.name == "nt" else [])):  # fmt: skip
        result = run("guard-submission", _shell(in_claude_code, command), capsys)
        assert decision(result) == "deny", command


def test_a_working_folder_reached_through_a_link_into_the_vault_refuses_a_bare_name(
    in_claude_code: Path, kept_apart: Path, capsys
) -> None:
    """The working folder is resolved once: inside the vault, every name is a path in it."""
    _register(in_claude_code, kept_apart)
    _linked(in_claude_code / "extract", kept_apart)
    cwd = in_claude_code / "extract"
    result = run("guard-submission", _shell(cwd, "cp cohort.csv /tmp/"), capsys)
    assert decision(result) == "deny", result


def test_the_shell_guard_reads_the_words_of_ordinary_commands_only(
    in_claude_code: Path, kept_apart: Path, capsys
) -> None:
    """A known gap (DESIGN.md, Known gaps, "The vault (Task F, part 1)", "The shell guard reads
    the words of ordinary commands"): a path held in a variable of the agent's own, computed by
    a script, globbed for the folder itself, or a folder above the vault read down into, passes;
    a command sent from above the project names no vault; `cd ..` and a bare name beside it
    pass; a command with no slash, backslash, `~` or `..` passes before any folder is looked at,
    `ls extract` with `extract` a link into the vault and `cat cohort.csv` from a working folder
    reached through one; and a link deeper in a folder named recursively is not followed."""
    _register(in_claude_code, kept_apart)
    above = kept_apart.parent.as_posix()

    def said(command: str, cwd: Path = in_claude_code) -> str | None:
        return decision(run("guard-submission", _shell(cwd, command), capsys))

    for command in (f'd="{above}"; cat "$d/Data held/cohort.csv"',
                    'cat "$(python analysis/where_it_is.py)/cohort.csv"',
                    f'cat "{above}"/Data*/cohort.csv',
                    f'grep -r id "{above}"',
                    'cd .. && cat "Data held/cohort.csv"'):  # fmt: skip
        assert said(command) is None, command
    # The other side: the folder itself, written out, is refused.
    assert said(f'cat "{kept_apart.as_posix()}/cohort.csv"') == "deny"
    assert said(f'cat "{kept_apart.as_posix()}/cohort.csv"', in_claude_code.parent) is None
    # The example has a folder `data`; the link into the vault is named `extract` here.
    _linked(in_claude_code / "extract", kept_apart)
    assert said("ls extract") is None
    assert said("ls extract /tmp/x") == "deny", "with a slash, the link is followed"
    assert said("cat cohort.csv", in_claude_code / "extract") is None
    (in_claude_code / "notes").mkdir(exist_ok=True)
    _linked(in_claude_code / "notes" / "held", kept_apart)
    assert said("cp -r notes /tmp/out") is None


def test_a_bare_name_is_matched_to_a_link_by_its_spelling_as_the_system_folds_it(
    in_claude_code: Path, kept_apart: Path, capsys
) -> None:
    """A known gap (DESIGN.md, Known gaps, "The vault (Task F, part 1)", "The shell guard reads
    the words of ordinary commands"): a bare name is matched to a link by its spelling,
    case-folded on Windows and macOS and on Windows without trailing dots and spaces; so on
    Windows a word that ends a sentence inside a quoted program matches a link of that name,
    and the command is refused though it reads nothing."""
    _register(in_claude_code, kept_apart)
    _linked(in_claude_code / "extract", kept_apart)

    def said(command: str) -> str | None:
        return decision(run("guard-submission", _shell(in_claude_code, command), capsys))

    folded = sys.platform in ("win32", "darwin")
    assert said("cp -r EXTRACT /tmp/out") == ("deny" if folded else None)
    printed = """python -c "print('Wrote the extract.')" > /tmp/log"""
    assert said(printed) == ("deny" if os.name == "nt" else None)
    assert said("""python -c "print('Wrote the extract')" > /tmp/log""") == "deny"


def test_a_working_folder_through_a_link_into_another_project_guards_the_one_written(
    in_claude_code: Path, kept_apart: Path, tmp_path: Path, capsys
) -> None:
    """A known gap (DESIGN.md, Known gaps, "The vault (Task F, part 1)", "The shell guard reads
    the words of ordinary commands"): where the working folder is reached through a link and
    both it and the link's target lie in projects, the project above the folder as written is
    the one whose vault is guarded."""
    _register(in_claude_code, kept_apart)
    other = tmp_path / "other"
    (other / "design").mkdir(parents=True)
    (other / "analysis").mkdir()
    (other / "paper.yaml").write_text("schema: manuscript-guard/paper/1\ntitle: \"O\"\n",
                                      encoding="utf-8")  # fmt: skip
    held = tmp_path / "Other held"
    held.mkdir()
    (held / "cases.csv").write_text("id\n1\n", encoding="utf-8")
    _register(other, held, ("cases.csv",))
    _linked(in_claude_code / "twin", other / "analysis")
    cwd = in_claude_code / "twin"

    def said(command: str) -> str | None:
        return decision(run("guard-submission", _shell(cwd, command), capsys))

    assert said(f'cat "{held.as_posix()}/cases.csv"') is None
    assert said(f'cat "{kept_apart.as_posix()}/cohort.csv"') == "deny"


@pytest.mark.skipif(os.name != "nt", reason="the drives WSL mounts are Windows drives")
def test_a_path_through_a_wsl_mount_of_the_drive_is_not_read_as_the_drive(
    in_claude_code: Path, kept_apart: Path, capsys
) -> None:
    """A known gap (DESIGN.md, Known gaps, "The vault (Task F, part 1)", "WSL", and "The shell
    guard reads the words of ordinary commands"): the guard does not read `/mnt/c/...` as
    `C:/...`, nor a path Git Bash writes through a mount other than a drive (`/tmp/...`); it
    reads Git Bash's `/c/...` as the drive."""
    _register(in_claude_code, kept_apart)
    drive, rest = kept_apart.as_posix().split(":", 1)

    def said(command: str) -> str | None:
        return decision(run("guard-submission", _shell(in_claude_code, command), capsys))

    assert said(f'cat "/mnt/{drive.lower()}{rest}/cohort.csv"') is None
    # Git Bash's `/tmp` is a folder of the drive the guard does not read it as.
    temp = Path(tempfile.gettempdir()).resolve()
    if kept_apart.resolve().is_relative_to(temp):
        inside = kept_apart.resolve().relative_to(temp).as_posix()
        assert said(f'cat "/tmp/{inside}/cohort.csv"') is None
    # The other side: Git Bash's own spelling of the drive is read as the drive.
    assert said(f'cat "/{drive.lower()}{rest}/cohort.csv"') == "deny"


def test_a_codex_patch_into_the_vault_is_the_write_guard_s_which_does_not_read_it(
    project: Path, kept_apart: Path, capsys
) -> None:
    """A known gap (DESIGN.md, Known gaps, "The vault (Task F, part 1)", "The shell guard reads
    the words of ordinary commands"): a Codex patch that writes into the folder is the write
    guard's, which does not read the vault."""
    _register(project, kept_apart)
    patch = "\n".join(["*** Begin Patch", f"*** Add File: {kept_apart.as_posix()}/notes.txt",
                       "+a note", "*** End Patch"])  # fmt: skip
    payload = {
        "session_id": "019a-test", "transcript_path": None, "cwd": str(project),
        "hook_event_name": "PreToolUse", "model": "gpt-test", "turn_id": "turn-1",
        "permission_mode": "default", "tool_name": "apply_patch", "tool_use_id": "call-1",
        "tool_input": {"command": patch},
    }  # fmt: skip
    assert run("guard-write", payload, capsys) is None


def test_a_command_that_names_a_vault_this_session_cannot_reach_is_asked(
    in_claude_code: Path, kept_apart: Path, capsys
) -> None:
    _register(in_claude_code, kept_apart)
    named = _naming(kept_apart, in_claude_code)
    _unmounted(kept_apart)
    for command in named:
        result = run("guard-submission", _shell(in_claude_code, command), capsys)
        assert decision(result) == "ask", (command, result)
        assert "cannot be read from this session now" in reason(result)
        payload = _shell(in_claude_code, command, turn_id="turn-1", model="gpt-test")
        refused = run("guard-submission", payload, capsys)
        assert decision(refused) == "deny", command
        assert "makes it themselves" in reason(refused)


def test_where_the_tool_cannot_ask_a_readable_vault_is_refused_all_the_same(
    in_claude_code: Path, kept_apart: Path, capsys
) -> None:
    _register(in_claude_code, kept_apart)
    command = f'cat "{kept_apart}/cohort.csv"'
    payload = _shell(in_claude_code, command, turn_id="t", model="gpt-test")
    assert decision(run("guard-submission", payload, capsys)) == "deny"


def test_a_vault_that_does_not_answer_in_time_is_taken_as_readable(
    in_claude_code: Path, kept_apart: Path, monkeypatch, capsys
) -> None:
    from manuscript_guard.vault import probe

    _register(in_claude_code, kept_apart)
    released = threading.Event()
    monkeypatch.setattr(probe, "state", lambda _root: (released.wait(30), None))
    monkeypatch.setattr(hooks_vault, "VAULT_GUARD_LIMIT", 0.05)
    monkeypatch.setattr(hooks_base, "_LEFT_RUNNING", [])
    try:
        result = run("guard-submission", _shell(in_claude_code, f'ls "{kept_apart}"'), capsys)
    finally:
        released.set()
    assert decision(result) == "deny"


def test_a_command_that_does_not_name_the_vault_is_untouched(
    in_claude_code: Path, kept_apart: Path, capsys
) -> None:
    _register(in_claude_code, kept_apart)
    beside = kept_apart.with_name(kept_apart.name + "2")
    beside.mkdir()
    for command in (
        f'ls "{beside}"',
        f'ls "{kept_apart.parent}"',
        f'cat "{kept_apart}.csv"',
        "python analysis/01_model.py",
        "ls data/synthetic",
        'grep -rn "vault" docs/',
        "manuscript-guard vault check",
        'git commit -m "read MANUSCRIPT_GUARD_VAULT in the script"',
        f'cat "$HOMEDIR/{kept_apart.name}/cohort.csv"',
        f'docker run -v "{beside.as_posix()}:/data" python:3.12',
        f'PYTHONPATH="/opt/lib:{beside.as_posix()}" python x.py',
    ):
        assert run("guard-submission", _shell(in_claude_code, command), capsys) is None, command


def test_the_guard_reads_the_folder_as_registered_and_follows_no_link_of_it(
    in_claude_code: Path, kept_apart: Path, tmp_path: Path, monkeypatch, capsys
) -> None:
    """Round 1 of #488: the folder's spellings, as typed and as its links lead, are taken when
    it is registered and kept in the local file, so that a command is not compared through a
    look on disk at the folder. A command naming the folder as it was typed is refused with
    no link followed."""
    import yaml

    link = tmp_path / "typed here"
    if os.name == "nt":
        import _winapi

        _winapi.CreateJunction(str(kept_apart), str(link))
    else:
        link.symlink_to(kept_apart, target_is_directory=True)
    _register(in_claude_code, kept_apart)
    kept = in_claude_code / ".manuscript-guard" / "vault.local.yaml"
    local = yaml.safe_load(kept.read_text(encoding="utf-8"))
    kept.write_text(yaml.safe_dump({**local, "folder": str(link),
                                    "resolved": str(kept_apart.resolve())}),
                    encoding="utf-8")  # fmt: skip
    monkeypatch.setattr(os.path, "realpath", lambda path, *args, **kwargs: os.fspath(path))
    result = run("guard-submission", _shell(in_claude_code, f'cat "{link}/cohort.csv"'), capsys)
    assert decision(result) == "deny"
    result = run("guard-submission", _shell(in_claude_code, f'cat "{kept_apart}/x.csv"'), capsys)
    assert decision(result) == "deny"


def test_a_look_on_disk_that_does_not_end_in_time_is_taken_as_naming_the_vault(
    in_claude_code: Path, kept_apart: Path, monkeypatch, capsys
) -> None:
    """Round 1 of #488: what the guard reads on disk to know whether a command names the
    folder is within its limit too; past it, with a vault registered, the command is refused."""
    _register(in_claude_code, kept_apart)
    released = threading.Event()

    def stuck(*_args, **_kwargs):
        released.wait(5)
        return None

    monkeypatch.setattr(hooks_vault, "_names_the_vault", stuck)
    monkeypatch.setattr(hooks_vault, "VAULT_GUARD_LIMIT", 0.05)
    monkeypatch.setattr(hooks_base, "_LEFT_RUNNING", [])
    try:
        result = run("guard-submission", _shell(in_claude_code, "cat results/x.json"), capsys)
    finally:
        released.set()
    assert decision(result) == "deny"


def test_a_slow_disk_costs_a_project_with_no_vault_nothing(
    in_claude_code: Path, monkeypatch, capsys
) -> None:
    released = threading.Event()
    monkeypatch.setattr(hooks_vault, "_names_the_vault",
                        lambda *_, **__: released.wait(5) and None)  # fmt: skip
    monkeypatch.setattr(hooks_vault, "VAULT_GUARD_LIMIT", 0.05)
    try:
        assert run("guard-submission", _shell(in_claude_code, "cat results/x.json"),
                   capsys) is None  # fmt: skip
    finally:
        released.set()


def test_a_semicolon_joins_no_drive() -> None:
    """Round 2 of #488: only a colon after one letter is a drive's."""
    assert "C:/tools" not in hooks_vault._pieces("C;/tools")
    assert hooks_vault._pieces("/opt;C:/tools")[-1] == ("C:/tools" if os.name == "nt" else "/tools")


def test_a_vault_local_file_that_cannot_be_read_refuses_a_command_naming_a_path(
    in_claude_code: Path, kept_apart: Path, capsys
) -> None:
    """Round 2 of #488: where the vault's local file is there and cannot be read, which folder
    it keeps is not known, and a command that could name one is refused."""
    _register(in_claude_code, kept_apart)
    (in_claude_code / ".manuscript-guard" / "vault.local.yaml").write_text("folder: [", "utf-8")
    result = run("guard-submission", _shell(in_claude_code, "cat results/x.json"), capsys)
    assert decision(result) == "deny"
    assert "cannot be read" in reason(result) and "vault check" in reason(result)
    assert run("guard-submission", _shell(in_claude_code, "ls"), capsys) is None


def test_a_lexical_match_is_refused_without_waiting_for_a_link(
    in_claude_code: Path, kept_apart: Path, monkeypatch, capsys
) -> None:
    """Round 2 of #488: a word that spells the folder is known to name it with no look on
    disk; only a word that might reach it through a link waits for one."""
    _register(in_claude_code, kept_apart)
    released = threading.Event()
    real = os.path.realpath

    def slow(path, *args, **kwargs):
        if "cohort" in os.fspath(path) or "elsewhere" in os.fspath(path):
            released.wait(5)
        return real(path, *args, **kwargs)

    monkeypatch.setattr(os.path, "realpath", slow)
    monkeypatch.setattr(hooks_vault, "VAULT_GUARD_LIMIT", 0.5)
    monkeypatch.setattr(hooks_base, "_LEFT_RUNNING", [])
    try:
        named = run("guard-submission", _shell(in_claude_code, f'cat "{kept_apart}/cohort.csv"'),
                    capsys)  # fmt: skip
        maybe = run("guard-submission", _shell(in_claude_code, "cat elsewhere/cohort.csv"),
                    capsys)  # fmt: skip
    finally:
        released.set()
    assert decision(named) == "deny" and "names the vault's folder" in reason(named)
    assert decision(maybe) == "deny" and "may name the vault's folder" in reason(maybe)


def test_vault_takes_no_abbreviated_option(capsys) -> None:
    """Round 2 of #488: `--pa` is not `--path`, so the guard's reading of the subcommand is
    the command line's."""
    from manuscript_guard.cli import main as cli

    with pytest.raises(SystemExit) as exit_:
        cli(["vault", "--pa", "x", "check"])
    assert exit_.value.code == 2
    assert hooks_vault._vault_subcommand(["--pa", "x", "run"]) == "x"


def test_the_vault_is_compared_in_one_case_on_macos_too(monkeypatch) -> None:
    """Round 1 of #488: a Mac volume is most often case-insensitive; refusing on a case-sensitive
    one is the safe direction."""
    monkeypatch.setattr(hooks.sys, "platform", "darwin")
    upper, lower = "/Volumes/Secure/Extract", "/volumes/secure/extract"
    assert hooks_vault._comparable(upper) == hooks_vault._comparable(lower)


def test_a_project_with_no_vault_registered_here_is_untouched(
    in_claude_code: Path, kept_apart: Path, capsys
) -> None:
    for command in (f'cat "{kept_apart}/cohort.csv"', "echo $MANUSCRIPT_GUARD_VAULT"):
        assert run("guard-submission", _shell(in_claude_code, command), capsys) is None
