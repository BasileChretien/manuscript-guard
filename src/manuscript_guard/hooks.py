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

import bisect
import contextlib
import contextvars
import json
import os
import re
import sys
from collections.abc import Callable
from pathlib import Path

from manuscript_guard import confidential, hooks_base, hooks_confidential, hooks_vault, hooks_words
from manuscript_guard.guard_rules import _names_releases
from manuscript_guard.hooks_base import (
    _MODULES,
    _SAME_COMMAND,
    _TOOL,
    FULL_CHECK,
    PATCH_TOOL,
    _ask,
    _cannot_check,
    _context,
    _deny,
    _or_nothing,
    _read_event,
    _recorded,
)
from manuscript_guard.hooks_vault import (
    _guards_vault,
    _vault_here,
    _vault_line,
    _vault_runs,
    _vault_started,
)
from manuscript_guard.hooks_words import (
    _NAMES_TOOL,
    _TOOL_WORD,
    _command_words,
    _tool_words,
    _without_messages,
)
from manuscript_guard.hooks_write import after_edit, guard_write

# --------------------------------------------------------------------------- handlers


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
    # the markers are asked, and before the words are read for a project. So is the body of
    # a heredoc or a here-string where the whole command, as it was given, is one of a few
    # exact forms of the shell the tool runs (athlete-leakage-study A5, round 8 of #1054).
    given = str(payload.get("tool_input", {}).get("command", ""))
    tool = str(payload.get("tool_name", ""))
    command = hooks_words._without_bodies(_without_messages(given), given, tool)
    publishes, deposits = _deposits(command)
    posts, names_posting = _posts(command)
    runs_vault, names_vault_run = _vault_runs(command)
    names_vault_run = names_vault_run if names_vault_run and _vault_here(payload) else None
    reads_vault, names_vault = _guards_vault(command, payload)
    theirs = hooks_confidential.guards(command, payload)
    refused = [one for one in (theirs, publishes, posts, runs_vault, reads_vault) if one]
    if refused:
        return _deny("PreToolUse", "\n\n".join(refused))
    asked = _questions(command, payload, (deposits, names_posting, names_vault_run, names_vault))
    if not _submission_shaped(command):
        return _ask("PreToolUse", asked, payload) if asked else 0

    root = hooks_base._project_root(payload)
    refusals = [_submission_refusal(root)] if root is not None else []
    # Then the projects the command names, which from a project's own folder is how a second
    # one is reached: `cd ../second && manuscript-guard submit`. The search for them must not
    # cost the project the command was sent from its refusal, and one named project that the
    # tool itself fails on must not cost the others theirs.
    try:
        cwd = Path(payload.get("cwd") or Path.cwd()).resolve()
        others = [named for named in hooks_words._named_projects(command, cwd) if named != root]
    except Exception:  # noqa: BLE001 - a hook must never break the session
        others = []
    refusals += [
        _or_nothing(lambda named: _submission_refusal(named, named_from=cwd), named)
        for named in others
    ]
    refusals = [refusal for refusal in refusals if refusal]
    if refusals:
        return _deny("PreToolUse", "\n\n".join(refusals + ([asked] if asked else [])))
    return _ask("PreToolUse", asked, payload) if asked else 0


def _questions(command: str, payload: dict, found: tuple[str | None, ...]) -> str | None:
    """Every question this command raises for the person, a paragraph each: those `found`
    already, then what the command would send, record in someone's name, open, set or run. One
    answer lets the whole command through, so a question left out would be answered unread. One
    that cannot be read costs the others nothing, and is recorded as `dispatch` records it."""

    def read(ask: Callable[[], str | None]) -> str | None:
        try:
            return ask()
        except Exception as exc:  # noqa: BLE001 - a hook must never break the session
            _recorded(exc, "guard-submission")
            return None

    asks: tuple[Callable[[], str | None], ...] = (
        lambda: _names_releases(command),
        lambda: _sends_without_asking(command, payload),
        lambda: _approves(command),
        lambda: _places_again(command, payload),
        lambda: _opens_report(command),
        lambda: _asks_of_a_journal(command),
        lambda: _moves_stage_back(command, payload),
        lambda: _reads_in_confidence(command),
        lambda: _runs_a_package(command, payload),
    )
    return "\n\n".join(filter(None, (*found, *map(read, asks)))) or None


#: Where one invocation of the command ends: at the next `;`, `&`, `|` or line, or at the
#: next invocation.
_INVOCATION_END = re.compile(r"[;&|\n]|" + _TOOL + r"[A-Za-z]", re.IGNORECASE)
#: The one command let through for its help: the tool by its name alone, a subcommand or none,
#: and `-h` or `--help`, one space between, and nothing else. Three rounds of review each found
#: a way past a broader reading, through a line continued in one shell only, an expression
#: PowerShell evaluates in an argument, and a quote PowerShell 5.1 hands on unescaped (#513).
_ONLY_HELP = re.compile(r"(?:manuscript-guard|mguard)(?:\.exe)?(?: [a-z][a-z-]*)? (?:-h|--help)")
#: And the look at the pack that is there, which makes none, read as narrowly.
_ONLY_LOOKS = re.compile(r"(?:manuscript-guard|mguard)(?:\.exe)? submit --made(?: --json)?")


def _submission_shaped(command: str) -> bool:
    """Whether the command looks like a submission (`SUBMISSION_MARKERS`) and is not exactly the
    tool asked for its help (`_ONLY_HELP`): `manuscript-guard submit --help` prints the options
    of `submit` and exits, and it was refused while the submission check failed. Nor the tool asked
    which pack is there (`_ONLY_LOOKS`)."""
    markers = hooks_base.SUBMISSION_MARKERS  # read here, so that a test may replace it
    if _ONLY_HELP.fullmatch(command) or _ONLY_LOOKS.fullmatch(command):
        return False
    return markers.search(command) is not None


