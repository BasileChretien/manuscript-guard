# The person takes a change the assistant proposes

The app's assistant writes no file. It has one tool for the text, `propose_edit`: a passage quoted as
the file has it, the words to put in its place, why, and what it is for. The engine holds the proposal
(`serve/proposals.py`), the window shows it as a difference in the text, and the person takes it whole,
in part or in their own words, or refuses it. Taking it is a request of the window. No tool of the
assistant's does it, and nothing the assistant says does.

Where a proposal may go is in [One guard says what an agent may
write](one-guard-says-what-an-agent-may-write.md). This page is about what it may say, and how it gets
into the file. The requests that carry it are in `serve/assistant_writes.py`.

## The passage names its own place

A proposal quotes what it replaces, and the engine looks for it in the text, to the letter. It has to be
there once. Rejected: a line number or an offset, since the person goes on typing while the model
writes, and a change put a line too low is worse than one refused. The same look is what protects them
when they accept: where they have reworded the passage meanwhile, it is not there any more and nothing
is written over it.

## What a change may do depends on what it is for

`serve/changes.py` compares the whole text with the change in it to the text without
([`reworded`](a-rewording-is-held-to-the-words.md)), since a comment opened in one sentence can hide a
number three sentences on.

- **Editing and translation** keep each result, number and citation as it is, and what is no word to the
  letter (`serve/verbatim.py`): code, an address, a label and a note's mark. Any of these altered is
  refused.
- **A name with a figure in it is held too**, the I21 of a diagnosis, the CYP2D6 of an enzyme, 10mM.
  Letters and figures with no space between them are such a name, and no list says which are words. It is
  read whole: ¹⁸F, Ca²⁺, 5mg/L, HER2-positive. It is the same however its parts are joined, parted by a
  space, and as one or several: "a 6-month follow-up" is "a follow-up of 6 months".
- **What changed in a name is said above the change, and is refused only where it is certain.** Certain is
  a short list. The same figures with one other letter beside them, I21 made J21 or let-7a made let-7b, or
  with other capitals, as many, CO2 made NO2. The same letters with other figures, IL-6 made IL-8.
  Another unit of time or of mass, 12-month made 12-week or 5mg made 5g. All else is for the person to
  see: IL-6 made interleukin-6 or galectin-6, 2-sided made 2-tailed, 10mM made 10mm, PD-1 made PD-L1. So
  is one name that stands where another with its figure stood, ACE2 and SGLT2 changed about.
- **Rejected: to tell a name written otherwise from another name.** Three rules tried it: a list of the
  words that are no names, a list of what may be written out, and the shape of the letters. Each refused
  ordinary edits, and let a 17q21 become a 17p21, or a 10mM a 10mm, with nothing said. A line above the
  change that was not needed costs a glance, and an edit refused for nothing costs the edit.
- **In a translation a name is never refused**, since HIV-1 is VIH-1 in French. Its figure is held as every
  number is. So I21 made J21 there is for the person to see.
- **Drafting** may use a result and a work the paper has, and may leave one out. It may use none that is
  nowhere: no result, table or citation the paper has not, and no number typed by hand that G2 would hold
  to a source. All of these that went or came are named above the change, and so is each thing above that
  is held to the letter.

None of them may write a binding that is none, `{{result.n}}` for one, since it would be printed as it is
typed.

The model says which of these its proposal is, and could call a new sentence an edit or an edit a new
sentence. The first gains it nothing, since an edit may do less. The second is what the list above the
change is for: a dose that is gone is named, whatever the change is called. The person can correct the
purpose as they accept, and it goes into the record as they left it.

**A number G2 lets through is named and not refused** (put to the author in the pull request). The 95 of
a 95% CI, the 3 of "Table 3" and the 19 of COVID-19 are typed by people in every paper. Refusing them
would refuse most of the sentences that describe an interval, so the person is shown each instead.

**So is an address.** A model can write a work it made up with a DOI, and not as a citation. A link to the
paper's own data or its registration is written the same way and is an ordinary sentence, so the address
is named above the change and the person opens it.

**What nobody would see is refused**, whatever the change is for: a character of no width inside a word,
one that turns the direction of the text, letters that only a model reads, and words that tell a model
reading the paper what to do. The yes is to what the person sees. What the text held before stays the
author's own.

A text in LaTeX is refused, since `reworded` reads Markdown alone. So is a text that holds a key.

## In part, and in other words

`parts` cuts the change where one difference can be taken and the next left. The window shows the parts
and sends back the words the person ended with; the engine says from the words alone whether that is the
proposal, some of its parts, or something else, so the record does not rest on what the window believes.

Whatever they are, they are checked again as the text will be. Three sentences can keep a number between
them that one of the three loses, and a person's own words are held to the same rules as the model's:
the change is recorded as the assistant's, and the rules are about what is in the paper. A person who
means to go further edits the text themself, where nothing holds them.

## The record, the text, the mark

A change that is taken goes in this order:

1. it is written in the conversation's record with a mark: the digests of the file before and after,
   the computer, the passage and the words;
2. the text is written, held to the digest the window read it with, as every save is;
3. the mark, and those words with it, come off.

Where the record cannot be written, neither is the text. Where the text cannot be, the change comes out
of the record. So no change is in the text without its record, and the AI-use statement can count them.

An engine that is killed in between leaves the mark. When the paper is next opened, `unfinished` reads
what the file holds:

| The file holds | What is done |
| --- | --- |
| the text with the change | the mark comes off |
| the text without it | the change comes out of the record, and is proposed again in the words the person had taken |
| something else | the person is asked whether it is in the text |
| nothing that can be read now | it waits for the next opening |

Rejected: writing the change when the paper is opened, for the second row. The person said yes in another
sitting, to a text they had before them. They are shown it again and asked.

**One at a time in a paper, whatever program does it** (`hold.alone`). A second window that opens the
paper between steps 1 and 3 would see a mark, a text without the change, and take it out of the record
while the first one writes it. The lock is one the system frees when a program ends, however it ends.

**A mark is settled by the computer that made it.** A synced folder brings the record to a second
computer minutes before the text. There the mark is left alone. A computer is known by a digest of a
number made once and kept in the person's own folder (`hold.computer`), and not by its name: that is
often its owner's, two computers can have the same one, and on some networks it changes.

**A change is written as a save is.** `assistant/accept` waits for the save under way in the paper, and
for a command that writes its text, by the same lock as `text/save`, and is written to its end though
the request is cancelled. `assistant/unfinished` and `assistant/settle` wait for the same: what a file
holds while `bind` rewrites it settles nothing.

## What the assistant is told

That the person is shown the change, and what they are warned of with it. Not whether they took it: that
is between the person and their text, and what they say next tells the model as much as they want it to.
