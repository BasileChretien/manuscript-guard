# A topic the paper means to cover ends in it, or in a recorded decision

Every other rule reads what a paper says. None reads what it leaves out, so a subject can be
in the plan on the first day and nowhere in the paper on the last, and every check passes.

## What went wrong

It happened in a review written with this toolkit. A topic was in the plan, and announced in
the Introduction. No query named it. The screening rules threw away the one paper on it the
main query brought back. The data already transcribed held it, and no script printed it. A
reviewer asked about it in a comment, and the answer was "Noted; not edited". A later search
for gaps found it again, and the list that search wrote went no further. Nobody decided to
leave it out, and a reader of the field saw at once that it was missing. A second topic was
half lost because its own name was a word the screening excluded.

## The list

`literature/topics.yaml`, kept by the authors and their agent (`literature/topics.py`,
`contracts/schemas/topics.schema.json`), one entry a topic:

```yaml
schema: manuscript-guard/topics/1
languages: [en, fr]                # those the literature is searched in; may be left out
topics:
  - id: proton-pump-inhibitors
    name: Proton pump inhibitors
    terms:
      en: [proton pump inhibitor, omeprazole]
      fr: [inhibiteur de la pompe à protons, oméprazole]
    from:
      - plan: question 2
      - earlier_work: its section 4
    covered: {where: [Acid-lowering medicines]}
  - id: herbal-remedies
    name: Herbal remedies
    terms: {en: [herbal, aristolochic acid], fr: [phytothérapie]}
    from:
      - {review: round-3/newcomer, finding: newcomer-04}
    nothing_found:
      searches:
        - {source: PubMed, query: "herbal AND kidney injury", searched_on: "2026-05-02", records: 14}
      why: fourteen records read, none on kidney injury in people
  - id: lithium
    name: Lithium
    terms: {en: [lithium], fr: [lithium]}
    from: [{data_source: "survey table 3, row 12"}]
    left_out: {why: "its injury is chronic, and this review is of acute injury", by: A. Author,
               decided_on: "2026-05-10"}
```

`from` says where the topic came from: the plan, the earlier work being updated, a data source's
categories, the field, a reviewer's finding, a later search for gaps, a co-author, an author. A
topic ends in one of three ways, `covered`, `nothing_found` or `left_out`, or it is open.

## What `check` says

In G7, the gate of the literature (`gates/topics.py`), and not in G12, the plan's: G12 never
fails for a plan that changed, by an earlier decision, and an open topic has to be able to.

| What | Finding |
|---|---|
| a topic with no ending, or left out with a reason that gives none ("Noted; not edited") | `topic-open` |
| `covered`, and a section it names is not in the paper, holds none of the topic's words, or only announces the paper | `topic-not-where-said` |
| `nothing_found`, and none of its queries holds one of the topic's words | `topic-not-searched` |
| `left_out` by a model | `topic-decision-not-human` |
| a reviewer's finding that names a subject the paper leaves out, and no topic came from it | `topic-unlisted` |
| a language searched in which a topic has no word | `topic-term-missing` |
| a review that keeps no list | `topics-not-kept` |

The first four are a note before drafting, when no topic can have ended, a warning from drafting
and a failure at submission. `topic-unlisted` warns from the start, since its finding is there to
be listed, and fails at submission. The last two never fail.

Four choices are Basile's (2026-12-20):

1. **Warn, then fail at submission.** A warning alone is what "Noted" was; a failure from
   drafting would stop work on a list that is still being settled.
2. **Reviews are asked for a list, and others may keep one.** A review is a paper whose design is
   a systematic review, or that follows PRISMA, its extensions among them, or SANRA. Any other
   paper is held to the list it keeps, and hears nothing without one.
3. **Covered is named outside the Introduction.** One sentence in any other section is enough. The
   Introduction, the Abstract, the highlights, the keywords, the references and a journal's
   statements announce a topic and cover nothing, nor does a subsection of one; "Background
   rates" inside the Results is the Results'.
4. **The reviewer marks what is missing**, in every paper, as below.

Which sections hold a topic is read as the build prints them, the supplement's too and a LaTeX
manuscript's: a value's display and an emitted table's caption and cells count, and a citation's
key, a comment, a link's destination and a binding's name do not.

**Which section only announces** is told by its title and its place (`text/announcing.py`), since a
paper it gets wrong either fails for a topic it covers or passes for one it dropped:

- A title names the opening where it says nothing but that: "1. Introduction", "Background and
  aims", "Introduction: old medicines". "Background therapy with lithium", "Abstract reasoning
  under lithium" and "Introduction of lithium into practice" are sections of the body. "Introduction
  to kidney injury" is the opening where no section of the body came before it.
