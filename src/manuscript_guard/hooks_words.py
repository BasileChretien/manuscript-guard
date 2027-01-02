"""A shell command as the hooks read it: its words, and the projects it names.

No shell is run and none is asked. `_words` splits a command as a POSIX shell or
PowerShell would have, `_without_messages` takes a commit's message out of it, and
`_named_projects` finds the project above each word that is a path. `_command_words` and
`_tool_words` find where a command runs the tool itself, in each of the ways it is run
(`_TOOL_WORD`, `_NAMES_TOOL`), and give the words after it: the guards of `set`, `checker
import`, `deposit`, `report-issue` and `communicate` in `hooks.py`, and the vault's in
`hooks_vault.py`, read a command with them. `_without_bodies` takes out the body of a heredoc
or a here-string where the whole command is one of a few exact forms.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from manuscript_guard.hooks_base import _MODULES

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
#
# And only a value that starts on the option's line, in which nothing is expanded and that
# ends where every shell ends it. In double quotes no `$` and no backtick, which bash and
# PowerShell expand and run; in either quotes none of the curly quotes PowerShell also reads
# as quotes, which end the value there. A heredoc's word in quotes, so that its body is not
# expanded, and no `<<-`; the first line that is its word ends it, `)"` on the next. A word
# after a backslash, which bash does not expand either, and a line before the end that only
# looks as if it might, the word after white space or with more after it, which bash keeps as
# text, leave the command read whole. A value on the line after the option is a command of its
# own. `main` blanked them all, and a submission went through in each but the last two
# (found in #1054's review).
_MESSAGE_OPTION = r"(?<![\w-])(?:-[A-Za-z]*m|--message)[ \t]*=?[ \t]*"
_MESSAGE_HEREDOC = (
    r""""\$\(cat[ \t]*<<[ \t]*(?P<q>['"])(?P<end>\w+)(?P=q)[ \t]*\n"""
    r"""(?:(?![ \t]*(?P=end))[^\n]*\n)*(?P=end)\n[ \t]*\)\""""
)
_MESSAGE_QUOTED = r""""[^"$`\u201c-\u201e]*"|'[^'\u2018-\u201b]*'"""
_MESSAGE = re.compile(rf"{_MESSAGE_OPTION}(?P<said>{_MESSAGE_HEREDOC}|{_MESSAGE_QUOTED})")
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


# The body of a heredoc or a here-string is text, and blanked as a message is, only where the
# whole command is one of a few exact forms: a body given to git or gh as a message or as the
# text of a pull request or an issue, with nothing else in the command (athlete-leakage-study
# A5; Basile, 2026-12-12, "Exact forms only"). Every other command is read whole, its bodies
# too, as `main` reads it. A reader of what a command goes on to do with a body did not
# settle: four rounds of review found 1, 6, 5 and 3 ways round it. Nor did a rule for the
# files a body may be written to: rounds 9 and 10 each found files that a later program runs
# among those it took for notes, and the forms that wrote a file went (Basile, 2026-12-13).
#
# A form is read on the command as it was given, line by line, nothing joined, and only the
# forms of the shell the command was sent to count: PowerShell's for the PowerShell tool, a
# POSIX shell's for every other. Each word on a form's lines is plain: letters, digits and
# `_./:=+-` (and `\` in PowerShell, where it escapes nothing), or a string in quotes with
# nothing a shell expands in it and none of the curly quotes PowerShell also reads as quotes.
_POSIX_BARE = r"[A-Za-z0-9_./:=+-]+"
_POWERSHELL_BARE = r"[A-Za-z0-9_./:=+\\-]+"
_QUOTED = r"'[^'\n\u2018-\u201b]*'" + "|" + r'"[^"$`\\!\n\u201c-\u201e]*"'
_POSIX_WORD = re.compile(rf"{_POSIX_BARE}|{_QUOTED}")
_GAP = re.compile(r"[ \t]+")
#: The commands a form gives a body to: git's that record a message, and gh's that send the
#: text of a pull request or an issue.
_GIVEN_TO = re.compile(
    r"(?:(?P<git>git)[ \t]+(?:commit|tag|notes[ \t]+add)"
    r"|gh[ \t]+(?:pr[ \t]+(?:create|edit|comment|review)|issue[ \t]+(?:create|edit|comment)))"
    r"(?![^ \t])"
)
#: The options under which each reads its text from its input, `-`, and those whose value is
#: the text.
_FROM_INPUT = {"git": (("-F", "-"), ("--file", "-"), ("--file=-",)),
               "gh": (("-F", "-"), ("--body-file", "-"), ("--body-file=-",))}  # fmt: skip
