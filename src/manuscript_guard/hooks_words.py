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
    "start-process", "start", "saps", "time", "nohup", "nice", "timeout", "watch", "uv",
    "uvx", "conda", "mamba", "poetry", "pipx", "npx", "pnpm", "yarn", "make", "osascript",
    "cscript",
    "wscript", "at", "batch", "crontab", "script", "expect", "gdb", "sqlite3", "psql",
    "mysql", "duckdb",
})  # fmt: skip
#: A name that is one of those with a version after it: `python3.12`, `pypy3`, `perl5`.
_VERSIONED = re.compile(r"(?:python|pypy|perl|ruby|php|lua|node)[\d.]*")
#: How a line goes on past a heredoc's body: the command continues on the line after it.
_GOES_ON = ("|", "&&", "||", "\\", "`")
#: Where a line sets a variable, `$t = `, `t=`, `read -r t`: what it sets is no data use of
#: what it names (`_without_definitions`).
_KEPT_IN = re.compile(
    r"""(?:^|(?<=[\s;&|({]))\$?(?:\w+:)?\{?(?P<name>[A-Za-z_]\w*)\}?[ \t]*=(?!=)"""
)
_READ_INTO = re.compile(r"""(?:^|(?<=[\s;&|({]))read(?P<rest>(?:[ \t]+[^\s|;&<>]+)*)""")
#: A word of a line, bare or in quotes; a variable a line reads, `$s` or `${s}`.
_WORD = re.compile(r"""[^\s|;&()<>"'`]+|"[^"\n]*"|'[^'\n]*'""")
_VARIABLE = re.compile(r"\$\{?([A-Za-z_]\w*)")
#: .NET's methods that write a file from a value, `[IO.File]::WriteAllText("run.ps1", $s)`
#: (round 4 of #1054), the call whole, its file and a value with no bracket in it, read as
#: the `Set-Content -Path <file> -Value <value>` it is, so that a variable written to a file
#: by it is a known use (`_not_data`); any other spelling of the call is none.
_DOTNET_WRITE = re.compile(
    r"""(?i)\[(?:system\.)?io\.file\]::(?:writealltext|writealllines|appendalltext)"""
    r"""\([ \t]*(?P<file>'[^'\n]*'|"[^"$`\n]*"|[^\s,()'"$`]+)[ \t]*,[ \t]*"""
    r"""(?P<value>"[^"`\n]*"|[^\s,()'"`{}\[\];|&]+)[ \t]*\)"""
)
#: Its opening alone, `[IO.File]::WriteAllText(`, before a value `_DOTNET_WRITE` does not read
#: (a here-string's `@'`): its file is written, and is no command after the bracket.
_DOTNET_CALL = re.compile(
    r"""(?i)\[(?:system\.)?io\.file\]::(?:writealltext|writealllines|appendalltext)[ \t]*\("""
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
#: What writes what it reads to the files it is given, under Windows PowerShell's aliases too
#: (`sc`, `ac`; round 7 of #1054); PowerShell's `Tee-Object` may be given a variable instead
#: (`-Variable`), and is then no writer.
_WRITERS = frozenset({"tee", "tee-object", "out-file", "set-content", "sc", "add-content",
                      "ac"})  # fmt: skip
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
#: A word that names a file as it is written, with no variable, no command and no pattern in
#: it. A file named any other way may be the one a later line runs (round 6 of #1054).
_LITERAL = re.compile(r"""'[^'\n]*'|"[^"$`\n]*"|[^\s$`'"*?\[\]{}()@%!]+""")
#: Options that put what a program reads or prints into a variable, by any short form of
#: their names: PowerShell's common `-OutVariable`, `-PipelineVariable`, `-ErrorVariable`,
#: `-WarningVariable` and `-InformationVariable` and their aliases, `Tee-Object -Variable`,
#: and any other whose name ends in `variable` (`-SessionVariable`). A program given one
#: makes no known use of what it is given (round 6 of #1054).
_VARIABLE_OPTIONS = ("outvariable", "pipelinevariable", "errorvariable", "warningvariable",
                     "informationvariable", "variable")  # fmt: skip
_VARIABLE_ALIASES = frozenset({"ov", "pv", "ev", "wv", "iv"})
#: The options a printer is known to take, by any short form of their names: `echo -n`, `-e`,
#: `-E`; `Write-Host -NoNewline`, `-Separator`, `-ForegroundColor`, `-BackgroundColor`;
#: `Write-Output -NoEnumerate`; and what it prints, `-Object`, `-InputObject`,
#: `-MessageData`. A printer given any other makes no known use of what it prints.
_PRINTS_WITH = ("nonewline", "noenumerate", "separator", "foregroundcolor", "backgroundcolor",
                "object", "inputobject", "messagedata", "tags")  # fmt: skip
#: A writer's options that give it what it writes, not where: `-Value`, `-InputObject`.
_CONTENT_OPTIONS = ("value", "inputobject")
#: What prints a file it is given: there the file a body was written to is read as text.
_FILE_PRINTERS = frozenset({"cat", "type", "get-content", "gc", "more", "less", "head", "tail",
                            "bat"})  # fmt: skip
#: The options a file is known to be sent by as text, a message or a body, by program, in
#: their own case: `git commit -F`, `git tag --file`, `gh pr create --body-file`, `gh release
#: create --notes-file`. A file a body is written to, given to any other option or program,
#: may be copied to what runs it (`cp -f x.txt run.sh`, `git mv -f x.txt run.sh`), and an
#: option's name does not tell whether the word after it is its value (round 6 of #1054).
_SENT_BY = {"git": frozenset({"F", "file"}),
            "gh": frozenset({"F", "body-file", "notes-file"})}  # fmt: skip
#: A body's stand-in on the line that uses it (`_use_line`): the body read as a variable of
#: its own, so that what is known of a variable's uses is known of it.
_STAND_IN = "$__body_{}__"
#: A heredoc read by `cat` in a command's substitution at the end of its line, `$(cat
#: <<'EOF'`, whose text the substitution stands for once its `)` closes it.
_CAT_SUBSTITUTED = re.compile(
    r"""\$\([ \t]*cat[ \t]*<<-?[ \t]*(?:'[^'\n]+'|"[^"\n]+"|\\?[A-Za-z_][\w.-]*)[ \t]*\r?$"""
)
#: The ways of keeping a body in a variable that the guard knows, as the command alone that
#: keeps it, the body as its stand-in: PowerShell's `$s = @'`, with no type, no scope and no
#: `+=`; a POSIX shell's `s=$(cat <<'EOF'` and `read -r s <<'EOF'`. A body kept any other way,
#: `[string]$s = @'`, `Set-Variable s @'`, `export s=$(cat <<'EOF'`, is held (round 6).
_KEPT_AS = re.compile(
    r"""\$\{?(?P<ps>[A-Za-z_]\w*)\}?[ \t]*=[ \t]*\$__body_\d+__"""
    r"""|(?P<posix>[A-Za-z_]\w*)=(?P<q>"?)\$__body_\d+__(?P=q)"""
    r"""|(?:IFS=(?:''|"")?[ \t]+)?read(?:[ \t]+-(?:r|r?d[ \t]*(?:''|"")))*[ \t]+"""
    r"""(?P<read>[A-Za-z_]\w*)[ \t]*<[ \t]*\$__body_\d+__"""
)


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


def _line_words(line: str) -> list[str]:
    """The words of a line (`_WORD`), and the words inside each quoted one: a file named in
    a quoted command, `bash -c "./run.sh --x"`, `eval "$(cat run.sh)"` (round 2 of #1054)."""
    words = _WORD.findall(line)
    return words + [one for word in words if word[:1] in "\"'" for one in _WORD.findall(word[1:-1])]


def _as_set_content(line: str) -> str:
    """The line with each call of .NET's `WriteAllText` that `_DOTNET_WRITE` reads written as
    the `Set-Content` it is, so that its file is not read as a command after its bracket."""
    return _DOTNET_WRITE.sub(r"Set-Content -Path \g<file> -Value \g<value>", line)


def _as_written(line: str) -> str:
    """The line with each call of .NET's `WriteAllText` written as the `Set-Content` it is
    (`_as_set_content`), and the opening of each other (`_DOTNET_CALL`) as `Set-Content -Path`,
    so that the file it writes is no command after its bracket."""
    return _DOTNET_CALL.sub("Set-Content -Path ", _as_set_content(line))


def _runs_in(line: str) -> set[str]:
    """The files a line runs, by their `_name`: each run as a command itself (`./run.sh`,
    `"$f"`), the files a program reads by the name it looks for (`make` and the Makefile, `git`
    and its hooks, `_READS_BY_NAME`), and, where a shell or an interpreter starts a command on
    the line, every one the line names, inside quotes too (`bash run.sh`, `. run.sh`, `bash -c
    "./run.sh"`)."""
    runs: set[str] = set()
    line = _as_written(line)
    for word in _first_words(line):
        runs.add(_name(word))
        runs.update(_READS_BY_NAME.get(_program(word), ()))
    if _runs_what_it_reads(line):
        runs.update(_name(word) for word in _line_words(line))
        runs.update("$" + name.lower() for name in _VARIABLE.findall(line))
    return runs


#: A part of a pipeline: its words, the files its output is sent to (`>`), and the words it
#: is given to read (`<`, `<<<`, a heredoc's stand-in). A line read into its pipelines, each
#: a list of its parts; and whether anything else stands on it (`_TOKEN`).
Part = tuple[list[str], list[str], list[str]]
Pieces = tuple[list[list[Part]], bool]


def _pieces(line: str) -> Pieces:
    """The pipelines of a line, each a list of parts, each part its words, the files a `>`
    sends its output to and the words a `<` or a `<<<` gives it to read; and whether the line
    holds what makes its uses unread: a bracket, a brace, a backtick, a lone `&`, a quote
    nothing closes, or a word that runs a command inside it (`"$(...)"`)."""
    pipelines: list[list[Part]] = [[([], [], [])]]
    loose, sent = False, None
    for found in _TOKEN.finditer(line):
        words, targets, reads = pipelines[-1][-1]
        if found["word"] is not None:
            word = found["word"]
            loose = loose or "$(" in word or "`" in word
            (words if sent is None else targets if sent else reads).append(word)
            sent = None
        elif found["out"] is not None:
            sent = not found["dup"] or None
        elif found["in"] is not None:
            sent = False
        elif found["cut"] is not None:
            pipelines.append([([], [], [])])
        elif found["pipe"] is not None:
            pipelines[-1].append(([], [], []))
        else:
            loose = True
    return [[part for part in parts if any(part)] for parts in pipelines], loose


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


def _option_name(word: str) -> str | None:
    """An option's name in small letters, without its dashes or its value (`-OutVariable:t`
    is `outvariable`); None for a word that is no option."""
    found = _OPTION.match(word)
    if not found or word[found.end() : found.end() + 1] not in ("", "=", ":"):
        return None
    return found.group().lstrip("-").lower()


#: Each option of `_VARIABLE_OPTIONS` by the fewest letters PowerShell tells it apart by
#: among its common options: `-OutV` (not `-Out`, which `-OutBuffer` shares), `-ErrorV`.
_VARIABLE_PREFIXES = {"outvariable": 4, "pipelinevariable": 2, "errorvariable": 6,
                      "warningvariable": 8, "informationvariable": 12, "variable": 2}  # fmt: skip


def _sets_a_variable(words: list[str]) -> bool:
    """Whether a part of a line is given an option that puts what its program reads or prints
    into a variable (`_VARIABLE_OPTIONS`): `-OutVariable t`, `-ov t`, `-Variable t`."""
    for word in words[1:]:
        name = _option_name(word)
        if name and (name in _VARIABLE_ALIASES or name.endswith("variable") or any(
                len(name) >= least and long.startswith(name)
                for long, least in _VARIABLE_PREFIXES.items())):  # fmt: skip
            return True
    return False


def _prints_known(words: list[str]) -> bool:
    """Whether a printer is given no option but those it is known to take (`_PRINTS_WITH`,
    `echo -n`, `-e`, `-E`): not `printf -v t`, nor `Write-Output -OutVariable t`."""
    for word in words[1:]:
        name = _option_name(word)
        if name is None or (word[1:2] != "-" and re.fullmatch(r"[neE]+", word[1:])):
            continue
        if not any(long.startswith(name) for long in _PRINTS_WITH):
            return False
    return True


def _keeps_what_it_reads(words: list[str]) -> bool:
    """Whether a part of a pipeline may keep what it reads in a variable, or is a program no
    name tells: a setter (`| read t`, `| Set-Variable t`), a program named by a variable
    (`| $f`), or one given an option that keeps it (`| Out-String -OutVariable t`)."""
    if not words:
        return True
    first = words[0]
    return (any(mark in first for mark in "$@=") or _program(first.strip("\"'")) in _SETTERS
            or _sets_a_variable(words))  # fmt: skip


def _part_not_data(
    words: list[str], used: set[str], fed: set[str], kept: dict[str, bool], body: bool = False
) -> set[str]:
    """The variables a part of a pipeline names, in its words (`used`) or in what it reads
    (`fed`, after `<` or `<<<`), that it does not use as data. Data: printed by a program
    that prints (`_PRINTERS`) given no option it is not known to take (`_prints_known`);
    given as an option's value to a program that is no variable, sets none (`_SETTERS`), runs
    nothing and keeps nothing in a variable (`_sets_a_variable`); in PowerShell, the variable
    alone, which writes it out, where a POSIX shell runs it (`kept`, by name, whether a POSIX
    shell keeps it); and, for a body's stand-in (`body`), what such a program reads, as a
    heredoc is read (Basile, 2026-12-11). A variable a program reads, `<<< "$s"`, is no
    known use."""
    if not words or _sets_a_variable(words):
        return used | fed
    first = words[0]
    if _named_by(first, _takes_names(words)) & used:
        alone = len(words) == 1 and _REFERENCE.fullmatch(first)
        return ({name for name in used if kept[name]} if alone else used) | fed
    program = _program(first.strip("\"'"))
    if any(mark in first for mark in "$@=") or program in _SETTERS:
        return used | fed
    not_data = set() if body else set(fed)
    if program in _PRINTERS:
        return not_data if _prints_known(words) else used | fed
    for at in range(1, len(words)):
        named = _named_by(words[at], program in _TAKES_NAMES) & used
        if named and not _option_value(words[at - 1], words[at]):
            not_data |= named
    return not_data


def _writes_to(words: list[str]) -> bool:
    """Whether a part of a pipeline writes what it reads to files (`_WRITERS`), and to no
    variable: not `Tee-Object -Variable t`, under any short form of the option, its value
    after a colon too (`-Variable:t`, round 7 of #1054)."""
    if not words or _program(words[0].strip("\"'")) not in _WRITERS:
        return False
    names = filter(None, map(_option_name, words[1:]))
    return not any("variable".startswith(name) for name in names)


def _files_written(pipelines: list[list[Part]]) -> set[str]:
    """The files the parts of a line write, as given: what a `>` sends to, and each word a
    part that writes (`_WRITERS`) is given that is no option and no value of an option that
    gives it what it writes (`-Value`, `-InputObject`), after an option's `=` or `:` too
    (`-Path:run.ps1`). A variable a writer is given is a file it writes (round 6 of #1054)."""
    files: set[str] = set()
    for parts in pipelines:
        for words, targets, _reads in parts:
            files.update(targets)
            if not words or _program(words[0].strip("\"'")) not in _WRITERS:
                continue
            content = False
            for word in words[1:]:
                name = _option_name(word)
                if name is None:
                    if not content:
                        files.add(word)
                    content = False
                    continue
                gives = len(name) >= 3 and any(long.startswith(name) for long in _CONTENT_OPTIONS)
                option = re.split(r"[=:]", word, maxsplit=1)
                if len(option) == 2 and option[1] and not gives:
                    files.add(option[1])
                content = gives and len(option) == 1
    return files


def _not_data(
    line: str, kept: dict[str, bool], runs: dict[str, int], body: bool = False
) -> tuple[set[str], set[str], set[str]]:
    """The variables of `kept` (by name, whether a POSIX shell keeps each) that a line names
    in a way not known to be data (round 5 of #1054; Basile, 2026-12-12); the files the line
    writes, by `_name`; and the variables of `kept` it names. Data: as `_part_not_data` has
    it, in a part of a pipeline that passes what it prints to nothing but a writer
    (`_writes_to`), or, for a body's stand-in (`body`), to nothing that keeps what it reads
    (`_keeps_what_it_reads`); where every file the line writes is named as it is written
    (`_LITERAL`), is run nowhere in the command (`runs`, from `_run_where`) and is no
    PowerShell drive (`function:go`). On a line where a shell or an interpreter starts a
    command, or that holds what `_pieces` leaves unread, every variable it names is used in
    an unknown way. Read once for all the variables, so that a line that names many is read
    in a time its length sets."""
    line = _without_definitions(_as_set_content(line), kept)
    named = _named_in(line) & kept.keys()
    if not named:
        return set(), set(), set()
    if _runs_what_it_reads(line) or _ends_open(line):
        return named, set(), named
    pipelines, loose = _pieces(line)
    written = _files_written(pipelines)
    if loose or any(_DRIVE.match(file) or not _LITERAL.fullmatch(file) or _name(file) in runs
                    for file in written):  # fmt: skip
        return named, set(), named
    not_data: set[str] = set()
    for parts in pipelines:
        onward = [True] * (len(parts) + 1)  # whether what each part prints goes on as data
        for at in range(len(parts) - 1, 0, -1):
            later = parts[at][0]
            known = _writes_to(later) or (body and not _keeps_what_it_reads(later))
            onward[at - 1] = onward[at] and known
        for at, (words, targets, reads) in enumerate(parts):
            not_data |= set().union(*map(_named_by, targets)) & named
            bare = _takes_names(words)
            used = set().union(*(_named_by(word, bare) for word in words)) & named
            fed = set().union(*map(_named_by, reads)) & named
            if used or fed:
                not_data |= (_part_not_data(words, used, fed, kept, body) if onward[at]
                             else used | fed)  # fmt: skip
    return not_data, {_name(file) for file in written}, named


def _ends_open(line: str) -> bool:
    """Whether a line read with every line it goes on to still ends in an operator or a
    continuation (`_goes_on`): what follows it is not known, and it is no data use (round 7
    of #1054)."""
    return _goes_on(line)


def _without_definitions(line: str, kept: dict[str, bool]) -> str:
    """The line with what sets a variable of `kept` written as a bare `=`, which uses nothing
    itself and makes what it sets no data use of what it names (`$t = $s`): `$s = `, `s=`,
    `read -r s`; and a here-string's `@'` at the end of a line, or `'@` at its start, blanked.
    Put together once, so that a line of many definitions is read in a time its length
    sets."""
    spans = [found.span() for found in _KEPT_IN.finditer(line) if found["name"].lower() in kept]
    spans += [found.span() for found in _READ_INTO.finditer(line)
              if {word.lower() for word in _WORD.findall(found["rest"])} & kept.keys()]  # fmt: skip
    marked = set(spans)
    opened = _HERE_STRING.search(line)
    if opened:
        spans.append(opened.span())
    if line[:2] in ("'@", '"@'):
        spans.append((0, 2))
    pieces: list[str] = []
    at = 0
    for start, end in sorted(spans):
        if start < at:
            continue
        mark = "=" if (start, end) in marked else ""
        pieces += [line[at:start], mark.ljust(end - start)]
        at = end
    return "".join(pieces) + line[at:]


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


def _goes_on(line: str) -> bool:
    """Whether a shell reads a line with the next: it ends in `|`, `||` or `&&`, or in a
    backslash or PowerShell's backtick that continues it (round 7 of #1054)."""
    line = line.rstrip()
    if line.endswith("\\"):
        return _continued(line)
    return line.endswith(("|", "&&", "`"))


def _join(lines: list[str]) -> str:
    """Lines a shell reads as one (`_goes_on`), as one line: the backslash or the backtick that
    continues each taken off, a `|` or a `&&` kept."""
    return " ".join([line.rstrip()[:-1] if line.rstrip().endswith(("\\", "`")) else line
                     for line in lines[:-1]] + lines[-1:])  # fmt: skip


def _joined(lines: list[str]) -> list[str]:
    """The lines as a shell reads them: each that goes on (`_goes_on`) joined to the next, so
    that `echo "$s" |` and `sh` on the line after are one pipeline. Each line read once."""
    joined: list[str] = []
    held: list[str] = []
    for line in lines:
        held.append(line)
        if not _goes_on(line):
            joined.append(_join(held))
            held = []
    return joined + ([_join(held)] if held else [])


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


def _without_openers(line: str) -> str:
    """The line with a here-string's `@'` at its end, or `'@` at its start, blanked, so that
    its quote is not read as one that nothing closes."""
    opened = _HERE_STRING.search(line)
    if opened:
        line = line[: opened.start()] + " " * (opened.end() - opened.start())
    return "  " + line[2:] if line[:2] in ("'@", '"@') else line


def _file_names(word: str) -> set[str]:
    """The files a word may name, by `_name`: the word, and each piece of it after an `=` or a
    `:` (`--body-file=body.md`, `-Path:notes.md`)."""
    return {_name(piece) for piece in re.split(r"[=:]", word.strip("\"'"))} - {""}


def _files_not_data(line: str, files: set[str]) -> set[str]:
    """The files of `files` (by `_name`), each written from a body, that a line names in a way
    not known to be data (round 6 of #1054). Data: sent as text by an option known to send a
    file (`_SENT_BY`: `gh pr create --body-file body.md`, `git commit -F body.md`); printed
    to the terminal by a program that prints files (`_FILE_PRINTERS`); written to again.
    Read into a variable (`t=$(<x.txt)`, `$t = Get-Content x.txt`), read on another
    program's input, copied, or given to any other program or option (`git add notes.md`,
    `wc -l notes.md`), a file is used in an unknown way, as a variable is."""
    line = _as_written(_without_openers(line))
    named = set().union(*map(_file_names, _line_words(line))) & files
    if not named:
        return set()
    if _runs_what_it_reads(line) or _ends_open(line):
        return named
    pipelines, loose = _pieces(line)
    if loose:
        return named
    not_data: set[str] = set()
    for parts in pipelines:
        for at, (words, targets, reads) in enumerate(parts):
            fed = set().union(*map(_file_names, reads)) & named
            if _writes_to(words):
                not_data |= fed  # copied to the files it writes
                continue
            used = set().union(*map(_file_names, words)) & named
            if not used and not fed:
                continue
            program = _program(words[0].strip("\"'")) if words else ""
            unknown = not words or _keeps_what_it_reads(words) or _file_names(words[0]) & used
            if unknown:
                not_data |= used | fed
                continue
            not_data |= fed
            if program in _FILE_PRINTERS:
                if targets or at < len(parts) - 1:
                    not_data |= used  # printed to another file or program
                continue
            for after in range(1, len(words)):
                hit = _file_names(words[after]) & used
                if hit and not _sends_file(program, words[after - 1], words[after]):
                    not_data |= hit
    return not_data


def _sends_file(program: str, before: str, word: str) -> bool:
    """Whether a word is a file a program sends as text by one of its options (`_SENT_BY`),
    in the option's own case: after the option, `git commit -F body.md`, or after its `=`,
    `--body-file=body.md`; not `git mv -f body.md run.sh`."""
    sent = _SENT_BY.get(program, frozenset())
    if word.startswith("-"):
        name, equals, _value = word.partition("=")
        return bool(equals) and name.lstrip("-") in sent
    return before.startswith("-") and not re.search("[=:]", before) and before.lstrip("-") in sent


def _command_holding(line: str, at: int) -> str:
    """The command of a line that holds its character at `at`: from the `;`, `&&` or `||`
    before it to the one after it, outside quotes (`_TOKEN`)."""
    start, end = 0, len(line)
    for found in _TOKEN.finditer(line):
        if found["cut"] is None:
            continue
        if found.end() <= at:
            start = found.end()
        else:
            end = found.start()
            break
    return line[start:end].strip()


def _use_line(lines: list[str], group: Group, at: int, outside: list[int],
              openings: set[int]) -> str | None:  # fmt: skip
    """The command that reads the bodies of group `at`, the bodies as one stand-in
    (`_STAND_IN`), on one line: the lines that open them, each continued line joined to the
    next; a heredoc as what its command reads (`cat > notes.md < $__body_0__`); a heredoc read
    by `cat` in a substitution as the substitution, which the `)` that starts the line after
    it closes (`--body "$__body_0__"`, `s=$__body_0__`); a here-string as the value it is,
    with what follows it on its closing line (`$__body_0__ | Set-Content notes.md`). None
    where no `)` starts the line after a substitution's body (round 6 of #1054). And, while
    the line goes on (`_goes_on`: `|`, `&&`, a continuation), each line after the bodies that
    no body holds (`outside`), up to one that opens other bodies (`openings`), where it stops
    still going on (round 7 of #1054)."""
    head, opening, bodies, last = group
    stand = _STAND_IN.format(at)
    heads = " ".join(line.rstrip("\r")[:-1] if _continued(line) else line.rstrip("\r")
                     for line in lines[head : opening + 1])  # fmt: skip
    closing = lines[last].rstrip("\r")
    after = last + 1
    substituted = _CAT_SUBSTITUTED.search(heads)
    if closing[:2] in ("'@", '"@') and _HERE_STRING.search(heads):
        used = [_HERE_STRING.sub(lambda _found: stand, heads) + " " + closing[2:]]
    elif substituted and len(bodies) == 1:
        closed = lines[after].strip() if after < len(lines) else ""
        if closed[:1] != ")":
            return None
        used, after = [heads[: substituted.start()] + stand + closed[1:]], after + 1
    else:
        used = [_HEREDOC.sub(lambda _found: "< " + stand, heads)]
    place = bisect.bisect_left(outside, after)
    while _goes_on(used[-1]) and place < len(outside) and outside[place] not in openings:
        used.append(lines[outside[place]])
        place += 1
    return _join(used)


def _kept_as(use: str) -> tuple[str, bool] | None:
    """The variable a group's use line keeps its bodies in, in small letters, and whether a
    POSIX shell keeps it, where the command that holds the stand-in is a way of keeping it
    the guard knows (`_KEPT_AS`); None for any other line."""
    found = _KEPT_AS.fullmatch(_command_holding(use, use.find("$__body_")))
    if not found:
        return None
    if found["ps"]:
        return found["ps"].lower(), False
    return (found["posix"] or found["read"]).lower(), True


class _Uses:
    """How a command uses the bodies of its heredocs and here-strings, read once for the
    command, each line once for all of them, so that a command of many bodies is read in a
    time its length sets. Each body by the line that uses it (`_use_line`), or by the
    variable it is kept in where the guard knows the way (`_kept_as`); each other line, with
    the lines it goes on to (`_joined`, round 7 of #1054). Every line as the command was
    given, its messages too (`said`), so that `git commit -m "$(eval $s)"` uses `s` and
    `cat <<'EOF' | git commit -F - -m "$(sh)"` runs the body (rounds 6 and 7)."""

    def __init__(self, lines: list[str], groups: list[Group], said: list[str]) -> None:
        self.lines, self.groups, self.said = lines, groups, said
        self.outside, self.within = self._outside()
        openings = {at for head, opening, _bodies, _last in groups
                    for at in range(head, opening + 1)}  # fmt: skip
        self.shapes = [_use_line(said, group, at, self.outside, openings)
                       for at, group in enumerate(groups)]  # fmt: skip
        self.kept_as = [_kept_as(use) if use else None for use in self.shapes]
        self._runs: dict[str, int] | None = None
        self._read: tuple | None = None

    @property
    def runs(self) -> dict[str, int]:
        """The files the command runs, read with the lines each line goes on to
        (`_run_where`, `_joined`)."""
        if self._runs is None:
            self._runs = _run_where(_joined(self.said))
        return self._runs

    def _outside(self) -> tuple[list[int], dict[int, int]]:
        """The lines outside every body and its end; and each body's line, by its group."""
        within: dict[int, int] = {}
        ends: set[int] = set()
        for at, (_head, _opening, bodies, _last) in enumerate(self.groups):
            for first, final, end in bodies:
                within.update(dict.fromkeys(range(first, final + 1), at))
                if self.lines[end][:2] not in ("'@", '"@'):
                    ends.add(end)
        outside = [at for at in range(len(self.said)) if at not in within and at not in ends]
        return outside, within

    def _uses(self) -> tuple:
        """The variables and bodies used in a way not known to be data; by variable, the
        bodies that name it by `$`; and the files each variable or body is written to that a
        line names in a way not known to be data (`_files_not_data`)."""
        kept: dict[str, bool] = {}
        for found in filter(None, self.kept_as):
            kept[found[0]] = kept.get(found[0], False) or found[1]
        joined = _joined([self.said[at] for at in self.outside])
        inside: dict[str, set[int]] = {}
        for at, group in self.within.items():
            for found in _REFERENCED.finditer(self.said[at]):
                for name in {one.lower() for one in found.groups("")} & kept.keys():
                    inside.setdefault(name, set()).add(group)
        not_data: set[str] = set()
        files: dict[str, set[str]] = {}  # a variable or a stand-in, and the files it is written to
        for line in joined if kept else ():
            found, written, named = _not_data(line, kept, self.runs)
            not_data |= found
            for name in named - found:
                files.setdefault(name, set()).update(written)
        for at, use in enumerate(self.shapes):
            if use is None or self.kept_as[at]:
                continue
            stand = _STAND_IN.format(at)[1:]
            here = self.lines[self.groups[at][3]][:2] in ("'@", '"@')
            found, written, _named = _not_data(use, {stand: not here}, self.runs, body=True)
            not_data |= found
            files[stand] = written
        watched = set().union(*files.values())
        held: set[str] = set()
        for line in joined if watched else ():
            held |= _files_not_data(line, watched)
        return not_data, inside, {name: written & held for name, written in files.items()}

    def held(self, group: int) -> bool:
        """Whether the command uses the bodies of `group` in a way not known to be data: kept
        in a way the guard does not know; in the line that uses them, or, kept in a variable,
        on a line anywhere in the command that does not use it as data, or by `$` inside
        another body; or through a file they are written to that a line names in a way not
        known to be data."""
        if self.shapes[group] is None:
            return True
        if self._read is None:
            self._read = self._uses()
        not_data, inside, files = self._read
        found = self.kept_as[group]
        name = found[0] if found else _STAND_IN.format(group)[1:]
        return name in not_data or bool(inside.get(name, set()) - {group}) or bool(files.get(name))


def _without_bodies(command: str, said: str | None = None) -> str:
    """The command with the body of each heredoc and PowerShell here-string blanked, where
    what reads it runs no code: a file written with `cat > notes.md <<'EOF'`, a message, a
    pull request's body. That text is data, and a sentence in it that names `--submission`
    or a submission is not a submission (athlete-leakage-study A5).

    Kept, and read as the rest of the command is, where a command on the lines that open it,
    or on the line after it where the opening line goes on past the body (`|`, `&&`), or on
    a here-string's closing line, runs what it reads: `bash <<'EOF'`, `cat <<EOF | sh`,
    `Invoke-Expression @'`, `'@ | pwsh -Command -` (Basile, 2026-12-11). Kept too where the
    command uses it in a way not known to be data (`_Uses`; rounds 1 to 6 of the pull
    request; Basile, 2026-12-12, "Data only in known uses"): read on the input of a program
    that keeps nothing (`cat > notes.md <<'EOF'`, `git commit -F - <<'EOF'`), given as an
    option's value (`gh pr create --body "$(cat <<'EOF'`, `git commit -m @'`), or written to a
    file whose name is written out, that nothing in the command runs and that the command
    names only as an option's value or printed, is data; and so is a body kept in a variable
    (`$s = @'`, `s=$(cat <<'EOF'`, `read -r s <<'EOF'`) that every line of the command uses in
    one of those ways. Any other use keeps the body, as `main` does: a file the command runs
    (`bash run.sh`, `make`), `Invoke-Expression $s`, `[string]$s = @'`, `t=$(<notes.md)`.
    `said` is the command as it was given, before its messages were blanked
    (`_without_messages`), where the uses are read, a body's own line too; each with the lines
    a shell reads with it, after a pipe, a `&&` or a continuation at its end (round 7). A
    body with no line that ends it is left as it is. Blanked to its own length, its line ends
    kept, as a message is. Read once, from the top: a heredoc inside a body is the body's.
    """
    if "<<" not in command and "@'" not in command and '@"' not in command:
        return command
    lines = command.split("\n")
    given = said.split("\n") if said is not None else lines
    groups = _groups(lines)
    said_lines = given if len(given) == len(lines) else lines
    uses = _Uses(lines, groups, said_lines)
    blank: list[tuple[int, int]] = []  # first and last line of each body to blank
    for at, (_head, opening, bodies, last) in enumerate(groups):
        if any(_runs_what_it_reads(one) for one in _around(said_lines, opening, last)):
            continue
        if uses.held(at):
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
