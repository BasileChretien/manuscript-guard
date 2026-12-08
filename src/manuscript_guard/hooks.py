"""Hook handlers, reached through `manuscript-guard hook <event>`.

Routed through the CLI rather than shell scripts for two reasons. The console script is on
PATH on every platform once the package is installed, which shell scripts and `python3` are
not; and a handler that is ordinary Python is a handler that can be tested.

Three rules govern everything here.

**A hook must never break the session.** Any unexpected error exits 0 in silence. A guard
that crashes when a project is half-configured is worse than no guard, because the author
removes it and loses the guard that worked. One error is expected and is passed on: a file of
the project's own that cannot be parsed, which `check` reports in a sentence written for the
author. The submission guard refuses with that sentence and the session start says it.

**A hook must be fast.** `guard-write` and `after-edit` fire on every edit, so neither loads
the full gate set: the first is a path check, the second classifies numbers in one file.
Only `session-start`, the submission guard and `stop` run the gates. The first two fire
rarely. The stop fires at the end of every turn, and runs them only where the turn changed a
file it watches. The session start and the stop wait `CHECK_LIMIT` for them, and then say
that the check did not finish.

**A hook blocks only what is unambiguous.** Writing to a machine-written results file is
always wrong. Prose that trips the AI-writing lint is not, so that is reported as context,
never denied.

**A decision that is the author's is put to the author.** Sending the manuscript to model
providers without being asked (`review --run --yes`), naming who attested a value they
read in a source (`attested_by`), and releasing the paper from a check (`set` of an
earlier stage, of fewer guidelines or of another journal) are statements only the author
can make, and nothing else can tell an agent's from theirs. There the hook answers "ask",
and the agent tool shows the person the call and the reason before it runs. Claude Code
honours "ask". Codex reads it and does not support it yet: it fails the hook and lets the
call through. So where the tool is not known to ask, the hook refuses the call instead, with
the same reason, and the author makes it themselves. Running someone else's code is the
person's to allow as well: `verify --package` of a package this project did not write is
asked in the same way (`_runs_a_package`).
"""

from __future__ import annotations

import contextlib
import contextvars
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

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
    # only: after `check` it is the command a refusal tells its reader to run.
    _TOOL + r"(?:submit\b|build\b" + _SAME_COMMAND + r"--stage[\s=]+[\"']?submission\b)|"
    r"--submission\b|"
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
    survive, and must not be what switches the guard off.
    """
    from manuscript_guard.contracts import ContractError, load_project

    try:
        project, _report = load_project(root)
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
    (`_named_projects`); the session start says nothing.

    The search is `contracts.find_root`'s, made here because importing the contracts loads
    the project's schemas, about half a second, and the stop asks this at the end of every
    turn in every folder. `tests/test_hooks.py` holds the two to one answer.
    """
    try:
        here = Path(payload.get("cwd") or Path.cwd()).resolve()
        return next((up for up in (here, *here.parents) if (up / "paper.yaml").exists()), None)
    except (OSError, RuntimeError, ValueError):  # a loop of links, a NUL in the name
        return None


def _cannot_check(error: Exception) -> str:
    """The project's own account of why it cannot be read, set in from the margin.

    It is written for the author and names the file: `check` prints the same sentence and
    exits 2. A YAML error runs over several lines, so each is set in.
    """
    return "\n".join(f"  {line}" for line in str(error).splitlines())


# The words of a shell command, for the one thing asked of each below: whether it is a path.
# A string in quotes is one word, whatever it holds. Outside quotes a word ends at white space
# and at what a shell or PowerShell puts between two commands, around a value or between the
# items of a list. Nothing is run and nothing expanded: this is not how a shell reads a
# command, only enough to find the paths written out in one.
#
# One kind of word is read as a shell reads it: a word with an escaped space, `\ `, in which
# every backslash stands before a space or one of the characters a shell escapes, which
# are a few of ASCII (`_SHELL_ESCAPES`). Git Bash writes `paper (1).docx` as
# `paper\ \(1\).docx`, and there every backslash makes the character after it part of the
# name, a bracket or an `&` included, so the word does not end at them. A backslash before
# anything else is where Windows ends a folder's name, `.\paper\build`, and a word that
# holds one is read as it always was, by the last pattern: it ends at a bracket, escaped or
# not. That is a letter or a digit, of any script, and a mark no shell escapes: taken the
# other way round, as every character but a letter of English, then as every character
# but a letter, `.\études\ ` and `.\【投稿】論文\ ` were a shell's word and the folder was not
# found. What is left is a folder that begins with one of the escaped characters, `#1`,
# `~old`, `(old)`: the word does not say which shell wrote it (Known gaps). The first look
# ahead finds the escaped space without trying the word's every split.
_SHELL_ESCAPES = r""" !"#$&'()*,:;<=>?@\[\\\]^`{|}~"""
_ESCAPED = rf"""\\[{_SHELL_ESCAPES}]|[^\s\\;&|()<>=,{{}}`"']"""
_SHELL_WORD = (
    r"""(?=(?:\\[^ \n]|[^\s\\;&|()<>=,{}`"'])*\\ )"""
    rf"""((?:{_ESCAPED})+)(?![^\s;&|()<>=,{{}}`"'])"""
)
_WORDS = re.compile(
    r""""([^"]*)"|'([^']*)'|""" + _SHELL_WORD + r"""|((?:\\ |[^\s;&|()<>=,{}`"'])+)"""
)
_ESCAPE = re.compile(r"\\(.)")

# What a `git` command is told to record: the value of `-m` or `--message`, in quotes, or
# as the heredoc an agent writes a long one through. It is text and no command, so the
# markers do not read it: `git commit -m "copy-edit the abstract before submission"` named
# a verb and then the word. Only a value in quotes, and only git's: `python -m` names a
# module to run, and what another command takes after `-m` is not known. A quote escaped
# inside the value ends it here, and the rest is read.
_MESSAGE = re.compile(
    r"""(?<![\w-])(?:-[A-Za-z]*m|--message)\s*=?\s*(?P<said>"""
    r""""\$\(cat\s*<<-?\s*['"]?(?P<end>\w+)['"]?\n.*?\n[ \t]*(?P=end)[ \t]*\n?[ \t]*\)\""""
    r"""|"[^"]*"|'[^']*')""",
    re.DOTALL,
)
_BETWEEN_COMMANDS = re.compile(r"[;&|\n]")
# Git as the command, not as a word: the first word of its command, after any `NAME=value`.
# The letters stand in `--exclude=.git`, in `~/git/tools/send.py` and in a string that is
# searched for, and the value of those commands' `-m` is a path or a text to act on.
_GIT_COMMAND = re.compile(r"\s*(?:[A-Za-z_]\w*=\S*\s+)*git(?:\.exe)?\s", re.IGNORECASE)
_NOT_A_LINE_END = re.compile(r"[^\n]")

# `/c/Users/x`, which is how Git Bash writes `C:/Users/x`, and Claude Code runs its commands
# in Git Bash on Windows. Not `/s` with nothing after it, which is a switch: read as a drive
# it sent the hook to look at `S:`, and a drive may be a share that takes its time.
_GIT_BASH_DRIVE = re.compile(r"/([A-Za-z])(/.*)")

# No path anyone keeps a paper under is longer, and no folder deeper. A word past either is
# not walked: each step is a look on disk at a longer path, and `..` exists at every step,
# so 5000 of them in one word took 34 s.
_LONGEST_PATH = 4096
_DEEPEST_PATH = 100


def _words(command: str) -> list[str]:
    """Each thing in a command that may be a path, once, in the order written.

    A word is read as it stands, and where it was written in a way that hides a path, as
    that path too:

    - in quotes, `=` is not a separator, so `"--files-from=paper/list.txt"` is also read
      from after its last `=`;
    - curl writes a file to upload after an `@`, `file=@paper/build/manuscript.docx`, so a
      word is also read from after its last `@`.

    Outside quotes a backslash and a space are a space in a name, `my\\ paper`, as a shell
    reads them, and that is the only reading. To PowerShell a backslash ends a folder's
    name, so `.\\paper\\ D:\\sent` is two paths, and it is not found. Reading the pieces as
    well found it, and twice took a piece of a file's name for the project beside it:
    `paper` in `cp paper\\ draft.docx`, then in `cp Edited\\ paper\\ \\(JD\\).docx`.

    A word with an escaped space, in which every backslash stands before a space or a
    character a shell escapes, is a shell's throughout (`_SHELL_WORD`): each backslash in
    it is taken off and the character after it kept, so `paper\\ \\(1\\).docx` is the one
    name `paper (1).docx`. It ended at the bracket, and Windows drops the space then left
    at the end of `paper `, which named the folder `paper` beside the file.
    """
    words: list[str] = []
    for double, single, shell, bare in _WORDS.findall(command):
        quoted = double or single
        if quoted:
            words += [quoted, quoted.rpartition("=")[2]]
        else:
            words.append(_ESCAPE.sub(r"\1", shell) if shell else bare.replace("\\ ", " "))
    read = (reading for word in words for reading in (word, word.rpartition("@")[2]))
    return list(dict.fromkeys(reading for reading in read if reading))


def _without_messages(command: str) -> str:
    """The command with what each `git` command in it is told to record blanked out.

    Blanked, not taken out: the markers count the characters between a verb and the word on
    one line, so a message leaves its own length in spaces and its line ends behind, and
    what stands on either side of it is as far apart as it was. Taken out, a rename before
    a commit and the check a refusal names after it came together and read as a submission.

    A message is git's where `git` is the command it belongs to: the first word after the
    start of the line or the last `;`, `&` or `|` before the option. A message blanked
    earlier on the line is not searched for those, so a second `-m` after a message with an
    `&` in it is still git's. The command is read once, from left to right.
    """
    if "git" not in command:
        return command
    pieces: list[str] = []
    at = start = searched = 0
    for found in _MESSAGE.finditer(command):
        for between in _BETWEEN_COMMANDS.finditer(command, searched, found.start()):
            start = between.end()
        if _GIT_COMMAND.match(command, start):
            pieces += [command[at : found.start("said")], _NOT_A_LINE_END.sub(" ", found["said"])]
            at = searched = found.end()
        else:
            searched = found.start("said")  # not a message: what it holds is read as before
    return "".join(pieces) + command[at:]


def _spelt(word: str, cwd: Path) -> Path | None:
    """Where a word points if it is a path, as far along it as there is anything on disk.

    None for an option, for a word too long or too deep to be a path, and for a folder on
    another machine: asking Windows whether `//host/share` exists waits for the host, and a
    hook that fires on a shell command cannot wait.
    """
    if word.startswith("-") or len(word) > _LONGEST_PATH:
        return None
    if word.startswith("~"):
        word = os.path.expanduser(word)
    elif os.name == "nt" and (drive := _GIT_BASH_DRIVE.fullmatch(word)):
        word = f"{drive[1]}:{drive[2]}"
    path = Path(word)
    if path.drive.startswith(("\\\\", "//")) or len(path.parts) > _DEEPEST_PATH:
        return None
    # Downwards from the folder the command was sent from, or from the root the word names,
    # and no further than what exists: a word that is no path costs one look.
    here, parts = cwd, path.parts
    if path.anchor:
        path = cwd / path  # on Windows a root with no drive is the root of this drive
        here, parts = Path(path.anchor), path.parts[1:]
    for part in parts:
        if not (here / part).exists():
            break
        here = here / part
    return here


def _named_projects(command: str, cwd: Path) -> list[Path]:
    """The projects a command names: each one that a word of the command is a path into.

    Where no project is at the folder the command was sent from, this is all the guard has:
    an agent started at the root of a repository stands there, with the paper in a folder
    below. `cd paper && manuscript-guard submit`, `manuscript-guard submit paper` and
    `scp paper/build/manuscript.docx host:` each name it; a file that is not written yet
    names the project its folder is in. From inside a project it finds a second one, and
    the project the command was sent from among them where a path leads back into it.

    A project the command does not name is not looked for. The same folder is where every
    other command of the repository is sent from, and a paper somewhere below that fails
    must not stop a copy of an unrelated `.docx`. So a path held in a variable, a glob for
    the folder itself, or a command inside a quoted string names nothing (Known gaps).

    The folder itself and the ones above it are left out: `_project_root` looked there.
    """
    from manuscript_guard.contracts import ContractError, find_root

    cwd = cwd.resolve()
    looked_in = {cwd, *cwd.parents}
    roots: list[Path] = []
    for word in _words(command):
        try:
            found = _spelt(word, cwd)
            if found is None or found.resolve() in looked_in:
                continue
            roots.append(find_root(found if found.is_dir() else found.parent))
        except (ContractError, OSError, ValueError):
            continue  # a word that is no path, or a path with no project above it
    return list(dict.fromkeys(roots))


# --------------------------------------------------------------------------- handlers


def guard_write(payload: dict) -> int:
    """Refuse edits to files that something else generates, and put to the author an edit
    that names who attested a value.

    A patch is applied whole, so one generated file in it refuses all of it, and the reason
    names each generated file and none of the others.
    """
    # A patch may write many files of one project, and where that project keeps `results/`
    # is asked of it once.
    projects: dict[Path, dict[str, str]] = {}
    paths = _edited_paths(payload)
    refusals = [
        why
        for path in paths
        if (why := _or_nothing(lambda file: _refusal(file, projects), path))
    ]
    if refusals:
        return _deny("PreToolUse", "\n".join(refusals))
    named = [
        said for path in paths if (said := _or_nothing(lambda file: _attests(file, payload), path))
    ]
    named += [
        said for path in paths if (said := _or_nothing(lambda file: _judges(file, payload), path))
    ]
    named += [
        said for path in paths if (said := _or_nothing(lambda file: _decides(file, payload), path))
    ]
    named += [
        said for path in paths if (said := _or_nothing(lambda file: _answers(file, payload), path))
    ]
    named += [said for path in paths if (said := _or_nothing(_an_approval, path))]
    named += [
        said for path in paths if (said := _or_nothing(lambda file: _reserves(file, payload), path))
    ]
    if not named:
        return 0
    return _ask("PreToolUse", "\n".join(named), payload)


#: `doi` as a key, on a line that is not a comment, in block or flow style.
_DOI_KEY = re.compile(r"""(?m)^(?![ \t]*#).*?\bdoi["']?[ \t]*:""")


def _package_doi(text: str) -> object:
    """`package.doi` of a paper.yaml's text, None where it has none, and the text itself
    where YAML cannot read it, so that two unreadable texts differ unless they are equal."""
    import yaml

    try:
        document = yaml.safe_load(text)
    except Exception:  # noqa: BLE001 - `2026-02-30` is a ValueError, not a YAML error
        return ("unreadable", text) if _DOI_KEY.search(text) else None
    package = document.get("package") if isinstance(document, dict) else None
    return package.get("doi") if isinstance(package, dict) else None


def _reserves(path: Path, payload: dict) -> str | None:
    """Why an edit of paper.yaml that adds, changes or takes away `package.doi` is put to the
    person: it is the DOI a repository reserved for the deposit, which `deposit
    --reserve-doi` writes from the repository's answer, and the statement and the package
    name it. G4 holds it to the receipt once there is one, and before that it is the
    author's word that the deposit has it. None where the edit leaves it as it was."""
    found = _relative_to_project(path)
    if found is None or found[1] != "paper.yaml":
        return None
    before, after = _whole_texts(payload, path)
    if after is None:
        # A patch, or an edit whose text is not in the file: only the lines it changes.
        if not any(_DOI_KEY.search(text) for text in before[1:]):
            return None
        was, now = "a line with `doi:` in it", "what it changes"
    else:
        held = _package_doi(before[0]), _package_doi(after)
        if held[0] == held[1]:
            return None
        was, now = ("not set" if value is None else "a text YAML cannot read"
                    if isinstance(value, tuple) else str(value) for value in held)  # fmt: skip
    return (
        f"paper.yaml: this edit changes package.doi ({was} to {now}). It is the DOI the "
        "repository gave the deposit, which `manuscript-guard deposit --reserve-doi` writes from "
        "the repository's answer; one typed by an agent is no repository's answer."
    )


