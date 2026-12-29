# An agent's tools are commands it cannot widen

Part of stage E3 of the desktop app (DESIGN.md, "The desktop app follows the engine, which says
what it can do"). Subscribers to Claude use their own Claude, in Claude Desktop or Claude Code,
while the app shows the project. `manuscript-guard mcp` gives such an agent the engine's tools
through the Model Context Protocol ([mcp.md](../mcp.md)).

## Basile's answers of 2026-12-20

**Reading, plus safe writes.** The tools read a paper, and may also build its document and
record its sources and passages. The plugin's hooks do not run in Claude Desktop, so each write
has its own guard. No tool approves, signs, sends, installs or submits. The recommendation had
been to read only.

**On the official SDK**, `mcp` 2.4 and later, as an optional extra, `[mcp]`. The protocol's
revision of 2026-07-28 dropped the `initialize` handshake, so a server has to answer clients of
both kinds, and the SDK does. **Rejected: a small server of our own**, which would be rewritten
at each such revision. The cost is Python 3.11 for this one command, and about fifteen packages
for those who use it.

## What the build chose

**One list, for whoever gives the tools.** `agent_tools/tools.py` holds each tool's words, what a
call may set and the command it is. `mcp` builds what its kit wants from that list, and the
capabilities document of `serve` carries it, for the assistant the desktop app is to have: its
design wants one list and not two, so that what an agent may do is held in one place. A model is
given a tool's `schema`, and a call is held to that same schema whoever makes it, since a model the
engine calls itself has no kit in front of it to look at the types. The kit looks at them kindly,
"yes" for true and a list written as text, which clients have come to count on, and drops an
argument the tool has not: `gather_sources {"dry-run": true}` made the copies it was asked only to
name. So a name that is not the tool's is refused before the kit sees the call. The list imports
nothing of either server. **Rejected: writing the tools as the kit's functions**, as they were,
whose words and arguments only the kit could read. `tests/data/mcp_tools.json` keeps each tool as a
client was given it, since an agent's application is set up on its name and its arguments.

**A tool is a command line.** The list gives each tool its command, its fixed options and the
options a call may set. A call becomes the command line `serve` would
write and runs as a job of `serve`'s does (`serve.jobs`): in a process of its own, with nobody
at its prompt, stopped whole when the call is cancelled or the client leaves. So the tools add
no second way of doing anything, and the answer names the command that ran.

**A closed list, checked against the person's decisions.** `tests/test_mcp_server.py` holds the
commands and options no tool may have. An option added to a command is not a tool's until it is
written here.

**One folder, named by the person.** The server is started for one paper. An agent gives no
folder, and each file it names is inside that one once its links are followed. **Rejected: a
folder in each call**, since an agent misled by a text it read could then point a tool at any
folder of the computer. A folder inside a paper's is refused, since every command looks for
`paper.yaml` upwards and would read and build the paper above. What the person has set up in the
folder is read as at the terminal: a link met while a folder is walked, and a path `paper.yaml`
gives outside it. A tool that would write in such a place, a build folder `paper.yaml` puts
elsewhere, is refused: the project may be one somebody else sent (round 2 of #1203).

**Each tool names the places it writes in**, and is refused for those alone (round 3 of #1203).
Where all that stands in a place is the engine's to write over, the cache and the build folder,
a link at any depth that leads out of the paper's folder refuses the tool: `check` clears the
`.part` files of `build/.cache/texts`, and did so in the folder that one was linked to.
Elsewhere only the file or folder written is looked at, so that a PDF kept outside and linked to
in `literature/sources/` stops nothing: it is kept as the author's own, and where the command
does write under that name, its copy takes the link's place and is never written through it.
**Rejected: refusing every link in the paper's folder**, which a person may have good reason for
among their results and sources.

**No text read as an option.** A text opening with `-` is refused, and so is a file's name.
`impact` hands its commit to git, where `--output=` writes a file, and `audit --against` takes
several values, so that `--lookup` among them would send the paper's references out (round 1 of
#1203).

**Code by a list of names, never by a path.** An agent may read the analysis scripts, to check the
Methods against them, and never the data (Basile, 2026-12-26, "Also the analysis code"). A script
goes to a model's provider, so what is not known to be one stays: `read code` walks the analysis
folder and the figures folder `paper.yaml` names, lists what ends as a script does, in one of the two
still once its links are followed, and gives a script by its name there. The figures' scripts were
added (Basile, 2026-12-28, "Continue as recommended"), since `check` quoted their lines already and
one can estimate what it draws. A figures folder that leads out of the paper is named as left out,
and closes nothing of the analysis. A name that is not on the list is refused in the
same words whether something stands at it or not. A database query, a configuration and a lock file
are on no list. A notebook gives its code cells and its notes: what it printed, a table of patients
for one, its attachments and the pictures in its notes are left out, and one not in the form read
here is refused whole. The keys and passwords `sent/keys.py` recognises are taken out, and then
those of `agent_tools/passwords.py`. They are read for apart, since what `sent/keys.py` finds is a
failure of `check` as well, where a false alarm costs an author's time, and here it costs a line of
a script. So after a name that is a password's and nothing else no value is weighed: what stands
there goes, to the end of the line, but for what is plainly none, a variable called as one or a call
that asks for it. **Rejected: a list of the forms a password is written in**, which was the first
rule: four rounds of #1315 each found more, in SAS, Stata, R and Python. Whether a word there is a
variable is told by its place: in a text, after SAS's `%let`, `libname` and `connect to`, in
Stata's option and macro and after a shell's `--password` stands what was typed, and a variable only
as `&dbpw`, `$pw` or, in a text that is filled, `{pw}`. What fills `pwd=%s` goes, and so do the texts
given to several names of which one is a password's. `LabPass1` ends as the name of a password does; so in code too a word with a
digit in it goes. A default goes, beside a call that asks for the password or on one of its next
lines. `pw`, `pass` and `token` are a survey's weight, an exam and a word of a text as often, and
there a value goes where it is typed, where it mixes letters and digits, and where it is in quotes,
but for a word after `token` or in a list, `assign("pw", "...")`. The rule changes 577 of 3.9
million lines of public Python and R. Where the data's custodian restricts sending, no code is
given: they sign for the paper and its results, and have said nothing of the code. **Rejected: a
path held to the folder**, as the other tools take one, since a data file is in the folder too; and
**leaving out what looks like data**, since a list of what is data misses the format nobody thought
of. The text is given by section from the same command, so that a question about the Methods sends
the Methods; a file that a link leads to out of the manuscript's folder, or to what is no text, is
named and left out. Both are commands, as every tool is, so that the person can see at the terminal
what an agent was given.

**Each tool says what its answer can hold.** A person is asked about each kind of thing before a
model's provider is sent it: the paper, its results, its references, passages of the cited works,
the analysis code, the journal's letter. `Tool.gives` names the kinds, so that a call can be held to
that yes before its command runs. The gates quote what they judge: `check` shows a line of a
figure's script and 140 characters of a reviewer's comment, and a passage. So `check`, `next_step`
and `build_document` name every kind, and so does a tool that says nothing. The data are no kind,
since no yes covers them: `trace_numbers` runs `trace --places-only`, which says of a row that does
not hold its number where it is, while a person's own `trace` quotes the row. `explain` and
`compare` quote whatever file they are handed, and `explain data/reports.csv` prints its rows; so an
argument whose file is quoted is marked, and a caller that sends the answer on asks `values` for
`of_the_text`: the file is then one of the paper's text, or of the copy a round records the journal
received, and no other. `explain_file` is held to that for every agent (Basile, 2026-12-28,
"Continue as recommended"): it says how the paper's own numbers are read, so no other file is its
business, and an agent of `mcp` was shown the rows of whatever table it named. It is a changed
answer for those who use `mcp`, and the refusal says why; the terminal's `explain` is as it was.
**Rejected: holding `mcp`'s other two to it**: `audit_paper` has to read the outputs it is handed,
and `compare_versions` a version that stands anywhere in the folder. Known gaps has the limit.
**Rejected: calling the kinds of an answer after it is made**, from what stands in it, since it
would then be known only once the command had read the letter.

**The person's command first.** A tool waits while `serve` runs a command in the same paper, and
goes after any the person has started meanwhile ("One hold on a paper, for `serve` and `mcp` alike",
in [the page on `serve`](a-command-run-through-serve-is-the-command-line-the-terminal.md)). Past 30
minutes of waiting nothing is run, and the agent is told what is still running.

**A failing check is an answer.** The tool's result holds the exit status and the report. A
command that gives no report is the protocol's error, with what it said.

**The web only when asked.** `gather_sources` copies from Zotero, on this computer. Looking for
a work on the web sends its DOI or another identifier out, so it is an option, off by default.

**What is recorded is checked first.** A value with its quotation, and the passage that supports
a sentence, were YAML written by hand, or by an agent with an editor, and `check` said afterwards
what was wrong with one. `manuscript-guard record` puts the entry through G7 alone before it
writes it (`literature/recording.py`), and refuses one the gate would fail or could not check:
the quotation is in the stored copy, the value in the quotation, the passage in the work, and the
sentence in the manuscript, citing the work. What G7 only warns of is recorded and said. The
entry goes at the end of its file, whose text before it stays as it was. Who judged a passage,
and a value a person read in a source nobody can store, are theirs to write: no option gives
either. `record_value` and `record_passage` run it. What G7 takes as given is held here too. The
citation key is one the folder has a copy under, spelled as the file is, and not the name a copy
is filed under where the work's key is another. The quotation states the value itself, where G7
looks for what is printed of it: a source that says 14 is no source of 14.3, and one that says
14.3, −14 or <14 is no source of 14. `literature/stated.py` lists what may stand on each side of
the number and refuses everything else, since a list of what may not stand there let a wrong number
through for each form nobody had thought of. So a true value in an unusual form may be refused; the
message says to write that entry by hand, where G7 takes it as before. What reads two ways is
refused too: "14 200" is one number or two, but in a table's row, which `--row` or `--column` says;
the power of "3.2 ± 0.4 × 10⁶" is of both its numbers, and neither is recorded without it;
a dash may be a minus, but for a range's between two numbers; and "03/04/2015" is a day of March or
of April. A date is looked for in every form a display may take, so 17 January 2015 can be printed
"2015" from "17 Jan 2015". A copy the ledger
already calls an abstract is written as one, and for a value the answer names the copy and which
of the two it is (rounds 1 to 7 of #1206).

## What verifies it

`tests/test_mcp_server.py` holds each tool to what a client was given before, and starts the
server as Claude Desktop does and speaks to it with the
SDK's own client, as an old client and as a new one. The reading tools leave every file of the
example as it was; a file outside the folder, a link out of it, a link out of a place a tool
writes in, an option a tool does not take and a text opening with `-` are refused; a cancelled call stops its command; and three calls at
once run one after the other. `tests/test_read.py` puts a patient's row in a data file by name, by a
link and outside the folder, in what a notebook printed and in a script's own folder, and a key in a
script, and looks for them in all that `read` prints. `tests/test_tools_give.py` puts a word of its
own in each kind of file of the example, runs each reading tool, and holds what the answer shows to
the kinds the tool names; and asks each tool that quotes a file for a table of patients.
