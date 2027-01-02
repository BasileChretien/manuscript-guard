# A journal's rule is proposed from its page and confirmed by a person

Designed 2026-12-31. The first three of its [four pull requests](#in-four-pull-requests) are built: what
is known of each rule, a profile with no rule in it and its further pages, a rule that a person
confirms, and a model that reads the page and proposes.

The desktop app's release 0.3 has a page where a
person saves their journal's instructions, a model proposes each rule it finds there, and the
person confirms them one by one (Basile, 2026-12-30). This page is the engine's half (R11 of the
app's list): the journal's rules as data with what is known of each, one rule written with its
sentence and who confirmed it, and a run in which a model reads the page.

**What is there today.** A profile holds the rules, each with the words of the page it was read
from, and G4 fails a quote that is not on the stored page and a limit whose number its quote does
not state. An agent fills the file, or a person does by hand. `journal` prints text only. Nothing
says who confirmed a rule, or that a person looked for one and the page has none.

## What was tried

On 2026-12-31, on the engine of that day and on the instructions pages of four publishers.

- **A quote can be on the page and the rule still be wrong.** On an invented page with a table of
  limits, the row "Brief report 150 1,500 2 20" passes as the quote for an abstract of 150 words
  in a paper that is no brief report. The row of the right article passes for 250, 3,500, 6 and 50
  alike, whichever limit each is given to. The quote "250", alone, passes as well.
- **A profile started from the template has rules the journal never stated.** Its examples are
  live: 250 words in the abstract, 3,000 in the text, 40 references, STROBE. An agent is told to
  replace them. A page that shows a person their journal's rules cannot begin with those.
- **The rules are often not on one page.** On two of the four, the page of instructions for
  authors gives no limit for an article. For one of these they were found on a page of its own, with
  a number of words for each of 22 types of article.
- **The pages are long but fit.** Three of them, as the engine stores them, have 31,000 to 90,000
  characters, which was 6,000 to 18,000 tokens.
- **A model on this computer can do it**, one of 26 billion parameters, on a graphics card of
  24 GB, in 9 to 68 seconds. With its reasoning on, it used its whole window of 32,000 tokens in
  six minutes and answered nothing. A page longer than the window is refused by Ollama, which says
  why.
- **Asked for every type of article, it proposed 74 rules, and the words of 63 were on the page.**
  Among those 63 were 20 that took the name of the abstract for a heading inside it, and a limit of
  5,000 words that holds for an editorial on 50 articles or more, where the usual one is 1,000. The
  other 11 were right, and refused: the model had smoothed the sentence it said it copied.
- **Asked for one of those types, it proposed four rules**, each word for word on the page and none
  of them wrong. The page says "a maximum word count" and not of what: the model took it for the whole
  paper's here, and for the main text's in the longer list.
- **On another page it took advice for a rule.** The page gives an order of sections that "will be
  suitable in many cases", and the model proposed them as required, with that sentence.

So what the engine can hold is that the words are there. Whether they are the rule for this paper
is a person's to say, with the sentence in front of them, and that is what is recorded.

## What is known of each rule

There is a closed list of the rules a person is asked about: the ten limits, the sections, the
abstract's headings and title, the statements the audit page's form offers (`journal_form.py`),
the kinds of file, the English, how the review is blinded, the reporting guidelines, the
style's name and whether it numbers, and what the page asks beside the text: four boxes, the
graphical abstract and the files of the figures (`journal_blocks.py`). Each is in one of five states:

| State | Meaning |
|---|---|
| `confirmed` | it is in the profile, and a named person confirmed this value with these words |
| `unconfirmed` | it is in the profile, and nobody did, or it was changed since |
| `proposed` | a model proposed it, and it is not in the profile |
| `none` | a named person says that the page has no such rule |
| `open` | nobody has said anything of it |

`none` has two forms. The page is silent; or it says that there is no limit, as one of the four
does, and then it has its sentence too. Neither is a rule, and `check` holds the paper to nothing.

`journal --json` gives them all: the journal, its pages, each rule with its state, its value, its
words and where they stand on the page, by line, with the lines around them (`journal_rules.py`).
What a model proposed stands beside each, with the readings that say it (`journal_proposals.py`). A cell of a table is
a line of its own in the stored text, so "250 characters" says nothing without the line before it.
A rule of the profile that is not on the list, a box or a statement of another name, is given as well
and marked as one this command does not write. `manual:`, the rules no check can read, is a list apart.

**It is kept in the profile**, in two blocks beside `quotes:`:

```yaml
confirmed:
  limits.abstract_words: {by: Ada Example, read_on: 2027-01-08, sha256: 41c0...}
no_rule:
  limits.tables: {by: Ada Example, read_on: 2027-01-08, page_sha256: 3f9c...}
```

The digest of a confirmed rule is of its value and its words, so that a rule changed afterwards by
anybody is unconfirmed again. That of `no_rule` is of the pages, since a page read again a year
later may have a limit it did not have. A profile without the blocks is as valid as before.

## A profile with no rule in it, and all its pages

`journal --begin <slug> --name <name> --url <address> [--store <file>]` writes a profile that holds
the journal's name, the page's address, the day and nothing else. `--template` stays as it is, for
who fills the file by hand.

A journal can have several pages. `journal --add <file> --url <address>` stores a further one beside
the first, and the profile lists each under `pages:` with its address, the day and its digest. A
quote is held to all of them, whole on one, and each place it stands is given with its page. A page
that is not stored in a copy of the project is taken as the profile records it. Joining them into one
text was the other way: it would lose which page has to be read again. The blocks that name a page
of their own keep it.

## One rule is written

`journal --confirm <rule> --value <value> --quote <words> --as <person>` writes the value, its words
and who confirmed it, in one replacement of the file, and keeps every comment and every other line
as `set` does ([one setting is written](one-setting-is-written-and-the-file-kept.md)). `journal
--no-rule <rule> --as <person>` says that there is none, with `--quote` where the page says so, and
`journal --take-out <rule>` leaves it open again. With `--json` each says what it did, or why it
wrote nothing. The rule, its value and its words are the person's to give: a sentence that a model
took for the whole paper's limit can be confirmed as the main text's.

What `set` is made of does most of this already: tried on the template, it writes a limit under
`limits:` and keeps every other byte. It refuses `quotes: {}`, an empty block between braces, which
the template has, so this opens one (`journal_write.py`). A profile it cannot write safely is refused
in words, as `paper.yaml` is.

It is refused where the words are not on a stored page, where the number is not in them (0 and 1
aside, which a page writes in other words), or where they are fewer than three words. A statement is
given by the heading the journal wants, as on the audit page. `manual` takes a rule in the person's
words, with its quote. No name is kept with it, since the corresponding author signs those rules off
together.

What is left out is as the profile has it, so `--confirm <rule> --as <person>` alone confirms the rule
an agent filled. A program that showed it to the person gives `--agreed` with the digest that
`journal --json` gave of it, and nothing is written where the rule has changed since.

Saying that there is no such rule takes the one the profile states out, with its words and who had
confirmed it. A comment of the author's beside a line that goes stays in its place.

### The boxes, the graphical abstract and the figures' files

These are thirty rules of the same kind, with five choices of their own. Each can be turned round.

- **A box is one rule.** It has one quote and up to ten values, and a page gives them in one
  sentence, so a person reads the sentence once. Its values are typed by their names,
  `items_max=5`. What is not typed stays, and what is typed empty goes. The resolution of each kind
  of figure is one rule for the same reason. The other way, a rule for each number of a box, would
  ask five times for one sentence.
- **Where a box was read, and the environment LaTeX writes it in, are no part of what is confirmed.**
  They stay when the rule is written again, and a change of them leaves it confirmed.
- **That the pages have none may be said of a whole block**, kept under its name in `no_rule:`.
  Most journals say nothing of a graphical abstract, and thirteen commands for it would not be given.
  It is refused where the profile states a rule of the block, and goes once one is confirmed.
- **An artwork rule may have a quote, and need not.** `quotes:` had no key for one. A rule
  that is confirmed always has its words. One that is not quoted gets no new warning, since the block
  says where it was read, and a profile of before would else be warned of for each.
- **A number may be in another unit than its rule's, and then counts only once converted.** A guide
  gives a column in centimetres or inches as often as in millimetres. "3.5 inches" states 89 mm, to
  half a millimetre, and does not state 3.5. The rule's name says its unit, `widths_mm`. A unit with
  no way into it, such as pixels for a width in millimetres, states nothing.

A box of another name is left to who fills the file, as a statement of another name is. So are the
rules of their own that a guide gives for the figures of the supplement.

At a terminal, `journal --confirm --as <person>` with no rule goes through those that are proposed
or unconfirmed, one at a time, with the sentence and the lines around it. There is no "all".

**Only a person confirms.** A name that is a model's is refused, as for every signature
([only a person can sign](only-a-person-can-sign-an-attestation.md)). The hook puts the command to
the person, and an edit of a profile that touches `confirmed:` or `no_rule:` too. No tool of an
agent does it. An agent goes on filling profiles as the skill says, and its rules are `unconfirmed`.

## A model reads the page

`journal --propose --model <provider/model> --article-type <words>` sends one request and writes the
proposals down.

- **What is sent**: the text of the journal's stored pages, the type of article in the words of the
  page, and our instructions. Nothing is read of the paper: not its title, its text, its settings
  or its authors. The words of the type must be on a page, or nothing is sent.
- **It is asked as the panel is.** `--dry-run --json` says what would go, to whom, how much, on
  what terms, and gives a fingerprint. `--yes --agreed <fingerprint>` sends exactly that, or
  nothing where anything changed. The key is given to this one job. The same module sends it, with
  no redirect followed, and a folder marked as somebody else's paper has no such run.
- **The model is chosen each time.** It is not added to the panel, and no setting is written.
- **A custodian's rule does not stop it.** That rule is about the data and what is computed from
  them, and none of it is sent. The page of the app says so where a custodian has one.
- **A model of Ollama's is asked not to reason**, and every reply has a cap.
- **The page is somebody else's text.** An instruction in it reaches a model that can only answer.
  What it answers is held as below, and nothing is written into the profile.

**Each proposal is held before it is given**, by the rules of G4 and some of its own:

- its words are on a page, at least three of them, and its number is in them. A limit of 0 or 1 has
  to be said of what it counts too, "no more than one table" or "no figures", though a person's own
  word is not held to that;
- the name of a style is in the words, and the words say whether it numbers, how the review is
  blinded, which spelling it is, or whether the abstract is structured. Each is a closed list of
  ways to say it, in English, and a value with a "not" or its like before it in its sentence, or one
  after it that turns it down, is not said by them;
- each heading of a list is in the words, and "Abstract" is no heading of an abstract;
- of a box, the graphical abstract and the figures' files, what is said below;
- a statement's words name it: a sentence that asks for a funding statement says something of
  funding, a grant or support. The words looked for are English ones (Known gaps);
- a kind of file is named in the words;
- the rule is one of the list. Anything else the page asks for is proposed for `manual`.

One that fails is no rule, and is not shown as one. It is counted, with the reason, and the app says
how many there were. The engine does not look for the sentence the model may have meant. Eleven right
limits were lost that way in the try that asked for every type, and none in the one that asked for one.
A person finds such a sentence on the page in a moment, while a rule matched by likeness would carry
words that nobody wrote.

In doubt nothing is proposed. A right sentence with a "not" about something else in it is refused, and
costs the person a look at the page. That is the cheaper of the two mistakes: a wrong value beside
real words of the page looks borne out by them.

What the profile has already is laid beside a proposal only where it is of the same style, and where
the words do not say the other thing. Where it is not, the question shows it as what a yes takes the
place of.

**Of a box, the graphical abstract and the figures' files**, a page gives many numbers close together,
and a model takes one for another. So more is asked of the words:

- they are about that block. They name it, or they name no other and it is what the page named last
  before them. "Three to five bullet points" alone may be of the highlights or of the key points. The
  page's next heading ends a box, whatever it names: "no more than 50 words" under "Running title" is
  no limit of the highlights above it. The figures have headings of their own, so there only the
  heading of another part does;
- a number is theirs in the rule's unit, on its side and along its axis (`text/measures.py`). "3 to 5
  highlights of at most 85 characters" gives 3 as the least, 5 as the most, and 85 to the characters
  of one. "At least 1,200 x 600 pixels" gives a least width and a least height, and no width;
- it is of the block. In "the highlights stand after an abstract of no more than 250 words", what
  is named last before the number is the abstract, so the highlights get no limit from it. Nor do
  they from "papers have up to 5,000 words", which names no block and stands below them on the page;
- of numbers that are each for a kind of figure, or for letters and for lines, each goes with its own;
- what an item has is not what the box has: "bullet points of no more than 20 words" gives the words
  of one, and "each highlight has at most two sentences" no number of items;
- and a resolution is one the page asks for, by a verb ("supply", "must", "are required") or as a line
  of a list ("Photographs: 300 dpi"). A screen's, a program's own and one that is too low stand in the
  same words, so what does not ask is not taken.

Whether a box is required is read the same way round. The words have to require the box itself, and
not its title, its caption or a permission for it, and no "not", "nobody" or "without" may be left in
them once "encouraged but not required" is taken out.

A length is read here as it is in a person's quote, by the same lines: "3 1/2 inches" is 89 mm, "39
picas" are 165, and "10 000 KB" is 10 MB. Two cells of a table with a space between them read as one
number then, which fits no rule, and the rule stays open.

What is no number is looked for in closed lists, as above. Where the words say both of two, they say
neither. Of kinds of file, the value has every one that the words take, since a list that leaves one
out forbids it.

Three choices of mine, each easy to turn round:

- **A box is held a value at a time.** A model that reads the sentence right may add a value that it
  does not give. The others are proposed together and that one is counted. The other way is to refuse
  the whole box, and the person then types five values for one that was wrong.
- **A number of the profile's own box that the new words do not say is left out, and named.** A box has
  one sentence, and `check` holds each of its numbers to it, so the number cannot stay. The question
  names it before the yes. It happens only to a box that nobody confirmed, since a confirmed rule is
  not proposed again.
- **A page that a box or the graphical abstract has of its own is sent too**, as the journal's others
  are. The page of the sharing policy is not, since no rule of the list is on it.

**The reading is kept**, in `profiles/journals/readings/`: the model, the day, the digests of the
pages and of the request, the tokens, each proposal, and each one refused with its reason. So nobody
pays twice for the same pages. A reading of pages that have since changed is said to be old. Each is
held to the pages again whenever it is read, so one changed by hand, or whose sentence has left the
page, proposes nothing.

**What the profile has beside a proposal stays.** A model that gives a style's name says nothing of
whether it numbers. So where the profile has more of the same style, or a statement with a heading of
its own, the proposal is laid over it. The person sees and confirms the two together, and its digest
is that of the two. Where another style or heading is proposed, what it would take the place of is
shown under it.

**A proposal is confirmed as it stands.** `--confirm <rule> --as <person>` takes the one value that is
proposed where the profile states none, and `--agreed` with a proposal's digest takes that one. Where
two are proposed, neither is chosen for the person. Once somebody has settled a rule, what was proposed
of it is shown no more.

## What `check` says

One finding is new, `journal-rule-unconfirmed`, which names the rules of the profile that no person
has confirmed. It is a note while the paper is written and a warning at the submission stage, and it
stops nothing. The rest of G4 is as it is: an unconfirmed rule is still held against the paper, as
every rule is today. A proposal is in no profile, so `check` says nothing of it.

`submit` needs no change: the rules of `manual:` are signed off by the corresponding author as they
are now, since that they were read right and that the paper follows them are two statements.

## What this does not do

- It finds no rule that both the model and the person missed. `open` says which were not looked at.
- It cannot tell that a page is the journal's, or today's. The address and the day are the person's.
- It does not fetch a page. Several publishers stop a script, and nobody should get past that.
- The sharing policy is read from the profile, and neither proposed nor confirmed.
- A box of another name than the four, and the rules of a guide for the supplement's figures alone,
  are not proposed.
- It does not choose the citation style's file. A page gives a style's name in its own words, and
  `style` needs the repository's.

## How it is tested

- **Nothing of the paper is sent.** A paper with an invented word in its title, its text, its file
  names and each of its settings; a stand-in takes the provider's place; the word is in no request,
  no file of the dry run and no answer.
- **No request without the yes**, with a wrong fingerprint, in a marked folder, with a page changed
  between the yes and the run, or with words of a type that are on no page.
- **Each reason for refusal**, from replies written for it, the wrong ones of the try among them.
- **What is confirmed is unconfirmed** after a change of the value, of the words, by hand or by
  `set`'s way of writing; `none` is `open` after a change of a page.
- **Any profile keeps its other bytes**, over generated profiles with comments, lists in both forms,
  and line endings of each kind; one that cannot be written safely is refused and left as it was.
- **A profile of today** gives the same findings as before, and one new note.

## In five pull requests

1. The states and `journal --json`, `--begin`, the further pages: built.
2. `--confirm`, `--no-rule`, `--take-out`, the finding, the hook and the skill: built.
3. `--propose`, the readings, and the exception in the statement on the use of AI: built.
4. A person's word on the boxes, the graphical abstract and the figures' files: built.
5. What a model may propose of these three: built.

The fourth was one with the fifth, and is apart since it is of use without a model. The app's page can
be built on the first two, for a person who has no model. The third adds the proposals to it. A run keeps to one request: a page longer than the model's window is the provider's
to refuse, and it is not cut or sent in parts.

## What Basile decided

The design asked four questions. On 2027-01-01, shown the list of what waited for him, he answered
"Continue as recommended with all sessions". He did not take them one by one, so each is built as it
was recommended here, and each can still be turned round.

1. **A rule that nobody confirmed is a note while the paper is written, a warning at the submission
   stage, and never stops the pack.** A failure would stop everybody whose profile an agent filled
   before this existed. Nothing at all would leave the one error the engine cannot see, a limit of
   another type of article, unsaid.
2. **The type of article goes to the model with the page**, in the page's own words, such as "Brief
   Research Report", and nothing else of the paper does. In the try none of its four rules was wrong,
   against at least 21 wrong and 11 refused in a list of 74. It tells the provider what kind of paper
   the person is preparing. The other way sends the page alone, asks for all types, and the person
   picks theirs from a longer and less reliable list.
3. **A model that read the journal's page is not named in the statement on the use of AI.** It saw
   nothing of the paper and wrote nothing in it. This is the first exception, and the only one, to his
   rule of November 2026 that every record of a model's work counts for the statement. It is made in one
   place, `NOT_NEEDED` in `gates/ai_use.py`: with nothing in it, the model is named like any other.
   `review --ai-use` lists such a reading apart, as one the statement does not need.
4. **Any person who gives their name may confirm a rule**, and not only an author. It says that a page
   was read right, which an assistant or a librarian can do. The other way is one of the authors only,
   as for an answer to a finding.