#: Why a write of a vault's release record, or a command naming their folder, is the person's.
_RELEASE_RECORD = (
    "approvals/vault-releases/ holds the records of a person's release of what a run on the "
    "data held in the vault wrote. Only that person makes one, with `manuscript-guard vault "
    "release <run> --as <them>` at a terminal; G1 and `vault run` take a record as their word."
)
#: The folder of those records, named in a shell command in either shell's spelling.
_RELEASES_NAMED = re.compile(r"(?i)\bapprovals[\\/]+vault-releases\b")


def _names_releases(command: str) -> str | None:
    """Why a command that names the folder of the vault's release records is put to the
    person: a copy into it, a redirection or a move writes a person's statement (round 1 of
    #490). A command that only reads one is asked too: the guard reads words, not effects."""
    return _RELEASE_RECORD if _RELEASES_NAMED.search(command) else None


def _an_approval(path: Path) -> str | None:
    """Why an edit of an author's approval, or of a named person's sign-off, is put to the
    person: the file is their statement, written by `approve` or `sign` when they run it. A
    record of a vault's release is JSON, and any file under its folder is put to the person
    (round 1 of #490)."""
    found = _relative_to_project(path)
    if found is None:
        return None
    parts = found[1].split("/")
    # In the case the system compares names in: on Windows and macOS `Approvals/Vault-Releases`
    # is the folder (round 2 of #490).
    folded = [part.casefold() for part in parts] if sys.platform in ("win32", "darwin") \
        else parts  # fmt: skip
    if folded[:2] == ["approvals", "vault-releases"]:
        return f"{path.name}: {_RELEASE_RECORD}"
    if parts[0] != "approvals":
        return None
    if path.suffix.lower() not in {".yaml", ".yml"}:
        return None
    if found[1].split("/")[1:2] == ["sign-offs"]:
        return (
            f"{path.name} records a named person's sign-off of a finding. Only that person "
            "can give it, with `manuscript-guard sign --as <them> --finding <id>`."
        )
    return (
        f"{path.name} records an author's approval of the manuscript. Only that author can "
        "give it, with `manuscript-guard approve --as <author>`."
    )


#: An attester written in `attested.yaml`, in block or flow style, quoted or not.
_ATTESTER = re.compile(
    r"""\battested_by["']?[ \t]*:[ \t]*(?P<name>"[^"\n]*"|'[^'\n]*'|[^,}\n#]*)"""
)


def _attesters(text: str) -> list[str]:
    """The names an attested.yaml text gives as attesters, each as often as it is given."""
    names = []
    for found in _ATTESTER.finditer(text):
        written = found["name"].strip()
        if written in _NO_NAME:
            continue
        name = written.strip("\"'").strip()
        if name:
            names.append(name)
    return names


#: What YAML reads as no value at all, written unquoted.
_NO_NAME = frozenset({"null", "Null", "NULL", "~"})


def _attests(path: Path, payload: dict) -> str | None:
    """Why an edit of the project's attested.yaml is the author's to make, or None where it
    names no attester it did not name before.

    An attester is the author's statement that they read the value in its source. G7 refuses
    a model's name there, and cannot tell a person's name typed by an agent from the
    person's own. So an edit that adds a name, or changes one, is put to the author; one that
    leaves the names as they were, a value or a comment changed beside them, is not.
    """
    if path.name != "attested.yaml":
        return None
    found = _relative_to_project(path)
    if found is None:
        return None
    root, relative = found
    from manuscript_guard.contracts import ContractError, load_project
    from manuscript_guard.contracts.literature import ATTESTED_FILE

    try:
        project, _report = load_project(root)
        attested = project.path("literature") / ATTESTED_FILE
    except (ContractError, ValueError, OSError):
        attested = root / "literature" / ATTESTED_FILE
    if path.resolve() != attested.resolve():
        return None
    before, after = _texts_of(payload, path)
    added = list(after)
    for name in before:
        if name in added:
            added.remove(name)
    if not added:
        return None
    names = ", ".join(dict.fromkeys(added))
    return (
        f"{relative}: this edit names who attested a value read in its source ({names}). "
        f"That is the author's statement that they read it, and G7 cannot tell a name an "
        f"agent typed from the author's own."
    )


def _judges(path: Path, payload: dict) -> str | None:
    """Why an edit of the project's passages.yaml is a person's to make, or None where it
    leaves every judgement as it was, over the words it was of.

    Whether a passage supports its sentence is the judgement of the person `judged_by` names.
    G7 refuses a model's name there, and cannot tell a person's name typed by an agent from
    the person's own; nor a judgement left standing while an agent changes the sentence, the
    work or the passage it was of, nor one taken away (round 1 of #374: deleting the lines of
    a `does-not` cleared its failure, unasked). So an edit after which the judged entries are
    not the ones the file held before, word for word, is put to the person. A patch, which
    holds only the lines it changes, is put to them where it touches a judgement or the file
    has one."""
    if path.name != "passages.yaml":
        return None
    found = _relative_to_project(path)
    if found is None:
        return None
    root, relative = found
    from manuscript_guard.contracts import ContractError, load_project
    from manuscript_guard.literature.passages import PASSAGES_FILE

    try:
        project, _report = load_project(root)
        passages = project.path("literature") / PASSAGES_FILE
    except (ContractError, ValueError, OSError):
        passages = root / "literature" / PASSAGES_FILE
    if path.resolve() != passages.resolve():
        return None
    before, after = _whole_texts(payload, path)
    if after is None:
        if not any(_JUDGED_BY.search(text) for text in before):
            return None
        names = "a judgement it touches or keeps"
    elif (unread := _unread(_JUDGED_BY, after, before[0])) is not None:
        if not unread:
            return None
        names = unread
    else:
        judged = _judgements(after) ^ _judgements(before[0])
        if not judged:
            return None
        names = ", ".join(dict.fromkeys(str(entry[-2]) for entry in sorted(judged)))
    return (
        f"{relative}: this edit records, takes away, or leaves standing over words it changes, "
        f"a person's judgement of whether a passage supports its sentence ({names}). That is "
        f"the person's judgement, and G7 cannot tell a name an agent typed from theirs."
    )


#: A judge named in passages.yaml, in block or flow style, on a line that is not a comment:
#: the example shows the fields in one (round 1 of #374).
_JUDGED_BY = re.compile(r"""(?m)^(?![ \t]*#).*?\bjudged_by["']?[ \t]*:""")


def _unread(named_by: re.Pattern[str], *texts: str) -> str | None:
    """Where a text before or after an edit is one YAML cannot read, who the texts name by
    `named_by`, or "" where they name nobody: the edit is put to them, since what a decision
    or a judgement there is of cannot be told (round 2 of #386). None where both can be read."""
    import yaml

    def unreadable(text: str) -> bool:
        try:
            yaml.safe_load(text)
        except Exception:  # noqa: BLE001 - `2026-02-30` is a ValueError, not a YAML error
            return True
        return False

    if not any(unreadable(text) for text in texts):
        return None
    found = [(text, match) for text in texts for match in named_by.finditer(text)]
    return ", ".join(dict.fromkeys(
        _named_after(text, match, "a person named in a text YAML cannot read")
        for text, match in found
    ))  # fmt: skip


def _named_after(text: str, match: re.Match[str], otherwise: str) -> str:
    """Who a `judged_by:` or `decided_by:` that `match` found names, read off the rest of its
    line, for a text YAML cannot read: the person is told it is their name (round 1 of
    #386). A quoted scalar is read whole, a plain one up to a comma, a closing brace or a
    comment; anything else, a block scalar or an anchor, is `otherwise` (round 2)."""
    rest = text[match.end():].split("\n", 1)[0].strip()
    quoted = re.match(r"""(["'])(.*?)\1""", rest)
    if quoted:
        return quoted[2].strip() or otherwise
    if rest[:1] in ("", ">", "|", "&", "*", "!", "[", "{"):
        return otherwise
    return re.split(r"[,}]|\s#", rest, maxsplit=1)[0].strip() or otherwise


def _judgements(text: str) -> set[tuple]:
    """Each judged entry of a passages.yaml text, as the words it judges and who judged them
    when. A text YAML cannot read is taken to judge whatever it names a judge in, so that an
    edit leaving the file unreadable is put to the person where it names one."""
    import yaml

    try:
        document = yaml.safe_load(text)
    except Exception:  # noqa: BLE001 - `2026-02-30` is a ValueError (round 1 of #386)
        return {
            ("", "", str(match.start()), "",
             _named_after(text, match, "a judge in a text YAML cannot read"), "")
            for match in _JUDGED_BY.finditer(text)
        }  # fmt: skip
    entries = document.get("passages") if isinstance(document, dict) else None
    judged = set()
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict) or entry.get("judged_by") in (None, ""):
            continue
        judged.add(tuple(
            str(entry.get(field)) for field in
            ("sentence", "citekey", "passage", "support", "judged_by", "judged_on")
        ))  # fmt: skip
    return judged


def _decides(path: Path, payload: dict) -> str | None:
    """Why an edit of the project's design/methods_review.yaml is a person's to make, or None
    where it leaves every decision as it was, over the method it was of.

    Whether this study takes a method from another is the decision of the person
    `decided_by` names. G12 refuses a model's name there, and cannot tell a person's name
    typed by an agent from the person's own; nor a decision left standing while an agent
    changes the method it was of, nor one taken away. So an edit after which the decided
    methods are not the ones the file held before, word for word, is put to the person, as an
    edit of a passage's judgement is (`_judges`)."""
    from manuscript_guard.methods_review import REVIEW

    found = _relative_to_project(path)
    if found is None or found[1] != REVIEW.as_posix():
        return None
    relative = found[1]
    before, after = _whole_texts(payload, path)
    if after is None:
        if not any(_DECIDED_BY.search(text) for text in before):
            return None
        names = "a decision it touches or keeps"
    elif (unread := _unread(_DECIDED_BY, after, before[0])) is not None:
        if not unread:
            return None
        names = unread
    else:
        now, then = _decisions(after), _decisions(before[0])
        decided = (now - then) + (then - now)
        if not decided:
            return None
        names = ", ".join(dict.fromkeys(str(entry[-2]) for entry in sorted(decided)))
    return (
        f"{relative}: this edit records, takes away, or leaves standing over a method it "
        f"changes, a person's decision to adopt, adapt or reject a method of another study "
        f"({names}). That is the person's decision, and G12 cannot tell a name an agent typed "
        f"from theirs."
    )


#: A decider named in a methods review, in block or flow style, on a line that is not a
#: comment.
_DECIDED_BY = re.compile(r"""(?m)^(?![ \t]*#).*?\bdecided_by["']?[ \t]*:""")


def _decisions(text: str) -> Counter:
    """Each decided method of a methods review's text, as the study, the method's field,
    label and words, and the decision, counted: two like methods are two (round 1 of #386).
    A text YAML cannot read, a date that is not one among them, is taken to decide whatever
    it names a decider in."""
    import yaml

    try:
        document = yaml.safe_load(text)
    except Exception:  # noqa: BLE001 - `2026-02-30` is a ValueError, not a YAML error
        return Counter(
            ("", "", "", str(match.start()), "", "",
             _named_after(text, match, "a decider in a text YAML cannot read"), "")
            for match in _DECIDED_BY.finditer(text)
        )  # fmt: skip
    studies = document.get("studies") if isinstance(document, dict) else None
    decided: Counter = Counter()
    for study in studies if isinstance(studies, list) else []:
        methods = study.get("methods") if isinstance(study, dict) else None
        for method in methods if isinstance(methods, list) else []:
            decision = method.get("decision") if isinstance(method, dict) else None
            if not isinstance(decision, dict) or decision.get("decided_by") in (None, ""):
                continue
            decided[(
                str(study.get("citekey")), str(method.get("field")), str(method.get("label")),
                str(method.get("passage")), str(decision.get("choice")),
                str(decision.get("why")), str(decision.get("decided_by")),
                str(decision.get("decided_on")),
            )] += 1  # fmt: skip
    return decided


def _answers(path: Path, payload: dict) -> str | None:
    """Why an edit of the project's literature/currency.yaml is a person's to make, or None
    where it leaves every person's decision and every answer as they were, over the sentence
    and the work they were of.

    The rules decide an entry from its readings (`by: rules`); a person may overrule them,
    with why, and only a person answers a proposed change. G7 refuses a model's name under
    `by`, and cannot tell a person's name typed by an agent from the person's own, nor one
    taken away. So an edit after which those are not the ones the file held before, word for
    word, is put to the person, as an edit of a passage's judgement is (`_judges`)."""
    if path.name != "currency.yaml":
        return None
    found = _relative_to_project(path)
    if found is None:
        return None
    root, relative = found
    from manuscript_guard.contracts import ContractError, load_project

    try:
        project, _report = load_project(root)
        wanted = project.path("literature") / "currency.yaml"
    except (ContractError, ValueError, OSError):
        wanted = root / "literature" / "currency.yaml"
    if path.resolve() != wanted.resolve():
        return None
    before, after = _whole_texts(payload, path)
    if after is None:
        if not any(_SAID_BY.search(text) for text in before):
            return None
        names = "a decision or an answer it touches or keeps"
    elif (unread := _unread(_SAID_BY, after, before[0])) is not None:
        if not unread:
            return None
        names = unread
    else:
        now, then = _persons_said(after), _persons_said(before[0])
        changed = (now - then) + (then - now)
        if not changed:
            return None
        names = ", ".join(dict.fromkeys(entry[-1] for entry in sorted(changed)))
    return (
        f"{relative}: this edit records, takes away, or leaves standing over a sentence it "
        f"changes, a person's decision on a cited work or their answer to a proposed change "
        f"({names}). That is the person's, and G7 cannot tell a name an agent typed from "
        f"theirs."
    )


#: A `by:` of literature/currency.yaml, in block or flow style, on a line that is not a
#: comment; not `marked_by`, which an agent may write.
_SAID_BY = re.compile(r"""(?m)^(?![ \t]*#).*?(?<![\w-])["']?by["']?[ \t]*:""")


def _persons_said(text: str) -> Counter:
    """Each person's decision and each answer of a currency.yaml text, with the entry, the
    sentence and the work it is of, counted. A decision the rules wrote is left out: the
    gate holds it to the readings."""
    import yaml

    document = yaml.safe_load(text)
    entries = document.get("entries") if isinstance(document, dict) else None
    said: Counter = Counter()
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict):
            continue
        for part in ("decision", "answer"):
            given = entry.get(part)
            if not isinstance(given, dict) or given.get("by") in (None, ""):
                continue
            # A decision the rules wrote is held to the readings by the gate; an answer is a
            # person's whatever it names, `rules` included, which the gate refuses there.
            if part == "decision" and given.get("by") == "rules":
                continue
            said[(
                str(entry.get("id")), str(entry.get("sentence")), str(entry.get("citekey")),
                part, tuple(sorted((str(key), str(value)) for key, value in given.items())),
                str(given.get("by")),
            )] += 1  # fmt: skip
    return said


