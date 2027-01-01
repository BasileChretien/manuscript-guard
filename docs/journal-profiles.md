# Journal profiles: what the journal asks, quoted from its page

A journal profile is the journal's instructions for authors, read from its own page and
written down as data: `profiles/journals/<slug>.yaml` in the project, started from the
annotated [template](../src/manuscript_guard/profiles/journals/TEMPLATE.yaml)
(`manuscript-guard journal --template <slug>`) and filled by the
[journal-profile skill](../plugin/skills/journal-profile/SKILL.md) or by hand, or begun with
[no rule in it](#a-profile-with-no-rule-in-it). No profile ships with the tool, because a journal's rules
change without notice and a rule compiled into the tool would go wrong silently. The
template says what each field means and what to do where the page is silent: delete the
line.

Every rule is quoted. The page is stored as text (`profiles/journals/sources/<slug>.txt`),
each rule carries the words it was read from under `quotes:`, and G4 fails a quote that is
not on the stored page. A limit above 1 must state its number in its quote, and so must
each number above 1 of a box and of a graphical abstract, each of a graphical abstract's
numbers that is not whole, and its aspect ratio. A rule no gate
checks goes under `manual:`, quoted, and the corresponding author signs it off.

## A profile with no rule in it

The template's examples are rules, such as 250 words in the abstract, and each has to be replaced
or deleted. To begin without them:

```bash
manuscript-guard journal --begin journal-of-examples --name "Journal of Examples" --url https://www.journal-of-examples.org/authors --store instructions.html
```

This writes the journal's name, the address of its page and today's date, and the page's digest
where `--store` gives the page. The paper is held to nothing yet. It never writes over a profile that
is there.

## Instructions on several pages

A journal may give its word limits on one page and its statements on another. The profile names one
of them at its top. Once it is the target journal, add each other one, saved from your browser as
for `--store`:

```bash
manuscript-guard journal --add article-types.html --url https://www.journal-of-examples.org/types
```

The page's text is stored beside the first, as `profiles/journals/sources/<slug>+2.txt`, and listed
in the profile, whose other lines stay as they are:

```yaml
pages:
  - page_file: profiles/journals/sources/journal-of-examples+2.txt
    source_url: https://www.journal-of-examples.org/types
    retrieved_on: 2026-12-31
    page_sha256: 5c1e...
```

A quote may then stand on any of the pages, whole on one of them, and G4 says of each page on its
own that it is not stored, that it has changed or that it was read more than a year ago. Read one
again with `--reread <file> --page <its page_file>`: only the rules that stand on no other page are
looked for on it. A page added is new to whoever signed off the rules under `manual:`, so that
sign-off is asked for again.

## What is known of each rule

A quote can be on the page and the rule still be wrong, as when it is the limit of another type of
article. So the profile can also keep who confirmed a rule, under `confirmed:`, and who looked for
one and found that the pages have none, under `no_rule:`. Of the rules a paper is most often held
to, `manuscript-guard journal` says which state each is in:

| State | What it means |
|---|---|
| `confirmed` | it is in the profile, and a named person confirmed this value with these words |
| `unconfirmed` | it is in the profile, and nobody did, or its value or its words were changed since |
| `proposed` | a model proposed it, and the profile has no such rule |
| `none` | a named person says that the pages have no such rule |
| `open` | nobody has said anything of it, or the pages were changed since |

They are the ten limits, the sections, how the abstract is set out, the statements of the back
matter, the reference style and whether it numbers, the format of the main document, the English,
how the review is blinded, the reporting guidelines, the four usual boxes beside the abstract, and
each line of the graphical abstract and of the figures' files. What else a profile states, a box or
a statement of another name, is listed with no state. A profile without the two blocks is as valid
as before: its rules are `unconfirmed`, and each is held against the paper all the same.

`journal --json` gives each rule with its value, its words and where they stand on the page, with
the lines around them ([serve.md](serve.md#what-journal-prints)). A cell of a table is a line of its
own in the stored text, so "250 words" says nothing without the lines before it. Why a rule is
confirmed by a person, and what a model is asked, is in [its design
page](design/a-journal-s-rule-is-proposed-from-its-page-and-confirmed.md).

## Confirming a rule

Read the rule where it stands on the journal's page, then say so in your name. At a terminal this
asks about each rule that nobody has confirmed, one at a time, with its words and the lines around
them on the page:

```bash
manuscript-guard journal --confirm --as "Ada Example"
```

There is no "all". For one rule, name it. What you do not give is as the profile has it, and
`--value` and `--quote` put it right:

```bash
manuscript-guard journal --confirm limits.abstract_words --as "Ada Example"
manuscript-guard journal --confirm limits.tables --value 5 --quote "no more than five tables" --as "Ada Example"
```

The value, the words, your name, the day and a digest of the two are written together, and every
other line of the profile and each comment stays as it was. It is refused, and nothing is written,
where the words are on none of the stored pages, where the number is not in them, or where they are
fewer than three words, since "250" is on a page wherever a number is. A limit of 0 or 1 is not looked
for in them, since a page writes it as "no" or "a single".

| Rule | What `--value` takes |
|---|---|
| a limit | a whole number, "3,500" or "3500" |
| the sections, the abstract's headings, the reporting guidelines, the main document's formats | one `--value` for each |
| `structure.abstract_structured` | yes or no |
| a statement of the back matter | the heading the journal wants it under, or several joined by " or " |
| `references` | the style's name, and `numbered` or `not-numbered`; whether it numbers is kept with the name the profile has, and goes with it where you give another |
| `english_variant`, `blinding` | one of the values the template names |
| a box, such as `boxes.highlights` | its fields, `name=value`, one `--value` for each: `items_min=3`, `items_max=5`, `item_max_chars=85`, `required=yes`, `heading=Highlights`, and `headings=` once for each heading in it |
| `figures.min_dpi` | the same way: `halftone=300`, `combination=500`, `line_art=1000` |
| another line of `graphical_abstract` or `figures` | its number, yes or no, "16:9", or a name the template gives; the formats and the widths one `--value` for each |
| `manual`, for a rule no check reads | the rule in your words, with `--quote`; it keeps no name, since the corresponding author signs those off together |

Where the pages have no such rule, say that instead. The rule is taken out of the profile, and once
a page is changed or added it is open again:

```bash
manuscript-guard journal --no-rule limits.keywords --as "Ada Example"
```

`--take-out <rule>` leaves a rule open, whoever had said what of it.

A box and the resolution of the figures are one rule with many numbers. A field that you do not type
stays as the profile has it, and one typed with nothing after its sign goes:

```bash
manuscript-guard journal --confirm boxes.highlights --value items_max=5 --value item_max_chars=85 \
  --quote "up to five highlights, each of at most 85 characters" --as "Ada Example"
manuscript-guard journal --confirm boxes.highlights --value item_max_chars= --as "Ada Example"
```

There are thirty such rules, and most journals state few. So you may say of a whole block that the
pages have none, `--no-rule boxes`, `--no-rule graphical_abstract` or `--no-rule figures`, where the
profile states no rule of it. It goes once you confirm one. Where the page of the artwork guide is
another than the instructions, store it first, with `journal --add`, and the quotes may be on it.

Anybody who read the page may confirm a rule: a co-author, a research assistant, a librarian. A model may
not, by name or through an agent: the hooks put these commands to you, and an edit of the profile
that writes the same. `check` names the rules nobody has confirmed (`journal-rule-unconfirmed`), as
a note while the paper is written and as a warning at the submission stage. It stops nothing.

## A model proposes, you confirm

Once the journal's pages are stored, a model can look for the rules in them, and you read what it
found beside the page. It is asked for the same rules that you are, those of the boxes, the graphical
abstract and the figures' files among them:

```bash
manuscript-guard journal --propose --model anthropic/<model> --article-type "Original research" --dry-run
manuscript-guard journal --propose --model anthropic/<model> --article-type "Original research"
manuscript-guard journal --confirm --as "Ada Example"
```

- **Nothing of your paper is sent**: not its title, its text, its settings or its authors. What
  goes is the text of the journal's stored pages, the type of article in the page's own words, and
  our instructions. `--dry-run` writes the request to a file you can read, and says to which host
  it would go and how much it is. The type has to be on one of the pages, or nothing is sent.
- **It asks you first.** At a terminal you type "yes"; `--yes` is for a script of yours. An agent is
  not the one to give it: the hook puts the command to you.
- **Name the type of article.** A page gives each type rules of its own. Asked for every type at
  once, a model proposed many that were another article's.
- **The model is any that the [review panel](review-panel.md) can ask**, one of Ollama's on your
  own computer among them. It is chosen each time, and is not added to the panel.

What it answers is not your journal's rules. Each entry is held to the page first: its words have to
stand there, and they have to say its value. So its number, 0 and 1 too, its heading, its file
format or the name of its style is in them, and the sentence of a statement names it. How the review
is blinded, the spelling, and whether the abstract is structured are looked for in the usual English
words. Of a box, the graphical abstract or the figures, the words have to be about that one, and a
number is the one the words give in that unit, on that side: of "3 to 5 highlights of at most 85
characters", the most highlights are 5, and not 3 or 85. One that fails is counted with the reason and
proposed to nobody. The rest are
`proposed`. They are in no profile, and nothing is checked against them until you confirm one: at a
terminal one at a time, or by its name.

```bash
manuscript-guard journal --confirm limits.tables --as "Ada Example"   # the one value proposed
```

What the page says can still be another article's rule, or advice, and only you can tell. And a rule
that the model missed is `open`, not "none".

Where your profile has more of the same style or statement than the model proposes, such as whether
the style numbers, that stays, and you are shown the two together. What a yes would take the place
of is shown under it. A box has one sentence of the page, and each of its numbers is held to it. So a
number that your profile's box has, and the proposed sentence does not say, is named: a yes takes it
out.

The answer is kept in `profiles/journals/readings/<journal>/`, with the model, the day, the digest
of the pages and the tokens, so the same pages are not paid for twice. Delete the file to ask again.
A reading of pages that were changed since is said to be old, and only what they still say is
proposed. `review --ai-use` lists such a reading apart, and the paper's statement on the use of AI
does not name its model, which saw nothing of the paper.

## A page behind a bot check

Some publishers keep their instructions pages from scripts behind a bot check (BMJ Open's
stood behind Cloudflare's), so neither an agent nor a script can read them, and neither
should try to get past it. The author opens the page in their own browser and saves it,
as a web page ("Save page as", "Webpage, HTML only") or printed to PDF, and stores it:

```bash
manuscript-guard journal --store "Instructions for authors.html"
manuscript-guard journal --template bmj-open --store instructions.pdf   # a new profile
```

`--store` writes the page's text where the profile reads it, `profiles/journals/sources/<slug>.txt`
or the profile's `page_file`, and prints the `page_sha256` to record. It writes nowhere outside
the project as the path is written, and never through a link at the page's own file; a sources
folder linked to a shared folder is written through, as the author linked it. A web page is read in the character set a browser reads it in, and keeps its
words as a browser shows the page opened out: no script, style, comment, title, `<template>`
or `<noscript>`, and the words of a section folded away in an accordion kept; each block on a
line of its own, and inline markup joining its words, so that a sentence with a link in it is
the sentence the author copies. A PDF is read in reading order, as the literature's PDFs are,
with poppler's `pdftotext` or `pypdf`, and a text file as it is, a name with a dot in it and no
suffix known here among them. A page saved as a single file (`.mhtml`, `.mht`), a `.rtf`, a
document or an image is refused: save it as "Webpage, HTML only". A section hidden on the page
is kept, and so is a notice hidden there (DESIGN.md, Known gaps).
The journal is `--template`'s when given with it, the page stored before the profile is
started, and otherwise `paper.yaml`'s `target_journal`. A file with no text shown, which is
what a page saved while the check stood in its place holds, is refused, and so is a page
different from the one already stored, until `--reread` has shown the difference and
`--replace` says to replace it. `--reread` takes the same files.

Most of the profile is about the paper: word limits, required sections and statements, the
structured abstract, the reference style, the figures' artwork rules, the English, how a
pointer to a table is written. This page describes what the main text's count leaves out, the
three blocks about what the journal prints and lets out beside the paper, and the format it
takes the main document in.

## What the main text's count leaves out

`limits.main_text_words` is held to the article's body. Besides the Abstract and the
References, G4's count leaves out three things a journal asks for apart from the body:

- each box the profile declares under `boxes:` (below), at any depth, as G4 reads a box;
- a Keywords section at the top of the text, before the body or after it;
- the statements of the back matter: a section at the top of the text, before the body's
  first section or after its last, whose heading names one (funding, competing interests,
  author contributions or CRediT, acknowledgements, data availability, ethics, the AI-use
  statement, abbreviations), or whose whole title a required statement's `pattern` names,
  an aside in brackets or a closing "statement" apart.

One under another heading or between two sections of the body is the body's: "Ethics
approval" or "Keywords" under the Methods, and "Ethical considerations" between the Methods
and the Results, are counted. So is "Funding sources of the included trials", whose opening
the template's funding pattern finds: the pattern has to name the whole title. The body ends
at the References; an appendix after them does not make the statements before them the
body's.

A section left out goes with its subsections. Inside the Abstract nothing is left out. The
finding that gives the count says what it left out: "main text: 8105 words, limit 8000,
leaving out the Highlights (55), the Keywords (11) and 5 statements (180)". The title page's
count is the same number.

Where the journal's page says its limit counts the statements, the boxes or both, the profile
says so, with the page's words quoted under `limits.main_text_includes`:

```yaml
limits:
  main_text_words: 8000
  main_text_includes: [statements, boxes]
```

The Keywords are left out either way.

## Boxes beside the abstract

Highlights, key points, a research-in-context panel, a plain-language summary: short texts
the journal prints with the paper, often of a set number of items of a set length.

```yaml
boxes:
  - id: highlights
    heading: '^highlights$'
    required: true
    items_min: 3
    items_max: 5
    item_max_chars: 85
    file: separate
  - id: key-points
    heading: '^key points$'
    max_words: 100
    headings: [Question, Findings, Meaning]
quotes:
  boxes.highlights: "Include 3 to 5 highlights. Maximum 85 characters, including spaces, per highlight."
  boxes.key-points: "Key Points (75-100 words) under the headings Question, Findings and Meaning."
```

G4 looks for each box in the main text:

- in Markdown, a section whose heading `heading` matches, a regular expression searched in
  the title as printed (its number and its bold off), case-insensitively, with its
  subsections;
- in LaTeX, the box's environment (`\begin{highlights}`; `environment:` names it where it is
  not the id without its hyphens), or a section whose heading matches, as in Markdown.

An item is a line of the box's list, run on over the lines that follow it; where the box has
no list, a paragraph. What is printed is measured: a comment and a listing are passed over, a
binding counts as its value's display, and Markdown's marks and LaTeX's commands are taken off.

| Code | What it says |
|---|---|
| `box-missing` | no heading or environment of the main text is the box's |
| `box-items` | fewer items than `items_min`, or more than `items_max` |
| `box-item-long` | an item over `item_max_chars` characters, spaces included, or over `item_max_words` words |
| `box-over-limit` | the box over `max_words` words |
| `box-headings-missing` | a heading of `headings` the box does not carry |
| `box-heading-invalid` | a box's `heading` that is no regular expression (fails from internal review) |

Each is a warning until submission. At submission it fails where the box is `required: true`,
and stays a warning where the journal only asks for one. A box written only in the
supplement is not the box: a journal reads its boxes with the paper, and `box-missing` names
the supplement's file. G4 reads the box in the manuscript's source either way.

With `file: separate` the build leaves the box out of the manuscript and writes it as a
document of its own, which `submit` puts in the pack beside the manuscript. A Markdown
manuscript built as a Word document gives `build/<id>.docx` (`build/highlights.docx`). A LaTeX
manuscript, or a Markdown one built with `--latex`, gives `build/<id>.pdf`, and the pack's
`latex/` folder holds its source, `<id>.tex`: the manuscript's preamble and the box. A
co-author's copy does not hold it: it is edited in the source. Such a box holds text only, and
the build stops on one that places a table, a figure or a picture, or cites a work, and, for a
Word document, on one that uses a macro of TeX defined outside it; in LaTeX,
also on one that holds a cross-reference or a reference list, or an environment it opens
without closing or closes without opening.

G8 reads a box as it reads the abstract: a number a box binds that the Methods and the
Results do not report, nor a table or a figure, is `summary-not-reported`. In a paper with no
Results heading, every section that names no part of the paper reports, as a review's do. A
sentence of a box that claims more than every Results sentence binding the same result is
`summary-claim-stronger`, a warning.

## A graphical abstract

```yaml
graphical_abstract:
  required: true
  min_width_px: 1328
  min_height_px: 531
  formats: [tiff, png, jpg]
quotes:
  graphical_abstract.required: "A graphical abstract is mandatory for this journal."
  graphical_abstract.min_width_px: "a minimum of 1328 × 531 pixels (w × h)"
  graphical_abstract.min_height_px: "a minimum of 1328 × 531 pixels (w × h)"
```

Each line is a rule of its own, quoted under `quotes.graphical_abstract.<name>`: `required`,
the size (`width_px`, `height_px`, `min_width_px`, `min_height_px`), `aspect_ratio`,
`min_dpi`, `formats`, `max_file_mb`, `max_words`, `max_labels`, `alt_text_max_chars` and
`min_text_pt`. Where it is required, G4 notes `graphical-abstract-missing` until
`communication/graphical-abstract/` exists. `communicate graphical-abstract` draws one at
this size, and `communicate check` holds it to these rules ([communicating the
paper](communicate.md)).

## What may be shared

```yaml
sharing:
  source_url: https://www.journal-of-examples.org/sharing
  retrieved_on: 2026-10-28
  preprint: {where: [personal-site, subject-repository]}
  accepted:
    where: [institutional-repository]
    embargo_months: 12
    licence: CC BY-NC-ND 4.0
  published: {where: [social-media-link]}
quotes:
  sharing.accepted: "The accepted manuscript may be deposited in an institutional repository 12 months after publication."
```

For each version of the paper (`preprint`, `accepted`, `published`), where it may be shared
(`personal-site`, `institutional-repository`, `subject-repository`, `academic-network`,
`social-media-link`), after how long, under which licence and with which statement. Each
version is quoted under `quotes.sharing.<version>`; where the policy was read, and when, are
no rules. It is read from the journal's own policy page, not from a summary of it such as
Sherpa Romeo, which needs a key besides. `communicate check` holds what a text uploads to it
([communicating the paper](communicate.md)); without the block, a link to the DOI is allowed
and an upload refused.

## Quotes and their numbers

A box's quote states each of its numbers above 1 (`items_min`, `items_max`,
`item_max_chars`, `item_max_words`, `max_words`), and so does each line of the graphical
abstract's, as a limit's quote states its number: G4 fails one that does not
(`journal-limit-not-in-quote`). A graphical abstract's number that is not whole
(`max_file_mb: 2.5`) is stated in digits, "2.5", "2.50" or "2,5". Its `aspect_ratio` is
stated with both its parts in their order, "16:9", "16 : 9", "16 × 9", "16 x 9", "16/9" or
"16 by 9": "5:2", "16:10" and "1:16:9" do not state 16:9, and a page that says "square" does
not state "1:1".

A line of `figures:` may be quoted too, under `quotes.figures.<name>`, and its numbers are then held
to the words the same way. `journal --confirm` always quotes it. One with no quote is not warned of,
since the block says where it was read.

A number of the figures or of the graphical abstract is in the unit its rule is named for, and the
quote may give it in another: a length in centimetres, inches, picas or points, a line's width or a
letter's size in millimetres, a file's size in kilobytes or gigabytes, a resolution in dots per
centimetre. "8.9 cm" and "3 1/2 inches" both state `widths_mm: [89]`. Write the number the rule
asks for: "8.9 cm" does not state `widths_mm: [8.9]`, nor "0.25 mm" a `min_line_pt` of 0.25.

A box has one quote, and each of its numbers is looked for anywhere in it: `items_max: 3`
passes against "3 to 5 highlights", since 3 is there. Check that each number is the one the
page gives for that field.

## The main document's format

Where the page says in what format the main document is submitted, the profile names every
format it takes, `tex` for the LaTeX source:

```yaml
submission:
  main_document: [pdf]
quotes:
  submission.main_document: "Please submit a PDF as your main document."
```

A Markdown manuscript is packed as a .docx, and as a PDF with its LaTeX source in latex/ by
`submit --latex`; a LaTeX manuscript as its PDF and source. `MANIFEST.yaml` records the main
document and its formats, and, where the profile says, what the journal takes and whether
the pack meets it. Where it does not, `submit` says so, with how to make the one it takes,
and `journal-checklist.md` carries it as an item to tick.

| Code | What it says |
|---|---|
| `main-document-format` | the main document of the pack on disk, as its manifest records it, or, where there is none, the one `submit` will pack, is in no format the journal takes |
| `journal-format-not-in-quote` | a format of `main_document` its quote does not name ("PDF", "Word", ".docx", "Rich Text Format", "OpenDocument", "LaTeX"); fails from internal review. It proves a format is named, not that it is the one taken: "a Word version is requested on acceptance" passes for `[docx]` |

`main-document-format` is a warning at submission and a note before it, never a failure:
`submit --latex`, which makes a Markdown paper's PDF, runs the submission check, and a
failure would refuse it. G4 runs before `submit` replaces the pack, so the pack on disk is
the last one made: the next `submit` by the other route (`--latex` or not) packs another,
and says itself what it holds. What the journal asks only at revision, such as the source
files, goes under `manual:`.

## A page of its own

Where the journal gives a box, the graphical abstract or the sharing policy on a page apart
from its instructions, an artwork guide or a self-archiving policy, store that page as a
file of its own and name it in the block:

```yaml
sharing:
  source_url: https://www.journal-of-examples.org/sharing
  page_file: profiles/journals/sources/journal-of-examples-sharing.txt
  page_sha256: 9b1c...    # as check prints it
```

The block's quotes are then held to that page and no other, its digest is checked as the
instructions page's is, and it is read again on its own:

```bash
manuscript-guard journal --reread new-sharing.txt --page profiles/journals/sources/journal-of-examples-sharing.txt
```

Without `--page`, or with `--page` naming the instructions page's file, `--reread` reads the
instructions page again, against the quotes held to it alone. A block that names one of the
further pages under `pages:` is held to that page alone. `--page` without `--reread` or
`--store` is refused. A box names its page in its own entry; two blocks may name one page. See also
[DESIGN.md](../DESIGN.md).
