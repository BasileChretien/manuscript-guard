# The AI-writing lint measures rate, not presence

The rules come from the English Wikipedia essay "Signs of AI writing", read 2026-08-03.
Much of that essay is Wikipedia-specific — wikitext, categories, edit summaries — and is
dropped. What survives is vocabulary, sentence shape, formatting and tone.

**What the gate claims is narrow: it detects habits, not authorship.** A person who writes
"it is important to note" is flagged, and a model that avoids every listed construction is
not. It is a style check against a well-catalogued target, and calling it a detector would
be a lie a user could act on.

The adaptation that makes it usable in science is measuring most rules as a **rate per 1000
words** rather than flagging each occurrence. "Robust" describes a standard error,
"significant" has a technical meaning, "key" and "highlight" are unremarkable once. Six
"crucial"s in four hundred words is a tell; one is a word. A lint that flags `dpi=300` in a
figure script gets switched off, and the same is true of one that flags robust standard
errors.

Three severities:

- **fail** — model output artefacts (`oaicite`, `[cite: 1]`, "as of my last training data",
  unfilled placeholders). No innocent reading; these must never reach a submission.
- **warn** — constructions with a defensible use but a strong association. Reported with the
  reason so an author can disagree and move on.
- **warn on rate** — ordinary words, counted.

Two refinements came from running it on this project's own example. Structured-abstract
labels are bold by journal requirement, so counting them flagged the journal's house style;
they are exempt. And technical senses are exempt by pattern, so "robust standard errors"
does not count towards the vocabulary rate.