def _whole_texts(payload: dict, path: Path) -> tuple[list[str], str | None]:
    """The file as it is and as the edit leaves it, where the edit says that whole; where it
    says only the lines or stretches it changes (a patch, an edit whose text is not in the
    file), those stretches and the file as it is, and None for after."""
    tool_input = payload.get("tool_input", {})
    on_disk = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
    if "content" in tool_input:
        return [on_disk], str(tool_input["content"])
    edits = tool_input.get("edits") or [tool_input]
    if any("new_string" in edit for edit in edits):
        after = on_disk
        for edit in edits:
            old, new = str(edit.get("old_string", "")), str(edit.get("new_string", ""))
            if not old or old not in after:
                stretches = [str(one.get(part, "")) for one in edits
                             for part in ("old_string", "new_string")]  # fmt: skip
                return [on_disk, *stretches], None
            after = after.replace(old, new, -1 if edit.get("replace_all") else 1)
        return [on_disk], after
    command = tool_input.get("command")
    if payload.get("tool_name") == PATCH_TOOL and isinstance(command, str):
        removed, added = _patch_lines(command, path, Path(payload.get("cwd") or Path.cwd()))
        if removed or added:
            return [on_disk, "\n".join(removed), "\n".join(added)], None
    return [on_disk], on_disk


def _texts_of(payload: dict, path: Path) -> tuple[list[str], list[str]]:
    """The attesters a file named before an edit and after it.

    A Write replaces the file, so before is the file on disk and after is what is written. An
    Edit is applied to the file on disk, so that a name changed on its own, `"Ada"` to
    `"Bo"`, with no `attested_by:` in the stretch, is read as the change it is (round 1 of
    #264). Where an edit's text is not in the file, the tool will refuse it, and the two
    stretches are compared. A patch removes and adds whole lines, and before and after are
    those lines of this file's part of it.
    """
    tool_input = payload.get("tool_input", {})
    on_disk = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
    if "content" in tool_input:
        return _attesters(on_disk), _attesters(str(tool_input["content"]))
    edits = tool_input.get("edits") or [tool_input]
    if any("new_string" in edit for edit in edits):
        after = on_disk
        for edit in edits:
            old, new = str(edit.get("old_string", "")), str(edit.get("new_string", ""))
            if not old or old not in after:
                return (
                    [name for one in edits for name in _attesters(str(one.get("old_string", "")))],
                    [name for one in edits for name in _attesters(str(one.get("new_string", "")))],
                )
            after = after.replace(old, new, -1 if edit.get("replace_all") else 1)
        return _attesters(on_disk), _attesters(after)
    command = tool_input.get("command")
    if payload.get("tool_name") == PATCH_TOOL and isinstance(command, str):
        removed, added = _patch_lines(command, path, Path(payload.get("cwd") or Path.cwd()))
        return _attesters("\n".join(removed)), _attesters("\n".join(added))
    return [], []


def _patch_lines(patch: str, path: Path, base: Path) -> tuple[list[str], list[str]]:
    """The lines a patch removes from `path` and the lines it adds to it."""
    removed: list[str] = []
    added: list[str] = []
    mine = False
    for line in patch.replace("\r\n", "\n").split("\n"):
        header = line.strip()
        for marker in (_PATCH_ADD, _PATCH_UPDATE, _PATCH_DELETE, _PATCH_MOVE):
            if header.startswith(marker):
                named = (base / header[len(marker) :]).resolve()
                mine = named == path.resolve() and marker != _PATCH_DELETE
                break
        else:
            if mine and line.startswith("+"):
                added.append(line[1:])
            elif mine and line.startswith("-"):
                removed.append(line[1:])
    return removed, added


def _refusal(path: Path, projects: dict[Path, dict[str, str]]) -> str | None:
    """Why this file may not be written by hand, or None where it may."""
    found = _relative_to_project(path)
    if found is None:
        return None
    root, relative = found

    if any(relative.startswith(prefix) for prefix in ALLOWED):
        return None

    if root not in projects:
        projects[root] = _relocated(root)
    for name, configured in projects[root].items():
        relative = relative.replace(f"{configured}/", f"{name}/", 1)

    for prefix, suffix, why in FORBIDDEN:
        if relative.startswith(prefix) and relative.endswith(suffix):
            return f"{relative} is generated, not written. {why}."
    pattern, why = COPIED
    if pattern.match(relative):
        return f"{relative} is generated, not written. {why}."
    return None


def after_edit(payload: dict) -> int:
    """Classify the numbers in a manuscript file the moment it is saved."""
    notes = [
        note
        for path in _edited_paths(payload, after=True)
        if (note := _or_nothing(_note_on, path))
    ]
    if not notes:
        return 0
    return _context("PostToolUse", "\n".join(notes))


def _note_on(path: Path) -> str | None:
    """What to say about a file that was just written, or None where there is nothing."""
    if path.suffix.lower() == ".tex":
        # A `.tex` outside the manuscript, under `analysis/`, is noted as any file there is
        # (round 1 of step 12).
        return _latex_note(path) or _analysis_note(path)
    if path.suffix.lower() != ".md":
        return _analysis_note(path)
    found = _relative_to_project(path)
    if found is None:
        return None
    root, relative = found

    from manuscript_guard.classify import UNCLASSIFIED, Classifier
    from manuscript_guard.contracts import load_project
    from manuscript_guard.text.masking import mask
    from manuscript_guard.text.tokens import find_atoms

    project, _ = load_project(root)
    manuscript = project.path("manuscript")
    try:
        path.resolve().relative_to(manuscript.resolve())
    except (ValueError, OSError):
        return None

    classifier = Classifier.load(project.extra_conventions, project.extra_terms)
    text = path.read_text(encoding="utf-8", errors="replace")
    loose = [
        (atom.line, atom.text)
        for atom in find_atoms(text, mask(text))
        if classifier.classify(atom).kind == UNCLASSIFIED
    ]
    if not loose:
        return None

    listed = "; ".join(f"line {line}: {text!r}" for line, text in loose[:6])
    more = f" (+{len(loose) - 6} more)" if len(loose) > 6 else ""
    return (
        f"{relative} has {len(loose)} number(s) bound to nothing — {listed}{more}. "
        f"Bind each with {{{{results.<key>}}}} or {{{{lit.<key>}}}}, or add it to "
        f"`conventions:` in paper.yaml with a reason."
    )


def _latex_note(path: Path) -> str | None:
    """What to say of a LaTeX manuscript's file just saved: its numbers bound to nothing, as
    G2 reads them through the include tree (step 12)."""
    found = _relative_to_project(path)
    if found is None:
        return None
    root, relative = found

    from manuscript_guard.binding import unbound
    from manuscript_guard.contracts import load_namespace, load_project
    from manuscript_guard.gates.numbers import _is_latex

    project, _ = load_project(root)
    if not _is_latex(project):
        return None
    wanted = path.resolve()
    namespace = load_namespace(project)[0]
    loose = [(item.line, item.text) for item in unbound(project, namespace, offers=False)
             if item.path.resolve() == wanted]  # fmt: skip
    if not loose:
        return None
    listed = "; ".join(f"line {line}: {text!r}" for line, text in loose[:6])
    more = f" (+{len(loose) - 6} more)" if len(loose) > 6 else ""
    return (
        f"{relative} has {len(loose)} number(s) bound to nothing — {listed}{more}. "
        f"Bind each with \\mg{{results.<key>}} or \\mg{{lit.<key>}}, or add it to "
        f"`conventions:` in paper.yaml with a reason."
    )


def _analysis_note(path: Path) -> str | None:
    found = _relative_to_project(path)
    if found is None:
        return None
    _root, relative = found
    if not relative.startswith("analysis/"):
        return None
    return (
        f"{relative} changed. The results it wrote are now stale until it is re-run, and "
        f"the Methods may no longer describe it (`manuscript-guard methods`)."
    )


def guard_submission(payload: dict) -> int:
    """Before anything that looks like a submission, hold the project to that standard; and
    put to the author a run of the review panel that sends the manuscript without asking.

    The project is the one at the folder the command was sent from, where there is one, and
    each other project the command names.
    """
    # Codex puts the text of a patch in the field a shell command arrives in. A patch that
    # writes the word `--submission` into a file is an edit, which the write guard reads.
    if payload.get("tool_name") == PATCH_TOOL:
        return 0
    # What a commit is told to say is no command and names no file: it is left out before
    # the markers are asked, and before the words are read for a project.
    command = _without_messages(str(payload.get("tool_input", {}).get("command", "")))
    publishes, deposits = _deposits(command)
    posts, names_posting = _posts(command)
    runs_vault, names_vault_run = _vault_runs(command)
    names_vault_run = names_vault_run if names_vault_run and _vault_here(payload) else None
    reads_vault, names_vault = _guards_vault(command, payload)
    refused = [one for one in (publishes, posts, runs_vault, reads_vault) if one]
    if refused:
        return _deny("PreToolUse", "\n\n".join(refused))
    sends = deposits or names_posting or names_vault_run or names_vault
    sends = sends or _names_releases(command)
    sends = sends or _or_nothing(lambda _path: _sends_without_asking(command, payload),
                                 Path("."))  # fmt: skip
    sends = sends or _or_nothing(lambda _path: _approves(command), Path("."))
    sends = sends or _or_nothing(lambda _path: _places_again(command, payload), Path("."))
    sends = sends or _opens_report(command)
    sends = sends or _moves_stage_back(command, payload)
    sends = sends or _or_nothing(lambda _path: _reads_in_confidence(command), Path("."))
    sends = sends or _or_nothing(lambda _path: _runs_a_package(command, payload), Path("."))
    if not _submission_shaped(command):
        return _ask("PreToolUse", sends, payload) if sends else 0

    root = _project_root(payload)
    refusals = [_submission_refusal(root)] if root is not None else []
    # Then the projects the command names, which from a project's own folder is how a second
    # one is reached: `cd ../second && manuscript-guard submit`. The search for them must not
    # cost the project the command was sent from its refusal, and one named project that the
    # tool itself fails on must not cost the others theirs.
    try:
        cwd = Path(payload.get("cwd") or Path.cwd()).resolve()
        others = [named for named in _named_projects(command, cwd) if named != root]
    except Exception:  # noqa: BLE001 - a hook must never break the session
        others = []
    refusals += [
        _or_nothing(lambda named: _submission_refusal(named, named_from=cwd), named)
        for named in others
    ]
    refusals = [refusal for refusal in refusals if refusal]
    if refusals:
        return _deny("PreToolUse", "\n\n".join(refusals + ([sends] if sends else [])))
    return _ask("PreToolUse", sends, payload) if sends else 0


#: Where one invocation of the command ends: at the next `;`, `&`, `|` or line, or at the
#: next invocation.
_INVOCATION_END = re.compile(r"[;&|\n]|" + _TOOL + r"[A-Za-z]", re.IGNORECASE)
#: The one command let through for its help: the tool by its name alone, a subcommand or none,
#: and `-h` or `--help`, one space between, and nothing else. Three rounds of review each found
#: a way past a broader reading, through a line continued in one shell only, an expression
#: PowerShell evaluates in an argument, and a quote PowerShell 5.1 hands on unescaped (#513).
_ONLY_HELP = re.compile(r"(?:manuscript-guard|mguard)(?:\.exe)?(?: [a-z][a-z-]*)? (?:-h|--help)")


def _submission_shaped(command: str) -> bool:
    """Whether the command looks like a submission (`SUBMISSION_MARKERS`) and is not exactly the
    tool asked for its help (`_ONLY_HELP`): `manuscript-guard submit --help` prints the options
    of `submit` and exits, and it was refused while the submission check failed."""
    return _ONLY_HELP.fullmatch(command) is None and SUBMISSION_MARKERS.search(command) is not None


_REVIEW = re.compile(_TOOL + r"review\b", re.IGNORECASE)
_APPROVE = re.compile(_TOOL + r"approve\b", re.IGNORECASE)
_SIGN = re.compile(_TOOL + r"sign\b", re.IGNORECASE)
#: The options of `checker` that take a value: what follows one is its value, not the verb.
_CHECKER_VALUED = ("--for", "--to", "-o", "--output", "--title", "--items", "--except",
                   "--answers", "--check")  # fmt: skip
#: The command's own name, as a word: under either name, with `.exe`, by a path, or as the
#: module `python -m` runs.
_TOOL_WORD = re.compile(
    r"(?:.*[\\/])?(?:manuscript-guard|mguard)(?:\.exe)?|manuscript_guard\.cli", re.IGNORECASE
)
#: The three words a command must hold, anywhere and inside quotes too, to be put to the
#: person as an import: the tool's name, `checker` and `import`.
_NAMES_TOOL = re.compile(r"manuscript[-_]guard|mguard", re.IGNORECASE)
_CHECKER_WORD = re.compile(r"\bchecker\b", re.IGNORECASE)
_IMPORT_WORD = re.compile(r"\bimport\b", re.IGNORECASE)
#: What `checker` does that records nothing: the verbs that may stand where `import` is an
#: option's value.
_CHECKER_READS = ("build", "status", "recap")


#: Quotation marks PowerShell reads as quotes and a POSIX shell as letters: a command holding one
#: is read two ways, and so not cleanly.
_TYPOGRAPHIC_QUOTES = "".join(chr(c) for c in (0x2018, 0x2019, 0x201A, 0x201B, 0x201C, 0x201D,
                                               0x201E))  # fmt: skip
#: What runs a command of its own: substitution, process substitution, a subshell, a block.
_RUNS_ITS_OWN = ("$(", "<(", ">(", "`")


def _command_words(command: str, *, posix: bool) -> tuple[list[list[str]], bool]:
    """The command as its invocations, each a list of words, read as a shell reads quotes; and
    whether it read cleanly. A `;`, `&`, `|` or line end outside quotes ends an invocation, and
    one inside quotes is part of a word. Outside single quotes the character after the escape
    is kept: a backslash in POSIX mode, a backtick in Windows mode, where a backslash is a
    character like any other.

    Not read cleanly, since what runs there is not what these words say: a command
    substitution or a process substitution (`$(`, a backtick, `<(`, `>(`), a word that opens
    with `(`, `@(` or `{` (a subshell, a PowerShell expression, a block), a typographic quote,
    an unclosed quote, or a backslash at the end."""
    invocations: list[list[str]] = [[]]
    word: list[str] | None = None
    clean = not any(mark in command for mark in _TYPOGRAPHIC_QUOTES)
    i, n = 0, len(command)

    def end_word() -> None:
        nonlocal word
        if word is not None:
            invocations[-1].append("".join(word))
            word = None

    while i < n:
        c = command[i]
        if word is None and (c in "({" or command.startswith("@(", i)):
            clean = False
        if any(command.startswith(mark, i) for mark in _RUNS_ITS_OWN):
            clean = False
        if c in " \t\r":
            end_word()
        elif c in ";&|\n":
            end_word()
            invocations.append([])
        elif c == "'":
            close = command.find("'", i + 1)
            if close < 0:
                return invocations, False
            word = word if word is not None else []
            word.append(command[i + 1 : close])
            i = close
        elif c == '"':
            word = word if word is not None else []
            i += 1
            while i < n and command[i] != '"':
                if any(command.startswith(mark, i) for mark in ("$(", "`")):
                    clean = False
                if command[i] == ("\\" if posix else "`") and i + 1 < n:
                    i += 1
                word.append(command[i])
                i += 1
            if i >= n:
                return invocations, False
        elif (c == "\\" and posix) or (c == "`" and not posix):
            # The escape of each: a backslash to a POSIX shell, a backtick to PowerShell.
            if i + 1 >= n:
                return invocations, False
            i += 1
            word = word if word is not None else []
            word.append(command[i])
        else:
            word = word if word is not None else []
            word.append(c)
        i += 1
    end_word()
    return invocations, clean


