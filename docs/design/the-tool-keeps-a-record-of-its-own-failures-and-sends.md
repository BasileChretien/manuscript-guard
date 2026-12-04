# The tool keeps a record of its own failures, and sends nothing

An error the toolkit did not raise on purpose ended in a Python traceback and exit 1. A
script reading the exit code took it for `check` finding something, the author could not read
it, and nobody could say what to send. Now `main` catches it after the three errors it already
words (`ContractError`, `BuildError`, `RoundTripError`), prints one sentence that names the
command, the error's type and its message and says the fault is the tool's and not in the
author's files, and exits 2, the code for "could not run". An error from the system
(`OSError`: a file Word holds open, a folder that cannot be written, a full disk) is not said
to be the tool's alone: the sentence says where to look, and it is still recorded, since the
command should have put it in words. A reader that stopped reading (`BrokenPipeError`, from
`| head`) is not a fault, and keeps Python's behaviour.

The failure is recorded on this machine (`diagnostics/crashes.py`), in a folder of the user's
rather than of the project's: `%LOCALAPPDATA%\manuscript-guard\reports` on Windows,
`~/Library/Application Support/manuscript-guard/reports` on macOS,
`$XDG_STATE_HOME/manuscript-guard/reports` elsewhere. A folder inside the project would have
had to be skipped by `init`'s `.gitignore`, `package`, `deposit` and `submit`, each, and the
one that missed it would have shipped it. One file per fault, named by its fingerprint (the
kind, the command or gate, the error's type and the innermost frame inside the toolkit by file
and function, hashed), counts how often and when it was met; the newest twenty are kept, and
only files of the record's own shape are ever deleted, since the folder may be one the user
named. A record holds the tool's version, Python's, the system's name, the command, the names
of the flags given and how many other words, the error's type, the frames inside the toolkit
by file, line and function and any other by its module's name, and the message with the paths,
addresses, secrets and authors' names taken out (`diagnostics/scrub.py`). Never a flag's
value, a frame's variables, a file's contents or the environment.

Four places record. `main`, as above. A gate that raised in `check`, still reported as
`gate-errored` as before; a `ContractError` there is the author's file and is not recorded. G6
and G14 in `audit`. `next`, where the gates' run or a part of the state could not be read,
and it still decides on the rest. And the hooks: a hook that fails keeps out of the agent's
way, as before, and is recorded without a word; the next session's start says once that the
hooks failed since a date, because a guard that failed guarded nothing and nobody would hear
of it otherwise.

Nothing is sent: `diagnostics/` imports no module that could send, and
`tests/test_crash_records.py` reads its imports to hold that. `MANUSCRIPT_GUARD_NO_REPORTS=1`
records nothing; `MANUSCRIPT_GUARD_REPORTS` names another folder; on a CI runner (`CI` set)
the traceback is printed and nothing is recorded, since the runner's log is where that run is
read; `MANUSCRIPT_GUARD_DEBUG=1` lets the error through as a traceback. The test suite records
nothing unless a test turns it on in a folder of its own. The scrub is a convenience, not a
guarantee (Known gaps).

`report-issue` turns a record into a report the person reads, edits and posts
(`diagnostics/issue.py`). It prints the whole body, writes it beside the records, and gives
the new-issue page's address with the title and body filled in, and a search of the issues
for the fingerprint, which the title carries as `mg-<fingerprint>`, so that a fault already
reported is found first. The tool posts nothing, by `gh` or otherwise: a second outward path
would be a second thing to guard, and the person's click on GitHub is the consent. `--open`
hands the address to the browser, and the hook asks the person when an agent runs it, since
the page carries text the agent chose. The error's message is left out of the report unless
`--with-message` asks for it, because a message can quote the manuscript and the scrub does
not take that out; `--title` writes a report of something with no record. An address longer
than 7,500 characters, which GitHub may refuse, carries the title and a line saying to paste
the body, from the file where one was written and from the terminal where recording is off;
and `--open` hands the browser the title alone past 2,000 characters, since Windows'
ShellExecute may cut a longer address. The title is scrubbed whole and then cut to 200
characters and to 600 once encoded. The hook reads `--open` in shell words, as it reads
`--post`, and asks where an invocation names the tool, `report-issue` and `--open` in a form
it does not read as the tool (`uv run`, `bash -c`, `py -m`). A `gate-errored` finding the tool
recorded names the fingerprint in its hint, and the crash sentence and the session start
point at `report-issue`.

A gate that got something wrong raised nothing, so there is no record to report: `report-issue
--about <gate|command> --flagged [CODE] | --missed [CODE] --snippet TEXT | --snippet-file F`
writes that report (`diagnostics/about.py`), under the headings of the issue template
`gate-got-it-wrong.md` and with the label `gate`. The snippet is the person's text and nothing
rewrites it but the scrub, which runs on it before anything reads it, so that what is checked,
tested and posted is one text. Masking its words was weighed and left out (Basile,
2026-10-29): a second reader of text to get right, for what the person's own edit already
gives, and the check below tells them whether their edit kept the fault. For `audit`, G6 and G14, the readings
that need no project, the snippet is read again alone, as `audit` reads a paper, in a
temporary folder (`auditing.gates.run_gates`, and `audit` for `--about audit`), never in the
person's project. Where the snippet gives the code named, the report says "reproduced"
(`--flagged`) or "not reproduced" (`--missed`). Where it does not, the report says the code
is not found in the snippet's findings and lists them, and gives no verdict: no list of the
codes a gate can give is kept, so a code missing from the findings may be one the gate never
gives, or misspelt. With no code it lists what the snippet gives and leaves the verdict to the
person. Other gates read a project, and the report says the snippet was not checked. The
parts of the report are scrubbed before it is put together, and the whole is not scrubbed
again, since the scrub run over the test's literal read an escaped character and the address
after it as one address. The report ends with a test to start from, named
`test_reported_<gate or command>_<flagged or missed>_`, the code and `_` where one is given,
and twelve hex digits of the snippet's SHA-256, in the file and the shape the suite already
uses for that reading: `audit`
on `tmp_path / "paper.md"` in `tests/test_audit.py`, `written` and `codes` in
`tests/test_writing.py` and `tests/test_language.py`, and for any other gate the example with
the snippet appended to `main_md(project)` and `_run_gates` in `tests/test_corruption.py`, the
codes taken of that gate alone and at every severity (`gate_report` there runs seven of the
checks and counts failures only, so a warning or another gate's code would not be seen). For
a command other than `audit` and `check` it is `main` with `capsys` in the same file, the
command's words left as a TODO, its output read before and after the snippet is appended, the
code counted there as a whole word (not `number` inside `unclassified-number`), and neither
run allowed to exit 2, so that a snippet that makes the command refuse fails the test; an exit
of 1 is a command reporting what it found (`methods`, `reworded`, `communicate check`), and is
let through. It asserts the code absent (`--flagged`) or present (`--missed`); on the example,
which may give the code already, it counts the code before the snippet is appended and after,
and asserts the count unchanged or raised. With no code it stops at `pytest.fail("TODO ...")`
rather than pass on nothing. `tests/test_report_about.py` runs the test a report writes, in
the namespace of the file it names, for `audit`, G6, G14, G2 and `explain`, and holds that it
fails or passes as the direction says.
