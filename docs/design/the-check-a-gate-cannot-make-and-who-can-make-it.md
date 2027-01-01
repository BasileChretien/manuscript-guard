# The check a gate cannot make, and who can make it

Every gate here asks a question a machine can settle: is this number the number the analysis
wrote, is this quote in the stored source, is this value in that quote. The question none of them
asks is the one a reader of the source asks — **does the sentence say what the document says**.

That is not a gap in the implementation. It is the boundary of the whole approach. A value can be
right, its quote can be right, the quote can be in the source, and the sentence can still name
the wrong denominator, the wrong subgroup or the wrong year. On the first manuscript written with
this toolkit, that is precisely what happened: a share whose value and quote were both correct,
in a sentence that agreed with the ledger about the wrong denominator, three machine passes clean.
A co-author reading one item against one quote found it.

So the question goes to people. The design problem is that the people who can answer it are
clinicians and pharmacologists, not programmers, and every step between them and the question
loses most of them.

## One file, and nothing else

**Chosen:** `checker build --for "<name>"` writes one self-contained page. Every item, every
sentence, and every piece of evidence is inside that file — images as data URIs, tables and text
excerpts as data. It opens by double-clicking, offline, in any current browser. Nothing is
installed, no
account is made, no network is touched, and the page sends nothing anywhere. A button writes the
answers file; the person sends it back however they already send files.

**Rejected: a page on the project's own site, with a token for each co-author.** It was the first
thing asked for, and it is worse on every axis that matters here.

- A manuscript's unpublished numbers would sit on a public host. A token in a URL is not access
  control: it travels in mail, in browser history and in referrers, and one forward makes the
  numbers public before the paper is.
- Collecting answers needs something that accepts writes. A static page cannot, so it means a
  service, which means an account, a secret and an operator — in a toolkit whose dependencies
  are PyYAML and jsonschema.
- It fails exactly where it is needed: offline, on a hospital network that blocks the host, in a
  mail client that rewrites links.
- The author would maintain it, and an author writing a paper is not an operator of web
  services.

What the page gives up is a return path that needs no action from the person: they must send one
file back. That is a real cost, paid once per person per round, and it buys a round that works on
any machine with a browser.

## The items are found, not written

A project should not have to describe its own paper to get a round started. `checking/produce.py`
reads the files the project already keeps and offers five kinds: values quoted from the
literature, each with the passage it came from; sentences that cite something; the Methods
beside the code their anchors name ("The Methods against the code"); references as
`references.bib` holds them; and the authors. Nothing of this is particular to one paper.

What it cannot offer is a number transcribed from a table in a source document, because only the
project knows that this value came from row 14 of that workbook — that is what its own tracing
records. A project writes those into `checks/items.json`, and they are asked **first**, because a
project that went to the trouble knows what it wants asked first. The pages of a cited work are
the toolkit's own ("The page of the cited work"); a picture of anything else, a scanned table,
goes in that file.

**A group the project fills is the project's, whole.** Not item by item: the two producers key
their ids on different inputs, so the same value gets two ids, nothing deduplicates it, and a
co-author is asked about it twice. The paper this was first run against fills the four groups
it then had itself, with each value traced to a row of a source document the toolkit cannot see;
asking its own version of each beside them would have added a few hundred duplicate questions to
someone's afternoon. So one contributed item in a group takes that whole group, and
`build` prints how many of its own it left out — a thing to notice, rather than to discover from
a co-author. Not `methods`: its items carry G9's code digest, which a project's own could not,
and its answers include `code`, so `checker build` refuses a project's file that declares a
group of that id.

## What the digest covers

Every answer carries the digest of the item as its maker saw it. An answer whose digest no longer
matches is not counted as agreement: the sentence moved after they looked, so their yes is about
text nobody has now, and the item is outstanding again. It is written down all the same, with
the digest they saw, and so is an answer about an item the project no longer has: both count
for nothing, and the note in each is kept, because "the source says 17.4" is worth having
whatever happened to the sentence since (decision 3 of Task 1, 2026-10-28). They were refused
at import before.