def _plain_checker(words: list[str]) -> bool:
    """Whether one invocation is plainly `checker build`, `status` or `recap`, the tool named as
    its first word, with `import` in it only as the value of an option."""
    if words and _TOOL_WORD.fullmatch(words[0]):
        rest = words[1:]
    elif (len(words) > 2 and re.fullmatch(r"(?i)(?:.*[\\/])?python[\d.]*(?:\.exe)?", words[0])
          and words[1] == "-m" and words[2] in _MODULES):  # fmt: skip
        rest = words[3:]
    else:
        return False
    if not rest or rest[0].casefold() != "checker":
        return False
    positionals, valued = [], False
    for word in rest[1:]:
        if valued:
            valued = False
            continue
        if word.startswith("-"):
            if _IMPORT_WORD.search(word):
                return False
            valued = word in _CHECKER_VALUED
            continue
        positionals.append(word)
    # The verb, then the project's folder, which may not say `import` either.
    if not positionals or positionals[0].casefold() not in _CHECKER_READS:
        return False
    return not any(_IMPORT_WORD.search(word) for word in positionals)


def _imports_answers(joined: str) -> bool:
    """Whether this command may run `checker import`: asked unless it plainly does not.

    A command that names the tool and holds the words `checker` and `import`, anywhere, inside
    quotes too, is asked. Every round of review found a shell form that hid an import from a
    reader of commands, `bash -c`, `eval`, a here-string piped to `iex`, a quote holding an
    operator. So the one exception is a command read cleanly as a POSIX shell and as Windows
    read it, with no command substitution and no unclosed quote, in which every word that says
    `import` stands in an invocation that is plainly `checker build`, `checker status` or
    `checker recap` (`_plain_checker`): `--title "Drug import and safety"`, `--for import`."""
    # First, cheaply: a reading only takes out quotes and escapes, so a word it would make is
    # in the text with those taken out. Most commands an agent runs end here, read once.
    bare = re.sub("[\\\\`'\"‘-„]", "", joined)
    if not all(word.search(joined) or word.search(bare)
               for word in (_NAMES_TOOL, _CHECKER_WORD, _IMPORT_WORD)):  # fmt: skip
        return False
    readings = [_command_words(joined, posix=posix) for posix in (True, False)]
    # The raw text and the words each shell would give, so that `imp''ort` is `import` too.
    texts = [joined] + [" ".join(w for words in read for w in words) for read, _ in readings]
    if not all(any(word.search(text) for text in texts)
               for word in (_NAMES_TOOL, _CHECKER_WORD, _IMPORT_WORD)):  # fmt: skip
        return False
    for invocations, clean in readings:
        if not clean:
            return True
        for words in invocations:
            if any(_IMPORT_WORD.search(word) for word in words) and not _plain_checker(words):
                return True
    return False



#: The options of `deposit` that send, as a word of the command.
_SENDING = re.compile(r"--(publish|stage|reserve-doi)(?:=.*)?", re.IGNORECASE | re.DOTALL)
#: `NAME=value` before a command, which a POSIX shell sets for it alone.
_ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=.*", re.DOTALL)
_PUBLISHES = (
    "`manuscript-guard deposit --publish` publishes the staged draft at Zenodo, where it "
    "cannot be deleted. It asks the author to type the DOI at a terminal, and --yes does not "
    "answer that: run it yourself."
)
_SENDS = (
    "`manuscript-guard deposit --stage` or `--reserve-doi` sends the bundle to the repository, "
    "or asks it for a DOI, with the author's token from the environment. What goes where is "
    "the author's decision: `deposit --dry-run` lists what the bundle holds."
)
_NAMES_DEPOSIT = (
    "this command names `manuscript-guard deposit` with an option that sends, in a form the "
    "guard does not read exactly as an invocation of it. Sending a deposit, and publishing "
    "one, is the author's decision."
)


def _tool_words(words: list[str]) -> list[str] | None:
    """The words after the tool's name where an invocation is plainly the tool: named first,
    by either name, a path or `python -m`, after any `NAME=value`; else None."""
    while words and _ASSIGNMENT.fullmatch(words[0]):
        words = words[1:]
    if words and _TOOL_WORD.fullmatch(words[0]):
        return words[1:]
    if (len(words) > 2 and re.fullmatch(r"(?i)(?:.*[\\/])?python[\d.]*(?:\.exe)?", words[0])
            and words[1] == "-m" and words[2] in _MODULES):  # fmt: skip
        return words[3:]
    return None


def _deposit_words(words: list[str]) -> list[str] | None:
    """The words after `deposit` where an invocation is plainly the tool's `deposit`."""
    rest = _tool_words(words)
    return rest[1:] if rest and rest[0].casefold() == "deposit" else None


def _deposits(command: str) -> tuple[str | None, str | None]:
    """Why a `deposit` in this command is refused, and why one is put to the person.

    Refused: `--publish` in an invocation of `deposit` read exactly, the same words in both
    shells' reading (`_command_words`, as the guards of `set` and `checker import` read a
    command). It makes a record public that cannot be deleted, and is the author's to run at
    a terminal, typing its DOI. Put to the person: `--stage` and `--reserve-doi`, which send
    the bundle or ask for a DOI with the author's token; and any command that names the
    tool, `deposit` and one of the three options in a form not read exactly, or outside an
    invocation of `deposit`: a grep of the documentation, an echo, a pull request's body."""
    # A line continued in bash or PowerShell, read both ways: the break as a space, and as
    # nothing, which is how a shell reads one inside a word (`--sta\` then `ge`).
    # A lone carriage return ends a line, and so an invocation, as a line feed does.
    joined = [re.sub(r"\r(?!\n)", "\n", re.sub(r"[\\`]\r?\n", between, command))
              for between in (" ", "")]  # fmt: skip
    texts = [*joined, *(re.sub("[\\\\`'\"]", "", text) for text in joined)]
    if not any(_NAMES_TOOL.search(text) and re.search(r"(?i)\bdeposit\b", text)
               and re.search(r"(?i)--(?:publish|stage|reserve-doi)\b", text)
               for text in texts):  # fmt: skip
        return None, None
    readings = [_command_words(text, posix=posix) for text in joined for posix in (True, False)]
    flags: set[str] = set()
    named_elsewhere = False
    for invocations, _clean in readings:
        for words in invocations:
            tool = _tool_words(words)
            if tool is not None and (not tool or tool[0].casefold() != "deposit") \
                    and not any(word.casefold() == "deposit" for word in tool):  # fmt: skip
                # The tool running another subcommand, and naming no `deposit`: `check --stage
                # submission`, which a release's refusal tells its reader to run first.
                continue
            rest = _deposit_words(words)
            sending = {found[1].lower() for word in (rest or words)
                       if (found := _SENDING.fullmatch(word))}  # fmt: skip
            if rest is None:
                named_elsewhere = named_elsewhere or bool(sending) or any(
                    _SENDING.search(word) for word in words)  # fmt: skip
            else:
                flags |= sending
    exact = all(clean for _invocations, clean in readings)
    if exact and "publish" in flags:
        return _PUBLISHES, None
    if exact and not named_elsewhere:
        return None, _SENDS if flags else None
    # Named, and not read exactly as an invocation: asked, never refused.
    return None, _NAMES_DEPOSIT


def _approves(command: str) -> str | None:
    """Why an `approve`, a `sign` or a `checker import` in this command is put to the person:
    an approval is an author's statement that they read the manuscript, a sign-off a named
    person's that a finding is acceptable, and an import puts a co-author's name to the answers
    in a file. An agent that runs any of them makes the statement for them."""
    joined = re.sub(r"[\\`]\r?\n", " ", command)
    if _SIGN.search(joined):
        return (
            "`manuscript-guard sign` records that the person authors.yaml names for a role "
            "judged a finding acceptable. Only that person can say so: run it yourself, as "
            "yourself."
        )
    if _REFUSES.search(joined):
        return (
            "`manuscript-guard references --refuse` records that a named person refused a "
            "proposed change to a citation, and why. Only that person can say so: run it "
            "yourself, as yourself."
        )
    if _ASSESSES_REFUSAL.search(joined):
        return (
            "`manuscript-guard references --assess ... --says refuses` reads a co-author's "
            "reply in Word as their refusal of a proposed change to a citation, and records it "
            "as their answer. Whether the reply refuses is the author's to confirm: run it "
            "yourself, or ask them."
        )
    if _NOT_A_CLAIM.search(joined):
        return (
            "`manuscript-guard references --novelty ... --not-a-claim` records a named "
            "person's word that a sentence makes no claim about the literature, which then "
            "needs no search for the earlier study. Only that person can say so: run it "
            "yourself, as yourself."
        )
    if _HAND_SEARCH.search(joined):
        return (
            "`manuscript-guard references --hand-search` files a search a named person ran by "
            "hand, in their name, as their word for what they searched and what it found. Only "
            "that person can say so: run it yourself, as yourself."
        )
    if _imports_answers(joined):
        return (
            "`manuscript-guard checker import` records a co-author's answers under their name "
            "in checks/decisions.csv. Which file is taken as a person's word is the author's "
            "decision: run it yourself, with the files they sent you."
        )
    if _COMMUNICATE_APPROVE.search(joined):
        return (
            "`manuscript-guard communicate approve` records that an author read a channel's "
            "text and approves it to be posted under their name. Only that author can say so: "
            "run it yourself, as yourself."
        )
    if _COMMUNICATE_DONE.search(joined):
        return (
            "`manuscript-guard communicate publish researchgate --done` records that the author "
            "added the paper to ResearchGate by hand. Only the author can say so: run it "
            "yourself, once you have."
        )
    if _COMMUNICATE_ABANDON.search(joined):
        return (
            "`manuscript-guard communicate publish --abandon` records that a thread which "
            "stopped part-way is left as it is, its posts up under the author's name, and lets "
            "a new one begin. Only the author can say so: run it yourself, once you have looked "
            "at the account's page."
        )
    if not _APPROVE.search(joined):
        return None
    return (
        "`manuscript-guard approve` records that an author read the manuscript and approves "
        "it. Only that author can say so: run it yourself, as yourself."
    )


def _places_again(command: str, payload: dict) -> str | None:
    """Why a `references --mark ... --id <id>` in this command is put to the person: it puts
    the entry on another sentence, and a person's decision or answer of it with it; or it
    puts an entry whose `replace` or `add` nobody answered on a sentence that cites the work
    proposed, which counts as accepting it (Basile, 2026-11-05: an agent could otherwise
    clear `currency-change-unanswered`, a person's to clear, by re-placing the entry on a
    near copy). Where the entry holds neither, it is the agent's to run; where
    literature/currency.yaml or references.bib cannot be read, or there is no project here,
    it is asked."""
    joined = re.sub(r"[\\`]\r?\n", " ", command)
    ids = [found[1] for found in _PLACES_AGAIN.finditer(joined)]
    if not ids:
        return None
    held: list[str] = []
    accepting: list[str] = []
    no_claim: list[str] = []
    root = _project_root(payload)
    try:
        from manuscript_guard.contracts import load_project
        from manuscript_guard.currency.records import read_entries

        if root is None:
            raise ValueError("no project")
        project = load_project(root)[0]
        entries, report = read_entries(project)
        if report.failures:
            raise ValueError("unreadable")
        by_id = {entry.id: entry for entry in entries}
        for one in ids:
            entry = by_id.get(one)
            decision = (entry.decision or {}) if entry else {}
            if entry and entry.novelty and entry.not_a_claim:
                no_claim.append(one)
            elif entry and (entry.answer or decision.get("by") not in (None, "rules")):
                held.append(one)
            elif (entry and decision.get("action") in ("replace", "add")
                  and decision.get("candidate")
                  and _onto_the_candidate(joined, one, str(decision["candidate"]), project)):
                accepting.append(one)
    except Exception:  # noqa: BLE001 - what cannot be read is asked
        held = ids
    if no_claim:
        return (
            f"`manuscript-guard references --novelty ... --id {no_claim[0]}` puts a sentence "
            "into an entry that a person said makes no claim about the literature, which would "
            "make the new sentence no claim too, unsearched. That is theirs to say: run it "
            "yourself, or ask them."
        )
    if held:
        return (
            f"`manuscript-guard references --mark ... --id {held[0]}` puts that entry on "
            "another sentence, with what a person decided or answered of it. That is theirs "
            "to move: run it yourself, or ask them."
        )
    if accepting:
        return (
            f"`manuscript-guard references --mark ... --id {accepting[0]}` puts an entry whose "
            "proposed change nobody has answered on a sentence that cites the work it "
            "proposes, which counts as accepting the change. That is a person's to do: run it "
            "yourself, or ask them."
        )
    return None


def _onto_the_candidate(command: str, entry_id: str, candidate: str, project) -> bool:
    """Whether a `references --mark WORDS @KEY --id <entry_id>` in this command moves the entry
    onto the work it proposes: KEY's entry in references.bib is the candidate, or a sentence
    citing KEY that holds WORDS cites the candidate. A command read two ways by the two
    shells, references.bib missing, or a `--mark` not found beside the id, is taken to."""
    from manuscript_guard.currency.records import is_work
    from manuscript_guard.currency.survey import find_sentence, survey
    from manuscript_guard.literature.bibfile import read_entries as read_bib

    bib_path = project.path("literature") / "references.bib"
    if not bib_path.is_file():
        return True
    bib = read_bib(bib_path)
    candidates = {key for key, fields in bib.items() if is_work(fields, candidate)}
    marks: list[tuple[str, str]] = []
    for invocations, _clean in (_command_words(command, posix=posix) for posix in (True, False)):
        for words in invocations:
            tool = _tool_words(words)
            if not tool or tool[0].casefold() != "references":
                continue
            ids = [tool[i + 1] for i, word in enumerate(tool[:-1]) if word == "--id"]
            ids += [word.split("=", 1)[1] for word in tool if word.startswith("--id=")]
            if entry_id not in [one.strip("\"'") for one in ids]:
                continue
            at = [i for i, word in enumerate(tool) if word == "--mark"]
            if not at or at[0] + 2 >= len(tool):
                return True
            marks.append((tool[at[0] + 1], tool[at[0] + 2].removeprefix("@")))
    if not marks:
        return True
    sentences = survey(project)[0].sentences
    for words, key in marks:
        if key in candidates:
            return True
        if any(candidates & set(one.keys) for one in find_sentence(words, key, sentences)):
            return True
    return False


#: `--open` as a word of the command, which `report-issue` opens the page with.
_OPEN_FLAG = re.compile(r"--open(?:=.*)?", re.IGNORECASE | re.DOTALL)
_OPENS = (
    "`manuscript-guard report-issue --open` opens the project's issue page in your browser "
    "with a report filled in, to be posted under your GitHub account. Read the report it "
    "prints first: nothing is posted until you click Submit there."
)