#: A `review` in quotes, `mguard "review"`, runs as one. Only a bare one makes the quotes around
#: it a command of their own (`_quoted_as_text`): quotes that pair oddly hold a quoted one too.
_BARE_REVIEW = re.compile(_TOOL + r"review\b", re.IGNORECASE)
_REVIEW = re.compile(_TOOL + r"[\"']?review\b", re.IGNORECASE)
#: What a command writes to a file. Those of one command are read with a space between, since in
#: `>a1>b` the digit may be the name's or the next one's, and each more doubled the ways to read.
_REDIRECT = r"[\d*]?(?:>>?|&>)\s*(?:&\d|[^\s;&|()<>]+)"
#: One `review` that opens the command, with the options of a run, each in full, and no folder;
#: then where its output goes, and the end of that invocation.
_ONE_REVIEW = re.compile(
    r"\s*(?:[\w.:~\\/-]*python[\d.]*(?:\.exe)?\s+-m\s+|[\w.:~\\/-]*[\\/])?" + _TOOL + r"review"
    r"(?:\s+--(?:run|yes|design|one-each|round[= ]\d+|agreed[= ][\"']?\w+[\"']?))+"
    rf"(?:\s*{_REDIRECT}(?:\s+{_REDIRECT})*)?\s*(?=[;&|\n]|$)", re.IGNORECASE
)  # fmt: skip
_APPROVE = re.compile(_TOOL + r"approve\b", re.IGNORECASE)
_SIGN = re.compile(_TOOL + r"sign\b", re.IGNORECASE)
_DECLARE = re.compile(_TOOL + r"declare\b", re.IGNORECASE)
#: The options of `checker` that take a value: what follows one is its value, not the verb.
_CHECKER_VALUED = ("--for", "--to", "-o", "--output", "--title", "--items", "--except",
                   "--answers", "--check", "--agreed")  # fmt: skip
_CHECKER_WORD = re.compile(r"\bchecker\b", re.IGNORECASE)
_IMPORT_WORD = re.compile(r"\bimport\b", re.IGNORECASE)
#: What `checker` does that records nothing: the verbs that may stand where `import` is an
#: option's value.
_CHECKER_READS = ("build", "status", "recap")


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
    """Why an `approve`, a `sign`, a `declare`, a `checker import` or a person's word on a journal's
    rule in this command is put to the person:
    an approval is an author's statement that they read the manuscript, a sign-off a named
    person's that a finding is acceptable, and an import puts a co-author's name to the answers
    in a file. An agent that runs any of them makes the statement for them, so each has its
    paragraph where the command makes several."""
    joined = re.sub(r"[\\`]\r?\n", " ", command)
    said = []
    if _SIGN.search(joined):
        said.append(
            "`manuscript-guard sign` records that a person authors.yaml names judged a "
            "finding acceptable. Only that person can say so: run it yourself, as yourself."
        )
    if _DECLARE.search(joined):
        said.append(
            "`manuscript-guard declare` records an author's word for which AI tools were used for "
            "the paper, or that none was, in their name and with today's date. The paper prints "
            "it. Say yes only if you are that author and this is what you say."
        )
    if _REFUSES.search(joined):
        said.append(
            "`manuscript-guard references --refuse` records that a named person refused a "
            "proposed change to a citation, and why. Only that person can say so: run it "
            "yourself, as yourself."
        )
    if _LEAVES.search(joined):
        said.append(
            "`manuscript-guard review --answer ... --leave` records that an author decided to "
            "leave a finding as it is, and why, in their name. The submission pack's manifest "
            "lists each finding of a panel left so. Only that author can say so: run it yourself, "
            "as yourself."
        )
    # Its words alone do not show it after a comment that holds an apostrophe.
    if (_gives(command, "journal", "confirm", "no-rule", "take-out")
            or _SAYS_OF_A_RULE.search(joined)):  # fmt: skip
        said.append(
            "`manuscript-guard journal --confirm` records that a named person read the journal's "
            "page and says that a rule is the one for this paper, `--no-rule` that the page has no "
            "such rule, and `--take-out` takes a rule out, which the paper is then not held to. "
            "Only a person can say so: run it yourself, as yourself."
        )
    if _ASSESSES_REFUSAL.search(joined):
        said.append(
            "`manuscript-guard references --assess ... --says refuses` reads a co-author's "
            "reply in Word as their refusal of a proposed change to a citation, and records it "
            "as their answer. Whether the reply refuses is the author's to confirm: run it "
            "yourself, or ask them."
        )
    if _NOT_A_CLAIM.search(joined):
        said.append(
            "`manuscript-guard references --novelty ... --not-a-claim` records a named "
            "person's word that a sentence makes no claim about the literature, which then "
            "needs no search for the earlier study. Only that person can say so: run it "
            "yourself, as yourself."
        )
    if _HAND_SEARCH.search(joined):
        said.append(
            "`manuscript-guard references --hand-search` files a search a named person ran by "
            "hand, in their name, as their word for what they searched and what it found. Only "
            "that person can say so: run it yourself, as yourself."
        )
    if _files_a_search(joined):
        said.append(
            "`manuscript-guard record search` files a search in the name of the person who ran "
            "it, with the number of records they read on the database's page. Say yes only if "
            "you ran this search, on that day, and read that number there."
        )
    if _imports_answers(joined):
        said.append(
            "`manuscript-guard checker import` records a co-author's answers under their name "
            "in checks/decisions.csv, and their approval of the paper where the file holds one. "
            "Which file is taken as a person's word is the author's "
            "decision: run it yourself, with the files they sent you."
        )
    if _COMMUNICATE_APPROVE.search(joined):
        said.append(
            "`manuscript-guard communicate approve` records that an author read a channel's "
            "text and approves it to be posted under their name. Only that author can say so: "
            "run it yourself, as yourself."
        )
    if _COMMUNICATE_DONE.search(joined):
        said.append(
            "`manuscript-guard communicate publish researchgate --done` records that the author "
            "added the paper to ResearchGate by hand. Only the author can say so: run it "
            "yourself, once you have."
        )
    if _COMMUNICATE_ABANDON.search(joined):
        said.append(
            "`manuscript-guard communicate publish --abandon` records that a thread which "
            "stopped part-way is left as it is, its posts up under the author's name, and lets "
            "a new one begin. Only the author can say so: run it yourself, once you have looked "
            "at the account's page."
        )
    theirs = _acts_on_theirs(command)
    if theirs == "read":
        said.append(
            "`manuscript-guard confidential read` gives a paper a journal sent to a model on this "
            "computer. Whether that journal allows it is the person's to say, and what it prints "
            "is not for another model: run it yourself, at a terminal."
        )
    elif theirs:
        said.append(
            "`manuscript-guard confidential delete` deletes a paper a journal sent for good, with "
            "all that is kept beside it. Whether it is still needed is the person's to say, and "
            "what it lists is not for a model: run it yourself, at a terminal."
        )
    if _APPROVE.search(joined):
        said.append(
            "`manuscript-guard approve` records that an author read the manuscript and approves "
            "it. Only that author can say so: run it yourself, as yourself."
        )
    return "\n\n".join(said) or None