The digest therefore covers the words — the title, the facts, each sentence's text and
section, **and the words of each piece of evidence**: a quote's text, a table's cells, an
excerpt's lines, a facts table's rows, and the caption and note that frame them. The evidence
was left out of the first version, on the argument that a page re-rendered larger is the same
page — true of an image and false of words, and applied to both. For the literature group the
evidence *is* the question, "Does the quoted passage say this number?", so a quote replaced
between build and import left a co-author's yes recorded against a sentence they never read.

Deliberately not in it:

- **how a piece of evidence was drawn, or where to look in it.** An image's file, a table's
  outlined cell, an excerpt's line numbers, the substrings highlighted. A page re-rendered
  larger is the same page.
- **where the sentence sits.** The line is how to find it, not what it says, and a manuscript
  gains and loses lines every working day. With the line in the digest, adding one paragraph to
  the Introduction would refuse every answer about every sentence below it, none of which
  changed. That was in the first implementation, and it survived there twice: out of the digest
  in the first fix, and left in a claim item's **identifier**, where it did the same thing by
  another route until a review found it.
- **the question the group asks.** Rewording "Does the quoted passage say this number?" would
  otherwise discard every answer in that group, and the questions are prose about what a group
  is rather than about any one item. The cost is that a group asked a materially different
  question keeps its old answers, and nothing notices.

## Append-only, and a person's name on it

`checks/decisions.csv` is appended to, never rewritten. The question it answers — was this
checked, by whom, and when — is asked months later by whoever is writing to a reviewer, and a
file that gets rewritten cannot answer it. The latest decision by one person for one item counts;
the superseded ones stay and say what changed. Where two people answered the same item
differently, `status` reports it, because a disagreement between two readers of the same source
is itself a finding.

Which decision counts is the latest about the item **as it is now**, where the person gave one,
and otherwise the latest of all (`store._latest`). With stale answers written down, an earlier
round's file imported after this round's would otherwise have taken the place of every current
answer it named, and put those items back in the queue. A "wrong", an "unsure" or a note about
an earlier version, given after the person's answer about this one, counts for nothing and is
listed by `status` as a flag on an earlier version, so that its note is not lost to sight.

