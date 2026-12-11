"""A shell command as the hooks read it: its words, and the projects it names.

No shell is run and none is asked. `_words` splits a command as a POSIX shell or
PowerShell would have, `_without_messages` takes a commit's message out of it, and
`_named_projects` finds the project above each word that is a path. `_command_words` and
`_tool_words` find where a command runs the tool itself, in each of the ways it is run
(`_TOOL_WORD`, `_NAMES_TOOL`), and give the words after it: the guards of `set`, `checker
import`, `deposit`, `report-issue` and `communicate` in `hooks.py`, and the vault's in
`hooks_vault.py`, read a command with them.
"""

from __future__ import annotations

import bisect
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


#: A heredoc's operator, `<<EOF`, `<<-EOF`, `<< 'EOF'`, `<<"EOF"` or `<<\EOF`, and its word;
#: not bash's here-string `<<<`, whose text is on its own line.
_HEREDOC = re.compile(
    r"""(?<!<)<<(?!<)(?P<tabs>-)?[ \t]*"""
    r"""(?:'(?P<single>[^'\n]+)'|"(?P<double>[^"\n]+)"|\\?(?P<bare>[A-Za-z_][\w.-]*))"""
)
#: A PowerShell here-string's opening, `@'` or `@"` at the end of its line; it ends at a line
#: that opens with the same quote and `@`.
_HERE_STRING = re.compile(r"""@(?P<quote>['"])[ \t]*\r?$""")
#: Where a command starts on a line, and its first word: at the line's start, after `|`,
#: `;`, `&`, a bracket, a brace, a backtick or `$(`, past any `NAME=value` and PowerShell's
#: call operator `&`; the word bare or in quotes.
_COMMAND_START = re.compile(
    r"""(?:^|[|;&({`]|\$\()[ \t]*(?:[A-Za-z_]\w*=\S*[ \t]+)*(?:&[ \t]*)?"""
    r"""(?:"(?P<double>[^"\n]*)"|'(?P<single>[^'\n]*)'|(?P<bare>[^\s|;&()<>"'`]+))"""
)
#: What runs the text it reads as commands or code, by its name with no folder and no
#: `.exe`: a shell, an interpreter, a program that starts another (`sudo`, `env`, `xargs`,
#: `ssh`, `docker`), PowerShell's `Invoke-Expression`, and a database's shell, which can run
#: a command too. A heredoc or a here-string given to one of these is a script, and is read
#: as the rest of the command is (athlete-leakage-study A5; Basile, 2026-12-11).
_RUNS_WHAT_IT_READS = frozenset({
    "sh", "bash", "zsh", "dash", "ksh", "mksh", "csh", "tcsh", "fish", "ash", "busybox",
    "pwsh", "powershell", "cmd", "py", "pythonw", "node", "nodejs", "deno", "bun", "ruby",
    "irb", "perl", "php", "r", "rscript", "julia", "lua", "tclsh", "wish", "ssh", "docker",
    "podman", "kubectl", "wsl", "sudo", "doas", "su", "env", "xargs", "source", ".", "eval",
    "exec", "command", "builtin", "iex", "invoke-expression", "invoke-command",
    "start-process", "time", "nohup", "nice", "timeout", "watch", "uv", "uvx", "conda",
    "mamba", "poetry", "pipx", "npx", "pnpm", "yarn", "make", "osascript", "cscript",
    "wscript", "at", "batch", "crontab", "script", "expect", "gdb", "sqlite3", "psql",
    "mysql", "duckdb",
})  # fmt: skip
#: A name that is one of those with a version after it: `python3.12`, `pypy3`, `perl5`.
_VERSIONED = re.compile(r"(?:python|pypy|perl|ruby|php|lua|node)[\d.]*")
#: How a line goes on past a heredoc's body: the command continues on the line after it.
_GOES_ON = ("|", "&&", "||", "\\", "`")


