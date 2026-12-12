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
#: `;`, `&`, a bracket, a brace, a backtick or `$(`, past a shell's keywords (`then bash`,
#: `do bash`), any `NAME=value` and PowerShell's call operator `&`; the word bare or in
#: quotes.
_COMMAND_START = re.compile(
    r"""(?:^|[|;&({`]|\$\()[ \t]*(?:(?:if|then|else|elif|do|while|until|!)[ \t]+)*"""
    r"""(?:[A-Za-z_]\w*=\S*[ \t]+)*(?:&[ \t]*)?"""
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
#: Where a body is written to a file: after `>` or `>>` (not `2>`, nor `>&2`), and as what
#: a program that writes what it reads is given (`tee`, PowerShell's `Out-File`,
#: `Set-Content`, `Add-Content`), up to a redirection or the end of its command.
_WRITTEN_TO = re.compile(
    r"""(?<![<>&\d])>>?\|?[ \t]*(?P<word>"[^"\n]*"|'[^'\n]*'|[^\s|;&()<>"'`]+)"""
)
_WRITER = re.compile(
    r"""(?i)(?:^|(?<=[\s|;&({]))(?:tee-object|tee|out-file|set-content|add-content)(?=[\s|;&)]|$)"""
    r"""(?P<rest>[^|;&<>\n]*)"""
)
#: Where a body is kept in a variable: `$s = @'`, `s=$(cat <<EOF`, `read -r s <<EOF`.
_KEPT_IN = re.compile(
    r"""(?:^|(?<=[\s;&|({]))\$?(?:\w+:)?\{?(?P<name>[A-Za-z_]\w*)\}?[ \t]*=(?!=)"""
)
_READ_INTO = re.compile(r"""(?:^|(?<=[\s;&|({]))read(?P<rest>(?:[ \t]+[^\s|;&<>]+)*)""")
#: A word of a line, bare or in quotes; a variable a line reads, `$s` or `${s}`.
_WORD = re.compile(r"""[^\s|;&()<>"'`]+|"[^"\n]*"|'[^'\n]*'""")
_VARIABLE = re.compile(r"\$\{?([A-Za-z_]\w*)")
_IDENTIFIER = re.compile(r"[A-Za-z_]\w*")
#: .NET's methods that write a file from a value, `[IO.File]::WriteAllText("run.ps1", $s)`:
#: the file is their first argument (round 4 of #1054), and a here-string given to one is
#: written to it (round 5).
_WRITES_ALL = re.compile(
    r"""(?i)::(?:writealltext|writealllines|appendalltext)[ \t]*\([ \t]*"""
    r"""(?P<word>"[^"\n]*"|'[^'\n]*'|[^\s,)]+)"""
)
#: The same call whole, its file and a value with no bracket in it, read as the
#: `Set-Content -Path <file> -Value <value>` it is, so that a variable written to a file by
#: it is a known use (`_not_data`).
_DOTNET_WRITE = re.compile(
    r"""(?i)\[(?:system\.)?io\.file\]::(?:writealltext|writealllines|appendalltext)"""
    r"""\([ \t]*(?P<file>'[^'\n]*'|"[^"$`\n]*"|[^\s,()'"$`]+)[ \t]*,[ \t]*"""
    r"""(?P<value>"[^"`\n]*"|[^\s,()'"`{}\[\];|&]+)[ \t]*\)"""
)
#: The files a program reads its steps from when it is given none, by the name it looks for,
#: in small letters: `make submit` runs the Makefile a body was written to (round 2 of
#: #1054), and `git commit` the hook written to `.git/hooks/pre-commit` (round 5).
_READS_BY_NAME = {
    "make": ("makefile", "gnumakefile"), "gmake": ("makefile", "gnumakefile"),
    "just": ("justfile", ".justfile"), "rake": ("rakefile", "rakefile.rb"),
    "ninja": ("build.ninja",), "snakemake": ("snakefile",), "nox": ("noxfile.py",),
    "tox": ("tox.ini",), "npm": ("package.json",), "pnpm": ("package.json",),
    "yarn": ("package.json",),
    "git": ("pre-commit", "prepare-commit-msg", "commit-msg", "post-commit", "pre-push",
            "pre-rebase", "post-checkout", "post-merge", "pre-merge-commit",
            "pre-applypatch", "applypatch-msg", "post-rewrite", "reference-transaction"),
}  # fmt: skip
#: A here-string or a heredoc kept in a variable is data only where the command uses the
#: variable in a way known to be data, and every other use keeps its body (round 5 of
#: #1054; Basile, 2026-12-12, "Data only in known uses"): given as an option's value to a
#: program that runs nothing, printed, or written to a file that nothing in the command
#: runs. A token of a line, for reading those uses: a word, bare, in quotes or both run
#: together (`--body="$s"`, `${s}`); a redirection, out (`>`, `2>>`, `>&2`) or in; what
#: ends a command (`;`, `&&`, `||`) or a part of a pipeline (`|`); and any other character,
#: a bracket, a brace, a backtick, a lone `&`, a quote that nothing closes, which makes the
#: line one whose uses are not read.
_TOKEN = re.compile(
    r"""(?P<out>\d*>>?\|?(?P<dup>&\d*-?)?)|(?P<in>\d*<+)"""
    r"""|(?P<word>(?:\$\{[^{}\s]*\}|"[^"\n]*"|'[^'\n]*'|[^\s|;&()<>{}\[\]`"'])+)"""
    r"""|(?P<cut>&&|\|\||;)|(?P<pipe>\|)|(?P<other>\S)"""
)
#: Where a line names a variable by `$` or by PowerShell's `@`: `$s`, `${s}`, `@s`, and,
#: under a scope or a drive, both names, `$script:s`, `${env:s}`; in small letters.
_REFERENCED = re.compile(r"[$@]\{?(\w+)(?::(\w+))?")
#: A variable standing alone, `$s` or `${s}`; an option's name, `-m`, `--body`, `-Body`.
_REFERENCE = re.compile(r"\$\{?\w+\}?")
_OPTION = re.compile(r"-{1,2}[A-Za-z][\w.-]*")
#: What prints its words: data, unless a pipe takes what it prints on to another program.
_PRINTERS = frozenset({"echo", "printf", "write-output", "write-host", "write",
                       "write-information"})  # fmt: skip
#: What writes what it reads to the files it is given; PowerShell's `Tee-Object` may be
#: given a variable instead (`-Variable`), and is then no writer.
_WRITERS = frozenset({"tee", "tee-object", "out-file", "set-content", "add-content"})
#: What gives a variable's value to another variable, an alias or a function, where it may be
#: run under that name: `Set-Variable -Name t -Value $s`, `New-Item function:go -Value $s`,
#: `declare -n t=s`, `export s`. An option's value given to one of these is no known use.
_SETTERS = frozenset({
    "set-variable", "sv", "set", "new-variable", "nv", "set-item", "si", "new-item", "ni",
    "set-alias", "sal", "new-alias", "nal", "add-member", "declare", "typeset", "local",
    "export", "readonly", "let", "alias", "read", "mapfile", "readarray", "trap",
})  # fmt: skip
#: What takes a variable by its name, `Get-Variable s`, `export s`: there a word that is a
#: variable's name alone names it.
_TAKES_NAMES = _SETTERS | {
    "get-variable", "gv", "clear-variable", "clv", "remove-variable", "rv", "unset",
    "printenv",
}  # fmt: skip
#: An option whose value a program runs, by a piece of its name: `find -exec`, `git rebase
#: --exec`, `git filter-branch --tree-filter`, `tar --to-command`, `rsync -e`, `git -c`;
#: and the one-letter options `-c`, `-e`, `-x` and `-i`. A variable given to one is no
#: known use.
_RUNS_ITS_VALUE = frozenset({
    "exec", "execdir", "ok", "okdir", "command", "cmd", "eval", "script", "scriptblock",
    "filterscript", "encodedcommand", "shell", "run", "hook", "hooks", "editor", "pager",
    "program", "action", "rsh", "config", "proxy", "process", "begin", "end", "filter",
    "expression", "interpreter", "initializationscript",
})  # fmt: skip
#: A PowerShell drive other than a disk's, `function:`, `variable:`, `env:`, `alias:`:
#: a value written there becomes a function or a variable, and is no file.
_DRIVE = re.compile(r"""["']?[A-Za-z]\w+:""")


def _first_words(line: str) -> list[str]:
    """The first word of each command on a line (`_COMMAND_START`), its quotes taken off."""
    return [
        found["bare"] or found["double"] or found["single"] or ""
        for found in _COMMAND_START.finditer(line)
    ]


def _program(word: str) -> str:
    """A command's first word as the program it names: no folder, no `.exe`, small letters."""
    name = re.split(r"[\\/]", word)[-1].lower()
    return re.sub(r"\.(?:exe|cmd|bat|ps1|com)$", "", name)


def _runs_what_it_reads(line: str) -> bool:
    """Whether a command on this line runs what it reads: a word at a command's start that
    names a shell or an interpreter (`_RUNS_WHAT_IT_READS`)."""
    for word in _first_words(line):
        name = _program(word)
        if name in _RUNS_WHAT_IT_READS or _VERSIONED.fullmatch(name):
            return True
    return False


def _name(word: str) -> str:
    """What a word names a file or a variable by, in small letters: a variable as `$` and
    its name (`$s`, `"${s}"`), a path by its last part (`./run.sh`, `"$HOME/run.sh"`)."""
    word = word.strip("\"'")
    variable = re.fullmatch(r"\$\{?([A-Za-z_]\w*)\}?", word)
    if variable:
        return "$" + variable[1].lower()
    return re.split(r"[\\/]", word)[-1].lower()


def _kept_in(lines: list[str]) -> set[str]:
    """The files a body opened or closed on these lines is written to, by their `_name`:
    after `>`, as what `tee`, `Out-File`, `Set-Content` or `Add-Content` is given, and as
    the file of .NET's `WriteAllText` (round 5 of #1054)."""
    names: set[str] = set()
    for line in lines:
        names.update(_name(found["word"]) for found in _WRITTEN_TO.finditer(line))
        names.update(_name(found["word"]) for found in _WRITES_ALL.finditer(line))
        for found in _WRITER.finditer(line):
            words = _WORD.findall(found["rest"])
            names.update(_name(word) for word in words if not word.startswith("-"))
    names.discard("")
    return names


def _variables_kept(lines: list[str]) -> dict[str, bool]:
    """The variables a body opened on these lines is kept in, in small letters, and whether a
    POSIX shell keeps it (`s=$(cat <<EOF`, `read -r s <<EOF`), which runs the variable where
    it stands first, or PowerShell (`$s = @'`), which writes it out."""
    kept: dict[str, bool] = {}
    for line in lines:
        for found in _KEPT_IN.finditer(line):
            kept[found["name"].lower()] = not found.group().startswith("$")
        for found in _READ_INTO.finditer(line):
            words = _WORD.findall(found["rest"])
            kept.update(dict.fromkeys(
                (word.lower() for word in words if _IDENTIFIER.fullmatch(word)), True))  # fmt: skip
    return kept


def _line_words(line: str) -> list[str]:
    """The words of a line (`_WORD`), and the words inside each quoted one: a file named in
    a quoted command, `bash -c "./run.sh --x"`, `eval "$(cat run.sh)"` (round 2 of #1054)."""
    words = _WORD.findall(line)
    return words + [one for word in words if word[:1] in "\"'" for one in _WORD.findall(word[1:-1])]


def _as_set_content(line: str) -> str:
    """The line with each call of .NET's `WriteAllText` that `_DOTNET_WRITE` reads written as
    the `Set-Content` it is, so that its file is not read as a command after its bracket."""
    return _DOTNET_WRITE.sub(r"Set-Content -Path \g<file> -Value \g<value>", line)


def _runs_in(line: str) -> set[str]:
    """The files a line runs, by their `_name`: each run as a command itself (`./run.sh`,
    `"$f"`), the files a program reads by the name it looks for (`make` and the Makefile, `git`
    and its hooks, `_READS_BY_NAME`), and, where a shell or an interpreter starts a command on
    the line, every one the line names, inside quotes too (`bash run.sh`, `. run.sh`, `bash -c
    "./run.sh"`)."""
    runs: set[str] = set()
    line = _as_set_content(line)
    for word in _first_words(line):
        runs.add(_name(word))
        runs.update(_READS_BY_NAME.get(_program(word), ()))
    if _runs_what_it_reads(line):
        runs.update(_name(word) for word in _line_words(line))
        runs.update("$" + name.lower() for name in _VARIABLE.findall(line))
    return runs


#: A line read into its pipelines, each a list of its parts, each part its words and the
#: files its output is sent to (`>`); the words it reads from (`<`, `<<<`); and whether
#: anything else stands on it (`_TOKEN`).
Pieces = tuple[list[list[tuple[list[str], list[str]]]], list[str], bool]


def _pieces(line: str) -> Pieces:
    """The pipelines of a line, each a list of parts, each part its words and the files a `>`
    sends its output to; the words a `<` or a `<<<` reads; and whether the line holds what
    makes its uses unread: a bracket, a brace, a backtick, a lone `&`, a quote nothing
    closes, or a word that runs a command inside it (`"$(...)"`)."""
    pipelines: list[list[tuple[list[str], list[str]]]] = [[([], [])]]
    read: list[str] = []
    loose, sent = False, None
    for found in _TOKEN.finditer(line):
        words, targets = pipelines[-1][-1]
        if found["word"] is not None:
            word = found["word"]
            loose = loose or "$(" in word or "`" in word
            (words if sent is None else targets if sent else read).append(word)
            sent = None
        elif found["out"] is not None:
            sent = not found["dup"] or None
        elif found["in"] is not None:
            sent = False
        elif found["cut"] is not None:
            pipelines.append([([], [])])
        elif found["pipe"] is not None:
            pipelines[-1].append(([], []))
        else:
            loose = True
    return [[part for part in parts if part[0] or part[1]] for parts in pipelines], read, loose


def _named_by(word: str, bare: bool = False) -> set[str]:
    """The variables a word may name, in small letters: by `$` or `@`, `"$s"`, `${env:s}` (both
    names); by its name after a drive or an `=`, `variable:s`, `t=s`, as `declare -n t=s` and
    `ref=s` before `${!ref}` name it; by its name in quotes, `'s'`; and, where `bare`, by its
    name alone, as `Get-Variable s` and `export s` do (`_TAKES_NAMES`)."""
    named = {name.lower() for found in _REFERENCED.finditer(word) for name in found.groups("")}
    plain = word.replace('"', "").replace("'", "").lower()
    named.update(plain.rsplit(mark, 1)[-1] for mark in "=:" if mark in plain)
    if bare or word[:1] in "\"'":
        named.add(plain)
    return named - {""}


def _takes_names(words: list[str]) -> bool:
    """Whether a part of a line is given to a program that takes a variable by its name."""
    return bool(words) and _program(words[0].strip("\"'")) in _TAKES_NAMES


def _named_in(line: str) -> set[str]:
    """The variables a line may name anywhere (`_named_by`), by their names alone too where a
    program on it takes a variable by its name."""
    words = _WORD.findall(line)
    bare = any(_program(word.strip("\"'")) in _TAKES_NAMES for word in words)
    named = {name.lower() for found in _REFERENCED.finditer(line) for name in found.groups("")}
    return named.union(*(_named_by(word, bare) for word in words)) - {""}


def _runs_its_value(option: str) -> bool:
    """Whether a program may run what an option is given (`_RUNS_ITS_VALUE`)."""
    called = option.lstrip("-").lower()
    if len(called) == 1:
        return called in "cexi"
    return called in _RUNS_ITS_VALUE or bool(set(re.split(r"[-_.]", called)) & _RUNS_ITS_VALUE)


def _option_value(before: str, word: str) -> bool:
    """Whether a word is an option's value: after an option, `--body $s`, `-m "$s"`, or after
    its `=` or `:`, `--body="$s"`, `-Value:$s`; never one whose value a program runs
    (`_runs_its_value`)."""
    if word.startswith("-"):
        option = re.split(r"[=:]", word, maxsplit=1)[0]
        joined = len(option) < len(word)
        return joined and bool(_OPTION.fullmatch(option)) and not _runs_its_value(option)
    return bool(_OPTION.fullmatch(before)) and not _runs_its_value(before)


def _part_not_data(words: list[str], used: set[str], kept: dict[str, bool]) -> set[str]:
    """The variables of `used`, which a part of a pipeline names, that it does not use as
    data. Data: printed by a program that prints (`_PRINTERS`), not `printf -v`; given as an
    option's value to a program that is no variable, sets none (`_SETTERS`) and runs nothing;
    or, in PowerShell, the variable alone, which writes it out (`$note | Set-Content
    notes.md`), where a POSIX shell runs it (`kept`, by name, whether a POSIX shell keeps
    it)."""
    first = words[0]
    if _named_by(first, _takes_names(words)) & used:
        alone = len(words) == 1 and _REFERENCE.fullmatch(first)
        return {name for name in used if kept[name]} if alone else used
    program = _program(first.strip("\"'"))
    if any(mark in first for mark in "$@=") or program in _SETTERS:
        return used
    if program in _PRINTERS:
        return used if program == "printf" and "-v" in words else set()
    not_data: set[str] = set()
    for at in range(1, len(words)):
        named = _named_by(words[at], program in _TAKES_NAMES) & used
        if named and not _option_value(words[at - 1], words[at]):
            not_data |= named
    return not_data


def _writes_to(words: list[str]) -> bool:
    """Whether a part of a pipeline writes what it reads to files (`_WRITERS`), and to no
    variable: not `Tee-Object -Variable t`, under any short form of the option."""
    if not words or _program(words[0].strip("\"'")) not in _WRITERS:
        return False
    return not any(len(word) > 1 and "-variable".startswith(word.lower()) for word in words[1:])


def _files_written(pipelines: list[list[tuple[list[str], list[str]]]]) -> set[str]:
    """The files the parts of a line write, as given: what a `>` sends to, and what a part
    that writes (`_WRITERS`) is given that is no option and no variable, after an option's
    `=` or `:` too (`-Path:run.ps1`)."""
    files: set[str] = set()
    for parts in pipelines:
        for words, targets in parts:
            files.update(targets)
            if words and _program(words[0].strip("\"'")) in _WRITERS:
                for word in words[1:]:
                    if word[:1] == "-":
                        option = re.split(r"[=:]", word, maxsplit=1)
                        word = option[1] if len(option) == 2 else ""
                    if word and word[:1] != "$":
                        files.add(word)
    return files


def _not_data(line: str, kept: dict[str, bool], runs: dict[str, int]) -> set[str]:
    """The variables of `kept` (by name, whether a POSIX shell keeps each) that a line names
    in a way not known to be data (round 5 of #1054; Basile, 2026-12-12). Data: given as an
    option's value, printed, or written to a file (`_part_not_data`), in a part of a pipeline
    that passes what it prints to nothing but a writer (`_writes_to`); where, of the files
    the line writes, none is run anywhere in the command (`runs`, from `_run_where`) and none
    is a PowerShell drive (`function:go`). On a line where a shell or an interpreter starts a
    command, or that holds what `_pieces` leaves unread, every variable it names is used in
    an unknown way. Read once for all the variables, so that a line that names many is read
    in a time its length sets."""
    line = _without_definitions(_as_set_content(line), kept)
    named = _named_in(line) & kept.keys()
    if not named:
        return set()
    if _runs_what_it_reads(line):
        return named
    pipelines, read, loose = _pieces(line)
    if loose or any(_DRIVE.match(file) or _name(file) in runs
                    for file in _files_written(pipelines)):  # fmt: skip
        return named
    not_data = set().union(*map(_named_by, read)) & named
    for parts in pipelines:
        for at, (words, targets) in enumerate(parts):
            not_data |= set().union(*map(_named_by, targets)) & named
            bare = _takes_names(words)
            used = set().union(*(_named_by(word, bare) for word in words)) & named
            if not used:
                continue
            if all(_writes_to(later) for later, _sent in parts[at + 1 :]):
                not_data |= _part_not_data(words, used, kept)
            else:
                not_data |= used
    return not_data


def _without_definitions(line: str, kept: dict[str, bool]) -> str:
    """The line with what sets a variable of `kept` written as a bare `=`, which uses nothing
    itself and makes what it sets no data use of what it names (`$t = $s`): `$s = `, `s=`,
    `read -r s`; and a here-string's `@'` at the end of a line, or `'@` at its start, blanked."""
    spans = [found.span() for found in _KEPT_IN.finditer(line) if found["name"].lower() in kept]
    spans += [found.span() for found in _READ_INTO.finditer(line)
              if {word.lower() for word in _WORD.findall(found["rest"])} & kept.keys()]  # fmt: skip
    opened = _HERE_STRING.search(line)
    blank = [opened.span()] if opened else []
    if line[:2] in ("'@", '"@'):
        blank.append((0, 2))
    for start, end in sorted(spans + blank, reverse=True):
        mark = "=" if (start, end) in spans else ""
        line = line[:start] + mark.ljust(end - start) + line[end:]
    return line


def _run_where(lines: list[str]) -> dict[str, int]:
    """Each file the lines of a command run (`_runs_in`), and the last line that runs it.
    Each line read once, so that a command of many bodies is read in a time its length
    sets."""
    where: dict[str, int] = {}
    for at, line in enumerate(lines):
        where.update(dict.fromkeys(_runs_in(line), at))
    return where


def _continued(line: str) -> bool:
    """Whether a line goes on to the next, its end a backslash that nothing escapes."""
    line = line.rstrip("\r")
    return (len(line) - len(line.rstrip("\\"))) % 2 == 1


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
    line and the lines it continues (a line ended by `\\` goes on to the next, and the bodies
    start after both), the line that ends the last of them (a here-string's `'@ | pwsh`), and
    the line after it where the opening line goes on past the bodies (`cat <<EOF |`)."""
    first = opening
    while first > 0 and _continued(lines[first - 1]):
        first -= 1
    around = [*lines[first : opening + 1], lines[end]]
    if lines[opening].rstrip().endswith(_GOES_ON) and end + 1 < len(lines):
        around.append(lines[end + 1])
    return around


def _heredocs(heads: list[str], start: int, ends: tuple[dict[str, list[int]], ...]) -> list:
    """The bodies of the heredocs the lines `heads` open, the first starting at line `start`,
    each as its first line, its last and the line that ends it; up to the first that no line
    ends, which is left as it is."""
    exact, untabbed, _closing = ends
    bodies: list[tuple[int, int, int]] = []
    for line in heads:
        for found in _HEREDOC.finditer(line):
            word = found["single"] or found["double"] or found["bare"]
            end = _first_after(untabbed if found["tabs"] else exact, word, start - 1)
            if end is None:
                return bodies
            bodies.append((start, end - 1, end))
            start = end + 1
    return bodies


def _after(heads: list[str], closing: str) -> list[str]:
    """What follows the bodies on their own lines: on the lines that open them, what follows
    the last heredoc's operator (`<<'EOF' && ./run.sh`), and on a here-string's closing line,
    what follows its `'@` (`'@ | Set-Content run.ps1; pwsh run.ps1`)."""
    after: list[str] | None = None  # none until a line opens a heredoc
    for line in heads:
        operators = list(_HEREDOC.finditer(line))
        if operators:
            after = [line[operators[-1].end() :]]
        elif after is not None:
            after.append(line)
    after = after or []
    if closing[:2] in ("'@", '"@'):
        after.append(closing[2:])
    return after


def _run_later(files: set[str], after: list[str], runs: dict[str, int], end: int) -> bool:
    """Whether a file of `files` is run (`_runs_in`) by what follows the bodies on their own
    lines (`after`) or by a line after line `end`, where the last of them ends (`runs`, from
    `_run_where`)."""
    ran = set().union(*map(_runs_in, after))
    return bool(files & ran) or any(runs.get(name, -1) > end for name in files)


#: The bodies the lines that open them hold, as `_heredocs` gives them: the first line that
#: opens them, the last (a line ended by `\` goes on to the next), the bodies, and the line
#: that ends the last of them.
Group = tuple[int, int, list[tuple[int, int, int]], int]


def _groups(lines: list[str]) -> list[Group]:
    """The bodies of a command's heredocs and here-strings, by the lines that open them; up to
    the first that no line ends. Read once, from the top: a heredoc inside a body is the
    body's."""
    ends = _ends(lines)
    groups: list[Group] = []
    at = 0
    while at < len(lines):
        head = at
        while _continued(lines[at]) and at + 1 < len(lines):
            at += 1
        bodies = _heredocs(lines[head : at + 1], at + 1, ends)
        opened = _HERE_STRING.search(lines[at])
        if not bodies and opened:
            close = _first_after(ends[2], opened["quote"], at)
            if close is not None:
                bodies.append((at + 1, close - 1, close))
        if bodies:
            groups.append((head, at, bodies, bodies[-1][2]))
            at = bodies[-1][2]
        at += 1
    return groups


class _Uses:
    """Where a command uses the variables its bodies are kept in, read once for the command,
    the first time a body is kept in one, each line once for all the variables, so that a
    command of many bodies is read in a time its length sets."""

    def __init__(self, lines: list[str], groups: list[Group]) -> None:
        self.lines, self.groups = lines, groups
        self._runs: dict[str, int] | None = None
        self._read: tuple[set[str], dict[str, set[int]]] | None = None

    @property
    def runs(self) -> dict[str, int]:
        """The files the command runs, and the last line that runs each (`_run_where`)."""
        if self._runs is None:
            self._runs = _run_where(self.lines)
        return self._runs

    def _uses(self) -> tuple[set[str], dict[str, set[int]]]:
        """The variables a body is kept in that a line outside the bodies names in a way not
        known to be data (`_not_data`); and, by variable, the bodies that name it by `$`,
        where a body that is run would carry the variable's text."""
        kept: dict[str, bool] = {}
        within: dict[int, int] = {}  # a body's line, and the group it belongs to
        ends: set[int] = set()  # the lines that end a heredoc, which hold its word alone
        for at, (head, opening, bodies, _last) in enumerate(self.groups):
            for name, posix in _variables_kept(self.lines[head : opening + 1]).items():
                kept[name] = kept.get(name, False) or posix
            for first, final, end in bodies:
                within.update(dict.fromkeys(range(first, final + 1), at))
                if self.lines[end][:2] not in ("'@", '"@'):
                    ends.add(end)
        not_data: set[str] = set()
        inside: dict[str, set[int]] = {}
        for at, line in enumerate(self.lines if kept else ()):
            if at in within:
                named = {name.lower() for found in _REFERENCED.finditer(line)
                         for name in found.groups("")} & kept.keys()  # fmt: skip
                for name in named:
                    inside.setdefault(name, set()).add(within[at])
            elif at not in ends:
                not_data |= _not_data(line, kept, self.runs)
        return not_data, inside

    def held(self, name: str, group: int) -> bool:
        """Whether the command uses the variable `name`, kept by the bodies of `group`, in a
        way not known to be data: on a line, anywhere in the command, that does not use it as
        data, or by `$` inside another body."""
        if self._read is None:
            self._read = self._uses()
        not_data, inside = self._read
        return name in not_data or bool(inside.get(name, set()) - {group})


def _without_bodies(command: str) -> str:
    """The command with the body of each heredoc and PowerShell here-string blanked, where
    what reads it runs no code: a file written with `cat > notes.md <<'EOF'`, a message, a
    pull request's body. That text is data, and a sentence in it that names `--submission`
    or a submission is not a submission (athlete-leakage-study A5).

    Kept, and read as the rest of the command is, where a command on the lines that open it,
    or on the line after it where the opening line goes on past the body (`|`, `&&`), or on
    a here-string's closing line, runs what it reads: `bash <<'EOF'`, `cat <<EOF | sh`,
    `Invoke-Expression @'`, `'@ | pwsh -Command -`. Kept too where the file it is written to
    is run further on in the command, by a shell or an interpreter that names it or as a
    command itself: `cat > run.sh <<'EOF'` and then `bash run.sh`, `. run.sh`, `./run.sh` or
    `bash -c "./run.sh"` (round 1 of the pull request; Basile, 2026-12-11); a Makefile and
    then `make` (round 2). A body kept in a variable, `$s = @'` or `s=$(cat <<'EOF'`, is
    kept wherever the command uses the variable in a way not known to be data (`_Uses`,
    `_not_data`; round 5, Basile, 2026-12-12): given as an option's value, printed, or
    written to a file nothing runs is data, `gh pr create --body $s`, `echo "$s"`, `$s |
    Set-Content notes.md`, and any other use keeps the body, as `main` does. A body with no
    line that ends it is left as it is. Blanked to its own length, its line ends kept, as a
    message is (`_without_messages`). Read once, from the top: a heredoc inside a body is the
    body's.
    """
    if "<<" not in command and "@'" not in command and '@"' not in command:
        return command
    lines = command.split("\n")
    groups = _groups(lines)
    uses = _Uses(lines, groups)
    blank: list[tuple[int, int]] = []  # first and last line of each body to blank
    for at, (head, opening, bodies, last) in enumerate(groups):
        if any(_runs_what_it_reads(one) for one in _around(lines, opening, last)):
            continue
        files = _kept_in([*lines[head : opening + 1], lines[last]])
        after = _after(lines[head : opening + 1], lines[last])
        if files and _run_later(files, after, uses.runs, last):
            continue
        kept = _variables_kept(lines[head : opening + 1])
        if any(uses.held(name, at) for name in kept):
            continue
        blank += [(first, final) for first, final, _end in bodies if first <= final]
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