def _opens_report(command: str) -> str | None:
    """Why an agent's `report-issue --open` is put to the person: it opens a page in their
    browser with a report filled in, to be posted under their GitHub account. Nothing is posted
    until they click, but what the page says is theirs to read first.

    Read as `_posts` reads `--post`, in shell words, so that a quoted note holding a `;`, an `&`
    or a line does not hide an `--open` after it, and an `--open` inside a quoted note is not
    one. A command the words cannot be read of exactly is put to the person too."""
    joined = [re.sub(r"\r(?!\n)", "\n", re.sub(r"[\\`]\r?\n", between, command))
              for between in (" ", "")]  # fmt: skip
    texts = [*joined, *(re.sub("[\\\\`'\"]", "", text) for text in joined)]
    if not any(_NAMES_TOOL.search(text) and re.search(r"(?i)\breport-issue\b", text)
               and re.search(r"(?i)--open(?![\w-])", text) for text in texts):  # fmt: skip
        return None
    readings = [_command_words(text, posix=posix) for text in joined for posix in (True, False)]
    opening = named_elsewhere = False
    for invocations, _clean in readings:
        for words in invocations:
            tool = _tool_words(words)
            if tool and tool[0].casefold() == "report-issue":
                opening = opening or any(_OPEN_FLAG.fullmatch(word) for word in tool[1:])
            elif tool is None:
                # The tool started another way (`uv run`, `bash -c "..."`, `py -m`): an
                # invocation that names it, `report-issue` and `--open` is put to the person.
                said = " ".join(words)
                named_elsewhere = named_elsewhere or bool(
                    _NAMES_TOOL.search(said) and re.search(r"(?i)\breport-issue\b", said)
                    and re.search(r"(?i)--open(?![\w-])", said))  # fmt: skip
    exact = all(clean for _invocations, clean in readings)
    return _OPENS if opening or named_elsewhere or not exact else None


_READS_IN_CONFIDENCE = (
    "`manuscript-guard audit` with --journal, --authors, --design, --cited or --editor is an "
    "editor's or a referee's "
    "reading of a manuscript someone else wrote, which the journal sent in confidence; its "
    "report quotes the manuscript, and read by an agent it reaches the agent's model "
    "provider, which journals' policies forbid. Run it yourself in a terminal, or say yes if "
    "the paper is your own."
)
_COMPARES_IN_CONFIDENCE = (
    "`manuscript-guard compare` sets a revised manuscript beside the version before it, for an "
    "editor or a referee reading a paper someone else wrote, which the journal sent in "
    "confidence; its report quotes both versions, and read by an agent it reaches the agent's "
    "model provider, which journals' policies forbid. Run it yourself in a terminal, or say "
    "yes if the paper is your own."
)
#: `compare` in one invocation of the tool, whatever follows it.
_COMPARES = re.compile(_TOOL + r"compare(?![\w-])", re.IGNORECASE)


def _reads_in_confidence(command: str) -> str | None:
    """Why an `audit` with a reader option, or a `compare`, in this command is put to the
    person: its output quotes a manuscript the journal sent them in confidence
    (`auditing.READER_FLAGS`, decision 4 of the editor and referee layer). Read as
    `_approves` reads its commands, in one invocation of the tool, as a guard against an
    agent's ordinary commands."""
    from manuscript_guard.auditing import READER_FLAGS

    joined = re.sub(r"[\\`]\r?\n", " ", command)
    flags = "|".join(re.escape(flag) for flag in READER_FLAGS)
    reading = re.compile(_TOOL + r"audit\b" + _SAME_COMMAND + rf"(?<![\w-])(?:{flags})(?![\w-])",
                         re.IGNORECASE)  # fmt: skip
    if reading.search(joined):
        return _READS_IN_CONFIDENCE
    return _COMPARES_IN_CONFIDENCE if _COMPARES.search(joined) else None


_RUNS_A_PACKAGE = (
    "`manuscript-guard verify --package` runs the package's own code on this computer, with "
    "your permissions, and this one is not a package that this project's `package` or "
    "`deposit` wrote in its build folder, or its path could not be read. A package a journal "
    "or a colleague sent may do anything its authors wrote: run it yourself in a container or "
    "a virtual machine, or say yes if it is yours."
)
#: `verify` in one invocation of the tool, where that invocation ends, and the `--package`
#: it is given, with the path after it in quotes or not.
_VERIFIES = re.compile(_TOOL + r"verify(?![\w-])", re.IGNORECASE)
_INVOCATION_ENDS = re.compile(rf"[\n;&|]|{_TOOL}[A-Za-z]", re.IGNORECASE)
_PACKAGE_GIVEN = re.compile(
    r"(?<![\w-])--package(?![\w-])(?:(?:=|\s+)(?:\"([^\"]*)\"|'([^']*)'|([^\s\"';&|]+)))?"
)
#: A change of folder, after which a relative path is read from a folder the hook does not
#: know.
_CHANGES_FOLDER = re.compile(
    r"(?:^|[;&|(\n])\s*(?:cd|pushd|chdir|set-location|sl|push-location)\b", re.IGNORECASE
)
#: The folders of the build folder a package of the project's own is written into.
_OWN_PACKAGES = ("package", "deposit")


def _runs_a_package(command: str, payload: dict) -> str | None:
    """Why an agent's `verify --package` in this command is put to the person: it runs the
    package's own code (Basile, 2026-12-03). Not where each package it names is one this
    project wrote, in `<build>/package/` or `<build>/deposit/` of the project the event was
    sent from, by a path read from the command: an absolute one wherever it stands, a relative
    one only where the command changes no folder before it (round 1 of #945)."""
    joined = re.sub(r"[\\`]\r?\n", " ", command)
    for found in _VERIFIES.finditer(joined):
        rest = joined[found.end():]
        ends = _INVOCATION_ENDS.search(rest)
        given = _PACKAGE_GIVEN.search(rest[: ends.start()] if ends else rest)
        if given is None:
            continue
        written = next((one for one in given.groups() if one is not None), None)
        moved = bool(_CHANGES_FOLDER.search(joined[: found.start()]))
        # The project is looked for only here: the guard fires on every shell command, and
        # one that runs no package is let through before any folder is looked at.
        if written is None or not _own_package(written, payload, _project_root(payload),
                                               moved=moved):  # fmt: skip
            return _RUNS_A_PACKAGE
    return None


def _own_package(written: str, payload: dict, root: Path | None, *, moved: bool = False) -> bool:
    """Whether a path written after `--package` leads into a folder of the project's build
    folder that `package` or `deposit` writes: read as written, with no variable, wildcard or
    home folder, a relative one from the folder the event was sent from and not after a
    change of folder (`moved`), its `..` steps taken by their words."""
    if root is None or not written.strip() or re.search(r"[$`%*?~]", written):
        return False
    try:
        cwd = Path(payload.get("cwd") or Path.cwd()).resolve()
        build = _build_folder(root)
        given = Path(written.strip())
        if not given.is_absolute() and moved:
            return False
        led = os.path.normcase(os.path.normpath(given if given.is_absolute() else cwd / given))
    except Exception:  # noqa: BLE001 - a path or a paper.yaml it cannot read is not its own
        return False
    for folder in _OWN_PACKAGES:
        own = os.path.normcase(os.path.normpath(root.resolve() / build / folder))
        if led.startswith(own + os.sep):
            return True
    return False


def _build_folder(root: Path) -> str:
    """The build folder `paper.yaml` names (`paths.build`), or `build`; a setting the hook
    cannot read is no folder of the project's, and nothing is taken for its own."""
    import yaml

    document = yaml.safe_load((root / "paper.yaml").read_text(encoding="utf-8")) or {}
    paths = document.get("paths") if isinstance(document, dict) else None
    named = paths.get("build", "build") if isinstance(paths, dict) else "build"
    if not isinstance(named, str) or not named.strip():
        raise ValueError("paths.build is not a folder")
    return named


#: `references` with `--refuse` in the same invocation, which answers a proposed change.
_REFUSES = re.compile(
    _TOOL + r"references\b" + _SAME_COMMAND + r"(?<![\w-])--refuse\b", re.IGNORECASE
)
#: `references` with `--says refuses` in the same invocation: an assessment of a reply in
#: Word that answers a proposed change.
_ASSESSES_REFUSAL = re.compile(
    _TOOL + r"references\b" + _SAME_COMMAND + r"(?<![\w-])--says(?:\s+|=)[\"']?refuses\b",
    re.IGNORECASE,
)
#: `references --novelty ... --not-a-claim`, which records a person's word that a sentence
#: makes no claim about the literature, and `references --hand-search`, a person's word for a
#: search they ran by hand.
_NOT_A_CLAIM = re.compile(
    _TOOL + r"references\b" + _SAME_COMMAND + r"(?<![\w-])--not-a-claim\b", re.IGNORECASE
)
_HAND_SEARCH = re.compile(
    _TOOL + r"references\b" + _SAME_COMMAND + r"(?<![\w-])--hand-search\b", re.IGNORECASE
)
#: `references --mark ... --id <id>` (or `--novelty ... --id <id>`), in one invocation: it
#: puts an entry, and whatever a person decided or answered of it, on another sentence.
_PLACES_AGAIN = re.compile(
    _TOOL + r"references\b" + _SAME_COMMAND + r"(?<![\w-])--id(?:\s+|=)[\"']?(c[0-9]+)",
    re.IGNORECASE,
)
#: `communicate approve`, and `communicate … --done`, in one invocation of the command.
_COMMUNICATE_APPROVE = re.compile(
    _TOOL + r"communicate\b" + _SAME_COMMAND + r"(?<![\w-])approve\b", re.IGNORECASE
)
_COMMUNICATE_DONE = re.compile(
    _TOOL + r"communicate\b" + _SAME_COMMAND + r"(?<![\w-])--done\b", re.IGNORECASE
)
_COMMUNICATE_ABANDON = re.compile(
    _TOOL + r"communicate\b" + _SAME_COMMAND + r"(?<![\w-])--abandon\b", re.IGNORECASE
)
#: `--post` as a word of the command, which `communicate publish` posts with.
_POST_FLAG = re.compile(r"--post(?:=.*)?", re.IGNORECASE | re.DOTALL)
_POSTS = (
    "`manuscript-guard communicate publish --post` posts the text in public, under the "
    "author's name, from their account, and a post once seen cannot be unseen. It is the "
    "author's to run, at a terminal, once they have read it and approved it: run it yourself. "
    "Without --post it sends nothing, and writes what it would send to communication/outbox/."
)
_NAMES_POST = (
    "this command names `manuscript-guard communicate` with --post, in a form the guard does "
    "not read exactly as an invocation of it. Posting in public under the author's name is "
    "the author's decision."
)


def _posts(command: str) -> tuple[str | None, str | None]:
    """Why a `communicate publish --post` in this command is refused, and why one is put to
    the person, read as `_deposits` reads `deposit --publish`.

    Refused: `--post` in an invocation of `communicate` read exactly, the same words in both
    shells' reading: it posts in public under the author's name. Put to the person: a command
    that names the tool, `communicate` and `--post` in a form not read exactly, or outside an
    invocation of `communicate`: a grep of the documentation, an echo."""
    joined = [re.sub(r"\r(?!\n)", "\n", re.sub(r"[\\`]\r?\n", between, command))
              for between in (" ", "")]  # fmt: skip
    texts = [*joined, *(re.sub("[\\\\`'\"]", "", text) for text in joined)]
    if not any(_NAMES_TOOL.search(text) and re.search(r"(?i)\bcommunicate\b", text)
               and re.search(r"(?i)--post(?![\w-])", text) for text in texts):  # fmt: skip
        return None, None
    readings = [_command_words(text, posix=posix) for text in joined for posix in (True, False)]
    posting = named_elsewhere = False
    for invocations, _clean in readings:
        for words in invocations:
            tool = _tool_words(words)
            if tool is not None and (not tool or tool[0].casefold() != "communicate") \
                    and not any(word.casefold() == "communicate" for word in tool):  # fmt: skip
                continue  # the tool running another subcommand, naming no `communicate`
            rest = tool[1:] if tool and tool[0].casefold() == "communicate" else None
            if rest is None:
                named_elsewhere = named_elsewhere or any(
                    re.search(r"(?i)--post(?![\w-])", word) for word in words)  # fmt: skip
            else:
                posting = posting or any(_POST_FLAG.fullmatch(word) for word in rest)
    exact = all(clean for _invocations, clean in readings)
    if exact and posting:
        return _POSTS, None
    if exact and not named_elsewhere:
        return None, None
    return None, _NAMES_POST


# ---------------------------------------------------------------- the vault
#
# The vault is the folder where the data are held, outside the project, which the operating
# system keeps from the agent (`vault/`, docs/vault.md). Two cases here, both a guard against
# an agent's ordinary commands and not against a deliberate evasion: `vault run` and `vault
# release` are the person's, at a terminal; and a command that names the folder, or the
# variable a run is given it in, is refused while this session can read the folder, and put
# to the person otherwise.

#: How long the shell guard waits, from the first look on disk, to learn whether a command
#: names the folder and whether the folder can be read. Past it, with a vault registered, the
#: command is taken as one that reads it.
VAULT_GUARD_LIMIT = 3.0
#: How long the session start waits for the same, counted from its own start.
VAULT_LIMIT = 5.0
#: `vault` then `run` or `release`, in one command of the line, to be read closer.
_VAULT_VERB = re.compile(r"(?i)\bvault\b[^;&|\n]*?\b(?:run|release)\b")
_VAULT_VERBS = ("run", "release")
#: The options of `vault` that take a value: what follows one is no subcommand.
_VAULT_VALUED = ("--as", "--path")
_RUNS_VAULT = (
    "`manuscript-guard vault run` runs the analysis on the data held in the vault, and `vault "
    "release` lets what it wrote into the project once the custodian's checks pass: each is "
    "the person's to run, at a terminal the agent cannot read, after reading the scripts and "
    "what they wrote (docs/vault.md). Run it yourself."
)
_NAMES_VAULT_RUN = (
    "this command names `manuscript-guard vault run` or `vault release` in a form the guard "
    "does not read exactly as an invocation of it. A run on the real data, and what leaves "
    "the vault, are the person's decision."
)
#: The variable a run on the data is given the folder in, however a shell spells it.
_VAULT_VARIABLE = re.compile(r"manuscript_guard_vault", re.IGNORECASE)
#: What a word needs to lead out of the folder a command is sent from.
_MAY_LEAVE = re.compile(r"[/\\~]|\.\.")
#: The home, as each shell names it where `~` is not written: a POSIX shell's `$HOME` and
#: `${HOME}`, PowerShell's `$env:USERPROFILE` and `$env:HOME` (braced too), cmd's
#: `%USERPROFILE%` and `%HOMEDRIVE%%HOMEPATH%`. Each is read as `~` where it begins a path;
#: in any case, the direction in which a lookalike is refused rather than let through.
_HOME_VARIABLE = re.compile(
    r"(?i)(?<![\w$%])(?:\$\{HOME\}|\$HOME|\$\{env:(?:USERPROFILE|HOME)\}|\$env:(?:USERPROFILE|HOME)"
    r"|%USERPROFILE%|%HOMEDRIVE%%HOMEPATH%)(?![\w%])"
)
#: Where a word joins one path to another: a colon (a POSIX search path, a container's
#: volume, `/secure:/data`) or a semicolon (a Windows search path inside quotes). Kept, so
#: that a drive's colon is told from a semicolon.
_JOINS = re.compile(r"([:;])")
#: The working folder, as each shell names it: read as `.` where it begins a path.
_HERE_VARIABLE = re.compile(
    r"(?i)(?<![\w$%])(?:\$\(pwd\)|\$\(Get-Location\)|\(Get-Location\)|\$\{PWD\}|\$PWD)"
    r"(?![\w%])"
)
#: Inside a quoted word, a program's own quotes, and what ends a word of it besides.
_QUOTES = re.compile(r"[\"']")
_INSIDE = re.compile(r"[\s()\[\],=;&|<>`]+")
_INSIDE_UNESCAPED = re.compile(r"(?<!\\)[\s()\[\],=;&|<>`]+")
#: A word that begins with a drive, `C:` or `C:x`: a path, though it has no separator.
_DRIVE = re.compile(r"[A-Za-z]:")
#: Git Bash's drive, written with one slash or two: `/c/x`, `//c/x`.
_GIT_BASH_DRIVES = re.compile(r"//?([A-Za-z])(/.*)")
_VAULT_UNREADABLE = (
    "The vault's local file, .manuscript-guard/vault.local.yaml, cannot be read, so which "
    "folder holds the data is not known here, and a command that names a path is refused. Run "
    "`manuscript-guard vault check`, or `manuscript-guard vault init --refresh`, at a terminal."
)