def _runs_what_it_reads(line: str) -> bool:
    """Whether a command on this line runs what it reads: a word at a command's start that
    names a shell or an interpreter (`_RUNS_WHAT_IT_READS`)."""
    for found in _COMMAND_START.finditer(line):
        word = found["bare"] or found["double"] or found["single"] or ""
        name = re.split(r"[\\/]", word)[-1].lower()
        name = re.sub(r"\.(?:exe|cmd|bat|ps1|com)$", "", name)
        if name in _RUNS_WHAT_IT_READS or _VERSIONED.fullmatch(name):
            return True
    return False


def _ends(lines: list[str]) -> tuple[dict[str, list[int]], ...]:
    """The lines a heredoc may end at, by what they hold: as written (a line's `\\r` aside),
    and with its leading tabs taken off, for `<<-`; and the lines a here-string may end at,
    by its quote. Each list in the order of the lines, so that the first after a line is
    found by halving, and a command of many bodies is read in a time its length sets."""
    exact: dict[str, list[int]] = {}
    untabbed: dict[str, list[int]] = {}
    closing: dict[str, list[int]] = {}
    for at, line in enumerate(lines):
        line = line.rstrip("\r")
        exact.setdefault(line, []).append(at)
        untabbed.setdefault(line.lstrip("\t"), []).append(at)
        if line[:2] in ("'@", '"@'):
            closing.setdefault(line[0], []).append(at)
    return exact, untabbed, closing


def _first_after(found: dict[str, list[int]], key: str, after: int) -> int | None:
    """The first line after `after` that `found` lists under `key`, if any."""
    places = found.get(key, [])
    at = bisect.bisect_right(places, after)
    return places[at] if at < len(places) else None


def _around(lines: list[str], opening: int, end: int) -> list[str]:
    """The lines a command that reads the bodies opened on line `opening` may stand on: that
    line, the line that ends the last of them (a here-string's `'@ | pwsh`), and the line
    after it where the opening line goes on past the bodies (`cat <<EOF |`)."""
    around = [lines[opening], lines[end]]
    if lines[opening].rstrip().endswith(_GOES_ON) and end + 1 < len(lines):
        around.append(lines[end + 1])
    return around


def _without_bodies(command: str) -> str:
    """The command with the body of each heredoc and PowerShell here-string blanked, where
    what reads it runs no code: a file written with `cat > notes.md <<'EOF'`, a message, a
    pull request's body. That text is data, and a sentence in it that names `--submission`
    or a submission is not a submission (athlete-leakage-study A5).

    Kept, and read as the rest of the command is, where a command on the line that opens it,
    or on the line after it where the line goes on past the body (`|`, `&&`, `\\`), or on a
    here-string's closing line, runs what it reads: `bash <<'EOF'`, `cat <<EOF | sh`,
    `Invoke-Expression @'`, `'@ | pwsh -Command -`. A body with no line that ends it is left
    as it is. Blanked to its own length, its line ends kept, as a message is
    (`_without_messages`). Read once, from the top: a heredoc inside a body is the body's.
    """
    if "<<" not in command and "@'" not in command and '@"' not in command:
        return command
    lines = command.split("\n")
    exact, untabbed, closing = _ends(lines)
    blank: list[tuple[int, int]] = []  # first and last line of each body to blank
    at = 0
    while at < len(lines):
        line = lines[at]
        bodies: list[tuple[int, int, int]] = []  # first, last, end line
        start = at + 1
        for found in _HEREDOC.finditer(line):
            word = found["single"] or found["double"] or found["bare"]
            end = _first_after(untabbed if found["tabs"] else exact, word, start - 1)
            if end is None:
                break
            bodies.append((start, end - 1, end))
            start = end + 1
        opened = _HERE_STRING.search(line)
        if not bodies and opened:
            close = _first_after(closing, opened["quote"], at)
            if close is not None:
                bodies.append((at + 1, close - 1, close))
        if not bodies:
            at += 1
            continue
        last = bodies[-1][2]
        if not any(_runs_what_it_reads(one) for one in _around(lines, at, last)):
            blank += [(first, final) for first, final, _end in bodies if first <= final]
        at = last + 1
    for first, final in blank:
        for n in range(first, final + 1):
            lines[n] = _NOT_A_LINE_END.sub(" ", lines[n])
    return "\n".join(lines)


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