An answer the record already holds is not written again (`store._already`): one with the
status, note and digest of the person's latest decision on the item, or, where the page stamped
it with the time it was given, one with the status, note, digest and time of any earlier
decision of theirs on it. The page it came from is not compared: a page rebuilt for the same
person brings back from the browser the answers they gave on the last one, under its own
identifier. So importing a file twice adds nothing, and nor does importing it again after a
later one from the same person, which made its old answer the latest once more (round 1 of
#455). A person who changes their mind back answers at another time, and that is recorded.

## The page of the cited work

The page showed the passage an author copied out and never the work it came from, so a co-author
asked whether the source says it had to find the paper elsewhere (#806). Basile chose, on
2026-11-26, among the cited page as an image with the passage marked, the whole PDF embedded, and
text alone: the image, with the PDF where no image can be drawn.

`produce` writes, for a value quoted from the literature and for a cited sentence, `sources`: the
PDF stored for the work and the passage quoted, or an empty passage where the sentence cites a
work it quotes nothing of. A ledger's quote is looked for in the PDF its entry names, and one
taken from a text copy in the work's own. `sources` holds a path and no picture, is in no item's
digest, and is taken out of the page, so `import` and `status` draw nothing and an answer stands
whatever drew the page. `checking/pages.py` turns it into evidence when a page is written:

- **Where the passage stands** is read from poppler's `pdftotext -bbox-layout`, which gives each
  word's box and is already read for G6 and G14 (`auditing.pdf_layout`). What is compared is the
  letters and digits of the passage and of the page, case, ligatures, hyphens, quotation marks
  and ends of lines folded away, and the points of numbers kept, so that 2.6 is not 26; a passage
  starts and ends at a word's edge, or at the edge of a number's, so that 14 is not found in 114.
  Each piece either side of "[...]" is looked for after the one before it, as G7 looks for them,
  and a passage that runs on over a page's end is found in two parts, nothing between them but
  what the PDF's pages repeat, a running head or foot and a page's number. Pieced together round
  anything else, a source that says 140, or that asks for caution where the passage forbids, was
  shown with the passage outlined in it (rounds 1 and 2 of #898).
- **The page is drawn** by `pdftoppm` as a JPEG at 110 dots an inch, each page once, however many
  items show it; a minute is the limit for one. The passage is outlined by boxes laid over the
  picture, in hundredths of the page, so one picture serves every passage on it. A page turned on
  its side is drawn as it is read while its words are placed as it is set, so it has no boxes.
- **Where the passage's page is not known**, none recorded, too few words, or words the PDF's
  text does not give, as a scan's, the first page is shown, once in an item, and the item says why
  (Basile, 2026-11-30, among that, nothing, and the whole PDF).
- **Without poppler** (none found, Xpdf's `pdftotext`, or a page it does not draw) the PDF itself
  is carried, opened in a tab of its own at the page its text holds the passage on, and the item
  says why. The program is the `pdftoppm` beside the `pdftotext` asked for each word's place
  (`pdf_program.places_program`: the one `MANUSCRIPT_GUARD_POPPLER` names, else the first
  poppler on PATH that runs), else the one on PATH. The words are read by that `pdftotext`
  where it is poppler's, beside the `pdftoppm` or the only one found; else by the one beside the
  `pdftoppm`, else by that `pdftotext` still: Git for Windows puts Xpdf's first on PATH, where
  MiKTeX's poppler has both.
- **A file too large to send.** A page is held under 24 MB, and since `build` writes the pages a
  paper's sources must not stop one from being written. Where they do not fit, the pages are
  drawn at 90 dots an inch, and those that still do not fit are left out, in the order of the
  items, the pages a passage is on before the first pages; each item says its page was left out
  and `checker build` lists the works (Basile, 2026-11-30, among that, refusing the page, and no
  limit). On two of his papers the pages came to 10 MB (37 drawn) and 4 MB (15 drawn).

Only what an item on the page shows is carried: a work no item quotes or cites is not, nor one
whose every item someone has checked already (`already`), and a file outside `literature/`, or the folder a linked
`literature/sources` is, never is. An abstract's PDF is not the work, and no page of it is shown. The page holds copies of paywalled papers, so it says so at its head, `checker build` says the
files are for the co-authors only, and the scaffold's `.gitignore` leaves `checks/check-*.html`
out; in a repository that keeps the copies of cited works out of git, `checker build` names a page
git would take in.

`same_page` compares what is shown of a work by the file's bytes and the passage, and not by the
picture: two versions of poppler draw two pictures of one page, and the register is not to take a
row for that. The comparison draws nothing, since drawing a round's pages takes a minute or two.
So a page written without poppler stays as it is at the next `build` after poppler is installed;
`checker build` writes it anew.

## A page for each author, and whose word an answer is

`checker build --all` writes `checks/check-<name>.html` for every author `authors.yaml` lists,
the corresponding author among them (`--except` leaves one out, `-o` names the folder);
`--for` still writes one page, for an author or for anyone else, and says when the name is no
author's; a family name two authors share names neither, and is refused.

A page's file name is the same in every run. Two names that fold to one, "José García" and
"Jose Garcia", each add six characters of the SHA-256 of the name as written in Unicode's
composed form, `check-jose-garcia-<six hex>.html`: numbered by their order instead, "Jose Garcia"
built alone took the file "José García" had been given in the run before (round 2 of #455).
Whether a name takes the suffix depends on the authors `authors.yaml` lists (and on whom the run
builds for): adding a second author whose name folds to the same file name gives the first
author's next page a new file name. Their answers still match, by the page's identifier; the
old file stays where it is. A file the register says was last built for someone else is not
replaced, compared as the file system compares names (on Windows without case), and `--all`
holds every file it would write to the register before it writes any, so a page found to be
another person's refuses the run before any page is written, and names the file. A page is
written under a temporary name, recorded in the register, and only then given its own, so a register
that cannot be written (open in a spreadsheet) leaves no page to be sent unrecorded; the
temporary file is removed on any failure, and one a failed run left is removed first.

Answers go back to the corresponding author unless `--to` names someone. Each page carries
`person` (name and ORCID iD), a random 128-bit token (`secrets.token_hex(16)`), and the digest
of the items it asks; its header says "Made for NAME. Your answers will carry this
name." The page's identifier digests its items, its person and its token, so no two builds
share one; the browser keeps unsent answers under the first two only, so a page rebuilt with
nothing changed for that person keeps their progress.

Every page built is a row of `checks/bundles.csv`, append-only like the decisions and kept from
an agent's editor by the hooks: when, for whom, the identifier, the token's SHA-256 (never the
token), the digest of the items, how many, and the file, relative to the project where it is
inside it and by its whole path where it is not; and, last, what an approval of the paper given on
it is of ("A co-author approves the paper on their page"). The page writes `checking-answers/4`. `/2`
added the token, the ORCID iD and that digest to what `/1` wrote, and `/3` adds the notes a
co-author wrote on the paper, with what they were made on ("A note on any paragraph", in "A
co-author reads the paper where its checks are"). `/4` adds the approval. All four are read.

**The pages go with the paper (#804).** They existed only where somebody ran `checker build`,
and nothing said so: on a real study (25 and 26 November 2026) a draft could go round the
co-authors without them, or with pages older than it. Basile chose, on 2026-11-26, among a
build that writes them, the stage's move alone, and a reminder: `build` writes them from
internal review on, or at any stage once the project has a `checks/` folder, and `set stage
internal-review` writes them at once (`cli._round_pages`), the same pages `checker build --all`
writes, for every author. A build at drafting makes none, so a draft in progress makes no page
nobody asked for.

Each is written only where it would ask something else than the page that is there: every build
of a page gives it another token and the register another row, and the register is committed
and never rewritten. The page is made, and compared with the one on disk less what is its own
(`bundle.same_page`: its identifier, its token and when it was built), so that evidence that
changed counts, though it is no part of an item's digest; the line a sentence of the manuscript
is on, and the lines a step's code is listed at, do not, which an edit above moves. One the register does not hold is written again,
since its answers would name no page, and one it holds for another person is left, with that
author's page said. A page in `checks/` made with `--title` or `--to` keeps the one given, and
follows the project for the other: the page says which (`chosen`), since one that kept both went
on naming the corresponding author and the title of the day it was made (round 1 of #885). A page
an earlier release built does not say, and follows the project for both. One page that cannot be
written keeps back that one, said, and the others are written. The answers already filed are not
touched.

A build writes none where it is unchecked, its items asking perhaps about a number the next
check fails on; where the document is not to be sent, for a name in a blind review or text its
reader does not see; where it ends in an error; and for `--annotated`. `set stage` runs no gate,
and writes them as the manuscript stands. Neither writes any in CI, where the register is not
kept, so that a page built there would be one no project knows, nor for a LaTeX manuscript,
which the checker does not read yet: both in silence. Anything else that keeps a page from being
written, nothing to ask, no author, a record another program saved in an encoding that does not
read, a file held open, is said, and neither the build nor the setting fails for it.

`checker import --answers a.json b.json ...` takes any number of files and needs no `--for`:
each says whose it is, and is held to the register (Basile's decision 4 (a)):

- a file naming a registered page must carry that page's token, name and ORCID iD. Otherwise it
  is refused with the reason, exit 2, and since every file is read before any is recorded,
  nothing from that import is recorded;
- a `/1` file naming a registered page is refused: no registered page writes one;
- a file naming no registered page, a `/1` file, one built on another clone or one with an
  identifier made up, is recorded under whatever name it gives, and its decisions are
  **claimed**: `import` says so of the file, `status` of each decision, and a later reader can
  tell them from the rest by their page's absence from the register. Nothing holds the name in
  such a file to anything.

Every file is checked whole before any is recorded: a field of the wrong type, an `answers` that
is not a list or an answer that names no item refuses the import (round 1 of #455).

The name is looked up in `authors.yaml` (`checking.people`): by ORCID iD, full name, e-mail
address or family name, compared in Unicode's composed form and without case, so "Example" and
"Ada Example" are one person and a name typed with a combining accent is the name spelt with a
precomposed one. It is recorded as `authors.yaml` writes it, as before this register.

**Two authors whose full names are one name are refused by checker.** Decisions are kept by
person and item, so the two would share every decision: both were recorded as "Wei Zhang", and
one's "wrong" was replaced by the other's "ok" (round 1 of #455). Telling them apart by a key
made of what `authors.yaml` says of them, "Wei Zhang <ORCID iD>" or "Wei Zhang (2)", was tried
and dropped (round 2): an iD corrected, or an author added above them, changes the key, and
would move their decisions in a record that is never rewritten. So `checker build` says "two
authors are named Wei Zhang; checker cannot keep their answers apart; write one of the names in
a form of its own in authors.yaml (a middle initial, say)": `--for` either of them is refused,
`--all` builds for every other author and lists the two as left out, and refuses only where
everyone is a namesake. Whatever names one of them, the full name, one's ORCID iD, one's e-mail
address or the family name, is refused the same way, in `--for` and in an answers file: one's
address resolved to the shared name and merged their decisions (round 3). Decisions recorded
under a name before a second author with that name was added are marked by `status` as
"recorded before this name became shared": whose they are is no longer known. Two authors
given one ORCID iD are a mistake in `authors.yaml`, and `checker build` and `checker import`
refuse to start until it is put right, naming the iD.

A name that is no author's is recorded as given and marked as such. A name that is an author's
given with an ORCID iD that is not theirs, or an author's iD given with another's name, is a
mismatch. In a file from a registered page it is refused, since `authors.yaml` has changed since
the page was built (an iD corrected, say), and the message says to rebuild the page. In any
other file it is recorded as "Name <iD>", apart from the author, claimed, and marked "ORCID
differs".

**What this proves.** The token shows which page a file came from, not who answered. Whoever
holds a page holds its token: a page forwarded is answered by whoever it was forwarded to, and
the corresponding author, who sent every page, holds every token. What it stops is a file that
names a registered page being edited to read as another co-author's, and one page's answers
passed off as another page's or another round's. It does not stop a file that names no
registered page from reading as anyone's: that file is recorded as claimed, under the name it
gives. The name on a decision is a claim, and the register says whether the page it names was
built for that name. Nothing is signed.

An agent's `checker import` is put to the person by the hooks, as an `approve` is (decision
5 (a)): it puts a co-author's name to the answers in a file, and which file is taken as whose
word is the author's call.

**The hook asks unless the command plainly runs no import.** Each round of review of #455 found
another shell form that hid one from a reader of commands: an operator inside quotes, `$(...)`,
`bash -c`, `eval`, a here-string piped to `iex`. So a command that holds a word naming the tool
(`manuscript-guard`, `mguard`, `manuscript_guard`) and the words `checker` and `import`,
anywhere and inside quotes too, is asked, and refused in Codex. The one exception is a command
read cleanly as a POSIX shell reads it and as Windows does (quotes first, then the `;`, `&`, `|`
and line ends outside them; no command substitution, no unclosed quote), in which every word
that says `import` stands in an invocation that is plainly `checker build`, `checker status` or
`checker recap`, the tool its first word, with `import` only as an option's value: `--title "Drug import and
safety"`, `--for import`. Main's pattern asked wherever `checker` and then `import` followed the
tool's name, so this keeps what it asked and asks more.

## The Methods against the code

G9 records that someone read a claim of the Methods against the step it points at; whether the
text describes the code is still a person's to say, and a co-author who wrote or reviewed the
analysis can say it where the author cannot see their own slip. So the toolkit's fifth group,
`methods` (`checking/methods.py`), asks "Does this Methods text describe what this code
does?" (Task 1, PR 2, 2026-10-28).

**What an item is.** Exactly a claim of `gates/methods.anchored`, one item each: anchors side by
side claim one text, and that text is one item showing every step it points at. A claim naming
a step the run never recorded is not sent, nor one that claims no text, and `build` prints a
line for each. Under decision 2 (a), each **open** paragraph is an item too, saying "no code is
linked to this text": a paragraph G9 itself reads as the Methods' and that holds no anchor,
which is G9's own list of them (`anchored`'s second half, what `methods --explain` lists as
`open`). That is a paragraph under a heading `classify.is_methods` reads as the Methods, in
the main text or the supplement, other than a table, a figure placed by its binding, a fenced
listing or a fenced div. A paragraph with no anchor outside the Methods is no item.

**What it shows.** The claim, its values filled in and marked, its section the file's path
under `manuscript/`, so a supplement's Methods say they are the supplement's. The facts: the
steps, each step's script and code digest, and each `results.` value the claim binds with its
value as printed. The evidence: a new kind, `code`, numbered lines with no highlighting,
read from the script on disk: the step's body, and for a Python script each function the run
followed into, as its own block, found with `ast`; R gives the body only. Where the script's
digest is not the one its fragment recorded, each block and `build` say the code shown may not
be what ran, and a fragment that records no digest of its script is said by both to leave it
unknown, and one whose script is not there is said by `build`. The Methods are read strictly,
as G9 reads them, with the results they bind: a manuscript file that is not UTF-8, or a results
file that does not parse, leaves the group out of the round, and every verb names the file,
while the other groups, which read neither so, are sent; `import` refuses the group's answers
with that reason. **Not shown**: how the pair stands in `methods.lock`, which would answer for the
co-author before they read anything.

**The identifier and the digest.** The identifier is the file under `manuscript/`, the steps
joined by `+`, and the claim's place among the claims of the same steps in that file, an open
paragraph's among the open paragraphs (its steps none): not the words. The items stand in the
order the documents print the files, the main text's then the supplement's, and in each file
by line, claims and open paragraphs alike. An edited claim then
stales its answers, which keep their notes and are asked again, rather than orphaning them.
Under decision 1 (a) the digest holds the code as G9's digest of it read as code, among the
facts; a `code` block's lines, its note and its line numbers are outside it
(`items._words_of`), so a comment edited, a call re-wrapped or a line added above the step,
with the run made again, keeps every answer. Only the methods group's: a project's own `code`
block carries no code digest, and its lines are in its digest as an excerpt's are.
`Step.where`'s lines are for that reason not
among the facts: the page shows them from the block. The values are in it twice, in the
sentence and in the facts, so a value printed otherwise stales the claims that bind it.

**The answers.** A group may list its own (`answers` in the schema, each a status and its
button's words); the methods group lists "Text matches the code" (`ok`), "Text needs
changing" (`wrong`), "Code needs changing" (`code`) and "Not sure" (`unsure`). The page draws
its bar from the item's group, Y, N, C and U, and a key answers only with a status the group
lists. `code` is refused at import outside a group that lists it, with the reason; an answer
about an item the project no longer has is written down with `ok`, `wrong` or `unsure`, as
before, and refused with `code`, since its group cannot be known. Every answer but `ok` asks
for a note, on the page and at import, which refuses one without, naming the item. A group may
not list a status twice. `checker build` refuses a project's items file that declares a group
`methods`, which would send the project's items under the toolkit's question and none of the
toolkit's; `import` and `status` read it as before (Known gaps says how to move). `decisions.csv` keeps its nine columns: `code` is a status like
the rest. `status` lists a `code` with the `wrong` and the `unsure`.

**Tests.** `tests/test_properties.py` holds over generated Methods (`method_claims`, reading
`checker methods`) that each claim is one item with its text, that a value printed otherwise
changes the digests of exactly the items binding it, and that an edit to one item's words keeps
every identifier and changes that item's digest alone; an identifier keyed on the text, and a
digest without the bound values, each fail it.

## The recap, and what its chain can show

`checker recap` writes `checks/recap.md` (decision 8 (a) of Task 1) from the record, the
register and the items as the project has them now (`checking/recap.py`, Task 1, PR 3). It is
the page to read after a round, and the one a journal's question "did the co-authors check
this" is answered from:

- **the changes asked for in the manuscript**: each current `wrong`, with the item, the
  co-author, when, their note, and each sentence the item stands in, by file and line;
- **the changes asked for in the code**: each current `code`, with the steps, where the text
  stands, the co-author, when and the note; and below, the steps of the analysis no Methods
  text points at, as G9's `method-step-undescribed` finds them;
- **what is still open**: each current `unsure`, and each item two people answered otherwise;
- **what was said of a version of an item that is gone**: the answers recorded with the digest
  their maker saw, about an item that has changed since or that the project no longer has, and
  the flags given after an answer about this version. They count for nothing, and their notes
  are here (decision 3 (a));
- **what each co-author checked**: a row for each author, in the order `authors.yaml` gives,
  then each other name the record holds, as it writes it (two spellings of one name are two
  rows, as `checker status` counts them), with their current answers by status, their answers
  about an earlier version, and how many current answers are **claimed**, from no page built
  for them;
- **the verification, item by item**: a row for each literature value, cited sentence and
  Methods item, and for each item of a group a project contributes: its digest, who verified it
  (a current `ok`, marked "claimed" where its page is not in the register), who flagged it,
  who answered an earlier version only, and for a Methods item how its pairs stand in
  `methods.lock` ("on 2026-10-22", "code changed since ...", "text changed since ...",
  "never", or "no code is linked" for an open paragraph). The references and the authors are a
  line each of counts (decision 6 (a)): verified, flagged, not answered.

Its last section holds the document digest of the manuscript (`gates.review.document_digest`:
the prose, the results, the ledger, the attested values and the references, as `approve` and
`build` take it; the attested values are named only where the paper has one), the
number of rows of `checks/decisions.csv` and the head of a chain over them, the earlier recap's
row count and head, with whether the record's first rows still give it, and a **root digest**:
the SHA-256 of the canonical JSON of the two tables, the counts, the manuscript's digest and the
chain head. Nothing in it says when it was written, so a recap made again of the same record and
the same manuscript is the same bytes. A recap from before the digest held the attested values
may be in a journal's pack, and its last section does not name them: `--check` makes it again
without them and, where the paper has one, says so (round 1 of #1389).

**The chain.** h0 is the SHA-256 of `manuscript-guard/decisions-chain/1`. Each next head is the
SHA-256 of the head before it, in hex, followed by the canonical JSON of one row: the row as the
CSV reader gives it, every cell under its column, the columns as the header line writes them and
a cell past the last column under `+`, the keys sorted, UTF-8, no spaces. Every row is in it,
one with no id among them, which `read_decisions` passes over. The chain is computed whenever it
is wanted and stored nowhere but in a recap: `decisions.csv` keeps its nine columns.

**The earlier recap.** A recap names the one it replaces: the row count and head that
`checks/recap.md` recorded, and whether the first that many rows of the record still give that
head. Made again of a record that has not changed, it names the one that recap named, so that
running it twice changes nothing. A record whose first rows no longer give the earlier head is
said by `checker recap` and written into the recap, and not refused: the recap is the record of
it, and `--check` against a copy kept elsewhere is what fails.

**`checker recap --check [file]`** reads a recap (`checks/recap.md` unless a file is named: the
pack's copy, or one kept in git; a relative file is read under the project, whatever folder
the command runs in, where `--items` is read from the working folder as before; a folder is
refused with a message, since the project is named before `--check`), makes it again from the record and the manuscript as they are,
naming the earlier recap the file names, and compares the two byte for byte. The same: exit 0,
with the row count, the head and the root digest. Otherwise exit 1, naming the first line that
differs, as the file has it and as it is made now, and what the file's footer says of the
difference: the manuscript has changed since; rows were added to the record since and its first
are the ones the recap was made from, so the recap is to be made again; or the first rows of the
record do not give the head the recap records, so a row among them was edited, deleted or moved.
A file that is not there, or cannot be read, is exit 2. `--check` writes nothing. Either way it
says that the line naming the earlier recap was read from the file and not verified: it is
taken as the file gives it (round 1 of #465), since nothing outside the file holds it.

**What this shows, and what it does not.** The recap is tamper-evident by a hash chain, unsigned,
and it says so in those words. Held to a head recorded elsewhere, an earlier recap kept in git,
the copy in a submission pack or a digest quoted in a message, it shows a hand edit of any
line of the recap but the one naming the earlier recap, and a row of the record edited,
deleted or moved. It does not show a rewrite: someone who
can write to the record and to every copy of the head can make them agree, since nothing in the
chain is secret. Nothing in it is signed, and it is never called certified. A name on a decision
is the answers file's claim, as before: a page's token shows which page answers came from, not
who answered. `checks/recap.md` is kept from an agent's editor by the hooks, as the record and
the register are, so that an agent cannot write one by hand; `checker recap` is among the verbs
the hook reads as plainly no import.

**At submission** (decision 7 (a)): `submit` writes `coauthor-verification.md` into the pack
where the project has a `checks/decisions.csv`: the publisher's copy of the recap, titled
"Co-author verification", with the statement above, the two tables and the counts, and the same
last section, and without the co-authors' notes, which are the authors' working and not the
journal's. It names the earlier recap `checks/recap.md` names, so `checker recap --check
build/submission/coauthor-verification.md` holds the pack's copy to the record. And it warns,
`coauthor-flag-open`, of each current `wrong` or `code` that is still the latest answer of the
person who gave it, with the note: any later answer of theirs about the item as it is now
takes its place and closes it, an `ok`, or an `unsure`, which leaves the item under "Still
open" in the recap; and so does an edit to the item, which makes the flag about an earlier
version. It does not
refuse: whether to send with a co-author's flag open is the corresponding author's call, as an
approval missing is. The warnings need the record and the items only, so they are said where
the copy cannot be made, a register a spreadsheet re-saved, say, beside the note saying why. No gate of `check` changes. A LaTeX manuscript, which `checker` refuses, is
packed without the file, and `submit` says so.

**Tests.** `tests/test_checking.py` holds that a recap made twice is the same bytes, that
`--check` names the first line where a row of the record was edited or deleted or two were
swapped, says rows were added where they were and that the earlier recap's line is
unverified, refuses a folder and reads a relative file under the project, that the earlier recap is named and held, that
stale answers' notes reach it, that a claimed answer is marked, and its wording.
`tests/test_corruption.py` holds a recap edited by hand and `submit` with a flag open.
`tests/test_properties.py` holds over generated records (`decision_records`) that each row reads
back as it was written and that a row edited, deleted or swapped anywhere gives another head; a
chain that passes over a row with no id fails it.

## Nothing in it belongs to a vendor

The file is a page, the answers are JSON, the record is a CSV. No model, no provider and no agent
tool appears anywhere in the path, and none is needed to run a round. That is deliberate: a
co-author's reading is the one part of this toolkit that must not depend on anyone's subscription.