def _vault_subcommand(words: list[str]) -> str | None:
    """The subcommand of `vault`, as argparse reads it: the first word after `vault` that is
    neither an option nor the value of one that takes a value."""
    valued = False
    for word in words:
        if valued:
            valued = False
        elif word.startswith("-"):
            valued = word in _VAULT_VALUED
        else:
            return word.casefold()
    return None


def _vault_runs(command: str) -> tuple[str | None, str | None]:
    """Why a `vault run` or `vault release` in this command is refused, and why one is put to
    the person, read as `_posts` reads `communicate publish --post`: refused in an invocation
    of `vault` read exactly whose subcommand is one of them, the same words in both shells'
    reading; asked where the tool, `vault` and the verb are named in a form not read exactly,
    or outside an invocation. A file or a person named `release` is no subcommand."""
    joined = [re.sub(r"\r(?!\n)", "\n", re.sub(r"[\\`]\r?\n", between, command))
              for between in (" ", "")]  # fmt: skip
    texts = [*joined, *(re.sub("[\\\\`'\"]", "", text) for text in joined)]
    if not any(_NAMES_TOOL.search(text) and _VAULT_VERB.search(text) for text in texts):
        return None, None
    readings = [_command_words(text, posix=posix) for text in joined for posix in (True, False)]
    running = named_elsewhere = False
    for invocations, _clean in readings:
        for words in invocations:
            tool = _tool_words(words)
            if tool and tool[0].casefold() == "vault":
                running = running or _vault_subcommand(tool[1:]) in _VAULT_VERBS
            elif tool is None:
                said = " ".join(words)
                named_elsewhere = named_elsewhere or bool(
                    _NAMES_TOOL.search(said) and _VAULT_VERB.search(said))  # fmt: skip
    exact = all(clean for _invocations, clean in readings)
    if exact and running:
        return _RUNS_VAULT, None
    if exact and not named_elsewhere:
        return None, None
    return None, _NAMES_VAULT_RUN


def _names_vault_variable(command: str) -> bool:
    return bool(_VAULT_VARIABLE.search(command)
                or _VAULT_VARIABLE.search(re.sub("[\\\\`'\"]", "", command)))  # fmt: skip


def _comparable(path: str) -> str:
    """A path as two spellings of it compare: `..` and `.` taken out, and on Windows one
    kind of slash and one case. On macOS one case too: its volumes are most often
    case-insensitive, and on one that is not, a command is refused that need not be."""
    found = os.path.normcase(os.path.normpath(path))
    return found.lower() if sys.platform == "darwin" else found


def _within(path: str, folder: str) -> bool:
    """Whether `path` is `folder` or inside it, both `_comparable`. A folder whose name
    begins with the vault's, `data2` beside `data`, is not inside it."""
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def _pieces(word: str) -> list[str]:
    """The word, then each path it joins to another by a colon or a semicolon, where it joins
    any: `/opt/lib:/secure/extract` is also `/opt/lib` and `/secure/extract`. On Windows a
    drive's letter keeps its colon, `C:/tools;D:/secure` being `C:/tools` and `D:/secure`."""
    split = _JOINS.split(word)
    if len(split) == 1:
        return [word]
    parts = [split[0]]
    for join, part in zip(split[1::2], split[2::2], strict=True):
        # One letter, a colon, then a slash: a drive's colon on Windows. Across a semicolon
        # there is no drive: `C;/tools` is `C` and `/tools`.
        if (os.name == "nt" and join == ":" and len(parts[-1]) == 1 and parts[-1].isalpha()
                and part[:1] in ("/", "\\")):  # fmt: skip
            parts[-1] += ":" + part
        else:
            parts.append(part)
    return [word, *(part for part in parts if part)]


def _sub_words(word: str) -> list[str]:
    """The word, each part of it between quotes of either kind, and each word of those parts:
    a quoted program names its paths inside it, `python -c "pd.read_csv('/secure/x.csv')"`.
    The parts keep their spaces, so that a path with a space in it is read whole too."""
    parts = [part for part in _QUOTES.split(word) if part]
    words = [one for part in parts for one in _INSIDE.split(part) if one]
    # And split where a space is not escaped, the escape then taken off: `cat /x/My\ Data/y`
    # inside `bash -c "..."` (the fix-only round of #488).
    escaped = [one.replace("\\ ", " ") for part in parts
               for one in _INSIDE_UNESCAPED.split(part) if one]  # fmt: skip
    return list(dict.fromkeys([word, *parts, *words, *escaped]))


def _vault_path(word: str, cwd: Path) -> str | None:
    """Where a word of a command points, as written: from the folder the command is sent from,
    `~` as the home, and Git Bash's `/c/...` and `//c/...` as `C:/...`."""
    if len(word) > _LONGEST_PATH:
        return None
    if word.startswith("~"):
        word = os.path.expanduser(word)
    elif os.name == "nt" and (drive := _GIT_BASH_DRIVES.fullmatch(word)):
        word = f"{drive[1]}:{drive[2]}"
    return os.path.join(cwd, word)


def _vault_named(command: str, cwd: Path, folders: list[str], *, links: bool = True) -> bool:
    """Whether a word of the command is the vault's folder or a path inside it, in any
    spelling `_words` finds a path in: quoted or not, after an `=` or an `@`, joined to another
    by a colon or a semicolon, relative, from the home as `~` or as each shell names it, as
    Git Bash writes a drive, with another case on Windows and macOS, or through a link of the
    command's. `folders` are the folder's spellings the registration kept, as typed and as its
    links lead, so that none of the folder's links is looked up here. A path held in a variable
    of the agent's own, built at run time or globbed for the folder itself is not seen
    (DESIGN.md, Known gaps)."""
    kept = {_comparable(folder) for folder in folders}
    text = _HERE_VARIABLE.sub(".", _HOME_VARIABLE.sub("~", command))
    # The command's own words, the parts and words inside their quotes (`_sub_words`, the word
    # itself first), and the pieces each is joined from by `:` or `;`.
    pieces = list(dict.fromkeys(piece for word in _words(text) for sub in _sub_words(word)
                                for piece in _pieces(sub)))  # fmt: skip
    # Every path as written first, which needs no look on disk.
    paths = dict.fromkeys(path for piece in pieces if (path := _vault_path(piece, cwd)))
    if any(_within(_comparable(path), one) for path in paths for one in kept):
        return True
    if not links:
        return False
    # Then through links, on this machine only: asking Windows about `//host/share` waits for
    # the host. The working folder first, once: inside the vault, every name is a path in it.
    with contextlib.suppress(OSError, ValueError, RuntimeError):
        if any(_within(_comparable(os.path.realpath(cwd)), one) for one in kept):
            return True
    # A piece that could be a path is followed, every one. A bare name leads out of the
    # working folder only as a link the folder holds, so it is followed only where it names
    # one: the folder is listed once, and a long quoted program is a few looks, not hundreds.
    held = _links_held(cwd)
    followed = dict.fromkeys(
        path for piece in pieces
        if (_MAY_LEAVE.search(piece) or (os.name == "nt" and _DRIVE.match(piece))
            or _bare(piece) in held)
        and (path := _vault_path(piece, cwd))
    )  # fmt: skip
    for path in followed:
        if path.startswith(("\\\\", "//")) or len(Path(path).parts) > _DEEPEST_PATH:
            continue
        with contextlib.suppress(OSError, ValueError, RuntimeError):
            if any(_within(_comparable(os.path.realpath(path)), one) for one in kept):
                return True
    return False


def _links_held(folder: Path) -> set[str]:
    """The names of the entries of `folder` that are links, as `_bare` writes a name: a symbolic
    link, and on Windows a junction or any other reparse point, which `is_symlink` misses.
    Empty where the folder cannot be listed."""
    import stat

    held: set[str] = set()
    with contextlib.suppress(OSError), os.scandir(folder) as entries:
        for entry in entries:
            with contextlib.suppress(OSError):
                reparse = os.name == "nt" and bool(
                    getattr(entry.stat(follow_symlinks=False), "st_file_attributes", 0)
                    & stat.FILE_ATTRIBUTE_REPARSE_POINT)  # fmt: skip
                if entry.is_symlink() or reparse:
                    held.add(_bare(entry.name))
    return held


def _bare(name: str) -> str:
    """A bare name as the file system matches it: as `_comparable` writes it, and on Windows
    without the trailing dots and spaces Win32 drops (`extract.` is `extract`)."""
    return _comparable(name.rstrip(". ") if os.name == "nt" else name)


def _names_the_vault(command: str, cwd: Path, folders: list[str], *,
                     links: bool = True) -> str | None:  # fmt: skip
    """`variable` where the command names MANUSCRIPT_GUARD_VAULT, `folder` where a word of it
    is the vault's folder or a path inside it (`_vault_named`; through a link of the command's
    only with `links`), else None."""
    if _names_vault_variable(command):
        return "variable"
    if folders and _vault_named(command, cwd, folders, links=links):
        return "folder"
    return None


def _vault_reasons(variable: bool | None, readable: bool) -> str:
    what = {True: "names MANUSCRIPT_GUARD_VAULT, the variable a run on the data is given "
                  "the vault's folder in",
            False: "names the vault's folder",
            None: "may name the vault's folder"}[variable]  # fmt: skip
    if readable:
        return (
            f"This command {what}, and the data there can be read from this session (or "
            "whether they can was not found in time): the separation the vault relies on is "
            "not in place, so the command is refused. Work on data/synthetic/; the person "
            "runs what reads the data, at a terminal (docs/vault.md)."
        )
    return (
        f"This command {what}. The folder cannot be read from this session now, but what a "
        "command does there is the person's decision (docs/vault.md)."
    )


def _vault_here(payload: dict) -> bool:
    """Whether a vault is registered on this machine for the project the command is sent
    from."""
    from manuscript_guard.vault import probe

    try:
        root = _project_root(payload)
        return root is not None and probe.local_file(root).is_file()
    except (OSError, ValueError):
        return True  # not known: asked


def _vault_looked_at(command: str, payload: dict, found: dict) -> None:
    """What `_guards_vault` asks of the disk, each answer put in `found` as it comes: whether
    a vault is registered here, what the command names of it, and whether it can be read."""
    from manuscript_guard.vault import probe

    here = Path(os.path.abspath(payload.get("cwd") or Path.cwd()))
    # Upwards from the folder as written first: one reached through a link into the vault
    # resolves to a folder above which there is no project.
    try:
        root = next((up for up in (here, *here.parents) if (up / "paper.yaml").is_file()),
                    None) or _project_root(payload)  # fmt: skip
    except (OSError, ValueError):
        root = _project_root(payload)
    if root is None or not probe.local_file(root).is_file():
        return
    found["registered"] = True
    try:
        spellings = probe.local_spellings(root)
    except probe.VaultFileError:
        found["unreadable"] = True
        return
    cwd = Path(os.path.abspath(payload.get("cwd") or Path.cwd()))
    # As written first, with no look on disk; then through the command's links.
    named = _names_the_vault(command, cwd, spellings, links=False)
    if named is None:
        named = _names_the_vault(command, cwd, spellings)
    found["named"] = named
    if found["named"] is not None:
        try:
            found["said"] = probe.state(root)[0]
        except (probe.VaultFileError, OSError, ValueError):
            found["said"] = None  # not known: taken as readable


def _guards_vault(command: str, payload: dict) -> tuple[str | None, str | None]:
    """Why a command that names the vault's folder or its variable is refused, and why one is
    put to the person: refused while this session can read the folder (decision 3 of the
    vault's design), or where that cannot be learnt in `VAULT_GUARD_LIMIT`; asked where it
    cannot. Nothing is asked of a project with no vault registered on this machine.

    Every look on disk, the project's vault files, the links of the command's words and the
    probe, is made on a thread within `VAULT_GUARD_LIMIT`, but for `_vault_here`'s look behind a
    command that only names `vault run` or `release`. The words are compared as written
    first, with no look on disk. Past the limit: a command that names the folder as written is
    refused, the probe not having said it cannot be read; one whose words were being followed
    through their links, in a project whose vault is known, is refused as one that may name
    it; one stopped before the vault was found is let through. A vault local file that is
    there and cannot be read refuses the command.

    A command with no word that can lead out of the folder it is sent from, no slash, no
    backslash, no `~` and no `..`, names no folder outside the project, and is let through
    before any folder is looked at: the guard fires on every shell command."""
    import threading

    if not _MAY_LEAVE.search(command) and not _names_vault_variable(command):
        return None, None
    from manuscript_guard.vault import probe

    found: dict = {}

    def look() -> None:
        try:
            _vault_looked_at(command, payload, found)
        except Exception as exc:  # noqa: BLE001 - a hook must never break the session
            _recorded(exc, "guard-submission: the vault")
            found["failed"] = True

    worker = threading.Thread(target=look, name="manuscript-guard-vault-guard", daemon=True)
    worker.start()
    worker.join(VAULT_GUARD_LIMIT)
    if worker.is_alive():
        _LEFT_RUNNING.append(worker)
        if not found.get("registered") or ("named" in found and found["named"] is None):
            return None, None
        named = found.get("named")
        return _vault_reasons(None if named is None else named == "variable", readable=True), None
    if found.get("unreadable"):
        return _VAULT_UNREADABLE, None
    if found.get("failed") or found.get("named") is None:
        return None, None
    variable = found["named"] == "variable"
    if found.get("said") == probe.UNREACHABLE:
        return None, _vault_reasons(variable, readable=False)
    return _vault_reasons(variable, readable=True), None


def _vault_line(answer: str | None) -> str:
    """The session's line on the vault, from what the probe answered."""
    from manuscript_guard.vault import probe

    if answer == probe.READABLE:
        return (
            "manuscript-guard: the data in the vault's folder can be read from this session, "
            "so the separation the vault relies on is not in place (docs/vault.md). Work on "
            "data/synthetic/, and do not read the folder, list it or name it in a command: the "
            "person runs what reads the data, at a terminal."
        )
    if answer == probe.UNREACHABLE:
        return "manuscript-guard: the vault's folder cannot be reached from this session."
    return (
        f"manuscript-guard: whether this session can read the vault's folder was not found in "
        f"{VAULT_LIMIT:g} s, or its files under .manuscript-guard/ and design/ could not be "
        "read: run `manuscript-guard vault check`. Until it says otherwise, do not read the "
        "folder or name it in a command."
    )