- An Introduction or an Abstract announces wherever it stands, a chapter's too. The others do as
  sections of the paper's own, under its typed title or under nothing.
- The typed title is the heading over the paper's opening: the one at the top that holds its
  Introduction or its Abstract, or under which a section that opens the paper, a Background, the
  Highlights, comes before any part of its body or its conclusion. What comes before it is read
  past whatever it is called, the authors, the abbreviations, a trial's registration, a preprint;
  a heading over those alone opens nothing. Beside an Abstract at the top, where the paper's
  sections may stand too, a title that holds no Abstract or Introduction of its own opens with
  its first section past a title page's labels, the statements and the references (Known gaps).
  The title may open like an Introduction or a part of the body before its matter, "Rationale and
  design of the LITHIUM trial", "Results of the LITHIUM trial"; a part so named and no more,
  "Patients and methods", and an appendix are never the title. A Conclusion, a trial's
  registration or any other heading may stand beside it and change nothing, unless it has an
  opening of its own (Known gaps). Without such a heading, the title is the one heading over the
  paper's sections, references, an appendix, tables and a journal's statements beside it.
- **Text under no heading** is what a letter is made of, and `where` calls it `main text`, or
  `supplement` in a supplement. Where a paper's Methods, or sections longer than that text, come
  after it, it is the paper's Introduction without its heading, as some journals print one, and
  covers nothing.

An agent's edit that leaves a topic out, changes why, or takes a topic off the list is put to the
author by the write hook, as a currency decision is (`hooks_write.py`). The hook compares the list
before the edit with the list after it. Codex hands over a patch and not the file it leaves, so the
patch is applied to a copy first, as Codex applies it (`hooks_patch.py`).

## What a reviewer says is missing

A finding has one more field, `missing`, with the subject in a few words. The reader writes it,
the seal covers it, and the panel's instructions ask for it: a subject the paper should cover and
does not, never a missing number, analysis or statement. A finding so marked, at any severity and
however it was answered, has to be named in some topic's `from`. Its resolution alone ends
nothing.

Reading the words of a finding was tried instead, on the thousand or so findings filed on one
paper: "does not mention", "leaves out" and their like are in 58. Of the 23 of them read, one
named a subject the paper lacked. The others were about a caption, a number or a half-quoted
sentence. Warning of 58 to find one would teach an author to skip the warning, so the reader says
it.

A finding filed before the field existed is not marked, and a sealed reading is not edited to
mark it. The skill has the earlier rounds read once when a list is started; a topic's `from` may
name any finding, marked or not.

## How false alarms are kept low

- Nothing is guessed: every check rests on a word, a section or a finding somebody wrote down.
- A topic's word is found in any case, with or without its accents, its hyphens read as spaces,
  over a line break and through emphasis, at the start of a word and with any ending: "antibiotic"
  finds "antibiotics". One of four letters or fewer is found only whole, its plural aside, and a
  letter only whole, so that "ART" is not in "article" nor "hepatitis A" in "hepatitis as". In a
  script written without spaces it is found anywhere.
- Each word of a term is found in either number, where the plural changes its letters too
  (`text/plurals.py`): "herbal remedies", "diagnoses", "inhibiteurs de la pompe à protons". The
  plurals are those of English, with its Latin and Greek ones, of French, and most of Spanish and
  Portuguese.
- A query that cuts a word short names the topic by three letters of it or more: `lith*`, `herbal
  remedi*`.
- Where a word is not found, the hint names the sections that hold it, or says to add the word
  the paper uses.

## What it does not do

- It does not say whether a topic is covered well. A section that holds the word may say little.
- It does not say whether the list is complete. Nothing can tell a topic nobody wrote down, so
  the `literature-topics` skill says what to build the list from, and has someone of the field read
  it before the first search.

## What comes after

Each of these is a pull request of its own, and only the first is built
([searches](../searches.md)). The first, and the second but for its including rules, are designed
in DESIGN.md, "A review's flow diagram is counted from its records":

1. **A search log the tool reads** (`literature/searches.yaml`): each query with its source, date,
   limits and count. A topic no query names is reported, and `nothing_found` names its queries by
   their ids.
2. **The screening rules, tested against the topics**: a topic no including rule matches, and an
   excluding rule that holds a topic's own word, with the records it alone removed. It needs the
   first, and the records as they were exported.
3. **A category transcribed and never printed**: a transcribed table's category that no script
   emits. It needs the column named, since what a script filters out cannot be read from it.
4. **A `topics` command**: the list as a table, where the paper names each topic and how often, and
   the marked findings taken in as open topics.
5. **A review remit, "what is missing"**, read early by someone of the field with the list and the
   work being updated beside the plan.
6. **A narrative review as a design of its own** in `data/study_types.yaml`, with the sections its
   plan is asked for; until then one says what it is by following SANRA.
