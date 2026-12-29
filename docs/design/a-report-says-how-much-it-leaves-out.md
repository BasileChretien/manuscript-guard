# A report says how much it leaves out

A gate quotes what it judges. `check` gives 140 characters of a reviewer's comment that has no
answer, and the line of a figure's script where a number is typed. The model of the desktop app's
assistant may read the paper, and the journal's letter or the analysis code only once the person has
agreed to send them ([What the assistant may send is agreed to
once](what-the-assistant-may-send-is-agreed-to-once.md)). Held to that by the kinds a tool can give,
`check` and `next` were shut to it for the whole of a revision, which is when it is asked most.

## Basile's answer of 2026-12-28

Where the letter or the code was not agreed to, the check leaves out the findings that quote them,
and says how many. **Rejected: refusing the whole check**, as before, and **each such finding with its
words taken out**, which says as little and is more to read.

`check` and `next` take `--leave-out letter` and `--leave-out code`. The rule stands where the
findings are made, so whoever calls the command is held to the same one. A yes for the letter is for
one round, so `--keep-round N` names a round whose letter may be shown. It lists what may be shown and
not what may not: a round that comes while the check runs is left out.

## By where the words come from

**Never by what they look like**, since a message can quote a comment in any words. Every finding of
G13 is of the letter, and so is one placed at a file under `revision/`, G2's of a number typed in an
answer for one. A finding placed at a script is of the code. So a code nobody has thought of is left
out, and what may be shown is a list: seven codes that name a script or a file of a round and say
nothing of what stands in it, `script-newer` for one (`left_out.ABOUT_THE_FILE`). **Rejected: a mark on
each finding, set where it is made**: a finding added without one would be shown.

G9 places what it says of the whole analysis at `methods.lock`, which is no script, so that is shown.
A step marked with `code_step()` is named there by its file and lines, without its function, whose name
is a word of the script.

The round is that of the file, or the number the sentence was made with (`said`), never one read in
its words. Where neither tells, the finding is shown only if every round may be.

A gate that could not run says why, and its error can quote what it was reading: the line of a round's
note that is no YAML. That finding is placed at no file, so it goes by the files its gate opens
(`left_out.READS`). `tests/test_left_out.py` watches which gate opens a script or a file of a round,
and fails where the list is not that.

## Nothing passes for being left out

The exit status, `ok` and the counts are those of the whole paper. `check` gives `left_out`: how many
findings are not there, by kind and severity, and its text says the same in a line. Each finding that is
given keeps the key it has in the whole report. `next` decides on all of them, and puts "not shown: it
quotes the journal's letter or an answer to it" where such a finding's message would stand: with those
findings gone it would say that nothing fails, and offer the next stage.

`build` has no such option. It says why it built nothing in the same findings, but the assistant does
not run it.

## What verifies it

`tests/test_left_out.py` checks the paper of `tests/test_tools_give.py`, which has a word of its own in
each kind of file, with a second round and a script that loads a package: the words are in the whole
report and not in the one asked for, for each kind and each round; and each finding is there as it was,
or counted. The other tests hold a round that cannot be read, a gate that stops, and codes that do not
exist.
