# Review panels: the record is the contract

Every other gate checks a property of the text. G11 checks that somebody competent
disagreed with it, or failed to, on the record.

The unit is a **review record**, not an agent. A model can produce one in minutes, a
co-author can write one by hand, and the gate treats them identically — which is what keeps
the toolkit usable by someone who has never run an agent. Agents are one way to fill the
records, not the mechanism.

Two choices carry most of the value:

**The panel is written down, with reasons.** A panel's composition decides what it can see;
three methodologists will not notice that the clinical framing is wrong. Recording who was
asked and why makes the gaps visible while there is still time to fill them. Composition is
derived per paper from the design, the reporting guideline and the target journal.

**The second panel is blinded by default.** A second round that reads the first round's
findings inherits its sense of what matters, and the errors worth catching in round two are
exactly the ones round one was not looking for. An unblinded later round warns.

**Severity depends on what is being built.** An author mid-draft must be able to produce a
document to read, so ordinary builds warn. `--submission` raises every review warning to a
failure: the version that goes to a journal should not carry unanswered major findings.
That flag is the only place in the toolkit where a gate's severity is contextual, and it
exists because the alternative — blocking every build on a complete two-round review — would
make the gate something to switch off.

**An override is a legitimate answer.** A major finding needs a resolution saying what was
done, or an `overridden` saying why it was not. Recording the reason turns it from an
oversight into a decision, and it is the thing you want when a real reviewer asks the same
question. Silence is the only unacceptable answer.

`review --answer` writes either answer into the record, since typing YAML under the right finding
is no task for an author who writes no code (`answering/finding.py`). It changes the four fields
of one finding and refuses where the file would read back as anything else, as `respond --point`
does for a round. Three choices are its own. **To leave a finding takes an author's name**, held
to `authors.yaml`: the schema lets `overridden` stand with nobody's, and the submission pack's
manifest lists each override, so a reader of the pack should see whose it was. **What was done
takes no name**, because the record has no field for one and the manuscript shows it. And **a hook
asks before an agent runs it with `--leave`** and not with `--done`, as it does for
`references --refuse`: only the first says that a person decided. The answer that `import` wrote
for a wording taken in Word is not replaced, because the statement on how AI was used counts
suggested wordings by it.

`review --panel` says who reads a round before it has run, and changes that one reviewer at a time
(`panel/composed.py`), since a panel is chosen before anything is sent and an author who writes no
code could only take the engine's own. Four choices are its own. **With nothing chosen it says what
`--run` would ask**, the engine's own reviewers in rounds one and two, so that nobody is shown one
panel while another is sent; `--from before` is there for who wants the same reviewers again.
**What a reader was asked stays once they have read**, because a reading answers the words it was
given, and nothing in it would show that they were changed. The rule holds from the file being
there, whether or not G11 counts it. **A new round takes the readers of the one before with its
reviewers**: they are the people and the models the authors chose, and they are shown. And **the
panel's own digest of the manuscript is left out**, since a panel may be written days before its
round is read, and each reading has the digest of what it read.

**What a reader wrote is sealed.** Answering a finding is the author's edit; what the reader
wrote is not. Until 2026-10-14 nothing held that line: the header of a filed reading said
"Nothing else here is yours to edit", and turning a `major` into `minor`, rewording a finding
or deleting it made it stop binding, with nothing in `check` to say so. A reading now carries
`reading_sha256`, a digest over the verdict, the summary, the rejection tests and each
finding's `id`, `severity`, `where` and `finding`, and its `ask`, `edits` and `quote` where
it has them, with the record's `quotes` where it has one, serialised as a co-author item
is. The
answers (`resolution`, `resolved_on`, `overridden`) are not in it, and neither is
`file_sha256`, which the review-panel skill tells a reader to trim to the files they read.
G11 computes it again and reports `reading-altered` where it differs, as it reports the rest
of a round: a warning while drafting, a failure at submission. `review --run` seals each
reading it files. A record started by `review --record` has no findings yet when it is
written, so `review --seal <reviewer> --round <n>` seals it once they are typed in: it adds
the one line at the end and changes nothing else in the file, and it will not seal a reading
twice. A reading with a major finding and no seal, and any reading `review --run` filed
without one, is `reading-unsealed`, a warning and never more, because every record written
before 2026-10-14 is unsealed. The author chose the sealing step over writing the hand-filed
case down as a gap. The example's thirteen records were sealed with the command when it was
added.

