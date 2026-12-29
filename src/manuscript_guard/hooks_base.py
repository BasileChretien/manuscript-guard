"""What every hook handler shares.

The paths no editor may write and the words that name a submission; the reading of the
event an agent tool sends and the writing of the answer it reads (`_deny`, `_ask`,
`_context`); the files a call would edit, a patch's included; and the project a call is
about. `guard_rules.py` has the rules on an edit, `guard.py` asks them, and `hooks_write.py`
has the hook on an edit, which gives that answer on; `hooks_vault.py` has the vault's shell
guard; `hooks.py` has the other rules these serve, and the other handlers.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import sys
from pathlib import Path

from manuscript_guard import confidential

# Paths that no editor should write, relative to the project root. Each is generated, and
# editing one desynchronises it from whatever generates it.
FORBIDDEN = (
    ("results/", ".json", "results are machine-written; change the analysis and re-run it"),
    ("results/", ".sha256", "the digest is written with the fragment it covers"),
    ("build/", "", "everything in build/ is regenerated; edit the source instead"),
    (
        # Beside each LaTeX entry file (step 12).
        "manuscript/",
        "/mgvalues.sty",
        "the values file is written from the results by `manuscript-guard values`; change "
        "the analysis and run it again",
    ),
    (
        "profiles/reporting/",
        ".yaml",
        "checklist profiles are transcribed from the official document; "
        "edit the recipe and re-run `manuscript-guard transcribe`",
    ),
    (
        # The one file, named. A prefix of `checks/` with a suffix of `.csv` refused a project's
        # own `checks/evidence/table3.csv` — in the folder the checking skill tells a project to
        # keep its evidence in — with a sentence about the record of who checked what, which was
        # false of it. Everything else under `checks/` is the project's to write.
        "checks/decisions.csv",
        "",
        "the record of who checked what is appended to by `manuscript-guard checker import`; "
        "a decision nobody made cannot be written into it by hand",
    ),
    (
        "checks/bundles.csv",
        "",
        "the register of the pages sent to co-authors is appended to by `manuscript-guard "
        "checker build`; a page nobody built cannot be written into it by hand",
    ),
    (
        "checks/recap.md",
        "",
        "the recap is written from the record by `manuscript-guard checker recap`, and "
        "`checker recap --check` holds it to the record; a recap nobody made cannot be "
        "written by hand",
    ),
    (
        "design/plan.frozen.yaml",
        "",
        "it is the plan as it stood when the first results were written, kept by the emitter; "
        "change the plan in design/plan.md and say why under its Deviations",
    ),
    (
        "design/first_reads.yaml",
        "",
        "it is the record of each script's first read of each input, added to by the emitter "
        "and never rewritten; a read nobody made cannot be written into it by hand",
    ),
    (
        # What a repository answered when the author sent it a bundle, which G4 holds
        # `package.doi` to, and the history of every deposit action, appended to only.
        "deposit/receipts/",
        ".yaml",
        "a receipt is written by `manuscript-guard deposit` from what the repository answered; "
        "a deposit nobody made cannot be recorded by hand",
    ),
    (
        "deposit/history.yaml",
        "",
        "the history of deposits is appended to by `manuscript-guard deposit`, one action at a "
        "time, and never rewritten",
    ),
    (
        # An author's approval of a channel's text, which `communicate publish --post` holds
        # the text to, and the record of what a service answered when it was posted.
        "communication/approvals/",
        "",
        "an approval is written by `manuscript-guard communicate approve`, which the author "
        "runs as themselves; an approval nobody gave cannot be written by hand",
    ),
    (
        "communication/published/",
        "",
        "the record of what was posted is written by `manuscript-guard communicate publish` "
        "from what the service answered; a post nobody made cannot be recorded by hand, and "
        "one made cannot be unrecorded",
    ),
)

# The copy `related --take` keeps of an earlier output's project, under any output's id: its
# results, its design files and the record of their digests. The rest of the output's folder,
# the outputs an author copies in under `files/`, is the author's.
COPIED = (
    re.compile(r"^literature/related/[^/]+/(?:results/|design/|snapshot\.yaml$)"),
    "it is a file of an earlier project, copied with its digest by `manuscript-guard related "
    "--take`; change it there and take it again",
)

#: What a revision round keeps of the manuscript as the journal received it, and the round's
#: note, whose record of it an edit may not change (`guard_rules._baseline`). In any case
#: where the system compares names so, as `guard_rules._an_approval` has it.
_FOLDED = re.IGNORECASE if sys.platform in ("win32", "darwin") else 0
SENT_COPY = (
    re.compile(r"^revision/round-[^/]+/submitted/", _FOLDED),
    "it is the copy kept of the manuscript as the journal received it, which every claimed "
    "revision is checked against. `manuscript-guard respond --open` writes it, and `respond "
    "--sent <folder>` writes it again from the version that was sent",
)
#: What the writing assistant did for the paper, which the AI-use statement is made from
#: (`ai_use_record.py`), by the name a record is given. Its folder by any case, as the copies above.
ASSISTANT_RECORD = (
    re.compile(r"^ai-use/\d{4}-\d{2}-\d{2}-[0-9a-f]{8}\b[^/]*\.yaml$", _FOLDED),
    "it is the record of what the writing assistant did for the paper, kept by manuscript-guard as "
    "it happens; a change nobody accepted cannot be written into it by hand, nor one accepted "
    "taken out",
)
#: Any other file of that folder is the author's own, unless it says that it is a record.
BESIDE_RECORDS = re.compile(r"^ai-use/[^/]+\.yaml$", _FOLDED)
RECORD_SAYS = "manuscript-guard/assistant-record/"
ROUND_NOTE = re.compile(r"^revision/round-[^/]+\.yaml$", _FOLDED)

# Exempt from the rule above. Without this, the guard denies edits to
# `profiles/reporting/recipes/*.recipe.yaml` — the exact file its own denial message tells
# you to go and edit.
ALLOWED = ("profiles/reporting/recipes/",)

# Commands that mean a manuscript is about to leave the building. Matched against the whole
# command string rather than by a prefix rule: a leading env-var assignment or `cd x &&`
# defeats prefix matching, which is exactly how a submission slipped past the guard in the
# project that preceded this one.
#
# The command, under each name it is installed or run by: `mguard` is its second name, both
# end in `.exe` on Windows. Python runs it with no script at all, by the package or by a
# module of it: `python -m manuscript_guard`, `manuscript_guard.cli` and
# `manuscript_guard.__main__`, and by the path of the folder or of either file,
# `python src/manuscript_guard` and `.../manuscript_guard/cli.py`. The package's name is read
# as the tool wherever it stands, as the command's is, and not only after `-m` with a space:
# Python takes `-Im`, `-mmanuscript_guard` and a quote, a runner `--module`, and a line may
# be continued between the two (round 1 of #967). So `pip show manuscript_guard submit` is
# held too, as `pip show manuscript-guard submit` is. A quote may close the name, as in
# PowerShell's `& "C:\Tools\mguard.exe" submit`.
# tests/test_hooks.py holds the names to the ones `pyproject.toml` installs.
_TOOL = (
    r"(?:\b(?:manuscript-guard|mguard)(?:\.exe)?"
    r"|manuscript_guard(?:\.cli|\.__main__|[\\/](?:(?:cli|__main__)\.py)?)?)[\"']?\s+"
)
#: The modules `python -m` runs as the command: the command line's, and the package.
_MODULES = ("manuscript_guard.cli", "manuscript_guard")
# What follows a subcommand and may belong to it: up to a `;`, `&` or `|`, in quotes or not,
# and up to the end of the line unless it ends in `\` or a backtick, which is how bash and
# PowerShell continue one. The guard does not know which shell runs the command, so it
# reads on after either, and a PowerShell line that ends in a folder's backslash is read
# with the next. It stops in every case at the next invocation, a name of the command and
# a subcommand after it: a stage belongs to the nearest invocation before it. Without that,
# a build with no stage took the stage of the check a refusal names, later on the line,
# and a line that named the command n times cost n times its length.
_SAME_COMMAND = rf"(?:(?!{_TOOL}[A-Za-z])(?:[^\n;&|]|[\\`]\r?\n))*?"
SUBMISSION_MARKERS = re.compile(
    # The unambiguous ones: asking for a submission pack, for a build at the submission
    # stage, or for submission standards. `--stage submission` is a marker after `build`
    # only: after `check` it is the command a refusal tells its reader to run. And
    # `--submission` as an option of the tool, in the same invocation: alone, a sentence that
    # names the option, in a pull request's body or a file a heredoc writes, read as a
    # submission (athlete-leakage-study A5; Basile, 2026-12-11). The subcommand may stand in
    # quotes, `manuscript-guard "submit"`, which a shell hands on without them.
    _TOOL + r"[\"']?(?:submit\b|build\b" + _SAME_COMMAND + r"--stage[\s=]+[\"']?submission\b"
    r"|[A-Za-z]" + _SAME_COMMAND + r"--submission\b)|"
    # Moving a submission somewhere: an action verb near the pack or a built document.
    r"\b(?:zip|tar|scp|rsync|cp|copy|mv|move|curl|wget|mail|sendmail|git\s+push|"
    # The same verbs as PowerShell and Windows spell them, since on Windows an agent's shell
    # is PowerShell. `Copy-Item` and `Move-Item` are held by `copy` and `move` above. Not
    # `irm`, the short name of `Invoke-RestMethod`: it is also the French for MRI, and stands
    # in file names.
    r"compress-archive|send-mailmessage|invoke-webrequest|invoke-restmethod|iwr|"
    r"start-bitstransfer|robocopy|xcopy)\b"
    r"[^\n]{0,120}?(?:\bsubmission\b|\.docx\b)",
    re.IGNORECASE,
)

# What a refusal tells its reader to run. Spelled with `--stage`, because `--submission` is
# one of the markers above: told to run `check --submission`, an agent was refused again with
# the same lines and never saw the list. Both spellings give one verdict, and after `check`
# the stage is no marker, which is what lets this command through.
#
# A refusal says to run it on its own, and that is part of the advice. The command ends in
# the word `submission`, so after `cp`, `git push` or a folder named `Copy` on the same line
# the third alternative above matches it, and no spelling the documents give avoids the
# word.
FULL_CHECK = "manuscript-guard check --stage submission"


def _event_text() -> str:
    """The event, as the agent tool wrote it on standard input.

    Read as bytes and decoded as UTF-8, because that is what the tools write: Claude Code and
    Codex both send a name outside ASCII as its own bytes, with no escape. Left to Python,
    standard input is decoded in the ANSI code page on Windows, where `méthodes.md` arrived
    as `mÃ©thodes.md`, a file that does not exist, and a project kept under an accented
    folder was never found, so that no hook said or refused anything there.

    Bytes that are not UTF-8 are read in the encoding standard input was opened with, as they
    were before, and a byte that encoding cannot read is replaced, so that the event is kept:
    a letter lost from a file's own name leaves the folder and the extension by which the
    write guard knows a generated file.
    """
    stream = sys.stdin
    if stream is None:  # started with no standard input at all
        return ""
    buffer = getattr(stream, "buffer", None)
    if buffer is None:  # replaced by something that holds text, as a test does
        return stream.read()
    raw = buffer.read()
    try:
        return raw.decode("utf-8-sig")  # without the mark Windows PowerShell puts first
    except UnicodeDecodeError:
        return raw.decode(getattr(stream, "encoding", None) or "utf-8", errors="replace")


def _read_event() -> dict:
    try:
        return json.loads(_event_text() or "{}")
    except (json.JSONDecodeError, ValueError):
        return {}


def _emit(payload: dict) -> int:
    # `json.dumps` escapes everything outside ASCII, and that is what keeps the answer whole:
    # standard output is in the code page on Windows too, and the tool reads it as UTF-8.
    print(json.dumps(payload))
    return 0


def _deny(event: str, reason: str) -> int:
    return _emit(
        {
            "hookSpecificOutput": {
                "hookEventName": event,
                "permissionDecision": "deny",
                "permissionDecisionReason": reason,
            }
        }
    )


#: Said where the agent tool cannot put the call to the person: the call is refused, and the
#: author makes it.
_THEMSELVES = (
    "This agent tool cannot put the question to the author, so the call is refused: the "
    "author makes it themselves."
)


def _can_ask(payload: dict) -> bool:
    """Whether the agent tool that sent this event shows the person an "ask".

    Claude Code does, and is known by what it gives a hook: `CLAUDE_PROJECT_DIR` in the
    environment, and an event with no `turn_id`. Codex sends `turn_id` with every tool call,
    reads "ask" and does not support it yet, failing the hook and letting the call through
    (both tools' hook documentation, read 2026-10-15). A tool known by neither sign is
    refused, the direction in which the author is not bypassed.
    """
    return bool(os.environ.get("CLAUDE_PROJECT_DIR")) and "turn_id" not in payload


def _ask(event: str, reason: str, payload: dict) -> int:
    """Have the person approve the call where the agent tool can ask them, and refuse it,
    with the same reason, where it cannot."""
    if not _can_ask(payload):
        return _deny(event, f"{reason} {_THEMSELVES}")
    return _emit(
        {
            "hookSpecificOutput": {
                "hookEventName": event,
                "permissionDecision": "ask",
                "permissionDecisionReason": reason,
            }
        }
    )


def _context(event: str, text: str) -> int:
    return _emit({"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}})


# Codex edits files with one tool, `apply_patch`, and hands a hook the text of the patch where
# other tools hand it a path. These are the markers of that text as codex-rs spells them
# (apply-patch/src/parser.rs, read 2026-10-02).
PATCH_TOOL = "apply_patch"
_PATCH_BEGIN = "*** Begin Patch"
_PATCH_END = "*** End Patch"
_PATCH_ADD = "*** Add File: "
_PATCH_UPDATE = "*** Update File: "
_PATCH_DELETE = "*** Delete File: "
_PATCH_MOVE = "*** Move to: "
_PATCH_EOF = "*** End of File"
_HEREDOC_OPENERS = ("<<EOF", "<<'EOF'", '<<"EOF"')


def _patch_hunks(patch: str) -> list[tuple[str, str | None]]:
    """Each file an `apply_patch` envelope writes, and where it is moved to if it is.

    Read as Codex's own parser reads the envelope, because a looser reading refuses an edit
    to a manuscript that merely quotes a patch, and a stricter one misses a write Codex goes
    on to make:

    - nothing counts before `*** Begin Patch`, or after `*** End Patch`;
    - a header is a whole line of the envelope. Inside an update, where a line of the file's
      text begins with a space, `+` or `-`, only a marker at the very start of the line is
      one; elsewhere space around it is allowed;
    - `*** Move to:` is read once, and only before the first change to the file it moves,
      which an `*** End of File` line there is not;
    - the here-document some models wrap a patch in is taken off first.

    A deleted file is not written, so it is not here.
    """
    lines = [line.removesuffix("\r") for line in patch.strip().split("\n")]
    if len(lines) >= 4 and lines[0] in _HEREDOC_OPENERS and lines[-1].endswith("EOF"):
        lines = lines[1:-1]
    if lines[0].strip() != _PATCH_BEGIN:
        return []

    hunks: list[tuple[str, str | None]] = []
    updating = False
    may_move = False
    for line in lines[1:]:
        header = line.rstrip() if updating else line.strip()
        moves, may_move = may_move, may_move and header == _PATCH_EOF
        if header == _PATCH_END:
            break
        if header.startswith(_PATCH_ADD):
            hunks.append((header[len(_PATCH_ADD) :], None))
            updating = False
        elif header.startswith(_PATCH_DELETE):
            updating = False
        elif header.startswith(_PATCH_UPDATE):
            hunks.append((header[len(_PATCH_UPDATE) :], None))
            updating = may_move = True
        elif moves and header.startswith(_PATCH_MOVE):
            hunks[-1] = (hunks[-1][0], header[len(_PATCH_MOVE) :])
    return hunks


def patch_paths(patch: str, *, after: bool = False) -> list[str]:
    """The files an `apply_patch` envelope writes, each once, in the patch's order.

    Before the patch is applied, a moved file counts at both ends: its text changes where it
    is, and it lands where it goes. With `after`, it counts only where it now is.
    """
    names = [
        name
        for file, moved in _patch_hunks(patch)
        for name in ((moved or file,) if after else (file, moved))
        if name
    ]
    return list(dict.fromkeys(names))


def _edited_paths(payload: dict, *, after: bool = False) -> list[Path]:
    """The files a write is about to touch or, with `after`, has just touched.

    Most tools name one, in `file_path`. `notebook_path` is here because hooks.json registers
    NotebookEdit and that tool does not send `file_path` — so the matcher was live and the
    handler always returned None, making the notebook branch of the write guard dead.

    Codex's `apply_patch` names none: the patch's text arrives in `tool_input.command` and
    may write several files, each relative to the directory Codex is in.
    """
    tool_input = payload.get("tool_input", {})
    target = tool_input.get("file_path") or tool_input.get("notebook_path")
    if target:
        return [Path(target)]
    command = tool_input.get("command")
    if payload.get("tool_name") != PATCH_TOOL or not isinstance(command, str):
        return []
    base = Path(payload.get("cwd") or Path.cwd())
    return [base / name for name in patch_paths(command, after=after)]


def _or_nothing(reader, path: Path) -> str | None:
    """What `reader` says of one file, or None where it cannot be read.

    A patch names several files. One of them that cannot be read must not cost the others
    what the hook has to say about them.
    """
    try:
        return reader(path)
    except Exception:  # noqa: BLE001 - a hook must never break the session
        return None


def _relocated(root: Path) -> dict[str, str]:
    """Where `paths:` in paper.yaml puts `results/` and `build/`, for each one it moves.

    `results/` and `build/` are the defaults, but `paths:` can move either, and a guard that
    reads the literal names silently stops guarding when it does. G1 still catches the edit
    afterwards; preventing it is the write guard's whole job.

    A project that cannot be read moves nothing, and the guard stands on the default names:
    a `paper.yaml` saved in another encoding is the half-configured project a hook has to
    survive, and must not be what switches the guard off. One entry under `paths` in the
    wrong shape moves nothing itself, and the others still move their folders (`load_paths`):
    with `figures:` left empty beside `results: output`, an edit under `output/` went
    through.
    """
    from manuscript_guard.contracts import ContractError, load_paths

    try:
        project, _said = load_paths(root)
    except (ContractError, ValueError, OSError):
        # `ContractError` is what such a file raises now, in a sentence for `check` to print.
        # It was `UnicodeDecodeError`, a `ValueError`, and a paper.yaml that does not parse
        # had always raised this one: there the guard was switched off.
        return {}
    moved: dict[str, str] = {}
    # The manuscript's too, where the values file is written (round 1 of step 12).
    for name in ("results", "build", "manuscript"):
        try:
            configured = str(project.path(name).relative_to(root)).replace("\\", "/")
        except (ValueError, OSError):
            continue
        if configured and configured != name:
            moved[name] = configured
    return moved


def _relative_to_project(path: Path) -> tuple[Path, str] | None:
    """Find the project root above `path`, and the path relative to it."""
    from manuscript_guard.contracts import ContractError, find_root

    try:
        root = find_root(path.parent if path.suffix else path)
    except (ContractError, OSError):
        return None
    try:
        return root, str(path.resolve().relative_to(root)).replace("\\", "/")
    except (ValueError, OSError):
        return None


def _project_root(payload: dict) -> Path | None:
    """The project the event was sent from, or None where there is none.

    Asked before the gates are run, because the gates raise one error for two things: no
    `paper.yaml` above this folder, and a project with a file that cannot be parsed. The
    first is no business of a hook. The second is said, in `_cannot_check`.

    The folder is the one the event names, and the search goes upwards from it only. A
    command sent from above a project that enters it, `cd paper && manuscript-guard submit`,
    finds none here. The submission guard then looks at what the command names
    (`hooks_words._named_projects`); the session start says nothing.

    The search is `contracts.find_root`'s, made here because importing the contracts loads
    the project's schemas, about half a second, and the stop asks this at the end of every
    turn in every folder. `tests/test_hooks.py` holds the two to one answer.
    """
    try:
        here = Path(payload.get("cwd") or Path.cwd())
        theirs = confidential.marked(here)
        if theirs is not None and not theirs.why:
            return None
        here = here.resolve()
        return next((up for up in (here, *here.parents) if (up / "paper.yaml").exists()), None)
    except (OSError, RuntimeError, ValueError):  # a loop of links, a NUL in the name
        return None


def _cannot_check(error: Exception) -> str:
    """The project's own account of why it cannot be read, set in from the margin.

    It is written for the author and names the file: `check` prints the same sentence and
    exits 2. A YAML error runs over several lines, so each is set in.
    """
    return "\n".join(f"  {line}" for line in str(error).splitlines())


#: The gates, and the decisions, a hook stopped waiting for. `main` ends the process without
#: them.
_LEFT_RUNNING: list = []


def _recorded(exc: Exception, name: str) -> None:
    """Keep a record of a hook's failure on this machine, and say nothing: the agent's tool
    call goes ahead as before, and the next session's start says that a hook failed."""
    with contextlib.suppress(Exception):
        from manuscript_guard.diagnostics import crashes

        crashes.record(exc, kind=crashes.HOOK, name=name)