def _vault_started(payload: dict):
    """The probe of the vault, started, where the project has one registered here."""
    from manuscript_guard.vault import probe

    root = _project_root(payload)
    if root is None or not probe.local_file(root).is_file():
        return None
    return probe.Pending(root)


def _moves_stage_back(command: str, payload: dict) -> str | None:
    """Why a `set` in this command is put to the author (`set_guard`): it moves the stage
    back, takes a guideline away or replaces the journal, or the guard cannot read what it
    changes."""
    from manuscript_guard.set_guard import asks

    try:
        cwd: Path | None = Path(payload.get("cwd") or Path.cwd()).resolve()
    except (OSError, RuntimeError, ValueError, TypeError):
        cwd = None  # asked: the hook's own folder is not the command's
    return asks(command, cwd)


def _sends_without_asking(command: str, payload: dict) -> str | None:
    """What a `review --run --yes` in this command would send, and to whom, or None where
    the command runs none.

    `--run` sends the round's panel to the models in `review.models`, and asks the person at
    the terminal first; `--yes` is the answer given in advance. It is for a script the author
    wrote. An agent that types it answers for the author. `--dry-run` sends nothing.

    The other command that sends under the author's name, `communicate publish --post`, is
    read by `_posts`, as `deposit --publish` is by `_deposits`: it is refused, not asked.
    """
    joined = re.sub(r"[\\`]\r?\n", " ", command)  # a line continued in bash or PowerShell
    for found in _REVIEW.finditer(joined):
        rest = joined[found.end() :]
        end = _INVOCATION_END.search(rest)
        arguments = rest[: end.start() if end else len(rest)]
        flags = set(re.findall(r"(?<![\w-])--(run|yes|dry-run|design)\b", arguments))
        if {"run", "yes"} <= flags and "dry-run" not in flags:
            return _what_is_sent(payload, design="design" in flags)
    return None


def _what_is_sent(payload: dict, *, design: bool = False) -> str:
    """The reason the author is asked: the manuscript goes to the models the project names,
    or in a design round the analysis plan does."""
    models: list[str] = []
    root = _project_root(payload)
    if root is not None:
        from manuscript_guard.contracts import ContractError, load_project

        try:
            project, _report = load_project(root)
            listed = (project.paper.get("review") or {}).get("models") or []
            models = [str(model) for model in listed if isinstance(model, str)]
        except (ContractError, ValueError, OSError):
            models = []
    to = ", ".join(models) if models else "the models in paper.yaml's review.models"
    if design:
        return (
            f"`review --design --run --yes` sends the design round's panel, with the analysis "
            f"plan and the feasibility results, to {to}, without asking. Sending the plan away "
            "is the author's decision: `review --design --run --dry-run` shows which files "
            "would go to which host."
        )
    return (
        f"`review --run --yes` sends the round's panel, with the manuscript's text, to {to}, "
        f"without asking. Sending the manuscript away is the author's decision: `review --run "
        f"--dry-run` shows which files would go to which host."
    )


def _check_from(cwd: Path, root: Path) -> str:
    """The submission check as a command that finds the project at `root` from `cwd`.

    The folder is written last. The guard's markers want a verb before the word
    `submission`, and `copy` is one: after the word, a folder called `paper-copy` does not
    make the command submission-shaped, and before it, as in `cd paper-copy && ...`, it does.
    """
    try:
        folder = root.relative_to(cwd)
    except ValueError:  # not below the folder the command was sent from
        folder = root
    return f'{FULL_CHECK} "{folder.as_posix()}"'


def _submission_refusal(root: Path, *, named_from: Path | None = None) -> str | None:
    """Why a submission from this project is refused, or None where its check passes.

    A project found because the command names it is said to be so, and the check the refusal
    names carries the project's folder: from `named_from`, the folder the command was sent
    from, the check alone finds no project.
    """
    from manuscript_guard.cli import _run_gates
    from manuscript_guard.contracts import ContractError

    which = root.name if named_from is None else f"{root.name}, which this command names"
    check = FULL_CHECK if named_from is None else _check_from(named_from, root)
    try:
        report, _project, _stage, _deferred = _run_gates(root, submission=True)
    except ContractError as error:
        # Not an unexpected failure: a file of the project's own cannot be parsed, so no gate
        # ran. Left to `dispatch` this ended in silence and the command went through, from a
        # project in which `check --submission` exits 2.
        return (
            f"manuscript-guard cannot check {which}, so nothing in it has been held to "
            f"the submission standard:\n\n{_cannot_check(error)}\n\n"
            f"Fix that, then run `{check}` on its own."
        )
    if report.ok:
        return None

    lines = [f"  {f.code}: {f.message}" for f in report.failures[:8]]
    more = f"\n  (+{len(report.failures) - 8} more)" if len(report.failures) > 8 else ""
    return (
        f"{len(report.failures)} submission check(s) failing in {which}:\n"
        + "\n".join(lines)
        + more
        + f"\n\nRun `{check}` on its own for the full list."
    )


#: How long the session start and the stop wait for the gates and for deciding what `next`
#: puts first, which gets what the gates leave of it, less `DECIDE_MARGIN`: a decision that
#: does not finish costs the line its "Next:" and not its counts. The agent tool stops a hook
#: at the timeout hooks.json gives it, 60 s for both, and drops what it would have said. The
#: 15 s left are for what comes before the gates (starting Python, the session start's notice,
#: loading the project where its folders are not noted, noting the files) and for saying that
#: the check did not finish. Noting the files has no limit of its own (DESIGN.md, Known gaps).
CHECK_LIMIT = 45.0
#: What the status line keeps of `CHECK_LIMIT` to be said in, after it stops waiting for the
#: decision.
DECIDE_MARGIN = 0.5

#: When the status line being made has to be said by: set for the thread `_status_in_time`
#: starts, and unset where `_status_of` is called on its own, which waits for the decision.
_DEADLINE: contextvars.ContextVar[float | None] = contextvars.ContextVar(
    "manuscript_guard_status_deadline", default=None
)

#: The gates, and the decisions, a hook stopped waiting for. `main` ends the process without
#: them.
_LEFT_RUNNING: list = []


def _status_line(payload: dict) -> str | None:
    """Where the project stands, or why that cannot be said. None outside a project."""
    root = _project_root(payload)
    if root is None:
        return None
    return _status_in_time(root)


def _status_in_time(root: Path) -> str | None:
    """`_status_of(root)`, or, where the gates take longer than `CHECK_LIMIT`, a line that says
    the check did not finish.

    The gates run on a thread of their own, and are left running when the limit passes. Cut
    off by the agent tool instead, the hook said nothing at all, and the author was not told
    that nothing had been checked. A fault of the tool's own is silence, as it was.
    """
    import threading
    import time

    said: list[str | None] = []

    def check() -> None:
        try:
            said.append(_status_of(root))
        except Exception:  # noqa: BLE001 - a fault of the tool's own costs the line, and no more
            said.append(None)

    # The decision of what `next` puts first gets what is left of the limit after the gates.
    context = contextvars.copy_context()
    context.run(_DEADLINE.set, time.monotonic() + CHECK_LIMIT)
    worker = threading.Thread(target=context.run, args=(check,), name="manuscript-guard-check",
                              daemon=True)  # fmt: skip
    worker.start()
    worker.join(CHECK_LIMIT)
    if worker.is_alive():
        _LEFT_RUNNING.append(worker)
        return (
            f"manuscript-guard: the check of {root.name} did not finish in {CHECK_LIMIT:g} s, "
            "so where it stands is not known. Run `manuscript-guard check`."
        )
    return said[0] if said else None


def _status_of(root: Path) -> str:
    """The status line of the project at `root`: its stage, how many findings fail and warn,
    and what `next` would put first; or which file of it cannot be used and why."""
    from manuscript_guard.cli import _gate_run
    from manuscript_guard.contracts import ContractError
    from manuscript_guard.policy import DESCRIPTIONS

    try:
        report, project, stage, deferred, namespace = _gate_run(root, cached=True)
    except ContractError as error:
        # Silence here read as "no project", and the author met the file at submission.
        return (
            f"manuscript-guard: {root.name} cannot be checked, and no gate has run:\n"
            f"{_cannot_check(error)}\n"
            "Fix that, then run `manuscript-guard check`."
        )
    failing = len(report.failures)
    warnings = len(report.warnings)

    parts = [
        f"manuscript-guard: {project.root.name} at stage '{stage}' "
        f"({DESCRIPTIONS[stage]}). {failing} failing, {warnings} warning(s)."
    ]
    if deferred:
        upcoming = min(deferred, key=lambda s: list(DESCRIPTIONS).index(s))
        parts.append(f"{sum(deferred.values())} more become due at '{upcoming}'.")
    if failing:
        parts.append("Run `manuscript-guard check`.")
    if (asked := _asked_of_the_authors(report, project)):
        many = f"{len(asked)} questions for the authors are open"
        parts.append(f"{'1 question for the authors is open' if len(asked) == 1 else many}: "
                     f"{', '.join(asked)}. Ask them; none is yours to answer.")  # fmt: skip
    if (first := _first_action(project, report, stage, deferred, namespace)) is not None:
        parts.append(f"Next: {first} (`manuscript-guard next`).")
    return " ".join(parts)


def _asked_of_the_authors(report, project) -> list[str]:
    """The open questions `next` asks the authors, as a list of them says each."""
    from manuscript_guard.author_questions import open_in

    return [question.name for question, _finding in open_in(report.findings, project.authors)]


def _first_action(project, report, stage: str, deferred: dict, namespace) -> str | None:
    """The title of what `next` would put first, decided on the gate run the status line
    already has, so that the gates run once. None where nothing is left to do, or where
    deciding fails or does not finish before the line's deadline: that costs this part of the
    line, and not the counts before it."""
    import threading
    import time

    said: list[str | None] = []

    def work() -> None:
        try:
            from manuscript_guard.guide import first_action
            from manuscript_guard.guide.reading import from_run

            first = first_action(from_run(project, report, stage, deferred, namespace,
                                          cwd=project.root))  # fmt: skip
            said.append(first.title if first is not None else None)
        except Exception:  # noqa: BLE001 - the counts stand without the advice
            said.append(None)

    # A caller that set no deadline still gets the hook's own limit, never an unbounded wait.
    deadline = _DEADLINE.get()
    left = (CHECK_LIMIT if deadline is None else deadline - time.monotonic()) - DECIDE_MARGIN
    if left <= 0:
        return None
    worker = threading.Thread(target=work, name="manuscript-guard-next", daemon=True)
    worker.start()
    worker.join(left)
    if worker.is_alive():
        _LEFT_RUNNING.append(worker)
        return None
    return said[0] if said else None


# Every version is released to PyPI within minutes of being raised, so the index soon has
# the number the plugin carries and `pip install --upgrade` takes it, wherever the copy
# came from. pipx is the exception: `pipx upgrade` keeps a copy that was installed from
# git on git ("no package index was checked"), so it is reinstalled, which serves a copy
# from PyPI as well.
UPGRADE_COMMAND = (
    "pip install --upgrade manuscript-guard (with pipx: pipx install --force manuscript-guard)"
)

# A clear or a compact happens inside a session that already heard it at its start.
QUIET_SOURCES = ("clear", "compact")


def _version_tuple(text: object) -> tuple[int, ...] | None:
    """`0.2.260` as (0, 2, 260); None for anything that is not plain dotted digits."""
    if not isinstance(text, str) or not re.fullmatch(r"\d+(?:\.\d+)*", text.strip()):
        return None
    try:
        return tuple(int(part) for part in text.strip().split("."))
    except ValueError:  # int() refuses a part of more than 4300 digits
        return None


def _plugin_version() -> str | None:
    """The version of the plugin this hook was started from, if Claude Code says where it is.

    `CLAUDE_PLUGIN_ROOT` names the installed copy of the plugin. Unset, as it is anywhere but
    under Claude Code, there is nothing to compare and the answer is None.
    """
    root = os.environ.get("CLAUDE_PLUGIN_ROOT")
    if not root:
        return None
    try:
        document = json.loads((Path(root) / ".claude-plugin" / "plugin.json").read_text("utf-8"))
    except (OSError, ValueError, RecursionError):  # the last for a file nested past the limit
        return None
    version = document.get("version") if isinstance(document, dict) else None
    return version if isinstance(version, str) else None


def _pinned_command(version: str) -> str:
    """The commands that install one release, named by its number.

    The number is the plugin's, not the latest: a plugin installed from the `stable` branch
    stays on the named release while PyPI moves on, and a tool upgraded to the latest would
    be ahead of its skills by the next session. It is plain dotted digits here: both callers
    have read it as a version first.

    A number is raised on `main` an hour and a half or more before its release is uploaded,
    since the release waits for CI, and a release can fail. A plugin taken from `main` in
    that time names a number PyPI does not have, and pip then finds no such version: the
    notice for a tool behind its plugin says so (`NOT_YET`). A plugin on `stable` never does,
    the branch moving only to a release that is out.
    """
    return (
        f"pip install manuscript-guard=={version} "
        f"(with pipx: pipx install --force manuscript-guard=={version})"
    )


#: What pip says of a number not uploaded yet is "No matching distribution found".
NOT_YET = (
    "If pip finds no such version, the release is not on PyPI yet, as for an hour or two "
    "after the plugin's number is raised: run it again later."
)


def stale_cli_notice() -> str | None:
    """A sentence, when the plugin is newer than this command line tool; otherwise None.

    The plugin's skills name commands and options of the release they were written against,
    and an installed copy of the plugin updates on its own schedule, not with the package. The
    two carry one version number, so older here means a skill may name something this copy
    lacks. It only says so: nothing is blocked, because a stale tool still guards.
    """
    from manuscript_guard import __version__

    plugin = _plugin_version()
    wanted = _version_tuple(plugin)
    have = _version_tuple(__version__)
    if wanted is None or have is None or have >= wanted:
        return None
    return (
        f"manuscript-guard: the plugin is at {plugin.strip()} but the installed command line "
        f"tool is at {__version__}, so a skill may name a command or option this copy lacks. "
        f"Take that release with: {_pinned_command(plugin.strip())}. {NOT_YET}"
    )


# As docs/agent-tools.md gives them. Codex gives a plugin's hooks `CLAUDE_PLUGIN_ROOT` too, by
# its documentation, and a session start does not say which tool sent it, so both are named.
PLUGIN_UPDATE_COMMAND = (
    "`claude plugin marketplace update manuscript-guard`, then "
    "`claude plugin update manuscript-guard@manuscript-guard` (in Codex: "
    "`codex plugin marketplace upgrade manuscript-guard`), and start a new session"
)


def stale_plugin_notice() -> str | None:
    """A sentence, when the plugin is older than this command line tool; otherwise None.

    The installed copy of the plugin changes only when someone updates it, and one installed
    once stayed many releases behind a tool upgraded with pip: its skills lacked commands and
    skills that the tool and the AGENTS.md `init` writes name, `next` and the `guide` skill
    among them, and nothing said so. It only says so: nothing is blocked.
    """
    from manuscript_guard import __version__

    plugin = _plugin_version()
    shipped = _version_tuple(plugin)
    have = _version_tuple(__version__)
    if shipped is None or have is None or shipped >= have:
        return None
    return (
        f"manuscript-guard: the plugin is at {plugin.strip()} but the installed command line "
        f"tool is at {__version__}, so the skills may lack a command or a skill the tool "
        f"names. Update the plugin with {PLUGIN_UPDATE_COMMAND}. To keep the plugin's "
        f"release instead, as a plugin installed from the stable branch does until the next "
        f"named release: {_pinned_command(plugin.strip())}."
    )