**A person's reading can come whole** (`review --finished`, and `reading/finish` of `serve`;
`finished_reading`). Between the two commands above somebody types YAML, which the desktop app's
readers do not, and an unsealed reading can be softened meanwhile. So a program holds the reading
until its reader says it is finished and gives it once, and the record is the one the two
commands write; a test files one reading both ways and compares them. Three choices:

- **It carries the digest of what its reader was shown, and another text is refused.** Filed
  with the old digest the reading would be stale from the start, and would have used the one
  reading a reader has in a round. Filed with the new one it would claim a text they did not see.
- **It comes as a document.** Its words in a command line could be read by any other program of
  the computer, and Windows ends one at 32,767 characters. No message repeats a word of it, but
  for a file that is no YAML, whose line is shown to whoever typed it.
- **A quote that is not found, or is too short, is filed and said**, as at the seal. Nothing can
  be put right after that, so the caller can ask first what would be found (`--dry-run`, `look`).

Editing the manuscript marks the reviews stale, which is correct: a review of the old
Results is not a review of the new ones. **What it marks stale is scoped to what each
reviewer read.** The first version hashed every byte of every manuscript file together, so
fixing a typo in the Discussion voided both completed rounds, including the
biostatistician's read of the Methods — and since `review-stale` is a hard failure at
submission, the harshest check in the toolkit fired at the moment an author is copy-editing.
A record may now carry `file_sha256`, the files it actually read, from `manuscript-guard
review --files`; it goes stale when one of those moves, and the finding names the file. A
record without the key means the whole manuscript, so older records keep the behaviour their
writer intended.

That scoping is only honest because of its companion, `review-uncovered`: a round is
incomplete while some manuscript file is on nobody's list. Without it, trimming the map
would have been a way to review the Methods and pass — the same fix-opens-the-next-hole
pattern that three review rounds kept finding, so the two landed together.

**A revision is answered by a further round, which supersedes the rounds before it.**
`review --record` will not re-stamp a record, because the digest is the only thing
separating "somebody read this version" from "somebody read a version", and it tells the
author to record the new reading as a further round instead. Until 2026-09-24 that advice
led nowhere: the earlier records stayed `review-stale`, and a file added in revision left
every earlier round `review-uncovered`, so `check --submission` could pass only after
somebody hand-edited a digest or deleted a round. Now, once a later round is complete and
current, each earlier round that is stale or uncovered is reported as `review-superseded`,
an INFO naming the round that superseded it. It still counts towards `rounds_required`,
because it was a complete reading of the paper it read, and its unanswered major findings
still fail the submission: history is not absolution. A round that never finished is not
rescued, since a missing record is a remit nobody answered, whenever that was. The author
chose this over the alternatives: re-reading every round after every change (the strongest
guarantee, and the one most likely to be switched off), superseding only across a journal's
revision round (which left copy-edits before the first submission at the same dead end), and
no change.

