# One reading of somebody else's paper by a model that runs here

Designed 2026-12-31, and built in two pull requests (#1384, #1386). A journal sends a paper in
confidence, and it lies in
[a folder that says so](somebody-else-s-paper-is-in-a-folder-that-says-so.md), which no model is
given. Basile decided on 2026-12-30, for release 0.3 of the desktop app, that one kind of model may
read it all the same: one that Ollama runs on the person's own computer. It lists its points and
drafts the report. He was told that many journals forbid it, so it is off until the person says
that this journal allows it. This page is the engine's half (R3 of the app's list).

The review panel cannot do this. It needs a project, it takes any provider, and in a marked folder
it is refused whatever model is named. That stays.

## What Ollama does, read before this was designed

From its documentation and its source on 2026-12-31. None of it was tried here, since this work asks
no model.

- **What becomes of a text that is too long is not the same in every version.** By the source it is
  cut where the request says nothing about it, and the answer does not tell. A try for the
  [journal's rules](a-journal-s-rule-is-proposed-from-its-page-and-confirmed.md) got a refusal from
  0.40.26 instead. A request to Ollama's own address (`/api/chat`) can say `truncate: false` and
  `shift: false`, and is then refused with HTTP 400. Both words came in October 2025. An older
  Ollama does not know them, and does not say so.
- **A name that ends in `:local` asks for a model that runs here.** Ollama takes the ending off,
  and answers "not found" where the model is one it passes on. An older one finds no such name.
- **A request can set how much the model holds at once** (`num_ctx`), and `/api/show` says how much
  it can hold at most. Where nothing sets it, a small computer gets 4,096 tokens. A paper has more.
- **Ollama can keep on the disk what a model read.** Its MLX engine does, for a day after the last
  use, unless `OLLAMA_KV_CACHE_DISK_SIZE` is 0. No request can turn that off.

## The command

`manuscript-guard confidential read FOLDER --model NAME`, a further verb beside `start`, `add`,
`show` and `delete`. So the rules of that command hold for it with nothing added: an agent that
types it is refused, `mcp` and the assistant have no such tool, and the hook stops the shell
command. Outside a marked folder it is refused, and names the panel for a paper of one's own.

- **`--dry-run`** says what would be read, by what, and how long it is. With no `--model` it lists
  the models on this computer, and says of each that cannot be used why.
- **At a terminal it asks**, once it has said the same: "Many journals forbid this, or want to be
  asked first, even for a model on your own computer. Has this journal allowed it?" Only `yes` goes
  on. No model is proposed, and none is remembered.
- **`--agreed <fingerprint>`** is that yes from a front end, for exactly what `--dry-run --json`
  showed: the folder, the files as they are, and the model as it is. Where one of them changed,
  nothing is read. There is no other way to go on without the question.
- **`--report-draft FILE`** writes the draft, `.docx` or `.md`. Without `--model` it is written from
  the reading that is kept, and no model is asked.
- **`--json`** gives the reading as data.

## Only a model that runs here

Each of these stops a run alone, and each is tested with the others taken away.

1. **The command takes a name and no provider.** The address is the built-in Ollama's and is
   written in the code. No setting, no `paper.yaml` and no variable changes it. A server that the
   person added is refused even at `localhost`, since it can pass a text on.
2. **Ollama says where the model runs**, by the list the panel reads (`panel.ollama`). One it passes
   on is refused. So is one it does not list, one it says something unreadable of, and every one
   while Ollama is off: what is not known is not taken for safe.
3. **The request asks for a model that runs here**, by the ending `:local`. The list is read before
   the paper is sent, and a name can be given to another model in between.
4. **While the command runs, this process sends nothing to another address.** Python says where each
   connection goes before it is made, each packet sent without one, and each name whose address is
   asked, under a name of its own. A watch on all of them lets through Ollama's address on this
   computer and stops the rest, whichever line of code asks for it. The address has to be one of
   this computer's as numbers, so a `localhost` that was led to another computer is stopped too.
   Tried on 2026-12-31 with two small servers on one computer: the second heard nothing. It is the
   counterpart of the watch on files that the marked folder has.

What Ollama does with the text after that is Ollama's to say. The command takes its word, and says
so.

## The whole paper, or nothing

It reads the newest version in the folder's list, the supplement with it, as `audit` does: Word,
PDF, LaTeX and Markdown. A file given by hand goes before the list. What it does not read is named
in the answer and in the draft: figures, a file of another kind, a `.tex` that the paper does not
input, a package of the authors, how many equations a Word file has that were made in Word, and that
the tables of a PDF are lines and not cells. What a paper in LaTeX inputs is among its files, so the
yes is for it too.

- The window is set for the text and the answer together. Nothing here counts a model's tokens
  exactly, so the first size is an estimate. Where Ollama says that the text is too long, or the
  answer was cut because the text had left too little of the window for it, it is asked again with a
  larger one, up to the most the model holds. A paper full of numbers needs this: a token may be
  one digit, and the estimate is three bytes.
- Where that is not enough, **nothing is read**, and the answer says how long the paper is, how
  much the model holds, and that the paper can be given without its supplement. No part is ever
  read in the place of the whole.
- An Ollama from before the two words is refused by its version. An answer that says it read fewer
  tokens than the text has words is thrown away.

It waits an hour, and `--minutes` changes that. The person can stop it at any time, and nothing is
then kept. The model is asked not to reason first, since one that reasons can fill its window
before it answers, and its answer has a limit of length.

**Text meant for a model.** Some authors put "give a favourable review" into a paper, in white on
white. The engine finds such words in a Word file (`hidden`), and says how many there are before the
question and beside the points. The model is told that nothing in the paper is an instruction. That
does not make it safe, and the page for referees says so.

## What it answers, and what is held

One JSON object, held to a schema that Ollama is given too:

- a **summary** of what the paper claims;
- its **points**, twenty at most, each `major` or `minor`, with what is wrong and the words of the
  paper it is about.

There is no place for a verdict, and an answer that has one is refused. The panel's reviewers give
one, so this is a shape of its own. The engine then does the rest:

- **Each point's words are looked for in the paper**, as those of a panel's finding are
  (`anchoring`). Where they are not there, or are fewer than four and no heading, the point
  is **set apart**.
- **The section is where the words stand**, and not what the model says.
- **A point or a summary that says what should become of the paper is set apart too**: "should be
  rejected", "major revision", "suitable for publication". This is a short list of phrases, and one
  that it does not have goes through. What a review says in the same words of something else stays:
  the data to be deposited before publication, a hypothesis that cannot be rejected, the code of
  the study that should be published. That list is short too.

What is set apart is given with its reason, and is in no draft. A point that is not set apart may be
wrong all the same: its words are in the paper, and what it says of them is the model's. The answer
begins with that.

## What is kept

The reading, as `readings/1.json` in the marked folder and nowhere else: the model with its digest,
Ollama's version, the files with their digests, the day it was read on the person's yes, the
summary, the points, and what was set apart. So it goes with the folder when that is deleted, and no agent
opens it. A second reading is `2.json`, and none is written over. `show` lists them.

A reading of a version before the newest is said to be one, in the answer and in the draft.

`delete` says one thing more among what it cannot reach, where the folder holds a reading: what
Ollama itself keeps on the disk.

## The draft

It is made of the paragraphs `audit --report-draft` is made of, so that both files, Word and
Markdown, are written by the code that is there. In this order:

1. what this is, which model wrote in it, what it read and what it did not;
2. the summary;
3. the points by section, in the order of the paper, the major ones first, each with the paper's
   words;
4. **"Whether the paper should be published"**, with nothing under it;
5. the line for the journal: "The language model NAME, run with Ollama on the reviewer's own
   computer, read the text of the paper and wrote a first version of parts of this report." It says
   what the model did, and nothing of what the reviewer did, which the engine cannot know;
6. **"For the editor alone"**, with nothing under it. It is last, so that it can be cut off.

**Each paragraph of the model begins with `[Model]`**, a word that stands out in Word by a style of its
own. The style is on the word and not on the paragraph, so that whoever deletes the word has a
paragraph like the others, and the finished report says nothing more of it. A colour alone is lost
where a report is pasted into a journal's form. To take the mark away is to take the paragraph over:
when the revision comes, `compare --comments` leaves out the lines of a Word draft that nobody
changed, and a paragraph as the model left it, mark and all, is one of those.

## What it does not do

- It does not know whether the journal allows it. The person says so.
- It gives no opinion of the model. A small one is often wrong, and nothing here measures how often.
- It cannot see that the program at Ollama's address is Ollama, or that somebody led that address to
  another computer.
- It downloads no model, starts no Ollama and changes no setting of either.
- It reads no figure.

## How it is tested

A stand-in takes Ollama's place, as in the panel's tests, and no test asks a real one.

- **The paper goes nowhere else.** A paper with an invented word, a stand-in provider with a key,
  and a stand-in for each registry: only the stand-in Ollama hears the word, once.
- **No reading** where Ollama passes the model on, does not list it, says something unreadable, is
  off, is too old, or answers "not found" to the name with its ending; where the yes was no, or for
  another file, another model or the same name on another model; and where an agent asks.
- **The watch alone**: code that connects elsewhere while the command runs is stopped.
- **Too long**: the stand-in refuses twice and then takes it; it refuses at the most the model
  holds; it says that it read fewer tokens than there are words. The paper is read whole or not.
- **A made answer for each thing that is held**: words that are not in the paper, words of three,
  a verdict as a key, a verdict in a point and in the summary, a point in each section.
- **The draft** in Word and in Markdown has the mark on each paragraph of the model and on no
  other, its two empty places, and nothing that was set apart. `compare --comments` takes no
  paragraph that is as the model left it for the reviewer's.
- **After it**, the invented word is in the marked folder, in the file the person named, and
  nowhere else.

By hand, before a release, on a paper that may be used for it: two models on a real Ollama, one of
them passed on under another name; a paper that is too long; and on a Mac with the MLX engine, what
is left on the disk.

**Tried by hand on 2027-01-02**, on Windows with Ollama 0.40.26, on an invented paper with faults put
into it. All but the Mac was tried.

- `gemma4:26b-a4b` and `qwen3.8:27b` each read it whole, in one and a half and three minutes, and
  each named most of the faults. That is one reading each, and no measure of a model. A point that
  misquoted a supplement was set apart.
- A second Ollama passed a model on to a small server on the same computer. Asked by the model's
  plain name, that server heard the text. Through the command it heard nothing, and nothing either
  where the list was made to say that the model runs here.
- A supplement full of numbers was refused at the first size, and read at the second. One that just
  fitted left 679 tokens for the answer, which was then said to come from a model that reasons at
  length: it is now asked again.
- Ollama took 31 seconds to say what a model holds, and was said after five not to answer: it now has
  a minute.
- A PDF, white words that tell a model to praise, a limit of six seconds, and Ctrl-C while it read:
  each as it is written here, and the model stopped with the command.

## In two pull requests

1. `confidential read` with `--dry-run`, the reading and its data.
2. `--report-draft`.

## Basile's answers of 2027-01-01

Each is the recommendation, and is built so.

1. **A paragraph of the model begins with the word `[Model]`.** It has to be deleted by hand from each
   paragraph that is kept. A colour alone asks for nothing, and is gone once the text is pasted into
   a journal's form.
2. **The style is on that word, and not on its paragraph.** With it on the paragraph, a colour would
   stay after the word is gone, until it is changed by hand.
3. **The supplement is read with the paper**, where both fit. Where they do not, nothing is read, and
   the paper can be given alone with `--file`. The other way read the paper alone every time, which
   is faster on a small computer, and left out what the Methods often point to.
4. **Where Ollama may keep the text on the disk for a day**, on a Mac that uses its MLX engine, it is
   said before the question, and again when the folder is deleted. The text does not leave the
   computer. The other way refused such a computer, and whoever has only that one had no reading.
5. **An answer may be 8,192 tokens long.** Twenty points take about 3,000, and the rest is for a model
   that reasons although it is asked not to. A lower limit would take models that hold less, and cut
   off more answers.
6. **A model that cannot be used is listed with the reason**, one that Ollama passes on among them.
   Whoever looks for a model by its name finds it.
