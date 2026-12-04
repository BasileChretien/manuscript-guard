# One term for one thing is declared, not guessed

A manuscript that says "participants" in the Methods, "subjects" in the Results and
"patients" in the Discussion leaves its reader to work out whether those are three groups
or one. Varying the word is taught as good style, and in a paper it is a fault.

Which word is right is not something a tool knows. A trial has participants and a registry
has patients, and whether "adverse event" and "adverse reaction" are one thing depends on
whether causality is claimed. So G14's second reading checks nothing it was not told. The
author declares the terms the paper keeps to, in `paper.yaml`:

```yaml
language:
  vocabulary:
    - use: "participants"
      avoid: ["subjects", "patients"]
      why: The trial's own wording, and the reporting guideline's.
```

and the gate reports each term given up that the manuscript still uses, as `term-avoided`:
once for the term, where it first appears, with how many times it is used in the whole
manuscript. One line and a count, not a line for each use: the other uses are found by
searching for the word. A check that
guessed at synonyms would be wrong about every pair of words that are two things, so there
is no shipped list and none is planned.

**A term is matched as a reader would match it.** Whole words only, so "subjective" is
not "subject". In any case, so "Subjects" opening a sentence is found, except for a word
the entry writes with two capitals together: `OR`, `WHO` and `US` are abbreviations and are
matched as written. The first version folded their case too, and an entry that preferred
"odds ratio" to `OR` reported every "or" in the paper. The rule is applied word by word:
in "phase II trial" only `II` is held to its capitals, so "Phase II trials" opening a
sentence is the term. The second version held the whole term to its capitals and found it
only as the entry wrote it. A term written in the singular is found in the plural too; one
written in the plural is found only so, which is how an author keeps "subject to bias" out
of the report: give up "subjects", not "subject". A term to avoid that is part of the term
to use is not found there: with "adverse drug reaction" kept and "drug reaction" given up,
only a "drug reaction" standing alone is reported.

**Its words stand side by side.** Between two words of a term there may be one hyphen, or
blanks, or one line break, since a sentence is wrapped where the editor wraps it; and
marks of emphasis beside any of them, which print as nothing, so `_in vitro_
fertilisation` is "in vitro fertilisation". An asterisk or an underscore inside a word is
the word, and `CYP2D6*4` and `R_0` are found as written. Nothing else: not a blank line, a
dash, the end of a list item, nor anything the reading hides. The first version allowed
any run of white space and hyphens, and found "side effect" in a heading that ended in
"side" over a paragraph that began with "Effect".

**It is read where the manuscript speaks.** Sentences and headings, in every file and in
the supplement, as one text: a heading is the paper's wording as much as a sentence is.
Not in listings, comments, bindings, citation keys, link targets, inline code, equations,
image captions or front matter, as for abbreviations; not in the reference list, whose
titles are other people's; and not in a quotation set as a block, whose words are too. A
line under `>` opens a quotation where a block can open, after a blank line, a heading, a
rule or the line of a fenced div. Inside a paragraph it does not: "ALT" ending one line
and "> 3 times the limit" opening the next are one paragraph, and are read. This is a
reading of the line above and no more: it is right for the shapes a manuscript is written
in, and Known gaps lists where it and pandoc part.

**Entries that disagree are reported and not acted on.** A term that one entry keeps and
another gives up, or that is given up for two different terms, is a `vocabulary-conflict`
at `paper.yaml`, and it is not looked for until the entries agree. Two terms are one to
this check where the reading cannot tell them apart: the same words with a hyphen or a
space between them, in the plural of a term written without one, or with another
capital in a word that has no two capitals together. So "follow up" cannot be given up
for "follow-up", and the message says the two are read as one, while `Covid-19` can be
given up for `COVID-19`, whose capitals stand together. The terms to use are compared the
same way, so an entry for "subject" and "participant" beside one for "subjects" and
"participants" is no conflict. An entry in the wrong shape is the schema's to report, a
term with no letter or digit in it included; the gate reads the entries the schema
accepts, one by one, so one mistake does not take the rest with it.

**Both codes are warnings at every stage**, for the reason abbreviations are: a list of
words cannot tell two meanings of one word apart.

The example declares one entry, "hepatic injury" for "liver injury" and "liver damage",
and keeps to it.