**One file is the panel of a round.** It is `panel-<n>.yaml`, with n from 1 and no zero before it,
so that the number leads to the file (`gates/panel_names.py`). The check used to take any name that
held a number: `panel-01.yaml` beside `panel-1.yaml` was round 1 twice, and `panel--1.yaml` round -1.
What goes from the number to the file read `panel-1.yaml` alone, so with the authors' panel in
`panel-01.yaml` a run asked the engine's own reviewers in place of theirs. Any other name is now no
round, and is said with the name to give the file (`panel-misnamed`; `design-panel-misnamed` of the
plan's). One that gives a number is a failure at submission, because what it lists and what was
found in its round are then held to nothing. One that gives none (`panel-1-copy.yaml`) was never
read and may be a copy, so it stays a warning. Where the file may hold the panel of the round that a
run is for, the run sends nothing, and `review --panel` stops with it.

**A remit can be read by several readers.** One reviewer had one record a round, so a remit
could be read once. A panel read by models from several providers has several readings of
each remit, and a co-author may read a remit a model also read. Each reading is a record of
its own, `review/round-N/<reviewer>.<reader>.yaml`, beside the plain `<reviewer>.yaml`; a
reviewer's id cannot hold a dot, so the first dot ends it. The record says the same `reader`
inside. Nothing is merged into one file, because a record several writers append to is a
record that can be re-stamped.

**The panel says who reads, and is held to it.** A reviewer's entry lists the `readers`
asked to read the remit, and G11 wants a reading from every one of them: `reading-missing`
leaves the round unfinished. With every model reading every remit, one provider failing
must not leave a round that looks complete, and this is what lets the readings that did
arrive be filed: the round is visibly incomplete until the missing reader reports or is
taken out of the panel, which is a decision somebody made and the file records. The author
chose this over two alternatives. Counting a remit as read once anybody had read it passes
a round two of three models answered. Filing nothing unless every call succeeded throws
away replies already paid for. A panel that names no readers needs one reading, the
reviewer's plain record, which is how every round written before this is read; the
example's two rounds give the same findings as they did, which is none. What is new for
them is a count of readings in the report and the list of who read what in
`manuscript-guard review`.

**And only the readers the panel names are read.** A file `<reviewer>.<reader>.yaml` is a
reading if the panel lists that reader for that reviewer, and nothing else beside a record
is one. `review --record <reviewer> --reading <reader>` lists the reader when it files the
reading, the way `--record` puts a reviewer on the panel. The first two versions of this
decided from a file's contents whether it was a reading, and two review rounds each found
one that dropped out of a round without a failure. A reading whose author answered a
finding with `resolution: Fixed: it now says reporting`, which is not YAML, was taken for a
note: a warning, and its other major finding stopped binding. With that fixed by looking
for a `reader:` line, one saved again in UTF-16 was taken for a note, and so was one with
the key quoted. In the other direction, a note in another code page that the gate had no
business opening took it down. The author chose to stop guessing over two alternatives:
patching each shape as it was found, and treating every such file as a reading, which
would have failed a submission over a copy kept in the round. So:

- A file under a name the panel asks for is that reader's reading, whatever it holds. It
  must parse (`reading-unreadable` if not, a failure at every stage like any malformed
  record), fit the schema, and say inside the reader, the reviewer and the round its place
  says (`reading-misfiled`). Until it does, the round is unfinished.
- Any other file beside a record is not opened. It is reported as `reading-unnamed`, a
  warning at every stage, with how to make it count. `biostatistician.old.yaml`, a note in
  UTF-16, a folder: none can fail a submission or take the gate down, as none could before
  readings had names.
- The reviewer's plain record is the reading nobody named, and answers for no named reader
  whatever it says inside.

The cost is the one case the warning is for: a reading put beside a record by hand, with
its reader not in the panel, is not counted until somebody adds the reader.

**A reader is known by the name that names its file.** A reader's name becomes part of a
file name with its letters, digits and the marks that belong to them kept, in any script,
lower-cased and composed, and every run of anything else as one hyphen. That form is how
the gate recognises a reader, so the panel's `Dr. Tanaka` and a reading filed as
`Dr Tanaka` are one reader; matched letter for letter, the gate asked for a file that
existed and `review --record` refused to write it. The marks are kept because in scripts
that write a vowel as a mark on its consonant two names can differ in nothing else, and
with them dropped Reena and Raina were one file. The name is composed because some file
systems store an accented letter as the letter and its mark, and the same reader has to be
the same file wherever the project is checked out. Two readers of one remit whose names
still make one file name are `duplicate-reader`: one file cannot hold two readings. A name
with no letter or digit names no file, and is refused where it is typed and reported where
a panel holds one.

**Any reader can raise a finding, and nobody's reading answers another's.** Every reading
is judged as a record always was: stale when a file it read changes, counted for coverage,
and each unanswered major finding blocks a submission, with the reader who raised it named.
The gate does not match similar findings across readers. Two models saying the same thing
in different words are two findings to answer, and deciding they are one is a judgement the
author makes in the resolution.

**The strictest verdict is reported and decides nothing.** `manuscript-guard review` lists
who read each remit, what each concluded and the round's strictest verdict. G11 has never
decided anything on a verdict, and still does not: a record cannot be re-stamped, so a
verdict could be cleared only by a further round, and what an author can act on is a
finding.

**What a model's reading may keep.** A record may carry `provenance`: the provider, the
model as asked for and as the provider named it, the host, the SHA-256 of the request body,
the provider's response identifier, how the reply ended, the token counts and the version
of this tool. The schema refuses any other field there, so nothing has a place to put a
key, a header or the prompt's text. What goes into the fields the provider words (its name
for the model, its response identifier, its reason for stopping) is for whatever writes the
record to clean. `rejection_tests` records what the reader decided would have to be true
to reject, and what the manuscript showed. The gate reads neither.

The worked example carries a real two-round panel. Round one found that the paper had no
case definition, no mention of duplicate records, and no contingency table for a result that
was a single ratio; all three were fixed, and the manuscript is better for it. Round two,
blinded and differently composed, found the remaining soft spots. Two findings are recorded
as deliberate overrides rather than fixed, because the honest answer was that the synthetic
data do not support what the reviewer wanted.