_AS_VALUE = {"git": frozenset({"-m", "--message"}),
             "gh": frozenset({"-b", "--body", "-t", "--title"})}  # fmt: skip
#: A heredoc's operator ending its line, its word in quotes so that nothing in the body is
#: expanded: `<<'EOF'`, `<< "EOF"`.
_HEREDOC_TAIL = re.compile(r"""<<[ \t]*(?P<q>['"])(?P<end>[A-Za-z_][A-Za-z0-9_]*)(?P=q)[ \t]*""")
#: The substitution a POSIX form gives a body through, at the end of its opening line.
_SUBSTITUTED = '"$(cat'
#: PowerShell's form: a single-quoted here-string kept in a variable, `$s = @'`; and the
#: quotes PowerShell reads as a single one.
_KEPT = re.compile(r"\$(?P<name>[A-Za-z_][A-Za-z0-9_]*)[ \t]*=[ \t]*@'[ \t]*")
_POWERSHELL_QUOTES = "'\u2018\u2019\u201a\u201b"


def _plain_words(text: str, word: re.Pattern[str]) -> list[str] | None:
    """The words of `text`, each after white space, where every one is one `word`; None where
    one is not. Read once, from the left."""
    words: list[str] = []
    at = 0
    while at < len(text):
        gap = _GAP.match(text, at)
        if gap is None:
            return None
        at = gap.end()
        found = word.match(text, at) if at < len(text) else None
        if found is None:
            return None if at < len(text) else words
        words.append(found.group())
        at = found.end()
    return words


def _call(text: str, word: re.Pattern[str]) -> tuple[str, list[str]] | None:
    """The program of `_GIVEN_TO` that `text` calls, `git` or `gh`, and its words after the
    command's name; None where it calls another or a word is not one `word`."""
    found = _GIVEN_TO.match(text)
    if found is None:
        return None
    words = _plain_words(text[found.end() :], word)
    return None if words is None else ("git" if found["git"] else "gh", words)


def _reads_input(program: str, words: list[str]) -> bool:
    """Whether the words give the program its text from its input, `-F -` and the like."""
    return any(tuple(words[at : at + len(option)]) == option
               for option in _FROM_INPUT[program] for at in range(len(words)))  # fmt: skip


def _heredoc_end(lines: list[str], first: int, end: str) -> int | None:
    """The line that ends a heredoc's body begun at `first`: the first that is its word and
    nothing else. None where none is, or where a line before it only looks as if it might,
    the word after white space or with more after it, which shells and `$(` read apart."""
    for at in range(first, len(lines)):
        if lines[at] == end:
            return at
        if lines[at].lstrip().startswith(end):
            return None
    return None


def _here_string_end(lines: list[str], first: int) -> int | None:
    """The line that ends a here-string's body begun at `first`, which starts with `'@`; None
    where none does, or where a line before it only looks as if it might: `'@` after white
    space, or after a curly quote, which PowerShell also reads as a quote."""
    for at in range(first, len(lines)):
        stripped = lines[at].lstrip()
        if len(stripped) > 1 and stripped[0] in _POWERSHELL_QUOTES and stripped[1] == "@":
            return at if lines[at].startswith("'@") else None
    return None