def stale_r_notice(payload: dict) -> str | None:
    """A sentence, when the R package installed on this computer is older than the one this
    tool was released with, in a project an R script of which names it; otherwise None.

    A script that calls what the installed copy lacks stops, and says only that there is no
    such function (#807). The gates say it too, as `r-package-older`, and a check that does
    not finish in time says nothing. It only says so: nothing is blocked.
    """
    root = _project_root(payload)
    if root is None:
        return None
    from manuscript_guard import r_package

    # The copy first, which is a few files: where the analysis is takes a project's schemas.
    clause = r_package.older_copy(root)
    if clause is None:
        return None
    analysis = _watched_folders(root, {})[WATCHED_FOLDERS.index("analysis")]
    if not r_package.in_r(analysis, []):
        return None
    return (f"manuscript-guard: {clause}, so a script may call a function it lacks. Install "
            f"it again, in R: {r_package.INSTALL}.")  # fmt: skip


def _hooks_failed() -> str | None:
    """Once, the hooks' failures recorded since this was last said (`diagnostics.crashes`)."""
    try:
        from manuscript_guard.diagnostics import crashes

        return crashes.hook_failures()
    except Exception:  # noqa: BLE001 - a hook must never break the session
        return None


def session_start(payload: dict) -> int:
    """One line on where the manuscript stands, so nobody has to remember.

    Also, once at the start of a session, the notice that the installed command line tool is
    older than the plugin, or the plugin older than the tool, and, where an R script names the
    R package, that the one installed is older than the one this tool was released with. They are
    said here, where they are heard once, and not by the hooks that fire on every edit and
    every shell command.

    And, where a vault is registered on this machine, whether this session can read it: the
    agent is told, and where it can, the person too (`_vault_line`).
    """
    import time

    # Each is guarded on its own, so that neither can cost the other: outside a project there
    # is no status line, and a manifest nobody should have written is no reason to lose it.
    source = payload.get("source") if isinstance(payload, dict) else None
    try:
        notice = None if source in QUIET_SOURCES else stale_cli_notice() or stale_plugin_notice()
    except Exception:  # noqa: BLE001 - a hook must never break the session
        notice = None
    try:
        stale_r = None if source in QUIET_SOURCES else stale_r_notice(payload)
    except Exception as exc:  # noqa: BLE001 - a hook must never break the session
        _recorded(exc, "session-start: the R package")
        stale_r = None
    notice = " ".join(part for part in (notice, stale_r) if part) or None
    # The vault's probe first, on a thread of its own, while the gates run: a few file opens,
    # and a volume that is not mounted is waited for no longer than `VAULT_LIMIT` from here.
    began = time.monotonic()
    try:
        vault = _vault_started(payload)
    except Exception as exc:  # noqa: BLE001 - a hook must never break the session
        _recorded(exc, "session-start: the vault")
        vault = None
    # Before the gates, which may be cut off: the first stop compares with these. A fault here
    # costs the first turn its line, and no more.
    with contextlib.suppress(Exception):
        _note_the_files(payload)
    try:
        status = _status_line(payload)
    except Exception as exc:  # noqa: BLE001 - a fault of the tool's own costs the line, and no more
        _recorded(exc, "session-start: the status line")
        status = None
    separation = shown = None
    if vault is not None:
        from manuscript_guard.vault.probe import READABLE

        answer = vault.answer(VAULT_LIMIT - (time.monotonic() - began))
        if vault.thread.is_alive():
            _LEFT_RUNNING.append(vault.thread)
        separation = _vault_line(answer)
        # Readable, it is the person's to know as well: what the agent is told to keep away
        # from is within its reach.
        shown = separation if answer == READABLE and source not in QUIET_SOURCES else None
    # Said once, so not where nobody reads it (`claude -p`): the next attended session says it.
    failed = None if source in QUIET_SOURCES or _unattended() else _hooks_failed()
    notice = " ".join(part for part in (notice, failed) if part) or None
    context = " ".join(part for part in (status, separation, notice) if part)
    if not context:
        return 0

    output: dict = {
        "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": context}
    }
    if shown or notice:
        output["systemMessage"] = " ".join(part for part in (shown, notice) if part)
    return _emit(output)


# ---------------------------------------------------------------------------- the stop
#
# At the end of a turn that changed what the gates read, the person is shown the line the
# session start gives, beside whatever the agent says it has done. Whether the turn changed
# anything is read from the files themselves, not from the agent tool's record of the turn:
# that record names a file an edit wrote, and not one a shell command wrote, which is how the
# analysis writes its results.

#: What a turn has to change for the stop to say where the manuscript stands: the folders the
#: author writes in and the analysis writes to, wherever `paths:` puts them, and the two files
#: the stage and the authors are read from. A turn that writes only elsewhere, a review record
#: or the plan, gets no line (Known gaps).
WATCHED_FOLDERS = ("manuscript", "analysis", "results", "figures", "literature")
WATCHED_FILES = ("paper.yaml", "authors.yaml")


def _unattended() -> bool:
    """Whether Claude Code was started as `claude -p`, where nobody reads what a hook shows.

    Seen with Claude Code 2.1.303 on 2026-10-20, in two variables it gives a hook, neither of
    them documented. `-p` sets `CLAUDE_CODE_SESSION_ATTENDED` to `0`, where the desktop app
    sets `1`. It sets `CLAUDE_CODE_ENTRYPOINT` to `sdk-cli` too, but only where no Claude Code
    above it has set that variable already: a `claude -p` started from a desktop session
    keeps that session's `claude-desktop`.
    """
    return (
        os.environ.get("CLAUDE_CODE_SESSION_ATTENDED") == "0"
        or os.environ.get("CLAUDE_CODE_ENTRYPOINT") == "sdk-cli"
    )


#: Files an editor or the system writes beside the author's, which no gate reads: Windows'
#: thumbnails and folder settings, and compiled Python outside its cache. The names the
#: reproducibility package leaves out (`deposit/plan.py`'s `JUNK_*`) are all here or hidden,
#: which a test holds; they are not imported from there, since that module brings in the
#: gates, half a second or more at the end of every turn.
_LEFT_BESIDE = frozenset({"Thumbs.db", "desktop.ini", "__pycache__"})
_LEFT_BESIDE_SUFFIXES = (".pyc", ".pyo")


def _not_the_projects(name: str) -> bool:
    """A hidden file or folder, Python's cache of compiled code, or what an editor or the
    system leaves beside a file: Word's owner file while a document is open (`~$main.docx`),
    Emacs's auto-save (`#main.md#`) and an editor's backup (`main.md~`). Each is written
    beside a project's files by the tools that open or run them, and read by no gate, and
    each counted as a change, so the line followed a turn that changed nothing."""
    return (
        name.startswith((".", "~$"))
        or name.endswith("~")
        or (len(name) > 1 and name.startswith("#") and name.endswith("#"))
        or name in _LEFT_BESIDE
        or name.endswith(_LEFT_BESIDE_SUFFIXES)
    )


def _watched_folders(root: Path, before: dict) -> list[Path]:
    """The folders a turn is watched in, where `paths:` in paper.yaml puts them.

    Taken from the last note where paper.yaml is as it was then: asking the project loads
    its schemas, about half a second at the end of every turn. A paper.yaml that cannot be
    read moves nothing, and the folders are looked for under their usual names: the turn
    that left it so has changed a watched file in any case.
    """
    noted, paper = before.get("folders"), before.get("files", {}).get("paper.yaml")
    try:
        found = (root / "paper.yaml").stat()
        if noted is not None and paper and paper[:2] == [found.st_size, found.st_mtime_ns]:
            return [Path(folder) for folder in noted]
    except OSError:
        pass
    from manuscript_guard.contracts import ContractError, load_project

    try:
        project, _report = load_project(root)
        return [project.path(name) for name in WATCHED_FOLDERS]
    except (ContractError, ValueError, OSError, TypeError):
        return [root / name for name in WATCHED_FOLDERS]


def _watched_files(root: Path, folders: list[Path]) -> list[Path]:
    """Each file a turn is watched for a change to, the two named ones whether or not they
    are there."""
    files = [root / name for name in WATCHED_FILES]
    for folder in folders:
        for here, folders_in, names in os.walk(folder):
            folders_in[:] = sorted(name for name in folders_in if not _not_the_projects(name))
            files += [Path(here) / name for name in sorted(names) if not _not_the_projects(name)]
    return files


def _digest(path: Path) -> str | None:
    """The SHA-256 of a file's bytes, or None where it cannot be read."""
    import hashlib

    digest = hashlib.sha256()
    try:
        with path.open("rb") as file:
            while chunk := file.read(1 << 20):
                digest.update(chunk)
    except OSError:
        return None
    return digest.hexdigest()


def _snapshot(root: Path, before: dict) -> dict:
    """The watched folders, and each watched file as its size, the time it was last written
    and the digest of its bytes, under its path from the project's folder.

    A file is read only where its size or time is not what `before` has: the digest noted
    then is still its own. A file that cannot be read has no digest, and is compared by its
    size and time alone.
    """
    import stat

    folders = _watched_folders(root, before)
    noted = before.get("files", {})
    files: dict[str, list] = {}
    for path in _watched_files(root, folders):
        try:
            found = path.stat()
            key = os.path.relpath(path, root).replace("\\", "/")
        except (OSError, ValueError):  # gone since it was listed, or on another drive
            continue
        if not stat.S_ISREG(found.st_mode):
            continue
        size, written = found.st_size, found.st_mtime_ns
        old = noted.get(key)
        same = old is not None and old[:2] == [size, written] and old[2] is not None
        files[key] = [size, written, old[2] if same else _digest(path)]
    return {"folders": [str(folder) for folder in folders], "files": files}


def _differs(before: dict[str, list], now: dict[str, list]) -> bool:
    """Whether a file was added, removed or changed: by its bytes where both digests are
    known, and otherwise by its size and time."""
    if before.keys() != now.keys():
        return True
    return any(
        (old[2] != new[2]) if old[2] and new[2] else (old[:2] != new[:2])
        for old, new in ((before[key], now[key]) for key in now)
    )


def _turn_file(root: Path, session: str) -> Path:
    """Where the files of one project are noted for one session: outside the project, in the
    folder for temporary files, so that nothing the author keeps is written by a hook."""
    import hashlib
    import tempfile

    name = hashlib.sha256(f"{session}\n{root}".encode("utf-8", "replace")).hexdigest()[:32]
    return Path(tempfile.gettempdir()) / "manuscript-guard" / "turns" / f"{name}.json"


def _an_entry(entry: object) -> bool:
    return (
        isinstance(entry, list)
        and len(entry) == 3
        and all(isinstance(part, int) and not isinstance(part, bool) for part in entry[:2])
        and (entry[2] is None or isinstance(entry[2], str))
    )


def _noted(file: Path) -> dict | None:
    """The folders and files as they were last noted, or None where nothing usable was."""
    try:
        note = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(note, dict):
        return None
    folders, files = note.get("folders"), note.get("files")
    if not isinstance(folders, list) or not all(isinstance(one, str) for one in folders):
        return None
    if not isinstance(files, dict) or not all(_an_entry(entry) for entry in files.values()):
        return None
    return {"folders": folders, "files": files}


def _note(file: Path, note: dict) -> None:
    """Keep the files as they are now. Written whole and then put in place, so that a hook
    stopped halfway leaves the last note, not half of one."""
    file.parent.mkdir(parents=True, exist_ok=True)
    partial = file.with_name(f"{file.stem}.{os.getpid()}.part")
    partial.write_text(json.dumps(note), encoding="utf-8")
    os.replace(partial, file)


def _session(payload: dict) -> str | None:
    session = payload.get("session_id")
    return session if isinstance(session, str) and session else None


def _note_the_files(payload: dict) -> None:
    """At the start of a session, note the watched files for its first stop to compare with.

    Only where nothing is noted for this session yet. A session resumed, or compacted in the
    middle of a turn, starts again under the same id, and its last note is still where the
    turn began.
    """
    root = _project_root(payload)
    session = _session(payload)
    if _unattended() or root is None or session is None:
        return
    file = _turn_file(root, session)
    if _noted(file) is None:
        _note(file, _snapshot(root, {}))


def _turn_changed(root: Path, payload: dict) -> bool:
    """Whether a watched file was added, removed or changed since the session started or the
    last turn ended, noting the files as they now are for the next turn.

    With nothing noted, the session start having been cut off or having found no project at
    the folder it was sent from, there is nothing to compare with: the files are noted, and
    the turn is taken to have changed nothing.
    """
    session = _session(payload)
    if session is None:
        return False
    file = _turn_file(root, session)
    before = _noted(file)
    now = _snapshot(root, before or {})
    if now != before:
        _note(file, now)
    return before is not None and _differs(before["files"], now["files"])


def stop(payload: dict) -> int:
    """At the end of a turn that changed a watched file, the line the session start gives.

    It is shown to the person (`systemMessage`) and given to nobody else: a turn that ends
    with failing findings ends, as it did, and the agent is not sent back to work. Codex
    shows the same answer as a warning, and refuses one with any other field. Under
    `claude -p` nobody is there to read it, and nothing is done.
    """
    if _unattended():
        return 0
    root = _project_root(payload)
    if root is None or not _turn_changed(root, payload):
        return 0
    status = _status_in_time(root)
    return _emit({"systemMessage": status}) if status else 0


HANDLERS = {
    "guard-write": guard_write,
    "after-edit": after_edit,
    "guard-submission": guard_submission,
    "session-start": session_start,
    "stop": stop,
}


def dispatch(event: str, payload: dict | None = None) -> int:
    """Run a handler, swallowing anything unexpected.

    A hook that raises in a project that is half-configured teaches the author to remove
    the hook, and they lose the ones that were working.
    """
    handler = HANDLERS.get(event)
    if handler is None:
        return 0
    try:
        return handler(payload if payload is not None else _read_event())
    except Exception as exc:  # noqa: BLE001 - a hook must never break the session
        _recorded(exc, event)
        return 0


def _recorded(exc: Exception, name: str) -> None:
    """Keep a record of a hook's failure on this machine, and say nothing: the agent's tool
    call goes ahead as before, and the next session's start says that a hook failed."""
    with contextlib.suppress(Exception):
        from manuscript_guard.diagnostics import crashes

        crashes.record(exc, kind=crashes.HOOK, name=name)


def main(argv: list[str] | None = None) -> int:
    """Entry point for `manuscript-guard-hook`.

    A separate console script from the main CLI, and this module imports nothing heavy at
    module level, because the submission guard fires on *every* shell command, whichever of
    `Bash`, `PowerShell` and `Monitor` runs it. Routing it through the full CLI would load
    the gates, the build pipeline and the Zotero client before deciding the command has
    nothing to do with a submission.
    """
    from manuscript_guard.streams import utf8_when_piped

    # An answer is JSON in ASCII and reads the same in any encoding; whatever else reaches
    # standard output or error is read as UTF-8 as well.
    utf8_when_piped()
    args = argv if argv is not None else sys.argv[1:]
    if not args or args[0] not in HANDLERS:
        return 0
    code = dispatch(args[0])
    if any(worker.is_alive() for worker in _LEFT_RUNNING):
        # The answer is out, and the gates past their limit are not waited for, nor left to
        # Python's shutdown, which can stop on a thread still holding a stream.
        sys.stdout.flush()
        os._exit(code)
    return code


if __name__ == "__main__":
    sys.exit(main())