def _places_again(command: str, payload: dict) -> str | None:
    """Why a `references --mark ... --id <id>` in this command is put to the person: it puts
    the entry on another sentence, and a person's decision or answer of it with it; or it
    puts an entry whose `replace` or `add` nobody answered on a sentence that cites the work
    proposed, which counts as accepting it (Basile, 2026-11-05: an agent could otherwise
    clear `currency-change-unanswered`, a person's to clear, by re-placing the entry on a
    near copy). Where the entry holds neither, it is the agent's to run; where
    literature/currency.yaml or references.bib cannot be read, or there is no project here,
    it is asked. Each entry the command moves so has its paragraph."""
    joined = re.sub(r"[\\`]\r?\n", " ", command)
    ids = list(dict.fromkeys(found[1] for found in _PLACES_AGAIN.finditer(joined)))
    if not ids:
        return None
    held: list[str] = []
    accepting: list[str] = []
    no_claim: list[str] = []
    root = hooks_base._project_root(payload)
    try:
        from manuscript_guard.contracts import load_paths
        from manuscript_guard.currency.records import read_entries

        if root is None:
            raise ValueError("no project")
        project = load_paths(root)[0]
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
    said = [
        f"`manuscript-guard references --novelty ... --id {one}` puts a sentence "
        "into an entry that a person said makes no claim about the literature, which would "
        "make the new sentence no claim too, unsearched. That is theirs to say: run it "
        "yourself, or ask them."
        for one in no_claim
    ]
    said += [
        f"`manuscript-guard references --mark ... --id {one}` puts that entry on "
        "another sentence, with what a person decided or answered of it. That is theirs "
        "to move: run it yourself, or ask them."
        for one in held
    ]
    said += [
        f"`manuscript-guard references --mark ... --id {one}` puts an entry whose "
        "proposed change nobody has answered on a sentence that cites the work it "
        "proposes, which counts as accepting the change. That is a person's to do: run it "
        "yourself, or ask them."
        for one in accepting
    ]
    return "\n\n".join(said) or None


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


_OPENS = (
    "`manuscript-guard report-issue --open` opens the project's issue page in your browser "
    "with a report filled in, to be posted under your GitHub account. Read the report it "
    "prints first: nothing is posted until you click Submit there."
)


def _opens_report(command: str) -> str | None:
    """Why an agent's `report-issue --open` is put to the person: it opens a page in their
    browser with a report filled in, to be posted under their GitHub account. Nothing is posted
    until they click, but what the page says is theirs to read first.

    Read as `_posts` reads `--post`, in shell words (`_gives`)."""
    return _OPENS if _gives(command, "report-issue", "open") else None


def _asks_of_a_journal(command: str) -> str | None:
    """Why a `journal --propose` with its yes is put to the person. Without one it asks at a
    terminal, which an agent has none of, and with `--dry-run` it sends nothing."""
    joined = re.sub(r"[\\`]\r?\n", " ", command)
    # As of a person's word on a rule: an apostrophe in a comment hides neither option.
    if not (
        (_gives(command, "journal", "propose") and _gives(command, "journal", "yes", "agreed"))
        or (_PROPOSES.search(joined) and _WITH_A_YES.search(joined))
    ):
        return None
    return (
        "`manuscript-guard journal --propose --yes` sends the text of the journal's stored pages "
        "and the type of article to the model it names, without asking, and a provider may charge "
        "for it. Nothing of the paper goes. The yes is the author's: the same with `--dry-run` in "
        "place of `--yes` shows what would go to which host."
    )