def _posix_opening(line: str) -> tuple[tuple[str, ...], str] | None:
    """What must follow the body of a POSIX form opened by `line`, and its heredoc's word:
    nothing for a body read from the input, `)"` for a substitution given as an option's
    value; None where the line opens no form."""
    at = line.rfind("<<")
    opener = _HEREDOC_TAIL.fullmatch(line, at) if at >= 0 else None
    if opener is None:
        return None
    before = line[:at].rstrip(" \t")
    if before.endswith(_SUBSTITUTED):
        head = before[: -len(_SUBSTITUTED)]
        if head.endswith("="):
            head = head[:-1]
        elif head[-1:] in (" ", "\t"):
            head = head.rstrip(" \t")
        else:
            return None
        called = _call(head, _POSIX_WORD)
        if called is None or not called[1] or called[1][-1] not in _AS_VALUE[called[0]]:
            return None
        return (')"',), opener["end"]
    called = _call(before, _POSIX_WORD)
    return ((), opener["end"]) if called and _reads_input(*called) else None


def _posix_form(lines: list[str]) -> tuple[int, int] | None:
    """The first line of the body and the line that ends it, where the lines are one of the
    POSIX forms and nothing else; None where they are not."""
    opening = _posix_opening(lines[0])
    if opening is None:
        return None
    after, end = opening
    last = _heredoc_end(lines, 1, end)
    if last is None or [line.rstrip(" \t") for line in lines[last + 1 :]] != list(after):
        return None
    return 1, last


def _gives(line: str, name: str) -> bool:
    """Whether `line` calls a program of `_GIVEN_TO` and gives it the variable `name` once, as
    the value of an option whose value is the text, every other word plain."""
    reference = rf'(?:-[A-Za-z-]+=)?(?:"\${name}"|\${name})(?![A-Za-z0-9_])'
    called = _call(line, re.compile(rf"{reference}|{_POWERSHELL_BARE}|{_QUOTED}"))
    if called is None:
        return False
    program, words = called
    given = [at for at, word in enumerate(words) if f"${name}" in word]
    if len(given) != 1:
        return False
    word = words[given[0]]
    option = word.partition("=")[0] if word.startswith("-") else (
        words[given[0] - 1] if given[0] else "")  # fmt: skip
    return option in _AS_VALUE[program]


def _powershell_form(lines: list[str]) -> tuple[int, int] | None:
    """The first line of the body and the line that ends it, where the lines are PowerShell's
    form and nothing else; None where they are not."""
    kept = _KEPT.fullmatch(lines[0])
    if kept is None:
        return None
    last = _here_string_end(lines, 1)
    if last is None:
        return None
    if lines[last].rstrip(" \t") != "'@" or last != len(lines) - 2:
        return None
    return (1, last) if _gives(lines[-1], kept["name"]) else None


def _without_bodies(command: str, said: str | None = None, tool: str = "Bash") -> str:
    """The command with the body of its heredoc or here-string blanked, where the command as
    it was given (`said`, which `command` is with its messages blanked) is one of the forms
    of the shell `tool` runs; otherwise the command as it is.

    Blanked to its own length, its line ends kept, as a message is, so that what stands round
    it is read where it stood. Lines of nothing but white space after the form say nothing
    and are let be; a carriage return anywhere and no form is read.
    """
    given = command if said is None else said
    if "\r" in given or len(given) != len(command):
        return command
    lines = given.split("\n")
    while len(lines) > 2 and not lines[-1].strip(" \t"):
        lines.pop()
    if len(lines) < 2:
        return command
    body = (_powershell_form if tool == "PowerShell" else _posix_form)(lines)
    if body is None:
        return command
    first, end = body
    blanked = command.split("\n")
    for at in range(first, end):
        blanked[at] = _NOT_A_LINE_END.sub(" ", blanked[at])
    return "\n".join(blanked)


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

    The folder itself and the ones above it are left out: `hooks_base._project_root` looked there.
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