A third came from the author's own paper, typed in Word with no heading style (2026-11-10):
74 bold runs in 7310 words, a boldface warning, and nearly all of them structure, its
section titles, its letters' labels and list of abbreviations, its run-in labels and its
legends' labels. The papers the threshold was measured on were read as Markdown, whose
headings and lists hold no bold, so that bold is exempt too: a paragraph wholly in bold, and
a label that opens a paragraph and ends on a colon or a stop inside its bold or right after
it, each at a paragraph's start and not at a line's, since a manuscript is hard-wrapped and
emphasis can open a line in the middle of its paragraph (round 1 of #614); and a list
item's term, a short form with no space followed by its colon, equals sign, tab or spaced
dash, "- **AIC**: ...". Bold that opens a paragraph and goes on into a sentence, bold inside
a sentence, bold after a list item's first word and a list's lead-in of words, "-
**Improved efficiency**: ...", as a model writes one, still count. On the author's paper the
warning is gone, a handful of bold runs being left.

A finding's line is counted in the file as read. The phrase and attribution rules match in a
copy with the comments, the listings and the front matter's machinery blanked, line ends
included, and an offset is the same in both. Counted in the copy, the line fell short by
every line blanked above it: a phrase under a four-line comment was reported three lines up,
on the comment. And the line is the one the matched words begin on, not the match: the rule
for a chat assistant's opening word read from the start of a line through any blank lines,
and its finding was put on the blank line above the paragraph. It reads from the start of
the words' own line now: through a long blank stretch, as the LaTeX reader leaves a file
past a construct it refuses, it was quadratic in the stretch's lines, 36 s for a paper of
187,000 characters (the robustness sweep of 2026-11-21). That rule passes over a
match whose words carry on a sentence from the line before (`paragraph_start`,
`writing._continues_a_sentence`): the words are in lower case, and the line before is prose
that ends in a word, a number, a comma, a semicolon, a colon or a dash, with any closing
marks, in a closing brace, a dollar sign, an escaped percent sign or "et al.", as a wrapped
LaTeX paragraph's lines do, or in a word broken by a hyphen, as a PDF's text keeps one
("expo-/sure"). Each
opener is a word of its own, and its word end refuses a hyphen, the ASCII one, U+2010,
U+2011 or the soft hyphen U+00AD, followed on its line or at the next line's start by a
letter, a digit or an underscore, and a line that ends in one of them after a word runs on.
The word end bound only the last opener, so a reference opening "Suresha, B." and a PDF's
"mea-/sures" opened with "sure" (window C of the real-paper corpus, four false findings and
no true one). Read at every line, the rule failed a hard-wrapped sentence whose line began
"here is the" (the athlete-leakage study, 2026-11-06). A capital is read as an opening
whatever stands before it, since a chat assistant's reply opens with one, and so is a
lower-case word after anything but running prose: the file is read as typed, and a list of
what ends a paragraph, then a test of the line before alone, each missed markup the other
caught (rounds 1 to 3 of #538). Its limits, each as base had it or narrower: wrapped prose
whose line ends in something else, `}` (`Table~\ref{t1}`), `\%`, `$`, an abbreviation's stop
("Smith et al."), still fails at a lower-case opener after it; a sentence that opens with
"Certainly" or "Of course" after a wrap at a full stop fails where the same sentence on one
line does not; and a reply typed in lower case under a line that ends in a letter, a hyphen
joined to a word ("complete-/sure, here is"), `\noindent` or a bold label, is missed, where
base caught it (the hyphen since window C; round 1 of #779).

**Vague attribution gets the one check an encyclopedia cannot use.** "Studies have shown" is
reported only when no citation sits within 240 characters, because in a manuscript the fix
is a reference rather than a rewrite.

**A placeholder is a kind of slot, looked for wherever the document's text comes from.** The
rules name kinds, not spellings:
- an instruction to the writer in brackets, "[describe the cohort]", even where a hard wrap
  cuts it;
- a thing to be supplied, "[Repository]", "[DOI/accession]", "[citation needed]";
- capitals in brackets that say something is still to come, "[TO BE COMPLETED]", "[CLAIM
  NEEDS EVIDENCE]", and the same with a colon or a dash and words of any case up to the
  bracket, "[TO BE SUPPLIED: publish the deposit and cite it]", "[TODO - check the dates]"
  (athlete-leakage-study A3). Capitals alone say nothing of the kind: an abbreviation nested
  in parentheses, "[SJS/TEN]", is in brackets and capitals, and a label before a colon,
  "[NOTE: see the appendix]", says nothing is to come;
- filler, and instructions left for the writer: "lorem ipsum", "fill in later.", "this
  section is a template";
- the words that mark a gap: TODO, TBD, FIXME, a doubled TKTK, a run of three X or more, a
  date of Xs and a name such as INSERT_SOURCE_URL;
- a journal template's instructions to its authors, which are its own spellings (below).

"XXX" was matched only whole, so "n = XXXX patients" passed, and G2 does not see it, since
it holds no digit. What is no slot: a link's text, a bracketed span, a title translated into
English in brackets as PubMed gives it ("[Add-on therapy in epilepsy]"; outside the
manuscript "[Your ...]" is no slot either, since its quiz titles open so, "[Your
diagnosis?]"), a karyotype ("47,XXX", 45 to 49 chromosomes before the comma, so that "1,XXX
reports" is a gap), "XXX syndrome", and a single "TK", which in medicine is a kinase. What two rules find in one place is said once. The same rules
read the text of each figure G3 reads, the caption of each table in the results, and the
printed fields of each cited entry of `references.bib`: a "TBD" drawn in a figure, or a
"TODO" in a reference's note, reaches the document as surely as one in the prose. There the
words count in capitals only, since "Todo" opens many a Spanish title; in the manuscript
they count in any case, as they always did. Each is a failure from drafting, as the other
artefacts are.

A placement marker is no slot: a table or a figure named with its number where it is to go,
in brackets, "[Insert Table 1 here]", "[INSERT FIGURE 2]", "[Insert Figure S1 about here]",
"\[Insert Table 1 here\]" as pandoc escapes it, or on a line of its own, "Insert Table 1
about here". APA and many journals ask authors for one where the tables and figures follow
the text, and in the corpus of 52 real preprints every one G6 failed as a placeholder was
such a marker (Basile, 2026-11-11). The instruction rule leaves out "insert", then "table",
"figure" or "fig.", a number with a letter before or after it, and "here" or "about here"
or nothing, up to the closing bracket; "[Figure 1 about here]" and a marker on a line of
its own match no rule. With no number, "[Insert table here]", or with other words,
"[Insert Figure 2 legend]", it is a slot still. Round 1 of #625 took in the numbers papers
print besides "1" and "S1": one with a dot, "Table 1.1", "Figure S1.2"; a Roman numeral
from I to XIX, as IEEE numbers its tables, "[Insert Table IV here]"; and "Fig." run into
it, "[Insert Fig.1 here]". The capitals rule leaves out a marker all in capitals with a
Roman numeral, "[INSERT TABLE XIV]", which is capitals in brackets that say INSERT. X and
XX are left out, since a template writes a number still to fill as X: "[Insert Table X
here]" is a slot.

**A journal template's instructions are found by the template's own words.** Papers are
printed with "In this section you can acknowledge any support given which is not covered by
the author contribution or funding sections", MDPI's text for the acknowledgements, two of
them among the 399 papers below, and no rule read it: the instructions G6 knew were this
project's own, "this section is a template", "delete this section". No kind of sentence
tells an instruction to the authors from a paper's prose, since "authors should report the
interval" is both, so the rule `placeholder-template` holds the opening words of each
instruction in the manuscript templates of MDPI, Frontiers, PLOS, BMC, Springer Nature,
Elsevier and Wiley, read on 2026-10-21, and Word's "Click or tap here to enter text." in a
field left empty. MDPI's back matter is found by what follows "in this section" ("you can
acknowledge any support", "please provide details regarding where data") and by the
statement it offers for copying after "please add", "please state" or "or state" ('Please
add: "This research received no external funding"'). The first version took any verb
after "In this section, please" and any quotation after "please state", and round 1 of its
review showed what a questionnaire reproduced in a supplement says: "In this section,
please indicate how often you took each medicine", 'If none, please state "not
applicable"'. Nor is "Click here for additional data file" a prompt, which PLOS prints
under each supporting file: "click here" stands in 105 of the 399 papers. BMC's "Text for
this section." is read with its capital and its stop, since a hard wrap puts "text" at the
start of a line in prose. It is read wherever the placeholders are: MDPI's template
captions its sample table with one.

Europe PMC shows how often they are printed. Of the open-access articles its full-text search
returned for MDPI's "This section may be divided by subheadings" (Results), for its
instructions for the Discussion, the authors' contributions and the CRediT taxonomy, and for
Frontiers' "This is a short text to acknowledge the contributions of specific colleagues",
every one sampled, five to eight of each, was printed with the instruction; some were
printed with Word's prompt. Its search drops short words, so the counts it gives for a phrase
are not repeated here.

Basile chose on 2026-10-21 that one fails from drafting, as every placeholder does, rather
than warning until submission as the words of a revision do. On the corpus of
`tools/g6_baseline.py` the rule finds the two MDPI papers (PMC7072797, PMC7504530) and
nothing else, nor anything in the 18,335 works they cite. PMC7072797 is held out, so G6
measured again would count a failure on a held-out paper, where the budget allows none. It
is a template's instruction in print, not a false alarm on prose by people;
`tools/data/g6-corpus.yaml` keeps what was measured before the rule. The rule's words share
one `\b`: with one each, it took 1.3 s on the longest paper of the corpus, and takes 0.2 s.

The phrasing rules gained what the essay, read again on 2026-10-15, lists as communication
with the user of a chat ("I hope this helps", "let me know if"), disclaimers about the
sources a model was given ("while specific details are limited", "in the provided search
results"), a hedge on a hedge ("could potentially"), the upbeat close about the future ("the
future of ... lies in"), text about the text ("In this section, we will discuss") and an
instruction to whoever fills the text in ("the user should add"). Each is a warning. Not
"not widely available" or "not widely reported", which a paper says of a drug or an adverse
event.

**Words written to the reviewers and left in the paper are the residue of a revision**
(`revision-residue`, 2026-10-20). "As requested by Reviewer 2, we added", "in the previous
version of this manuscript", "we have now clarified", "page 4, lines 120-125", "the revised
text is highlighted in yellow", "see the response letter"; and a model's words to its user,
"as you requested", "I have shortened the abstract", "Below is the revised Discussion".
They belong in the response to the reviewers, and the paper's reader never saw the review.
The idea and part of the lists are Writing Guard's `process_residue` rules
(ATTRIBUTION.md). The rules read the manuscript and its supplement only, in the prose the
phrase rules read, so a comment, a listing or a citation holds none, and one paragraph at
a time. They never read `revision/` nor the letter `respond` writes from it: that is where
these words belong, and G13 lets a reply say them.

A residue is reported wherever it stands, as an artefact is, and not counted by rate: one
is enough to be read by the journal. Basile chose on 2026-10-20 between two kinds. A rule
that answers one reviewer or the editor, or points at this manuscript, its earlier version,
its lines, its marked changes or its letter, or holds a model's words to its user, warns
while the paper is written and revised and fails at submission, as G13 and G11 do: the
residue harms nobody until the journal reads it. The rest warn at every stage: the
reviewers together or one not named ("in response to the reviewers' comments"), a
manuscript's earlier version not said to be this one's ("the revised manuscript"), tracked
changes, lines in brackets, a response letter not said to be the authors', and a change to
a text that names no part of this manuscript ("we have revised the section on renal
dosing", "This has now been clarified."). A paper about peer review writes those of the
manuscripts it studied, and a guideline's update or a label's history writes the last of
itself; neither must be stopped.

What the rules leave alone was found by running them over the 399 papers of the G6 corpus
and over the commonest ways a pharmacology or epidemiology paper writes the same words, and
each is a passing case in `tests/test_writing.py`:
- "revised" in a name, "the Revised Cardiac Risk Index", "the 1987 ACR revised criteria",
  "the Clinical Interview Schedule-Revised", "10th revision";
- the contributions, "drafted the initial manuscript", "revised the original manuscript",
  "provided final approval of this version of the manuscript", read as a verb of writing
  followed only by the words a contribution puts before the noun, so that "We revised the
  Methods because our original submission pooled the cohorts" is still read;
- the acknowledgements, "comments on an earlier version of this manuscript", "two
  anonymous reviewers for their helpful comments", "grateful to Dr. Sampaio for their
  critical review in the original manuscript", read from the thanks to the end of the
  sentence, the stop of a title or an initial ending none; "We acknowledge that" opens a
  limitation as often, and is no thanks; a thanks to one referee fails only for "this" or
  "that", "for raising this point", "for bringing this to our attention", or where the
  reviewer has a number, which a printed acknowledgement never gives, and not where it
  names what it is for, "for pointing out an error in the variance estimator";
- what a study writes of its own instrument: a Delphi panel's "our initial draft
  comprised 45 items", "the revised wording is shown in Table 3", "new sentences were
  written by two authors", "we have adapted the wording of the items";
- a label's history, "This has now been included in the SmPC", since a change that names
  no part of this manuscript warns only at the end of its clause;
- a journal's notices, "the publisher, the editors and the reviewers", "the handling
  editor declared a shared affiliation", and an invitation, "at the invitation of the
  editor";
- a systematic review's readers, "Reviewer 1 and Reviewer 2 independently extracted the
  data", "resolved by a third reviewer", "discrepancies noted by the second reviewer": a
  reviewer is one reviewer only with "the" or a number, and answered only with a request,
  a reply or a suggestion;
- and prose: "To address this concern, we used an active comparator", which 38 of the 399
  papers write in some form and Writing Guard takes; "To avoid confusion"; "the original
  submission of the dossier to the agency"; "we now report"; "(LINE 1)", a retrotransposon.

Read as at submission, the 399 papers gave no failure, and two warnings: "(LINE 1)", which
the rule for lines in brackets no longer takes, and "as suggested by one of the reviewers
of our paper", words to a reviewer that reached print. `tools/g6_baseline.py` judges as at
submission since round 1 of #377, and its measurement of the 384 papers it uses, taken
again then, records that one warning and no failure; the held-out check is unchanged, 98.9%
of the held-out papers with two warnings or fewer. Europe PMC listed 25 open-access
research articles for the phrase "as suggested by the reviewer", and the text of their XML
held it in 21: 17 only in the peer-review reports published with them, four in the article
itself, each as a reply to a reviewer ("as suggested by the reviewer earlier, triglycerides
and heart rate"). A sample chosen for the phrase says nothing of how common it is, only
that the residue reaches print.

**How often it warns on papers written by people** is measured, and the rate thresholds
come from that measurement (item 54). `tools/g6_baseline.py` drew 400 open-access research
articles under CC BY from Europe PMC, published from 2010 to October 2022, before chat
models were common, with a fixed seed: 300 to set thresholds and 100 held out. The draw
took a random day, then a random article of the up to 1000 Europe PMC listed that day, so
not every article had the same chance: one on a busy day had less, and one past the
first 1000 of its day none. What the run had to show was fixed before it: each threshold
at the 99th percentile of the first set, and, on the held-out papers, no failure and at
most two warnings on 95% of them. Each paper is read as G6 reads a manuscript's prose:
its JATS through pandoc's JATS reader, written as Markdown without the `smart` extension,
from its first heading to its reference list, its tables left out with their captions and
notes, as a manuscript's are emitted and bound. `tools/data/g6-corpus.yaml` keeps each
paper's identifiers and the digests of what was read, never its text.

- **2026-10-19.** Of the 400, 291 and 93 were used. Thirteen were shorter than 1000 words,
  one had no heading pandoc could read, and two stated no licence of their own. The
  thresholds, per 1000 words, were set by hand before this, from the project's own prose:
  "AI vocabulary" from 6 to 2.7, em dashes from 4 to 4.7, bold from 8 to 9.4, lists of
  three from 3 to 6.2, "serves as" and its kind from 2 to 0.7.
  - In a first measurement, nothing on the held-out papers failed, but only 88.2% had two
    warnings or fewer: the budget was not met. Two phrase rules warned at each occurrence,
    and each did so on about a quarter of all the papers: "not only ... but also" on
    25.8%, "plays a key role" on 25.5%.
  - Basile chose to count those two by rate, as the vocabulary is, at the same percentile:
    0.8 and 1.0 per 1000 in the last measurement. Measured again, 98.9% of the held-out
    papers had two warnings or fewer, and the budget was met. The held-out papers showed
    which two rules broke the budget, so they are no longer an independent check of that
    choice.
  - That first measurement read each paper with pandoc's `smart` extension on, which wrote
    an em dash as `---`: G6 counts the dash itself, and saw one in 18 papers of 384. It
    also counted the bold of each paper's tables. Both were put right and the corpus
    measured again (round 1 of #339). That one still counted the captions and notes of the
    tables, which JATS keeps beside the table, and where one paper had about a hundred em
    dashes: the em-dash threshold was 13.9 with them and is 4.7 without (round 2). The
    thresholds and counts here are from this last measurement, where 139 papers have an em
    dash. A licence named with its version, "Creative Commons Attribution 4.0 International
    License", is read as CC BY now, and one whose further terms are spelt as CC 3.0 spells
    them, "Noncommercial" or "No Derivative Works", is not.
  - G6 counted the em dash itself, so a Markdown manuscript that typed one as `---`, which
    pandoc prints as one, showed it none. Three hyphens count as an em dash now, two do
    not, and neither does a line of dashes, a rule or a table's, inline code, nor a pipe
    table's row, since the papers' tables were left out. Measured again with that rule, the
    corpus gives the same thresholds, since it was read with the dash written out.
  - Of all 384, the other phrase rules warn on fewer: an "-ing" tail asserting significance
    on 9.4%, a hedge on a hedge on 7.6%, "it is important to note" on 5.2%, the rest on
    under 3% each. A vague attribution with no citation near it is reported on 4.2%.

What this does not measure: no text written by a model was read, so it says nothing of
what G6 catches, only how often it warns on people writing biomedical research in English.