def _gives(command: str, subcommand: str, *options: str) -> bool:
    """Whether this command runs the tool's `subcommand` with one of `options`, as far as its words
    tell. They are shell words, so that a quoted note holding a `;`, an `&` or a line does not hide
    an option after it, and an option inside a quoted note is not one. A command that names them and
    whose words cannot be read exactly is taken to give it."""
    flag = f"--(?:{'|'.join(options)})"
    named, given = re.compile(rf"(?i)\b{subcommand}\b"), re.compile(rf"(?i){flag}(?![\w-])")
    word_given = re.compile(rf"(?is){flag}(?:=.*)?")
    joined = [re.sub(r"\r(?!\n)", "\n", re.sub(r"[\\`]\r?\n", between, command))
              for between in (" ", "")]  # fmt: skip
    texts = [*joined, *(re.sub("[\\\\`'\"]", "", text) for text in joined)]

    def names(text: str) -> bool:
        return bool(_NAMES_TOOL.search(text) and named.search(text) and given.search(text))

    if not any(map(names, texts)):
        return False
    readings = [_command_words(text, posix=posix) for text in joined for posix in (True, False)]
    for invocations, clean in readings:
        if not clean:
            return True
        for words in invocations:
            tool = _tool_words(words)
            if tool and tool[0].casefold() == subcommand:
                if any(word_given.fullmatch(word) for word in tool[1:]):
                    return True
            elif tool is None and names(" ".join(words)):
                # The tool started another way: `uv run`, `bash -c "..."`, `py -m`.
                return True
    return False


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
    said = [_READS_IN_CONFIDENCE] if reading.search(joined) else []
    said += [_COMPARES_IN_CONFIDENCE] if _COMPARES.search(joined) else []
    return "\n\n".join(said) or None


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
_IN_QUOTES = re.compile(r"\"[^\"\n]*\"|'[^'\n]*'")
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
        # A `;`, `&` or `|` in quotes ends nothing: `--python "/opt/R&D/python" --package x`.
        ends = _INVOCATION_ENDS.search(_IN_QUOTES.sub(lambda one: "_" * len(one[0]), rest))
        given = _PACKAGE_GIVEN.search(rest[: ends.start()] if ends else rest)
        if given is None:
            continue
        written = next((one for one in given.groups() if one is not None), None)
        moved = bool(_CHANGES_FOLDER.search(joined[: found.start()]))
        # The project is looked for only here: the guard fires on every shell command, and
        # one that runs no package is let through before any folder is looked at.
        if written is None or not _own_package(written, payload, hooks_base._project_root(payload),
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

    from manuscript_guard.contracts.project import other_computer

    document = yaml.safe_load((root / "paper.yaml").read_text(encoding="utf-8")) or {}
    paths = document.get("paths") if isinstance(document, dict) else None
    named = paths.get("build", "build") if isinstance(paths, dict) else "build"
    if not isinstance(named, str) or not named.strip() or other_computer(named, root.resolve()):
        raise ValueError("paths.build is not a folder of the project's")
    return named


#: `references` with `--refuse` in the same invocation, which answers a proposed change.
_REFUSES = re.compile(
    _TOOL + r"references\b" + _SAME_COMMAND + r"(?<![\w-])--refuse\b", re.IGNORECASE
)
#: `review` with `--leave` in the same invocation, which leaves a finding as it is.
_LEAVES = re.compile(
    _TOOL + r"review\b" + _SAME_COMMAND + r"(?<![\w-])--leave(?![\w-])", re.IGNORECASE
)
#: `journal` with what a person says of one of its rules, in the same invocation.
_SAYS_OF_A_RULE = re.compile(
    _TOOL + r"journal\b" + _SAME_COMMAND + r"(?<![\w-])--(?:confirm|no-rule|take-out)(?![\w-])",
    re.IGNORECASE,
)
#: `journal` with `--propose`, and with the yes of it, in the same invocation.
_PROPOSES = re.compile(
    _TOOL + r"journal\b" + _SAME_COMMAND + r"(?<![\w-])--propose(?![\w-])", re.IGNORECASE
)
_WITH_A_YES = re.compile(
    _TOOL + r"journal\b" + _SAME_COMMAND + r"(?<![\w-])--(?:yes|agreed)(?![\w-])", re.IGNORECASE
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
#: `record search`, a person's word for a search they ran and what the database showed. The
#: other kinds, a value and a passage, are read from a source anyone can open.
_FILES_A_SEARCH = re.compile(
    _TOOL + r"record\b(?!\s+[\"']?(?:value|passage)\b)" + _SAME_COMMAND
    + r"(?<![\w-])search(?![\w-])", re.IGNORECASE
)  # fmt: skip


def _files_a_search(command: str) -> bool:
    """Whether this command files a `record search`. The words of an invocation that is plainly
    the tool say what it records, so that a kind in quotes is seen. The pattern reads the whole
    command too, and is set aside, as for a passage holding the word, only where both shells'
    readings are clean: an apostrophe in a comment hides what follows it from the words."""
    if "record" not in command.casefold():
        return False  # the guard reads every shell command, a long heredoc too
    readings = [_command_words(command, posix=posix) for posix in (True, False)]
    texts = []
    for words in (words for invocations, _clean in readings for words in invocations):
        tool = _tool_words(words)
        if tool is None:
            texts.append(" ".join(words))
        elif tool and tool[0].casefold() == "record" \
                and re.match(r"search(?![\w-])", _kind_recorded(tool[1:]) or ""):  # fmt: skip
            return True
    if not all(clean for _invocations, clean in readings):
        texts.append(command)
    return any(_FILES_A_SEARCH.search(text) for text in texts)


def _kind_recorded(words: list[str]) -> str | None:
    """The first of `record`'s words that is no option and no option's value. Each option but
    `--abstract-only`, which argparse takes shortened, has a value."""
    rest = iter(words)
    for word in rest:
        if not word.startswith("-"):
            return word.casefold()
        if "=" not in word and word != "--" and not "--abstract-only".startswith(word):
            next(rest, None)
    return None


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
#: The word before `confidential` where the tool runs it: its name, or a variable that may hold it.
_RUN_BY = re.compile(_TOOL + r"\Z|\$\S*\s\Z", re.IGNORECASE)
#: `confidential` in a list of Python, `[exe, "confidential", "delete", folder]`, and whether what
#: comes next is in quotes: a name there, `[exe, "confidential", verb, folder]`, is a variable.
_LISTED = re.compile(r"\\?[\"']confidential\\?[\"'](?=\s*,\s*(\\?[\"'])?)", re.IGNORECASE)
#: `confidential` at the end of more words in quotes, as a search or a message has it: a command in
#: quotes has its verb there, so what follows the quotes is none.
_QUOTED = re.compile(r"(\\?[\"'])((?:(?!\1).)*\sconfidential)\1", re.IGNORECASE | re.DOTALL)
#: A word, where output goes or input comes from, or where a command ends.
_WORD_OR_END = re.compile(
    r"(?P<flow>[\d&*]?[<>]{1,3}&?[ \t]*[^\s\[\](),;&|<>]*)|[\n;&|]|@\(|[^\s\[\](),;&|<>]+"
)
_DELETE = re.compile(r"delete(?![\w-])")
_READ = re.compile(r"read(?![\w-])")
#: A word in which a shell or Python puts another.
_FILLED_IN = re.compile(r"[^/]*(?:\$|\{|%\w|@[\w(])")
#: What stands between quotes, one that is escaped passed over.
_BETWEEN_QUOTES = re.compile(r"(?<!\\)([\"'])((?:\\.|(?!\1)[^\\\n])*)\1")
_ENDS_A_WORD = re.compile(r"[\s;&|,()\[\]<>]")
#: A command of `confidential`, or of a program in a variable.
_HOLDS_ONE = re.compile(
    r"(?:manuscript[-_]guard|mguard|\$)\S{0,99}[\s\"',\\]+confidential\b", re.IGNORECASE
)
#: More words than a command has.
_MANY = 1 << 30


def _named_in_one_word(command: str) -> str:
    """The command, each name in quotes as one word: `"Smith & Jones.docx"` ends no command. Where
    the quotes hold a command of `confidential`, each name in that one."""
    def one(found: re.Match) -> str:
        held = (_named_in_one_word(found[2]) if _HOLDS_ONE.search(found[2])
                else _ENDS_A_WORD.sub("_", found[2]))  # fmt: skip
        return f"{found[1]}{held}{found[1]}"

    return _BETWEEN_QUOTES.sub(one, command)


def _acts_on_theirs(command: str) -> str | None:
    """`_verb_of_theirs`, of the command with each name in quotes as one word, as a shell has it,
    and as it is where that finds none."""
    return _verb_of_theirs(_named_in_one_word(command)) or _verb_of_theirs(command)


def _verb_of_theirs(command: str) -> str | None:
    """`delete` or `read` where this command may run that verb of `confidential`, whatever the
    folder: one that is named in full is refused before this (`hooks_confidential`), and one in a
    variable is not seen. The first word after `confidential` that is a verb tells: `start
    reviews/delete` deletes nothing. A word that is filled in may be one where the verb stands, at
    once or after an option, and nowhere else; it is taken for `delete`, unless `read` comes after
    it. `read` too counts there alone: a message may have the word. An option may take several
    words, `--file` any number of them and another a name with spaces, so after one the verb may be
    any word that follows."""
    for between in (" ", ""):  # a line that goes on, between two words or inside one
        text = _LISTED.sub(lambda found: f" $ confidential{'' if found[1] else ' $'}",
                           re.sub(r"[\\`]\r?\n", between, command))  # fmt: skip
        text = re.sub(r",\s*", " ", re.sub("[`'\"]", "", _QUOTED.sub(r"\2 .", text)))
        if not _NAMES_TOOL.search(text):
            continue
        before, follows, within, filled = "", False, 0, False  # the verb is within so many words
        for found in _WORD_OR_END.finditer(text):
            word = found[0].replace("\\", "").casefold()
            if follows and found["flow"]:
                continue
            if word in ("\n", ";", "&", "|") or follows and word in ("start", "add", "show"):
                if filled:
                    return "delete"
                follows = False
            elif follows and _DELETE.match(word):
                return "delete"
            elif follows and within > 0 and _FILLED_IN.match(word):
                filled = True
            elif follows and within > 0 and _READ.match(word):
                return "read"
            elif word == "confidential" and _RUN_BY.search(f"{before} "):
                follows, within = True, 1
            elif follows:
                within = _MANY if within > 0 and word.startswith("-") else within - 1
            before = found[0]
        if filled:
            return "delete"
    return None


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


# The vault's shell guard is in `hooks_vault.py`; `guard_submission`, above, asks it.

def _moves_stage_back(command: str, payload: dict) -> str | None:
    """Why a `set` in this command is put to the author (`set_guard`): it moves the stage
    back, takes a guideline away or replaces the journal, says what of the data a deposit holds,
    its licence or its DOI, or the guard cannot read what it changes."""
    from manuscript_guard.set_guard import asks

    try:
        cwd: Path | None = Path(payload.get("cwd") or Path.cwd()).resolve()
    except (OSError, RuntimeError, ValueError, TypeError):
        cwd = None  # asked: the hook's own folder is not the command's
    return asks(command, cwd)


def _sends_without_asking(command: str, payload: dict) -> str | None:
    """What each `review --run --yes` in this command would send, and to whom, or None where
    the command runs none.

    `--run` sends the round's panel to the models in `review.models`, and asks the person at
    the terminal first; `--yes` is the answer given in advance. It is for a script the author
    wrote. An agent that types it answers for the author. `--dry-run` sends nothing.
    `--agreed` goes with a yes alone, and is taken for one.

    The other command that sends under the author's name, `communicate publish --post`, is
    read by `_posts`, as `deposit --publish` is by `_deposits`: it is refused, not asked.
    """
    joined = re.sub(r"[\\`]\r?\n", " ", command)  # a line continued in bash or PowerShell
    quoted = _quoted_as_text(joined)
    rounds = _rounds_sent(joined, quoted)
    return _what_is_sent(payload, rounds, plain=_is_one_review(quoted)) if rounds else None


#: What a `review` that sends would send: the manuscript's round, the design's, or one of the
#: two that the command does not tell.
_MANUSCRIPT, _DESIGN, _UNTOLD = "manuscript", "design", "untold"
#: The words that may stand in a `review` that sends and leave no doubt of its round: these
#: options, these with their value, and a word with nothing in it that a shell expands.
_REVIEW_OPTIONS = ("--design", "--run", "--yes", "--one-each", "--json", "--dry-run")
_REVIEW_VALUED = ("--agreed", "--round")
_PLAIN_WORD = re.compile(r"(?![-@])[^$`%!*?\[{}^<>]+")
#: What a shell takes from a word, `\--design`, the curly quotes PowerShell reads among them.
_TAKEN_AWAY = re.compile("[\\\\\"'\u2018-\u201f]")
_DESIGN_FLAG = re.compile(r"(?<![\w-])--design\b")
_SENDING_FLAG = re.compile(r"(?<![\w-])--(?:run|yes|agreed)\b")
#: Where a command written in the same text as a `review` begins: the tool, and a subcommand.
_NEXT_COMMAND = re.compile(_TOOL + r"(?:[A-Za-z]|[\"']review\b)", re.IGNORECASE)
_BRACKET = re.compile(r"[(){}`]")
_OPENED_BY = {")": "(", "}": "{", "`": "`"}
#: A string in quotes that no separator cuts.
_SHORT_QUOTE = re.compile(r"\"[^\"\n;&|]*\"|'[^'\n;&|]*'")
_ANY_REDIRECT = re.compile(r"(?:(?<!\S)[\d*])?(?:&>>?|>>?&?|<)\s*[^\s<>]*")


def _rounds_sent(joined: str, quoted: str) -> set[str]:
    """The rounds a command sends without asking, each `review` in it read by itself. Where the
    readings of it disagree, what they agree on is told, and that another may be sent."""
    readings = [_sent_in(text) for text in _read_as(joined, quoted)]
    most = max(readings, key=len)
    if all(reading <= most for reading in readings):
        return most
    return set.intersection(*filter(None, readings)) | {_UNTOLD}


def _read_as(joined: str, quoted: str) -> list[str]:
    """The ways a command is read. A `;`, `&` or `|` in quotes ends no command, `review
    "../R&D/paper"`, so it is read with those taken for text too (`quoted`). And a backquote
    opens a command in bash, where in PowerShell it only keeps what follows it, "`n" or
    `My` Paper`: each is read with a `$` for one before a space or a letter, and no other."""
    texts = (joined, quoted)
    kept = [re.sub(r"`[^\S\n]|`(?=\w)", "$", text).replace("`", "") for text in texts]
    return list(dict.fromkeys((*texts, *kept)))


def _sent_in(text: str) -> set[str]:
    """The rounds the `review`s of `text` send. The manuscript's is named only where no word of
    the `review` can hide a `--design`: with a variable in one, `--$KIND`, an option not known
    here, or a run or its yes in what stands in brackets or after a `#`, it is not told which."""
    rounds = set()
    for arguments, held in _reviews(text):
        words, beyond = _words_told(arguments)
        options: set[str] = set()
        plain, valued = True, False
        for word in words:
            if valued and not word.startswith("--"):
                valued = False
                continue
            name, given, _value = word.partition("=")
            valued = name in _REVIEW_VALUED and not given
            options.add(name if name in _REVIEW_VALUED else word)
            plain = plain and (name in _REVIEW_VALUED or _is_plain(word))
        named = set(_SENDING_FLAG.findall(f"{arguments}\n{held}")) | options
        if "--dry-run" in options or not _sends(named):
            continue
        if "--design" in options:
            rounds.add(_DESIGN)
        elif plain and _sends(options) and not _DESIGN_FLAG.search(f"{beyond}\n{held}"):
            rounds.add(_MANUSCRIPT)
        else:
            rounds.add(_UNTOLD)
    return rounds


def _is_plain(word: str) -> bool:
    """Whether a word of a `review` is one of its options as it is written, or cannot be one."""
    if word in _REVIEW_OPTIONS:
        return True
    given = _TAKEN_AWAY.sub("", word)  # and PowerShell gives `a,b` as two
    return bool(_PLAIN_WORD.fullmatch(word)) and not re.search("(?:^|,)-", given)


def _sends(options: set[str]) -> bool:
    """Whether a `review` with these options sends without asking."""
    return "--agreed" in options or {"--run", "--yes"} <= options


def _reviews(text: str) -> list[tuple[str, str]]:
    """What is written after each `review` of `text`, to its end: a `;`, `&`, `|` or line, the
    next command of the tool, or the close of the brackets it stands in. What stands in brackets,
    braces or backquotes there, `$(...)`, may be a command of its own: a `$` stands for it, and
    it is given apart, unless it holds a `review`, which is read by itself."""
    closes = _brackets(text)
    opened = {end: start for start, end in closes.items()}
    commands = {found.start() for found in _NEXT_COMMAND.finditer(text)}
    reviews = list(_REVIEW.finditer(text))
    begin = [found.start() for found in reviews]
    read = []
    for found in reviews:
        start = found.end()
        start += found[0][-7:-6] in ("'", '"') and text[start : start + 1] == found[0][-7]
        at, written, held, quote_ends = start, [], [], 0
        while at < len(text) and at not in commands:
            char = text[at]
            if char in ";|\n" or (char == "&" and ">" not in (text[at - 1], text[at + 1 : at + 2])):
                break
            if opened.get(at, start) < start and at >= quote_ends:
                break
            if at in closes:
                if bisect.bisect(begin, at) == bisect.bisect(begin, closes[at]):
                    held.append(text[at + 1 : closes[at]])
                written.append("$")
                at = closes[at] + 1
                continue
            if at >= quote_ends and char in "\"'" and (quote := _SHORT_QUOTE.match(text, at)):
                quote_ends = quote.end()
            written.append(char)
            at += 1
        read.append(("".join(written), "\n".join(held)))
    return read


def _brackets(text: str) -> dict[int, int]:
    """Where each bracket, brace or backquote of `text` that is closed is closed."""
    closes: dict[int, int] = {}
    held: list[tuple[int, str]] = []
    waiting = dict.fromkeys(_OPENED_BY.values(), 0)
    for found in _BRACKET.finditer(text):
        opening = _OPENED_BY.get(found[0])
        if opening and waiting[opening]:
            at, char = held.pop()
            while char != opening:  # opened within, and closed by nothing
                waiting[char] -= 1
                at, char = held.pop()
            waiting[char] -= 1
            closes[at] = found.start()
        elif opening in (None, "`"):
            held.append((found.start(), found[0]))
            waiting[found[0]] += 1
    return closes


def _words_told(arguments: str) -> tuple[list[str], str]:
    """The words of `arguments` as the shell gives them, without the files they are written to;
    and what follows them, after a `#` or a quote that closes what the `review` stands in, as in
    `bash -c "..."`, whose words are not the `review`'s. A string in quotes is one word: a space
    in it is given as a point, and a quote, or nothing at all, as a curly one."""

    def one_word(found: re.Match[str]) -> str:
        return re.sub(r"[\s#<>]", ".", re.sub("[\"']", "\u201d", found[0][1:-1])) or "\u201d"

    told = _IN_QUOTES.sub(one_word, arguments)
    end = re.search(r"[\"']|(?<!\S)#", told)
    cut = end.start() if end else len(told)
    return _ANY_REDIRECT.sub(" ", told[:cut]).split(), told[cut:]


def _is_one_review(quoted: str) -> bool:
    """Whether the command is plainly one `review`, of the project it is sent from, that reads
    the models before anything else runs: it opens the command (`_ONE_REVIEW`), nothing is
    nested in it or runs beside it, after a `|` or an `&`, and no other follows. Anything else,
    a loop, a function or a script it is written to among them, may run it once the models have
    changed. `quoted` is the command as `_quoted_as_text` has it."""
    found = _ONE_REVIEW.match(quoted)
    if found is None or re.search(r"[(`]", quoted):
        return False
    rest = quoted[found.end() :]
    beside = re.search(r"[&|]", re.sub(r"&&|\|\||>&|&>", "", rest))
    return beside is None and _REVIEW.search(rest) is None


def _quoted_as_text(command: str) -> str:
    """`command` with `_` for each `;`, `&` or `|` in quotes. Quotes that hold the `review` itself,
    as `bash -c "..."` does, are a command of their own: there, only in the quotes within."""

    def written(found: re.Match[str]) -> str:
        text = found[0]
        if _BARE_REVIEW.search(text):
            return text[0] + _quoted_as_text(text[1:-1]) + text[-1]
        return re.sub("[;&|]", "_", text)

    return _IN_QUOTES.sub(written, command)


def _what_is_sent(payload: dict, rounds: set[str], *, plain: bool) -> str:
    """The reason the author is asked, a paragraph for each of the `rounds`: the manuscript goes
    to the models the project names, in a design round the analysis plan does, or the command
    does not tell which. Unless it is `plain` that the run reads the list as it stands, the
    models are said to be those listed now."""
    models: list[str] = []
    root = hooks_base._project_root(payload)
    if root is not None:
        from manuscript_guard.contracts import ContractError, load_paths

        try:
            project, _said = load_paths(root)
            listed = (project.paper.get("review") or {}).get("models") or []
            models = [str(model) for model in listed if isinstance(model, str)]
        except (ContractError, ValueError, OSError):
            models = []
    to = ", ".join(models) if models else "the models in paper.yaml's review.models"
    if models and not plain:
        to = (f"the models in paper.yaml's review.models ({to} here and now; this command may "
              "change that first, or send from another project)")  # fmt: skip
    said = {
        _DESIGN: (
            f"`review --design --run --yes` sends the design round's panel, with the analysis "
            f"plan and the feasibility results, to {to}, without asking. Sending the plan away "
            "is the author's decision: `review --design --run --dry-run` shows which files "
            "would go to which host."
        ),
        _MANUSCRIPT: (
            f"`review --run --yes` sends the round's panel, with the manuscript's text, to {to}, "
            f"without asking. Sending the manuscript away is the author's decision: `review --run "
            f"--dry-run` shows which files would go to which host."
        ),
        _UNTOLD: (
            f"`review --run --yes` sends a round's panel to {to}, without asking, and this "
            "command does not tell which: with the manuscript's text, or in a design round with "
            "the analysis plan and the feasibility results. Sending either away is the author's "
            "decision: `review --run --dry-run`, and the same with `--design`, show which files "
            "would go to which host."
        ),
    }
    return "\n\n".join(text for name, text in said.items() if name in rounds)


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
    from manuscript_guard.contracts import ContractError
    from manuscript_guard.running import run_all

    which = root.name if named_from is None else f"{root.name}, which this command names"
    check = FULL_CHECK if named_from is None else _check_from(named_from, root)
    try:
        report, _project, _stage, _deferred = run_all(root, submission=True)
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

def _status_line(payload: dict) -> str | None:
    """Where the project stands, or why that cannot be said. None outside a project."""
    root = hooks_base._project_root(payload)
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
            said.append(hooks_confidential.within(lambda: _status_of(root)))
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
        hooks_base._LEFT_RUNNING.append(worker)
        return (
            f"manuscript-guard: the check of {root.name} did not finish in {CHECK_LIMIT:g} s, "
            f"so where it stands now is not known.{_last_said(root)} "
            "Run `manuscript-guard check`."
        )
    return said[0] if said else None


def _last_said(root: Path) -> str:
    """Where the last check that finished left the project, and when, as a sentence that
    follows another; nothing where none is kept or it cannot be read."""
    try:
        from manuscript_guard import last_check

        last = last_check.read(root)
    except Exception:  # noqa: BLE001 - a fault of the tool's own costs the sentence, and no more
        return ""
    if last is None:
        return ""
    when = last.finished.astimezone().strftime("%H:%M on %Y-%m-%d")
    return (f" The last check that finished, at {when}, had it at stage '{last.stage}': "
            f"{last.failing} failing, {last.warnings} warning(s).")  # fmt: skip


def _status_of(root: Path) -> str:
    """The status line of the project at `root`: its stage, how many findings fail and warn,
    and what `next` would put first; or which file of it cannot be used and why."""
    from manuscript_guard.contracts import ContractError
    from manuscript_guard.policy import DESCRIPTIONS
    from manuscript_guard.running import gate_run

    try:
        report, project, stage, deferred, namespace = gate_run(root, cached=True)
    except ContractError as error:
        # Silence here read as "no project", and the author met the file at submission.
        return (
            f"manuscript-guard: {root.name} cannot be checked, and no gate has run:\n"
            f"{_cannot_check(error)}\n"
            "Fix that, then run `manuscript-guard check`."
        )
    from manuscript_guard import last_check

    last_check.record(project, stage, report)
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
        hooks_base._LEFT_RUNNING.append(worker)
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
    root = hooks_base._project_root(payload)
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

    try:
        theirs = hooks_confidential.session_line(payload)
    except Exception as exc:  # noqa: BLE001 - a hook must never break the session
        _recorded(exc, "session-start: somebody else's paper")
        theirs = None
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
    # and a volume that is not mounted is waited for no longer than `hooks_vault.VAULT_LIMIT`
    # from here.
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

        answer = vault.answer(hooks_vault.VAULT_LIMIT - (time.monotonic() - began))
        if vault.thread.is_alive():
            hooks_base._LEFT_RUNNING.append(vault.thread)
        separation = _vault_line(answer)
        # Readable, it is the person's to know as well: what the agent is told to keep away
        # from is within its reach.
        shown = separation if answer == READABLE and source not in QUIET_SOURCES else None
    if source not in QUIET_SOURCES:  # the person's to know too, who chose where it starts
        shown = " ".join(part for part in (theirs, shown) if part) or None
    # Said once, so not where nobody reads it (`claude -p`): the next attended session says it.
    failed = None if source in QUIET_SOURCES or _unattended() else _hooks_failed()
    notice = " ".join(part for part in (notice, failed) if part) or None
    context = " ".join(part for part in (theirs, status, separation, notice) if part)
    if not context:
        return 0

    output: dict = {
        "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": context}
    }
    if shown or notice:
        output["systemMessage"] = " ".join(part for part in (shown, notice) if part)
    return hooks_base._emit(output)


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
    from manuscript_guard.contracts import ContractError, load_paths

    try:
        project, _said = load_paths(root)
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
    root = hooks_base._project_root(payload)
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
    root = hooks_base._project_root(payload)
    if root is None or not _turn_changed(root, payload):
        return 0
    status = _status_in_time(root)
    return hooks_base._emit({"systemMessage": status}) if status else 0


#: The hooks whose answer a model is given, whole or as the reason a call is refused: each runs
#: under the watch. The session's start does so for its status alone, since it also notes the
#: digests of the project's files, and what the stop says goes to the person.
_FOR_A_MODEL = ("guard-write", "after-edit", "guard-submission")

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
    watch = confidential.for_a_model() if event in _FOR_A_MODEL else contextlib.nullcontext()
    try:
        with watch:
            return handler(payload if payload is not None else _read_event())
    except confidential.Confidential as stopped:
        # A guard that could not look at the whole project does not know that the call may go.
        if event == "after-edit":
            return _context("PostToolUse", f"manuscript-guard: {stopped}.")
        return _deny("PreToolUse", f"manuscript-guard could not look at this call: {stopped}.")
    except Exception as exc:  # noqa: BLE001 - a hook must never break the session
        _recorded(exc, event)
        return 0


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
    if any(worker.is_alive() for worker in hooks_base._LEFT_RUNNING):
        # The answer is out, and the gates past their limit are not waited for, nor left to
        # Python's shutdown, which can stop on a thread still holding a stream.
        sys.stdout.flush()
        os._exit(code)
    return code


if __name__ == "__main__":
    sys.exit(main())