#: The command's own name, as a word: under either name, with `.exe`, by a path, or as the
#: module `python -m` runs.
_TOOL_WORD = re.compile(
    r"(?:.*[\\/])?(?:manuscript-guard|mguard)(?:\.exe)?|manuscript_guard\.cli", re.IGNORECASE
)


#: The three words a command must hold, anywhere and inside quotes too, to be put to the
#: person as an import: the tool's name, `checker` and `import`.
_NAMES_TOOL = re.compile(r"manuscript[-_]guard|mguard", re.IGNORECASE)


#: Quotation marks PowerShell reads as quotes and a POSIX shell as letters: a command holding one
#: is read two ways, and so not cleanly.
_TYPOGRAPHIC_QUOTES = "".join(chr(c) for c in (0x2018, 0x2019, 0x201A, 0x201B, 0x201C, 0x201D,
                                               0x201E))  # fmt: skip


#: What runs a command of its own: substitution, process substitution, a subshell, a block.
_RUNS_ITS_OWN = ("$(", "<(", ">(", "`")


#: What is no word of a command, by the shell's escape, a backslash or PowerShell's backtick. Text
#: in quotes and an escaped character are read past; then a comment; then where output goes or
#: input comes from, with its file. A `#` opens a comment only where a word would begin: not in
#: `a#b`, in an address, in `$#` or after an escape. `<# … #>` is PowerShell's. `<(` and `>(` run a
#: command, and are left.
_NO_WORDS = {
    posix: re.compile(
        rf"""(?P<kept>'[^']*'|"(?:{escape}.|[^"{escape}])*"|{escape}.)"""
        r"|<#(?:[^#]|#(?!>))*(?:#>)?|(?<![^\s;&|()])#[^\r\n]*"
        r"|(?:(?<![^\s;&|()])[\d*]+|&)?[<>]+(?!\()&?[ \t]*"
        r"""(?:'[^']*'|"[^"]*"|[^\s;&|()<>"'])*""", re.DOTALL)
    for posix, escape in ((True, r"\\"), (False, "`"))
}  # fmt: skip

Readings = list[tuple[list[list[str]], bool]]


def _joined(command: str) -> list[str]:
    """The command with each line that bash or PowerShell continues joined to the next, read both
    ways: the break as a space, and as nothing, which is how a shell reads one inside a word
    (`--sta\\` then `ge`). A lone carriage return ends a line, and so an invocation, as a line feed
    does."""
    return [re.sub(r"\r(?!\n)", "\n", re.sub(r"[\\`]\r?\n", between, command))
            for between in (" ", "")]  # fmt: skip


def _readings(command: str) -> tuple[Readings, Readings]:
    """What each shell makes of the command: as it is written, and as `_bare_reading` has it. A
    guard takes the stricter of its two answers, so that the second can show what the first hides,
    and takes back nothing the first says."""
    return [_command_words(text, posix=posix) for posix in _NO_WORDS
            for text in dict.fromkeys(_joined(command))], _bare_reading(command)  # fmt: skip


def _bare_reading(command: str) -> Readings:
    """What each shell makes of the command without its comments and its redirections. An
    apostrophe in each of two comments makes one quoted word of all that stands between them, and
    `deposit>out.txt` is no subcommand."""
    texts = {posix: no_words.sub(lambda found: found["kept"] or " ", command)
             for posix, no_words in _NO_WORDS.items()}  # fmt: skip
    return [_command_words(text, posix=posix) for posix, without in texts.items()
            for text in dict.fromkeys(_joined(without))]  # fmt: skip


def _stricter(command: str, judge) -> tuple[str | None, str | None]:
    """Why the command is refused, and why it is put to the person, by either of its readings."""
    said = [judge(readings) for readings in _readings(command)]
    return (next((refused for refused, _ in said if refused), None),
            next((asked for _, asked in said if asked), None))  # fmt: skip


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


#: `NAME=value` before a command, which a POSIX shell sets for it alone.
_ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=.*", re.DOTALL)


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
